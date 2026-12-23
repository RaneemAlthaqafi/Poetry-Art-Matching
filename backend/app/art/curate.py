"""Choose which of the museums' works are worth a VLM reading, before any model is called.

1. keep paintings and painted miniatures only;
2. drop by metadata what the site would hide anyway (scenes of prophets, Christ, saints and other
   sacred figures; nudity-prone subjects; gore), so no reading is spent on them;
3. drop works already in the index and the same work offered by two sources;
4. label each work with the poetic world it serves (desert, ruins, night, garden, feast, ...) and
   fill a quota per world, best works first, no artist above a cap, so no genre or painter floods
   the collection: the worlds Arabic poetry needs most get the largest quotas, the broadly loved
   landscapes, still lifes, portraits and genre scenes fill the rest.
"""
from __future__ import annotations

import logging
import re
import unicodedata
from pathlib import Path
from collections import Counter, defaultdict

from ..matching.engine import depicts_religious_figures

log = logging.getLogger(__name__)

ARTIST_CAP = 20          # new works per artist
SERIES_CAP = 40          # ...and per manuscript or album (one Tuti-nama has 300 painted pages)
LATEST_YEAR = 1930
# worlds the museums hold in bulk never take the room another world left empty
MAX_GROWTH = {"east_asia": 1.0, "portrait": 1.3, "people": 1.3, "other": 1.0, "still_life": 1.7}
KNOWN_ARTIST_CAP = 45    # ...and together with what the index already holds

# -- what is left out -------------------------------------------------------------------------------
_NOT_PAINTED = re.compile(
    r"\b(photograph|print|etching|engraving|lithograph|woodcut|sculpture|textile|ceramic|tile|carpet|"
    r"binding|book cover|bookbinding|calligraph\w*|qur'?an|koran|text page|colophon|illuminated frontispiece|"
    r"non-illustrated|verses|illuminat\w+|shamsa|unwan|tughra|firman|fragment|sketchbook|study for|studies|sketch|cartoon for|"
    r"design for|drawing|verso|page of calligraphy|folio of calligraphy|panel of calligraphy)\b", re.I)
_NUDITY = re.compile(
    r"\b(nudes?|naked|bathers?|bathing|baigneu\w+|odalisques?|venus|nymphs?|toilette|harem|leda|dana[eë]|"
    r"bacchan\w+|bacchus|satyrs?|cupid|amor|eros|psyche|diana|lucretia|cleopatra|andromeda|graces|"
    r"judgment of paris|rape|abduction|slave market|turkish bath|hammam|aphrodite|galatea|europa|"
    r"sirens?|mermaids?|temptation|eve|courtesans?|brothel|prostitut\w+|bath|after the bath|"
    r"female nudes?|male nudes?|pan|faun|apollo and daphne|io|callisto|antiope|sleeping beauty)\b", re.I)
_GORE = re.compile(
    r"\b(behead\w+|decapitat\w+|execution|massacre|flaying|martyrdom|martyr|corpse|cadaver|anatomy lesson|"
    r"severed|torture|murder|suicide|slaughter|impaled|hanged|hanging of|death of marat|scalping)\b", re.I)
