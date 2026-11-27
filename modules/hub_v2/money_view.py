"""
hub_v2/money_view.py -- League > Money (MV1; claude/HANDOFF_MV1_MONEY_VIEW_
2026-11-27.md, the design claude/MONEY_VIEW_MOCK_2026-11-27.md): where each
manager's money stands this season, both pots, and the regular-season finish.
4d took the projected-finish table and Money and Exposure out of the
newsletter; this is their home.

ENGINE SIDE. Every string the view shows is made here, from the latest
title-odds run (output/title_odds_latest.json): its "ledger" block (title_odds_
run.ledger_block, the nightly's pass through the Cup), its finish distribution
and expected records, its as-of. The view joins a manager to his team mark;
the page prints. Nothing is computed there.

    build(latest) -> money        pure: the same run gives the same strings
    build_soft(latest) -> money   SOFT: a failure is {"error": why} and the
                                  segment says so in one line; the run row
                                  says "Money view couldn't update: ..."
                                  (data.soft_notes); the run never fails

money (payload v2.league.money, its own encrypted part when published):
  error, why    one line each, or ""; why: the run was not priced through the Cup
  as_of         when the numbers were priced, by which run, from how many seasons
  prizes        the three prizes, one line each, from the config's payouts
                (money.table), never hard-coded
  cards         a card per manager, by expected net (both pots): the net, the
                eight outcomes' chances as bars (one tap: every outcome with its
                dollars, its words and its chance), the most likely outcome in
                words, and three tiles (the regular-season pot, the playoff pot,
                the Cup), each settled when the arithmetic says so
  finish        P(1st..4th) as a heatmap, with expected wins, and one note
  check         the numbers behind the strings (expected nets, each outcome's
                chance): never printed; the publish check proves them

THE LANGUAGE RULE (LEAGUE_RULES): every dollar line names its pot and its
window (each line is marked data-mline, and the publish check holds each to
claim_check's pot and window words); never "safe", "certain" or
"guaranteed"; money and the 6th keeper are never added together (the Cup
tile carries no dollar, and no line sums them).
"""

from __future__ import annotations

from datetime import datetime
from typing import Optional

MINUS = "−"
NDASH = "–"
FORBIDDEN = ("safe", "certain", "guaranteed")       # the Language rule: never in this view


class MoneyViewError(RuntimeError):
    pass


def _usd(v) -> str:
    """+$180, −$90, $0 (whole dollars)."""
    from ..money import dollars
    return dollars(int(round(float(v))))


def _amt(v) -> str:
    """$180 (no sign)."""
    return f"${abs(int(v)):,}"


def pct(p: float) -> str:
    """A chance as a whole percent; never 0% or 100% unless it is exactly so
    in the sample (a sampled 100% is still not a proof: the tiles say settled
    only from the arithmetic)."""
    x = float(p) * 100.0
    if x <= 0.0:
        return "0%"
    if x >= 100.0:
        return "100%"
    if x < 0.5:
        return "<1%"
    if x >= 99.5:
        return ">99%"
    return f"{int(x + 0.5)}%"                     # half up: 0.5% is 1%, never a 0% that is not zero


def _weeks(w) -> str:
    return f"weeks {int(w[0])}{NDASH}{int(w[1])}"


def _ord(n: int) -> str:
    return {1: "1st", 2: "2nd", 3: "3rd", 4: "4th"}.get(int(n), f"{int(n)}th")


def _ords(places) -> str:
    w = [_ord(p) for p in places]
    return w[0] if len(w) == 1 else ", ".join(w[:-1]) + " and " + w[-1]


def _as_of(latest: dict) -> str:
    from ..league_clock import league_tz
    from ..hub_state import _clock_text
    at = datetime.fromisoformat(str(latest["as_of"])).astimezone(league_tz())
    n = int(latest["num_simulations"])
    return (f"Priced {_clock_text(at)} by the {latest['kind']} run, from {n:,} simulated seasons. "
            "Nothing is re-priced while games are on.")


