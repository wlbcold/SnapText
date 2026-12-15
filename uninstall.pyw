"""SnapText 卸载程序（打包为程序目录里的「卸载 SnapText.exe」）。

只依赖 Python 标准库 + Win32 API（不引入 Qt），单文件 exe 体积小、启动快：
  1. 确认卸载；
  2. 关闭正在运行的 SnapText（按可执行文件路径匹配，不会误杀别处的同名程序）；
  3. 取消开机自启（HKCU\\...\\Run 下的 SnapText）；
  4. 询问是否同时删除个人数据（配置 / 历史 / 日志 / 默认截图文件夹「图片\\SnapText」）；
  5. 删除程序所在文件夹（把自身拷到 %TEMP% 再删，避免「自己删自己」被占用）。
"""
import ctypes
import os
import shutil
import subprocess
import sys
import tempfile
import time
import winreg
from ctypes import wintypes
from pathlib import Path

APP = "SnapText"
RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"

MB_OK = 0x0
MB_YESNO = 0x4
MB_ICONQUESTION = 0x20
MB_ICONINFORMATION = 0x40
MB_ICONWARNING = 0x30
MB_DEFBUTTON1 = 0x0
MB_DEFBUTTON2 = 0x100
IDYES = 6

CREATE_NO_WINDOW = 0x08000000
DETACHED_PROCESS = 0x00000008

user32 = ctypes.WinDLL("user32", use_last_error=True)
kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
user32.MessageBoxW.argtypes = [wintypes.HWND, wintypes.LPCWSTR, wintypes.LPCWSTR, wintypes.UINT]
user32.MessageBoxW.restype = ctypes.c_int


def _dpi_aware():
    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(1)
    except Exception:
        try:
            user32.SetProcessDPIAware()
        except Exception:
            pass


def msg(text: str, flags: int, title: str = "卸载 SnapText") -> int:
    return int(user32.MessageBoxW(None, text, title, flags))


def install_dir() -> Path:
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parent


# ------------------------------------------------------------------ 个人数据
def data_root() -> Path:
    return Path(os.environ.get("APPDATA") or Path.home()) / APP


def default_pics_dir() -> Path:
    return Path.home() / "Pictures" / APP


def configured_save_dir(root: Path) -> Path | None:
    """读 config.json 里的保存目录（读不到或不合法返回 None）。"""
    try:
        import json

        raw = json.loads((root / "config.json").read_text(encoding="utf-8"))
        s = str(raw.get("save_dir") or "").strip()
        if s:
            return Path(s).expanduser()
    except Exception:
        pass
    return None


def remove_tree(path: Path, tries: int = 20, delay: float = 0.25) -> bool:
    """反复尝试删目录（刚被杀掉的进程 / 杀软可能短暂占用文件）。"""
    if not path.exists():
        return True
    for _ in range(max(1, tries)):
        shutil.rmtree(path, ignore_errors=True)
        if not path.exists():
            return True
        time.sleep(delay)
    return not path.exists()


def delete_user_data(root: Path, pics: Path | None) -> tuple[bool, bool]:
    """删除 %APPDATA%\\SnapText 和默认截图目录。返回 (配置已删?, 截图目录已删?)。"""
    ok_data = remove_tree(root)
    ok_pics = True
    if pics is not None and pics.exists():
        # 只清理默认的「图片\SnapText」；用户自定义过保存目录就不动，免得误删别的文件
        try:
            same = os.path.normcase(str(pics.resolve())) == os.path.normcase(
                str(default_pics_dir().resolve()))
        except Exception:
            same = False
        if same:
            ok_pics = remove_tree(pics)
    return ok_data, ok_pics


# ------------------------------------------------------------------ 开机自启
def remove_autostart() -> bool:
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY, 0,
                            winreg.KEY_SET_VALUE | winreg.KEY_QUERY_VALUE) as k:
            try:
                val, _ = winreg.QueryValueEx(k, APP)
            except FileNotFoundError:
                return False
            if not isinstance(val, str):
                return False
            winreg.DeleteValue(k, APP)
            return True
    except OSError:
        return False


# ------------------------------------------------------------------ 关闭进程
TH32CS_SNAPPROCESS = 0x2
PROCESS_TERMINATE = 0x0001
PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
SYNCHRONIZE = 0x00100000
INVALID_HANDLE_VALUE = ctypes.c_void_p(-1).value


class PROCESSENTRY32W(ctypes.Structure):
    _fields_ = [
        ("dwSize", wintypes.DWORD),
        ("cntUsage", wintypes.DWORD),
        ("th32ProcessID", wintypes.DWORD),
        ("th32DefaultHeapID", ctypes.c_size_t),
        ("th32ModuleID", wintypes.DWORD),
        ("cntThreads", wintypes.DWORD),
        ("th32ParentProcessID", wintypes.DWORD),
        ("pcPriClassBase", ctypes.c_long),
        ("dwFlags", wintypes.DWORD),
        ("szExeFile", wintypes.WCHAR * 260),
    ]


