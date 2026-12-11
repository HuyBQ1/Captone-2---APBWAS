from docx import Document
from docx.shared import Inches, Pt, RGBColor
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.enum.table import WD_TABLE_ALIGNMENT, WD_CELL_VERTICAL_ALIGNMENT
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from pathlib import Path

OUT=Path('outputs/Bao-cao-tong-hop-du-an-APBWAS.docx'); OUT.parent.mkdir(exist_ok=True)
D=Document(); S=D.sections[0]
S.top_margin=Inches(.7); S.bottom_margin=Inches(.7); S.left_margin=Inches(.75); S.right_margin=Inches(.75)
NAVY='17243A'; PURPLE='5B55E8'; PALE='E9ECF8'; LIGHT='F3F5FA'; GRAY='536078'; WHITE='FFFFFF'
for name,size,color in [('Normal',11,'202A3A'),('Title',30,NAVY),('Subtitle',15,GRAY),('Heading 1',20,NAVY),('Heading 2',14,PURPLE),('Heading 3',12,NAVY)]:
 st=D.styles[name]; st.font.name='Times New Roman'; st._element.rPr.rFonts.set(qn('w:eastAsia'),'Times New Roman'); st.font.size=Pt(size); st.font.color.rgb=RGBColor.from_string(color)
 if name.startswith('Heading'): st.font.bold=True; st.paragraph_format.keep_with_next=True; st.paragraph_format.space_before=Pt(11); st.paragraph_format.space_after=Pt(5)
for border in D.styles['Title'].element.xpath('./w:pPr/w:pBdr/w:bottom'): border.set(qn('w:val'),'nil')
D.styles['Normal'].paragraph_format.space_after=Pt(5); D.styles['Normal'].paragraph_format.line_spacing=1.08
for nm in ('List Bullet','List Number'):
 D.styles[nm].font.name='Times New Roman'; D.styles[nm]._element.rPr.rFonts.set(qn('w:eastAsia'),'Times New Roman'); D.styles[nm].font.size=Pt(11)
hp=S.header.paragraphs[0]; hp.alignment=WD_ALIGN_PARAGRAPH.RIGHT; rr=hp.add_run('APBWAS  |  TÀI LIỆU CHUẨN BỊ BÁO CÁO'); rr.font.size=Pt(8); rr.font.color.rgb=RGBColor.from_string('6C7690')
fp=S.footer.paragraphs[0]; fp.alignment=WD_ALIGN_PARAGRAPH.CENTER; fp.add_run('APBWAS · Capstone 2  |  Trang ').font.size=Pt(9); f=OxmlElement('w:fldSimple'); f.set(qn('w:instr'),'PAGE'); fp._p.append(f)
def p(t='',style=None): return D.add_paragraph(t,style)
def h(t,n=1): D.add_heading(t,n)
def b(t): p(t,'List Bullet')
def num(t): p(t,'List Bullet')
def call(label,text):
 t=D.add_table(rows=1,cols=1); t.style='Table Grid'; c=t.cell(0,0); c.text=''; sh=OxmlElement('w:shd'); sh.set(qn('w:fill'),PALE); c._tc.get_or_add_tcPr().append(sh); q=c.paragraphs[0]; r=q.add_run(label+'  '); r.bold=True; r.font.color.rgb=RGBColor.from_string(PURPLE); q.add_run(text); D.add_paragraph().paragraph_format.space_after=Pt(1)
def table(head,rows,widths=None,size=9):
 t=D.add_table(rows=1,cols=len(head)); t.alignment=WD_TABLE_ALIGNMENT.CENTER; t.style='Table Grid'; t.autofit=False
 for i,x in enumerate(head): cell(t.rows[0].cells[i],x,True,WHITE,NAVY,size)
 tr=OxmlElement('w:tblHeader'); tr.set(qn('w:val'),'true'); t.rows[0]._tr.get_or_add_trPr().append(tr)
 for row in rows:
  cs=t.add_row().cells
  for i,x in enumerate(row): cell(cs[i],x,False,None,LIGHT if len(t.rows)%2==0 else None,size)
 if widths:
  for row in t.rows:
   for i,w in enumerate(widths): row.cells[i].width=Inches(w)
 D.add_paragraph().paragraph_format.space_after=Pt(1)
def cell(c,text,bold=False,color=None,fill=None,size=9):
 c.text=''; c.vertical_alignment=WD_CELL_VERTICAL_ALIGNMENT.CENTER; pp=c.paragraphs[0]; pp.paragraph_format.space_after=Pt(1); pp.paragraph_format.line_spacing=1.0; r=pp.add_run(str(text)); r.bold=bold; r.font.name='Times New Roman'; r._element.rPr.rFonts.set(qn('w:eastAsia'),'Times New Roman'); r.font.size=Pt(size)
 if color:r.font.color.rgb=RGBColor.from_string(color)
 if fill:
  sh=OxmlElement('w:shd'); sh.set(qn('w:fill'),fill); c._tc.get_or_add_tcPr().append(sh)
def page(): D.add_page_break()

