import copy
import pytest
from sqlalchemy import select,func
from app import models as m,workflows,business_ai,shop_connection,worker
from app.schemas import Plan,PlanStep
from conftest import login,create,execute
from test_bulk_mail import contacts
from test_shop_connection import snapshot,configured


def test_documents_are_scoped_for_listing_detail_download_and_mutation(env):
    client,factory,users,_=env
    with factory() as db:
        db.add(m.Workspace(id='other',name='Other'));db.flush()
        doc=m.Document(user_id=users['Admin'],workspace_id='other',name='private.txt',scope='all',status='indexed',content='Private')
        db.add(doc);db.flush();id=doc.id
        db.add(m.DocumentFile(document_id=id,content=b'Private'));db.commit()
    login(client,'Manager')
    assert client.get('/api/documents').json()['items']==[]
    assert client.get('/api/overview').json()['indexed_documents']==0
    for method,path in [('get',f'/api/documents/{id}'),('get',f'/api/documents/{id}/download'),
                        ('post',f'/api/documents/{id}/reindex'),('delete',f'/api/documents/{id}')]:
        assert getattr(client,method)(path).status_code==404
    with factory() as db:
        assert db.get(m.Document,id) and db.get(m.DocumentFile,id)


def test_failed_analysis_can_retry_without_reexecuting_tools(env,monkeypatch):
    client,factory,users,_=env
    from app.config import settings
    monkeypatch.setattr(settings,'demo_mode',False)
    monkeypatch.setattr(workflows,'make_plan',lambda *args,**kwargs:(Plan(steps=[PlanStep(tool='get_inventory_status',label='Stock')]),8))
    monkeypatch.setattr(business_ai,'analyze',lambda *args,**kwargs:({'status':'unavailable','reason':'Provider timeout'},2))
    login(client)
    wf=create(client,'Kiểm tra tồn kho');execute(factory,wf['id'])
    assert client.get('/api/workflows').json()['items'][0]['display_status']=='partial'
    with factory() as db:
        db.query(m.Job).filter(m.Job.resource==wf['id']).update({'status':'done'});db.commit()
    retried=client.post(f"/api/workflows/{wf['id']}/retry-analysis")
    assert retried.status_code==202
    assert client.post(f"/api/workflows/{wf['id']}/retry-analysis").status_code==409
    monkeypatch.setattr(workflows,'run_tool',lambda *args,**kwargs:pytest.fail('tool must not execute again'))
    monkeypatch.setattr(workflows,'make_plan',lambda *args,**kwargs:pytest.fail('planner must not execute again'))
    monkeypatch.setattr(business_ai,'analyze',lambda *args,**kwargs:({'status':'completed','text':'Stock verified.'},4))
    with factory() as db:
        workflows.process(db,db.get(m.Workflow,wf['id']),analysis_only=True)
        assert db.scalar(select(func.count()).select_from(m.ToolExecution))==1
    final=client.get('/api/workflows/'+wf['id']).json()
    assert final['status']=='completed' and final['result']['business_analysis']['text']=='Stock verified.'


def test_worker_queue_tick_does_not_wait_for_nova_sync(env,monkeypatch):
    _,factory,_,_=env
    monkeypatch.setattr(worker,'Session',factory)
    monkeypatch.setattr(shop_connection,'sync_if_due',lambda *args:pytest.fail('Nova must run outside the queue tick'))
    assert worker.tick() is False


def test_nova_deadline_stops_before_another_request(monkeypatch):
    with shop_connection.NovaClient('test') as api:
        api.deadline=0
        monkeypatch.setattr(api.client,'stream',lambda *args,**kwargs:pytest.fail('Network call after deadline'))
        with pytest.raises(ValueError,match='thời gian'):
            api.get('/api/v1/integration/orders')


def test_report_email_creates_reviewed_snapshot_and_is_idempotent(env,snapshot,monkeypatch):
    client,factory,users,_=env
    monkeypatch.setattr(shop_connection,'fetch_snapshot',lambda key:copy.deepcopy(snapshot))
    with factory() as db:
        configured(db);shop_connection.sync(db,users['Admin'],replace=True)
    contacts(factory,users)
    login(client)
    body={'month':next(iter(snapshot['reports'])),'recipient_ids':[users['Employee']],'idempotency_key':'report-draft-review-123'}
    first=client.post('/api/mail/report-drafts',json=body)
    assert first.status_code==201,first.text
    draft=first.json()
    assert draft['status']=='draft' and len(draft['attachments'])==1 and len(draft['recipients'])==1
    assert draft['attachments'][0]['kind']=='xlsx'
    again=client.post('/api/mail/report-drafts',json=body)
    assert again.json()['id']==draft['id']
    with factory() as db:
        assert db.scalar(select(func.count()).select_from(m.GeneratedFile))==1
        assert db.scalar(select(func.count()).select_from(m.Job))==0
    login(client,'Employee')
    assert client.post('/api/mail/report-drafts',json=body).status_code==403
