"""R4 (claude/HANDOFF_R4_RULES_SWEEP_2026-12-16.md s.6): the design rules' banned
forms, looked for in the made-up league's whole hub as a reader sees it: every
screen, pane, lazy part and player card, its text and its shown attributes
(tooltips, aria-labels, chart readouts), Compare's data and the column
definitions. claude/HUB_DESIGN_RULES_2026-12-12.md A.1, A.2, A.6, A.10, A.14.

    percent   a percent with more than one decimal ("64.03%"). Nick 12-16: title,
              playoff, Cup and seed odds and matchup win chances have one decimal
              everywhere (text.chance1), as do a move's or a trade's effect (below)
              and a record's win %; shares (FG%, start rate) are whole at their
              source (text.pct0, the lanes' recount tests)
    effect    a move's or a trade's effect on a chance without its one decimal
              (Nick 12-16): "40% → 43% ▲ 3%", "▲ 3%" on Advice, the Trade Center
              and the Best move lines. "40.0% → 43.2% ▲ 3.2%" there
    move      a change beside a percent with more than one decimal ("68.4% ▼ 0.42")
    week      "wk 8", "week 8", "week-8" anywhere; "W8" as a chart tick or
              beside another one. Allowed: "weeks 1–15" (a plural range is an
              ordinary word) and a streak ("W5": a run of wins, not a week)
    week_th   "Week 8" in a column head or a chart tick ("Wk 8" there)
    date      "Mon 12-14", "back 12-14", "11/30", ISO dates. Allowed: records
              ("10-2"), seasons ("14-15", "2025-26"), "Active 4/15 · IL 1/2" and
              a box score's shots ("10-14" under FG or FT: made and attempted)
    fp        an "FP" suffix on a number (FPPG is a stat's name)
    code      a manager's two-letter code in text (the monogram square is not
              text: lh-mono is left out of what is read)
    weekweek  "Week Week"
    footer    "Engine abc1234 ..." anywhere but League > Archive
    whole     DEC1 (Nick 12-17: "every single number ... should have one decimal point. FP, percents,
              all of it, everywhere"): a MEASURED number printed whole -- a whole percent, fantasy
              points ("760", "proj 1,612", "▲ 157 vs proj", "Spread Garrett −182", "Total 3,330"),
              a margin, an average, a chart tick, a cell under a measured column. Allowed (Nick OK'd
              12-17): counts (games, starts, adds, days, NBA box-score stats), records, ranks,
              seeds, dates and times, American odds, money, ratings (OVR, POT, DUR: a 40-99
              scale, like a grade) and a definition's own thresholds ("A+ from +20%")

A finding names the screen: "league [standings] (text): ... '40.0%'".

    python -m pytest tests/test_r4_rules_audit.py            the audit
    python tests/test_r4_rules_audit.py [players|market|...] the findings, listed

R4b's screens must be clean. R4a's are xfail until its work lands (LANES
below); the reviewer empties XFAIL then."""
import re
import sys
from collections import namedtuple
from html.parser import HTMLParser
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
if __name__ == "__main__":
    sys.path[:0] = [str(ROOT / "tests"), str(ROOT)]

import test_hub_v2 as T2

# =============================================================================
# the reader: the page as (screen, kind, tag, text) lines
# =============================================================================

Line = namedtuple("Line", "where kind tag text")

# an element that starts a new line of text: text in two of these never runs together
BLOCK = {"div", "section", "p", "td", "th", "tr", "li", "ul", "ol", "h1", "h2", "h3", "h4", "button", "option",
         "summary", "article", "header", "footer", "nav", "main", "table", "thead", "tbody", "label", "details",
         "select", "svg", "text", "template", "a"}
VOID = {"br", "img", "input", "meta", "link", "hr", "circle", "line", "rect", "path", "polyline", "source", "use"}
# the attributes a reader sees (a tap's tooltip, a chart's readout, a screen reader's words)
SHOWN = ("aria-label", "title", "placeholder", "alt", "data-tip-h", "data-tip-b", "data-tip-f", "data-head",
         "data-body", "data-label", "data-tip", "data-short")


