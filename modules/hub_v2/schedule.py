"""
hub_v2/schedule.py -- ENGINE SIDE of Team > Schedule (5d2 s.1; Nick's notes item 11,
his answers on the mock 11-21) and Matchups > Next week (s.2, item 12). Every
number is a string made here from the one range source (hub_v2/ranges.py):
the page prints and reorders, it computes nothing.

THE WORDS (Nick, 11-21, firm): a LIGHT DAY is 4 or fewer of the team's players
with a game (the games grid's meaning, config hub.light_night_max); 5 to 10 is
no label; an OVERFLOW DAY is more than 10 (someone with a game sits). Empty
slots are counts ("Empty slots: 43", "Mon 11-30 \u00b7 5 open"), never a day's name.

S7 (Nick, 12-02): each week row's starts, light days, overflow and empty
slots carry a tone against that week's league average of the four teams'
same numbers (hub_v2/tones, the one rule): the overview row's starts, the
week's tiles, and Matchups > Next week's cards. The games grid stays as it is.

    v2["sched"] = {
      "weeks": [{"w", "label", "sub", "chip", "long", "days": [{"iso", "dow", "d", "today"}]}]
                    the rest of this week, next week, the week after (the
                    weeks that exist)
      "open": the index of the week the page opens on: the week a pickup can
              still change (this week before Monday's window closes, next week
              after it)
      "note": the overview's note
      "teams": {manager: {"ov": [row per week], "panes": [pane per week],
                          "pickups": {...} or None,
                          "playoffs": {"stages", "cols" (one per week), "rows", "team",
                                       "stage_team", "chip", "note"} or None (R2b),
                          "fit": Team > Roster's positional-fit line (PF1, hub_v2/fit) or None}}
    }   (teams moves to the side file: data.SIDE_KEYS)
    v2["next_week"] = {...} or None (after the season's last week)

WHICH OPPONENT: the regular season's from config/SCHEDULE.json; a bracket or
Cup week's from advice_live.bracket_opponents once its pairing is set, else
"Opponent set after week N" (never guessed).
"""

from __future__ import annotations

from datetime import date, datetime, timedelta
from typing import Dict, List, Optional

from .ranges import rng, SEATS
from . import grid as gd
from . import tones
from .text import day_text, span_text, hub_words, chance1, chance_pair, num1, signed1, printed1 # R4, DEC1: the hub's formats

DASH = "\u2014"
NDASH = "\u2013"
DOT = "\u00b7"
DAGGER = "\u2020"
MINUS = "\u2212"
DOW = ("Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun")


class ScheduleError(RuntimeError):
    """A schedule input is missing or inconsistent; named."""


def dmd(d: date) -> str:
    """A day in text (rule A.10, R2b): "Mon Dec 14"."""
    return day_text(d)


def date_range(d0: date, d1: date) -> str:
    """Dates as a range (rule A.10): "Dec 7\u201313", "Nov 30\u2013Dec 6"."""
    return f"{d0:%b} {d0.day}{NDASH}" + (f"{d1.day}" if d1.month == d0.month else f"{d1:%b} {d1.day}")


def _avg(vals: List[float]) -> str:
    return f"{sum(vals) / len(vals):.1f}"


def _plural(n, word):
    return f"{n} {word}" + ("" if str(n) == "1" else "s")


# =============================================================================
# the weeks and the opponents
# =============================================================================

def shown_weeks(week: int, wk_dates: Dict[int, list], today: date) -> List[dict]:
    """The rest of this week, next week and the week after (those that exist)."""
    out = []
    for w in (week, week + 1, week + 2):
        full = list(wk_dates.get(w) or [])
        if not full:
            continue
        days = [d for d in full if d >= today] if w == week else full
        if not days:
            continue
        rest = days[0] != full[0]
        long = len(full) > 7
        if rest:
            label = f"Week {w} {DOT} rest"
            sub = f"{date_range(days[0], days[-1])} {DOT} {_plural(len(days), 'day')} left"
            chip = f"Wk {w} {DOT} rest"
        else:
            label = f"Week {w}" + (f" {DOT} {len(full)} days" if long else "")
            sub = date_range(full[0], full[-1])
            chip = f"Wk {w}" + (f" {DOT} {len(full)} days" if long else "")
        out.append({"w": w, "label": label, "sub": sub, "chip": chip, "long": long, "_days": days,
                    "days": [{"iso": d.isoformat(), "dow": DOW[d.weekday()][0], "d": str(d.day),
                              "today": d == today} for d in days]})
    return out


