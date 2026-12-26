"""
hub_v2/data.py -- payload["v2"], the new hub's keys (step 4b), built inside
hub_state.build from the same run's inputs.

NEW KEYS ONLY. Nothing here changes an existing payload key: the current page
(modules/hub_page.py) reads those and keeps running until the switch-over.
Player rows are referenced by their index in payload["rosters"][m]["players"]
(the "i" fields), so every name, card key and status comes from the one place
it already lives.

THE ENGINE COMPUTES. Every number the new page shows is a string formatted
here (or already in the payload). Floats appear only beside a string, for
the view model to scale a mark (a sparkline point, a chart line, a bar); the
page never prints them.

    v2 = {
      "teams": {manager: {
          "slot", "mono", "team", "manager", "sub" (the team page's header line),
          "record", "odds", "injured" (count, string), "adds_left" (string),
          "kpi": {"odds" | "win" | "pf" | "adds": {"label", "value", "ctx", "dir"}},
          "spark": {"values": [float], "texts": [str], "labels": [str], "aria"},
          "roster": {"extra": [{"gp", "next"} per player], "orders": {"gp", "next"},
                     "keepers": [i...], "keep_line" (string), "keep_rank": [str per player],
                     "keep_w": [str per player]},
          "moves": [{"w": week key, "j": item index}]}},
      "team_order": [manager...]       the power-rankings order
      "spark_scale": {"max": float, "top": str, "note": str}
      "grid3": {"cols": [{"label", "sub"}], "rows": [{"m", "cells": [{"n", "b"}], "idle"}], "note",
                "idle_label"}   5b: Idle (this week's, the current grid's) and a dagger on a
                                week with a player out on the NBA's injury report
      "sched_cols": [{"label", "sub"}], "sched_note"
      "matchups": [{"id", "a", "b", "fav", "note", "note_src", "views",
                    "win": {...}, "flow": {...}, "starts": {...}, "missing": [...],
                    "lines": {...}, "day", "wlab": {"a", "b"},
                    "vsp": {"a", "b": vs_proj.pill} or None}]   this week's, in the payload's card order
                                                                (HL1: last.cards and box.past's cards carry it too)
                                (MC1: the card's day line, the small win labels, vs proj)
      "vsp_error": None or the reason every vs proj pill is left out (MC1, vsp_soft)
      "issue": {"text", "file", "week"} or None
      "last": {"title", "note", "cards": [...]} or None   last week's matchups, final (4c2)
      "line_text": the header's line string (hub_state's, the same engine string)
    4c2: every games-grid cell carries "tip" {"h", "b", "f"}: the tooltip's
    head (the week or the day), body (the days he plays, who starts) and foot
    (back-to-backs, the days he is out), strings; the win-% points' events carry
    "tip" and "dir". teams[m].roster.detail (modules/hub_v2/roster.py) is added
    after the Players rows.
      "players", "ratings"   (4c1; players_soft, after hub_cards.annotate:
                             modules/hub_v2/players.py)
    }

TEAM SLOTS (league_config hub.team_slots, required): each manager to one of
the design's four colour slots (blue, orange, teal, plum), each slot used
once. MONOGRAMS: two letters from the team's name -- the first letter of
each of its first two words, where a word is a run of letters (digits and
punctuation split words and are dropped); a name of one word gives its
first two letters. Upper case. An empty result or two teams with one
monogram RAISES (V2Error).

FAILS SOFTLY IN THE RUN (build_soft): until the switch-over the current page
is the hub, so a v2 failure must not stop the nightly's hub step. The run
gets payload["v2"] = None and payload["v2_error"] naming the stage and the
error, echoed loudly; the v2 renderer then RAISES with that error. Nothing
is defaulted: v2 is either whole or absent.
"""

from __future__ import annotations

import json
import math
import re
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Dict, List, Optional

from .text import (day_text, stamp, hub_words, span_text, chance1, pct_move1, num1, signed1, share1,
                   printed1)  # R4, DEC1: the hub's formats, once each

SLOTS = ("blue", "orange", "teal", "plum")
DAGGER = "\u2020"
MINUS = "\u2212"
DASH = "\u2014"
NDASH = "\u2013"
UP, DOWN = "\u25b2", "\u25bc"
SPARK_MAX_POINTS = 8
# starts left by day (the matchup page's HeatGrid): bucket edges on a day's
# starts out of 10 lineup spots -- 0-3, 4-5, 6-7, 8-10
DAY_EDGES = (4, 6, 8)
# a player's games in a week (the team page's Schedule HeatGrid): 0-1, 2, 3, 4+
WEEK_GAME_EDGES = (2, 3, 4)
# win-% chart: a point is an event (a marker with a label) when the engine
# recorded a cause that is not the routine schedule and the line moved
ROUTINE = ("nightly", "Monday pre-tip", "the closing line", "final")
EVENT_MOVE = 0.05
EVENT_LABEL_MAX = 34


class V2Error(RuntimeError):
    """A v2 input is missing or inconsistent; the input is named."""


# =============================================================================
# team slots and monograms
# =============================================================================

def team_slots(league_config: dict = None, managers=None) -> Dict[str, str]:
    """league_config.json hub.team_slots -> {manager: slot}. Required: every
    manager exactly once, every value one of SLOTS, no slot twice."""
    if league_config is None:
        from ..data_loader import _LEAGUE_CONFIG as league_config
    if managers is None:
        from ..data_loader import MANAGERS as managers
    hub = league_config.get("hub")
    if not isinstance(hub, dict) or "team_slots" not in hub:
        raise V2Error("config/league_config.json has no hub.team_slots: each manager's colour slot "
                      f"({', '.join(SLOTS)}) is required")
    ts = hub["team_slots"]
    if not isinstance(ts, dict):
        raise V2Error("config/league_config.json hub.team_slots must be an object")
    got = {k: v for k, v in ts.items() if not str(k).startswith("_")}
    missing = [m for m in managers if m not in got]
    extra = [k for k in got if k not in managers]
    if missing or extra:
        raise V2Error(f"hub.team_slots: missing {missing}, unknown {extra}")
    bad = {k: v for k, v in got.items() if v not in SLOTS}
    if bad:
        raise V2Error(f"hub.team_slots: {bad} -- each must be one of {', '.join(SLOTS)}")
    if len(set(got.values())) != len(got):
        raise V2Error(f"hub.team_slots gives two managers one colour: {got}")
    return {m: got[m] for m in managers}


def gm_chat_url(league_config: dict = None):
    """league_config.json hub.gm_chat_url: the GM chat page's address (its own,
    never the hub's: deploy/gm-worker, Nick 12-02), or None when it isn't set
    (Home's row and the Front office's card are then left out). RAISES when
    it is set to anything but an https address."""
    if league_config is None:
        from ..data_loader import _LEAGUE_CONFIG as league_config
    url = (league_config.get("hub") or {}).get("gm_chat_url")
    if url is None or url == "":
        return None
    if not isinstance(url, str) or not re.fullmatch(r"https://[A-Za-z0-9.-]+(:\d+)?(/[A-Za-z0-9._~/-]*)?", url):
        raise V2Error(f"config/league_config.json hub.gm_chat_url must be an https address, not {url!r}")
    return url


_WORD = re.compile(r"[^\W\d_]+")


def monogram(team_name: str) -> str:
    """The first letter of each of the first two words (runs of letters), or a
    one-word name's first two letters; upper case. RAISES when that is not two
    letters."""
    words = _WORD.findall(str(team_name or ""))
    if not words:
        raise V2Error(f"team name {team_name!r} has no letters: no monogram")
    mono = (words[0][0] + words[1][0]) if len(words) >= 2 else words[0][:2]
    if len(mono) != 2:
        raise V2Error(f"team name {team_name!r} gives the monogram {mono!r}, not two letters")
    return mono.upper()


def monograms(team_of: Dict[str, str]) -> Dict[str, str]:
    """{manager: monogram}; two teams with one monogram RAISE."""
    out = {m: monogram(t) for m, t in team_of.items()}
    seen = {}
    for m, mono in out.items():
        if mono in seen:
            raise V2Error(f"{team_of[seen[mono]]!r} and {team_of[m]!r} both give the monogram {mono}: "
                          "rename one, or change the rule in modules/hub_v2/data.monogram")
        seen[mono] = m
    return out


# =============================================================================
# formatting
# =============================================================================

_ORD = {1: "1st", 2: "2nd", 3: "3rd", 4: "4th"}        # a team's rank in words (rule A.8)


def _int(x: float) -> str:
    """A measured number: DEC1's one decimal (text.num1). The name is history."""
    return num1(x)


def _signed_int(x: float) -> str:
    """A signed measured number: DEC1's one decimal (text.signed1)."""
    return signed1(x)


def night_cells(nights: list, a: str, b: str) -> list:
    """R1: the Summary's night-by-night chart, every printed string made here
    (the page prints them): each night {"iso", "k" ("b" banked, "p" to come),
    "a", "b" (its points, the line's own), "ha", "hb" (each bar's height, a
    share of the chart's tallest night), "dow", "d", "top" (a banked night:
    its winner's margin, "+40.0", on the two printed scores (DEC1: one decimal); a night to
    come: each team's starts left, "8\u00b77"), "top_m" (the winner, for his
    colour), "aria"}. In place; returns the list."""
    vals = [x for n in nights for x in (n["a"], n["b"]) if x is not None]
    top = max(vals) if vals and max(vals) > 0 else 1.0
    for n in nights:
        d = date.fromisoformat(n["iso"])
        n["dow"], n["d"] = f"{d:%a}", str(d.day)
        n["ha"] = f"{100.0 * max(0.0, n['a']) / top:.0f}%" if n["a"] is not None else "0%"
        n["hb"] = f"{100.0 * max(0.0, n['b']) / top:.0f}%" if n["b"] is not None else "0%"
        if n["k"] == "b":
            ra, rb = printed1(n["a"]), printed1(n["b"])              # DEC1: the printed scores
            w = a if ra > rb else b if rb > ra else ""
            n["top"] = f"+{num1(abs(ra - rb))}" if w else ("even" if ra else "")
            n["top_m"] = w
            n["aria"] = (f"{day_text(d)}: {a} {num1(ra)}, {b} {num1(rb)}" + (f", {w} by {num1(abs(ra - rb))}" if w else "")
                         + ". Open its box score")
        else:
            sa, sb = n.get("sa") or "", n.get("sb") or ""
            n["top"] = f"{sa}\u00b7{sb}" if (sa or sb) else ""
            n["top_m"] = ""
            proj = (f"{a} {num1(n['a'])}, {b} {num1(n['b'])} projected" if n["a"] is not None and n["b"] is not None
                    else "not projected yet")
            n["aria"] = (f"{day_text(d)}, to come: {proj}" + (f"; starts left: {a} {sa}, {b} {sb}" if sa or sb else "")
                         + ". Open its preview")
    return nights


def _lead_chip(f: dict, a: str, b: str) -> Optional[dict]:
    if not f or f.get("ba") is None:
        return None
    ra, rb = printed1(f["ba"]), printed1(f["bb"])                # DEC1: the printed scores
    if ra == rb:
        return {"t": f"Tied {num1(ra)}", "m": "", "dir": ""}
    w = a if ra > rb else b
    return {"t": f"{w} +{num1(abs(ra - rb))}", "m": w, "dir": ""}


def _win_chip(m: str, w: float, p) -> dict:
    """R1: one side's win chance chip, {"t", "dir"}: "Dana 48% \u25bc 1"."""
    t, dr = f"{m} {chance1(w)}", ""
    if p is not None:
        mv, dr = pct_move1(w - p)
        t += f" {mv}" if mv else ""
    return {"t": t, "dir": dr if dr in ("up", "down") else ""}


def timeline_view(items: list, a: str, b: str, left: Optional[tuple]) -> list:
    """R1: the timeline (timeline()) as the page prints it, newest first:
    {"kind", "eyebrow" (the night's date, rule A.10), "chips": [{"t", "m"
    (a manager: his colour), "dir" ("up" / "down": the win chance's move)}],
    "texts"}. Chips: the lead ("Jordan +30", the two printed whole scores),
    the win chance and its move since the last nightly ("Dana 48% \u25bc 1",
    rule A.1), and on the newest night the starts left ("Starts left 30 \u00b7
    30", the Starts left grid's totals); Monday's preview carries the
    newsletter's line."""
    out, first_night = [], True
    for it in items:
        chips = []
        if it["kind"] == "final":
            nd = it.get("night")
            eyebrow = "Final" + (f" \u00b7 {day_text(date.fromisoformat(nd))}" if nd else "")
            lc = _lead_chip(it.get("f"), a, b)
            if lc:
                chips.append(lc)
        elif it["kind"] == "night":
            eyebrow = "Latest update" if it["legacy"] else day_text(date.fromisoformat(it["night"]))
            f = it.get("f")
            lc = _lead_chip(f, a, b)
            if lc:
                chips.append(lc)
            if f and f.get("wa") is not None:
                # Nick 12-14 (as mocked): the viewer's own side's chance in his
                # game ("Dana 48% \u25bc 1"); the favorite's for everyone else.
                # Both are printed; viewer_css shows the right one client side.
                sides = {m: _win_chip(m, w, p) for m, w, p in ((a, f["wa"], f.get("pa")), (b, f["wb"], f.get("pb")))}
                fav = a if f["wa"] >= f["wb"] else b
                chips.append(dict(sides[fav], m="", sides=sides))
            if first_night and left is not None:
                chips.append({"t": f"Starts left {left[0]} \u00b7 {left[1]}", "m": "", "dir": ""})
            first_night = False
        else:
            eyebrow = "Monday\u2019s preview"
            if it.get("line"):
                chips.append({"t": f"Newsletter line: {it['line']}", "m": "", "dir": ""})
        out.append({"kind": it["kind"], "eyebrow": eyebrow, "chips": chips,
                    "texts": [hub_words(t) for t in (it.get("texts") or [it["text"]])]})
    return out


