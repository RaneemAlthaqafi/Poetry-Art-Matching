"""Collect and curate more public-domain paintings for the index (no model calls, no keys).

    python -m scripts.collect_paintings                  # all sources, about 4,400 works
    python -m scripts.collect_paintings --target 5000 --sources nga cma wd

Fetches the open-access collections (app/art/museums.py, every answer cached on disk), leaves out
what the site would hide and what the index already holds, and fills a quota per poetic world
(app/art/curate.py). The choice is written to data/cache/more_paintings.json, which
`python -m scripts.build_index --more` reads, embeds and indexes beside the famous paintings.

Running it again only adds: works chosen before stay chosen (their readings are already paid for),
so new sources or a larger target extend the collection without redoing any of it.
"""
from __future__ import annotations

import argparse
import json
import logging
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.art import curate, museums  # noqa: E402
from app.config import get_settings  # noqa: E402

MORE_FILE = "more_paintings.json"

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
logging.getLogger("httpx").setLevel(logging.WARNING)
log = logging.getLogger("collect_paintings")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--target", type=int, default=4400, help="works to choose in all")
    ap.add_argument("--sources", nargs="+", default=list(museums.SOURCES), choices=list(museums.SOURCES))
    ap.add_argument("--fresh", action="store_true", help="forget the earlier choice")
    ap.add_argument("--met-cached", action="store_true", help="the Met records fetched so far, no new requests "
                    "(the Met allows about one a second: a full pass takes an hour and a half)")
    args = ap.parse_args()
    s = get_settings()

    existing = json.loads((s.cache_dir / "famous_paintings.json").read_text("utf-8"))
    path = s.cache_dir / MORE_FILE
    kept = [] if args.fresh or not path.exists() else json.loads(path.read_text("utf-8"))
    candidates = museums.fetch_all(args.sources, met_fetch=not args.met_cached)
    chosen, report = curate.curate(candidates, existing, args.target, keep=kept)
    report["arabic_names_added"] = museums.arabic_names(chosen)
    report["with_arabic_title"] = sum(1 for p in chosen if p.get("title_ar"))
    report["with_arabic_artist"] = sum(1 for p in chosen if p.get("artist_ar"))
    path.write_text(json.dumps(chosen, ensure_ascii=False), "utf-8")
    (s.cache_dir / "more_paintings.report.json").write_text(json.dumps(report, ensure_ascii=False, indent=1), "utf-8")
    log.info("%d works chosen (%d kept from before) -> %s", len(chosen), len(kept), path)
    print(json.dumps(report, ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main()
