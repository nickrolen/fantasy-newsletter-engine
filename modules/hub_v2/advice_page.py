"""
hub_v2/advice_page.py -- AR1 (claude/HANDOFF_AR1_ADVICE_REDESIGN_2026-11-29.md
s.2; the approved mock a1-a4): THE ENGINE SIDE of Market > Advice, redesigned
around the 3-week grid. Nick, 11-29: "regardless of what time frame I'm
picking ... I as a manager will always want to see the game grid over, say,
the next 3 weeks, and how my game grid will change if I make the move being
suggested." The grid is constant and the goal is a lens: the goal chips
re-rank one list of moves; they never change the grid.

ONE TEAM PER SCREEN: the "I'm..." pick's (none picked: the first team in page
order, and a line saying how to pick); "Other teams" switches without
changing the pick. Each team's view is its own lazy part when published.

    advice = {"intro", "foot", "error", "empty", "order": [manager],
              "teams": {manager: team view}}
    team view = {"m", "head": {"adds", "window"}, "grid": [week],
                 "chips": [{"key", "chip"}], "panes": {chip key: pane},
                 "moves": {move id: move}, "default": chip key}
    pane = {"title", "sub", "vs", "rows": [row], "stop", "asof", "adds",
            "packs": None or {"left", "buttons": [{"k", "on", "off"}], "lists": {"2": [pack row]},
                              "empty": {"2": line}}}
    row  = {"id", "rank", "add", "lines", "why", "value", "label", "pending": bool}
    pack row = {"id", "rank", "moves": [{"add", "lines"}], "il": [line], "why", "value", "label",
                "weak": line}
    move = {"id", "head", "grid": moved weeks, "notes", "tiles", "cost",
            "cmp": {...}, "roster": "now"}

MN1 (Nick, 12-10): every chip lists moves made NOW (this horizon, this week's
adds); no claim weeks. The grid starts at the first week a move made now can
change: the horizon's first week and the next two (advice_goals.grid_weeks;
the engine's "grid_weeks"); after a window Monday's close, until the nightly
re-prices, the next three weeks with the one closed line. Out of adds: no
rows or packages on any chip, the calendar's line (advice_live.no_adds_text);
the IL decisions (the activation, keeping him in IL, an early activation, the
hold) still show, as they use no add.

THE NUMBERS ARE THE ENGINE'S: each option and step is advice_latest.json's
(options, dwp_grid, title_odds, also_wanted_by: advice_goals.entry and
balanced_entry); the grid and each move's days are ranges' (day_fill,
move_days: Team > Schedule's own fill), memoised across chips so a move shown
under several goals is filled once per day. Strings are made here (and in
grid.py); the page prints.

AR4 (claude/HANDOFF_AR4_ADDS_TO_USE_2026-12-08.md): the "adds to use"
selector on the chips advice_latest's goals mark "packages" (Balanced and the
near weeks): 1 lists the single moves as before; 2 and 3 list the engine's
packages (advice_goals.packages_entry), each opening ONE grid with every move
of the package from its join day. A count past the adds left in the goal's
budget week is a disabled button with its line. The plan's "Then" row is gone
(Nick, 12-08). Each earlier step on a grid is applied from its OWN join day
("from"), never the horizon's effective date for a later claim (Nick, 12-08:
a claim joining 12-21 had been drawn from 12-14).

GG1 (12-30, claude/HANDOFF_GG1_GAMES_GRID_DO_NOTHING_2026-12-30.md): THE GRID IS "DO NOTHING", THEN "ONLY THIS MOVE".
Where the file carries them (goals "do_nothing": modules/do_nothing.py), the grid with no move is the roster as it is
plus the posted moves, a tapped move is that plus only the move, and the cells, the borders, the totals, Win % by week,
Proj points, the starts line and compare all read those two. A move's entry then has "states": one per choice of who
goes when a player comes back from IL (the first is the default, "leave him in IL"), each with its weeks, cards, tiles
and compare numbers. The title odds, the row's own number and the ranking stay the realistic plan's. An option without
them (a file from before, or one that failed) draws as before, and never compares with one that has them.
"""

from __future__ import annotations

import json
from datetime import date
from typing import Callable, Dict, List, Optional, Sequence

from . import grid as gd
from .text import hub_words, pct_move1, num1, signed1, signed_wins, printed1

DOT = " · "
MINUS = "−"
RSQ = "\u2019"                 # GD1: "Wagner\u2019s return" (the hub's apostrophe)
DASH = "—"
# AR2 s.4: an option whose goal number is within the noise of option 1's (advice_goals.near_top)
def updated_short(text) -> str:
    """HC1 K13: advice_live's "Updated 12:31 PM after the nightly run." as
    "Updated 12:31 PM." (what ran it is ours); any other text as it is."""
    t = str(text or "")
    if t.startswith("Updated ") and " after " in t:
        return t.split(" after ", 1)[0] + "."
    return t


def priced_text(as_of) -> str:
    """HC1 K13: a far goal's "As of 1:12 AM." as "Priced 1:12 AM" (no "in the nightly")."""
    t = str(as_of or "").strip().rstrip(".")
    return ("Priced " + t[len("As of "):]) if t.startswith("As of ") else (f"Priced{DOT}{t}" if t else "Priced")


NEAR_TOP = "≈ #1"
FLAT_SHOWN = 0.005             # advice_v2.FLAT_WIN: under it a win-chance change is no clear gain
# AB1: a postseason goal's number (its race's chance) and its list's sub line
BRACKET_LABELS = {"semifinal": "semifinal win %", "playoff_title": "Playoff Champion %", "cup": "Cup %"}
BRACKET_RANKED = {"semifinal": "your semifinal win chance", "playoff_title": "your Playoff Champion chance",
                  "cup": "your Cup chance"}
NDASH = "–"

PICK_LINE = "Pick your team with I’m… at the top."
GOAL_UNPRICED = "This goal could not be priced for this team this run. Balanced’s advice stands."
VS_TEXT = {"same": "Same top move as Balanced",
           "noise": "Not clearly better than Balanced’s move for this goal"}
HIDDEN_TEXT = "No matchup in these weeks."
GOALS_PENDING_TEXT = "Priced in the next nightly run (12:01 AM)."
HOLD_TEXT = "Balanced keeps a returner in IL this week, which blocks every move."
# the whole run's failure (view "error") or, AF1 (12-16), one team's (its Balanced pane's line)
FAILED_TEXT = "Advice could not be updated. The last pick is not shown: it may no longer stand."
# Nick, 11-30: after the window closes, the hub (the closing run's) reuses the
# 4 PM pricing until the nightly; its Monday moves can't be made any more
ON_TOP_TEXT = "The moves below are on top of this."
CLOSED_TEXT = "This week’s window closed. New advice after tonight’s 12:01 AM run."
# AR4: the "adds to use" selector (Nick's approved mock, 12-08)
PACK_LABEL = "Adds to use"
PACK_NEED = "{k} needs a {nth} add (you have {left})"
PACK_NONE = "No {n}-move package beats your roster as it is."
_NTH = {1: "first", 2: "second", 3: "third", 4: "fourth", 5: "fifth"}
_ORD = {2: "2nd", 3: "3rd", 4: "4th", 5: "5th"}
_WORDS = {2: "two", 3: "three", 4: "four", 5: "five"}


# AP1 (claude/ADVICE_REAL_PLANS_2026-12-21.md): a plan's own lines -- the returner it keeps in IL, the spots it
# leaves open, and who comes back and goes at the next window; and a cap whose best plan is no plan
CAP_NONE = "No add beats your roster as it is with {n}."
CAP_NONE_ACT = "Activate {who}; no add beats it with {n}."


