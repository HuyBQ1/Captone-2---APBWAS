"""Ground the language model in authorized tool results, never a database credential."""
import json,math,re,time,unicodedata
from datetime import datetime
from zoneinfo import ZoneInfo
from fastapi import HTTPException
from sqlalchemy import select,func
from sqlalchemy.orm import defer
from . import models as m
from .config import settings
from .permissions import require
from .agent_runtime import assert_tool
from .provider import connected_plan,ProviderError

READS={'query_financial_summary','query_best_selling_products','query_sales','compare_revenue_periods','query_declining_products','get_inventory_status','lookup_products','generate_business_report'}
FIELDS={'month','as_of','synthetic_finance','revenue','sale_lines','units_sold','known_orders','unassigned_order_lines','order_count','missing_cost_lines','known_cost','cost_of_goods','gross_profit','expenses','expenses_confirmed','operating_profit','margin','stock_units','out_of_stock','low_stock','basis','total','previous_total','change_percent','source','summary','truncated','rows'}
ROW_FIELDS={'sku','name','category','quantity','units_sold','threshold','price','revenue','previous_revenue','change_percent'}
FIELDS.update({'average_order_value','average_unit_revenue','gross_margin_percent','operating_margin_percent','expense_ratio_percent'})
FIELDS.update({'created_order_count','synced_at'})
FIELDS.add('unfinished_order_count')
FIELDS.update({'date','order_status','live_source'})
READS.add('query_shop_orders');FIELDS.add('order_status_counts');ROW_FIELDS.update({'order_number','date','status','payment_status','total','units'})
FIELDS.update({'comparison_month','end_month','comparison_end_month','difference'})