def issue_item(summary: dict, parts: list, chips: list) -> dict:
    """MS1: a finished week's timeline item with the published issue's own
    matchup summary (hub_matchups.past_summary), its words exactly as
    published (no hub_words), in the Final paragraph's place, with its chips;
    "issue" names the file its link opens in the issue frame."""
    n = summary["issue"]
    return {"kind": "issue", "eyebrow": f"Matchup summary \u00b7 Issue {n}", "chips": list(chips), "texts": [],
            "parts": parts, "issue": {"week": n, "file": summary["file"], "text": f"From issue {n}"}}


def final_r1(a: str, b: str, won: str, margin: str, close_win, close_spread: str, covered: str) -> dict:
    """R1: a finished matchup's card in the live card's shape (rule B.2),
    every string: Won / Lost under the scores, the bar at the closing line's
    win chance ("At the close"; none without a closing line, a one-line
    note), the tiles Line (the closing spread), Margin and Covered (cover())."""
    res = {"a": "Won" if won == "a" else "Lost" if won == "b" else "Tied",
           "b": "Won" if won == "b" else "Lost" if won == "a" else "Tied"}
    if close_win is None:
        bar, cap = None, NO_CLOSE[:-1]
    else:
        bar = {"bar_a": f"{float(close_win[0]):.1f}%", "la": f"{a} {chance1(close_win[0])}",
               "lb": f"{b} {chance1(close_win[1])}"}
        cap = "At the close"
    cov = ("Push" if covered == "push" else f"{covered} \u2713" if covered else DASH)
    return {"res": res, "close_bar": bar, "close_cap": cap,
            "tiles": [{"label": "Line", "value": close_spread or "No line"},
                      {"label": "Margin", "value": margin},
                      {"label": "Covered", "value": cov}]}


def _lo(text: str) -> int:
    """The low end of a count printed as "6" or "5\u20136" (hub_state._rng)."""
    return int(str(text).split("\u2013")[0])


def first_sentence(text: str) -> str:
    """The text up to its first sentence end ('. ', '! ' or '? ' before a
    capital), or all of it."""
    m = re.search(r"[.!?](?=\s+[A-Z\u201c\"])", text)
    return text[:m.end()] if m else text


def bucket(v: int, edges) -> int:
    """1 + how many edges v reaches: 1..len(edges)+1."""
    return 1 + sum(1 for e in edges if v >= e)


# =============================================================================
# the games grids' tooltips (4c2, HUB_PREVIEW_NOTES s.3): one small dark box,
# {"h": the week or the day, "b": the days or who, "f": the marks}, strings
# =============================================================================

def week_head(w: int, sub: str) -> str:
    return f"Wk {w}" + (" rest" if sub == "rest" else "")


def day_name(d: date, long_week: bool) -> str:
    """"Mon", or "Mon Dec 21" in a week longer than seven days (rule 9)."""
    return day_text(d) if long_week else f"{d:%a}"


def b2b_text(days: list, long_week: bool) -> list:
    """["Fri\u2013Sat B2B"] for each pair of consecutive days in `days`."""
    ds = sorted(days)
    return [f"{day_name(x, long_week)}\u2013{day_name(y, long_week)} B2B" for x, y in zip(ds, ds[1:])
            if (y - x).days == 1]


def player_week_tip(av, name: str, w: int, sub: str, days: list, long_week: bool) -> tuple:
    """(count, tip) for a player's week: the days he will play (av.plays, the
    count's own rule), back-to-backs among them, and his team's game days he
    is out ("out Mon"), so the count and the days agree."""
    plays = av.playable(name, days)
    out = [d for d in days if av.has_game(name, d) and d not in plays]
    marks = b2b_text(plays, long_week)
    if out:
        marks.append("out " + ", ".join(day_name(d, long_week) for d in out))
    body = " \u00b7 ".join(day_name(d, long_week) for d in plays) or "No games he will play"
    tip = {"h": week_head(w, sub), "b": body}
    if marks:
        tip["f"] = " \u00b7 ".join(marks)
    return len(plays), tip


def starters_on(av, m: str, d: date) -> tuple:
    """(starters, maybe, out tonight): the daily fill of who will play (the
    grid's own fit, hub_v2.ranges.day_fill since 5d2), a Q's next game added
    when it fits, and the NBA report's Outs. Names."""
    from .ranges import day_fill
    x = day_fill(av, m, d, light_max=0)
    st = list(x.sure_started)
    return st, [p for p in x.started if p not in st], list(x.nba_out)


# =============================================================================
# the title-odds sparkline
# =============================================================================

def odds_by_week(rows: list, key: str, latest: dict, ends: dict = None) -> dict:
    """{week: {manager: odds}}: each week's odds are the LAST run made for that week (title_odds_history's own
    "week", in file order: once the weekly build has run, the published number), as Front office
    (gm_scout._odds), Team > Stats and League show them. E15: this chart took the last run DATED inside the
    week, before its Sunday games. title_odds_history.week_rows is the rule (12-24; ends: its week_end_days).
    The week of the run the power rows read (title_odds_latest) is that run itself: Monday's closing run appends a row and re-prices no power rows (11-23: 31.3% beside 30.2%)."""
    from ..title_odds_history import week_rows
    now = int(latest["week"])
    out = {w: r[key] for w, r in week_rows(rows, key, ends).items() if w < now}
    out[now] = latest[key]
    return out


def odds_view(shown: dict, before: Optional[dict]) -> dict:
    """R4 (rule A.1): {manager: {"odds": "40%", "delta": "\u25b2 2", "dir": "up" |
    "down" | "flat" | "none"}} for one run's odds and the run's before it (None:
    the first run) -- the ONE print of the odds and their change: Home's power
    rankings, the team page, League > Standings and the manager card all show
    these. A change that rounds to nothing is "\u2013", no run before is a dash."""
    out = {}
    for m, v in shown.items():
        if before and m in before:
            t, d = pct_move1(float(v) - float(before[m]))
            t = t or "\u2013"
        else:
            t, d = DASH, "none"
        out[m] = {"odds": chance1(v), "delta": t, "dir": d}
    return out


def power_odds(base, data, managers, power: dict) -> dict:
    """odds_view for the power rows' own odds (power["kind"]: title, then playoff,
    then Cup odds) from the run they were read from (hub_state.title_odds_inputs)."""
    from ..hub_state import ODDS_KEY, title_odds_inputs
    _res, latest, prev = title_odds_inputs(base, data, managers)
    key = ODDS_KEY[power["kind"]]
    if not latest.get(key):
        raise V2Error(f"the latest title-odds run {latest['run_id']} has no {key}")
    return odds_view(latest[key], (prev or {}).get(key))


def sparks(points: dict, managers, label: str) -> tuple:
    """({manager: spark}, scale): each manager's odds at the end of each week
    so far (odds_by_week's), the current week's being the latest run; at most
    SPARK_MAX_POINTS, oldest first. One shared y-scale: 0 to the next multiple
    of 25 above every value."""
    by_week = sorted(points.items())[-SPARK_MAX_POINTS:]
    if not by_week:
        raise V2Error("no title-odds run in any week so far: no sparkline")
    out, top = {}, 0.0
    for m in managers:
        vals = []
        for w, vs in by_week:
            if m not in vs:
                raise V2Error(f"the week-{w} title-odds point has no value for {m}")
            vals.append(float(vs[m]))
        top = max(top, max(vals))
        texts = [chance1(v) for v in vals]
        out[m] = {"values": vals, "texts": texts, "labels": [f"Wk {w}" for w, _ in by_week],
                  "aria": f"{label} at the end of each week: "
                          + ", ".join(f"Week {w} {t}" for (w, _), t in zip(by_week, texts))}
    mx = 25.0 * max(1, math.ceil(top / 25.0))
    scale = {"max": mx, "top": share1(mx)}         # HC1 H2: no standing scale note
    return out, scale


# =============================================================================
# the matchup charts' series
# =============================================================================

def day_tick(d: date, n_days: int) -> str:
    """A matchup chart's day label: "Mon" in a 7-day week; one letter ("M")
    in a longer one, where three letters run together on a phone (12-02)."""
    return f"{d:%a}" if n_days <= 7 else f"{d:%a}"[0]


def win_series(entry: dict, a: str, b: str, points: list, tz, team_of: dict, mono: dict = None) -> dict:
    """The Win % chart's points: x the moment's place in the week (0..1), the
    two percentages, the tap text (time, run or cause, both values), and an
    event label where the engine recorded a cause off the routine schedule and
    the line moved. points: hub_charts.winprob_points (the current chart's own)."""
    from datetime import time as _time
    a0 = date.fromisoformat(str(entry["start_date"])[:10])
    b0 = date.fromisoformat(str(entry["end_date"])[:10])
    t0 = datetime.combine(a0, _time(0), tzinfo=tz)
    span = (datetime.combine(b0 + timedelta(days=1), _time(0), tzinfo=tz) - t0).total_seconds()
    out, prev = [], None
    for dt, pa, pb, lab in points:
        x = min(max((dt - t0).total_seconds() / span, 0.0), 1.0)
        when = "Final" if lab == "final" else stamp(dt)
        routine = lab in ROUTINE or lab.endswith(" run")
        moved = prev is not None and abs(pa - prev) >= EVENT_MOVE
        ev = ""
        if not routine and moved:
            own = lab.split("; also moved")[0]
            short = own.split(": ", 1)[1] if ": " in own else own
            short = short.split(", ")[0].split("; ")[0]
            ev = short if len(short) <= EVENT_LABEL_MAX else short[:EVENT_LABEL_MAX - 1].rstrip() + "\u2026"
        cause = "" if lab == "final" else hub_words(lab)
        pt = {"x": x, "a": float(pa), "b": float(pb), "ta": chance1(pa), "tb": chance1(pb), "when": when,
              "cause": cause, "event": ev}
        if ev:
            # 4c2: a hollow up/down dot, its words in the tooltip only
            sw = float(pa) - float(prev)
            pt["dir"] = "up" if sw > 0 else "down"
            pt["tip"] = {"h": when, "b": hub_words(short), "f": f"{a} {pct_move1(sw)[0] or NDASH}"}
        out.append(pt)
        prev = pa
    days = [a0 + timedelta(days=i) for i in range((b0 - a0).days + 1)]
    ticks = [{"x": (i + 0.5) / len(days), "t": day_tick(d, len(days))} for i, d in enumerate(days)]
    last = out[-1] if out else None
    aria = (f"{a}'s chance to beat {b} through the week: "
            + ("no priced line yet" if not last else
               f"{'won' if last['a'] > 50 else 'lost' if last['a'] < 50 else 'tied'}, from {out[0]['ta']} at the first line"
               if points[-1][3] == "final" else f"{last['ta']} now")
            + ".")
    return {"points": out, "ticks": ticks, "yticks": [{"v": 0.0, "t": share1(0)}, {"v": 50.0, "t": share1(50)},
                                                      {"v": 100.0, "t": share1(100)}],              # DEC1
            "aria": aria, "empty": "" if out else "No priced line yet this week."}


def flow_series(entry: dict, a: str, b: str, banked: dict, expected: Optional[dict], team_of: dict,
                mono: dict) -> dict:
    """The Game flow chart: each team's points added up by day, banked
    (solid) then the same pricing run's expected days (dashed), with a tap
    text per day and the y ticks. The dashed end is the line's projected
    final (hub_matchups checks the same sums)."""
    a0 = date.fromisoformat(str(entry["start_date"])[:10])
    b0 = date.fromisoformat(str(entry["end_date"])[:10])
    days = [a0 + timedelta(days=i) for i in range((b0 - a0).days + 1)]
    iso = [d.isoformat() for d in days]
    nb = len(banked.get(a) or {})
    series = {}
    for m in (a, b):
        run, seq = 0.0, [0.0]
        for d in iso[:nb]:
            run += float(banked[m][d])
            seq.append(run)
        exp = None
        if expected is not None and nb < len(iso):
            e = expected.get(m) or {}
            if set(e) != set(iso[nb:]):
                raise V2Error(f"game flow: the expected days for {m} are {sorted(e)}, not {iso[nb:]}")
            exp, r2 = [run], run
            for d in iso[nb:]:
                r2 += float(e[d])
                exp.append(r2)
        end = exp[-1] if exp else seq[-1]
        kind = "exp." if exp else ("final" if nb == len(iso) else "so far")
        series[m] = {"banked": seq, "exp": exp, "end": end,
                     "label": f"{m} {_int(end)}", "kind": kind}
    top = max([v for m in (a, b) for v in series[m]["banked"] + (series[m]["exp"] or [])] + [1.0])
    step = 500 if top > 1000 else 250 if top > 400 else 100
    vmax = step * math.ceil(top / step)
    mid = vmax / 2
    yticks = [{"v": 0.0, "t": num1(0)}, {"v": mid, "t": _int(mid)}, {"v": float(vmax), "t": _int(vmax)}]
    tips = []
    for i, d in enumerate(days):
        if i < nb:
            tips.append(f"Through {day_text(d)}: {a} {_int(series[a]['banked'][i + 1])}, "
                        f"{b} {_int(series[b]['banked'][i + 1])}")
        elif series[a]["exp"] is not None:
            j = i - nb + 1
            tips.append(f"Expected through {day_text(d)}: {a} {_int(series[a]['exp'][j])}, "
                        f"{b} {_int(series[b]['exp'][j])}")
        else:
            tips.append(f"{day_text(d)}: not played yet")
    aria = (f"Points added up by day: {a} {_int(series[a]['banked'][-1])}, "
            f"{b} {_int(series[b]['banked'][-1])} banked"
            + (f"; projected to finish {_int(series[a]['end'])} to {_int(series[b]['end'])}"
               if series[a]["exp"] else "") + ".")
    return {"n_days": len(days), "nb": nb, "ticks": [{"i": i, "t": day_tick(d, len(days))} for i, d in enumerate(days)],
            "ymax": float(vmax), "yticks": yticks, "series": series, "tips": tips, "aria": aria}


# =============================================================================
# the build
# =============================================================================

def build_soft(base, ctx: dict, echo=print) -> tuple:
    """(v2, error): build(), or (None, {"stage", "error"}) and a loud echo.
    The nightly must never lose the current hub to the new one."""
    try:
        return build(base, ctx), None
    except Exception as e:                       # noqa: BLE001 -- v2 fails softly until the switch-over
        err = {"stage": "v2", "error": f"{type(e).__name__}: {e}".splitlines()[0][:500]}
        echo(f"NEW HUB KEYS FAILED (payload v2 left out; the current hub goes on): {err['error']}")
        return None, err


