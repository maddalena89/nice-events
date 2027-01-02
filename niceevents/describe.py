"""One description per event, in two lengths, made the same way at every build.

Until 31 Dec 2026 the site kept one text field per event, cut it to a line,
and that line was all anyone could ever read: 81% of listings had a
description and none had more than 193 characters of it. The sources had far
more. OpenAgenda carries a long description for every event, nice.fr for six
in ten, Explore Nice on every event page; none of it was read.

So there are now two texts:

    summary   the one line under a title in the list      (the feed's `note`)
    full      everything worth reading, on the event page (descriptions.json)

and this module is the whole path from a source's text to both:

    from_html()   a source's HTML -> plain lines, one per paragraph   scrapers
    clean()       those lines with everything that is not description
                  taken out                                           build
    summary()     the line the list shows                             build

Deterministic on purpose: no model, no network, no key. The same text gives
the same result in every build, which is what "always shown the same way"
needs. It is extractive: the summary is the source's own first sentence that
says something, never a rewrite, so it cannot claim anything the organiser
did not.

What comes out, every time:

  * no emoji, no markdown, no decorative runs ("====>", "***")
  * no licence numbers, no producer credits in front of the first sentence
  * no greeting, no "scroll down for English"
  * words welded together where a source dropped its line breaks are parted
  * a mobile number only where the text says what it is for
  * the title is not repeated as the first words
"""
from __future__ import annotations

import html as _html
import re
import unicodedata
from typing import Optional

#: Longest description a scraper stores. A page of text is plenty; a source
#: that pastes its whole press kit does not get to fill the database with it.
MAX_STORED = 3000
#: Longest description the event page shows.
MAX_SHOWN = 2200
#: The line in the list.
SUMMARY = 150


# --------------------------------------------------------------- from a source

_COMMENT = re.compile(r"<!--.*?-->", re.S)
_DROPPED = re.compile(
    r"<(script|style|figure|iframe|svg|noscript|form|button|select)\b.*?</\1\s*>", re.S | re.I)
_BREAK = re.compile(
    r"<\s*br\s*/?\s*>|</?\s*(?:p|div|li|ul|ol|dl|dt|dd|h[1-6]|tr|table|thead|tbody|section|"
    r"article|blockquote|header|footer|hr|pre)\b[^>]*>", re.I)
_CELL = re.compile(r"</\s*t[dh]\s*>", re.I)
#: A real tag: "<" then a letter. "3 < 5" and "<3" are left alone.
_TAG = re.compile(r"</?[a-zA-Z][^>]*>")


def from_html(raw: Optional[str], limit: int = MAX_STORED) -> str:
    """A source's HTML, or plain text with line breaks, as plain lines.

    Every scraper used to do `re.sub(r"<[^>]+>", " ", text)` and then squash
    the white space, which is where two faults on the page came from. A
    paragraph break became a space, so "…de Gérard Presgurvic" ran straight
    into "Véritable phénomène populaire" with no full stop between them. And
    an inline tag became a space too, so "<b>Gérard Geist</b>, historien"
    printed as "Gérard Geist , historien".

    Here a block is a line and an inline tag is nothing.
    """
    if not raw:
        return ""
    t = _COMMENT.sub(" ", str(raw))
    t = _DROPPED.sub("\n", t)
    t = _CELL.sub(" ", t)
    t = _BREAK.sub("\n", t)
    t = _TAG.sub("", t)
    t = _html.unescape(t).replace("\u00a0", " ").replace("\u200b", "").replace("\ufeff", "")
    lines = []
    for ln in t.splitlines():
        ln = re.sub(r"[ \t\f\v]+", " ", ln).strip()
        if ln:
            lines.append(ln)
    return cap("\n".join(lines), limit)


def flat(text: Optional[str]) -> str:
    """Lines as one paragraph, each closed with a full stop if it has none.

    For the places that want a single string (the short `note` a scraper
    stores): "A zany comedy by Alil Vardar / Rewritten and adapted by…" reads
    as two sentences, not as one that never ends.
    """
    out = []
    for ln in (text or "").splitlines():
        ln = ln.strip()
        if not ln:
            continue
        if ln[-1] not in ".!?…:;,»\"”)" and len(ln) > 1:
            ln += "."
        out.append(ln)
    return " ".join(out)


def cap(text: str, limit: int) -> str:
    """Cut at the end of a paragraph or of a sentence. Only a cut that lands
    in the middle of a sentence is marked, with an ellipsis."""
    text = (text or "").strip()
    if len(text) <= limit:
        return text
    window = text[:limit]
    cut = max(window.rfind("\n"), *(window.rfind(p) + 1 for p in (". ", "! ", "? ", "… ")))
    if cut >= limit * 0.5:
        return window[:cut].rstrip()
    cut = window.rfind(" ")
    return window[: cut if cut > 0 else limit].rstrip(" ,;:-–—") + "…"


# -------------------------------------------------------------------- cleaning

def _fold(s: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFD", (s or "").lower())
                   if unicodedata.category(c) != "Mn")


def _key(s: str) -> str:
    return re.sub(r"[^a-z0-9]+", "", _fold(s))


_EMOJI = re.compile(
    "["
    "\U0001F000-\U0001FAFF"      # pictographs, emoticons, symbols
    "\U00002600-\U000027BF"      # miscellaneous symbols and dingbats
    "\U00002B00-\U00002BFF"      # arrows and shapes
    "\U00002190-\U000021FF"      # arrows
    "\U00002300-\U000023FF"      # technical, clocks, hourglasses
    "\U0001F1E6-\U0001F1FF"      # regional indicators (flags)
    "\U000025A0-\U000025FF"      # geometric shapes used as bullets
    "\U0000FE0F\U0000200D\U000020E3"
    "]"
)
#: A typed smiley. A nose or a doubled mouth is required for the plain kind,
#: because French puts a space before a colon and "(tarif réduit :)" is a
#: label closing a bracket, not a face.
_SMILEY = re.compile(r"(?<![\w/:])(?:[:;=]-[)(DPp]+|[:;=][)D]{2,}|:D\b|\^\^|<3|;\))(?![\w/])")
_FENCE = re.compile(r"`{1,3}")
#: Runs of decoration, and the arrows people draw with them: "====>", "-->",
#: "~~~", ">>>". Asterisks go unless they sit between two characters of a
#: word or a figure ("4*4").
_DECOR = re.compile(
    r"(?:[=~]{2,}|-{2,}|=(?=>))>?|(?<![A-Za-z0-9])\*+|\*+(?![A-Za-z0-9])|_{3,}|#{3,}|>{2,}|<{2,}")
