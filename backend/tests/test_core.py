import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.llm import _extract_json  # noqa: E402
from app.matching.prompts import reading_to_text  # noqa: E402
from app.poetry.aldiwan import normalize_poem, split_verses  # noqa: E402
from app.tts.recitation import diacritic_ratio  # noqa: E402


def test_split_hemistichs_pairs_lines():
    text = "صدر أول\nعجز أول\n\nصدر ثان\nعجز ثان\n"
    assert split_verses(text, "hemistichs") == [["صدر أول", "عجز أول"], ["صدر ثان", "عجز ثان"]]


def test_split_free_verse_keeps_lines():
    assert split_verses("سطر\n\nسطر آخر", "lines") == [["سطر"], ["سطر آخر"]]


def test_normalize_poem_keeps_attribution():
    p = normalize_poem({"id": 7, "title": "ت", "poet": {"id": 1, "name": "ش"}, "era": {"id": 2, "name": "ع"},
                        "meter": "الطويل", "rhyme": "ل", "display_layout": "hemistichs", "text": "أ\nب",
                        "attribution": {"required": True, "text": "المصدر: الديوان", "url": "https://www.aldiwan.net/poem7.html"}})
    assert p["verses"] == [["أ", "ب"]] and p["attribution"]["url"].endswith("poem7.html")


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


def test_women_poets_known_without_llm():
    from app.poetry.gender import poet_is_woman
    assert poet_is_woman("الخنساء")
    assert poet_is_woman("وَلّادة بنت المستكفي")
    assert poet_is_woman("نازك الملائكة")
    assert poet_is_woman("حفصة بنت الحاج الركونية")
    assert not poet_is_woman("")



def test_poetry_phones_keep_vowels():
    from app.tts.tiny_voca_ar import arabic_frontend as af
    show = lambda t: af.show(af.phonemize(t, [p for p, _ in af.split_phrases(t)], poetry=True))
    assert show("سُدولَهُ").replace("ˈ", "") == "suduːlahuː"        # implied long vowel; rhyme vowel said long
    assert "anwaː" in show("أَنواعِ")                                 # و before alif stays a consonant
    assert show("أَرخى سُدولَهُ ، عَلَيَّ").split("،")[0].strip().endswith("hu")  # inside the verse: as written
