"""截屏选择层。

按热键唤起 -> 冻结画面 -> 自动高亮鼠标所在窗口（或当前活动窗口）
-> 拖动自由框选 / 单击选中整个窗口 -> 松手后选区保留、可移动缩放、弹出工具条。

全程在自己的窗口里处理鼠标，不做任何全局拦截，不会影响其它程序。
"""
import ctypes
import logging
import math

from PySide6.QtCore import QPoint, QPointF, QRect, QRectF, Qt, QTimer, Signal
from PySide6.QtGui import (
    QColor, QCursor, QFont, QFontMetricsF, QGuiApplication, QIcon, QImage, QPainter,
    QPainterPath, QPen, QPixmap,
)
from PySide6.QtWidgets import (
    QColorDialog, QGridLayout, QHBoxLayout, QLabel, QLineEdit, QSlider, QToolButton,
    QVBoxLayout, QWidget,
)

from .hotkey import MOD_ALT, MOD_CONTROL, MOD_SHIFT, MOD_WIN, vk_name
from .theme import (
    ACCENT, FONT_FAMILY, PANEL_DEFAULT, TEXT, css_rgb, panel_palette,
)
from .translate_bubble import TranslateBubble
from .winutil import foreground_window_rect, window_at

log = logging.getLogger("snaptext")

HINT_STYLE = "background: rgba(18,20,25,235); color: #E8EAEE; border-radius: 6px; padding: 6px 12px;"
HANDLE = 7          # 控制点尺寸
HANDLE_HIT = 10     # 控制点热区
MIN_SIZE = 4
SNAP_DIST = 8       # 边缘吸附阈值
FG_HOLD_SLOP = 5    # 鼠标移动多少像素后，才不再锁定「唤出时的活动窗口」
ANNO_DEFAULT = "#FF3B30"

TOOL_DEFS = [
    ("arrow", "箭头", "A", "画箭头"),
    ("rect", "矩形", "R", "画矩形框"),
    ("ellipse", "椭圆", "E", "画椭圆"),
    ("pen", "画笔", "B", "自由手写"),
    ("text", "文字", "X", "点一下输入文字，回车确认"),
    ("mosaic", "马赛克", "M", "拖动涂抹遮挡敏感内容"),
    ("num", "序号", "N", "点一下放一个递增序号"),
]

# 标注调色板（一眼能选，不用每次开取色器）
PRESET_COLORS = [
    "#FF3B30", "#FF9500", "#FFCC00", "#34C759", "#32ADE6", "#007AFF",
    "#AF52DE", "#FF2D55", "#FFFFFF", "#0A0A0A", "#8E8E93", "#00C7BE",
]
MAX_RECENT = 10


def _contrast_text(color: QColor) -> QColor:
    """在色块上放对钩用：亮色块配黑字，暗色块配白字。"""
    lum = (0.299 * color.red() + 0.587 * color.green() + 0.114 * color.blue()) / 255
    return QColor("#101216") if lum > 0.6 else QColor("#FFFFFF")


class _Swatch(QToolButton):
    """一个颜色小方块，选中时打钩。"""

    def __init__(self, parent, color: QColor, on_pick):
        super().__init__(parent)
        self.color = QColor(color)
        self.setFixedSize(22, 22)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setToolTip(self.color.name().upper())
        self.clicked.connect(lambda: on_pick(self.color))
        self.set_active(False)

    def set_active(self, active: bool):
        c = self.color
        border = "2px solid #FFFFFF" if active else "1px solid rgba(255,255,255,0.22)"
        self.setStyleSheet(
            f"QToolButton {{ background:{c.name()}; border:{border}; border-radius:4px;"
            f" color:{_contrast_text(c).name()}; font-size:12px; font-weight:700; }}"
            f"QToolButton:hover {{ border:2px solid #FFFFFF; }}")
        self.setText("✓" if active else "")