def stage_after(w: int, league_config: dict = None) -> Optional[int]:
    """For a bracket or Cup week: the week after which its pairing is set
    (Semifinals: the regular season's last; Final: the Semifinals' last; Cup
    semifinal: the week before the Cup; Cup final: the Cup's first)."""
    from .ranges import stage_weeks_cfg
    sw = stage_weeks_cfg(league_config)
    if w <= sw["ros"][1]:
        return None
    if sw["semis"][0] <= w <= sw["semis"][1]:
        return sw["ros"][1]
    if sw["finals"][0] <= w <= sw["finals"][1]:
        return sw["semis"][1]
    if w == sw["cup"][0]:
        return sw["cup"][0] - 1
    if sw["cup"][0] < w <= sw["cup"][1]:
        return sw["cup"][0]
    raise ScheduleError(f"week {w} is in no stage of config postseason_format")


def opponents_for(data, w: int, managers) -> Dict[str, Optional[str]]:
    """{manager: opponent or None (not set yet)} for week w."""
    from ..data_loader import CURRENT_SEASON, regular_season_weeks_for
    last_reg = int(regular_season_weeks_for(CURRENT_SEASON))
    if w <= last_reg:
        wk = next((x for x in data.schedule["weeks"] if int(x["week"]) == int(w)), None)
        if wk is None:
            raise ScheduleError(f"week {w} is not in config/SCHEDULE.json")
        out = {}
        for mu in wk.get("matchups") or []:
            a, b = mu["manager_a"], mu["manager_b"]
            out[a], out[b] = b, a
        missing = [m for m in managers if m not in out]
        if missing:
            raise ScheduleError(f"week {w}'s matchups in config/SCHEDULE.json leave out {missing}")
        return out
    from ..advice_live import bracket_opponents
    got = bracket_opponents(data, w)
    return {m: (got[m][0] if m in got else None) for m in managers}


# =============================================================================
# one team's week
# =============================================================================

def _tags(p: dict) -> str:
    return f" {DOT} ".join(hub_words(str(t["text"])) for t in p.get("tags") or [] if t.get("kind") in ("out", "q", "il"))


def strip_day(src, m: str, d: date, today: date, standins: dict) -> dict:
    x = src.day(m, d)
    av = src.av_on(d)
    s_lo, s_hi = x.starts
    e_hi = x.empty[0]                                # empty even if every Q plays
    i_hi = x.idle[1]
    il = av.il.get(m) or {}
    names = [n for n in av.rosters.get(m, [])]
    rests = [n for n in names if n not in il and n not in x.nba_out and av.rests(n, d)]   # IA2
    outs = [n for n in names if n not in il and av.has_game(n, d) and not av.plays(n, d)
            and n not in x.nba_out and n not in rests]
    il_g = [n for n in names if n in il and av.has_game(n, d)]
    head = f"{dmd(d)} {DOT} " + (_plural(x.nba, "NBA game") if x.nba else "no NBA games")
    kind = {"light": "Light day", "over": "Overflow day"}.get(x.kind, "")
    lines = []
    if x.nba:
        lines += x.start_lines()
        if x.benched:
            lines.append(["Idle", str(len(x.benched)), ", ".join(x.benched)])
        if x.empty[1]:
            lines.append(["Empty slots", rng(*x.empty), ""])
    if x.nba_out:
        lines.append([f"{DAGGER} Out tonight (NBA report)", str(len(x.nba_out)), ", ".join(x.nba_out)])
    if outs:
        lines.append(["Out", str(len(outs)), ", ".join(outs)])
    if rests:
        lines.append(["Resting (commissioner's call)", str(len(rests)), ", ".join(rests)])
    if il_g:
        lines.append(["In IL slots (don't score)", str(len(il_g)), ", ".join(il_g)])
    est = x.est
    if est:
        lines.append(["Estimated", "", "a game the NBA hasn't scheduled yet is counted on this day"])
    # R1 (rule B.3; Nick 12-12: "instead of a red 7, it should just be a 3"): the number over a
    # day's bar counts its starts, what the bar shows filled ("3", "3-4" when a Q's game is in it),
    # amber on a light day (lab_k "l"); an overflow day keeps its "+N" over the idle (grey, "i")
    if not x.nba:
        lab = ""
    elif i_hi:
        lab = f"+{i_hi}"
    else:
        lab = rng(s_lo, s_hi)
    aria = (f"{dmd(d)}: no NBA games" if not x.nba else
            f"{dmd(d)}: {rng(s_lo, s_hi)} start, {rng(*x.idle)} idle, {rng(*x.empty)} empty slots"
            + (f", {kind.lower()}" if kind else ""))
    return {"iso": d.isoformat(), "dow": DOW[d.weekday()][0], "d": str(d.day), "today": d == today,
            "s": s_lo, "q": s_hi - s_lo, "e": e_hi, "i": i_hi, "off": not x.nba, "kind": x.kind,
            "est": est, "nba": bool(x.nba_out), "lab": lab,
            "lab_k": "i" if i_hi else ("l" if (x.nba and x.kind == "light") else ""),
            "aria": aria, "dd": {"head": head + (f" {DOT} {kind}" if kind else ""), "lines": lines}}


