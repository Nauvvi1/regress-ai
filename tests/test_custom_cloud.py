import json
import socket
import types
import sys
import pytest
from fastapi.testclient import TestClient
from regressai import custom_cloud as cc, serverless, cloud_worker
from regressai.cloud_engine import TARGET, BASELINE

TARGET_URL='https://api.example.com/v2'
REFERENCE_URL='https://api.example.com/v1'

@pytest.mark.parametrize('bad',[
    'http://api.example.com','https://127.0.0.1','https://169.254.169.254',
    'https://[::1]','https://2130706433','https://localhost','https://foo.internal',
    'https://api.example.com:8443','https://user@api.example.com','https://api.example.com/v2?x=1',
    'https://api.example.com/v2#x','https://api.example.com/%2e%2e',
    'https://api.example.com/a/../b','https://api.example.com//x','https://api.example.com/a\\b',
])
def test_unsafe_base_rejected(bad):
    with pytest.raises(ValueError): cc.validate_base(bad)

@pytest.mark.parametrize('bad',['127.0.0.1','10.1.2.3','192.168.1.1','172.16.0.1','169.254.169.254','100.100.100.200','0.0.0.0','224.1.1.1','240.0.0.1','198.18.0.1','192.0.2.1','168.63.129.16'])
def test_non_public_ip_rejected(bad): assert not cc.public_ip(bad)


def test_dns_mixed_answers_fail_closed(monkeypatch):
    def infos(*args): return [(socket.AF_INET,socket.SOCK_STREAM,6,'',(ip,443)) for ip in ['8.8.8.8','127.0.0.1']]
    monkeypatch.setattr(socket,'getaddrinfo',infos)
    with pytest.raises(ValueError): cc.resolve_public('api.example.com')


def test_pinned_tls_socket_uses_ip_and_original_hostname(monkeypatch):
    c=cc.PinnedHTTPS('api.example.com','8.8.8.8'); calls=[]
    class Sock:
        def settimeout(self,t): calls.append(('timeout',t))
        def connect(self,addr): calls.append(('connect',addr))
        def close(self): pass
    sock=Sock()
    monkeypatch.setattr(socket,'socket',lambda *a: sock)
    c._context=types.SimpleNamespace(wrap_socket=lambda s,server_hostname: calls.append(('sni',server_hostname)) or s)
    c.connect()
    assert ('connect',('8.8.8.8',443)) in calls and ('sni','api.example.com') in calls
    assert c.sock is sock


def test_redirect_not_followed_and_dns_pinned(monkeypatch):
    lookups=[]; requests=[]
    monkeypatch.setattr(cc,'resolve_public',lambda host: lookups.append(host) or '8.8.8.8')
    class Conn:
        def __init__(self,host,ip): assert ip=='8.8.8.8'
        def request(self,method,path,headers): requests.append((method,path)); assert 'Authorization' not in headers
        def getresponse(self): return types.SimpleNamespace(status=302)
        def close(self): pass
    monkeypatch.setattr(cc,'PinnedHTTPS',Conn)
    t=cc.PinnedTransport()
    for _ in range(2):
        with pytest.raises(cc.Unsupported,match='Redirects'): t.get(TARGET_URL,'/health',1000)
    assert lookups==['api.example.com'] and requests==[('GET','/v2/health')]*2


def test_body_limits(monkeypatch):
    monkeypatch.setattr(cc,'resolve_public',lambda host:'8.8.8.8')
    class Conn:
        def __init__(self,*args): pass
        def request(self,*args,**kwargs): pass
        def getresponse(self): return types.SimpleNamespace(status=200,length=None,getheader=lambda *args:'identity',read=lambda n:b'x'*n)
        def close(self): pass
    monkeypatch.setattr(cc,'PinnedHTTPS',Conn)
    with pytest.raises(cc.Unsupported,match='byte budget'): cc.PinnedTransport().get(TARGET_URL,'/health',100)


def operation(schema): return {'responses':{'200':{'content':{'application/json':{'schema':schema}}}}}