# sacred figures beyond engine.py's list: other Christian devotional words, the Prophet and his house
# in Islamic miniatures, the prophets under their Arabic and Persian names, and the gods of India
_SACRED = re.compile(
    r"\b(bible|biblical|gospel|god the father|baptism|holy family|virgin and child|mary|maria|"
    r"christian|church fathers?|bishop|pope|cardinal|monks?|nuns?|friar|hermit saint|devotion\w*|"
    r"prayer book|book of hours|psalter|missal|gradual|antiphonary|breviary|choir book|hours of|"
    r"vision of|miracle\w*|ecstasy|stigmat\w+|immaculate|coronation of the virgin|"
    r"muhammad|mohammed|mahomet|prophets?|mi'?raj|buraq|imam|'?ali ibn|husayn|hussein|fatima|kaaba|ka'ba|"
    r"mecca|medina|gabriel|jibra'?il|israfil|archangel|yusuf|zulaykha|zulaikha|sulayman|ibrahim|musa|nuh|"
    r"'?isa|maryam|khizr|khidr|yunus|da'?ud|ayyub|idris|falnama|qisas|anbiya|siyer|hamla|khavaran\w*|"
    r"paradise|hell|heaven|day of judgment|resurrection|plagues?|exodus|pharaoh|israelites|red sea|"
    r"krishna|vishnu|shiva|rama|sita|radha|devi|durga|kali|ganesha?|hanuman|lakshmi|parvati|brahma|indra|"
    r"buddha|bodhisattva|jina|tirthankara|avatars?|ramayana|bhagavata|mahabharata|gita|kalpasutra|deity|"
    r"deities|god|goddess|gods|tantric|mandala|lama|arhats?|luohans?|guanyin|amitabha|thangka|shaka|"
    r"kannon|jizo|daoist immortals?|sutra|jain|mahavira|kalakacharya|perfection of wisdom|shotoku|hotei|"
    r"daruma|bodhidharma|rakan|nirvana|monastery|temple banner|ravana|jatayu|lakshmana|sugriva|arjuna|"
    r"pandavas?|kauravas?|bhima|draupadi|yudhishthira|razm-?nama|harivamsa|bhagavad|shrine|worshipp?\w*|puja|"
    r"hindus?|zeus|jupiter|juno|minerva|mars and|hercules|sacrifice of|saviou?r|adam|eve|noah|moses|abraham|"
    r"solomon|apollo|venus|diana|bacchus|ceres|aurora|cupid|muses?|abel|cain|persephone|ancient of days|mordecai|esther|vertumnus|pomona)\b", re.I)


# the courts and cities whose miniatures are secular: lovers, gardens, hunts, feasts, night scenes
_COURTS = re.compile(r"mughal|rajasthan|rajput|pahari|deccan|bijapur|golconda|hyderabad|lucknow|awadh|delhi|lahore|"
                     r"kashmir|iran|persia|afghanistan|herat|shiraz|tabriz|isfahan|qazvin|bukhara|uzbekistan|"
                     r"samarkand|turkey|ottoman|iraq|baghdad|syria|egypt|safavid|timurid|qajar|ilkhanid|"
                     r"company school|punjab|malwa|sultanate", re.I)


SCREENED_OUT = frozenset(
    line.strip() for line in (Path(__file__).parent / "screened_out.txt").read_text(encoding="utf-8").splitlines()
    if line.strip() and not line.startswith("#"))


def excluded(p: dict) -> str | None:
    """Why a work is left out, or None when it may be read."""
    if p.get("id") in SCREENED_OUT:
        return "seen on a contact sheet and left out"
    title, tags = p.get("title") or "", " ; ".join(p.get("tags") or [])
    kind = f"{p.get('klass', '')} {p.get('medium', '')}"
    if p["src"] in ("met", "cma") and _NOT_PAINTED.search(f"{title} | {kind}") or re.match(r"text\b", title, re.I):
        return "not a painting"
    if p.get("department") == "Medieval Art" or (
            p.get("department") == "Indian and Southeast Asian Art" and not _COURTS.search(p.get("origin") or "")):
        return "religious or sacred figures"           # devotional leaves; Buddhist and Jain manuscripts
    if (p.get("year") or 0) > LATEST_YEAR:
        return "after 1930"
    if re.search(r"\b(composition|abstract\w*|untitled|improvisation|construction)\b", title, re.I):
        return "not a painting"                        # abstract work: nothing a poem's imagery can meet
    if p["src"] == "met" and p.get("department") == "Islamic Art" and not re.search(
            r"watercolor|gold|colou?rs?|gouache|tempera|pigments?|oil", p.get("medium") or "", re.I):
        return "not a painting"                        # ink drawings and sketches
    if p["src"] == "cma" and p.get("klass") == "Manuscript" and not re.search(
            r"opaque watercolor|gouache|gum tempera|ink and color|ink, color|color on paper|tempera", kind, re.I):
        return "not a painting"
    if not p.get("image") or len(title) < 3:
        return "no image or title"
    if depicts_religious_figures(p) or _SACRED.search(f"{title} | {tags}"):
        return "religious or sacred figures"
    if _SACRED.search(p.get("desc") or "") and re.search(
            r"\b(christ|virgin|saint|prophet|krishna|vishnu|shiva|buddha|bodhisattva|deity|god)\b", p.get("desc") or "", re.I):
        return "religious or sacred figures"
    if _NUDITY.search(f"{title} | {tags}") or re.search(r"\b(nude|naked|bare[- ]breasted|unclothed)\b", p.get("desc") or "", re.I):
        return "nudity-prone subject"
    if _GORE.search(f"{title} | {tags}"):
        return "violence"
    return None


