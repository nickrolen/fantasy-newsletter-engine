"""
hub_v2/card.py -- ENGINE SIDE of the new player card (4c1; the brief's s.6,
round 2's hybrid; claude/HANDOFF_4C1_PLAYERS_2026-11-18.md s.3).

ONE CARD BUILDER STAYS THE RULE. The new card shows the SAME data the current
card does -- hub_cards.build's card for the player (player_card_builder,
from the same run's data) -- plus the ratings (payload v2 players, from
modules/ratings), in the new design. Nothing here re-derives a figure the
card builder made: it formats the card's numbers into strings, checks the
ones the Players row also shows are equal (FPPG, GP, age), and lays out the
charts. The old card's archetype (player_card_builder.classify_archetype,
card["archetype"]) is NEVER read: only the ratings' archetype appears, and
only when enabled (or in a --archetype-preview build, marked).

    view(card, row, ctx) -> {"key", "hero", "season", "sched", "career",
                             "keeper", "history"}: strings, plus percentage
                             strings for the bars (the engine scales them)
PC1 (12-02): the hero band's team slot, the Schedule tab (sched_view, from
v2.players.card_sched: modules/hub_v2/pcard.schedule), the Keeper tab's
number (R4, rule A.13: a tile, no ring), the team's keeper race and keepers like him (pcard.race / pcard.likes, from
the payload's rosters and Players rows); the age curve is gone.
4a3: the Season tab's minutes line (MIN and MIN delta, the Players row's
strings).
PC2 (12-09, claude/HANDOFF_PC2_PLAYER_CARD_REWORK_2026-12-09.md): the game
log replaces "Last 5 games" (every game of his team this season, 10 a page);
"Fantasy points by game" picks a season (this one, and each past season on
file); Career is the career calendar and the season table (the FPPG line
chart and the old cards are gone); Schedule lists every remaining week, a
tap opening its day grid. Their data and strings: modules/hub_v2/glog.py
(v2.players.card_log and card_weeks).

The page (page.card_html) prints it; the card's file is encrypted by its
content (publish.py), as hub_cards' are, and fetched on the tap.
"""

from __future__ import annotations

import math
import re
from datetime import date
from typing import Optional

from .players import tiles
from .text import day_text, hub_words, md_text, num1

MINUS = "\u2212"
DASH = "\u2014"
UP, DOWN = "\u25b2", "\u25bc"
# the line charts' frame (viewBox units; the design's 356-wide phone chart)
W, H = 356, 160
X0, X1, Y0, Y1 = 36, 300, 12, 128
NDASH = "\u2013"
# 4c2 (4c1 decision 9): past this many games the game-by-game BarChart becomes
# a line. At 40 a bar is about 5 px wide in the 356-px phone chart with the
# design's 4 px gaps, and its tap column about 9 px; past it the bars blur into
# a comb and a line reads better (about mid-December for an everyday player)
BAR_MAX_GAMES = 40


class CardError(RuntimeError):
    """A card input is missing or disagrees with the Players row; named."""


def _f(x: float) -> str:
    s = f"{x:.1f}"
    return s[:-2] if s.endswith(".0") else s


def _signed1(x: float) -> str:
    return f"+{x:.1f}" if x > 0 else (f"{MINUS}{abs(x):.1f}" if x < 0 else "0.0")


def _day(iso: str) -> str:
    return day_text(date.fromisoformat(str(iso)[:10]))          # R4 (rule A.10): "Mon Dec 14"


def _delta(d: float, unit: str) -> dict:
    if d > 0:
        return {"t": f"{UP} {abs(d):.1f} {unit}", "dir": "up"}
    if d < 0:
        return {"t": f"{DOWN} {abs(d):.1f} {unit}", "dir": "down"}
    return {"t": f"No change {unit}", "dir": ""}