def fixture_spec():
    return {'openapi':'3.1.0','paths':{
        '/health':{'get':operation({'type':'object','required':['status'],'properties':{'status':{'type':'string'}}})},
        '/product':{'get':operation({'$ref':'#/components/schemas/Product'})},
        '/inventory':{'get':operation({'type':'object','required':['available'],'properties':{'available':{'type':'integer'}}})},
        '/orders/{id}':{'get':operation({'type':'object'})},
        '/write':{'post':operation({'type':'object'})},
        '/auth':{'get':{**operation({'type':'object'}),'security':[{'bearer':[]}]}},
        '/query':{'get':{**operation({'type':'object'}),'parameters':[{'name':'q','required':True}]}},
    },'components':{'schemas':{'Product':{'type':'object','required':['price'],'properties':{'price':{'type':'number'}}}}}}

class FakeTransport:
    def __init__(self,spec=None): self.calls=[]; self.spec=spec or fixture_spec()
    def get(self,base,path,limit):
        self.calls.append((base,path)); assert base in (TARGET_URL,REFERENCE_URL)
        if path=='/openapi.json': return 200,self.spec,True
        broken=base==TARGET_URL
        return 200,{'/health':{'status':'ok'},'/product':{'price':'19.99' if broken else 19.99},'/inventory':{'available':'unknown' if broken else 12}}[path],True
    def close(self): pass


def params(mode='deterministic'):
    return {'mode':mode,'target':TARGET_URL,'baseline':REFERENCE_URL,'spec_path':'/openapi.json','depth':'extended','goal':'contracts'}


def test_external_deterministic_regressions(tmp_path):
    t=FakeTransport(); r=cc.execute_custom(params(),tmp_path,t)
    assert r['status']=='completed' and len(r['checks'])==3 and len(r['findings'])==2
    assert r['total_operations']==3 and r['covered_operations']==3 and len(r['requests'])==8
    assert r['request_count_including_discovery']==9
    assert all(f['classification']=='New regression' for f in r['findings'])
    assert all(path in ['/openapi.json','/health','/inventory','/product'] for _,path in t.calls)
    assert r['transport']=='public_https_pinned_ipv4'


def test_external_unsupported_schema_skipped_not_a_bug(tmp_path):
    spec=fixture_spec(); spec['paths']['/inventory']['get']=operation({'type':'string','pattern':'(a+)+$'})
    spec['paths']['/product']['get']=operation({'$ref':'https://private.example/schema'})
    r=cc.execute_custom(params(),tmp_path,FakeTransport(spec))
    assert r['status']=='completed' and len(r['checks'])==1 and not r['findings'] and len(r['skipped'])==2


def test_external_transport_failure_not_a_bug(tmp_path):
    class T(FakeTransport):
        def get(self,base,path,limit):
            if path!='/openapi.json': raise OSError('timeout')
            return super().get(base,path,limit)
    r=cc.execute_custom(params(),tmp_path,T())
    assert r['status']=='failed' and not r['findings'] and len(r['skipped'])==3


def test_external_sdk_plan_uses_no_network_tools(monkeypatch,tmp_path):
    class Agent:
        def __init__(self,**opts):
            self.opts=opts; assert opts['tools']==[] and 'forced_tools' not in opts
            assert 'api.example.com' not in opts['instructions'] and 'Catalog:' in opts['instructions']
        def __enter__(self): return self
        def __exit__(self,*a): pass
        def run(self,*a,**kw): return types.SimpleNamespace(run_id='mock',output=self.opts['output_type'](selection=['C02','C03']),metadata={'tool_calls_count':0})
    monkeypatch.setitem(sys.modules,'openminion',types.SimpleNamespace(Agent=Agent))
    monkeypatch.setattr(cc,'version',lambda _: '0.1.25')
    r=cc.execute_custom(params('agent'),tmp_path,FakeTransport())
    assert r['status']=='completed' and len(r['checks'])==2 and len(r['findings'])==2
    assert r['model']['selection_source']=='sdk_structured_plan'


