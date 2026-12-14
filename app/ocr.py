"""OCR 引擎封装。

两个引擎：
* rapid  —— RapidOCR（PP-OCR 模型 + onnxruntime），准确率高，推荐；
* windows—— Windows 自带 OCR，启动快、零依赖，小字准确率一般。

引擎选择：config 的 ocr.engine = auto / rapid / windows。
auto 时有 rapid 就用 rapid。
"""
import asyncio
import logging
import re
import threading

from PySide6.QtCore import QObject, QThread, Signal
from PySide6.QtGui import QImage

from .imgutil import qimage_to_pil

log = logging.getLogger("snaptext")

_CJK = r"\u3400-\u4dbf\u4e00-\u9fff\uf900-\ufaff\u3000-\u303f\uff00-\uffef"
_local = threading.local()

RAPID_KWARGS = dict(
    use_angle_cls=False,
    width_height_ratio=-1,      # 关键：否则宽图会被当成单行、跳过检测
    min_height=0,
    det_limit_side_len=1536,
    det_limit_type="max",
    det_model_path="",
)


# ------------------------------------------------------------------ 引擎可用性
def rapid_available() -> bool:
    try:
        import rapidocr_onnxruntime  # noqa: F401

        return True
    except Exception:
        return False


def windows_available() -> bool:
    return bool(_windows_languages())


def _windows_languages():
    try:
        from winrt.windows.media.ocr import OcrEngine

        return [l.language_tag for l in OcrEngine.available_recognizer_languages]
    except Exception as e:
        log.warning("枚举 Windows OCR 语言失败: %s", e)
        return []


available_languages = _windows_languages


def resolve_engine(cfg) -> str:
    want = (cfg.get("ocr.engine", "auto") or "auto").lower()
    if want == "rapid" and rapid_available():
        return "rapid"
    if want == "windows" and windows_available():
        return "windows"
    if rapid_available():
        return "rapid"
    if windows_available():
        return "windows"
    raise RuntimeError("没有可用的 OCR 引擎")


# ------------------------------------------------------------------ RapidOCR
def _rapid_instance():
    inst = getattr(_local, "rapid", None)
    if inst is None:
        import logging as _lg

        _lg.getLogger("rapidocr_onnxruntime").setLevel(_lg.ERROR)
        _register_rapidocr_aliases()
        from rapidocr_onnxruntime import RapidOCR

        inst = RapidOCR(**RAPID_KWARGS)
        _local.rapid = inst
    return inst


def _register_rapidocr_aliases():
    """rapidocr 用裸模块名导入子模块；打包成 exe 后需要把别名登记到 sys.modules。"""
    import importlib
    import sys as _sys

    for name in ("ch_ppocr_v3_det", "ch_ppocr_v3_rec", "ch_ppocr_v2_cls"):
        if name in _sys.modules:
            continue
        try:
            _sys.modules[name] = importlib.import_module(f"rapidocr_onnxruntime.{name}")
        except Exception as e:
            log.debug("别名 %s 注册失败: %s", name, e)


def _rapid_lines(qimg: QImage):
    import cv2
    import numpy as np

    pil = qimage_to_pil(qimg)
    arr = np.array(pil)[:, :, ::-1]  # RGB -> BGR
    h, w = arr.shape[:2]
    # 小图放大有助识别（尤其 12~16px 的界面文字）
    if h < 400:
        f = 2.0
    elif h < 800:
        f = 1.5
    else:
        f = 1.0
    if f > 1.0:
        arr = cv2.resize(arr, None, fx=f, fy=f, interpolation=cv2.INTER_CUBIC)

    res, _elapse = _rapid_instance()(arr)
    if not res:
        return []

    items = []
    for box, text, _score in res:
        xs = [p[0] for p in box]
        ys = [p[1] for p in box]
        items.append((min(xs), min(ys), max(xs), max(ys), str(text)))
    items.sort(key=lambda it: (it[1] + it[3]) / 2)

    # 按纵向中心聚类成行
    rows = []
    for it in items:
        cy = (it[1] + it[3]) / 2
        hh = max(6.0, it[3] - it[1])
        for row in rows:
            if abs(row["cy"] - cy) <= hh * 0.6:
                row["items"].append(it)
                row["cy"] = sum((x[1] + x[3]) / 2 for x in row["items"]) / len(row["items"])
                break
        else:
            rows.append({"cy": cy, "items": [it]})
    rows.sort(key=lambda r: r["cy"])

    lines = []
    for row in rows:
        parts = sorted(row["items"], key=lambda it: it[0])
        text = parts[0][4]
        for i in range(1, len(parts)):
            x0, y0, _x1, y1, t = parts[i]
            prev_x1 = parts[i - 1][2]
            gap = x0 - prev_x1
            line_h = max(1.0, y1 - y0)
            need_space = gap > line_h * 0.55
            if not need_space:
                need_space = bool(re.search(r"[A-Za-z0-9,.;:]$", text)
                                  and re.match(r"[A-Za-z0-9]", t))
            text += (" " if need_space else "") + t
        lines.append(text.strip())
    return [ln for ln in lines if ln]