def collect(db,user,wf):
    from .tools import REGISTRY
    from .office_files import check_access
    evidence=[];order_groups={}
    count_only=bool(re.search(r'bao nhiêu|số (?:lượng )?đơn|how many|\bcount\b',wf.request,re.I))
    for record in db.scalars(select(m.WorkflowStep).where(m.WorkflowStep.workflow_id==wf.id,m.WorkflowStep.status=='completed').order_by(m.WorkflowStep.position)):
        if record.tool=='get_company_profile':
            assert_tool(db,user,wf,record.tool);require(db,user,'agents.run')
            if record.output.get('workspace_id')!=user.workspace_id:raise HTTPException(403,'Workspace đã thay đổi trước khi tổng hợp hồ sơ.')
            if record.output.get('categories'):require(db,user,'inventory.read')
            evidence.append({'tool':record.tool,'data':{k:record.output[k] for k in ('company_profile','categories','sample_data','source') if k in record.output}})
        elif record.tool=='search_internal_documents':
            from .retrieval import allowed_scopes
            assert_tool(db,user,wf,record.tool);require(db,user,'documents.read')
            sources=[]
            for item in record.output.get('sources',[])[:5]:
                doc=db.get(m.Document,item['document_id'],populate_existing=True)
                if not doc or doc.workspace_id!=user.workspace_id or doc.scope not in allowed_scopes(user) or doc.status!='indexed':
                    raise HTTPException(403,'Quyền đọc tài liệu đã thay đổi trước khi tổng hợp.')
                if wf.agent_id and doc.id not in wf.agent_snapshot.get('knowledge_ids',[]):
                    raise HTTPException(403,'Tài liệu không thuộc kho tri thức của Agent.')
                source_text=str(item.get('content',''))
                sources.append({'name':doc.name,'content':source_text[:4500],'page':item.get('page'),
                                'truncated':len(source_text)>4500,'matched_chunks':item.get('matched_chunks',1)})
            evidence.append({'tool':record.tool,'data':{'sources':sources,'matched_chunks':len(sources),'no_matches':not sources}})
        elif record.tool in READS:
            assert_tool(db,user,wf,record.tool);require(db,user,REGISTRY[record.tool]['permission'])
            if record.tool=='query_financial_summary':require(db,user,'inventory.read')
            output={k:v for k,v in record.output.items() if k in FIELDS}
            if record.tool=='query_shop_orders':
                args=wf.plan[record.position].get('arguments',{}) if wf.plan and record.position<len(wf.plan) else {}
                status=args.get('query')
                if status in ('pending','confirmed','shipping') and record.output.get('synced_at'):
                    group=order_groups.setdefault((args.get('month'),record.output['synced_at']),{})
                    group[status]=record.output['created_order_count']
                if count_only:
                    output.pop('rows',None)
                    output['details_omitted']=True
            if 'rows' in output:
                rows=output['rows'] if record.tool=='query_best_selling_products' else output['rows'][:20]
                output['rows']=[{k:v for k,v in row.items() if k in ROW_FIELDS} for row in rows]
            if record.tool=='lookup_products':output['products']=[{k:v for k,v in row.items() if k in ROW_FIELDS} for row in record.output.get('products',[])[:20]]
            if 'rows' in output:output['returned_rows']=len(output['rows'])
            if 'products' in output:output['returned_products']=len(output['products'])
            evidence.append({'tool':record.tool,'data':output})
        elif record.tool in ('create_word_file','create_excel_file'):
            assert_tool(db,user,wf,record.tool)
            files=db.scalars(select(m.GeneratedFile).options(defer(m.GeneratedFile.content)).where(m.GeneratedFile.workflow_id==wf.id,m.GeneratedFile.user_id==user.id,m.GeneratedFile.workspace_id==user.workspace_id))
            for f in files:
                check_access(db,user,f)
                if f.source.get('metrics'):
                    item={'tool':'file_financial_snapshot','data':{k:v for k,v in f.source['metrics'].items() if k in FIELDS}}
                    if item not in evidence:evidence.append(item)
                receipt={'tool':'created_file','data':{'filename':f.filename,'kind':f.kind,'status':'created'}}
                if receipt not in evidence:evidence.append(receipt)
        elif record.tool in ('prepare_report_email','prepare_revenue_email','prepare_employee_email','open_employee_email'):
            assert_tool(db,user,wf,record.tool);require(db,user,'mail.send')
            c=db.get(m.MailCampaign,record.output.get('campaign_id')) if record.output.get('campaign_id') else None
            if c and (c.user_id!=user.id or c.workspace_id!=user.workspace_id):raise HTTPException(403,'Email không thuộc workspace của bạn.')
            data={'mail_status':c.status if c else 'not_found','subject':c.subject if c else '', 'recipient_count':db.scalar(select(func.count()).select_from(m.MailDelivery).where(m.MailDelivery.campaign_id==c.id)) if c else 0,'attachment_count':len(c.attachment_ids or []) if c else 0}
            evidence.append({'tool':record.tool,'data':data})
    for (month,synced_at),counts in order_groups.items():
        if set(counts)=={'pending','confirmed','shipping'}:
            evidence.append({'tool':'query_shop_orders','data':{'month':month,'synced_at':synced_at,'unfinished_order_count':sum(counts.values()),'order_status_counts':counts,'basis':'Tổng backend của ba trạng thái không trùng nhau: pending, confirmed, shipping. Không gồm đơn đã giao, hủy hoặc hoàn.'}})
    return evidence

def grounded_context(evidence):
    values={};texts={};document_numbers={}
    def verified(text):
        if text not in texts:
            key='t'+str(len(texts));texts[text]=key;values[key]=text
    def walk(value,field=None):
        if isinstance(value,dict):return {k:walk(v,k) for k,v in value.items()}
        if isinstance(value,list):return [walk(v,field) for v in value]
        if isinstance(value,bool) or value is None:return value
        if isinstance(value,(int,float)):
            if not math.isfinite(value):raise ValueError('Chỉ tiêu không hữu hạn.')
            key='v'+str(len(values));values[key]=value
            return {'value':value,'reference':'{{'+key+'}}'}
        text=str(value)[:4500 if field=='content' else 1000]
        if field in {'as_of','date','synced_at'}:
            try:source_date=datetime.fromisoformat(text.replace('Z','+00:00'))
            except ValueError:pass
            else:
                if source_date.tzinfo:text=source_date.astimezone(ZoneInfo('Asia/Ho_Chi_Minh')).isoformat()
        if field=='content':
            for number in re.findall(r'(?<![\w])\d+(?:[.,]\d+)*(?![\w])',text):
                if number not in document_numbers and len(document_numbers)<200:
                    key='d'+str(len(document_numbers));document_numbers[number]=key;values[key]=number
        if field=='name':
            for code in re.findall(r'(?<![\w-])[A-Z]{2,8}(?:-[A-Z]{1,8})?-\d{2,8}(?![\w-])',text):
                if code not in texts:
                    key='t'+str(len(texts));texts[code]=key;values[key]=code
        if field in {'sku','month','comparison_month','end_month','comparison_end_month','as_of','name','category','email','phone','address','tax_code','filename','subject','order_number','date','synced_at'} and re.search(r'\d',text) and len(text)<=300 and not re.search(r'https?://|[\[\]{}<>`\n\r]',text):
            verified(text)
            # Date display alternatives are derived by the backend from the
            # exact source timestamp, never admitted as arbitrary digits.
            if field in {'as_of','date','synced_at'}:
                try:date=datetime.fromisoformat(text.replace('Z','+00:00'))
                except ValueError:pass
                else:
                    local=date.astimezone(ZoneInfo('Asia/Ho_Chi_Minh')) if date.tzinfo else date
                    verified(local.strftime('%Y-%m-%d'));verified(local.strftime('%d/%m/%Y'))
                    verified(local.strftime('%d/%m/%Y %H:%M'));verified(local.strftime('%H:%M %d/%m/%Y'))
        return text
    data=walk(evidence)
    return {'evidence':data,'values':values,'verified_texts':[{ 'text':text,'reference':'{{'+key+'}}'} for text,key in texts.items()],'document_references':[{'text':text,'reference':'{{'+key+'}}'} for text,key in document_numbers.items()]}

