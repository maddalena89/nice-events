"""Start times (and venues) that only exist on an event's own page.

On 30 November 2026, 855 of 2,286 events had no time. Four sources made up 775
of them (Explore Nice, Théâtres de Nice, Eventbrite, anthéa), and every one of
them publishes the time, only not on the listing page its scraper reads.

So: read each such page once, keep what it said in the `event_details` table
inside data/events.db (the file CI already commits), and fill the gap when the
site is built. Filling at build time, rather than writing events.time, matters:
the source that owns a row rewrites its time on every scrape, so a time written
there would be wiped the same night.

Rules that keep it honest:

* A time is stored against the DATE it was printed beside. A show that plays at
  20:30 on Friday and 15:00 on Sunday gets the right one on each.
* Nothing is guessed. No date match means no time.
* A time the source already gave is never replaced.
* Two performances on one date: the earlier is the time, the other goes in the
  note ("also 21:00").

Never raises: no network or a changed page means events without a time, as now.

Since 31 Dec 2026 the same visit also keeps what the page says about the event
itself: its description, its price and the venue's own name (pages.py reads
them). Same rule as for the time: kept here, applied when the site is built,
and only ever to fill a gap.
"""
from __future__ import annotations

import json
import logging
import re
import time
from datetime import date, timedelta
from html import unescape
from typing import Optional
from urllib.parse import urlsplit

from . import describe
from . import hours as opening
from . import price as pricing
from .models import strip_accents
from .pages import facts as page_facts
from .scrapers.base import HttpScraper

log = logging.getLogger(__name__)

#: Pages read per nightly run: about a second each, soonest event first.
BUDGET = 200
#: A page that showed no time is looked at again after this long; organisers
#: often publish the hour late.
RETRY_DAYS = 10
#: Missing from its source's listing for longer than this: worth asking whether
#: the event still exists.
UNLISTED_DAYS = 3
#: A known time is checked once more when its event is this close.
RECHECK_WITHIN, RECHECK_AFTER = 4, 7
#: One host failing this many times in a row is left alone until tomorrow.
HOST_GIVE_UP = 4
#: Pages a night, on top of BUDGET, read for what they say about the event
#: itself: its description, its price, the venue's own name (pages.py). About
#: a thousand pages had been read for a time alone when this was added on 31
#: Dec 2026, so the first week works through those, soonest event first; after
#: that it is only the handful of new listings a night.
DESC_BUDGET = 250
#: A page that had no description is looked at again after this long.
DESC_RETRY_DAYS = 30
#: No page is read once the run has been going this long (seconds, counted
#: from the start of the scrape command).
#:
#: GitHub stops the nightly job after 60 minutes (timeout-minutes in
#: .github/workflows/scrape.yml). A stopped job publishes nothing and saves
#: nothing, so the next night starts from the same place and is stopped again:
#: the site would quietly stop updating. Reading pages is the one part of a
#: run that can wait for another night, so it is the part that gives way.
#: The first run with DESC_BUDGET scraped for 52 minutes against the usual 43
#: and finished six minutes from the limit (31 Dec 2026).
RUN_LIMIT_S = 48 * 60
#: Sites whose event pages pages.py can read a description from. Not every
#: host in HOSTS: Eventbrite and the Département answer automated readers
#: with a refusal often enough that they are only read when a time is missing,
#: as before, and never a second time for this.
DESCRIBED = ("explorenicecotedazur.com", "theatres.nice.fr", "anthea-antibes.fr",
             "brocabrac.fr", "panda-events.com")
#: The same description on more pages than this is the site talking about
#: itself, not about an event.
BOILERPLATE_OVER = 5

_MONTHS = {m: i for i, names in enumerate([
    ("janvier", "janv", "january", "jan"), ("fevrier", "fevr", "fev", "february", "feb"),
    ("mars", "march", "mar"), ("avril", "avr", "april", "apr"), ("mai", "may"),
    ("juin", "june", "jun"), ("juillet", "juil", "july", "jul"), ("aout", "august", "aug"),
    ("septembre", "sept", "september", "sep"), ("octobre", "oct", "october"),
    ("novembre", "nov", "november"), ("decembre", "dec", "december")], 1) for m in names}
