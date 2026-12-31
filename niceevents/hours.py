"""One way to write opening hours.

Something open over many days has hours, not a start time, and the only
source that gives them (Explore Nice) writes them as English sentences:

    On Tuesday, Wednesday, Thursday, Friday and weekends between 11 am and 6 pm
    From Monday to Saturday between 9 am and 1 pm and between 2 pm and 5 pm
    On Monday, Tuesday and Thursday between 3 pm and 7 pm. On Friday between 3 pm and 6 pm
    Daily between 2 pm and 9 pm. Closed on December 24

Every other time on the site is a 24-hour `HH:MM`, so a row read "20:30" and
the next one "between 3.15 pm and 5 pm". `tidy()` turns the sentences into the
same clock and the shortest form that still says everything:

    Tue–Fri & weekends 11:00–18:00
    Mon–Sat 09:00–13:00 & 14:00–17:00
    Mon, Tue, Thu 15:00–19:00 · Fri 15:00–18:00
    Daily 14:00–21:00 · closed 24 Dec

It works sentence by sentence and each rule only rewrites what it recognises.
A sentence in words it does not know ("Starting in May…", "Opening
reception: …") keeps its words and still gets the 24-hour clock, so nothing
is ever dropped or guessed: the worst case is the source's own sentence.

Applied when the site is built (details.apply), like price.py: the page cache
keeps what the source wrote, and a better rule here heals every row at the
next build.
"""
from __future__ import annotations

import re
from typing import Optional

_DAYS = ["monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday"]
_SHORT = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]
_DAY = "|".join(_DAYS)
_MONTHS = ["january", "february", "march", "april", "may", "june", "july", "august",
           "september", "october", "november", "december"]
_MON = "|".join(_MONTHS)

#: "7.30 pm", "2:00 p.m.", "11 am", "noon". The half is required: a bare "7"
#: could be either, and guessing it is how a matinee becomes an evening.
_CLOCK = re.compile(
    r"\b(?:(noon|midday|midnight)|(\d{1,2})(?:\s?[.:h]\s?(\d{2}))?\s*([ap])(?:\.\s?m\.?|\s?m\b))", re.I)
_T = r"\d\d:\d\d"


def _clock(m: re.Match) -> str:
    if m.group(1):
        return "00:00" if m.group(1).lower() == "midnight" else "12:00"
    h, mins, half = int(m.group(2)), int(m.group(3) or 0), m.group(4).lower()
    if not 1 <= h <= 12 or mins > 59:
        return m.group(0)
    h = h % 12 + (12 if half == "p" else 0)
    return f"{h:02d}:{mins:02d}"


def _day_list(text: str) -> Optional[str]:
    """"Tuesday, Wednesday, Thursday, Friday and weekends" -> "Tue–Fri & weekends"."""
    t = text.strip().lower()
    m = re.fullmatch(rf"(?:from\s+)?({_DAY})s?\s+to\s+({_DAY})s?", t)
    if m:
        return f"{_SHORT[_DAYS.index(m.group(1))]}–{_SHORT[_DAYS.index(m.group(2))]}"
    weekends = bool(re.search(r"\b(?:and\s+)?(?:the\s+)?weekends?\b", t))
    t = re.sub(r"\b(?:and\s+)?(?:the\s+)?weekends?\b", " ", t)
    names = re.findall(rf"\b({_DAY})s?\b", t)
    if re.sub(rf"\b(?:{_DAY})s?\b|\band\b|[,&]|\s", "", t):
        return None                                   # something else is in there
    idx = sorted({_DAYS.index(n) for n in names})
    if not idx and not weekends:
        return None
    runs: list[list[int]] = []
    for i in idx:
        if runs and i == runs[-1][-1] + 1:
            runs[-1].append(i)
        else:
            runs.append([i])
    parts = []
    for r in runs:
        if len(r) >= 3:
            parts.append(f"{_SHORT[r[0]]}–{_SHORT[r[-1]]}")
        else:
            parts.extend(_SHORT[i] for i in r)
    out = ", ".join(parts)
    if weekends:
        out = f"{out} & weekends" if out else "Weekends"
    return out


