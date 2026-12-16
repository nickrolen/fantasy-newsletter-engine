#!/usr/bin/env python3
"""
build_grades.py -- write data/historical/GRADES.json: the letters, lines and
chips League > History shows for every graded draft pick, manager's draft and
past trade (modules/grades says how each is graded).

    python scripts/build_grades.py           grade everything and write the file
    python scripts/build_grades.py --check   grade in memory and compare (exit 1 if it differs)

Reads only; writes only the one file (engine data: commit it), and leaves it
alone when nothing but the build time would change. Run at the season reset,
after build_draft_round_values.py, and again once the new draft's keepers are
recorded (modules/season_reset's "grades" and "grades_kept" steps). Prints
counts, no names.
"""
from __future__ import annotations

import argparse
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))


def summary(obj: dict) -> list:
    """The file's counts and letter distributions, as lines."""
    sides = [s for t in obj["trades"] for s in t["sides"].values()]
    out = [f"{len(obj['picks'])} picks in {', '.join(obj['drafts'])}; {len(obj['managers'])} manager drafts; "
           f"{len(sides)} trade sides"]
    for name, rows in (("picks", obj["picks"]), ("manager drafts", obj["managers"]), ("trade sides", sides)):
        c = Counter(r["letter"] for r in rows)
        out.append(f"  {name}: " + ", ".join(f"{a} {c[a]}" for a, _lo in obj["config"]["letters"] if c[a]))
    out.append("  vs projection: " + ", ".join(f"{s} {len(v)}" for s, v in obj["vs_projection"].items()))
    return out


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--check", action="store_true", help="compare with a fresh build; write nothing")
    a = ap.parse_args(argv)
    from modules import grades as G
    from modules.league_clock import league_now
    at = league_now().isoformat(timespec="seconds")
    if a.check:
        old = G.load(ROOT)
        new = G.build(ROOT, built_at=at, previous=old)
        same = G.same_grades(old, new)
        print(f"{G.FILE.as_posix()}: {'identical' if same else 'missing' if old is None else 'DIFFERS from a rebuild'}")
        print("\n".join(summary(new)))
        return 0 if same else 1
    obj, changed = G.write(ROOT, built_at=at)
    print(f"{'Wrote' if changed else 'Unchanged:'} {G.FILE.as_posix()} ({(ROOT / G.FILE).stat().st_size:,} bytes, "
          f"built {obj['built_at']})")
    print("\n".join(summary(obj)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
