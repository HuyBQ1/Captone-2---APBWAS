"""Nova API mirror and approval-gated inventory adjustment client."""
import copy,json,os,re,uuid,time,hmac,hashlib
from datetime import datetime,timedelta,timezone
from decimal import Decimal
from pathlib import Path
from zoneinfo import ZoneInfo
import httpx
from fastapi import APIRouter,Depends,HTTPException,Request
from pydantic import Field,SecretStr
from sqlalchemy import select,delete,func,text
from . import models as m
from .db import get_db
from .auth import current_user
from .permissions import require,permissions
from .schemas import StrictModel
from .llm_models import protect,reveal
from .audit import audit
from .config import settings

router=APIRouter(prefix='/api/connections/shop')
KEY='nova-shop-connection-v1'
BASE='https://nova-commerce-neon.vercel.app'
TZ=ZoneInfo('Asia/Ho_Chi_Minh')
PREFIX='nova-api:'


def order_number(id):return f'NC{integer(id,0):05d}'


def canonical_order_number(value):
    match=re.fullmatch(r'#?(?:nova-|nc-?)0*(\d+)',str(value).strip(),re.I)
    return order_number(int(match[1])) if match else value


def align_order_codes(db,actor='worker'):
    """Align source identifiers without rewriting historical chats or files."""
    counts={'sales':0,'orders':0,'alerts':0}
    for sale in db.scalars(select(m.Sale).where(m.Sale.reference.startswith(PREFIX))):
        code=canonical_order_number(sale.order_number)
        if code!=sale.order_number:sale.order_number=code;counts['sales']+=1
    cache=db.get(m.SystemSetting,'nova-shop-orders-v1')
    if cache:
        rows=[]
        for row in cache.value.get('orders',[]):
            code=order_number(row['id']) if 'id' in row else canonical_order_number(row.get('order_number'))
            if code!=row.get('order_number'):counts['orders']+=1
            rows.append({**row,'order_number':code})
        if counts['orders']:cache.value={**cache.value,'orders':rows}
    for alert in db.scalars(select(m.BusinessAlert).where(m.BusinessAlert.workspace_id=='primary',m.BusinessAlert.kind=='pending_orders')):
        rows=[{**row,'order_number':canonical_order_number(row['order_number'])} if 'order_number' in row else row for row in alert.evidence.get('rows',[])]
        if rows!=alert.evidence.get('rows',[]):alert.evidence={**alert.evidence,'rows':rows};counts['alerts']+=1
    if any(counts.values()):audit(db,actor,'shop.order_codes_aligned',KEY,counts)
    db.commit();return counts

def setting(db):return db.get(m.SystemSetting,KEY,populate_existing=True)
def enabled(db):
    row=setting(db)
    return bool(row and row.value.get('enabled') and row.value.get('api_key_ciphertext'))
def stamp(value):
    v=datetime.fromisoformat(str(value).replace('Z','+00:00'))
    if v.tzinfo is None:raise ValueError('Thời gian API thiếu múi giờ.')
    return v.astimezone(timezone.utc)
def integer(value,minimum=None):
    if isinstance(value,bool) or not isinstance(value,int) or (minimum is not None and value<minimum):raise ValueError('Số liệu API không hợp lệ.')
    return value


def reconcile_inventory(stocks,movements):
    # Nova creates products at zero and records opening stock in its ledger.
    # Imported historical batches may post opening restatements with newer IDs
    # than the orders they finance. IDs are pagination keys, not posting order.
    opening={'development_opening_stock'}
    restatements={'simulation_dataset_rebalance'}
    balances={integer(pid,1):0 for pid in stocks};totals=dict(balances)
    seen=set();events=[]
    for event in movements:
        eid=integer(event.get('id'),1);pid=integer(event.get('product_id'),1)
        if eid in seen:raise ValueError('Sổ kho trả chứng từ trùng; chưa thay dữ liệu.')
        seen.add(eid)
        if pid not in balances:raise ValueError('Biến động kho tham chiếu sản phẩm không tồn tại.')
        delta=integer(event.get('delta'));reason=event.get('reason')
        if not isinstance(reason,str) or not reason:raise ValueError('Chứng từ kho thiếu lý do hợp lệ.')
        at=stamp(event['updated_at']);totals[pid]+=delta
        stage=0 if reason in opening else 1 if reason in restatements else 2
        events.append((stage,at,eid,pid,delta,reason))
    for pid,stock in stocks.items():
        if totals[pid]!=integer(stock['stock'],0):
            raise ValueError(f'Sổ kho chưa khớp tổng tồn sản phẩm {pid}; chưa thay dữ liệu. Hãy kiểm tra chứng từ hoặc đồng bộ lại khi nguồn ổn định.')
    ledger=[]
    for stage,at,eid,pid,delta,reason in sorted(events,key=lambda e:(e[0],e[1],e[2])):
        before=balances[pid];after=before+delta
        if after<0:raise ValueError(f'Sổ kho tạo số dư âm tại chứng từ {eid} của sản phẩm {pid}; chưa thay dữ liệu.')
        balances[pid]=after
        ledger.append({'id':identity('movement',eid),'product_id':identity('product',pid),'reference':PREFIX+'movement:'+str(eid),
                       'before':before,'after':after,'reason':reason[:250],'created_at':at})
    if any(balances[pid]!=stock['stock'] for pid,stock in stocks.items()):raise ValueError('Số dư cuối sổ kho không khớp tồn nguồn.')
    return ledger,{'method':'restated_opening_then_event_time','products_checked':len(stocks),'events_checked':len(events),
                   'opening_documents':sum(e[0]==0 for e in events),'opening_restatements':sum(e[0]==1 for e in events),
                   'basis':'Số dư Trước/Sau được đối soát từ chứng từ đầu kỳ và điều chỉnh đầu kỳ, sau đó đến giao dịch theo thời gian. Thời gian hiển thị là thời gian chứng từ từ Nova; ID không phải thứ tự hạch toán.'}
