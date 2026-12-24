"""
hub_v2/pcard.py -- PC1 (claude/HANDOFF_PC1_PLAYER_CARD_2026-12-02.md): the
player card's new data. Engine side; the card view (card.py) formats it and
page_players.card_html prints it.

THE SCHEDULE TAB (schedule; built with the payload, hub_state, where the one
range source lives): his games day by day over the next three fantasy weeks
(this week in full, its days before today marked past), and for each manager
how he'd fit that team on each day:

  not on that team   ranges.move_days(src, avail, m, [], {"add": him}, days):
                     the move's own day_fill on the roster with him added,
                     no drop -- Advice's starts rule (ranges.move_starts is
                     the same rows summed). "s" (a start: delta > 0, an open
                     seat he can fill), "o" (he plays but adds no start: only
                     if that team benches someone), "q" (a Q tag's next game:
                     the sure fill doesn't count him), "x" (a game he's out
                     for), "j" (a game before he could join: the join day is
                     hub_state.free_agent_columns' "join", rule 7; a trade
                     takes effect the same Monday, rule 13), "n" (a free
                     agent whose games the free agents' Availability
                     can't count, or with no Yahoo projection to seat
                     him by: no fit, no +M).
                     The week's "+M" is the sum of the deltas: move_starts.
  on that team       Team > Schedule's own fill, src.day(m, d): "s" when he
                     is in the day's starters (the hi fill, the Next starts
                     rule, src.player_starts), "o" when he plays but sits
                     (overflow or positions), "i" (a game while he's in an IL
                     slot), "x" (out). The week's M is src.player_starts.
  every team         "p" a past day with a game; "" no game.

  {key: {"weeks": [{"w", "days": [[iso, opp, b2b]]}],
         "fit": {manager: {"c": one fit letter per day (all weeks, in
                 order; "-" for no letter), "m": [M per week], "own": bool}}}}

THE KEEPER CARDS (race, likes; built with the card views, from the payload):
  race    every player on a team in the roster's keep order (rosters[m].orders
          ["keep"], the same order the card's "N of M on Team" rank reads) with
          his keep string and bar width (teams[m].roster.keep_w) and the
          team's keeper line (teams[m].roster.keep_line, keepability_v3.
          line_for: the rules' keeper count while the Cup is undecided).
  likes   players league-wide within +-1 year of his age and +-3 OVR (once
          widened to +-2 and +-5 when fewer than 2 others), up to 4 others,
          the closest by OVR then POT; shown by keep chance, free agents last.
"""

from __future__ import annotations

from datetime import date, timedelta
from typing import Dict, List, Optional, Sequence

DASH = "\u2014"
LIKE_BANDS = ((1, 3), (2, 5))         # (years, OVR): the band, then the one widening
LIKE_OTHERS = 4
LIKE_MIN = 2
RACE_SHOW = 8


class PCardError(RuntimeError):
    """A card input is missing or inconsistent; named."""


# =============================================================================
# the Schedule tab
# =============================================================================

def card_weeks(week: int, wk_dates: Dict[int, list], n: int = 3) -> List[int]:
    """This fantasy week and the next n-1 that exist."""
    return [w for w in range(int(week), int(week) + n) if w in wk_dates]


def _iso(d) -> str:
    return d.isoformat() if isinstance(d, date) else str(d)[:10]


def schedule(src, fa_av, entries: Sequence[dict], managers: Sequence[str], today: date,
             join_day: Optional[date], opp_of: Dict[str, Dict[str, str]], weeks: Sequence[int] = None) -> dict:
    """The Schedule tab's data (the module docstring) for each entry
    {"key", "name", "kind": "rostered" | "fa", "m", "nba"}. src: the one range
    source (ranges.Source); fa_av: the free agents' Availability (None: no
    free agent is counted); opp_of: players.schedule_opponents' {team: {iso:
    opp}}. A free agent outside fa_av gets his games and no fit."""
    from . import ranges
    weeks = list(weeks) if weeks is not None else card_weeks(src.week, src.wk_dates)
    days = [d for w in weeks for d in src.wk_dates[w]]
    out = {}
    for e in entries:
        team = e.get("nba") or ""
        team = "" if team == DASH else team
        tdates = set(src.av.team_dates.get(team) or ()) if team else set()
        opp = opp_of.get(team) or {}
        game = {d: d in tdates for d in days}
        wk_out = []
        for w in weeks:
            row = []
            for d in src.wk_dates[w]:
                o = (opp.get(_iso(d)) or "TBD") if game[d] else ""
                b2b = bool(game[d] and (d - timedelta(days=1)) in tdates)
                row.append([_iso(d), o, b2b])
            wk_out.append({"w": int(w), "days": row})
        fit = {}
        for m in managers:
            own = e["kind"] == "rostered" and e.get("m") == m
            if own:
                letters, mm = _own_fit(src, e["name"], m, weeks, game, today)
            else:
                avail = None
                if e["kind"] == "fa":
                    inf = (fa_av.info.get(e["name"]) or {}) if fa_av is not None else {}
                    # a free agent with no Yahoo projection (the reference fallback's) can't be
                    # seated by the fill: his games show, uncounted ("n"), as Advice never adds him
                    if inf.get("nba_team") and inf.get("proj_fppg") is not None:
                        avail = (fa_av, fa_av)
                else:
                    avail = (src.av, src.next_av)
                letters, mm = _add_fit(src, ranges, avail, e["name"], m, weeks, game, today, join_day)
            fit[m] = {"c": "".join(x or "-" for x in letters), "m": mm, "own": own}
        out[e["key"]] = {"weeks": wk_out, "fit": fit}
    return out


