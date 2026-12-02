#!/usr/bin/env python3
"""
gm_pack.py -- build the GM chat's data pack, and push it to the GM Worker
(modules/gm_pack.py; claude/GM_TOOLS_DESIGN_2026-12-02.md s.3). READ-ONLY on
the league's files: it reads only modules/gm_pack.INPUTS (the hub's payload,
its side file, the player cards, the published issues).

    python scripts\\gm_pack.py --out _to_delete\\gm\\pack.json      build only
    python scripts\\gm_pack.py --push                              build and push

--push reads the Worker's address and the upload token from the environment
(GM_WORKER_URL, GM_UPLOAD_TOKEN: the cloud run's secrets). With either one
unset it says so and exits 0: the GM chat is optional, and a run never fails
for it. A push that fails exits 1 with the reason (the workflow step is
continue-on-error). Only records whose hash changed are sent.
--state / --cards: a scratch payload (its <stem>_players.json beside it) and
cards file, for a local look.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Build (and push) the GM chat's data pack.")
    ap.add_argument("--out", default=None, help="write the pack here")
    ap.add_argument("--push", action="store_true", help="POST it to the GM Worker (env GM_WORKER_URL, GM_UPLOAD_TOKEN)")
    ap.add_argument("--base-path", default=str(ROOT))
    ap.add_argument("--state", default=None, help="a scratch hub payload (default output/hub_state.json)")
    ap.add_argument("--cards", default=None, help="a scratch cards file (default output/hub_cards.json)")
    a = ap.parse_args(argv)
    from modules import gm_pack as gp
    url, token = os.environ.get("GM_WORKER_URL", ""), os.environ.get("GM_UPLOAD_TOKEN", "")
    if a.push and not (url and token):
        print("GM pack: not pushed (GM_WORKER_URL or GM_UPLOAD_TOKEN is not set: the GM chat isn't set up)")
        if not a.out:
            return 0
    t0 = time.perf_counter()
    try:
        pack = gp.build(a.base_path, state=a.state, cards=a.cards)
    except Exception as e:                           # noqa: BLE001 -- said, and the run carries on
        print(f"GM pack: NOT BUILT: {type(e).__name__}: {e}")
        return 1
    miss = "; ".join(f"{k}: {v}" for k, v in pack["missing"].items())
    print(f"GM pack: {len(pack['records'])} records, {pack['chars']:,} characters, run {pack['run']}, "
          f"built in {pack['seconds']} s" + (f"; missing {miss}" if miss else ""))
    for s, v in gp.summary(pack).items():
        print(f"  {s}: {v['records']} records, {v['chars']:,} characters (largest {v['largest']:,}), "
              f"{v['search']} search lines")
    if a.out:
        Path(a.out).parent.mkdir(parents=True, exist_ok=True)
        Path(a.out).write_text(json.dumps(pack, ensure_ascii=False), encoding="utf-8")
        print(f"Wrote {a.out}")
    if a.push and url and token:
        try:
            res = gp.push(pack, url, token)
        except gp.PackError as e:
            print(f"GM pack: NOT PUSHED: {e}")
            return 1
        print(f"GM pack: pushed {res['sent']} changed records ({res['unchanged']} unchanged, "
              f"{res['deleted']} dropped) in {res['seconds']} s; {round(time.perf_counter() - t0, 1)} s in all")
    return 0


if __name__ == "__main__":
    sys.exit(main())
