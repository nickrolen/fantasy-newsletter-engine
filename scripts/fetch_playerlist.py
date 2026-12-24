#!/usr/bin/env python3
"""
fetch_playerlist.py -- build data/PLAYERLIST.xlsx from Yahoo.

WHAT THIS REPLACES
------------------
Step 4.75 of the weekly workflow (2.5 until 10-27): open Yahoo, sort by projected rest-of-season
fantasy points, select ~125 rows, paste the mess into an LLM, have it parse
out five fields, compute FPPG, carry ages forward, cross-check the rosters,
and write the spreadsheet. Every week. It is the only manual step left in the
workflow and the one most likely to go wrong quietly.

WHY IT CAN BE AUTOMATED AT ALL
------------------------------
Yahoo's Fantasy API does not expose projections -- stats;type=projected_season,
type=projected_week and type=projected all return HTTP 400, and an unplayed
week returns player_points 0.00. But the WEBSITE renders them, server-side, in
a URL-parameterised table:

    /nba/<league_id>/players?status=<...>&stat1=S_PSR&sort=PTS&count=<n>

    stat1=S_PSR  is the "Remaining Games (proj)" view -- the one the manual
                 step uses. GP and Fan Pts on that view are exactly the two
                 numbers the spreadsheet wants.

and that page needs no login, because the league is publicly visible. Verified
from a machine with no Yahoo cookies at all: the table renders with our team
names in the roster column and Fan Pts already scored by OUR league's
settings. The raw stat projections are Yahoo's global NBA numbers; the Fan
Pts column is those numbers run through this league's eleven categories.

    IF THE LEAGUE IS EVER MADE PRIVATE, THIS BREAKS. The symptom will be a
    table with no player rows rather than an error. The fallback is the
    manual procedure, which WEEKLY_WORKFLOW.md keeps documented for exactly
    that reason.

ROSTER COVERAGE
---------------
Two passes, not one. status=T ("All Taken Players") returns every rostered
player regardless of rank, so a season-long injury who has fallen out of the
top 150 -- the Tatum/Haliburton case the manual instructions call out by name
-- cannot be missed. status=ALL then supplies the free-agent pool for the
waiver and rumour-mill sections.

AGES
----
Not on the page, and not in the API either (player_details has no birth_year
or age field). They live in config/PLAYER_AGES.json, keyed by Yahoo's player
id rather than by name so a spelling change cannot orphan an entry. A player
with no cached age is reported, not guessed; fill them in once and they carry
forever, including across the season reset -- which the old carry-forward
from last week's spreadsheet did not.
A player new to the file takes his age from basketball-reference's pages, live
when they are read and always from the copy the engine keeps on disk
(data_loader.known_age: no network, so the nightly run, --no-bbref-ages, fills
him too; 12-23, FX3 N1). One still without an age is NAMED in the output (NO AGE
FOUND) and left blank; no reader assumes one.

USAGE
    python scripts/fetch_playerlist.py                 # preview, writes nothing
    python scripts/fetch_playerlist.py --execute
    python scripts/fetch_playerlist.py --execute --limit 200

EXIT CODES
    0 = wrote it (or a clean preview)
    1 = refused; the existing PLAYERLIST.xlsx was not touched
"""

import argparse
import html as html_lib
import json
import re
import shutil
import sys
import time
import urllib.error
import urllib.request
from datetime import date
from pathlib import Path

import pandas as pd

SCRIPT_DIR = Path(__file__).resolve().parent
PROJECT_ROOT = SCRIPT_DIR.parent
sys.path.insert(0, str(PROJECT_ROOT))

from modules.data_loader import (  # noqa: E402
    CURRENT_SEASON, LEAGUE_KEY, MANAGER_TO_TEAM, PlayerIndex, load_injury_overrides,
    known_age, normalize_player_name,
)
from modules import playerlist_freshness  # noqa: E402
from modules import projection_overrides  # noqa: E402

PLAYERLIST = PROJECT_ROOT / "data" / "PLAYERLIST.xlsx"
AGES = PROJECT_ROOT / "config" / "PLAYER_AGES.json"
ROSTERS = PROJECT_ROOT / "config" / "ROSTERS.json"

COLUMNS = ["player_name", "player_nba_team", "player_position(s)",
           "player_total_proj_FP", "player_proj_GP", "projectedFPPG", "age",
           # Yahoo's player id (the number after "p." in a player key, and the
           # /nba/players/<id>/ link): the checklist's add links (F8, 11-09).
           # Never read by a simulator; not in the stamp's content hash.
           "yahoo_id"]

BASE = "https://basketball.fantasysports.yahoo.com/nba/{league_id}/players"
STAT_VIEW = "S_PSR"      # "Remaining Games (proj)"
PAGE_SIZE = 25
REQUEST_PAUSE = 1.0      # be a polite guest on someone else's website

BROWSER_HEADERS = {
    "User-Agent": ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                   "(KHTML, like Gecko) Chrome/140.0.0.0 Safari/537.36"),
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
    "Accept-Language": "en-US,en;q=0.9",
}


class TableFormatError(RuntimeError):
    """Yahoo's players table no longer looks the way this parser expects."""


class AgeFetchError(RuntimeError):
    """A basketball-reference age page could not be fetched or parsed. Raised,
    never {}: a failed fetch must not quietly leave stale or missing ages
    (10-29, as modules/nba_reference.py does for names)."""


# The two columns the spreadsheet is built from, as Yahoo labels them.
# Matched on a squashed form of the header text so "GP*" survives its
# asterisk and "Current\ue002" survives the private-use sort glyph Yahoo
# appends to whichever column is sorted.
#
# Deliberately narrow: "PTS" is a DIFFERENT column -- points scored, ten
# places to the right of Fan Pts -- and must never match here.
GP_LABELS = {"GP", "GAMES", "GAMESPLAYED", "PROJGP"}
FP_LABELS = {"FANPTS", "FANPOINTS", "FANTASYPTS", "FANTASYPOINTS", "FPTS"}


def league_id_from_key(league_key: str) -> str:
    """"478.l.16778" -> "16778"."""
    match = re.search(r"\.l\.(\d+)", str(league_key or ""))
    return match.group(1) if match else ""


def fetch_page(league_id: str, status: str, offset: int) -> str:
    url = (f"{BASE.format(league_id=league_id)}?status={status}&pos=P"
           f"&cut_type=33&stat1={STAT_VIEW}&myteam=0&sort=PTS&sdir=1"
           f"&count={offset}")
    request = urllib.request.Request(url, headers=BROWSER_HEADERS)
    with urllib.request.urlopen(request, timeout=45) as response:
        return response.read().decode("utf-8", "replace")


def _squash(text) -> str:
    """Header text down to comparable letters: "Fan Pts" -> "FANPTS"."""
    return re.sub(r"[^A-Z0-9]", "", str(text or "").upper())


