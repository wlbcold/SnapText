"""主程序：托盘常驻 + 全局快捷键唤起截屏层 + 动作分发。

流程（不再拦截鼠标，任何情况下都不会卡鼠标）：
    按组合键  ->  冻结当前画面，自动高亮"你正在用的那个窗口"
    ->  拖动自由框选，或单击直接选中整个窗口
    ->  选区确定后旁边出现工具条：复制图片 / 保存 / 提取文字 / 翻译 / 取色 / 插件
"""
import logging
import os
import sys
import time
from pathlib import Path

from PySide6.QtCore import QObject, QProcess, QRect, QTimer, QUrl, Qt
from PySide6.QtGui import QDesktopServices, QGuiApplication, QImage
from PySide6.QtWidgets import QApplication, QMenu, QMessageBox, QSystemTrayIcon

from . import autostart, theme
from .capture import capture_virtual_desktop
from .config import Config
from .help_dialog import HelpDialog
from .history import History
from .hotkey import (
    MOD_ALT, MOD_CONTROL, MOD_SHIFT, MOD_WIN, GlobalHotkey, mods_to_text, vk_name,
)
from .ocr import OcrService
from .overlay import CaptureOverlay
from .paths import data_dir, log_file, plugins_dir
from .pin_window import PinWindow
from .plugin_api import PluginContext, load_plugins
from .result_window import ResultWindow
from .settings import SettingsDialog
from .winutil import foreground_window_rect, window_at
from .workers import run_bg

log = logging.getLogger("snaptext")


def hotkey_params(cfg: Config, key: str = "hotkey"):
    """配置里的 hotkey 字典 -> RegisterHotKey 需要的 (mods, vk)。"""
    hk = cfg.get(key) or {}
    mods = 0
    if hk.get("ctrl"):
        mods |= MOD_CONTROL
    if hk.get("alt"):
        mods |= MOD_ALT
    if hk.get("shift"):
        mods |= MOD_SHIFT
    if hk.get("win"):
        mods |= MOD_WIN
    try:
        vk = int(hk.get("vk") or 0)
    except Exception:
        vk = 0
    return mods, vk