class _StylePreview(QWidget):
    """样式实时预览：框 + 箭头 + Aa，都用当前的线宽/颜色/字号。"""

    def __init__(self, overlay):
        super().__init__(overlay)
        self.overlay = overlay
        self.setFixedSize(232, 50)

    def paintEvent(self, _ev):
        c = self.overlay.anno_color()
        w = self.overlay.anno_width()
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        box = QPainterPath()
        box.addRoundedRect(QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5), 5, 5)
        p.fillPath(box, QColor(255, 255, 255, 10))

        p.setPen(QPen(c, w, Qt.PenStyle.SolidLine,
                      Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawRect(QRectF(12, 11, 56, 28))

        p.drawLine(QPoint(68, 39), QPoint(124, 15))
        head = max(8.0, min(20.0, w * 3.4))
        ang = math.atan2(15 - 39, 124 - 68)
        for s in (ang - math.pi / 7, ang + math.pi / 7):
            p.drawLine(QPoint(124, 15),
                       QPoint(int(124 - head * math.cos(s)), int(15 - head * math.sin(s))))

        size = max(11, min(30, self.overlay.anno_text_size()))
        f = QFont(FONT_FAMILY)
        f.setPixelSize(size)
        f.setWeight(QFont.Weight.DemiBold)
        asc = QFontMetricsF(f).ascent()
        base = 12 + (50 - 24 - size) / 2 + asc
        tp = QPainterPath()
        tp.addText(142.0, float(base), f, "Aa")
        if self.overlay.anno_text_outline():
            p.setPen(QPen(QColor(255, 255, 255, 200), 3.0))
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawPath(tp)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(c)
        p.drawPath(tp)
        p.end()


class _StylePopup(QWidget):
    """浮动样式面板：颜色 / 线宽 / 字号 / 马赛克粒度，改完立即生效。"""

    def __init__(self, overlay: "CaptureOverlay"):
        super().__init__(overlay)
        self.overlay = overlay
        lay = QVBoxLayout(self)
        lay.setContentsMargins(12, 10, 12, 10)
        lay.setSpacing(7)

        head = QHBoxLayout()
        head.setSpacing(4)
        title = QLabel("标注样式", self)
        title.setStyleSheet("color:#E8EAEE; font-size:13px; font-weight:600;")
        close = QToolButton(self)
        close.setText("×")
        close.setCursor(Qt.CursorShape.PointingHandCursor)
        close.setStyleSheet(
            "QToolButton { background:transparent; border:none; color:#9BA3AF;"
            " font-size:15px; padding:0 4px; }"
            "QToolButton:hover { color:#FFFFFF; }")
        close.clicked.connect(overlay.close_style_popup)
        head.addWidget(title)
        head.addStretch(1)
        head.addWidget(close)
        lay.addLayout(head)

        self.sw_wrap = QWidget(self)
        self.sw_lay = QGridLayout(self.sw_wrap)
        self.sw_lay.setContentsMargins(0, 0, 0, 0)
        self.sw_lay.setHorizontalSpacing(5)
        self.sw_lay.setVerticalSpacing(5)
        lay.addWidget(self.sw_wrap)

        self.recent_label = QLabel("最近使用", self)
        self.recent_label.setStyleSheet("color:#6F7783; font-size:11px;")
        lay.addWidget(self.recent_label)
        self.recent_wrap = QWidget(self)
        self.recent_lay = QGridLayout(self.recent_wrap)
        self.recent_lay.setContentsMargins(0, 0, 0, 0)
        self.recent_lay.setHorizontalSpacing(5)
        self.recent_lay.setVerticalSpacing(5)
        lay.addWidget(self.recent_wrap)

        row = QHBoxLayout()
        row.setSpacing(8)
        custom = QToolButton(self)
        custom.setText("自定义颜色…")
        custom.setCursor(Qt.CursorShape.PointingHandCursor)
        custom.setStyleSheet(
            "QToolButton { background:rgba(255,255,255,0.07); border:1px solid rgba(255,255,255,0.12);"
            " border-radius:5px; color:#D7DBE2; font-size:12px; padding:3px 8px; }"
            "QToolButton:hover { background:rgba(255,255,255,0.13); }")
        custom.clicked.connect(overlay.pick_custom_color)
        self.hex_label = QLabel(self)
        self.hex_label.setStyleSheet("color:#9BA3AF; font-size:12px; font-family:Consolas;")
        row.addWidget(custom)
        row.addWidget(self.hex_label, 1)
        lay.addLayout(row)

        self.w_slider = self._slider_row(lay, "线宽", 1, 12, overlay.anno_width(),
                                        overlay.set_anno_width)
        self.t_slider = self._slider_row(lay, "字号", 12, 48, overlay.anno_text_size(),
                                        overlay.set_anno_text_size)
        self.m_slider = self._slider_row(lay, "马赛克", 4, 24, overlay.anno_mosaic_block(),
                                         overlay.set_anno_mosaic_block)

        self.preview = _StylePreview(overlay)
        lay.addWidget(self.preview)

        foot = QHBoxLayout()
        foot.setSpacing(8)
        self.outline_btn = QToolButton(self)
        self.outline_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.outline_btn.setCheckable(True)
        self.outline_btn.setText("文字描边")
        self.outline_btn.setToolTip("给文字加白色描边，深浅背景都看得清")
        self.outline_btn.setStyleSheet(
            "QToolButton { background:transparent; border:1px solid rgba(255,255,255,0.14);"
            " border-radius:5px; color:#9BA3AF; font-size:12px; padding:3px 8px; }"
            "QToolButton:checked { background:rgba(76,141,255,0.22); border-color:rgba(76,141,255,0.55);"
            " color:#BBD4FF; }")
        self.outline_btn.toggled.connect(overlay.set_anno_text_outline)
        reset = QToolButton(self)
        reset.setText("恢复默认")
        reset.setCursor(Qt.CursorShape.PointingHandCursor)
        reset.setStyleSheet(
            "QToolButton { background:transparent; border:none; color:#7F8794; font-size:12px;"
            " padding:3px 4px; }QToolButton:hover { color:#D7DBE2; }")
        reset.clicked.connect(overlay.reset_anno_style)
        foot.addWidget(self.outline_btn)
        foot.addStretch(1)
        foot.addWidget(reset)
        lay.addLayout(foot)

        self.adjustSize()
        self.hide()

    def _slider_row(self, lay, text, lo, hi, val, setter):
        row = QHBoxLayout()
        row.setSpacing(8)
        lb = QLabel(text, self)
        lb.setFixedWidth(42)
        lb.setStyleSheet("color:#9BA3AF; font-size:12px;")
        s = QSlider(Qt.Orientation.Horizontal, self)
        s.setRange(lo, hi)
        s.setValue(int(val))
        s.setMinimumWidth(120)
        s.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        v = QLabel(str(val), self)
        v.setFixedWidth(22)
        v.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        v.setStyleSheet("color:#E8EAEE; font-size:12px;")
        s.valueChanged.connect(lambda x: setter(x))
        s.valueChanged.connect(lambda x: v.setText(str(x)))
        s._value_label = v
        row.addWidget(lb)
        row.addWidget(s, 1)
        row.addWidget(v)
        lay.addLayout(row)
        return s

    # ---- 刷新
    def sync(self):
        ov = self.overlay
        self.hex_label.setText(ov.anno_color().name().upper())
        self._fill(self.sw_lay, PRESET_COLORS)
        recent = [c for c in ov.recent_colors() if c.upper() not in
                  {p.upper() for p in PRESET_COLORS}]
        self.recent_label.setVisible(bool(recent))
        self.recent_wrap.setVisible(bool(recent))
        self._fill(self.recent_lay, recent)
        for s, val in ((self.w_slider, ov.anno_width()),
                       (self.t_slider, ov.anno_text_size()),
                       (self.m_slider, ov.anno_mosaic_block())):
            s.blockSignals(True)
            s.setValue(int(val))
            s.blockSignals(False)
            s._value_label.setText(str(int(val)))
        self.outline_btn.blockSignals(True)
        self.outline_btn.setChecked(ov.anno_text_outline())
        self.outline_btn.blockSignals(False)
        self.preview.update()
        self.adjustSize()

    def _fill(self, grid: QGridLayout, colors):
        while grid.count():
            item = grid.takeAt(0)
            w = item.widget()
            if w is not None:
                w.hide()
                w.setParent(None)
                w.deleteLater()
        current = self.overlay.anno_color().name().upper()
        for i, hexv in enumerate(colors):
            c = QColor(hexv)
            if not c.isValid():
                continue
            sw = _Swatch(self, c, self.overlay.set_anno_color)
            sw.set_active(c.name().upper() == current)
            grid.addWidget(sw, i // 6, i % 6)

    def paintEvent(self, _ev):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        path = QPainterPath()
        path.addRoundedRect(QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5), 9, 9)
        p.fillPath(path, QColor(24, 27, 33, 252))
        p.setPen(QPen(QColor(255, 255, 255, 46), 1))
        p.drawPath(path)
        p.end()


class _ToolPanel(QWidget):
    """选区确定后贴在选区旁边的工具条：第一行标注工具，第二行动作。"""

    def __init__(self, overlay: "CaptureOverlay", plugins):
        super().__init__(overlay)
        self.overlay = overlay
        self.tool_btns = {}
        # 配色跟随设置里的「工具条外观」：亮色背景自动配深色字
        self.pal = panel_palette(overlay.cfg.get("ui.panel_color", PANEL_DEFAULT),
                                 overlay.cfg.get("ui.panel_alpha", 96))

        root = QVBoxLayout(self)
        root.setContentsMargins(8, 4, 8, 4)
        root.setSpacing(1)

        # ---- 第一行：标注工具
        row1 = QHBoxLayout()
        row1.setContentsMargins(0, 0, 0, 0)
        row1.setSpacing(1)
        for key, label, accel, tip in TOOL_DEFS:
            self._tool_btn(row1, label, key, f"{tip}（{accel}）")
        row1.addSpacing(4)
        self._sep(row1)
        row1.addSpacing(4)
        self.style_btn = self._btn(row1, "样式", "style",
                                   tip="颜色 / 线宽 / 字号 / 马赛克粒度（S）")
        self.style_btn.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
        row1.addSpacing(4)
        self._btn(row1, "撤销", "undo", tip="Ctrl+Z，退掉最后一个标注")
        self._btn(row1, "清除", "clear_anno", tip="删除全部标注")
        root.addLayout(row1)

        # ---- 第二行：动作
        row2 = QHBoxLayout()
        row2.setContentsMargins(0, 0, 0, 0)
        row2.setSpacing(2)
        self._btn(row2, "复制图片", "copy", accent=True, tip="Enter / Ctrl+C")
        self._btn(row2, "保存", "save", tip="Ctrl+S")
        self._btn(row2, "提取文字", "ocr", accent=True, tip="T")
        mode = "bubble" if overlay.translate_mode() == "bubble" else "window"
        tip = ("T · 当前：选区气泡翻译（在选中框里显示译文，设置里可切换）"
               if mode == "bubble" else
               "T · 当前：弹出结果窗口（设置里可切换成选区气泡）")
        self._btn(row2, "翻译", "translate", tip=tip)
        row2.addSpacing(3)
        self._sep(row2)
        row2.addSpacing(3)
        self.color_btn = self._btn(row2, "取色", "color", tip="点击复制颜色")
        self.fmt_btn = self._btn(row2, overlay.color_format_name(), "format", tip="切换颜色格式")
        self.fmt_btn.setFixedWidth(52)
        row2.addSpacing(3)
        self._sep(row2)
        row2.addSpacing(3)
        self._btn(row2, "二维码", "qr", tip="识别选区里的二维码 / 条码")

        if plugins:
            row2.addSpacing(3)
            self._sep(row2)
            row2.addSpacing(3)
            for p in plugins:
                b = self._btn(row2, p.name, None, tip=p.tip or p.name)
                b.clicked.connect(lambda _c=False, plug=p: self.overlay.plugin_action.emit(
                    plug, self.overlay.result_image(), self.overlay.selection()))
        row2.addSpacing(4)
        self._btn(row2, "×", "cancel", tip="Esc")
        root.addLayout(row2)

        self.adjustSize()

    def _sep(self, lay):
        s = QWidget(self)
        s.setFixedSize(1, 14)
        s.setStyleSheet(f"background:{css_rgb(self.pal['sep'])};")
        lay.addWidget(s)

    def _btn(self, lay, text, key, accent=False, tip=""):
        b = QToolButton(self)
        b.setText(text)
        b.setCursor(Qt.CursorShape.PointingHandCursor)
        b.setToolTip(tip)
        color = self.pal["accent"] if accent else self.pal["text"]
        b.setStyleSheet(
            f"QToolButton {{ background:transparent; border:none; border-radius:5px;"
            f" padding:3px 8px; color:{css_rgb(color)}; font-size:13px;"
            f" font-weight:{'600' if accent else '400'}; }}"
            f"QToolButton:hover {{ background:{css_rgb(self.pal['hover'])};"
            f" color:{css_rgb(self.pal['hover_text'])}; }}"
        )
        if key:
            b.clicked.connect(lambda _c=False, k=key: self.overlay.on_panel_action(k))
        lay.addWidget(b)
        return b

    def _tool_btn(self, lay, text, name, tip):
        b = self._btn(lay, text, None, tip=tip)
        b.clicked.connect(lambda _c=False, n=name: self.overlay.set_tool(n))
        self.tool_btns[name] = b
        self._style_tool(b, False)
        return b

    def _style_tool(self, b: QToolButton, active: bool):
        if active:
            b.setStyleSheet(
                f"QToolButton {{ background:{css_rgb(self.pal['active_bg'])}; border:none;"
                f" border-radius:5px; padding:3px 8px; color:{css_rgb(self.pal['active_text'])};"
                f" font-size:13px; font-weight:600; }}"
                f"QToolButton:hover {{ background:{css_rgb(self.pal['active_bg'])}; }}")
        else:
            b.setStyleSheet(
                f"QToolButton {{ background:transparent; border:none; border-radius:5px;"
                f" padding:3px 8px; color:{css_rgb(self.pal['sub'])}; font-size:13px; }}"
                f"QToolButton:hover {{ background:{css_rgb(self.pal['hover'])};"
                f" color:{css_rgb(self.pal['hover_text'])}; }}")

    def set_active_tool(self, name: str):
        for k, b in self.tool_btns.items():
            self._style_tool(b, k == name)

    def paintEvent(self, _ev):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        path = QPainterPath()
        path.addRoundedRect(QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5), 8, 8)
        p.fillPath(path, self.pal["bg"])
        p.setPen(QPen(self.pal["border"], 1))
        p.drawPath(path)
        p.end()

    def update_color_text(self, text: str):
        # 按钮文字保持简短，live 色值放在气泡里（面板上色值会挤成一团）
        self.color_btn.setToolTip(f"取色 {text} · 点击复制选区中心颜色（C 复制鼠标处颜色）")

    def update_format_text(self):
        self.fmt_btn.setText(self.overlay.color_format_name())

    def update_style_dot(self):
        """按钮上带一个当前颜色的小圆点。"""
        c = self.overlay.anno_color()
        pm = QPixmap(14, 14)
        pm.fill(Qt.GlobalColor.transparent)
        p = QPainter(pm)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        p.setPen(QPen(QColor(255, 255, 255, 110), 1))
        p.setBrush(c)
        p.drawEllipse(QRectF(1.5, 1.5, 11, 11))
        p.end()
        self.style_btn.setIcon(QIcon(pm))
        self.style_btn.setToolTip(
            f"标注样式：{c.name().upper()} · 线宽 {self.overlay.anno_width()} · "
            f"字号 {self.overlay.anno_text_size()}")


class _MagnifierHud(QWidget):
    """放大镜 + 色值气泡。

    单独做成子控件，是因为父控件的 paintEvent 画出来的东西一定被子控件（工具条）压住，
    之前"选中的颜色被工具条挡住"就是这个原因。做成子控件后再 raise_() 就能永远在最上层，
    而且只重绘这一小块，比整屏重绘省事。
    """

    RADIUS = 58
    ZOOM = 7.0

    def __init__(self, overlay: "CaptureOverlay"):
        super().__init__(overlay)
        self.ov = overlay
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        self.setAttribute(Qt.WidgetAttribute.WA_NoSystemBackground, True)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self._origin = QPoint(0, 0)
        self._cx = self._cy = 0
        self._color = QColor("#000000")
        self._label = ""
        self._hint = ""
        self._tw, self._th, self._hh = 120.0, 18.0, 16.0
        self.pal = panel_palette(overlay.cfg.get("ui.panel_color", PANEL_DEFAULT),
                                overlay.cfg.get("ui.panel_alpha", 96))
        self.hide()

    # ---- 位置与内容
    def sync(self, pos: QPoint):
        ov = self.ov
        if (ov._closed or not ov.cfg.get("capture.magnifier", True) or ov._tool
                or (ov._bubble is not None and ov._bubble.isVisible())):
            self.hide()
            return
        r = self.RADIUS
        w, h = ov.width(), ov.height()

        self._color = ov._pixel_color(pos)
        self._label = ov.color_text(self._color)
        self._hint = "C 复制颜色 · F 换格式"

        fm = QFontMetricsF(QFont("Consolas", 9 if ov.color_format() != "hsl" else 8))
        fm_hint = QFontMetricsF(QFont(FONT_FAMILY, 8))
        self._th = fm.height()
        self._hh = fm_hint.height() + 2
        tw = max(fm.horizontalAdvance(self._label),
                 fm_hint.horizontalAdvance(self._hint)) + 44
        self._tw = tw
        box_w = int(max(2 * r, tw + 8))
        box_h = int(2 * r + 6 + self._th + self._hh + 8)

        # 依次试着放在 右下 / 左下 / 右上 / 左上，挑第一个既不超出屏幕、也不压住工具条的
        panel = QRect()
        if ov._panel is not None and ov._panel.isVisible():
            panel = ov._panel.geometry()
        gap = 26
        cands = [
            (pos.x() + gap + r, pos.y() + gap + r),
            (pos.x() - gap - r, pos.y() + gap + r),
            (pos.x() + gap + r, pos.y() - gap - r),
            (pos.x() - gap - r, pos.y() - gap - r),
        ]
        chosen = None
        for cx, cy in cands:
            box = QRect(int(cx - box_w / 2), int(cy - r), box_w, box_h)
            if box.left() < 2 or box.top() < 2 or box.right() > w - 2 or box.bottom() > h - 2:
                continue
            if not panel.isNull() and box.intersects(panel):
                continue
            chosen = (cx, cy, box)
            break
        if chosen is None:      # 实在挤不开：还放右下，然后夹进屏幕（会压在工具条上，但至少看得见）
            cx, cy = cands[0]
            cx = max(r + 4, min(w - r - 4, cx))
            cy = max(r + 4, min(h - r - 4, cy))
            box = QRect(int(cx - box_w / 2), int(cy - r), box_w, box_h)
            box.moveLeft(max(0, min(w - box_w, box.left())))
            box.moveTop(max(0, min(h - box_h, box.top())))
            chosen = (cx, cy, box)
        cx, cy, box = chosen

        self._cx, self._cy = cx, cy
        if self.geometry() != box:
            self.setGeometry(box)
        self._origin = QPoint(box.left(), box.top())
        if not self.isVisible():
            self.show()
        self.raise_()
        self.update()

    # ---- 绘制
    def paintEvent(self, _ev):
        ov = self.ov
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        p.translate(-self._origin.x(), -self._origin.y())
        r = self.RADIUS
        cx, cy = self._cx, self._cy
        span = r * 2 / self.ZOOM
        circle = QRect(int(cx - r), int(cy - r), r * 2, r * 2)

        src = QRectF((cx - span / 2) * ov._scale, (cy - span / 2) * ov._scale,
                     span * ov._scale, span * ov._scale)
        p.save()
        path = QPainterPath()
        path.addEllipse(QRectF(circle))
        p.setClipPath(path)
        p.fillRect(circle, QColor(16, 18, 22))
        p.drawImage(QRectF(circle), ov._img, src)
        p.setPen(QPen(QColor(255, 255, 255, 26), 1))
        step = circle.width() / max(1.0, span)
        i = 0
        while i * step < circle.width():
            x = circle.left() + i * step
            p.drawLine(int(x), circle.top(), int(x), circle.bottom())
            p.drawLine(circle.left(), int(circle.top() + i * step),
                       circle.right(), int(circle.top() + i * step))
            i += 1
        p.restore()

        p.setPen(QPen(QColor(255, 255, 255, 150), 2))
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawEllipse(QRectF(circle))
        p.setPen(QPen(QColor(ACCENT), 1))
        p.drawLine(cx - 7, cy, cx + 7, cy)
        p.drawLine(cx, cy - 7, cx, cy + 7)

        # 色值气泡（背景色跟随设置里的工具条颜色；提示文字也放进去，免得糊在桌面内容上）
        tw, th, hh = self._tw, self._th, self._hh
        box = QRectF(cx - tw / 2, cy + r + 6, tw, th + hh + 8)
        path2 = QPainterPath()
        path2.addRoundedRect(box, 5, 5)
        p.fillPath(path2, self.pal["bg"])
        p.setPen(QPen(self.pal["border"], 1))
        p.drawPath(path2)

        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(self._color)
        p.drawRoundedRect(QRectF(box.left() + 8, box.top() + 5 + th / 2 - 6, 12, 12), 2, 2)
        p.setFont(QFont("Consolas", 9 if ov.color_format() != "hsl" else 8))
        p.setPen(self.pal["text"])
        p.drawText(QRectF(box.left() + 26, box.top() + 4, tw - 32, th),
                   Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft, self._label)
        p.setFont(QFont(FONT_FAMILY, 8))
        p.setPen(self.pal["sub"])
        p.drawText(QRectF(box.left() + 10, box.top() + 4 + th, tw - 16, hh),
                   Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft, self._hint)
        p.end()


class CaptureOverlay(QWidget):
    # action 名称, 选区图(QImage), 选区矩形(全局逻辑坐标)
    action = Signal(str, object, object)
    plugin_action = Signal(object, object, object)
    # 气泡里点「窗口」：选区图, 选区矩形, 原文, 译文, 通道名
    open_window = Signal(object, object, str, str, str)

    def __init__(self, image: QImage, vrect: QRect, scale: float, cfg, plugins,
                 preset: QRect | None = None, focus_rect: QRect | None = None):
        super().__init__(
            None,
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.Tool
            | Qt.WindowType.NoDropShadowWindowHint,
        )
        self.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose, False)
        self.setCursor(Qt.CursorShape.CrossCursor)
        self.setMouseTracking(True)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setGeometry(vrect)

        self.cfg = cfg
        self._img = image
        self._vrect = vrect
        self._scale = scale
        self._plugins = plugins or []
        self._closed = False

        self._mode = "hover"           # hover / press / drag / selected
        self._hover_rect = QRect()     # 鼠标所在窗口
        self._sel = QRect()            # 当前选区（本地坐标）
        self._press = QPoint()
        self._drag_start = QPoint()
        self._moving = False
        self._move_offset = QPoint()
        self._resize_edge = ""         # 例：tl / r / b ...
        self._snap_rect = QRect()      # 吸附参考（按下时所在窗口）

        # 标注
        self._annos = []               # 已完成的标注（dict）
        self._tool = ""                # 当前标注工具，空 = 不画
        self._draft = None             # 正在拖的这个标注
        self._text_edit = None         # 文字标注的临时输入框
        self._text_pos = QPoint()
        self._num_next = 1
        self._style_popup = None       # 标注样式面板（懒创建）
        self._style_save = QTimer(self)
        self._style_save.setSingleShot(True)
        self._style_save.setInterval(400)
        self._style_save.timeout.connect(self._flush_style)

        # 冻结 + 压暗的底图，避免每帧重复处理
        self._dimmed = self._make_dimmed(image, int(cfg.get("capture.dim", 118)))

        self._panel = None
        if plugins is not None:
            self._panel = _ToolPanel(self, self._plugins)
            self._panel.update_style_dot()
            self._panel.hide()

        # 放大镜 + 色值气泡：独立子控件，保证压在工具条上面
        self._mag = _MagnifierHud(self)

        # 选区气泡翻译（懒创建）；_bubble_job 每次发起新翻译 +1，用来丢弃过期回调
        self._bubble = None
        self._bubble_job = 0
        self._bubble_moved = False      # 用户是否手动拖过气泡（拖过就不再自动归位）

        # 初始：自动选中当前活动窗口（例如你刚在 WorkBuddy 里按的快捷键）
        # focus_rect 由 main 在「抓屏之前」取好：抓屏/显示覆盖层都会改变前台窗口，
        # 在这里再取就晚了（拿到的常常是自己，或者已经变了）。
        self._fg_hwnd, fg_rect = (None, QRect())
        fg_local = QRect()
        if focus_rect is not None and not focus_rect.isNull():
            self._fg_hwnd = None
            fg_local = self._phys_rect_to_local(focus_rect)
        elif cfg.get("capture.detect_window", True):
            self._fg_hwnd, fg_rect = foreground_window_rect()
            fg_local = self._phys_rect_to_local(fg_rect)
        self._fg_rect = fg_local

        # 唤出瞬间就把活动窗口高亮出来；鼠标真正动过之后才开始跟随鼠标，
        # 避免「鼠标刚好停在别的窗口上 → 一唤出就框错窗口」。
        self._wake_pos = QCursor.pos()
        self._fg_hold = False
        if (not fg_local.isNull() and preset is None
                and cfg.get("capture.detect_window", True)):
            self._hover_rect = QRect(fg_local)
            self._fg_hold = True

        self._tick = QTimer(self)
        self._tick.setInterval(120)
        self._tick.timeout.connect(self._refresh_hover)
        self._tick.start()

        # 「按上次区域重截」：把上次的选区直接恢复出来，用户可以再调整
        if preset is not None:
            r = self._to_local(preset)
            if not r.isNull():
                self._sel = r
                self._enter_selected()
        elif self._fg_hold:
            self.update()      # 立刻把高亮画出来，不等第一个 tick

    # ------------------------------------------------------------ 基础
    def _make_dimmed(self, img: QImage, alpha: int) -> QImage:
        out = QImage(img.size(), QImage.Format.Format_ARGB32)
        out.setDevicePixelRatio(img.devicePixelRatio())
        p = QPainter(out)
        p.drawImage(0, 0, img)
        p.fillRect(out.rect(), QColor(6, 8, 12, max(0, min(220, alpha))))
        p.end()
        return out

    def _to_local(self, global_rect: QRect) -> QRect:
        """全局逻辑坐标 -> 覆盖层本地坐标。"""
        if global_rect.isNull():
            return QRect()
        r = QRect(global_rect)
        r.translate(-self._vrect.topLeft())
        r = r.intersected(self.rect())
        return r if r.width() > 2 and r.height() > 2 else QRect()

    def _phys_rect_to_local(self, phys_rect: QRect) -> QRect:
        """Win32 给的物理像素矩形 -> 覆盖层本地坐标（高 DPI 下必须换算）。"""
        if phys_rect.isNull():
            return QRect()
        s = self._scale or 1.0
        logical = QRect(int(round(phys_rect.x() / s)), int(round(phys_rect.y() / s)),
                        max(1, int(round(phys_rect.width() / s))),
                        max(1, int(round(phys_rect.height() / s))))
        return self._to_local(logical)

    def _phys_cursor(self) -> QPoint:
        g = QCursor.pos()
        return QPoint(int(g.x() * self._scale), int(g.y() * self._scale))

    def _to_global(self, local: QRect) -> QRect:
        r = QRect(local)
        r.translate(self._vrect.topLeft())
        return r

    def selection(self) -> QRect:
        return self._to_global(self._sel)

    def result_image(self) -> QImage:
        if self._sel.isNull():
            return QImage()
        x = int(round(self._sel.x() * self._scale))
        y = int(round(self._sel.y() * self._scale))
        w = max(1, int(round(self._sel.width() * self._scale)))
        h = max(1, int(round(self._sel.height() * self._scale)))
        out = self._img.copy(x, y, w, h)
        out.setDevicePixelRatio(1.0)
        if self._annos:
            p = QPainter(out)
            p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
            p.scale(self._scale, self._scale)
            p.translate(-self._sel.x(), -self._sel.y())
            for a in self._annos:
                self._draw_anno(p, a)
            p.end()
        return out

    # ------------------------------------------------------------ 标注
    def anno_color(self) -> QColor:
        c = QColor(self.cfg.get("annotate.color", ANNO_DEFAULT) or ANNO_DEFAULT)
        return c if c.isValid() else QColor(ANNO_DEFAULT)

    def anno_width(self) -> int:
        try:
            return max(1, min(12, int(self.cfg.get("annotate.width", 3))))
        except Exception:
            return 3

    def anno_text_size(self) -> int:
        try:
            return max(12, min(48, int(self.cfg.get("annotate.text_size", 18))))
        except Exception:
            return 18

    def anno_text_outline(self) -> bool:
        return bool(self.cfg.get("annotate.text_outline", True))

    def anno_mosaic_block(self) -> int:
        try:
            return max(4, min(24, int(self.cfg.get("annotate.mosaic_block", 10))))
        except Exception:
            return 10

    def recent_colors(self) -> list:
        vals = self.cfg.get("annotate.recent") or []
        return [v for v in vals if isinstance(v, str)][:MAX_RECENT]

    # ---- 样式写入
    def set_anno_color(self, color, remember: bool = True):
        c = QColor(color)
        if not c.isValid():
            return
        self.cfg.set("annotate.color", c.name().upper())
        if remember:
            self._push_recent(c)
        self._style_changed()

    def _push_recent(self, color):
        hexv = QColor(color).name().upper()
        lst = [x for x in self.recent_colors() if x.upper() != hexv]
        self.cfg.set("annotate.recent", [hexv] + lst[:MAX_RECENT - 1])

    def set_anno_width(self, value):
        self.cfg.set("annotate.width", max(1, min(12, int(value))))
        self._style_changed()

    def set_anno_text_size(self, value):
        self.cfg.set("annotate.text_size", max(12, min(48, int(value))))
        self._style_changed()

    def set_anno_mosaic_block(self, value):
        self.cfg.set("annotate.mosaic_block", max(4, min(24, int(value))))
        self._style_changed()

    def set_anno_text_outline(self, on: bool):
        self.cfg.set("annotate.text_outline", bool(on))
        self._style_changed()

    def reset_anno_style(self):
        from .config import DEFAULTS

        d = DEFAULTS.get("annotate") or {}
        for key in ("color", "width", "text_size", "text_outline", "mosaic_block"):
            if key in d:
                self.cfg.set("annotate." + key, d[key])
        self._style_changed()

    def pick_custom_color(self):
        dlg = QColorDialog(self.anno_color(), self)
        dlg.setWindowTitle("标注颜色")
        dlg.setOption(QColorDialog.ColorDialogOption.ShowAlphaChannel, False)
        if dlg.exec():
            self.set_anno_color(dlg.currentColor())

    def _style_changed(self):
        """样式变了：刷新工具条色点、面板里的滑杆和预览，并延迟落盘。"""
        if self._panel:
            self._panel.update_style_dot()
        if self._style_popup and self._style_popup.isVisible():
            self._style_popup.sync()
            self._place_style_popup()
        self.update()
        self._style_save.start()

    def _flush_style(self):
        try:
            self.cfg.save()
        except Exception:
            log.debug("保存标注样式失败", exc_info=True)

    # ---- 样式面板
    def toggle_style_popup(self):
        if self._style_popup is not None and self._style_popup.isVisible():
            self.close_style_popup()
            return
        if self._style_popup is None:
            self._style_popup = _StylePopup(self)
        self._style_popup.sync()
        self._style_popup.show()
        self._style_popup.raise_()
        self._place_style_popup()

    def close_style_popup(self):
        if self._style_popup is not None:
            self._style_popup.hide()

    def _place_style_popup(self):
        pop = self._style_popup
        if pop is None or not pop.isVisible():
            return
        pop.adjustSize()
        pw, ph = pop.width(), pop.height()
        area = self._visible_area()
        if self._panel and self._panel.isVisible():
            x = self._panel.x()
            y = self._panel.y() - ph - 8
            if not area.contains(QRect(x, y, pw, ph)):
                y = self._panel.y() + self._panel.height() + 8
        else:
            x = self._sel.right() - pw
            y = self._sel.bottom() + 10
        if not area.contains(QRect(int(x), int(y), pw, ph)):
            x = self._sel.right() - pw - 10
            y = self._sel.top() + 10
        pop.move(int(self._clamp_in(x, pw, area.left(), area.right())),
                 int(self._clamp_in(y, ph, area.top(), area.bottom())))

    # ------------------------------------------------------------ 可见区域
    def _visible_area(self) -> QRect:
        """选区所在的可见屏幕区域（覆盖层本地坐标，已扣掉任务栏）。

        多显示器时虚拟桌面是 L 形/不规则形状，只按覆盖层矩形放工具条会落到
        「没有任何屏幕」的空洞上，于是看起来被切掉一块。
        """
        sel_g = self._sel.translated(self._vrect.topLeft())
        best, best_hit = None, -1
        for s in QGuiApplication.screens():
            inter = s.geometry().intersected(sel_g)
            hit = max(0, inter.width()) * max(0, inter.height())
            if hit > best_hit:
                best, best_hit = s, hit
        if best is None:
            return self.rect()
        g = best.availableGeometry()
        return QRect(g.translated(-self._vrect.topLeft()))

    @staticmethod
    def _clamp_in(v: float, size: int, lo: int, hi: int) -> float:
        """把起点 v 限制在 [lo, hi - size] 内；区域本身比控件还小时贴 lo。"""
        if hi - size < lo:
            return lo
        return max(lo, min(hi - size, v))

    def set_tool(self, name: str):
        """切换标注工具（再点一次同一个 = 取消）。"""
        self._commit_text()
        if self._bubble is not None and self._bubble.isVisible():
            self.close_translate_bubble()      # 要开始画标注了，先把气泡收起来
        self._tool = "" if self._tool == name else name
        if self._panel:
            self._panel.set_active_tool(self._tool)
        self.setCursor(Qt.CursorShape.CrossCursor if self._tool
                       else Qt.CursorShape.ArrowCursor)
        self.update()
        self._sync_magnifier()

    def undo_anno(self):
        if self._draft:
            self._draft = None
        elif self._annos:
            self._annos.pop()
        self.update()

    def clear_annos(self):
        self._annos.clear()
        self._draft = None
        self._num_next = 1
        self.update()

    def _draw_anno(self, p: QPainter, a: dict):
        kind = a["kind"]
        color = a["color"]
        w = max(1, a.get("width", 3))
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)

        if kind == "mosaic":
            self._draw_mosaic(p, a)
            return
        if kind == "text":
            self._draw_text(p, a)
            return
        if kind == "num":
            self._draw_num(p, a)
            return

        pen = QPen(color, w, Qt.PenStyle.SolidLine,
                   Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin)
        p.setPen(pen)
        p.setBrush(Qt.BrushStyle.NoBrush)

        if kind == "rect":
            p.drawRect(QRectF(a["p1"], a["p2"]).normalized())
        elif kind == "ellipse":
            p.drawEllipse(QRectF(a["p1"], a["p2"]).normalized())
        elif kind == "arrow":
            self._draw_arrow(p, a["p1"], a["p2"], w)
        elif kind == "pen":
            pts = a.get("points") or []
            if len(pts) > 1:
                path = QPainterPath(pts[0])
                for pt in pts[1:]:
                    path.lineTo(pt)
                p.drawPath(path)

    def _draw_arrow(self, p: QPainter, p1: QPoint, p2: QPoint, w: int):
        p.drawLine(p1, p2)
        dx, dy = p2.x() - p1.x(), p2.y() - p1.y()
        if abs(dx) < 1 and abs(dy) < 1:
            return
        ang = math.atan2(dy, dx)
        head = max(9.0, w * 4.2)
        spread = math.pi / 7
        for s in (ang - spread, ang + spread):
            p.drawLine(p2, QPoint(int(p2.x() - head * math.cos(s)),
                                  int(p2.y() - head * math.sin(s))))

    def _draw_text(self, p: QPainter, a: dict):
        f = QFont(FONT_FAMILY)
        f.setPixelSize(int(a.get("size", self.anno_text_size())))
        f.setWeight(QFont.Weight.DemiBold)
        pos = a["p1"]
        asc = QFontMetricsF(f).ascent()
        path = QPainterPath()
        path.addText(float(pos.x()), float(pos.y() + asc), f, a["text"])
        if a.get("outline", self.anno_text_outline()):
            p.setPen(QPen(QColor(255, 255, 255, 200), 3.0))
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawPath(path)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(a["color"])
        p.drawPath(path)

    def _draw_num(self, p: QPainter, a: dict):
        r = 10.0
        c = QPointF(a["p1"])
        p.setPen(QPen(QColor(255, 255, 255, 210), 1.5))
        p.setBrush(a["color"])
        p.drawEllipse(QRectF(c.x() - r, c.y() - r, r * 2, r * 2))
        f = QFont(FONT_FAMILY)
        f.setPixelSize(12)
        f.setWeight(QFont.Weight.Bold)
        p.setFont(f)
        p.setPen(QColor("#FFFFFF"))
        p.drawText(QRectF(c.x() - r, c.y() - r, r * 2, r * 2),
                   Qt.AlignmentFlag.AlignCenter, str(a.get("num", 1)))

    def _draw_mosaic(self, p: QPainter, a: dict):
        r = QRectF(QRect(a["p1"], a["p2"]).normalized()).intersected(QRectF(self._sel))
        if r.width() < 4 or r.height() < 4:
            return
        s = self._scale or 1.0
        src = QRect(int(r.x() * s), int(r.y() * s),
                    max(1, int(r.width() * s)), max(1, int(r.height() * s)))
        block = max(3, int(a.get("block", self.anno_mosaic_block()) * s))
        # 先平滑缩小（等于取每个块的平均色），再用最近邻放大 → 标准的马赛克观感
        small = self._img.copy(src).scaled(
            max(1, src.width() // block), max(1, src.height() // block),
            Qt.AspectRatioMode.IgnoreAspectRatio,
            Qt.TransformationMode.SmoothTransformation)
        p.save()
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, False)
        p.drawImage(r, small)
        p.restore()

    # ------------------------------------------------------------ 标注交互
    def _start_anno(self, pos: QPoint):
        if self._tool == "num":
            self._annos.append({"kind": "num", "p1": pos, "num": self._num_next,
                                "color": self.anno_color(), "width": 1})
            self._num_next += 1
            self.update()
            return
        if self._tool == "text":
            self._begin_text(pos)
            return
        self._draft = {"kind": self._tool, "p1": pos, "p2": pos, "points": [pos],
                       "color": self.anno_color(), "width": self.anno_width(),
                       "block": self.anno_mosaic_block()}
        self.update()

    def _move_anno(self, pos: QPoint):
        if not self._draft:
            return
        pos = QPoint(max(self._sel.left(), min(self._sel.right(), pos.x())),
                     max(self._sel.top(), min(self._sel.bottom(), pos.y())))
        self._draft["p2"] = pos
        if self._draft["kind"] == "pen":
            self._draft["points"].append(pos)
        self.update()

    def _end_anno(self):
        a, self._draft = self._draft, None
        if not a:
            return
        kind = a["kind"]
        if kind in ("rect", "ellipse", "mosaic"):
            r = QRect(a["p1"], a["p2"]).normalized()
            if r.width() < 3 or r.height() < 3:
                self.update()
                return
        elif kind == "arrow":
            if (a["p2"] - a["p1"]).manhattanLength() < 6:
                self.update()
                return
        elif kind == "pen" and len(a["points"]) < 2:
            self.update()
            return
        self._annos.append(a)
        self.update()

    def _begin_text(self, pos: QPoint):
        self._commit_text()
        e = QLineEdit(self)
        e.setStyleSheet(
            f"QLineEdit {{ background:rgba(20,22,26,235); border:1px solid {self.anno_color().name()};"
            f" border-radius:3px; color:#FFFFFF; padding:2px 5px; font-size:14px; }}")
        e.move(pos)
        e.setFixedWidth(max(90, min(280, self._sel.right() - pos.x())))
        e.show()
        e.setFocus()
        self._text_edit = e
        self._text_pos = QPoint(pos)
        e.editingFinished.connect(self._commit_text)

    def _commit_text(self):
        e = self._text_edit
        if e is None:
            return
        self._text_edit = None          # 先置空，避免回车 + 失焦触发两次
        text = e.text().strip()
        pos = QPoint(self._text_pos)
        e.hide()
        e.deleteLater()
        if text:
            self._annos.append({"kind": "text", "p1": pos, "text": text,
                                "size": self.anno_text_size(),
                                "outline": self.anno_text_outline(),
                                "color": self.anno_color(), "width": 1})
        self.update()

    # ------------------------------------------------------------ 颜色
    def color_format(self) -> str:
        return (self.cfg.get("color.format", "hex") or "hex").lower()

    def color_format_name(self) -> str:
        return {"hex": "HEX", "rgb": "RGB", "hsl": "HSL"}.get(self.color_format(), "HEX")

    def color_text(self, color: QColor) -> str:
        fmt = self.color_format()
        if fmt == "rgb":
            return f"rgb({color.red()}, {color.green()}, {color.blue()})"
        if fmt == "hsl":
            h, s, l, _a = color.getHslF()
            return f"hsl({int(h * 360)}, {int(s * 100)}%, {int(l * 100)}%)"
        return color.name().upper()

    def _pixel_color(self, local: QPoint) -> QColor:
        x = int(local.x() * self._scale)
        y = int(local.y() * self._scale)
        if 0 <= x < self._img.width() and 0 <= y < self._img.height():
            return QColor(self._img.pixel(x, y))
        return QColor(0, 0, 0)

    def cycle_format(self):
        order = ["hex", "rgb", "hsl"]
        cur = self.color_format()
        nxt = order[(order.index(cur) + 1) % len(order)] if cur in order else "hex"
        self.cfg.set("color.format", nxt)
        self.cfg.save()
        if self._panel:
            self._panel.update_format_text()
        self.update()
        self._sync_magnifier()

    # ------------------------------------------------------------ 窗口探测
    def _refresh_hover(self):
        self._sync_magnifier()
        if self._mode in ("drag", "press") or self._closed:
            return
        if not self.cfg.get("capture.detect_window", True):
            return
        # 鼠标还没动：保持「按热键时正在用的那个窗口」
        if self._fg_hold:
            if (QCursor.pos() - self._wake_pos).manhattanLength() <= FG_HOLD_SLOP:
                if self._hover_rect != self._fg_rect:
                    self._hover_rect = QRect(self._fg_rect)
                    self.update()
                return
            self._fg_hold = False
        pt = QCursor.pos()
        hwnd, rect = window_at(self._to_phys(pt))
        rect = self._phys_rect_to_local(rect) if not rect.isNull() else QRect()
        if self._mode == "selected":
            if rect != self._hover_rect:
                self._hover_rect = rect
                self.update()
            return
        if rect.isNull():
            rect = self._fg_rect          # 桌面上没有窗口时，用按热键时的活动窗口
        if rect != self._hover_rect:
            self._hover_rect = rect
            self.update()

    def _to_phys(self, logical_global: QPoint) -> QPoint:
        return QPoint(int(logical_global.x() * self._scale),
                      int(logical_global.y() * self._scale))

    # ------------------------------------------------------------ 鼠标
    def mousePressEvent(self, ev):
        if ev.button() == Qt.MouseButton.RightButton:
            self.cancel()
            return
        if ev.button() != Qt.MouseButton.LeftButton:
            return
        # 点到样式面板之外：先收起面板，再照常处理这一下
        if self._style_popup is not None and self._style_popup.isVisible():
            self.close_style_popup()
        pos = ev.position().toPoint()
        # 点到译文气泡之外：先收起气泡，再照常处理这一下
        if (self._bubble is not None and self._bubble.isVisible()
                and not self._bubble.geometry().contains(pos)):
            self.close_translate_bubble()

        if self._mode == "selected":
            # 正在用标注工具：在选区内拖动是画标注，不是移动选区
            if self._tool and self._sel.adjusted(-2, -2, 2, 2).contains(pos):
                self._start_anno(pos)
                return
            edge = self._hit_handle(pos)
            if edge:
                self._resize_edge = edge
                self._drag_start = pos
                self._sel_start = QRect(self._sel)
                return
            if self._sel.contains(pos):
                self._moving = True
                self._move_offset = pos - self._sel.topLeft()
                return
            # 选区外：重新开始框选（顺手退出标注模式）
            if self._tool:
                self.set_tool(self._tool)
            self._enter_press(pos)
            return

        self._enter_press(pos)

    def _enter_press(self, pos: QPoint):
        self._mode = "press"
        self._press = pos
        self._drag_start = pos
        self._snap_rect = self._hover_rect if not self._hover_rect.isNull() else QRect()
        if self._panel:
            self._panel.hide()
        self.update()

    def mouseMoveEvent(self, ev):
        self._move_to(ev.position().toPoint(), ev)
        self._sync_magnifier()

    def _move_to(self, pos: QPoint, ev):
        if self._fg_hold and (ev.globalPosition().toPoint()
                              - self._wake_pos).manhattanLength() > FG_HOLD_SLOP:
            self._fg_hold = False
        if self._draft is not None:
            self._move_anno(pos)
            return
        if self._moving:
            self._sel.moveTo(pos - self._move_offset)
            self._clamp_sel()
            self._place_panel()
            self.update()
            return
        if self._resize_edge:
            self._do_resize(pos)
            return
        if self._mode == "press":
            if (pos - self._press).manhattanLength() >= 3:
                self._mode = "drag"
                self._sel = QRect(self._press, pos).normalized()
            self.update()
            return
        if self._mode == "drag":
            p = self._snap(pos)
            self._sel = QRect(self._drag_start, p).normalized().intersected(self.rect())
            self.update()
            return
        self.update()      # hover 状态刷新十字线/放大镜

    def mouseReleaseEvent(self, ev):
        if ev.button() != Qt.MouseButton.LeftButton:
            return
        pos = ev.position().toPoint()

        if self._draft is not None:
            self._move_anno(pos)
            self._end_anno()
            return
        if self._moving:
            self._moving = False
            self._place_panel()
            return
        if self._resize_edge:
            self._resize_edge = ""
            self._place_panel()
            return

        if self._mode == "press":
            # 单击 = 选中当前高亮窗口
            target = self._hover_rect
            if target.isNull():
                target = self._fg_rect
            if target.isNull():
                self.cancel()
                return
            self._sel = QRect(target).intersected(self.rect())
            self._enter_selected()
            return

        if self._mode == "drag":
            self._sel = QRect(self._drag_start, self._snap(pos)).normalized().intersected(self.rect())
            if self._sel.width() < MIN_SIZE or self._sel.height() < MIN_SIZE:
                self._mode = "hover"
                self._sel = QRect()
                self.update()
                return
            self._enter_selected()

    def _enter_selected(self):
        self._mode = "selected"
        self._hover_rect = QRect()
        self.setCursor(Qt.CursorShape.ArrowCursor)
        self._place_panel()
        self.update()
        self._sync_magnifier()

    def _clamp_sel(self):
        r = self.rect()
        if self._sel.left() < r.left():
            self._sel.moveLeft(r.left())
        if self._sel.top() < r.top():
            self._sel.moveTop(r.top())
        if self._sel.right() > r.right():
            self._sel.moveRight(r.right())
        if self._sel.bottom() > r.bottom():
            self._sel.moveBottom(r.bottom())

    def _snap(self, pos: QPoint) -> QPoint:
        if not self.cfg.get("capture.snap", True):
            return pos
        x, y = pos.x(), pos.y()
        refs_x, refs_y = [], []
        for r in (self._snap_rect, self._fg_rect):
            if not r.isNull():
                refs_x += [r.left(), r.right()]
                refs_y += [r.top(), r.bottom()]
        refs_x += [self.rect().left(), self.rect().right()]
        refs_y += [self.rect().top(), self.rect().bottom()]
        for rx in refs_x:
            if abs(x - rx) <= SNAP_DIST:
                x = rx
                break
        for ry in refs_y:
            if abs(y - ry) <= SNAP_DIST:
                y = ry
                break
        return QPoint(x, y)

    # ------------------------------------------------------------ 控制点
    def _handles(self):
        s = self._sel
        if s.isNull():
            return {}
        cx = s.center().x()
        cy = s.center().y()
        return {
            "tl": QPoint(s.left(), s.top()), "tc": QPoint(cx, s.top()), "tr": QPoint(s.right(), s.top()),
            "ml": QPoint(s.left(), cy), "mr": QPoint(s.right(), cy),
            "bl": QPoint(s.left(), s.bottom()), "bc": QPoint(cx, s.bottom()), "br": QPoint(s.right(), s.bottom()),
        }

    def _hit_handle(self, pos: QPoint) -> str:
        for name, pt in self._handles().items():
            if abs(pos.x() - pt.x()) <= HANDLE_HIT and abs(pos.y() - pt.y()) <= HANDLE_HIT:
                return name
        return ""

    def _do_resize(self, pos: QPoint):
        r = QRect(self._sel_start)
        e = self._resize_edge
        if "l" in e:
            r.setLeft(min(pos.x(), r.right() - MIN_SIZE))
        if "r" in e:
            r.setRight(max(pos.x(), r.left() + MIN_SIZE))
        if "t" in e:
            r.setTop(min(pos.y(), r.bottom() - MIN_SIZE))
        if "b" in e:
            r.setBottom(max(pos.y(), r.top() + MIN_SIZE))
        self._sel = r.intersected(self.rect())
        self._place_panel()
        self.update()

    # ------------------------------------------------------------ 工具条
    def _place_panel(self):
        if not self._panel or self._sel.isNull():
            return
        self._panel.adjustSize()
        pw, ph = self._panel.width(), self._panel.height()
        gap = 10
        area = self._visible_area()
        sel = self._sel
        vis = sel.intersected(area)
        if vis.isNull() or vis.width() < pw // 2 or vis.height() < ph:
            vis = sel

        right = vis.right() - pw + 1
        left = vis.left() + 1
        margin = 8                                   # 贴屏幕边的最小留白
        outer = area.adjusted(margin, margin, -margin, -margin)
        cands = [
            # (需要落在外侧留白内?, x, y)
            (True, right, vis.bottom() + gap),                        # 选区下方（默认）
            (True, right, vis.top() - ph - gap),                       # 选区上方
            (False, vis.right() - pw - gap, vis.bottom() - ph - gap),  # 选区内部右下角
            (False, vis.right() - pw - gap, vis.top() + gap),          # 选区内部右上角
            (True, left, vis.bottom() + gap),                          # 下方右对齐放不下时靠左
        ]
        x = y = None
        for need_outer, cx, cy in cands:
            if need_outer:
                # 横向允许往回收，纵向不能将就（否则会浮在选区上方/下方很远的位置）
                fx = self._clamp_in(cx, pw, outer.left(), outer.right())
                fy = self._clamp_in(cy, ph, outer.top(), outer.bottom())
                if fy != cy:
                    continue
                x, y = fx, fy
                break
            r = QRect(int(cx), int(cy), pw, ph)
            if area.contains(r):
                x, y = cx, cy
                break
        if x is None:      # 选区比工具条还窄/屏幕太小：硬塞进可见区域
            x = self._clamp_in(right, pw, area.left() + 1, area.right())
            y = self._clamp_in(vis.bottom() + gap, ph, area.top() + 1, area.bottom())
        self._panel.move(int(x), int(y))
        self._panel.show()
        self._panel.raise_()
        self._panel.update_format_text()
        self._panel.update_style_dot()
        self._place_style_popup()
        self._place_bubble()
        mag = getattr(self, "_mag", None)
        if mag is not None:
            mag.raise_()      # 放大镜/色值气泡永远压在工具条上面

    def on_panel_action(self, key: str):
        if key == "cancel":
            self.cancel()
            return
        if key == "format":
            self.cycle_format()
            return
        if key == "style":
            self.toggle_style_popup()
            return
        if key == "undo":
            self.undo_anno()
            return
        if key == "clear_anno":
            self.clear_annos()
            return
        if key == "color":
            color = self._pixel_color(self._sel.center())
            self._push_recent(color)
            text = self.color_text(color)
            self.action.emit("copy_text:" + text, QImage(), QRect())
            return
        self.close_style_popup()
        self._commit_text()
        if key == "translate" and self.translate_mode() == "bubble":
            self.start_translate_bubble()
            return
        self.action.emit(key, self.result_image(), self.selection())

    # ------------------------------------------------------------ 气泡翻译
    def translate_mode(self) -> str:
        """翻译结果呈现方式：bubble=选区气泡（默认） | window=弹出结果窗口。"""
        return ("window" if str(self.cfg.get("translate.mode", "bubble")).lower() == "window"
                else "bubble")

    def _ensure_bubble(self) -> TranslateBubble:
        if self._bubble is None:
            self._bubble = TranslateBubble(self)
        return self._bubble

    def start_translate_bubble(self):
        """工具条 / T 键：把「气泡翻译」请求交给主程序（由它驱动 OCR + 翻译）。"""
        self.action.emit("translate_bubble", self.result_image(), self.selection())

    def begin_translate_bubble(self) -> int:
        """立刻显示「识别中」气泡，返回本次任务号。"""
        self._bubble_job += 1
        token = self._bubble_job
        self._bubble_moved = False      # 新的一次翻译：气泡回到默认位置
        b = self._ensure_bubble()
        b.begin_loading("正在识别文字…")
        b.show()
        b.raise_()
        self._place_bubble()
        if self._panel is not None and self._panel.isVisible():
            self._panel.raise_()
        self._sync_magnifier()      # 气泡显示期间收起放大镜
        return token

    def bubble_job_current(self, token: int) -> bool:
        """后台回调回来时判断：这次气泡翻译还是不是「当前这一次」。"""
        return (not self._closed and token == self._bubble_job
                and self._bubble is not None and self._bubble.isVisible())

    def bubble_set_stage(self, token: int, stage: str):
        if not self.bubble_job_current(token):
            return
        self._bubble.set_stage(stage)
        self._place_bubble()
        self._raise_bubble_stack()

    def bubble_set_result(self, token: int, source: str, translated: str, provider: str = ""):
        if not self.bubble_job_current(token):
            return
        self._bubble.set_result(source, translated, provider)
        self._place_bubble()
        self._raise_bubble_stack()

    def bubble_set_error(self, token: int, msg: str):
        if not self.bubble_job_current(token):
            return
        self._bubble.set_error(msg)
        self._place_bubble()
        self._raise_bubble_stack()

    def _raise_bubble_stack(self):
        b = self._bubble
        if b is None or not b.isVisible():
            return
        b.raise_()
        if (self._panel is not None and self._panel.isVisible()
                and b.geometry().intersects(self._panel.geometry())):
            self._panel.raise_()

    def close_translate_bubble(self):
        """关掉气泡，回到普通选区（冻结画面和工具条都还在）。"""
        if self._bubble is None or not self._bubble.isVisible():
            return
        self._bubble_job += 1      # 让还在路上的识别/翻译回调失效
        self._bubble.hide()
        self.update()
        self._sync_magnifier()

    def open_bubble_in_window(self):
        """气泡里的「窗口」：把原文 + 已有译文交给结果窗口，不再重复请求翻译。"""
        b = self._bubble
        if b is None or not b.isVisible() or not b.has_translation():
            return
        image, rect = self.result_image(), self.selection()
        source, translated, provider = b.source_text(), b.translation_text(), b.provider()
        self.close_translate_bubble()
        self.open_window.emit(image, rect, source, translated, provider)

    # ---- 气泡拖动：用户按住标题栏挪位置（对照原文用），位置夹在可见区域内
    def drag_bubble_to(self, top_left: QPoint):
        b = self._bubble
        if b is None or not b.isVisible():
            return
        outer = self._visible_area().intersected(self.rect()).adjusted(8, 8, -8, -8)
        if outer.width() < b.width() or outer.height() < b.height():
            outer = self._visible_area().intersected(self.rect())
        x = self._clamp_in(top_left.x(), b.width(), outer.left(), outer.right())
        y = self._clamp_in(top_left.y(), b.height(), outer.top(), outer.bottom())
        self._bubble_moved = True
        if b.x() != int(x) or b.y() != int(y):
            b.move(int(x), int(y))

    def finish_bubble_drag(self):
        if self._bubble is not None and self._bubble.isVisible():
            self._bubble_moved = True
            self._raise_bubble_stack()

    def reset_bubble_position(self):
        """双击气泡标题栏：回到自动摆放的默认位置。"""
        self._bubble_moved = False
        self._place_bubble()

    def _place_bubble(self):
        """把译文气泡摆进选区里；贴边、选区太小、工具条挡路时自动让位。

        如果用户手动拖过气泡（_bubble_moved），保持用户放的位置，只做边界夹取。
        """
        b = self._bubble
        if b is None or not b.isVisible() or self._sel.isNull():
            return
        # 可见区域既要落在真实屏幕上，也不能超出覆盖层自己（否则画出控件边界就看不见了）
        area = self._visible_area().intersected(self.rect())
        outer = area.adjusted(8, 8, -8, -8)
        if outer.width() < 160 or outer.height() < 100:
            outer = area
        sel = self._sel
        max_w = max(220, min(700, outer.width()))
        w = min(max_w, max(300, min(700, sel.width() - 16)))
        pref = b.preferred_height(w)
        # 高度：内容多高就多高（至少 96，能装下标题行 + 一行正文），上限先尽量装在选区里，
        # 最多 560；选区太矮时允许略超出选区，但不超出屏幕
        sel_room_h = max(96, sel.height() - 16)
        max_h = max(96, min(560, outer.height(), sel_room_h))
        h = max(96, min(pref, max_h))
        if self._bubble_moved and b.width() > 0:
            # 保留用户拖到的位置；尺寸随内容变化时以左上角为锚点，超出屏幕再夹回来
            x = self._clamp_in(b.x(), w, outer.left(), outer.right())
            y = self._clamp_in(b.y(), h, outer.top(), outer.bottom())
            rect = QRect(int(x), int(y), int(w), int(h))
        else:
            x = sel.left() + 8 if w <= sel.width() - 16 else sel.center().x() - w // 2
            y = sel.top() + 8 if h <= sel.height() - 16 else sel.center().y() - h // 2
            x = self._clamp_in(x, w, outer.left(), outer.right())
            y = self._clamp_in(y, h, outer.top(), outer.bottom())
            rect = QRect(int(x), int(y), int(w), int(h))
            # 避开工具条：先上下挪，不行再左右挪；都不行就重叠（随后把工具条提到上面，保证按钮能点）
            if self._panel is not None and self._panel.isVisible():
                pg = self._panel.geometry()
                if rect.intersects(pg):
                    settled = False
                    for cy in (pg.top() - h - 8, pg.bottom() + 8):
                        cand = QRect(rect.x(), int(cy), rect.width(), rect.height())
                        if outer.contains(cand):
                            rect = cand
                            settled = True
                            break
                    if not settled:
                        for cx in (pg.left() - w - 8, pg.right() + 8):
                            cand = QRect(int(cx), rect.y(), rect.width(), rect.height())
                            if outer.contains(cand):
                                rect = cand
                                break
            rect.moveLeft(int(self._clamp_in(rect.x(), w, outer.left(), outer.right())))
            rect.moveTop(int(self._clamp_in(rect.y(), h, outer.top(), outer.bottom())))
        if b.geometry() != rect:
            b.setGeometry(rect)
        b.raise_()
        if (self._panel is not None and self._panel.isVisible()
                and rect.intersects(self._panel.geometry())):
            self._panel.raise_()

    # ------------------------------------------------------------ 键盘
    def keyPressEvent(self, ev):
        k = ev.key()
        mod = ev.modifiers()
        if k == Qt.Key.Key_Escape:
            if self._text_edit:
                self._text_edit.clear()
                self._commit_text()
            elif self._style_popup is not None and self._style_popup.isVisible():
                self.close_style_popup()
            elif self._bubble is not None and self._bubble.isVisible():
                self.close_translate_bubble()
            elif self._tool:
                self.set_tool(self._tool)      # 先退出标注模式
            else:
                self.cancel()
        elif k == Qt.Key.Key_Z and mod & Qt.KeyboardModifier.ControlModifier:
            self.undo_anno()
        elif k in (Qt.Key.Key_Delete, Qt.Key.Key_Backspace):
            self.clear_annos()
        elif k in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
            if self._text_edit is None:
                self.on_panel_action("copy")
        elif k == Qt.Key.Key_C and mod & Qt.KeyboardModifier.ControlModifier:
            if (self._bubble is not None and self._bubble.isVisible()
                    and self._bubble.has_translation()):
                self._bubble.copy_translation()
            else:
                self.on_panel_action("copy")
        elif k == Qt.Key.Key_S and mod & Qt.KeyboardModifier.ControlModifier:
            self.on_panel_action("save")
        elif k == Qt.Key.Key_C and not mod:
            color = self._pixel_color(self.local_cursor())
            self._push_recent(color)
            self.action.emit("copy_text:" + self.color_text(color), QImage(), QRect())
        elif k == Qt.Key.Key_F and not mod:
            self.cycle_format()
        elif k == Qt.Key.Key_S and not mod:
            self.toggle_style_popup()
        elif k == Qt.Key.Key_T and not mod:
            self.on_panel_action("translate")
        elif not mod:
            accel = {acc: name for name, _l, acc, _t in TOOL_DEFS}
            name = accel.get(chr(k).upper()) if 32 <= k < 127 else None
            if name:
                self.set_tool(name)
            else:
                super().keyPressEvent(ev)
        else:
            super().keyPressEvent(ev)

    def local_cursor(self) -> QPoint:
        return self.mapFromGlobal(QCursor.pos())

    def cancel(self):
        if self._closed:
            return
        self._closed = True
        self._tick.stop()
        self._bubble_job += 1
        if self._bubble is not None:
            self._bubble.hide()
        self.close_style_popup()
        if self._style_save.isActive():
            self._style_save.stop()
            self._flush_style()
        self.hide()
        self.action.emit("cancel", QImage(), QRect())

    # ------------------------------------------------------------ 绘制
    def paintEvent(self, _ev):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        p.drawImage(self.rect(), self._dimmed)

        # 窗口高亮（hover 状态）
        if self._mode != "selected" and not self._hover_rect.isNull():
            self._bright(p, self._hover_rect)
            p.setPen(QPen(QColor(ACCENT), 1, Qt.PenStyle.DashLine))
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawRect(self._hover_rect.adjusted(0, 0, -1, -1))
            self._size_badge(p, self._hover_rect)

        # 选区
        if not self._sel.isNull() and self._mode in ("drag", "selected"):
            self._bright(p, self._sel)
            p.setPen(QPen(QColor(ACCENT), 2))
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawRect(QRectF(self._sel).adjusted(-0.5, -0.5, 0.5, 0.5))
            self._size_badge(p, self._sel)

            # 标注画在选区里面，超出部分裁掉
            if self._annos or self._draft:
                p.save()
                p.setClipRect(self._sel)
                for a in self._annos:
                    self._draw_anno(p, a)
                if self._draft:
                    self._draw_anno(p, self._draft)
                p.restore()

            if self._mode == "selected":
                self._draw_handles(p)

        # 提示
        if self._mode in ("hover", "press"):
            self._hint(p)
        if self._mode == "drag":
            self._crosshair(p, self.local_cursor())
        p.end()

    def _sync_magnifier(self):
        """放大镜是独立子控件，位置/内容跟着鼠标走（这样才不会被工具条挡住）。"""
        if self._mag is None:
            return
        self._mag.sync(self.local_cursor())

    def _bright(self, p: QPainter, rect: QRect):
        src = QRect(int(rect.x() * self._scale), int(rect.y() * self._scale),
                    max(1, int(rect.width() * self._scale)),
                    max(1, int(rect.height() * self._scale)))
        p.drawImage(rect, self._img, src)

    def _draw_handles(self, p: QPainter):
        p.setPen(QPen(QColor(ACCENT), 1))
        p.setBrush(QColor("#FFFFFF"))
        for pt in self._handles().values():
            p.drawRect(pt.x() - HANDLE // 2, pt.y() - HANDLE // 2, HANDLE, HANDLE)

    def _crosshair(self, p: QPainter, pos: QPoint):
        p.setPen(QPen(QColor(255, 255, 255, 90), 1, Qt.PenStyle.DashLine))
        p.drawLine(0, pos.y(), self.width(), pos.y())
        p.drawLine(pos.x(), 0, pos.x(), self.height())

    def _size_badge(self, p: QPainter, rect: QRect):
        w = int(round(rect.width() * self._scale))
        h = int(round(rect.height() * self._scale))
        text = f"{w} × {h}"
        p.setFont(QFont(FONT_FAMILY, 9, QFont.Weight.DemiBold))
        fm = p.fontMetrics()
        tw, th = fm.horizontalAdvance(text) + 20, fm.height() + 9
        x = rect.left()
        y = rect.top() - th - 7
        if y < 4:
            y = rect.top() + 7
        if x + tw > self.width() - 4:
            x = self.width() - tw - 4
        r = QRectF(x, y, tw, th)
        path = QPainterPath()
        path.addRoundedRect(r, 5, 5)
        p.fillPath(path, QColor(18, 20, 25, 235))
        p.setPen(QPen(QColor(255, 255, 255, 26), 1))
        p.drawPath(path)
        p.setPen(QColor(TEXT))
        p.drawText(r, Qt.AlignmentFlag.AlignCenter, text)

    def _hint(self, p: QPainter):
        text = "拖动框选　·　单击选中整个窗口　·　右键 / Esc 取消"
        p.setFont(QFont(FONT_FAMILY, 10))
        fm = p.fontMetrics()
        tw = fm.horizontalAdvance(text) + 28
        th = fm.height() + 14
        # 居中显示在"鼠标所在那块屏幕"上（多屏时不会被丢到画面中间）
        area = self._screen_rect()
        cx = area.center().x()
        x = max(area.left() + 8, min(area.right() - tw - 8, cx - tw / 2))
        r = QRectF(x, area.top() + 26, tw, th)
        path = QPainterPath()
        path.addRoundedRect(r, 8, 8)
        p.fillPath(path, QColor(18, 20, 25, 232))
        p.setPen(QPen(QColor(255, 255, 255, 30), 1))
        p.drawPath(path)
        p.setPen(QColor(TEXT))
        p.drawText(r, Qt.AlignmentFlag.AlignCenter, text)

    def _screen_rect(self) -> QRect:
        """鼠标所在屏幕在本控件里的矩形；找不到就用整个控件。"""
        try:
            scr = QGuiApplication.screenAt(QCursor.pos())
            if scr is not None:
                r = self._to_local(scr.geometry())
                if not r.isNull():
                    return r
        except Exception:
            pass
        return self.rect()

    def closeEvent(self, ev):
        self._tick.stop()
        self._bubble_job += 1
        if self._bubble is not None:
            self._bubble.hide()
        super().closeEvent(ev)
