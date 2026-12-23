"""More public-domain paintings from open-access museums, for the worlds Arabic poetry needs most
(desert and caravans, ruins, night, gardens, feasts, miniatures) and a broad fill of loved works.

Sources, all free and keyless, only works flagged public domain / CC0 that have an image:
  met   The Metropolitan Museum of Art, Collection API (isPublicDomain): European Paintings,
        the American Wing, Islamic Art (miniatures and album pages)
  cma   Cleveland Museum of Art, Open Access API (cc0=1): paintings and painted manuscript leaves
  nga   National Gallery of Art, open data CSVs on GitHub (open-access images, IIIF)
  wd    Wikidata + Wikimedia Commons: paintings by Orientalist painters and paintings whose genre or
        depicted subject is one the collection lacks, public domain by the creator's death date
(The Art Institute of Chicago's image server refuses hot-linked images, so it is left out.)

Every answer is cached under data/cache/sources/, so a second run costs nothing and an interrupted
one resumes. Each work becomes one record in the shape the index uses, plus what curation needs:
src, src_id, licence, qid, klass, tags, desc, highlight, sitelinks.
"""
from __future__ import annotations

import csv
import io
import json
import logging
import re
import threading
import time
import urllib.parse
import urllib.request
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from datetime import date
from pathlib import Path

import httpx

from ..config import get_settings
from .famous import SPARQL, _clean_title, _year, commons_image
from .famous import WIDTHS as COMMONS_WIDTHS

log = logging.getLogger(__name__)

USER_AGENT = "OpenAccessArtIndex/1.0 (public-domain collection builder; polite, cached)"


def _dir() -> Path:
    d = get_settings().cache_dir / "sources"
    d.mkdir(parents=True, exist_ok=True)
    return d


def _http(timeout: float = 60) -> httpx.Client:
    return httpx.Client(headers={"User-Agent": USER_AGENT}, timeout=timeout, follow_redirects=True)


def _get(http: httpx.Client, url: str, tries: int = 5, **kw) -> httpx.Response | None:
    """GET with exponential backoff on refusals and timeouts; None for a missing record."""
    delay = 3.0
    for _ in range(tries):
        try:
            r = http.get(url, **kw)
            if r.status_code == 200:
                return r
            if r.status_code == 404:
                return None
        except httpx.HTTPError:
            pass
        time.sleep(delay)
        delay = min(delay * 2, 60)
    return None


def _cached(name: str, make):
    path = _dir() / name
    if path.exists():
        return json.loads(path.read_text("utf-8"))
    data = make()
    path.write_text(json.dumps(data, ensure_ascii=False), "utf-8")
    return data


# -- The Met ----------------------------------------------------------------------------------------
MET = "https://collectionapi.metmuseum.org/public/collection"
MET_SEARCHES = {          # department id -> the museum's "medium" facets that hold painted works
    14: ("Paintings", "Codices", "Albums"),      # Islamic Art: miniatures and album pages (first: the
    15: ("Paintings",),                          # Robert Lehman Collection        rarest in the index)
    11: ("Paintings",),                          # European Paintings
    1: ("Paintings",),                           # The American Wing
}
MET_PAINTED = ("painting", "codices", "miniature", "album")


def _met_ids(http: httpx.Client) -> list[int]:
    ids: dict[int, None] = {}
    for dep, media in MET_SEARCHES.items():
        for medium in media:
            offset = 0
            while True:
                r = _get(http, f"{MET}/v1.1/search", params={
                    "q": "*", "medium": medium, "hasImages": "true", "isPublicDomain": "true",
                    "departmentId": dep, "limit": 500, "offset": offset})
                d = r.json() if r is not None else {}
                batch = d.get("objectIDs") or []
                ids.update(dict.fromkeys(batch))
                offset += len(batch)
                if not batch or offset >= d.get("total", 0):
                    break
                time.sleep(0.3)
            log.info("Met department %s, %s: %d ids so far", dep, medium, len(ids))
    return list(ids)


