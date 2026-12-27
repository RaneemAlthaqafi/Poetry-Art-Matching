"""The keeper's page: who is on the site now and what they did, read from nginx's visit log.

No cookies, no script in the visitor's browser, nothing sent anywhere. The log line carries no
query string (so no search text and no names), and an address is only ever used to tell one
visitor from another: it is hashed with a daily key and never shown or stored by this service.

  python stats.py            serve /stats/ (the page) and /stats/data (JSON, needs X-Stats-Token)
  python stats.py seed       stdin: nginx "combined" lines; stdout: the same visits as log lines
"""
import hashlib
import hmac
import json
import os
import re
import sys
import threading
import time
import urllib.request
from collections import Counter, deque
from datetime import datetime, timedelta, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

LOG = Path(os.environ.get("VISITS_LOG", "/logs/access.log"))
DAILY = LOG.with_name("daily.json")
TOKEN = os.environ.get("STATS_TOKEN", "")
API = os.environ.get("API_URL", "http://api:8000")
TZ = timezone(timedelta(hours=3))          # the keeper's clock (Riyadh, no daylight saving)
MAX_LOG_BYTES = 60 * 1024 * 1024           # the log is emptied past this; the day totals are kept in daily.json
SESSION_GAP = 30 * 60

BOT = re.compile(r"bot|crawl|spider|slurp|facebookexternalhit|preview|whatsapp/|curl|wget|python|go-http|"
                 r"headless|scan|monitor|httpclient|okhttp|java/|libwww|axios|node-fetch|^-?$", re.I)
# a desktop Chrome that tells its full build number (Chrome/117.0.5938.132): browsers stopped doing that
# in 2023 (they say 117.0.0.0), and scanners that render the page still copy the old form
FAKE = re.compile(r"^(?!.*(?:Mobile|Android|Electron)).*Chrome/\d+\.0\.[1-9]\d*\.\d", re.I)
PROBE = re.compile(r"\.(php|env|git|asp|aspx|jsp|cgi|sql|bak|xml|txt)\b|/wp-|/\.|/cgi-bin|/admin|/vendor|/actuator", re.I)
STATIC = re.compile(r"^/(assets/|favicon|og\.png|apple-touch|robots|stats/|api/paintings/[^/]+/(w\d+\.webp|image\.jpg)|api/audio/)")
MOBILE = re.compile(r"Mobile|iPhone|Android|iPad", re.I)
APPS = [("LinkedInApp", "لينكدإن"), ("Instagram", "إنستقرام"), ("FBAN", "فيسبوك"), ("FBAV", "فيسبوك"),
        ("Twitter", "إكس"), ("Snapchat", "سناب شات"), ("musical_ly", "تيك توك"), ("Bytedance", "تيك توك")]
HOSTS = [("linkedin", "لينكدإن"), ("lnkd.in", "لينكدإن"), ("t.co", "إكس"), ("twitter", "إكس"), ("x.com", "إكس"),
         ("google", "قوقل"), ("bing", "بنق"), ("instagram", "إنستقرام"), ("facebook", "فيسبوك"), ("snapchat", "سناب شات"),
         ("tiktok", "تيك توك"), ("t.me", "تيليقرام"), ("telegram", "تيليقرام"), ("github", "قيت هب"), ("huggingface", "هقنق فيس")]

OPENS = ("open", "open_wall", "open_ded")

events: deque = deque(maxlen=400_000)   # (ts, visitor, kind, arg, source, mobile, status)
from_wall: dict[str, float] = {}        # visitor -> when they last opened one public dedication or gift
lock = threading.Lock()
titles: dict[str, str] = {}


def visitor_id(day: str, ip: str, ua: str) -> str:
    return hashlib.sha256(f"{TOKEN}|{day}|{ip}|{ua}".encode()).hexdigest()[:8]


def source_of(ref: str, ua: str) -> str:
    for mark, name in APPS:
        if mark in ua:
            return name
    host = re.sub(r"^https?://([^/]+).*", r"\1", ref or "").lower()
    if not host or host == "-" or "muallaqa" in host or host.startswith(("localhost", "127.")):
        return ""
    for mark, name in HOSTS:
        if mark in host:
            return name
    return host.removeprefix("www.")


