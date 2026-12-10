"""
projection_log.py -- each tracked player's projection for his next game, saved
every night; this season's earlier weeks filled from the weekly captures (PC2,
12-09; claude/HANDOFF_PC2_PLAYER_CARD_REWORK_2026-12-09.md s.3; Nick, 12-09:
"if we AREN'T saving each day's projection, we should start! Seems like it
would be super useful data").

    data/projection_log.jsonl   (private league state; APPEND-ONLY, modules/jsonl_log)

WHAT A ROW HOLDS
  "day" rows (the runs, step "projlog"): one per tracked player whose NBA team
  plays on the run's league day, written by the first run of that day before
  its first tip:
      {"kind": "day", "date": the league day, "player": his tracked name,
       "team": PLAYERLIST's NBA team, "proj": his projected fantasy points per
       game, "eff": the simulator's per-game mean, "run_id", "mode", "at"}
    proj  PLAYERLIST's projectedFPPG as the run read it, through the one
          resolver (FantasyData.get_player_projection; PROJECTION_OVERRIDES
          are already in the file). The same number the matchup cards' "vs
          proj" reads (modules/vs_proj.py) and the same quantity the weekly
          captures hold, so a "day" row and a "week" row mean the same thing.
          THE CARD'S "vs proj" READS THIS ONE.
    eff   PlayerProjection.effective_fppg (modules/projections.py: proj shrunk
          toward his season-to-date average, k/(k+k0)): the number every
          simulated game of the lines is drawn around. Kept beside proj so a
          later choice of "vs the engine's mean" loses nothing.
  "week" rows (the backfill, written once by the same step): for every fantasy
  week that began before the first "day" row, one per player in that week's
  capture: {"kind": "week", "week", "player", "team" (the capture's NBA team),
  "proj", "source" (the capture's path), "fetched_at", "run_id", "at"}.
  THE TEAM ON A DAY (team_on): the "day" row's team, else his "week" row's,
  else none -- the game log's team before a trade (weekly at worst).

WHICH CAPTURE IS A WEEK'S (weekly_source): every PLAYERLIST the project kept
  -- config/snapshots/PLAYERLIST_<date>.xlsx, the newsletter's point-in-time
  captures (config/snapshots/point_in_time/report_weekNN/PLAYERLIST.xlsx) and
  the closing line's pre-tip copies (config/snapshots/pretip/) -- by the date
  of its fetch stamp: the latest fetched ON OR BEFORE the week's first day,
  else the earliest fetched during the week, else none (that week's games show
  no projection). The same fetch kept in two places reads the pre-tip copy,
  then the point-in-time capture, then the snapshot (the same rows). A file
  with no fetch stamp is never used. A stamp with no time zone is read by its
  date as written.

THE ONE-ROW RULE: (date, player) for "day" rows and (week, player) for
  "week" rows are written once. A later run the same day writes nothing for a
  player already logged: the first projection priced before tip-off is the
  one kept (a later run can see a fresh tag or a Yahoo update made after the
  games started; the first one is what the night's lines were priced on). A
  run at or after the day's first tip writes no "day" row. The reader keeps
  the first row of each key too (read never trusts the file to be tidy).

THE READER (game_projection): a game on date D gets its "day" row; else, when
  D's week has "week" rows, his "week" row; else none -- the card shows a
  dash. Never a number we didn't record.

Soft: the step never stops a run (nightly.step_projlog records a failure).
Reset class "move" (scripts/start_new_season.py): next season starts its own.
"""

from __future__ import annotations

import copy
import re
from datetime import date, datetime
from pathlib import Path
from typing import Callable, Dict, List, Optional

from .jsonl_log import append_rows, read_rows

