"""Create APBWAS database design by patching a retained Capstone DOCX template."""
import copy,hashlib,json,re,textwrap
from pathlib import Path
from zipfile import ZipFile,ZIP_DEFLATED
from lxml import etree as E
from docx import Document
from PIL import Image,ImageDraw,ImageFont

ROOT=Path(__file__).parent
WORK=ROOT/'template-work'
REF=Path(r'C:/Users/huydd/Downloads/C2SE.46_DatabaseDesign_GENQUIZ_ver1.0.docx')
OUT=ROOT/'C2SE.06_DatabaseDesign_APBWAS_ver1.0.docx'
EXPECTED='2d2d014ad3605661e28d08214387161fd69984fc452e68a57fa49e42b8046601'
assert hashlib.sha256(REF.read_bytes()).hexdigest()==EXPECTED
META=json.loads((ROOT/'schema-metadata.json').read_text(encoding='utf-8'))
TABLES={t['name']:t for t in META}
ORDER=['roles','permissions','users','auth_sessions','conversations','messages','workflows','workflow_steps','tool_executions','workflow_events','products','inventory','sales','documents','document_chunks','approval_requests','approval_decisions','reports','audit_logs','usage_records','system_settings','jobs']
DESC={
'roles':'Role names and JSON permission assignments.',
'permissions':'Catalog of permission codes.',
'users':'Accounts, password hashes, roles and active status.',
'auth_sessions':'Hashed session tokens, owners and expiration times.',
'conversations':'User-owned conversations and business context.',
'messages':'User and assistant messages within conversations.',
'workflows':'Business requests, plans, results and checkpoints.',
'workflow_steps':'Ordered execution steps and their current status.',
'tool_executions':'Tool arguments, outputs and execution duration.',
'workflow_events':'Persistent, globally ordered events for SSE replay.',
'products':'Product SKUs, names, categories and prices in VND.',
'inventory':'Stock quantity, warning threshold and lock version.',
'sales':'Dated sales quantities and recorded revenue in VND.',
'documents':'Document metadata, scope, text and indexing status.',
'document_chunks':'Text excerpts, 384-dimensional vectors and model IDs.',
'approval_requests':'Stock-change proposals, revisions and expiry.',
'approval_decisions':'Review decisions and argument snapshots by revision.',
'reports':'Generated business report snapshots.',
'audit_logs':'Append-only events linked by HMAC SHA256 digests.',
'usage_records':'Recorded token usage by workflow and user.',
'system_settings':'JSON settings, tool toggles and worker heartbeat.',
'jobs':'Durable jobs, execution status and lease deadline.'}
FIELD={
'id':'Unique identifier of the record.','created_at':'Creation timestamp normalized to UTC.',
'name':'Display name.','email':'Email address used for login.','password_hash':'Argon2 password hash; no plaintext password is stored.',
'role':'Role assigned to the user.','permissions':'JSON array of permission codes assigned to the role.',
'active':'Indicates whether the account can use the system.','token_hash':'SHA256 hash of the session token.',
'user_id':'Identifier of the related user.','expires_at':'Expiration timestamp in UTC.','title':'Display title.',
'context':'JSON business context retained for later conversation turns.','conversation_id':'Identifier of the parent conversation.',
'content':'Text content.','request':'Original business request submitted by the user.','status':'Processing status managed by the application.',
'plan':'JSON list of planned tools and their arguments.','result':'Structured JSON result of the workflow.',
'error':'Error message when processing fails.','checkpoint':'Number of completed steps saved for resumption.',
'tokens':'Recorded number of model tokens.','duration_ms':'Execution duration in milliseconds.',
'cancel_requested':'Indicates that cancellation has been requested.','idempotency_key':'Unique key preventing duplicate request creation.',
'deadline':'Workflow processing deadline in UTC.','workflow_id':'Identifier of the related workflow.',
'position':'Position within the ordered parent collection.','tool':'Name of an allowlisted tool.',
'output':'Structured JSON output from tool execution.','arguments':'Structured JSON tool arguments.',
'sequence':'Unique event sequence across all workflows.','type':'Event or report type.','payload':'Structured JSON event details.',
'sku':'Unique stock keeping unit.','category':'Product category stored as text.','price':'Current selling price in VND, without fractional digits.',
'product_id':'Identifier of the related product.','quantity':'Product quantity.','threshold':'Low-stock warning threshold.',
'version':'Optimistic-lock version increased after an accepted inventory update.','date':'Timestamp of the recorded sale.',
'revenue':'Recorded sales revenue in VND, without fractional digits.','scope':'Document visibility scope: all or an allowed role.',
'path':'Storage path of the source file; the file is held in uploads.','chunks':'Number of indexed document chunks.',
'document_id':'Identifier of the source document.','page':'Source page number when available; otherwise NULL.',
'embedding':'384-dimensional vector; SQLite tests use JSON instead.','model':'Identifier of the vector model or lexical encoder.',
'revision':'Revision number of the approval request.','approved_revision':'Revision actually approved, if any.',
'reason':'Reason associated with the request or decision.','approval_id':'Identifier of the approval request.',
'decision':'Reviewer action: approved, rejected or revision.','data':'Structured JSON report snapshot.',
'actor':'User ID or system actor label; not a foreign key.','event':'Audit event code.',
'resource':'Resource identifier interpreted by the application; not a foreign key.',
'correlation_id':'Correlation identifier linking related operations; not a foreign key.',
'previous_hash':'HMAC digest of the previous audit record.','hash':'HMAC digest of the current audit record.',
'key':'Unique setting name.','value':'JSON setting value.','kind':'Background job type, such as workflow or document.',
'lease_until':'Lease deadline used to reclaim interrupted running jobs.'}
SPECIAL={('roles','name'):'Role name used as the primary key.',('permissions','name'):'Permission code used as the primary key.',
('messages','role'):'Message role, such as user or assistant.',('document_chunks','content'):'Extracted text excerpt used for retrieval.',
('approval_decisions','arguments'):'JSON snapshots of arguments before and after the decision.',
('approval_requests','arguments'):'JSON proposal including product_id, quantity, before and inventory version.',
('inventory','product_id'):'Product identifier and primary key; at most one inventory row per product.'}

