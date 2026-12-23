import {test,expect,Page} from '@playwright/test';
import {readFile} from 'node:fs/promises';

const dataset='11111111-1111-4111-8111-111111111111',incident='22222222-2222-4222-8222-222222222222';
const ids=['33333333-3333-4333-8333-333333333333','44444444-4444-4444-8444-444444444444'];
function report(id:string){return {id,state:'DONE',traces:[],report:{status:'DONE',summary:'Recorded cause remains unverified.',mode:'offline_test_adapter',confidence_level:'low',observations:[],primary_hypothesis:null,alternative_hypotheses:[],unknowns:['Cause is unverified.'],verification_steps:[],evidence_ids:[],contradictions:[]}};}

async function mocked(page:Page){
  let sessions=0,runs=0,deny=false;const authorizations:string[]=[];
  await page.route('**/api/v1/**',async route=>{
    const url=new URL(route.request().url()),path=url.pathname,method=route.request().method();
    let body:unknown={};let status=200;
    if(path.endsWith('/session')){if(method==='POST')body={access_token:'session-'+(++sessions),purpose:'investigation'};else status=204;}
    else if(path.endsWith('/datasets'))body={items:[{id:dataset,created_at:'2026-12-02T00:00:00Z'}]};
    else if(path.endsWith('/incidents'))body={items:[{id:incident,service:'checkout',started_at:'2026-12-02T00:00:00Z',status:'resolved'},
      {id:'55555555-5555-4555-8555-555555555555',service:'payments',started_at:'2026-12-02T00:00:00Z',status:'resolved'}]};
    else if(path.endsWith('/investigations')&&method==='POST')body={investigation_id:ids[(runs++)%2]};
    else if(path.endsWith('/events')){await route.fulfill({status:200,contentType:'text/event-stream',body:'event: terminal\ndata: {"state":"DONE"}\n\n'});return;}
    else if(path.endsWith('/export-authorization')){authorizations.push(route.request().headers()['authorization']);status=deny?401:204;}
    else if(path.endsWith('/export')){const pdf=url.searchParams.get('format')==='pdf';await route.fulfill({status:200,contentType:pdf?'application/pdf':'text/markdown; charset=utf-8',body:pdf?'%PDF-1.4\nsynthetic fixture':'# Canonical Markdown fixture\nUnverified cause.'});return;}
    else if(/\/investigations\/[a-f0-9-]+$/.test(path))body=report(path.split('/').at(-1)!);
    await route.fulfill({status,contentType:'application/json',...(status===204?{}:{body:JSON.stringify(body)})});
  });
  async function login(){await page.getByLabel('Bootstrap secret',{exact:true}).fill('synthetic-browser-secret');await page.getByRole('button',{name:'Sign in',exact:true}).click();await expect(page.getByLabel('Incident',{exact:true})).not.toHaveValue('');}
  async function investigate(){await page.getByRole('button',{name:'Investigate',exact:true}).click();await expect(page.getByRole('button',{name:'Download report Markdown'})).toBeVisible();}
  await page.goto('/');await login();await investigate();
  return {login,investigate,deny:(value:boolean)=>{deny=value;},authorizations};
}

async function holdExport(page:Page,error=false){
  let release!:()=>void,arrived!:()=>void;let once=true;
  const pending=new Promise<void>(resolve=>{arrived=resolve;});const unlock=new Promise<void>(resolve=>{release=resolve;});
  await page.route('**/api/v1/investigations/*/export?*',async route=>{
    if(!once){await route.fallback();return;}once=false;arrived();await unlock;
    try{await route.fulfill({status:error?401:200,contentType:error?'application/json':'text/markdown',body:error?'{"error":"session_expired_or_invalid"}':'# Obsolete bytes'});}catch{/* An invalidated request may already be aborted. */}
  });
  return {pending,release};
}

test('authorized Markdown and PDF downloads show completion and correct names',async({page})=>{
  const fixture=await mocked(page);
  for(const format of ['Markdown','PDF']){
    const waiting=page.waitForEvent('download');await page.getByRole('button',{name:'Download report '+format}).click();
    const download=await waiting;expect(download.suggestedFilename()).toBe(`traceops-investigation-${ids[0]}.${format==='PDF'?'pdf':'md'}`);
    const content=await readFile((await download.path())!,'utf8');expect(content).toContain(format==='PDF'?'%PDF':'Canonical Markdown');
    await expect(page.getByText(format+' download started.',{exact:true})).toBeVisible();
  }
  expect(fixture.authorizations).toEqual(['Bearer session-1','Bearer session-1']);
});

for(const change of ['logout','admission','selection'])test(`late export discarded after ${change}; fresh download remains usable`,async({page})=>{
  const fixture=await mocked(page);const pending=await holdExport(page);let count=0;page.on('download',()=>count++);
  await page.getByRole('button',{name:'Download report Markdown'}).click();await pending.pending;
  if(change==='logout'){await page.getByRole('button',{name:'Sign out',exact:true}).click();await fixture.login();await fixture.investigate();}
  else if(change==='admission'){await fixture.investigate();}
  else{await page.getByLabel('Incident',{exact:true}).selectOption('55555555-5555-4555-8555-555555555555');await expect(page.getByRole('button',{name:'Download report Markdown'})).toHaveCount(0);await fixture.investigate();}
  pending.release();await page.waitForTimeout(200);expect(count).toBe(0);
  const waiting=page.waitForEvent('download');await page.getByRole('button',{name:'Download report Markdown'}).click();await waiting;expect(count).toBe(1);
});

