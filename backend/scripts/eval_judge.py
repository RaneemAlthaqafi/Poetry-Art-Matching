"""Absolute-score evaluation of poem -> painting matching, by genre, with a cached VLM judge.

    python -m scripts.eval_judge --methods live notags ...       # judge each method's top-1
    python -m scripts.eval_judge --methods live --no-judge       # diversity only, no API calls

1. A fixed set of excerpts (first 6 verses) from the local library, 7 per genre over 10 genres (غزل، رثاء،
   فخر، حكمة، وصف، خمريات، أطلال، مدح، هجاء، زهد), chosen by the library's own theme label or by the
   genre's vocabulary in the excerpt itself; plus a larger random sample used only for diversity.
2. Each excerpt gets the same LLM reading the site uses (cached in data/cache/poems).
3. Each method picks a painting; a VLM judge sees the poem, the painting's image and title (not the
   readings the matcher used) and scores imagery, mood, theme and overall fit from 1 to 5.
   Every judgment is cached in data/cache/eval/judge_scores.jsonl by (judge, poem, painting), so a
   method that agrees with an earlier one costs nothing and reruns are cheap.
4. Report: mean overall score (and per genre), paired wins/ties/losses against the first method, and
   diversity: distinct paintings among the top-1 picks and the largest share of any one painting,
   on the judged set and on the larger random sample.

Methods are named sets of setting overrides (see METHODS); "live" is the configuration as deployed.
"""
from __future__ import annotations

import argparse
import json
import logging
import random
import re
import sys
import threading
import time
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import numpy as np  # noqa: E402
from openai import APIConnectionError, APITimeoutError, InternalServerError, NotFoundError, RateLimitError  # noqa: E402

from app.config import get_settings  # noqa: E402
from app.llm import _data_url, _extract_json, client  # noqa: E402
from app.matching.engine import get_matcher  # noqa: E402
from app.matching.prompts import POEM_SYSTEM  # noqa: E402
from app.poetry.arabic import normalize  # noqa: E402
from app.poetry.build_library import unpack  # noqa: E402

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
logging.getLogger("httpx").setLevel(logging.WARNING)
log = logging.getLogger("eval_judge")

# Full library poems with a known live failure: their top picks are listed in every report.
#   17832 «أراك عصي الدمع» (أبو فراس): a love poem that got equestrian kings (horse gate, engine.py)
REGRESSIONS = [17832]

PER_GENRE = 7
VERSES = 6

# genre -> (library theme labels, vocabulary that must appear in the excerpt, how many distinct hits)
_W = lambda s: s.split()  # noqa: E731
GENRES = {
    "غزل": (("غزل", "رومنسيه"), [], 0),
    "رثاء": (("رثاء",), [], 0),
    "مدح": (("مدح",), [], 0),
    "هجاء": (("هجاء",), [], 0),
    "خمريات": ((), _W("خمر الخمر خمره مدام المدام مدامه الراح راح كاس الكاس كءوس الكءوس نديم النديم ندمان "
                    "ساقي الساقي سلاف سلافه صهباء الصهباء حميا شمول الشمول دن الدن ابريق اباريق قهوه القهوه "
                    "سقاني اسقني الحان دنان"), 3),
    "أطلال": ((), _W("طلل الطلل اطلال الاطلال رسوم الرسوم رسم دمن دمنه الدمن عفت عفا الربع ربع ربوع اثافي "
                    "نءي الديار ديار منزل منازل المنازل دارس دوارس اقوت اقفر"), 3),
    "زهد": ((), _W("الدنيا دنيا القبر قبر القبور قبور الموت الفناء فناء التقوي تقوي ذنوب ذنوبي الذنوب توبه "
                  "التوبه الاخره الحساب البلي الردي المنايا المنيه الحمام الزهد غرور فانيه"), 3),
    "حكمة": ((), _W("المرء الدهر الزمان الحلم العقل التجارب الحكيم الجاهل الصبر العواقب الايام الليالي "
                   "الكريم اللءيم الحزم الراي الحر الناس اخو"), 4),
    "فخر": ((), _W("نحن قومي قومنا المجد العلا العلي المعالي الكرام فخرا الفخر اباءنا ابي الشرف عزنا "
                  "العزه الاباه الابطال حمينا نحمي سادات سيوفنا الوغي"), 3),
    "وصف": ((), _W("الروض روض الرياض الزهر زهر الغيث السحاب سحاب المطر النسيم الربيع الورد الغدير "
                  "الازهار الاغصان غصن الطير الحمام النرجس البدر الطل الندي الشقاءق الياسمين الماء"), 4),
}
# a poem whose excerpt is about another genre would muddle the per-genre scores
_EXCLUDE_THEMES = {"خمريات": ("رثاء", "دينية"), "أطلال": ("مدح", "هجاء"), "حكمة": ("غزل", "رومنسيه", "مدح", "هجاء", "رثاء"),
                   "فخر": ("مدح", "هجاء", "رثاء", "غزل"), "وصف": ("رثاء", "هجاء", "مدح"), "زهد": ("غزل", "رومنسيه", "هجاء")}


