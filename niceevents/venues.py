"""One name per place, and the street address kept apart from it.

Every source spells a venue its own way and the page printed each as it came.
On 30 Dec 2026 the feed held 545 venue strings for roughly 480 places:

    Palais Nikaïa (60) · Le Palais Nikaia (9) · Palais Nikaia (2) · PALAIS NIKAIA - NICE (1)
    Stockfish (22) · Le Stockfish (4) · STOCKFISH (2)
    Théâtre Lino Ventura (11) · THEATRE LINO VENTURA (22) · Lino Ventura (Théâtre)
    Opéra Nice Côte d'Azur (5) · Opéra Nice Côte d’Azur (21) · Opéra Nice Côte d'Azur 4/6 rue Saint-François de Paule (4)

Three things followed from that, and only one of them was cosmetic. The same
room looked like four rooms. A hundred rows carried a street address glued to
the name, which is why the venue column wrapped on a phone. And the duplicate
check compares venue words, so "Lino Ventura (Théâtre)" against "THEATRE LINO
VENTURA" did not always join — the same comedian was listed twice on one night.

What this does, in order:

  1. `clean()` reads one string: turns "Eau Vive (Théâtre de l')" round, lifts a
     glued street address into its own field, drops a trailing town, and gives a
     SHOUTED name its case back.
  2. `canonicalise()` then looks at every venue in one town together and gives
     each place the spelling most listings already use.

Built to under-merge, like the duplicate check: two halls wrongly joined hide
where an event is, which is worse than one hall written two ways. So places are
only joined inside the same town, on the same words, and a different room of
the same house ("- La Cuisine", "- Les Franciscains") stays its own venue.

The page's Venues view has its own copy of the first step (`venueName` in the
template). It still runs, on names that are now already clean, so nothing there
has to change in step with this.
"""
from __future__ import annotations

import re
import unicodedata
from typing import Optional

from .models import canon_town, is_town, slugify

# ------------------------------------------------------------------ pieces

_STREET_WORDS = (
    r"rue|avenue|av\.?|bd\.?|bvd\.?|boulevard|place|quai|chemin|route|rte\.?|promenade|"
    r"all[ée]es?|impasse|cours|esplanade|mont[ée]e|traverse|parvis|square|passage"
)

#: A street address starting with its number: "4/6 rue …", "25 bis Rue …",
#: "50, boulevard …", "4-6 Place …".
_NUMBERED = re.compile(
    r"(?<![\w/-])\d{1,4}(?:\s?[/-]\s?\d{1,4})?(?:\s?(?:bis|ter))?\s*,?\s+(?:%s)\b" % _STREET_WORDS,
    re.I)

#: The same with no number, only after a name: "Allianz Riviera Boulevard des
#: Jardiniers". Capitalised or abbreviated street word, so a venue that simply
#: has "place" in its name is not cut.
_UNNUMBERED = re.compile(
    r"\s+(?:Boulevard|[Bb]v?d\.?|Avenue|[Aa]v\.|Rue|Quai|Chemin|Route|All[ée]es?)\s+\S", )

#: Street words that are also the first word of many a place's own name:
#: "Place Masséna", "Promenade du Paillon", "Esplanade Kennedy" are venues.
#: So these only end a name when what stands before them plainly is a
#: building: "Auditorium Joseph Raybaud Place de la République" (ten
#: listings on 31 Dec 2026), "Villa Kérylos Impasse Gustave Eiffel".
_UNNUMBERED_OPEN = re.compile(
    r"\s+(?:Place|Promenade|Impasse|Esplanade|Parvis|Square|Cours|Traverse|Mont[ée]e|Passage)\s+\S")
_BUILDING = re.compile(
    r"^(?:l['’]\s?|la |le |les )?(?:auditorium|espace|villa|galerie|m[ée]diath[èe]que|biblioth[èe]que|"
    r"salle|th[ée][aâ]tre|mus[ée]e|chapelle|[ée]glise|cath[ée]drale|cin[ée]ma|maison|centre|palais|"
    r"gymnase|stade|complexe|ch[aâ]teau|fort|office|h[oô]tel|mairie|conservatoire|op[ée]ra|casino|"
    r"librairie|[ée]cole|coll[èe]ge|lyc[ée]e|foyer|halle|piscine|patinoire)\b", re.I)

