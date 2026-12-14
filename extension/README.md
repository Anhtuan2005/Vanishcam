# VanishCam cho Google Meet · 0.2.7 Preview

Extension thử nghiệm cho Chrome/Edge: **chọn một người trong khung hình nhiều người**, **Normal Vanish**, quét nền phòng thật bằng cách dịch người trong khung hình, và nút **Biến mất / Hiện lại**. Xử lý ngay trên máy; không cần mở ứng dụng Python, OBS hay máy chủ AI.

Đây là bản thử nghiệm cài bằng **Load unpacked**, chưa được đăng lên Chrome Web Store hoặc Edge Add-ons. Đã kiểm tra luồng video gửi/nhận WebRTC và mô hình thật trong Chromium. Chưa xác nhận trong một cuộc họp Google Meet với tài khoản và người tham gia thứ hai, hoặc kiểm thử riêng toàn bộ luồng trên Edge.

## Cài trên máy này

1. Mở `chrome://extensions` trong Chrome, hoặc `edge://extensions` trong Edge.
2. Bật **Developer mode / Chế độ nhà phát triển**.
3. Chọn **Load unpacked / Tải tiện ích đã giải nén**, chọn thư mục `E:\Vanishcam\extension\dist` (thư mục chứa `manifest.json`).
4. Ghim VanishCam lên thanh công cụ. **Tải lại các tab Google Meet đã mở** để extension bắt được lần mở camera tiếp theo.
5. Mở màn hình xem trước của Meet, chọn **camera thật** và bật camera. Bấm biểu tượng VanishCam.

Nếu dùng máy khác, giải nén `artifacts/VanishCam-Meet-0.2.7.zip` rồi chọn thư mục vừa giải nén ở bước 3. Không chọn thư mục source `extension` hoặc `.test-build`.

Đã cài bản cũ từ thư mục `dist`? Bấm nút **Tải lại** trên thẻ VanishCam trong trang quản lý extension, rồi **tải lại trang Meet**. Chỉ đóng/mở popup hoặc chuyển sang phòng họp khác trong cùng trang không bảo đảm cập nhật mã của tab. Kiểm tra số phiên bản `0.2.7` ở cuối popup.

Meet có hình nhưng VanishCam trống? Sau khi cập nhật extension, tab đang mở có thể còn phần kết nối cũ. Từ bản 0.1.2, popup hiển thị **Tab Meet cần tải lại**, có nút **Tải lại tab Meet**. Nút này chỉ tải lại khi bạn bấm; có thể phải vào lại cuộc họp. Khi tab đã kết nối mà chưa có luồng camera, popup sẽ hướng dẫn bật camera hoặc tắt/bật lại camera trong Meet.

## Biến mất mà vẫn ở trong hình

1. Giữ camera cố định. Nếu có nhiều người, bấm nút xanh **Chọn Người…** ngay dưới video, theo số trên khung của bạn. Nút đề xuất người có khung lớn nhất lúc bảng chọn mở, không tự chọn thay bạn. Nếu số không đúng, dùng danh sách **Người khác…** để chọn số của bạn. **Chỉ chọn chính bạn một lần**, không cần chọn hoặc bỏ chọn người xung quanh. Khung xanh có dấu ✓ là người được chọn để áp dụng hiệu ứng biến mất. Sau khi bấm, bảng hiện **Đang chọn Người…**, chờ AI xác nhận rồi bật **Quét nền phòng**. Nếu lệnh bị từ chối hoặc quá 5 giây chưa nhận phản hồi, bảng báo lý do để thử lại. Khi chỉ có một người từ đầu, extension tự chọn người đó; nếu đã thấy nhiều người, bước chọn được giữ cho tới khi bạn chọn, kể cả khi AI tạm bỏ sót người phía sau.
2. Bấm **Quét nền phòng**. Dịch **cả đầu, vai và ghế** theo mũi tên đến vạch **Đầu + vai ở đây** trong ô xem trước để lộ phần phòng trong **viền vàng**. Giữ khi giao diện yêu cầu, rồi đổi bên theo hướng dẫn. Nếu người khác vẫn đứng che phần nền cần lấy, đợi họ dịch ra khỏi phần đó. Khi hiện **Chờ bạn dịch người**, việc ngồi chờ không thu được nền đang bị che. **Đang lấy nền** là lúc camera đã thấy vùng cần thu và cần giữ tư thế ổn định.
3. Trở về giữa hình. Phần trăm thể hiện vùng nền thực sự đã nhìn thấy ổn định, không phải bộ đếm thời gian. Khi đủ nền cho vùng người hiện tại, nút **Biến mất** mới mở.
4. Bấm **Biến mất**. Vùng người chuyển sang nền thật trong khoảng 0,65 giây. Khi hoàn tất, phần bên trong mặt nạ được thay toàn bộ, không giữ độ trong suốt của người.
5. Bấm **Hiện lại ngay** bất cứ lúc nào. Có thể đóng popup trong lúc hiệu ứng chạy.