class _Reader(HTMLParser):
    def __init__(self, start=""):
        super().__init__(convert_charrefs=True)
        self.stack, self.buf, self.out, self.skip, self.start = [], [], [], 0, start
        self.tables = []                             # per open table: [its column heads, the cell's place in its row]

    def where(self):
        w = self.start
        for _tag, lab, _mono in self.stack:
            if lab:
                w = lab[1:] if lab[0] == "=" else w + lab
        return w or "page"

    def flush(self):
        t = " ".join("".join(self.buf).split())
        self.buf = []
        if t:
            tags = [x[0] for x in self.stack]
            tag = next((k for k in ("text", "th", "td", "option") if k in tags), "")
            if self.tables and tag in ("th", "td"):
                heads, i = self.tables[-1]
                if tag == "th":
                    heads.setdefault(i, t)
                elif heads.get(i) in ("FG", "FT"):
                    tag = "shots"
                elif heads.get(i):
                    tag = f"td:{heads[i]}"                    # DEC1: the whole check reads a cell's column
            self.out.append(Line(self.where(), "text", tag, t))

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if tag in ("script", "style"):
            self.skip += 1
            return
        if tag in BLOCK:
            self.flush()
        else:
            self.buf.append(" ")
        if tag == "table":
            self.tables.append([{}, -1])
        elif self.tables and tag == "tr":
            self.tables[-1][1] = -1
        elif self.tables and tag in ("th", "td"):
            self.tables[-1][1] += int(a.get("colspan") or 1)
        cls = (a.get("class") or "").split()
        lab = None
        if tag == "section" and "data-route" in a:
            lab = "=" + a["data-route"]
        elif tag == "template":
            lab = "=" + a.get("id", "template")
        elif "data-pane-of" in a:
            lab = f" [{a['data-pane-of']}]"
        elif tag == "footer" and "v2-foot" in cls:
            lab = "=footer"
        elif "ti-card" in cls and self.where().startswith("v2-fo-"):
            lab = " ideas"                           # R4a's trade ideas card, drawn in Front office's Trade Center
        elif a.get("id") in ("app-header", "me-sheet", "issue-view", "forget-ask"):
            lab = "=" + a["id"]
        if tag not in VOID:
            self.stack.append((tag, lab, "lh-mono" in cls))
        for k in SHOWN:
            if a.get(k):
                self.out.append(Line(self.where(), k, tag, " ".join(a[k].split())))

    def handle_startendtag(self, tag, attrs):
        self.handle_starttag(tag, attrs)
        if tag not in VOID:
            self.handle_endtag(tag)

    def handle_endtag(self, tag):
        if tag in ("script", "style"):
            self.skip -= 1
            return
        if tag in VOID:
            return
        if tag in BLOCK:
            self.flush()
        else:
            self.buf.append(" ")
        if tag == "table" and self.tables:
            self.tables.pop()
        while self.stack:
            if self.stack.pop()[0] == tag:
                break

    def handle_data(self, d):
        if not self.skip and not any(m for _t, _l, m in self.stack):
            self.buf.append(d)


def lines(html: str, start: str = "") -> list:
    """Every line a reader can see of an HTML string, each with its screen."""
    r = _Reader(start)
    r.feed(html)
    r.close()
    r.flush()
    return r.out


def _strings(x):
    if isinstance(x, str):
        yield x
    elif isinstance(x, dict):
        for v in x.values():
            yield from _strings(v)
    elif isinstance(x, list):
        for v in x:
            yield from _strings(v)


_HUB = {}


def synth() -> dict:
    """The made-up league the audit reads: the shared synthetic payload, its
    Front office (the Trade Center in it) and its player cards. {"payload",
    "html", "cards": {key: html}}; built once per process."""
    if not _HUB:
        import shared_build
        import hub_v2_front_fixture as FF
        from test_hub_v2_players import synth_cards
        from modules.hub_v2 import publish
        with shared_build.timed():
            p = FF.add_front(T2.synth_payload())
            _HUB.update(payload=p, html=T2.render(FF.add_front(T2.synth_payload())),
                        cards=publish.card_html_all(p, synth_cards(p)))
    return _HUB


