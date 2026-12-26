#!/bin/bash
# Dựng gói llama_cpp cho Windows, chạy được trên card NVIDIA, AMD, Intel qua Vulkan. Chạy trên Ubuntu 24.04:
#   launcher/windows/llama.sh thư-mục-ra
# PyPI không có bản dựng sẵn cho Windows, nên dịch chéo bằng mingw-w64 từ đúng mã nguồn của gói đó.
set -euo pipefail
VERSION=0.3.38
CONDA=https://conda.anaconda.org/conda-forge
VULKAN=1.4.370.0-h18f690b_0
SPIRV_HEADERS=1.4.350.1-h49e36cd_0
GLSLC=(shaderc-2026.5-h4e7696a_0 glslang-16.7.0-h980caa0_1 spirv-tools-2026.5-h7148c6a_0
       libstdcxx-16.2.0-h934c35e_10 libgcc-16.2.0-ha9f2e26_10)  # bản của Ubuntu cũ, thiếu lệnh cho card mới

OUT="$(mkdir -p "$1" && cd "$1" && pwd)"
WORK="$(mktemp -d)"
trap 'rm -rf "$WORK"' EXIT
cd "$WORK"

unpack() {  # địa chỉ tới thư mục của conda-forge, thư mục đích, các gói
  local from="$1" to="$2" name; shift 2
  mkdir -p "$to"
  for name in "$@"; do
    curl -fsSL --retry 3 -o p.zip "$CONDA/$from/$name.conda"
    rm -rf p && unzip -q p.zip -d p
    tar --zstd -xf p/pkg-*.tar.zst -C "$to"
  done
}
unpack win-64 sdk "libvulkan-headers-$VULKAN" "libvulkan-loader-$VULKAN" "spirv-headers-$SPIRV_HEADERS"
unpack linux-64 host "${GLSLC[@]}"
printf '#!/bin/sh\nLD_LIBRARY_PATH="%s/host/lib" exec "%s/host/bin/glslc" "$@"\n' "$WORK" "$WORK" > glslc
chmod +x glslc

curl -fsSLO --retry 3 "https://files.pythonhosted.org/packages/source/l/llama-cpp-python/llama_cpp_python-$VERSION.tar.gz"
mkdir src && tar xzf llama_cpp_python-*.tar.gz -C src --strip-components=1

cat > compat.h <<'H'
/* Khai báo có trong Windows SDK mà mingw-w64 11 chưa có. */
#pragma once
#ifndef THREAD_POWER_THROTTLING_CURRENT_VERSION
#define THREAD_POWER_THROTTLING_CURRENT_VERSION 1
#define THREAD_POWER_THROTTLING_EXECUTION_SPEED 0x1
typedef struct { unsigned long Version, ControlMask, StateMask; } THREAD_POWER_THROTTLING_STATE;
#endif
H
cat > windows.cmake <<C
set(CMAKE_SYSTEM_NAME Windows)
set(CMAKE_SYSTEM_PROCESSOR AMD64)
set(CMAKE_C_COMPILER x86_64-w64-mingw32-gcc-posix)
set(CMAKE_CXX_COMPILER x86_64-w64-mingw32-g++-posix)
set(CMAKE_RC_COMPILER x86_64-w64-mingw32-windres)
set(CMAKE_FIND_ROOT_PATH /usr/x86_64-w64-mingw32 $WORK/sdk)
set(CMAKE_FIND_ROOT_PATH_MODE_PROGRAM NEVER)
set(CMAKE_FIND_ROOT_PATH_MODE_LIBRARY ONLY)
set(CMAKE_FIND_ROOT_PATH_MODE_INCLUDE ONLY)
C
printf 'set(CMAKE_C_COMPILER gcc)\nset(CMAKE_CXX_COMPILER g++)\nset(CMAKE_BUILD_TYPE Release)\n' > host.cmake

# Windows chỉ giữ ngăn xếp thẳng hàng 16 byte, nên không cho gcc dùng lệnh AVX đòi 32 byte (gcc bug 54412).
FLAGS="-D_WIN32_WINNT=0x0A00 -include $WORK/compat.h -Wa,-muse-unaligned-vector-move"
# GGML_NATIVE tắt: không dựa vào CPU của máy dựng. Dịch chéo thì ggml tắt luôn cả AVX2, nên phải tự bật lại;
# start.py báo cho người dùng khi CPU không có AVX2.
cmake -S src -B build -G Ninja -Wno-dev -DCMAKE_BUILD_TYPE=Release -DCMAKE_TOOLCHAIN_FILE="$WORK/windows.cmake" \
  -DCMAKE_C_FLAGS="$FLAGS" -DCMAKE_CXX_FLAGS="$FLAGS" -DSKBUILD_PLATLIB_DIR="$WORK/unused" \
  -DGGML_NATIVE=OFF -DGGML_SSE42=ON -DGGML_AVX=ON -DGGML_AVX2=ON -DGGML_FMA=ON -DGGML_F16C=ON -DGGML_BMI2=ON \
  -DGGML_OPENMP=OFF -DGGML_VULKAN=ON -DGGML_VULKAN_SHADERS_GEN_TOOLCHAIN="$WORK/host.cmake" \
  -DVulkan_INCLUDE_DIR="$WORK/sdk/Library/include" -DVulkan_LIBRARY="$WORK/sdk/Library/lib/vulkan-1.lib" \
  -DVulkan_GLSLC_EXECUTABLE="$WORK/glslc" -DSPIRV-Headers_DIR="$WORK/sdk/Library/share/cmake/SPIRV-Headers" \
  -DLLAMA_BUILD_TESTS=OFF -DLLAMA_BUILD_EXAMPLES=OFF -DLLAMA_BUILD_TOOLS=OFF -DLLAMA_BUILD_SERVER=OFF -DLLAMA_OPENSSL=OFF
ninja -C build

rm -rf "$OUT/llama_cpp" "$OUT/vulkan"
mkdir -p "$OUT/llama_cpp" "$OUT/vulkan"
cp -r src/llama_cpp/*.py "$OUT/llama_cpp/"
mkdir "$OUT/llama_cpp/lib"
cp build/bin/{ggml-base,ggml-cpu,ggml-vulkan,ggml,libllama}.dll build/vendor/llama.cpp/tools/mtmd/libmtmd.dll "$OUT/llama_cpp/lib/"
x86_64-w64-mingw32-strip --strip-unneeded "$OUT"/llama_cpp/lib/*.dll
cp "$(x86_64-w64-mingw32-g++-posix -print-file-name=libstdc++-6.dll)" \
   "$(x86_64-w64-mingw32-g++-posix -print-file-name=libgcc_s_seh-1.dll)" \
   /usr/x86_64-w64-mingw32/lib/libwinpthread-1.dll "$OUT/llama_cpp/lib/"
cp src/LICENSE.md "$OUT/llama_cpp/LICENSE.md"
cp src/vendor/llama.cpp/LICENSE "$OUT/llama_cpp/lib/LICENSE-llama.cpp.txt"
cp sdk/Library/bin/vulkan-1.dll "$OUT/vulkan/"
