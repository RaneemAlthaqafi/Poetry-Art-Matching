"""Build the local poetry library (one SQLite file with full-text search) from the Ashaar dataset.

    python -m app.poetry.build_library            # downloads Ashaar, builds data/library.db, deletes the download
    python -m app.poetry.build_library --keep     # keep the downloaded parquet files

Ashaar (https://huggingface.co/datasets/arbml/ashaar) gathers ~254k poems with poet, era, meter and theme.
Every poet is kept by default. With --public-domain only public-domain poetry is kept: every classical
era, plus modern poets known to have died before COPYRIGHT_YEAR. Files are read in small batches, so memory stays low.
"""
from __future__ import annotations

import argparse
import collections
import glob
import hashlib
import json
import re
import shutil
import sqlite3
import time
import zlib
from pathlib import Path

from ..config import get_settings
from .arabic import clean, normalize, tashkeel_ratio

DATASET = "arbml/ashaar"
COPYRIGHT_YEAR = 1975          # poets who died before this year (50 years and more) are public domain

ERAS = [  # display order, oldest first; dataset names -> our name
    ("العصر الجاهلي", ["العصر الجاهلي", "قبل الإسلام"]),
    ("المخضرمون", ["المخضرمين"]),
    ("العصر الإسلامي", ["العصر الإسلامي"]),
    ("العصر الأموي", ["العصر الأموي"]),
    ("العصر العباسي", ["العصر العباسي"]),
    ("العصر الفاطمي", ["العصر الفاطمي"]),
    ("العصر الأندلسي", ["العصر الأندلسي", "المغرب والأندلس"]),
    ("العصر الأيوبي", ["العصر الأيوبي"]),
    ("العصر المملوكي", ["العصر المملوكي"]),
    ("عصر بين الدولتين", ["عصر بين الدولتين"]),
    ("العصر العثماني", ["العصر العثماني"]),
    ("العصر الحديث", ["العصر الحديث"]),
    ("عصر غير محدد", []),
]
ERA_OF = {src: name for name, srcs in ERAS for src in srcs}
MODERN = "العصر الحديث"
UNKNOWN_ERA = "عصر غير محدد"

SOURCES = {
    "www.aldiwan.net": "الديوان",
    "poetry.dctabudhabi.ae": "الموسوعة الشعرية",
    "www.poetsgate.com": "بوابة الشعراء",
    "adab.com": "أدب",
    "www.aldiwanalarabi.com": "الديوان العربي",
    "diwany.org": "ديواني",
}
NOT_METERS = {"عموديه", "التفعيله", "نثريه", "عامي", "شعر التفعيلة", "شعر حر", "-"}
FREE_FORMS = {"التفعيله", "شعر التفعيلة", "شعر حر", "نثريه"}
COLS = ["poem title", "poem meter", "poem verses", "poem theme", "poem url", "poet name",
        "poet description", "poet era"]

SCHEMA = """
CREATE TABLE eras(id INTEGER PRIMARY KEY, name TEXT NOT NULL);
CREATE TABLE poets(id INTEGER PRIMARY KEY, name TEXT NOT NULL, norm TEXT NOT NULL, era_id INTEGER,
                   description TEXT, poems INTEGER DEFAULT 0);
CREATE TABLE poems(id INTEGER PRIMARY KEY, poet_id INTEGER NOT NULL, title TEXT NOT NULL, meter TEXT,
                   theme TEXT, layout TEXT NOT NULL, verses BLOB NOT NULL, url TEXT, source TEXT,
                   era_id INTEGER, quality REAL);
CREATE INDEX poems_poet ON poems(poet_id);
CREATE INDEX poems_era_meter ON poems(era_id, meter);
"""


def _download(dest: Path) -> list[str]:
    from huggingface_hub import snapshot_download
    snapshot_download(DATASET, repo_type="dataset", local_dir=dest, allow_patterns=["data/*.parquet"])
    return sorted(glob.glob(str(dest / "data" / "*.parquet")))


def _rows(files: list[str]):
    import pyarrow.parquet as pq
    for fn in files:
        for batch in pq.ParquetFile(fn).iter_batches(batch_size=4000, columns=COLS):
            yield from batch.to_pylist()


