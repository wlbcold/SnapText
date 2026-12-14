"""翻译：多通道，自动降级。

provider = auto 时按 llm -> baidu -> google -> mymemory -> youdao 依次尝试，
任何一个成功就返回。也可以强制指定某个通道，或在设置里填自己的 key。
"""
import hashlib
import json
import logging
import random
import re
import time

import requests

log = logging.getLogger("snaptext")

TIMEOUT = 8
UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/124.0 Safari/537.36")

LANG_NAMES = {"zh-CN": "简体中文", "zh-TW": "繁体中文", "en": "英语", "ja": "日语", "ko": "韩语"}
TARGETS = ["smart", "zh-CN", "en", "ja", "ko"]

_PROVIDER_LABEL = {
    "llm": "大模型",
    "baidu": "百度翻译",
    "google": "Google",
    "mymemory": "MyMemory",
    "youdao": "有道",
}

_CJK_RE = re.compile(r"[\u4e00-\u9fff]")


# ------------------------------------------------------------------ 工具
def detect_lang(text: str) -> str:
    cjk = len(_CJK_RE.findall(text))
    latin = len(re.findall(r"[A-Za-z]", text))
    if cjk == 0:
        return "en"
    if latin > cjk * 3:
        return "en"
    return "zh"


def resolve_target(text: str, target: str) -> str:
    if target and target != "smart":
        return target
    return "en" if detect_lang(text) == "zh" else "zh-CN"


def _split(text: str, limit: int):
    """按行/句切分为不超过 limit 字符的片段。"""
    text = text.strip()
    if len(text) <= limit:
        return [text]
    parts, buf = [], ""
    for seg in re.split(r"(?<=[。！？!?\.\n])", text):
        if len(buf) + len(seg) > limit and buf:
            parts.append(buf)
            buf = seg
        else:
            buf += seg
    if buf.strip():
        parts.append(buf)
    # 极端情况（无标点长文本）硬切
    out = []
    for p in parts:
        while len(p) > limit:
            out.append(p[:limit])
            p = p[limit:]
        if p.strip():
            out.append(p)
    return out or [text[:limit]]


def _post(url, data=None, params=None, json_body=None, headers=None):
    h = {"User-Agent": UA}
    if headers:
        h.update(headers)
    r = requests.post(url, data=data, params=params, json=json_body, headers=h, timeout=TIMEOUT)
    r.raise_for_status()
    return r


def _get(url, params=None, headers=None):
    h = {"User-Agent": UA}
    if headers:
        h.update(headers)
    r = requests.get(url, params=params, headers=h, timeout=TIMEOUT)
    r.raise_for_status()
    return r


# ------------------------------------------------------------------ 通道
def _llm(text, target, cfg):
    base = (cfg.get("base_url") or "").strip().rstrip("/")
    key = (cfg.get("api_key") or "").strip()
    model = (cfg.get("model") or "").strip()
    if not (base and key and model):
        raise RuntimeError("未配置大模型接口")
    url = base if base.endswith("/chat/completions") else base + "/chat/completions"
    lang = LANG_NAMES.get(target, target)
    system = (
        f"你是专业翻译引擎。把用户给出的文本翻译成{lang}。"
        "要求：只输出译文本身，不要解释、不要加引号、不要重复原文；保留原文的换行与段落结构。"
    )
    payload = {
        "model": model,
        "temperature": 0.2,
        "messages": [{"role": "system", "content": system},
                     {"role": "user", "content": text}],
    }
    r = _post(url, json_body=payload,
              headers={"Authorization": f"Bearer {key}", "Content-Type": "application/json"})
    data = r.json()
    try:
        return data["choices"][0]["message"]["content"].strip()
    except Exception:
        raise RuntimeError(f"大模型返回异常: {str(data)[:200]}")


def _baidu(text, target, cfg):
    appid = (cfg.get("appid") or "").strip()
    key = (cfg.get("key") or "").strip()
    if not (appid and key):
        raise RuntimeError("未配置百度翻译 appid/key")
    to = {"zh-CN": "zh", "zh-TW": "cht", "en": "en", "ja": "jp", "ko": "kor"}.get(target, "zh")
    out = []
    for chunk in _split(text, 1800):
        salt = str(random.randint(32768, 65536))
        sign = hashlib.md5((appid + chunk + salt + key).encode("utf-8")).hexdigest()
        data = {"q": chunk, "from": "auto", "to": to,
                "appid": appid, "salt": salt, "sign": sign}
        r = _post("https://fanyi-api.baidu.com/api/trans/vip/translate", data=data)
        j = r.json()
        if "trans_result" not in j:
            raise RuntimeError(j.get("error_msg") or "百度翻译失败")
        out.append("\n".join(item["dst"] for item in j["trans_result"]))
    return "\n".join(out)


