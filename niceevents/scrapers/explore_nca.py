"""Explore Nice Côte d'Azur — the metropole tourist office.

Covers all ~50 Métropole communes, which is how Beaulieu-sur-Mer, Villefranche,
Èze, Cap-d'Ail, Saint-Jean-Cap-Ferrat and the hinterland villages get in.
Server-rendered and paginated (~61 pages on the full calendar).

NOTE ON COVERAGE: this is the *Métropole*, so Cannes / Antibes / Menton / Grasse
are NOT included — they're separate intercommunalités with their own tourist
offices. Brocabrac covers them for brocantes; for the rest they'd each need
their own scraper. See README "Known gaps".

Listing item shape:
    - 18 July 2026 26 July 2026
      ## [Event title](/en/event/slug/)
      Concert
      Jazz and blues
      * Villefranche-sur-Mer
"""
from __future__ import annotations

import json
import logging
import re
from datetime import date, timedelta
from html import unescape
from typing import Iterator, Optional

from selectolax.lexbor import LexborHTMLParser as HTMLParser

from ..models import Event, category_from_type, classify, parse_date
from .. import pages
from .base import HttpScraper, register

log = logging.getLogger(__name__)

BASE = "https://www.explorenicecotedazur.com"

#: The detail page carries what the listing card omits.
_LD_RE = re.compile(r'<script type="application/ld\+json">(.*?)</script>', re.S)
_ADDR_RE = re.compile(r'itemprop="address"[^>]*>(.*?)</p>', re.S)
#: The visible date line, e.g. "The Friday 21 August at 19 a.m00". Their template
#: renders "19h00" as "19 a.m00" — the "a.m" is a mangled "h", NOT a meridiem, so
#: the hour is already 24-hour and must not be shifted. Most event pages carry no
#: openingHoursSpecification at all and this line is the only time on them.
_VISIBLE_DATE = re.compile(r'class="wpet-date[^"]*"[^>]*>([^<]{0,120})<')
_VISIBLE_TIME = re.compile(r'\bat\s+(\d{1,2})\s*(?:a\.?m\.?|h|:)\s*(\d{2})\b', re.I)

FEEDS = [
    ("/en/events/all-events/", 61),
    ("/en/events/exhibition-calendar/", 6),
    ("/en/events/major-events/", 3),
    ("/en/events/sports-events-calendar/", 4),
]

_DATE_PAIR = re.compile(
    r"(\d{1,2}\s+[A-Za-zÀ-ÿ]+(?:\s+\d{4})?)\s+(\d{1,2}\s+[A-Za-zÀ-ÿ]+(?:\s+\d{4})?)?"
)


