"""
tests/hub_ar1_fixture.py -- AR1 (Market > Advice around the 3-week grid): an
advice file on the made-up league of tests/hub_5d2_world.py, so every grid,
every move's days and the positional marks are counted by the REAL range
source (Team > Schedule's day_fill through ranges.move_days). The engine's
numbers (each option's goal number, the grid weeks' win % changes, title
odds) are made up; their shape is advice_goals.entry's and balanced_entry's.
Made-up names only.

    Marcus  Balanced: 3 options, a step 2; Wk N: option 1 fills the empty C
            seat; a claim week; Rest of season: 2 options
    Tyler   Rest of season: no move beats standing pat (the closest move)
    Dana    standing pat on Balanced (the closest move)
    Jordan  no adds left

    world(today)        the made-up league on `today`
    advice(w)           advice_latest.json for it (a window Monday or a chat week)
    build_view(p, ...)  p["v2"]["market"]["advice"] (advice_page.build) and the Advice segment
"""

from __future__ import annotations

from datetime import date

import hub_5d2_world as W

TODAY = date(2026, 12, 2)            # the synthetic payload's day (Wed, week 7, after Monday's close)
MONDAY = date(2026, 11, 30)          # a window Monday (week 7, 14 days)
KEEP = {}


def world(today: date = TODAY) -> dict:
    return W.world(today=today)


def _fa_who_plays(w, positions, days):
    """A free agent with one of `positions` who plays the most of `days`."""
    fa_av = w["fa_av"]
    best = None
    for n in w["fa"]:
        if not set(w["info"][n]["positions"]) & set(positions):
            continue
        k = len(fa_av.playable(n, days))
        if best is None or k > best[0]:
            best = (k, n)
    return best[1] if best else w["fa"][0]


