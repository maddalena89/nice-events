"""Core data model + normalisation for Nice/06 events.

Everything a scraper produces becomes an Event. The fingerprint is what makes
dedup possible across sources that describe the same night differently.
"""
from __future__ import annotations

import hashlib
import re
import unicodedata
from dataclasses import dataclass, field, asdict
from datetime import date, datetime, timedelta
from typing import Optional

# ---------------------------------------------------------------- categories

CATEGORIES = {
    "brocante": "Brocantes & vide-greniers",
    "danse": "Tango & dance",
    "concert": "Concerts",
    "expo": "Exhibitions",
    "scene": "Stage & theatre",
    "visite": "Guided visits",
    "atelier": "Workshops",
    "business": "Business, tech & AI",
    "social": "Social & expat",
    "sport": "Sport",
    "marche": "Markets & fêtes",
    "autre": "Clubs & other",
}

# What the SITE calls each category, as opposed to what the scrapers store.
# "brocante" is folded into "marche" at build time and the merged chip is named
# for the brocantes rather than the markets — that is the word people search for
# and the bigger half of what lands in it. Lives here, not in site.py, because
# the landing pages name the same categories and two copies of this map would
# drift into calling one category two different things on two pages.
DISPLAY_CATEGORIES = {
    "marche": "Brocantes & fêtes",
    # Talks were folded in here rather than given a chip of their own: the grid
    # holds exactly 12 boxes (11 categories plus "All the events"), which is what
    # keeps it in tidy rows, and a 13th would leave a ragged one.
    **{k: v for k, v in CATEGORIES.items() if k not in ("brocante", "marche", "atelier")},
    "atelier": "Talks & workshops",
}