ns={'w':'http://schemas.openxmlformats.org/wordprocessingml/2006/main','r':'http://schemas.openxmlformats.org/officeDocument/2006/relationships'}
W=ns['w'];q=lambda s:'{'+W+'}'+s
source=Document(REF)
with ZipFile(REF) as z:parts={n:z.read(n) for n in z.namelist()}
root=E.fromstring(parts['word/document.xml']);body=root.find('w:body',ns)
oldbody=list(body);finalsect=copy.deepcopy(body[-1]);sectionbreak=copy.deepcopy(oldbody[34])
for x in list(body):body.remove(x)

def clean_ids(node):
    for el in list(node.iter()):
        if E.QName(el).localname in ('bookmarkStart','bookmarkEnd','proofErr'):
            if el.getparent() is not None:el.getparent().remove(el)
    return node

def settext(p,text):
    rpr=p.find('w:r/w:rPr',ns)
    rpr=copy.deepcopy(rpr) if rpr is not None else None
    for el in list(p):
        if el.tag!=q('pPr'):p.remove(el)
    r=E.SubElement(p,q('r'))
    if rpr is not None:r.append(rpr)
    for i,line in enumerate(str(text).split('\n')):
        if i:E.SubElement(r,q('br'))
        t=E.SubElement(r,q('t'));t.set('{http://www.w3.org/XML/1998/namespace}space','preserve');t.text=line
    return p

def para(text='',pattern=86):
    p=clean_ids(copy.deepcopy(source.paragraphs[pattern]._p));settext(p,text)
    pr=p.find('w:pPr',ns)
    if pr is not None:
        for tag in ['numPr','sectPr','pageBreakBefore']:
            for child in pr.findall('w:'+tag,ns):pr.remove(child)
    return p

