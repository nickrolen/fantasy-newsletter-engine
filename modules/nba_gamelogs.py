"""
nba_gamelogs.py -- every past NBA game of the players the hub shows, from
basketball-reference's game logs (PC2, 12-09; claude/HANDOFF_PC2_PLAYER_CARD_
REWORK_2026-12-09.md s.4; Nick, 12-09, the recommended option: "real NBA game
logs").

WHY IT EXISTS
    The card's "Fantasy points by game" picks a past season from a dropdown,
    and the Career tab's calendar shows every game of every season, played or
    missed. The league log (HISTORICAL_PLAYERLOG.json) only covers the days a
    player sat on a league roster, so an unrostered stretch would look like an
    injury. A game log covers every team game while he was on an NBA roster.

THE FILE (data/historical/NBA_GAMELOGS.json; public NBA stats, NOT state:
committed to the engine like NBA_SEASONS.json, so the cloud has it)
    {"version", "about", "stats": the league's eleven (config order),
     "seasons": [the seasons fetched], "players": {bbref id: {"name",
     "yahoo": Yahoo id or null, "seasons": {season: [[date, team, opp,
     counts or null, minutes or null, reason or null], ...]}}},
     "check": the league-log check's numbers, "built_at"}
      - one row per regular-season game listed in his log: a game he played
        (counts: the eleven in "stats" order, as whole numbers; minutes whole,
        seconds rounded half up) or one he missed (counts null; reason the
        page's: "Did Not Play", "Inactive", "Did Not Dress", "Not With Team",
        ...). opp is the schedule's notation: "@BOS" away, "BOS" at home.
      - THE COUNTS ARE STORED, NOT THE POINTS: the card scores each game at
        today's league values (config yahoo_settings.stat_values), so a change
        of scoring needs no fetch.
      - Team codes are the NBA schedule's (BRK -> BKN, CHO -> CHA, PHO -> PHX).

THE SOURCE (Nick runs scripts/fetch_nba_gamelogs.py once; network)
    https://www.basketball-reference.com/players/<l>/<id>/gamelog/<end year>,
    one page per player-season, fetched politely (PACE seconds apart: bbref
    allows 20 pages a minute; the engine's bbref headers) and CACHED AS
    FETCHED under data/.cache/bbref_gamelog_<id>_<season>.html (local only,
    gitignored). A cached page is never fetched again (fetch_page refuses);
    the file is rebuilt from the cache, so a stopped run resumes where it
    stopped. HTTP 429 stops the run at once (wait, then rerun).
    WHICH PLAYERS: every player rostered now, every player the hub carded
    (output/hub_players.json's rows) and every player in the league log since
    2017-18. WHICH SEASONS: each season from 2017-18 through last season whose
    basketball-reference season page lists him (he played a game).
    THE IDS (never guessed): basketball-reference's own ids from its season
    pages (the cached totals and per-game pages; last season's per-game page
    is fetched once when it isn't cached), matched by name through
    data_loader.PlayerIndex (the engine's one matcher). A name with two ids:
    "ambiguous"; with none: "unmatched". Both are listed, never fetched.

THE CHECK (Nick, 12-09: "check against the league log")
    Every league-log day (HISTORICAL_PLAYERLOG) on which a fetched player
    played for a league roster: the fetched game's points at today's values
    must equal the log's to the cent. Each season's share of identical games
    is printed. Fewer than CHECK_MIN identical overall, or fewer than
    SEASON_MIN in any season, REFUSES: nothing is written (a misread page),
    and the differing games are printed for the reviewer.
"""

from __future__ import annotations

import html as html_lib
import json
import re
import time
import urllib.error
import urllib.request
from datetime import datetime, timezone
from pathlib import Path
from typing import Callable, Dict, List, Optional, Tuple