@register
class ExploreNCA(HttpScraper):
    name = "explore_nca"
    label = "Explore Nice Côte d'Azur"
    delay = 1.2
    #: hard cap so a pagination bug can't spider the whole site
    MAX_PAGES = 61
    #: Only events starting within this many days get a detail fetch.
    DETAIL_DAYS = 120
    #: And never more than this many per run, whatever the horizon says.
    #: 200 x 1.2s delay is about 4 minutes of the job's 45 minute budget.
    MAX_DETAIL = 200

    def fetch(self) -> Iterator[Event]:
        """Crawl the listings, then enrich a BOUNDED slice of them.

        Enriching every event cost one request each and killed the run: with
        ~420 events at `delay`, the scrape job blew its 45 minute budget and
        GitHub cancelled it (which it reports as "cancelled", not a timeout).
        That would have failed the same way at 04:00 every morning.

        So the detail crawl is capped two ways, and both matter:

        * a horizon, because an event ten months out does not need its venue
          today and will be enriched on some later run as it comes closer;
        * a hard cap, so a listing that suddenly doubles cannot re-break the
          build.

        Soonest first, so the budget always goes to the events on the page
        people are actually looking at. Everything else is still published,
        just with listing-only fields until its turn comes.
        """
        seen: set[str] = set()
        events: list[Event] = []
        for path, pages in FEEDS:
            for page in range(1, min(pages, self.MAX_PAGES) + 1):
                url = f"{BASE}{path}" if page == 1 else f"{BASE}{path}page/{page}/"
                r = self.get(url)
                if not r:
                    break
                found = 0
                for ev in self._parse(r.text):
                    found += 1
                    if ev.fingerprint in seen:
                        continue
                    seen.add(ev.fingerprint)
                    events.append(ev)
                if found == 0:
                    break  # ran past the last page

        today = date.today()
        horizon = today + timedelta(days=self.DETAIL_DAYS)
        # Order matters as much as the cap. Sorting on `start` alone spent the
        # whole budget on exhibitions: a run that opened in March sorts ahead of
        # a concert next Tuesday, and a run has opening hours rather than a
        # start time, so those requests bought venues and descriptions but no
        # times at all (8 of 152 on the first live run).
        #
        # So: single-day events first, because they are the ones carrying a
        # start time and the ones that are gone if you miss them; then by when
        # the event is next actually on, which for something already running is
        # today rather than the date it opened.
        near = sorted(
            (e for e in events if e.start <= horizon),
            key=lambda e: (bool(e.end), max(e.start, today)),
        )[: self.MAX_DETAIL]
        for ev in near:
            extra = self._detail(ev.url, ev.start)
            if extra:
                ev.venue = extra.get("venue") or ev.venue
                ev.time = extra.get("time") or ev.time
                ev.note = extra.get("note") or ev.note
                # The same text with its line breaks, for the event's own page
                # on the site; and what the page says it costs.
                ev.description = extra.get("description") or ev.description
                if extra.get("free"):
                    ev.free = True
                elif extra.get("price"):
                    ev.price = extra["price"]
        log.info("%s: enriched %d of %d events", self.name, len(near), len(events))
        yield from events

    def _parse(self, html: str) -> Iterator[Event]:
        tree = HTMLParser(html)
        today = date.today()
        seen: set[str] = set()

        # The card is split into sibling "content-row" divs — one for the date,
        # one for the title (which holds the <a>), one for the town/meta. So the
        # nearest div above the link contains only the title, no date: earlier
        # versions selected that shallow div, found no date, and dropped every
        # card (12 links matched, 0 parsed). Climb from each link until the
        # container's text actually carries BOTH a date and a known town — that
        # is the real card, whatever its class names happen to be.
        for link in tree.css("a[href*='/event/']"):
            href = link.attributes.get("href", "")
            if not href:
                continue

            node = link.parent
            block = ""
            for _ in range(8):                 # cap the climb; cards are shallow
                if node is None:
                    break
                text = re.sub(r"\s+", " ", node.text() or "").strip()
                if len(text) > 6000:           # too big — we've left the card
                    break
                if _DATE_PAIR.search(text) and _town(text):
                    block = text
                    break
                node = node.parent
            if not block:
                continue

            # The <a> wraps the title text directly ("stretched-link"); fall back
            # to a heading or the image alt if it's an image-only link.
            title = re.sub(r"\s+", " ", link.text() or "").strip()
            if not title and node is not None:
                head = node.css_first("h2, h3, h4")
                title = re.sub(r"\s+", " ", (head.text() if head else "") or "").strip()
                if not title:
                    img = node.css_first("img[alt]")
                    title = (img.attributes.get("alt") or "").strip() if img else ""
            if not title or len(title) < 3:
                continue

            ev = self._event(title, href, block, today)
            if ev and ev.fingerprint not in seen:
                seen.add(ev.fingerprint)
                yield ev

    def _detail(self, url: str, start: date) -> dict:
        """Venue, start time and description, read off the event's own page.

        The listing card carries only a title, a date range, a town and a couple
        of type labels, so until now every one of these ~420 events reached the
        site with no venue, no time and a description like "Theme evenings DJ".
        On the page all three are right there, and in structured form: the
        JSON-LD block has `description`, a `PostalAddress`, and an
        `openingHoursSpecification` per date with real opening and closing times.

        Costs one request per event. That is the price of the data existing only
        on the detail page; `delay` still applies, so the crawl stays polite.
        Anything that fails here degrades to the listing-only event rather than
        losing it.
        """
        r = self.get(url)
        if not r:
            return {}
        html = r.text
        ld: dict = {}
        for raw in _LD_RE.findall(html):
            try:
                obj = json.loads(raw.strip())
            except Exception:
                continue
            if isinstance(obj, dict) and obj.get("name"):
                ld = obj
                break

        out: dict = {}
        desc = re.sub(r"\s+", " ", (ld.get("description") or "")).strip()
        if len(desc) >= 15:
            out["note"] = desc
        # One reader for what a page says (pages.py), shared with details.py.
        facts = pages.facts(html, url or BASE)
        if len(facts["desc"]) >= 15:
            out["description"] = facts["desc"]
        if facts["free"]:
            out["free"] = True
        elif facts["price"]:
            out["price"] = facts["price"]

        # The address sits under `location`, not at the top of the object. It
        # was read from the top, found nothing, and so nothing was subtracted
        # from the visible line below: "Auditorium Joseph Raybaud Place de la
        # République" reached the site as the venue's name, ten times over.
        loc = ld.get("location") if isinstance(ld.get("location"), dict) else {}
        addr = loc.get("address") if isinstance(loc.get("address"), dict) else (
            ld.get("address") if isinstance(ld.get("address"), dict) else {})
        street = (addr.get("streetAddress") or "").strip()
        # The place has a name of its own in the structured data, most of the
        # time. When it has, that is the venue and nothing needs working out.
        venue = (facts["place"] or "").strip()
        # Otherwise: the visible address line is "<venue name> <street>
        # <postcode> <town>". Subtract the parts we know and whatever leads is
        # the name.
        m = None if venue else _ADDR_RE.search(html)
        if m:
            txt = unescape(re.sub(r"<[^>]+>", " ", m.group(1)))
            txt = re.sub(r"\s+", " ", txt).strip()
            for known in (street, addr.get("postalCode") or "", addr.get("addressLocality") or ""):
                if known:
                    txt = txt.replace(known, " ")
            venue = re.sub(r"\s+", " ", txt).strip(" ,-")
            # Some pages carry no streetAddress in the JSON-LD, so nothing was
            # subtracted and the whole address survives as the "venue":
            # "Plage Bocca Mar 15 Promenade des Anglais 06000 Nice". A postcode
            # is the tell that an address is still attached; cut at the street
            # number ahead of it. Guarded on the postcode so a venue that is
            # legitimately numbered ("Le 109", "Isola 2000") is left alone.
            if re.search(r"\b\d{5}\b", venue):
                num = re.search(r"\s+\d+\s+\S", venue)
                cut = num.start() if num else re.search(r"\s*\b\d{5}\b", venue).start()
                venue = venue[:cut].strip(" ,-")
        if venue or street:
            out["venue"] = (venue or street)[:120]
        if venue and street and street != venue:
            out["street"] = street[:120]

        # One spec per date. Pick the one covering this event's start, so a
        # summer-long run gets the hours for the night being listed.
        spec = ld.get("openingHoursSpecification")
        specs = spec if isinstance(spec, list) else ([spec] if isinstance(spec, dict) else [])
        iso = start.isoformat()
        for s in specs:
            if not isinstance(s, dict):
                continue
            opens = (s.get("opens") or "")[:5]
            vf, vt = s.get("validFrom"), s.get("validThrough")
            if opens and (not vf or not vt or vf <= iso <= vt):
                out["time"] = opens
                break

        # Fallback: the visible date line. Only 8 of 177 enriched events had
        # openingHoursSpecification on the first live run, yet the time was
        # sitting in plain sight on nearly all of them.
        if "time" not in out:
            m = _VISIBLE_DATE.search(html)
            if m:
                t = _VISIBLE_TIME.search(unescape(m.group(1)))
                if t:
                    hh, mm = int(t.group(1)), int(t.group(2))
                    if 0 <= hh <= 23 and 0 <= mm <= 59:
                        out["time"] = f"{hh:02d}:{mm:02d}"
        return out

    def _event(self, title: str, href: str, block: str, today: date) -> Optional[Event]:
        m = _DATE_PAIR.search(block)
        if not m:
            return None
        start = parse_date(m[1])
        if not start:
            return None
        end = parse_date(m[2]) if m[2] else None
        # "18 November 31 December 2026": only the last date carries the year. Read
        # alone, a bare "18 November" means the NEXT one, so an exhibition open now
        # was filed under next year. The first date borrows the year of the last.
        if end and not re.search(r"\d{4}", m[1]):
            same = parse_date(m[1], default_year=end.year)
            if same:
                start = same if same <= end else parse_date(m[1], default_year=end.year - 1) or start
        if end and end < start:
            end = None
        if (end or start) < today:
            return None

        town = _town(block)
        if not town:
            return None

        # The card lists type/theme labels between the title and the town.
        tail = block.split(title, 1)[-1]
        labels = tail.split(town, 1)[0] if town in tail else tail
        labels = re.sub(r"\s+", " ", labels).strip(" *·-")[:90]

        return Event(
            title=title,
            start=start,
            end=end,
            town=town,
            # The label is this source's own taxonomy, so trust it before
            # guessing from the title; classify() stays as the fallback for the
            # labels _TYPE_TO_CAT deliberately leaves unmapped.
            category=category_from_type(labels) or classify(title, labels),
            url=href if href.startswith("http") else BASE + href,
            note=labels or None,
            source=self.name,
        )