# Ordered: FIRST MATCH WINS — order is load-bearing, read before reshuffling.
#   * expo is ABOVE concert on purpose: nice.fr tags some museum shows with a
#     hidden "music" type, so "Africa Pop" / "Exposition Lévitation" were landing
#     in Concerts. Anything whose text says exposition/galerie/musée is an
#     exhibition first, whatever else it mentions.
#   * club/electronic is ABOVE concert and routes to "autre" (Clubs & other):
#     live music and club nights are different things, and clubs live in Other.
#   * "club" is only matched with context (clubbing / night club / club night),
#     never bare — a bare "club" turned "CLUB DE LECTURE" (a book club) into a
#     rave.
# Entries are (pattern, category), or (pattern, category, "cased") for the rare
# rule that must see the text as it was written. Everything else is matched
# against a lowercased, accent-stripped haystack. A third kind, (pattern,
# category, "first"), files an event like any other rule but never adds its
# category as a second one: see _FIRST_ONLY.
_CATEGORY_RULES: list[tuple] = [
    (r"vide[- ]grenier|brocante|braderie|bourse|vide[- ]dressing|vide[- ]maison|chiner", "brocante"),
    # "\bbal\b", not "bal\b": without the leading boundary it matched the end of
    # any word ending in those letters, and "Free English Conversation Club with
    # global people" was filed under Tango & dance because of "glo-BAL". Cymbal,
    # verbal and tribal were queued up behind it.
    # Same family of fault as "bal", found six more times on 30 Dec 2026.
    # "practica" caught "A Practical Approach", an autism support course; "dance"
    # caught the tail of abondance, transcendance and correspondance. The
    # lookbehind on dance is deliberately only "n" so Flashdance, dancefloor and
    # breakdance all survive — it is the French -ndance ending that is wrong.
    (r"\bmilonga|\btango|\bpractica\b|\bbal\b|guinguette|salsa|bachata|kizomba|zouk|"
     r"swing|lindy|charleston|balboa|danse|(?<!n)dance|soir[ée]es? latin|latino|latina", "danse"),
    # An evening of film music is a concert, and an ice show is a stage show.
    # No category of their own for films: Maddalena kept the grid at 12 boxes
    # (30 Dec 2026), so a screening stays where it was, mostly "Clubs & other".
    (r"musiques? de films?", "concert"),
    (r"holiday on ice", "scene"),
    # Stand-up, magic, puppets: a stage, whatever the blurb goes on to mention.
    (r"stand[- ]?up|comedy (?:club|show|night|week)|english comedy|humoriste|one[- ](?:wo)?man[- ]show|"
     r"seule?s? en sc[èe]ne|caf[ée][- ]th[ée][âa]tre|match d.impro|marionnett", "scene"),
    # "Palais des Expositions" is a building; most of what is on there is not one.
    (r"(?<!palais des )exposition|\bexpo\b|vernissage|exhibition|galerie|\bgallery\b|rétrospective|"
     r"retrospective|collection permanente", "expo"),
    # Nightlife → Clubs & other. Kept separate from live music.
    # "\btechno\b": bare "techno" filed "Digital Support in Valdeblore", a
    # digital-help session at a mairie annexe, as nightlife, via "technology".
    (r"\bdj\b|dj set|clubbing|night ?club|bo[iî]te de nuit|\btechno\b|\bhouse\b|\belectro\b|\brave\b|"
     r"after[\s-]?party|club night|soir[ée]e club|ap[ée]ro club|warehouse", "autre"),
    # No bare "symphoni": the one thing it caught was "Nosferatu, eine Symphonie
    # des Grauens" at the Cinémathèque, a film. "symphony", "orchestre" and
    # "philharmoni" below already cover the concerts.
    (r"concert|jazz|[àa] la bougie|candlelight|\btribute\b|gospel|live music|musique live|"
     r"orchestre|philharmoni|chorale|r[ée]cital|fanfare|"
     r"blues|reggae|lyrique|art lyrique|chant lyrique|festival de musique|"
     # English, for the sources that publish in it
     r"classical music|chamber music|symphony|big band|\bchoir\b|\brecital\b|"
     r"sonate|sonata|quatuor|quartet", "concert"),
    # "\boperas?\b": bare "opera" is inside "opération" / "operation".
    (r"théâtre|theatre|spectacle|\bop[ée]ras?\b|ballet|one man show|one woman show|humour|cirque|"
     r"danse contemporaine|stand.?up|\bcomedy\b|marionnette|\bpuppet|\bcircus\b|"
     r"caf[ée].?th[ée][âa]tre", "scene"),
    (r"visite guidée|visite|guided (tour|visit)|parcours patrimoine|balade", "visite"),
    # Business BEFORE workshops, and it no longer owns the word "conférence".
    # In French a "conférence" is a public lecture — an archaeologist talking
    # about the Lazaret cave, an organist on Valoncini. Treating it as a business
    # word filed 76 of the 110 events in "Business, tech & AI" wrongly: museum
    # talks, a Ray Charles appreciation, a lecture on a Niçois watercolourist.
    # The genuinely commercial words stay here and are tested first, so
    # "Conférence startup" still lands in business; a talk on archives does not.
    # Two words left this rule on 30 Dec 2026. The acronym moved to the cased
    # rule below, because lowercased it matched the "ai" in "j'ai" and the
    # Italian "ai" — a wedding fair, an art-dating night and two stand-up tours
    # were filed as business. And bare "summit" is a mountain before it is a
    # conference: three parties at Isola and Auron, plus "Chefs at the Summit"
    # and "Valentine's Day at the Summit", were landing here.
    (r"networking|afterwork|startup|intelligence artificielle|"
     # "\btech\b", with the compounds that are business too. Open at the
     # front it matched "Polytech": a blood drive at the engineering school
     # ("Don du sang - Polytech Nice Sophia") sat under Business, tech & AI.
     r"\b(?:fin|bio|deep|health|green|clean|med|ed|prop|legal|food|agri|insur)?tech\b|"
     r"pitch|hackathon|business|entrepreneur|coworking|forum|salon professionnel|webinar", "business"),
    # Case-SENSITIVE, and it sits here so it keeps the business rule's priority.
    # All 17 genuine AI events spell it in capitals; every false match was a
    # lowercase function word. Marked "cased" and tested against text that has
    # not been lowercased — see _COMPILED_RULES.
    (r"\bAI\b|\bIA\b|\bAI/|\bGenAI\b", "business", "cased"),
    # Talks live with workshops. Both are someone standing up and explaining
    # something, so a reader looks in the same place for either.
    # "\bcours\b", not "cours\b": without the leading boundary "Parcours" matched,
    # and an exhibition called "Fragments d'un Parcours" was tagged a workshop.
    (r"atelier|workshop|stage de|masterclass|initiation|\bcours\b|"
     r"\b(?:art|painting|drawing|pottery|ceramic|cooking|craft|language|sewing|knitting|"
     r"photography|writing|music) class(?:es)?\b|\bseminar\b|m[ée]ditation|meditation|"
     r"\b(?:\d+.week|online|free|beginners?) course\b|"
     r"conférence|conference|causerie|table ronde|rencontre littéraire", "atelier"),
    # "social" is guarded the same way "bal" and "cours" are. In French it is
    # mostly an administrative word — "droit social" is labour law, and a training
    # course in Monegasque labour law was showing under Social & expat. The
    # lookbehinds knock out the collocations that are never a social evening.
    (r"expat|language exchange|échange linguistique|apéro|picnic|pique-nique|rencontre|"
     r"(?<!droit )(?<!aide )(?<!action )(?<!centre )(?<!sciences )(?<!economie )social|"
     r"hangout|jeux de société|board game|quiz|blind test", "social"),
    # "(?<!salle des )fête": three blood-donation drives were filed under
    # Brocantes & fêtes because they were held in a Salle des Fêtes, while the
    # other 50 were not. The hall is not the event.
    (r"marché|market|(?<!salle des )fête|festa|foire|festin|procession|feu d'artifice|carnaval|carnival|"
     r"transhumance", "marche"),
    # The season, on a line of its own and marked "first": it can decide where an
    # event is filed, exactly as before, but it never adds Brocantes & fêtes as a
    # SECOND category. "Concert de Noël" is a concert and only that; a bare
    # "Féerie de Noël" is a fête. See extra_categories().
    (r"\bno[ëe]l\b|\bchristmas\b|village de no[ëe]l|f[ée]erie", "marche", "first"),
    # Sport, named precisely. Three words used to drag in things that are not
    # sport at all (23 Sep 2026): "compétition" made a short-film festival's
    # competitions Sport, "marathon" did the same to a writing meetup's "Table
    # Reads Marathon", and the English word "course" (a 6-week counselling
    # course) reads as the French one, a race. So: no bare "course", no bare
    # "compétition", and "marathon" only when nothing around it says otherwise.
    (r"\bcourses? (?:à pied|nature|de c[ôo]te|hippique|cycliste|populaire)|corrida|foulées|"
     r"\bcross\b|trail|randonnée|\bmatch\b|tournoi|championnat|compétition sportive|"
     r"semi.?marathon|(?<!reads )\bmarathon\b(?!.{0,40}(?:reads|writing|film|series|coding))|"
     r"triathlon|régate|pétanque|yoga|running|natation|escalade|judo|karaté|taekwondo|"
     r"cyclisme|\bvtt\b|padel|aviron|\bvoile\b|water.?polo|"
     r"self.?d[ée]fense|autod[ée]fense|arts martiaux|krav maga|\bboxe\b|fitness|pilates|"
     # English disciplines. Sport is the LAST rule, so anything that also reads as
     # a concert, a show or a workshop has already been claimed above; these only
     # catch what would otherwise fall into the catch-all.
     r"\brun\b|fun run|\brace\b|hiking|\bhike\b|\bski\b|skiing|snowboard|climbing|"
     r"swimming|football|basketball|handball|\brugby\b|\btennis\b|\bgolf\b|equestrian|"
     r"horse (?:racing|riding|meeting)|regatta|sailing|\bsurf|kayak|paddle", "sport"),
]


#: Tried only when nothing above matched, and never used to add a second category:
#: "Concert de Noël" is a concert, but a bare "Féerie de Noël" is a fête, not
#: "Clubs & other".
_FALLBACK_RULES: list[tuple[str, str]] = [
    (r"\bcontes?\b|\bcontees?\b|storytelling|\bclowns?\b|\bmagie\b", "scene"),
    (r"(?<!village de )\bno[ëe]l\b|christmas|nativity|santa claus|fireworks|village fair|funfair|luna park|"
     r"new year'?s day|bavarian|video.?mapping", "marche"),
    (r"\bski\b|snowboard|snowscoot|snowshoe|sledding|\bluge\b|horse ?racing|hippique|climbing|\bgrimpe\b|"
     r"sailing|\bswimming\b|skating|patinoire|zip ?line|tennis|\bgolf\b|regatta", "sport"),
]


