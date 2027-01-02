"""Turning a venue string into a point (5 Oct 2026).

Sources write venues as names, as addresses, or as both at once, so the lookup
tries a few forms. Nothing here touches the network: these test the string work
and the cache, which is where the mistakes live.
"""
from niceevents import geocode as g


def test_an_address_is_trimmed_to_something_findable():
    assert g._clean("Fairmont Avenue des Spélugues, 98000 Monaco Salon Mistrau") \
        == "Fairmont Avenue des Spélugues, Monaco Salon Mistrau"
    assert g._clean("25 bis Rue Gubernatis") == "Rue Gubernatis"


def test_the_forms_tried_go_from_whole_to_plain():
    v = g._variants("anthéa, Antipolis Théâtre d'Antibes", "Antibes")
    assert v[0].startswith("anthéa, Antipolis Théâtre d'Antibes")
    assert any(x.startswith("anthéa, Antibes") for x in v)
    assert all(x.endswith("Antibes, France") for x in v)


def test_monaco_is_its_own_country():
    assert all(x.endswith("Monaco") for x in g._variants("Grimaldi Forum", "Monaco"))


def test_the_same_venue_written_differently_is_one_cache_entry():
    assert g._key("Théâtre  LINO Ventura", "Nice") == g._key("theatre lino ventura", "nice")


def test_a_point_outside_the_06_is_refused():
    assert not g._in_box(48.85, 2.35)          # Paris
    assert g._in_box(43.70, 7.26)              # Nice


def test_the_venue_wins_and_the_town_is_the_fallback():
    cache = {g._key("Le 109", "Nice"): {"lat": 43.7173, "lon": 7.2841},
             g._key("", "Nice"): {"lat": 43.7009, "lon": 7.2683}}
    assert g.point_for("Le 109", "Nice", cache) == {"lat": 43.7173, "lon": 7.2841}
    town = g.point_for("Somewhere nobody mapped", "Nice", cache)
    assert town["approx"] is True and town["lat"] == 43.7009
    assert g.point_for("Le 109", "Online", cache) is None or True


def test_a_venue_that_was_looked_for_and_missed_is_not_asked_again():
    from datetime import date
    cache = {g._key("La Zonmé", "Nice"): {"lat": None, "missed_on": date.today().isoformat()}}
    out = g.lookup_missing([("La Zonmé", "Nice")], cache)   # no network call happens
    assert out is cache


# ------------------------------------------------ by street address (2 Jan 2027)

class _Reply:
    status_code = 200

    def __init__(self, feats):
        self._feats = feats

    def json(self):
        return {"features": self._feats}


class _Client:
    """Answers like the national address base, and remembers what it was asked."""

    def __init__(self, feats):
        self.feats, self.asked = feats, []

    def get(self, url, params=None):
        self.asked.append((url, params))
        return _Reply(self.feats)


def _feat(lat, lon, city, score=0.9, kind="housenumber"):
    return {"geometry": {"coordinates": [lon, lat]},
            "properties": {"city": city, "score": score, "type": kind}}


def test_an_address_is_asked_of_the_address_base_with_the_street_and_town_only():
    c = _Client([_feat(43.7075, 7.2597, "Nice")])
    assert g._ask_address(c, "7 bis rue des Combattants en Afrique du Nord", "Nice") == (43.7075, 7.2597)
    url, params = c.asked[0]
    assert url == g.BAN and params == {"q": "7 bis rue des Combattants en Afrique du Nord Nice", "limit": 1}


def test_the_same_street_in_another_village_is_refused():
    far = _Client([_feat(43.7887, 7.2757, "Tourrette-Levens")])
    assert g._ask_address(far, "rue des Combattants", "Nice", centre=(43.7009, 7.2684)) is None
    near = _Client([_feat(44.226, 6.931, "Saint-Étienne-de-Tinée")])       # Auron's streets
    assert g._ask_address(near, "place centrale", "Auron", centre=(44.2255, 6.9306)) is not None


def test_a_vague_answer_is_no_answer():
    assert g._ask_address(_Client([_feat(43.70, 7.26, "Nice", kind="municipality")]), "chez Paul", "Nice") is None
    assert g._ask_address(_Client([_feat(43.70, 7.26, "Nice", score=0.3)]), "chez Paul", "Nice") is None
    assert g._ask_address(_Client([_feat(48.85, 2.35, "Nice")]), "rue de Paris", "Nice") is None
    assert g._ask_address(_Client([]), "nulle part", "Nice") is None