_MONTH = "|".join(sorted(_MONTHS, key=len, reverse=True))
#: "8 décembre 2026 à 20h30", "21 janv. 2027 à 20:30"
_FR = re.compile(rf"\b(\d{{1,2}})(?:er)?\s+({_MONTH})\.?\s+(20\d\d)\s+a\s+(\d{{1,2}})\s*[h:]\s*(\d{{2}})?(?!\d)")
#: "5 December 2026, from 7.30 pm", "... between 10 am and 6 pm", "... at 2 pm"
#: ... and "friday 1st of january 2027, from 5 pm", which the first version missed.
_EN = re.compile(rf"\b(\d{{1,2}})(?:st|nd|rd|th)?\s+(?:of\s+)?({_MONTH})\s+(20\d\d)\s*,?\s*(?:from|at|between)\s+"
                 r"(noon|\d{1,2})(?:[.:](\d{2}))?\s*(am|pm|a\.m\.?|p\.m\.?)?")
#: One plain start time in a description, for a one-day event.
_DESC = re.compile(r"\b(?:starting at|starts at|begins at|from|at)\s+(\d{1,2})(?:[.:](\d{2}))?\s*(am|pm|a\.m\.?|p\.m\.?)")
_ANY_CLOCK = re.compile(r"\b\d{1,2}(?:[.:]\d{2})?\s*(?:am\b|pm\b|a\.m|p\.m)|\b\d{1,2}\s*h\s*\d{0,2}\b")
_PANDA = re.compile(r"(?:\U0001F557|ouverture des portes\s*:)\D{0,25}(\d{1,2})\s*h\s*(\d{2})?")
_VISITORS = re.compile(r"horaires visiteurs\s+(\d{1,2})\s*h\s*(\d{2})?")
_LD = re.compile(r'<script[^>]+type="?application/ld\+json"?[^>]*>(.*?)</script>', re.S | re.I)

#: The dates a page states, with or without a time: "20 february 2027", and the
#: numeric ranges "from 05/12/2026 to 10/01/2027" / "from 01/12 to 31/12/2026".
_DATE = re.compile(rf"\b(\d{{1,2}})(?:st|nd|rd|th|er)?\s+(?:of\s+)?({_MONTH})\.?\s+(20\d\d)")
_SPAN = re.compile(r"\bfrom (\d{1,2})/(\d{1,2})(?:/(20\d\d))? to (\d{1,2})/(\d{1,2})/(20\d\d)")
_SPAN_WORDS = re.compile(rf"\bfrom [a-z]+ (\d{{1,2}})(?:\s+({_MONTH}))? to [a-z]+ (\d{{1,2}})\s+({_MONTH})\s+(20\d\d)")

ANY = "*"        # a page about one date only: the time holds whatever the date


def _hhmm(h, m=0) -> Optional[str]:
    try:
        h, m = int(h), int(m or 0)
    except (TypeError, ValueError):
        return None
    if not (0 <= h <= 23 and 0 <= m <= 59) or (h, m) == (0, 0):
        return None                                  # midnight means "not given"
    return f"{h:02d}:{m:02d}"


def _ampm(h: str, m: Optional[str], half: Optional[str]) -> Optional[str]:
    if h == "noon":
        return "12:00"
    if not half:
        return None                                  # "from 7" could be either
    hour = int(h)
    if not 1 <= hour <= 12:
        return _hhmm(hour, m) if 13 <= hour <= 23 else None
    hour = hour % 12 + (12 if half.startswith("p") else 0)
    return _hhmm(hour, m)


def _text(html: str) -> str:
    html = re.sub(r"<(script|style)\b.*?</\1>", " ", html, flags=re.S | re.I)
    t = unescape(re.sub(r"<[^>]+>", " ", html))
    return strip_accents(re.sub(r"\s+", " ", t)).lower()


