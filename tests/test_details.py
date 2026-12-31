"""Start times read off each event's own page (niceevents/details.py)."""
from datetime import date

import pytest

from niceevents import db, details

ANTHEA = "https://www.anthea-antibes.fr/fr/spectacles/saison-2026-2027/tout-le-theatre/x"


def test_anthea_binds_each_time_to_its_date_and_skips_school_shows():
    html = """<nav>Représentations scolaires</nav><h2>Représentations</h2>
      <li>mardi&nbsp;8&nbsp;décembre&nbsp;2026 à 20h30</li>
      <li>samedi&nbsp;12&nbsp;décembre&nbsp;2026 à 17h</li>
      <li>samedi&nbsp;12&nbsp;décembre&nbsp;2026 à 21h</li>
      <h2>Représentations scolaires</h2><li>jeudi 10 décembre 2026 à 14h30</li>"""
    assert details.extract_times(html, ANTHEA) == {
        "2026-12-08": ["20:30"], "2026-12-12": ["17:00", "21:00"]}


def test_theatres_nice_abbreviated_months():
    html = "<p>Le 21 janv. 2027 à 20:30</p><p>Le 22 févr. 2027 à 15:00</p>"
    assert details.extract_times(html, "https://theatres.nice.fr/evenement/x") == {
        "2027-01-21": ["20:30"], "2027-02-22": ["15:00"]}


def test_json_ld_start_is_local_and_midnight_is_not_a_time():
    ld = '<script type="application/ld+json">{"@type":"%s","startDate":"%s"}</script>'
    u = "https://www.eventbrite.fr/e/x"
    assert details.extract_times(ld % ("MusicEvent", "2026-12-01T09:30:00+01:00"), u) == {"2026-12-01": ["09:30"]}
    assert details.extract_times(ld % ("Event", "2026-12-01T00:00:00+01:00"), u) == {}
    assert details.extract_times(ld % ("Organization", "2026-12-01T09:30:00+01:00"), u) == {}


@pytest.mark.parametrize("line,want", [
    ("Saturday 5 December 2026, from 7.30 pm.", ["19:30"]),
    ("Saturday 5 December 2026 between 10 am and 6 pm.", ["10:00"]),
    ("Saturday 5 December 2026 at noon.", ["12:00"]),
    ("Saturday 5 December 2026, from 7.", None),
])
def test_explore_nice_english_times(line, want):
    got = details.extract_times(f"<p>{line}</p>", "https://www.explorenicecotedazur.com/en/event/x/")
    assert got.get("2026-12-05") == want


def test_a_description_with_several_clock_times_is_a_programme_not_a_start():
    ld = '<script type="application/ld+json">{"@type":"Thing","description":"%s"}</script>'
    u = "https://www.explorenicecotedazur.com/en/event/x/"
    assert details.extract_times(ld % "Carols, starting at 9:30 a.m.!", u) == {"*": ["09:30"]}
    assert details.extract_times(ld % "Parade at 1:30 p.m. then launch at 2 p.m.", u) == {}


def test_apply_never_replaces_and_never_guesses():
    cache = {"u": {"times": {"2026-12-12": ["17:00", "21:00"]}, "venue": "Salle X", "seen_on": "2026-11-30"}}
    has = {"url": "u", "start": "2026-12-12", "time": "18:00", "venue": "Y"}
    gap = {"url": "u", "start": "2026-12-12"}
    other = {"url": "u", "start": "2026-12-13"}
    assert details.apply([has, gap, other], cache) == 1
    assert (has["time"], has["venue"]) == ("18:00", "Y")
    assert (gap["time"], gap["note"], gap["venue"]) == ("17:00", "Also 21:00", "Salle X")
    assert "time" not in other


def test_a_run_gets_a_time_only_when_every_date_agrees():
    def run(times):
        e = {"url": "u", "start": "2026-12-01", "end": "2026-12-03"}
        details.apply([e], {"u": {"times": times, "venue": None, "seen_on": "2026-11-30"}})
        return e.get("time")
    assert run({"2026-12-01": ["20:00"], "2026-12-03": ["20:00"]}) == "20:00"
    assert run({"2026-12-01": ["20:00"], "2026-12-03": ["15:00"]}) is None


class _Reply:
    def __init__(self, url, text):
        self.url, self.text = url, text


class _Web:
    def __init__(self, pages):
        self.pages, self.asked = pages, []

    def get(self, url):
        self.asked.append(url)
        return _Reply(url, self.pages[url]) if url in self.pages else None


