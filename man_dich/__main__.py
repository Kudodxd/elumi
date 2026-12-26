import argparse
import os
import signal
import sys
from pathlib import Path


def main() -> int:
    parser = argparse.ArgumentParser(prog="man_dich", description="Dịch phụ đề và chữ trên màn hình")
    parser.add_argument("--check", action="store_true", help="in trạng thái quyền và thư viện rồi thoát")
    parser.add_argument("--no-prompt", action="store_true", help="không xin quyền Ghi màn hình khi mở")
    args = parser.parse_args()

    if sys.platform == "win32":
        from .windows import start

        start.prepare()
    elif sys.platform != "darwin":
        print("Màn Dịch chỉ chạy trên macOS và Windows.", file=sys.stderr)
        return 1

    from . import capture, config

    if args.check:
        from .ocr import OcrEngine

        OcrEngine().load()
        print(f"Python: {sys.version.split()[0]}")
        print("OCR: sẵn sàng")
        print(f"Quyền Ghi màn hình: {'đã cấp' if capture.has_permission() else 'chưa cấp'}")
        print(f"App cần bật quyền: {capture.host_app_name()}")
        return 0

    from PySide6.QtCore import QLockFile, QTimer

    from .app import Controller, create_app

    app = create_app(sys.argv[:1])
    home = Path(os.environ.get("MANDICH_HOME", config.PROJECT_DIR))
    lock = QLockFile(str(home / ".man-dich.lock"))
    if not lock.tryLock(3000):  # chờ bản cũ thoát hẳn khi vừa bấm “Thoát và mở lại”
        if sys.platform == "win32":
            start.tell("Màn Dịch đang chạy rồi. Tìm biểu tượng màn hình đội dấu mũ ở góc phải thanh tác vụ.")
        else:
            print("Màn Dịch đang chạy rồi. Tìm biểu tượng màn hình đội dấu mũ trên thanh menu.", file=sys.stderr)
        return 1

    controller = Controller()
    app.aboutToQuit.connect(controller.shutdown)
    signal.signal(signal.SIGINT, lambda *_: app.quit())
    signal.signal(signal.SIGTERM, lambda *_: app.quit())
    launcher = os.getppid() if os.environ.get("MANDICH_HOST_APP") else None

    def tick():  # cũng cho Python có dịp xử lý tín hiệu
        if launcher and os.getppid() != launcher:
            app.quit()  # vỏ Màn Dịch.app đã bị đóng thì không chạy sót lại

    ticker = QTimer()
    ticker.timeout.connect(tick)
    ticker.start(300)
    controller.run(ask_permission=not args.no_prompt)
    if os.environ.get("MANDICH_BENCH"):  # chỉ dùng khi chấm điểm, xem benchmark/README.md
        from benchmark.live import install

        install(controller)
    else:
        controller.enable_hotkeys()
    print(f"Màn Dịch đã mở (pid {os.getpid()}). Quyền Ghi màn hình: "
          f"{'đã cấp' if controller.has_permission() else 'chưa cấp'}.", flush=True)
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())
