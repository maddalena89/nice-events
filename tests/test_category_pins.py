"""Where things are filed: the rules added on 26 December, and the hand-read list."""
import pytest

from niceevents.landing import CAT_SLUG
from niceevents.models import DISPLAY_CATEGORIES, category_from_type, classify, extra_categories
from niceevents.overrides import CHECKED, VALID, apply_override
from niceevents.scrapers.openagenda import _category


@pytest.mark.parametrize("text,cat", [
    ("Les plus Belles Musiques de Film", "concert"),
    ("Stand Up Comedy Club Cannes", "scene"),
    ("Vivaldi à la bougie", "concert"),
    ("Cercle de Connexion Palais des Expositions de Nice", "autre"),
    ("Exposition Chagall", "expo"),
    ("AI for DevOps: Production Operations", "business"),
    ("Holiday On Ice - Cinema of Dreams", "scene"),
    ("Féerie de Noël", "marche"),
    ("Concert de Noël", "concert"),
    ("Coupe d'Europe de Snowboard", "sport"),
])
def test_where_things_go(text, cat):
    assert classify(text) == cat


def test_films_have_no_category_of_their_own():
    # Maddalena, 30 Dec 2026, asked whether films should get one: "Keep 12 boxes".
    # A screening stays where it was before, mostly under "Clubs & other".
    assert "cinema" not in DISPLAY_CATEGORIES and "cinema" not in CAT_SLUG and "cinema" not in VALID
    assert len(DISPLAY_CATEGORIES) + 1 == 12
    assert category_from_type("Projection") == "autre"
    assert classify("Projection du film Lola") == "autre"
    assert classify("Les Misérables Cinémathèque de Nice") == "autre"


def test_christmas_does_not_put_a_concert_under_fetes():
    assert extra_categories("Concert de Noël", "concert") == []


def test_pins():
    assert CHECKED and all(c in VALID for _, cats in CHECKED for c in cats)
    e = {"title": "Laurent Barat - Etat des Lieux", "town": "Nice", "category": "autre"}
    apply_override(e)
    assert e["category"] == "scene"
    ok = {"title": "Burlesque Folies", "town": "Nice", "category": "danse"}
    apply_override(ok)
    assert ok["category"] == "danse"             # already one of the two it may be


@pytest.mark.parametrize("title,kw,venue,desc,cat", [
    # A rapper at a theatre is a concert: the place after "@" is not the title,
    # and a theatre's name does not outvote a blurb that says "concert".
    ("Jeanjass @ Théâtre Lino Ventura", "rap", "Théâtre Lino Ventura", "Jeanjass en concert + première partie", "concert"),
    ("ZZ TOP", "", "Théatre de Verdure", "Le trio texan en concert", "concert"),
    # The theatre still decides when the blurb is only noise.
    ("Intelligence Superficielle", "", "Théâtre l'Alphabet", "À l'heure de l'intelligence artificielle", "scene"),
    ("Quelques fantômes plus tard", "", "Le Lavoir Théâtre", "", "scene"),
    # And the title still comes before everything else.
    ("Concert de Noël", "", "Théâtre de Grasse", "Une pièce de théâtre", "concert"),
    ("Don du sang", "collecte de sang EFS", "Salle des Fêtes", "", "autre"),
])
def test_a_theatre_does_not_make_a_concert_a_play(title, kw, venue, desc, cat):
    assert _category(title, kw, venue, desc) == cat
