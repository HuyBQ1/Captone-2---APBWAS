from datetime import datetime,timedelta,timezone
from sqlalchemy import select,delete
from app import models as m
from app.business_alerts import evaluate
from app.auth import hasher
from conftest import login,create,execute

AT=datetime(2026,12,1,10,tzinfo=timezone.utc)


def setup_snapshot(db,product):
    db.add(m.SystemSetting(key='nova-shop-connection-v1',value={'enabled':True,'last_sync':AT.isoformat()}))
    db.add(m.SystemSetting(key='nova-shop-orders-v1',value={'synced_at':AT.isoformat(),'orders':[
        {'order_number':'NOVA-1','status':'pending','date':(AT-timedelta(hours=30)).isoformat()},
        {'order_number':'NOVA-2','status':'pending','date':(AT-timedelta(hours=3)).isoformat()},
        {'order_number':'NOVA-3','status':'delivered','date':(AT-timedelta(hours=40)).isoformat()}]}))
    db.execute(delete(m.Sale))
    db.add_all([m.Sale(product_id=product,date=AT-timedelta(days=2),quantity=1,revenue=1000000),
                m.Sale(product_id=product,date=AT-timedelta(days=1),quantity=1,revenue=500000)])
    db.commit()


def test_alert_conditions_are_exact_idempotent_and_role_scoped(env):
    client,factory,users,product=env
    with factory() as db:
        setup_snapshot(db,product);assert evaluate(db,AT,force=True)
        assert evaluate(db,AT+timedelta(seconds=10)) is False
        evaluate(db,AT+timedelta(seconds=61))
        assert len(db.scalars(select(m.BusinessAlert)).all())==3
        revenue=db.scalar(select(m.BusinessAlert).where(m.BusinessAlert.kind=='revenue_drop'))
        assert revenue.evidence['metrics'][-1]['value']==50
        pending=db.scalar(select(m.BusinessAlert).where(m.BusinessAlert.kind=='pending_orders'))
        assert pending.evidence['metrics'][0]['value']==1
    login(client,'Employee')
    response=client.get('/api/business-alerts').json()
    assert [r['kind'] for r in response['items']]==['stock']
    stock=response['items'][0]
    assert client.post('/api/business-alerts/'+stock['id']+'/acknowledge').status_code==403
    assert client.post('/api/business-alerts/'+pending.id+'/acknowledge').status_code==404
    login(client)
    assert client.get('/api/business-alerts').json()['total']==3
    assert client.post('/api/business-alerts/'+stock['id']+'/acknowledge').status_code==200
    assert client.post('/api/business-alerts/'+stock['id']+'/acknowledge').status_code==200
    assert client.get('/api/business-alerts').json()['unread']==2
    with factory() as db:
        assert db.get(m.Inventory,product).quantity==10
        assert db.get(m.BusinessAlert,stock['id']).status=='open'
        db.get(m.Inventory,product).quantity=100;db.commit();evaluate(db,AT+timedelta(minutes=2),True)
        assert db.get(m.BusinessAlert,stock['id']).status=='resolved'
        db.get(m.Inventory,product).quantity=0;db.commit();evaluate(db,AT+timedelta(minutes=3),True)
        reopened=db.get(m.BusinessAlert,stock['id'])
        assert reopened.status=='open' and reopened.severity=='critical' and reopened.acknowledged_at is None


def test_failed_or_stale_sync_never_resolves_existing_alerts(env):
    _,factory,_,product=env
    with factory() as db:
        setup_snapshot(db,product);evaluate(db,AT,True)
        db.get(m.Inventory,product).quantity=100;db.commit()
        evaluate(db,AT+timedelta(hours=1),True)
        assert db.scalar(select(m.BusinessAlert).where(m.BusinessAlert.kind=='stock')).status=='open'
        assert db.get(m.SystemSetting,'business-alert-monitor-v1').value['fresh'] is False
        connection=db.get(m.SystemSetting,'nova-shop-connection-v1');connection.value={**connection.value,'last_sync':(AT+timedelta(hours=1)).isoformat(),'last_error':'Unavailable'};db.commit()
        evaluate(db,AT+timedelta(hours=1),True)
        assert db.scalar(select(m.BusinessAlert).where(m.BusinessAlert.kind=='stock')).status=='open'