#: What a ticketing system calls a block of seats, not a place: "CORSO_TRIBUNE".
_CODE = re.compile(r"[A-Z0-9]+(?:_[A-Z0-9]+)+")

#: Words that may sit just before a street word without it being an address:
#: "Maison de la Rue", "Jardin Albert 1er et Place Masséna".
_JOINERS = {"de", "du", "des", "la", "le", "les", "l", "d", "et", "à", "a", "au", "aux",
            "-", "–", "—", "&", "/"}

_POSTCODE = re.compile(r",?\s*\b(?:06|98)\d{3}\b.*$")

_ABBREV = (
    (re.compile(r"\bAv\.?(?=\s)", re.I), "avenue"),
    (re.compile(r"\bB(?:v)?d\.?(?=\s)", re.I), "boulevard"),
    (re.compile(r"\bRte\.?(?=\s)", re.I), "route"),
)
_STREET_CASE = re.compile(r"\b(%s)\b" % _STREET_WORDS, re.I)

#: Accents that capitals drop. Only words that are unmistakably French venue
#: kinds: "Hotel", "Cafe" and "Opera" are left alone because English names use
#: them unaccented on purpose.
_ACCENTS = {
    "theatre": "Théâtre", "eglise": "Église", "musee": "Musée",
    "mediatheque": "Médiathèque", "bibliotheque": "Bibliothèque",
    "cinematheque": "Cinémathèque", "cathedrale": "Cathédrale",
    "chateau": "Château", "barriere": "Barrière", "ecole": "École",
    "lycee": "Lycée", "hopital": "Hôpital",
}
_ACCENT_RE = re.compile(r"\b(%s)\b" % "|".join(_ACCENTS), re.I)

#: Spellings no rule could join safely: what arrives, and the name to show.
#: Carried over from the page's own VENUE_ALIAS so both agree, plus the ones
#: found on 30 Dec 2026. Matched on `key()` of the left side, so case, accents,
#: articles and punctuation do not have to be exact.
_ALIAS_SOURCE = {
    "Distilleries Ideale": "Les Distilleries Idéales",
    "Les distilleries idéales": "Les Distilleries Idéales",
    "CUM - Centre Universitaire Méditerranéen": "Centre Universitaire Méditerranéen",
    "Musée des Beaux-Arts": "Musée des Beaux-Arts Jules Chéret",
    "Centre culturel de la Providence": "Centre Culturel la Providence",
    "Frigo": "Frigo 16", "Frigo 16 · Le 109": "Frigo 16",
    "Villa St Exupery": "Villa Saint Exupéry", "Hostel Villa Saint Exupery Beach": "Villa Saint Exupéry",
    "CDN - Théâtre National de Nice": "Théâtre National de Nice",
    "Théâtre National de Nice - Salle de La Cuisine": "Théâtre National de Nice - La Cuisine",
    "Théâtre National de Nice - Salle des Franciscains": "Théâtre National de Nice - Les Franciscains",
    "Tour - AnimaNice Gorbella": "Centre AnimaNice Gorbella",
    "Cinémathèque": "Cinémathèque de Nice",
    "L'auditorium Joseph Kosma - Conservatoire": "Auditorium Joseph Kosma - Conservatoire",
    "Auditorium Joseph Kosma Conservatoire de Nice": "Auditorium Joseph Kosma - Conservatoire",
    "Stade Allianz Riviera": "Allianz Riviera",
    "Palais des Expos": "Palais des Expositions",
    "Palais des Expos Parvis de l'Europe": "Palais des Expositions",
    # A mall whose own name has a street word in it: not a building on a
    # promenade, so it is named here and clean() leaves it whole.
    "Centre commercial Shopping Promenade Riviera": "Centre commercial Shopping Promenade Riviera",
    "Shopping Promenade Riviera": "Centre commercial Shopping Promenade Riviera",
    "Palais des Expositions Parvis de l'Europe": "Palais des Expositions",
    "JW Marriott - Théâtre Croisette": "Théâtre Croisette",
    "Théâtre Croisette - Palais Stéphanie": "Théâtre Croisette",
    "Théâtre La Licorne": "Théâtre de la Licorne",
    "Centre Animanice La Maioun dóu Rai": "La Maioun dóu Rai",
    "La Maioun Dou Raï": "La Maioun dóu Rai",
    "Casino Barrière Le Ruhl Nice": "Casino Barrière Le Ruhl",
    "Salle Blackbox": "Salle Black Box",
}

