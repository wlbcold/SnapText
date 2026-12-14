"""示例插件：把框选内容钉在屏幕上。

演示：插件可以用 ctx.image 做任何事，并复用 app.pin_window 里的贴图窗口。
拖动移动，滚轮缩放，双击 / Esc 关闭。
"""
from app.pin_window import PinWindow

META = {
    "id": "pin",
    "name": "贴图",
    "tip": "把选区钉在屏幕上：拖动移动 · 滚轮缩放 · Ctrl+滚轮调透明度 · 右键更多",
    "order": 10,
}

_keep = []  # 防止窗口被回收


def run(ctx):
    win = PinWindow(ctx.image, cfg=ctx.cfg)
    _keep.append(win)
    win.destroyed.connect(lambda: _keep.remove(win) if win in _keep else None)