def players_soft(base, payload: dict, ctx: dict, echo=print) -> tuple:
    """(v2, error) with v2["players"] and v2["ratings"] added (4c1,
    modules/hub_v2/players.py), after hub_cards.annotate gave the card keys.
    A failure here leaves v2 out, as build_soft does (v2 is whole or absent):
    (None, {"stage": "players", "error"}), echoed loudly. A RATINGS failure is
    not one of these: it is recorded in ctx["ratings"]["error"] and the
    Players tab shows no OVR/POT, saying why."""
    from . import players
    try:
        block, rblock = players.build(base, payload, ctx)
    except Exception as e:                       # noqa: BLE001 -- v2 fails softly until the switch-over
        err = {"stage": "players", "error": f"{type(e).__name__}: {e}".splitlines()[0][:500]}
        echo(f"NEW HUB KEYS FAILED (payload v2 left out; the current hub goes on): {err['error']}")
        return None, err
    v2 = payload["v2"]
    v2["players"], v2["ratings"] = block, rblock
    return v2, None


def teams_soft(base, payload: dict, ctx: dict, echo=print) -> tuple:
    """(v2, error) with each team's roster.detail (4c2, modules/hub_v2/
    roster.py) and Team value (team_value.py) added, after the Players rows.
    A failure leaves v2 out, softly, as build_soft does: (None, {"stage":
    "roster", "error"}), echoed loudly."""
    from . import roster, team_value as tvm
    v2 = payload["v2"]
    try:
        active = {m: [p["name"] for p in rb["players"] if not p["in_il"]] for m, rb in payload["rosters"].items()}
        fa = list(dict.fromkeys(r["name"] for r in payload["free_agents"]["rows"]
                                + (payload["free_agents"].get("range_rows") or [])))   # 5e: Value to you
        # VTY1: Value to you over every Market range -- priced by the nightly (its fa_value_out),
        # reused from its record (output/fa_value_ranges.json) by every other build
        # WR1: ... and with fa_value_reprice, priced again for each manager whose roster changed since
        fa_out = ctx.get("fa_value_out")
        again = bool(ctx.get("fa_value_reprice")) and fa_out is not None
        rl = _range_list(ctx)
        price = fa_out is not None and not again
        prior, prior_note = (None, None) if (price or rl is None) else tvm.read_ranges(base)
        il: list = []                            # VTY2: the IL slots of the same weeks
        coming = tvm.coming_rosters(base, ctx["now"], ctx["week"], ctx["wk_dates"], ctx["data"], il_out=il)
        tv = tvm.compute(data=ctx["data"], now=ctx["now"], week=ctx["week"], wk_dates=ctx["wk_dates"],
                         active=active, pool=list(ctx["pool"]) + [n for n in fa if n not in set(ctx["pool"])],
                         tag_row=ctx["tag_row"], tags=ctx["tags"], fa=fa, ranges=rl,
                         mode=None if rl is None else ("price" if price else "reuse"),
                         prior=prior, prior_note=prior_note, reprice=again,
                         # B3: the rosters he will really have in those weeks (pending claims applied)
                         coming=coming, il=il or None)
        if rl is None:                           # Players keep Advice's two weeks; Market's ranges: dashes, said
            tv["fa_stale"] = {"all": NO_RANGE_LIST, "managers": {}, "ranges": {}}
        if fa_out is not None and tv.get("fa_record") is not None:
            fa_out["record"] = tv["fa_record"]
            fa_out["repriced"], fa_out["seconds"] = tv.get("fa_repriced") or [], tv.get("fa_seconds")
        prices = tvm.title_prices(base, list(payload["rosters"]), tv["weeks"]) if tv["weeks"] else ({}, "", "")
        # VTY2: before the rosters read it
        v2["worth"] = worth_soft(base, tv, rl, list(v2["team_order"]), [z["name"] for z in v2["players"]["rows"]], echo=echo)
        wk = {int(w): list(v) for w, v in ctx["wk_dates"].items()}
        today = ctx["today"]
        sched_days = [[d for d in wk.get(ctx["week"], []) if d >= today], wk.get(ctx["week"] + 1, []),
                      wk.get(ctx["week"] + 2, [])]
        shared, detail = roster.build(base, payload, dict(ctx, players_block=v2["players"], team_value=tv,
                                                          title_prices=prices, sched_days=sched_days))
    except Exception as e:                       # noqa: BLE001 -- v2 fails softly until the switch-over
        err = {"stage": "roster", "error": f"{type(e).__name__}: {e}".splitlines()[0][:500]}
        echo(f"NEW HUB KEYS FAILED (payload v2 left out; the current hub goes on): {err['error']}")
        return None, err
    v2["roster_cols"] = shared
    for m, d in detail.items():
        v2["teams"][m]["roster"]["detail"] = d
    v2["team_value"] = {"weeks": tv["weeks"], "seconds": tv["seconds"], "sims": tv["sims"]}
    v2["fa_value"] = fa_value_view(tv, prices, list(payload["rosters"]), fa)
    if v2["fa_value"]["error"]:
        echo(f"VALUE TO YOU FAILED (Players and Market show no Value to you; the hub goes on): "
             f"{v2['fa_value']['error']}")
    return v2, None


def worth_soft(base, tv: dict, rl, managers: list, names: list, echo=print) -> dict:
    """VTY2: v2["worth"] (hub_v2/worth.block): every player's value to every manager by range. Soft: a failure
    is named and the pages show dashes."""
    from . import team_value as tvm, worth
    try:
        out = worth.block(tv, tvm.week_prices(base, managers) if tv.get("weeks") else None, rl, managers, names)
    except Exception as e:                       # noqa: BLE001 -- the pages show dashes and say so
        out = {"error": f"{type(e).__name__}: {e}".splitlines()[0][:300], "ranges": [], "default": None, "values": {},
               "owner": {}, "noise": {}, "stale": {}}
        echo(f"VALUE TO YOU FAILED (every page shows dashes; the hub goes on): {out['error']}")
    return out


NO_RANGE_LIST = "the hub build passed no range list (hub_state's teams step): Market's ranges show no Value to you"


def _range_list(ctx: dict):
    """VTY1: Market's ranges (hub_state.sched_ctx_ranges, the one list), which
    Value to you prices, or None when the build passed none: then Value to
    you is Advice's two weeks only, priced as before VTY1 (Players' column),
    Market's ranges show dashes, and the run row says why (soft_notes) --
    never the two weeks' number under another range's name."""
    rl = ctx.get("range_list")
    return None if rl is None else list(rl)


def fa_value_view(tv: dict, prices: tuple, managers: list, fa: list) -> dict:
    """5e: "Value to you", the strings: {"weeks", "seconds", "n", "error",
    "values": {free agent: {manager: {"tv", "td", "drop", "tv_k", "td_k"}}}}
    (team_value.compute's fa_values, Title delta at each manager's price of a
    point, as the roster's Title delta). Soft: an error leaves values empty.
    "values" is Advice's two weeks (the GM's pool). VTY2: every page's range
    numbers are v2["worth"]'s (worth_soft), never here.

    VTY1: "stale" {"all": why or None,
    "managers": {manager: why}, "ranges": {key: why}} (a reused number the
    record can't stand behind is left out, and said), "source" ("priced" by
    the nightly | "reused" from its record), "priced_at" (the record's run)
    and "span" (the weeks priced); WR1: "priced_by" {manager: his own
    pricing's time} for each one priced again since."""
    from .roster import _signed0, _signed1
    out = {"weeks": list(tv.get("weeks") or []), "seconds": tv.get("fa_seconds", 0.0), "n": len(fa),
           "error": tv.get("fa_error"), "values": {},
           "stale": tv.get("fa_stale") or {"all": None, "managers": {}, "ranges": {}},
           "source": tv.get("fa_source"), "priced_at": tv.get("fa_priced_at"), "span": list(tv.get("fa_span") or []),
           "managers": list(managers), "priced_by": dict(tv.get("fa_priced_by") or {})}
    if out["error"] or not tv.get("weeks"):
        if not tv.get("weeks") and not out["error"]:
            out["error"] = "no window left this season"
        return out
    pr = prices[0] if prices else {}
    for m in managers:
        for n, t in (tv["fa_values"].get(m) or {}).items():
            td = t["pts"] * pr[m] if m in pr else None
            out["values"].setdefault(n, {})[m] = {
                "tv": _signed0(t["pts"]), "tv_k": round(t["pts"], 4),
                "td": DASH if td is None else _signed1(td), "td_k": None if td is None else round(td, 4),
                "drop": t["drop"] or ""}
    return out


def home_soft(base, payload: dict, ctx: dict, echo=print) -> dict:
    """5e: v2["home"] = {"nightly": Last night . Tonight, "window": Moves
    window, "flags": HF1's open flags (modules/open_flags.hub_view; shown to
    the commissioner's "I'm..." only)} (modules/hub_v2/home.py), each SOFT ON
    ITS OWN: a failure leaves
    {"error"} (the card says "Couldn't update", the run row names it:
    soft_notes) and never v2_error. Pops v2["_swing"]. Returns v2["home"]."""
    from . import home
    v2 = payload["v2"]
    raw = v2.pop("_swing", None)
    reg = (payload.get("cards") or {}).get("players") or {}
    key_of = {v["name"]: k for k, v in reg.items()}
    from ..headshots import player_slug

    def card_of(n):
        """His card key: the registry's own spelling, else his slug (a card's
        key is his slug; LN1: Yahoo's spelling of a free agent's name)."""
        k = key_of.get(n)
        if k is None and n:
            s = player_slug(n)
            k = s if s in reg else None
        return k
    c = dict(ctx, card_of=card_of, swing_raw=raw, base=base)        # base: HL1, the ledger's carried claims
    out = {}
    for k, fn, label in (("nightly", home.nightly, "LAST NIGHT \u00b7 TONIGHT"), ("window", home.window, "MOVES WINDOW"),
                         ("flags", home.flags, "FLAGS")):
        try:
            out[k] = fn(c)
        except Exception as e:                   # noqa: BLE001 -- a Home card fails softly (5e)
            out[k] = {"error": f"{type(e).__name__}: {e}".splitlines()[0][:300]}
            echo(f"{label} FAILED (the card says it couldn't update; the hub goes on): {out[k]['error']}")
    v2["home"] = out
    return out


def soft_notes(payload: dict, side: Optional[dict] = None) -> list:
    """5e: the new hub's soft failures for the run row: a Home card that
    couldn't update, Value to you. side (MV1): the side file's object
    (players_file), where SIDE_KEYS ride by the time the nightly writes its
    row -- the manager cards and the Money view are read there when the
    payload no longer carries them."""
    v2 = payload.get("v2") or {}
    moved = (side or {}).get("moved") or {}

    def league_key(k):
        lg = v2.get("league") or {}
        return lg[k] if k in lg else moved.get(f"league.{k}")
    out = []
    for k, label in (("nightly", "Last night \u00b7 Tonight"), ("window", "Moves window"), ("flags", "Flags")):
        e = ((v2.get("home") or {}).get(k) or {}).get("error")
        if e:
            out.append(f"{label} couldn't update: {e}")
    fb = (((v2.get("home") or {}).get("nightly") or {}).get("last") or {}).get("fallback")
    if fb:                                                  # LN1: the card fell back to the tracked players
        out.append(f"Last night's top games: tracked players only ({fb})")
    e = (v2.get("bets") or {}).get("error")                 # BT1: the matchup cards' Bet links
    if e:
        out.append(f"Bet links couldn't update: {e}")
    e = ((league_key("money") or {}).get("bets") or {}).get("error")      # BT1: League > Money's bets
    if e:
        out.append(f"League > Money's bets couldn't update: {e}")
    e = e_fa = (v2.get("fa_value") or {}).get("error")
    if e and e != "no window left this season":
        out.append(f"Value to you couldn't update: {e}")
    st = (v2.get("fa_value") or {}).get("stale") or {}      # VTY1: a reused number never silently stale
    if st.get("all"):
        out.append(f"Value to you not shown (dashes): {st['all']}")
    for m, why in sorted((st.get("managers") or {}).items()):
        out.append(f"Value to you for {m} not shown (dashes): {why}")
    for k, why in sorted((st.get("ranges") or {}).items()):
        out.append(f"Value to you's {k} range not shown (dashes): {why}")
    if st.get("horizon"):
        out.append(f"Value to you over Advice's two weeks not in the GM's pack: {st['horizon']}")
    if st.get("reprice_error"):                             # WR1
        out.append(f"Value to you couldn't be priced again: {st['reprice_error']}")
    w = v2.get("worth") or {}                               # VTY2: rostered players' numbers, where the free agents' stand
    if w.get("error") and not st.get("all") and not e_fa and w["error"] != "no window left this season":
        out.append(f"Value to you not shown for any player (dashes): {w['error']}")
    for k, why in sorted((w.get("stale") or {}).items()):
        if k not in (st.get("ranges") or {}):
            out.append(f"Value to you's {k} range not shown (dashes): {why}")
    e = (league_key("managers") or {}).get("error")       # MC2
    if e:
        out.append(f"Manager cards couldn't update: {e}")
    e = (league_key("money") or {}).get("error")          # MV1
    if e:
        out.append(f"Money view couldn't update: {e}")
    e = (v2.get("tstats") or {}).get("error")              # TS2
    if e:
        out.append(f"Team stats couldn't update: {e}")
    e = (v2.get("box") or {}).get("error")                 # BX1
    if e:
        out.append(f"Box score couldn't update: {e}")
    e = (v2.get("box") or {}).get("preview_error")         # BX2
    if e:
        out.append(f"The day preview couldn't update: {e}")
    out += [f"A past week's matchup summary isn't shown: {n}" for n in v2.get("summary_notes") or []]     # MS1
    from .. import coverage
    out += coverage.lines(payload.get("coverage"))         # CV1: named, with no card, row or stats
    e = v2.get("vsp_error")                                 # MC1
    if e:
        out.append(f"The matchup cards' vs proj couldn't update: {e}")
    e = (v2.get("front") or {}).get("error")               # FO1
    if e:
        out.append(f"Front office couldn't update: {e}")
    pl = v2.get("players") or (side or {}).get("players") or {}
    e = (pl.get("card_sched") or {}).get("error")           # PC1
    if e:
        out.append(f"The player cards' Schedule tab couldn't update: {e}")
    if v2.get("ahead_error"):                               # HD1
        out.append(f"The week ahead not shown: {v2['ahead_error']}")
    rb = (v2.get("league_history") or (side or {}).get("league_history") or {}).get("records") or {}      # RK1
    out += [f"Record book: {x}" for x in rb.get("skipped") or []]
    return out


