"""二维码 / 条形码识别。

用已经随 RapidOCR 一起打包进来的 OpenCV（cv2.QRCodeDetector），不新增依赖。
小图 / 模糊图会自动放大几档再试，尽量一次成功。
"""
import logging

log = logging.getLogger("snaptext")


def _to_gray(image):
    """QImage -> 灰度 numpy 数组（cv2 需要的格式）。"""
    import numpy as np
    from PySide6.QtGui import QImage

    img = image
    if img.format() != QImage.Format.Format_RGB888:
        img = img.convertToFormat(QImage.Format.Format_RGB888)
    w, h = img.width(), img.height()
    ptr = img.constBits()
    arr = np.frombuffer(ptr, dtype=np.uint8).reshape((h, img.bytesPerLine()))[:, : w * 3]
    arr = arr.reshape((h, w, 3))
    return np.ascontiguousarray(arr[:, :, ::-1])      # RGB -> BGR


def _try_decode(cv2, arr):
    """对一张图尝试解出所有二维码，返回去重后的内容列表。"""
    det = cv2.QRCodeDetector()
    found = []
    try:
        ok, texts, _pts, _ = det.detectAndDecodeMulti(arr)
        if ok and texts:
            found += [t for t in texts if t]
    except Exception:
        pass
    if not found:
        try:
            text, _pts, _ = det.detectAndDecode(arr)
            if text:
                found.append(text)
        except Exception:
            pass
    return found


def decode(image) -> list[str]:
    """返回识别到的二维码内容列表（可能为空）。"""
    try:
        import cv2
    except Exception as e:                                    # 理论上不会发生
        log.warning("OpenCV 不可用，无法识别二维码：%s", e)
        return []

    arr = _to_gray(image)
    h, w = arr.shape[:2]
    max_side = max(h, w)

    variants = [arr]
    # 小图放大：像素级放大（NEAREST）比插值更保真，跳过这一步经常识别不出
    if max_side <= 400:
        for s in (2, 3, 4):
            variants.append(cv2.resize(arr, None, fx=s, fy=s,
                                       interpolation=cv2.INTER_NEAREST))
    elif max_side <= 1200:
        variants.append(cv2.resize(arr, None, fx=2, fy=2,
                                   interpolation=cv2.INTER_NEAREST))
    # 补一圈白边：有些码贴边生成，缺静区
    try:
        pad = cv2.copyMakeBorder(arr, 12, 12, 12, 12, cv2.BORDER_CONSTANT,
                                 value=(255, 255, 255))
        variants += [pad, cv2.resize(pad, None, fx=2, fy=2,
                                     interpolation=cv2.INTER_NEAREST)]
    except Exception:
        pass

    out = []
    for v in variants:
        out = _try_decode(cv2, v)
        if out:
            break
    # 反色再试一次（深色背景上的浅色码）
    if not out:
        try:
            inv = cv2.bitwise_not(arr)
            out = _try_decode(cv2, inv) or _try_decode(
                cv2, cv2.resize(inv, None, fx=2, fy=2,
                                interpolation=cv2.INTER_NEAREST))
        except Exception:
            pass

    seen, uniq = set(), []
    for t in out:
        t = (t or "").strip()
        if t and t not in seen:
            seen.add(t)
            uniq.append(t)
    return uniq