def _met_record(o: dict) -> dict | None:
    klass = (o.get("classification") or "").lower()
    if not (o.get("isPublicDomain") and o.get("primaryImageSmall")) or not any(k in klass for k in MET_PAINTED):
        return None
    small = o["primaryImageSmall"]
    return {
        "id": f"met-{o['objectID']}", "src": "met", "src_id": str(o["objectID"]), "licence": "CC0 (Met Open Access)",
        "source": "The Metropolitan Museum of Art",
        "title": o.get("title") or "", "title_ar": "",
        "artist": o.get("artistDisplayName") or "", "artist_ar": "",
        "date": o.get("objectDate") or "", "year": o.get("objectEndDate") or None,
        "style": "", "medium": o.get("medium") or "",
        "origin": ", ".join(x for x in (o.get("culture"), o.get("country")) if x),
        "department": o.get("department") or "", "klass": o.get("classification") or "",
        "tags": [t["term"] for t in o.get("tags") or [] if t.get("term")],
        "desc": "", "alt_text": "", "highlight": bool(o.get("isHighlight")),
        "qid": (o.get("objectWikidata_URL") or "").rsplit("/", 1)[-1],
        "image": small, "thumb": small, "image_large": o.get("primaryImage") or small,
        "link": o.get("objectURL") or f"https://www.metmuseum.org/art/collection/search/{o['objectID']}",
    }


def fetch_met(rate: float = 1.2, fetch: bool = True) -> list[dict]:
    """One request per object (the API has no bulk records). The Met's bot wall answers 403 to
    anything faster than about one request a second sustained, whatever the documented limit, so
    requests are paced at `rate` a second. Each answer is appended to met_objects.jsonl: a stopped
    run resumes, and a later run uses whatever has been fetched so far."""
    with _http(30) as http:
        ids = _cached("met_ids.json", lambda: _met_ids(http))
        path = _dir() / "met_objects.jsonl"
        done: dict[int, dict | None] = {}
        if path.exists():
            for line in path.read_text("utf-8").splitlines():
                if line.strip():
                    d = json.loads(line)
                    done[d["oid"]] = d["rec"]
        todo = [i for i in ids if i not in done] if fetch else []
        log.info("Met: %d ids, %d fetched, %d to fetch now", len(ids), len(done), len(todo))
        gate, slot = threading.Lock(), [0.0]

        def get(oid: int):
            with gate:
                wait = slot[0] - time.monotonic()
                slot[0] = max(slot[0], time.monotonic()) + 1 / rate
            if wait > 0:
                time.sleep(wait)
            r = _get(http, f"{MET}/v1/objects/{oid}", tries=4)
            try:
                return oid, _met_record(r.json()) if r is not None else None
            except ValueError:
                return oid, None

        with path.open("a", encoding="utf-8") as f, ThreadPoolExecutor(3) as pool:
            for n, (oid, rec) in enumerate(pool.map(get, todo), 1):
                done[oid] = rec
                f.write(json.dumps({"oid": oid, "rec": rec}, ensure_ascii=False) + "\n")
                f.flush()
                if n % 250 == 0:
                    log.info("Met objects %d/%d", n, len(todo))
    return [done[i] for i in ids if done.get(i)]


# -- Cleveland --------------------------------------------------------------------------------------
CMA = "https://openaccess-api.clevelandart.org/api/artworks/"
CMA_FIELDS = ("id,accession_number,title,creation_date,creation_date_latest,creators,culture,technique,"
              "department,collection,type,images,url,description,share_license_status")


def _cma_record(a: dict) -> dict | None:
    web = ((a.get("images") or {}).get("web") or {}).get("url")
    if a.get("share_license_status") != "CC0" or not web:
        return None
    makers = [c for c in a.get("creators") or [] if (c.get("role") or "artist") == "artist"] or a.get("creators") or []
    artist = re.sub(r"\s*\(.*", "", (makers[0].get("description") or "")) if makers else ""
    text = re.sub(r"<[^>]+>", " ", a.get("description") or "")
    return {
        "id": f"cma-{a['id']}", "src": "cma", "src_id": str(a["id"]), "licence": "CC0 (CMA Open Access)",
        "source": "Cleveland Museum of Art",
        "title": a.get("title") or "", "title_ar": "", "artist": artist, "artist_ar": "",
        "date": a.get("creation_date") or "", "year": a.get("creation_date_latest"),
        "style": "", "medium": a.get("technique") or "",
        "origin": ", ".join(a.get("culture") or []), "department": a.get("department") or "",
        "klass": a.get("type") or "", "tags": [], "desc": text[:600], "alt_text": "", "highlight": False, "qid": "",
        "image": web, "thumb": web, "image_large": web,
        "link": a.get("url") or f"https://www.clevelandart.org/art/{a.get('accession_number', '')}",
    }