# -- the same work twice ----------------------------------------------------------------------------
def _fold(s: str) -> str:
    s = unicodedata.normalize("NFKD", s or "").encode("ascii", "ignore").decode().lower()
    return re.sub(r"[^a-z0-9 ]+", " ", s)


def work_key(p: dict) -> str:
    """Title + the artist's last name, folded: 'The Harvesters' by 'Pieter Bruegel the Elder'."""
    title = re.sub(r"\b(the|a|an|le|la|les|de|der|die|das|el|il)\b", " ", _fold(p.get("title")))
    artist = re.sub(r"\b(the elder|the younger|workshop of|attributed to|follower of|circle of|after|studio of)\b",
                    " ", _fold(re.split(r"[,(;]", p.get("artist") or "")[0]))
    last = (artist.split() or [""])[-1]
    return f"{' '.join(title.split())}|{last}"


# -- poetic worlds ----------------------------------------------------------------------------------
# In priority order: a work belongs to the first world whose words appear in its title, tags or
# description. (world, quota, words)
_ORIENT = (r"arabs?|arabian?|arabes?|araber|bedouin|beduin|b[ée]douins?|moor\w*|maures?|berber|algier\w*|alger\w*|algeria\w*|morocc\w*|maroc\w*|"
           r"tangier|tanger|cairo|caire|kairo|egypt\w*|[ée]gypte?|nile|nil|nubia\w*|caravane|karawane|w[üu]ste|d[ée]sert|"
           r"mosqu[ée]e|moschee|chameaux|chamelier|orientale?s?|bachi-bouzouk|bashi-bazouk|almeh|fantasia|"
           r"sahara|syria\w*|damascus|palmyra|baalbek|petra|sinai|constantinople|istanbul|bosphorus|turk\w*|ottoman|"
           r"persia\w*|oriental\w*|orient|mosque|minaret|bazaar|souk|souq|caravan\w*|camels?|dromedar\w*|oasis|"
           r"(?<!mount )desert(?! island)|sheikh|pasha|sultan|emir|mameluke?s?|janissar\w*|fellah\w*|tunis\w*|tripoli|"
           r"jerusalem|bethlehem|jaffa|beirut|lebanon|smyrna|baghdad|basra|mecca|khan|kasbah|granada|alhambra|"
           r"cordoba|andalusia\w*|bedouin tents?|palm trees?|date palms?|sphinx|pyramids|giza|karnak|luxor|thebes|philae|"
           r"bosporus|golden horn|stamboul|scutari|biskra|bou saada|laghouat|tlemcen|constantine|fez|marrakech|"
           r"muezzin|dervish\w*|harem guard|rug merchant|carpet merchant|water carrier|snake charmer")