def bars(games: list, fppg: Optional[float], cur_last10: list) -> dict:
    """The BarChart (fantasy points by game, this season): each bar's height
    as a share of the plot's top (the engine's scaling), its tap text, the
    average line's height, and the axis texts (first day, best game, last
    day). games: this season's {date, fp, injured}, in order."""
    opp = {g["date"]: g.get("opponent") or "" for g in cur_last10}
    if not games:
        return {"bars": [], "avg": None, "axis": [], "aria": "No games this season yet."}
    if len(games) > BAR_MAX_GAMES:
        return game_line(games, fppg, opp)
    top = max([g["fp"] for g in games] + [fppg or 0.0, 1.0])
    top = 10.0 * math.ceil(top / 10.0)
    out = []
    for g in games:
        o = opp.get(g["date"], "")
        when = _day(g["date"]) + (f" vs {o}" if o and not o.startswith("@") else f" at {o[1:]}" if o else "")
        if g["injured"]:
            out.append({"h": "0%", "inj": True, "label": f"{when}: injured, no game"})
            continue
        d = g["fp"] - (fppg or 0.0)
        tail = "" if fppg is None else f" ({_signed1(d)} vs his average)"
        out.append({"h": f"{100.0 * max(g['fp'], 0.0) / top:.1f}%", "inj": False,
                    "label": f"{when}: {g['fp']:.1f}{tail}"})
    played = [g for g in games if not g["injured"]]
    best = max(played, key=lambda g: (g["fp"], g["date"])) if played else None
    axis = [_day(games[0]["date"])]
    if best is not None:
        axis.append(f"Best {best['fp']:.1f} ({_day(best['date'])})")
    axis.append(_day(games[-1]["date"]))
    avg = None if fppg is None or fppg <= 0 else {"y": f"{100.0 * fppg / top:.1f}%", "t": f"avg {fppg:.1f}"}
    aria = (f"Fantasy points in each of his {len(played)} games this season"
            + (f", averaging {fppg:.1f}" if fppg is not None else "")
            + (f"; best {best['fp']:.1f}." if best else "."))
    return {"bars": out, "avg": avg, "axis": axis, "aria": aria}


def game_line(games: list, fppg: Optional[float], opp: dict) -> dict:
    """Past BAR_MAX_GAMES: fantasy points by game as a LineChart (the games he
    played, in order; a game he missed injured is left out, as no point), his
    average as the dashed reference line, a tap strip per game. The same
    "bars" dict shape, with "line" set and no bars."""
    played = [g for g in games if not g["injured"]]
    pts = []
    for g in played:
        o = opp.get(g["date"], "")
        when = _day(g["date"]) + (f" vs {o}" if o and not o.startswith("@") else f" at {o[1:]}" if o else "")
        tail = "" if fppg is None else f" ({_signed1(g['fp'] - fppg)} vs his average)"
        pts.append((_day(g["date"]), g["fp"], f"{when}: {g['fp']:.1f}{tail}"))
    best = max(played, key=lambda g: (g["fp"], g["date"])) if played else None
    aria = (f"Fantasy points in each of his {len(played)} games this season"
            + (f", averaging {fppg:.1f}" if fppg is not None else "")
            + (f"; best {best['fp']:.1f}." if best else "."))
    ch = line(pts, num1, aria, ref=None if fppg is None else (fppg, f"avg {fppg:.1f}"))
    axis = [_day(games[0]["date"])] + ([f"Best {best['fp']:.1f} ({_day(best['date'])})"] if best else []) \
        + [_day(games[-1]["date"])]
    return {"bars": [], "line": ch, "avg": None, "axis": axis, "aria": aria}