def test_pending_orders_only_resolve_on_fresh_order_snapshot(env):
    _,factory,_,product=env
    with factory() as db:
        setup_snapshot(db,product);evaluate(db,AT,True)
        row=db.get(m.SystemSetting,'nova-shop-orders-v1');row.value={**row.value,'orders':[],'synced_at':(AT-timedelta(hours=2)).isoformat()};db.commit()
        evaluate(db,AT,True)
        assert db.scalar(select(m.BusinessAlert).where(m.BusinessAlert.kind=='pending_orders')).status=='open'
        row.value={**row.value,'synced_at':AT.isoformat()};db.commit();evaluate(db,AT,True)
        assert db.scalar(select(m.BusinessAlert).where(m.BusinessAlert.kind=='pending_orders')).status=='resolved'


def test_alerts_do_not_leak_across_workspaces_or_revoked_permissions(env):
    client,factory,users,product=env
    with factory() as db:
        evaluate(db,AT,True)
        db.add(m.Workspace(id='other',name='Other'))
        db.add(m.User(name='Other',email='other@test.example',password_hash=hasher.hash('OtherPassword@123'),role='Admin',workspace_id='other'));db.commit()
    assert client.post('/api/auth/login',json={'email':'other@test.example','password':'OtherPassword@123'}).status_code==200
    assert client.get('/api/business-alerts').json()['total']==0
    login(client,'Employee')
    assert client.get('/api/notifications').json()['unread']==1
    with factory() as db:
        role=db.get(m.Role,'Employee');role.permissions=[p for p in role.permissions if p!='inventory.read'];db.commit()
    assert client.get('/api/business-alerts').json()['items']==[]
    assert client.get('/api/notifications').json()['unread']==0


def test_evidence_pins_original_snapshot_and_computed_totals(env):
    client,factory,users,product=env;login(client)
    with factory() as db:setup_snapshot(db,product)
    wf=create(client,'Phân tích doanh thu tháng 11/2026');execute(factory,wf['id'])
    response=client.get('/api/workflows/'+wf['id']+'/evidence')
    assert response.status_code==200
    entry=response.json()['entries'][0]
    assert entry['provenance']['synced_at']==AT.isoformat()
    original=entry
    with factory() as db:
        conn=db.get(m.SystemSetting,'nova-shop-connection-v1');conn.value={**conn.value,'last_sync':(AT+timedelta(days=1)).isoformat()}
        sale=db.scalar(select(m.Sale));sale.revenue=9999999;db.commit()
    assert client.get('/api/workflows/'+wf['id']+'/evidence').json()['entries'][0]==original
    assert any(m['key']=='total' and m['value']==1500000 for m in entry['metrics'])
    login(client,'Employee')
    assert client.get('/api/workflows/'+wf['id']+'/evidence').status_code==403


def test_historical_evidence_does_not_invent_a_sync_timestamp(env):
    client,factory,users,product=env;login(client)
    with factory() as db:
        wf=m.Workflow(user_id=users['Manager'],request='Old run',idempotency_key='old-evidence',status='completed',plan=[],result={});db.add(wf);db.flush()
        db.add(m.ToolExecution(workflow_id=wf.id,position=0,tool='query_sales',arguments={'month':'2026-11'},output={'total':100,'rows':[]},duration_ms=1))
        db.add(m.SystemSetting(key='nova-shop-connection-v1',value={'enabled':True,'last_sync':AT.isoformat()}));db.commit();id=wf.id
    entry=client.get('/api/workflows/'+id+'/evidence').json()['entries'][0]
    assert entry['provenance']['historical'] and entry['provenance']['synced_at'] is None
    with factory() as db:
        role=db.get(m.Role,'Manager');role.permissions=[p for p in role.permissions if p!='sales.read'];db.commit()
    assert client.get('/api/workflows/'+id+'/evidence').status_code==403


def test_finance_file_exposes_saved_metrics_without_reading_current_sales(env):
    client,factory,users,product=env;login(client)
    wf=create(client,'Tạo file Excel báo cáo tài chính tháng 11/2026');execute(factory,wf['id'])
    response=client.get('/api/workflows/'+wf['id']+'/evidence')
    assert response.status_code==200
    entries=response.json()['entries']
    file_entry=next(e for e in entries if e['label']=='Tạo tệp Excel')
    assert any(metric['key']=='revenue' for metric in file_entry['metrics'])
    with factory() as db:
        db.execute(delete(m.Sale));db.commit()
    assert client.get('/api/workflows/'+wf['id']+'/evidence').json()['entries']==entries
    assert 'api_key' not in response.text and 'content' not in file_entry
