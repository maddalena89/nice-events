"""Town and category landing pages.

WHY THESE EXIST
---------------
The site is one page. That page is good at being a page and hopeless at being
found: there is exactly one URL, so there is exactly one thing Google can rank,
and it has to rank for everything at once. Nobody searches "what's on in Nice
and the Alpes-Maritimes" — they search "brocante Antibes", "que faire à Nice ce
week-end", "milonga Nice". A query like that needs a page *about* that, and
until now none existed.

So: one page per town and one per category, each with its own title, heading,
description, canonical URL and structured data, listing the real events and
linking back to the app. They are rendered as plain server-side HTML rather than
the app's JavaScript feed — a crawler reads the listings on the first visit
without having to execute anything.

Deliberately NOT a page per town-and-category pair. That is 33 x 11 = 363 mostly
empty combinations, and a wall of near-identical thin pages is the classic
doorway-page pattern search engines penalise. Towns and categories separately
are real pages with real content on them.

The whole thing is derived from the same event dicts the home page renders, so
a listing can never say one thing here and another there.
"""
from __future__ import annotations

import json
import os
from datetime import date, timedelta
from pathlib import Path
from typing import Optional

from jinja2 import Environment, FileSystemLoader

from .models import DISPLAY_CATEGORIES, ld_datetime, slugify

#: A town needs at least this many upcoming events to earn a page. Below it the
#: page would be two lines of content — thin, unrankable, and a slightly spammy
#: signal in bulk. Those towns stay findable via the home page filter.
MIN_TOWN_EVENTS = 5

#: Landing pages cover the near future only. "What's on in Antibes" answering
#: with something 18 months out is not what the question meant, and the whole
#: page stays small enough to load instantly.
WINDOW_DAYS = 90

#: Hard ceiling per page, after the window. Only Nice ever reaches it.
MAX_ROWS = 250

#: How many of those rows get schema.org markup. Marking up all 250 put 149KB of
#: JSON-LD on the Nice page — more bytes than the page itself, for diminishing
#: return: search engines surface a handful of events from any one page. The
#: capped set is the FIRST rows, i.e. the soonest events, which are the ones
#: worth surfacing. Marking up a subset of what is visible is fine; the rule
#: that matters is never marking up something that is NOT on the page.
MAX_JSONLD = 100

#: Words that mean "this is a building, not a commune". Some sources publish only
#: a venue in their location line, so a venue name reaches us in `town` and would
#: otherwise earn a landing page headed "What's on in Espace Laure Ecard".
#: Scrapers fix this at source where they can (see scrapers/departement06.py);
#: this is the backstop, and it only ever costs a landing page, never a listing.
_VENUE_WORDS = {
    "espace", "salle", "theatre", "théâtre", "centre", "center", "parc", "musee",
    "musée", "chateau", "château", "palais", "stade", "mediatheque", "médiathèque",
    "bibliotheque", "bibliothèque", "complexe", "halle", "gymnase", "chapelle",
    "eglise", "église", "ecole", "école", "villa", "domaine", "hotel", "hôtel",
    "cinema", "cinéma", "galerie", "conservatoire", "auditorium", "forum", "stand",
}


def _looks_like_commune(town: str) -> bool:
    """True unless the name is obviously a building rather than a place.

    Only the FIRST word is tested. Communes here really are called things like
    "Villeneuve-Loubet" and "La Colmiane", and a commune whose name merely
    contains one of these words mid-string ("Saint-Martin-du-Var") must not be
    thrown away — but nothing in the 06 is a commune *beginning* with "Salle" or
    "Espace".
    """
    first = slugify(town).split("-")[0]
    return bool(first) and first not in {slugify(w) for w in _VENUE_WORDS}

