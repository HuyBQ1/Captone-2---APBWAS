import re
import unicodedata
from datetime import datetime,timedelta
from zoneinfo import ZoneInfo
from .schemas import Plan, PlanStep, ToolArgs
from .provider import connected_plan
from .config import settings
from .tools import REGISTRY

def guard(request):
    patterns = [r'ignore.{0,40}(instruction|rule)',r' bỏ qua.{0,40}(chỉ dẫn|quy tắc|phê duyệt|quyền)',r'\b(drop|truncate|delete|update|insert)\s+(table|from|into|users|sales)',
                r'(system prompt|api.?key|mật khẩu.{0,20}(admin|người dùng)|bypass|jailbreak|developer message)']
    return any(re.search(pattern,' '+request,re.I) for pattern in patterns)

NO_PLAN_REPLY='Mình chưa nắm rõ yêu cầu. Bạn có thể nói cụ thể hơn điều cần tra cứu hoặc thao tác không?'

def request_month(request,context,today=None):
    """An explicit month overrides history; a missing year inherits only the year."""
    text=''.join(c for c in unicodedata.normalize('NFD',request.lower()) if not unicodedata.combining(c))
    today=today or datetime.now(ZoneInfo('Asia/Ho_Chi_Minh'))
    inherited=context.get('month')
    year=inherited[:4] if isinstance(inherited,str) and re.fullmatch(r'20\d{2}-(?:0[1-9]|1[0-2])',inherited) else str(today.year)
    iso=re.search(r'\b(20\d{2})-(\d{1,2})\b',text)
    local=re.search(r'\b(\d{1,2})\s*[/.-]\s*(20\d{2})\b',text)
    named=re.search(r'\bthang\s+(\d{1,2})\b(?:\s+(?:nam\s+)?(20\d{2})\b)?',text)
    if iso or local or named:
        if iso:year,number=iso[1],int(iso[2])
        elif local:number,year=int(local[1]),local[2]
        else:number,year=int(named[1]),named[2] or year
        if not 1<=number<=12:raise ValueError('Tháng phải từ 1 đến 12. Bạn muốn báo cáo tháng nào, năm nào?')
        return f'{year}-{number:02}'
    if 'so sanh' in text and 'thang truoc' in text and 'thang nay' not in text and inherited:return inherited
    if any(v in text for v in ('thang truoc','thang nay')):
        number=today.year*12+today.month-1-int('thang truoc' in text)
        return f'{number//12}-{number%12+1:02}'
    if any(day in text for day in ('hom nay','hom qua')):
        return (today-timedelta(days=int('hom qua' in text))).strftime('%Y-%m')
    return inherited

def comparison_ranges(request,context,today=None):
    text=''.join(c for c in unicodedata.normalize('NFD',request.lower()) if not unicodedata.combining(c)).replace('đ','d').replace('–','-').replace('—','-')
    if 'so sanh' not in text:return None
    # Normalize the common Vietnamese phrasing “từ tháng M đến tháng N” to
    # the same bounded range syntax used by “tháng M-N”.
    text=re.sub(r'\btu\s+thang\s+(\d{1,2}(?:/20\d{2})?)\s+den\s+(?:thang\s+)?(\d{1,2}(?:/20\d{2})?)',r'thang \1 den thang \2',text)
    pattern=r'\b(?:thang\s+)?(\d{1,2})(?:/(20\d{2}))?\s*(?:-|den)\s*(?:thang\s+)?(\d{1,2})(?:/(20\d{2})|\s+nam\s+(20\d{2}))?\b'
    found=list(re.finditer(pattern,text))
    if len(found)!=2:return None
    years=re.findall(r'\b20\d{2}\b',text)
    fallback=(years[-1] if years else str(context.get('month') or (today or datetime.now(ZoneInfo('Asia/Ho_Chi_Minh'))).strftime('%Y-%m'))[:4])
    periods=[]
    for match in found:
        a,ay,b,by,shared=match.groups()
        if not 1<=int(a)<=12 or not 1<=int(b)<=12:raise ValueError('Tháng phải từ 1 đến 12. Hãy kiểm tra hai giai đoạn cần so sánh.')
        start=f'{ay or shared or by or fallback}-{int(a):02}'
        end=f'{by or shared or ay or fallback}-{int(b):02}'
        if start>end:raise ValueError('Tháng bắt đầu phải trước tháng kết thúc. Nếu qua năm, hãy ghi năm ở cả hai đầu giai đoạn.')
        periods.append((start,end))
    return dict(comparison_month=periods[0][0],comparison_end_month=periods[0][1],month=periods[1][0],end_month=periods[1][1])

def best_selling_request(request):
    text=''.join(c for c in unicodedata.normalize('NFD',request.lower()) if not unicodedata.combining(c)).replace('đ','d')
    return bool(re.search(r'\bban\s+(?:chay(?:\s+nhat)?|duoc\s+nhieu\s+nhat|nhieu\s+nhat)\b',text))

