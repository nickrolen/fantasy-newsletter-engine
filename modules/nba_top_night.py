"""
nba_top_night.py -- last night's best games across the WHOLE NBA by fantasy
points, for Home's "Last night" (LN1, claude/HANDOFF_LN1_LAST_NIGHT_TOP5_
2026-12-02.md). Nick, 12-02: "the top, say 5, games of the previous night,
regardless of fantasy team, by total FP scored"; free agents and bench games
included; the whole NBA ("a builder job, this seems necessary"): the nightly's
other daily lines cover only the rostered players and the free agents the hub
names (player_actuals), so a deep-bench free agent's big night was missed.

THE ROUTE ("sort", 2 Yahoo calls a night)
    1. league/<league key>/players;sort=PTS;sort_type=date;sort_date=<day>;
       start=0;count=25/stats;type=date;date=<day>
       Yahoo's players collection for the league: every player in the game
       (no status filter -- Yahoo's statuses A, FA, W, T and K are each a
       subset, and none means all; the handoff's "status=ALL" is not one of
       Yahoo's values), sorted by fantasy points on that day (Yahoo's player
       filters: sort=PTS, sort_type=date with sort_date, for basketball), with
       each player's league-scoped line for the day: the league's eleven
       scoring categories by Yahoo stat id, and Yahoo's own total.
    2. players;player_keys=<those 25>/stats;type=date;date=<day>
       The game-scoped line player_actuals already reads (one definition:
       player_actuals.game_stats_uri): games played (stat 0) and minutes
       (stat 2). One call.
    Not measured here (the builder has no network): scripts/nba_top_dry_run.py
    makes the real calls once on Nick's machine and prints the result.

THE FALLBACK ROUTE ("scan"; ROUTE below picks): page through every player in
    the game with that day's league-scoped lines, 25 a call, score them all
    here and keep the top 25, then call 2. About 45-50 calls (Yahoo's NBA game
    lists every player, active or not). Only if the sort route turns out not to
    exist or not to be reliable; the dry run's --scan measures it beside the
    sort route.

THE POINTS ARE OURS, never a Yahoo total taken on trust: each player's
    categories (player_actuals.parse_cats) scored at the league's values
    (player_actuals.cat_points, the config's yahoo_settings.stat_values), and
    they must equal Yahoo's total to the cent (player_actuals.check_cats), the
    same function and rule as every cached day. Games played and minutes from
    the game-scoped line (player_actuals.games_value, parse_minutes); a player
    who did not play is dropped. A minutes problem leaves that player's minutes
    empty (they are shown nowhere yet); anything else RAISES.

THE CHECKS (each RAISES NbaTopError naming the player; the nightly records it
    and goes on, and the card falls back):
    - sorted: down Yahoo's own order, our points never rise (to the cent). A
      sort by anything but the league's fantasy points shows here.
    - covered: every player the run already tracks (player_actuals: the
      rostered players and the free agents the hub names) who played that day
      and scored more than the list's last entry is in the list. A sort that
      skipped someone shows here.
    - the league log: every rostered player in the list (the league log's rows
      for that day, matched by name through PlayerIndex) has the log's
      fantasy points for that night, to the cent (check_log; the card runs it
      again on the hub's own log).
    - never a day on or after today on the league clock (write, fetch): the
      same guard as player_actuals.write.

THE FILE (output/nba_top_night.json; league state, merge cloud_wins: a cloud
    run writes it and a later run that day reads it, and Nick's own builds get
    it with `state.py pull`). It holds only NBA facts, no league fact:
    {"version": 1, "day": "YYYY-MM-DD", "fetched_at", "route", "calls",
     "seconds", "top": [{"pid", "name", "nba", "points", "minutes"}]}
    the top 25 by our points, then name. Written atomically, compact.

WHEN: every run that builds the hub, in its actuals step, when the file is not
    for last night (the day before today on the league clock). So the 12:05 AM
    nightly fetches it, and the afternoon, refresh and pre-tip runs reuse it.
"""

from __future__ import annotations

import json
import time
from datetime import date, datetime
from pathlib import Path
from typing import Callable, Dict, List, Optional

RELPATH = Path("output") / "nba_top_night.json"
VERSION = 1
TOP_N = 25                  # stored; the card shows 5 (hub_v2.home.TOP_SHOWN)
PAGE = 25                   # Yahoo's most players a call
ROUTE = "sort"              # "sort" (2 calls) or "scan" (every player, ~45-50 calls)
SCAN_MAX_CALLS = 80         # the scan stops and RAISES past this many pages
TOL = 0.011                 # to the cent (player_actuals.CAT_TOL)


