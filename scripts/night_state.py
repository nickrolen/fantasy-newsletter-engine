#!/usr/bin/env python3
"""
night_state.py -- the hub on display, on the night's marker (FX1, 12-23; bug hunt A7,
A8 and A14). STANDARD LIBRARY ONLY, like scripts/run_guard.py, whose rule this feeds.

    python3 scripts/night_state.py published --base-path engine --state-dir state --skip N
        after the workflow's publish step succeeded: output/nightly_last.json's "published"
        becomes the run just made (its row in output/nightly_runs.jsonl after the first N),
        in both trees (a later step copies the engine's back over the state's)
    python3 scripts/night_state.py done --base-path engine
        exit 0 when tonight's nightly ran OK and its hub is published (run_guard.night_done),
        else 1: a pre-tip run closes the failure issue only then
"""

from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import run_guard as rg                                   # noqa: E402

RUNS_REL = "output/nightly_runs.jsonl"


def record_published(base, state_dir, skip: int, now: datetime = None) -> dict:
    """The marker with "published" set, written in both trees; None when no nightly has written one yet."""
    base = Path(base)
    if rg.read_marker(base) is None:
        return None
    lines = [x for x in (base / RUNS_REL).read_text(encoding="utf-8").splitlines() if x.strip()]
    rows = [json.loads(x) for x in lines[int(skip):]]
    built = [r for r in rows if r.get("outcome") in ("ok", "locked")]
    if not built:
        raise rg.GuardError("no run after the first " + str(skip) + " rows built a hub: nothing was published by it")
    at = (now or datetime.now(timezone.utc)).astimezone(rg.league_zone(base))
    m = json.loads((base / rg.MARKER_REL).read_text(encoding="utf-8"))
    m["published"] = {"run_id": built[-1]["run_id"], "mode": built[-1]["mode"], "at": at.isoformat(timespec="seconds")}
    for root in (base, Path(state_dir)):
        (root / rg.MARKER_REL).write_text(json.dumps(m, indent=2, ensure_ascii=False), encoding="utf-8", newline="\n")
    return m


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="The hub on display, on the night's marker (standard library only)")
    ap.add_argument("what", choices=("published", "done"))
    ap.add_argument("--base-path", default=".")
    ap.add_argument("--state-dir")
    ap.add_argument("--skip", type=int, default=0)
    a = ap.parse_args(argv)
    if a.what == "done":
        day = datetime.now(timezone.utc).astimezone(rg.league_zone(a.base_path)).date()
        ok = rg.night_done(rg.read_marker(a.base_path), day)
        print(f"tonight's nightly ({day}): " + ("ran OK, and its hub is published" if ok else "not done"))
        return 0 if ok else 1
    m = record_published(a.base_path, a.state_dir or a.base_path, a.skip)
    print("no night recorded yet: nothing to mark" if m is None else
          f"on display: the {m['published']['mode']} run {m['published']['run_id']}, {m['published']['at']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
