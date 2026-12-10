from pathlib import Path
from io import BytesIO
import math,re,unicodedata
from sqlalchemy import select, delete, text
from .models import Document, DocumentChunk, DocumentFile
from .provider import embed, model_id

def allowed_scopes(user):
    return ['all',user.role] + (['Manager','Employee'] if user.role == 'Admin' else [])

def word_text(source):
    from docx import Document as Docx
    from docx.oxml.ns import qn
    word=Docx(source)
    paragraphs=[''.join(t.text or '' for t in p.iter(qn('w:t'))).strip()
                for p in word.element.body.iter(qn('w:p'))]
    return '\n'.join(p for p in paragraphs if p)

_STOP_WORDS=set('''a ai ấy ba bạn bằng bao bảo bởi cả các cái cần càng chỉ chính cho chứ chưa có cũng của cùng cứ đã đang đây để đến đều điều đó được gì gìn hang hai hay hết hỏi khi không là lại lần lắm lấy lên liên mà mỗi một một ít mới nào nay này nếu như những nữa ở phải qua quá ra rằng rất sau sẽ so sự tại theo thì trong trả trên từ từng và vào vẫn về với vừa vì xin ý'''.split())

def _tokens(value):
    plain=''.join(c for c in unicodedata.normalize('NFD',str(value).lower()) if not unicodedata.combining(c))
    return {token for token in re.findall(r'[a-z0-9]{2,}',plain) if token not in _STOP_WORDS and len(token)>1}

def search(db,user,query,document_ids=None):
    if document_ids==[]:return []
    plain_query=''.join(c for c in unicodedata.normalize('NFD',str(query).lower()) if not unicodedata.combining(c)).replace('đ','d')
    annual_leave_query=bool(re.search(r'\bnghi\b.{0,24}\b(?:nam|annual)\b|\bannual leave\b',plain_query))
    vector = embed(query+' (nghỉ phép năm)' if annual_leave_query else query)
    filters=[Document.status == 'indexed',Document.workspace_id==user.workspace_id,
             Document.scope.in_(allowed_scopes(user)),DocumentChunk.model == model_id()]
    if document_ids is not None:filters.extend([Document.id.in_(document_ids),Document.workspace_id==user.workspace_id])
    base = select(DocumentChunk,Document).join(Document,Document.id == DocumentChunk.document_id).where(*filters)
    if db.bind.dialect.name == 'postgresql':
        db.execute(text("SET LOCAL statement_timeout = '2500ms'"))
        # Knowledge libraries are small enough for exact ranking. A narrow HNSW
        # candidate set can omit the most relevant section of a long document,
        # which made policy answers miss explicit rules present in the source.
        distance = DocumentChunk.embedding.cosine_distance(vector)
        rows = db.execute(base.add_columns(distance.label('distance')).order_by(distance + 0.0).limit(20)).all()
        semantic = [(chunk,doc,1-float(dist)) for chunk,doc,dist in rows]
    else:
        semantic = [(c,d,sum(a*b for a,b in zip(c.embedding,vector))) for c,d in db.execute(base).all()]
        semantic = sorted(semantic,key=lambda x:x[2],reverse=True)[:20]

    # Mix semantic similarity with exact keyword coverage. Embeddings alone can
    # return a neighboring policy section (or a similarly named document) while
    # missing the paragraph that contains the answer.
    query_terms=_tokens(query)
    # Common employee phrasing uses “nghỉ hằng năm” while the policy calls it
    # “nghỉ phép năm”; include the document's canonical term in lexical ranking.
    if annual_leave_query:
        query_terms.update({'nghi','phep','nam'})
    rows=db.execute(select(DocumentChunk.id,DocumentChunk.content,DocumentChunk.document_id,
                           DocumentChunk.page,DocumentChunk.position,Document.name)
                    .join(Document,Document.id==DocumentChunk.document_id).where(*filters).limit(5000)).all()
    tokenized=[_tokens(row.content) for row in rows]
    document_frequency={term:sum(1 for tokens in tokenized if term in tokens) for term in query_terms}
    idf={term:math.log((len(rows)+1)/(frequency+1))+1 for term,frequency in document_frequency.items()}
    total_weight=sum(idf.values()) or 1
    candidates={}
    for chunk,doc,score in semantic:
        candidates[chunk.id]={'chunk_id':chunk.id,'document_id':doc.id,'name':doc.name,'content':chunk.content,
                             'page':chunk.page,'position':chunk.position,'rank':float(score),'semantic':float(score)}
    for row,row_terms in zip(rows,tokenized):
        matched=row_terms&query_terms
        lexical=sum(idf[t] for t in matched)/total_weight if matched else 0
        if not lexical:continue
        item=candidates.get(row.id)
        if item is None:item={'chunk_id':row.id,'document_id':row.document_id,'name':row.name,
                              'content':row.content,'page':row.page,'position':row.position,'semantic':0.0}
        item['lexical']=lexical
        item['rank']=item['semantic']+0.42*lexical
        candidates[row.id]=item

    # First choose relevant passages, then keep up to two distinct anchors per
    # document. The neighboring chunks are attached below so split paragraphs
    # and answers just outside a chunk boundary remain available to synthesis.
    ranked_chunks=sorted((item for item in candidates.values() if item['rank']>=0.12),
                         key=lambda item:item['rank'],reverse=True)
    anchors_by_document={}
    for item in ranked_chunks:
        anchors=anchors_by_document.setdefault(item['document_id'],[])
        if len(anchors)<2 and all(abs(item['position']-a['position'])>1 for a in anchors):
            if not anchors or item['rank']>=anchors[0]['rank']-0.12:anchors.append(item)
    ranked=sorted((anchors[0] for anchors in anchors_by_document.values()),key=lambda item:item['rank'],reverse=True)
    if not ranked:return []
    # Scores far below the best match are weak matches, not useful citations.
    relevance_floor=max(0.20,ranked[0]['rank']-0.24)
    output=[]
    for item in ranked:
        if item['rank']<relevance_floor or len(output)>=3:continue
        anchors=anchors_by_document[item['document_id']]
        positions={p for anchor in anchors for p in range(max(0,anchor['position']-1),anchor['position']+2)}
        adjacent=db.execute(select(DocumentChunk.position,DocumentChunk.content,DocumentChunk.page)
                            .where(DocumentChunk.document_id==item['document_id'],DocumentChunk.position.in_(positions))
                            .order_by(DocumentChunk.position)).all()
        content='\n'.join(part.content for part in adjacent)
        output.append({'chunk_id':item['chunk_id'],'document_id':item['document_id'],'name':item['name'],
                       'content':content or item['content'],'page':item['page'],'score':round(item['rank'],3),
                       'matched_chunks':len(adjacent)})
    return output

