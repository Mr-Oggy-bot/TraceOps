import {test,expect} from '@playwright/test';
import {randomUUID} from 'node:crypto';

test('render incident totals and follow the secondary ERROR to its real source',async ({page,request})=>{
  const secret=process.env.BOOTSTRAP_SECRET!;
  const session=await request.post('/api/v1/session',{headers:{'X-Bootstrap-Secret':secret}});
  const headers={Authorization:'Bearer '+(await session.json()).access_token};
  const incident={id:randomUUID(),scenario_id:randomUUID(),service:'checkout',
    impacted_services:['checkout','payments'],started_at:'2026-03-01T12:00:00Z',
    ended_at:'2026-03-01T12:30:00Z',status:'open',schema_version:1};
  const rows=Array.from({length:406},(_,i)=>({
    id:randomUUID(),incident_id:incident.id,trace_id:randomUUID(),release:'r1',schema_version:1,
    service:i<6?'checkout':'payments',ts:incident.started_at,severity:i<6?'INFO':'ERROR',
    message:i<6?'Checkout received':'Gateway unavailable'
  }));
  const ack=await request.post('/api/v1/ingest/logs',{headers:{...headers,'Idempotency-Key':randomUUID()},
    data:{incidents:[incident],deployments:[],jsonl:rows.map(r=>JSON.stringify(r)).join('\n')+'\n'}});
  expect(ack.status()).toBe(202);
  const job='/api/v1/jobs/'+(await ack.json()).job_id;
  await expect.poll(async ()=>(await (await request.get(job,{headers})).json()).state,
    {timeout:30000}).toBe('SUCCEEDED');
  await request.delete('/api/v1/session',{headers});
  await page.goto('/');
  await page.getByLabel('Bootstrap secret').fill(secret);
  await page.getByRole('button',{name:'Sign in',exact:true}).click();
  await expect(page.locator('#incident')).toHaveValue(incident.id);
  await page.getByRole('button',{name:'Investigate',exact:true}).click();
  await expect(page.getByText('406 incident logs (ERROR 400, INFO 6). 2 quotations.')).toBeVisible({timeout:45000});
  for(const text of ['checkout · 6 (INFO 6)','payments · 400 (ERROR 400)','payments · ERROR']){
    await expect(page.getByText(text,{exact:true})).toBeVisible();
  }
  await expect(page.getByText(/ERROR 2\/400, INFO 2\/6/)).toBeVisible();
  await expect(page.getByText(/Multiple severity levels/)).toBeVisible();
  await page.locator('blockquote').filter({hasText:'payments'}).getByRole('button').click();
  const dialog=page.getByRole('dialog');
  await expect(dialog.locator('pre').first()).toHaveText('Gateway unavailable');
  await dialog.getByText('Source metadata').click();
  await expect(dialog.locator('pre').last()).toContainText(incident.id);
  await page.keyboard.press('Escape');
  await page.getByRole('button',{name:'Sign out'}).click();
});