RELPATH = Path("data") / "historical" / "NBA_GAMELOGS.json"
VERSION = 1
URL = "https://www.basketball-reference.com/players/{l}/{id}/gamelog/{year}"
PER_GAME_URL = "https://www.basketball-reference.com/leagues/NBA_{year}_per_game.html"
PACE = 3.2                       # seconds between pages: basketball-reference allows 20 a minute
FIRST = "2017-18"                # the league's data era (Yahoo from 2017-18)
CHECK_MIN = 0.95                 # the league-log check: identical share overall
SEASON_MIN = 0.80                # ... and in every season
TABLES = ("player_game_log_reg", "pgl_basic")          # the regular season's table (new layout, old)
COLUMNS = {"FGM": ("fg",), "FGA": ("fga",), "FTM": ("ft",), "FTA": ("fta",), "3PTM": ("fg3",),
           "PTS": ("pts",), "REB": ("trb",), "AST": ("ast",), "ST": ("stl",), "BLK": ("blk",),
           "TO": ("tov",)}
DATE = ("date", "date_game")
TEAM = ("team_name_abbr", "team_id")
OPP = ("opp_name_abbr", "opp_id")
LOC = ("game_location",)
MP = ("mp",)
REASON = ("reason",)
MISSED_TEXTS = ("Inactive", "Did Not Play", "Did Not Dress", "Not With Team", "Suspended", "Player Suspended")
TO_SCHEDULE = {"BRK": "BKN", "CHO": "CHA", "PHO": "PHX"}
ABOUT = ("Every regular-season game of the players the hub shows, 2017-18 on, from basketball-reference's "
         "game logs: the league's eleven counts and minutes of a game played, the page's reason for one "
         "missed. Public NBA stats, not league state. Written by scripts/fetch_nba_gamelogs.py.")


class GamelogError(RuntimeError):
    """A fetch, a page or the check failed; named. Nothing written."""


class ShapeError(GamelogError):
    """A page doesn't have the columns this reader knows (the site changed?)."""


class RateLimited(GamelogError):
    """basketball-reference answered 429: stop now, rerun later (cached pages stay)."""


class RefetchRefused(GamelogError):
    """A page already cached was asked for again."""


# =============================================================================
# seasons and paths
# =============================================================================

def season_end_year(season: str) -> int:
    return int(str(season)[:4]) + 1


def seasons_between(first: str, last: str) -> List[str]:
    a, b = int(first[:4]), int(last[:4])
    if b < a:
        raise GamelogError(f"no seasons between {first} and {last}")
    return [f"{y}-{str(y + 1)[2:]}" for y in range(a, b + 1)]


def last_season(current: str) -> str:
    y = int(str(current)[:4]) - 1
    return f"{y}-{str(y + 1)[2:]}"


def cache_path(base, bid: str, season: str) -> Path:
    return Path(base) / "data" / ".cache" / f"bbref_gamelog_{bid}_{season}.html"


def page_url(bid: str, season: str) -> str:
    return URL.format(l=bid[0], id=bid, year=season_end_year(season))


def season_page_paths(base, season: str) -> List[Path]:
    """The cached basketball-reference season pages that list its players
    (any of them gives the ids): per-game, then totals."""
    c = Path(base) / "data" / ".cache"
    return [p for p in (c / f"bbref_per_game_{season}.html", c / f"bbref_totals_{season}.html") if p.is_file()]


def _http_get(url: str) -> str:
    from .nba_reference import HEADERS
    req = urllib.request.Request(url, headers=HEADERS)
    with urllib.request.urlopen(req, timeout=45) as resp:
        return resp.read().decode("utf-8", "replace")


def _cache_write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(text, encoding="utf-8")
    tmp.replace(path)


def fetch_page(url: str, cache: Path, *, fetch: Callable[[str], str] = None, sleeper=time.sleep,
               state: dict = None) -> str:
    """One polite fetch, cached as fetched. REFUSES a page already cached
    (RefetchRefused): a cached page is read, never fetched again."""
    if cache.is_file():
        raise RefetchRefused(f"{cache.name} is cached: it is read from the cache, never fetched again")
    state = state if state is not None else {}
    if state.get("fetched"):
        sleeper(PACE)
    try:
        text = (fetch or _http_get)(url)
    except urllib.error.HTTPError as e:
        if e.code == 429:
            raise RateLimited(f"{url}: HTTP 429 (basketball-reference's rate limit). Stopped; every page "
                              "fetched so far is cached. Wait an hour, then run the same command again.") from e
        raise GamelogError(f"{url}: HTTP {e.code}; the pages fetched so far are cached") from e
    except Exception as e:                                   # noqa: BLE001 -- named, then stop
        raise GamelogError(f"{url}: {type(e).__name__}: {str(e)[:200]}; the pages fetched so far are cached") from e
    state["fetched"] = state.get("fetched", 0) + 1
    _cache_write(cache, text)
    return text


