"""What you actually do there: the ten words the site is filtered by.

Maddalena's list, 2 January 2027: dance, move, learn, meet, brocante, celebrate,
listen, watch, geek, all night long. They replaced the old category boxes on the
page because they answer the question people arrive with. "Stage & theatre" is a
shelf; "watch" is a way to spend the evening.

The old categories are still underneath, untouched. The phone apps filter on
them, the search pages are named after them ("concerts", because that is what
people type), and the submission form asks for one. This is a second reading of
the same event, added beside `tags` as `do`, never instead of it.

An event can carry several words, and some carry none. A blood donation is not
any of the ten, and filing it under "meet" to tidy it away would put fifty of
them between someone and an evening out. It stays in "All the events".

Two rules of thumb settle most arguments:

    the verb is about YOU.  A tango evening is "dance"; a ballet is "watch".
    Running a 10 km is "move"; a football match is "watch".

    the title decides.  Blurbs mention everything ("with DJ, food and dancing").
    They are read only for the events the old boxes called "Clubs & other",
    which said nothing about them in the first place.
"""
from __future__ import annotations

import re
from typing import Iterable, Optional

from .models import strip_accents

#: key -> what the page calls it. Order is Maddalena's, and the order shown.
WORDS = {
    "dance": "Dance",
    "move": "Move",
    "learn": "Learn",
    "meet": "Meet",
    "brocante": "Brocante",
    "celebrate": "Celebrate",
    "listen": "Listen",
    "watch": "Watch",
    "geek": "Geek",
    "night": "All night long",
}

# Everything below is matched on accent-stripped, lower-cased text.
_NONE = re.compile(r"\bdon du sang\b|\bdon de sang\b|collecte de sang|blood (?:donation|drive)")

_FILM = re.compile(
    r"\bcine(?:ma|matheque|[- ]?club|[- ]?biblio|[- ]?debat|[- ]?concert|[- ]?gouter)?\b|"
    r"\bfilms?\b|\bmovies?\b|projection|screening|court[s]?[- ]metrages?")
_FILM_VENUE = re.compile(r"\bcinema|cinematheque|megarama|pathe\b|\brialto\b|\bmercury\b")
_ARENA = re.compile(r"nikaia|palestre|grand auditorium")
_STAGE_VENUE = re.compile(
    r"theatre|teatro|\bopera\b|auditorium|nikaia|\bespace (?:miramar|laure|jacques|leonard)|palestre|"
    r"\bla stella\b|salle (?:juliette|saint-exup)|casino terrazur|le dix-huit")
_SHOW = re.compile(r"spectacle|\bballet|dance (?:company|performance)|musical\b|compagnies?\b|flamenco")
_DANCING = re.compile(
    r"milong|pr[a]ctica|pratique|\bbals?\b|\bbaleti\b|guinguette|cours\b|ateliers?\b|workshop|stages?\b|"
    r"dansant|swing(?:in)?['’ ]|festival swing|swing festival|soiree|party|festivalito|tango festival|"
    r"\bdance class|dance night|\bsocial danc|initiation|apero tango|danse dans les jardins|marathon|\bball\b")

_SPECTATOR = re.compile(
    r"\bmatch\b|\bvs\b|ligue [12]\b|championnat|championship|\bcup\b|\bcoupe\b|grand prix|\brally(?:e)?\b|"
    r"horse ?racing|hippodrome|paris-nice|hockey|winter classic|\bgala\b|ski show|ice cross|s.? challenge|"
    r"classic car|petanque tournament|tennis tournament|snowscoot|poker")
_TAKE_PART = re.compile(
    r"\brun(?:ning)?\b|\btrails?\b|ultra-trail|marathon|semi-marathon|\bhikes?\b|randonnee|\brando\b|rando-|\braces?\b|"
    r"foot race|cross-country|prom.?classic|\bcourses? (?:a pied|des)|foulees|corrida|\bduathlon|triathlon|"
    r"\byoga\b|pilates|qi ?gong|tai[- ]?chi|zumba|fitness|gymnasti|stretching|\bsurf\b|\bpaddle\b|kayak|"
    r"sailing|\bvoile\b|plongee|natation|\bnage\b|swim|escalade|grimpe|climb|via ferrata|zip line|tyrolienne|"
    r"patinoire|patinage|skating rink|jardin de glace|sledding|\bluge\b|snowshoe|raquettes|night skiing|"
    r"petanque|capoeira|boxe\b|\bvelo\b|cyclis|eveil corporel|marche nordique|balade sportive|"
    r"col.?race|la calade de cagnes|grand bain|parcours du petit|paragliding|tournoi")