class NbaTopError(RuntimeError):
    """The night's NBA-wide lines can't be fetched, checked or read; named."""


# =============================================================================
# the requests
# =============================================================================

def top_uri(league_key: str, d: date, start: int = 0, count: int = TOP_N) -> str:
    iso = d.isoformat()
    return (f"league/{league_key}/players;sort=PTS;sort_type=date;sort_date={iso};start={start};count={count}"
            f"/stats;type=date;date={iso}")


def scan_uri(league_key: str, d: date, start: int) -> str:
    return f"league/{league_key}/players;start={start};count={PAGE}/stats;type=date;date={d.isoformat()}"


# =============================================================================
# reading Yahoo's responses
# =============================================================================

def parse_page(raw: dict, d: date, header: dict) -> List[dict]:
    """[{"pid", "name", "nba", "row": {category: Yahoo's raw value}, "total"}]
    in Yahoo's order, from one league-scoped players/stats page. A shape this
    code doesn't read RAISES, naming what the response carried."""
    from . import nba_seasons as ns
    iso = d.isoformat()
    try:
        entries = ns._numbered(ns.players_block(raw))
    except ns.ShapeError as e:
        raise NbaTopError(f"Yahoo's {iso} players page: {e}") from e
    out = []
    for i, entry in enumerate(entries):
        parts = (entry or {}).get("player") if isinstance(entry, dict) else None
        if not isinstance(parts, list) or len(parts) < 2:
            raise NbaTopError(f"Yahoo's {iso} players page: player entry {i} is not [meta, stats]")
        meta, rest = ns._merge(parts[0]), ns._merge(parts[1:])
        if "player_id" not in meta:
            raise NbaTopError(f"Yahoo's {iso} players page: player entry {i} has no player_id ({sorted(meta)})")
        pid = int(meta["player_id"])
        name = (meta.get("name") or {}).get("full") if isinstance(meta.get("name"), dict) else None
        if not name:
            raise NbaTopError(f"Yahoo's {iso} players page: player {pid} has no name")
        ps = rest.get("player_stats")
        if not isinstance(ps, dict):
            raise NbaTopError(f"Yahoo's {iso} players page: {name} has no player_stats ({sorted(rest)})")
        cov = _cover(ps)
        if cov != ("date", iso):
            raise NbaTopError(f"Yahoo's {iso} players page: {name}'s stats cover {cov[0]!r} {cov[1]!r}, "
                              f"not the day {iso} (player_stats keys {sorted(ps)}"
                              + (f", its '0': {ps['0']!r}" if isinstance(ps.get('0'), dict) else "") + ")")
        raw_stats = {}
        for s in ps.get("stats") or []:
            st = (s or {}).get("stat") or {}
            raw_stats[str(st.get("stat_id"))] = st.get("value")
        row = {}
        for c in header["order"]:
            sid = ns.YAHOO_IDS.get(c)
            if sid is None:
                raise NbaTopError(f"the league scores {c}, which has no Yahoo stat id here "
                                  f"(nba_seasons.YAHOO_IDS knows {sorted(ns.YAHOO_IDS)})")
            if sid in raw_stats:
                row[c] = raw_stats[sid]
                continue
            comp = next((cid for cid, pair in ns.COMPOSITES.items() if c in pair and cid in raw_stats), None)
            if comp is None:
                raise NbaTopError(f"Yahoo's {iso} line for {name} carries no stat {sid} ({c}); it carries "
                                  f"{sorted(raw_stats)}")
            v = str(raw_stats[comp] or "")
            a, _, b = v.partition("/")
            row[c] = (a if ns.COMPOSITES[comp][0] == c else b).strip() or "-"
        pp = rest.get("player_points")
        if not isinstance(pp, dict) or "total" not in pp:
            raise NbaTopError(f"Yahoo's {iso} line for {name} has no player_points total ({sorted(rest)})")
        pcov = _cover(pp)
        if pcov[0] is not None and pcov != ("date", iso):
            raise NbaTopError(f"Yahoo's {iso} line for {name}: its points cover {pcov[0]!r} "
                              f"{pcov[1]!r}, not the day")
        team = meta.get("editorial_team_abbr")
        out.append({"pid": pid, "name": str(name), "nba": str(team).upper() if team else "",
                    "row": row, "total": pp["total"]})
    return out


