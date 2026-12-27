import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.tts.joining import rejoin  # noqa: E402


@pytest.mark.parametrize("a, b, word", [
    ("را", "ئع", "رائع"), ("الزَما", "نُ", "الزَمانُ"), ("ال", "دُنيا", "الدُنيا"), ("عَلَي", "ها", "عَلَيها"),
    ("فالنُفو", "سُ", "فالنُفوسُ"), ("الحُبْ", "بُ", "الحُب\u0651\u064f")])
def test_a_cut_word_is_made_whole(a, b, word):
    halves, cut = rejoin([f"قال {a}", f"{b} هنا"])
    assert cut and halves == [f"قال {word}", "هنا"]


@pytest.mark.parametrize("a, b", [("الليل", "والبيداء"), ("ومنزل", "بسقط"), ("تدانينا", "وناب"), ("من", "كان"),
                                  ("في", "دار"), ("قد", "كان"), ("ما", "لي"), ("x", "ئع"), ("كان", "و")])
def test_two_words_stay_two(a, b):
    assert rejoin([f"قال {a}", f"{b} هنا"]) == ([f"قال {a}", f"{b} هنا"], False)


def test_free_verse_and_empty_lines():
    assert rejoin(["سطر واحد"]) == (["سطر واحد"], False) and rejoin([]) == ([], False)
