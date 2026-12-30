"""Opéra Nice Côte d'Azur — the whole programme, not a third of it.

The Opéra is the largest cultural venue in the city and the site was carrying
about a quarter of what it puts on: 26 dates against the 82 the house itself
lists, picked up second-hand from nice.fr and the tourist office, which between
them publish whichever performances they happen to feature. Someone looking for
Tristan et Isolde found two of its dates and concluded the rest were sold out.

The house's own agenda is one server-rendered list with schema.org microdata on
every entry, and the markup is unusually complete — one <article> per
PERFORMANCE (not per production), each carrying its own date, start time, venue,
price band and booking link:

    <article itemtype="https://schema.org/Event">
      <h2 itemprop="name">Musique de chambre</h2>
      <p itemprop="location" ...><span itemprop="name">Opéra Nice Côte d'Azur</span>
        <meta itemprop="addressLocality" content="Nice, France">
      <p itemprop="eventSchedule" ...>
        <meta itemprop="startDate" content="2027-01-25">
        <meta itemprop="startTime" content="12:15:00">
      <a href=".../agenda/type-evenement/concert/">Concert</a>
      <span class="event--price">12€</span>

So this reads the meta tags, not the visible text: the <time> elements render a
start and an end as two sibling tags with nothing to say which is which, and
reading those is how a 12h15 recital becomes two events at 12h15 and 13h15.

Nine venues appear, not one — the Opéra programmes the Palais des Rois Sardes,
the Musée Chagall, L'Artistique and others, and each article names its own. All
are in Nice.

No season filter: /agenda/ alone lists everything upcoming, so a new season
needs no edit here.
"""
from __future__ import annotations

import logging
import re
from datetime import date
from typing import Iterator, Optional

from ..models import Event, classify, parse_date
from .base import HttpScraper, register

BASE = "https://www.opera-nice.org"
AGENDA = f"{BASE}/agenda/"
#: The list is paginated. Four pages today; the cap is a guard against a
#: pagination change turning this into an unbounded crawl, not a real limit.
MAX_PAGES = 12

log = logging.getLogger(__name__)

_ARTICLE = re.compile(
    r'<article[^>]+itemtype="https://schema\.org/Event".*?</article>', re.S)
_H2 = re.compile(r'<h2 itemprop="name"[^>]*>(.*?)</h2>', re.S)
_PLACE = re.compile(r'itemprop="location".*?itemprop="name">(.*?)</span>', re.S)
_TYPE = re.compile(r'/agenda/type-evenement/([^/"]+)/')
#: A per-performance page, e.g. /agenda/musique-de-chambre/20270125-1215/.
_PERF_LINK = re.compile(r'href="(' + re.escape(BASE) + r'/agenda/[^"]*?/\d{8}-\d{4}/)"')
#: Failing that, the production's own page.
_PROD_LINK = re.compile(r'href="(' + re.escape(BASE) + r'/agenda/(?!type-evenement/)[^"#]+/)"')
_PRICE = re.compile(r'class="event--price">([^<]*)<')
_TAGS = re.compile(r"<[^>]+>")
_PAGE_LINK = re.compile(r"/agenda/page/(\d+)/")
#: The house labels a free event either way.
_FREE = re.compile(r"\bgratuit|entr[ée]e\s+libre", re.I)
#: "Musique de chambre 2026-2027" is one series, not a show with a year in its
#: name. The season suffix is the site's own filing, and it reads as noise on a
#: row that already carries the date.
_SEASON_SUFFIX = re.compile(r"\s*[-–]?\s*(?:saison\s*)?20\d{2}\s*[-/]\s*20\d{2}\s*$", re.I)

#: The house's own event-type slugs, mapped onto this site's categories. An
#: unlisted slug falls through to classify(), which reads the title.
_TYPES = {
    "opera": "concert", "concert": "concert", "spectacle-musical": "concert",
    "afterwork": "concert",
    "ballet": "danse",                 # a ballet belongs with dance, not theatre
    "spectacle": "scene", "theatre": "scene",
    "rencontre": "atelier", "conference": "atelier",
    "exposition": "expo", "visite": "visite",
}


def _text(raw: Optional[str]) -> str:
    if not raw:
        return ""
    return re.sub(r"\s+", " ", _TAGS.sub("", raw)).replace("&nbsp;", " ").strip()


def _meta(block: str, prop: str) -> Optional[str]:
    m = re.search(r'<meta itemprop="%s" content="([^"]*)"' % prop, block)
    return m.group(1).strip() if m and m.group(1).strip() else None


@register
class OperaNice(HttpScraper):
    name = "opera_nice"
    label = "Opéra Nice Côte d'Azur"

    def fetch(self) -> Iterator[Event]:
        today = date.today()
        seen: set[str] = set()
        page = 1
        last = 1
        while page <= min(last, MAX_PAGES):
            url = AGENDA if page == 1 else f"{AGENDA}page/{page}/"
            r = self.get(url)
            if not r:
                log.warning("%s: %s did not answer", self.name, url)
                break
            html = r.text
            if page == 1:
                pages = [int(n) for n in _PAGE_LINK.findall(html)]
                last = max(pages) if pages else 1
            found = 0
            for block in _ARTICLE.findall(html):
                ev = self._to_event(block, today)
                if ev and ev.fingerprint not in seen:
                    seen.add(ev.fingerprint)
                    found += 1
                    yield ev
            log.info("%s: page %d gave %d event(s)", self.name, page, found)
            page += 1

    def _to_event(self, block: str, today: date) -> Optional[Event]:
        h2 = _H2.search(block)
        title = _SEASON_SUFFIX.sub("", _text(h2.group(1))) if h2 else ""
        start = parse_date(_meta(block, "startDate") or "")
        if not title or not start or start < today:
            return None

        end = parse_date(_meta(block, "endDate") or "")
        if end and end <= start:
            end = None

        # The meta tags, never the <time> elements: the visible pair is a start
        # and an end with nothing to tell them apart, and reading those turns a
        # one-hour recital into two separate concerts an hour apart.
        tm = (_meta(block, "startTime") or "")[:5] or None

        place = _PLACE.search(block)
        venue = _text(place.group(1)) if place else self.label
        # "Nice, France" — the site wants the commune on its own.
        town = (_meta(block, "addressLocality") or "Nice").split(",")[0].strip()

        link = _PERF_LINK.search(block) or _PROD_LINK.search(block)
        kind = _TYPE.search(block)
        cat = _TYPES.get(kind.group(1)) if kind else None

        price_txt = _PRICE.search(block)
        price = _text(price_txt.group(1)) if price_txt else None
        free = bool(price and _FREE.search(price))

        return Event(
            title=title,
            start=start,
            end=end,
            time=tm,
            venue=venue,
            town=town,
            url=link.group(1) if link else AGENDA,
            category=cat or classify(title),
            price=None if free else price,
            free=free,
            source=self.name,
        )