def test_each_page_is_read_once_and_a_failure_is_not_remembered(tmp_path):
    ok, down = "https://theatres.nice.fr/evenement/a", "https://theatres.nice.fr/evenement/b"
    today = date(2026, 11, 30)
    with db.connect(tmp_path / "e.db") as conn:
        for i, u in enumerate((ok, down)):
            conn.execute("INSERT INTO events (fingerprint,title,start,town,category,url,source,first_seen,last_seen)"
                         " VALUES (?,?,?,?,?,?,?,?,?)", (str(i), "T", "2026-12-20", "Nice", "scene", u, "x", "2026-11-30T04:00:00", "2026-11-30T04:00:00"))
        web = _Web({ok: "<p>Le 20 déc. 2026 à 20:30</p>"})
        assert details.fetch_missing(conn, pages=web, today=today) == (1, 1)
        assert details.fetch_missing(conn, pages=web, today=today) == (0, 0)
        assert web.asked == [ok, down, down]


def test_the_fetcher_can_be_built():
    details._Pages().close()      # abstract base: a missing method fails only here


# ---- 24 December 2026 ----

EXPLORE = "https://www.explorenicecotedazur.com/en/event/x/"


def _page(line):
    return f"<p>All dates and times</p><p>{line}</p><h2>Prices</h2>"


def test_ordinal_dates_are_read():
    got = details.extract_times(_page("Friday 1st of January 2027, from 5 pm."), EXPLORE)
    assert got == {"2027-01-01": ["17:00"]}


def test_opening_hours_are_kept_in_the_page_s_words():
    line = "From 28/10/2026 to 18/01/2027, on Monday and Wednesday between 10 am and 5 pm. Except on December 25th."
    assert details.extract_hours(_page(line), EXPLORE) == "On Monday and Wednesday between 10 am and 5 pm"
    assert details.extract_hours(_page("From 01/12 to 31/12/2026, daily."), EXPLORE) is None


def test_the_dates_a_page_states():
    assert details.extract_days(_page("From 05/12/2026 to 10/01/2027, daily."), EXPLORE) == [["2026-12-05", "2027-01-10"]]
    assert details.extract_days(_page("From 01/12 to 31/12/2026, daily."), EXPLORE) == [["2026-12-01", "2026-12-31"]]
    assert details.extract_days(_page("From Monday 21 to Thursday 24 December 2026."), EXPLORE)[-1] == ["2026-12-24", "2026-12-24"]
    assert details.extract_days(_page("Saturday 20 February 2027 from 3 pm."), EXPLORE) == [["2027-02-20", "2027-02-20"]]


def test_each_night_keeps_its_own_hour():
    e = {"url": "u", "start": "2027-01-15", "end": "2027-01-17"}
    details.apply([e], {"u": {"times": {"2027-01-15": ["20:00"], "2027-01-17": ["16:00"], "2027-03-01": ["21:00"]}}})
    assert "time" not in e
    assert e["showtimes"] == {"2027-01-15": ["20:00"], "2027-01-17": ["16:00"]}


def test_dead_needs_proof_from_the_page():
    row = {"url": "u", "start": "2027-01-08", "end": None}
    hit = {"times": {}, "gone": False, "days": []}
    assert details.is_dead(row, {}) is False                           # never read
    assert details.is_dead(row, {"u": hit}) is False                   # there, says nothing
    assert details.is_dead(row, {"u": {**hit, "gone": True}}) is True
    assert details.is_dead(row, {"u": {**hit, "days": [["2027-02-20", "2027-02-20"]]}}) is True
    assert details.is_dead(row, {"u": {**hit, "days": [["2027-01-01", "2027-01-31"]]}}) is False


def test_a_source_that_is_down_does_not_make_its_events_unlisted(tmp_path):
    with db.connect(tmp_path / "e.db") as conn:
        def add(fp, src, seen, sources=None):
            conn.execute("INSERT INTO events (fingerprint,title,start,town,category,source,sources,first_seen,last_seen)"
                         " VALUES (?,?,?,?,?,?,?,?,?)", (fp, fp, "2027-01-20", "Nice", "scene", src, sources or src, seen, seen))
        add("fresh", "a", "2026-12-24T04:00:00")
        add("old", "a", "2026-12-01T04:00:00")
        add("shared", "a", "2026-12-01T04:00:00", "a,b")
        add("down", "c", "2026-12-01T04:00:00")
        assert details.unlisted(conn, date(2026, 12, 24)) == {"old"}


class _Got:
    def __init__(self, url, code=200):
        self.url, self.status_code = url, code


def test_what_counts_as_taken_down():
    base = "https://www.explorenicecotedazur.com"
    assert details._is_gone(_Got(EXPLORE, 404), EXPLORE)
    assert details._is_gone(_Got(base + "/en/events/all-events/"), EXPLORE)
    assert not details._is_gone(_Got(base + "/evenement/x/"), EXPLORE)      # same event, in French
    assert not details._is_gone(_Got(EXPLORE), EXPLORE)