def _excerpt(verses: list[list[str]]) -> str:
    return "\n".join(" ... ".join(v) for v in verses[:VERSES])


def _hits(text: str, vocab: set[str]) -> int:
    words = set(normalize(text).split())
    bare = {re.sub(r"^(?:و|ف)?(?:ب|ل|ك)?", "", w) for w in words}
    return len(vocab & (words | bare))


def build_poem_set(seed: int) -> list[dict]:
    """PER_GENRE poems per genre, distinct poets within a genre."""
    import sqlite3
    s = get_settings()
    con = sqlite3.connect(f"file:{s.library_path.as_posix()}?mode=ro&immutable=1", uri=True)
    rng = random.Random(seed)
    rows = con.execute("SELECT p.id, p.title, p.theme, p.verses, a.name, e.name, e.id FROM poems p "
                       "JOIN poets a ON a.id=p.poet_id JOIN eras e ON e.id=p.era_id "
                       "WHERE p.meter IS NOT NULL AND p.quality >= 0.5 AND p.layout='hemistichs'").fetchall()
    rng.shuffle(rows)
    out, used = [], set()
    for genre, (themes, vocab, need) in GENRES.items():
        vocab, poets, got = set(vocab), set(), []
        for pid, title, theme, blob, poet, era, era_id in rows:
            if len(got) >= PER_GENRE:
                break
            if pid in used or poet in poets or era_id == 13:
                continue
            if themes and theme not in themes:
                continue
            if theme in _EXCLUDE_THEMES.get(genre, ()):
                continue
            verses = unpack(blob)
            if len(verses) < VERSES or any(len(v) != 2 for v in verses[:VERSES]):
                continue
            text = _excerpt(verses)
            if not 150 <= len(text) <= 700:
                continue
            if vocab and _hits(text, vocab) < need:
                continue
            used.add(pid)
            poets.add(poet)
            got.append({"id": pid, "genre": genre, "poet": poet, "era": era, "title": title, "text": text})
        log.info("%s: %d poems", genre, len(got))
        out += got
    return out


def build_diversity_set(n: int, seed: int, skip: set[int]) -> list[dict]:
    import sqlite3
    s = get_settings()
    con = sqlite3.connect(f"file:{s.library_path.as_posix()}?mode=ro&immutable=1", uri=True)
    ids = [r[0] for r in con.execute("SELECT id FROM poems WHERE meter IS NOT NULL AND quality >= 0.5 "
                                     "AND layout='hemistichs'")]
    rng = random.Random(seed)
    rng.shuffle(ids)
    out = []
    for pid in ids:
        if len(out) >= n:
            break
        if pid in skip:
            continue
        blob, = con.execute("SELECT verses FROM poems WHERE id=?", (pid,)).fetchone()
        verses = unpack(blob)
        if len(verses) >= 4:
            out.append({"id": pid, "genre": "random", "text": _excerpt(verses)})
    return out


# -- API calls with backoff (offline only: the live site never waits on these) -----------------------
def call_json(model: str, messages: list, max_tokens: int, tries: int = 8, timeout: float = 90):
    delay = 4.0
    for attempt in range(tries):
        try:
            resp = client().with_options(max_retries=0, timeout=timeout).chat.completions.create(
                model=model, messages=messages, max_tokens=max_tokens, temperature=0.0)
            return _extract_json(resp.choices[0].message.content or "")
        except NotFoundError:
            raise
        except (RateLimitError, InternalServerError, APITimeoutError, APIConnectionError, ValueError,
                json.JSONDecodeError) as e:
            if attempt == tries - 1:
                raise
            log.info("%s: %s, retry in %.0fs", model, type(e).__name__, delay)
            time.sleep(delay + random.random() * 2)
            delay = min(delay * 1.7, 60)


