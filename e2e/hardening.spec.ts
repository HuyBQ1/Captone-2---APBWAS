import {test,expect} from '@playwright/test';

test('monthly report selects recipients and opens a draft without sending',async({page})=>{
 let draft:any,sendCalls=0;
 await page.route('**/api/**',route=>{
  const path=new URL(route.request().url()).pathname;
  if(path==='/api/auth/me')return route.fulfill({json:{id:'manager',name:'Manager',email:'manager@example.test',role:'Manager',permissions:['agents.run','sales.read','mail.send','mail.connect'],preferences:{}}});
  if(path==='/api/reports/nova-sales/2026-10')return route.fulfill({json:{month:'2026-10',synced_at:'2026-11-15T18:56:52Z',revenue:200,orders_created:2,sales_amount:300,refund_amount:100,cost_of_goods:120,expenses:20,operating_profit:null,categories:[],products:[]}});
  if(path==='/api/mail/employees')return route.fulfill({json:{items:[{id:'employee',name:'Employee One',recipient:'employee@company.org'}]}});
  if(path==='/api/mail/report-drafts'){draft=route.request().postDataJSON();return route.fulfill({status:201,json:{id:'draft-one'}})}
  if(path==='/api/mail/campaigns/draft-one')return route.fulfill({json:{id:'draft-one',subject:'Doanh số tháng 2026-10',body_text:'Report',status:'draft',revision:1,attachments:[],recipients:[{id:'delivery',name:'Employee One',email:'employee@company.org',status:'pending'}],skipped:[],created_at:'2026-11-15T18:56:52Z'}});
  if(path.endsWith('/send')){sendCalls++;return route.fulfill({status:500,json:{}})}
  return route.fulfill({json:{items:[],total:0}});
 });
 await page.goto('/reports/nova-sales/2026-10');
 await page.getByRole('button',{name:'Soạn email báo cáo'}).click();
 const modal=page.getByRole('dialog',{name:'Chọn người nhận báo cáo'});
 await modal.getByRole('checkbox',{name:'Tất cả nhân viên đang hoạt động'}).uncheck();
 await modal.getByRole('checkbox',{name:/Employee One/}).check();
 await modal.getByRole('button',{name:'Tạo bản nháp và xem trước'}).click();
 await expect(page).toHaveURL(/mail\/campaigns\/draft-one$/);
 expect(draft.month).toBe('2026-10');expect(draft.recipient_ids).toEqual(['employee']);
 await expect(page.getByRole('heading',{name:'Doanh số tháng 2026-10'})).toBeVisible();
 expect(sendCalls).toBe(0);
});

test('partial AI answer exposes a retry that queues only analysis',async({page})=>{
 let retried=0;
 await page.route('**/api/**',route=>{
  const path=new URL(route.request().url()).pathname;
  if(path==='/api/auth/me')return route.fulfill({json:{id:'manager',name:'Manager',email:'manager@example.test',role:'Manager',permissions:['agents.run','inventory.read'],preferences:{}}});
  if(path==='/api/workflows/review/retry-analysis'){retried++;return route.fulfill({status:202,json:{id:'review',user_id:'manager',status:'queued'}})}
  if(path==='/api/workflows/review')return route.fulfill({json:{id:'review',user_id:'manager',status:retried?'queued':'completed',request:'Check stock',plan:[],steps:[],tools:[],events:[],checkpoint:0,created_at:'2026-11-15T18:56:52Z',result:retried?{}:{summary:'Provider timeout',business_analysis:{status:'unavailable',reason:'timeout'}},execution_graph:{stages:[]}}});
  return route.fulfill({json:{items:[],total:0}});
 });
 await page.goto('/workflows/review');
 await expect(page.getByText('Hoàn tất một phần',{exact:true})).toBeVisible();
 await page.getByRole('button',{name:'Thử lại trả lời AI'}).click();
 await expect.poll(()=>retried).toBe(1);
 await expect(page.getByRole('button',{name:'Thử lại trả lời AI'})).toHaveCount(0);
});