#: The French phrasing for each category — the words people round here actually
#: type. These go in the visible copy and the meta description, not into a
#: hidden keyword dump: same words, honest placement.
CAT_FR = {
    "marche": "brocantes, vide-greniers, foires et fêtes de village",
    "danse": "tango, milongas, salsa, bachata, kizomba, swing et lindy hop",
    "concert": "concerts, jazz, musique live et festivals",
    "expo": "expositions, musées, galeries et vernissages",
    "scene": "théâtre, spectacles, opéra et humour",
    "visite": "visites guidées, patrimoine et balades",
    "atelier": "ateliers, stages et conférences",
    "business": "conférences tech, IA, startups et networking",
    "social": "rencontres, soirées expat et échanges linguistiques",
    "sport": "sport, courses, randonnées et yoga",
    "autre": "clubs, soirées, cinéma et le reste",
}

#: The words people type that the chip's own name does not contain.
#:
#: The chips are short on purpose and stay that way — "Tango & dance" reads well
#: on a button. But nobody searches "tango and dance": they search salsa, or
#: bachata, or lindy hop, and a page whose title and text never say those words
#: cannot answer them. So the page says them.
#:
#: These are DESCRIPTIONS, not a keyword dump. Every term here has to be a thing
#: the page genuinely lists — salsa is here because there are salsa nights in
#: the feed — and every one of them appears in text a reader sees, not hidden in
#: a meta tag. A term that stops being true should be deleted.
#: The <title>, which is a different job from the body copy. A search result
#: shows roughly sixty characters and cuts the rest, so this is a short natural
#: phrase, not the full list — the long version below would be truncated exactly
#: where the useful words start. It also has to read like a sentence a person
#: wrote, because it is the first thing anyone sees of the page.
CAT_TITLE = {
    "danse": "Tango, salsa & dance",
    "concert": "Concerts, jazz & live music",
    "marche": "Brocantes, vide-greniers & fêtes",
    "expo": "Exhibitions, museums & galleries",
    "scene": "Theatre, opera & comedy",
    "visite": "Guided visits & heritage walks",
    "atelier": "Talks, lectures & workshops",
    "business": "Tech, AI & business events",
    "social": "Expat meetups & language exchange",
    "sport": "Sport, running & hiking",
    "autre": "Club nights, DJ sets & cinema",
}

CAT_ALSO = {
    "danse": "salsa, bachata, kizomba, swing and lindy hop",
    "concert": "jazz, live music and gigs",
    "marche": "vide-greniers, flea markets and village fêtes",
    "expo": "museums, galleries and vernissages",
    "scene": "theatre, opera and comedy",
    "visite": "heritage walks and guided tours",
    # No "talks" here: the chip is already called "Talks & workshops", and
    # repeating it made the title read "Talks & workshops, talks, lectures…".
    "atelier": "lectures, conférences and masterclasses",
    "business": "startups, networking, AI and tech meetups",
    "social": "expat meetups and language exchanges",
    "sport": "running, hiking and yoga",
    "autre": "club nights, DJ sets and cinema",
}

#: URL slug per category. Fixed and readable rather than derived, because these
#: are public URLs: renaming a category label must not silently move a page that
#: search engines have already indexed.
CAT_SLUG = {
    "marche": "brocantes-and-fetes",
    "danse": "tango-and-dance",
    "concert": "concerts",
    "expo": "exhibitions",
    "scene": "stage-and-theatre",
    "visite": "guided-visits",
    "atelier": "workshops",
    "business": "business-tech-and-ai",
    "social": "social-and-expat",
    "sport": "sport",
    "autre": "clubs-and-other",
}

#: Path segments a generated page owns. Event short links (whatsonnice.com/<slug>)
#: live in the same root namespace, so an event whose title slugified to
#: "concerts" would be shadowed by the category page and its short link would
#: quietly stop working. site.py feeds this to _assign_slugs to keep them apart.
RESERVED_SLUGS = set(CAT_SLUG.values()) | {"in", "privacy", "sitemap", "robots"}


