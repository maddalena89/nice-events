"""One schema.org description of an event, used everywhere.

There were two copies, one in site.py for the home page and one in landing.py
for the town and category pages, each with a comment saying it mirrored the
other. They drifted anyway: the landing copy lost the start time, then the
online branch, then the street address. This is the only one now.

Only facts the database actually holds. Nothing is inferred to make the markup
look richer: a wrong price or a made-up organiser is worse than an absent one,
both for the reader and for the site's standing with a search engine.
"""
from __future__ import annotations

from datetime import date
from typing import Optional

from .models import ld_datetime


def address_ld(town: Optional[str], street: Optional[str] = None) -> dict:
    """A PostalAddress. Monaco is a country of its own: it was being published
    as a town in the Alpes-Maritimes, France, which is simply wrong."""
    town = town or "Nice"
    out = {"@type": "PostalAddress"}
    if street:
        out["streetAddress"] = street
    out["addressLocality"] = town
    if town == "Monaco":
        out["addressCountry"] = "MC"
    else:
        out["addressRegion"] = "Alpes-Maritimes"
        out["addressCountry"] = "FR"
    return out


def event_ld(e: dict, base: str, today: Optional[date] = None) -> dict:
    """One schema.org/Event object."""
    start, time = e["start"], e.get("time")
    shows = e.get("showtimes") or {}
    dates = e.get("dates")
    if dates:
        # A play on set nights: the next one, not a first night long gone.
        now = (today or date.today()).isoformat()
        start = next((d for d in sorted(dates) if d >= now), start)
        time = (shows.get(start) or [time])[0]
    ld: dict = {
        "@type": "Event",
        "name": e.get("title", ""),
        "startDate": ld_datetime(start, time or next(iter(shows.get(start, [])), None)),
        "eventStatus": "https://schema.org/EventCancelled" if e.get("cancelled")
                       else "https://schema.org/EventScheduled",
    }
    # Only a genuinely LATER end date. Some rows carry end == start, and emitting
    # that as a bare date next to a timed start ("…T17:30+02:00" ending
    # "2026-08-06") reads as an event finishing at midnight before it began —
    # invalid, and Search Console rejects the item for it. And none at all for a
    # show on set nights: an end date says it is on without a break until then.
    if e.get("end") and e["end"] > e["start"] and not dates:
        ld["endDate"] = ld_datetime(e["end"], None)

    if e.get("online"):
        ld["eventAttendanceMode"] = "https://schema.org/OnlineEventAttendanceMode"
        ld["location"] = {"@type": "VirtualLocation",
                          "url": e.get("url") or (base + "/" if base else "")}
    else:
        ld["eventAttendanceMode"] = "https://schema.org/OfflineEventAttendanceMode"
        ld["location"] = {
            "@type": "Place",
            # Google rejects a Place with no name, so the town stands in.
            "name": e.get("venue") or e.get("town") or "Alpes-Maritimes",
            "address": address_ld(e.get("town"), e.get("address")),
        }

    if e.get("note"):
        ld["description"] = e["note"]
    if base and e.get("slug"):
        # Where this event lives on THIS site. Deliberately the resolved query
        # form rather than the pretty /slug short link: the short link is served
        # by 404.html and bounces via JavaScript, and pointing a crawler at a
        # redirect chain is a good way to have the markup quietly ignored.
        ld["url"] = f"{base}/?e={e['slug']}"
    img = e.get("image")
    if isinstance(img, str) and img.startswith("http"):
        ld["image"] = img
    if e.get("free"):
        ld["isAccessibleForFree"] = True
    return ld
