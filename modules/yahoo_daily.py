"""
yahoo_daily.py -- Yahoo's own projection for each game, saved once a day (YD1, 2026-12-31).

WHY (Nick, 12-31): the engine projects one number a game for the rest of the season
(PLAYERLIST's points / games, mixed with his season average). Yahoo's website also has a
projection for EACH game, which moves with the opponent, home or away, and his role. Yahoo
keeps no old ones, so nothing can be tested until they are saved. This saves them. NOTHING
READS THEM YET: no line, odds or advice changes. The test comes after 3-4 weeks.

WHERE (checked live 12-31; claude/YAHOO_DAILY_PROJECTIONS_2026-12-31.md): two pages, both
public, no login (the league is publicly viewable; fetch_playerlist.py says so too):
  games     /nba/<league>/<team 1-4>/team?date=<day>&stat1=P&stat2=P   ("Projected Stats",
            "Today"): every rostered player's Fan Pts for that day, up to 13 days ahead.
  averages  /nba/<league>/players?...&stat1=S_PS7 and S_PS14 ("Next 7 / 14 Days (proj)"):
            games and points, free agents too. The website has no game-by-game view for a
            free agent. Rostered players are in it on purpose: they show whether the two
            kinds of number agree.

THE FILE: data/yahoo_daily.jsonl, append-only, one row a league day:
  {"day", "at", "run_id", "games": {yahoo id: {"n": name, "t": Yahoo's tag or "", "g":
  {day: points}}}, "avg": {"7": {yahoo id: [name, games, points]}, "14": ...}, "missing": [pages]}
Every number is kept as Yahoo showed it, zeros too. usable() is Nick's rule for reading one:
a zero with no injury tag is Yahoo's glitch, never a projection; a zero with a tag stands.

WHEN SOMETHING'S WRONG (Nick, 12-31: flag it, don't lose the day): what could be read is saved,
always. A flag (step's "flags"; the run's soft-failure issue) says when more than missing_max of
the pages couldn't be read, or when zero_alert or more healthy players show a zero. Only a day
when Yahoo can't be read at all saves nothing, and the day's next run tries again.

WHEN: the day's first run from start_hour (Pacific), before the day's first tip. Soft: the
caller records a failure and the run goes on (nightly.step_projlog).
"""

from __future__ import annotations

import html as html_lib
import re
import time
import urllib.request
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Callable, Dict, List, Optional

from .jsonl_log import append_rows, read_rows

LOG_FILE = Path("data") / "yahoo_daily.jsonl"
HOST = "https://basketball.fantasysports.yahoo.com"
VIEWS = {"7": "S_PS7", "14": "S_PS14"}
KEYS = ("mode", "start_hour", "days", "average_players", "pause_seconds", "budget_seconds", "missing_max",
        "zero_alert")
INJURY_TAGS = ("Q", "D", "O", "OFS", "INJ", "SUSP", "NA", "GTD")
UA = {"User-Agent": ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) "
                     "Chrome/140.0.0.0 Safari/537.36"),
      "Accept": "text/html,application/xhtml+xml", "Accept-Language": "en-US,en;q=0.9"}


class YahooDailyError(RuntimeError):
    """The config is wrong, or Yahoo's page isn't the page this reads."""


def settings(cfg: dict = None) -> dict:
    """playerlist.daily_projections, every key required."""
    if cfg is None:
        from .data_loader import league_rule
        block = league_rule("playerlist", "daily_projections")
    else:
        block = (cfg.get("playerlist") or {}).get("daily_projections")
    if not isinstance(block, dict) or [k for k in KEYS if k not in block]:
        raise YahooDailyError(f"playerlist.daily_projections needs {', '.join(KEYS)}")
    if block["mode"] not in ("on", "off"):
        raise YahooDailyError(f"playerlist.daily_projections.mode is {block['mode']!r}: on or off")
    return block


def usable(points, tag) -> bool:
    """Nick, 12-31: "Only skip a zero when he has no injury tag"."""
    return points is not None and (float(points) > 0 or str(tag or "").upper() in INJURY_TAGS)


# =============================================================================
# reading a page
# =============================================================================

def _text(s: str) -> str:
    return re.sub(r"\s+", " ", html_lib.unescape(re.sub(r"<[^>]+>", " ", s))).strip()