def _walk(x):
    if isinstance(x, dict):
        yield x
        for v in x.values():
            yield from _walk(v)
    elif isinstance(x, list):
        for v in x:
            yield from _walk(v)


def _ld_objects(html: str) -> list[dict]:
    out: list[dict] = []
    for raw in _LD.findall(html):
        try:
            out.extend(o for o in _walk(json.loads(raw.strip())))
        except ValueError:
            continue
    return out


def extract_times(html: str, url: str) -> dict[str, list[str]]:
    """{"2026-12-08": ["20:30"], ...} — every start time the page states, by date."""
    found: dict[str, set[str]] = {}

    def add(day: Optional[str], t: Optional[str]) -> None:
        if day and t:
            found.setdefault(day, set()).add(t)

    def day_of(d, month, y) -> Optional[str]:
        try:
            return date(int(y), _MONTHS[month], int(d)).isoformat()
        except (KeyError, ValueError):
            return None

    host = urlsplit(url).netloc.lower()
    objs = _ld_objects(html)
    for o in objs:
        kind = o.get("@type")
        if not any(str(k).endswith(("Event", "Festival")) for k in (kind if isinstance(kind, list) else [kind])):
            continue
        m = re.match(r"(\d{4}-\d\d-\d\d)T(\d\d):(\d\d)", str(o.get("startDate") or ""))
        if m:
            add(m[1], _hhmm(m[2], m[3]))

    text = _text(html)
    if "anthea" in host:
        # School performances are printed last and are not open to the public.
        # (The menu carries the same two words, so only look past the first date.)
        first = _FR.search(text)
        if first:
            text = text[first.start():].split("representations scolaires")[0]
    if not found or "anthea" in host or "theatres.nice" in host:
        for m in _FR.finditer(text):
            add(day_of(m[1], m[2], m[3]), _hhmm(m[4], m[5]))
    if "explorenice" in host:
        for m in _EN.finditer(text):
            add(day_of(m[1], m[2], m[3]), _ampm(m[4], m[5], m[6]))
        if not found:
            for o in objs:
                desc = strip_accents(str(o.get("description") or "")).lower()
                hits = _DESC.findall(desc)
                # Exactly one clock time in the whole text, or it is a programme.
                if len(hits) == 1 and len(_ANY_CLOCK.findall(desc)) == 1:
                    add(ANY, _ampm(*hits[0]))
                    break
    if not found and "panda-events" in host:
        m = _PANDA.search(text)
        if m:
            add(ANY, _hhmm(m[1], m[2]))
    if not found and "brocabrac" in host:
        m = _VISITORS.search(text)
        if m:
            add(ANY, _hhmm(m[1], m[2]))
    if len(found.get(ANY, ())) > 1:
        found.pop(ANY)
    return {k: sorted(v) for k, v in found.items()}


def _dates_block(html: str) -> str:
    """Explore Nice's "All dates and times" paragraph, as printed."""
    body = re.sub(r"<(script|style)\b.*?</\1>", " ", html, flags=re.S | re.I)
    t = re.sub(r"\s+", " ", unescape(re.sub(r"<[^>]+>", " ", body)))
    m = re.search(r"All dates and times (.*?)(?: Prices | Pricing | Extra information| Free download| Download "
                  r"| Access map| Related to this event| Accessibility| FAQ |$)", t, re.S)
    return m[1].strip()[:900] if m else ""


def extract_hours(html: str, url: str) -> Optional[str]:
    """Opening hours in the page's own words, for something open over many days.
    "On Tuesday between 9.30 am and 12 pm" cannot be squeezed into one time."""
    if "explorenice" not in urlsplit(url).netloc.lower():
        return None
    b = _dates_block(html)
    b = re.sub(r"^From (?:(?! on | between | at ).){3,60}20\d\d,?\s*", "", b)
    b = re.split(r"\s*(?:Except(?:ional closure\(s\))?|Subject to)\b", b, flags=re.I)[0].strip(" .,")
    if not _ANY_CLOCK.search(b.lower()):
        return None
    if len(b) > 200:                                  # whole sentences only
        b = b[:200].rpartition(". ")[0]
    return (b[0].upper() + b[1:]) if len(b) > 5 else None


