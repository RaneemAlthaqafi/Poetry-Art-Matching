"""Compare matching methods on real poems, judged blind by a VLM (offline: uses the free quota once).

    python -m scripts.eval_matching --poems 40 --pairs new:old new:basic new:img

For each poem every method picks a painting. For each pair of methods, a VLM sees the poem and the two
paintings (in random order, without knowing which method chose which) and says which fits better.
Results go to data/cache/eval/<name>.json; picks are cached, so a rerun only judges.

Methods:
  basic   the raw poem against the painting readings only (the old local fallback)
  new     the raw poem against the three views: reading, Arabic verses, motifs (local, no LLM)
  old     LLM reading of the poem + embedding + VLM rerank of the top 6 (the old live pipeline)
  img     "new" plus SigLIP 2 image similarity to the poem
"""
from __future__ import annotations

import argparse
import time
import io
import json
import logging
import random
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import numpy as np  # noqa: E402

from app.config import get_settings  # noqa: E402
from app.llm import chat_json, image_bytes  # noqa: E402
from app.matching import embedder  # noqa: E402
from app.matching.engine import get_matcher  # noqa: E402
from app.matching.prompts import reading_to_text  # noqa: E402
from app.matching.readings import poem_reading  # noqa: E402
from app.poetry.library import get_library  # noqa: E402

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
log = logging.getLogger("eval")

JUDGE = """أنت قيّم معرض خبير بالشعر العربي والفن. ستُعطى قصيدة ولوحتين (أ) و(ب).
أيّ اللوحتين تجسّد روح القصيدة أكثر: صورها وجوّها ومشاعرها وموضوعها؟ لا تهتم بشهرة اللوحة.
أجب بكائن JSON فقط: {"better": "أ" أو "ب" أو "تعادل", "why": "جملة قصيرة"}"""


def sample_poems(n: int, seed: int) -> list[dict]:
    lib = get_library()
    rng = random.Random(seed)
    out, seen = [], set()
    while len(out) < n:
        p = lib.random_poem()
        if not p or p["id"] in seen or len(p["verses"]) < 4:
            continue
        seen.add(p["id"])
        text = "\n".join(" ... ".join(v) for v in p["verses"][:6])
        out.append({"id": p["id"], "poet": p["poet"], "era": p["era"], "text": text})
        rng.random()
    return out


class Picker:
    def __init__(self):
        self.m = get_matcher()
        self.paintings = self.m.index.paintings
        self._img = None

    def top(self, scores: np.ndarray) -> int:
        scores = scores.copy()
        scores[self.m.index.hidden] = -np.inf
        return int(np.argmax(scores))

    def basic(self, text):
        V = self.m.index.vectors
        q = embedder.embed_query(text, raw_poem=True)
        return self.top((V[:, 0] if V.ndim == 3 else V) @ q + self.m.index.fame_bonus)

    def new(self, text):
        return self.top(self.m.scores(text))

    def _with_reading(self, text, a):
        reading = poem_reading(text)                      # cached on disk from the old run
        self.m.s.reading_weight = a
        return self.top(self.m.scores(text, reading))

    def hybrid(self, text):
        return self._with_reading(text, 0.5)

    def readvec(self, text):
        return self._with_reading(text, 1.0)

    # -- hub correction variants (scripts/hubness.py) ----------------------------------------
    def _hubbed(self, text, lam, clip):
        reading = poem_reading(text)
        self.m.s.reading_weight = 0.5
        hub = self.m.index.hub
        if clip:
            hub = np.maximum(hub, 0)                      # lower the hubs only; never lift the rest
        return self.top(self.m.scores(text, reading) - lam * hub)

    def _tagged(self, text, weight, cap):
        self.m.s.tag_weight, self.m.s.tag_cap = weight, cap
        try:
            return self._hubbed(text, 0.25, True)
        finally:
            self.m.s.tag_weight, self.m.s.tag_cap = 1.0, 1.0

    def notags(self, text):
        return self._tagged(text, 0.0, 1.0)

    def tagcap(self, text):
        return self._tagged(text, 1.0, 0.02)

    def final(self, text):                            # prompt v2 (dropped: lost to live 14-26), hub 0.25 clipped, tags capped
        return self._tagged(text, 1.0, 0.05)

    def gated(self, text):                            # tagcap5 + horse paintings need a poem about horses
        return self._tagged(text, 1.0, 0.05)

    def tagcap5(self, text):
        return self._tagged(text, 1.0, 0.05)

    def live(self, text):                                 # as deployed: centred hub, lambda 0.5
        return self._hubbed(text, 0.5, False)

    def hubclip(self, text):
        return self._hubbed(text, 0.5, True)

    def hubclip25(self, text):
        return self._hubbed(text, 0.25, True)

    def old(self, text):
        reading = poem_reading(text)
        V = self.m.index.vectors
        q = embedder.embed_query(reading_to_text(reading))
        scores = (V[:, 0] if V.ndim == 3 else V) @ q + self.m.index.fame_bonus
        scores[self.m.index.hidden] = -np.inf
        order = np.argsort(-scores)[:24]
        self.m.s.use_vlm_rerank = True                    # the old pipeline always reranked
        ranked, _ = self.m.rerank(text, [(int(i), float(scores[i])) for i in order])
        return ranked[0][0]

    # -- image signal ---------------------------------------------------------------------------
    def _siglip(self):
        if self._img is None:
            import torch
            from PIL import Image
            from transformers import AutoModel, AutoProcessor
            name = "google/siglip2-base-patch16-256"
            model, proc = AutoModel.from_pretrained(name).eval(), AutoProcessor.from_pretrained(name)
            feat = lambda o: o if torch.is_tensor(o) else o.pooler_output  # noqa: E731
            path = get_settings().cache_dir / "eval" / f"siglip_{len(self.paintings)}.npy"
            if path.exists():
                V = np.load(path)
            else:
                vecs = []
                for i in range(0, len(self.paintings), 16):
                    ims = [Image.open(io.BytesIO(image_bytes(p.get("thumb") or p["image"])[0])).convert("RGB")
                           for p in self.paintings[i:i + 16]]
                    with torch.no_grad():
                        v = feat(model.get_image_features(**proc(images=ims, return_tensors="pt")))
                    vecs.append(torch.nn.functional.normalize(v, dim=-1).numpy())
                V = np.concatenate(vecs)
                np.save(path, V)

            def text_vec(t):
                x = proc(text=[t.lower()], padding="max_length", max_length=64, truncation=True,
                         return_tensors="pt")
                with torch.no_grad():
                    return torch.nn.functional.normalize(feat(model.get_text_features(**x)), dim=-1).numpy()[0]
            self._img = (V, text_vec)
        return self._img

    def img(self, text):
        V, text_vec = self._siglip()
        s_img = V @ text_vec(text)
        s_img = (s_img - s_img.mean()) / (s_img.std() + 1e-6)
        s_txt = self.m.scores(text)
        s_txt = (s_txt - s_txt.mean()) / (s_txt.std() + 1e-6)
        return self.top(0.8 * s_txt + 0.2 * s_img)


