import {test,expect,Page} from '@playwright/test';

async function login(page:Page,role:string){
 await page.goto('/login');
 await page.getByRole('button',{name:role,exact:true}).click();
 await page.getByRole('button',{name:'Đăng nhập',exact:true}).click();
 await expect(page.locator('main h1')).toContainText('AI Workspace');
}

test('Employee cannot open administration, finance or send email',async({page})=>{
 await login(page,'Employee');
 await expect(page.locator('aside').getByRole('link',{name:'Quản trị',exact:true})).toHaveCount(0);
 for(const path of ['/admin','/reports','/mail/employees']){
  await page.goto(path);
  await expect(page.locator('main')).toContainText('403');
 }
 for(const path of ['/api/admin/users','/api/admin/settings','/api/data/sales']){
  expect((await page.request.get(path)).status()).toBe(403);
 }
});

test('Manager can read business data but cannot administer accounts',async({page})=>{
 await login(page,'Manager');
 expect((await page.request.get('/api/data/sales')).ok()).toBeTruthy();
 expect((await page.request.get('/api/admin/users')).status()).toBe(403);
 await page.goto('/admin');await expect(page.locator('main')).toContainText('403');
 await page.goto('/data');await expect(page.getByRole('button',{name:'Thêm sản phẩm',exact:true})).toHaveCount(0);
});

test('Admin role editor locks privileges outside role ceilings',async({page})=>{
 await login(page,'Admin');await page.goto('/admin');
 await page.getByRole('button',{name:'Vai trò & quyền',exact:true}).click();
 for(const label of ['Employee users.manage','Employee mail.send','Employee sales.read','Manager settings.manage','Manager users.manage','Admin users.manage','Admin settings.manage']){
  await expect(page.getByRole('checkbox',{name:label,exact:true})).toBeDisabled();
 }
 await expect(page.getByRole('checkbox',{name:'Employee inventory.read',exact:true})).toBeEnabled();
});

test('requester sees independent approval notice and disabled decisions',async({page,browser})=>{
 await login(page,'Manager');
 const products=await (await page.request.get('/api/data/products')).json();
 const response=await page.request.post('/api/workflows',{data:{request:`Đề xuất điều chỉnh tồn kho product_id=${products.items[0].id} quantity=10`,idempotency_key:crypto.randomUUID()}});
 expect(response.status()).toBe(202);const wf=await response.json();
 await expect.poll(async()=> (await (await page.request.get('/api/workflows/'+wf.id)).json()).status,{timeout:30000}).toBe('waiting_approval');
 const run=await (await page.request.get('/api/workflows/'+wf.id)).json();
 await page.goto('/approvals/'+run.result.approval_id);
 await expect(page.getByRole('button',{name:'Phê duyệt',exact:true})).toBeDisabled();
 await expect(page.locator('main')).toContainText('Bạn là người tạo đề xuất');
 expect((await page.request.post('/api/approvals/'+run.result.approval_id+'/decision',{data:{decision:'approved',revision:1}})).status()).toBe(403);
 const context=await browser.newContext({baseURL:process.env.E2E_URL});
 try{
  expect((await context.request.post('/api/auth/login',{data:{email:'admin@apbwas.demo',password:'Demo@123456'}})).ok()).toBeTruthy();
  expect((await context.request.post('/api/approvals/'+run.result.approval_id+'/decision',{data:{decision:'rejected',revision:1,reason:'RBAC browser verification completed'}})).ok()).toBeTruthy();
 }finally{await context.close()}
});
