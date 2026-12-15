"""使用说明窗口。"""
from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QDialog, QHBoxLayout, QPushButton, QTextBrowser, QVBoxLayout,
)

from .theme import enable_dark_titlebar, BORDER, FONT_FAMILY, SUB, TEXT


class HelpDialog(QDialog):
    def __init__(self, key_label: str, parent=None, repeat_label: str = ""):
        super().__init__(parent)
        self._repeat = repeat_label
        self.setWindowTitle("SnapText 使用说明")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self.resize(560, 640)

        lay = QVBoxLayout(self)
        lay.setContentsMargins(18, 16, 18, 14)
        lay.setSpacing(10)

        view = QTextBrowser()
        view.setOpenExternalLinks(True)
        view.setStyleSheet(
            f"QTextBrowser {{ background:#14161A; border:1px solid {BORDER};"
            f" border-radius:8px; padding:10px 14px; font-family:'{FONT_FAMILY}';"
            f" font-size:13px; line-height:170%; color:{TEXT}; }}"
        )
        view.setHtml(self._html(key_label, repeat_label))
        lay.addWidget(view, 1)

        bottom = QHBoxLayout()
        bottom.addStretch(1)
        ok = QPushButton("知道了")
        ok.setObjectName("primary")
        ok.setMinimumWidth(96)
        ok.clicked.connect(self.accept)
        bottom.addWidget(ok)
        lay.addLayout(bottom)

    def showEvent(self, ev):
        super().showEvent(ev)
        enable_dark_titlebar(self)

    @staticmethod
    def _html(key: str, repeat: str = "") -> str:
        repeat_row = (f"⑤ 想再截同一个位置：按 <b>{repeat}</b> 或托盘「按上次区域重截」，"
                      f"上次的框会预先选好<br>" if repeat else "")
        return f"""
        <div style="color:{TEXT}; font-size:18px; font-weight:600; margin-bottom:2px;">
          SnapText · 按 {key} 框选
        </div>
        <div style="color:{SUB}; font-size:12px; margin-bottom:14px;">截图 / 标注 / 识文字 / 翻译 / 取色 / 二维码 · 本机离线识别，不上传截图</div>

        <div style="color:#8FB8FF; font-weight:600; margin-top:8px;">标准用法</div>
        <p style="color:{TEXT}">
          ① 在任何窗口里按 <b>{key}</b> —— 画面定格，程序会自动高亮你正在用的那个窗口
            （鼠标不动就一直是它；想把高亮换到别的窗口，鼠标挪过去即可）<br>
          ② 想框整窗：直接<b>单击</b>；想框一部分：<b>按住左键拖动</b>（可松手后拖动选区 / 拉 8 个控制点微调）<br>
          ③ 选区旁边会出现工具条：上排是<b>标注工具</b>，下排是<b>复制图片 / 保存 / 提取文字 / 翻译 / 取色 / 二维码 / 插件</b><br>
             （选得很大、或者正好在屏幕边角时，工具条会自动挪到选区内部的右下角，不会跑到屏幕外被切掉）<br>
          ④ <b>Esc</b> 或右键 = 取消；程序不拦截鼠标，不会出现鼠标卡死<br>
          {repeat_row}
        </p>

        <div style="color:#8FB8FF; font-weight:600; margin-top:10px;">标注（复制出去的就是带标注的图）</div>
        <p style="color:{TEXT}">
          点工具条上排的工具，然后在选区里拖动即可：<br>
          <b>A</b> 箭头　<b>R</b> 矩形　<b>E</b> 椭圆　<b>B</b> 画笔　<b>X</b> 文字（点一下输入，回车确认）　
          <b>M</b> 马赛克　<b>N</b> 序号（点一下放一个递增编号）<br>
          <b>Ctrl+Z</b> 撤销上一步　·　<b>Delete</b> 清除全部标注　·　再点一次同一个工具 = 退出标注模式<br>
          标注只会画在选区里，复制 / 保存 / OCR / 翻译用的都是标注后的成品图。
        </p>

        <div style="color:#8FB8FF; font-weight:600; margin-top:10px;">标注样式（颜色 / 线宽 / 字号）</div>
        <p style="color:{TEXT}">
          点工具条上排的 <b>样式</b>（或按 <b>S</b>）：12 个常用颜色 + <b>自定义颜色…</b>，
          还能拖<b>线宽</b>、<b>字号</b>、<b>马赛克粒度</b>，下面有实时预览。<br>
          改完立刻对<b>之后画</b>的标注生效（已经画好的不动），关掉截图后就记住了；
          用「取色」复制过的颜色会自动进「最近使用」，下次一点就回来。
        </p>

        <div style="color:#8FB8FF; font-weight:600; margin-top:10px;">二维码</div>
        <p style="color:{TEXT}">
          框住二维码后点「二维码」：识别到的内容直接进剪贴板；如果是网址，会顺手用浏览器打开。
          小图、贴边的码会自动放大补边再试一次。
        </p>

        <div style="color:#8FB8FF; font-weight:600; margin-top:10px;">历史记录</div>
        <p style="color:{TEXT}">
          每次复制 / 保存 / 识别 / 翻译都会留一份缩略记录，托盘右键 →「最近截图」可以找回，
          点一下重新打开结果窗口继续识别或翻译。默认保留 30 张（设置里改 history_limit）。
        </p>

        <div style="color:#8FB8FF; font-weight:600; margin-top:10px;">取色</div>
        <p style="color:{TEXT}">
          框选时鼠标旁有放大镜和色值；按 <b>C</b> 复制鼠标处颜色，按 <b>F</b> 在
          <b>HEX / RGB / HSL</b> 之间切换，工具条上「取色」按钮复制选区中心颜色。
          取色不会关闭选区，可以连续取多个点。色值小窗会自动躲开工具条，
          实在挤不开也会盖在最上层，不会被挡掉。
        </p>

        <div style="color:#8FB8FF; font-weight:600; margin-top:10px;">工具条颜色</div>
        <p style="color:{TEXT}">
          设置 →「5. 工具条外观」可以换工具条和色值小窗的背景色（深浅都行，文字会自动反色），
          还能调不透明度，让后面的画面透出来一点。
        </p>

        <div style="color:#8FB8FF; font-weight:600; margin-top:10px;">贴图</div>
        <p style="color:{TEXT}">
          点工具条上的「贴图」把选区钉在屏幕最上层（截多段代码对照着看很方便）：<br>
          <b>滚轮</b>缩放（中间会显示百分比）　·　<b>Ctrl / Shift + 滚轮</b> 调不透明度　·
          <b>右下角</b>拖拽等比缩放<br>
          <b>右键</b>：复制图片 / 另存为 / 25%·50%·100%·200% / 适应屏幕 / 不透明度 / 始终置顶 / 关闭<br>
          <b>双击</b> 或 <b>Esc</b> 关掉　·　<b>Ctrl+C</b> 复制　·　<b>Ctrl+S</b> 另存为
        </p>

        <div style="color:#8FB8FF; font-weight:600; margin-top:10px;">选区层快捷键</div>
        <p style="color:{TEXT}">
          <b>回车</b> / <b>Ctrl+C</b> 复制图片　·　<b>Ctrl+S</b> 保存　·　<b>T</b> 翻译　·
          <b>C</b> 复制颜色　·　<b>F</b> 换颜色格式　·　<b>S</b> 标注样式　·　<b>Esc</b> 取消<br>
          （气泡开着时：<b>Ctrl+C</b> 复制译文，<b>Esc</b> 先关气泡，再按一次才取消框选）
        </p>

        <div style="color:#8FB8FF; font-weight:600; margin-top:10px;">换快捷键</div>
        <p style="color:{TEXT}">
          右键托盘图标 → 设置 →「快捷键」：勾上 Ctrl / Alt / Shift / Win，再点按钮按一下主键
          （A、F1、空格都行），下面会实时提示这个组合有没有被别的软件占用。
          唤起框选、按上次区域重截两个键可以分开设置。
        </p>

        <div style="color:#8FB8FF; font-weight:600; margin-top:10px;">翻译（两种显示方式）</div>
        <p style="color:{TEXT}">
          点工具条上的「翻译」或按 <b>T</b>，在 设置 →「7. 翻译 → 显示方式」里可选：<br>
          <b>选区气泡</b>（默认）：译文直接浮在选中框里，不打断框选；可以拖选局部文字复制，
          点「复制」复制整段，点「窗口」切到结果窗口看原文；按 <b>Esc</b> 或点气泡外面收起气泡，
          工具条还留在原处可以继续操作。<br>
          <b>弹出结果窗口</b>：原来的图文结果窗口，左侧预览图，右侧「文字 / 翻译」两个页签，
          可编辑、保存 TXT、复制文字 / 图片。<br>
          翻译默认使用免费接口；想更稳更准，可在设置里填自己的大模型 API（OpenAI 兼容，
          如 DeepSeek）或百度翻译密钥。
        </p>

        <div style="color:#8FB8FF; font-weight:600; margin-top:10px;">自己加功能（插件）</div>
        <p style="color:{TEXT}">
          设置 →「打开插件目录」，新建 <b>myfunc.py</b>：
        </p>
        <pre style="background:#1B1D22; border:1px solid {BORDER}; border-radius:6px;
                    padding:10px; color:#A8C7FF; font-family:Consolas; font-size:12px;">
META = {{"id": "my", "name": "我的按钮", "tip": "说明", "order": 40}}

def run(ctx):
    text = ctx.ocr()          # 识别选区文字
    ctx.notify("识别到 %d 个字" % len(text))
    ctx.copy_text(text)       # 复制到剪贴板</pre>
        <p style="color:{SUB}; font-size:12px;">
          保存后在设置里点「重新加载」，工具条上就会多一个按钮。
          ctx 还提供 translate() / save_image() / pin() / center_color() / pil / image 等。
        </p>
        """