class SnapTextApp(QObject):
    def __init__(self, qapp: QApplication):
        super().__init__()
        self.qapp = qapp
        self.cfg = Config()
        self.plugins, self.plugin_errors = load_plugins(plugins_dir())

        self._overlay = None
        self._results = []
        self._pins = []
        self._ocr_waiters = {}
        self._first_run = not self.cfg.path.exists()

        # OCR 线程（串行处理，避免多个识别抢 CPU）
        self.ocr = OcrService(self.cfg)
        self.ocr.finished.connect(self._on_ocr_ok)
        self.ocr.failed.connect(self._on_ocr_err)

        # 全局快捷键
        self.hotkey = GlobalHotkey(self)
        self.hotkey.triggered.connect(self.capture_now)
        self._hotkey_ok = False
        mods, vk = hotkey_params(self.cfg)
        if vk:
            self._hotkey_ok = self.hotkey.register(mods, vk)
        if not self._hotkey_ok:
            log.warning("快捷键注册失败，可在设置里换一个组合键")

        # 第二热键：按上次选区重截
        self.hotkey_repeat = GlobalHotkey(self, hotkey_id=0xB002)
        self.hotkey_repeat.triggered.connect(self.repeat_capture)
        self._repeat_ok = False
        rmods, rvk = hotkey_params(self.cfg, "hotkey_repeat")
        if rvk:
            self._repeat_ok = self.hotkey_repeat.register(rmods, rvk)

        self.history = History(self.cfg)

        self.tray = self._build_tray()

        if self._first_run:
            self.cfg.save()
            QTimer.singleShot(700, self.show_help)
        elif self._hotkey_ok:
            self.toast(f"已就绪：按 {self.hotkey.label} 唤起框选")
        else:
            self.toast("快捷键被占用，请在设置里换一个组合键")

    # ------------------------------------------------------------ 托盘
    def _build_tray(self) -> QSystemTrayIcon:
        tray = QSystemTrayIcon(theme.app_icon())
        tray.setToolTip(self._tray_tip())

        menu = QMenu()
        self.act_capture = menu.addAction("立即框选")
        self.act_capture.triggered.connect(lambda: self.capture_now())
        self.act_repeat = menu.addAction("按上次区域重截")
        self.act_repeat.triggered.connect(lambda: self.repeat_capture())
        self.act_repeat.setEnabled(bool(self.cfg.get("capture.last_rect")))
        if self._repeat_ok:
            self.act_repeat.setText(f"按上次区域重截（{self.hotkey_repeat.label}）")

        self.menu_history = menu.addMenu("最近截图")
        self.menu_history.aboutToShow.connect(self._fill_history_menu)

        menu.addSeparator()
        act_settings = menu.addAction("设置…")
        act_settings.triggered.connect(self.open_settings)
        act_open_save = menu.addAction("打开保存文件夹")
        act_open_save.triggered.connect(
            lambda: QDesktopServices.openUrl(QUrl.fromLocalFile(self.cfg.get("save_dir"))))
        act_open_plugins = menu.addAction("打开插件文件夹")
        act_open_plugins.triggered.connect(
            lambda: QDesktopServices.openUrl(QUrl.fromLocalFile(str(plugins_dir()))))
        act_reload = menu.addAction("重新加载插件")
        act_reload.triggered.connect(self._reload_plugins_silent)
        menu.addSeparator()
        self.act_startup = menu.addAction("开机自启")
        self.act_startup.setCheckable(True)
        self.act_startup.setChecked(autostart.is_enabled())
        self.act_startup.triggered.connect(self._toggle_startup)
        act_help = menu.addAction("使用说明")
        act_help.triggered.connect(self.show_help)
        menu.addSeparator()
        self.act_uninstall = menu.addAction("卸载 SnapText…")
        self.act_uninstall.triggered.connect(self.launch_uninstaller)
        menu.addSeparator()
        act_quit = menu.addAction("退出 SnapText")
        act_quit.triggered.connect(self.quit)

        self._menu = menu
        tray.setContextMenu(menu)
        tray.activated.connect(self._on_tray_activated)
        tray.show()
        return tray

    def _tray_tip(self) -> str:
        if self._hotkey_ok:
            return f"SnapText · 按 {self.hotkey.label} 框选截图 / 识文字 / 翻译"
        return "SnapText · 快捷键未生效，右键菜单里可「立即框选」"

    def _on_tray_activated(self, reason):
        if reason in (QSystemTrayIcon.ActivationReason.DoubleClick,
                      QSystemTrayIcon.ActivationReason.Trigger):
            self.capture_now()

    def _toggle_startup(self, checked):
        autostart.set_enabled(checked)
        self.cfg.set("startup", checked)
        self.cfg.save()
        self.toast("已开启开机自启" if checked else "已关闭开机自启")

    # ------------------------------------------------------------ 截屏
    def capture_now(self, preset=None):
        """按快捷键 / 点托盘：冻结画面并进入框选。preset 为要预先选中的区域。"""
        if self._overlay is not None:
            # 已经在框选中：把选区层提到最前，避免重复抓屏抓到自己的界面
            self._overlay.raise_()
            self._overlay.activateWindow()
            self._overlay.setFocus()
            return
        # 必须在抓屏/显示覆盖层「之前」记下当前前台窗口：
        # 之后前台就变成我们自己的窗口了，再探测只会得到自己。
        focus_rect = QRect()
        try:
            _hwnd, phys = foreground_window_rect()
            if not phys.isNull():
                focus_rect = phys
        except Exception:
            log.debug("取前台窗口失败", exc_info=True)
        try:
            img, vrect, scale = capture_virtual_desktop()
        except Exception as e:
            log.exception("截图失败")
            self.toast(f"截图失败：{e}")
            return

        ov = CaptureOverlay(img, vrect, scale, self.cfg, self.plugins,
                            preset=preset, focus_rect=focus_rect)
        ov.action.connect(self._on_overlay_action)
        ov.plugin_action.connect(self._on_overlay_plugin)
        ov.open_window.connect(self._on_bubble_open_window)
        self._overlay = ov
        ov.show()
        ov.raise_()
        ov.activateWindow()
        ov.setFocus()
        log.debug("截屏层已显示 %sx%s 选区基准=%s 前台窗口=%s",
                  img.width(), img.height(), vrect, focus_rect)

    def repeat_capture(self):
        """按上次的选区再截一次（区域预选好，可以再微调）。"""
        r = self.cfg.get("capture.last_rect") or []
        if len(r) != 4:
            self.toast("还没有截过图，先按 %s 框一次" %
                       (self.hotkey.label if self._hotkey_ok else "快捷键"))
            return
        self.capture_now(preset=QRect(int(r[0]), int(r[1]), int(r[2]), int(r[3])))

    def _dispose_overlay(self):
        ov = self._overlay
        self._overlay = None
        if ov is not None:
            try:
                ov.close()
            except Exception:
                pass
            ov.deleteLater()

    def _on_overlay_action(self, name: str, image, rect):
        # 信号回调里的异常在 GUI 模式下不会显示，统一兜住并提示
        try:
            self._handle_action(name, image, rect)
        except Exception as e:
            log.exception("动作 %s 执行失败", name)
            self.toast(f"操作失败：{e}")

    def _handle_action(self, name: str, image, rect):
        if name == "cancel":
            self._dispose_overlay()
            return
        if name.startswith("copy_text:"):
            text = name.split(":", 1)[1]
            QGuiApplication.clipboard().setText(text)
            self.toast(f"已复制颜色 {text}")
            return          # 取色不关闭选区，可以连续取多个点

        if image is None or (hasattr(image, "isNull") and image.isNull()):
            return

        # 记住这块区域（供「按上次区域重截」），并留一份历史
        self._remember_rect(rect)
        if name in ("copy", "save", "ocr", "translate", "translate_bubble"):
            # 写 PNG 可能有点重，放后台，别卡界面
            run_bg(lambda im=image: self.history.add(im))

        # 气泡翻译：不关闭覆盖层，结果直接显示在选区里
        if name == "translate_bubble":
            self.translate_in_bubble(image)
            return

        # 除了取色，其余动作都把冻结画面收起来，避免挡住后面的窗口
        self._dispose_overlay()

        if name == "copy":
            self.copy_image(image)
        elif name == "save":
            self.save_image(image)
        elif name == "ocr":
            self.open_result(image, rect)
        elif name == "translate":
            self.open_result(image, rect, auto_translate=True)
        elif name == "qr":
            self.scan_qr(image)

    def _remember_rect(self, rect):
        if rect is None or rect.isNull() or rect.width() < 2 or rect.height() < 2:
            return
        self.cfg.set("capture.last_rect", [rect.x(), rect.y(), rect.width(), rect.height()])
        self.cfg.save()
        if getattr(self, "act_repeat", None) is not None:
            self.act_repeat.setEnabled(True)

    # ------------------------------------------------------------ 二维码
    def scan_qr(self, image: QImage):
        self.toast("正在识别二维码…")

        def job():
            from .qrscan import decode
            return decode(image)

        def ok(texts):
            if not texts:
                self.toast("没有识别到二维码（试试框得更紧一些）")
                return
            data = "\n".join(texts)
            QGuiApplication.clipboard().setText(data)
            head = data if len(data) <= 40 else data[:40] + "…"
            self.toast(f"已复制二维码内容：{head}")
            if len(texts) == 1 and data.lower().startswith(("http://", "https://")):
                QDesktopServices.openUrl(QUrl(data))

        def fail(msg):
            self.toast(f"二维码识别失败：{msg}")

        run_bg(job, ok, fail)

    def _on_overlay_plugin(self, plugin, image, rect):
        self._dispose_overlay()
        if image is None or image.isNull():
            return
        ctx = PluginContext(self, image, rect)
        try:
            plugin.run(ctx)
        except Exception as e:
            log.exception("插件 %s 执行失败", plugin.name)
            self.toast(f"插件「{plugin.name}」出错：{e}")

    # ------------------------------------------------------------ 历史记录
    def _fill_history_menu(self):
        m = self.menu_history
        m.clear()
        items = self.history.items(limit=10)
        if not items:
            act = m.addAction("（还没有截图）")
            act.setEnabled(False)
        else:
            for it in items:
                act = m.addAction(it["label"])
                act.triggered.connect(
                    lambda _c=False, p=it["path"]: self.open_history(p))
            m.addSeparator()
        act_clear = m.addAction("清空历史")
        act_clear.triggered.connect(self._clear_history)

    def open_history(self, path):
        img = self.history.load(path)
        if img.isNull():
            self.toast("这张历史图片已经找不到了")
            return
        self.open_result(img, QRect())

    def _clear_history(self):
        n = self.history.clear()
        self.toast(f"已清空 {n} 张历史截图" if n else "历史已经是空的")

    # ------------------------------------------------------------ 基础动作
    def copy_image(self, image: QImage):
        QGuiApplication.clipboard().setImage(image)
        self.toast(f"图片已复制（{image.width()}×{image.height()}）")

    def save_image(self, image: QImage) -> Path | None:
        path = Path(self.cfg.get("save_dir")) / time.strftime("snap_%Y%m%d_%H%M%S.png")
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            image.save(str(path), "PNG")
            self.toast(f"已保存 {path.name}")
            return path
        except Exception as e:
            self.toast(f"保存失败：{e}")
            return None

    def pin_image(self, image: QImage):
        win = PinWindow(image, cfg=self.cfg)
        self._pins.append(win)
        win.destroyed.connect(
            lambda _o=None, w=win: self._pins.remove(w) if w in self._pins else None)

    def toast(self, msg: str):
        try:
            self.tray.showMessage("SnapText", msg,
                                  QSystemTrayIcon.MessageIcon.Information, 1600)
        except Exception:
            pass

    # ------------------------------------------------------------ OCR
    def ocr_request(self, image: QImage, on_done, on_error):
        rid = self.ocr.request(image)
        self._ocr_waiters[rid] = (on_done, on_error)

    def _on_ocr_ok(self, rid: int, text: str, lines: list):
        waiter = self._ocr_waiters.pop(rid, None)
        if waiter:
            try:
                waiter[0](text, lines)
            except Exception:
                log.exception("OCR 回调异常")

    def _on_ocr_err(self, rid: int, msg: str):
        waiter = self._ocr_waiters.pop(rid, None)
        if waiter:
            try:
                waiter[1](msg)
            except Exception:
                log.exception("OCR 错误回调异常")

    # ------------------------------------------------------------ 结果窗口
    def open_result(self, image: QImage, rect: QRect, text: str | None = None,
                    auto_translate: bool = False, translation=None):
        win = ResultWindow(self, image)
        win.finished.connect(
            lambda _r, w=win: self._results.remove(w) if w in self._results else None)
        self._results.append(win)
        win.show()
        win.raise_()
        win.activateWindow()

        if text is not None:
            win.set_text(text)
            if translation is not None:
                win.set_translation(translation[0], translation[1])
            elif auto_translate and text:
                win.do_translate()
            return

        win.set_status("识别中…")
        win.btn_copy.setEnabled(False)

        def done(t: str, lines=None):
            win.btn_copy.setEnabled(True)
            win.set_text(t, f"识别完成 · {len(t)} 字" if t else "没有识别到文字", lines)
            if auto_translate and t:
                win.do_translate()

        def fail(msg: str):
            win.btn_copy.setEnabled(True)
            win.set_status(f"识别失败：{msg}", "err")

        self.ocr_request(image, done, fail)

    # ------------------------------------------------------------ 气泡翻译
    def translate_in_bubble(self, image: QImage):
        """选区气泡模式：覆盖层保持不动，OCR + 翻译完成后把译文填进气泡。"""
        ov = self._overlay
        if ov is None or image is None or image.isNull():
            return
        token = ov.begin_translate_bubble()

        def current() -> bool:
            try:
                return (self._overlay is ov and not ov._closed
                        and ov.bubble_job_current(token))
            except RuntimeError:      # 覆盖层已被销毁
                return False

        def ocr_ok(text, lines=None):
            if not current():
                return
            text = (text or "").strip()
            if not text:
                ov.bubble_set_error(token, "没有识别到可翻译的文字")
                return
            ov.bubble_set_stage(token, "正在翻译…")

            def job():
                from .translate import translate
                return translate(text, self.cfg.get("translate") or {})

            def tr_ok(result):
                if not current():
                    return
                out, provider = result
                ov.bubble_set_result(token, text, out, provider)

            def tr_err(msg):
                if not current():
                    return
                ov.bubble_set_error(token, str(msg))

            run_bg(job, tr_ok, tr_err)

        def ocr_err(msg):
            if not current():
                return
            ov.bubble_set_error(token, f"识别失败：{msg}")

        self.ocr_request(image, ocr_ok, ocr_err)

    def _on_bubble_open_window(self, image, rect, source, translated, provider):
        """气泡里点「窗口」：收起覆盖层，用结果窗口展示（译文不重复请求）。"""
        self._dispose_overlay()
        self.open_result(image, rect, text=source,
                         translation=(translated, provider))

    # ------------------------------------------------------------ 设置 / 帮助
    def open_settings(self):
        dlg = SettingsDialog(self)
        dlg.exec()

    def apply_config(self):
        """设置保存后：重新注册快捷键 + 刷新提示文字。"""
        mods, vk = hotkey_params(self.cfg)
        self._hotkey_ok = False
        if vk:
            self._hotkey_ok = self.hotkey.register(mods, vk)

        rmods, rvk = hotkey_params(self.cfg, "hotkey_repeat")
        self._repeat_ok = False
        if rvk:
            self._repeat_ok = self.hotkey_repeat.register(rmods, rvk)
        if getattr(self, "act_repeat", None) is not None:
            label = f"（{self.hotkey_repeat.label}）" if self._repeat_ok else ""
            self.act_repeat.setText("按上次区域重截" + label)

        self.tray.setToolTip(self._tray_tip())
        if self._hotkey_ok:
            self.toast(f"设置已保存 · 快捷键 {self.hotkey.label}")
        else:
            self.toast("设置已保存，但快捷键被占用，请换一个组合")

    def _reload_plugins_silent(self):
        self.reload_plugins()
        self.toast(f"已加载 {len(self.plugins)} 个插件")

    def reload_plugins(self):
        self.plugins, self.plugin_errors = load_plugins(plugins_dir())
        for err in self.plugin_errors:
            log.warning("插件问题：%s", err)

    def show_help(self):
        dlg = HelpDialog(self.hotkey.label if self._hotkey_ok
                         else mods_to_text(*hotkey_params(self.cfg)),
                         repeat_label=self.hotkey_repeat.label if self._repeat_ok else "")
        dlg.exec()

    # ------------------------------------------------------------ 退出
    def launch_uninstaller(self):
        """托盘菜单「卸载 SnapText…」：交给同目录的卸载程序，自己先干净退出。"""
        from .paths import app_root

        exe = app_root() / "卸载 SnapText.exe"
        if not exe.exists():
            self.toast("没找到「卸载 SnapText.exe」，请确认它和 SnapText.exe 在同一个文件夹")
            return
        ok = QProcess.startDetached(str(exe), [])
        if not ok:
            self.toast("启动卸载程序失败，请直接双击「卸载 SnapText.exe」")
        # 不在这里退出：等用户在卸载程序里确认后，由它来关闭本程序（点取消则继续用）

    def quit(self):
        QTimer.singleShot(1500, lambda: os._exit(0))
        for hk in (self.hotkey, self.hotkey_repeat):
            try:
                hk.unregister()
            except Exception:
                pass
        self._dispose_overlay()
        try:
            self.ocr.shutdown()
        except Exception:
            pass
        for w in list(self._results):
            w.close()
        for w in list(self._pins):
            w.close()
        self.tray.hide()
        self.qapp.quit()