def _fmt_day(d: date) -> str:
    day = d.strftime("%-d") if hasattr(d, "strftime") else str(d.day)
    return f"{d.strftime('%A')} {day} {d.strftime('%B')}"


def _fmt_until(end: str | None) -> str:
    """"until 5 Oct" for a run with a closing date, "on now" for an open-ended
    one. A bare "until" with nothing after it is what the column showed before,
    and it reads like a truncated sentence."""
    if not end:
        return "on now"
    d = date.fromisoformat(end)
    day = d.strftime("%-d") if os.name != "nt" else d.strftime("%d")
    return f"until {day} {d.strftime('%b')}"


def _display_cat(e: dict) -> str:
    """Home page folds "brocante" into "marche"; _row_to_dict has already done
    that remap by the time we see these dicts, but be defensive — a stray
    "brocante" here would silently vanish from every category page."""
    c = e.get("category") or "autre"
    return "marche" if c == "brocante" else c


def _split_ongoing(events: list[dict], today: str) -> tuple[list[dict], list[dict]]:
    """Separate "already running" from "starts later".

    A three-week exhibition that opened in June is still on today, but bucketing
    it under its start date puts a June heading at the top of a page about what
    is on now — which reads as a stale page, and buries the things that have not
    started yet. The home page solves this with its own standing-exhibitions
    section; this is the same idea in a plainer shape.
    """
    ongoing = [e for e in events if e["start"] < today]
    # Soonest to close first: "catch it before it goes" is the useful order for
    # a run that is already open. Copied, never mutated — these dicts are the
    # same objects the home page renders.
    ongoing.sort(key=lambda e: (e.get("end") or e["start"], e.get("title", "")))
    ongoing = [{**e, "until": _fmt_until(e.get("end"))} for e in ongoing]
    return ongoing, [e for e in events if e["start"] >= today]


def _group_by_day(events: list[dict]) -> list[tuple[dict, list[dict]]]:
    """Group into (day, events) in date order, using each event's start date.

    Multi-day runs are listed once, on the day they open — not stamped onto
    every date they cover. A three-week exhibition repeated across 21 headings
    is what made the old feed unreadable.
    """
    buckets: dict[str, list[dict]] = {}
    for e in events:
        buckets.setdefault(e["start"], []).append(e)
    out = []
    for iso in sorted(buckets):
        d = date.fromisoformat(iso)
        items = sorted(buckets[iso], key=lambda e: (e.get("time") or "99:99", e.get("title", "")))
        out.append(({"label": _fmt_day(d), "year": d.strftime("%Y")}, items))
    return out


def _event_ld(e: dict, base: str) -> dict:
    """One schema.org Event. Mirrors site._event_ld's shape deliberately: two
    different descriptions of the same event in two different vocabularies is
    how you end up with Google trusting neither."""
    ld: dict = {
        "@type": "Event",
        "name": e.get("title", ""),
        # A bare date here said every event was an all-day thing: 100 marked-up
        # events on /concerts/ and 14 on /in/vence/ had no time at all, while
        # the home page timed 139 of 150 and the database holds a time for
        # 1,834 of 2,057. Same helper as site.py now, out of models.py.
        "startDate": ld_datetime(e["start"], e.get("time") or
                                 next(iter((e.get("showtimes") or {}).get(e["start"], [])), None)),
        "eventStatus": "https://schema.org/EventCancelled" if e.get("cancelled")
                       else "https://schema.org/EventScheduled",
    }
    if e.get("online"):
        # There was no online branch at all, so /business-tech-and-ai/ told
        # Google that 16 webinars take place at a street address in the
        # Alpes-Maritimes.
        ld["eventAttendanceMode"] = "https://schema.org/OnlineEventAttendanceMode"
        ld["location"] = {"@type": "VirtualLocation",
                          "url": e.get("url") or (base + "/" if base else "")}
    else:
        ld["eventAttendanceMode"] = "https://schema.org/OfflineEventAttendanceMode"
        ld["location"] = {
            "@type": "Place",
            "name": e.get("venue") or e.get("town") or "Alpes-Maritimes",
            "address": {
                "@type": "PostalAddress",
                "addressLocality": e.get("town") or "Nice",
                "addressRegion": "Alpes-Maritimes",
                "addressCountry": "FR",
            },
        }
    # Only a genuinely later end, as site.py does: end == start emitted next to
    # a timed start reads as an event that finished before it began.
    if e.get("end") and e["end"] > e["start"]:
        ld["endDate"] = ld_datetime(e["end"], None)
    if e.get("note"):
        ld["description"] = e["note"]
    if e.get("free"):
        ld["isAccessibleForFree"] = True
    if base and e.get("slug"):
        ld["url"] = f"{base}/?e={e['slug']}"
    return ld