# Bìa
q=p(); q.paragraph_format.space_before=Pt(78); q.alignment=WD_ALIGN_PARAGRAPH.CENTER; r=q.add_run('APBWAS'); r.bold=True; r.font.size=Pt(16); r.font.color.rgb=RGBColor.from_string(PURPLE)
q=p(style='Title'); q.alignment=WD_ALIGN_PARAGRAPH.CENTER; q.paragraph_format.space_before=Pt(12); q.add_run('AI-Powered Business Workflow\nAutomation System')
q=p(style='Subtitle'); q.alignment=WD_ALIGN_PARAGRAPH.CENTER; q.add_run('Báo cáo tổng hợp dự án và hướng dẫn thuyết trình')
q=p(); q.alignment=WD_ALIGN_PARAGRAPH.CENTER; q.paragraph_format.space_before=Pt(35); q.add_run('Capstone 2 · Mã dự án C2SE.06\n').bold=True; q.add_run('Bối cảnh nghiệp vụ: Nova Commerce\nNgày biên soạn: 11/12/2026')
q=p(); q.alignment=WD_ALIGN_PARAGRAPH.CENTER; q.paragraph_format.space_before=Pt(48); q.add_run('Tổng hợp từ mã nguồn, README và hồ sơ dự án trong workspace.\nMục tiêu: giải thích được sản phẩm, kiến trúc, logic câu hỏi, kiểm soát và giới hạn.').italic=True
page()
h('Cách dùng và độ chính xác của thông tin',1)
p('Đây là tài liệu chuẩn bị báo cáo kỹ thuật/demo, không phải tài liệu quảng cáo. Mô tả cơ chế được đối chiếu với workspace vào ngày biên soạn. Bộ dữ liệu NCV1 là dữ liệu mẫu tổng hợp, không phải sổ sách của doanh nghiệp thật.')
call('Lưu ý số liệu','Không dùng số giao dịch, tồn kho, workflow hoặc báo cáo trong ảnh cũ như số cố định. Dữ liệu thay đổi khi đồng bộ và khi người dùng thao tác. Khi demo, lấy số trực tiếp từ ứng dụng và nêu kỳ/thời điểm đồng bộ.')
p('Các kết quả kiểm thử được trích từ docs/verification.md (mốc 02/11/2026); không chạy lại kiểm thử khi tạo tài liệu này. Cấu hình Vercel trong source không tự chứng minh bản deploy hiện hành đã cập nhật. Docker cục bộ là đường chạy chính trong README.')
h('Nội dung',2)
for x in ['1. Tóm tắt và bài nói mẫu','2. Bài toán, người dùng, chức năng','3. Kiến trúc kỹ thuật','4. Logic xử lý câu hỏi và ví dụ','5. Agent, tool và nơi lưu ràng buộc','6. Kho tri thức/RAG','7. Vai trò và quyền','8. Workflow và phê duyệt','9. Dữ liệu, Nova Commerce và đồng bộ','10. Bảo mật và audit','11. Chạy demo','12. Hạn chế và hướng phát triển','13. Câu hỏi phản biện','14. Thuật ngữ và mã nguồn đối chiếu']: b(x)

h('1. Tóm tắt dự án',1)
p('APBWAS là hệ thống tự động hóa workflow nghiệp vụ có trợ lý AI. Người dùng diễn đạt yêu cầu bằng ngôn ngữ tự nhiên; hệ thống kiểm tra tài khoản/quyền, chọn công cụ nghiệp vụ được cho phép, truy xuất dữ liệu Nova Commerce hoặc kho tri thức, lưu từng bước và trả lời kèm nguồn/kết quả. Các thao tác có thể thay đổi dữ liệu, như điều chỉnh tồn kho, phải qua đề xuất và phê duyệt trước khi áp dụng.')
call('Thông điệp cốt lõi','AI điều phối yêu cầu; dữ liệu và phép tính đến từ hệ thống; backend thực thi quyền, kiểm soát và phê duyệt.')
table(['Khía cạnh','Tóm tắt'],[('Sản phẩm','Workspace có AI Workspace, Agents, workflow, báo cáo, kho tri thức, dữ liệu doanh nghiệp, phê duyệt và audit.'),('Người dùng','Admin quản trị; Manager xử lý nghiệp vụ/duyệt; Employee tra cứu và đề xuất trong quyền được cấp.'),('AI','Model lập plan có cấu trúc và diễn đạt câu trả lời dựa trên bằng chứng; không tự chạy SQL hay sửa business data.'),('Kiểm soát','RBAC, tool allowlist, xác thực arguments, kiểm tra quyền runtime, audit và human-in-the-loop.'),('Công nghệ','React/TypeScript/Vite, FastAPI, PostgreSQL/pgvector, Redis và worker riêng; Docker Compose.')],[1.35,5.8])
h('Bài nói mẫu khoảng 30 giây',2)
p('“Dự án của nhóm em là APBWAS, một hệ thống AI hỗ trợ tự động hóa quy trình nghiệp vụ cho Nova Commerce. Người dùng có thể hỏi doanh thu, tồn kho, đơn hàng hoặc quy trình nội bộ bằng ngôn ngữ tự nhiên. Mô hình không được tự truy cập cơ sở dữ liệu hay tự ý sửa dữ liệu. Backend chỉ cho phép công cụ đã khai báo, kiểm tra quyền ở từng bước và yêu cầu người có thẩm quyền phê duyệt trước thay đổi nhạy cảm. Nhờ vậy, kết quả có thể truy vết về dữ liệu/tài liệu nguồn, còn hành động nghiệp vụ được kiểm soát.”')
h('Bài nói mẫu khoảng 2 phút',2)
p('“APBWAS giải quyết việc nhân viên phải tra cứu nhiều nguồn và việc quy trình nghiệp vụ thiếu dấu vết kiểm soát. Hệ thống gom doanh thu, đơn hàng, tồn kho, tài liệu nội bộ và phê duyệt vào một workspace. Người dùng nhập câu hỏi tự nhiên; backend xác thực phiên và vai trò, xác định ý định, lập kế hoạch gọi công cụ, kiểm tra schema và quyền rồi mới thực thi. Doanh thu được tổng hợp bằng SQL; quy định nội bộ được tìm trong kho tài liệu theo scope; tồn kho đọc từ dữ liệu nghiệp vụ/Nova Commerce. Mô hình diễn đạt câu trả lời từ kết quả công cụ, còn workflow, nguồn và quyết định được lưu. Với thay đổi tồn kho, AI chỉ tạo đề xuất; Manager/Admin duyệt thì backend mới kiểm tra revision, expiry và phiên bản tồn trước khi cập nhật. Frontend dùng React/TypeScript, backend FastAPI, PostgreSQL/pgvector, Redis và worker riêng. Ý tưởng cốt lõi là tận dụng AI nhưng vẫn giữ quyền hạn, nguồn dữ liệu và trách nhiệm rõ ràng.”')