def classify(method: str, path: str):
    """A visit line as (kind, arg), or None when it says nothing about what the visitor did."""
    if not path.startswith("/api/"):
        if path.startswith("/ihdaat/"):
            return "open_ded", ""
        if path.rstrip("/") == "/ihdaat":
            return "open_wall", ""
        return ("open", "") if path == "/" else None
    p = path[5:]
    if p in ("status", "eras", "meters", "samples") or p.startswith("admin/"):
        return "js", ""                       # proof that a real browser ran the page, nothing more
    if p.startswith("paintings/"):
        return "letter", ""                   # one painting by its id: a gift's link was opened (see take)
    if p.startswith("letters/"):              # the id says nothing of the gift, only that two lines are about one
        return {"GET": "letter", "PUT": "wrote"}.get(method, "js"), p[8:]
    if p in ("did/gift-open", "did/gift-sent"):
        return p[4:].replace("-", "_"), ""
    if p == "poems/search":
        return "search", ""
    if p == "poems/random":
        return "random", ""
    if p.endswith("/explain"):
        return None                           # asked for by the page itself after a poem is opened
    if p.startswith("poems/"):
        return "poem", p[6:]
    if p.startswith("poets/"):
        return "poet", ""
    if p == "match" and method == "POST":
        return "match", ""
    if p == "recite" and method == "POST":
        return "listen", ""
    if p == "voices" and method == "POST":
        return "voice_up", ""
    if p.startswith("voices/") and method == "GET":
        return "voice_play", ""
    if p == "wall":
        return ("publish", "") if method == "POST" else ("wall", "")
    if p.startswith("wall/"):
        if p.endswith("/report"):
            return "report", ""
        if p.endswith("/voice"):
            return ("voice_up", "") if method == "PUT" else ("voice_play", "")
        return ("unpublish", "") if method == "DELETE" else ("one_ded", "")
    return None                               # not an address of this site: someone trying doors


def take(line: str):
    try:
        r = json.loads(line)
        ts = datetime.fromisoformat(r["t"]).timestamp()
    except (ValueError, KeyError, TypeError):
        return
    ua, path = r.get("u", ""), r.get("p", "")
    if BOT.search(ua) or FAKE.search(ua) or PROBE.search(path) or STATIC.match(path):
        return
    what = classify(r.get("m", "GET"), path)
    if not what:
        return
    day = datetime.fromtimestamp(ts, TZ).strftime("%Y-%m-%d")
    vid, kind = visitor_id(day, r.get("ip", ""), ua), what[0]
    status = int(r.get("s") or 0)
    if kind == "letter" and what[1]:          # a gift asks for its painting right after, as a dedication does
        from_wall[vid] = ts
        if status >= 400:
            kind = "js"
    elif kind == "one_ded":                     # a public dedication asks for its painting right after
        from_wall[vid] = ts
        kind = "js"
    elif kind == "letter" and ts - from_wall.get(vid, 0) < 15:
        kind = "js"
    events.append((ts, vid, kind, what[1],
                   source_of(r.get("r", ""), ua), bool(MOBILE.search(ua)), status))


def follow():
    """Read the log as nginx writes it; empty it when it grows past the cap."""
    pos, carry = 0, b""
    while True:
        try:
            size = LOG.stat().st_size
            if size < pos:
                pos, carry = 0, b""
            if size > pos:
                with LOG.open("rb") as f:
                    f.seek(pos)
                    chunk = carry + f.read()
                    pos = f.tell()
                lines = chunk.split(b"\n")
                carry = lines.pop()
                with lock:
                    for ln in lines:
                        take(ln.decode("utf-8", "replace"))
            if pos > MAX_LOG_BYTES:
                keep_days()
                os.truncate(LOG, 0)     # nginx appends, so it carries on from the start of the file
                pos, carry = 0, b""
        except FileNotFoundError:
            pass
        except Exception as e:   # the page must outlive a bad line or a full disk
            print("follow:", e, flush=True)
        time.sleep(2)


def title_of(pid: str) -> str:
    if pid not in titles and len(titles) < 5000:
        try:
            with urllib.request.urlopen(f"{API}/api/poems/{pid}", timeout=3) as r:
                p = json.load(r)
            titles[pid] = f"{p.get('title', '')} · {p.get('poet', '')}".strip(" ·")
        except Exception:
            titles[pid] = ""
    return titles.get(pid, "")