def plan_lines(d: dict, k: int, left: int, cards: bool = False) -> list:
    """AP1: the lines of a plan that carries advice_v2.plan_facts ([] for an advice file from before it).
    k: the "adds to use" it is listed under; left: his adds left. cards (GG1): the returners' cards under the
    grid say who comes back and who goes, so the next window's line is left out."""
    if "start" not in d:
        return []
    out = []
    held = list(d.get("held") or [])
    nx = d.get("next") or {}
    if held:
        out.append(f"{' and '.join(held)} stay{'' if len(held) > 1 else 's'} in IL this week")
    n = int(d.get("open") or 0)
    if n:
        spots = f"{n} spot{'' if n == 1 else 's'} left open"
        out.append(spots + (f": tap {k + 1} to see {'it' if n == 1 else 'one'} filled" if k < left else ""))
    if not cards and (nx.get("drops") or (held and nx.get("back"))):
        when = gd.dmd(date.fromisoformat(nx["day"]))
        bits = ([f"{' and '.join(nx['back'])} back"] if nx.get("back") else []) + \
               ([f"{' and '.join(nx['drops'])} dropped"] if nx.get("drops") else [])
        out.append(f"{when}: {', '.join(bits)}")
    return out


def cap_empty(k: int, act: Optional[dict]) -> str:
    """AP1 rule 6: nothing within the cap beats the plain activation, or the roster as it is."""
    n = f"{k} add{'' if k == 1 else 's'}"
    gone = set((act or {}).get("drops") or [])
    who = [x for x in (act or {}).get("back") or [] if x not in gone]
    return CAP_NONE_ACT.format(who=" and ".join(who), n=n) if who else CAP_NONE.format(n=n)


def exact_empty(k: int) -> str:
    """Nick 12-25: "2" and "3" list plans of exactly that many adds; none beats the roster as it is."""
    return f"No {_word(k)}-add plan beats your roster as it is."


def fewer_line(n: int) -> str:
    """Nick 12-25: a smaller plan ranks above everything under this count: said once, not listed again."""
    uses = "no add" if n == 0 else f"{n} add{'' if n == 1 else 's'}"
    return f"The best plan with {uses} ranks higher: tap {max(1, n)}."


def _nth(k: int) -> str:
    return _NTH.get(int(k), f"{int(k)}th")


def _word(k: int) -> str:
    return _WORDS.get(int(k), str(int(k)))


def il_lines(x: dict, cards: bool = False) -> list:
    """AR4: what a package's move needs from the IL slots, said plainly
    (Nick, 12-08: "if an IL change is needed to make the recommendation
    possible, it says so"), and an IL move's follow-up drop."""
    out = []
    k = x.get("kind")
    if k == "il_add":
        out.append(f"{x['to_il']} to IL: needed to fit {x['add']}")
    elif k == "il_swap":
        out.append(f"{x['to_il']} to IL, {x['drop']} out of it: needed to fit {x['add']}")
    elif k == "il_stash":
        bw = x.get("back_week")
        out.append(f"{x['add']} straight to IL (no drop)" + (f", back Week {bw}" if bw else ""))
    sw = x.get("standin_week")
    if sw and x.get("drop") and k != "il_stash":
        out.append(f"a free agent fills {x['drop']}’s spot (Week {sw}, uses an add)")
    fu = x.get("followup_drop")
    if fu and not cards:                                  # GG1: the returner's card says who goes
        who = x.get("to_il") or x.get("add")
        out.append(f"{fu} dropped when {who} returns" if fu != who else        # AF1: for another returner
                   f"{fu} dropped from IL at the next window")
    return out


def title_out_words(t: dict) -> str:
    """Why Rest of season counts wins for him (advice_goals.title_out)."""
    return f"your title odds are under {100 * float(t['under']):g}%" if t.get("under") else "the title race is settled"


def weak_line(k: int, gain: float, goal: dict) -> str:
    """AR4: the weak last add: "The 2nd add is worth only +0.3%: worth keeping it?". A change in a
    chance, so one decimal (Nick 12-16)."""
    ws = [int(w) for w in goal.get("weeks") or []]
    if goal.get("target") == "wins" and len(ws) > 1:
        v = f"{signed_wins(gain)} wins"
    else:
        v = _said(_pct(gain))
    nth = _ORD.get(int(k), f"{int(k)}th")
    if gain > 0:
        return f"The {nth} add is worth only {v}: worth keeping it?"
    return f"The {nth} add adds nothing ({v}): worth keeping it?"


class AdvicePageError(RuntimeError):
    pass


def keep_line(k: dict) -> str:
    """H55, the fourth option's line: "keep Hurt in IL · moves still open
    (tagged Q)." -- short (the hub text rule); the numbers are advice_show's
    and the ⓘ's."""
    back = list(k.get("back") or [])
    if not back:
        raise AdvicePageError("the keep option names no returner")
    who = back[0] if len(back) == 1 else " and ".join(back)
    tags = sorted({str(t) for t in (k.get("tags") or {}).values()})
    return f"keep {who} in IL{DOT}moves still open" + (f" (tagged {'/'.join(tags)})." if tags else ".")


def early_line(d: dict) -> str:
    """H55, a recommended early activation: "activate Paolo Banchero now (no
    add), dropping Pascal Siakam." """
    s = f"activate {d['player']} now (no add)"
    if d.get("drops"):
        il = set(d.get("il_drops") or ())                # AF1: a returner the plan drops for him
        s += ", dropping " + " and ".join(f"{n} from IL" if n in il else n for n in d["drops"])
    return s + "."


def _pct(x) -> str:
    """A move's change in a chance (the engine's, 0-1), one decimal, rounded once
    (Nick 12-16; rule A.11's arrow): "▲ 2.7%", "▼ 0.4%", "0.0%"."""
    if x is None:
        return DASH
    t = pct_move1(100.0 * float(x))[0]
    return f"{t}%" if t else "0.0%"


def _said(change: str) -> str:
    """A change as a sentence says it: "▲ 0.3%" -> "+0.3%", "▼ 0.3%" -> "−0.3%"."""
    return change.replace("▲ ", "+").replace("▼ ", MINUS)


def _dir(x) -> str:
    return "flat" if x is None else pct_move1(100.0 * float(x))[1]


def _points(v: float) -> tuple:
    """(text, dir) of a points change: "▲ 35.0", "▼ 5.2", "0.0" (DEC1: one decimal)."""
    n = printed1(v)
    if not n:
        return num1(0), "flat"
    return (f"▲ {num1(n)}", "up") if n > 0 else (f"▼ {num1(-n)}", "down")


def day_tiles(pts: Optional[float], win: list, title: Optional[dict]) -> list:
    """advice_live.day_tiles' tiles (Proj points, Win %, Title odds) with the hub's
    changes: each value the engine's own number, rounded once here."""
    out = []
    if pts is not None:
        v, d = _points(pts)
        out.append({"label": "Proj points", "value": v, "dir": d})
    if win:
        out.append({"label": "Win %", "value": "", "dir": "flat",
                    "rows": [{"label": lab, "value": _pct(v), "dir": _dir(v)} for lab, v in win]})
    if title is not None:
        out.append(dict(title))
    return out


def hold_numbers(h: dict) -> str:
    """The hold's numbers sentence, the engine's own (advice_live.hold_numbers_text: each
    change one decimal, rounded once), its weeks and dates in the hub's forms."""
    return hub_words((h.get("texts") or {}).get("numbers") or "")


def _who(name: str, key_of) -> dict:
    out = {"name": name, "card": key_of(name) if key_of else ""}
    tags = getattr(key_of, "tags", None)
    if tags is not None:
        out["tags"] = tags(name)                 # his status chips (the Players row's), names over chips
    return out


def _mv(d: dict) -> dict:
    # AR3: a stash's add goes straight into an IL slot (ranges.Moved: in, then IL; scores nothing)
    to_il = d.get("add") if d.get("kind") == "il_stash" else d.get("to_il")
    return {"add": d.get("add"), "drop": d.get("drop"), "to_il": to_il}


def stash_note(d: dict) -> str:
    """AR3 (Nick 12-01): what a stash really is, on its row. "+X to IL" (no
    drop): "to IL · no drop · back week N". A drop-paired stash, whose add the
    plan itself puts in IL: the plan fills the dropped player's spot with a
    replacement-level pickup, which uses an add -- said, since the move names
    no such player. "" for any other move."""
    if d.get("kind") == "il_stash":
        bw = d.get("back_week")
        return "to IL" + DOT + "no drop" + (f"{DOT}back Week {bw}" if bw else "")
    sw = d.get("standin_week")
    if sw and d.get("drop"):
        return f"drops {d['drop']}; a free agent fills his spot (Week {sw}, uses an add)"   # HC1 s.7 (Nick 12-01)
    return ""


