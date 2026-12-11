"""Create and store real DOCX/XLSX artifacts using bounded, typed tool data."""
import copy,hashlib,io,json,math,re,unicodedata,zipfile
from datetime import datetime
from pathlib import Path
from xml.etree import ElementTree as ET
from lxml import etree as LXML
from zoneinfo import ZoneInfo
from fastapi import APIRouter,Depends,HTTPException,Response,Query
from pydantic import BaseModel,Field
from sqlalchemy import select
from sqlalchemy.orm import defer
from docx import Document as WordDocument
from docx.shared import Pt,Cm,RGBColor
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from . import models as m
from .db import get_db,read_only_db
from .auth import current_user
from .permissions import require
from .audit import audit
from .config import settings
from .office_math import cached_formulas

router=APIRouter(prefix='/api/files')
ASSETS=Path(__file__).parent/'assets'
MIMES={'docx':'application/vnd.openxmlformats-officedocument.wordprocessingml.document','xlsx':'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'}
NS='http://schemas.openxmlformats.org/spreadsheetml/2006/main'
N={'s':NS};ET.register_namespace('',NS)

class WordEdits(BaseModel):
    expected_sha256:str=Field(min_length=64,max_length=64)
    paragraphs:dict[int,str]=Field(max_length=300)

def clean(value):return re.sub(r'[\x00-\x08\x0b\x0c\x0e-\x1f]','',str('' if value is None else value))

def permission(db,user,wf,name):
    require(db,user,name)
    if wf.agent_id and name not in wf.agent_snapshot.get('permissions',[]):raise HTTPException(403,'Agent thiếu quyền đọc nguồn để tạo tệp: '+name)

