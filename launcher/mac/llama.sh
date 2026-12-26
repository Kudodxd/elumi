#!/bin/bash
# Dựng gói llama-cpp-python cho máy Mac chip Apple, chạy model bằng card đồ hoạ (Metal):
#   launcher/mac/llama.sh thư-mục-ra
# PyPI không có bản dựng sẵn cho Mac. Cần công cụ dòng lệnh Xcode, cmake và uv.
set -euo pipefail
VERSION=0.3.38
export MACOSX_DEPLOYMENT_TARGET=14.0
# GGML_NATIVE tắt: chạy được trên mọi chip từ M1, không chỉ chip của máy dựng.
export CMAKE_ARGS="-DGGML_NATIVE=OFF -DGGML_OPENMP=OFF -DGGML_METAL=ON -DGGML_METAL_EMBED_LIBRARY=ON -DLLAMA_OPENSSL=OFF"
uv run --no-project --python 3.13 --with pip python -m pip wheel --no-deps --no-binary llama-cpp-python \
  -w "$1" "llama-cpp-python==$VERSION"
