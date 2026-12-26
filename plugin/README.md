# Màn Dịch cho YouTube

Plugin Chrome chạy độc lập, không cần mở ứng dụng Màn Dịch. Hiện phụ đề gốc (vàng)
và bản dịch tiếng Việt (trắng) ngay trên video YouTube.

## Cài

1. Mở `chrome://extensions` trong Chrome, bật **Chế độ dành cho nhà phát triển** (Developer mode) ở góc trên bên phải.
2. Bấm **Tải tiện ích đã giải nén** (Load unpacked) và chọn thư mục `plugin` này.
3. Tải lại các trang YouTube đang mở.

Sau khi mã thay đổi, bấm nút tải lại của plugin trong `chrome://extensions`.

## Dùng

- Nút logo (màn hình đội dấu mũ, có dấu nặng bên dưới) trên thanh điều khiển của video: bật
  hoặc tắt. Đang bật thì hai dấu màu vàng. Plugin nhớ lựa chọn cho các video sau.
- Bấm vào một từ trong dòng vàng: video tạm dừng và hiện nghĩa. Bấm ✕ để xem tiếp.
- **☰**: danh sách 60 câu gần nhất đã qua. Bấm vào một câu để quay lại đó.

## Phụ đề và bản dịch lấy từ đâu

- Lời gốc: phụ đề của YouTube theo đúng tiếng đang nói. Nếu có, ưu tiên phụ đề do người
  làm, sau đó tới phụ đề tự động. Video không có phụ đề tiếng đó thì dùng phụ đề YouTube
  chọn sẵn, thường là tiếng Anh.
- Bản dịch: phụ đề tiếng Việt do kênh đăng nếu có, không thì bản dịch tự động của YouTube.
- Nghĩa của từ: bộ dịch có sẵn trong Chrome (từ bản 138, chạy trên máy, lần đầu Chrome tự
  tải gói ngôn ngữ) và Wiktionary tiếng Anh. Từ được bấm sẽ gửi tới Wiktionary.

## Giới hạn

- Video không có phụ đề rời, kể cả khi chữ in sẵn trong hình, thì không dịch được. Dùng
  ứng dụng Màn Dịch cho các video đó.
- YouTube không có cách chính thức để plugin đọc phụ đề. Khi YouTube đổi trang, plugin có
  thể hỏng và phải sửa `page.js` hoặc phần "Tải phụ đề" trong `content.js`.
- Chỉ chạy ở trang xem video của YouTube trên máy tính, chưa có Shorts và Netflix.

## Kiểm thử

`node --test plugin/cues.test.js` thử phần tính toán trong `cues.js`.