h('2. Bài toán, đối tượng và chức năng',1)
h('Bài toán và giá trị',2)
for x in ['Dữ liệu bán hàng, danh mục, tồn kho và tài liệu thường ở nhiều màn hình/nguồn.','Câu hỏi tiếng Việt có nhiều cách ghi tên sản phẩm, SKU, ngày, tháng và trạng thái đơn.','Câu trả lời AI chung chung có thể không khớp số liệu mới hoặc nội quy công ty.','Thay đổi tồn cần kiểm soát ai đề xuất, ai duyệt, thời điểm và lý do.','Khi có lỗi cần biết workflow/bước/tool nào gây ra và evidence nào được dùng.','APBWAS hướng tới một giao diện tự nhiên, câu trả lời có nguồn và thao tác có kiểm soát/audit.']: b(x)
table(['Vai trò','Trọng tâm'],[('Admin','Quản trị người dùng, role/permission, cấu hình và tool; xem khu vực quản trị theo quyền.'),('Manager','Tra cứu nghiệp vụ, quản lý tài liệu/công cụ theo cấu hình và ra quyết định phê duyệt.'),('Employee','Đọc dữ liệu/tài liệu được cấp, chạy workflow cá nhân và gửi đề xuất nếu được cấp permission.')],[1.25,5.9])
h('Các module chính',2)
table(['Module','Chức năng/giá trị'],[('Tổng quan','Thống kê workflow, trạng thái thực thi, báo cáo và cảnh báo.'),('AI Workspace','Chat, chọn agent/model, xem trả lời, file, workflow và nguồn.'),('AI Agents','Cấu hình instructions, model, tool, quyền, giới hạn, nguồn tri thức và phiên bản.'),('Workflows','Lưu yêu cầu, plan, tool executions, trạng thái, lỗi, retry và events.'),('Báo cáo','Doanh thu theo tháng, biểu đồ đường/cột, chi tiết tháng, xuất dữ liệu.'),('Kho tri thức','Tải PDF/DOCX/TXT, phân scope, index và tìm nguồn.'),('Dữ liệu doanh nghiệp','Sản phẩm, SKU, giá, tồn, sales và inventory movements.'),('Phê duyệt','Duyệt/từ chối/sửa revision; áp dụng an toàn các yêu cầu.'),('Cảnh báo','Theo dõi tồn kho hoặc hoạt động kinh doanh từ dữ liệu đồng bộ.'),('Kết nối','Nova Commerce API, Gmail OAuth, nhập/xuất Word/Excel/PDF/TXT/CSV.'),('Thông báo/audit','Thông báo sự kiện phù hợp và lịch sử actor/resource/thời điểm.'),('Quản trị/mô hình','Quản lý users/roles/settings/provider; secret chỉ ở backend.')],[1.45,5.7],8.6)

h('3. Kiến trúc kỹ thuật',1)
table(['Lớp','Thành phần và trách nhiệm'],[('Frontend','React Router + TypeScript + Vite + Tailwind; cùng origin API, SSE, TanStack Query phục hồi.'),('API','FastAPI xác thực, kiểm tra quyền/quota, lưu conversation/workflow/job/audit và xử lý approval.'),('Planner/provider','Tạo JSON plan có schema; backend xác nhận tool, arguments và permissions.'),('Worker','Process riêng claim job bằng PostgreSQL lock/lease, chạy từng bước, lưu checkpoint/event/result.'),('Business tools','Python services đọc sales/orders/products/inventory/docs hoặc tạo file/approval.'),('Lưu trữ','PostgreSQL là nguồn bền vững; pgvector cho chunks; Redis hỗ trợ cache/rate limit.'),('Tích hợp','Nova Commerce API; provider AI; Gmail OAuth; Office document import/export.')],[1.45,5.7])
call('Sơ đồ một dòng','Browser → FastAPI → lưu workflow/job → worker → planner → kiểm tra quyền/tool → DB/Nova/tri thức → output + audit/event → SSE/UI.')
h('Công nghệ và vận hành',2)
table(['Khu vực','Công nghệ'],[('Frontend','React, TypeScript, React Router, Vite, Tailwind, TanStack Query, Server-Sent Events.'),('Backend','Python, FastAPI, SQLAlchemy, Pydantic, Alembic, HTTPX.'),('Database/cache','PostgreSQL, pgvector, Redis; SQLite chỉ dành harness local/demo.'),('Deploy local','Docker Compose gồm postgres, redis, init/migration, backend, worker và frontend/Nginx.'),('Provider','Adapter OpenAI-compatible/OpenAI/Gemini; lựa chọn qua cấu hình backend.')],[1.5,5.65])
p('Workflow được enqueue trước rồi worker riêng xử lý; vì thế thời gian HTTP nhận yêu cầu khác thời gian workflow hoàn tất. SSE truyền event/trạng thái; có replay qua sequence/Last-Event-ID và frontend fallback. SSE hiện không phải stream từng token từ model.')

