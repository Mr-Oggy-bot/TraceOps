import {test,expect,Page} from '@playwright/test';
import {readFile} from 'node:fs/promises';

async function openEvaluation(page:Page){
  await page.getByLabel('Evaluation bootstrap secret').fill(process.env.BOOTSTRAP_SECRET!);
  const session=page.waitForResponse(response=>response.url().endsWith('/api/v1/session') && response.request().headers()['x-session-purpose']==='evaluation');
  const loaded=page.waitForResponse(response=>/\/api\/v1\/evaluations\/[a-f0-9-]{36}$/.test(response.url()) && response.status()===200);
  await page.getByRole('button',{name:'Open evaluation mode',exact:true}).click();
  const token=(await (await session).json()).access_token;const canonical=await (await loaded).json();
  await expect(page.getByRole('button',{name:'Download evaluation JSON'})).toBeVisible();
  return {token,canonical};
}

async function signIn(page:Page){
  await page.goto('/');await page.getByLabel('Bootstrap secret').fill(process.env.BOOTSTRAP_SECRET!);
  await page.getByRole('button',{name:'Sign in',exact:true}).click();
  return openEvaluation(page);
}

async function holdNextBody(page:Page){
  let release!:()=>void;let held!:()=>void;let fulfilled!:()=>void;let first=true;
  const waiting=new Promise<void>(resolve=>{held=resolve;});
  const unlock=new Promise<void>(resolve=>{release=resolve;});
  const finished=new Promise<void>(resolve=>{fulfilled=resolve;});
  await page.route('**/api/v1/evaluations/*',async route=>{
    if(!first){await route.continue();return;}first=false;
    const response=await route.fetch();const body=await response.body();expect(response.status()).toBe(200);
    held();await unlock;try{await route.fulfill({response,body});}finally{fulfilled();}
  });
  return {waiting,release:async()=>{release();await finished;}};
}

test('late evaluation download is discarded on logout',async({page})=>{
  await signIn(page);const pending=await holdNextBody(page);let downloads=0;
  page.on('download',()=>{downloads++;});
  await page.getByRole('button',{name:'Download evaluation JSON'}).click();await pending.waiting;
  await page.getByRole('button',{name:'Sign out',exact:true}).click();
  await expect(page.getByRole('button',{name:'Sign in',exact:true})).toBeVisible();
  await pending.release();await page.waitForTimeout(1500);
  expect(downloads).toBe(0);
});

test('revocation discards a late body and a new capability can download canonical JSON',async({page})=>{
  const old=await signIn(page);const pending=await holdNextBody(page);let downloads=0;
  page.on('download',()=>{downloads++;});
  await page.getByRole('button',{name:'Download evaluation JSON'}).click();await pending.waiting;
  const revoked=await page.request.delete('/api/v1/session',{headers:{Authorization:'Bearer '+old.token}});
  expect(revoked.status()).toBe(204);
  await expect(page.getByRole('button',{name:'Open evaluation mode',exact:true})).toBeVisible();
  const current=await openEvaluation(page);
  await pending.release();await page.waitForTimeout(1500);expect(downloads).toBe(0);
  const next=page.waitForEvent('download');await page.getByRole('button',{name:'Download evaluation JSON'}).click();
  const download=await next;const path=await download.path();expect(path).not.toBeNull();
  expect(JSON.parse(await readFile(path!,'utf8'))).toEqual(current.canonical);expect(downloads).toBe(1);
});
