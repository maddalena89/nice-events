"""Where each venue is, so events can be dots on a map.

Looked up once per venue from OpenStreetMap's Nominatim and cached in
data/places.json, which is committed. A nightly run only ever looks up venues it
has never seen, so the file grows by a handful a week and the service is barely
touched. Nominatim asks for at most one request a second and a real contact in
the User-Agent; both are honoured below.

A venue that cannot be found is remembered as a miss, with the date, so the next
run does not ask again and again. Misses are retried after RETRY_DAYS, because
venues do get added to OpenStreetMap.

Nothing here can break a build: no network, a slow answer, a changed format —
the cache is used as it stands and events without a point simply have no dot.
"""
from __future__ import annotations

import json
import logging
import re
import time
import unicodedata
from datetime import date, timedelta
from pathlib import Path
from typing import Optional

import httpx

from . import placed

log = logging.getLogger(__name__)

CACHE = Path("data/places.json")      # only for the one-off import of an old file
URL = "https://nominatim.openstreetmap.org/search"
UA = "whatsonnice.com event map (hello@whatsonnice.com)"
PAUSE = 1.1                      # Nominatim's rule: one request a second, at most
#: Street addresses go to the French national address base (Base Adresse
#: Nationale, served by the Géoplateforme): open data, no key, and it says which
#: commune it found. OpenStreetMap asked for "7 bis rue des Combattants en
#: Afrique du Nord, Nice" answers with the street of that name in
#: Tourrette-Levens, ten kilometres north, and does not know the quai Amiral
#: Infernet at all. Only the street and the town are sent.
BAN = "https://data.geopf.fr/geocodage/search"
BAN_PAUSE = 0.25                 # its limit is 50 a second; this is a courtesy
BAN_DOOR_SCORE = 0.7             # the same, when the door number was not found
BAN_SCORE = 0.5                  # below this the answer is a guess at the words
NEAR_KM = 6.0                    # a hamlet's address is filed under its commune
#: No venue of a town is further from its centre than this. The stadium is 6.1 km
#: from the middle of Nice; a comedy club in the old town, found by name alone,
#: was pinned 12 km away on Cap-d'Ail.
FAR_KM = 9.0
#: A place found by name in the next commune is still believed this close to the
#: town's own centre (Sophia Antipolis is four communes at once).
NEXT_DOOR_KM = 3.0
RETRY_DAYS = 60

#: The 06 and Monaco, generously. Anything outside is the wrong "Nice" — there is
#: one in Belgium and a Saint-Laurent in Quebec — and is thrown away.
BOX = (43.35, 6.55, 44.40, 7.75)      # south, west, north, east

#: Town centres, for an event whose venue cannot be placed. Marked approximate so
#: the map can draw it differently; better than no dot for "Nice, somewhere".
TOWN_FALLBACK_ZOOM = 14


def _clean(venue: str) -> str:
    """Trim a venue string down to something a map can find.

    Sources paste whole addresses, floor numbers and opening hours into the venue
    field: "Fairmont Avenue des Spélugues, 98000 Monaco Salon Mistrau". Keep the
    first two comma-parts, drop postcodes and leading street numbers.
    """
    v = re.sub(r"\s+", " ", venue or "").strip()
    v = re.sub(r"\b\d{5}\b", " ", v)                       # postcodes
    parts = [p.strip() for p in v.split(",") if p.strip()]
    v = ", ".join(parts[:2]) if parts else v
    v = re.sub(r"^\d+\s*(bis|ter)?\s+", "", v, flags=re.I)  # leading street number
    return v.strip(" ,-·")


def _key(venue: str, town: str) -> str:
    """One key per real place, whatever punctuation the source used.

    The page tidies venue text before it draws it ("Raoul Mille – Gare du Sud"
    becomes "...- Gare du Sud"), while the lookup saw the raw text, so the two
    never matched and every event fell back to its town centre (5 Oct 2026).
    Accents, case and every punctuation mark are folded away here so both forms
    land on the same key."""
    s = unicodedata.normalize("NFD", f"{venue}|{town}").encode("ascii", "ignore").decode()
    s = s.replace("|", " ~ ")                     # keep venue and town apart
    return re.sub(r"[^a-z0-9~]+", " ", s.lower()).strip()


