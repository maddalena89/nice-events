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

from .models import strip_accents
from .scrapers.base import HttpScraper

log = logging.getLogger(__name__)

#: Pages read per nightly run: about a second each, soonest event first.
BUDGET = 200
#: A page that showed no time is looked at again after this long; organisers
#: often publish the hour late.
RETRY_DAYS = 10
#: A known time is checked once more when its event is this close.
RECHECK_WITHIN, RECHECK_AFTER = 4, 7
#: One host failing this many times in a row is left alone until tomorrow.
HOST_GIVE_UP = 4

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
_EN = re.compile(rf"\b(\d{{1,2}})\s+({_MONTH})\s+(20\d\d)\s*,?\s*(?:from|at|between)\s+"
                 r"(noon|\d{1,2})(?:[.:](\d{2}))?\s*(am|pm|a\.m\.?|p\.m\.?)?")
#: One plain start time in a description, for a one-day event.
_DESC = re.compile(r"\b(?:starting at|starts at|begins at|from|at)\s+(\d{1,2})(?:[.:](\d{2}))?\s*(am|pm|a\.m\.?|p\.m\.?)")
_ANY_CLOCK = re.compile(r"\b\d{1,2}(?:[.:]\d{2})?\s*(?:am\b|pm\b|a\.m|p\.m)|\b\d{1,2}\s*h\s*\d{0,2}\b")
_PANDA = re.compile(r"(?:\U0001F557|ouverture des portes\s*:)\D{0,25}(\d{1,2})\s*h\s*(\d{2})?")
_VISITORS = re.compile(r"horaires visiteurs\s+(\d{1,2})\s*h\s*(\d{2})?")
_LD = re.compile(r'<script[^>]+type="?application/ld\+json"?[^>]*>(.*?)</script>', re.S | re.I)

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


#: A source whose own page could not say is not asked again here: these are the
#: ones where the page is known to carry times.
HOSTS = ("eventbrite.", "theatres.nice.fr", "anthea-antibes.fr", "panda-events.com",
         "brocabrac.fr", "explorenicecotedazur.com", "departement06.fr", "lazonme.fr")


class _Pages(HttpScraper):
    name = "details"
    delay = 0.9

    def fetch(self):                                 # not a listing source
        return iter(())


def load(conn) -> dict[str, dict]:
    try:
        return {r["url"]: {"times": json.loads(r["times"] or "{}"), "venue": r["venue"], "seen_on": r["seen_on"]}
                for r in conn.execute("SELECT url, times, venue, seen_on FROM event_details")}
    except Exception as e:                           # an older database: no table yet
        log.warning("details: no cache (%s)", e)
        return {}


def _due(row, cache: dict, today: date) -> bool:
    hit = cache.get(row["url"])
    if hit is None:
        return True
    age = (today - date.fromisoformat(hit["seen_on"])).days
    if not hit["times"]:
        return age >= RETRY_DAYS
    soon = row["start"] <= (today + timedelta(days=RECHECK_WITHIN)).isoformat()
    return soon and age >= RECHECK_AFTER


def fetch_missing(conn, budget: int = BUDGET, pages=None, today: Optional[date] = None) -> tuple[int, int]:
    """Read up to `budget` event pages. Returns (pages read, pages with a time)."""
    today = today or date.today()
    cache = load(conn)
    rows = conn.execute(
        "SELECT url, start, end FROM events WHERE approved = 1 AND url LIKE 'http%' "
        "AND (time IS NULL OR time = '' OR time = '00:00') AND COALESCE(end, start) >= ? "
        # One-day events first: those are the ones a missing time hurts. A long
        # run has opening hours, not a start.
        "ORDER BY (end IS NOT NULL), start", (today.isoformat(),)).fetchall()
    todo, seen = [], set()
    for r in rows:
        if r["url"] in seen or not any(h in urlsplit(r["url"]).netloc for h in HOSTS):
            continue
        seen.add(r["url"])
        if _due(r, cache, today):
            todo.append(r["url"])
    own = pages is None
    pages = pages or _Pages()
    read = hits = 0
    bad: dict[str, int] = {}
    try:
        for url in todo[:budget]:
            host = urlsplit(url).netloc
            if bad.get(host, 0) >= HOST_GIVE_UP:
                continue
            r = pages.get(url)
            if r is None:
                bad[host] = bad.get(host, 0) + 1     # not stored: try again tomorrow
                continue
            bad[host] = 0
            read += 1
            # A removed Explore Nice event lands on a general page, not a 404.
            gone = urlsplit(str(r.url)).path.rstrip("/") != urlsplit(url).path.rstrip("/") and "/event" not in str(r.url)
            times = {} if gone else extract_times(r.text, url)
            venue = None
            if "explorenice" in host and not gone:
                venue = _explore_venue(r.text)
            hits += bool(times)
            conn.execute("INSERT OR REPLACE INTO event_details (url, times, venue, seen_on) VALUES (?,?,?,?)",
                         (url, json.dumps(times), venue, today.isoformat()))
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


def apply(events: list[dict], cache: dict[str, dict]) -> int:
    """Fill the gaps, in place. Returns how many events gained a time."""
    n = 0
    for e in events:
        hit = cache.get(e.get("url") or "")
        if not hit:
            continue
        if not e.get("venue") and hit.get("venue"):
            e["venue"] = hit["venue"]
        if e.get("time"):
            continue
        times, start, end = hit["times"], e.get("start", ""), e.get("end")
        if end and end != start:
            # A run printed at one hour throughout has that hour; a mix has none.
            hours = {t for d, ts in times.items() if d != ANY and start <= d <= end for t in ts}
            got = [hours.pop()] if len(hours) == 1 else []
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