def hub_lines() -> list:
    """Every visible line of the synthetic hub (the page with all its parts
    inline, the cards, Compare's data, the column definitions)."""
    if "lines" not in _HUB:
        import json
        import shared_build
        s = synth()
        with shared_build.timed():
            out = lines(s["html"])
            for k, h in s["cards"].items():
                out += lines(h, start=f"card {k}")
            for m in re.finditer(r'<script type="application/json" id="([\w-]+)">(.*?)</script>', s["html"], re.S):
                name = {"v2-cmp": "compare", "v2-coldefs": "definitions"}.get(m.group(1))
                if name:
                    out += [Line(name, "data", "", " ".join(t.split()))
                            for t in _strings(json.loads(m.group(2).replace("<\\/", "</")))]
            _HUB["lines"] = out
    return _HUB["lines"]


def codes() -> list:
    """The made-up league's two-letter codes (the monograms), from the payload."""
    return sorted({t["mono"] for t in synth()["payload"]["v2"]["teams"].values()})


# =============================================================================
# the checks
# =============================================================================

DOW = r"(?:Mon|Tue|Wed|Thu|Fri|Sat|Sun)"
_PCT = re.compile(r"(?<![\d.])(?P<sign>[▲▼+−±-]\s?)?(?P<n>\d[\d,]*\.\d{2,})\s?%")     # Nick 12-16: one decimal is the hub's
_MOVE = re.compile(r"%\s*[▲▼–]\s*\d+\.\d{2,}")
# lower case: never right with a week's number ("Highest week 2,000", "Highest week 2024-25" are other numbers)
_WEEK = re.compile(r"\b(?:wk|week)[ -]?\d{1,2}\b(?![,.]\d|-\d)")
_WTICK = re.compile(r"^W\d{1,2}$")
_WPAIR = re.compile(r"\bW\d{1,2}\b(?:\s*(?:,|–|-|·|→|to|and)?\s*)\bW\d{1,2}\b")
_WEEKTH = re.compile(r"\bWeek \d+\b")
_ISO = re.compile(r"\b20\d\d-(?:0[1-9]|1[0-2])-(?:0[1-9]|[12]\d|3[01])\b")
_MMDD = r"(?:0[1-9]|1[0-2])-(?:0[1-9]|[12]\d|3[01])"
# a day's name, or a word that takes a date, then MM-DD; and any MM-DD written with a leading zero
# (a record never has one: "3-0", "10-2")
_DASH = re.compile(rf"\b{DOW} {_MMDD}\b|\b(?:back|Back|since|added|dropped|resets|joins|from|through|until|on|of|"
                   rf"FA|Trade|Traded|by|as of|plays from) {_MMDD}\b|(?<![\d-])(?:0\d-\d\d|\d\d-0\d)(?![\d-])|"
                   rf"\b{_MMDD} to {_MMDD}\b|⇄[^,]*, {_MMDD}\b")
_SLASH = re.compile(r"(?<!Active )(?<!IL )(?<![\d/])\d{1,2}/\d{1,2}(?![\d/])")
_BARE = re.compile(rf"^{_MMDD}$")
_FP = re.compile(r"\d\s?FP\b")
_ENGINE = re.compile(r"\bEngine [0-9a-f]{7}\b")
# a cell that is only "12-14" is a date on these screens; on League, Team > Stats and the manager page it is a record
_DATE_CELLS = re.compile(r"^(?:teams/|players|market|player|card |compare|home|matchups|v2-mk|v2-fo|v2-bx)")


