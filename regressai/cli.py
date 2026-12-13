import argparse,json,sys
from pathlib import Path
from .engine import Engine,DEFAULT_TARGET,DEFAULT_BASELINE
from .agent import run_agent,run_deterministic

def main():
    p=argparse.ArgumentParser(description='RegressAI authorized fictional lab evidence runner');p.add_argument('--mode',choices=['agent','deterministic'],default='deterministic');p.add_argument('--model',default='');p.add_argument('--output',default='evidence/latest.json');p.add_argument('--instructions',default='Investigate the order lifecycle and verify anomalies against the reference.');args=p.parse_args()
    e=Engine(DEFAULT_TARGET,DEFAULT_BASELINE,notify=lambda event:print(event['kind'],event['message'],flush=True));status='completed';error='';model=None
    try:
        e.discover()
        if args.mode=='agent':model=run_agent(e,args.instructions,args.model)
        else:run_deterministic(e)
    except Exception as exc:status='failed';error=f'{type(exc).__name__}: {exc}';e.log('ERROR',error)
    finally:e.close();report=e.report(args.mode,status,error,model)
    path=Path(args.output);path.parent.mkdir(parents=True,exist_ok=True);path.write_text(json.dumps(report,indent=2),encoding='utf-8');print(f'{status}: {len(report["checks"])} checks; {len(report["findings"])} findings; {path}');return int(status!='completed')
if __name__=='__main__':sys.exit(main())
