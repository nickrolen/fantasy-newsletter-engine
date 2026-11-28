"""
tests/hub_ag3a_fixture.py -- AG3a Part B (Wk 8 and Wk 9 as chat-claim plans):
tests/hub_ac1_fixture's advice on the made-up league (Tue 11-24, week 6, after
Monday's close: the move's first week is 7, a 14-day week), with the two
single weeks after it as CLAIM WEEKS. Every string is advice_live's own; the
day strips are counted by the real range source. Made-up names only.

    Marcus  Wk 8: one claim, dropping the player Balanced adds for week 7 (a
            one-week pickup, then the next); Jordan's advice names the same
            add (the "may claim him first" line). Wk 9: a two-claim plan.
    Tyler   Wk 8: NO WEEK-7 ADD LEFT (the line, not a move). Wk 9: noise.
    Dana    Wk 8: a claim whose add is in two Balanced plans ("Also wanted
            by", and the line). Wk 9: noise.
    Jordan  no adds this week, three in week 7: Wk 8 is a claim on his roster
            as it stands (no earlier move: the strip is Team > Schedule's own).
            Wk 9: noise.
    Wk 11 stays a far goal (a move made now), in the "A week" list.

    advice()        advice_latest.json with the claim weeks
    advice_view(p)  p["v2"]["market"]["advice"] rebuilt on the world
"""

from __future__ import annotations

from datetime import date

import hub_5d2_world as W
import hub_ac1_fixture as AC1
import hub_v2_market_fixture as MF
from modules import advice_goals as ag
from modules import advice_live as al

advice_view = AC1.advice_view
AS_OF = "2026-11-25T00:04:00-08:00"
AS_OF_TEXT = "As of 12:04 AM."


def _goal(k: int) -> "ag.Goal":
    return ag.Goal(f"week:{k}", f"Wk {k}", f"Week {k}", (k,), ag.NIGHTLY, "wins", claim=True)


def _hz(k: int, wk: dict) -> dict:
    joins = wk[k][0]
    return {"kind": "chat", "label": f"Chat move (effective {al._md(joins)})", "weeks": [k, k + 1],
            "effective": joins.isoformat(), "budget_week": k - 1, "closes": AC1.HZ["closes"]}


def _cstep(k: int, wk: dict, m: str, add, drop, target, title, n: int, i: int, *, also=(), risk=()) -> dict:
    hz = _hz(k, wk)
    opps = {str(k): AC1.opp(m, k), str(k + 1): AC1.opp(m, k + 1)}
    d = MF._move(add, drop, (target, 0.4 * target), (900 * target, 300 * target), (12 * target, 4 * target), title)
    d["text"] = {"move": al.move_text(d), "reason": al.reason_text(d, hz),
                 "v2": al.v2_texts(d, hz, opps, show_title=True)}
    d.update(step=i, target=target, target_pts=round(900 * target, 3), weeks={str(k): 0.5 + target},
             dwp_weeks={str(k): target}, also_wanted_by=list(also),
             claim_risk={"by": list(risk), "text": al.claim_risk_text(list(risk))} if risk else None)
    return d


def _entry(k: int, wk: dict, m: str, vs: str, plan=(), *, left: int = 3, balanced_adds=()) -> dict:
    g = _goal(k)
    joins = wk[k][0]
    e = {"key": g.key, "target": "wins", "vs_balanced": vs, "plan": list(plan), "stop": "pat", "note": "",
         "gain": sum(d["target"] for d in plan) if plan else 0.0, "se": 0.01, "bar": 0.01 * (k - 6), "cost": None,
         "as_of": AS_OF, "refresh": "nightly", "opponent": AC1.opp(m, k),
         "claim": {"week": k, "budget_week": k - 1, "adds_left": left, "balanced_adds": list(balanced_adds),
                   "title_odds": plan[0]["title_odds"] if plan else None, "joins": joins.isoformat(),
                   "head": al.claim_head(k, joins), "horizon": _hz(k, wk), "days_before": len(wk[k - 1]),
                   "balanced_same_week": False}}       # Balanced's chat move spends week 6's adds
    e["texts"] = al.goal_texts(e, g)
    e["texts"]["as_of"] = AS_OF_TEXT
    return e


