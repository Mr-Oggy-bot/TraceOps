'use client';
import {FormEvent,useEffect,useRef,useState} from 'react';
import Evaluations from './evaluations';
import ReportExports from './report-exports';

type Dataset={id:string;created_at:string};
type Incident={id:string;service:string;started_at:string;status:string};
type Claim={service?:string;truncated?:boolean;severity?:string;text:string;evidence_id:string;quote:string};
type Hypothesis={statement:string;evidence_ids:string[];causal_support:string};
type Report={service_counts?:{service:string;total:number;[key:string]:string|number}[];status:string;summary:string;mode:string;confidence_level:string;observations:Claim[];primary_hypothesis:Hypothesis|null;alternative_hypotheses:Hypothesis[];unknowns:string[];verification_steps:string[];evidence_ids:string[];model_version:string;prompt_version:string;tool_version:string;corpus_version:string;dataset_version:string;timing_ms:number;contradictions:{note:string;evidence_ids:string[]}[]};
type Trace={tool_name:string;status:string;elapsed_ms:number;args_digest:string};
type Run={id:string;state:string;report:Report|null;traces:Trace[]};
type Evidence={evidence_id:string;source_type:string;excerpt:string;excerpt_sha256:string;source:Record<string,unknown>};
const terminal=new Set(['DONE','INCONCLUSIVE','PARTIAL','FAILED']);

