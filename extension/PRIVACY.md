# Quyền riêng tư của VanishCam 0.2.7 Preview

VanishCam xử lý hình camera trên máy trong trình duyệt. Extension không có máy chủ, tài khoản, quảng cáo, phân tích sử dụng hoặc chức năng tải video lên dịch vụ AI.

## Dữ liệu được xử lý

- Khung hình camera do Google Meet đã xin quyền truy cập.
- Mặt nạ vùng người, nền phòng đã quét và hình xem trước sau xử lý.
- Mã mục tiêu, vị trí và thống kê màu sắc vùng người để bám người được chọn trong phiên. Không trích xuất đặc trưng nhận dạng khuôn mặt, không tạo danh sách danh tính.
- Trạng thái phiên, số người mô hình phát hiện và thời gian xử lý để hiển thị trong popup.

Những dữ liệu này được giữ trong bộ nhớ của phiên, không ghi vào storage, IndexedDB hoặc file. Khi track camera cuối cùng dừng hoặc trang đóng, worker và iframe bị hủy. Mô hình và thư viện là file có sẵn trong gói cài.

Video sau xử lý được trả về Google Meet. Meet vẫn thực hiện truyền âm thanh/video của cuộc họp theo chức năng và chính sách riêng của Google. Extension không thay thế quyền truy cập camera/microphone của trình duyệt và không xử lý nội dung âm thanh; track microphone được chuyển nguyên vẹn.

Phần animation hướng dẫn cử chỉ dùng hình vẽ SVG trong gói cài. Không sử dụng camera, không thu thập cử chỉ người xem, không gửi dữ liệu hoặc tải tài nguyên mạng và không chèn vào video cuộc họp.

## Quyền extension

Chỉ yêu cầu quyền truy cập `https://meet.google.com/*` để nối luồng camera và kết nối popup với tab Meet. Không có quyền lịch sử, downloads, tabCapture, debugger, nativeMessaging hoặc truy cập mọi website. `wasm-unsafe-eval` chỉ cho phép mô hình WASM đã đóng gói thực thi trong origin extension; không có JavaScript từ xa.

## Giới hạn

Bản thử nghiệm cho chọn một mục tiêu giữa nhiều người nhưng chưa xác minh danh tính khuôn mặt và không bảo đảm che người trong mọi điều kiện. Ngoại hình/quần áo tương tự, đổi vị trí hoặc che khuất có thể gây nhầm mục tiêu. Khi theo dõi không đủ chắc chắn, hệ thống có thể giữ nguyên khung hình đã xử lý. Bấm Hiện lại để tiếp tục camera thật. Nên kiểm tra từ phía người nhận trong cuộc gọi thử trước khi sử dụng.

Tài liệu này mô tả gói 0.2.7 hiện tại. Trước khi phát hành trên cửa hàng, cần bổ sung thông tin nhà phát triển/liên hệ thực tế và đăng chính sách ở một địa chỉ công khai.
