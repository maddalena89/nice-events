"""Which place an event is at, decided once at build time.

The page used to work this out in JavaScript and the app was about to work it
out a third time in Swift. Measured on the feed of 30 Dec 2026, the JavaScript
copy folded one group out of 428 that `canonicalise()` had not already folded —
so these tests guard the two things that do earn their keep: the not-a-place
filter, and one key per place per town.
"""
from niceevents import venues


def _ev(venue, town="Nice", start="2027-01-10", **kw):
    d = {"title": "x", "venue": venue, "town": town, "start": start, "source": "x"}
    d.update(kw)
    return d


def test_an_address_in_the_venue_field_gets_no_venue_page():
    # Five listings arrived as "8 rue Spitalieri" and the site offered it as a
    # place to browse, and as "Also at 8 rue Spitalieri" under an event.
    evs = [_ev("8 rue Spitalieri"), _ev("2 rue La Bruyère"),
           _ev("50 boulevard du Maréchal Leclerc"), _ev("06700")]
    assert venues.index(evs, "2026-12-30") == []
    assert all("venueKey" not in e for e in evs)


def test_a_bus_stop_on_the_mobile_library_round_is_not_a_venue():
    evs = [_ev("Arrêt de bus « Lycée Massena »"), _ev("Arrêts mobiles - Ventabrun")]
    assert venues.index(evs, "2026-12-30") == []


def test_an_online_listing_gets_no_venue_page():
    # Without this the panel under a card reads "Also at Online event that day"
    # with 212 listings behind it, which is what the live site did.
    evs = [_ev("Online event", online=True), _ev("Online event", online=True)]
    assert venues.index(evs, "2026-12-30") == []


def test_the_towns_own_name_is_not_a_venue():
    assert venues.index([_ev("Nice"), _ev("Vence", town="Vence")], "2026-12-30") == []
    # ...but a real place that merely contains a town name is.
    out = venues.index([_ev("Théâtre de Nice")], "2026-12-30")
    assert [v["name"] for v in out] == ["Théâtre de Nice"]


def test_a_sources_own_banner_is_not_a_venue():
    assert venues.index([_ev("Agenda Tango"), _ev("iloveNice")], "2026-12-30") == []


def test_four_spellings_of_one_hall_are_one_place():
    evs = [_ev("Palais Nikaïa"), _ev("Le Palais Nikaia"),
           _ev("PALAIS NIKAIA"), _ev("palais nikaia")]
    out = venues.index(evs, "2026-12-30")
    assert len(out) == 1
    assert len({e["venueKey"] for e in evs}) == 1
    # The spelling most listings use wins; here all four are different, so the
    # tie goes to the shortest, and it is shown with a capital.
    assert out[0]["name"][0].isupper()


def test_the_same_name_in_two_towns_is_two_places():
    evs = [_ev("Médiathèque", town="Antibes"), _ev("Médiathèque", town="Vence")]
    out = venues.index(evs, "2026-12-30")
    assert len(out) == 2
    assert {v["town"] for v in out} == {"Antibes", "Vence"}
    assert evs[0]["venueKey"] != evs[1]["venueKey"]


def test_a_comma_clause_names_the_same_building():
    # Two rooms of the Archives municipales, which arrive as separate strings.
    evs = [_ev("Archives municipales de Cannes, Villa Montrose", town="Cannes"),
           _ev("Archives municipales de Cannes, espace Calmette", town="Cannes")]
    out = venues.index(evs, "2026-12-30")
    assert len(out) == 1
    assert out[0]["name"] == "Archives municipales de Cannes"


def test_a_dash_clause_does_not_join_two_halls():
    # The opposite case: these are genuinely separate rooms with their own
    # programmes, and joining them would hide one behind the other.
    evs = [_ev("Théâtre National de Nice - La Cuisine"),
           _ev("Théâtre National de Nice - Les Franciscains")]
    assert len(venues.index(evs, "2026-12-30")) == 2


def test_an_event_that_has_already_finished_is_not_indexed():
    evs = [_ev("Théâtre Francis-Gag", start="2026-01-01")]
    assert venues.index(evs, "2026-12-30") == []
    # A run still going today is, though: it ends in the future.
    evs = [_ev("Théâtre Francis-Gag", start="2026-01-01", end="2027-03-01")]
    assert len(venues.index(evs, "2026-12-30")) == 1


def test_filed_under_its_own_name_not_under_the_article():
    out = venues.index([_ev("La Zonmé"), _ev("Le Dix-Huit")], "2026-12-30")
    assert [v["sort"] for v in out] == ["dix-huit", "zonme"]


def test_an_empty_feed_is_no_venues_rather_than_an_error():
    assert venues.index([], "2026-12-30") == []