# ---- 31 December 2026: the same visit keeps what the page says about the event ----

def _hit(**kw):
    base = {"times": {}, "venue": None, "seen_on": "2026-12-30", "hours": None, "days": [], "gone": False,
            "dates": None, "desc": "", "price": None, "free": False, "place": None, "street": None}
    base.update(kw)
    return base


def test_the_page_fills_the_description_the_price_and_the_venue():
    cache = {"u": _hit(desc="Un quatuor joue Schubert.", price="Full price: 10 €, Reduced price: 5 €",
                       place="Espace Jean Gabin", street="Place de la Gare routière")}
    e = {"url": "u", "start": "2027-01-09", "time": "20:30"}
    details.apply([e], cache)
    assert e["_desc"] == "Un quatuor joue Schubert."
    assert e["price"] == "5-10 €"                  # in the site's format, not the page's
    assert (e["venue"], e["address"]) == ("Espace Jean Gabin", "place de la Gare routière")


def test_the_page_never_overrides_what_the_listing_says():
    cache = {"u": _hit(desc="From the page.", price="10 €", place="Somewhere Else")}
    e = {"url": "u", "start": "2027-01-09", "time": "20:30", "_desc": "From the feed.", "free": True,
         "venue": "Théâtre de la Cité"}
    details.apply([e], cache)
    assert e["_desc"] == "From the feed." and "price" not in e and e["venue"] == "Théâtre de la Cité"


def test_a_venue_with_its_street_run_on_is_replaced_by_the_page_s_name_for_it():
    # The database keeps the longer of two venue strings, so this one would
    # never heal on its own.
    cache = {"u": _hit(place="Auditorium Joseph Raybaud", street="Place de la République")}
    e = {"url": "u", "start": "2027-01-09", "time": "20:30", "venue": "Auditorium Joseph Raybaud Place de la République"}
    details.apply([e], cache)
    assert (e["venue"], e["address"]) == ("Auditorium Joseph Raybaud", "place de la République")


def test_free_on_the_page_is_free_on_the_site():
    e = {"url": "u", "start": "2027-01-09", "time": "10:00"}
    details.apply([e], {"u": _hit(free=True)})
    assert e["free"] is True and "price" not in e


def test_the_same_text_on_many_pages_is_the_site_talking_about_itself():
    same = "Discover all the events of the Nice Côte d'Azur metropolis."
    cache = {f"u{i}": _hit(desc=same) for i in range(details.BOILERPLATE_OVER + 1)}
    cache["own"] = _hit(desc="A real description of one event.")
    events = [{"url": u, "start": "2027-01-09", "time": "10:00"} for u in cache]
    details.apply(events, cache)
    assert [e.get("_desc") for e in events if e["url"] != "own"] == [None] * (details.BOILERPLATE_OVER + 1)
    assert events[-1]["_desc"] == "A real description of one event."


def _insert(conn, fp, url, start="2026-12-20", time="20:30"):
    conn.execute("INSERT INTO events (fingerprint,title,start,time,town,category,url,source,first_seen,last_seen)"
                 " VALUES (?,?,?,?,?,?,?,?,?,?)",
                 (fp, "T", start, time, "Nice", "scene", url, "x", "2026-11-30T04:00:00", "2026-11-30T04:00:00"))


LD = ('<script type="application/ld+json">{"@type":"Event","name":"T","startDate":"2027-02-20T20:30",'
      '"description":"%s","location":{"name":"Salle X"}}</script>')


def test_pages_read_before_descriptions_were_kept_are_read_once_more(tmp_path):
    # The listing has its time, so nothing used to send anyone back to the page.
    a = "https://www.explorenicecotedazur.com/en/event/a/"
    b = "https://www.explorenicecotedazur.com/en/event/b/"
    other = "https://www.eventbrite.fr/e/c"          # not a site pages.py reads a description from
    today = date(2026, 11, 30)
    with db.connect(tmp_path / "e.db") as conn:
        for i, u in enumerate((a, b, other)):
            _insert(conn, str(i), u, start="2027-02-20")
        # `a` was read in the old days: a row, and no description column filled.
        conn.execute("INSERT INTO event_details (url, times, seen_on) VALUES (?,?,?)", (a, "{}", "2026-11-01"))
        web = _Web({a: LD % "Ce que dit la page A.", b: LD % ""})
        assert details.fetch_missing(conn, budget=0, pages=web, today=today)[0] == 2
        assert sorted(web.asked) == [a, b]
        cache = details.load(conn)
        assert cache[a]["desc"] == "Ce que dit la page A." and cache[a]["place"] == "Salle X"
        assert cache[b]["desc"] == ""                 # looked at, and there was none
        # Both are settled: nothing is asked again the next night…
        assert details.fetch_missing(conn, budget=0, pages=web, today=today)[0] == 0
        # …and a page with no text is given another look a month later, no sooner.
        later = date(2026, 12, 31)
        web2 = _Web({b: LD % "Ils ont fini par l'écrire."})
        assert details.fetch_missing(conn, budget=0, pages=web2, today=later)[0] == 1
        assert details.load(conn)[b]["desc"] == "Ils ont fini par l'écrire."