_BULLET = re.compile(r"^\s*(?:[*\-\u2022\u25ba\u27a4\u2013\u2014>»·+]|\d{1,2}[.)])\s+(?=\S)")
_LEAD_PUNCT = re.compile(r"^[\s.,;:·…\-–—*•►➤>|/\\)\]]+")
#: A navigation label a source prints above its own text: "[ Comment venir /
#: How to join ]".
_NAV = re.compile(r"^\s*[*\-\u2022]*\s*\[[^\]]{0,80}\]\s*")
_SPACE_PUNCT = re.compile(r"\s+([,.])(?=\s|$)")
_REPEAT_PUNCT = re.compile(r"([!?])(?:\s?[!?])+")
#: A word welded to the stop before it: "Chris.Une bimbo", "rêves ?Donovan".
#: Two letters before the stop, or a dotted acronym comes apart ("C. A. L. M").
_GLUED = re.compile(r"([A-Za-zÀ-ÿ]{2}[.!?»\"”])([A-ZÀ-ÝŒÆ«\u201c])")
_GLUED_Q = re.compile(r"([A-Za-zÀ-ÿ]{2})\s?([!?])([A-ZÀ-ÝŒÆ«\u201c])")

#: Two words run together where a ticketing feed dropped its line breaks:
#: "Olivier BarouxBenoit et Claire", "La Compagnie AlphabetQuand la technologie",
#: "Si on chantaitL'icône". Three letters, then a capital that starts a word.
#: Applied only to the source that does this (see clean), and never to the
#: names that are written this way on purpose.
_WELDED = re.compile(
    r"(?<![A-Za-zÀ-ÿ'’])([A-ZÀ-Ýa-zà-ÿ][a-zà-ÿ]{2,})([A-ZÀ-Ý](?:[a-zà-ÿ]|['’][A-Za-zÀ-ÿ]))")
#: The same after a name in capitals ("ROBIN GOMEZLe parcours") and after a
#: figure ("Piano Concerto 4Holly Hyun Choe direction").
_WELDED_CAPS = re.compile(r"(?<![A-Za-zÀ-ÿ])([A-ZÀ-Ý]{3,})([A-ZÀ-Ý][a-zà-ÿ])")
_WELDED_NUM = re.compile(r"(?<![\w.,/])(\d{1,4})([A-ZÀ-Ý][a-zà-ÿ]{2})")
_CAMEL_OK = frozenset(_fold(w) for w in """
    YouTube PayPal LinkedIn WhatsApp TikTok JavaScript GitHub PowerPoint
    SoundCloud BlaBlaCar AnimaNice DeepMind OpenAgenda MasterClass MasterCard
    PlayStation McDonald MacBook AirPods WordPress FaceTime HubSpot OpenAI
    ChatGPT DisneyLand FranceConcert EuroDisney StandUp PopCorn BeReal
    HelloAsso WeTransfer TripAdvisor AirBnb InDesign PhotoShop BigBand
    RandoDate MeetUp EventBrite CrossFit NiceMatin LeBonCoin ABBAmania
    PlayTwo PlayMobil QueerNaval LivePaint SnapChat FaceBook EasyJet
    LiveNation StarWars RockStar FranceInter FranceInfo FranceBleu
    RadioFrance FitzGerald JeanPaul JeanMarc JeanLuc JeanPierre TicketMaster
    DigiTick WeezEvent BilletWeb CinéStar SuperBowl ColdPlay RadioHead
    BlackPink SoundSystem BeatBox SlamDunk WordArt MoonWalk
""".split())

_MD_LINK = re.compile(r"\[([^\]]{1,200})\]\((?:https?://|www\.)[^)\s]+\)")
_CREDIT_FIELD = re.compile(
    r"(?<=[a-zà-ÿ)])[ \t]+(?=(?:Chor[ée]graphie|Musique|Mise en sc[èe]ne|Direction(?: musicale| artistique)?|"
    r"D[ée]cors?|Costumes|Lumi[èe]res|Livret|Sc[ée]nographie|Distribution|Interpr[ée]tation|Texte|"
    r"Dur[ée]e|Tarifs?|Horaires?|R[ée]servations?)\s*:)")
#: Blanks that are not spaces: zero-width joiners, the byte-order mark, and the
#: braille and hangul fillers people paste in to force an empty line.
_BLANKS = re.compile("[\u200b-\u200f\u2060\ufeff\u2800\u3164\u00ad]")
#: What the page around a listing says, picked up by a scraper that read one
#: element too many: "Saint-Martin-Vésubie Le Parcours du Petit Alpiniste Add
#: to bookmarks ? 08 November 2026 Ma".
_CHROME = re.compile(r"add to bookmarks|ajouter aux favoris|share on (?:facebook|twitter|x)\b", re.I)
#: "Présenté par ASECA PROD Claude François, l'idole…": the producer, named in
#: front of the first sentence with nothing between them. Every word of the
#: name has a capital and the last one says what kind of company it is, which
#: is what keeps "présenté par les élèves du conservatoire" whole.
_PRODUCER_LEAD = re.compile(
    r"^\s*(?i:pr[ée]sent[ée]e?s? par|produite?s? par|une production)\s+"
    r"(?:[A-ZÀ-Ý0-9][\w&'’.\-]*\s+){0,5}?"
    r"(?:PROD(?:UCTIONS?)?|Prod(?:uctions?)?|SPECTACLES|Spectacles|EVENTS?|Events?|"
    r"LIVE|Live|ENTERTAINMENT|Entertainment|MUSIC|Music)\b[\s.,:;–-]*")