def identity(kind,value):return str(uuid.uuid5(uuid.NAMESPACE_URL,BASE+'/'+kind+'/'+str(value)))
def public(db):
    row=setting(db);v=row.value if row else {}
    return {k:v[k] for k in ('enabled','last_sync','last_attempt','last_error','last_order_poll','last_order_poll_error','counts','periods','revision','backup','source_as_of','inventory_reconciliation') if k in v} | {'configured':bool(v.get('api_key_ciphertext')),'webhook_configured':bool(v.get('webhook_secret_ciphertext')),'webhook_path':'/api/connections/shop/webhook/orders','interval_seconds':10,'full_sync_interval_seconds':300,'source':'Nova Commerce API','inventory_write_scope_required':'inventory:write'}

class NovaClient:
    def __init__(self,key):
        self.deadline=time.monotonic()+settings.shop_sync_timeout_seconds
        self.client=httpx.Client(base_url=BASE,headers={'Authorization':'Bearer '+key},timeout=httpx.Timeout(15,connect=8),follow_redirects=False,trust_env=False)
    def __enter__(self):return self
    def __exit__(self,*args):self.client.close()
    def get(self,path,**params):
        remaining=self.deadline-time.monotonic()
        if remaining<=0:raise ValueError('Đồng bộ Nova quá thời gian cho phép; giữ dữ liệu lần trước.')
        try:
            with self.client.stream('GET',path,params=params,timeout=min(15,remaining)) as r:
                if r.status_code!=200:
                    msg={401:'API key Nova không hợp lệ hoặc đã bị thu hồi.',403:'API key thiếu quyền đọc dữ liệu.',429:'Nova đang giới hạn lượt gọi; dữ liệu cũ chưa bị thay đổi.'}.get(r.status_code,'Website Nova chưa phản hồi hợp lệ.')
                    raise ValueError(msg)
                raw=bytearray()
                for part in r.iter_bytes():
                    if time.monotonic()>self.deadline:raise ValueError('Đồng bộ Nova quá thời gian cho phép; giữ dữ liệu lần trước.')
                    raw.extend(part)
                    if len(raw)>8_000_000:raise ValueError('Phản hồi API vượt giới hạn dung lượng.')
                return json.loads(raw)
        except (httpx.HTTPError,json.JSONDecodeError):raise ValueError('Không kết nối được API Nova; dữ liệu đã đồng bộ vẫn được giữ.') from None
    def post(self,path,body):
        remaining=self.deadline-time.monotonic()
        if remaining<=0:raise ValueError('Cập nhật Nova quá thời gian cho phép; đề xuất vẫn chờ xử lý để thử lại an toàn.')
        try:
            response=self.client.post(path,json=body,timeout=min(15,remaining))
            if response.status_code not in (200,201):
                messages={401:'API key Nova không hợp lệ hoặc đã bị thu hồi.',403:'API key Nova chưa có quyền inventory:write. Hãy tạo key mới với scope đọc hiện có và inventory:write, rồi cập nhật kết nối APBWAS.',404:'Không tìm thấy sản phẩm trên Nova.',409:'Tồn kho Nova đã đổi sau khi tạo đề xuất, hoặc tham chiếu bị xung đột. Đồng bộ lại và tạo đề xuất mới.',429:'Nova đang giới hạn lượt gọi; yêu cầu vẫn chờ xử lý.'}
                raise ValueError(messages.get(response.status_code,'Nova chưa xác nhận được cập nhật tồn kho. Yêu cầu vẫn chờ xử lý.'))
            data=response.json()
            if not isinstance(data,dict) or data.get('ok') is not True:raise ValueError('Nova trả kết quả cập nhật không hợp lệ; yêu cầu vẫn chờ xử lý.')
            return data
        except (httpx.HTTPError,json.JSONDecodeError):raise ValueError('Không kết nối được API Nova; yêu cầu vẫn chờ xử lý để thử lại an toàn.') from None

    def adjust_inventory(self,*,sku,expected_stock,quantity,reference,reason):
        return self.post('/api/v1/integration/inventory/adjustments',{'sku':sku,'expected_stock':expected_stock,'quantity':quantity,'reference':reference,'reason':reason})
    def pages(self,path,**filters):
        result=[];ids=set();total=None
        for page in range(1,102):
            data=self.get('/api/v1/integration/'+path,page=page,page_size=100,**filters)
            count=integer(data['total'],0)
            if total is None:total=count
            if count!=total or total>10000:raise ValueError('Danh sách nguồn thay đổi hoặc quá lớn; hãy đồng bộ lại.')
            items=data['items']
            if not isinstance(items,list) or len(items)>100:raise ValueError('Phân trang API không hợp lệ.')
            for item in items:
                if item['id'] in ids:raise ValueError('API trả bản ghi trùng; chưa thay dữ liệu.')
                ids.add(item['id']);result.append(item)
            if len(result)==total:return result
            if not items or len(result)>total:raise ValueError('API trả thiếu trang dữ liệu.')
        raise ValueError('Vượt giới hạn số trang đồng bộ.')

