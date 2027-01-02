"""OpenAgenda — the big one for culture.

Most French cultural venues — operas, national theatres, concert halls,
festivals, municipal culture services — publish their programme to OpenAgenda.
Rather than write a fragile bespoke scraper per venue (each with its own JS site
and ticketing subdomain), we read them all at once from the open, no-auth
mirror that Opendatasoft publishes:

    https://public.opendatasoft.com/api/explore/v2.1/catalog/datasets/
        evenements-publics-openagenda/records

This is where the Opéra de Nice, the TNN, the Conservatoire and — with luck —
the Nice Jazz Festival actually live in machine-readable form. One source,
potentially dozens of venues.

Two honest caveats, written down so nobody's surprised:
  * This was built against the API's documented shape, not verified against live
    06 data (the sandbox has no network to it). The first real run is the test;
    a 0-result run warns loudly rather than failing the build.
  * The dataset is national. We filter to the Alpes-Maritimes by department, and
    then again client-side by a 06 postcode, so a mislabelled department can't
    leak Paris events onto a Nice site.
"""
from __future__ import annotations

import json
import logging
import re
from datetime import date, datetime
from typing import Iterator, Optional
from zoneinfo import ZoneInfo

from .. import describe
from ..models import Event, canon_town, classify, stage_concert_scores, stage_or_concert
from .base import HttpScraper, register

log = logging.getLogger(__name__)

API = ("https://public.opendatasoft.com/api/explore/v2.1/catalog/datasets/"
       "evenements-publics-openagenda/records")

# Exact-match filter is the most reliable ODSQL there is. If the field or value
# ever changes the run returns nothing and warns — it can't silently ship wrong
# data. The postcode belt-and-braces below is what actually guarantees 06-only.
#
# The date floor is essential: results are ordered by firstdate_begin ASCENDING,
# and this national dataset holds years of past events. Without a floor the first
# thousands of rows are all in the past, every one gets dropped as "already over",
# and the scraper returns 0 while looking healthy. `lastdate_end >= today` keeps
# still-running exhibitions too, not just events that start in the future.
def _where(today: date) -> str:
    return (f'location_department="Alpes-Maritimes" '
            f"and lastdate_end >= date'{today.isoformat()}'")


PARIS = ZoneInfo("Europe/Paris")


def _local(s: Optional[str]) -> Optional[datetime]:
    """The datetime in Nice's own time.

    `firstdate_begin` / `lastdate_end` come back in UTC ("…T07:30:00+00:00"),
    not in local time. Reading the clock digits straight off the string put every
    OpenAgenda event two hours early in summer and one in winter: France
    Travail's 09:30 "Comprendre les financements" showed at 07:30, and 124
    events sat at a suspicious 07:00 (18 Sep 2026). Near midnight it also moved
    the DATE back a day. Convert first, then read date and time."""
    if not s or len(s) < 10:
        return None
    try:
        dt = datetime.fromisoformat(s.replace("Z", "+00:00"))
    except ValueError:
        return None
    return dt.astimezone(PARIS) if dt.tzinfo else dt


def _iso_date(s: Optional[str]) -> Optional[date]:
    dt = _local(s)
    if dt is not None:
        return dt.date()
    try:
        return date.fromisoformat(s[:10]) if s and len(s) >= 10 else None
    except ValueError:
        return None


def _iso_time(s: Optional[str]) -> Optional[str]:
    if not (s and len(s) >= 16 and s[10] == "T"):
        return None
    dt = _local(s)
    if dt is None:
        return None
    hhmm = dt.strftime("%H:%M")
    return None if hhmm == "00:00" else hhmm      # midnight == "no time given"


def _showtimes(raw) -> Optional[dict]:
    """{day: [start times]} from `timings`, the one field that says which days an
    event really happens. firstdate/lastdate turned an every-other-Sunday comedy
    night into four months of daily shows (25 Dec 2026). None for a one-day event."""
    try:
        slots = json.loads(raw) if isinstance(raw, str) else (raw or [])
    except ValueError:
        return None
    out: dict[str, set] = {}
    for s in slots if isinstance(slots, list) else []:
        b = _local(s.get("begin")) if isinstance(s, dict) else None
        if b:
            t = b.strftime("%H:%M")
            out.setdefault(b.date().isoformat(), set()).update([] if t == "00:00" else [t])
    return {d: sorted(ts) for d, ts in sorted(out.items())} if len(out) > 1 else None