_MOVING = re.compile(r"rando|\bhikes?\b|\bruns?\b(?! on)|running|\byoga\b|fitness|capoeira|pilates|\bzumba\b")

_LANGUAGE = re.compile(
    r"english|anglais|german|deutsch|italian|italiano|spanish|french (?:practice|speaking|language|pronunciation|walk)|"
    r"language|langues?\b|conversation (?:practice|en)|franglish|speaking (?:club|practice|challenge)|niss?art|occitan")
_NETWORK = re.compile(
    r"networking|entrepreneur|founders|cafes? business|entrop.?apero|aperos?\b|afterwork|after work|coworking|"
    r"ladies|\bmeet(?:up|ing)?\b|dejeune")
_TECH = re.compile(
    r"\bai\b|\bia\b|intelligence artificielle|\bdata\b|\bcode\b|coding|develop(?:er|peur)|devops|software|"
    r"\bweb\b|\bux\b|\bcyber|robot|quantum|quantique|\bodoo\b|\bmcp\b|\btpu\b|hackathon|blockchain|crypto|"
    r"3d\b|\bevals?\b|workplace ninjas|\bapps?\b|metavers|\bgoulot\b|prompting")
_GAMES = re.compile(
    r"(?<!en )(?<!-)\bjeux?\b(?! olympique| de lumiere)|\bechecs?\b|scrabble|board ?games?|game night|gaming|e-?sport|\bjdr\b|jeu de role|"
    r"role[- ]play|escape game|enigmes|treasure hunt|\bquiz\b|\bmanga|cosplay|\bgeek|science[- ]fiction|sci-fi|"
    r"\blego\b|nice to play you|kilucru|warhammer|pokemon|magic the gathering|donjons")
_SCIENCE = re.compile(
    r"\bsciences?\b|etoiles?\b(?! de noel)|astronom|planetarium|observatoire|boson|neutrinos|matiere sombre|"
    r"satellite|mission hera|physique|\blune\b|espace lointain|volcan|dinosaur")
_TALK = re.compile(
    r"conference|lecture (?:and|by|:)|\blectures?\b|\btalks?\b|debat|masterclass|master class|formation\b|"
    r"initiation|\bcours\b|ateliers?\b|workshop|\bstages?\b|lessons?\b|class(?:es)?\b|visites?\b|guided|"
    r"\btours?\b(?! de chant)|decouverte|rencontre (?:avec|litteraire)|seminaire|seminar|colloque|journee d.etude|"
    r"tasting|degustation|dictee|heritage days|patrimoine|comptabilite|fiscalite|responsabilites|fonction employeur|"
    r"communication des associations|diversification|antiriciclaggio|teachers|digital support|librar|biblioth|"
    r"prosperite|sixieme sens|rallye photo|photographie")
_READING = re.compile(
    r"bib.?mobile|lectures?\b|litteraire|livres?\b|\bbooks\b|book club|readers?\b|reading|histoires?\b|il etait une|"
    r"au fil des pages|marque-pages|reves d.enfance|ombres chinoises|contes?\b")
_MEET = re.compile(
    r"\bmeet\b|rencontres?\b|speed dating|pub crawl|bar crawl|\bcafe (?:parents|litteraire)|coffee|the time|instant the|"
    r"social club|expats?\b|brunch|picnic|pique-nique|book club|film club|club de lecture|salon litteraire|du the\b|cercle|repair cafe|troc\b|"
    r"parenthese naissance|greetings ceremony|ceremonie des voeux|ceremonie des mauvaises|karaoke|trucs? et")