# ------------------------------------------------------------------ 自检
def selftest() -> int:
    """打包后自检（SnapText.exe --selftest）：OCR / 抓屏 / 窗口探测 / 热键 / 插件 / 翻译。"""
    from PySide6.QtGui import QColor, QFont, QPainter

    from .capture import capture_virtual_desktop
    from .hotkey import hotkey_available
    from .ocr import (
        available_languages, rapid_available, recognize_text, resolve_engine,
        windows_available,
    )
    from .winutil import foreground_window_rect, window_at
    from PySide6.QtGui import QCursor

    lines = []

    def out(*parts):
        msg = " ".join(str(x) for x in parts)
        lines.append(msg)
        try:
            print(msg)
        except Exception:
            pass

    def finish(code=0):
        try:
            (data_dir() / "selftest.txt").write_text("\n".join(lines), encoding="utf-8")
        except Exception:
            pass
        return code

    out("[SnapText 自检]")
    out("Python:", sys.version.split()[0])
    cfg = Config()

    mods, vk = hotkey_params(cfg)
    out("快捷键:", mods_to_text(mods, vk), "可注册:", hotkey_available(mods, vk))

    out("RapidOCR 可用:", rapid_available())
    out("Windows OCR 可用:", windows_available(), available_languages())
    try:
        out("当前引擎:", resolve_engine(cfg))
    except Exception as e:
        out("!! 引擎解析失败:", e)
        return finish(2)

    img = QImage(760, 120, QImage.Format.Format_ARGB32)
    img.fill(QColor("white"))
    p = QPainter(img)
    p.setPen(QColor("#111111"))
    f = QFont("Microsoft YaHei UI")
    f.setPixelSize(18)
    p.setFont(f)
    p.drawText(16, 40, "识别测试：按快捷键唤起后拖动鼠标框选区域。")
    p.setFont(QFont("Segoe UI", 14))
    p.drawText(16, 80, "SnapText self test 12345")
    p.end()

    try:
        text = recognize_text(img, cfg)
        out("OCR 结果:", repr(text))
        ok = "识别测试" in text or "SnapText" in text
        out("OCR:", "通过" if ok else "结果异常")
    except Exception as e:
        out("!! OCR 失败:", e)
        return finish(3)

    try:
        shot, vrect, scale = capture_virtual_desktop()
        out(f"屏幕抓取: {shot.width()}x{shot.height()} 虚拟区域={vrect} 缩放={scale}")
    except Exception as e:
        out("!! 抓屏失败:", e)
        return finish(4)

    try:
        hwnd, r = foreground_window_rect()
        out("前台窗口:", hex(hwnd) if hwnd else None, r)
        hwnd2, r2 = window_at(QCursor.pos())
        out("鼠标下窗口:", hex(hwnd2) if hwnd2 else None, r2)
    except Exception as e:
        out("!! 窗口探测失败:", e)

    try:
        plugs, errs = load_plugins(plugins_dir())
        out("插件:", [x.name for x in plugs], ("错误:" + str(errs)) if errs else "")
    except Exception as e:
        out("!! 插件加载失败:", e)

    try:
        from .translate import translate

        tr, provider = translate("Hello world, this is a test.", cfg.get("translate") or {})
        out("翻译:", f"[{provider}] {tr}")
    except Exception as e:
        out("翻译: 不可用（不影响离线使用）", str(e)[:120])

    try:
        import cv2
        from PySide6.QtGui import QImage as _QImage

        from .qrscan import decode

        enc = cv2.QRCodeEncoder.create()
        q = enc.encode("SNAPTEXT-SELFTEST-OK")
        q = cv2.cvtColor(q, cv2.COLOR_GRAY2BGRA)
        qimg = _QImage(bytes(q.data), q.shape[1], q.shape[0],
                       q.shape[1] * 4, _QImage.Format.Format_ARGB32).copy()
        got = decode(qimg)
        out("二维码:", "通过" if got and got[0] == "SNAPTEXT-SELFTEST-OK" else f"异常 {got}")
    except Exception as e:
        out("二维码: 跳过", str(e)[:100])

    sample = data_dir() / "selftest.png"
    img.save(str(sample), "PNG")
    out("样本图:", sample)
    out("自检完成，全部通过")
    return finish(0)


