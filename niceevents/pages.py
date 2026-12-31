"""What an event's own page says about it, apart from when it is on.

details.py reads these pages for start times. The same page nearly always
carries three more things the listing it came from left out, and until 31 Dec
2026 they were thrown away with the rest of the HTML:

    the description   242 of 447 Explore Nice listings had none on the site,
                      and every one of their pages has a paragraph
    the price         2% of listings showed one
    the venue's name  on its own, apart from the street it stands in

`facts()` is the one reader for all of them, used by details.py for the pages
it visits and by explore_nca for the pages its own scraper visits, so the two
cannot disagree about what a page says.

Structured data first (schema.org Event, which most ticketing and tourist
office pages publish), then the three houses whose pages are worth reading by
hand. Nothing is guessed: no description is better than a site's boilerplate
standing in for one, so a page's <meta description> is never used.
"""
from __future__ import annotations

import json
import re
from html import unescape
from typing import Optional
from urllib.parse import urlsplit

from . import describe
from . import price as pricing

_LD = re.compile(r'<script[^>]+type="?application/ld\+json"?[^>]*>(.*?)</script>', re.S | re.I)


def _walk(x):
    if isinstance(x, dict):
        yield x
        for v in x.values():
            yield from _walk(v)
    elif isinstance(x, list):
        for v in x:
            yield from _walk(v)


def _is_event(o: dict) -> bool:
    t = o.get("@type")
    kinds = t if isinstance(t, list) else [t]
    return any(isinstance(k, str) and k.endswith("Event") for k in kinds) or \
        bool(o.get("startDate") and o.get("name"))


def event_ld(html: str) -> dict:
    """The page's schema.org Event, or {}. The first one: a page that lists a
    run prints the same event once per date."""
    for raw in _LD.findall(html or ""):
        try:
            data = json.loads(raw.strip())
        except ValueError:
            continue
        for o in _walk(data):
            if _is_event(o):
                return o
    return {}


def _one(x):
    return next((v for v in x if isinstance(v, dict)), {}) if isinstance(x, list) else (x if isinstance(x, dict) else {})


def _text(x) -> str:
    return re.sub(r"\s+", " ", unescape(str(x or ""))).strip()


def _offer_price(ld: dict) -> Optional[str]:
    """A price as a string price.py can read, from offers or priceRange."""
    amounts: list[float] = []
    offers = ld.get("offers")
    for o in (offers if isinstance(offers, list) else [offers]):
        if not isinstance(o, dict):
            continue
        cur = str(o.get("priceCurrency") or "EUR").upper()
        if cur not in ("EUR", "€"):
            continue
        for k in ("price", "lowPrice", "highPrice"):
            try:
                amounts.append(float(str(o.get(k)).replace(",", ".")))
            except (TypeError, ValueError):
                pass
    paid = sorted({a for a in amounts if a > 0})
    if paid:
        return f"{paid[0]:g} €" if len(paid) == 1 else f"{paid[0]:g} € - {paid[-1]:g} €"
    rng = _text(ld.get("priceRange"))
    return rng if rng and pricing.tidy(rng) else None


#: Explore Nice answers "what does it cost" in a sentence of its own.
_EXPLORE_PRICE = re.compile(r"The prices? for .{1,200}? (?:are|is)\s*:\s*([^<]{2,220})", re.S)

#: theatres.nice.fr: the text sits between the venue line and the credits.
_TH_BODY = re.compile(r'<p class="lieu">.*?</p>(.*?)(?:<ul class="auteurs"|<p>\s*<b>|<ul class="partage")', re.S)
_TH_FIELD = re.compile(r"<b>\s*([^<:]{3,30}?)\s*:\s*</b>\s*(?:<br\s*/?>)?\s*(.*?)\s*</(?:p|li)>", re.S)
_TH_PLACE = re.compile(r'itemprop="location"[^>]*>(.*?)</span>', re.S)
_TH_ADDR = re.compile(r"<b>\s*Adresse\s*:\s*</b>.*?<span>(.*?)</span>", re.S)

