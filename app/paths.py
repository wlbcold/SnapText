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
    d = app_root() / "plugins"
    d.mkdir(parents=True, exist_ok=True)
    return d


def default_save_dir() -> Path:
    pics = Path.home() / "Pictures" / "SnapText"
    pics.mkdir(parents=True, exist_ok=True)
    return pics