def _google(text, target, cfg):
    out = []
    for chunk in _split(text, 1500):
        r = _get("https://translate.googleapis.com/translate_a/single",
                 params={"client": "gtx", "sl": "auto", "tl": target, "dt": "t", "q": chunk})
        j = r.json()
        out.append("".join(seg[0] for seg in j[0] if seg and seg[0]))
    return "".join(out)


def _mymemory(text, target, cfg):
    tgt = {"zh-CN": "zh-CN", "en": "en-US", "ja": "ja-JP", "ko": "ko-KR"}.get(target, target)
    # MyMemory 不接受 auto 作源语言，必须给明确的语言代码
    src = "zh-CN" if detect_lang(text) == "zh" else "en-US"
    if src == tgt:
        raise RuntimeError("源语言与目标语言相同")
    out = []
    for chunk in _split(text, 480):
        r = _get("https://api.mymemory.translated.net/get",
                 params={"q": chunk, "langpair": f"{src}|{tgt}"})
        j = r.json()
        dst = (j.get("responseData") or {}).get("translatedText")
        if not dst:
            raise RuntimeError("MyMemory 无结果")
        if _bad_result(dst):
            raise RuntimeError(str(dst)[:120])
        out.append(dst)
    return "\n".join(out)


def _youdao(text, target, cfg):
    """有道免费接口已改版（返回 HTML 页面），保留占位以便将来对接。"""
    raise RuntimeError("有道免费接口已停止服务，请改用其它通道")


_PROVIDERS = {
    "llm": _llm,
    "baidu": _baidu,
    "google": _google,
    "mymemory": _mymemory,
}

# 有道网页版接口已改版（现在返回 HTML），不再计入自动通道
_AUTO_ORDER = ["llm", "baidu", "google", "mymemory"]

# 免费接口把错误信息当译文返回时的特征串
_BAD_RESULT = ("INVALID SOURCE LANGUAGE", "QUERY LENGTH LIMIT", "MYMEMORY WARNING",
               "NO QUERY SPECIFIED", "PLEASE SELECT TWO DISTINCT LANGUAGES",
               "AUTHENTICATION FAILED", "RATE LIMIT")


def _bad_result(s: str) -> bool:
    up = (s or "").upper()
    return any(tag in up for tag in _BAD_RESULT)


# ------------------------------------------------------------------ 对外
def translate(text: str, cfg: dict, target: str | None = None):
    """返回 (译文, 通道中文名)。cfg 为 config 里 translate 段的 dict。"""
    text = (text or "").strip()
    if not text:
        raise RuntimeError("没有可翻译的文字")
    cfg = cfg or {}
    target = resolve_target(text, target or cfg.get("target") or "smart")

    provider = (cfg.get("provider") or "auto").lower()
    if provider != "auto" and provider not in _PROVIDERS:
        log.info("翻译通道 %s 不可用（已下线或拼写错误），改用自动通道", provider)
        provider = "auto"
    order = _AUTO_ORDER if provider == "auto" else [provider]

    errors = []
    for name in order:
        fn = _PROVIDERS.get(name)
        if fn is None:
            continue
        sub = cfg.get(name, {}) if isinstance(cfg.get(name), dict) else {}
        if name == "llm":
            sub = cfg.get("llm", {}) or {}
        elif name == "baidu":
            sub = cfg.get("baidu", {}) or {}
        try:
            out = fn(text, target, sub)
            if out and out.strip():
                if _bad_result(out):
                    raise RuntimeError(f"接口返回错误：{out.strip()[:100]}")
                return out.strip(), _PROVIDER_LABEL.get(name, name)
            errors.append(f"{name}: 空结果")
        except Exception as e:
            log.info("翻译通道 %s 失败: %s", name, e)
            errors.append(f"{_PROVIDER_LABEL.get(name, name)}: {e}")
    raise RuntimeError("所有翻译通道都失败了（检查网络或在设置里配置大模型/百度翻译）\n" + "\n".join(errors))
