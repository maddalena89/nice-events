"""pages.py: what an event's own page says about it, besides the time.

Each page below is the part of a real one that the reader uses, cut down.
"""
from niceevents import pages, price

EXPLORE = "https://www.explorenicecotedazur.com/en/event/x/"


def _ld(body: str) -> str:
    return f'<html><script type="application/ld+json">{body}</script></html>'


def test_structured_data_gives_the_text_the_place_and_the_price():
    html = _ld('''{"@context":"https://schema.org","@type":"Event","name":"Concert","startDate":"2027-01-09T20:30",
      "description":"<p>Un quatuor joue Schubert.</p><p>Entr&eacute;e par le jardin.</p>",
      "location":{"@type":"Place","name":"Espace Jean Gabin","address":{"@type":"PostalAddress",
        "streetAddress":"Place de la Gare routière","addressLocality":"Saint-Martin-Vésubie"}},
      "offers":[{"@type":"Offer","price":"5","priceCurrency":"EUR"},
                {"@type":"Offer","price":"12.50","priceCurrency":"EUR"}]}''')
    got = pages.facts(html, EXPLORE)
    assert got["desc"] == "Un quatuor joue Schubert.\nEntrée par le jardin."
    assert (got["place"], got["street"]) == ("Espace Jean Gabin", "Place de la Gare routière")
    assert got["free"] is False and price.tidy(got["price"]) == "5-12.50 €"


def test_free_wins_over_a_price_of_nothing():
    html = _ld('{"@type":"Event","name":"x","startDate":"2027-01-09","isAccessibleForFree":true,'
               '"offers":{"price":"0","priceCurrency":"EUR"}}')
    got = pages.facts(html, "https://www.brocabrac.fr/06/x")
    assert got["free"] is True and got["price"] is None


def test_a_price_in_another_currency_is_not_shown_as_euros():
    html = _ld('{"@type":"Event","name":"x","startDate":"2027-01-09","offers":{"price":"20","priceCurrency":"USD"}}')
    assert pages.facts(html, EXPLORE)["price"] is None


def test_explore_answers_the_price_in_a_sentence():
    html = "<h2>Prices</h2><p>The prices for Concert are: Full price: 10 €, Reduced price: 5 €.</p>"
    got = pages.facts(html, EXPLORE)
    assert price.tidy(got["price"]) == "5-10 €"
    html = "<p>The prices for Christmas market are: Free of charge.</p>"
    assert pages.facts(html, EXPLORE)["free"] is True


def test_the_city_theatres_page_is_read_between_the_venue_and_the_credits():
    html = '''<p class="lieu"><span itemprop="location">Bouff'Scène (Café-théâtre le)</span></p>
      <p>Une comédie sur un couple qui se sépare.</p><p>Et se retrouve.</p><ul class="auteurs"><li>x</li></ul>
      <p><b>Tarif :</b> 12€.</p><p><b>Durée :</b> 1h15</p>
      <p><b>Adresse :</b><br><span>2, rue Caissotti 06300 Nice</span></p>'''
    got = pages.facts(html, "https://theatres.nice.fr/evenement/x")
    assert got["desc"] == "Une comédie sur un couple qui se sépare.\nEt se retrouve.\nDurée : 1h15."
    assert price.tidy(got["price"]) == "12 €"
    assert (got["place"], got["street"]) == ("Bouff'Scène (Café-théâtre le)", "2, rue Caissotti")


def test_anthea_gives_the_story_and_not_the_director_s_note():
    html = ('<section class="spectacle__description wysiwyg"><h2>l\'histoire</h2><p>Deux sœurs reviennent dans '
            'la maison de leur enfance et y trouvent un inconnu.</p><h2>ce qu\'ils en disent</h2>'
            '<p>Note du metteur en scène, très longue.</p></section>')
    got = pages.facts(html, "https://www.anthea-antibes.fr/fr/spectacles/x")
    assert got["desc"] == "Deux sœurs reviennent dans la maison de leur enfance et y trouvent un inconnu."


def test_a_site_s_own_meta_description_is_never_used():
    html = '<meta name="description" content="Toute l\'actualité de la ville et de ses théâtres.">'
    assert pages.facts(html, "https://theatres.nice.fr/evenement/x")["desc"] == ""


def test_a_page_that_changed_shape_gives_the_empty_answer():
    empty = {"desc": "", "price": None, "free": False, "place": None, "street": None}
    assert pages.facts("", "") == empty
    assert pages.facts("<html>broken", "https://x.example/") == empty
    assert pages.facts(_ld("{not json"), EXPLORE) == empty
    assert pages.facts(_ld('{"@type":"Event","name":"x","startDate":"2027-01-01","location":"somewhere",'
                           '"offers":"none"}'), EXPLORE) == empty


def test_a_place_that_is_only_a_number_is_no_place():
    html = _ld('{"@type":"Event","name":"x","startDate":"2027-01-01","location":{"name":"06700"}}')
    assert pages.facts(html, EXPLORE)["place"] is None