def market_soft(base, payload: dict, ctx: dict, echo=print) -> tuple:
    """(v2, error) with v2["market"] added (4c3, modules/hub_v2/market.py),
    after the Players rows. A failure leaves v2 out, softly, as build_soft
    does: (None, {"stage": "market", "error"}), echoed loudly."""
    from . import market
    v2 = payload["v2"]
    try:
        v2["market"] = market.build(payload, ctx)
    except Exception as e:                       # noqa: BLE001 -- v2 fails softly until the switch-over
        err = {"stage": "market", "error": f"{type(e).__name__}: {e}".splitlines()[0][:500]}
        echo(f"NEW HUB KEYS FAILED (payload v2 left out; the current hub goes on): {err['error']}")
        v2.pop("market", None)
        return None, err
    return v2, None


def sched_soft(base, payload: dict, ctx: dict, echo=print) -> tuple:
    """(v2, error) with v2["sched"] (Team > Schedule) and v2["next_week"]
    (Matchups > Next week) added (5d2, modules/hub_v2/schedule.py), after the
    Players rows (their card keys). A failure leaves v2 out, softly, as
    build_soft does: (None, {"stage": "schedule", "error"}), echoed loudly."""
    from . import schedule
    v2 = payload["v2"]
    try:
        keys = {r["name"]: r.get("key") for r in (v2.get("players") or {}).get("rows", [])}
        v2["sched"], v2["next_week"] = schedule.build(dict(ctx, roster_blocks=payload["rosters"],
                                                           card_of=lambda n: keys.get(n)))
    except Exception as e:                       # noqa: BLE001 -- v2 fails softly
        err = {"stage": "schedule", "error": f"{type(e).__name__}: {e}".splitlines()[0][:500]}
        echo(f"NEW HUB KEYS FAILED (payload v2 left out; the current hub goes on): {err['error']}")
        v2.pop("sched", None)
        v2.pop("next_week", None)
        return None, err
    from . import week_ahead                     # HD1: the matchup Summary's first card (soft on its own)
    week_ahead.attach(payload, ctx, base=base, echo=echo)
    return v2, None


def pcols_soft(base, payload: dict, ctx: dict, echo=print) -> tuple:
    """(v2, error) with v2["players"]["groups"] (5d2 s.3: the Players tab's
    Detailed groups, modules/hub_v2/pcols.py), after the roster's Detailed
    columns. A failure leaves v2 out, softly: (None, {"stage": "players
    groups", "error"}), echoed loudly."""
    from . import pcols
    from ..ratings import config as rcfg
    v2 = payload["v2"]
    try:
        g = pcols.build(base, payload, ctx)
        g.update(pcols.shared(bool(rcfg()["archetype"]["enabled"])))
        v2["players"]["groups"] = g
    except Exception as e:                       # noqa: BLE001 -- v2 fails softly
        err = {"stage": "players groups", "error": f"{type(e).__name__}: {e}".splitlines()[0][:500]}
        echo(f"NEW HUB KEYS FAILED (payload v2 left out; the current hub goes on): {err['error']}")
        v2["players"].pop("groups", None)
        return None, err
    return v2, None


def card_sched_soft(base, payload: dict, ctx: dict, echo=print) -> None:
    """PC1: the player card's Schedule tab (modules/hub_v2/pcard.schedule),
    every card's next three fantasy weeks and his fit for each team, from the
    one range source. v2["players"]["card_sched"] = {"weeks": [w..], "today",
    "join", "cards": {key: ...}, "error": None, "seconds"}; it rides in the
    side file with the Players rows. Soft on its own: a failure is its
    "error" (each card's Schedule tab says it couldn't update; soft_notes
    names it for the run row) and the rest of the hub goes on.
    ctx: {"ranges", "fa_av", "today", "join", "opp_of" (tests; else the
    stored NBA schedule's opponents)}."""
    import time as _time
    from . import pcard
    from .players import schedule_opponents, _nba_games
    v2 = payload["v2"]
    t0 = _time.perf_counter()
    src = ctx["ranges"]
    try:
        weeks = pcard.card_weeks(src.week, src.wk_dates)
        opp = ctx["opp_of"] if "opp_of" in ctx else schedule_opponents(_nba_games(base))
        cards = pcard.schedule(src, ctx.get("fa_av"), pcard.entries_of(v2["players"]["rows"]),
                               list(v2["team_order"]), ctx["today"], ctx.get("join"), opp, weeks)
        out = {"weeks": weeks, "today": ctx["today"].isoformat(),
               "join": ctx["join"].isoformat() if ctx.get("join") else None, "cards": cards, "error": None}
    except Exception as e:                       # noqa: BLE001 -- the card's tab fails softly
        out = {"weeks": [], "today": None, "join": None, "cards": {},
               "error": f"{type(e).__name__}: {e}".splitlines()[0][:400]}
        echo(f"THE CARDS' SCHEDULE TAB FAILED (the hub goes on): {out['error']}")
    out["seconds"] = round(_time.perf_counter() - t0, 2)
    v2["players"]["card_sched"] = out


def league_soft(base, payload: dict, ctx: dict, echo=print) -> tuple:
    """(v2, error) with v2["league"] and v2["league_history"] added (4c4,
    modules/hub_v2/league.py), after the Market. A failure leaves v2 out,
    softly, as build_soft does: (None, {"stage": "league", "error"}), echoed
    loudly. league_history leaves the payload for the side file with the
    Players rows (players_file), for the payload's size."""
    from . import league
    v2 = payload["v2"]
    try:
        inp = league.gather(base, data=ctx["data"], power=payload["power"], managers=list(v2["team_order"]),
                            teams=v2["teams"], newsletter=payload["newsletter"], now=ctx["now"],
                            ratings=ctx.get("ratings"), ratings_error=ctx.get("ratings_error"), live=ctx.get("live"),
                            awards=ctx.get("awards"))
        v2["league"], v2["league_history"] = league.build(inp)
    except Exception as e:                       # noqa: BLE001 -- v2 fails softly until the switch-over
        err = {"stage": "league", "error": f"{type(e).__name__}: {e}".splitlines()[0][:500]}
        echo(f"NEW HUB KEYS FAILED (payload v2 left out; the current hub goes on): {err['error']}")
        v2.pop("league", None)
        v2.pop("league_history", None)
        return None, err
    # MC2: the manager cards (hub_v2/manager.py), from the same inputs; soft on
    # their own: a failure is {"error"} (the run row names it, data.soft_notes)
    # and the hub's names stay plain. They ride in the side file (SIDE_KEYS).
    from . import manager as _mg
    try:
        extra = _mg.manager_inputs(base, schedule=ctx["data"].schedule)
    except Exception as e:                       # noqa: BLE001 -- the card fails softly
        extra, v2["league"]["managers"] = None, {"error": f"{type(e).__name__}: {e}".splitlines()[0][:400],
                                                  "order": [], "cards": {}}
    if extra is not None:
        v2["league"]["managers"] = _mg.build_soft(inp, base, extra)
    if v2["league"]["managers"].get("error"):
        echo(f"MANAGER CARDS FAILED (the hub goes on with plain names): {v2['league']['managers']['error']}")
    return v2, None


def tstats_soft(base, payload: dict, ctx: dict, echo=print) -> dict:
    """TS2: Team > Stats (modules/team_stats, the one definition; the parts
    formatted by hub_v2/team_stats_parts), every season the logs allow, after
    the League tab (its History gets the season records as one more Records
    group, "Team seasons"). Soft on its own, like the manager cards: a
    failure is v2["tstats"]["error"] (the Stats tab says it couldn't update;
    data.soft_notes names it for the run row) and the rest of the hub goes on.
    v2["tstats"]: {"seasons": newest first, "current", "parts" (side file:
    SIDE_KEYS), "error", "seconds"}."""
    import time as _time
    from .. import team_stats as ts
    from . import team_stats_parts as tp
    v2 = payload["v2"]
    t0 = _time.perf_counter()
    try:
        prows = ((v2.get("players") or {}).get("rows")) or []
        try:
            roster = tp.roster_today(prows, list(v2["team_order"])) if prows else \
                {"error": "the Players rows weren't built on this run"}
        except Exception as e:                   # noqa: BLE001 -- the two rows say why
            roster = {"error": f"{type(e).__name__}: {e}".splitlines()[0][:200]}
        all_stats = ts.all_seasons(base, data=ctx["data"])
        parts = tp.build(all_stats, tp.title_odds(base), roster)
        seasons = sorted(all_stats, reverse=True)
        cur = next((s for s in seasons if all_stats[s]["current"]), seasons[0])
        v2["tstats"] = {"seasons": seasons, "current": cur, "parts": tp.to_payload(parts), "error": None,
                        "seconds": round(_time.perf_counter() - t0, 1)}
        h = v2.get("league_history")
        if h is not None and isinstance(h.get("records"), dict):
            tp.add_history_group(h["records"], parts["records"])
    except Exception as e:                       # noqa: BLE001 -- Team > Stats fails softly
        err = f"{type(e).__name__}: {e}".splitlines()[0][:400]
        v2["tstats"] = {"seasons": [], "current": None, "parts": {"teams": {}, "all": {}}, "error": err,
                        "seconds": round(_time.perf_counter() - t0, 1)}
        echo(f"TEAM STATS FAILED (the Stats tab says so; the hub goes on): {err}")
    return v2


def front_soft(base, payload: dict, ctx: dict, echo=print) -> dict:
    """FO1: Teams > Front office (hub_v2/front_office: gather, then compose),
    after Team > Stats and the box score, whose payload keys it reads; before
    the side file takes them. Soft on its own, like Team > Stats: a failure
    is v2["front"]["error"] (the segment says it couldn't update;
    soft_notes names it for the run row) and the rest of the hub goes on.
    v2["front"]: {"order", "season", "week", "teams" (side file: SIDE_KEYS),
    "error", "seconds"}."""
    import time as _time
    from . import front_office as fo
    v2 = payload["v2"]
    t0 = _time.perf_counter()
    try:
        out = fo.compose(fo.gather(base, payload, ctx))
        out["error"] = None
    except Exception as e:                       # noqa: BLE001 -- the Front office fails softly
        err = f"{type(e).__name__}: {e}".splitlines()[0][:400]
        out = {"order": [], "teams": {}, "error": err}
        echo(f"FRONT OFFICE FAILED (the segment says so; the hub goes on): {err}")
    out["seconds"] = round(_time.perf_counter() - t0, 1)
    v2["front"] = out
    return v2


PLAYERS_SCHEMA = 1

# 5a (4C5_DECISIONS 13, and the headroom under test_hub_polish3's 400 KB cap):
# the payload keys that ride in the side file too, put back in memory by
# attach_players for the page's builder. Each one grows through the season:
# the awards' races (about 1 KB a week), the title-odds chart (one point per
# pricing run) and Market's moves (one row per move). (v2 sub-block, key).
SIDE_KEYS = (("league", "awards"), ("league", "chart"), ("league", "races"), ("market", "moves"),
             ("sched", "teams"),                 # 5d2: Team > Schedule's per-team weeks (~30 KB a team)
             ("market", "ranges"),               # 5d2: Market's range tables (~50 KB)
             ("league", "managers"),             # MC2: the manager cards (~25 KB a manager)
             ("league", "money"),                # MV1: League > Money (~10 KB)
             ("tstats", "parts"),                # TS2: Team > Stats, every season (~0.8 MB)
             ("box", "views"),                   # BX1: every matchup's box score, every view
             ("box", "past"),                    # BX1: the week picker's earlier weeks (charts, lines)
             ("box", "future"),                  # BX2: the week picker's upcoming weeks (their matchups)
             ("market", "advice"),               # AR1: each team's Advice page (the grid, every move's grid)
             # S4 (12-01, the payload back under its headroom guard): three keys
             # whose screens are lazy (publish.LAZY_SCREENS), no reader but the
             # page's builder (after attach_players); store_v2 keeps the Summary
             # views by kind, so last week's cards may ride here
             ("last", "cards"),                  # last week's matchup pages (~16 KB; a 14-day week ~2x)
             ("next_week", "cards"),             # next week's matchup previews (~2.5 KB)
             ("roster_cols", "cols"),            # the team pages' roster columns (~4 KB)
             ("front", "teams"),                 # FO1: Teams > Front office, every team (~10 KB)
             # HUB-B (12-09, HB1's proposal): Value to you, every listed free agent for every
             # manager (~32 KB at Market's 50 rows a range). Read inside the build (Market's
             # ranges, the Players groups) before players_file cuts it, and after
             # attach_players (the page's builder, gm_pack.load_hub)
             ("fa_value", "values"),
             # VTY2 (12-26): every player's value to every manager by range (~400 KB); read inside the build
             # (roster, market) before players_file cuts it, and after attach_players (the card's view, gm_pack)
             ("worth", "values"), ("worth", "owner"))
# HB1 (12-07, the payload back under its headroom guard again): v2's own
# top-level keys that ride in the side file too, under their bare name. The
# same rule as SIDE_KEYS: no reader but the page's builder after
# attach_players (store_v2 keeps the Summary views by kind, S4).
#   matchups: this week's matchup cards' charts and grids. The win-chance
#   chart gains a point a pricing run (~7 a day), so it grows through the week:
#   37.6 KB on day 8 of the 14-day week 7.
SIDE_V2_KEYS = ("matchups",)
# 5b: each team's roster Detailed columns (v2.teams[m].roster.detail, ~9 KB a
# team) ride in the side file too, under this name
DETAIL_KEY = "teams.roster.detail"