export default function Home(){
  const [token,setToken]=useState(''); const [secret,setSecret]=useState(''); const [error,setError]=useState('');
  const [datasets,setDatasets]=useState<Dataset[]>([]); const [dataset,setDataset]=useState('');
  const [incidents,setIncidents]=useState<Incident[]>([]); const [incident,setIncident]=useState('');
  const [question,setQuestion]=useState('What evidence explains the checkout incident, and what remains uncertain?');
  const [run,setRun]=useState<Run|null>(null); const [busy,setBusy]=useState(false); const [progress,setProgress]=useState<string[]>([]);
  const [evidence,setEvidence]=useState<Evidence|null>(null); const drawer=useRef<HTMLDialogElement>(null);
  const [rating,setRating]=useState('correct'); const [notes,setNotes]=useState(''); const [saved,setSaved]=useState(false);
  const revision=useRef(0);const submitting=useRef(false);const [saving,setSaving]=useState(false);
  const [feedbackError,setFeedbackError]=useState('');
  const controller=useRef<AbortController|null>(null);
  const live=useRef(true);const session=useRef(token);const sessionGeneration=useRef(0);const viewGeneration=useRef(0);
  const issuance=useRef(0);const reads=useRef({sequence:0,complete:false});const evidenceGeneration=useRef(0);
  function replaceSession(capability:string){
    issuance.current++;sessionGeneration.current++;changeView();
    session.current=capability;setToken(capability);
  }
  function context(){const generation=sessionGeneration.current;const capability=token;return ()=>live.current && sessionGeneration.current===generation && session.current===capability;}
  function editFeedback(){
    revision.current++;setSaved(false);setFeedbackError('');
  }
  function changeView(){
    viewGeneration.current++;controller.current?.abort();reads.current={sequence:0,complete:false};
    setRun(null);setEvidence(null);setProgress([]);setBusy(false);
    editFeedback();setRating('correct');setNotes('');submitting.current=false;setSaving(false);
  }
  // Every GET takes its place before dispatch. Terminal state is immutable,
  // even when a newer request was already in flight when it arrived.
  async function readRun(identity:string,manual=false){
    const owner=context();const view=reads.current;const request=++view.sequence;const alreadyComplete=view.complete;
    const current=()=>owner() && reads.current===view;
    try{
      const value:Run=await api('/investigations/'+identity);
      if(!current())return false;
      if(value.id!==identity)throw new Error('Unexpected investigation result');
      const complete=terminal.has(value.state);
      if(!view.complete && (complete || request===view.sequence)){
        view.complete=complete;setRun(value);
        if(complete)setBusy(false);
      }
      return complete;
    }catch(error){
      if(current() && request===view.sequence && (!view.complete || alreadyComplete)){
        if(manual)setError(String(error));
        else throw error;
      }
      return false;
    }
  }
  async function inspectRun(identity:string){
    changeView();setError('');await readRun(identity,true);
  }

  async function api(path:string,body?:unknown,method?:string){
    const response=await fetch('/api/v1'+path,{method:method || (body===undefined?'GET':'POST'),cache:'no-store',
      headers:{Authorization:'Bearer '+token,...(body===undefined?{}:{'Content-Type':'application/json'})},
      ...(body===undefined?{}:{body:JSON.stringify(body)})});
    if(!response.ok){const result=await response.json().catch(()=>({error:'request_failed'}));throw new Error(result.error || 'Request failed');}
    return response.status===204?null:response.json();
  }
  async function login(event:FormEvent){
    event.preventDefault();setError('');
    const request=++issuance.current;const owner=context();
    const current=()=>owner() && issuance.current===request;
    try{
      const response=await fetch('/api/v1/session',{method:'POST',headers:{'X-Bootstrap-Secret':secret}});
      if(!response.ok)throw new Error('Unable to start session');
      // Consume obsolete successes so only their abandoned grants are retired.
      const issued=(await response.json())?.access_token;
      if(typeof issued!=='string' || !issued)throw new Error('Unable to start session');
      if(!current()){
        if(issued!==session.current)await revoke(issued);
        // Revalidate current library access after cleanup without replacing
        // the user's selection with the result of an obsolete request.
        const active=session.current;const generation=sessionGeneration.current;
        if(live.current && active){
          const check=await fetch('/api/v1/datasets',{cache:'no-store',headers:{Authorization:'Bearer '+active}});
          if(live.current && generation===sessionGeneration.current && check.status===401)
            setError('Session expired. Sign in again.');
        }
        return;
      }
      replaceSession(issued);setSecret('');
    }catch{if(current())setError('Unable to start session');}
  }
  useEffect(()=>{if(!token)return;let active=true;const current=context();
    api('/datasets').then(value=>{if(active && current()){setDatasets(value.items);setDataset(value.items[0]?.id || '');}}).catch(error=>{if(active && current())setError(String(error));});
    return ()=>{active=false;};
    // Token is intentionally kept only in memory.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  },[token]);
  useEffect(()=>{if(!token || !dataset)return;let active=true;const current=context();
    api('/incidents?dataset_id='+encodeURIComponent(dataset)).then(value=>{if(active && current()){setIncidents(value.items);setIncident(value.items[0]?.id || '');}}).catch(error=>{if(active && current())setError(String(error));});
    return ()=>{active=false;};
    // eslint-disable-next-line react-hooks/exhaustive-deps
  },[dataset,token]);
  useEffect(()=>{live.current=true;return()=>{live.current=false;issuance.current++;sessionGeneration.current++;viewGeneration.current++;controller.current?.abort();};},[]);

  async function follow(identity:string){
    controller.current?.abort(); const abort=new AbortController();controller.current=abort;const owner=context();const generation=viewGeneration.current;const current=()=>owner() && !abort.signal.aborted && viewGeneration.current===generation;
    let cursor='0';
    try{
      for(let connection=0;connection<6;connection++){
        const response=await fetch(`/api/v1/investigations/${identity}/events`,{signal:abort.signal,
          headers:{Authorization:'Bearer '+token,'Last-Event-ID':cursor}});
        if(!current())return;
        if(!response.ok || !response.body)throw new Error('Progress stream unavailable; refresh the result below.');
        const reader=response.body.getReader();const decoder=new TextDecoder();let buffer='';
        while(true){
          const chunk=await reader.read();if(!current()){await reader.cancel();return;} if(chunk.done)break;
          buffer+=decoder.decode(chunk.value,{stream:true});
          let end:number;
          while((end=buffer.indexOf('\n\n'))>=0){
            const frame=buffer.slice(0,end);buffer=buffer.slice(end+2);
            const id=frame.match(/^id: (\d+)$/m);if(id)cursor=id[1];
            const payload=frame.match(/^data: (.+)$/m);
            if(frame.includes('event: authentication_expired'))throw new Error('Session expired. Sign in again to inspect the accepted run.');
            if(payload){const data=JSON.parse(payload[1]);if(data.state)setProgress(previous=>[...previous.slice(-30),data.state]);
              if(data.tool)setProgress(previous=>[...previous.slice(-30),`${data.tool}: ${data.status}`]);}
          }
          const complete=await readRun(identity);if(!current())return;
          if(complete){await reader.cancel();return;}
        }
        const complete=await readRun(identity);if(!current())return;
        if(complete)return;
      }
      if(current() && !reads.current.complete)setError('The run remains accepted. Use Refresh result to inspect its durable status.');
    }catch(error){if(current() && !reads.current.complete)setError(String(error));}
    finally{if(current())setBusy(false);}
  }
  async function investigate(event:FormEvent){
    event.preventDefault();const owner=context();changeView();const generation=viewGeneration.current;const current=()=>owner() && viewGeneration.current===generation;setError('');setBusy(true);
    try{
      const response=await fetch('/api/v1/investigations',{method:'POST',headers:{Authorization:'Bearer '+token,'Content-Type':'application/json','Idempotency-Key':crypto.randomUUID()},
        body:JSON.stringify({incident_id:incident,question,options:{dataset_id:dataset,provider:'offline'}})});
      const accepted=await response.json();if(!current())return;if(!response.ok)throw new Error(accepted.error || 'Investigation not accepted');
      setRun({id:accepted.investigation_id,state:'NEW',report:null,traces:[]}); await follow(accepted.investigation_id);
    }catch(error){if(current()){setError(String(error));setBusy(false);}}
  }
  async function openEvidence(identity:string){
    if(!run)return;const owner=context();const generation=viewGeneration.current;const request=++evidenceGeneration.current;
    const current=()=>owner() && request===evidenceGeneration.current;
    try{const value=await api(`/investigations/${run.id}/evidence/${encodeURIComponent(identity)}`);if(current() && viewGeneration.current===generation){setEvidence(value);drawer.current?.showModal();}}
    catch(error){if(current() && viewGeneration.current===generation)setError(String(error));}
  }
  async function feedback(event:FormEvent){
    event.preventDefault();if(!run || submitting.current)return;
    const owner=context();const generation=viewGeneration.current;const submitted=revision.current;
    const current=()=>owner() && generation===viewGeneration.current;
    submitting.current=true;setSaving(true);setSaved(false);setFeedbackError('');
    try{
      await api('/feedback',{investigation_id:run.id,rating,notes});
      if(current() && submitted===revision.current){setSaved(true);setNotes('');}
    }catch(error){
      if(current())setFeedbackError(String(error));
    }finally{
      if(current()){submitting.current=false;setSaving(false);}
    }
  }
  async function logout(){
    replaceSession('');setDatasets([]);setDataset('');setIncidents([]);setIncident('');setError('');
    await revoke(token);
  }
  async function revoke(capability:string){try{await fetch('/api/v1/session',{method:'DELETE',headers:{Authorization:'Bearer '+capability},cache:'no-store'});}catch{/* Local session is already retired. */}}
  const report=run?.report;
  return <main>
    <header><div><h1>TraceOps</h1><p>Investigate checkout incidents with inspectable evidence.</p></div>{token&&<button onClick={logout}>Sign out</button>}</header>
    <aside className="notice">Offline deterministic verification mode. Quoted observations are checked; causal hypotheses remain unverified.</aside>
    {error&&<p role="alert" className="error">{error}</p>}
    {!token?<section><h2>Start a local session</h2><form onSubmit={login}>
      <label htmlFor="secret">Bootstrap secret</label><input id="secret" type="password" autoComplete="off" value={secret} onChange={e=>setSecret(e.target.value)} required/>
      <button type="submit">Sign in</button></form></section>:<>
      <section><h2>Incident library</h2>{!datasets.length?<p>No incident dataset is ready. Run the documented seed command first.</p>:<form onSubmit={investigate}>
        <label htmlFor="dataset">Dataset</label><select id="dataset" value={dataset} disabled={busy} onChange={e=>{changeView();setDataset(e.target.value);}}>{datasets.map(item=><option key={item.id} value={item.id}>{item.created_at} · {item.id.slice(0,8)}</option>)}</select>
        <label htmlFor="incident">Incident</label><select id="incident" value={incident} disabled={busy} onChange={e=>{changeView();setIncident(e.target.value);}}>{incidents.map(item=><option key={item.id} value={item.id}>{item.service} · {item.started_at} · {item.status}</option>)}</select>
        <label htmlFor="question">Investigation question</label><textarea id="question" maxLength={2000} value={question} onChange={e=>setQuestion(e.target.value)} required/>
        <button type="submit" disabled={busy || !incident}>Investigate</button>
      </form>}</section>
      <Evaluations key={busy?'active':'idle'} token={token} disabled={busy} inspect={inspectRun}/>
      {run&&<section aria-labelledby="progress"><h2 id="progress">Investigation progress</h2><p role="status">{run.state}</p><p className="muted">Run {run.id}</p>
        <ol>{progress.map((item,index)=><li key={index}>{item}</li>)}</ol>
        <button onClick={()=>void readRun(run.id,true)}>Refresh result</button>
        <details><summary>Tool trace</summary>{run.traces.map(trace=><p key={trace.tool_name}>{trace.tool_name}: {trace.status}, {trace.elapsed_ms} ms · {trace.args_digest}</p>)}</details>
      </section>}
      {report&&<section aria-labelledby="report"><h2 id="report">Evidence-grounded report</h2><p>{report.summary}</p>
        {!!report.service_counts?.length&&<div><strong>Logs by service</strong><ul>{report.service_counts.map(row=>
          <li key={row.service}>{row.service} · {row.total} ({['CRITICAL','ERROR','WARNING','INFO','DEBUG'].filter(k=>row[k]).map(k=>k+' '+row[k]).join(', ')})</li>)}</ul></div>}
        {report.status==='DONE'&&<p>Workflow complete. This status does not confirm a fault or diagnosis.</p>}<p>Confidence: {report.confidence_level} · {report.mode}</p>
        {run&&terminal.has(run.state)&&<ReportExports key={run.id} token={token} identity={run.id} status={run.state} disabled={busy}/>}
        <h3>Observed quotations</h3>{report.observations?.length?report.observations.map((claim,index)=><blockquote key={index}><strong>{claim.service && claim.service+' · '}{claim.severity} {claim.truncated ? 'Truncated — inspect the full message' : claim.truncated === undefined ? 'Excerpt — check original context' : ''}</strong><p>{claim.text}</p><button onClick={()=>openEvidence(claim.evidence_id)}>Inspect observation {index+1}</button></blockquote>):<p>No supported observations are available.</p>}
        <h3>Primary hypothesis — unverified</h3><p>{report.primary_hypothesis?.statement || 'No supported hypothesis is available.'}</p>
        <h3>Alternatives — unverified</h3><ul>{report.alternative_hypotheses?.map((item,index)=><li key={index}>{item.statement}</li>)}</ul>
        <h3>Unknowns and conflicting observations</h3><ul>{report.unknowns?.map((item,index)=><li key={index}>{item}</li>)}{report.contradictions?.map((item,index)=><li key={'c'+index}>{item.note}</li>)}</ul>
        <h3>Verification steps</h3><ul>{report.verification_steps?.map((item,index)=><li key={index}>{item}</li>)}</ul>
        <details><summary>All evidence and versions</summary>{report.evidence_ids?.map(id=><button key={id} onClick={()=>openEvidence(id)}>{id}</button>)}<p>Model {report.model_version} · prompt {report.prompt_version} · tools {report.tool_version}</p><p>Dataset {report.dataset_version} · corpus {report.corpus_version} · {report.timing_ms} ms</p></details>
        <form onSubmit={feedback}><h3>Feedback</h3><label htmlFor="rating">Assessment</label><select id="rating" value={rating} onChange={e=>{editFeedback();setRating(e.target.value);}}><option value="correct">Correct</option><option value="partially_correct">Partially correct</option><option value="unsupported">Unsupported</option><option value="incorrect">Incorrect</option></select>
          <label htmlFor="notes">Feedback notes</label><textarea id="notes" maxLength={2000} value={notes} onChange={e=>{editFeedback();setNotes(e.target.value);}}/>
          <button type="submit" disabled={saving}>Save feedback</button>
          {feedbackError&&<p role="alert" className="error">{feedbackError}</p>}{saved&&<p role="status">Feedback saved</p>}
        </form></section>}
    </>}
    <dialog ref={drawer} aria-labelledby="evidence-heading"><h2 id="evidence-heading">Evidence source</h2>{evidence&&<><p>{evidence.evidence_id} · {evidence.source_type}</p><pre>{evidence.source_type==='log' && typeof evidence.source.message==='string' ? evidence.source.message : evidence.excerpt}</pre><details><summary>Source metadata</summary><pre>{JSON.stringify(evidence.source,null,2)}</pre><p>Excerpt SHA-256 {evidence.excerpt_sha256}</p></details></>}<button onClick={()=>drawer.current?.close()}>Close evidence</button></dialog>
  </main>;
}
