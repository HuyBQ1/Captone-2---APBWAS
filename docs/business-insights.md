# Cảnh báo kinh doanh và truy vết câu trả lời

## Cảnh báo

Xem tại Tổng quan hoặc Thông báo → Cảnh báo kinh doanh. Worker kiểm tra mỗi phút khi backend và worker đang chạy.

- **Tồn kho:** cảnh báo khi số lượng hiện tại nhỏ hơn hoặc bằng ngưỡng của sản phẩm; hết hàng được đánh dấu nghiêm trọng.
- **Đơn chờ:** đếm đơn Nova có trạng thái `pending` và tuổi đơn từ 24 giờ trở lên. Chỉ đọc mã đơn, thời điểm tạo và trạng thái; không đọc thông tin cá nhân khách hàng.
- **Doanh thu giảm:** so sánh doanh thu ghi nhận ròng của hôm qua với ngày trước đó, theo múi giờ Asia/Ho_Chi_Minh. Cảnh báo khi giảm từ 30%, chỉ khi kỳ đối chiếu có doanh thu dương. Không kết luận nguyên nhân.

Mỗi cảnh báo có bằng chứng, công thức, thời điểm kiểm tra và liên kết dữ liệu liên quan. Điều kiện hết xảy ra sẽ tự chuyển sang “Đã kết thúc”; điều kiện xuất hiện lại sẽ mở lại. Nhận xử lý chỉ ghi nhận người phụ trách, không xóa hoặc kết thúc điều kiện đang xảy ra.

Employee chỉ xem cảnh báo tồn kho và không được nhận xử lý. Admin/Manager xem loại cảnh báo theo quyền dữ liệu, và được nhận xử lý khi có quyền nghiệp vụ tương ứng. Bell thông báo bao gồm cảnh báo đang mở chưa có người nhận xử lý trong phạm vi được cấp quyền.

Nếu nguồn Nova bị lỗi hoặc mốc đồng bộ đã quá 20 phút, hệ thống tạm dừng đánh giá điều kiện mới và giữ trạng thái cũ. Đơn chờ chỉ được kết thúc cảnh báo khi ảnh chụp đơn hàng còn mới. Dữ liệu trên website có độ trễ theo chu kỳ đồng bộ Nova hiện tại; đây không phải kết nối thời gian thực.

Giao diện hiển thị riêng thời điểm kiểm tra và lần đồng bộ cuối. Việc worker vừa kiểm tra không đồng nghĩa dữ liệu vừa được cập nhật. Khi đồng bộ bị chặn do sổ kho không khớp tồn hiện tại, cần đối soát dữ liệu trên nguồn bán hàng; không bỏ qua kiểm tra đối soát để mở cảnh báo.

Cảnh báo dùng phép tính trên database, không tiêu tốn quota model. Không tự gửi email, xác nhận đơn hoặc sửa tồn kho.

## Nguồn và cách tính

Trong kết quả chat hoặc chi tiết workflow, bấm **Nguồn & cách tính** để xem:

- Công cụ đã đọc dữ liệu, nguồn và kỳ/bộ lọc truy vấn.
- Thời điểm đọc, mốc đồng bộ được lưu tại lần chạy và múi giờ.
- Giá trị chỉ tiêu, công thức tính và tối đa 20 dòng đối chiếu.
- Liên kết tài liệu nguồn nếu câu trả lời dùng kho tri thức.

Giá trị lấy từ kết quả công cụ đã lưu. Tệp tài chính có thể dùng các chỉ tiêu đã lưu cùng tệp. Lượt chạy cũ chưa lưu mốc đồng bộ sẽ hiển thị rõ là không có thông tin đó; không gán mốc đồng bộ mới vào dữ liệu cũ. Khi quyền bị thu hồi, API truy vết kiểm tra lại quyền đối với công cụ và nguồn tài liệu/tệp.

Triển khai database bổ sung bảng `business_alerts` bằng migration `0014`; không thay thế dữ liệu doanh nghiệp hiện có.
