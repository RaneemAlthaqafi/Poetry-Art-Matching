"""The world's best-known public-domain paintings, from Wikidata, with images from Wikimedia Commons.

Fame is measured by Wikidata "sitelinks": how many Wikipedia language editions have an article on
the painting (Mona Lisa ~ 150, The Starry Night ~ 100, a typical museum piece 0-2). That keeps the
collection to works visitors recognise and feel something for.

Only works whose creator died more than 100 years ago (or that are dated before 1900 when the
creator is unknown) are kept, so images are public domain. Many paintings also carry an Arabic
title on Wikidata, which the page shows.

Query service: https://query.wikidata.org (one query, no scraping). Images:
https://commons.wikimedia.org/wiki/Special:FilePath/<file>?width=N
"""
from __future__ import annotations

import json
import logging
import re
import time
import urllib.parse
from datetime import date

import httpx

from ..config import get_settings

log = logging.getLogger(__name__)

SPARQL = "https://query.wikidata.org/sparql"
# Step 1: paintings held by the world's major museums, with their sitelink counts. Scanning every
# painting on Wikidata for sitelinks exceeds the 60 s query limit; going through the collections
# (property P195) is fast, and almost every famous painting hangs in one of them.
MUSEUMS = {
    "Q19675": "Louvre", "Q3044768": "Louvre (Department of Paintings)", "Q188740": "MoMA",
    "Q1140648": "Museum of Fine Arts, Budapest", "Q1328605": "National Gallery of Scotland", "Q160236": "Metropolitan Museum of Art", "Q180788": "National Gallery",
    "Q160112": "Prado", "Q51252": "Uffizi", "Q23402": "Musée d'Orsay", "Q190804": "Rijksmuseum",
    "Q132783": "Hermitage", "Q95569": "Kunsthistorisches Museum", "Q239303": "Art Institute of Chicago",
    "Q224124": "Van Gogh Museum", "Q154568": "Alte Pinakothek", "Q165631": "Gemäldegalerie Berlin",
    "Q221092": "Mauritshuis", "Q195436": "Tate Britain", "Q214867": "National Gallery of Art",
    "Q303139": "Belvedere", "Q176251": "Thyssen-Bornemisza", "Q209121": "Musée de l'Orangerie",
    "Q183334": "Tretyakov Gallery", "Q211043": "Russian Museum", "Q49133": "Museum of Fine Arts Boston",
    "Q1471477": "Courtauld Gallery", "Q2365880": "Museo del Novecento", "Q4859": "Gemäldegalerie Alte Meister",
    "Q1641836": "Musée Marmottan Monet", "Q731126": "J. Paul Getty Museum", "Q1201549": "Kröller-Müller Museum",
    "Q842858": "Nationalmuseum Stockholm", "Q1192305": "Ateneum", "Q3329787": "Musée des Beaux-Arts de Lyon",
    "Q511": "Vatican Museums", "Q858": "Sistine Chapel", "Q2983474": "Pinacoteca di Brera",
    "Q5895": "Galleria Borghese", "Q49135": "Philadelphia Museum of Art", "Q657415": "Frick Collection",
    "Q1132918": "Wallace Collection", "Q1752085": "Musée Condé", "Q12013217": "National Museum in Warsaw",
}
TOP_QUERY = """
SELECT ?item ?sitelinks ?image WHERE {
  VALUES ?museum { %(museums)s }
  ?item wdt:P195 ?museum ; wdt:P31 wd:Q3305213 ; wikibase:sitelinks ?sitelinks .
  FILTER(?sitelinks >= %(min_links)d)
  ?item wdt:P18 ?image .
}
"""
# Step 2, in batches: titles (English + Arabic), creator, dates, collection, movement.
DETAIL_QUERY = """
SELECT ?item ?label_en ?label_ar ?creatorLabel ?creator_ar ?death ?inception ?collection ?collectionLabel ?movementLabel WHERE {
  VALUES ?item { %(items)s }
  OPTIONAL { ?item rdfs:label ?label_en FILTER(LANG(?label_en) = "en") }
  OPTIONAL { ?item rdfs:label ?label_ar FILTER(LANG(?label_ar) = "ar") }
  OPTIONAL { ?item wdt:P571 ?inception . }
  OPTIONAL { ?item wdt:P170 ?creator .
             OPTIONAL { ?creator rdfs:label ?creatorLabel FILTER(LANG(?creatorLabel) = "en") }
             OPTIONAL { ?creator rdfs:label ?creator_ar FILTER(LANG(?creator_ar) = "ar") }
             OPTIONAL { ?creator wdt:P570 ?death . } }
  OPTIONAL { ?item wdt:P195 ?collection . ?collection rdfs:label ?collectionLabel FILTER(LANG(?collectionLabel) = "en") }
  OPTIONAL { ?item wdt:P135 ?movement . ?movement rdfs:label ?movementLabel FILTER(LANG(?movementLabel) = "en") }
}
"""


