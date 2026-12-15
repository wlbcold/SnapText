"""设置窗口（快捷键 / 框选 / 取色 / 识别 / 翻译 / 插件）。"""
import copy
import logging

from PySide6.QtCore import Qt, QUrl, Signal
from PySide6.QtGui import QColor, QDesktopServices, QFont, QKeyEvent, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import (
    QCheckBox, QColorDialog, QComboBox, QDialog, QFileDialog, QFormLayout, QGroupBox,
    QHBoxLayout, QLabel, QLineEdit, QListWidget, QPushButton, QScrollArea,
    QSlider, QVBoxLayout, QWidget,
)

from . import autostart
from .hotkey import (
    MOD_ALT, MOD_CONTROL, MOD_SHIFT, MOD_WIN, hotkey_available, mods_to_text, vk_name,
)
from .ocr import available_languages
from .paths import data_dir, plugins_dir
from .theme import (
    ACCENT, OK, PANEL_DEFAULT, SUB, WARN, css_rgb, enable_dark_titlebar, panel_palette,
)

log = logging.getLogger("snaptext")

PROVIDERS = [
    ("auto", "自动（依次尝试）"),
    ("llm", "大模型 API（推荐，需自备 Key）"),
    ("baidu", "百度翻译（需 appid/key）"),
    ("google", "Google 免费接口"),
    ("mymemory", "MyMemory 免费接口（备用）"),
]
TARGETS = [
    ("smart", "智能：中文→英文，其它→中文"),
    ("zh-CN", "简体中文"),
    ("en", "英语"),
    ("ja", "日语"),
    ("ko", "韩语"),
]
TRANSLATE_MODES = [
    ("bubble", "选区气泡（在选中框里直接显示译文）"),
    ("window", "弹出结果窗口（原文/译文对照，可编辑保存）"),
]
FORMATS = [("hex", "HEX · #1A2B3C"), ("rgb", "RGB · rgb(26, 43, 60)"), ("hsl", "HSL")]

# 这些虚拟键本身就是修饰键，不能当"主键"
MOD_VKS = {0x10, 0x11, 0x12, 0x5B, 0x5C, 0xA0, 0xA1, 0xA2, 0xA3, 0xA4, 0xA5}


def _hk_combo(hk: dict) -> tuple:
    """配置里的 hotkey 字典 -> (mods, vk)，用来判断"是不是本程序自己占着"。"""
    hk = hk or {}
    mods = 0
    if hk.get("ctrl"):
        mods |= MOD_CONTROL
    if hk.get("alt"):
        mods |= MOD_ALT
    if hk.get("shift"):
        mods |= MOD_SHIFT
    if hk.get("win"):
        mods |= MOD_WIN
    return mods, int(hk.get("vk") or 0)


