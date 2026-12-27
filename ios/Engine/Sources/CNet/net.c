#include "net.h"

#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#if __has_include(<onnxruntime/onnxruntime_c_api.h>)
#include <onnxruntime/onnxruntime_c_api.h>
#else
#include <onnxruntime_c_api.h>
#endif

struct Net {
    OrtSession *session;
    OrtMemoryInfo *memory;
    OrtValue *output;
    char *input_name, *output_name;
};

static const OrtApi *api;
static OrtEnv *env;
static char message[512];

// Trả về 1 nếu có lỗi, và chép lời báo lỗi ra message.
static int failed(OrtStatus *status) {
    if (!status) return 0;
    snprintf(message, sizeof message, "%s", api->GetErrorMessage(status));
    api->ReleaseStatus(status);
    return 1;
}

const char *net_error(void) { return message; }

Net *net_open(const char *path, int threads) {
    if (!env) {
        api = OrtGetApiBase()->GetApi(ORT_API_VERSION);
        if (failed(api->CreateEnv(ORT_LOGGING_LEVEL_ERROR, "elumi", &env))) return NULL;
    }
    OrtSessionOptions *options = NULL;
    OrtAllocator *allocator = NULL;
    Net *net = calloc(1, sizeof *net);
    int bad = failed(api->CreateSessionOptions(&options))
        || failed(api->SetIntraOpNumThreads(options, threads))
        // Luồng rảnh thì ngủ: ở nền app chỉ có khoảng hai nhân, quay vòng chờ là giành chỗ của model dịch.
        || failed(api->AddSessionConfigEntry(options, "session.intra_op.allow_spinning", "0"))
        // Đọc xong trả RAM lại ngay (đo trên Linux: bớt 180 MB, chậm thêm 15 ms; chưa đo trên iPad): iPad 4 GB còn phải chứa model dịch và trình duyệt.
        || failed(api->DisableCpuMemArena(options))
        || failed(api->DisableMemPattern(options))
        || failed(api->CreateSession(env, path, options, &net->session))
        || failed(api->CreateCpuMemoryInfo(OrtArenaAllocator, OrtMemTypeDefault, &net->memory))
        || failed(api->GetAllocatorWithDefaultOptions(&allocator))
        || failed(api->SessionGetInputName(net->session, 0, allocator, &net->input_name))
        || failed(api->SessionGetOutputName(net->session, 0, allocator, &net->output_name));
    if (options) api->ReleaseSessionOptions(options);
    if (bad) {
        net_close(net);
        return NULL;
    }
    return net;
}

NetOutput net_run(Net *net, const float *image, int64_t height, int64_t width) {
    NetOutput out = {0};
    int64_t shape[4] = {1, 3, height, width};
    OrtValue *input = NULL;
    OrtTensorTypeAndShapeInfo *info = NULL;
    size_t rank = 0;
    float *data = NULL;
    if (net->output) api->ReleaseValue(net->output);
    net->output = NULL;
    int bad = failed(api->CreateTensorWithDataAsOrtValue(net->memory, (void *)image,
                         (size_t)(3 * height * width) * sizeof(float), shape, 4,
                         ONNX_TENSOR_ELEMENT_DATA_TYPE_FLOAT, &input))
        || failed(api->Run(net->session, NULL, (const char *const *)&net->input_name, (const OrtValue *const *)&input, 1,
                           (const char *const *)&net->output_name, 1, &net->output))
        || failed(api->GetTensorTypeAndShape(net->output, &info))
        || failed(api->GetDimensionsCount(info, &rank))
        || failed(api->GetDimensions(info, out.shape, rank < 4 ? rank : 4))
        || failed(api->GetTensorMutableData(net->output, (void **)&data));
    if (info) api->ReleaseTensorTypeAndShapeInfo(info);
    if (input) api->ReleaseValue(input);
    out.rank = (int)rank;
    out.data = bad ? NULL : data;
    return out;
}

char *net_metadata(Net *net, const char *key) {
    OrtModelMetadata *metadata = NULL;
    OrtAllocator *allocator = NULL;
    char *value = NULL, *copy = NULL;
    if (failed(api->GetAllocatorWithDefaultOptions(&allocator)) || failed(api->SessionGetModelMetadata(net->session, &metadata)))
        return NULL;
    if (!failed(api->ModelMetadataLookupCustomMetadataMap(metadata, allocator, key, &value)) && value) {
        copy = strdup(value);
        allocator->Free(allocator, value);
    }
    api->ReleaseModelMetadata(metadata);
    return copy;
}

void net_close(Net *net) {
    if (net->output) api->ReleaseValue(net->output);
    if (net->memory) api->ReleaseMemoryInfo(net->memory);
    if (net->session) api->ReleaseSession(net->session);
    free(net);  // hai cái tên ngắn do ONNX Runtime cấp; model chỉ mở một lần nên không trả lại
}