#: anthéa: the story is the first part of the description block.
_AN_BODY = re.compile(r'<section class="spectacle__description[^"]*"[^>]*>(.*?)</section>', re.S)


def _theatres(html: str, out: dict) -> None:
    m = _TH_BODY.search(html)
    lines = [describe.from_html(m.group(1))] if m else []
    fields = {_text(k).lower(): describe.flat(describe.from_html(v)) for k, v in _TH_FIELD.findall(html)}
    for label, key in (("Compagnie", "compagnie"), ("Durée", "durée"), ("Réservations", "infos réservations")):
        if fields.get(key):
            lines.append(f"{label} : {fields[key]}")
    out["desc"] = "\n".join(x for x in lines if x)
    tarif = fields.get("tarif") or fields.get("tarifs") or ""
    if tarif:
        if pricing.is_free(tarif):
            out["free"] = True
        elif pricing.tidy(tarif):
            out["price"] = tarif[:160]
    p = _TH_PLACE.search(html)
    if p:
        out["place"] = _text(re.sub(r"<[^>]+>", " ", p.group(1))) or None
    a = _TH_ADDR.search(html)
    if a:
        addr = _text(re.sub(r"<[^>]+>", " ", a.group(1)))
        out["street"] = re.sub(r"\s*,?\s*\b0?6\d{3}\b.*$", "", addr).strip(" ,") or None


def _anthea(html: str, out: dict) -> None:
    m = _AN_BODY.search(html)
    if not m:
        return
    body = m.group(1)
    # "<h2>l'histoire</h2>…<h2>ce qu'ils en disent</h2>…": the story only. The
    # second part is the director's note, three times as long.
    parts = re.split(r"<h2[^>]*>.*?</h2>", body, flags=re.S)
    story = next((p for p in parts if len(re.sub(r"<[^>]+>|\s+", "", p)) > 40), "")
    out["desc"] = describe.from_html(story)


def _explore(html: str, out: dict) -> None:
    if out["price"] or out["free"]:
        return
    m = _EXPLORE_PRICE.search(html)
    if not m:
        return
    said = _text(m.group(1)).rstrip(".")
    if pricing.is_free(said) or re.match(r"free\b", said, re.I):
        out["free"] = True
    elif pricing.tidy(said):
        out["price"] = said[:160]


def facts(html: str, url: str = "") -> dict:
    """{"desc", "price", "free", "place", "street"} for one event page.

    `desc` is plain lines (describe.from_html) and "" when the page has none;
    `price` is as the page printed it, for price.py to format at build time.
    Never raises: a page that changed shape yields the empty answer.
    """
    out: dict = {"desc": "", "price": None, "free": False, "place": None, "street": None}
    if not html:
        return out
    host = urlsplit(url or "").netloc
    try:
        ld = event_ld(html)
        if ld:
            out["desc"] = describe.from_html(ld.get("description"))
            loc = _one(ld.get("location"))
            out["place"] = _text(loc.get("name")) or None
            addr = loc.get("address")
            if isinstance(addr, dict):
                out["street"] = _text(addr.get("streetAddress")) or None
            if ld.get("isAccessibleForFree") is True:
                out["free"] = True
            price = _offer_price(ld)
            if price and pricing.is_free(price):
                out["free"] = True
            elif price:
                out["price"] = price
        if "theatres.nice.fr" in host:
            _theatres(html, out)
        elif "anthea-antibes" in host:
            _anthea(html, out)
        elif "explorenice" in host:
            _explore(html, out)
    except Exception:                                 # a page is never worth a crash
        pass
    if out["free"]:
        out["price"] = None
    if out["place"] and re.fullmatch(r"[\d\s]+", out["place"]):
        out["place"] = None
    return out