def source_data(db,user,wf,args,kind):
    source=args.get('source') or 'custom';required=['agents.run'];docs=[]
    if source in ('finance','inventory','products') and user.workspace_id!='primary':raise HTTPException(403,'Workspace chưa cấu hình nguồn dữ liệu kinh doanh.')
    needed={'finance':['sales.read','inventory.read'],'comparison':['sales.read'],'inventory':['inventory.read'],'products':['inventory.read'],'knowledge':['documents.read'],'custom':[]}[source]
    for name in needed:permission(db,user,wf,name)
    required+=needed
    table=None;finance=None;body=args.get('body_text') or '';title=args.get('title') or ''
    if source=='comparison':
        from .tools import period
        from sqlalchemy import func
        baseline=args.get('comparison_month');baseline_end=args.get('comparison_end_month') or baseline
        target=args.get('month');target_end=args.get('end_month') or target
        if not baseline or not target:raise ValueError('Hãy nêu hai tháng hoặc hai giai đoạn cần so sánh doanh thu.')
        if baseline_end<baseline or target_end<target:raise ValueError('Tháng kết thúc phải bằng hoặc sau tháng bắt đầu ở mỗi giai đoạn.')
        def month_range(first,last):
            year,number=map(int,first.split('-'));end_year,end_number=map(int,last.split('-'));result=[]
            while (year,number)<=(end_year,end_number):
                result.append(f'{year:04d}-{number:02d}');year+=number//12;number=number%12+1
            return result
        def category_totals(reader,month):
            _,start,end,_=period(month)
            result=reader.execute(select(m.Product.category,func.sum(m.Sale.revenue)).join(m.Sale,m.Sale.product_id==m.Product.id).where(m.Sale.date>=start,m.Sale.date<end).group_by(m.Product.category).limit(1001)).all()
            if len(result)>1000:raise ValueError('Có quá 1.000 danh mục trong kỳ so sánh. Hãy thu hẹp khoảng thời gian.')
            return {(category or 'Chưa phân loại'):int(amount) for category,amount in result}
        base_months=month_range(baseline,baseline_end);target_months=month_range(target,target_end)
        with read_only_db(db) as reader:
            base_data={month:category_totals(reader,month) for month in base_months}
            target_data={month:category_totals(reader,month) for month in target_months}
        def metrics(old,new):return [new-old,round((new-old)/old*100,2) if old else None]
        base_total=sum(sum(values.values()) for values in base_data.values());target_total=sum(sum(values.values()) for values in target_data.values())
        rows=[['TỔNG KỲ','',f'{baseline}–{baseline_end}',f'{target}–{target_end}',base_total,target_total,*metrics(base_total,target_total)]]
        for index in range(max(len(base_months),len(target_months))):
            old_month=base_months[index] if index<len(base_months) else None
            new_month=target_months[index] if index<len(target_months) else None
            old_data=base_data.get(old_month,{}) if old_month else {};new_data=target_data.get(new_month,{}) if new_month else {}
            old_total=sum(old_data.values()) if old_month else None;new_total=sum(new_data.values()) if new_month else None
            diff,pct=metrics(old_total,new_total) if old_total is not None and new_total is not None else (None,None)
            rows.append(['TỔNG THÁNG','',old_month or '',new_month or '',old_total,new_total,diff,pct])
            for category in sorted(old_data.keys()|new_data.keys()):
                old=old_data.get(category,0) if old_month else None;new=new_data.get(category,0) if new_month else None
                diff,pct=metrics(old,new) if old is not None and new is not None else (None,None)
                rows.append(['DANH MỤC',category,old_month or '',new_month or '',old,new,diff,pct])
        columns=['Loại dòng','Danh mục','Tháng kỳ gốc','Tháng kỳ so sánh','Doanh thu kỳ gốc (VND)','Doanh thu kỳ so sánh (VND)','Chênh lệch (VND)','Tăng/giảm (%)']
        table=(columns,rows,[])
        title=title or f"So sánh doanh thu {baseline}–{baseline_end} với {target}–{target_end}"
        body=f"Bảng gồm tổng hai kỳ, tổng từng tháng và doanh thu theo danh mục cho từng cặp tháng cùng vị trí. Kỳ gốc {baseline} đến {baseline_end}; kỳ so sánh {target} đến {target_end}. Tỷ lệ phần trăm để trống nếu kỳ gốc bằng 0; tháng không có đối ứng để trống."
    elif source=='finance':
        from .finance import dataset,finance_summary
        with read_only_db(db) as reader:
            finance=dataset(reader,args.get('month') or datetime.now(ZoneInfo('Asia/Ho_Chi_Minh')).strftime('%Y-%m'))
            summary=finance_summary(reader,finance['month'])
        title=title or f"Báo cáo tài chính tháng {finance['month'][5:]} năm {finance['month'][:4]}"
        body='\n'.join(summary['summary'].splitlines()[1:])
    elif source in ('inventory','products'):
        query=select(m.Product,m.Inventory).join(m.Inventory,m.Inventory.product_id==m.Product.id)
        if args.get('query'):
            value=args['query'].strip();query=query.where(m.Product.name.icontains(value,autoescape=True)|m.Product.sku.icontains(value,autoescape=True))
        if args.get('low_stock'):query=query.where(m.Inventory.quantity<=m.Inventory.threshold)
        limit=200 if kind=='docx' else 2000
        with read_only_db(db) as reader:
            found=reader.execute(query.order_by(m.Product.sku).limit(limit+1)).all()
            if len(found)>limit:raise ValueError(f'Quá {limit} sản phẩm cho một tệp. Hãy thu hẹp tên hoặc SKU.')
            rows=[[p.sku,p.name,p.category,i.quantity,i.threshold,int(p.price)] for p,i in found]
        columns=['SKU','Sản phẩm','Danh mục','Tồn hiện tại','Ngưỡng cảnh báo','Giá bán VND']
        table=(columns,rows,[]);title=title or ('Báo cáo tồn kho hiện tại' if source=='inventory' else 'Danh mục sản phẩm')
        body=f'Danh sách gồm {len(rows)} sản phẩm từ database. Tồn kho là số hiện tại, không phải tồn cuối tháng. Giá là giá niêm yết, chưa phải doanh thu.'
        if settings.sample_data or settings.demo_mode:body+='\nDữ liệu mẫu hoặc mô phỏng Nova Commerce.'
    elif source=='knowledge':
        if kind!='docx':raise ValueError('Chọn Word để tạo tài liệu từ kho tri thức.')
        from .retrieval import search
        ids=wf.agent_snapshot.get('knowledge_ids',[]) if wf.agent_id else None
        if ids is None:
            from .retrieval import allowed_scopes
            ids=list(db.scalars(select(m.Document.id).where(m.Document.workspace_id==user.workspace_id,m.Document.scope.in_(allowed_scopes(user)),m.Document.status=='indexed')))
        template_codes=list(dict.fromkeys(re.findall(r'APBWAS-KB-\d{3}',args.get('query') or '',re.I)))
        if template_codes:
            from .retrieval import allowed_scopes
            found=[]
            for code in template_codes:
                doc=db.scalar(select(m.Document).where(
                    m.Document.workspace_id==user.workspace_id,
                    m.Document.scope.in_(allowed_scopes(user)),
                    m.Document.status=='indexed',
                    m.Document.name.ilike(f'%[{code.upper()}]%')))
                if not doc or (ids is not None and doc.id not in ids):
                    raise ValueError('Mẫu Word không có trong kho tri thức được cấp cho Agent đang dùng: '+code)
                found.append(doc)
            docs=[doc.id for doc in found]
            bodies=[]
            for doc in found:
                content=doc.content or ''
                if '\n\n' in content:content=content.split('\n\n',1)[1]
                lines=content.splitlines()
                if lines and lines[0].strip().casefold()==doc.name.removesuffix('.txt').split('] ',1)[-1].strip().casefold():
                    lines=lines[1:]
                heading=doc.name.removesuffix('.txt').split('] ',1)[-1]
                bodies.append('## '+heading+'\n'+'\n'.join(lines).strip())
            title=title or ('Mẫu đơn xin nghỉ việc và nghỉ phép' if len(found)>1 else found[0].name.removesuffix('.txt').split('] ',1)[-1])
            body='\n\n'.join(bodies)
            return title[:180],body,None,None,{'type':'knowledge','required_permissions':required,'document_ids':docs,'as_of':m.now().isoformat()}
        snippets=search(db,user,args.get('query') or wf.request,document_ids=ids) if ids is not None else search(db,user,args.get('query') or wf.request)
        if not snippets:raise ValueError('Chưa tìm thấy tài liệu được phép truy cập để tạo Word. Hãy cung cấp nội dung hoặc từ khóa cụ thể.')
        docs=list({s['document_id'] for s in snippets});title=title or 'Tổng hợp trích dẫn tài liệu nội bộ'
        body='Tài liệu tổng hợp các đoạn nguồn liên quan, không thay thế văn bản gốc.\n\n'+'\n\n'.join(f"## Nguồn {s.get('name',s.get('document_name','Tài liệu nội bộ'))}\n{s['content']}\nMã nguồn: {s['document_id']}" for s in snippets)
    else:
        title=title or ('Tài liệu theo yêu cầu' if kind=='docx' else 'Bảng tính theo yêu cầu')
        if kind=='docx' and not body.strip():raise ValueError('Cần nội dung tài liệu Word. Hãy nêu chủ đề hoặc nội dung cần soạn.')
        if kind=='docx' and args.get('columns'):table=(args['columns'],args.get('rows') or [],[])
        if kind=='xlsx':table=(args.get('columns') or [],args.get('rows') or [],args.get('formulas') or [])
    return title[:180],body,table,finance,{'type':source,'required_permissions':required,'document_ids':docs,'month':finance['month'] if finance else None,'as_of':m.now().isoformat(),**({'metrics':summary} if finance else {})}