def _cells(row: str, tag: str) -> list:
    """The row's cells, a cell of colspan n taking n places (the public page's Action column)."""
    out = []
    for attrs, body in re.findall(rf"<{tag}\b([^>]*)>(.*?)</{tag}>", row, re.S):
        m = re.search(r'colspan="?(\d+)', attrs)
        out += [_text(body)] + [""] * (int(m[1]) - 1 if m else 0)
    return out


def parse_team(doc: str, day: str, team: str) -> Dict[str, dict]:
    """{yahoo id: {"n", "t", "p"}} from one team's page for one day; p None when he has no
    game. Raises when the page is another day's, another team's, or has no Fan Pts column."""
    if not re.search(rf"roster for {re.escape(day)}\b", doc):
        raise YahooDailyError(f"{team}, {day}: the page isn't that day's roster")
    title = re.search(r"<title>(.*?)</title>", doc, re.S)
    if not title or team not in _text(title[1]):
        raise YahooDailyError(f"{team}, {day}: the page is another team's")
    out, cols = {}, None
    for row in re.findall(r"<tr[^>]*>(.*?)</tr>", doc, re.S):
        heads = _cells(row, "th")
        if "Fan Pts" in heads:
            cols = (heads.index("Fan Pts"), heads.index("Opp")) if "Opp" in heads else None
            continue
        m = re.search(r'/nba/players/(\d+)"[^>]*>([^<]+)</a>', row)
        if not m:
            continue
        if cols is None:
            raise YahooDailyError(f"{team}, {day}: no Fan Pts and Opp columns: Yahoo changed the page")
        cells = _cells(row, "td")
        tag = re.search(r'ysf-player-status[^>]*F-injury[^>]*>(.*?)</span>', row, re.S)
        pts, opp = (cells[c] if c < len(cells) else "" for c in cols)
        try:
            p = float(pts.replace(",", "")) if opp else None
        except ValueError:
            p = None
        out[m[1]] = {"n": html_lib.unescape(m[2]).strip(), "t": _text(tag[1]) if tag else "", "p": p}
    if not out:
        raise YahooDailyError(f"{team}, {day}: no players on the page")
    return out


def parse_averages(doc: str) -> Dict[str, list]:
    """{yahoo id: [name, games, points]} from one Players page (fetch_playerlist's own reader)."""
    from scripts import fetch_playerlist as fp
    cols = fp.find_columns(doc)
    if cols is None:
        raise YahooDailyError("the Players page has no GP and Fan Pts columns: Yahoo changed the page")
    out = {}
    for r in fp.parse_rows(doc, set(), cols):
        gp, pts = fp.to_number(r["proj_gp"]), fp.to_number(r["total_fp"])
        if gp is not None and pts is not None:
            out[r["yahoo_id"]] = [r["player_name"], gp, pts]
    return out


pause = time.sleep               # its own name, so a test can stop the waiting here only


def fetch_page(url: str) -> str:
    with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=20) as r:
        return r.read().decode("utf-8", "replace")


# =============================================================================
# the day's save
# =============================================================================

def read(base) -> List[dict]:
    return read_rows(Path(base) / LOG_FILE, LOG_FILE.as_posix())