def paris_offset(d: date) -> str:
    """UTC offset for Europe/Paris on a given date, as +HH:MM.

    Times on this site are local wall-clock times ("20:30" means half past eight
    in Nice). schema.org wants an offset or it is free to guess UTC, which would
    silently shift every evening event to a different day for readers abroad.
    """
    try:
        from zoneinfo import ZoneInfo
        off = datetime(d.year, d.month, d.day, 12, tzinfo=ZoneInfo("Europe/Paris")).utcoffset()
        total = int(off.total_seconds()) // 60
        return f"{'+' if total >= 0 else '-'}{abs(total) // 60:02d}:{abs(total) % 60:02d}"
    except Exception:
        # No tz database (rare, some slim containers). Europe/Paris is CEST from
        # the last Sunday in March to the last Sunday in October, CET otherwise.
        # March and October both have 31 days, so 25..31 always holds a Sunday.
        def last_sunday(year: int, month: int) -> date:
            end = date(year, month, 31)          # weekday(): Mon=0 … Sun=6
            return end - timedelta(days=(end.weekday() - 6) % 7)
        summer = last_sunday(d.year, 3) <= d < last_sunday(d.year, 10)
        return "+02:00" if summer else "+01:00"


def ld_datetime(day: str, time_: Optional[str]) -> str:
    """ISO 8601 for one event date. Date only when the source gave no time —
    inventing 00:00 would claim a midnight start we do not actually know."""
    d = date.fromisoformat(day)
    if not time_:
        return day
    return f"{day}T{time_}:00{paris_offset(d)}"


def strip_accents(text: str) -> str:
    text = unicodedata.normalize("NFKD", text or "")
    return "".join(c for c in text if not unicodedata.combining(c))


def slugify(text: str) -> str:
    """Accent-insensitive lowercase slug. 'Beaulieu-sur-Mer' -> 'beaulieu-sur-mer'."""
    text = strip_accents(text).lower()
    text = re.sub(r"[^\w\s-]", " ", text)
    return re.sub(r"[\s_-]+", "-", text).strip("-")


# We match against accent-stripped text, so the patterns must be accent-stripped
# too — otherwise 'fête' and 'marché' silently never match. Compiled once here
# rather than trusting every rule author to remember.
_COMPILED_RULES = [
    (re.compile(strip_accents(rule[0])), rule[1], len(rule) > 2 and rule[2] == "cased")
    for rule in _CATEGORY_RULES
]
#: Rules that may file an event but never add a second category to one.
_FIRST_ONLY = {rx for (rx, _cat, _cased), rule in zip(_COMPILED_RULES, _CATEGORY_RULES)
               if len(rule) > 2 and rule[2] == "first"}
_COMPILED_FALLBACK = [(re.compile(strip_accents(p)), cat) for p, cat in _FALLBACK_RULES]


# --------------------------------------------------------------- junk filter
# Sources like HelloAsso mix real events with club admin: subscription openings,
# AGMs, membership renewals, end-of-year school recitals. These are not things a
# stranger goes out to attend, so they don't belong on a what's-on site.
#
# Deliberately CONSERVATIVE. A false positive (dropping a real event) is worse
# than a false negative (one stray "adhésion" slips through) — a missing concert
# is invisible, a stray one is just noise you can hand-remove. So every pattern
# here targets wording that a genuine public event would essentially never use
# as its title. Matched against the accent-stripped, lowercased TITLE only;
# matching descriptions caused real events with an "inscription obligatoire"
# note to vanish.
_NONEVENT_PATTERNS = [
    r"ouverture des inscriptions",
    r"\b(re)?inscriptions?\b",                 # "Inscriptions 2026", "Réinscription"
    r"\badhesions?\b", r"\bcotisations?\b", r"renouvellement d.?adhesion",
    r"\babonnement", r"\bpermanences?\b",
    r"assemblee generale", r"\bconseil d.?administration\b", r"\breunion\b",
    r"appel a benevoles?", r"\bbenevolat\b",
    r"reprise des (cours|activites)",
    # End-of-year school shows: only when a school signal is present, so a real
    # "Concert de fin d'année du Conservatoire" or "Gala de danse argentine" is
    # NOT caught.
    r"fin d.?annee.*(ecole|eleves|danse\b)",
    r"(gala|spectacle|representation).*(de l.?ecole|des eleves)",
    r"\bkermesse\b", r"\bloto associatif\b",
]
_NONEVENT_RE = re.compile("|".join(_NONEVENT_PATTERNS))


def is_nonevent(title: str) -> bool:
    """True if the title looks like club admin, not a public event."""
    return bool(_NONEVENT_RE.search(strip_accents(title or "").lower()))


def extra_categories(title: Optional[str], primary: str) -> list[str]:
    """Other categories the TITLE clearly signals, beyond the one already chosen.

    An event can genuinely be two things. "Visites guidées de la bibliothèque et
    de l'exposition Michel Butor" is a guided visit AND an exhibition; filing it
    under one hid it from anyone browsing the other. Until now the site had
    exactly one category per event, and overrides.py was pinning things to "the
    tab the right crowd looks at" to work around that.

    The primary category is left alone. It is what the row is labelled with, what
    the landing page and structured data use, and it may come from a source's own
    type label or a manual pin, both of which know better than a keyword. This
    only ADDS categories on top.

    Title only, deliberately, for the reason classify() gives: a prose description
    name-drops things. A concert blurb that mentions a gallery is not an
    exhibition. Measured on the live feed, the title adds a second category to
    about 3% of events, and the common pairs are the right ones (exhibition plus
    guided visit, workshop plus dance).
    """
    kept = strip_accents(title or "")       # for the cased rules
    hay = kept.lower()
    out: list[str] = []
    for rx, cat, cased in _COMPILED_RULES:
        c = "marche" if cat == "brocante" else cat      # same fold as the chips
        if rx in _FIRST_ONLY:                           # Christmas alone adds nothing
            continue
        if c != primary and c not in out and rx.search(kept if cased else hay):
            out.append(c)
    return out


_MET = re.compile(
    r"\b(?:jamais|avais|avait|avez|avoir|avons|ont|aurai[st]|ai)\s+rencontre(?:e|s|es)?\b", re.I)


def classify(*parts: Optional[str]) -> str:
    """Guess a category from any text we have (title, type label, venue).

    Keyword-matches, so feed it SHORT, categorical text — a title and a type
    label — NOT a prose description. An exhibition blurb that says "l'univers de
    la brocante" or a concert blurb that name-drops "jazz" will land in the wrong
    tab if you pour the whole description in here. Descriptions are for reading,
    not classifying.
    """
    kept = strip_accents(" ".join(p for p in parts if p))   # for the cased rules
    # "Et si je n'avais jamais rencontré Jacques Higelin" is a play, and its
    # title in capitals has no accent to tell the verb from the noun. After an
    # auxiliary it is the verb, and a meeting that happened is not a meetup.
    kept = _MET.sub(" ", kept)
    hay = kept.lower()
    for rx, cat, cased in _COMPILED_RULES:
        if rx.search(kept if cased else hay):
            return cat
    for rx, cat in _COMPILED_FALLBACK:
        if rx.search(hay):
            return cat
    return "autre"