WORLDS: list[tuple[str, int, str]] = [
    ("miniature", 650, r"__miniature__"),
    ("desert", 700, _ORIENT),
    ("ruins", 260, r"ruins?|ruined|abandoned|deserted|temple of|tombs?|colosseum|forum|aqueduct|abbey|"
                   r"castle ruins?|capriccio|antiquit\w+|remains of|crumbling|overgrown"),
    ("night", 320, r"night|nocturne|moon\w*|stars?|starry|midnight|lantern|candle\w*|evening star|firelight|"
                   r"campfire|by lamplight|aurora"),
    ("mourning", 180, r"mourn\w*|funeral|burial|grave\w*|cemetery|churchyard|widow\w*|death|dying|dead|"
                      r"deathbed|elegy|orphan\w*|grief|lament\w*|farewell to|last|wreck of|tombstone"),
    ("longing", 230, r"farewell|parting|departure|depart\w*|waiting|letter|love letter|absence|absent|"
                     r"reverie|melanchol\w*|daydream\w*|dream\w*|longing|homesick\w*|exile\w*|emigra\w*|"
                     r"return\w*|window|solitude|solitary|alone|lonely|pensive|thought\w*|memory|memories|"
                     r"remembrance|lovers?|kiss|embrace|betroth\w*|courtship|serenade|tryst|proposal|"
                     r"prisoner|captive"),
    ("feast", 260, r"wine|banquet|feast|drinkers?|drinking|tavern|inn|merry|revel\w*|toast|carous\w*|"
                   r"musicians?|music|concert|lute|guitar|mandolin|violin\w*|flute|singer|singing|song|"
                   r"dance\w*|dancing|dancers?|festival|celebration|wedding|carnival|picnic|grapes|vintage"),
    ("wisdom", 220, r"vanitas|skull|hourglass|old man|old woman|aged|elderly|philosopher|scholar|hermit|"
                    r"alchemist|astronomer|geographer|reading|reader|books?|library|ages of|time|"
                    r"allegory|fortune|fate|wisdom|meditation|contemplat\w*|beggar|poverty|poor|blind|"
                    r"autumn|winter|snow\w*|frost|fallen leaves"),
    ("sea", 320, r"storm\w*|tempest|shipwreck|wreck|gale|squall|rough sea|waves?|breakers?|surf|"
                 r"seascape|marine|sea|ocean|ships?|vessels?|sail\w*|harbou?r|coast|shore|beach|"
                 r"fisherm[ae]n|fishing boats?|lighthouse|thunder\w*|lightning|rainbow|rain\w*|flood|deluge"),
    ("garden", 330, r"gardens?|flowers?|roses?|blossom\w*|orchard|spring|bouquet|lilacs?|irises|iris|"
                    r"poppies|peonies|tulips?|lilies|jasmine|nightingale|birds?|fountain|courtyard|"
                    r"park|meadow|butterfl\w+|vase of|in bloom|wisteria|chrysanthemum\w*|almond|cherry"),
    ("city", 260, r"street|market\w*|square|piazza|plaza|city|town|village|bridge|canal|venice|rome|"
                  r"paris|london|amsterdam|view of|quay|boulevard|cathedral|rooftops|houses|shop|fair"),
    ("horses", 150, r"horses?|cavalry|riders?|horsem[ae]n|battle|siege|charge|combat|warriors?|soldiers?|"
                    r"knights?|hunt\w*|falcon\w*|hounds?|stag|lions?|tigers?|gazelles?|stallion|arab horse"),
    ("dawn_dusk", 260, r"sunset|sunrise|dawn|dusk|twilight|evening|morning|afterglow|daybreak|sundown"),
    ("landscape", 520, r"landscape|mountains?|valley|river|lake|forest|woods?|trees?|fields?|hills?|"
                       r"waterfall|rocks?|pond|stream|path|road|countryside|harvest|haystacks?|wheat|"
                       r"pasture|shepherd\w*|cattle|cows?|sheep|flock|farm|mill|cliffs?|gorge|island"),
    ("still_life", 200, r"still life|fruit|peaches|apples|lemons?|oysters|game|jug|pitcher|glass|table"),
    ("people", 280, r"mother|child\w*|girl|boy|woman|women|man|family|peasants?|workers?|laborers?|"
                    r"gleaners|washerwom[ae]n|spinner|weaver|blacksmith|school|interior|kitchen|lesson"),
    ("east_asia", 170, r"__east_asia__"),
    ("portrait", 240, r"portrait|self-portrait|head of|bust of|mrs\.?|mr\.?|madame|lady|lord|duke|"
                      r"duchess|count\w*|king|queen|prince\w*|sir|miss|don|doña"),
    ("other", 120, r"."),
]
_WORLD_RE = [(name, quota, re.compile(rf"\b(?:{words})\b", re.I)) for name, quota, words in WORLDS]
_MINIATURE = re.compile(r"\b(folio|miniature|album|shahnama|shahnameh|khamsa|divan|diwan|manuscript|"
                        r"ragamala|mughal|safavid|timurid|qajar|rajput|pahari|deccan\w*|persian|opaque watercolor)\b", re.I)