pending_pagebreak=False
def add(text='',pattern=86):
    global pending_pagebreak
    p=para(text,pattern)
    if pending_pagebreak:
        pr=p.find('w:pPr',ns)
        if pr is None:pr=E.SubElement(p,q('pPr'))
        E.SubElement(pr,q('pageBreakBefore'))
        pending_pagebreak=False
    body.append(p);return p
def heading(text,level=1):return add(text,85 if level==1 else 87)
def pagebreak():
    global pending_pagebreak
    pending_pagebreak=True
def caption(text,kind='table'):
    p=add(text,105 if kind=='table' else 112)
    if kind=='table':
        pr=p.find('w:pPr',ns)
        if pr is None:pr=E.SubElement(p,q('pPr'))
        E.SubElement(pr,q('keepNext'))
    return p

def fillcell(tc,text):
    p=tc.find('w:p',ns)
    if p is None:p=E.SubElement(tc,q('p'))
    for other in list(tc):
        if other.tag not in (q('tcPr'),q('p')):tc.remove(other)
    for other in tc.findall('w:p',ns)[1:]:tc.remove(other)
    settext(p,text)

    if '\n' in str(text):
        pr=p.find('w:pPr',ns)
        if pr is None:pr=E.SubElement(p,q('pPr'))
        jc=pr.find('w:jc',ns)
        if jc is None:jc=E.SubElement(pr,q('jc'))
        jc.set(q('val'),'left')

def clone_table(pattern,rows,widths=None):
    tbl=clean_ids(copy.deepcopy(source.tables[pattern]._tbl))
    templates=tbl.findall('w:tr',ns)
    for tr in templates:tbl.remove(tr)
    for i,values in enumerate(rows):
        tr=copy.deepcopy(templates[0 if i==0 else min(1,len(templates)-1)])
        for h in tr.findall('w:trPr/w:trHeight',ns):h.getparent().remove(h)
        for tc,text in zip(tr.findall('w:tc',ns),values):fillcell(tc,text)
        if i==0:
            pr=tr.find('w:trPr',ns)
            if pr is None:pr=E.SubElement(tr,q('trPr'))
            if pr.find('w:tblHeader',ns) is None:E.SubElement(pr,q('tblHeader'))
            for p in tr.findall('w:tc/w:p',ns):
                ppr=p.find('w:pPr',ns)
                if ppr is None:ppr=E.SubElement(p,q('pPr'))
                E.SubElement(ppr,q('keepNext'))
        pr=tr.find('w:trPr',ns)
        if pr is None:pr=E.SubElement(tr,q('trPr'))
        E.SubElement(pr,q('cantSplit'))
        tbl.append(tr)
    if widths:
        grid=tbl.find('w:tblGrid',ns)
        for child in list(grid):grid.remove(child)
        for width in widths:E.SubElement(grid,q('gridCol')).set(q('w'),str(width))
        for tr in tbl.findall('w:tr',ns):
            for tc,width in zip(tr.findall('w:tc',ns),widths):
                tcpr=tc.find('w:tcPr',ns)
                if tcpr is None:tcpr=E.SubElement(tc,q('tcPr'))
                tcw=tcpr.find('w:tcW',ns)
                if tcw is None:tcw=E.SubElement(tcpr,q('tcW'))
                tcw.set(q('w'),str(width));tcw.set(q('type'),'dxa')
        pr=tbl.find('w:tblPr',ns);tw=pr.find('w:tblW',ns)
        tw.set(q('w'),str(sum(widths)));tw.set(q('type'),'dxa')
        for indent in pr.findall('w:tblInd',ns):pr.remove(indent)
    body.append(tbl);return tbl

def update_existing_table(t,updates,remove_rows=()):
    tbl=clean_ids(copy.deepcopy(source.tables[t]._tbl));rows=tbl.findall('w:tr',ns)
    for (row,col),text in updates.items():fillcell(rows[row].findall('w:tc',ns)[col],text)
    for i in sorted(remove_rows,reverse=True):tbl.remove(rows[i])
    body.append(tbl)