def load(conn=None) -> dict:
    """The cache: {key: {"lat","lon","venue","town",...}}. From the database when
    given a connection (the real path), else from the old JSON file."""
    if conn is not None:
        out = {}
        for r in conn.execute("SELECT key, venue, town, lat, lon, seen_on FROM places"):
            out[r["key"] if not isinstance(r, tuple) else r[0]] = {
                "venue": r["venue"], "town": r["town"], "lat": r["lat"], "lon": r["lon"],
                ("found_on" if r["lat"] is not None else "missed_on"): r["seen_on"]}
        return out
    try:
        return json.loads(CACHE.read_text())
    except (OSError, ValueError):
        return {}


def save(cache: dict, conn=None) -> None:
    if conn is not None:
        conn.executemany(
            "INSERT INTO places (key, venue, town, lat, lon, seen_on) VALUES (?,?,?,?,?,?) "
            "ON CONFLICT(key) DO UPDATE SET venue=excluded.venue, town=excluded.town, "
            "lat=excluded.lat, lon=excluded.lon, seen_on=excluded.seen_on",
            [(k, v.get("venue"), v.get("town"), v.get("lat"), v.get("lon"),
              v.get("found_on") or v.get("missed_on") or date.today().isoformat())
             for k, v in cache.items()])
        conn.commit()
        return
    CACHE.parent.mkdir(parents=True, exist_ok=True)
    CACHE.write_text(json.dumps(cache, ensure_ascii=False, indent=0, sort_keys=True))


def _in_box(lat: float, lon: float) -> bool:
    s, w, n, e = BOX
    return s <= lat <= n and w <= lon <= e


def _variants(venue: str, town: str) -> list[str]:
    """The forms to try, shortest-but-still-specific last.

    Sources write venues in every shape: "Fairmont Avenue des Spélugues, 98000
    Monaco Salon Mistrau" (a hotel with its address and a room name), "anthéa,
    Antipolis Théâtre d'Antibes" (the name, then what it is). Trying the whole
    string, then its first part, then the name with its type word, finds most of
    them; what is left is usually not in OpenStreetMap at all.
    """
    where = "Monaco" if town.lower() == "monaco" else f"{town}, France"
    first = re.split(r"[,·—–-]", venue)[0].strip()
    first = re.sub(r"^\d+\s*(bis|ter)?\s+", "", first, flags=re.I)
    out = [f"{_clean(venue)}, {where}", f"{first}, {where}"]
    # "Bibliothèque Raoul Mille - Gare du Sud": the tail is the district, and the
    # library is mapped under its own name alone.
    head = re.split(r"\s+[-–—]\s+", venue)[0].strip()
    if head and head != first:
        out.append(f"{head}, {where}")
    # "Semeuse (Théâtre de la)" — the city writes the name first and what it is
    # in brackets. Put it back the way a map has it: "Théâtre de la Semeuse".
    m = re.match(r"^(.+?)\s*\((.+?)\)", venue)
    if m:
        kind_, name_ = m.group(2).strip(), m.group(1).strip()
        if re.search(r"\b(de la|du|des|de|d')$", kind_, re.I):   # "Théâtre de la" + "La Tour"
            name_ = re.sub(r"^(la|le|les|l')\s*", "", name_, flags=re.I)
        out.append(f"{kind_} {name_}, {where}")
    kind = re.search(r"(th[ée][âa]tre|mus[ée]e|biblioth[èe]que|cin[ée]ma|galerie|salle|"
                     r"[ée]glise|chapelle|villa|palais|parc|jardin|stade|port|plage)", venue, re.I)
    if kind and kind.group(0).lower() not in first.lower():
        out.append(f"{kind.group(0)} {first}, {where}")
    seen, uniq = set(), []
    for q in out:
        q = re.sub(r"\s+", " ", q).strip()
        if len(q) > len(where) + 3 and q not in seen:
            seen.add(q); uniq.append(q)
    return uniq


#: Words that say what kind of place it is, not which one. "Bibliothèque de
#: Cimiez" was answered with the library at the port: only "Cimiez" tells them
#: apart, so that is the word the answer has to contain.
_KINDS = set("""a au aux d de des du en et l la le les sur salle espace theatre bibliotheque
    mediatheque musee centre culturel culturelle place galerie ecole lycee college campus cinema
    cafe bar restaurant hotel palais villa maison eglise chapelle parc jardin stade gymnase port
    plage parking club auditorium municipal municipale national nationale nice france rue avenue
    boulevard quai chemin route saint sainte st ste""".split())


