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
