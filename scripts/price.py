#!/usr/bin/env python3
"""
price.py -- any moves, priced on demand (G1; modules/gm_price.py has the
grammar, the checks and how each number is priced). READ-ONLY.

    python scripts\\price.py "Nick: +Immanuel Quickley -Pascal Siakam"
    python scripts\\price.py "Nick: +Okongwu -Garland; +Quickley -Siakam"
    python scripts\\price.py "Nick: +Jalen Smith -Miles Bridges claim"
    python scripts\\price.py "Nick: hold Banchero"
    python scripts\\price.py "Nick: +Quickley -Siakam; weeks 7-9" --json out.json
    python scripts\\price.py check "Nick: +Quickley -Siakam"        (parse only)

Prints the short text (the same text a "Price:" issue's comment carries);
--json FILE also writes the full result. A refusal prints the reason and
exits 1. --no-grid skips Team > Schedule's day grid.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Price any moves for one manager (read-only).")
    ap.add_argument("request", nargs="+", help='e.g. "Nick: +Quickley -Siakam" (or: check "<request>")')
    ap.add_argument("--json", default=None, help="also write the full result here")
    ap.add_argument("--no-grid", action="store_true", help="skip the day grid")
    ap.add_argument("--base-path", default=str(ROOT))
    a = ap.parse_args(argv)
    from modules import gm_price
    from modules.data_loader import MANAGERS
    words = list(a.request)
    if words[0] == "check":
        try:
            print(gm_price.parse(" ".join(words[1:]), list(MANAGERS)))
        except gm_price.PriceRefused as e:
            print(f"REFUSED: {e}")
            return 1
        return 0
    try:
        res = gm_price.price_live(a.base_path, " ".join(words), with_grid=not a.no_grid)
    except gm_price.PriceRefused as e:
        print(f"REFUSED: {e}")
        return 1
    print(gm_price.summary_text(res))
    if a.json:
        Path(a.json).write_text(json.dumps(gm_price.public(res), indent=1, default=str, ensure_ascii=False),
                                encoding="utf-8")
        print(f"\nWrote {a.json}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