def _same_place(venue: str, town: str, found: dict) -> bool:
    """Whether what the map answered can be the venue that was asked about: one
    of the words that single it out has to be in the answer."""
    words = set(_fold(venue).split()) - _KINDS - set(_fold(town).split())
    words = {w for w in words if len(w) > 2 and not w.isdigit()}
    said = _fold(f"{found.get('name') or ''} {found.get('display_name') or ''}").split()
    return not words or not said or bool(words & set(said))


def _right_town(town: str, found: dict, hit: tuple[float, float],
                centre: Optional[tuple[float, float]]) -> bool:
    """Whether the answer is in the town that was asked about."""
    km = _km(hit, centre) if centre else None
    if km is not None and km > FAR_KM:
        return False
    a = found.get("address") or {}
    communes = {_fold(a[k]) for k in ("city", "town", "village", "municipality", "hamlet", "suburb")
                if a.get(k)}
    if not communes or _fold(town) in communes:
        return True
    return km is not None and km <= NEXT_DOOR_KM


def _ask(client: httpx.Client, q: str, venue: str = "", town: str = "",
         centre: Optional[tuple[float, float]] = None) -> Optional[tuple[float, float]]:
    """The first answer that is the right place in the right town. Without a
    `town` (looking up a town itself) any point in the 06 will do."""
    s, w, n, e = BOX
    r = client.get(URL, params={"q": q, "format": "jsonv2", "limit": 5 if town else 1,
                                "addressdetails": 1, "viewbox": f"{w},{n},{e},{s}", "bounded": 1})
    if r.status_code != 200:
        log.warning("geocode: HTTP %s for %r", r.status_code, q)
        return None
    for found in r.json():
        hit = float(found["lat"]), float(found["lon"])
        if _in_box(*hit) and (not town or (_same_place(venue, town, found)
                                           and _right_town(town, found, hit, centre))):
            return hit
    return None


#: Rooms and halls that no listing gives a street for, and that no map knows by
#: the name the listing uses: the auditorium is inside the conservatoire, the
#: foyer inside the opera. Folded venue name -> street, looked up like any other
#: address. Only streets that are certain belong here; a guess puts thirty
#: concerts on the wrong pavement.
KNOWN_STREETS = {
    ("auditorium joseph kosma", "nice"): "127 avenue de Brancolar",
    ("foyer montserrat caballe", "nice"): "4 rue Saint-François de Paule",
    ("musee national marc chagall", "nice"): "36 avenue Docteur Ménard",
}


def known_street(venue: Optional[str], town: Optional[str]) -> Optional[str]:
    v, t = _fold(venue or ""), _fold(town or "")
    for (name, where), street in KNOWN_STREETS.items():
        if where == t and v.startswith(name):
            return street
    return None


def address_key(address: str, town: str) -> str:
    """The cache key of a street address. Apart from venue names: "Place
    Garibaldi" the address and a venue that is called that are not one entry."""
    return "addr " + _key(address, town)


def _km(a: tuple[float, float], b: tuple[float, float]) -> float:
    import math
    dx = (a[1] - b[1]) * 111.32 * math.cos(math.radians((a[0] + b[0]) / 2))
    return math.hypot((a[0] - b[0]) * 110.57, dx)


def _centre(town: str, cache: dict) -> Optional[tuple[float, float]]:
    c = cache.get(_key("", town)) or {}
    return (c["lat"], c["lon"]) if c.get("lat") is not None else None


def has_number(address: Optional[str]) -> bool:
    """A door ("163 boulevard du Mercantour"), not just a street."""
    return bool(re.match(r"\s*\d", address or ""))


def _fold(s: str) -> str:
    s = unicodedata.normalize("NFD", s or "").encode("ascii", "ignore").decode()
    return re.sub(r"[^a-z0-9]+", " ", s.lower()).strip()