test('obsolete authorization error cannot affect replacement session or its export',async({page})=>{
  const fixture=await mocked(page);const pending=await holdExport(page,true);
  await page.getByRole('button',{name:'Download report Markdown'}).click();await pending.pending;
  await page.getByRole('button',{name:'Sign out',exact:true}).click();await fixture.login();await fixture.investigate();
  pending.release();await page.waitForTimeout(200);
  await expect(page.getByText('session_expired_or_invalid',{exact:true})).toHaveCount(0);
  const waiting=page.waitForEvent('download');await page.getByRole('button',{name:'Download report PDF'}).click();await waiting;
  expect(fixture.authorizations.at(-1)).toBe('Bearer session-2');
});

test('post-body revocation blocks delivery; retry succeeds without clearing session',async({page})=>{
  const fixture=await mocked(page);fixture.deny(true);let count=0;page.on('download',()=>count++);
  await page.getByRole('button',{name:'Download report Markdown'}).click();await expect(page.locator('[aria-label="Report exports"]').getByRole('alert')).toContainText('Export authorization expired');expect(count).toBe(0);
  fixture.deny(false);const waiting=page.waitForEvent('download');await page.getByRole('button',{name:'Download report Markdown'}).click();await waiting;
  expect(fixture.authorizations).toEqual(['Bearer session-1','Bearer session-1']);
});

test('body completion from an obsolete component generation cannot download',async({page})=>{
  const fixture=await mocked(page);let count=0;page.on('download',()=>count++);
  await page.evaluate(()=>{
    const state=window as unknown as {exportBodyHeld:boolean;releaseExportBody:()=>void};
    const original=window.fetch;let first=true;
    window.fetch=async(...args)=>{
      const response=await original(...args);
      if(first && String(args[0]).includes('/export?')){
        first=false;const blob=response.blob.bind(response);
        response.blob=async()=>{const body=await blob();state.exportBodyHeld=true;await new Promise<void>(resolve=>{state.releaseExportBody=resolve;});return body;};
      }
      return response;
    };
  });
  await page.getByRole('button',{name:'Download report Markdown'}).click();
  await expect.poll(()=>page.evaluate(()=>(window as unknown as {exportBodyHeld:boolean}).exportBodyHeld)).toBe(true);
  await page.getByRole('button',{name:'Sign out',exact:true}).click();await fixture.login();await fixture.investigate();
  await page.evaluate(()=>(window as unknown as {releaseExportBody:()=>void}).releaseExportBody());
  await page.waitForTimeout(200);expect(count).toBe(0);
  const waiting=page.waitForEvent('download');await page.getByRole('button',{name:'Download report Markdown'}).click();await waiting;
  expect(fixture.authorizations).toEqual(['Bearer session-2']);
});

test('loading and renderer error are accessible; retry works',async({page})=>{
  await mocked(page);const pending=await holdExport(page,true);
  await page.getByRole('button',{name:'Download report Markdown'}).click();await pending.pending;
  await expect(page.getByText('Preparing Markdown export…')).toBeVisible();await expect(page.getByRole('button',{name:'Download report PDF'})).toBeDisabled();
  pending.release();await expect(page.locator('[aria-label="Report exports"]').getByRole('alert')).toContainText('session_expired_or_invalid');
  const waiting=page.waitForEvent('download');await page.getByRole('button',{name:'Download report PDF'}).click();await waiting;
});

test('real local report exports download canonical Markdown and readable PDF bytes',async({page})=>{
  test.skip(!process.env.BOOTSTRAP_SECRET,'Local real service required');
  await page.goto('/');await page.getByLabel('Bootstrap secret',{exact:true}).fill(process.env.BOOTSTRAP_SECRET!);
  await page.getByRole('button',{name:'Sign in',exact:true}).click();await expect(page.getByLabel('Incident',{exact:true})).not.toHaveValue('');
  await page.getByRole('button',{name:'Investigate',exact:true}).click();await expect(page.getByRole('button',{name:'Download report PDF'})).toBeVisible({timeout:60000});
  for(const format of ['Markdown','PDF']){
    const waiting=page.waitForEvent('download');await page.getByRole('button',{name:'Download report '+format}).click();const download=await waiting;
    const bytes=await readFile((await download.path())!);expect(bytes.length).toBeGreaterThan(500);
    if(format==='PDF')expect(bytes.subarray(0,5).toString()).toBe('%PDF-');
    else{expect(bytes.toString()).toContain('unverified_hypothesis');expect(bytes.toString()).toContain('Causation has not been verified.');}
    await expect(page.getByText(format+' download started.',{exact:true})).toBeVisible();
  }
  await page.screenshot({path:'/proof/report-export-controls.png',fullPage:true});
});