def _cover(block: dict) -> tuple:
    """(coverage_type, date) of a player_stats / player_points block: Yahoo's
    JSON puts them on the block itself or in its "0" entry (as nba_seasons.
    _coverage reads a season's); (None, None) when neither has them."""
    for src in (block, block.get("0") if isinstance(block.get("0"), dict) else {}):
        if "coverage_type" in src:
            return (str(src.get("coverage_type")),
                    None if src.get("date") is None else str(src.get("date")))
    return (None, None)


def _played(row: dict) -> bool:
    """A league-scoped line with any number in it (Yahoo's "-" everywhere on a
    day he didn't play)."""
    return any(v not in ("-", "", None) for v in row.values())


def score(entries: List[dict], game_raw: dict, d: date, header: dict) -> List[dict]:
    """[{"pid", "name", "nba", "points", "minutes"}] for the entries that
    PLAYED, in the entries' order: our points (player_actuals' scoring),
    checked against Yahoo's total to the cent; games played and minutes from
    the game-scoped response."""
    from . import player_actuals as pa
    gst = pa.parse_game_stats(game_raw)
    out = []
    for e in entries:
        who, pid = e["name"], e["pid"]
        if pid not in gst or gst[pid][pa.GP_STAT] is None:
            raise NbaTopError(f"Yahoo returned no {d} games-played stat for {who}")
        try:
            g = pa.games_value(gst[pid][pa.GP_STAT], who, d)
            cats = pa.parse_cats(e["row"], header, who, d, g)
            total = pa._num(e["total"])
            pa.check_cats(cats, header, 0.0 if total is None else total, who, d)
        except pa.ActualsError as x:
            raise NbaTopError(str(x)) from x
        if g == 0:
            continue
        try:
            mins = pa.parse_minutes(gst[pid][pa.MIN_STAT], who, d, g)
        except pa.MinutesError:
            mins = None
        out.append({"pid": pid, "name": who, "nba": e["nba"], "points": round(pa.cat_points(cats, header), 2),
                    "minutes": mins})
    return out


def ranked(rows: List[dict]) -> List[dict]:
    """By points, then name (the card's tie order)."""
    return sorted(rows, key=lambda r: (-float(r["points"]), r["name"]))


def check_sorted(rows: List[dict], d: date) -> None:
    """Yahoo's order, our points: never rising (to the cent)."""
    for a, b in zip(rows, rows[1:]):
        if float(b["points"]) > float(a["points"]) + TOL:
            raise NbaTopError(f"Yahoo's {d} sort is not by the league's fantasy points: {b['name']} "
                              f"({b['points']}) comes after {a['name']} ({a['points']})")


# =============================================================================
# the fetch
# =============================================================================

class Counted:
    """get(uri) with a call count (every request, a failed one included)."""

    def __init__(self, get: Callable[[str], dict]):
        self._get, self.calls, self.uris = get, 0, []

    def __call__(self, uri: str) -> dict:
        self.calls += 1
        self.uris.append(uri)
        try:
            return self._get(uri)
        except NbaTopError:
            raise
        except Exception as e:                       # network, auth, parse
            raise NbaTopError(f"Yahoo request failed ({type(e).__name__}: {e}): {uri}") from e


def _guard(d: date, today: date) -> None:
    if d >= today:
        raise NbaTopError(f"refusing {d}: on or after today ({today}), a league day that has not finished")


def fetch(get: Callable[[str], dict], league_key: str, game_key: str, d: date, header: dict, today: date,
          route: str = None) -> dict:
    """The file's blob for day d (the module docstring). get(uri) -> Yahoo's
    raw JSON. RAISES NbaTopError on any request, shape or check failure."""
    from . import player_actuals as pa
    _guard(d, today)
    route = route or ROUTE
    g = get if isinstance(get, Counted) else Counted(get)
    c0, t0 = g.calls, time.perf_counter()
    if route == "sort":
        entries = parse_page(g(top_uri(league_key, d)), d, header)
        if not entries:
            raise NbaTopError(f"Yahoo's {d} sorted players page is empty")
        rows = score(entries, g(pa.game_stats_uri(game_key, [e["pid"] for e in entries], d)), d, header)
        check_sorted(rows, d)
    elif route == "scan":
        rows = scan(g, league_key, game_key, d, header)
    else:
        raise NbaTopError(f"unknown route {route!r}: 'sort' or 'scan'")
    top = ranked(rows)[:TOP_N]
    return {"version": VERSION, "day": d.isoformat(), "route": route, "calls": g.calls - c0,
            "seconds": round(time.perf_counter() - t0, 2), "top": top}