def fetch_cma() -> list[dict]:
    def pull():
        out = []
        with _http(120) as http:
            for kind in ("Painting", "Manuscript"):
                skip = 0
                while True:
                    r = _get(http, CMA, params={"cc0": 1, "has_image": 1, "type": kind, "limit": 200,
                                                "skip": skip, "fields": CMA_FIELDS})
                    d = r.json() if r is not None else {"data": [], "info": {"total": 0}}
                    out += d["data"]
                    skip += 200
                    log.info("Cleveland %s %d/%d", kind, min(skip, d["info"]["total"]), d["info"]["total"])
                    if skip >= d["info"]["total"] or not d["data"]:
                        break
                    time.sleep(0.5)
        return out
    return [r for r in map(_cma_record, _cached("cma_artworks.json", pull)) if r]


# -- National Gallery of Art ------------------------------------------------------------------------
NGA = "https://raw.githubusercontent.com/NationalGalleryOfArt/opendata/main/data/"


NGA_STYLES = ("Baroque", "Renaissance", "Realist", "Impressionist", "Romantic", "Rococo", "Post-Impressionist",
              "Neoclassic", "Gothic", "Naive", "Mannerist", "Symbolist")


def _nga_csv(http: httpx.Client, name: str):
    path = _dir() / f"nga_{name}"
    if not path.exists():
        log.info("NGA: downloading %s", name)
        with http.stream("GET", NGA + name) as r:
            r.raise_for_status()
            tmp = path.with_suffix(".part")
            with tmp.open("wb") as f:
                for chunk in r.iter_bytes(1 << 20):
                    f.write(chunk)
            tmp.replace(path)
    csv.field_size_limit(1 << 30)
    return csv.DictReader(io.open(path, encoding="utf-8", newline=""))


def fetch_nga() -> list[dict]:
    def pull():
        with _http(300) as http:
            objs = {r["objectid"]: r for r in _nga_csv(http, "objects.csv")
                    if r["classification"] == "Painting" and r["isvirtual"] == "0"}
            terms: dict[str, list[str]] = {}
            for r in _nga_csv(http, "objects_terms.csv"):
                if r["objectid"] in objs and r["termtype"] in ("Theme", "Keyword", "School", "Style"):
                    terms.setdefault(r["objectid"], []).append(r["term"])
            out = []
            for r in _nga_csv(http, "published_images.csv"):
                o = objs.get(r["depictstmsobjectid"])
                if not o or r["openaccess"] != "1" or r["viewtype"] != "primary" or r["sequence"] not in ("0", ""):
                    continue
                objs.pop(r["depictstmsobjectid"])           # one image per painting
                iiif = r["iiifurl"]
                out.append({
                    "id": f"nga-{o['objectid']}", "src": "nga", "src_id": o["objectid"],
                    "licence": "CC0 (NGA Open Access)", "source": "National Gallery of Art",
                    "title": o["title"], "title_ar": "", "artist": o["attribution"], "artist_ar": "",
                    "date": o["displaydate"], "year": int(o["endyear"]) if o["endyear"].lstrip("-").isdigit() else None,
                    "style": next((t for t in terms.get(o["objectid"], []) if t in NGA_STYLES), ""),
                    "medium": o["medium"], "origin": "", "department": o["departmentabbr"],
                    "klass": "Painting", "tags": terms.get(o["objectid"], []), "desc": r["assistivetext"][:600],
                    "alt_text": "", "highlight": False, "qid": o["wikidataid"],
                    "image": f"{iiif}/full/!960,960/0/default.jpg", "thumb": f"{iiif}/full/!330,330/0/default.jpg",
                    "image_large": f"{iiif}/full/!1920,1920/0/default.jpg",
                    "link": f"https://www.nga.gov/artworks/{o['objectid']}",
                })
            return out
    return _cached("nga_paintings.json", pull)


