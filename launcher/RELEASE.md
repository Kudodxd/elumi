Elumi đọc phụ đề trên màn hình hoặc nghe tiếng video, rồi dịch sang tiếng Việt ngay trên máy.

## Mac (`Elumi-mac.zip`)

Cần máy chip Apple (M1 trở lên), macOS 14 trở lên. Không cần cài Python hay Xcode.

1. Giải nén, kéo **Elumi** vào thư mục Ứng dụng (Applications) rồi mở.
2. Lần đầu macOS chặn vì app chưa có chữ ký của Apple. Vào Cài đặt hệ thống → Quyền riêng tư & Bảo mật, kéo xuống cuối, bấm **Vẫn mở** (Open Anyway).
3. Bật quyền trong Cài đặt hệ thống → Quyền riêng tư & Bảo mật → Ghi màn hình → **Elumi**, rồi thoát và mở lại app.
4. Trong cửa sổ Elumi, bấm **Tải model còn thiếu** (khoảng 3,9 GB, chỉ một lần).

Cài đặt và model nằm ở `~/Library/Application Support/Elumi`. Cài bản mới hơn thì macOS hỏi lại quyền Ghi màn hình: xoá Elumi khỏi danh sách bằng nút −, rồi thêm lại bằng nút +.

## Windows (`Elumi-windows.zip`)

Cần Windows 10 (bản 2004) hoặc Windows 11, 64 bit, CPU có AVX2 (Intel Core từ 2013 hoặc AMD Ryzen). Nên có card đồ hoạ rời và driver mới.

1. Giải nén cả thư mục vào ổ còn trống khoảng 6 GB, ví dụ `D:\Elumi`. Đừng đặt trong Program Files.
2. Mở **Elumi.exe**. Nếu Windows báo "đã bảo vệ máy tính của bạn", bấm Thông tin thêm → **Vẫn chạy** (Run anyway).
3. Trong cửa sổ Elumi, bấm **Tải model còn thiếu** (khoảng 3,9 GB, chỉ một lần).

Nghe giọng nói nên để Qwen3-ASR (mặc định). Whisper trên Windows chạy bằng CPU nên chậm, máy yếu có thể không kịp theo video. Bản này đã chạy thử trên Windows thật nhưng chưa thử trên máy có card đồ hoạ.

Phím tắt và những điểm khác bản Mac nằm trong file `Huong dan.txt`.