_PORTRAIT = re.compile(r"\b(portrait|sitter|bust-length|half-length|three-quarter length|shown from the "
                       r"(chest|waist|shoulders|knees)|upper body|head and shoulders)\b", re.I)
_SERIES = re.compile(r"\b(?:from|of) (?:a|an|the) ([^,;:(\[]{4,60})", re.I)
_NAMED = [(n, rx) for n, _, rx in _WORLD_RE if n not in ("miniature", "east_asia", "other")]


def series(p: dict) -> str:
    """The manuscript or album a page comes from: '..., from a Tuti-nama (Tales of a Parrot)'."""
    m = _SERIES.findall(p.get("title") or "")
    return _fold(m[-1]).strip() if m and p.get("world") == "miniature" else ""


def world(p: dict) -> str:
    """The poetic world a work serves: the title speaks first, then the museum's tags and description."""
    dep = p.get("department") or ""
    if dep in ("Chinese Art", "Japanese Art", "Korean Art"):
        return "east_asia"
    if (p["src"] in ("met", "cma") and (dep in ("Islamic Art", "Indian and Southeast Asian Art") or _MINIATURE.search(
            f"{p.get('klass', '')} {p.get('medium', '')} {p.get('origin', '')}"))
            and not re.search(r"oil on", p.get("medium") or "", re.I)):
        return "miniature"
    title, tags, desc = p.get("title") or "", " ; ".join(p.get("tags") or []), p.get("desc") or ""
    for name, rx in _NAMED:
        if rx.search(title):
            return name
    if "orientalist" in (p.get("why") or []):               # a painter of the East, a title that says no more
        return "desert"
    if _PORTRAIT.search(f"{tags} | {desc[:260]}") or re.search(r"(^| ; )(male|female)( ; |$)", tags):
        return "portrait"                                  # a sitter's name as the title
    for text in (tags, desc):
        for name, rx in _NAMED:
            if name != "portrait" and rx.search(text):
                return name
    return "other"


def quality(p: dict) -> float:
    """A rough order within a world: works people know, by painters people know, come first."""
    q = 0.0
    if p["src"] == "wd":
        q += 2.0 * min(p.get("sitelinks") or 0, 4) + min((p.get("creator_links") or 0) / 25, 2.0)
        q += 1.0 if {"creator", "orientalist"} & set(p.get("why") or []) else 0.0
        q += 0.5 if p.get("source") != "Wikimedia Commons" else 0.0
    else:
        q += 2.5                                              # a museum's own open-access record and image
        q += 2.0 if p.get("highlight") else 0.0
        q += 0.6 if p.get("qid") else 0.0                     # known to Wikidata: usually a discussed work
        q += 0.8 if p.get("artist") and not re.search(r"anonymous|unknown|workshop|follower|after |style of|"
                                                      r"attributed|circle of|imitator|copy", p["artist"], re.I) else 0.0
    q += 0.4 if p.get("desc") else 0.0
    q += 0.3 if p.get("title_ar") else 0.0
    return q


def fame(p: dict) -> int:
    """The index's `fame` is a count of Wikipedia editions; the works already there start at 5.
    New works sit just under them (the score bonus is logarithmic: 3 -> +0.011, 5 -> +0.014, the
    Mona Lisa +0.04), a little higher when a museum singles the work out or Wikipedia writes about it:
    unknown works are not buried, and none outranks a work visitors recognise on fame alone."""
    if p["src"] == "wd":
        return max(3, min(p.get("sitelinks") or 0, 30))
    return 5 if p.get("highlight") else 4 if p.get("qid") else 3


def balanced(works: list[dict]) -> list[dict]:
    """The same works, every world spread evenly along the list (best of each first): the reading
    follows this order, so a run stopped half-way has read half of every world, not the first worlds."""
    seen, total = Counter(), Counter(p["world"] for p in works)
    place = {}
    for p in sorted(works, key=lambda p: -quality(p)):
        seen[p["world"]] += 1
        place[p["id"]] = (seen[p["world"]] - 0.5) / total[p["world"]]
    return sorted(works, key=lambda p: (place[p["id"]], p["id"]))