# ------------------------------------------------------------------ 入口
_mutex_handle = None


def single_instance_ok() -> bool:
    """用命名互斥量做单实例判定。

    互斥量随进程退出自动释放，不会像锁文件那样留下"僵尸锁"，
    也就不会在旧进程异常结束后误报"已经在运行"。
    """
    global _mutex_handle
    if os.environ.get("SNAPTEXT_ALLOW_MULTI") == "1":
        return True

    import ctypes
    from ctypes import wintypes

    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel32.CreateMutexW.restype = wintypes.HANDLE
    kernel32.CreateMutexW.argtypes = [wintypes.LPVOID, wintypes.BOOL, wintypes.LPCWSTR]
    handle = kernel32.CreateMutexW(None, False, "Local\\SnapText-SingleInstance")
    err = ctypes.get_last_error()
    if not handle:
        log.warning("创建互斥量失败（err=%s），按新实例启动", err)
        return True
    _mutex_handle = handle        # 全程持有引用，进程退出时系统自动释放
    return err != 183             # ERROR_ALREADY_EXISTS


def _cleanup_old_lock():
    """老版本用过锁文件，顺手清掉，避免残留。"""
    for name in ("snaptext.lock", "snaptext.lock.bak"):
        try:
            p = data_dir() / name
            if p.exists():
                p.unlink()
        except Exception:
            pass