_BROCANTE = re.compile(
    r"brocant|vide[- ]?gr?enier|vide[- ]?dressing|vide[- ]?maison|braderie|broc[- ]?troc|bourse (?:aux|toutes)|"
    r"puces\b|flea market|gratiferia|troc de|chiner|antiquit|second[- ]hand|depot-vente")
_TRADE = re.compile(r"\bsalon (?:piscine|du mariage|des orchidees|du bien|studyrama)|salons studyrama|solucop|schools show|mipim")
_PARTY = re.compile(
    r"carnaval|carnival|\bcorso|batailles? de fleurs|noel\b|christmas|reveillon|nouvel an|new year.?s? (?:eve|party)|"
    r"\bfetes?\b|festin|feux? d.?artifice|fireworks|flambeaux|torchlight|feast|patron|procession|halloween|"
    r"haunted|valentin|easter|paques|chandeleur|galette des rois|celebrat|closing party|"
    r"pool party|july 14|14 juillet|bastille|saint[- ]jean|muguet|chataignes|cougourdons|festival des? (?:lumieres?|citron)|"
    r"fruits d.or|jardins de lumieres|funfair|luna park|foire\b|village fair|queernaval|garcons de cafe|"
    r"banquet|voeux|greetings ceremony|ceilidh|\bbal costume|summit tour|tournee des neiges|snowshoe festival|ski festival|vikings")

_FEAST = re.compile(r"carnaval|carnival|noel\b|christmas|nouvel an|new year|saint[- ]valentin|valentine|fete de la musique")

_NIGHT = re.compile(
    r"\bdj\b|\bdjs\b|dj set|\btechno\b|electro\b|electronic|electroniques?|\bhouse music|\brave\b|club night|night ?club|clubbing|"
    # Two DJs whose names are the whole title.
    r"^nick curly$|^agoria$|"
    r"pub crawl|bar crawl|crossover club|multi prizme|\bref (?:session|festival)|boticka|warehouse|all night|nuit blanche|"
    r"before du|after ?party|block party|big gulli|sorella festival|outcast|soiree clubbing|drag (?:night|party)|"
    r"new year.?s eve party|silent party|bass music|drum.?n.?bass|\btrance\b|afro ?house|nuits? sonores")
_NIGHT_VENUE = re.compile(r"frigo 16|\ble glam|\bhigh club|baoli|gotha|\bbypass|kwartz|\bclub le ")

_BY_CATEGORY = {
    "danse": "dance", "sport": "move", "visite": "learn", "atelier": "learn", "social": "meet",
    "business": "geek", "marche": "celebrate", "concert": "listen", "scene": "watch", "expo": "watch",
}


def _n(s: Optional[str]) -> str:
    return strip_accents(s or "").lower().replace("’", "'")