LOG_FILE = Path("data") / "projection_log.jsonl"
SNAP_DIR = Path("config") / "snapshots"
KINDS = ("day", "week")
DAY_FIELDS = ("kind", "date", "player", "team", "proj", "eff", "run_id", "mode", "at")
WEEK_FIELDS = ("kind", "week", "player", "team", "proj", "source", "fetched_at", "run_id", "at")
# the same fetch kept twice: which file a tie reads (lower first)
TIE_ORDER = {"pretip": 0, "point_in_time": 1, "snapshot": 2}


class ProjectionLogError(ValueError):
    """A row of the log is malformed, or an input the step needs is missing."""


# =============================================================================
# the file
# =============================================================================

def path_for(base) -> Path:
    return Path(base) / LOG_FILE


def read(base) -> List[dict]:
    """Every row, checked; no file is no rows."""
    rows = read_rows(path_for(base), LOG_FILE.as_posix())
    for i, r in enumerate(rows, start=1):
        k = r.get("kind")
        if k not in KINDS:
            raise ProjectionLogError(f"{LOG_FILE} line {i}: kind {k!r} is not one of {KINDS}")
        need = DAY_FIELDS if k == "day" else WEEK_FIELDS
        miss = [f for f in need if f not in r]
        if miss:
            raise ProjectionLogError(f"{LOG_FILE} line {i}: missing {miss}")
        if not isinstance(r["proj"], (int, float)) or isinstance(r["proj"], bool):
            raise ProjectionLogError(f"{LOG_FILE} line {i}: proj {r['proj']!r} is not a number")
    return rows


class Index:
    """The log, keyed: day[(iso, name)] and week[(week, name)] -> the FIRST
    row (the one-row rule), names through PlayerIndex (one resolver)."""

    def __init__(self, rows: List[dict]):
        from .data_loader import PlayerIndex
        self.day: Dict[str, dict] = {}
        self.week: Dict[int, dict] = {}
        for r in rows:
            if r["kind"] == "day":
                ix = self.day.setdefault(str(r["date"])[:10], PlayerIndex())
                if ix.canonical(r["player"]) is None:
                    ix[r["player"]] = r
            else:
                ix = self.week.setdefault(int(r["week"]), PlayerIndex())
                if ix.canonical(r["player"]) is None:
                    ix[r["player"]] = r
        self.first_day = min(self.day) if self.day else None

    def has_day(self, iso: str, name: str) -> bool:
        ix = self.day.get(iso)
        return ix is not None and ix.canonical(name) is not None

    def has_week(self, week: int) -> bool:
        return bool(self.week.get(int(week)))


def team_on(ix: Index, name: str, iso: str, week: Optional[int]) -> Optional[str]:
    """His NBA team on iso by the log (the module docstring), or None."""
    d = ix.day.get(iso)
    r = d.get(name) if d is not None else None
    if r is None and week is not None:
        w = ix.week.get(int(week))
        r = w.get(name) if w is not None else None
    return (str(r.get("team") or "") or None) if r is not None else None


def game_projection(ix: Index, name: str, iso: str, week: Optional[int]) -> Optional[dict]:
    """{"proj", "kind": "day" | "week", "source"} for his game on iso, or None
    (the module docstring's reader)."""
    d = ix.day.get(iso)
    r = d.get(name) if d is not None else None
    if r is not None:
        return {"proj": float(r["proj"]), "kind": "day", "source": r["run_id"]}
    if week is None:
        return None
    w = ix.week.get(int(week))
    r = w.get(name) if w is not None else None
    if r is not None:
        return {"proj": float(r["proj"]), "kind": "week", "source": r["source"]}
    return None


# =============================================================================
# the weekly captures
# =============================================================================

