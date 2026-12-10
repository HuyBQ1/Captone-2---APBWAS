import json,uuid
import httpx,pytest
from sqlalchemy import select
from conftest import login,create,execute
from test_provider import compatible,transport,result
from app import models as m,agent,business_ai,retrieval
from app.schemas import Plan,PlanStep
from app.provider import ProviderError

def test_company_question_uses_configured_profile_and_synthesizes_short_answer(env,compatible,monkeypatch):
    # Exercise the full planner path; fast routing has separate regression coverage.
    from app.config import settings
    monkeypatch.setattr(settings,'ai_fast_reads',False)
    client,factory,*_=env;login(client)
    with factory() as db:db.add(m.SystemSetting(key='company',value={'name':'Acme Commerce','email':'hello@acme.example','address':'','tax_code':''}));db.commit()
    calls=[]
    def handler(request):
        payload=json.loads(json.loads(request.content)['messages'][1]['content']);calls.append(payload)
        context=payload['context']
        if 'evidence' not in context:return httpx.Response(200,json=result(steps=[{'tool':'get_company_profile','label':'Đọc hồ sơ công ty','arguments':{}}]))
        assert context['evidence'][0]['data']['company_profile']['name']=='Acme Commerce'
        assert context['evidence'][0]['data']['sample_data'] is True
        return httpx.Response(200,json=result(content=json.dumps({'steps':[],'clarification':'Bạn đang làm việc tại Acme Commerce. Hệ thống hiện sử dụng dữ liệu mẫu; hồ sơ chưa có thông tin pháp lý đầy đủ.'})))
    transport(monkeypatch,handler)
    w=create(client,'đây là công ty gì');execute(factory,w['id']);r=client.get('/api/workflows/'+w['id']).json()
    assert r['status']=='completed',r['error']
    assert r['result']['business_analysis']['answer_kind']=='sourced_text'
    assert r['result']['summary'].startswith('Bạn đang làm việc tại Acme Commerce.')
    assert 'Họ tên và ký' not in r['result']['summary'] and len(calls)==2

def test_rag_answers_question_without_dumping_raw_document_or_losing_sources(env,compatible,monkeypatch):
    client,factory,users,*_=env;login(client)
    content='Nhân viên được nghỉ phép 12 ngày mỗi năm.\nKiểm soát tài liệu: Họ tên và ký __________. '+('Đầu chân trang lặp. '*50)
    with factory() as db:
        d=m.Document(user_id=users['Manager'],name='Chính sách nghỉ phép',scope='all',status='indexed',content=content);db.add(d);db.commit();did=d.id
    source={'document_id':did,'chunk_id':'chunk-one','name':'Chính sách nghỉ phép','content':content,'page':1,'score':.8}
    monkeypatch.setattr(retrieval,'search',lambda *a,**kw:[source])
    def handler(request):
        context=json.loads(json.loads(request.content)['messages'][1]['content'])['context']
        if 'evidence' not in context:return httpx.Response(200,json=result(steps=[{'tool':'search_internal_documents','label':'Tìm chính sách','arguments':{'query':'nghỉ phép'}}]))
        assert 'Nhân viên được nghỉ phép 12 ngày' in context['evidence'][0]['data']['sources'][0]['content']
        return httpx.Response(200,json=result(content=json.dumps({'steps':[],'clarification':'Theo chính sách nghỉ phép, nhân viên được nghỉ {{d0}} ngày mỗi năm.'})))
    transport(monkeypatch,handler)
    w=create(client,'Nhân viên được phép nghỉ bao nhiêu ngày trong năm?');execute(factory,w['id']);r=client.get('/api/workflows/'+w['id']).json()
    assert r['status']=='completed',r['error']
    assert r['result']['summary']=='Theo chính sách nghỉ phép, nhân viên được nghỉ 12 ngày mỗi năm.'
    assert r['result']['sources'][0]['document_id']==did and 'Họ tên và ký' not in r['result']['summary']

