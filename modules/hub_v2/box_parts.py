"""
hub_v2/box_parts.py -- the matchup box score's strings (BX1, 11-29). The
numbers are modules/box_score's (the one definition behind every count:
team_stats, blunders, player_actuals); this module formats them and the page
(hub_v2/page_box.py) prints them. Nothing is counted here beyond the bar
shares and the sums box_score already checked.

A VIEW PART (one matchup, the week so far or one night): {"v": 1, "id",
"view" ("week" or an ISO date), "head", "a", "b", "lines": [line table] (the
week view only; week 7's 14 days are two tables of 7), "mvp", "pog", "cmp",
"won", "abs", "lineups", "boxes": {manager: box}, "empty"}. Every value the
page prints is a string; "m" fields name a manager (the page draws his
TeamMark from the view model's teams); "card" is the player's card key or
None. Directions:
    the comparison: team_stats.STATS' "better" for the team stats (points
    for, starts, points per start, missed games, points lost, IL games,
    blunders, bench points: None, so no side is highlighted); the
    categories' from the league's scoring (cats.values: a category worth
    points is higher-is-better, TO's negative value lower-is-better); FG%
    and FT% higher-is-better when a make is worth more than a miss costs
    (FGM + FGA > 0, FTM + FTA > 0 in cats.values).
"""

from __future__ import annotations

from datetime import date
from typing import Callable, Optional

from .. import box_score as bx, team_stats as ts
from .text import share1, pct_signed1, num1, day_text   # R4, DEC1: the hub's formats

MINUS = "−"
DOT = " · "
DASH = "–"
V = 1
# the box's columns after the name (page_box.COLS holds their headers)
COL_KEYS = ("fpts", "gr", "pm", "g", "min", "pts", "reb", "ast", "stl", "blk", "tpm", "to", "fg", "ft")
_CAT_I = {c: i for i, c in enumerate(bx.BOX_CATS)}


def _p1(x: float) -> str:
    s = f"{abs(x):,.1f}"
    return (MINUS + s) if round(x, 1) < 0 else s


def _s1(x: float) -> str:
    v = round(x, 1)
    s = f"{abs(v):,.1f}"
    return ("+" + s) if v > 0 else (MINUS + s) if v < 0 else "0.0"


def _int(x: float) -> str:
    """Fantasy points (a score, points lost, bench points): DEC1's one decimal (text.num1)."""
    return num1(x)


def _pct(made: int, att: int) -> str:
    return share1(100 * made / att) if att else DASH


def _sp(x: float) -> str:
    return pct_signed1(100 * x)


def day_label(iso: str) -> str:
    return day_text(date.fromisoformat(iso))


def _dow(iso: str) -> str:
    return f"{date.fromisoformat(iso):%a}"


def grade_cls(g: Optional[str]) -> str:
    return "" if not g else "g" + g[0]


# =============================================================================
# one view
# =============================================================================

def head_text(x: dict, view_key: str, today: Optional[str]) -> str:
    """The segment's header: "Final", "Through Sat Nov 28 · Sunday's games after
    tonight's run", or a night's own date."""
    if view_key != "week":
        return day_label(view_key) + DOT + "one night"
    if x["final"]:
        return "Final"
    if not x["banked"]:
        return "No games banked yet" + DOT + (f"{date.fromisoformat(today):%A}'s games after tonight's run"
                                               if today else "the first night banks after tonight's run")
    nxt = today if today and today > x["banked"][-1] else None
    return (f"Through {day_label(x['banked'][-1])}" + DOT
            + (f"{date.fromisoformat(nxt):%A}'s games after tonight's run" if nxt else
               "the next night after tonight's run"))


def line_tables(x: dict, vw: dict, team_of: dict) -> list:
    """The line score: each day's points for both teams and the total, the
    day's winner bold; unbanked days a dash. Weeks over 7 days: two tables."""
    a, b = x["a"], x["b"]
    days = x["all_days"]
    chunks = [days] if len(days) <= 7 else [days[i:i + 7] for i in range(0, len(days), 7)]
    out = []
    for k, ch in enumerate(chunks):
        last = k == len(chunks) - 1
        cols = [{"label": _dow(d)[:1], "sub": str(date.fromisoformat(d).day),
                 "aria": day_label(d)} for d in ch]
        rows = []
        for m, o in ((a, b), (b, a)):
            L, LO = vw["teams"][m]["line"], vw["teams"][o]["line"]
            cells = []
            for d in ch:
                if d not in L:
                    cells.append({"t": DASH, "b": False, "dim": True})
                else:
                    cells.append({"t": _int(L[d]), "b": L[d] > LO[d], "dim": False})
            rows.append({"m": m, "name": m, "cells": cells,
                         "total": _int(vw["teams"][m]["score"]) if last else ""})
        out.append({"cols": cols, "rows": rows, "total_head": "Tot" if last else "",
                    "title": (f"Days {7 * k + 1}{DASH}{7 * k + len(ch)}" if len(chunks) > 1 else "")})
    return out


