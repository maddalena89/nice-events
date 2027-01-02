"""Ville de Nice — via the WordPress REST API.

The city runs WordPress and leaves /wp-json open, which is far better than
scraping /agenda/. ~1500 events with structured dates.

    GET /wp-json/wp/v2/events?per_page=100&page=N

Each item:
    title.rendered, link, excerpt.rendered
    acf.event_dates[] -> {start_date: "20260718", start_time: "20:00:00",
                          end_date, ticketing}
    acf.place         -> place ID, resolvable at /wp-json/wp/v2/place/{id}
    acf.free          -> bool
    event_types[]     -> taxonomy term IDs, resolvable at /wp-json/wp/v2/event_types

NOTE: the API sorts by *post* date, not event date, so we must page through
everything and filter ourselves.

Heads-up: the old open-data "agenda temps réel" feed (data.gouv, dataset
vdn-agenda-de-la-ville-de-nice-en-temps-reel) is DEAD — it 404s and was last
touched in 2020. Don't be tempted by it.
"""
from __future__ import annotations

import html
import json
import logging
import re
from datetime import date
from pathlib import Path
from typing import Iterator, Optional

from .. import describe
from .. import price as pricing
from ..models import Event, category_from_type, classify, parse_date, parse_time
from .base import HttpScraper, register

#: The last slug set the sitemap gave us, kept on disk. nice.fr answers 403 to
#: the CI runner often enough that "fail open" was the normal path, not the rare
#: one — and failing open means publishing links the city does not serve. 14 of
#: 67 /agenda/ links in the feed on 30 Dec 2026 were 404s for exactly this
#: reason. A slug set from last week is a far better oracle than no oracle.
_SLUG_CACHE = Path(__file__).resolve().parent.parent.parent / "data" / "nice_fr_slugs.json"

log = logging.getLogger(__name__)

API = "https://www.nice.fr/wp-json/wp/v2"

#: The city's own event sitemap. Used to tell a real event page from a permalink
#: the API advertises but the front end does not serve — see _url_for.
SITEMAP = "https://www.nice.fr/event-sitemap1.xml"

_LOC = re.compile(r"<loc>\s*https://www\.nice\.fr/agenda/([^<\s/]+)/?\s*</loc>", re.I)

# Repetitive municipal filler that drowns the listing. Skipped unless it's the
# only thing on. (Seniors' "cool down" drop-ins, ~15 identical entries a day.)
_FILLER = re.compile(r"pause fra[îi]cheur", re.I)


#: A film, as the Cinémathèque writes one up: "Réalisé par Brian De Palma |
#: Dressed to Kill | 1980 | 1h45 | États-Unis | VOST".
_FILM = re.compile(r"^\s*r[ée]alis[ée] par\b|\|\s*(?:19|20)\d\d\s*\|\s*\d\s*h\s*\d{0,2}\s*\|", re.I)
#: A talk the city types as a "rencontre": somebody presents something to a
#: seated room. "Organisé par le Cercle Richard Wagner et présenté par…",
#: "Rencontre avec Léo Warynski et Antoine Gindt", the Opéra's "Face à face".
_TALK = re.compile(
    r"\bpr[ée]sent[ée]e?s? par\b|^\s*rencontre avec\b|\bconf[ée]rence\b|\bconf[ée]rencier|"
    r"\banim[ée]e? par\b|\bd[ée]dicace\b|\ben pr[ée]sence de\b", re.I)
_TALK_TITLE = re.compile(r"^\s*(?:face [àa] face|rencontre(?:s)? (?:avec|-)|conf[ée]rence)\b", re.I)


def _refine(cat: str, title: str, type_name: str, venue: Optional[str], blurb: str) -> str:
    """Two things the city's own type gets wrong for this site.

    It types a film screening with a guest as a "rencontre", and so does it a
    lecture at the Opéra. On this site the first is a film (they live in Clubs
    & other, by decision) and the second is a talk; "Social & expat" is for
    the book clubs and conversation tables that carry the same type and really
    are a table of people talking. 52 city events sat there on 31 Dec 2026, 17
    of them talks or films.
    """
    if cat not in ("social", "atelier", "autre"):
        return cat
    if _FILM.search(blurb) or (venue and "cinémathèque" in venue.lower() and cat == "social"):
        return "autre"
    if cat == "social" and (_TALK_TITLE.search(title) or _TALK.search(blurb)):
        return "atelier"
    return cat


def _price(acf: dict) -> tuple[Optional[str], bool, str]:
    """(price as printed, free, a line for the description) from the city's
    pricing and registration fields. The line is whatever those fields say
    that is not simply a price: "Entrée au bénéfice de la Banque Alimentaire :
    4 denrées par personne" is how you get in and is no amount."""
    price, free, extra = None, False, []
    for key in ("pricing", "registration"):
        text = describe.flat(describe.from_html(acf.get(key) if isinstance(acf.get(key), str) else ""))
        if not text:
            continue
        if pricing.is_free(text) and not re.search(r"\d", text):
            free = True
        elif pricing.tidy(text):
            price = price or text[:160]
        else:
            extra.append(text)
    return price, free, " ".join(extra)