def get_page(base, bid: str, season: str, **kw) -> str:
    """The page: the cache's, else one polite fetch."""
    c = cache_path(base, bid, season)
    if c.is_file():
        return c.read_text(encoding="utf-8")
    return fetch_page(page_url(bid, season), c, **kw)


# =============================================================================
# the season pages: who played, by basketball-reference id
# =============================================================================

def season_ids(doc: str) -> Dict[str, str]:
    """{bbref id: name} from a season's totals or per-game page."""
    out: Dict[str, str] = {}
    for row in re.findall(r"<tr[^>]*>(.*?)</tr>", doc, re.S):
        idm = re.search(r'data-append-csv="([^"]+)"', row)
        nm = re.search(r'data-stat="(?:name_display|player)"[^>]*>(?:<a[^>]*>)?([^<]+)', row)
        if not idm or not nm:
            continue
        name = html_lib.unescape(nm.group(1)).strip().rstrip("*").strip()
        if name in ("Player", "League Average"):
            continue
        out.setdefault(idm.group(1), name)
    return out


# =============================================================================
# the game log page
# =============================================================================

def _cell(row: str, names) -> Optional[str]:
    for n in names:
        m = re.search(r'<t[dh][^>]*data-stat="' + n + r'"[^>]*>(.*?)</t[dh]>', row, re.S)
        if m:
            return html_lib.unescape(re.sub(r"<[^>]+>", "", m.group(1))).strip()
    return None


def parse_minutes(text: Optional[str]) -> Optional[int]:
    """'34:12' -> 34, '34:30' -> 35 (half up), '34' -> 34; '' -> None."""
    t = (text or "").strip()
    if not t:
        return None
    m = re.fullmatch(r"(\d+)(?::(\d{1,2}))?", t)
    if not m:
        raise ShapeError(f"minutes {t!r} are not MM or MM:SS")
    return int(m.group(1)) + (1 if m.group(2) and int(m.group(2)) >= 30 else 0)


