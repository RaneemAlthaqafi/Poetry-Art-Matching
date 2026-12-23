import sys
import time
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app import moderation, wall  # noqa: E402
from app.config import get_settings  # noqa: E402

VERSES = [["أَضحى التَنائي بَديلاً مِن تَدانينا", "وَنابَ عَن طيبِ لُقيانا تَجافينا"]]
WEBM = b"\x1a\x45\xdf\xa3" + b"\x00" * 64


@pytest.fixture
def data(tmp_path, monkeypatch):
    s = get_settings()
    monkeypatch.setattr(s, "data_dir", tmp_path)
    monkeypatch.setattr(s, "wall", True)
    monkeypatch.setattr(s, "wall_posts_per_hour", 1000)
    monkeypatch.setattr(s, "wall_posts_per_day", 1000)
    return tmp_path


def post(client="1.1.1.1", **over):
    body = {"to": "سارة", "from": "أحمد", "message": "لأنها تشبهك", "kind": "poem", "title": "أضحى التنائي",
            "poet": "ابن زيدون", "verses": VERSES, **over}
    return wall.publish(body, client, painting_ok=lambda _id: True)


def test_publish_list_and_open(data):
    out = post(painting="p1", seal="س")
    d = out["dedication"]
    assert d["to"] == "سارة" and d["from"] == "أحمد" and d["painting"] == "p1" and d["voice"] is None
    assert len(d["id"]) == 11 and out["delete_token"]
    for i in range(3):
        post(to=f"ريم {i}")
    page = wall.browse(limit=2)
    assert [x["to"] for x in page["items"]] == ["ريم 2", "ريم 1"] and page["total"] == 4 and page["next"]
    rest = wall.browse(before=page["next"], limit=2)
    assert [x["to"] for x in rest["items"]] == ["ريم 0", "سارة"] and rest["next"] is None
    assert wall.get(d["id"])["verses"] == VERSES
    assert wall.get("nope") is None and wall.get("../../etc/x") is None


def test_search_by_name_forgives_spelling(data):
    post(to="سَارَة")
    post(to="أحمد العلي")
    post(to="@Ra_neem")
    post(to="إبراهيم")
    find = lambda q: [x["to"] for x in wall.browse(q)["items"]]  # noqa: E731
    assert find("ساره") == find("سارة") == find(" سار ") == ["سَارَة"]
    assert find("احمد") == find("أَحمد") == find("العلي احمد") == ["أحمد العلي"]
    assert find("ابراهيم") == ["إبراهيم"]
    assert find("@ra_neem") == find("RA") == find("neem") == ["@Ra_neem"]
    assert find("زيد") == [] and wall.browse("زيد")["total"] == 0
    assert wall.browse("احمد")["total"] == 1


def test_a_library_poem_is_read_from_the_library(data):
    poem = {"id": 7, "title": "قفا نبك", "poet": "امرؤ القيس", "verses": [["ا", "ب"], ["ج", "د"], ["ه", "و"]]}
    d = wall.publish({"to": "ريم", "poem_id": 7, "verse_ids": [2, 0, 99], "verses": [["نص آخر"]], "title": "مزور"},
                     "1.1.1.1", poem=poem)["dedication"]
    assert d["title"] == "قفا نبك" and d["poet"] == "امرؤ القيس" and d["verses"] == [["ه", "و"], ["ا", "ب"]] and d["poem"] == 7