def fetch_snapshot(key):
    with NovaClient(key) as api:
        company=api.get('/api/v1/integration/company')
        if company.get('currency')!='VND' or company.get('timezone')!='Asia/Ho_Chi_Minh':raise ValueError('Tiền tệ hoặc múi giờ nguồn chưa được hỗ trợ.')
        products=api.pages('products');inventory=api.pages('inventory');orders=api.pages('orders');movements=api.pages('inventory/movements')
        categories={r['id']:r['name'] for r in api.get('/api/v1/categories')}
        stocks={r['id']:r for r in inventory}
        if set(stocks)!={p['id'] for p in products}:raise ValueError('Sản phẩm và tồn kho chưa đồng nhất; thử đồng bộ lại.')
        skus=set();product_ids={p['id'] for p in products}
        for p in products:
            if not isinstance(p['sku'],str) or not 1<=len(p['sku'])<=30 or p['sku'] in skus:raise ValueError('SKU trùng hoặc vượt giới hạn APBWAS.')
            skus.add(p['sku']);integer(p['price'],0);integer(stocks[p['id']]['stock'],0)
            if p.get('stock') is not None and p['stock']!=stocks[p['id']]['stock']:raise ValueError('Tồn kho thay đổi trong lúc lấy dữ liệu; thử đồng bộ lại.')
            if len(p['name'])>120 or len(str(categories.get(p['category_id'],'Hàng hóa')))>80:raise ValueError('Tên hàng hoặc danh mục vượt giới hạn APBWAS.')
        months={m.now().astimezone(TZ).strftime('%Y-%m')};sales=[]
        created_months={}
        for o in orders:
            created=stamp(o['created_at']).astimezone(TZ).strftime('%Y-%m');months.add(created)
            created_months[created]=created_months.get(created,0)+1
            for sign,field in ((1,'recognized_at'),(-1,'returned_at')):
                if not o.get(field):continue
                date=stamp(o[field]);months.add(date.astimezone(TZ).strftime('%Y-%m'))
                for pos,l in enumerate(o['lines']):
                    if l['product_id'] not in product_ids:raise ValueError('Dòng đơn hàng tham chiếu sản phẩm không tồn tại.')
                    qty=integer(l['quantity'],1);price=integer(l['price'],0);discount=integer(l['discount'],0)
                    if discount>price:raise ValueError('Giảm giá vượt giá bán.')
                    if 'cost' not in l:raise ValueError('API key cần finance:read để đọc giá vốn.')
                    cost=l['cost']
                    if cost is not None:integer(cost,0)
                    sales.append({'id':identity('sale',f'{o["id"]}:{field}:{pos}'),'reference':PREFIX+f'{o["id"]}:{field}:{pos}','product_id':identity('product',l['product_id']),'date':date,'quantity':sign*qty,'revenue':sign*(price-discount)*qty,'unit_cost':cost,'order_number':order_number(o['id'])})
        # Include expense-only months between the first source order and now.
        first=min(months);cursor=datetime.strptime(first,'%Y-%m').replace(tzinfo=TZ)
        last=max(months)
        while cursor.strftime('%Y-%m')<=last:
            months.add(cursor.strftime('%Y-%m'));cursor=(cursor.replace(day=28)+timedelta(days=4)).replace(day=1)
            if len(months)>36:raise ValueError('Nguồn vượt 36 tháng; cần chia kỳ đồng bộ.')
        reports={}
        for month in sorted(months):
            r=api.get('/api/v1/integration/finance/summary',month=month)
            if r.get('currency')!='VND' or stamp(r['period']['start']).astimezone(TZ).strftime('%Y-%m')!=month:raise ValueError('Kỳ báo cáo API không khớp.')
            lines=[s for s in sales if s['date'].astimezone(TZ).strftime('%Y-%m')==month]
            total=sum(s['revenue'] for s in lines)
            cost=None if any(s['unit_cost'] is None for s in lines) else sum(s['quantity']*s['unit_cost'] for s in lines)
            expense=integer(r['recorded_expenses'],0)
            if total!=r['net_revenue'] or cost!=r['cogs'] or created_months.get(month,0)!=r['orders_count']:raise ValueError('Dữ liệu nguồn thay đổi hoặc chưa đối chiếu được doanh thu/giá vốn/số đơn; chưa thay dữ liệu.')
            if r['gross_profit']!=(None if cost is None else total-cost):raise ValueError('Lợi nhuận gộp API không khớp.')
            complete=r['completeness']['expenses_complete']
            if not isinstance(complete,bool):raise ValueError('Trạng thái chi phí không hợp lệ.')
            profit=None if cost is None or not complete else total-cost-expense
            if r['operating_result']!=profit:raise ValueError('Kết quả vận hành API không khớp.')
            reports[month]=r
        safe_orders=[{'id':o['id'],'order_number':order_number(o['id']),'date':stamp(o['created_at']).isoformat(),'status':o['status'],'payment_status':o.get('payment_status'),'total':integer(o['total'],0),'units':sum(integer(l['quantity'],1) for l in o['lines'])} for o in orders]
        ledger,reconciliation=reconcile_inventory(stocks,movements)
        return {'company':company,'products':products,'stocks':stocks,'categories':categories,'sales':sales,'movements':ledger,'inventory_reconciliation':reconciliation,'reports':reports,'order_count':len(orders),'orders':safe_orders,'orders_created_by_month':created_months}