# ------------------------------------------------------------------ Windows OCR
def _windows_engine(lang: str):
    from winrt.windows.globalization import Language
    from winrt.windows.media.ocr import OcrEngine

    cache = getattr(_local, "winengines", None)
    if cache is None:
        cache = _local.winengines = {}
    key = lang or "auto"
    if key in cache:
        return cache[key]

    eng = None
    if lang and lang not in ("auto", ""):
        try:
            eng = OcrEngine.try_create_from_language(Language(lang))
        except Exception as e:
            log.warning("创建 %s OCR 引擎失败: %s", lang, e)
    if eng is None:
        eng = OcrEngine.try_create_from_user_profile_languages()
    if eng is None:
        langs = OcrEngine.available_recognizer_languages
        if langs:
            eng = OcrEngine.try_create_from_language(langs[0])
    if eng is None:
        raise RuntimeError("系统没有可用的 OCR 语言包")
    cache[key] = eng
    return eng


def _to_software_bitmap(qimg: QImage):
    from winrt.windows.graphics.imaging import (
        BitmapAlphaMode, BitmapPixelFormat, SoftwareBitmap,
    )
    from winrt.windows.storage.streams import DataWriter

    img = qimg.convertToFormat(QImage.Format.Format_ARGB32)  # 内存序 BGRA
    w, h = img.width(), img.height()
    bpl = img.bytesPerLine()
    raw = bytes(img.constBits())
    if bpl != w * 4:
        raw = b"".join(raw[y * bpl: y * bpl + w * 4] for y in range(h))
    writer = DataWriter()
    writer.write_bytes(raw)
    sb = SoftwareBitmap.create_copy_from_buffer(
        writer.detach_buffer(), BitmapPixelFormat.BGRA8, w, h,
        BitmapAlphaMode.PREMULTIPLIED,
    )
    return sb


def _windows_lines(qimg: QImage, lang: str):
    eng = _windows_engine(lang)

    async def go():
        return await eng.recognize_async(_to_software_bitmap(qimg))

    result = asyncio.run(go())
    lines = []
    for line in result.lines:
        words = sorted(line.words, key=lambda w: w.bounding_rect.x)
        lines.append(" ".join(w.text for w in words))
    return lines


# ------------------------------------------------------------------ 统一入口
def _recognize_lines(qimg: QImage, cfg) -> list[str]:
    engine = resolve_engine(cfg)
    if engine == "rapid":
        return _rapid_lines(qimg)
    return _windows_lines(qimg, cfg.get("ocr.lang", "auto"))


def postprocess(lines, strip_cjk_spaces=True, smart_join=True) -> str:
    text = "\n".join(lines).strip()
    if not text:
        return ""
    if strip_cjk_spaces:
        # 只压掉「汉字之间」的空格，保留中英文之间的正常间距
        text = re.sub(rf"(?<=[{_CJK}])[ \t]+(?=[{_CJK}])", "", text)
        text = re.sub(r"(?<=[（(【\[])[ \t]+", "", text)
    if not smart_join:
        return text

    out = []
    for line in text.split("\n"):
        line = line.strip()
        if not line:
            if out and out[-1] != "":
                out.append("")
            continue
        if not out or out[-1] == "":
            out.append(line)
            continue
        prev = out[-1]
        if re.search(r"[。！？!?；;：:…]\s*$", prev):
            out.append(line)
        elif prev.endswith("-") and len(prev) > 2:
            out[-1] = prev[:-1] + line
        elif re.search(rf"[{_CJK}，、）)》】]$", prev):
            out[-1] = prev + line
        elif re.match(rf"^[{_CJK}]", line):
            out[-1] = prev + line
        else:
            out[-1] = prev + " " + line
    return "\n".join(out).strip()


def recognize_text(qimg: QImage, cfg) -> str:
    """同步识别（插件里可直接调用）。"""
    lines = _recognize_lines(qimg, cfg)
    return postprocess(
        lines,
        cfg.get("ocr.strip_cjk_spaces", True),
        cfg.get("ocr.smart_join", True),
    )


# ------------------------------------------------------------------ 常驻线程
class OcrService(QObject):
    """独立线程串行 OCR，避免卡界面（OCR 引擎有线程亲和性）。"""

    finished = Signal(int, str, list)
    failed = Signal(int, str)

    def __init__(self, cfg, parent=None):
        super().__init__(parent)
        self.cfg = cfg
        self._seq = 0
        self._thread = _OcrThread(self)
        self._thread.start()

    def request(self, image: QImage) -> int:
        self._seq += 1
        rid = self._seq
        self._thread.enqueue(rid, image.copy())
        return rid

    def shutdown(self):
        self._thread.stop()


class _OcrThread(QThread):
    def __init__(self, service: OcrService):
        super().__init__()
        self.service = service
        self._queue = []
        self._lock = threading.Lock()
        self._wake = threading.Event()
        self._stop = False

    def enqueue(self, rid, image):
        with self._lock:
            self._queue.append((rid, image))
        self._wake.set()

    def stop(self):
        self._stop = True
        self._wake.set()

    def run(self):
        while not self._stop:
            self._wake.wait(0.3)
            self._wake.clear()
            while True:
                with self._lock:
                    if not self._queue:
                        break
                    rid, image = self._queue.pop(0)
                try:
                    lines = _recognize_lines(image, self.service.cfg)
                    text = postprocess(
                        lines,
                        self.service.cfg.get("ocr.strip_cjk_spaces", True),
                        self.service.cfg.get("ocr.smart_join", True),
                    )
                    self.service.finished.emit(rid, text, lines)
                except Exception as e:
                    log.warning("OCR 失败: %s", e)
                    self.service.failed.emit(rid, str(e))