def curate(candidates: list[dict], existing: list[dict], target: int = 4400,
           keep: list[dict] = ()) -> tuple[list[dict], dict]:
    """The works to read, and a report (what was left out and why, how many per world and source).
    `keep` is an earlier choice: those works stay, and count towards the quotas and the artist caps."""
    report: dict = {"candidates": len(candidates), "excluded": Counter(), "by_source_in": Counter(
        p["src"] for p in candidates)}
    have_ids = {p["id"] for p in existing}
    have_qids = {p["id"][3:] for p in existing if p["id"].startswith("wd-")}
    have_keys = {work_key(p) for p in existing}
    have_artist = Counter(_fold(p.get("artist")) for p in existing)

    before = len(keep)
    keep = [p for p in keep if not excluded(p)]          # the rules may have tightened since
    report["excluded"]["earlier choice, now against a rule"] = before - len(keep)
    kept_ids = {p["id"] for p in keep}
    pool, seen_keys, seen_qids = [], {work_key(p) for p in keep}, {p["qid"] for p in keep if p.get("qid")}
    # museums' own records first: where a work is offered twice the open-access museum image is kept
    for p in sorted(candidates, key=lambda p: p["src"] == "wd"):
        if p["id"] in kept_ids:
            continue
        why = excluded(p)
        key = work_key(p)
        if not why and (p["id"] in have_ids or (p.get("qid") and p["qid"] in have_qids) or key in have_keys):
            why = "already in the index"
        if not why and ((p.get("qid") and p["qid"] in seen_qids) or (key in seen_keys and key.split("|")[1])):
            why = "same work from two sources"
        if why:
            report["excluded"][why] += 1
            continue
        seen_keys.add(key)
        if p.get("qid"):
            seen_qids.add(p["qid"])
        p["world"] = world(p)
        p["fame"] = fame(p)
        pool.append(p)
    report["eligible"] = len(pool)
    report["eligible_by_world"] = Counter(p["world"] for p in pool)

    scale = target / sum(q for _, q, _ in WORLDS)
    by_world: dict[str, list[dict]] = defaultdict(list)
    for p in pool:
        by_world[p["world"]].append(p)
    chosen, per_artist = keep, Counter(_fold(p.get("artist")) for p in keep)
    per_series = Counter(series(p) for p in keep)
    took = Counter(p["world"] for p in keep)
    for w in by_world:
        by_world[w].sort(key=lambda p: (-quality(p), p["id"]))
    picked: set[str] = set()
    # each world up to its quota; then, while there is room, every world may grow a step at a time,
    # so a world that could not fill its quota hands the room to all the others, not to one
    for grow in (1.0, 1.3, 1.7, 2.3, 3.0, 99.0):
        for name, quota, _ in WORLDS:
            for p in by_world[name]:
                if len(chosen) >= target or took[name] >= round(quota * scale * min(grow, MAX_GROWTH.get(name, 99))):
                    break
                a, ser = _fold(p.get("artist")), series(p)
                if p["id"] in picked or (a and (per_artist[a] >= ARTIST_CAP or per_artist[a] + have_artist[a]
                                                >= KNOWN_ARTIST_CAP)) or (ser and per_series[ser] >= SERIES_CAP):
                    continue
                picked.add(p["id"])
                per_artist[a] += 1
                per_series[ser] += 1
                took[name] += 1
                chosen.append(p)
    report["excluded"]["over a quota or a cap (world, artist, manuscript)"] = len(pool) - len(picked)
    chosen = balanced(chosen)
    report["chosen"] = len(chosen)
    report["chosen_by_world"] = Counter(p["world"] for p in chosen)
    report["chosen_by_source"] = Counter(p["src"] for p in chosen)
    report["top_artists"] = per_artist.most_common(12)
    for k in ("excluded", "by_source_in", "eligible_by_world", "chosen_by_world", "chosen_by_source"):
        report[k] = dict(report[k])
    return chosen, report
