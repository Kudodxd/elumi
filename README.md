# Elumi

Đọc chữ trên màn hình Mac hoặc Windows và dịch sang tiếng Việt (hoặc ngôn ngữ khác).
Trang này viết cho bản Mac; bản Windows xem `launcher/windows/files/Huong dan.txt`.

## Mở app

Nhấp đúp `Elumi.app`, hoặc chạy `./run.sh` trong Terminal. Nên dùng
`Elumi.app`: khi đó quyền Ghi màn hình chỉ cấp cho riêng app này. Mở bằng
Terminal thì macOS cấp quyền cho cả Terminal.

App nằm trên thanh menu, không có ở Dock. Biểu tượng là một màn hình đội dấu mũ, có dấu
nặng bên dưới như chữ "ộ".

Lần đầu cần bật quyền: Cài đặt hệ thống → Quyền riêng tư & Bảo mật → Ghi màn
hình → bật "Elumi", rồi thoát và mở lại app.

## Dùng

- **Dịch phụ đề trực tiếp**: kéo chuột bao quanh dải phụ đề. Bản dịch hiện trong
  khung nổi ngay bên dưới hoặc bên trên. Kéo khung để dời chỗ, bấm ❙❙ để tạm
  dừng rồi ▶ để dịch tiếp đúng vùng đó, bấm ✕ để dừng hẳn. Vùng phụ đề to hay nhỏ quá
  thì kéo cạnh hoặc góc của viền vàng để đổi kích cỡ, không phải chọn lại.
- **Đổi kích cỡ khung phụ đề**: kéo cạnh hoặc góc của khung, cả khi dịch phụ đề lẫn khi
  dịch giọng nói. App nhớ kích cỡ riêng cho từng kiểu. Câu dài hơn khung thì khung tự cao
  thêm. "Đặt lại" trong bảng ⚙ đưa khung về kích cỡ tự tính.
- **Dịch tiếp vùng phụ đề cũ**: dùng lại vùng của lần trước, không phải kéo chọn.
- **Dịch một vùng màn hình**: kéo chuột bao quanh vùng cần dịch. Bản dịch đè lên
  chữ gốc. Bấm chuột hoặc Esc để đóng.
- **Dịch giọng nói trong video**: nghe tiếng đang phát trên máy, không cần phụ đề
  và không phải kéo chọn vùng. Dòng vàng là lời gốc viết bằng chính ngôn ngữ đang
  nói, dòng trắng bên dưới là bản dịch. Xem mục "Nghe giọng nói" ở dưới.
- **Tùy chọn phụ đề**: bấm ⚙ trên khung phụ đề, hoặc nút "Phông, cỡ chữ, màu…"
  trong cửa sổ app. Bảng xếp giống phần Tùy chọn của phụ đề YouTube: phông, màu, cỡ
  chữ, nền ôm sát chữ, cửa sổ (cả khung), độ mờ và kiểu cạnh ký tự. Chọn là đổi ngay
  và được nhớ cho lần sau. Chưa dịch gì thì app hiện một khung mẫu để xem thử.
- **Xem nghĩa của từ**: khi dịch giọng nói, rê chuột lên dòng lời gốc (câu đứng yên
  khoảng 2,5 giây để kịp bấm) rồi bấm vào một từ. Thẻ nghĩa hiện từ đó, cách đọc (pinyin
  hoặc kana) và nghĩa. Khi dịch phụ đề trực tiếp, lời gốc nằm trong video nên bấm từ trong
  bảng "Các câu đã qua". Xem mục "Nghĩa của từ" ở dưới.
- **Các câu đã qua**: bấm ☰ trên khung phụ đề, hoặc mở từ cửa sổ app hay biểu tượng trên
  thanh menu, để xem lại lời gốc và bản dịch của câu bị lỡ. Câu nào chưa kịp dịch thì bấm
  "Dịch câu này". App giữ 2000 câu gần nhất, chỉ trong bộ nhớ: thoát app là hết.
- Phím tắt, dùng được cả khi video đang toàn màn hình: **⌃⌥D** dịch lại vùng cũ
  hoặc dừng, **⌃⌥P** tạm dừng hoặc dịch tiếp, **⌃⌥R** chọn vùng phụ đề mới,
  **⌃⌥V** bắt đầu hoặc dừng dịch giọng nói.

Lần đầu dùng, bấm "Tải model còn thiếu" trong cửa sổ app để tải model dịch và model nghe
(khoảng 3,9 GB). Đứt mạng thì bấm lại, app tải tiếp phần dở.

