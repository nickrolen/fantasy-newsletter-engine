#!/usr/bin/env python3
"""
ar2_screen_recall.py -- does Rest of season's screen find the moves that raise
title odds most? (AR2 s.3, claude/HANDOFF_AR2_TITLE_ODDS_SCREEN_2026-11-30.md).
READ-ONLY on the repo and the state: it writes only its scratch folder.

    python scripts\\ar2_screen_recall.py
    python scripts\\ar2_screen_recall.py --managers Nick --adds 40
    python scripts\\ar2_screen_recall.py --max-seconds 150      (stop and resume: the VM)

For each manager on the current state (the inputs the last advice run priced,
advice_live.build at that run's time) it prices IN FULL (advice_v2.price, the
goal's own pricing at price_sims) a LARGE set of moves -- every free agent in
the top --adds by projected FPPG x every droppable player (and into an open
spot, if any), plus every finalist of either screen -- ranks them by League
Championship odds (dT_rs / rs_weight), and reports for the OLD screen (Balanced's:
the horizon's two weeks' points, AR1's Rest of season) and the NEW one (AR2's title
screen, advice_goals.title_finalists, config advice.title_screen):
  - whether its finalists contain the true top 3 (count), and the rank-wise test:
    each of the finalists' own top 3 (by the full price) within the noise of the
    true #k at the same rank (z paired standard errors, advice_goals.pair_se,
    z = config advice.goals.noise_z) -- "a move within the noise of #3 counts";
  - where the true top 3 sit in that screen's own order (1 = its best).
The union with other goals' options is not part of this test: it can only add.

AR3 (claude/HANDOFF_AR3_STASH_PRICING_2026-12-01.md s.2.4): the big set holds THE
HONEST STASH -- "+X to IL", no drop (advice_v2's il_stash) -- for every free agent
in it who is out at the window and IL-eligible there when an IL slot is open at the
window; such a free agent's drop-paired moves are left out (advice offers them only
when no slot is open). A resumed run adds the moves the big set gains and reports
only on the current big set and the screens' finalists ("universe"), so a progress
file from AR2's run is reused (--rescreen LABEL runs both screens again).

Progress is kept per manager in the scratch folder, so a run stopped by
--max-seconds (or Ctrl+C between moves) resumes where it stopped. The report goes
to <out>/recall_report.json and the console: counts and ranks only (no player
names), so it can be copied into a result doc. The per-move file
(<out>/<manager>.pkl) names players: it stays on this machine.

Expected time at the desk: about 0.3-0.6 s per move; with --adds 40 a manager has
about 400-600 moves, so about 15-25 minutes for the four.
"""

from __future__ import annotations

import argparse
import json
import math
import pickle
import sys
import time
from datetime import datetime
from pathlib import Path
from typing import Optional

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))


def _now_of_last_run(base: Path) -> datetime:
    """The last advice run's own time (output/advice_latest.json "as_of"): the
    inputs are built as that run built them (the tags' anchor is never after
    the horizon's first day)."""
    d = json.loads((base / "output" / "advice_latest.json").read_text(encoding="utf-8"))
    s = d.get("as_of") or (d.get("goals") or {}).get("as_of")
    if not s:
        raise SystemExit("output/advice_latest.json has no as_of: pass --now")
    return datetime.fromisoformat(s)


def _mid(mo) -> tuple:
    from modules import advice_goals as ag
    return ag.move_id(mo)


def big_set(inp, m, settings, n_adds: int) -> list:
    """Every free agent in the top n_adds by projected FPPG x every droppable
    player (candidate_moves' droppable: not protected, not an activation
    returner, not locked), and into an open active spot when there is one."""
    from modules import advice_v2 as av
    st = inp.managers[m]
    prot = av.protected_for(inp, m, settings)
    R, _IL, back = av.after_step(st, av.activation_step(inp, m))
    lock = inp.locked.get(m, frozenset())
    droppable = [n for n in R if n not in prot and n not in back and n not in lock]
    pool = sorted(inp.pool, key=lambda n: (-float(inp.projection(n).projected_fppg), n))[:n_adds]
    # AR3: an out-at-window, IL-eligible free agent with an IL slot open goes straight into it
    il_open = av.il_open_at_window(inp, m)
    into = {f for f in pool if il_open and av._out_at_window(inp, f) and av.stash_eligible(inp, f)}
    rest = [f for f in pool if f not in into]
    out = [av.Move(m, "il_stash", f) for f in pool if f in into]
    out += [av.Move(m, "add_drop", f, drop=d) for f in rest for d in droppable]
    if len(R) < st.active_capacity:
        out += [av.Move(m, "add_open", f) for f in rest]
    return out