# Nick, 12-16: a move's or a trade's effect on a chance has one decimal, before, after and change; only these
# screens show one. "title odds 24.0%. The closest move ... adds +0.1%" is a before with its change
_EFFECT_AT = re.compile(r"market \[advice\]|v2-fo-")
_D1 = r"(?:\d{1,2}|100)\.\d%"
_EFFECT = re.compile(rf"{_D1} → {_D1}|[▲▼+−]\s?{_D1}|(?<![\d.])0\.0%|(?<=title odds ){_D1}(?=\. The closest move)")
_EFFECT_WHOLE = re.compile(r"(?<!projection )[▲▼+−]\s?\d+%|(?<![\d.])\d+% → |→ \d+%")


# Nick, 12-16: a record's winning percentage keeps one decimal ("131-95 57.8%", "57.8% Win %": a record
# stat, like Yahoo's .578); A.1's whole percents are for chances (text.win_pct1)
_RECORD_PCT = re.compile(r"\b\d+-\d+(?:-\d+)? \d{1,3}\.\d%|\d{1,3}\.\d%(?= Win %)")


def _no_effects(x):
    """The line without a move's or a trade's effects (on the screens that show one) and without a
    record's winning percentage."""
    t = _RECORD_PCT.sub("", x.text)
    return _EFFECT.sub("", t) if _EFFECT_AT.match(x.where) else t


def _pct(x):
    """A percent with more than one decimal."""
    return [m.group(0).strip() for m in _PCT.finditer(_no_effects(x))]


def _week(x):
    out = [m.group(0) for m in _WEEK.finditer(x.text)] + [m.group(0) for m in _WPAIR.finditer(x.text)]
    return out + ([x.text] if x.tag == "text" and _WTICK.match(x.text) else [])


def _date(x):
    out = [m.group(0) for rx in (_ISO, _DASH, _SLASH) for m in rx.finditer(x.text)]
    return out + ([x.text] if _BARE.match(x.text) and x.tag != "shots" and (x.tag == "text" or _DATE_CELLS.match(x.where))
                  else [])


def _code(x):
    return [m.group(0) for m in re.finditer(r"\b(?:" + "|".join(codes()) + r")\b(?:\s+[−+-]?\d[\d.,]*%?)?", x.text)]


# DEC1: a measured number printed whole. A number's start, a whole number, no decimal after it
_W, _N, _E, _S = r"(?<![\w.,\d–-])", r"\d{1,3}(?:,\d{3})+|\d+", r"(?![\d,]*\.\d)(?![\d\w])", r"[+−±-]?"
_WHOLE_PCT = re.compile(rf"{_W}{_S}(?:{_N}){_E}%")
_WHOLE_BEFORE = re.compile(rf"{_W}{_S}(?:{_N}){_E}\s?(?:pts?\b|points?\b|proj\b|projected\b|vs proj\b|a week\b|PF\b|"
                           rf"PA\b|FPPG\b|FPTS\b|PAR\b|exp\.|since the close|title-odds points?|Fantasy points|"
                           rf"Bench points|Points lost|a season\b|per (?:game|start|week)\b)")
_WHOLE_AFTER = re.compile(rf"(?:\bproj|\bTotal|\bby|\bavg|\bTied|\bleague|\bPoints for|\bPoints lost|\bscored|"
                          rf"\bworth|\bSpread [A-Z][a-z]+) {_S}(?:{_N}){_E}(?!\s?(?:games?|starts?|teams?|players?|of\b|"
                          rf"days?|weeks?|seasons?|picks?|adds?|-\d|[–-]\d|Q\b))")
_WHOLE_SIGNED = re.compile(rf"{_W}[+−](?:{_N}){_E}(?!\s?(?:starts?\b|games?\b|adds?\b|days?\b|pickups?\b|/|"
                           rf"B\b|Short\b|more\b|others?\b|for you\b|[MTWFS] \d))")
