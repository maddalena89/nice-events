"""SQLite store with fingerprint dedup.

Two things matter here:

1. `first_seen` — never overwritten. This is what a "new since last week" email
   digest reads later, so it must stay honest.
2. Merge-on-conflict — when two sources describe the same event, we keep the
   richest field from each rather than letting whoever ran last win.
"""
from __future__ import annotations

import re
import json
import sqlite3
from contextlib import contextmanager
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Iterable, Iterator, Optional

from .cancellations import _fold, _SAYS_CANCELLED
from .models import Event, _title_key, slugify

SCHEMA = """
CREATE TABLE IF NOT EXISTS events (
    fingerprint  TEXT PRIMARY KEY,
    title        TEXT NOT NULL,
    start        TEXT NOT NULL,
    end          TEXT,
    time         TEXT,
    town         TEXT NOT NULL,
    venue        TEXT,
    category     TEXT NOT NULL,
    url          TEXT,
    note         TEXT,
    price        TEXT,
    free         INTEGER DEFAULT 0,
    image        TEXT,
    outdoor      INTEGER DEFAULT 0,
    online       INTEGER DEFAULT 0,
    source       TEXT NOT NULL,
    sources      TEXT,               -- comma-joined, when several agree
    submitted_by TEXT,
    approved     INTEGER DEFAULT 1,
    first_seen   TEXT NOT NULL,      -- never updated; drives the email digest
    last_seen    TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_start    ON events(start);
CREATE INDEX IF NOT EXISTS idx_town     ON events(town);
CREATE INDEX IF NOT EXISTS idx_category ON events(category);
CREATE INDEX IF NOT EXISTS idx_first    ON events(first_seen);

-- Where each venue is, so events can be dots on a map. Looked up once from
-- OpenStreetMap (niceevents/geocode.py) and kept HERE, in the database CI
-- already commits, so the cache survives every night without a second file.
CREATE TABLE IF NOT EXISTS places (
    key       TEXT PRIMARY KEY,       -- venue|town, accents and case folded away
    venue     TEXT,
    town      TEXT,
    lat       REAL,                   -- NULL = looked for and not found
    lon       REAL,
    seen_on   TEXT NOT NULL           -- when it was last looked up
);

-- The street each venue is in, as the sources state it. The map places a venue
-- by its door first, so a venue nobody has seen before is placed the night it
-- arrives, without anyone adding it to a list.
CREATE TABLE IF NOT EXISTS venue_streets (
    key     TEXT PRIMARY KEY,         -- venues.key()|town
    venue   TEXT NOT NULL,
    town    TEXT NOT NULL,
    street  TEXT NOT NULL,
    source  TEXT NOT NULL,
    seen_on TEXT NOT NULL
);

-- What an event's own page said about its start times (niceevents/details.py).
-- Read once per page and kept here so a night only reads the new ones.
CREATE TABLE IF NOT EXISTS event_details (
    url     TEXT PRIMARY KEY,
    times   TEXT NOT NULL,            -- {"2026-12-08": ["20:30"]}; {} = none given
    venue   TEXT,
    seen_on TEXT NOT NULL,
    hours   TEXT,                     -- opening hours as printed, for long runs
    days    TEXT,                     -- [["2026-12-05","2027-01-10"]]: dates it states
    gone    INTEGER DEFAULT 0,        -- 1 = the page was taken down
    dates   TEXT,                     -- {"2026-12-08": ["20:30"]}: every performance
    desc    TEXT,                     -- the page's description; NULL = never looked, '' = none
    price   TEXT,                     -- as printed; price.py gives it its one format
    free    INTEGER,                  -- 1 = the page says entry is free
    place   TEXT,                     -- the venue's own name, where the page gives one
    street  TEXT                      -- and its street address
);

-- Which town pages have ever been published. A commune's page used to appear
-- the day it reached five events and VANISH the day it dropped below — so
-- /in/menton/ and /in/eze/ became 404s, after Google had indexed them and
-- after llms.txt had told every AI crawler they existed. A URL that comes and
-- goes is worse than one that is briefly thin: links to it rot, and search
-- engines stop trusting the whole pattern. Once built, a town page is kept
-- and served, empty if need be, pointing at what IS on nearby.
CREATE TABLE IF NOT EXISTS landing_pages (
    slug       TEXT PRIMARY KEY,      -- "menton", as it appears in /in/<slug>/
    name       TEXT NOT NULL,         -- the town as it is spelled on the page
    first_seen TEXT NOT NULL,         -- when it first earned a page
    last_full  TEXT                   -- the last day it had enough events to earn one
);

CREATE TABLE IF NOT EXISTS venue_pages (
    slug       TEXT PRIMARY KEY,      -- "theatre-francis-gag", as in /venues/<slug>/
    key        TEXT NOT NULL,         -- venues.index()'s key for the place
    name       TEXT NOT NULL,
    town       TEXT NOT NULL,
    first_seen TEXT NOT NULL,
    last_full  TEXT                   -- the last day it had enough events to earn one
);

CREATE TABLE IF NOT EXISTS runs (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    scraper    TEXT NOT NULL,
    started_at TEXT NOT NULL,
    ok         INTEGER NOT NULL,
    found      INTEGER DEFAULT 0,
    added      INTEGER DEFAULT 0,
    error      TEXT
);
"""