def parse_gamelog(doc: str, bid: str, season: str, stats: List[str]) -> List[list]:
    """[[date, team, opp, counts or None, minutes or None, reason or None]],
    the regular season's rows in the page's order. RAISES ShapeError when the
    table or a column is missing, or a row is neither played nor missed."""
    m = None
    for tid in TABLES:
        m = re.search(r'<table[^>]+id="' + tid + r'".*?</table>', doc, re.S)
        if m:
            break
    if m is None:
        raise ShapeError(f"{page_url(bid, season)}: no regular-season game log table ({' / '.join(TABLES)})")
    out = []
    for row in re.findall(r"<tr([^>]*)>(.*?)</tr>", m.group(0), re.S):
        attrs, body = row
        if "thead" in attrs or "data-stat" not in body:
            continue
        d = _cell(body, DATE)
        if not d or not re.fullmatch(r"\d{4}-\d{2}-\d{2}", d):
            continue                                  # a header or separator row
        team = TO_SCHEDULE.get(_cell(body, TEAM) or "", _cell(body, TEAM) or "")
        opp = TO_SCHEDULE.get(_cell(body, OPP) or "", _cell(body, OPP) or "")
        if not team or not opp:
            raise ShapeError(f"{page_url(bid, season)}: the row for {d} has no team or opponent")
        loc = _cell(body, LOC) or ""
        opp = ("@" + opp) if loc.strip() == "@" else opp
        reason = _cell(body, REASON)
        if not reason and _cell(body, COLUMNS[stats[0]]) is None:
            # The live layout (12-10, the probe): a missed game has no stat cells; one cell spans them
            # (data-stat="is_starter" colspan="26": "Inactive", "Did Not Play", "Did Not Dress",
            # "Not With Team"). A row with neither stats nor such a cell still refuses below.
            # 12-10, the full fetch: one row (thomptr01 2022-23, 04-09) spans 1 column, not 26, so
            # the starter cell also counts when its text is one of the page's missed-game reasons
            # (every missed row across all 1,807 fetched pages reads one of MISSED_TEXTS).
            span = re.search(r'<td[^>]*colspan="(\d+)"[^>]*>(.*?)</td>', body, re.S)
            st = _cell(body, ("is_starter",))
            if span and int(span.group(1)) >= 10:
                reason = html_lib.unescape(re.sub(r"<[^>]+>", "", span.group(2))).strip() or None
            elif st in MISSED_TEXTS:
                reason = st
        if reason:
            out.append([d, team, opp, None, None, reason])
            continue
        vals, missing = [], []
        for k in stats:
            v = _cell(body, COLUMNS[k])
            if v is None:
                missing.append(COLUMNS[k][0])
            vals.append(v)
        if missing:
            have = sorted(set(re.findall(r'data-stat="([a-z0-9_]+)"', body)))
            raise ShapeError(f"{page_url(bid, season)}: the row for {d} has no column {missing}; its columns: {have}")
        try:
            counts = [int(v) if v != "" else 0 for v in vals]
        except ValueError as e:
            raise ShapeError(f"{page_url(bid, season)}: the row for {d} has a count that isn't one: {vals}") from e
        why = identity_error(dict(zip(stats, counts)))
        if why:
            raise ShapeError(f"{page_url(bid, season)}: the row for {d} fails a box-score identity: {why}")
        out.append([d, team, opp, counts, parse_minutes(_cell(body, MP)), None])
    if not out:
        raise ShapeError(f"{page_url(bid, season)}: the game log table has no game rows")
    return out


def identity_error(s: Dict[str, int]) -> Optional[str]:
    if s["PTS"] != 2 * s["FGM"] + s["3PTM"] + s["FTM"]:
        return f"PTS {s['PTS']} != 2 FGM + 3PTM + FTM ({2 * s['FGM'] + s['3PTM'] + s['FTM']})"
    if s["FGM"] > s["FGA"] or s["FTM"] > s["FTA"] or s["3PTM"] > s["FGM"]:
        return "a make exceeds its attempts"
    return None


def game_fp(counts: List[int], stats: List[str], values: Dict[str, float]) -> float:
    """A game's fantasy points at the league's values (two decimals)."""
    return round(sum(c * values[k] for c, k in zip(counts, stats)), 2)


# =============================================================================
# the plan: who, which seasons, which pages
# =============================================================================

def wanted(base, carded=None) -> Dict[str, dict]:
    """{name: {"yahoo": id or None, "why": set}} -- rostered now, carded by
    the hub (carded: a Players side file; default output/hub_players.json),
    in the league log since FIRST."""
    base = Path(base)
    out: Dict[str, dict] = {}

    def add(name, yid, why):
        e = out.setdefault(str(name), {"yahoo": None, "why": set()})
        if yid is not None and e["yahoo"] is None:
            e["yahoo"] = str(yid)
        e["why"].add(why)
    rp = base / "config" / "ROSTERS.json"
    if rp.is_file():
        blob = json.loads(rp.read_text(encoding="utf-8"))
        for _m, names in (blob.get("rosters") or blob).items():
            if isinstance(names, list):
                for n in names:
                    add(n if isinstance(n, str) else n.get("name"), None, "rostered")
    sp = Path(carded) if carded else base / "output" / "hub_players.json"
    if sp.is_file():
        side = json.loads(sp.read_text(encoding="utf-8"))
        for z in ((side.get("players") or {}).get("rows") or []):
            if z.get("key"):
                add(z["name"], None, "carded")
    hp = base / "data" / "historical" / "HISTORICAL_PLAYERLOG.json"
    if hp.is_file():
        for r in json.loads(hp.read_text(encoding="utf-8")):
            if str(r.get("season_key") or "") >= FIRST:
                add(r["player_name"], r.get("player_id"), "league log")
    return out