def _page_ld(page_url: str, name: str, description: str, events: list[dict], base: str) -> str:
    """An ItemList describing this page, with the events inline as list items.

    ItemList rather than a bare array of Events because that is what this page
    IS — an ordered list of things, in a stated order. It also gives the events
    a position, which is the difference between "here are some events" and "here
    is the 3rd of 40 events on this page".
    """
    doc = {
        "@context": "https://schema.org",
        "@type": "ItemList",
        "name": name,
        "description": description,
        "url": page_url,
        "numberOfItems": len(events),
        "itemListOrder": "https://schema.org/ItemListOrderAscending",
        "itemListElement": [
            {"@type": "ListItem", "position": i, "item": _event_ld(e, base)}
            for i, e in enumerate(events, 1)
        ],
    }
    blob = json.dumps(doc, ensure_ascii=False, separators=(",", ":"))
    # Same escaping as site.py: a "</script>" inside any title would otherwise
    # close this block early and spill JSON onto the page.
    return blob.replace("<", "\\u003c").replace(">", "\\u003e").replace("&", "\\u0026")


def _plural(n: int, one: str, many: str) -> str:
    return one if n == 1 else many


#: Pages for WHEN, not what or where. These are the words people actually type
#: — "que faire à nice ce week-end" is a far commoner search than any category
#: name — and until now the site had no page about any of them, only a home page
#: that answers everything at once and therefore ranks for nothing in
#: particular. French slugs on purpose: the French phrasing is what gets typed
#: here, and the pages themselves read in both languages like the rest of the
#: site. Their content changes every single day, which is exactly the freshness
#: an events site should be showing.
WHEN_PAGES = [
    {"key": "tonight",  "slug": "ce-soir",       "name": "Tonight",
     "fr": "Que faire à Nice ce soir",      "en": "What's on in Nice tonight"},
    {"key": "today",    "slug": "aujourd-hui",   "name": "Today",
     "fr": "Que faire à Nice aujourd'hui",  "en": "What's on in Nice today"},
    {"key": "weekend",  "slug": "ce-week-end",   "name": "This weekend",
     "fr": "Que faire à Nice ce week-end",  "en": "What's on in Nice this weekend"},
    {"key": "week",     "slug": "cette-semaine", "name": "This week",
     "fr": "Que faire à Nice cette semaine", "en": "What's on in Nice this week"},
    {"key": "free",     "slug": "gratuit",       "name": "Free",
     "fr": "Que faire à Nice gratuitement", "en": "Free things to do in Nice"},
]

#: An evening starts here. Earlier than this is an afternoon, whatever the
#: listing calls it.
EVENING_FROM = "17:00"


def _weekend(today: date) -> tuple[str, str]:
    """The coming Saturday and Sunday. On a Saturday or Sunday, this one."""
    ahead = (5 - today.weekday()) % 7          # Monday is 0, Saturday is 5
    sat = today + timedelta(days=ahead)
    if today.weekday() == 6:                   # Sunday: the weekend is today
        sat = today - timedelta(days=1)
    return sat.isoformat(), (sat + timedelta(days=1)).isoformat()


