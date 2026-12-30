"""Opéra Nice: read the meta tags, not the visible times.

The fixture is the real markup shape from opera-nice.org/agenda/: schema.org
microdata on every <article>, with the performance's date and start time in
<meta> tags and a SECOND <time> element for the end time. Reading the visible
<time> pair is how a one-hour recital turns into two concerts an hour apart.
"""
from __future__ import annotations

from datetime import date, timedelta

from niceevents.scrapers.opera_nice import OperaNice, _FREE, _SEASON_SUFFIX

SOON = date.today() + timedelta(days=30)
PAST = date.today() - timedelta(days=30)


def article(title, day, start="20:00", end="22:00", place="Opéra Nice Côte d'Azur",
            kind="concert", price="12€", link=True, town="Nice, France") -> str:
    more = (f'<a class="link" href="https://www.opera-nice.org/agenda/'
            f'{title.lower().replace(" ", "-")}/{day:%Y%m%d}-{start.replace(":", "")}/">'
            f"En savoir plus</a>") if link else ""
    return (
        '<article id="event-1" class="event--block" itemscope '
        'itemtype="https://schema.org/Event">'
        f'<h2 itemprop="name" class="h2">{title}</h2>'
        '<p itemprop="location" itemscope itemtype="https://schema.org/Place">'
        f'<span itemprop="name">{place}</span>'
        '<span itemprop="address" itemscope>'
        '<meta itemprop="postalCode" content="06300">'
        f'<meta itemprop="addressLocality" content="{town}"></span></p>'
        f'<a class="link cat-event" href="https://www.opera-nice.org/agenda/'
        f'type-evenement/{kind}/">{kind}</a>'
        '<p class="event--date" itemprop="eventSchedule" itemscope>'
        f'<meta itemprop="startDate" content="{day.isoformat()}">'
        f'<meta itemprop="startTime" content="{start}:00">'
        f'<meta itemprop="endDate" content="{day.isoformat()}">'
        f'<meta itemprop="endTime" content="{end}:00">'
        f'<time datetime="{day.isoformat()}">le jour</time></p>'
        f'<p><time datetime="{start}:00">{start}</time> - '
        f'<time datetime="{end}:00">{end}</time></p>'
        f'<span class="event--price">{price}</span>{more}</article>'
    )


def parse(html: str):
    s = OperaNice()
    return [e for e in (s._to_event(b, date.today())
                        for b in __import__("re").findall(
                            r'<article[^>]+itemtype="https://schema\.org/Event".*?</article>',
                            html, __import__("re").S)) if e]


def test_one_article_is_one_performance_not_two():
    """12h15-13h15 is a single recital. The two <time> tags are start and end."""
    evs = parse(article("Musique de chambre", SOON, start="12:15", end="13:15"))
    assert len(evs) == 1
    assert evs[0].time == "12:15"
    assert evs[0].end is None          # same day: not a run


def test_venue_comes_from_the_article_not_the_house():
    """The Opéra programmes nine venues; each article names its own."""
    evs = parse(article("Afterwork", SOON, place="Palais des Rois Sardes"))
    assert evs[0].venue == "Palais des Rois Sardes"
    assert evs[0].town == "Nice"       # "Nice, France" is trimmed


def test_past_performances_are_dropped():
    assert parse(article("Hier", PAST)) == []


def test_free_in_either_wording():
    assert _FREE.search("Entrée libre")
    assert _FREE.search("gratuit")
    assert not _FREE.search("de 11 € à 47 €")
    evs = parse(article("Offenbach", SOON, price="Entrée libre"))
    assert evs[0].free is True
    assert evs[0].price is None


def test_price_band_is_kept_as_written():
    evs = parse(article("Tristan et Isolde", SOON, price="de 12 € à 94 €"))
    assert evs[0].free is False
    assert "12" in evs[0].price


def test_season_suffix_is_not_part_of_the_title():
    assert _SEASON_SUFFIX.sub("", "Musique de chambre 2026-2027") == "Musique de chambre"
    assert _SEASON_SUFFIX.sub("", "Tristan et Isolde") == "Tristan et Isolde"
    evs = parse(article("Viens avec ton doudou 2026-2027", SOON))
    assert evs[0].title == "Viens avec ton doudou"


def test_house_event_type_decides_the_category():
    assert parse(article("Quelque chose", SOON, kind="opera"))[0].category == "concert"
    # A ballet belongs with dance, not with theatre.
    assert parse(article("Quelque chose", SOON, kind="ballet"))[0].category == "danse"
    assert parse(article("Quelque chose", SOON, kind="spectacle"))[0].category == "scene"


def test_an_article_with_no_booking_page_still_links_somewhere():
    evs = parse(article("Escape Game", SOON, link=False))
    assert evs[0].url and evs[0].url.startswith("https://www.opera-nice.org/agenda")