def extract_days(html: str, url: str) -> list[list[str]]:
    """[[first, last], ...] for every date or range the page states."""
    if "explorenice" not in urlsplit(url).netloc.lower():
        return []
    t = strip_accents(_dates_block(html)).lower()
    out: set[tuple[str, str]] = set()

    def put(y1, m1, d1, y2, m2, d2):
        try:
            a, b = date(int(y1), int(m1), int(d1)), date(int(y2), int(m2), int(d2))
        except ValueError:
            return
        if a > b:
            a = a.replace(year=a.year - 1)
        out.add((a.isoformat(), b.isoformat()))

    for m in _SPAN.finditer(t):
        put(m[3] or m[6], m[2], m[1], m[6], m[5], m[4])
    for m in _SPAN_WORDS.finditer(t):
        put(m[5], _MONTHS[m[2] or m[4]], m[1], m[5], _MONTHS[m[4]], m[3])
    for m in _DATE.finditer(t):
        put(m[3], _MONTHS[m[2]], m[1], m[3], _MONTHS[m[2]], m[1])
    return [list(x) for x in sorted(out)]


_WD = {"monday": 0, "tuesday": 1, "wednesday": 2, "thursday": 3, "friday": 4, "saturday": 5, "sunday": 6}
_WD_NAME = "|".join(_WD)
_WD_RANGE = re.compile(rf"\b({_WD_NAME})s? to ({_WD_NAME})s?\b")
_NUM_DATE = re.compile(r"\b(\d{1,2})/(\d{1,2})/(20\d\d)\b")
_AT = re.compile(r"\b(?:from|at|between)\s+(noon|\d{1,2})(?:[.:](\d{2}))?\s*(am|pm)?(?:\s+and\s+\d{1,2}(?:[.:]\d{2})?\s*(am|pm))?")
#: Said in words we cannot turn into dates. Better a range than invented days.
_UNSURE = re.compile(r"every other|to be confirmed|depending on|all year|(?:first|second|third|last) (?:%s)" % _WD_NAME)


def _weekdays(text: str) -> set[int]:
    out: set[int] = set()
    for a, b in _WD_RANGE.findall(text):
        i = _WD[a]
        while True:
            out.add(i)
            if i == _WD[b]:
                break
            i = (i + 1) % 7
    out |= {_WD[w] for w in re.findall(rf"\b({_WD_NAME})s?\b", _WD_RANGE.sub(" ", text))}
    if re.search(r"\bweekends?\b", text):
        out |= {5, 6}
    return out


def extract_dates(html: str, url: str) -> dict[str, list[str]]:
    """{day: [times]} for every single day the event is on, as Explore Nice prints
    it. "From 01/01 to 17/12/2027, on Friday at 8.30 pm" is each of those Fridays,
    not a year of nights. {} when the page does not say it plainly."""
    if "explorenice" not in urlsplit(url).netloc.lower():
        return {}
    t = strip_accents(_dates_block(html)).lower()
    if not t or _UNSURE.search(t):
        return {}
    out: dict[str, set] = {}
    off: set[str] = set()
    span: Optional[tuple[date, date]] = None

    def num(m) -> Optional[str]:
        try:
            return date(int(m[3]), int(m[2]), int(m[1])).isoformat()
        except ValueError:
            return None

    def clock(text: str) -> list[str]:
        m = _AT.search(text)
        got = _ampm(m[1], m[2], m[3] or m[4]) if m else None
        return [got] if got else []

    for part in re.split(r"\.\s+|\s*->\s*|(?=\bexceptional closure)|(?=\bextra dates?\b)", t):
        if part.startswith("exceptional closure"):
            off |= {d for d in map(num, _NUM_DATE.finditer(part)) if d}
            continue
        if part.startswith("extra date"):
            for d in filter(None, map(num, _NUM_DATE.finditer(part))):
                out.setdefault(d, set())
            continue
        part, _, rest = part.partition("except")
        off |= {d for d in map(num, _NUM_DATE.finditer(rest)) if d}
        found = extract_days(f"<p>All dates and times {part}</p>", url)
        m = _SPAN.search(part) or _SPAN_WORDS.search(part)
        if m:
            ranges = [r for r in found if r[0] != r[1]]
            if len(ranges) != 1:
                return {}
            span = (date.fromisoformat(ranges[0][0]), date.fromisoformat(ranges[0][1]))
            tail = part[m.end():]
            if re.search(r"\bclosed\b", tail):
                return {}
        elif found:                                   # "saturday 12 december 2026, at 9 pm"
            for a, _b in found:
                out.setdefault(a, set()).update(clock(_DATE.sub(" ", part)))
            continue
        elif part.startswith("on ") and span and _weekdays(part):
            tail = part                               # "on sunday at 5 pm", same weeks
        else:
            continue
        want = _weekdays(tail)
        d = span[0]
        while d <= span[1]:
            if not want or d.weekday() in want:
                out.setdefault(d.isoformat(), set()).update(clock(tail))
            d += timedelta(days=1)
    return {d: sorted(ts) for d, ts in sorted(out.items()) if d not in off}