# Towns this feed actually uses, longest first so "Saint-Martin-Vésubie" wins
# over a bare "Saint-Martin".
_TOWNS = sorted([
    "Beaulieu-sur-Mer", "Villefranche-sur-Mer", "Saint-Jean-Cap-Ferrat", "Cap-d’Ail",
    "Cap-d'Ail", "Saint-Laurent-du-Var", "Saint-Martin-Vésubie", "Saint-Martin-du-Var",
    "Saint-André-de-la-Roche", "Saint-Dalmas-le-Selvage", "Saint-Étienne-de-Tinée",
    "Saint-Sauveur-sur-Tinée", "Châteauneuf-Villevieille", "Tourrette-Levens",
    "Roquebillière", "La Bollène-Vésubie", "Cagnes-sur-Mer", "Castagniers",
    "Saint-Jeannet", "Saint-Blaise", "La Colmiane", "Valdeblore", "Isola 2000",
    "Aspremont", "Belvédère", "Colomars", "Duranus", "Falicon", "Gattières",
    "Gilette", "Lantosque", "La Gaude", "La Tour", "La Trinité", "Le Broc",
    "Levens", "Rimplas", "Roubion", "Roure", "Tournefort", "Utelle", "Venanson",
    "Bairols", "Bonson", "Carros", "Clans", "Drap", "Ilonse", "Isola", "Marie",
    "Auron", "Vence", "Èze", "Nice",
], key=len, reverse=True)


def _town(block: str) -> Optional[str]:
    for t in _TOWNS:
        if re.search(rf"(?<![\w-]){re.escape(t)}(?![\w-])", block):
            return t
    return None
