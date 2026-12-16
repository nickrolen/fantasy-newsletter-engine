"""The synthetic league's grades (R3): a made-up data/historical/GRADES.json
and Vs projection for tests/hub_v2_league_fixture.inputs(), graded by the real
pure functions of modules/grades (the league's own weights and letters) on
made-up points. No real name anywhere.

rich(inp)      -> inp with two whole made-up drafts (2024-25, 2025-26: 28 live
                  picks and 32 keepers each) and more 2025-26 trades
graded(inp)    -> {"grades", "grades_error", "projection"} for inp, as
                  league.stored_grades returns them
"""
from __future__ import annotations

import math
import random

MGRS = ["Marcus", "Tyler", "Dana", "Jordan"]
CURVE = {"a": 2450.0, "b": -820.0, "form": "a + b * ln(round)"}
FIRST = ("Corwin Tobin Rylan Pax Ezra Lorne Jory Theo Bram Rafe Nolan Silas Dorian Alder Perrin Quade Emmet Lucan "
         "Hollis Ansel Merrick Soren Tavish Ronan Calder Draven Everard Fenn Gideon Hale").split()
LAST = ("Ashgrove Banfield Pembry Quillon Vasquine Wilder Wingate Ivesdale Rookwood Drummel Oakhurst Thornby Larkspur "
        "Merriton Copperfield").split()


def _names(n: int, seed: int) -> list:
    rng = random.Random(seed)
    pool = [f"{a} {b}" for a in FIRST for b in LAST]
    rng.shuffle(pool)
    return pool[:n]


def rich(inp: dict) -> dict:
    """Two whole drafts. 2025-26's keepers hold six of 2024-25's live picks:
    four by their drafter, two by another manager; this season's (the base
    fixture's "{m} Big") hold four of 2025-26's."""
    inp = dict(inp)
    rng = random.Random(7)
    keep_of = {"2024-25": {1: "Marcus", 4: "Jordan", 6: "Tyler", 14: "Marcus", 11: "Dana", 17: "Tyler"},
               "2025-26": {3: "Dana", 8: "Jordan", 9: "Marcus", 22: "Tyler"}}
    drafts, kept_names = [], {}
    cache = {"schema": 1, "deadline_fraction": 0.78, "seasons": {}}
    prev: dict = {}
    for si, s in enumerate(("2024-25", "2025-26")):
        live = _names(28, 100 + si)
        if s == "2025-26":                               # this season's keepers were 2025-26 picks
            for (n, m) in keep_of[s].items():
                live[n - 1] = f"{m} Big"
        keepers = []
        pool = _names(80, 300 + si)
        for i in range(32):
            m = MGRS[i % 4]
            mine = [nm for nm, who in prev.items() if who == m and nm not in [k[0] for k in keepers]]
            keepers.append((mine[0] if mine else pool[i], m))
        rows = [(nm, MGRS[i % 4], False) for i, nm in enumerate(live)] + [(nm, m, True) for nm, m in keepers]
        picks = []
        for i, (nm, m, k) in enumerate(rows):
            then = rng.randint(66, 88)
            picks.append({"season": s, "pick_number": i + 1, "round": i // 4 + 1, "manager": m,
                          "player_key": str(5000 + 100 * si + i), "player_name": nm, "is_keeper": k,
                          "_then": then, "_later": then + rng.randint(-6, 11)})
        drafts += [{k: v for k, v in p.items() if not k.startswith("_")} for p in picks]
        cache["seasons"][s] = {"season": s, "open": ("2024-10-22", "2025-10-21")[si], "deadline": "2026-02-28",
                               "picks": [{"pick_number": p["pick_number"], "round": p["round"], "manager": p["manager"],
                                          "player": p["player_name"], "is_keeper": p["is_keeper"], "then": p["_then"],
                                          "then_reason": None, "later": p["_later"], "later_reason": None}
                                         for p in picks]}
        prev = {live[n - 1]: m for n, m in keep_of[s].items()}
        kept_names[s] = prev
    inp["all_drafts"] = drafts + [r for r in inp["all_drafts"] if r["season"] not in ("2024-25", "2025-26")]
    inp["draft_ovr"] = cache
    live25 = [r["player_name"] for r in drafts if r["season"] == "2025-26" and not r["is_keeper"]]
    inp["all_trades"] = list(inp["all_trades"]) + [
        _trade("2025-26", "2026-01-14", "Marcus", "Dana", [live25[4], live25[2]],
               [("Dana", "2026-27", 2), ("Marcus", "2027-28", 3)]),
        _trade("2025-26", "2025-12-03", "Tyler", "Jordan", [live25[5], live25[7]], [])]
    return inp