def _cats_line(cats: list) -> str:
    c = dict(zip(bx.BOX_CATS, cats))
    return f"{c['PTS']} pts, {c['REB']} reb, {c['AST']} ast"


def _star(vw: dict, m: str, name: str, card_of: Callable, team_of: dict, label: str) -> dict:
    p = vw["teams"][m]["players"][name]
    st = p["start"]
    g = st["g"]
    bits = [f"{g} game{'s' if g != 1 else ''}", _cats_line(st["cats"]), f"{_p1(st['fpts'])} FPTS"]
    if st["pm"] is not None:
        bits.append(f"{_s1(st['pm'])} vs projection")
    return {"m": m, "label": label, "name": name, "card": card_of(name), "team": m,
            "sub": DOT.join(bits), "grade": st["grade"] or "", "gcls": grade_cls(st["grade"])}


CMP = (   # (key, label, tip key or None, source)
    ("points_for", "Fantasy points", "ts_points_for", "team"),
    ("starts", "Starts", "ts_starts", "team"),
    ("points_per_start", "Points per start", "ts_points_per_start", "team"),
    ("fg_pct", "FG%", "bx_fg_pct", "cat"),
    ("3PTM", "Threes", "bx_cat", "cat"),
    ("REB", "Rebounds", "bx_cat", "cat"),
    ("AST", "Assists", "bx_cat", "cat"),
    ("ST", "Steals", "bx_cat", "cat"),
    ("BLK", "Blocks", "bx_cat", "cat"),
    ("TO", "Turnovers", "bx_cat", "cat"),
    ("missed_games", "Missed games", "ts_missed_games", "team"),
    ("points_lost", "Points lost", "ts_points_lost", "team"),
    ("il_games", "IL games", "ts_il_games", "team"),
    ("blunders", "Blunders", "ts_blunders", "team"),
    ("bench_points", "Bench points", "ts_bench_points", "team"),
)


def _starters_cats(T: dict) -> list:
    tot = [0] * len(bx.BOX_CATS)
    for p in T["players"].values():
        tot = [x + y for x, y in zip(tot, p["start"]["cats"])]
    return tot


def directions(values: dict) -> dict:
    """{comparison key: "higher" | "lower" | None} (module docstring)."""
    v = values
    out = {}
    for key, _lab, _tip, src in CMP:
        if src == "team":
            out[key] = ts.STAT["points_for" if key == "points_for" else key].better
        elif key == "fg_pct":
            out[key] = "higher" if v["FGM"] + v["FGA"] > 0 else "lower"
        else:
            out[key] = "higher" if v[key] > 0 else "lower"
    return out


def cmp_rows(vw: dict, values: dict) -> list:
    a, b = vw["a"], vw["b"]
    dirs = directions(values)
    nums = {}
    for m in (a, b):
        T = vw["teams"][m]
        c = T["counts"]
        cats = dict(zip(bx.BOX_CATS, _starters_cats(T)))
        nums[m] = {"points_for": (T["score"], _int(T["score"])),
                   "starts": (c.starts, str(c.starts)),
                   "points_per_start": (c.points_per_start or 0.0,
                                        _p1(c.points_per_start) if c.points_per_start is not None else DASH),
                   "fg_pct": (cats["FGM"] / cats["FGA"] if cats["FGA"] else 0.0, _pct(cats["FGM"], cats["FGA"])),
                   "missed_games": (c.missed_games, str(c.missed_games)),
                   "points_lost": (c.points_lost, _int(c.points_lost)),
                   "il_games": (c.il_games, str(c.il_games)),
                   "blunders": (c.blunders, str(c.blunders)),
                   "bench_points": (c.bench_points, _int(c.bench_points))}
        for k in ("3PTM", "REB", "AST", "ST", "BLK", "TO"):
            nums[m][k] = (cats[k], f"{cats[k]:,}")
    rows = []
    for key, lab, tip, _src in CMP:
        xa, xb = nums[a][key][0], nums[b][key][0]
        tot = abs(xa) + abs(xb)
        wa = 50.0 if tot == 0 else 100 * abs(xa) / tot
        d = dirs[key]
        hi = "" if (d is None or xa == xb) else ("a" if (xa > xb) == (d == "higher") else "b")
        rows.append({"key": key, "label": lab, "tip": tip, "a": nums[a][key][1], "b": nums[b][key][1],
                     "wa": f"{wa:.0f}%", "wb": f"{100 - round(wa):.0f}%", "hi": hi})
    return rows