#: What a long description says a ticketed show is, when its title is only a
#: name. classify() must not be given prose (see above); this is the one
#: question prose can answer, asked narrowly: stage or concert?
#:
#: On 31 Dec 2026 half of "Clubs & other" was tours sold through Fnac Spectacles
#: and titled with nothing but the performer: "Vianney", "Garou", "Haroun",
#: "Messmer". The title gives no kind, the keywords are the producer's name
#: and licence, the venue is an arena. The description says it in the first
#: paragraph every time: "l'humoriste revient avec un nouveau spectacle",
#: "son nouvel album", "en concert".
#:
#: Each word counts once however often it appears, so a comedian whose blurb
#: says "concert" as a joke does not become one. Weak words (0.5) are the ones
#: both kinds use: every show is a "spectacle", and comedians tour too.
_STAGE_WORDS: list[tuple[str, float]] = [
    (r"humoristes?", 2), (r"humour", 1.5), (r"one[- ]?(?:wo)?man[- ]?show", 2), (r"stand[- ]?up", 2),
    (r"seule?[- ]en[- ]scene", 2), (r"sketch(?:e?s)?", 2), (r"comedie musicale", 2),
    (r"comedies?", 1.5), (r"comedien(?:ne)?s?", 1.5), (r"piece(?: de theatre)?", 1.5),
    (r"theatre", 1), (r"mise en scene", 1.5), (r"metteu(?:r|se) en scene", 1.5),
    (r"magicien(?:ne)?s?", 2), (r"magie", 1.5), (r"mentalis(?:te|me)s?", 2),
    (r"hypno(?:se|tiseur|tiseuse)", 2), (r"cirque", 2), (r"acrobat(?:e|ie)s?", 1.5),
    (r"clowns?", 1.5), (r"marionnettes?", 2), (r"imitat(?:eur|rice|ions?)", 1.5),
    (r"rires?", 1), (r"drole", 1), (r"hilarant", 1), (r"spectacle", 0.5), (r"sur les planches", 1.5),
    (r"ballet", 1.5), (r"choregraph(?:e|ie|ies|ique)", 1), (r"danseu(?:r|se)s?", 1),
    (r"sur glace", 1.5), (r"illusionnistes?", 2), (r"conteu(?:r|se)", 1.5),
    # how a comedian's blurb talks
    (r"punchlines?", 1.5), (r"autoderision", 1.5), (r"blagues?", 1.5), (r"vannes", 1),
    # how a play's blurb talks: it tells a story, and says who wrote and staged it
    (r"raconte", 1), (r"recit", 1), (r"personnages?", 1), (r"compagnie", 1), (r"cie", 1),
    (r"dramaturg\w+", 1.5), (r"scenograph\w+", 1.5), (r"adaptation", 1), (r"monologue", 1.5),
    (r"tragedie", 1.5), (r"vaudeville", 1.5), (r"boulevard", 0.5), (r"burlesque", 1),
    (r"improvisation", 1), (r"l'histoire d", 1), (r"une histoire", 1), (r"texte", 0.5),
    # an opera is staged, however much orchestra its blurb has
    (r"operas?", 2.5), (r"lyrique", 1), (r"livret", 1.5), (r"operette", 2),
    # paper theatre for children, and the words of somebody telling a life
    (r"kamishibai", 2), (r"peripeties", 1), (r"epopee", 0.5),
]
_CONCERT_WORDS: list[tuple[str, float]] = [
    (r"en concert", 1), (r"concerts?", 2), (r"en live", 1.5), (r"albums?", 2),
    (r"chanteu(?:r|se)s?", 1.5), (r"chansons?", 1.5), (r"musiciens?", 1.5), (r"tubes?", 1.5),
    (r"hits?", 1), (r"singles?", 1.5), (r"disques?", 1.5), (r"orchestres?", 1.5),
    (r"symphoni(?:e|que)s?", 1.5), (r"philharmoni\w+", 1.5),
    (r"rappeu(?:r|se)s?", 1.5), (r"rap", 0.5), (r"rock", 0.5), (r"pop", 0.5), (r"jazz", 1.5),
    (r"reggae", 1.5), (r"electro", 1), (r"dj", 1), (r"guitar(?:e|iste)s?", 1.5),
    (r"pian(?:o|iste)s?", 1), (r"violon(?:s|iste|celle)?", 0.5), (r"tribute(?: band)?", 1.5),
    (r"auteur[- ]compositeur", 2), (r"interprete", 0.5), (r"voix", 0.5), (r"melodies?", 1),
    (r"tournees?", 0.5), (r"choristes?", 1.5), (r"ch(?:oe|œ)urs?", 1), (r"gospel", 1.5),
    # how a singer's tour is titled: "Best Of Tour 2028", "World Tour"
    (r"best of", 1), (r"(?:world|farewell|summer|acoustic|best of) tour", 1), (r"tour 20\d\d", 1.5),
    (r"repertoire", 1), (r"musique", 1), (r"musical(?:e|es|ux)?", 0.5), (r"groupe", 0.5),
    (r"festival", 0.5), (r"scene musicale", 1.5), (r"spotify", 1.5), (r"streams?", 1),
    # an evening of other people's hits: "les refrains que tout le monde chante"
    (r"refrains?", 1), (r"dancefloors?", 0.5), (r"playlists?", 0.5), (r"morceaux", 0.5),
]
_STAGE_RX = [(re.compile(rf"(?<![a-z]){w}(?![a-z])"), n) for w, n in _STAGE_WORDS]
_CONCERT_RX = [(re.compile(rf"(?<![a-z]){w}(?![a-z])"), n) for w, n in _CONCERT_WORDS]


#: "Pomelo sort de ses albums jeunesse": a picture book, not a record.
_NOT_A_RECORD = re.compile(r"albums? (?:jeunesse|illustres?|photos?|pour enfants|de bd)")


