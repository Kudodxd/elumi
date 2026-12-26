// Lớp mỏng quanh ONNX Runtime: mở model nhận một ảnh 1×3×cao×rộng, trả về một mảng số thực.
#pragma once
#include <stdint.h>

typedef struct Net Net;

typedef struct {
    const float *_Nullable data;  // của net, dùng được tới lần chạy sau; NULL là lỗi, xem net_error()
    int64_t shape[4];
    int rank;
} NetOutput;

Net *_Nullable net_open(const char *_Nonnull path, int threads);
NetOutput net_run(Net *_Nonnull net, const float *_Nonnull image, int64_t height, int64_t width);
// Một mục trong phần thông tin kèm model; NULL nếu không có. Người gọi phải free().
char *_Nullable net_metadata(Net *_Nonnull net, const char *_Nonnull key);
const char *_Nonnull net_error(void);
void net_close(Net *_Nonnull net);