#: Dropped from a key: articles and joiners, and the words sources add or leave
#: out at will ("Salle Lou Mesclun" / "Lou Mesclun", "Saint" / "St").
_KEY_DROP = {"le", "la", "les", "l", "de", "du", "des", "d", "et", "en", "au", "aux", "a",
             "salle", "saint", "st", "sainte", "ste"}


def _fold(text: str) -> str:
    t = unicodedata.normalize("NFD", text or "")
    return "".join(c for c in t if not unicodedata.combining(c)).lower()


def key(name: str, town: Optional[str] = None) -> str:
    """What two spellings of one place have in common: letters and digits only,
    articles gone, and a trailing town gone ("Musée Matisse Nice")."""
    words = [w for w in re.sub(r"[^a-z0-9]+", " ", _fold(name)).split() if w not in _KEY_DROP]
    town_words = [w for w in re.sub(r"[^a-z0-9]+", " ", _fold(town or "")).split() if w not in _KEY_DROP]
    if town_words and len(words) > len(town_words) + 1 and words[-len(town_words):] == town_words:
        words = words[:-len(town_words)]
    return "".join(words)


ALIASES = {key(k): v for k, v in _ALIAS_SOURCE.items()}


def _is_shouted(t: str) -> bool:
    letters = [c for c in t if c.isalpha()]
    return len(letters) >= 4 and sum(c.isupper() for c in letters) / len(letters) >= 0.6


_ELISION = {"l", "d", "n", "s", "c", "j", "qu"}


def _recase(v: str) -> str:
    """Finish what the title de-shouter leaves: it treats a word as one unit, so
    "L'ALPHABET", "D'AZUR" and "DIX-HUIT" came back still in capitals. Each part
    either side of an apostrophe or a hyphen gets its own capital, and an elided
    article goes lower-case inside a name: "Palais de l'Europe"."""
    def word(m: re.Match) -> str:
        w = m.group(0)
        if not re.search(r"[A-ZÀ-ÖØ-Þ]{3}", w):
            return w
        parts = re.split(r"(['-])", w)
        out = []
        for i, part in enumerate(parts):
            if part in ("'", "-") or not part:
                out.append(part)
            elif i + 1 < len(parts) and parts[i + 1] == "'" and part.lower() in _ELISION:
                out.append(part.lower() if m.start() else part.capitalize())
            else:
                out.append(part.capitalize() if re.search(r"[AEIOUYÀ-Ü]", part) or len(part) > 5 else part)
        return "".join(out)
    return re.sub(r"\S*['-]\S*", word, v)


def _undouble(v: str) -> str:
    """"place centrale place centrale": a source that printed the field twice."""
    words = v.split()
    half = len(words) // 2
    if half and len(words) % 2 == 0 and [w.lower() for w in words[:half]] == [w.lower() for w in words[half:]]:
        return " ".join(words[:half])
    return v


def _address_case(addr: str) -> str:
    """"7 Bis Rue des Combattants" -> "7 bis rue des Combattants": the number,
    then the street word in lower case and written out, as on a French envelope."""
    a = re.sub(r"\s+", " ", addr).strip(" ,-·")
    a = re.sub(r"^(\d+(?:\s?[/-]\s?\d+)?)\s*(bis|ter)?\s*,\s*", lambda m: f"{m.group(1)}{' ' + m.group(2).lower() if m.group(2) else ''} ", a, flags=re.I)
    a = re.sub(r"^(\d+(?:\s?[/-]\s?\d+)?)\s+(Bis|Ter)\b", lambda m: f"{m.group(1)} {m.group(2).lower()}", a)
    for rx, full in _ABBREV:
        a = rx.sub(full, a)
    return _STREET_CASE.sub(lambda m: m.group(1).lower(), a, count=1)