kernel32.CreateToolhelp32Snapshot.argtypes = [wintypes.DWORD, wintypes.DWORD]
kernel32.CreateToolhelp32Snapshot.restype = wintypes.HANDLE
kernel32.Process32FirstW.argtypes = [wintypes.HANDLE, ctypes.POINTER(PROCESSENTRY32W)]
kernel32.Process32NextW.argtypes = [wintypes.HANDLE, ctypes.POINTER(PROCESSENTRY32W)]
kernel32.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
kernel32.OpenProcess.restype = wintypes.HANDLE
kernel32.QueryFullProcessImageNameW.argtypes = [
    wintypes.HANDLE, wintypes.DWORD, wintypes.LPWSTR, ctypes.POINTER(wintypes.DWORD)]
kernel32.TerminateProcess.argtypes = [wintypes.HANDLE, wintypes.UINT]
kernel32.WaitForSingleObject.argtypes = [wintypes.HANDLE, wintypes.DWORD]
kernel32.WaitForSingleObject.restype = wintypes.DWORD
kernel32.CloseHandle.argtypes = [wintypes.HANDLE]


def _proc_image(pid: int) -> str:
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


def _norm(p) -> str:
    try:
        return os.path.normcase(os.path.abspath(str(p)))
    except Exception:
        return os.path.normcase(str(p))


def find_app_pids(target_dir: Path) -> list[int]:
    """找出正在运行的、位于 target_dir 下的 SnapText.exe 进程。"""
    prefix = _norm(target_dir).rstrip("\\/") + os.sep
    snap = kernel32.CreateToolhelp32Snapshot(TH32CS_SNAPPROCESS, 0)
    if not snap or snap == INVALID_HANDLE_VALUE:
        return []
    pids = []
    me = os.getpid()
    try:
        entry = PROCESSENTRY32W()
        entry.dwSize = ctypes.sizeof(PROCESSENTRY32W)
        if kernel32.Process32FirstW(snap, ctypes.byref(entry)):
            while True:
                pid = int(entry.th32ProcessID)
                if pid and pid != me and entry.szExeFile.lower() == "snaptext.exe":
                    img = _proc_image(pid)
                    if img and _norm(img).startswith(prefix):
                        pids.append(pid)
                if not kernel32.Process32NextW(snap, ctypes.byref(entry)):
                    break
    finally:
        kernel32.CloseHandle(snap)
    return pids


def kill_processes(pids: list[int]) -> int:
    killed = 0
    for pid in pids:
        h = kernel32.OpenProcess(
            PROCESS_TERMINATE | PROCESS_QUERY_LIMITED_INFORMATION | SYNCHRONIZE, False, pid)
        if not h:
            continue
        try:
            if kernel32.TerminateProcess(h, 1):
                kernel32.WaitForSingleObject(h, 3000)
                killed += 1
        finally:
            kernel32.CloseHandle(h)
    if killed:
        time.sleep(0.4)      # 等系统释放日志 / 配置文件的句柄
    return killed


# ------------------------------------------------------------------ 自删除
def spawn_cleanup(target: Path, silent: bool = False):
    """把自身拷到 %TEMP% 后重启为清理进程，再删掉整个 target 目录。"""
    me = Path(sys.executable)
    tmp = Path(tempfile.gettempdir()) / f"SnapText-uninstall-{os.getpid()}.exe"
    shutil.copy2(me, tmp)
    args = [str(tmp), "--cleanup", str(target), str(os.getpid())]
    if silent:
        args.append("--silent")
    subprocess.Popen(
        args,
        creationflags=CREATE_NO_WINDOW | DETACHED_PROCESS,
        close_fds=True,
    )


def _schedule_self_delete(path: Path):
    # 直接传命令行字符串：避免 list2cmdline 把内层引号转义坏，cmd /c 认不出来
    cmdline = f'cmd.exe /d /c ping -n 2 127.0.0.1 >nul & del /f /q "{path}"'
    try:
        subprocess.Popen(
            cmdline,
            creationflags=CREATE_NO_WINDOW | DETACHED_PROCESS,
            close_fds=True,
        )
    except Exception:
        pass


