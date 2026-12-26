#!/bin/bash
# Lấy những thứ app cần mà không để trong Git: hai thư viện chính thức (khoảng 240 MB) vào Engine/Frameworks,
# hai model đọc chữ (31 MB) vào Elumi/Models. Mọi thứ đều được kiểm tra mã SHA-256. Có rồi thì không tải lại.
set -euo pipefail
cd "$(dirname "$0")"
mkdir -p Engine/Frameworks Elumi/Models
tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT

lay() {  # địa chỉ, mã SHA-256, tên file
    curl -fsSL --retry 3 -o "$tmp/$3" "$1"
    echo "$2  $tmp/$3" | shasum -a 256 -c - >/dev/null
}

if [ ! -d Engine/Frameworks/onnxruntime.xcframework ]; then
    lay https://api.nuget.org/v3-flatcontainer/microsoft.ml.onnxruntime/1.30.0/microsoft.ml.onnxruntime.1.30.0.nupkg \
        30df119bd9164eaa187666d93147448fdd4a9a1a3caf83f1505daf7af2d1c5d2 ort.zip
    unzip -q "$tmp/ort.zip" runtimes/ios/native/onnxruntime.xcframework.zip -d "$tmp"
    unzip -q "$tmp/runtimes/ios/native/onnxruntime.xcframework.zip" -d Engine/Frameworks
fi
if [ ! -d Engine/Frameworks/llama.xcframework ]; then
    lay https://github.com/ggml-org/llama.cpp/releases/download/b13721/llama-b13721-xcframework.zip \
        3028175c92adbabddf5838077d7ae15b2b970dbab0a6e6fc2aead3c74c92a4cf llama.zip
    unzip -q "$tmp/llama.zip" -d "$tmp"
    mv "$(find "$tmp" -name llama.xcframework -maxdepth 3 | head -1)" Engine/Frameworks/
fi
cd Elumi/Models
kiem() {
    shasum -a 256 -c - <<< "090f04abcd9d9a7498bc4ebf677e4cb9bdce1fe4197ddb7e529f1ef44e1ff94f  PP-OCRv6_det_small.onnx
6f327246b50388f3c176ae304bd95767ea6dc0c9ae92153ef8cbe210b3c14884  PP-OCRv6_rec_small.onnx"
}
if ! kiem >/dev/null 2>&1; then
    lay https://files.pythonhosted.org/packages/95/6b/9867b4316ef83931a631470c9a79145a4f1206866085363b012b7bf58c75/rapidocr-3.10.1-py3-none-any.whl \
        2ee479ab844a802aaffb22b8dd3ae05b5a5f73094578cfdd533c16bf8431a31d rapidocr.zip
    unzip -qoj "$tmp/rapidocr.zip" 'rapidocr/models/PP-OCRv6_*_small.onnx' -d .
    kiem
fi