DB_PATH = Path(__file__).resolve().parent.parent / "data" / "events.db"


#: Columns added after the first release. CREATE TABLE IF NOT EXISTS does
#: nothing to a table that already exists, so a new column never reaches the
#: committed events.db without an explicit ALTER. Forgetting this is silent:
#: SELECT * simply doesn't return the column and every read sees the old shape.
#: (name, DDL type + default)
_MIGRATIONS: list[tuple[str, str]] = [
    ("online", "INTEGER DEFAULT 0"),
    ("showtimes", "TEXT"),                # JSON {day: [times]}, see Event.showtimes
    ("description", "TEXT"),              # the full text, see Event.description
]

#: The same for event_details.
_DETAIL_MIGRATIONS: list[tuple[str, str]] = [
    ("hours", "TEXT"), ("days", "TEXT"), ("gone", "INTEGER DEFAULT 0"), ("dates", "TEXT"),
    ("desc", "TEXT"), ("price", "TEXT"), ("free", "INTEGER"), ("place", "TEXT"), ("street", "TEXT"),
]


def _migrate(conn: sqlite3.Connection) -> None:
    have = {r["name"] for r in conn.execute("PRAGMA table_info(events)")}
    for col, ddl in _MIGRATIONS:
        if col not in have:
            conn.execute(f"ALTER TABLE events ADD COLUMN {col} {ddl}")
    have = {r["name"] for r in conn.execute("PRAGMA table_info(event_details)")}
    for col, ddl in _DETAIL_MIGRATIONS:
        if col not in have:
            conn.execute(f"ALTER TABLE event_details ADD COLUMN {col} {ddl}")


@contextmanager
def connect(path: Optional[Path] = None) -> Iterator[sqlite3.Connection]:
    p = Path(path or DB_PATH)
    p.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(p)
    conn.row_factory = sqlite3.Row
    try:
        conn.executescript(SCHEMA)
        _migrate(conn)
        yield conn
        conn.commit()
    finally:
        conn.close()


def _richer(new: Optional[str], old: Optional[str]) -> Optional[str]:
    """Prefer the more informative value; never replace something with nothing.

    Length is a fine proxy for venues and notes, where more detail genuinely
    helps. Do NOT use it for titles — see _better_title.
    """
    if not new:
        return old
    if not old:
        return new
    return new if len(str(new)) > len(str(old)) else old


def _better_title(new: str, old: str) -> str:
    """Pick the more readable of two titles for the same event.

    Longer is *wrong* here: "BROCANTE DU COURS SALEYA (Gratuit)" beats
    "Brocante du Cours Saleya" on length while being clearly worse. Score on
    shoutiness and badge noise instead, and keep the incumbent on a tie so
    titles don't churn between runs.

    EXCEPT when the new title says the event is cancelled and the stored one
    does not. Readability is a preference; that is a fact, and it is the only
    signal the site ever gets, because a calendar cancels a night by RETITLING
    it. Scoring ate both halves of the Casita pair on 21 August 2026 and neither
    was the shouting rule alone:

        "(ANNULÉE) MILONGA DE L'AMITIE à la Casita"     75% caps -> +10, lost
        "(ANNULÉE) MILONGA précédée d'une Pràctica …"   29% caps -> tie, lost

    The second is why raising the caps threshold would not have been enough: on
    a tie the incumbent wins, so the marker lost to a rule meant to stop titles
    churning. The scraper had done its job (harvest resolves the RECURRENCE-ID
    override correctly and yields the marked title); this function threw the
    marker away on every run, so the row could never become cancelled once it
    had been stored clean.

    Only in that direction. A title that DROPS the marker is a calendar saying
    the night is back on, and the same reasoning that forbids advertising a
    cancelled event forbids leaving a live one struck through, so that case
    falls through to normal scoring.
    """
    if _SAYS_CANCELLED.search(_fold(new)) and not _SAYS_CANCELLED.search(_fold(old)):
        return new

    def penalty(t: str) -> int:
        letters = [c for c in t if c.isalpha()]
        upper_ratio = sum(c.isupper() for c in letters) / max(len(letters), 1)
        score = 0
        if upper_ratio > 0.7:            # SHOUTING
            score += 10
        if re.search(r"\((?:gratuit|free|new|nouveau)\)", t, re.I):
            score += 5                   # badge smuggled into the title
        if re.search(r"\s{2,}|\|\s*$|^\s*-", t):
            score += 2                   # scraping debris
        return score

    return new if penalty(new) < penalty(old) else old


