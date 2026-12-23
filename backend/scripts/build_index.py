"""Build the painting index (run once, then again whenever you add paintings).

    python -m scripts.build_index --limit 2500                 # the famous paintings only
    python -m scripts.collect_paintings                        # choose more from open-access museums
    python -m scripts.build_index --limit 2500 --more          # ...and index them too
    python -m scripts.hubness                                  # then refit the hub correction

1. the world's most famous public-domain paintings (Wikidata, ranked by Wikipedia coverage) and,
   with --more, the works scripts/collect_paintings.py chose (data/cache/more_paintings.json)
2. read each painting with the VLM into a structured Arabic/English description.
   Results are appended to data/cache/painting_readings_v2.jsonl, so an interrupted run resumes and
   a later run reads only what is new. With --more the free models of app/matching/bulk.py read in
   parallel, each inside its own rate limit (--models to choose them).
   Without LLM_API_KEY (or with --no-vlm) the museum's title, tags and metadata are used instead.
3. embed every reading (only the new ones: earlier vectors are reused) and save
   data/index/{paintings.json, embeddings.npy}. A museum work that could not be read, or that the
   reading shows the site would hide, is left out of the index.

Cost: free with Gemma 4 on Google AI Studio (one call per painting, throttled by LLM_RPM).
"""
from __future__ import annotations

import argparse
import hashlib
import json
import logging
import re
import sys
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import numpy as np  # noqa: E402

from app.art.curate import SCREENED_OUT  # noqa: E402
from app.art.famous import fetch_famous  # noqa: E402
from app.config import get_settings  # noqa: E402
from app.llm import image_bytes  # noqa: E402
from app.matching import bulk, embedder  # noqa: E402
from app.matching.engine import depicts_religious_figures  # noqa: E402
from app.matching.prompts import motifs_text, poetic_text, reading_to_text  # noqa: E402
from app.matching.readings import metadata_reading, painting_reading  # noqa: E402

READINGS_FILE = "painting_readings_v2.jsonl"   # v2: with the Arabic verses and motifs
MORE_FILE = "more_paintings.json"              # written by scripts/collect_paintings.py
# what the index keeps of a painting (the collectors' working fields stay in the cache)
INDEX_FIELDS = ("id", "source", "title", "title_ar", "artist", "artist_ar", "date", "style", "medium", "tags",
                "alt_text", "fame", "thumb", "image", "image_large", "link", "licence", "world")

# a model that calls a painting family friendly and then describes bare bodies is not believed; scenes of
# gods, cherubs and the ring were undressed on the contact sheets more often than not
_UNDRESSED = re.compile(r"\b(nudes?|naked|semi-nude|half-naked|bare[- ]breasted|unclothed|undressed|nudity|"
                        r"cherub\w*|putti|putto|cupids?|goddess(?:es)?|nymphs?|satyrs?|boxers?|wrestlers?|"
                        r"bacchan\w+|mythological|deity|deities|gods?|saviou?r|blue-skinned|angels?|angelic)\b|"
                        r"عاري|عارية|عراة|العري|عُري|شبه عار", re.I)

# a manuscript leaf with writing and ornament but no picture: nothing for a poem's imagery to meet
_WRITING = re.compile(r"calligraph|\bscript\b|\btext\b|verses of poetry|poetic verses|marbled paper|manuscript|"
                      r"illumination|medallion|arabesque|album cover|book cover|codex|tablet", re.I)
_PICTURED = re.compile(r"\b(man|men|woman|women|figures?|riders?|horse\w*|king|prince\w*|lovers?|birds?|animals?|"
                       r"garden|trees?|landscape|battle|hunt\w*|court|portrait|youth|girl|boy|people|warriors?|"
                       r"dervish|emperor|ruler|musicians?|elephants?|lions?|deer|flowers? in|scene)\b", re.I)


def text_only(reading: dict) -> bool:
    scene = reading.get("scene_en") or ""
    return bool(_WRITING.search(scene[:170])) and not _PICTURED.search(scene)


logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
log = logging.getLogger("build_index")


def _safe_fetch(url: str):
    try:
        image_bytes(url)
    except Exception as e:  # noqa: BLE001 - a missing thumbnail is fetched later on demand
        log.warning("thumbnail %s: %s", url[-60:], e)