def street(text: Optional[str]) -> Optional[str]:
    """The street in an address as a source writes it: "Place Émile Begnis - 49
    avenue de la Marne, 06100 Nice, France" -> "49 avenue de la Marne". None when
    there is no street in it ("Nice", "Le Clôt"), because a town or a name sent
    to the address base comes back as somebody else's door."""
    t = re.sub(r"\s+", " ", str(text or "")).replace("’", "'").strip(" ,·-")
    t = _POSTCODE.sub("", t).strip(" ,·-")
    m = _NUMBERED.search(t) or _STREET_CASE.search(t)
    if not m:
        return None
    return _address_case(t[m.start():]) or None


def street_key(name: Optional[str], town: Optional[str]) -> Optional[str]:
    """The key of `venue_streets`, or None for a name that is no venue."""
    k = key(name or "", town)
    return f"{k}|{slugify(town or '')}" if k and not _NOT_A_PLACE.match(_fold(name)) else None


def _flip_parenthesis(v: str) -> str:
    """theatres.nice.fr files its halls for an index: "Lino Ventura (Théâtre)",
    "Eau Vive (Théâtre de l')", "Entre-Pont (L')". Turn them the right way round."""
    m = re.match(r"^(.+?)\s*\((.+)\)$", v)
    if not m:
        return v
    name, kind = m.group(1).strip(), m.group(2).strip()
    if re.fullmatch(r"l['’]", kind, re.I):
        return "L'" + name
    if kind.lower() == "centre culturel":
        return name
    if re.search(r"th[eé][aâ]tre|^centre culturel", kind, re.I):
        kind = kind[0].upper() + kind[1:]
        return kind + name if kind.endswith(("'", "’")) else f"{kind} {name}"
    return v


def clean(raw: Optional[str], town: Optional[str] = None) -> tuple[Optional[str], Optional[str]]:
    """(name, address) for one venue string. `address` is None when the source
    gave none, and equals nothing else: a venue that IS only an address keeps it
    as its name, tidied, because that is all there is to show."""
    if not raw:
        return None, None
    v = re.sub(r"\s+", " ", str(raw)).replace("’", "'").strip(" ,·-")
    if not v:
        return None, None
    v = _undouble(_flip_parenthesis(v))
    # Not a name: a postcode standing alone ("06700"), or a seating code.
    if not re.search(r"[A-Za-zÀ-ÿ]{2}", v) or _CODE.fullmatch(v):
        return None, None

    # A spelling the alias table knows whole is settled: nothing below may
    # take it apart first ("Palais des Expos Parvis de l'Europe").
    known = ALIASES.get(key(v)) or ALIASES.get(key(v, town))
    if known:
        return known, None

    address = None
    # Several places in one field ("Place Masséna, Quai des États-Unis, Promenade
    # du Paillon, Square Leclerc"), or a route ("… (départ) – … (arrivée)"): there
    # is no one name and no one address in it, so it is left whole.
    several = v.count(",") >= 3 or re.search(r"\((?:d[ée]part|arriv[ée]e)\)", v, re.I)
    # The whole string is an address: "2, rue La Bruyère", "8 Rue Spitalieri".
    lead = _NUMBERED.match(v)
    if lead and not several:
        return _address_case(_POSTCODE.sub("", v)), None

    # A name, then an address glued on.
    m = None if several else _NUMBERED.search(v)
    if several:
        pass
    elif m and m.start() >= 4:
        address = v[m.start():]
        v = v[:m.start()]
    else:
        u = _UNNUMBERED.search(v)
        if u and u.start() >= 5:
            before = v[:u.start()].split()
            if before and before[-1].lower().strip("'") not in _JOINERS:
                address = v[u.start():].strip()
                v = v[:u.start()]
        else:
            u = _UNNUMBERED_OPEN.search(v)
            before = v[:u.start()].split() if u else []
            if len(before) >= 2 and _BUILDING.match(v) \
                    and before[-1].lower().strip("'") not in _JOINERS:
                address = v[u.start():].strip()
                v = v[:u.start()]
    if address:
        address = _address_case(_POSTCODE.sub("", address)) or None
    v = _POSTCODE.sub("", v).strip(" ,·-")

    # A trailing town the row already states: "Espace Miramar, Cannes",
    # "PALAIS NIKAIA - NICE". Only after a comma or a dash, so "Conservatoire de
    # Nice" and "Opéra Nice Côte d'Azur" keep theirs.
    tail = re.search(r"\s*[,-]\s*([^,-]+)$", v)
    if tail and town and slugify(canon_town(tail.group(1))) == slugify(town) and tail.start() >= 4:
        v = v[:tail.start()]

    if _is_shouted(v):
        from .site import _deshout          # late: site imports this module
        v = _recase(_deshout(v))
    v = _ACCENT_RE.sub(lambda m: _ACCENTS[m.group(1).lower()], v)
    v = v.strip(" ,·-")
    if not v:
        return (address, None) if address else (None, None)
    v = v[0].upper() + v[1:]
    return v, address


