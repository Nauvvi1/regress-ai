#!/usr/bin/env python3
"""Matched OpenMinion diagnostic: same selection task, CSV string versus list[str].
Run from RegressAI project root. No app modifications, no writes to real API.
Only sanitized diagnostic records are archived. These are not QA findings.
"""
import argparse
import hashlib
import importlib.metadata
import json
import os
import re
import signal
import subprocess
import sys
import tempfile
import time
import uuid
import zipfile
from datetime import datetime, timezone
from pathlib import Path

CATALOG = ['health', 'products', 'orders']
GOAL = 'Select exactly health and products by calling run_checks once. Do not answer before calling the tool.'
INSTRUCTIONS = 'Choose from the catalog health, products, orders. Use run_checks exactly once to select IDs, then answer briefly. Follow the selection argument schema.'
METADATA_KEYS = ('llm_calls_count','tool_calls_count','tool_execution_count','total_input_tokens_used','total_output_tokens_used','elapsed_ms','turn_duration_ms','tool_verified','tool_loop_termination_reason','finish_reason','run_state','inference_steps','brain_status')
SECRETS = ('GROQ_API_KEY','OPENROUTER_API_KEY','UPSTASH_REDIS_REST_TOKEN','KV_REST_API_TOKEN','REGRESSAI_ACCESS_CODE')

def utc(): return datetime.now(timezone.utc).isoformat()
def scrub(text):
    for key in SECRETS:
        value=os.getenv(key,'')
        if len(value)>=4: text=text.replace(value,'[REDACTED]')
    text=re.sub(r'\b(?:gsk_|sk-or-v1-)[A-Za-z0-9_-]+','[REDACTED]',text)
    text=re.sub(r'(?i)(Bearer\s+)[A-Za-z0-9_.-]{16,}',r'\1[REDACTED]',text)
    for path in (str(Path.cwd()),str(Path.home()),os.getenv('REGRESSAI_DIAG_PROJECT','')):
        if len(path)>1: text=text.replace(path,'[LOCAL_PATH]')
    return text

def write(path,value): path.write_text(scrub(json.dumps(value,indent=2,ensure_ascii=False))+'\n',encoding='utf-8')

def sdk_child(kind):
    from openminion import Agent, tool
    from regressai.cloud_worker import configuration
    root=Path.cwd(); calls=[]
    result_record={'kind':'sdk','encoding':kind,'started':utc(),'sdk_version':importlib.metadata.version('openminion')}
    if kind=='csv':
        @tool(min_scope='READ_ONLY',idempotent=True)
        def run_checks(selection: str) -> str:
            """Select catalog IDs from health, products, orders as a comma-separated string. Return simulated status only."""
            calls.append({'selection':selection})
            selected=[x.strip() for x in selection.split(',')]
            return json.dumps({'selected':selected,'diagnostic_only':True})
    else:
        @tool(min_scope='READ_ONLY',idempotent=True)
        def run_checks(selection: list[str]) -> str:
            """Select catalog IDs from health, products, orders as an array of strings. Return simulated status only."""
            calls.append({'selection':selection})
            return json.dumps({'selected':selection,'diagnostic_only':True})
    tool_fn=run_checks
    name='run_checks'
    instructions=INSTRUCTIONS
    goal=GOAL
    result_record.update({'instructions':instructions,'goal':goal,'forced_tools':[name]})
    t=time.monotonic()
    try:
        cfg=configuration(root)
        public_cfg=json.loads(cfg.read_text());provider=public_cfg['providers']['groq']
        result_record['profile']={k:provider.get(k) for k in ('model','temperature','max_tokens','timeout_seconds','tool_call_strategy')}
        with Agent(instructions=instructions,tools=[tool_fn],forced_tools=[name],config_path=str(cfg),session_id='diagnostic-'+uuid.uuid4().hex) as agent:
            result=agent.run(goal,timeout_seconds=180)
        meta=getattr(result,'metadata',{}) or {}
        result_record['metadata']={k:meta[k] for k in METADATA_KEYS if k in meta and isinstance(meta[k],(str,int,float,bool))}
        result_record['run_id']=str(getattr(result,'run_id','') or '')[:100]
        result_record['run_state']=str(getattr(result,'run_state','') or '')[:100]
        raw=calls[0].get('selection') if len(calls)==1 else None
        if kind=='csv' and isinstance(raw,str): normalized=[x.strip() for x in raw.split(',')]
        elif kind=='array' and isinstance(raw,list) and all(isinstance(x,str) for x in raw): normalized=raw
        else: normalized=[]
        result_record['normalized_selection']=normalized
        result_record['passed']=len(calls)==1 and sorted(normalized)==['health','products']
    except Exception as exc:
        result_record['error']=f'{type(exc).__name__}: {exc}';result_record['passed']=False
    result_record['actual_python_calls']=calls;result_record['seconds']=round(time.monotonic()-t,3);result_record['finished']=utc()
    write(root/'diagnostic.json',result_record)

