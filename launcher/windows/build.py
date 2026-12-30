"""Xếp thư mục Elumi cho Windows: Python riêng, thư viện, mã nguồn và file mở app. Chạy trên Windows:

  python launcher/windows/build.py thư-mục-của-llama.sh thư-mục-ra
"""
import io
import shutil
import subprocess
import sys
import urllib.request
import zipfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
PROJECT = HERE.parent.parent
PYTHON = "3.13.17"
PYTHON_URL = f"https://api.nuget.org/v3-flatcontainer/python/{PYTHON}/python.{PYTHON}.nupkg"
# Có trong requirements.txt nhưng không cài từ PyPI (llama.sh đã dựng) hoặc chỉ dùng khi sửa code
SKIP = ("llama-cpp-python", "pytest", "pillow")
LLAMA_NEEDS = ("jinja2", "diskcache", "typing-extensions")
# Phần không dùng tới của các thư viện, tính từ site-packages
UNUSED = ("bin", "cv2/opencv_videoio_ffmpeg*.dll", "jieba/lac_small", "**/__pycache__",
          "PySide6/*.exe", "PySide6/qml", "PySide6/translations", "PySide6/metatypes", "PySide6/typesystems",
          "PySide6/include", "PySide6/glue", "PySide6/doc", "PySide6/scripts", "PySide6/support", "PySide6/*.pyi",
          "PySide6/*.lib", "PySide6/opengl32sw.dll")
QT = {"Core", "Gui", "Widgets", "Svg", "Test"}  # Test để chạy được bộ thử ngay trên thư mục này
QT_PLUGINS = {"platforms", "styles", "imageformats", "iconengines"}


def fetch_zip(url: str) -> zipfile.ZipFile:
    with urllib.request.urlopen(url) as reply:
        return zipfile.ZipFile(io.BytesIO(reply.read()))


def add_python(out: Path):
    """Python chính thức, bản NuGet: chỉ cần giải nén, không động tới Windows."""
    unused = ("include/", "libs/", "Lib/test/", "Lib/idlelib/", "Lib/tkinter/", "Lib/ensurepip/", "Lib/turtledemo/",
              "Lib/site-packages/")
    with fetch_zip(PYTHON_URL) as package:
        for name in package.namelist():
            path = name.removeprefix("tools/")
            if path != name and not name.endswith("/") and not path.startswith(unused):
                target = out / path
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_bytes(package.read(name))


def add_runtime(out: Path):
    """Thư viện C++ mới của Microsoft, đặt cạnh python.exe: máy chưa cài Visual C++ vẫn chạy được."""
    system = Path(r"C:\Windows\System32")
    for name in ("msvcp140.dll", "msvcp140_1.dll", "vcruntime140.dll", "vcruntime140_1.dll"):
        shutil.copy2(system / name, out / name)


def add_libraries(site: Path, llama: Path):
    wanted = [line for line in (PROJECT / "requirements.txt").read_text("utf-8").splitlines()
              if line.strip() and not line.startswith(SKIP)]
    # Sherpa's Python runtime is used by both the Zipformer backend and TinyASR ONNX.
    # Users should only have to download model files when selecting either backend.
    wanted.extend(line for line in (PROJECT / "requirements-sherpa-asr.txt").read_text("utf-8").splitlines()
                  if line.strip() and not line.startswith("#"))
    wanted.extend(line for line in (PROJECT / "requirements-quan.txt").read_text("utf-8").splitlines()
                  if line.strip() and not line.startswith("#"))
    subprocess.run([sys.executable, "-m", "pip", "install", "--disable-pip-version-check", "--no-warn-script-location",
                    "--no-compile", "--target", str(site), *wanted, *LLAMA_NEEDS], check=True)
    shutil.copytree(llama / "llama_cpp", site / "llama_cpp")
    for pattern in UNUSED:
        for path in list(site.glob(pattern)):
            shutil.rmtree(path) if path.is_dir() else path.unlink()
    qt = site / "PySide6"
    for path in list(qt.glob("Qt*")):
        name = path.stem.removeprefix("Qt6").removeprefix("Qt")
        if path.is_file() and path.suffix in (".dll", ".pyd") and name not in QT:
            path.unlink()
    for path in list((qt / "plugins").iterdir()):
        if path.name not in QT_PLUGINS:
            shutil.rmtree(path)


def add_app(out: Path, llama: Path):
    ignore = shutil.ignore_patterns("__pycache__")
    shutil.copytree(PROJECT / "man_dich", out / "man_dich", ignore=ignore)
    shutil.copytree(llama / "vulkan", out / "vulkan")
    (out / "launcher").mkdir()
    shutil.copy2(PROJECT / "launcher" / "AppIcon.ico", out / "launcher")
    (out / "models").mkdir()
    for path in (HERE / "files").iterdir():
        shutil.copy2(path, out)
    subprocess.run(["windres", "launcher.rc", "-O", "coff", "-o", str(out / "launcher.res")], cwd=HERE, check=True)
    subprocess.run(["gcc", "-O2", "-municode", "-mwindows", "launcher.c", str(out / "launcher.res"),
                    "-o", str(out / "Elumi.exe")], cwd=HERE, check=True)
    (out / "launcher.res").unlink()


def main(llama: Path, out: Path):
    if sys.platform != "win32" or sys.version_info[:2] != tuple(map(int, PYTHON.split(".")[:2])):
        sys.exit(f"Cần chạy trên Windows bằng Python {PYTHON.rpartition('.')[0]}.")
    out.mkdir(parents=True)
    add_python(out / "python")
    add_runtime(out / "python")
    add_libraries(out / "python" / "Lib" / "site-packages", llama)
    add_app(out, llama)


if __name__ == "__main__":
    main(Path(sys.argv[1]).resolve(), Path(sys.argv[2]).resolve())
