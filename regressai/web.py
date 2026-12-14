import os, threading, uuid, json, html, importlib.util
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor
from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field
from .engine import Engine, allowed_target, DEFAULT_TARGET, DEFAULT_BASELINE, now
from .agent import run_agent, run_deterministic
from . import store
from xml.etree.ElementTree import Element, SubElement, tostring

app=FastAPI(title='RegressAI',docs_url='/api/docs'); static=Path(__file__).parent/'static'; app.mount('/static',StaticFiles(directory=static),name='static')
executor=ThreadPoolExecutor(max_workers=1); active={}; lock=threading.Lock()
class Start(BaseModel):
    target:str=DEFAULT_TARGET; baseline:str=DEFAULT_BASELINE; spec_path:str='/openapi.json'; instructions:str=Field(default='Investigate order lifecycle and compare with baseline.',max_length=2000); token:str=Field(default='',max_length=3000); model:str=Field(default='',max_length=150); mode:str='agent'; authorized:bool=False
@app.get('/')
def index(): return FileResponse(static/'local.html', headers={'Cache-Control':'no-cache'})
@app.get('/api/config')
def config(): return {'target':DEFAULT_TARGET,'baseline':DEFAULT_BASELINE,'sdk_installed':importlib.util.find_spec('openminion') is not None}
@app.get('/api/runs')
def runs(): return store.history()
@app.post('/api/runs',status_code=202)
def start(payload:Start,request:Request):
    # Local single-user application; reject browser cross-origin writes.
    origin=request.headers.get('origin')
    if origin and origin.rstrip('/')!=str(request.base_url).rstrip('/'): raise HTTPException(403,'Cross-origin run rejected')
    if not payload.authorized: raise HTTPException(400,'Confirm authorization before testing.')
    if payload.mode not in ('agent','deterministic'): raise HTTPException(400,'Invalid mode')
    try:
        engine=Engine(payload.target,payload.baseline,payload.spec_path,payload.token)
    except ValueError as exc: raise HTTPException(400,str(exc))
    with lock:
        if any(x['status']=='running' for x in active.values()): engine.close(); raise HTTPException(409,'One run at a time')
        active[engine.run_id]={'id':engine.run_id,'status':'running','mode':payload.mode,'events':[],'started':engine.started}
    def notify(event):
        with lock: active[engine.run_id]['events'].append(event)
    engine.notify=notify
    def work():
        status='completed'; error=''; model=None
        try:
            engine.discover()
            if payload.mode=='agent': model=run_agent(engine,payload.instructions,payload.model)
            else: run_deterministic(engine)
        except Exception as exc:
            status='failed'; error=f'{type(exc).__name__}: {str(exc)[:500]}'
            if payload.token: error=error.replace(payload.token,'[REDACTED]')
            engine.log('ERROR',error)
        finally:
            engine.close(); report=engine.report(payload.mode,status,error,model)
            try: store.save(report)
            finally:
                with lock: active.pop(engine.run_id,None)
    executor.submit(work)
    return {'id':engine.run_id,'status':'running'}
@app.get('/api/runs/{run_id}')
def read(run_id:str):
    with lock:
        if run_id in active: return {**active[run_id],'events':list(active[run_id]['events'])}
    result=store.get(run_id)
    if result is None: raise HTTPException(404,'Run not found')
    return result

def markdown(r):
    lines=['# RegressAI run',f"Mode: {r['mode']} | Status: {r['status']}",f"Target: {r['target']}",f"Reference: {r['baseline'] or 'None'}",f"Checks: {len(r['checks'])} | Findings: {len(r['findings'])}", '']
    if r['error']: lines+=['Error: '+r['error'],'']
    for f in r['findings']:
        lines += [f"## {f['id']} - {f['title']}",f"{f['severity']} | {f['classification']}",f"Expected: {f['expected']}",f"Actual: {f['actual']}",f"Reproduced: {f['reproduced']}", 'Evidence:']
        for e in f['evidence']: lines += [f"- {e['method']} {e['base']}{e['path']} ({e['status']})",'```sh',e['curl'],'```']
    return '\n'.join(lines)+'\n'
def junit(r):
    suite=Element('testsuite',name='RegressAI',tests=str(len(r['checks'])),failures=str(sum(not c['passed'] for c in r['checks'])),errors='0')
    for c in r['checks']:
        case=SubElement(suite,'testcase',name=c['name'],classname=c['category'])
        if not c['passed']: SubElement(case,'failure',message=c['actual']).text=c['actual']
    return tostring(suite,encoding='utf-8',xml_declaration=True)
@app.get('/api/runs/{run_id}/export/{fmt}')
def export(run_id:str,fmt:str):
    r=store.get(run_id)
    if not r: raise HTTPException(404,'Completed run not found')
    if fmt=='json': content=json.dumps(r,indent=2); media='application/json'
    elif fmt=='md': content=markdown(r); media='text/markdown'
    elif fmt=='xml': content=junit(r); media='application/xml'
    elif fmt=='html': content='<html><meta charset="utf-8"><title>RegressAI report</title><body><pre style="white-space:pre-wrap;font:15px system-ui">'+html.escape(markdown(r))+'</pre></body></html>'; media='text/html'
    else: raise HTTPException(400,'Unsupported format')
    return Response(content,media_type=media,headers={'Content-Disposition':f'attachment; filename="regressai-{run_id}.{fmt}"'})
