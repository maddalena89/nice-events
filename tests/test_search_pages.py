"""The pages for a month, a venue, children and English speakers, and the parts
of every landing page that only a search engine sees.

Quiet failures again: a venue page that changes address, a cancelled concert
listed as if it were on, an event in Monaco described as in France. All of them
render perfectly.
"""
import html as htmllib
import json
import re
from datetime import date, timedelta
from pathlib import Path

from niceevents import db, landing, schema, site

BASE = "https://whatsonnice.com"
TPL = Path(__file__).resolve().parent.parent / "templates"
TODAY = date.today()


def _in(days):
    return (TODAY + timedelta(days=days)).isoformat()


def _ev(i=0, **kw):
    d = {"title": f"Event {i}", "start": _in(3), "town": "Nice", "venue": "Théâtre Francis-Gag",
         "venueKey": "francisgag|Nice", "category": "scene", "slug": f"e{i}", "time": "20:30"}
    d.update(kw)
    return d


VENUES = [{"key": "francisgag|Nice", "name": "Théâtre Francis-Gag", "town": "Nice", "sort": "t"}]


def _render(tmp_path, events, **pages):
    towns, cats = landing.collect(events)
    written = landing.render_all(TPL, towns, cats, BASE, "2 January 2027",
                                 f"{BASE}/og.png", tmp_path, **pages)
    return written, lambda path: htmllib.unescape(
        (tmp_path / path.strip("/") / "index.html").read_text(encoding="utf-8"))


def _lds(html):
    return [json.loads(b) for b in
            re.findall(r'<script type="application/ld\+json">(.*?)</script>', html, re.S)]


# --- venues ----------------------------------------------------------------

def test_a_venue_earns_a_page_and_keeps_its_address():
    evs = [_ev(i) for i in range(landing.MIN_VENUE_EVENTS)]
    page, = landing.collect_venues(evs, VENUES)
    assert page["path"] == "/venues/theatre-francis-gag/" and not page["thin"]

    # Nothing on, and its name spelled another way: same address, still served.
    known = {"theatre-francis-gag": {"key": "francisgag|Nice", "name": "Théâtre Francis-Gag", "town": "Nice"}}
    page, = landing.collect_venues([], [], known)
    assert page["path"] == "/venues/theatre-francis-gag/" and page["thin"]
    better = [{**VENUES[0], "name": "Théâtre municipal Francis-Gag"}]
    page, = landing.collect_venues(evs, better, known)
    assert page["path"] == "/venues/theatre-francis-gag/"
    assert page["name"] == "Théâtre municipal Francis-Gag"


def test_a_few_events_do_not_make_a_venue_page():
    assert landing.collect_venues([_ev(i) for i in range(landing.MIN_VENUE_EVENTS - 1)], VENUES) == []


def test_two_venues_with_one_name_get_two_addresses():
    both = VENUES + [{"key": "francisgag|Cannes", "name": "Théâtre Francis-Gag", "town": "Cannes", "sort": "t"}]
    evs = [_ev(i) for i in range(7)] + [_ev(i + 10, town="Cannes", venueKey="francisgag|Cannes") for i in range(6)]
    assert [p["path"] for p in landing.collect_venues(evs, both)] == [
        "/venues/theatre-francis-gag/", "/venues/theatre-francis-gag-cannes/"]


def test_the_database_remembers_venue_pages(tmp_path):
    with db.connect(str(tmp_path / "t.db")) as conn:
        pages = landing.collect_venues([_ev(i) for i in range(6)], VENUES)
        db.remember_venue_pages(conn, pages)
        db.remember_venue_pages(conn, pages)                 # twice is the same as once
        assert db.known_venue_pages(conn) == {
            "theatre-francis-gag": {"key": "francisgag|Nice", "name": "Théâtre Francis-Gag", "town": "Nice"}}


def test_a_play_on_set_nights_sits_under_its_next_one():
    play = _ev(start=_in(-20), end=_in(30), dates=[_in(-20), _in(5), _in(30)],
               showtimes={_in(5): ["19:00"]})
    row = landing._next_showing(play, TODAY)
    assert row["start"] == _in(5) and row["time"] == "19:00" and row["runs"].startswith("2 dates")
    assert landing._next_showing({**play, "dates": [_in(-20)]}, TODAY) is None


def test_venue_page_says_it_is_not_the_venue(tmp_path):
    evs = [_ev(i, address="4 rue Saint-Joseph", lat=43.69, lon=7.27) for i in range(6)]
    written, page = _render(tmp_path, evs, venue_pages=landing.collect_venues(evs, VENUES))
    html = page("/venues/theatre-francis-gag/")
    assert "not the venue's own site" in html
    place = next(d for d in _lds(html) if d["@type"] == "EventVenue")
    assert place["address"]["streetAddress"] == "4 rue Saint-Joseph"
    assert place["geo"]["latitude"] == 43.69
    assert "/venues/theatre-francis-gag/" in written and "/venues/" in written
    assert 'href="/venues/theatre-francis-gag/"' in page("/venues/")
    # ...and the town page's rows lead there.
    assert '<a href="/venues/theatre-francis-gag/">' in page("/in/nice/")


# --- months ----------------------------------------------------------------

def test_twelve_months_always_and_the_address_has_no_year():
    pages = landing.collect_months([], today=date(2027, 1, 2))
    assert [p["path"] for p in pages][:3] == ["/agenda/janvier/", "/agenda/fevrier/", "/agenda/mars/"]
    assert len({p["path"] for p in pages}) == 12 and all(p["thin"] for p in pages)
    assert {p["year"] for p in pages} == {2027}
    later = landing.collect_months([], today=date(2027, 2, 1))
    assert later[-1]["path"] == "/agenda/janvier/" and later[-1]["year"] == 2028