def backup_business(db):
    from .config import settings
    path=Path(settings.upload_dir)/'backups'/('before-nova-api-'+uuid.uuid4().hex+'.json')
    path.parent.mkdir(parents=True,exist_ok=True)
    tables=(m.Product,m.Inventory,m.Sale,m.Expense,m.FinancePeriod,m.InventoryMovement)
    data={t.__tablename__:[{c.name:getattr(r,c.name) for c in t.__table__.columns} for r in db.scalars(select(t))] for t in tables}
    with path.open('x',encoding='utf-8') as f:
        json.dump(data,f,ensure_ascii=False,default=lambda v:v.isoformat() if isinstance(v,datetime) else str(v))
        f.flush();os.fsync(f.fileno())
    return str(path)

def retire_generated_knowledge(db,actor):
    manifest=db.get(m.SystemSetting,'nova-commerce-operational-v2')
    ids=set(manifest.value.get('document_ids',[])) if manifest else set()
    if not ids:return
    admin=db.scalar(select(m.User).where(m.User.role=='Admin',m.User.active.is_(True)).limit(1))
    if not admin:raise ValueError('Cần Admin hoạt động trước khi thay nguồn.')
    for a in db.scalars(select(m.Agent)):
        draft=db.get(m.AgentConfig,a.id)
        published=db.scalar(select(m.AgentVersion).where(m.AgentVersion.agent_id==a.id,m.AgentVersion.number==a.published_version)) if a.published_version else None
        if draft and ids.intersection(draft.config.get('knowledge_ids',[])):
            cfg=copy.deepcopy(draft.config);cfg['knowledge_ids']=[id for id in cfg['knowledge_ids'] if id not in ids];draft.config=cfg;draft.revision+=1
            snap={'name':a.name,'description':a.description,'avatar':a.avatar,'visibility':a.visibility,**cfg}
            db.add(m.AgentDraftRevision(agent_id=a.id,revision=draft.revision,snapshot=snap,created_by=admin.id))
        if published and ids.intersection(published.snapshot.get('knowledge_ids',[])):
            snap=copy.deepcopy(published.snapshot);snap['knowledge_ids']=[id for id in snap['knowledge_ids'] if id not in ids]
            number=(db.scalar(select(func.max(m.AgentVersion.number)).where(m.AgentVersion.agent_id==a.id)) or 0)+1
            db.add(m.AgentVersion(agent_id=a.id,number=number,draft_revision=published.draft_revision,snapshot=snap,created_by=admin.id));a.published_version=number
    db.execute(delete(m.AgentKnowledge).where(m.AgentKnowledge.document_id.in_(ids)))
    for t in (m.DocumentChunk,m.DocumentFile):db.execute(delete(t).where(t.document_id.in_(ids)))
    db.execute(delete(m.Job).where(m.Job.kind=='document',m.Job.resource.in_(ids)))
    for d in db.scalars(select(m.Document).where(m.Document.id.in_(ids))):d.status='archived';d.content='';d.chunks=0;d.path=None
    audit(db,actor,'shop.old_generated_knowledge_removed',KEY,{'documents':len(ids)})

def sync(db,actor='worker',replace=False):
    if db.bind.dialect.name!='postgresql':
        return _sync(db,actor,replace)
    # A dedicated transaction holds the guard across remote I/O and the
    # snapshot commit. API and background sync share the same lock.
    with db.bind.connect() as guard:
        with guard.begin():
            if not guard.scalar(text('SELECT pg_try_advisory_xact_lock(730021)')):
                raise ValueError('Nova đang đồng bộ. Vui lòng chờ lượt hiện tại hoàn tất.')
            return _sync(db,actor,replace)