class HotkeyEdit(QWidget):
    """组合键录入：修饰键用勾选，主键点一下再按（Windows 键单独勾选更可靠）。"""

    changed = Signal()

    def __init__(self, hk: dict, own=()):
        super().__init__()
        hk = hk or {}
        self._vk = int(hk.get("vk") or 65)
        self._recording = False
        self._own = set(own)        # 本程序已经占着的组合（别报"被别人占用"）

        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(6)

        row = QHBoxLayout()
        row.setSpacing(10)
        self.cb_ctrl = QCheckBox("Ctrl")
        self.cb_alt = QCheckBox("Alt")
        self.cb_shift = QCheckBox("Shift")
        self.cb_win = QCheckBox("Win")
        self.cb_ctrl.setChecked(bool(hk.get("ctrl", True)))
        self.cb_alt.setChecked(bool(hk.get("alt", True)))
        self.cb_shift.setChecked(bool(hk.get("shift", False)))
        self.cb_win.setChecked(bool(hk.get("win", False)))
        for cb in (self.cb_ctrl, self.cb_alt, self.cb_shift, self.cb_win):
            cb.toggled.connect(self._refresh)
            row.addWidget(cb)
        row.addSpacing(8)
        self.key_btn = QPushButton()
        self.key_btn.setMinimumWidth(120)
        self.key_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.key_btn.setToolTip("点一下，然后按下你要用的主键（例如 A、F1、空格）")
        self.key_btn.clicked.connect(self.start_record)
        row.addWidget(self.key_btn)
        row.addStretch(1)
        lay.addLayout(row)

        self.status = QLabel()
        self.status.setWordWrap(True)
        self.status.setObjectName("hint")
        lay.addWidget(self.status)

        self._refresh()

    # ---- 主键录制 ----
    def start_record(self):
        self._recording = True
        self.key_btn.setText("请按主键…")
        self.key_btn.setFocus()

    def keyPressEvent(self, ev: QKeyEvent):
        if not self._recording:
            super().keyPressEvent(ev)
            return
        if ev.key() == Qt.Key.Key_Escape:
            self._recording = False
            self._refresh()
            return
        vk = ev.nativeVirtualKey()
        if not vk or vk in MOD_VKS:
            return          # 只按了修饰键，继续等主键
        self._vk = vk
        self._recording = False
        self._refresh()
        self.changed.emit()

    def focusOutEvent(self, ev):
        if self._recording:
            self._recording = False
            self._refresh()
        super().focusOutEvent(ev)

    # ---- 取值 ----
    def set_value(self, hk: dict):
        hk = hk or {}
        self._vk = int(hk.get("vk") or 65)
        for cb, key, default in ((self.cb_ctrl, "ctrl", True), (self.cb_alt, "alt", True),
                                 (self.cb_shift, "shift", False), (self.cb_win, "win", False)):
            cb.blockSignals(True)
            cb.setChecked(bool(hk.get(key, default)))
            cb.blockSignals(False)
        self._recording = False
        self._refresh()

    def mods(self) -> int:
        m = 0
        if self.cb_ctrl.isChecked():
            m |= MOD_CONTROL
        if self.cb_alt.isChecked():
            m |= MOD_ALT
        if self.cb_shift.isChecked():
            m |= MOD_SHIFT
        if self.cb_win.isChecked():
            m |= MOD_WIN
        return m

    def value(self) -> dict:
        return {
            "ctrl": self.cb_ctrl.isChecked(), "alt": self.cb_alt.isChecked(),
            "shift": self.cb_shift.isChecked(), "win": self.cb_win.isChecked(),
            "vk": self._vk,
        }

    def label(self) -> str:
        return mods_to_text(self.mods(), self._vk)

    def _refresh(self):
        self.key_btn.setText(vk_name(self._vk))
        mods, vk = self.mods(), self._vk
        if not mods:
            self.status.setText("⚠ 至少勾选一个修饰键（Ctrl / Alt / Shift / Win）")
            self.status.setStyleSheet(f"color:{WARN}; font-size:12px;")
            return
        if (mods, vk) in self._own:
            self.status.setText(f"当前组合：{mods_to_text(mods, vk)}　✔ 正在使用这个组合")
            self.status.setStyleSheet(f"color:{OK}; font-size:12px;")
        elif hotkey_available(mods, vk):
            self.status.setText(f"当前组合：{mods_to_text(mods, vk)}　✔ 可用")
            self.status.setStyleSheet(f"color:{OK}; font-size:12px;")
        else:
            self.status.setText(f"当前组合：{mods_to_text(mods, vk)}　✘ 已被其它程序占用，请换一个")
            self.status.setStyleSheet(f"color:{WARN}; font-size:12px;")

    def is_valid(self) -> bool:
        return bool(self.mods()) and bool(self._vk)


class _PanelPreview(QWidget):
    """设置里的迷你工具条预览：跟着背景色 / 不透明度实时变。"""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.set_palette_colors(PANEL_DEFAULT, 96)

    def set_palette_colors(self, bg: str, alpha: int):
        self.pal = panel_palette(bg, alpha)
        self.update()

    def paintEvent(self, _ev):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        r = self.rect().adjusted(0, 2, 0, -2)
        path = QPainterPath()
        path.addRoundedRect(r, 8, 8)
        p.fillPath(path, self.pal["bg"])
        p.setPen(QPen(self.pal["border"], 1))
        p.drawPath(path)

        p.setFont(QFont("Microsoft YaHei UI", 9))
        fm = p.fontMetrics()
        x = r.left() + 12
        for text, key in (("箭头", "sub"), ("矩形", "sub"), ("文字", "sub")):
            p.setPen(self.pal[key])
            p.drawText(x, r.top() + 21, text)
            x += fm.horizontalAdvance(text) + 16
        x += 6
        for text, key in (("复制图片", "accent"), ("提取文字", "accent"), ("保存", "text")):
            p.setPen(self.pal[key])
            p.drawText(x, r.top() + 21, text)
            x += fm.horizontalAdvance(text) + 18
        p.end()