def judge(poem: dict, a: dict, b: dict) -> str:
    content = [{"type": "text", "text": f"القصيدة:\n{poem['text']}\n\nاللوحة (أ): «{a['title']}» — {a['artist']}"},
               {"type": "image_url", "image_url": {"url": a.get("thumb") or a["image"]}},
               {"type": "text", "text": f"اللوحة (ب): «{b['title']}» — {b['artist']}"},
               {"type": "image_url", "image_url": {"url": b.get("thumb") or b["image"]}}]
    ans = chat_json(get_settings().vlm_model, JUDGE, content, max_tokens=300, temperature=0.0)
    return {"أ": "a", "ب": "b"}.get(str(ans.get("better", "")).strip(), "tie")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--poems", type=int, default=40)
    ap.add_argument("--seed", type=int, default=7)
    ap.add_argument("--pairs", nargs="+", default=["new:old", "new:basic"])
    ap.add_argument("--name", default="run")
    ap.add_argument("--workers", type=int, default=12)
    args = ap.parse_args()
    s = get_settings()
    out_dir = s.cache_dir / "eval"
    out_dir.mkdir(parents=True, exist_ok=True)
    picks_path = out_dir / f"picks_{args.seed}_{args.poems}.json"
    state = json.loads(picks_path.read_text("utf-8")) if picks_path.exists() else {
        "poems": sample_poems(args.poems, args.seed), "picks": {}}
    picker = Picker()
    methods = sorted({m for p in args.pairs for m in p.split(":")})
    for m in methods:
        if m in state["picks"] and len(state["picks"][m]) == len(state["poems"]):
            continue
        fn = getattr(picker, m)

        def pick(poem, fn=fn):
            for attempt in range(3):
                t0 = time.perf_counter()
                try:
                    i = fn(poem["text"])
                    return picker.paintings[i]["id"], time.perf_counter() - t0
                except Exception as e:  # noqa: BLE001 - a failed call leaves the poem out of this pair
                    log.warning("%s pick failed (attempt %d): %s", m, attempt + 1, e)
            return None, None

        with ThreadPoolExecutor(4 if m == "old" else 1) as pool:
            res = list(pool.map(pick, state["poems"]))
        state["picks"][m] = [r[0] for r in res]
        times = sorted(t for _, t in res if t is not None)
        state.setdefault("latency", {})[m] = round(times[len(times) // 2], 2) if times else None
        picks_path.write_text(json.dumps(state, ensure_ascii=False), "utf-8")
        log.info("picked with %s, median %.2fs", m, state["latency"][m] or -1)

    by_id = {p["id"]: p for p in picker.paintings}
    rng = random.Random(args.seed)
    report = {}
    for pair in args.pairs:
        x, y = pair.split(":")
        jobs = []
        for n, poem in enumerate(state["poems"]):
            px, py = state["picks"][x][n], state["picks"][y][n]
            if px is None or py is None:
                jobs.append((poem, "error", None, False))
                continue
            if px == py:
                jobs.append((poem, None, None, False))
                continue
            swap = rng.random() < 0.5
            jobs.append((poem, by_id[py] if swap else by_id[px], by_id[px] if swap else by_id[py], swap))

        def run(job):
            poem, a, b, swap = job
            if a == "error":
                return "error"
            if a is None:
                return "same"
            try:
                v = judge(poem, a, b)
            except Exception as e:  # noqa: BLE001
                log.warning("judge failed: %s", e)
                return "error"
            return {"a": "y" if swap else "x", "b": "x" if swap else "y"}.get(v, "tie")

        with ThreadPoolExecutor(args.workers) as pool:
            votes = list(pool.map(run, jobs))
        tally = {k: votes.count(k) for k in ("x", "y", "tie", "same", "error")}
        decided = tally["x"] + tally["y"]
        report[pair] = {**tally, f"{x}_win_rate": round(tally["x"] / decided, 3) if decided else None}
        log.info("%s: %s", pair, report[pair])
    report["median_seconds"] = state.get("latency", {})
    (out_dir / f"{args.name}.json").write_text(json.dumps(report, ensure_ascii=False, indent=1), "utf-8")
    print(json.dumps(report, ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main()