LABEL = {"open": "فتح الموقع", "open_wall": "فتح صفحة الإهداءات", "open_ded": "فتح إهداء منشور", "search": "بحث عن قصيدة",
         "random": "طلب قصيدة عشوائية", "poem": "اختار قصيدة", "poet": "تصفح قصائد شاعر", "match": "حصل على لوحة",
         "letter": "فتح هدية وصلته أو عاينها", "gift_open": "فتح نافذة الإهداء", "gift_sent": "أرسل هدية خاصة",
         "listen": "استمع للإلقاء", "voice_up": "رفع رسالة بصوته", "voice_play": "استمع لرسالة صوتية",
         "wall": "تصفح الإهداءات", "publish": "نشر إهداء عام", "unpublish": "حذف إهداءه", "report": "أبلغ عن إهداء"}


def real_visitors(evs) -> set:
    """Those who did something, or whose browser opened the page and ran it. A page that never ran is a
    link preview or a bot, and a lone API call without a page is a script."""
    opened = {e[1] for e in evs if e[2] in OPENS}
    return {e[1] for e in evs if e[2] not in OPENS and (e[2] != "js" or e[1] in opened)}


def day_summary(evs) -> dict:
    """Counts for one day's events (real visitors only)."""
    real = real_visitors(evs)
    evs = [e for e in evs if e[1] in real]
    who = lambda kind: len({e[1] for e in evs if e[2] == kind})
    n = lambda kind: sum(1 for e in evs if e[2] == kind)
    # a gift opened by someone who did not write it. An old long link has no id: there, by someone who
    # had not been choosing a painting that day
    wrote = {(e[1], e[3]) for e in evs if e[2] == "wrote"}
    chose = {e[1] for e in evs if e[2] in ("match", "wrote")}
    got = {e[1] for e in evs if e[2] == "letter" and ((e[1], e[3]) not in wrote if e[3] else e[1] not in chose)}
    return {"visitors": len(real), "gifted": who("gift_sent"), "gift_open": who("gift_open"),
            "letters": len(got), "picked": len({e[1] for e in evs if e[2] == "match" and e[6] < 400}), "matches": n("match"), "listened": who("listen"),
            "published": n("publish"), "voices": n("voice_up"), "wall": who("wall") or who("open_wall"),
            "errors": sum(1 for e in evs if e[6] >= 500), "limited": sum(1 for e in evs if e[6] == 429)}


def by_day():
    days: dict[str, list] = {}
    for e in events:
        days.setdefault(datetime.fromtimestamp(e[0], TZ).strftime("%Y-%m-%d"), []).append(e)
    return days


def keep_days():
    try:
        kept = json.loads(DAILY.read_text("utf-8")) if DAILY.exists() else {}
    except ValueError:
        kept = {}
    with lock:
        for day, evs in by_day().items():
            kept[day] = day_summary(evs)
    DAILY.write_text(json.dumps(dict(sorted(kept.items())[-400:]), ensure_ascii=False), "utf-8")
    return kept


