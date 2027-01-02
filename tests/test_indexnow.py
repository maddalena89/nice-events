"""Telling Bing what changed (niceevents/indexnow.py)."""
from datetime import date
from pathlib import Path

from niceevents import indexnow, site

STATIC = Path(__file__).resolve().parent.parent / "static"


class Answer:
    status_code = 202


def _site(tmp_path):
    (tmp_path / "sitemap.xml").write_text(
        site._sitemap("https://whatsonnice.com", date(2027, 1, 2), ["/in/nice/", "/add/"]), encoding="utf-8")
    return str(tmp_path)


def test_the_key_file_is_published():
    assert (STATIC / f"{indexnow.KEY}.txt").read_text().strip() == indexnow.KEY


def test_a_local_build_announces_nothing(tmp_path, monkeypatch):
    monkeypatch.delenv("GITHUB_ACTIONS", raising=False)
    def never(*a, **k): raise AssertionError("called")
    assert "not announced" in indexnow.announce(_site(tmp_path), post=never)


def test_it_announces_the_pages_that_changed(tmp_path, monkeypatch):
    monkeypatch.setenv("GITHUB_ACTIONS", "true")
    sent = {}
    def post(url, **k):
        sent.update(k["json"])
        return Answer()
    assert "2 page(s)" in indexnow.announce(_site(tmp_path), post=post)
    assert sent["urlList"] == ["https://whatsonnice.com/", "https://whatsonnice.com/in/nice/"]
    assert sent["host"] == "whatsonnice.com"


def test_bing_being_down_does_not_stop_a_build(tmp_path, monkeypatch):
    monkeypatch.setenv("GITHUB_ACTIONS", "true")
    def down(*a, **k): raise OSError("no")
    assert "could not reach" in indexnow.announce(_site(tmp_path), post=down)
