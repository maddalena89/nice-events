"""One way of writing a price.

Every source writes it differently, and the page printed each as it came: on
30 Dec 2026 the feed held "12€", "12 €", "de 10 € à 20 €, verre offert",
"de 10€ à 34€", "à partir de 175 €" and "20 € | 10 € | 5 € (-12 ans)". Six
shapes for 46 prices, so two shows at the same price did not look alike and
nothing could be compared down a column.

The page now gets one of four shapes, and nothing else:

    12 €                     one price
    10-20 €                  a range, cheapest to dearest
    from 175 €               a floor, when the source only gives one
    10-20 €, verre offert    a range plus a short extra the source added

A hyphen, not a dash: the site writes every other range that way ("5 Aug - 31
Aug"). The euro sign goes after the number with a space, the way it is printed
on every poster in the 06.

Nothing here invents a price. A string with no amount in it comes back as None,
and a string that only says the event is free comes back as None with `is_free`
true, so the Free pill says it rather than a "0 €".
"""
from __future__ import annotations

import re
from typing import Optional

#: An amount with its currency: "12€", "12 €", "12,50 €", "12 euros", "EUR 12".
_AMOUNT = re.compile(
    r"(?:(?:€|eur)\s*(\d{1,4}(?:[.,]\d{1,2})?))"          # € 12
    r"|(?:(\d{1,4}(?:[.,]\d{1,2})?)\s*(?:€|euros?\b|eur\b))",  # 12 €
    re.I)

#: "de 10 à 20 €": the first number carries no sign of its own.
_BARE_RANGE = re.compile(
    r"\b(?:de\s+)?(\d{1,4}(?:[.,]\d{1,2})?)\s*(?:€|euros?)?\s*(?:à|a|-|–|to)\s*"
    r"(\d{1,4}(?:[.,]\d{1,2})?)\s*(?:€|euros?\b|eur\b)", re.I)

_FROM = re.compile(r"\b(?:à partir de|a partir de|d[èe]s|from|starting at|min(?:imum)?\.?)\s*$", re.I)

_FREE = re.compile(
    r"\b(?:gratuit\w*|free(?:\s+(?:entry|admission))?|entr[ée]es?\s+libres?|acc[èe]s\s+libres?|"
    r"libre participation|offert)\b", re.I)

#: The longest extra worth keeping after the amounts ("verre offert"). Anything
#: longer is a sentence, and a sentence in the price slot pushes the time and the
#: description off a phone's row.
_TAIL_MAX = 28


def _num(text: str) -> float:
    return float(text.replace(",", "."))


def _fmt(n: float) -> str:
    """12.0 -> "12", 12.5 -> "12.50". Cents only when there are some."""
    return str(int(n)) if abs(n - round(n)) < 0.005 else f"{n:.2f}"


def is_free(raw: Optional[str]) -> bool:
    """True when a price string says the event costs nothing, and names no
    amount above zero. "Gratuit", "0 €", "Entrée libre" — but not "Gratuit pour
    les moins de 12 ans, 8 €", which is a paid event with a concession."""
    if not raw:
        return False
    amounts = [_num(a or b) for a, b in _AMOUNT.findall(raw)]
    if any(n > 0 for n in amounts):
        return False
    return bool(amounts) or bool(_FREE.search(raw))


def tidy(raw: Optional[str]) -> Optional[str]:
    """A price in the site's one format, or None when there is no amount."""
    if not raw:
        return None
    text = re.sub(r"\s+", " ", str(raw)).strip()
    if not text:
        return None

    found = [(m.start(), m.end(), _num(m.group(1) or m.group(2))) for m in _AMOUNT.finditer(text)]
    # "de 10 à 20 €": pick up the unsigned first number of a range.
    extra = [_num(m.group(1)) for m in _BARE_RANGE.finditer(text)]
    values = [n for _, _, n in found] + extra
    paid = sorted({n for n in values if n > 0})
    if not paid:
        return None

    first_at = found[0][0] if found else 0
    floor = bool(_FROM.search(text[:first_at]))

    if len(paid) == 1:
        out = f"{'from ' if floor else ''}{_fmt(paid[0])} €"
    else:
        out = f"{_fmt(paid[0])}-{_fmt(paid[-1])} €"

    # A short extra after the last amount, when the source set it off with a
    # comma: "…, verre offert". Bracketed conditions ("(-12 ans)", "(adhérents)")
    # are what made the range, so they are not repeated.
    if found:
        tail = text[found[-1][1]:]
        m = re.match(r"\s*,\s*([^,;|/()]{3,%d})\s*$" % _TAIL_MAX, tail)
        if m and re.search(r"[A-Za-zÀ-ÿ]{3}", m.group(1)) and not _AMOUNT.search(m.group(1)):
            out += ", " + m.group(1).strip().rstrip(".")
    return out