def _shows(ev: Event) -> Optional[str]:
    return json.dumps(ev.showtimes, sort_keys=True) if ev.showtimes else None


def remember_street(conn: sqlite3.Connection, ev: Event) -> None:
    """Keep the street a source gave for this venue. The city's own listing is
    the one to believe about its own halls, so another source never replaces it."""
    from . import venues
    if not (ev.venue and ev.address and ev.town) or ev.online:
        return
    name, _ = venues.clean(ev.venue, ev.town)
    street = venues.street(ev.address)
    k = venues.street_key(name, ev.town)
    if not k or not street:
        return
    conn.execute(
        "INSERT INTO venue_streets (key, venue, town, street, source, seen_on) VALUES (?,?,?,?,?,?) "
        "ON CONFLICT(key) DO UPDATE SET venue=excluded.venue, street=excluded.street, "
        "source=excluded.source, seen_on=excluded.seen_on "
        "WHERE venue_streets.source <> 'nice_fr' OR excluded.source = 'nice_fr'",
        (k, name, ev.town, street, ev.source, datetime.utcnow().date().isoformat()))


def venue_streets(conn: sqlite3.Connection) -> dict[str, str]:
    """{venues.street_key(): street}."""
    return {r["key"]: r["street"] for r in conn.execute("SELECT key, street FROM venue_streets")}