# Retain and rewrite the real cover, including its university logo and frame.
cover_changes={6:'C2SE.06',8:'Version 1.0',9:'Date: October 31st, 2026',11:'APBWAS',
12:'AI-Powered Business Workflow Automation System',14:'Huy, Dương Gia',15:'Hieu, Ho Cong',16:'Trieu, Nguyen Hoang',17:'Chau, Nguyen Thi Quynh',21:'ThS. Nguyen Trung Thuan'}
for i in range(30):
    if i==18:continue
    p=copy.deepcopy(source.paragraphs[i]._p)
    if i in cover_changes:settext(p,cover_changes[i])
    body.append(p)
pagebreak();add('PROJECT INFORMATION',30)
project_updates={(0,1):'APBWAS',(1,1):'AI Agent – AI-Powered Business Workflow Automation System',
(2,1):'Aug 23rd, 2026',(2,3):'Dec 25th, 2026',(4,1):'ThS. Nguyen Trung Thuan',
(5,1):'Huy, Dương Gia\nEmail: Huyddccja@gmail.com\nTel: 0822246977',
(7,1):'',
(9,0):'28211101658',(9,1):'Huy, Dương Gia',(9,2):'Huyddccja@gmail.com',(9,3):'0822246977',
(10,0):'28218039169',(10,1):'Hieu, Ho Cong',(10,2):'hieuhoconghieu40@gmail.com',(10,3):'0923385939',
(11,0):'28211131565',(11,1):'Trieu, Nguyen Hoang',(11,2):'trieunguyen98765432@gmail.com',(11,3):'0834119787',
(12,0):'28209038262',(12,1):'Chau, Nguyen Thi Quynh',(12,2):'nguyenthiquynhchau2004@gmail.com',(12,3):'0905912088'}
update_existing_table(0,project_updates,(13,))
body.append(sectionbreak)
add('DOCUMENT APPROVALS',32);add('The following signatures are required for approval of this document.',33)
members=['Huy, Dương Gia\nStudent ID: 28211101658\nScrum Master',
         'Chau, Nguyen Thi Quynh\nStudent ID: 28209038262\nProduct Owner',
         'Hieu, Ho Cong\nStudent ID: 28218039169\nTeam Member',
         'Trieu, Nguyen Hoang\nStudent ID: 28211131565\nTeam Member']
update_existing_table(1,{(i,0):v for i,v in enumerate(members)},(4,))
pagebreak();add('DOCUMENT NAME',38)
update_existing_table(2,{(1,1):'C2SE.06 Project Team',(2,1):'Project Team',(3,0):'Date',(3,1):'October 31st, 2026',(3,3):OUT.name})
add('')
add('REVISION HISTORY',40)
clone_table(3,[['Version','Date','Comments','Author'],['1.0','October 31st, 2026','Initial APBWAS database design','C2SE.06 Project Team']])

def toc(title,instruction,pattern):
    pagebreak();add(title,pattern)
    p=E.Element(q('p'));r=E.SubElement(p,q('r'));field=E.SubElement(r,q('fldChar'));field.set(q('fldCharType'),'begin')
    r=E.SubElement(p,q('r'));t=E.SubElement(r,q('instrText'));t.set('{http://www.w3.org/XML/1998/namespace}space','preserve');t.text=instruction
    r=E.SubElement(p,q('r'));field=E.SubElement(r,q('fldChar'));field.set(q('fldCharType'),'separate')
    r=E.SubElement(p,q('r'));E.SubElement(r,q('t')).text='Update field to display the current list.'
    r=E.SubElement(p,q('r'));field=E.SubElement(r,q('fldChar'));field.set(q('fldCharType'),'end');body.append(p)
toc('TABLE OF CONTENTS',' TOC \\o "1-2" \\h \\z \\u ',77)
toc('LIST OF TABLES',' TOC \\h \\z \\t "Table,1" ',82)
toc('LIST OF FIGURES',' TOC \\h \\z \\t "Figrure,1" ',82)