# what stays whole on purpose (the handoff's s.1): a definition's thresholds, the box score's own counts
# ("59 pts vs 77": NBA points), American odds ("+135 underdog", "at +600", "−178 / +178")
_WHOLE_OK = re.compile(r"from [+−]?\d+%|[+−]?\d+% means \d+%|over \d+%|0-100%|\d+% (?:above|below)|more than \d+%|"
                       r"\b\d+ pts vs \d+\b|\b\d+ pts, \d+ reb|(?:(?:Moneyline|ML) )?[+−]\d{3,} / [+−]\d{3,}|(?:at|is) [+−]\d{3,}|"
                       r"[+−]\d{3,} (?:underdog|favou?rite)|\d+ a week allowed|less than \d+%|(?:top|bottom) \d+%|\d+ points? (?:per dollar|of credit)|[+−]\d+ (?:means|winning)|"
                       r"(?:Money|Champion) [+−±]\d+|\+\d+ on grey|(?:activation|this move) [+−]\d+|"
                       r"\b(?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec) \d{1,2}\b|\d+ (?:point|points) (?:of|on) (?:grey|the)|\bavg \d+(?=[,.]\d)")
# a cell under one of these heads is a measured number (case matters: "PTS" is the NBA's, a count)
_WHOLE_HEADS = {"Pts", "FP", "FPTS", "FPPG", "Proj", "Proj FPPG", "Total", "Total FP", "PF", "PA", "L14", "L7", "L30",
                "vs proj", "Pts/wk", "Margin", "Score", "Keep %", "Avail", "Bench pts", "Value", "Avg", "Points",
                "Points for", "Tot FP", "Last 14", "Win %", "Proj pts"}


# VTY2 (the mock Nick approved 12-25): Value to you and its differences are whole numbers: they're good to a few
# points at best, and an Edge has to be the difference of the two numbers a reader sees
_WHOLE_COLUMNS = {"Value to you", "Edge", "Value to his team", "Worth more to"}


def _whole(x):
    """DEC1: a measured number printed whole (see the module's docstring)."""
    head = x.tag.split(":", 1)[1] if x.tag.startswith("td:") else ""
    if head.replace(" \u25be", "") in _WHOLE_COLUMNS:
        return []
    t = _WHOLE_OK.sub(" ", x.text)
    out = [m.group(0) for rx in (_WHOLE_PCT, _WHOLE_BEFORE, _WHOLE_AFTER, _WHOLE_SIGNED) for m in rx.finditer(t)]
    if head.replace(" ▾", "") in _WHOLE_HEADS and re.fullmatch(rf"{_S}(?:{_N})%?", x.text):
        out.append(x.text)
    if x.tag == "text" and x.kind == "text" and re.fullmatch(rf"{_S}(?:{_N})%", x.text):
        out.append(x.text)                                             # a chart's percent tick
    return out


CHECKS = {
    "percent": _pct,
    "move": lambda x: [m.group(0) for m in _MOVE.finditer(_no_effects(x))],
    "effect": lambda x: _EFFECT_WHOLE.findall(x.text) if _EFFECT_AT.match(x.where) else [],
    "week": _week,
    "week_th": lambda x: [m.group(0) for m in _WEEKTH.finditer(x.text)] if x.kind == "text" and x.tag in ("th", "text")
    else [],
    "date": _date,
    "fp": lambda x: [m.group(0) for m in _FP.finditer(x.text)],
    "code": _code,
    "weekweek": lambda x: re.findall(r"\bWeek Week\b", x.text),
    "footer": lambda x: [] if x.where == "league [archive]" else _ENGINE.findall(x.text),
    "whole": _whole,
}


def findings(check: str, where=None) -> list:
    """The check's findings as text, each naming its screen; where: a screens regex."""
    rx = re.compile(where) if where else None
    out = []
    for x in hub_lines():
        if rx is None or rx.match(x.where):
            out += [f"{x.where} ({x.kind}): {x.text[:90]!r} has {f!r}" for f in CHECKS[check](x)]
    return list(dict.fromkeys(out))


# =============================================================================
# the screens, one owner each (the handoff's s.2)
# =============================================================================