def stage_concert_scores(text: Optional[str]) -> tuple[float, float]:
    """How much a text talks like a stage show, and how much like a concert."""
    hay = _NOT_A_RECORD.sub(" ", strip_accents(text or "").lower())
    hay = hay.replace("comedie musicale", "comedie-musicale ").replace("comedie-musicale", "comedie musicale #")
    # Counted once: "comédie musicale" is not also a "comédie". A singer whose
    # blurb lists "films, séries, comédie musicale…" among the things she has
    # done was being filed as a play on the strength of that one phrase.
    musicals = hay.count("comedie musicale #")
    bare = hay.replace("comedie musicale #", " ")
    stage = sum(n for rx, n in _STAGE_RX if rx.search(bare)) + (2 if musicals else 0)
    concert = sum(n for rx, n in _CONCERT_RX if rx.search(bare))
    return stage, concert


def stage_or_concert(text: Optional[str]) -> Optional[str]:
    """"scene", "concert", or None when the text does not say clearly enough.

    Clear means a score of 2 (3 for a concert) and a lead of 1.5 over the
    other. Below that the caller keeps whatever it had, because a wrong tab is
    worse than "other".
    "Comédie musicale" is a stage show that happens to be sung, so its words
    are read as stage before the bare "musicale" can count for the concert.
    """
    if len(strip_accents(text or "")) < 40:
        return None
    stage, concert = stage_concert_scores(text)
    if stage >= 2 and stage - concert >= 1.5:
        return "scene"
    # A higher bar for the concert: a play about a singer uses every word a
    # concert does ("Et si je n'avais jamais rencontré Jacques Higelin").
    if concert >= 3 and concert - stage >= 1.5:
        return "concert"
    return None


# When a source hands us its OWN type label (nice.fr's "Exposition", "Concert",
# "Atelier"…), that's authoritative — trust it over any keyword guessing. Maps
# the type words French sources actually emit onto our categories. First hit
# wins, so order matters (concert before the generic checks).
_TYPE_TO_CAT: list[tuple[str, str]] = [
    ("exposition", "expo"), ("vernissage", "expo"),
    ("concert", "concert"), ("musique", "concert"), ("recital", "concert"),
    ("opera", "scene"), ("theatre", "scene"), ("spectacle", "scene"),
    ("cirque", "scene"), ("humour", "scene"), ("danse", "danse"),
    ("atelier", "atelier"), ("stage", "atelier"), ("masterclass", "atelier"),
    ("visite", "visite"), ("balade", "visite"), ("patrimoine", "visite"),
    ("conference", "atelier"), ("rencontre", "social"), ("lecture", "social"),
    ("brocante", "brocante"), ("vide-grenier", "brocante"), ("vide grenier", "brocante"),
    ("marche", "marche"), ("fete", "marche"), ("festin", "marche"),
    ("sport", "sport"), ("randonnee", "sport"),
    ("projection", "autre"), ("cinema", "autre"), ("film", "autre"),

    # --- English labels, for Explore Côte d'Azur ---
    #
    # That source publishes its taxonomy in English ("Exhibition Painting",
    # "Competitive sport Ski", "One man Show / One woman show Comic") and was
    # being sent through classify(), whose patterns are French. Some labels
    # matched anyway, many did not, and the result was inconsistent in a way a
    # reader could see: "Traditional festival" landed in markets & fêtes while
    # "Traditional festival Christmas" landed in the catch-all, and "Show
    # Singing/Song" ended up filed as a market.
    #
    # ORDER IS LOAD-BEARING, as above: the first substring match wins, so every
    # compound label sits above the bare word it contains. "One man show" must
    # beat "show"; "show dance" and "show singing" must beat it too, because the
    # second word is the one that says what the evening actually is.
    ("one man show", "scene"), ("one woman show", "scene"),
    ("dance", "danse"),
    ("singing", "concert"), ("song", "concert"), ("music", "concert"),
    ("exhibition", "expo"),
    ("traditional festival", "marche"), ("carnival", "marche"),
    ("christmas", "marche"), ("procession", "marche"),
    ("fair or show", "marche"), ("trade fair", "marche"),
    ("comic", "scene"), ("show", "scene"),
    # "sport" above already catches "Water sports", "Winter sports" and
    # "Competitive sport Ball sports"; these are the ones that name the
    # discipline without the word.
    ("ski", "sport"), ("climbing", "sport"), ("surfing", "sport"),
    ("skating", "sport"), ("cycling", "sport"), ("running", "sport"),
    ("heritage", "visite"), ("discovery", "visite"),
    # Deliberately NOT mapped: "Festival" on its own (it says nothing about what
    # kind), "Theme evenings DJ", "Flowers plants". Those fall through to
    # classify(), which reads the title and does better with them than a guess
    # from the label would.
]


def category_from_type(type_label: Optional[str]) -> Optional[str]:
    """Map a source's own type label to a category, or None if unrecognised."""
    t = strip_accents(type_label or "").lower()
    if not t:
        return None
    for kw, cat in _TYPE_TO_CAT:
        if kw in t:
            return cat
    return None


# ------------------------------------------------------------------- towns

