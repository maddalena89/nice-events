"""Who an event is for, kept apart from what kind of event it is.

The categories say what something IS: a concert, an exhibition, a guided visit.
They cannot also say who it suits, and trying to make them do both is how one
of them came to be called "Social & expat" — a kind of evening and a kind of
person in the same box. Someone with a six-year-old, or without much French, or
who has never danced a step, is asking a question that cuts across every
category at once, and the only way to ask it was to type it into the search box
and hope the organiser had used the same word.

So this adds a second, short list beside the categories. An event can carry any
of these, whatever its category:

    family     children are who it is for, or are plainly welcome
    english    it happens in English, or says English speakers can follow it
    beginner   it says you need no experience

Three, on purpose. Each one is a question people actually arrive with, and each
can be read from the listing's own words. Anything that would need a guess
(wheelchair access, "good for a date") is not here: a filter that is right half
the time is worse than no filter.

Built to under-claim, like everything else that reads free text on this site.
A label that is missing costs nothing — the event is still listed, still found
by its category and by search. A label that is wrong sends a family to a show
that is not for children. So every pattern needs wording an organiser only uses
when they mean it, and a clear contrary signal ("interdit aux moins de 16 ans",
"advanced") takes the label away again.
"""
from __future__ import annotations

import re
from typing import Optional

from .models import strip_accents

#: What the page calls each one. Order is the order they are shown in.
AUDIENCES = {
    "family": "Family",
    "english": "In English",
    "beginner": "Beginners welcome",
}

# All patterns are matched against accent-stripped, lower-cased text.

# ------------------------------------------------------------------ family
# The bare word "famille" is NOT here, and that is the whole lesson of the first
# pass: half the stand-up bill in Nice "parle de sa famille", an exhibition is
# called "Photo de famille", a conference is about "violences intra familiales".
# What counts is the organiser saying who should come — "en famille", "pour
# toute la famille", "spectacle familial", "jeune public", "for kids" — or
# giving an age to start from.
_FAMILY = re.compile(
    r"jeune public|tout public des \d|(?<!en couple, )(?<!en couple ou )\ben famille\b|"
    r"pour (?:toute )?la famille|"
    r"(?:spectacle|public|conte|concert|atelier|jeux?|film|moment|sortie|comedie|cinema|cine|show|"
    r"rendez-vous|evenement|animation|fete|bal|loto|visite|parcours|balade|randonnee|activite)s?"
    r"(?: musical| musicale)? familia(?:l|le|ux|les)\b|"
    r"(?:^|[.!?·]\s*)familial\s*[.,·]|"
    r"family[- ]friendly|for (?:the )?(?:whole|entire|all the) family|"
    r"\bfamily (?:tour|show|workshop|day|event|activity|activities|concert|trail|fun|outing|visit|"
    r"screening|film|morning|afternoon)s?\b|"
    r"\b(?:for|delight) (?:children and )?families\b|\bfamilies (?:welcome|with)\b|"
    r"(?<!just )(?<!only )(?<!not )\bfor (?:all )?(?:the )?(?:children|kids|babies|toddlers|little ones)\b|"
    r"\bchildren['’]?s (?!hospital)\w+|\bchildren (?:and (?:their )?(?:parents|families)|welcome|aged|participating)|"
    r"\bkids\b|\btoddlers\b|\bbaby readers?\b|"
    r"pour (?:les )?(?:enfants|petits|tout-petits|bebes)|(?:aux|vos|des|les) tout[- ]petits\b|"
    r"\bbebes? lecteurs?\b|parents?[- /]enfants?|parent[- ]child|"
    r"(?:atelier|stage|spectacle|visite|conte|contes|lecture|cine|cinema|gouter|chasse|jeu|jeux|"
    r"animation|activite|cours|eveil|theatre|concert)s? (?:pour |des |d')?enfants?\b|"
    r"\benfants? (?:de \d|des \d|a partir de|et (?:leurs )?parents|bienvenus|accompagnes)|"
    r"(?:spectacle|theatre|conte|atelier)s?(?: \w+)?(?: de| et| -| –| avec)? marionnettes?\b|"
    r"^\s*marionnettes?\b|\bguignol\b|chasse aux? (?:oeufs|tresors?)|"
    r"\bheure du conte\b|storytime|story time"
)
#: "dès 4 ans", "à partir de 6 ans", "from age 5", "ages 3-8", "3 ans et +".
#: Matched on text that still has its accents, because the accent is the whole
#: difference between "dès 10 ans" (from the age of ten) and "des 10 ans de la
#: compagnie" (the company's tenth birthday).
_AGE = re.compile(
    r"(?:dès|à partir de|a partir de|from age|ages?|aged)\s*(\d{1,2})\s*"
    r"(ans|mois|years?|yrs?|months?|\+|and (?:up|over)|-\s*\d{1,2})"
    r"|\b(\d{1,2})\s*(ans) et (?:\+|plus)"
    r"|\b(?:de\s+)?(\d{1,2})\s*(?:[-/]|à|a)\s*\d{1,2}\s*(ans|mois)\b"
)
#: The oldest starting age that still reads as "for children". "Dès 14 ans" is
#: a warning about the content, not an invitation to bring a child.
_CHILD_AGE_MAX = 10
_NOT_FAMILY = re.compile(
    r"interdit aux (?:moins|mineurs)|deconseille aux (?:moins|enfants)|reserve aux adultes|"
    r"public averti|adults? only|\b1[68]\s*\+|\+\s*1[68]\b|over 1[68]s?\b|pour adultes\b|adultes uniquement|"
    r"moins de 1[2-8] ans non admis|burlesque|speed dating"
)

