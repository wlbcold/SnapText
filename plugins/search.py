"""示例插件：识别文字后直接用浏览器搜索。

演示插件里调用 ctx.ocr() 串联已有能力。
"""
import webbrowser
from urllib.parse import quote

META = {
    "id": "search",
    "name": "搜索",
    "tip": "识别选区文字并用浏览器搜索",
    "order": 30,
}


def run(ctx):
    text = ctx.text or ctx.ocr()
    text = " ".join(text.split())
    if not text:
        ctx.notify("没有识别到文字")
        return
    keyword = text[:120]
    webbrowser.open("https://www.bing.com/search?q=" + quote(keyword))
    ctx.notify(f"正在搜索：{keyword[:30]}")
