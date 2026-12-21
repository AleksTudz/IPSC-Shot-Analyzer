"""Render assets/icon.svg into every icon file the builds need.

    python tools/make_icons.py

Writes assets/icon.png (1024), assets/icon.ico (Windows, multi-size) and assets/icon.icns (macOS).
The .icns container is written by hand - PIL cannot write one and iconutil is macOS only, but the
format is just a magic word, a length, and a run of typed PNG chunks.
"""
import os
import struct
import sys

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QBuffer, QByteArray, QRectF, Qt
from PySide6.QtGui import QGuiApplication, QImage, QPainter
from PySide6.QtSvg import QSvgRenderer

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ASSETS = os.path.join(HERE, "assets")
SVG = os.path.join(ASSETS, "icon.svg")

ICO_SIZES = [16, 24, 32, 48, 64, 128, 256]
# (OSType, pixel size) - the set macOS actually looks for
ICNS_TYPES = [(b"icp4", 16), (b"icp5", 32), (b"icp6", 64), (b"ic07", 128),
              (b"ic08", 256), (b"ic09", 512), (b"ic10", 1024)]


def render(size: int) -> QImage:
    img = QImage(size, size, QImage.Format.Format_ARGB32)
    img.fill(Qt.transparent)
    p = QPainter(img)
    p.setRenderHint(QPainter.Antialiasing)
    p.setRenderHint(QPainter.SmoothPixmapTransform)
    QSvgRenderer(SVG).render(p, QRectF(0, 0, size, size))
    p.end()
    return img


def png_bytes(img: QImage) -> bytes:
    # Keep the QByteArray in a name of its own: handed straight to QBuffer it is collected while
    # the buffer still points at it, and Qt walks off the end of freed memory.
    ba = QByteArray()
    buf = QBuffer(ba)
    buf.open(QBuffer.OpenModeFlag.WriteOnly)
    img.save(buf, "PNG")
    buf.close()
    return bytes(ba)


def write_icns(path: str):
    chunks = b""
    for ostype, size in ICNS_TYPES:
        data = png_bytes(render(size))
        chunks += ostype + struct.pack(">I", len(data) + 8) + data
    with open(path, "wb") as f:
        f.write(b"icns" + struct.pack(">I", len(chunks) + 8) + chunks)


def write_ico(path: str):
    """Multi-size .ico, PNG-compressed entries, written by hand so every size is really in there."""
    imgs = [(n, png_bytes(render(n))) for n in ICO_SIZES]
    head = struct.pack("<HHH", 0, 1, len(imgs))
    offset = 6 + 16 * len(imgs)
    entries, blobs = b"", b""
    for n, data in imgs:
        entries += struct.pack("<BBBBHHII", 0 if n >= 256 else n, 0 if n >= 256 else n,
                               0, 0, 1, 32, len(data), offset)
        blobs += data
        offset += len(data)
    with open(path, "wb") as f:
        f.write(head + entries + blobs)


def main():
    app = QGuiApplication.instance() or QGuiApplication([])
    os.makedirs(ASSETS, exist_ok=True)
    render(1024).save(os.path.join(ASSETS, "icon.png"), "PNG")
    write_ico(os.path.join(ASSETS, "icon.ico"))
    write_icns(os.path.join(ASSETS, "icon.icns"))
    for n in ("icon.png", "icon.ico", "icon.icns"):
        p = os.path.join(ASSETS, n)
        print(f"  {n:11s} {os.path.getsize(p) / 1024:7.1f} kB")
    _ = app


if __name__ == "__main__":
    main()