def index_document(db,doc):
    doc.status = 'processing'
    db.commit()
    blob=db.get(DocumentFile,doc.id)
    if blob or doc.path:
        suffix=Path(doc.name if blob else doc.path).suffix.lower()
        source=BytesIO(blob.content) if blob else Path(doc.path)
        if suffix == '.pdf':
            from pypdf import PdfReader
            pages = [(i+1,p.extract_text() or '') for i,p in enumerate(PdfReader(source).pages)]
        elif suffix == '.docx':
            # The procedure's main content may be in tables. Preserve body order,
            # including cell paragraphs; Document.paragraphs alone drops tables.
            pages = [(None,word_text(source))]
        else:
            pages = [(None,blob.content.decode('utf-8') if blob else source.read_text(encoding='utf-8'))]
    else:
        pages = [(None,doc.content)]
    if sum(len(text) for _,text in pages)>2_000_000:
        raise ValueError('Nội dung trích xuất vượt 2 triệu ký tự; hãy chia tài liệu.')
    if not any(text.strip() for _,text in pages):
        raise ValueError('Không trích xuất được văn bản. PDF scan cần OCR (chưa hỗ trợ).')
    db.execute(delete(DocumentChunk).where(DocumentChunk.document_id == doc.id))
    count = 0
    for page,text in pages:
        for offset in range(0,len(text),850):
            chunk = text[offset:offset+1000].strip()
            if chunk:
                db.add(DocumentChunk(document_id=doc.id,content=chunk,page=page,position=count,embedding=embed(chunk),model=model_id()))
                count += 1
    doc.content = '\n'.join(text for _,text in pages)
    doc.chunks = count
    doc.status = 'indexed'
    doc.error = None
    db.commit()
