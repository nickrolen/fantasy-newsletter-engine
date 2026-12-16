"""
hub_v2/text.py -- clean() for the new hub's renderers (5c): the payload
string, lore-tag-free and HTML-escaped (live_lines_page.clean, rule 21), and
NOTHING ELSE.

Why (5c, Nick's phone, 11-20): League > History > Champions printed a team's
whole dict as its name -- "{'cls': 'lh-t-orange', 'slot': ...}" -- because the
view replaced a string with a dict and str() printed it. The renderers print
strings; a dict, a list, a bool, None or a number reaching one is a bug at its
source (the engine or the view), so this clean() RAISES on anything that is
not a str instead of printing its repr. Fix the source, never convert at the
call.

R4 (12-16): THE HUB'S FORMATS live here too, once each (HUB_DESIGN_RULES A.1,
A.10): the engine side of every screen calls them on the engine's own number or
date, so a number is rounded once, at the print.
    pct0(64.0) "64%"       pct_move(-2.2) ("\u25bc 2", "down")     pct_signed(-0.4) "\u22120.4%"
    pct1(43.2) "43.2%"     pct_move1(3.2) ("\u25b2 3.2", "up"): a move's or a trade's effect on a chance only
    chance1(68.4) "68.4%": title, playoff, Cup and seed odds and matchup win chances, everywhere (Nick 12-16);
        their changes pct_move1. pct0 is for shares only (FG%, start rate, lineup fill)
    day_text(d) "Mon Dec 14"   md_text(d) "Dec 14"   stamp(dt) "Mon Dec 14, 12:05 AM"
    span_text(a, b) "Dec 14\u201320" / "Nov 30\u2013Dec 6"
    hub_words(text): an ENGINE SENTENCE from outside the hub (an award's line, a tag's "back 12-14", a
        run's cause) with its dates and weeks in those forms; its numbers are never touched.
"""
from __future__ import annotations

import re as _re
from datetime import date, datetime

from ..live_lines_page import clean as _clean

MINUS = "\u2212"
NDASH = "\u2013"
UP, DOWN = "\u25b2", "\u25bc"


class NotAString(TypeError):
    """A renderer was handed something that is not a payload string."""


def colh(table: str, key: str) -> str:
    """5d1 s.5: the attributes that make a column header open its definition
    (modules/hub_v2/infotips.COLUMNS): RAISES KeyError for a column with no
    definition, so a new column can't ship without one."""
    from .infotips import column
    column(table, key)
    return f' data-colh="{table}|{key}" aria-haspopup="dialog" aria-expanded="false"'


def colh_btn(table: str, key: str, inner_html: str) -> str:
    """A header that sorts nothing: a button that opens its definition."""
    return f'<button type="button" class="v2-tap v2-colh"{colh(table, key)}>{inner_html}</button>'


def clean(value) -> str:
    if type(value) is not str:
        r = repr(value)
        raise NotAString(f"clean() takes a payload string, not {type(value).__name__}: "
                         f"{r[:80] + '...' if len(r) > 80 else r}")
    return _clean(value)


# =============================================================================
# the hub's formats (R4; rules A.1 and A.10): one definition each
# =============================================================================

def pct0(x: float) -> str:
    """A chance or a share as the hub prints it (rule A.1): a whole percent,
    "<1%" under 1 and ">99%" over 99. A share can be below zero (a category
    that costs points): "\u221216%". The engine's number is unchanged; only its
    print."""
    v = float(x)
    if v < 0:
        return pct_signed(v)
    if v < 1:
        return "<1%" if v > 0 else "0%"
    if v > 99:
        return ">99%" if v < 100 else "100%"
    return f"{v:.0f}%"


def pct_move(x: float) -> tuple:
    """(text, dir) of a change in points of a percent (rule A.1: whole points,
    one decimal only under 1): "\u25b2 3", "\u25bc 0.4"; ("", "flat") when it
    rounds to nothing."""
    v = round(float(x), 1)
    if v == 0:
        return "", "flat"
    t = f"{abs(v):.1f}" if abs(v) < 1 else f"{abs(float(x)):.0f}"
    return (f"{UP} {t}", "up") if v > 0 else (f"{DOWN} {t}", "down")


def chance1(x: float) -> str:
    """A title, playoff, Cup or seed chance, or a matchup's win chance (0-100), as the hub prints it:
    one decimal, "68.4%", everywhere (Nick 12-16: "both title odds and matchup win chance is one
    decimal EVERYWHERE"); "<0.1%" and ">99.9%" at the ends, "0.0%" and "100.0%" only when exact.
    Its change is pct_move1's one decimal. Shares (FG%, start rate, lineup fill) stay pct0's whole."""
    v = float(x)
    if v <= 0:
        return "0.0%"
    if v >= 100:
        return "100.0%"
    if v < 0.05:
        return "<0.1%"
    if v > 99.95:
        return ">99.9%"
    return f"{v:.1f}%"


