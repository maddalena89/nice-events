"""Descriptions read as one set, and are not cut mid-thought (30 Dec 2026).

Measured against the live feed before the change: of 1,982 descriptions, 462
trailed off in an ellipsis, 40 ended inside an open bracket (one of them
through a phone number), 90 carried a French entertainment licence number, and
329 were not descriptions at all but the source's own taxonomy — "Theatre",
"large market", "Competitive sport Ball sports" — repeating the category chip
directly above them.
"""
from niceevents.site import _note_full, _shorten, _is_label_only, _tidy_text


# ----------------------------------------------------- not a description
def test_a_bare_category_label_is_dropped():
    for label in ["Theatre", "Théâtre", "Exhibition", "large market", "small market",
                  "Concert Classical music", "Competitive sport Ball sports",
                  "Exhibition Visual/graphic arts", "Humour/One-(wo)man show",
                  "Fair or show", "Show Dance", "Theatre Puppet", "popular dance DJ",
                  "Torchlight procession", "Traditional festival Christmas"]:
        assert _note_full(label) == "", label


def test_a_real_description_made_of_similar_words_survives():
    # Every guard here matters: each of these is mostly label vocabulary and
    # still says something a reader wants.
    for text in ["Jazz in the old town with Laurent Crémadeils",
                 "Procession aux flambeaux dans le vieux village avec les enfants",
                 "Over 160 works by Surrealist Victor Brauner from a Monaco collection",
                 "Contemporary intervention in the baroque palace",
                 "Marché de Noël avec plus de 40 exposants sur la place centrale"]:
        assert _note_full(text) == text, text


def test_a_link_is_not_a_description():
    assert _note_full("http://salsa.faurax.fr/index.php/evt/20261231-29835") == ""
    assert _note_full("www.example.org/event") == ""
    # A sentence that merely contains a link keeps its sentence.
    assert "Réservation" in _note_full("Réservation sur https://example.org/billets")


def test_label_detection_leaves_long_prose_alone():
    prose = ("Une comédie à quiproquos dénonçant un système qui broie, sans jamais "
             "perdre de vue la légère angoisse qui donne au rire tout son prix")
    assert not _is_label_only(prose)


# --------------------------------------------------------- licence numbers
def test_entertainment_licence_numbers_are_stripped():
    for raw in ["Caramba Spectacles L-D-21-3776/3777 · et Horatio. Murmuration Level 2",
                "Decibels Productions LR-22-011929 & · et Jefe Productions. Ninho confirme",
                "La Française de Théâtre L-R-21 8291 · Voyez ce spectacle comme un déjeuner",
                "AGAPÈ Lic.PLATESV-D-2022-006578 /D-2022-006585 · . Avec On s’accroche"]:
        out = _note_full(raw)
        assert "PLATESV" not in out.upper(), out
        assert "L-D-21" not in out and "LR-22" not in out, out


def test_a_description_never_opens_on_punctuation():
    # Cutting the licence out of this one used to leave it starting on a full stop.
    out = _note_full("AGAPÈ Lic.PLATESV-D-2022-006578 · . Avec On s’accroche, Ana Godefroy")
    assert out and out[0] not in ".,;:·-–—"


# ------------------------------------------------------------ the cut itself
def test_a_sentence_that_fits_is_left_whole():
    s = "Un apéro milonga dominical organisé par l'association Two4Tango."
    assert _shorten(s) == s


def test_it_ends_on_a_sentence_when_there_is_one():
    long = ("Un besoin de tout changer. De se reconstruire. En 2021, Amy London quitte "
            "Nancy et sa Lorraine natale pour s'éloigner d'un divorce et d'une vie qui "
            "ne lui ressemblait plus du tout, vraiment plus du tout.")
    out = _shorten(long)
    assert out.endswith(".") and "…" not in out


def test_it_ends_on_a_clause_rather_than_trailing_off():
    long = ("Le musée des Beaux-Arts Jules Chéret célèbre pour son nouvel accrochage "
            "les fastes de la Belle Époque, période qui constitue un des cœurs de la "
            "collection et un moment clé de la ville")
    out = _shorten(long)
    assert not out.endswith("…"), out
    assert len(out) <= 150


def test_a_cut_never_leaves_a_bracket_open():
    long = ("Renseignements auprès des seniors, à l'OMNS (04 89 04 65 03) ou au service "
            "seniors (04 97 13 54 91 ou 04 89 98 10 00 selon votre secteur de résidence)")
    out = _shorten(long)
    assert out.count("(") == out.count(")"), out


def test_an_unavoidable_cut_is_marked_once_and_cleanly():
    long = "A" + " beklagenswerterweise" * 12   # no sentence or clause boundary at all
    out = _shorten(long)
    assert out.endswith("…") and not out.endswith("...")


def test_a_cut_does_not_dangle_an_initial():
    long = ("Monument musical porté par solistes, chœur et orchestre, la Neuvième de "
            "Beethoven célèbre la fraternité dans un final grandiose dirigé par Lionel")
    out = _shorten(long)
    assert not out.rstrip("…").endswith(" L"), out


# ------------------------------------------------------- one ellipsis, not two
def test_there_is_only_one_ellipsis_character_on_the_site():
    # NFKC expands "…" to three dots, so a source that truncated its own text
    # used to render "precious..." beside our own "première…".
    assert _tidy_text("gathered rare, astonishing or precious…") .endswith("…")
    assert "..." not in _tidy_text("gathered rare, astonishing or precious...")
