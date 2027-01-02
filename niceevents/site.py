"""Static site generator.

Renders the DB into dist/index.html + dist/events.json.

The page is deliberately one self-contained file with the data inlined: no API,
no server, no build step at view time. That's what makes it hostable free on
GitHub Pages and instant to load.

Submissions: a static host can't accept a POST, so the form hands off to
whatever SUBMIT_ENDPOINT you configure (Formspree, Netlify, a Worker). With no
endpoint set it degrades to a prefilled GitHub issue link, which needs no
backend at all. See README.
"""
from __future__ import annotations

import html
import json
import os
import re
import shutil
import sqlite3
import unicodedata
from datetime import date, datetime, timedelta
from html import escape as html_escape
from pathlib import Path
from typing import Optional

from jinja2 import Environment, FileSystemLoader, select_autoescape

from . import db
from .cancellations import mark_cancelled
from . import describe, lead
from .suppress import drop_suppressed
from .noise import drop_noise
from . import details, geocode, placed
from . import landing
from . import price as pricing
from . import quality, venues
from .audience import AUDIENCES, audiences
from .doing import WORDS, doing
from .models import (DISPLAY_CATEGORIES, _title_key, canon_town, category_from_type, classify,
                     stage_or_concert,
                     out_of_area, names_a_town_elsewhere,
                     ld_datetime, paris_offset,
                     extra_categories, slugify,
                     weekly_weekdays)
from .overrides import apply_override
from .schema import event_ld
from .scrapers.harvest import _price_from_text, _town_from_text

TPL_DIR = Path(__file__).resolve().parent.parent / "templates"

SITE_TITLE = os.environ.get("SITE_TITLE", "What's on in Nice")
SUBMIT_ENDPOINT = os.environ.get("SUBMIT_ENDPOINT", "")
GITHUB_REPO = os.environ.get("GITHUB_REPO", "")  # e.g. "maddalena/nice-events"

#: Tip-jar link shown in the About panel. Blank hides the button. Set it to the
#: full URL of the page — "https://buymeacoffee.com/<name>", "https://ko-fi.com/<name>"
#: — and nothing else needs changing. Deliberately a plain link rather than the
#: platform's embed script, which would be the only third-party JavaScript and
#: cookies on the site and would make the "no tracking" line in that same panel
#: untrue.
COFFEE_URL = os.environ.get("COFFEE_URL", "https://buymeacoffee.com/whatsonnice")

# Supabase. Both of these are baked into the published HTML on purpose — the
# anon key is an identifier, not a password, and Row Level Security is what
# actually guards the table (see supabase/schema.sql). The service_role key is
# a different animal entirely: it bypasses RLS, is read only by the scrape step
# from a GitHub *secret*, and must never reach this module or the template.
def _clean_supabase_url(raw: str) -> str:
    """Normalise to the Supabase project root (…supabase.co).

    A common misconfiguration is pasting the full REST endpoint
    (…supabase.co/rest/v1) as SUPABASE_URL. The client then appends
    "/rest/v1/submissions" again, producing "…/rest/v1/rest/v1/submissions",
    which PostgREST rejects with PGRST125 "Invalid path specified in request URL".
    Stripping a trailing /rest[/v1] here makes either form work.
    """
    u = (raw or "").strip().rstrip("/")
    for suffix in ("/rest/v1", "/rest"):
        if u.endswith(suffix):
            u = u[: -len(suffix)]
    return u.rstrip("/")


SUPABASE_URL = _clean_supabase_url(os.environ.get("SUPABASE_URL", ""))
SUPABASE_ANON_KEY = os.environ.get("SUPABASE_ANON_KEY", "")


def _canonical_host() -> str:
    """Production host for absolute short links (whatsonnice.com/<slug>).

    Env override wins; otherwise read it from static/CNAME so the printed link and
    QR are correct even when the site is built and previewed somewhere else.
    """
    h = os.environ.get("SITE_HOST", "").strip()
    if h:
        return h
    cname = Path(__file__).resolve().parent.parent / "static" / "CNAME"
    if cname.is_file():
        lines = cname.read_text(encoding="utf-8").strip().splitlines()
        return lines[0].strip() if lines else ""
    return ""


def _collapse_overlaps(events: list[dict]) -> list[dict]:
    """Merge same-title, same-town events whose dates overlap into one row.

    Two sources describing the same run — a curated multi-day entry (e.g. a
    festival "19–26 Jul") and a scraper that lists it once per night — have
    different start dates, so they get different fingerprints and survive as
    separate rows: the exact "why is this doubled?" the DB-level dedup can't
    catch. Here, at render time, we group by normalised title + town, sweep the
    date ranges, and fold any overlapping cluster into a single event spanning
    their union. Non-overlapping repeats (a weekly class on separate nights)
    keep their own rows — they don't overlap, so they're left alone.
    """
    def d(s: str) -> date:
        return date.fromisoformat(s)

    # Cluster near-duplicate titles within a town: the same event from two sources
    # often differs only in wording ("Coun - Libera l'Art" vs "Coun. Libera l'Art
    # au Palais Lascaris", or "…un prêt d'exception" vs "…un prêt d'exception au
    # musée"). Exact-key grouping misses these, so also merge when one normalised
    # title is a word-boundary prefix of another (>= 8 chars, so short generic
    # titles aren't swallowed). The date sweep below still keeps non-overlapping
    # repeats apart.
    MIN_PREFIX = 8
    by_town: dict[str, list[dict]] = {}
    for e in events:
        by_town.setdefault(e.get("town", ""), []).append(e)

    def _root_key(sorted_keys: list[str], root: dict[str, str], tk: str) -> str:
        for shorter in sorted_keys:
            if shorter == tk:
                break                                   # only strictly shorter keys precede it
            # The prefix must be a real, multi-word title (>= 3 words), so a
            # one-word series name ("Belaprem") never swallows its per-night acts
            # ("Belaprem — Do Brasil"), while "Coun - Libera l'Art" still absorbs
            # "Coun. Libera l'Art au Palais Lascaris".
            if len(shorter) >= MIN_PREFIX and shorter.count("-") >= 2 and tk.startswith(shorter + "-"):
                return root.get(shorter, shorter)
        return tk

    groups: dict[tuple, list[dict]] = {}
    for town, evs in by_town.items():
        keys = sorted({_title_key(e.get("title", "")) for e in evs}, key=len)
        root: dict[str, str] = {}
        for k in keys:
            root[k] = _root_key(keys, root, k)
        for e in evs:
            ck = root[_title_key(e.get("title", ""))]
            groups.setdefault((ck, town), []).append(e)

    out: list[dict] = []
    for evs in groups.values():
        if len(evs) == 1:
            out.append(evs[0])
            continue
        evs.sort(key=lambda e: (e["start"], e.get("end") or e["start"]))
        cluster: list[dict] = []
        c_start = c_end = None
        for e in evs:
            s, en = d(e["start"]), d(e.get("end") or e["start"])
            if cluster and s <= c_end:                 # overlaps the open cluster
                cluster.append(e)
                c_end = max(c_end, en)
            else:
                if cluster:
                    out.append(_merge_cluster(cluster, c_start, c_end))
                cluster, c_start, c_end = [e], s, en
        if cluster:
            out.append(_merge_cluster(cluster, c_start, c_end))

    out.sort(key=lambda e: (e["start"], e.get("title", "")))
    return out


#: Categories where each day is a performance you book, not a door left open.
_SHOWS = {"scene", "concert", "danse"}


def _put_dates(e: dict, shows: dict, today: Optional[date] = None) -> None:
    """Pin an event to the days it is really on: {day: [times]}, in place.

    `start` becomes the NEXT of those days, so everything that only knows about
    start and end (the landing pages, the structured data, the app) is right too.
    """
    t = (today or date.today()).isoformat()
    left = {d: list(ts) for d, ts in sorted(shows.items()) if d >= t}
    for k in ("dates", "showtimes"):
        e.pop(k, None)
    if not left:
        return
    days = list(left)
    e["start"] = days[0]
    e.pop("end", None)
    if len(days) > 1:
        e["end"], e["dates"] = days[-1], days
    if len({tuple(ts) for ts in left.values()}) == 1 and len(left[days[0]]) < 2:
        if left[days[0]]:
            e["time"] = left[days[0]][0]
    else:
        e.pop("time", None)                   # a different hour on different days
        e["showtimes"] = {d: ts for d, ts in left.items() if ts}


def _apply_performances(events: list[dict], pages: dict, today: Optional[date] = None) -> int:
    """Give each multi-day row its real days, where its source states them.

    A row saying 13 December to 25 April is one thing if it is an exhibition and
    another if it is a comedy night every other Sunday: the page put the second on
    all 133 days (25 Dec 2026). Something open most days of its run stays a run.
    """
    n = 0
    for e in events:
        raw = e.pop("showtimes", None)
        try:
            shows = json.loads(raw) if isinstance(raw, str) else (raw or {})
        except ValueError:
            shows = {}
        if not e.get("end") or e["end"] <= e["start"]:
            continue
        shows = shows or details.performances(e, pages.get(e.get("url") or ""))
        if not shows or e.get("category") == "expo":
            continue
        days = sorted(shows)
        span = (date.fromisoformat(days[-1]) - date.fromisoformat(days[0])).days + 1
        if e.get("category") not in _SHOWS and len(days) >= 0.6 * span:
            continue                          # a fair, a market, a museum: open throughout
        _put_dates(e, shows, today)
        n += 1
    return n


def _merged_dates(members: list[dict]) -> dict:
    """{day: [times]} for rows being folded together when one of them knows its real
    days. Another source's bare first-to-last range then adds nothing."""
    if not any(m.get("dates") for m in members) or any(m.get("category") == "expo" for m in members):
        return {}
    out: dict[str, set] = {}
    for m in members:
        if not m.get("dates") and (m.get("end") or m["start"]) != m["start"]:
            continue
        for d in m.get("dates") or [m["start"]]:
            ts = (m.get("showtimes") or {}).get(d) or ([m["time"]] if m.get("time") else [])
            out.setdefault(d, set()).update(ts)
    return {d: sorted(ts) for d, ts in sorted(out.items())}


