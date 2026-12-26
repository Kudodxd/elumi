# Chấm điểm Màn Dịch

Phát các đoạn video có phụ đề tiếng nước ngoài, cho Màn Dịch dịch trực tiếp như khi dùng thật, rồi đếm kết quả.

## Mức đạt (ghi trước khi chạy lần đầu)

| Phép đo | Mức đạt |
|---|---|
| Câu bắt được | ít nhất 95% |
| Tỉ lệ ký tự đọc sai (CER) | nhiều nhất 3% |
| Độ trễ tới lúc hiện bản dịch, trung vị | nhiều nhất 2 giây |
| Câu dịch sai nghĩa | nhiều nhất 10% |

Đây là mức tự đặt cho dự án này, không phải chuẩn đã công bố.

## Cách tính (ghi trước khi chạy lần đầu)

- **Câu gốc:** mỗi lần phụ đề đổi là một câu. Hai câu liền nhau giống hệt nhau được tính là một.
- **Bắt được:** trong lúc câu đang hiện, hoặc tối đa 1,5 giây sau khi nó tắt, app nhận một câu giống ít nhất 60%.
- **Trùng:** app nhận cùng một câu thêm lần nữa, khiến nó bị dịch lại.
- **Thừa:** app nhận một câu không khớp câu gốc nào.
- **CER:** số ký tự phải sửa chia cho số ký tự của câu gốc, tính trên lần đọc cuối của mỗi câu bắt được. Có tính dấu câu, chữ hoa và dấu cách giữa các từ Latin; không tính khác biệt về độ rộng ký tự, kiểu dấu nháy và dấu cách cạnh chữ Hán, kana.
- **Đúng hoàn toàn:** câu có CER bằng 0.
- **Độ trễ:** từ lúc phụ đề được vẽ lên màn hình tới lúc app nhận câu, và tới lúc bản dịch đầu tiên của câu đó hiện ra. Báo trung vị và mốc 95%.
- **Nửa câu** (thêm ngày 26/12/2026, sau khi gặp lỗi này): lúc một câu đang hiện, app nhận một câu chỉ gồm nhiều nhất 80% số ký tự của nó. Đếm bằng máy rồi xem lại từng trường hợp, vì câu kế tiếp hay chữ trong cảnh cũng có thể trùng một phần.
- **chrF:** chrF2 theo ký tự, chỉ tính ở đoạn có phụ đề tiếng Việt trông như do người dịch (`reference` trong `clips.json`).
- **Chấm dịch:** mẫu ngẫu nhiên ít nhất 60 câu gốc, giấu tên bộ dịch và xáo thứ tự, xếp vào đúng / lỗi nhỏ / sai nghĩa. Người chấm là một model AI, không phải người. Mẫu được lưu để người đọc kiểm lại.

## Video

- **Bộ A, đáp án chính xác:** video giấy phép mở trên Wikimedia Commons, phát thẳng từ Commons với phụ đề do trang phát vẽ lên hình. Nguồn và giấy phép nằm trong `clips.json`; trang của từng video là `https://commons.wikimedia.org/wiki/File:<file>`.
- **Bộ B, điều kiện thật:** video YouTube công khai có phụ đề in sẵn trong hình, chỉ phát trong trình duyệt. Đáp án do AI đọc từ ảnh dải phụ đề chụp đều đặn, trước khi xem kết quả của app.
- Đoạn `tuning` chỉ để chỉnh app, không tính điểm.
- Phụ đề ở vài phim cũ giống dịch máy. Các đoạn đó chỉ dùng để chấm phần bắt và đọc chữ (`translate: false`), hoặc không dùng bản tiếng Việt làm đáp án (`reference: false`).

## Chạy

Đừng để cửa sổ khác đè lên cửa sổ video trong lúc chạy: đoạn bị che sẽ bị bỏ và chạy lại. Màn Dịch đang mở để dùng thì cứ để đó.

```bash
.venv/bin/python benchmark/fetch.py
.venv/bin/python benchmark/run.py TEN_LUOT
.venv/bin/python benchmark/score.py TEN_LUOT
```

Muốn so với bản cũ, thêm `--code COMMIT`: app chạy theo mã của commit đó mà không đổi thư mục `man_dich`.

Đo phần nghe giọng nói bằng video có phụ đề cùng ngôn ngữ với lời nói. Tiếng không ghi ra file; loa tắt trong lúc đo rồi trả lại:

```bash
.venv/bin/python benchmark/speech.py TEN_LUOT --again
.venv/bin/python benchmark/speech.py TEN_LUOT --model whisper
```

Phụ đề, ảnh chụp và kết quả thô nằm trong `benchmark/data`, không đưa vào Git. App chỉ chụp dải phụ đề trong cửa sổ video; có cửa sổ khác che thì bỏ khung hình đó.
