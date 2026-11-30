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
                         " VALUES (?,?,?,?,?,?,?,?,?)", (str(i), "T", "2026-12-20", "Nice", "scene", u, "x", "n", "n"))
        web = _Web({ok: "<p>Le 20 déc. 2026 à 20:30</p>"})
        assert details.fetch_missing(conn, pages=web, today=today) == (1, 1)
        assert details.fetch_missing(conn, pages=web, today=today) == (0, 0)
        assert web.asked == [ok, down, down]


def test_the_fetcher_can_be_built():
    details._Pages().close()      # abstract base: a missing method fails only here