def word(title,body,table,company,source):
    doc=WordDocument(ASSETS/'office-template.docx')
    for p in list(doc.paragraphs):
        if not p.text:p._element.getparent().remove(p._element)
    doc.add_paragraph(clean(title),'Title')
    for element in list(doc.styles.element.xpath('.//w:pBdr'))+list(doc.element.xpath('.//w:pBdr')):element.getparent().remove(element)
    doc.add_paragraph(clean(company)+' · '+m.now().astimezone(ZoneInfo('Asia/Ho_Chi_Minh')).strftime('%d/%m/%Y %H:%M'))
    if source['type']=='custom':doc.add_paragraph('Bản dự thảo theo yêu cầu. Kiểm tra nội dung trước khi ban hành.','Subtitle')
    def paragraph(text,style=None):
        p=doc.add_paragraph(style=style)
        for i,part in enumerate(re.split(r'\*\*(.*?)\*\*',clean(text))):p.add_run(part).bold=bool(i%2)
    for line in body.splitlines():
        if not line.strip():continue
        heading=re.match(r'^#{1,6}\s+(.+)',line)
        if heading:doc.add_paragraph(clean(heading[1]),'Heading 1')
        elif re.match(r'^[-*]\s+',line):paragraph(line[2:],'List Bullet')
        elif re.match(r'^\d+[.)]\s+',line):paragraph(re.sub(r'^\d+[.)]\s+','',line),'List Number')
        else:paragraph(line)
    if table:
        columns,rows,_=table
        if len(columns)>8:raise ValueError('Word hỗ trợ tối đa 8 cột. Chọn Excel cho bảng rộng hơn.')
        if not columns or any(len(row)!=len(columns) for row in rows):raise ValueError('Cần bảng Word có số ô mỗi dòng khớp với số cột.')
        if sum(len(str(v)) for row in rows for v in row)>100000:raise ValueError('Bảng Word quá nhiều nội dung. Hãy chia nhỏ hoặc dùng Excel.')
        if len(rows)>200:raise ValueError('Bảng Word tối đa 200 dòng. Chọn Excel cho dữ liệu lớn hơn.')
        doc.add_heading('Bảng dữ liệu',level=1)
        t=doc.add_table(rows=1,cols=len(columns));t.style='Table Grid'
        t.autofit=False
        widths=[2,5,2.8,2,2.2,3] if len(columns)==6 else [17/len(columns)]*len(columns)
        for col,width in zip(t.columns,widths):col.width=Cm(width)
        for cell,label in zip(t.rows[0].cells,columns):
            cell.text=clean(label)
            for run in cell.paragraphs[0].runs:run.bold=True;run.font.size=Pt(9)
            shade=OxmlElement('w:shd');shade.set(qn('w:fill'),'E9EDF3');cell._tc.get_or_add_tcPr().append(shade)
        repeat=OxmlElement('w:tblHeader');t.rows[0]._tr.get_or_add_trPr().append(repeat)
        for row in rows:
            cells=t.add_row().cells
            for cell,value in zip(cells,row):
                cell.text=clean(value) if value is not None else ''
                for p in cell.paragraphs:
                    p.paragraph_format.space_after=Pt(3)
                    for run in p.runs:run.font.size=Pt(8)
            no_split=OxmlElement('w:cantSplit');t.rows[-1]._tr.get_or_add_trPr().append(no_split)
        for row in t.rows:
            for cell,width in zip(row.cells,widths):cell.width=Cm(width)
    doc.add_paragraph('Nguồn: '+('website Nova Commerce, bản đồng bộ trong APBWAS' if source.get('metrics',{}).get('source')=='Nova Commerce API' else {'custom':'nội dung được soạn theo yêu cầu của người dùng','finance':'giao dịch bán hàng, giá vốn, chi phí và tồn kho trong APBWAS','inventory':'products và inventory trong APBWAS','products':'products và inventory trong APBWAS','knowledge':'các đoạn tài liệu được phép truy cập'}[source['type']]))
    doc.core_properties.title=clean(title);out=io.BytesIO();doc.save(out)
    # Word can read style borders from stylesWithEffects even when the visible
    # Title style was cleaned. Keep both style representations consistent.
    cleaned=io.BytesIO()
    with zipfile.ZipFile(io.BytesIO(out.getvalue())) as src,zipfile.ZipFile(cleaned,'w',zipfile.ZIP_DEFLATED) as target:
        for name in src.namelist():
            data=src.read(name)
            if name in ('word/document.xml','word/styles.xml','word/stylesWithEffects.xml'):
                root=LXML.fromstring(data)
                for border in root.findall('.//{http://schemas.openxmlformats.org/wordprocessingml/2006/main}pBdr'):border.getparent().remove(border)
                data=LXML.tostring(root,encoding='UTF-8',xml_declaration=True,standalone=True)
            target.writestr(name,data)
    return cleaned.getvalue()