def reading_for(text: str, fetch: bool = True) -> dict | None:
    """The site's own poem reading (same model, prompt and cache key as app.matching.readings)."""
    import hashlib
    s = get_settings()
    key = hashlib.sha256(f"{s.text_llm_model.split('/')[-1]}|{text}".encode()).hexdigest()[:24]
    path = s.cache_dir / "poems" / f"reading-{key}.json"
    if path.exists():
        return json.loads(path.read_text("utf-8"))
    if not fetch:
        return None
    try:
        r = call_json(s.text_llm_model, [{"role": "system", "content": POEM_SYSTEM},
                                         {"role": "user", "content": f"القصيدة:\n{text}"}], 4000)
    except Exception as e:  # noqa: BLE001
        log.warning("reading failed: %s", e)
        return None
    if not isinstance(r, dict):
        return None
    path.write_text(json.dumps(r, ensure_ascii=False), "utf-8")
    return r


JUDGE_SYSTEM = """أنت ناقد خبير بالشعر العربي وبالفن التشكيلي. ستُعطى قصيدة عربية ولوحة (صورتها وعنوانها).
قيّم مدى ملاءمة اللوحة لتكون صورة مرافقة لهذه القصيدة، بصرامة وإنصاف، على مقياس من 1 إلى 5:
- imagery: هل تُظهر اللوحة صور القصيدة ومشاهدها وعناصرها الحسية (لا مجرد كلمة مشتركة)؟
- mood: هل يتفق جوّ اللوحة ومشاعرها مع جوّ القصيدة (حزن الرثاء، لوعة الغزل، نشوة الخمر، وحشة الأطلال...)؟
- theme: هل يتفق موضوع اللوحة مع غرض القصيدة ومعناها؟
- overall: الحكم الإجمالي.
1 = لا علاقة أو تناقض صريح (مثلاً مشهد بهيج لقصيدة رثاء، أو معركة لقصيدة غزل)
2 = علاقة ضعيفة أو سطحية
3 = ملاءمة مقبولة في جانب واحد
4 = ملاءمة جيدة في الجو والموضوع
5 = ملاءمة ممتازة: كأن اللوحة رُسمت لهذه القصيدة
لا تتأثر بشهرة اللوحة. أجب بكائن JSON فقط:
{"imagery": n, "mood": n, "theme": n, "overall": n, "why": "جملة قصيرة"}"""


class Judge:
    def __init__(self, model: str, path: Path):
        # named with its provider ("google/gemini-3.1-flash-lite") on an aggregator: judgments are kept
        # under the bare name, so the same judge on another endpoint shares one cache
        self.call_as, self.model, self.path = model, model.split("/")[-1], path
        self.lock = threading.Lock()
        self.cache: dict[tuple, dict] = {}
        if path.exists():
            for line in path.read_text("utf-8").splitlines():
                if line.strip():
                    d = json.loads(line)
                    self.cache[(d["judge"], d["poem"], d["painting"])] = d

    def score(self, poem: dict, p: dict) -> dict | None:
        key = (self.model, poem["id"], p["id"])
        if key in self.cache:
            return self.cache[key]
        content = [{"type": "text", "text": f"القصيدة:\n{poem['text']}\n\nاللوحة: «{p['title']}» — {p['artist']}"},
                   {"type": "image_url", "image_url": {"url": _data_url(p.get("thumb") or p["image"])}}]
        try:
            ans = call_json(self.call_as, [{"role": "system", "content": JUDGE_SYSTEM},
                                         {"role": "user", "content": content}], 4000)
            d = {k: float(ans[k]) for k in ("imagery", "mood", "theme", "overall")}
        except Exception as e:  # noqa: BLE001 - left unjudged; a rerun tries again
            log.warning("judge %s failed on %s/%s: %s", self.model, poem["id"], p["id"], e)
            return None
        d.update(judge=self.model, poem=poem["id"], painting=p["id"], why=str(ans.get("why", ""))[:300])
        with self.lock:
            self.cache[key] = d
            with self.path.open("a", encoding="utf-8") as f:
                f.write(json.dumps(d, ensure_ascii=False) + "\n")
        return d