def test_validation(data):
    def refused(**over):
        with pytest.raises(wall.WallError) as e:
            post(**over)
        return e.value.code

    assert refused(to="") == "no_recipient"
    assert refused(to="س") == "bad_name"
    assert refused(to="ريم <script>") == "bad_name"
    assert refused(to="ر" * 41) == "name_long"
    assert refused(verses=[], message="") == "empty"
    assert refused(message="كلمني على 0551234567") == "contact"
    assert refused(message="رقمي ٠٥٥ ١٢٣ ٤٥٦٧") == "contact"
    assert refused(message="زوروا https://example.com") == "contact"
    assert refused(verses=[["راسلني a@b.com"]]) == "contact"
    assert refused(message="يا كلب") == "abusive"
    assert refused(**{"from": "fuck"}) == "abusive"
    long = post(message="م" * 1000, verses=[["ش" * 900]] * 60)["dedication"]
    assert len(long["message"]) == wall.MESSAGE_MAX and long["verse_count"] == wall.VERSES_MAX
    assert len(long["verses"][0][0]) == wall.HEMISTICH_MAX
    assert moderation.contact("سنة 1446 للهجرة") is None and not moderation.abusive("مكر مفر مقبل مدبر معاً كلب بنيك")


def test_no_painting_beside_words_that_mention_the_prophet(data):
    assert post(painting="p1", verses=[["يا رسول الله"]])["dedication"]["painting"] is None
    assert post(painting="p1", message="صلى الله عليه وسلم")["dedication"]["painting"] is None
    assert post(painting="p1", message="إلى صديقي محمد")["dedication"]["painting"] == "p1"   # a friend's name
    assert wall.publish({"to": "ريم", "message": "م", "painting": "p9"}, "1.1.1.1")["dedication"]["painting"] is None  # unknown painting


def test_rate_limit_per_visitor(data, monkeypatch):
    monkeypatch.setattr(get_settings(), "wall_posts_per_hour", 2)
    post("9.9.9.9"), post("9.9.9.9")
    with pytest.raises(wall.WallError) as e:
        post("9.9.9.9")
    assert e.value.status == 429
    post("8.8.8.8")
    assert wall.browse()["total"] == 3
    monkeypatch.setattr(get_settings(), "wall_daily_cap", 3)
    with pytest.raises(wall.WallError) as e:
        post("7.7.7.7")
    assert e.value.code == "wall_full"


def test_reports_hide_and_review_restores(data):
    d = post()["dedication"]
    wall.report(d["id"], "1.1.1.1"), wall.report(d["id"], "1.1.1.1"), wall.report(d["id"], "2.2.2.2")
    assert wall.get(d["id"]) is not None                       # the same reader twice counts once
    wall.report(d["id"], "3.3.3.3")
    assert wall.get(d["id"]) is None and wall.browse()["total"] == 0 and wall.browse("ساره")["items"] == []
    assert [(x["id"], x["reports"]) for x in wall.review("hidden")] == [(d["id"], 3)]
    assert wall.moderate(d["id"], "restore") and wall.get(d["id"])
    for ip in ("4.4.4.4", "5.5.5.5", "6.6.6.6"):
        wall.report(d["id"], ip)
    assert wall.get(d["id"])                                   # reviewed: reports no longer hide it
    assert wall.moderate(d["id"], "remove") and wall.get(d["id"]) is None and not wall.moderate(d["id"], "remove")
    with pytest.raises(wall.WallError):
        wall.report(d["id"], "1.1.1.1")


def test_delete_needs_the_token_and_takes_the_voice(data):
    out = post()
    pid = out["dedication"]["id"]
    assert wall.add_voice(pid, out["delete_token"], WEBM, "audio/webm;codecs=opus")["voice"]["type"] == "audio/webm;codecs=opus"
    path, kind = wall.voice(pid)
    assert path.read_bytes() == WEBM and kind.startswith("audio/webm")
    assert not wall.delete(pid, "wrong") and wall.get(pid)
    assert wall.delete(pid, out["delete_token"])
    assert wall.get(pid) is None and wall.voice(pid) is None and not path.exists() and wall.browse("ساره")["total"] == 0


