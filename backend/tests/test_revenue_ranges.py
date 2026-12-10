from datetime import datetime
from zoneinfo import ZoneInfo
import pytest
from app import agent, models as m
from app.config import settings
from app.schemas import Plan,PlanStep,ToolArgs
from app.tools import revenue
from app.business_ai import grounded_context,render_answer

@pytest.mark.parametrize('question',[
    'so sánh tháng 5-6 với tháng 7-8',
    'SO SÁNH DOANH THU THÁNG 5–6 VỚI THÁNG 7–8',
    'so sanh thang 5-6 voi thang 7-8',
    'so sánh doanh thu từ tháng 5 đến tháng 6 với tháng 7 đến tháng 8',
])
def test_range_intent(question):
    assert agent.comparison_ranges(question,{'month':'2026-12'})==dict(month='2026-07',end_month='2026-08',comparison_month='2026-05',comparison_end_month='2026-06')

def test_exact_reported_question_uses_range_tool(monkeypatch):
    monkeypatch.setattr(settings,'demo_mode',False)
    monkeypatch.setattr(agent,'connected_plan',lambda *a,**kw:pytest.fail('Clear range request does not need planner'))
    plan,_=agent.make_plan('so sánh tháng 5-6 với tháng 7-8',{'month':'2026-12'})
    assert plan.steps[0].tool=='compare_revenue_periods'
    assert plan.steps[0].arguments.comparison_end_month=='2026-06'
    assert plan.steps[0].arguments.end_month=='2026-08'

def test_model_wrong_range_is_constrained(monkeypatch):
    monkeypatch.setattr(settings,'demo_mode',False)
    monkeypatch.setattr(agent,'connected_plan',lambda *a,**kw:(Plan(steps=[PlanStep(tool='compare_revenue_periods',label='Compare',arguments=ToolArgs(month='2026-12'))]),1))
    plan,_=agent.make_plan('so sánh doanh thu tháng 5 đến tháng 6 với tháng 7 đến tháng 8',{'month':'2026-12'})
    assert plan.steps[0].arguments.month=='2026-07'
    assert plan.steps[0].arguments.comparison_end_month=='2026-06'

def test_cross_year_and_invalid_ranges():
    r=agent.comparison_ranges('so sánh tháng 11/2025-2/2026 với tháng 3/2026-6/2026',{})
    assert r['comparison_month']=='2025-11' and r['comparison_end_month']=='2026-02'
    for q in ['so sánh tháng 6-5 với tháng 7-8','so sánh tháng 0-6 với tháng 7-8','so sánh tháng 5-6 với tháng 7-13']:
        with pytest.raises(ValueError):agent.comparison_ranges(q,{'month':'2026-12'})

def test_aggregate_both_months_and_exclude_adjacent_months(env):
    _,factory,_,pid=env
    with factory() as db:
        for month,value in [(4,9999),(5,100),(6,200),(7,400),(8,500),(9,9999)]:
            db.add(m.Sale(product_id=pid,date=datetime(2025,month,10,tzinfo=ZoneInfo('Asia/Ho_Chi_Minh')),quantity=1,revenue=value))
        db.commit()
        result=revenue(db,'2025-07',end_month='2025-08',comparison_month='2025-05',comparison_end_month='2025-06')
        assert (result['previous_total'],result['total'],result['difference'],result['change_percent'])==(300,900,600,200)
        ctx=grounded_context([{'tool':'compare_revenue_periods','data':result}])
        assert render_answer('Từ 2025-05 đến 2025-06.',ctx['values'],allow_prose=True)=='Từ 2025-05 đến 2025-06.'
        with pytest.raises(ValueError):revenue(db,'2025-08',end_month='2025-07')