# -- query embeddings, kept on disk: the eval re-embeds the same few hundred texts every run --------
def cache_query_embeddings(texts: list[tuple[str, bool]]):
    """Embed (text, raw_poem) pairs in batches once and serve them from embedder's lru cache."""
    import hashlib
    from app.matching import embedder
    path = get_settings().cache_dir / "eval" / "query_vectors.npz"
    store = dict(np.load(path)) if path.exists() else {}
    key = lambda t, raw: hashlib.sha1(f"{raw}|{t}".encode()).hexdigest()  # noqa: E731
    todo = [(t, raw) for t, raw in dict.fromkeys(texts) if key(t, raw) not in store]
    if todo:
        log.info("embedding %d query texts", len(todo))
        qs = [embedder._query_text(t, embedder.TASK_RAW_POEM if raw else embedder.TASK_READING) for t, raw in todo]
        vecs = embedder.model().encode(qs, batch_size=8, normalize_embeddings=True, show_progress_bar=False)
        for (t, raw), v in zip(todo, vecs):
            store[key(t, raw)] = np.asarray(v, dtype=np.float32)
        np.savez(path, **store)
    original = embedder._embed_query

    def cached(text, raw_poem):
        v = store.get(key(text, raw_poem))
        return v if v is not None else original(text, raw_poem)
    embedder._embed_query = cached


# -- methods: named overrides of the matching settings ------------------------------------------------
# Every method but "live" is the baseline plus its overrides, so the names keep their meaning
# after the defaults change.
BASELINE = {"reading_weight": 0.5, "hub_weight": 0.25, "contradiction_penalty": 0.0}
METHODS: dict[str, dict] = {
    "live": {},                                      # the current defaults
    "base": BASELINE,                                # the settings before scripts/eval_judge.py
    "raw": {"use_reading": False},                   # the 4 s timeout fallback: raw poem only
    # mood/genre cross-check of the two readings (app/matching/scoring.py)
    "contra03": {"contradiction_penalty": 0.03},
    "contra06": {"contradiction_penalty": 0.06},
    "contra10": {"contradiction_penalty": 0.10},
    "reg02": {"register_bonus": 0.02},
    "reg04": {"register_bonus": 0.04},
    # hub correction variants: "hub" names an array in data/cache/eval (offline CSLS fits)
    "hub0": {"hub_weight": 0.0},
    "hub50": {"hub_weight": 0.5},
    "hubread": {"hub": "mix_k10_0.5"},
    "hubread50": {"hub": "mix_k10_0.5", "hub_weight": 0.5},
    # weights
    "rw65": {"reading_weight": 0.65},
    "rw35": {"reading_weight": 0.35},
    "views55": {"view_weights": [0.5, 0.5, 0.0]},
    "views901": {"view_weights": [0.9, 0.1, 0.0]},
    "tag0": {"tag_weight": 0.0},
    "tag10": {"tag_cap": 0.10},
    "hub75": {"hub_weight": 0.75},
    "rw80": {"reading_weight": 0.8},
    # combinations of the single changes that won round 1
    "c_hub_rw": {"hub_weight": 0.5, "reading_weight": 0.65},
    "c_hub_rw_contra": {"hub_weight": 0.5, "reading_weight": 0.65, "contradiction_penalty": 0.06},
    "c_all": {"hub_weight": 0.5, "reading_weight": 0.65, "contradiction_penalty": 0.06, "register_bonus": 0.02},
    "c_contra_reg": {"contradiction_penalty": 0.06, "register_bonus": 0.02},
    "rw100": {"reading_weight": 1.0},
    "c_rw80_hubmix25_contra": {"reading_weight": 0.8, "hub": "mix_k10_0.8", "contradiction_penalty": 0.06},
    "c_rw80_hubmix50_contra": {"reading_weight": 0.8, "hub": "mix_k10_0.8", "hub_weight": 0.5,
                               "contradiction_penalty": 0.06},
    "c_rw80_hubmix75_contra": {"reading_weight": 0.8, "hub": "mix_k10_0.8", "hub_weight": 0.75,
                               "contradiction_penalty": 0.06},
    "c_rw80_contra": {"reading_weight": 0.8, "contradiction_penalty": 0.06},
    "c_rw80_hub50_contra": {"reading_weight": 0.8, "hub_weight": 0.5, "contradiction_penalty": 0.06},
    "c_rw80_hub75_contra": {"reading_weight": 0.8, "hub_weight": 0.75, "contradiction_penalty": 0.06},
    "c_rw80_hub50_contra_reg": {"reading_weight": 0.8, "hub_weight": 0.5, "contradiction_penalty": 0.06,
                                "register_bonus": 0.02},
}