def _sig(earlier: list, mv) -> tuple:
    f = lambda x: (x.get("add"), x.get("drop"), x.get("to_il"), tuple(x.get("activate") or ()),  # noqa: E731
                   str(x.get("from") or ""))
    mvs = mv if isinstance(mv, list) else [mv]
    return (tuple(f(x) for x in earlier), tuple(f(x) for x in mvs))


def _lines(d: dict, key_of) -> list:
    """The move's other lines (the drop, an IL placement), as a step reads."""
    out = []
    if d.get("to_il"):
        out.append({"sign": "IL", "kind": "il", **_who(d["to_il"], key_of)})
    if d.get("drop"):
        out.append({"sign": MINUS, "kind": "down", **_who(d["drop"], key_of)})
    return out


def _pts3(d: dict, weeks, xs_all: list) -> float:
    """The Proj points tile (and compare's row): the engine's points change over
    the grid's weeks (dpts_grid: the same draws as the Win % rows), so the tile
    can't contradict them (Nick, 11-30: -25 beside +1.0/+0.3/+2.7%, from
    Yahoo's projections); an advice file from before it carries none: the
    fill's projected points, as before (advice_live.proj_points)."""
    from .. import advice_live as al
    g = d.get("dpts_grid")
    if g:
        v = [g.get(str(w["w"])) for w in weeks]
        if all(x is not None for x in v):
            return round(sum(float(x) for x in v), 3)
    return al.proj_points(xs_all)


def _engine_pts(d: dict, goal: dict, gw) -> Optional[float]:
    """The engine's points change over a row's weeks: a wins goal's own
    target_pts (its weeks), else the grid weeks' dpts_grid; None if absent."""
    if goal.get("target") == "wins" and d.get("target_pts") is not None:
        return float(d["target_pts"])
    g = d.get("dpts_grid") or {}
    v = [g.get(str(w)) for w in gw]
    return round(sum(float(x) for x in v), 3) if v and all(x is not None for x in v) else None


def _engine_starts(d: dict, goal: dict, gw) -> Optional[float]:
    """MN1: the engine's expected lineup starts change over a row's weeks: a
    wins goal's own weeks (dstarts_weeks, the goal's draws), else the grid
    weeks' (dstarts_grid); a week missing in one, the other; None when a week
    has neither (an advice file from before MN1)."""
    a = d.get("dstarts_weeks") or {} if goal.get("target") == "wins" else {}
    b = d.get("dstarts_grid") or {}
    v = []
    for w in gw:
        x = a.get(str(int(w)))
        if x is None:
            x = b.get(str(int(w)))
        if x is None:
            return None
        v.append(float(x))
    return round(sum(v), 3) if v else None


def _weeks(chip: str) -> str:
    """A goal's chip in a title (rule A.10): "Wk 8" -> "Week 8", "Wks 8-10" -> "Weeks 8-10"."""
    return chip.replace("Wks ", "Weeks ").replace("Wk ", "Week ")


def _value(goal: dict, d: dict, show_title: bool, words: bool = False) -> tuple:
    """(value, label) of a row: the goal's own number. words: as a sentence says it
    ("adds +0.3%"), else the change's own form ("▲ 0.3%")."""
    if words:
        val, lab = _value(goal, d, show_title)
        return _said(val), lab
    if goal["key"] == "balanced":
        if show_title and d.get("title_odds") is not None:
            return _pct(d["title_odds"]), "title odds"
        g = d.get("dwp_grid") or {}
        # AR4 (the reviewer's call): the horizon's first week -- the grid's first is the current
        # week, which a chat move made mid-week can't change (it read +0.0% for every option)
        hw = [str(w) for w in goal.get("weeks") or [] if str(w) in g]
        w = hw[0] if hw else next(iter(g), None)
        return (_pct(g.get(w)), f"win % Wk {w}") if w else (DASH, "")
    t = d.get("target")
    if goal["target"] in BRACKET_LABELS:                 # AB1: the postseason goals' own number
        return _pct(t), BRACKET_LABELS[goal["target"]]
    if goal["target"] == "rs_title":
        if show_title:
            return _pct(t), "title odds"
        pts = d.get("target_pts")
        return (DASH if pts is None else _points(pts)[0]), "proj points"
    ws = [int(w) for w in goal["weeks"]]
    if len(ws) > 1:
        return (DASH if t is None else f"{signed_wins(t)} wins"), f"Wks {ws[0]}{NDASH}{ws[-1]}"
    return _pct(t), f"win % Wk {ws[0]}"


