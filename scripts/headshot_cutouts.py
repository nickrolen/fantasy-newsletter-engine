#!/usr/bin/env python3
"""
headshot_cutouts.py -- cut-out headshots for the player card's hero band
(PC1; modules/headshot_cutouts.py). Run on Nick's desk: it needs rembg.

    python scripts\\headshot_cutouts.py               make the missing or stale ones
    python scripts\\headshot_cutouts.py --force       redo every one
    python scripts\\headshot_cutouts.py sheet         the contact sheet only
    python scripts\\headshot_cutouts.py reject "<Player Name>"   show his photo framed instead
    python scripts\\headshot_cutouts.py allow "<Player Name>"    undo a reject

Making them writes assets\\headshots\\cutouts\\<slug>.webp beside the photos
(private state) and the contact sheet _to_delete\\cutouts\\sheet.html, every
cut-out on the team colours: open it in a browser and look each one over
once. A wrong one: reject it. Then: python scripts\\state.py push

Setup, once: python -m pip install rembg   (the first run downloads its model)
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

SHEET = Path("_to_delete") / "cutouts" / "sheet.html"


def main(argv=None, out=print, remover=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--base-path", default=str(ROOT))
    ap.add_argument("--force", action="store_true", help="redo every cut-out")
    ap.add_argument("cmd", nargs="?", default="make", choices=("make", "sheet", "reject", "allow"))
    ap.add_argument("name", nargs="?")
    a = ap.parse_args(argv)
    from modules import headshots as hs, headshot_cutouts as hc
    base = Path(a.base_path)
    try:
        if a.cmd in ("reject", "allow"):
            if not a.name:
                out(f"REFUSED: {a.cmd} needs a player's name in quotes")
                return 1
            f = hs.find(a.name, hs.library(base))
            if f is None:
                out(f"REFUSED: no photo in the library matches '{a.name}' (python scripts\\headshots.py missing)")
                return 1
            changed = hc.set_rejected(base, f.stem, a.cmd == "reject")
            out((f"{a.cmd.upper()}ED: {f.stem}" if changed else f"NO CHANGE: {f.stem} was already "
                 + ("rejected" if a.cmd == "reject" else "allowed"))
                + (" (his card shows the framed photo)" if a.cmd == "reject" else " (his card shows the cut-out)"))
            if changed:
                out(hs.PUSH_HINT)
            return 0
        bad = 0
        if a.cmd == "make":
            rows = hc.make_all(base, remover, force=a.force)
            counts = {}
            for r in rows:
                counts[r["status"]] = counts.get(r["status"], 0) + 1
                if r["status"] == "failed":
                    out(f"  FAILED {r['slug']}: {r['detail']}")
            made = [r["bytes"] for r in rows if r["status"] in ("made", "skipped") and r["bytes"]]
            out(", ".join(f"{v} {k}" for k, v in sorted(counts.items())) or "no photos in the library")
            if made:
                out(f"Cut-outs: {len(made)}, {sum(made):,} B in all, largest {max(made):,} B.")
            if counts.get("made"):
                out(hs.PUSH_HINT)
            bad = counts.get("failed", 0)
        n = hc.contact_sheet(base, base / SHEET)
        out(f"Contact sheet: {SHEET} ({n} cut-outs). Open it and look each one over; "
            "a wrong one: python scripts\\headshot_cutouts.py reject \"<Player Name>\"")
        return 1 if bad else 0
    except hs.HeadshotError as e:
        out(f"REFUSED: {e}")
        return 1


if __name__ == "__main__":
    sys.exit(main())
