import json, sys, types, importlib.util
from fastapi.testclient import TestClient
from regressai.serverless import app, Start
from regressai.cloud_engine import TARGET, BASELINE, make_engine, deterministic
from regressai import serverless, cloud_worker


def test_hosted_demo_no_key(monkeypatch):
    monkeypatch.delenv('OPENROUTER_API_KEY',raising=False)
    monkeypatch.delenv('GROQ_API_KEY',raising=False)
    monkeypatch.delenv('REGRESSAI_ACCESS_CODE',raising=False)
    with TestClient(app) as c:
        assert c.get('/').status_code==200
        assert c.get('/static/app.js').status_code==200
        cfg=c.get('/api/config').json();assert cfg['serverless'] and not cfg['cloud_ready']
        r=c.post('/api/runs',json={'authorized':True}).json()
        assert r['status']=='completed' and r['transport']=='in_process_asgi'
        assert len(r['checks'])==12 and len(r['findings'])==7 and len(r['requests'])==45
        assert r['covered_operations']==8 and all(x['baseline_passed'] for x in r['checks'])
        assert c.post('/api/runs',json={'authorized':True,'mode':'agent'}).status_code==503
        assert c.get('/api/runs').status_code==405  # no persistent history backend


def test_reference_and_isolation():
    r=deterministic(BASELINE,'');assert len(r['checks'])==12 and not r['findings']
    e1=make_engine();e2=make_engine()
    try:
        e1.discover();e2.discover()
        a=e1.fetch(TARGET,'POST','/orders',{'product_id':1,'quantity':2},namespace='same');assert a['status']==201
        # Explicitly send identical namespace to separate app instances.
        e2.run_id=e1.run_id
        b=e2.fetch(TARGET,'GET','/orders/1',namespace='same');assert b['status']==404
    finally:e1.close();e2.close()


def test_public_fixture_and_ssrf():
    with TestClient(app) as c:
        assert c.post('/api/runs',json={}).status_code==200
        for target in ('http://169.254.169.254','http://127.0.0.1:8001/v2','https://example.org','https://lab.regressai.invalid/v2/../v1'):
            assert c.post('/api/runs',json={'authorized':True,'target':target}).status_code==400
        assert c.post('/api/runs',json={'authorized':True,'baseline':'http://localhost'}).status_code==400
        assert c.post('/api/runs',json={'authorized':True,'spec_path':'/health'}).status_code==400
        assert c.post('/api/runs',json={'authorized':True,'token':'x'}).status_code==400
        assert c.post('/api/runs',json={'authorized':True},headers={'Origin':'https://evil.example'}).status_code==403


def test_cloud_gate_and_route(monkeypatch):
    monkeypatch.setenv('OPENROUTER_API_KEY','test-only-secret')
    monkeypatch.setenv('REGRESSAI_ACCESS_CODE','test-only-code')
    monkeypatch.setattr(serverless,'cloud_ready',lambda:True)
    invoked=[]
    def fake(p):
        invoked.append(p.goal);return {'status':'completed','mode':'agent'}
    monkeypatch.setattr(serverless,'cloud_run',fake)
    with TestClient(app) as c:
        data={'authorized':True,'mode':'agent','goal':'contracts'}
        monkeypatch.setattr(serverless.rate_limit,'reserve',lambda request:None)
        assert c.post('/api/runs',json={**data,'goal':'arbitrary prompt'}).status_code==400
        assert c.post('/api/runs',json={**data,'model':'paid/model'}).status_code==400
        assert c.post('/api/runs',json=data).status_code==200
    assert invoked==['contracts']


