"""
fetch_nba_gamelogs.py -- past seasons' NBA game logs for the player cards, from
basketball-reference, into data/historical/NBA_GAMELOGS.json (PC2, 12-09;
the file and its rules: modules/nba_gamelogs.py).

    python scripts/fetch_nba_gamelogs.py --plan      no network: who, which seasons, how many
                                                      pages and minutes; writes nothing
    python scripts/fetch_nba_gamelogs.py --probe     fetch ONE page (the first planned), read it,
                                                      print what it holds; writes only the cache
    python scripts/fetch_nba_gamelogs.py             the whole fetch, then the league-log check,
                                                      then the file
    python scripts/fetch_nba_gamelogs.py --max-pages 300
                                                      stop after 300 pages (resumable: rerun it)
    --carded FILE                                     read the carded players from this Players side
                                                      file (default output/hub_players.json)

A separate script, not a mode of fetch_nba_seasons.py: that one's source is
Yahoo (and bbref's season totals), one page per SEASON; this one is one page
per PLAYER-season with its own cache, pace, plan and check. Sharing one
argparse would mix two rate limits and two resume rules.

Polite: one page every 3.2 s (basketball-reference allows 20 a minute), the
engine's bbref headers. Resumable: every page is cached as fetched under
data/.cache/ and never fetched again; stop any time (Ctrl+C) and run the same
command to go on. HTTP 429 stops at once (wait an hour, rerun). The file is
written only when every planned page is cached and the league-log check
passes. Exit 0: written; 2: stopped at --max-pages (rerun); 1: refused.
"""
from __future__ import annotations

import argparse
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from modules import nba_gamelogs as G         # noqa: E402


def _season_pages(base, missing, *, fetch, sleeper, state, log) -> None:
    """Last season's per-game page (the ids of players who debuted then),
    fetched once when no season page is cached."""
    for s in missing:
        cache = Path(base) / "data" / ".cache" / f"bbref_per_game_{s}.html"
        log(f"Fetching {s}'s per-game page for the players' ids ...")
        G.fetch_page(G.PER_GAME_URL.format(year=G.season_end_year(s)), cache, fetch=fetch, sleeper=sleeper,
                     state=state)


def main(argv=None, *, fetch=None, sleeper=time.sleep, log=print, now=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--base-path", default=".")
    ap.add_argument("--plan", action="store_true", help="no network: print the plan and stop")
    ap.add_argument("--probe", action="store_true", help="fetch and read one page, then stop")
    ap.add_argument("--max-pages", type=int, default=None, help="stop after this many pages (resumable)")
    ap.add_argument("--carded", default=None,
                    help="the hub's Players side file to read the carded players from (default "
                         "output/hub_players.json; a publish check's: _to_delete/publish_check/state_players.json)")
    a = ap.parse_args(argv)
    base = Path(a.base_path)
    from modules.data_loader import CURRENT_SEASON
    from modules import nba_seasons as ns
    stats = ns.stat_order(base)
    values = ns.stat_values(base)
    state: dict = {}

    p = G.plan(base, current=CURRENT_SEASON, carded=a.carded)
    if p["season_pages_missing"] and not a.plan:
        try:
            _season_pages(base, p["season_pages_missing"], fetch=fetch, sleeper=sleeper, state=state, log=log)
        except G.GamelogError as e:
            log(f"REFUSED: {e}")
            return 1
        p = G.plan(base, current=CURRENT_SEASON, carded=a.carded)
    log(f"Seasons {p['seasons'][0]} to {p['seasons'][-1]}. Players wanted: {p['want']} "
        f"({', '.join(f'{k} {v}' for k, v in sorted(p['why'].items()))}; a player can be several).")
    log(f"Matched to a basketball-reference id: {p['matched']}; ambiguous {len(p['ambiguous'])}; "
        f"unmatched {len(p['unmatched'])} (never fetched; listed below).")
    if p["season_pages_missing"]:
        log(f"No cached season page for {', '.join(p['season_pages_missing'])}: the run fetches it first "
            "(one page each), so these counts leave out that season's debuts.")
    log(f"Pages: {len(p['pages']) + p['cached']} ({p['cached']} cached, {len(p['pages'])} to fetch: "
        f"about {p['minutes']} min at one every {G.PACE} s).")
    for n, bids in sorted(p["ambiguous"].items()):
        log(f"  ambiguous: {n} -> {', '.join(bids)}")
    for n in p["unmatched"][:60]:
        log(f"  unmatched: {n}")
    if len(p["unmatched"]) > 60:
        log(f"  ... and {len(p['unmatched']) - 60} more unmatched")
    if a.plan:
        return 0

    if a.probe:
        if not p["pages"]:
            log("Nothing to probe: every planned page is cached.")
            return 0
        bid, s, n = p["pages"][0]
        log(f"Probe: {n} ({bid}) {s}: {G.page_url(bid, s)}")
        try:
            doc = G.get_page(base, bid, s, fetch=fetch, sleeper=sleeper, state=state)
            rows = G.parse_gamelog(doc, bid, s, stats)
        except G.GamelogError as e:
            log(f"REFUSED: {e}")
            return 1
        played = [r for r in rows if r[3] is not None]
        fp = sum(G.game_fp(r[3], stats, values) for r in played)
        log(f"Read {len(rows)} games: {len(played)} played ({fp:.1f} fantasy points, "
            f"{(fp / len(played)) if played else 0:.1f} a game), {len(rows) - len(played)} missed "
            f"({', '.join(sorted({r[5] for r in rows if r[5]})) or 'none'}). First: {rows[0]}")
        return 0

    done = 0
    try:
        for bid, s, n in p["pages"]:
            if a.max_pages is not None and done >= a.max_pages:
                log(f"Stopped at --max-pages {a.max_pages}: {len(p['pages']) - done} page(s) left. "
                    "Run the same command again to go on.")
                return 2
            G.get_page(base, bid, s, fetch=fetch, sleeper=sleeper, state=state)
            done += 1
            if done % 25 == 0:
                log(f"  {done} of {len(p['pages'])} pages ({n} {s})")
    except KeyboardInterrupt:
        log(f"Stopped by you after {done} page(s): they are cached; run the same command to go on.")
        return 2
    except G.GamelogError as e:
        log(f"STOPPED: {e}")
        return 1
    log(f"Every planned page is cached ({done} fetched now). Reading them ...")
    try:
        blob = G.build(base, p["match"], p["wanted"], stats)
    except G.GamelogError as e:
        log(f"REFUSED (nothing written): {e}")
        return 1
    import json
    hp = base / "data" / "historical" / "HISTORICAL_PLAYERLOG.json"
    rows = json.loads(hp.read_text(encoding="utf-8")) if hp.is_file() else []
    chk = G.league_check(blob, rows, values)
    ok, line = G.check_passes(chk)
    for sk, e in sorted(chk["seasons"].items()):
        log(f"  {sk}: {e['identical']} of {e['compared']} identical")
    log(("CHECK PASSED: " if ok else "CHECK DIFFERS (nothing written): ") + line)
    if not ok:
        for d in chk["differ"]:
            log(f"  {d['date']} {d['player']}: league log {d['log']}, fetched {d['fetched']}")
        return 1
    blob["check"] = {"compared": chk["compared"], "identical": chk["identical"],
                     "seasons": chk["seasons"]}
    path = G.write(base, blob, now)
    log(f"Wrote {path.relative_to(base).as_posix()}: {len(blob['players'])} players, "
        f"{sum(len(x['seasons']) for x in blob['players'].values())} player-seasons, "
        f"{path.stat().st_size:,} bytes.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