_URL = re.compile(r"(?:https?://|www\.)[^\s<>()\[\]«»\"]+", re.I)
_EMAIL = re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+")
#: How a calendar export writes a link: the words, then the address again in
#: brackets. "pierre@example.fr (mailto:pierre@example.fr)".
_MAILTO = re.compile(r"\s*\(\s*mailto:[^)\s]*\s*\)|\bmailto:", re.I)
#: What is left in front of a link once the link is gone: "Renseignements et
#: réservation sur", "Plus d'infos :", "Tickets here". Pointer words only, so
#: no part of a real sentence can go with it.
_PW = (r"(?:renseignements?|r[ée]servations?|infos?|informations?|inscriptions?|"
       r"billetterie|billets?|tickets?|plus d['’ ]infos?|more info(?:rmation)?s?|details?|"
       r"register|rsvp|book(?:ing)?s?|links?|liens?|programme(?: complet)?|"
       r"site(?: web| internet)?|web|maps?|plan)")
_POINTER = re.compile(
    rf"(?:\b{_PW}(?:\s*(?:et|and|&|/|,)\s*{_PW})*\s*)?"
    r"(?:\b(?:sur|via|au|at|on|here|ici|par)\b\s*)?(?:le site\s*)?[:\-–(]?\s*$", re.I)

#: A French mobile number: 06 or 07, with or without +33.
_MOBILE = re.compile(
    r"(?<!\d)(?:(?:\+|00)33[\s.\-]?(?:\(0\)|0)?[\s.\-]?|0)[67](?:[\s.\-]?\d{2}){4}(?!\d)")
#: Words that say a number is there to be called.
_CALLABLE = re.compile(
    r"r[ée]serv|inscri|info|contact|renseign|\bt[ée]l|whats?app|appel|\bcall|\bbook|"
    r"billet|ticket|sms|joindre|organis", re.I)

#: Sentences that are about the listing, not the event.
_ABOUT_LISTING = re.compile(
    r"^\W*(?:scroll (?:down )?(?:for|to)|(?:see|voir) (?:below|ci[- ]dessous|plus bas)|"
    r"english (?:version|description|text|below)|(?:version|texte|description) (?:fran[cç]aise|"
    r"anglaise|en (?:fran[cç]ais|anglais))|fran[cç]ais (?:ci[- ]dessous|plus bas|below)|"
    r"\[?\s*(?:fr|en|english|fran[cç]ais)\s*(?:below|version|/)).{0,60}$", re.I)
_GREETING = re.compile(
    r"^\W*(?:hi|hello|hey|hola|ciao|bonjour|bonsoir|salut|coucou|dear|chers?|ch[èe]res?)\b"
    r"[^.!?\n]{0,28}?[!.,:]+\s*", re.I)
#: A field name left dangling once a scraper flattened the lines under it:
#: "LIEU", "HORAIRES :", "TARIFS".
_FIELD_ONLY = re.compile(
    r"^\W*(?:lieu|date|dates|horaires?|tarifs?|prix|programme|infos?|informations?|"
    r"contact|adresse|acc[èe]s|quand|o[ùu]|when|where|what|who|price|venue)\s*:?\W*$", re.I)

#: An entertainment licence that spells the word out: "Licence: 2-1116934",
#: "licence n°R-2022006816 - R2022008495", "Lic 2&3 110 9972/71". The numbered
#: forms with an L- or PLATESV- prefix are site._LICENCE's. What follows the
#: word has to be code (capitals, digits, separators) and hold five digits or
#: more, which is what keeps "Licence 2 de droit" and "licence IV" out of it.
_CODE_TOKEN = r"(?=[A-Z0-9/&.\-–]*\d)[A-Z0-9][A-Z0-9/&.\-–]*"
_LICENCE_WORD = re.compile(
    r"\(?\s*(?i:\blic(?:ences?|\.)?)\s*(?i:n[°o]\s*)?[:.]?\s*(?:[A-Z]{1,8}\s?-)?"
    rf"{_CODE_TOKEN}(?:\s*(?:-|–|/|&|(?i:et))?\s*{_CODE_TOKEN})*\s*\)?")


def strip_licence_words(text: str) -> str:
    def repl(m: re.Match) -> str:
        return " " if sum(c.isdigit() for c in m.group(0)) >= 5 else m.group(0)
    return _LICENCE_WORD.sub(repl, text)


#: A production credit, where a description should start. The Fnac Spectacles
#: feed on OpenAgenda writes "<producer> <licence> et <co-producer>. <the
#: description>" and files the first two as keywords, so what it calls the
#: description opens "et Horatio. Murmuration…", ". Avec On s'accroche…",
#: "& QMP" or ", en accord avec Hervé Productions.". 104 of the 446 OpenAgenda
#: listings on 31 Dec 2026.
#:
#: The bare "et" has to be lower case. "Et si la magie permettait vraiment de
#: réaliser ses rêves ?" is somebody's first sentence.
_CREDIT_TAIL = re.compile(
    r"^\s*(?:(?:et|and)\b|(?i:en accord avec|avec le soutien de|pr[ée]sente(?:nt)?)\b|&|,)"
    r"\s*[^.!?\n]{0,90}?(?:[.!?](?=\s|$|[A-ZÀ-Ý«\"])|(?=\n)|$)")
#: "& JBCV Après avoir fait vibrer…": a co-producer in capitals, then the text.
_CREDIT_CAPS = re.compile(r"^\s*&\s*(?:[A-Z0-9][A-Z0-9.\-]*\s+){1,3}(?=[A-ZÀ-Ý][a-zà-ÿ])")
#: ", A MON TOUR PROD ET YOUPI AND COLES Ici, il n'y a pas…": companies in
#: capitals. It has to name one, so a shouted first line is not taken for it.
_CREDIT_SHOUT = re.compile(
    r"^\s*[,&]?\s*((?:[A-ZÀ-Ý0-9&'’.\-]+\s+){1,9})(?=[A-ZÀ-Ý][a-zà-ÿ])")
_COMPANY = re.compile(
    r"\b(?:prod|productions?|spectacles?|entertainment|music|live|events?|diffusion|"
    r"organisation|records?)\b", re.I)
