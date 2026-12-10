"""Deterministic monitoring of authorized business facts; no external writes or LLM calls."""
from datetime import datetime, timedelta, time
from zoneinfo import ZoneInfo
from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import select, func, text
from . import models as m
from .auth import current_user, utc
from .db import get_db
from .permissions import permissions, require
from .audit import audit

router=APIRouter(prefix='/api/business-alerts')
TZ=ZoneInfo('Asia/Ho_Chi_Minh')
MONITOR_KEY='business-alert-monitor-v1'


def visible_query(db,user):
    allowed=permissions(db,user)
    if user.workspace_id!='primary':allowed=[]
    return select(m.BusinessAlert).where(m.BusinessAlert.workspace_id==user.workspace_id,m.BusinessAlert.permission.in_(allowed))


def unread_count(db,user):
    return db.scalar(select(func.count()).select_from(visible_query(db,user).where(m.BusinessAlert.status=='open',m.BusinessAlert.acknowledged_at.is_(None)).subquery())) or 0


def evaluate(db,at=None,force=False):
    at=at or m.now()
    if db.bind.dialect.name=='postgresql':
        if not db.in_transaction():db.execute(text('SET TRANSACTION ISOLATION LEVEL REPEATABLE READ'))
        if not db.scalar(text('SELECT pg_try_advisory_xact_lock(730021)')):return False
    state=db.get(m.SystemSetting,MONITOR_KEY,populate_existing=True)
    if not state:
        state=m.SystemSetting(key=MONITOR_KEY,value={});db.add(state)
    if not force and state.value.get('checked_at') and at-datetime.fromisoformat(state.value['checked_at'])<timedelta(seconds=30):return False
    shop=db.get(m.SystemSetting,'nova-shop-connection-v1',populate_existing=True)
    connected=bool(shop and shop.value.get('enabled'))
    synced=shop.value.get('last_sync') if connected else None
    fresh=not connected or bool(synced and timedelta(seconds=0)<=at-datetime.fromisoformat(synced)<=timedelta(minutes=20) and not shop.value.get('last_error'))
    state.value={'checked_at':at.isoformat(),'source':'Nova Commerce API' if connected else 'CSDL APBWAS','synced_at':synced,'fresh':fresh}
    # Stale or failed snapshots cannot resolve or create business conditions.
    if not fresh:
        db.commit();return True
    common={'source':state.value['source'],'synced_at':synced,'observed_at':at.isoformat(),'timezone':str(TZ)}
    candidates={};checked={'stock','revenue_drop'}
    for product,inventory in db.execute(select(m.Product,m.Inventory).join(m.Inventory,m.Inventory.product_id==m.Product.id).where(m.Product.active.is_(True),m.Inventory.quantity<=m.Inventory.threshold)):
        key='stock:'+product.id
        candidates[key]={'kind':'stock','permission':'inventory.read','severity':'critical' if inventory.quantity==0 else 'warning',
            'title':('Hết hàng: ' if inventory.quantity==0 else 'Tồn kho chạm ngưỡng: ')+product.name,
            'evidence':{**common,'period':'Tồn kho hiện tại','formula':'Cảnh báo khi tồn kho hiện tại ≤ ngưỡng cảnh báo của sản phẩm.',
                'metrics':[{'label':'Tồn kho','value':inventory.quantity,'unit':'đơn vị'},{'label':'Ngưỡng cảnh báo','value':inventory.threshold,'unit':'đơn vị'}],
                'rows':[{'sku':product.sku,'name':product.name}],'href':'/data','action':'Kiểm tra kho và tạo đề xuất điều chỉnh hoặc kế hoạch nhập hàng. Cảnh báo không tự sửa tồn kho.'}}
    orders=db.get(m.SystemSetting,'nova-shop-orders-v1',populate_existing=True)
    if connected and orders and orders.value.get('synced_at') and timedelta(0)<=at-datetime.fromisoformat(orders.value['synced_at'])<=timedelta(minutes=20):
        checked.add('pending_orders')
        overdue=[o for o in orders.value.get('orders',[]) if o['status']=='pending' and at-datetime.fromisoformat(o['date'])>=timedelta(hours=24)]
        if overdue:
            oldest=min(datetime.fromisoformat(o['date']) for o in overdue)
            candidates['pending_orders']={'kind':'pending_orders','permission':'sales.read','severity':'warning','title':f'{len(overdue)} đơn chờ xác nhận quá 24 giờ',
                'evidence':{**common,'synced_at':orders.value['synced_at'],'period':'Các đơn đang chờ xác nhận','formula':'Đếm đơn có trạng thái pending và thời điểm tạo cách thời điểm kiểm tra ít nhất 24 giờ.',
                    'metrics':[{'label':'Đơn quá hạn','value':len(overdue),'unit':'đơn'},{'label':'Thời gian chờ lâu nhất','value':int((at-oldest).total_seconds()//3600),'unit':'giờ'}],
                    'rows':[{'order_number':o['order_number'],'date':o['date'],'status':o['status']} for o in sorted(overdue,key=lambda o:o['date'])[:20]],
                    'truncated':len(overdue)>20,'href':'/workspace?prompt=Kiểm%20tra%20đơn%20hàng%20chờ%20xác%20nhận','action':'Mở danh sách đơn và kiểm tra trên website bán hàng. Không tự xác nhận đơn.'}}
    yesterday=at.astimezone(TZ).date()-timedelta(days=1)
    start=datetime.combine(yesterday-timedelta(days=1),time.min,tzinfo=TZ)
    middle=datetime.combine(yesterday,time.min,tzinfo=TZ);end=middle+timedelta(days=1)
    before=db.scalar(select(func.coalesce(func.sum(m.Sale.revenue),0)).where(m.Sale.date>=start,m.Sale.date<middle))
    current=db.scalar(select(func.coalesce(func.sum(m.Sale.revenue),0)).where(m.Sale.date>=middle,m.Sale.date<end))
    if before>0 and (before-current)/before>=0.3:
        drop=round(float((before-current)/before*100),2)
        candidates['revenue_drop']={'kind':'revenue_drop','permission':'sales.read','severity':'warning','title':f'Doanh thu ngày {yesterday:%d/%m} giảm {drop:g}%',
            'evidence':{**common,'period':f'{yesterday.isoformat()} so với {(yesterday-timedelta(days=1)).isoformat()}',
                'formula':'Mức giảm (%) = (doanh thu ngày trước − doanh thu hôm qua) / doanh thu ngày trước × 100. Chỉ so sánh hai ngày đã kết thúc, theo doanh thu ghi nhận ròng; không suy đoán nguyên nhân.',
                'metrics':[{'label':'Ngày trước','value':int(before),'unit':'VND'},{'label':'Hôm qua','value':int(current),'unit':'VND'},{'label':'Mức giảm','value':drop,'unit':'%'}],
                'rows':[],'href':'/reports','action':'Phân tích theo sản phẩm và số đơn để kiểm tra nguyên nhân. Ngưỡng cảnh báo là giảm từ 30%.'}}
    existing={row.key:row for row in db.scalars(select(m.BusinessAlert).where(m.BusinessAlert.workspace_id=='primary'))}
    for key,values in candidates.items():
        row=existing.get(key)
        if not row:
            row=m.BusinessAlert(workspace_id='primary',key=key,**values);db.add(row)
        else:
            if row.status=='resolved' or row.severity!=values['severity'] or row.kind=='revenue_drop' and row.evidence.get('period')!=values['evidence']['period']:
                row.acknowledged_at=None;row.acknowledged_by=None;row.created_at=at
            for field,value in values.items():setattr(row,field,value)
        row.status='open';row.updated_at=at
    for key,row in existing.items():
        if row.kind in checked and key not in candidates and row.status=='open':row.status='resolved';row.updated_at=at
    db.commit();return True


@router.get('')
def listing(user=Depends(current_user),db=Depends(get_db),status:str=Query('open',pattern='^(open|resolved|all)$'),page_number:int=Query(1,ge=1)):
    from .main import page
    query=visible_query(db,user)
    if status!='all':query=query.where(m.BusinessAlert.status==status)
    state=db.get(m.SystemSetting,MONITOR_KEY)
    return {**page(db,query.order_by(m.BusinessAlert.updated_at.desc(),m.BusinessAlert.id),page_number,10),'unread':unread_count(db,user),
            'monitor':state.value if state and user.workspace_id=='primary' and 'inventory.read' in permissions(db,user) else None}


@router.post('/{id}/acknowledge')
def acknowledge(id:str,user=Depends(current_user),db=Depends(get_db)):
    row=db.scalar(visible_query(db,user).where(m.BusinessAlert.id==id).with_for_update())
    if not row:raise HTTPException(404,'Không tìm thấy cảnh báo được phép truy cập.')
    require(db,user,'inventory.propose' if row.kind=='stock' else 'sales.read')
    if user.role not in ('Admin','Manager'):raise HTTPException(403,'Chỉ Admin hoặc Manager được nhận xử lý cảnh báo.')
    if row.status!='open':raise HTTPException(409,'Điều kiện cảnh báo đã kết thúc.')
    if row.acknowledged_at:return {'ok':True}
    row.acknowledged_at=m.now();row.acknowledged_by=user.id
    audit(db,user,'business_alert.acknowledged',row.id);db.commit()
    return {'ok':True}
