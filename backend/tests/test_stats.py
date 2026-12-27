"""The keeper's page (stats/stats.py): who counts as a visitor, and what a line of the log means."""
import importlib.util
import json
from pathlib import Path

import pytest

SAFARI = "Mozilla/5.0 (iPhone; CPU iPhone OS 18_7 like Mac OS X) AppleWebKit/605.1.15 Version/26.0 Mobile/15E148 Safari/604.1"
CHROME = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/{} Safari/537.36"


@pytest.fixture
def stats():
    spec = importlib.util.spec_from_file_location("site_stats", Path(__file__).resolve().parents[2] / "stats" / "stats.py")
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


def visit(m, who, ua, *lines, start=0):
    for i, line in enumerate(lines):
        method, path, status = (*line.split(), 200)[:3]
        t = f"2026-12-24T10:{(start + i) // 60:02d}:{(start + i) % 60:02d}+00:00"
        m.take(json.dumps({"t": t, "ip": who, "m": method, "p": path, "s": int(status), "r": "", "u": ua}))


def test_only_people_who_ran_the_page_are_visitors(stats):
    page = ("GET /", "GET /api/status", "GET /api/eras")
    visit(stats, "a", SAFARI, *page)                                        # opened it and left: still a visitor
    visit(stats, "b", SAFARI, "GET /")                                      # a preview: the page never ran
    visit(stats, "c", CHROME.format("117.0.5938.132"), *page)               # a scanner's Chrome
    visit(stats, "d", CHROME.format("158.0.0.0"), *page)                    # a real one
    visit(stats, "e", CHROME.format("139.0.0.0"), "GET /api/samples")       # an API call without the page
    visit(stats, "f", CHROME.format("124.0.0.0"), "GET /", "GET /api/ai/config 404", "GET /api/match 405")
    assert stats.day_summary(stats.events)["visitors"] == 2


def test_gifts_and_abandoned_waits(stats):
    visit(stats, "sender", SAFARI, "GET /", "POST /api/match", "POST /api/did/gift-open 204", "POST /api/did/gift-sent 204",
          "GET /api/paintings/met-1")                                       # looked at it before sending
    visit(stats, "friend", SAFARI, "GET /", "GET /api/paintings/met-1")
    visit(stats, "reader", SAFARI, "GET /ihdaat/x", "GET /api/wall/x", "GET /api/paintings/met-2")
    visit(stats, "left", SAFARI, "GET /", "GET /api/poems/random", "POST /api/match 499")
    d = stats.day_summary(stats.events)
    assert (d["gift_open"], d["gifted"], d["letters"], d["picked"], d["visitors"]) == (1, 1, 1, 1, 4)


def test_a_short_gift_counts_for_whoever_did_not_write_it(stats):
    visit(stats, "sender", SAFARI, "GET /", "POST /api/match", "PUT /api/letters/abc 204", "GET /api/letters/abc", "GET /api/paintings/met-1")
    visit(stats, "friend", SAFARI, "GET /", "GET /api/letters/abc", "GET /api/paintings/met-1", "POST /api/match")   # then tried the site
    visit(stats, "typo", SAFARI, "GET /", "GET /api/letters/zzz 404")
    d = stats.day_summary(stats.events)
    assert (d["letters"], d["visitors"]) == (1, 3)
