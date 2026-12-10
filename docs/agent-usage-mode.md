# Chế độ hạn mức sử dụng Agent

`system_settings.limits.usage_limits_enabled` điều khiển hạn mức lượt gọi và ngân sách token nội bộ. Khi tắt, áp dụng cho trợ lý mặc định, tất cả Agent và các phiên bản đã xuất bản; không cần sửa snapshot phiên bản.

Khi tắt:

- Không chặn yêu cầu mới vì số lượt mỗi phút, token đã dùng trong 30 ngày hoặc token dự trù của lượt đang chạy.
- Không chặn kế hoạch hoặc phần trả lời cuối vì vượt `token_budget` của Agent.
- Vẫn ghi UsageRecord và token thực tế. Các giá trị ngân sách được giữ để Admin có thể bật lại.

Admin bật/tắt tại Quản trị → AI & quy tắc duyệt. Client cũ không gửi trường chế độ sẽ giữ lựa chọn hiện có. Màn hình cấu hình Agent hiển thị ngân sách đang bị bỏ qua khi tắt hạn mức.

Phân quyền, nguồn dữ liệu được phép, phê duyệt, chống ghi trùng, kích thước phản hồi model, giới hạn bước và timeout kỹ thuật vẫn có hiệu lực. Hạn mức đăng nhập, khôi phục mật khẩu và gửi email được quản lý riêng.

HTTP 429 trả từ nhà cung cấp AI là quota hoặc giới hạn tốc độ của API key ở phía nhà cung cấp. Chế độ APBWAS không thay đổi quota đó; lỗi được hiển thị rõ nguồn gốc. Không tự đổi model hoặc lặp gọi vô hạn khi nhận 429.

Kiểm thử: `backend/tests/test_unlimited_usage.py`, cùng các ca kiểm tra Agent, phân quyền, phân tích và provider. Triển khai local ngày 02/12/2026 theo yêu cầu tắt hạn mức cho toàn bộ Agent.