def on_day(e: dict, day: str) -> bool:
    """Is this event actually on, on this day?

    The same three-part test the home page applies, and it has to stay the same
    test. This used to be a bare span check — start <= day <= end — while the
    page itself honoured both `dates` (a run on separate nights, grouped at
    build time) and `days` (a weekly series). So /ce-week-end/ advertised a
    comedy club that plays two nights six weeks apart as on every weekend in
    between, while the home page, two clicks away, correctly said "2 nights ·
    next 13 Jan". One site giving two answers about the same night is worse
    than either answer on its own.

    Exported, not private: site.week_count imports it so the headline number
    agrees with the pages too.
    """
    dates = e.get("dates")
    if dates:
        if day not in dates:
            return False
    else:
        start = e.get("start", "")
        if not (start <= day <= (e.get("end") or start)):
            return False
    days = e.get("days")                       # weekly series: Monday is 0
    if days:
        return date.fromisoformat(day).weekday() in days
    return True


_on_day = on_day        # the name the rest of this module has always used


def _time_on(e: dict, day: str) -> str:
    return ((e.get("showtimes") or {}).get(day) or [e.get("time") or ""])[0]


def _placed(e: dict, days: list[str]) -> Optional[dict]:
    """The event as a page about `days` should list it, or None if it is not on.
    A show with set dates sits under the first of ITS dates in that window."""
    on = [d for d in days if _on_day(e, d)]
    if not on:
        return None
    if e.get("dates") or e.get("days"):
        return {**e, "start": on[0], "time": _time_on(e, on[0])}
    return e


def collect_when(events: list[dict], today: Optional[date] = None) -> list[dict]:
    """The when-pages, with the events each one is about.

    A page with nothing on it is not built: an empty "tonight" in February says
    nothing true about Nice, and an empty page is worse than no page.
    """
    today = today or date.today()
    t = today.isoformat()
    sat, sun = _weekend(today)
    week = [(today + timedelta(days=i)).isoformat() for i in range(8)]
    live = [e for e in events if not e.get("online") and not e.get("cancelled")]

    def on(days, keep=lambda e: True):
        placed = (_placed(e, days) for e in live)
        return [e for e in placed if e and keep(e)]

    def pick(key):
        if key == "tonight":
            return on([t], lambda e: _time_on(e, t) >= EVENING_FROM)
        if key == "today":
            return on([t])
        if key == "weekend":
            return on(sorted({sat, sun}))
        if key == "week":
            return on(week)
        if key == "free":
            return on(week, lambda e: e.get("free"))
        return []

    out = []
    for spec in WHEN_PAGES:
        evs = pick(spec["key"])
        if len(evs) < 3:                       # too thin to be worth a page today
            continue
        out.append({"kind": "when", "key": spec["key"], "name": spec["name"],
                    "path": f"/{spec['slug']}/", "events": evs,
                    "fr": spec["fr"], "en": spec["en"],
                    "dates": {"today": t, "sat": sat, "sun": sun}})
    return out


