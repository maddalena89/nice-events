"""The description as a reader should meet it.

The listings carry a one-line description already — the median is 108
characters, so nothing here shortens anything. What they carry instead is the
shape of wherever they were scraped from: a keyword dump in front of the real
sentence, a word welded to the previous full stop, a line that only repeats the
title, and 94 that say nothing a reader could use ("Technology", "Grasse",
"Exhibition Poetry").

That did not matter much while a description only appeared once you had opened
an event. It matters now that the first line shows in the list, where a row
reading "Conference Various arts" is worse than a row reading nothing at all.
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

# A note that is only a label the chips already carry, or a town, or a credit
# line with no sentence in it.
_SENTENCEY = re.compile(r"[.!?:;…]")

# Scaffolding from the source's own page, not a description: a navigation
# bracket, a markdown bullet, a run of decorative punctuation.
_NAV = re.compile(r"^\s*[*\-\u2022]*\s*\[[^\]]{0,80}\]\s*")
_STARS = re.compile(r"\*+")
_BULLET = re.compile(r"^\s*[*\-\u2022\u25ba\u27a4]+\s*")
# A word welded to the full stop before it: "Jean Chris.Une bimbo",
# "entracte.« Giselle »", "AlphabetQuand la technologie".
_GLUED = re.compile(r"([.!?])([A-ZÀ-ÝŒÆ«\u201c])")
_SPACES = re.compile(r"\s+")
# The site's own addition, appended after the source's text. Never dropped:
# it is the only place a reader is told the other dates of a repeating event.
# Two of them: site.py appends "Also on 5 Jan, 6 Jan" for a repeating event,
# details.py appends "also 21:00" for a second showtime.
_OURS = re.compile(r"^(also|aussi)\b", re.I)


def _fold(s: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFD", s.lower())
                   if unicodedata.category(c) != "Mn")


def _words(s: str) -> list[str]:
    return [w for w in re.split(r"[^\w\u00c0-\u00ff]+", _fold(s)) if w]


def says_nothing(seg: str) -> bool:
    """True when a segment is keywords rather than a sentence.

    "Exhibition Poetry", "Competitive sport Cycle sports", "Grasse" — all of
    them are already on the row as a category chip or a town name. The test is
    deliberately narrow: a segment with any ordinary joining word in it, or any
    sentence punctuation, is left alone, so "Entre virtuosité fulgurante et
    puissance symphonique" (no verb, but a real line) survives on its "et", and
    "Commissariat : François Cheval" survives on its colon.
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
    "Jazz" — the word the reader actually wanted. A description that opens by
    naming the show and then says something is doing its job.
    """
    s, t = _fold(seg).strip(" .·-"), _fold(title or "").strip(" .·-")
    if not s or not t:
        return False
    return s == t or not (_content(seg) - _content(title))


def tidy(note: str | None, title: str = "") -> str:
    """Clean one description, or return "" when nothing in it is worth showing."""
    s = (note or "").strip()
    if not s:
        return ""
    s = _NAV.sub("", s)
    s = _BULLET.sub("", s)
    s = _STARS.sub("", s)
    s = _GLUED.sub(r"\1 \2", s)
    s = _SPACES.sub(" ", s).strip()

    kept: list[str] = []
    seen: set[str] = set()
    for part in s.split(" · "):
        p = part.strip(" ·-–—")
        if not p:
            continue
        if _OURS.match(p):             # our own "Also on …", always last, always kept
            kept.append(p)
            continue
        key = _fold(p)
        if key in seen:                # the same clause twice, which several feeds do
            continue
        if says_nothing(p) or echoes_title(p, title):
            continue
        seen.add(key)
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
    return " · ".join(final).strip(" ·-–—")