# -- Wikidata ---------------------------------------------------------------------------------------
# painters of the Arab and Ottoman lands: every public-domain painting of theirs is a candidate
ORIENTALISTS = (
    "Eugène Fromentin", "David Roberts", "Gustave Guillaumet", "Charles-Théodore Frère", "Théodore Frère",
    "Edwin Lord Weeks", "Frederick Arthur Bridgman", "Ludwig Deutsch", "Rudolf Ernst", "Alberto Pasini",
    "Prosper Marilhat", "Alexandre-Gabriel Decamps", "Léon Belly", "John Frederick Lewis", "Osman Hamdi Bey",
    "Gustav Bauernfeind", "Carl Haag", "Adolf Schreyer", "Narcisse Berchère", "Eugène Girardet",
    "Jean-Joseph Benjamin-Constant", "Benjamin-Constant", "Giulio Rosati", "Hermann David Salomon Corrodi",
    "Hermann Corrodi", "Paul Leroy", "Étienne Dinet", "Alphonse-Étienne Dinet", "Arthur Melville",
    "Frederick Goodall", "William James Müller", "Georges Washington", "Victor Huguet", "Eugen Bracht",
    "Leopold Carl Müller", "Charles Wilda", "Arthur von Ferraris", "Fabio Fabbi", "Jean Discart",
    "Paul Joanovitch", "Paja Jovanović", "Stanisław Chlebowski", "Amedeo Preziosi", "Fausto Zonaro",
    "Şeker Ahmed Pasha", "Hoca Ali Rıza", "Halil Pasha", "Süleyman Seyyid", "José Villegas Cordero",
    "Jules Laurens", "Adrien Dauzats", "Eugène Flandin", "Émile Vernet-Lecomte", 
    "Hippolyte Lazerges", "Albert Aublet", "Maurice Bompard", "Jean-Baptiste Vanmour", "Antoine de Favray",
    "Louis-Claude Mouchot", "Henri Rousseau (painter, 1875)", "Édouard Frédéric Wilhelm Richter", "Rudolf Weisse",
    "Raphael von Ambros", "Franz Xaver Kosler", "Alois Schönn", "Carl Werner", "Wilhelm Gentz", "Max Rabes",
    "Georg Macco", "Themistocles von Eckenbrecher", "Ernst Koerner", "Otto Pilny", "Tony Binder",
    "Charles Robertson", "Walter Charles Horsley", "Robert Talbot Kelly", "Augustus Osborne Lamplough",
    "John Varley Jr.", "Frank Dillon", "Thomas Seddon", 
    "Henri-Paul Motte", "Paul Lazerges", "Georges Clairin", 
    "Jean Lecomte du Nouÿ", 
    "Eugène Alexis Girardet", "Alfred Dehodencq", "Benjamin Roubaud", "Marius Bauer",
    "Antonio Fabrés", "Francisco Lameyer", "Cesare Biseo", "Stefano Ussi",
    "Roberto Guastalla", 
    "Ottoman miniature",
)
# painters of the night, the sea, ruins, gardens, solitude and old age, and broadly loved landscapes
PAINTERS = (
    "Henry Wallis", "Edwin Long", "Joseph Farquharson", "William Logsdail", "Richard Dadd", "Théodore Chassériau", "Gustave Boulanger", "Henri Regnault",
    "Émile Bernard", "Mariano Fortuny", "Marià Fortuny", "Ippolito Caffi", "Vasily Vereshchagin", "Vasily Polenov", "Ivan Bilibin",
    "Konstantin Makovsky", "Martiros Saryan", "Niko Pirosmani", "Félix Ziem", "Charles Landelle", "Paul-Désiré Trouillebert", "Charles Bargue",
    "Jean-Léon Gérôme", "Eugène Delacroix", "Horace Vernet", "Ivan Aivazovsky", "Edward Lear",
    "William Holman Hunt", "Charles Gleyre", "Jean-Étienne Liotard", "Henri Rousseau",
    "Caspar David Friedrich", "Ivan Shishkin", "Arkhip Kuindzhi", "Isaac Levitan", "Carl Spitzweg",
    "Johan Christian Dahl", "Carl Gustav Carus", "Atkinson Grimshaw", "Albert Bierstadt", "Thomas Cole",
    "Frederic Edwin Church", "Hubert Robert", "Giovanni Paolo Panini", "Claude Lorrain", "Jacob van Ruisdael",
    "Aert van der Neer", "Claude-Joseph Vernet", "Caspar Scheuren", "Andreas Achenbach", "Oswald Achenbach",
    "Vilhelm Hammershøi", "Peder Severin Krøyer", "Akseli Gallen-Kallela", "Albert Edelfelt", "Ilya Repin",
    "Alexei Savrasov", "Fyodor Vasilyev", "Mikalojus Konstantinas Čiurlionis",
    "Henri Fantin-Latour", "Rachel Ruysch", "Jan van Huysum", "Willem Claesz. Heda", "Pieter Claesz",
    "Jean-Baptiste-Camille Corot", "Charles-François Daubigny", "Théodore Rousseau", "Jean-François Millet",
    "John Constable", "J. M. W. Turner", "Thomas Moran", "Winslow Homer", "Martin Johnson Heade",
    "Sanford Robinson Gifford", "Abbott Handerson Thayer", "John William Waterhouse", "Edmund Leighton",
    "Frederic Leighton", "Lawrence Alma-Tadema", "John Singer Sargent", "Joaquín Sorolla", "Santiago Rusiñol",
    "Giovanni Segantini", "Arnold Böcklin", "Ferdinand Hodler", "Odilon Redon", "Henri Le Sidaner",
    "Salvator Rosa", "Alessandro Magnasco", "Joseph Wright of Derby", "Georges de La Tour", "Philip James de Loutherbourg",
    "John Martin", "Karl Friedrich Schinkel", "Carl Blechen", "Ludwig Richter", "Hans Thoma", "Anselm Feuerbach",
    "Ivan Kramskoi", "Vasily Perov", "Mikhail Nesterov", "Viktor Vasnetsov", "Nikolai Ge", "Mikhail Vrubel",
    "Józef Chełmoński", "Jacek Malczewski", "Aleksander Gierymski", "Albert Pinkham Ryder", "George Inness",
    "Ralph Albert Blakelock", "Thomas Eakins", "Eastman Johnson", "Jozef Israëls", "Anton Mauve",
    "Johan Barthold Jongkind", "Frits Thaulow", "Harald Sohlberg", "Eugène Jansson", "Prins Eugen",
    "Christen Købke", "P.S. Krøyer", "Anna Ancher", "Laurits Andersen Ring", "Fernand Khnopff",
    "Léon Spilliaert", "William Degouve de Nuncques", "Xavier Mellery", "Alfred Stevens", "James Tissot",
    "Jules Breton", "Jules Bastien-Lepage", "Léon Lhermitte", "Rosa Bonheur", "Gustave Doré",
)
GENRES = ("landscape art", "landscape painting", "marine art", "seascape", "still life", "vanitas", "nocturne",
          "cityscape", "veduta", "capriccio", "genre art", "genre painting", "Orientalism", "animal painting",
          "hunting scene", "flower painting", "pastoral", "winter landscape", "night scene", "moonlit landscape",
          "ruins painting", "architectural painting", "battle painting", "allegory", "Persian miniature",
          "Mughal painting", "Ottoman miniature", "miniature")