# The 06 communes we care about, plus common spelling variants seen in the wild.
_TOWN_CANON = {
    # Added 30 Dec 2026. Every one of these was already in the feed under two or
    # more spellings, and because canon_town falls through to the raw string
    # when the slug is unknown, each spelling became its own entry in the town
    # browse list. Mandelieu-la-Napoule was in it FOUR times — "MANDELIEU-LA
    # NAPOULE", "Mandelieu-la-Napoule", "mandelieu la napoule", "Mandelieu La
    # Napoule" — splitting 18 events into four entries that each looked nearly
    # empty, which is what made the list look padded. The slugs already matched;
    # only the map was missing them.
    "mandelieu-la-napoule": "Mandelieu-la-Napoule", "mandelieu": "Mandelieu-la-Napoule",
    "villeneuve-loubet": "Villeneuve-Loubet", "pegomas": "Pégomas",
    "le-cannet": "Le Cannet", "biot": "Biot", "valbonne": "Valbonne",
    "mouans-sartoux": "Mouans-Sartoux", "mougins": "Mougins", "opio": "Opio",
    "vallauris": "Vallauris", "gattieres": "Gattières", "gilette": "Gilette",
    "cantaron": "Cantaron", "le-rouret": "Le Rouret", "marie": "Marie",
    "la-tour": "La Tour", "theoule-sur-mer": "Théoule-sur-Mer",
    "saint-etienne-de-tinee": "Saint-Étienne-de-Tinée",
    "saint-dalmas-le-selvage": "Saint-Dalmas-le-Selvage",
    "la-bollene-vesubie": "La Bollène-Vésubie",
    # A district of Cannes, not a commune of its own.
    "cannes-la-bocca": "Cannes", "la-bocca": "Cannes",
    "nice": "Nice", "beaulieu-sur-mer": "Beaulieu-sur-Mer", "beaulieu": "Beaulieu-sur-Mer",
    "villefranche-sur-mer": "Villefranche-sur-Mer", "villefranche": "Villefranche-sur-Mer",
    "eze": "Èze", "eze-village": "Èze", "eze-sur-mer": "Èze",
    "cap-d-ail": "Cap-d'Ail", "cap-dail": "Cap-d'Ail",
    "saint-jean-cap-ferrat": "Saint-Jean-Cap-Ferrat", "st-jean-cap-ferrat": "Saint-Jean-Cap-Ferrat",
    "cagnes-sur-mer": "Cagnes-sur-Mer", "saint-laurent-du-var": "Saint-Laurent-du-Var",
    "st-laurent-du-var": "Saint-Laurent-du-Var", "vence": "Vence",
    "saint-paul-de-vence": "Saint-Paul-de-Vence", "st-paul-de-vence": "Saint-Paul-de-Vence",
    "antibes": "Antibes", "juan-les-pins": "Antibes", "cannes": "Cannes", "menton": "Menton",
    "grasse": "Grasse", "monaco": "Monaco", "beausoleil": "Beausoleil",
    "roquebrune-cap-martin": "Roquebrune-Cap-Martin", "la-turbie": "La Turbie",
    "tourrette-levens": "Tourrette-Levens", "luceram": "Lucéram", "sospel": "Sospel",
    "saint-martin-vesubie": "Saint-Martin-Vésubie", "levens": "Levens", "valdeblore": "Valdeblore",
    "la-gaude": "La Gaude", "castagniers": "Castagniers", "gourdon": "Gourdon",
    "roubion": "Roubion", "consegudes": "Conségudes", "cabris": "Cabris",
    "auribeau-sur-siagne": "Auribeau-sur-Siagne", "saint-vallier-de-thiey": "Saint-Vallier-de-Thiey",
    "la-trinite": "La Trinité", "drap": "Drap", "carros": "Carros", "colomars": "Colomars",
    "falicon": "Falicon", "aspremont": "Aspremont", "isola": "Isola", "isola-2000": "Isola 2000",
    "auron": "Auron", "la-colmiane": "La Colmiane", "roquebilliere": "Roquebillière",
    "saint-jeannet": "Saint-Jeannet", "le-broc": "Le Broc", "belvedere": "Belvédère",
    "tende": "Tende", "saint-dalmas-de-tende": "Tende",   # hamlet of Tende
}

# Postcode -> town, used when a source gives us a code but a vague place name.
_CP_HINT = {
    "06000": "Nice", "06100": "Nice", "06200": "Nice", "06300": "Nice",
    "06310": "Beaulieu-sur-Mer", "06230": "Villefranche-sur-Mer", "06360": "Èze",
    "06320": "Cap-d'Ail", "06800": "Cagnes-sur-Mer", "06700": "Saint-Laurent-du-Var",
    "06140": "Vence", "06600": "Antibes", "06400": "Cannes", "06500": "Menton",
    "06130": "Grasse", "06690": "Tourrette-Levens", "06440": "Lucéram", "06380": "Sospel",
    "06450": "Saint-Martin-Vésubie", "06670": "Castagniers", "06620": "Gourdon",
    "06420": "Roubion", "06510": "Conségudes", "06530": "Cabris",
    "06810": "Auribeau-sur-Siagne", "06460": "Saint-Vallier-de-Thiey", "06610": "La Gaude",
    "06570": "Saint-Paul-de-Vence",
}


#: Places that are not in the Alpes-Maritimes and keep arriving anyway. Mostly
#: Eventbrite, whose /d/france--nice/ feeds are a search and not a boundary: on
#: 30 Dec 2026 the site was carrying a New Year gala in Alba, a Befana cabaret
#: in La Loggia, shows in Torino, art dating in Milano and a wedding fair in
#: Sanremo, and Torino, Milano and Sanremo were listed in the site's own list of
#: browsable Alpes-Maritimes towns. Deliberately a short, explicit deny list and
#: NOT a whitelist of known communes: the 06 has 163 of them, _TOWN_CANON knows
#: a fraction, and a whitelist would quietly delete real events in real villages.
OUT_OF_AREA = {
    # Italy
    "torino", "turin", "milano", "milan", "sanremo", "san-remo", "alba",
    "la-loggia", "cuneo", "genova", "ventimiglia", "bordighera", "imperia",
    # France, but not the 06
    "gap", "veynes", "aix-en-provence", "aubagne", "marseille", "toulon",
    "avignon", "digne-les-bains", "manosque", "briancon",
}


def out_of_area(town: Optional[str]) -> bool:
    """True when a town is plainly outside the département this site covers."""
    return bool(town) and slugify(town) in OUT_OF_AREA


#: Names on that list that a bar or a shop in Nice could carry as well.
_ALSO_A_NAME = {"alba", "gap", "milan"}


def names_a_town_elsewhere(place: Optional[str]) -> bool:
    """True when a place written as free text names a town outside the
    département and none inside it: "Aix-en-Provence, France", "Salle des
    fêtes, Marseille".

    A calendar that gives only that as its location has no postcode to go by,
    and the event then takes the calendar's own town: a swing festival in Aix
    was listed in Nice for a month. A name that is also a shop's does not
    count when it stands first or alone, where a venue's name goes."""
    parts = [p.strip() for p in re.split(r"[,\n]", place or "") if p.strip()]
    if not parts or any(is_town(p) for p in parts):
        return False
    return any(out_of_area(p) and (i > 0 or slugify(p) not in _ALSO_A_NAME)
               for i, p in enumerate(parts))


def canon_town(raw: Optional[str], postcode: Optional[str] = None) -> str:
    """Map messy town strings onto one canonical spelling.

    `raw` may itself be a bare postcode — the tango source hands us those.
    """
    if raw:
        hit = _TOWN_CANON.get(slugify(raw))
        if hit:
            return hit
        if re.fullmatch(r"\d{5}", raw.strip()):     # raw is really a postcode
            postcode = postcode or raw.strip()
    if postcode:
        hit = _CP_HINT.get(str(postcode).strip()[:5])
        if hit:
            return hit
    return (raw or "").strip() or "Unknown"


