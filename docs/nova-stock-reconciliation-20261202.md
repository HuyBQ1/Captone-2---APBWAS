# Sửa đối soát kho Nova — 02/12/2026

## Nguyên nhân

Connector cũ dựng lại số dư bằng cách đi ngược ID chứng từ, bắt đầu từ tồn hiện tại. Nova có chứng từ số dư đầu kỳ và điều chỉnh đầu kỳ được nhập bổ sung sau các giao dịch lịch sử. ID là khóa phân trang, không phải thứ tự hạch toán. Đi ngược ID tạo số dư âm giả ở bốn sản phẩm. Chỉ đổi sang sắp thời gian cũng chưa đúng vì một số chứng từ mở kho được ghi nhận sau các giao dịch nhập hồi tố.

Đối chiếu đầy đủ nguồn cho thấy tổng delta khớp tồn hiện tại ở cả 56 sản phẩm. Các chứng từ đầu kỳ được xác định từ quy ước nguồn hiện hành (`development_opening_stock` và `simulation_dataset_rebalance`), đối chiếu với mã nguồn Nova tạo các chứng từ đó.

## Thay đổi

`reconcile_inventory` kiểm tra đầy đủ ID, sản phẩm, delta nguyên, múi giờ và tính duy nhất của chứng từ. Tổng biến động từng sản phẩm phải khớp tồn nguồn; sản phẩm Nova bắt đầu ở số dư không và có chứng từ nhập kho đầu kỳ.

Số dư được dựng từ chứng từ mở kho, điều chỉnh đầu kỳ, rồi đến các giao dịch theo thời gian nguồn và ID để phân định cùng thời điểm. Mỗi số dư trung gian phải không âm và số dư cuối phải đúng tồn nguồn. Không đổi ID, timestamp, delta hay lý do gốc; không loại chứng từ để làm khớp. Thiếu chứng từ, sai tổng hoặc âm trung gian vẫn từ chối toàn bộ snapshot trước khi thay dữ liệu local.

Kết quả đồng bộ lưu phương pháp, số sản phẩm/chứng từ đã kiểm tra và cách hiểu số dư. Lịch sử kho hiển thị giải thích Trước/Sau là số dư đối soát theo đầu kỳ đã điều chỉnh; thời gian trên dòng vẫn là thời gian chứng từ gốc.

## Xác minh

- 37 kiểm thử liên quan đạt, gồm chứng từ nhập muộn, hồi tố ngày, ID khác thứ tự thời gian, tổng sai, thiếu/trùng chứng từ, âm trung gian, phân quyền và bảo toàn kho tri thức. Frontend build đạt.
- Đối soát lại dữ liệu nguồn: 56 sản phẩm, 1.029 chứng từ, 56 chứng từ mở kho và 55 điều chỉnh đầu kỳ; giữ đủ chứng từ và không có số dư âm.
- Đồng bộ thành công lúc 01:22:05 ngày 02/12/2026, Asia/Ho_Chi_Minh: 56 sản phẩm, 504 đơn, 673 dòng sự kiện bán/hoàn.
- Đọc API tồn kho độc lập sau đồng bộ: 56 sản phẩm khớp, không có chênh lệch.
- Lỗi đồng bộ được xóa; bộ theo dõi xác nhận nguồn còn mới, mở ba cảnh báo tồn kho và một cảnh báo tổng hợp đơn chờ quá hạn.
- Chín tài liệu đang lập chỉ mục và Trợ lý tri thức phiên bản 4 được giữ nguyên. Các dịch vụ local ở trạng thái sẵn sàng.

Backup trước cập nhật: `backups/apbwas-20261202-012105.dump`.