def _sync(db,actor='worker',replace=False):
    if db.bind.dialect.name=='postgresql' and not db.scalar(text('SELECT pg_try_advisory_xact_lock(730042)')):raise ValueError('Một lượt đồng bộ đang chạy.')
    row=setting(db)
    if not row or not row.value.get('enabled'):raise ValueError('Chưa bật kết nối Nova Commerce.')
    value=dict(row.value);snapshot=fetch_snapshot(reveal(value['api_key_ciphertext']))
    foreign=db.scalar(select(func.count()).select_from(m.Product).where(~m.Product.id.in_([identity('product',p['id']) for p in snapshot['products']])))
    first=not value.get('last_sync')
    if first and (foreign or db.scalar(select(func.count()).select_from(m.Sale)) or db.scalar(select(func.count()).select_from(m.Expense))) and not replace:raise ValueError('Cần xác nhận thay dữ liệu cũ sau khi sao lưu.')
    if first:
        active=db.scalar(select(func.count()).select_from(m.Workflow).where(m.Workflow.status.in_(['queued','planning','running','waiting_approval'])))
        mail=db.scalar(select(func.count()).select_from(m.MailCampaign).where(m.MailCampaign.status.in_(['queued','sending'])))
        if active or mail:raise ValueError('Cần kết thúc workflow và lượt gửi email trước khi thay nguồn dữ liệu.')
        value['backup']=backup_business(db)
    # Serialize against local writers after remote I/O, following audit lock order.
    if db.bind.dialect.name=='postgresql':db.execute(text('SELECT pg_advisory_xact_lock(730019)'))
    if first:
        retire_generated_knowledge(db,actor)
        for table in (m.InventoryMovement,m.Sale,m.ProductImage,m.Inventory,m.Product,m.Expense,m.FinancePeriod):db.execute(delete(table))
        db.execute(delete(m.Report))
        # Prevent generated old reports being offered as the current company's data.
        for f in db.scalars(select(m.GeneratedFile).where(m.GeneratedFile.workspace_id=='primary')):
            if f.source.get('type') in ('finance','inventory','products'):f.source={**f.source,'superseded_source':True}
        for k in ('nova-commerce-operational-v2','nova-finance-sample-v1','nova-commerce-business-v1'):
            old=db.get(m.SystemSetting,k)
            if old:db.delete(old)
        db.flush()
    else:
        db.execute(delete(m.Sale).where(m.Sale.reference.startswith(PREFIX)))
        db.execute(delete(m.Expense).where(m.Expense.reference.startswith(PREFIX)))
        db.execute(delete(m.InventoryMovement).where(m.InventoryMovement.reference.startswith(PREFIX)))
    incoming=set()
    for p in snapshot['products']:
        pid=identity('product',p['id']);incoming.add(pid);rowp=db.get(m.Product,pid)
        if not rowp:rowp=m.Product(id=pid);db.add(rowp)
        rowp.sku=p['sku'];rowp.name=p['name'];rowp.category=snapshot['categories'].get(p['category_id'],'Hàng hóa');rowp.description=p.get('description','');rowp.price=p['price'];rowp.active=bool(p['active']);rowp.version=(rowp.version or 0)+1
        db.flush();stock=db.get(m.Inventory,pid)
        if not stock:stock=m.Inventory(product_id=pid,version=0);db.add(stock)
        stock.quantity=snapshot['stocks'][p['id']]['stock'];stock.threshold=5;stock.version+=1
    for p in db.scalars(select(m.Product)):
        if p.id not in incoming:p.active=False
    for item in snapshot['sales']:db.add(m.Sale(**item))
    admin=db.scalar(select(m.User).where(m.User.role=='Admin',m.User.active.is_(True)).limit(1))
    if snapshot.get('movements') and not admin:raise ValueError('Thiếu Admin để ghi nhận nguồn biến động kho.')
    for item in snapshot.get('movements',[]):db.add(m.InventoryMovement(**item,user_id=admin.id))
    for month,r in snapshot['reports'].items():
        period=db.get(m.FinancePeriod,month)
        if not period:period=m.FinancePeriod(month=month,version=0);db.add(period)
        period.expenses_confirmed=r['completeness']['expenses_complete'];period.version+=1
        if r['recorded_expenses']:
            db.add(m.Expense(id=identity('expense',month),reference=PREFIX+'expense:'+month,date=stamp(r['period']['start']),category='Chi phí từ website',amount=r['recorded_expenses'],note='Tổng hợp theo tháng từ API Nova; không phải chi tiết từng khoản.'))
    company=db.get(m.SystemSetting,'company')
    if company:company.value={**company.value,'name':snapshot['company']['name']}
    order_row=db.get(m.SystemSetting,'nova-shop-orders-v1')
    if not order_row:order_row=m.SystemSetting(key='nova-shop-orders-v1',value={});db.add(order_row)
    order_row.value={'orders':snapshot.get('orders',[]),'synced_at':m.now().isoformat()}
    value.update(last_sync=m.now().isoformat(),last_attempt=m.now().isoformat(),last_error='',counts={'products':len(incoming),'orders':snapshot['order_count'],'sale_events':len(snapshot['sales'])},periods={month:{'revenue':r['net_revenue'],'cost_of_goods':r['cogs'],'expenses':r['recorded_expenses'],'operating_profit':r['operating_result'],'complete':r['completeness']['complete'],'orders_created':r['orders_count']} for month,r in snapshot['reports'].items()},source_as_of=snapshot['company']['as_of'],images={identity('product',p['id']):p.get('image') for p in snapshot['products'] if p.get('image')})
    value['inventory_reconciliation']=snapshot.get('inventory_reconciliation',{})
    row.value=value;audit(db,actor,'shop.synchronized',KEY,{'counts':value['counts'],'source':BASE,'replaced':first,'inventory_reconciliation':value['inventory_reconciliation']});db.commit()
    return public(db)