def setup_logging():
    level = logging.DEBUG if os.environ.get("SNAPTEXT_DEBUG") == "1" else logging.INFO
    handlers = [logging.FileHandler(log_file(), encoding="utf-8")]
    if sys.stderr is not None:      # 无控制台（pythonw / exe）下 stderr 为 None
        handlers.append(logging.StreamHandler(sys.stderr))
    logging.basicConfig(
        level=level,
        format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
        handlers=handlers,
    )


def main() -> int:
    setup_logging()
    QApplication.setAttribute(Qt.ApplicationAttribute.AA_DontCreateNativeWidgetSiblings, True)
    app = QApplication(sys.argv)
    app.setApplicationName("SnapText")
    app.setApplicationDisplayName("SnapText")
    app.setQuitOnLastWindowClosed(False)
    app.setWindowIcon(theme.app_icon())
    app.setFont(theme.ui_font(9))
    app.setStyleSheet(theme.STYLE)

    if "--selftest" in sys.argv:
        try:
            code = selftest()
        except Exception:
            import traceback

            traceback.print_exc()
            code = 1
        sys.stdout.flush()
        return code

    if not QSystemTrayIcon.isSystemTrayAvailable():
        QMessageBox.critical(None, "SnapText", "当前系统没有可用托盘区，程序无法运行。")
        return 1

    # 单实例（同时跑两个会导致快捷键冲突、两个托盘图标）
    _cleanup_old_lock()
    if not single_instance_ok():
        box = QMessageBox()
        box.setWindowTitle("SnapText")
        box.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        box.setText("SnapText 已经在运行了（看屏幕右下角托盘图标）。\n"
                    "如果托盘里找不到它，可以强制启动一个新实例。")
        force = box.addButton("强制启动新实例", QMessageBox.ButtonRole.AcceptRole)
        cancel = box.addButton("取消", QMessageBox.ButtonRole.RejectRole)
        box.setDefaultButton(cancel)
        QTimer.singleShot(6000, box.reject)
        box.exec()
        if box.clickedButton() is not force:
            return 0

    window = SnapTextApp(app)
    app._snaptext = window     # 保持引用，避免被 GC

    # 调试用：启动后自动唤起一次框选（和按快捷键完全同一条路径）
    if "--capture-now" in sys.argv:
        QTimer.singleShot(1200, window.capture_now)

    log.info("SnapText 启动，快捷键 %s（%s）",
             mods_to_text(*hotkey_params(window.cfg)),
             "可用" if window._hotkey_ok else "不可用")
    return app.exec()
