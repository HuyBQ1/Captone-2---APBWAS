import {test,expect,Page} from '@playwright/test';

async function login(page:Page,role='Manager'){
 await page.goto('/login');await page.getByRole('button',{name:role,exact:true}).click();
 await page.getByRole('button',{name:'Đăng nhập',exact:true}).click();await expect(page.locator('main h1')).toContainText('AI Workspace');
}

test('saved Agent totals expose the source, period, formulas and original rows',async({page})=>{
 await login(page);await page.goto('/workspace');
 await page.getByRole('textbox',{name:'Yêu cầu nghiệp vụ'}).fill('Phân tích doanh thu tháng 10/2026');
 await page.getByRole('button',{name:'Gửi yêu cầu'}).click();
 const evidence=page.getByRole('button',{name:'Nguồn & cách tính',exact:true});
 await expect(page.getByRole('link',{name:'Mở báo cáo',exact:true})).toBeVisible({timeout:30000});
 await evidence.click();const dialog=page.getByRole('dialog');
 await expect(dialog.getByRole('heading',{name:'Nguồn dữ liệu & cách tính',exact:true})).toBeVisible();
 await expect(dialog).toContainText('2026-10');
 await expect(dialog).toContainText('Doanh thu kỳ này');
 await expect(dialog.locator('table').first()).toBeVisible();
 await expect(dialog).not.toContainText('_provenance');
 await page.setViewportSize({width:390,height:844});
 await expect.poll(()=>page.evaluate(()=>document.documentElement.scrollWidth<=window.innerWidth)).toBe(true);
 await page.screenshot({path:'outputs/business-insights/evidence-mobile.png'});
});

test('stock alert has evidence, Employee cannot acknowledge and Manager can',async({page,browser})=>{
 await login(page,'Employee');await page.goto('/notifications');
 await expect(page.getByRole('heading',{name:'Cảnh báo kinh doanh'})).toBeVisible();
 await expect(page.getByRole('button',{name:'Xem bằng chứng'}).first()).toBeVisible({timeout:45000});
 await page.getByRole('button',{name:'Xem bằng chứng'}).first().click();
 const dialog=page.getByRole('dialog');await expect(dialog).toContainText('Tồn kho');await expect(dialog).toContainText('ngưỡng cảnh báo');
 await expect(dialog.getByRole('button',{name:'Nhận xử lý',exact:true})).toHaveCount(0);
 await dialog.getByRole('button',{name:'Đóng hộp thoại'}).click();
 const manager=await browser.newContext({baseURL:process.env.E2E_URL});
 try{
  await manager.request.post('/api/auth/login',{data:{email:'manager@apbwas.demo',password:'Demo@123456'}});
  const alerts=await (await manager.request.get('/api/business-alerts')).json();
  const stock=alerts.items.find((a:any)=>a.kind==='stock');expect(stock).toBeTruthy();
  expect((await manager.request.post('/api/business-alerts/'+stock.id+'/acknowledge')).ok()).toBeTruthy();
  const fresh=await (await manager.request.get('/api/business-alerts')).json();
  expect(fresh.items.find((a:any)=>a.id===stock.id).acknowledged_at).toBeTruthy();
 }finally{await manager.close()}
});