SCREENS = {
    # R4b
    "frame": r"(?:page|footer|app-header|me-sheet|issue-view|forget-ask)$",
    "home": r"home",
    "matchups": r"matchups|v2-bx",
    "my team": r"(?:teams|v2-fo-|v2-ts-)(?!.* ideas$)",
    "trade ideas": r"v2-fo-.* ideas$",
    "league": r"league|v2-lg-",
    "manager": r"manager/",
    "definitions": r"definitions",
    # R4a
    "players": r"players",
    "player card": r"player$|player |card ",
    "compare": r"compare",
    "market": r"market|v2-mk-",
}
R4A = ("players", "player card", "compare", "market")
XFAIL = {}                                                                       # R4a landed: every screen must hold


def test_every_screen_has_an_owner_and_every_owner_a_screen():
    ws = {x.where for x in hub_lines()}
    owners = {w: [s for s, rx in SCREENS.items() if re.match(rx, w)] for w in ws}
    assert not {w: o for w, o in owners.items() if len(o) != 1}
    assert {o[0] for o in owners.values()} == set(SCREENS)


@pytest.mark.parametrize("check", list(CHECKS))
@pytest.mark.parametrize("screen", [pytest.param(s, marks=pytest.mark.xfail(reason=XFAIL[s], strict=False))
                                    if s in XFAIL else s for s in SCREENS])
def test_the_rules_hold(screen, check):
    bad = findings(check, SCREENS[screen])
    assert not bad, f"{len(bad)} on {screen}:\n" + "\n".join(bad[:40])


