import json
from sqlalchemy import select,func
from app import models as m
from app.import_verified_knowledge import import_guides,ASSET
from app.retrieval import index_document,search


def test_guides_are_sourced_idempotent_and_preserve_uploaded_policy(env):
    _,factory,users,_=env
    with factory() as db:
        policy=m.Document(name='Nghi Phep.docx',user_id=users['Admin'],scope='all',content='Nhân viên được nghỉ phép 5 ngày trong 1 tháng',status='indexed')
        db.add(policy);db.commit()
        first=import_guides(db);second=import_guides(db)
        assert len(first)==8 and all(d['created'] for d in first)
        assert not any(d['created'] for d in second)
        assert db.scalar(select(func.count()).select_from(m.Document))==9
        assert db.get(m.Document,policy.id).content=='Nhân viên được nghỉ phép 5 ngày trong 1 tháng'
        for item in first:
            doc=db.get(m.Document,item['id']);blob=db.get(m.DocumentFile,doc.id)
            text=blob.content.decode('utf-8')
            assert 'Nguồn đối chiếu:' in text
            assert all(term not in text.lower() for term in ('dữ liệu mẫu','giả lập','demo@','sk-','nova_'))
            index_document(db,doc)
        assert all(db.get(m.Document,d['id']).status=='indexed' for d in first)
        employee=search(db,db.get(m.User,users['Employee']),'khôi phục mật khẩu email đăng nhập')
        assert any('APBWAS-KB-002' in r['name'] for r in employee)
        employee=search(db,db.get(m.User,users['Employee']),'doanh thu giá vốn lợi nhuận vận hành')
        restricted={d['id'] for d in first if db.get(m.Document,d['id']).scope=='Manager'}
        assert all(r['document_id'] not in restricted for r in employee)
        manager=search(db,db.get(m.User,users['Manager']),'doanh thu giá vốn lợi nhuận vận hành chi phí')
        assert any('APBWAS-KB-004' in r['name'] for r in manager)