Sau vài câu đầu, app nhận ra cỡ chữ và vị trí của phụ đề rồi bỏ qua chữ có sẵn
trong cảnh phim. Chữ của cảnh nằm sát ngay cạnh phụ đề thì vẫn có thể bị đọc lẫn.

## Dịch bằng gì

Chọn trong mục "Dịch bằng" của cửa sổ app.

- **Hy-MT3 1.8B** (mặc định): chạy ngay trên máy, không gửi chữ đi đâu, tốn khoảng
  1,9 GB bộ nhớ. App mở sẵn model ở nền ngay khi khởi động.
  Nút tải trong app lấy file `models/Hy-MT3-1.8B-Q4_K_M.gguf` từ
  https://huggingface.co/tencent/Hy-MT3-1.8B-GGUF (1,35 GB, giấy phép Apache 2.0).
  Bấm "Sửa bảng tên…" để quy định cách dịch tên riêng, mỗi dòng một tên, ví dụ
  `白月 = Bạch Nguyệt`.
- **Hy-MT3 7B**: cùng loại, dịch đúng hơn nhưng chậm hơn khoảng 5 lần. Khi dịch phụ
  đề trên máy M4, bản dịch hiện sau khoảng 2 giây, có câu hơn 3 giây, nên hợp để
  dịch một vùng chữ đứng yên hơn là xem phim. Tốn khoảng 6 GB bộ nhớ. Cần file
  `models/Hy-MT3-7B-Q4_K_M.gguf` tải từ
  https://huggingface.co/tencent/Hy-MT3-7B-GGUF (5,15 GB, giấy phép Apache 2.0).
- **Apple Translation**: có sẵn trong macOS 26.4 trở lên, chạy trên máy và nhanh
  nhất, nhưng hay để nguyên tên kiểu Bai Yue và dịch phim kém hơn Hy-MT3. Gói
  ngôn ngữ thêm trong Cài đặt hệ thống › Cài đặt chung › Ngôn ngữ & Vùng › Ngôn
  ngữ dịch; app không tự tải. Cần công cụ Swift của Xcode để biên dịch lần đầu.
- **Google Translate**: không cần khoá, chữ gửi qua mạng. Đây là địa chỉ không chính
  thức nên Google có thể chặn khi gọi nhiều. Lúc bị chặn, app hiện câu gốc và tự
  chờ, mỗi lần lâu gấp đôi, tối đa 15 phút.
- **DeepL**: cần khoá API của DeepL.
- **Claude**: cần khoá API, tính tiền theo lượng dùng. Đổi model trong cửa sổ app
  nếu muốn nhanh hoặc rẻ hơn. Model mặc định, `claude-opus-5-6`, yêu cầu
  Anthropic lưu dữ liệu 30 ngày.

- **Model GGUF dịch tuỳ chọn**: khi chọn Hy-MT3 1.8B, nhập đường dẫn tới file
  `.gguf` trong ô “Model GGUF dịch”. Để trống thì dùng Hy-MT3 1.8B mặc định.

Khoá API lưu trong Keychain. OCR chạy trên máy. Với các dịch vụ trên mạng, chỉ
phần chữ đọc được gửi đi, không gửi hình ảnh. Bộ dịch đang chọn gặp lỗi thì app
báo lỗi, không tự chuyển sang dịch vụ khác. Nếu bộ dịch trên máy hỏng, cửa sổ app
có nút chuyển sang Google để bạn tự quyết. Đổi bộ dịch lúc đang dịch phụ đề thì câu
kế tiếp dùng ngay bộ mới.

## Nghĩa của từ

- Nghĩa do bộ dịch đang chọn trả lời, không phải từ điển, nên có thể sai. Với Hy-MT3, app
  hỏi hai lần: nghĩa trong câu, rồi nghĩa khi từ đứng riêng. Hai nghĩa khác nhau thì hiện cả hai.
- Tách từ và cách đọc là của macOS. Tiếng Nhật được ghép theo từ điển Nhật có sẵn trong app
  Từ điển, nên cần bật từ điển đó thì 借りました mới là một từ.

## Nghe giọng nói