def test_public_voice_rules_and_expiry(data, monkeypatch):
    out = post(voice_marks=[0, 2.5])
    pid, token = out["dedication"]["id"], out["delete_token"]
    for args, code in [((pid, "wrong", WEBM, "audio/webm"), "not_found"), ((pid, token, b"<html>", "audio/webm"), "bad_voice"),
                       ((pid, token, WEBM, "audio/mp4"), "bad_voice"), ((pid, token, b"", "audio/webm"), "too_large")]:
        with pytest.raises(wall.WallError) as e:
            wall.add_voice(*args)
        assert e.value.code == code
    v = wall.add_voice(pid, token, WEBM, "audio/webm")["voice"]
    assert v["marks"] == [0, 2.5] and v["expires"] > time.time()
    with pytest.raises(wall.WallError) as e:
        wall.add_voice(pid, token, WEBM, "audio/webm")
    assert e.value.code == "voice_set"
    assert wall.browse()["items"][0]["voice"]
    real = time.time
    monkeypatch.setattr(time, "time", lambda: real() + (get_settings().voice_ttl_days + 1) * 86400)
    assert wall.voice(pid) is None and wall.get(pid)["voice"] is None
    assert wall.sweep() == 1 and not (data / "wall" / "voices" / f"{pid}.bin").exists()
    assert wall.get(pid)["to"] == "سارة"                        # the words stay


def test_http_endpoints(data, monkeypatch):
    from fastapi.testclient import TestClient

    from app import main

    monkeypatch.setattr(main, "_painting_shown", lambda _id: True)
    c = TestClient(main.app)
    r = c.post("/api/wall", json={"to": "هند", "from": "", "kind": "own", "verses": [["كلماتي لك"]], "painting": "p1"},
               headers={"X-Real-IP": "10.0.0.1"})
    assert r.status_code == 201 and r.headers["x-robots-tag"].startswith("noindex")
    pid, token = r.json()["dedication"]["id"], r.json()["delete_token"]
    assert c.post("/api/wall", json={"to": "هند", "message": "www.spam.com"}).json()["detail"]["code"] == "contact"
    assert c.post("/api/wall", json={"message": "بلا اسم"}).status_code == 422
    lst = c.get("/api/wall", params={"q": "هند"})
    assert lst.json()["items"][0]["id"] == pid and "noindex" in lst.headers["x-robots-tag"]
    assert c.get(f"/api/wall/{pid}").json()["kind"] == "own"
    assert c.put(f"/api/wall/{pid}/voice", content=WEBM, headers={"Content-Type": "audio/webm", "X-Delete-Token": "no"}).status_code == 404
    assert c.put(f"/api/wall/{pid}/voice", content=WEBM, headers={"Content-Type": "audio/webm", "X-Delete-Token": token}).status_code == 200
    v = c.get(f"/api/wall/{pid}/voice")
    assert v.content == WEBM and v.headers["content-type"] == "audio/webm" and v.headers["x-content-type-options"] == "nosniff"
    assert c.post(f"/api/wall/{pid}/report", headers={"X-Real-IP": "10.0.0.2"}).json() == {"reported": True}

    assert c.get("/api/admin/wall").status_code == 404                                   # closed without ADMIN_TOKEN
    monkeypatch.setattr(main.settings, "admin_token", "s3cret")
    assert c.get("/api/admin/wall", headers={"X-Admin-Token": "wrong"}).status_code == 404
    assert c.post(f"/api/admin/wall/{pid}/hide", headers={"X-Admin-Token": "s3cret"}).json()["ok"]
    assert c.get(f"/api/wall/{pid}").status_code == 404 and c.get(f"/api/wall/{pid}/voice").status_code == 404
    assert [x["id"] for x in c.get("/api/admin/wall", headers={"X-Admin-Token": "s3cret"}).json()] == [pid]
    assert c.post(f"/api/admin/wall/{pid}/restore", headers={"X-Admin-Token": "s3cret"}).status_code == 200

    assert c.delete(f"/api/wall/{pid}", headers={"X-Delete-Token": "wrong"}).status_code == 404
    assert c.delete(f"/api/wall/{pid}", headers={"X-Delete-Token": token}).status_code == 204
    assert c.get(f"/api/wall/{pid}").status_code == 404 and c.get("/api/wall").json()["total"] == 0
    monkeypatch.setattr(main.settings, "wall", False)
    assert c.post("/api/wall", json={"to": "هند", "message": "مرحبا"}).status_code == 403
