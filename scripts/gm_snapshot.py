#!/usr/bin/env python3
"""
gm_snapshot.py -- build the GM chat's league snapshot, and push it to the GM
Worker (modules/gm_snapshot.py; claude/HUB_GM_CHAT_DESIGN_2026-12-01.md).
READ-ONLY on the league's files.

    python scripts\\gm_snapshot.py --out _to_delete\\gm\\snapshot.json     build only
    python scripts\\gm_snapshot.py --push                                  build and push

--push reads the Worker's address and the upload token from the environment
(GM_WORKER_URL, GM_UPLOAD_TOKEN: the cloud run's secrets). With either one
unset it says so and exits 0: the GM chat is optional, and a run never fails
for it. A push that fails exits 1 with the reason (the workflow step is
continue-on-error).
"""

from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Build (and push) the GM chat's league snapshot.")
    ap.add_argument("--out", default=None, help="write the snapshot here")
    ap.add_argument("--push", action="store_true", help="POST it to the GM Worker (env GM_WORKER_URL, GM_UPLOAD_TOKEN)")
    ap.add_argument("--base-path", default=str(ROOT))
    ap.add_argument("--hub-state", default=None, help="a scratch hub payload for the roster ratings (a local look)")
    a = ap.parse_args(argv)
    from modules import gm_snapshot as gs
    url, token = os.environ.get("GM_WORKER_URL", ""), os.environ.get("GM_UPLOAD_TOKEN", "")
    if a.push and not (url and token):
        print("GM snapshot: not pushed (GM_WORKER_URL or GM_UPLOAD_TOKEN is not set: the GM chat isn't set up)")
        if not a.out:
            return 0
    try:
        snap = gs.build_live(a.base_path, hub_state=a.hub_state)
    except Exception as e:                           # noqa: BLE001 -- said, and the run carries on
        print(f"GM snapshot: NOT BUILT: {type(e).__name__}: {e}")
        return 1
    miss = "; ".join(f"{k}: {v}" for k, v in snap["missing"].items())
    print(f"GM snapshot: {snap['chars']:,} characters ({snap['core_chars']:,} in the GM's core), {len(snap['teams'])} teams, "
          f"{len(snap.get('free_agents') or [])} free agents, built in {snap['seconds']} s"
          + (f"; missing {miss}" if miss else ""))
    if a.out:
        Path(a.out).parent.mkdir(parents=True, exist_ok=True)
        Path(a.out).write_text(gs.dumps(snap), encoding="utf-8")
        print(f"Wrote {a.out}")
    if a.push and url and token:
        try:
            res = gs.push(snap, url, token)
        except gs.SnapshotError as e:
            print(f"GM snapshot: NOT PUSHED: {e}")
            return 1
        print(f"GM snapshot: pushed ({res.get('stored', '?')})")
    return 0


if __name__ == "__main__":
    sys.exit(main())
