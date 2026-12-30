"""Structural checks on the search's kind table, which lives in JavaScript.

Nothing in the repo could see inside templates/index.html.jinja, so the kind
table shipped with four faults that only a reader would catch: "palestre" filed
as both a stadium and a concert hall, so "piscine" returned concert nights at
La Palestre; "clubs" reaching the whole "Clubs & other" category through its
display name; the sport category inherited by "piscine" and "patinoire"; and
"stella" matching inside "plateau de chastellarès".

These are not a substitute for reading the page, but every one of them is a
mistake that was actually made, and each is cheap to check from here.
"""
import re
from pathlib import Path

import pytest

from niceevents.models import DISPLAY_CATEGORIES

TEMPLATE = Path(__file__).resolve().parents[1] / "templates" / "index.html.jinja"


def _kinds() -> dict[str, dict[str, list[str]]]:
    src = TEMPLATE.read_text(encoding="utf-8")
    block = src[src.index("const KINDS = {"):]
    block = block[:block.index("\n};")]
    out: dict[str, dict[str, list[str]]] = {}
    for key, body in re.findall(r"^\s{2}(\w+):\s*\{(.*?)\},\s*$", block, re.S | re.M):
        field = dict(re.findall(r'(\w+):"([^"]*)"', body))
        out[key] = {f: field.get(f, "").split() if f != "venues"
                    else [x for x in field.get(f, "").split("|") if x]
                    for f in ("ask", "name", "tag", "venues")}
    return out


KINDS = _kinds()


def test_the_table_parsed():
    assert len(KINDS) >= 15, "the parser lost the table; the checks below mean nothing"
    assert "bar" in KINDS and "theatre" in KINDS


def test_no_word_asks_for_two_different_kinds():
    """KINDASK is built first-wins and says nothing when a word is claimed
    twice, so the second kind silently stops being reachable by that word."""
    seen: dict[str, str] = {}
    clashes = []
    for kind, c in KINDS.items():
        for word in c["ask"]:
            if word in seen:
                clashes.append(f"{word!r}: {seen[word]} and {kind}")
            seen[word] = kind
    assert not clashes, "a word asks for two kinds: " + "; ".join(clashes)


def test_a_named_venue_is_not_also_another_kinds_type_word():
    """A room may well be two kinds at once — Le 109 is a gallery and a club,
    Le Dix-Huit a theatre and a comedy room — and both say so in `venues`.

    What is wrong is a particular room's name turning up in a different kind's
    `name` list, which is for generic words like "musée" or "stade": that makes
    every venue whose name contains it the wrong kind. "palestre" sat in
    stadium.venues as well as concerthall.name, so asking for a swimming pool
    returned nineteen concert nights at La Palestre.
    """
    named = {f: k for k, c in KINDS.items() for f in c["venues"]}
    clashes = [f"{w!r}: named venue of {named[w]}, type word of {kind}"
               for kind, c in KINDS.items() for w in c["name"]
               if w in named and named[w] != kind]
    assert not clashes, "; ".join(clashes)


def test_every_tag_is_a_real_category_key():
    for kind, c in KINDS.items():
        for tag in c["tag"]:
            assert tag in DISPLAY_CATEGORIES, f"{kind} is tagged {tag!r}, which is not a category"


@pytest.mark.parametrize("word,kind", [("piscine", None), ("patinoire", None),
                                       ("gymnase", None), ("match", None),
                                       ("matches", None), ("stade", "stadium"),
                                       ("sport", "sport")])
def test_a_specific_building_does_not_ask_for_a_whole_category(word, kind):
    """Each of these inherited stadium's tag:"sport" and returned the entire
    Sport category: "piscine" gave 119 listings where the feed held three about
    a pool, and "matches" gave 118 containing the word nowhere at all."""
    asking = [k for k, c in KINDS.items() if word in c["ask"]]
    if kind is None:
        # A pool, a rink and a gym are specific buildings, and a match is a
        # fixture rather than a place: all four are ordinary literal searches.
        assert asking == [], f"{word!r} should not name a kind at all; {asking} claims it"
    else:
        assert asking == [kind], f"{word!r} should name {kind}, not {asking}"
        # ...and only the broad word may carry a whole category with it.
        assert not KINDS[kind]["tag"] or word in ("sport", "sports"), \
            f"{kind} carries a tag, so {word!r} sweeps a whole category"


def test_club_is_not_read_off_a_venue_name():
    """In French a club is as often a sailing, tennis or ski club as a
    nightclub, and reading the name filed the Club Nautique de Nice and a
    tennis tournament at the Tennis Club de Beaulieu under nightlife."""
    assert "club" not in KINDS["club"]["name"]
    assert "clubs" not in KINDS["club"]["name"]


def test_no_genre_words_where_a_kind_of_room_is_meant():
    """These say what is ON, not where: "impro" returned all 72 events at the
    two comedy venues and buried the actual improv nights, and "house" is an
    ordinary English word."""
    genres = {"dj", "techno", "house", "electro", "impro", "standup", "humour",
              "humoriste", "comedie"}
    for kind, c in KINDS.items():
        bad = genres & set(c["ask"])
        assert not bad, f"{kind} asks for the genre word(s) {sorted(bad)}"