def test_a_month_holds_that_month():
    evs = [_ev(1, start="2027-01-31"), _ev(2, start="2027-02-01"), _ev(3, start="2027-02-28"),
           _ev(4, start="2027-03-01"), _ev(5, start="2026-12-01", end="2027-02-10", category="expo"),
           _ev(6, start="2027-02-05", online=True), _ev(7, start="2027-02-05", cancelled=True)]
    feb = landing.collect_months(evs, today=date(2027, 1, 2))[1]
    assert sorted(e["slug"] for e in feb["events"]) == ["e2", "e3", "e5"]
    assert feb["thin"], "two new things and an old exhibition are not a full month"


def test_a_month_opens_with_its_first_day_not_with_old_exhibitions(tmp_path):
    first = (TODAY.replace(day=1) + timedelta(days=32)).replace(day=1)
    evs = [_ev(1, start=first.isoformat()), _ev(2, start=_in(-60), end=_in(200), category="expo", title="Old one")]
    month = landing.collect_months(evs)[1]
    _, page = _render(tmp_path, evs, month_pages=[month])
    html = page(month["path"])
    assert html.index(">Event 1<") < html.index("Already running") < html.index(">Old one<")


# --- who it is for ---------------------------------------------------------

def test_children_and_english_pages():
    evs = [_ev(i, aud=["family"]) for i in range(6)] + [_ev(9, aud=["english"], online=True)]
    fam = {p["key"]: p for p in landing.collect_audiences(evs)}
    assert fam["family"]["path"] == "/en-famille/" and not fam["family"]["thin"]
    assert fam["english"]["thin"], "an online meetup is not something on in Nice"


# --- every page ------------------------------------------------------------

def test_titles_and_descriptions_fit_a_search_result():
    longest = "Saint-Étienne-de-Tinée"
    for p in landing.collect([_ev(i, town=longest) for i in range(8)])[0]:
        copy = landing._copy_for(p, 1)
        assert len(copy["title"]) <= landing.TITLE_MAX
        assert len(copy["description"]) <= landing.DESC_MAX
    for title in landing.CAT_TITLE.values():
        assert len(title) <= landing.TITLE_MAX and "Nice" in title


def test_french_gets_its_preposition_right():
    assert landing.fr_at("Le Cannet") == "au Cannet"
    assert landing.fr_at("Les Adrets") == "aux Adrets"
    assert landing.fr_at("La Gaude") == "à La Gaude"
    assert landing.fr_at("Levens") == "à Levens"


def test_a_description_names_what_is_really_on():
    evs = [_ev(i, town="Auron", category="sport") for i in range(5)] + [_ev(9, town="Auron", category="marche")]
    page, = landing.collect(evs)[0]
    assert "sport and fêtes" in landing._copy_for(page, 1)["description"]


def test_a_cancelled_event_says_so(tmp_path):
    """The town pages listed cancelled events like any other."""
    _, page = _render(tmp_path, [_ev(i, cancelled=(i == 0)) for i in range(6)])
    assert page("/in/nice/").count("Cancelled</span><s>") == 1


def test_rows_know_when_they_are_over(tmp_path):
    evs = [_ev(i) for i in range(5)] + [_ev(8, start=_in(-4), end=_in(9), category="expo")]
    _, page = _render(tmp_path, evs)
    html = page("/in/nice/")
    assert html.count(f'data-end="{_in(3)}"') == 5 and html.count(f'data-end="{_in(9)}"') == 1


def test_breadcrumbs(tmp_path):
    _, page = _render(tmp_path, [_ev(i) for i in range(6)])
    trail = next(d for d in _lds(page("/in/nice/")) if d["@type"] == "BreadcrumbList")
    assert [x["item"] for x in trail["itemListElement"]] == [f"{BASE}/", f"{BASE}/in/nice/"]


def test_a_town_outside_the_06_does_not_keep_a_page():
    towns, _ = landing.collect([_ev(i) for i in range(6)], {"torino": "Torino", "menton": "Menton"})
    assert [p["name"] for p in towns] == ["Nice", "Menton"]


# --- the one description of an event ----------------------------------------

def test_monaco_is_not_in_france():
    ld = schema.event_ld({"title": "x", "start": "2027-02-01", "town": "Monaco", "venue": "y"}, BASE)
    assert ld["location"]["address"] == {
        "@type": "PostalAddress", "addressLocality": "Monaco", "addressCountry": "MC"}


def test_home_and_landing_pages_describe_an_event_the_same_way():
    assert site._event_ld is landing._event_ld is schema.event_ld


def test_a_show_on_set_nights_claims_no_unbroken_run():
    ld = schema.event_ld({"title": "x", "start": "2027-01-02", "end": "2027-02-13", "town": "Nice",
                          "dates": ["2027-01-02", "2027-02-13"]}, BASE, today=date(2027, 1, 10))
    assert ld["startDate"] == "2027-02-13" and "endDate" not in ld


# --- the sitemap ------------------------------------------------------------

def test_only_pages_that_change_say_they_changed():
    xml = site._sitemap(BASE, date(2027, 1, 2), ["/in/nice/", "/add/"])
    assert xml.count("<lastmod>") == 2                       # home and /in/nice/
    assert len(re.findall(r"<url>", xml)) == 4
