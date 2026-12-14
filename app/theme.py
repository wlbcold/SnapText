"""统一配色、字体与控件样式。"""
from PySide6.QtCore import Qt, QRectF
from PySide6.QtGui import QColor, QIcon, QPainter, QPen, QPixmap, QFont

ACCENT = "#4C8DFF"
ACCENT_HI = "#6BA4FF"
BG = "#1B1D22"
PANEL = "#24272E"
PANEL_HI = "#2C3038"
BORDER = "#33373F"
TEXT = "#E8EAEE"
SUB = "#9BA3AF"
OK = "#3ECF8E"
WARN = "#F5A524"
ERR = "#F2555A"

FONT_FAMILY = "Microsoft YaHei UI"


def ui_font(size=9, weight=QFont.Weight.Normal):
    f = QFont(FONT_FAMILY, size)
    f.setWeight(weight)
    return f


# ---------------------------------------------------------------- 工具条配色
PANEL_DEFAULT = "#1A1D23"


def _luminance(c: QColor) -> float:
    """感知亮度（0~255），用来决定上面配深色字还是浅色字。"""
    return 0.299 * c.red() + 0.587 * c.green() + 0.114 * c.blue()


def _rel_luma(c: QColor) -> float:
    """WCAG 相对亮度，算对比度用（比上面的平均亮度准，尤其对饱和色）。"""
    def f(v: int) -> float:
        v = v / 255.0
        return v / 12.92 if v <= 0.03928 else ((v + 0.055) / 1.055) ** 2.4

    return 0.2126 * f(c.red()) + 0.7152 * f(c.green()) + 0.0722 * f(c.blue())


def contrast(a: QColor, b: QColor) -> float:
    """两个颜色的对比度（1~21），值越大越清楚。"""
    la, lb = _rel_luma(a), _rel_luma(b)
    hi, lo = max(la, lb), min(la, lb)
    return (hi + 0.05) / (lo + 0.05)


def _mix(a: QColor, b: QColor, t: float) -> QColor:
    """a 往 b 靠 t（0~1）。"""
    t = max(0.0, min(1.0, t))
    return QColor(int(a.red() + (b.red() - a.red()) * t),
                  int(a.green() + (b.green() - a.green()) * t),
                  int(a.blue() + (b.blue() - a.blue()) * t))


def panel_palette(bg_hex: str = PANEL_DEFAULT, alpha_pct: int = 96) -> dict:
    """按背景色推一整套工具条配色：文字、次要文字、强调色、悬停色、描边。

    用对比度挑字色，而不是简单地看亮不亮 —— 饱和的中间色（比如亮蓝）上
    白字最清楚，但按"亮度阈值"会误判成浅底配灰字，看起来糊成一片。
    """
    bg = QColor(bg_hex if QColor(bg_hex).isValid() else PANEL_DEFAULT)
    alpha = int(max(0.55, min(1.0, alpha_pct / 100.0)) * 255)

    light_fg = QColor(TEXT)          # #E8EAEE
    dark_fg = QColor("#15181D")
    fg = light_fg if contrast(light_fg, bg) >= contrast(dark_fg, bg) else dark_fg
    light_bg = fg is dark_fg or fg == dark_fg

    accent = QColor(ACCENT)
    if contrast(accent, bg) < 2.8:
        accent = QColor("#0A4FB5") if light_bg else QColor("#FFFFFF")

    return {
        "bg": QColor(bg.red(), bg.green(), bg.blue(), alpha),
        "text": fg,
        "sub": _mix(fg, bg, 0.34),
        "accent": accent,
        "hover": QColor(0, 0, 0, 26) if light_bg else QColor(255, 255, 255, 34),
        "hover_text": fg,
        "border": QColor(0, 0, 0, 60) if light_bg else QColor(255, 255, 255, 48),
        "sep": QColor(0, 0, 0, 70) if light_bg else QColor(255, 255, 255, 58),
        "active_bg": QColor(accent.red(), accent.green(), accent.blue(), 58),
        "active_text": accent,
    }


def css_rgb(c: QColor) -> str:
    if c.alpha() >= 255:
        return f"rgb({c.red()},{c.green()},{c.blue()})"
    return f"rgba({c.red()},{c.green()},{c.blue()},{c.alpha() / 255:.3f})"