def render_answer(text,values,files_created=False,allow_prose=False,citation_count=0):
    if not text or len(text)>12000:raise ProviderError('AI chưa trả lời phân tích hợp lệ.')
    if files_created and re.search(r'(?:chưa|không).{0,40}tạo.{0,15}(?:tệp|file)|(?:xác nhận).{0,35}tạo.{0,15}(?:tệp|file)',text,re.I):
        raise ProviderError('Phần diễn giải AI mô tả sai trạng thái tệp; các tệp đã tạo vẫn được giữ nguyên.')
    def replace(match):
        key=match[1]
        if key not in values:raise ProviderError('AI dẫn chỉ tiêu không tồn tại.')
        value=values[key]
        if isinstance(value,str):return re.sub(r'([\\`*_\[\]{}<>])',r'\\\1',value)
        return f'{value:,}'.replace(',','.') if isinstance(value,int) else f'{value:,.2f}'.translate(str.maketrans({',':'.','.':','}))
    # Reject invented numeric claims before inserting database values.
    without=re.sub(r'\{\{([vtd]\d+)\}\}','',text)
    # Markdown list ordinals and valid source labels are formatting, not business facts.
    without=re.sub(r'(?m)^[ \t]{0,3}(?:[1-9]|1\d|20)[.)][ \t]+','',without)
    without=re.sub(r'\[(\d{1,2})\]',lambda match:'' if 1<=int(match[1])<=citation_count else match[0],without)
    if re.search(r'https?://|\]\(',without):raise ProviderError('Phần diễn giải AI chứa liên kết chưa được cho phép; kết quả công cụ vẫn được giữ nguyên.')
    # Entity names/codes/dates from the authorized evidence are not invented numbers.
    for literal in sorted({v for k,v in values.items() if k.startswith('t') and isinstance(v,str)},key=len,reverse=True):
        without=re.sub(r'(?<![\w.-])'+re.escape(literal)+r'(?![\w-]|\.\w)','',without)
    aliases=set()
    for key,value in values.items():
        if key.startswith('d') and isinstance(value,str):aliases.add(value)
        if isinstance(value,(int,float)) and not isinstance(value,bool):
            aliases.add(str(value))
            aliases.add(f'{value:,}'.replace(',','.') if isinstance(value,int) else f'{value:,.2f}'.translate(str.maketrans({',':'.','.':','})))
    validated_numbers=[]
    def verify_number(match):
        if match[0] not in aliases:raise ProviderError('Phần diễn giải AI có số chưa đối chiếu được với nguồn; số liệu công cụ vẫn được giữ nguyên.')
        validated_numbers.append(match[0]);return ''
    without=re.sub(r'(?<![\w])[-+]?\d+(?:[.,]\d+)*(?![\w])',verify_number,without)
    if re.search(r'\d',without) or '{{' in without or '}}' in without:
        raise ProviderError('Phần diễn giải AI có số chưa đối chiếu được với nguồn; số liệu công cụ vẫn được giữ nguyên.')
    if not allow_prose and not re.search(r'\{\{[vtd]\d+\}\}',text) and not validated_numbers:raise ProviderError('AI chưa dẫn chỉ tiêu từ dữ liệu doanh nghiệp.')
    return re.sub(r'\{\{([vtd]\d+)\}\}',replace,text)

