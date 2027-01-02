"""The nightly job is stopped by GitHub after 60 minutes, and a stopped job
publishes nothing. The two optional steps at the end of a run (reading event
pages, finding venues on the map) stop early instead, and pick up where they
stopped the next night."""
import re
import time
from argparse import Namespace
from pathlib import Path

from niceevents import db, details, geocode as g, run


# ------------------------------------------------------------ map lookups

def _no_waiting(monkeypatch, answer=(43.70, 7.27)):
    asked = []
    monkeypatch.setattr(g, "PAUSE", 0)
    monkeypatch.setattr(g, "_ask", lambda client, q, *where: asked.append(q) or answer)
    return asked


def test_map_lookups_give_way_when_the_run_is_out_of_time(monkeypatch):
    asked = _no_waiting(monkeypatch)
    pairs = [("Théâtre A", "Nice"), ("Théâtre B", "Nice"), ("Théâtre C", "Nice")]
    ticks = iter([0, 10, 20, 30])                     # the clock, read before each venue
    cache = g.lookup_missing(pairs, {}, deadline=15, clock=lambda: next(ticks))
    assert len(asked) == 2                            # at 0 and at 10; 20 is past the deadline
    assert cache[g._key("Théâtre A", "Nice")]["lat"] == 43.70
    # The third was not asked about, so it is not written down as missing…
    assert g._key("Théâtre C", "Nice") not in cache
    # …and it is the only one asked about the next night.
    del asked[:]
    cache = g.lookup_missing(pairs, cache)
    assert len(asked) == 1 and "Théâtre C" in asked[0] and len(cache) == 3


def test_a_run_already_out_of_time_asks_the_map_nothing(monkeypatch):
    asked = _no_waiting(monkeypatch)
    late = dict(deadline=5, clock=lambda: 99)
    assert g.lookup_missing([("Théâtre A", "Nice")], {}, **late) == {}
    assert g.lookup_towns(["Nice", "Vence"], {}, **late) == {}
    assert asked == []


def test_town_centres_give_way_too(monkeypatch):
    asked = _no_waiting(monkeypatch)
    ticks = iter([0, 10, 20])
    cache = g.lookup_towns(["Nice", "Vence", "Antibes"], {}, deadline=5, clock=lambda: next(ticks))
    assert len(asked) == 1 and list(cache) == [g._key("", "Nice")]
    assert len(g.lookup_towns(["Nice", "Vence", "Antibes"], cache)) == 3       # the rest, another night


# ------------------------------------------------------ the scrape command

def _args(tmp_path):
    return Namespace(db=tmp_path / "e.db", only=None, no_browser=True, headful=False,
                     keep_past=True, verbose=False)


def _a_run_with_no_sources(monkeypatch):
    monkeypatch.setattr(run, "REGISTRY", {})
    monkeypatch.setattr(run, "_load_proxy_from_supabase", lambda: None)


def test_the_scrape_command_gives_every_optional_step_the_same_deadline(tmp_path, monkeypatch, capsys):
    _a_run_with_no_sources(monkeypatch)
    got = {}

    def pages(conn, **kw):
        got["pages"] = kw.get("deadline")
        return 0, 0

    def towns(towns, cache, **kw):
        got["towns"] = kw.get("deadline")
        return cache

    def venues(pairs, cache, **kw):
        got["venues"] = kw.get("deadline")
        return cache

    monkeypatch.setattr(details, "fetch_missing", pages)
    monkeypatch.setattr(g, "lookup_towns", towns)
    monkeypatch.setattr(g, "lookup_missing", venues)
    before = time.monotonic()
    assert run.cmd_scrape(_args(tmp_path)) == 0
    after = time.monotonic()
    assert set(got) == {"pages", "towns", "venues"}
    assert got["pages"] == got["towns"] == got["venues"]
    # Counted from the start of the command, not from the start of each step.
    assert before + run.RUN_LIMIT_S <= got["pages"] <= after + run.RUN_LIMIT_S


def test_a_venue_asked_about_again_is_saved_even_when_no_venue_is_new(tmp_path, monkeypatch, capsys):
    # A night with nothing but old misses to ask about again used to save
    # nothing, because the number of entries had not changed: the same
    # questions were then asked every night.
    _a_run_with_no_sources(monkeypatch)
    _no_waiting(monkeypatch)
    monkeypatch.setattr(details, "fetch_missing", lambda conn, **kw: (0, 0))
    key = g._key("Théâtre A", "Nice")
    with db.connect(tmp_path / "e.db") as conn:
        conn.execute("INSERT INTO events (fingerprint,title,start,town,venue,category,url,source,first_seen,last_seen) "
                     "VALUES ('f','T',date('now','+30 day'),'Nice','Théâtre A','scene','https://x.example/a','x',"
                     "'2026-10-01T04:00:00','2026-12-31T04:00:00')")
        g.save({key: {"venue": "Théâtre A", "town": "Nice", "lat": None, "missed_on": "2026-10-05"},
                g._key("", "Nice"): {"venue": "", "town": "Nice", "lat": 43.7009, "lon": 7.2684,
                                     "found_on": "2026-10-05"}}, conn)
    assert run.cmd_scrape(_args(tmp_path)) == 0
    with db.connect(tmp_path / "e.db") as conn:
        saved = g.load(conn)
    assert len(saved) == 2 and saved[key]["lat"] == 43.70
    assert "1 new venue(s) placed on the map, 0 not found" in capsys.readouterr().out


# ------------------------------------------------------------ the figure

def test_the_limit_leaves_the_job_room_to_finish():
    workflow = Path(__file__).resolve().parent.parent / ".github" / "workflows" / "scrape.yml"
    if not workflow.exists():
        return
    limit = int(re.search(r"timeout-minutes:\s*(\d+)", workflow.read_text(encoding="utf-8")).group(1))
    # Ten minutes are kept for the set-up before the scrape and for the build,
    # the commit and the upload after it.
    assert run.RUN_LIMIT_S <= (limit - 10) * 60, (
        f"the job is stopped after {limit} minutes: RUN_LIMIT_S in run.py must leave it room")
