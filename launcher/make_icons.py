"""Vẽ các biểu tượng có nền xanh từ man_dich/logo.svg. Chạy lại khi sửa logo.

  .venv/bin/python launcher/make_icons.py                  launcher/AppIcon.icns
  .venv/bin/python launcher/make_icons.py --plugin plugin  plugin/icons/*.png
"""
import argparse
import subprocess
import tempfile
from pathlib import Path

from PySide6.QtCore import QRectF, Qt
from PySide6.QtGui import QColor, QImage, QPainter
from PySide6.QtSvg import QSvgRenderer

HERE = Path(__file__).resolve().parent
LOGO = HERE.parent / "man_dich" / "logo.svg"
GREEN = "#0F4A3A"


def draw(size: int, tile: float, radius: float, logo: float) -> QImage:
    """Nền và bán kính góc tính theo cạnh ảnh, logo tính theo cạnh nền. Ảnh nhỏ thì logo to hơn cho dễ nhìn."""
    logo = {16: 0.82, 32: 0.75}.get(size, logo)
    image = QImage(size, size, QImage.Format.Format_ARGB32_Premultiplied)
    image.fill(Qt.GlobalColor.transparent)
    p = QPainter(image)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(QColor(GREEN))
    margin = size * (1 - tile) / 2
    p.drawRoundedRect(QRectF(margin, margin, size * tile, size * tile), size * radius, size * radius)
    side = size * tile * logo
    QSvgRenderer(str(LOGO)).render(p, QRectF((size - side) / 2, (size - side) / 2, side, side))
    p.end()
    return image


def make_app_icon(out: Path):
    # Không có ảnh 16 và 32 px: có thì macOS 27 đặt chúng lên một tấm nền xám, không có thì nó tự thu nhỏ ảnh lớn.
    names = {"32x32@2x": 64, "128x128": 128, "128x128@2x": 256, "256x256": 256, "256x256@2x": 512,
             "512x512": 512, "512x512@2x": 1024}
    with tempfile.TemporaryDirectory(suffix=".iconset") as folder:
        for name, size in names.items():
            draw(size, 824 / 1024, 185.4 / 1024, 0.648).save(f"{folder}/icon_{name}.png")
        subprocess.run(["iconutil", "-c", "icns", folder, "-o", str(out)], check=True)


def make_plugin_icons(folder: Path):
    folder.mkdir(exist_ok=True)
    for size in (16, 32, 48, 128):
        draw(size, 1, 28 / 128, 0.72).save(str(folder / f"{size}.png"))


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--plugin", type=Path, help="thư mục plugin cần ghi biểu tượng")
    args = parser.parse_args()
    if args.plugin:
        make_plugin_icons(args.plugin / "icons")
    else:
        make_app_icon(HERE / "AppIcon.icns")