def won_part(vw: dict, team_of: dict) -> dict:
    a, b = vw["a"], vw["b"]
    W = vw["won"]
    A, B = vw["teams"][a], vw["teams"][b]
    ca, cb = dict(zip(bx.BOX_CATS, _starters_cats(A))), dict(zip(bx.BOX_CATS, _starters_cats(B)))
    count = {"shooting": (f"{ca['PTS']:,} pts vs {cb['PTS']:,}"),
             "threes": f"{ca['3PTM']:,} vs {cb['3PTM']:,}", "rebounds": f"{ca['REB']:,} vs {cb['REB']:,}",
             "assists": f"{ca['AST']:,} vs {cb['AST']:,}", "steals": f"{ca['ST']:,} vs {cb['ST']:,}",
             "blocks": f"{ca['BLK']:,} vs {cb['BLK']:,}", "turnovers": f"{ca['TO']:,} vs {cb['TO']:,}",
             "corrections": "after the game counted", "no_line": "the line arrives with a later run"}
    rows = []
    for r in W["rows"]:
        d = round(r["diff"], 1)
        lead = "a" if d > 0 else "b" if d < 0 else ""
        rows.append({"key": r["key"], "label": r["label"], "lead": lead,
                     "text": (f"{(a if d > 0 else b)} +{abs(d):,.1f}" if d else "Level"),
                     "counts": count[r["key"]]})
    diff = round(W["diff"], 1)
    if not diff:
        note = "Net: level."
    else:
        lm = a if diff > 0 else b
        sgn = 1 if diff > 0 else -1
        won = sum(sgn * r["diff"] for r in W["rows"] if sgn * r["diff"] > 0)
        lost = sum(-sgn * r["diff"] for r in W["rows"] if sgn * r["diff"] < 0)
        top = [r["label"].lower() for r in W["rows"][:2] if sgn * r["diff"] > 0 and r["key"] in
               {g[0] for g in bx.GROUPS}]
        note = (f"Net: {lm} +{abs(diff):,.1f} ({won:,.1f} won, {lost:,.1f} lost)"
                + (DOT + "most of it from " + " and ".join(top) if top else "") + ".")
    return {"rows": rows, "note": note}


def _reasons(p: dict) -> str:
    return ", then ".join(p["reasons"])


def started_text(c: dict, missed: int) -> str:
    """Nick 12-11: a missed game he'd have started is a what-if, not an empty seat:
    "would have started over Domantas Sabonis"; when nobody would have sat, his
    seat really went empty: "his seat went empty"; both, joined. More missed games
    than starts say how many ("would have started 2 of them over A, B")."""
    k = int(c["starts_lost"])
    if not k:
        return ""
    over, empty = list(c.get("over") or []), int(c.get("empty") or 0)
    bumped = k - empty
    mixed = bool(bumped and empty) or k < missed

    def times(x: int) -> str:
        return {1: "once", 2: "twice"}.get(x, f"{x} times")
    bits = []
    if bumped:
        bits.append("would have started over " + ", ".join(over)
                    + (f" {times(bumped)}" if mixed or bumped > 1 else ""))
    if empty:
        bits.append("his seat went empty" + (f" {times(empty)}" if mixed or empty > 1 else ""))
    return ", ".join(bits)


def _dnp_text(p: dict, final_or_view: bool = True) -> str:
    c = p["cost"]
    bits = []
    n = len(p["missed_dates"])
    if n:
        bits.append(f"missed {n} game{'s' if n != 1 else ''}" + (f" ({_reasons(p)})" if p["reasons"] else ""))
    if c["starts_lost"]:
        bits.append(f"{started_text(c, n)}, {MINUS}{abs(c['points']):,.1f}")
    il = len(p["il_dates"])
    if il:
        bits.append(f"{il} IL game{'s' if il != 1 else ''}")
    return DOT.join(bits)