Nếu tiến độ chưa đủ, phần phòng đó vẫn đang bị che hoặc chưa ổn định: dịch rộng hơn, đổi tư thế hoặc dịch ghế, nhưng vẫn giữ người trong hình. Nếu hết chỗ dịch ngang, lùi ghế ra xa camera rồi đổi bên; giữ camera cố định. Không có bước tạo nền giả. Vùng nền đã thu chỉ nằm trong RAM của phiên camera. Tắt camera hoàn toàn, tải lại trang, đổi độ phân giải, đổi góc máy hoặc đổi phòng sẽ cần quét lại.

Bản 0.2.6 sửa việc báo **Giữ ở đây** quá sớm khi chưa dịch đủ xa: hai bên vẫn che cùng một dải nền, khiến tiến độ mắc lại dù làm theo hướng dẫn. Điều kiện đủ nền vẫn yêu cầu tất cả điểm ảnh cần thay thế đã được nhìn thấy ổn định qua ít nhất bốn lần quan sát trong tối thiểu 400 ms. Thời gian thực tế phụ thuộc tốc độ AI, độ rộng người/ghế và vùng nền được để lộ; dùng GPU không tự giải quyết phần nền còn bị che.

Bản 0.2.7 phân biệt rõ chờ dịch người và chờ thu nền ổn định dựa trên vùng nền còn thiếu cùng mặt nạ người. Mũi tên nối vị trí người hiện tại với vạch cần đến và lật đúng theo ô xem trước. Mũi tên chỉ ở popup, không đi vào video cuộc họp. Video người gần như ngồi yên có thể giữ ở 15% dù đã chờ 45 giây; đây không phải bộ đếm thời gian hoặc lời hứa quét xong sau một số giây cố định.

Popup hiển thị video sau xử lý VanishCam, **trước hiệu ứng riêng của Meet**, và lật ngang để dễ điều khiển. Luồng trả về Meet không bị lật. Khung chọn người, vạch xanh và viền vàng chỉ ở popup, không được vẽ vào cuộc gọi. Tắt nền ảo của Meet nếu muốn thấy phòng thật sau khi biến mất.

Bản 0.1.1 bỏ giới hạn xem trước 2 FPS. Ảnh được gửi theo khung hình thực với một ảnh đang chờ giải mã tối đa; đóng popup thì dừng gửi ảnh xem trước. Kiểm thử cục bộ đo khoảng 22 FPS với camera tổng hợp và 23,5 FPS khi chạy mô hình thật. Số FPS trên ảnh là tốc độ ô xem trước, không phải tốc độ AI. Khi ẩn, video vẫn phụ thuộc tốc độ AI.

Quét nền hoàn tất khi mọi điểm ảnh thực sự cần dùng cho tư thế hiện tại đã được thu đủ và người trở lại gần vị trí ban đầu; không chờ các góc thừa của tư thế ban đầu. Không bỏ qua điểm ảnh thiếu hoặc dùng nền giả để làm đầy thanh tiến độ.

## Animation hướng dẫn cử chỉ

Bấm **Hướng dẫn cử chỉ** ngay dưới video, rồi chọn Naruto, Teleport, Normal Vanish hoặc Spider Web. Animation tự lặp, có câu hướng dẫn theo từng bước. Bấm ngay trên hình để tạm dừng/phát tiếp, hoặc dùng Tab rồi Space/Enter. Biểu tượng nhỏ hiện khi rê chuột, khi điều khiển bằng bàn phím hoặc khi đang dừng; không còn hàng nút lớn bên dưới hình. Có thể mở hướng dẫn kể cả khi chưa bật camera.

Cả bốn mẫu dùng icon mặt và tay nét xanh đơn giản, không có tóc, thân người hoặc bốn dấu góc quanh mặt. Naruto tạo chữ thập bằng hai cặp ngón trỏ/giữa; Teleport đưa hai ngón lên trán. Spider Web dùng tay đối diện mẫu cũ, mở ngón cái/trỏ/út, gập hai ngón giữa vào lòng tay và đưa lòng bàn tay ra trước theo thế bắn tơ. Mẫu Doctor Strange đã được bỏ khỏi extension.