def test_external_invalid_sdk_plan_uses_only_deterministic_catalog(monkeypatch,tmp_path):
    class Agent:
        def __init__(self,**opts): self.opts=opts
        def __enter__(self): return self
        def __exit__(self,*a): pass
        def run(self,*a,**kw): return types.SimpleNamespace(run_id='mock',output=self.opts['output_type'](selection=['C01','C01']) if 'output_type' in self.opts else None,text='C01,C01',metadata={})
    monkeypatch.setitem(sys.modules,'openminion',types.SimpleNamespace(Agent=Agent)); monkeypatch.setattr(cc,'version',lambda _: '0.1.25')
    t=FakeTransport(); r=cc.execute_custom(params('agent'),tmp_path,t)
    assert r['status']=='completed' and len(r['checks'])==3
    assert r['execution_mode']=='deterministic_fallback' and not r['model']['ai_selection_succeeded']
    assert r['model']['selection_source']=='deterministic_fallback'
    assert all(t[1] in ('/openapi.json','/health','/inventory','/product') for t in t.calls)


def test_custom_route_admission(monkeypatch):
    calls=[]; monkeypatch.setattr(serverless.rate_limit,'ready',lambda:True)
    monkeypatch.setattr(serverless.rate_limit,'reserve',lambda req:calls.append('reserve'))
    monkeypatch.setattr(serverless,'cloud_run',lambda p:{'target':p.target,'baseline':p.baseline,'mode':p.mode,'goal':p.goal})
    with TestClient(serverless.app) as c:
        data={'environment':'custom','target':TARGET_URL,'mode':'deterministic'}
        assert c.post('/api/runs',json=data).status_code==400
        assert c.post('/api/runs',json={**data,'authorized':True,'target':'https://127.0.0.1'}).status_code==400
        assert c.post('/api/runs',json={**data,'authorized':True,'token':'x'}).status_code==400
        assert not calls
        r=c.post('/api/runs',json={**data,'authorized':True})
        assert r.status_code==200 and r.json()['baseline']=='' and r.json()['goal']=='contracts' and calls==['reserve']
        monkeypatch.setattr(serverless.rate_limit,'ready',lambda:False)
        assert c.post('/api/runs',json={**data,'authorized':True}).status_code==503
        assert calls==['reserve']


def test_external_clean_control(tmp_path):
    p=params();p['target']=REFERENCE_URL;p['baseline']=REFERENCE_URL
    r=cc.execute_custom(p,tmp_path,FakeTransport())
    assert r['status']=='completed' and len(r['checks'])==3 and all(c['passed'] for c in r['checks']) and not r['findings']


def test_external_non_reproducible_failure_not_confirmed(tmp_path):
    class T(FakeTransport):
        def get(self,base,path,limit):
            if base==TARGET_URL and path=='/product' and (base,path) in self.calls:
                self.calls.append((base,path));return 200,{'price':19.99},True
            return super().get(base,path,limit)
    r=cc.execute_custom(params(),tmp_path,T())
    assert len(r['findings'])==1 and not next(c for c in r['checks'] if c['name']=='contract:/product')['confirmed']


def test_external_budget_shared_with_demo_ai(monkeypatch):
    from collections import defaultdict
    from regressai import rate_limit as rl
    for k in ('VERCEL','VERCEL_ENV','UPSTASH_REDIS_REST_URL','UPSTASH_REDIS_REST_TOKEN','KV_REST_API_URL','KV_REST_API_TOKEN'):
        monkeypatch.delenv(k,raising=False)
    monkeypatch.setattr(rl,'_local_day',None);monkeypatch.setattr(rl,'_local_counts',defaultdict(int));monkeypatch.setattr(rl,'_local_cooldowns',{})
    monkeypatch.setattr(serverless,'cloud_ready',lambda:True)
    monkeypatch.setattr(serverless,'cloud_run',lambda p:{'status':'completed'})
    with TestClient(serverless.app) as c:
        data={'environment':'custom','authorized':True,'target':TARGET_URL,'mode':'deterministic'}
        assert c.post('/api/runs',json=data).status_code==200
        assert c.post('/api/runs',json=data).status_code==429
        assert c.post('/api/runs',json={'mode':'agent'}).status_code==429
        assert c.post('/api/runs',json={}).status_code==200


