"""SnapText 入口（双击即可，无控制台窗口）。"""
import os
import sys
import traceback

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))


def _write_crash(exc: BaseException):
    """无控制台时把崩溃信息写到文件，方便排障。"""
    try:
        from pathlib import Path

        base = Path(os.environ.get("APPDATA") or Path.home()) / "SnapText"
        base.mkdir(parents=True, exist_ok=True)
        (base / "crash.log").write_text(
            "".join(traceback.format_exception(type(exc), exc, exc.__traceback__)),
            encoding="utf-8",
        )
    except Exception:
        pass


if __name__ == "__main__":
    try:
        from app.main import main

        code = main()
    except BaseException as exc:      # noqa: BLE001 —— 保证异常可追溯
        _write_crash(exc)
        raise
    sys.exit(code)