DEPICTS = ("desert", "camel", "dromedary", "caravan", "oasis", "Bedouin", "ruins", "ruin", "moonlight", "Moon",
           "full moon", "crescent", "night", "night sky", "star", "starry sky", "garden", "rose", "nightingale",
           "palm tree", "date palm", "tent", "mosque", "minaret", "bazaar", "souq", "marketplace", "Cairo",
           "Constantinople", "Istanbul", "Damascus", "Algiers", "Tangier", "Nile", "pyramid", "Great Sphinx of Giza",
           "storm", "thunderstorm", "shipwreck", "sunset", "sunrise", "dawn", "dusk", "twilight", "evening",
           "wine", "banquet", "feast", "lute", "oud", "musician", "falconry", "hunting", "Arabian horse",
           "farewell", "mourning", "grief", "widow", "cemetery", "grave", "tomb", "skull", "hourglass", "old age",
           "shepherd", "fountain", "courtyard", "Arabs", "Arab", "Moors", "Alhambra", "waterfall", "rain", "snow",
           "fog", "mist", "lighthouse", "sailing ship", "fisherman", "letter", "love letter", "window", "candle",
           "lantern", "campfire", "solitude", "melancholy", "sleep", "dream", "loneliness", "autumn", "spring",
           "blossom", "flower", "orchard", "wheat field", "cloud", "sea", "wave", "river", "mountain", "forest",
           "lovers", "kiss", "embrace", "mother", "childhood", "exile", "prisoner", "beggar", "poverty", "poet",
           "book", "reading", "scholar", "philosopher", "chess", "dance", "wedding", "gazelle", "falcon", "lion")

