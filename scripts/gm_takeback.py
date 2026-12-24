#!/usr/bin/env python3
"""
gm_takeback.py -- take back the last trade two managers accepted through their GMs (FX7, bug hunt D15).

An accepted offer is told to every manager's GM for two weeks as an agreed trade. When it was a test, or it
fell through, that is wrong. Nick runs this on his machine (as gm_invite.py: through wrangler, after
`npx wrangler login` has been done in deploy\\gm-worker).

    python scripts\\gm_takeback.py Nick Garrett            take back their last accepted trade
    python scripts\\gm_takeback.py Nick Garrett --dry-run  print what it would run, change nothing

It changes one row of the GM chat's database, "accepted" -> "undone": no GM is told about the trade any more, both
managers' cards read "Taken back", and they can send each other offers again. It doesn't touch Yahoo, the ledger or
the group chat. Nothing accepted between the two: it says so and changes nothing.
"""

from __future__ import annotations

import argparse
import json
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
WORKER = ROOT / "deploy" / "gm-worker"


def sql_for(a: str, b: str) -> str:
    """The one statement. The pair as the Worker writes it (src/offers.js pairOf: the two names, sorted)."""
    pair = "|".join(sorted([a, b])).replace("'", "''")
    return ("UPDATE offers SET state = 'undone', finished = CAST(strftime('%s', 'now') AS INTEGER) WHERE id = "
            f"(SELECT id FROM offers WHERE pair = '{pair}' AND state = 'accepted' ORDER BY finished DESC LIMIT 1) "
            "RETURNING trade, accepted_at")


def rows_of(out: str) -> list:
    """The rows in wrangler's --json answer ([{"results": [...], ...}]). RAISES ValueError when it isn't that."""
    d = json.loads(out[out.index("["):])
    return [r for x in d for r in (x.get("results") or [])]


def main(argv=None) -> int:
    from modules.data_loader import MANAGERS
    ap = argparse.ArgumentParser(description="Take back the last trade two managers accepted through their GMs.")
    ap.add_argument("manager")
    ap.add_argument("other")
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--local", action="store_true", help="the local test database (wrangler dev), not Cloudflare's")
    a = ap.parse_args(argv)
    two = []
    for typed in (a.manager, a.other):
        hit = [m for m in MANAGERS if m.casefold() == typed.strip().casefold()]
        if not hit:
            print(f"REFUSED: {typed!r} is not a manager ({', '.join(MANAGERS)})")
            return 1
        two.append(hit[0])
    if two[0] == two[1]:
        print("REFUSED: a trade has two managers")
        return 1
    sql = sql_for(*two)
    npx = shutil.which("npx")
    cmd = [npx or "npx", "wrangler", "d1", "execute", "gm-chat", "--local" if a.local else "--remote", "--json",
           "--command", sql]
    if a.dry_run:
        print("Would run (in deploy\\gm-worker):", " ".join(cmd[:7]), "--command", repr(sql))
        return 0
    if not npx:
        print("REFUSED: npx isn't on this machine's PATH: install Node.js first (deploy\\gm-worker\\README.md)")
        return 1
    # wrangler prints emoji: read its output as UTF-8 (Windows' default code page can't)
    r = subprocess.run(cmd, cwd=WORKER, capture_output=True, text=True, encoding="utf-8", errors="replace")
    if r.returncode != 0:
        print("REFUSED: wrangler couldn't take it back:\n" + (r.stderr or r.stdout)[-1500:])
        return 1
    try:
        rows = rows_of(r.stdout)
    except ValueError:
        print("wrangler ran, but its answer couldn't be read. Look at both managers' cards:\n" + r.stdout[-1500:])
        return 1
    if not rows:
        print(f"Nothing to take back: no accepted trade between {two[0]} and {two[1]}.")
        return 0
    print(f"Taken back (accepted {str(rows[0].get('accepted_at') or '')[:10]}): {rows[0].get('trade')}")
    print("No GM is told about it any more, and both managers' cards say so.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