class Connect(StrictModel):
    api_key:SecretStr=Field(min_length=10,max_length=500)
    replace_existing:bool=False

class WebhookSecret(StrictModel):
    secret:SecretStr=Field(min_length=32,max_length=500)

@router.get('')
def status(user=Depends(current_user),db=Depends(get_db)):
    require(db,user,'inventory.read')
    if user.workspace_id!='primary':raise HTTPException(403,'Kết nối chỉ thuộc workspace primary.')
    result=public(db)
    allowed=permissions(db,user)
    if 'settings.manage' not in allowed:result.pop('backup',None)
    if 'sales.read' not in allowed:result.pop('periods',None);result['counts']={k:v for k,v in result.get('counts',{}).items() if k=='products'}
    return result

@router.put('')
def connect(body:Connect,user=Depends(current_user),db=Depends(get_db)):
    require(db,user,'settings.manage')
    if user.workspace_id!='primary':raise HTTPException(403,'Kết nối chỉ thuộc workspace primary.')
    row=setting(db)
    if not row:row=m.SystemSetting(key=KEY,value={});db.add(row)
    row.value={**row.value,'enabled':True,'api_key_ciphertext':protect(body.api_key.get_secret_value().strip()),'revision':row.value.get('revision',0)+1}
    db.flush()
    try:return sync(db,user,replace=body.replace_existing)
    except (ValueError,KeyError,TypeError) as exc:
        db.rollback();raise HTTPException(422,str(exc) if isinstance(exc,ValueError) else 'API Nova chưa đúng cấu trúc dữ liệu; không thay dữ liệu cũ.') from None

@router.post('/sync')
def resync(user=Depends(current_user),db=Depends(get_db)):
    require(db,user,'settings.manage')
    if user.workspace_id!='primary':raise HTTPException(403,'Kết nối chỉ thuộc workspace primary.')
    try:return sync(db,user)
    except (ValueError,KeyError,TypeError) as exc:
        db.rollback();raise HTTPException(422,str(exc) if isinstance(exc,ValueError) else 'API Nova chưa đúng cấu trúc dữ liệu.') from None

@router.put('/webhook-secret')
def set_webhook_secret(body:WebhookSecret,user=Depends(current_user),db=Depends(get_db)):
    require(db,user,'settings.manage')
    if user.workspace_id!='primary':raise HTTPException(403,'Kết nối chỉ thuộc workspace primary.')
    row=setting(db)
    if not row or not enabled(db):raise HTTPException(409,'Hãy kết nối Nova Commerce trước.')
    row.value={**row.value,'webhook_secret_ciphertext':protect(body.secret.get_secret_value().strip()),'revision':row.value.get('revision',0)+1}
    audit(db,user,'shop.webhook_secret_updated',KEY);db.commit()
    return {'configured':True,'webhook_path':'/api/connections/shop/webhook/orders'}

