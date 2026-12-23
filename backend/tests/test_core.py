import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.llm import _extract_json  # noqa: E402
from app.matching.prompts import reading_to_text  # noqa: E402
from app.poetry.arabic import normalize  # noqa: E402
from app.poetry.build_library import _death_year, _verses, build, pack, unpack  # noqa: E402
from app.poetry.library import Library  # noqa: E402
from app.poetry.reverence import mentions_prophet  # noqa: E402
from app.tts.recitation import diacritic_ratio  # noqa: E402


def test_normalize_folds_diacritics_and_letter_forms():
    assert normalize("أَضحى التَنائي بَديلاً") == normalize("اضحي التنائي بديلا") == "اضحي التناءي بديلا"


def test_verses_pair_hemistichs_and_keep_free_lines():
    assert _verses(["صدر", "عجز", "صدر ثان", "عجز ثان"], False) == ("hemistichs", [["صدر", "عجز"], ["صدر ثان", "عجز ثان"]])
    assert _verses(["سطر", " ", "سطر آخر"], True) == ("lines", [["سطر"], ["سطر آخر"]])
    assert unpack(pack([["أ", "ب"]])) == [["أ", "ب"]]


def test_death_year_only_when_certain():
    assert _death_year("رفعت الصليبي", "رفعت الصليبي 1335 - 1372 هـ / 1916 - 1952 م ولد في السلط") == 1952
    assert _death_year("أحمد شوقي", "أشهر شعراء العصر الأخير") == 1932           # from the curated list
    late = "ولد بدمياط سنة 1908م، " + "وعمل في القاهرة " * 10 + "ثم انضم لجماعة أبولو (1932- 1934)"
    assert _death_year("حسن كامل الصيرفي", late) is None                         # a span that dates something else
    assert _death_year("فاروق جويدة", "فاروق جويدة (10 فبراير 1946 - ) شاعر مصري") is None
    assert _death_year("س", "شاعر معاصر (1900 - 1950)") is None


def test_library_build_and_search(tmp_path):
    import pyarrow as pa
    import pyarrow.parquet as pq
    rows = [
        {"poem title": "الخيل والليل", "poem meter": "بحر البسيط", "poem theme": "قصيدة فخر",
         "poem verses": ["الخَيلُ وَاللَيلُ وَالبَيداءُ تَعرِفُني", "وَالسَيفُ وَالرُمحُ وَالقِرطاسُ وَالقَلَمُ"] * 2,
         "poem url": "https://www.aldiwan.net/poem1.html", "poet name": "المتنبي", "poet description": None,
         "poet era": "العصر العباسي"},
        {"poem title": None, "poem meter": "الطويل", "poem theme": None,                     # same poem, other site
         "poem verses": ["الخيل والليل والبيداء تعرفني", "والسيف والرمح والقرطاس والقلم"] * 2,
         "poem url": "https://poetry.dctabudhabi.ae/#/poem/1", "poet name": "المتنبي", "poet description": None,
         "poet era": None},
        {"poem title": "حديث", "poem meter": "الكامل", "poem theme": None, "poem verses": ["شطر حديث جدا هنا", "وعجز حديث آخر"],
         "poem url": "", "poet name": "شاعر حي", "poet description": "شاعر معاصر", "poet era": "العصر الحديث"},
    ]
    pq.write_table(pa.Table.from_pylist(rows), tmp_path / "a.parquet")
    out = tmp_path / "lib.db"
    assert build([str(tmp_path / "a.parquet")], out)["poems"] == 2                 # every poet by default
    stats = build([str(tmp_path / "a.parquet")], out, public_domain_only=True)
    assert stats["poems"] == 1 and stats["duplicates"] == 1 and stats["skipped_rights"] == 1
    lib = Library(out)
    hit = lib.search("والليل والبيداء", "verses")["poems"]
    assert [p["poet"] for p in hit] == ["المتنبي"] and "البيداء" in normalize(hit[0]["excerpt"])
    poem = lib.poem(hit[0]["id"])
    assert poem["meter"] == "البسيط" and poem["era"] == "العصر العباسي" and len(poem["verses"]) == 2
    assert poem["attribution"]["text"] == "الديوان"
    assert lib.search("المتنبي")["poets"][0]["name"] == "المتنبي"
    assert lib.random_poem()["id"] == poem["id"] or lib.random_poem() is not None