class Builder:
    """One build's state: the range source, the free agents' Availability,
    the grid's weeks and one move_days memo for every chip and team."""

    def __init__(self, latest: dict, ctx: dict, order: list, team_of: dict, key_of, keep, *, show_title: bool,
                 odds_of: Callable = None):
        from . import schedule as sc
        self.latest, self.ctx = latest, ctx
        self.src, self.fa_av = ctx.get("ranges"), ctx.get("fa_av")
        self.order, self.team_of, self.key_of, self.keep = order, team_of, key_of, keep
        self.show_title = show_title
        self.odds_of = odds_of or (lambda m: None)
        wk = {int(w): list(v) for w, v in (ctx.get("wk_dates") or {}).items()}
        self.wk = wk
        self.today = ctx.get("today")
        self.week = int(ctx["week"]) if ctx.get("week") is not None else None
        if self.src is None or self.today is None or self.week is None or not wk:
            raise AdvicePageError("the Advice grid needs the range source, today and the week (ctx ranges, "
                                  "today, week, wk_dates)")
        self.memo = {}
        self.hz = latest["horizon"]
        self.eff = date.fromisoformat(str(self.hz["effective"])[:10])
        self.now = ctx.get("now")
        self.closed = self._closed()
        self.grid_from = self._grid_from(latest)
        self.weeks = gd.days_of(sc.shown_weeks(self.grid_from, wk, self.today))
        info = getattr(self.src.av, "info", {}) or {}
        fa_info = getattr(self.fa_av, "info", {}) if self.fa_av is not None else {}
        self.positions = lambda n: list(((info.get(n) or fa_info.get(n) or {}).get("positions")) or [])
        # GD1 (12-21): standing pat's roster plan on the grid's weeks (advice_live's goals "plan_grid") and
        # its signature: a move whose entry was priced on this base draws its grid on the plans the win %
        # is priced on (plan_rows); anything else draws as before (the earlier steps and the move)
        gl = latest.get("goals") or {}
        self.plan_base = {m: v for m, v in (gl.get("plan_grid") or {}).items() if isinstance(v, dict)
                          and "error" not in v}
        self.plan_sig = dict(gl.get("plan_grid_sig") or {})
        # GG1: do nothing's rosters and numbers per manager, and each listed move's (do_nothing.advice_pass)
        dn = gl.get("do_nothing") or {}
        self.nothing, self.only = dict(dn.get("nothing") or {}), dict(dn.get("only") or {})

    # ---- the grid ------------------------------------------------------------
    def _grid_from(self, latest: dict) -> int:
        """MN1: the grid's first week -- the first week a move made now can
        change. The engine's grid (goals' grid_weeks, what dwp_grid was priced
        on) when it has one; else the horizon's first week. After a window
        Monday's close (self.closed; advice_v2.horizon_for's rule: from the
        close, the chat move's next week) the week after this one, the moves
        priced for the window no longer listed."""
        if self.closed:
            return self.week + 1
        gw = (latest.get("goals") or {}).get("grid_weeks") or []
        if gw and not (latest.get("goals") or {}).get("error"):
            return int(gw[0])
        return int([w for w in self.hz["weeks"] if w is not None][0])

    def base(self, m: str) -> list:
        """The grid with no move: do nothing (GG1), or the roster as it is (a file from before it)."""
        k = ("base", m)
        if k not in self.memo:
            self.memo[k] = self.do_nothing(m) or gd.week_view(self.src, m, self.weeks, self.today)
        return self.memo[k]

    def _others(self) -> tuple:
        """Who else can say whether a player plays: the free agents, next week's rosters, and this week's (doing nothing
        keeps a player whom next week's rosters, the realistic plan's, have dropped)."""
        return (self.fa_av, getattr(self.src, "next_av", None), getattr(self.src, "av", None))

    def do_nothing(self, m: str) -> Optional[list]:
        """GG1: the do-nothing grid, or None when this file has none for him over the weeks shown."""
        from . import ranges
        k = ("nothing", m)
        if k not in self.memo:
            D, v = getattr(self, "nothing", {}).get(m), None
            if D and all(str(int(w["w"])) in D["roster"] for w in self.weeks):
                try:
                    v = gd.nothing_view(self.src, m, self.weeks, D, self.today, self._others(), self.memo)
                except ranges.RangeError:
                    v = None                              # a player's games can't be counted: drawn as before
            self.memo[k] = v
        return self.memo[k]

    def only_of(self, m: str, d: dict) -> Optional[dict]:
        """GG1: the option's numbers with only this move (do_nothing.pack), or None: it draws as before."""
        o = (getattr(self, "only", {}).get(m) or {}).get(d.get("only") or "")
        return o if o and self.do_nothing(m) else None

    def days(self, m: str, earlier: list, mv, from_day: date) -> Optional[Dict[int, list]]:
        """move_days over the grid's days, a zero row for each day before the
        move joins (from_day): the same roster both ways. Each earlier step is
        applied from ITS OWN join day (its "from"; none: self.eff -- BN1
        decision 2: a claim's grid shows the plan's activation on the days
        before the claim joins), never earlier (AR4: the "Then" grid had drawn a
        claim joining 12-21 from 12-14); the roster as it is before that. mv: a
        move dict or a list (a package: its moves together). None when his
        games can't be counted (an add not in the free agents' schedule)."""
        from . import ranges
        froms = [self._from(e) for e in earlier]
        out = {}
        try:
            for wk in self.weeks:
                # the days in runs of the same earlier steps (one move_days call per run)
                live, pre = {}, {}
                for d in wk["days"]:
                    act = tuple(i for i, f in enumerate(froms) if f <= d)
                    if d >= from_day:
                        live.setdefault(act, []).append(d)
                    elif act and d >= self.eff:
                        pre.setdefault(act, []).append(d)
                got = {}
                for act, ds in live.items():
                    for x in ranges.move_days(self.src, self.fa_av, m, [earlier[i] for i in act], mv, ds, self.memo):
                        got[x["d"]] = x
                early = {}
                for act, ds in pre.items():
                    for y in ranges.move_days(self.src, self.fa_av, m, [], [earlier[i] for i in act], ds, self.memo):
                        early[y["d"]] = y["day_after"]
                rows = []
                for d in wk["days"]:
                    if d >= from_day:
                        rows.append(got[d])
                        continue
                    x = early.get(d) or self.src.day(m, d)
                    rows.append({"d": d, "nba": x.nba, "n": x.count[0], "s": x.starts[0], "delta": 0,
                                 "pts": 0.0, "ins": [], "outs": [], "lost": x.lost, "seats": list(x.seats),
                                 "lost_after": x.lost, "seats_after": list(x.seats), "plays": list(x.sure),
                                 "day_before": x, "day_after": x})          # BN1: no change from this move
                out[int(wk["w"])] = rows
        except ranges.RangeError:
            return None
        return out

    def plan_ok(self, m: str, entry: Optional[dict]) -> bool:
        """GD1: the entry's options carry plan diffs against THIS run's base for m."""
        return bool(entry) and m in self.plan_base and bool(self.plan_sig.get(m)) \
            and entry.get("plan_base") == self.plan_sig.get(m)

    def _plan_of(self, m: str, diff: dict) -> tuple:
        """(before, after): week -> (active, il) of standing pat's plan and the move's."""
        from .. import advice_v2 as av
        weeks = [int(w["w"]) for w in self.weeks]
        base = {int(w): v for w, v in self.plan_base[m].items()}
        aft = av.apply_diff(base, diff or {}, [w for w in weeks if w in base])
        return base.get, aft.get

    def _held_before(self, m: str, before, diff: dict, held: Sequence[str]):
        """12-28 (Hayden's George for Lendeborg): a plan that keeps a returner in IL is measured, in the
        weeks he is kept, against the same roster keeping him there (the roster as it is: None), so the
        starts said are the move's own. Against standing pat's plan, which activates him and drops
        someone, "this move +4" counted the hold's 3. Only where the hold is all that sets the plan
        apart from the roster as it is: every player the plan brings back that week is held."""
        held = set(held or ())
        if not held:
            return before
        weeks = set()
        for x in self.weeks:
            w, v = int(x["w"]), before(int(x["w"]))
            if v is None or not x["days"] or not held & set((diff.get(str(w)) or {}).get("a-") or []):
                continue
            il = self.src.av_on(x["days"][0]).il.get(m) or {}
            if {n for n in v[0] if n in il} <= held:
                weeks.add(w)
        return lambda w: None if int(w) in weeks else before(w)

    def plan_rows(self, m: str, diff: dict, from_day: date, held: Sequence[str] = ()) -> Optional[Dict[int, list]]:
        """GD1: the move's days on the two roster plans its win % is priced on
        (ranges.plan_days: standing pat's plan and the move's, week by week,
        every return and activation drop at every window) -- before from_day
        the move's plan is standing pat's. None when a player's games can't be
        counted."""
        from . import ranges
        before, after = self._plan_of(m, diff)
        before = self._held_before(m, before, diff, held)
        others = (self.fa_av, getattr(self.src, "next_av", None))
        out = {}
        try:
            for wk in self.weeks:
                rows = []
                for d in wk["days"]:
                    aft = after if d >= from_day else before
                    rows += ranges.plan_days(self.src, m, before, aft, [d], others, self.memo)
                out[int(wk["w"])] = rows
        except (ranges.RangeError, KeyError, TypeError):
            return None
        return out

    def plan_label(self, m: str):
        """GD1: the week's split label (moved_view's earlier_label) -- what the
        plan as it stands changes against the roster as it is that week: "X's
        return" (one returner), "the returns", or "the plan"."""
        def lab(w: int):
            v = self.plan_base.get(m, {}).get(str(w))
            ds = [x["days"] for x in self.weeks if int(x["w"]) == int(w)]
            if v is None or not ds or not ds[0]:
                return None
            av_ = self.src.av_on(ds[0][0])
            il = av_.il.get(m) or {}
            back = [n for n in v[0] if n in il]
            if len(back) == 1:
                return f"{back[0].split(' ')[-1]}{RSQ}s return"
            return "the returns" if back else "the plan"
        return lab

    def _from(self, e: dict) -> date:
        f = e.get("from")
        if f is None:
            return self.eff
        return f if isinstance(f, date) else date.fromisoformat(str(f)[:10])

    # ---- a move --------------------------------------------------------------
    def move(self, m: str, d: dict, earlier: list, *, roster: str, joins: date, adds_text: str,
             goal_weeks: List[int] = (), plan: bool = False) -> dict:
        """The move's entry (its grid, tiles, cost and compare numbers) -- one
        per (roster, earlier steps, move), shared by every chip that lists it.
        AR4: d may be a package (its "moves"): one entry, every move of it
        applied together from `joins`."""
        from .. import advice_live as al
        pack = d.get("moves") is not None          # AP1: a held start alone is a plan of no move ([])
        parts = list(d["moves"]) if pack else [d]
        mvs = [_mv(x) for x in parts]
        mvarg = mvs if pack else mvs[0]
        use_plan = bool(plan) and isinstance(d.get("plan_grid"), dict)
        sig = (m, roster, _sig(earlier, mvarg)) + (("plan", json.dumps(d["plan_grid"], sort_keys=True))
                                                    if use_plan else ()) + (("only", d.get("only")),)
        hit = self.memo.get(("move", sig))
        if hit is not None:
            return hit
        only = self.only_of(m, d)
        if only is not None:
            from . import ranges
            try:
                out = self._only_move(m, d, only, parts, joins=joins, adds_text=adds_text, roster=roster)
            except ranges.RangeError:
                out = None                                # a player's games can't be counted: as before
            if out is not None:
                self.memo[("move", sig)] = out
                return out
        if self.do_nothing(m):
            roster = "before GG1"                         # never compared with a move on the two new rosters
        n_ = self.memo["_n"] = self.memo.get("_n", 0) + 1
        mid = f"mv{n_}"
        by = self.plan_rows(m, d["plan_grid"], joins, d.get("held") or ()) if use_plan else self.days(m, earlier, mvarg, joins)
        g = d.get("dwp_grid") or {}
        out = {"id": mid, "roster": roster, "grid": None, "notes": [], "missing": "", "tiles": [], "cost": [],
               "head": "", "cmp": None}
        # drawn as before GG1: against the roster as it is (and its own copy of a day's detail beside a GG1 grid)
        base = gd.week_view(self.src, m, self.weeks, self.today) if self.do_nothing(m) else self.base(m)
        mv_head = DOT.join(f"+ {x['add']}" + (f" {MINUS} {x['drop']}" if x.get("drop") else "")
                           + (f" (IL: {x['to_il']})" if x.get("to_il") else "")
                           + (" (to IL)" if x.get("kind") == "il_stash" else "") for x in parts)
        out["head"] = (mv_head + (f"{DOT}joins {gd.dmd(joins)}" if joins > self.today else "")) if parts else "No add"
        # MN1: the only step a move is priced after is the plan's activation (no claim on Balanced's plan)
        elabel = self.plan_label(m) if use_plan else ("the activation" if earlier else None)
        win = [(f"Wk {w['w']}", g.get(str(w["w"]))) for w in self.weeks]
        title = ({"label": "Title odds", "value": _pct(d.get("title_odds")), "dir": _dir(d.get("title_odds"))}
                 if self.show_title else None)
        if by is None:
            out["missing"] = al.DAYS_MISSING
            out["tiles"] = day_tiles(None, win, title)
            xs_all, delta = [], {}
        else:
            mvw = gd.moved_view(base, by, self.positions, lambda d: self.src.day(m, d), earlier_label=elabel)
            out["grid"], out["notes"] = mvw["weeks"], mvw["notes"]
            if self.do_nothing(m):
                for bw, w in zip(base, mvw["weeks"]):
                    for bc, c in zip(bw["cells"], w["cells"]):
                        c.setdefault("dd", bc["dd"])
            xs_all = [x for w in self.weeks for x in by[int(w["w"])]]
            out["tiles"] = day_tiles(_pts3(d, self.weeks, xs_all), win, title)
            delta = mvw["delta"]
        drops = [x["drop"] for x in parts if x.get("drop")]
        out["cost"], also = self._cost(m, parts, adds_text)
        pts = _pts3(d, self.weeks, xs_all) if by is not None else None
        out["cmp"] = self._cmp(parts, d, drops, also, delta if by else None, pts,
                               {int(w["w"]): (_pct(g.get(str(w["w"]))), g.get(str(w["w"]))) for w in self.weeks})
        out["_by"] = by                         # the why line reads the goal's weeks off it (_xs)
        self.memo[("move", sig)] = out
        return out

    def _cost(self, m: str, parts: list, adds_text: str) -> tuple:
        """(the cost tile's lines, who else's advice adds one of them)."""
        from .. import advice_live as al
        cost = [adds_text]
        for dr in [x["drop"] for x in parts if x.get("drop")]:
            k = self.keep(dr) if self.keep else None
            if k:
                cost.append(al.keep_text(dr, k))
        # E1: every goal and option the others are shown (advice_live.also_advised, the one list the GM reads
        # too), not their Balanced plans alone: only then can it say nobody else's advice adds him
        wanted = [(x["add"], [o for o, _w in al.also_advised(self.latest, m, x["add"], self.advised())])
                  for x in parts]
        also = sorted({o for _a, os_ in wanted for o in os_})
        hit_ = [f"{a}: {', '.join(os_)}" if len(parts) > 1 else ", ".join(os_) for a, os_ in wanted if os_]
        if parts:
            cost.append("Also wanted by " + "; ".join(hit_) if hit_ else
                        "Nobody else’s advice adds " + ("him" if len(parts) == 1 else "them"))
        return cost, also

    def _cmp(self, parts: list, d: dict, drops: list, also: list, delta: Optional[dict], pts: Optional[float],
             win: dict) -> dict:
        """Compare's numbers for one move (one state of it). delta: {week: net starts} or None; win: {week: (text,
        the number)}."""
        return {
            "name": " + ".join(x["add"] for x in parts) or "No add",
            "rows": [
                {"k": "starts", "label": "Starts " + " / ".join(f"Wk {w['w']}" for w in self.weeks),
                 "text": " / ".join(gd._signed(int(delta.get(int(w["w"]), 0))) for w in self.weeks)
                 if delta is not None else DASH,
                 "v": sum(delta.values()) if delta is not None else None, "better": "high"},
                {"k": "pts", "label": "Proj points (3 wks)",
                 "text": DASH if pts is None else _points(pts)[0],
                 "v": pts, "better": "high"}]
            + [{"k": f"win{w['w']}", "label": f"Win % Wk {w['w']}", "text": win[int(w["w"])][0],
                "v": win[int(w["w"])][1], "better": "high"} for w in self.weeks]
            + ([{"k": "title", "label": "Title odds", "text": _pct(d.get("title_odds")), "v": d.get("title_odds"),
                 "better": "high"}] if self.show_title else [])
            + [{"k": "drop", "label": "Drops", "v": None, "better": "",
                "text": ", ".join(dr + (f" (keep {self.keep(dr)})" if self.keep and self.keep(dr) else "")
                                  for dr in drops) if drops else "nobody"},
               {"k": "also", "label": "Also wanted by", "v": None, "better": "",
                "text": ", ".join(also) if also else "nobody"}]}

    def _only_move(self, m: str, d: dict, only: dict, parts: list, *, joins: date, adds_text: str, roster: str) -> dict:
        """GG1: the move's entry on the two rosters (do nothing, only this move): the same keys as before for the
        default, and "states" for every choice of who goes when a player comes back from IL."""
        from .. import do_nothing as dn
        n_ = self.memo["_n"] = self.memo.get("_n", 0) + 1
        D, ws = self.nothing[m], [int(w["w"]) for w in self.weeks]
        sts = dn.states(only)
        adds = [n for n in dict.fromkeys(x["add"] for x in parts)]
        v = gd.only_view(self.src, m, self.weeks, D, sts, self.base(m), self.positions, adds, self._others(), self.memo,
                         bool(only.get("capped")))
        name = DOT.join(f"+ {x['add']}" + (f" {MINUS} {x['drop']}" if x.get("drop") else "")
                        + (f" (IL: {x['to_il']})" if x.get("to_il") else "")
                        + (" (to IL)" if x.get("kind") == "il_stash" else "") for x in parts) or "No add"
        title = ({"label": "Title odds", "value": _pct(d.get("title_odds")), "dir": _dir(d.get("title_odds")),
                  "tip": "advice_title_odds"} if self.show_title else None)
        cost, also = self._cost(m, parts, adds_text)
        drops = [x["drop"] for x in parts if x.get("drop")]
        states, nums = [], []
        for s, x in zip(sts, v["states"]):
            num = {}
            for w in ws:
                a, b = D["weeks"][str(w)], s["weeks"][str(w)]
                num[w] = {"win": gd.win_change(a["wp"], b["wp"]), "pts": b["pts"] - a["pts"], "st": b["st"] - a["st"]}
            pts = round(sum(k["pts"] for k in num.values()), 3)
            cuts = [c["choices"][c["on"]]["cut"] for c in s["cards"] if c["choices"][c["on"]]["kind"] == "cut"]
            states.append({"w": x["w"], "cards": x["cards"], "notes": x["notes"],
                           "tiles": day_tiles(pts, [(f"Wk {w}", num[w]["win"]) for w in ws], title),
                           "cmp": self._cmp(parts, d, drops + cuts, also, x["delta"], pts,
                                            {w: (_pct(num[w]["win"]), num[w]["win"]) for w in ws})})
            nums.append(num)
        first = states[0]
        return {"id": f"mv{n_}", "roster": roster, "grid": v["weeks"], "more": v["more"], "states": states,
                "name": name, "sub": gd.under_line(len(adds), joins, self.today),
                "head": name + (f"{DOT}joins {gd.dmd(joins)}" if joins > self.today and parts else ""),
                "notes": first["notes"], "missing": "",
                "tiles": first["tiles"], "cost": cost, "cmp": first["cmp"], "_by": v["states"][0]["rows"],
                "_num": nums[0]}

    def advised(self) -> dict:
        """advice_live.advised_adds of this file, made once."""
        if "_advised" not in self.memo:
            from .. import advice_live as al
            self.memo["_advised"] = al.advised_adds(self.latest)
        return self.memo["_advised"]

    def _xs(self, mvd: dict, goal_weeks: List[int]) -> list:
        gw = {int(w) for w in goal_weeks}
        return [x for w in self.weeks if int(w["w"]) in gw for x in (mvd.get("_by") or {}).get(int(w["w"]), [])]

    # ---- a chip ----------------------------------------------------------------
    def team(self, m: str) -> dict:
        from .. import advice_live as al
        latest = self.latest
        e = latest["managers"].get(m)
        if e is None:
            raise AdvicePageError(f"advice_latest.json has no advice for {m}")
        g = latest.get("goals") or {}
        bw = int(self.hz["budget_week"])
        left = int(e["adds_left"])
        head = {"adds": f"{left} add{'s' if left != 1 else ''} left{DOT}Wk {bw}", "window": self.window_text(),
                # V5: the team status it was priced under ("Priced for Rebuild"); none for Balanced or not set
                "priced": (e.get("team_status") or {}).get("priced_for")}
        view = {"m": m, "head": head, "grid": self.base(m), "chips": [], "panes": {}, "moves": {},
                "default": "balanced", "team": self.team_of.get(m, m)}
        if e.get("error"):
            # AF1: his advice failed this run: his page says so (his grid still shows), the others' stand
            view["chips"] = [{"key": "balanced", "chip": "Balanced"}]
            view["panes"]["balanced"] = {
                "key": "balanced", "title": "Best moves (Balanced)", "sub": "", "vs": "", "rows": [],
                "stop": FAILED_TEXT, "asof": "", "adds": "", "near": True, "pre": "", "packs": None}
            return view
        picker = [x for x in (g.get("goals") or []) if x.get("public")] if (g and not g.get("error")) else []
        picker = [x for x in picker if not x.get("claim")]       # (an AG3a claim chip from before MN1)
        if not picker or picker[0]["key"] != "balanced":
            picker = [{"key": "balanced", "chip": "Balanced", "weeks": list(self.hz["weeks"]), "target": "balanced",
                       "near": True}] + [x for x in picker if x["key"] != "balanced"]
        chips = self._chip_order(picker)
        view["chips"] = [{"key": x["key"], "chip": x["chip"]} for x in chips]
        act = e.get("activation")
        held = (e.get("il_choice") or {}).get("choice") == "hold"
        kept = (e.get("il_choice") or {}).get("choice") == "keep"       # H55: in IL, moves still open
        earlier0 = []
        if act and not held and not kept:
            # AF1: a returner the same step drops is never on the active roster (advice_v2.step_stays)
            gone = set(act.get("drops") or [])
            earlier0.append({"activate": [n for n in act.get("back") or [] if n not in gone], "drop": None})
            earlier0 += [{"drop": n} for n in act.get("drops") or []] + [{"to_il": n} for n in act.get("place") or []]
        for x in chips:
            if self.closed:
                # this week's moves can't be made now: one line on every chip until the nightly
                view["panes"][x["key"]] = {
                    "key": x["key"], "title": f"Best moves for {_weeks(x['chip'])}" if x["key"] != "balanced"
                    else "Best moves (Balanced)", "sub": "", "vs": "", "rows": [], "stop": CLOSED_TEXT,
                    "asof": updated_short(self.latest.get("updated_text")), "adds": "", "near": bool(x.get("near", True)),
                    "pre": "", "packs": None}
                continue
            p = self.pane(m, x, e, g, earlier0, held, view["moves"])
            line = p.pop("act_line", None)
            if line and p["rows"]:                       # Nick 12-24: which of the two the moves' numbers are
                p["pre"] = p["pre"].replace(line, f"{line} {ON_TOP_TEXT}", 1)
            view["panes"][x["key"]] = p
        return view

    @staticmethod
    def _act_line(act: dict) -> str:
        """The activation's line with its own title odds, against leaving him in IL (Nick 12-24: the options'
        numbers are the moves alone, priced after it, and nothing said so)."""
        s = hub_words(act["text"])
        tiles = ((act.get("texts") or {}).get("v2") or {}).get("tiles") or []
        t = next((x["value"] for x in tiles if x.get("label") == "Title odds"), None)
        return f"{s} {t} title odds." if t else s

    def _two_starts(self, m: str, key: str, g: dict) -> bool:
        """AP1: the chip's list compares activating the returner with keeping him in IL, so each row says which
        it is and the shared "First: activate him" line would contradict the others."""
        e = ((g.get("balanced") or {}).get(m) if key == "balanced" else
             ((g.get("managers") or {}).get(m) or {}).get(key)) or {}
        rows = list(e.get("options") or []) + [d for ds in ((e.get("packages") or {}).get("by_k") or {}).values()
                                               for d in ds]
        return any(d.get("start") == "hold" for d in rows)

    def _start_line(self, d: dict, act: Optional[dict], two: bool) -> list:
        """The activation, on a row of a list that compares both starts."""
        if not two or d.get("start") != "now" or not act:
            return []
        gone = list(act.get("drops") or [])
        back = [n for n in act.get("back") or [] if n not in gone]
        return [f"{' and '.join(back)} activated" + (f", {' and '.join(gone)} dropped" if gone else "")] if back else []

    def _chip_order(self, picker: list) -> list:
        """Balanced, Wk N, Wk N+1, Wk N+2 (the grid's weeks: in_grid), the
        other ranges, Rest of season; a later single week (far_public) after
        them."""
        singles = [x for x in picker if x.get("in_grid")]
        out = []
        for x in picker:
            if x.get("in_grid"):
                continue
            out.append(x)
            if x["key"] == "next":
                out += singles
        if singles and not any(x["key"] == "next" for x in picker):
            out = [x for x in out if x["key"] == "balanced"] + singles + [x for x in out if x["key"] != "balanced"]
        return out

    def _closed(self) -> bool:
        """A window Monday's advice (priced before the close) shown after the
        close: the build's clock is past the horizon's close (Nick, 11-30)."""
        from datetime import datetime
        first = self.wk.get(self.week, [None])[0]
        if self.hz.get("kind") == "chat" or first != self.today or self.now is None:
            return False
        try:
            return self.now >= datetime.fromisoformat(str(self.hz["closes"]))
        except (KeyError, ValueError, TypeError):
            return False

    def window_text(self) -> str:
        """The next window (Home's Moves window, in a word): today's close on a
        window Monday before it closes, else the next fantasy week's Monday."""
        from datetime import datetime
        wk = self.wk
        if self.closed:
            nxt = wk.get(self.week + 1)
            return f"Window closed{DOT}next window {gd.dmd(nxt[0])}" if nxt else "Window closed"
        first = wk.get(self.week, [None])[0]
        if self.hz.get("kind") != "chat" and first == self.today:
            try:
                t = datetime.fromisoformat(str(self.hz["closes"]))
                h = t.strftime("%I").lstrip("0") or "12"
                return f"Window open{DOT}closes {h}:{t.strftime('%M')} {t.strftime('%p')} Pacific"
            except (KeyError, ValueError):
                return "Window open today"
        nxt = wk.get(self.week + 1)
        return f"Next window {gd.dmd(nxt[0])}" if nxt else "No window is left this season"

    def pane(self, m: str, x: dict, e: dict, g: dict, earlier0: list, held: bool, moves: dict) -> dict:
        from .. import advice_live as al
        key = x["key"]
        hz = self.hz
        p = {"key": key, "title": f"Best moves for {_weeks(x['chip'])}" if key != "balanced" else "Best moves (Balanced)",
             "sub": "", "vs": "", "rows": [], "stop": "", "asof": "", "adds": "", "near": bool(x.get("near", True)),
             "pre": "", "packs": None}
        act = e.get("activation")
        kept = (e.get("il_choice") or {}).get("choice") == "keep"
        firsts = []
        if kept:
            # H55: the fourth option -- he stays in IL (still IL-eligible today) and the moves stay open
            firsts.append(keep_line(e.get("keep") or {}))
        elif act and not held and act.get("text") and not self._two_starts(m, key, g):
            # 4c3: the plan's activation comes first; every move here is priced after it (44a)
            p["act_line"] = self._act_line(act)
            firsts.append(p["act_line"])
        if not held:
            # H55: a mid-week returner worth activating now rather than at the next window
            firsts += [early_line(d) for d in e.get("early") or [] if d.get("recommended")]
            sw = e.get("il_swap") or {}
            if sw.get("recommended") and sw.get("text"):
                # GD1 s.4 (Nick 12-21): the later returner in the slot, the sooner one where an early return plays
                firsts.append(hub_words(f"{sw['text']} {sw.get('why') or ''}".strip()))
        if firsts:
            p["pre"] = "First: " + " ".join(firsts)
        if key == "balanced":
            src = ((g.get("balanced") or {}).get(m)) if g else None
            opts = (src or {}).get("options") or []
            closest = (src or {}).get("closest")
            p["sub"] = "Ranked on this week and next, and League Championship odds"
            plan = e.get("plan") or []
            stop_code = ("adds" if int(e["adds_left"]) <= 0 else
                         "bar" if (e.get("note") or "").startswith("nothing clears") else "pat")
            p["asof"] = updated_short(self.latest.get("updated_text"))            # HC1 K13
            if held:
                h = e.get("hold") or {}
                nums = hold_numbers(h)
                p["stop"] = (hub_words(al.hold_text(h)) if h else HOLD_TEXT) + (f" {nums}" if nums else "")
                return p
            if stop_code == "adds":                      # MN1: no add/drop advice; the calendar's line
                p["stop"] = self.no_adds()
                return p
            if not opts and plan and not src:
                # the goals block failed: Balanced's own plan steps still list
                opts = [dict(d, rank=i) for i, d in enumerate(plan[:1], 1)]
            goal = {"key": "balanced", "target": "balanced", "weeks": [w for w in hz["weeks"] if w is not None]}
            pok = self.plan_ok(m, src)                    # GD1
            two = act if self._two_starts(m, key, g) else None
            self._rows(p, m, goal, opts, earlier0, joins=self.eff, roster="now", moves=moves,
                       budget=int(hz["budget_week"]), left=int(e["adds_left"]), plan=pok, act=two)
            self._packs(p, m, goal, x, (src or {}).get("packages"), earlier0, joins=self.eff, roster="now",
                        moves=moves, budget=int(hz["budget_week"]), left=int(e["adds_left"]), plan=pok, act=two,
                        step=act)
            if not p["rows"]:
                p["stop"] = p.pop("cap_stop", None) or self._stop(
                    m, goal, closest, hub_words(e.get("v2_empty") or al.EMPTY_V2[stop_code]))
            return p
        ge = ((g.get("managers") or {}).get(m) or {}).get(key) or {}
        if key == "ros" and ge.get("target"):
            x = {**x, "target": ge["target"]}             # 12-31: his own yardstick (advice_goals.yardstick)
        p["sub"] = self._sub(x)
        if ge.get("title_out"):
            p["how"] = f"{p['sub']}: {title_out_words(ge['title_out'])}."      # on the page, not only in the \u24d8
        if not x.get("near") and ge.get("texts"):
            p["asof"] = priced_text(ge["texts"].get("as_of"))         # HC1 K13
        else:
            p["asof"] = updated_short(self.latest.get("updated_text"))
        if int(e["adds_left"]) <= 0:                     # MN1: out of adds, no add/drop advice on any chip
            p["stop"] = HOLD_TEXT if held else self.no_adds()
            return p
        if ge.get("pending"):
            p["stop"] = ge["pending"]
            return p
        if ge.get("error") or ge.get("not_priced") or "vs_balanced" not in ge:
            p["stop"] = GOAL_UNPRICED
            return p
        vs = ge["vs_balanced"]
        if vs == "hold":
            p["stop"] = HOLD_TEXT
            return p
        if vs == "no_adds":
            p["stop"] = self.no_adds()
            return p
        if vs == "hidden":
            p["stop"] = HIDDEN_TEXT
            return p
        if ge.get("claim"):                          # an AG3a claim entry from before MN1: not a move now
            p["stop"] = GOALS_PENDING_TEXT
            return p
        p["vs"] = VS_TEXT.get(vs, "")
        goal = {"key": key, "target": x["target"], "weeks": list(x["weeks"])}
        opts = ge.get("options") or []
        pok = self.plan_ok(m, ge)                         # GD1
        two = act if self._two_starts(m, key, g) else None
        self._rows(p, m, goal, opts, earlier0, joins=self.eff, roster="now", moves=moves,
                   budget=int(hz["budget_week"]), left=int(e["adds_left"]), plan=pok, act=two)
        self._packs(p, m, goal, x, ge.get("packages"), earlier0, joins=self.eff, roster="now", moves=moves,
                    budget=int(hz["budget_week"]), left=int(e["adds_left"]), plan=pok, act=two, step=act)
        if not p["rows"]:
            p["stop"] = p.pop("cap_stop", None) or self._stop(m, goal, ge.get("closest"), al.EMPTY_V2["pat"])
        return p

    def _sub(self, x: dict) -> str:
        """MN1: every chip ranks the same moves made now, its own way."""
        if x["target"] == "rs_title":
            return "Ranked by League Championship odds"
        ws = list(x["weeks"])
        if x["target"] in BRACKET_RANKED:                # AB1: the round's own number
            return f"Ranked by {BRACKET_RANKED[x['target']]}"
        if len(ws) == 1:
            return f"Ranked by Week {ws[0]} win chance"
        return f"Ranked by matchups won, weeks {ws[0]}{NDASH}{ws[-1]}"

    def no_adds(self) -> str:
        """MN1: the out-of-adds line, its next window from the calendar."""
        from .. import advice_live as al
        return hub_words(al.no_adds_text(int(self.hz["budget_week"]), al.first_day_of(self.wk)))

    def _stop(self, m: str, goal: dict, closest: Optional[dict], fallback: str) -> str:
        """No move beats standing pat: the roster as it is and the closest move."""
        if not closest:
            return fallback
        odds = self.odds_of(m)
        val, lab = _value(goal, closest, self.show_title, words=True)
        mv = f"+ {closest['add']}" + (f" {MINUS} {closest['drop']}" if closest.get("drop") else "")
        lead = f"Your roster as it is: title odds {odds}. " if (odds and self.show_title) else "Your roster as it is. "
        return f"{lead}The closest move ({mv}) {('adds ' + val) if not val.startswith(MINUS) else 'changes it ' + val}" \
               f" ({lab}), within the noise."

    def _rows(self, p: dict, m: str, goal: dict, opts: list, earlier: list, *,
              joins: date, roster: str, moves: dict, budget: int, left: int, plan: bool = False,
              act: Optional[dict] = None):
        from .. import advice_live as al
        gw = self._gw(goal)
        for i, d in enumerate(opts, 1):
            adds = al.adds_text(left) if left > 0 else "No add left"
            lead = f"1 add{DOT}Week {budget}"
            mvd = self.move(m, d, earlier, roster=roster, joins=joins, adds_text=adds, goal_weeks=gw, plan=plan)
            moves[mvd["id"]] = mvd
            why = self._why(mvd, d, goal, gw)
            val, lab = self._row_value(goal, d, mvd)
            if d.get("near_top") and not d.get("noise"):
                lab += DOT + NEAR_TOP          # AR2 s.4: within the noise of option 1's number
            sn = stash_note(d)                 # AR3: a stash says what it is
            row = {"id": mvd["id"], "rank": str(d.get("rank", i)), "add": _who(d["add"], self.key_of),
                   "lines": _lines(d, self.key_of),
                   "why": lead + (DOT + sn if sn else "") + (DOT + why if why else ""),
                   "value": val, "label": lab, "risk": ""}
            if d.get("faint") and lab.startswith("Wks "):
                row["faint"] = True
            if d.get("kind") == "il_stash":
                row["to_il"] = sn                      # E20: the Front office's line says it too
            more = self._start_line(d, act, act is not None) + plan_lines(d, 1, left, bool(mvd.get("states")))
            if more:
                row["il"] = more                       # AP1: the plan in words
            p["rows"].append(row)

    def _gw(self, goal: dict) -> list:
        return [int(w) for w in goal["weeks"]] if goal["target"] == "wins" else [w["w"] for w in self.weeks]

    def _why(self, mvd: dict, d: dict, goal: dict, gw: list) -> str:
        """A row's why line (grid.why_line). MN1 (Nick's week-10 question,
        12-10: the card said "same starts" while the engine's week-10 starts
        were +1.45): the line counts days only over weeks the grid shows; the
        engine's expected starts over the row's weeks (_engine_starts) say
        whether the starts are the same, so it can never say "same starts"
        when the engine's differ."""
        shown = {int(w["w"]) for w in self.weeks}
        num = mvd.get("_num")
        if num is not None and all(int(w) in num for w in gw):
            # GG1: the grid's own two rosters: the starts the days count, the engine's points and starts for them
            ks = [num[int(w)] for w in gw]
            noise = bool(d.get("noise"))
            if goal["target"] in ("wins", "balanced"):    # its number is a win chance: judged on the ones shown
                hz = [w for w in goal["weeks"] if w in num] if goal["target"] == "balanced" else gw
                got = [num[int(w)]["win"] for w in hz if num[int(w)]["win"] is not None]
                size = sum(abs(x) for x in got) if goal["target"] == "balanced" else abs(sum(got))
                noise = size < FLAT_SHOWN
            return gd.why_line(self._xs(mvd, gw), noise=noise, pts=round(sum(k["pts"] for k in ks), 3),
                               starts=round(sum(k["st"] for k in ks), 3))
        xs = self._xs(mvd, gw) if all(int(w) in shown for w in gw) else []
        return gd.why_line(xs, noise=bool(d.get("noise")), pts=_engine_pts(d, goal, gw),
                           starts=_engine_starts(d, goal, gw), counted=bool(xs))

    def _row_value(self, goal: dict, d: dict, mvd: dict) -> tuple:
        """A row's number and label: the ranking's own (_value). GG1: Balanced's win % (shown only while the title odds
        are not) is a week's win chance, so it is the grid's."""
        num = mvd.get("_num")
        if num is None or goal["key"] != "balanced" or (self.show_title and d.get("title_odds") is not None):
            return _value(goal, d, self.show_title)
        w = next((int(w) for w in goal.get("weeks") or [] if int(w) in num), min(num))
        return _pct(num[w]["win"]), f"win % Wk {w}"

    # ---- AR4: the "adds to use" selector and its packages ------------------------
    def _packs(self, p: dict, m: str, goal: dict, x: dict, pk: Optional[dict], earlier: list, *,
               joins: date, roster: str, moves: dict, budget: int, left: int, plan: bool = False,
               act: Optional[dict] = None, step: Optional[dict] = None):
        """p["packs"]: the selector (1 .. the league's adds a week; a count past
        the adds left in the goal's budget week disabled with its line) and,
        for each count from 2 up to the adds left, the engine's packages as
        rows. Nothing (single moves only) on a chip without packages, with no
        add left, or when its packages failed this run (recorded in the run's
        row)."""
        if not x.get("packages") or pk is None or pk.get("error") or left <= 0:
            return
        budget_n = int((self.latest.get("goals") or {}).get("add_budget") or 0)
        if budget_n < 2:
            return
        top = min(int(left), int(pk.get("k_max", left)), budget_n)
        lists, empty, notes = {}, {}, {}
        cap = bool(pk.get("cap"))                      # AP1: whole plans, "1" included; 2 and 3 exactly that many
        fewer = pk.get("fewer")                        # None: a file from before 12-25, whose lists were caps
        for k in range(1 if cap else 2, top + 1):
            rows = []
            for i, d in enumerate(((pk.get("by_k") or {}).get(str(k))) or [], 1):
                rows.append(self._pack_row(m, goal, d, i, k, earlier, joins=joins, roster=roster, moves=moves,
                                           budget=budget, left=left, plan=plan, act=act))
            lists[str(k)] = rows
            if not rows:
                empty[str(k)] = (exact_empty(k) if cap and k > 1 and fewer is not None else
                                 cap_empty(k, step) if cap else PACK_NONE.format(n=_word(k)))
            if str(k) in (fewer or {}):
                notes[str(k)] = fewer_line(int(fewer[str(k)]))
        if cap:                                        # "1" is the capped list itself (a held start with no add included)
            p["rows"] = lists.pop("1", [])
            if not p["rows"]:
                p["cap_stop"] = empty.pop("1")
        p["packs"] = {"left": top, "buttons": [{"k": k, "on": k <= top, "off": "" if k <= top else
                                                PACK_NEED.format(k=k, nth=_nth(k), left=top)}
                                               for k in range(1, budget_n + 1)],
                      "lists": lists, "empty": empty, "notes": notes}

    def _pack_row(self, m: str, goal: dict, d: dict, i: int, k: int, earlier: list, *, joins: date, roster: str,
                  moves: dict, budget: int, left: int, plan: bool = False, act: Optional[dict] = None) -> dict:
        gw = self._gw(goal)
        cap, k = k, len(d["moves"]) if "start" in d else k      # AP1: the plan's own adds, under the cap `cap`
        uses = ("no add" if k == 0 else "1 add" if k == 1 else
                f"both Week {budget} adds" if k == 2 and left == 2 else
                f"all {k} Week {budget} adds" if k == left else f"{k} of your {left} Week {budget} adds")
        lead = uses
        mvd = self.move(m, d, earlier, roster=roster, joins=joins, adds_text=uses[0].upper() + uses[1:],
                        goal_weeks=gw, plan=plan)
        moves[mvd["id"]] = mvd
        why = self._why(mvd, d, goal, gw)
        val, lab = self._row_value(goal, d, mvd)
        if d.get("near_top") and not d.get("noise"):
            lab += DOT + NEAR_TOP
        il, cards = [], bool(mvd.get("states"))
        for x in d["moves"]:
            il += il_lines(x, cards)
        il = self._start_line(d, act, act is not None) + il + plan_lines(d, cap, left, cards)
        w = d.get("weak")
        return {"id": mvd["id"], "rank": str(d.get("rank", i)),
                "moves": [{"add": _who(x["add"], self.key_of), "lines": _lines(x, self.key_of),
                           **({"to_il": stash_note(x)} if x.get("kind") == "il_stash" else {})} for x in d["moves"]],
                "il": il, "why": lead + (DOT + why if why else ""), "value": val, "label": lab,
                **({"faint": True} if d.get("faint") and lab.startswith("Wks ") else {}),
                "weak": "" if not w else weak_line(k, float(w["gain"]), goal)}