def test_working_hours_answers_supported_law_limit_even_when_company_shift_is_missing(env,compatible,monkeypatch):
    client,factory,users,*_=env;login(client)
    content=('Thời giờ làm việc bình thường tối đa là 08 giờ/ngày và 48 giờ/tuần. '
             'Nếu doanh nghiệp bố trí theo tuần thì có thể đến 10 giờ/ngày nhưng không vượt 48 giờ/tuần; '
             'lịch cụ thể phải do người sử dụng lao động bố trí và thông báo theo quy định.')
    with factory() as db:
        doc=m.Document(user_id=users['Manager'],name='APBWAS-KB-009 Giờ làm việc',scope='all',status='indexed',content=content)
        db.add(doc);db.commit();did=doc.id
    source={'document_id':did,'chunk_id':'hours-one','name':'APBWAS-KB-009 Giờ làm việc','content':content,'page':None,'score':.8}
    monkeypatch.setattr(retrieval,'search',lambda *a,**kw:[source])
    w=create(client,'thời gian làm việc 1 ngày là bao nhiêu');execute(factory,w['id'])
    response=client.get('/api/workflows/'+w['id']).json()
    assert response['status']=='completed',response['error']
    answer=response['result']['summary']
    assert '8 giờ/ngày và 48 giờ/tuần' in answer
    assert '10 giờ/ngày' in answer
    assert 'chưa đủ dữ liệu' not in answer.lower()
    assert response['result']['sources'][0]['document_id']==did

def test_retrieved_document_text_and_numbers_survive_context_preparation():
    content='Đầu đoạn. '*130+'Mỗi tuần được nghỉ ít nhất 24 giờ liên tục.'
    context=business_ai.grounded_context([{'tool':'search_internal_documents','data':{'sources':[{'content':content}]}}])
    excerpt=context['evidence'][0]['data']['sources'][0]['content']
    assert excerpt.endswith('Mỗi tuần được nghỉ ít nhất 24 giờ liên tục.')
    assert '24' in context['values'].values()
    assert business_ai.render_answer('Mỗi tuần được nghỉ ít nhất 24 giờ liên tục.',context['values'],allow_prose=True)=='Mỗi tuần được nghỉ ít nhất 24 giờ liên tục.'

def test_weekly_rest_and_annual_leave_answers_use_matching_knowledge(monkeypatch):
    from types import SimpleNamespace
    source=('Người lao động được nghỉ ít nhất 24 giờ liên tục mỗi tuần. Nếu chu kỳ lao động đặc biệt '
            'không thể nghỉ hằng tuần thì bảo đảm bình quân ít nhất 04 ngày nghỉ/tháng. '
            'Người làm đủ 12 tháng được nghỉ hằng năm hưởng nguyên lương: 12 ngày làm việc trong điều kiện bình thường; '
            '14 ngày với nhóm luật định; 16 ngày với công việc đặc biệt nặng nhọc. Cứ đủ 05 năm làm việc cho cùng '
            'người sử dụng lao động, số ngày phép năm tăng thêm 01 ngày.')
    evidence=[{'tool':'search_internal_documents','data':{'sources':[{'name':'APBWAS-KB-009','content':source}]}}]
    monkeypatch.setattr(business_ai,'collect',lambda *args,**kwargs:evidence)
    for question,expected in [('nghỉ hàng tuần','24 giờ liên tục'),('nghỉ hàng năm','12 ngày làm việc')]:
        answer,_=business_ai.analyze(None,None,SimpleNamespace(request=question),{},10)
        assert answer['status']=='completed' and expected in answer['text']
        assert 'chưa đủ dữ liệu' not in answer['text'].lower()

def test_source_permission_is_rechecked_before_sending_document_to_synthesis(env,compatible,monkeypatch):
    client,factory,users,*_=env;login(client,'Employee')
    with factory() as db:
        d=m.Document(user_id=users['Manager'],name='Restricted',scope='Manager',status='indexed',content='Secret');db.add(d);db.commit();did=d.id
    monkeypatch.setattr(agent,'connected_plan',lambda *a,**kw:(Plan(steps=[PlanStep(tool='search_internal_documents',label='Search')]),1))
    monkeypatch.setattr(retrieval,'search',lambda *a,**kw:[{'document_id':did,'name':'Restricted','content':'Secret'}])
    monkeypatch.setattr(business_ai,'connected_plan',lambda *a,**kw:pytest.fail('Restricted content must not be sent to the model'))
    w=create(client,'Tìm chính sách nội bộ');execute(factory,w['id'])
    with factory() as db:assert db.get(m.Workflow,w['id']).status=='failed'