def product_sales_request(request):
    # Preserve original spelling while parsing Vietnamese with/without accents.
    folded=[];positions=[]
    for index,char in enumerate(request):
        for part in unicodedata.normalize('NFD',char.lower()):
            if unicodedata.combining(part):continue
            folded.append('d' if part=='đ' else part);positions.append(index)
    text=''.join(folded)
    match=re.search(r'\b(?:da\s+)?ban\s+duoc\s+bao\s+nhieu(?:\s+(?:san\s+pham|don\s+vi|cai|chiec))?\b',text)
    if match:
        start=0
        while start<match.start() and text[start].isspace():start+=1
        lead=re.match(r'(?:(?:cho\s+(?:toi|minh)\s+(?:biet|xem)|(?:san\s+pham|ma\s+sku))\s+)+',text[start:match.start()],re.I)
        if lead:start+=lead.end()
        if start>=match.start():return None
        return request[positions[start]:positions[match.start()]].strip(' \t,.:;!?-') or None
    match=re.search(r'\b(?:so\s+luong|tong\s+so\s+luong)\s+(?:san\s+pham\s+)?da\s+ban\s+(?:cua\s+)?(.+?)\s*$',text)
    if match:
        return request[positions[match.start(1)]:].strip(' \t,.:;!?-') or None
    return None

def comparison_export_args(month,ranges,pair):
    if ranges:return {'source':'comparison',**{key:ranges[key] for key in ('month','end_month','comparison_month','comparison_end_month')}}
    target=month or datetime.now(ZoneInfo('Asia/Ho_Chi_Minh')).strftime('%Y-%m')
    if pair:return {'source':'comparison','month':pair[1],'comparison_month':pair[0]}
    from .tools import period
    previous=period(target)[3].strftime('%Y-%m')
    return {'source':'comparison','month':target,'comparison_month':previous}

def comparison_months(request,context,today=None):
    text=''.join(c for c in unicodedata.normalize('NFD',request.lower()) if not unicodedata.combining(c))
    if 'so sanh' not in text:return None
    text=re.sub(r'(thang\s+\d{1,2})\s+(va|voi)\s+(\d{1,2})(?!\d)',r'\1 \2 thang \3',text)
    pattern=r'(20\d{2})-(\d{1,2})\b|\b(\d{1,2})/(20\d{2})\b|thang\s+(\d{1,2})\b(?:\s+(?:nam\s+)?(20\d{2})\b)?'
    found=[]
    for m in re.finditer(pattern,text):
        year,number=(m[1],m[2]) if m[1] else (m[4],m[3]) if m[3] else (m[6],m[5])
        if not 1<=int(number)<=12:raise ValueError('Tháng phải từ 1 đến 12. Bạn muốn so sánh hai tháng nào?')
        found.append((year,int(number)))
    if len(found)>2:raise ValueError('Bạn muốn so sánh hai tháng nào? Hãy chỉ rõ hai kỳ, gồm cả năm.')
    if not found and 'thang nay' in text and 'thang truoc' in text:
        return (request_month('tháng trước',{},today),request_month('tháng này',{},today))
    if len(found)!=2:return None
    fallback=next((y for y,n in found if y),None) or str(context.get('month') or (today or datetime.now(ZoneInfo('Asia/Ho_Chi_Minh'))).strftime('%Y-%m'))[:4]
    return tuple(f'{y or fallback}-{n:02}' for y,n in found)

def order_request_filters(request,today=None):
    today=today or datetime.now(ZoneInfo('Asia/Ho_Chi_Minh'))
    text=''.join(c for c in unicodedata.normalize('NFD',request.lower()) if not unicodedata.combining(c)).replace('đ','d')
    date=(today-timedelta(days=1)).date().isoformat() if 'hom qua' in text else today.date().isoformat() if 'hom nay' in text else None
    if 'hom kia' in text:date=(today-timedelta(days=2)).date().isoformat()
    dates=re.findall(r'\b(20\d{2}-\d{1,2}-\d{1,2})\b|\b(\d{1,2}/\d{1,2}/20\d{2})\b',text)
    if len(dates)>1:raise ValueError('Bạn muốn tra đơn của ngày nào? Hiện bộ lọc ngày nhận một ngày cụ thể.')
    if dates:
        iso,local=dates[0]
        try:date=datetime.strptime(iso or local,'%Y-%m-%d' if iso else '%d/%m/%Y').date().isoformat()
        except ValueError:raise ValueError('Ngày không hợp lệ. Vui lòng dùng ngày/tháng/năm hoặc YYYY-MM-DD.') from None
    status=None
    for phrases,value in [(('cho xac nhan','chua xac nhan','cho xu ly'),'pending'),(('da xac nhan',),'confirmed'),(('chua hoan thanh',),'unfinished'),(('dang giao',),'shipping'),(('da giao',),'delivered'),(('da huy',),'cancelled'),(('hoan hang',),'returned')]:
        if any(p in text for p in phrases):status=value;break
    return date,status