_ORIENTALISTS = frozenset(ORIENTALISTS)

_BY_CREATOR = """
SELECT DISTINCT ?item ?image ?sitelinks WHERE {
  VALUES ?name { %(names)s }
  ?creator rdfs:label ?name .
  ?item wdt:P170 ?creator ; wdt:P31 wd:Q3305213 ; wdt:P18 ?image ; wikibase:sitelinks ?sitelinks .
} LIMIT 6000
"""
_BY_PROPERTY = """
SELECT DISTINCT ?item ?image ?sitelinks WHERE {
  VALUES ?name { %(names)s }
  ?thing rdfs:label ?name .
  ?item wdt:%(prop)s ?thing ; wdt:P31 wd:Q3305213 ; wdt:P18 ?image ; wikibase:sitelinks ?sitelinks .
} LIMIT 6000
"""
_DETAIL = """
SELECT ?item ?label_en ?label_ar ?creatorLabel ?creator_ar ?creatorLinks ?death ?inception ?collectionLabel
       ?movementLabel ?genreLabel ?depictsLabel WHERE {
  VALUES ?item { %(items)s }
  OPTIONAL { ?item rdfs:label ?label_en FILTER(LANG(?label_en) = "en") }
  OPTIONAL { ?item rdfs:label ?label_ar FILTER(LANG(?label_ar) = "ar") }
  OPTIONAL { ?item wdt:P571 ?inception . }
  OPTIONAL { ?item wdt:P170 ?creator . ?creator wikibase:sitelinks ?creatorLinks .
             OPTIONAL { ?creator rdfs:label ?creatorLabel FILTER(LANG(?creatorLabel) = "en") }
             OPTIONAL { ?creator rdfs:label ?creator_ar FILTER(LANG(?creator_ar) = "ar") }
             OPTIONAL { ?creator wdt:P570 ?death . } }
  OPTIONAL { ?item wdt:P195 ?collection . ?collection rdfs:label ?collectionLabel FILTER(LANG(?collectionLabel) = "en") }
  OPTIONAL { ?item wdt:P135 ?movement . ?movement rdfs:label ?movementLabel FILTER(LANG(?movementLabel) = "en") }
  OPTIONAL { ?item wdt:P136 ?genre . ?genre rdfs:label ?genreLabel FILTER(LANG(?genreLabel) = "en") }
  OPTIONAL { ?item wdt:P180 ?depicts . ?depicts rdfs:label ?depictsLabel FILTER(LANG(?depictsLabel) = "en") }
}
"""


def _sparql(http: httpx.Client | None, query: str) -> list[dict]:
    """The query service refuses httpx (by its connection fingerprint) whatever the User-Agent says,
    so these few requests go through urllib."""
    body = urllib.parse.urlencode({"query": query}).encode()
    delay = 5.0
    for _ in range(5):
        req = urllib.request.Request(SPARQL, data=body, headers={
            "User-Agent": USER_AGENT, "Accept": "application/sparql-results+json"})
        try:
            with urllib.request.urlopen(req, timeout=90) as r:
                return json.loads(r.read())["results"]["bindings"]
        except (OSError, ValueError) as e:              # HTTPError and timeouts are OSErrors
            log.warning("Wikidata %s", str(e)[:80])
        time.sleep(delay)
        delay *= 2
    return []


def _names(names) -> str:
    return " ".join(json.dumps(n, ensure_ascii=False) + "@en" for n in names)