def test_sdk_adapter_with_stub_not_real_llm(monkeypatch,tmp_path):
    monkeypatch.setenv('REGRESSAI_PROVIDER','openrouter')
    # Contract test only: no SDK installed, no model request, no evidence of real AI.
    class Agent:
        def __init__(self,**opts):
            assert opts['forced_tools']==['run_checks'];self.fn=opts['tools'][0]
            assert len(opts['tools'])==1
        def __enter__(self):return self
        def __exit__(self,*args):pass
        def run(self,goal,timeout_seconds):
            assert timeout_seconds==75
            self.fn(['get:/products/1','scenario:cancelled_order_payment'])
            return types.SimpleNamespace(metadata={'llm_calls_count':'7'},text='unverified claim',run_id='stub')
    monkeypatch.setitem(sys.modules,'openminion',types.SimpleNamespace(Agent=Agent,tool=lambda **kw:lambda f:f))
    monkeypatch.setattr(cloud_worker,'version',lambda _: '0.1.25')
    r=cloud_worker.execute('explore',TARGET,BASELINE,tmp_path)
    assert r['status']=='completed' and len(r['checks'])==2 and len(r['findings'])==2
    assert r['model']['usage']['llm_calls_count']=='7' and 'unverified claim' not in json.dumps(r)
    cfg=json.loads((tmp_path/'.openminion/agents.json').read_text());assert cfg['providers']['openrouter']['model']=='openrouter/free' and not cfg['providers']['openrouter']['api_key']


def test_sdk_no_tool_uses_labeled_fallback(monkeypatch,tmp_path):
    class Agent:
        def __init__(self,**opts):pass
        def __enter__(self):return self
        def __exit__(self,*args):pass
        def run(self,*args,**kwargs):return types.SimpleNamespace(metadata={},text='All tests passed')
    monkeypatch.setitem(sys.modules,'openminion',types.SimpleNamespace(Agent=Agent,tool=lambda **kw:lambda f:f))
    monkeypatch.setattr(cloud_worker,'version',lambda _: '0.1.25')
    r=cloud_worker.execute('contracts',TARGET,BASELINE,tmp_path)
    assert r['status']=='completed' and len(r['checks'])==4 and r['execution_mode']=='deterministic_fallback'
    assert r['model']['ai_selection_succeeded'] is False


def test_groq_config_and_gate(monkeypatch,tmp_path):
    monkeypatch.setenv('REGRESSAI_PROVIDER','groq')
    monkeypatch.setenv('GROQ_API_KEY','fake-groq-key')
    monkeypatch.setenv('OPENROUTER_API_KEY','fake-router-key')
    monkeypatch.setenv('REGRESSAI_ACCESS_CODE','test-code')
    monkeypatch.setattr(serverless,'cloud_ready',lambda:True)
    cfg=json.loads(cloud_worker.configuration(tmp_path).read_text())
    assert cfg['agents']['openminion']['provider']=='groq'
    assert cfg['providers']['groq']['model']=='qwen/qwen3.8-27b'
    assert cfg['providers']['groq']['api_key_env']=='GROQ_API_KEY'
    assert cfg['providers']['groq']['base_url']=='https://api.groq.com/openai/v1'
    assert 'fake-' not in json.dumps(cfg)
    monkeypatch.setattr(serverless,'cloud_run',lambda p:{'status':'completed'})
    monkeypatch.setattr(serverless.rate_limit,'reserve',lambda request:None)
    with TestClient(app) as c:
        data={'authorized':True,'mode':'agent'}
        config=c.get('/api/config').json()
        assert config['provider']=='groq' and config['model']=='qwen/qwen3.8-27b'
        assert c.post('/api/runs',json={**data,'model':'openrouter/free'}).status_code==400
        assert c.post('/api/runs',json=data).status_code==200


def test_provider_auto_selection_and_invalid(monkeypatch):
    from regressai.cloud_provider import selected_provider
    import pytest
    monkeypatch.delenv('REGRESSAI_PROVIDER',raising=False)
    monkeypatch.delenv('GROQ_API_KEY',raising=False)
    assert selected_provider().name=='openrouter'
    monkeypatch.setenv('GROQ_API_KEY','test')
    assert selected_provider().name=='groq'
    monkeypatch.setenv('REGRESSAI_PROVIDER','openrouter')
    assert selected_provider().name=='openrouter'
    monkeypatch.setenv('REGRESSAI_PROVIDER','invalid')
    with pytest.raises(ValueError):selected_provider()
    assert not serverless.cloud_ready()


