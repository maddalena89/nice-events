"""A line we cut always has its whole text behind it (2 Jan 2027).

The line under a title is at most 150 characters. A text of 156 was cut to 150
with "…" and its last words thrown away, because the whole text only counted as
"more" when it was twelve characters longer; and the iPhone app showed the line
and never asked for the rest. The rule, for the site and for every app:

    a line that WE shortened is never the only copy of the text.

A "…" that stays alone is the organiser's own, or a text the source itself cut
and for which nothing longer is stored.
"""
import re
from pathlib import Path

from niceevents import describe
from niceevents import site as S

ROOT = Path(__file__).resolve().parents[1]

WORDS = ("Le marché aux puces du cours Saleya réunit chaque lundi des antiquaires et des brocanteurs "
         "venus de toute la région avec des meubles anciens des bijoux des livres rares des affiches "
         "des disques et mille objets insolites que les curieux viennent chiner dès le petit matin "
         "sous les platanes entre les façades ocre et les terrasses des cafés").split()


def _text(n: int) -> str:
    """One sentence of exactly n characters, with no full stop to cut at."""
    out = ""
    for w in WORDS * 3:
        if len(out) + len(w) + 2 > n:
            break
        out += (" " if out else "") + w
    return (out + "x" * (n - len(out) - 1) + ".")[:n]


def _run(text: str, **kw):
    e = {"fingerprint": "f1", "title": "Brocante", "source": "nice_fr", "town": "Nice",
         "category": "market", "note": text}
    e.update(kw)
    full = S._clean_notes([e])
    return e, full.get("f1")


def test_every_length_around_the_limit_keeps_its_ending():
    for n in range(120, 261):
        text = _text(n)
        for field in ({"note": text}, {"note": None, "_desc": text}):
            e, full = _run(text, **field)
            line = e.get("note") or ""
            assert len(line) <= 151, (n, line)
            if line.rstrip().endswith("…"):
                assert e.get("more") == 1 and full, f"{n} characters: cut, and nothing behind it"
                assert full.rstrip().endswith(text[-20:].rstrip()), (n, full[-40:])
            else:
                assert text[-20:].rstrip(". ") in (full or line), (n, line)


def test_a_few_characters_more_is_still_more():
    whole = _text(156)
    assert describe.says_more(whole, whole[:149].rstrip() + "…")
    assert not describe.says_more(whole, whole)                     # the same text: nothing to open
    assert not describe.says_more("Suite et fin…", "Suite et fin…")  # their own ellipsis


def test_the_iphone_app_asks_for_the_same_files_the_build_writes():
    src = (ROOT / "ios/WhatsOnNice/Descriptions.swift").read_text()
    assert f"static let shards = {S.DESC_SHARDS}" in src
    assert 'URL(string: "https://whatsonnice.com/d/")' in src
    assert "unicodeScalars" in src or "utf16" in src


def test_the_iphone_event_page_shows_the_whole_text():
    page = (ROOT / "ios/WhatsOnNice/EventDetail.swift").read_text()
    assert "Descriptions.shared.text(for: event)" in page
    model = (ROOT / "ios/Shared/Models.swift").read_text()
    assert re.search(r"var more: Int\?", model)