def workbook(title,table,source):
    from .finance_excel import write
    columns,rows,formulas=table
    if not columns or len(columns)>20 or not rows or len(rows)>2000:raise ValueError('Excel cần 1–20 cột và 1–2.000 dòng dữ liệu (bảng AI tùy chỉnh tối đa 1.000 dòng).')
    if any(not isinstance(c,str) or not c.strip() or len(c)>180 for c in columns):raise ValueError('Cần tên cột hợp lệ, tối đa 180 ký tự.')
    if any(len(row)!=len(columns) for row in rows):raise ValueError('Số ô mỗi dòng phải bằng số cột.')
    if sum(len(str(v)) for row in rows for v in row)>1_000_000:raise ValueError('Nội dung bảng quá lớn. Cần chia nhỏ dữ liệu.')
    for row in rows:
        for value in row:
            if isinstance(value,(int,float)) and (not math.isfinite(value) or abs(value)>1e100):raise ValueError('Bảng tính chỉ nhận số hữu hạn trong giới hạn.')
            if isinstance(value,str) and len(value)>10000:raise ValueError('Mỗi ô tối đa 10.000 ký tự.')
    cached=cached_formulas(columns,rows,formulas)
    with zipfile.ZipFile(ASSETS/'office-template.xlsx') as z:parts={name:z.read(name) for name in z.namelist()}
    root=ET.fromstring(parts['xl/worksheets/sheet1.xml']);sheet=root.find('s:sheetData',N)
    styles=ET.fromstring(parts['xl/styles.xml']);fonts=styles.find('s:fonts',N);xfs=styles.find('s:cellXfs',N);integer_styles={}
    header=copy.deepcopy(sheet.find("s:row[@r='1']",N));sample=copy.deepcopy(sheet.find("s:row[@r='2']",N))
    sheet.clear()
    def row_xml(template,r,values):
        row=copy.deepcopy(template);row.set('r',str(r))
        for cell in list(row):
            c=re.match('[A-Z]+',cell.attrib['r'])[0]
            if ord(c[0])-65>=len(columns):row.remove(cell);continue
            cell.set('r',c+str(r))
            for child in list(cell):cell.remove(child)
        sheet.append(row)
        for c,value in enumerate(values):
            address=f'{chr(65+c)}{r}';write(root,address,clean(value) if isinstance(value,str) else value)
            node=root.find(f"s:sheetData/s:row/s:c[@r='{address}']",N)
            if isinstance(value,bool):node.set('t','b')
            elif isinstance(value,(int,float)) and float(value).is_integer():
                old=int(node.attrib.get('s','0'))
                if old not in integer_styles:
                    style=copy.deepcopy(xfs[old]);style.set('numFmtId','3');integer_styles[old]=len(xfs);xfs.append(style)
                node.set('s',str(integer_styles[old]))
    row_xml(header,1,columns)
    for r,values in enumerate(rows,2):row_xml(sample,r,values)
    formula_styles={}
    for cell,value in cached.items():
        node=root.find(f"s:sheetData/s:row/s:c[@r='{cell}']",N)
        old=int(node.attrib.get('s','0'));style_key=(old,float(value['value']).is_integer())
        if style_key not in formula_styles:
            style=copy.deepcopy(xfs[old]);font=copy.deepcopy(fonts[int(style.attrib.get('fontId','0'))]);color=font.find('s:color',N)
            if color is None:color=ET.SubElement(font,f'{{{NS}}}color')
            color.attrib.clear();color.set('rgb','FF182B42');style.set('fontId',str(len(fonts)));fonts.append(font)
            if style_key[1]:style.set('numFmtId','3')
            formula_styles[style_key]=len(xfs);xfs.append(style)
        node.set('s',str(formula_styles[style_key]))
        for child in list(node):node.remove(child)
        node.attrib.pop('t',None);ET.SubElement(node,f'{{{NS}}}f').text=value['formula'];ET.SubElement(node,f'{{{NS}}}v').text=str(value['value'])
    fonts.set('count',str(len(fonts)));xfs.set('count',str(len(xfs)));parts['xl/styles.xml']=ET.tostring(styles,encoding='utf-8',xml_declaration=True)
    last=chr(64+len(columns))+str(len(rows)+1)
    dimension=root.find('s:dimension',N)
    if dimension is not None:dimension.set('ref','A1:'+chr(64+len(columns))+str(len(rows)+4))
    auto=root.find('s:autoFilter',N)
    if auto is None:
        auto=ET.Element(f'{{{NS}}}autoFilter');root.insert(list(root).index(sheet)+1,auto)
    auto.set('ref','A1:'+last)
    # Provenance stays with the data rather than introducing a thin extra tab.
    label={'custom':'nội dung theo yêu cầu','comparison':'doanh thu đã ghi nhận trong APBWAS','inventory':'tồn kho từ APBWAS','products':'danh mục hàng hóa từ APBWAS'}.get(source['type'],source['type'])
    stamp=datetime.fromisoformat(source['as_of']).astimezone(ZoneInfo('Asia/Ho_Chi_Minh')).strftime('%d/%m/%Y %H:%M')
    write(root,f'A{len(rows)+4}','Nguồn: '+label+' · '+stamp)
    parts['xl/worksheets/sheet1.xml']=ET.tostring(root,encoding='utf-8',xml_declaration=True)
    wb=ET.fromstring(parts['xl/workbook.xml']);calc=wb.find('s:calcPr',N)
    if calc is None:calc=ET.SubElement(wb,f'{{{NS}}}calcPr')
    calc.set('calcMode','auto');calc.set('fullCalcOnLoad','1');parts['xl/workbook.xml']=ET.tostring(wb,encoding='utf-8',xml_declaration=True)
    out=io.BytesIO()
    with zipfile.ZipFile(out,'w',zipfile.ZIP_DEFLATED) as z:
        for name,raw in parts.items():z.writestr(name,raw)
    return out.getvalue()