def _sparql(http: httpx.Client, query: str) -> list[dict]:
    for attempt in range(4):
        try:
            r = http.get(SPARQL, params={"query": query})
            if r.status_code == 200:
                return r.json()["results"]["bindings"]
            log.warning("Wikidata %s, retrying", r.status_code)
        except (httpx.TimeoutException, httpx.RemoteProtocolError) as e:
            log.warning("Wikidata %s, retrying", type(e).__name__)
        time.sleep(5 * (attempt + 1))
    raise RuntimeError("Wikidata query failed 4 times")


COMMONS_API = "https://commons.wikimedia.org/w/api.php"
WIDTHS = {"thumb": 330, "image": 960, "image_large": 1920}   # Commons only renders standard widths


def commons_image(file_url: str, width: int) -> str:
    """Wikidata gives http://commons.wikimedia.org/wiki/Special:FilePath/<name>; ask for a width."""
    name = urllib.parse.unquote(file_url.rsplit("/", 1)[-1])
    return f"https://commons.wikimedia.org/wiki/Special:FilePath/{urllib.parse.quote(name)}?width={width}"


def _renders(http: httpx.Client, file_url: str) -> bool:
    """Some originals are too large for Commons to thumbnail (HTTP 422)."""
    try:
        r = http.get(commons_image(file_url, WIDTHS["thumb"]), follow_redirects=True, timeout=30)
        return r.status_code == 200 and r.headers.get("content-type", "").startswith("image/")
    except httpx.HTTPError:
        return False


def _alternative_files(http: httpx.Client, qid: str) -> list[str]:
    """Other Commons files marked as a digital representation (P6243) of the painting."""
    try:
        r = http.get(COMMONS_API, params={"action": "query", "list": "search", "srnamespace": 6, "srlimit": 6,
                                          "srsearch": f"haswbstatement:P6243={qid}", "format": "json"}, timeout=30)
        hits = r.json().get("query", {}).get("search", [])
    except (httpx.HTTPError, ValueError):
        return []
    return [f"http://commons.wikimedia.org/wiki/Special:FilePath/{urllib.parse.quote(h['title'][5:])}"
            for h in hits if h["title"].lower().endswith((".jpg", ".jpeg", ".png", ".tif", ".tiff"))]


def working_image(http: httpx.Client, qid: str, file_url: str) -> str | None:
    if _renders(http, file_url):
        return file_url
    for alt in _alternative_files(http, qid):
        time.sleep(0.2)
        if _renders(http, alt):
            log.info("%s: original too large, using %s", qid, urllib.parse.unquote(alt.rsplit("/", 1)[-1]))
            return alt
    log.info("%s: no renderable image, skipped", qid)
    return None


def _clean_title(t: str) -> str:
    """'ليلة النجوم (لوحة)' / 'The Kiss (painting)' -> drop the disambiguation suffix."""
    return re.sub(r"\s*\((لوحة|لوحة فنية|painting|Klimt|Van Gogh)\)\s*$", "", t, flags=re.I).strip()


def _year(v: str | None) -> int | None:
    m = re.match(r"^(-?\d{1,4})", (v or "").lstrip("+"))
    return int(m.group(1)) if m else None