def _wd_candidates(http: httpx.Client) -> dict[str, dict]:
    """QID -> {image, sitelinks, why}: every painting found by a creator, genre or depicted subject."""
    found: dict[str, dict] = {}

    def run(kind: str, names, query: str, step: int, **extra):
        for i in range(0, len(names), step):
            part = names[i:i + step]
            rows = _sparql(http, query % {"names": _names(part), **extra})
            for b in rows:
                qid = b["item"]["value"].rsplit("/", 1)[-1]
                d = found.setdefault(qid, {"image": b["image"]["value"], "sitelinks": int(b["sitelinks"]["value"]),
                                           "why": []})
                if kind not in d["why"]:
                    d["why"].append(kind)
            log.info("Wikidata %s %s...: %d rows, %d paintings so far", kind, part[0], len(rows), len(found))
            time.sleep(2)

    run("orientalist", ORIENTALISTS, _BY_CREATOR, 12)
    run("creator", PAINTERS, _BY_CREATOR, 12)
    run("genre", GENRES, _BY_PROPERTY, 4, prop="P136")
    run("depicts", DEPICTS, _BY_PROPERTY, 6, prop="P180")
    return found


def fetch_wikidata(max_details: int = 12000) -> list[dict]:
    pd_year = date.today().year - 101
    with _http(90) as http:
        found = _cached("wd_candidates.json", lambda: _wd_candidates(http))
        # details are the slow part: every Orientalist work first, then the works most likely to be
        # kept (own Wikipedia article, a painter we looked for, several reasons), up to max_details
        ranked = sorted(found, key=lambda q: ("orientalist" not in found[q]["why"], -min(found[q]["sitelinks"], 3),
                                              "creator" not in found[q]["why"], -len(found[q]["why"]),
                                              int(q[1:])))[:max_details]
        path = _dir() / "wd_details.jsonl"
        info: dict[str, dict] = {}
        if path.exists():
            for line in path.read_text("utf-8").splitlines():
                if line.strip():
                    d = json.loads(line)
                    info[d["qid"]] = d
        todo = [q for q in ranked if q not in info]
        log.info("Wikidata: %d candidates, details for %d more", len(found), len(todo))
        with path.open("a", encoding="utf-8") as f:
            for i in range(0, len(todo), 60):
                batch = todo[i:i + 60]
                got: dict[str, dict] = {}
                for b in _sparql(http, _DETAIL % {"items": " ".join(f"wd:{q}" for q in batch)}):
                    g = lambda k: (b.get(k) or {}).get("value")  # noqa: E731
                    d = got.setdefault(g("item").rsplit("/", 1)[-1], {"movements": [], "genres": [], "depicts": []})
                    for k in ("label_en", "label_ar", "creatorLabel", "creator_ar", "collectionLabel"):
                        if g(k) and not d.get(k):
                            d[k] = g(k)
                    d["death"] = max(filter(None, [d.get("death"), _year(g("death"))]), default=None)
                    d["creator_links"] = max(d.get("creator_links") or 0, int(g("creatorLinks") or 0))
                    if d.get("made") is None:
                        d["made"] = _year(g("inception"))
                    for k, key in (("movementLabel", "movements"), ("genreLabel", "genres"), ("depictsLabel", "depicts")):
                        if g(k) and g(k) not in d[key]:
                            d[key].append(g(k))
                for q in batch:
                    d = {"qid": q, **got.get(q, {})}
                    info[q] = d
                    f.write(json.dumps(d, ensure_ascii=False) + "\n")
                f.flush()
                log.info("Wikidata details %d/%d", i + len(batch), len(todo))
                time.sleep(1.5)
    out = []
    for q in ranked:
        d = info.get(q) or {}
        title = _clean_title(d.get("label_en") or "")
        death, made = d.get("death"), d.get("made")
        public = (death is not None and death <= pd_year) or (death is None and made is not None and made < 1880)
        if not public or not title or re.fullmatch(r"Q\d+", title):
            continue
        c = found[q]
        out.append({
            "id": f"wd-{q}", "src": "wd", "src_id": q, "licence": "public domain (creator died before %d)" % (pd_year + 1),
            "source": d.get("collectionLabel") or "Wikimedia Commons",
            "title": title, "title_ar": _clean_title(d.get("label_ar") or ""),
            "artist": d.get("creatorLabel") or "", "artist_ar": d.get("creator_ar") or "",
            "date": str(made) if made else "", "year": made, "style": ", ".join(d.get("movements", [])[:2]),
            "medium": "", "origin": "", "department": "", "klass": "painting",
            "tags": d.get("genres", []) + d.get("depicts", [])[:12], "desc": "", "alt_text": "",
            "highlight": False, "qid": q, "sitelinks": c["sitelinks"], "creator_links": d.get("creator_links") or 0,
            "why": c["why"] if d.get("creatorLabel") in _ORIENTALISTS else [w for w in c["why"] if w != "orientalist"],
            **{k: commons_image(c["image"], w) for k, w in COMMONS_WIDTHS.items()},
            "link": f"https://www.wikidata.org/wiki/{q}",
        })
    return out