#: A first sentence that only names companies: "TF1 Spectacles et So French
#: Production."
_CREDIT_LINE = re.compile(
    r"^[^.!?\n]{0,90}\b(?:productions?|prod|spectacles|entertainment|organisation|"
    r"diffusion|events?|live|music)\b\s*[.!]?\s*$", re.I)


def is_credit_label(seg: Optional[str]) -> bool:
    """True for "Caramba Spectacles L-D-21-3776/3777": a producer's name and a
    licence number, which a ticketing feed files as its keywords.

    Read off the stored note, where this sits between the time and the
    description. Five digits and no sentence is the whole test: a keyword list
    never has the digits, a description never lacks the sentence."""
    s = (seg or "").strip()
    if not s or len(s) > 110 or sum(c.isdigit() for c in s) < 5:
        return False
    if re.search(r"[.!?]\s+[A-ZÀ-Ý][a-zà-ÿ]+\s+[a-zà-ÿ]", s):
        return False                                # a sentence follows a stop
    if re.search(r"\b\d{1,2}\s*(?:h|:)\s*\d{2}\b|\b\d+\s*(?:€|euros?|ans|km|min)\b", s, re.I):
        return False                                # an hour, a price, an age
    return len(s.split()) <= 16


def split_credit(note: Optional[str]) -> tuple[str, bool]:
    """A stored note without its producer-and-licence label. Returns (note,
    True) when there was one, and the text after it then opens on the tail of
    the credit: see strip_credit."""
    parts = [p.strip() for p in (note or "").split(" · ")]
    lead = 1 if parts and re.fullmatch(r"\d{1,2}[:h]\d{2}(?:\s*[–-]\s*\d{1,2}[:h]\d{2})?", parts[0]) else 0
    if len(parts) > lead and is_credit_label(parts[lead]):
        return " · ".join(parts[:lead] + parts[lead + 1:]), True
    return note or "", False


def strip_credit(text: str) -> str:
    """Take the tail of a production credit off the front of a description."""
    t = (text or "").strip()
    for _ in range(3):
        m = _CREDIT_CAPS.match(t)
        if m:
            t = t[m.end():]
            continue
        m = _CREDIT_SHOUT.match(t)
        if m and _COMPANY.search(m.group(1)):
            t = t[m.end():]
            continue
        m = _CREDIT_TAIL.match(t)
        if m and m.group(0).strip() and len(m.group(0).split()) <= 10:
            t = t[m.end():]
            continue
        break
    return _LEAD_PUNCT.sub("", t)


def _site():
    from . import site          # late: site imports this module
    return site


def _unweld(text: str) -> str:
    """Part words a feed ran together, as a line break: that is what was there."""
    def part(m: re.Match) -> str:
        a, b = m.group(1), m.group(2)
        word = _fold(a + b)
        if any(ok.startswith(word) for ok in _CAMEL_OK):
            return m.group(0)
        # "MacBook", "VanDamme", "PayPal": a short capitalised start is a name.
        if a[0].isupper() and not a.isupper() and len(a) <= 3:
            return m.group(0)
        return f"{a}\n{b}"
    text = _WELDED.sub(part, text)
    text = _WELDED_CAPS.sub(part, text)
    return _WELDED_NUM.sub(lambda m: f"{m.group(1)}\n{m.group(2)}", text)


def _strip_phone(line: str) -> str:
    """Take out a mobile number the text gives no reason to publish.

    A venue's calendar note read "Mika pote 0686414833" and the site printed
    it. An organiser's booking line is different: "Réservations au 06 12 34 56
    78" is there to be called, and stays."""
    if not _MOBILE.search(line) or _CALLABLE.search(line):
        return line
    left = re.sub(r"\s{2,}", " ", _MOBILE.sub("", line)).strip(" ,;:-–·")
    # A name and a number was a note to self, not a line for the public.
    return left if len(left.split()) >= 4 else ""


#: Whether an organiser's own mobile number and e-mail address are printed on
#: the event page. They are personal contact details, and the site printed
#: none before the page showed the text in full, so this is off until the
#: site's owner says otherwise. Off: the reader finds them on the organiser's
#: own page, one button away. A venue's landline is printed either way.
PRINT_CONTACTS = False

_CONTACT = re.compile(rf"(?:{_MOBILE.pattern})|(?:{_EMAIL.pattern})")
#: A contact with what leads up to it ("au", "par mail à", ":", "/").
_CONTACT_RUN = re.compile(
    r"(?:\s*(?:\b(?:au|aux|à|a|par|by|at|via|sur|to|on|ou|or|et|and)\b|[:/,;&(\-–+]))*\s*"
    rf"(?:{_CONTACT.pattern})\s*\)?", re.I)
#: A label that named the contact, left at the end with nothing after it.
_CONTACT_LABEL = re.compile(
    r"(?:[\s,;:/(\-–]*\b(?:t[ée]l(?:[ée]phone)?|mobile|portable|whats?app|sms|e-?mails?|mails?|"
    r"courriel|contacts?|infos?|renseignements?|r[ée]servations?|inscriptions?)\b\.?)+[\s:.,;]*$", re.I)
_SENTENCES = re.compile(r"(?<=[!?…€])\s+|(?<=€\.)\s+|(?<=\w{4}\.)\s+")


def _no_contacts(line: str) -> str:
    """Mobile numbers and e-mail addresses out of a line.

    The sentence that was there to give one goes with it: "Contact : Rosa
    06…" says nothing once the number is gone. A sentence that says more
    keeps the rest: "Si votre intérieur conserve un patrimoine remarquable,
    contactez l'équipe de l'Inventaire : …" still reads without the address.
    """
    if not _CONTACT.search(line):
        return line
    kept = []
    for part in _SENTENCES.split(line):
        if not _CONTACT.search(part):
            kept.append(part)
            continue
        left = _CONTACT_LABEL.sub("", _CONTACT_RUN.sub(" ", part))
        left = re.sub(r"\s{2,}", " ", left).strip(" ,;:/-–·(")
        # "… pour le cours : Céline" — whose number it was.
        left = re.sub(r"\s*:\s*[A-ZÀ-Ý][\w'’-]+$", "", left)
        said = [w for w in re.findall(r"[^\W\d_]{3,}", _URL.sub(" ", left)) if not _CALLABLE.search(w)]
        if len(said) >= 3:
            kept.append(left)
    return _CONTACT.sub("", " ".join(kept)).strip()


