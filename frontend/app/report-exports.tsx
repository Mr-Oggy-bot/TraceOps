'use client';
import {useEffect,useRef,useState} from 'react';

export default function ReportExports({token,identity,status,disabled}:{token:string;identity:string;status:string;disabled:boolean}){
  const [working,setWorking]=useState('');const [message,setMessage]=useState('');const [error,setError]=useState('');
  const live=useRef(true);const generation=useRef(0);const pending=useRef(new Set<AbortController>());
  const access=useRef({token,identity,status,disabled});
  if(access.current.token!==token || access.current.identity!==identity || access.current.status!==status || access.current.disabled!==disabled)generation.current++;
  access.current={token,identity,status,disabled};
  function invalidate(){generation.current++;for(const controller of pending.current)controller.abort();pending.current.clear();}
  useEffect(()=>{live.current=true;return()=>{live.current=false;invalidate();};},[]);
  useEffect(()=>{invalidate();setWorking('');setMessage('');setError('');},[token,identity,status,disabled]);
  async function download(format:'markdown'|'pdf'){
    const origin={token,identity,generation:generation.current};const controller=new AbortController();pending.current.add(controller);
    const current=()=>live.current && !controller.signal.aborted && generation.current===origin.generation &&
      access.current.token===origin.token && access.current.identity===origin.identity && !access.current.disabled;
    setWorking(format);setMessage('');setError('');
    const headers={Authorization:'Bearer '+origin.token};
    try{
      const response=await fetch(`/api/v1/investigations/${encodeURIComponent(origin.identity)}/export?format=${format}`,
        {headers,cache:'no-store',signal:controller.signal});
      if(!current())return;
      if(!response.ok){const body=await response.json().catch(()=>({error:'export_failed'}));if(current())throw new Error(body.error || 'export_failed');return;}
      const blob=await response.blob();if(!current())return;
      if(blob.size>4*1024*1024)throw new Error('export_output_too_large');
      // A revoked/expired session must not deliver an already-buffered body.
      const authorized=await fetch(`/api/v1/investigations/${encodeURIComponent(origin.identity)}/export-authorization`,
        {headers,cache:'no-store',signal:controller.signal});
      if(!current())return;
      if(!authorized.ok)throw new Error('Export authorization expired. Sign in again to download.');
      const expected=format==='pdf'?'application/pdf':'text/markdown';
      if(!response.headers.get('content-type')?.startsWith(expected))throw new Error('export_invalid_response');
      const url=URL.createObjectURL(blob);
      try{
        if(!current())return;
        const link=document.createElement('a');link.href=url;link.download=`traceops-investigation-${origin.identity}.${format==='pdf'?'pdf':'md'}`;
        document.body.appendChild(link);link.click();link.remove();setMessage(`${format==='pdf'?'PDF':'Markdown'} download started.`);
      }finally{URL.revokeObjectURL(url);}
    }catch(cause){if(current())setError(cause instanceof Error?cause.message:'Export failed. Try again.');}
    finally{pending.current.delete(controller);if(current())setWorking('');}
  }
  return <div aria-label="Report exports">
    <button disabled={disabled || !!working} onClick={()=>void download('markdown')}>Download report Markdown</button>{' '}
    <button disabled={disabled || !!working} onClick={()=>void download('pdf')}>Download report PDF</button>
    <p role="status" aria-live="polite">{working?`Preparing ${working==='pdf'?'PDF':'Markdown'} export…`:message}</p>
    {error&&<p role="alert">{error}</p>}
  </div>;
}
