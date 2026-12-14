"""Win32 窗口探测：鼠标下是哪个窗口、窗口的真实视觉边界。

用于截图时"自动选中窗口"（类似 Snipaste：鼠标移到哪个窗口就框住整个窗口）。
"""
import ctypes
import logging
import os
import sys
from ctypes import wintypes

from PySide6.QtCore import QPoint, QRect

log = logging.getLogger("snaptext")

user32 = ctypes.WinDLL("user32", use_last_error=True)
dwmapi = ctypes.WinDLL("dwmapi", use_last_error=True)
kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)

PROCESS_QUERY_LIMITED_INFORMATION = 0x1000

GA_ROOT = 2
DWMWA_EXTENDED_FRAME_BOUNDS = 9
WS_EX_TOOLWINDOW = 0x00000080
WS_EX_NOACTIVATE = 0x08000000

user32.EnumWindows.argtypes = [ctypes.WINFUNCTYPE(ctypes.c_bool, wintypes.HWND, wintypes.LPARAM),
                              wintypes.LPARAM]
user32.GetWindowRect.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.RECT)]
user32.IsWindowVisible.argtypes = [wintypes.HWND]
user32.IsIconic.argtypes = [wintypes.HWND]
user32.GetClassNameW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
user32.GetWindowLongW.argtypes = [wintypes.HWND, ctypes.c_int]
user32.GetForegroundWindow.restype = wintypes.HWND
user32.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]

SKIP_CLASSES = {"Progman", "WorkerW", "Shell_TrayWnd", "Shell_SecondaryTrayWnd",
                "Windows.UI.Core.CoreWindow", "ApplicationManager_DesktopShellWindow"}


class _RECT(ctypes.Structure):
    _fields_ = [("left", ctypes.c_long), ("top", ctypes.c_long),
                ("right", ctypes.c_long), ("bottom", ctypes.c_long)]


def _class_name(hwnd) -> str:
    buf = ctypes.create_unicode_buffer(256)
    user32.GetClassNameW(hwnd, buf, 256)
    return buf.value


def _pid_of(hwnd) -> int:
    pid = wintypes.DWORD()
    user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
    return pid.value


def _image_path(pid: int) -> str:
    """取进程可执行文件全路径；失败返回空串。"""
    if not pid:
        return ""
    h = kernel32.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, False, pid)
    if not h:
        return ""
    try:
        buf = ctypes.create_unicode_buffer(1024)
        size = wintypes.DWORD(1024)
        if kernel32.QueryFullProcessImageNameW(h, 0, buf, ctypes.byref(size)):
            return buf.value
        return ""
    finally:
        kernel32.CloseHandle(h)


_OWN_IMAGE = None
_own_pid_cache = {}


def own_image_path() -> str:
    """本进程 exe 路径（缓存）。用于排除「同一程序的其它实例」。"""
    global _OWN_IMAGE
    if _OWN_IMAGE is None:
        _OWN_IMAGE = (_image_path(os.getpid()) or sys.executable or "").lower()
    return _OWN_IMAGE


def is_own_pid(pid: int) -> bool:
    """这个 pid 是不是屏趣自己（含打包版多开、开发版 python 实例）。

    只按 pid 排除是不够的：旧版本进程/重复启动的 SnapText.exe 仍会把
    自己的窗口当成"当前活动窗口"，框出来的就是自己。
    """
    if not pid:
        return False
    if pid == os.getpid():
        return True
    hit = _own_pid_cache.get(pid)
    if hit is None:
        own = own_image_path()
        img = _image_path(pid)
        hit = bool(own and img and os.path.normcase(img) == os.path.normcase(own))
        _own_pid_cache[pid] = hit
    return hit


def window_rect(hwnd):
    """物理像素矩形；优先用 DWM 的真实边界（去掉不可见的拖拽边框）。"""
    r = _RECT()
    try:
        if dwmapi.DwmGetWindowAttribute(wintypes.HWND(hwnd), DWMWA_EXTENDED_FRAME_BOUNDS,
                                        ctypes.byref(r), ctypes.sizeof(r)) == 0:
            if r.right > r.left and r.bottom > r.top:
                return QRect(r.left, r.top, r.right - r.left, r.bottom - r.top)
    except Exception:
        pass
    rc = wintypes.RECT()
    if user32.GetWindowRect(hwnd, ctypes.byref(rc)):
        return QRect(rc.left, rc.top, rc.right - rc.left, rc.bottom - rc.top)
    return QRect()


def _iter_top_windows():
    """按 z 序从上到下枚举顶层窗口。"""
    result = []

    @ctypes.WINFUNCTYPE(ctypes.c_bool, wintypes.HWND, wintypes.LPARAM)
    def cb(hwnd, _lparam):
        result.append(hwnd)
        return True

    user32.EnumWindows(cb, 0)
    return result


def window_at(phys_pt: QPoint, exclude_pids=()):
    """返回该物理像素点命中的最上层窗口 (hwnd, QRect)，找不到返回 (None, QRect())。"""
    mine = set(exclude_pids)
    for hwnd in _iter_top_windows():
        if not hwnd or not user32.IsWindowVisible(hwnd) or user32.IsIconic(hwnd):
            continue
        pid = _pid_of(hwnd)
        if pid in mine or is_own_pid(pid):
            continue
        if _class_name(hwnd) in SKIP_CLASSES:
            continue
        rect = window_rect(hwnd)
        if rect.isNull() or rect.width() < 8 or rect.height() < 8:
            continue
        if rect.contains(phys_pt):
            return hwnd, rect
    return None, QRect()


def foreground_window_rect(exclude_pids=()):
    """当前前台窗口的矩形（用来"自动选中正在使用的窗口"）。"""
    hwnd = user32.GetForegroundWindow()
    if not hwnd:
        return None, QRect()
    pid = _pid_of(hwnd)
    if pid in set(exclude_pids) or is_own_pid(pid):
        return None, QRect()
    if user32.IsIconic(hwnd) or not user32.IsWindowVisible(hwnd):
        return None, QRect()
    if _class_name(hwnd) in SKIP_CLASSES:
        return None, QRect()
    rect = window_rect(hwnd)
    if rect.isNull() or rect.width() < 8 or rect.height() < 8:
        return None, QRect()
    return hwnd, rect
