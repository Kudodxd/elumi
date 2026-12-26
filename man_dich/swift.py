"""Biên dịch các chương trình Swift nhỏ trong helpers/, một lần rồi dùng lại."""
import shutil
import subprocess
from pathlib import Path


class BuildError(Exception):
    pass


def built(source: Path) -> Path:
    """Đường dẫn chương trình đã biên dịch; biên dịch lại khi mã nguồn mới hơn."""
    binary = source.parent / "build" / source.stem
    if binary.exists() and binary.stat().st_mtime >= source.stat().st_mtime:
        return binary
    if not shutil.which("swiftc"):
        raise BuildError("thiếu công cụ Swift của Xcode")
    binary.parent.mkdir(exist_ok=True)
    done = subprocess.run(["swiftc", "-O", "-parse-as-library", str(source), "-o", str(binary)],
                          capture_output=True, text=True)
    if done.returncode:
        raise BuildError(done.stderr.strip()[-500:] or "swiftc báo lỗi")
    return binary