@router.post('/webhook/orders')
async def receive_order_webhook(request:Request,db=Depends(get_db)):
    row=setting(db)
    if not row or not enabled(db) or not row.value.get('webhook_secret_ciphertext'):
        raise HTTPException(503,'Webhook Nova chưa được cấu hình trong APBWAS.')
    raw=await request.body()
    if len(raw)>65536:raise HTTPException(413,'Webhook vượt giới hạn dung lượng.')
    timestamp=request.headers.get('x-nova-timestamp','')
    event_id=request.headers.get('x-nova-event-id','').strip()
    signature=request.headers.get('x-nova-signature','').strip()
    try:sent_at=int(timestamp)
    except (TypeError,ValueError):raise HTTPException(401,'Thiếu thời gian/chữ ký webhook hợp lệ.') from None
    if abs(time.time()-sent_at)>300:raise HTTPException(401,'Webhook quá hạn.')
    secret=reveal(row.value['webhook_secret_ciphertext'])
    expected='sha256='+hmac.new(secret.encode(),timestamp.encode()+b'.'+raw,hashlib.sha256).hexdigest()
    if not hmac.compare_digest(expected,signature):raise HTTPException(401,'Chữ ký webhook không hợp lệ.')
    try:payload=json.loads(raw)
    except (json.JSONDecodeError,UnicodeDecodeError):raise HTTPException(400,'Nội dung webhook không phải JSON hợp lệ.') from None
    if not isinstance(payload,dict) or not event_id or len(event_id)>160 or payload.get('event_id')!=event_id:
        raise HTTPException(400,'Thiếu event_id hợp lệ.')
    if payload.get('event') not in ('order.created','order.updated','order.status_changed','order.revenue_recognized','order.refunded'):
        raise HTTPException(400,'Loại sự kiện webhook không được hỗ trợ.')
    try:order_id=integer(payload.get('order_id'),1)
    except (TypeError,ValueError):raise HTTPException(400,'order_id không hợp lệ.') from None
    processed=row.value.get('processed_webhook_ids',[])
    if event_id in processed:return {'accepted':True,'duplicate':True}
    try:
        count=sync_order_updates_if_due(db,row,force=True)
        from .business_alerts import evaluate
        evaluate(db,force=True)
    except Exception:
        raise HTTPException(503,'Chưa đồng bộ được đơn từ webhook; Nova hãy thử gửi lại.') from None
    row=setting(db);ids=(row.value.get('processed_webhook_ids',[])+[event_id])[-500:]
    row.value={**row.value,'processed_webhook_ids':ids}
    audit(db,'webhook','shop.order_webhook_received',KEY,{'event':payload['event'],'order_id':order_id,'updated_orders':count})
    db.commit()
    return {'accepted':True,'updated_orders':count}

def sync_if_due(db):
    row=setting(db)
    if not row or not row.value.get('enabled') or not row.value.get('last_sync'):return
    sync_order_updates_if_due(db,row)
    row=setting(db)
    if not row:return
    last=row.value.get('last_attempt',row.value['last_sync'])
    if (m.now()-stamp(last)).total_seconds()<300:return
    try:sync(db)
    except Exception:
        db.rollback();row=setting(db)
        if row:row.value={**row.value,'last_attempt':m.now().isoformat(),'last_error':'Đồng bộ chưa thành công. Kiểm tra API key và website; dữ liệu hiện tại là bản đồng bộ trước.'};db.commit()


def sync_order_updates_if_due(db,row=None,force=False):
    """Incrementally mirror changed orders so recognized sales appear promptly."""
    row=row or setting(db)
    if not row or not row.value.get('enabled') or not row.value.get('last_sync'):return 0
    now=m.now();value=dict(row.value)
    attempted=value.get('last_order_poll_attempt')
    if not force and attempted and (now-stamp(attempted)).total_seconds()<10:return 0
    cursor=value.get('last_order_poll') or value.get('last_sync')
    since=stamp(cursor)-timedelta(seconds=15)
    value['last_order_poll_attempt']=now.isoformat();row.value=value;db.commit()
    try:
        with NovaClient(reveal(value['api_key_ciphertext'])) as api:
            changed=api.pages('orders',updated_since=since.isoformat())
        if db.bind.dialect.name=='postgresql' and not db.scalar(text('SELECT pg_try_advisory_xact_lock(730042)')):
            raise ValueError('Đồng bộ đầy đủ đang chạy; đơn sẽ được thử lại ở lượt kế tiếp.')
        cache=db.get(m.SystemSetting,'nova-shop-orders-v1')
        existing={int(o['id']):o for o in (cache.value.get('orders',[]) if cache else []) if 'id' in o}
        product_ids=set(db.scalars(select(m.Product.id)))
        pending_sales=[]
        for order in changed:
            oid=integer(order['id'],1);code=order_number(oid)
            existing[oid]={'id':oid,'order_number':code,'date':stamp(order['created_at']).isoformat(),'status':order['status'],'payment_status':order.get('payment_status'),'total':integer(order['total'],0),'units':sum(integer(line['quantity'],1) for line in order['lines'])}
            for sign,field in ((1,'recognized_at'),(-1,'returned_at')):
                if not order.get(field):continue
                posted=stamp(order[field])
                for pos,line in enumerate(order['lines']):
                    product_id=identity('product',line['product_id'])
                    if product_id not in product_ids:raise ValueError('Đơn cập nhật tham chiếu sản phẩm chưa đồng bộ.')
                    qty=integer(line['quantity'],1);price=integer(line['price'],0);discount=integer(line['discount'],0)
                    if discount>price:raise ValueError('Giảm giá đơn cập nhật vượt giá bán.')
                    if 'cost' not in line:raise ValueError('API key cần finance:read để cập nhật sổ bán hàng.')
                    cost=line.get('cost')
                    if cost is not None:integer(cost,0)
                    pending_sales.append(m.Sale(id=identity('sale',f'{oid}:{field}:{pos}'),product_id=product_id,date=posted,quantity=sign*qty,revenue=sign*(price-discount)*qty,unit_cost=cost,order_number=code,reference=PREFIX+f'{oid}:{field}:{pos}'))
        for order in changed:
            oid=integer(order['id'],1)
            db.execute(delete(m.Sale).where(m.Sale.order_number==order_number(oid),m.Sale.reference.like(PREFIX+'%')))
        db.add_all(pending_sales)
        if cache:
            cache.value={**cache.value,'orders':list(existing.values()),'synced_at':now.isoformat()}
        elif changed:
            cache=m.SystemSetting(key='nova-shop-orders-v1',value={'orders':list(existing.values()),'synced_at':now.isoformat()});db.add(cache)
        value={**value,'last_order_poll':now.isoformat(),'last_order_poll_error':''}
        row=setting(db);row.value=value
        if changed:audit(db,'worker','shop.orders_incrementally_synchronized',KEY,{'orders':len(changed),'recognized_sale_events':len(pending_sales)})
        db.commit()
        return len(changed)
    except Exception:
        db.rollback();row=setting(db)
        if row:
            row.value={**row.value,'last_order_poll_attempt':now.isoformat(),'last_order_poll_error':'Chưa cập nhật được đơn mới từ Nova; sẽ tự thử lại.'}
            db.commit()
        if force:raise ValueError('Chưa đồng bộ được đơn từ Nova.') from None
        return 0

