import types
import pytest
from fastapi.testclient import TestClient
from regressai import rate_limit as rl, serverless

@pytest.fixture(autouse=True)
def isolated(monkeypatch):
    for key in ('VERCEL','VERCEL_ENV','UPSTASH_REDIS_REST_URL','UPSTASH_REDIS_REST_TOKEN','KV_REST_API_URL','KV_REST_API_TOKEN'):
        monkeypatch.delenv(key,raising=False)
    monkeypatch.setattr(rl,'_local_day',None)
    monkeypatch.setattr(rl,'_local_counts',__import__('collections').defaultdict(int))
    monkeypatch.setattr(rl,'_local_cooldowns',{})
    monkeypatch.setenv('REGRESSAI_IP_DAILY_LIMIT','2')
    monkeypatch.setenv('REGRESSAI_GLOBAL_DAILY_LIMIT','3')
    monkeypatch.setenv('REGRESSAI_IP_COOLDOWN_SECONDS','240')
    monkeypatch.setattr(serverless,'cloud_ready',lambda:True)
    monkeypatch.setattr(serverless,'cloud_run',lambda p:{'status':'completed'})


def test_local_quota_and_deterministic_unaffected(monkeypatch):
    with TestClient(serverless.app) as c:
        data={'mode':'agent'}
        assert c.post('/api/runs',json=data).status_code==200
        r=c.post('/api/runs',json=data,headers={'x-forwarded-for':'192.0.2.2'})
        assert r.status_code==429 and 'wait' in r.json()['detail']
        rl._local_cooldowns.clear()
        assert c.post('/api/runs',json=data).status_code==200
        rl._local_cooldowns.clear()
        assert c.post('/api/runs',json=data).status_code==429
        assert c.post('/api/runs',json={}).json()['status']=='completed'


def test_global_budget():
    for ip in ('192.0.2.1','192.0.2.2','192.0.2.3'):
        rl.reserve(types.SimpleNamespace(client=types.SimpleNamespace(host=ip)))
    with pytest.raises(Exception) as e:
        rl.reserve(types.SimpleNamespace(client=types.SimpleNamespace(host='192.0.2.4')))
    assert e.value.status_code==429 and 'public AI budget' in e.value.detail


def test_vercel_no_redis_fails_closed(monkeypatch):
    monkeypatch.setenv('VERCEL','1')
    assert not rl.ready()
    with TestClient(serverless.app) as c:
        assert c.post('/api/runs',json={'mode':'agent'},headers={'x-vercel-forwarded-for':'192.0.2.1'}).status_code==503
        assert c.post('/api/runs',json={}).status_code==200


def test_redis_request_and_rejection(monkeypatch):
    monkeypatch.setenv('VERCEL','1')
    monkeypatch.setenv('KV_REST_API_URL','https://redis.example.invalid')
    monkeypatch.setenv('KV_REST_API_TOKEN','test-secret')
    calls=[]
    class Response:
        def raise_for_status(self): pass
        def json(self): return {'result':0 if len(calls)==1 else 1}
    class Client:
        def __init__(self,**kw): pass
        def __enter__(self): return self
        def __exit__(self,*args): pass
        def post(self,url,**kw):
            calls.append(kw);return Response()
    monkeypatch.setattr(rl.httpx,'Client',Client)
    assert rl.ready()
    with TestClient(serverless.app) as c:
        data={'mode':'agent'}
        h={'x-vercel-forwarded-for':'192.0.2.1','x-forwarded-for':'192.0.2.2'}
        assert c.post('/api/runs',json=data,headers=h).status_code==200
        assert c.post('/api/runs',json=data,headers={**h,'x-forwarded-for':'192.0.2.3'}).status_code==429
        assert c.post('/api/runs',json=data).status_code==503
    assert calls[0]['json'][:3]==['EVAL',rl.LUA,3]
    assert calls[0]['json'][3:6]==calls[1]['json'][3:6]
    assert '192.0.2.1' not in str(calls[0]['json'])
    assert calls[0]['headers']['Authorization']=='Bearer test-secret'