def sdk(root,kind):
    import certifi
    t=time.monotonic()
    name=kind
    with tempfile.TemporaryDirectory(prefix='regressai-diagnostic-') as tmp:
        folder=Path(tmp);data=folder/'.openminion';data.mkdir()
        env={k:os.environ[k] for k in ('PATH','LANG','LC_ALL','SSL_CERT_FILE','SSL_CERT_DIR','SYSTEMROOT','LD_LIBRARY_PATH') if k in os.environ}
        env.setdefault('SSL_CERT_FILE',certifi.where())
        env.update({'HOME':tmp,'TMPDIR':tmp,'XDG_CACHE_HOME':str(folder/'cache'),'XDG_CONFIG_HOME':str(folder/'config'),'XDG_DATA_HOME':str(folder/'data'),'OPENMINION_HOME':tmp,'OPENMINION_DATA_ROOT':str(data),'REGRESSAI_PROVIDER':'groq','GROQ_API_KEY':os.environ['GROQ_API_KEY'],'PYTHONPATH':os.pathsep.join(dict.fromkeys([str(root),*[str(Path(x).resolve()) for x in sys.path if x and Path(x).is_absolute()]])),'REGRESSAI_DIAG_PROJECT':str(root),'PYTHONUNBUFFERED':'1'})
        with subprocess.Popen([sys.executable,str(Path(__file__).resolve()),'--child',kind],cwd=folder,env=env,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,start_new_session=True) as proc:
            try: proc.wait(timeout=215)
            except subprocess.TimeoutExpired:
                os.killpg(proc.pid,signal.SIGKILL);proc.wait()
                return {'case':name,'passed':False,'error':'Diagnostic subprocess timeout (215 s)','seconds':round(time.monotonic()-t,3)}
            except KeyboardInterrupt:
                os.killpg(proc.pid,signal.SIGKILL);proc.wait();raise
            if proc.returncode==0 and (folder/'diagnostic.json').is_file():return json.loads((folder/'diagnostic.json').read_text())
            return {'case':name,'passed':False,'error':f'Diagnostic subprocess did not return JSON; exit {proc.returncode}','seconds':round(time.monotonic()-t,3)}

def main():
    ap=argparse.ArgumentParser(description=__doc__);ap.add_argument('--pause',type=int,default=90);ap.add_argument('--child',choices=['csv','array'],help=argparse.SUPPRESS);args=ap.parse_args()
    if args.child: sdk_child(args.child);return 0
    if args.pause<65:ap.error('--pause must be >=65 seconds')
    root=Path.cwd().resolve()
    if not (root/'regressai/cloud_worker.py').is_file():ap.error('Run from RegressAI repository root')
    if os.getenv('VERCEL') or os.getenv('VERCEL_ENV'):ap.error('Local use only')
    sys.path.insert(0,str(root))
    from dotenv import load_dotenv
    load_dotenv(root/'.env',override=False)
    if os.getenv('VERCEL') or os.getenv('VERCEL_ENV'):ap.error('Local use only')
    os.environ['REGRESSAI_PROVIDER']='groq'
    if not os.getenv('GROQ_API_KEY'):ap.error('GROQ_API_KEY missing from .env or environment')
    from regressai.cloud_provider import selected_provider
    model=selected_provider().model
    out=root.parent/('regressai-sdk-matched-'+datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ'));out.mkdir()
    cases=['M01-array','M02-csv','M03-csv','M04-array']
    write(out/'manifest.json',{'started':utc(),'model':model,'provider':'groq','sdk_version':importlib.metadata.version('openminion'),'pause_after_finish':args.pause,'worker_sha256':hashlib.sha256((root/'regressai/cloud_worker.py').read_bytes()).hexdigest(),'plan':cases,'note':'Matched pilot with ABBA order and fresh sessions. Same model, SDK configuration, tool name, instructions, task and expected IDs; argument schema and encoding-specific description differ. Two trials per encoding are exploratory, not statistical proof. No app changes.'})
    results=[];stop=None
    try:
        for i,name in enumerate(cases):
            if stop:r={'case':name,'status':'not_run','reason':stop}
            else:
                if i: print(f'Waiting {args.pause}s after previous diagnostic...',flush=True);time.sleep(args.pause)
                print(name,flush=True)
                r=sdk(root,name.split('-',1)[1]);r['case']=name
                r['status']='passed' if r.get('passed') else 'failed'
                if r.get('http_status')==429 or re.search(r'429|rate.limit|quota.exceeded',str(r.get('error','')),re.I):stop='Provider rate limit reached; remaining cases not executed'
            results.append(r);write(out/(name+'.json'),r);print(' ',r['status'],r.get('seconds',''),scrub(str(r.get('error','')))[:400],flush=True)
    except KeyboardInterrupt:print('Interrupted; preserving evidence.',flush=True)
    finally:
        seen={r['case'] for r in results}
        for name in cases:
            if name not in seen: results.append({'case':name,'status':'not_run','reason':'Interrupted before completion'})
        write(out/'summary.json',results);
        write(out/'comparison.json',{kind:{'planned':2,'attempted':sum(r.get('status') in ('passed','failed') for r in results if r['case'].endswith('-'+kind)),'passed':sum(r.get('status')=='passed' for r in results if r['case'].endswith('-'+kind))} for kind in ('array','csv')});(out/'diagnostic.py').write_bytes(Path(__file__).read_bytes())
        write(out/'SHA256SUMS.json',{p.name:hashlib.sha256(p.read_bytes()).hexdigest() for p in out.iterdir() if p.is_file()})
        archive=out.with_suffix('.zip')
        with zipfile.ZipFile(archive,'w',zipfile.ZIP_DEFLATED) as z:
            for p in sorted(out.iterdir()):z.write(p,out.name+'/'+p.name)
        print('Archive:',archive,flush=True)
    return 0 if all(r.get('status')=='passed' for r in results) else 1

if __name__=='__main__':raise SystemExit(main())