def test_the_description_budget_is_a_ceiling_and_soonest_events_go_first(tmp_path):
    today = date(2026, 11, 30)
    urls = [f"https://www.explorenicecotedazur.com/en/event/{i}/" for i in range(5)]
    with db.connect(tmp_path / "e.db") as conn:
        for i, u in enumerate(urls):
            _insert(conn, str(i), u, start=f"2026-12-{20 - i:02d}")     # the last one is the soonest
        web = _Web({u: LD % "Texte." for u in urls})
        assert details.fetch_missing(conn, budget=0, pages=web, today=today, desc_budget=2)[0] == 2
        assert web.asked == [urls[4], urls[3]]
        assert details.fetch_missing(conn, budget=0, pages=web, today=today, desc_budget=0)[0] == 0


def test_what_follows_the_place_name_is_kept_or_is_the_name():
    from niceevents import details as D

    def run(venue, place, street=None, town="Valdeblore"):
        e = {"venue": venue, "town": town}
        D._fill_facts(e, {"place": place, "street": street}, set())
        return e.get("venue"), e.get("address")

    # The hamlet behind the name is where the hall is: it becomes the address.
    assert run("Salle de Cinéma La Bolline", "Salle de Cinéma") == ("Salle de Cinéma", "La Bolline")
    # A joining word means the name goes on, so the venue is left as it was.
    assert run("Domaine skiable d'Auron", "Domaine skiable", town="Auron") == ("Domaine skiable d'Auron", None)
    # The page's own street wins over what was run on behind the name.
    assert run("Auditorium Joseph Raybaud Place de la République", "Auditorium Joseph Raybaud",
               "Place de la République", "Levens") == ("Auditorium Joseph Raybaud", "place de la République")
    # The town said twice is not an address.
    assert run("Front de neige La Colmiane", "Front de neige", None, "La Colmiane") == ("Front de neige", None)


# --------------------------------------------- the run's own time limit

def test_page_reading_gives_way_when_the_run_is_out_of_time(tmp_path):
    today = date(2026, 11, 30)
    urls = [f"https://www.explorenicecotedazur.com/en/event/{i}/" for i in range(5)]
    with db.connect(tmp_path / "e.db") as conn:
        for i, u in enumerate(urls):
            _insert(conn, str(i), u, start=f"2026-12-{20 - i:02d}")
        web = _Web({u: LD % "Texte." for u in urls})
        ticks = iter([0, 10, 20, 30, 40, 50, 60])       # the clock, read before each page
        read, _ = details.fetch_missing(conn, budget=0, pages=web, today=today,
                                        deadline=25, clock=lambda: next(ticks))
        assert read == 3 and len(web.asked) == 3         # at 0, 10 and 20; 30 is past the deadline
        # A run that is already out of time reads nothing…
        assert details.fetch_missing(conn, budget=0, pages=web, today=today,
                                     deadline=25, clock=lambda: 99)[0] == 0
        # …and what was left is still due, and is read another night.
        assert details.fetch_missing(conn, budget=0, pages=web, today=today)[0] == 2
        assert sorted(web.asked) == sorted(urls)


def test_the_scrape_command_times_its_page_reading_inside_the_job_s_limit():
    import inspect
    import re
    from pathlib import Path
    from niceevents import run
    src = inspect.getsource(run.cmd_scrape)
    assert "began = time.monotonic()" in src and "deadline=began + details.RUN_LIMIT_S" in src
    workflow = Path(__file__).resolve().parent.parent / ".github" / "workflows" / "scrape.yml"
    if workflow.exists():
        limit = int(re.search(r"timeout-minutes:\s*(\d+)", workflow.read_text(encoding="utf-8")).group(1))
        # Ten minutes are kept for the set-up before the scrape and for the
        # build, the commit and the upload after it.
        assert details.RUN_LIMIT_S <= (limit - 10) * 60, (
            f"the job is stopped after {limit} minutes: RUN_LIMIT_S in details.py must leave it room")