h('4. Logic xử lý câu hỏi',1)
h('Luồng chuẩn',2)
for x in ['Người dùng nhập câu; session xác định user, workspace và quyền.','API lưu message và tạo workflow/job bền vững; giao diện theo dõi bằng SSE.','Guardrail và intent routing nhận diện doanh thu, đơn, tồn, tài liệu, file/email hay thao tác ghi.','Câu hỏi đọc đơn giản có thể đi fast-read; câu nhiều ý/mơ hồ dùng planner LLM để chọn tool.','Pydantic kiểm tra plan/arguments; tool phải nằm trong registry, được bật trong Agent và được user cho phép.','Worker chạy tuần tự; mỗi tool kiểm tra lại quyền và toggle tại backend.','Tool lấy dữ liệu nguồn hoặc tạo đề xuất/file; output, checkpoint, event, execution và audit được ghi.','LLM nhận evidence để diễn đạt câu cuối, không gọi tool ở giai đoạn tổng hợp; số liệu phải lấy từ tool.','Frontend hiển thị câu trả lời, nguồn, file và workflow; lỗi phải giữ đúng trạng thái thay vì báo thành công.']: num(x)
h('Fast-read so với planner LLM',2)
table(['Đường xử lý','Dùng khi nào','Ví dụ/ảnh hưởng'],[('Fast-read','Câu ngắn, rõ, đơn giản, một tool chỉ đọc; feature bật.','“Doanh thu tháng 9”, “tồn kho MacBook…”, chính sách. Bỏ lượt planner, nhưng Connected Mode vẫn có thể gọi model để viết câu cuối.'),('Planner LLM','Câu nhiều ý, cần phân tích/tạo file/email, mơ hồ.','“So sánh hai kỳ rồi xuất Excel”; linh hoạt nhưng thêm latency/provider call.'),('Demo mode','Kịch bản mô phỏng/local.','Không được mô tả là hiểu ngữ nghĩa tương đương AI connected.')],[1.3,2.4,3.45],8.6)
h('Chuẩn hóa ngôn ngữ',2)
p('Code parse tháng/năm, “tháng này/tháng trước”, ngày ISO hoặc dd/mm/yyyy, khoảng kỳ so sánh, trạng thái đơn, sản phẩm bán chạy và yêu cầu điều chỉnh tồn. Kỳ ghi rõ trong câu mới ưu tiên context cũ. Múi giờ nghiệp vụ Asia/Ho_Chi_Minh; “hôm nay” chuẩn hóa thành ngày ISO.')
h('Ví dụ câu hỏi → tool → nguồn',2)
table(['Câu hỏi mẫu','Tool/arguments','Cách lấy kết quả'],[('Doanh thu hôm nay','query_sales(date=YYYY-MM-DD)','SQL từ sales; phạm vi ngày Việt Nam.'),('Doanh thu tháng 9/2026','query_sales(month=2026-09)','SQL theo tháng; có thể sync Nova trước nếu kết nối bật.'),('So sánh tháng 7–8 với 9–10','compare_revenue_periods','SQL cộng từng giai đoạn; cần năm rõ nếu mơ hồ.'),('MacBook Pro 14 M3 tồn kho','get_inventory_status(query=tên)','Tên hoặc SKU, không cần product_id.'),('Mặt hàng bán chạy nhất','query_best_selling_products','Xếp theo lượng bán ròng; toàn lịch sử nếu không chỉ tháng.'),('Đơn chờ xác nhận hôm nay','query_shop_orders(date,status=pending)','Ngày tạo và trạng thái là hai filter.'),('Quy định nghỉ phép','search_internal_documents(query=...)','Tìm chunk có scope; trả lời dựa evidence.'),('Tạo Excel doanh thu','create_excel_file(source=finance)','XLSX thật từ database, không tự điền số bởi LLM.'),('Tăng tồn thêm 5','lookup → propose → approval → apply','Trước duyệt không cập nhật; thiếu thông tin cần hỏi rõ.')],[1.8,2.1,3.25],8.25)
h('Tính toán',2)
p('Doanh thu, số lượng, kỳ so sánh và báo cáo được tổng hợp bằng SQLAlchemy/SQL, không nhờ LLM tính tùy ý. Lợi nhuận/giá vốn chỉ nêu khi có dữ liệu chi phí. “Đơn được tạo” khác “doanh thu ghi nhận”; hoàn trả được xử lý theo nghiệp vụ của tool. Các nguồn thiếu phải nêu rõ, không suy đoán giá vốn từ giá bán.')

h('5. Agent, tool và nơi lưu ràng buộc',1)
h('“Train Agent” nghĩa là gì trong APBWAS?',2)
p('Dự án không fine-tune trọng số mô hình nền. Agent là cấu hình vận hành: instructions, provider/model, temperature/token limit, max steps/budget, tool allowlist, permissions và nguồn tri thức. Agent có draft/version publish; workflow giữ snapshot cấu hình lúc chạy. Muốn thay hành vi thì sửa cấu hình, tool, dữ liệu hoặc retrieval rồi publish bản mới; hội thoại không làm model tự học.')
table(['Thành phần','Nơi lưu/áp dụng'],[('Permissions','backend/app/permissions.py định nghĩa quyền mặc định và hàm require; roles/permissions hiệu lực nằm trong DB.'),('Agent config/version','Các bảng agent_configs, agent_draft_revisions, agent_versions; workflow có agent_snapshot.'),('Tools và schema','backend/app/tools.py có REGISTRY/handler; backend/app/schemas.py xác thực arguments/plan.'),('Provider secrets','Environment backend (.env/secrets triển khai); frontend chỉ nhận metadata model/provider.'),('Quota/system config','Backend settings, system_settings, Redis/DB tùy cơ chế; phải kiểm tra môi trường cụ thể.'),('Document scope','Scope/quyền trên document trong DB; lọc trước retrieval.'),('Approval/write','API/service + approval/decision DB records và transaction; không phụ thuộc prompt.')],[1.65,5.5],8.6)
h('Một số tool',2)
table(['Tool','Công dụng và quyền'],[('query_sales / compare_revenue_periods','Doanh thu/ngày/tháng/giai đoạn; sales.read.'),('query_financial_summary','Đơn, doanh thu, cost/profit nếu có data; permission nghiệp vụ tương ứng.'),('query_best_selling_products','Sản phẩm cụ thể hoặc bảng xếp hạng; sales.read.'),('query_shop_orders','Đơn Nova theo ngày/trạng thái; sales.read.'),('lookup_products','Tên, SKU, nhóm hàng, giá; inventory.read.'),('get_inventory_status','Số tồn/ngưỡng/low-stock; inventory.read.'),('search_internal_documents','Chính sách/quy trình/hướng dẫn; documents.read.'),('create_word_file / create_excel_file','Tạo DOCX/XLSX từ business source/knowledge/custom.'),('propose_inventory_adjustment','Tạo yêu cầu chờ duyệt; inventory.propose.'),('apply_approved_inventory_adjustment','Tool nội bộ áp dụng đúng approval; planner không gọi trực tiếp.'),('prepare_employee_email','Chỉ tạo draft; người dùng kiểm tra rồi mới xác nhận gửi.')],[2.5,4.65],8.55)
call('Nhớ khi thuyết trình','Agent là cấu hình điều phối; tool là hàm nghiệp vụ; model sinh plan/ngôn ngữ; backend mới truy vấn DB, gọi API và lưu business change.')