def prizes(blk: dict) -> list:
    """The three prizes, a line each, from the block's payouts and windows."""
    rs, po = blk["payouts"]["regular_season"], blk["payouts"]["playoffs"]
    win = blk["windows"]
    payers = {}
    for k in ("2", "3", "4"):
        if rs[k] < 0:
            payers.setdefault(-rs[k], []).append(int(k))
    if rs["1"] <= 0 or not payers:
        raise MoneyViewError(f"the regular-season payouts {rs} have no winner or no payer")
    paid = "; ".join(f"{_amt(a)} each from {_ords(ps)}" if len(ps) > 1 else f"{_amt(a)} from {_ords(ps)}"
                     for a, ps in sorted(payers.items(), reverse=True))
    even = [int(k) for k in ("2", "3", "4") if rs[k] == 0]
    reg = (f"{_amt(rs['1'])} to the League Champion, {paid}"
           + (f"; {_ords(even)} neither pays nor collects" if even else "")
           + f". Decided after week {win['regular_season'][1]}.")
    if po["champion"] <= 0 or po["semifinal_loser"] >= 0:
        raise MoneyViewError(f"the playoff payouts {po} have no winner or no semifinal payer")
    p_paid = f"{_amt(po['semifinal_loser'])} from each semifinal loser"
    if po["runner_up"] < 0:
        p_paid += f", {_amt(po['runner_up'])} from the runner-up"
    p_even = "; the runner-up neither pays nor collects" if po["runner_up"] == 0 else ""
    pl = (f"{_amt(po['champion'])} to the Playoff Champion, {p_paid}{p_even}. Semifinals "
          f"{_weeks(win['semifinals'])}, the final {_weeks([win['semifinals'][1] + 1, win['playoffs'][1]])}.")
    k = blk["keepers_next"]
    cup = (f"No money: the winner gets a {_ord(k['cup_winner'])} keeper next season ({k['season']}; the others "
           f"keep {k['base']}). Seeded on points over weeks 1{NDASH}{win['playoffs'][1]}, played {_weeks(win['cup'])}.")
    return [{"k": "regular", "h": "Regular-season pot", "t": reg},
            {"k": "playoffs", "h": "Playoff pot", "t": pl},
            {"k": "cup", "h": "The Cup", "t": cup}]


def _tiles(m: dict, blk: dict) -> list:
    rs, po = blk["payouts"]["regular_season"], blk["payouts"]["playoffs"]
    win = blk["windows"]
    pay_rs = sorted({-rs[k] for k in ("3", "4") if rs[k] < 0})
    if len(pay_rs) != 1:
        raise MoneyViewError(f"3rd and 4th pay different amounts ({rs}): the tile has no one line for that")
    st = m["settled"]
    # the regular-season pot
    head, w = "Regular-season pot", _weeks(win['regular_season'])
    if st["regular_season"] is not None:
        v = st["regular_season"]
        what = (f"collects {_amt(v)}" if v > 0 else f"pays {_amt(v)}" if v < 0 else "neither pays nor collects")
        reg = {"h": head, "w": w, "lines": [f"Settled: {what}"], "settled": True}
    else:
        reg = {"h": head, "w": w, "lines": [f"Collects {_amt(rs['1'])}: {pct(m['p_league_champion'])}",
                                    f"Pays {_amt(pay_rs[0])}: {pct(m['p_pays_league_pot'])}"], "settled": False}
    # the playoff pot
    head, w = "Playoff pot", _weeks(win['playoffs'])
    v = st["playoffs"]
    if v is not None:
        if v == po["champion"] and m["exact"]["playoff_champion"] == "clinched":
            what = f"Playoff Champion, collects {_amt(v)}"
        elif m["exact"]["playoff_pot"] == "will_pay":
            what = f"lost his semifinal, pays {_amt(v)}"
        else:
            what = "lost the final, " + (f"pays {_amt(v)}" if v < 0 else "neither pays nor collects")
        pl = {"h": head, "w": w, "lines": [f"Settled: {what}"], "settled": True}
    elif st["won_semifinal"]:
        pl = {"h": head, "w": w, "lines": ["Won his semifinal: pays nothing" if po["runner_up"] >= 0 else
                                   f"Won his semifinal: pays {_amt(po['runner_up'])} only if he loses the final",
                                   f"Collects {_amt(po['champion'])} in the final: {pct(m['p_playoff_champion'])}"],
              "settled": False}
    else:
        pl = {"h": head, "w": w, "lines": [f"Collects {_amt(po['champion'])}: {pct(m['p_playoff_champion'])}",
                                   f"Pays {_amt(po['semifinal_loser'])}: {pct(m['p_pays_playoff_pot'])}"],
              "settled": False}
    # the Cup: a keeper, never a dollar
    k = blk["keepers_next"]
    head, w = "Cup", _weeks(win['cup'])
    cup_x = m["exact"]["cup_champion"]
    if cup_x == "clinched":
        cup = {"h": head, "w": w, "lines": [f"Won the Cup: a {_ord(k['cup_winner'])} keeper in {k['season']}", "No money"],
               "settled": True}
    elif cup_x == "eliminated":
        cup = {"h": head, "w": w, "lines": [f"Out of the Cup: keeps {k['base']} in {k['season']}", "No money"],
               "settled": True}
    else:
        cup = {"h": head, "w": w, "lines": [f"{_ord(k['cup_winner'])} keeper in {k['season']}: {pct(m['p_sixth_keeper_next_season'])}",
                                    "No money"], "settled": False}
    return [reg, pl, cup]


