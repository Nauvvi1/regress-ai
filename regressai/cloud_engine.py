"""Per-invocation ASGI lab. No network target, database or shared fixture state."""
from fastapi.testclient import TestClient
from .demo import make_lab
from .engine import Engine
from .agent import run_deterministic

LAB_ORIGIN='https://lab.regressai.invalid'
TARGET=LAB_ORIGIN+'/v2'
BASELINE=LAB_ORIGIN+'/v1'
GOALS={
    'contracts': 'Choose up to four concrete GET contract probes. Investigate response types and missing resources.',
    'lifecycle': 'Choose up to four order lifecycle and state consistency checks.',
    'validation': 'Choose up to four input validation, stock, idempotency or coupon checks.',
    'explore': 'Choose up to four diverse regression checks across the shop API, including business behavior.',
}
PROBES=('/products','/products/1','/health','/coupons/WELCOME','/products/999','/coupons/UNKNOWN')

def make_engine(target=TARGET,baseline=BASELINE):
    return Engine(target,baseline,client=TestClient(make_lab(),base_url=LAB_ORIGIN,follow_redirects=False),lab_urls=(TARGET,BASELINE))

def finish(engine,mode,status='completed',error='',model=None):
    r=engine.report(mode,status,error,model)
    r['transport']='in_process_asgi'
    r['evidence_note']='Actual HTTP request/response semantics via an isolated ASGI fixture, not internet traffic. For cURL replay locally start regressai.launch and replace https://lab.regressai.invalid with http://127.0.0.1:8001; use a fresh shared X-Lab-Run namespace for each sequence.'
    return r

def deterministic(target=TARGET,baseline=BASELINE):
    e=make_engine(target,baseline)
    try:
        e.discover();run_deterministic(e);return finish(e,'deterministic')
    finally:e.close()
