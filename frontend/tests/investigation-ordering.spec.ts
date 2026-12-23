import {expect, Page, test} from '@playwright/test';

// Use explicit delivery barriers. No worker duration or proxy buffering assumptions.
function gate(){
  let release!:()=>void;
  const waiting=new Promise<void>(resolve=>{release=resolve;});
  return {waiting,release};
}

async function setup(page:Page){
  let serial=0;
  await page.route('**/api/v1/**',async route=>{
    const path=new URL(route.request().url()).pathname;
    if(path.endsWith('/session'))return route.fulfill({json:{access_token:'synthetic-'+(++serial)}});
    if(path.endsWith('/datasets'))return route.fulfill({json:{items:[{id:'dataset-1',created_at:'2026-12-14'}]}});
    if(path.endsWith('/incidents'))return route.fulfill({json:{items:[{id:'incident-1',service:'checkout'}]}});
    if(path.endsWith('/investigations'))return route.fulfill({status:202,json:{investigation_id:'run-'+(++serial)}});
    if(path.endsWith('/events'))return route.fulfill({contentType:'text/event-stream',body:'event: progress\ndata: {"state":"NEW"}\n\n'});
    if(path.endsWith('/feedback'))return route.fulfill({status:201,json:{feedback_id:'saved'}});
    const id=path.split('/').at(-1);
    return route.fulfill({json:{id,state:'DONE',traces:[],report:{summary:'Immutable '+id,status:'DONE'}}});
  });
  await page.goto('/');
  await login(page);
}

async function login(page:Page){
  await page.getByLabel('Bootstrap secret',{exact:true}).fill('synthetic');
  await page.getByRole('button',{name:'Sign in',exact:true}).click();
  await expect(page.getByRole('button',{name:'Investigate',exact:true})).toBeEnabled();
}

async function run(page:Page){
  await page.getByRole('button',{name:'Investigate',exact:true}).click();
  await expect(page.getByRole('button',{name:'Download report PDF'})).toBeEnabled();
}

test('a completed refresh keeps report nodes and enabled controls through stale stream delivery',async({page})=>{
  await setup(page);
  const stale=gate(),deliver=gate(),next=gate(),finish=gate();
  let sequence=0;
  await page.route('**/api/v1/investigations/run-*',async route=>{
    const order=++sequence;
    if(order===1){
      stale.release();await deliver.waiting;
      return route.fulfill({json:{id:'run-2',state:'NEW',report:null,traces:[]}});
    }
    if(order===3){next.release();await finish.waiting;}
    await route.fallback();
  });
  await page.getByRole('button',{name:'Investigate',exact:true}).click();
  await stale.waiting;
  await page.getByText('Refresh result').click();
  const report=page.locator('[aria-labelledby=report]');
  const buttons=report.getByRole('button',{name:/Download report/});
  await expect(buttons).toHaveCount(2);
  for(const button of await buttons.all())await expect(button).toBeEnabled();
  await report.evaluate(node=>{
    const controls=Array.from(node.querySelectorAll('[aria-label="Report exports"] button'));
    const observer=new MutationObserver(records=>{
      if(!node.isConnected || controls.some(c=>!c.isConnected || c.hasAttribute('disabled')) ||
        records.some(r=>r.type==='attributes' && controls.includes(r.target as Element))){
        document.body.dataset.interrupted='yes';
      }
    });
    observer.observe(document.body,{subtree:true,childList:true,attributes:true,attributeFilter:['disabled']});
  });
  deliver.release();
  await next.waiting; // The stream has consumed the obsolete result and requested the next one.
  await expect(page.locator('#progress + p')).toHaveText('DONE');
  await expect(report).toContainText('Immutable run-2');
  for(const button of await buttons.all())await expect(button).toBeEnabled();
  expect(await page.locator('body').getAttribute('data-interrupted')).toBeNull();
  finish.release();
});

test('a later nonterminal read cannot roll back an immutable result',async({page})=>{
  await setup(page);await run(page);
  await page.route('**/api/v1/investigations/run-*',route=>route.fulfill({
    json:{id:'run-2',state:'VERIFY',report:null,traces:[]}
  }));
  const response=page.waitForResponse(r=>r.url().endsWith('/run-2'));
  await page.getByText('Refresh result').click();
  await (await response).finished();
  await page.getByLabel('Feedback notes').fill('still here');
  await expect(page.locator('#progress + p')).toHaveText('DONE');
  await expect(page.getByRole('button',{name:'Download report PDF'})).toBeEnabled();
});

for(const kind of ['rating','notes','failure','replacement','logout'] as const){
  test('feedback acknowledgment respects '+kind,async({page})=>{
    await setup(page);await run(page);
    const notes=page.getByLabel('Feedback notes'),rating=page.getByLabel('Assessment');
    const save=page.getByText('Save feedback',{exact:true}),saved=page.getByText('Feedback saved',{exact:true});
    const pending=gate(),release=gate();
    const requests:unknown[]=[];
    await page.route('**/api/v1/feedback',async route=>{
      requests.push(route.request().postDataJSON());
      if(requests.length===1){
        pending.release();await release.waiting;
        if(kind==='failure' || kind==='logout')return route.fulfill({status:409,json:{error:'rejected_revision'}});
      }
      await route.fallback();
    });
    await notes.fill('original');await rating.selectOption('incorrect');await save.click();await pending.waiting;
    await expect(save).toBeDisabled();
    expect(requests).toEqual([{investigation_id:'run-2',rating:'incorrect',notes:'original'}]);
    if(kind==='replacement' || kind==='logout'){
      await notes.fill('unsent');
      if(kind==='logout'){await page.getByText('Sign out').click();await login(page);}
      await run(page);
      await expect(notes).toHaveValue('');await expect(rating).toHaveValue('correct');
    }
    if(kind==='rating')await rating.selectOption('partially_correct');
    else await notes.fill('current');
    const acknowledged=page.waitForResponse(r=>r.url().endsWith('/feedback'));
    release.release();await (await acknowledged).finished();
    await expect(save).toBeEnabled();
    await expect(notes).toHaveValue(kind==='rating'?'original':'current');
    if(kind==='rating')await expect(rating).toHaveValue('partially_correct');
    await expect(saved).toHaveCount(0);
    if(kind==='failure')await expect(page.getByRole('main').getByRole('alert')).toHaveText('Error: rejected_revision');
    else await expect(page.getByRole('main').getByRole('alert')).toHaveCount(0);
    await save.click();await expect(saved).toBeVisible();await expect(notes).toHaveValue('');
    expect(requests).toHaveLength(2);
    await rating.selectOption('unsupported');await expect(saved).toHaveCount(0);
    await expect(page.getByRole('main').getByRole('alert')).toHaveCount(0);
  });
}

test('a current manual refresh still reports lost authorization after completion',async({page})=>{
  await setup(page);await run(page);
  await page.route('**/api/v1/investigations/run-*',route=>route.fulfill({
    status:401,json:{error:'session_expired_or_invalid'}
  }));
  await page.getByText('Refresh result').click();
  await expect(page.getByRole('main').getByRole('alert')).toHaveText('Error: session_expired_or_invalid');
  await expect(page.locator('#progress + p')).toHaveText('DONE');
});
