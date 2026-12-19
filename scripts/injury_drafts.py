#!/usr/bin/env python3
"""
injury_drafts.py -- ID1: drafted injury entries, on their own (modules/injury_drafts; the nightly runs the
same function as its step "injury_drafts").

    python scripts\\injury_drafts.py candidates [--now ISO]
        READ ONLY: tonight's candidates, who is held back and the coverage (AF3), from the latest tag record, the NBA report,
        INJURY_OVERRIDES and the drafts record. No API, no Worker, nothing written.
    python scripts\\injury_drafts.py replay [--since YYYY-MM-DD]
        READ ONLY (IF1): the freshness gate over the stored checks (output/injury_drafts.json, data/newsletter_usage.jsonl),
        as each night saw them: how many it would have re-checked, and why. Names and counts are printed here only.
    python scripts\\injury_drafts.py run [--now ISO]
        The step itself: reads the Worker's card states, drafts (the API, ANTHROPIC_NEWSLETTER_KEY), pushes
        the cards (GM_WORKER_URL, GM_UPLOAD_TOKEN) and writes output/injury_drafts.json. For the cloud; on
        the desk it needs the same three values in the environment.

Exit 0, or 2 on a config error.
"""

from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))


def main(argv=None) -> int:
    from modules import injury_drafts as idr
    from modules.league_clock import league_now
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--base-path", default=str(ROOT))
    sub = ap.add_subparsers(dest="cmd", required=True)
    for n in ("candidates", "run"):
        p = sub.add_parser(n)
        p.add_argument("--now", help="ISO time on the league clock (tests)")
    p = sub.add_parser("replay")
    p.add_argument("--since", help="the first league day replayed, YYYY-MM-DD")
    a = ap.parse_args(argv)
    if a.cmd == "replay":
        try:
            r = idr.replay(Path(a.base_path), since=a.since)
        except idr.InjuryDraftsConfigError as e:
            print(f"CONFIG: {e}")
            return 2
        for x in r["rows"]:
            print(f"{x['drafted_at'][:16]}  {str(x['model'] or '?')[:18]:18}  {x['searches'] if x['searches'] is not None else '?'} "
                  f"search(es)  {'passes' if x['ok'] else 'RE-CHECK'}  {x['player']}"
                  + (f": {'; '.join(x['why'])}" if x["why"] else ""))
        print(json.dumps({k: r[k] for k in ("checks", "gate", "why", "by_model")}, indent=1))
        return 0
    now = datetime.fromisoformat(a.now) if a.now else league_now()
    run_id = f"{now.isoformat()}-injury-drafts"
    try:
        out = idr.run(Path(a.base_path), now, run_id=run_id, dry_run=(a.cmd == "candidates"))
    except idr.InjuryDraftsConfigError as e:
        print(f"CONFIG: {e}")
        return 2
    if a.cmd == "candidates":
        print(json.dumps({k: out[k] for k in ("candidates", "blocked", "candidate_list", "blocked_list",
                                             "coverage")},
                         indent=1, ensure_ascii=False))
    print(out["detail"])
    return 0


if __name__ == "__main__":
    sys.exit(main())