pagebreak();heading('1. Introduction')
add('This document defines the database design for APBWAS, an AI-powered business workflow automation system. It describes the entities, relationships, fields and constraints used to store user accounts, business requests, product information, documents, approval decisions and execution history.')
heading('1.1. Purpose',2)
add('The design provides a common reference for implementing, reviewing and testing data storage. It supports reliable product queries, traceable Agent execution and controlled inventory updates. It describes the current source implementation: 22 application tables, 143 columns and 21 foreign keys.')
heading('1.2. Scope',2)
for text in ['User and access management: accounts, role permissions and expiring authentication sessions.',
             'Agent execution: conversations, messages, structured workflow plans, tool results, checkpoints and replayable events.',
             'Business data: product catalog, current inventory, sales records and generated report snapshots.',
             'Knowledge retrieval: source documents, visibility scopes, text chunks and 384-dimensional embeddings.',
             'Governance and operations: approval requests, revision history, audit logs, token usage, settings and durable background jobs.']:
    add(text,91)
heading('1.3. Introduction to PostgreSQL',2)
add('PostgreSQL 16 is the relational database used by APBWAS. SQLAlchemy defines the object mappings and Alembic manages schema changes. The pgvector extension stores VECTOR(384) embeddings and supports cosine-distance retrieval through an HNSW index. SQLite is used for isolated tests, with JSON in place of vector columns.')
add('Identifiers use VARCHAR(36) values generated as UUID v4 by the application, except audit_logs.id, which is an auto-incrementing integer. Timestamps are normalized to UTC and mapped to TIMESTAMP WITH TIME ZONE. Monetary values use NUMERIC(15,0) and represent VND. JSON fields are mapped as JSON, not JSONB.')

pagebreak();heading('2. Database Diagram');heading('2.1. Table Overview',2)
caption('Table 1. Table Description')
clone_table(4,[['No','Table Name','Short Description']]+[[str(i),name,DESC[name]] for i,name in enumerate(ORDER,1)],[600,2600,5860])

FONT='C:/Windows/Fonts/times.ttf'
def draw_conceptual():
    img=Image.new('RGB',(1800,1900),'white');d=ImageDraw.Draw(img)
    f=ImageFont.truetype(FONT,31);sm=ImageFont.truetype(FONT,26)
    def entity(x,y,label,attributes):
        d.rectangle((x,y,x+360,y+90),outline='black',width=3);d.text((x+15,y+25),label,font=f,fill='black')
        for i,a in enumerate(attributes):
            cx=x+70+i*205;cy=y-80
            d.line((cx,cy+32,x+180,y),fill='black',width=2)
            d.ellipse((cx-100,cy-32,cx+100,cy+32),outline='black',width=2)
            d.text((cx-d.textlength(a,font=sm)/2,cy-15),a,font=sm,fill='black')
    def relation(y,left,right,label,attrs_left,attrs_right,multiplicity='1 : N'):
        entity(80,y,left,attrs_left);entity(1310,y,right,attrs_right)
        cx=875;cy=y+45
        d.line((440,cy,cx-155,cy),fill='black',width=2);d.line((cx+155,cy,1310,cy),fill='black',width=2)
        d.polygon([(cx,cy-65),(cx+155,cy),(cx,cy+65),(cx-155,cy)],outline='black',width=3)
        d.text((cx-d.textlength(label,font=sm)/2,cy-16),label,font=sm,fill='black')
        d.text((1110,cy-40),multiplicity,font=sm,fill='black')
    relation(170,'users','conversations','owns',['id','email'],['id','title'])
    relation(480,'users','workflows','requests',['id','role'],['id','status'])
    relation(790,'workflows','approval_requests','proposes',['id','request'],['id','revision'],'1 : 0..1')
    relation(1100,'products','inventory','has stock',['id','sku'],['product_id','quantity'],'1 : 0..1')
    relation(1410,'products','sales','records',['id','price'],['id','revenue'])
    relation(1720,'documents','document_chunks','contains',['id','scope'],['id','embedding'])
    path=WORK/'conceptual.png';img.save(path);return path

physical_groups=[['roles','permissions','users','auth_sessions','conversations','messages'],
                 ['workflows','workflow_steps','tool_executions','workflow_events','reports','usage_records'],
                 ['products','inventory','sales','documents','document_chunks'],
                 ['approval_requests','approval_decisions','audit_logs','system_settings','jobs']]