def build(latest: Optional[dict], ctx: dict, order: list, team_of: dict, key_of, keep, *, show_title: bool,
          odds_of: Callable = None) -> dict:
    """v2["market"]["advice"] (the module docstring)."""
    view = {"intro": "", "foot": "", "error": "", "empty": "", "order": list(order), "teams": {},
            "pick_line": PICK_LINE, "team_of": {m: team_of.get(m, m) for m in order}}
    if latest is None:
        view["empty"] = "Advice is being rebuilt; it returns here once it is ready."
        return view
    view["foot"] = updated_short(latest.get("updated_text"))        # HC1 K13
    if latest.get("error"):
        view["error"] = FAILED_TEXT
        return view
    if latest.get("season_over"):
        view["empty"] = latest["season_over"]
        return view
    b = Builder(latest, ctx, order, team_of, key_of, keep, show_title=show_title, odds_of=odds_of)
    ideas = ctx.get("trade_ideas")              # V3: trade_ideas.current's view (hub_state), or None (no card)
    for m in order:
        t = b.team(m)
        for mv in t["moves"].values():
            mv.pop("_by", None)
            mv.pop("_num", None)
        if ideas is not None:
            from ..trade_ideas import team_view
            t["ideas"] = team_view(ideas, m)
        view["teams"][m] = t
    return view
