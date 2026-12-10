from datetime import datetime
from zoneinfo import ZoneInfo
import pytest
from app import agent, models as m
from app.config import settings
from app.schemas import Plan, PlanStep, ToolArgs
from app.tools import revenue
from app.business_ai import grounded_context, render_answer

@pytest.mark.parametrize('question,expected',[
    ('so sánh doanh thu tháng 8 và tháng 9',('2026-08','2026-09')),
    ('so sánh tháng 8 và 10 năm 2025',('2025-08','2025-10')),
    ('so sánh 12/2025 với 02/2026',('2025-12','2026-02')),
    ('so sánh 2026-09 và 2026-08',('2026-09','2026-08')),
])
def test_explicit_pair(question,expected):
    assert agent.comparison_months(question,{'month':'2026-12'})==expected

def test_model_wrong_month_is_corrected(monkeypatch):
    monkeypatch.setattr(settings,'demo_mode',False)
    monkeypatch.setattr(agent,'connected_plan',lambda *a,**kw:(Plan(steps=[PlanStep(tool='compare_revenue_periods',label='Compare',arguments=ToolArgs(month='2026-12'))]),10))
    plan,_=agent.make_plan('so sánh doanh thu tháng 8 và tháng 9',{'month':'2026-12'})
    assert plan.steps[0].arguments.month=='2026-09'
    assert plan.steps[0].arguments.comparison_month=='2026-08'

def test_nonadjacent_month_totals_and_grounding(env):
    _,factory,_,pid=env
    with factory() as db:
        for month,amount in [(8,100),(9,999),(10,150)]:
            db.add(m.Sale(product_id=pid,date=datetime(2025,month,10,tzinfo=ZoneInfo('Asia/Ho_Chi_Minh')),quantity=1,revenue=amount))
        db.commit()
        result=revenue(db,'2025-10',comparison_month='2025-08')
        assert (result['total'],result['previous_total'],result['change_percent'])==(150,100,50)
        context=grounded_context([{'tool':'compare_revenue_periods','data':result}])
        assert '2025-08' in context['values'].values()
        assert render_answer('Tháng 2025-08.',context['values'],allow_prose=True)=='Tháng 2025-08.'