h('6. Kho tri thức và RAG',1)
p('RAG (Retrieval-Augmented Generation) tìm đoạn tài liệu liên quan và dùng nó làm evidence khi trả lời. RAG không phải fine-tuning, cũng không đảm bảo luôn trả lời được nếu file thiếu, chưa index, scope không đúng hoặc retrieval không tìm trúng đoạn.')
h('Pipeline',2)
for x in ['Upload PDF, DOCX hoặc TXT sau kiểm tra file/giới hạn; file gốc được lưu bền vững.','Worker parse thành chunk khoảng 1.000 ký tự, stride khoảng 850; embedding 384 chiều và model_id.','Khi hỏi, quyền và scope được lọc trước khi tính similarity; chunk ngoài quyền không được đưa vào kết quả.','Lấy top-5 cosine qua PostgreSQL/pgvector/HNSW; có exact reranking trong scope khi shortlist thiếu ứng viên.','Trả trích đoạn/nguồn để kiểm chứng; nếu evidence không đủ, câu trả lời cần báo thiếu.','Xóa tài liệu phải loại file/chunks liên quan; retrieval không cache nội dung cũ.']: num(x)
h('Lexical và semantic',2)
p('Mã hỗ trợ embedding provider semantic, nhưng setup mẫu NCV1 được README ghi là lexical embedding/hash từ vựng 384 chiều. Lexical tốt hơn khi từ khóa trùng nhưng yếu hơn với diễn đạt đồng nghĩa. Không được gọi kết quả lexical là semantic RAG. Đổi embedding model cần re-index nhất quán.')
h('Vì sao “có tài liệu” mà AI vẫn trả thiếu?',2)
for x in ['Tài liệu chưa index thành công hoặc parse file thiếu nội dung.','User thiếu documents.read hoặc scope tài liệu không phù hợp.','Cách diễn đạt khác từ khóa; lexical search không tìm thấy tương đồng.','Nội dung nằm ngoài các chunk top-5, hoặc câu hỏi quá rộng.','Có tài liệu cũ/trùng; người dùng cần kiểm tra nguồn mới và trạng thái index.']: b(x)
call('Cách trả lời hội đồng','“Hệ thống lọc quyền trước khi retrieval, tìm chunk liên quan và dẫn nguồn. Recall còn phụ thuộc chất lượng file/index, scope và embedding mode; nếu thiếu evidence, trợ lý phải nói chưa đủ dữ liệu.”')

h('7. Phân quyền và vai trò',1)
p('Phân quyền do backend thực thi, không chỉ ẩn nút UI. Hàm permissions đọc lại user/role hiện thời; từng endpoint/tool gọi require. Workflow cũng giới hạn theo owner/visibility. Admin có thể gán permission đã đăng ký; quyền trong DB của môi trường có thể khác defaults trong source.')
table(['Permission','Ý nghĩa'],[('agents.manage / agents.run','Quản lý cấu hình agent / chạy agent.'),('approvals.decide','Duyệt, từ chối hoặc sửa approval.'),('audit.read','Đọc audit theo scope.'),('business.manage','Quản trị nghiệp vụ.'),('documents.read / documents.write','Đọc/tải lên tài liệu.'),('inventory.read / inventory.propose','Đọc tồn / tạo yêu cầu điều chỉnh.'),('mail.connect / mail.send','Kết nối Gmail / draft và luồng gửi.'),('sales.read','Đọc doanh thu/đơn.'),('settings.manage / users.manage','Cấu hình hệ thống / quản trị user.')],[2.4,4.75])
h('Default role theo source',2)
table(['Role','Quyền mặc định quan trọng'],[('Admin','agents.manage/run; approvals.decide; audit.read; business.manage; documents.read/write; inventory.read/propose; mail.connect/send; sales.read; settings.manage; users.manage.'),('Manager','agents.manage/run; approvals.decide; audit.read; documents.read/write; inventory.read/propose; mail.connect/send; sales.read.'),('Employee','agents.run; documents.read; inventory.read/propose; mail.connect.')],[1.2,5.95],8.6)
call('Cần xác minh lúc demo','Effective permission nằm trong DB và có thể đã được Admin chỉnh. Employee mặc định không có sales.read; vì vậy không được mặc định xem doanh thu. inventory.propose có trong default source hiện tại nhưng Admin có thể gỡ.')

