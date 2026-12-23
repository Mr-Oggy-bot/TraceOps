import {test,expect} from '@playwright/test';

test('keyboard session -> incident -> progress -> citations -> feedback',async({page})=>{
  await page.goto('/');
  await page.getByLabel('Bootstrap secret').fill(process.env.BOOTSTRAP_SECRET!);
  await page.getByLabel('Bootstrap secret').press('Enter');
  await expect(page.getByRole('heading',{name:'Incident library'})).toBeVisible();
  await expect(page.getByLabel('Incident')).not.toHaveValue('');
  await page.getByLabel('Investigation question').fill('Compare the checkout errors and deployment evidence. What is uncertain?');
  await page.getByRole('button',{name:'Investigate',exact:true}).focus();
  await page.keyboard.press('Enter');
  await expect(page.getByRole('heading',{name:'Evidence-grounded report'})).toBeVisible({timeout:60000});
  await expect(page.getByText('deterministic', {exact:false}).first()).toBeVisible();
  await page.getByRole('button',{name:'Inspect observation 1'}).click();
  const dialog=page.getByRole('dialog'); await expect(dialog).toBeVisible();
  await expect(dialog.locator('pre').first()).not.toBeEmpty();
  await page.keyboard.press('Escape');await expect(dialog).not.toBeVisible();
  await page.getByLabel('Assessment').selectOption('partially_correct');
  await page.getByLabel('Feedback notes').fill('Evidence is inspectable; root cause remains unverified.');
  await page.getByRole('button',{name:'Save feedback'}).click();
  await expect(page.getByText('Feedback saved')).toBeVisible();
  expect(await page.evaluate(()=>Object.keys(localStorage).length+Object.keys(sessionStorage).length)).toBe(0);
  await page.getByRole('button',{name:'Sign out'}).click();
  await expect(page.getByRole('button',{name:'Sign in',exact:true})).toBeVisible();
});

test('untrusted question is text; strict CSP and no remote image execution',async({page})=>{
  const requests:string[]=[];page.on('request',request=>requests.push(request.url()));
  const response=await page.goto('/');
  const csp=response!.headers()['content-security-policy'];
  expect(csp).toContain("object-src 'none'");expect(csp).toContain("script-src 'self' 'nonce-");
  expect(csp).not.toContain('unsafe-inline');
  await page.getByLabel('Bootstrap secret').fill(process.env.BOOTSTRAP_SECRET!);await page.getByRole('button',{name:'Sign in',exact:true}).click();
  await expect(page.getByLabel('Incident')).not.toHaveValue('');
  await page.getByLabel('Investigation question').fill('<img src="https://exfil.invalid/steal" onerror="window.attackExecuted=true"><script>window.attackExecuted=true</script>');
  await page.getByRole('button',{name:'Investigate',exact:true}).click();
  await expect(page.getByRole('heading',{name:'Evidence-grounded report'})).toBeVisible({timeout:60000});
  expect(await page.evaluate(()=>('attackExecuted' in window))).toBe(false);
  expect(requests.some(url=>url.includes('exfil.invalid'))).toBe(false);
  expect(await page.locator('img').count()).toBe(0);
  await page.getByRole('button',{name:'Sign out'}).click();
});

test('normal text and primary button pass contrast smoke',async({page})=>{
  await page.goto('/');
  const ratios=await page.evaluate(()=>{
    function luminance(color:string){
      const channels=(color.match(/[\d.]+/g) || []).slice(0,3).map(Number).map(value=>value/255).map(value=>value<=.04045?value/12.92:((value+.055)/1.055)**2.4);
      return .2126*channels[0]+.7152*channels[1]+.0722*channels[2];
    }
    function contrast(element:Element){const style=getComputedStyle(element);const a=luminance(style.color),b=luminance(style.backgroundColor);return (Math.max(a,b)+.05)/(Math.min(a,b)+.05);}
    return {body:contrast(document.body),button:contrast(document.querySelector('button')!)};
  });
  expect(ratios.body).toBeGreaterThanOrEqual(4.5);expect(ratios.button).toBeGreaterThanOrEqual(4.5);
  console.log(JSON.stringify({event:'contrast_smoke',ratios}));
});
