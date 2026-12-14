"""图像转换工具。"""
from PIL import Image
from PySide6.QtGui import QImage


def qimage_to_pil(qimg: QImage) -> Image.Image:
    img = qimg.convertToFormat(QImage.Format.Format_RGBA8888)
    w, h, bpl = img.width(), img.height(), img.bytesPerLine()
    raw = bytes(img.constBits())
    if bpl != w * 4:
        raw = b"".join(raw[y * bpl: y * bpl + w * 4] for y in range(h))
    return Image.frombytes("RGBA", (w, h), raw).convert("RGB")
