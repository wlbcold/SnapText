# SnapText · 截图识字 / 翻译 / 取色小工具

按一个**组合快捷键**唤起，画面定格、自动高亮你正在用的那个窗口，拖一下就框住想要的部分，松手就能：
加标注（箭头/框/文字/马赛克/序号）、复制图片、保存、提取文字、翻译、取色、二维码、贴图、搜索。
**全程离线识别**，截图不上传任何服务器。

![用法](docs/usage.png)

⬇️ 直接下载：[**Releases**](https://github.com/wlbcold/SnapText/releases) —— 免安装，解压即用（Windows 10/11 64 位）。

---

## 一、下载与启动

### 方式 1：下载免安装包（推荐给普通用户）

1. 打开 [Releases](https://github.com/wlbcold/SnapText/releases)，下载最新的 `SnapText-win64-*.zip`。
2. 解压到任意目录（不要放在 C 盘受保护目录），双击 `SnapText.exe`。
3. 第一次运行会弹出使用说明，点「知道了」。
4. 启动后没有主窗口，图标常驻右下角托盘区（可能被折叠在 `^` 里），右键图标有全部菜单。
5. 想开机自启：托盘图标右键 →「开机自启」打勾。

> 首次运行若弹出蓝色 SmartScreen 提示 → 「更多信息」→「仍要运行」（个人程序没有数字签名）。
> `SnapText.exe` 必须和 `_internal`、`plugins` 两个文件夹放在一起，**不能单独拷走**。
> 配置存在 `%APPDATA%\SnapText`，截图默认存 `图片\SnapText`，升级时直接覆盖解压即可，配置不丢。
>
> **卸载**：双击文件夹里的 `卸载 SnapText.exe`，或托盘右键 →「卸载 SnapText…」（关闭程序、取消开机自启、删除程序文件夹，并可选择是否删除配置 / 历史 / 截图）。

### 方式 2：从源码运行（开发者）

```bash
git clone https://github.com/wlbcold/SnapText.git
cd SnapText
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
python run.pyw
```

需要 Python 3.10+（开发环境是 3.13）、Windows 10/11。打包见文末「从源码构建」。

## 二、怎么用

**默认快捷键：`Ctrl + Alt + X`**（可自由改，见第三节）

| 操作 | 说明 |
| --- | --- |
| 按 `Ctrl+Alt+X` | 冻结画面进入框选，自动高亮你当前正在用的窗口 |
| **单击** | 直接选中整个窗口 |
| **按住左键拖动** | 自由框选任意区域，松手后选区保留 |
| 松手后 | 选区旁出现两行工具条：上排 `箭头` `矩形` `椭圆` `画笔` `文字` `马赛克` `序号` `样式` `撤销` `清除`，下排 `复制图片` `保存` `提取文字` `翻译` `取色` `HEX/RGB/HSL` `二维码` `贴图` `搜索`（选得很大、或贴着屏幕边角时，工具条会自动挪到选区内部的右下角，始终完整可见） |
| 拖动选区 / 拉 8 个白色控制点 | 移动、缩放已经框好的区域 |
| `A` `R` `E` `B` `X` `M` `N` | 切到箭头 / 矩形 / 椭圆 / 画笔 / 文字 / 马赛克 / 序号，然后在选区里拖 |
| `Ctrl+Z` / `Delete` | 撤销上一个标注 / 清空全部标注 |
| `S` | 打开「标注样式」面板（颜色 / 线宽 / 字号 / 马赛克粒度） |
| `C` / `F` | 复制鼠标处颜色 / 切换颜色格式（HEX ↔ RGB ↔ HSL） |
| 回车 或 `Ctrl+C` | 复制图片 |
| `Ctrl+S` / `T` | 保存图片 / 翻译（默认在选区里出译文气泡，可切回结果窗口） |
| `Esc` 或 鼠标右键 | 取消（正在标注时先退出标注模式） |
| 托盘图标右键 → 立即框选 | 不想按快捷键时直接进入框选 |
| `Ctrl+Alt+R` | 按上次框选的区域重截（区域预先选好，可再微调） |

要点：

- **不拦截鼠标**：程序只用系统级快捷键注册唤起，鼠标事件一个都不接管，所以不会出现鼠标卡死。
- **唤出就替你选好窗口**：按快捷键的一瞬间，正在用的那个窗口（比如 WorkBuddy）已经被整窗高亮，**单击直接截它**；鼠标不动就一直保持，想换窗口再把鼠标挪过去，高亮会跟着走；在桌面上直接拖就是自由框选。
- 框选时屏幕冻结并变暗，选中区域保持原样亮度；选区左上角标出尺寸（物理像素），鼠标旁有放大镜 + 颜色值。
- 自动高亮窗口用的是 DWM 真实视觉边界，圆角窗口也不会多出透明边。
- 除「取色」外，点任何动作后冻结画面立即收起，不会挡住后面的窗口。

### 标注

点工具条上排的工具，然后在选区里拖动：

| 工具 | 键 | 说明 |
| --- | --- | --- |
| 箭头 | `A` | 指向要说明的位置，箭头大小跟着线宽走 |
| 矩形 / 椭圆 | `R` / `E` | 框住要强调的内容 |
| 画笔 | `B` | 自由手写，适合圈圈画画 |
| 文字 | `X` | 点一下出现输入框，回车确认（默认红字白描边，任何背景都看得清） |
| 马赛克 | `M` | 拖动涂抹，把手机号、身份证、金额糊掉 |
| 序号 | `N` | 点一下放一个递增编号，做步骤说明很方便 |

`Ctrl+Z` 撤销、`Delete` 清空；再点一次同一个工具就退出标注模式。
**复制 / 保存 / 提取文字 / 翻译 用的都是标注后的成品图**，不用再另外合成。

#### 自定义样式

点工具条上的 `样式`（或按 `S`）弹出样式面板：

| 项 | 范围 | 说明 |
| --- | --- | --- |
| 颜色 | 12 个常用色 + 任意自定义 | 色块点一下即生效，工具条按钮上的小圆点会跟着变 |
| 线宽 | 1 ~ 12 px | 影响箭头 / 矩形 / 椭圆 / 画笔的粗细，箭头头部大小跟着走 |
| 字号 | 12 ~ 48 px | 文字标注的字号 |
| 马赛克粒度 | 4 ~ 24 | 越大块越粗、遮得越彻底；文本截图建议 6~10 |
| 文字描边 | 开 / 关 | 关掉后是纯色字，适合干净的背景 |

- 面板下方是**实时预览**（框、箭头、Aa 一起变），改完不用确认，直接看效果。
- 改动只影响**之后画**的标注，已经画好的保持原样；关掉截图后自动记住。
- 用「取色」按钮 / `C` 键复制过的颜色会自动进「最近使用」，下次一点就回来。
- 「恢复默认」一键回到红 `#FF3B30` / 3px / 18px / 粒度 10。
- 同样的选项也在 **设置 → 4. 标注样式** 里，可以不用唤起截图就直接调。

### 二维码 / 历史

- 框住二维码后点「二维码」：内容直接进剪贴板，是网址的话顺手用浏览器打开。小图、贴边的码会自动放大补边再识别一次。
- 每次复制 / 保存 / 识别 / 翻译都会留一份记录，托盘右键 →「最近截图」里可以找回，点一下重新打开结果窗口继续识别或翻译（默认保留 30 张）。

### 翻译（两种显示方式）

点工具条上的「翻译」或按 `T`，有两种呈现方式（在 **设置 → 7. 翻译 → 显示方式** 里切换）：

| 模式 | 样子 | 适合 |
| --- | --- | --- |
| **选区气泡**（默认） | 译文直接浮在选中框里；冻结画面和工具条都还在，可以继续点别的动作 | 快速看懂、边看边抄；不打断当前界面 |
| **弹出结果窗口** | 左侧预览图，右侧「文字 / 翻译」两个页签，可编辑、保存 TXT | 需要原文对照、改译文、存成文件 |

选区气泡里：

- 卡片背景跟随「工具条外观」的配色（浅底自动深字），不透明底不会被底下的字透上来干扰阅读；
- **按住气泡标题栏可以拖动到任意位置**（会夹在屏幕可见范围内），方便挪开和原文对照；双击标题栏回到默认位置；
- 点 `复制` 复制整段译文，也可以直接用鼠标**拖选其中几个词**再 `Ctrl+C`；
- 在气泡上**右键**不会关掉截图框，会弹出菜单：`复制选中文字` / `复制全部译文` / `全选译文` / `在结果窗口打开…` / `关闭气泡`；
- 点 `窗口` 切到结果窗口（原文 + 已有译文一起带过去，不会重复请求翻译）；
- 按 `Esc` 或点气泡外面收起气泡，选区和工具条还在；再按一次 `Esc` 才取消框选；
- 选中框比气泡小时气泡会改用最小可读尺寸，并始终夹在屏幕可见范围内，不会跑出去被切掉；
- 开始画标注（`A/R/E/B/X/M/N` 或点工具）时气泡会自动收起，不挡着画。

### 结果窗口（弹出模式）

- 「文字」页签：识别结果，可以直接编辑、全选复制。
- 「翻译」页签：点「翻译」按钮生成译文，默认中英互译。
- 右上角「合并换行」：把被 OCR 拆成多行的段落合并回一段（识别网页长文时好用）。
- 底部：复制文字 / 保存 TXT / 翻译 / 重新识别 / 复制图片 / 保存图片。

---

### 贴图（把一段内容钉在屏幕上）

点工具条上的「贴图」，选区会变成一个小窗浮在最上层，对照着抄、对照着改都很方便：

| 操作 | 效果 |
| --- | --- |
| 拖动 | 移动位置 |
| 滚轮 | 缩放（0.1x ~ 8x，中间会闪现当前百分比） |
| `Ctrl` / `Shift` + 滚轮 | 调不透明度（20% ~ 100%） |
| 右下角拖拽 | 等比缩放（鼠标移上去会亮起三条斜线的手柄） |
| 右键 | 复制图片 / 另存为 PNG / 缩放到 25%·50%·100%·200% / 适应屏幕 / 不透明度 / 始终置顶 / 关闭 |
| 双击 或 `Esc` | 关掉 |
| `Ctrl+C` / `Ctrl+S` | 复制到剪贴板 / 另存为 PNG（路径会顺手复制） |

- 鼠标移进贴图会描一圈边，花哨的桌面上也能一眼看出边界在哪。
- 不透明度和「始终置顶」会记在配置里，下一张贴图沿用上次的设置。

## 三、设置（托盘右键 → 设置）

| 项目 | 说明 |
| --- | --- |
| 快捷键 | 两行分别设置「唤起框选」和「按上次区域重截」：勾选 Ctrl / Alt / Shift / Win，再点按钮按一下主键（A、F1、空格都行）。下方**实时显示这个组合有没有被别的软件占用**，红色表示被占用（例如 `Ctrl+Alt+A` 通常被 QQ 截图占用） |
| 框选行为 | **唤出时自动选中你正在用的那个窗口**（鼠标不动就保持它，鼠标一动改为跟随鼠标所在的窗口）、边缘吸附、放大镜、选区外压暗程度 |
| 取色 | 默认颜色格式：`HEX #1A2B3C` / `RGB` / `HSL` |
| 标注样式 | 标注颜色、线宽、文字字号、马赛克粒度、文字描边；和截图时的「样式」面板是同一份配置 |
| 工具条外观 | 工具条 / 色值小窗的背景色（深浅都行，文字自动反色）+ 不透明度 55~100%，带实时预览 |
| 保存位置 | 图片 / 文本的保存目录 |
| 识别引擎 | 默认自动（有 RapidOCR 就用它）；「系统引擎」更快但小字容易错 |
| 翻译通道 | 默认自动（依次尝试）；建议填自己的大模型 API，质量最好 |
| 翻译显示方式 | **选区气泡**（在选中框里直接显示译文，默认）/ **弹出结果窗口**（原文 · 译文对照，可编辑保存）；气泡配色跟随工具条外观 |
| 其它 | 提示音、开机自启 |

**翻译用什么？**

- 不填任何 Key：自动使用 Google / MyMemory 免费接口，够用但偶尔不稳。
- 想稳且准：填 OpenAI 兼容的大模型接口（DeepSeek、通义、Kimi 等都可以）：
  - 大模型地址：`https://api.deepseek.com/v1`
  - Key：`sk-...`
  - 模型名：`deepseek-chat`
- 也可以填百度翻译的 appid / 密钥。

---

## 四、自己加功能（插件）

工具条上的按钮是可以自己加的：设置 →「打开插件目录」，新建一个 `.py` 文件：

```python
META = {"id": "upper", "name": "转大写", "tip": "把识别结果转成大写", "order": 40}

def run(ctx):
    text = ctx.ocr()                 # 识别选区文字（同步，约 0.3 秒）
    ctx.copy_text(text.upper())      # 复制到剪贴板
    ctx.notify("已转大写并复制")
```

保存后回到设置点「重新加载」，工具条上就多一个「转大写」按钮。

`ctx` 能拿到的东西：

| 成员 | 说明 |
| --- | --- |
| `ctx.image` | 选区截图（`QImage`） |
| `ctx.pil` | 同一张图的 `PIL.Image`（做图像处理更方便） |
| `ctx.rect` | 选区在屏幕上的位置（`QRect`） |
| `ctx.text` | 已经识别过的文字（可能为 `None`） |
| `ctx.ocr()` | 同步识别，返回文字 |
| `ctx.translate(target=None)` | 翻译识别结果 |
| `ctx.copy_text(s)` / `ctx.copy_image()` | 写剪贴板 |
| `ctx.save_image(name=None)` | 存 PNG 到保存目录 |
| `ctx.pin()` | 把图钉在屏幕上 |
| `ctx.center_color()` / `ctx.average_color()` | 取色 |
| `ctx.notify(msg)` | 右下角气泡提示 |
| `ctx.open_text_window()` | 打开识别结果窗口 |
| `ctx.run_bg(fn, on_done, on_error)` | 跑后台任务，避免卡界面 |

自带 2 个示例：`pin.py`（贴图）、`search.py`（识别后用浏览器搜索）。
插件出错只会弹一个提示，不会影响主程序。

---

## 五、常见问题

**按了快捷键没反应？**

1. 确认程序在运行（托盘有图标）。
2. 打开设置看快捷键那一行是绿色还是红色：红色说明这个组合被别的软件占了（QQ 的 `Ctrl+Alt+A`、微信的 `Alt+A` 很常见），换一个主键即可，保存后立即生效。
3. 少数以管理员权限运行的窗口（任务管理器、部分游戏）会挡住普通权限程序；这时用托盘菜单「立即框选」，或者右键以管理员身份运行。

**识别不准？**

- 设置里确认引擎是「自动」或「高精度（RapidOCR）」。
- 框小一点、只框文字本身，别把图标、边框一起框进来。
- 字太小（小于 10px）时，先把页面放大再框。

**翻译失败？**

- 免费接口偶尔被限流，重试一次或换个通道。
- 在设置里填自己的大模型 / 百度翻译 Key 最稳。

**配置在哪？**

`%APPDATA%\SnapText\config.json`，日志同目录 `snaptext.log`。
删掉 `config.json` 即恢复默认（首次运行会重新弹说明）。

**自检 / 排障：**

命令行执行 `SnapText.exe --selftest`，会把 OCR、抓屏、窗口探测、快捷键、插件、翻译的结果写到
`%APPDATA%\SnapText\selftest.txt`。

---

## 六、源码与打包

```
snaptext/
├─ app/            程序源码
│  ├─ main.py          托盘、流程调度、动作分发
│  ├─ hotkey.py        全局快捷键（RegisterHotKey）+ WM_HOTKEY 捕获
│  ├─ winutil.py       鼠标下的窗口 / DWM 真实边界
│  ├─ capture.py       多屏截图拼接
│  ├─ overlay.py       截屏选择层（整窗高亮 / 框选 / 控制点 / 工具条 / 标注 / 放大镜取色）
│  ├─ result_window.py 文字 / 翻译结果窗口
│  ├─ ocr.py           RapidOCR + Windows OCR 双引擎
│  ├─ translate.py     多通道翻译
│  ├─ translate_bubble.py 选区气泡翻译
│  ├─ qrscan.py        二维码 / 条形码识别（OpenCV）
│  ├─ history.py       最近截图历史
│  ├─ settings.py      设置界面
│  ├─ plugin_api.py    插件框架
│  └─ pin_window.py    贴图窗口
├─ plugins/         插件（可自由增删）
├─ run.pyw          源码入口
├─ uninstall.pyw    卸载程序源码（目录里的「卸载 SnapText.exe」）
├─ Uninstaller.spec 卸载程序打包配置
└─ dist/SnapText/   打包成品
```

源码运行（需 Python 3.10+）：

```bash
python -m venv .venv
.venv\Scripts\pip install PySide6 pillow requests rapidocr-onnxruntime winrt-runtime ^
    winrt-Windows.Media.Ocr winrt-Windows.Graphics.Imaging ^
    winrt-Windows.Storage.Streams winrt-Windows.Globalization ^
    winrt-Windows.Foundation winrt-Windows.Foundation.Collections
.venv\Scripts\python run.pyw
```

重新打包：

```bash
.venv\Scripts\pip install pyinstaller
.venv\Scripts\python -m PyInstaller --noconfirm --clean --noconsole --onedir ^
  --name SnapText --icon build/icon.ico ^
  --collect-data rapidocr_onnxruntime --collect-submodules rapidocr_onnxruntime ^
  --hidden-import winrt.windows.media.ocr --hidden-import winrt.windows.globalization ^
  --hidden-import winrt.windows.graphics.imaging --hidden-import winrt.windows.storage.streams ^
  --hidden-import winrt.windows.foundation --hidden-import winrt.windows.foundation.collections ^
  run.pyw
xcopy /E /I plugins dist\SnapText\plugins
```

打包后可删掉 `dist\SnapText\_internal\cv2\opencv_videoio_ffmpeg*.dll`（视频解码用不到，省 40MB）。

---

## 七、技术要点

- **唤起**：`RegisterHotKey` 注册系统级组合键（默认 `Ctrl+Alt+X`），Qt 的 native event filter 捕获 `WM_HOTKEY`。不安装任何鼠标钩子，鼠标行为完全不受影响。
- **选窗口**：唤起时先在**抓屏之前**用 `GetForegroundWindow` 记下你正在用的窗口（显示覆盖层后前台就变成自己了，晚一步只会拿到自己）；鼠标移动超过 5px 后改为 `EnumWindows` 按 z 序找鼠标下的窗口。窗口边界用 `DwmGetWindowAttribute(DWMWA_EXTENDED_FRAME_BOUNDS)` 取真实视觉边界（去掉不可见的拖拽边框）。按进程 exe 路径排除所有 SnapText 自己的窗口，多个实例并存也不会框到自己。
- **截图**：`QScreen.grabWindow` 按显示器逐个抓取后拼接成整张虚拟桌面，框选时直接从原图裁剪，保留物理像素原始分辨率；高 DPI 下按 scale 换算窗口矩形。
- **工具条落点**：多显示器的虚拟桌面常常是 L 形（各屏分辨率、起始坐标都不一样），只按覆盖层矩形摆工具条会落到"没有任何屏幕"的空洞上，看起来就被切成两半。现在先找出与选区重叠面积最大的那块屏幕的 `availableGeometry`（已扣任务栏），再依次尝试「选区下方 → 上方 → 选区内部右下角 → 内部右上角」，取第一个能完整放下且留 8px 边距的位置，保证工具条永远整块可见。
- **取色**：直接从原图取像素，HEX / RGB / HSL 三种表达，可复制并记住上次格式。
- **OCR**：RapidOCR（PP-OCR 模型 + onnxruntime）为主，Windows 自带 OCR 为备；小图自动放大提升小字准确率。
- **翻译**：多通道自动降级（大模型 → 百度 → Google → MyMemory）。
- 全程离线识别，只有点「翻译」才会联网。

---

## 八、从源码构建

```bash
pip install pyinstaller
pyinstaller SnapText.spec --noconfirm
pyinstaller Uninstaller.spec --distpath dist_new_uninst --workpath build/uninst --noconfirm
copy "dist_new_uninst\卸载 SnapText.exe" "dist\SnapText\卸载 SnapText.exe"
```

产物在 `dist/SnapText/`（onedir 模式），把整个文件夹压成 zip 即可分发；`卸载 SnapText.exe` 要一起放在 SnapText 文件夹里（单文件、不依赖 Qt）。
`SnapText.exe --selftest` 会跑一遍自检（快捷键注册、抓屏、OCR、翻译、二维码、插件），
结果写到 `%APPDATA%\SnapText\selftest.txt`。

## 九、说明

- 识别引擎：RapidOCR（PP-OCR + onnxruntime，默认）/ Windows 自带 OCR（更轻）
- 翻译：默认走免费通道（Google / MyMemory），想稳可以在设置里填自己的大模型 API（OpenAI 兼容）
- 只用系统级快捷键 `RegisterHotKey`，不装任何鼠标钩子，不会卡鼠标
- 仓库不含构建产物和虚拟环境；发版时把打包好的 zip 传到 Releases