#: A source whose own page could not say is not asked again here: these are the
#: ones where the page is known to carry times.
HOSTS = ("eventbrite.", "theatres.nice.fr", "anthea-antibes.fr", "panda-events.com",
         "brocabrac.fr", "explorenicecotedazur.com", "departement06.fr", "lazonme.fr")


class _Pages(HttpScraper):
    name = "details"
    delay = 0.9

    def fetch(self):                                 # not a listing source
        return iter(())

    def get(self, url, **kw):
        """Like HttpScraper.get, but a 404 is an answer here, not a failure: it
        says the event was taken down."""
        gap = time.monotonic() - self._last
        if gap < self.delay:
            time.sleep(self.delay - gap)
        try:
            r = self.client.get(url, **kw)
        except Exception as e:
            log.warning("details: %s -> %s", url, e)
            return None
        finally:
            self._last = time.monotonic()
        return r if r.status_code < 400 or r.status_code in (404, 410) else None


def _is_gone(r, url: str) -> bool:
    if getattr(r, "status_code", 200) in (404, 410):
        return True
    # A removed Explore Nice event lands on the general agenda, not on a 404.
    # (/evenement/... is the same event in French, which is fine.)
    here, asked = urlsplit(str(r.url)).path.rstrip("/"), urlsplit(url).path.rstrip("/")
    return here != asked and "explorenice" in url and not re.search(r"/(event|evenement)/", here + "/")


def load(conn) -> dict[str, dict]:
    """Every cached page, by address. `desc` is None for a page read before
    descriptions were kept, "" for one that was looked at and had none."""
    try:
        out = {}
        for r in conn.execute("SELECT * FROM event_details"):
            has = set(r.keys())
            out[r["url"]] = {
                "times": json.loads(r["times"] or "{}"), "venue": r["venue"], "seen_on": r["seen_on"],
                "hours": r["hours"], "days": json.loads(r["days"] or "[]"), "gone": bool(r["gone"]),
                "dates": json.loads(r["dates"]) if r["dates"] else None,
                "desc": r["desc"] if "desc" in has else None,
                "price": r["price"] if "price" in has else None,
                "free": bool(r["free"]) if "free" in has else False,
                "place": r["place"] if "place" in has else None,
                "street": r["street"] if "street" in has else None,
            }
        return out
    except Exception as e:                           # an older database: no table yet
        log.warning("details: no cache (%s)", e)
        return {}


def _due(row, cache: dict, today: date) -> bool:
    hit = cache.get(row["url"])
    if hit is None:
        return True
    age = (today - date.fromisoformat(hit["seen_on"])).days
    # A page about a repeating event moves on to its next date, so a time for some
    # OTHER day is as good as none.
    if ANY not in hit["times"] and row["start"] not in hit["times"]:
        return age >= RETRY_DAYS
    soon = row["start"] <= (today + timedelta(days=RECHECK_WITHIN)).isoformat()
    return soon and age >= RECHECK_AFTER