def metadata(a):return {'id':a.id,'title':a.title,'filename':a.filename,'kind':a.kind,'size':a.size,'sha256':a.sha256,'created_at':a.created_at.isoformat(),'download_url':f'/api/files/{a.id}/download','workflow_id':a.workflow_id}

def personalize_leave_application(db,user,wf,source):
    if source.kind!='docx' or 'mẫu đơn xin nghỉ phép' not in (source.title+' '+source.filename).casefold():return source
    document=WordDocument(io.BytesIO(source.content))
    today=datetime.now(ZoneInfo('Asia/Ho_Chi_Minh')).strftime('%d/%m/%Y')
    contact=user.phone or user.email
    department=' / '.join(value for value in (user.department,user.job_title) if value)
    replacements={'Mẫu đơn xin nghỉ phép':'Đơn xin nghỉ phép','[Họ và tên]':user.name,
                  '[dd/mm/yyyy]':today,'[Số điện thoại hoặc email liên hệ]':contact}
    if department:replacements['[Bộ phận và chức danh]']=department
    def paragraphs(container):
        yield from container.paragraphs
        for table in container.tables:
            for row in table.rows:
                for cell in row.cells:yield from paragraphs(cell)
    parts=[document]
    for section in document.sections:
        parts.extend((section.header,section.footer,section.first_page_header,section.first_page_footer,
                      section.even_page_header,section.even_page_footer))
    for paragraph in (paragraph for part in parts for paragraph in paragraphs(part)):
        original=paragraph.text
        updated=original
        for old,new in replacements.items():updated=updated.replace(old,new)
        if 'đây là mẫu tham khảo' in updated.casefold():
            updated='Đơn xin nghỉ phép do nhân viên lập để gửi cấp quản lý xem xét.'
        if updated!=original:
            if paragraph.runs:
                paragraph.runs[0].text=updated
                for run in paragraph.runs[1:]:run.text=''
            else:paragraph.add_run(updated)
    output=io.BytesIO();document.save(output);content=output.getvalue()
    digest=hashlib.sha256(content).hexdigest()
    file=m.GeneratedFile(user_id=user.id,workspace_id=user.workspace_id,workflow_id=wf.id,kind='docx',
        title='Đơn xin nghỉ phép',filename='Don-xin-nghi-phep.docx',content=content,size=len(content),
        sha256=digest,request_hash=hashlib.sha256((source.id+wf.id+user.id).encode()).hexdigest(),
        source={**(source.source or {}),'derived_from_file_id':source.id,'derived_from_title':source.title})
    db.add(file);db.flush()
    audit(db,user,'file.generated',file.id,{'kind':'docx','source':'leave_application','derived_from':source.id,'bytes':len(content),'sha256':digest},wf.id)
    return file

