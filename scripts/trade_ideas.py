#!/usr/bin/env python3
"""
trade_ideas.py -- V3: the night's trade ideas (modules/trade_ideas.py), its own step after the nightly
(deploy/state-repo/.github/workflows/run.yml: "Trade ideas (V3)", like ID1's: only after a nightly that ran
cleanly, soft, its own timeout).

    python scripts/trade_ideas.py run [--out PATH] [--sims N]

Loads today's GM context (gm_context.load: advice's inputs, the ledger), screens every 1-for-1, the
2-for-1s and the pick-swap balancers, prices the shortlist with G2's pricing (config simulations.trade_sims,
one shared baseline pass), keeps the ideas that help both sides, and writes output/trade_ideas.json (a
state file; --out writes elsewhere: a desk look). The hub reads it at its next build; the GM's snapshot,
pushed after this step, carries it at once.

The log names no player and no manager: counts and seconds only (the run's log is the private repo's).
On any error the file says so ("error"), the hub shows no ideas with one line, and the step exits 1 (the
workflow's continue-on-error keeps the night green).
"""

from __future__ import annotations

import argparse
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="V3: the night's trade ideas (output/trade_ideas.json)")
    ap.add_argument("cmd", choices=["run"])
    ap.add_argument("--base-path", default=str(ROOT))
    ap.add_argument("--out", default=None, help="write here instead of output/trade_ideas.json (a desk look)")
    ap.add_argument("--sims", type=int, default=None, help="sims per pricing (default: simulations.trade_sims)")
    a = ap.parse_args(argv)
    from modules import gm_context, gm_trade, trade_ideas as ti
    from modules.league_clock import league_now
    base = Path(a.base_path)
    now = league_now()
    t0 = time.perf_counter()
    try:
        rules = ti.Rules.from_config()
        sims = int(a.sims) if a.sims is not None else gm_trade.trade_sims()
        ctx = gm_context.load(base, now)
        t_ctx = round(time.perf_counter() - t0, 2)
        blob = ti.build(ctx, rules=rules, sims=sims, now=now, log=lambda s: print(s, flush=True))
        blob["seconds"]["context"] = t_ctx
    except Exception as e:                       # noqa: BLE001 -- soft: the file says why, the night stays green
        why = f"{type(e).__name__}: {e}".splitlines()[0][:400]
        blob = {"schema": ti.SCHEMA, "as_of": now.isoformat(timespec="seconds"), "league_day": now.date().isoformat(),
                "error": why, "trades": {}, "teams": {}, "shortlist": [], "window": None, "rules": {},
                "status": {}, "note": None, "seconds": {"total": round(time.perf_counter() - t0, 2)}}
        p = ti.write(base, blob, a.out)
        print(f"trade ideas: FAILED ({type(e).__name__}); {p.name} records it; {blob['seconds']['total']} s")
        return 1
    p = ti.write(base, blob, a.out)
    n_ideas = sum(len(t["ideas"]) for t in blob["teams"].values())
    sc = blob.get("screened") or {}
    print(f"trade ideas: {n_ideas} ideas ({len(blob['trades'])} trades kept of {len(blob['shortlist'])} "
          f"shortlisted; screened {sc.get('singles', 0)} 1-for-1, {sc.get('doubles', 0)} 2-for-1, "
          f"{sc.get('swaps', 0)} pick swaps, {sc.get('passed', 0)} passed, {sc.get('fair', 0)} of them fair) at {blob['sims']:,} sims; "
          f"seconds {blob['seconds']}; wrote {p.name}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