def grid_rows(src, m: str, days: List[date], blocks: dict, card_of, info, today: date,
              standins: dict) -> tuple:
    """(header marks per day, rows): the players by day (the mock's grid, Nick 11-21:
    back-to-backs marked, estimated days and the NBA report's out-tonight on
    today's column)."""
    names, seen = [], set()
    for d in days:
        for n in src.av_on(d).rosters.get(m, []):
            if n not in seen:
                seen.add(n)
                names.append(n)
    by_name = {p["name"]: p for p in (blocks.get(m) or {}).get("players", [])}
    proj = lambda n: float(info[n].get("proj_fppg", 0.0)) if n in info else 0.0   # noqa: E731
    first_av = src.av_on(days[0])
    il0 = first_av.il.get(m) or {}
    active = sorted([n for n in names if n not in il0], key=lambda n: (-proj(n), n))
    ilp = sorted([n for n in names if n in il0], key=lambda n: (-proj(n), n))
    heads = []
    for d in days:
        x = src.day(m, d)
        heads.append({"dow": DOW[d.weekday()][0], "d": str(d.day), "kind": x.kind, "est": x.est,
                      "today": d == today, "nba": bool(x.nba_out) and d == today})
    rows = []
    for n in active + ilp:
        p = by_name.get(n)
        inf = info.get(n) or {}
        pos = p["pos"] if p else "/".join(inf.get("positions") or [])
        nba = p["nba"] if p else str(inf.get("nba_team") or "")
        tg = _tags(p) if p else ""
        joins = next((d for d in days if n in src.av_on(d).rosters.get(m, [])), None)
        if p is None and joins is not None:
            tg = (tg + f" {DOT} " if tg else "") + f"joins {dmd(joins)}"
        gone = next((d for d in days if n not in src.av_on(d).rosters.get(m, [])), None) if p else None
        if gone is not None:
            tg = (tg + f" {DOT} " if tg else "") + f"leaves {dmd(gone)}"
        team = str(inf.get("nba_team") or nba).upper()
        cells, g, s = [], 0, 0
        prev_game = None
        for d in days:
            av = src.av_on(d)
            x = src.day(m, d)
            on = n in av.rosters.get(m, [])
            has = on and av.has_game(n, d)
            c = {"c": ""}
            if not on:
                c["c"] = "x"                                     # not on the roster that day
            elif not has:
                c["c"] = ""
            elif n in (av.il.get(m) or {}):
                c["c"] = "il"
            elif n in x.nba_out:
                c["c"] = "nba"
            elif av.rests(n, d):
                c["c"] = "rest"                                  # IA2: the commissioner's rest call
            elif not av.plays(n, d):
                c["c"] = "out"
            elif n in x.sure_started:
                c["c"] = "s"
                g, s = g + 1, s + 1
            elif n in x.started:
                c["c"] = "q"
                g, s = g + 1, s + 1
            else:
                c["c"] = "i"
                g += 1
            if has:
                if prev_game is not None and (d - prev_game).days == 1:
                    c["b2b"] = True
                prev_game = d
                if d in standins.get(team, ()):
                    c["est"] = True
            cells.append(c)
        il_now = n in il0
        rows.append({"name": n, "card": (p or {}).get("card") or card_of(n), "il": il_now,
                     "dim": il_now or any(t.get("kind") == "out" for t in ((p or {}).get("tags") or [])),
                     "sub": f"{pos} {DOT} {nba}" + (f" {DOT} {tg}" if tg else ""),
                     "cells": cells, "g": str(g), "s": str(s)})
    return heads, rows


