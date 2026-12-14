"""插件框架。

在 plugins/ 目录里放一个 .py 文件即可新增一个按钮，例如：

    META = {"id": "foo", "name": "我的功能", "tip": "提示文字", "order": 50}
    def run(ctx):
        ctx.notify("框选区域大小 %d x %d" % (ctx.image.width(), ctx.image.height()))

ctx 提供：image(QImage) / pil(PIL.Image) / rect(QRect 屏幕逻辑坐标) /
text(之前的识别结果，可能为 None) / ocr() / translate() / copy_text() /
copy_image() / save_image() / notify() / pin() / cfg / save_dir / run_bg() ...
"""
import importlib.util
import logging
import sys
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable, Optional

from PIL import Image
from PySide6.QtCore import QRect, Qt
from PySide6.QtGui import QColor, QGuiApplication, QImage

from .imgutil import qimage_to_pil

log = logging.getLogger("snaptext")

__all__ = ["Plugin", "PluginContext", "load_plugins", "qimage_to_pil"]


# ------------------------------------------------------------------ 插件
@dataclass
class Plugin:
    id: str
    name: str
    tip: str
    order: int
    path: Path
    run: Callable
    module: object = None


def load_plugins(directory: Path):
    plugins, errors = [], []
    directory = Path(directory)
    if not directory.exists():
        return plugins, errors
    for f in sorted(directory.glob("*.py")):
        if f.name.startswith("_"):
            continue
        mod_name = f"snaptext_plugin_{f.stem}"
        try:
            spec = importlib.util.spec_from_file_location(mod_name, f)
            mod = importlib.util.module_from_spec(spec)
            sys.modules[mod_name] = mod
            spec.loader.exec_module(mod)
            meta = getattr(mod, "META", None)
            run = getattr(mod, "run", None)
            if not isinstance(meta, dict) or not callable(run):
                raise RuntimeError("缺少 META 字典或 run(ctx) 函数")
            plugins.append(Plugin(
                id=str(meta.get("id") or f.stem),
                name=str(meta.get("name") or f.stem),
                tip=str(meta.get("tip") or ""),
                order=int(meta.get("order") or 100),
                path=f,
                run=run,
                module=mod,
            ))
        except Exception as e:
            log.warning("插件 %s 加载失败: %s", f.name, e)
            errors.append(f"{f.name}：{e}")
    plugins.sort(key=lambda p: p.order)
    return plugins, errors


# ------------------------------------------------------------------ 上下文
class PluginContext:
    def __init__(self, app, image: QImage, rect: QRect, text: Optional[str] = None):
        self.app = app
        self.cfg = app.cfg
        self.image = image
        self.rect = rect
        self.text = text
        self._pil = None

    # 图像
    @property
    def pil(self) -> Image.Image:
        if self._pil is None:
            self._pil = qimage_to_pil(self.image)
        return self._pil

    @property
    def save_dir(self) -> Path:
        return Path(self.app.cfg.get("save_dir"))

    # 文字能力
    def ocr(self) -> str:
        """同步识别（可能阻塞约 0.1~0.5 秒）。"""
        from .ocr import recognize_text

        if self.text is None:
            self.text = recognize_text(self.image, self.cfg)
        return self.text

    def translate(self, target: str | None = None) -> str:
        from .translate import translate

        out, _provider = translate(self.ocr(), self.cfg.get("translate") or {}, target)
        return out

    # 通用动作
    def notify(self, msg: str):
        self.app.toast(msg)

    def copy_text(self, text: str):
        QGuiApplication.clipboard().setText(text)

    def copy_image(self):
        QGuiApplication.clipboard().setImage(self.image)

    def save_image(self, name: str | None = None) -> Path:
        path = self.save_dir / (name or time.strftime("snap_%Y%m%d_%H%M%S.png"))
        path.parent.mkdir(parents=True, exist_ok=True)
        self.image.save(str(path), "PNG")
        return path

    def pin(self):
        """把图钉在屏幕上。"""
        self.app.pin_image(self.image)

    def center_color(self) -> QColor:
        return QColor(self.image.pixel(self.image.width() // 2, self.image.height() // 2))

    def average_color(self) -> QColor:
        pil = self.pil.resize((24, 24))
        px = list(pil.getdata())
        n = len(px) or 1
        r = sum(p[0] for p in px) // n
        g = sum(p[1] for p in px) // n
        b = sum(p[2] for p in px) // n
        return QColor(r, g, b)

    def open_text_window(self, text: str | None = None, translate: bool = False):
        self.app.open_result(self.image, self.rect, text=text, auto_translate=translate)

    def run_bg(self, fn, on_done=None, on_error=None):
        from .workers import run_bg

        return run_bg(fn, on_done, on_error)