def line(points: list, ylab, aria: str, mark: Optional[int] = None, ref: Optional[tuple] = None) -> dict:
    """A small LineChart: points [(x label, value, tap text)], 0 to the next
    10 above the top, three y labels, a tap strip per point. mark: the index
    to draw as the end dot (default: the last). ref: (value, label) drawn as
    a dashed reference line with its label (the game line's average)."""
    if not points:
        return {"vb": f"0 0 {W} {H}", "aria": aria, "points": "", "grid": [], "labels": [], "hits": [],
                "dot": None, "empty": "No seasons yet."}
    vals = [v for _x, v, _t in points]
    lo = min(0.0, 10.0 * math.floor(min(vals) / 10.0))
    hi = 10.0 * math.ceil(max(vals + [lo + 1.0]) / 10.0)
    if hi <= lo:
        hi = lo + 10.0
    n = len(points)

    def X(i):
        return X0 + (X1 - X0) * (i / (n - 1) if n > 1 else 0.5)

    def Y(v):
        return Y1 - (Y1 - Y0) * (v - lo) / (hi - lo)
    xs = [X(i) for i in range(n)]
    ys = [Y(v) for v in vals]
    mid = (lo + hi) / 2
    grid = [{"cls": "lh-c-grid", "x1": _f(X0), "y1": _f(Y(hi)), "x2": _f(X1), "y2": _f(Y(hi))},
            {"cls": "lh-c-grid", "x1": _f(X0), "y1": _f(Y(mid)), "x2": _f(X1), "y2": _f(Y(mid))},
            {"cls": "lh-c-base", "x1": _f(X0), "y1": _f(Y(lo)), "x2": _f(X1), "y2": _f(Y(lo))}]
    labels = [{"x": _f(X0 - 4), "y": _f(Y(v) + 3), "t": ylab(v), "anchor": "end"} for v in (lo, mid, hi)]
    if ref is not None:
        grid.append({"cls": "lh-c-ref", "x1": _f(X0), "y1": _f(Y(ref[0])), "x2": _f(X1), "y2": _f(Y(ref[0]))})
        labels.append({"x": _f(X1 + 4), "y": _f(Y(ref[0]) + 3), "t": ref[1], "anchor": "start"})
    labels += [{"x": _f(xs[0]), "y": _f(Y1 + 16), "t": points[0][0], "anchor": "start" if n > 1 else "middle"}]
    if n > 1:
        labels.append({"x": _f(xs[-1]), "y": _f(Y1 + 16), "t": points[-1][0], "anchor": "end"})
    hits = []
    for i in range(n):
        a = X0 if i == 0 else (xs[i - 1] + xs[i]) / 2
        b = X1 if i == n - 1 else (xs[i] + xs[i + 1]) / 2
        hits.append({"x": _f(a), "y": _f(Y0 - 6), "w": _f(max(b - a, 1.0)), "h": _f(Y1 - Y0 + 12),
                     "cx": _f(xs[i]), "cy": _f(ys[i]), "head": points[i][0], "body": points[i][2],
                     "label": f"{points[i][0]}: {points[i][2]}"})
    k = n - 1 if mark is None else mark
    return {"vb": f"0 0 {W} {H}", "aria": aria, "points": " ".join(f"{_f(x)},{_f(y)}" for x, y in zip(xs, ys)),
            "grid": grid, "labels": labels, "hits": hits, "dot": {"cx": _f(xs[k]), "cy": _f(ys[k])}, "empty": ""}


def _dl(iso: str) -> str:
    d = date.fromisoformat(str(iso)[:10])
    return f"{d:%a} {d.day}"


_WEEK_OF = re.compile(r"([A-Z][a-z]{2}) (\d{1,2}) - ([A-Z][a-z]{2}) (\d{1,2})")


def _date_y(when: str) -> str:
    """A past trade's date, with its year: "Jan 27, 2024". Two old trades are known only to
    their week, as the record gives it ("Feb 2 - Feb 8", no year: the row names the season):
    "Feb 2\u20138". Any other shape raises."""
    wk = _WEEK_OF.fullmatch(str(when))
    if wk:
        a, b, c, d = wk.groups()
        return f"{a} {int(b)}\u2013" + (str(int(d)) if a == c else f"{c} {int(d)}")
    d = date.fromisoformat(str(when))
    return f"{md_text(d)}, {d.year}"


def _starts(n: int) -> str:
    return f"{n} start" + ("" if n == 1 else "s")


SCHED_ERR = "How he'd fit couldn't update on this run."      # PC2: the weeks still list (glog.WEEKS_ERR if not)