def _card(name: str, m: dict, blk: dict, n_sims: int) -> dict:
    outs = blk["outcomes"]
    dist = m["distribution"]
    ps = [float(dist[str(o["net"])]) for o in outs]
    top = max(ps)
    if top <= 0:
        raise MoneyViewError(f"{name} has no outcome with a chance")
    likely = outs[ps.index(top)]
    exp = _usd(m["expected"])
    bars = [{"v": _usd(o["net"]), "p": pct(p), "h": f"{(p / top) * 100.0:.1f}%",
             "z": p <= 0.0, "top": o is likely} for o, p in zip(outs, ps)]
    rows = [{"v": _usd(o["net"]), "t": o["text"], "p": pct(p)} for o, p in zip(outs, ps)]
    st = m["settled"]
    if st["regular_season"] is not None and st["playoffs"] is not None:     # both pots settled: say so
        from ..money import way_text
        rs, po = blk["payouts"]["regular_season"], blk["payouts"]["playoffs"]
        net = st["regular_season"] + st["playoffs"]
        way = [dict(w, places=[p for p in w["places"] if rs[str(p)] == st["regular_season"]])
               for o in outs for w in o["ways"]
               if po[w["playoffs"]] == st["playoffs"] and any(rs[str(p)] == st["regular_season"] for p in w["places"])]
        if len(way) != 1 or abs(float(dist[str(net)]) - 1.0) > 1e-9:
            raise MoneyViewError(f"{name}'s pots are settled at {net} but the outcomes or the sample disagree")
        likely_line = f"Settled, regular season and playoffs together: {way_text(way[0])}, {_usd(net)}."
    else:
        likely_line = (f"Most likely, regular season and playoffs together: {likely['text']}, "
                       f"{_usd(likely['net'])} ({pct(top)}).")
    return {
        "m": name,
        "net": exp,
        "net_sub": "expected, both pots, this season",
        "bars_label": (f"{name}'s chance of each net, both pots (regular season and playoffs). "
                       "Tap for every way his season can end."),
        "bars": bars,
        "likely": likely_line,
        "rows_head": "Every way his season can end, both pots: the regular season and the playoffs",
        "rows": rows,
        "rows_note": (f"Expected {exp} across both pots (regular season and playoffs): an average over the "
                      f"{n_sims:,} simulated seasons, not a forecast of any one."),
        "tiles": _tiles(m, blk),
    }


def _lvl(p: float) -> str:
    """A finish cell's heat: 0 none, 1-4 the design system's sequential ramp."""
    return "0" if p < 0.005 else "1" if p < 0.15 else "2" if p < 0.35 else "3" if p < 0.6 else "4"


