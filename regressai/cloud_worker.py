"""Private, bounded OpenMinion worker. Started once per cloud request, no daemon."""
import json, os, sys, time
from pathlib import Path
from importlib.metadata import version
from .cloud_engine import make_engine, finish, GOALS, PROBES
from .engine import SCENARIOS
from .custom_cloud import _sdk_failure, _validate_ids, _text_selection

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
            if e.checks or selected:
                return json.dumps({'status':'already_executed','checks':len(e.checks)})
            selection_source=source
            selected.extend(valid)
            e.log('TOOL' if source=='sdk_tool' else 'FALLBACK' if source=='deterministic_fallback' else 'PLAN',
                  ('run_checks ' if source=='sdk_tool' else 'Deterministic fallback; app executes ' if source=='deterministic_fallback' else 'Validated '+source+'; app executes ')+', '.join(valid))
            results=[]
            for choice in valid:
                c=e.probe(candidates[choice]) if choice.startswith('get:') else e.scenario(candidates[choice])
                results.append({k:c[k] for k in ('name','passed','actual','confirmed')})
            return json.dumps(results)
        @tool(min_scope='READ_ONLY',idempotent=True)
        def run_checks(selection: list[str]) -> str:
            """Select distinct catalog IDs. Executes isolated fixture checks; no external I/O or real writes. The server applies the requested check budget."""
            if e.checks or selected:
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
                    'ai_selection_succeeded':selection_source in ('sdk_tool','sdk_structured_plan','sdk_text_plan','sdk_validated_raw_plan'),
                    'summary':f'{selection_source}: {len(e.checks)} independently evaluated checks, {len(e.findings)} confirmed findings. Free-text model claims are not included.',
                    'usage_note':'Observed completed SDK turns only; failed/aborted turn usage may be missing.'}
        goal_text=GOALS[goal].replace('up to four', f'up to {limit}')
        last_error='SDK did not select verified checks.'
        retry=True
        def fail_turn(path,exc):
            code,message,can_retry=_sdk_failure(exc)
            turns.append({'path':path,'status':'failed','error_code':code,'usage':{},'verified_checks':len(e.checks)})
            e.log('SDK',f'{path}: {message}')
            return message,can_retry,code
        attempts+=1
        try:
            with Agent(instructions=prompt,tools=[run_checks],forced_tools=['run_checks'],config_path=str(cfg),session_id='regressai-'+e.run_id) as agent:
                result=agent.run(goal_text,timeout_seconds=75)
            record_turn(result,'sdk_tool')
        except Exception as exc:
            last_error,retry,_=fail_turn('sdk_tool',exc)
        # Short aliases reduce the burden on the model; the engine still accepts
        # only canonical IDs from the fixed isolated fixture catalog.
        aliases={f'C{i:02d}':key for i,key in enumerate(candidates,1)}
        catalog=json.dumps(aliases)
        plan_prompt=('Select checks only; do not execute tools or report findings. Return exactly one JSON object with the single field selection, a list of 1-'+str(limit)+' distinct exact catalog IDs. Example: {"selection":["C01"]}. Catalog: '+catalog+'. Put highest priority first.')
        text_prompt=('Select checks only; do not execute tools or report findings. Return only 1-'+str(limit)+' distinct IDs separated by commas, for example C01. No prose or reasoning in the final answer. Catalog: '+catalog+'. Put highest priority first.')
        for path,request in (('sdk_structured_plan',plan_prompt),('sdk_text_plan',text_prompt)):
            if e.checks or selected or not retry: break
            remaining=int(deadline-time.monotonic())
            if remaining<15: break
            attempts+=1
            e.log('SDK','No verified tool checks; requesting '+path+' via SDK')
            ids=None; source=path
            try:
                opts={'instructions':request,'tools':[],'config_path':str(cfg),'session_id':'regressai-'+e.run_id+'-'+path}
                if path=='sdk_structured_plan': opts['output_type']=CheckPlan
                with Agent(**opts) as agent:
                    result=agent.run(goal_text+' '+request,timeout_seconds=min(45,remaining))
                record_turn(result,path)
                output=getattr(result,'output',None)
                ids=_validate_ids(output.selection,aliases,limit) if path=='sdk_structured_plan' and isinstance(output,CheckPlan) else None
                if path=='sdk_text_plan': ids=_text_selection(getattr(result,'text',None),aliases,limit)
                if ids is None:
                    turns[-1].update(status='failed',error_code='invalid_plan')
                    last_error='SDK returned an invalid or missing selection.'
                    e.log('PLAN',last_error)
            except Exception as exc:
                last_error,retry,code=fail_turn(path,exc)
                if code=='sdk_output_validation':
                    ids=_text_selection(getattr(exc,'raw_text',None),aliases,limit)
                    if ids is not None: source='sdk_validated_raw_plan'
            if ids is not None:
                turns[-1]['status']='validated_raw' if source=='sdk_validated_raw_plan' else 'validated'
                # Execution is outside the SDK exception handler: QA failures must not
                # be mislabeled as an invalid AI plan or silently trigger another run.
                execute_batch([aliases[x] for x in ids],source)
                turns[-1]['verified_checks']=len(e.checks)
                break
        if not e.checks and not selected:
            priorities={
                'contracts':['get:/products/1','get:/products','get:/health','get:/coupons/WELCOME'],
                'lifecycle':['scenario:read_after_write','scenario:cancelled_order_payment','scenario:duplicate_order','scenario:valid_order_payment'],
                'validation':['scenario:negative_quantity','scenario:stock_limit','scenario:duplicate_order','scenario:unknown_coupon'],
                'explore':['get:/products/1','scenario:negative_quantity','scenario:read_after_write','scenario:cancelled_order_payment'],
            }
            e.log('FALLBACK',last_error+' Running deterministic checks within the requested depth; not AI-selected.')
            execute_batch(priorities[goal][:limit],'deterministic_fallback')
        if not e.checks or len(e.checks)!=len(selected):
            raise RuntimeError('No complete verified fixture batch executed')
        model=model_record()
        if selection_source=='deterministic_fallback': model['fallback_reason']=last_error
        e.log('SDK',str(len(e.checks))+' independently evaluated checks; selection='+selection_source)
        report=finish(e,'agent',model=model)
        report['execution_mode']='deterministic_fallback' if selection_source=='deterministic_fallback' else 'agent'
        return report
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
