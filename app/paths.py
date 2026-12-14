"""程序运行时路径。"""
import os
import sys
from pathlib import Path


def app_root() -> Path:
    """源码运行 = 项目根目录；打包后 = exe 所在目录。"""
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parent.parent


def data_dir() -> Path:
    base = os.environ.get("APPDATA") or str(Path.home())
    d = Path(base) / "SnapText"
    d.mkdir(parents=True, exist_ok=True)
    return d


def config_file() -> Path:
    return data_dir() / "config.json"


def log_file() -> Path:
    return data_dir() / "snaptext.log"


def plugins_dir() -> Path:
    """插件目录：exe 旁边的 plugins/（源码运行 = 项目里的 plugins/）。

    打包后内置插件（贴图、搜索）先随包放在 _internal/plugins，
    首次运行会把它们拷到 exe 旁边的 plugins/，方便用户直接看见 / 修改。
    """
    d = app_root() / "plugins"
    try:
        d.mkdir(parents=True, exist_ok=True)
        bundled = app_root() / "_internal" / "plugins"
        if bundled.is_dir() and not any(d.glob("*.py")):
            import shutil

            for f in bundled.glob("*.py"):
                shutil.copy2(f, d / f.name)
    except Exception:
        pass
    return d


def default_save_dir() -> Path:
    pics = Path.home() / "Pictures" / "SnapText"
    pics.mkdir(parents=True, exist_ok=True)
    return pics