def create_file(db,user,wf,args,kind):
    require(db,user,'agents.run')
    digest=hashlib.sha256(json.dumps(args,ensure_ascii=False,sort_keys=True,allow_nan=False).encode()).hexdigest()
    existing=db.scalar(select(m.GeneratedFile).options(defer(m.GeneratedFile.content)).where(m.GeneratedFile.workflow_id==wf.id,m.GeneratedFile.kind==kind))
    if existing:
        if existing.request_hash!=digest:raise ValueError('Mỗi yêu cầu tạo tối đa một Word và một Excel. Tách các tệp cùng định dạng thành yêu cầu riêng.')
        a=existing
    else:
        title,body,table,finance,source=source_data(db,user,wf,args,kind)
        company=db.get(m.SystemSetting,'company');label=company.value.get('name','Doanh nghiệp') if company else 'Doanh nghiệp'
        if kind=='docx':raw=word(title,body,table,label,source)
        elif finance:
            from .finance_excel import export_workbook
            raw=export_workbook(finance)
        else:raw=workbook(title,table,source)
        if len(raw)>8*1024*1024:raise ValueError('Tệp quá 8 MB. Hãy chia nhỏ nội dung.')
        name=''.join(c for c in unicodedata.normalize('NFD',title.replace('đ','d').replace('Đ','D')) if not unicodedata.combining(c))
        name=re.sub(r'[^a-zA-Z0-9]+','-',name).strip('-')[:110] or 'APBWAS'
        a=m.GeneratedFile(user_id=user.id,workspace_id=user.workspace_id,workflow_id=wf.id,kind=kind,title=title,filename=name+'.'+kind,content=raw,size=len(raw),sha256=hashlib.sha256(raw).hexdigest(),request_hash=digest,source=source)
        db.add(a);db.flush();audit(db,user,'file.generated',a.id,{'kind':kind,'source':source['type'],'bytes':len(raw),'sha256':a.sha256},wf.id)
    old=[f for f in (wf.result or {}).get('files',[]) if f['id']!=a.id]
    files=old+[metadata(a)]
    return {'files':files,'month':a.source.get('month'),'summary':'Đã tạo '+', '.join(f['filename'] for f in files)+'. Bấm nút tải Word hoặc Excel bên dưới. Tệp đã được lưu để tải lại trong hội thoại.'}