Đường đi của tay, góc cổ tay và độ gập ngón thay đổi liên tục; tay chậm lại khi vào tư thế giữ. Vòng vẽ theo nhịp màn hình khi mục hướng dẫn đang mở; tốc độ thực tế phụ thuộc trình duyệt và tải máy.

Đây là phần minh hoạ các cử chỉ của thư viện desktop. **Extension hiện vẫn dùng nút Biến mất / Hiện lại với Normal Vanish; chọn mẫu hướng dẫn không bật hiệu ứng hoặc nhận diện cử chỉ.** Animation chỉ nằm trong popup, không xuất hiện trong video gửi cho Meet. Thu gọn mục hướng dẫn để các nút quét nền/biến mất trở lại ngay dưới khung hình.

Animation vẽ bằng SVG tại máy, không tải video hay chạy thêm AI. Thu gọn hướng dẫn hoặc ẩn popup sẽ dừng vòng vẽ. Nếu hệ điều hành bật giảm chuyển động, bấm **Phát hướng dẫn** để xem.

## Phạm vi bản này

- Chọn **một mục tiêu** giữa nhiều người; người khác tiếp tục xuất hiện trong video khi các vùng người tách biệt. Quét nền loại trừ vùng cơ thể của tất cả người được phát hiện, kể cả người đứng yên và dấu vết vừa mất trong thời gian ngắn.
- Bám mục tiêu theo vùng người, chuyển động và màu sắc trong phiên; **chưa xác minh khuôn mặt** như bản desktop. Người có ngoại hình/quần áo tương tự, thay thế vị trí hoặc che khuất có thể gây nhầm. Đây vẫn là bản thử nghiệm.
- Khi mất dấu lâu, có nhiều ứng viên giống nhau hoặc hai vùng người chồng lên nhau, lúc đang ẩn sẽ **giữ toàn bộ khung hình đã xử lý**. Bấm **Hiện lại ngay** rồi chọn lại người khi được yêu cầu. Không tự chuyển sang người duy nhất còn lại sau khi khóa mục tiêu bị mất. Khi tạm giữ hình, chuyển động của người khác cũng tạm dừng.
- Bấm **Đổi người** để mở lại bảng chọn. Đổi người được chọn sẽ xóa nền cũ và yêu cầu quét lại. Không đổi mục tiêu khi đang ẩn; bấm Hiện lại trước. Phần phòng chưa từng lộ ra vẫn cần được camera nhìn thấy, dù AI đã giữ đúng người.
- Chưa chuyển hiệu ứng Teleport, Naruto, Spider Web hoặc nhận diện cử chỉ sang extension.
- Video tối đa 640 px ở cạnh dài. Lúc bình thường camera vẫn được vẽ tới 30 FPS. Khi ẩn, tốc độ video phụ thuộc tốc độ AI; mẫu GPU đo trong Chromium trên máy phát triển khoảng 0,10–0,15 giây mỗi hình, không phải 30 FPS.
- AI ưu tiên WebGPU; CPU là phương án dự phòng chậm hơn đáng kể. Khi popup ghi CPU, giữ mỗi bên ít nhất 4 giây lúc quét nền. Khởi động lần đầu cần nạp mô hình và biên dịch GPU. Nếu có lỗi AI, dùng **Hiện lại ngay** rồi tải lại Meet.
- Chỉ xử lý camera từ `getUserMedia` trên `https://meet.google.com/`. Không xử lý chia sẻ màn hình, website khác hoặc video ghi sẵn của Meet. Việc Meet thay đổi cách lấy camera có thể cần cập nhật extension.
- Không phải công cụ bảo đảm ẩn danh: chất lượng mặt nạ còn phụ thuộc ánh sáng, tóc, tay, che khuất và kết quả mô hình. Kiểm tra video phía người nhận trước khi sử dụng trong cuộc họp thật.

## Kiểm tra trong cuộc gọi thật

1. Vào một cuộc họp thử bằng máy chạy extension và một thiết bị/tài khoản thứ hai.
2. Quan sát ở thiết bị thứ hai: bấm Biến mất / Hiện lại, đóng popup, bật/tắt camera và đổi camera.
3. Xác nhận microphone vẫn có tiếng, hình ẩn không ló người trở lại và việc gọi lại camera không giữ nền cũ.
4. Chọn mình khi có người phía sau, quét nền rồi biến mất. Kiểm tra người phía sau vẫn chuyển động. Cho hai người đi sát/che nhau để kiểm tra trạng thái giữ hình, nút Hiện lại và chọn lại. Thử riêng Chrome và Edge.

