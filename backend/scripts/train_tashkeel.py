"""Train the model that vowels a verse for the voice (app/tts/tashkeel.onnx), offline, on a CPU in a few hours.

    python scripts/train_tashkeel.py data/library.db best_eo_mlm_ns_epoch_193.pt out.onnx --steps 2500

The second file is CATT's encoder-only checkpoint (github.com/abjadai/catt, release v2, Apache-2.0). It is trained
further on the verses of the library that are fully vowelled. The marks of each verse are hidden, all of them or
at the rates real partly vowelled verses show, and the model learns to write them back; the marks that are left
are a second input. Poems whose id falls in split 0 or 1 of 20 are never trained on: 0 is for the final measure,
1 for choosing. Needs `pip install onnx` for the export.
"""
import argparse
import hashlib
import math
import random
import sqlite3
import sys
from pathlib import Path

import torch
import torch.nn as nn
import torch.nn.functional as F

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.poetry.arabic import clean, normalize  # noqa: E402
from app.poetry.build_library import unpack  # noqa: E402
from app.tts.tashkeel import TAGS, encode, read, tag_of  # noqa: E402
from app.tts.tiny_voca_ar import arabic_frontend as af  # noqa: E402

VOWELS = set(af.SHORT) | set(af.TANWEEN)
IGNORE = -100


def split(poem_id: int) -> int:
    return int(hashlib.md5(str(poem_id).encode()).hexdigest(), 16) % 20


# -- targets --------------------------------------------------------------------------------------
def words(half: list[list]) -> list[list[list]]:
    """The letters of read() grouped by word; the mark sets are shared, so a change shows in both."""
    out = [[]]
    for k, c, m in half:
        out[-1].append([c, m]) if k is not None else out.append([])
    return [w for w in out if w]


def full(half: list[list]) -> tuple[list[list], set[int]]:
    """Every mark written out, a bare consonant as a sukun -> (letters, positions nobody can be sure of)."""
    half = [[k, c, set(m)] for k, c, m in half]
    unsure, at = set(), 0
    for w in words(half):
        n = len(w)
        unsure |= {at + i for i, (_, m) in enumerate(w) if len(m & VOWELS) > 1}
        for _, m in w:
            if m & VOWELS:
                m.discard(af.SUKUN)
        af.complete(w)
        a = af.article(w)
        if a is not None:
            w[a][1].clear()
            if w[a + 1][0] not in af.SUN and w[a + 1][0] != "ا":
                w[a][1].add(af.SUKUN)
        long = [af.lengthens(w, i) for i in range(n)]
        for i, (c, m) in enumerate(w):
            if c in "اىآٱ":
                if m or i == 0:
                    unsure.add(at + i)
            elif i == a or long[i] or m & VOWELS:
                continue
            elif af.DAGGER in m:
                m.add(af.FATHA)
            elif af.SHADDA in m or (af.SUKUN not in m and at + n == len(half) and i == n - 1):
                unsure.add(at + i)
            else:
                m.add(af.SUKUN)
        at += n + 1
    return half, unsure


def well_formed(half: list[list]) -> bool:
    """A verse that is really vowelled: no word opens on a sukun and no two meet inside a word."""
    for w in words(full(half)[0]):
        s = [af.SUKUN in m for _, m in w]
        if w[0][0] not in "اٱ" and s[0]:
            return False
        a = af.article(w)
        for i in range(1, len(w) - 1):
            if s[i] and (s[i - 1] or (af.SHADDA in w[i + 1][1] and i != a)):
                return False
            if s[i] and i > 1 and w[i - 1][0] == "ا" and w[i - 2][0] not in "وفبك":
                return False
    return True


def bare(half: list[list]) -> int:
    n = 0
    for w in words(half):
        a = af.article(w)
        n += sum(not (c in "اىآٱ" or i == a or m or af.lengthens(w, i) or (i + 1 < len(w) and w[i + 1][0] in "اى"))
                 for i, (c, m) in enumerate(w))
    return n