SOURCES = {"met": fetch_met, "cma": fetch_cma, "nga": fetch_nga, "wd": fetch_wikidata}


_AR_PAINTER = """
SELECT ?name ?ar WHERE {
  VALUES ?name { %(names)s }
  ?p rdfs:label ?name ; wdt:P31 wd:Q5 ; wdt:P106 ?job ; rdfs:label ?ar .
  VALUES ?job { wd:Q1028181 wd:Q3391743 wd:Q15296811 wd:Q1281618 }
  FILTER(LANG(?ar) = "ar")
}
"""
_AR_WORK = """
SELECT ?item ?ar WHERE { VALUES ?item { %(items)s } ?item rdfs:label ?ar FILTER(LANG(?ar) = "ar") }
"""


def arabic_names(works: list[dict]) -> int:
    """Arabic titles and artist names from Wikidata's Arabic labels, where they exist: the title of a
    work a museum links to Wikidata, the name of a painter found under exactly the museum's spelling
    (and only when one painter carries it). Nothing is transliterated or invented; the rest stay empty."""
    cache_path = _dir() / "arabic_names.json"
    cache = json.loads(cache_path.read_text("utf-8")) if cache_path.exists() else {"artist": {}, "work": {}}
    names = sorted({p["artist"] for p in works if p.get("artist") and not p.get("artist_ar")
                    and p["artist"] not in cache["artist"] and '"' not in p["artist"]})
    for i in range(0, len(names), 80):
        part = names[i:i + 80]
        got: dict[str, set] = {}
        for b in _sparql(None, _AR_PAINTER % {"names": _names(part)}):
            got.setdefault(b["name"]["value"], set()).add(b["ar"]["value"])
        for n in part:
            cache["artist"][n] = next(iter(got[n])) if len(got.get(n, ())) == 1 else ""
        time.sleep(1.5)
    qids = sorted({p["qid"] for p in works if p.get("qid") and not p.get("title_ar") and p["qid"] not in cache["work"]})
    for i in range(0, len(qids), 200):
        part = qids[i:i + 200]
        got = {b["item"]["value"].rsplit("/", 1)[-1]: b["ar"]["value"]
               for b in _sparql(None, _AR_WORK % {"items": " ".join(f"wd:{q}" for q in part)})}
        for q in part:
            cache["work"][q] = _clean_title(got.get(q, ""))
        time.sleep(1.5)
    cache_path.write_text(json.dumps(cache, ensure_ascii=False), "utf-8")
    n = 0
    for p in works:
        if not p.get("artist_ar") and cache["artist"].get(p.get("artist") or ""):
            p["artist_ar"] = cache["artist"][p["artist"]]
            n += 1
        if not p.get("title_ar") and cache["work"].get(p.get("qid") or ""):
            p["title_ar"] = cache["work"][p["qid"]]
            n += 1
    return n


def fetch_all(names=tuple(SOURCES), met_fetch: bool = True) -> list[dict]:
    out = []
    for n in names:
        got = fetch_met(fetch=met_fetch) if n == "met" else SOURCES[n]()
        log.info("%s: %d works with an image, public domain", n, len(got))
        out += got
    log.info("sources: %s", dict(Counter(p["src"] for p in out)))
    return out