def check_access(db,user,a):
    require(db,user,'agents.run')
    if a.source.get('superseded_source'):raise HTTPException(410,'Tệp thuộc nguồn dữ liệu cũ đã được thay thế. Hãy tạo báo cáo mới từ website Nova Commerce.')
    for p in a.source.get('required_permissions',[]):require(db,user,p)
    if a.source.get('document_ids'):
        from .retrieval import allowed_scopes
        for id in a.source['document_ids']:
            doc=db.get(m.Document,id)
            if not doc or doc.workspace_id!=user.workspace_id or doc.scope not in allowed_scopes(user):raise HTTPException(403,'Quyền đọc tài liệu nguồn đã thay đổi.')

@router.get('')
def listing(conversation_id:str='',workflow_id:str='',user=Depends(current_user),db=Depends(get_db)):
    require(db,user,'agents.run')
    query=select(m.GeneratedFile).options(defer(m.GeneratedFile.content)).where(m.GeneratedFile.user_id==user.id,m.GeneratedFile.workspace_id==user.workspace_id)
    if conversation_id:query=query.join(m.Workflow,m.Workflow.id==m.GeneratedFile.workflow_id).where(m.Workflow.conversation_id==conversation_id)
    if workflow_id:query=query.where(m.GeneratedFile.workflow_id==workflow_id)
    rows=[]
    for a in db.scalars(query.order_by(m.GeneratedFile.created_at.desc()).limit(50)):
        try:check_access(db,user,a)
        except HTTPException:continue
        rows.append(metadata(a))
    return {'items':rows}