h('8. Workflow và phê duyệt',1)
table(['Giai đoạn','Nội dung'],[('Nhận request','Authenticate, quota, lưu message/workflow/job/audit.'),('Queued','Job bền vững; worker claim qua FOR UPDATE SKIP LOCKED và lease.'),('Plan','Plan có schema; tool allowlist; arguments được kiểm tra.'),('Executing','Chạy tool tuần tự; lưu outputs, checkpoint, events và audit.'),('Waiting approval','Đề xuất thay đổi tồn; dữ liệu chưa bị sửa.'),('Completed / failed / partial','Kết thúc đúng kết quả; thể hiện lỗi từng bước.'),('Streaming/recovery','SSE event sequence, replay Last-Event-ID và frontend fallback.')],[1.65,5.5])
h('Luồng tăng/giảm tồn',2)
for x in ['Tra sản phẩm bằng tên/SKU, không đoán ID.','Tạo proposal cùng actor, số lượng/delta, lý do và tồn/version hiện tại.','Admin/Manager duyệt, từ chối hoặc sửa; sửa tạo revision mới.','Khi apply, backend kiểm tra quyền hiện tại, revision pending, expiry, workflow và inventory_version.','Cập nhật tồn + decision + audit trong transaction; nếu dữ liệu đã đổi thì báo conflict, không ghi đè im lặng.']: num(x)
p('PostgreSQL concurrency test trong hồ sơ xác minh ghi nhận hai quyết định cạnh tranh chỉ áp dụng một lần. Không được diễn đạt “AI tự tăng tồn”: AI tạo đề xuất, người có quyền quyết định, backend mới áp dụng.')

h('9. Dữ liệu, Nova Commerce và đồng bộ',1)
h('Nhóm bảng nghiệp vụ/hệ thống',2)
for x in ['Users, roles, permissions, sessions, tokens, notifications.','Products, sales, inventory, inventory_movements, company/workspace settings.','Conversations, messages, workflows, workflow_steps, tool_executions, events, jobs.','Documents, document_files, document_chunks, vector embeddings/scopes.','Approval requests/decisions, reports, audit_logs, usage_records, system_settings.']: b(x)
h('Nova Commerce',2)
p('Backend kết nối Nova qua API. Có cấu hình sync nền, thao tác đồng bộ thủ công và một số truy vấn doanh thu có thể sync trước khi đọc khi integration bật. Tool tra cứu đơn website có thể gọi API trực tiếp. Webhook giảm độ trễ nếu Nova hỗ trợ callback; polling là phương án thay thế. Chu kỳ 10 giây không bảo đảm realtime: còn phụ thuộc quota/API, thời gian worker, mạng và retry. Nêu timestamp đồng bộ thực tế khi demo.')
h('Điều kiện cho webhook',2)
for x in ['Endpoint public HTTPS và event type mà Nova cung cấp.','Secret/signature verification, chống replay và idempotency.','Trả response nhanh rồi enqueue xử lý nền.','Retry/backoff, ghi nhận event ID, dead-letter/alert và đối soát polling.','Scope token cần thiết; không expose API key ở frontend/Git.']: b(x)
p('PostgreSQL là nguồn bền vững và Docker volume giữ dữ liệu. Redis hỗ trợ cache/rate limit, không phải nguồn chính. Sale và inventory movement được đối chiếu reference; inventory version giúp chống ghi đè dữ liệu cũ.')

h('10. Bảo mật, quyền riêng tư và audit',1)
table(['Lớp','Cơ chế','Giới hạn trung thực'],[('Authentication','Argon2; random session token HttpOnly; DB lưu SHA256 + TTL.','HTTPS/Cookie Secure tùy triển khai.'),('RBAC','Permission check ở API/tool; identity/role được đọc mới.','Cần xác minh ma trận effective theo DB.'),('Tool security','Allowlist, Pydantic schema, tool toggle, recheck permission.','Prompt/instructions không thay authorization.'),('SQL','SQLAlchemy parameterized; reads READ ONLY, timeout 2500ms, row limit; không Text-to-SQL.','DB owner/admin vẫn có quyền cao.'),('Sensitive writes','Approval, revision, expiry, optimistic lock, transaction.','Tích hợp phụ thuộc scope token bên ngoài.'),('Knowledge','Scope lọc trước retrieval; chunk tài liệu là dữ liệu, không phải system instruction.','PDF scan chưa OCR.'),('Audit','HMAC chain + redacted payload + advisory lock; trigger ngăn UPDATE/DELETE thường.','Chưa external WORM anchor; superuser có key có thể rewrite.'),('Secrets/email','Provider/Gmail secret ở backend; email tạo draft trước khi xác nhận.','Rotate keys/OAuth và TLS cần môi trường vận hành.')],[1.15,3.4,2.6],7.9)
call('Cách nói chính xác','Có nhiều lớp kiểm soát và audit. Không nói “AI an toàn tuyệt đối” hoặc “audit không thể sửa”; mô tả cơ chế và giới hạn cụ thể.')

h('11. Chạy demo và chuẩn bị',1)
h('Docker Compose local',2)
p('Từ PowerShell trong thư mục dự án; yêu cầu Docker Desktop Linux engine đang hoạt động:')
for code in ['if (-not (Test-Path .env)) { Copy-Item .env.example .env }','docker compose up --build -d','docker compose logs -f init backend worker']:
 q=p(); q.paragraph_format.left_indent=Inches(.25); r=q.add_run(code); r.font.name='Consolas'; r.font.size=Pt(9)
