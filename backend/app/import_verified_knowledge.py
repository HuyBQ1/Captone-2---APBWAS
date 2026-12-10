"""Explicit import of source-backed operating guides; never auto-seed company policies."""
import hashlib,json,uuid
from pathlib import Path
from sqlalchemy import select
from . import models as m
from .audit import audit
from .db import Session

ASSET=Path(__file__).parent/'assets'/'knowledge-guides.json'
REVIEW_DATE='02/12/2026'


def import_guides(db):
    owner=db.scalar(select(m.User).where(m.User.workspace_id=='primary',m.User.role=='Admin',m.User.active.is_(True),m.User.registration_pending.is_(False)).order_by(m.User.created_at))
    if not owner:raise ValueError('Cần một Admin đang hoạt động trong workspace primary.')
    imported=[]
    for guide in json.loads(ASSET.read_text(encoding='utf-8')):
        id=str(uuid.uuid5(uuid.NAMESPACE_URL,'apbwas:primary:verified-knowledge:v1:'+guide['code']))
        name=f"[{guide['code']}] {guide['title']}.txt"
        reviewed_on=guide.get('reviewed_on',REVIEW_DATE)
        content=f"{guide['title']}\nĐối chiếu chức năng ngày {reviewed_on}.\nNguồn đối chiếu: {', '.join(guide['sources'])}.\n\n{guide['content']}\n"
        raw=content.encode('utf-8');digest=hashlib.sha256(raw).hexdigest()
        existing=db.get(m.Document,id)
        if existing:
            blob=db.get(m.DocumentFile,id)
            if not blob or blob.content!=raw:raise ValueError('Tài liệu đã thay đổi; không tự ghi đè: '+name)
            imported.append({'id':id,'name':name,'created':False,'sha256':digest});continue
        db.add(m.Document(id=id,user_id=owner.id,workspace_id='primary',name=name,scope=guide['scope']))
        db.flush();db.add(m.DocumentFile(document_id=id,content=raw));db.add(m.Job(resource=id,kind='document'))
        audit(db,owner,'document.uploaded',id,{'name':name,'bytes':len(raw),'source_references':guide['sources'],'reviewed_on':reviewed_on,'sha256':digest})
        imported.append({'id':id,'name':name,'created':True,'sha256':digest})
    db.commit()
    return imported


if __name__=='__main__':
    with Session() as db:print(json.dumps({'documents':import_guides(db)},ensure_ascii=False))