def test_other_workspace_company_tool_cannot_read_primary_profile(env):
    from app.tools import run_tool
    client,factory,users,*_=env
    with factory() as db:
        db.add(m.SystemSetting(key='company',value={'name':'Primary Secret','tax_code':'123456'}));db.add(m.Workspace(id='other',name='Other company'))
        u=db.get(m.User,users['Manager']);u.workspace_id='other';db.flush()
        w=m.Workflow(user_id=u.id,request='Company',idempotency_key=str(uuid.uuid4()));db.add(w);db.flush()
        output=run_tool(db,u,w,{'tool':'get_company_profile','arguments':{}})
        assert output['company_profile']=={'name':'Other company'} and output['categories']==[]

def test_plain_sourced_answer_does_not_require_artificial_numeric_references():
    assert business_ai.render_answer('Đây là Acme Commerce.',{},allow_prose=True)=='Đây là Acme Commerce.'
    with pytest.raises(ProviderError):business_ai.render_answer('Công ty có 999 nhân viên.',{},allow_prose=True)

def test_document_codes_citations_and_list_ordinals_do_not_block_honest_missing_policy():
    context=business_ai.grounded_context([{'data':{'sources':[{'name':'[NC-HR-002] Quy trình đăng ký nghỉ.docx','content':'Quyền lợi và số ngày nghỉ theo chính sách chính thức; không suy từ quy trình này.'}]}}])
    text='1. Tài liệu NC-HR-002 chỉ hướng dẫn đăng ký nghỉ [1].\n2. Chưa có chính sách xác định số ngày được nghỉ.'
    assert business_ai.render_answer(text,context['values'],allow_prose=True,citation_count=1)==text
    with pytest.raises(ProviderError):business_ai.render_answer('Nhân viên được nghỉ 12 ngày.',context['values'],allow_prose=True)

def test_empty_knowledge_is_sent_to_model_and_gets_an_honest_ai_answer(env,compatible,monkeypatch):
    client,factory,*_=env;login(client);monkeypatch.setattr(retrieval,'search',lambda *a,**kw:[])
    def handler(request):
        context=json.loads(json.loads(request.content)['messages'][1]['content'])['context']
        if 'evidence' not in context:return httpx.Response(200,json=result(steps=[{'tool':'search_internal_documents','label':'Tìm chính sách','arguments':{'query':'nghỉ phép'}}]))
        assert context['evidence'][0]['data']['no_matches']
        return httpx.Response(200,json=result(content=json.dumps({'steps':[],'clarification':'Kho tri thức chưa có chính sách xác định số ngày nghỉ phép của công ty. Bạn cần bổ sung chính sách nhân sự đã ban hành để tôi trả lời chính xác.'})))
    transport(monkeypatch,handler);w=create(client,'Nhân viên được phép nghỉ bao nhiêu ngày?');execute(factory,w['id']);r=client.get('/api/workflows/'+w['id']).json()
    assert r['status']=='completed' and r['result']['summary'].startswith('Kho tri thức chưa có chính sách')

def test_ai_repairs_an_unsupported_leave_number_once_instead_of_exposing_validator_error(env,compatible,monkeypatch):
    client,factory,*_=env;login(client);monkeypatch.setattr(retrieval,'search',lambda *a,**kw:[]);calls=[]
    def handler(request):
        context=json.loads(json.loads(request.content)['messages'][1]['content'])['context'];calls.append(context)
        if 'evidence' not in context:return httpx.Response(200,json=result(steps=[{'tool':'search_internal_documents','label':'Tìm chính sách','arguments':{}}]))
        if 'validation_feedback' not in context:return httpx.Response(200,json=result(content=json.dumps({'steps':[],'clarification':'Nhân viên được nghỉ 12 ngày.'})))
        assert context['evidence'][0]['data']['no_matches']
        return httpx.Response(200,json=result(content=json.dumps({'steps':[],'clarification':'Chưa có chính sách xác định số ngày nghỉ phép của công ty trong kho tri thức.'})))
    transport(monkeypatch,handler);w=create(client,'Được nghỉ bao nhiêu ngày?');execute(factory,w['id']);r=client.get('/api/workflows/'+w['id']).json()
    assert r['status']=='completed' and r['result']['summary'].startswith('Chưa có chính sách') and len(calls)==3
    assert r['tokens']==963