def collect(league_id: str, teams: Dict[int, str], today: date, s: dict, *, get: Callable = None,
            sleep: Callable = None, clock: Callable = time.monotonic) -> dict:
    """{"games", "avg", "missing", "pages"}: every page read once, a failed one tried once more.
    Out of time, the rest are named missing. Raises only when nothing can be read: the first 3
    pages all fail."""
    get, sleep = get or fetch_page, sleep or pause
    t0, games, avg, missing, pages = clock(), {}, {v: {} for v in VIEWS}, [], 0

    def page(label, url, parse):
        nonlocal pages
        pages += 1
        err = None
        for _ in range(2):
            if clock() - t0 > float(s["budget_seconds"]):
                err = err or YahooDailyError(f"out of time ({s['budget_seconds']} seconds)")
                break
            try:
                return parse(get(url))
            except Exception as e:                   # noqa: BLE001 -- named below, never silent
                err = e
            finally:
                sleep(float(s["pause_seconds"]))
        missing.append(f"{label}: {type(err).__name__}: {err}"[:160])
        if pages == len(missing) == 3:               # Yahoo is down, or changed: don't try 65 more
            raise YahooDailyError(f"the first 3 pages couldn't be read; the first: {missing[0]}")
        return None

    for k in range(int(s["days"])):
        day = (today + timedelta(days=k)).isoformat()
        for n, team in sorted(teams.items()):
            got = page(f"{team} {day}", f"{HOST}/nba/{league_id}/{n}/team?date={day}&stat1=P&stat2=P",
                       lambda doc, d=day, t=team: parse_team(doc, d, t))
            for pid, r in (got or {}).items():
                row = games.setdefault(pid, {"n": r["n"], "t": r["t"], "g": {}})
                if r["p"] is not None:
                    row["g"][day] = r["p"]
    for v, view in VIEWS.items():
        for off in range(0, int(s["average_players"]), 25):
            got = page(f"next {v} days from {off}",
                       f"{HOST}/nba/{league_id}/players?status=ALL&pos=P&cut_type=33&stat1={view}"
                       f"&myteam=0&sort=PTS&sdir=1&count={off}", parse_averages)
            avg[v].update(got or {})
    return {"games": games, "avg": avg, "missing": missing, "pages": pages}


def step(base, *, now: datetime, run_id: str, cfg: dict = None, get: Callable = None,
         sleep: Callable = None, first_tip: Optional[datetime] = None) -> dict:
    """{"said": the day's save, or why not, in words, "flags": [what Nick should know]}. first_tip: the day's (None: no games). Raises on
    a bad page or config; the caller keeps it soft."""
    s = settings(cfg)
    if s["mode"] == "off":
        return {"said": "off", "flags": []}
    today = now.date()
    if now.hour < int(s["start_hour"]):
        return {"said": f"waits for {s['start_hour']}:00 AM Pacific", "flags": []}
    if first_tip is not None and now >= first_tip:
        return {"said": "after today's first tip: nothing saved", "flags": []}
    if any(r.get("day") == today.isoformat() for r in read(base)):
        return {"said": "saved already today", "flags": []}
    from .data_loader import LEAGUE_KEY, MANAGER_TO_TEAM, team_key_managers
    keys = team_key_managers(base_path=base)
    teams = {int(k.rsplit(".", 1)[1]): MANAGER_TO_TEAM[m] for k, m in keys.items()
             if str(k).startswith(f"{LEAGUE_KEY}.t.")}
    if len(teams) != len(MANAGER_TO_TEAM):
        raise YahooDailyError(f"{len(teams)} of {len(MANAGER_TO_TEAM)} teams have a Yahoo number this season")
    got = collect(LEAGUE_KEY.split(".l.")[1], teams, today, s, get=get, sleep=sleep)
    append_rows(Path(base) / LOG_FILE, [{
        "day": today.isoformat(), "at": now.isoformat(timespec="seconds"), "run_id": run_id,
        "games": got["games"], "avg": got["avg"], "missing": got["missing"]}])
    n = sum(len(r["g"]) for r in got["games"].values())
    healthy = {r["n"]: [d for d, p in sorted(r["g"].items()) if not usable(p, r["t"])] for r in got["games"].values()}
    healthy = {k: v for k, v in sorted(healthy.items()) if v}
    zero, miss, flags = sum(map(len, healthy.values())), got["missing"], []
    if len(miss) > float(s["missing_max"]) * got["pages"]:
        flags.append(f"YAHOO DAILY PROJECTIONS FAILED (partly): {len(miss)} of {got['pages']} pages couldn't be read; "
                     f"the rest are saved. The first: {miss[0]}")
    if len(healthy) >= int(s["zero_alert"]):
        flags.append(f"YAHOO ZERO CHECK FAILED: {len(healthy)} players with no injury tag are projected for 0 "
                     f"({', '.join(list(healthy)[:8])}{', ...' if len(healthy) > 8 else ''}). Saved as shown, never used")
    said = (f"{n} games for {len(got['games'])} players, averages for {len(got['avg']['7'])}"
            + (f"; {zero} zeros with no injury tag (kept, never used): {', '.join(list(healthy)[:5])}" if zero else "")
            + (f"; {len(miss)} of {got['pages']} pages missing" if miss else ""))
    return {"said": said, "flags": flags}