def run_manager(inp, m, settings, title, n_adds, out_dir: Path, deadline: float, echo,
                rescreen: Optional[str] = None) -> dict:
    """Prices what is left for manager m (resuming); returns the progress dict.
    rescreen: a label; run both screens again once per label (the moves already priced are kept)."""
    from modules import advice_goals as ag, advice_v2 as av
    path = out_dir / f"{m}.pkl"
    prog = pickle.loads(path.read_bytes()) if path.exists() else {}
    if rescreen and "old" in prog and prog.get("rescreened") != rescreen:
        old = av.finalists(av.candidate_moves(inp, m, settings), settings)
        new_all = av.candidate_moves(inp, m, settings, per_point=av.title_point_values(inp, m),
                                     drops_n=title.drops, adds_n=title.adds,
                                     stash_n=title.stash)
        new = av.finalists(new_all, settings, n=title.finalists)
        oldscreen = av.candidate_moves(inp, m, settings)
        prog.update(old=[_mid(x) for x in old], new=[_mid(x) for x in new],
                    old_order=[_mid(x) for x in oldscreen], new_order=[_mid(x) for x in new_all],
                    rescreened=rescreen)
        for x in old + new:
            prog["moves"].setdefault(_mid(x), x)
        path.write_bytes(pickle.dumps(prog))
    if "old" not in prog:
        old = av.finalists(av.candidate_moves(inp, m, settings), settings)
        oldscreen = av.candidate_moves(inp, m, settings)
        new_all = av.candidate_moves(inp, m, settings, per_point=av.title_point_values(inp, m),
                                     drops_n=title.drops, adds_n=title.adds,
                                     stash_n=title.stash)
        new = av.finalists(new_all, settings, n=title.finalists)
        prog.update(old=[_mid(x) for x in old], new=[_mid(x) for x in new],
                    old_order=[_mid(x) for x in oldscreen], new_order=[_mid(x) for x in new_all],
                    moves={_mid(x): x for x in big_set(inp, m, settings, n_adds) + old + new}, priced={})
        path.write_bytes(pickle.dumps(prog))
    # AR3: the universe reported on is the CURRENT big set and the screens' finalists; moves it
    # gains (the honest stashes) are added to a resumed progress file and priced
    universe = [_mid(x) for x in big_set(inp, m, settings, n_adds)]
    for x in big_set(inp, m, settings, n_adds):
        prog["moves"].setdefault(_mid(x), x)
    prog["universe"] = list(dict.fromkeys(universe + prog["old"] + prog["new"]))
    todo = [k for k in prog["universe"] if k not in prog["priced"]]
    rsw = inp.drop_config.rs_weight
    batch = []
    for i, k in enumerate(todo):
        if time.monotonic() > deadline:
            break
        mo = prog["moves"][k]
        try:
            p = av.price(inp, m, [mo], settings)[0]
            prog["priced"][k] = (p.dT_rs / rsw, p.rs_draws)
        except Exception as e:                           # noqa: BLE001 -- recorded, the run goes on
            prog["priced"][k] = (None, f"{type(e).__name__}: {e}")
        batch.append(k)
        if len(batch) >= 25:
            path.write_bytes(pickle.dumps(prog))
            batch = []
    path.write_bytes(pickle.dumps(prog))
    echo(f"{m}: {sum(1 for k in prog['universe'] if k in prog['priced'])} of {len(prog['universe'])} moves priced")
    return prog


class _GP:
    """The fields advice_goals.pair_se reads, from a recall row."""
    def __init__(self, t, draws):
        from types import SimpleNamespace
        self.target = t
        self.priced = SimpleNamespace(rs_draws=draws)