def _trade(s, day, a, b, players, picks) -> dict:
    """a gets players[0] and the first pick; b the rest."""
    mv = [{"player_name": players[0], "from_manager": b, "to_manager": a},
          {"player_name": players[1], "from_manager": a, "to_manager": b}]
    pk = []
    for i, (orig, draft, rd) in enumerate(picks):
        to = (a, b)[i % 2]
        pk.append({"round": rd, "draft": draft, "original_manager": orig, "from_manager": b if to == a else a,
                   "to_manager": to, "source": "yahoo", "draft_how": "rule"})
    return {"season": s, "timestamp": None, "date": day, "trader_team": a, "tradee_team": b, "trader_manager": a,
            "tradee_manager": b, "players": mv, "draft_picks": pk}


class Proj:
    """grades.Projection's shape, made up: every drafted player but one."""
    so_far = True

    def __init__(self, names):
        rng = random.Random(11)
        self.rows = {n: rng.uniform(-0.45, 0.35) for n in names}

    def __call__(self, name):
        x = self.rows.get(name)
        return None if x is None else {"actual": 1000.0 * (1 + x), "projected": 1000.0, "pct": x}


def graded(inp: dict) -> dict:
    from modules import grades as G, draft_history as DH
    from modules.data_loader import _LEAGUE_CONFIG
    R = G.rules(_LEAGUE_CONFIG)
    cur = [p for p in inp["draft_current"]["picks"]]
    by: dict = {}
    for r in inp["all_drafts"]:
        by.setdefault(r["season"], []).append(r)
    by[inp["season"]] = cur
    seasons = sorted(s for s in by if s != inp["season"] and DH.order_trusted(s))
    nxt = {"2024-25": "2025-26", "2025-26": "2026-27"}
    rng = random.Random(3)
    lines, n_in = [], {}
    for s in seasons:
        for r in sorted(by[s], key=lambda r: r["pick_number"]):
            if r["is_keeper"]:
                continue
            n_in[(s, r["round"])] = n_in.get((s, r["round"]), 0) + 1
            fp = max(0.0, round((CURVE["a"] + CURVE["b"] * math.log(r["round"])) * rng.uniform(0.35, 1.7), 1))
            lines.append({"season": s, "pick_number": r["pick_number"], "round": r["round"], "manager": r["manager"],
                          "player": r["player_name"], "starts": int(fp / 32) if fp else 0, "fp": fp})
    table = {"measures": {"total_fp": {"curve": CURVE}}, "lines": lines}
    kept = {s: {p["player_name"]: (p["manager"], p["round"]) for p in by.get(nxt[s], []) if p["is_keeper"]}
            for s in seasons}
    picks = G.grade_picks(G.pick_rows(table, kept, {s: (lambda n: n) for s in seasons}, R,
                                      lambda s, r: n_in[(s, r)]), R)
    managers = G.manager_drafts(picks, R)
    trades = []
    for t in inp["all_trades"]:
        a, b = t["trader_manager"], t["tradee_manager"]
        got = {m: {p["player_name"] for p in t["players"] if p["to_manager"] == m} for m in (a, b)}
        pts = {m: float(rng.randint(150, 1400)) if got[m] else 0.0 for m in (a, b)}
        kn = kept.get(t["season"]) or {}
        pk = {m: [(float(rng.randint(400, 1800)), f"{p['original_manager']}'s {p['draft'][:4]} pick (est.)", True)
                  for p in t.get("draft_picks") or [] if p["to_manager"] == m] for m in (a, b)}
        money = {a: 150.0, b: -75.0}
        sides = {m: G.trade_side(t, m, o, got=got, points=pts,
                                 keepers={x: sorted(n for n in got[x] if kn.get(n, (None,))[0] == x) for x in (a, b)},
                                 picks=pk, money=money, titles={a: (True, False), b: (False, False)}, rules_=R)
                 for m, o in ((a, b), (b, a))}
        trades.append({"key": G.trade_key(t), "season": t["season"], "date": str(t["date"]), "first": t["date"],
                       "a": a, "b": b, "sides": sides})
    G.grade_sides(trades, R)
    obj = {"schema": G.SCHEMA, "built_at": "2026-04-20T09:00:00-07:00", "note": "made up",
           "config": {k: R[k] for k in G.CONFIG_KEYS}, "drafts": seasons, "picks": picks, "managers": managers,
           "trades": trades, "vs_projection": {s: {} for s in seasons}}
    names = [p["player_name"] for p in cur]
    return {"grades": G.check(obj), "grades_error": None, "projection": Proj(names[:-1])}
