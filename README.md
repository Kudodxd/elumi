# Màn Dịch

Đọc chữ trên màn hình Mac và dịch sang tiếng Việt (hoặc ngôn ngữ khác).

## Mở app

Nhấp đúp `Màn Dịch.app`, hoặc chạy `./run.sh` trong Terminal. Nên dùng
`Màn Dịch.app`: khi đó quyền Ghi màn hình chỉ cấp cho riêng app này. Mở bằng
Terminal thì macOS cấp quyền cho cả Terminal.

App nằm trên thanh menu, biểu tượng 译, không có ở Dock.

Lần đầu cần bật quyền: Cài đặt hệ thống → Quyền riêng tư & Bảo mật → Ghi màn
hình → bật "Màn Dịch", rồi thoát và mở lại app.

## Dùng

- **Dịch phụ đề trực tiếp**: kéo chuột bao quanh dải phụ đề. Bản dịch hiện trong
  khung nổi ngay bên dưới hoặc bên trên. Kéo khung để dời chỗ, bấm ✕ để dừng.
- **Dịch một vùng màn hình**: kéo chuột bao quanh vùng cần dịch. Bản dịch đè lên
  chữ gốc. Bấm chuột hoặc Esc để đóng.
- Khi video đang toàn màn hình: đưa chuột lên mép trên để hiện thanh menu, bấm 译.

## Dịch bằng gì

- **Google Translate**: không cần khoá. Đây là địa chỉ không chính thức nên
  Google có thể giới hạn hoặc đổi bất cứ lúc nào.
- **Claude**: cần khoá API, tính tiền theo lượng dùng. Khoá lưu trong Keychain.
  Đổi model trong cửa sổ app nếu muốn nhanh hoặc rẻ hơn. Model mặc định,
  `claude-opus-5-6`, yêu cầu Anthropic lưu dữ liệu 30 ngày.

OCR chạy trên máy. Chỉ phần chữ đọc được gửi tới dịch vụ dịch, không gửi hình ảnh.

## Dành cho người sửa code

- Thêm ngôn ngữ đích: thêm một dòng trong `man_dich/languages.py`.
- Chạy kiểm thử: `.venv/bin/python -m pytest`. Gọi Google thật: thêm `-m network`.
- Dời thư mục hoặc chạy lại `build_app.sh` thì macOS sẽ hỏi lại quyền.
