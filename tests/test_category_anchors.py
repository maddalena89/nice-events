"""Word fragments must not decide a category.

Every case here was live on the site on 30 December 2026. They are all the same
fault as the "global" -> "bal" bug: a stem written without word boundaries,
matching the middle or the tail of a word that has nothing to do with the
category. One test per fragment, so they cannot come back quietly.
"""
from niceevents.models import classify, extra_categories


def test_practical_is_not_a_dance():
    assert classify("The Autism Survival Guide - A Practical Approach") != "danse"
    assert classify("Practical French for Beginners") != "danse"
    # the real word still works
    assert classify("Practica de tango, tous niveaux") == "danse"


def test_ndance_endings_are_not_dances():
    for title in ("Aux Frontières de la Transcendance de Zatanna",
                  "Reset Prospérité : Débloquez votre rapport à l'abondance",
                  "Correspondance : lettres de guerre"):
        assert classify(title) != "danse", title


def test_real_dance_words_survive_the_lookbehind():
    for title in ("Flashdance, la comédie musicale", "Dancefloor open air",
                  "Breakdance battle", "Dance class for beginners"):
        assert classify(title) == "danse", title


def test_technology_is_not_nightlife():
    # Nightlife and the catch-all are the same key ("autre"), so asking classify()
    # cannot tell them apart. Test the nightlife pattern itself.
    from niceevents.models import _COMPILED_RULES
    nightlife = next(rx for rx, cat, _ in _COMPILED_RULES if "clubbing" in rx.pattern)
    assert not nightlife.search("digital support technology help")
    assert not nightlife.search("atelier technologie pour seniors")
    assert nightlife.search("techno all night long")          # the real one


def test_operation_is_not_an_opera():
    assert classify("Opération nettoyage de printemps") != "scene"
    assert classify("Coopération transfrontalière : rencontre") != "scene"
    assert classify("Opera buffa : La Cenerentola") == "scene"
    assert classify("Operas of the French Riviera") == "scene"


def test_salle_des_fetes_is_a_room_not_a_festival():
    # venue is the third argument classify() folds in
    assert classify("Don du sang", "Salle des Fêtes") != "marche"
    assert classify("Fête de la Saint-Jean", "Place du village") == "marche"


def test_boxes_are_not_boxing():
    assert classify("Mystery boxes : vente surprise") != "sport"
    assert classify("Gala de boxe anglaise") == "sport"


def test_summit_alone_is_a_mountain():
    for title in ("Chefs at the Summit, 15th Edition",
                  "Valentine's Day at the Summit",
                  "The RFM Summit Tour"):
        assert classify(title) != "business", title


def test_ai_acronym_is_case_sensitive():
    # genuine, and always written in capitals
    assert classify("The Future of AI") == "business"
    assert classify("Apéro de l'IA") == "business"
    assert classify("AI Meets Quantum") == "business"
    # the French elision and the Italian preposition are not artificial intelligence
    assert classify("Ce que j'ai vu à Nice : projection") != "business"
    assert classify("Art Dating per single ai tempi moderni") != "business"


def test_anchors_hold_in_the_secondary_tags_too():
    # extra_categories runs the same rule list, so it needs the same guarantees
    assert "danse" not in extra_categories("A Practical Approach", "atelier")
    assert "business" not in extra_categories("Ce que j'ai vu", "social")
