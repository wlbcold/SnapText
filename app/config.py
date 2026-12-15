"""配置读写：%APPDATA%\\SnapText\\config.json"""
import copy
import json
import logging

from .paths import config_file, default_save_dir

log = logging.getLogger("snaptext")

DEFAULTS = {
    # 唤起快捷键（组合键，RegisterHotKey）
    # 默认 Ctrl+Alt+X：Ctrl+Alt+A 常被 QQ 截图 占用，设置里会实时提示冲突
    "hotkey": {"ctrl": True, "alt": True, "shift": False, "win": False, "vk": 88},
    # 按上次选区重截（默认 Ctrl+Alt+R）
    "hotkey_repeat": {"ctrl": True, "alt": True, "shift": False, "win": False, "vk": 82},
    "save_dir": "",
    "ocr": {
        "engine": "auto",         # auto | rapid（更准） | windows（更轻）
        "lang": "auto",           # windows 引擎用：auto | zh-Hans-CN | en-US | ...
        "smart_join": False,      # 默认保留原始换行（界面截图更常见）
        "strip_cjk_spaces": True,  # 去掉汉字之间的空格
    },
    "capture": {
        "detect_window": True,    # 自动识别鼠标下的窗口并整窗高亮
        "magnifier": True,        # 放大镜
        "snap": True,             # 边缘吸附
        "dim": 118,               # 选区外压暗程度 0~220
        "last_rect": [],          # 上次选区 [x, y, w, h]，用于「按上次区域重截」
    },
    "color": {
        "format": "hex",          # hex | rgb | hsl
    },
    "annotate": {
        "color": "#FF3B30",       # 标注颜色
        "width": 3,               # 线宽（1~12）
        "text_size": 18,          # 文字标注字号（12~48）
        "text_outline": True,     # 文字加白色描边（深/浅背景都清楚）
        "mosaic_block": 10,       # 马赛克粒度，越大越糊（4~24）
        "recent": [],             # 最近用过的颜色（最多 10 个）
    },
    "translate": {
        "provider": "auto",       # auto | llm | baidu | google | mymemory
        "target": "smart",        # smart=中英互译 | zh-CN | en | ja | ko
        "mode": "bubble",         # bubble=选区气泡翻译 | window=弹出结果窗口
        "llm": {"base_url": "", "api_key": "", "model": ""},
        "baidu": {"appid": "", "key": ""},
    },
    "ui": {
        "sound": False,           # 完成时播放提示音
        "panel_color": "#1A1D23", # 选区工具条 / 放大镜色值气泡的背景色
        "panel_alpha": 96,        # 工具条背景不透明度（55~100）
    },
    "pin": {
        "opacity": 100,           # 贴图不透明度（20~100）
        "on_top": True,           # 贴图默认置顶
        "border": True,           # 贴图显示细边框 + 右下角缩放手柄
    },
    "startup": False,             # 开机自启
    "history_limit": 30,
}


def _deep_merge(base: dict, over: dict) -> dict:
    out = copy.deepcopy(base)
    for k, v in (over or {}).items():
        if isinstance(v, dict) and isinstance(out.get(k), dict):
            out[k] = _deep_merge(out[k], v)
        else:
            out[k] = v
    return out


class Config:
    def __init__(self):
        self.path = config_file()
        self.data = copy.deepcopy(DEFAULTS)
        self.load()

    # ---- 读写 ----
    def load(self):
        try:
            if self.path.exists():
                raw = json.loads(self.path.read_text(encoding="utf-8"))
                self.data = _deep_merge(DEFAULTS, raw)
        except Exception as e:  # 配置坏了就用默认值，不让程序起不来
            log.warning("读取配置失败: %s", e)
        if not self.data.get("save_dir"):
            self.data["save_dir"] = str(default_save_dir())

    def save(self):
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            self.path.write_text(
                json.dumps(self.data, ensure_ascii=False, indent=2), encoding="utf-8"
            )
        except Exception as e:
            log.error("保存配置失败: %s", e)

    # ---- 取值 ----
    def get(self, path: str, default=None):
        cur = self.data
        for part in path.split("."):
            if not isinstance(cur, dict) or part not in cur:
                return default
            cur = cur[part]
        return cur if cur is not None else default

    def set(self, path: str, value):
        parts = path.split(".")
        cur = self.data
        for part in parts[:-1]:
            cur = cur.setdefault(part, {})
        cur[parts[-1]] = value