def report() -> dict:
    now = time.time()
    today = datetime.fromtimestamp(now, TZ).strftime("%Y-%m-%d")
    kept = keep_days()
    with lock:
        evs = [e for e in events if e[0] > now - 48 * 3600]
    real = real_visitors(evs)
    evs = [e for e in evs if e[1] in real]
    day_of = lambda ts: datetime.fromtimestamp(ts, TZ).strftime("%Y-%m-%d")
    todays = [e for e in evs if day_of(e[0]) == today]

    # visitors per hour, the last 24 hours
    start = int(now // 3600) * 3600 - 23 * 3600
    hours = [{"t": datetime.fromtimestamp(start + i * 3600, TZ).strftime("%H:00"), "n": 0} for i in range(24)]
    seen = [set() for _ in range(24)]
    for e in evs:
        i = int((e[0] - start) // 3600)
        if 0 <= i < 24:
            seen[i].add(e[1])
    for i in range(24):
        hours[i]["n"] = len(seen[i])

    # where today's visitors came from, and on what
    first: dict[str, tuple] = {}
    for e in todays:
        if e[1] not in first or (e[4] and not first[e[1]][0]):
            first[e[1]] = (e[4], e[5])
    sources = Counter(src or "مباشر" for src, _ in first.values())
    phones = sum(1 for _, m in first.values() if m)

    poems = Counter(e[3] for e in todays if e[2] == "poem")
    top = [{"title": title_of(pid) or "قصيدة", "n": n} for pid, n in poems.most_common(8)]

    # what each visitor did: one row per visit, the latest first, repeats folded into a count
    visits: list[dict] = []
    open_visit: dict[str, dict] = {}
    for e in evs:
        ts, vid, kind, arg, src, mobile, status = e
        v = open_visit.get(vid)
        if not v or ts - v["last"] > SESSION_GAP:
            v = {"id": vid, "start": ts, "last": ts, "source": "", "mobile": mobile, "steps": []}
            open_visit[vid] = v
            visits.append(v)
        v["last"] = ts
        v["source"] = v["source"] or src
        if kind in ("js", "wrote"):
            continue
        label = LABEL[kind]
        if kind == "poem":
            t = title_of(arg)
            label = f"اختار «{t}»" if t else label
        if status >= 500:
            label += " (خطأ من الخادم)"
        elif status == 429:
            label += " (رُفض لكثرة الطلبات)"
        elif status == 499:                   # nginx: the visitor left before the answer
            label = {"match": "انتظر اللوحة ثم ترك"}.get(kind, label + " (ترك قبل أن يكتمل)")
        if v["steps"] and v["steps"][-1]["label"] == label:
            v["steps"][-1]["n"] += 1
        else:
            v["steps"].append({"t": datetime.fromtimestamp(ts, TZ).strftime("%H:%M"), "label": label, "n": 1})
    clock = lambda ts: datetime.fromtimestamp(ts, TZ).strftime("%H:%M")
    rows = [{"id": v["id"], "from": v["source"] or "مباشر", "device": "جوال" if v["mobile"] else "كمبيوتر",
             "start": clock(v["start"]), "day": day_of(v["start"]), "minutes": round((v["last"] - v["start"]) / 60),
             "active": now - v["last"] < 300, "steps": v["steps"]}
            for v in sorted(visits, key=lambda v: -v["last"])[:60] if v["steps"]]

    yesterday = (datetime.fromtimestamp(now, TZ) - timedelta(days=1)).strftime("%Y-%m-%d")
    return {"at": clock(now), "today": today, "now": len({e[1] for e in evs if e[0] > now - 300}),
            "t": kept.get(today) or day_summary([]), "y": kept.get(yesterday),
            "hours": hours, "sources": sources.most_common(8), "phones": phones, "computers": len(first) - phones,
            "poems": top, "visits": rows, "days": [{"day": d, **s} for d, s in sorted(kept.items())[-14:]]}


PAGE = (Path(__file__).with_name("page.html")).read_text("utf-8") if Path(__file__).with_name("page.html").exists() else ""


class Handler(BaseHTTPRequestHandler):
    def send(self, code: int, body: bytes, kind: str):
        self.send_response(code)
        self.send_header("Content-Type", kind)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Robots-Tag", "noindex, nofollow")
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        path = self.path.split("?")[0]
        if path in ("/stats", "/stats/"):
            return self.send(200, PAGE.encode(), "text/html; charset=utf-8")
        given = self.headers.get("X-Stats-Token", "")
        if path == "/stats/data" and TOKEN and hmac.compare_digest(TOKEN.encode(), given.encode()):
            return self.send(200, json.dumps(report(), ensure_ascii=False).encode(), "application/json; charset=utf-8")
        self.send(404, b"not found", "text/plain")   # closed, or a wrong key: a page that does not exist

    def log_message(self, *_):
        pass


COMBINED = re.compile(r'^(\S+) - \S+ \[([^\]]+)\] "(\S+) (\S+)[^"]*" (\d+) \S+ "([^"]*)" "([^"]*)"')


def seed():
    for line in sys.stdin:
        m = COMBINED.match(line)
        if not m:
            continue
        ip, when, method, uri, status, ref, ua = m.groups()
        t = datetime.strptime(when, "%d/%b/%Y:%H:%M:%S %z").isoformat()
        print(json.dumps({"t": t, "ip": ip, "m": method, "p": uri.split("?")[0], "s": int(status), "r": ref, "u": ua}))


if __name__ == "__main__":
    if sys.argv[1:] == ["seed"]:
        seed()
    else:
        threading.Thread(target=follow, daemon=True).start()
        ThreadingHTTPServer(("0.0.0.0", 8080), Handler).serve_forever()
