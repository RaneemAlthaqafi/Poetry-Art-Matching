"""Whether a poet is a woman, so a woman's poem is recited in a woman's voice.

Aldiwan does not say, so: a list of well-known women poets, then "بنت" in the name, then one short
question to the light LLM, remembered per poet on disk.
"""
from __future__ import annotations

import json
import logging
import re
import threading

from ..config import get_settings

log = logging.getLogger(__name__)

WOMEN_POETS = [
    "الخنساء", "ليلى الأخيلية", "رابعة العدوية", "ولادة بنت المستكفي", "حمدونة بنت زياد",
    "حفصة الركونية", "علية بنت المهدي", "ميسون بنت بحدل", "الخرنق بنت بدر", "عاتكة بنت زيد",
    "صفية بنت عبد المطلب", "عائشة الباعونية", "عائشة التيمورية", "وردة اليازجي", "مي زيادة",
    "نازك الملائكة", "فدوى طوقان", "سلمى الخضراء الجيوسي", "لميعة عباس عمارة", "سعاد الصباح",
    "جليلة رضا", "روضة الحاج", "ثريا العريض", "نبيلة الخطيب", "عاتكة الخزرجي",
]

_lock = threading.Lock()


def _norm(s: str) -> str:
    s = re.sub(r"[ً-ْـ]", "", s)          # tashkeel, tatweel
    s = re.sub(r"[أإآ]", "ا", s).replace("ة", "ه").replace("ى", "ي")
    return re.sub(r"\s+", " ", s).strip()


_WOMEN = [_norm(n) for n in WOMEN_POETS]


def _cache_path():
    return get_settings().cache_dir / "poet_gender.json"


def poet_is_woman(name: str | None) -> bool:
    if not name or not name.strip():
        return False
    n = _norm(name)
    if any(w in n for w in _WOMEN) or re.search(r"(^|\s)بنت\s", n):
        return True

    s = get_settings()
    if not s.llm_enabled:
        return False
    with _lock:
        path = _cache_path()
        known = json.loads(path.read_text("utf-8")) if path.exists() else {}
        if n in known:
            return known[n] == "female"
    try:
        from ..llm import chat_json
        r = chat_json(
            s.text_llm_model,
            "You identify Arabic poets. Answer with JSON only: {\"gender\": \"female\" | \"male\" | \"unknown\"}.",
            f"Is the Arabic poet «{name}» a woman or a man?",
            max_tokens=60, temperature=0,
        )
        gender = str(r.get("gender", "unknown")).lower()
    except Exception as e:  # noqa: BLE001 - unknown means the default voice
        log.warning("poet gender lookup failed for %s: %s", name, e)
        return False
    with _lock:
        known = json.loads(path.read_text("utf-8")) if path.exists() else {}
        known[n] = gender
        path.write_text(json.dumps(known, ensure_ascii=False, indent=0), "utf-8")
    return gender == "female"
