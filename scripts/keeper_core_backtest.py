#!/usr/bin/env python3
"""
keeper_core_backtest.py -- the Keeper Core back-test (S7; pre-registered in
_to_delete/s7/PREREG.md before any number was computed; modules/keeper_core.py).

    python scripts/keeper_core_backtest.py --out PATH     run it and save rows + result
    python scripts/keeper_core_backtest.py --check PATH   recompute the result from the
                                                          saved rows (exit 1 if it differs)

For each keeper decision 2021-22 .. 2026-27, at the "mid" point of the season
it was made from (the point keepability_v3 uses this week): every team's
Keeper Core and the simple alternative (the mean POT value of his top K by
keep chance), against the next season's actual fantasy points of the players
he actually kept. Read-only; writes only --out. Never fetches (ages from the
cache; a missing season raises). Seconds.
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))

# pre-registered (_to_delete/s7/PREREG.md): not tuned to the sample
DECISIONS = ("2021-22", "2022-23", "2023-24", "2024-25", "2025-26", "2026-27")
POINT = "mid"
K = 6
LATE_ROUNDS = 2
STATISTIC = "median"
SEED = 20261202
N_BOOT = 5000


def run(base: Path) -> dict:
    from modules import keeper_history as kh, keepability_v3 as M, keeper_core as kc, ratings, draft_ovr
    from modules.data_loader import PlayerIndex
    inputs, cur = kh.live_inputs(base)                   # every past season + this season's live log
    rcfg = ratings.config()
    held = kc._age_seasons(base)
    ages = kh.load_ages([s for s in kh.age_seasons() if s in held], base, fetch=ratings._nofetch)
    bar_cfg = {"late_rounds": LATE_ROUNDS, "statistic": STATISTIC}
    picks = kc.bar_values(inputs, bar_cfg, base)
    rows, players = [], []
    for d in DECISIONS:
        s = kh.prev_season(d)
        bar = kc.bar([p["value"] for p in picks if p["season"] != d], STATISTIC)
        snap = kh.snapshot(inputs, d, POINT, ages=ages)
        byc = snap.by_manager()
        pk = M.predict(byc, POINT, K)
        hist = draft_ovr.history_for(inputs, s, base)
        sx = ratings._skill_ctx(hist, s, rcfg)
        kept = kh.keepers_of(inputs, d)
        nxt = [r for r in inputs.log.get(d, []) if kh.appeared(r)]
        pts: dict = {}
        for r in nxt:
            pts[r["player_name"]] = pts.get(r["player_name"], 0.0) + float(r["fantasy_points"])
        nidx = PlayerIndex({n: n for n in pts})
        for m in sorted(byc):
            pm = dict(pk[m])
            trs = []
            for c in byc[m]:
                sk = kc.skill_of(c.player, s, c.age, c.games, c.fppg, c.team_games, hist, sx)
                trs.append({"player": c.player, "p": pm[c.player], "V": sk["V"], "A": sk["dur_value"],
                            "age": c.age, "ovr": sk["ovr"], "pot": sk["pot"], "dur": sk["dur"],
                            "kept": c.player in set(kept.get(m, []))})
            t = kc.team(trs, bar, K)
            out_pts = 0.0
            for n in kept.get(m, []):
                hit = nidx.canonical(n)
                out_pts += pts.get(hit, 0.0) if hit else 0.0
            rows.append({"decision": d, "season": s, "manager": m, "as_of": snap.as_of, "bar": round(bar, 4),
                         "core": round(t["raw"], 6), "simple": round(t["simple"], 6), "outcome": round(out_pts, 2),
                         "used": t["used"], "left_out": t["left_out"],
                         "age": t["age"], "trend": t["trend"], "health": t["health"],
                         "kept": sorted(kept.get(m, [])), "partial": d == cur})
            players += [dict(x, decision=d, manager=m) for x in trs]
    res = kc.backtest_stats(rows, SEED, N_BOOT)
    live_bar = kc.bar([p["value"] for p in picks], STATISTIC)
    return {"prereg": "_to_delete/s7/PREREG.md", "params": {"decisions": list(DECISIONS), "point": POINT, "K": K,
            "late_rounds": LATE_ROUNDS, "statistic": STATISTIC, "seed": SEED, "n_boot": N_BOOT},
            "bar_picks": picks, "live_bar": live_bar, "rows": rows, "result": res,
            "anchors": kc.anchors_from([r["core"] for r in rows]), "players": players}


def check(obj: dict) -> list:
    """The differences between the saved result and one recomputed from the saved rows."""
    from modules import keeper_core as kc
    p = obj["params"]
    again = kc.backtest_stats(obj["rows"], p["seed"], p["n_boot"])
    bad = []
    if json.dumps(again, sort_keys=True) != json.dumps(obj["result"], sort_keys=True):
        bad.append("result")
    if kc.anchors_from([r["core"] for r in obj["rows"]]) != obj["anchors"]:
        bad.append("anchors")
    return bad


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--base-path", default=".")
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--out")
    g.add_argument("--check")
    a = ap.parse_args(argv)
    if a.check:
        obj = json.loads(Path(a.check).read_text(encoding="utf-8"))
        bad = check(obj)
        print("REPRODUCED" if not bad else f"DIFFERS: {bad}")
        return 1 if bad else 0
    t0 = time.time()
    obj = run(Path(a.base_path))
    Path(a.out).parent.mkdir(parents=True, exist_ok=True)
    Path(a.out).write_text(json.dumps(obj, indent=1, default=str), encoding="utf-8")
    r = obj["result"]
    print(f"{r['n']} team-seasons, {len(r['decisions'])} decisions; bar (live) {obj['live_bar']:.2f}; "
          f"{time.time() - t0:.1f} s")
    for k in ("core", "simple", "difference"):
        x = r[k]
        print(f"  {k:10s} rho {x['rho']:+.3f}  95% [{x['ci'][0]:+.3f}, {x['ci'][1]:+.3f}]")
    print(f"  ship: {r['ship']}  (without {r['decisions'][-1]}: core {r['without_newest']['core']}, "
          f"simple {r['without_newest']['simple']}; uncentred: {r['uncentred']})")
    print(f"  anchors: {obj['anchors']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