p('Web: http://localhost:4180 · OpenAPI: http://localhost:8000/api/docs. PostgreSQL trong mạng Compose dùng postgres:5432. Init chạy migration/seed rồi Exited (0) có thể là trạng thái bình thường. Không chạy docker compose down -v trên database cần giữ.')
h('Preflight checklist',2)
for x in ['Kiểm tra Docker health, backend và worker, account đúng role, Agent/tool đã publish.','Kiểm tra provider key/quota và timestamp đồng bộ Nova.','Chọn SKU dễ nhớ, ghi tồn ban đầu; chuẩn bị người đề xuất và người duyệt.','Chọn tài liệu đã index và xác minh user có scope đọc.','Không chiếu .env, mật khẩu, email/token cá nhân; dùng dữ liệu mẫu có nhãn.','Nếu bản Vercel cần báo cáo, xác minh commit deployment, env, database và worker trên dashboard.']: b(x)
h('Kịch bản demo 8 bước',2)
table(['Bước','Làm gì','Điểm cần nhấn'],[('1','Đăng nhập đúng role, mở AI Workspace.','Role/permission gắn với tài khoản.'),('2','Hỏi doanh thu tháng rõ năm.','Tool/SQL và thời điểm sync.'),('3','So sánh kỳ hoặc mở chart.','Kỳ, tổng và nguồn có thể kiểm tra.'),('4','Hỏi quy định giờ làm/nghỉ phép.','RAG, scope và source citation.'),('5','Hỏi tồn bằng tên/SKU.','Không cần product_id.'),('6','Đề xuất tăng tồn.','Trước duyệt không ghi.'),('7','Duyệt bằng Manager/Admin.','Revision/version/transaction/audit.'),('8','Tạo Excel và tải.','File thật sinh từ dữ liệu tool.')],[.7,2.8,3.65],8.6)

h('12. Hạn chế và hướng phát triển',1)
h('Hạn chế hiện có',2)
for x in ['Agent không fine-tune model; behavior phụ thuộc config/provider/tools/data.','NCV1 lexical retrieval yếu hơn semantic với từ đồng nghĩa; RAG phụ thuộc index/scope/chunking.','PDF scan chưa OCR; chưa có reranker và đánh giá chất lượng semantic toàn diện.','Provider có latency/quota/429; fast-read chỉ bỏ planner call ở một số yêu cầu đơn giản.','SSE hiện stream sự kiện workflow, không stream token từng chữ từ model.','Worker lease giúp phục hồi nhưng crash có thể đợi lease; write proposal không retry mù.','Load/soak và production availability chưa được chứng minh bởi test kịch bản.','Audit chưa anchor ngoài; quyền superuser + HMAC secret vẫn là giới hạn.','Webhook, API quota, Gmail OAuth và Vercel deployment phải xác minh theo credentials/môi trường thật.']: b(x)
h('Bằng chứng kiểm thử đã ghi nhận',2)
p('Hồ sơ kiểm chứng ngày 02/11/2026 ghi nhận 89 backend tests và 15 Playwright tests đạt trên stack PostgreSQL/Linux. Đây là kết quả lịch sử, không phải chạy lại trong lần biên soạn này. Benchmark evaluation-postgres.json chạy Demo planner, lexical embeddings, không gọi AI bên ngoài: 4 workflow HTTP/SSE hoàn tất 0,533–1,051 giây; SSE first byte 4–6 ms; output hữu ích đầu tiên 0,532–1,050 giây. Ba truy vấn retrieval seed lấy được nguồn dự kiến trong Top-5 sau 7–16 ms. Bộ test nhỏ này không chứng minh latency Connected Mode, chất lượng semantic, p95 hay SLA production. Benchmark riêng 10.000 vector lexical tổng hợp ghi 17,54 ms; không suy ra semantic recall hoặc tải thật.')
h('Roadmap có thể đề xuất',2)
table(['Ưu tiên','Cải tiến','Đo lường'],[('1','Webhook ký số + polling fallback + retry/idempotency + freshness badge.','p50/p95 event-to-data, lỗi/duplicate.'),('2','Semantic RAG, reranker, OCR và gold question set.','Recall@5, citation accuracy, unsupported claims.'),('3','Regression suite tiếng Việt: không dấu, typo, cách hỏi khác nhau.','Tool-selection/argument accuracy.'),('4','Latency/cost benchmark connected mode và caching có freshness.','Median/p95, token cost, cache age.'),('5','WORM/external audit anchor, backup restore drill, secret rotation.','Tỷ lệ khôi phục và audit verification.'),('6','Usability testing ba vai trò.','Task completion time, lỗi thao tác.')],[.8,3.4,2.95],8.4)