def unlisted(conn, today: Optional[date] = None) -> set[str]:
    """Fingerprints their one and only source has stopped listing.

    Measured against that source's own latest sighting, not today's date, so a
    source that cannot be read this week does not make all its events look dead.
    This alone proves nothing (a listing can be cut short); it only says which
    events are worth asking about on their own page."""
    today = today or date.today()
    rows = conn.execute(
        "SELECT fingerprint, source, sources, last_seen FROM events "
        "WHERE submitted_by IS NULL AND COALESCE(end, start) >= ?", (today.isoformat(),)).fetchall()
    latest: dict[str, str] = {}
    for r in rows:
        latest[r["source"]] = max(latest.get(r["source"], ""), r["last_seen"][:10])
    out = set()
    for r in rows:
        if {s for s in (r["sources"] or r["source"]).split(",") if s} != {r["source"]}:
            continue
        cut = (date.fromisoformat(latest[r["source"]]) - timedelta(days=UNLISTED_DAYS)).isoformat()
        if r["last_seen"][:10] < cut:
            out.add(r["fingerprint"])
    return out


def is_dead(row, cache: dict) -> bool:
    """Call only for an event that is already `unlisted`. Dead when its own page is
    gone, or now states other dates and not this one. Hidden at build, never
    deleted: if the page comes back, so does the event."""
    hit = cache.get(row["url"] or "")
    if not hit:
        return False
    if hit["gone"]:
        return True
    if not hit["days"] or row["end"]:
        return False
    return not any(a <= row["start"] <= b for a, b in hit["days"])


