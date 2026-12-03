#!/usr/bin/env python3
"""
nba_top_dry_run.py -- LN1's dry run: the real Yahoo calls for last night's top
games across the NBA, once, printed. WRITES NOTHING (no file, no state).

    python scripts\\nba_top_dry_run.py                    last night (the league clock)
    python scripts\\nba_top_dry_run.py --date 2026-12-01  another finished night
    python scripts\\nba_top_dry_run.py --scan             also the fallback route, compared

Prints: the route's top 10 with our points (the league's scoring, checked
against Yahoo's total to the cent) and minutes; the rostered players in the
top 25 against the league log for that night; the tracked players' check (no
one the run tracks scored more than the list's last and is missing); the call
count and seconds. With --scan, the same for the scan route, and whether the
two routes' top 25 agree. Exit 0 when every check passes, 1 otherwise.
"""

from __future__ import annotations

import argparse
import sys
import time
from datetime import date, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))


def _route(NT, get, lg_key, game_key, d, header, today, route, lineups, actuals, out) -> tuple:
    """(blob or None, ok)."""
    ok = True
    t0 = time.perf_counter()
    try:
        blob = NT.fetch(get, lg_key, game_key, d, header, today, route=route)
    except NT.NbaTopError as e:
        out(f"[{route}] FAILED after {get.calls} call(s): {e}")
        return None, False
    out(f"[{route}] {blob['calls']} call(s), {time.perf_counter() - t0:.2f} s; {len(blob['top'])} players kept")
    for i, r in enumerate(blob["top"][:10], 1):
        mins = "-" if r["minutes"] is None else str(r["minutes"])
        out(f"  {i:>2}. {r['name']} ({r['nba'] or '?'}) {r['points']:.2f} FP, {mins} min")
    rows = NT.day_rows(lineups, d)
    m = NT.match_log(blob["top"], rows, actuals)
    out(f"[{route}] rostered players in the top {len(blob['top'])}, against the league log for {d}: {len(m)}")
    for r in blob["top"]:
        lr = m.get(int(r["pid"]))
        if lr is None:
            continue
        fp = NT._fp(lr)
        same = fp is not None and abs(fp - float(r["points"])) <= NT.TOL
        out(f"  {r['name']}: {lr['manager']} ({lr['slot']}), ours {r['points']:.2f}, log "
            f"{'none' if fp is None else f'{fp:.2f}'} -- {'OK' if same else 'DIFFERS'}")
    try:
        NT.check_log(blob["top"], rows, d, actuals)
        out(f"[{route}] league-log check: PASS")
    except NT.NbaTopError as e:
        ok = False
        out(f"[{route}] league-log check: FAIL -- {e}")
    try:
        n = NT.check_tracked(blob["top"], actuals, d)
        out(f"[{route}] tracked-players check: PASS ({n} tracked players played that night)")
    except NT.NbaTopError as e:
        ok = False
        out(f"[{route}] tracked-players check: FAIL -- {e}")
    return blob, ok


def main(argv=None, *, get=None, base=None, today=None, out=print) -> int:
    from modules import nba_top_night as NT, player_actuals as pa
    from modules.data_loader import load_lineups
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--date", help="a finished league night, YYYY-MM-DD (default: last night)")
    ap.add_argument("--scan", action="store_true", help="also the fallback route (every player, ~45-50 calls)")
    a = ap.parse_args(argv)
    base = Path(base or ROOT)
    if today is None:
        from modules.league_clock import league_today
        today = league_today()
    d = date.fromisoformat(a.date) if a.date else today - timedelta(days=1)
    if get is None:
        from modules import season_performers as sp
        lg = sp.get_yahoo_league(base)              # fail-fast OAuth; never prompts
        lg_key = str(lg.league_id)
        get = lg.yhandler.get
    else:
        lg_key = "478.l.1"
    try:
        reconf = getattr(sys.stdout, "reconfigure", None)
        if reconf and out is print:
            reconf(errors="backslashreplace")       # an accented name on a cp1252 console
    except (ValueError, OSError):
        pass
    game_key = lg_key.split(".")[0]
    header = pa.scoring_header(base)
    lineups = load_lineups(base / "data" / "LINEUPS.xlsx")
    actuals = pa.load(base, required=False)
    out(f"LN1 dry run: {d} (today {today} on the league clock). Writes nothing.")
    ok = True
    g = NT.Counted(get)
    sort_blob, ok1 = _route(NT, g, lg_key, game_key, d, header, today, "sort", lineups, actuals, out)
    ok = ok and ok1
    if a.scan:
        g2 = NT.Counted(get)
        scan_blob, ok2 = _route(NT, g2, lg_key, game_key, d, header, today, "scan", lineups, actuals, out)
        ok = ok and ok2
        if sort_blob and scan_blob:
            same = [r["pid"] for r in sort_blob["top"]] == [r["pid"] for r in scan_blob["top"]]
            out(f"sort vs scan, top {NT.TOP_N}: {'the same players, the same order' if same else 'DIFFERENT'}")
            if not same:
                miss = {r["name"] for r in scan_blob["top"]} - {r["name"] for r in sort_blob["top"]}
                out(f"  in the scan's list, not the sort's: {', '.join(sorted(miss)) or '(order only)'}")
                ok = False
    out(f"calls: {g.calls + (g2.calls if a.scan else 0)} in all. {'ALL CHECKS PASS' if ok else 'A CHECK FAILED'}")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