def private_out(text: Optional[str]) -> str:
    """The contact rule alone, for text that is used before it is cleaned.

    The build put a raw note back when the cleaner had emptied it, and kept
    the words cleaning removed for the search box. Both printed the mobile
    number of "Mika pote 06…" that the rule above had just taken out."""
    lines = []
    for raw in (text or "").split("\n"):
        t = _strip_phone(_strip_email(raw)) if PRINT_CONTACTS else _no_contacts(raw)
        if t.strip():
            lines.append(t.strip())
    return "\n".join(lines)


#: A joining word with nothing after it.
_DANGLING = re.compile(r"[\s,;:]+(?:et|ou|and|or|&|sur|via|par)\s*\.?$", re.I)


def _strip_email(line: str) -> str:
    """The same rule for an e-mail address: it stays on a line that says what
    it is for ("CONTACT : …", "Inscriptions : …"), and goes from one that does
    not."""
    if not _EMAIL.search(line) or _CALLABLE.search(line):
        return line
    left = re.sub(r"\s{2,}", " ", _EMAIL.sub("", line)).strip(" ,;:-–·")
    return left if len(left.split()) >= 4 else ""


def _drop_urls(line: str, keep_short: bool) -> str:
    """Links. A short plain one stays on the event page, where it may be the
    only way to book; a long one, or one with a query string, is noise."""
    def repl(m: re.Match) -> str:
        url = m.group(0).rstrip(".,;:!?)")
        rest = m.group(0)[len(url):]
        if keep_short and len(url) <= 48 and "?" not in url and "=" not in url:
            return url + rest
        return "\x00" + rest
    out = _URL.sub(repl, line)
    if "\x00" not in out:
        return out
    # "the Facebook page (https://www.google.com/url?q=…)": a link written out
    # after its own words, as a calendar export does. The words stay whole.
    out = re.sub(r"\s*\(\s*\x00\s*\)", "", out)
    parts = out.split("\x00")
    kept = []
    for i, p in enumerate(parts):
        if i < len(parts) - 1:
            p = _POINTER.sub("", p)          # what pointed at the link goes with it
        kept.append(p)
    out = " ".join(s.strip() for s in kept if s.strip())
    out = re.sub(r"\(\s*\)|\[\s*\]", "", out)
    out = re.sub(r"\s+([.,;!?])", r"\1", out).strip(" :-–")
    # "Billetterie Weezevent, Billet Reduc et <a link>": the "et" goes with it.
    return _DANGLING.sub("", out) if parts[-1].strip(" .") == "" else out


def _shouted(t: str) -> bool:
    letters = [c for c in t if c.isalpha()]
    return len(letters) >= 4 and sum(c.isupper() for c in letters) / len(letters) >= 0.75


def _md_link(m: re.Match) -> str:
    """A link written as markdown keeps its words and loses its address,
    unless the words ARE the address."""
    return m.group(1).strip() + (" " if _URL.match(m.group(1).strip()) else "")


def _line(raw: str, full: bool = True) -> str:
    s = _site()
    raw = _BLANKS.sub(" ", raw)
    raw = re.sub(r"\\+(?=[^\w\s]|$)", "", raw).replace("\\", " ")     # "\-", "\."
    raw = _MAILTO.sub("", raw)
    t = s._tidy_text(_MD_LINK.sub(_md_link, raw))
    if not t or _CHROME.search(t):
        return ""
    t = _FENCE.sub("", t)
    t = _NAV.sub("", t)
    t = _EMOJI.sub(" ", t)
    t = _SMILEY.sub(" ", t)
    t = _DECOR.sub(" ", t)
    t = s._LICENCE_SHORT.sub(" ", s._LICENCE.sub(" ", t))
    t = strip_licence_words(t)
    t = _drop_urls(t, keep_short=full)
    if PRINT_CONTACTS:
        t = _strip_email(t) if full else _EMAIL.sub("", t)
        t = _strip_phone(t)
    else:
        t = _no_contacts(t)
    t = _GLUED_Q.sub(r"\1 \2 \3", t)
    t = _GLUED.sub(r"\1 \2", t)
    t = _REPEAT_PUNCT.sub(r"\1", t)
    t = _BULLET.sub("", t)
    t = _LEAD_PUNCT.sub("", t)
    t = _SPACE_PUNCT.sub(r"\1", t)
    t = re.sub(r"\(\s+", "(", re.sub(r"\s+\)", ")", t))
    t = re.sub(r"\(\s*\)", "", t)
    # A bracket opened where a stored note was cut: "Register here[…".
    t = re.sub(r"\s*[\[(]\s*(…?)$", r"\1", t)
    t = re.sub(r"\s{2,}", " ", t).strip(" ·-–—|")
    if not re.search(r"[A-Za-zÀ-ÿ]{2}", t):
        return ""
    if _FIELD_ONLY.match(t) or _ABOUT_LISTING.match(t):
        return ""
    # A line shouted from end to end gets its case back.
    if len(t) >= 12 and _shouted(t):
        t = _unshout(t)
    return t


_ROMAN = frozenset("II III IV VI VII VIII IX XI XII XIII XIV XV XVI XVII XVIII XIX XX XXI".split())


#: Acronyms a shouted line keeps, on top of site._KEEP_CAPS.
_ACRONYMS = frozenset("IA AI CUM TNN OGC UCA EFS OMNS MJC CCAS PMR ADN".split())