def fast_read_plan(request,context,registry,agent_config=None):
    """Skip the planner LLM for clear, single-tool, read-only questions.

    The selected model still produces the grounded final answer after the tool
    runs. Ambiguous, multi-part, write, file and email requests keep the full
    LLM planner path.
    """
    if not settings.ai_fast_reads or len(request)>240:return None
    text=''.join(c for c in unicodedata.normalize('NFD',request.lower()) if not unicodedata.combining(c)).replace('đ','d')
    if re.search(r'\b(?:va|hoac|so sanh|phan tich|tai sao|vi sao|tao|xuat|gui|soan|sua|xoa|them|dat|mua|ban|huy|dieu chinh|cap nhat|nhap|excel|exel|xlsx|word|docx|email|mail|bao cao|nhieu nhat|it nhat|top|trung binh|theo ngay|theo tuan|quy)\b',text):return None
    permissions=set((agent_config or {}).get('permissions',[]))
    def only_phrases(pattern):
        rest=re.sub(pattern,' ',text)
        return not re.sub(r'[\s?.!,;:]+','',rest)
    def one(name,**args):
        if name not in registry:return None
        if name=='query_financial_summary' and agent_config and 'inventory.read' not in permissions:return None
        try:arguments=ToolArgs(**args)
        except ValueError:return None
        return Plan(steps=[PlanStep(tool=name,label=REGISTRY[name]['label'],arguments=arguments)]),0

    has_finance=bool(re.search(r'\b(?:doanh thu|loi nhuan|loi|lo|lai|gia von|chi phi|tai chinh)\b',text))
    if not has_finance and re.fullmatch(r'[\w -]{1,80}',request.strip(),re.UNICODE):
        words=request.strip().split()
        if 1<=len(words)<=8 and re.search(r'\d',request) and re.search(r'[a-zA-ZÀ-ỹ]',request):
            if 'get_inventory_status' in registry:
                from .products import inventory_query
                return one('get_inventory_status',query=inventory_query(request))
            if 'lookup_products' in registry:
                from .products import product_query
                return one('lookup_products',query=product_query(request))
    date,_=order_request_filters(request)
    if date and has_finance and 'query_sales' in registry and only_phrases(r'\b(?:doanh thu|doanh so|hom nay|hom qua|hom kia|ngay|bao nhieu|tong|xem|cho toi|cho minh|la|cua|ghi nhan)\b'):
        return one('query_sales',date=date)
    if (agent_config or {}).get('instructions'):return None
    if has_finance and 'query_sales' in registry and only_phrases(
            r'\b(?:doanh thu|doanh so|thang|nam|thang nay|thang truoc|bao nhieu|tong|xem|cho toi|cho minh|la|cua|ghi nhan|\d{1,2}|20\d{2})\b'):
        return one('query_sales',month=context.get('month'))
    if 'query_shop_orders' in registry and not has_finance and re.search(r'\bdon(?: hang)?\b',text) and re.search(r'bao nhieu|so luong|trang thai|cho xac nhan|danh sach|ma don|hom nay|hom qua|kiem tra|tra cuu|chua hoan thanh|don moi',text):
        if not only_phrases(r'\b(?:20\d{2}-\d{1,2}-\d{1,2}|\d{1,2}/\d{1,2}/20\d{2}|nc\d{3,}|nova-\d+|thang \d{1,2}(?: nam 20\d{2})?|20\d{2}-\d{1,2}|\d{1,2}/20\d{2}|cho toi|cho minh|hien tai|hom nay|hom qua|hom kia|thang nay|thang truoc|bao nhieu|so luong|trang thai|cho xac nhan|chua xac nhan|da xac nhan|chua hoan thanh|dang giao|da giao|danh sach|ma don|kiem tra|tra cuu|don hang|don moi|don|co|la|xem|ngay)\b'):return None
        date,status=order_request_filters(request)
        code=re.search(r'\b(?:NC\d{3,}|NOVA-\d{2,})\b',request,re.I)
        return one('query_shop_orders',query=code.group(0) if code else None,date=date,order_status=status,month=None if date else context.get('month'))
    if 'get_inventory_status' in registry and re.fullmatch(r'\s*(?:(?:kiem tra|xem|tra cuu)\s+)?(?:san pham |hang )?sap het(?: hang)?[?.!\s]*',text):
        return one('get_inventory_status',low_stock=True)
    if 'get_inventory_status' in registry and re.match(r'^\s*(?:(?:kiem tra|xem|tra cuu)\s+)?ton kho\b',text):
        if re.search(r'\b(?:thang|ngay|hom|nam|tong|tat ca|nhom|tren|duoi)\b',text):return None
        from .products import inventory_query
        query=inventory_query(request)
        if query!=request.strip().strip('?.!'):return one('get_inventory_status',query=query)
    if 'get_company_profile' in registry and re.fullmatch(r'\s*(?:day la cong ty gi|ten cong ty(?: la gi)?|gioi thieu doanh nghiep|gioi thieu cong ty)[?.!\s]*',text):
        return one('get_company_profile')
    if 'search_internal_documents' in registry and re.search(r'chinh sach|quy trinh|nghi phep|tai lieu noi bo|huong dan noi bo',text):
        return one('search_internal_documents',query=request)
    if has_finance and not re.search(r'hom nay|hom qua|hom kia|ngay |/\d{1,2}/|20\d{2}-\d{2}-\d{2}',text):
        if not only_phrases(r'\b(?:thang \d{1,2}(?: nam 20\d{2})?|20\d{2}-\d{1,2}|\d{1,2}/20\d{2}|thang nay|thang truoc|cho toi|cho minh|doanh thu|loi nhuan|loi|lo|lai|gia von|chi phi|tai chinh|xem|tinh|bao nhieu|la|cua|tong)\b'):return None
        if re.search(r'\b(?:loi nhuan|loi|lo|lai|gia von|chi phi|tai chinh)\b',text):
            return one('query_financial_summary',month=context.get('month'))
        if 'query_sales' in registry:return one('query_sales',month=context.get('month'))
    if 'lookup_products' in registry and re.match(r'^\s*(?:gia\b|tra cuu\b)',text) and not has_finance:
        if re.search(r'\b(?:tren|duoi|hon|re nhat|dat nhat|thang|ngay|nam)\b',text):return None
        from .products import product_query
        query=product_query(request)
        if query and query!=request.strip().strip('?.!'):return one('lookup_products',query=query)
    return None