def cleanup_mode(target: Path, wait_pid: int, silent: bool) -> int:
    """在 %TEMP% 里的副本：等原进程退出 -> 删除安装目录 -> 提示 -> 删自己。"""
    if wait_pid:
        h = kernel32.OpenProcess(SYNCHRONIZE, False, wait_pid)
        if h:
            kernel32.WaitForSingleObject(h, 10000)
            kernel32.CloseHandle(h)
    time.sleep(0.2)
    ok = remove_tree(target, tries=40, delay=0.25)
    if not silent:
        if ok:
            msg("SnapText 已卸载。\n\n程序文件夹已删除：\n" + str(target),
                MB_OK | MB_ICONINFORMATION, "卸载完成")
        else:
            left = target if target.exists() else target
            msg("程序已卸载，但以下文件夹没能完全删除：\n" + str(left) +
                "\n\n可能有文件正在被占用，请关闭相关窗口后手动删除它。",
                MB_OK | MB_ICONWARNING, "卸载完成")
    _schedule_self_delete(Path(sys.executable))
    return 0


# ------------------------------------------------------------------ 主流程
def main() -> int:
    argv = sys.argv[1:]
    silent = "--silent" in argv

    if "--cleanup" in argv:
        i = argv.index("--cleanup")
        target = Path(argv[i + 1]) if len(argv) > i + 1 else install_dir()
        wait_pid = int(argv[i + 2]) if len(argv) > i + 2 else 0
        return cleanup_mode(target, wait_pid, silent)

    _dpi_aware()

    target = install_dir()
    if "--dir" in argv:
        i = argv.index("--dir")
        if len(argv) > i + 1:
            target = Path(argv[i + 1]).resolve()

    # 安全检查：必须是正常的 SnapText 程序目录，绝不能是盘符根目录 / 用户主目录
    valid = (len(target.parts) >= 3 and target != Path.home()
             and (target / "SnapText.exe").exists())
    if not valid:
        if silent:
            return 2
        msg("这里没有找到 SnapText.exe。\n\n请把「卸载 SnapText.exe」放回 "
            "SnapText 文件夹里（和 SnapText.exe 在一起）再运行。",
             MB_OK | MB_ICONWARNING)
        return 2

    if not silent:
        r = msg("确定要卸载 SnapText 吗？\n\n"
                "• 关闭正在运行的 SnapText\n"
                "• 取消开机自启\n"
                "• 删除程序文件夹：\n  " + str(target) + "\n\n"
                "卸载后如需再次使用，重新解压安装包即可。",
                MB_YESNO | MB_ICONQUESTION | MB_DEFBUTTON1)
        if r != IDYES:
            return 0

    # 是否同时删除个人数据
    delete_data = "--delete-data" in argv
    if not silent and "--keep-data" not in argv:
        r = msg("是否同时删除你的个人数据？\n\n"
                "• 配置、快捷键设置、最近截图历史、日志\n"
                "  （%APPDATA%\\SnapText）\n"
                "• 默认截图文件夹「图片\\SnapText」里已保存的图片\n\n"
                "点「否」会保留这些文件（以后重装还能接着用）；\n"
                "自定义过的保存目录不会被动。",
                MB_YESNO | MB_ICONWARNING | MB_DEFBUTTON2)
        delete_data = (r == IDYES)
    elif "--keep-data" in argv:
        delete_data = False

    # 1) 关掉正在运行的程序
    pids = find_app_pids(target)
    killed = kill_processes(pids)

    # 2) 取消开机自启
    startup_removed = remove_autostart()

    # 3) 个人数据
    data_ok = pics_ok = True
    saved_dir = None
    if delete_data:
        root = data_root()
        saved_cfg = configured_save_dir(root)
        if saved_cfg is not None:
            try:
                same = _norm(saved_cfg) == _norm(default_pics_dir())
            except Exception:
                same = False
            if not same:
                saved_dir = saved_cfg
        data_ok, pics_ok = delete_user_data(root, default_pics_dir())

    # 4) 删程序目录：卸载器在目录里就交给 %TEMP% 副本删，否则直接删
    inside = _norm(target) == _norm(install_dir())
    if getattr(sys, "frozen", False) and inside:
        try:
            spawn_cleanup(target, silent)
        except Exception as e:
            if not silent:
                msg("启动清理进程失败：" + str(e) + "\n\n请关闭 SnapText 后手动删除文件夹：\n"
                    + str(target), MB_OK | MB_ICONWARNING)
            return 1
        return 0

    ok = remove_tree(target)
    if not silent:
        lines = ["SnapText 已卸载。" if ok else
                 "程序已卸载，但文件夹没能完全删除，请手动删除：\n" + str(target)]
        if delete_data:
            if data_ok:
                lines.append("个人数据：已删除。" + ("" if pics_ok else
                                               "\n（截图文件夹有文件未能删除。）"))
            else:
                lines.append("个人数据：部分文件未能删除，可在 %APPDATA%\\SnapText 手动清理。")
            if saved_dir is not None:
                lines.append("你自定义的保存目录未动：" + str(saved_dir))
        else:
            lines.append("个人数据已保留（重装可继续使用）。")
        msg("\n\n".join(lines), MB_OK | (MB_ICONINFORMATION if ok else MB_ICONWARNING),
            "卸载完成")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
