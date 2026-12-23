"""Measure which paintings are "hubs" (near to almost every poem) and save a correction for them.

Some paintings sit close to the centre of the embedding space and win for poems they have little
to do with. CSLS (Conneau et al., 2018) corrects this: each painting's score is lowered by its mean
similarity to the k poems nearest to it, measured once over a sample of the library.

    python -m scripts.hubness                 # 800 poems to measure, 300 more to test
"""
from __future__ import annotations

import argparse
import hashlib
import json
import logging
import random
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app.config import get_settings  # noqa: E402
from app.matching import embedder  # noqa: E402
from app.matching.engine import get_matcher  # noqa: E402
from app.poetry.library import get_library  # noqa: E402

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
log = logging.getLogger("hubness")


def sample_texts(n: int, seed: int) -> list[str]:
    random.seed(seed)
    lib, out, seen = get_library(), [], set()
    while len(out) < n:
        p = lib.random_poem()
        if p and p["id"] not in seen:
            seen.add(p["id"])
            out.append("\n".join(" ... ".join(v) for v in p["verses"]))
    return out


def embed(texts: list[str]) -> np.ndarray:
    """The sample's query vectors, kept on disk: they do not depend on the paintings, so refitting
    after the index grows costs seconds, not the twenty minutes of embedding a thousand poems."""
    qs = [embedder._query_text(embedder._head(t), embedder.TASK_RAW_POEM) for t in texts]
    key = hashlib.sha1(("\n".join(qs) + get_settings().embed_model).encode()).hexdigest()[:16]
    path = get_settings().cache_dir / "eval" / f"hub_queries_{key}.npy"
    if path.exists():
        return np.load(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    Q = np.asarray(embedder.model().encode(qs, batch_size=8, normalize_embeddings=True), dtype=np.float32)
    np.save(path, Q)
    return Q


def report(S: np.ndarray, fame: np.ndarray, hub: np.ndarray, hidden: np.ndarray, lam: float) -> dict:
    sc = S + fame - lam * hub
    sc[:, hidden] = -np.inf
    top = sc.argmax(1)
    counts = np.bincount(top, minlength=S.shape[1])
    base = (S + fame)
    base[:, hidden] = -np.inf
    best = base.max(1)
    lost = float(np.mean(best - base[np.arange(len(top)), top]))   # relevance given up, in cosine
    return {"lambda": lam, "distinct": int((counts > 0).sum()), "max_repeats": int(counts.max()),
            "top10_share": round(float(np.sort(counts)[-10:].sum() / len(top)), 3), "relevance_lost": round(lost, 4)}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--fit", type=int, default=800)
    ap.add_argument("--test", type=int, default=300)
    ap.add_argument("--k", type=int, default=10)
    args = ap.parse_args()
    s, m = get_settings(), get_matcher()
    V, idx = m.index.vectors, m.index
    w = np.asarray(s.view_weights, dtype=np.float32)
    P = (V * (w / w.sum())[None, :, None]).sum(1) if V.ndim == 3 else V      # one vector per painting

    texts = sample_texts(args.fit + args.test, seed=11)
    log.info("embedding %d poems", len(texts))
    Q = embed(texts)
    S = Q @ P.T
    fit, test = S[: args.fit], S[args.fit:]

    # r(p): mean similarity of each painting to its k nearest poems in the fitting sample
    hub = np.sort(fit, axis=0)[-args.k:].mean(0).astype(np.float32)
    hub -= hub.mean()                                       # only the differences matter
    np.save(s.index_dir / "hubness.npy", hub)

    rows = [report(test, idx.fame_bonus, hub, idx.hidden, lam) for lam in (0, 0.25, 0.5, 0.75, 1.0)]
    for r in rows:
        log.info("%s", r)
    (s.cache_dir / "eval").mkdir(parents=True, exist_ok=True)
    (s.cache_dir / "eval" / "hubness.json").write_text(json.dumps(rows, indent=1), "utf-8")
    names = [idx.paintings[i]["title"] for i in np.argsort(-hub)[:10]]
    log.info("strongest hubs: %s", names)


if __name__ == "__main__":
    main()
