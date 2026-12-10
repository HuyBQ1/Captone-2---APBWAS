import uuid
from sqlalchemy import select
from app import models as m,workflows,business_ai
from app.schemas import Plan,PlanStep
from app.usage import DEFAULT_CONFIG
from conftest import login,create,execute
from test_agents import create_agent,body,start


def disable_limits(factory,users):
    with factory() as db:
        row=db.get(m.SystemSetting,'limits')
        row.value={**row.value,'usage_limits_enabled':False,'request_limit':1,'token_budget':1000}
        old=m.Workflow(user_id=users['Manager'],request='Historical usage',idempotency_key=str(uuid.uuid4()),status='completed')
        db.add(old);db.flush();db.add(m.UsageRecord(user_id=users['Manager'],workflow_id=old.id,tokens=20000000));db.commit()


def test_disabled_limits_allow_requests_despite_monthly_usage_rate_and_inflight(env):
    client,factory,users,_=env;login(client)
    disable_limits(factory,users)
    for _ in range(3):create(client,'Kiểm tra tồn kho')
    with factory() as db:
        assert len(list(db.scalars(select(m.Workflow).where(m.Workflow.status=='queued'))))==3


def test_published_agent_budget_is_ignored_and_usage_is_still_recorded(env,monkeypatch):
    client,factory,users,_=env;login(client)
    agent=create_agent(client,body())
    assert client.post('/api/agents/'+agent['id']+'/publish',json={'revision':1}).status_code==200
    disable_limits(factory,users)
    monkeypatch.setattr(workflows,'make_plan',lambda *a,**kw:(Plan(steps=[PlanStep(tool='query_financial_summary',label='Đọc tài chính')]),100001))
    monkeypatch.setattr(business_ai,'analyze',lambda *a,**kw:({'status':'completed','text':'Đã đọc các chỉ tiêu được cấp quyền.'},100001))
    run=start(client,agent)
    execute(factory,run['id'])
    with factory() as db:
        wf=db.get(m.Workflow,run['id'])
        assert wf.status=='completed' and wf.tokens==200002
        assert wf.result['business_analysis']['status']=='completed'
        assert db.scalar(select(m.UsageRecord).where(m.UsageRecord.workflow_id==wf.id)).tokens==200002
        assert db.scalar(select(m.ToolExecution).where(m.ToolExecution.workflow_id==wf.id)) is not None


def test_only_admin_controls_usage_mode_and_legacy_settings_preserve_choice(env):
    client,factory,users,_=env;login(client)
    payload={**DEFAULT_CONFIG,'usage_limits_enabled':False}
    assert client.put('/api/admin/settings',json=payload).status_code==403
    login(client,'Admin')
    assert client.put('/api/admin/settings',json=payload).json()['usage_limits_enabled'] is False
    del payload['usage_limits_enabled']
    assert client.put('/api/admin/settings',json=payload).json()['usage_limits_enabled'] is False
    assert client.get('/api/agents/capabilities').json()['usage_limits_enabled'] is False
    payload['usage_limits_enabled']=True
    assert client.put('/api/admin/settings',json=payload).json()['usage_limits_enabled'] is True