def _one_letter_apart(a: str, b: str) -> bool:
    """One LETTER added or dropped in a long key: "fourmiliere" / "fourmilliere",
    "jardinarenes" / "jardinsarenes". Never a digit ("salle1" is not "salle12"),
    never a swap ("studioa" is not "studiob")."""
    if abs(len(a) - len(b)) != 1 or min(len(a), len(b)) < 9:
        return False
    short, long_ = sorted((a, b), key=len)
    for i in range(len(long_)):
        if long_[:i] + long_[i + 1:] == short:
            return long_[i].isalpha()
    return False


def _best(names: dict[str, int], town: Optional[str] = None) -> str:
    """The spelling to show for a place: the one most listings use, then the
    one with its accents and capitals. "Musée Matisse Nice" gives way to "Musée
    Matisse" when both are in use: the row already says which town."""
    pool = dict(names)
    if town and len(pool) > 1:
        t = _fold(town)
        for name in list(pool):
            for cut in ((name[:-len(town)].rstrip(" ,-").removesuffix(" de"),) if _fold(name).endswith(" " + t) else ()):
                if cut in pool and cut != name:
                    pool[cut] += pool.pop(name)

    def score(item):
        name, count = item
        accents = sum(1 for c in name if unicodedata.normalize("NFD", c) != c)
        caps = sum(1 for w in name.split() if w[:1].isupper())
        return (count, accents, caps, -len(name))
    return max(pool.items(), key=score)[0]


def canonicalise(events: list[dict]) -> int:
    """Give every event its venue's one name, in place. Returns how many rows
    changed. Sets `address` when a street address was lifted out of the venue,
    and `_venue_raw` (the string as it arrived) so the map lookup, whose cache
    is keyed on the old spellings, can still find the point."""
    cleaned: list[tuple[dict, str, Optional[str], bool]] = []
    for e in events:
        raw = e.get("venue")
        if not raw:
            continue
        name, address = clean(raw, e.get("town"))
        if not name:
            # Nothing in it names a place: better no venue than "06700". The
            # row still has its town, and the map falls back to that.
            if not re.search(r"[A-Za-zÀ-ÿ]{2}", str(raw)) or _CODE.fullmatch(str(raw).strip()):
                e.pop("venue", None)
            continue
        name = ALIASES.get(key(name)) or ALIASES.get(key(name, e.get("town"))) or name
        cleaned.append((e, name, address, _is_shouted(str(raw))))

    # Group by (town, key). Shouted originals vote with less weight, so a name
    # somebody typed properly wins over one a ticketing system capitalised.
    groups: dict[tuple[str, str], dict[str, int]] = {}
    for e, name, _addr, shouted in cleaned:
        k = (e.get("town") or "", key(name, e.get("town")))
        if not k[1]:
            continue
        g = groups.setdefault(k, {})
        g[name] = g.get(name, 0) + (1 if shouted else 4)

    # Fold keys one letter apart into the busier of the two, town by town.
    alias_of: dict[tuple[str, str], tuple[str, str]] = {}
    by_town: dict[str, list[str]] = {}
    for town, k in groups:
        by_town.setdefault(town, []).append(k)
    for town, keys in by_town.items():
        keys.sort(key=lambda k: -sum(groups[(town, k)].values()))
        for i, big in enumerate(keys):
            if (town, big) in alias_of:
                continue
            for small in keys[i + 1:]:
                if (town, small) not in alias_of and _one_letter_apart(big, small):
                    alias_of[(town, small)] = (town, big)
    for small, big in alias_of.items():
        for name, n in groups.pop(small).items():
            groups[big][name] = groups[big].get(name, 0) + n

    shown = {k: _best(names, k[0]) for k, names in groups.items()}

    changed = 0
    for e, name, address, _shouted in cleaned:
        k = (e.get("town") or "", key(name, e.get("town")))
        k = alias_of.get(k, k)
        final = shown.get(k, name)
        e["_venue_raw"] = e["venue"]
        if final != e["venue"]:
            changed += 1
        e["venue"] = final
        if address and address != final:
            e["address"] = address
    return changed


