"""Arabic titles and artist names for paintings that have none.

A museum gives its titles in English, French or Dutch; the site is read in Arabic. Titles are
translated and artist names written in Arabic letters by the text model, in batches, and kept in
data/cache/titles_ar.json so a rebuilt index gets them again without a model call.

    python -m scripts.arabic_titles            # translate what is missing, then write the index
    python -m scripts.arabic_titles --apply    # only write cached names into the index
"""
from __future__ import annotations

import argparse
import json
import logging
import re
from concurrent.futures import ThreadPoolExecutor

from app.config import get_settings
from app.llm import chat_json

log = logging.getLogger("arabic_titles")
BATCH = 40
ARABIC = re.compile(r"[\u0621-\u064A]")

SYSTEM = """أنت مترجم فني لمتحف عربي. تصلك قائمة لوحات: لكل لوحة رقم، وعنوانها بلغة أجنبية، وربما اسم رسامها.
أعد كائن JSON واحداً مفاتيحه الأرقام نفسها، وقيمة كل مفتاح كائن فيه:
- "t": عنوان اللوحة بالعربية الفصحى، ترجمة أمينة موجزة كما تُكتب في بطاقات المتاحف، بلا تشكيل وبلا شرح ولا إضافة. أسماء الأعلام والأماكن تُكتب بحروف عربية بصيغتها المعروفة (Venice = البندقية، Seine = السين).
- "a": اسم الرسام بحروف عربية بصيغته الشائعة (Claude Monet = كلود مونيه). إن لم يصلك اسم أو كان مجهولاً فاكتب "".
لا تكتب شيئاً خارج الكائن."""


def _ask(batch: list[dict]) -> dict:
    lines = [f'{i}. العنوان: {p["title"]}' + (f' | الرسام: {p["artist"]}' if p.get("_want_artist") else "")
             for i, p in enumerate(batch, 1)]
    try:
        ans = chat_json(get_settings().text_llm_model, SYSTEM, "\n".join(lines), max_tokens=6000, temperature=0.1)
    except Exception as e:  # noqa: BLE001 - one batch failing must not lose the others
        log.warning("batch failed: %s", str(e)[:120])
        return {}
    out = {}
    for i, p in enumerate(batch, 1):
        r = ans.get(str(i)) if isinstance(ans, dict) else None
        if not isinstance(r, dict):
            continue
        t, a = str(r.get("t") or "").strip(), str(r.get("a") or "").strip()
        got = {}
        if ARABIC.search(t) and len(t) <= 160:
            got["t"] = t
        if p.get("_want_artist") and ARABIC.search(a) and len(a) <= 80:
            got["a"] = a
        if got:
            out[p["id"]] = got
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--apply", action="store_true", help="only write cached names into the index")
    ap.add_argument("--parallel", type=int, default=8)
    args = ap.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(message)s")
    logging.getLogger("httpx").setLevel(logging.WARNING)
    s = get_settings()
    index = s.index_dir / "paintings.json"
    cache_path = s.cache_dir / "titles_ar.json"
    paintings = json.loads(index.read_text(encoding="utf-8"))
    cache = json.loads(cache_path.read_text(encoding="utf-8")) if cache_path.exists() else {}

    if not args.apply:
        todo = []
        for p in paintings:
            have = cache.get(p["id"], {})
            want_t = not p.get("title_ar") and "t" not in have and p.get("title")
            want_a = not p.get("artist_ar") and "a" not in have and p.get("artist")
            if want_t or want_a:
                todo.append({"id": p["id"], "title": p.get("title") or "", "artist": p.get("artist") or "",
                             "_want_artist": bool(want_a)})
        log.info("%d paintings need a name, %d cached", len(todo), len(cache))
        batches = [todo[i:i + BATCH] for i in range(0, len(todo), BATCH)]
        with ThreadPoolExecutor(args.parallel) as pool:
            for n, got in enumerate(pool.map(_ask, batches), 1):
                for pid, v in got.items():
                    cache.setdefault(pid, {}).update(v)
                if n % 10 == 0 or n == len(batches):
                    cache_path.write_text(json.dumps(cache, ensure_ascii=False), encoding="utf-8")
                    log.info("%d/%d batches", n, len(batches))

    titles = artists = 0
    for p in paintings:
        have = cache.get(p["id"], {})
        if not p.get("title_ar") and have.get("t"):
            p["title_ar"] = have["t"]
            titles += 1
        if not p.get("artist_ar") and have.get("a"):
            p["artist_ar"] = have["a"]
            artists += 1
    index.write_text(json.dumps(paintings, ensure_ascii=False), encoding="utf-8")
    left = sum(1 for p in paintings if not p.get("title_ar"))
    log.info("written: %d titles, %d artists; %d paintings still without an Arabic title", titles, artists, left)


if __name__ == "__main__":
    main()