def physical_diagram(names,number):
    positions={};y=45
    for offset in range(0,len(names),2):
        row=names[offset:offset+2]
        for i,name in enumerate(row):positions[name]=(70+i*900,y)
        y+=max(95+len(TABLES[name]['columns'])*46 for name in row)+100
    img=Image.new('RGB',(1800,y),'white');d=ImageDraw.Draw(img)
    small=ImageFont.truetype(FONT,35);title=ImageFont.truetype(FONT,39)
    for name in names:
        x,sy=positions[name]
        for i,c in enumerate(TABLES[name]['columns']):
            for fk in c['fks']:
                parent=fk['target'].split('.')[0]
                if parent not in positions:continue
                px,py=positions[parent]
                start=(x if x>px else x+790,sy+92+i*46)
                if x==px:
                    lane=25 if x<900 else 1770
                    start=(x if x<900 else x+790,sy+92+i*46)
                    end=(px if x<900 else px+790,py+37)
                else:
                    lane=905
                    end=(px+790 if px<x else px,py+37)
                d.line([start,(lane,start[1]),(lane,end[1]),end],fill='#53616C',width=3)
                direction=1 if end[0]>lane else -1
                d.polygon([end,(end[0]-direction*14,end[1]-8),(end[0]-direction*14,end[1]+8)],fill='#53616C')
    for name in names:
        x,y=positions[name];t=TABLES[name];width=790;height=95+len(t['columns'])*46
        d.rectangle((x,y,x+width,y+height),outline='black',width=3)
        d.rectangle((x,y,x+width,y+65),fill='#ECECEC',outline='black',width=3)
        d.text((x+15,y+15),name,font=title,fill='black')
        for i,c in enumerate(t['columns']):
            mark='PK' if c['pk'] else 'FK' if c['fks'] else 'UQ' if c['unique'] else ''
            typ=c['type'].replace('TIMESTAMP WITH TIME ZONE','TIMESTAMPTZ')
            d.text((x+12,y+82+i*46),mark,font=small,fill='black')
            d.text((x+80,y+82+i*46),c['name'],font=small,fill='black')
            d.text((x+500,y+82+i*46),typ,font=small,fill='black')
    path=WORK/f'physical-{number}.png';img.save(path);return path

relationships=E.fromstring(parts['word/_rels/document.xml.rels'])
rel_ns='http://schemas.openxmlformats.org/package/2006/relationships'
image_template=copy.deepcopy(source.inline_shapes[1]._inline.getparent().getparent())
new_media={};imagecount=0
def image(path,width=6.15):
    global imagecount
    imagecount+=1;rid=f'rIdAPBWASImage{imagecount}'
    media=f'apbwas-diagram-{imagecount}.png'
    rel=E.SubElement(relationships,'{'+rel_ns+'}Relationship');rel.set('Id',rid);rel.set('Type',ns['r']+'/image');rel.set('Target','media/'+media)
    new_media['word/media/'+media]=Path(path).read_bytes()
    p=E.Element(q('p'));pr=E.SubElement(p,q('pPr'));E.SubElement(pr,q('jc')).set(q('val'),'center')
    run=copy.deepcopy(image_template)
    for blip in run.xpath('.//*[local-name()="blip"]'):blip.set('{'+ns['r']+'}embed',rid)
    iw,ih=Image.open(path).size;cx=int(width*914400);cy=int(cx*ih/iw)
    for ext in run.xpath('.//*[local-name()="extent" or local-name()="ext"]'):
        if ext.get('cx') is not None:ext.set('cx',str(cx));ext.set('cy',str(cy))
    for dp in run.xpath('.//*[local-name()="docPr"]'):dp.set('id',str(100+imagecount));dp.set('name',media)
    p.append(run);body.append(p)