def collect(events: list[dict],
            known_towns: Optional[dict[str, str]] = None) -> tuple[list[dict], list[dict]]:
    """Work out which town and category pages to build, biggest first.

    Only non-online events count towards a town: "Online" is a format, not a
    place, and a town page for it would be nonsense.

    `known_towns` (slug -> name) is every town page published before today. A
    town that has fallen below the threshold since keeps its page, marked
    `thin`: it is rendered and served, but left out of the nav and the sitemap
    until it has something on again. Dropping the page instead turned
    /in/menton/ into a 404 the day Menton had four events rather than five —
    breaking a URL Google had indexed and llms.txt advertises.
    """
    horizon = (date.today() + timedelta(days=WINDOW_DAYS)).isoformat()
    live = [e for e in events if e.get("start", "") <= horizon]

    towns: dict[str, list[dict]] = {}
    for e in live:
        if e.get("online"):
            continue
        towns.setdefault(e["town"], []).append(e)

    cats: dict[str, list[dict]] = {}
    for e in live:
        # Under every category the event belongs to, not only its primary one, so
        # a guided visit of an exhibition is on /exhibitions/ AND /guided-visits/.
        for c in (e.get("tags") or [_display_cat(e)]):
            cats.setdefault("marche" if c == "brocante" else c, []).append(e)

    town_pages = [
        {"kind": "town", "key": t, "name": t, "path": f"/in/{slugify(t)}/",
         "events": evs, "thin": False}
        for t, evs in towns.items()
        if len(evs) >= MIN_TOWN_EVENTS and slugify(t) and _looks_like_commune(t)
    ]
    town_pages.sort(key=lambda p: (-len(p["events"]), p["name"]))

    # Pages that earned their place on an earlier day and must not 404 now.
    # They carry whatever that town has today, which may well be nothing.
    live_slugs = {p["path"].strip("/").split("/")[-1] for p in town_pages}
    by_slug = {slugify(t): evs for t, evs in towns.items() if slugify(t)}
    kept = [
        {"kind": "town", "key": name, "name": name, "path": f"/in/{slug}/",
         "events": by_slug.get(slug, []), "thin": True}
        for slug, name in sorted((known_towns or {}).items())
        if slug not in live_slugs
    ]
    kept.sort(key=lambda p: (-len(p["events"]), p["name"]))
    town_pages += kept

    cat_pages = [
        {"kind": "cat", "key": k, "name": DISPLAY_CATEGORIES.get(k, k),
         "path": f"/{CAT_SLUG[k]}/", "events": evs}
        for k, evs in cats.items()
        if k in CAT_SLUG
    ]
    cat_pages.sort(key=lambda p: (-len(p["events"]), p["name"]))
    return town_pages, cat_pages


#: How many town links to show in a cross-link block. A footer listing all 31
#: dilutes every one of them and starts to read as a link farm; the busiest
#: dozen are the ones anyone actually wants, and the rest stay one hop away via
#: any landing page's own "By town" list.
NAV_TOWNS = 12


def when_links(when_pages: list[dict]) -> list[dict]:
    """The when-pages as nav entries, in the order they read as a day: tonight,
    today, this weekend, this week, free."""
    order = [w["key"] for w in WHEN_PAGES]
    return [{"name": p["name"], "path": p["path"], "count": len(p["events"])}
            for p in sorted(when_pages, key=lambda p: order.index(p["key"]))]


def nav_links(town_pages: list[dict], cat_pages: list[dict], limit: int = NAV_TOWNS):
    """The cross-link lists, shared by the home page and every landing page.

    Returned rather than rendered so the home page can link to these pages too:
    a page nothing links to is one search engines discover late and value little,
    and a sitemap entry alone is a weak substitute for a real link.
    """
    # Kept-alive pages are deliberately not offered here: linking a visitor to
    # a town with nothing on is a wasted click. The page stays reachable for
    # anyone arriving from a search result or an old link.
    towns = [{"path": p["path"], "name": p["name"], "count": len(p["events"])}
             for p in town_pages if not p.get("thin")][:limit]
    cats = [{"path": p["path"], "name": p["name"], "count": len(p["events"])}
            for p in cat_pages]
    return towns, cats