def fetch_missing(conn, budget: int = BUDGET, pages=None, today: Optional[date] = None,
                  desc_budget: int = DESC_BUDGET, deadline: Optional[float] = None,
                  clock=time.monotonic) -> tuple[int, int]:
    """Read up to `budget` event pages for a time, and up to `desc_budget` more
    for a description. Returns (pages read, pages with a time).

    `deadline` is a reading of `clock` after which no further page is asked
    for (see RUN_LIMIT_S). What is left is read another night: nothing is
    recorded for a page that was not read, so it stays due."""
    today = today or date.today()
    cache = load(conn)
    rows = conn.execute(
        "SELECT url, start, end FROM events WHERE approved = 1 AND url LIKE 'http%' "
        "AND (time IS NULL OR time = '' OR time = '00:00') AND COALESCE(end, start) >= ? "
        # One-day events first: those are the ones a missing time hurts. A long
        # run has opening hours, not a start.
        "ORDER BY (end IS NOT NULL), start", (today.isoformat(),)).fetchall()
    todo, seen = [], set()
    # Events their source no longer lists: is the page still there?
    lost = unlisted(conn, today)
    for r in conn.execute("SELECT fingerprint, url, start FROM events WHERE url LIKE 'http%' "
                          "AND COALESCE(end, start) >= ? ORDER BY start", (today.isoformat(),)).fetchall():
        if r["fingerprint"] not in lost or r["url"] in seen or len(todo) >= budget // 2:
            continue
        if not any(h in urlsplit(r["url"]).netloc for h in HOSTS):
            continue
        hit = cache.get(r["url"])
        if hit is None or (today - date.fromisoformat(hit["seen_on"])).days >= RETRY_DAYS:
            seen.add(r["url"])
            todo.append(r["url"])
    # Runs, whether or not they already have a time: only the page says which of
    # those days the thing is actually on.
    for r in conn.execute("SELECT url FROM events WHERE approved = 1 AND url LIKE '%explorenicecotedazur.com%' "
                          "AND end > start AND end >= ? AND category <> 'expo' ORDER BY start",
                          (today.isoformat(),)).fetchall():
        hit = cache.get(r["url"])
        if r["url"] in seen or len(todo) >= budget * 3 // 4:
            continue
        if hit is None or hit["dates"] is None or (today - date.fromisoformat(hit["seen_on"])).days >= RETRY_DAYS:
            seen.add(r["url"])
            todo.append(r["url"])
    for r in rows:
        if r["url"] in seen or not any(h in urlsplit(r["url"]).netloc for h in HOSTS):
            continue
        seen.add(r["url"])
        if _due(r, cache, today):
            todo.append(r["url"])
    todo = todo[:budget]
    # Pages nobody has read for their description yet. Whatever the reason a
    # page is read, everything it says is kept, so one visit settles both.
    queued, more = set(todo), []
    if desc_budget > 0:
        for r in conn.execute(
                "SELECT url FROM events WHERE approved = 1 AND url LIKE 'http%' AND COALESCE(end, start) >= ? "
                "ORDER BY MAX(start, ?), (end IS NOT NULL)", (today.isoformat(), today.isoformat())).fetchall():
            url = r["url"]
            if url in queued or len(more) >= desc_budget:
                continue
            if not any(h in urlsplit(url).netloc for h in DESCRIBED):
                continue
            hit = cache.get(url)
            if hit is not None and hit["gone"]:
                continue
            if hit is None or hit["desc"] is None or (
                    hit["desc"] == "" and (today - date.fromisoformat(hit["seen_on"])).days >= DESC_RETRY_DAYS):
                queued.add(url)
                more.append(url)
    own = pages is None
    pages = pages or _Pages()
    read = hits = 0
    bad: dict[str, int] = {}
    try:
        queue = todo + more
        for i, url in enumerate(queue):
            if deadline is not None and clock() >= deadline:
                log.info("details: out of time, %d page(s) left for another night", len(queue) - i)
                break
            host = urlsplit(url).netloc
            if bad.get(host, 0) >= HOST_GIVE_UP:
                continue
            r = pages.get(url)
            if r is None:
                bad[host] = bad.get(host, 0) + 1     # not stored: try again tomorrow
                continue
            bad[host] = 0
            read += 1
            gone = _is_gone(r, url)
            times = {} if gone else extract_times(r.text, url)
            venue = None
            if "explorenice" in host and not gone:
                venue = _explore_venue(r.text)
            hits += bool(times)
            hours, days = (None, []) if gone else (extract_hours(r.text, url), extract_days(r.text, url))
            dates = {} if gone else extract_dates(r.text, url)
            said = page_facts("" if gone else r.text, url)
            conn.execute("INSERT OR REPLACE INTO event_details (url, times, venue, seen_on, hours, days, gone, dates, "
                         "desc, price, free, place, street) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)",
                         (url, json.dumps(times), venue, today.isoformat(), hours, json.dumps(days), int(gone),
                          json.dumps(dates), describe.cap(said["desc"], describe.MAX_STORED), said["price"],
                          int(said["free"]), said["place"], said["street"]))
            if read % 25 == 0:
                conn.commit()
    except Exception as e:
        log.warning("details: stopped early (%s)", e)
    finally:
        conn.commit()
        if own:
            pages.close()
    return read, hits


def _explore_venue(html: str) -> Optional[str]:
    """The same reading explore_nca does, for events its nightly cap never reached."""
    try:
        from .scrapers.explore_nca import ExploreNCA

        class _One:
            text = html
        probe = ExploreNCA.__new__(ExploreNCA)
        probe.get = lambda url: _One
        return probe._detail("", date.today()).get("venue")
    except Exception:
        return None


def prune(conn) -> None:
    """Forget pages no event points at any more."""
    conn.execute("DELETE FROM event_details WHERE url NOT IN (SELECT url FROM events WHERE url IS NOT NULL)")


#: Pages that print every performance with its hour, so the list is complete.
_LISTS_ALL = ("theatres.nice.fr", "anthea-antibes.fr")


