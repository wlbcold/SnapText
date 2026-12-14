"""可钉在屏幕上的图片小窗（贴图）。"""
import time
from pathlib import Path

from PySide6.QtCore import QPoint, Qt
from PySide6.QtGui import QCursor, QGuiApplication, QPixmap
from PySide6.QtWidgets import QLabel

from .paths import default_save_dir


class PinWindow(QLabel):
    def __init__(self, image, scale=1.0, at=None):
        super().__init__(
            None,
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.Tool,
        )
        self._img = image
        self._scale = scale
        self._drag = None
        self.setStyleSheet("QLabel { background: #000000; }")
        self.setCursor(Qt.CursorShape.SizeAllCursor)
        self.setToolTip("拖动移动 · 滚轮缩放 · 双击关闭 · Ctrl+S 另存")
        self._apply()
        self.move(at or (QCursor.pos() + QPoint(12, 12)))
        self.show()

    def _apply(self):
        w = max(24, int(self._img.width() * self._scale))
        h = max(24, int(self._img.height() * self._scale))
        self.setPixmap(
            QPixmap.fromImage(self._img).scaled(
                w, h,
                Qt.AspectRatioMode.KeepAspectRatio,
                Qt.TransformationMode.SmoothTransformation,
            )
        )
        self.resize(w, h)

    def mousePressEvent(self, ev):
        if ev.button() == Qt.MouseButton.LeftButton:
            self._drag = ev.globalPosition().toPoint() - self.frameGeometry().topLeft()

    def mouseMoveEvent(self, ev):
        if self._drag is not None and ev.buttons() & Qt.MouseButton.LeftButton:
            self.move(ev.globalPosition().toPoint() - self._drag)

    def mouseReleaseEvent(self, _ev):
        self._drag = None

    def mouseDoubleClickEvent(self, _ev):
        self.close()

    def wheelEvent(self, ev):
        step = 0.1 if ev.angleDelta().y() > 0 else -0.1
        self._scale = max(0.2, min(4.0, self._scale + step))
        self._apply()

    def keyPressEvent(self, ev):
        if ev.key() == Qt.Key.Key_Escape:
            self.close()
        elif ev.key() == Qt.Key.Key_S and ev.modifiers() & Qt.KeyboardModifier.ControlModifier:
            d = default_save_dir()
            p = d / time.strftime("pin_%Y%m%d_%H%M%S.png")
            self._img.save(str(p), "PNG")
            QGuiApplication.clipboard().setText(str(p))
        else:
            super().keyPressEvent(ev)