def advice(w: dict) -> dict:
    from modules import advice_live as al
    from modules.hub_v2 import ranges
    today, wk, week = w["today"], w["wk_dates"], w["week"]
    monday = today == wk[week][0]
    first = week if monday else week + 1
    eff = today if monday else wk[first][0]
    hz = {"kind": "monday" if monday else "chat", "label": "Monday window" if monday else
          f"Chat move (effective Mon {eff.month:02d}-{eff.day:02d})", "weeks": [first, first + 1],
          "effective": eff.isoformat(), "budget_week": week, "closes": f"{wk[week][0].isoformat()}T19:25-08:00"}
    grid = [week, week + 1, week + 2]
    act = {m: [n for n in w["av"].rosters[m] if n not in (w["av"].il.get(m) or {})] for m in W.MGRS}
    # Marcus's C hole: the days positions bind, and a C who plays them
    days = [d for k in grid for d in wk[k] if d >= eff]
    holes = [x["d"] for x in ranges.positional_days(w["src"], "Marcus", days) if x["lost"]]
    c_add = _fa_who_plays(w, ["C"], holes or days)
    fa = [n for n in w["fa"] if n != c_add]
    KEEP.clear()
    KEEP.update({act["Marcus"][-1]: "4%", act["Marcus"][-2]: "11%", act["Marcus"][-3]: "2%"})

    def mv(add, drop, *, target, g, title, rank=None, noise=False, also=(), pts=12.0):
        d = {"kind": "add_drop", "add": add, "drop": drop, "to_il": None, "followup_drop": None,
             "describe": f"add {add}, drop {drop}", "title_odds": title, "title_label": "title odds",
             "target": target, "target_pts": pts, "noise": noise, "also_wanted_by": list(also),
             "dwp_grid": {str(k): v for k, v in zip(grid, g)}}
        if rank is not None:
            d["rank"] = rank
        return d
    M = act["Marcus"]
    b1 = mv(c_add, M[-1], target=None, g=(0.021, 0.035, 0.011), title=0.027, rank=1, also=["Tyler"])
    b2 = mv(fa[1], M[-2], target=None, g=(0.012, 0.014, 0.009), title=0.010, rank=2)
    b3 = mv(fa[3], M[-3], target=None, g=(0.0, 0.002, 0.001), title=0.001, rank=3, noise=True)
    s2 = mv(fa[4], M[-2], target=None, g=(0.004, 0.011, 0.006), title=0.006)
    goals, mans, bal = [], {m: {} for m in W.MGRS}, {}
    picker = [{"key": "balanced", "chip": "Balanced", "weeks": [first, first + 1], "target": "balanced",
               "near": True, "claim": False, "public": True},
              {"key": "next", "chip": f"Wk {first}", "weeks": [first], "target": "wins", "near": True,
               "claim": False, "public": True},
              {"key": f"week:{first + 1}", "chip": f"Wk {first + 1}", "weeks": [first + 1], "target": "wins",
               "near": False, "claim": True, "public": True},
              {"key": "next3", "chip": f"Wks {first}–{first + 2}", "weeks": [first, first + 1, first + 2],
               "target": "wins", "near": True, "claim": False, "public": True},
              {"key": "ros", "chip": "Rest of season", "weeks": list(range(first, 16)), "target": "rs_title",
               "near": False, "claim": False, "public": True}]
    bal["Marcus"] = {"options": [b1, b2, b3], "steps": [{"step": 1, "dwp_grid": b1["dwp_grid"]},
                                                       {"step": 2, "dwp_grid": s2["dwp_grid"]}], "closest": None}
    c1 = dict(b1, target=0.035, rank=1)
    mans["Marcus"]["next"] = {"key": "next", "vs_balanced": "same", "options": [dict(b1, target=0.021),
                                                                                dict(b2, target=0.012)],
                              "plan": [dict(b1, target=0.021, step=1)], "closest": None, "texts": {}}
    K = first + 1
    claim = {"week": K, "budget_week": K - 1, "adds_left": 3, "balanced_adds": [b1["add"], s2["add"]],
             "joins": wk[K][0].isoformat()}
    cl1 = mv(fa[6], M[-3], target=0.041, g=(0.0, 0.041, 0.012), title=0.008, rank=1)
    cl1["claim_risk"] = {"by": ["Dana"], "text": al.claim_risk_text(["Dana"])}
    mans["Marcus"][f"week:{K}"] = {"key": f"week:{K}", "vs_balanced": "claim", "options": [cl1], "plan": [cl1],
                                   "claim": claim, "closest": None, "texts": {"as_of": "As of 12:04 AM."}}
    mans["Marcus"]["next3"] = {"key": "next3", "vs_balanced": "different",
                               "options": [dict(b2, target=0.035, rank=1), dict(b1, target=0.067, rank=2)],
                               "plan": [dict(b2, target=0.035, step=1)], "closest": None, "texts": {}}
    mans["Marcus"]["ros"] = {"key": "ros", "vs_balanced": "same", "options": [dict(b1, target=0.027),
                                                                               dict(b2, target=0.010)],
                             "plan": [dict(b1, target=0.027, step=1)], "closest": None,
                             "texts": {"as_of": "As of 12:04 AM."}}
    T = act["Tyler"]
    for m in ("Tyler", "Dana", "Jordan"):
        for x in picker[1:]:
            mans[m][x["key"]] = {"key": x["key"], "vs_balanced": "noise", "options": [], "plan": [],
                                 "closest": None, "texts": {"as_of": "As of 12:04 AM."}}
        bal[m] = {"options": [], "steps": [], "closest": None}
    mans["Tyler"]["ros"]["closest"] = mv(fa[7], T[-1], target=0.003, g=(0.001, 0.002, 0.0), title=0.003)
    bal["Dana"]["closest"] = mv(fa[8], act["Dana"][-1], target=None, g=(0.001, 0.0, 0.0), title=0.002)
    for x in picker[1:]:
        mans["Jordan"][x["key"]] = {"key": x["key"], "vs_balanced": "no_adds", "options": [], "plan": []}
    for x in picker[1:]:                     # Tyler: Rest of season's stop line; the rest "same" with no list
        if x["key"] != "ros":
            mans["Tyler"][x["key"]]["vs_balanced"] = "noise"
    opp = {"Marcus": "Tyler", "Tyler": "Marcus", "Dana": "Jordan", "Jordan": "Dana"}
    managers = {}
    for m in W.MGRS:
        plan = [dict(b1, step=1), dict(s2, step=2)] if m == "Marcus" else []
        managers[m] = {"adds_left": 0 if m == "Jordan" else (2 if m == "Marcus" else 3),
                       "opponents": {str(first): opp[m], str(first + 1): opp[m]}, "plan": plan,
                       "move": plan[0] if plan else None, "activation": None, "note": "", "also_wanted_by": [],
                       "backup": None}
    return {"horizon": hz, "managers": managers, "error": None, "season_over": None,
            "updated_text": "Priced in the 12:05 AM nightly · as of 1:12 AM",
            "goals": {"error": None, "goals": picker, "managers": mans, "balanced": bal, "grid_weeks": grid,
                      "options_n": 3}}


def build_view(p: dict, today: date = TODAY, adv: dict = None, now=None) -> dict:
    """p["v2"]["market"]["advice"] from advice_page.build on the world (the
    segment added when it isn't there)."""
    from modules.hub_v2 import advice_page
    w = world(today)
    adv = adv or advice(w)
    v2 = p["v2"]
    order = list(v2["team_order"])
    team_of = {m: v2["teams"][m]["team"] for m in order}
    ctx = {"ranges": w["src"], "fa_av": w["fa_av"], "wk_dates": w["wk_dates"], "today": w["today"],
           "week": w["week"]}
    if now is not None:
        ctx["now"] = now
    odds = {r["manager"]: r.get("odds") for r in (p.get("power") or {}).get("rows") or []}
    v2["market"]["advice"] = advice_page.build(adv, ctx, order, team_of, lambda n: "", lambda n: KEEP.get(n),
                                               show_title=True, odds_of=lambda m: odds.get(m))
    segs = v2["market"]["segs"]
    if not any(k == "advice" for k, _l in segs):
        segs.insert(2, ["advice", "Advice"])
    return p
