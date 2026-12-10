"""Role ceilings, independent approval, ownership and workspace isolation."""
import pytest
from sqlalchemy import select

from app import models as m
from app.auth import hasher
from app.audit import audit
from conftest import login, create, execute


@pytest.mark.parametrize('role,path',[
    ('Employee','/api/admin/users'),('Manager','/api/admin/users'),
    ('Employee','/api/admin/roles'),('Manager','/api/admin/roles'),
    ('Employee','/api/admin/settings'),('Manager','/api/admin/settings'),
    ('Employee','/api/admin/tools'),('Manager','/api/admin/tools'),
    ('Employee','/api/admin/monitoring'),('Manager','/api/admin/monitoring'),
    ('Employee','/api/data/sales'),('Employee','/api/reports'),
    ('Employee','/api/audit'),
    ('Employee','/api/mail/employees'),
])
def test_direct_api_cannot_bypass_role(env,role,path):
    client,*_=env;login(client,role)
    assert client.get(path).status_code==403


@pytest.mark.parametrize('role',['Employee','Manager'])
@pytest.mark.parametrize('method,path,payload',[
    ('post','/api/admin/users',{'name':'Unauthorized admin','email':'attacker@example.test','role':'Admin','password':'UnauthorizedPassword@123'}),
    ('put','/api/company',{'name':'Unauthorized company'}),
    ('post','/api/business/products',{'sku':'DENIED','name':'Denied product','category':'Test','price':1000}),
])
def test_unauthorized_writes_do_not_change_database(env,role,method,path,payload):
    client,factory,users,product=env;login(client,role)
    assert getattr(client,method)(path,json=payload).status_code==403
    with factory() as db:
        assert db.scalar(select(m.User).where(m.User.email=='attacker@example.test')) is None
        assert db.scalar(select(m.Product).where(m.Product.sku=='DENIED')) is None
        company=db.get(m.SystemSetting,'company')
        assert not company or company.value.get('name')!='Unauthorized company'


@pytest.mark.parametrize('role,permission',[
    ('Employee','users.manage'),('Employee','sales.read'),
    ('Employee','approvals.decide'),('Employee','mail.send'),
    ('Manager','users.manage'),('Manager','settings.manage'),
    ('Manager','business.manage'),
])
def test_role_editor_cannot_escalate_role(env,role,permission):
    client,*_=env;login(client,'Admin')
    response=client.patch('/api/admin/roles/'+role,json={'permissions':[permission]})
    assert response.status_code==422
    policy=client.get('/api/admin/roles').json()
    assert permission not in policy['role_limits'][role]


def test_poisoned_role_permissions_are_never_effective(env):
    client,factory,*_=env
    with factory() as db:
        role=db.get(m.Role,'Employee')
        role.permissions=role.permissions+['users.manage','settings.manage','sales.read']
        db.commit()
    login(client,'Employee')
    effective=client.get('/api/auth/me').json()['permissions']
    assert not {'users.manage','settings.manage','sales.read'} & set(effective)
    assert client.get('/api/admin/users').status_code==403
    assert client.get('/api/data/sales').status_code==403


def test_admin_cannot_remove_own_access_or_core_admin_permissions(env):
    client,factory,users,*_=env;login(client,'Admin')
    for payload in [{'name':'Admin','role':'Employee','active':True},{'name':'Admin','role':'Admin','active':False}]:
        assert client.patch('/api/admin/users/'+users['Admin'],json=payload).status_code==409
    assert client.patch('/api/admin/roles/Admin',json={'permissions':['users.manage']}).status_code==409
    assert client.get('/api/admin/users').status_code==200


@pytest.mark.parametrize('decision',['approved','rejected','revision'])
def test_proposer_cannot_decide_own_request(env,decision):
    client,factory,users,product=env;login(client)
    wf=create(client,f'Đề xuất điều chỉnh tồn kho product_id={product} quantity=30')
    execute(factory,wf['id'])
    item=client.get('/api/approvals').json()['items'][0]
    payload={'decision':decision,'revision':1,'reason':'Independent review required','quantity':40}
    assert client.post('/api/approvals/'+item['id']+'/decision',json=payload).status_code==403
    with factory() as db:
        assert db.get(m.Inventory,product).quantity==10
        assert db.get(m.Approval,item['id']).revision==1
        assert db.scalar(select(m.ApprovalDecision)) is None
    login(client,'Admin')
    assert client.post('/api/approvals/'+item['id']+'/decision',json={'decision':'approved','revision':1}).status_code==200
    with factory() as db:assert db.get(m.Inventory,product).quantity==30