def _category(title: str, kw: str, venue: Optional[str], desc: str, full: str = "",
              ticketed: bool = False) -> str:
    """What an event is: from its title, then its keywords, then where it is held,
    and the description only as a last resort. Poured in together, a comedy whose
    blurb says "danse" was a dance night.

    The place is the weak one of the four, in two ways. A title can end in it
    ("Jeanjass @ Théâtre Lino Ventura"), so whatever follows "@" is not read as
    part of the title. And a theatre hosts concerts too: when the place says
    stage and the blurb says concert, it is a concert. Jeanjass, ZZ Top and Julian
    Marley had all been filed as plays (30 Dec 2026).

    `full` is the long description and `ticketed` says the listing comes from a
    box office (Fnac Spectacles, See Tickets). Those are shows by definition,
    titled with a performer's name and nothing else, so the only question left
    is which kind, and the long text answers it (models.stage_or_concert). It
    is asked before the place, because the place is an arena either way, and
    its answer also settles a title that only says "tournée".
    """
    def first(*parts):
        return next((c for c in (classify(x) for x in parts if x) if c != "autre"), "autre")

    # A title that says what the event is, is believed: a box office does sell
    # a children's carnival and a talk. A word in the blurb is not: nothing a
    # box office sells is a meetup or a market because its text says "il y a
    # des rencontres qui changent une vie" or "fête ses 70 ans".
    def shown(c: str) -> str:
        return "autre" if ticketed and c in ("social", "marche", "business", "atelier") else c

    cat = first(title.split(" @ ")[0], kw)
    if cat != "autre":
        return cat
    # The feed that drops its line breaks welds its words too ("KazaMise en
    # scène : KazaDurée"), and a welded word is not counted.
    text = describe._unweld(f"{title}\n{desc}\n{full}") if (full or desc) else ""
    kind = stage_or_concert(text)
    place, blurb = first(venue), first(desc or full[:400])
    # The long text settles a show's kind. It does not get to overrule a place
    # or a blurb that says the event is something else: the text of a museum's
    # exhibition talks of "mise en scène" and "humour" as well.
    if kind and (ticketed or {place, blurb} <= {"autre", "scene", "concert"}):
        return kind
    if place == "scene" and blurb == "concert":
        # …unless the whole text leans to the stage: a comedian who jokes
        # about playing reggae is still a comedian.
        stage, concert = stage_concert_scores(text)
        return "concert" if concert > stage else "scene"
    return shown(place if place != "autre" else blurb)


#: Agendas on OpenAgenda that are a box office's feed. Their listings are
#: ticketed shows, their keywords are "<producer>, <licence number>", and their
#: short description is the long one with its line breaks taken out.
_BOX_OFFICES = ("fnac spectacles", "seeticket", "see tickets", "ticketmaster", "digitick",
                "francebillet", "france billet", "billetreduc")

#: A price is only a price when it names an amount or says it is free. The
#: same field also holds "Public réservé", "Limité à 10 personnes" and "Don du
#: sang ouvert de 18 à 70 ans".
_PRICED = re.compile(r"\d\s*(?:€|euros?\b|eur\b)|€\s*\d|\bgratuit|\bentr[ée]e\s+libre|\bacc[èe]s\s+libre", re.I)


def _price(conditions: str) -> tuple[Optional[str], bool]:
    """(price as the source wrote it, is it free) from the conditions field.
    price.py gives it the site's one format when the page is built."""
    c = (conditions or "").strip()
    if not c or not _PRICED.search(c):
        return None, False
    from .. import price as pricing
    if pricing.is_free(c):
        return None, True
    return (c[:160], False) if pricing.tidy(c) else (None, False)


def _text(v) -> str:
    if isinstance(v, list):
        v = " ".join(str(x) for x in v)
    return re.sub(r"\s+", " ", str(v or "")).strip()


def _postcode(rec: dict) -> str:
    for k in ("location_postalcode", "location_postal_code", "location_zipcode"):
        v = rec.get(k)
        if v:
            # OpenDataSoft often stores this as an integer, which drops the
            # leading zero: 06000 comes back as 6000. Left-pad the digits to 5
            # so the "starts with 06" department check below actually holds —
            # without this, EVERY Alpes-Maritimes event (all 06xxx) is dropped.
            digits = re.sub(r"\D", "", str(v))
            return digits.zfill(5) if digits else str(v).strip()
    return ""


