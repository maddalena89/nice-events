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


# ---------------------------------------- the long text, and what it may decide

EXPO = ("L'exposition présente une sélection de photographies de Xiao Zhuang et Ueda Shōji, deux "
        "figures majeures de la photographie asiatique.\nUeda compose avec humour de petites "
        "mises en scène dans les dunes ; une chorégraphie de silhouettes. La mise en scène de "
        "l'accrochage suit le fil des années.")
COMEDIAN = (".Yann GuillarmeLibre !Un spectacle de Yann Guillarme & KazaMise en scène : KazaDurée : "
            "1h15Libre : Adjectif. Libre d'agir par soi-même, quitte à faire du reggae en étant blanc "
            "et chanter Babylon veut nous censurer. Libre tant qu'on peut rire, déconner, aimer.")
PAPER_THEATRE = ("Pomelo est un éléphant rose de la taille d'un radis.\nHéros bien connu de tous les "
                 "enfants, Pomelo sort de ses albums jeunesse pour se raconter dans ce spectacle "
                 "inspiré du Kamishibaï, théâtre de papier japonais. Les illustrations défilent, "
                 "tandis que chaque question est déployée par deux musiciens jardiniers au son du ukulélé.")
HITS = ("Il y a des morceaux qui n'ont jamais quitté les dancefloors : ils s'invitent près de chez vous "
        "pour une tournée événement. Les tubes qui font encore lever toutes les salles du monde "
        "prennent la scène : What Is Love de Haddaway et bien d'autres refrains que tout le monde "
        "chante par cœur.")
PLAY_ABOUT_A_SINGER = (
    "Il y a des rencontres qui changent une vie. Pour Zoon, ce fut Jacques Higelin.\n"
    "Il a quinze ans, il vit dans un petit bled paumé ; nous sommes en 1976, et Zoon découvre "
    "Higelin. Dès la première écoute, c'est un choc, une déflagration. Jusque-là, personne ne lui "
    "avait dit qu'on pouvait vivre comme ça, aimer comme ça, rêver comme ça, partir sur les routes "
    "avec sa bande et ne plus jamais regarder en arrière, quoi qu'en disent les voisins du village.\n"
    "Alors il quitte tout et assiste à plus de 300 concerts du grand Jacques.\n"
    "Comédien inclassable, Zoon raconte ses péripéties dans le sillage du chanteur et brosse le "
    "portrait d'une génération.\nUne épopée punk-rock vivifiante.")


def test_an_exhibition_is_not_made_a_show_by_its_long_text():
    assert _category("Xiao Zhuang – Ueda Shōji. Deux maîtres de la photographie moderne en Asie", "",
                     "Musée départemental des arts asiatiques", "", EXPO) == "expo"


def test_a_comedian_who_jokes_about_reggae_is_still_on_stage():
    # The feed welds "KazaMise en scène": parted before the words are counted.
    assert _category("Yann Guillarme - Libre ! - Tournée", "", "THEATRE LINO VENTURA", "", COMEDIAN,
                     ticketed=True) == "scene"


def test_a_picture_book_is_not_a_record():
    assert _category("POMELO SE DEMANDE", "", "Salle Juliette Gréco", "", PAPER_THEATRE) == "scene"


def test_an_evening_of_hits_is_a_concert():
    assert _category("Forever 90'S - Tournée", "", "Palais Nikaïa", "", HITS, ticketed=True) == "concert"


def test_a_play_about_a_singer_is_not_filed_as_his_concert_or_as_a_meetup():
    # Neither kind leads in the whole text (an actor tells a story; the story
    # is full of concerts), and the opening's "rencontres" is not a meetup at
    # a box office. "Other" is the tab that is not wrong.
    assert _category("ET SI JE N'AVAIS JAMAIS RENCONTRE JACQUES HIGELIN", "", "Espace Jacques Prévert",
                     "", PLAY_ABOUT_A_SINGER, ticketed=True) == "autre"


def test_a_title_is_believed_at_a_box_office_and_a_blurb_is_not():
    # "Rencontré" after an auxiliary is the verb, not a meetup.
    assert classify("ET SI JE N'AVAIS JAMAIS RENCONTRE JACQUES HIGELIN") == "autre"
    assert classify("Rencontre avec l'auteur") == "social"
    # A box office does sell a carnival and a talk: the title says so.
    assert _category("Carnaval des enfants", "", "Salle des fêtes", "", "Le Lions invite les enfants à "
                     "célébrer le Carnaval dans une ambiance festive et colorée.", ticketed=True) == "marche"
    # …but an orchestra that "fête ses 70 ans" in its blurb is not a fête.
    assert _category("La Musique de Hans Zimmer - Lords of The Sound - Tournée", "", "La Palestre", "",
                     "Hans Zimmer fête ses 70 ans : célébrez avec nous la musique d'un génie ! L'orchestre "
                     "Lords of the Sound et son chœur donnent un concert symphonique.", ticketed=True) == "concert"