def ids_by_season(base, seasons: List[str]) -> Tuple[Dict[str, Dict[str, str]], List[str]]:
    """({season: {bbref id: name}}, [seasons with no cached season page])."""
    got, missing = {}, []
    for s in seasons:
        paths = season_page_paths(base, s)
        if not paths:
            missing.append(s)
            continue
        ids: Dict[str, str] = {}
        for p in paths:
            for k, v in season_ids(p.read_text(encoding="utf-8")).items():
                ids.setdefault(k, v)
        got[s] = ids
    return got, missing


def match(want: Dict[str, dict], by_season: Dict[str, Dict[str, str]]) -> dict:
    """Each wanted name to one bbref id through PlayerIndex: {"matched": {name:
    bid}, "ambiguous": {name: [bids]}, "unmatched": [names], "seasons": {bid:
    [seasons]}, "names": {bid: name}}."""
    from .data_loader import PlayerIndex
    names: Dict[str, str] = {}
    seasons: Dict[str, List[str]] = {}
    for s in sorted(by_season):
        for bid, nm in by_season[s].items():
            names.setdefault(bid, nm)
            seasons.setdefault(bid, []).append(s)
    ix = PlayerIndex()
    for bid, nm in names.items():
        prev = ix.canonical(nm)
        if prev is None:
            ix[nm] = [bid]
        else:
            dict.__getitem__(ix, prev).append(bid)
    out = {"matched": {}, "ambiguous": {}, "unmatched": [], "seasons": seasons, "names": names}
    for n in sorted(want):
        hit = ix.get(n)
        if not hit:
            out["unmatched"].append(n)
        elif len(set(hit)) > 1:
            out["ambiguous"][n] = sorted(set(hit))
        else:
            out["matched"][n] = hit[0]
    return out


def plan(base, *, current: str, carded=None) -> dict:
    """Everything the run will do, without the network: players, matches,
    pages (cached and to fetch), and the minutes at PACE."""
    seasons = seasons_between(FIRST, last_season(current))
    want = wanted(base, carded)
    by, missing = ids_by_season(base, seasons)
    mt = match(want, by)
    pages, cached = [], 0
    for n, bid in sorted(mt["matched"].items()):
        for s in mt["seasons"][bid]:
            if cache_path(base, bid, s).is_file():
                cached += 1
            else:
                pages.append((bid, s, n))
    why = {}
    for e in want.values():
        for w in e["why"]:
            why[w] = why.get(w, 0) + 1
    return {"seasons": seasons, "season_pages_missing": missing, "want": len(want), "why": why,
            "matched": len(mt["matched"]), "ambiguous": mt["ambiguous"], "unmatched": mt["unmatched"],
            "pages": pages, "cached": cached, "minutes": round(len(pages) * PACE / 60.0, 1), "match": mt,
            "wanted": want}


# =============================================================================
# the file
# =============================================================================

def build(base, mt: dict, want: Dict[str, dict], stats: List[str]) -> dict:
    """The file's object from the cached pages only (no network)."""
    players = {}
    for n, bid in sorted(mt["matched"].items(), key=lambda x: x[1]):
        ss = {}
        for s in mt["seasons"][bid]:
            c = cache_path(base, bid, s)
            if not c.is_file():
                continue
            ss[s] = parse_gamelog(c.read_text(encoding="utf-8"), bid, s, stats)
        if ss:
            players[bid] = {"name": n, "yahoo": (want.get(n) or {}).get("yahoo"), "seasons": ss}
    return {"version": VERSION, "about": ABOUT, "stats": list(stats),
            "seasons": sorted({s for p in players.values() for s in p["seasons"]}), "players": players}