# =============================================================================
# the build
# =============================================================================

def build(ctx: dict) -> tuple:
    """(v2["sched"], v2["next_week"]) from hub_state.build's ctx (the keys read
    below). RAISES ScheduleError / RangeError on a missing input."""
    src = ctx["ranges"]
    week, today, now = int(ctx["week"]), ctx["today"], ctx["now"]
    wk = {int(w): list(v) for w, v in ctx["wk_dates"].items()}
    managers = list(ctx["managers"])
    team_of = ctx["team_of"]
    blocks = ctx["roster_blocks"]
    info = src.av.info
    standins = src.standins
    card_of = ctx.get("card_of") or (lambda n: None)
    mode, join = ctx["fcols"]["mode"], ctx["fcols"]["join"]
    J = week if mode == "this" else week + 1
    weeks = shown_weeks(week, wk, today)
    opp = {x["w"]: opponents_for(ctx["data"], x["w"], managers) for x in weeks}
    open_i = next((i for i, x in enumerate(weeks) if x["w"] == J), 0)

    teams = {m: {"ov": [], "panes": [], "pickups": None, "playoffs": None} for m in managers}
    tc = tones.config()                                     # S7: the week colours' bands
    from .players import ordinal
    from .team_stats_parts import _tone as rank_tone          # R2b (rule A.8): the one rank badge's colour
    for x in weeks:
        days = x["_days"]
        tr = {m: src.team(m, days) for m in managers}
        avg = rng(_avg([tr[m].starts[0] for m in managers]), _avg([tr[m].starts[1] for m in managers]))
        # S7 (hub_v2/tones): each team's week numbers against the four teams' mean for this week
        wt = {"starts": tones.tone_week("starts", {m: tr[m].starts for m in managers}, managers, tc,
                                        {m: rng(*tr[m].starts) for m in managers}),
              "empty": tones.tone_week("empty", {m: tr[m].empty for m in managers}, managers, tc,
                                       {m: rng(*tr[m].empty) for m in managers}),
              "light": tones.tone_week("light", {m: tr[m].light_days for m in managers}, managers, tc),
              "over": tones.tone_week("over", {m: tr[m].over_days for m in managers}, managers, tc)}
        # E17: the same starts share a place ("T-1st"), as every other rank badge does
        place = {m: 1 + sum(1 for o in managers if tuple(tr[o].starts) > tuple(tr[m].starts)) for m in managers}
        tied = {m: sum(1 for o in managers if place[o] == place[m]) > 1 for m in managers}
        for m in managers:
            t, tx = tr[m], tr[m].texts()
            o = opp[x["w"]].get(m)
            if o is None:
                after = stage_after(x["w"])
                otxt = {"m": None, "text": f"Opponent set after Week {after}" if after else "No matchup"}
                edge, edge_dir, ostarts = "", "", ""
            else:
                ostarts = rng(*tr[o].starts)
                e = t.starts[1] - tr[o].starts[1]
                edge = (f"+{e}" if e > 0 else f"{MINUS}{abs(e)}" if e < 0 else "even") + (" for you" if e else "")
                edge_dir = "up" if e > 0 else "down" if e < 0 else ""
                otxt = {"m": o, "text": o}                  # R2b (rule A.2): the manager's first name
            rk = ("T-" if tied[m] else "") + ordinal(place[m])   # R2b (rule A.8): the rank badge, "1st"
            row = {"label": x["label"], "sub": x["sub"], "starts": tx["starts"], "games": tx["games"],
                   "avg": avg, "rank": f"#{place[m]} of {len(managers)}" + (", tied" if tied[m] else ""), "opp": otxt,
                   "ostarts": ostarts, "edge": edge, "edge_dir": edge_dir, "tone": wt["starts"][m],
                   "rk": rk, "rk_tone": rank_tone(rk, len(managers)), "chip": x["chip"]}
            teams[m]["ov"].append(row)
            heads, rows = grid_rows(src, m, days, blocks, card_of, info, today, standins)
            teams[m]["panes"].append({
                "w": x["w"], "label": x["label"], "sub": x["sub"], "opp": otxt,
                "tiles": [
                    {"k": "starts", "label": "Startable", "v": tx["starts"],
                     "ctx": f"{row['rank']} {DOT} avg {avg}", "tones": [wt["starts"][m]]},
                    {"k": "games", "label": "Total games", "v": tx["games"], "ctx": "players who will play"},
                    {"k": "pts", "label": "Pts if all play", "v": tx["pts"], "ctx": "your starters"},
                    {"k": "idle", "label": "Idle", "v": tx["idle"], "ctx": "games by players who sit"},
                    {"k": "empty", "label": "Empty slots", "v": tx["empty"], "ctx": "starting slots no one fills",
                     "tones": [wt["empty"][m]]},
                    # S7: the two numbers, each toned ("parts": the value's pieces, joined by " / ")
                    {"k": "days", "label": "Light / overflow", "v": f"{tx['light']} / {tx['over']}",
                     "parts": [tx["light"], tx["over"]], "tones": [wt["light"][m], wt["over"][m]],
                     "ctx": "days (4 or fewer / more than 10 with a game)"}],
                "strip": [strip_day(src, m, d, today, standins) for d in days],
                # AR1: the grid (hub_v2/grid.py), the one component Market > Advice shows too:
                # each day's starts, light / full / a seat empty by position; the tap's detail
                # keeps this pane's own lines (strip_day's)
                "grid": gd.week_view(src, m, gd.days_of([x]), today,
                                     dd_of=lambda d, m=m: strip_day(src, m, d, today, standins)["dd"]),
                "heads": heads, "rows": rows,
                "nplayers": _plural(len(rows), "player")})          # R2b: Who plays when's meta
    # PF1: Team > Roster's line (hub_v2/fit): starts lost to positions over the grid's own days
    # (every shown week's), the same positional_days the grid's "C empty" marks read; None when
    # nothing is lost. The fix's Market link opens Next 3 weeks when Market has that range.
    from . import fit as pfit
    grid_days = [d for x in weeks for d in gd.days_of([x])[0]["days"]]
    mk_range = "next3" if any(r.key == "next3" for r in ctx.get("range_list") or []) else None
    for m in managers:
        teams[m]["fit"] = pfit.team_fit(src, m, grid_days, market_range=mk_range)
    # where pickups would help: the week a pickup made now joins (rule 7)
    jw = next((x for x in weeks if x["w"] == J), None)
    if jw is not None and join is not None:
        days = jw["_days"]
        fa_av, fa_rows = ctx["fa_av"], ctx["fa_rows"]
        for m in managers:
            ed = src.empty_days(m, days)
            chips = [f"{dmd(d)} {DOT} {rng(*src.day(m, d).empty)} open" for d in ed]
            tot = src.team(m, days).empty
            fits = []
            for r in fa_rows:
                n = r["name"]
                g_e = src.games_on_empty(m, n, fa_av, days)
                if g_e <= 0:
                    continue
                fits.append((g_e, float(r["_proj"]), n, r))
            fits.sort(key=lambda z: (-z[0], -z[1], z[2]))
            left = ctx["adds_left"][m]
            when = hub_words(str(ctx["window_text"] or ""))
            teams[m]["pickups"] = {
                "w": J, "head": f"Week {J}",
                # R2b (Fill the gaps): the lead's date as a chip; a light gap day's chip is amber
                "join": "Pickups play from today" if J == week else f"Claims join {dmd(wk[J][0])}",
                "now": J == week,                    # the window is open: its closing time shows too
                "chip_light": [src.day(m, d).kind == "light" for d in ed],
                "lead": (f"A pickup now plays from today: these are Week {J}'s empty slots." if J == week else
                         f"A pickup claimed now joins {dmd(wk[J][0])}: these are Week {J}'s empty slots."),   # HC1 T9
                "total": rng(*tot), "ndays": str(len(ed)), "chips": chips,
                "adds": f"{left} of {ctx['budget']} adds left this week",          # HC1 T10
                "window": when,
                "fas": [{"name": n, "card": card_of(n), "meta": f"{r['pos']} {DOT} {r['nba']} {DOT} {r['proj']} proj",
                         "n": str(g_e), "g": str(src.player_games(n, days, fa_av)),
                         "text": f"{_plural(g_e, 'game')} on days you have an empty slot"}
                        for g_e, _p, n, r in fits[:4]],
                "none": "" if fits else "None of Market's free agents has a game on those days.",
                "href": f"#/market?r=next&fit={m}"}
    # the playoff and Cup weeks (Nick, 11-21; R2b, Nick 12-13: "should separate by actual weeks, not
    # just semis and finals"): one column per week, grouped under its stage. The stages and their
    # weeks are the ranges' (ranges.ranges: config postseason_format, the days from the join day);
    # a week's days are its range's days in that week; a week of more than 7 days says so (its
    # length read from the week's dates). Each stage's team total is the range's own number.
    rl = [r for r in ctx["range_list"] if r.key in ("semis", "finals", "cup")]
    if rl:
        from .ranges import stage_weeks_cfg
        sw = stage_weeks_cfg()
        stages, cols = [], []
        for r in rl:
            n0 = len(cols)
            for w_ in r.weeks:
                full = wk.get(w_) or []
                fs = set(full)
                ds = [d for d in r.days if d in fs]
                if not ds:
                    continue
                flag = [f"{len(full)} days"] if len(full) > 7 else []
                if ds[0] != full[0]:
                    flag.append("rest")
                cols.append({"key": r.key, "w": w_, "label": f"Wk {w_}", "flag": f" {DOT} ".join(flag),
                             "_days": ds})
            stages.append({"key": r.key, "label": r.label, "sub": r.sub, "n": len(cols) - n0, "_days": r.days})
        stages = [x for x in stages if x["n"]]
        for m in managers:
            names = list(src.next_av.rosters.get(m, []))
            il = src.next_av.il.get(m) or {}
            by = {q["name"]: q for q in (blocks.get(m) or {}).get("players", [])}
            rows = []
            for n in sorted(names, key=lambda n: (n in il, -float(info[n].get("proj_fppg", 0.0)), n)):
                p = by.get(n)
                rows.append({"name": n, "card": (p or {}).get("card") or card_of(n), "il": n in il,
                             "cells": [str(src.player_games(n, c["_days"])) for c in cols]})
            teams[m]["playoffs"] = {
                "stages": [{k: v for k, v in x.items() if not k.startswith("_")} for x in stages],
                "cols": [{k: v for k, v in c.items() if not k.startswith("_")} for c in cols],
                "rows": rows, "team": [rng(*src.team(m, c["_days"]).starts) for c in cols],
                "stage_team": [rng(*src.team(m, x["_days"]).starts) for x in stages],
                "chip": f"Wk {cols[0]['w']}" + (f"{NDASH}{cols[-1]['w']}" if len(cols) > 1 else ""),
                "note": ("Rosters as they stand now; a lot can change. Weeks "
                         f"{sw['semis'][0]}{NDASH}{sw['finals'][1]} count only for the two teams in each "
                         "series.")}                                   # HC1 T14; R2b: the config's weeks
    sched = {"weeks": [{k: v for k, v in x.items() if not k.startswith("_")} for x in weeks],
             "open": open_i,
             "note": "",                              # HC1 T7: the startable InfoTip says it
             "teams": teams}
    return sched, next_week(ctx, src, week, wk, managers, team_of, today, blocks, sched)


