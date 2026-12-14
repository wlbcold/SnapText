"""区域截图。

把虚拟桌面（所有显示器）合成为一张图，坐标同时给出"逻辑坐标"（Qt 用），
框选时直接从原图裁剪 -> 得到物理像素原始分辨率。
"""
import logging

from PySide6.QtCore import QRect, QSize, Qt
from PySide6.QtGui import QGuiApplication, QImage, QPainter

log = logging.getLogger("snaptext")


def virtual_desktop_rect() -> QRect:
    r = QRect()
    for s in QGuiApplication.screens():
        r = r.united(s.geometry())
    return r


def capture_virtual_desktop():
    """返回 (image, virtual_rect, scale)。image 的 devicePixelRatio = scale。"""
    screens = QGuiApplication.screens()
    if not screens:
        raise RuntimeError("没有检测到显示器")

    vrect = virtual_desktop_rect()
    scale = max(s.devicePixelRatio() for s in screens) or 1.0

    canvas = QImage(
        QSize(int(vrect.width() * scale), int(vrect.height() * scale)),
        QImage.Format.Format_ARGB32,
    )
    canvas.fill(0xFF000000)

    from PySide6.QtGui import QPainter  # noqa: F401  (已在上方导入)

    painter = QPainter(canvas)
    for s in screens:
        try:
            pm = s.grabWindow(0)
        except Exception as e:
            log.warning("抓取屏幕失败 %s: %s", s.name(), e)
            continue
        if pm.isNull():
            continue
        geo = s.geometry()
        target = QRect(
            int((geo.x() - vrect.x()) * scale),
            int((geo.y() - vrect.y()) * scale),
            int(geo.width() * scale),
            int(geo.height() * scale),
        )
        if pm.devicePixelRatio() > 1.0 or pm.size() != target.size():
            pm = pm.scaled(
                target.size(),
                Qt.AspectRatioMode.IgnoreAspectRatio,
                Qt.TransformationMode.SmoothTransformation,
            )
        painter.drawPixmap(target.topLeft(), pm)
    painter.end()

    canvas.setDevicePixelRatio(scale)
    return canvas, vrect, scale


def to_physical(point, scale=1.0):
    return int(round(point.x() * scale)), int(round(point.y() * scale))


def crop(image: QImage, vrect: QRect, sel: QRect, scale: float) -> QImage:
    """sel 为逻辑坐标的全局矩形，返回物理像素的裁剪图（dpr 已设为 scale）。"""
    x = int(round((sel.x() - vrect.x()) * scale))
    y = int(round((sel.y() - vrect.y()) * scale))
    w = max(1, int(round(sel.width() * scale)))
    h = max(1, int(round(sel.height() * scale)))
    out = image.copy(x, y, w, h)
    out.setDevicePixelRatio(scale)
    return out


def physical_to_logical(pt):
    """钩子给的屏幕物理像素 -> Qt 逻辑坐标（多屏按各自缩放换算）。"""
    from PySide6.QtCore import QPoint

    for s in QGuiApplication.screens():
        dpr = s.devicePixelRatio() or 1.0
        g = s.geometry()
        pr = QRect(int(g.x() * dpr), int(g.y() * dpr),
                   int(g.width() * dpr), int(g.height() * dpr))
        if pr.contains(pt):
            return QPoint(int(g.x() + (pt.x() - pr.x()) / dpr),
                          int(g.y() + (pt.y() - pr.y()) / dpr))
    s = QGuiApplication.primaryScreen()
    dpr = (s.devicePixelRatio() if s else 1.0) or 1.0
    return QPoint(int(pt.x() / dpr), int(pt.y() / dpr))
