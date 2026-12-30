"""Duplicates that were still getting through on 30 Dec 2026.

About twenty pairs in a feed of two thousand, each one event listed twice. They
fell into five kinds, one test group each. The rules stay built to under-merge:
every group ends with the near miss that must stay two rows.
"""
from niceevents.site import _collapse_same_venue, _near, _same_listing, _within_run


def _e(title, venue="Théâtre Lino Ventura", start="2027-03-12", end=None, time=None,
       town="Nice", source="nice_fr", **kw):
    d = {"title": title, "venue": venue, "start": start, "town": town, "time": time,
         "source": source}
    if end:
        d["end"] = end
    d.update(kw)
    return d


# ---------------------------------------------------------------- a plural
def test_a_plural_is_the_same_word():
    assert _near("plume", "plumes")
    assert _near("salon", "salons")
    assert _near("jeu", "jeu")


def test_but_a_short_word_plus_s_is_not():
    assert not _near("bal", "bals")           # under four letters: too easy to collide
    assert not _near("conte", "comte")        # a changed letter needs six
    assert _near("feerie", "ferie")           # a dropped letter needs five


def test_one_event_listed_with_and_without_its_s():
    a = _e("Mille et une plume", "Bibliothèque Louis Nucéra", time="15:00")
    b = _e("Mille et une plumes", "Bibliothèque Louis Nucéra", time="15:00")
    assert _same_listing(a, b)


# ------------------------------------------------- neither row names a place
def test_a_typo_with_no_venue_on_either_row():
    a = _e("Féerie de Noël", venue=None, town="Carros", start="2026-12-31")
    b = _e("Férie de Noël", venue=None, town="Carros", start="2026-12-31")
    assert _same_listing(a, b)
    assert len(_collapse_same_venue([a, b])) == 1


def test_no_venue_and_different_words_stay_apart():
    a = _e("Marché de Noël", venue=None, town="Carros", start="2026-12-31")
    b = _e("Concert de Noël", venue=None, town="Carros", start="2026-12-31")
    assert not _same_listing(a, b)


def test_no_venue_and_different_times_stay_apart():
    a = _e("Loto de Noël", venue=None, town="Carros", start="2026-12-31", time="14:00")
    b = _e("Loto de Noël", venue=None, town="Carros", start="2026-12-31", time="20:00")
    assert not _same_listing(a, b)


# --------------------------------------------------- doors and curtain time
def test_two_sources_half_an_hour_apart_are_doors_and_show():
    a = _e("Pauline Croze", time="20:30", source="nice_fr")
    b = _e("Pauline Croze", time="20:00", source="openagenda")
    assert _same_listing(a, b)
    merged = _collapse_same_venue([a, b])
    assert len(merged) == 1
    assert merged[0]["time"] == "20:00"       # arrive for the earlier of the two


def test_one_source_listing_two_times_means_two_sittings():
    a = _e("Pauline Croze", time="20:30", source="nice_fr")
    b = _e("Pauline Croze", time="20:00", source="nice_fr")
    assert not _same_listing(a, b)


def test_more_than_half_an_hour_is_two_shows():
    a = _e("Pauline Croze", time="18:00", source="nice_fr")
    b = _e("Pauline Croze", time="20:30", source="openagenda")
    assert not _same_listing(a, b)


# ----------------------------------------------- a subtitle with "libre" in
def test_a_tour_name_containing_a_version_word():
    a = _e("Yann Guillarme", time="20:30", source="nice_fr")
    b = _e("Yann Guillarme - Libre ! - Tournée", time="20:00", source="openagenda")
    assert _same_listing(a, b)


def test_a_support_act_does_not_make_it_another_evening():
    a = _e("Pauline Croze", time="20:00", source="nice_fr")
    b = _e("Pauline Croze + 1ère partie : Fanny", time="20:00", source="openagenda")
    assert _same_listing(a, b)


def test_a_free_visit_and_a_guided_one_are_still_two_things():
    a = _e("Visite libre du jardin", "Villa Arson", time="14:00", source="nice_fr")
    b = _e("Visite guidée du jardin", "Villa Arson", time="14:00", source="openagenda")
    assert not _same_listing(a, b)


def test_one_source_listing_both_is_listing_two_things():
    a = _e("Yann Guillarme", time="20:00", source="openagenda")
    b = _e("Yann Guillarme - Libre ! - Tournée", time="20:00", source="openagenda")
    assert not _same_listing(a, b)


# ------------------------------------------- a typo inside a longer run
def test_a_night_with_a_typo_folds_into_its_run():
    run = _e("Thélonius & Lola", "Théâtre National de Nice", start="2027-04-14", end="2027-04-15",
             category="scene", source="theatres_nice")
    night = _e("Théolonius & Lola", "Théâtre National de Nice", start="2027-04-14",
               category="scene", source="nice_fr")
    assert _within_run(night, run)


def test_a_different_show_in_the_same_weeks_does_not():
    run = _e("Thélonius & Lola", "Théâtre National de Nice", start="2027-04-14", end="2027-04-15",
             category="scene")
    other = _e("Roméo & Juliette", "Théâtre National de Nice", start="2027-04-14", category="scene")
    assert not _within_run(other, run)