@pytest.mark.parametrize('role',['Admin','Manager'])
def test_workspace_users_workflows_reports_and_audit_are_isolated(env,role):
    client,factory,users,product=env
    with factory() as db:
        db.add(m.Workspace(id='other',name='Other company'));db.flush()
        outsider=m.User(name='Other admin',email='other@example.test',role='Admin',workspace_id='other',password_hash=hasher.hash('OtherPassword@123'))
        db.add(outsider);db.flush()
        wf=m.Workflow(user_id=outsider.id,request='private order data',idempotency_key='other-workspace',status='completed',plan=[],result={})
        db.add(wf);db.flush()
        report=m.Report(workflow_id=wf.id,user_id=outsider.id,title='Other workspace report',data={'rows':[],'total':0,'month':'2026-12'})
        db.add(report);db.flush()
        audit(db,outsider,'other.workspace.user',outsider.id,correlation=wf.id)
        audit(db,'worker','other.workspace.worker',wf.id,correlation=wf.id)
        db.commit();uid=outsider.id;wid=wf.id;rid=report.id
    login(client,role)
    assert wid not in {row['id'] for row in client.get('/api/workflows').json()['items']}
    for path in [f'/api/workflows/{wid}',f'/api/reports/{rid}',f'/api/reports/{rid}/export']:
        assert client.get(path).status_code==404
    for action in ['cancel','retry']:
        assert client.post(f'/api/workflows/{wid}/{action}').status_code==404
    assert rid not in {r['id'] for r in client.get('/api/reports').json()['items']}
    assert not client.get('/api/audit?q=other.workspace').json()['items']
    if role=='Admin':
        assert uid not in {u['id'] for u in client.get('/api/admin/users').json()['items']}
        assert client.patch('/api/admin/users/'+uid,json={'name':'Tampered','role':'Employee','active':True}).status_code==404
        assert client.post('/api/admin/users/'+uid+'/recovery').status_code==404
    assert client.post('/api/auth/login',json={'email':'other@example.test','password':'OtherPassword@123'}).status_code==200
    for path in ['/api/data/products','/api/data/sales','/api/admin/settings','/api/admin/roles','/api/admin/tools','/api/admin/monitoring']:
        assert client.get(path).status_code==403
    assert client.get('/api/company').json()['name']=='Other company'


def test_only_owner_or_admin_can_mutate_documents(env):
    client,factory,users,*_=env
    with factory() as db:
        doc=m.Document(user_id=users['Admin'],name='Company policy',scope='all',status='ready',content='Company text')
        db.add(doc);db.commit();id=doc.id
    login(client)
    assert client.get('/api/documents/'+id).status_code==200
    assert client.post('/api/documents/'+id+'/reindex').status_code==403
    assert client.delete('/api/documents/'+id).status_code==403
    login(client,'Admin')
    assert client.delete('/api/documents/'+id).status_code==200


def test_workflow_read_permission_is_not_mutation_permission(env):
    client,factory,users,*_=env
    with factory() as db:
        wf=m.Workflow(user_id=users['Admin'],request='Admin request',idempotency_key='owner-mutation',status='queued',plan=[],result={})
        db.add(wf);db.commit();id=wf.id
    login(client)
    assert client.get('/api/workflows/'+id).status_code==200
    assert client.post('/api/workflows/'+id+'/cancel').status_code==403
    assert client.post('/api/workflows/'+id+'/retry').status_code==403
    login(client,'Admin')
    assert client.post('/api/workflows/'+id+'/cancel').status_code==200


def test_revocation_and_pending_status_take_effect_on_existing_session(env):
    client,factory,users,*_=env;login(client,'Employee')
    assert client.get('/api/data/products').status_code==200
    with factory() as db:
        role=db.get(m.Role,'Employee');role.permissions=[p for p in role.permissions if p!='inventory.read'];db.commit()
    assert client.get('/api/data/products').status_code==403
    with factory() as db:
        db.get(m.User,users['Employee']).registration_pending=True;db.commit()
    assert client.get('/api/auth/me').status_code==401


def test_revoked_agent_permission_blocks_default_chat_and_queued_worker(env,monkeypatch):
    client,factory,users,*_=env;login(client)
    wf=create(client,'Kiểm tra tồn kho')
    with factory() as db:
        role=db.get(m.Role,'Manager');role.permissions=[p for p in role.permissions if p!='agents.run'];db.commit()
    assert client.post('/api/workflows',json={'request':'Xin chào','idempotency_key':'revoked-agent'}).status_code==403
    from app import workflows
    def unexpected(*args,**kwargs):raise AssertionError('Planner must not run after access was revoked')
    monkeypatch.setattr(workflows,'make_plan',unexpected)
    execute(factory,wf['id'])
    with factory() as db:
        item=db.get(m.Workflow,wf['id'])
        assert item.status=='failed'
        assert not item.plan
        assert db.scalar(select(m.ToolExecution)) is None