# ------------------------------------------------------------------ english
_ENGLISH = re.compile(
    r"\bin english\b|\ben anglais\b|english[- ]speak|english[- ]friendly|english[- ]language|"
    r"\banglophones?\b|english (?:conversation|comedy|stand[- ]?up|quiz|tour|book club|speaking|practice)|"
    r"\bexpats?\b|language exchange|echange linguistique|\bfranglish\b|"
    r"guided (?:tour|visit) in english|visite (?:guidee )?en anglais|"
    r"\bbiling(?:ue|ual)\b|francais\s*[/&-]\s*anglais|anglais\s*[/&-]\s*francais|\bfr\s*/\s*en\b|\ben\s*/\s*fr\b"
)
#: Sources whose text is the organiser's own wording. If one of these writes a
#: listing in English, the evening is in English: nobody advertises a French
#: evening to French speakers in English. Three sources are deliberately NOT
#: here. Explore Côte d'Azur is the tourist office's translated site, so every
#: Niçois village fête arrives with an English title and is not in English at
#: all. The hand-written seed list and the submission form are in English
#: because this site is, which says nothing about the event; those still earn
#: the label the ordinary way, by saying "in English".
_OWN_WORDS_SOURCES = {"meetup", "eventbrite"}
_EN_WORDS = set(
    "the and for with your you our are this that from will have join us all welcome meet "
    "what who how more about into come bring free every new people group event night "
    "learn practice speaking friends weekly session open everyone".split())
_FR_WORDS = set(
    "le la les des une un et pour avec vous nous votre notre est sont dans sur ce cette "
    "qui que au aux du en ou par plus tous toutes venez soiree rencontre entre ouvert "
    "gratuit chez autour apres avant".split())

# ----------------------------------------------------------------- beginner
_BEGINNER = re.compile(
    r"debutants?\b|\bbeginners?\b|\binitiation\b(?! ?/ ?discovery)|tous niveaux|tout niveau|all levels|every level|"
    r"any level|no experience|sans experience|aucune experience|aucun niveau requis|"
    r"niveau debutant|first[- ]timers?|\bnewcomers? welcome|never (?:danced|tried|played)|"
    r"jamais (?:danse|essaye|pratique)|cours d'essai|free trial class|taster (?:class|session)|"
    r"ouvert a tous les niveaux"
)
_NOT_BEGINNER = re.compile(
    r"\badvanced\b|\bavance[es]?\b|niveau (?:intermediaire|confirme)|\bconfirmes?\b|"
    r"intermediate (?:and|&|/) advanced|non[- ]debutants?|pas pour (?:les )?debutants|not for beginners|"
    r"hors debutants?|faux[- ]debutants?"
)


def _lang_is_english(text: str) -> bool:
    """A rough read of which language a listing is written in. Needs a clear
    margin and enough words to judge, and returns False when it cannot tell."""
    words = re.findall(r"[a-z']+", text)
    if len(words) < 6:
        return False
    en = sum(1 for w in words if w in _EN_WORDS)
    fr = sum(1 for w in words if w in _FR_WORDS)
    return en >= 3 and en >= 3 * max(fr, 1) - 1 and fr <= 2


def audiences(title: Optional[str], note: Optional[str] = None,
              source: Optional[str] = None) -> list[str]:
    """The audience labels a listing earns, in display order. `note` should be
    the FULL description, not the shortened one the page prints: "débutants
    bienvenus" is usually in the last line."""
    t = strip_accents(title or "").lower()
    n = strip_accents(note or "").lower()
    both = f"{t} \n {n}"
    out: list[str] = []

    # Family. A stated age decides it either way when there is one. Months
    # ("dès 18 mois") are always young, whatever the number.
    young = old_only = False
    raw = f"{title or ''} \n {note or ''}".lower()
    found = [(int(a or c or e), (b or d or f)) for a, b, c, d, e, f in _AGE.findall(raw)]
    if found:
        young = any(u.startswith("mo") or n <= _CHILD_AGE_MAX for n, u in found)
        old_only = not young
    if not _NOT_FAMILY.search(both) and not old_only and (young or _FAMILY.search(both)):
        out.append("family")

    # English.
    src = (source or "").split(":")[0]
    if _ENGLISH.search(both) or (src in _OWN_WORDS_SOURCES and _lang_is_english(both)):
        out.append("english")

    # Beginners. The title can veto on its own ("Advanced tango technique"); a
    # note may mention an advanced class as well as the beginners' one.
    if _BEGINNER.search(both) and not _NOT_BEGINNER.search(t):
        if _BEGINNER.search(t) or not _NOT_BEGINNER.search(n) or re.search(
                r"debutants? (?:bienvenus?|acceptes?)|beginners? welcome|tous niveaux|all levels", n):
            out.append("beginner")
    return out