def win_pct1(frac: float) -> str:
    """A record's winning percentage (0-1: (W + T/2) / games), one decimal: "57.8%" (Nick 12-16: a
    record stat, like Yahoo's .578, keeps its decimal; rule A.1's whole percents are for chances)."""
    return f"{100.0 * float(frac):.1f}%"


def pct1(x: float) -> str:
    """A chance before or after a move or a trade (Nick 12-16): one decimal, "43.2%", so it reads
    beside its change (pct_move1). A chance that stands alone is pct0's whole percent."""
    return f"{float(x):.1f}%".replace("-", MINUS)


def pct_move1(x: float) -> tuple:
    """(text, dir) of a move's or a trade's change in a chance, in points (Nick 12-16): one
    decimal, "\u25b2 3.2", "\u25bc 0.4"; ("", "flat") when it rounds to nothing."""
    v = round(float(x), 1)
    if v == 0:
        return "", "flat"
    return (f"{UP} {v:.1f}", "up") if v > 0 else (f"{DOWN} {-v:.1f}", "down")


def pct_signed(x: float) -> str:
    """A signed gap in percent (vs projection): "+2%", "\u22120.4%", "0%": whole,
    one decimal only under 1 (rule A.1's change)."""
    v = round(float(x), 1)
    if v == 0:
        return "0%"
    t = f"{abs(v):.1f}" if abs(v) < 1 else f"{abs(float(x)):.0f}"
    return ("+" if v > 0 else MINUS) + t + "%"


def md_text(d: date) -> str:
    """A date without its day's name: "Dec 14"."""
    return f"{d:%b} {d.day}"


def day_text(d: date) -> str:
    """A date in text (rule A.10): "Mon Dec 14"."""
    return f"{d:%a} {md_text(d)}"


def stamp(dt: datetime) -> str:
    """A run's moment: "Mon Dec 14, 12:05 AM" (the league clock's own time, as given)."""
    h = dt.strftime("%I").lstrip("0") or "12"
    return f"{day_text(dt)}, {h}:{dt:%M} {dt:%p}"


def span_text(a: date, b: date) -> str:
    """A range of days: "Dec 14\u201320", "Nov 30\u2013Dec 6"; one day alone is itself."""
    if a == b:
        return md_text(a)
    return f"{md_text(a)}{NDASH}" + (str(b.day) if (a.year, a.month) == (b.year, b.month) else md_text(b))


_MON = ("Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec")
_MD = r"(0[1-9]|1[0-2])[-/](0[1-9]|[12]\d|3[01])"
# an MM-DD is a date after a day's name or one of these words (a W-L record or a season, "10-12",
# "14-15", never follows one); any other is left alone
_DAYS = r"Mon|Tue|Wed|Thu|Fri|Sat|Sun"
_DATED = _re.compile(rf"\b({_DAYS}|back|Back|since|added|dropped|on|until|through|joins|joined|resets|FA|"
                     rf"Trade|plays from|made|set|review|deadline)( \(?){_MD}(?![-/\d])")
_SLASHED = _re.compile(rf"\b({_DAYS}) (1[0-2]|[1-9])/(3[01]|[12]\d|[1-9])(?![/\d])")       # the moves feed's "Mon 11/30"
_ISO = _re.compile(r"\b20\d\d-(0[1-9]|1[0-2])-(0[1-9]|[12]\d|3[01])\b")
_WEEK = _re.compile(r"\b(week|wk)([ -]?)(\d+)\b")


def hub_words(text: str) -> str:
    """An engine sentence's dates and weeks in the hub's forms (rule A.10):
    "back 12-14" -> "back Dec 14", "Mon 11/30" -> "Mon Nov 30", "2026-12-01" ->
    "Dec 1", "week 8" and "week-8" -> "Week 8", "wk 8" -> "Wk 8". Words and
    numbers are otherwise as written (a percent is rounded where the engine's
    number is, never here). For sentences made outside the hub's modules; the
    hub's own strings are made right at their source."""
    if type(text) is not str:
        raise NotAString(f"hub_words() takes a string, not {type(text).__name__}")
    t = _DATED.sub(lambda m: f"{m.group(1)}{m.group(2)}{_MON[int(m.group(3)) - 1]} {int(m.group(4))}", text)
    t = _SLASHED.sub(lambda m: f"{m.group(1)} {_MON[int(m.group(2)) - 1]} {int(m.group(3))}", t)
    t = _ISO.sub(lambda m: f"{_MON[int(m.group(1)) - 1]} {int(m.group(2))}", t)
    return _WEEK.sub(lambda m: f"{m.group(1).capitalize()} {m.group(3)}", t)
