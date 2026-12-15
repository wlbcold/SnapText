"""识别结果窗口：图文预览 + 文字 / 译文两个页签。"""
import logging
import os
import time
from pathlib import Path

from PySide6.QtCore import QSize, Qt, QTimer, Signal
from PySide6.QtGui import QGuiApplication, QImage, QKeySequence, QPixmap
from PySide6.QtWidgets import (
    QCheckBox, QDialog, QFrame, QHBoxLayout, QLabel, QPlainTextEdit, QPushButton,
    QSizePolicy, QTabWidget, QVBoxLayout, QWidget,
)

from .theme import enable_dark_titlebar, ACCENT, BORDER, FONT_FAMILY, OK, SUB, TEXT, WARN
from .workers import run_bg

log = logging.getLogger("snaptext")


class ResultWindow(QDialog):
    """一次框选对应一个窗口；可复用于重新识别 / 翻译。"""

    def __init__(self, app, image: QImage, text: str = "", meta: str = ""):
        super().__init__(None)
        self.app = app
        self.image = image
        self.setWindowTitle("SnapText - 识别结果")
        self.setWindowFlag(Qt.WindowType.WindowStaysOnTopHint, True)
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self.resize(880, 520)
        self.setMinimumSize(640, 420)

        self._build_ui()
        self.set_text(text, meta)

    # ------------------------------------------------------------ UI
    def _build_ui(self):
        root = QVBoxLayout(self)
        root.setContentsMargins(16, 14, 16, 14)
        root.setSpacing(12)

        # 头部
        head = QHBoxLayout()
        title = QLabel("识别结果")
        title.setStyleSheet(f"font-size:16px; font-weight:600; color:{TEXT};")
        head.addWidget(title)
        head.addStretch(1)
        self.chk_merge = QCheckBox("合并换行")
        self.chk_merge.setToolTip("把 OCR 拆成多行的同一段落合并回一段")
        self.chk_merge.setChecked(bool(self.app.cfg.get("ocr.smart_join", False)))
        self.chk_merge.toggled.connect(self._reapply)
        head.addWidget(self.chk_merge)
        self.status = QLabel("就绪")
        self.status.setObjectName("hint")
        head.addWidget(self.status)
        btn_close = QPushButton("×")
        btn_close.setFixedSize(28, 28)
        btn_close.setStyleSheet(
            f"QPushButton {{ font-size:18px; padding:0; color:{SUB}; border:none; }}"
            f"QPushButton:hover {{ color:{TEXT}; background:#2C3038; border-radius:5px; }}"
        )
        btn_close.setCursor(Qt.CursorShape.PointingHandCursor)
        btn_close.clicked.connect(self.close)
        head.addWidget(btn_close)
        root.addLayout(head)

        body = QHBoxLayout()
        body.setSpacing(14)

        # 左：图像预览
        left = QVBoxLayout()
        self.preview = QLabel()
        self.preview.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.preview.setFixedWidth(216)
        self.preview.setStyleSheet(
            f"background:#14161A; border:1px solid {BORDER}; border-radius:8px; padding:6px;"
        )
        self.preview.setToolTip("点击复制图片")
        self.preview.setCursor(Qt.CursorShape.PointingHandCursor)
        self.preview.mousePressEvent = lambda _e: self.copy_image()
        left.addWidget(self.preview)
        self.size_label = QLabel("")
        self.size_label.setObjectName("hint")
        self.size_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        left.addWidget(self.size_label)
        left.addStretch(1)
        body.addLayout(left)

        # 右：页签
        self.tabs = QTabWidget()
        self.editor = QPlainTextEdit()
        self.editor.setPlaceholderText("识别到的文字会显示在这里，可直接编辑后复制。")
        self.editor.setStyleSheet(
            f"QPlainTextEdit {{ font-family:'{FONT_FAMILY}'; font-size:14px; line-height:160%;"
            f" background:#14161A; border:1px solid {BORDER}; border-radius:6px; padding:10px; }}"
        )
        self.tabs.addTab(self.editor, "文字")

        trans_page = QWidget()
        tv = QVBoxLayout(trans_page)
        tv.setContentsMargins(8, 8, 8, 8)
        tv.setSpacing(6)
        self.trans_meta = QLabel("尚未翻译")
        self.trans_meta.setObjectName("hint")
        self.trans_meta.setWordWrap(True)
        tv.addWidget(self.trans_meta)
        self.trans_view = QPlainTextEdit()
        self.trans_view.setReadOnly(True)
        self.trans_view.setPlaceholderText("点击下方「翻译」按钮生成译文。")
        self.trans_view.setStyleSheet(
            f"QPlainTextEdit {{ font-family:'{FONT_FAMILY}'; font-size:14px; line-height:170%;"
            f" background:#14161A; border:1px solid {BORDER}; border-radius:6px; padding:10px; }}"
        )
        tv.addWidget(self.trans_view, 1)
        self.tabs.addTab(trans_page, "翻译")
        body.addWidget(self.tabs, 1)
        root.addLayout(body, 1)

        # 底部按钮
        foot = QHBoxLayout()
        foot.setSpacing(8)
        self.btn_copy = QPushButton("复制文字")
        self.btn_copy.setObjectName("primary")
        self.btn_copy.clicked.connect(self.copy_text)
        self.btn_save = QPushButton("保存 TXT")
        self.btn_save.clicked.connect(self.save_text)
        self.btn_trans = QPushButton("翻译")
        self.btn_trans.clicked.connect(lambda: self.do_translate(switch=True))
        self.btn_reocr = QPushButton("重新识别")
        self.btn_reocr.clicked.connect(self.re_ocr)
        self.btn_copy_img = QPushButton("复制图片")
        self.btn_copy_img.clicked.connect(self.copy_image)
        self.btn_save_img = QPushButton("保存图片")
        self.btn_save_img.clicked.connect(self.save_image)
        for b in (self.btn_copy, self.btn_save, self.btn_trans,
                  self.btn_reocr, self.btn_copy_img, self.btn_save_img):
            b.setCursor(Qt.CursorShape.PointingHandCursor)
            b.setMinimumHeight(32)
            foot.addWidget(b)
        foot.addStretch(1)
        root.addLayout(foot)

        # 图像
        self._set_preview()

    def _set_preview(self):
        if self.image is None or self.image.isNull():
            self.preview.setText("无图像")
            return
        w = max(1, self.image.width())
        scale_to = 204 / w
        pm = QPixmap.fromImage(self.image).scaled(
            QSize(int(w * scale_to), max(1, int(self.image.height() * scale_to))),
            Qt.AspectRatioMode.KeepAspectRatio,
            Qt.TransformationMode.SmoothTransformation,
        )
        if pm.height() > 420:
            pm = pm.scaledToHeight(420, Qt.TransformationMode.SmoothTransformation)
        self.preview.setPixmap(pm)
        self.size_label.setText(f"{self.image.width()} × {self.image.height()} px")

    # ------------------------------------------------------------ 数据
    def set_text(self, text: str, meta: str = "", lines=None):
        self._raw_lines = lines
        self.editor.setPlainText(text or "")
        if meta:
            self.set_status(meta)
        if text:
            self.tabs.setTabText(0, f"文字 · {len(text)} 字")
        else:
            self.tabs.setTabText(0, "文字")

    def set_status(self, msg: str, kind: str = ""):
        color = {"ok": OK, "warn": WARN, "err": "#F2555A"}.get(kind, SUB)
        self.status.setStyleSheet(f"color:{color}; font-size:12px;")
        self.status.setText(msg)

    def _reapply(self):
        lines = getattr(self, "_raw_lines", None)
        if not lines:
            return
        from .ocr import postprocess

        text = postprocess(
            lines,
            self.app.cfg.get("ocr.strip_cjk_spaces", True),
            self.chk_merge.isChecked(),
        )
        self.editor.setPlainText(text)
        self.tabs.setTabText(0, f"文字 · {len(text)} 字" if text else "文字")

    def current_text(self) -> str:
        return self.editor.toPlainText().strip()

    # ------------------------------------------------------------ 动作
    def copy_text(self):
        text = self.current_text()
        if not text:
            self.set_status("没有文字可复制", "warn")
            return
        QGuiApplication.clipboard().setText(text)
        self.set_status(f"已复制 {len(text)} 个字符", "ok")
        self.app.toast("文字已复制到剪贴板")

    def save_text(self):
        text = self.current_text()
        if not text:
            self.set_status("没有文字可保存", "warn")
            return
        path = Path(self.app.cfg.get("save_dir")) / time.strftime("text_%Y%m%d_%H%M%S.txt")
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(text, encoding="utf-8")
            self.set_status(f"已保存：{path.name}", "ok")
            self.app.toast(f"已保存 {path.name}")
        except Exception as e:
            self.set_status(f"保存失败：{e}", "err")

    def copy_image(self):
        if self.image is None:
            return
        QGuiApplication.clipboard().setImage(self.image)
        self.set_status("图片已复制", "ok")
        self.app.toast("图片已复制到剪贴板")

    def save_image(self):
        if self.image is None:
            return
        path = Path(self.app.cfg.get("save_dir")) / time.strftime("snap_%Y%m%d_%H%M%S.png")
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            self.image.save(str(path), "PNG")
            self.set_status(f"已保存：{path.name}", "ok")
            self.app.toast(f"图片已保存 {path.name}")
        except Exception as e:
            self.set_status(f"保存失败：{e}", "err")

    def re_ocr(self):
        if self.image is None:
            self.set_status("没有图像", "warn")
            return
        self.set_status("识别中…")
        self.btn_reocr.setEnabled(False)

        def done(text, lines=None):
            self.btn_reocr.setEnabled(True)
            self.set_text(text, f"识别完成 · {len(text)} 字", lines)
            self.tabs.setCurrentIndex(0)

        def fail(msg):
            self.btn_reocr.setEnabled(True)
            self.set_status(f"识别失败：{msg}", "err")

        self.app.ocr_request(self.image, done, fail)

    def set_translation(self, text: str, provider: str = ""):
        """直接填入已有译文（气泡翻译切到窗口时用，不重复请求）。"""
        self.trans_view.setPlainText(text or "")
        self.trans_meta.setText(f"来源通道：{provider}" if provider else "翻译完成")
        self.tabs.setCurrentIndex(1)
        self.set_status("翻译完成", "ok")

    def do_translate(self, switch=True):
        text = self.current_text()
        if not text:
            self.set_status("没有文字可翻译", "warn")
            return
        if switch:
            self.tabs.setCurrentIndex(1)
        self.btn_trans.setEnabled(False)
        self.trans_meta.setText("翻译中…（自动通道会依次尝试，网络慢时请稍等）")
        self.trans_view.setPlainText("")

        def job():
            from .translate import translate
            return translate(text, self.app.cfg.get("translate") or {})

        def ok(result):
            self.btn_trans.setEnabled(True)
            out, provider = result
            self.trans_view.setPlainText(out)
            self.trans_meta.setText(f"来源通道：{provider}")
            self.set_status("翻译完成", "ok")

        def err(msg):
            self.btn_trans.setEnabled(True)
            self.trans_meta.setText("翻译失败 · 可在「设置 → 翻译」里换通道或填 API Key")
            self.trans_view.setPlainText(msg)
            self.set_status("翻译失败", "err")
            self.app.toast("翻译失败，详情见结果窗口")

        run_bg(job, ok, err)

    def showEvent(self, ev):
        super().showEvent(ev)
        enable_dark_titlebar(self)

    def keyPressEvent(self, ev):
        if ev.key() == Qt.Key.Key_Escape:
            self.close()
        elif ev.matches(QKeySequence.StandardKey.Copy):
            self.copy_text()
        else:
            super().keyPressEvent(ev)