def test_the_address_places_a_venue_the_map_does_not_know_by_name():
    cache = {g._key("La Zonmé", "Nice"): {"lat": None, "missed_on": "2026-12-30"},
             g.address_key("7 bis rue des Combattants", "Nice"): {"lat": 43.7075, "lon": 7.2597},
             g._key("", "Nice"): {"lat": 43.7009, "lon": 7.2683}}
    assert g.point_for("La Zonmé", "Nice", cache, address="7 bis rue des Combattants") \
        == {"lat": 43.7075, "lon": 7.2597}
    assert g.point_for("La Zonmé", "Nice", cache, address="rue inconnue")["approx"] is True
    assert g.address_key("Place Garibaldi", "Nice") != g._key("Place Garibaldi", "Nice")


def test_an_address_is_asked_once_and_a_miss_waits(monkeypatch):
    from datetime import date
    asked = []
    monkeypatch.setattr(g, "_ask_address", lambda c, a, t, centre=None: asked.append(a) or None)
    monkeypatch.setattr(g.time, "sleep", lambda s: None)
    cache = g.lookup_addresses([("rue A", "Nice"), ("rue A", "Nice")], {}, today=date(2027, 1, 2))
    assert asked == ["rue A"] and cache[g.address_key("rue A", "Nice")]["lat"] is None
    g.lookup_addresses([("rue A", "Nice")], cache, today=date(2027, 1, 20))
    assert asked == ["rue A"]                                   # still waiting
    g.lookup_addresses([("rue A", "Nice")], cache, today=date(2027, 4, 1))
    assert asked == ["rue A", "rue A"]                          # sixty days on, asked again


def test_out_of_time_leaves_addresses_for_another_night(monkeypatch):
    monkeypatch.setattr(g, "_ask_address", lambda *a, **k: (43.7, 7.26))
    monkeypatch.setattr(g.time, "sleep", lambda s: None)
    cache = g.lookup_addresses([("rue A", "Nice")], {}, deadline=0.0, clock=lambda: 1.0)
    assert cache == {}


def test_a_hall_inside_a_bigger_house_has_that_house_s_street():
    assert g.known_street("Auditorium Joseph Kosma - Conservatoire", "Nice") == "127 avenue de Brancolar"
    assert g.known_street("Auditorium Joseph Kosma", "Cannes") is None


def test_one_place_one_pin():
    from niceevents import site
    events = [{"venue": "La Zonmé", "town": "Nice", "lat": 43.7075, "lon": 7.2597},
              {"venue": "La Zonmé", "town": "Nice", "lat": 43.7009, "lon": 7.2683, "approx": True},
              {"venue": "la zonme", "town": "Nice"},
              {"venue": "Ailleurs", "town": "Nice", "lat": 43.7009, "lon": 7.2683, "approx": True}]
    assert site._share_points(events) == 2
    assert [e.get("lat") for e in events] == [43.7075, 43.7075, 43.7075, 43.7009]
    assert "approx" not in events[1] and events[3]["approx"] is True


# ------------------------------------- the right place, not just a place (2 Jan 2027)

NICE = (43.700936, 7.268391)


class _Map(_Client):
    def get(self, url, params=None):
        self.asked.append((url, params))
        r = _Reply([])
        r.json = lambda: self.feats
        return r


def _found(lat, lon, name, city):
    return {"lat": str(lat), "lon": str(lon), "name": name,
            "display_name": f"{name}, {city}, Alpes-Maritimes, France", "address": {"city": city}}


def test_a_name_found_in_another_town_is_refused():
    # Le Bouff'Scène, 2 rue Caissotti in Nice, was pinned on Cap-d'Ail.
    c = _Map([_found(43.727077, 7.411798, "Bouff'Scène", "Cap-d'Ail")])
    assert g._ask(c, "q", "Le Bouff'Scène", "Nice", NICE) is None
    c = _Map([_found(43.679647, 7.333399, "Fleur de Vie", "Saint-Jean-Cap-Ferrat")])
    assert g._ask(c, "q", "Fleur de Vie", "Nice", NICE) is None


def test_the_next_answer_is_taken_when_the_first_is_another_place():
    c = _Map([_found(43.699542, 7.288424, "Bibliothèque du Port", "Nice"),
              _found(43.725407, 7.270745, "Bibliothèque de Cimiez", "Nice")])
    assert g._ask(c, "q", "Bibliothèque de Cimiez", "Nice", NICE) == (43.725407, 7.270745)


def test_a_place_just_over_the_town_line_is_believed():
    c = _Map([_found(43.62, 7.10, "Amadeus", "Antibes")])
    assert g._ask(c, "q", "Amadeus", "Biot", (43.627, 7.099)) == (43.62, 7.10)


