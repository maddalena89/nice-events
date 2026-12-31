"""The descriptions, as a reader meets them in the list.

These are all real strings from the feed, kept verbatim.
"""
from niceevents.lead import echoes_title, says_nothing, tidy


# --- the ones that say nothing a reader could use -------------------------

def test_a_bare_category_label_is_dropped():
    # The chip on the same row already says "Exhibitions & shows".
    assert tidy("Exhibition Poetry", "Ladislas Kijno : La poésie de la matière") == ""
    assert tidy("Conference Various arts", "UVIA conferences") == ""
    assert tidy("Competitive sport Equestrian sports", "Horseracing Winter Meeting") == ""


def test_a_bare_town_name_is_dropped():
    # The town is its own column.
    assert tidy("Grasse", "Exposition Grasse / Fragments d'un héritage") == ""


def test_a_line_that_only_repeats_the_title_is_dropped():
    assert tidy("Club de lecture", "Club de lecture") == ""
    assert tidy("Marché de Noël · medium-sized market", "Marché de Noël") == ""


def test_a_short_line_with_no_verb_is_still_kept_when_it_says_something():
    """The test is for keywords, not for grammar.

    "Entre virtuosité fulgurante et puissance symphonique" has no verb and is a
    perfectly good line; a credit list has no verb either and is real
    information. Only a run of bare nouns goes.
    """
    for keep in ("Entre virtuosité fulgurante et puissance symphonique",
                 "Commissariat : François Cheval, Yasmine Chemali",
                 "Interprétation d'œuvres d'orgue et de transcriptions orchestrales"):
        assert tidy(keep, "Un titre") == keep


# --- the keyword dump in front of the real sentence -----------------------

def test_the_dump_before_the_sentence_goes_and_the_sentence_stays():
    assert tidy("Capitaine Fracasse & Co · 93% des personnes interrogées avouent "
                "avoir au moins un TOC", "Toc Toc") \
        == "93% des personnes interrogées avouent avoir au moins un TOC"
    assert tidy("Visite guidée · Découvrez les œuvres de l'artiste Virginie Broquet",
                "Virginie Broquet") == "Découvrez les œuvres de l'artiste Virginie Broquet"


def test_the_same_thing_said_twice_is_said_once():
    got = tidy("don du sang collecte de sang EFS · Collecte de don du sang de "
               "l'Établissement français du sang (EFS)", "Don du sang")
    assert got == "Collecte de don du sang de l'Établissement français du sang (EFS)"


def test_a_short_clause_is_not_dropped_against_a_longer_one_on_one_word():
    """Three content words minimum before the near-subset rule may fire.

    "Concert de jazz" under a longer line about the trio is the word the
    reader wanted; dropping it on the strength of "jazz" in common was the
    first version's mistake.
    """
    got = tidy("Concert de jazz · Soirée avec le trio de Marseille", "Jazz")
    assert got.startswith("Concert de jazz")


# --- what the site itself appends -----------------------------------------

def test_our_own_clauses_are_never_dropped():
    """site.py adds "Also on 5 Jan", details.py adds "also 21:00". They are the
    only place a reader is told an event repeats."""
    assert tidy("Concert de jazz · Also on 5 Jan, 6 Jan", "Jazz") \
        == "Concert de jazz · Also on 5 Jan, 6 Jan"
    assert tidy("Exhibition Poetry · also 21:00", "Kijno") == "also 21:00"


# --- the shape of the text ------------------------------------------------

def test_a_word_welded_to_the_full_stop_before_it_is_freed():
    assert tidy("Une comédie ensablée de Jean Chris.Une bimbo et une camionneuse", "X") \
        == "Une comédie ensablée de Jean Chris. Une bimbo et une camionneuse"
    assert tidy("Durée : 2H20 avec entracte.« Giselle » est un ballet", "Giselle") \
        == "Durée : 2H20 avec entracte. « Giselle » est un ballet"


def test_markdown_scaffolding_from_the_source_page_goes():
    assert tidy("Avec *Il était une vie*, Lou M explore en noir et blanc", "Lou M") \
        == "Avec Il était une vie, Lou M explore en noir et blanc"


def test_nothing_in_turns_nothing_out():
    assert tidy(None, "X") == ""
    assert tidy("", "X") == ""
    assert tidy("   ", "X") == ""
    assert tidy("· · ·", "X") == ""


def test_an_untitled_event_does_not_lose_its_description():
    assert tidy("Venez partager vos coups de cœur littéraires.", "") \
        == "Venez partager vos coups de cœur littéraires."


# --- the two judgements on their own --------------------------------------

def test_says_nothing():
    assert says_nothing("Technology")
    assert says_nothing("Exhibition Poetry")
    assert not says_nothing("Pendant les vacances scolaires, venez découvrir.")
    assert not says_nothing("Entre virtuosité et puissance")   # "et"


def test_echoes_title():
    assert echoes_title("Marché de Noël", "Marché de Noël")
    assert not echoes_title("Concert de jazz", "Jazz")
    assert not echoes_title("", "Jazz")
    assert not echoes_title("Jazz", "")
