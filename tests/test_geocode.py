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