def sched_view(sc: Optional[dict], key: str, managers: list) -> dict:
    """The Schedule tab's strings: his games over the card's three fantasy
    weeks and, per manager (index i in the team order), each day's fit class
    "f<i><letter>" (pcard's letters; the page shows the viewer's). Each
    week's head: "N games" (from today on) and, per manager, "+M starts for
    you" (Advice's starts rule, pcard) or "M starts" for his own team."""
    if not sc or sc.get("error") or key not in (sc.get("cards") or {}):
        return {"error": SCHED_ERR, "weeks": [], "fit_for": {}}
    c = sc["cards"][key]
    today = sc["today"]
    join = sc.get("join")
    letters = {m: c["fit"][m]["c"] for m in managers}
    weeks, j = [], 0
    for wi, wk in enumerate(c["weeks"]):
        cells, games, idx = [], 0, []
        for iso, opp, b2b in wk["days"]:
            past = iso < today
            fit = [letters[m][j] for m in managers]
            cls = " ".join(f"f{i}{x}" for i, x in enumerate(fit) if x not in ("-", "p"))
            cells.append({"day": _dl(iso), "opp": opp, "b2b": bool(b2b and opp), "past": past, "cls": cls,
                          "iso": iso})
            if opp and not past:
                games += 1
                idx.append(j)
            j += 1
        rest = wk["days"][0][0] < today
        plus = {}
        for m in managers:
            f = c["fit"][m]
            mm = int(f["m"][wi])
            ls = [letters[m][x] for x in idx]
            if f["own"]:
                plus[m] = _starts(mm)
            elif not ls:
                plus[m] = ""
            elif "n" in ls:
                plus[m] = ""
            elif all(x == "j" for x in ls) and join:
                plus[m] = f"joins {_day(join)}"
            else:
                plus[m] = f"+{_starts(mm)} for you"
        weeks.append({"label": f"Wk {wk['w']}" + (" \u00b7 rest" if rest else ""), "w": int(wk["w"]),
                      "games": f"{games} game" + ("" if games == 1 else "s"), "plus": plus, "cells": cells})
    return {"error": "", "weeks": weeks, "fit_for": {m: f"{_own(m)} team" for m in managers}}


def _own(m: str) -> str:
    return f"{m}'" if m.endswith("s") else f"{m}'s"


HOW = {"kept": ("Kept this season", "Players kept before tend to be kept again."),
       "drafted": ("Drafted this season", "The usual case, so it doesn't move him."),
       "added": ("Added during the season", "Neither kept nor drafted: those are kept less often.")}


def _tenths(parts: list, total: float) -> list:
    """parts (percent), each printed to one decimal so that what's printed adds up to total as printed: the
    largest leftovers round up."""
    import math
    x = [round(10 * p, 6) for p in parts]
    lo = [math.floor(v) for v in x]
    left = round(10 * total) - sum(lo)
    if not 0 <= left <= len(x):
        raise ValueError(f"why: the parts add up to {sum(parts):.3f}%, not his {total:.1f}%")
    for i in sorted(range(len(x)), key=lambda i: lo[i] - x[i])[:left]:
        lo[i] += 1
    return [v / 10 for v in lo]