def _hub(name: str) -> np.ndarray:
    d = get_settings().cache_dir / "eval"
    if name.startswith("mix_"):                  # raw-poem CSLS and reading CSLS, as the live score mixes them
        k, a = name[4:].split("_")                # e.g. mix_k10_0.8: reading weight 0.8
        a = float(a)
        return (1 - a) * np.load(d / f"hub_raw_{k}.npy") + a * np.load(d / f"hub_read_{k}.npy")
    return np.load(d / f"{name}.npy")


def apply(m, overrides: dict):
    saved = {}
    for k, v in overrides.items():
        if k == "use_reading":
            continue
        if k == "hub":
            saved["hub"] = m.index.hub
            m.index.hub = _hub(v).astype(np.float32)
            continue
        saved[k] = getattr(m.s, k)
        setattr(m.s, k, v)
    return saved


def pick(m, poem: dict, reading: dict | None, overrides: dict) -> int:
    saved = apply(m, overrides)
    try:
        r = reading if overrides.get("use_reading", True) else None
        return m.retrieve(poem["text"], r, 1)[0][0]
    finally:
        for k, v in saved.items():
            setattr(m.index if k == "hub" else m.s, k, v)


def diversity(ids: list[str]) -> dict:
    c = Counter(ids)
    top = c.most_common(3)
    return {"distinct": len(c), "n": len(ids), "max_share": round(top[0][1] / len(ids), 3),
            "top": [[pid, n] for pid, n in top]}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--methods", nargs="+", default=["live"])
    ap.add_argument("--judges", nargs="+", default=["gemini-3.1-flash-lite"])
    ap.add_argument("--no-judge", action="store_true")
    ap.add_argument("--no-fetch", action="store_true", help="only readings already cached")
    ap.add_argument("--diversity", type=int, default=300, help="random poems for the diversity check")
    ap.add_argument("--seed", type=int, default=2026)
    ap.add_argument("--workers", type=int, default=6)
    ap.add_argument("--name", default="judge")
    ap.add_argument("--versus", help="an earlier run's name: wins/ties/losses of each method against the same "
                    "method there, poem by poem (e.g. the index before and after it grew; INDEX_NAME picks the index)")
    args = ap.parse_args()
    s = get_settings()
    out_dir = s.cache_dir / "eval"
    out_dir.mkdir(parents=True, exist_ok=True)

    set_path = out_dir / f"judge_poems_{args.seed}.json"
    if set_path.exists():
        poems = json.loads(set_path.read_text("utf-8"))
    else:
        poems = build_poem_set(args.seed)
        poems += build_diversity_set(args.diversity, args.seed, {p["id"] for p in poems})
        set_path.write_text(json.dumps(poems, ensure_ascii=False), "utf-8")
    judged = [p for p in poems if p["genre"] != "random"]
    rand = [p for p in poems if p["genre"] == "random"][: args.diversity]

    with ThreadPoolExecutor(args.workers) as pool:
        readings = list(pool.map(lambda p: reading_for(p["text"], not args.no_fetch), judged + rand))
    for p, r in zip(judged + rand, readings):
        p["reading"] = r
    log.info("readings: %d/%d", sum(r is not None for r in readings), len(readings))
    rand = [p for p in rand if p["reading"]]        # diversity of the live path (with a reading)

    from app.matching import embedder
    from app.matching.prompts import reading_to_text
    cache_query_embeddings([(embedder._head(p["text"]), True) for p in judged + rand]
                           + [(reading_to_text(p["reading"]), False) for p in judged + rand if p["reading"]])
    m = get_matcher()
    paintings = m.index.paintings
    picks = {}
    for name in args.methods:
        ov = METHODS[name] if name == "live" else {**BASELINE, **METHODS[name]}
        t0 = time.perf_counter()
        picks[name] = {p["id"]: pick(m, p, p["reading"], ov) for p in judged + rand}
        log.info("%s picked in %.1f ms/poem", name, 1000 * (time.perf_counter() - t0) / len(judged + rand))

    judges = [Judge(j, out_dir / "judge_scores.jsonl") for j in ([] if args.no_judge else args.judges)]
    if judges:
        jobs = {(p["id"], picks[n][p["id"]]) for n in args.methods for p in judged}
        by_poem = {p["id"]: p for p in judged}
        with ThreadPoolExecutor(args.workers) as pool:
            for j in judges:
                list(pool.map(lambda job, j=j: j.score(by_poem[job[0]], paintings[job[1]]), sorted(jobs)))

    def overall(pid, i):
        vals = [j.cache.get((j.model, pid, paintings[i]["id"])) for j in judges]
        vals = [v["overall"] for v in vals if v]
        return float(np.mean(vals)) if vals else None

    report = {}
    base = args.methods[0]
    for name in args.methods:
        row: dict = {}
        if judges:
            sc = {p["id"]: overall(p["id"], picks[name][p["id"]]) for p in judged}
            ok = [v for v in sc.values() if v is not None]
            row["mean"] = round(float(np.mean(ok)), 3) if ok else None
            row["judged"] = len(ok)
            row["by_genre"] = {g: round(float(np.mean([sc[p["id"]] for p in judged if p["genre"] == g
                                                       and sc[p["id"]] is not None] or [np.nan])), 2)
                               for g in GENRES}
            for sub in ("imagery", "mood", "theme"):
                vals = [j.cache.get((j.model, p["id"], paintings[picks[name][p["id"]]]["id"]))
                        for j in judges for p in judged]
                vals = [v[sub] for v in vals if v]
                row[sub] = round(float(np.mean(vals)), 3) if vals else None
            if name != base:
                b = {p["id"]: overall(p["id"], picks[base][p["id"]]) for p in judged}
                d = [sc[k] - b[k] for k in sc if sc[k] is not None and b[k] is not None]
                row["vs_" + base] = {"win": sum(x > 0 for x in d), "tie": sum(x == 0 for x in d),
                                     "loss": sum(x < 0 for x in d), "changed": sum(
                                         picks[name][p["id"]] != picks[base][p["id"]] for p in judged)}
        row["div_judged"] = diversity([paintings[picks[name][p["id"]]]["id"] for p in judged])
        row["div_random"] = diversity([paintings[picks[name][p["id"]]]["id"] for p in rand])
        report[name] = row
        log.info("%s: %s", name, json.dumps(row, ensure_ascii=False))
    # every pick with its score, so two runs (two indexes) can be compared poem by poem
    per_poem = {name: {str(p["id"]): {"painting": paintings[picks[name][p["id"]]]["id"],
                                      "overall": overall(p["id"], picks[name][p["id"]]) if p["genre"] != "random" else None}
                       for p in judged + rand} for name in args.methods}
    (out_dir / f"{args.name}_picks.json").write_text(json.dumps(per_poem, ensure_ascii=False), "utf-8")
    if args.versus:
        then = json.loads((out_dir / f"{args.versus}_picks.json").read_text("utf-8"))
        for name in args.methods:
            pairs = [(per_poem[name][str(p["id"])], then.get(name, {}).get(str(p["id"]))) for p in judged]
            d = [a["overall"] - b["overall"] for a, b in pairs if b and a["overall"] is not None and b["overall"] is not None]
            report[name]["vs_" + args.versus] = {
                "win": sum(x > 0 for x in d), "tie": sum(x == 0 for x in d), "loss": sum(x < 0 for x in d),
                "changed": sum(bool(b) and a["painting"] != b["painting"] for a, b in pairs),
                "by_genre": {g: round(float(np.mean([a["overall"] - b["overall"] for (a, b), p in zip(pairs, judged)
                                                     if p["genre"] == g and b and a["overall"] is not None
                                                     and b["overall"] is not None] or [np.nan])), 2) for g in GENRES}}
            log.info("%s vs %s: %s", name, args.versus, report[name]["vs_" + args.versus])
    from app.poetry.library import get_library
    for pid in REGRESSIONS:
        poem = get_library().poem(pid)
        text = "\n".join(" ... ".join(v) for v in poem["verses"])
        reading = reading_for(text, not args.no_fetch)
        for name in args.methods:
            ov = METHODS[name] if name == "live" else {**BASELINE, **METHODS[name]}
            saved = apply(m, ov)
            try:
                top = m.retrieve(text, reading if ov.get("use_reading", True) else None, 3)
            finally:
                for k, v in saved.items():
                    setattr(m.index if k == "hub" else m.s, k, v)
            report[name].setdefault("regressions", {})[pid] = [
                paintings[i]["title"] + (" [horse]" if m.index.horses[i] else "") for i, _ in top]
            log.info("regression %s %s: %s", pid, name, report[name]["regressions"][pid])
    (out_dir / f"{args.name}.json").write_text(json.dumps(report, ensure_ascii=False, indent=1), "utf-8")
    print(json.dumps(report, ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main()