def _copy_for(page: dict, total_towns: int) -> dict:
    """Title, heading and description. Written per kind rather than from one
    template string, because "Concerts in Nice & the 06" and "What's on in
    Antibes" are different sentences and a shared format makes both worse."""
    n = len(page["events"])
    if page["kind"] == "town" and page.get("thin"):
        # An honest empty page, not a dressed-up one. It says plainly that
        # nothing is listed, says when that might change, and sends the visitor
        # somewhere useful instead of leaving them on a dead end.
        town = page["name"]
        nothing = n == 0
        return {
            "title": f"What's on in {town} · events in the 06",
            "description": (
                f"Nothing listed in {town} just now. "
                f"Que faire à {town} : la page est mise à jour chaque matin — "
                f"et tout ce qui se passe dans le 06 est à côté."
                if nothing else
                f"{n} {_plural(n, 'event', 'events')} coming up in {town}, updated every "
                f"morning. Que faire à {town} : l'agenda, et tout le 06 à côté."
            ),
            "h1_pre": "What's on in ", "h1_em": town,
            "lede": (
                f"Nothing is listed in {town} at the moment. This page is rebuilt "
                f"every morning, so it fills up as soon as something is announced — "
                f"and everything on across Nice and the Alpes-Maritimes is a click away."
                if nothing else
                f"A quiet spell in {town} — {n} {_plural(n, 'thing', 'things')} on. "
                f"The page is rebuilt every morning, and the rest of the 06 is a click away."
            ),
            "lede_fr": f"Que faire à {town} ? Rien d'annoncé pour l'instant ; la page se met à jour chaque matin."
                       if nothing else f"Que faire à {town} ? Peu de choses en ce moment.",
        }
    if page["kind"] == "town":
        town = page["name"]
        return {
            # No brand suffix here: the town IS the brand phrase ("What's on in
        # Nice · … · What's on in Nice" read as a stutter in search results).
        "title": f"What's on in {town} · events, concerts & brocantes in the 06",
            "description": (
                f"{n} {_plural(n, 'event', 'events')} coming up in {town} — concerts, "
                f"brocantes, exhibitions, markets and more. Que faire à {town} : "
                f"l'agenda complet, mis à jour chaque jour."
            ),
            "h1_pre": "What's on in ", "h1_em": town,
            "lede": (
                f"Everything happening in {town} over the next {WINDOW_DAYS} days — "
                f"gathered daily from the places that actually list it, and always "
                f"linked back to the source."
            ),
            "lede_fr": f"Que faire à {town} ? L'agenda des événements, sorties et brocantes.",
        }
    if page["kind"] == "when":
        n = page["count"] if "count" in page else len(page["events"])
        d = page["dates"]
        when_line = {
            "tonight": f"this evening, from {EVENING_FROM}",
            "today":   "today",
            "weekend": "on Saturday and Sunday",
            "week":    "over the next seven days",
            "free":    "over the next seven days, free to walk into",
        }[page["key"]]
        return {
            # The French phrase first: it is the query, and it is what someone
            # scanning a page of search results recognises.
            "title": f"{page['fr']} · {page['en']}",
            "description": (
                f"{n} events {when_line} in Nice and the 06, updated every morning. "
                f"{page['fr']} ? Concerts, expos, brocantes, spectacles."
            ),
            "h1_pre": "", "h1_em": page["name"],
            "lede": (f"Everything on {when_line} across Nice and the "
                     f"Alpes-Maritimes, gathered daily and linked to its source."),
            "lede_fr": f"{page['fr']} ? La liste, mise à jour chaque matin.",
        }
    label = page["name"]
    fr = CAT_FR.get(page["key"], "")
    also = CAT_ALSO.get(page["key"], "")
    # The heading keeps the chip's short name so the page matches the button that
    # led here. The title and the opening line carry the longer wording, which is
    # where a search engine and a reader both actually look.
    head = CAT_TITLE.get(page["key"], label)
    return {
        "title": f"{head} in Nice & the 06 · What's on in Nice",
        # Kept under about 155 characters, which is what a search result shows.
        # The French half deliberately does NOT repeat the English list: saying
        # "salsa, bachata, kizomba" twice in two languages filled the whole
        # description with the same five words and read like keyword stuffing.
        # It carries the phrase people actually type instead.
        "description": (
            f"{n} events across Nice, Antibes and the 06"
            + (f": {also}" if also else "")
            + ". Que faire à Nice ? L'agenda, mis à jour chaque jour."
        ),
        "h1_pre": "", "h1_em": label,
        "lede": (
            f"{label} across Nice and the Alpes-Maritimes over the next "
            f"{WINDOW_DAYS} days"
            + (f" — {also} included" if also else "")
            + f", gathered daily from {total_towns} towns."
        ),
        "lede_fr": f"Les {fr} à Nice et dans les Alpes-Maritimes.",
    }


