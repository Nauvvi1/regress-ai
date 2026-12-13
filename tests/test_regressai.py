import json, os, subprocess, sys, time
from pathlib import Path
import httpx, pytest
from fastapi.testclient import TestClient
from regressai.engine import Engine, DEFAULT_BASELINE, DEFAULT_TARGET, safe_path, allowed_target, custom_sequence, redact
from regressai.agent import run_deterministic
from regressai.web import app

@pytest.fixture(scope='session',autouse=True)
def lab():
    proc=subprocess.Popen([sys.executable,'-m','uvicorn','regressai.demo:app','--host','127.0.0.1','--port','8001'],stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
    try:
        for _ in range(60):
            if proc.poll() is not None: pytest.fail('Lab port 8001 unavailable')
            try:
                if httpx.get(DEFAULT_BASELINE+'/health',timeout=.3).status_code==200: break
            except httpx.HTTPError: time.sleep(.1)
        else: pytest.fail('Lab did not start')
        yield
    finally: proc.terminate(); proc.wait(timeout=10)

@pytest.fixture
def engine():
    e=Engine(DEFAULT_TARGET,DEFAULT_BASELINE);e.discover();yield e;e.close()

def test_lab_detects_all_seeded_regressions(engine):
    run_deterministic(engine);r=engine.report('deterministic')
    assert len(r['checks'])==12
    assert len(r['findings'])==7
    assert r['covered_operations']==r['total_operations']==8
    assert len(r['requests'])==45
    assert all(f['classification']=='New regression' and f['reproduced']=='2/2' for f in r['findings'])
    assert all(c['baseline_passed'] for c in r['checks'])

def test_reference_is_clean():
    e=Engine(DEFAULT_BASELINE);e.discover();run_deterministic(e)
    assert len(e.checks)==12 and not e.findings;e.close()

def test_model_authored_hypothesis(engine):
    steps=[{'method':'POST','path':'/orders','body':{'product_id':1,'quantity':2}}, {'method':'GET','path':'/orders/{$0.body.id}'}]
    assertion={'left':'$1.body.quantity','op':'eq','right':'$0.body.quantity'}
    r=custom_sequence(engine,'quantity-preserved',json.dumps(steps),json.dumps(assertion));assert not r['passed'] and r['confirmed'] and r['baseline_passed']
    assert len(engine.requests)==6

def test_bad_hypothesis_not_confirmed(engine):
    r=custom_sequence(engine,'wrong expectation',json.dumps([{'method':'GET','path':'/health'}]),json.dumps({'left':'$0.status','op':'eq','right':404}));assert not r['passed'] and not r['confirmed'] and not engine.findings

@pytest.mark.parametrize('path',['//evil.test','/../admin','/a/%2e%2e/b','/a?token=foo','https://evil.test'])
def test_path_guard(path):
    with pytest.raises(ValueError):safe_path(path)

def test_unauthorized_target():
    with pytest.raises(ValueError):allowed_target('https://example.com')

def test_unknown_operation(engine):
    with pytest.raises(ValueError):engine.probe('/not-in-contract')

def test_redaction():assert redact({'token':'a','nested':[{'Authorization':'b','value':2}]})=={'token':'[REDACTED]','nested':[{'Authorization':'[REDACTED]','value':2}]}

def test_api_history_and_exports(tmp_path,monkeypatch):
    monkeypatch.setenv('REGRESSAI_DB',str(tmp_path/'runs.db'))
    with TestClient(app) as c:
        assert c.get('/').status_code==200
        assert c.get('/static/app.js').status_code==200
        assert c.post('/api/runs',json={'authorized':False}).status_code==400
        assert c.post('/api/runs',json={'authorized':True},headers={'Origin':'https://evil.test'}).status_code==403
        response=c.post('/api/runs',json={'authorized':True,'mode':'deterministic'});assert response.status_code==202
        rid=response.json()['id']
        for _ in range(100):
            r=c.get('/api/runs/'+rid).json()
            if r['status']!='running':break
            time.sleep(.05)
        assert r['status']=='completed',r
        assert len(r['findings'])==7 and c.get('/api/runs').json()[0]['id']==rid
        for fmt in ('json','md','xml','html'):
            export=c.get(f'/api/runs/{rid}/export/{fmt}');assert export.status_code==200 and 'attachment' in export.headers['content-disposition']
        assert c.get(f'/api/runs/{rid}/export/xml').text.count('<failure')==7