# =============================================================================
# Matchups > Next week (s.2)
# =============================================================================

def next_week(ctx, src, week, wk, managers, team_of, today, blocks, sched) -> Optional[dict]:
    w = week + 1
    if w not in wk:
        return None                                    # after the season's last week: hidden
    days = wk[w]
    long = len(days) > 7
    # R1 (rule A.10): "Next week · Week 10", its dates as a range ("Dec 7–13")
    label = f"Next week {DOT} Week {w}" + (f" {DOT} {len(days)} days" if long else "")
    sub = date_range(days[0], days[-1])
    opp = opponents_for(ctx["data"], w, managers)
    recs = ctx["records"]
    stakes = ctx.get("stakes")
    pane_i = next((i for i, x in enumerate(sched["weeks"]) if x["w"] == w), None)
    if any(opp[m] is None for m in managers):
        after = stage_after(w)
        poss = None
        fd = (ctx.get("title_latest") or {}).get("finish_distribution")
        from .ranges import stage_weeks_cfg
        sw = stage_weeks_cfg()
        if fd and sw["semis"][0] <= w <= sw["semis"][1]:
            poss = {"text": "Semifinals: 1 v 4 and 2 v 3, seeded by the regular-season standings. Each team's "
                            "chance of each seed, from the title-odds simulation:",
                    "rows": [{"m": m,
                              "cells": [chance1(fd[m][str(k)]) for k in range(1, len(managers) + 1)]}
                             for m in managers],
                    "cols": [f"#{k}" for k in range(1, len(managers) + 1)]}
        return {"week": w, "label": label, "sub": sub, "cards": [],
                "unknown": {"text": f"Opponent set after Week {after}.", "poss": poss},
                "note": "Next week's matchups are set by the results still to come."}
    cards, done = [], set()
    # S7 (hub_v2/tones): every card's numbers against the four teams' mean for next week
    tc = tones.config()
    nt = {x: src.team(x, days) for x in managers}
    wt = {"starts": tones.tone_week("starts", {x: nt[x].starts for x in managers}, managers, tc,
                                    {x: rng(*nt[x].starts) for x in managers}),
          "light": tones.tone_week("light", {x: nt[x].light_days for x in managers}, managers, tc),
          "over": tones.tone_week("over", {x: nt[x].over_days for x in managers}, managers, tc)}
    for m in managers:
        o = opp[m]
        if m in done:
            continue
        done |= {m, o}
        sides = []
        for s in (m, o):
            t = nt[s]
            inj, chips = [], []
            av = src.next_av
            il = av.il.get(s) or {}
            by = {p["name"]: p for p in (blocks.get(s) or {}).get("players", [])}
            for n in av.rosters.get(s, []):
                tg = _tags(by[n]) if n in by else ""
                gdays = [d for d in days if av.has_game(n, d)]
                missed = sum(1 for d in gdays if not av.plays(n, d))
                if n in il:
                    inj.append(f"{n} ({tg or 'IL slot'})")
                    chips.append({"text": f"{_last(n)} {DOT} IL" + _back(by.get(n)), "full": n})
                elif gdays and missed:
                    inj.append(f"{n} ({tg + ' ' + DOT + ' ' if tg else ''}out {missed} of {len(gdays)} games)")
                    chips.append({"text": f"{_last(n)} {DOT} " + _tagword(by.get(n))
                                  + f"out {missed} of {len(gdays)}" + _back(by.get(n)), "full": n})
            lo = [x for x in ((f"{t.light_days} light" if t.light_days else ""),
                              (f"{t.over_days} overflow" if t.over_days else "")) if x]
            sides.append({"m": s, "team": team_of.get(s, s), "record": recs.get(s, ""),
                          "out_n": str(len(inj)),             # R1: the card's Out or IL tile
                          "starts": rng(*t.starts), "games": rng(*t.games), "light": str(t.light_days),
                          "over": str(t.over_days), "injuries": inj,
                          # 5e (Nick's note 1): the card's chips (3, then "+N more") and day counts
                          "chips": chips[:CHIPS_SHOWN], "more": (f"+{len(chips) - CHIPS_SHOWN} more"
                                                                 if len(chips) > CHIPS_SHOWN else ""),
                          "days": f" {DOT} ".join(lo),
                          # S7: the card's starts, light and overflow, toned (both counts shown)
                          "tones": {k: wt[k][s] for k in ("starts", "light", "over")}})
        look = None
        if stakes is not None:
            row = (((stakes.get("teams") or {}).get(m) or {}).get("regular_season") or {}).get(str(w)) or \
                  (((stakes.get("teams") or {}).get(m) or {}).get("playoffs") or {}).get(str(w))
            if row is not None:
                n_all = int(row["n_win"]) + int(row["n_loss"]) + int(row.get("n_tie") or 0)
                if n_all <= 0:
                    raise ScheduleError(f"stakes.json has no iterations for {m} in week {w}")
                pa = 100.0 * int(row["n_win"]) / n_all
                mm = float(row["margin_mean"])
                fav = m if mm >= 0 else o
                pb_ = 100.0 * int(row['n_loss']) / n_all
                # R1: the card's Early spread (the early look's own margin, as a spread) and its
                # Moneyline (the engine's one conversion, simulator_betting.probability_to_american_odds)
                from ..simulator_betting import probability_to_american_odds as _ml
                from ..hub_state import _odds
                mg = printed1(abs(mm))                                 # DEC1: one decimal
                ta, tb = chance_pair(pa, pb_)                          # E28: they add to 100 as printed
                look = {"win_a": ta, "win_b": tb, "bar_a": f"{pa:.1f}%",
                        "spread": f"{fav} {signed1(-mg)}" if mg else "Pick\u2019em",
                        "ml": f"{_odds(_ml(pa / 100.0))} / {_odds(_ml(pb_ / 100.0))}",
                        "margin": f"{fav} by {num1(abs(mm))}",
                        # 5e: the card's one line (manager names, as Last week's "Final: Marcus by 158")
                        "line": f"Early look: {fav} by {num1(abs(mm))} {DOT} {ta if fav == m else tb}",
                        "run": _clock(stakes["as_of"])}                 # HC1 M6: no method line
        cards.append({"id": f"n{w}-{len(cards)}", "route": f"matchups/next/{len(cards)}",
                      "a": sides[0], "b": sides[1], "look": look, "pane": pane_i})
    return {"week": w, "label": label, "sub": sub, "cards": cards, "unknown": None,
            "early": "Early look \u2014 the line is set at Monday's close.",
            # 5e: the section's one note: the early look, the simulation's run, the rosters
            # HC1 M4: the head note, short; M5: the rest is the next_week InfoTip's
            "head_note": " ".join(x for x in ("Early look: the line is set at Monday's close.",
                                              pending_short(ctx.get("pending_note"))) if x),
            "note": pending_short(ctx.get("pending_note"))}


