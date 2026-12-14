"""Build the painting index (run once, then again whenever you add paintings).

    python -m scripts.build_index --limit 300

1. fetch the world's most famous public-domain paintings (Wikidata, ranked by Wikipedia coverage)
2. read each painting with the VLM (Qwen3-VL) into a structured Arabic/English description.
   Results are appended to data/cache/painting_readings.jsonl, so an interrupted run resumes.
   Without LLM_API_KEY (or with --no-vlm) the museum's title, tags and metadata are used instead.
3. embed every reading and save data/index/{paintings.json, embeddings.npy}

Cost: free with Gemma 4 on Google AI Studio (one call per painting, throttled by LLM_RPM).
"""
from __future__ import annotations

import argparse
import json
import logging
import sys
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import numpy as np  # noqa: E402

from app.art.famous import fetch_famous  # noqa: E402
from app.config import get_settings  # noqa: E402
from app.llm import image_bytes  # noqa: E402
from app.matching import embedder  # noqa: E402
from app.matching.prompts import motifs_text, poetic_text, reading_to_text  # noqa: E402
from app.matching.readings import metadata_reading, painting_reading  # noqa: E402

READINGS_FILE = "painting_readings_v2.jsonl"   # v2: with the Arabic verses and motifs

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
log = logging.getLogger("build_index")


def _safe_fetch(url: str):
    try:
        image_bytes(url)
    except Exception as e:  # noqa: BLE001 - a missing thumbnail is fetched later on demand
        log.warning("thumbnail %s: %s", url[-60:], e)


def embed_paintings(paintings: list[dict]) -> np.ndarray:
    """Three views of each painting, shape (N, 3, dim): what it shows (the reading), the Arabic verses
    written for it, and the Arabic poems it suits (motifs). A missing view repeats the reading."""
    views = [[f"{reading_to_text(p['reading'])}\nTitle: {p['title']} — {p['artist']}",
              poetic_text(p["reading"]), motifs_text(p["reading"])] for p in paintings]
    # reuse the vectors of an earlier index for paintings whose texts have not changed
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
    new = [i for i, k in enumerate(keys) if k not in known]
    log.info("embedding %d paintings, reusing %d", len(new), len(paintings) - len(new))
    flat = [t for i in new for t in views[i] if t]
    vecs = iter(embedder.embed_documents(flat)) if flat else iter(())
    out = []
    for i, v in enumerate(views):
        if keys[i] in known:
            out.append(known[keys[i]])
            continue
        row = [next(vecs) if t else None for t in v]
        out.append(np.asarray([x if x is not None else row[0] for x in row]))
    return np.asarray(out, dtype=np.float32)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--limit", type=int, default=300, help="most famous N paintings")
    ap.add_argument("--workers", type=int, default=8)
    ap.add_argument("--no-vlm", action="store_true", help="metadata readings only (free, weaker)")
    ap.add_argument("--refetch", action="store_true", help="download the painting list again")
    ap.add_argument("--readings-only", action="store_true", help="read the paintings, skip the embeddings")
    ap.add_argument("--cached-only", action="store_true", help="index only the paintings already read, no VLM calls")
    args = ap.parse_args()
    s = get_settings()

    raw_path = s.cache_dir / "famous_paintings.json"
    cached = json.loads(raw_path.read_text("utf-8")) if raw_path.exists() else []
    if len(cached) >= args.limit and not args.refetch:
        paintings = cached[: args.limit]
    else:
        paintings = fetch_famous(max(args.limit, 300))[: args.limit]
        raw_path.write_text(json.dumps(paintings, ensure_ascii=False), "utf-8")
    log.info("%d paintings", len(paintings))

    use_vlm = s.llm_enabled and not args.no_vlm and not args.cached_only
    cache_path = s.cache_dir / READINGS_FILE
    readings: dict[str, dict] = {}
    if cache_path.exists():
        for line in cache_path.read_text("utf-8").splitlines():
            if line.strip():
                d = json.loads(line)
                if d["reading"].get("verses_ar"):          # readings from before the poetic fields are redone
                    readings[d["id"]] = d["reading"]

    if use_vlm:
        todo = [p for p in paintings if p["id"] not in readings]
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
    for p in paintings:
        p["reading"] = readings.get(p["id"]) or metadata_reading(p)
    vecs = embed_paintings(paintings)

    (s.index_dir / "paintings.json").write_text(json.dumps(paintings, ensure_ascii=False), "utf-8")
    np.save(s.index_dir / "embeddings.npy", vecs)
    # pre-download the small images the live rerank sends to the model, so matches stay fast
    with ThreadPoolExecutor(8) as pool:
        list(pool.map(lambda p: _safe_fetch(p.get("thumb") or p["image"]), paintings))
    n_vlm = sum(1 for p in paintings if p["reading"].get("source") != "metadata")
    log.info("index saved: %d paintings, %d VLM readings, vectors %s", len(paintings), n_vlm, vecs.shape)


if __name__ == "__main__":
    main()
