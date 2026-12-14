"""最近截图历史。

文件直接以时间戳命名存在 %APPDATA%\\SnapText\\history 下，
不额外维护索引文件 —— 目录名排序就是时间顺序，删起来也不会有一致性问题。
"""
import logging
import time
from pathlib import Path

from PySide6.QtGui import QImage

from .paths import data_dir

log = logging.getLogger("snaptext")

_NAME_FMT = "%Y%m%d_%H%M%S"


class History:
    def __init__(self, cfg):
        self.cfg = cfg
        self.dir = data_dir() / "history"

    # ------------------------------------------------------------ 写
    def add(self, image: QImage, note: str = "") -> Path | None:
        if image is None or image.isNull():
            return None
        self.dir.mkdir(parents=True, exist_ok=True)
        ts = time.time()
        name = time.strftime(_NAME_FMT, time.localtime(ts)) + f"_{int((ts % 1) * 1000):03d}.png"
        path = self.dir / name
        try:
            if not image.save(str(path), "PNG"):
                raise RuntimeError("保存失败")
        except Exception as e:
            log.warning("写入历史失败：%s", e)
            return None
        self.prune()
        return path

    # ------------------------------------------------------------ 读
    def items(self, limit: int = 10) -> list[dict]:
        if not self.dir.exists():
            return []
        files = sorted(self.dir.glob("*.png"), reverse=True)[:limit]
        out = []
        for f in files:
            try:
                ts = time.strptime(f.stem[:15], _NAME_FMT)
                label = time.strftime("%m-%d %H:%M", ts)
            except Exception:
                label = f.stem[:15]
            out.append({"path": f, "label": label})
        return out

    def load(self, path: Path) -> QImage:
        img = QImage(str(path))
        if not img.isNull():
            img.setDevicePixelRatio(1.0)
        return img

    # ------------------------------------------------------------ 维护
    def prune(self):
        limit = int(self.cfg.get("history_limit", 30) or 30)
        if limit <= 0 or not self.dir.exists():
            return
        files = sorted(self.dir.glob("*.png"), reverse=True)
        for f in files[limit:]:
            try:
                f.unlink()
            except Exception:
                pass

    def clear(self) -> int:
        if not self.dir.exists():
            return 0
        n = 0
        for f in self.dir.glob("*.png"):
            try:
                f.unlink()
                n += 1
            except Exception:
                pass
        return n
