#!/usr/bin/env python3
"""RegressAI evidence collector v3 (v0.2.7 compatible). Run from repository root in its venv.
Local API route via TestClient; real cloud runs use the unmodified worker subprocess.
No external API targets, no credentials/config dumps, no live Redis, no UI automation.
"""
import argparse
import csv
import hashlib
import importlib.metadata as md
import json
import os
import platform
import re
import subprocess
import sys
import time
import zipfile
from datetime import datetime, timezone
from pathlib import Path

SEEDS = {'contract:/products/1', 'negative_quantity', 'stock_limit', 'duplicate_order',
         'read_after_write', 'cancelled_order_payment', 'unknown_coupon'}
LIMITS = {'quick': 2, 'standard': 3, 'extended': 4}
CLOUD_SECRET_NAMES = ('GROQ_API_KEY','OPENROUTER_API_KEY','UPSTASH_REDIS_REST_TOKEN','KV_REST_API_TOKEN','REGRESSAI_ACCESS_CODE')
REDIS_ENV = ('UPSTASH_REDIS_REST_URL','UPSTASH_REDIS_REST_TOKEN','KV_REST_API_URL','KV_REST_API_TOKEN')

def utc():
    return datetime.now(timezone.utc).isoformat()

def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()

def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--offline', action='store_true', help='Only pytest and deterministic/control cases; no real model requests.')
    ap.add_argument('--full', action='store_true', help='All 12 depth/goal pairs plus repeat and clean control (14 AI calls, more quota).')
    ap.add_argument('--pause', type=int, default=75, help='Idle seconds AFTER each cloud run completes (minimum 65).')
    ap.add_argument('--cases', help='Comma-separated case IDs from the original core plan, e.g. A02,A03,A04. Does not rerun other cases.')
    ap.add_argument('--prior', type=Path, help='Original evidence ZIP. Verify hashes and require matching application sources before continuing; never merge or overwrite reports.')
    args = ap.parse_args()
    if args.pause < 65: ap.error('--pause must be >=65')
    if args.cases and (args.offline or args.full): ap.error('--cases uses the core plan only')
    root = Path.cwd().resolve()
    if not (root/'regressai/cloud_worker.py').is_file() or not (root/'app.py').is_file():
        ap.error('Run from the RegressAI repository root, not Downloads.')
    if os.getenv('VERCEL') == '1' or os.getenv('VERCEL_ENV'):
        ap.error('Local use only; do not run in a hosted function.')
    sys.path.insert(0,str(root))
    from dotenv import load_dotenv
    load_dotenv(root/'.env', override=False)
    if os.getenv('VERCEL') == '1' or os.getenv('VERCEL_ENV'):
        ap.error('Local use only; Vercel environment detected.')
    secrets = [os.getenv(k,'') for k in CLOUD_SECRET_NAMES if os.getenv(k)]
    def scrub(s):
        for secret in sorted(secrets,key=len,reverse=True):
            if len(secret)>=4: s=s.replace(secret,'[REDACTED]')
        s=re.sub(r'\b(?:gsk_|sk-or-v1-)[A-Za-z0-9_-]+','[REDACTED]',s)
        s=re.sub(r'(?i)(Bearer\s+)[A-Za-z0-9_.-]{16,}',r'\1[REDACTED]',s)
        s=s.replace(str(root),'[PROJECT_ROOT]').replace(str(Path.home()),'[HOME]')
        return s
    def dump(p,obj):
        p.write_text(scrub(json.dumps(obj,indent=2,ensure_ascii=False))+'\n',encoding='utf-8')
    # Local-only overrides in THIS Python process; do not modify .env or shared Redis.
    for key in REDIS_ENV: os.environ.pop(key,None)
    os.environ.update(REGRESSAI_PROVIDER='groq',REGRESSAI_IP_COOLDOWN_SECONDS='1',
                      REGRESSAI_IP_DAILY_LIMIT='30',REGRESSAI_GLOBAL_DAILY_LIMIT='30',REGRESSAI_DEBUG='0')
    if args.offline:
        for key in CLOUD_SECRET_NAMES: os.environ.pop(key,None)
    import certifi
    os.environ.setdefault('SSL_CERT_FILE',certifi.where())
    from fastapi.testclient import TestClient
    from regressai.cloud_engine import TARGET, BASELINE
    from regressai.serverless import app
    from regressai.cloud_provider import selected_provider
    provider=selected_provider()
    out=root.parent/('regressai-evidence-'+datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ'))
    out.mkdir(); (out/'reports').mkdir(); (out/'tests').mkdir(); (out/'requests').mkdir()
    print('Evidence folder:',out,flush=True)
    def git(*args):
        try: return subprocess.run(['git',*args],cwd=root,text=True,capture_output=True,timeout=10,check=True).stdout.strip()
        except (OSError,subprocess.SubprocessError): return None
    files=[root/'app.py',root/'vercel.json',root/'requirements.txt',root/'requirements-base.txt',root/'requirements-dev.txt',root/'.python-version']
    for dirname in ('regressai','tests'):
        files += [p for p in (root/dirname).rglob('*') if p.is_file() and p.suffix in ('.py','.js','.css','.html','.svg') and '__pycache__' not in p.parts]
    packages={}
    for name in ('openminion','fastapi','starlette','httpx','uvicorn','pytest','jsonschema','certifi','python-dotenv'):
        try: packages[name]=md.version(name)
        except md.PackageNotFoundError: packages[name]=None
    manifest={'started_utc':utc(),'git_commit':git('rev-parse','HEAD'),'git_tracked_status':git('status','--porcelain','--untracked-files=no'),
              'source_sha256':{str(p.relative_to(root)):sha(p) for p in sorted(set(files)) if p.is_file()},
              'collector_sha256':sha(Path(__file__).resolve()),'python':platform.python_version(),
              'system':platform.system(),'system_release':platform.release(),'architecture':platform.machine(),'packages':packages,
              'provider':provider.name,'configured_model':provider.model,'mode':'offline' if args.offline else 'full' if args.full else 'core',
              'transport':'FastAPI TestClient -> actual /api/runs route -> isolated ASGI fixture; cloud agent uses real provider via application subprocess',
              'local_overrides':{'ip_daily_limit':30,'global_daily_limit':30,'ip_cooldown_seconds':1,'redis':'disabled locally','cloud_idle_after_finish_seconds':args.pause},
              'limitations':['No live Redis or Vercel test','No browser/UI automation','Fixture calls are in-process, not external network traffic','SDK mocked in relevant pytest tests only; cloud cases are separate real model runs','Failed SDK turns may omit token usage; reported usage may be a lower bound. Structured-plan execution is not SDK tool execution.']}
    if args.prior:
        try:
            with zipfile.ZipFile(args.prior) as prior:
                mpaths=[n for n in prior.namelist() if n.endswith('/manifest.json')]
                if len(mpaths)!=1: raise ValueError('Expected exactly one prior manifest')
                prefix=mpaths[0].rsplit('/',1)[0]+'/'
                hashes=json.loads(prior.read(prefix+'SHA256SUMS.json'))
                if not hashes or not all(hashlib.sha256(prior.read(prefix+n)).hexdigest()==h for n,h in hashes.items()):
                    raise ValueError('Prior archive checksum verification failed')
                if 'manifest.json' not in hashes or 'summary.json' not in hashes: raise ValueError('Prior manifest/summary not covered by checksums')
                old=json.loads(prior.read(prefix+'manifest.json'))
                prior_rows=json.loads(prior.read(prefix+'summary.json'))
            changed=sorted(k for k in set(old['source_sha256'])|set(manifest['source_sha256']) if old['source_sha256'].get(k)!=manifest['source_sha256'].get(k))
            if changed: raise ValueError('Sources differ from prior archive: '+', '.join(changed)+'. Run without --prior to create a separate revision cohort.')
            if old['provider']!=manifest['provider'] or old['configured_model']!=manifest['configured_model']:
                raise ValueError('Provider/model differs from prior archive')
            manifest['prior']={'archive_sha256':sha(args.prior),'git_commit':old['git_commit'],'source_hashes_match':True,'packages_match':old['packages']==manifest['packages'],'previous_cases':[{k:r.get(k) for k in ('case','status','assessment')} for r in prior_rows]}
        except (OSError,ValueError,KeyError,zipfile.BadZipFile) as exc:
            ap.error(str(exc))
    plan=[]
    def case(cid,mode,goal='contracts',depth='extended',target=TARGET,baseline=BASELINE,control='broken'):
        plan.append({'case':cid,'control':control,'payload':{'target':target,'baseline':baseline,'mode':mode,'goal':goal,'depth':depth,'spec_path':'/openapi.json','token':'','model':'','instructions':''}})
    case('D01','deterministic');case('D02','deterministic',target=BASELINE,baseline=BASELINE,control='clean');case('D03','deterministic',control='broken-repeat');case('D04','deterministic',target=TARGET,baseline=TARGET,control='same-broken')
    goals=('contracts','lifecycle','validation','explore')
    pairs=[(g,d) for g in goals for d in LIMITS] if args.full else [('contracts','quick'),('contracts','standard'),('contracts','extended'),('lifecycle','extended'),('validation','extended'),('explore','extended')]
    if not args.offline:
        for i,(g,d) in enumerate(pairs,1): case(f'A{i:02}', 'agent',g,d)
        case(f'A{len(pairs)+1:02}','agent','lifecycle','extended',control='broken-repeat')
        case(f'A{len(pairs)+2:02}','agent','contracts','extended',target=BASELINE,baseline=BASELINE,control='clean')
    if args.cases:
        wanted=[x.strip().upper() for x in args.cases.split(',') if x.strip()]
        if not wanted or len(set(wanted))!=len(wanted) or set(wanted)-{e['case'] for e in plan}:
            ap.error('Use unique case IDs D01-D04 or A01-A08 from the core plan')
        by_id={e['case']:e for e in plan}
        plan=[by_id[c] for c in wanted]
        manifest['mode']='selected'
    manifest['selected_cases']=[e['case'] for e in plan]
    dump(out/'manifest.json',manifest)
    dump(out/'plan.json',plan)
    # Copy the collector itself, not the application source or any credentials.
    (out/'collector.py').write_bytes(Path(__file__).read_bytes())
    test_results=[];rows=[]; reports={}; failed=False
    def checkpoint():
        dump(out/'test_results.json',test_results);dump(out/'summary.json',rows)
        fields=['case','control','mode','goal','depth','http_status','status','assessment','seconds','checks','passed','findings','seed_hits','unknown_confirmed','new_regressions','coverage','requests','llm_calls','tool_calls','input_tokens','output_tokens','attempts','run_id','selection_source','selected_checks','error']
        with (out/'summary.csv').open('w',newline='',encoding='utf-8') as f:
            w=csv.DictWriter(f,fieldnames=fields,extrasaction='ignore');w.writeheader()
            for row in rows: w.writerow({k:scrub(str(v)) if isinstance(v,str) else v for k,v in row.items()})
    def run_tests():
        for name in ('groq','openrouter'):
            env=os.environ.copy()
            for key in (*CLOUD_SECRET_NAMES,*REDIS_ENV):env.pop(key,None)
            env['REGRESSAI_PROVIDER']=name
            xml=out/'tests'/f'{name}.xml'
            t=time.monotonic()
            try:
                p=subprocess.run([sys.executable,'-m','pytest','-q',f'--junitxml={xml}'],cwd=root,env=env,text=True,stdout=subprocess.PIPE,stderr=subprocess.STDOUT,timeout=180)
                log=p.stdout; code=p.returncode
            except subprocess.TimeoutExpired as exc:
                log=exc.stdout or '';log=log.decode(errors='replace') if isinstance(log,bytes) else log;log+='\nTest timeout\n';code=124
            (out/'tests'/f'{name}.txt').write_text(scrub(log),encoding='utf-8')
            counts={}
            if xml.exists():
                xml.write_text(scrub(xml.read_text()),encoding='utf-8')
                try:
                    import xml.etree.ElementTree as ET
                    x=ET.parse(xml).getroot();suites=[x] if x.tag=='testsuite' else x.findall('testsuite')
                    counts={k:sum(int(s.get(k,0)) for s in suites) for k in ('tests','failures','errors','skipped')}
                except (ValueError,ET.ParseError): pass
            test_results.append({'profile':name,'exit_code':code,'seconds':round(time.monotonic()-t,3),'counts':counts,'note':'No live model or provider keys used; tests may stub SDK/Redis.'})
            print('pytest',name,code,counts,flush=True);checkpoint()
    def inspect_report(entry,r,http_status,seconds):
        p=entry['payload']; checks=r.get('checks') or []; findings=r.get('findings') or []; requests=r.get('requests') or []; model=r.get('model') or {}; usage=model.get('usage') or {}
        names={c['name'] for c in checks if c.get('confirmed')}
        known=names & SEEDS; unknown=names-SEEDS
        new=sum(f.get('classification')=='New regression' for f in findings)
        ids={q['id'] for q in requests}; by_id={q['id']:q for q in requests}; confirmed_checks=[c for c in checks if c.get('confirmed')]
        problems=[]
        if http_status!=200 or r.get('status')!='completed': problems.append('run not completed')
        if not checks:problems.append('zero checks')
        if len({c['name'] for c in checks})!=len(checks):problems.append('duplicate check names')
        if len(confirmed_checks)!=len(findings):problems.append('finding count disagrees with confirmed checks')
        if any(not c.get('evidence_ids') or not set(c['evidence_ids'])<=ids for c in checks):problems.append('missing check evidence')
        if any(c.get('passed') for c in confirmed_checks):problems.append('confirmed check marked passed')
        for f in findings:
            if f.get('reproduced')!='2/2' or not f.get('evidence') or not {e['id'] for e in f['evidence']}<=ids:problems.append('finding evidence incomplete')
            elif any(by_id.get(e['id'])!=e for e in f['evidence']):problems.append('finding evidence differs from recorded request')
            match=next((c for c in confirmed_checks if c['name'].replace('_',' ').replace(':',' · ')==f.get('title')),None)
            if match is None or set(match['evidence_ids'])!={e['id'] for e in f.get('evidence',[])}:problems.append('finding/check evidence mismatch')
            elif (f.get('classification')=='New regression') != (match.get('baseline_passed') is True):problems.append('baseline classification mismatch')
        if entry['control']=='clean' and (findings or any(not c.get('passed') for c in checks)):problems.append('clean control failed')
        if entry['control']=='same-broken' and new:problems.append('same-release false new regression')
        if unknown:problems.append('confirmed outside seeded ground truth: manual review')
        if p['mode']=='deterministic':
            if len(checks)!=12 or r.get('covered_operations')!=8:problems.append('deterministic coverage/count')
            if entry['control']!='clean' and (known!=SEEDS or len(findings)!=7):problems.append('seeded baseline mismatch')
            if entry['control'] in ('broken','broken-repeat') and new!=7:problems.append('expected seven new regressions')
            if model:problems.append('unexpected model metadata')
        else:
            if len(checks)>LIMITS[p['depth']]:problems.append('depth budget exceeded')
            if not model.get('run_id') or model.get('provider')!='groq':problems.append('missing real provider/run ID evidence')
            source=model.get('selection_source')
            events=r.get('events',[])
            turns=model.get('turns') or []
            tool_trace=any(e.get('kind')=='TOOL' and e.get('message','').startswith('run_checks ') for e in events)
            plan_trace=any(e.get('kind')=='PLAN' and e.get('message','').startswith('Validated SDK structured plan; app executes ') for e in events)
            selected=model.get('selected_catalog_ids') or []
            expected=['contract:'+x[4:] if x.startswith('get:') else x[9:] if x.startswith('scenario:') else '[invalid ID]' for x in selected]
            if len(selected)!=len(checks) or len(set(selected))!=len(selected):
                problems.append('selected ID count disagrees with checks')
            # The engine names business scenarios without the scenario: prefix; compare exact normalized names.
            observed=[c['name'] for c in checks]
            if expected!=observed:
                problems.append('selected IDs do not match evaluated checks')
            if source=='sdk_tool':
                if not tool_trace or plan_trace or not any(t.get('path')=='sdk_tool' and t.get('verified_checks',0)>0 and t.get('run_id') for t in turns):
                    problems.append('missing or inconsistent SDK tool evidence')
            elif source=='sdk_structured_plan':
                if tool_trace or not plan_trace or len(turns)!=2 or turns[0].get('verified_checks')!=0 or turns[-1].get('path')!='sdk_structured_plan' or turns[-1].get('verified_checks')!=len(checks) or not turns[-1].get('run_id'):
                    problems.append('missing or inconsistent SDK structured plan evidence')
            else:problems.append('missing verified selection path')
        return {'case':entry['case'],'control':entry['control'],'mode':p['mode'],'goal':p['goal'],'depth':p['depth'],'http_status':http_status,'status':r.get('status','http_error'),
                'assessment':'PASS' if not problems else 'REVIEW: '+'; '.join(dict.fromkeys(problems)), 'seconds':round(seconds,3),'checks':len(checks),'passed':sum(bool(c.get('passed')) for c in checks),
                'findings':len(findings),'seed_hits':sorted(known),'unknown_confirmed':sorted(unknown),'new_regressions':new,'coverage':f"{r.get('covered_operations','?')}/{r.get('total_operations','?')}",
                'requests':len(requests),'llm_calls':usage.get('llm_calls_count'),'tool_calls':usage.get('tool_calls_count'),'input_tokens':usage.get('total_input_tokens_used'),'output_tokens':usage.get('total_output_tokens_used'),
                'attempts':model.get('attempts'),'run_id':model.get('run_id'),'selection_source':model.get('selection_source'),'selected_checks':[c['name'] for c in checks],'error':r.get('error') or r.get('detail') or ''}
    interrupted=False;stop_cloud=None
    try:
        run_tests()
        with TestClient(app,raise_server_exceptions=False) as client:
            cfg=client.get('/api/config').json();dump(out/'config_public.json',cfg)
            last_finish=None
            for entry in plan:
                cid,p=entry['case'],entry['payload'];dump(out/'requests'/f'{cid}.json',entry)
                if p['mode']=='agent':
                    if not cfg.get('cloud_ready'):stop_cloud='Groq or SDK unavailable (check .env)'
                    if any(t['exit_code'] for t in test_results):stop_cloud='Automated tests failed; cloud calls skipped to conserve quota'
                    if stop_cloud:
                        rows.append({'case':cid,'control':entry['control'],'mode':p['mode'],'goal':p['goal'],'depth':p['depth'],'status':'skipped','assessment':'NOT RUN','error':stop_cloud});checkpoint();continue
                    if last_finish is not None:
                        wait=max(0,args.pause-(time.monotonic()-last_finish))
                        if wait:print(f'Waiting {wait:.0f}s after previous cloud run...',flush=True);time.sleep(wait)
                t=time.monotonic(); print(cid,p['mode'],p['goal'],p['depth'],entry['control'],flush=True)
                try:
                    response=client.post('/api/runs',json=p)
                    try:r=response.json()
                    except ValueError:r={'error':f'Non-JSON response (HTTP {response.status_code})'}
                    if not isinstance(r,dict):r={'error':'Unexpected report format'}
                    code=response.status_code
                except Exception as exc:
                    r={'error':f'{type(exc).__name__}: {exc}'};code=0
                if p['mode']=='agent': last_finish=time.monotonic()
                dump(out/'reports'/f'{cid}.json',r);reports[cid]=r
                row=inspect_report(entry,r,code,time.monotonic()-t);rows.append(row);checkpoint()
                print(f"  {row['status']}: {row['checks']} checks, {row['findings']} findings, {row['seconds']}s; {row['assessment']}",flush=True)
                if p['mode']=='agent' and (code==429 or re.search(r'429|rate.limit|quota.exceeded',str(row['error']),re.I)):
                    stop_cloud='Provider/admission quota reached; remaining cases not executed'
                # Lower-bound spending guard: observed usage only; failed runs may consume unreported tokens.
                tokens=sum(int(q.get(k) or 0) for q in rows if q.get('mode')=='agent' for k in ('input_tokens','output_tokens') if str(q.get(k) or '0').isdigit())
                if tokens>=120000:stop_cloud='Observed token budget reached (120k in this batch; actual usage can be higher); remaining cases not executed'
    except KeyboardInterrupt:
        interrupted=True;print('\nInterrupted; preserving completed evidence.',flush=True)
    finally:
        seen={r['case'] for r in rows}
        for e in plan:
            if e['case'] not in seen: rows.append({'case':e['case'],'control':e['control'],'mode':e['payload']['mode'],'goal':e['payload']['goal'],'depth':e['payload']['depth'],'status':'not_run','assessment':'NOT RUN','error':'Interrupted or collector stopped before this case'})
        checkpoint()
        cloud=[r for r in rows if r.get('mode')=='agent']; executed=[r for r in cloud if r.get('http_status') is not None]; good=[r for r in executed if r.get('status')=='completed' and r.get('assessment')=='PASS']; broken=[r for r in good if r['control']!='clean']; hit=set().union(*(set(r.get('seed_hits',[])) for r in broken)) if broken else set()
        aggregate={'finished_utc':utc(),'interrupted':interrupted,'scheduled_ai_runs':len(cloud),'attempted_ai_runs':len(executed),'completed_ai_runs_passing_evidence_checks':len(good),'verified_sdk_tool_runs':sum(r.get('selection_source')=='sdk_tool' for r in good),'verified_sdk_structured_plan_runs':sum(r.get('selection_source')=='sdk_structured_plan' for r in good),'unique_seeded_defects_across_successful_broken_ai_runs':sorted(hit),'seeded_defect_total':len(SEEDS),'seeded_defect_recall_across_runs':len(hit)/len(SEEDS) if broken else None,'note':'Recall is aggregate within THIS batch only, not merged with prior archives. Structured plan recovery is not SDK tool execution. Selected catalog checks are not novel bug discovery or population-level generalization. Clean control only covers selected checks. Missing token metrics are unknown.'}
        dump(out/'aggregate.json',aggregate)
        (out/'README.txt').write_text('RegressAI evidence bundle. Start with manifest.json, plan.json, test_results.json, summary.csv and aggregate.json. reports/ contains every attempted API response, including failures. requests/ records planned parameters for visited cases. tests/ includes redacted pytest console and JUnit results. No real API keys, .env, full environment, OpenMinion config or database are collected. Review before publishing.\n',encoding='utf-8')
        hashes={str(p.relative_to(out)):sha(p) for p in sorted(out.rglob('*')) if p.is_file()};dump(out/'SHA256SUMS.json',hashes)
        archive=out.with_suffix('.zip')
        with zipfile.ZipFile(archive,'w',zipfile.ZIP_DEFLATED) as z:
            for p in sorted(out.rglob('*')):
                if p.is_file():z.write(p,out.name+'/'+str(p.relative_to(out)))
        print('\nArchive:',archive,flush=True)
        print(json.dumps(aggregate,indent=2),flush=True)
    return 1 if interrupted or any(t['exit_code'] for t in test_results) or any(r.get('assessment')!='PASS' for r in rows) else 0

if __name__=='__main__':
    raise SystemExit(main())