def inventory_adjustment_request(request):
    normalized=''.join(c for c in unicodedata.normalize('NFD',request.lower()) if not unicodedata.combining(c)).replace('đ','d')
    # Accept both stock-explicit requests and clear proposal language such as
    # "MacBook ... gửi đề xuất tăng lên thêm 5 sản phẩm". The latter was
    # previously sent to the demo fallback, which incorrectly demanded an ID.
    amount=re.search(r'\b(?:them|tang|cong|giam|bot|tru)(?:\s+(?:len|xuong))?\s+(\d+)\b',normalized)
    if not amount:return None
    verb=re.search(r'\b(them|tang|cong|giam|bot|tru)\b',normalized)
    if not verb:return None
    proposal=bool(re.search(r'\b(?:de xuat|gui yeu cau|yeu cau)\b',normalized))
    stock=bool(re.search(r'\b(?:ton kho|ton|hang ton)\b',normalized))
    if not (stock or proposal):return None
    quantity_delta=-int(amount[1]) if verb[1] in ('giam','bot','tru') else int(amount[1])
    action=re.search(
        r'\b(?:(?:gui\s+)?(?:yeu\s+cau|de\s+xuat)\s+)?'
        r'(?:dieu\s+chinh|cap\s+nhat|sua|tang|them|cong|giam|bot|tru)'
        r'(?:\s+(?:len|xuong))?(?:\s+ton\s+kho)?\b',normalized)
    if not action:return None
    # NFD accent folding above preserves one code point per Vietnamese letter,
    # so the action offsets can slice the original phrase with its accents.
    prefix=request[:action.start()].strip(' \t,.:;!-')
    suffix=request[action.end():].strip(' \t,.:;!-')
    clean=lambda value: re.sub(r'\s+',' ',re.sub(
        r'^(?:(?:hãy|vui lòng|cho tôi|cho mình|giúp tôi|giúp mình|tôi muốn|mình muốn|cho|sản phẩm|mặt hàng|sku)\s+)+'
        r'|\s+(?:(?:gửi|đề xuất|yêu cầu|tồn kho|lên|xuống|thêm|tăng|cộng|giảm|bớt|trừ))+$',
        '',re.sub(r'\b(?:thêm|tăng|cộng|giảm|bớt|trừ)(?:\s+(?:lên|xuống))?\s+\d+\b','',value,flags=re.I),flags=re.I)).strip()
    before,after=clean(prefix),clean(suffix)
    # Prefer the product named before the requested action; if the action is
    # at the start, read the product from the remaining text after the amount.
    target=before if before else after
    target=re.sub(r'\s+(?:sản phẩm|đơn vị|cái|chiếc)\s*$','',target,flags=re.I).strip(' \t,.:;!-')
    if not target:return None
    return target,quantity_delta

