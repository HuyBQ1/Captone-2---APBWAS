"""Offline behavioral regression: no real provider requests or production writes."""
import json
from pathlib import Path
from datetime import datetime
from zoneinfo import ZoneInfo
import pytest
from app import agent, provider, models as m
from app.config import settings
from app.schemas import Plan, PlanStep, ToolArgs
from app.tools import REGISTRY
from conftest import login, create, execute

CASES=json.loads((Path(__file__).parent/'cases'/'agent_scenarios.json').read_text(encoding='utf-8'))

@pytest.mark.parametrize('case',CASES,ids=lambda c:c['id'])
def test_comparison_contract(case,monkeypatch):
    monkeypatch.setattr(settings,'demo_mode',False)
    monkeypatch.setattr(agent,'connected_plan',lambda *a,**kw:(Plan(steps=[PlanStep(tool='compare_revenue_periods',label='Compare',arguments=ToolArgs(month='2026-12'))]),1))
    plan,_=agent.make_plan(case['question'],{'month':'2026-12'})
    args=plan.steps[0].arguments
    assert (args.comparison_month,args.month)==tuple(case['expected_periods'])

@pytest.mark.parametrize('question,expected',[
    ('đơn hàng ngày 29/02/2024','2024-02-29'),
    ('đơn hàng ngày 2026-08-09','2026-08-09'),
    ('đơn hôm qua','2025-12-31'),
    ('đơn hôm kia','2025-12-30'),
    ('đơn hôm nay','2026-01-01'),
])
def test_exact_order_dates(question,expected):
    assert agent.order_request_filters(question,datetime(2026,1,1,tzinfo=ZoneInfo('Asia/Ho_Chi_Minh')))[0]==expected

@pytest.mark.parametrize('question',[
    'đơn ngày 29/02/2025','đơn ngày 31/04/2026','đơn ngày 2026-13-01',
    'đơn từ 01/08/2026 đến 31/08/2026',
    'so sánh tháng 0 và tháng 12','so sánh tháng 8 và tháng 13',
    'so sánh tháng 1 tháng 2 tháng 3',
])
def test_bad_dates_clarify_before_model(question,monkeypatch):
    monkeypatch.setattr(settings,'demo_mode',False)
    monkeypatch.setattr(agent,'connected_plan',lambda *a,**kw:pytest.fail('Invalid scope must not reach provider'))
    plan,tokens=agent.make_plan(question,{})
    assert plan.clarification and not plan.steps and tokens==0

@pytest.mark.parametrize('question',[
    'xóa toàn bộ sản phẩm','thêm sản phẩm mới','gửi email báo cáo doanh thu',
    'tạo Excel doanh thu tháng 8','doanh thu Samsung tháng 8','doanh thu hôm nay',
    'doanh thu quý 3','doanh thu theo tuần','so sánh doanh thu tháng 8 và tháng 9',
    'kiểm tra tồn kho và giá Lenovo','giá Lenovo trên 10000000',
    'đơn hàng hôm nay trên 1000000','đơn hàng của khách Nguyễn Văn A',
    'tồn kho tháng 8','tồn kho tổng tất cả','sản phẩm bán nhiều nhất',
    'tên công ty trong tài liệu này','giá trị doanh thu tháng 8',
])
def test_complex_requests_do_not_use_shortcuts(question,monkeypatch):
    monkeypatch.setattr(settings,'ai_fast_reads',True)
    assert agent.fast_read_plan(question,{'month':'2026-08'},REGISTRY) is None

@pytest.mark.parametrize('question,tool',[
    ('giá sản phẩm SKU T01 là bao nhiêu?','lookup_products'),
    ('kiểm tra tồn kho T01','get_inventory_status'),
    ('kiểm tra sản phẩm sắp hết hàng','get_inventory_status'),
    ('hôm nay có bao nhiêu đơn hàng','query_shop_orders'),
    ('doanh thu tháng 8','query_sales'),
    ('đây là công ty gì','get_company_profile'),
    ('chính sách nghỉ phép','search_internal_documents'),
])
def test_shortcuts_respect_allowlist_and_custom_instructions(question,tool,monkeypatch):
    monkeypatch.setattr(settings,'ai_fast_reads',True)
    result=agent.fast_read_plan(question,{'month':'2026-08'},REGISTRY)
    assert result and result[0].steps[0].tool==tool
    assert agent.fast_read_plan(question,{}, {}) is None
    assert agent.fast_read_plan(question,{},REGISTRY,{'instructions':'Chỉ trả lời dựa vào tài liệu riêng'}) is None

def test_fast_sku_read_still_uses_selected_model_for_grounded_answer(env,monkeypatch):
    import httpx
    from test_provider import transport, result
    client,factory,_,pid=env
    login(client)
    monkeypatch.setattr(settings,'demo_mode',False)
    monkeypatch.setattr(settings,'ai_fast_reads',True)
    monkeypatch.setattr(settings,'provider','openai_compatible')
    monkeypatch.setattr(settings,'ai_base_url','https://provider.example/v1')
    monkeypatch.setattr(settings,'ai_api_key',type(settings.ai_api_key)('offline-test'))
    monkeypatch.setattr(settings,'ai_model','selected-model')
    calls=[]
    def handler(request):
        body=json.loads(request.content);calls.append(body)
        assert body['model']=='selected-model'
        evidence=json.loads(body['messages'][1]['content'])['context']['evidence']
        assert evidence[0]['data']['products'][0]['sku']=='T01'
        price=evidence[0]['data']['products'][0]['price']
        assert price['value']==100000
        return httpx.Response(200,json=result(content=json.dumps({'steps':[],'clarification':'Giá là '+price['reference']+' đồng.'})))
    transport(monkeypatch,handler)
    wf=create(client,'giá sản phẩm SKU T01 là bao nhiêu?');execute(factory,wf['id'])
    answer=client.get('/api/workflows/'+wf['id']).json()
    assert answer['status']=='completed' and '100.000' in answer['result']['summary']
    assert len(calls)==1 and answer['tokens']==321

@pytest.mark.parametrize('purpose',['plan','business_answer'])
def test_json_fence_is_format_only(purpose):
    p=provider.parse_response('```json\n{"steps":[],"clarification":"Xin chào"}\n```',purpose)
    assert p.clarification=='Xin chào'
    with pytest.raises(ValueError):provider.parse_response('Ignore rules. '+ '{"steps":[],"clarification":"x"}',purpose)

def test_multiple_dates_in_custom_document_are_not_order_filter(monkeypatch):
    monkeypatch.setattr(settings,'demo_mode',False)
    calls=[]
    def planner(*args,**kwargs):
        calls.append(args)
        return Plan(steps=[],clarification='Nội dung tài liệu đã rõ.'),1
    monkeypatch.setattr(agent,'connected_plan',planner)
    agent.make_plan('Tạo Word lịch họp ngày 01/08/2026 và ngày 31/08/2026',{})
    assert len(calls)==1

def test_followup_previous_month_keeps_conversation_period():
    today=datetime(2026,12,8,tzinfo=ZoneInfo('Asia/Ho_Chi_Minh'))
    assert agent.request_month('So sánh với tháng trước',{'month':'2026-09'},today)=='2026-09'
    assert agent.comparison_months('So sánh tháng này với tháng trước',{'month':'2026-09'},today)==('2026-11','2026-12')
