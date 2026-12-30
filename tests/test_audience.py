"""Who an event is for, kept apart from what kind of event it is.

The first version of the family rule matched the bare word "famille" and
labelled half the stand-up bill in Nice as a family outing. Every false
positive below is a real listing from 30 Dec 2026 that it got wrong.
"""
from niceevents.audience import AUDIENCES, audiences


def fam(title, note="", source="nice_fr"):
    return "family" in audiences(title, note, source)


# ------------------------------------------------------------------ family
def test_a_stated_starting_age_makes_it_family():
    assert fam("Pierre et le Loup", "Familial. Dès 5 ans.")
    assert fam("À la découverte des cuivres", "Avec le Brass Band. À partir de 6 ans.")
    assert fam("Théâtre à la carte", "Perfect for the whole family (ages 8 and up).")


def test_months_are_always_young():
    assert fam("Éveil musical", "Dès 18 mois.")


def test_an_age_too_old_for_children_takes_the_label_away():
    assert not fam("Thriller en famille", "À partir de 14 ans.")
    assert not fam("Soirée en famille", "Interdit aux moins de 16 ans.")


def test_the_organisers_own_family_words():
    assert fam("Così fan tutte en famille")
    assert fam("Goûter sur scène", "Un spectacle pour toute la famille.")
    assert fam("À vos jeux !", "Il y en a pour tous les goûts. Public familial.")
    assert fam("Je suis trop vert", "Nommé au Molière Jeune public 2026.")
    assert fam("Histoires pour les tout-petits")
    assert fam("Bouger, écouter, ressentir !", "Atelier parent-enfant.")
    assert fam("Museum Vacations: Tours and Workshops for Kids", source="explore_nca")
    assert fam("Children’s Play “The Scepter of the Elements”", source="explore_nca")


def test_a_comedian_talking_about_their_family_is_not_a_family_show():
    assert not fam("Mayel El Hajaoui", "Il explore avec humour la famille, les relations.")
    assert not fam("Guillaume Guisset", "Born in Neuilly into a large family, Guillaume survived.")
    assert not fam("Toute la famille que j'aime", "Une comédie piquante avec Michel Boujenah.")
    assert not fam("Nathalie Boitel", "En couple, en famille ou au travail, chacun se reconnaît.")
    assert not fam("Ilyes Djadel - Déjà", "Djadel Family Entertainment.")


def test_a_subject_is_not_an_audience():
    assert not fam("Les violences intra familiales", "Comment mieux repérer et intervenir.")
    assert not fam("Exposition Photo de famille", "L'histoire de la photographie.")
    assert not fam("Atelier archives", "Comment gérer ses archives familiales ?")
    assert not fam("L’impact du sucre", "Les conséquences chez le tout-petit.")
    assert not fam("The Artist’s Way", "Play isn’t just for children.", source="meetup")


def test_a_birthday_is_not_a_starting_age():
    # "dès 10 ans" needs its accent: this is the company turning ten.
    assert not fam("Gala", "À l'occasion des 10 ans de la compagnie.")


def test_a_march_named_after_a_puppet_is_not_a_puppet_show():
    assert not fam("Concert du Nouvel An", "Gounod, Marche funèbre des marionnettes.")
    assert fam("Louve Y es-tu ?", "Théâtre et marionnettes par Angélique Marçais.")


# ----------------------------------------------------------------- english
def eng(title, note="", source="meetup"):
    return "english" in audiences(title, note, source)


def test_saying_so_is_enough_from_any_source():
    assert eng("Thursday Evening Yoga", "Taught in English, but everyone is welcome.", "nice_fr")
    assert eng("English Comedy", "", "openagenda")
    assert eng("Visite du Vieux-Nice", "Visite guidée en anglais.", "nice_fr")


def test_an_organisers_listing_written_in_english_is_in_english():
    assert eng("Coffee Morning", "Why not come and join us for a relaxing morning coffee with "
               "friends, everyone is welcome and you will meet new people.")


def test_a_french_listing_from_the_same_source_is_not():
    assert not eng("Apéro de l'IA", "Le jeudi en fin d'après-midi c'est l'occasion de se "
                   "retrouver entre passionnés pour une soirée ouverte à tous.")


def test_the_tourist_offices_translation_proves_nothing():
    assert not eng("Village Fête", "Join us for the annual fête with music and food for all "
                   "the people of the village, everyone is welcome.", "explore_nca")


def test_nor_does_this_sites_own_english():
    assert not eng("80th Anniversary of the Museum", "80 years of the collection, from olive "
                   "heritage to modern art, with new rooms open for all the people.", "seed")


# ---------------------------------------------------------------- beginner
def beg(title, note="", source="nice_fr"):
    return "beginner" in audiences(title, note, source)


def test_beginner_wording():
    assert beg("Initiation à la samba")
    assert beg("Cercle de jeux : Scrabble", "Débutant ou expert, amateurs de mots.")
    assert beg("Milonga Las Flores", "16h00-17h15 cours (tous niveaux), puis milonga.")
    assert beg("Spanish for total beginners", source="meetup")
    assert beg("Maracatu", "Le groupe t'offre un cours d'essai gratuit.", "meetup")


def test_an_advanced_class_is_not_for_beginners():
    assert not beg("Advanced tango technique", "For dancers past the beginner stage.")
    assert not beg("Stage de salsa niveau confirmé", "Initiation non comprise.")


def test_open_to_everyone_is_not_the_same_as_no_experience_needed():
    assert not beg("Les variations Goldberg", "Pour rendre cette œuvre majeure accessible à tous.")


def test_the_tourist_offices_type_label_is_not_a_promise():
    assert not beg("Guided Tour of the Bois Noir Forest", "initiation / discovery during an event",
                   "explore_nca")


def test_the_three_are_independent_and_come_in_display_order():
    got = audiences("Atelier naturaliste", "Atelier d’initiation à l’inventaire naturaliste "
                    "en famille. À partir de 7 ans.", "nice_fr")
    assert got == ["family", "beginner"]
    assert list(AUDIENCES) == ["family", "english", "beginner"]


def test_nothing_to_go_on_means_no_label():
    assert audiences("Concert", None, None) == []
    assert audiences(None, None, None) == []
