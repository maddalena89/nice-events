"""One format for a price, whatever the source wrote.

The feed on 30 Dec 2026 carried "12€", "12 EUR", "12,00 €", "de 10 à 20 euros",
"Tarif : 8 € / 5 €" and "à partir de 175€" for the same four ideas. The page
now prints one of four shapes: "12 €", "10-20 €", "from 175 €", and any of
those with a short extra after a comma.
"""
from niceevents.price import is_free, tidy


def test_one_amount_however_it_is_written():
    for raw in ("12€", "12 €", "12 EUR", "12,00 €", "12.00€", "12 euros", "Tarif : 12 €"):
        assert tidy(raw) == "12 €", raw


def test_cents_are_kept_only_when_there_are_some():
    assert tidy("12,50 €") == "12.50 €"
    assert tidy("12,00 €") == "12 €"


def test_two_amounts_become_a_range_low_to_high():
    assert tidy("20 € / 10 €") == "10-20 €"
    assert tidy("de 10 à 20 €") == "10-20 €"
    assert tidy("Plein tarif 34 €, réduit 10 €") == "10-34 €"


def test_a_floor_price_says_from():
    assert tidy("à partir de 175€") == "from 175 €"
    assert tidy("from 15 €") == "from 15 €"


def test_a_short_extra_after_a_comma_is_kept():
    assert tidy("10 € / 20 €, verre offert") == "10-20 €, verre offert"


def test_no_amount_is_no_price():
    assert tidy("sur réservation") is None
    assert tidy("") is None
    assert tidy(None) is None


def test_free_is_the_free_flag_never_a_zero():
    assert is_free("Gratuit")
    assert is_free("Entrée libre")
    assert is_free("0 €")
    assert tidy("Gratuit") is None
    assert tidy("0 €") is None


def test_free_for_some_is_still_a_paid_event():
    raw = "Gratuit pour les moins de 12 ans, 8 €"
    assert not is_free(raw)
    assert tidy(raw).startswith("8 €")