def find_columns(doc: str):
    """{"gp": i, "fp": j} from the table's header row, or None.

    Yahoo renders a real <th> row whose cells line up index-for-index with
    each player's <td> cells -- 23 and 23, with GP at 5 and Fan Pts at 6 as
    of this writing. Letting the labels carry the positions is what makes a
    reshuffle a non-event: Yahoo can move those columns, or insert and
    remove columns to their left, and the numbers still land in the right
    fields. The alternative -- taking the first two numeric cells -- reads
    correctly today only because the two rank columns happen to sit just
    behind Fan Pts instead of just ahead of GP.
    """
    for row in re.findall(r"<tr[^>]*>(.*?)</tr>", doc, re.S):
        heads = [_squash(html_lib.unescape(re.sub(r"<[^>]+>", "", cell)))
                 for cell in re.findall(r"<th[^>]*>(.*?)</th>", row, re.S)]
        if not heads:
            continue
        gp = next((i for i, h in enumerate(heads) if h in GP_LABELS), None)
        fp = next((i for i, h in enumerate(heads) if h in FP_LABELS), None)
        if gp is not None and fp is not None:
            return {"gp": gp, "fp": fp}
    return None


def parse_rows(doc: str, team_names: set, columns=None) -> list:
    """[{yahoo_id, player_name, nba_team, positions, proj_gp, total_fp, owner}]

    The table is server-rendered HTML, so this reads the markup. Player id
    and name come from the /nba/players/<id>/ link, team and positions from
    the "DEN - C" text pattern, and the owner from matching a known team
    name -- all structural or content-based, none of them sensitive to
    column order.

    GP and Fan Pts are the two values that live in bare cells, so they are
    located by their header labels via find_columns().

    columns=None means "find the header in doc, and if there is none, fall
    back to the first two numeric cells". That fallback is for parsing a
    bare <tr> fragment in a test. The pipeline never relies on it: collect()
    demands a header and refuses without one, because on a real page a
    missing header means the table changed shape, and guessing at that point
    is how a wrong spreadsheet gets written quietly.
    """
    if columns is None:
        columns = find_columns(doc)
    out = []
    for row in re.findall(r"<tr[^>]*>(.*?)</tr>", doc, re.S):
        link = re.search(r"/nba/players/(\d+)[/\"][^>]*>([^<]+)</a>", row)
        if not link:
            continue
        yahoo_id, name = link.group(1), html_lib.unescape(link.group(2)).strip()
        flat = re.sub(r"<[^>]+>", " ", row)
        team_pos = re.search(r"\b([A-Z]{2,3})\s*-\s*([A-Z,]+)", flat)
        cells = [html_lib.unescape(re.sub(r"<[^>]+>", "", c)).strip()
                 for c in re.findall(r"<td[^>]*>(.*?)</td>", row, re.S)]
        if columns:
            proj_gp = _cell(cells, columns["gp"])
            total_fp = _cell(cells, columns["fp"])
        else:
            numeric = [c for c in cells if re.fullmatch(r"-|[\d,]+\.?\d*", c or "")]
            proj_gp = numeric[0] if numeric else ""
            total_fp = numeric[1] if len(numeric) > 1 else ""
        owner = next((c for c in cells if c in team_names), None)
        out.append({
            "yahoo_id": yahoo_id,
            "player_name": name,
            "nba_team": team_pos.group(1) if team_pos else "",
            "positions": team_pos.group(2) if team_pos else "",
            "proj_gp": proj_gp,
            "total_fp": total_fp,
            "owner": owner,
        })
    return out


def _cell(cells: list, index: int) -> str:
    """cells[index], or "" when the row is shorter than the header."""
    return cells[index] if 0 <= index < len(cells) else ""


def to_number(text):
    try:
        return float(str(text).replace(",", ""))
    except (TypeError, ValueError):
        return None


def fppg_of(gp: float, fp: float) -> float:
    """Projected FPPG from Yahoo's two numbers. Derived here, never parsed: the
    manual step had an LLM doing this division, an error class with no upside."""
    return round(fp / gp, 2) if gp else 0.0


def collect(league_id: str, status: str, limit: int, label: str) -> dict:
    """{yahoo_id: row} for one status filter, paging until it runs dry."""
    return page_through(league_id, status, 0, limit, label)[0]


def page_through(league_id: str, status: str, start: int, limit: int, label: str, done=None) -> tuple:
    """({yahoo_id: row}, how it ended) for one status filter, from offset
    `start` until offset `limit`, the pages run dry, or done(found) is true
    after a page (PL1: the entry players are all found). Each row carries
    "_rank", its offset in Yahoo's list. How it ended: {"from", "to" (the last
    offset read, or None), "why": "limit" | "done" | "empty" | "repeat" | "error ..."}."""
    found, offset, columns = {}, start, None
    end = {"from": start, "to": None, "why": "limit"}
    while offset < limit:
        try:
            doc = fetch_page(league_id, status, offset)
        except urllib.error.HTTPError as e:
            print(f"    {label}: HTTP {e.code} at offset {offset}")
            end["why"] = f"error: HTTP {e.code} at offset {offset}"
            break
        except Exception as e:
            print(f"    {label}: {type(e).__name__} at offset {offset}: {e}")
            end["why"] = f"error: {type(e).__name__} at offset {offset}"
            break
        if columns is None:
            # Located once per run and reused for every page. Absent means
            # the table is not the table this script was written against,
            # and the only safe move is to stop: a wrong PLAYERLIST is worse
            # than no PLAYERLIST, because the simulators will run on it.
            columns = find_columns(doc)
            if columns is None:
                raise TableFormatError(
                    "Yahoo's players table has no recognisable 'GP' and "
                    "'Fan Pts' columns, so its numbers cannot be trusted. "
                    "PLAYERLIST was NOT modified.\n"
                    "  Use the manual procedure in WEEKLY_WORKFLOW.md for "
                    "this week, then update GP_LABELS / FP_LABELS or "
                    "find_columns() in scripts/fetch_playerlist.py.")
            print(f"    columns: GP at {columns['gp']}, "
                  f"Fan Pts at {columns['fp']}")
        page = parse_rows(doc, set(MANAGER_TO_TEAM.values()), columns)
        for i, r in enumerate(page):
            r["_rank"] = offset + i
        fresh = [r for r in page if r["yahoo_id"] not in found]
        for r in fresh:
            found[r["yahoo_id"]] = r
        if not page:
            end["why"] = "empty"
            break
        end["to"] = offset
        offset += PAGE_SIZE
        if not fresh:
            end["why"] = "repeat"
            break
        if done is not None and done(found):
            end["why"] = "done"
            break
        time.sleep(REQUEST_PAUSE)
    print(f"    {label}: {len(found)} players")
    return found, end