def _unshout(t: str) -> str:
    """Sentence case for a shouted line. A title gets a capital on each word
    (site._deshout); a sentence gets one at the start and after a stop.
    Acronyms keep theirs. A name inside the line loses its capital, which is
    the price: there is no telling NICE the town from NICE the adjective.

    Word by word would leave "L'ERE DE L'IA" as it was, because "L'ERE" is
    not all letters; so each side of an apostrophe or a hyphen is taken on
    its own, and the acronym after the elision still stands: "l'ere de l'IA".
    """
    s = _site()

    def keep(core: str) -> bool:
        return (not core.isalpha() or core.upper() in s._KEEP_CAPS or core.upper() in _ACRONYMS
                or core in _ROMAN or (2 <= len(core) <= 5 and not s._VOWEL_RE.search(core)))

    out, start = [], True
    for word in t.split(" "):
        pieces = re.split(r"(['’\-])", word)
        for i, piece in enumerate(pieces):
            core = piece.strip(".,!?:;\"()[]«»…")
            if core and not keep(core):
                pieces[i] = piece.lower()
        word = "".join(pieces)
        if start:
            j = next((k for k, ch in enumerate(word) if ch.isalpha()), None)
            if j is not None and word[j].islower():
                word = word[:j] + word[j].upper() + word[j + 1:]
        if word.strip(".,!?:;\"'()[]«»…"):
            start = word[-1:] in ".!?…"
        out.append(word)
    return " ".join(out)


_TITLE_SKIP = frozenset("et and de du des la le les l d the of a au aux en tournee tour".split())
_WORD = re.compile(r"[A-Za-zÀ-ÿ0-9]+")


def _title_words(title: str) -> list[str]:
    return [w for w in re.split(r"[^a-z0-9]+", _fold(title)) if w]


def strip_title(text: str, title: str) -> str:
    """Drop the title from the front of the text when that is all it is doing
    there: "NAWELL MADANI Entre charge mentale…", "Michel Fugain C'est
    l'histoire d'une belle histoire Il y a des voix…".

    Only when what follows starts a sentence of its own, so "Carmen en scène :
    le chef-d'œuvre de Bizet" keeps its first word. The title may run over a
    line break, which is how a heading and a subheading arrive."""
    want = _title_words(title)
    if not want or not text:
        return text
    n = end = matched = 0
    shouted = True
    for m in _WORD.finditer(text[:400]):
        word = _fold(m.group(0))
        while n < len(want) and want[n] != word and want[n] in _TITLE_SKIP:
            n += 1                              # a joiner the text left out
        if n >= len(want):
            break
        if word == want[n]:
            n += 1
            matched += 1
            end = m.end()
            if m.group(0) != m.group(0).upper() and len(m.group(0)) > 1:
                shouted = False
            continue
        if word in _TITLE_SKIP and matched:
            continue                            # a joiner the title left out
        break
    while n < len(want) and want[n] in _TITLE_SKIP:
        n += 1
    if not matched:
        return text
    whole = n >= len(want)
    rest = text[end:]
    gap = re.match(r"[\s.,;:!?·\-–—|\"»”)]*", rest)
    tail = rest[gap.end():]
    if not tail:
        return "" if whole else text
    starts = tail[:1].isupper() or tail[:1] in "«\"“(" or tail[:1].isdigit()
    marked = bool(re.search(r"[.:!?·\-–—|\n]", gap.group(0)))
    first = _WORD.search(text)
    long_word = bool(first) and len(first.group(0)) >= 4
    if whole and (marked or (starts and (matched >= 2 or (shouted and long_word)))):
        return tail
    # Part of the title, but shouted: a performer's name used as a heading.
    if matched >= 2 and shouted and starts:
        return tail
    return text


def _cut_to_title(text: str, title: str) -> str:
    """For a description that opens on a credit: start at the title, where the
    feed shouts it. "et Stéphane Cohen ROMAN DODUIK PREMIÈRE DAME Vous ne
    l'avez jamais vu…" starts at ROMAN."""
    want = _title_words(title)
    if not want:
        return text
    toks = list(_WORD.finditer(text[:200]))
    for i, m in enumerate(toks[:28]):
        if i == 0 or m.group(0) != m.group(0).upper() or _fold(m.group(0)) != want[0]:
            continue
        if len(want) == 1:
            if len(want[0]) >= 4:
                return text[m.start():]
            continue
        nxt = toks[i + 1] if i + 1 < len(toks) else None
        if nxt and nxt.group(0) == nxt.group(0).upper() and _fold(nxt.group(0)) in want[1:3]:
            return text[m.start():]
    return text


def clean(text: Optional[str], title: str = "", source: str = "", credit: bool = False,
          limit: int = MAX_SHOWN) -> str:
    """The full description, fit to be read: one paragraph per line.

    `credit` says the text is known to open on the tail of a production credit
    (see strip_credit). `source` only matters for the one feed that welds its
    words together."""
    raw = _html.unescape(str(text or ""))        # "====&gt;" is an arrow too
    raw = _BLANKS.sub(" ", raw)
    # Markdown as Meetup exports it: "\\" is a line break, "\-" a hyphen.
    raw = re.sub(r"\\{2,}", "\n", raw)
    if not raw.strip():
        return ""
    if source == "openagenda":
        raw = _unweld(raw)
    raw = _PRODUCER_LEAD.sub("", raw, count=1)
    # Line breaks a scraper flattened, put back in front of what plainly began
    # a line: an arrow, or a field name in capitals ("LIEU :", "TARIF :").
    raw = re.sub(r"\s*(?:={2,}>|=>)\s*", "\n", raw)
    raw = re.sub(r"\s+(?=(?:LIEU|TARIFS?|PAF|HORAIRES?|INFOS?|DATES?|ADRESSE|PROGRAMME)\s*:)", "\n", raw)
    # …or a credit, run on behind the name before it: "Chorégraphie : Pontus
    # Lidberg Musique : Piotr Ilitch Tchaïkovski". Only after a letter, so a
    # credit that already starts a sentence is left where it is.
    raw = _CREDIT_FIELD.sub("\n", raw)
    if credit:
        raw = strip_credit(_cut_to_title(raw, title))
    lines = [ln for ln in (_line(x) for x in raw.splitlines()) if ln]
    if credit and lines:
        # "TF1 Spectacles et So French Production. Après le lancement…"
        head = sentences(lines[0])
        if head and _CREDIT_LINE.match(head[0]) and len(head[0].split()) <= 9 \
                and (len(head) > 1 or len(lines) > 1):
            rest = lines[0][len(head[0]):].strip()
            lines = ([rest] if rest else []) + lines[1:]
    if not lines:
        return ""
    # The title, said again as the first words.
    body = "\n".join(lines)
    less = strip_title(body, title)
    if less != body:
        less = _LEAD_PUNCT.sub("", less)
        lines = [ln for ln in (less[:1].upper() + less[1:]).splitlines() if ln.strip()]
    # A greeting is not a description.
    if lines:
        g = _GREETING.match(lines[0])
        if g and len(g.group(0).split()) <= 5:
            rest = lines[0][g.end():].strip()
            lines = ([rest[:1].upper() + rest[1:]] if rest else []) + lines[1:]
    # The same line twice, which a page with a teaser and a body always has.
    out: list[str] = []
    seen: list[str] = []
    for ln in lines:
        key = _key(ln)
        if not key:
            continue
        if any(key == k or (len(key) >= 24 and key in k) for k in seen):
            continue
        # a teaser that the next, longer line repeats: keep the longer
        dup = next((i for i, k in enumerate(seen) if len(k) >= 24 and k in key), None)
        if dup is not None:
            out[dup], seen[dup] = ln, key
            continue
        out.append(ln)
        seen.append(key)
    return cap("\n".join(_practical_last(out)), limit)


