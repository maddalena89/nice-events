"""The list of what each listing is missing (dist/quality.json).

Nothing is hidden from the page for being incomplete: an event with no time is
still an event. This only counts the gaps and names the ones coming up soon,
so there is something to act on.
"""
from datetime import date

from niceevents.quality import gaps, report, summary

TODAY = date(2026, 12, 30)


def _e(**kw):
    d = {"title": "Concert", "start": "2027-01-02", "town": "Nice", "venue": "Opéra",
         "time": "20:00", "url": "https://example.org/x", "price": "12 €", "source": "nice_fr"}
    d.update(kw)
    return d


def test_a_full_listing_has_no_gaps():
    assert gaps(_e()) == []


def test_each_gap_is_named():
    assert gaps(_e(time=None)) == ["time"]
    assert gaps(_e(venue=None)) == ["venue"]
    assert gaps(_e(url=None)) == ["link"]
    assert gaps(_e(price=None)) == ["price"]


def test_free_needs_no_price_and_online_needs_no_venue():
    assert gaps(_e(price=None, free=True)) == []
    assert gaps(_e(venue=None, online=True)) == []


def test_a_run_needs_no_single_start_time():
    assert "time" not in gaps(_e(time=None, end="2027-02-01"))
    assert "time" not in gaps(_e(time=None, hours="10:00-18:00"))
    assert "time" not in gaps(_e(time=None, showtimes={"2027-01-02": ["20:00"]}))


def test_the_report_counts_and_lists_only_what_is_coming_up():
    events = [_e(), _e(title="Soon", time=None), _e(title="Later", time=None, start="2027-06-01"),
              _e(title="No price", price=None)]
    rep = report(events, TODAY)
    assert rep["events"] == 4
    assert rep["missing"] == {"time": 2, "venue": 0, "link": 0, "price": 1}
    # A missing price is counted but is not a reason to chase anybody.
    assert rep["complete"] == 2
    assert [r["title"] for r in rep["soon"]] == ["Soon"]
    assert rep["soon"][0]["missing"] == ["time"]
    assert rep["by_source"]["nice_fr"]["events"] == 4
    assert "2 of 4" in summary(rep)