def scan(get: Counted, league_key: str, game_key: str, d: date, header: dict) -> List[dict]:
    """The fallback route: every player's league-scoped line for day d, 25 a
    call, scored here; then the game-scoped line of the best 25 (one call)."""
    from . import player_actuals as pa
    played, start = [], 0
    while True:
        if get.calls >= SCAN_MAX_CALLS:
            raise NbaTopError(f"the {d} scan passed {SCAN_MAX_CALLS} calls at player {start}: stopped")
        page = parse_page(get(scan_uri(league_key, d, start)), d, header)
        for e in page:
            if not _played(e["row"]):
                continue
            try:
                cats = pa.parse_cats(e["row"], header, e["name"], d, 1)
            except pa.ActualsError as x:
                raise NbaTopError(str(x)) from x
            played.append(dict(e, points=round(pa.cat_points(cats, header), 2)))
        if len(page) < PAGE:
            break
        start += PAGE
    best = ranked(played)[:TOP_N]
    if not best:
        return []
    return score(best, get(pa.game_stats_uri(game_key, [e["pid"] for e in best], d)), d, header)


# =============================================================================
# the checks against what the run already knows
# =============================================================================

def check_tracked(top: List[dict], actuals: Optional[dict], d: date, n: int = TOP_N) -> int:
    """Every player player_actuals tracks who played on d and scored more than
    the list's last entry is in the list (by Yahoo id). Returns how many were
    checked. A short list (under n) must hold everyone who played."""
    if not actuals:
        return 0
    iso = d.isoformat()
    ids = {int(r["pid"]) for r in top}
    floor = min(float(r["points"]) for r in top) if len(top) >= n and top else float("-inf")
    checked = 0
    for pid, rec in (actuals.get("players") or {}).items():
        v = (rec.get("days") or {}).get(iso)
        if not v or int(v[1]) != 1:
            continue
        checked += 1
        if float(v[0]) > floor + TOL and int(pid) not in ids:
            raise NbaTopError(f"Yahoo's {d} list missed {rec.get('name')} ({v[0]} points, above the list's "
                              f"last, {floor if floor != float('-inf') else 'a short list'}): the sort isn't "
                              "reliable")
    return checked


def day_rows(lineups, d: date):
    """The league log's rows for day d as a PlayerIndex {log name: row}; a
    player twice that day (traded mid-day) keeps the row with points."""
    from .data_loader import PlayerIndex
    out = PlayerIndex()
    if lineups is None or len(lineups) == 0:
        return out
    day = lineups[lineups["date"].astype(str).str[:10] == d.isoformat()]
    for r in day.to_dict("records"):
        n = str(r["player_name"])
        have = out.get(n)
        if have is None or (_fp(have) is None and _fp(r) is not None):
            out[n] = r
    return out


def _fp(r) -> Optional[float]:
    v = r.get("fantasy_points")
    try:
        f = float(v)
    except (TypeError, ValueError):
        return None
    return None if f != f else f


def match_log(top: List[dict], rows, actuals: Optional[dict] = None) -> Dict[int, dict]:
    """{pid: log row} for the list's rostered players: Yahoo's name through
    PlayerIndex, then the actuals cache's spelling of the same id."""
    out = {}
    for r in top:
        hit = rows.canonical(r["name"])
        if hit is None and actuals:
            alt = ((actuals.get("players") or {}).get(str(r["pid"])) or {}).get("name")
            hit = rows.canonical(alt) if alt else None
        if hit is not None:
            out[int(r["pid"])] = rows[hit]
    return out


def check_log(top: List[dict], rows, d: date, actuals: Optional[dict] = None) -> Dict[int, dict]:
    """match_log, and each rostered player's points equal the log's for the
    night (to the cent). A log row without points (no game in the log) is a
    mismatch too. RAISES NbaTopError naming him."""
    m = match_log(top, rows, actuals)
    for r in top:
        lr = m.get(int(r["pid"]))
        if lr is None:
            continue
        fp = _fp(lr)
        if fp is None or abs(fp - float(r["points"])) > TOL:
            raise NbaTopError(f"{r['name']} {d}: {r['points']} points from Yahoo's line, but the league log "
                              f"has {fp if fp is not None else 'no points'}")
    return m