def abs_part(vw: dict, team_of: dict, card_of: Callable) -> dict:
    a, b = vw["a"], vw["b"]
    rows = []
    for m in (a, b):
        c = vw["teams"][m]["counts"]
        rows.append({"m": m, "name": m, "cells": [str(c.missed_games), str(c.starts_lost),
                                                          _int(c.points_lost), str(c.il_games), str(c.dead_starts)],
                     "hot": 2 if c.points_lost > 0 else -1})
    who = []
    for m in (a, b):
        for p in vw["teams"][m]["players"].values():
            n, il = len(p["missed_dates"]), len(p["il_dates"])
            if not n and not il:
                continue
            c = p["cost"]
            bits = []
            if n:
                bits.append(f"missed {n} game{'s' if n != 1 else ''}" + (f" ({_reasons(p)})" if p["reasons"] else ""))
                if c["starts_lost"]:
                    bits.append(started_text(c, n))
                if c["dead"]:
                    bits.append(f"{c['dead']} dead start{'s' if c['dead'] != 1 else ''}")
            if il:
                bits.append(f"{il} IL game{'s' if il != 1 else ''}")
            val, kind = ((f"{MINUS}{abs(c['points']):,.1f}", "r") if c["points"] > 0.05 else
                         ("IL", "m") if il and not n else ("0.0", "m"))
            who.append({"m": m, "name": p["name"], "card": card_of(p["name"]), "team": m,
                        "sub": DOT.join(bits), "value": val, "kind": kind, "_k": (-c["points"], -n - il, p["name"])})
    who.sort(key=lambda r: r.pop("_k"))
    sw = vw["absence_swing"]
    pl = [vw["teams"][m]["counts"].points_lost for m in (a, b)]
    if not any(x > 0.05 for x in pl):
        note = "Neither side lost points to absences."
    else:
        lead = a if sw > 0 else b if sw < 0 else None
        v = abs(sw)
        if lead is None or num1(v) == "0.0":
            note = "Give each side back its points lost and it's about level."
        else:
            verb = "would have won by about" if vw.get("_final") else "would lead by about"
            note = f"Give each side back its points lost and {lead} {verb} {num1(v)}."
    return {"rows": rows, "who": who, "note": note}


def lineups_part(vw: dict, team_of: dict, card_of: Callable) -> list:
    out = []
    for m in (vw["a"], vw["b"]):
        T = vw["teams"][m]
        c = T["counts"]
        bl = []
        for x in T["blunders"]:
            seat = (f"an open {x['available_slot']}" if x["dnp_starter"] == "EMPTY" else
                    f"{x['available_slot']} open ({x['dnp_starter']} didn't play)")
            bl.append({"name": x["bench_player"], "card": card_of(x["bench_player"]),
                       "text": f"({_p1(x['bench_player_fp'])}) on the bench {_dow(x['date'])} with {seat}"})
        sub = ("no blunders" if not bl else f"{len(bl)} blunder{'s' if len(bl) != 1 else ''}")
        out.append({"m": m, "name": m, "main": f"{c.bench_games} bench{DOT}{c.blunders} blunder"
                                                         f"{'s' if c.blunders != 1 else ''}{DOT}{c.overflow} overflow",
                    "pts": f"{_int(c.bench_points)} pts", "blunders": bl, "sub": sub})
    return out


def _cells(side: dict, *, grade_text: Optional[tuple] = None) -> list:
    c = dict(zip(bx.BOX_CATS, side["cats"]))
    nol = side["no_line"] == side["g"]
    num = (lambda k: DASH) if nol else (lambda k: f"{c[k]:,}")
    if grade_text is None:
        gr = {"t": side["grade"] or DASH, "cls": grade_cls(side["grade"])}
        pm = {"t": _s1(side["pm"]) if side["pm"] is not None else DASH,
              "cls": "" if side["pm"] is None else ("g" if round(side["pm"], 1) > 0 else
                                                     "r" if round(side["pm"], 1) < 0 else "")}
    else:
        gr = {"t": grade_text[0], "cls": "tag"}
        pm = {"t": grade_text[1], "cls": "tag"}
    mins = DASH if side["no_min"] == side["g"] else f"{side['min']:,}"
    return [{"t": _p1(side["fpts"]), "cls": "b"}, gr, pm, {"t": str(side["g"]), "cls": ""},
            {"t": mins, "cls": ""}] + [{"t": num(k), "cls": ""} for k in ("PTS", "REB", "AST", "ST", "BLK",
                                                                         "3PTM", "TO")] + \
        [{"t": DASH if nol else f"{c['FGM']}-{c['FGA']}", "cls": ""},
         {"t": DASH if nol else f"{c['FTM']}-{c['FTA']}", "cls": ""}]