# Modern poets known to have died before COPYRIGHT_YEAR (year of death), for biographies that omit it.
PD_MODERN = {
    "أحمد شوقي": 1932, "حافظ إبراهيم": 1932, "خليل مطران": 1949, "جبران خليل جبران": 1931,
    "محمود سامي البارودي": 1904, "معروف الرصافي": 1945, "إيليا أبو ماضي": 1957, "إبراهيم ناجي": 1953,
    "بدر شاكر السياب": 1964, "أبو القاسم الشابي": 1934, "أحمد زكي أبو شادي": 1955, "خليل مردم بك": 1959,
    "فؤاد الخطيب": 1957, "عبد القادر الجزائري": 1883, "سليمان البستاني": 1925, "أديب إسحاق": 1885,
    "نسيب عريضة": 1946, "المنفلوطي": 1924, "علي محمود طه": 1949, "جميل صدقي الزهاوي": 1936,
    "بشارة الخوري": 1968, "الأخطل الصغير": 1968, "إسماعيل صبري": 1923, "عائشة التيمورية": 1902,
    "ولي الدين يكن": 1921, "عبد الرحمن شكري": 1958, "عباس محمود العقاد": 1964, "أحمد محرم": 1945,
    "خالد الفرج": 1954, "محمد عبد المطلب": 1931, "رشيد أيوب": 1941, "فوزي المعلوف": 1930,
    "إلياس أبو شبكة": 1947, "أمين الريحاني": 1940, "شبلي الملاط": 1961, "إبراهيم طوقان": 1941,
    "عبد الرحيم محمود": 1948, "محمد الأسمر": 1956, "أحمد الكاشف": 1948, "مصطفى صادق الرافعي": 1937,
    "مصطفى التل": 1949, "عرار": 1949, "محمد رضا الشبيبي": 1965,
    "فهد العسكر": 1951, "صالح الشرنوبي": 1951, "مبارك بن حمد العقيلي": 1954,
}
PD_MODERN = {normalize(k): v for k, v in PD_MODERN.items() if v < COPYRIGHT_YEAR}
_SPAN = re.compile(r"(?<!\d)(1[89]\d\d)\s*م?\s*[-–]\s*(1[89]\d\d)(?!\d)")
_ALIVE = re.compile(r"معاصر|حاليا|حالياً|(?<!\d)(?:1[89]\d\d)\s*م?\s*[-–]\s*\)|(?<!\d)(?:19[89]\d|20\d\d)(?!\d)")


def _death_year(name: str, description: str | None) -> int | None:
    """Year of death for a modern poet, only when it is certain: our list, or a life span that opens the
    biography, such as "(1916 - 1952 م)". Spans later in the text often date something else."""
    known = PD_MODERN.get(normalize(name))
    if known:
        return known
    d = description or ""
    if _ALIVE.search(d):
        return None
    m = _SPAN.search(d[:160])
    return int(m.group(2)) if m and int(m.group(2)) - int(m.group(1)) >= 15 else None


def _clean_meter(m: str | None) -> str | None:
    if not m or m in NOT_METERS:
        return None
    return re.sub(r"^بحر\s+", "", m.strip()) or None


def pack(verses: list[list[str]]) -> bytes:
    """Verses are stored as zlib-compressed JSON: about a third of the size."""
    return zlib.compress(json.dumps(verses, ensure_ascii=False, separators=(",", ":")).encode(), 9)


def unpack(blob: bytes) -> list[list[str]]:
    return json.loads(zlib.decompress(blob))


def _verses(hemistichs: list[str], free: bool) -> tuple[str, list[list[str]]]:
    lines = [re.sub(r"\s+", " ", clean(h)).strip() for h in hemistichs or []]
    lines = [h for h in lines if h]
    if free:
        return "lines", [[h] for h in lines]
    return "hemistichs", [lines[i:i + 2] for i in range(0, len(lines), 2)]


