# Phân quyền APBWAS

Quyền được kiểm tra ở backend cho mỗi API và mỗi bước công cụ. Việc ẩn hoặc khóa nút chỉ giúp giao diện phù hợp với quyền hiện tại.

| Chức năng | Admin | Manager | Employee |
|---|---|---|---|
| Tài khoản, lời mời, khóa tài khoản, đổi role | Trong workspace | Không | Không |
| Cấu hình hệ thống, tool registry, quyền role | Admin workspace primary | Không | Không |
| Cấu hình nhà cung cấp và model AI | Trong workspace | Không | Không |
| Xem doanh thu và báo cáo | Có | Có | Không |
| Xem sản phẩm và tồn kho | Có | Có | Có |
| Thêm/sửa sản phẩm, ghi nhận bán hàng | Có, khi nguồn dữ liệu cho phép | Không | Không |
| Đề xuất điều chỉnh tồn kho | Có | Có | Không |
| Quyết định đề xuất | Của người khác | Của người khác | Không |
| Đọc kho tri thức | Theo phạm vi tài liệu | all, Manager | all |
| Tải lên tài liệu | Có | Có | Không |
| Xóa hoặc lập chỉ mục lại tài liệu | Tài liệu được phép trong workspace | Tài liệu mình tải lên | Không |
| Tạo và quản lý Agent | Trong workspace | Agent mình sở hữu | Không |
| Chạy Agent | Theo quyền và phiên bản Agent | Theo quyền và phiên bản Agent | Agent đã chia sẻ, theo quyền của mình |
| Hội thoại, hồ sơ, phiên đăng nhập | Của mình | Của mình | Của mình |
| Kết nối email cá nhân | Có | Có | Có, không được cấp quyền gửi |
| Gửi email nghiệp vụ | Xác nhận trước khi gửi | Xác nhận trước khi gửi | Không |
| Audit log | Trong workspace và sự kiện hệ thống được phép | Hoạt động của mình | Không |

## Các ràng buộc bắt buộc

- Role có giới hạn quyền cố định. Admin có thể thu hẹp hoặc khôi phục quyền trong giới hạn đó; không thể cấp quyền quản trị, tài chính hoặc gửi email cho Employee, hay quyền quản trị hệ thống cho Manager.
- Admin phải giữ `users.manage` và `settings.manage`. Không được tự khóa hoặc tự hạ quyền tài khoản Admin đang dùng. Thay đổi quyền hoặc khóa tài khoản có hiệu lực ở backend; thay đổi role/trạng thái cũng thu hồi phiên đăng nhập.
- Người tạo đề xuất không được tự phê duyệt, từ chối hoặc sửa revision, kể cả Admin. Có thể hủy workflow của mình; cần một Admin/Manager khác để quyết định đề xuất.
- Workspace khác không được xem người dùng, workflow, báo cáo, tài liệu hoặc audit của workspace hiện tại. Nguồn doanh số, sản phẩm và tồn kho dùng chung hiện chỉ phục vụ workspace primary; workspace mới cần nguồn nghiệp vụ riêng trước khi dùng.
- Hội thoại chỉ chủ sở hữu được đọc/xóa. Employee chỉ xem workflow của mình. Manager chỉ xem lượt chạy Agent của mình hoặc Agent chia sẻ trong workspace; Agent riêng tư của người khác được bảo vệ. Admin xem các lượt chạy trong workspace, nhưng API chi tiết và tải tệp vẫn kiểm tra quyền nguồn dữ liệu.
- Chỉ người tạo workflow được retry. Người tạo hoặc Admin trong workspace được hủy. Worker kiểm tra lại quyền trước lập kế hoạch và trước từng bước; Agent không thể vượt quyền của người đang sử dụng.
- Manager chỉ được sửa thông tin nhận email của mình. Chỉ Admin được sửa cho nhân viên khác trong workspace. Employee có thể cập nhật email nhận thư trong hồ sơ cá nhân, nhưng không được gửi chiến dịch email.

Các ca kiểm thử liên quan: `backend/tests/test_role_boundaries.py`, `backend/tests/test_security.py`, `backend/tests/test_postgres.py` và `e2e/roles.spec.ts`.