def box_part(vw: dict, m: str, team_of: dict, card_of: Callable) -> dict:
    T = vw["teams"][m]
    P = list(T["players"].values())
    st = sorted([p for p in P if p["start"]["g"]], key=lambda p: (-p["start"]["fpts"], p["name"]))
    bn = sorted([p for p in P if p["bench"]["g"]], key=lambda p: (-p["bench"]["fpts"], p["name"]))
    dnp = sorted([p for p in P if not p["start"]["g"] and not p["bench"]["g"]
                  and (p["missed_dates"] or p["il_dates"])],
                 key=lambda p: (-p["cost"]["points"], -len(p["missed_dates"]) - len(p["il_dates"]), p["name"]))
    rows = [{"sec": "Starters"}]
    for p in st:
        note = []
        if p["start"]["no_line"]:
            note.append("a game's line isn't in yet")
        rows.append({"name": p["name"], "card": card_of(p["name"]), "cells": _cells(p["start"]),
                     "also": "also on the bench" if p["bench"]["g"] else "", "note": DOT.join(note)})
    if bn:
        rows.append({"sec": "Bench"})
        for p in bn:
            k = []
            if p["bench_blunders"]:
                k.append(f"{p['bench_blunders']} blunder{'s' if p['bench_blunders'] != 1 else ''}")
            if p["bench_overflow"]:
                k.append(f"{p['bench_overflow']} overflow")
            if p["bench_zero"]:
                k.append(f"{p['bench_zero']} scored 0")
            rows.append({"name": p["name"], "card": card_of(p["name"]),
                         "cells": _cells(p["bench"], grade_text=(", ".join(k) or DASH, "")),
                         "blunder": bool(p["bench_blunders"]),
                         "also": "also started" if p["start"]["g"] else "", "note": ""})
    if dnp:
        rows.append({"sec": "Did not play"})
        for p in dnp:
            n, il = len(p["missed_dates"]), len(p["il_dates"])
            if il and not n:
                text = f"IL slot{DOT}{il} IL game{'s' if il != 1 else ''}"
            else:
                text = "DNP" + DOT + _dnp_text(p)
            rows.append({"name": p["name"], "card": card_of(p["name"]), "dnp": text})
    c = T["counts"]
    cats = dict(zip(bx.BOX_CATS, _starters_cats(T)))
    mins = sum(p["start"]["min"] for p in st)
    vp, vs = T["vs_projection"], T["vsp"]                  # HL1: the total is the card's pill, in points
    tot = [{"t": _p1(T["score"]), "cls": "b"}, {"t": "", "cls": ""},
           {"t": _s1(vs["diff"]) if vp is not None else DASH,
            "cls": "" if vp is None else ("g" if round(vs["diff"], 1) > 0 else "r" if round(vs["diff"], 1) < 0 else "")},
           {"t": str(c.starts), "cls": ""}, {"t": f"{mins:,}", "cls": ""}] + \
        [{"t": f"{cats[k]:,}", "cls": ""} for k in ("PTS", "REB", "AST", "ST", "BLK", "3PTM", "TO")] + \
        [{"t": f"{cats['FGM']}-{cats['FGA']}", "cls": ""}, {"t": f"{cats['FTM']}-{cats['FTA']}", "cls": ""}]
    foot = (f"FG {cats['FGM']:,}-{cats['FGA']:,} ({_pct(cats['FGM'], cats['FGA'])}){DOT}"
            f"FT {cats['FTM']:,}-{cats['FTA']:,} ({_pct(cats['FTM'], cats['FTA'])}){DOT}"
            f"bench {_p1(c.bench_points)} (not in the score)"
            + (f"{DOT}{_sp(vp)} vs projection" if vp is not None else "")
            + (f"{DOT}no projection: {', '.join(x['name'] for x in vs['left_out'])}" if vs["left_out"] else ""))
    return {"m": m, "team": m, "rows": rows, "total": tot, "foot": foot,
            "starters": str(len(st))}