def test_extract_json_from_fenced_answer():
    assert _extract_json('سأجيب:\n```json\n{"best": 2, "ranking": [2, 1]}\n```') == {"best": 2, "ranking": [2, 1]}


def test_extract_json_ignores_thought_block():
    assert _extract_json('<thought>{"draft": 1} hmm</thought>\n```json\n{"best": 3}\n```') == {"best": 3}


def test_reading_to_text_skips_empty_fields():
    t = reading_to_text({"scene_ar": "", "scene_en": "A night sea", "mood": ["حزين"], "time": ""})
    assert t == "الجو: حزين\nScene: A night sea"


def test_diacritic_ratio():
    assert diacritic_ratio("وَلَيلٍ كَمَوجِ البَحرِ") > 0.45
    assert diacritic_ratio("وليل كموج البحر") == 0


def test_segment_finds_pauses():
    import numpy as np
    from app.tts.timing import SAMPLE_RATE, segment
    rng = np.random.default_rng(0)
    speech = lambda s: rng.uniform(-0.5, 0.5, int(s * SAMPLE_RATE)).astype(np.float32)
    quiet = lambda s: np.zeros(int(s * SAMPLE_RATE), dtype=np.float32)
    audio = np.concatenate([quiet(0.3), speech(2), quiet(0.4), speech(1.5), quiet(0.2), speech(0.1),
                            quiet(0.9), speech(2.5), quiet(0.3)])
    # a short breath (0.2 s) inside the second piece must not be taken as a boundary
    spans = segment(audio, ["صدر البيت الأول", "عجز البيت الأول", "صدر البيت الثاني"])
    assert [round(a, 1) for a, _ in spans] == [0.3, 2.7, 5.4]


def test_poetry_phones_keep_vowels():
    from app.tts.tiny_voca_ar import arabic_frontend as af
    show = lambda t: af.show(af.phonemize(t, [p for p, _ in af.split_phrases(t)], poetry=True))
    assert show("سُدولَهُ").replace("ˈ", "") == "suduːlahuː"        # implied long vowel; rhyme vowel said long
    assert "anwaː" in show("أَنواعِ").replace("ˈ", "")                               # و before alif stays a consonant
    assert show("أَرخى سُدولَهُ ، عَلَيَّ").split("،")[0].strip().endswith("hu")  # inside the verse: as written


def test_prophet_mentions_withhold_the_painting():
    for t in ["وَفَمُ الزَمانِ تَبَسُّمٌ وَثَناءُ ... بِمُحَمَّدٍ", "يا رَسولَ اللَهِ", "صَلّى عَلَيكَ اللَهُ يا خَيرَ الأَنامِ",
              "وللنبيِّ محبةٌ في القلبِ", "فالمصطفى خير الورى", "قصيدة ﷺ"]:
        assert mentions_prophet(t), t
    assert mentions_prophet("أمن تذكر جيران بذي سلم", title="البردة")
    for t in ["وَلَيلٍ كَمَوجِ البَحرِ أَرخى سُدولَهُ", "عمر المختار أسد الصحراء", "فتى نبيه ذكي", "محمديات"]:
        assert not mentions_prophet(t), t


def test_religious_figures_are_recognised():
    from app.matching.engine import depicts_religious_figures as rel
    assert rel({"title": "The Carrying of the Cross"})
    assert rel({"title": "Joseph with Jacob in Egypt"})
    assert rel({"title": "Landscape", "reading": {"scene_en": "The Virgin Mary holds the Christ Child."}})
    assert not rel({"title": "Christopher Columbus Before the Council of Salamanca"})
    assert not rel({"title": "Prayer in the Mosque"})
    assert not rel({"title": "The Starry Night", "reading": {"scene_en": "A village church under a swirling sky."}})


