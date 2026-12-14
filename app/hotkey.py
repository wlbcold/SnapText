"""全局组合快捷键（RegisterHotKey）。

不再拦截鼠标：按快捷键直接唤起截屏窗口，鼠标完全不受影响。
"""
import ctypes
import logging
from ctypes import wintypes

from PySide6.QtCore import QAbstractNativeEventFilter, QObject, Signal

log = logging.getLogger("snaptext")

user32 = ctypes.WinDLL("user32", use_last_error=True)

WM_HOTKEY = 0x0312
MOD_ALT = 0x0001
MOD_CONTROL = 0x0002
MOD_SHIFT = 0x0004
MOD_WIN = 0x0008
MOD_NOREPEAT = 0x4000

user32.RegisterHotKey.argtypes = [wintypes.HWND, ctypes.c_int, wintypes.UINT, wintypes.UINT]
user32.UnregisterHotKey.argtypes = [wintypes.HWND, ctypes.c_int]

# ---------------------------------------------------------------- 按键名称
VK_NAMES = {
    0x08: "Backspace", 0x09: "Tab", 0x0D: "回车", 0x13: "Pause", 0x14: "CapsLock",
    0x1B: "Esc", 0x20: "空格", 0x21: "PgUp", 0x22: "PgDn", 0x23: "End", 0x24: "Home",
    0x25: "←", 0x26: "↑", 0x27: "→", 0x28: "↓", 0x2C: "PrintScreen", 0x2D: "Insert",
    0x2E: "Delete", 0xBA: ";", 0xBB: "=", 0xBC: ",", 0xBD: "-", 0xBE: ".",
    0xBF: "/", 0xC0: "`", 0xDB: "[", 0xDC: "\\", 0xDD: "]", 0xDE: "'",
    0x60: "小键盘0", 0x61: "小键盘1", 0x62: "小键盘2", 0x63: "小键盘3",
    0x64: "小键盘4", 0x65: "小键盘5", 0x66: "小键盘6", 0x67: "小键盘7",
    0x68: "小键盘8", 0x69: "小键盘9",
}


def vk_name(vk: int) -> str:
    if vk in VK_NAMES:
        return VK_NAMES[vk]
    if 0x70 <= vk <= 0x87:
        return f"F{vk - 0x6F}"
    if 0x30 <= vk <= 0x39:
        return chr(vk)
    if 0x41 <= vk <= 0x5A:
        return chr(vk)
    return f"0x{vk:02X}"


def mods_to_text(mods: int, vk: int) -> str:
    parts = []
    if mods & MOD_CONTROL:
        parts.append("Ctrl")
    if mods & MOD_SHIFT:
        parts.append("Shift")
    if mods & MOD_ALT:
        parts.append("Alt")
    if mods & MOD_WIN:
        parts.append("Win")
    parts.append(vk_name(vk))
    return "+".join(parts)


# ---------------------------------------------------------------- 热键管理
class GlobalHotkey(QObject):
    triggered = Signal()

    HOTKEY_ID = 0xB001

    def __init__(self, parent=None, hotkey_id: int = HOTKEY_ID):
        super().__init__(parent)
        self.HOTKEY_ID = hotkey_id      # 同一个进程里注册多个热键时用不同 id
        self._mods = 0
        self._vk = 0
        self._registered = False
        self._filter = _NativeFilter(self)
        from PySide6.QtWidgets import QApplication

        QApplication.instance().installNativeEventFilter(self._filter)

    # ---- 注册 ----
    def register(self, mods: int, vk: int) -> bool:
        self.unregister()
        if not vk:
            return False
        if user32.RegisterHotKey(None, self.HOTKEY_ID, mods | MOD_NOREPEAT, vk):
            self._mods, self._vk, self._registered = mods, vk, True
            log.info("热键已注册: %s", mods_to_text(mods, vk))
            return True
        err = ctypes.get_last_error()
        log.warning("热键注册失败 %s (err=%s)", mods_to_text(mods, vk), err)
        self._registered = False
        return False

    def unregister(self):
        if self._registered:
            user32.UnregisterHotKey(None, self.HOTKEY_ID)
            self._registered = False

    @property
    def label(self) -> str:
        return mods_to_text(self._mods, self._vk) if self._vk else "未设置"

    def set_enabled(self, flag: bool):
        if not flag:
            self.unregister()
        elif self._vk and not self._registered:
            self.register(self._mods, self._vk)


class _NativeFilter(QAbstractNativeEventFilter):
    def __init__(self, owner: GlobalHotkey):
        super().__init__()
        self.owner = owner

    def nativeEventFilter(self, event_type, message):
        try:
            if event_type in (b"windows_generic_MSG", b"windows_dispatcher_MSG"):
                msg = ctypes.cast(int(message), ctypes.POINTER(wintypes.MSG)).contents
                if msg.message == WM_HOTKEY and int(msg.wParam) == self.owner.HOTKEY_ID:
                    self.owner.triggered.emit()
                    return True, 0
        except Exception:
            pass
        return False, 0


def hotkey_available(mods: int, vk: int) -> bool:
    """测试组合键是否被系统/其它软件占用。"""
    test_id = 0xB0FF
    ok = bool(user32.RegisterHotKey(None, test_id, mods | MOD_NOREPEAT, vk))
    if ok:
        user32.UnregisterHotKey(None, test_id)
    return ok