def view_part(x: dict, vw: Optional[dict], view_key: str, pid: str, *, team_of: dict, card_of: Callable,
              values: dict, today: Optional[str]) -> dict:
    a, b = x["a"], x["b"]
    out = {"v": V, "id": pid, "view": view_key, "head": head_text(x, view_key, today), "a": a, "b": b,
           "empty": vw is None}
    if vw is None:
        out["note"] = "Nothing is banked yet: the box score fills in after tonight's run."
        return out
    vw = dict(vw, _final=x["final"] or view_key != "week")
    if view_key == "week":
        out["lines"] = line_tables(x, vw, team_of)
    mvp = vw["mvp"]
    out["mvp"] = (None if mvp is None else
                  _star(vw, mvp["manager"], mvp["player"], card_of, team_of, ""))
    others = [m for m in (a, b) if mvp is not None and m != mvp["manager"] and m in vw["pog"]]
    out["pog"] = [_star(vw, m, vw["pog"][m], card_of, team_of, f"Player of the game, {m}")
                  for m in others]
    out["cmp"] = cmp_rows(vw, values)
    out["won"] = won_part(vw, team_of)
    out["abs"] = abs_part(vw, team_of, card_of)
    out["lineups"] = lineups_part(vw, team_of, card_of)
    out["boxes"] = {m: box_part(vw, m, team_of, card_of) for m in (a, b)}
    return out


# =============================================================================
# a week's matchups: the frame (day chips) and every view
# =============================================================================

def matchup_parts(x: dict, mid: str, *, team_of: dict, card_of: Callable, values: dict,
                  today: Optional[str]) -> dict:
    """{"id", "a", "b", "head", "chips": [{"key", "label", "sub", "on"}], "views":
    {view key: view part}} for one matchup (box_score.week_views' entry).
    team_of: unused since R4 (rule A.2: the box names managers), kept for the callers."""
    chips = [{"key": "week", "label": "Week", "sub": "", "on": True}]
    off = set(x.get("no_games") or [])          # Nick 12-12: a day with no NBA game is never a night to open
    for d in x["all_days"]:
        if d in off:
            chips.append({"key": d, "label": _dow(d), "sub": str(date.fromisoformat(d).day), "on": False,
                          "off": True, "aria": day_label(d) + DOT + "no NBA games"})
            continue
        chips.append({"key": d, "label": _dow(d), "sub": str(date.fromisoformat(d).day), "on": d in x["banked"],
                      "aria": day_label(d) + ("" if d in x["banked"] else DOT + "not banked yet")})
    views = {"week": view_part(x, x["week"], "week", f"{mid}:week", team_of=team_of, card_of=card_of,
                               values=values, today=today)}
    for d in x["banked"]:
        if d in off:
            continue
        views[d] = view_part(x, x["days"][d], d, f"{mid}:{d}", team_of=team_of, card_of=card_of, values=values,
                             today=today)
    return {"id": mid, "a": x["a"], "b": x["b"], "final": x["final"], "chips": chips, "views": views}


def grade_rule(cfg: dict, without: list = ()) -> str:
    """The grade's InfoTip sentence, from the config. without (HL1): the weeks
    with no start-of-week projection on file, judged on today's."""
    bits = []
    for g, cut in cfg["cuts"]:
        bits.append(f"{g} from {'+' if cut > 0 else MINUS if cut < 0 else ''}{abs(100 * cut):.0f}%")
    ws = [int(w) for w in without]
    note = ""
    if ws:
        span = (f"Week {ws[0]}" if len(ws) == 1 else f"Weeks {ws[0]}–{ws[-1]}" if ws[-1] - ws[0] == len(ws) - 1
                else "Weeks " + ", ".join(str(w) for w in ws))
        note = f" {span}: today's projections (none were kept at the start)."
    return ("His points against his projection at the start of the week, over the games he started (+/− is the "
            "difference, in points; the team's is the card's vs proj). The grade: " + ", ".join(bits)
            + f"; {cfg['below']} below. No start or no projection: no grade." + note)


def distribution(weeks: dict) -> dict:
    """{grade: count} over every finished-or-live week view's starters (the
    result reports it)."""
    out: dict = {}
    for w, ms in weeks.items():
        for mp in ms:
            v = mp["views"]["week"]
            for bx_ in (v.get("boxes") or {}).values():
                for r in bx_["rows"]:
                    if "cells" in r and r["cells"][1]["cls"] != "tag" and r["cells"][1]["t"] != DASH:
                        out[r["cells"][1]["t"]] = out.get(r["cells"][1]["t"], 0) + 1
    return out