_MONTHS_ABBR = ["", "Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]


def _fmt_day(iso: str) -> str:
    _, m, d = iso.split("-")
    return f"{int(d)} {_MONTHS_ABBR[int(m)]}"


#: How far ahead counts as "what's on now". Inside this window a repeating event
#: keeps one row per date; beyond it the remaining dates fold into a single row.
#: Matches the six-week window the site promises.
#:
#: This number is the whole trade-off, so it is one edit to tune: raise it and the
#: page carries more real dates, lower it and the page is shorter but goes back to
#: hiding dates behind an "Also on" line.
_NEAR_DAYS = 42


def _adjacent_blocks(evs: list[dict]) -> list[list[dict]]:
    """Split date-sorted events into blocks of consecutive (or same) nights.

    A theatre run playing Thursday, Friday and Saturday arrives as three rows and
    is ONE thing playing three nights. A milonga on three consecutive Thursdays is
    three separate nights out. The gap between dates is what tells them apart.
    """
    blocks: list[list[dict]] = []
    for e in evs:
        s = date.fromisoformat(e["start"])
        if blocks:
            last = blocks[-1]
            last_end = max(date.fromisoformat(x.get("end") or x["start"]) for x in last)
            # A theatre run is one production across several nights and every
            # night links to the same page. A bar crawl that runs every Friday
            # AND every Saturday is two separate bookings that happen to be
            # next to each other, and merging them published "7 - 8 August"
            # for a tour whose link only covers the 7th. Same listing, one
            # run; different listings, different nights out.
            same_listing = (
                not e.get("url")
                or any(x.get("url") == e.get("url") for x in last)
            )
            if (s - last_end).days <= 1 and same_listing:
                last.append(e)
                continue
        blocks.append([e])
    return blocks


def _run_row(block: list[dict]) -> dict:
    """One row for a block of consecutive nights: a single date, or a span."""
    if len(block) == 1:
        return block[0]
    start = date.fromisoformat(block[0]["start"])
    end = max(date.fromisoformat(e.get("end") or e["start"]) for e in block)
    return _merge_cluster(block, start, end)


def _fold_tail(rows: list[dict]) -> dict:
    """Fold far-future repeats into one row, with the other dates in the note."""
    first = rows[0]
    start = date.fromisoformat(first["start"])
    end = date.fromisoformat(first.get("end") or first["start"])
    base = _merge_cluster(rows, start, end)
    others = [] if base.get("dates") else [r["start"] for r in rows[1:]]
    if others:
        shown = others[:4]
        summ = "Also on " + ", ".join(_fmt_day(x) for x in shown)
        if len(others) > len(shown):
            summ += " +%d more" % (len(others) - len(shown))
        base["note"] = (base["note"] + " · " + summ) if base.get("note") else summ
    base["recurring"] = True
    return base


def _collapse_recurring(events: list[dict], today: Optional[date] = None) -> list[dict]:
    """Tidy repeats at the SAME venue without hiding the ones happening soon.

    Grouped by title + venue + town. Venue is load-bearing: it's what tells "the
    Musée Matisse tour, on many dates" apart from "two different brocantes that
    happen to share a generic name". Events with no venue are left exactly as they
    are — without one we can't tell a genuine repeat from a coincidence.

    Each group is then handled in two steps.

    1. Consecutive nights fold into ONE row spanning them. A show playing 10, 11
       and 12 September is one run, and three identical cards in a row is noise.

    2. Whatever repeats are left keep a row EACH inside the next `_NEAR_DAYS`; only
       the dates beyond that fold into a single "Also on …" row.

    Step 2 is the fix for a real bug, so please don't collapse it back. This
    function used to fold every date of a repeat into one row anchored on the
    first, which meant the published feed carried 6 of the 41 tango milongas the
    scraper had correctly found: every milonga after the first of its kind simply
    was not on the site on the night it happened. On a what's-on, an event that
    does not appear on its own date has been lost, however tidy the page looks.
    """
    today = today or date.today()
    horizon = today + timedelta(days=_NEAR_DAYS)

    groups: dict[tuple, list[dict]] = {}
    out: list[dict] = []
    for e in events:
        v = slugify(e.get("venue") or "")
        if not v:
            out.append(e)
            continue
        groups.setdefault((_title_key(e.get("title", "")), v, e.get("town", "")), []).append(e)

    for evs in groups.values():
        if len(evs) == 1:
            out.append(evs[0])
            continue
        evs.sort(key=lambda e: (e["start"], e.get("end") or e["start"]))
        runs = [_run_row(b) for b in _adjacent_blocks(evs)]
        near = [r for r in runs if date.fromisoformat(r["start"]) <= horizon]
        far = [r for r in runs if date.fromisoformat(r["start"]) > horizon]
        out.extend(near)
        if far:
            out.append(_fold_tail(far))

    out.sort(key=lambda e: (e["start"], e.get("title", "")))
    return out


#: Filler that carries no identity: two titles differing only in these are the
#: same event. Kept deliberately short, because a word left out of this list
#: can only ever PREVENT a merge, while a word wrongly in it CAUSES one.
#:
#: NOT filler, and why each was taken back out: "guidée" and "libre", because a
#: guided tour and a free visit of the same gardens are different activities
#: (Villa Arson listed both, and treating "guidée" as filler merged them);
#: "nocturne", because a night visit is not the day visit; "session", "séance"
#: and "partie", because they are exactly what tells two sittings apart.
_DUP_GENERIC = set((
    "inauguration collective conference conferences dans auditorium rencontre "
    "presentation edition journee journees europeennes patrimoine"
).split())

#: Words that mark a different VERSION of the same thing. If one title has one
#: and the other does not, they are two events, however much else they share.
#:
#: This is what containment alone gets wrong. "Visite du château de Nice" sits
#: entirely inside "Visite nocturne du château de Nice", so a shorter-inside-
#: longer rule calls them the same, but a night visit is not the day visit. A
#: lead-in like "Une visite du passé :" is harmless extra wording; "nocturne",
#: "guidée", "libre", "enfants" change what you would be going to.
#:
#: "famille" is deliberately absent: "Matinées de jeux" and "Matinées de jeux en
#: famille", same library, same hour, are one event described two ways.
_VARIANT_WORDS = set((
    "nocturne nuit guidee guidees libre enfant enfants adulte adultes junior "
    "session seance partie "
    # One hall, one week, two camps: a swimming camp is not the climbing camp.
    "climbing swimming escalade natation"
).split())

#: Venue words that are addresses or kinds of building, so "Musée national Marc
#: Chagall" and "Musée Marc Chagall Avenue du Docteur Ménard" reduce to the same
#: thing: {marc, chagall}.
_VENUE_GENERIC = set((
    "musee museum national nationale municipal salle espace centre center place "
    "avenue av rue boulevard bd quai chemin route allee impasse cours square "
    "le la les l de du des d et en au aux docteur saint sainte st ste nice"
).split())


def _fold_words(text: Optional[str], drop: set) -> set:
    t = unicodedata.normalize("NFD", (text or "").lower())
    t = "".join(c for c in t if not unicodedata.combining(c))
    t = re.sub(r"[^a-z0-9]+", " ", t)                  # underscores, quotes, colons
    return {w for w in t.split() if len(w) >= 3 and w not in drop}


def _dup_words(title: Optional[str]) -> set:
    return _fold_words(title, _CARD_STOP | _DUP_GENERIC)


def _venue_words(venue: Optional[str]) -> set:
    return _fold_words(venue, _VENUE_GENERIC)


def _near(a: str, b: str) -> bool:
    """Equal, or one typo apart in a long word: "bouderbala" / "bourderbala"."""
    if a == b:
        return True
    if abs(len(a) - len(b)) > 1:
        return False
    # A plural is not a typo and needs no minimum length: "plume" / "plumes",
    # "salon" / "salons", "femme" / "femmes". Three pairs in the feed on
    # 30 Dec 2026 were one event listed twice by the city's own agenda, a
    # letter apart: "Mille et une plume(s)", "Salon(s) Studyrama".
    if len(a) != len(b) and min(len(a), len(b)) >= 4:
        short, long_ = sorted((a, b), key=len)
        if long_ == short + "s" or long_ == short + "x":
            return True
    # One letter added or dropped: five letters is enough ("ferie" / "feerie").
    # One letter CHANGED needs six, because at five that joins real pairs of
    # different words ("conte" / "comte", "salle" / "selle").
    if len(a) != len(b):
        if min(len(a), len(b)) < 5:
            return False
        short, long_ = sorted((a, b), key=len)
        return any(long_[:i] + long_[i + 1:] == short for i in range(len(long_)))
    if len(a) < 6:
        return False
    return sum(x != y for x, y in zip(a, b)) == 1


def _contained(small: set, big: set) -> bool:
    """Every word of `small` is in `big`, allowing one typo in a long word."""
    return all(w in big or any(_near(w, x) for x in big) for w in small)


#: Version words that are also ordinary words in a show's name. "Libre" keeps a
#: free visit apart from a guided one, and it is also the title of Yann
#: Guillarme's tour; "nuit" keeps a night visit apart, and Morgane Cadignan's
#: show is "La Nuit Je Mens"; "partie" marks a second sitting, and every concert
#: with a support act says "1ère partie". The hard ones (nocturne, guidée,
#: enfants, natation…) are never relaxed.
_SOFT_VARIANTS = {"libre", "nuit", "partie", "session", "seance"}
_SUBTITLE_SEP = re.compile(r"^\s*(?:[-–—:+|(,/]|\bde\b|\bpar\b|\bavec\b)")


def _plain(title: Optional[str]) -> str:
    t = unicodedata.normalize("NFD", (title or "").lower())
    t = "".join(c for c in t if not unicodedata.combining(c))
    return re.sub(r"\s+", " ", re.sub(r"[’'«»\"!?.]", " ", t)).strip()


def _is_subtitle(a: dict, b: dict, clash: set) -> bool:
    """The longer title is the shorter one plus a subtitle, from another source:
    "Yann Guillarme" and "Yann Guillarme - Libre ! - Tournée", "Pauline Croze"
    and "Pauline Croze + 1ère partie : Fanny", "Jean-Benoît Diallo" and "Libre
    Arbitre de Jean-Benoît Diallo". The version word is then part of a name, not
    a different version of the evening. Only for the soft words, only across two
    sources (one source listing both IS listing two things), and only when the
    shorter title sits whole at one end with a separator beside it — so "Visite
    libre du jardin" never joins "Visite guidée du jardin"."""
    if not clash <= _SOFT_VARIANTS or a.get("source") == b.get("source"):
        return False
    short, long_ = sorted((_plain(a.get("title")), _plain(b.get("title"))), key=len)
    if len(short) < 6 or short == long_:
        return False
    if long_.startswith(short):
        return bool(_SUBTITLE_SEP.match(long_[len(short):]))
    if long_.endswith(short):
        return bool(re.search(r"(?:[-–—:|,/]|\bde|\bpar|\bavec)\s*$", long_[:-len(short)]))
    return False


def _same_listing(a: dict, b: dict) -> bool:
    """Two rows describing one event, worded differently by two sources.

    The prefix check in _collapse_overlaps only catches a shared START: "Coun -
    Libera l'Art" inside "Coun. Libera l'Art au Palais Lascaris". It misses the
    shared part sitting in the middle or at the end, which is the common case
    when one source adds a lead-in: "Une visite du passé : comment les archives
    peuvent redonner vie…" against "Comment les archives peuvent redonner vie…",
    or "Inauguration de l'image_Satellite" against "Exposition collective de
    L'Image Satellite". So: same dates, same place, and every distinctive word of
    the shorter title present in the longer.

    Built to under-merge. A false merge hides a real event, which is worse than
    showing one twice, so each condition below refuses rather than guesses:
      * identical date range, same town
      * a venue on both, one's distinctive words contained in the other's
      * at least TWO distinctive title words
      * no version-marking word in one title but not the other (_VARIANT_WORDS),
        so "Visite du château" does not swallow "Visite nocturne du château"
      * for a single-day event, the same time if both give one. Two times on the
        same day is most likely two sessions of the same talk.
    """
    if a["start"] != b["start"] or (a.get("end") or a["start"]) != (b.get("end") or b["start"]):
        return False
    if (a.get("town") or "") != (b.get("town") or ""):
        return False
    va, vb = _venue_words(a.get("venue")), _venue_words(b.get("venue"))
    ta, tb = _dup_words(a.get("title")), _dup_words(b.get("title"))
    st, lt = sorted((ta, tb), key=len)
    if not a.get("venue") and not b.get("venue"):
        # Neither row names a place, so the venue test below has nothing to
        # compare and used to refuse outright. That left "Féerie de Noël" and
        # "Férie de Noël" in Carros, same source, same day, as two events. With
        # no venue to lean on the titles must match word for word (a typo
        # allowed) in BOTH directions, and the times must not disagree.
        if len(st) < 2 or len(ta) != len(tb) or not (_contained(ta, tb) and _contained(tb, ta)):
            return False
        return not (a.get("time") and b.get("time") and a["time"] != b["time"])
    if not va or not vb:
        return False
    sv, lv = sorted((va, vb), key=len)
    if not sv <= lv:
        return False
    if (ta ^ tb) & _VARIANT_WORDS and not _is_subtitle(a, b, (ta ^ tb) & _VARIANT_WORDS):
        return False                                   # a different version of it
    if len(st) >= 2 and _contained(st, lt):
        pass                                           # same words (a typo allowed)
    else:
        # Worded differently by different sources, but the same place at the same
        # minute and most of the words in common: one match listed three ways
        # ("Match OGC Nice -Lille", "OGC Nice vs LOSC Lille", "Match Ligue 1 – OGC
        # NICE / LOSC", Allianz Riviera, 17:15, 20 Sep 2026). Needs an exact time
        # on both, which two different shows in one venue never share.
        # A one-word title counts too ("Chopin" and "Chopin - Récital de piano",
        # Opéra de Nice, 18:00): same place, same minute, that one word shared.
        shared = len(ta & tb)
        if not (st and a.get("time") and a.get("time") == b.get("time")
                and shared >= min(2, len(st)) and shared >= 0.6 * len(st)):
            return False
    single_day = (a.get("end") or a["start"]) == a["start"]
    if single_day and a.get("time") and b.get("time") and a["time"] != b["time"]:
        # Two times on one day are two sittings — when ONE source lists both.
        # Two sources half an hour apart are the doors and the show: the hall
        # says 20:00, the ticket seller says 20:30, and it is one evening.
        # "Yann Guillarme" 20:30 (the city) and "Yann Guillarme - Libre ! -
        # Tournée" 20:00 (OpenAgenda), Théâtre Lino Ventura, 12 March 2027, and
        # five more like it on 30 Dec 2026.
        if a.get("source") == b.get("source") or _minutes_apart(a["time"], b["time"]) > DOORS_GAP_MIN:
            return False
    return True


#: How far apart two sources may put the start of the same evening. Doors and
#: curtain are rarely more than half an hour apart; an hour would start joining
#: a 19:00 talk to the 20:00 concert that follows it.
DOORS_GAP_MIN = 30


def _minutes_apart(a: str, b: str) -> int:
    try:
        return abs((int(a[:2]) * 60 + int(a[3:5])) - (int(b[:2]) * 60 + int(b[3:5])))
    except (ValueError, IndexError):
        return 10 ** 6


#: Something you go to at a set hour that NAMES an exhibition without being it:
#: its opening or closing party, a guided tour of it, a workshop or screening
#: around it. Never folded into the run by _within_run. Checked on the raw
#: title, because _CARD_STOP drops some of these from the words _dup_words
#: compares. "Visite commentée de l'exposition « Lévitation »" (19 and 20 Sep)
#: would otherwise vanish into "Exposition Lévitation de Mathieu Forget".
_OCCASION_WORDS = set((
    "vernissage vernissages finissage finissages visite visites commentee "
    "commentees atelier ateliers projection projections ouverture ouvertures"
).split())


def _span_days(e: dict) -> int:
    return (date.fromisoformat(e.get("end") or e["start"]) - date.fromisoformat(e["start"])).days + 1


def _within_run(inner: dict, run: dict) -> bool:
    """`inner` is a shorter listing of the run `run`: an exhibition listed for its
    whole run by one source and for its opening weekend, or day by day, by
    another. _same_listing cannot see these, because it needs identical dates.

    Le 109, September 2026: "Dériver encore" (19 Sep - 10 Oct), "Exposition
    collective de L'Image Satellite « Dériver encore »" (19-20 Sep) and
    "Inauguration de l'image_Satellite" (one row on the 19th, one on the 20th)
    are one exhibition, and were four rows under it.

    Same conditions as _same_listing, except the dates: the run lasts at least
    two days and `inner` sits wholly inside it. Plus the same category, so a talk
    named after an exhibition is not swallowed by it, and no vernissage."""
    if _span_days(run) < 2 or _span_days(inner) >= _span_days(run):
        return False
    if not (run["start"] <= inner["start"] and
            (inner.get("end") or inner["start"]) <= (run.get("end") or run["start"])):
        return False
    if (inner.get("town") or "") != (run.get("town") or ""):
        return False
    if inner.get("category") != run.get("category"):
        return False
    vi, vr = _venue_words(inner.get("venue")), _venue_words(run.get("venue"))
    if not vi or not vr:
        return False
    sv, lv = sorted((vi, vr), key=len)
    if not sv <= lv:
        return False
    ti, tr = _dup_words(inner.get("title")), _dup_words(run.get("title"))
    st, lt = sorted((ti, tr), key=len)
    # A typo allowed, as in _same_listing: "Thélonius & Lola" for two nights from
    # the theatre and "Théolonius & Lola" night by night from the city.
    if len(st) < 2 or not _contained(st, lt):
        return False
    raw_i, raw_r = _fold_words(inner.get("title"), set()), _fold_words(run.get("title"), set())
    if (raw_i ^ raw_r) & (_VARIANT_WORDS | _OCCASION_WORDS):
        return False
    return True


def _collapse_same_venue(events: list[dict]) -> list[dict]:
    """Fold rows that _same_listing or _within_run say are one event. The
    survivor is the row carrying the most information, then the fuller title;
    gaps are filled from the others, as _merge_cluster does, and the dates
    become the whole span the group covers."""
    by_day: dict[tuple, list[int]] = {}
    by_town: dict[str, list[int]] = {}
    for i, e in enumerate(events):
        by_day.setdefault((e["start"], e.get("town") or ""), []).append(i)
        by_town.setdefault(e.get("town") or "", []).append(i)

    parent = list(range(len(events)))

    def find(i: int) -> int:
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i

    for idxs in by_day.values():
        for x in range(len(idxs)):
            for y in range(x + 1, len(idxs)):
                i, j = idxs[x], idxs[y]
                if _same_listing(events[i], events[j]):
                    parent[find(i)] = find(j)

    # Shorter listings inside a longer run. Only runs are compared against the
    # rest of their town, which keeps this to a few hundred thousand cheap checks.
    for idxs in by_town.values():
        runs = [i for i in idxs if _span_days(events[i]) >= 2]
        for r in runs:
            for i in idxs:
                if i != r and _within_run(events[i], events[r]):
                    parent[find(i)] = find(r)

    groups: dict[int, list[dict]] = {}
    for i, e in enumerate(events):
        groups.setdefault(find(i), []).append(e)

    def richness(e: dict) -> tuple:
        # Something to read counts once, whichever field it sits in: a row
        # whose note was only a producer's licence number has none left, but
        # may well carry the full description.
        filled = sum(1 for f in ("venue", "url", "time", "image") if e.get(f))
        filled += 1 if (e.get("note") or e.get("_desc")) else 0
        return (filled, len(e.get("title") or ""))

    out: list[dict] = []
    for members in groups.values():
        if len(members) == 1:
            out.append(members[0])
            continue
        members.sort(key=richness, reverse=True)
        base = dict(members[0])
        for m in members[1:]:
            _fill_gaps(base, m, ("venue", "note", "url", "time", "image"))
        # Doors and curtain reported by two sources: keep the earlier, so nobody
        # who trusts the row arrives after it has started.
        times = sorted({m["time"] for m in members if m.get("time")})
        if len(times) > 1 and _minutes_apart(times[0], times[-1]) <= DOORS_GAP_MIN:
            base["time"] = times[0]
        # The whole run, not the opening weekend the richest listing described.
        base["start"] = min(m["start"] for m in members)
        last = max((m.get("end") or m["start"]) for m in members)
        if last != base["start"]:
            base["end"] = last
        dated = _merged_dates(members)
        if dated:
            _put_dates(base, dated, date.fromisoformat(min(dated)))
        out.append(base)
    out.sort(key=lambda e: (e["start"], e.get("title", "")))
    return out


#: A box office's agenda on OpenAgenda, read off the listing's own address.
_BOX_OFFICE_URL = re.compile(
    r"openagenda\.com/[\w-]*(?:fnac|seeticket|ticketmaster|digitick|francebillet|billetreduc)[\w-]*/", re.I)


def _fill_gaps(base: dict, m: dict, fields: tuple) -> None:
    """Fill what `base` lacks from `m`, another listing of the same event.

    The fields named, as before, and three things every merge wants. The long
    description, which only one source of several may have: without it the row
    that won the merge decided whether the event had anything to read. The
    price, which was never carried over at all, so a show two sources listed
    kept its price only if the richer row happened to be the one that knew it.
    And free, which either listing may say.
    """
    for f in fields:
        if not base.get(f) and m.get(f):
            base[f] = m[f]
            if f == "note" and m.get("_credit"):
                base["_credit"] = True          # the note's own flag travels with it
    if not base.get("_desc") and m.get("_desc"):
        base["_desc"] = m["_desc"]
    if not base.get("price") and m.get("price") and not base.get("free") and not m.get("free"):
        base["price"] = m["price"]
    base["free"] = bool(base.get("free") or m.get("free"))
    if base["free"]:
        base.pop("price", None)                 # one or the other, never both


def _showtimes(members: list[dict]) -> dict:
    """{day: [times]} when single nights being folded together start at different
    hours. Empty when they agree, so nothing changes for most shows."""
    out: dict[str, set] = {}
    for m in members:
        for d, ts in (m.get("showtimes") or {}).items():
            out.setdefault(d, set()).update(ts)
        if m.get("time") and (m.get("end") or m["start"]) == m["start"]:
            out.setdefault(m["start"], set()).add(m["time"])
    if len(out) < 2 or len({tuple(sorted(v)) for v in out.values()}) < 2:
        return {}
    return {d: sorted(v) for d, v in sorted(out.items())}


def _merge_cluster(members: list[dict], start: date, end: date) -> dict:
    """One event out of an overlapping cluster: earliest entry wins the copy,
    missing fields filled from the rest, date range widened to the union."""
    base = dict(members[0])                              # earliest start (already sorted)
    for m in members[1:]:
        _fill_gaps(base, m, ("venue", "note", "url", "time", "category", "image"))
        base["outdoor"] = bool(base.get("outdoor") or m.get("outdoor"))
    shows = _showtimes(members)
    if shows:
        base["showtimes"] = shows
    base["start"] = start.isoformat()
    if end > start:
        base["end"] = end.isoformat()
    else:
        base.pop("end", None)
    dated = _merged_dates(members)
    if dated:
        _put_dates(base, dated, start)
    return base


# Short, human-friendly slug for a card's real short link (whatsonnice.com/<slug>).
# Drops event-type filler and articles, keeps the first couple of distinctive
# words: "Vernissage de l'artiste Jasmine" -> "jasmine". MUST match the JS
# fallback in the template (cardSlug) so a card built before the next scrape and
# one built after point at the same place.
_CARD_STOP = set((
    "vernissage exposition expo concert soiree spectacle atelier festival brocante "
    "marche visite balade projection l la le les de des du au aux un une et the a of "
    "at in on and with avec artiste artist en fete"
).split())


# No em/en dashes in any displayed title — collapse them to a plain " - ". Source
# titles occasionally carry them ("Ellsworth Kelly — At the Edge of Water"); this
# normalises everything the site shows (listing, feed, cards) in one place.
_DASH_RE = re.compile(r"\s*[—–]\s*")


# Forum markup from sources that never cleaned up after their old CMS.
# _BBCODE_IMG eats the tag and everything to the closing tag or, when the source
# truncated it and there is no closing tag, to the end — a dangling base64 blob
# is not text a person should be shown.
_BBCODE_IMG = re.compile(r"\[img[^\]]*\].*?(?:\[/img\]|$)", re.I | re.S)
_BBCODE_TAG = re.compile(
    r"\[/?(?:b|i|u|s|url|email|quote|code|list|size|font|center|color|\*)"
    r"(?:=[^\]]*)?\]", re.I)


def _tidy_text(t: str) -> str:
    """Fix the things scraped free text drags in: HTML entities (&quot;), fake-bold
    or fullwidth unicode (𝒅𝒊𝒎𝒂𝒏𝒄𝒉𝒆𝒔 -> dimanches), stray markdown bold markers
    from social sources, em/en dashes (never wanted), and runs of whitespace."""
    t = html.unescape(t or "")
    t = unicodedata.normalize("NFKC", t)
    # NFKC expands "…" into three full stops, which is correct unicode and wrong
    # here: our own shortening appends the single character, so a page ended up
    # showing both marks for the same thing — a source that truncated its own
    # text read "precious..." while the line under it read "première…". Fold any
    # run of dots back to one character so there is a single ellipsis on the site.
    t = re.sub(r"\.{2,}", "…", t)
    t = t.replace("**", "").replace("__", "")
    t = re.sub(r"\[([^\]]+)\]\([^)]+\)", r"\1", t)   # [label](url) -> label
    # Old-style forum markup, which OpenAgenda passes through untouched. These
    # printed literally on the site and inside the structured data Google reads:
    # "[b]Concert du Nouvel An[/b] Un voyage musical…". The [img] rule goes
    # first and takes the payload with it — five Menton events had a whole
    # base64 PNG where the description should be, cut off mid-string.
    t = _BBCODE_IMG.sub(" ", t)
    t = _BBCODE_TAG.sub("", t)
    t = re.sub(r"#{1,6}\s*", "", t)                   # ## heading markers
    t = _DASH_RE.sub(" - ", t)
    return re.sub(r"\s+", " ", t).strip()


# Promoters shout and decorate. Neither reaches the page: one editorial voice
# runs through the whole listing, whatever the source did.
_EMOJI_RE = re.compile(
    "["
    "\U0001F000-\U0001FAFF"      # pictographs, emoticons, symbols
    "\U00002600-\U000027BF"      # miscellaneous symbols and dingbats
    "\U00002B00-\U00002BFF"      # arrows and shapes
    "\U00002190-\U000021FF"      # arrows
    "\U00002300-\U000023FF"      # technical, clocks, hourglasses
    "\U0001F1E6-\U0001F1FF"      # regional indicators (flags)
    "\U0000FE0F\U0000200D\U000020E3"
    "]"
)

# Capitals that are meant to be capitals.
_KEEP_CAPS = {
    "DJ", "MC", "VIP", "AI", "IA", "EDM", "NFT", "XXL", "B2B", "VO", "VF",
    "MAMAC", "TNN", "OGC", "FC", "PACA", "MJC", "CCAS", "SNCF", "CNRS",
    "UNESCO", "LGBT", "LGBTQ", "UK", "USA", "CD", "DVD", "EP", "BD",
    # Added 2026-08-21, when de-shouting moved from whole titles to single
    # words. Taken from the words the change actually altered across the live
    # feed, not guessed: every one of these has a vowel and so survives the
    # no-vowel acronym rule on its own.
    #
    # This list only has to cover acronyms WITH vowels that are short enough to
    # look like words. If a new one slips through, the symptom is cosmetic — an
    # acronym rendered "Amsl" — so add it here rather than loosening the rule
    # and letting the page go back to shouting.
    "SOS", "JEP", "UTMB", "AMSL", "CIAP", "ESF", "AMA", "TAAC", "DAEU", "PAI",
    "UNAFAM", "CRESP", "EAC", "SCO", "EYM", "OVN", "REF", "LEC", "UVIA", "UMA",
}
_ROMAN_RE = re.compile(r"^[IVXLCDM]+$")
_VOWEL_RE = re.compile(r"[AEIOUYÀÂÄÉÈÊËÎÏÔÖÙÛÜ]", re.I)

# Joiners stay lowercase inside a de-shouted title, so "LA NUIT DES MUSEES"
# reads "La Nuit des Musées" and not "La Nuit Des Musées". Never applied to the
# first word. Deliberately only joiners: putting real words like "festival" in
# here would quietly lowercase them mid-title.
_TITLE_JOINERS = {
    "a", "à", "au", "aux", "d", "de", "des", "du", "l", "la", "le", "les",
    "et", "en", "un", "une", "sur", "sous", "pour", "avec", "dans", "par",
    "the", "of", "at", "in", "on", "and", "with", "for", "to", "from",
}


def _deshout(t: str) -> str:
    """Give a shouted title its case back.

    Only fires when the title really is shouted, 60 percent or more of its
    letters in capitals, so "MILONGA de la Liberté" and every ordinary title
    are left exactly as they are. Acronyms, roman numerals and two-letter
    words keep their capitals: the point is to stop the page being yelled at,
    not to rewrite names.
    """
    letters = [c for c in t if c.isalpha()]
    if len(letters) < 6:
        return t
    if sum(1 for c in letters if c.isupper()) / len(letters) < 0.6:
        return t

    def fix(word: str, first: bool) -> str:
        core = word.strip(".,!?:;\"'()[]«»")
        if not core.isalpha():
            return word
        if core.upper() in _KEEP_CAPS or _ROMAN_RE.match(core):
            return word
        # No vowel means it is not a word: PSG, OGC, TNN, SNCF, CRS. This
        # catches the acronyms nobody thought to list, which matters because
        # "OGC NICE / PSG" turning into "Ogc Nice / Psg" is worse than
        # leaving the whole title shouted.
        if len(core) <= 5 and not _VOWEL_RE.search(core):
            return word
        if not first and core.lower() in _TITLE_JOINERS:
            return word.lower()
        if not first and len(core) <= 2:   # initials
            return word
        # The capital is at the first LETTER, not the first character, or a
        # quoted word comes back as "la Nueva".
        i = next(j for j, ch in enumerate(word) if ch.isalpha())
        return word[:i] + word[i].upper() + word[i + 1:].lower()

    # A word after an opening quote or bracket starts a phrase, so it is
    # capitalised like a first word: MILONGA "LA NUEVA" -> Milonga "La Nueva".
    words = t.split()
    return " ".join(
        fix(w, i == 0 or w[:1] in "\"'(«[")
        for i, w in enumerate(words)
    )


#: One shouted WORD inside an otherwise normal title. Three or more letters, so
#: "DJ", "FC", "VO", "MC" are never candidates on length alone. Three rather
#: than four because "ROOF TOP" came out "Roof TOP" otherwise, and the
#: three-letter acronyms that matter are covered either by `_KEEP_CAPS` (VIP,
#: EDM, USA) or by the no-vowel rule (OGC, TNN, MJC, SNCF).
_SHOUTED_WORD = re.compile(r"[A-ZÀ-ÖØ-Þ]{3,}")


def _unshout_words(t: str) -> str:
    """Lower-case the shouted words in a title that is not shouted overall.

    `_deshout` only fires at 60 percent capitals, which is the right threshold
    for a title yelled end to end. It leaves the far commoner case untouched:
    one word in caps inside an ordinary title. The page was showing
    'MILONGA "El Gato Tanguero" aux Amarras', 'Soirées MUSIC - Les Canailles',
    'Milonga de L'AMITIE à la Casita' and 'Language Exchange ROOF TOP'.

    Same guards as `_deshout`, for the same reason: acronyms must survive. OGC,
    TNN, SNCF and friends are either in `_KEEP_CAPS` or have no vowel, and a
    four-letter minimum keeps FC and DJ out of range entirely.
    """
    def fix(m: re.Match) -> str:
        w = m.group(0)
        if w in _KEEP_CAPS or _ROMAN_RE.match(w) or not _VOWEL_RE.search(w):
            return w
        return w[0] + w[1:].lower()

    return _SHOUTED_WORD.sub(fix, t)


#: A clock time sitting in a title: "12h30", "19H", "20:00", "9h00".
#: Anchored to a word boundary on both sides so a date ("2026"), a house number
#: or an edition number ("Apéro 20") is never read as a time.
#: Minutes are optional after "h" ("20h" is a time people write) but REQUIRED
#: after a colon. "Walk & Talk 1 : « Je voudrais… »" is an edition number and a
#: separator, and reading it as 01:00 sorted that event to the top of the day.
#: A lone colon is punctuation far more often than it is a clock.
_TITLE_TIME = re.compile(
    r"(?<![\w:.])(?:à\s+|at\s+|@\s*)?"
    r"(?:(\d{1,2})\s*[hH]\s*(\d{2})?|(\d{1,2})\s*:\s*(\d{2}))(?![\d\w])")


def _time_from_title(title: str, stored: str | None) -> tuple[str, Optional[str]]:
    """Lift a start time out of a title. Returns (title without it, time or None).

    Sources that have no time field put the time in the name instead:
    "Saturday Morning Yoga 12h30 (at Espace Rancher!)". The page then shows a
    listing with no time next to one that has it, and the same information
    formatted two different ways on the same screen.

    Only ever fills a GAP. A stored time always wins, because it came from a
    structured field and the title is the guess. If the two disagree the title
    is simply left alone rather than silently corrected: that is a data problem
    worth seeing in the health check, not something to paper over here.
    """
    m = _TITLE_TIME.search(title or "")
    if not m:
        return title, stored
    hh = int(m.group(1) or m.group(3))
    mm = int(m.group(2) or m.group(4) or 0)
    if not (0 <= hh <= 23 and 0 <= mm <= 59):
        return title, stored
    found = f"{hh:02d}:{mm:02d}"
    if stored and stored != "00:00" and stored != found:
        return title, stored                     # disagreement: change nothing
    stripped = (title[: m.start()] + " " + title[m.end():])
    stripped = re.sub(r"\s+", " ", stripped)
    # "Yoga 12h30 (at Espace Rancher)" -> "Yoga (at Espace Rancher)", and
    # "Yoga à 12h30" must not keep a dangling "à".
    stripped = re.sub(r"\s+([-–—·:,])\s*$", "", stripped).strip(" -–—·:,")
    if len([c for c in stripped if c.isalpha()]) < 3:
        return title, found                      # title was mostly the time
    return stripped, found


#: Brackets and quotes that must come in pairs.
_PAIRS = (("(", ")"), ("[", "]"), ("«", "»"))


def _close_brackets(t: str) -> str:
    """Close what a source left open, or drop the opener if nothing follows.

    Meetup titles are typed by hand into a box with no validation, so they
    arrive like "Saturday Morning Yoga 12h30 (at Espace Rancher!" — an opening
    bracket and no close. Rendering that verbatim makes the whole page look
    broken, and it is the one formatting fault a reader is guaranteed to notice.

    Unmatched CLOSERS are left alone: ")" after a word is usually a list marker
    or a smiley, and inventing an opener for it would be a guess.
    """
    for open_c, close_c in _PAIRS:
        missing = t.count(open_c) - t.count(close_c)
        if missing <= 0:
            continue
        # An opener with nothing after it is noise; one with content is a real
        # parenthetical that simply lost its close.
        if t.rstrip().endswith(open_c):
            t = t.rstrip()[: -len(open_c)].rstrip()
        else:
            t = t.rstrip().rstrip("!?.,;:") + close_c * missing
    return t


def _clean_title(t: str) -> str:
    t = _DASH_RE.sub(" - ", _tidy_text(t))
    t = _EMOJI_RE.sub(" ", t)
    t = re.sub(r"\s+", " ", t).strip()
    # A title that ended in an emoji otherwise keeps a dangling separator.
    # Only a separator standing on its own goes: "... | 2/-" keeps its hyphen.
    t = re.sub(r"^[-–—·|]+\s*", "", t)
    t = re.sub(r"\s+[-–—·|]+$", "", t)
    t = _deshout(t.strip())
    t = _unshout_words(t)
    return _close_brackets(t).strip()


# The note column is a grab-bag: many scrapers prefix it with the time and a
# category label ("19:00 · Concert · real description"), both of which the page
# already shows elsewhere (the date pill, the category tab). Strip that prefix so
# the note reads as a plain description.
_TIME_LEAD = re.compile(r"^\s*\d{1,2}[:h]\d{2}(?:\s*[–-]\s*\d{1,2}[:h]\d{2})?\s*·\s*")
_LABEL_LEAD = re.compile(r"^\s*([^\s·][^·]{0,24}?)\s*·\s*")
# A note segment that is nothing but a start time ("21h00", "20:00", "21h").
_BARE_TIME = re.compile(r"^\d{1,2}\s*[h:]\s*\d{0,2}\s*$", re.I)
_CAT_LABELS = frozenset((
    "concert atelier theatre spectacle projection brocante ballet vide-grenier "
    "rencontre exposition opera lecture animation danse humour conference visite "
    "festival stage cirque comedie recital expo scene marche sport social business "
    "one-man-show cabaret jazz cine cinema film"
).split())

# A French entertainment licence number, which several ticketing feeds paste in
# front of the real description: "Caramba Spectacles L-D-21-3776/3777 · et
# Horatio…", "AGAPÈ Lic.PLATESV-D-2022-006578 /D-2022-006585 · . Avec…".
#
# It is administrative paperwork, it means nothing to a reader, and it does
# worse than take up room: the producer's name plus the number occupies the
# whole first segment, so the description that follows begins mid-sentence —
# the second example above renders as ". Avec On s'accroche…", opening on a
# full stop. Strip the number and the bare producer name that carries it.
# The separators are inconsistent even within one feed — "L-D-21-3776/3777",
# "LR-22-011929", "L-R-21 8291", "L-R-1549", "Lic.PLATESV-D-2022-006578" — so
# every dash and space here is optional, and the number groups are loose.
# Anchored on the L/PLATESV prefix, which is what keeps it off ordinary text.
_LICENCE = re.compile(
    r"\(?\s*(?:lic\.?|licence)?\s*"
    r"(?:PLATE?SV|L)\s*[-–]?\s*[RD]?\s*[-–]?\s*\d{1,4}(?:\s*[-–]\s*|\s+)\d{3,7}"
    r"(?:\s*(?:/|&|et)\s*(?:L\s*[-–]?\s*)?[RD]?\s*[-–]?\s*\d{1,4}"
    r"(?:\s*[-–]\s*|\s+)?\d{0,7})*\s*\)?",
    re.I,
)
#: The short form, with one number group instead of two: "Art&Show L-R-1549",
#: "ART&SHOW L-R-1549 et L-R-1551". Both dashes are required here, which is what
#: keeps a four-digit year out of it.
_LICENCE_SHORT = re.compile(
    r"\b(?:lic\.?\s*)?(?:PLATE?SV|L)\s*[-–]\s*[RD]\s*[-–]\s*\d{4,7}"
    r"(?:\s*(?:/|&|et)\s*(?:L\s*[-–]\s*)?[RD]?\s*[-–]?\s*\d{3,7})*",
    re.I,
)
#: What a stripped licence leaves behind: "PRODUCTIONS (Lic." or a trailing
#: conjunction where the second number used to be ("Art&Show … et").
_LICENCE_SCRAP = re.compile(r"\(?\s*(?:lic\.?|licence)\s*\)?\s*$|\s+(?:et|&|and)\s*$", re.I)

#: Words that only ever name a kind of event, never describe one.
#:
#: Several sources hand us their taxonomy where a description belongs, so 329 of
#: the 1,982 descriptions on the feed are things like "Theatre", "Exhibition",
#: "large market", "Concert Classical music", "Competitive sport Ball sports".
#: Every one of those repeats the category chip sitting directly above it and
#: tells a reader nothing — the single biggest reason the descriptions do not
#: read as one set.
#:
#: Matched accent-stripped and lowercased. A note is dropped only when EVERY
#: word in it is from this list, so "Jazz and blues" goes and "Jazz in the old
#: town with Laurent Crémadeils" stays.
_LABEL_WORDS = frozenset((
    # kinds
    "theatre spectacle concert conference exhibition exposition expo festival "
    "atelier workshop stage masterclass visite visit tour guidee guided show "
    "projection screening cinema cine film opera ballet cirque circus recital "
    "lecture reading rencontre meeting animation competition competitive match "
    "tournoi tournament marche market fair brocante foire fete festin salon "
    "humour humor comedie comedy cabaret bal danse dance milonga procession defile "
    "one wo man woman"
    # qualifiers these sources bolt on
    " classical classique contemporain contemporary modern traditional popular "
    "visual graphic plastic arts art music musique musical sport sports ball "
    "collectif team ski nautique water painting peinture sculpture photography "
    "photographie dessin drawing gravure patrimoine heritage christmas noel "
    "easter paques carnaval carnival jazz blues rock pop folk world electro "
    "techno chanson song lyrique vocal instrumental orchestral chorale choir "
    # the shapes brocabrac and explore_nca emit verbatim
    " large small grand petit vide grenier flea street local regional national "
    "puppet dj theme evenings singing comic snow surfing pedestrian ball water "
    "winter summer skating climbing torchlight initiation discovery during event "
    "alpine meadows grazing flowers plants light historic nocturne corso"
).split())

#: Filler that can sit between label words without making a sentence.
_LABEL_GLUE = frozenset(
    "and or et ou de du des la le les l d un une a an of in on the with et/ou".split())

#: Longest note we will consider throwing away as a label. Most label-only notes
#: are under 30 characters, but a few sources stack two or three of them —
#: "initiation / discovery during an event Alpine meadows/grazing" is 61. The
#: ceiling is slack, not a target: every word still has to be a label word, which
#: is what stops a genuine one-line description being matched away by bad luck.
_LABEL_MAX = 70


#: A note that is nothing but a link. One scraper puts the event's own URL in
#: the description field, which renders as a bare line of address under the
#: title — the link is already on the card.
_URL_ONLY = re.compile(r"^\s*(?:https?://|www\.)\S+\s*$", re.I)


def _is_label_only(t: str) -> bool:
    """True when the note says nothing the category chip has not already said."""
    s = t.strip().strip(".")
    if not s or len(s) > _LABEL_MAX:
        return False
    words = [w for w in re.split(r"[^\wÀ-ÿ]+", s) if w]
    if not words:
        return False
    seen_label = False
    for w in words:
        f = _ascii_fold(w)
        if f in _LABEL_WORDS:
            seen_label = True
        elif f not in _LABEL_GLUE:
            return False
    return seen_label


# Free-entry vs paid, inferred from words when the scraper didn't set the flag.
_FREE_POS = re.compile(r"(gratuit\w*|entr[ée]es?\s+libres?|acc[eè]s\s+libres?|free\s+entry)", re.I)
_PRICE = re.compile(r"(\d+[\.,]?\d*\s*(€|euros?)|\btarif|\bpayant|prix\s*:\s*\d)", re.I)

def _ascii_fold(w: str) -> str:
    w = unicodedata.normalize("NFD", w)
    return "".join(c for c in w if not unicodedata.combining(c)).lower()


def _note_full(note: str) -> str:
    """Tidy a note and drop its redundant leading time / category label, but do
    NOT shorten it yet — free/paid detection wants the whole text first."""
    t = _tidy_text(note)
    # A note that is nothing but a bare time ("00:00", "21h00") is junk from a
    # scraper that had no real description, not something to show under a title.
    if _BARE_TIME.match(t.strip()):
        return ""
    t = _TIME_LEAD.sub("", t).strip()
    m = _LABEL_LEAD.match(t)
    if m and _ascii_fold(m.group(1)) in _CAT_LABELS:
        t = t[m.end():].strip()
    # Strip entertainment licence numbers before the segments are split, so a
    # segment left holding nothing but the producer's name drops out below.
    t = _LICENCE_SHORT.sub("", _LICENCE.sub("", t))
    # Drop any standalone time segment ("· 21h00 ·"): the start time is shown on
    # its own line, so a time repeated inside the note is just a duplicate.
    if "·" in t:
        parts = [_LICENCE_SCRAP.sub("", p.strip(" .,;:")).strip() for p in t.split("·")]
        parts = [p for p in parts if p and not _BARE_TIME.match(p)]
        t = " · ".join(parts)
    else:
        t = _LICENCE_SCRAP.sub("", t).strip()
    # A description must not open on punctuation. Cutting a licence number out
    # of "AGAPÈ Lic.PLATESV-… · . Avec On s'accroche" leaves the sentence
    # starting on a full stop; so does a source that segments its own text badly.
    t = re.sub(r"^[\s.,;:·…·\-–—]+", "", t).strip()
    # Last: a note that is only a link, or only the source's own taxonomy, is
    # not a description.
    if _URL_ONLY.match(t) or _is_label_only(t):
        return ""
    return t


def _shorten(t: str, limit: int = 150) -> str:
    """A short description that reads as finished.

    The old version ended on a sentence when one fell inside the window and
    otherwise cut at the nearest space and bolted on an ellipsis. On the live
    feed that left 462 of 1,982 descriptions — 23% — trailing off: "qui signe sa
    première…", "le phénomène…". 240 of them broke mid-phrase, and 38 cut inside
    a bracket, one of them through a phone number: "(04 97 13 54 91 ou 04 89…".

    So the order of preference is now:

      1. End on a sentence. Unchanged, and still the best outcome.
      2. Failing that, end on a CLAUSE — a comma, semicolon or colon — and stop
         there with no ellipsis. "Un besoin de tout changer. De se reconstruire."
         is a finished thought; "…pour s'éloigner d'un divorce et d'une…" is not.
         A reader cannot tell a clause-trimmed description from a short one, and
         that is the point: uniform.
      3. Only when neither exists does it fall back to a word boundary and an
         ellipsis, which is honest about having been cut.

    Whichever branch runs, the result never ends inside a bracket: cutting a
    parenthetical open is the one fault a reader is guaranteed to notice.
    """
    t = (t or "").strip()
    if len(t) <= limit:
        return t

    window = t[: limit + 1]
    sentence = _last_sentence_end(window)
    clause = max(window.rfind(c) for c in (", ", "; ", " : ", " — ", " – "))
    # A clause is a place to stop when it is a clause of the sentence it is
    # in: judged from where that sentence starts, and long enough to say
    # something. "…il y a 5000 ans. Aujourd'hui" stopped one word into the
    # second sentence, which is worse than stopping at the end of the first.
    opening = t[sentence + 2: clause] if 0 <= sentence < clause else t[:clause]
    clause_ok = clause > 0 and not _hangs(opening) and (sentence < 0 or len(opening.split()) >= 4)

    # 1. a real sentence end, as late in the window as one exists
    if sentence >= 60:
        return _balanced(t[: sentence + 1].strip())

    # 2. a clause end — stop cleanly, say nothing was lost
    if clause >= 70 and clause_ok:
        return _balanced(t[:clause].rstrip(" ,;:·-–—"))

    # 3. a shorter complete thought still beats a long cut one. "Un besoin de
    #    tout changer. De se reconstruire." is 45 characters and finished; the
    #    alternative was 150 characters ending "…d'une vie qui…". A reader
    #    cannot tell a short description from a trimmed one, which is the whole
    #    point, so take the early boundary rather than the ellipsis.
    if sentence >= 40:
        return _balanced(t[: sentence + 1].strip())
    if clause >= 50 and clause_ok:
        return _balanced(t[:clause].rstrip(" ,;:·-–—"))

    # 4. a word boundary, admitted with an ellipsis
    i = window.rfind(" ")
    if i < 40:
        i = limit
    out = t[:i].rstrip(" ,;:·-–—")
    # Drop a dangling fragment of the next word. A sentence with no clause break
    # before the limit can leave an initial or a stray syllable hanging —
    # "…un final grandiose dirigé par L…" was a conductor's name cut after its
    # first letter, which reads like a typo rather than a shortened sentence.
    out = re.sub(r"\s+\S{1,2}$", "", out) if re.search(r"\s\S{1,2}$", out) else out
    return _balanced(out, ellipsis=True)


#: A full stop that does not end a sentence: an initial ("Alain M. Pacherie",
#: "J. S. Bach") or a title in front of a name.
_NOT_AN_END = re.compile(r"(?:\b[A-ZÀ-Ý]|\b(?:M|Mme|Mlle|Mr|Mrs|Dr|St|Ste|av|bd|cf|vs|No|vol|t[ée]l|env|ex))$")


def _last_sentence_end(window: str) -> int:
    """Where the last sentence inside the window stops, or -1. The stop after
    an initial is not one: "…le Cirque Phénix et Alain M." was a description
    that ended half way through a surname."""
    for m in reversed(list(re.finditer(r"[.!?;] ", window))):
        if m.group(0)[0] == "." and _NOT_AN_END.search(window[:m.start()]):
            continue
        return m.start()
    return -1


#: Words that open a clause which cannot stand alone.
_SUBORDINATE = re.compile(
    r"^\W*(?:apr[èe]s|avant|quand|lorsqu|alors qu|depuis|si\s|suite [àa]|fort[e]? d|"
    r"[àa] l['’]occasion|dans le cadre|parce qu|bien qu|pendant qu|tandis qu|"
    r"after|before|when|while|since|if\s|following|although|because|as\s)", re.I)


def _hangs(fragment: str) -> bool:
    """True when stopping at this comma would leave half a sentence.

    Rule 2 above ends a description on a clause and adds no ellipsis, which is
    right for "Un besoin de tout changer, de se reconstruire". It is wrong
    when the clause is the subordinate one: "Après le succès de son premier
    spectacle nommé aux Molières" stops before saying what happens after. So
    a fragment that opens on such a word and holds no earlier break of its own
    is not a stopping place; the cut falls through to the ellipsis, which at
    least admits there was more.
    """
    return bool(_SUBORDINATE.match(fragment)) and not re.search(r"[,;:]\s", fragment)


def _balanced(t: str, ellipsis: bool = False) -> str:
    """Make sure a shortened description does not end inside a bracket.

    _tidy_text already closes what a source left open, but it runs BEFORE the
    text is shortened, so the cut can reopen the problem it fixed. Prefer
    dropping back to in front of the orphaned opener — a parenthetical cut in
    half carries no information anyway — and only invent the closing bracket
    when dropping back would leave almost nothing.
    """
    for open_c, close_c in _PAIRS:
        missing = t.count(open_c) - t.count(close_c)
        if missing <= 0:
            continue
        cut = t[: t.rfind(open_c)].rstrip(" ,;:·-–—")
        t = cut if len(cut) >= 40 else t.rstrip(" ,;:·-–—") + close_c * missing
    t = t.rstrip()
    if ellipsis and t and t[-1] not in ".!?…":
        t += "…"
    return t


def _card_slug(title: str) -> str:
    t = unicodedata.normalize("NFD", title or "")
    t = "".join(c for c in t if not unicodedata.combining(c)).lower()
    words = re.sub(r"[^a-z0-9\s]", " ", t).split()
    keep = [w for w in words if w not in _CARD_STOP and len(w) > 1]
    return "-".join((keep or words)[:2])


def _assign_slugs(events: list[dict]) -> None:
    """Give every event a unique `slug` in place. Collisions get -2, -3, … in a
    stable order (by start then title) so a given event keeps its slug run to run.

    Landing-page paths are seeded as already-taken. They are real directories at
    the site root, so a file always wins over the 404.html short-link redirect:
    an event that slugified to "concerts" would have its short link silently
    swallowed by the category page. Pre-claiming the name pushes that event to
    "concerts-2" instead, which still works.
    """
    seen: dict[str, int] = {k: 1 for k in landing.RESERVED_SLUGS}
    for e in sorted(events, key=lambda e: (e.get("start", ""), e.get("title", ""))):
        base = _card_slug(e.get("title", "")) or (e.get("fingerprint", "") or "event")[:8]
        n = seen.get(base, 0) + 1
        seen[base] = n
        e["slug"] = base if n == 1 else f"{base}-{n}"


#: What people write in a town field that is not a town.
_NOT_A_TOWN = frozenset((
    "provence-alpes-cote-d-azur", "paca", "region-sud", "alpes-maritimes", "cote-d-azur",
    "french-riviera", "riviera", "france"))


#: Where the scrapers cut the text they store: 250, 300 or 400 characters.
_CUT_AT = (250, 300, 400)


def _mark_cut(note: Optional[str]) -> Optional[str]:
    """Say so when a stored note was cut off by its scraper's length limit.

    A note exactly as long as one of the limits, not ending on a sentence, was
    cut in the middle of a word: "…Open the link and choose a se". The page
    printed that as if it were the organiser's last word. The broken word
    goes and an ellipsis says there was more, which the rest of the build
    then treats like any other cut. The sources that now store their whole
    text beside the note never show this line at all.
    """
    t = (note or "").rstrip()
    if not t:
        return note
    if t[-1] in ".!?…»\")" and not (t[-1] == "." and _NOT_AN_END.search(t[:-1])):
        return note                     # ends on a sentence ("… et Alain M." does not)
    last = t.split(" · ")[-1]
    if not any(len(x) in (c, c - 1) for x in (t, last) for c in _CUT_AT):
        return note
    t = re.sub(r"\s+\S*$", "", t).rstrip(" ,;:·-–—(")
    return t + "…" if t else note


def _row_to_dict(r: sqlite3.Row) -> dict:
    d = dict(r)
    # Re-canonicalise the town on the way out, not only on the way in. A town
    # is written once when the row is created, so adding a spelling to
    # _TOWN_CANON fixed nothing already stored — and Mandelieu-la-Napoule was
    # in the browse list four times, splitting 18 events across four entries
    # that each looked nearly empty. Doing it here heals every row at the next
    # build instead of waiting for each source to re-publish, which a broken
    # source never will. canon_town is idempotent.
    if d.get("town"):
        d["town"] = canon_town(d["town"])
        # An organiser who typed the region where the town goes. The browse
        # list had "Provence-Alpes-Côte d'Azur" in it between two villages.
        # The venue or the title nearly always names the real one.
        if slugify(d["town"]) in _NOT_A_TOWN:
            named = _town_from_text(f"{d.get('venue') or ''} {d.get('title') or ''}")
            if named:
                d["town"] = named
    d["free"] = bool(d.get("free"))
    d["outdoor"] = bool(d.get("outdoor"))
    d["online"] = bool(d.get("online"))
    for k in ("sources", "first_seen", "last_seen", "approved", "submitted_by"):
        d.pop(k, None)
    # The source's long text, where it gave one. Kept as it arrived under a
    # private key until the duplicates are settled; _clean_notes() turns it
    # into the event page's text, and no key with a leading underscore is
    # ever published.
    desc = (d.pop("description", None) or "").strip()
    src = (d.get("source") or "").split(":")[0]
    # A ticketing feed's keywords are the producer and its licence number.
    # They were filed in front of the description, so they went, in turn,
    # into the classifier ("Caramba Spectacles" made a concert a stage show),
    # into the summary, and into the search. Off before any of that.
    credit = False
    # The filters that decide whether a row is listed at all (noise.py) read
    # the note as it was stored. Marking the cut takes the broken last word
    # off, and when that word was a long link it took "…zoom.us/webinar/…"
    # with it: a sales webinar the site had always hidden was listed again.
    d["_stored"] = d.get("note") or ""
    if src == "openagenda":
        d["note"], credit = describe.split_credit(d.get("note"))
    d["note"] = _mark_cut(d.get("note"))

    # A bare 00:00 is almost always "time unknown" defaulted to midnight, not a
    # real midnight start. Drop it so the page never claims a false time.
    if (d.get("time") or "").strip() == "00:00":
        d["time"] = None

    # Tidy the venue too (entities, dashes) but never shorten it.
    if d.get("venue"):
        d["venue"] = _tidy_text(d["venue"])

    # Fold brocantes into the markets & fêtes chip for display.
    if d.get("category") == "brocante":
        d["category"] = "marche"

    # Fix categories at display time. Meetup never gives an authoritative type, so
    # its stored category is only a guess and often wrong (a generic "meetup" or a
    # coffee morning is not nightlife); re-derive it from the title and default a
    # generic result to Social & expat, where these gatherings belong. For other
    # sources, only upgrade a row still stuck in the generic "autre" bucket when
    # the title clearly matches a real category. This never overrides a specific
    # category a source stated on purpose.
    if d.get("source") == "meetup":
        guess = classify(d.get("title"), d.get("venue"))
        d["category"] = guess if guess != "autre" else "social"
    elif d.get("category") == "autre":
        # A row still in the catch-all: try the source's own type label before
        # the title. Several feeds put that label in the note field, and a label
        # the publisher chose beats anything inferred from a title — "Show
        # Singing/Song" is a concert however little the title gives away. This
        # also means the fix reaches the events already in the database instead
        # of waiting for each source to be scraped again.
        raw_note = _tidy_text(d.get("note") or "")
        from_label = category_from_type(d.get("note")) if _is_label_only(raw_note) else None
        guess = from_label or classify(d.get("title"), d.get("venue"))
        # A box office's listing is a show. Its scraper refuses to call one a
        # meetup or a market on the strength of a word in its blurb ("fête ses
        # 70 ans"), and left it here in the catch-all; reading the same blurb
        # again below must not undo that. The title is believed, as there.
        ticketed = src == "openagenda" and (credit or bool(_BOX_OFFICE_URL.search(d.get("url") or "")))

        def shown(c: str) -> str:
            return "autre" if ticketed and c in ("social", "marche", "business", "atelier") else c
        # Still nothing: read the description. A title alone is often just a
        # performer's name — "Luc Langevin", "Prom'Classic", "Lou Queernaval"
        # say nothing, while their descriptions say "spectacle", "compétition
        # sportive" and "carnaval". Last resort on purpose: the title is the
        # better signal when it has one, and a long description can mention a
        # word that belongs to some other evening.
        if guess == "autre" and not _is_label_only(raw_note):
            from_note = shown(classify(_note_full(d.get("note")), None))
            if from_note != "autre":
                guess = from_note
        # A box-office listing titled with a performer's name and nothing
        # else: the long text says which of the two it is, or says neither.
        if guess == "autre" and src == "openagenda" and (credit or desc):
            guess = stage_or_concert(f"{d.get('title') or ''}\n{d.get('note') or ''}\n{desc}") or guess
        if guess and guess != "autre":
            d["category"] = guess
    # Hand-pinned category corrections win over everything above.
    apply_override(d)

    # Normalise the description: tidy entities/unicode, drop the redundant
    # time+category prefix, infer free/paid from the full text, then keep it short.
    full = _note_full(d.get("note"))
    # Infer free/paid from the title as well as the note: some sources put
    # "gratuit" only in the title ("Visite libre et gratuite …") and left the
    # flag unset. The _PRICE veto still applies to the combined text, so a stated
    # price anywhere wins over a stray "gratuit".
    free_hay = f"{d.get('title', '')} {full}"
    if not d["free"] and _FREE_POS.search(free_hay) and not _PRICE.search(free_hay):
        d["free"] = True

    # One format for the price (price.py), read from the description when the
    # source put it there rather than in a field of its own. A price that only
    # says "gratuit" becomes the Free pill, never a "0 €".
    raw_price = d.get("price") or _price_from_text(d.get("note") or "") or _price_from_text(desc)
    if raw_price and pricing.is_free(raw_price):
        d["free"] = True
        d["price"] = None
    else:
        d["price"] = pricing.tidy(raw_price)

    # Who it is for, apart from what it is (audience.py). Read from the FULL
    # description, before it is cut to a line: "débutants bienvenus" and "dès
    # 6 ans" are usually the last thing an organiser writes.
    aud = audiences(d.get("title"), f"{full}\n{desc}" if desc else full, d.get("source"))
    if aud:
        d["aud"] = aud
    # Kept whole and uncleaned here. Cleaning happens at the end of build(),
    # once the duplicates are resolved and the site's own "Also on 5 Jan" tail
    # is on: see _clean_notes().
    d["note"] = full
    if desc:
        d["_desc"] = desc
    if credit:
        d["_credit"] = True

    return {k: v for k, v in d.items() if v not in (None, "", 0) or k in ("start", "title", "town")}


def _set_streets(events: list[dict], streets: dict[str, str]) -> None:
    """Give every event `_street`, the address its venue is placed by.

    One venue has one door, so the listings of a venue agree on it first: the
    numbered address most of them carry, else what its sources said of the venue
    (db.venue_streets), else what is known of it here. An address with no number
    stays with the listing that gave it: "Domaine skiable" is the plateau de
    Chastellarès in one and the route de Nabinas in the next."""
    votes: dict[str, dict[str, int]] = {}
    for e in events:
        k = venues.street_key(e.get("venue"), e.get("town"))
        if k and geocode.has_number(e.get("address")):
            v = votes.setdefault(k, {})
            v[e["address"]] = v.get(e["address"], 0) + 1
    for e in events:
        venue, town = e.get("venue"), e.get("town")
        k = venues.street_key(venue, town)
        said = streets.get(k) if k else None
        door = max(votes[k], key=votes[k].get) if k in votes else None
        # A venue that is nothing but an address: "2139 route de Grasse".
        alone = venue if not k and geocode.has_number(venue) else None
        e["_street"] = (door or (said if geocode.has_number(said) else None) or alone
                        or e.get("address") or said or geocode.known_street(venue, town))


def wanted_addresses(conn: sqlite3.Connection, places: dict) -> list[tuple[str, str]]:
    """(street address, town) of every upcoming listing the map should place by
    its street. Read the way build() reads them, so a street that only the
    event's own page gives (details.py) is here too, and not only the ones
    written into the venue field. For the nightly lookup (run.py)."""
    pages = details.load(conn)
    dicts = [_row_to_dict(r) for r in db.upcoming(conn)]
    details.apply(dicts, pages)
    venues.canonicalise(dicts)
    _set_streets(dicts, db.venue_streets(conn))
    out: dict[tuple[str, str], None] = {}
    for e in dicts:
        town, address = e.get("town"), e["_street"]
        if not address or not town or town == "Online" or placed.point(e.get("venue"), town):
            continue
        # A door is asked for even when the name has a point: the door is the
        # surer of the two. A street with no number only when nothing else has.
        named = [v for v in (e.get("_venue_raw"), e.get("venue")) if v]
        if not geocode.has_number(address) and any(
                (places.get(geocode._key(v, town)) or {}).get("lat") is not None for v in named):
            continue
        out[(address, town)] = None
    return list(out)


def _share_points(events: list[dict]) -> int:
    """One place, one pin. Listings of the same venue (venues.py gives them one
    name) arrive from several sources, and only some carry the street: La Zonmé
    had four listings with its address and forty-five without, which sat on the
    middle of Nice. Whatever placed one of them places the rest. Returns how
    many were moved off their town's centre."""
    found: dict[tuple[str, str], tuple[float, float]] = {}
    for e in events:
        if e.get("venue") and e.get("lat") is not None and not e.get("approx"):
            found.setdefault((venues.key(e["venue"], e.get("town")), e.get("town") or ""),
                             (e["lat"], e["lon"]))
    moved = 0
    for e in events:
        if e.get("venue") and (e.get("lat") is None or e.get("approx")):
            pt = found.get((venues.key(e["venue"], e.get("town")), e.get("town") or ""))
            if pt:
                e["lat"], e["lon"] = pt
                e.pop("approx", None)
                moved += 1
    return moved


def _clean_notes(events: list[dict]) -> dict[str, str]:
    """Give every event its two descriptions, as the last thing before publishing.

    The line under the title (`note`, at most 150 characters) and the text of
    the event's own page, which is returned as {fingerprint: text} and
    published beside the feed as descriptions.json. Both come out of
    describe.py, for every source, at every build: nothing here is per source
    and nothing has to be asked for again.

    Last, and not when the row was read, for two reasons the first attempt got
    wrong. Cleaning early changed which of two duplicate rows looked richer —
    emptying a note drops its score by one — and ten listings ended up carrying
    another source's title, link and category. Two separate shows called "Les
    Diaboliques" merged into one, and a reader going on the second date was
    sent to the first one's page.

    And the site's own "Also on 10 Apr" is appended after de-duplication, so
    cleaning before it meant lead.py's guard for that tail never once fired.

    The source's text is cleaned and then shortened, in that order: shortening
    first spent the 150 characters on the keyword dump and left nothing but the
    dump behind, which emptied the description of 81 listings outright.

    Where the line comes from. A source's own short blurb when it has one that
    says something, because somebody wrote it to be the short version. The
    long text otherwise: when there is no blurb, when the blurb is only the
    long text cut off (most feeds), when it is about booking and nothing else,
    or when it is a ticketing feed's blurb, which is the long text with its
    line breaks taken out.
    """
    full_text: dict[str, str] = {}
    for e in events:
        raw = (e.get("note") or "").strip()
        long_raw = (e.pop("_desc", None) or "").strip()
        credit = bool(e.pop("_credit", False))
        if not raw and not long_raw:
            continue
        title = e.get("title") or ""
        src = (e.get("source") or "").split(":")[0]
        # Our own tail is split off before the length limit, never after: it is
        # the only place the row says the event repeats.
        parts = [p.strip(" ·-–—") for p in raw.split(" · ")] if raw else []
        tail = []
        while parts and lead._OURS.match(parts[-1]):
            tail.insert(0, parts.pop())
        # Contacts go first: the raw blurb is the fallback when cleaning leaves
        # nothing, and what cleaning removes is kept for the search box.
        body = describe.private_out(" · ".join(parts))
        row = " ".join(filter(None, (
            e.get("town"), e.get("venue"),
            DISPLAY_CATEGORIES.get(e.get("category"), e.get("category") or ""))))
        # The blurb twice: whole, for the event's page, and as one tidied line
        # for the list.
        blurb = describe.clean(body, title, src, credit=credit) if body else ""
        several = "\n" in blurb
        line = lead.tidy(describe.flat(blurb) if several else (blurb or body), title, row)
        if not several:                 # one line: the tidied one is the blurb
            blurb = describe.finish(line)
        long = describe.clean(long_raw, title, src) if long_raw else ""
        from_long = bool(long) and (
            not line or credit or describe.same_opening(line, long)
            or not describe.has_substance(line))
        # A blurb of several lines is summarised as lines, so a heading on a
        # line of its own can be told from a sentence.
        short = blurb if several else line
        clean = describe.summary(long if from_long else short)
        if not clean:
            clean = describe.summary(short if from_long else long) or _shorten(line)
        # What cleaning removed still answers in the search box. Without this,
        # dropping "Visite guidée ·" from in front of a sentence took 43
        # walking tours out of the results for "visite guidée".
        lost = lead.lost_words(body, clean)
        if lost:
            e["q"] = lost
        # No stop in front of our own "· Also on 10 Apr": the dot and the
        # separator together read as a slip.
        head = clean[:-1] if tail and clean.endswith(".") and not clean.endswith("..") else clean
        note = " · ".join(filter(None, [head] + tail))
        if note:
            e["note"] = note
        else:
            e.pop("note", None)
        # The event page's text, kept only when it says more than the line does.
        whole = describe.join(blurb if line else "", long)
        if whole and e.get("fingerprint") and describe.says_more(whole, clean):
            full_text[e["fingerprint"]] = whole
            e["more"] = 1               # the page asks for the text only when there is one
    return full_text


#: The long texts are published in this many small files, so opening one event
#: costs a few kilobytes and not the whole set (over a megabyte once every
#: source sends its text). The page computes the same number from the event's
#: id: change it here and in the template's shardOf() together.
DESC_SHARDS = 64


def desc_shard(fingerprint: str) -> int:
    """Which file an event's long text is in. Plain arithmetic on purpose: the
    page has to arrive at the same answer in a line of JavaScript."""
    return sum(ord(c) for c in str(fingerprint)) % DESC_SHARDS


def _write_descriptions(out: Path, descriptions: dict[str, str]) -> None:
    """descriptions.json, whole, for anything that wants them all at once (the
    app, a check), and d/0.json … d/63.json for the page. Every one of the 64
    is written, empty or not, so the page never asks for a file that is not
    there and a file from an older build never lingers."""
    dump = lambda x: json.dumps(x, ensure_ascii=False, separators=(",", ":"))   # noqa: E731
    (out / "descriptions.json").write_text(
        dump({"generated": datetime.utcnow().isoformat(timespec="seconds") + "Z",
              "count": len(descriptions), "descriptions": descriptions}),
        encoding="utf-8")
    shards: list[dict[str, str]] = [{} for _ in range(DESC_SHARDS)]
    for fp, text in descriptions.items():
        shards[desc_shard(fp)][fp] = text
    folder = out / "d"
    folder.mkdir(exist_ok=True)
    for i, part in enumerate(shards):
        (folder / f"{i}.json").write_text(dump(part), encoding="utf-8")


def _source_report(conn: sqlite3.Connection, events: list[dict]) -> dict:
    """Per-source health, published next to the feed as dist/sources.json.

    The recurring failure on this site is a scraper going silently to zero: the
    page still looks full because the healthy sources carry it, and the loss is
    only noticed days later when someone goes looking for a specific event. The
    information needed to catch it on the day already existed in two places that
    nobody could see together — the `runs` table (what the scraper fetched, and
    whether it raised) lived only inside the Action, and the published counts
    lived only in the feed. This joins them and publishes the result.

    Every REGISTERED source gets a row, including the ones that produced nothing.
    A dead source has to appear as a zero, not as an absence: absence is exactly
    what hid this for a week.

    `status` is the summary worth alerting on:
      failed  — the scraper raised, the error is in the row
      empty   — it ran cleanly and found nothing (broken, or genuinely nothing on)
      stale   — it found events but none of them reached the feed
      ok      — events published
    """
    from .scrapers import REGISTRY

    published: dict[str, int] = {}
    for e in events:
        name = (e.get("source") or "unknown").split(":")[0]
        published[name] = published.get(name, 0) + 1

    runs = db.last_runs(conn)
    out = []
    for name in sorted(set(REGISTRY) | set(published) | set(runs)):
        r = runs.get(name)
        found = r["found"] if r else None
        ok = bool(r["ok"]) if r else None
        count = published.get(name, 0)
        # A source we took out of the registry on purpose. Its old runs sit in
        # the table for ever, so without this it reads as "stale" and looks
        # like something to go and fix — tango_argentin was retired in August
        # 2026 for listing a cancelled milonga as still on, and has been asking
        # to be repaired ever since.
        if name not in REGISTRY:
            status = "retired"
        elif r is not None and not ok:
            status = "failed"
        elif count:
            status = "ok"
        elif found:
            status = "stale"
        else:
            status = "empty"
        out.append({
            "name": name,
            "status": status,
            "published": count,
            "found": found,
            "added": r["added"] if r else None,
            "last_run": r["started_at"] if r else None,
            "error": (r["error"] if r else None) or None,
            "registered": name in REGISTRY,
        })
    return {
        "generated": datetime.utcnow().isoformat(timespec="seconds") + "Z",
        "published_total": len(events),
        "sources": out,
    }


#: How far ahead to describe events to search engines, and how many at most.
#: Structured data is a summary for a crawler, not a second copy of the feed:
#: the whole page is already inlined once, and repeating 2,000 events in JSON-LD
#: would roughly double the page weight to describe things nobody is searching
#: for yet. Sixty days and 150 events covers everything anyone is realistically
#: googling this week while adding ~60KB, not ~600KB.
_LD_DAYS = 60
_LD_MAX = 150


# Both helpers now live in models.py, because landing.py needs the identical
# ones and cannot import this module (site.py imports landing, not the other way
# round). Duplicating them is exactly how the landing pages drifted into
# publishing every event as an all-day thing. Aliased here so the existing call
# sites and tests keep their names.
_paris_offset = paris_offset
_ld_datetime = ld_datetime


#: One description of an event, shared with the landing pages. See schema.py.
_event_ld = event_ld


def _events_jsonld(events: list[dict], base: str, today: Optional[date] = None) -> str:
    """The <script type="application/ld+json"> payload, or "" if there's nothing
    to say. Returns a JSON array — the documented shape for several events living
    on one page."""
    if not base:
        return ""
    today = today or date.today()
    horizon = today + timedelta(days=_LD_DAYS)
    soon = [
        e for e in events
        if e.get("start") and today <= date.fromisoformat(e["start"]) <= horizon
    ]
    soon.sort(key=lambda e: (e["start"], e.get("title", "")))
    if not soon:
        return ""
    out = [_event_ld(e, base) for e in soon[:_LD_MAX]]
    for o in out:
        o["@context"] = "https://schema.org"
    return _ld_escape(json.dumps(out, ensure_ascii=False, separators=(",", ":")))


def _ld_escape(blob: str) -> str:
    """Make a JSON blob safe to drop inside <script>…</script>.

    Any "</script>" that ever appears in a scraped title would end the block
    early and spill the rest of the JSON onto the page. json.dumps does not
    escape these, so do it here. The escapes are still valid JSON and parse back
    to exactly the same text.
    """
    return blob.replace("<", "\\u003c").replace(">", "\\u003e").replace("&", "\\u0026")


def _site_jsonld(base: str) -> str:
    """schema.org for the site itself, not its events.

    Two things in one graph. WebSite gives the site a name, so a result can say
    "What's on in Nice" instead of the bare domain. Organization is what an
    engine reads to answer "what is whatsonnice.com" at all — without it the
    site is an anonymous list of dates.

    No SearchAction: that markup promises a URL template a crawler can send a
    query to and get a results PAGE back. This site filters in the browser, so
    there is no such URL, and declaring one that does not work is worse than
    declaring nothing.
    """
    doc = {
        "@context": "https://schema.org",
        "@graph": [
            {
                "@type": "WebSite",
                "@id": f"{base}/#website",
                "url": f"{base}/",
                "name": SITE_TITLE,
                "description": (
                    "Events across Nice and the Alpes-Maritimes — concerts, brocantes, "
                    "milongas, exhibitions, markets and meetups, gathered daily."
                ),
                "inLanguage": "en-GB",
                "publisher": {"@id": f"{base}/#org"},
            },
            {
                "@type": "Organization",
                "@id": f"{base}/#org",
                "name": SITE_TITLE,
                "url": f"{base}/",
                "logo": f"{base}/icon-512.png",
                # Where else this is the same thing: that is how an engine ties
                # the app and the account to the site rather than to a stranger.
                "sameAs": ["https://www.instagram.com/whatsonnice/",
                           "https://apps.apple.com/app/id6849239699"],
                "areaServed": {
                    "@type": "AdministrativeArea",
                    "name": "Alpes-Maritimes",
                    "address": {
                        "@type": "PostalAddress",
                        "addressRegion": "Alpes-Maritimes",
                        "addressCountry": "FR",
                    },
                },
            },
        ],
    }
    return _ld_escape(json.dumps(doc, ensure_ascii=False, separators=(",", ":")))


#: Fields the page never reads. They belong in events.json — that feed is a
#: public API and should stay complete — but shipping them inline costs every
#: visitor parse time and memory for data no code path touches. Checked against
#: the template: "source" appears there only as an element id, and "recurring"
#: and "recurring" not at all. "price" moved OUT of this list on 2026-08-21: the
#: page now shows it next to the time, so a paid event says what it costs
#: instead of looking identical to a free one that has no Free pill yet.
_PAGE_DROP_FIELDS = ("source", "recurring")


def _page_events(events: list[dict]) -> list[dict]:
    """The event list as the page needs it — copies, so events.json keeps
    everything and nothing downstream sees a mutated dict."""
    return [
        {k: v for k, v in e.items() if k not in _PAGE_DROP_FIELDS}
        for e in events
    ]


#: Shortest span worth reading a weekly recurrence out of. A "every Saturday"
#: note on a two-day row is describing something else — the series it belongs to,
#: or the venue's usual habit — not this row's own dates.
_WEEKLY_MIN_SPAN_DAYS = 6


def _mark_weekly(events: list[dict]) -> None:
    """Tag long spans that are really a weekly series with the days they run.

    Some sources publish a weekly event as ONE row covering the whole run, with
    the weekday only in the prose: explorenicecotedazur gave us "Club Sonore",
    2026-08-05 to 2026-09-24, note "Every Wednesday". Nothing in the data says
    Wednesday, so the feed treated it as 51 consecutive days and the page put a
    Wednesday beach party on Monday 7 September, next to a Thursday one. Reported
    by a reader, which is the wrong way to find it.

    Expanding these into real per-date rows would be the thorough fix, but it
    changes fingerprints and multiplies rows for something we inferred from a
    sentence. Recording the weekdays and letting the renderers skip the days in
    between keeps one row, one fingerprint, and puts it on the right dates.

    Sets `days` (Monday=0) only when the row is long enough to be a run and the
    text names the weekdays. Everything else is left untouched, so any event
    without `days` renders exactly as it did before.
    """
    for e in events:
        start, end = e.get("start"), e.get("end")
        if not start or not end or end == start or e.get("dates"):
            continue
        try:
            span = (date.fromisoformat(end) - date.fromisoformat(start)).days
        except ValueError:
            continue
        if span < _WEEKLY_MIN_SPAN_DAYS:
            continue
        days = weekly_weekdays(e.get("title"), e.get("note"))
        if days:
            e["days"] = days


#: Days of the feed rendered into the HTML itself, and the row ceiling for it.
#: Seven days is what the page's own headline stat promises, and it keeps the
#: seeded block to tens of kilobytes against a page that already ships hundreds.
_SEED_DAYS = 7
_SEED_MAX = 150


def _first_slot(e: dict, frm: str, to: str) -> Optional[str]:
    """The first day in [frm, to] this event should actually be listed under.

    Normally that is simply where its run starts, or today if it is already
    under way. A weekly series (`days`, set by _mark_weekly) skips forward to its
    next real weekday instead, and returns None when it has none in range — a
    Wednesday party has nothing to say about a Monday.
    """
    start = max(e.get("start", ""), frm)
    days = e.get("days")
    if not days:
        return start
    last = min(e.get("end") or e.get("start", ""), to)
    d = date.fromisoformat(start)
    while d.isoformat() <= last:
        if d.weekday() in days:
            return d.isoformat()
        d += timedelta(days=1)
    return None


def _seed_feed(events: list[dict]) -> list[dict]:
    """The next week of listings, as real HTML in the page rather than a promise
    that JavaScript will fetch some.

    The feed is drawn by JS from an inline JSON blob, so the served markup had an
    empty <div id="list"> and nothing else: 1.1MB of page containing zero
    readable events. Googlebot renders JS eventually, but its first pass — and
    most AI search fetchers, which do not render at all — saw a site with no
    events on it.

    So the same rows are also written into the page, and render() overwrites them
    the moment it runs. Progressive enhancement, not duplication for its own
    sake: what a crawler reads here is exactly what a reader sees a beat later.

    Online events are left out (the page hides them by default, so including
    them would advertise what the default view does not show), as are cancelled
    ones. Anything already running is filed under today rather than its start
    date, so the block never opens on a heading from last month.
    """
    today = date.today().isoformat()
    horizon = (date.today() + timedelta(days=_SEED_DAYS)).isoformat()
    live = [
        e for e in events
        if not e.get("online") and not e.get("cancelled")
        and e.get("start", "") <= horizon
        and (e.get("end") or e.get("start", "")) >= today
    ]
    buckets: dict[str, list[dict]] = {}
    for e in live:
        slot = _first_slot(e, today, horizon)
        if slot:
            buckets.setdefault(slot, []).append(e)

    out, rows = [], 0
    for iso in sorted(buckets):
        if rows >= _SEED_MAX:
            break
        d = date.fromisoformat(iso)
        items = sorted(buckets[iso],
                       key=lambda e: (e.get("time") or "99:99", e.get("title", "")))
        items = items[: _SEED_MAX - rows]
        rows += len(items)
        day = d.strftime("%-d") if os.name != "nt" else d.strftime("%d")
        out.append({
            "label": f"{d.strftime('%A')} {day} {d.strftime('%B')}",
            "year": d.strftime("%Y"),
            "events": items,
        })
    return out


#: What Googlebot reads of an HTML file, uncompressed, before it stops.
PAGE_LIMIT = 2 * 1024 * 1024


def _sitemap(base: str, updated: date, extra: list[str] | None = None) -> str:
    """Every real, crawlable URL on the site.

    The per-event short links (whatsonnice.com/<slug>) are still NOT listed:
    they have no file behind them, they are served by 404.html and redirected
    with JavaScript, and filling a sitemap with 2,000 soft-404s is actively
    harmful. The town and category pages in `extra` ARE real files, so they
    belong here — they are the only way a search engine finds them, since they
    are two clicks down from a page whose links a crawler has to run JavaScript
    to see.

    Landing pages get 0.8: clearly below the home page, clearly above privacy.
    changefreq daily is honest — the whole site rebuilds every morning.
    """
    pages = [("/", "daily", "1.0"), ("/privacy.html", "yearly", "0.3")]
    pages += [(path, "daily", "0.8") for path in (extra or [])]

    # <lastmod> only where the page really is rewritten each morning. It was on
    # every line, so the privacy page claimed to have changed every day since
    # August. Google uses these dates only while it finds them to be true.
    def lastmod(path: str) -> str:
        return ("" if path in ("/privacy.html", "/add/")
                else f"    <lastmod>{updated.isoformat()}</lastmod>\n")

    urls = "\n".join(
        f"  <url>\n"
        f"    <loc>{base}{path}</loc>\n"
        f"{lastmod(path)}"
        f"    <changefreq>{freq}</changefreq>\n"
        f"    <priority>{pri}</priority>\n"
        f"  </url>"
        for path, freq, pri in pages
    )
    return (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n'
        f"{urls}\n"
        "</urlset>\n"
    )


def _drop_moved(rows: list) -> list:
    """Drop the old copy of an event whose source MOVED its date.

    The fingerprint includes the date, so a moved event arrives as a new row and
    the old one lingers until its date passes. The signature is exact: the same
    source, the same link, a different date, and the new date first seen at or
    after the moment the old one was last seen (and the old one not seen for two
    days since). Explore Nice moved OGC Nice - Lille from 19 to 20 September and
    both showed. Several dates of one series that the source keeps listing side
    by side do not match: their new dates were not born as the old ones died."""
    by: dict = {}
    for r in rows:
        if r["url"]:
            by.setdefault((r["source"], r["url"]), []).append(r)
    gone = set()
    for group in by.values():
        if len(group) < 2:
            continue
        for old in group:
            for new in group:
                if new is old or new["start"] == old["start"]:
                    continue
                if (new["first_seen"] or "") >= (old["last_seen"] or "") and \
                   _days_between(old["last_seen"], new["last_seen"]) > 2:
                    gone.add(old["fingerprint"])
    return [r for r in rows if r["fingerprint"] not in gone]


def _days_between(a: Optional[str], b: Optional[str]) -> float:
    try:
        return (datetime.fromisoformat(b) - datetime.fromisoformat(a)).total_seconds() / 86400
    except (TypeError, ValueError):
        return 0.0


#: A self-guided visit is a building with its doors open, not something on at
#: an hour: Heritage Days filled the list with them, in French ("Visite libre de
#: la Tour Saint-François") and in English ("Visit of the Saint-François Tower",
#: described only as "Self-guided visits"). Maddalena: "freaking spam". Read in
#: the title AND the description. Kept when it ALSO offers a guided visit
#: ("libre ou commentée"), which is a real activity at a time.
_SELF_GUIDED = re.compile(r"\bvisites?\s+libres?\b|\bself[-\s]?guided\b|\bvisites?\s+en\s+autonomie\b|\bunguided\b", re.I)
_GUIDED_TOO = re.compile(r"comment[ée]e?s?|guid[ée]e?s?|guided|conf[ée]rence", re.I)


def _is_self_guided_only(e: dict) -> bool:
    text = f"{e.get('title') or ''} · {e.get('note') or ''}"
    if not _SELF_GUIDED.search(text):
        return False
    # Take the self-guided phrases out first, or "self-guided" itself reads as guided.
    return not _GUIDED_TOO.search(_SELF_GUIDED.sub(" ", text))


def _group_stage_runs(events: list[dict]) -> list[dict]:
    """A play or show on several separate nights becomes ONE entry for Running
    now, carrying its dates, instead of a row on every night it is on.

    Stage & theatre only (Maddalena, 18 Sep 2026: "the recurring theater only").
    Same title, same venue, same town, two or more dates within 60 days. Weekly
    series and single long runs are left to the existing logic."""
    groups: dict = {}
    for e in events:
        if e.get("category") != "scene" or e.get("cancelled") or e.get("days"):
            continue
        if (e.get("end") or e["start"]) != e["start"]:
            continue                                   # already a run
        # No venue given (some sources leave it out): the show's own link stands in.
        place = frozenset(_venue_words(e.get("venue"))) or e.get("url")
        if not place:
            continue
        key = (_title_key(e.get("title") or ""), place, e.get("town"))
        groups.setdefault(key, []).append(e)
    out, used = [], set()
    for members in groups.values():
        dates = sorted({m["start"] for m in members})
        if len(dates) < 2 or (date.fromisoformat(dates[-1]) - date.fromisoformat(dates[0])).days > 60:
            continue
        members.sort(key=lambda m: m["start"])
        base = dict(members[0])
        base["start"], base["end"], base["dates"] = dates[0], dates[-1], dates
        times = {m.get("time") for m in members if m.get("time")}
        base["time"] = times.pop() if len(times) == 1 else None
        if not base["time"]:
            shows = _showtimes(members)
            if shows:
                base["showtimes"] = shows
        out.append(base)
        used.update(id(m) for m in members)
    return [e for e in events if id(e) not in used] + out


def build(conn: sqlite3.Connection, out_dir: str = "dist",
          weather: Optional[dict] = None) -> tuple[int, str]:
    """`weather`: {"YYYY-MM-DD": "sun"|"part"|...} from weather.fetch_forecast, drawn
    as a small mark beside each day's heading. None (tests, no network) = no marks."""
    rows = db.upcoming(conn)
    # Remove phantom / dead listings first, before anything else looks at them.
    rows = _drop_moved(list(rows))
    # Events the source took down: no longer listed AND their own page is gone or
    # now gives other dates (details.py). 1 in 20 listings, December 2026.
    pages = details.load(conn)
    lost = details.unlisted(conn)
    rows = [r for r in rows if r["fingerprint"] not in lost or not details.is_dead(r, pages)]
    # Listings whose only source is broken and has not confirmed them in three
    # weeks. Hidden, never deleted: the day the source answers again it brings
    # them straight back. Without this, 71 Eventbrite listings stayed published
    # through six days of HTTP 405 — 78 of 79 last confirmed between twelve days
    # and two months earlier — and if one of them is cancelled or moved the site
    # keeps advertising it until the date passes.
    stale = db.stale_from_failing(conn)
    if stale:
        rows = [r for r in rows if r["fingerprint"] not in stale]
        print(f"  {len(stale)} listing(s) hidden: their only source is down and "
              f"has not confirmed them in {db.STALE_DAYS} days")
    dicts = mark_cancelled(drop_suppressed([_row_to_dict(r) for r in rows]))
    _apply_performances(dicts, pages)     # the days a show is really on
    # Times that only the event's own page carries. Before any de-duplication,
    # which compares times.
    details.apply(dicts, pages)
    dicts = [d for d in dicts if not _is_self_guided_only(d)]
    dicts = drop_noise(dicts)            # jobs, fitness classes, trading webinars: noise.py
    # Somewhere else entirely. The scraper that lets these in now drops them at
    # the source, but that only helps rows written after the fix, and the source
    # in question is the one that is broken — so it would never rewrite them.
    # Applied here, they are gone at the next build.
    # The same for a row whose town is right for its calendar and wrong for the
    # event: the place it was given is "Aix-en-Provence, France".
    def _away(d: dict) -> bool:
        return out_of_area(d.get("town")) or names_a_town_elsewhere(d.get("venue"))
    away = [d for d in dicts if _away(d)]
    if away:
        dicts = [d for d in dicts if not _away(d)]
        where = sorted({d["town"] if out_of_area(d.get("town")) else str(d.get("venue")) for d in away})
        print(f"  {len(away)} event(s) dropped: {', '.join(where)} are outside the 06")
    # Cancelled events stay as their own struck-through row, and must NOT be folded
    # into a collapsed range, or a single cancelled date would disappear into an
    # otherwise-active run of the same event.
    # One name per place (venues.py), BEFORE anything compares venues: the
    # duplicate checks below look at venue words, and "Lino Ventura (Théâtre)"
    # against "THEATRE LINO VENTURA" is the same hall.
    renamed = venues.canonicalise(dicts)
    if renamed:
        print(f"  {renamed} venue name(s) brought to one spelling, "
              f"{sum(1 for d in dicts if d.get('address'))} street address(es) lifted out")
    cancelled = [e for e in dicts if e.get("cancelled")]
    active = [e for e in dicts if not e.get("cancelled")]
    events = _collapse_recurring(_collapse_same_venue(_collapse_overlaps(active))) + cancelled
    for e in events:                      # no em dashes in any displayed title
        title, when = _time_from_title(e.get("title", ""), e.get("time"))
        e["title"] = _clean_title(title)
        if when:
            e["time"] = when
    # Where each event is, for the map. Looked up once per venue and cached in
    # the database (geocode.py); an event whose venue cannot be placed falls back
    # to the town centre and is marked approximate, so the map can say so.
    places = geocode.load(conn)
    _set_streets(events, db.venue_streets(conn))
    for e in events:
        # The cache is keyed on the spelling each venue ARRIVED with, so both
        # that and the tidied name are tried; point_for() says what wins.
        raw_venue, street = e.pop("_venue_raw", None), e.pop("_street", None)
        pt = geocode.point_for(e.get("venue"), e.get("town"), places, address=street)
        if (not pt or pt.get("approx")) and raw_venue and raw_venue != e.get("venue"):
            pt = geocode.point_for(raw_venue, e.get("town"), places) or pt
        if pt:
            e["lat"], e["lon"] = pt["lat"], pt["lon"]
            if pt.get("approx"):
                e["approx"] = True
    _share_points(events)

    _mark_weekly(events)                  # a weekly series is not an every-day one
    events = _group_stage_runs(events)    # a play on several nights: one entry
    _assign_slugs(events)                 # stable, unique short link per event
    # Every category an event belongs to, primary first. Done here, last, so it
    # sees each event's FINAL category: after the brocante fold, the manual pins
    # in overrides.py, and the merging of duplicates. The chips filter on this
    # list, so one event can sit under two of them. `category` is kept as it was
    # for everything that needs exactly one: the row's label, the structured
    # data, and anyone already reading events.json.
    for e in events:
        e["tags"] = [e["category"]] + extra_categories(e.get("title"), e["category"])
    # Which place each event is at, worked out once here rather than twice more
    # in two other languages. The page and the app both read `venueKey`; an
    # event without one is at an address, a bus stop or nowhere, and neither
    # client offers it a venue page. The template used to do this itself in
    # about 150 lines of regex — measured against this, that copy merged one
    # group out of 428, because venues.canonicalise() has already folded the
    # spellings upstream.
    venue_list = venues.index(events, date.today().isoformat())
    # Last of all, so the duplicates are long settled and the site's own
    # "Also on …" is already on the end of the line it protects.
    descriptions = _clean_notes(events)
    # The ten words the page is filtered by. Beside `tags`, never instead of it:
    # the phone apps filter on `tags`. Left off when there are none, which is
    # what the page expects and saves a few bytes on every blood donation.
    for e in events:
        words = doing(e.get("title"), e.get("note"), e.get("category"), e["tags"],
                      e.get("venue"), e.get("time"))
        if words:
            e["do"] = words
    for e in events:                      # nothing private leaves the build
        for k in [k for k in e if k.startswith("_")]:
            del e[k]
    stats = db.stats(conn)

    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)

    # Machine-readable feed — free to ship, useful later for the email digest
    # and for anyone who wants to build on it.
    (out / "events.json").write_text(
        json.dumps(
            {
                "generated": datetime.utcnow().isoformat(timespec="seconds") + "Z",
                "count": len(events),
                "venues": venue_list,
                "events": events,
            },
            ensure_ascii=False,
            indent=1,
        ),
        encoding="utf-8",
    )

    # The full text of every event that has more to say than its one line. A
    # file of its own, fetched the first time somebody opens an event: in the
    # page it would have doubled what every visitor downloads to read a list.
    _write_descriptions(out, descriptions)

    # Per-source health, published so a dead scraper is visible from outside the
    # Action on the day it dies. Tiny file, deliberately at a stable path.
    (out / "sources.json").write_text(
        json.dumps(_source_report(conn, events), ensure_ascii=False, indent=1),
        encoding="utf-8",
    )

    # Which listings are missing a time, a venue or a link, and whose they are.
    # A report only: nothing is dropped for having a gap. See quality.py.
    rep = quality.report(events, descriptions=descriptions)
    (out / "quality.json").write_text(
        json.dumps(rep, ensure_ascii=False, indent=1), encoding="utf-8")
    print(quality.summary(rep))

    # Sitemap. Written here rather than kept in static/ so <lastmod> is the day
    # the site was actually built, which is the only part of it search engines
    # really act on. robots.txt (in static/) points at this file.
    host = _canonical_host()
    base = f"https://{host}" if host else ""

    env = Environment(
        loader=FileSystemLoader(TPL_DIR),
        autoescape=select_autoescape(["html"]),
    )
    # The server-rendered seed rows split the site's own "Also on …" off the
    # description exactly as the page's own row builder does, so the two agree
    # before and after the first render.
    env.filters["split_repeat"] = lambda t: (
        (m.group(1), m.group(2)) if (m := re.match(
            r"^(.*?)\s*·\s*((?:Also|Aussi)\b.*)$", t or "", re.S)) else (t or "", ""))
    tpl = env.get_template("index.html.jinja")

    # Supabase first: it's the only mode a passer-by can use without an account.
    # GITHUB_REPO is always set in CI, so without this ordering the github mode
    # would quietly win and keep asking strangers to sign up for GitHub.
    if SUPABASE_URL and SUPABASE_ANON_KEY:
        submit_mode = "supabase"
    elif SUBMIT_ENDPOINT:
        submit_mode = "endpoint"
    elif GITHUB_REPO:
        submit_mode = "github"
    else:
        submit_mode = "none"

    # AI poster reader endpoint. Explicit POSTER_AI_URL wins; otherwise, if
    # Supabase is configured, default to its read-poster function so deploying the
    # function is all it takes to switch the snap-a-flyer from on-device OCR to AI.
    # Empty string -> the form keeps using in-browser OCR only.
    poster_ai_url = os.environ.get("POSTER_AI_URL", "")
    poster_ai_key = os.environ.get("POSTER_AI_KEY", "")
    if not poster_ai_url and SUPABASE_URL and SUPABASE_ANON_KEY:
        poster_ai_url = f"{SUPABASE_URL}/functions/v1/read-poster"
        poster_ai_key = SUPABASE_ANON_KEY

    updated = (date.today().strftime("%-d %B %Y") if os.name != "nt"
               else date.today().strftime("%d %B %Y"))

    # Server-rendered so a crawler reads a real number. This used to be a
    # literal 0 in the template that JavaScript overwrote on load, which meant
    # every non-rendering client — Googlebot on its first pass, and every AI
    # search fetcher — read "0 Next 7 days" sitting next to "2824 Listed". That
    # is not a missing number, it is a false one: it says the site is empty this
    # week. Same rule the page's own JS applies: in-person only, still running.
    # Counted with landing.on_day, the same test the page's JS and the when-pages
    # use, so the three agree. A plain span check counted a two-night run six
    # weeks apart as on all week, and a Wednesday-only series as on every day.
    _today = date.today()
    _week = [(_today + timedelta(days=i)).isoformat() for i in range(8)]
    week_count = sum(
        1 for e in events
        if not e.get("online") and any(landing.on_day(e, d) for d in _week)
    )

    # Worked out before the home page renders, because the home page links to
    # these: without a real link from the one page search engines already know,
    # every landing page is an orphan that only the sitemap mentions.
    # Past town pages come in so none of them 404s today; the ones that earn
    # their place today go back out, so tomorrow's build knows about them too.
    town_pages, cat_pages = landing.collect(events, db.known_town_pages(conn))
    db.remember_town_pages(conn, [
        (p["path"].strip("/").split("/")[-1], p["name"])
        for p in town_pages if not p.get("thin")
    ])
    town_links, cat_links = landing.nav_links(town_pages, cat_pages)
    # Pages for WHEN: ce soir, ce week-end, aujourd'hui, cette semaine, gratuit.
    # Those phrases are the searches; the home page answers all of them at once
    # and therefore ranks for none of them in particular.
    when_pages = landing.collect_when(events)
    when_links = landing.when_links(when_pages)
    # The other three questions people arrive with: which month, which venue,
    # and is it for children or in English. All of it was already in the feed,
    # behind filters that only JavaScript can reach.
    month_pages = landing.collect_months(events)
    aud_pages = landing.collect_audiences(events)
    venue_pages = landing.collect_venues(events, venue_list, db.known_venue_pages(conn))
    db.remember_venue_pages(conn, [p for p in venue_pages if not p["thin"]])

    html = tpl.render(
        title=SITE_TITLE,
        # _ld_escape, not a bare json.dumps: this blob sits inside a <script>
        # element, so a title containing "</script>" — from a scraped page or a
        # public submission — would close it early and spill the rest of the feed
        # into the document as markup. The escapes are still valid JSON and
        # JSON.parse gives back exactly the same text.
        events_json=_ld_escape(
            json.dumps(_page_events(events), ensure_ascii=False, separators=(",", ":"))
        ),
        # The category chips. "brocante" stays a valid scraper/DB category and is
        # remapped to "marche" in _row_to_dict, so events group under the merged
        # chip; the template prepends an "All the events" chip in front of these.
        categories=DISPLAY_CATEGORIES,
        cat_json=json.dumps(DISPLAY_CATEGORIES, ensure_ascii=False),
        aud_json=json.dumps(AUDIENCES, ensure_ascii=False),
        word_json=json.dumps(WORDS, ensure_ascii=False),
        weather_json=json.dumps(weather or {}),
        stats=stats,
        updated=updated,
        submit_mode=submit_mode,
        submit_endpoint=SUBMIT_ENDPOINT,
        github_repo=GITHUB_REPO,
        supabase_url=SUPABASE_URL,
        supabase_anon_key=SUPABASE_ANON_KEY,
        canonical_host=host,
        canonical_url=f"{base}/" if base else "",
        # Structured data for search engines. Built here, in Python, on purpose:
        # baked into the served HTML it is read on the first crawl, whereas
        # anything assembled by JavaScript depends on the crawler choosing to
        # render the page, which is slower and not guaranteed.
        # One row per place, so the page does not have to work out which
        # listings belong together — venues.index() already did, and the app
        # reads the same answer. Names only; the page groups its own events on
        # `venueKey`.
        venues_json=_ld_escape(
            json.dumps(venue_list, ensure_ascii=False, separators=(",", ":"))
        ),
        events_jsonld=_events_jsonld(events, base),
        site_jsonld=_site_jsonld(base) if base else "",
        town_links=town_links,
        when_links=when_links,
        month_links=landing.page_links(month_pages),
        aud_links=landing.page_links(aud_pages),
        # Escaped here: the home page's template does not do it, and a venue's
        # name is somebody else's text.
        venue_links=[{**v, "name": html_escape(v["name"]), "key": html_escape(v["key"])}
                     for v in landing.venue_links(venue_pages)],
        cat_links=cat_links,
        week_count=week_count,
        seed_feed=_seed_feed(events),
        og_image=f"{base}/og.png" if base else "",
        cf_analytics_token=os.environ.get("CF_ANALYTICS_TOKEN", ""),
        poster_ai_url=poster_ai_url,
        poster_ai_key=poster_ai_key,
        source_count=len({(r["source"] or "").split(":")[0] for r in rows}),
        # The tip jar in the About panel. Empty means no button at all, so the
        # page never ships a dead link to a page that does not exist yet.
        coffee_url=COFFEE_URL,
    )
    (out / "index.html").write_text(html, encoding="utf-8")
    # Googlebot reads the first 2 MB of a page and stops. This one carries every
    # listing for the script to draw, so it grows with the feed: 1.6 MB for
    # 2,000 listings. Everything a crawler needs is written above that data, so
    # going over loses the event markup at the end rather than the page, but it
    # should be somebody's decision and not a surprise.
    size = len(html.encode("utf-8"))
    if size > PAGE_LIMIT * 0.9:
        print(f"  WARNING: the home page is {size / 1e6:.2f} MB; search engines stop reading at 2 MB")

    # PWA + static assets: manifest, service worker, icons. Copied verbatim from
    # static/ so the site is installable to a phone home screen and opens offline.
    # Missing static dir is not an error — the site works fine without the PWA.
    static = Path(__file__).resolve().parent.parent / "static"
    if static.is_dir():
        for f in static.iterdir():
            if f.is_file():
                shutil.copy2(f, out / f.name)
            elif f.is_dir():
                # A folder is a page with an address of its own, copied whole:
                # static/sitehistory/index.html is served at /sitehistory/.
                # Such a page is not added to the sitemap or linked from the
                # home page here; it is reachable by its address only.
                shutil.copytree(f, out / f.name, dirs_exist_ok=True)

    # Town and category landing pages — the only URLs on this site that can rank
    # for "brocante Antibes" or "que faire à Nice". See niceevents/landing.py.
    extra = landing.render_all(
        TPL_DIR, town_pages, cat_pages, base, updated,
        og_image=f"{base}/og.png" if base else "",
        out=out, when_pages=when_pages, month_pages=month_pages,
        aud_pages=aud_pages, venue_pages=venue_pages,
    )

    # /add/ — a real address for the one thing on this site that could not be
    # linked, bookmarked, indexed or quoted. The form itself stays in the dialog
    # on the home page; this page carries the explanation, which is the part
    # worth indexing, and hands over to it.
    if base:
        add_ld = json.dumps({
            "@context": "https://schema.org",
            "@type": "WebPage",
            "name": "Add your event",
            "url": f"{base}/add/",
            "description": ("Put any public event in Nice or the Alpes-Maritimes on "
                            "What's on in Nice. Free, no account, no fee."),
            "isPartOf": {"@type": "WebSite", "name": SITE_TITLE, "url": base + "/"},
            "potentialAction": {
                "@type": "CreateAction",
                "name": "Add an event",
                "target": f"{base}/#add",
            },
        }, ensure_ascii=False)
        add_html = env.get_template("add.html.jinja").render(
            base=base, og_image=f"{base}/og.png", jsonld=_ld_escape(add_ld),
        )
        (out / "add").mkdir(parents=True, exist_ok=True)
        (out / "add" / "index.html").write_text(add_html, encoding="utf-8")
        extra = list(extra or []) + ["/add/"]

    # Sitemap last: it has to name the landing pages, so it cannot be written
    # until they exist. Written here rather than kept in static/ so <lastmod> is
    # the day the site was actually built, which is the only part of it search
    # engines really act on. robots.txt (in static/) points at this file.
    if base:
        (out / "sitemap.xml").write_text(
            _sitemap(base, date.today(), extra), encoding="utf-8"
        )

    return len(events), str(out)