h('13. Câu hỏi phản biện và câu trả lời mẫu',1)
qas=[
('“Nhóm em train Agent bằng cách nào?”','“Không fine-tune trọng số model nền. Nhóm cấu hình instructions, model/provider, tool, permission, nguồn tri thức và limits rồi publish version. Model lập plan/diễn đạt; backend kiểm quyền và thực thi.”'),
('“AI lấy doanh thu ở đâu, có tự tính không?”','“query_sales đọc DB và tổng hợp bằng SQLAlchemy với tham số thời gian. LLM diễn đạt số liệu từ tool; không tự bịa. Nếu nguồn chưa sync hoặc thiếu cost, hệ thống cần nêu rõ.”'),
('“Làm sao kiểm chứng câu trả lời chính sách?”','“Retrieval tìm chunks trong tài liệu user được phép và trả nguồn. Câu trả lời bám evidence; không đủ thì báo thiếu. Chất lượng tùy index/scope/embedding mode.”'),
('“AI có chạy SQL tùy ý không?”','“Không. Planner trả JSON theo schema và chọn allowlist. Không hỗ trợ Text-to-SQL, raw SQL, code hay URL tùy ý. Backend validate quyền ở mỗi bước.”'),
('“Employee có xem doanh thu không?”','“Chỉ khi role được cấp sales.read và tool tương ứng bật. Default Employee không có sales.read; backend API mới thực thi quyền.”'),
('“Vì sao phải duyệt chỉnh tồn?”','“Đó là business write. Agent lập proposal; người có quyền duyệt. Apply kiểm permission hiện tại, revision, expiry, workflow và inventory version.”'),
('“Nếu tồn đổi khi đang chờ duyệt?”','“Optimistic version phát hiện conflict. Hệ thống từ chối ghi đè im lặng và yêu cầu xem lại.”'),
('“Đồng bộ có realtime không?”','“Webhook có thể giảm trễ nếu Nova hỗ trợ và cấu hình bảo mật đúng. Nếu không, polling/sync trước truy vấn. Không thể hứa realtime ngoài quota/API/worker.”'),
('“Agent có tự học hội thoại không?”','“Không. Hội thoại có thể lưu làm context/workflow/audit; không tự cập nhật trọng số. Thay behavior bằng cấu hình, công cụ, dữ liệu hoặc retrieval.”'),
('“Các ràng buộc lưu ở đâu?”','“Permission: permissions.py và DB roles; Agent: agent config/version; tool/schema: tools.py/schemas.py; provider secret: backend environment; write approval: API/service và DB.”'),
('“Audit bất biến tuyệt đối à?”','“Có HMAC chain và PostgreSQL trigger chống sửa/xóa ở luồng ứng dụng. Chưa có external WORM anchor; DB superuser giữ key là giới hạn.”'),
('“Dữ liệu thật hay giả?”','“NCV1 là dữ liệu tổng hợp có đánh dấu sample. Muốn gọi là dữ liệu Nova thật cần xác nhận connector và sync timestamp của môi trường demo.”'),
('“Đã deploy Vercel chưa?”','“Source có cấu hình deploy nhưng chưa đủ chứng minh release đang chạy. Cần đối chiếu commit, env, DB, worker trên dashboard.”'),
('“Thời gian trả lời đảm bảo?”','“Không có SLA cố định từ source này cho provider bên ngoài. Fast-read giảm một bước ở câu đơn giản; còn DB, worker, mạng và model. Benchmark local chỉ đại diện cấu hình đã đo.”'),
('“Điểm khác của dự án?”','“Kết hợp ngôn ngữ tự nhiên với business tools có schema, quyền, workflow bền vững, tài liệu dẫn nguồn và phê duyệt hành động ghi; không chỉ là chatbot sinh text.”')]
for q,a in qas:
 z=p(); z.paragraph_format.keep_with_next=True; r=z.add_run(q); r.bold=True; r.font.color.rgb=RGBColor.from_string(NAVY); p(a)

h('14. Thuật ngữ và mã nguồn đối chiếu',1)
table(['Thuật ngữ','Giải thích ngắn'],[('Agent','Cấu hình trợ lý gồm model, instructions, tools, quyền, knowledge.'),('Planner','Chọn các bước/tool có cấu trúc từ yêu cầu.'),('Tool','Hàm nghiệp vụ backend đã đăng ký và được kiểm tra.'),('Workflow','Bản ghi từ request qua bước/thực thi đến kết quả.'),('RAG','Tìm tài liệu làm evidence cho câu trả lời.'),('Embedding','Vector số giúp xếp hạng chunk gần nhau.'),('Lexical','Tìm từ khóa/hash; không đồng nghĩa semantic.'),('RBAC','Phân quyền theo vai trò/permission.'),('HITL','Người có quyền duyệt trước hành động nhạy cảm.'),('Revision','Phiên bản yêu cầu để tránh duyệt nội dung cũ.'),('Optimistic lock','So version trước ghi để nhận ra dữ liệu đã thay đổi.'),('SSE','Server đẩy event/trạng thái một chiều đến browser.'),('Idempotency','Gọi lặp không nhân đôi hiệu ứng.'),('HNSW','Index vector cho nearest-neighbor search.'),('HMAC chain','Audit record liên kết hash có khóa.')],[1.65,5.5],8.6)
h('Đường dẫn đối chiếu',2)
table(['Chủ đề','File'],[('Tổng quan/chạy','README.md; compose.yaml; Dockerfile; nginx.conf.'),('Yêu cầu/kiểm chứng','docs/requirements.md; docs/verification.md.'),('Kiến trúc/schema','docs/architecture.md; docs/database-design/enterprise/README.md; backend/app/models.py.'),('Intent/plan','backend/app/agent.py; backend/app/provider.py; backend/app/business_ai.py.'),('Tool/queries','backend/app/tools.py; backend/app/products.py; backend/app/finance.py; backend/app/shop_connection.py.'),('Quyền','backend/app/permissions.py; backend/app/agent_runtime.py.'),('Retrieval','backend/app/retrieval.py; backend/app/documents.py; backend/app/document_indexing.py.'),('Workflow/worker','backend/app/workflows.py; backend/app/worker.py; backend/app/jobs.py; backend/app/workflow_events.py.'),('Approval/audit','backend/app/approvals.py; backend/app/inventory.py; backend/app/audit.py.'),('Dataset/evaluation','docs/novacommerce-business-data.md; docs/evaluation.json; docs/evaluation-postgres.json; docs/project-review-2026-11-02.md.'),('Cloud deploy target','vercel.json; Dockerfile.vercel; cần xác minh dashboard deployment.')],[1.6,5.55],8.25)
h('Nhắc nhanh trước khi báo cáo',2)
for x in ['Nói Agent được cấu hình, không fine-tune.','Tách model lập plan khỏi backend lấy dữ liệu/thực thi.','Nêu kỳ, nguồn và timestamp khi nói số liệu.','Phân biệt proposal với thay đổi đã được duyệt.','NCV1 là dữ liệu mẫu; không chiếu secret.','Nếu chưa xác minh deployment, nói “có cấu hình trong source, cần xác nhận bản đang chạy”.']: b(x)

for pp in D.paragraphs:
 pr=OxmlElement('w:widowControl'); pp._p.get_or_add_pPr().append(pr)
D.core_properties.title='Báo cáo tổng hợp dự án APBWAS'; D.core_properties.subject='Chức năng, kiến trúc, logic câu hỏi, quyền, bảo mật và hướng dẫn thuyết trình'; D.core_properties.author='APBWAS Project'; D.core_properties.keywords='APBWAS, Capstone 2, Agent, workflow, RAG, Nova Commerce'
D.save(OUT); print(OUT.resolve())