def _practical_last(lines: list[str]) -> list[str]:
    """What the event is first, then how to get in.

    The city's seniors programme opens every text with "Inscriptions
    obligatoires à la maison des seniors du Port-République au 04 97 13 53
    84." and only then says what the afternoon is; the Cinémathèque opens on
    "Réalisé par … | 1960 | 2h31 | VOST." and then tells the film. Nothing is
    lost and nothing is reworded: opening sentences about booking, price or
    credits move to a line of their own at the end. Only when a description
    follows them: a text that is all booking stays as it is.
    """
    if not lines:
        return lines
    sents = sentences(lines[0])
    n = 0
    while n < len(sents) and _WEAK.match(sents[n]) and len(sents[n].split()) <= 30:
        n += 1
    if not n:
        return lines
    after = " ".join(sents[n:])
    rest = ([after] if after else []) + lines[1:]
    if not any(has_substance(x) for x in rest):
        return lines
    return rest + [" ".join(sents[:n])]


# ------------------------------------------------------------------- summary

#: A first sentence that says how to get in, rather than what the event is.
#: Kept on the event page; passed over for the line in the list whenever a
#: sentence that describes the event follows it. 66 seniors' activities on
#: 31 Dec 2026 had "Inscription obligatoire dans vos maisons des seniors, à
#: l'OMNS (04 89 04 65 03)…" as the only thing the list said about them.
_WEAK = re.compile(
    r"^\W*(?:"
    r"(?:sur\s+)?(?:inscription|r[ée]servation)s?\b"
    r"|(?:gratuit|entr[ée]e\s+(?:libre|gratuite)|acc[èe]s\s+libre|free\s+(?:entry|admission))\b"
    r"|tarifs?\b|prix\s*(?::|libre|\d)|billetterie\b|billets?\b|tickets?\b|paf\b"
    r"|(?:price|cost|fee|entry|admission)s?\s*:"
    r"|registration\b|rsvp\b|please\s+(?:register|rsvp|note)\b|doors?\s+(?:open|at)\b"
    r"|ouverture des portes\b|dur[ée]e\s*:|r[ée]alis[ée]e?s? par\b"
    r"|attention\b|important\b|nb\b|note\s*:|infos?\s*:|informations?\b|rappel\b"
    r"|(?:tout|jeune)\s+public\b|[àa] partir de \d+\s*ans\b|d[èe]s \d+\s*ans\b"
    r")", re.I)
#: A credit: who is behind it. Weak too, but only as a short sentence. A long
#: one that opens this way usually goes on to say what the evening is ("En
#: partenariat avec le Conservatoire, l'Opéra propose…").
_CREDIT = re.compile(
    r"^\W*(?:"
    r"(?:(?:un\s+)?(?:[ée]v[èée]nement|soir[ée]e|milonga|concert|spectacle)\s+)?"
    r"(?:organis[ée]e?s?|propos[ée]e?s?|pr[ée]sent[ée]e?s?|produite?s?|anim[ée]e?s?)\s+par\b"
    r"|en (?:accord|partenariat|collaboration) avec\b|avec le soutien\b"
    r"|de et avec\b|mise en sc[èe]ne\b|texte\b|avec\s*:|distribution\b|production\b"
    r")", re.I)
_CREDIT_MAX_WORDS = 14
#: A sentence that is an address and nothing else.
_ADDRESS = re.compile(
    r"\b(?:rue|avenue|av\.|boulevard|bd|place|chemin|route|quai|promenade|all[ée]e|impasse|"
    r"street|road)\b.{0,60}\b(?:0[1-9]|[1-8]\d|9[0-5])\d{3}\b", re.I)

_SENT_END = re.compile(r"(?:(?<=[.!?…])|(?<=[.!?…][\"»”)]))\s+(?=[A-ZÀ-ÝŒÆ«\"“(\d])")
_ABBREV_END = re.compile(
    r"(?:\b(?:M|Mme|Mlle|Dr|St|Ste|etc|av|bd|ex|env|cf|vs|No|vol|tél|tel|J\.-C|op|Op)|\b[A-Z])\.$")


def sentences(text: str) -> list[str]:
    """Split into sentences, a line always ending one. Initials and the usual
    abbreviations do not end a sentence ("J. S. Bach", "M. Dupont")."""
    out: list[str] = []
    for line in (text or "").splitlines():
        line = line.strip()
        if not line:
            continue
        buf = ""
        for p in _SENT_END.split(line):
            buf = f"{buf} {p}".strip() if buf else p
            if _ABBREV_END.search(buf):
                continue
            out.append(buf)
            buf = ""
        if buf:
            out.append(buf)
    return out


