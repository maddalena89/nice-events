"""One name per place, and the street address in a field of its own.

Every case here is a pair of strings that was live on the site on 30 Dec 2026:
the same hall written two or three ways by two or three sources, which split
its programme across as many entries in the Venues view and put its events on
the map under different pins.
"""
from niceevents import venues
from niceevents.venues import canonicalise, clean, key


def _ev(venue, town="Nice", **kw):
    d = {"title": "x", "venue": venue, "town": town, "start": "2027-01-10", "source": "x"}
    d.update(kw)
    return d


def test_an_address_glued_to_the_name_is_lifted_out():
    name, address = clean("Musée Matisse 164 avenue des Arènes de Cimiez", "Nice")
    assert name == "Musée Matisse"
    assert address == "164 avenue des Arènes de Cimiez"


def test_a_venue_that_is_only_an_address_keeps_it_as_its_name():
    name, address = clean("8 Rue Spitalieri", "Nice")
    assert name == "8 rue Spitalieri"
    assert address is None


def test_a_shouted_name_is_brought_down_and_keeps_its_apostrophe():
    name, _ = clean("L'ALPHABET", "Nice")
    assert name == "L'Alphabet"


def test_the_town_the_row_already_states_is_dropped():
    assert clean("Espace Miramar, Cannes", "Cannes")[0] == "Espace Miramar"
    assert clean("PALAIS NIKAIA - NICE", "Nice")[0] == "Palais Nikaia"


def test_a_town_that_is_part_of_the_name_stays():
    assert clean("Conservatoire de Nice", "Nice")[0] == "Conservatoire de Nice"


def test_a_theatre_written_back_to_front_is_turned_round():
    assert clean("Lino Ventura (Théâtre)", "Nice")[0] == "Théâtre Lino Ventura"


def test_several_places_in_one_field_are_left_whole():
    raw = "Place Masséna, Quai des États-Unis, Promenade du Paillon, Square Leclerc"
    name, address = clean(raw, "Nice")
    assert address is None
    assert "Square Leclerc" in name


def test_a_name_repeated_twice_is_said_once():
    assert clean("Place centrale Place centrale", "Valberg")[0].lower() == "place centrale"


def test_the_key_ignores_accents_articles_case_and_spacing():
    assert key("Le Théâtre de la Cité") == key("THEATRE DE LA CITE")
    assert key("Bobar Comedy Club") == key("bobar comedyclub")


def test_two_spellings_of_one_hall_end_up_with_one_name():
    events = [_ev("Théâtre de la Cité"), _ev("Théâtre de la Cité"), _ev("THEATRE DE LA CITE"),
              _ev("théatre de la cité")]
    canonicalise(events)
    assert {e["venue"] for e in events} == {"Théâtre de la Cité"}


def test_the_typed_spelling_beats_the_shouted_one_even_when_outnumbered():
    events = [_ev("PALAIS NIKAIA"), _ev("PALAIS NIKAIA"), _ev("PALAIS NIKAIA"), _ev("Palais Nikaïa")]
    canonicalise(events)
    assert {e["venue"] for e in events} == {"Palais Nikaïa"}


def test_the_same_name_in_two_towns_stays_two_places():
    events = [_ev("Salle des Fêtes", town="Levens"), _ev("SALLE DES FETES", town="Tourrette-Levens")]
    canonicalise(events)
    assert events[0]["town"] != events[1]["town"]
    assert events[0]["venue"] == "Salle des Fêtes"
    # Never renamed after the other town's spelling, only tidied on its own.
    assert events[1]["venue"].lower().startswith("salle des f")


def test_the_original_string_is_kept_for_the_map_lookup():
    events = [_ev("Musée Matisse 164 avenue des Arènes de Cimiez")]
    canonicalise(events)
    assert events[0]["venue"] == "Musée Matisse"
    assert events[0]["address"] == "164 avenue des Arènes de Cimiez"
    assert events[0]["_venue_raw"] == "Musée Matisse 164 avenue des Arènes de Cimiez"


def test_one_letter_apart_is_one_place_but_a_room_number_is_not():
    assert venues._one_letter_apart("lafourmiliere", "lafourmilliere")
    assert not venues._one_letter_apart("studiosalle1", "studiosalle12")
    assert not venues._one_letter_apart("studioa", "studiob")


def test_no_venue_is_left_alone():
    events = [_ev(None), _ev("")]
    assert canonicalise(events) == 0
    assert "address" not in events[0]