def why_view(ki: dict, keep: str, rc: Optional[dict], key: str, name: str, m: str) -> Optional[dict]:
    """KC1: what goes into his keep chance, in words (keepability_v3.why_table): a typical player's chance, then
    what each thing about him adds, down to his chance as printed. None for a payload from before it."""
    from .text import num1, share1, signed1
    from .players import ordinal
    why, sk = ki.get("why"), ki.get("skill")
    if not why or not sk or why[0]["key"] != "start":
        return None
    rows = []
    shown = _tenths([100 * w["effect"] for w in why], float(keep.rstrip("%")))
    for w, sh in zip(why[1:], shown[1:]):
        k, v, t = w["key"], w["value"], w["typical"]
        if k == "skill":
            lab, sub = "Scoring level", f"{num1(v)} FPPG. Typical rostered player: {num1(t)}."
        elif k == "age":
            lab, sub = "Age", f"{v}. Typical: {t:g}. Managers here keep youth."
        elif k == "status":
            lab, sub = HOW[v]
        else:
            lab, sub = "Games played", f"{share1(100 * v)} of his team's games while rostered. Typical: {share1(100 * t)}."
        e = signed1(sh)
        rows.append({"label": lab, "sub": sub, "effect": e, "dir": "up" if e[0] == "+" else "down" if e != "0.0" else "flat"})
    now = f"{num1(sk['fppg'])} in {sk['games']} game{'' if sk['games'] == 1 else 's'} this season" if sk["games"] else ""
    if sk["seasons"]:
        past = ", ".join(f"{num1(f)} FPPG in {g} games ({s})" for s, g, f in sk["seasons"])
        lev = f"Every NBA game counts: {past}" + (f", then {now}." if now else ". No games yet this season.")
    else:
        a = (f"what a No. {sk['pick']} pick usually gives" if sk["pick"] else "what an undrafted rookie usually gives")
        lev = (f"A rookie starts from {a} ({num1(sk['before'])})" if sk["rookie"] else
               f"No NBA season in the last three, so he starts from a typical player of his experience ({num1(sk['before'])})")
        lev += f", then {now}." if now else ". No games yet this season."
    if now:
        lev += f" This season carries {share1(100 * sk['share'])} of it."
    race = ""
    if rc:
        line, order = int(rc["line"]), rc["order"]
        me = next((r for r in order if r["card"] == key or r["name"] == name), None)
        i = None if me is None else line - 1 if me["rank"] > line else line
        if i is not None and i < len(order):
            o = order[i]
            race = (f"{_own(m)} {ordinal(line)} and last spot is {o['name']}'s now, at {o['keep']}." if me["rank"] > line
                    else f"The first player outside {_own(m)} {line} is {o['name']}, at {o['keep']}.")
    return {"title": f"Why {keep}", "start": share1(shown[0]), "total": keep, "rows": rows, "level": lev, "race": race}


def race_view(rc: dict, key: str, name: str, m: str) -> dict:
    """The team's keeper race (pcard.race): the first RACE_SHOW rows, his own
    row added after them when he is further down, the dashed line after the
    keeper line, the "+K more" note and the line under it."""
    from .pcard import RACE_SHOW, _pct_num
    from .players import ordinal
    line = int(rc["line"])
    order = rc["order"]
    me = next((r for r in order if r["card"] == key or r["name"] == name), None)
    shown = list(order[:RACE_SHOW])
    if me is not None and me["rank"] > RACE_SHOW:
        shown.append(me)
    rows = []
    for r in shown:
        rows.append({"rank": f"{r['rank']}.", "name": r["name"], "href": f"#/players/{r['card']}" if r["card"] else "",
                     "keep": r["keep"], "w": r["w"], "me": r is me, "cut": r["rank"] == line and line < len(order)})
    rest = [r for r in order if r not in shown]
    more = ""
    if rest:
        top = max((_pct_num(r["keep"]) or 0) for r in rest)
        more = f"+{len(rest)} more, {top}% or less"
    if me is None:
        text = ""
    elif me["rank"] < line:
        text = f"He's {ordinal(me['rank'])}: inside the {line}."
    elif me["rank"] == line:
        text = f"He's {ordinal(me['rank'])}: the last of the {line} spots."
    else:
        k = me["rank"] - line
        text = f"He's {ordinal(me['rank'])}: {k} place{'s' if k != 1 else ''} outside the {line}."
    return {"title": f"{_own(m)} keeper race", "spots": f"{line} spots", "line": f"{line} keeper spots",
            "rows": rows, "more": more, "text": text}


def likes_view(lk: Optional[dict], age) -> Optional[dict]:
    if lk is None:
        return None
    band = f"age {lk['lo_age']} to {lk['hi_age']}, OVR {lk['lo_ovr']} to {lk['hi_ovr']}"
    rows = []
    for z in lk["rows"]:
        ros = z["kind"] == "rostered"
        rows.append({"name": z["name"], "href": f"#/players/{z['key']}", "team": z["m"] if ros else "Free agent",
                     "ovr": z["ovr"], "pot": z["pot"], "keep": z["keep"] if ros else NDASH, "me": z["key"] == lk["key"]})
    young = age is not None and float(age) < 26
    return {"band": band + (" (widened)" if lk["widened"] else ""), "rows": rows,
            "text": ("Young players near his level, and how likely their teams are to keep them." if young else
                     "Players near his age and level, and how likely their teams are to keep them.")}


