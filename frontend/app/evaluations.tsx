'use client';
import {useEffect,useRef,useState} from 'react';

type Measure={numerator:number;denominator:number;value:number|null;interval_95:number[]|null};
type Metric={top1_generator_agreement:Measure;hit_at_5:Measure;set_recall_at_5:Measure;mrr:Measure;human_citation_support:Measure;citation_coverage:Measure;repeat_consistency:Measure;p95_ms:number;error_count:number;diagnosis_attempts?:Measure;explicit_abstentions?:Measure;qualified_hypotheses?:Measure;confident_predictions?:Measure;confident_correct?:Measure;confident_incorrect?:Measure;classification_unresolved?:Measure};
type Row={case_id:string;strategy:string;repetition:number;family:string;question:string;summary:string;predicted_cause:string|null;correct:boolean;abstained:boolean;error_categories:string[];investigation_id:string};
type Evaluation={id:string;schema_version:number;manifest:{human_audit:string;model_version:string;answerable_cases:number;control_cases:number;repetitions:number;manifest_sha256:string};metrics:Record<string,Metric>;results:Row[];limitations:string[]};
type Listing={id:string;created_at:string;manifest:Evaluation['manifest']};

export default function Evaluations({token,disabled,inspect}:{token:string;disabled:boolean;inspect:(id:string)=>Promise<void>}){
  const [items,setItems]=useState<Listing[]>([]);const [selected,setSelected]=useState('');
  const [evaluation,setEvaluation]=useState<Evaluation|null>(null);const [loading,setLoading]=useState(false);
  const [evaluationToken,setEvaluationToken]=useState('');const [secret,setSecret]=useState('');
  const [detailRevision,setDetailRevision]=useState(0);
  const live=useRef(true);const epoch=useRef(0);const pending=useRef(new Set<AbortController>());
  const access=useRef({token,evaluationToken,disabled,selected});
  const accessGeneration=useRef(0);const authorizationSequence=useRef(0);const listSequence=useRef(0);
  // Invalidate old closures during render, before any effect cleanup can run.
  if(access.current.token!==token || access.current.evaluationToken!==evaluationToken || access.current.disabled!==disabled)accessGeneration.current++;
  access.current={token,evaluationToken,disabled,selected};
  const [error,setError]=useState('');const [page,setPage]=useState(0);const [downloading,setDownloading]=useState(false);
  function invalidateDownloads(){epoch.current++;for(const controller of pending.current)controller.abort();pending.current.clear();if(live.current)setDownloading(false);}
  useEffect(()=>{live.current=true;return()=>{live.current=false;authorizationSequence.current++;invalidateDownloads();};},[]);
  useEffect(()=>{invalidateDownloads();},[token,evaluationToken,disabled,selected]);
  function stale(){return new DOMException('Stale evaluation request','AbortError');}
  function requestContext(forSelection=false){
    const generation=accessGeneration.current;const session=token;const capability=evaluationToken;const identity=selected;
    return {capability,current:()=>live.current && accessGeneration.current===generation && !access.current.disabled &&
      access.current.token===session && access.current.evaluationToken===capability && (!forSelection || access.current.selected===identity)};
  }
  // Cleanup always retires its captured capability, never the latest state.
  function retire(capability:string){if(capability)void fetch('/api/v1/session',{method:'DELETE',headers:{Authorization:'Bearer '+capability},cache:'no-store'});}
  async function authorize(){
    const generation=accessGeneration.current;const session=token;const sequence=++authorizationSequence.current;
    const current=()=>live.current && sequence===authorizationSequence.current && generation===accessGeneration.current &&
      access.current.token===session && !access.current.disabled;
    setError('');try{
      const response=await fetch('/api/v1/session',{method:'POST',headers:{'X-Bootstrap-Secret':secret,'X-Session-Purpose':'evaluation'},cache:'no-store'});
      if(!response.ok)throw new Error('Evaluation authorization unavailable. Finish active investigations first.');
      const capability=(await response.json()).access_token;
      if(!current()){retire(capability);return;}
      setEvaluationToken(capability);setSecret('');
    }catch(value){if(current())setError(String(value));}
  }
  type ReadContext={capability:string;current:()=>boolean;signal?:AbortSignal};
  async function read(path:string,request:ReadContext){
    if(!request.current())throw stale();
    const response=await fetch('/api/v1/evaluations'+path,{headers:{Authorization:'Bearer '+request.capability},cache:'no-store',signal:request.signal});
    if(!request.current())throw stale();
    if(!response.ok){
      const message=response.status===401?'Session expired. Sign in again.':'Evaluation unavailable. Refresh the list or retry.';
      if([401,403,409].includes(response.status)){
        // This authorization failure belongs only to its originating generation.
        invalidateDownloads();setError(message);setEvaluation(null);setItems([]);setSelected('');setEvaluationToken('');
      }
      throw new Error(message);
    }
    const value=await response.json();if(!request.current())throw stale();return value;
  }
  useEffect(()=>{
    if(!evaluationToken || disabled)return;let active=true;const origin=requestContext();
    const request={...origin,current:()=>active && origin.current()};
    const interval=setInterval(()=>{void read('',request).catch(value=>{
      if(request.current()){setError(String(value));setEvaluation(null);setItems([]);setSelected('');}
    });},2000);
    return()=>{active=false;clearInterval(interval);};
    // eslint-disable-next-line react-hooks/exhaustive-deps
  },[evaluationToken,disabled,token]);
  useEffect(()=>{
    if(!evaluationToken || disabled)return;let active=true;const origin=requestContext();const sequence=++listSequence.current;
    const request={...origin,current:()=>active && sequence===listSequence.current && origin.current()};
    setLoading(true);setError('');
    read('',request).then(value=>{if(request.current()){setItems(value.items);setSelected(value.items[0]?.id || '');setLoading(false);}})
      .catch(value=>{if(request.current()){setError(String(value));setLoading(false);}});
    const capability=evaluationToken;
    return()=>{active=false;retire(capability);};
    // eslint-disable-next-line react-hooks/exhaustive-deps
  },[evaluationToken,disabled,token]);
  useEffect(()=>{
    if(!selected || !evaluationToken || disabled)return;let active=true;const origin=requestContext(true);
    const request={...origin,current:()=>active && origin.current()};
    setLoading(true);setError('');setEvaluation(null);setPage(0);
    read('/'+encodeURIComponent(selected),request).then(value=>{if(request.current()){setEvaluation(value);setLoading(false);}})
      .catch(value=>{if(request.current()){setError(String(value));setLoading(false);}});
    return()=>{active=false;};
    // eslint-disable-next-line react-hooks/exhaustive-deps
  },[selected,evaluationToken,disabled,token,detailRevision]);
  async function refresh(){
    const origin=requestContext(true);const sequence=++listSequence.current;
    const request={...origin,current:()=>sequence===listSequence.current && origin.current()};
    if(!request.current())return;setLoading(true);setError('');
    try{const value=await read('',request);if(!request.current())return;
      setItems(value.items);setEvaluation(null);setPage(0);
      setSelected(value.items.some((item:Listing)=>item.id===selected)?selected:value.items[0]?.id || '');
      setDetailRevision(value=>value+1);
    }catch(value){if(request.current())setError(String(value));}finally{if(request.current())setLoading(false);}
  }
  function metric(value:Measure,human=false){return value.value===null?(human?'Not audited':'No eligible cases'):`${value.numerator.toFixed(2).replace(/\.00$/,'')}/${value.denominator} (${(value.value*100).toFixed(1)}%)`;}
  async function download(){if(!evaluation || downloading || disabled || !evaluationToken)return;setDownloading(true);
    const generation=epoch.current;const identity=evaluation.id;const origin=requestContext(true);
    const controller=new AbortController();pending.current.add(controller);
    const current=()=>origin.current() && !controller.signal.aborted && epoch.current===generation;
    const request={...origin,current,signal:controller.signal};
    try{const value=await read('/'+encodeURIComponent(identity),request);if(!current())return;
      // Reauthorize after body delivery, including revocation in another tab.
      await read('',request);if(!current())return;
      const url=URL.createObjectURL(new Blob([JSON.stringify(value,null,2)],{type:'application/json'}));
      try{if(!current())return;const anchor=document.createElement('a');anchor.href=url;anchor.download=`traceops-evaluation-${identity}.json`;
        if(current())anchor.click();}finally{setTimeout(()=>URL.revokeObjectURL(url),1000);}
    }catch(value){if(current()){setEvaluation(null);setItems([]);setEvaluationToken('');setError(String(value));}}
    finally{pending.current.delete(controller);if(current())setDownloading(false);}}
  const failures=evaluation?.results.filter(row=>!row.correct || row.error_categories.length>0) || [];
  return <section aria-labelledby="evaluation-heading"><h2 id="evaluation-heading">Evaluation comparison</h2>
    <p>Offline test-adapter results against provisional generator labels. Human citation support is reported separately.</p>
    {disabled?<p>Evaluation labels are unavailable during an active investigation.</p>:!evaluationToken?<form onSubmit={event=>{event.preventDefault();void authorize();}}><label htmlFor="evaluation-secret">Evaluation bootstrap secret</label><input id="evaluation-secret" type="password" value={secret} onChange={event=>setSecret(event.target.value)} autoComplete="off" required/><button type="submit">Open evaluation mode</button></form>:null}
    {error&&!evaluationToken&&<p role="alert" className="error">{error}</p>}
    {evaluationToken&&!disabled&&<>
    <button onClick={refresh} disabled={loading}>Refresh evaluations</button>
    {error&&<p role="alert" className="error">{error}</p>}
    {loading?<p role="status">Loading evaluation results…</p>:!items.length?<p>No completed evaluation is available. Run python scripts/community.py evaluate after starting the demo.</p>:null}
    {!!items.length&&<><label htmlFor="evaluation-selector">Completed evaluation</label><select id="evaluation-selector" value={selected} onChange={event=>setSelected(event.target.value)}>
      {items.map(item=><option key={item.id} value={item.id}>{item.created_at} · {item.id.slice(0,8)}</option>)}</select></>}
    {evaluation&&<><p role="status">Human audit: {evaluation.manifest.human_audit}</p>
      <p>{evaluation.manifest.answerable_cases} answerable cases + {evaluation.manifest.control_cases} controls; {evaluation.manifest.repetitions} repetition(s). Model: {evaluation.manifest.model_version}.</p>
      <div className="table-scroll"><table><caption>Baseline and agent metrics; first-repetition quality denominators</caption><thead><tr><th scope="col">Strategy</th><th scope="col">Generator agreement</th><th scope="col">Hit@5</th><th scope="col">Set Recall@5</th><th scope="col">MRR</th><th scope="col">Human support</th><th scope="col">Run p95</th></tr></thead>
        <tbody>{Object.entries(evaluation.metrics).map(([name,value])=><tr key={name}><th scope="row">{name}</th><td>{metric(value.top1_generator_agreement)}</td><td>{metric(value.hit_at_5)}</td><td>{metric(value.set_recall_at_5)}</td><td>{metric(value.mrr)}</td><td>{metric(value.human_citation_support,true)}</td><td>{(value.p95_ms/1000).toFixed(2)} s</td></tr>)}</tbody></table></div>
      <button onClick={download} disabled={downloading}>Download evaluation JSON</button>
      {evaluation.schema_version>=2&&<div className="table-scroll"><table><caption>Causal commitment; first-repetition heldout cases. Correct/incorrect rates condition on confident predictions.</caption><thead><tr><th scope="col">Strategy</th><th scope="col">Diagnosis attempts</th><th scope="col">Explicit abstentions</th><th scope="col">Qualified hypotheses</th><th scope="col">Confident predictions</th><th scope="col">Confident correct</th><th scope="col">Confident incorrect</th><th scope="col">Unresolved or mixed</th></tr></thead><tbody>
        {Object.entries(evaluation.metrics).map(([name,value])=><tr key={name}><th scope="row">{name}</th>{(['diagnosis_attempts','explicit_abstentions','qualified_hypotheses','confident_predictions','confident_correct','confident_incorrect','classification_unresolved'] as const).map(key=><td key={key}>{value[key]?.value===null?'No predictions':value[key]?metric(value[key]!):'Unavailable'}</td>)}</tr>)}
      </tbody></table></div>}
      <h3>Per-case failures and abstentions</h3><p>{failures.length} recorded outcomes require review. Labels below are generator assignments, not human-adjudicated diagnoses.</p>
      {failures.slice(page*10,page*10+10).map(row=><article className="case-review" key={row.investigation_id}>
        <h4>Case {row.case_id.slice(0,8)} · {row.strategy} · repeat {row.repetition}</h4><p>{row.question}</p>
        <p>Generator family: {row.family.replaceAll('_',' ')}. Output: {row.predicted_cause || (row.abstained?'Explicit abstention':'See report; no confident prediction')}.</p><p>{row.summary}</p>
        <p>Categories: {row.error_categories.join(', ') || 'none'}</p><button onClick={()=>inspect(row.investigation_id).catch(value=>setError(String(value)))}>Inspect investigation {row.investigation_id.slice(0,8)}</button>
      </article>)}
      {failures.length>10&&<nav aria-label="Evaluation outcomes"><button disabled={page===0} onClick={()=>setPage(page-1)}>Previous outcomes</button><span>Page {page+1} of {Math.ceil(failures.length/10)}</span><button disabled={(page+1)*10>=failures.length} onClick={()=>setPage(page+1)}>Next outcomes</button></nav>}
      <details><summary>Evaluation methodology and limits</summary><p>Manifest SHA-256: {evaluation.manifest.manifest_sha256}</p><ul>{evaluation.limitations.map((value,index)=><li key={index}>{value}</li>)}</ul></details>
    </>}
    </>}
  </section>;
}