# =============================================================================
# the file
# =============================================================================

def path(base=".") -> Path:
    return Path(base) / RELPATH


def validate(blob, where=str(RELPATH)) -> dict:
    if not isinstance(blob, dict) or blob.get("version") != VERSION:
        raise NbaTopError(f"{where}: not version {VERSION}")
    try:
        date.fromisoformat(str(blob["day"]))
    except (KeyError, ValueError):
        raise NbaTopError(f"{where}: no day")
    top = blob.get("top")
    if not isinstance(top, list):
        raise NbaTopError(f"{where}: no top list")
    for i, r in enumerate(top):
        if (not isinstance(r, dict) or not isinstance(r.get("pid"), int) or not r.get("name")
                or not isinstance(r.get("points"), (int, float)) or isinstance(r.get("points"), bool)
                or not isinstance(r.get("nba"), str)
                or not (r.get("minutes") is None or isinstance(r.get("minutes"), int))):
            raise NbaTopError(f"{where}: entry {i} is malformed")
    if [r["pid"] for r in ranked(top)] != [r["pid"] for r in top]:
        raise NbaTopError(f"{where}: the list isn't in points-then-name order")
    return blob


def load(base=".") -> Optional[dict]:
    """The file, validated, or None when there is none. RAISES NbaTopError
    on a malformed one."""
    p = path(base)
    if not p.is_file():
        return None
    try:
        blob = json.loads(p.read_text(encoding="utf-8"))
    except ValueError as e:
        raise NbaTopError(f"{RELPATH} isn't JSON: {e}") from e
    return validate(blob)


def read(base=".") -> Optional[dict]:
    """load() for the hub: a bad file is {"error"}, never raised."""
    try:
        return load(base)
    except NbaTopError as e:
        return {"error": str(e).splitlines()[0][:300]}


def write(base, blob: dict, today: date) -> None:
    _guard(date.fromisoformat(blob["day"]), today)
    validate(blob)
    from .data_loader import atomic_write_json
    atomic_write_json(path(base), blob, indent=None, separators=(",", ":"))


# =============================================================================
# the nightly's step (modules/nightly.step_actuals)
# =============================================================================

def refresh(base, *, source, today: date, lineups=None, actuals: Optional[dict] = None,
            now: Optional[datetime] = None) -> dict:
    """Fetch last night's list when the file isn't for it, check it, write it.
    source: player_actuals' YahooSource (its .lg and .game_key: the same Yahoo
    session). Returns {"day", "kept" (the file was already last night's),
    "route", "calls", "seconds", "top", "tracked"}. RAISES NbaTopError."""
    from datetime import timedelta
    from . import player_actuals as pa
    from .data_loader import load_lineups
    d = today - timedelta(days=1)
    have = load(base)
    if have is not None and have["day"] == d.isoformat():
        return {"day": d.isoformat(), "kept": True, "route": have.get("route"), "calls": 0, "seconds": 0.0,
                "top": len(have["top"]), "tracked": None}
    lg = getattr(source, "lg", None)
    if lg is None or not hasattr(lg, "yhandler"):
        raise NbaTopError("the run's Yahoo source has no league session (lg.yhandler)")
    blob = fetch(lambda u: lg.yhandler.get(u), str(lg.league_id), str(source.game_key), d,
                 pa.scoring_header(base), today)
    if actuals is None:
        actuals = pa.load(base, required=False)
    tracked = check_tracked(blob["top"], actuals, d)
    if lineups is None:
        lineups = load_lineups(Path(base) / "data" / "LINEUPS.xlsx")
    rows = day_rows(lineups, d)
    if len(rows) == 0 and blob["top"]:
        raise NbaTopError(f"the league log has no rows for {d} yet: the rostered players can't be checked")
    check_log(blob["top"], rows, d, actuals)
    from .league_clock import league_now
    blob["fetched_at"] = (now or league_now()).isoformat(timespec="seconds")
    write(base, blob, today)
    return {"day": d.isoformat(), "kept": False, "route": blob["route"], "calls": blob["calls"],
            "seconds": blob["seconds"], "top": len(blob["top"]), "tracked": tracked}
