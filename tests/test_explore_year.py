"""An exhibition open now must not be filed under next year."""
from datetime import date

import niceevents.scrapers.explore_nca as x


def _ev(monkeypatch, block):
    s = x.ExploreNCA.__new__(x.ExploreNCA)
    return s._event("Show", "/en/event/show/", block, date(2026, 12, 24))


def test_first_date_borrows_the_year_of_the_last(monkeypatch):
    e = _ev(monkeypatch, "18 November 31 December 2026 Show Nice")
    assert (e.start, e.end) == (date(2026, 11, 18), date(2026, 12, 31))


def test_a_run_across_new_year(monkeypatch):
    e = _ev(monkeypatch, "18 November 3 January 2027 Show Nice")
    assert (e.start, e.end) == (date(2026, 11, 18), date(2027, 1, 3))