def verses(db: str):
    """-> (every mark written, everything but the sukun written, rates of marks in partly vowelled verses)"""
    whole, no_sukun, rates, held = [], [], [], set()
    rnd = random.Random(5)
    for pid, blob in sqlite3.connect(db).execute("SELECT id, verses FROM poems"):
        poem = [[read(af.normalize(clean(h))) for h in v] for v in unpack(blob)]
        letters = [x for v in poem for h in v for x in h if x[0] is not None]
        ratio = sum(len(m) for _, _, m in letters) / max(len(letters), 1)
        sukun = sum(af.SUKUN in m for _, _, m in letters) / max(len(letters), 1)
        if .05 <= ratio < .45 and rnd.random() < .05:
            rates.append(mark_rates(letters, poem))
        if ratio < .45:
            continue
        for i, v in enumerate(poem):
            v = [h for h in v if h]
            if not 12 <= sum(map(len, v)) <= 170 or not all(map(well_formed, v)):
                continue
            here = whole if sukun > .1 and sum(map(bare, v)) <= 1 else \
                no_sukun if ratio >= .5 and sukun < .03 and i < 16 else None
            if here is None:
                continue
            text = [write(h) for h in v]
            if split(pid) < 2:
                held.add(normalize(" ".join(text)))
            else:
                here.append(text)
    keep = lambda vs: [v for v in vs if normalize(" ".join(v)) not in held]      # the same verse under another poet
    return keep(whole), keep(no_sukun), rates


def write(half: list[list]) -> str:
    return "".join(" " if k is None else c + "".join(sorted(m, key=lambda x: x != af.SHADDA)) for k, c, m in half)


def mark_rates(letters, poem) -> tuple:
    last = [w[-1][1] for v in poem for h in v for w in words(h) if w[-1][0] not in "اىآٱ"]
    inside = [m for v in poem for h in v for w in words(h) for c, m in w[:-1] if c not in "اىآٱ"]
    shadda = sum(af.SHADDA in m for _, _, m in letters) / len(letters)
    return (sum(map(bool, last)) / max(len(last), 1), sum(map(bool, inside)) / max(len(inside), 1),
            min(1, shadda / .05), any(af.SUKUN in m for _, _, m in letters))


# -- hiding marks ---------------------------------------------------------------------------------
def light(half):
    """The spelling of most vowelled poems online: no sukun, no shadda on a sun letter, no vowel before an alif."""
    for w in words(half):
        a = af.article(w)
        for i, (_, m) in enumerate(w):
            m.discard(af.SUKUN)
            if i + 1 < len(w) and w[i + 1][0] == "ا":
                m.discard(af.FATHA)
        if a is not None and w[a + 1][0] in af.SUN and w[a + 1][0] != "ل":
            w[a + 1][1].discard(af.SHADDA)


def hide(verse, rates, rnd):
    u = rnd.random()
    for h in verse:
        if u < .35:
            for _, _, m in h:
                m.clear()
        elif u < .75:
            last, inside, shadda, sukun = rnd.choice(rates) if h is verse[0] else kept
            kept = last, inside, shadda, sukun
            for w in words(h):
                for i, (_, m) in enumerate(w):
                    if rnd.random() >= max(last if i == len(w) - 1 else inside, shadda if af.SHADDA in m else 0):
                        m.clear()
                    elif not sukun:
                        m.discard(af.SUKUN)
        elif u >= .83:
            light(h)
        drop = .5 if .75 <= u < .83 else rnd.uniform(.05, .3) if u > .93 else 0
        for _, _, m in h:
            if rnd.random() < drop:
                m.clear()


def example(text: list[str], rates, rnd):
    verse = [read(h) for h in text]
    target = []
    for h in verse:
        done, unsure = full(h)
        target += [IGNORE] * bool(target)
        target += [IGNORE if k is None or i in unsure else tag_of(m) for i, (k, _, m) in enumerate(done)]
    hide(verse, rates, rnd)
    return (*encode(verse), target)