# --- OVERRIDE ROWS OUTSIDE THE POOL (5f, 11-24) ------------------------------
# The pool is Yahoo's top N by Yahoo's OWN projection, so a player whose row
# Yahoo has wrong upstream (0 GP, 0 FP: the reason the override exists) sorts
# out of it the moment he is not rostered. Evan Mobley, a free agent from
# 11-18, was invisible: not on Market, never in Advice, his injury entry inert.
# So every player with a live override is fetched by id, even outside the pool:
#   1. Yahoo's own row, from its free-agent list paged on past the pool and
#      kept only if the row's Yahoo id is his ("page"); "replaces" is then
#      checked against what Yahoo says today;
#   2. failing that, a row BUILT from his last known row in a PLAYERLIST
#      snapshot (team, positions), with the override supplying FPPG and GP --
#      marked "built" in the stamp, never silently ("built").
# The override then applies exactly as it does to a rostered player.
# CV1 (12-22): step 1 was a name search until then, and it never worked: Yahoo's
# server-rendered page ignores search= and returns its top 25 (found by PL1,
# 12-19), so every row 5f added was a built one. A player Yahoo has zeroed sorts
# to the very end of the list, so he can still be past the depth; then it's (2).
SNAPSHOT_DIR = PROJECT_ROOT / "config" / "snapshots"