def captures(base) -> List[dict]:
    """Every PLAYERLIST capture the project kept, with its fetch stamp's date:
    [{"path", "rel", "kind", "fetched_at" (ISO as stamped), "day" (date)}].
    A file with no stamp is left out."""
    from .closing_line import _playerlist_stamp, ClosingRefused
    base = Path(base)
    found = []
    pats = (("snapshot", sorted((base / SNAP_DIR).glob("PLAYERLIST_*.xlsx"))),
            ("point_in_time", sorted((base / SNAP_DIR / "point_in_time").glob("report_week*/PLAYERLIST.xlsx"))),
            ("pretip", sorted((base / SNAP_DIR / "pretip").glob("PLAYERLIST_week*.xlsx"))))
    for kind, files in pats:
        for f in files:
            rel = f.relative_to(base).as_posix()
            try:
                at, _st = _playerlist_stamp(f, rel)
                stamp = at.isoformat()
            except ClosingRefused as e:
                m = re.search(r"fetch stamp \((\d{4}-\d{2}-\d{2}T[0-9:]+)\) carries no time zone", str(e))
                if not m:
                    continue                          # no stamp: never used
                stamp = m.group(1)
            found.append({"path": f, "rel": rel, "kind": kind, "fetched_at": stamp,
                          "day": date.fromisoformat(stamp[:10])})
    return found


def weekly_source(caps: List[dict], first: date, last: date) -> Optional[dict]:
    """The capture that is week [first, last]'s (the module docstring)."""
    def tie(c):
        return (c["fetched_at"][:19], -TIE_ORDER[c["kind"]])
    before = [c for c in caps if c["day"] <= first]
    if before:
        return max(before, key=tie)
    during = [c for c in caps if first < c["day"] <= last]
    if during:
        return min(during, key=lambda c: (c["fetched_at"][:19], TIE_ORDER[c["kind"]]))
    return None


def _projector(data, path: Path) -> Callable[[str], Optional[float]]:
    """get_player_projection on the capture's rows (vs_proj.tip_projection's way)."""
    from .data_loader import load_playerlist
    at = copy.copy(data)
    at.playerlist = load_playerlist(path)
    at._projection_index = None
    return at.get_player_projection, at.playerlist


# =============================================================================
# the step
# =============================================================================

def _weeks(data) -> List[tuple]:
    out = []
    for w in (data.schedule or {}).get("weeks") or []:
        out.append((int(w["week"]), date.fromisoformat(str(w["start_date"])[:10]),
                    date.fromisoformat(str(w["end_date"])[:10])))
    if not out:
        raise ProjectionLogError("config/SCHEDULE.json has no weeks")
    return out


def tracked_names(base) -> List[str]:
    """The players the actuals cache tracks (the rostered and the extras):
    the cards that get a game log."""
    import json
    p = Path(base) / "data" / "player_actuals.json"
    if not p.is_file():
        raise ProjectionLogError("data/player_actuals.json is missing: no tracked players")
    blob = json.loads(p.read_text(encoding="utf-8"))
    ids = dict(blob.get("roster_names") or {})
    ids.update(blob.get("extra_names") or {})
    return sorted(ids)


def day_rows(data, names: List[str], today: date, *, run_id: str, mode: str, at: str,
             ix: Index, effective: Callable[[str], Optional[float]] = None) -> tuple:
    """(rows to write, counts) for `today`: each name whose PLAYERLIST team
    plays today, not yet logged today, with a projection."""
    from .data_loader import PlayerIndex
    from .ratings import team_dates
    td = team_dates(data.nba_schedule)
    iso = today.isoformat()
    teams = PlayerIndex()
    for n, t in zip(data.playerlist["player_name"], data.playerlist["player_nba_team"]):
        if not dict.__contains__(teams, n):
            teams[n] = str(t or "")
    rows, n_game, n_logged, n_none = [], 0, 0, 0
    for n in names:
        t = teams.get(n)
        if not t or iso not in (td.get(t) or ()):
            continue
        n_game += 1
        if ix.has_day(iso, n):
            n_logged += 1
            continue
        pr = data.get_player_projection(n)
        if pr is None:
            n_none += 1
            continue
        eff = effective(n) if effective is not None else None
        rows.append({"kind": "day", "date": iso, "player": n, "team": t, "proj": round(float(pr), 4),
                     "eff": None if eff is None else round(float(eff), 4), "run_id": run_id, "mode": mode,
                     "at": at})
    return rows, {"with_game": n_game, "already": n_logged, "no_projection": n_none}