def fetch_famous(limit: int = 2500, min_links: int = 3) -> list[dict]:
    s = get_settings()
    pd_year = date.today().year - 101
    headers = {"Accept": "application/sparql-results+json", "User-Agent": s.http_user_agent}
    with httpx.Client(headers=headers, timeout=120) as http:
        top: dict[str, tuple[int, str]] = {}
        cache = s.cache_dir / f"wikidata_top_{min_links}.json"
        if cache.exists():
            rows = json.loads(cache.read_text("utf-8"))
        else:
            museums = list(MUSEUMS)
            rows = []
            for i in range(0, len(museums), 10):      # 10 museums per query keeps each one fast
                rows += _sparql(http, TOP_QUERY % {"min_links": min_links,
                                                   "museums": " ".join(f"wd:{m}" for m in museums[i:i + 10])})
            cache.write_text(json.dumps(rows), "utf-8")
        for b in rows:
            qid = b["item"]["value"].rsplit("/", 1)[-1]
            n = int(b["sitelinks"]["value"])
            if qid not in top or n > top[qid][0]:
                top[qid] = (n, b["image"]["value"])
        ranked = sorted(top, key=lambda q: -top[q][0])[: limit * 2]   # spare room for non-PD works
        log.info("Wikidata: %d paintings with >= %d sitelinks", len(top), min_links)

        out: dict[str, dict] = {}
        for i in range(0, len(ranked), 40):
            batch = ranked[i:i + 40]
            rows = _sparql(http, DETAIL_QUERY % {"items": " ".join(f"wd:{q}" for q in batch)})
            info: dict[str, dict] = {}
            for b in rows:
                g = lambda k: (b.get(k) or {}).get("value")  # noqa: E731
                qid = g("item").rsplit("/", 1)[-1]
                d = info.setdefault(qid, {"movements": []})
                for k in ("label_en", "label_ar", "creatorLabel", "creator_ar"):
                    d.setdefault(k, g(k))
                coll = (g("collection") or "").rsplit("/", 1)[-1]
                if coll in MUSEUMS and "museum" not in d:      # the museum, not a former owner
                    d["museum"] = g("collectionLabel") or MUSEUMS[coll]
                d["death"] = max(filter(None, [d.get("death"), _year(g("death"))]), default=None)
                d.setdefault("made", _year(g("inception")))
                if g("movementLabel") and g("movementLabel") not in d["movements"]:
                    d["movements"].append(g("movementLabel"))
            for qid in batch:
                d = info.get(qid)
                if not d:
                    continue
                death, made = d.get("death"), d.get("made")
                public = (death is not None and death <= pd_year) or \
                         (death is None and made is not None and made < 1900)
                title = d.get("label_en") or ""
                if not public or not title or re.fullmatch(r"Q\d+", title):
                    continue
                fame, image = top[qid]
                image = working_image(http, qid, image)
                if not image:
                    continue
                out[qid] = {
                    "id": f"wd-{qid}",
                    "source": d.get("museum") or "Wikimedia Commons",
                    "title": _clean_title(title),
                    "title_ar": _clean_title(d.get("label_ar") or ""),
                    "artist": d.get("creatorLabel") or "",
                    "artist_ar": d.get("creator_ar") or "",
                    "date": str(made) if made else "",
                    "style": ", ".join(d["movements"][:2]),
                    "medium": "",
                    "tags": [],
                    "alt_text": "",
                    "fame": fame,
                    **{k: commons_image(image, w) for k, w in WIDTHS.items()},
                    "link": f"https://www.wikidata.org/wiki/{qid}",
                }
            log.info("Wikidata details %d/%d, %d public-domain kept", i + len(batch), len(ranked), len(out))
            if len(out) >= limit:
                break
            time.sleep(1)
    paintings = sorted(out.values(), key=lambda p: -p["fame"])[:limit]
    log.info("Wikidata: %d famous public-domain paintings (fame %d..%d, %d with Arabic titles)",
             len(paintings), paintings[0]["fame"], paintings[-1]["fame"],
             sum(1 for p in paintings if p["title_ar"]))
    return paintings