def test_response_status_range(tmp_path):
    doc=fixture_spec()
    r=doc['paths']['/health']['get']['responses'];r['2XX']=r.pop('200')
    out=cc.execute_custom(params(),tmp_path,FakeTransport(doc))
    assert out['status']=='completed' and next(c for c in out['checks'] if c['name']=='contract:/health')['passed']


def test_external_sdk_recovers_with_fresh_plan(monkeypatch,tmp_path):
    sessions=[]
    class Agent:
        def __init__(self,**opts): self.opts=opts; sessions.append(opts['session_id'])
        def __enter__(self): return self
        def __exit__(self,*a): pass
        def run(self,*a,**kw):
            if len(sessions)==1: raise RuntimeError('private provider payload')
            assert 'output_type' not in self.opts
            return types.SimpleNamespace(run_id='retry',text='C02',metadata={'llm_calls_count':2})
    monkeypatch.setitem(sys.modules,'openminion',types.SimpleNamespace(Agent=Agent)); monkeypatch.setattr(cc,'version',lambda _: '0.1.25')
    r=cc.execute_custom(params('agent'),tmp_path,FakeTransport())
    assert r['status']=='completed' and len(r['checks'])==1 and len(set(sessions))==2
    assert r['model']['attempts']==2 and r['model']['selection_source']=='sdk_text_plan'
    assert r['model']['turns'][0]['error_code']=='sdk_error' and r['model']['turns'][1]['status']=='validated'
    assert 'private provider payload' not in json.dumps(r)


def test_external_sdk_rate_limit_does_not_retry(monkeypatch,tmp_path):
    sessions=[]
    class Agent:
        def __init__(self,**opts): sessions.append(opts['session_id'])
        def __enter__(self): return self
        def __exit__(self,*a): pass
        def run(self,*a,**kw): raise RuntimeError('429 rate limit private payload')
    monkeypatch.setitem(sys.modules,'openminion',types.SimpleNamespace(Agent=Agent)); monkeypatch.setattr(cc,'version',lambda _: '0.1.25')
    t=FakeTransport(); r=cc.execute_custom(params('agent'),tmp_path,t)
    assert r['status']=='completed' and len(sessions)==1 and len(r['checks'])==3 and len(r['findings'])==2
    assert r['execution_mode']=='deterministic_fallback' and not r['model']['ai_selection_succeeded']
    assert r['model']['turns'][0]['error_code']=='provider_rate_limit'
    assert 'private payload' not in json.dumps(r) and len(t.calls)==9


def test_external_sdk_invalid_plan_then_valid(monkeypatch,tmp_path):
    sessions=[]
    class Agent:
        def __init__(self,**opts): self.opts=opts; sessions.append(opts['session_id'])
        def __enter__(self): return self
        def __exit__(self,*a): pass
        def run(self,*a,**kw):
            ids=['C99'] if len(sessions)==1 else ['C01']
            return types.SimpleNamespace(run_id=str(len(sessions)),output=self.opts['output_type'](selection=ids) if 'output_type' in self.opts else None,text=','.join(ids),metadata={'llm_calls_count':1})
    monkeypatch.setitem(sys.modules,'openminion',types.SimpleNamespace(Agent=Agent)); monkeypatch.setattr(cc,'version',lambda _: '0.1.25')
    r=cc.execute_custom(params('agent'),tmp_path,FakeTransport())
    assert r['status']=='completed' and len(r['checks'])==1 and r['model']['usage']['llm_calls_count']==2
    assert r['model']['turns'][0]['error_code']=='invalid_plan'


@pytest.mark.parametrize('bad',['C01,C01','C99','C01,C02,C03','I choose C01','{"selection":["C01"],"extra":true}','{"selection":["C01"],"selection":["C02"]}','{"selection":[1]}','C01, https://example.com',''])
def test_text_plan_rejects_invalid_selection(bad):
    assert cc._text_selection(bad,{'C01':'/a','C02':'/b','C03':'/c'},2) is None

@pytest.mark.parametrize('text',['C02, C01','C02\nC01','["C02","C01"]','{"selection":["C02","C01"]}','```json\n{"selection":["C02","C01"]}\n```'])
def test_text_plan_accepts_only_bounded_exact_ids(text):
    assert cc._text_selection(text,{'C01':'/a','C02':'/b'},2)==['C02','C01']