def league_check(blob: dict, log_rows: List[dict], values: Dict[str, float]) -> dict:
    """The fetched points against the league log's, on every logged day a
    fetched player played for a league roster: {"seasons": {season:
    {"compared", "identical"}}, "share", "differ": [first 20]}."""
    from .data_loader import PlayerIndex
    stats = blob["stats"]
    ix = PlayerIndex({p["name"]: bid for bid, p in blob["players"].items()})
    by = {}
    for bid, p in blob["players"].items():
        for s, games in p["seasons"].items():
            for g in games:
                by[(bid, g[0])] = g
    per: Dict[str, dict] = {}
    differ = []
    for r in log_rows:
        sk = str(r.get("season_key") or "")
        if sk < FIRST or r.get("is_injured") or not r.get("had_game"):
            continue
        fp = float(r.get("fantasy_points") or 0.0)
        if fp == 0.0:
            continue                                 # a 0 is a DNP or a true zero: the log can't say
        bid = ix.get(r["player_name"])
        if bid is None or sk not in blob["players"][bid]["seasons"]:
            continue
        e = per.setdefault(sk, {"compared": 0, "identical": 0})
        e["compared"] += 1
        g = by.get((bid, str(r["date"])[:10]))
        got = None if g is None or g[3] is None else game_fp(g[3], stats, values)
        if got is not None and abs(got - fp) < 0.005:
            e["identical"] += 1
        elif len(differ) < 20:
            differ.append({"player": r["player_name"], "date": str(r["date"])[:10], "log": fp, "fetched": got})
    tot = sum(e["compared"] for e in per.values())
    same = sum(e["identical"] for e in per.values())
    return {"seasons": per, "compared": tot, "identical": same, "share": (same / tot) if tot else None,
            "differ": differ}


def check_passes(chk: dict) -> Tuple[bool, str]:
    if not chk["compared"]:
        return True, "nothing to compare (no fetched player was on a league roster on a game day)"
    bad = [s for s, e in chk["seasons"].items() if e["compared"] and e["identical"] / e["compared"] < SEASON_MIN]
    if chk["share"] < CHECK_MIN or bad:
        return False, (f"{chk['identical']} of {chk['compared']} league-log games identical "
                       f"({100 * chk['share']:.1f}%; the gate is {100 * CHECK_MIN:.0f}% overall, "
                       f"{100 * SEASON_MIN:.0f}% a season)" + (f"; below in {', '.join(sorted(bad))}" if bad else ""))
    return True, f"{chk['identical']} of {chk['compared']} league-log games identical ({100 * chk['share']:.1f}%)"


def write(base, blob: dict, now: datetime = None) -> Path:
    blob = dict(blob, built_at=(now or datetime.now(timezone.utc)).isoformat(timespec="seconds"))
    p = Path(base) / RELPATH
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_suffix(".json.tmp")
    with open(tmp, "w", encoding="utf-8", newline="\n") as f:
        f.write("{")
        head = [k for k in blob if k != "players"]
        for k in head:
            f.write(json.dumps(k) + ":" + json.dumps(blob[k], separators=(",", ":"), sort_keys=True) + ",\n")
        f.write('"players":{\n')
        items = sorted(blob["players"].items())
        for i, (bid, pl) in enumerate(items):
            f.write(json.dumps(bid) + ":" + json.dumps(pl, separators=(",", ":"), sort_keys=True)
                    + ("," if i < len(items) - 1 else "") + "\n")
        f.write("}}\n")
    tmp.replace(p)
    return p


# =============================================================================
# the reader (the hub)
# =============================================================================

def load(base) -> Optional[dict]:
    """The file, or None when it isn't there (the cards then show this season
    only). RAISES when it is there and unreadable or of another version."""
    p = Path(base) / RELPATH
    if not p.is_file():
        return None
    try:
        blob = json.loads(p.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as e:
        raise GamelogError(f"{RELPATH} is unreadable ({type(e).__name__})") from e
    if blob.get("version") != VERSION:
        raise GamelogError(f"{RELPATH} is version {blob.get('version')}, this engine reads {VERSION}")
    return blob


def index(blob: Optional[dict]):
    """PlayerIndex {name: bbref id} over the file's players (one matcher)."""
    from .data_loader import PlayerIndex
    if not blob:
        return PlayerIndex({})
    return PlayerIndex({p["name"]: bid for bid, p in blob["players"].items()})