STYLE = f"""
* {{ font-family: "{FONT_FAMILY}", "Segoe UI", sans-serif; }}
QWidget {{ color: {TEXT}; font-size: 13px; }}
QLabel {{ color: {TEXT}; background: transparent; }}
QCheckBox, QRadioButton {{ color: {TEXT}; spacing: 8px; }}
QGroupBox {{ color: {TEXT}; }}
QDialog, QMainWindow {{ background: {BG}; }}
QScrollArea {{ background: transparent; border: none; }}
QScrollArea > QWidget > QWidget {{ background: transparent; }}
QScrollArea > QWidget > QScrollBar {{ background: transparent; }}
QMenu {{ background: {PANEL}; border: 1px solid {BORDER}; border-radius: 8px; padding: 6px; }}
QMenu::item {{ padding: 7px 26px 7px 18px; border-radius: 5px; color: {TEXT}; }}
QMenu::item:selected {{ background: {ACCENT}; color: white; }}
QMenu::separator {{ height: 1px; background: {BORDER}; margin: 5px 10px; }}
QToolTip {{ background: {PANEL}; color: {TEXT}; border: 1px solid {BORDER}; padding: 5px 8px; }}
QGroupBox {{ border: 1px solid {BORDER}; border-radius: 8px; margin-top: 16px;
             padding: 14px 12px 12px 12px; font-weight: 600; }}
QGroupBox::title {{ subcontrol-origin: margin; left: 12px; padding: 0 4px; color: #C3C9D3; }}
QPushButton {{ background: {PANEL}; border: 1px solid {BORDER}; border-radius: 6px;
               padding: 6px 14px; color: {TEXT}; }}
QPushButton:hover {{ background: {PANEL_HI}; border-color: #454B55; }}
QPushButton:pressed {{ background: #2A2E36; }}
QPushButton:disabled {{ color: #6A7079; background: #202329; }}
QPushButton#primary {{ background: {ACCENT}; border: none; color: white; font-weight: 600; }}
QPushButton#primary:hover {{ background: {ACCENT_HI}; }}
QLineEdit, QComboBox, QSpinBox, QTextEdit, QPlainTextEdit, QListWidget {{
    background: #14161A; border: 1px solid {BORDER}; border-radius: 6px; padding: 6px 8px;
    selection-background-color: {ACCENT}; selection-color: white; }}
QLineEdit:focus, QComboBox:focus, QTextEdit:focus, QPlainTextEdit:focus {{ border-color: {ACCENT}; }}
QComboBox::drop-down {{ border: none; width: 22px; }}
QComboBox QAbstractItemView {{ background: {PANEL}; border: 1px solid {BORDER};
    selection-background-color: {ACCENT}; outline: none; }}
QCheckBox {{ spacing: 8px; }}
QLabel#hint {{ color: {SUB}; font-size: 12px; font-weight: normal; }}
QLabel#section {{ color: {SUB}; font-size: 12px; }}
QTabWidget::pane {{ border: 1px solid {BORDER}; border-radius: 6px; top: -1px; }}
QTabBar::tab {{ padding: 7px 18px; background: transparent;
    border-bottom: 2px solid transparent; color: {SUB}; }}
QTabBar::tab:selected {{ color: {TEXT}; border-bottom: 2px solid {ACCENT}; }}
QTabBar::tab:hover {{ color: {TEXT}; }}
QScrollBar:vertical {{ background: transparent; width: 10px; margin: 2px; }}
QScrollBar::handle:vertical {{ background: #3A3F48; border-radius: 5px; min-height: 24px; }}
QScrollBar::handle:vertical:hover {{ background: #4A505A; }}
QScrollBar::add-line, QScrollBar::sub-line {{ height: 0; width: 0; }}
QScrollBar:horizontal {{ background: transparent; height: 10px; margin: 2px; }}
QScrollBar::handle:horizontal {{ background: #3A3F48; border-radius: 5px; min-width: 24px; }}
"""


def app_icon() -> QIcon:
    """程序图标：深色圆角方块 + 取景框。"""
    pm = QPixmap(128, 128)
    pm.fill(Qt.GlobalColor.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(QColor("#22262D"))
    p.drawRoundedRect(QRectF(2, 2, 124, 124), 28, 28)
    p.setBrush(QColor(ACCENT))
    p.drawRoundedRect(QRectF(2, 2, 124, 124), 28, 28)
    pen = QPen(QColor("#FFFFFF"), 8)
    pen.setCapStyle(Qt.PenCapStyle.RoundCap)
    pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
    p.setPen(pen)
    p.setBrush(Qt.BrushStyle.NoBrush)
    # 取景框四角
    pts = [
        (44, 34, 34, 34, 34, 54), (84, 34, 94, 34, 94, 54),
        (44, 94, 34, 94, 34, 74), (84, 94, 94, 94, 94, 74),
    ]
    for x1, y1, x2, y2, x3, y3 in pts:
        p.drawLine(x1, y1, x2, y2)
        p.drawLine(x2, y2, x3, y3)
    p.end()
    return QIcon(pm)


def enable_dark_titlebar(widget):
    """把 Windows 原生标题栏改成深色（Win10 1809+ / Win11）。"""
    import ctypes

    try:
        hwnd = int(widget.winId())
        value = ctypes.c_int(1)
        for attr in (20, 19):  # DWMWA_USE_IMMERSIVE_DARK_MODE, 旧版本号
            if ctypes.windll.dwmapi.DwmSetWindowAttribute(
                hwnd, attr, ctypes.byref(value), ctypes.sizeof(value)
            ) == 0:
                break
    except Exception:
        pass