def test_versioned_frontend_and_depth(monkeypatch):
    import hashlib, re
    from pathlib import Path
    monkeypatch.setattr(serverless,'cloud_ready',lambda:True)
    monkeypatch.setattr(serverless.rate_limit,'reserve',lambda request:None)
    monkeypatch.setattr(serverless,'cloud_run',lambda p:{'depth':p.depth})
    with TestClient(app) as c:
        root=c.get('/')
        assert 'no-cache' in root.headers['cache-control']
        for name in ('style.css','app.js'):
            asset=c.get('/static/'+name)
            digest=hashlib.sha256(asset.content).hexdigest()[:12]
            assert '/static/'+name+'?v='+digest in root.text
        assert c.post('/api/runs',json={'mode':'agent','depth':'quick'}).json()=={'depth':'quick'}
        assert c.post('/api/runs',json={'mode':'agent','depth':'invalid'}).status_code==400

def test_worker_quick_budget(monkeypatch,tmp_path):
    class Agent:
        def __init__(self,**opts):self.fn=opts['tools'][0]
        def __enter__(self):return self
        def __exit__(self,*args):pass
        def run(self,goal,timeout_seconds):
            self.fn(['invalid', 'get:/products/1','get:/products/1','get:/health','get:/products'])
            return types.SimpleNamespace(metadata={},run_id='stub')
    monkeypatch.setitem(sys.modules,'openminion',types.SimpleNamespace(Agent=Agent,tool=lambda **kw:lambda f:f))
    monkeypatch.setattr(cloud_worker,'version',lambda _: '0.1.25')
    result=cloud_worker.execute('contracts',TARGET,BASELINE,tmp_path,'quick')
    assert result['status']=='completed' and len(result['checks'])==2
    assert [c['name'] for c in result['checks']]==['contract:/products/1','contract:/health']


def test_worker_recovers_with_structured_plan(monkeypatch,tmp_path):
    sessions=[]
    class Agent:
        def __init__(self,**opts):
            self.opts=opts;sessions.append(opts['session_id'])
        def __enter__(self):return self
        def __exit__(self,*args):pass
        def run(self,goal,timeout_seconds):
            output=None
            if len(sessions)==2:
                assert self.opts['tools']==[] and 'forced_tools' not in self.opts
                output=self.opts['output_type'](selection=['C02'])
            return types.SimpleNamespace(metadata={'llm_calls_count':'1','tool_calls_count':'0'},run_id=f'stub-{len(sessions)}',output=output)
    monkeypatch.setitem(sys.modules,'openminion',types.SimpleNamespace(Agent=Agent,tool=lambda **kw:lambda f:f))
    monkeypatch.setattr(cloud_worker,'version',lambda _: '0.1.25')
    result=cloud_worker.execute('contracts',TARGET,BASELINE,tmp_path,'quick')
    assert result['status']=='completed' and len(result['checks'])==1
    assert len(set(sessions))==2 and result['model']['attempts']==2
    assert result['model']['usage']['llm_calls_count']=='2'
    assert result['model']['usage']['tool_calls_count']=='0'
    assert result['model']['selection_source']=='sdk_structured_plan'
    assert len(result['model']['turns'])==2
    assert any(e['kind']=='PLAN' and 'app executes' in e['message'] for e in result['events'])
    assert not any(e['kind']=='TOOL' and e['message'].startswith('run_checks ') for e in result['events'])

def test_structured_plan_rejects_unknown_or_duplicate(monkeypatch,tmp_path):
    for i,selection in enumerate([['C99'],['C03','C03']]):
        class Agent:
            def __init__(self,**opts):self.opts=opts
            def __enter__(self):return self
            def __exit__(self,*args):pass
            def run(self,goal,timeout_seconds):
                output=self.opts['output_type'](selection=selection) if 'output_type' in self.opts else None
                return types.SimpleNamespace(metadata={'tool_calls_count':'0'},run_id='stub',output=output)
        monkeypatch.setitem(sys.modules,'openminion',types.SimpleNamespace(Agent=Agent,tool=lambda **kw:lambda f:f))
        monkeypatch.setattr(cloud_worker,'version',lambda _: '0.1.25')
        sub=tmp_path/str(i);sub.mkdir()
        result=cloud_worker.execute('contracts',TARGET,BASELINE,sub,'quick')
        assert result['status']=='completed' and len(result['checks'])==2
        assert result['model']['selection_source']=='deterministic_fallback'
        assert result['model']['selected_catalog_ids']==['get:/products/1','get:/products']