def test_the_audit_bites():
    """Each check catches its banned form and lets the allowed ones through."""
    c = codes()[0]

    def hit(check, text, where="home", tag="", kind="text"):
        return bool(CHECKS[check](Line(where, kind, tag, text)))
    for check, text in (("percent", "64.03% to win"), ("percent", "▲ 6.25%"), ("percent", "Marcus 57.25%"),
                        ("move", "40.0% ▲ 6.25"),
                        ("week", "through week 8"), ("week", "20-21 wk 17"), ("week", "ended wk19"), ("week", "the week-6 preview"),
                        ("week", "W1 W2 W3"), ("week", "W6–W8"),
                        ("date", "Mon 12-07"), ("date", "IL · back 12-14"), ("date", "Mon 11/30 · 6:11 AM"),
                        ("date", "points through 2026-12-01"), ("date", "FA 11-09"), ("date", "10-19 to 10-25"),
                        ("date", "12-14"), ("date", "Marcus ⇄ Jordan, 12-01"),
                        ("fp", "90.0 FP"), ("code", f"{c} 64%"), ("code", f"{c} −64"), ("code", f"now {c} 40.0%"),
                        ("weekweek", "Week Week 3"), ("footer", "Engine abc1234 · actual points")):
        assert hit(check, text), (check, text)
    assert hit("week", "W3", tag="text") and hit("week_th", "Week 8", tag="th")
    for text in ("40.0% → 43.2% ▲ 3.2%", "▲ 2.7%", "▼ 12.0%", "0.0%",                      # one decimal, there only
                 "Your roster as it is: title odds 24.0%. The closest move (+ A − B) adds +0.1%"):
        assert not any(hit(k, text, where="market [advice]") for k in ("percent", "move", "effect")), text
        assert not hit("percent", text, where="league [standings]"), text               # Nick 12-16: one decimal everywhere
    for text in ("40% → 43% ▲ 3%", "▲ 3%", "52.0% → 55% ▲ 3.0%"):
        assert hit("effect", text, where="v2-fo-Marcus ideas") and not hit("effect", text), text
    assert not hit("percent", "title odds 24.0%", where="market [advice]")                 # a chance: one decimal (12-16)
    for check, text in (("percent", "64%"), ("percent", "<0.1%"), ("percent", "▲ 0.4%"), ("percent", "45.0 FPPG"),
                        ("percent", "64.0% to win"), ("percent", "Marcus 57.2%, Tyler 42.8%"),
                        ("move", "40% ▲ 6"), ("move", "68.4% ▼ 0.4"), ("move", "12.5 ▲ 2.0"),
                        ("week", "Week 8"), ("week", "Wk 8"), ("week", "weeks 1–15"), ("week", "longest run W5"),
                        ("week", "W 9"), ("week", "Highest week 2,000"), ("date", "2nd, 11-10."), ("date", "Mon Dec 14"), ("date", "Dec 14–20"), ("date", "Marcus · 3-0"),
                        ("date", "2025-26"), ("date", "14-15"), ("date", "Active 4/15 · IL 1/2."),
                        ("date", "W-L 11-10"), ("fp", "45.0 FPPG"), ("code", "Marcus 64%"), ("footer", "Engine")):
        assert not hit(check, text), (check, text)
    assert not hit("date", "12-14", where="league [standings]", tag="td")                # a record there
    shots = [x.tag for x in lines("<table><tr><th>Min</th><th>FG</th></tr><tr><td>12-14</td><td>10-14</td></tr></table>")]
    assert shots == ["th", "th", "td:Min", "shots"]                                     # a box score's made-attempted
    assert not hit("date", "10-14", where="v2-bx-t1", tag="shots") and hit("date", "10-14", where="v2-bx-t1", tag="td")
    assert hit("date", "10-19", where="v2-lg-awards", tag="text")                        # a chart's end label
    assert not hit("week", "W1", where="league [standings]", tag="td")                   # a streak
    assert not hit("footer", "Engine abc1234", where="league [archive]")
    # DEC1: a measured number printed whole fails; a count, record, rank, date, odds, money or a rating passes
    for text, tag in (("760", "td:Pts"), ("Marcus 64% ▼ 1", ""), ("▲ 157 vs proj", ""), ("proj 1,612", ""),
                      ("Spread Garrett −182", ""), ("Total 3,330", ""), ("Final: Marcus by 158", ""), ("0%", "text"),
                      ("Keep chance 90%", ""), ("Marcus +34 a week", ""), ("league avg 857", ""), ("7,412 PF", ""),
                      ("Garrett 75%", "")):
        assert hit("whole", text, tag=tag), text
    for text, tag in (("760.0", "td:Pts"), ("Marcus 64.0% ▼ 1.0", ""), ("▲ 157.3 vs proj", ""), ("proj 1,612.0", ""),
                      ("Spread Garrett −181.5", ""), ("Total 3,330.0", ""), ("0.0%", "text"), ("23", "td:PTS"),
                      ("1 game · 23 pts, 10 reb, 5 ast", ""), ("Points, shooting Marcus +6.5 155 pts vs 146", ""),
                      ("Moneyline −178 / +178", ""), ("he is the +135 underdog", ""), ("3-0 · 2nd · #1 · seed 2", ""),
                      ("Mon Dec 14 · 8 NBA games", ""), ("+1 start for you +0 starts", ""), ("$180", ""),
                      ("+152", "td:Value to you"), ("Jordan +29", "td:Worth more to"),       # VTY2
                      ("A+ from +20%, A from +10%", ""), ("93", "td:OVR"), ("Wk 9 · 15 starts · 0 idle", "")):
        assert not hit("whole", text, tag=tag), text


def test_the_reader_leaves_out_the_monogram_and_reads_what_is_shown():
    got = lines('<section class="v2-screen" data-route="home"><span class="lh-mono x">GC</span><b>40</b><span>%</span>'
                '<div data-pane-of="win" data-tip-b="Wk 9"><svg><text>0%</text><text>50%</text></svg></div></section>'
                '<template id="v2-t1"><p>a &amp; b</p></template><script>var x="no";</script>')
    assert [(x.where, x.kind, x.text) for x in got] == [
        ("home", "text", "40 %"), ("home [win]", "data-tip-b", "Wk 9"), ("home [win]", "text", "0%"),
        ("home [win]", "text", "50%"), ("v2-t1", "text", "a & b")]


if __name__ == "__main__":
    want = sys.argv[1:] or list(SCREENS)
    for s_ in want:
        for k_ in CHECKS:
            for f_ in findings(k_, SCREENS[s_]):
                print(f"{s_:12} {k_:9} {f_}")