def pending_short(note) -> str:
    """HC1 M4: the short form of hub_state.next_week_availability's note:
    "Counts pending moves: N." (its opening and the checklist's lines go),
    nothing when none is pending; a part that cannot apply stays (a warning)."""
    note = str(note or "").strip()
    cant = ""
    if " Pending parts that cannot apply: " in note:
        note, cant = note.split(" Pending parts that cannot apply: ", 1)
        cant = "Pending parts that cannot apply: " + cant
    main = note
    if note.startswith("As rosters stand today"):
        main = ""
    elif note.startswith("As rosters stand with pending moves"):
        if "(" in note and note.endswith(").") :
            n = len([x for x in note[note.index("(") + 1:-2].split("; ") if x.strip()])
            main = f"Counts pending moves: {n} move" + ("" if n == 1 else "s") + "."
        else:
            what = note.split(":", 1)[1].strip().rstrip(".") if ":" in note else ""
            what = what[:-len(" applied")] if what.endswith(" applied") else what
            main = "Counts pending moves" + (f": {what}." if what else ".")
    return " ".join(x for x in (main, cant) if x)


CHIPS_SHOWN = 3


def _last(name: str) -> str:
    return name.split(" ", 1)[1] if " " in name else name


def _back(p: Optional[dict]) -> str:
    """ " . back Dec 14" from his status chips (the injury entry's date), or ""."""
    for t in (p or {}).get("tags") or []:
        x = str(t.get("text") or "")
        if t.get("kind") in ("out", "il") and "back " in x:
            return f" {DOT} " + hub_words("back " + x.split("back ", 1)[1])
    return ""


def _tagword(p: Optional[dict]) -> str:
    """His Yahoo tag ("O", "Q", "D", "OFS") and a dot, or ""."""
    for t in (p or {}).get("tags") or []:
        x = str(t.get("text") or "")
        if t.get("kind") in ("out", "q"):
            w = x.split(",")[0].strip()
            w = {"out": "O"}.get(w.lower(), w)
            if w in ("O", "Q", "D", "OFS", "GTD", "DTD"):
                return f"{w} {DOT} "
    return ""


def _clock(iso: str) -> str:
    dt = datetime.fromisoformat(iso)
    h = dt.strftime("%I").lstrip("0") or "12"
    return f"{dmd(dt.date())} {h}:{dt.strftime('%M')} {dt.strftime('%p')}"