# 5b (5a decision 4): under hub.version "v2" the STORED payload keeps only
# what the published page and the next run read. Measured (5b): the v2
# publish is byte-identical without these, and hub_cards.shown_names (the next
# night's free-agent lines) and headshots.missing never read them. Everything
# else stays: the v2 page reads rosters, moves, cards, matchups, the header,
# free_agents/stash/trade_block (the cards); shown_names reads advice too.
V2_UNREAD = (("power", "chart"), ("power", "chart_title"), ("grid",), ("advice_empty",))


def store_v2(payload: dict) -> dict:
    """The payload as STORED under hub.version "v2" (output/hub_state.json):
    the current page's keys no v2 reader reads (V2_UNREAD) dropped, and
    matchup_views cut to the views v2 reads (each matchup's Summary, this
    week's and last week's: v2.matchups[].views.sum, v2.last.cards[].views.sum). Marked payload["v2_store"] (what was dropped),
    so the current page's builder refuses it (a rollback rebuilds the
    payload first: python scripts/build_hub_state.py). In place; returns
    {name: bytes dropped}. S4: last week's cards ride in the side file
    (SIDE_KEYS), so the Summary views are kept by their kind too (kind
    "summary": exactly the views those ids name, the only ones v2 reads).
    HB1: so do this week's (v2.matchups, SIDE_V2_KEYS): by kind as well."""
    if payload.get("v2") is None:
        return {}
    dropped = {}
    for path in V2_UNREAD:
        node = payload
        for k in path[:-1]:
            node = node.get(k) if isinstance(node, dict) else None
        if isinstance(node, dict) and path[-1] in node:
            dropped[".".join(path)] = len(json.dumps(node.pop(path[-1])))
    keep = {mv["views"]["sum"] for mv in payload["v2"].get("matchups") or []}
    keep |= {c["views"]["sum"] for c in ((payload["v2"].get("last") or {}).get("cards") or [])}
    views = payload.get("matchup_views")
    if isinstance(views, list):
        keep |= {v.get("id") for v in views if v.get("kind") == "summary"}    # S4: last week's cards: side file
        out = [v for v in views if v.get("id") in keep]
        if len(out) != len(views):
            dropped["matchup_views (all but the Summary views v2 reads)"] = \
                len(json.dumps(views)) - len(json.dumps(out))
            payload["matchup_views"] = out
    payload["v2_store"] = {"dropped": sorted(dropped),
                           "note": "stored under hub.version v2: the current page's own keys are left out; "
                                   "the current page needs a rebuilt payload (python scripts/build_hub_state.py)"}
    return dropped


def players_file(payload: dict) -> dict:
    """Take v2.players OUT of the payload (4c1 decision 8: the payload's size)
    and return it as its own file's object, stamped with the payload's
    generated_at and engine key so a stale file is never shown with a newer
    payload. The payload keeps a pointer: v2["players_file"]. 4c4: League's
    History rides along; 5a: so do SIDE_KEYS (v2["players_file"]["moved"]
    names them)."""
    v2 = payload["v2"]
    block = v2.pop("players")
    v2["players_file"] = {"rows": len(block["rows"]), "generated_at": payload["generated_at"]}
    obj = {"schema": PLAYERS_SCHEMA, "generated_at": payload["generated_at"],
           "engine": (payload.get("engine") or {}).get("key"), "players": block}
    if "league_history" in v2:                 # 4c4: League's History rides in the same side file
        obj["league_history"] = v2.pop("league_history")
        v2["players_file"]["league_history"] = True
    moved = {}
    for blk, key in SIDE_KEYS:
        if isinstance(v2.get(blk), dict) and key in v2[blk]:
            moved[f"{blk}.{key}"] = v2[blk].pop(key)
    for key in SIDE_V2_KEYS:                   # HB1: v2's own top-level keys, by their bare name
        if key in v2:
            moved[key] = v2.pop(key)
    det = {m: t["roster"].pop("detail") for m, t in (v2.get("teams") or {}).items()
           if isinstance(t.get("roster"), dict) and "detail" in t["roster"]}
    if det:                                    # 5b: the roster's Detailed columns
        moved[DETAIL_KEY] = det
    if moved:
        obj["moved"] = moved
        v2["players_file"]["moved"] = sorted(moved)
    return obj


def attach_players(payload: dict, obj: Optional[dict]) -> dict:
    """The payload with v2.players put back from its file, in memory, for the
    page's builder. RAISES V2Error when the file is missing or was built for
    another payload."""
    v2 = payload.get("v2")
    if v2 is None or "players" in v2:
        return payload
    if obj is None:
        raise V2Error("the new hub's Players file (output/hub_players.json) is missing: rebuild the payload "
                      "with this engine (python scripts/build_hub_state.py)")
    if obj.get("schema") != PLAYERS_SCHEMA or obj.get("generated_at") != payload.get("generated_at") \
            or obj.get("engine") != (payload.get("engine") or {}).get("key"):
        raise V2Error(f"the Players file was built for {obj.get('generated_at')}, the payload is "
                      f"{payload.get('generated_at')}: rebuild both (python scripts/build_hub_state.py)")
    v2["players"] = obj["players"]
    if (v2.get("players_file") or {}).get("league_history"):
        if "league_history" not in obj:
            raise V2Error("the side file lacks League's History: rebuild both (python scripts/build_hub_state.py)")
        v2["league_history"] = obj["league_history"]
    for name in (v2.get("players_file") or {}).get("moved") or []:       # 5a: SIDE_KEYS
        if name not in (obj.get("moved") or {}):
            raise V2Error(f"the side file lacks {name}: rebuild both (python scripts/build_hub_state.py)")
        if name == DETAIL_KEY:                                             # 5b
            for m, d in obj["moved"][name].items():
                if m not in (v2.get("teams") or {}):
                    raise V2Error(f"the side file's roster Detailed columns name {m}, not a team of the payload")
                v2["teams"][m]["roster"]["detail"] = d
            continue
        if "." not in name:                                                # HB1: SIDE_V2_KEYS
            if name not in SIDE_V2_KEYS:
                raise V2Error(f"the payload names {name} in its side file, not a key that rides there: "
                              "rebuild both (python scripts/build_hub_state.py)")
            if name in v2:
                raise V2Error(f"the payload carries v2.{name} and names it in its side file: rebuild both "
                              "(python scripts/build_hub_state.py)")
            v2[name] = obj["moved"][name]
            continue
        blk, key = name.split(".", 1)
        if not isinstance(v2.get(blk), dict):
            raise V2Error(f"the payload has no v2.{blk} to put {name} back into")
        v2[blk][key] = obj["moved"][name]
    return payload


def timeline(paras: list, history: list, league_day: str = "") -> list:
    """R1: a matchup's Summary as the week's timeline, newest first: the
    Final paragraph (a finished week) or, while the week is live, ONLY the
    newest night's paragraph (Nick 12-19; before, each night's: the stored
    history, hub_matchups.night_history, with this build's own night on
    top of it: the same night once), then Monday's preview (the newsletter's
    paragraphs, last). Each item {"kind": "final" | "night" | "preview",
    "night" (ISO, or None), "legacy" (a night stored before R1: which night
    it described was never kept), "text" / "texts", "f" (the chips' numbers,
    hub_matchups.para_facts; None before R1), "line" (the newsletter's line)}.
    Text only as stored or built: nothing is written here."""
    from ..hub_matchups import night_key
    final, nights, preview = [], {}, None
    for p in history:
        nights[night_key(p, league_day)] = p
    for p in paras:
        head = str(p.get("head") or "")
        if head == "Final":
            final.append({"kind": "final", "night": p.get("night"), "legacy": False, "text": p["text"],
                          "f": p.get("f"), "line": None})
        elif p.get("night") or head.startswith("Tonight's update"):
            nights[night_key(p, league_day)] = p
        elif head.startswith("Monday's preview") or preview is None:
            preview = {"kind": "preview", "night": None, "legacy": False, "texts": [p["text"]], "f": None,
                       "line": p.get("line")}
        else:                                       # the preview's later paragraphs (head "")
            preview["texts"].append(p["text"])
    out = list(final)
    # Nick 12-19: not every night in order. A live week shows only its newest night's paragraph; a finished
    # week shows its Final (the published issue's matchup summary replaces it, MS1), never the nights.
    # Monday's preview stays last either way. The nights are still stored (night_history): only shown less.
    newest = sorted(nights, key=lambda k: (not k.startswith("legacy"), k), reverse=True)[:1]
    for k in ([] if final else newest):
        p = nights[k]
        out.append({"kind": "night", "night": p.get("night"), "legacy": not p.get("night"), "text": p["text"],
                    "f": p.get("f"), "line": None})
    if preview is not None:
        out.append(preview)
    return out


def _bets_strip(base, now, mus) -> dict:
    from .bets_view import strip_soft
    return strip_soft(base, now, mus)


