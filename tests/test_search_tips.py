"""The three words offered under the search box.

They are picked at build time and checked against the real feed, because a
suggestion that opens an empty page is worse than no suggestion: "yoga", "vin",
"kizomba", "pilates" and "surf" all read like fine suggestions for Nice and all
return nothing.
"""
from datetime import date

from niceevents.site import _TIP_MIN_SOON, _TIP_MIN_TOTAL, _tip_fold, search_tips


def _evs(title, n, start="2027-01-10", **kw):
    out = []
    for i in range(n):
        e = {"title": f"{title} {i}", "town": "Nice", "start": start,
             "category": "concert", "tags": ["concert"]}
        e.update(kw)
        out.append(e)
    return out


TODAY = date(2026, 12, 30)


def test_a_word_below_the_floor_is_not_offered():
    # One tango night is not a reason to tell everyone to search tango.
    assert search_tips(_evs("Milonga tango", _TIP_MIN_TOTAL - 1), TODAY) == []


def test_a_word_that_clears_both_floors_is_offered():
    assert search_tips(_evs("Milonga tango", _TIP_MIN_TOTAL), TODAY) == ["tango"]


def test_plenty_but_all_of_them_far_away_is_not_offered():
    # The second floor: 40 tango nights that all start in August are no use to
    # someone reading the page in December.
    far = _evs("Milonga tango", _TIP_MIN_TOTAL + 20, start="2027-08-01")
    assert search_tips(far, TODAY) == []


def test_the_family_falls_through_to_its_next_word():
    # tango is the first word of its family, milonga the second.
    feed = _evs("Milonga de la Buena Onda", _TIP_MIN_TOTAL)
    assert search_tips(feed, TODAY) == ["milonga"]


def test_accents_do_not_have_to_match():
    # The listings say "Bibliothèque"; the floor must still see them, and the
    # word is offered with its accents on.
    feed = _evs("Lecture", _TIP_MIN_TOTAL, venue="Bibliotheque Louis Nucera")
    assert search_tips(feed, TODAY) == ["bibliothèque"]


def test_the_month_word_changes_with_the_date():
    feed = (_evs("Marché de Noël", _TIP_MIN_TOTAL, start="2027-01-02")
            + _evs("Grande brocante", _TIP_MIN_TOTAL + 5, start="2027-02-20"))
    assert "noël" in search_tips(feed, date(2026, 12, 30))
    # By late February the Christmas markets are over and gone from the feed's
    # next thirty days, and the brocantes have taken their place.
    assert "noël" not in search_tips(feed, date(2027, 2, 10))
    assert "brocante" in search_tips(feed, date(2027, 2, 10))


def test_an_empty_feed_offers_nothing_rather_than_raising():
    assert search_tips([], TODAY) == []


def test_an_online_listing_does_not_count_towards_the_floor():
    feed = _evs("Milonga tango", _TIP_MIN_TOTAL, online=True)
    assert search_tips(feed, TODAY) == []


def test_a_finished_listing_does_not_count_towards_the_floor():
    feed = _evs("Milonga tango", _TIP_MIN_TOTAL, start="2026-01-01")
    assert search_tips(feed, TODAY) == []


def test_the_floor_counts_whole_words_only():
    """A strict lower bound on what the page will return.

    The page matches an ordinary word on its START and a word that names a kind
    only whole-word, so counting " word " can only ever understate what a
    visitor will see. Counting the prefix instead let the floor promise
    listings the page would not show: "cinéma" was admitted partly on the
    strength of a note saying "cinématographique", which the page does not
    match.
    """
    feed = _evs("Projection cinématographique", _TIP_MIN_TOTAL + 10)
    assert "cinéma" not in search_tips(feed, TODAY)


def test_tags_present_but_empty_is_not_replaced_by_the_category():
    """The page writes `e.tags || [e.category]`, which keeps an empty list
    empty. `e.get("tags") or [...]` did not, so the two counted different
    things for any listing whose tags had been emptied."""
    feed = _evs("Soirée", _TIP_MIN_TOTAL, tags=[], category="marche")
    # "brocante" is nowhere in the titles, and the empty tag list must not let
    # the Brocantes & fêtes label stand in for it.
    assert "brocante" not in search_tips(feed, TODAY)


def test_tip_fold_strips_accents_and_case():
    assert _tip_fold("Bibliothèque") == _tip_fold("BIBLIOTHEQUE")
    assert _tip_fold("Noël") == _tip_fold("noel")


def test_at_most_one_word_per_family():
    """Three families, so at most three words — the line reads "Try a, b or c"
    and a fourth would not fit on a phone."""
    feed = (_evs("Milonga tango", 40) + _evs("Soirée swing", 40)
            + _evs("Lecture", 40, venue="Bibliothèque Louis Nucéra")
            + _evs("Visite musée", 40, venue="Musée Matisse"))
    assert len(search_tips(feed, TODAY)) <= 3