def is_town(raw: Optional[str]) -> bool:
    """Is this string the name of a town we know, rather than anything else?

    `canon_town` cannot answer this: it echoes back whatever it does not
    recognise, so it is truthy for every venue name ever written.
    """
    return bool(raw) and slugify(raw) in _TOWN_CANON


# ------------------------------------------------------------------- dates

_FR_MONTHS = {
    "janvier": 1, "fevrier": 2, "février": 2, "mars": 3, "avril": 4, "mai": 5, "juin": 6,
    "juillet": 7, "aout": 8, "août": 8, "septembre": 9, "octobre": 10,
    "novembre": 11, "decembre": 12, "décembre": 12,
}
_EN_MONTHS = {
    "january": 1, "february": 2, "march": 3, "april": 4, "may": 5, "june": 6, "july": 7,
    "august": 8, "september": 9, "october": 10, "november": 11, "december": 12,
    "jan": 1, "feb": 2, "mar": 3, "apr": 4, "jun": 6, "jul": 7, "aug": 8,
    "sep": 9, "sept": 9, "oct": 10, "nov": 11, "dec": 12,
}
_MONTHS = {**_FR_MONTHS, **_EN_MONTHS}


def parse_date(text: str, default_year: Optional[int] = None) -> Optional[date]:
    """Parse the date shapes our sources actually emit.

    Handles: 2026-07-18 | 20260718 | 18/07/2026 | '18 Juillet 2026' | '18 juillet'
    | 'Sat, 11 Jul' | '11 July 2026'. Returns None rather than guessing wildly.
    """
    if not text:
        return None
    s = str(text).strip()

    m = re.search(r"(?<!\d)(\d{4})-(\d{2})-(\d{2})(?!\d)", s)
    if m:
        return _safe_date(int(m[1]), int(m[2]), int(m[3]))

    m = re.fullmatch(r"(\d{4})(\d{2})(\d{2})", s)  # WP ACF: 20260718
    if m:
        return _safe_date(int(m[1]), int(m[2]), int(m[3]))

    m = re.search(r"\b(\d{1,2})[/.](\d{1,2})[/.](\d{4})\b", s)
    if m:
        return _safe_date(int(m[3]), int(m[2]), int(m[1]))

    # "18 Juillet 2026" / "11 July" / "Sat, 11 Jul"
    m = re.search(r"\b(\d{1,2})(?:er)?\s+([A-Za-zÀ-ÿ]+)\.?(?:\s+(\d{4}))?", s)
    if m:
        mon = _MONTHS.get(m[2].lower().strip("."))
        if mon:
            year = int(m[3]) if m[3] else (default_year or _rolling_year(mon))
            return _safe_date(year, mon, int(m[1]))

    # "July 11, 2026"
    m = re.search(r"\b([A-Za-zÀ-ÿ]+)\.?\s+(\d{1,2})(?:,)?(?:\s+(\d{4}))?", s)
    if m:
        mon = _MONTHS.get(m[1].lower().strip("."))
        if mon:
            year = int(m[3]) if m[3] else (default_year or _rolling_year(mon))
            return _safe_date(year, mon, int(m[2]))
    return None


def _safe_date(y: int, m: int, d: int) -> Optional[date]:
    try:
        return date(y, m, d)
    except ValueError:
        return None


def _rolling_year(month: int) -> int:
    """A bare '2 August' means the next one, not one in the past."""
    today = date.today()
    return today.year if month >= today.month else today.year + 1


#: An ISO 8601 timestamp, anchored at the start of the string.
#:
#: This has to be tried BEFORE the loose patterns below, and getting that order
#: wrong cost us every Meetup start time for months. In "2026-09-07T19:00:00+02:00"
#: the generic `\b(\d{1,2})\s*[h:]` never sees the 19: `\b` wants a word boundary
#: before the hour and the "T" glues "07" to "19", so there is none. The scan runs
#: past it and matches the first hour-like pair that DOES sit on a boundary, which
#: is the "00:00" of the seconds and offset. parse_time then returned a confident
#: "00:00", _row_to_dict read that as "time unknown" and nulled it, and a time the
#: source had stated plainly became a blank on the page. 106 of 116 Meetup events
#: on the 2026-09-07 build.
_ISO_DT = re.compile(r"^\s*\d{4}-\d{2}-\d{2}[t ](\d{2}):(\d{2})")


def parse_time(text: Optional[str]) -> Optional[str]:
    """'19h30' | '19:30' | '7:00pm' | '2026-09-07T19:00:00+02:00' -> '19:30'."""
    if not text:
        return None
    s = str(text).strip().lower()

    # Take the wall clock exactly as written. The offset is already local (these
    # feeds publish Europe/Paris), so converting would shift every time by two
    # hours in summer — which is precisely the openagenda bug of 28 Aug 2026.
    m = _ISO_DT.match(s)
    if m:
        return f"{m[1]}:{m[2]}"

    m = re.search(r"\b(\d{1,2})\s*[:.]?\s*(\d{2})?\s*(am|pm)\b", s)
    if m:
        h = int(m[1]) % 12
        if m[3] == "pm":
            h += 12
        return f"{h:02d}:{int(m[2] or 0):02d}"

    m = re.search(r"\b(\d{1,2})\s*[h:]\s*(\d{2})?", s)
    if m:
        h, mi = int(m[1]), int(m[2] or 0)
        if 0 <= h <= 23 and 0 <= mi <= 59:
            return f"{h:02d}:{mi:02d}"
    return None


#: Weekday names we accept, mapped to Python's Monday=0 numbering.
_WEEKDAY_NAMES = {
    "monday": 0, "lundi": 0,
    "tuesday": 1, "mardi": 1,
    "wednesday": 2, "mercredi": 2,
    "thursday": 3, "jeudi": 3,
    "friday": 4, "vendredi": 4,
    "saturday": 5, "samedi": 5,
    "sunday": 6, "dimanche": 6,
}

#: "every Wednesday", "tous les mercredis", "chaque jeudi et vendredi".
#:
#: Deliberately narrow. It requires an explicit recurrence word, so a note that
#: merely mentions a day ("book by Friday", "closed on Mondays") is not swept up.
_WEEKLY = re.compile(
    r"\b(?:every|each|tous\s+les|toutes\s+les|chaque)\s+"
    r"((?:%s)s?(?:\s*(?:,|and|et|&)\s*(?:%s)s?)*)\b"
    % ("|".join(_WEEKDAY_NAMES), "|".join(_WEEKDAY_NAMES)),
    re.I,
)


