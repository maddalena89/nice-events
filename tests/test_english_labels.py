"""Recognising events from sources that publish in English (30 Dec 2026).

Explore Côte d'Azur publishes its taxonomy in English — "Exhibition Painting",
"Competitive sport Ski", "Show Singing/Song" — and it was being read by
classify(), whose patterns are French. The result was visibly inconsistent:
"Traditional festival" landed in markets & fêtes while "Traditional festival
Christmas" fell into the catch-all, and a singing show was filed as a market.
"""
from niceevents.models import category_from_type, classify


def test_the_labels_this_source_really_emits():
    cases = {
        "Exhibition": "expo", "Exhibition Painting": "expo",
        "Exhibition Visual/graphic arts": "expo", "Exhibition Photography": "expo",
        "One man Show / One woman show Comic": "scene", "Theatre": "scene",
        "Show": "scene", "Show Comic": "scene", "Theatre Puppet": "scene",
        "Show Dance": "danse", "popular dance": "danse",
        "Show Singing/Song": "concert", "Concert Jazz and blues": "concert",
        "Concert Classical music": "concert", "Concert Light music": "concert",
        "Competitive sport Ball sports": "sport", "Competitive sport Ski": "sport",
        "Ski": "sport", "Climbing sports": "sport", "Winter sports": "sport",
        "Water sports": "sport", "Pedestrian sports": "sport",
        "Competitive sport Snow surfing": "sport",
        "Traditional festival": "marche", "Traditional festival Christmas": "marche",
        "Carnival": "marche", "Fair or show": "marche",
        "Conference": "atelier",
        "initiation / discovery during an event": "visite",
    }
    for label, want in cases.items():
        assert category_from_type(label) == want, f"{label} -> {category_from_type(label)}"


def test_a_compound_label_is_read_by_its_second_word():
    # "Show" alone is a stage show; "Show Dance" is a dance night; "Show
    # Singing/Song" is a concert. The specific word has to win.
    assert category_from_type("Show") == "scene"
    assert category_from_type("Show Dance") == "danse"
    assert category_from_type("Show Singing/Song") == "concert"


def test_labels_that_say_nothing_are_left_to_the_title():
    # Mapping these would be a guess; classify() reads the title instead.
    for label in ["Festival", "Theme evenings DJ", "Flowers plants"]:
        assert category_from_type(label) is None, label


def test_french_labels_are_unchanged():
    assert category_from_type("Exposition") == "expo"
    assert category_from_type("Vide-grenier") == "brocante"
    assert category_from_type("Visite guidée") == "visite"
    assert category_from_type("Conférence") == "atelier"


def test_english_titles_reach_the_right_category():
    assert classify("Allianz Riviera Run") == "sport"
    assert classify("Nice - Villefranche Coastal Hike") == "sport"
    assert classify("Sailing Lessons") == "sport"
    assert classify("Ski Show and Night Skiing") == "sport"
    assert classify("Art Classes in Valdeblore") == "atelier"
    assert classify("Stand Up Comedy Club Cannes") == "scene"
    assert classify("Christmas Village in Nice") == "marche"
    assert classify("J.S. Bach - Sonates pour un et Deux Violons") == "concert"


def test_a_word_ending_in_bal_is_not_a_dance():
    # "bal\b" without a leading boundary matched the end of "global", and this
    # meetup was filed under Tango & dance.
    assert classify("🌎 (Online/Free) Free English Conversation Club with global people",
                    "Online event") != "danse"
    assert classify("Cymbal and percussion recital") != "danse"
    # A real bal is still a bal.
    assert classify("Grand bal du 14 juillet") == "danse"
    assert classify("Bal folk à Levens") == "danse"


def test_the_documented_sport_regressions_stay_fixed():
    assert classify("Weekend Table Reads Marathon (Sat through Sun)") != "sport"
    assert classify("Counselling Made Simple (6-Week Course)") == "atelier"
    assert classify("Fragments d'un Parcours") != "atelier"
