import {test,expect} from '@playwright/test';

test('shortened quotations identify the limit before opening the full source', async ({page}) => {
  // Exercise the rendering boundary independently of which incident the suite seeded.
  const prefix='Capture confirmed\nfor customer';
  const message=prefix+' — later rolled back';
  await page.route(/\/api\/v1\/investigations\/[^/]+$/,async route=>{
    const response=await route.fetch();
    const data=await response.json();
    if(data.report){
      data.state=data.report.status='DONE';
      data.report.observations=[{text:prefix,quote:prefix,evidence_id:'sample',severity:'INFO',truncated:true}];
    }
    await route.fulfill({response,json:data});
  });
  await page.route('**/evidence/sample',route=>route.fulfill({json:{
    evidence_id:'sample',source_type:'log',source:{message},excerpt:prefix
  }}));
  await page.goto('/');
  await page.getByLabel('Bootstrap secret').fill(process.env.BOOTSTRAP_SECRET!);
  await page.getByRole('button',{name:'Sign in',exact:true}).click();
  await expect(page.getByLabel('Incident')).not.toHaveValue('');
  await page.getByRole('button',{name:'Investigate',exact:true}).click();
  await expect(page.getByText(/Truncated — inspect/)).toBeVisible({timeout:60000});
  await expect(page.getByText(/Workflow complete\./)).toBeVisible();
  await expect(page.locator('blockquote p')).toHaveCSS('white-space','pre-wrap');
  await page.getByRole('button',{name:'Inspect observation 1'}).click();
  await expect(page.getByRole('dialog').locator('pre').first()).toHaveText(message);
  await page.keyboard.press('Escape');
  await page.getByRole('button',{name:'Sign out'}).click();
});