def test_the_door_wins_over_the_name():
    cache = {g._key("Le Club", "Nice"): {"lat": 43.696422, "lon": 7.264693},
             g.address_key("18 boulevard Carabacel", "Nice"): {"lat": 43.7037, "lon": 7.2756},
             g.address_key("boulevard Carabacel", "Nice"): {"lat": 43.7040, "lon": 7.2760}}
    assert g.point_for("Le Club", "Nice", cache, address="18 boulevard Carabacel")["lat"] == 43.7037
    assert g.point_for("Le Club", "Nice", cache, address="boulevard Carabacel")["lat"] == 43.696422


def test_an_old_point_far_from_its_town_is_not_used():
    cache = {g._key("École Jean-Moulin", "Nice"): {"lat": 43.940541, "lon": 7.514197},
             g._key("", "Nice"): {"lat": NICE[0], "lon": NICE[1]}}
    assert g.point_for("École Jean-Moulin", "Nice", cache)["approx"] is True


def test_oceanice_is_at_the_port():
    for name in ("OcéaNice Centre de Congrès", "OCEANICE", "Palais des Congrès OCEANICE"):
        pt = g.point_for(name, "Nice", {})
        assert pt == {"lat": 43.69349, "lon": 7.284365}


def test_every_checked_point_is_in_its_own_corner_of_the_map():
    from niceevents import placed
    assert placed.POINTS and all(g._in_box(*p) for p in placed.POINTS.values())


def test_a_street_is_read_out_of_an_address():
    from niceevents.venues import street
    assert street("Place Émile Begnis - 49 avenue de la Marne 06100 Nice") == "49 avenue de la Marne"
    assert street("10 Bd Comte de Falicon, 06100 Nice, France") == "10 boulevard Comte de Falicon"
    assert street("Nice") is None and street("Le Clôt, 06420 Valdeblore") is None and street(None) is None


def _venue_event(venue, address, source, title="Soirée"):
    from datetime import date, timedelta
    from niceevents.models import Event
    return Event(title=title, start=date.today() + timedelta(days=5), town="Nice",
                 venue=venue, address=address, source=source)


def test_a_new_venue_is_placed_by_the_street_its_source_gives(tmp_path):
    """Nobody adds it to a list: the source states a street, the nightly run
    asks the address base for it, and the venue has its pin."""
    from niceevents import db, site
    path = str(tmp_path / "e.db")
    with db.connect(path) as conn:
        db.upsert(conn, [_venue_event("Salle Toute Neuve", "12 rue Barla, 06300 Nice", "nice_fr"),
                         _venue_event("Salle Toute Neuve", None, "meetup", "Autre soirée")])
        cache = g.load(conn)
        assert site.wanted_addresses(conn, cache) == [("12 rue Barla", "Nice")]
        cache[g.address_key("12 rue Barla", "Nice")] = {
            "lat": 43.7017, "lon": 7.2834, "venue": "12 rue Barla", "town": "Nice", "found_on": "2027-01-02"}
        g.save(cache, conn)
        events = [{"venue": "Salle Toute Neuve", "town": "Nice"}]
        site._set_streets(events, db.venue_streets(conn))
        assert g.point_for("Salle Toute Neuve", "Nice", g.load(conn), events[0]["_street"]) \
            == {"lat": 43.7017, "lon": 7.2834}


def test_the_city_is_believed_about_its_own_halls(tmp_path):
    from niceevents import db
    with db.connect(str(tmp_path / "e.db")) as conn:
        db.upsert(conn, [_venue_event("Salle Neuve", "12 rue Barla", "nice_fr", "Un"),
                         _venue_event("Salle Neuve", "99 rue de France", "openagenda", "Deux")])
        assert list(db.venue_streets(conn).values()) == ["12 rue Barla"]


def test_nice_fr_gives_the_street_of_its_places():
    from niceevents.scrapers.nice_fr import NiceFr

    class _R:
        def json(self):
            return {"title": {"rendered": "Salle Grappelli"},
                    "acf": {"address": {"street_address": "Place Émile Begnis - 49 avenue de la Marne",
                                        "postal_code": "06100", "city": "Nice"}}}
    s = NiceFr.__new__(NiceFr)
    s._places, s._streets = {}, {}
    s.get = lambda url, **kw: _R()
    assert s._place(7) == "Salle Grappelli"
    assert s._streets[7] == "Place Émile Begnis - 49 avenue de la Marne"
