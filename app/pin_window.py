"""可钉在屏幕上的图片小窗（贴图）。

增强版：
- 拖动移动、右下角拖拽等比缩放、滚轮缩放（缩放时显示百分比）
- Ctrl / Shift + 滚轮调不透明度
- 右键菜单：复制图片 / 另存为 / 25%·50%·100%·200% / 适应屏幕 / 不透明度 / 置顶 / 关闭
- 双击或 Esc 关闭，Ctrl+C 复制，Ctrl+S 另存为，0 回到 100%
- 鼠标进入时描一圈边 + 右下角缩放手柄，方便在花哨桌面上找到边界
"""
import time

from PySide6.QtCore import QPoint, QRectF, QSize, Qt, QTimer
from PySide6.QtGui import (
    QColor, QCursor, QGuiApplication, QImage, QPainter, QPainterPath, QPen, QPixmap,
)
from PySide6.QtWidgets import QMenu, QWidget

from .paths import default_save_dir
from .theme import ACCENT

MIN_SCALE = 0.1
MAX_SCALE = 8.0
HANDLE = 14          # 右下角缩放手柄热区边长


class PinWindow(QWidget):
    def __init__(self, image: QImage, scale: float = 1.0, at=None, cfg=None):
        super().__init__(
            None,
            Qt.WindowType.FramelessWindowHint | Qt.WindowType.Tool,
        )
        self._img = image
        self._cfg = cfg
        self._scale = max(MIN_SCALE, min(MAX_SCALE, float(scale or 1.0)))
        self._drag = None
        self._resize_from = None       # (起点, 起始宽)
        self._hover = False
        self._hud = ""                 # 缩放 / 透明度提示
        self._pm = QPixmap()

        self._hud_timer = QTimer(self)
        self._hud_timer.setSingleShot(True)
        self._hud_timer.setInterval(900)
        self._hud_timer.timeout.connect(self._clear_hud)

        self._opacity = int(self._cfg_get("pin.opacity", 100) or 100)
        self._on_top = bool(self._cfg_get("pin.on_top", True))
        self._border = bool(self._cfg_get("pin.border", True))

        self.setMouseTracking(True)
        self.setCursor(Qt.CursorShape.SizeAllCursor)
        self.setWindowTitle("SnapText 贴图")
        self._apply_flags()
        self._apply()
        self._apply_opacity()
        self.move(at or (QCursor.pos() + QPoint(12, 12)))
        self.show()
        self.raise_()

    # ------------------------------------------------------------ 配置
    def _cfg_get(self, key, dflt):
        if self._cfg is None:
            return dflt
        try:
            return self._cfg.get(key, dflt)
        except Exception:
            return dflt

    def _cfg_set(self, key, value):
        if self._cfg is None:
            return
        try:
            self._cfg.set(key, value)
            self._cfg.save()
        except Exception:
            pass

    def _apply_flags(self):
        flags = Qt.WindowType.FramelessWindowHint | Qt.WindowType.Tool
        if self._on_top:
            flags |= Qt.WindowType.WindowStaysOnTopHint
        visible = self.isVisible()
        self.setWindowFlags(flags)
        if visible:
            self.show()
            self.raise_()

    def _apply_opacity(self):
        self.setWindowOpacity(max(0.2, min(1.0, self._opacity / 100.0)))

    # ------------------------------------------------------------ 尺寸
    def _scaled_size(self) -> QSize:
        return QSize(max(16, int(round(self._img.width() * self._scale))),
                     max(16, int(round(self._img.height() * self._scale))))

    def _apply(self):
        self.setFixedSize(self._scaled_size())
        self._pm = QPixmap.fromImage(self._img).scaled(
            self.size(),
            Qt.AspectRatioMode.KeepAspectRatio,
            Qt.TransformationMode.SmoothTransformation,
        )
        self.update()

    def _set_scale(self, scale: float):
        self._scale = max(MIN_SCALE, min(MAX_SCALE, scale))
        self._apply()
        self._show_hud(f"{int(round(self._scale * 100))}%")

    def _show_hud(self, text: str):
        self._hud = text
        self._hud_timer.start()
        self.update()

    def _clear_hud(self):
        self._hud = ""
        self.update()

    # ------------------------------------------------------------ 绘制
    def paintEvent(self, _ev):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)
        p.drawPixmap(0, 0, self._pm)

        if self._border:
            pen = QPen(QColor(ACCENT) if self._hover else QColor(255, 255, 255, 46))
            pen.setWidth(1)
            p.setPen(pen)
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawRect(QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5))
            if self._hover:            # 右下角缩放手柄（三条斜线）
                r = self.rect()
                p.setPen(QPen(QColor(ACCENT), 1))
                for i in range(3):
                    off = 4 + i * 4
                    p.drawLine(r.right() - off, r.bottom() - 2,
                               r.right() - 2, r.bottom() - off)

        if self._hud:
            fm = p.fontMetrics()
            tw = fm.horizontalAdvance(self._hud) + 20
            th = fm.height() + 10
            box = QRectF((self.width() - tw) / 2, (self.height() - th) / 2, tw, th)
            path = QPainterPath()
            path.addRoundedRect(box, 6, 6)
            p.fillPath(path, QColor(16, 18, 22, 228))
            p.setPen(QColor("#FFFFFF"))
            p.drawText(box, Qt.AlignmentFlag.AlignCenter, self._hud)
        p.end()

    # ------------------------------------------------------------ 鼠标
    def _in_handle(self, pos: QPoint) -> bool:
        return (self._border and pos.x() >= self.width() - HANDLE
                and pos.y() >= self.height() - HANDLE)

    def enterEvent(self, _ev):
        self._hover = True
        self.update()

    def leaveEvent(self, _ev):
        self._hover = False
        self.update()

    def mousePressEvent(self, ev):
        if ev.button() != Qt.MouseButton.LeftButton:
            return
        pos = ev.position().toPoint()
        if self._in_handle(pos):
            self._resize_from = (ev.globalPosition().toPoint(), self.width())
            self.setCursor(Qt.CursorShape.SizeFDiagCursor)
        else:
            self._drag = ev.globalPosition().toPoint() - self.frameGeometry().topLeft()

    def mouseMoveEvent(self, ev):
        pos = ev.position().toPoint()
        if self._resize_from is not None:
            start, base_w = self._resize_from
            delta = ev.globalPosition().toPoint() - start
            w = max(16, base_w + delta.x())
            self._scale = max(MIN_SCALE, min(MAX_SCALE, w / max(1, self._img.width())))
            self._apply()
            self._show_hud(f"{int(round(self._scale * 100))}%")
            return
        if self._drag is not None and ev.buttons() & Qt.MouseButton.LeftButton:
            self.move(ev.globalPosition().toPoint() - self._drag)
            return
        self.setCursor(Qt.CursorShape.SizeFDiagCursor if self._in_handle(pos)
                       else Qt.CursorShape.SizeAllCursor)

    def mouseReleaseEvent(self, _ev):
        self._drag = None
        if self._resize_from is not None:
            self._resize_from = None
            self.setCursor(Qt.CursorShape.SizeAllCursor)

    def mouseDoubleClickEvent(self, _ev):
        self.close()

    def wheelEvent(self, ev):
        up = ev.angleDelta().y() > 0
        mods = ev.modifiers()
        if mods & (Qt.KeyboardModifier.ControlModifier | Qt.KeyboardModifier.ShiftModifier):
            self._set_opacity(self._opacity + (5 if up else -5))
            return
        step = 1 if up else -1
        self._set_scale(self._scale + step * max(0.05, self._scale * 0.1))

    # ------------------------------------------------------------ 菜单
    def contextMenuEvent(self, ev):
        m = QMenu(self)
        m.addAction("复制图片", self._copy)
        m.addAction("另存为 PNG…", self._save)
        m.addSeparator()
        for pct in (25, 50, 100, 200):
            act = m.addAction(f"缩放到 {pct}%", lambda _c=False, p=pct: self._set_scale(p / 100))
            act.setCheckable(True)
            act.setChecked(abs(self._scale * 100 - pct) < 1)
        m.addAction("适应屏幕", self._fit_screen)
        m.addAction("回到 100%", lambda: self._set_scale(1.0))
        m.addSeparator()
        sub = m.addMenu("不透明度")
        for pct in (100, 85, 70, 55, 40, 25):
            act = sub.addAction(f"{pct}%", lambda _c=False, p=pct: self._set_opacity(p))
            act.setCheckable(True)
            act.setChecked(self._opacity == pct)
        act_top = m.addAction("始终置顶")
        act_top.setCheckable(True)
        act_top.setChecked(self._on_top)
        act_top.triggered.connect(self._toggle_top)
        m.addSeparator()
        m.addAction("关闭（Esc）", self.close)
        m.exec(ev.globalPos())

    def _copy(self):
        QGuiApplication.clipboard().setImage(self._img)
        self._show_hud("已复制")

    def _save(self):
        d = default_save_dir()
        p = d / time.strftime("pin_%Y%m%d_%H%M%S.png")
        p.parent.mkdir(parents=True, exist_ok=True)
        self._img.save(str(p), "PNG")
        QGuiApplication.clipboard().setText(str(p))
        self._show_hud(f"已保存 {p.name}")

    def _fit_screen(self):
        scr = QGuiApplication.screenAt(self.frameGeometry().center())
        if scr is None:
            return
        area = scr.availableGeometry()
        s = min(area.width() / max(1, self._img.width()),
                area.height() / max(1, self._img.height()))
        self._set_scale(s)

    def _set_opacity(self, pct: int):
        self._opacity = max(20, min(100, int(pct)))
        self._apply_opacity()
        self._show_hud(f"不透明度 {self._opacity}%")
        self._cfg_set("pin.opacity", self._opacity)

    def _toggle_top(self, on: bool):
        self._on_top = bool(on)
        self._apply_flags()
        self._cfg_set("pin.on_top", self._on_top)

    # ------------------------------------------------------------ 键盘
    def keyPressEvent(self, ev):
        mod = ev.modifiers()
        if ev.key() == Qt.Key.Key_Escape:
            self.close()
        elif ev.key() == Qt.Key.Key_C and mod & Qt.KeyboardModifier.ControlModifier:
            self._copy()
        elif ev.key() == Qt.Key.Key_S and mod & Qt.KeyboardModifier.ControlModifier:
            self._save()
        elif ev.key() == Qt.Key.Key_0:
            self._set_scale(1.0)
        else:
            super().keyPressEvent(ev)