class SettingsDialog(QDialog):
    def __init__(self, app):
        super().__init__(None)
        self.app = app
        self.cfg = app.cfg
        self.setWindowTitle("SnapText 设置")
        self.setMinimumSize(640, 700)
        self.resize(680, 780)
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self._build()
        self._load()

    # ------------------------------------------------------------ 构建
    def _build(self):
        root = QVBoxLayout(self)
        root.setContentsMargins(14, 14, 14, 14)
        root.setSpacing(10)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QScrollArea.Shape.NoFrame)
        inner = QWidget()
        scroll.setWidget(inner)
        lay = QVBoxLayout(inner)
        lay.setContentsMargins(2, 2, 10, 2)
        lay.setSpacing(12)

        # 1 快捷键
        g1 = QGroupBox("1. 快捷键")
        f1 = QFormLayout(g1)
        own = set()
        if getattr(self.app, "_hotkey_ok", False):
            own.add(_hk_combo(self.cfg.get("hotkey")))
        if getattr(self.app, "_repeat_ok", False):
            own.add(_hk_combo(self.cfg.get("hotkey_repeat")))
        self.hotkey_edit = HotkeyEdit(self.cfg.get("hotkey") or {}, own)
        self.repeat_edit = HotkeyEdit(self.cfg.get("hotkey_repeat") or {}, own)
        f1.addRow("唤起框选：", self.hotkey_edit)
        f1.addRow("按上次区域重截：", self.repeat_edit)
        hint1 = QLabel("按下唤起键 -> 画面定格 -> 拖动鼠标框选，或单击直接选中整个窗口。\n"
                       "「上次区域重截」会把手上次框的位置预先选好，确认或微调后点动作即可。\n"
                       "程序不拦截任何鼠标事件，绝不会出现鼠标卡住的情况。")
        hint1.setObjectName("hint")
        hint1.setWordWrap(True)
        f1.addRow("", hint1)
        lay.addWidget(g1)

        # 2 框选行为
        g2 = QGroupBox("2. 框选行为")
        f2 = QFormLayout(g2)
        self.cb_detect = QCheckBox("唤出时自动选中当前窗口，鼠标移动后跟随鼠标所在的窗口（推荐）")
        self.cb_snap = QCheckBox("拖动时选区边缘吸附到窗口边界")
        self.cb_mag = QCheckBox("显示放大镜与颜色值")
        f2.addRow("", self.cb_detect)
        f2.addRow("", self.cb_snap)
        f2.addRow("", self.cb_mag)

        dim_row = QHBoxLayout()
        self.dim_slider = QSlider(Qt.Orientation.Horizontal)
        self.dim_slider.setRange(0, 220)
        self.dim_slider.setMinimumWidth(200)
        self.dim_label = QLabel()
        self.dim_label.setObjectName("hint")
        self.dim_slider.valueChanged.connect(
            lambda v: self.dim_label.setText(f"{v}（0 = 不压暗，220 = 最暗）"))
        dim_row.addWidget(self.dim_slider, 1)
        dim_row.addWidget(self.dim_label)
        holder = QWidget()
        holder.setLayout(dim_row)
        dim_row.setContentsMargins(0, 0, 0, 0)
        f2.addRow("选区外压暗：", holder)
        lay.addWidget(g2)

        # 3 取色
        g3 = QGroupBox("3. 取色")
        f3 = QFormLayout(g3)
        self.format_combo = QComboBox()
        for k, text in FORMATS:
            self.format_combo.addItem(text, k)
        f3.addRow("颜色表达：", self.format_combo)
        note3 = QLabel("框选界面里按 C 复制鼠标处颜色，按 F 循环切换格式；"
                       "工具条「取色」按钮复制选区中心颜色。")
        note3.setObjectName("hint")
        note3.setWordWrap(True)
        f3.addRow("", note3)
        lay.addWidget(g3)

        # 4 标注
        g4a = QGroupBox("4. 标注样式")
        f4a = QFormLayout(g4a)
        self.anno_color = QColor(self.cfg.get("annotate.color", "#FF3B30"))
        if not self.anno_color.isValid():
            self.anno_color = QColor("#FF3B30")
        self.anno_color_btn = QPushButton()
        self.anno_color_btn.setFixedWidth(160)
        self.anno_color_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.anno_color_btn.setToolTip("点一下换颜色")
        self.anno_color_btn.clicked.connect(self._pick_anno_color)
        self._paint_color_btn()
        holder_c = QWidget()
        rowc = QHBoxLayout(holder_c)
        rowc.setContentsMargins(0, 0, 0, 0)
        rowc.addWidget(self.anno_color_btn)
        rowc.addStretch(1)
        f4a.addRow("颜色：", holder_c)
        self.anno_width_slider, self.anno_width_label = self._anno_slider(
            f4a, "线宽：", 1, 12, self.cfg.get("annotate.width", 3), " px")
        self.anno_text_slider, self.anno_text_label = self._anno_slider(
            f4a, "文字字号：", 12, 48, self.cfg.get("annotate.text_size", 18), " px")
        self.anno_mosaic_slider, self.anno_mosaic_label = self._anno_slider(
            f4a, "马赛克粒度：", 4, 24, self.cfg.get("annotate.mosaic_block", 10))
        self.anno_mosaic_slider.setToolTip("数字越大，马赛克块越大、遮得越彻底")
        self.cb_outline = QCheckBox("文字加白色描边（深浅背景都看得清）")
        f4a.addRow("", self.cb_outline)
        note4a = QLabel("框选时点工具条上的「样式」按钮（或按 S 键）也能改这些，"
                        "带上最近用过的颜色，改完立刻生效、下次启动自动记住。")
        note4a.setObjectName("hint")
        note4a.setWordWrap(True)
        f4a.addRow("", note4a)
        lay.addWidget(g4a)

        # 5 工具条外观
        g4b = QGroupBox("5. 工具条外观")
        f4b = QFormLayout(g4b)
        self.panel_color = QColor(self.cfg.get("ui.panel_color", "#1A1D23"))
        if not self.panel_color.isValid():
            self.panel_color = QColor("#1A1D23")
        self.panel_color_btn = QPushButton()
        self.panel_color_btn.setFixedWidth(160)
        self.panel_color_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.panel_color_btn.setToolTip("点一下换颜色，文字会自动换成看得清的深浅色")
        self.panel_color_btn.clicked.connect(self._pick_panel_color)
        b_panel_default = QPushButton("默认")
        b_panel_default.setToolTip("回到原来的深灰色")
        b_panel_default.clicked.connect(self._reset_panel_color)
        holder_pc = QWidget()
        row_pc = QHBoxLayout(holder_pc)
        row_pc.setContentsMargins(0, 0, 0, 0)
        row_pc.setSpacing(8)
        row_pc.addWidget(self.panel_color_btn)
        row_pc.addWidget(b_panel_default)
        row_pc.addStretch(1)
        f4b.addRow("背景色：", holder_pc)
        self.panel_alpha_slider, self.panel_alpha_label = self._anno_slider(
            f4b, "不透明度：", 55, 100, self.cfg.get("ui.panel_alpha", 96), " %")
        self.panel_alpha_slider.setToolTip("越低越透，能看见后面的画面")
        self.panel_preview = self._panel_preview()
        f4b.addRow("预览：", self.panel_preview)
        self.panel_alpha_slider.valueChanged.connect(self._paint_panel_preview)
        note4b = QLabel("只影响框选时的工具条和取色气泡（放大镜下面的色值小窗），"
                        "设置窗口本身不受影响。背景选浅色时文字会自动变深色。")
        note4b.setObjectName("hint")
        note4b.setWordWrap(True)
        f4b.addRow("", note4b)
        lay.addWidget(g4b)

        # 6 OCR
        g4 = QGroupBox("6. 文字识别")
        f4 = QFormLayout(g4)
        from .ocr import rapid_available, windows_available

        self.engine_combo = QComboBox()
        if rapid_available():
            self.engine_combo.addItem("高精度（RapidOCR 模型）", "rapid")
        if windows_available():
            self.engine_combo.addItem("系统引擎（Windows OCR，更快）", "windows")
        if self.engine_combo.count() == 0:
            self.engine_combo.addItem("未检测到可用引擎", "auto")
        self.engine_combo.addItem("自动选择", "auto")
        f4.addRow("识别引擎：", self.engine_combo)
        self.lang_combo = QComboBox()
        self.lang_combo.addItem("自动（跟随系统）", "auto")
        for tag in available_languages():
            self.lang_combo.addItem(tag, tag)
        f4.addRow("系统引擎语言：", self.lang_combo)
        self.cb_join = QCheckBox("默认合并 OCR 换行（长段落用；界面截图建议关闭）")
        self.cb_strip = QCheckBox("去掉汉字之间的多余空格（推荐）")
        f4.addRow("", self.cb_join)
        f4.addRow("", self.cb_strip)
        note4 = QLabel("识别完全在本机离线完成，不联网、不上传截图。")
        note4.setObjectName("hint")
        note4.setWordWrap(True)
        f4.addRow("", note4)
        lay.addWidget(g4)

        # 5 翻译
        g5 = QGroupBox("7. 翻译")
        f5 = QFormLayout(g5)
        self.provider_combo = QComboBox()
        for k, text in PROVIDERS:
            self.provider_combo.addItem(text, k)
        f5.addRow("通道：", self.provider_combo)
        self.target_combo = QComboBox()
        for k, text in TARGETS:
            self.target_combo.addItem(text, k)
        f5.addRow("目标语言：", self.target_combo)
        self.mode_combo = QComboBox()
        for k, text in TRANSLATE_MODES:
            self.mode_combo.addItem(text, k)
        self.mode_combo.setToolTip(
            "选区气泡：译文直接浮在选中框里，不打断框选，可复制/选中局部文字；\n"
            "弹出结果窗口：显示图 + 原文 + 译文，可编辑、保存 TXT。")
        f5.addRow("显示方式：", self.mode_combo)
        self.llm_base = QLineEdit()
        self.llm_base.setPlaceholderText("https://api.openai.com/v1 或 https://api.deepseek.com/v1")
        self.llm_key = QLineEdit()
        self.llm_key.setEchoMode(QLineEdit.EchoMode.Password)
        self.llm_key.setPlaceholderText("sk-...")
        self.llm_model = QLineEdit()
        self.llm_model.setPlaceholderText("gpt-4o-mini / deepseek-chat ...")
        f5.addRow("大模型地址：", self.llm_base)
        f5.addRow("大模型 Key：", self.llm_key)
        f5.addRow("模型名：", self.llm_model)
        self.baidu_appid = QLineEdit()
        self.baidu_key = QLineEdit()
        self.baidu_key.setEchoMode(QLineEdit.EchoMode.Password)
        f5.addRow("百度 appid：", self.baidu_appid)
        f5.addRow("百度密钥：", self.baidu_key)
        note5 = QLabel("填了大模型或百度后翻译质量最好；留空则自动使用免费接口。")
        note5.setObjectName("hint")
        note5.setWordWrap(True)
        f5.addRow("", note5)
        lay.addWidget(g5)

        # 6 其它
        g6 = QGroupBox("8. 保存与启动")
        f6 = QFormLayout(g6)
        row = QHBoxLayout()
        row.setSpacing(6)
        self.save_edit = QLineEdit()
        browse = QPushButton("选择…")
        browse.clicked.connect(self._pick_dir)
        open_btn = QPushButton("打开")
        open_btn.clicked.connect(
            lambda: QDesktopServices.openUrl(QUrl.fromLocalFile(self.save_edit.text())))
        row.addWidget(self.save_edit, 1)
        row.addWidget(browse)
        row.addWidget(open_btn)
        holder6 = QWidget()
        holder6.setLayout(row)
        row.setContentsMargins(0, 0, 0, 0)
        f6.addRow("保存位置：", holder6)
        self.cb_sound = QCheckBox("框选完成时播放提示音")
        self.cb_startup = QCheckBox("开机自动启动")
        f6.addRow("", self.cb_sound)
        f6.addRow("", self.cb_startup)
        lay.addWidget(g6)

        # 7 插件
        g7 = QGroupBox("9. 扩展插件")
        v7 = QVBoxLayout(g7)
        self.plugin_list = QListWidget()
        self.plugin_list.setMaximumHeight(110)
        v7.addWidget(self.plugin_list)
        row7 = QHBoxLayout()
        b_open = QPushButton("打开插件目录")
        b_open.clicked.connect(
            lambda: QDesktopServices.openUrl(QUrl.fromLocalFile(str(plugins_dir()))))
        b_reload = QPushButton("重新加载")
        b_reload.clicked.connect(self._reload_plugins)
        row7.addWidget(b_open)
        row7.addWidget(b_reload)
        row7.addStretch(1)
        v7.addLayout(row7)
        note7 = QLabel("往插件目录放一个 .py 文件就能在工具条上多一个按钮"
                       "（需要 META 字典和 run(ctx)，参考插件目录里的现成例子）。")
        note7.setObjectName("hint")
        note7.setWordWrap(True)
        v7.addWidget(note7)
        lay.addWidget(g7)

        lay.addStretch(1)
        root.addWidget(scroll, 1)

        bottom = QHBoxLayout()
        self.cfg_path = QLabel(f"配置：{data_dir() / 'config.json'}")
        self.cfg_path.setObjectName("hint")
        bottom.addWidget(self.cfg_path, 1)
        b_default = QPushButton("恢复默认")
        b_default.clicked.connect(self._reset)
        b_cancel = QPushButton("取消")
        b_cancel.clicked.connect(self.reject)
        b_ok = QPushButton("保存")
        b_ok.setObjectName("primary")
        b_ok.clicked.connect(self._save)
        bottom.addWidget(b_default)
        bottom.addWidget(b_cancel)
        bottom.addWidget(b_ok)
        root.addLayout(bottom)

    # ------------------------------------------------------------ 数据
    def _load(self):
        c = self.cfg
        self.hotkey_edit.set_value(c.get("hotkey") or {})
        self.repeat_edit.set_value(c.get("hotkey_repeat") or {})
        cty = c.get("capture") or {}
        self.cb_detect.setChecked(bool(cty.get("detect_window", True)))
        self.cb_snap.setChecked(bool(cty.get("snap", True)))
        self.cb_mag.setChecked(bool(cty.get("magnifier", True)))
        dim = int(cty.get("dim", 118) or 0)
        self.dim_slider.setValue(max(0, min(220, dim)))
        self.dim_label.setText(f"{dim}（0 = 不压暗，220 = 最暗）")

        self._select(self.format_combo, c.get("color.format", "hex"))

        ac = QColor(c.get("annotate.color", "#FF3B30"))
        self.anno_color = ac if ac.isValid() else QColor("#FF3B30")
        self._paint_color_btn()
        for slider, key, dflt in ((self.anno_width_slider, "annotate.width", 3),
                                  (self.anno_text_slider, "annotate.text_size", 18),
                                  (self.anno_mosaic_slider, "annotate.mosaic_block", 10)):
            try:
                slider.setValue(int(c.get(key, dflt)))
            except Exception:
                slider.setValue(dflt)
        self.cb_outline.setChecked(bool(c.get("annotate.text_outline", True)))

        pc = QColor(c.get("ui.panel_color", PANEL_DEFAULT))
        self.panel_color = pc if pc.isValid() else QColor(PANEL_DEFAULT)
        try:
            self.panel_alpha_slider.setValue(int(c.get("ui.panel_alpha", 96)))
        except Exception:
            self.panel_alpha_slider.setValue(96)
        self._paint_panel_preview()

        self.save_edit.setText(c.get("save_dir") or "")
        self._select(self.engine_combo, c.get("ocr.engine", "auto"))
        self._select(self.lang_combo, c.get("ocr.lang", "auto"))
        self.cb_join.setChecked(bool(c.get("ocr.smart_join", False)))
        self.cb_strip.setChecked(bool(c.get("ocr.strip_cjk_spaces", True)))
        self._select(self.provider_combo, c.get("translate.provider", "auto"))
        self._select(self.target_combo, c.get("translate.target", "smart"))
        self._select(self.mode_combo, c.get("translate.mode", "bubble"))
        self.llm_base.setText(c.get("translate.llm.base_url", ""))
        self.llm_key.setText(c.get("translate.llm.api_key", ""))
        self.llm_model.setText(c.get("translate.llm.model", ""))
        self.baidu_appid.setText(c.get("translate.baidu.appid", ""))
        self.baidu_key.setText(c.get("translate.baidu.key", ""))
        self.cb_sound.setChecked(bool(c.get("ui.sound", False)))
        self.cb_startup.setChecked(autostart.is_enabled())
        self._fill_plugins()

    @staticmethod
    def _select(combo: QComboBox, value):
        idx = combo.findData(value)
        combo.setCurrentIndex(idx if idx >= 0 else 0)

    # ---- 标注样式
    def _anno_slider(self, form: QFormLayout, label: str, lo: int, hi: int,
                     value, suffix: str = ""):
        row = QHBoxLayout()
        row.setSpacing(8)
        s = QSlider(Qt.Orientation.Horizontal)
        s.setRange(lo, hi)
        try:
            s.setValue(max(lo, min(hi, int(value))))
        except Exception:
            s.setValue((lo + hi) // 2)
        s.setMinimumWidth(180)
        v = QLabel(f"{s.value()}{suffix}")
        v.setObjectName("hint")
        v.setMinimumWidth(30)
        s.valueChanged.connect(lambda x: v.setText(f"{x}{suffix}"))
        row.addWidget(s, 1)
        row.addWidget(v)
        holder = QWidget()
        holder.setLayout(row)
        row.setContentsMargins(0, 0, 0, 0)
        form.addRow(label, holder)
        return s, v

    def _panel_preview(self):
        """一条迷你工具条，实时显示当前背景色 / 不透明度下的效果。"""
        w = _PanelPreview(self)
        w.setFixedSize(300, 56)
        return w

    def _paint_panel_preview(self, *_):
        if getattr(self, "panel_preview", None) is not None:
            self.panel_preview.set_palette_colors(
                self.panel_color.name().upper(), int(self.panel_alpha_slider.value()))
        self._paint_panel_color_btn()

    def _paint_panel_color_btn(self):
        c = self.panel_color
        lum = (0.299 * c.red() + 0.587 * c.green() + 0.114 * c.blue()) / 255
        fg = "#101216" if lum > 0.6 else "#FFFFFF"
        self.panel_color_btn.setText(c.name().upper())
        self.panel_color_btn.setStyleSheet(
            f"QPushButton {{ background:{c.name()}; color:{fg};"
            f" border:1px solid rgba(255,255,255,0.25); border-radius:6px;"
            f" padding:4px 10px; font-family:Consolas; font-size:12px; font-weight:600; }}"
            f"QPushButton:hover {{ border:1px solid #FFFFFF; }}")

    def _pick_panel_color(self):
        dlg = QColorDialog(self.panel_color, self)
        dlg.setWindowTitle("工具条背景色")
        dlg.setOption(QColorDialog.ColorDialogOption.ShowAlphaChannel, False)
        if dlg.exec():
            c = dlg.currentColor()
            if c.isValid():
                self.panel_color = c
                self._paint_panel_preview()

    def _reset_panel_color(self):
        self.panel_color = QColor(PANEL_DEFAULT)
        self.panel_alpha_slider.setValue(96)
        self._paint_panel_preview()

    def _paint_color_btn(self):
        c = self.anno_color
        lum = (0.299 * c.red() + 0.587 * c.green() + 0.114 * c.blue()) / 255
        fg = "#101216" if lum > 0.6 else "#FFFFFF"
        self.anno_color_btn.setText(c.name().upper())
        self.anno_color_btn.setStyleSheet(
            f"QPushButton {{ background:{c.name()}; color:{fg};"
            f" border:1px solid rgba(255,255,255,0.25); border-radius:6px;"
            f" padding:4px 10px; font-family:Consolas; font-size:12px; font-weight:600; }}"
            f"QPushButton:hover {{ border:1px solid #FFFFFF; }}")

    def _pick_anno_color(self):
        dlg = QColorDialog(self.anno_color, self)
        dlg.setWindowTitle("标注颜色")
        dlg.setOption(QColorDialog.ColorDialogOption.ShowAlphaChannel, False)
        if dlg.exec():
            c = dlg.currentColor()
            if c.isValid():
                self.anno_color = c
                self._paint_color_btn()

    def _fill_plugins(self):
        self.plugin_list.clear()
        for p in self.app.plugins:
            self.plugin_list.addItem(f"{p.name}   —   {p.tip}   [{p.path.name}]")
        for err in self.app.plugin_errors:
            self.plugin_list.addItem(f"⚠ 加载失败：{err}")

    def _reload_plugins(self):
        self.app.reload_plugins()
        self._fill_plugins()

    def _pick_dir(self):
        d = QFileDialog.getExistingDirectory(self, "选择保存目录", self.save_edit.text())
        if d:
            self.save_edit.setText(d)

    def _reset(self):
        from .config import DEFAULTS

        self.cfg.data = copy.deepcopy(DEFAULTS)
        self.cfg.load()
        self._load()

    def _save(self):
        c = self.cfg
        if not self.hotkey_edit.is_valid():
            self.hotkey_edit.start_record()
            return
        if not self.repeat_edit.is_valid():
            self.repeat_edit.start_record()
            return
        c.set("hotkey", self.hotkey_edit.value())
        c.set("hotkey_repeat", self.repeat_edit.value())
        c.set("capture.detect_window", self.cb_detect.isChecked())
        c.set("capture.snap", self.cb_snap.isChecked())
        c.set("capture.magnifier", self.cb_mag.isChecked())
        c.set("capture.dim", int(self.dim_slider.value()))
        c.set("color.format", self.format_combo.currentData())
        c.set("annotate.color", self.anno_color.name().upper())
        c.set("annotate.width", int(self.anno_width_slider.value()))
        c.set("annotate.text_size", int(self.anno_text_slider.value()))
        c.set("annotate.mosaic_block", int(self.anno_mosaic_slider.value()))
        c.set("annotate.text_outline", self.cb_outline.isChecked())
        c.set("ui.panel_color", self.panel_color.name().upper())
        c.set("ui.panel_alpha", int(self.panel_alpha_slider.value()))
        c.set("save_dir", self.save_edit.text().strip())
        c.set("ocr.engine", self.engine_combo.currentData())
        c.set("ocr.lang", self.lang_combo.currentData())
        c.set("ocr.smart_join", self.cb_join.isChecked())
        c.set("ocr.strip_cjk_spaces", self.cb_strip.isChecked())
        c.set("translate.provider", self.provider_combo.currentData())
        c.set("translate.target", self.target_combo.currentData())
        c.set("translate.mode", self.mode_combo.currentData())
        c.set("translate.llm.base_url", self.llm_base.text().strip())
        c.set("translate.llm.api_key", self.llm_key.text().strip())
        c.set("translate.llm.model", self.llm_model.text().strip())
        c.set("translate.baidu.appid", self.baidu_appid.text().strip())
        c.set("translate.baidu.key", self.baidu_key.text().strip())
        c.set("ui.sound", self.cb_sound.isChecked())
        c.set("startup", self.cb_startup.isChecked())
        c.save()
        autostart.set_enabled(self.cb_startup.isChecked())
        self.app.apply_config()
        self.accept()

    def showEvent(self, ev):
        super().showEvent(ev)
        enable_dark_titlebar(self)