def week_rows(data, caps: List[dict], weeks: List[tuple], before: date, ix: Index, *, run_id: str,
              at: str) -> tuple:
    """(rows, [(week, source rel or None)]): every week that began before
    `before` and has no "week" rows yet, from its capture."""
    rows, done = [], []
    for w, first, last in weeks:
        if first >= before or ix.has_week(w):
            continue
        src = weekly_source(caps, first, last)
        if src is None:
            done.append((w, None))
            continue
        get, pl = _projector(data, src["path"])
        seen = set()
        for n, t in zip(pl["player_name"], pl["player_nba_team"]):
            n = str(n)
            if n in seen:
                continue
            seen.add(n)
            pr = get(n)
            if pr is None:
                continue
            rows.append({"kind": "week", "week": int(w), "player": n, "team": str(t or ""),
                         "proj": round(float(pr), 4),
                         "source": src["rel"], "fetched_at": src["fetched_at"], "run_id": run_id, "at": at})
        done.append((w, src["rel"]))
    return rows, done


def effective_of(data) -> Callable[[str], Optional[float]]:
    """name -> effective_fppg, the way the lines build it (projections.py)."""
    from .projections import load_player_projections, populate_actual_stats, resolve_projection
    pp = load_player_projections(data)
    populate_actual_stats(pp, data)

    def f(name):
        p = resolve_projection(pp, name)
        return None if p is None else float(p.effective_fppg)
    return f


def step(base, *, now: datetime, run_id: str, mode: str, data=None) -> dict:
    """The runs' step (nightly.step_projlog): today's "day" rows when the run
    is before today's first tip, then the "week" backfill for every week that
    began before the log's first day. Returns {"written", "day", "weeks",
    "skipped"}. RAISES on a bad input; the caller keeps it soft."""
    from . import price_lock
    from .data_loader import load_all_data
    data = data if data is not None else load_all_data(base, current_week=None)
    today = now.date()
    at = now.isoformat(timespec="seconds")
    ix = Index(read(base))
    out = {"written": 0, "day": None, "weeks": [], "skipped": ""}
    first = price_lock.first_tip(today, data.nba_schedule)
    rows: List[dict] = []
    if first is None:
        out["skipped"] = f"no NBA games on {today}"
    elif now >= first:
        out["skipped"] = f"after today's first tip ({first.isoformat(timespec='minutes')}): nothing logged for {today}"
    else:
        rows, out["day"] = day_rows(data, tracked_names(base), today, run_id=run_id, mode=mode, at=at, ix=ix,
                                    effective=effective_of(data))
    start = min([d for d in [ix.first_day] if d] + [r["date"] for r in rows] + [today.isoformat()])
    wrows, out["weeks"] = week_rows(data, captures(base), _weeks(data), date.fromisoformat(start), ix,
                                    run_id=run_id, at=at)
    out["written"] = append_rows(path_for(base), rows + wrows)
    out["day_rows"], out["week_rows"] = len(rows), len(wrows)
    return out


def summary(out: dict) -> str:
    bits = []
    if out.get("skipped"):
        bits.append(out["skipped"])
    if out.get("day") is not None:
        d = out["day"]
        bits.append(f"{out['day_rows']} projection(s) logged for today ({d['with_game']} tracked with a game, "
                    f"{d['already']} already logged, {d['no_projection']} with no projection)")
    if out.get("weeks"):
        got = [f"wk {w} from {s}" for w, s in out["weeks"] if s]
        none = [str(w) for w, s in out["weeks"] if not s]
        if got:
            bits.append(f"backfilled {out['week_rows']} weekly row(s): " + ", ".join(got))
        if none:
            bits.append(f"no capture for week(s) {', '.join(none)}")
    return "; ".join(bits) or "nothing to log"