def _ask_address(client: httpx.Client, address: str, town: str,
                 centre: Optional[tuple[float, float]] = None) -> Optional[tuple[float, float]]:
    """Where a street address is, or None. An answer in another commune is
    refused unless it is close to the town's own centre (Auron's streets are
    filed under Saint-Étienne-de-Tinée): the same street name exists in a dozen
    villages, and a pin in the wrong one is worse than a pin on the town."""
    if _fold(town) == "monaco":                     # not in the French base
        hit = _ask(client, f"{address}, Monaco")
        return hit if hit and (centre is None or _km(hit, centre) <= NEAR_KM) else None
    r = client.get(BAN, params={"q": f"{address} {town}", "limit": 1})
    if r.status_code != 200:
        log.warning("geocode: address HTTP %s for %r", r.status_code, address)
        return None
    feats = r.json().get("features") or []
    if not feats:
        return None
    p = feats[0].get("properties") or {}
    lon, lat = feats[0]["geometry"]["coordinates"][:2]
    hit = (float(lat), float(lon))
    if p.get("type") == "municipality":             # it only recognised the town
        return None
    # Asked for a door and given a street, it has to be sure of the street: a
    # door now wins over the venue's name (point_for).
    door = has_number(address) and p.get("type") != "housenumber"
    if float(p.get("score") or 0) < (BAN_DOOR_SCORE if door else BAN_SCORE) or not _in_box(*hit):
        return None
    same_town = _fold(p.get("city") or "") == _fold(town)
    near = centre is not None and _km(hit, centre) <= NEAR_KM
    return hit if same_town or near else None


def lookup_addresses(pairs: list[tuple[str, str]], cache: dict, budget: int = 400,
                     today: Optional[date] = None, deadline: Optional[float] = None,
                     clock=time.monotonic) -> dict:
    """Place every (street address, town) the cache does not know yet.

    For the venues whose name the map has never heard of: "La Zonmé" is not in
    OpenStreetMap, "7 bis rue des Combattants en Afrique du Nord" is a real
    door. Misses are remembered and asked again after RETRY_DAYS, as for names,
    and `deadline` works as in lookup_missing."""
    today = today or date.today()
    todo = []
    for address, town in dict.fromkeys(pairs):
        if not address or not town or town.lower() == "online":
            continue
        k = address_key(address, town)
        hit = cache.get(k)
        if hit and (hit.get("lat") is not None or
                    hit.get("missed_on", "") > (today - timedelta(days=RETRY_DAYS)).isoformat()):
            continue
        todo.append((k, address, town))
    if not todo:
        return cache
    log.info("geocode: %d street address(es) to look up", len(todo))
    try:
        with httpx.Client(headers={"User-Agent": UA}, timeout=20.0) as client:
            for i, (k, address, town) in enumerate(todo[:budget]):
                if deadline is not None and clock() >= deadline:
                    log.info("geocode: out of time, %d address(es) left for another night", len(todo) - i)
                    break
                centre = _centre(town, cache)
                hit = None
                try:
                    hit = _ask_address(client, address, town, centre)
                except Exception as e:                      # one bad answer, carry on
                    log.warning("geocode: %s — %s", address[:40], e)
                cache[k] = ({"lat": round(hit[0], 6), "lon": round(hit[1], 6), "venue": address,
                             "town": town, "found_on": today.isoformat()} if hit else
                            {"lat": None, "venue": address, "town": town,
                             "missed_on": today.isoformat()})
                time.sleep(PAUSE if _fold(town) == "monaco" else BAN_PAUSE)
    except Exception as e:
        log.warning("geocode: addresses stopped early (%s)", e)
    return cache