def test_voices_expire_and_need_their_token(tmp_path, monkeypatch):
    import time

    from app import voices
    from app.config import get_settings

    monkeypatch.setattr(get_settings(), "data_dir", tmp_path)
    saved = voices.save(b"\x00encrypted", "1.2.3.4")
    assert voices.path_for(saved["id"])[0].read_bytes() == b"\x00encrypted"
    assert not voices.delete(saved["id"], "wrong-token")
    assert voices.delete(saved["id"], saved["delete_token"])
    assert voices.path_for(saved["id"]) is None

    old = voices.save(b"x", "1.2.3.4")
    monkeypatch.setattr(time, "time", lambda: old["expires"] + 1)
    assert voices.sweep() == 1
    assert voices.path_for(old["id"]) is None
    assert voices.path_for("../../etc/passwd") is None


def test_image_sources_are_capped_and_small_ones_kept():
    import io
    from PIL import Image
    from app.images import SOURCE_MAX, _shrink

    def jpeg(w, h):
        out = io.BytesIO()
        Image.new("RGB", (w, h), (120, 80, 40)).save(out, "JPEG")
        return out.getvalue()
    small = jpeg(960, 700)
    assert _shrink(small, SOURCE_MAX) is small                     # already fine: the same bytes
    big = Image.open(io.BytesIO(_shrink(jpeg(5000, 3000), SOURCE_MAX)))
    assert max(big.size) == SOURCE_MAX and big.format == "JPEG"


def test_mood_contradiction_steps_back_a_feast_for_an_elegy():
    from app.matching.scoring import agreement, contradiction
    feast = {"reading": {"mood": ["بهجة", "احتفالي"], "emotions": ["فرح", "سرور"], "themes": ["الفرح"]}}
    funeral = {"reading": {"mood": ["جنائزي", "كئيب"], "emotions": ["حزن عميق"], "themes": ["الرثاء", "الموت"]}}
    battle = {"reading": {"mood": ["ملحمي"], "emotions": ["كبرياء"], "themes": ["الحرب", "الفروسية"]}}
    paintings = [feast, funeral, battle]
    elegy = {"mood": ["حزين"], "emotions": ["فقد", "أسى"], "themes": ["رثاء"]}
    ghazal = {"mood": ["رقيق"], "emotions": ["شوق", "حب"], "themes": ["غزل"]}
    c = contradiction(elegy, paintings)
    assert c[0] > 0.5 and c[1] == 0 and c[2] == 0
    assert contradiction(ghazal, paintings)[2] > 0.5
    assert agreement(elegy, paintings)[1] > agreement(elegy, paintings)[0]
    assert not contradiction(None, paintings).any()


def test_horse_gate_follows_the_opening_not_one_battle_verse():
    # «أراك عصي الدمع» (library poem 17832): a love poem that boasts of spears in its second half
    from app.matching.engine import horses_welcome
    love = "\n".join(["أراك عصي الدمع شيمتك الصبر ... أما للهوى نهي عليك ولا أمر"] * 9)
    battle = "\nوإني لجرار لكل كتيبة ... معودة أن لا يخل بها النصر"
    assert not horses_welcome(love + battle, {"themes": ["غزل", "فخر", "حنين"]})
    assert horses_welcome(love + battle, {"themes": ["الفروسية", "فخر"]})
    assert horses_welcome(battle.strip() + "\n" + love, None)
    assert not horses_welcome(love, {"themes": ["الحرب"]})


