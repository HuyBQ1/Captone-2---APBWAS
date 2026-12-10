# Triển khai và phục hồi APBWAS trên Vercel

Project production là cap6/apbwas-nova-commerce. HTTP dùng Dockerfile.vercel, gồm React và FastAPI cùng origin. Worker chạy trong Vercel Daemons. PostgreSQL đặt tại Neon và Redis đặt tại Upstash. Cấu hình production và khóa giải mã nằm trong Environment Variables/Secrets của project.

## Phát hành có backup và migration

Chạy từ thư mục dự án bằng PowerShell, sau khi Docker và Vercel CLI đã xác thực.

```powershell
./scripts/release_vercel.ps1 -DatabaseEnvFile outputs/vercel-apbwas-private/.env.production.private
```

Script dựng image, tạo backup Neon kèm dấu vân tay dữ liệu, chạy alembic upgrade head trong container riêng rồi triển khai. Lỗi backup hoặc migration dừng phát hành. Thư mục staging đã liên kết project nằm tại outputs/vercel-apbwas-cloud. Biến kết nối trong tệp riêng cần trỏ tới database của project, ưu tiên DATABASE_URL_UNPOOLED.

Migrations cần tương thích với bản ứng dụng đang phục vụ. Với thay đổi phá vỡ schema, chia thành các bước thêm cấu trúc, chuyển dữ liệu rồi loại cấu trúc cũ ở bản phát hành tiếp theo.

## Backup độc lập

```powershell
./.venv/Scripts/python.exe scripts/cloud_database.py backup --env-file outputs/vercel-apbwas-private/.env.production.private --archive backups/neon-before-release.dump
```

Mỗi lần chạy cần đường dẫn archive mới. Backup dùng snapshot PostgreSQL nhất quán, gồm tài khoản, lịch sử, tài liệu và tệp đã lưu trong DB. Tệp .manifest.json đi cùng chứa số dòng và SHA-256 của từng bảng. Giữ cả hai tệp trong nơi lưu trữ riêng có giới hạn truy cập.

Khóa MAIL_ENCRYPTION_KEY, LLM_ENCRYPTION_KEY nếu có và AUDIT_KEY cần được bảo quản riêng cùng quy trình khôi phục. Backend phục hồi phải dùng đúng khóa đã tạo dữ liệu để đọc cấu hình được mã hóa và kiểm tra lịch sử audit.

## Khôi phục thử

Tạo database PostgreSQL trống có hỗ trợ extension vector, rồi đặt URL của database đó trong tệp môi trường riêng.

```powershell
./.venv/Scripts/python.exe scripts/cloud_database.py restore --env-file outputs/restore-target.private.env --archive backups/neon-before-release.dump
```

Restore từ chối database đã có bảng, khôi phục trong giao dịch và đối chiếu dấu vân tay từng bảng. Chỉ chuyển cấu hình ứng dụng sang database phục hồi khi đối chiếu đạt và đã kiểm tra đăng nhập, tài liệu, model và audit.

## Kiểm tra sau phát hành

- /api/health/ready phải báo PostgreSQL và Redis sẵn sàng.
- Kiểm tra heartbeat worker và thời điểm đồng bộ Nova trong màn hình quản trị/kết nối.
- Kiểm tra đăng nhập, xem báo cáo và tạo bản nháp email có tệp.
- Agent hiển thị “Hoàn tất một phần” khi công cụ đã hoàn tất nhưng diễn giải AI lỗi. Nút thử lại chạy phần diễn giải từ biên nhận công cụ đã lưu.

CI dựng image Vercel và kiểm tra API, đường dẫn SPA, callback Gmail và phản hồi 404 cho API/tài nguyên không tồn tại.