def view(card: dict, row: dict, ctx: dict) -> dict:
    """The new card's strings for one player. card: hub_cards.build's card
    (every season's games: the preview's, or the published card with its
    history re-joined); row: his v2 Players row; ctx: {"season": the current
    season key, "team_size": {manager: n}, PC1's "sched", "managers",
    "race" and "rows": views() builds them}."""
    name = card["player_name"]
    if name != row["name"]:
        raise CardError(f"card {card.get('card')}: the card is {name}, the Players row {row['name']}")
    cs = card.get("current_season")
    fppg = None if cs is None else float(cs["fppg"])
    fppg_t = DASH if fppg is None else f"{fppg:.1f}"
    if fppg_t != row["fppg"]:
        raise CardError(f"{name}: the card's FPPG is {fppg_t}, the Players row's {row['fppg']} (one FPPG everywhere)")
    gp_t = "0" if cs is None else str(int(cs["gp"]))
    if cs is not None and gp_t != row["gp"]:
        raise CardError(f"{name}: the card's GP is {gp_t}, the Players row's {row['gp']}")
    age = card.get("age")
    age_t = DASH if age is None else str(age)
    if age_t != row["age"]:
        raise CardError(f"{name}: the card's age is {age_t}, the Players row's {row['age']}")
    rostered = row["kind"] == "rostered"

    # ---------------------------------------------------------------- hero
    bio = " \u00b7 ".join(x for x in (card.get("positions") or row["pos"] or "", card.get("nba_team") or "",
                                       f"Age {age_t}" if age is not None else "") if x)
    # "new": since MM-DD; "note" (IA1): the NBA report's call on his next game, the commissioner's call
    notes = [hub_words(c["text"]) for c in card.get("status") or [] if c.get("kind") in ("new", "note")]
    hero = {"name": name, "bio": bio, "ini": row["ini"], "chip": row["chip"], "m": row["m"],
            "slot": row["chip"].get("slot") or "",                  # PC1: the band's colour ("" grey)
            "chips": row["chips"], "healthy": row["healthy"], "notes": notes,
            "ovr": row["ovr"], "ovr_d": (row["ovr_d"] or {}).get("long", ""),
            "ovr_dir": (row["ovr_d"] or {}).get("dir", ""), "ring": (row["ring"] or {}).get("hero"),
            "pot": row["pot"], "pot_d": (row["pot_d"] or {}).get("long", ""),
            "pot_dir": (row["pot_d"] or {}).get("dir", ""),
            "dur": row.get("dur", DASH), "dur_d": (row.get("dur_d") or {}).get("long", ""),
            "prov": bool(row.get("prov")),
            "dur_dir": (row.get("dur_d") or {}).get("dir", ""),
            "ovr_note": row["ovr_note"], "arch": row.get("arch")}
    if row.get("mtag"):                          # HUB-B (4a5 s.8): the minutes chip; off, no key
        hero["mtag"] = dict(row["mtag"])

    # ---------------------------------------------------------------- season
    comps = card.get("season_comps") or {}
    if fppg is None:
        k_fppg = {"label": "FPPG", "value": DASH, "ctx": card.get("season_note") or "No games this season yet",
                  "dir": ""}
    elif comps.get("previous_fppg") is not None:
        d = _delta(fppg - float(comps["previous_fppg"]), f"vs last season ({float(comps['previous_fppg']):.1f})")
        k_fppg = {"label": "FPPG", "value": fppg_t, "ctx": d["t"], "dir": d["dir"]}
    else:
        k_fppg = {"label": "FPPG", "value": fppg_t, "ctx": "No earlier season in the league log", "dir": ""}
    k_gp = {"label": "Games", "value": gp_t,
            "ctx": f"of {row['team_gp']} team games" if row["team_gp"] != DASH else "No NBA team on record",
            "dir": ""}
    k_tot = {"label": "Total FP", "value": DASH if cs is None else num1(cs['total_fp']),
             "ctx": row["total_rank"] or "No games this season yet", "dir": ""}
    k_l14 = {"label": "Last 14", "value": row["l14"], "ctx": row.get("l14_ctx") or "No games in the last 14 days",
             "dir": row.get("l14_dir") or ""}
    from . import glog as G
    gl = ctx.get("glog") or {}
    gl_err = gl.get("error") or ("" if gl else G.LOG_ERR)
    cl = None if gl_err else (gl.get("cards") or {}).get(row["key"])
    seasons = list((cl or {}).get("seasons") or [])
    charts = [G.season_chart(s, row["fppg"] if s["s"] == ctx["season"] else None) for s in seasons]
    if not charts:                                   # no season on file (or the log failed): this season's bars
        games = [g for g in card.get("sparkline") or [] if g.get("season") == ctx["season"]]
        games.sort(key=lambda g: g["date"])
        bar = bars(games, fppg, card.get("last_10") or [])
    else:
        bar = None
    if row["min_k"] is None and row["min"] == DASH:
        minutes = ""                                   # no games: the tiles say so
    elif row["min_k"] is None:
        minutes = f"MIN {row['min']} \u00b7 MIN \u0394 {row['mind']}"
    else:
        minutes = f"MIN {row['min']} a game this season \u00b7 MIN \u0394 {row['mind']}"
    keep = {"text": card.get("keep_text") or ("Free agents have no keep chance." if not rostered else DASH)}
    season = {"kpis": [k_fppg, k_gp, k_tot, k_l14],
              "league": (card.get("league_season") or {}).get("text") or "",
              "grades": tiles(row["grades"]), "bars": bar, "keep": keep, "minutes": minutes,
              "charts": charts,                                         # PC2: one per season, oldest first
              "chart_default": (ctx["season"] if any(c["s"] == ctx["season"] for c in charts)
                                else (charts[-1]["s"] if charts else "")),
              "log": G.log_view(cl, gl.get("order") or [], gl_err)}   # PC2: replaces the last 5 games

    # ---------------------------------------------------------------- career
    # PC2: the career calendar (the same seasons as the chart's dropdown) and the season table
    if gl_err:
        career = {"cal": None, "table": [], "note": G.LOG_ERR}
    elif not seasons:
        career = {"cal": None, "table": [], "note": "No NBA seasons on file for him yet."}
    else:
        career = {"cal": G.calendar_view(seasons, cl.get("owners"),
                                         {ctx["season"]: row["fppg"]} if cs is not None else None),
                  "table": G.table_view(cl, card, ctx["season"], row["gp"] if cs is not None else None,
                                        row["fppg"] if cs is not None else None,
                                        row["min"] if row["min"] != DASH else None),
                  "note": ""}
        by = {t["s"]: t for t in career["table"]}
        for r in career["cal"]["rows"]:                   # CC1: the By season table's facts ride on the season's row
            r["t"] = by[r["s"]]
            tm = r["t"]["team"]                           # "TOT (MIN, PHX)": the row says the teams
            r["tm"] = tm[5:-1] if tm.startswith("TOT (") else tm

    # ---------------------------------------------------------------- keeper
    from .pcard import likes as _likes
    if rostered:
        kp = card.get("keep_k5_pct") or DASH
        keeper = {"keep": kp, "keep_ctx": card.get("keep_text") or "",
                  "rank": f"{row['keep_rank']} of {ctx['team_size'].get(row['m'], DASH)} on {_own(row['m'])} roster"
                  if row["keep_rank"] else DASH,
                  "pot": row["pot"], "pot_d": hero["pot_d"], "pot_dir": hero["pot_dir"]}
        rc = (ctx.get("race") or {}).get(row["m"])
        keeper["race"] = race_view(rc, row["key"], name, row["m"]) if rc else None
        keeper["why"] = why_view(card.get("keep_inputs") or {}, kp, rc, row["key"], name, row["m"])
    else:
        keeper = {"keep": DASH, "keep_ctx": "Free agents have no keep chance.", "rank": DASH,
                  "pot": DASH, "pot_d": "", "pot_dir": "", "race": None}
    keeper["likes"] = likes_view(_likes(ctx.get("rows") or [], row["key"]) if row["key"] else None, age)

    # ---------------------------------------------------------------- history
    own = []
    for t in card.get("ownership_timeline") or []:
        ev = ", ".join(f"{e['manager']} ({str(e.get('acquired_via') or '').replace('_', ' ')})".replace(" ()", "")
                       for e in t.get("events") or [])
        own.append({"season": t["season"], "text": ev or DASH})
    drafts = []
    for d in card.get("draft_history") or []:
        if d.get("pick_number") is None:          # H56: the season's pick order is punted
            bits = [f"{'Kept' if d.get('is_keeper') else 'Drafted'} by {d['manager']}"]
        else:
            bits = [f"Round {d['round']}, pick {d['pick_number']}" if d.get("round") else f"Pick {d['pick_number']}",
                    d["manager"]]
            if d.get("is_keeper"):
                bits.append("kept")
        if d.get("roi_label"):
            bits.append(f"{d['roi_label']} ({_signed1(float(d['roi']))} FPPG vs the slot)")
        drafts.append({"season": d["season"], "text": " \u00b7 ".join(bits)})
    trades = []
    for t in card.get("trade_history") or []:
        back = ", ".join(t.get("received_back") or [])
        trades.append({"season": t["season"], "text": f"{t['from_manager']} \u2192 {t['to_manager']}"
                       + (f" ({_date_y(t['date'])})" if t.get("date") else "") + (f", for {back}" if back else "")})
    records = []
    for r in card.get("record_book") or []:
        v = r.get("value")
        # DEC1: a count (the record book's "count", "consecutive_seasons", "under_20_count": a JSON int)
        # stays whole; a measured value (points, FPPG, a spread: a JSON float) has one decimal
        vt = DASH if v is None else (f"{v:,}" if isinstance(v, int) and not isinstance(v, bool) else num1(v))
        records.append({"record": r["record"], "rank": f"#{r['rank']}", "value": vt,
                        "detail": str(r.get("detail") or r.get("season") or "").replace(" | ", " \u00b7 ")})
    history = {"own": own, "drafts": drafts, "trades": trades, "records": records}
    sched = sched_view(ctx.get("sched"), row["key"], list(ctx.get("managers") or []))
    # PC2: every remaining week, a tap opening its day grid; the 3-week grid's fit colours where it has them
    fit_cells = {c["iso"]: c["cls"] for w in sched["weeks"] for c in w["cells"]}
    plus = {w["w"]: w["plus"] for w in sched["weeks"]}
    wv = G.weeks_view(ctx.get("cweeks"), (cl or {}).get("team") or (row["nba"] if row["nba"] != DASH else ""),
                      fit_cells)
    for r in wv["rows"]:
        r["plus"] = plus.get(int(r["w"].split()[-1]), {})
    sched["all"] = wv
    return {"key": card.get("card") or row["key"], "hero": hero, "season": season, "sched": sched,
            "career": career, "keeper": keeper, "history": history}


