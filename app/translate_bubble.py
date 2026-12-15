"""选区气泡翻译：在选中框里直接浮出一张译文卡片。

和「弹出结果窗口」是两个并列模式（translate.mode = bubble | window）。
卡片做成覆盖层的子控件，跟随「工具条外观」配色（浅底自动深字），
支持选中复制局部文字、右键菜单复制选区 / 整段译文、一键切回结果窗口查看原文。
"""
from PySide6.QtCore import QEvent, QRectF, Qt, QTimer
from PySide6.QtGui import QGuiApplication, QPainter, QPainterPath, QPen, QTextOption
from PySide6.QtWidgets import (
    QFrame, QHBoxLayout, QLabel, QMenu, QTextBrowser, QToolButton, QVBoxLayout, QWidget,
)

from .theme import FONT_FAMILY, PANEL_DEFAULT, css_rgb, panel_palette


class TranslateBubble(QWidget):
    """覆盖层里的译文气泡卡片（由 CaptureOverlay 负责定位与显示）。"""

    HEADER_H = 26
    DRAG_TIP = "按住标题栏拖动气泡，可挪开和原文对照；双击回到默认位置"

    def __init__(self, overlay):
        super().__init__(overlay)
        self.overlay = overlay
        self.setAttribute(Qt.WidgetAttribute.WA_NoSystemBackground, True)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.hide()

        cfg = overlay.cfg
        # 译文气泡用不透明底：半透明时底下的字会透上来（像重影），读起来很累；
        # 颜色仍然跟随设置里的「工具条外观」。
        self.pal = panel_palette(
            cfg.get("ui.panel_color", PANEL_DEFAULT) or PANEL_DEFAULT, 100)

        self._source = ""
        self._translated = ""
        self._provider = ""
        self._loading = False
        self._error = ""
        # 拖动状态：按住标题栏可把气泡挪到任意位置，方便和原文对照
        self._drag_press = None
        self._drag_origin = None
        self._dragging = False
        self._menu = None

        root = QVBoxLayout(self)
        root.setContentsMargins(14, 10, 12, 12)
        root.setSpacing(6)

        head = QHBoxLayout()
        head.setContentsMargins(0, 0, 0, 0)
        head.setSpacing(4)

        self.title = QLabel("翻译")
        self.title.setToolTip(self.DRAG_TIP)
        self.title.setCursor(Qt.CursorShape.OpenHandCursor)
        self.title.setStyleSheet(
            f"color:{css_rgb(self.pal['accent'])}; font-family:'{FONT_FAMILY}';"
            f" font-size:13px; font-weight:600; background:transparent;")
        head.addWidget(self.title)

        self.status = QLabel("")
        self.status.setToolTip(self.DRAG_TIP)
        self.status.setCursor(Qt.CursorShape.OpenHandCursor)
        self.status.setStyleSheet(
            f"color:{css_rgb(self.pal['sub'])}; font-family:'{FONT_FAMILY}';"
            f" font-size:11px; background:transparent;")
        head.addWidget(self.status)
        head.addStretch(1)

        self.btn_copy = self._btn("复制", "复制译文（Ctrl+C）", accent=True)
        self.btn_copy.clicked.connect(self.copy_translation)
        head.addWidget(self.btn_copy)

        self.btn_window = self._btn("窗口", "在结果窗口打开（看原文、编辑、保存 TXT）")
        self.btn_window.clicked.connect(self.overlay.open_bubble_in_window)
        head.addWidget(self.btn_window)

        self.btn_close = self._btn("×", "关闭气泡（Esc）")
        self.btn_close.setFixedWidth(26)
        self.btn_close.clicked.connect(self.overlay.close_translate_bubble)
        head.addWidget(self.btn_close)

        self._head = QWidget(self)
        self._head.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self._head.setLayout(head)
        self._head.setFixedHeight(self.HEADER_H)
        self._head.setToolTip(self.DRAG_TIP)
        self._head.setCursor(Qt.CursorShape.OpenHandCursor)
        root.addWidget(self._head)

        self.body = QTextBrowser(self)
        self.body.setFrameShape(QFrame.Shape.NoFrame)
        self.body.setOpenExternalLinks(False)
        self.body.setOpenLinks(False)
        self.body.setLineWrapMode(QTextBrowser.LineWrapMode.WidgetWidth)
        self.body.setWordWrapMode(QTextOption.WrapMode.WrapAtWordBoundaryOrAnywhere)
        self.body.setFocusPolicy(Qt.FocusPolicy.ClickFocus)
        # 只要纵向滚动；横向关闭，否则短文本也会冒出一条横条，看着像坏掉了
        self.body.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.body.document().setDocumentMargin(0)
        self.body.setStyleSheet(
            # padding 必须显式清零：全局样式里 QTextEdit 有 6px 内边距（QTextBrowser 继承了它），
            # 不清掉的话 viewport 会比正文少 12px，最后一行会被截掉半行
            f"QTextBrowser {{ background:transparent; border:none; padding:0px;"
            f" color:{css_rgb(self.pal['text'])}; font-family:'{FONT_FAMILY}';"
            f" font-size:15px; selection-background-color:{css_rgb(self.pal['active_bg'])};"
            f" selection-color:{css_rgb(self.pal['text'])}; }}"
            f"QTextBrowser QScrollBar:vertical {{ background:transparent; width:8px;"
            f" margin:0; }}"
            f"QTextBrowser QScrollBar::handle:vertical {{ background:{css_rgb(self.pal['sep'])};"
            f" border-radius:4px; min-height:24px; }}"
            f"QTextBrowser QScrollBar::add-line:vertical,"
            f" QTextBrowser QScrollBar::sub-line:vertical {{ height:0; }}"
            f"QTextBrowser QScrollBar::add-page:vertical,"
            f" QTextBrowser QScrollBar::sub-page:vertical {{ background:transparent; }}"
        )
        root.addWidget(self.body, 1)

        self._copy_timer = QTimer(self)
        self._copy_timer.setSingleShot(True)
        self._copy_timer.setInterval(1200)
        self._copy_timer.timeout.connect(self._reset_copy_btn)

        # 右键事件统一由气泡接住：否则 QTextBrowser 的右键按下会一路冒到覆盖层，
        # 触发「右键取消框选」，用户只是想复制选中的文字却整块截图没了。
        for w in (self, self._head, self.title, self.status, self.body,
                  self.body.viewport(), self.btn_copy, self.btn_window, self.btn_close):
            w.installEventFilter(self)

        self._set_actions_enabled(False, False)

    # ------------------------------------------------------------ 构建
    def _btn(self, text: str, tip: str, accent: bool = False) -> QToolButton:
        pal = self.pal
        b = QToolButton(self)
        b.setText(text)
        b.setToolTip(tip)
        b.setCursor(Qt.CursorShape.PointingHandCursor)
        # 不抢键盘焦点，Esc / T / 快捷键仍然由覆盖层处理
        b.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        color = pal["accent"] if accent else pal["text"]
        b.setStyleSheet(
            f"QToolButton {{ background:transparent; border:none; border-radius:5px;"
            f" padding:3px 8px; color:{css_rgb(color)}; font-family:'{FONT_FAMILY}';"
            f" font-size:12px; font-weight:{'600' if accent else '400'}; }}"
            f"QToolButton:hover {{ background:{css_rgb(pal['hover'])};"
            f" color:{css_rgb(pal['hover_text'])}; }}"
            f"QToolButton:disabled {{ color:{css_rgb(pal['sub'])}; }}"
        )
        return b

    def _set_actions_enabled(self, copy_ok: bool, window_ok: bool):
        self.btn_copy.setEnabled(copy_ok)
        self.btn_window.setEnabled(window_ok)
        self.btn_window.setVisible(window_ok)

    # ------------------------------------------------------------ 状态
    def begin_loading(self, stage: str = "正在识别文字…"):
        self._loading = True
        self._error = ""
        self._source = ""
        self._translated = ""
        self._provider = ""
        self.title.setText("翻译")
        self.status.setText(stage)
        self.status.setToolTip(self.DRAG_TIP)
        self.body.setPlainText("正在识别选区里的文字…")
        self._set_actions_enabled(False, False)
        self._reset_copy_btn()

    def set_stage(self, stage: str):
        if not self._loading:
            return
        self.status.setText(stage)
        self.body.setPlainText("正在翻译，请稍候…")

    def set_result(self, source: str, translated: str, provider: str = ""):
        self._loading = False
        self._error = ""
        self._source = source or ""
        self._translated = translated or ""
        self._provider = provider or ""
        self.title.setText("翻译")
        meta = f"{provider} · {len(self._source)} 字" if provider else f"{len(self._source)} 字"
        self.status.setText(meta)
        self.status.setToolTip(self.DRAG_TIP + "\n\n原文预览：\n" + self._source[:600])
        self.body.setPlainText(self._translated)
        self.body.verticalScrollBar().setValue(0)
        self._set_actions_enabled(True, True)
        self._reset_copy_btn()

    def set_error(self, msg: str):
        self._loading = False
        self._error = msg or "翻译失败"
        self._source = ""
        self._translated = ""
        self._provider = ""
        self.title.setText("翻译")
        self.status.setText("失败")
        self.status.setToolTip(self.DRAG_TIP)
        text = f"翻译失败：{self._error}"
        if "所有翻译通道都失败" not in self._error and "识别" not in self._error:
            text += "\n\n可点工具条上的「翻译」重试，或在设置里换通道 / 填 API Key。"
        else:
            text += "\n\n可点工具条上的「翻译」重试，或在设置 →「7. 翻译」里检查网络与通道。"
        self.body.setPlainText(text)
        self.body.verticalScrollBar().setValue(0)
        self._set_actions_enabled(False, False)
        self._reset_copy_btn()

    def reset(self):
        self._loading = False
        self._error = ""
        self._source = ""
        self._translated = ""
        self._provider = ""
        self._set_actions_enabled(False, False)

    # ------------------------------------------------------------ 能力
    def has_translation(self) -> bool:
        return bool(self._translated)

    def translation_text(self) -> str:
        return self._translated

    def source_text(self) -> str:
        return self._source

    def provider(self) -> str:
        return self._provider

    def preferred_height(self, width: int) -> int:
        """按给定宽度量一下正文需要多高（不含超出上限的滚动）。"""
        doc = self.body.document()
        # 预留纵向滚动条的 8px 宽度，免得内容刚好差一行时反复触发滚动条
        doc.setTextWidth(max(80, int(width) - 34))
        body_h = doc.size().height()
        # 上下边距 10+12，标题行 HEADER_H，间距 6，正文再留一点富余
        return int(10 + self.HEADER_H + 6 + body_h + 12 + 8)

    # ------------------------------------------------------------ 动作
    def copy_translation(self):
        if not self._translated:
            return
        QGuiApplication.clipboard().setText(self._translated)
        self.btn_copy.setText("已复制 ✓")
        self.status.setText("译文已复制到剪贴板")
        self._copy_timer.start()

    def _reset_copy_btn(self):
        self.btn_copy.setText("复制")

    # ------------------------------------------------------------ 右键菜单
    def eventFilter(self, obj, ev):
        t = ev.type()
        if t in (QEvent.Type.MouseButtonPress, QEvent.Type.MouseButtonRelease):
            if ev.button() == Qt.MouseButton.RightButton:
                # 只吃掉右键，不让它传到覆盖层；菜单在随后的 ContextMenu 事件里弹
                ev.accept()
                return True
        elif t == QEvent.Type.ContextMenu:
            self._show_context_menu(ev.globalPos())
            ev.accept()
            return True
        return super().eventFilter(obj, ev)

    def selected_text(self) -> str:
        """正文里当前选中的文字（QTextCursor 用段落分隔符 U+2029，换回换行）。"""
        return (self.body.textCursor().selectedText()
                .replace("\u2029", "\n").replace("\u2028", "\n"))

    def copy_selection(self):
        text = self.selected_text()
        if not text:
            return
        QGuiApplication.clipboard().setText(text)
        self.status.setText("已复制选中文字")
        self._copy_timer.start()

    def _build_context_menu(self) -> QMenu:
        pal = self.pal
        m = QMenu(self)
        m.setStyleSheet(
            f"QMenu {{ background:{css_rgb(pal['bg'])};"
            f" border:1px solid {css_rgb(pal['border'])}; border-radius:8px; padding:6px; }}"
            f"QMenu::item {{ padding:7px 24px 7px 16px; border-radius:5px;"
            f" color:{css_rgb(pal['text'])}; font-family:'{FONT_FAMILY}'; font-size:12px; }}"
            f"QMenu::item:selected {{ background:{css_rgb(pal['accent'])};"
            f" color:{css_rgb(pal['bg'])}; }}"
            f"QMenu::item:disabled {{ color:{css_rgb(pal['sub'])}; }}"
            f"QMenu::separator {{ height:1px; background:{css_rgb(pal['sep'])};"
            f" margin:5px 8px; }}"
        )
        sel = self.selected_text()
        if sel:
            act_sel = m.addAction(f"复制选中文字（{len(sel)} 字）")
            act_sel.triggered.connect(self.copy_selection)
        else:
            act_sel = m.addAction("复制选中文字")
            act_sel.setEnabled(False)

        has_tr = self.has_translation()
        act_all = m.addAction("复制全部译文")
        act_all.setEnabled(has_tr)
        act_all.triggered.connect(self.copy_translation)

        act_select_all = m.addAction("全选译文")
        act_select_all.setEnabled(has_tr)
        act_select_all.triggered.connect(self.body.selectAll)

        m.addSeparator()
        act_win = m.addAction("在结果窗口打开…")
        act_win.setEnabled(has_tr)
        act_win.triggered.connect(self.overlay.open_bubble_in_window)

        m.addSeparator()
        act_close = m.addAction("关闭气泡")
        act_close.triggered.connect(self.overlay.close_translate_bubble)
        return m

    def _show_context_menu(self, global_pos):
        if self._menu is not None and self._menu.isVisible():
            self._menu.close()
        m = self._build_context_menu()
        m.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose, True)
        self._menu = m
        m.aboutToHide.connect(self._on_menu_hidden)
        m.popup(global_pos)

    def _on_menu_hidden(self):
        self._menu = None

    # ------------------------------------------------------------ 拖动
    def _in_header(self, pos) -> bool:
        """标题栏区域（含上边距）：只有这里按下才拖动，正文里仍然是选字。"""
        return pos.y() <= 10 + self.HEADER_H + 4

    def _set_drag_cursor(self, dragging: bool):
        shape = (Qt.CursorShape.ClosedHandCursor if dragging
                 else Qt.CursorShape.OpenHandCursor)
        for w in (self, self._head, self.title, self.status):
            w.setCursor(shape)

    def mousePressEvent(self, ev):
        if ev.button() == Qt.MouseButton.LeftButton and self._in_header(ev.position()):
            self._drag_press = ev.globalPosition().toPoint()
            self._drag_origin = self.geometry().topLeft()
            self._dragging = True
            self._set_drag_cursor(True)
            self.update()
            ev.accept()
            return
        if ev.button() == Qt.MouseButton.LeftButton:
            # 点在卡片留白 / 正文边缘：吃掉事件，别透传到覆盖层变成「拖动选区」
            ev.accept()
            return
        super().mousePressEvent(ev)

    def mouseMoveEvent(self, ev):
        if self._dragging and self._drag_press is not None:
            delta = ev.globalPosition().toPoint() - self._drag_press
            self.overlay.drag_bubble_to(self._drag_origin + delta)
            ev.accept()
            return
        super().mouseMoveEvent(ev)

    def mouseReleaseEvent(self, ev):
        if self._dragging and ev.button() == Qt.MouseButton.LeftButton:
            self._dragging = False
            self._drag_press = None
            self._drag_origin = None
            self._set_drag_cursor(False)
            self.update()
            self.overlay.finish_bubble_drag()
            ev.accept()
            return
        super().mouseReleaseEvent(ev)

    def mouseDoubleClickEvent(self, ev):
        if ev.button() == Qt.MouseButton.LeftButton and self._in_header(ev.position()):
            self.overlay.reset_bubble_position()
            ev.accept()
            return
        super().mouseDoubleClickEvent(ev)

    # ------------------------------------------------------------ 绘制
    def paintEvent(self, _ev):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        path = QPainterPath()
        path.addRoundedRect(QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5), 10, 10)
        p.fillPath(path, self.pal["bg"])
        p.setPen(QPen(self.pal["accent"] if self._dragging else self.pal["border"], 1))
        p.drawPath(path)
        p.end()
