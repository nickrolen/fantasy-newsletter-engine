"""tests/hub_gg1_fixture.py -- GG1's page on the made-up league: hub_ar1_fixture's advice file with goals["do_nothing"]
(modules/do_nothing.py's shape, written by its own pack functions). The rosters, the choices and every grid cell are
real (counted on hub_5d2_world); the win chances and points are made up. Made-up names only.

    Marcus  his healthy IL player can come back at the grid's third week: leave him (the default), cut the new player
            (the engine's pick), or one of two others
    Tyler   a healthy IL player who has to come off at the move's own window (rule 3)
    Dana    the roster as it is (the closest move), nobody back from IL in these weeks
    Jordan  no adds left: the grid with no move alone"""

from __future__ import annotations

from datetime import date

import numpy as np

import hub_5d2_world as W
import hub_ar1_fixture as AR

OPP_WP = {"Marcus": (0.561, 0.483, 0.522), "Tyler": (0.439, 0.402, 0.377), "Dana": (0.611, 0.588, 0.634),
          "Jordan": (0.389, 0.553, 0.471)}


def _draws(wp, pts, st, w):
    from modules import advice_goals as ag
    return ag.WeekDraws(w, np.array([wp]), pts, np.array([pts]), st)


def add_do_nothing(adv: dict, w: dict, *, skip=()) -> dict:
    """adv with "do_nothing". skip: adds whose moves stay without it (a move that failed)."""
    from modules import do_nothing as dn
    g = adv["goals"]
    weeks = [int(x) for x in g["grid_weeks"]]
    day_of = lambda k: w["wk_dates"][int(k)][0]                                            # noqa: E731
    av = w["av"]
    out = {"nothing": {}, "only": {}, "errors": [], "trimmed": {}, "seconds": 0.0}
    for m in W.MGRS:
        il = tuple(sorted(av.il.get(m) or {}))
        act = tuple(sorted(n for n in av.rosters[m] if n not in il))
        base = {k: dn.Stand(act, il) for k in weeks}
        bd = {k: _draws(OPP_WP[m][i], 1500.0 + 10 * i, 44.0, k) for i, k in enumerate(weeks)}
        out["nothing"][m] = dn.pack_nothing(base, bd, dn.Stand(act, il))
        healthy = [n for n in il if av.tag(n) not in ("O", "OFS")] if hasattr(av, "tag") else \
            [n for n in il if (av.tags.get(n) or "") not in ("O", "OFS")]
        ents = [e for e in g["managers"].get(m, {}).values()] + [g["balanced"].get(m) or {}]
        mine, ids = {}, {}
        for d in [d for e in ents for d in dn.listed(e)]:
            parts = d.get("moves") or [d]
            if any(x["add"] in skip for x in parts):
                continue
            sig = str([(x["add"], x["drop"], x["to_il"]) for x in parts])
            if sig not in ids:
                adds, drops = [x["add"] for x in parts], [x["drop"] for x in parts if x["drop"]]
                to_il = [x["to_il"] for x in parts if x["to_il"]]
                a1 = tuple(sorted([n for n in act if n not in drops + to_il] + adds))
                i1 = tuple(sorted(set(il) - {healthy[0]} | set(to_il))) if to_il and healthy else tuple(sorted(il + tuple(to_il)))
                if to_il and healthy:
                    a1 = tuple(sorted(a1 + (healthy[0],)))
                back = healthy[0] if healthy and not to_il and m in ("Marcus", "Tyler") else None
                k0 = weeks[0] if m == "Tyler" else weeks[2]
                cuts = ([] if back is None else
                        [dn.Choice("cut", adds[0], True, days=(day_of(k0) - day_of(weeks[0])).days or None)]
                        + [dn.Choice("cut", n, False, 3.4 * (j + 1) if j else 0.0, j == 0)
                           for j, n in enumerate([n for n in act if n not in drops][-2:])])
                if m == "Tyler" and cuts:                        # rule 3: at the move's window he drops a rostered player
                    cuts = [dn.Choice("cut", act[-1], True), dn.Choice("cut", act[-2], False, 5.2)]
                picks = ([dn.Choice("leave")] if back and m == "Marcus" else []) + cuts
                states = []
                for c in picks or [None]:
                    st = {k: dn.Stand(a1, i1) for k in weeks}
                    if c is not None and c.kind == "cut":
                        for k in weeks:
                            if k >= k0:
                                st[k] = dn.Stand(tuple(sorted([n for n in a1 if n != c.cut] + [back])),
                                                 tuple(n for n in i1 if n != back))
                    states.append(dn.State(() if c is None else (c,), st))
                r = [] if back is None else [dn.Returner(back, k0, "healthy" if m == "Tyler" else "")]
                lay = dn.Layout(m, tuple(weeks), base, states,
                                [(adds[0], (day_of(k0) - day_of(weeks[0])).days)] if back and m == "Marcus" else [],
                                r, {(): picks} if back else {})
                gain = [float(d["dwp_grid"].get(str(k)) or 0.0) for k in weeks]
                got = [{k: _draws(OPP_WP[m][i] + gain[i] + (0.017 * j if i == 2 else 0.0),
                                  1500.0 + 10 * i + 900 * gain[i] + (12.0 * j if i == 2 else 0.0),
                                  44.0 + 20 * gain[i], k) for i, k in enumerate(weeks)} for j in range(len(states))]
                ids[sig] = f"o{len(mine) + 1}"
                mine[ids[sig]] = dn.pack(dn.Priced(lay, bd, got), day_of)
            d["only"] = ids[sig]
        out["only"][m] = mine
    g["do_nothing"] = out
    return adv


def advice(w: dict, **kw) -> dict:
    return add_do_nothing(AR.advice(w), w, **kw)


def view(today: date = AR.TODAY, mutate=None, **kw) -> dict:
    """p["v2"]["market"]["advice"] on the synthetic hub payload, with GG1's keys."""
    import test_hub_v2 as T
    p = T.synth_payload()
    w = AR.world(today)
    adv = advice(w, **kw)
    if mutate:
        mutate(adv)
    AR.build_view(p, today=today, adv=adv)
    return p


def vm(p: dict) -> dict:
    """The page's view model (view.build), as the hub's page modules take it."""
    from datetime import datetime
    from zoneinfo import ZoneInfo
    from modules.hub_v2 import view as v
    return v.build(p, mode="preview", now=datetime(2026, 12, 2, 9, 0, tzinfo=ZoneInfo("America/Los_Angeles")))