pagebreak();heading('2.2. Entity Relationship Diagram',2)
add('The conceptual view below shows the principal business relationships. Rectangles represent entities, ellipses show selected attributes, and diamonds show relationships. Repeated entity names refer to the same entity. The following physical views and relationship matrix cover the complete implemented schema.')
image(draw_conceptual(),6.0);caption('Figure 1. Entity Relationship Diagram','figure')
for i,names in enumerate(physical_groups,1):
    pagebreak()
    if i==1:heading('2.3. Table Relationship Diagram',2)
    else:add('Table Relationship Diagram continued')
    add(['Identity and conversations','Workflow execution and reporting','Business data and document retrieval','Approvals and operations'][i-1])
    image(physical_diagram(names,i),5.9)
    caption(f'Figure {i+1}. Table Structure Diagram Part {i}','figure')
    add('PK = primary key; FK = foreign key; UQ = unique. Arrows link foreign keys to parent tables shown in this part. The matrix lists all destinations, including tables in other parts. Proximity alone does not imply a relationship.')
pagebreak();heading('2.4. Foreign Key Relationship Matrix',2)
caption('Table 2. Foreign Key Relationships')
relrows=[['Id','Child table','FK column','Parent column','Delete rule']];idx=0
for name in ORDER:
    for c in TABLES[name]['columns']:
        for fk in c['fks']:
            idx+=1;relrows.append([str(idx),name,c['name'],fk['target'],fk['ondelete'] or 'NO ACTION'])
clone_table(5,relrows,[500,2300,1900,2800,1560])

pagebreak();heading('3. Database Design')
add('The dictionary describes all 143 columns using the implemented PostgreSQL types. NOT NULL and NULL refer to database nullability. Status labels, tool names and JSON structures are primarily validated by the application; they are not PostgreSQL ENUM types. Defaults mentioned in descriptions are supplied by the ORM unless explicitly stated as server defaults.')
for number,name in enumerate(ORDER,1):
    heading(f'3.{number}. {name.upper()} table',2)
    caption(f'Table {number+2}. {name.upper()} table description')
    rows=[['Id','Field','Type','Constraint','Description']]
    for i,c in enumerate(TABLES[name]['columns'],1):
        flags=[]
        if c['pk']:flags.append('PK')
        if c['fks']:flags.append('FK')
        if c['unique']:flags.append('Unique')
        flags.append('NULL' if c['nullable'] else 'Not Null')
        typ=c['type'].replace('TIMESTAMP WITH TIME ZONE','TIMESTAMP\nWITH TIME\nZONE')
        typ=typ.replace('VARCHAR(','VARCHAR\n(').replace('NUMERIC(','NUMERIC\n(')
        explanation=SPECIAL.get((name,c['name']),FIELD.get(c['name'],'Business value.'))
        if c['default'] is not None:
            default=c['default']
            default={'UTC hiện tại':'current UTC time','do ứng dụng tạo':'[]' if c['name'] in ('plan','permissions') else '{}','UUID v4':'UUID v4','':'empty string'}.get(default,default)
            if c['name']=='reason' and name=='approval_requests':default='inventory approval reason'
            explanation+=' ORM default: '+default+'.'
        if name=='audit_logs' and c['name']=='id':explanation+=' Auto-incrementing integer.'
        rows.append([str(i),c['name'],typ,', '.join(flags),explanation])
    clone_table(5,rows,[550,2250,1800,1450,3010])
    t=TABLES[name]
    if t['constraints']:add('Additional constraints: '+'; '.join(t['constraints'])+'.')
    if t['indexes']:
        cols=[s[s.find('('):] for s in t['indexes']]
        add('Explicit indexes: '+', '.join(cols)+'. Primary-key and UNIQUE constraints also provide supporting indexes.')

