"""The description as a reader should meet it.

The listings carry a one-line description already — the median is 108
characters, so nothing here shortens anything. What they carry instead is the
shape of wherever they were scraped from: a keyword dump in front of the real
sentence, a word welded to the previous full stop, and a line that only repeats
what the row already says.

That did not matter much while a description only appeared once you had opened
an event. It matters now that the first line shows in the list.

The rule this module learned the hard way: never leave a row with nothing. A
first pass threw away every short label — and took "Magie / Mentalisme",
"Improvisation" and "Comédie / Café-théâtre / Boulevard" with it, which were
the only words on those rows saying what kind of evening it was. A label is
only noise when it sits in FRONT of a real sentence, or when the row already
carries the same words in its title, its town or its category chip. On its own
it is the description.
"""
from __future__ import annotations

import re
import unicodedata

# Words that tell you a human wrote a sentence rather than listing keywords.
# Both languages, because about a third of the feed is in English.
_GLUE = set("""
le la les un une des du de au aux et ou a à dans sur sous pour par avec sans
chez vers entre depuis votre vos notre nos leur leurs ce cet cette ces son sa
ses qui que quoi dont où est sont sera seront fait font vient viennent venez
découvrez partagez retrouvez plus tout tous toute toutes
the a an and or of in on at for with to from by this that these those is are
was were be been will shall can may you your our their its his her come join
""".split())

_SENTENCEY = re.compile(r"[.!?:;…]")

# Scaffolding from the source's own page, not a description: a navigation
# bracket, a markdown bullet, a run of decorative punctuation.
_NAV = re.compile(r"^\s*[*\-\u2022]*\s*\[[^\]]{0,80}\]\s*")
_STARS = re.compile(r"\*+")
_BULLET = re.compile(r"^\s*[*\-\u2022\u25ba\u27a4]+\s*")
# A word welded to the full stop before it: "Jean Chris.Une bimbo",
# "entracte.« Giselle »". Two letters before the stop, or this takes a dotted
# acronym apart one letter at a time and publishes "C. A. L. M".
_GLUED = re.compile(r"([A-Za-zÀ-ÿ]{2}[.!?])([A-ZÀ-ÝŒÆ«\u201c])")
_SPACES = re.compile(r"\s+")
# The site's own addition, appended after the source's text. Never dropped: it
# is the only place a reader is told the other dates of a repeating event.
# site.py appends "Also on 5 Jan, 6 Jan"; details.py appends "also 21:00".
# This only works because tidy() now runs AFTER both of them.
_OURS = re.compile(r"^(also|aussi)\b", re.I)
# A clause that opens on one of these is the second half of a sentence whose
# first half we were about to throw away: "Decibels Productions · et Jefe
# Productions." Dropping the first leaves the row starting on "et".
_CONTINUES = re.compile(r"^(et|ou|avec|and|or|with|en accord avec|&)\b", re.I)


def _fold(s: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFD", s.lower())
                   if unicodedata.category(c) != "Mn")


def _words(s: str) -> list[str]:
    return [w for w in re.split(r"[^\w\u00c0-\u00ff]+", _fold(s)) if w]


def says_nothing(seg: str) -> bool:
    """True when a segment is keywords rather than a sentence.

    The test is deliberately narrow: a segment with any ordinary joining word
    in it, or any sentence punctuation, is left alone, so "Entre virtuosité
    fulgurante et puissance symphonique" (no verb, but a real line) survives on
    its "et", and "Commissariat : François Cheval" survives on its colon.

    Saying nothing is not on its own a reason to drop a segment — see tidy().
    It is a reason to prefer a real sentence standing next to it.
    """
    w = _words(seg)
    if not w:
        return True
    if _SENTENCEY.search(seg):
        return False
    return len(w) <= 6 and not any(x in _GLUE for x in w)


def _content(s: str) -> set[str]:
    """The words that carry the meaning: no articles, no prepositions."""
    return {w for w in _words(s) if w not in _GLUE and len(w) > 2}


def echoes_title(seg: str, title: str) -> bool:
    """True when the segment adds nothing the title has not already said.

    Only when it adds NOTHING. An earlier version dropped any short segment
    containing the title, which threw away "Concert de jazz" under a title of
    "Jazz" — the word the reader actually wanted.
    """
    s, t = _fold(seg).strip(" .·-"), _fold(title or "").strip(" .·-")
    if not s or not t:
        return False
    mine = _content(seg)
    if not mine:                       # nothing to compare: a stray letter or digit
        return False
    return s == t or not (mine - _content(title))


