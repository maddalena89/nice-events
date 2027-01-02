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
from urllib.parse import quote

from jinja2 import Environment, FileSystemLoader

from .models import DISPLAY_CATEGORIES, out_of_area, slugify
from .schema import address_ld, event_ld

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


def fr_at(town: str) -> str:
    """"à Nice", "au Cannet", "aux Adrets". The pages for Le Cannet and Le Broc
    said "Que faire à Le Cannet", which nobody writes and nobody searches."""
    if town.startswith("Le "):
        return "au " + town[3:]
    if town.startswith("Les "):
        return "aux " + town[4:]
    return "à " + town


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
#:
#: Both languages, English first. The site's name is left off: a search result
#: prints it on a line of its own, and it was using up eighteen of the sixty
#: characters to say the same thing twice.
CAT_TITLE = {
    "danse": "Tango, salsa & dance in Nice · Soirées danse et milongas",
    "concert": "Concerts & live music in Nice · Agenda concerts et jazz",
    "marche": "Vide-greniers et brocantes dans le 06 · Flea markets, Nice",
    "expo": "Exhibitions & museums in Nice · Expositions du moment",
    "scene": "Theatre, opera & comedy in Nice · Théâtre et spectacles",
    "visite": "Guided tours in Nice · Visites guidées et patrimoine",
    "atelier": "Talks & workshops in Nice · Conférences et ateliers",
    "business": "Tech, AI & business events in Nice · Soirées networking",
    "social": "Expat meetups & language exchange in Nice · Rencontres",
    "sport": "Sport, running & hiking in Nice · Courses et randonnées",
    "autre": "Club nights & DJ sets in Nice · Soirées et cinéma",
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
#: The when-pages, /add/ and the rest were missing from it until January 2027.
RESERVED_SLUGS = set(CAT_SLUG.values()) | {
    "in", "privacy", "sitemap", "robots", "add", "d", "sitehistory",
    "ce-soir", "aujourd-hui", "demain", "ce-week-end", "cette-semaine", "gratuit",
    "agenda", "venues", "in-english", "en-famille"}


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
    ongoing = [{**e, "until": _fmt_until(e.get("end")), "gone_after": e.get("end") or ""}
               for e in ongoing]
    return ongoing, [e for e in events if e["start"] >= today]


def _last_day(e: dict) -> str:
    """The last day this row is worth showing. The page is built once a day, in
    the late morning, so between midnight and then it is yesterday's page: the
    small script at the foot of it drops the rows whose day has gone."""
    if e.get("dates") or e.get("days"):
        return e["start"]
    return max(e.get("end") or e["start"], e["start"])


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
        items = [{**e, "gone_after": e.get("gone_after") or _last_day(e)} for e in
                 sorted(buckets[iso], key=lambda e: (e.get("time") or "99:99", e.get("title", "")))]
        out.append(({"label": _fmt_day(d), "year": d.strftime("%Y")}, items))
    return out


#: The one description of an event, shared with the home page. See schema.py.
_event_ld = event_ld


def _ld_blob(doc: dict) -> str:
    """JSON safe inside <script>: a "</script>" in any title would otherwise
    close the block early and spill JSON onto the page."""
    blob = json.dumps(doc, ensure_ascii=False, separators=(",", ":"))
    return blob.replace("<", "\\u003c").replace(">", "\\u003e").replace("&", "\\u0026")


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
    return _ld_blob(doc)


def _crumbs_ld(base: str, trail: list[tuple[str, str]]) -> str:
    """Where a page sits: home, then whatever is above it, then itself. A search
    result prints this line in place of the bare address."""
    return _ld_blob({
        "@context": "https://schema.org",
        "@type": "BreadcrumbList",
        "itemListElement": [
            {"@type": "ListItem", "position": i, "name": name, "item": f"{base}{path}"}
            for i, (name, path) in enumerate([("What's on in Nice", "/"), *trail], 1)
        ],
    })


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
    {"key": "tomorrow", "slug": "demain",        "name": "Tomorrow",
     "fr": "Que faire à Nice demain",       "en": "What's on in Nice tomorrow"},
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


#: Fewer than this and a when-page has little to say today. It is still built
#: and served, but not put forward: no nav link, no sitemap entry.
MIN_WHEN_EVENTS = 3


def _evening(e: dict, day: str) -> bool:
    """Does it start this evening? An exhibition that runs for months carries
    the hour of its opening night, which is not something happening tonight:
    /ce-soir/ opened with "Ciao Italia !, 18:30" for the whole winter."""
    if (e.get("category") == "expo" and (e.get("end") or e["start"]) > e["start"]
            and not (e.get("dates") or e.get("days") or e.get("showtimes"))):
        return False
    return _time_on(e, day) >= EVENING_FROM


def _when_days(key: str, day: date) -> list[str]:
    """The days a when-page is about, as it should read on `day`."""
    if key in ("tonight", "today"):
        return [day.isoformat()]
    if key == "tomorrow":
        return [(day + timedelta(days=1)).isoformat()]
    if key == "weekend":
        return list(_weekend(day))
    return [(day + timedelta(days=i)).isoformat() for i in range(8)]      # week, free


def collect_when(events: list[dict], today: Optional[date] = None) -> list[dict]:
    """The when-pages, with the events each one is about.

    All of them, every day. Until January 2027 a page with fewer than three
    events was skipped, so on a quiet evening /ce-soir/ did not exist: an
    address that Google has indexed and llms.txt advertises answered 404. That
    is the same mistake the town pages made with Menton. A quiet one is marked
    `thin` instead, and says it is quiet.

    `after` is what the page will be about tomorrow, where that is a different
    set of days. The site is rebuilt late in the morning, so without it
    "tonight" was still last night until past noon. Both days are on the page
    under their own dates, and the one that has gone is dropped by the page
    itself (see the script in landing.html.jinja).
    """
    today = today or date.today()
    sat, sun = _weekend(today)
    live = [e for e in events if not e.get("online") and not e.get("cancelled")]

    def pick(key: str, days: list[str]) -> list[dict]:
        keep = {"tonight": lambda e: _evening(e, days[0]),
                "free": lambda e: e.get("free")}.get(key, lambda e: True)
        placed = (_placed(e, days) for e in live)
        return [e for e in placed if e and keep(e)]

    out = []
    for spec in WHEN_PAGES:
        key = spec["key"]
        days = _when_days(key, today)
        new = [d for d in _when_days(key, today + timedelta(days=1)) if d not in days]
        after = []
        if new and key not in ("week", "free"):       # eight days already overlap
            after = [e for e in pick(key, new) if e["start"] in new]
        evs = pick(key, days)
        out.append({"kind": "when", "key": key, "name": spec["name"],
                    "path": f"/{spec['slug']}/", "events": evs, "after": after,
                    "from": days[0], "thin": len(evs) < MIN_WHEN_EVENTS,
                    "fr": spec["fr"], "en": spec["en"],
                    "dates": {"today": today.isoformat(), "sat": sat, "sun": sun}})
    return out


# ------------------------------------------------------------------- months

#: (number, English, French, address). "Que faire à Nice en février" and "what's
#: on in Nice in February" are what people type while they are still choosing
#: their dates, and nothing on the site answered either.
#:
#: The address has no year in it on purpose: /agenda/fevrier/ is about the next
#: February there is, so the same page is there year after year and keeps
#: whatever standing it has earned, instead of a new one starting from nothing.
MONTHS = [
    (1, "January", "janvier", "janvier"), (2, "February", "février", "fevrier"),
    (3, "March", "mars", "mars"), (4, "April", "avril", "avril"),
    (5, "May", "mai", "mai"), (6, "June", "juin", "juin"),
    (7, "July", "juillet", "juillet"), (8, "August", "août", "aout"),
    (9, "September", "septembre", "septembre"), (10, "October", "octobre", "octobre"),
    (11, "November", "novembre", "novembre"), (12, "December", "décembre", "decembre"),
]

#: Below this a month is not put forward yet; the page is there all the same.
MIN_MONTH_EVENTS = 15


def collect_months(events: list[dict], today: Optional[date] = None) -> list[dict]:
    """A page for each of the next twelve months, this one first."""
    today = today or date.today()
    live = [e for e in events if not e.get("online") and not e.get("cancelled")]
    out = []
    for i in range(12):
        y, m = divmod(today.year * 12 + today.month - 1 + i, 12)
        m += 1
        first = date(y, m, 1)
        last = date(y + m // 12, m % 12 + 1, 1) - timedelta(days=1)
        opens = max(first, today)
        days = [(opens + timedelta(days=n)).isoformat()
                for n in range((last - opens).days + 1)]
        # Cheap test first: _placed walks every day of the month.
        near = [e for e in live if e["start"] <= days[-1]
                and (e.get("end") or e["start"]) >= days[0]]
        evs = [p for p in (_placed(e, days) for e in near) if p]
        # New things that month, not the exhibition that has been open since
        # summer: seven long runs would make an empty month look busy.
        fresh = sum(1 for e in evs if e["start"] >= days[0])
        _, en, fr, slug = MONTHS[m - 1]
        out.append({"kind": "month", "key": f"{m:02d}", "name": en, "fr_name": fr,
                    "year": y, "path": f"/agenda/{slug}/", "events": evs,
                    "from": days[0], "thin": fresh < MIN_MONTH_EVENTS})
    return out


# ----------------------------------------------------------------- audiences

#: Who it is for, from audience.py. The labels have been on the home page since
#: December 2026 as a filter, where no search engine can see them.
AUD_PAGES = {
    "english": {
        "slug": "in-english", "name": "In English",
        "title": "Events in English in Nice · Comedy, tours & expat meetups",
        "h1": "Events in English in ",
        "lede": "Comedy, guided tours, language exchanges and meetups on the "
                "Côte d'Azur that happen in English, or where English is enough.",
        "fr": "Les événements en anglais à Nice et sur la Côte d'Azur.",
        "desc": "{n} events in English coming up in Nice and on the Côte d'Azur: "
                "comedy, tours, language exchanges and meetups. Événements en anglais à Nice."},
    "family": {
        "slug": "en-famille", "name": "With children",
        "title": "Que faire à Nice avec des enfants · Family events in Nice",
        "h1": "With children in ",
        "lede": "Shows, stories, workshops and outings that are for children, or "
                "where the organiser says families are welcome.",
        "fr": "Que faire à Nice avec des enfants ? Spectacles, contes, ateliers et sorties en famille.",
        "desc": "{n} things to do with children in Nice and the 06. Que faire à Nice avec des "
                "enfants ? Spectacles, contes, ateliers et sorties en famille."},
}


def collect_audiences(events: list[dict], today: Optional[date] = None) -> list[dict]:
    today = today or date.today()
    horizon = (today + timedelta(days=WINDOW_DAYS)).isoformat()
    out = []
    for key, spec in AUD_PAGES.items():
        evs = [_next_showing(e, today) for e in events
               if key in (e.get("aud") or []) and not e.get("online")
               and not e.get("cancelled") and e["start"] <= horizon]
        evs = [e for e in evs if e]
        out.append({"kind": "aud", "key": key, "name": spec["name"],
                    "path": f"/{spec['slug']}/", "events": evs,
                    "thin": len(evs) < MIN_TOWN_EVENTS})
    return out


# -------------------------------------------------------------------- venues

#: The same bar as a town, for the same reason.
MIN_VENUE_EVENTS = 5


def _short_day(iso: str) -> str:
    d = date.fromisoformat(iso)
    return f"{d.day} {d.strftime('%b')}"


def _next_showing(e: dict, today: date) -> Optional[dict]:
    """The event under the next day it is really on. A play on eight separate
    nights belongs under the next of them, with the others counted."""
    t = today.isoformat()
    if e.get("dates"):
        left = [d for d in sorted(e["dates"]) if d >= t]
        if not left:
            return None
        more = f"{len(left)} dates, the last {_short_day(left[-1])}" if len(left) > 1 else ""
        return {**e, "start": left[0], "time": _time_on(e, left[0]), "runs": more}
    if e.get("days"):
        d = max(date.fromisoformat(e["start"]), today)
        end = e.get("end") or e["start"]
        for i in range(7):
            on = d + timedelta(days=i)
            if on.weekday() in e["days"] and on.isoformat() <= end:
                return {**e, "start": on.isoformat(), "time": _time_on(e, on.isoformat()),
                        "runs": f"every week until {_short_day(end)}"}
        return None
    return e


def collect_venues(events: list[dict], venue_list: list[dict],
                   known: Optional[dict[str, dict]] = None,
                   today: Optional[date] = None) -> list[dict]:
    """A page per venue with enough on, biggest first: its programme, any date.

    "Théâtre Francis-Gag programme" is a search with one right kind of answer,
    and the site held all of it behind a button that needs JavaScript.

    `known` (slug -> {"key", "name", "town"}) is every venue page published
    before. Same promise as the towns: once an address exists it goes on
    existing, and a venue keeps the address it was first given even if its name
    is spelled better later.
    """
    today = today or date.today()
    known = known or {}
    at: dict[str, list[dict]] = {}
    for e in events:
        if e.get("venueKey") and not e.get("online") and not e.get("cancelled"):
            placed = _next_showing(e, today)
            if placed:
                at.setdefault(e["venueKey"], []).append(placed)

    names = {v["key"]: v for v in venue_list}
    slug_of = {row["key"]: slug for slug, row in known.items()}
    pages, taken = [], set()

    def add(key, slug, name, town):
        evs = at.get(key, [])
        streets: dict[str, int] = {}
        for e in evs:
            if e.get("address"):
                streets[e["address"]] = streets.get(e["address"], 0) + 1
        spot = next(((e["lat"], e["lon"]) for e in evs
                     if e.get("lat") and e.get("lon") and not e.get("approx")), None)
        taken.add(slug)
        pages.append({"kind": "venue", "key": key, "name": name, "town": town,
                      "slug": slug, "path": f"/venues/{slug}/", "events": evs,
                      "address": max(streets, key=streets.get) if streets else None,
                      "spot": spot, "thin": len(evs) < MIN_VENUE_EVENTS})

    # Those that have a page already, at the address they have.
    for key, slug in slug_of.items():
        if key in names:
            add(key, slug, names[key]["name"], names[key]["town"])
    # New ones. An address whose old owner has gone from the listings is taken
    # over: that is the same place filed under a better spelling of its name.
    fresh = [k for k, evs in at.items()
             if k in names and k not in slug_of and len(evs) >= MIN_VENUE_EVENTS]
    for key in sorted(fresh, key=lambda k: (-len(at[k]), k)):
        v = names[key]
        plain = slugify(v["name"])
        if not plain:
            continue
        slug = plain if plain not in taken else f"{plain}-{slugify(v['town'])}"
        n = 2
        while slug in taken:
            slug, n = f"{plain}-{slugify(v['town'])}-{n}", n + 1
        add(key, slug, v["name"], v["town"])
    # And those with nothing on at all just now.
    for slug, row in known.items():
        if slug not in taken:
            add(row["key"], slug, row["name"], row["town"])
    pages.sort(key=lambda p: (-len(p["events"]), p["name"]))
    return pages


#: How many venues a cross-link block names before "all venues".
NAV_VENUES = 16


def venue_links(venue_pages: list[dict], limit: int = NAV_VENUES,
                town: Optional[str] = None) -> list[dict]:
    return [{"path": p["path"], "name": p["name"], "count": len(p["events"]), "key": p["key"]}
            for p in venue_pages
            if not p["thin"] and (town is None or p["town"] == town)][:limit]


def page_links(pages: list[dict]) -> list[dict]:
    """Nav entries for the month and audience pages: only those with something
    to show, as everywhere else."""
    return [{"path": p["path"], "name": p["name"], "count": len(p["events"])}
            for p in pages if not p.get("thin")]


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
        # Torino, Savona, Cuneo and Aix-en-Provence earned pages before the site
        # knew they were outside the 06, and this kept those pages alive, empty.
        if slug not in live_slugs and not out_of_area(name)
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
            for p in sorted(when_pages, key=lambda p: order.index(p["key"]))
            if not p.get("thin")]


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


#: About what a search result shows of a title and of a description before it
#: cuts them off.
TITLE_MAX, DESC_MAX = 60, 158


def _fit(limit: int, *tries: str) -> str:
    """The first wording that fits, longest first; the last one whatever its
    length. Venue and town names run from "Biot" to "Saint-Jean-Cap-Ferrat"."""
    return next((t for t in tries if len(t) <= limit), tries[-1])


#: What each category is called in the middle of a sentence. One word each, so
#: three of them read as a list. "Clubs & other" has none: it holds whatever fits
#: nowhere else, and there is no honest word for that.
CAT_WORD = {
    "marche": "fêtes", "danse": "dance", "concert": "concerts", "expo": "exhibitions",
    "scene": "theatre", "visite": "guided visits", "atelier": "workshops",
    "business": "networking", "social": "meetups", "sport": "sport",
}


def _mix(events: list[dict], most: int = 3) -> str:
    """What is really on, most of it first: "concerts, theatre and sport".

    Every town's description used to promise "concerts, brocantes, exhibitions,
    markets and more", Auron's included, which has skiing. The same sentence on
    thirty pages is also the surest way to have a search engine ignore it and
    write its own."""
    n: dict[str, int] = {}
    for e in events:
        c = _display_cat(e)
        n[c] = n.get(c, 0) + 1
    words = [CAT_WORD[c] for c in sorted(n, key=lambda c: (-n[c], c)) if c in CAT_WORD][:most]
    if not words:
        return "the agenda"
    return " and ".join([", ".join(words[:-1]), words[-1]]) if len(words) > 1 else words[0]


def _events(n: int) -> str:
    return f"{n} {_plural(n, 'event', 'events')}"


def _copy_for(page: dict, total_towns: int) -> dict:
    """Title, heading and description. Written per kind rather than from one
    template string, because "Concerts in Nice & the 06" and "What's on in
    Antibes" are different sentences and a shared format makes both worse."""
    return {"town": _town_copy, "when": _when_copy, "month": _month_copy,
            "aud": _aud_copy, "venue": _venue_copy}.get(
                page["kind"], lambda p: _cat_copy(p, total_towns))(page)


def _town_copy(page: dict) -> dict:
    n, town = len(page["events"]), page["name"]
    at = fr_at(town)
    # The French half is the search: "que faire à Menton". It was only in the
    # description before, which a search engine reads but does not rank on.
    title = _fit(TITLE_MAX,
                 f"What's on in {town} · Que faire {at} : agenda & sorties",
                 f"What's on in {town} · Que faire {at}",
                 f"What's on in {town} · Agenda & sorties",
                 f"What's on in {town}")
    if page.get("thin"):
        # An honest empty page, not a dressed-up one. It says plainly that
        # nothing is listed, says when that might change, and sends the visitor
        # somewhere useful instead of leaving them on a dead end.
        nothing = n == 0
        return {
            "title": title,
            "description": (
                f"Nothing listed in {town} just now. "
                f"Que faire {at} : la page est mise à jour chaque matin — "
                f"et tout ce qui se passe dans le 06 est à côté."
                if nothing else
                f"{_events(n)} coming up in {town}, updated every "
                f"morning. Que faire {at} : l'agenda, et tout le 06 à côté."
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
            "lede_fr": f"Que faire {at} ? Rien d'annoncé pour l'instant ; la page se met à jour chaque matin."
                       if nothing else f"Que faire {at} ? Peu de choses en ce moment.",
        }
    return {
        "title": title,
        "description": _fit(
            DESC_MAX,
            *(f"{_events(n)} coming up in {town}: {_mix(page['events'], most)}. Que faire {at} : "
              f"l'agenda complet, mis à jour chaque jour." for most in (3, 2, 1)),
            f"{_events(n)} coming up in {town}. Que faire {at} : l'agenda, mis à jour chaque jour."),
        "h1_pre": "What's on in ", "h1_em": town,
        "lede": (
            f"Everything happening in {town} over the next {WINDOW_DAYS} days — "
            f"gathered daily from the places that actually list it, and always "
            f"linked back to the source."
        ),
        "lede_fr": f"Que faire {at} ? L'agenda des événements, sorties et brocantes.",
    }


def _when_copy(page: dict) -> dict:
    n = len(page["events"])
    when_line = {
        "tonight":  f"this evening, from {EVENING_FROM}",
        "today":    "today",
        "tomorrow": "tomorrow",
        "weekend":  "on Saturday and Sunday",
        "week":     "over the next seven days",
        "free":     "over the next seven days, free to walk into",
    }[page["key"]]
    quiet = page.get("thin")
    return {
        # The French phrase first: it is the query, and it is what someone
        # scanning a page of search results recognises.
        "title": f"{page['fr']} · {page['en']}",
        "description": (
            (f"{n} free events in Nice and the 06 over the next seven days, "
             if page["key"] == "free" and n else
             f"{_events(n) if n else 'Nothing listed'} in Nice and the 06 {when_line}, ")
            + f"updated every morning. "
            f"{page['fr']} ? Concerts, expos, brocantes, spectacles."
        ),
        # "Tonight in Nice", where it used to say "Tonight" and leave out the
        # one word that tells a search engine, or a stranger, which town.
        "h1_pre": f"{page['name']} in ", "h1_em": "Nice",
        "lede": (f"Not much is listed {when_line.split(',')[0]}. The rest of the week is a "
                 f"click away, and this page is rebuilt every morning."
                 if quiet else
                 f"Everything on {when_line}, across Nice and the "
                 f"Alpes-Maritimes. Gathered daily and linked to its source."),
        "lede_fr": f"{page['fr']} ? La liste, mise à jour chaque matin.",
    }


def _month_copy(page: dict) -> dict:
    n, en, fr, y = len(page["events"]), page["name"], page["fr_name"], page["year"]
    return {
        "title": _fit(TITLE_MAX,
                      f"Que faire à Nice en {fr} {y} · What's on in {en}",
                      f"Que faire à Nice en {fr} {y}"),
        "description": (
            f"{_events(n) if n else 'Nothing listed yet'} in Nice and on the Côte d'Azur in {en} {y}: "
            f"{_mix(page['events'])}. "
            f"Que faire à Nice en {fr} ? L'agenda, jour par jour."
        ),
        "h1_pre": f"{en} in ", "h1_em": "Nice",
        "lede": (f"It is early for {en} {y}: {_events(n) if n else 'nothing'} announced so far. "
                 f"The page fills up as venues publish their programmes."
                 if page.get("thin") else
                 f"What is already announced for {en} {y} in Nice and the "
                 f"Alpes-Maritimes, day by day. More is added every morning."),
        "lede_fr": f"Que faire à Nice en {fr} {y} ? Concerts, expositions, brocantes et fêtes, jour par jour.",
    }


def _aud_copy(page: dict) -> dict:
    spec, n = AUD_PAGES[page["key"]], len(page["events"])
    return {
        "title": spec["title"],
        "description": spec["desc"].format(n=n),
        "h1_pre": spec["h1"], "h1_em": "Nice",
        "lede": spec["lede"], "lede_fr": spec["fr"],
    }


def _venue_copy(page: dict) -> dict:
    n, name, town = len(page["events"]), page["name"], page["town"]
    # "Cinémathèque de Nice, Nice" says it twice.
    where = name if slugify(town) in slugify(name) else f"{name}, {town}"
    first = min(page["events"], key=lambda e: (e["start"], e.get("time") or "99:99"), default=None)
    title = _fit(TITLE_MAX, f"{where} · Programme & upcoming events",
                 f"{where} · Programme & events", f"{name} · Programme & events",
                 f"{where} · Programme", f"{name} · Programme")
    if not n:
        return {
            "title": title,
            "description": (f"Nothing listed at {where} just now. Programme, dates et "
                            f"horaires : la page est mise à jour chaque matin."),
            "h1_pre": "What's on at ", "h1_em": name,
            "lede": (f"Nothing is listed at {where} at the moment. This page is rebuilt every "
                     f"morning and fills up when a new programme is announced."),
            "lede_fr": f"{where} : rien d'annoncé pour l'instant.",
        }
    day = _fmt_day(date.fromisoformat(max(first["start"], date.today().isoformat())))
    start = f"{_events(n)} coming up at {where}"
    tail = "Programme, dates et horaires, mis à jour chaque jour."
    return {
        "title": title,
        "description": _fit(DESC_MAX, f"{start}. Next: {first['title']}, {day}. {tail}",
                            f"{start}, the next on {day}. {tail}", f"{start}. {tail}"),
        "h1_pre": "What's on at ", "h1_em": name,
        "lede": (f"{_events(n)} listed at {where}"
                 + (f", {page['address']}" if page.get("address") else "")
                 + ". Gathered daily and linked back to where each was published. "
                   "This is an independent listing, not the venue's own site."),
        "lede_fr": f"{where} : programme, dates et horaires des prochains événements.",
    }


def _cat_copy(page: dict, total_towns: int) -> dict:
    n = len(page["events"])
    label = page["name"]
    fr = CAT_FR.get(page["key"], "")
    also = CAT_ALSO.get(page["key"], "")
    # The heading keeps the chip's short name so the page matches the button that
    # led here. The title and the opening line carry the longer wording, which is
    # where a search engine and a reader both actually look.
    return {
        "title": CAT_TITLE.get(page["key"], f"{label} in Nice"),
        # Kept under about 155 characters, which is what a search result shows.
        # The French half deliberately does NOT repeat the English list: saying
        # "salsa, bachata, kizomba" twice in two languages filled the whole
        # description with the same five words and read like keyword stuffing.
        # It carries the phrase people actually type instead.
        "description": (
            f"{_events(n)} across Nice, Antibes and the 06"
            + (f": {also}" if also else "")
            + ". Que faire à Nice ? L'agenda, mis à jour chaque jour."
        ),
        "h1_pre": f"{label} in ", "h1_em": "Nice",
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


#: A month is a longer read than a town, and only the coming two or three ever
#: reach it.
MAX_MONTH_ROWS = 500

WINDOW_NOTE = {
    "tonight": "this evening", "today": "today", "tomorrow": "tomorrow",
    "weekend": "this weekend", "week": "next 7 days", "free": "free, next 7 days",
}


def _row_order(e: dict) -> tuple:
    return (e["start"], e.get("time") or "99:99", e.get("title", ""))


def _venue_ld(page: dict, url: str) -> str:
    doc = {"@context": "https://schema.org", "@type": "EventVenue",
           "@id": f"{url}#venue", "name": page["name"],
           "address": address_ld(page["town"], page.get("address"))}
    if page.get("spot"):
        doc["geo"] = {"@type": "GeoCoordinates",
                      "latitude": page["spot"][0], "longitude": page["spot"][1]}
    return _ld_blob(doc)


def render_all(tpl_dir: Path, town_pages: list[dict], cat_pages: list[dict],
               base: str, updated: str, og_image: str, out: Path,
               when_pages: Optional[list[dict]] = None,
               month_pages: Optional[list[dict]] = None,
               aud_pages: Optional[list[dict]] = None,
               venue_pages: Optional[list[dict]] = None) -> list[str]:
    """Write every landing page. Returns the site-root paths written.

    Takes the page lists rather than calling collect() itself so the caller can
    use the same lists for the home page's cross-links — computing them twice
    invites the two from drifting apart.
    """
    when_pages, month_pages = when_pages or [], month_pages or []
    aud_pages, venue_pages = aud_pages or [], venue_pages or []
    pages = when_pages + month_pages + town_pages + cat_pages + aud_pages + venue_pages
    if not pages:
        return []

    tpl = _env(tpl_dir).get_template("landing.html.jinja")
    # Landing pages link to more towns than the home page footer does: someone
    # already on /in/vence/ is browsing by place, so a fuller list is useful
    # there rather than noise.
    town_links, cat_links = nav_links(town_pages, cat_pages, limit=24)
    shared = {
        "updated": updated, "og_image": og_image,
        "when_links": when_links(when_pages), "month_links": page_links(month_pages),
        "town_links": town_links, "cat_links": cat_links, "aud_links": page_links(aud_pages),
        # A row's town and venue link to their own pages, where they have one.
        "town_path": {p["name"]: p["path"] for p in town_pages},
        "venue_path": {p["key"]: p["path"] for p in venue_pages},
        "kinds": DISPLAY_CATEGORIES,
    }
    top_venues = venue_links(venue_pages)
    n_venues = sum(1 for p in venue_pages if not p["thin"])

    def write(path: str, html: str) -> None:
        dest = out / path.strip("/") / "index.html"
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_text(html, encoding="utf-8")

    written = []
    today = date.today().isoformat()
    for page in pages:
        evs = sorted(page["events"], key=_row_order)
        shown = evs[:MAX_MONTH_ROWS if page["kind"] == "month" else MAX_ROWS]
        after = sorted(page.get("after") or [], key=_row_order)
        opens = page.get("from") or today
        ongoing, upcoming = _split_ongoing(shown, opens)
        copy = _copy_for(page, len(town_pages))
        url = f"{base}{page['path']}" if base else page["path"]
        here = [v for v in venue_links(venue_pages, limit=40, town=page["name"])] \
            if page["kind"] == "town" else []
        trail = [(page["name"], page["path"])]
        if page["kind"] == "venue":
            trail.insert(0, ("Venues", "/venues/"))
        ctx = {
            **copy,
            "kind": page["kind"],
            "path": page["path"],
            "url": url,
            "count": len(page["events"]),
            "window_note": {"when": WINDOW_NOTE.get(page["key"]),
                            "month": f"{page['name']} {page.get('year')}",
                            "venue": "any date"}.get(page["kind"], f"next {WINDOW_DAYS} days"),
            # A page about tomorrow is stale once tomorrow is today.
            "ahead": 1 if page["key"] == "tomorrow" else 0,
            "shown": len(shown),
            "truncated": len(evs) > len(shown),
            "ongoing": ongoing,
            # Someone asking about February wants the 1st of February first, not
            # sixty exhibitions that opened in the autumn.
            "ongoing_last": page["kind"] == "month",
            # "Running now" is only true of a page that starts now.
            "ongoing_head": "Running now" if opens <= today else "Already running",
            "days": _group_by_day(upcoming),
            "after": _group_by_day(after),
            "app_link": f"/?venue={quote(page['key'])}" if page["kind"] == "venue" else None,
            # Structured data covers exactly the rows rendered below, never the
            # ones trimmed off — marking up events a visitor cannot see on the
            # page is precisely what "structured data mismatch" penalties are for.
            "jsonld": _page_ld(url, copy["title"], copy["description"],
                               ((upcoming + ongoing if page["kind"] == "month" else shown)
                                + after)[:MAX_JSONLD], base),
            "crumbs": _crumbs_ld(base, trail) if base else "",
            "venue_ld": _venue_ld(page, url) if page["kind"] == "venue" else "",
        }
        write(page["path"], tpl.render(
            page=ctx, **shared,
            venue_links=here or top_venues, n_venues=n_venues,
            venue_head=f"Venues in {page['name']}" if here else "By venue"))
        # Written, but not advertised: a sitemap is a list of pages worth
        # crawling, and a town with nothing on today is not one of them. It
        # returns to the sitemap the moment it has events again.
        if not page.get("thin"):
            written.append(page["path"])

    if n_venues:
        write("/venues/", tpl.render(
            page=_directory(venue_pages, base, today), **shared,
            venue_links=[], n_venues=n_venues, venue_head=""))
        written.append("/venues/")
    return written


def _directory(venue_pages: list[dict], base: str, today: str) -> dict:
    """/venues/: every venue page, town by town, biggest town first. Without it
    a venue outside the busiest sixteen would be linked from nowhere."""
    live = [p for p in venue_pages if not p["thin"]]
    towns: dict[str, list[dict]] = {}
    for p in live:
        first = min(p["events"], key=_row_order)
        towns.setdefault(p["town"], []).append(
            {"name": p["name"], "path": p["path"], "count": len(p["events"]),
             "next": first["title"], "when": _short_day(max(first["start"], today))})
    for rows in towns.values():
        rows.sort(key=lambda r: slugify(r["name"]))
    url = f"{base}/venues/"
    title = "Venues in Nice & the 06 · Théâtres, salles et programmes"
    desc = (f"{len(live)} theatres, concert halls, libraries and bars in Nice and the 06, each "
            f"with its programme. Théâtres et salles à Nice : les prochaines dates.")
    return {
        "kind": "venues", "path": "/venues/", "url": url, "title": title, "description": desc,
        "h1_pre": "Venues in ", "h1_em": "Nice",
        "lede": "Every place with five or more events coming up, in Nice and around it. "
                "Open one for its programme.",
        "lede_fr": "Les théâtres, salles de concert, musées et bars, et leur programme.",
        "count": len(live), "window_note": "with five or more events", "ahead": 0,
        "ongoing": [], "days": [], "after": [], "truncated": False,
        "directory": sorted(towns.items(), key=lambda kv: (-len(kv[1]), kv[0])),
        "jsonld": _ld_blob({
            "@context": "https://schema.org", "@type": "ItemList", "name": title, "url": url,
            "numberOfItems": len(live),
            "itemListElement": [{"@type": "ListItem", "position": i, "name": p["name"],
                                 "url": f"{base}{p['path']}"} for i, p in enumerate(live, 1)]}),
        "crumbs": _crumbs_ld(base, [("Venues", "/venues/")]) if base else "",
        "venue_ld": "",
    }