def block_local_write(db):
    if enabled(db):raise HTTPException(409,'Dữ liệu đang đồng bộ từ Nova Commerce. Hãy cập nhật trên website bán hàng rồi đồng bộ lại.')

def order_summary(db,args,fresh=False):
    row=db.get(m.SystemSetting,'nova-shop-orders-v1')
    if not row:raise ValueError('Chưa kết nối nguồn đơn hàng website.')
    query=(args.get('query') or '').lower().strip();month=args.get('month');today=m.now().astimezone(TZ).date()
    orders=[{**o,'order_number':order_number(o['id']) if 'id' in o else canonical_order_number(o.get('order_number'))} for o in row.value.get('orders',[])]
    read_at=row.value['synced_at']
    if fresh:
        config=setting(db)
        if not enabled(db):raise ValueError('Chưa bật kết nối đơn hàng website.')
        with NovaClient(reveal(config.value['api_key_ciphertext'])) as api:
            raw=api.pages('orders')
        orders=[{'id':o['id'],'order_number':order_number(o['id']),'date':stamp(o['created_at']).isoformat(),'status':o['status'],'payment_status':o.get('payment_status'),'total':integer(o['total'],0),'units':sum(integer(l['quantity'],1) for l in o['lines'])} for o in raw]
        read_at=m.now().isoformat()
    day=args.get('date') or (today.isoformat() if query=='today' else None)
    if day:
        requested=datetime.strptime(day,'%Y-%m-%d').date()
        orders=[o for o in orders if stamp(o['date']).astimezone(TZ).date()==requested]
    elif month:orders=[o for o in orders if stamp(o['date']).astimezone(TZ).strftime('%Y-%m')==month]
    status=args.get('order_status') or (query if query in ('unfinished','pending','confirmed','shipping','delivered','cancelled','returned') else None)
    if status=='unfinished':orders=[o for o in orders if o['status'] in ('pending','confirmed','shipping')]
    elif status:orders=[o for o in orders if o['status']==status]
    if query and query not in ('today','unfinished','pending','confirmed','shipping','delivered','cancelled','returned'):
        exact=re.fullmatch(r'#?(?:nova-|nc-?)0*(\d+)',query)
        if exact:
            orders=[o for o in orders if canonical_order_number(o['order_number'])==order_number(int(exact[1]))]
        else:
            orders=[o for o in orders if query in o['order_number'].lower()]
    counts={status:sum(o['status']==status for o in orders) for status in ('pending','confirmed','shipping','delivered','cancelled','returned')}
    orders.sort(key=lambda o:o['date'],reverse=True)
    return {'month':None if day else month,'date':day,'order_status':status,'as_of':read_at,'synced_at':read_at,'live_source':fresh,'created_order_count':len(orders),'rows':orders[:20],'truncated':len(orders)>20,'order_status_counts':counts,'basis':'Đếm đơn theo ngày tạo tại Asia/Ho_Chi_Minh. pending=chờ xác nhận; confirmed=đã xác nhận. Không có định danh khách hàng để đếm số người riêng biệt. Giá trị đơn không phải doanh thu ghi nhận.','source':'Nova Commerce API trực tiếp' if fresh else 'Nova Commerce API','summary':f"Có {len(orders)} đơn tạo trong phạm vi được hỏi, chưa có dữ liệu đếm số khách hàng riêng biệt. Giá trị đơn chưa phải doanh thu ghi nhận; nguồn website Nova Commerce, đọc lúc {read_at}."}
