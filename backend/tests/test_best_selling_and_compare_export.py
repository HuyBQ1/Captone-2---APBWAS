from datetime import datetime
from zoneinfo import ZoneInfo
import pytest
from app import agent, models as m
from app.config import settings
from app.schemas import Plan,PlanStep,ToolArgs
from app.tools import _execute_read
from conftest import login,create,execute


def test_best_selling_question_routes_without_planner(monkeypatch):
    monkeypatch.setattr(settings,'demo_mode',False)
    monkeypatch.setattr(agent,'connected_plan',lambda *a,**kw:pytest.fail('Clear best-selling query should route directly'))
    plan,_=agent.make_plan('kiểm tra đơn hàng bán chạy nhất',{})
    assert plan.steps[0].tool=='query_best_selling_products'
    assert plan.steps[0].arguments.month is None


def test_best_selling_products_rank_by_net_units(env):
    _,factory,_,pid=env
    with factory() as db:
        other=m.Product(sku='T02',name='Second product',category='Điện tử',price=100000);db.add(other);db.flush()
        may=datetime(2025,5,10,tzinfo=ZoneInfo('Asia/Ho_Chi_Minh'))
        june=datetime(2025,6,10,tzinfo=ZoneInfo('Asia/Ho_Chi_Minh'))
        db.add_all([m.Sale(product_id=other.id,date=may,quantity=20,revenue=2000),m.Sale(product_id=other.id,date=june,quantity=-3,revenue=-300)])
        result=_execute_read(db,'query_best_selling_products',ToolArgs().model_dump())
        assert result['rows'][0]['sku']=='T02'
        assert result['rows'][0]['units_sold']==17
        assert result['rows'][0]['revenue']==1700


def test_compare_revenue_excel_is_a_direct_plan(monkeypatch):
    monkeypatch.setattr(settings,'demo_mode',False)
    monkeypatch.setattr(agent,'connected_plan',lambda *a,**kw:pytest.fail('Clear comparison export should route directly'))
    plan,_=agent.make_plan('so sánh doanh thu tháng 5-6 với tháng 7-8, xuất bảng exels',{'month':'2026-12'})
    assert plan.steps[0].tool=='create_excel_file'
    args=plan.steps[0].arguments
    assert (args.source,args.comparison_month,args.comparison_end_month,args.month,args.end_month)==('comparison','2026-05','2026-06','2026-07','2026-08')


def test_comparison_excel_contains_period_month_and_category_detail(env,monkeypatch):
    client,factory,_,pid=env;login(client)
    with factory() as db:
        for month,value in [(5,100),(6,200),(7,400),(8,500)]:
            db.add(m.Sale(product_id=pid,date=datetime(2025,month,10,tzinfo=ZoneInfo('Asia/Ho_Chi_Minh')),quantity=1,revenue=value))
        db.commit()
    from app import workflows
    args={'source':'comparison','comparison_month':'2025-05','comparison_end_month':'2025-06','month':'2025-07','end_month':'2025-08'}
    monkeypatch.setattr(workflows,'make_plan',lambda *a,**kw:(Plan(steps=[PlanStep(tool='create_excel_file',label='Tạo Excel',arguments=ToolArgs(**args))]),0))
    workflow=create(client,'Xuất Excel so sánh doanh thu')
    execute(factory,workflow['id'])
    result=client.get('/api/workflows/'+workflow['id']).json()
    assert result['status']=='completed',result.get('error')
    file=result['result']['files'][0]
    preview=client.get('/api/files/'+file['id']+'/preview').json()
    total=next(r for r in preview['rows'] if r['number']==2)['cells']
    assert [total[i]['value'] for i in range(3,7)]==[300,900,600,200]
    monthly=next(r for r in preview['rows'] if r['number']==3)['cells']
    assert [monthly[i]['value'] for i in range(1,7)]==['2025-05','2025-07',100,400,300,300]
    category=next(r for r in preview['rows'] if r['number']==4)['cells']
    assert [category[i]['value'] for i in range(0,8)]==['DANH MỤC','Điện tử','2025-05','2025-07',100,400,300,300]
    second_month=next(r for r in preview['rows'] if r['number']==5)['cells']
    assert [second_month[i]['value'] for i in range(1,7)]==['2025-06','2025-08',200,500,300,150]
    assert '2025-05' in file['title'] and '2025-08' in file['title']