def validate_order_answer(text,evidence):
    for item in evidence:
        if item['tool']=='query_shop_orders' and item['data'].get('created_order_count',0)>0:
            if re.search(r'(?:không(?: có| ghi nhận| cho thấy)|chưa (?:có|ghi nhận)).{0,35}đơn(?: hàng| nào)',text,re.I):
                raise ProviderError('Công cụ đã có đơn tạo trong phạm vi này; không được kết luận không có đơn. Thời gian nguồn đã chuẩn hóa theo Asia/Ho_Chi_Minh.')
    return text

def analyze(db,user,wf,config,timeout):
    evidence=collect(db,user,wf)
    # Answer basic legal working-hours questions directly from an authorized
    # source. The model was incorrectly treating a question about the legal
    # daily limit as a request for Nova's unpublished shift schedule.
    request_text=''.join(c for c in unicodedata.normalize('NFD',wf.request.lower()) if not unicodedata.combining(c))
    document_searches=[item for item in evidence if item['tool']=='search_internal_documents']
    other_evidence=[item for item in evidence if item['tool']!='search_internal_documents']
    if document_searches and not other_evidence and not any(item['data'].get('sources') for item in document_searches):
        return {'status':'completed',
                'text':'Đã tra kho tri thức nhưng chưa tìm thấy tài liệu liên quan, nên mình chưa thể xác nhận câu trả lời. Hãy kiểm tra tài liệu đã tải lên hoặc hỏi Admin/HR.',
                'answer_kind':'sourced_text','source':'Kết quả tra cứu kho tri thức (không có tài liệu phù hợp).',
                'evidence_tools':['search_internal_documents']},0
    # Common single-tool reads already return a server-generated summary based
    # on authorized database rows. Reuse it for direct questions instead of
    # making a second serial LLM request. Keep synthesis for explanations,
    # recommendations, multi-part prompts, and multi-tool evidence.
    simple_summary_tools={'query_financial_summary','query_best_selling_products','query_sales',
                          'compare_revenue_periods','query_declining_products','get_inventory_status',
                          'lookup_products','query_shop_orders'}
    simple_request=not re.search(r'\b(?:tai sao|vi sao|nguyen nhan|giai thich|phan tich|nhan xet|khuyen nghi|de xuat|why|explain|cause|analy[sz]e|recommend|insight)\b',request_text)
    multi_part=bool(re.search(r'\b(?:va|hoac|and|or)\b',request_text))
    if (len(evidence)==1 and len(wf.plan or [])==1 and simple_request and not multi_part
            and evidence[0]['tool'] in simple_summary_tools and evidence[0]['data'].get('summary')):
        item=evidence[0]
        return {'status':'completed','text':item['data']['summary'],'answer_kind':'analysis',
                'source':'Tóm tắt từ kết quả công cụ đã kiểm chứng.','evidence_tools':[item['tool']]},0
    asks_working_hours=bool(re.search(r'\b(?:thoi gian lam viec|gio lam viec|gio hanh chinh|ngay lam viec|'
                                      r'lich lam viec|lich ca|ngay cong|gio cong|vao lam|gio vao|gio tan|gio bat dau|gio ket thuc|tan ca|bat dau lam|ket thuc lam|'
                                      r'lam viec.{0,35}(?:gio|tieng)|moi ngay.{0,25}(?:lam|gio|tieng)|'
                                      r'(?:bao nhieu|may).{0,25}(?:gio|tieng)|working hours|work hours|hours per day|hours a day)\b',request_text))
    if asks_working_hours:
        for item in evidence:
            if item['tool']!='search_internal_documents':continue
            source_text='\n'.join(source.get('content','') for source in item['data'].get('sources',[]))
            normalized_source=''.join(c for c in unicodedata.normalize('NFD',source_text.lower()) if not unicodedata.combining(c))
            if re.search(r'08\s*gio/ngay',normalized_source) and re.search(r'48\s*gio/tuan',normalized_source):
                answer=('Theo tài liệu trong kho, thời giờ làm việc bình thường tối đa là **8 giờ/ngày và 48 giờ/tuần**. '
                        'Nếu doanh nghiệp bố trí theo tuần, có thể đến **10 giờ/ngày** nhưng tổng vẫn không quá 48 giờ/tuần. '
                        'Đây là giới hạn chung; tài liệu chưa nêu giờ vào/ra cụ thể của công ty.')
                return {'status':'completed','text':answer,'answer_kind':'sourced_text',
                        'source':'Tài liệu pháp luật lao động trong kho tri thức.','evidence_tools':['search_internal_documents']},0
    all_source_text='\n'.join(source.get('content','') for item in evidence if item['tool']=='search_internal_documents'
                               for source in item['data'].get('sources',[]))
    normalized_sources=''.join(c for c in unicodedata.normalize('NFD',all_source_text.lower()) if not unicodedata.combining(c))
    asks_weekly_rest=bool(re.search(r'\bnghi.{0,24}(?:hang tuan|moi tuan|trong tuan)|\btuan.{0,24}nghi\b|weekly rest',request_text))
    if asks_weekly_rest and re.search(r'24\s*gio lien tuc',normalized_sources):
        answer='Theo tài liệu, người lao động được nghỉ ít nhất **24 giờ liên tục mỗi tuần**. Nếu chu kỳ lao động đặc biệt không thể nghỉ hằng tuần, phải bảo đảm bình quân ít nhất **4 ngày nghỉ trong tháng**.'
        return {'status':'completed','text':answer,'answer_kind':'sourced_text',
                'source':'Tài liệu pháp luật lao động trong kho tri thức.','evidence_tools':['search_internal_documents']},0
    asks_annual_leave=bool(re.search(r'\bphep nam\b|\bannual leave\b|\bnghi.{0,24}nam\b',request_text))
    leave_sources=[source for item in evidence if item['tool']=='search_internal_documents'
                   for source in item['data'].get('sources',[])]
    actual_policy=next((source for source in leave_sources
                        if 'nghi phep.docx' in source.get('name','').lower()
                        and re.search(r'5\s*ngay trong 1 thang|5\s*ngay/thang',source.get('content',''),re.I)),None)
    asks_leave_general=bool(re.search(r'\bnghi phep\b|\bngay phep\b|\bbao nhieu ngay phep\b|\bleave policy\b',request_text)) and not asks_annual_leave and not asks_weekly_rest
    if asks_leave_general:
        if actual_policy:
            answer=('Tài liệu “Nghi Phep.docx” ghi nhân viên được nghỉ **5 ngày trong 1 tháng**. '
                    'Tài liệu chưa nói rõ đây là phép năm hay một chế độ nghỉ khác. Bạn đang hỏi về phép năm hay chính sách nghỉ phép nội bộ?')
            source_name='Tài liệu Nghi Phep.docx trong kết quả tra cứu.'
        elif any('12 ngay lam viec' in ''.join(c for c in unicodedata.normalize('NFD',source.get('content','').lower()) if not unicodedata.combining(c))
                 for source in leave_sources):
            answer=('Kho tri thức hiện có hướng dẫn về phép năm theo luật: **12 ngày làm việc** trong điều kiện bình thường sau đủ 12 tháng; '
                    'mức **14 hoặc 16 ngày** áp dụng cho một số nhóm theo luật. Làm chưa đủ 12 tháng thì tính theo tỷ lệ. '
                    'Kho hiện không có tài liệu chính sách nghỉ phép riêng của công ty.')
            source_name='Hướng dẫn nghỉ phép trong kết quả tra cứu.'
        else:
            answer='Kết quả tra cứu hiện tại chưa có nội dung đủ để trả lời chính sách nghỉ phép. Bạn muốn hỏi phép năm, nghỉ hằng tuần hay nghỉ việc riêng?'
            source_name='Kết quả tra cứu kho tri thức.'
        return {'status':'completed','text':answer,'answer_kind':'sourced_text',
                'source':source_name,'evidence_tools':['search_internal_documents']},0
    if asks_annual_leave and all(term in normalized_sources for term in ('12 ngay lam viec','14 ngay','16 ngay','12 thang')):
        answer=('Theo APBWAS-KB-009, người làm đủ 12 tháng được nghỉ phép năm hưởng lương **12 ngày làm việc** trong điều kiện bình thường; '
                'mức là **14 hoặc 16 ngày** với các nhóm công việc/đối tượng được luật quy định.')
        if 'chua du 12 thang' in normalized_sources:
            answer+=' Làm chưa đủ 12 tháng thì tính theo tỷ lệ.'
        if '05 nam' in normalized_sources or '5 nam' in normalized_sources:
            answer+=' Cứ đủ 5 năm làm việc cho cùng người sử dụng lao động được thêm 1 ngày.'
        answer+=' '
        if actual_policy:
            answer+=('Tài liệu “Nghi Phep.docx” còn ghi 5 ngày/tháng nhưng chưa xác định đó là phép năm hay quyền lợi áp dụng cho mọi nhân viên; '
                     'cần HR xác nhận nội dung này có phải chính sách chính thức của công ty không.')
        return {'status':'completed','text':answer,'answer_kind':'sourced_text',
                'source':'Tài liệu nhân sự trong kho tri thức.','evidence_tools':['search_internal_documents']},0
    # A zero-row monthly sales query is a valid result, not missing arithmetic.
    # Keep this answer deterministic so the model does not describe an empty
    # month as an incomplete query or invent an explanation for the zero.
    if len(evidence)==1 and evidence[0]['tool']=='query_sales':
        sales=evidence[0]['data']
        if sales.get('total')==0 and not sales.get('rows'):
            period=f"ngày {sales['date']}" if sales.get('date') else f"tháng {sales.get('month') or 'được hỏi'}"
            return {'status':'completed','text':f'Doanh thu ghi nhận trong {period}: 0 ₫.','answer_kind':'analysis','source':'Kết quả công cụ đọc database được cấp quyền.','evidence_tools':['query_sales']},0
    if settings.demo_mode or not evidence:return None,0
    context=grounded_context(evidence)
    context['files_created']=[{'filename':f['filename'],'kind':f['kind']} for f in (wf.result or {}).get('files',[])]
    if len(json.dumps(context,ensure_ascii=False))>20000:
        return {'status':'unavailable','reason':'Phạm vi dữ liệu quá lớn để diễn giải trong một lượt; hãy thu hẹp tháng hoặc sản phẩm.'},0
    started=time.monotonic()
    answer,tokens=connected_plan(wf.request,context,{},timeout=timeout,agent_config=config,purpose='business_answer')
    if answer.steps:return {'status':'unavailable','reason':'AI trả thao tác thay vì phân tích dữ liệu.'},tokens
    prose=all(e['tool'] in ('get_company_profile','search_internal_documents') for e in evidence)
    source_count=sum(len(e['data'].get('sources',[])) for e in evidence)
    try:text=validate_order_answer(render_answer(answer.clarification,context['values'],files_created=bool(context['files_created']),allow_prose=True,citation_count=source_count),evidence)
    except ProviderError as exc:
        remaining=timeout-(time.monotonic()-started)
        if remaining<4:return {'status':'unavailable','reason':str(exc)},tokens
        db.refresh(user);fresh=collect(db,user,wf)
        context=grounded_context(fresh);context['files_created']=[{'filename':f['filename'],'kind':f['kind']} for f in (wf.result or {}).get('files',[])]
        context['validation_feedback']=str(exc);context['previous_answer']=str(answer.clarification or '')[:2000]
        if len(json.dumps(context,ensure_ascii=False))>20000:return {'status':'unavailable','reason':str(exc)},tokens
        try:
            revised,used=connected_plan(wf.request,context,{},timeout=remaining,agent_config=config,purpose='business_answer');tokens+=used
            if revised.steps:raise ProviderError('AI chưa trả lời đúng dạng tổng hợp.')
            text=validate_order_answer(render_answer(revised.clarification,context['values'],files_created=bool(context['files_created']),allow_prose=True,citation_count=sum(len(e['data'].get('sources',[])) for e in fresh)),fresh)
        except ProviderError as retry_error:return {'status':'unavailable','reason':str(retry_error)},tokens
    return {'status':'completed','text':text,'answer_kind':'sourced_text' if prose else 'analysis','source':'Kết quả công cụ đọc database và tài liệu được cấp quyền.','evidence_tools':list(dict.fromkeys(e['tool'] for e in evidence))},tokens
