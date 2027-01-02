"""The ten words the page is filtered by (doing.py)."""
import re
from pathlib import Path

import pytest

from niceevents.doing import WORDS, doing

PAGE = (Path(__file__).parent.parent / "templates" / "index.html.jinja").read_text()


def test_maddalenas_ten_in_her_order():
    assert list(WORDS.values()) == ["Dance", "Move", "Learn", "Meet", "Brocante", "Celebrate",
                                    "Listen", "Watch", "Geek", "All night long"]


@pytest.mark.parametrize("title,category,extra,words", [
    # The verb is about you.
    ("Milonga Camélia", "danse", {}, ["dance"]),
    ("Carmen - Ballet Julien Lestel", "scene", {"tags": ["scene", "danse"]}, ["watch"]),
    ("Legado de Nexus - soirée Flamenco", "danse", {"venue": "Théâtre Lino Ventura"}, ["watch"]),
    ("Match Ligue 1 - OGC Nice / OM", "sport", {}, ["watch"]),
    ("Marathon des Alpes-Maritimes Nice-Cannes", "sport", {}, ["move"]),
    ("Cours de Danse Afro - Gare Croisette", "danse", {"tags": ["danse", "atelier"]}, ["dance", "learn"]),
    # The old "Brocantes & fêtes" box comes apart.
    ("Vide-grenier Nice centre", "marche", {}, ["brocante"]),
    ("Brocante du cours Saleya", "marche", {"tags": ["marche", "atelier"]}, ["brocante"]),
    ("Carnaval de Nice - Batailles de Fleurs", "marche", {}, ["celebrate"]),
    ("Le cabinet du docteur Caligari", "marche", {"venue": "Cinémathèque de Nice"}, ["watch"]),
    # So does "Tech & AI": machines on one side, people on the other.
    ("The Future of AI", "business", {}, ["geek"]),
    ("Les Cafés Business Nice - Sundesk", "business", {}, ["meet"]),
    ("Apéro de l'IA", "business", {"tags": ["business", "social"]}, ["meet", "geek"]),
    ("Afterwork - Franz Schubert Octuor D.803", "concert", {"tags": ["concert", "business"]}, ["listen"]),
    # And "Clubs & other".
    ("Crossover Club", "autre", {"venue": "Frigo 16"}, ["night"]),
    ("Blow-Up", "autre", {"venue": "Cinémathèque de Nice"}, ["watch"]),
    ("Formation : Droit social monégasque", "autre", {}, ["learn"]),
    ("Jeux en bois", "autre", {"venue": "Bibliothèque Louis Nucéra"}, ["geek"]),
    ("Nice Orange Pub Crawl - 5 Shots", "autre", {"time": "22:00"}, ["meet", "night"]),
    # A live gig at eight is not a night out till dawn; a milonga at half nine is.
    ("Joe Yorke", "concert", {"venue": "Frigo 16", "time": "20:00"}, ["listen"]),
    ("Milonga Le Bandonéon", "danse", {"time": "21:30"}, ["dance", "night"]),
    ("Réveillon à la Morgue", "scene", {"time": "21:00"}, ["watch"]),
    ("Milonga Cinema Tango", "danse", {}, ["dance"]),
])
def test_words(title, category, extra, words):
    assert doing(title, category=category, **extra) == words


@pytest.mark.parametrize("title", ["Don du sang - Lycée Masséna, Nice",
                                   "Don du sang - Préfecture, Salle des Conférences"])
def test_a_blood_donation_is_none_of_the_ten(title):
    assert doing(title, category="autre") == []


def test_nothing_at_all_is_not_a_crash():
    assert doing(None) == []


def test_the_page_filters_on_the_words_and_keeps_the_categories_for_labels():
    assert "tagsOf(e).some(t => active" not in PAGE and "tagsOf(e).some(t=>active" not in PAGE
    assert PAGE.count("CATNAME[e.category]") >= 3
    # Twelve cells: "All the events" takes two, so neither grid has a ragged row.
    assert len(WORDS) + 2 == 12 and re.search(r"#cat-all\{grid-column:span 2\}", PAGE)