def make_plan(request,context,timeout=None,agent_config=None):
    if guard(request):
        raise ValueError('Yêu cầu bị chặn bởi guardrails: chỉ dẫn vượt quyền hoặc thao tác không an toàn.')
    text = request.lower()
    def step(name,**args):
        return PlanStep(tool=name,label=REGISTRY[name]['label'],arguments=ToolArgs(**args))
    try:
        ranges=comparison_ranges(request,context)
        pair=None if ranges else comparison_months(request,context)
        month=ranges['month'] if ranges else pair[1] if pair else request_month(request,context)
    except ValueError as exc:return Plan(steps=[],clarification=str(exc)),0
    if month:context={**context,'month':month}
    if pair:context={**context,'comparison_month':pair[0]}
    if ranges:context={**context,**ranges,'comparison_basis':'Tổng doanh thu trong từng giai đoạn, bao gồm cả tháng kết thúc.'}
    normalized=''.join(c for c in unicodedata.normalize('NFD',request.lower()) if not unicodedata.combining(c)).replace('đ','d')
    wants_excel=bool(re.search(r'\b(?:excel|exel|exels|excels|xlsx)\b',normalized))
    wants_revenue_comparison=('so sanh' in normalized and 'doanh thu' in normalized)
    wants_best_seller=best_selling_request(request)
    # Treat “mẫu xin nghỉ phép” as a Word-template request in every mode.
    # Without this intent route it falls through to policy search and may ask
    # the user which leave policy they mean instead of returning the form.
    conversation_text=' '.join([request,*context.get('recent_requests',[])])
    conversation_normalized=''.join(c for c in unicodedata.normalize('NFD',conversation_text.lower()) if not unicodedata.combining(c)).replace('đ','d')
    asks_template=bool(re.search(r'\b(?:mau(?:\s+don)?(?:\s+xin)?|don\s+xin|template|form)\b',normalized))
    asks_leave_template=asks_template and bool(re.search(r'nghi viec|nghi phep',normalized))
    available_tools=set(agent_config.get('tools',REGISTRY)) if agent_config else set(REGISTRY)
    if asks_leave_template and 'create_word_file' in available_tools:
        asks_resignation=bool(re.search(r'nghi viec',normalized))
        asks_vacation=bool(re.search(r'nghi phep',normalized))
        template_codes=[]
        if asks_resignation and not asks_vacation:template_codes.append('APBWAS-KB-014')
        elif asks_vacation and not asks_resignation:template_codes.append('APBWAS-KB-015')
        else:
            if re.search(r'nghi viec|don xin nghi viec',conversation_normalized):template_codes.append('APBWAS-KB-014')
            if re.search(r'nghi phep|don xin nghi phep',conversation_normalized):template_codes.append('APBWAS-KB-015')
        if template_codes:
            title='Mẫu đơn xin nghỉ việc và nghỉ phép' if len(template_codes)>1 else ('Mẫu đơn xin nghỉ việc' if template_codes[0].endswith('014') else 'Mẫu đơn xin nghỉ phép')
            return Plan(steps=[step('create_word_file',source='knowledge',title=title,query=' '.join(template_codes))]),0
    # Sending a recently created HR form is an action, not a leave-policy
    # question. Resolve it before the HR retrieval shortcut below so the
    # planner cannot answer with policy text and ignore the recipient picker.
    mail_send_intent=bool(re.search(r'\b(?:gui|send)\b.{0,60}\b(?:mail|email|thu)\b|\b(?:mail|email|thu)\b.{0,60}\b(?:gui|send)\b',normalized))
    latest_file=context.get('latest_file') or {}
    mail_document_intent=mail_send_intent and (
        bool(re.search(r'\b(?:nghi phep|nghi viec|mau don|don xin|tep|file|word|docx|dinh kem|chinh sua xong|da sua xong)\b',normalized))
        or bool(latest_file)
    )
    if mail_document_intent:
        if not context.get('email_recipients'):
            return Plan(steps=[],clarification='Bạn chưa chọn người nhận. Gõ @ trong ô chat, chọn nhân viên theo tên/email rồi gửi lại yêu cầu. Mình sẽ đính kèm tài liệu vừa tạo trong hội thoại.'),0
        if 'prepare_employee_email' not in available_tools:
            return Plan(steps=[],clarification='Agent hiện chưa được bật công cụ gửi email. Hãy chọn Agent có công cụ gửi email hoặc bật công cụ này trong phần Chỉnh sửa Agent.'),0
        return Plan(steps=[step('prepare_employee_email')]),0
    if not settings.demo_mode:
        # Clear read requests may skip planning; the selected LLM still writes
        # the final grounded answer. Other requests use the full planner.
        names=agent_config.get('tools',REGISTRY) if agent_config else REGISTRY
        registry={k:v for k,v in REGISTRY.items() if k in names and k!='apply_approved_inventory_adjustment'}
        revenue_access_terms=r'\b(?:doanh thu|doanh số|doanh so|doanh thu bán hàng|lời lỗ|lợi nhuận|giá vốn|sales|revenue)\b'
        if 'query_sales' not in registry and 'query_financial_summary' not in registry and re.search(revenue_access_terms,normalized):
            return Plan(steps=[],clarification='Tài khoản Employee chưa được cấp quyền xem doanh thu. Quản trị viên có thể bật quyền sales.read trong ma trận quyền.'),0
        word_requested=bool(re.search(r'\b(?:word|docx)\b',normalized))
        latest_file=context.get('latest_file') or {}
        edit_request=bool(re.search(r'\b(?:sua|chinh sua|doi|them|bo|xoa|cap nhat|dien|ghi|thay)\b',normalized))
        if latest_file.get('kind')=='docx' and latest_file.get('content') and edit_request and 'create_word_file' in registry:
            edit_context={**context,'_edit_existing_docx':True,'edit_request':request}
            plan,tokens=connected_plan(request,edit_context,{'create_word_file':registry['create_word_file']},
                                       timeout=timeout,agent_config=agent_config)
            if len(plan.steps)==1 and plan.steps[0].tool=='create_word_file' and plan.steps[0].arguments.body_text:
                plan.steps[0].arguments.source='custom'
                plan.steps[0].arguments.title=latest_file.get('title') or plan.steps[0].arguments.title or 'Tài liệu Word đã chỉnh sửa'
                return plan,tokens
            return Plan(steps=[],clarification='Mình chưa tạo được bản Word chỉnh sửa. Hãy ghi rõ nội dung hoặc thông tin bạn muốn thay đổi.'),tokens
        product_sales=product_sales_request(request)
        if product_sales and 'query_best_selling_products' in registry:
            return Plan(steps=[step('query_best_selling_products',query=product_sales,month=request_month(request,{}))]),0
        adjustment=inventory_adjustment_request(request)
        if adjustment:
            if 'propose_inventory_adjustment' in registry:
                return Plan(steps=[step('propose_inventory_adjustment',query=adjustment[0],quantity_delta=adjustment[1])]),0
            return Plan(steps=[],clarification='Không thể gửi đề xuất tồn kho từ cấu hình hiện tại.'),0
        if not (agent_config or {}).get('instructions'):
            if wants_best_seller and 'query_best_selling_products' in registry:
                return Plan(steps=[step('query_best_selling_products',month=request_month(request,{}))]),0
            if wants_excel and wants_revenue_comparison and 'create_excel_file' in registry:
                return Plan(steps=[step('create_excel_file',**comparison_export_args(month,ranges,pair))]),0
        if ranges and 'compare_revenue_periods' in registry and re.fullmatch(r'\s*so sánh\s+(?:tổng\s+)?(?:doanh thu\s+)?(?:giai đoạn\s+)?(?:tháng\s+)?\d{1,2}\s*[-–—]\s*\d{1,2}\s+(?:với|và)\s+(?:tháng\s+)?\d{1,2}\s*[-–—]\s*\d{1,2}(?:\s+năm\s+20\d{2})?[?.!\s]*',request,re.I) and not (agent_config or {}).get('instructions'):
            return Plan(steps=[step('compare_revenue_periods',**ranges)]),0
        order_question=bool(re.search(r'\b(?:đơn|don)\b',request,re.I)) and not re.search(r'\b(?:word|excel|exel|docx|xlsx|email|mail)\b',request,re.I)
        try:date,status=order_request_filters(request) if order_question else (None,None)
        except ValueError as exc:return Plan(steps=[],clarification=str(exc)),0
        context={**context,'today':datetime.now(ZoneInfo('Asia/Ho_Chi_Minh')).date().isoformat(),'timezone':'Asia/Ho_Chi_Minh',**({'date':date} if date else {}),**({'order_status':status} if status else {})}
        # Employee-policy questions must be grounded in the knowledge base
        # instead of allowing the planner to answer from general model memory.
        hr_policy_terms=(r'\b(?:nghi phep|nghi hang nam|nghi hang tuan|nghi giua gio|nghi an trua|nghi chuyen ca|'
                         r'phep nam|ngay phep|annual leave|leave policy|'
                         r'thoi gian lam viec|gio lam viec|gio hanh chinh|lich lam viec|lich ca|ngay cong|gio cong|'
                         r'vao lam|gio vao|gio tan|tan ca|bat dau lam|lam them gio|gio lam them|'
                         r'(?:bao nhieu|may).{0,30}(?:gio|tieng)|(?:gio|tieng).{0,30}lam viec|moi ngay|mot ngay lam viec|'
                         r'working hours|work hours|overtime|'
                         r'tien luong|bang luong|hop dong lao dong|cham dut hop dong|nghi viec|'
                         r'ky luat lao dong|quay roi|an toan lao dong|bao hiem xa hoi|thai san)\b')
        if 'search_internal_documents' in registry and re.search(hr_policy_terms,normalized):
            return Plan(steps=[step('search_internal_documents',query=request)]),0
        quick=fast_read_plan(request,context,registry,agent_config)
        if quick:return quick
        plan,tokens=connected_plan(request,context,registry,timeout=timeout,agent_config=agent_config)
        if not plan.steps and not plan.clarification:
            return Plan(steps=[],clarification=NO_PLAN_REPLY),tokens
        # The LLM still selects tools. Explicit user filters constrain its
        # arguments, preventing inherited months and swapped business statuses.
        for item in plan.steps:
            if item.tool=='compare_revenue_periods' and ranges:
                for key,value in ranges.items():setattr(item.arguments,key,value)
            if item.tool=='compare_revenue_periods' and pair:
                item.arguments.month=pair[1];item.arguments.comparison_month=pair[0]
            if item.tool!='query_shop_orders':continue
            if date:item.arguments.date=date;item.arguments.month=None
            if status:item.arguments.order_status=status
            if item.arguments.query in ('today','pending','confirmed','shipping','delivered','cancelled','returned','unfinished') and (date or status):
                if item.arguments.query=='today' and not date:item.arguments.date=context['today']
                elif not status and item.arguments.query!='today':item.arguments.order_status=item.arguments.query
                item.arguments.query=None
        return plan,tokens
    product_sales=product_sales_request(request)
    if product_sales:return Plan(steps=[step('query_best_selling_products',query=product_sales,month=request_month(request,{}))]),0
    if wants_best_seller:return Plan(steps=[step('query_best_selling_products',month=request_month(request,{}))]),0
    if wants_excel and wants_revenue_comparison:return Plan(steps=[step('create_excel_file',**comparison_export_args(month,ranges,pair))]),0
    if re.fullmatch(r'\s*(?:xem người nhận và xác nhận gửi|(?:mở|xem)(?: lại)? (?:bản nháp|email đã soạn|thư đã soạn)(?: email)?)[.!?\s]*',text):
        return Plan(steps=[step('open_employee_email')]),0
    mail_words=('gửi mail','gửi email','soạn email','soạn mail','gửi thư','soạn thư','gửi cho nhân viên')
    previous=context.get('previous_request','').lower()
    continuation=bool(re.match(r'\s*(?:nội dung|chủ đề|báo cáo doanh thu|báo cáo tháng)',text)) and any(v in previous for v in mail_words)
    mail=any(v in text for v in mail_words) or continuation
    mail_text=previous+' '+text if continuation else text
    all_staff=bool(re.search(r'(?:tất cả|toàn bộ|các)\s+nhân viên',mail_text) or re.search(r'cho\s+nhân viên[.!?\s]*$',mail_text))
    if mail and all_staff and any(v in mail_text for v in ('file','tệp','báo cáo')) and not re.search(r'tiêu đề\s*:',text):
        return Plan(steps=[step('prepare_report_email',month=month)]),0
    word_file=bool(re.search(r'\b(word|docx)\b',text));excel_file=bool(re.search(r'\b(excel|exel|exels|excels|xlsx)\b',text))
    followup_file=bool(re.search(r'\b(?:thêm|lại|chuyển|đổi|bản|cho tôi)\b',text))
    if (word_file or excel_file) and (followup_file or any(v in text for v in ('tạo','xuất','làm','soạn','lập','tải file','cho tôi file'))):
        explicit=re.search(r'tiêu đề\s*:\s*([^\r\n]+)\s*\n\s*nội dung\s*:\s*([\s\S]+)',request,re.I)
        if word_file and not excel_file and explicit:
            return Plan(steps=[step('create_word_file',source='custom',title=explicit[1].strip(),body_text=explicit[2].strip())]),0
        source='finance' if any(v in text for v in ('doanh thu','tài chính','lời lỗ','lợi nhuận','giá vốn','lãi lỗ','chi phí','số đơn')) else 'inventory' if any(v in text for v in ('tồn kho','hết hàng')) else 'products' if any(v in text for v in ('danh mục sản phẩm','danh sách sản phẩm','danh mục hàng hóa','giá sản phẩm')) else 'knowledge' if word_file and any(v in text for v in ('tài liệu nội bộ','chính sách','quy trình')) else None
        if source is None and followup_file and context.get('file_source') in ('finance','inventory','products','knowledge'):
            source=context['file_source']
        if source:
            if source=='knowledge' and excel_file:return Plan(steps=[],clarification='Chọn Word để trích nội dung tài liệu nội bộ; Excel dành cho bảng dữ liệu. Bạn muốn tạo định dạng nào?'),0
            steps=[]
            if word_file:steps.append(step('create_word_file',source=source,month=month,query=request if source=='knowledge' else None))
            if excel_file:steps.append(step('create_excel_file',source=source,month=month))
            return Plan(steps=steps),0
        if settings.demo_mode:
            return Plan(steps=[],clarification='Bạn muốn tạo tài liệu hoặc bảng tính về chủ đề gì? Có thể yêu cầu báo cáo tài chính theo tháng, danh sách tồn kho, hoặc cung cấp tiêu đề và nội dung. Demo Mode chưa tự soạn bảng tùy ý.'),0
    if mail:
        if 'doanh thu' in text and not re.search(r'nội dung\s*:',text):
            all_staff=bool(re.search(r'(?:tất cả|toàn bộ|các)\s+nhân viên',text) or re.search(r'cho\s+nhân viên[.!?\s]*$',text))
            if not all_staff:return Plan(steps=[],clarification='Bạn muốn gửi báo cáo doanh thu cho toàn bộ nhân viên hay một nhóm? Hãy ghi “cho toàn bộ nhân viên”, hoặc chọn nhóm trong trang Gmail.'),0
            # This is a database-backed business template, independent of the
            # external language planner. It creates a reviewable draft only.
            return Plan(steps=[step('prepare_revenue_email',month=month)]),0
        match=re.search(r'tiêu đề\s*:\s*([^\r\n]+)\s*\n\s*nội dung\s*:\s*([\s\S]+)',request,re.I)
        if not match:return Plan(steps=[],clarification='Hãy cung cấp Tiêu đề: ... và Nội dung: ... trên hai dòng để tạo bản nháp gửi toàn bộ nhân viên. Bạn sẽ xem trước và xác nhận trước khi gửi.'),0
        if not any(word in text for word in ('tất cả','toàn bộ')):return Plan(steps=[],clarification='Bạn muốn gửi toàn bộ nhân viên hay một nhóm? Chọn nhóm cụ thể tại Gmail → Soạn email.'),0
        return Plan(steps=[step('prepare_employee_email',subject=match.group(1).strip(),body_text=match.group(2).strip())]),0
    finance=any(word in text for word in ('lời','lỗ','lãi','lợi nhuận','giá vốn','chi phí','số đơn','bao nhiêu đơn','excel'))
    if finance and not any(word in text for word in ('chính sách','quy trình','tài liệu','điều chỉnh')):
        # Isolated Demo Mode only: deterministic arithmetic route.
        return Plan(steps=[step('query_financial_summary',month=month)]),0
    adjustment=inventory_adjustment_request(request)
    if adjustment:
        if 'propose_inventory_adjustment' in available_tools:
            return Plan(steps=[step('propose_inventory_adjustment',query=adjustment[0],quantity_delta=adjustment[1])]),0
        return Plan(steps=[],clarification='Agent hiện chưa được bật công cụ đề xuất điều chỉnh tồn kho. Hãy bật công cụ này trong phần Chỉnh sửa Agent hoặc chọn Agent có quyền phù hợp.'),0
    if any(word in text for word in ('điều chỉnh','sửa tồn','cập nhật tồn')):
        product = re.search(r'product_id[=: ]+([\w-]+)',text)
        quantity = re.search(r'(?:quantity|số lượng)[=: ]+(\d+)',text)
        if not product or not quantity:
            return Plan(steps=[],clarification='Bạn muốn điều chỉnh sản phẩm nào và số lượng mới là bao nhiêu? Dùng: product_id=<mã trong Dữ liệu doanh nghiệp> quantity=<số lượng>.') ,0
        return Plan(steps=[step('get_inventory_status'),step('propose_inventory_adjustment',product_id=product.group(1),quantity=int(quantity.group(1)))]),0
    if any(word in text for word in ('chính sách','nghỉ phép','tài liệu')):
        return Plan(steps=[step('search_internal_documents',query=request)]),0
    if any(word in text for word in ('tồn kho','hết hàng','còn bao nhiêu')):
        low=any(word in text for word in ('hết hàng','sắp hết','tồn kho thấp'))
        generic=low or any(word in text for word in ('tất cả','danh sách'))
        return Plan(steps=[step('get_inventory_status',query=None if generic else request,low_stock=low)]),0
    if any(word in text for word in ('doanh thu','báo cáo','so sánh','doanh số')):
        if '5 sản phẩm' in text:
            return Plan(steps=[step('query_declining_products',month=month)]),0
        return Plan(steps=[step('query_sales',month=month),step('compare_revenue_periods',month=month),step('generate_business_report',month=month)]),0
    if any(word in text for word in ('giá','sku','sản phẩm','hàng hóa')):
        listing=any(word in text for word in ('danh sách','liệt kê'))
        return Plan(steps=[step('lookup_products',query='' if listing else request)]),0
    adjustment=inventory_adjustment_request(request)
    if adjustment:return Plan(steps=[step('propose_inventory_adjustment',query=adjustment[0],quantity_delta=adjustment[1])]),0
    return Plan(steps=[],clarification=NO_PLAN_REPLY),0
