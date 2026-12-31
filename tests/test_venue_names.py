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


# ---- 31 December 2026: the audit ----

def test_a_street_run_on_behind_a_building_is_lifted_out():
    from niceevents import venues
    # Ten listings read "Auditorium Joseph Raybaud Place de la République".
    for raw, name, street in [
        ("Auditorium Joseph Raybaud Place de la République", "Auditorium Joseph Raybaud", "place de la République"),
        ("Villa Kérylos Impasse Gustave Eiffel", "Villa Kérylos", "impasse Gustave Eiffel"),
        ("Espace Namouna Promenade des Arts", "Espace Namouna", "promenade des Arts"),
        ("Hôtel Negresco Promenade des Anglais", "Hôtel Negresco", "promenade des Anglais"),
    ]:
        assert venues.clean(raw, "Nice") == (name, street), raw


def test_a_square_that_is_the_venue_stays_whole():
    from niceevents import venues
    # "Place" opens as many names as it ends: only a building in front of it
    # makes it an address.
    for raw in ("Place Masséna", "Promenade du Paillon", "Cours Saleya", "Théâtre de la Place",
                "Jardin Albert 1er et Place Masséna", "Bar Promenade des Arts"):
        assert venues.clean(raw, "Nice") == (raw, None), raw


def test_a_name_the_alias_table_knows_is_never_taken_apart():
    from niceevents import venues
    assert venues.clean("Palais des Expos Parvis de l'Europe", "Nice") == ("Palais des Expositions", None)
    # A mall whose own name has "Promenade" in it.
    mall = "Centre commercial Shopping Promenade Riviera"
    assert venues.clean(mall, "Cagnes-sur-Mer") == (mall, None)


def test_a_postcode_or_a_seating_code_is_not_a_venue():
    from niceevents import venues
    assert venues.clean("06700", "Saint-Laurent-du-Var") == (None, None)
    assert venues.clean("CORSO_TRIBUNE", "Menton") == (None, None)
    rows = [{"venue": "06700", "town": "Saint-Laurent-du-Var"}, {"venue": "CORSO_TRIBUNE", "town": "Menton"},
            {"venue": "Le 109", "town": "Nice"}]
    venues.canonicalise(rows)
    assert "venue" not in rows[0] and "venue" not in rows[1]
    assert rows[2]["venue"] == "Le 109"          # digits in a real name are fine


# ------------------------------------------------ a place that is another town

def test_a_place_that_names_a_town_elsewhere():
    from niceevents.models import names_a_town_elsewhere as away
    assert away("Aix-en-Provence, France")
    assert away("Salle des fêtes, Marseille")
    assert away("Marseille")
    # A town in the 06 is named too, or nothing is named at all.
    assert not away("Alba, Nice")
    assert not away("Le Volume, 6 rue Défly")
    assert not away("") and not away(None)
    # A shop's name first or alone is a venue, not a town.
    assert not away("Gap") and not away("Milan, 12 rue de France")


def test_lycee_and_hopital_get_their_accents():
    assert clean("Lycee Massena", "Nice")[0] == "Lycée Massena"
    assert clean("Hopital Pasteur 2", "Nice")[0] == "Hôpital Pasteur 2"