def accessible_file(db,user,id):
    a=db.scalar(select(m.GeneratedFile).where(m.GeneratedFile.id==id,m.GeneratedFile.workspace_id==user.workspace_id))
    if not a:raise HTTPException(404,'Không tìm thấy tệp trong workspace của bạn.')
    if a.user_id!=user.id:
        requests=db.scalars(select(m.Approval).join(m.Workflow,m.Workflow.id==m.Approval.workflow_id).join(m.User,m.User.id==m.Workflow.user_id).where(
            m.User.workspace_id==user.workspace_id,m.Approval.tool=='approve_document'))
        if not any((request.arguments or {}).get('file_id')==a.id and user.id in (request.arguments or {}).get('target_user_ids',[]) for request in requests):
            raise HTTPException(404,'Tệp chưa được chia sẻ với bạn qua yêu cầu phê duyệt.')
    check_access(db,user,a)
    return a

@router.get('/{id}/download')
def download(id:str,user=Depends(current_user),db=Depends(get_db)):
    a=accessible_file(db,user,id);audit(db,user,'file.downloaded',a.id,{'sha256':a.sha256});db.commit()
    return Response(a.content,media_type=MIMES[a.kind],headers={'Content-Disposition':f'attachment; filename="{a.filename}"','Cache-Control':'private, no-store','X-Content-Type-Options':'nosniff'})

@router.get('/{id}/preview')
def preview(id:str,response:Response,sheet:int=Query(default=0,ge=0),page:int=Query(default=1,ge=1),page_size:int=Query(default=50,ge=10,le=100),user=Depends(current_user),db=Depends(get_db)):
    a=accessible_file(db,user,id)
    from .office_preview import excel,word
    result=excel(a.content,sheet,page,page_size) if a.kind=='xlsx' else word(a.content)
    response.headers['Cache-Control']='private, no-store'
    return {**metadata(a),**result}

@router.put('/{id}/content')
def edit_word(id:str,body:WordEdits,user=Depends(current_user),db=Depends(get_db)):
    a=db.scalar(select(m.GeneratedFile).where(m.GeneratedFile.id==id,m.GeneratedFile.user_id==user.id,m.GeneratedFile.workspace_id==user.workspace_id))
    if not a:raise HTTPException(404,'Không tìm thấy tệp của bạn.')
    check_access(db,user,a)
    if a.kind!='docx':raise HTTPException(422,'Chỉ hỗ trợ sửa trực tiếp tệp Word.')
    if a.sha256!=body.expected_sha256:raise HTTPException(409,'Tệp đã được thay đổi ở nơi khác. Hãy tải lại nội dung mới trước khi sửa tiếp.')
    if not body.paragraphs:raise HTTPException(422,'Chưa có nội dung thay đổi để lưu.')
    if sum(len(text) for text in body.paragraphs.values())>100_000 or any(len(text)>10_000 for text in body.paragraphs.values()):
        raise HTTPException(413,'Nội dung chỉnh sửa quá dài.')
    try:
        document=WordDocument(io.BytesIO(a.content))
        paragraphs=document.paragraphs
        if any(index<0 or index>=len(paragraphs) for index in body.paragraphs):raise HTTPException(422,'Vị trí đoạn văn không hợp lệ.')
        for index,text in body.paragraphs.items():
            paragraph=paragraphs[index]
            first=paragraph.runs[0]._element.rPr if paragraph.runs and paragraph.runs[0]._element.rPr is not None else None
            formatting=copy.deepcopy(first) if first is not None else None
            paragraph.clear()
            run=paragraph.add_run(clean(text))
            if formatting is not None:run._element.insert(0,formatting)
        output=io.BytesIO();document.save(output);raw=output.getvalue()
    except HTTPException:raise
    except Exception:raise HTTPException(422,'Không thể cập nhật nội dung trong tệp Word này.') from None
    if len(raw)>8*1024*1024:raise HTTPException(413,'Tệp sau chỉnh sửa vượt giới hạn 8 MB.')
    a.content=raw;a.size=len(raw);a.sha256=hashlib.sha256(raw).hexdigest()
    audit(db,user,'file.edited',a.id,{'kind':'docx','paragraphs':len(body.paragraphs),'sha256':a.sha256},a.workflow_id)
    db.commit();db.refresh(a)
    return metadata(a)