def test_external_validation_error_recovers_via_text(monkeypatch,tmp_path):
    class AgentOutputValidationError(Exception): pass
    class Agent:
        def __init__(self,**opts): self.opts=opts
        def __enter__(self): return self
        def __exit__(self,*a): pass
        def run(self,*a,**kw):
            if 'output_type' in self.opts: raise AgentOutputValidationError('private rejected response')
            return types.SimpleNamespace(run_id='text-recovery',text='C02,C03',metadata={'llm_calls_count':1})
    monkeypatch.setitem(sys.modules,'openminion',types.SimpleNamespace(Agent=Agent)); monkeypatch.setattr(cc,'version',lambda _: '0.1.25')
    r=cc.execute_custom(params('agent'),tmp_path,FakeTransport())
    assert r['status']=='completed' and len(r['checks'])==2 and len(r['findings'])==2
    assert r['model']['selection_source']=='sdk_text_plan'
    assert r['model']['turns'][0]['error_code']=='sdk_output_validation'
    assert r['model']['turns'][1]['path']=='sdk_text_plan'
    assert 'private rejected response' not in json.dumps(r)


def test_exact_report_failure_recovers_deterministically_at_quick_depth(monkeypatch,tmp_path):
    class AgentOutputValidationError(Exception): pass
    class Agent:
        def __init__(self,**opts): self.opts=opts
        def __enter__(self): return self
        def __exit__(self,*a): pass
        def run(self,*a,**kw):
            if 'output_type' in self.opts: raise AgentOutputValidationError('rejected')
            return types.SimpleNamespace(run_id='real-shape',text='unusable reply',metadata={'llm_calls_count':1,'run_state':'completed'})
    monkeypatch.setitem(sys.modules,'openminion',types.SimpleNamespace(Agent=Agent)); monkeypatch.setattr(cc,'version',lambda _: '0.1.25')
    p=params('agent'); p['depth']='quick'; p['baseline']=''
    r=cc.execute_custom(p,tmp_path,FakeTransport())
    assert r['status']=='completed' and len(r['checks'])==2 and r['mode']=='agent'
    assert r['execution_mode']=='deterministic_fallback' and r['model']['selection_source']=='deterministic_fallback'
    assert r['model']['ai_selection_succeeded'] is False
    assert [t['error_code'] for t in r['model']['turns']]==['sdk_output_validation','invalid_plan']
    assert r['model']['selected_catalog_ids']==['C01','C02'] and r['model']['usage']['llm_calls_count']==1
    assert any(e['kind']=='FALLBACK' for e in r['events'])


def test_exact_raw_output_independently_validated(monkeypatch,tmp_path):
    class AgentOutputValidationError(Exception):
        raw_text='["C02","C03"]'
    class Agent:
        def __init__(self,**opts): pass
        def __enter__(self): return self
        def __exit__(self,*a): pass
        def run(self,*a,**kw): raise AgentOutputValidationError('private')
    monkeypatch.setitem(sys.modules,'openminion',types.SimpleNamespace(Agent=Agent)); monkeypatch.setattr(cc,'version',lambda _: '0.1.25')
    r=cc.execute_custom(params('agent'),tmp_path,FakeTransport())
    assert r['status']=='completed' and len(r['checks'])==2 and len(r['findings'])==2
    assert r['execution_mode']=='agent' and r['model']['selection_source']=='sdk_validated_raw_plan'
    assert r['model']['attempts']==1 and r['model']['ai_selection_succeeded'] is True
    assert r['model']['turns'][0]['status']=='validated_raw'


def test_fallback_with_no_completed_http_checks_is_not_success(monkeypatch,tmp_path):
    class Agent:
        def __init__(self,**opts): pass
        def __enter__(self): return self
        def __exit__(self,*a): pass
        def run(self,*a,**kw): return types.SimpleNamespace(run_id='mock',text='invalid',metadata={})
    class T(FakeTransport):
        def get(self,base,path,limit):
            if path!='/openapi.json': raise OSError('timeout')
            return super().get(base,path,limit)
    monkeypatch.setitem(sys.modules,'openminion',types.SimpleNamespace(Agent=Agent)); monkeypatch.setattr(cc,'version',lambda _: '0.1.25')
    r=cc.execute_custom(params('agent'),tmp_path,T())
    assert r['status']=='failed' and not r['checks'] and not r['findings']
    assert r['execution_mode']=='deterministic_fallback' and len(r['skipped'])==3


