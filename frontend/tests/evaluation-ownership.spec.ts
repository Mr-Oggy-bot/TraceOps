import {test,expect,Page} from '@playwright/test';
import {readFile} from 'node:fs/promises';

async function authorize(page:Page){
 await page.getByLabel('Evaluation bootstrap secret').fill(process.env.BOOTSTRAP_SECRET!);
 const issued=page.waitForResponse(r=>r.url().endsWith('/api/v1/session')&&r.request().headers()['x-session-purpose']==='evaluation');
 const loaded=page.waitForResponse(r=>/\/api\/v1\/evaluations\/[a-f0-9-]{36}$/.test(r.url())&&r.status()===200);
 await page.getByRole('button',{name:'Open evaluation mode',exact:true}).click();
 const token=(await(await issued).json()).access_token;const canonical=await(await loaded).json();
 await expect(page.getByRole('button',{name:'Download evaluation JSON'})).toBeVisible();return {token,canonical};
}
async function signIn(page:Page){await page.goto('/');await page.getByLabel('Bootstrap secret').fill(process.env.BOOTSTRAP_SECRET!);await page.getByRole('button',{name:'Sign in',exact:true}).click();}
async function canonicalDownload(page:Page,canonical:unknown){
 const next=page.waitForEvent('download');await page.getByRole('button',{name:'Download evaluation JSON'}).click();
 const download=await next;expect(JSON.parse(await readFile((await download.path())!,'utf8'))).toEqual(canonical);
}

for(const operation of ['refresh','selection'] as const){
 test(`obsolete ${operation} authorization error cannot revoke a replacement capability`,async({page})=>{
  await signIn(page);const old=await authorize(page);let held!:()=>void,release!:()=>void,done!:()=>void;
  const waiting=new Promise<void>(r=>held=r),unlock=new Promise<void>(r=>release=r),finished=new Promise<void>(r=>done=r);let first=true;
  const pattern=operation==='refresh'?'**/api/v1/evaluations':'**/api/v1/evaluations/*';
  await page.route(pattern,async route=>{
   if(!first||route.request().headers().authorization!=='Bearer '+old.token){await route.continue();return;}
   first=false;const response=await route.fetch();expect(response.status()).toBe(401);const body=await response.body();held();await unlock;
   try{await route.fulfill({response,body});}finally{done();}
  });
  expect((await page.request.delete('/api/v1/session',{headers:{Authorization:'Bearer '+old.token}})).status()).toBe(204);
  if(operation==='refresh')await page.getByRole('button',{name:'Refresh evaluations'}).click();
  else{
   const options=await page.getByLabel('Completed evaluation').locator('option').evaluateAll(nodes=>nodes.map(n=>(n as HTMLOptionElement).value));
   expect(options.length).toBeGreaterThan(1);await page.getByLabel('Completed evaluation').selectOption(options.find(id=>id!==old.canonical.id)!);
  }
  await waiting;await expect(page.getByRole('button',{name:'Open evaluation mode',exact:true})).toBeVisible({timeout:10000});
  const current=await authorize(page);let deletedCurrent=0;
  page.on('request',r=>{if(r.url().endsWith('/api/v1/session')&&r.method()==='DELETE'&&r.headers().authorization==='Bearer '+current.token)deletedCurrent++;});
  release();await finished;await page.waitForTimeout(1000);
  expect((await page.request.get('/api/v1/evaluations/'+current.canonical.id,{headers:{Authorization:'Bearer '+current.token}})).status()).toBe(200);
  expect(deletedCurrent).toBe(0);await canonicalDownload(page,current.canonical);
 });
}

test('late refresh cannot overwrite a later manual selection',async({page})=>{
 await signIn(page);const initial=await authorize(page);let held!:()=>void,release!:()=>void,done!:()=>void;let first=true;
 const waiting=new Promise<void>(r=>held=r),unlock=new Promise<void>(r=>release=r),finished=new Promise<void>(r=>done=r);
 await page.route('**/api/v1/evaluations',async route=>{
  if(!first){await route.continue();return;}first=false;const response=await route.fetch();expect(response.status()).toBe(200);const body=await response.body();held();await unlock;
  try{await route.fulfill({response,body});}finally{done();}
 });
 await page.getByRole('button',{name:'Refresh evaluations'}).click();await waiting;
 const selector=page.getByLabel('Completed evaluation');const ids=await selector.locator('option').evaluateAll(nodes=>nodes.map(n=>(n as HTMLOptionElement).value));
 const selected=ids.find(id=>id!==initial.canonical.id)!;expect(selected).toBeTruthy();
 const loaded=page.waitForResponse(r=>r.url().endsWith('/api/v1/evaluations/'+selected)&&r.status()===200);
 await selector.selectOption(selected);const canonical=await(await loaded).json();
 await expect(page.getByRole('button',{name:'Download evaluation JSON'})).toBeVisible();release();await finished;await page.waitForTimeout(500);
 await expect(selector).toHaveValue(selected);await canonicalDownload(page,canonical);
});

test('authorization completed after logout retires only its issued capability',async({page})=>{
 await signIn(page);let token='';let held!:()=>void,release!:()=>void,done!:()=>void;
 const waiting=new Promise<void>(r=>held=r),unlock=new Promise<void>(r=>release=r),finished=new Promise<void>(r=>done=r);
 await page.route('**/api/v1/session',async route=>{
  if(route.request().method()!=='POST'||route.request().headers()['x-session-purpose']!=='evaluation'){await route.continue();return;}
  const response=await route.fetch();expect(response.status()).toBe(200);const body=await response.body();token=JSON.parse(body.toString()).access_token;held();await unlock;
  try{await route.fulfill({response,body});}finally{done();}
 });
 await page.getByLabel('Evaluation bootstrap secret').fill(process.env.BOOTSTRAP_SECRET!);await page.getByRole('button',{name:'Open evaluation mode',exact:true}).click();await waiting;
 await page.getByRole('button',{name:'Sign out',exact:true}).click();release();await finished;
 await expect(page.getByRole('button',{name:'Sign in',exact:true})).toBeVisible();
 await expect.poll(async()=>(await page.request.get('/api/v1/evaluations',{headers:{Authorization:'Bearer '+token}})).status()).toBe(401);
 await expect(page.getByRole('button',{name:'Download evaluation JSON'})).toHaveCount(0);
});