# -- more paintings: curation before any model call, validation after ------------------------------
def _work(**kw):
    base = {"id": "met-1", "src": "met", "title": "Landscape with a River", "artist": "A Painter", "image": "http://x/y.jpg",
            "tags": [], "desc": "", "klass": "Paintings", "medium": "Oil on canvas", "department": "European Paintings"}
    return {**base, **kw}


def test_curation_leaves_out_what_the_site_hides():
    from app.art.curate import excluded
    assert excluded(_work()) is None
    assert excluded(_work(title="Folio from a Shahnama", tags=["Prophets"])) == "religious or sacred figures"
    assert excluded(_work(title="The Mi'raj of the Prophet on Buraq")) == "religious or sacred figures"
    assert excluded(_work(title="Krishna and Radha in a Grove")) == "religious or sacred figures"
    assert excluded(_work(title="Bathers by a Stream")) == "nudity-prone subject"
    assert excluded(_work(title="Evening", tags=["Female Nudes"])) == "nudity-prone subject"
    assert excluded(_work(title="Page of Calligraphy")) == "not a painting"
    assert excluded(_work(title="The Beheading of a Rebel")) == "violence"
    assert excluded(_work(title="Composition", year=1955)) == "after 1930"


def test_curation_worlds_quotas_and_duplicates():
    from app.art.curate import curate, work_key, world
    assert world(_work(title="An Arab Caravan at an Oasis")) == "desert"
    assert world(_work(title="Ruins of a Temple by Moonlight")) == "ruins"
    assert world(_work(title="Laila and Majnun", department="Islamic Art", medium="Opaque watercolor on paper")) == "miniature"
    assert world(_work(src="wd", title="Untitled", why=["orientalist"])) == "desert"
    assert work_key({"title": "The Harvesters", "artist": "Pieter Bruegel the Elder"}) == \
        work_key({"title": "Harvesters", "artist": "Pieter Bruegel"})
    existing = [{"id": "wd-Q1", "title": "The Harvesters", "artist": "Pieter Bruegel the Elder"}]
    pool = [_work(id="met-2", title="Harvesters", artist="Pieter Bruegel")] + \
           [_work(id=f"met-{i}", title=f"Moonlit Night {i}", artist="One Painter") for i in range(10, 50)]
    chosen, report = curate(pool, existing, target=100)
    assert report["excluded"]["already in the index"] == 1
    assert len(chosen) == 20 and report["top_artists"][0][1] == 20           # the cap per artist
    again, _ = curate(pool, existing, target=100, keep=chosen[:5])
    assert {p["id"] for p in chosen[:5]} <= {p["id"] for p in again} and len(again) == 20      # an earlier choice stays
    assert all(3 <= p["fame"] <= 5 for p in chosen)


def test_reading_validation():
    from app.matching.bulk import validate
    good = {"scene_ar": "قافلة تعبر الصحراء عند الغروب في صمت مهيب", "scene_en": "A caravan crosses the desert at dusk.",
            "mood": ["سكون"], "emotions": ["حنين"], "themes": ["الصحراء"], "symbols": ["الجمل"], "colors": ["ذهبي"],
            "time": "غروب", "season": "غير محدد", "family_friendly": True,
            "verses_ar": ["شطر أول", "شطر ثان"], "motifs_ar": ["الرحيل والظعائن"], "poem_types_ar": ["قصيدة حنين"]}
    assert validate(good) is None
    assert validate({**good, "family_friendly": "true"}) == "family_friendly not a boolean"
    assert validate({**good, "themes": []}) == "themes missing"
    assert validate({**good, "scene_en": ""}) == "scene_en missing"
    assert validate([good]) == "not an object"


def test_religious_rule_reads_museum_tags():
    from app.matching.engine import depicts_religious_figures
    assert depicts_religious_figures({"title": "Folio from a manuscript", "tags": ["Saints", "Men"]})
    assert depicts_religious_figures({"title": "The Ascension of the Prophet Muhammad"})
    assert not depicts_religious_figures({"title": "A Caravan Resting", "tags": ["Camels", "Deserts"]})