def versioned_json_operation(schema):
    return {'responses':{'200':{'content':{
        'text/plain; v=1.0':{'schema':schema},
        'application/json; v=1.0':{'schema':schema},
        'text/json; v=1.0':{'schema':schema},
    }}}}


def test_fakerestapi_failure_shape_replay(monkeypatch,tmp_path):
    # Match the versioned content keys and the selected C05,C03,C04
    # from the real failed report. Network and SDK are controlled here.
    paths=['Activities','Authors','Books','CoverPhotos','Users']
    schemas={name:{'type':'object','properties':{'id':{'type':'integer'}},'required':['id']} for name in paths}
    schemas['Books']['properties']['description']={'type':'string'}
    schemas['Users']['properties']['password']={'type':'string','nullable':True}
    spec={'openapi':'3.0.1','paths':{f'/api/v1/{name}':{'get':versioned_json_operation({'type':'array','items':{'$ref':f'#/components/schemas/{name}'}})} for name in paths},'components':{'schemas':schemas}}
    books=[{'id':i,'description':'x'*1500} for i in range(200)]
    assert 32*1024<len(json.dumps(books).encode())<cc.MAX_BODY
    users=[{'id':1,'password':'private-fixture-password'}]
    photos=[{'id':i} for i in range(200)]
    class T:
        def get(self,base,path,limit):
            value=spec if path=='/openapi.json' else {'Books':books,'Users':users,'CoverPhotos':photos}[path.split('/')[-1]]
            if len(json.dumps(value).encode())>limit: raise cc.Unsupported('Response exceeds byte budget.')
            return 200,value,True
        def close(self): pass
    class Agent:
        def __init__(self,**opts): self.opts=opts
        def __enter__(self): return self
        def __exit__(self,*a): pass
        def run(self,*a,**kw): return types.SimpleNamespace(run_id='replay',output=self.opts['output_type'](selection=['C05','C03','C04']),metadata={'llm_calls_count':2})
    monkeypatch.setitem(sys.modules,'openminion',types.SimpleNamespace(Agent=Agent)); monkeypatch.setattr(cc,'version',lambda _: '0.1.25')
    p=params('agent'); p.update(depth='standard',baseline='')
    r=cc.execute_custom(p,tmp_path,T())
    assert r['status']=='completed' and len(r['checks'])==3 and all(c['passed'] for c in r['checks'])
    assert not r['findings'] and not r['skipped'] and r['request_count_including_discovery']==4
    assert r['model']['selection_source']=='sdk_structured_plan'
    book=next(q for q in r['requests'] if q['path'].endswith('/Books'))
    assert book['body_truncated'] and book['body_item_count']==200 and len(book['body'])<200
    assert 'private-fixture-password' not in json.dumps(r)
    # An invalid item beyond the exported preview still causes a real finding.
    books[-1]['id']='not an integer'
    r=cc.execute_custom(p,tmp_path,T())
    assert r['status']=='completed' and len(r['findings'])==1
    assert next(c for c in r['checks'] if c['name'].endswith('/Books'))['confirmed']


def test_ambiguous_versioned_json_not_guessed():
    with pytest.raises(cc.Unsupported,match='Ambiguous'):
        cc.json_response_schema({'application/json; v=1':{'schema':{'type':'string'}},'application/json; v=2':{'schema':{'type':'number'}}})


def test_json_media_types_and_preference():
    schema={'type':'array','items':{'type':'integer'}}
    assert cc.json_response_schema({'application/problem+json; charset=UTF-8':{'schema':schema}})==schema
    assert cc.json_response_schema({'text/json; v=1.0':{'schema':schema}})==schema
    assert cc.json_response_schema({'text/plain':{'schema':schema}}) is None
    assert cc.json_response_schema({'application/json':{'schema':schema},'text/json':{'schema':{'type':'string'}}})==schema
