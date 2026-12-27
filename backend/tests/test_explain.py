import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.explain import _notes, explain, letters  # noqa: E402

# the opening verse of a mu'allaqa, as the library writes it
VERSE = ["لِخَولَةَ أَطلالٌ بِبُرقَةِ ثَهمَدِ", "تَلوحُ كَباقي الوَشمِ في ظاهِرِ اليَدِ"]


def test_a_note_is_found_whatever_marks_the_copy_carries():
    bare = [re.sub("[\u064b-\u0652]", "", h) for h in VERSE]
    marked, plain = explain([VERSE])["words"], explain([bare])["words"]
    assert marked and marked == plain


def test_a_note_sits_on_its_own_word():
    by_word = {VERSE[n["h"]].split()[n["w"]]: n for n in explain([VERSE])["words"]}
    assert "الأطلال" in by_word["أَطلالٌ"]["head"]
    assert all(n["text"] and n["source"] for n in by_word.values())


def test_verses_are_counted_from_the_start_of_the_poem():
    assert {n["v"] for n in explain([["بيت لا يعرفه الشراح", "ولا شرحوه"], VERSE])["words"]} == {1}


def test_nothing_known_is_nothing_said():
    nothing = {"occasion": None, "words": []}
    assert explain([]) == nothing
    assert explain([["سطر من شعر الزائر"]]) == nothing


def test_loose_punctuation_does_not_move_a_note():
    loose = ["- " + VERSE[0], VERSE[1]]
    pairs = list(zip(explain([VERSE])["words"], explain([loose])["words"], strict=True))
    assert pairs and all(b["w"] - a["w"] == (1 if a["h"] == 0 else 0) for a, b in pairs)


def test_another_division_of_the_verse_never_breaks():
    for n in explain([[" ".join(VERSE)]])["words"]:
        assert n["h"] == 0


def test_the_data_is_whole():
    notes = _notes()
    n_src = len(notes["sources"])
    for key, items in notes["verses"].items():
        assert key == letters(key) and 1 <= len(items) <= 4
        for h, w, n, word, head, text, s, vol, page in items:
            assert h in (0, 1) and w >= 0 and n >= 1 and word == letters(word) and head.strip() and text.strip() and 0 <= s < n_src
            assert not re.search(r"[<>\[\]{}]", head + text)
    for key, (text, s, poet) in notes["occasions"].items():
        assert key == letters(key) and len(text) < 500 and 0 <= s < n_src and "[" not in text and poet == letters(poet) != ""


def test_an_occasion_is_told_only_of_its_own_poet():
    key, (text, _, poet) = next(iter(_notes()["occasions"].items()))
    assert explain([[key]], "أبو الطيب " + poet)["occasion"]["text"] == text
    assert explain([[key]], "شاعر آخر")["occasion"] is None


def test_the_endpoint(monkeypatch):
    from fastapi.testclient import TestClient

    from app import main

    class Lib:
        available = True

        def poem(self, i):
            return {"verses": [VERSE], "poet": "طرفة بن العبد"} if i == 1 else None

    monkeypatch.setattr(main, "get_library", lambda: Lib())
    client = TestClient(main.app)
    assert client.get("/api/poems/1/explain").json()["words"]
    assert client.get("/api/poems/2/explain").status_code == 404
