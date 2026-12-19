#!/usr/bin/env python3
"""
il_cards.py -- IW2: the afternoon run's mid-week IL cards in Nick's GM (modules/flag_cards.post_il).

    python scripts/il_cards.py post [--now ISO]

After the afternoon run's IL check (its run row's "il_watch" block), each open mid-week IL flag whose card isn't on his
page yet -- a change made today, or the player brought up sitting in a starting slot tonight -- goes to his GM before
tip. No model call; no other card is touched (the nightly renews and closes them). Needs GM_WORKER_URL and
GM_UPLOAD_TOKEN in the environment (the workflow's step; never printed). Writes output/injury_drafts.json (state).

Exit 0 (a Worker that can't be reached is named, not a failure: the nightly sends the card), or 2 on a config error.
"""

from __future__ import annotations

import argparse
import sys
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))


def main(argv=None) -> int:
    from modules import flag_cards as fc
    from modules import injury_drafts as idr
    from modules.league_clock import league_now
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--base-path", default=str(ROOT))
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("post")
    p.add_argument("--now", help="ISO time on the league clock (tests)")
    a = ap.parse_args(argv)
    now = datetime.fromisoformat(a.now) if a.now else league_now()
    try:
        out = fc.post_il(Path(a.base_path), now)
    except idr.InjuryDraftsConfigError as e:
        print(f"CONFIG: {e}")
        return 2
    print(out["detail"])
    return 0


if __name__ == "__main__":
    sys.exit(main())