def build(files: list[str], out: Path, public_domain_only: bool = False) -> dict:
    t0 = time.time()
    # pass 1: each poet's era (majority vote over the rows that state one) and biography
    poet_eras: dict[str, collections.Counter] = collections.defaultdict(collections.Counter)
    poet_desc: dict[str, str] = {}
    for r in _rows(files):
        name = normalize(r["poet name"] or "")
        if not name:
            continue
        if r["poet era"] in ERA_OF:
            poet_eras[name][ERA_OF[r["poet era"]]] += 1
        if r["poet description"] and len(r["poet description"]) > len(poet_desc.get(name, "")):
            poet_desc[name] = r["poet description"].strip()

    def era_of(name: str) -> str | None:
        c = poet_eras.get(name)
        return c.most_common(1)[0][0] if c else UNKNOWN_ERA

    def public_domain(name: str) -> bool:
        era = era_of(name)
        if era == UNKNOWN_ERA:
            return False
        if era != MODERN:
            return True
        died = _death_year(name, poet_desc.get(name))
        return died is not None and died < COPYRIGHT_YEAR

    tmp = out.with_suffix(".tmp")
    tmp.unlink(missing_ok=True)
    db = sqlite3.connect(tmp)
    db.executescript(SCHEMA)
    era_id = {name: i + 1 for i, (name, _) in enumerate(ERAS)}
    db.executemany("INSERT INTO eras VALUES(?,?)", [(i, n) for n, i in era_id.items()])

    poet_id: dict[str, int] = {}
    seen: dict[bytes, tuple[int, float]] = {}  # same poem from several sites -> keep the best copy
    stats = collections.Counter()
    pid = 0
    for r in _rows(files):
        stats["rows"] += 1
        shown = re.sub(r"\s+", " ", clean(r["poet name"] or "")).strip()
        name = normalize(shown)
        if not name or (public_domain_only and not public_domain(name)):
            stats["skipped_rights"] += 1
            continue
        free = (r["poem meter"] or "") in FREE_FORMS
        layout, verses = _verses(r["poem verses"], free)
        if len(verses) < 1 or sum(len(h) for v in verses for h in v) < 20:
            stats["skipped_empty"] += 1
            continue
        flat = " ".join(h for v in verses for h in v)
        key = hashlib.blake2b((name + "|" + normalize(" ".join(verses[0]))[:120]).encode(),
                              digest_size=12).digest()
        meter = _clean_meter(r["poem meter"])
        quality = tashkeel_ratio(flat) + (0.3 if meter else 0) + (0.1 if r["poem title"] else 0)
        if name not in poet_id:
            poet_id[name] = len(poet_id) + 1
            db.execute("INSERT INTO poets(id,name,norm,era_id,description) VALUES(?,?,?,?,?)",
                       (poet_id[name], shown, name, era_id[era_of(name)], poet_desc.get(name)))
        url = r["poem url"] or ""
        host = url.split("/")[2] if "//" in url else ""
        title = clean(r["poem title"] or "").strip() or verses[0][0]
        row = (poet_id[name], title, meter, (r["poem theme"] or "").replace("قصيدة ", "") or None, layout,
               pack(verses), url or None, SOURCES.get(host, host or None),
               era_id[era_of(name)], quality)
        if key in seen:
            stats["duplicates"] += 1
            old_id, old_q = seen[key]
            if quality > old_q:
                db.execute("UPDATE poems SET poet_id=?,title=?,meter=?,theme=?,layout=?,verses=?,url=?,source=?,"
                           "era_id=?,quality=? WHERE id=?", (*row, old_id))
                seen[key] = (old_id, quality)
            continue
        pid += 1
        seen[key] = (pid, quality)
        db.execute("INSERT INTO poems VALUES(?,?,?,?,?,?,?,?,?,?,?)", (pid, *row))
        stats["poems"] += 1
        if pid % 20000 == 0:
            db.commit()
            print(f"  {pid} poems ({time.time() - t0:.0f}s)")

    # full-text index over normalised text (diacritics and letter variants folded on both sides)
    db.execute("CREATE VIRTUAL TABLE poems_fts USING fts5(title, body, poet, content='', "
               "tokenize='unicode61', columnsize=0)")
    cur = db.execute("SELECT p.id, p.title, p.verses, a.name FROM poems p JOIN poets a ON a.id=p.poet_id")
    while chunk := cur.fetchmany(5000):
        db.executemany("INSERT INTO poems_fts(rowid,title,body,poet) VALUES(?,?,?,?)",
                       [(i, normalize(t), normalize(" ".join(h for v in unpack(vs) for h in v)), normalize(n))
                        for i, t, vs, n in chunk])
    db.execute("INSERT INTO poems_fts(poems_fts) VALUES('optimize')")
    db.execute("UPDATE poets SET poems=(SELECT count(*) FROM poems WHERE poet_id=poets.id)")
    db.execute("DELETE FROM poets WHERE poems=0")
    db.execute("CREATE INDEX poets_norm ON poets(norm)")
    db.commit()
    db.execute("VACUUM")
    db.close()
    try:
        tmp.replace(out)
    except PermissionError:
        raise SystemExit(f"{out} is open (is the API running?). Stop it, then: move {tmp.name} to {out.name}")
    stats["poets"] = len(poet_id)
    stats["seconds"] = int(time.time() - t0)
    return dict(stats)


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--keep", action="store_true", help="keep the downloaded dataset files")
    ap.add_argument("--src", help="folder that already holds the parquet files")
    ap.add_argument("--public-domain", action="store_true",
                    help="keep only public-domain poetry: classical eras, and modern poets who died before 1975")
    args = ap.parse_args()
    s = get_settings()
    src = Path(args.src) if args.src else s.data_dir / "sources" / "ashaar"
    files = sorted(glob.glob(str(src / "data" / "*.parquet"))) or _download(src)
    stats = build(files, s.library_path, public_domain_only=args.public_domain)
    print(json.dumps(stats, ensure_ascii=False))
    print(f"library: {s.library_path} ({s.library_path.stat().st_size / 1e6:.0f} MB)")
    if not args.keep:
        shutil.rmtree(src, ignore_errors=True)


if __name__ == "__main__":
    main()