def names() -> dict:
    """The made-up players the claims move (the world's own free agents and rosters)."""
    wd = AC1.world()
    w, N = wd["w"], wd["names"]
    act = {m: [n for n in w["next_av"].rosters[m] if n not in (w["next_av"].il.get(m) or {})] for m in W.MGRS}
    fa = w["fa"]
    return {"w": w, "N": N, "act": act, "fa": fa,
            "m8_add": fa[6], "m8_drop": N["m_add1"],                 # drops Balanced's week-7 pickup
            "m9_add1": fa[2], "m9_drop1": act["Marcus"][-1], "m9_add2": fa[1], "m9_drop2": act["Marcus"][-4],
            "d8_add": fa[7], "d8_drop": act["Dana"][-1],
            "j8_add": fa[6], "j8_drop": act["Jordan"][-1]}


def advice() -> dict:
    """AC1's advice, its goals with Wk 8 and Wk 9 as claim weeks."""
    adv = AC1.advice()
    x = names()
    wk = x["w"]["wk_dates"]
    g = adv["goals"]
    g["claim_weeks_public"] = True
    M = g["managers"]
    bal = {m: [d["add"] for d in (adv["managers"][m].get("plan") or [])] for m in W.MGRS}
    M["Marcus"]["week:8"] = _entry(8, wk, "Marcus", "claim", [
        _cstep(8, wk, "Marcus", x["m8_add"], x["m8_drop"], 0.049, 0.008, 1, 1, risk=["Jordan"])],
        balanced_adds=bal["Marcus"])
    M["Marcus"]["week:9"] = _entry(9, wk, "Marcus", "claim", [
        _cstep(9, wk, "Marcus", x["m9_add1"], x["m9_drop1"], 0.085, 0.012, 2, 1),
        _cstep(9, wk, "Marcus", x["m9_add2"], x["m9_drop2"], 0.052, 0.006, 2, 2)], balanced_adds=bal["Marcus"])
    M["Tyler"]["week:8"] = _entry(8, wk, "Tyler", "no_adds", left=0, balanced_adds=bal["Tyler"])
    M["Tyler"]["week:9"] = _entry(9, wk, "Tyler", "noise", balanced_adds=bal["Tyler"])
    M["Dana"]["week:8"] = _entry(8, wk, "Dana", "claim", [
        _cstep(8, wk, "Dana", x["d8_add"], x["d8_drop"], 0.031, 0.004, 1, 1, also=["Marcus", "Tyler"],
               risk=["Marcus", "Tyler"])])
    M["Dana"]["week:9"] = _entry(9, wk, "Dana", "noise")
    M["Jordan"]["week:8"] = _entry(8, wk, "Jordan", "claim", [
        _cstep(8, wk, "Jordan", x["j8_add"], x["j8_drop"], 0.027, 0.003, 1, 1, risk=["Marcus"])])
    M["Jordan"]["week:9"] = _entry(9, wk, "Jordan", "noise")
    picker = []
    for p in g["goals"]:
        if p["key"] == "week:9":
            continue                                   # AC1's far Wk 9 is a claim week now
        picker.append({**p, "claim": False})
        if p["key"] == "ros":
            for k in (8, 9):
                gk = _goal(k)
                picker.append({"key": gk.key, "chip": gk.chip, "sub": gk.sub, "weeks": [k], "near": False,
                               "refresh": gk.refresh, "target": "wins", "long_weeks": [], "public": True,
                               "claim": True,
                               "intro": al.claim_intro(gk, wk[k][0], len(wk[k - 1])) + f" {AS_OF_TEXT}"})
    g["goals"] = picker
    return adv