def embed_paintings(paintings: list[dict], part: tuple[int, int] | None = None) -> np.ndarray | None:
    """Three views of each painting, shape (N, 3, dim): what it shows (the reading), the Arabic verses
    written for it, and the Arabic poems it suits (motifs). A missing view repeats the reading.

    Only paintings whose reading is new are embedded: the rest come from the index already on disk
    or from data/cache/painting_vectors, where every painting's vectors are saved as soon as they are
    made (an hour of CPU is never lost to a stopped run). With `part` = (k, n) only every n-th new
    painting is embedded and nothing is returned: n processes can share the work, then a plain run
    finds everything in the cache."""
    views = [[f"{reading_to_text(p['reading'])}\nTitle: {p['title']} — {p['artist']}",
              poetic_text(p["reading"]), motifs_text(p["reading"])] for p in paintings]
    s = get_settings()
    known: dict[tuple, np.ndarray] = {}
    try:
        old = json.loads((s.index_dir / "paintings.json").read_text("utf-8"))
        old_vecs = np.load(s.index_dir / "embeddings.npy")
        if old_vecs.ndim == 3:
            for p, v in zip(old, old_vecs):
                if p.get("reading"):
                    known[(p["id"], json.dumps(p["reading"], sort_keys=True, ensure_ascii=False))] = v
    except (OSError, ValueError):
        pass
    keys = [(p["id"], json.dumps(p["reading"], sort_keys=True, ensure_ascii=False)) for p in paintings]
    folder = s.cache_dir / "painting_vectors"
    folder.mkdir(parents=True, exist_ok=True)
    files = [folder / f"{pid}.{hashlib.sha1(reading.encode()).hexdigest()[:10]}.npy" for pid, reading in keys]
    new = [i for i, k in enumerate(keys) if k not in known and not files[i].exists()]
    log.info("embedding %d paintings, reusing %d", len(new), len(paintings) - len(new))
    if part:
        new = new[part[0]::part[1]]
    for start in range(0, len(new), 48):                  # saved every 48 paintings (about a minute)
        chunk = new[start:start + 48]
        flat = [t for i in chunk for t in views[i] if t]
        # batches of 4: on a laptop CPU a third faster than 16 (1.1 s against 1.6 s per reading)
        vecs = iter(embedder.embed_documents(flat, batch_size=4))
        for i in chunk:
            row = [next(vecs) if t else None for t in views[i]]
            np.save(files[i], np.asarray([x if x is not None else row[0] for x in row], dtype=np.float32))
        log.info("embedded %d/%d", start + len(chunk), len(new))
    if part:
        return None
    return np.asarray([known[k] if k in known else np.load(f) for k, f in zip(keys, files)], dtype=np.float32)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--limit", type=int, default=300, help="most famous N paintings")
    ap.add_argument("--workers", type=int, default=8)
    ap.add_argument("--no-vlm", action="store_true", help="metadata readings only (free, weaker)")
    ap.add_argument("--refetch", action="store_true", help="download the painting list again")
    ap.add_argument("--readings-only", action="store_true", help="read the paintings, skip the embeddings")
    ap.add_argument("--cached-only", action="store_true", help="index only the paintings already read, no VLM calls")
    ap.add_argument("--more", action="store_true", help=f"also the museum works in data/cache/{MORE_FILE}")
    ap.add_argument("--models", nargs="+", help="free models that read in parallel, as name or name:rpm:threads:batch "
                    f"(default with --more: {' '.join(bulk.FREE_MODELS)})")
    ap.add_argument("--embed-part", help="k/n: embed only every n-th new painting into the vector cache and stop "
                    "(run n of these side by side, then once more without it)")
    ap.add_argument("--max-usd", type=float, default=0.0, help="on a paid endpoint: stop reading at this spend")
    ap.add_argument("--price", type=float, nargs=2, default=[0.0, 0.0], metavar=("IN", "OUT"),
                    help="USD per million tokens in and out, to count the spend when the provider does not")
    ap.add_argument("--skip-host", default="", help="leave works whose image is on this host unread for now "
                                                     "(part of the host name, e.g. wikimedia)")
    ap.add_argument("--read-limit", type=int, default=0, help="read at most this many paintings in this run")
    ap.add_argument("--budget", nargs="+", default=[], help="most calls a model may make this run, as name:calls")
    args = ap.parse_args()
    s = get_settings()

    raw_path = s.cache_dir / "famous_paintings.json"
    cached = json.loads(raw_path.read_text("utf-8")) if raw_path.exists() else []
    if len(cached) >= args.limit and not args.refetch:
        paintings = cached[: args.limit]
    else:
        paintings = fetch_famous(max(args.limit, 300))[: args.limit]
        raw_path.write_text(json.dumps(paintings, ensure_ascii=False), "utf-8")
    more: list[dict] = []
    if args.more:
        have = {p["id"] for p in paintings}
        more = [{k: p[k] for k in INDEX_FIELDS if k in p}
                for p in json.loads((s.cache_dir / MORE_FILE).read_text("utf-8")) if p["id"] not in have]
    more_ids = {p["id"] for p in more}
    paintings = paintings + more
    log.info("%d paintings (%d famous, %d from museums)", len(paintings), len(paintings) - len(more), len(more))

    use_vlm = s.llm_enabled and not args.no_vlm and not args.cached_only
    cache_path = s.cache_dir / READINGS_FILE
    readings: dict[str, dict] = {}
    if cache_path.exists():
        for line in cache_path.read_text("utf-8").splitlines():
            if line.strip():
                d = json.loads(line)
                if d["reading"].get("verses_ar"):          # readings from before the poetic fields are redone
                    readings[d["id"]] = d["reading"]

    todo = [p for p in paintings if p["id"] not in readings]
    todo.sort(key=lambda p: p["id"] not in more_ids)          # the museum works first, in their balanced order
    if args.skip_host:                                        # a host that refuses us today: its works wait
        todo = [p for p in todo if args.skip_host not in p.get("image", "")
                or (s.cache_dir / "read_images" / f"{p['id']}.jpg").exists()]
    if args.read_limit:                                       # a measured sample: works whose image is on disk
        on_disk = [p for p in todo if (s.cache_dir / "read_images" / f"{p['id']}.jpg").exists()]
        todo = (on_disk or todo)[:args.read_limit]
    if use_vlm and todo and (args.more or args.models):
        models = dict(bulk.FREE_MODELS)
        if args.models:
            models = {}
            for spec in args.models:
                name, *nums = spec.split(":")
                spec = list(bulk.FREE_MODELS.get(name, (10, 4, 1)))
                spec[:len(nums)] = [int(x) for x in nums]
                models[name] = tuple(spec)
        report = bulk.read_paintings(todo, cache_path, models,
                                     {b.split(":")[0]: int(b.split(":")[1]) for b in args.budget},
                                     max_usd=args.max_usd, price=tuple(args.price))
        (s.cache_dir / "painting_readings.report.json").write_text(json.dumps(report, indent=1), "utf-8")
        for line in cache_path.read_text("utf-8").splitlines():
            if line.strip():
                d = json.loads(line)
                if d["reading"].get("verses_ar"):
                    readings[d["id"]] = d["reading"]
    elif use_vlm:
        log.info("VLM %s: %d to read, %d cached", s.vlm_model, len(todo), len(paintings) - len(todo))
        with open(cache_path, "a", encoding="utf-8") as f, ThreadPoolExecutor(args.workers) as pool:
            futs = {pool.submit(painting_reading, p): p for p in todo}
            for n, fut in enumerate(as_completed(futs), 1):
                p = futs[fut]
                try:
                    r = fut.result()
                except Exception as e:  # noqa: BLE001 - skip, the next run retries it
                    log.warning("%s failed: %s", p["id"], e)
                    continue
                readings[p["id"]] = r
                f.write(json.dumps({"id": p["id"], "reading": r}, ensure_ascii=False) + "\n"); f.flush()
                if n % 25 == 0:
                    log.info("read %d/%d", n, len(todo))
    else:
        log.warning("no VLM (set LLM_API_KEY): using museum metadata; matching quality will be lower")
    if args.readings_only:
        log.info("readings: %d/%d", sum(1 for p in paintings if p["id"] in readings), len(paintings))
        return

    if args.cached_only:
        paintings = [p for p in paintings if p["id"] in readings]
        log.info("indexing the %d paintings already read", len(paintings))
    # museum works are in the index only with a real reading, and only when the site would show them
    unread = [p for p in paintings if p["id"] in more_ids and p["id"] not in readings]
    for p in paintings:
        p["reading"] = readings.get(p["id"]) or metadata_reading(p)
    hidden = [p for p in paintings if p["id"] in more_ids and p["id"] in readings and (
        p["reading"].get("family_friendly") is not True or depicts_religious_figures(p) or p["id"] in SCREENED_OUT or text_only(p["reading"])
        or _UNDRESSED.search(p["reading"].get("scene_en") or "") or _UNDRESSED.search(p["reading"].get("scene_ar") or ""))]
    out = {p["id"] for p in unread + hidden}
    if more:
        log.info("museum works: %d indexed, %d not read yet, %d read and left out (the site would hide them, or a leaf of writing)",
                 sum(p["id"] in more_ids for p in paintings) - len(out), len(more) - len(more_ids & set(readings)),
                 len(hidden))
    paintings = [p for p in paintings if p["id"] not in out]
    if args.embed_part:
        k, n = map(int, args.embed_part.split("/"))
        embed_paintings(paintings, (k, n))
        return
    vecs = embed_paintings(paintings)

    (s.index_dir / "paintings.json").write_text(json.dumps(paintings, ensure_ascii=False), "utf-8")
    np.save(s.index_dir / "embeddings.npy", vecs)
    if s.use_vlm_rerank:    # pre-download the small images the live rerank sends to the model
        with ThreadPoolExecutor(8) as pool:
            list(pool.map(lambda p: _safe_fetch(p.get("thumb") or p["image"]), paintings))
    n_vlm = sum(1 for p in paintings if p["reading"].get("source") != "metadata")
    log.info("index saved: %d paintings, %d VLM readings, vectors %s", len(paintings), n_vlm, vecs.shape)


if __name__ == "__main__":
    main()
