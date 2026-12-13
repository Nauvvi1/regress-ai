"""Vercel entry: stateless request/response, no background executor or persistent database."""
import os, sys, json, importlib.util, tempfile, subprocess, signal
import certifi
from pathlib import Path
from urllib.parse import urlsplit
from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field
from .cloud_engine import TARGET, BASELINE, GOALS, deterministic, make_engine, finish

from .cloud_provider import selected_provider
from . import rate_limit

app=FastAPI(title='RegressAI Vercel Edition',docs_url='/api/docs')
static=Path(__file__).parent/'static'
app.mount('/static',StaticFiles(directory=static),name='static')
ROOT=Path(__file__).resolve().parent.parent

def cloud_ready():
    try: provider=selected_provider()
    except ValueError: return False
    return bool(os.getenv(provider.key_env) and rate_limit.ready() and importlib.util.find_spec('openminion'))

class Start(BaseModel):
    target:str=TARGET; baseline:str=BASELINE; mode:str='deterministic'
    goal:str='explore'; depth:str='extended'
    spec_path:str='/openapi.json'; token:str=Field(default='',max_length=1); model:str=Field(default='',max_length=100); instructions:str=Field(default='',max_length=2000)

@app.get('/')
def index():return FileResponse(static/'index.html', headers={'Cache-Control':'no-cache, must-revalidate'})

@app.get('/api/config')
def config():
    try: provider=selected_provider()
    except ValueError: provider=None
    return {'target':TARGET,'baseline':BASELINE,'serverless':True,'sdk_installed':importlib.util.find_spec('openminion') is not None,'cloud_ready':cloud_ready(),'goals':list(GOALS),'model':provider.model if provider else '', 'provider':provider.name if provider else ''}

def check_origin(request):
    origin=request.headers.get('origin')
    if origin:
        # Browser same-origin only; no CORS access. Never trust a client-supplied forwarding header.
        if urlsplit(origin).netloc!=request.headers.get('host'):raise HTTPException(403,'Cross-origin run rejected')

def cloud_run(p):
    provider=selected_provider()
    with tempfile.TemporaryDirectory(prefix='regressai-') as name:
        root=Path(name);data=root/'.openminion';data.mkdir();
        # Explicit environment allowlist. Do not inherit Vercel deployment secrets or other provider credentials.
        env={k:os.environ[k] for k in ('PATH','LANG','LC_ALL','SSL_CERT_FILE','SSL_CERT_DIR','SYSTEMROOT','LD_LIBRARY_PATH') if k in os.environ}
        env.setdefault('SSL_CERT_FILE', certifi.where())
        env.update({'HOME':name,'TMPDIR':name,'XDG_CACHE_HOME':str(root/'cache'),'XDG_CONFIG_HOME':str(root/'config'),'XDG_DATA_HOME':str(root/'data'),'OPENMINION_HOME':name,'OPENMINION_DATA_ROOT':str(data),'REGRESSAI_PROVIDER':provider.name,provider.key_env:os.environ[provider.key_env],'PYTHONPATH':os.pathsep.join(dict.fromkeys([str(ROOT),*[str(Path(x).resolve()) for x in sys.path if x and Path(x).is_absolute()]])),'PYTHONUNBUFFERED':'1'})
        debug = not rate_limit.hosted() and os.getenv("REGRESSAI_DEBUG") == "1"
        if debug: env["REGRESSAI_DEBUG"] = "1"
        try:
            # Vercel and the supported macOS local preview are POSIX. Kill the worker
            # process group on timeout, so no SDK subprocess survives the request.
            args=[sys.executable,'-m','regressai.cloud_worker']
            with subprocess.Popen(args,cwd=name,env=env,stdin=subprocess.PIPE,text=True,stdout=subprocess.DEVNULL,stderr=None if debug else subprocess.DEVNULL,start_new_session=True) as proc:
                try:
                    proc.communicate(json.dumps({'goal':p.goal,'target':p.target,'baseline':p.baseline,'depth':p.depth}),timeout=235)
                except subprocess.TimeoutExpired:
                    os.killpg(proc.pid,signal.SIGKILL);proc.communicate();raise
                if proc.returncode==0 and (root/'report.json').is_file():return json.loads((root/'report.json').read_text())
            error='Cloud SDK worker failed to initialize or complete. Verify OpenMinion on Vercel.'
        except subprocess.TimeoutExpired:error='Cloud SDK exceeded 235 seconds; no completed report returned.'
        except (OSError,ValueError):error='Cloud SDK worker could not start or produced an invalid report.'
        e=make_engine(p.target,p.baseline)
        try:e.log('ERROR',error);return finish(e,'agent','failed',error)
        finally:e.close()

@app.post('/api/runs')
def start(p:Start,request:Request):
    check_origin(request)
    if p.target not in (TARGET,BASELINE) or p.baseline not in ('',TARGET,BASELINE) or p.spec_path!='/openapi.json' or p.token:raise HTTPException(400,'Hosted edition supports only the isolated demo lab.')
    if p.mode not in ('deterministic','agent'):raise HTTPException(400,'Invalid mode')
    if p.mode=='deterministic':return deterministic(p.target,p.baseline)
    if p.depth not in ('quick','standard','extended'):raise HTTPException(400,'Invalid investigation depth')
    if p.goal not in GOALS:raise HTTPException(400,'Invalid cloud goal')
    if not cloud_ready():raise HTTPException(503,'Cloud AI not configured. Deterministic demo remains available.')
    if p.model not in ('',selected_provider().model):raise HTTPException(400,'Invalid cloud model')
    rate_limit.reserve(request)
    return cloud_run(p)
