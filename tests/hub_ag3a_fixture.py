"""
tests/hub_ag3a_fixture.py -- MN1 (Nick, 12-10: "We could just ONLY suggest
moves for whatever the current week and move budget is"): tests/hub_ac1_fixture's
advice on the made-up league (Tue 11-24, week 6, after Monday's close: the
move's first week is 7, a 14-day week), with Wk 8 and Wk 9 (Wk N+1, Wk N+2:
the grid's weeks, in_grid) as MOVES MADE NOW, public like the near goals. AG3a's
chat-claim weeks are retired (this file kept its name: the tap sweep and the HC1
publish check build on it). Every string is advice_live's own; the day strips
are counted by the real range source. Made-up names only.

    Marcus  Wk 8: a move made now (it sits on the roster in week 7: its cost);
            Wk 9: AC1's made-now move.
    Tyler   Wk 8 / Wk 9: the same move as Balanced.
    Dana    noise.
    Jordan  no adds left: no chip advises a move (the calendar's line).
    Wk 11 stays a far goal (far_public), as in AC1.

    advice()        advice_latest.json with Wk 8 and Wk 9 made now
    advice_view(p)  p["v2"]["market"]["advice"] rebuilt on the world
"""

from __future__ import annotations

import hub_5d2_world as W
import hub_ac1_fixture as AC1
from modules import advice_goals as ag
from modules import advice_live as al

advice_view = AC1.advice_view
AS_OF = "2026-11-25T00:04:00-08:00"
AS_OF_TEXT = "As of 12:04 AM."
NO_ADDS = "No adds left this week · your next adds come with Mon 11-30’s window"


def _goal(k: int) -> "ag.Goal":
    return ag.Goal(f"week:{k}", f"Wk {k}", f"Week {k}", (k,), ag.NIGHTLY, "wins", in_grid=True)


def _entry(k: int, m: str, vs: str, plan=(), cost=None) -> dict:
    g = _goal(k)
    e = {"key": g.key, "target": "wins", "vs_balanced": vs, "plan": list(plan), "stop": "pat", "note": "",
         "gain": sum(d["target"] for d in plan) if plan else 0.0, "se": 0.01, "bar": 0.01 * (k - 6), "cost": cost,
         "as_of": AS_OF, "refresh": "nightly", "opponent": AC1.opp(m, k), "adds_left_priced": 2}
    e["texts"] = al.goal_texts(e, g, no_adds=NO_ADDS)
    e["texts"]["as_of"] = AS_OF_TEXT
    return e


def advice() -> dict:
    """AC1's advice, its goals with Wk 8 and Wk 9 as moves made now (MN1)."""
    adv = AC1.advice()
    N = AC1.world()["names"]
    g = adv["goals"]
    g["grid_weeks"] = [7, 8, 9]
    g["no_adds"] = NO_ADDS
    M = g["managers"]
    opps_h = {m: {"7": AC1.opp(m, 7), "8": AC1.opp(m, 8)} for m in W.MGRS}
    s8 = AC1._step(N["g_next3"], N["m_drop2"], (0.004, 0.049), (4.0, 41.0), (0.1, 1.1), 0.006, opps_h["Marcus"],
                   1, 1, target=0.049, target_pts=41.0, weeks={"8": 0.6}, dwp_weeks={"8": 0.049},
                   dstarts_weeks={"8": 1.1})
    cost8 = {"weeks": [{"week": 7, "dwp": 0.004, "dpts": 4.0, "in_goal": False, "days": 14},
                       {"week": 8, "dwp": 0.031, "dpts": 33.0, "in_goal": True, "days": 7}],
             "title_odds": 0.002, "adds": 1, "adds_balanced": 2, "holds_weeks": 1}
    M["Marcus"]["week:8"] = _entry(8, "Marcus", "different", [s8], cost8)
    M["Tyler"]["week:8"] = _entry(8, "Tyler", "same")
    M["Dana"]["week:8"] = _entry(8, "Dana", "noise")
    M["Jordan"]["week:8"] = _entry(8, "Jordan", "no_adds")
    for m in ("Tyler", "Dana", "Jordan"):
        M[m]["week:9"] = _entry(9, m, M[m]["week:9"]["vs_balanced"])
    picker = []
    for p in g["goals"]:
        picker.append({**p, "in_grid": p["key"] in ("week:8", "week:9")})
        if p["key"] == "next":
            gk = _goal(8)
            picker.append({"key": gk.key, "chip": gk.chip, "sub": gk.sub, "weeks": [8], "near": False,
                           "refresh": gk.refresh, "target": "wins", "long_weeks": [], "public": True,
                           "in_grid": True, "intro": al.goal_intro(gk, AS_OF_TEXT)})
    g["goals"] = picker
    return adv