def doing(title: Optional[str], note: Optional[str] = None, category: Optional[str] = None,
          tags: Optional[Iterable[str]] = None, venue: Optional[str] = None,
          time: Optional[str] = None) -> list[str]:
    """The words an event carries, in the order of WORDS. May be empty."""
    t, n, v = _n(title), _n(note), _n(venue)
    if _NONE.search(t):
        return []
    tags = list(tags or ([category] if category else []))
    got: set[str] = set()
    # "Cinema Tango" is a milonga and "the finest film music" is a concert, so a
    # film word only makes a screening of something that is not already either.
    film = (bool(_FILM_VENUE.search(v)) or "projection" in t or
            bool(_FILM.search(t) and not _TALK.search(t))) and not {"danse", "concert"} & set(tags)

    for c in tags:
        # "Le bal des crapules" and "Petite balade aux enfers" are plays.
        if tags[0] == "scene" and c in ("danse", "visite", "sport"):
            continue
        if c == "danse":
            # A show in a theatre is watched, unless its title says you dance.
            stage = _STAGE_VENUE.search(v) or "scene" in tags
            show = _SHOW.search(t) and stage or (_SHOW.search(t) or stage) and not _DANCING.search(t)
            got.add("watch" if show else "dance")
        elif c == "sport":
            if "danse" in tags and not _MOVING.search(t):
                continue
            part, look = _TAKE_PART.search(t), _SPECTATOR.search(t)
            got.add("watch" if look and not part or "paris-nice" in t else "move")
        elif c == "business":
            # "Afterwork - Schubert" is a concert series, not networking.
            if "concert" in tags and "entrepreneur" not in t:
                continue
            tech, people = _TECH.search(t), _NETWORK.search(t)
            if tech: got.add("geek")
            if people: got.add("meet")
            if not tech and not people: got.add("learn")
        elif c == "marche":
            if _BROCANTE.search(t): got.add("brocante")
            elif _TRADE.search(t): got.add("learn")
            elif not film: got.add("celebrate")
        elif c == "social":
            # A library's story hour is read TO you; a book club is people.
            if film: pass
            elif _STAGE_VENUE.search(v): got.add("watch")
            elif _READING.search(t) and not _MEET.search(t): got.add("learn")
            else: got.add("meet")
        elif c in _BY_CATEGORY:
            got.add(_BY_CATEGORY[c])

    if film:
        got.add("watch")
    if {"social", "business"} & set(tags) and _LANGUAGE.search(t):
        got.add("learn")
    if _TECH.search(t) and not got & {"listen", "watch", "celebrate"}:
        got.add("geek")
    if _GAMES.search(t):
        got.add("geek")
    if _SCIENCE.search(t) and "learn" in got:
        got.add("geek")
    if _BROCANTE.search(t):
        got.add("brocante")
        got.discard("learn")
    # An opera is both.
    if "scene" in tags and re.search(r"\bopera nice", v) and "escape" not in t:
        got.add("listen")
    # A "marathon" of table reads or of tangos is nobody's sport.
    moving = _MOVING if {"danse", "social", "business"} & set(tags) else _TAKE_PART
    if moving.search(t) and not film and not got & {"listen", "watch"}:
        got.add("move")
    # A feast's own name has to be in the title of a concert or a show before it
    # counts as a celebration: an "anniversary tour" is a tour.
    feast = _FEAST if got & {"listen", "learn", "watch"} else _PARTY
    if feast.search(t) and not film and not got & {"brocante", "learn"} and "scene" not in tags:
        got.add("celebrate")
    if "scene" in tags and re.search(r"\bcorso|carnaval|batailles? de fleurs|arrivada", t):
        got.add("celebrate")

    # Frigo 16 and the like hold concerts too, so the address only decides for
    # the evenings nothing else is known about. Half past nine is late by
    # anybody's clock, except for a firework display or a course.
    late = bool(time) and (time >= "21:30" or "00:00" < time < "04:00")
    club = _NIGHT.search(t) or (tags == ["autre"] and _NIGHT_VENUE.search(v))
    if (club or late) and not film and not got & {"learn", "brocante", "celebrate", "watch"}:
        got.add("night")
    if re.search(r"escape game", t):
        got.discard("watch")

    # "Clubs & other" said nothing, so here, and only here, the blurb is read.
    if not got or tags == ["autre"] and got <= {"night"}:
        if _MEET.search(t) and not _STAGE_VENUE.search(v): got.add("meet")
        if _PARTY.search(t): got.add("celebrate")
        if re.search(r"dansant", t): got.add("dance")
        if re.search(r"wellness|bien-etre", t): got.add("move")
        if re.search(r"musicales?\b(?<!musical)|guitares?\b|musique", t): got.add("listen")
        if re.search(r"museums?\b|traversee photographique|orchidees|veuve joyeuse", t) or "photographic" in n: got.add("watch")
        if not got and (_TALK.search(t) or _READING.search(t)): got.add("learn")
        if not got and _ARENA.search(v):      # mostly singers on tour
            got.add("listen")
            if re.search(r"musical\b|comedie", t): got.add("watch")
        if not got and _STAGE_VENUE.search(v): got.add("watch")
        if not got:
            if re.search(r"projection d.un film|\bfilm\b|comediens?|mise en scene|auteur ?:|musical\b|regista|\bsketch|"
                         r"humour|\bmenti\b", n): got.add("watch")
            elif re.search(r"concert|musicien|chanson|chanter|live music", n + " " + t): got.add("listen")
            elif _TRADE.search(t) or _TALK.search(n) or "beliefs" in n: got.add("learn")
    return [w for w in WORDS if w in got]