def _own_fit(src, name: str, m: str, weeks, game: dict, today: date) -> tuple:
    letters, mm = [], []
    for w in weeks:
        ahead = [d for d in src.wk_dates[w] if d >= today]
        mm.append(int(src.player_starts(m, ahead).get(name, 0)))
        for d in src.wk_dates[w]:
            if not game[d]:
                letters.append("")
            elif d < today:
                letters.append("p")
            else:
                x = src.day(m, d)
                av = src.av_on(d)
                if name in x.started:
                    letters.append("s")
                elif name in x.sure or name in x.maybe:
                    letters.append("o")
                elif name in (av.il.get(m) or {}):
                    letters.append("i")
                else:
                    letters.append("x")
    return letters, mm


def _add_fit(src, ranges, avail, name: str, m: str, weeks, game: dict, today: date,
             join_day: Optional[date]) -> tuple:
    """A player not on m's roster: ranges.move_days with him added (no drop)."""
    letters, mm = [], []
    for w in weeks:
        wd = list(src.wk_dates[w])
        can = [d for d in wd if d >= today and join_day is not None and d >= join_day and game[d]]
        rows = {}
        if avail is not None and can:
            this = [d for d in can if d <= src.this_last]
            later = [d for d in can if d > src.this_last]
            for part, fa in ((this, avail[0]), (later, avail[1])):
                if part:
                    for x in ranges.move_days(src, fa, m, [], {"add": name}, part):
                        rows[x["d"]] = (x, fa)
        tot = 0
        for d in wd:
            if not game[d]:
                letters.append("")
            elif d < today:
                letters.append("p")
            elif d not in rows:
                letters.append("n" if avail is None else "j")     # n: not countable; j: before the join day
            else:
                x, fa = rows[d]
                tot += int(x["delta"])
                if name in x["ins"]:
                    letters.append("s" if x["delta"] > 0 else "o")
                else:
                    st = fa.grid_status(name, d)
                    letters.append("q" if st == "maybe" else "" if st == "none" else "x")
        mm.append(tot)
    return letters, mm


def entries_of(rows: Sequence[dict]) -> List[dict]:
    """The Players rows that have a card, as schedule()'s entries."""
    return [{"key": z["key"], "name": z["name"], "kind": z["kind"], "m": z["m"], "nba": z["nba"]}
            for z in rows if z.get("key")]


# =============================================================================
# the Keeper tab: the team's keeper race, keepers like him
# =============================================================================

def _pct_num(s) -> Optional[float]:
    """A printed keep chance as a number, to order by: "4.3%", and share1's "<0.1%" and ">99.9%"."""
    s = str(s or "").strip()
    if not s.endswith("%"):
        return None
    try:
        return float(s[:-1].lstrip("<>"))
    except ValueError:
        return None


def race(roster_block: dict, team_v2: dict) -> dict:
    """{"line": the keeper line (an int), "order": [{"name", "card", "keep",
    "w", "rank"}] in the roster's keep order}. One source with the card's
    rank: rosters[m].orders["keep"] and teams[m].roster.keep_rank."""
    ps = roster_block["players"]
    order = roster_block["orders"]["keep"]
    ro = team_v2["roster"]
    if len(order) != len(ps) or sorted(order) != list(range(len(ps))):
        raise PCardError(f"{roster_block.get('manager')}: the keep order does not cover the roster")
    out = []
    for pos, i in enumerate(order):
        if ro["keep_rank"][i] != f"#{pos + 1}":
            raise PCardError(f"{ps[i]['name']}: keep rank {ro['keep_rank'][i]} vs the order's #{pos + 1}")
        out.append({"name": ps[i]["name"], "card": ps[i].get("card"), "keep": ps[i]["keep"],
                    "w": ro["keep_w"][i], "rank": pos + 1})
    return {"line": int(ro["keep_line"]), "order": out}


def _age(z) -> Optional[float]:
    try:
        return float(z["age"])
    except (TypeError, ValueError, KeyError):
        return None


def likes(rows: Sequence[dict], key: str) -> Optional[dict]:
    """Keepers like him (the module docstring): {"band": (years, ovr),
    "widened": bool, "lo_age", "hi_age", "lo_ovr", "hi_ovr", "rows": [row
    dicts, him included, in the shown order]}, or None (hidden: no age or
    OVR, or fewer than LIKE_MIN others even widened)."""
    me = next((z for z in rows if z.get("key") == key), None)
    if me is None or me.get("ovr_k") is None or _age(me) is None:
        return None
    a0, o0, p0 = _age(me), int(me["ovr_k"]), me.get("pot_k")
    pool = [z for z in rows if z.get("key") and z["key"] != key and z.get("ovr_k") is not None
            and _age(z) is not None]
    for i, (yy, oo) in enumerate(LIKE_BANDS):
        near = [z for z in pool if abs(_age(z) - a0) <= yy and abs(int(z["ovr_k"]) - o0) <= oo]
        if len(near) >= LIKE_MIN:
            break
    else:
        return None
    near.sort(key=lambda z: (abs(int(z["ovr_k"]) - o0),
                             abs(int(z["pot_k"]) - int(p0)) if z.get("pot_k") is not None and p0 is not None else 99,
                             z["name"]))
    pick = [me] + near[:LIKE_OTHERS]

    def order_key(z):
        k = _pct_num(z.get("keep")) if z["kind"] == "rostered" else None
        return (z["kind"] != "rostered", -(k if k is not None else -1), z["name"])
    pick.sort(key=order_key)
    return {"key": key, "band": (yy, oo), "widened": i > 0, "lo_age": int(a0 - yy), "hi_age": int(a0 + yy),
            "lo_ovr": o0 - oo, "hi_ovr": o0 + oo, "rows": pick}