@register
class OpenAgenda(HttpScraper):
    name = "openagenda"
    label = "OpenAgenda (culture)"
    delay = 0.5

    PAGE = 100          # Opendatasoft v2.1 hard-caps limit at 100
    MAX_PAGES = 40      # 4000 events is far more than the 06 will ever have

    #: Only take the fields we use — smaller responses, faster paging.
    SELECT = ",".join([
        "title_fr", "description_fr", "longdescription_fr", "conditions_fr",
        "keywords_fr", "canonicalurl", "originagenda_title",
        "firstdate_begin", "lastdate_end", "timings",
        "location_name", "location_address", "location_city",
        "location_postalcode", "location_department",
    ])

    def fetch(self) -> Iterator[Event]:
        today = date.today()
        seen: set[str] = set()
        kept = 0

        where = _where(today)
        for page in range(self.MAX_PAGES):
            offset = page * self.PAGE
            url = (f"{API}?where={self._q(where)}"
                   f"&select={self._q(self.SELECT)}"
                   f"&order_by=firstdate_begin&limit={self.PAGE}&offset={offset}")
            r = self.get(url)
            if not r:
                break
            try:
                payload = r.json()
            except Exception:
                log.warning("%s: response wasn't JSON", self.name)
                break

            rows = payload.get("results") or []
            if not rows:
                break

            for rec in rows:
                ev = self._to_event(rec, today)
                if ev is None or ev.fingerprint in seen:
                    continue
                seen.add(ev.fingerprint)
                kept += 1
                yield ev

            total = payload.get("total_count")
            if isinstance(total, int) and offset + self.PAGE >= total:
                break

        if kept == 0:
            log.warning("%s: 0 events — check the API field names / WHERE clause "
                        "against a live response", self.name)

    @staticmethod
    def _q(s: str) -> str:
        from urllib.parse import quote
        return quote(s, safe="")

    def _to_event(self, rec: dict, today: date) -> Optional[Event]:
        title = _text(rec.get("title_fr"))
        start = _iso_date(rec.get("firstdate_begin"))
        if not title or not start:
            return None

        # Belt-and-braces geo filter: national dataset, so never trust the
        # department label alone. If there's a postcode and it isn't 06xxx, drop.
        pc = _postcode(rec)
        if pc and not pc.startswith("06"):
            return None

        end = _iso_date(rec.get("lastdate_end"))
        if end and end < start:
            end = None
        if (end or start) < today:
            return None

        city = _text(rec.get("location_city"))
        town = canon_town(city or None, pc or None)

        venue = _text(rec.get("location_name")) or None
        kw = _text(rec.get("keywords_fr"))
        desc = _text(rec.get("description_fr"))
        # The long description, which was never read: every event has one, and
        # it is the only place a box office's listing says what the show is.
        full = describe.from_html(rec.get("longdescription_fr"))
        origin = _text(rec.get("originagenda_title")).lower()
        # A producer and a licence number are not keywords, and the "short
        # description" that follows them is the tail of the same credit: "et
        # Horatio. Murmuration Level 2…". Neither is kept; the long text is.
        credit = describe.is_credit_label(kw)
        ticketed = credit or any(b in origin for b in _BOX_OFFICES)
        if credit:
            kw = ""
            desc = "" if full else describe.strip_credit(desc)
        if not re.search(r"[A-Za-zÀ-ÿ]{3}", desc):
            desc = ""                                    # "." is a description there
        cat = _category(title, kw, venue, desc, full, ticketed)
        price, free = _price(_text(rec.get("conditions_fr")))

        note_bits = [b for b in (_iso_time(rec.get("firstdate_begin")), kw, desc) if b]

        return Event(
            title=title,
            start=start,
            end=end,
            time=_iso_time(rec.get("firstdate_begin")),
            town=town,
            venue=venue,
            address=_text(rec.get("location_address")) or None,
            category=cat,
            url=_text(rec.get("canonicalurl")) or None,
            note=" · ".join(note_bits)[:400] or None,
            price=price,
            free=free,
            description=full or None,
            source=self.name,
            showtimes=_showtimes(rec.get("timings")),
        )