heading('3.23. Integrity and Transaction Rules',2)
add('The only explicit CHECK in the current mapping is inventory.quantity >= 0. Additional non-negative price, revenue, sales quantity and threshold checks are recommended before extending write paths; they are not present constraints. roles.permissions is JSON, so permission-catalog consistency is enforced by application logic rather than a junction-table foreign key.')
add('An inventory proposal does not update stock. A valid decision locks the approval and workflow, checks the request revision and expiry, and updates inventory only when its version matches the proposed version. The update increments version. The stock change, decision, audit and workflow state are committed in the decision transaction.')
add('PostgreSQL Agent reads use READ ONLY transactions and a 2500 ms statement timeout. Report creation and workflow creation use unique keys for idempotency. Worker jobs use FOR UPDATE SKIP LOCKED and expiring leases; arbitrary external tool calls are not guaranteed exactly once.')
add('Migration 0001 adds the document_chunks HNSW cosine index and a trigger preventing row UPDATE or DELETE on audit_logs. The audit chain uses HMAC SHA256 and an advisory transaction lock. The trigger does not block TRUNCATE or replace database privilege controls. Migration 0002 adds approval_decisions.arguments when missing; its upgrade path may give that column an empty-JSON server default, while a fresh metadata-based creation does not.')

pagebreak();heading('4. Hardware and Software Requirements')
add('The components below describe the APBWAS implementation. Hardware capacity is a proposed baseline for a local demonstration, not a measured production minimum. Production sizing must be established through workload and retrieval-index testing.')
caption('Table 25. Hardware and Software Requirements')
clone_table(4,[['No','Table Name','Short Description'],
['1','Database','PostgreSQL 16; pgvector extension; SQLite for isolated tests.'],
['2','Backend','Python 3.12, FastAPI, SQLAlchemy 2, Alembic and a Python worker.'],
['3','Frontend','React, TypeScript, Vite and Tailwind CSS; Nginx serves the production build.'],
['4','Cache and runtime','Redis 7.4 and Docker Compose; durable jobs remain in PostgreSQL.'],
['5','AI integration','Configurable server-side model provider. Document vectors require a compatible 384-dimensional encoder; lexical mode is explicitly supported.'],
['6','Suggested demo host','64-bit development computer; 4 CPU cores, 8 GB RAM and 10 GB free storage as a starting point. Verify actual Docker memory and file growth.'],
['7','Client','A current browser with JavaScript enabled and access to the application endpoint.']],[600,2200,6260])
heading('4.1. Deployment and Backup',2)
add('Deploy schema changes using alembic upgrade head from backend. New schema changes require explicit migrations; editing the ORM alone does not update a database that has already applied revision 0001. The alembic_version infrastructure table is not included in the 22 application tables.')
add('Back up PostgreSQL, the uploads storage and the audit signing key through separate protected procedures. Restore into an isolated environment, validate foreign keys, verify the audit chain and test product lookup and inventory approval. Recovery objectives and retention periods are operational decisions and are not defined by the current application schema.')

body.append(finalsect)
# Preserve all opaque parts and the reference styles; only patch intended text/diagram parts.
parts['word/document.xml']=E.tostring(root,xml_declaration=True,encoding='UTF-8',standalone=True)
parts['word/_rels/document.xml.rels']=E.tostring(relationships,xml_declaration=True,encoding='UTF-8',standalone=True)
for name in ['word/footer1.xml','word/header1.xml','word/header2.xml']:
    parts[name]=parts[name].replace(b'C1SE.65',b'C2SE.06')
core=E.fromstring(parts['docProps/core.xml'])
for element in core:
    if E.QName(element).localname=='title':element.text='APBWAS Database Design'
    if E.QName(element).localname in ('creator','lastModifiedBy'):element.text='C2SE.06 Project Team'
parts['docProps/core.xml']=E.tostring(core,xml_declaration=True,encoding='UTF-8',standalone=True)
parts.update(new_media)
with ZipFile(OUT,'w',ZIP_DEFLATED) as z:
    for n,data in parts.items():z.writestr(n,data)
baseline=json.loads((WORK/'reference-inventory.json').read_text())
allowed={'word/document.xml','word/_rels/document.xml.rels','docProps/core.xml','word/footer1.xml','word/header1.xml','word/header2.xml'}
assert all(hashlib.sha256(parts[n]).hexdigest()==v['sha256'] for n,v in baseline.items() if n not in allowed)
assert hashlib.sha256(REF.read_bytes()).hexdigest()==EXPECTED
print('Saved',OUT)
print('Preserved unchanged template parts:',len(baseline)-len(allowed))
