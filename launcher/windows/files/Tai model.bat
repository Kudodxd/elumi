@echo off
chcp 65001 >nul
cd /d "%~dp0"
if not exist models mkdir models
set BAD=0
call :get "Hy-MT3-1.8B-Q4_K_M.gguf" "tencent/Hy-MT3-1.8B-GGUF" bae6e591103654ff43ef0de7d1492f6e6df1f955505f6bb2cc52e86fc399a942 "model dịch, 1,35 GB"
call :get "mmproj-Qwen3-ASR-1.7B-Q8_0.gguf" "ggml-org/Qwen3-ASR-1.7B-GGUF" 24eaf9a96fa94fe36ed0c1de68d44cccdb3f2229ee614e5b1b5bab951bc37883 "model nghe, phần 1, 0,36 GB"
call :get "Qwen3-ASR-1.7B-Q8_0.gguf" "ggml-org/Qwen3-ASR-1.7B-GGUF" cd5f5ce9d7c9c03ff47d54d7f2726e63a39e61e3001640c5d08b6e4d3aed1e6d "model nghe, phần 2, 2,2 GB"
echo.
if %BAD%==0 (echo Đã đủ model. Đóng cửa sổ này rồi mở "Man Dich.exe".) else (echo Còn thiếu model. Mở lại file này để tải tiếp phần dở.)
if "%~1"=="" pause
exit /b %BAD%

:get
if exist "models\%~1" (
  echo Đã có %~1
  exit /b 0
)
echo.
echo Đang tải %~4: %~1
curl.exe -L --fail --retry 5 -C - -o "models\%~1.part" "https://huggingface.co/%~2/resolve/main/%~1"
if errorlevel 1 (
  echo Chưa tải xong %~1. Kiểm tra mạng rồi thử lại.
  set BAD=1
  exit /b 1
)
echo Đang kiểm tra file…
certutil -hashfile "models\%~1.part" SHA256 | findstr /i "%~3" >nul
if errorlevel 1 (
  echo File %~1 tải về bị sai nên đã xoá.
  del "models\%~1.part"
  set BAD=1
  exit /b 1
)
ren "models\%~1.part" "%~1"
exit /b 0