def views(payload: dict, cards_obj: dict) -> dict:
    """{card key: view} for every player in payload v2's Players list that
    has a card (hub_cards.build's output for the same payload)."""
    from ..data_loader import CURRENT_SEASON
    v2 = payload["v2"]
    rows = {z["key"]: z for z in v2["players"]["rows"] if z["key"]}
    missing = sorted(set(rows) - set(cards_obj["cards"]))
    if missing:
        raise CardError(f"no card built for {missing[:5]}")
    from .pcard import race
    order = list(v2.get("team_order") or payload["rosters"].keys())
    ctx = {"season": CURRENT_SEASON,
           "team_size": {m: str(len(rb["players"])) for m, rb in payload["rosters"].items()},
           # PC1: the Schedule tab's data, the keeper races (once per team), every row for "keepers like him"
           "sched": v2["players"].get("card_sched"), "managers": order,
           # PC2: the game log, the seasons and the career table; every remaining week
           "glog": v2["players"].get("card_log"), "cweeks": v2["players"].get("card_weeks"),
           "race": {m: race(payload["rosters"][m], v2["teams"][m]) for m in order
                    if m in payload["rosters"] and m in (v2.get("teams") or {})},
           "rows": list(v2["players"]["rows"])}
    return {k: view(cards_obj["cards"][k], rows[k], ctx) for k in sorted(rows)}
