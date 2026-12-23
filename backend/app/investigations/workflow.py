"""LangGraph position is private checkpoint state; report finalization is atomic."""
from __future__ import annotations
from concurrent.futures import ThreadPoolExecutor,wait
from contextvars import copy_context
import time
from datetime import datetime,timezone
from typing import TypedDict
from sqlalchemy import text
from langgraph.graph import StateGraph,START,END
from pydantic import ValidationError
from app.db import engine
from app.investigations import providers,tools,store
from app.investigations.checkpoints import saver
from app.investigations.schemas import Plan,Draft,GRAPH_VERSION,PROMPT_VERSION,TOOLS,TOOL_VERSION
from app.investigations.verify import report
from app.telemetry import observed


class State(TypedDict,total=False):
    phase: str
    selected_tools: list[str]
    evidence_ids: list[str]
    draft: dict
    report: dict


def compile_graph(job: dict,checkpointer):
    scope=job['payload']|{'investigation_id':str(job['id'])}
    allowed=['retrieve_runbooks'] if scope.get('strategy','agent')=='retrieval_only' else list(TOOLS)
    def budget():
        deadline=job.get('execution_deadline_at') or job['lease_until']
        if (min(deadline,job['lease_until'])-datetime.now(timezone.utc)).total_seconds()<3:
            raise providers.ProviderError('execution_deadline_exhausted')
    def plan(state):
        budget()
        store.phase(job,'PLANNING')
        plan_input=providers.planner_input(job,allowed)
        chosen=Plan.model_validate(providers.call(job,'plan',plan_input))
        if any(name not in allowed for name in chosen.tools):raise ValueError('strategy_tool_scope_violation')
        return {'phase':'PLANNING','selected_tools':chosen.tools}
    def gather(state):
        budget()
        if any(name not in allowed for name in state['selected_tools']):raise ValueError('strategy_tool_scope_violation')
        store.phase(job,'GATHERING')
        previous={row['tool_name']:row for row in store.traces(job['id'])}
        pending=[name for name in state['selected_tools'] if name not in previous]
        executor=ThreadPoolExecutor(max_workers=2)
        try:
            # Two five-second result budgets. Threads only read; parent process
            # supervision is the cancellation boundary for a stuck native call.
            for start in range(0,len(pending),2):
                budget()
                futures={executor.submit(copy_context().run,tools.execute,name,scope,scope['question']):name for name in pending[start:start+2]}
                done,unfinished=wait(futures,timeout=5)
                for future,name in futures.items():
                    try:
                        if future not in done: raise TimeoutError
                        result=future.result()
                    except Exception:
                        arguments,digest=tools.invocation(name,scope,scope['question'])
                        result={'tool_name':name,'args_digest':digest,'arguments':arguments,
                                'status':'FAILED','evidence_items':[],'errors':['tool_unavailable_or_deadline'],'elapsed_ms':5000}
                    store.tool_result(job,result)
        finally: executor.shutdown(wait=False,cancel_futures=True)
        return {'phase':'GATHERING','evidence_ids':[item['evidence_id'] for item in store.evidence(job['id'])]}
    def synthesize(state):
        budget()
        store.phase(job,'SYNTHESIS')
        evidence=store.evidence(job['id'])
        projection=providers.projection(evidence,scope)
        draft=Draft.model_validate(providers.call(job,'synthesize',{'question':scope['question'],'evidence':projection}))
        return {'phase':'SYNTHESIS','draft':draft.model_dump()}
    def verify(state):
        store.phase(job,'VERIFY')
        output=report(str(job['id']),scope,state['draft'],store.evidence(job['id']),store.traces(job['id']))
        return {'phase':'VERIFY','report':output}
    graph=StateGraph(State)
    for name,node in [('plan',plan),('gather',gather),('synthesize',synthesize),('verify',verify)]: graph.add_node(name,node)
    graph.add_edge(START,'plan'); graph.add_edge('plan','gather'); graph.add_edge('gather','synthesize'); graph.add_edge('synthesize','verify'); graph.add_edge('verify',END)
    return graph.compile(checkpointer=checkpointer)


@observed('investigation')
def execute(job: dict) -> bool:
    started=time.monotonic()
    with engine('reader').connect() as connection:
        existing=connection.execute(text('SELECT state FROM investigations WHERE id=:id'),{'id':job['id']}).scalar()
    if existing in {'DONE','INCONCLUSIVE','PARTIAL','FAILED'}: return True
    if (job['payload']['graph_version']!=GRAPH_VERSION or job['payload']['prompt_version']!=PROMPT_VERSION
            or job['payload'].get('tool_version')!=TOOL_VERSION):
        output=report(str(job['id']),job['payload'],{},store.evidence(job['id']),store.traces(job['id']),error='incompatible_resume_configuration')
        output['status']='FAILED'
        return store.finalize(job,output)
    try:
        with saver() as checkpointer:
            graph=compile_graph(job,checkpointer)
            config={'configurable':{'thread_id':f"{job['id']}:{job['generation']}"},'recursion_limit':8}
            prior=None
            if job['generation']>1:
                prior=checkpointer.get_tuple({'configurable':{'thread_id':f"{job['id']}:{job['generation']-1}"}})
            initial={'phase':'NEW'}
            if prior:
                state={key:value for key,value in prior.checkpoint['channel_values'].items() if key in State.__annotations__}
                last={'PLANNING':'plan','GATHERING':'gather','SYNTHESIS':'synthesize','VERIFY':'verify'}.get(state.get('phase'))
                if last:
                    graph.update_state(config,state,as_node=last); initial=None
            final=graph.invoke(initial,config,durability='sync')
            output=final['report']
    except (providers.ProviderError,ValidationError,ValueError,RuntimeError) as error:
        code=str(error) if isinstance(error,providers.ProviderError) else 'workflow_validation_or_execution_failed'
        output=report(str(job['id']),job['payload'],{},store.evidence(job['id']),store.traces(job['id']),error=code)
        if not output['evidence_ids']: output['status']='FAILED'
    with engine('worker').connect() as connection:
        usage=list(connection.execute(text('SELECT phase,status,reserved_usd,usage,request_id FROM provider_intents WHERE investigation_id=:id ORDER BY phase'),{'id':job['id']}).mappings())
        created=connection.execute(text('SELECT created_at FROM investigations WHERE id=:id'),{'id':job['id']}).scalar()
    output['usage']=[dict(row)|{'reserved_usd':str(row['reserved_usd'])} for row in usage]
    from app.cache import snapshot
    import resource
    output['cache']=snapshot()
    output['peak_rss_mib']=round(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss/1024,2)
    output['attempt_timing_ms']=round((time.monotonic()-started)*1000,2)
    output['timing_ms']=round((datetime.now(timezone.utc)-created).total_seconds()*1000,2)
    return store.finalize(job,output)