def weekly_weekdays(*texts: Optional[str]) -> list[int]:
    """Weekdays a listing says it repeats on, Monday=0. Empty when it says none.

    Some sources describe a weekly series in prose and then hand us a single row
    spanning the whole run: explorenicecotedazur published "Club Sonore" as
    2026-08-05 to 2026-09-24 with "Every Wednesday" in the description and no
    structured recurrence anywhere. A 51-day span with the weekday buried in a
    sentence renders as a listing that is on every day for seven weeks, so the
    site showed a Wednesday beach party on a Monday. Reading the sentence is the
    only signal these rows carry.

    Returns [] rather than None so callers can treat "no recurrence stated" and
    "not weekly" the same way.
    """
    out: set[int] = set()
    for t in texts:
        if not t:
            continue
        for m in _WEEKLY.finditer(str(t)):
            for name in re.findall(r"[a-zéû]+", m[1], re.I):
                n = _WEEKDAY_NAMES.get(name.lower().rstrip("s"))
                if n is None:                      # "and"/"et", or a plural we
                    n = _WEEKDAY_NAMES.get(name.lower())   # already trimmed
                if n is not None:
                    out.add(n)
    return sorted(out)


# ------------------------------------------------------------------- event

#: Badges a source bolts onto a title that must not change the event's identity.
#:
#: Matched against the SLUG, i.e. after accents are stripped and everything is
#: lowercased, so one bare stem covers every spelling. That is load-bearing for
#: the cancellation words: the tango agenda writes "(ANNULEE) MILONGA …", and the
#: old pattern looked for the accented "annulé" with a closing word boundary, so
#: it matched neither ANNULEE (no accent) nor Annulée (the trailing e kills the
#: boundary). It had therefore never matched a real cancellation.
#:
#: The cost of that was the Casita incident of 6 August 2026, twice over. A
#: cancelled event is RETITLED by its calendar rather than deleted, so with the
#: marker left in the key it fingerprinted as a DIFFERENT event, landed as a
#: second row, and the original stayed in the feed advertised as on — next to the
#: struck-through one. cancellations.py can only flag what it is given; if the
#: two rows never merge, flagging one of them does not help anybody.
_NOISE = re.compile(
    r"\b(gratuit|free|nouveau|new|complet|sold ?out|annul\w*|cancell?ed)\b")


def _title_key(title: str) -> str:
    """Normalised title for dedup: strip badges, punctuation, accents, articles."""
    t = slugify(title or "").replace("-", " ")
    t = _NOISE.sub(" ", t)
    t = re.sub(r"\b(le|la|les|l|du|de|des|un|une|the|a|of|at|au|aux)\b", " ", t)
    return re.sub(r"[\s-]+", "-", t).strip("-")


#: A URL has to be a URL. One row in the feed on 30 Dec 2026 read
#: "classeur a ete ouvert en mode Lecture seuleEnvoyer des commentaires
#: https://animanice.notre-billetterie.fr/billets?..." — a spreadsheet's UI text
#: scraped into the link field, with the real ticketing link buried in the
#: middle of it. The submissions table has enforced exactly this shape since
#: migration 003; the model never did.
_URL_SHAPE = re.compile(r"^https?://[^\s]+$", re.I)
_URL_INSIDE = re.compile(r"https?://[^\s]+", re.I)


def clean_url(raw: Optional[str]) -> Optional[str]:
    """A well-formed http(s) URL, recovered from junk around it, or None."""
    if not raw:
        return None
    u = str(raw).strip()
    if _URL_SHAPE.match(u):
        return u
    found = _URL_INSIDE.search(u)
    return found.group(0) if found else None


@dataclass
class Event:
    title: str
    start: date
    town: str
    source: str
    end: Optional[date] = None
    time: Optional[str] = None
    venue: Optional[str] = None
    category: str = "autre"
    url: Optional[str] = None
    note: Optional[str] = None
    price: Optional[str] = None
    free: bool = False
    image: Optional[str] = None
    outdoor: bool = False
    #: Zoom calls, webinars, "[En ligne]" replays. They come back from Meetup's
    #: location search even though they have no connection to Nice whatsoever —
    #: a Lyon meetup restreamed online is not an event in Nice. Kept rather than
    #: dropped so a visitor can opt into them, but hidden by default.
    online: bool = False
    submitted_by: Optional[str] = None      # set for community submissions
    approved: bool = True                   # submissions land False until reviewed
    #: {"2026-12-27": ["17:30"]}: every single performance, when the source states
    #: them. `start`/`end` alone say a show is on every day in between.
    showtimes: Optional[dict] = None
    #: The source's full text, one paragraph per line (describe.from_html).
    #: `note` stays the short blurb the list is made from; this is what the
    #: event page shows. Neither is cleaned here: describe.py does that at
    #: build time, so a better rule reaches every row already stored.
    description: Optional[str] = None
    #: The venue's street address, when the source states one apart from its name.
    #: Not stored with the event: it says where the VENUE is, so db.py keeps it
    #: once per venue, for the map.
    address: Optional[str] = None
    fingerprint: str = field(default="", init=False)

    def __post_init__(self) -> None:
        self.url = clean_url(self.url)
        if isinstance(self.start, datetime):
            self.start = self.start.date()
        if isinstance(self.end, datetime):
            self.end = self.end.date()
        if self.end and self.end < self.start:
            self.end = None
        self.title = re.sub(r"\s+", " ", (self.title or "").strip())
        self.town = canon_town(self.town)
        if self.category not in CATEGORIES:
            self.category = classify(self.title, self.note, self.venue)
        self.fingerprint = self._fingerprint()

    def _fingerprint(self) -> str:
        """Same event from two sources must collide here.

        Deliberately excludes venue and url: sources disagree on venue wording
        ('Théâtre de Verdure' vs 'Theatre de Verdure, Nice') and always disagree
        on url. Title+date+town is the stable core.
        """
        raw = f"{_title_key(self.title)}|{self.start.isoformat()}|{slugify(self.town)}"
        return hashlib.sha1(raw.encode("utf-8")).hexdigest()[:16]

    @property
    def is_multiday(self) -> bool:
        return bool(self.end and self.end != self.start)

    def to_row(self) -> dict:
        d = asdict(self)
        d["start"] = self.start.isoformat()
        d["end"] = self.end.isoformat() if self.end else None
        d["fingerprint"] = self.fingerprint
        return d