def upsert(conn: sqlite3.Connection, events: Iterable[Event]) -> tuple[int, int]:
    """Insert or merge. Returns (added, merged)."""
    now = datetime.utcnow().isoformat(timespec="seconds")
    added = merged = 0

    for ev in events:
        remember_street(conn, ev)
        row = conn.execute(
            "SELECT * FROM events WHERE fingerprint = ?", (ev.fingerprint,)
        ).fetchone()

        if row is None:
            conn.execute(
                """INSERT INTO events
                   (fingerprint,title,start,end,time,town,venue,category,url,note,price,
                    free,image,outdoor,online,source,sources,submitted_by,approved,
                    first_seen,last_seen,showtimes,description)
                   VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                (ev.fingerprint, ev.title, ev.start.isoformat(),
                 ev.end.isoformat() if ev.end else None, ev.time, ev.town, ev.venue,
                 ev.category, ev.url, ev.note, ev.price, int(ev.free), ev.image,
                 int(ev.outdoor), int(ev.online), ev.source, ev.source, ev.submitted_by,
                 int(ev.approved), now, now, _shows(ev), ev.description or None),
            )
            added += 1
            continue

        # Merge: keep the best of both, and remember every source that saw it.
        srcs = set((row["sources"] or row["source"] or "").split(","))
        srcs.discard("")
        srcs.add(ev.source)

        # A scraper correcting itself has to be able to take a value BACK.
        # `end` and `free` were both "keep whatever we have", so a stored wrong
        # value could never be cleared: the harvest fix for milongas that run
        # past midnight, and the Meetup fix for events wrongly tagged free,
        # would both have been invisible on the site because every bad row was
        # already in the database. Only the source that first published the
        # row may retract, so a second source that simply knows less cannot
        # wipe a real end date or a real free tag.
        owns = ev.source == row["source"]

        conn.execute(
            """UPDATE events SET
                 title=?, end=?, time=?, venue=?, url=?, note=?, price=?,
                 free=?, image=?, outdoor=?, category=?, sources=?, last_seen=?, showtimes=?,
                 description=?
               WHERE fingerprint=?""",
            (
                _better_title(ev.title, row["title"]),
                ev.end.isoformat() if ev.end else (None if owns else row["end"]),
                # The owning source may also CLEAR a time it once gave wrongly (the
                # OpenAgenda UTC bug stored "22:00" for events with no time).
                ev.time if owns else (ev.time or row["time"]),
                _richer(ev.venue, row["venue"]),
                # First url normally wins (it's the one people clicked), but the
                # source that OWNS the row may correct its own link — otherwise a
                # dead permalink nice_fr later learns to replace (Madagascar ->
                # /mon-ete-cinema/) would stick forever. Other sources still can't
                # override the stored url.
                (ev.url or row["url"]) if owns else (row["url"] or ev.url),
                _richer(ev.note, row["note"]),
                ev.price or row["price"],
                int(ev.free) if owns else int(ev.free or row["free"]),
                ev.image or row["image"],
                int(ev.outdoor or row["outdoor"]),
                # Refreshed on every scrape, and it was not before. A stored
                # category was written once and kept for the life of the row, so
                # correcting a classification rule fixed nothing already in the
                # database — the 76 talks filed under "Business, tech & AI"
                # would have stayed there for as long as they ran. Only the
                # owning source may reclassify, so a second source that merely
                # mentions the event cannot drag it into its own reading.
                # Manual pins are unaffected: overrides.py is applied at build
                # time, after this, and still wins.
                ev.category if owns else row["category"],
                ",".join(sorted(srcs)),
                now,
                _shows(ev) if owns else row["showtimes"],
                # The full text is its owner's to rewrite: an organiser who
                # corrects a paragraph must not be stuck with the old one
                # because it happened to be longer, which is what _richer does
                # to the note. A night on which the owner sends none keeps what
                # is stored, and another source may only fill an empty one.
                (ev.description or row["description"]) if owns
                else (row["description"] or ev.description or None),
                ev.fingerprint,
            ),
        )
        merged += 1

    return added, merged


def _venue_core(venue: Optional[str]) -> str:
    """Venue identity for near-duplicate detection: the name before any address,
    slugged. 'La Cave Romagnan, 22 rue d'Angleterre' and 'La Cave Romagnan' both
    key to the same thing."""
    if not venue:
        return ""
    return slugify(venue.split(",")[0])


def collapse_venue_duplicates(conn: sqlite3.Connection) -> int:
    """Merge same-night, same-venue events whose titles differ too much to share a
    fingerprint — the "two people submitted the same gig" case (e.g. a submission
    titled 'Jazz chez Manu' sitting next to a row that names the actual act).

    Scoped on purpose: a group is only collapsed if it contains a community
    submission, so two genuinely different scraped events that happen to share a
    venue on one night are never merged. Keeps the established (non-submission)
    row where there is one, folds in the richer fields from the rest, and unions
    the source list. Returns how many rows were removed."""
    rows = conn.execute(
        "SELECT * FROM events WHERE venue IS NOT NULL AND venue != ''"
    ).fetchall()

    groups: dict[tuple, list] = {}
    for r in rows:
        core = _venue_core(r["venue"])
        if not core:
            continue
        groups.setdefault((r["start"], slugify(r["town"]), core), []).append(r)

    removed = 0
    for grp in groups.values():
        if len(grp) < 2 or not any(r["submitted_by"] for r in grp):
            continue
        keeper = next((r for r in grp if not r["submitted_by"]), grp[0])
        others = [r for r in grp if r["fingerprint"] != keeper["fingerprint"]]

        venue, note, url, time_ = keeper["venue"], keeper["note"], keeper["url"], keeper["time"]
        price, image = keeper["price"], keeper["image"]
        free, outdoor = keeper["free"], keeper["outdoor"]
        full = keeper["description"]
        srcs = set((keeper["sources"] or keeper["source"] or "").split(","))
        for o in others:
            venue = _richer(o["venue"], venue)
            note = _richer(o["note"], note)
            full = full or o["description"]
            url = url or o["url"]
            time_ = time_ or o["time"]
            price = price or o["price"]
            image = image or o["image"]
            free = free or o["free"]
            outdoor = outdoor or o["outdoor"]
            srcs |= set((o["sources"] or o["source"] or "").split(","))
        srcs.discard("")

        conn.execute(
            """UPDATE events SET venue=?, note=?, url=?, time=?, price=?, image=?,
                 free=?, outdoor=?, sources=?, description=? WHERE fingerprint=?""",
            (venue, note, url, time_, price, image, int(bool(free)), int(bool(outdoor)),
             ",".join(sorted(srcs)), full, keeper["fingerprint"]),
        )
        conn.executemany("DELETE FROM events WHERE fingerprint=?",
                         [(o["fingerprint"],) for o in others])
        removed += len(others)
    return removed


def log_run(conn, scraper: str, ok: bool, found: int = 0,
            added: int = 0, error: Optional[str] = None) -> None:
    conn.execute(
        "INSERT INTO runs (scraper, started_at, ok, found, added, error) VALUES (?,?,?,?,?,?)",
        (scraper, datetime.utcnow().isoformat(timespec="seconds"), int(ok), found, added, error),
    )


def last_runs(conn) -> dict[str, sqlite3.Row]:
    """The most recent run of each scraper, keyed by scraper name.

    The `runs` table has always recorded this; nothing outside the CLI ever read
    it, which is why a source could sit at zero for a week without anyone seeing
    it. `site.build` publishes this next to the feed so the runner's own view of
    each source is visible from outside the Action.
    """
    rows = conn.execute("""
        SELECT r.* FROM runs r
        JOIN (SELECT scraper, MAX(started_at) at, MAX(id) mid
              FROM runs GROUP BY scraper) last
          ON r.scraper = last.scraper AND r.id = last.mid
    """).fetchall()
    return {r["scraper"]: r for r in rows}


def prune_past(conn, keep_days: int = 2) -> int:
    """Drop events that finished more than keep_days ago."""
    cutoff = (date.today() - timedelta(days=keep_days)).isoformat()
    cur = conn.execute(
        "DELETE FROM events WHERE COALESCE(end, start) < ? AND submitted_by IS NULL", (cutoff,)
    )
    return cur.rowcount


def reconcile_dates(conn, source: str, events: Iterable[Event]) -> int:
    """Drop rows for a show the source still lists, but has since MOVED.

    The fingerprint is title + date + town, so when a venue corrects a date the
    corrected listing arrives as a NEW row and the old one survives untouched
    until its date passes. Nothing prunes it, because `prune_past` only looks at
    dates and `prune_retired` only at whole sources. Real case, 2026-08-06:
    tango-argentin moved Amarras from Friday 14 August to Saturday 15 August, and
    the site would have advertised both — sending someone to a locked door.

    Deliberately narrow. A row is only removed when ALL of these hold:

      * the source still lists that title in that town in THIS run, just on other
        dates. A title the source stopped mentioning entirely is left alone: that
        is indistinguishable from a truncated scrape, and a stale extra event is a
        far smaller harm than silently deleting a whole programme.
      * no OTHER source also carries the row. If two sources saw it, one of them
        dropping it is not evidence it is gone.
      * the date is not one this run returned, and is not already in the past.

    Membership of `events` is the test for "still current", deliberately, rather
    than a last_seen timestamp: last_seen has one-second resolution, so a row
    written and reconciled inside the same second reads as fresh, and a guard that
    only works when the run is slow is not a guard.

    Even so this is opt-in per scraper (`reconciles_dates`), because it is only
    sound for a source that publishes its COMPLETE listing every run. A paginated
    source that returns the first N results would read as "these dates moved" and
    delete the rest. See the flag on Scraper.
    """
    events = list(events)
    if not events:
        return 0

    listed: dict[tuple, set[str]] = {}
    for e in events:
        listed.setdefault(
            (_title_key(e.title), slugify(e.town)), set()
        ).add(e.start.isoformat())

    today = date.today().isoformat()
    dead: list[tuple] = []
    for r in conn.execute(
        """SELECT fingerprint, title, town, start, source, sources
           FROM events WHERE source = ? AND start >= ? AND submitted_by IS NULL""",
        (source, today),
    ).fetchall():
        srcs = {s.strip() for s in (r["sources"] or r["source"] or "").split(",") if s.strip()}
        if srcs != {source}:
            continue                                   # another source vouches for it
        dates = listed.get((_title_key(r["title"]), slugify(r["town"])))
        if dates is None or r["start"] in dates:
            continue                                   # not listed, or still on this date
        dead.append((r["fingerprint"],))

    if dead:
        conn.executemany("DELETE FROM events WHERE fingerprint = ?", dead)
    return len(dead)


#: How long a listing must have been missing before a new title may replace it.
_RETITLED_AFTER_DAYS = 3


def reconcile_titles(conn, source: str, events: Iterable[Event]) -> int:
    """Drop rows for an event the source still lists, but has since RENAMED.

    The title is part of the fingerprint, so a renamed event arrives as a new row
    and the old name stays beside it until the date passes. reconcile_dates leaves
    it alone on purpose, because a title that vanished could be a truncated scrape.
    Real case, December 2026: La Casita's New Year party under two names.

    The extra evidence needed here is a replacement: this run returned another
    event on the same date, in the same town, at the same venue. The old row must
    also belong to this source alone and have been missing for a few days, so one
    bad read of a calendar cannot remove anything. If the source lists the old
    title again, the next upsert puts it back.

    Same opt-in as reconcile_dates (`reconciles_dates`), for the same reason.
    """
    current: set[str] = set()
    places: set[tuple] = set()
    for e in events:
        current.add(e.fingerprint)
        if _venue_core(e.venue):
            places.add((e.start.isoformat(), slugify(e.town), _venue_core(e.venue)))

    today = date.today().isoformat()
    unseen_since = (datetime.utcnow() - timedelta(days=_RETITLED_AFTER_DAYS)
                    ).isoformat(timespec="seconds")
    dead: list[tuple] = []
    for r in conn.execute(
        """SELECT fingerprint, town, venue, start, source, sources
           FROM events WHERE source = ? AND start >= ? AND last_seen < ?
           AND submitted_by IS NULL""",
        (source, today, unseen_since),
    ).fetchall():
        srcs = {s.strip() for s in (r["sources"] or r["source"] or "").split(",") if s.strip()}
        if srcs != {source} or r["fingerprint"] in current:
            continue
        if (r["start"], slugify(r["town"]), _venue_core(r["venue"])) in places:
            dead.append((r["fingerprint"],))

    if dead:
        conn.executemany("DELETE FROM events WHERE fingerprint = ?", dead)
    return len(dead)


def prune_retired(conn, active_sources) -> int:
    """Drop events left behind by a scraper we've removed.

    The db is persistent, so a row stays until its date passes even after the
    source that created it is gone. When a scraper is retired (or renamed) its
    rows would otherwise linger with stale, possibly wrong data. Delete any row
    whose every source is no longer active. Human submissions (submitted_by set)
    are always kept — a person vetted those, they belong to no scraper.
    """
    active = {s for s in active_sources}
    dead = []
    for r in conn.execute(
        "SELECT fingerprint, source, sources FROM events WHERE submitted_by IS NULL"
    ).fetchall():
        srcs = {s.strip() for s in (r["sources"] or r["source"] or "").split(",") if s.strip()}
        if srcs and active.isdisjoint(srcs):
            dead.append((r["fingerprint"],))
    if dead:
        conn.executemany("DELETE FROM events WHERE fingerprint = ?", dead)
    return len(dead)


def upcoming(conn, days: Optional[int] = None, include_pending: bool = False) -> list[sqlite3.Row]:
    today = date.today().isoformat()
    sql = "SELECT * FROM events WHERE COALESCE(end, start) >= ?"
    args: list = [today]
    if days:
        sql += " AND start <= ?"
        args.append((date.today() + timedelta(days=days)).isoformat())
    if not include_pending:
        sql += " AND approved = 1"
    sql += " ORDER BY start, town, title"
    return conn.execute(sql, args).fetchall()


#: How long a listing may go unconfirmed by a BROKEN source before the site
#: stops showing it. Deliberately scoped to sources that are currently failing:
#: a healthy source's stale rows are usually legitimate far-future listings (the
#: Opera's May programme is confirmed once and then not seen again for months),
#: and a blanket rule would hide about 245 of those.
STALE_DAYS = 21


def failing_sources(conn) -> set[str]:
    """Sources whose most recent run did not succeed.

    On 30 Dec 2026 Eventbrite had been answering HTTP 405 for six days running
    and finding nothing, while 71 of its listings stayed on the site, 78 of 79
    last confirmed between 12 days and two months earlier and only one of them
    corroborated by any other source. Nothing expired them: prune_past is
    date-only, prune_retired is registry-only, and reconcile_dates needs the
    source to answer.
    """
    rows = conn.execute(
        """SELECT scraper, ok FROM runs r
           WHERE started_at = (SELECT MAX(started_at) FROM runs
                               WHERE scraper = r.scraper)"""
    ).fetchall()
    return {r["scraper"] for r in rows if not r["ok"]}


def stale_from_failing(conn, days: int = STALE_DAYS) -> set[str]:
    """Fingerprints to hide: only this source carries them, that source is
    broken, and it has not confirmed them in `days`. Hidden, never deleted —
    the source coming back must bring them straight back with it."""
    broken = failing_sources(conn)
    if not broken:
        return set()
    cut = (date.today() - timedelta(days=days)).isoformat()
    out = set()
    for r in conn.execute(
        "SELECT fingerprint, source, sources, last_seen FROM events "
        "WHERE COALESCE(end, start) >= ? AND last_seen < ?",
        (date.today().isoformat(), cut),
    ):
        names = {n for n in (r["sources"] or r["source"] or "").split(",") if n}
        names.add(r["source"])
        if names and names <= broken:        # every source for this row is down
            out.add(r["fingerprint"])
    return out


def new_since(conn, since_iso: str) -> list[sqlite3.Row]:
    """Events first seen after `since_iso` — the email digest query."""
    return conn.execute(
        """SELECT * FROM events
           WHERE first_seen > ? AND COALESCE(end, start) >= ? AND approved = 1
           ORDER BY start, town""",
        (since_iso, date.today().isoformat()),
    ).fetchall()


def stats(conn) -> dict:
    total = conn.execute(
        "SELECT COUNT(*) c FROM events WHERE COALESCE(end,start) >= ? AND approved=1",
        (date.today().isoformat(),),
    ).fetchone()["c"]
    by_cat = {
        r["category"]: r["c"]
        for r in conn.execute(
            """SELECT category, COUNT(*) c FROM events
               WHERE COALESCE(end,start) >= ? AND approved=1
               GROUP BY category ORDER BY c DESC""",
            (date.today().isoformat(),),
        )
    }
    towns = conn.execute(
        "SELECT COUNT(DISTINCT town) c FROM events WHERE COALESCE(end,start) >= ? AND approved=1",
        (date.today().isoformat(),),
    ).fetchone()["c"]
    pending = conn.execute(
        "SELECT COUNT(*) c FROM events WHERE approved = 0"
    ).fetchone()["c"]
    return {"total": total, "by_category": by_cat, "towns": towns, "pending": pending}


def known_town_pages(conn) -> dict[str, str]:
    """Every town page ever published: slug -> the name it was published under.

    Fed back into landing.collect() so a page that exists today still exists
    tomorrow, whatever the event count happens to be.
    """
    return {r["slug"]: r["name"]
            for r in conn.execute("SELECT slug, name FROM landing_pages")}


def remember_town_pages(conn, pages: list[tuple[str, str]]) -> None:
    """Record the town pages that earned their place in this build.

    `pages` is (slug, name) for towns at or above the threshold TODAY. A town
    that is merely being kept alive is not re-recorded, so last_full stays an
    honest answer to "when did anyone last have something on here".
    """
    today = date.today().isoformat()
    conn.executemany(
        """INSERT INTO landing_pages (slug, name, first_seen, last_full)
                VALUES (?, ?, ?, ?)
           ON CONFLICT(slug) DO UPDATE SET name = excluded.name,
                                           last_full = excluded.last_full""",
        [(slug, name, today, today) for slug, name in pages],
    )
    conn.commit()


def known_venue_pages(conn) -> dict[str, dict]:
    """Every venue page ever published: slug -> its key, name and town. Same
    promise as the town pages: an address, once given, goes on working."""
    return {r["slug"]: {"key": r["key"], "name": r["name"], "town": r["town"]}
            for r in conn.execute("SELECT slug, key, name, town FROM venue_pages")}


def remember_venue_pages(conn, pages: list[dict]) -> None:
    """Record the venue pages that earned their place in this build."""
    today = date.today().isoformat()
    conn.executemany(
        """INSERT INTO venue_pages (slug, key, name, town, first_seen, last_full)
                VALUES (?, ?, ?, ?, ?, ?)
           ON CONFLICT(slug) DO UPDATE SET key = excluded.key, name = excluded.name,
                                           town = excluded.town,
                                           last_full = excluded.last_full""",
        [(p["slug"], p["key"], p["name"], p["town"], today, today) for p in pages],
    )
    conn.commit()