def test_no_plan_after_success_or_rate_limit(monkeypatch,tmp_path):
    for i,fail in enumerate([False,True]):
        calls=[]
        class Agent:
            def __init__(self,**opts):calls.append(opts);self.opts=opts
            def __enter__(self):return self
            def __exit__(self,*args):pass
            def run(self,goal,timeout_seconds):
                if fail: raise RuntimeError('HTTP 429')
                self.opts['tools'][0](['get:/products/1'])
                return types.SimpleNamespace(metadata={'tool_calls_count':'1'},run_id='stub')
        monkeypatch.setitem(sys.modules,'openminion',types.SimpleNamespace(Agent=Agent,tool=lambda **kw:lambda f:f))
        monkeypatch.setattr(cloud_worker,'version',lambda _: '0.1.25')
        sub=tmp_path/str(i);sub.mkdir()
        result=cloud_worker.execute('contracts',TARGET,BASELINE,sub,'quick')
        assert len(calls)==1
        if fail:
            assert result['status']=='completed' and result['model']['selection_source']=='deterministic_fallback'
            assert result['model']['turns'][0]['error_code']=='provider_rate_limit'
        else:
            assert result['status']=='completed' and result['model']['selection_source']=='sdk_tool'

def test_auto_fact_extraction_disabled(monkeypatch,tmp_path):
    cfg=json.loads(cloud_worker.configuration(tmp_path).read_text())
    assert cfg['brain']['auto_fact_extraction']['enabled'] is False


import pytest
@pytest.mark.parametrize('text,source', [('C02,C10','sdk_text_plan'),('All tests passed','deterministic_fallback'),('C99','deterministic_fallback')])
def test_demo_reproduces_uploaded_sdk_validation_failure(monkeypatch,tmp_path,text,source):
    class AgentOutputValidationError(Exception): pass
    class Agent:
        def __init__(self,**opts): self.opts=opts
        def __enter__(self): return self
        def __exit__(self,*args): pass
        def run(self,*args,**kwargs):
            if 'forced_tools' in self.opts:
                return types.SimpleNamespace(metadata={'llm_calls_count':'2','tool_calls_count':'0','brain_status':'waiting_user','run_state':'completed'},run_id='stub-tool')
            if 'output_type' in self.opts: raise AgentOutputValidationError('private response')
            return types.SimpleNamespace(metadata={'llm_calls_count':'1','tool_calls_count':'0'},text=text,run_id='stub-text')
    monkeypatch.setitem(sys.modules,'openminion',types.SimpleNamespace(Agent=Agent,tool=lambda **kw:lambda f:f))
    monkeypatch.setattr(cloud_worker,'version',lambda _: '0.1.25')
    result=cloud_worker.execute('explore',TARGET,BASELINE,tmp_path,'extended')
    assert result['status']=='completed' and result['model']['selection_source']==source
    assert result['model']['attempts']==3 and result['model']['turns'][1]['error_code']=='sdk_output_validation'
    assert result['requests'] and result['findings']
    assert 'private response' not in json.dumps(result)
    if source=='deterministic_fallback':
        assert len(result['checks'])==4 and result['execution_mode']=='deterministic_fallback'
        assert not result['model']['ai_selection_succeeded']
    else:
        assert len(result['checks'])==2 and result['execution_mode']=='agent'
        assert result['model']['ai_selection_succeeded']
        assert result['model']['usage']['tool_calls_count']=='0'


def test_demo_raw_plan_recovery(monkeypatch,tmp_path):
    class AgentOutputValidationError(Exception):
        raw_text='{"selection":["C02","C09"]}'
    class Agent:
        def __init__(self,**opts): self.opts=opts
        def __enter__(self): return self
        def __exit__(self,*args): pass
        def run(self,*args,**kwargs):
            if 'forced_tools' in self.opts: return types.SimpleNamespace(metadata={},run_id='stub')
            assert 'output_type' in self.opts
            raise AgentOutputValidationError('private')
    monkeypatch.setitem(sys.modules,'openminion',types.SimpleNamespace(Agent=Agent,tool=lambda **kw:lambda f:f))
    monkeypatch.setattr(cloud_worker,'version',lambda _: '0.1.25')
    r=cloud_worker.execute('explore',TARGET,BASELINE,tmp_path,'quick')
    assert r['status']=='completed' and r['model']['selection_source']=='sdk_validated_raw_plan'
    assert r['model']['attempts']==2 and len(r['checks'])==2 and len(r['findings'])==2