def lookup_missing(pairs: list[tuple[str, str]], cache: dict,
                   budget: int = 500, today: Optional[date] = None,
                   deadline: Optional[float] = None, clock=time.monotonic) -> dict:
    """Fill in every (venue, town) the cache does not know yet. Returns the cache.

    `deadline` is a reading of `clock` after which no further venue is asked
    about (RUN_LIMIT_S in run.py). A venue that was not asked about is not
    recorded as missing, so it is still due the next night."""
    today = today or date.today()
    todo = []
    for venue, town in pairs:
        if not venue or not town or town.lower() == "online":
            continue
        k = _key(venue, town)
        hit = cache.get(k)
        if hit and (hit.get("lat") is not None or
                    hit.get("missed_on", "") > (today - timedelta(days=RETRY_DAYS)).isoformat()):
            continue
        todo.append((k, venue, town))
    if not todo:
        return cache
    log.info("geocode: %d venue(s) to look up", len(todo))
    try:
        with httpx.Client(headers={"User-Agent": UA}, timeout=20.0) as client:
            for i, (k, venue, town) in enumerate(todo[:budget]):
                if deadline is not None and clock() >= deadline:
                    log.info("geocode: out of time, %d venue(s) left for another night", len(todo) - i)
                    break
                hit = None
                centre = _centre(town, cache)
                for q in _variants(venue, town):
                    try:
                        hit = _ask(client, q, venue, town, centre)
                    except Exception as e:                  # one bad answer, carry on
                        log.warning("geocode: %s — %s", venue[:40], e)
                    time.sleep(PAUSE)
                    if hit:
                        break
                cache[k] = ({"lat": round(hit[0], 6), "lon": round(hit[1], 6), "venue": venue,
                             "town": town, "found_on": today.isoformat()} if hit else
                            {"lat": None, "venue": venue, "town": town,
                             "missed_on": today.isoformat()})
                time.sleep(PAUSE)
    except Exception as e:
        log.warning("geocode: stopped early (%s)", e)
    return cache


def lookup_towns(towns: list[str], cache: dict, today: Optional[date] = None,
                 deadline: Optional[float] = None, clock=time.monotonic) -> dict:
    """A point for each town itself, so an event with no findable venue still has
    a dot — drawn as approximate, because it only says "somewhere in Vence".

    `deadline` works as in lookup_missing: no town is asked about after it."""
    today = today or date.today()
    todo = [t for t in dict.fromkeys(towns)
            if t and t.lower() != "online" and cache.get(_key("", t), {}).get("lat") is None]
    if not todo:
        return cache
    log.info("geocode: %d town centre(s) to look up", len(todo))
    try:
        with httpx.Client(headers={"User-Agent": UA}, timeout=20.0) as client:
            for i, town in enumerate(todo):
                if deadline is not None and clock() >= deadline:
                    log.info("geocode: out of time, %d town(s) left for another night", len(todo) - i)
                    break
                q = "Monaco" if town.lower() == "monaco" else f"{town}, Alpes-Maritimes, France"
                try:
                    hit = _ask(client, q)
                except Exception as e:
                    log.warning("geocode: town %s — %s", town, e)
                    hit = None
                cache[_key("", town)] = ({"lat": round(hit[0], 6), "lon": round(hit[1], 6),
                                          "venue": "", "town": town, "found_on": today.isoformat()}
                                         if hit else {"lat": None, "venue": "", "town": town,
                                                      "missed_on": today.isoformat()})
                time.sleep(PAUSE)
    except Exception as e:
        log.warning("geocode: towns stopped early (%s)", e)
    return cache


def point_for(venue: Optional[str], town: Optional[str], cache: dict,
              address: Optional[str] = None) -> Optional[dict]:
    """{"lat","lon"} for an event, or None. In this order, surest first:

      1. a point checked by hand (placed.py);
      2. the street address, when it has a door number;
      3. the venue by name, unless that is nowhere near the town;
      4. a street with no number;
      5. the town itself, marked approximate.

    The name used to come before the address, and a name can be found in the
    wrong place: Le Dix-Huit, 18 boulevard Carabacel, was pinned a kilometre
    away with its address printed beside it."""
    by_hand = placed.point(venue, town)
    if by_hand:
        return {"lat": by_hand[0], "lon": by_hand[1]}
    at = cache.get(address_key(address, town)) if address and town else None
    if at and at.get("lat") is None:
        at = None
    if at and has_number(address):
        return {"lat": at["lat"], "lon": at["lon"]}
    if venue and town:
        hit = cache.get(_key(venue, town))
        if hit and hit.get("lat") is not None:
            centre = _centre(town, cache)
            if centre is None or _km((hit["lat"], hit["lon"]), centre) <= FAR_KM:
                return {"lat": hit["lat"], "lon": hit["lon"]}
    if at:
        return {"lat": at["lat"], "lon": at["lon"]}
    if town:
        hit = cache.get(_key("", town)) or cache.get(_key(town, town))
        if hit and hit.get("lat") is not None:
            return {"lat": hit["lat"], "lon": hit["lon"], "approx": True}
    return None
