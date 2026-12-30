"""A show is on the nights it plays, not on every day from its first to its last."""
import json
from datetime import date

from niceevents import db, details, landing
from niceevents.models import Event
from niceevents.scrapers.openagenda import _showtimes
from niceevents.site import _apply_performances, _collapse_same_venue, _merge_cluster

URL = "https://www.explorenicecotedazur.com/en/event/x/"
TODAY = date(2026, 12, 25)


def page(line):
    return f"<p>All dates and times {line}</p><h2>Prices</h2>"


def read(line):
    return details.extract_dates(page(line), URL)


def show(**kw):
    return {"title": "English Comedy", "town": "Nice", "venue": "Bobar", "category": "scene",
            "start": "2026-12-13", "end": "2027-01-17", **kw}


SUNDAYS = {"2026-12-13": ["17:30"], "2026-12-27": ["17:30"], "2027-01-17": ["17:30"]}


def test_openagenda_timings_are_read_in_nice_time():
    raw = json.dumps([{"begin": "2026-12-26T17:00:00+00:00"}, {"begin": "2026-12-26T21:00:00+01:00"},
                      {"begin": "2027-01-08T22:30:00+01:00"}])
    assert _showtimes(raw) == {"2026-12-26": ["18:00", "21:00"], "2027-01-08": ["22:30"]}


def test_one_day_or_unreadable_timings_give_nothing():
    assert _showtimes('[{"begin": "2026-12-26T18:00:00+01:00"}]') is None
    assert _showtimes("oops") is None and _showtimes(None) is None


def test_weekday_inside_a_long_range():
    got = read("From 01/01 to 31/01/2027, on Friday at 8.30 pm.")
    assert list(got) == ["2027-01-01", "2027-01-08", "2027-01-15", "2027-01-22", "2027-01-29"]
    assert got["2027-01-08"] == ["20:30"]


def test_a_different_hour_on_sunday():
    assert read("From Saturday 16 to Sunday 17 January 2027 on Saturday at 8 pm. On Sunday at 5 pm.") == {
        "2027-01-16": ["20:00"], "2027-01-17": ["17:00"]}


def test_single_dates_and_closures():
    assert read("Saturday 12 December 2026, at 9 pm. Sunday 3 January 2027, at 4.30 pm.") == {
        "2026-12-12": ["21:00"], "2027-01-03": ["16:30"]}
    got = read("From 05/11/2026 to 03/12/2026, on Thursday. except on 26/11/2026. Exceptional closure(s) 26/11/2026")
    assert "2026-11-26" not in got and "2026-11-19" in got


def test_vague_wording_is_not_guessed():
    assert read("From 02/09/2026 to 30/06/2027, on Wednesday. Every other Wednesday.") == {}
    assert read("From 15/01 to 13/02/2027. Depending on the number of performance days.") == {}


def test_only_the_coming_dates_are_kept():
    e = show(showtimes=json.dumps(SUNDAYS))
    _apply_performances([e], {}, TODAY)
    assert e["start"] == "2026-12-27" and e["dates"] == ["2026-12-27", "2027-01-17"]
    assert e["time"] == "17:30" and "showtimes" not in e


def test_one_date_left_is_a_one_day_event():
    e = show(end="2026-12-27", showtimes=json.dumps({"2026-12-23": ["11:00"], "2026-12-27": ["11:00"]}))
    _apply_performances([e], {}, TODAY)
    assert e["start"] == "2026-12-27" and "end" not in e and "dates" not in e


def test_an_exhibition_and_a_daily_fair_stay_runs():
    daily = {f"2027-01-{d:02d}": ["10:00"] for d in range(1, 21)}
    for cat in ("expo", "marche"):
        e = show(category=cat, start="2027-01-01", end="2027-01-20", showtimes=json.dumps(daily))
        _apply_performances([e], {}, TODAY)
        assert "dates" not in e and e["end"] == "2027-01-20"


def test_a_partly_read_theatre_page_does_not_drop_nights():
    e = show(url="https://theatres.nice.fr/evenement/x")
    hit = {"dates": None, "times": {"2026-12-27": ["20:00"]}}
    assert details.performances(e, hit) == {}
    hit["times"]["2027-01-17"] = ["20:00"]
    assert list(details.performances(e, hit)) == ["2026-12-27", "2027-01-17"]


def test_merging_two_sources_keeps_the_real_dates():
    dated = show(start="2027-01-03", end="2027-05-14", dates=["2027-01-03", "2027-05-14"], time="16:30")
    bare = show(start="2027-01-03", end="2027-05-14")
    out = _merge_cluster([bare, dated], date(2027, 1, 3), date(2027, 5, 14))
    assert out["dates"] == ["2027-01-03", "2027-05-14"]
    out = _collapse_same_venue([dict(bare), dict(dated)])
    assert len(out) == 1 and out[0]["dates"] == ["2027-01-03", "2027-05-14"]


def test_tonight_lists_only_what_plays_tonight():
    evs = [show(title=f"Play {i}", start="2026-12-25", time="20:30") for i in range(3)]
    evs.append(show(title="Sunday only", start="2026-12-24", end="2027-01-17", time="20:30",
                    dates=["2026-12-24", "2026-12-27", "2027-01-17"]))
    pages = {p["key"]: p for p in landing.collect_when(evs, TODAY)}
    assert "Sunday only" not in {e["title"] for e in pages["tonight"]["events"]}
    sunday = [e for e in pages["weekend"]["events"] if e["title"] == "Sunday only"]
    assert sunday and sunday[0]["start"] == "2026-12-27"


def test_performances_survive_storage_and_can_be_corrected(tmp_path):
    def ev(shows):
        return Event(title="English Comedy", start=date(2027, 1, 3), end=date(2027, 4, 25), town="Nice",
                     source="openagenda", category="scene", showtimes=shows)
    with db.connect(tmp_path / "e.db") as conn:
        db.upsert(conn, [ev({"2027-01-03": ["17:30"]})])
        db.upsert(conn, [ev(SUNDAYS)])
        assert json.loads(conn.execute("SELECT showtimes FROM events").fetchone()[0]) == SUNDAYS


def test_a_special_opening_is_not_folded_into_its_exhibition():
    run = show(title="Écrire la ville : 850 ans d'archives", category="expo", venue="Palais de Marbre",
               start="2026-09-10", end="2027-06-12")
    day = show(title="Ouverture exceptionnelle - Écrire la ville : 850 ans d'archives", category="expo",
               venue="Palais de Marbre", start="2027-01-09")
    day.pop("end")
    assert len(_collapse_same_venue([run, day])) == 2


def test_a_show_with_set_nights_is_in_running_now_only():
    # Maddalena, 30 Dec 2026, the same choice as in September: a stage show with
    # set nights is in "Running now" and never in the day list as well. The page
    # script decides that, so this reads the script.
    from pathlib import Path
    page = (Path(__file__).parent.parent / "templates" / "index.html.jinja").read_text()
    assert "const inFeed=e=>!isStanding(e);" in page
    assert "const feed = matched.filter(inFeed);" in page
    # Its row there says when it plays: the dates under the title, and a note
    # that is true of exhibitions and of shows.
    assert "hasDates(e) || e.showtimes ? whenLines(e)[1]" in page
    assert "Exhibitions are open any day. Shows play on set nights, so check the dates." in page
    # Opens folded every time, and that is not remembered between visits.
    assert "const shown = 0;" in page and 'localStorage.setItem("won:exhibs-open"' not in page
