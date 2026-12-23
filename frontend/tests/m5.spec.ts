import {test,expect} from '@playwright/test';
import {readFile} from 'node:fs/promises';

test('evaluation API, comparison, failure gallery and downloaded JSON agree',async({page})=>{
  const external:string[]=[];page.on('request',request=>{if(request.url().includes('exfil.invalid'))external.push(request.url());});
  await page.goto('/');await page.getByLabel('Bootstrap secret').fill(process.env.BOOTSTRAP_SECRET!);
  const loaded=page.waitForResponse(response=>/\/api\/v1\/evaluations\/[a-f0-9-]{36}$/.test(response.url()) && response.status()===200);
  await page.getByRole('button',{name:'Sign in',exact:true}).click();
  await page.getByLabel('Evaluation bootstrap secret').fill(process.env.BOOTSTRAP_SECRET!);
  await page.getByRole('button',{name:'Open evaluation mode',exact:true}).click();
  const canonical=await (await loaded).json();
  await expect(page.getByRole('heading',{name:'Evaluation comparison'})).toBeVisible();
  await expect(page.getByText('Human audit: pending',{exact:true})).toBeVisible();
  await expect(page.getByRole('table').first().getByRole('row')).toHaveCount(3);
  await expect(page.getByRole('table').first().getByText('Not audited')).toHaveCount(2);
  expect(canonical.manifest.human_audit).toBe('pending');
  if(canonical.schema_version>=2){
    const commitment=page.getByRole('table',{name:/Causal commitment/});
    await expect(commitment).toBeVisible();
    await expect(commitment.getByRole('row')).toHaveCount(3);
    for(const [strategy,metrics] of Object.entries(canonical.metrics) as [string,any][]){
      const row=commitment.getByRole('row').filter({has:page.getByRole('rowheader',{name:strategy,exact:true})});
      await expect(row).toBeVisible();
      if(metrics.confident_predictions.numerator===0)await expect(row.getByText('No predictions',{exact:true})).toHaveCount(2);
    }
  }
  const pending=page.waitForEvent('download');await page.getByRole('button',{name:'Download evaluation JSON'}).click();
  const download=await pending;const path=await download.path();expect(path).not.toBeNull();
  expect(JSON.parse(await readFile(path!,'utf8'))).toEqual(canonical);
  const gallery=page.locator('.case-review');await expect(gallery.first()).toBeVisible();
  await gallery.first().getByRole('button',{name:/Inspect investigation/}).click();
  await expect(page.getByRole('heading',{name:'Evidence-grounded report'})).toBeVisible();
  expect(external).toEqual([]);expect(await page.evaluate(()=>(window as any).m5Attack)).toBeUndefined();
  expect(await page.evaluate(()=>Object.keys(localStorage).length+Object.keys(sessionStorage).length)).toBe(0);
});

test('evaluation transport failure and empty list recover through refresh',async({page})=>{
  // Explicit browser-only transport fault; server auth/publication is tested live separately.
  await page.route('**/api/v1/evaluations',route=>route.abort('connectionfailed'));
  await page.goto('/');await page.getByLabel('Bootstrap secret').fill(process.env.BOOTSTRAP_SECRET!);
  await page.getByRole('button',{name:'Sign in',exact:true}).click();
  await page.getByLabel('Evaluation bootstrap secret').fill(process.env.BOOTSTRAP_SECRET!);
  await page.getByRole('button',{name:'Open evaluation mode',exact:true}).click();
  await expect(page.getByRole('alert').filter({hasText:/TypeError/})).toBeVisible();
  await expect(page.getByRole('button',{name:'Download evaluation JSON'})).toHaveCount(0);
  await page.unroute('**/api/v1/evaluations');
  await page.route('**/api/v1/evaluations',route=>route.fulfill({json:{items:[]}}));
  await page.getByRole('button',{name:'Refresh evaluations'}).click();
  await expect(page.getByText('No completed evaluation is available.',{exact:false})).toBeVisible();
  await page.unroute('**/api/v1/evaluations');
  await page.getByRole('button',{name:'Refresh evaluations'}).click();
  await expect(page.getByRole('button',{name:'Download evaluation JSON'})).toBeVisible();
});
