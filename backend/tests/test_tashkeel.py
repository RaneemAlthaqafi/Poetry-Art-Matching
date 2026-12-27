import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.tts import tashkeel  # noqa: E402
from app.tts.tiny_voca_ar import arabic_frontend as af  # noqa: E402


def say(text):
    return af.show(af.phonemize(text, [p for p, _ in af.split_phrases(text)], poetry=True)).replace("ˈ", "").replace("?", "")


@pytest.mark.parametrize("text, phones", [
    ("أَنا الَّذي", "ʔana llaðiː"),                     # one written l, two said
    ("فَوقَ الَّذينَ", "fawqɑ llaðiːnaː"),
    ("وَالِدي قالَ", "waːlidiː qɑːlaː"),                 # not an article
    ("بالي وَبالُ", "baːliː wabaːluː"),
    ("يا بابُ", "jaː baːbuː"),
    ("اِلتَقَينا", "ʔiltɑqɑjnaː"),
    ("الشَمسُ وَالقَمَرُ", "ʔaʃʃamsu walqɑmaruː"),
    ("وَبِالشَمسِ لِلشَمسِ", "wabiʃʃamsi liʃʃamsiː"),
    ("لِلَّيلِ لِلَيلى", "lillajli lilajlaː"),
    ("وَاِرحَل فَاستَمَعَ", "warħal fastamaʕaː"),        # hamzat al-wasl is silent after a proclitic
    ("بِاِسمِها باسْمِها بالقَلَمِ", "bismihaː bismihaː bilqɑlamiː"),
    ("وَاتَّقى", "wattɑqɑː"),
    ("بِالاِنتِقامِ", "bilintiqɑːmiː"),
    ("وَادٍ بانْ", "waːdin baːn"),                      # a real long vowel stays
    ("ذُلّاً وَعُلىً بِهِ", "ðullan waʕulan bihiː"),        # tanween written on the alif
    ("إِنَّ اللَهَ وَاللَهُ بِاللَهِ", "ʔinna llˤɑːha wallˤɑːhu billaːhiː"),
    ("تَاللَهِ لِلَّهِ لِلهَمِّ", "tallˤɑːhi lillaːhi lilhammiː"),
    ("لَكِنَّ لَكُنّا", "laːkinna lakunnaː"),
    ("وَهَذا كَذَلِكَ", "wahaːðaː kaðaːlikaː"),
    ("يَأكُلُ رَأسي", "jaʔkulu rɑʔsiː"),                # a bare hamza has no vowel
    ("عَمرٌو طه", "ʕamrun tˤɑːhaː"),
    ("قَهوَة", "qɑhwah"),
    ("في الّشَمسِ", "fi ʃʃamsiː"),                       # the shadda typed one letter early
    ("النُوْرُ فِيْ", "ʔannuːru fiː"),                    # a sukun on a long vowel
])
def test_every_written_mark_reaches_the_voice(text, phones):
    assert say(text) == phones


MUALLAQA = [["قِفا نَبكِ مِن ذِكرى حَبيبٍ وَمَنزِلِ", "بِسِقطِ اللِوى بَينَ الدَخولِ فَحَومَلِ"],        # library poem 12231
            ["فَتوضِحَ فَالمِقراةِ لَم يَعفُ رَسمُه", "لِما نَسَجَتها مِن جَنوبٍ وَشَمأَلِ"],
            ["وَلَيلٍ كَمَوجِ البَحرِ أَرخى سُدولَهُ", "عَلَيَّ بِأَنواعِ الهُمومِ لِيَبتَلي"]]


def test_restoring_keeps_the_letters_and_the_written_marks():
    first, last = MUALLAQA[0], MUALLAQA[2]
    half_bare = [" ".join(w if i % 2 else af.strip_marks(w) for i, w in enumerate(h.split())) for h in first]
    verses = [half_bare, last, ["(ٱلليل)، ٣ مـرات!", ""], ["..."], []]
    done = tashkeel.restore(verses)
    assert [[af.strip_marks(h) for h in v] for v in done] == [[af.strip_marks(h) for h in v] for v in verses]
    for before, after in zip(verses, done):
        for h, g in zip(before, after):
            for (_, _, written), (_, _, now) in zip(tashkeel.read(h), tashkeel.read(g)):
                assert now == written or not written or written == {af.SHADDA}
    assert all(any(c in af.MARKS for c in w) for w in done[0][0].split() if len(w) > 2)


def test_careful_spelling_is_left_as_it_is():
    done = tashkeel.restore(MUALLAQA)
    for before, after in zip(MUALLAQA, done):
        for h, g in zip(before, after):
            say = lambda t: [x.p for x in af.phonemize(t, [t], poetry=True).phones]
            assert say(h) == say(g)


def test_the_verses_of_a_poem_agree_on_the_rhyme():
    poem = MUALLAQA[:2] + [[af.strip_marks(h) for h in MUALLAQA[0]]]
    assert tashkeel.restore(poem)[2][1].endswith("ل" + af.KASRA)


def test_a_very_long_line_is_vowelled_too():
    half = "قفا نبك من ذكرى حبيب ومنزل " * 30
    [[out]] = tashkeel.restore([[half]])
    assert "".join(c for c in out if c not in af.MARKS) == half and sum(c in af.MARKS for c in out) > len(half) / 3


def test_marks_stay_on_letters_the_model_does_not_know():
    [[out]] = tashkeel.restore([["گُلِ پَرِی"]])
    assert out.startswith("گُلِ") and "پَرِ" in out