def build(base, ctx: dict) -> dict:
    """payload["v2"] from hub_state.build's own locals (ctx). RAISES V2Error."""
    from .. import hub_charts as hc, winprob_history as wh, keepability_v3 as kv3
    from ..hub_state import build_grid_tab, build_matchups, ODDS_KEY
    from ..week_state import week_entry
    from ..league_clock import league_tz
    from ..simulator_cup_odds import cup_seeding_points

    base = Path(base)
    data, now, week = ctx["data"], ctx["now"], ctx["week"]
    today = now.date()
    managers = list(ctx["managers"])
    team_of = {m: ctx["team_of"].get(m, m) for m in managers}
    slots = team_slots(managers=managers)
    mono = monograms(team_of)
    power, rosters = ctx["power"], ctx["roster_blocks"]
    by_rank = {r["manager"]: r for r in power["rows"]}
    order = [r["manager"] for r in power["rows"]]
    wk_dates = {int(w): list(v) for w, v in ctx["wk_dates"].items()}
    av, next_av = ctx["av"], ctx["next_av"]
    tz = league_tz()

    # --- matchup cards: who's on which side this week
    cards = ctx["matchup_cards"]
    opp, win_of = {}, {}
    for c in cards:
        a, b = c["a"]["manager"], c["b"]["manager"]
        opp[a], opp[b] = b, a
    for ln in ctx["line"]["lines"]:                      # R4: the line's own chances, rounded once (rule A.1)
        win_of[ln["manager_a"]], win_of[ln["manager_b"]] = chance1(ln["win_prob_a"]), chance1(ln["win_prob_b"])

    # --- points for, vs the league average (the PF the power rows print)
    pf_pts = cup_seeding_points(data)
    for m in managers:
        if _int(pf_pts[m]) != by_rank[m]["pf"]:
            raise V2Error(f"PF for {m}: {_int(pf_pts[m])} here, {by_rank[m]['pf']} in the power rows")
    avg = sum(float(pf_pts[m]) for m in managers) / len(managers)
    pf_rank = {m: i + 1 for i, m in enumerate(sorted(managers, key=lambda x: (-float(pf_pts[x]), x)))}

    # --- adds: the budget week resets with the next fantasy week
    budget = int(ctx["budget"])
    nxt = wk_dates.get(week + 1)
    reset = f"resets {day_text(nxt[0])}" if nxt else "the season's last week"

    # --- the sparkline: the odds the power rows show (title odds: weeks 1-15)
    key = ODDS_KEY[power["kind"]]
    from .. import title_odds_run as _tor
    from .. import title_odds_history as _toh
    pts = odds_by_week(_toh.read(base), key, _tor.load_latest(base), _toh.week_end_days(base))
    spark, scale = sparks(pts, managers, power["label"])
    for m in managers:
        if f"{spark[m]['values'][-1]:.1f}%" != by_rank[m]["odds"]:          # the rows' own print, one decimal
            raise V2Error(f"the sparkline's latest point for {m} is {spark[m]['values'][-1]:.1f}%, "
                          f"the power rows say {by_rank[m]['odds']}")
    odds = power_odds(base, data, managers, power)       # R4: the odds and their change as the hub prints them

    # --- three weeks of days: the rest of this week, next week, the week after
    this_days, next_days = list(ctx["this_days"]), list(ctx["next_days"])
    third_days = list(wk_dates.get(week + 2) or [])
    sched_cols = []
    for w, days, sub in ((week, this_days, "rest"), (week + 1, next_days, ""), (week + 2, third_days, "")):
        if days:
            sched_cols.append({"label": f"Wk {w}", "sub": sub, "days": days, "w": w,
                               "long": len(wk_dates.get(w) or days) > 7})

    # --- the 3-week games grid: starts per team per week. The first two
    # columns are the current grid's tabs; the third is the same rule on the
    # week after next, rosters as they will stand with the pending moves
    grid_rows = {t["key"]: {r["manager"]: r for r in t["rows"]} for t in ctx["grid_tabs"]}
    cols3 = [("this", this_days), ("next", next_days)]
    third = None
    if third_days:
        def games_on(d):
            return sum(1 for ds in next_av.team_dates.values() if d in ds) // 2
        third = build_grid_tab(next_av, managers, third_days, ctx["light_max"],
                               {d: games_on(d) for d in third_days}, ctx["standins"])
        grid_rows["third"] = {r["manager"]: r for r in third["rows"]}
        cols3.append(("third", third_days))
    cols3 = [(k, ds) for k, ds in cols3 if ds]
    grid_cells = {m: [] for m in managers}
    for (k, ds), sc in zip(cols3, sched_cols):
        vals = {m: _lo(grid_rows[k][m]["starts"]) for m in managers}
        ranked = sorted(set(vals.values()), reverse=True)
        for m in managers:
            # darkest for the most starts that week; ranks, so a short week compares fairly
            gr = grid_rows[k][m]
            per_day = [f"{day_name(d, sc['long'])} {cell['starts']}{DAGGER if cell.get('nba') else ''}"
                       for d, cell in zip(ds, gr["cells"])]
            # 5b (5a decision 7): the old grid's Idle and its NBA-report mark
            outs = [c["nba_names"] for c in gr["cells"] if c.get("nba") and c.get("nba_names")]
            foot = f"{gr['starts']} starts \u00b7 {gr['idle']} idle"
            if outs:
                foot += f" \u00b7 {DAGGER} out tonight on the NBA's injury report: {', '.join(outs)}"
            tip = {"h": week_head(sc["w"], sc["sub"]), "b": " \u00b7 ".join(per_day), "f": foot}
            grid_cells[m].append({"n": gr["starts"] + (DAGGER if outs else ""),
                                  "b": 4 - min(3, ranked.index(vals[m])), "tip": tip})
    first_k = cols3[0][0] if cols3 else None
    grid3 = {"cols": [{"label": c["label"], "sub": c["sub"]} for c in sched_cols],
             "rows": [{"m": m, "cells": grid_cells[m], "idle": grid_rows[first_k][m]["idle"] if first_k else DASH}
                      for m in order],
             "idle_label": {"label": "Idle", "sub": sched_cols[0]["sub"] if sched_cols else ""},
             # HC1 M1: the rest is the Games grid's InfoTip ("grid3")
             "note": "Starts per week; darker = more than the other teams that week. Tap a cell for its days."}

    # --- teams
    teams = {}
    for m in managers:
        rb = rosters[m]
        players = rb["players"]
        rk = by_rank[m]
        # roster extras: games played, next week's games (5d2: the old per-week
        # Schedule grid is gone; Team > Schedule is hub_v2/schedule.py)
        extra = []
        nxt_col = next((c for c in sched_cols if c["w"] == week + 1), None)
        for i, p in enumerate(players):
            if p["in_il"] or nxt_col is None:
                nxt_n = None
            else:
                nxt_n, _tip = player_week_tip(av, p["name"], nxt_col["w"], nxt_col["sub"], nxt_col["days"],
                                              nxt_col["long"])
            extra.append({"gp": str(int(p["gp"])), "next": DASH if nxt_n is None else str(nxt_n)})
        nm = lambda i: players[i]["name"]
        ord_gp = sorted(range(len(players)), key=lambda i: (-int(players[i]["gp"]), nm(i)))
        ord_next = sorted(range(len(players)),
                          key=lambda i: (-(int(extra[i]["next"]) if extra[i]["next"] != DASH else -1), nm(i)))
        keep_order = rb["orders"]["keep"]
        k = kv3.line_for(ctx["keeper_watch"], m)
        keep_rank = [""] * len(players)
        for pos, i in enumerate(keep_order):
            keep_rank[i] = f"#{pos + 1}"
        keep_w = [p["keep"] if str(p["keep"]).endswith("%") else "0%" for p in players]
        injured = sum(1 for p in players if p["status"]["source"] != "healthy")
        used = len((ctx["adds"] or {}).get(m, []))
        left = max(0, budget - used)
        over = used - budget
        # moves: this team's rows of the season's feed, newest week first
        from .market import is_trade                  # a chat trade entry is a trade too (12-20)
        moves = []
        for w in reversed(ctx["moves"]["weeks"]):
            for j, it in enumerate(w["items"]):
                if it["who"] == m or (is_trade(it) and
                                      any(str(x["text"]).startswith(f"{m} ") for x in it["parts"])):
                    moves.append({"w": w["key"], "j": j})
        d = odds[m]["dir"]
        odds_ctx = (f"{odds[m]['delta']} pts since the last run" if d in ("up", "down") else
                    "No change since the last run" if d == "flat" else "Change appears from the second run")
        o = opp.get(m)
        teams[m] = {
            "slot": slots[m], "mono": mono[m], "team": team_of[m], "manager": m,
            "sub": f"{m} \u00b7 {rk['record']} \u00b7 Power #{rk['rank']} \u00b7 {rk['pf']} PF",
            "record": rk["record"], "odds": odds[m]["odds"], "odds_move": {"t": odds[m]["delta"], "dir": d},
            "injured": str(injured),
            "adds_left": str(left),
            "kpi": {
                "odds": {"label": power["label"], "value": odds[m]["odds"], "ctx": odds_ctx,
                         "dir": d if d in ("up", "down") else "flat"},
                "win": {"label": "This week", "value": win_of.get(m, DASH),
                        "ctx": f"to beat {o}" if o else "No matchup this week", "dir": ""},
                "pf": {"label": "Points for", "value": rk["pf"],
                       "ctx": f"{_ORD[pf_rank[m]]} of {len(managers)} \u00b7 {_signed_int(float(pf_pts[m]) - avg)} "
                              "vs league avg", "dir": ""},
                "adds": {"label": "Adds left", "value": str(left),
                         "ctx": (f"{over} over the {budget} \u00b7 {reset}" if over > 0 else
                                 f"of {budget} \u00b7 {reset}"), "dir": "down" if over > 0 else ""}},
            "spark": spark[m],
            "roster": {"extra": extra, "orders": {"gp": ord_gp, "next": ord_next},
                       "keepers": list(keep_order[:k]), "keep_line": str(k), "keep_rank": keep_rank,
                       "keep_w": keep_w},
            "moves": moves}

    # --- this week's matchups: the pages' data
    entry = week_entry(data, week)
    rows = wh.read(base, week)
    closing = None
    cp = base / "output" / f"closing_line_week{week}.json"
    if cp.is_file():
        closing = json.loads(cp.read_text(encoding="utf-8"))
    close_cards = build_matchups(closing)["cards"] if closing else []
    line = ctx["line"]
    views = {v["id"]: v for v in ctx["matchup_views"]}
    this_tab = grid_rows["this"]
    days_hdr = [{"dow": f"{d:%a}", "day": str(d.day)} for d in this_days]
    day_line_, final = day_line(line)                     # MC1: the card's "N of M days played" under the win bar
    # R1: the stored nights (output/night_paragraph.json's history): the Summary's timeline
    from .. import hub_matchups as _hm
    try:
        stored = _hm.read_night(base)
    except _hm.SummaryError as e:
        raise V2Error(str(e)) from None
    stored_day = str((stored or {}).get("league_day") or "")
    week_days = [str(d)[:10] for d in (wk_dates.get(week) or [])]
    mus, swing_this = [], []
    for i, (c, ln) in enumerate(zip(cards, line["lines"])):
        a, b = c["a"]["manager"], c["b"]["manager"]
        if (ln["manager_a"], ln["manager_b"]) != (a, b):
            raise V2Error(f"matchup {i}: the card is {a} vs {b}, the line {ln['manager_a']} vs {ln['manager_b']}")
        pa, pb = float(ln["win_prob_a"]), float(ln["win_prob_b"])
        fav = "a" if pa > pb else "b" if pb > pa else ""
        # the card's one-line note: the starts left (Nick, 12-22: the night's sentence repeated the
        # score above it); once the week is over, the last night's sentence
        sv = views.get(c["views"]["sum"])
        if sv is None:
            raise V2Error(f"matchup {a} vs {b}: no Summary view {c['views']['sum']}")
        night = [p for p in sv["paras"] if str(p.get("head") or "").startswith(("Tonight's update", "Final"))]
        if this_days:
            note, src = f"Starts left: {a} {this_tab[a]['starts']}, {b} {this_tab[b]['starts']}", "starts"
        elif night:
            note, src = first_sentence(night[0]["text"]), "night"
        else:
            note, src = "Every day of the week is banked.", "starts"
        # series: the same inputs the current charts draw
        has_daily = "daily_banked_a" in ln and "daily_expected_a" in ln
        if has_daily:
            banked = {a: dict(ln["daily_banked_a"]), b: dict(ln["daily_banked_b"])}
            expected = {a: dict(ln["daily_expected_a"]), b: dict(ln["daily_expected_b"])}
        else:
            from ..hub_matchups import week_flow
            fl = week_flow(data, week, date.fromisoformat(str(line["as_of"])[:10]))
            banked, expected = {m: fl["banked"][m] for m in (a, b)}, None
        try:
            wpts = hc.winprob_points(a, b, rows, closing, None)
        except hc.ChartError as e:
            raise V2Error(str(e)) from None
        win = win_series(entry, a, b, wpts, tz, team_of, mono)
        swing_this.append({"a": a, "b": b, "pts": _raw_pts(wpts)})        # 5e: Home's swings
        flow = flow_series(entry, a, b, banked, expected, team_of, mono)
        for m, s in ((a, "a"), (b, "b")):
            if _int(flow["series"][m]["banked"][-1]) != c[s]["now"]:
                raise V2Error(f"game flow for {m}: banked {_int(flow['series'][m]['banked'][-1])}, "
                              f"the card says {c[s]['now']}")
        # starts left by day
        srows = []
        for m in (a, b):
            r = this_tab[m]
            cells = []
            for d, x in zip(this_days, r["cells"]):
                st, maybe, nba = starters_on(av, m, d)
                foot = [f"{x['starts']} " + ("start" if str(x["starts"]) == "1" else "starts")]
                if maybe:
                    foot.append("if Q plays: " + ", ".join(maybe))
                if nba:
                    foot.append("out tonight: " + ", ".join(nba))
                idle = int(x.get("idle") or 0)
                if idle:
                    foot.append(f"{idle} more with a game, on the bench")
                cells.append({"n": x["starts"], "b": bucket(_lo(x["starts"]), DAY_EDGES),
                              **({"sub": f"+{idle}"} if idle else {}),
                              "tip": {"h": f"{day_text(d)} \u00b7 {m}",
                                      "b": ", ".join(st) or "Nobody starts", "f": " \u00b7 ".join(foot)}})
            srows.append({"m": m, "total": r["starts"], "cells": cells})
        # who's missing: either side's players who are not healthy, in roster order
        missing = []
        for m in (a, b):
            rb = rosters[m]
            for j in rb["orders"][rb["default_order"]]:
                p = rb["players"][j]
                if p["status"]["source"] == "healthy" and not p["in_il"]:
                    continue
                kinds = [t for t in p["tags"] if t["kind"] in ("out", "q", "il")]
                if not kinds:
                    continue
                k0 = kinds[0]["kind"]
                backs = [hub_words(t["text"]) for t in p["tags"] if t["kind"] == k0 and str(t["text"]).startswith("back ")]
                if k0 == "il":
                    chip = "IL" + (f" \u00b7 {backs[0]}" if backs else "")
                elif k0 == "q":
                    # TO1: an unconfirmed O keeps its own mark (hub_state.UNCONFIRMED_MARK)
                    chip = "O?" if kinds[0]["text"] == "O?" else "Q"
                else:
                    chip = "Out" + (" \u00b7 " + hub_words(kinds[0]["text"].split(", ", 1)[1])
                                    if ", " in kinds[0]["text"] else "")
                why = p["status"]["why"] or kinds[0]["text"]
                missing.append({"m": m, "i": j, "chip": {"text": chip, "kind": k0},
                                "sub": f"{m} \u00b7 {hub_words(why)}"})
        # the lines, and how they moved since Monday's closing line
        cl = None
        for cc in close_cards:
            if {cc["a"]["manager"], cc["b"]["manager"]} == {a, b}:
                cl = cc
        lines = {"rows": [], "note": ""}
        cl_ln = None
        if closing is not None:
            for x in closing["lines"]:
                if {x["manager_a"], x["manager_b"]} == {a, b}:
                    cl_ln = x
        for lab, key_ in (("Spread", "spread"), ("Total", "total"), ("Moneyline", "moneyline")):
            now_t = c[key_]
            if cl is None:
                ctx_t = "No closing line yet"
            elif key_ == "total":
                dlt = float(ln["over_under"]) - float(cl_ln["over_under"])
                ctx_t = (f"{UP if dlt > 0 else DOWN} {_int(abs(dlt))} since the close" if dlt else
                         "Unchanged since the close")
            else:
                was = cl[key_]
                if key_ == "moneyline" and cl["a"]["manager"] != a:
                    was = " / ".join(reversed(was.split(" / ")))
                ctx_t = "Unchanged since the close" if was == now_t else f"Was {was} at the close"
            lines["rows"].append({"label": lab, "value": now_t, "ctx": ctx_t, "close": cl[key_] if cl else DASH})
        if cl is not None:
            ca = chance1(cl_ln["win_prob_a"] if cl_ln["manager_a"] == a else cl_ln["win_prob_b"])
            lines["rows"].append({"label": "Win %", "value": chance1(pa),
                                  "ctx": f"{a} \u00b7 was {ca} at the close", "close": ca})
            lines["note"] = "The close is the official line."           # HC1 M14
        else:
            lines["note"] = "The close is the official line."           # HC1 M14
        # R1: the Summary's night-by-night chart: each day of the week, banked or projected
        # (the line's own daily numbers; the Starts left grid's starts under a night to come)
        left = {m: {str(d)[:10]: x["starts"] for d, x in zip(this_days, this_tab[m]["cells"])} for m in (a, b)}
        nights = []
        for iso in week_days:
            if iso in banked[a] or iso in banked[b]:
                nights.append({"iso": iso, "k": "b", "a": round(float(banked[a].get(iso, 0.0)), 2),
                               "b": round(float(banked[b].get(iso, 0.0)), 2)})
            else:
                ea = (expected or {}).get(a, {}).get(iso)
                eb = (expected or {}).get(b, {}).get(iso)
                nights.append({"iso": iso, "k": "p", "a": None if ea is None else round(float(ea), 2),
                               "b": None if eb is None else round(float(eb), 2),
                               "sa": left[a].get(iso, ""), "sb": left[b].get(iso, "")})
        tl = timeline_view(timeline(sv["paras"], _hm.night_history(stored, week, a, b), stored_day), a, b,
                           (this_tab[a]["starts"], this_tab[b]["starts"]) if this_days else None)
        mus.append({"id": f"w{week}-{i}", "a": a, "b": b, "fav": fav, "note": note, "note_src": src,
                    "nights": night_cells(nights, a, b), "timeline": tl,
                    "views": dict(c["views"]), "win": win, "flow": flow,
                    "starts": {"days": days_hdr, "rows": srows,
                               # HC1 M12 (the "+2" sentence is 12-01's, not in the approval: kept)
                               "note": "Darker = more starts. +2: two more with a game, on the bench. "
                                       "Tap a day for who starts."},
                    "missing": missing})
        mus[-1]["lines"] = lines
        # MC1: the card's small labels under the win bar, and its day line;
        # "vsp" (vs proj) is box_soft's (vsp_soft), after the box score
        mus[-1].update(day=day_line_, wlab=win_labels(c, ln, final), vsp=None)

    # --- last week's matchups, final, with how the closing line did (4c2)
    last = last_week(base, data, week, ctx.get("matchups_last"), team_of, mono, tz)
    if last is not None:                                 # R1: last week's Summary, its whole timeline
        for c in last["cards"]:
            sv = views.get(c["views"]["sum"])
            if sv is None:
                raise V2Error(f"last week's {c['a']} vs {c['b']}: no Summary view {c['views']['sum']}")
            c["timeline"] = timeline_view(timeline(sv["paras"], _hm.night_history(stored, last["week"], c["a"],
                                                                                    c["b"]), stored_day),
                                          c["a"], c["b"], None)

    # --- the issue bar
    cur = (ctx["newsletter"] or {}).get("current")
    issue = ({"text": f"Week {cur['week']} issue", "week": cur["week"], "file": cur["file"]} if cur else None)

    return {"schema": 1, "teams": teams, "team_order": order, "spark_scale": scale,
            "grid3": grid3,
            "sched_cols": [{"label": c["label"], "sub": c["sub"]} for c in sched_cols],
            "sched_note": ("Games he will play each week: not in an IL slot, not out under a tag or an "
                           "injury entry. Darker = more games (0\u20131, 2, 3, 4+)."),
            "matchups": mus, "issue": issue, "last": last, "line_text": ctx.get("line_text") or "",
            # BT1: the matchup cards' Bet links (soft: off or failed, the tiles stay plain)
            "bets": _bets_strip(base, now, mus),
            # 5e: the Win % series' raw points for Home's swings; home_soft pops it (never stored)
            "_swing": {"this": swing_this, "last": (last or {}).pop("_raw", None) if last else None}}