def finish(latest: dict, blk: dict, managers: list) -> dict:
    fd, er = latest.get("finish_distribution"), latest.get("expected_record")
    if not isinstance(fd, dict) or not isinstance(er, dict):
        raise MoneyViewError("the title-odds run has no finish distribution or expected records")
    for m in managers:
        if m not in fd or m not in er:
            raise MoneyViewError(f"the title-odds run has no finish or expected record for {m}")
        if sorted(fd[m]) != ["1", "2", "3", "4"]:
            raise MoneyViewError(f"{m}'s finish distribution has places {sorted(fd[m])}, not 1-4")
    order = sorted(managers, key=lambda m: (-float(er[m][0]), managers.index(m)))
    rows = []
    for m in order:
        cells = [{"t": pct(float(fd[m][str(k)]) / 100.0), "b": _lvl(float(fd[m][str(k)]) / 100.0)}
                 for k in (1, 2, 3, 4)]
        w, l, t = (float(x) for x in er[m])
        rows.append({"m": m, "cells": cells, "wins": f"{w:.1f}"})
    win = blk["windows"]["regular_season"] if blk else None
    seeds = _seed_text()
    n = int(latest["num_simulations"])
    note = ("The regular-season finish" + (f" ({_weeks(win)})" if win else "")
            + f" decides the regular-season pot, the bracket ({seeds}) and next year's draft order (4th picks "
            f"first). Exp. W: expected wins. From {n:,} simulated seasons.")
    return {"head": ["1st", "2nd", "3rd", "4th"], "wins_head": "Exp. W", "rows": rows, "note": note}


def _seed_text() -> str:
    from ..data_loader import CURRENT_SEASON
    from ..season_sim import _seed_pairs
    from ..simulator_playoff_odds import SEMIFINAL_ROUND
    pairs = _seed_pairs(CURRENT_SEASON, "playoffs", SEMIFINAL_ROUND)
    return " and ".join(f"{a} v {b}" for a, b in pairs)


def build(latest: dict, managers: list) -> dict:
    """League > Money from a title-odds run's payload. RAISES MoneyViewError
    on a missing or malformed input (build_soft catches it)."""
    if not isinstance(latest, dict):
        raise MoneyViewError("the latest title-odds run was not read")
    blk = latest.get("ledger", "absent")
    if blk == "absent":
        raise MoneyViewError("the latest title-odds run carries no ledger (priced before MV1): it is written "
                             "from the next nightly run")
    base = {"error": "", "why": "", "as_of": _as_of(latest), "prizes": [], "cards": [], "finish": None,
            "check": None}
    if blk is None:
        base["why"] = (f"The money needs a run priced through the Cup; the latest ({latest['kind']}) was priced "
                       f"through the {latest.get('through')} only.")
        base["finish"] = finish(latest, None, managers)
        return base
    if blk.get("error"):
        raise MoneyViewError(f"the run's ledger failed its checks: {blk['error']}")
    ms = blk["managers"]
    if sorted(ms) != sorted(managers):
        raise MoneyViewError(f"the ledger's managers {sorted(ms)} are not the league's {sorted(managers)}")
    n = int(latest["num_simulations"])
    order = sorted(managers, key=lambda m: (-float(ms[m]["expected"]), managers.index(m)))
    base.update(prizes=prizes(blk), cards=[_card(m, ms[m], blk, n) for m in order],
                finish=finish(latest, blk, managers),
                check={"outcomes": [int(o["net"]) for o in blk["outcomes"]],
                       "expected": {m: float(ms[m]["expected"]) for m in managers},
                       "dist": {m: {k: float(v) for k, v in ms[m]["distribution"].items()} for m in managers}})
    _language(base)
    return base


def _strings(x):
    if isinstance(x, str):
        yield x
    elif isinstance(x, dict):
        for k, v in x.items():
            if k != "check":
                yield from _strings(v)
    elif isinstance(x, list):
        for v in x:
            yield from _strings(v)


def _language(money: dict) -> None:
    """The Language rule, at build time: no "safe", "certain" or
    "guaranteed" in any string (the publish check holds the published text
    to the pot and window words, line by line)."""
    import re
    rx = re.compile(r"\b(?:" + "|".join(FORBIDDEN) + r")\b", re.I)
    for s in _strings(money):
        if rx.search(s):
            raise MoneyViewError(f"the Language rule: {s!r}")


def build_soft(latest: Optional[dict], managers: list) -> dict:
    try:
        return build(latest, managers)
    except Exception as e:                       # noqa: BLE001 -- soft: the segment and the run row say why
        return {"error": f"{type(e).__name__}: {e}".splitlines()[0][:400], "why": "", "as_of": "",
                "prizes": [], "cards": [], "finish": None, "check": None}