def _env(tpl_dir: Path) -> Environment:
    """A Jinja environment with autoescape genuinely ON.

    Not shared with site.py's, which builds the app page and must NOT autoescape:
    that template injects a JSON blob and a pile of inline JavaScript, and
    escaping those breaks the page. Note site.py asks for
    select_autoescape(["html"]) and does not get it — that helper reads the LAST
    extension, which for "index.html.jinja" is "jinja", so it resolves to False.
    Easy to misread as "escaping is on here", so it is worth being explicit:
    these pages interpolate scraped titles, venue names and descriptions straight
    into HTML, and that text is third-party input. It gets escaped.
    """
    return Environment(loader=FileSystemLoader(str(tpl_dir)), autoescape=True)


def render_all(tpl_dir: Path, town_pages: list[dict], cat_pages: list[dict],
               base: str, updated: str, og_image: str, out: Path,
               when_pages: Optional[list[dict]] = None) -> list[str]:
    """Write every landing page. Returns the site-root paths written.

    Takes the page lists rather than calling collect() itself so the caller can
    use the same lists for the home page's cross-links — computing them twice
    invites the two from drifting apart.
    """
    when_pages = when_pages or []
    if not town_pages and not cat_pages and not when_pages:
        return []

    tpl = _env(tpl_dir).get_template("landing.html.jinja")
    # Landing pages link to more towns than the home page footer does: someone
    # already on /in/vence/ is browsing by place, so a fuller list is useful
    # there rather than noise.
    town_links, cat_links = nav_links(town_pages, cat_pages, limit=24)

    written = []
    for page in when_pages + town_pages + cat_pages:
        evs = sorted(page["events"], key=lambda e: (e["start"], e.get("time") or "99:99",
                                                    e.get("title", "")))
        truncated = len(evs) > MAX_ROWS
        shown = evs[:MAX_ROWS]
        ongoing, upcoming = _split_ongoing(shown, date.today().isoformat())
        copy = _copy_for(page, len(town_pages))
        url = f"{base}{page['path']}" if base else page["path"]
        ctx = {
            **copy,
            "path": page["path"],
            "url": url,
            "count": len(page["events"]),
            "window_note": ({"tonight": "this evening", "today": "today",
                             "weekend": "this weekend", "week": "next 7 days",
                             "free": "free, next 7 days"}[page["key"]]
                            if page["kind"] == "when" else f"next {WINDOW_DAYS} days"),
            "window_days": WINDOW_DAYS,
            "truncated": truncated,
            "ongoing": ongoing,
            "days": _group_by_day(upcoming),
            # Structured data covers exactly the rows rendered below, never the
            # ones trimmed off — marking up events a visitor cannot see on the
            # page is precisely what "structured data mismatch" penalties are for.
            "jsonld": _page_ld(url, copy["title"], copy["description"],
                               shown[:MAX_JSONLD], base),
        }
        html = tpl.render(page=ctx, town_links=town_links, cat_links=cat_links,
                          when_links=when_links(when_pages),
                          updated=updated, og_image=og_image)
        dest = out / page["path"].strip("/") / "index.html"
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_text(html, encoding="utf-8")
        # Written, but not advertised: a sitemap is a list of pages worth
        # crawling, and a town with nothing on today is not one of them. It
        # returns to the sitemap the moment it has events again.
        if not page.get("thin"):
            written.append(page["path"])
    return written