def day_line(line: dict) -> tuple:
    """(the matchup card's day line, final) from the live line's banked and
    remaining league days (hub_state.build_matchups' clock, the same count):
    "N of M days played" (Nick, 12-22); "Final" once every day is banked; "No game days this week"."""
    done = len(line.get("completed_dates") or [])
    left = len(line.get("remaining_dates") or [])
    if done + left == 0:
        return "No game days this week", False
    if left == 0:
        return "Final", True
    return f"{done} of {done + left} days played", False


def win_labels(c: dict, ln: dict, final: bool) -> dict:
    """MC1, R1 (rules A.1/A.2): the small labels under the card's win bar,
    {"a", "b"}: each manager's whole-percent win chance, "Dana 48%"; in a
    final week "Won" / "Lost" (or "Tied") on the banked scores."""
    if final:
        fa, fb = float(ln["banked_a"]), float(ln["banked_b"])
        if fa == fb:
            return {"a": "Tied", "b": "Tied"}
        return {"a": "Won", "b": "Lost"} if fa > fb else {"a": "Lost", "b": "Won"}
    return {"a": f"{c['a']['manager']} {chance1(ln['win_prob_a'])}",
            "b": f"{c['b']['manager']} {chance1(ln['win_prob_b'])}"}


def _raw_pts(wpts: list) -> list:
    """[(iso time, pa, pb)] of hub_charts.winprob_points' points (JSON-safe)."""
    return [(dt.isoformat(), float(pa), float(pb)) for dt, pa, pb, _lab in wpts]


# =============================================================================
# last week (4c2; 4b decision 11)
# =============================================================================

def cover(close_ln: dict, a: str, b: str, fa: float, fb: float) -> dict:
    """THE one rule for how a finished matchup did against its closing spread
    (line_verdict's, R1: the final card's Covered tile reads it too), on the
    PRINTED final scores (DEC1: one decimal, text.printed1). {"fav" (None: a pick'em), "dog", "spread" (the
    favourite's, negative), "win_fav", "margin" (the favourite's, or a's in a
    pick'em), "need", "covered": the manager who covered, "push" or "" (a
    pick'em that tied)}. The favourite covers when his margin beats the
    spread; exactly the spread is a push; short of it, the underdog covered."""
    sa, sb = (float(close_ln["spread_a"]), float(close_ln["spread_b"])) if close_ln["manager_a"] == a else \
        (float(close_ln["spread_b"]), float(close_ln["spread_a"]))
    wa = float(close_ln["win_prob_a"]) if close_ln["manager_a"] == a else float(close_ln["win_prob_b"])
    if sa == sb:
        return {"fav": None, "dog": None, "spread": 0.0, "win_fav": wa, "margin": fa - fb, "need": 0.0,
                "covered": "" if fa == fb else (a if fa > fb else b)}
    fav, spread, wf = (a, sa, wa) if sa < sb else (b, sb, 100.0 - wa)
    dog = b if fav == a else a
    margin = (fa - fb) if fav == a else (fb - fa)
    need = -spread
    covered = fav if margin > need else "push" if margin == need else dog
    return {"fav": fav, "dog": dog, "spread": spread, "win_fav": wf, "margin": margin, "need": need,
            "covered": covered}


def line_verdict(close_ln: dict, a: str, b: str, fa: float, fb: float) -> tuple:
    """(line text, verdict) for a matchup's closing line against its printed
    final scores: the spread's favourite and how it went (cover(), the rule)."""
    from ..hub_state import _signed
    from ..hub_charts import pts
    cv = cover(close_ln, a, b, fa, fb)
    if cv["fav"] is None:
        return "Pick'em at the close", ("Tied" if fa == fb else f"{a if fa > fb else b} won by {pts(abs(fa - fb))}")
    fav, dog, spread, wf, margin, need = cv["fav"], cv["dog"], cv["spread"], cv["win_fav"], cv["margin"], cv["need"]
    text = f"{fav} {_signed(spread)} \u00b7 {chance1(wf)} at the close"
    if margin > need:
        verdict = f"{fav} covered: won by {pts(margin)}"
    elif margin == need:
        verdict = f"Push: {fav} won by exactly {pts(margin)}"
    elif margin > 0:
        verdict = f"{fav} won by {pts(margin)}, short of the spread"
    elif margin == 0:
        verdict = "Tied: the favorite did not win"
    else:
        verdict = f"Upset: {dog} won by {pts(-margin)}"
    return text, verdict


def week_title(entry: dict) -> str:
    """"Week 5 · Nov 16–22" (the dates as hub_matchups' last-week title)."""
    w0 = date.fromisoformat(str(entry["start_date"])[:10])
    w1 = date.fromisoformat(str(entry["end_date"])[:10])
    return f"Week {int(entry['week'])} · {span_text(w0, w1)}"


NO_CLOSE = "No closing line that week."
NO_WIN_HISTORY = "No Win % chart that week (they start in Week 4)."     # HC1 M15


def final_lines(close2: Optional[dict], close_ln: Optional[dict], a: str, b: str, fa: float, fb: float) -> dict:
    """BX1: a finished matchup's Lines pane: the closing line it had (Spread,
    Total, Moneyline, Win % at the close) against the final, or "No closing
    line that week"."""
    from ..hub_state import build_matchups
    from ..hub_charts import pts
    if close2 is None or close_ln is None:
        return {"rows": [], "note": NO_CLOSE}
    cl = None
    for cc in build_matchups(close2)["cards"]:
        if {cc["a"]["manager"], cc["b"]["manager"]} == {a, b}:
            cl = cc
    if cl is None:
        raise V2Error(f"closing_line_week{close2.get('week')}.json has no card for {a} vs {b}")
    ml = cl["moneyline"] if cl["a"]["manager"] == a else " / ".join(reversed(cl["moneyline"].split(" / ")))
    ca = chance1(close_ln["win_prob_a"] if close_ln["manager_a"] == a else close_ln["win_prob_b"])
    _t, verdict = line_verdict(close_ln, a, b, printed1(fa), printed1(fb))       # DEC1: as printed
    rows = [{"label": "Spread", "value": cl["spread"], "ctx": verdict or "At the close", "close": cl["spread"]},
            {"label": "Total", "value": cl["total"], "ctx": f"Final total {pts(fa + fb)}", "close": cl["total"]},
            {"label": "Moneyline", "value": ml, "ctx": "At the close", "close": ml},
            {"label": "Win %", "value": ca, "ctx": f"{a} at the close", "close": ca}]
    return {"rows": rows, "note": "The close is the official line."}     # HC1 M14


def records_through(data, w: int, total: dict) -> dict:
    """{manager: "3-2"}: the regular-season records after week `w` (after its last week once that is past), by
    the league's one count (data_loader.results_from) on RECORDS' weekly scores. total: week w's own final
    points, for a week banked overnight that RECORDS doesn't have yet. E22: a finished week's card showed
    today's record."""
    from ..data_loader import results_from, regular_season_weeks_for, CURRENT_SEASON, Record
    last = min(int(w), int(regular_season_weeks_for(CURRENT_SEASON)))
    scores: dict = {}
    for m, es in (data.records.get("weekly_scores") or {}).items():
        for e in es if isinstance(es, list) else []:
            if e.get("week") is not None and int(e["week"]) <= last:
                scores.setdefault(int(e["week"]), {})[m] = float(e.get("score") or 0.0)
    if last == int(w):
        scores.setdefault(last, {m: float(v) for m, v in total.items()})
    pairs = {int(x["week"]): x.get("matchups") or [] for x in data.schedule["weeks"]}
    recs = results_from(scores, pairs, last)[0]
    return {m: str(recs.get(m, Record())) for m in total}


def final_cards(base, data, w: int, team_of: dict, mono: dict, tz) -> tuple:
    """(cards, raw, entry): week `w`'s matchups as they ended -- final
    scores, the result line, the closing line and its verdict ("No closing
    line that week" without one), the Lines pane (BX1), and each matchup's
    Win % (None, with win_note, in a week before the win-% history) and Game
    flow as at the end. The one builder of a finished week's cards: last
    week's (last_week, checked against the payload's last-week block) and
    every earlier week's (the week picker, BX1)."""
    from .. import hub_charts as hc, winprob_history as wh
    from ..hub_matchups import week_flow
    from ..week_state import week_entry
    from datetime import time as _time
    e2 = week_entry(data, w)
    end2 = date.fromisoformat(str(e2["end_date"])[:10])
    flow = week_flow(data, w, end2 + timedelta(days=1))
    rows2 = wh.read(base, w)
    cp = Path(base) / "output" / f"closing_line_week{w}.json"
    close2 = json.loads(cp.read_text(encoding="utf-8")) if cp.is_file() else None
    at = datetime.combine(end2 + timedelta(days=1), _time(0), tzinfo=tz)
    cards, raw = [], []
    recs = records_through(data, w, flow["total"])
    for i, mu in enumerate(e2.get("matchups", [])):
        a, b = mu["manager_a"], mu["manager_b"]
        fa_, fb_ = float(flow["total"][a]), float(flow["total"][b])
        fa, fb = printed1(fa_), printed1(fb_)                     # DEC1: the printed final scores
        close_ln = None
        if close2 is not None:
            for x in close2["lines"]:
                if {x["manager_a"], x["manager_b"]} == {a, b}:
                    close_ln = x
            if close_ln is None:
                raise V2Error(f"closing_line_week{w}.json has no line for {a} vs {b}")
        if close_ln is None:
            ltext, verdict = NO_CLOSE[:-1], ""
            close_r1 = {"close_win": None, "close_spread": "", "covered": ""}
        else:
            ltext, verdict = line_verdict(close_ln, a, b, fa, fb)
            cv = cover(close_ln, a, b, fa, fb)
            oa = close_ln["manager_a"] == a
            close_r1 = {"close_win": [float(close_ln["win_prob_a" if oa else "win_prob_b"]),
                                      float(close_ln["win_prob_b" if oa else "win_prob_a"])],
                        "close_spread": "", "covered": cv["covered"]}
        wpts = hc.winprob_points(a, b, rows2, close2, {"at": at, "a": fa_, "b": fb_})
        has_hist = bool(rows2) or close2 is not None
        win = win_series(e2, a, b, wpts, tz, team_of, mono) if has_hist else None
        raw.append({"a": a, "b": b, "pts": _raw_pts(wpts), "fa": fa_, "fb": fb_, "id": f"w{w}-{i}"})   # 5e
        fl = flow_series(e2, a, b, {a: flow["banked"][a], b: flow["banked"][b]}, None, team_of, mono)
        win_a = "100.0%" if fa > fb else "0.0%" if fa < fb else "50.0%"
        win_b = "100.0%" if fb > fa else "0.0%" if fb < fa else "50.0%"
        lead = a if fa_ > fb_ else b if fb_ > fa_ else None
        # the margin of the PRINTED scores (hub_matchups' last-week block's rule)
        result = (f"Final: {lead} by {hc.pts(abs(fa - fb))}" if lead else "Final: tied")
        lines_ = final_lines(close2, close_ln, a, b, fa_, fb_)
        if close_ln is not None:
            close_r1["close_spread"] = lines_["rows"][0]["value"]          # the Lines pane's own Spread
        # R1: the final card's Margin tile, the difference of the PRINTED scores (result's rule)
        margin = (f"{lead} +{hc.pts(abs(fa - fb))}" if lead else "Tied")
        days_ = [str(d)[:10] for d in sorted(set(flow["banked"][a]) | set(flow["banked"][b]))]
        cards.append({"id": f"w{w}-{i}", "a": a, "b": b, "score_a": hc.pts(fa_), "score_b": hc.pts(fb_),
                      "recs": [recs[a], recs[b]],                                      # E22
                      "result": result, "line": ltext, "verdict": verdict,
                      "win_a": win_a, "win_b": win_b, "won": "a" if fa > fb else "b" if fb > fa else "",
                      "win": win, "win_note": "" if has_hist else NO_WIN_HISTORY, "flow": fl,
                      "lines": lines_, "margin": margin, **close_r1,
                      "r1": final_r1(a, b, "a" if fa > fb else "b" if fb > fa else "", margin,
                                     close_r1["close_win"], close_r1["close_spread"], close_r1["covered"]),
                      # R1: the Summary's night-by-night chart, every night banked
                      "nights": night_cells([{"iso": d, "k": "b",
                                              "a": round(float(flow["banked"][a].get(d, 0.0)), 2),
                                              "b": round(float(flow["banked"][b].get(d, 0.0)), 2)} for d in days_],
                                            a, b)})
    return cards, raw, e2


