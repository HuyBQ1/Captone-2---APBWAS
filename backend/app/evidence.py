"""Human-readable evidence from saved tool results, never invented by the model."""
from sqlalchemy import select
from sqlalchemy.orm import defer
from fastapi import HTTPException
from . import models as m
from .permissions import require
from .retrieval import allowed_scopes
from .tools import REGISTRY


def snapshot(db,tool,args,output):
    shop=db.get(m.SystemSetting,'nova-shop-connection-v1')
    mirrored=bool(shop and shop.value.get('enabled') and shop.value.get('last_sync'))
    business=tool in ('lookup_products','get_inventory_status','query_shop_orders','query_sales','compare_revenue_periods','query_declining_products','query_financial_summary','query_best_selling_products','generate_business_report') or args.get('source') in ('finance','comparison','inventory','products')
    return {'source':('Nova Commerce API trực tiếp' if output.get('live_source') else 'Nova Commerce API → CSDL APBWAS' if business and mirrored else 'CSDL APBWAS' if business else output.get('source') or 'Kết quả công cụ đã lưu'),
        'observed_at':output.get('as_of') or m.now().isoformat(),
        'synced_at':output.get('synced_at') or (shop.value.get('last_sync') if business and mirrored and not output.get('live_source') else None),
        'source_as_of':shop.value.get('source_as_of') if business and mirrored and not output.get('live_source') else None,
        'period':output.get('date') or output.get('month') or args.get('date') or args.get('month'),
        'period_start':output.get('start'),'period_end':output.get('end'),
        'timezone':'Asia/Ho_Chi_Minh','live_source':bool(output.get('live_source'))}


METRICS={
    'change_percent':('Biến động doanh thu','%','(Doanh thu kỳ này − doanh thu kỳ trước) / doanh thu kỳ trước × 100; không tính khi kỳ trước bằng 0.'),
    'revenue':('Doanh thu ghi nhận','VND','Tổng doanh thu các dòng bán trong kỳ, gồm điều chỉnh hoàn trả có trong nguồn.'),
    'total':('Tổng doanh thu','VND','Tổng doanh thu các danh mục trong kỳ.'),
    'previous_total':('Doanh thu kỳ trước','VND','Tổng doanh thu của kỳ đối chiếu.'),
    'created_order_count':('Đơn được tạo','đơn','Đếm đơn theo ngày tạo trong phạm vi lọc; không phải số khách hàng duy nhất.'),
    'order_count':('Đơn có mã','đơn','Đếm mã đơn khác nhau trên các dòng bán trong kỳ; không cộng số lượng sản phẩm. Để trống khi có dòng bán thiếu mã đơn.'),
    'sale_lines':('Dòng bán','dòng','Đếm số dòng giao dịch trong kỳ.'),
    'units_sold':('Sản phẩm bán','đơn vị','Tổng số lượng sản phẩm trên các dòng bán trong kỳ.'),
    'cost_of_goods':('Giá vốn','VND','Tổng số lượng × giá vốn đơn vị của từng dòng; để trống khi thiếu giá vốn.'),
    'gross_profit':('Lợi nhuận gộp','VND','Doanh thu − giá vốn.'),
    'expenses':('Chi phí ghi nhận','VND','Tổng chi phí trong kỳ.'),
    'operating_profit':('Lợi nhuận vận hành','VND','Lợi nhuận gộp − chi phí đã xác nhận; chưa phải lợi nhuận sau thuế.'),
    'average_order_value':('Giá trị đơn trung bình','VND','Doanh thu / số mã đơn khác nhau; không tính nếu thiếu mã đơn.'),
    'stock_units':('Tồn kho hiện tại','đơn vị','Tổng số lượng tồn kho hiện tại, không phải tồn kho cuối kỳ báo cáo.'),
    'low_stock':('SKU tồn thấp','SKU','Đếm SKU có tồn kho chạm ngưỡng theo kết quả công cụ.'),
    'out_of_stock':('SKU hết hàng','SKU','Đếm SKU có tồn kho bằng 0.'),
}
ROW_FIELDS=('sku','name','category','quantity','units_sold','threshold','revenue','previous_revenue','change_percent','order_number','date','status','units','total','price')


def build(db,user,wf):
    entries=[]
    for execution in db.scalars(select(m.ToolExecution).where(m.ToolExecution.workflow_id==wf.id).order_by(m.ToolExecution.position)):
        tool=execution.tool;args=execution.arguments or {};output=execution.output or {}
        if tool not in REGISTRY:continue
        require(db,user,REGISTRY[tool]['permission'])
        if tool=='query_financial_summary' or args.get('source')=='finance':require(db,user,'sales.read');require(db,user,'inventory.read')
        if args.get('source') in ('inventory','products'):require(db,user,'inventory.read')
        # Finance files already retain their original dataset metrics. Reuse
        # that snapshot rather than recalculating a report from today's DB.
        if tool in ('create_word_file','create_excel_file'):
            from .office_files import check_access
            for file in output.get('files',[]):
                artifact=db.scalar(select(m.GeneratedFile).options(defer(m.GeneratedFile.content)).where(m.GeneratedFile.id==file.get('id'),m.GeneratedFile.workflow_id==wf.id,m.GeneratedFile.workspace_id==user.workspace_id))
                if not artifact:continue
                check_access(db,user,artifact)
                if artifact.source.get('metrics'):
                    output={**artifact.source['metrics'],**output}
                    break
        sources=output.get('sources',[])
        for source in sources:
            doc=db.get(m.Document,source.get('document_id'))
            if not doc or doc.workspace_id!=user.workspace_id or doc.scope not in allowed_scopes(user):raise HTTPException(403,'Nguồn tài liệu không còn được cấp quyền.')
        meta=output.get('_provenance')
        if not meta:
            meta={'source':output.get('source') or 'Kết quả công cụ đã lưu','observed_at':execution.created_at.isoformat(),
                  'synced_at':output.get('synced_at'),'period':output.get('date') or output.get('month') or args.get('date') or args.get('month'),
                  'timezone':'Asia/Ho_Chi_Minh','historical':True}
        metrics=[{'key':key,'label':label,'value':output[key],'unit':unit,'formula':formula}
                 for key,(label,unit,formula) in METRICS.items() if key in output and (output[key] is None or isinstance(output[key],(int,float)) and not isinstance(output[key],bool))]
        rows=output.get('rows') or output.get('products') or []
        display_rows=rows if tool=='query_best_selling_products' else rows[:20]
        safe_rows=[{k:row[k] for k in ROW_FIELDS if k in row and isinstance(row[k],(str,int,float,type(None)))} for row in display_rows if isinstance(row,dict)]
        safe_rows=[row for row in safe_rows if row]
        if not metrics and not safe_rows and not sources:continue
        entries.append({'id':execution.id,'label':REGISTRY[tool]['label'],'provenance':meta,'metrics':metrics,'rows':safe_rows,
            'sources':[{'document_id':s['document_id'],'chunk_id':s.get('chunk_id'),'name':s.get('name','Tài liệu'),'page':s.get('page')} for s in sources],
            'truncated':bool(output.get('truncated') or len(rows)>20),'basis':output.get('basis'),
            'filters':{k:v for k,v in args.items() if k in ('query','month','comparison_month','end_month','comparison_end_month','date','order_status','source') and v is not None}})
    return {'workflow_id':wf.id,'entries':entries,'note':'Số liệu và nguồn dưới đây lấy từ kết quả công cụ của lượt chạy này. Không truy vấn lại dữ liệu hiện tại để thay thế kết quả cũ.'}