# -- model ----------------------------------------------------------------------------------------
class Layer(nn.Module):
    def __init__(self, d, heads, p):
        super().__init__()
        self.heads = heads
        self.q, self.k, self.v, self.o = (nn.Linear(d, d, bias=False) for _ in range(4))
        self.n1, self.n2 = nn.LayerNorm(d, eps=1e-12), nn.LayerNorm(d, eps=1e-12)
        self.f1, self.f2, self.p = nn.Linear(d, 4 * d), nn.Linear(4 * d, d), nn.Dropout(p)

    def forward(self, x, mask):
        b, t, d = x.shape
        q, k, v = (f(x).reshape(b, t, self.heads, d // self.heads).transpose(1, 2) for f in (self.q, self.k, self.v))
        a = F.scaled_dot_product_attention(q, k, v, attn_mask=mask).transpose(1, 2).reshape(b, t, d)
        x = self.n1(x + self.p(self.o(a)))
        return self.n2(x + self.p(self.f2(self.p(F.relu(self.f1(x))))))


class Net(nn.Module):
    """CATT's encoder, with one more embedding for the marks already written (it starts at zero: plain CATT)."""

    def __init__(self, layers=6, d=512, p=.1, longest=512):
        super().__init__()
        self.letters, self.marks = nn.Embedding(41, d, padding_idx=0), nn.Embedding(len(TAGS), d)
        nn.init.zeros_(self.marks.weight)
        at, freq = torch.arange(longest).float()[:, None], 10000 ** (torch.arange(0, d, 2).float() / d)
        self.register_buffer("where", torch.stack([torch.sin(at / freq), torch.cos(at / freq)], -1).flatten(1))
        self.layers = nn.ModuleList(Layer(d, 16, p) for _ in range(layers))
        self.out, self.p = nn.Linear(d, len(TAGS)), nn.Dropout(p)

    def forward(self, letters, marks):
        x = self.p(self.letters(letters) + self.marks(marks) + self.where[:letters.shape[1]])
        mask = (letters != 0)[:, None, None, :]
        for layer in self.layers:
            x = layer(x, mask)
        return self.out(x)

    def load_catt(self, path):
        names = {"attention.w_q": "q", "attention.w_k": "k", "attention.w_v": "v", "attention.w_concat": "o",
                 "ffn.linear1": "f1", "ffn.linear2": "f2", "norm1": "n1", "norm2": "n2"}
        state = self.state_dict()
        for key, value in torch.load(path, map_location="cpu").items():
            key = key.replace("transformer.encoder.emb.tok_emb", "letters").replace("transformer.decoder", "out") \
                .replace("transformer.encoder.", "").replace("gamma", "weight").replace("beta", "bias")
            for old, new in names.items():
                key = key.replace(old, new)
            assert key in state, key
            state[key] = value
        self.load_state_dict(state)


def pad(rows, value=0):
    n = max(map(len, rows))
    return torch.tensor([r + [value] * (n - len(r)) for r in rows])


def train(net, whole, no_sukun, rates, steps, batch=48):
    rnd = random.Random(0)
    new = [p for n, p in net.named_parameters() if n.startswith("marks")]
    old = [p for n, p in net.named_parameters() if not n.startswith("marks")]
    opt = torch.optim.AdamW([{"params": old, "lr": 1.5e-4}, {"params": new, "lr": 1e-3}], weight_decay=.01)
    plan = torch.optim.lr_scheduler.LambdaLR(
        opt, lambda s: min(1, (s + 1) / 100) * (.5 + .5 * math.cos(math.pi * min(1, s / steps))) + .02)
    net.train()
    total = 0.0
    for step in range(1, steps + 1):
        rows = sorted((example(rnd.choice(whole if rnd.random() < .4 else no_sukun), rates, rnd)
                       for _ in range(batch)), key=lambda e: len(e[0]))
        opt.zero_grad()
        for part in (rows[:batch // 2], rows[batch // 2:]):
            scores = net(pad([e[0] for e in part]), pad([e[1] for e in part]))
            loss = F.cross_entropy(scores.flatten(0, 1), pad([e[2] for e in part], IGNORE).flatten(),
                                   ignore_index=IGNORE, label_smoothing=.03) / 2
            loss.backward()
            total += loss.item()
        nn.utils.clip_grad_norm_(net.parameters(), 1.0)
        opt.step()
        plan.step()
        if step % 50 == 0:
            print(step, round(total / 50, 4), flush=True)
            total = 0.0


def export(net, out: Path):
    from onnxruntime.quantization import QuantType, quantize_dynamic
    raw = out.with_suffix(".fp32.onnx")
    letters, marks = torch.randint(3, 39, (2, 40)), torch.randint(3, len(TAGS), (2, 40))
    axes = {n: {0: "verse", 1: "letter"} for n in ("letters", "marks", "scores")}
    torch.onnx.export(net.eval(), (letters, marks), str(raw), dynamo=False, opset_version=17,
                      input_names=["letters", "marks"], output_names=["scores"], dynamic_axes=axes)
    # 7-bit weights: with 8, a server CPU without VNNI can overflow and answer differently from this one
    quantize_dynamic(raw, out, weight_type=QuantType.QInt8, per_channel=True, reduce_range=True)


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("library"); ap.add_argument("catt"); ap.add_argument("out", type=Path)
    ap.add_argument("--steps", type=int, default=2500)
    args = ap.parse_args()
    torch.manual_seed(0)
    whole, no_sukun, rates = verses(args.library)
    print(f"{len(whole)} verses with every mark, {len(no_sukun)} without the sukun", flush=True)
    model = Net()
    model.load_catt(args.catt)
    train(model, whole, no_sukun, rates, args.steps)
    torch.save(model.state_dict(), args.out.with_suffix(".pt"))
    export(model, args.out)