def last_week(base, data, week: int, cur_last: Optional[dict], team_of: dict, mono: dict, tz) -> Optional[dict]:
    """Last week's matchups as they ended (final_cards), each checked against
    the current hub's last-week block (hub_matchups: the same final scores and
    result line, RAISES otherwise), with its Summary view. None in week 1."""
    lw = int(week) - 1
    if lw < 1:
        return None
    if cur_last is None:
        raise V2Error(f"week {week}: the payload has no last-week block to match")
    cards, raw, _e2 = final_cards(base, data, lw, team_of, mono, tz)
    if len(cards) != len(cur_last["cards"]):
        raise V2Error(f"week {lw}: {len(cards)} matchups, the payload's last-week block has {len(cur_last['cards'])}")
    for c, lc in zip(cards, cur_last["cards"]):
        a, b = c["a"], c["b"]
        if (lc["a"]["manager"], lc["b"]["manager"]) != (a, b) or c["score_a"] != lc["a"]["score"] \
                or c["score_b"] != lc["b"]["score"] or c["result"] != lc["result"]:
            raise V2Error(f"week {lw} {a} vs {b}: {c['score_a']}–{c['score_b']} ({c['result']}) here, "
                          f"{lc['a']['score']}–{lc['b']['score']} ({lc['result']}) in the payload's results")
        c["views"] = dict(lc["views"])
    return {"week": lw, "title": cur_last["title"], "cards": cards, "_raw": raw,
            "note": "How last week ended, and how Monday's closing line did."}     # HC1 M2


# =============================================================================
# BX1: the matchup box score and the week picker's earlier weeks
# =============================================================================

def box_soft(base, payload: dict, ctx: dict, echo=print) -> dict:
    """BX1: v2["box"] -- every matchup of the season so far, each view (the
    week and every banked night) formatted (hub_v2/box_parts, from
    modules/box_score: team_stats, blunders and player_actuals, the one
    definitions), and the week picker's weeks (this week, then each finished
    week newest first; weeks before last week with their final cards, built
    by final_cards as last week's are). After the cards are annotated (each
    name's card key). Soft on its own, like Team > Stats: a failure is
    v2["box"]["error"] (each Box score segment and the picker say so;
    soft_notes names it for the run row) and the rest of the hub goes on.
        {"error", "seconds", "week", "grade_rule", "dist" ({grade: count}
         over every week view's starters), "views" (side file: SIDE_KEYS)
         {matchup id: box_parts.matchup_parts}, "past" (side file) {week:
         {"title", "cards"}}, "weeks": [{"week", "label", "state"}]}"""
    import time as _time
    from .. import box_score as bxs
    from ..week_state import week_entry
    from . import box_parts as bp
    v2 = payload["v2"]
    t0 = _time.perf_counter()
    week = int(ctx["week"])
    try:
        data = ctx["data"]
        I = bxs.inputs(base, data)
        reg = (payload.get("cards") or {}).get("players") or {}
        key_of = {v["name"]: k for k, v in reg.items()}
        team_of = dict(ctx["team_of"])
        values = dict(zip(I.blob["cats"]["order"], I.blob["cats"]["values"]))
        today = ctx["today"].isoformat()
        this_ids = {(mu["a"], mu["b"]): mu["id"] for mu in v2.get("matchups") or []}
        views, weeks, this_raw, pills, untipped = {}, [], {}, {}, []
        for w in range(1, week + 1):
            e = week_entry(data, w)
            for i, x in enumerate(bxs.week_views(I, w)):
                mid = f"w{w}-{i}"
                if w == week:
                    if (x["a"], x["b"]) not in this_ids:
                        raise V2Error(f"week {w}: the schedule's {x['a']} vs {x['b']} is not one of this week's "
                                      "matchup pages")
                    mid = this_ids[(x["a"], x["b"])]
                    this_raw[mid] = x
                elif x["week"] is not None:              # HL1: a finished week's card has the pill too
                    pills[(w, x["a"], x["b"])] = week_pills(x)
                views[mid] = bp.matchup_parts(x, mid, team_of=team_of, card_of=key_of.get, values=values,
                                              today=today if w == week else None)
            weeks.append({"week": str(w), "label": week_title(e), "state": "this week" if w == week else "final"})
            if not I.week_proj(w)["tip"]:
                untipped.append(w)
        weeks.reverse()
        for c in ((v2.get("last") or {}).get("cards") or []):
            c["vsp"] = pills.get((week - 1, c["a"], c["b"]))
        mono = monograms(team_of)
        past = {}
        for w in range(1, week - 1):
            cards, _raw, e = final_cards(base, data, w, team_of, mono, ctx["tz"])
            for c in cards:
                c["vsp"] = pills.get((w, c["a"], c["b"]))
            past[str(w)] = {"title": week_title(e), "cards": cards}
        v2["box"] = {"error": None, "week": str(week), "grade_rule": bp.grade_rule(I.cfg, untipped),
                     "dist": bp.distribution({0: list(views.values())}), "views": views, "past": past,
                     "weeks": weeks, "seconds": round(_time.perf_counter() - t0, 1)}
    except Exception as e:                       # noqa: BLE001 -- the box score fails softly
        err = f"{type(e).__name__}: {e}".splitlines()[0][:400]
        v2["box"] = {"error": err, "week": str(week), "grade_rule": "", "dist": {}, "views": {}, "past": {},
                     "weeks": [], "seconds": round(_time.perf_counter() - t0, 1)}
        echo(f"BOX SCORE FAILED (each Box score says so; the hub goes on): {err}")
    summary_soft(base, payload, ctx, echo=echo)              # MS1: the finished weeks' Summary
    if v2["box"]["error"] is None:
        vsp_soft(base, v2, this_raw, ctx, echo=echo)
    if v2["box"]["error"] is None and ctx.get("src") is not None:
        preview_soft(v2["box"], ctx, I, key_of, echo=echo)
    return v2


def summary_soft(base, payload: dict, ctx: dict, echo=print) -> list:
    """MS1 (Nick 12-17): every finished week's Summary says what the published
    issue said of that matchup. Last week's cards (data.build's timeline) get
    the issue's paragraphs in the Final paragraph's place; an earlier week's
    (the week picker's) get a timeline of their own: the issue's paragraphs, or
    the Final paragraph when that week's issue isn't published, then Monday's
    preview. Soft, week by week: what can't be shown word for word leaves the
    Final paragraph, and v2["summary_notes"] says why (soft_notes)."""
    from .. import hub_matchups as hm
    from ..week_state import week_entry
    v2, notes = payload["v2"], []
    nl, team_of, data = payload.get("newsletter") or {}, dict(ctx["team_of"]), ctx["data"]
    last = v2.get("last") or {}
    weeks = ([(int(last["week"]), last["cards"], True)] if last.get("cards") else []) + \
        [(int(w), blk["cards"], False) for w, blk in ((v2.get("box") or {}).get("past") or {}).items()]
    for w, cards, is_last in weeks:
        try:
            e = week_entry(data, w)
            mus = e.get("matchups", [])
            try:
                s = hm.past_summary(base, nl, w, mus, team_of)
            except hm.SummaryError as x:
                s = None
                notes.append(f"Week {w}: {x}")
            notes += [f"Week {w}: {x}" for x in (s or {}).get("problems") or []]
            prev = None if is_last else hm.past_preview(base, nl, w, mus, team_of)
            flow = None
            for c in cards:
                a, b = c["a"], c["b"]
                parts = (s or {"by": {}})["by"].get((a, b))
                if is_last:
                    if parts is not None:
                        c["timeline"] = [issue_item(s, parts, it["chips"]) if it["kind"] == "final" else it
                                         for it in c["timeline"]]
                    continue
                paras = hm.preview_paras(prev, a, b) if prev["state"] != "waiting" else []
                if parts is None:
                    end = date.fromisoformat(str(e["end_date"])[:10])
                    flow = flow or hm.week_flow(data, w, end + timedelta(days=1))
                    cp = Path(base) / "output" / f"closing_line_week{w}.json"
                    close = json.loads(cp.read_text(encoding="utf-8")) if cp.is_file() else None
                    paras = [hm.final_para(a, b, flow, close, end, w, hm.framing_config())] + paras
                tl = timeline_view(timeline(paras, []), a, b, None)
                if parts is not None:
                    won = {"a": a, "b": b}.get(c["won"], "")      # the card's own margin, as the Final's chip prints it
                    tl.insert(0, issue_item(s, parts, [{"t": c["margin"], "m": won, "dir": ""}]))
                c["timeline"] = tl
        except Exception as x:                       # noqa: BLE001 -- the Summary fails softly
            notes.append(f"Week {w}: {type(x).__name__}: {x}".splitlines()[0][:300])
    v2["summary_notes"] = notes
    for n in notes:
        echo(f"MATCHUP SUMMARY (the Final paragraph stays): {n}")
    return notes


def week_pills(x: dict) -> Optional[dict]:
    """{"a", "b"}: vs proj's pill strings (modules/vs_proj, the one definition)
    for one matchup's week view (box_score.week_views' entry): the sums the Box
    score itself prints (box_score.view's "vsp"; HL1). None when the week has
    no first-tip projections on file (the Box score says which weeks)."""
    from .. import vs_proj as vp
    v = x["week"]
    return {s: vp.pill(v["teams"][x[s]]["vsp"], x[s]) for s in ("a", "b")} if v["proj_tip"] else None


def vsp_soft(base, v2: dict, raw: dict, ctx: dict, echo=print) -> None:
    """MC1: each of this week's matchups' "vsp" {"a", "b"} (week_pills) over
    the box score's own week view (raw: {matchup id: box_score.week_views'
    entry}). None for a matchup with no banked day yet (no pill before the week
    starts). Soft on its own: no PLAYERLIST from before the week's first tip
    (or any failure) leaves every pill out and v2["vsp_error"] names it
    (soft_notes). A starter with no first-tip projection is left out and named
    in the tap text (vs_proj.team's left_out)."""
    v2["vsp_error"] = None
    try:
        for mu in v2.get("matchups") or []:
            x = raw.get(mu["id"])
            if x is None:
                raise V2Error(f"matchup {mu['id']}: no box score view for this week")
            if x["week"] is None:
                mu["vsp"] = None
                continue
            mu["vsp"] = week_pills(x)
            if mu["vsp"] is None:
                raise V2Error(x["week"]["proj_why"])
    except Exception as e:                       # noqa: BLE001 -- the pill fails softly
        err = f"{type(e).__name__}: {e}".splitlines()[0][:400]
        v2["vsp_error"] = err
        for mu in v2.get("matchups") or []:
            mu["vsp"] = None
        echo(f"VS PROJ FAILED (the matchup cards go on without it): {err}")


def preview_soft(box: dict, ctx: dict, I, key_of: dict, echo=print) -> dict:
    """BX2: the day preview (hub_v2/preview_parts) -- each night of this week
    not banked yet (today's included) and every night of the next two weeks,
    one projected view per matchup per night, and those two weeks in the week
    picker ("upcoming"). Soft on its own, inside the box score: a failure is
    box["preview_error"] (future days stay dimmed, as before BX2; soft_notes
    names it) and BX1's box score goes on.
        box["views"][mid]   gains the previews (this week: preview_parts.attach;
                            a future week's matchup: preview_parts.future_parts)
        box["future"]       {week: {"title", "matchups": [{"id", "a", "b"}]}} (side file)
        box["weeks"]        the upcoming weeks first, newest first
        box["preview"]      {"nights", "seconds", "swing": "line" | "absent"}"""
    import time as _time
    from datetime import timedelta
    from .. import rest_patterns
    from ..week_state import week_entry
    from . import preview_parts as pp
    t0 = _time.perf_counter()
    box["preview_error"] = None
    try:
        data, week, today = ctx["data"], int(ctx["week"]), ctx["today"]
        src = ctx["src"]
        team_of = dict(ctx["team_of"])
        from ..data_loader import _LEAGUE_CONFIG as lc
        rest_cfg = (lc.get("absence_rest_entry") or {}).get("flag")
        if not isinstance(rest_cfg, dict):
            raise V2Error("config absence_rest_entry.flag is missing: the preview's rest risk needs it")
        entries = [str(e.get("player_name")) for e in ((data.injury_overrides or {}).get("rest") or [])]
        scan = rest_patterns.scan(data, I.blob, today - timedelta(days=1), entries, rest_cfg)
        prows = ((ctx.get("players") or {}).get("rows")) or []
        PI = pp.gather(src, today=today, team_of=team_of, card_of=key_of.get, nba_schedule=data.nba_schedule,
                       tz=ctx["tz"], hub_cfg=lc.get("hub") or {}, players_rows=prows, rest_scan=scan,
                       rest_cfg=rest_cfg, line=ctx.get("line"), mono=monograms(team_of))
        upcoming = []
        for w in (week + 1, week + 2):
            if w not in src.wk_dates:
                continue
            e = week_entry(data, w)
            mus = e.get("matchups") or []
            if mus:                              # a bracket week has no pairing yet: left out
                upcoming.append((w, week_title(e), [(mu["manager_a"], mu["manager_b"]) for mu in mus]))
        nights = pp.add_to_box(box, PI, week, upcoming)
        box["preview"] = {"nights": nights, "seconds": round(_time.perf_counter() - t0, 1),
                          "swing": "line" if any("swing" in ln for ln in (ctx.get("line") or {}).get("lines") or [])
                          else "absent"}
    except Exception as e:                       # noqa: BLE001 -- the preview fails softly
        err = f"{type(e).__name__}: {e}".splitlines()[0][:400]
        box["preview_error"] = err
        box["future"] = {}
        box["preview"] = {"nights": 0, "seconds": round(_time.perf_counter() - t0, 1), "swing": "absent"}
        for mp in box["views"].values():         # undo a half-attached week: future days dimmed again
            for c in mp.get("chips") or []:
                if c.pop("fut", None):
                    c.pop("now", None)
                    c["aria"] = c["aria"].replace(" \u00b7 projected", " \u00b7 not banked yet")
                    mp["views"].pop(c["key"], None)
        for mid in [k for k, mp in box["views"].items() if mp.get("future")]:
            box["views"].pop(mid)
        box["weeks"] = [x for x in box["weeks"] if x.get("state") != "upcoming"]
        echo(f"DAY PREVIEW FAILED (future days stay dimmed; the box score goes on): {err}")
    return box