def _dates(text: str) -> str:
    """"December 24" / "24 December" -> "24 Dec", wherever they stand."""
    def a(m: re.Match) -> str:
        return f"{int(m.group(2))} {m.group(1)[:3].capitalize()}"

    def b(m: re.Match) -> str:
        return f"{int(m.group(1))} {m.group(2)[:3].capitalize()}"
    text = re.sub(rf"\b({_MON})\s+(\d{{1,2}})(?:st|nd|rd|th)?\b", a, text, flags=re.I)
    return re.sub(rf"\b(\d{{1,2}})(?:st|nd|rd|th)?\s+(?:of\s+)?({_MON})\b", b, text, flags=re.I)


def _spans(text: str) -> str:
    """"between 09:00 and 13:00 and between 14:00 and 17:00" -> "09:00–13:00 & 14:00–17:00"."""
    t = re.sub(rf"\b(?:between|from)\s+({_T})\s+(?:and|to|until|till)\s+({_T})", r"\1–\2", text, flags=re.I)
    t = re.sub(rf"({_T})\s*[–—-]\s*({_T})", r"\1–\2", t)
    t = re.sub(rf"({_T}–{_T})\s*(?:,|and|&)\s*(?=(?:{_T})–)", r"\1 & ", t, flags=re.I)
    return re.sub(r"\s{2,}", " ", t)


def _sentence(raw: str) -> str:
    s = _dates(_spans(_CLOCK.sub(_clock, raw.strip())))
    s = re.sub(r"^\s*->\s*", "", s).strip(" .,;")
    if not s:
        return ""
    # "Closed on Monday and Saturday", "Closed on 24 Dec"
    m = re.fullmatch(r"(?:exceptionally\s+)?closed\s+(?:on\s+)?(.+)", s, re.I)
    if m:
        days = _day_list(m.group(1))
        return f"closed {days or m.group(1).strip()}"
    m = re.fullmatch(rf"last\s+(?:entrance|entry|admission)s?\s+(?:at\s+)?({_T})", s, re.I)
    if m:
        return f"last entry {m.group(1)}"
    # "<days> <times>", with the words Explore puts round them
    times = rf"(?:{_T}–{_T}(?: & {_T}–{_T})*|(?:from|at)\s+{_T})"
    m = re.fullmatch(rf"(?:on\s+)?(.*?)[\s,]*({times})", s, re.I)
    if m:
        who, when = m.group(1).strip(" ,"), m.group(2)
        when = re.sub(r"^(from|at)\s+", lambda x: x.group(1).lower() + " ", when, flags=re.I)
        if not who:
            return when
        if re.fullmatch(r"daily|every\s*day", who, re.I):
            return f"Daily {when}"
        days = _day_list(who)
        if days:
            return f"{days} {when}"
    # Days and nothing else: "On Monday, Wednesday, Thursday, Friday and weekends"
    days = _day_list(re.sub(r"^on\s+", "", s, flags=re.I))
    if days:
        return days
    if re.fullmatch(r"daily|every\s*day", s, re.I):
        return "Daily"
    return s                                          # its own words, 24-hour clock


def tidy(raw: Optional[str]) -> Optional[str]:
    """Opening hours in the site's one format, or None when there are none."""
    text = re.sub(r"\s+", " ", str(raw or "")).strip()
    if not text:
        return None
    # Clocks first: once "7.30 pm" and "2:00 p.m." are 19:30 and 14:00, a stop
    # and a space can only be the end of a sentence. "p.m." takes its own
    # stop with it, so a capital straight after a time starts a sentence too.
    marked = _CLOCK.sub(_clock, text)
    pieces = re.split(r"\.\s+|\s+->\s+|(?<=\d\d:\d\d)\s+(?=[A-Z])", marked)
    # A list of past closing days in figures tells nobody anything.
    pieces = [x for x in pieces if not re.match(r"\s*exceptional closure", x, re.I)]
    parts = [p for p in (_sentence(x) for x in pieces) if p]
    if not parts:
        return None
    # "Daily" then "10:00–12:00 & 14:00–17:00" as two sentences is one fact.
    merged: list[str] = []
    for p in parts:
        if merged and re.fullmatch(rf"{_T}–{_T}(?: & {_T}–{_T})*", p) \
                and not re.search(r"\d\d:\d\d", merged[-1]) and not merged[-1].startswith("closed"):
            merged[-1] = f"{merged[-1]} {p}"
        else:
            merged.append(p)
    out = " · ".join(merged)
    return out[0].upper() + out[1:] if out else None