class FreeAgentPages:
    """Yahoo's free-agent list (status=A, the same S_PSR view, sort and parser)
    read on from the first free agent the pool did not reach, ONCE a fetch: the
    override pass and the entry pass share the pages (CV1), so the second goes on
    from where the first stopped. until(done) reads until done(rows so far) is
    true, config playerlist.entry_depth, or the list's end; a list that ended
    (or errored) is not read again."""

    def __init__(self, league_id: str, have: dict):
        # The pool already holds Yahoo's top free agents: start at the page holding
        # the first one it didn't reach (a page boundary, so nothing is skipped).
        # Counted on the pool alone: a row added since (a built one) is not in it.
        n_free = sum(1 for r in have.values() if not r.get("owner"))
        self.league_id, self.found, self.end = league_id, {}, None
        self.start = (n_free // PAGE_SIZE) * PAGE_SIZE

    def until(self, done) -> list:
        """Every row read so far, after reading on as far as done needs."""
        if done(list(self.found.values())) or (self.end is not None and self.end["why"] != "done"):
            return list(self.found.values())
        start = self.start
        if self.end is not None:
            start = self.end["to"] + PAGE_SIZE
            time.sleep(REQUEST_PAUSE)                # the pause page_through leaves out after its last page
        got, end = page_through(self.league_id, "A", start, entry_depth(), "free agents outside the pool (status=A)",
                                done=lambda f: done(list(self.found.values()) + list(f.values())))
        for k, r in got.items():
            self.found.setdefault(k, r)
        self.end = {"from": self.start, "why": end["why"],
                    "to": end["to"] if end["to"] is not None else (self.end or {}).get("to")}
        return list(self.found.values())

    def reach(self) -> str:
        if self.end is None or self.end["to"] is None:
            return "no page read"
        return f"offsets {self.end['from']}-{self.end['to'] + PAGE_SIZE - 1}"

    def stopped(self) -> str:
        why = "done" if self.end is None else self.end["why"]
        if why == "limit":
            return f"the depth limit (config playerlist.entry_depth {entry_depth()})"
        return {"done": "all found", "empty": "the list ran out", "repeat": "Yahoo repeated a page"}.get(why, why)


def snapshot_sources(root: Path = None) -> list:
    """PLAYERLIST copies to look a player up in, newest first: the live file
    (last run's fetch, about to be replaced), the dated snapshots, the pre-tip
    copies, the point-in-time copies."""
    root = Path(root or PROJECT_ROOT)
    snaps = root / "config" / "snapshots"
    out = [root / "data" / "PLAYERLIST.xlsx"]
    out += sorted(snaps.glob("PLAYERLIST_*.xlsx"), reverse=True)
    out += sorted(snaps.glob("pretip/PLAYERLIST_*.xlsx"), reverse=True)
    out += sorted(snaps.glob("point_in_time/*/PLAYERLIST.xlsx"), reverse=True)
    return [p for p in out if p.is_file()]


def last_known_row(entry: dict, sources: list):
    """(row, source) from the newest PLAYERLIST that has him -- by yahoo_id
    where the file carries ids, else by name through PlayerIndex -- or
    (None, None)."""
    for src in sources:
        try:
            frame = pd.read_excel(src)
        except Exception:
            continue
        if "player_name" not in frame.columns or frame.empty:
            continue
        hit = None
        if "yahoo_id" in frame.columns:
            ids = frame["yahoo_id"].apply(lambda v: str(int(v)) if pd.notna(v) else "")
            rows = frame[ids == entry["yahoo_id"]]
            if not rows.empty:
                hit = rows.iloc[0]
        if hit is None:
            match = PlayerIndex({n: i for i, n in enumerate(frame["player_name"])}).get(entry["player_name"])
            if match is not None:
                cand = frame.iloc[int(match)]
                cid = cand.get("yahoo_id") if "yahoo_id" in frame.columns else None
                if cid is None or pd.isna(cid) or str(int(cid)) == entry["yahoo_id"]:
                    hit = cand
        if hit is None:
            continue
        team, pos = str(hit.get("player_nba_team") or ""), str(hit.get("player_position(s)") or "")
        if not team or team == "nan" or not pos or pos == "nan":
            continue
        try:
            rel = src.relative_to(PROJECT_ROOT).as_posix()
        except ValueError:
            rel = src.name
        return {"yahoo_id": entry["yahoo_id"], "player_name": str(hit["player_name"]),
                "nba_team": team, "positions": pos, "proj_gp": None, "total_fp": None,
                "owner": None, "_built": True}, rel
    return None, None


def override_match(entry: dict, rows: list) -> tuple:
    """(row, None) or (None, why): the override's player among Yahoo's rows, by
    his id (match_entry). A row of his name under another id is said and not
    taken: the override is keyed by id, and a namesake must not get his numbers."""
    row, why = match_entry(entry["player_name"], entry["yahoo_id"], rows)
    if row is not None:
        if to_number(row["proj_gp"]) is None or to_number(row["total_fp"]) is None:
            return None, "Yahoo's row has unreadable GP/FP"
        return row, None
    other, _ = match_entry(entry["player_name"], None, rows)
    if other is not None:
        why += f"; Yahoo lists {other['player_name']} under id {other['yahoo_id']}: check the override's id"
    return None, why


def override_rows(league_id: str, entries: list, have: dict, pages: FreeAgentPages = None, sources=None) -> tuple:
    """Rows to add for live overrides whose player is not in this fetch.
    ([row], [extra record for the stamp], [why not, for the log])."""
    rows, extra, missed, todo = [], [], [], []
    names = PlayerIndex({r["player_name"]: r["yahoo_id"] for r in have.values()})
    for e in entries:
        if e["yahoo_id"] in have:
            continue
        other = names.get(e["player_name"])
        if other is not None:
            missed.append(f"{e['player_name']}: not added -- the name is already in this "
                          f"fetch under Yahoo id {other}, not {e['yahoo_id']}")
            continue
        todo.append(e)
    if not todo:
        return rows, extra, missed
    pages = pages or FreeAgentPages(league_id, have)
    want = {e["yahoo_id"] for e in todo}
    scanned = pages.until(lambda got: want <= {r["yahoo_id"] for r in got})
    for e in todo:
        row, not_found = override_match(e, scanned)
        if row is None:
            looked = (f"not in Yahoo's free-agent list, {pages.reach()} ({not_found}; paging stopped: "
                      f"{pages.stopped()})")
            set_ = e.get("set", {})
            if "projectedFPPG" not in set_ or "player_proj_GP" not in set_:
                missed.append(f"{e['player_name']}: {looked}; and a row cannot be built "
                              "because the override does not set both projectedFPPG and "
                              "player_proj_GP")
                continue
            row, src = last_known_row(e, sources if sources is not None else snapshot_sources())
            if row is None:
                missed.append(f"{e['player_name']}: {looked}; and no PLAYERLIST snapshot has him")
                continue
            extra.append({"yahoo_id": e["yahoo_id"], "player_name": row["player_name"], "how": "built",
                          "from": src, "search": looked})
        else:
            row = dict(row)
            extra.append({"yahoo_id": e["yahoo_id"], "player_name": row["player_name"], "how": "page"})
        rows.append(row)
    return rows, extra, missed


# --- INJURY AND REST ENTRIES' ROWS OUTSIDE THE POOL (PL1, 12-19) -------------
# The pool is Yahoo's top N free agents by rest-of-season projection, and an
# injured star projects few games: Kawhi Leonard, a free agent from 11-02 and
# back about New Year's, fell below the cut. Out of the file he was out of
# everything: Market's Stash, Advice's "+X to IL", the injury checker's
# tags (fetch_injury_statuses tags PLAYERLIST's free agents) and his entry
# itself ("match no rostered player and nothing in PLAYERLIST: inert"). So
# every player with an injury entry or a rest entry in INJURY_OVERRIDES.json
# is in the file, whatever his rank (Nick, 12-18): Yahoo's own row, from the
# free-agent list (status=A, the same S_PSR view, sort and parser) paged on
# from the first free agent the pool did not reach, until every entry player
# is found or config playerlist.entry_depth is reached (12-19: the reviewer found
# Leonard at 145, J. Williams 202, Wallace 245, Sharpe 246 that day). A row is
# matched by the id the newest snapshot knows for him, else by his name
# (PlayerIndex; two rows of his name are taken as neither). Two differences
# from 5f, both deliberate:
#   * no BUILT row. An override sets the numbers a built row lacks; an entry
#     sets none, so a row from a snapshot would be stale numbers presented
#     as this run's. A player the pages don't reach is printed and left out,
#     as before PL1.
#   * Yahoo's row must pass check_playerlist's own bounds (FPPG_FLOOR,
#     FPPG_CEILING, GP_CEILING). Yahoo zeroes an injured player's rest of
#     season (Boozer, Mobley, Banchero): such a row would fail the check and
#     stop the nightly. It is printed and left out; a projection override
#     (5f) is how a zeroed player gets in.
# The rows are stamped with the override rows (projection_overrides.EXTRA_KEY,
# "for": "injury entry" | "rest entry"), so check_playerlist reports them and
# leaves them out of its comparisons against last week, as it does 5f's.
ENTRY_KINDS = (("players", "injury entry"), ("rest", "rest entry"))


def entry_players(blob: dict) -> list:
    """[(name as written, nba_team or None, "injury entry" | "rest entry")]: the
    injury entries, then the rest entries, one per player (PlayerIndex).
    rest_no_entry is an answer to a rest flag ("not a pattern"), not an entry."""
    out, seen = [], PlayerIndex()
    for key, why in ENTRY_KINDS:
        for e in blob.get(key) or []:
            name = str(e["player_name"])
            if seen.get(name) is not None:
                continue
            seen[name] = True
            out.append((name, e.get("nba_team") or None, why))
    return out


def known_ids(names: list, sources: list) -> dict:
    """{name: Yahoo id} from the newest PLAYERLIST copy that has him with an id
    (PlayerIndex), for the names asked; a name no copy has is absent."""
    out = {}
    for src in sources:
        left = [n for n in names if n not in out]
        if not left:
            break
        try:
            frame = pd.read_excel(src)
        except Exception:
            continue
        if "yahoo_id" not in frame.columns or "player_name" not in frame.columns:
            continue
        ids = PlayerIndex({str(n): v for n, v in zip(frame["player_name"], frame["yahoo_id"])
                           if isinstance(n, str) and pd.notna(v)})
        for n in left:
            v = ids.get(n)
            if v is not None:
                out[n] = str(int(v))
    return out


def check_bounds() -> tuple:
    """(FPPG_FLOOR, FPPG_CEILING, GP_CEILING): check_playerlist's own, one
    definition. Loaded from its file, not as scripts.check_playerlist: scripts/
    is no package, and an installed package of that name would win the import."""
    import importlib.util
    spec = importlib.util.spec_from_file_location("check_playerlist_bounds", SCRIPT_DIR / "check_playerlist.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod.FPPG_FLOOR, mod.FPPG_CEILING, mod.GP_CEILING


def entry_depth(root: Path = None) -> int:
    """config playerlist.entry_depth (PL1): how deep in Yahoo's free-agent list
    the entry pass pages. Required: a missing or bad rule raises."""
    path = Path(root or PROJECT_ROOT) / "config" / "league_config.json"
    cfg = json.loads(path.read_text(encoding="utf-8"))
    v = (cfg.get("playerlist") or {}).get("entry_depth")
    if v is None:
        raise ValueError(f"{path.name} has no playerlist.entry_depth: how deep in Yahoo's free-agent "
                         "list fetch_playerlist pages for an injury or rest entry's player (PL1)")
    if isinstance(v, bool) or not isinstance(v, int) or v < PAGE_SIZE:
        raise ValueError(f"{path.name} playerlist.entry_depth must be a whole number of at least "
                         f"{PAGE_SIZE} (one page), not {v!r}")
    return v


def match_entry(name: str, want, rows: list) -> tuple:
    """(row, None) or (None, why): his row among Yahoo's rows -- the row with
    id `want` (a snapshot knows his id: never a namesake), else the one row
    whose name resolves to his through PlayerIndex (two of that name: neither)."""
    if want:
        hit = next((r for r in rows if r["yahoo_id"] == want), None)
        return (hit, None) if hit is not None else (None, f"no row with his id {want}")
    same = [r for r in rows if normalize_player_name(r["player_name"]) == normalize_player_name(name)]
    if len(same) > 1:
        return None, (f"{len(same)} players of that name (ids {', '.join(r['yahoo_id'] for r in same)}): "
                      "not taken by name")
    hit = PlayerIndex({r["player_name"]: r for r in rows}).get(name)
    return (hit, None) if hit is not None else (None, "no row of that name")


def entry_rows(league_id: str, blob: dict, have: dict, sources=None, pages: FreeAgentPages = None) -> tuple:
    """Rows to add for injury and rest entries whose player is not in this fetch.
    pages: the override pass's, read on from where it stopped (None: its own).
    ([row], [extra record for the stamp], [why not, for the log])."""
    rows, extra, missed = [], [], []
    names = PlayerIndex({r["player_name"]: r["yahoo_id"] for r in have.values()})
    todo = [(n, t, why) for n, t, why in entry_players(blob) if names.get(n) is None]
    if not todo:
        return rows, extra, missed
    entry_depth()                                    # required, said before any page is read
    FPPG_FLOOR, FPPG_CEILING, GP_CEILING = check_bounds()
    ids = known_ids([n for n, _t, _w in todo], sources if sources is not None else snapshot_sources())
    pending = []
    for name, team, why in todo:
        want = ids.get(name)
        if want is not None and want in have:
            missed.append(f"{name} ({why}): not added -- Yahoo id {want} is already in this fetch "
                          f"as {have[want]['player_name']!r}")
            continue
        pending.append((name, team, why, want))
    if not pending:
        return rows, extra, missed
    pages = pages or FreeAgentPages(league_id, have)
    scanned = pages.until(lambda got: all(match_entry(n, w, got)[0] is not None for n, _t, _y, w in pending))
    reach, stop = pages.reach(), pages.stopped()
    for name, team, why, want in pending:
        row, not_found = match_entry(name, want, scanned)
        if row is None:
            missed.append(f"{name} ({why}): not in Yahoo's free-agent list, {reach} ({not_found}; "
                          f"paging stopped: {stop}); left out (no row is built for an entry)")
            continue
        if row["yahoo_id"] in have or any(x["yahoo_id"] == row["yahoo_id"] for x in rows):
            continue
        if to_number(row["proj_gp"]) is None or to_number(row["total_fp"]) is None:
            missed.append(f"{name} ({why}): Yahoo's row has unreadable GP/FP; left out")
            continue
        gp, fp = to_number(row["proj_gp"]), to_number(row["total_fp"])
        fppg = fppg_of(gp, fp)
        if not (0 < gp <= GP_CEILING and FPPG_FLOOR <= fppg <= FPPG_CEILING):
            missed.append(f"{name} ({why}): Yahoo projects {gp:g} GP / {fppg:.2f} FPPG, outside "
                          f"check_playerlist's bounds (FPPG {FPPG_FLOOR:g}-{FPPG_CEILING:g}, GP 1-{GP_CEILING}), "
                          "which would stop the nightly; left out. A projection override "
                          "(config/PROJECTION_OVERRIDES.json) brings him in")
            continue
        row = dict(row)
        if team and row["nba_team"] and team != row["nba_team"]:
            row["_team_note"] = f"his entry says {team}, Yahoo says {row['nba_team']}"
        rows.append(row)
        extra.append({"yahoo_id": row["yahoo_id"], "player_name": row["player_name"],
                      "how": "page", "for": why})
    return rows, extra, missed


def load_ages() -> dict:
    if not AGES.is_file():
        return {}
    try:
        return json.loads(AGES.read_text(encoding="utf-8")).get("ages", {})
    except (OSError, json.JSONDecodeError):
        return {}


def _ages_from_spreadsheet(path: Path) -> dict:
    """{player name: age} from a PLAYERLIST workbook, or {}. Names as written;
    seed_ages joins through PlayerIndex."""
    if not path.is_file():
        return {}
    try:
        frame = pd.read_excel(path)
    except Exception:
        return {}
    if "age" not in frame.columns or frame.empty:
        return {}
    out = {}
    for _, row in frame.iterrows():
        age = row.get("age")
        if pd.notna(age):
            out[str(row.get("player_name"))] = int(age)
    return out


def ages_from_basketball_reference(season_end_year: int, add: int = 1, fetch=None) -> dict:
    """{player name: age + add} from basketball-reference's per-game page.

    add=1 for a COMPLETED season (its ages are a year old); add=0 for THIS
    season's page, which carries an age for everyone who has played --
    rookies included (a completed season's page cannot age a rookie).
    RAISES AgeFetchError on a failed request or a page with no ages: it used
    to print and return {}, which left ages stale or missing without a word.

    Yahoo does not publish ages on the projections page and the Fantasy API
    has no birth_year field, so they have to come from somewhere. The current
    season's b-ref pages carry no ages until games are played, but the last
    completed season's do -- roughly a thousand players. Add a year and you
    have this season's age for everyone except genuine rookies.

    A note on conventions: b-ref reports age on February 1 of the season,
    while the hand-maintained spreadsheets used age at the start of it, so
    the two sources can disagree by a year for anyone with a birthday in
    between. The spreadsheet wins where both exist, for continuity.
    Keepability buckets ages; it does not need a birthday.
    """
    url = (f"https://www.basketball-reference.com/leagues/"
           f"NBA_{season_end_year}_per_game.html")
    try:
        if fetch is not None:
            doc = fetch(url)
        else:
            request = urllib.request.Request(url, headers=BROWSER_HEADERS)
            with urllib.request.urlopen(request, timeout=45) as response:
                doc = response.read().decode("utf-8", "replace")
    except Exception as e:
        raise AgeFetchError(f"{url}: {type(e).__name__}: {e}. Ages were not changed; "
                            "re-run, or pass --no-bbref-ages to skip the lookup knowingly.") from e

    out = {}
    for row in re.findall(r"<tr[^>]*>(.*?)</tr>", doc, re.S):
        name = re.search(r'data-stat="(?:name_display|player)"[^>]*>(?:<a[^>]*>)?([^<]+)', row)
        age = re.search(r'data-stat="age"[^>]*>(\d+)<', row)
        if name and age:
            # a traded player has a combined row and one per team: first wins
            out.setdefault(html_lib.unescape(name.group(1)).strip(), int(age.group(1)) + add)
    if not out:
        raise AgeFetchError(f"{url} parsed to no ages: the page changed. Ages were not changed.")
    print(f"    basketball-reference {season_end_year}: {len(out)} ages"
          + (f" (+{add} year for the current season)" if add else " (this season)"))
    return out


def seed_ages(rows: list, cached: dict, use_bbref: bool,
              trust_live: bool = True, use_spreadsheets: bool = True) -> dict:
    """Fill ages for players the id-keyed cache does not know yet.

    In order of preference: the spreadsheet on disk, then the most recent
    archived one (so the season reset does not lose them), then
    basketball-reference. Joined by normalised name -- once -- after which
    the Yahoo id carries the value.
    """
    # An archived spreadsheet holds ages for ITS season, so they have to be
    # aged forward. Taking them at face value put Jokic at 30 and Doncic at 26
    # in 2026-27 -- last season's numbers, everyone a year young, which feeds
    # straight into keepability's age curve.
    def season_start(text):
        found = re.search(r"(\d{4})-\d{2}", str(text))
        return int(found.group(1)) if found else None

    current_start = season_start(CURRENT_SEASON) or date.today().year

    by_name = {}
    archives = sorted((PROJECT_ROOT / "archive").glob("*/data/PLAYERLIST.xlsx"),
                      reverse=True) if use_spreadsheets else []
    for source in archives:
        start = season_start(source.parent.parent.name)
        if start is None:
            continue
        elapsed = max(0, current_start - start)
        for key, age in _ages_from_spreadsheet(source).items():
            by_name.setdefault(key, age + elapsed)
    # The live file is this season's already, so it needs no adjustment and
    # overrides anything derived -- EXCEPT during a refresh, when it is this
    # script's own previous output and may be exactly what we are rebuilding.
    if trust_live and use_spreadsheets:
        by_name.update(_ages_from_spreadsheet(PLAYERLIST))
    if by_name:
        print(f"    spreadsheets on disk: {len(by_name)} ages")

    if use_bbref:
        # THIS season's page first: it carries an age for everyone who has
        # played, rookies included, and needs no adjustment. Then the most
        # recent COMPLETED season, and two more back -- a player who missed a
        # whole year to injury (Lillard, Irving and VanVleet all missed
        # 2025-26) has no row in the latest one.
        year = date.today().year if date.today().month >= 7 else date.today().year - 1
        for key, age in ages_from_basketball_reference(year + 1, add=0).items():
            by_name.setdefault(key, age)
        for back, candidate in enumerate((year, year - 1, year - 2)):
            found = ages_from_basketball_reference(candidate)
            for key, age in found.items():
                by_name.setdefault(key, age + back)   # one more year per season back

    # One join, through data_loader.PlayerIndex: accents, suffixes and Yahoo's
    # initials ("N. Alexander-Walker"), and an ambiguous match is NO match.
    # The hand-rolled fallback this replaced reduced a name to its first
    # initial plus its LAST token -- "Darius Acuff Jr." became "d" + "jr" --
    # and took the first known name that fit: Derrick Jones Jr., 29. The 2026
    # rookie carried that age from 2026-09-25 to 10-29.
    index = PlayerIndex(by_name)
    seeded, unmatched = {}, []
    for row in rows:
        if row["yahoo_id"] in cached:
            continue
        name = row["player_name"]
        age = index.get(name)
        if age is None:
            unmatched.append(name)
        else:
            seeded[row["yahoo_id"]] = int(age)
    return seeded


def ages_kept_on_disk(rows: list, cached: dict) -> dict:
    """{yahoo_id: (age, source)} for each row the cache has no age for, from the
    basketball-reference pages the engine keeps on disk (data_loader.known_age).
    No network."""
    found = {r["yahoo_id"]: known_age(r["player_name"]) for r in rows if r["yahoo_id"] not in cached}
    return {pid: got for pid, got in found.items() if got[0] is not None}


def recheck_ages(rows: list, execute: bool = False, cached: dict = None,
                 derive=None, write=None, players: list = None) -> int:
    """Compare every cached age with what its sources say now. Exit 0 when
    nothing is more than a year off (or it was fixed with --execute), 1 when
    something is and was not fixed.

    players: NAMED players only, derived from basketball-reference alone (no
    spreadsheets -- the source being corrected), and replaced on ANY
    difference: naming him is the decision the one-year rule leaves to a
    person. A named player who matches no fetched row, or has no source,
    refuses."""
    cached = dict(load_ages() if cached is None else cached)
    if players:
        index = PlayerIndex({r["player_name"]: r for r in rows})
        picked = []
        for name in players:
            row = index.get(name)
            if row is None:
                print(f"\n  REFUSED: {name!r} matches no player in this fetch.")
                return 1
            picked.append(row)
        rows = picked
        print(f"\n  Re-deriving {', '.join(r['player_name'] for r in rows)} from "
              "basketball-reference only (not the spreadsheets, the live file or the cache):")
        derive = derive or (lambda: seed_ages(rows, {}, use_bbref=True, trust_live=False,
                                               use_spreadsheets=False))
    else:
        print("\n  Re-deriving ages from source (archived spreadsheets, basketball-reference;"
              " not the live file, not the cache):")
        derive = derive or (lambda: seed_ages(rows, {}, use_bbref=True, trust_live=False))
    try:
        fresh = derive()
    except AgeFetchError as e:
        print(f"\n  REFUSED: {e}")
        return 1
    names = {r["yahoo_id"]: (r["player_name"], bool(r.get("owner"))) for r in rows}
    off, near, nosrc = [], [], []
    for pid, (name, rostered) in sorted(names.items(), key=lambda kv: kv[1]):
        if pid not in cached and not players:
            continue
        if pid not in fresh:
            nosrc.append(name)
            continue
        d = int(cached.get(pid, fresh[pid])) - int(fresh[pid]) if pid in cached else None
        if players:
            if d != 0:
                off.append((pid, name, rostered, cached.get(pid), fresh[pid]))
            continue
        if abs(d) > 1:
            off.append((pid, name, rostered, cached[pid], fresh[pid]))
        elif d and rostered:
            near.append((name, cached[pid], fresh[pid]))
    print(f"\n  {len(off)} cached age(s) " + ("that differ from their source:" if players
          else "more than a year from their source:"))
    for pid, name, rostered, was, now in off:
        print(f"    {name} (id {pid}{', rostered' if rostered else ''}): cached {was}, source {now}")
    if near:
        print(f"\n  {len(near)} rostered age(s) one year from their source (left alone -- "
              "the two age conventions can differ by one):")
        for name, was, now in near:
            print(f"    {name}: cached {was}, source {now}")
    if nosrc:
        print(f"\n  {len(nosrc)} cached age(s) with no source to check against: "
              + ", ".join(nosrc[:10]) + (" ..." if len(nosrc) > 10 else ""))
        if players:
            print("  REFUSED: a named player needs a source.")
            return 1
    if not off:
        return 0
    if not execute:
        print("\n  [DRY-RUN] Re-run with --recheck-ages --execute to replace them.")
        return 1
    for pid, _name, _r, _was, now in off:
        cached[pid] = int(now)
    (write or _write_ages)(cached)
    print(f"\n  Replaced {len(off)} age(s) in {AGES.name}. PLAYERLIST carries them from the "
          "next fetch (Step 4.75).")
    return 0


def _write_ages(cached: dict) -> None:
    blob = json.loads(AGES.read_text(encoding="utf-8")) if AGES.is_file() else {}
    blob["ages"] = dict(sorted(cached.items(), key=lambda kv: int(kv[0])))
    blob["_updated"] = date.today().isoformat()
    AGES.write_text(json.dumps(blob, indent=2) + "\n", encoding="utf-8")


def rostered_names() -> set:
    if not ROSTERS.is_file():
        return set()
    try:
        blob = json.loads(ROSTERS.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return set()
    rosters = blob.get("rosters", blob)
    names = set()
    for players in rosters.values():
        if isinstance(players, list):
            names.update(players)
    return names


def main():
    ap = argparse.ArgumentParser(
        description="Build data/PLAYERLIST.xlsx from Yahoo's public player list.")
    ap.add_argument("--execute", action="store_true",
                    help="write the file (default: preview)")
    ap.add_argument("--limit", type=int, default=175,
                    help="how deep to page the available-player pool (default 175)")
    ap.add_argument("--league-key", default=None, help="override the league key")
    ap.add_argument("--refresh-ages", action="store_true",
                    help="rebuild every age from source instead of trusting "
                         "the cache. Use at the start of a season -- cached "
                         "ages are a year stale by then.")
    ap.add_argument("--no-bbref-ages", action="store_true",
                    help="do not consult basketball-reference for missing ages")
    ap.add_argument("--recheck-ages", action="store_true",
                    help="re-derive every cached age from its sources (the archived "
                         "spreadsheets and basketball-reference -- never the live file or "
                         "the cache itself) and report each that differs. With --execute, "
                         "replace the ones more than a year off in config/PLAYER_AGES.json "
                         "ONLY; PLAYERLIST is not written. A one-year difference is left "
                         "alone: the spreadsheets' age-at-season-start and "
                         "basketball-reference's age-on-February-1 can differ by one.")
    ap.add_argument("--player", action="append", default=None, metavar="NAME",
                    help="with --recheck-ages: re-derive only this player (repeatable), from "
                         "basketball-reference alone -- this season's page, else the last "
                         "season he played plus the years since -- skipping the spreadsheets, "
                         "and replace his cached age on ANY difference. For a spreadsheet age "
                         "that is one year wrong (Kon Knueppel, 10-29).")
    ap.add_argument("--out", default=None,
                    help="write the workbook here instead of data/PLAYERLIST.xlsx "
                         "(no .bak, and the age cache is left alone). For "
                         "checking a fetch without replacing the live file.")
    args = ap.parse_args()
    target = Path(args.out) if args.out else PLAYERLIST

    league_id = league_id_from_key(args.league_key or LEAGUE_KEY)
    if not league_id:
        print("\n  REFUSED: no league id. yahoo.current_league_key is empty and "
              "no --league-key was given.")
        return 1

    print("=" * 66)
    print(f"  FETCH PLAYERLIST -- Yahoo league {league_id}")
    print("=" * 66)
    print(f"\n  stat view: {STAT_VIEW} (Remaining Games, projected)")

    taken = collect(league_id, "T", 200, "rostered (status=T)")
    pool = collect(league_id, "ALL", args.limit, "pool (status=ALL)")
    if not taken and not pool:
        print("\n  REFUSED: no player rows parsed at all. Either the league was "
              "made private, or Yahoo changed the players table. Fall back to "
              "the manual procedure in WEEKLY_WORKFLOW.md Step 4.75.")
        return 1

    # Every rostered row must name a team config knows. A miss means a manager
    # renamed his team in Yahoo (Benton, "Smaxey" -> "Kevin Quran't", found
    # 10-12) and every ingest script that maps team -> manager will refuse.
    orphans = sorted({r["player_name"] for r in taken.values() if not r["owner"]})
    if orphans:
        print(f"\n  WARNING: {len(orphans)} rostered player(s) on a team name "
              f"that config manager_to_team does not know: {orphans[:5]}"
              f"{' ...' if len(orphans) > 5 else ''}\n  Update manager_to_team "
              f"in config/league_config.json before syncing lineups.")

    merged = dict(pool)
    merged.update(taken)          # a rostered row wins: it carries the owner
    rows = list(merged.values())

    if args.player and not args.recheck_ages:
        print("\n  REFUSED: --player goes with --recheck-ages.")
        return 1
    if args.recheck_ages:
        return recheck_ages(rows, execute=args.execute, players=args.player)

    # Every live projection override reaches the file, even for a player
    # outside the pool (5f): see override_rows().
    entries = projection_overrides.load(PROJECT_ROOT / "config" / "PROJECTION_OVERRIDES.json")
    pages = FreeAgentPages(league_id, merged)        # one walk down the free-agent list for both passes
    extra_rows, extra_info, extra_missed = override_rows(league_id, entries, merged, pages)
    if extra_rows or extra_missed:
        print(f"\n  Override rows outside Yahoo's {args.limit} ({len(extra_rows)} added):")
        for r, x in zip(extra_rows, extra_info):
            print(f"    {r['player_name']} (id {r['yahoo_id']}): "
                  + (f"Yahoo's row, free agent #{r['_rank'] + 1}" if x["how"] == "page"
                     else f"BUILT from {x['from']} ({r['nba_team']}, {r['positions']}); "
                          f"{x['search']}"))
        for m in extra_missed:
            print(f"    NOT ADDED -- {m}")
    for r in extra_rows:
        merged[r["yahoo_id"]] = r

    # Every injury and rest entry's player reaches the file too (PL1): see
    # entry_rows(). After the override rows, so a player with both is one row.
    e_rows, e_info, e_missed = entry_rows(
        league_id, load_injury_overrides(PROJECT_ROOT / "config" / "INJURY_OVERRIDES.json"), merged,
        pages=pages)
    if e_rows or e_missed:
        print(f"\n  Injury and rest entries outside Yahoo's {args.limit} ({len(e_rows)} added):")
        for r, x in zip(e_rows, e_info):
            print(f"    {r['player_name']} (id {r['yahoo_id']}, {x['for']}): Yahoo's row, free agent "
                  f"#{r['_rank'] + 1} -- "
                  f"{r['nba_team']}, {r['positions']}, {r['proj_gp']} GP, {r['total_fp']} FP"
                  + (f"   <-- {r['_team_note']}" if r.get("_team_note") else ""))
        for m in e_missed:
            print(f"    NOT ADDED -- {m}")
    for r in e_rows:
        merged[r["yahoo_id"]] = r
    extra_info = extra_info + e_info
    rows = list(merged.values())

    cached = {} if args.refresh_ages else load_ages()
    if args.refresh_ages:
        print("\n  Ages (--refresh-ages: cache ignored, rebuilding from source):")
    else:
        print("\n  Ages:")
    try:
        seeded = seed_ages(rows, cached, use_bbref=not args.no_bbref_ages,
                           trust_live=not args.refresh_ages)
    except AgeFetchError as e:
        print(f"\n  REFUSED: {e}\n  PLAYERLIST and {AGES.name} were NOT modified.")
        return 1
    if seeded:
        print(f"    seeded {len(seeded)} new age(s)")
        cached.update(seeded)
    kept = ages_kept_on_disk(rows, cached)
    if kept:
        print(f"    {len(kept)} new age(s) from the basketball-reference pages on disk")
        cached.update({pid: age for pid, (age, _src) in kept.items()})

    records, bad, ageless = [], [], []
    for r in rows:
        built = bool(r.get("_built"))
        if built:
            # No Yahoo numbers exist for a built row; the override sets both
            # (override_rows refuses one that doesn't), and a built row the
            # override does not reach is removed below.
            gp = fp = fppg = float("nan")
        else:
            gp, fp = to_number(r["proj_gp"]), to_number(r["total_fp"])
            if gp is None or fp is None:
                bad.append(r["player_name"])
                continue
            fppg = fppg_of(gp, fp)
        age = cached.get(r["yahoo_id"])
        if age is None:
            ageless.append(r["player_name"])
        records.append({
            "player_name": r["player_name"],
            "player_nba_team": r["nba_team"],
            "player_position(s)": r["positions"],
            "player_total_proj_FP": fp,
            "player_proj_GP": gp,
            "projectedFPPG": fppg,
            "age": age,
            "yahoo_id": int(r["yahoo_id"]),
            "_yahoo_id": r["yahoo_id"],
            "_owner": r["owner"],
            **({"_built": True} if built else {}),
        })

    # Patches on rows Yahoo has wrong upstream (config/PROJECTION_OVERRIDES.json).
    # Applied here, after parsing and before anything is written, so a
    # refetch cannot silently undo them; what Yahoo actually said goes into
    # the stamp, so the file still records the upstream row.
    applied, unapplied = projection_overrides.apply(records, entries)
    # A built row the override did not reach has no numbers at all: out.
    reached = {a["yahoo_id"] for a in applied}
    for r in [r for r in records if r.get("_built") and r["_yahoo_id"] not in reached]:
        records.remove(r)
        extra_info = [x for x in extra_info if x["yahoo_id"] != r["_yahoo_id"]]
        print(f"    BUILT ROW DROPPED -- {r['player_name']}: the override did not apply")
    for r in records:
        r.pop("_built", None)
    if entries:
        print(f"\n  Projection overrides ({len(applied)} applied, {len(unapplied)} not):")
        for a in applied:
            y, n = a["yahoo"], a["now"]
            flag = "" if a["replaces_matches"] else "   <-- Yahoo's row has CHANGED since this was written"
            was = ("a BUILT row (no Yahoo values)" if a.get("built") else
                   f"Yahoo {y['player_proj_GP']:g} GP / {y['projectedFPPG']:.2f} FPPG")
            print(f"    {a['player_name']}: {was}"
                  f" -> {n['player_proj_GP']:g} GP / {n['projectedFPPG']:.2f} FPPG"
                  f" (review by {a['review_by']}){flag}")
        for u in unapplied:
            print(f"    NOT APPLIED -- {u['player_name']}: {u['why']}")

    records.sort(key=lambda r: -r["player_total_proj_FP"])
    frame = pd.DataFrame(records)

    print(f"\n  {len(records)} players "
          f"({sum(1 for r in records if r['_owner'])} rostered, "
          f"{sum(1 for r in records if not r['_owner'])} available)")
    if not frame.empty:
        print(f"  FPPG range: {frame['projectedFPPG'].min():.1f} - "
              f"{frame['projectedFPPG'].max():.1f}")
        top = frame.iloc[0]
        print(f"  top: {top['player_name']} -- {top['player_proj_GP']:.0f} GP, "
              f"{top['player_total_proj_FP']:,.2f} FP, "
              f"{top['projectedFPPG']:.2f} FPPG")

    if bad:
        print(f"\n  {len(bad)} row(s) with unreadable GP/FP, dropped: {bad[:5]}")

    # The same resolver the simulators use. Yahoo's roster endpoint and its
    # pool endpoint spell some players differently in the same fetch ("Shai
    # Gilgeous-Alexander" / "S. Gilgeous-Alexander"); plain normalising calls
    # that a missing player.
    fetched = PlayerIndex({r["player_name"]: 1 for r in records})
    missing = [n for n in rostered_names() if n not in fetched]
    if missing:
        print(f"\n  ROSTERED BUT MISSING ({len(missing)}): {missing}")
        print("  These would get a 0.0 FPPG projection in every simulation.")

    if ageless:
        print(f"\n  NO AGE FOUND for {len(ageless)} player(s): {', '.join(ageless)}")
        print(f"  Add them to {AGES.name} (keyed by Yahoo player id); the file "
              "shows the ids. Until then their age is blank and nothing assumes one.")

    if not args.execute:
        print("\n  [DRY-RUN] Nothing written. Re-run with --execute.")
        return 0

    if target == PLAYERLIST and PLAYERLIST.is_file():
        shutil.copy2(PLAYERLIST, PLAYERLIST.with_suffix(".xlsx.bak"))
    # The stamp (a "_fetch" sheet) is what tells check_playerlist this file was
    # fetched, and when, instead of inferring it from whether the numbers moved.
    st = playerlist_freshness.write(
        frame[COLUMNS], target, source=f"yahoo:{league_id}",
        extra={projection_overrides.STAMP_KEY:
               projection_overrides.stamp_value(applied, unapplied),
               projection_overrides.EXTRA_KEY:
               projection_overrides.extra_value(extra_info, args.limit)})
    print(f"\n  Wrote {target} ({len(frame)} rows), fetched_at {st['fetched_at']}")
    if target != PLAYERLIST:
        print(f"\n  --out: data/PLAYERLIST.xlsx and {AGES.name} were not touched.")
        print(f"  Check it: python scripts/check_playerlist.py --file {target}")
        return 0

    payload = {
        "_comment": ("Player ages, keyed by Yahoo NBA player id. Ages are not "
                     "on the projections page and not in the Fantasy API, so "
                     "they are cached here. Keyed by id rather than name so a "
                     "spelling change cannot orphan an entry. Survives the "
                     "season reset."),
        "_updated": date.today().isoformat(),
        "ages": dict(sorted(cached.items(), key=lambda kv: int(kv[0]))),
        "_needs_age": {r["_yahoo_id"]: r["player_name"]
                       for r in records if r["age"] is None},
    }
    AGES.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
    print(f"  Wrote {AGES.name} ({len(cached)} cached, "
          f"{len(payload['_needs_age'])} needing a lookup)")
    print("\n  Next: python scripts/check_playerlist.py")
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception as e:
        print(f"\nERROR: {e}")
        sys.exit(1)