# ------------------------------------------------------- one place, one key

#: What arrives in the venue field but is not a place anyone can go to: a bare
#: street address ("8 rue Spitalieri", 5 listings; "2 rue La Bruyère", 7), a
#: stop on the mobile library's round ("Arrêt de bus « Lycée Massena »"), a
#: source's own banner, the town repeating itself, or the word "Le" alone.
#: The page already drops these from its Venues view — but not from the panel
#: under an event, which is why whatsonnice.com today offers "Also at Online
#: event that day" with 212 online listings behind it, and "Also at 8 rue
#: Spitalieri".
_NOT_A_PLACE = re.compile(
    r"^(\d|rue\b|avenue\b|av\b|boulevard\b|bd\b|bvd\b|route\b|rte\b|chemin\b"
    r"|via\b|corso\b|arrets?\b|agenda tango|ilovenice|swingin'?nice"
    r"|restaurant of the week|centre-ville|vieux nice|gymnase$)")


def index(events: list[dict], today: str) -> list[dict]:
    """Give every event at a real place its venue's key, in place, and return
    the venues: one row per place, with the name to show and the letter to file
    it under.

    An event with no ``venueKey`` has no place to point at, and both clients
    read it that way: no Venues row, no "Coming up at …" panel.

    The name shown drops anything after the first comma — "Anthéa, Antipolis
    Théâtre d'Antibes" is Anthéa, and a phone row has no space for the rest.
    The key is built from that shortened name, which joins the only pair
    :func:`clean` leaves apart: "Archives municipales de Cannes, Villa
    Montrose" and ", espace Calmette" are two rooms of one building. That is a
    comma clause, not a named hall — the halls this deliberately keeps apart
    ("- La Cuisine", "- Les Franciscains") are separated by a dash and survive.
    """
    groups: dict[str, dict] = {}
    for e in events:
        raw, town = e.get("venue"), e.get("town") or ""
        if not raw or e.get("online") or (e.get("end") or e["start"]) < today:
            continue
        name = str(raw).split(",", 1)[0].strip().rstrip(" ,·-")
        folded = _fold(name)
        if (len(name) < 3 or folded == _fold(town)
                or _NOT_A_PLACE.match(folded) or is_town(name)):
            continue
        k = (key(name, town) or folded) + "|" + town
        e["venueKey"] = k
        g = groups.setdefault(k, {"key": k, "town": town, "names": {}})
        g["names"][name] = g["names"].get(name, 0) + 1

    out = []
    for g in groups.values():
        # The spelling most listings use; ties go to the shorter one.
        name = max(g["names"].items(), key=lambda kv: (kv[1], -len(kv[0])))[0]
        out.append({"key": g["key"], "name": name[:1].upper() + name[1:],
                    "town": g["town"],
                    # Filed under its own name, not under "The": La Zonmé sits
                    # with the Z's.
                    "sort": re.sub(r"^(le |la |les |l'\s?)", "", _fold(name))})
    out.sort(key=lambda v: (v["sort"], v["town"]))
    return out
