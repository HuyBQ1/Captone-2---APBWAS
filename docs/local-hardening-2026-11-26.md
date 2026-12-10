# Kiểm thử và cập nhật local ngày 26/11/2026

Phạm vi triển khai theo yêu cầu mới: máy tính cá nhân, Docker Compose và PostgreSQL local. Không triển khai Vercel, không chuyển dữ liệu sang Neon và không thay đổi gói dịch vụ cloud.

## Các thay đổi đã áp dụng

- Giới hạn danh sách, nội dung, tải, re-index và xóa tài liệu theo workspace hiện tại; lọc nguồn tài liệu của workflow và bộ đếm dashboard.
- Chuyển đồng bộ Nova sang luồng riêng có thời hạn; khóa PostgreSQL giữ xuyên suốt việc tải và lưu snapshot để tránh hai lượt đồng bộ trùng nhau. Heartbeat chạy riêng khi worker đang chờ AI.
- Hiển thị “Hoàn tất một phần” khi công cụ chạy thành công nhưng AI chưa diễn giải được. Chủ hội thoại có nút thử lại phần trả lời AI từ kết quả đã lưu, không chạy lại công cụ nghiệp vụ.
- Thêm “Soạn email báo cáo” ở báo cáo đã lưu và chi tiết doanh số Nova. Chọn người nhận, tạo bản nháp kèm Excel, mở trang xem trước. Chỉ gửi khi người có quyền xác nhận trong luồng gửi hiện có.
- Giữ kiểm thử CI cho Docker local; bỏ các bước Vercel vừa bổ sung vào CI.

## Bằng chứng kiểm thử

- Backend: 258 ca đạt. Các ca PostgreSQL được chạy riêng thay vì dùng kết quả SQLite.
- PostgreSQL: 23 ca đạt và thêm 1 ca đạt kiểm tra khóa đồng bộ giữ được qua commit, chặn lượt trùng và nhả khóa sau khi hoàn tất.
- Giao diện: 43/44 ca đạt ở lượt chạy toàn bộ. Ca đổi mật khẩu còn lại dùng kỳ vọng cũ về trang sau đăng nhập; đã sửa để xác nhận đúng tài khoản, cờ bắt buộc đổi mật khẩu và quyền đọc dữ liệu, rồi kiểm tra trang Workspace. Chạy lại ca này đạt.
- TypeScript/Vite build thành công. Bundle biểu đồ vẫn có cảnh báo kích thước trên 500 kB.
- Sáu đường dẫn local `/`, `/login`, `/workspace`, `/reports`, `/api/health`, `/api/health/ready` trả HTTP 200 sau cập nhật.
- Môi trường kiểm thử riêng dùng dữ liệu giả lập và phản hồi AI kiểm soát được. Đây không phải kiểm chứng quota hoặc chất lượng model thật trên 1.000 câu hỏi.

## Database và sao lưu

Web ở http://localhost:4180 sử dụng database `apbwas` trên service Docker `postgres`. Connected Mode được bật và SAMPLE_DATA=false. Không sử dụng database cloud cho web local.

Bản sao lưu trước cập nhật: `backups/local-20261126-hardening.dump`, kèm `backups/local-20261126-hardening.manifest.json`. Đã khôi phục vào database kiểm thử riêng và đối chiếu số dòng cùng SHA-256 của dữ liệu đủ 47 bảng. Database khôi phục thử đã được xóa; bản sao lưu vẫn được giữ. Tệp chứa thông tin nhạy cảm, không đưa lên Git.

Chạy lại dự án từ thư mục gốc:

```powershell
docker compose up -d --build --wait
```

Tạo bản sao lưu local mới bằng tiện ích hiện có:

```powershell
powershell -ExecutionPolicy Bypass -File scripts/backup.ps1
```

Không có lịch sao lưu tự động nào được tạo trong lần cập nhật này. Môi trường kiểm thử cổng 4181 đã dừng để giảm tài nguyên, các service chính cổng 4180 vẫn chạy.