def report(prog: dict, z: float) -> dict:
    from modules import advice_goals as ag
    goal = ag.Goal("ros", "Rest of season", "", (), ag.NIGHTLY, "rs_title")
    uni = set(prog.get("universe") or prog["priced"])
    ok = {k: v for k, v in prog["priced"].items() if v[0] is not None and k in uni}
    ranked = sorted(ok, key=lambda k: (-ok[k][0], k))
    true3 = ranked[:3]

    def within(a, b):          # b's target is within z paired SEs of a's (a better)
        se = ag.pair_se(_GP(*ok[a]), _GP(*ok[b]), goal)
        return se is not None and ok[a][0] - ok[b][0] <= z * se

    def screen(key, order_key):
        fin = [k for k in prog[key] if k in ok]
        fin_ranked = sorted(fin, key=lambda k: (-ok[k][0], k))
        order = prog[order_key]
        pos = {k: i + 1 for i, k in enumerate(order)}
        contains = sum(1 for k in true3 if k in fin)
        rankwise = all(i < len(fin_ranked) and (fin_ranked[i] == t or within(t, fin_ranked[i]))
                       for i, t in enumerate(true3))
        return {"finalists": len(prog[key]), "contains_true_top3": contains, "pass_within_noise": rankwise,
                "true_top3_screen_rank": [pos.get(k) for k in true3],
                "best_finalist_true_rank": (ranked.index(fin_ranked[0]) + 1) if fin_ranked else None,
                "gap_pct_points": [round(100 * (ok[t][0] - ok[fin_ranked[i]][0]), 2) if i < len(fin_ranked) else None
                                   for i, t in enumerate(true3)]}
    errs = sum(1 for k, v in prog["priced"].items() if v[0] is None and k in uni)
    kinds = {}
    for k in ok:
        kinds[k[1]] = kinds.get(k[1], 0) + 1
    return {"moves_priced": len(ok), "errors": errs, "kinds": kinds,
            "true_top3_kinds": [k[1] for k in true3],
            "true_top3_pct": [round(100 * ok[k][0], 2) for k in true3],
            "se_top_pairs_pct": [round(100 * (ag.pair_se(_GP(*ok[true3[0]]), _GP(*ok[k]), goal) or 0), 2)
                                 for k in true3[1:]],
            "old": screen("old", "old_order"), "new": screen("new", "new_order")}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Rest of season's screen recall (AR2 s.3; read-only).")
    ap.add_argument("--managers", default=None, help="comma-separated (default: all four)")
    ap.add_argument("--adds", type=int, default=40, help="free agents by projected FPPG in the big set (40)")
    ap.add_argument("--now", default=None, help="ISO time to build the inputs at (default: the last advice run's)")
    ap.add_argument("--min-adds", type=int, default=1,
                    help="price as if each manager had at least this many adds left (the ranking does not "
                         "depend on it; a manager with none would have no plan to read)")
    ap.add_argument("--out", default=str(Path("_to_delete") / "ar2" / "recall"))
    ap.add_argument("--max-seconds", type=float, default=None, help="stop (resumable) after this long")
    ap.add_argument("--rescreen", default=None, help="run both screens again under this label, keeping the prices")
    ap.add_argument("--base-path", default=str(ROOT))
    a = ap.parse_args(argv)
    from dataclasses import replace
    from modules import advice_goals as ag, advice_live as al, advice_v2 as av
    from modules.data_loader import MANAGERS
    base = Path(a.base_path)
    out_dir = Path(a.out) if Path(a.out).is_absolute() else base / a.out
    out_dir.mkdir(parents=True, exist_ok=True)
    t0 = time.monotonic()
    deadline = t0 + a.max_seconds if a.max_seconds else math.inf
    now = datetime.fromisoformat(a.now) if a.now else _now_of_last_run(base)
    inp, hz, _meta = al.build(str(base), now)
    if inp is None:
        raise SystemExit("no advice window at that time")
    inp.managers = {m: (replace(st, adds_left=max(st.adds_left, a.min_adds))) for m, st in inp.managers.items()}
    settings = av.Settings()
    title = ag.TitleScreen.from_config()
    z = ag.NoiseRules.from_config().z
    mans = [m.strip() for m in a.managers.split(",")] if a.managers else list(MANAGERS)
    print(f"built at {now.isoformat()} ({hz.label()}, weeks {list(hz.weeks)}) in {time.monotonic() - t0:.0f} s; "
          f"title screen {title}")
    done = True
    for m in mans:
        prog = run_manager(inp, m, settings, title, a.adds, out_dir, deadline, print, rescreen=a.rescreen)
        if any(k not in prog["priced"] for k in prog["universe"]):
            done = False
            break
    if not done:
        print(f"stopped after {time.monotonic() - t0:.0f} s: run again to resume")
        return 2
    rep = {"as_of": now.isoformat(), "horizon": list(hz.weeks), "adds": a.adds, "z": z,
           "title_screen": title.__dict__, "seconds_this_call": round(time.monotonic() - t0, 1), "managers": {}}
    for m in mans:
        prog = pickle.loads((out_dir / f"{m}.pkl").read_bytes())
        rep["managers"][m] = report(prog, z)
    (out_dir / "recall_report.json").write_text(json.dumps(rep, indent=1), encoding="utf-8")
    for m, r in rep["managers"].items():
        o, n = r["old"], r["new"]
        print(f"{m}: {r['moves_priced']} moves; true top 3 {r['true_top3_pct']}% (SE vs #1 {r['se_top_pairs_pct']}); "
              f"kinds {r['true_top3_kinds']}")
        print(f"   old screen: {o['finalists']} finalists, contains {o['contains_true_top3']} of 3, "
              f"within noise {'PASS' if o['pass_within_noise'] else 'MISS'}; true top 3 at screen ranks "
              f"{o['true_top3_screen_rank']}")
        print(f"   new screen: {n['finalists']} finalists, contains {n['contains_true_top3']} of 3, "
              f"within noise {'PASS' if n['pass_within_noise'] else 'MISS'}; true top 3 at screen ranks "
              f"{n['true_top3_screen_rank']}")
    print(f"wrote {out_dir / 'recall_report.json'}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
