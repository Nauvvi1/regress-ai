"""Private, bounded OpenMinion worker. Started once per cloud request, no daemon."""
import json, os, sys, time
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
      'brain':{'auto_fact_extraction':{'enabled':False}},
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
        # Model selection is separate from the authoritative QA engine.
        from pydantic import BaseModel, ConfigDict, Field, StrictStr
        class CheckPlan(BaseModel):
            model_config = ConfigDict(extra='forbid')
            selection: list[StrictStr] = Field(min_length=1,max_length=limit)
        attempts = 0
        usage={}
        turns=[]
        selection_source='none'
        selected=[]
        numeric_keys=('llm_calls_count','tool_calls_count','total_input_tokens_used','total_output_tokens_used','elapsed_ms')
        def execute_batch(valid, source):
            nonlocal selection_source
            if e.checks:
                return json.dumps({'status':'already_executed','checks':len(e.checks)})
            selection_source=source
            selected.extend(valid)
            e.log('TOOL' if source=='sdk_tool' else 'PLAN',
                  ('run_checks ' if source=='sdk_tool' else 'Validated SDK structured plan; app executes ')+', '.join(valid))
            results=[]
            for choice in valid:
                c=e.probe(candidates[choice]) if choice.startswith('get:') else e.scenario(candidates[choice])
                results.append({k:c[k] for k in ('name','passed','actual','confirmed')})
            return json.dumps(results)
        @tool(min_scope='READ_ONLY',idempotent=True)
        def run_checks(selection: list[str]) -> str:
            """Select distinct catalog IDs. Executes isolated fixture checks; no external I/O or real writes. The server applies the requested check budget."""
            if e.checks:
                return json.dumps({'status':'already_executed','checks':len(e.checks)})
            if not isinstance(selection,list):
                e.log('TOOL','run_checks rejected: expected a list of catalog IDs')
                return json.dumps({'error':'Pass selection as a list of catalog IDs.'})
            valid=list(dict.fromkeys(x for x in selection if isinstance(x,str) and x in candidates))[:limit]
            e.log('TOOL',f'run_checks received {len(selection)} IDs; accepted {len(valid)} (budget {limit})')
            if not valid:
                return json.dumps({'error':'No valid catalog IDs. Choose exact IDs from the supplied catalog.'})
            return execute_batch(valid,'sdk_tool')
        prompt=('You select API checks in an isolated fictional shop. Use run_checks exactly once with 1-4 catalog IDs; choose appropriate checks for the goal. Do not use any other tools. Finish briefly after the tool returns. Catalog: '+', '.join(candidates)+f'. The server will execute at most {limit} selected checks. Put your highest priority first.')
        e.log('SDK','OpenMinion '+version('openminion')+'; cloud isolated batch')
        deadline=time.monotonic()+180
        result=None
        def record_turn(result,kind):
            meta=getattr(result,'metadata',{}) or {}
            observed={}
            for k in numeric_keys:
                try:
                    value=max(0,int(meta[k]))
                    observed[k]=str(value)
                    usage[k]=str(int(usage.get(k,0))+value)
                except (KeyError,ValueError,TypeError): pass
            turns.append({'path':kind,'run_id':str(getattr(result,'run_id','') or '')[:100],
                          'usage':observed,'state':{k:str(meta[k])[:80] for k in
                          ('run_state','brain_status','tool_loop_termination_reason','tool_verified') if k in meta},
                          'verified_checks':len(e.checks)})
            e.log('SDK',f'{kind}: {len(e.checks)} verified checks; '+', '.join(f'{k}={observed[k]}' for k in ('llm_calls_count','tool_calls_count') if k in observed))
        def model_record():
            return {'sdk_version':version('openminion'),'configured_model':provider.model,'provider':provider.name,
                    'run_id':str(getattr(result,'run_id','') or '')[:100],
                    'usage':usage,'attempts':attempts,'turns':turns,'selection_source':selection_source,
                    'selected_catalog_ids':selected,
                    'summary':f'Model-selected batch ({selection_source}): {len(e.checks)} independently evaluated checks, {len(e.findings)} confirmed findings. Free-text model claims are not included.'}
        goal_text=GOALS[goal].replace('up to four', f'up to {limit}')
        attempts+=1
        with Agent(instructions=prompt,tools=[run_checks],forced_tools=['run_checks'],config_path=str(cfg),session_id='regressai-'+e.run_id) as agent:
            result=agent.run(goal_text,timeout_seconds=180)
        record_turn(result,'sdk_tool')
        model=model_record()
        if not e.checks:
            remaining=int(deadline-time.monotonic())
            if remaining>=15:
                attempts+=1
                e.log('SDK','No verified tool checks on first turn; requesting one validated structured plan via SDK')
                plan_prompt=('Select checks only; do not execute tools or report findings. Return a JSON object with the single field selection, a list of 1-'+str(limit)+' distinct exact catalog IDs. Catalog: '+', '.join(candidates)+'. Put highest priority first.')
                # Fresh session; a typed SDK result is not a tool invocation. Never count it as one.
                with Agent(instructions=plan_prompt,tools=[],output_type=CheckPlan,config_path=str(cfg),session_id='regressai-'+e.run_id+'-plan') as agent:
                    result=agent.run(goal_text,timeout_seconds=remaining)
                record_turn(result,'sdk_structured_plan')
                model=model_record()
                output=getattr(result,'output',None)
                if isinstance(output,CheckPlan):
                    ids=output.selection
                    if 1<=len(ids)<=limit and len(set(ids))==len(ids) and all(x in candidates for x in ids):
                        execute_batch(ids,'sdk_structured_plan')
                        turns[-1]['verified_checks']=len(e.checks)
                    else:
                        e.log('PLAN','Structured plan rejected: duplicate, invalid or out-of-budget IDs')
                else:
                    e.log('PLAN','Structured plan rejected: missing validated SDK output')
                model=model_record()
        if not e.checks: raise RuntimeError('No verified fixture checks executed after bounded agent attempts')
        e.log('SDK','Model turn returned; '+str(len(e.checks))+' independently evaluated checks')
        return finish(e,'agent',model=model)
    except Exception as exc:
        # Avoid leaking key, provider payload or local paths.
        kind=type(exc).__name__
        detail=str(exc).lower()
        hint=('No verified tool checks were executed. See the agent trace.' if 'no verified fixture checks' in detail else 'Provider rate limit reached (429). Retry later.' if '429' in detail or 'rate limit' in detail or 'rate_limit' in detail else 'Check provider credentials, quota and SDK configuration.')
        if 'model_record' in locals():
            model=model_record()
            model['usage_note']='Observed completed SDK turns only; failed/aborted turn usage may be missing.'
        message=f'{kind}: cloud agent did not complete. {hint}'
        e.log('ERROR',message)
        print('RegressAI cloud worker:',kind,file=sys.stderr,flush=True)
        if os.getenv('REGRESSAI_DEBUG') == '1':
            detail=str(exc)
            for name in ('GROQ_API_KEY','OPENROUTER_API_KEY'):
                key=os.getenv(name)
                if key: detail=detail.replace(key,'[REDACTED]')
            print('SDK ERROR:',kind,detail,file=sys.stderr,flush=True)
        return finish(e,'agent','failed',message,model)
    finally:e.close()

if __name__=='__main__':
    root=Path.cwd();p=json.loads(sys.stdin.read())
    if p.get('environment')=='custom':
        from .custom_cloud import execute_custom
        r=execute_custom(p,root)
    else: r=execute(p['goal'],p['target'],p['baseline'],root,p.get('depth','extended'))
    (root/'report.json').write_text(json.dumps(r))
