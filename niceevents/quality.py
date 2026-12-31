"""Which listings are missing something a reader needs, and whose they are.

A listing with no time, no venue or no link still looks like a listing. It
takes up a row, it has a title and a town, and nobody notices that the one
thing they needed — when to turn up — is not there until they have tapped
through to find out. The page already says so on the event itself ("Time not
given"). What was missing was any way to SEE how many there are and where they
come from, so a source that stops publishing times looks exactly like a source
that is working.

This writes dist/quality.json next to sources.json at every build. It changes
nothing on the page and drops nothing from the feed: an event with a gap is
still an event, and on this site a missing concert is worse than a concert
without a time. It is a report, for whoever looks after the site and for the
daily health check, in three parts:

  missing     how many listings lack each thing, across the whole feed
  by_source   the same, per source, so a regression has an owner
  soon        the listings in the next 14 days with a gap worth closing by
              hand: no time, no venue or no link. These are the ones somebody
              is about to act on.

What counts as a gap is deliberately narrow, so the numbers mean something:

  time   a single-day event with no start time. An exhibition or a run of
         several days has opening hours, not a start, and is not counted.
  venue  an in-person event with no venue. Online events have none to give.
  link   no page to check the details on.
  price  neither a price nor "free". Reported, but never listed under `soon`:
         most sources simply do not publish it, so it is the normal case.

Since 31 Dec 2026 it also counts descriptions, the same way and for the same
reason: a source that stops publishing them should show up as a number with a
name on it. Under `descriptions`: `without` is a listing with no line under
its title at all, `full` is how many have a longer text to open
(descriptions.json); each source's row carries the same two. Neither puts a
listing on the `soon` list.
"""
from __future__ import annotations

from datetime import date, datetime, timedelta, timezone
from typing import Optional

#: How far ahead a gap is worth chasing by hand.
SOON_DAYS = 14
#: The gaps that put a listing on the `soon` list.
_CHASE = ("time", "venue", "link")


def gaps(e: dict) -> list[str]:
    """What one listing is missing, in the order a reader would feel it."""
    out: list[str] = []
    single_day = (e.get("end") or e["start"]) == e["start"]
    if single_day and not e.get("time") and not e.get("showtimes") and not e.get("hours") \
            and not e.get("cancelled"):
        out.append("time")
    if not e.get("online") and not e.get("venue"):
        out.append("venue")
    if not e.get("url"):
        out.append("link")
    if not e.get("free") and not e.get("price"):
        out.append("price")
    return out


def report(events: list[dict], today: Optional[date] = None,
           descriptions: Optional[dict] = None) -> dict:
    today = today or date.today()
    horizon = (today + timedelta(days=SOON_DAYS)).isoformat()
    total = {"time": 0, "venue": 0, "link": 0, "price": 0}
    descriptions = descriptions or {}
    no_line = with_full = 0
    by_source: dict[str, dict] = {}
    soon: list[dict] = []
    complete = 0

    for e in events:
        g = gaps(e)
        chase = [x for x in g if x in _CHASE]
        if not chase:
            complete += 1
        src = (e.get("source") or "unknown").split(":")[0]
        row = by_source.setdefault(src, {"events": 0, "time": 0, "venue": 0, "link": 0, "price": 0,
                                         "description": 0, "full": 0})
        row["events"] += 1
        for x in g:
            total[x] += 1
            row[x] += 1
        if not e.get("note"):
            no_line += 1
            row["description"] += 1
        if e.get("fingerprint") in descriptions:
            with_full += 1
            row["full"] += 1
        if chase and e["start"] <= horizon and (e.get("end") or e["start"]) >= today.isoformat():
            soon.append({
                "title": e.get("title", ""), "start": e["start"], "town": e.get("town", ""),
                "source": src, "missing": chase, "url": e.get("url"),
            })

    soon.sort(key=lambda r: (r["start"], r["title"]))
    return {
        "generated": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "events": len(events),
        "complete": complete,
        "missing": total,
        # Kept out of `missing` on purpose: that block is the four gaps a
        # reader feels on the row, and other tools read it by name.
        "descriptions": {"with": len(events) - no_line, "without": no_line, "full": with_full},
        "by_source": dict(sorted(by_source.items(), key=lambda kv: -kv[1]["events"])),
        "soon_days": SOON_DAYS,
        "soon": soon,
    }


def summary(rep: dict) -> str:
    """One line for the build log."""
    m, n = rep["missing"], rep["events"]
    return (f"  {rep['complete']} of {n} listings have a time, a venue and a link; "
            f"missing: time {m['time']}, venue {m['venue']}, link {m['link']} "
            f"({len(rep['soon'])} of them in the next {rep['soon_days']} days)\n"
            f"  {rep['descriptions']['with']} of {n} have a description, "
            f"{rep['descriptions']['full']} a longer text to open; "
            f"{n - m['price']} say what they cost")
