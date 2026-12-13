"""Private, bounded OpenMinion worker. Started once per cloud request, no daemon."""
import json, os, sys
from pathlib import Path
from importlib.metadata import version
from .cloud_engine import make_engine, finish, GOALS, PROBES
from .engine import SCENARIOS

from .cloud_provider import selected_provider

def configuration(root):
    provider=selected_provider(); name=provider.name; model=provider.model
    data=root/'.openminion';data.mkdir(exist_ok=True)
    cfg={
      'default_agent':'openminion',
      'agents':{'openminion':{'name':'openminion','provider':name,'role':'','system_prompt':'','thinking':'','default_channel':'console','model_connections':{name:{'default':True,'display_name':provider.display_name,'provider':name,'models':[model],'provider_config_overrides':{'base_url':provider.base_url}}}}},
      'providers':{name:{'api_key':'','api_key_env':provider.key_env,'base_url':provider.base_url,'model':model,'temperature':0.1,'max_tokens':512,'timeout_seconds':35,'tool_call_strategy':'hybrid','enable_vision_input':False,'http_connection_reuse_enabled':False}},
      'runtime':{'daemon_auto_start':False,'provider_retry_max_attempts':1,'brain_turn_timeout_seconds':180,'chat_turn_timeout_seconds':180,'agent_loop_max_steps':12,'agent_loop_tool_result_max_chars':1800,'memory_enabled':False,'session_archive_enabled':False,'tool_workspace_root':str(root/'workspace'),'telemetry_enabled':False},
      'storage':{'backend':'sqlite','path':str(data/'state'/'openminion.db')},
      'self_improvement':{'enabled':False},'enabled_channels':['console'],'enabled_plugins':['validate']}
    # Use no API key in file; only the child receives the provider environment variable.
    (root/'workspace').mkdir(exist_ok=True);(data/'state').mkdir(exist_ok=True)
    p=data/'agents.json';p.write_text(json.dumps(cfg));return p

DEPTH_LIMITS = {"quick": 2, "standard": 3, "extended": 4}

def execute(goal,target,baseline,root,depth="extended"):
    limit = DEPTH_LIMITS[depth]
    e=make_engine(target,baseline); model=None
    try:
        e.discover()
        from openminion import Agent, tool
        provider=selected_provider()
        cfg=configuration(root)
        candidates={**{f'get:{p}':p for p in PROBES},**{f'scenario:{n}':n for n in SCENARIOS}}
        # One bounded tool invocation can execute a model-selected batch. No predetermined check list is executed.
        @tool(min_scope='READ_ONLY',idempotent=True)
        def run_checks(selection: list[str]) -> str:
            """Select distinct IDs from the provided catalog within the requested check budget. Executes isolated fixture checks; no external I/O or real writes."""
            if not isinstance(selection,list) or not 1<=len(selection)<=limit or len(set(selection))!=len(selection) or any(x not in candidates for x in selection):
                raise ValueError(f'Select 1–{limit} distinct catalog IDs.')
            if e.checks: raise ValueError('One batch per investigation.')
            e.log('TOOL','run_checks '+', '.join(selection))
            results=[]
            for choice in selection:
                c=e.probe(candidates[choice]) if choice.startswith('get:') else e.scenario(candidates[choice])
                results.append({k:c[k] for k in ('name','passed','actual','confirmed')})
            return json.dumps(results)
        prompt=(f'You select API checks in an isolated fictional shop. Use run_checks exactly once with 1–{limit} catalog IDs; choose appropriate checks for the goal. Do not use any other tools. Finish briefly after the tool returns. Catalog: '+', '.join(candidates))
        e.log('SDK','OpenMinion '+version('openminion')+'; cloud isolated batch')
        with Agent(instructions=prompt,tools=[run_checks],forced_tools=['run_checks'],config_path=str(cfg),session_id='regressai-'+e.run_id) as agent:
            result=agent.run(GOALS[goal].replace('up to four', f'up to {limit}'),timeout_seconds=180)
        if not e.checks: raise RuntimeError('No verified fixture checks executed')
        meta=getattr(result,'metadata',{}) or {}
        # Never publish model free text, internal config, or raw metadata. Verified engine evidence is authoritative.
        model={'sdk_version':version('openminion'),'configured_model':provider.model,'provider':provider.name,'run_id':str(getattr(result,'run_id','') or '')[:100], 'usage':{k:str(meta[k])[:40] for k in ('llm_calls_count','tool_calls_count','total_input_tokens_used','total_output_tokens_used','elapsed_ms') if k in meta}, 'summary':f'Model-selected batch: {len(e.checks)} independently evaluated checks, {len(e.findings)} confirmed findings. Free-text model claims are not included.'}
        e.log('SDK','Model turn returned; '+str(len(e.checks))+' independently evaluated checks')
        return finish(e,'agent',model=model)
    except Exception as exc:
        # Avoid leaking key, provider payload or local paths.
        kind=type(exc).__name__
        detail=str(exc).lower()
        hint=('Provider rate limit reached (429). Retry later.' if '429' in detail or 'rate limit' in detail or 'rate_limit' in detail else 'Check provider credentials, quota and SDK configuration.')
        message=f'{kind}: cloud agent did not complete. {hint}'
        e.log('ERROR',message)
        print('RegressAI cloud worker:',kind,file=sys.stderr,flush=True)
        return finish(e,'agent','failed',message,model)
    finally:e.close()

if __name__=='__main__':
    root=Path.cwd();p=json.loads(sys.stdin.read());r=execute(p['goal'],p['target'],p['baseline'],root,p.get('depth','extended'));(root/'report.json').write_text(json.dumps(r))