- Lời nói được chép ngay trên máy; tiếng chỉ nằm trong bộ nhớ, không ghi ra file và
  không gửi đi đâu. Chọn model trong mục "Nghe bằng", đổi được cả khi đang nghe:
  - **Qwen3-ASR 1.7B** (mặc định, nhanh hơn): cần hai file trong thư mục `models`, tải
    từ https://huggingface.co/ggml-org/Qwen3-ASR-1.7B-GGUF (2,5 GB, giấy phép Apache
    2.0): `Qwen3-ASR-1.7B-Q8_0.gguf` và `mmproj-Qwen3-ASR-1.7B-Q8_0.gguf`.
  - **Whisper large-v3-turbo** (chậm hơn một chút): cần file `models/ggml-large-v3-turbo-q8_0.bin`
    tải từ https://huggingface.co/ggerganov/whisper.cpp (874 MB, giấy phép MIT).
  - **QUAN-Transcribe 1.0 (tiếng Việt)**: tải model Hugging Face lần đầu. Cần chấp nhận
    điều kiện Gemma tại https://huggingface.co/qnguyen3/QUAN-Transcribe-1.0 rồi cài
    package tuỳ chọn bằng `python -m pip install -r requirements-quan.txt`. Model trả
    chữ thường, không dấu câu; app cập nhật theo câu sau khi chép xong.
- Dùng chung quyền Ghi màn hình đã bật, không dùng micro. App nghe mọi tiếng của
  máy, nên hãy tắt nhạc hoặc video khác đang phát cùng lúc.
- **Video nói tiếng**: để "Tự nhận ra", hoặc chọn hẳn ngôn ngữ nếu app nhận nhầm.
- **Giọng nói: hiện**: lời gốc và bản dịch, chỉ bản dịch, hoặc chỉ lời gốc.
- Tên trong "Sửa bảng tên…" cũng giúp app nghe đúng tên riêng.
- Lần đầu cần công cụ Swift của Xcode để biên dịch phần lấy tiếng.
- Tắt chế độ này thì model nghe được đóng để trả lại bộ nhớ.
- Bấm “Xuất transcript ra file TXT…” để lưu các câu đã nghe, kèm bản dịch nếu có.
  File được lưu tại vị trí bạn chọn; transcript trong app vẫn chỉ giữ trong bộ nhớ.
- Model Zipformer Sherpa-ONNX tuỳ chọn: chọn “Model Sherpa-ONNX (Zipformer)”, giữ repo
  mặc định `Kaisye/VietNote-Zipformer-78M-Streaming`. App tự tải các file ONNX int8
  và `tokens.txt` ở lần đầu. Model card ghi giấy phép weights CC BY-NC-SA 4.0 hiện tại;
  hãy kiểm tra điều khoản trước khi dùng hoặc phân phối. Bản Windows đi kèm runtime
  Sherpa-ONNX, Hugging Face Hub và QUAN-Transcribe; không cần cài thêm requirements.
- TinyASR dạng ONNX dùng cùng runtime Sherpa-ONNX: chọn “Sherpa-ONNX (transducer offline)”
  và nhập repo có encoder, decoder, joiner ONNX cùng `tokens.txt`. Repo mặc định là
  `csukuangfj/sherpa-onnx-tiny-asr-zapformer-ja-int8`. Repo Rust
  `TelegramMessenger/TinyASR` không chạy trực tiếp bằng backend ONNX này.
  Với QUAN, lần đầu bấm “Mở trang xin quyền”, đăng nhập và chấp nhận điều kiện trên cả
  trang QUAN lẫn EmbeddingGemma, rồi dán read token vào app. Token được lưu trong
  Windows Credential Manager; app sẽ tự tải model.

## Dành cho người sửa code

- Thêm ngôn ngữ đích: thêm một dòng trong `man_dich/languages.py`.
- Thêm bộ dịch: viết một file trong `man_dich/translators` rồi khai báo trong
  `ENGINES`.
- Chấm điểm bằng video thật: xem `benchmark/README.md`.
- Chạy kiểm thử: `.venv/bin/python -m pytest`. Gọi Google thật: thêm `-m network`.
  Nghe thật bằng Qwen3-ASR và Whisper với giọng đọc của macOS: thêm `-m speech_model`.
- Sửa logo: sửa `man_dich/logo.svg` rồi chạy `.venv/bin/python launcher/make_icons.py`.
- Ra bản mới: sửa số trong `launcher/Info.plist` và lời giới thiệu trong `launcher/RELEASE.md`,
  rồi `git push origin main:dong-goi`. GitHub đóng gói và thử bản Mac lẫn bản Windows. Xong
  thì tạo thẻ `v…` ở đúng commit đó (hoặc Releases → Draft a new release), hai file cài được
  gắn vào mục Releases. Hai bản này có sẵn Python; `build_app.sh` chỉ tạo app mở từ thư mục
  mã nguồn.
- Phần riêng của Windows nằm trong `man_dich/windows` và `launcher/windows`.
- Dời thư mục hoặc chạy lại `build_app.sh` thì macOS sẽ hỏi lại quyền.
- Chưa có gói release. `build_app.sh` chỉ đóng gói macOS; Windows cần triển khai
  capture màn hình và audio loopback riêng trước khi có thể phát hành bản chạy được.