def is_weak(sentence: str) -> bool:
    """True when a sentence is about getting in, about who is behind the
    event, or is only a label or an address ("Théâtre - Marionnettes.")."""
    t = sentence or ""
    if _WEAK.match(t):
        return True
    words = len(t.split())
    if _CREDIT.match(t) and words <= _CREDIT_MAX_WORDS:
        return True
    if _ADDRESS.search(t) and words <= 18:
        return True
    # lead.says_nothing is a test for a keyword list ("Concert Funk"), and it
    # calls any six words without a joining word a list. "Vous débutez en
    # informatique ?" is a sentence: the organiser ended it. So a line with
    # its own stop is only empty at two words or fewer ("4 shots.").
    bare = t.strip(" .!?…")
    if t.rstrip()[-1:] in ".!?…":
        return len(bare.split()) <= 2
    from . import lead
    return lead.says_nothing(bare)


def _candidates(text: Optional[str]) -> list[tuple[str, bool]]:
    """(sentence, is it weak) for every sentence that survives cleaning."""
    out: list[tuple[str, bool]] = []
    lines = [ln.strip() for ln in (text or "").splitlines() if ln.strip()]
    for i, ln in enumerate(lines):
        sents = sentences(ln)
        for raw in sents:
            s = _line(raw, full=False)
            # "DJ :" with the name gone, "Au programme :" with the list below.
            if not s or (s.endswith(":") and len(s.split()) <= 3):
                continue
            # A few words in capitals with nothing after them on the line, or
            # a few words on a line of their own above the text: a heading.
            heading = _shouted(raw) and len(raw.split()) <= 8
            if len(sents) == 1 and i < len(lines) - 1 and len(raw.split()) <= 4 \
                    and raw[-1] not in ".!?…":
                heading = True
            out.append((s, heading or is_weak(s)))
    return out


def _closed(t: str) -> bool:
    return t[-1] in ".!?…" or (len(t) > 1 and t[-1] in "\"»”)" and t[-2] in ".!?…")


def _run(parts: list[str]) -> str:
    """Sentences as one line, a full stop between two that have none."""
    out = ""
    for p in parts:
        if out and not _closed(out):
            # "Milonga de 20h30 à 23h30" / "avec auberge espagnole": the second
            # line carries the first one on.
            out += "," if p[:1].islower() and out[-1] not in ",;:" else "."
        out = f"{out} {p}".strip()
    return out


def finish(text: str, limit: Optional[int] = None) -> str:
    """One way to end a line. A sentence ends on a full stop; a label does not
    ("Concert Funk"); nothing ends on a comma or a colon.

    Six words is where a label stops and a sentence starts, near enough: of
    the 1,634 lines on the site on 31 Dec 2026, the ones under six words were
    genres and names, and half the longer ones had a stop and half had not.
    """
    t = (text or "").strip().rstrip(" ,;:·-–—")
    if not t or _closed(t) or len(t.split()) < 6:
        return t
    return t if limit and len(t) + 1 > limit else t + "."


_THIN = 60


def summary(text: Optional[str], limit: int = SUMMARY) -> str:
    """The one line under a title.

    It starts at the first sentence that says what the event is: a sentence
    about booking, about who organised it, or a heading, is no place to start.
    From there, everything that is left when it all fits. When it does not,
    the next sentences for as long as they too describe the event and fit.

    Never a rewrite. If every sentence is about booking, they are still better
    than an empty row, so they are used as they come."""
    cands = _candidates(text)
    if not cands:
        return ""
    nothing_better = all(weak for _, weak in cands)
    start = next((i for i, (_, weak) in enumerate(cands) if not weak), 0)
    whole = _run([s for s, _ in cands[start:]])
    if len(whole.rstrip(".")) <= limit:
        return finish(whole if len(whole) <= limit else whole.rstrip("."), limit)
    out = cands[start][0]
    for nxt, weak in cands[start + 1:]:
        # Under this many characters there is not yet a line worth stopping
        # on: "4 bars in Nice Old Town." was all that was left of a bar crawl.
        thin = len(out) < _THIN
        if weak and not nothing_better and not thin:
            break
        more = _run([out, nxt])
        if len(more.rstrip(".")) > limit:
            if thin:
                out = more              # the cut falls inside the next sentence
            break
        out = more
    if len(out) > limit and len(out.rstrip(".")) <= limit:
        out = out.rstrip(".")
    return finish(_site()._shorten(out.strip(), limit), limit)


def has_substance(text: Optional[str]) -> bool:
    """True when the text holds one sentence that describes something."""
    return any(len(s) >= 25 and not weak for s, weak in _candidates(text))


def same_opening(note: str, full: str) -> bool:
    """True when the short text is already in the long one, give or take the
    punctuation and the line breaks: a truncated copy, not a separate blurb."""
    a, b = _key(note), _key(full)
    if not a:
        return True
    if len(a) < 24:
        return a in b
    third = len(a) // 3
    return a[:40] in b or a[-40:] in b or a[third: third + 40] in b


def says_more(full: str, line: str) -> bool:
    """True when the long text is worth opening: it holds something the line
    under the title does not already say."""
    a, b = _key(full), _key(line.rstrip("…"))
    if not a or a == b:
        return False
    if len(a) > len(b) + 12:
        return True
    # A line that was cut always has its whole text behind it, however little
    # was left out. The old rule wanted a dozen characters more: a text of 156
    # was cut to 150 with "…" and its last words ("- félix.", "scène.") were
    # thrown away, so no page and no app could ever show them. The source's
    # own ellipsis is not a cut: then the text ends the way the line does.
    return line.rstrip().endswith("…") and not full.rstrip().endswith(("…", "..."))


def join(note: str, full: str) -> str:
    """The event page's text: the source's short blurb, then its long text,
    unless the first is only the start of the second. A blurb that is only
    about booking goes after the text, not in front of it: it is worth
    keeping, and it is not how a description starts."""
    note, full = (note or "").strip(), (full or "").strip()
    if not full:
        return note
    if not note or same_opening(note, full):
        return full
    if not has_substance(note):
        return f"{full}\n{note}"
    return f"{note}\n{full}"