Luồng WebRTC cục bộ đã được kiểm tra tự động; checklist trên vẫn cần kiểm chứng trong sản phẩm Meet thật trước khi phát hành rộng rãi.

## Phát triển

Yêu cầu Node 22 và model desktop đang có trong repo. Không cần Python để chạy extension.

```powershell
cd E:\Vanishcam\extension
npm ci
npm test
npm run build
npx playwright install chromium
npm run test:browser
npm run test:multi
npm run test:picker
npm run test:gestures
npm run test:commands
npm run test:preview
npm run test:connection
npm run package
```

- `src/main.js`: nối camera thật với track canvas gửi cho Meet; giữ nguyên track âm thanh, xử lý clone/stop và thiết bị camera.
- `src/content.js`: kết nối popup với trang và iframe xử lý; lệnh điều khiển qua MessagePort riêng và chỉ trả thành công sau khi worker xác nhận.
- `src/engine.js` + `src/worker.js`: worker trong origin extension; dùng CSP cho WASM đóng gói sẵn, không nạp code từ CDN.
- `src/ai.js`: RTMDet-Ins tiny và ONNX Runtime Web; GPU ưu tiên, WASM dự phòng.
- `src/core.js`: quét nền loại trừ tất cả người, chỉ thay vùng mục tiêu, giữ hình khi không chắc chắn.
- `tests/scan-guidance.test.mjs`: người mô phỏng làm theo đúng hướng dẫn move/hold/return để tái hiện việc dừng quá sớm và lặp hai bên. `scripts/diagnose-room-scan.mjs` giữ phép so sánh có kiểm soát cho lỗi này; báo cáo trong `artifacts/scan-diagnosis` không nằm trong gói cài.
- `src/tracker.js`: mã vùng người ổn định, chọn mục tiêu trong phiên, so khớp hình học/màu sắc và ngừng tự nhận lại khi mất dấu lâu.
- `src/commands.js`: kiểm tra lệnh và mã phiên chọn người qua các cầu nối.
- `src/gesture-motion.js` + `src/gesture-guide.js`: chuyển động tay bằng SVG và điều khiển phần hướng dẫn bên dưới video; độc lập với xử lý camera. `npm run demo:gestures` xuất MP4 minh hoạ Naruto/Teleport từ cùng bộ vẽ (cần FFmpeg trên PATH); thêm `-- --spider` để xuất Spider Web. Video này không nằm trong gói extension.
- `tests/gesture-guide.mjs`: kiểm tra chuyển động thật theo thời gian, bốn mẫu cử chỉ, phát/dừng bằng chuột và bàn phím, biểu tượng tự ẩn, ngừng vẽ khi thu gọn, giảm chuyển động và không gửi lệnh hiệu ứng. `test:preview` đo thêm FPS camera trong lúc mở animation.
- `tests/commands.mjs`: kiểm tra phản hồi thật từ worker, bấm chuột trên popup thanh công cụ Chrome, mã camera cũ, lệnh không tới worker và phục hồi sau hết thời gian chờ.
- `tests/picker.mjs`: giao diện tám khung chồng nhau, nút chọn riêng dưới video, chọn một lần, chọn từ danh sách, giữ đúng lệnh khi thứ tự đổi hoặc mục tiêu mất giữa lúc bấm, giới hạn chiều cao popup. Dùng API extension giả lập cho kiểm tra UI; kiểm thử nhiều người bên dưới đi qua cầu nối thật.
- `tests/multi-person.mjs`: chọn từ popup, quét nền khi có người khác, kiểm tra từng người trong video WebRTC nhận được và chọn lại bằng bàn phím.
- `tests/browser.mjs`: camera tổng hợp + detector riêng cho test, truyền qua hai RTCPeerConnection và kiểm tra hình nhận được. Detector test không được đưa vào `dist` hay ZIP.
- `tests/production.mjs`: kiểm tra model thật và gói production bằng một video Y4M cục bộ. Đặt `VANISHCAM_TEST_CAMERA` tới mẫu của bạn; chạy thêm `--cpu` để kiểm tra dự phòng CPU, hoặc `--multi` với mẫu có nhiều người để kiểm tra chọn mục tiêu và bắt đầu quét. Thêm `--640` để kiểm tra camera 640×360. Không đưa video cá nhân vào gói cài.

Model được kiểm tra SHA-256 khi build. Xem `PRIVACY.md`, `VALIDATION.md` và thư mục `licenses` về phạm vi dữ liệu và thư viện.