def _segments(s: str) -> list[str]:
    """Split a feed's clause list, but only when that is what it is.

    " · " is a separator in "Visite guidée · Arpentons l'ancienne avenue". It
    is NOT a separator in "la promesse du G · I · R · A · F · E", nor in the
    inclusive spelling "les habitant · e · s de Mougins" — and splitting those
    deletes the acronym a letter at a time. One piece shorter than two
    characters is enough to say the dots are part of the words.
    """
    parts = [p.strip(" ·-–—") for p in s.split(" · ")]
    parts = [p for p in parts if p]
    if len(parts) > 1 and any(len(p) < 2 for p in parts):
        # Put the dots back the way the source wrote them. Upstream spaced them
        # out, which is what made them look like separators; "G·I·R·A·F·E" and
        # "habitant·e·s" are how they are meant to be read, and the shorter
        # spelling also stops the length limit cutting through the middle.
        glued = re.sub(r"(?<=\s\w) · (?=\w)|(?<=^\w) · (?=\w)|(?<=\w) · (?=\w(?:\W|$))",
                       "\u00b7", s)
        while True:
            again = re.sub(r"(?<=\u00b7\w) · (?=\w)", "\u00b7", glued)
            if again == glued:
                break
            glued = again
        return [glued.strip(" ·-–—")]
    return parts


def lost_words(raw: str, clean: str) -> str:
    """The words cleaning took out, for the search index to keep.

    Dropping "Visite guidée ·" from in front of a sentence is right on the row
    and wrong in the index: 43 walking tours stopped answering to "visite
    guidée", which on a Nice events site is the words someone types. The row
    shows the sentence; the index still answers to both.
    """
    gone = _content(raw) - _content(clean)
    return " ".join(sorted(gone))


def tidy(note: str | None, title: str = "", row: str = "") -> str:
    """Clean one description, or return "" when the row already says all of it.

    `row` is whatever else the reader can see on the row — the town, the
    category chip — so a description that only repeats those can go.
    """
    s = (note or "").strip()
    if not s:
        return ""
    s = _NAV.sub("", s)
    s = _BULLET.sub("", s)
    s = _STARS.sub("", s)
    s = _GLUED.sub(r"\1 \2", s)
    s = _SPACES.sub(" ", s).strip()

    parts = _segments(s)
    kept: list[str] = []
    seen: set[str] = set()
    dropped_before: str = ""
    for part in parts:
        p = part
        if _OURS.match(p):             # our own "Also on …", always last, always kept
            kept.append(p)
            continue
        key = _fold(p)
        if key in seen:                # the same clause twice, which several feeds do
            continue
        if says_nothing(p) or echoes_title(p, title):
            if not kept:
                dropped_before = p
            continue
        seen.add(key)
        # The clause we were about to drop was the first half of this sentence.
        if not kept and dropped_before and _CONTINUES.match(p):
            kept.append(dropped_before)
        kept.append(p)

    # A clause whose meaning is wholly inside another one is the same thing
    # said twice, which several feeds do in front of their own sentence:
    # "don du sang collecte de sang EFS maison du don · Maison du don de
    # l'Établissement français du sang". Keep the one that says more.
    final = []
    for i, p in enumerate(kept):
        if _OURS.match(p):
            final.append(p)
            continue
        mine = _content(p)
        others = [_content(o) for j, o in enumerate(kept)
                  if j != i and not _OURS.match(o)]
        # Wholly inside another clause, or inside it bar a single word once the
        # clause is long enough for that to be a safe call. Three content words
        # minimum, so "Concert de jazz" is never dropped against a longer line
        # on the strength of one word in common.
        if mine and any(mine < o or (len(mine) >= 3 and len(o) > len(mine)
                                     and len(mine - o) <= 1) for o in others):
            continue
        final.append(p)

    out = " · ".join(final).strip(" ·-–—")
    if out:
        return out

    # Nothing survived. A label on its own is the description — "Magie /
    # Mentalisme" is the only thing that row has to say. It goes only when the
    # title, the town and the chip already carry every word of it.
    best = max((p for p in parts if not _OURS.match(p)), key=len, default="")
    if not best:
        return ""
    if not (_content(best) - _content(title) - _content(row)):
        return ""
    return best
