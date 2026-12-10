# Tài liệu vận hành trong kho tri thức — 02/12/2026

Đã bổ sung tám hướng dẫn dựa trên chức năng đang triển khai và tài liệu kỹ thuật của APBWAS. Nguồn đối chiếu được ghi trong từng tệp; không tự đặt thêm quyền lợi nhân sự hoặc chính sách thương mại của doanh nghiệp.

| Mã | Nội dung | Phạm vi |
|---|---|---|
| APBWAS-KB-001 | Vai trò và quyền sử dụng | all |
| APBWAS-KB-002 | Đăng ký và khôi phục mật khẩu | all |
| APBWAS-KB-003 | Tồn kho và đồng bộ website bán hàng | all |
| APBWAS-KB-004 | Doanh thu và lợi nhuận | Manager |
| APBWAS-KB-005 | Email báo cáo và tệp đính kèm | Manager |
| APBWAS-KB-006 | Cảnh báo kinh doanh | all |
| APBWAS-KB-007 | Tra cứu tài liệu và kiểm chứng AI | all |
| APBWAS-KB-008 | Hội thoại và xóa dữ liệu chat | all |

Tài liệu người dùng đã tải lên được giữ nguyên. Các tài liệu đang lưu trữ không được tự kích hoạt lại. Tám tài liệu mới có bản TXT UTF-8 trong database, có thể xem và tải tại Kho tri thức; worker đã lập 16 đoạn chỉ mục.

Nội dung đóng gói tại `backend/app/assets/knowledge-guides.json`. Lệnh nhập chủ động: `python -m app.import_verified_knowledge`. Lệnh không chạy tự động khi khởi động, không tạo trùng và từ chối ghi đè khi phát hiện tệp đã thay đổi. Có audit và SHA-256 cho từng tài liệu.

Trợ lý mặc định truy xuất theo quyền của người dùng. Agent **Trợ lý tri thức**, phiên bản 4, đã gắn sáu hướng dẫn phạm vi all cùng tài liệu `Nghi Phep.docx` do người dùng tải lên. Hai hướng dẫn dành cho Manager có trong kho để người có quyền sử dụng qua trợ lý mặc định hoặc cấu hình Agent phù hợp. Hội thoại đã ghim phiên bản Agent cũ giữ nguyên phiên bản đó; mở hội thoại mới để chọn phiên bản hiện hành.

Đã kiểm thử nhập lặp, bảo toàn tài liệu tải lên, truy xuất đúng nội dung, giới hạn phạm vi Employee/Manager, frontend build và truy xuất bằng công cụ thật của Agent trên database local. Không dùng phép kiểm tra này để khẳng định đã kiểm thử câu trả lời từ nhà cung cấp LLM.