def _clean(s: Optional[str]) -> str:
    if not s:
        return ""
    s = re.sub(r"<[^>]+>", " ", s)
    return re.sub(r"\s+", " ", html.unescape(s)).strip()


@register
class NiceFr(HttpScraper):
    name = "nice_fr"
    label = "Ville de Nice"
    delay = 0.8
    #: Safety cap only. The real page count comes from the X-WP-TotalPages
    #: header — a hardcoded 25 silently truncated the feed: the live response
    #: says X-Wp-Total: 3220 / X-Wp-Totalpages: 33, so we were dropping the
    #: last 8 pages (~800 events) without a word. Never trust a guessed cap
    #: over a number the server hands you.
    MAX_PAGES = 60

    def __init__(self, *a, **kw):
        super().__init__(*a, **kw)
        self._places: dict[int, str] = {}
        self._streets: dict[int, str] = {}     # place id -> its street address
        self._types: dict[int, str] = {}
        self._pages: dict[int, Optional[str]] = {}
        #: Slugs whose /agenda/ page the front end actually serves. None until
        #: loaded, and left None if the sitemap can't be read — see _url_for.
        self._live: Optional[set[str]] = None

    # ---------------------------------------------------------- taxonomies
    def _load_types(self) -> None:
        r = self.get(f"{API}/event_types?per_page=100")
        if r:
            try:
                self._types = {t["id"]: _clean(t.get("name")) for t in r.json()}
            except Exception:
                pass

    def _place(self, pid: Optional[int]) -> Optional[str]:
        if not pid:
            return None
        if pid in self._places:
            return self._places[pid]
        r = self.get(f"{API}/place/{pid}")
        name = None
        if r:
            try:
                j = r.json()
                name = _clean(j.get("title", {}).get("rendered"))
                acf = j.get("acf") or {}
                addr = acf.get("address") or ""
                if isinstance(addr, dict):
                    # {"street_address": "49 avenue de la Marne", "postal_code": …,
                    # "city": …}. Read as text it raised, the except below
                    # swallowed it, and every address the city gave was lost.
                    street = _clean(addr.get("street_address"))
                    if street:
                        self._streets[pid] = street
                    addr = ""
                addr = _clean(addr)
                if addr:
                    name = f"{name} · {addr}" if name else addr
            except Exception:
                pass
        self._places[pid] = name
        return name

    # ----------------------------------------------------------------- urls
    def _load_live_slugs(self) -> None:
        """Which /agenda/<slug>/ pages the public site really serves.

        nice.fr hands out permalinks it does not honour: on 2026-08-08 six
        in-window events came back from the API as `status: publish` with an
        `/agenda/<slug>/` link that 404s on the site itself. The sitemap is the
        one place that lists the pages that exist, so it is the oracle here.
        """
        r = self.get(SITEMAP)
        if r:
            found = set(_LOC.findall(r.text))
            if found:
                self._live = found
                self._save_slugs(found)
                return
            log.warning("%s: sitemap parsed to zero slugs, ignoring it", self.name)
            self._live = None
            return

        # The sitemap did not answer. Use the last set we stored rather than
        # failing open: nice.fr 403s the CI runner routinely, so failing open
        # was the usual case and it is how 14 dead links reached the site.
        cached = self._load_slugs()
        if cached:
            self._live = cached
            log.warning("%s: sitemap unreadable, checking links against the "
                        "last stored set (%d slugs)", self.name, len(cached))
            return
        # Never had one. Only now is failing open the lesser evil: stripping
        # every link on the first run would be worse than an occasional 404.
        log.warning("%s: sitemap unreadable and no stored slugs, keeping API "
                    "links unchecked", self.name)

    @staticmethod
    def _load_slugs() -> Optional[set]:
        try:
            return set(json.loads(_SLUG_CACHE.read_text(encoding="utf-8")))
        except Exception:
            return None

    @staticmethod
    def _save_slugs(slugs: set) -> None:
        """Best effort. A read-only checkout must not fail a scrape over this."""
        try:
            _SLUG_CACHE.parent.mkdir(parents=True, exist_ok=True)
            _SLUG_CACHE.write_text(json.dumps(sorted(slugs)), encoding="utf-8")
        except Exception as e:
            log.warning("%s: could not store the slug set (%s)", "nice_fr", e)

    def _page_link(self, pids) -> Optional[str]:
        """First resolving programme page for an event, e.g. Mon été Cinéma.

        `acf.pages` is the event's parent page on nice.fr. When the event's own
        permalink is dead this is the nearest thing the city publishes: the
        programme the event belongs to, which does carry its date and venue.
        """
        for pid in pids or []:
            if pid not in self._pages:
                r = self.get(f"{API}/pages/{pid}?_fields=link")
                link = None
                if r:
                    try:
                        link = r.json().get("link") or None
                    except Exception:
                        pass
                self._pages[pid] = link
            if self._pages[pid]:
                return self._pages[pid]
        return None

    def _url_for(self, item: dict, acf: dict, slot: dict) -> Optional[str]:
        """Best working link for one event, or None rather than a 404.

        A dead link is worse than no link: the page renders fine without one,
        and a visitor who clicks through to a 404 assumes the event is off.
        """
        ticketing = (slot.get("ticketing") or "").strip()
        if ticketing:
            return ticketing

        # An external_link means nice.fr serves /agenda/<slug>/ purely as a
        # redirect to the museum, library or venue that actually owns the page.
        # Prefer the destination and skip the hop.
        external = ((acf.get("external_link") or {}).get("url") or "").strip()
        if external:
            return external

        link = item.get("link")
        slug = item.get("slug") or ""
        # Only trust the raw /agenda/<slug>/ permalink when the sitemap POSITIVELY
        # confirms it is served. When the sitemap is unavailable (self._live is
        # None — the normal case in CI, where nice.fr 403s the runner on the
        # front-end) or the slug is absent, the permalink is unverified and may
        # 404: that is exactly the Madagascar case, an event with no page of its
        # own, only an acf.pages redirect to /mon-ete-cinema/. A programme page is
        # always really served, so prefer it; keep the permalink only when there
        # is no such fallback (best available beats nothing).
        #
        # Preferring the page costs nothing: across 100 live API records on
        # 2026-08-08, NO event with a sitemap-confirmed permalink also carried
        # `acf.pages`, while 56 had a dead permalink and a page to fall back to.
        if link and self._live is not None and slug in self._live:
            return link                      # sitemap confirms it is served
        page = self._page_link(acf.get("pages"))
        if page:
            return page                      # a real programme page beats an unverified permalink
        if self._live is None and link:
            return link                      # sitemap unavailable: unverified, but best available
        return None                          # sitemap says NOT served and no fallback -> no link

    # -------------------------------------------------------------- fetch
    def fetch(self) -> Iterator[Event]:
        self._load_types()
        self._load_live_slugs()
        today = date.today()
        seen: set[str] = set()

        total_pages: Optional[int] = None
        for page in range(1, self.MAX_PAGES + 1):
            r = self.get(f"{API}/events?per_page=100&page={page}")
            if not r:
                break
            try:
                items = r.json()
            except Exception:
                break
            if not items:
                break

            # Let the server tell us how far to go.
            if total_pages is None:
                try:
                    total_pages = int(r.headers.get("X-WP-TotalPages", 0)) or None
                except ValueError:
                    total_pages = None
                if total_pages and total_pages > self.MAX_PAGES:
                    log.warning("%s: %d pages available, capped at %d — raise MAX_PAGES",
                                self.name, total_pages, self.MAX_PAGES)

            for item in items:
                for ev in self._events_from(item, today):
                    if ev.fingerprint in seen:
                        continue
                    seen.add(ev.fingerprint)
                    yield ev

            # WP tells us the real page count; stop when we've had them all.
            total = r.headers.get("X-WP-TotalPages")
            if total and page >= int(total):
                break

    def _events_from(self, item: dict, today: date) -> Iterator[Event]:
        title = _clean(item.get("title", {}).get("rendered"))
        if not title or _FILLER.search(title):
            return

        acf = item.get("acf") or {}
        # Paragraphs kept as sentences: tags used to become spaces, so two
        # paragraphs ran together with no full stop between them.
        note_base = describe.flat(describe.from_html((item.get("excerpt") or {}).get("rendered"), 600))
        # The body of the page, which six events in ten have and which was
        # never read: the speakers, the programme, the synopsis.
        full = describe.from_html((item.get("content") or {}).get("rendered"))
        price, said_free, how = _price(acf)
        if how:
            full = f"{full}\n{how}" if full else how
        venue = self._place(acf.get("place"))
        free = bool(acf.get("free")) or said_free
        type_name = " ".join(
            self._types.get(t, "") for t in (item.get("event_types") or [])
        ).strip()
        # Trust nice.fr's OWN type first ("Exposition", "Concert", "Atelier"…).
        # Only if it's unknown do we guess — and even then from title+type, NEVER
        # the description, which name-drops other categories ("l'univers de la
        # brocante", a jazz reference) and was scattering exhibitions into the
        # wrong tabs.
        cat = category_from_type(type_name) or classify(title, type_name)
        cat = _refine(cat, title, type_name, venue, note_base)

        slots = acf.get("event_dates") or []
        for slot in slots:
            start = parse_date(str(slot.get("start_date") or ""))
            if not start:
                continue
            end = parse_date(str(slot.get("end_date") or "")) if slot.get("end_date") else None
            if (end or start) < today:
                continue

            t = parse_time(slot.get("start_time"))
            bits = [b for b in (t, type_name or None, note_base or None) if b]

            yield Event(
                title=title,
                start=start,
                end=end,
                time=t,
                town="Nice",
                venue=venue,
                address=self._streets.get(acf.get("place")),
                category=cat,
                url=self._url_for(item, acf, slot),
                note=" · ".join(bits)[:400] or None,
                price=None if free else price,
                free=free,
                description=full or None,
                source=self.name,
            )
