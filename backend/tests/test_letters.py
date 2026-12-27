import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app import letters  # noqa: E402
from app.config import get_settings  # noqa: E402

ID, TOKEN = "a" * 22, "t" * 24


@pytest.fixture(autouse=True)
def data(tmp_path, monkeypatch):
    monkeypatch.setattr(get_settings(), "data_dir", tmp_path)
    letters._new.clear()


def test_keep_replace_read_delete():
    letters.save(ID, b"one", TOKEN, "c")
    letters.save(ID, b"two", TOKEN, "c")
    assert letters.read(ID) == b"two"
    assert not letters.delete(ID, "x" * 24) and letters.read(ID) == b"two"
    assert letters.delete(ID, TOKEN) and letters.read(ID) is None


def test_only_its_sender_replaces_it():
    letters.save(ID, b"one", TOKEN, "c")
    with pytest.raises(letters.LetterError) as e:
        letters.save(ID, b"evil", "x" * 24, "c")
    assert e.value.status == 409 and letters.read(ID) == b"one"


@pytest.mark.parametrize("lid,body,token,status", [
    ("../x", b"a", TOKEN, 422), (ID, b"a", "short", 422), (ID, b"", TOKEN, 413), (ID, b"a" * 16385, TOKEN, 413)])
def test_refused(lid, body, token, status):
    with pytest.raises(letters.LetterError) as e:
        letters.save(lid, body, token, "c")
    assert e.value.status == status


def test_limits(monkeypatch):
    monkeypatch.setattr(letters, "NEW_PER_HOUR", 1)
    letters.save(ID, b"a", TOKEN, "c")
    letters.save(ID, b"b", TOKEN, "c")          # a change is not a new letter
    with pytest.raises(letters.LetterError) as e:
        letters.save("b" * 22, b"a", TOKEN, "c")
    assert e.value.status == 429
    monkeypatch.setattr(letters, "STORE_BYTES", 0)
    with pytest.raises(letters.LetterError) as e:
        letters.save("c" * 22, b"a", TOKEN, "d")
    assert e.value.status == 507