def performances(e: dict, hit: Optional[dict]) -> dict[str, list[str]]:
    """{day: [times]} for a run whose own page lists its days, else {}."""
    start, end = e.get("start", ""), e.get("end") or ""
    if not hit or end <= start:
        return {}
    if hit.get("dates"):
        return hit["dates"]
    if any(h in (e.get("url") or "") for h in _LISTS_ALL):
        shows = {d: ts for d, ts in hit["times"].items() if d != ANY and start <= d <= end}
        # The listing's last night has to be among them, or the page was only
        # partly read and dropping the rest would lose real shows.
        if end in shows:
            return shows
    return {}


def _fold(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", " ", strip_accents(text or "").lower()).strip()


_JOINED = re.compile(r"(?:d['’]|l['’]|de |du |des |à |au |aux |en |sur |sous |lès |et )")


def _fill_facts(e: dict, hit: dict, boilerplate: set) -> None:
    """Description, price and the venue's own name, from the event's page.

    Only ever fills a gap, with one exception: a venue that is the page's place
    name with its street run on behind ("Auditorium Joseph Raybaud Place de la
    République") is the same place written badly, so the name replaces it and
    the street goes where streets go. The database keeps the longer of two
    venue strings, so those would otherwise never heal.
    """
    desc = hit.get("desc") or ""
    if desc and desc not in boilerplate and not e.get("_desc"):
        e["_desc"] = desc
    if not e.get("free") and not e.get("price"):
        if hit.get("free"):
            e["free"] = True
        elif hit.get("price"):
            shown = pricing.tidy(hit["price"])
            if shown:
                e["price"] = shown
    place = (hit.get("place") or "").strip()
    if not place:
        return
    have = e.get("venue") or ""
    tail = ""
    if not have:
        e["venue"] = place
    elif have != place and _fold(have).startswith(_fold(place) + " ") and len(_fold(place)) >= 5:
        # What followed the name. "Domaine skiable d'Auron" goes on with a
        # joining word: that is still the name, and it is left whole. "Salle
        # de Cinéma La Bolline" goes on with the hamlet, which is where it is.
        words = have.split()
        tail = " ".join(words[len(place.split()):]).strip(" ,-–")
        if _JOINED.match(tail):
            return
        e["venue"] = place
    if e.get("venue") != place or e.get("address"):
        return
    from .venues import _address_case
    if hit.get("street") and _fold(hit["street"]) != _fold(place):
        e["address"] = _address_case(hit["street"])
    elif tail and _fold(tail) != _fold(e.get("town") or ""):
        e["address"] = tail


def apply(events: list[dict], cache: dict[str, dict]) -> int:
    """Fill the gaps, in place. Returns how many events gained a time."""
    n = 0
    seen: dict[str, int] = {}
    for hit in cache.values():
        if hit.get("desc"):
            seen[hit["desc"]] = seen.get(hit["desc"], 0) + 1
    boilerplate = {d for d, k in seen.items() if k > BOILERPLATE_OVER}
    for e in events:
        hit = cache.get(e.get("url") or "")
        if not hit:
            continue
        _fill_facts(e, hit, boilerplate)
        if not e.get("venue") and hit.get("venue"):
            e["venue"] = hit["venue"]
        if e.get("time") or e.get("dates"):
            continue
        times, start, end = hit["times"], e.get("start", ""), e.get("end")
        if end and end != start:
            # A run printed at one hour throughout has that hour; a mix has none.
            hours = {t for d, ts in times.items() if d != ANY and start <= d <= end for t in ts}
            got = [hours.pop()] if len(hours) == 1 else []
            if not got:
                # 20:30 on Friday, 16:00 on Sunday: keep each night's own hour.
                shows = {d: ts for d, ts in sorted(times.items()) if d != ANY and start <= d <= end}
                if shows:
                    e["showtimes"] = shows
                elif hit.get("hours"):
                    e["hours"] = opening.tidy(hit["hours"]) or hit["hours"]
        else:
            got = times.get(start) or times.get(ANY) or []
        if not got:
            continue
        e["time"] = got[0]
        n += 1
        if len(got) > 1:
            also = "also " + ", ".join(got[1:4])
            e["note"] = f"{e['note']} · {also}" if e.get("note") else also[0].upper() + also[1:]
    return n
