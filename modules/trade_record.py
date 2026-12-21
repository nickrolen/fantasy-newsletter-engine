"""
trade_record.py -- TR1 (2026-12-19): a confirmed trade into config/TRADES.json, once.

claude/HANDOFF_TR1_BOT_APPROVES_TRADES_2026-12-19.md s.2d. The Yahoo bot approves a trade
at the window only when Yahoo's pending trade exactly matches Nick's trade entry (the move
ledger's `Trade:` entry, players and next-draft picks); once the read-only API shows it went
through, bot_apply.py calls record() here. `scripts/ledger.py record-trade N` calls the same
function for a trade Nick approved by hand. Nothing else in TR1 writes the file.

WHAT IT WRITES (config/TRADES.json is league state: config/STATE_MANIFEST.json)
  - one row in "trades", in BOTH shapes this season's readers use (12-19: they disagree):
      * format_stats_report.sync_weekly_trades_to_trades_json's own shape, which last
        season's rows have, and which scripts/rollup_season_to_history.build_trades
        (keeper_history, team_stats) and player_card_builder read:
          {"trade_id", "week", "date", "side_a": {"manager", "sent_players", "sent_picks"},
           "side_b": {...}}
      * the all_trades.json shape the hub reads raw (hub_v2/league.trades and the odds
        chart's trade marker, hub_v2/manager._trades, gm_scout._trades, trade_picks.
        label_picks): {"season", "date", "timestamp", "trader_manager", "tradee_manager",
        "trader_team", "tradee_team", "players": [{"player_name", "from_manager",
        "to_manager", "from_team", "to_team"}], "picks": {sender: [labels]}}
    plus "ledger_entry" (the ledger entry's id: the key that makes it once) and
    "recorded_by". TR2 (12-21): a trade whose entry names drops that ride with it (Yahoo attaches
    them on a full roster) also carries "drops": {manager: [players]}; a row without any has no
    "drops" key, so every reader reads it as before. A pick label is "2027 3rd (Nick)": its ORIGINAL owner in brackets
    (trade_picks' and the GM's form), keyed by the manager who SENT it.
    "week" is the entry's CLAIM week, the week whose newsletter reports the trade
    (prepare_prompts' "week N's trades"); "date" the ISO day Yahoo processed it.
  - the picks' new owners in "draft_pick_ownership" ({"<year>": {"<round>_<original owner>":
    "<current owner>"}}; a pick back with its original owner loses its key). A pick for a
    draft beyond the next (agreed in the chat only) is recorded the same way.

NEVER TWICE
  - a row with this ledger entry's id: nothing written ("already");
  - a row with no ledger entry for the same week and the same two managers (written by
    format_stats_report from data/weeklycontextinput_weekN.json, or by hand): nothing
    written ("already"), and the reason names it. format_stats_report's own check is the
    same key (week + the pair), so once this row exists, a hand-written weekly context file
    for that week adds nothing either (claude/TR1_RESULT_2026-12-19.md s.4).
  - every pick's holder is checked before anything is written: a pick its giver doesn't
    hold RAISES, and the file is untouched.
  - after writing, gm_snapshot.draft_picks (the one reader of pick ownership) reads the
    file back; if it refuses, the old bytes are put back and this raises.
"""

from __future__ import annotations

import copy
import json
import os
import re
from datetime import date, datetime
from pathlib import Path
from typing import Optional

TRADES_FILE = Path("config") / "TRADES.json"
# trade_picks.label_picks' form, the one this file's labels take
LABEL_RE = re.compile(r"^(?P<y>\d{4}) (?P<r>\d+)(?:st|nd|rd|th) \((?P<o>\w+)\)$")


class TradeRecordError(RuntimeError):
    """The trade can't be recorded as asked; nothing was written. The message says why."""


def _ordinal(n: int) -> str:
    from .gm_trade import ordinal
    return ordinal(n)


def read(base) -> dict:
    p = Path(base) / TRADES_FILE
    if not p.is_file():
        raise TradeRecordError(f"{TRADES_FILE.as_posix()} is missing: python scripts\\state.py pull")
    doc = json.loads(p.read_text(encoding="utf-8"))
    if not isinstance(doc.get("trades"), list) or not isinstance(doc.get("draft_pick_ownership"), dict):
        raise TradeRecordError(f"{TRADES_FILE.as_posix()} needs a trades list and draft_pick_ownership")
    return doc


def by_entry(doc: dict) -> dict:
    """{ledger entry id: row} for the rows this module wrote."""
    out = {}
    for t in doc.get("trades") or []:
        if t.get("ledger_entry") is not None:
            out[int(t["ledger_entry"])] = t
    return out


def parse_label(label: str) -> tuple:
    """(year, round, original owner) of a "2027 3rd (Nick)" label. Anything else raises."""
    m = LABEL_RE.match(str(label).strip())
    if not m:
        raise TradeRecordError(f"a pick label {label!r} is not 'YYYY Nth (Manager)'")
    return int(m["y"]), int(m["r"]), m["o"]


def holder(own: dict, year: int, rnd: int, orig: str) -> str:
    """Who holds orig's year-round pick, per draft_pick_ownership (unlisted: its original team)."""
    return (own.get(str(year)) or {}).get(f"{rnd}_{orig}", orig)


def move_picks(own: dict, moves) -> None:
    """Apply [(getter, giver, label)] to draft_pick_ownership, in place. Each pick must be
    held by its giver; one back with its original owner loses its key. Raises before any
    change on the first pick its giver doesn't hold."""
    for getter, giver, lab in moves:
        y, r, orig = parse_label(lab)
        h = holder(own, y, r, orig)
        if h != giver:
            raise TradeRecordError(f"{giver} doesn't hold {orig}'s {y} {_ordinal(r)}: "
                                   f"{h} does ({TRADES_FILE.as_posix()})")
    for getter, giver, lab in moves:
        y, r, orig = parse_label(lab)
        yr = own.setdefault(str(y), {})
        key = f"{r}_{orig}"
        if getter == orig:
            yr.pop(key, None)
        else:
            yr[key] = getter


def _sides(entry: dict) -> tuple:
    if entry.get("kind") != "trade":
        raise TradeRecordError(f"ledger entry {entry.get('id')} is not a trade")
    a, b = entry["parsed"]["sides"]
    return a, b


def build_row(entry: dict, *, trade_id: int, season: str, day: date, approved_at: datetime,
              teams: dict, by: str) -> dict:
    """The row for a ledger trade entry (see the module's doc)."""
    a, b = _sides(entry)
    A, B = a["manager"], b["manager"]
    ta, tb = teams.get(A, A), teams.get(B, B)
    a_picks, b_picks = list(a.get("picks") or []), list(b.get("picks") or [])
    players = ([{"player_name": n, "from_manager": A, "to_manager": B, "from_team": ta, "to_team": tb}
                for n in b["gets"]]
               + [{"player_name": n, "from_manager": B, "to_manager": A, "from_team": tb, "to_team": ta}
                  for n in a["gets"]])
    return {
        "trade_id": int(trade_id),
        "week": int(entry["claim_week"]),
        "date": day.isoformat(),
        "side_a": {"manager": A, "sent_players": list(b["gets"]), "sent_picks": b_picks},
        "side_b": {"manager": B, "sent_players": list(a["gets"]), "sent_picks": a_picks},
        "season": season,
        "timestamp": int(approved_at.timestamp()),
        "trader_manager": A, "tradee_manager": B,
        "trader_team": ta, "tradee_team": tb,
        "players": players,
        "picks": {A: b_picks, B: a_picks},
        "ledger_entry": int(entry["id"]),
        "recorded_by": by,
        # TR2: the drops that rode with the trade, only when there were any
        **({"drops": {s["manager"]: list(s["drops"]) for s in (a, b) if s.get("drops")}}
           if a.get("drops") or b.get("drops") else {}),
    }


def pick_moves(entry: dict) -> list:
    """[(getter, giver, label)] for the entry's picks."""
    a, b = _sides(entry)
    return ([(a["manager"], b["manager"], k) for k in a.get("picks") or []]
            + [(b["manager"], a["manager"], k) for k in b.get("picks") or []])


def already(doc: dict, entry: dict) -> str:
    """Why this trade is already in the file, or ""."""
    hit = by_entry(doc).get(int(entry["id"]))
    if hit is not None:
        return f"ledger entry {entry['id']} is already trade {hit.get('trade_id')} in {TRADES_FILE.as_posix()}"
    a, b = _sides(entry)
    pair = {a["manager"], b["manager"]}
    for t in doc.get("trades") or []:
        if t.get("ledger_entry") is not None or t.get("week") != int(entry["claim_week"]):
            continue
        got = {(t.get("side_a") or {}).get("manager"), (t.get("side_b") or {}).get("manager")}
        if got == pair:
            return (f"{TRADES_FILE.as_posix()} already has a week {entry['claim_week']} trade between "
                    f"{' and '.join(sorted(pair))} (trade {t.get('trade_id')}, written by hand or by "
                    "format_stats_report): not written again")
    return ""


def _dump(doc: dict) -> str:
    return json.dumps(doc, indent=2, ensure_ascii=False)      # format_stats_report's own style


def record(base, entry: dict, *, approved_at: datetime, day: date = None, by: str = "the bot",
           season: str = None, teams: dict = None, managers=None) -> dict:
    """Write the confirmed trade (ledger entry `entry`) into config/TRADES.json, once.
    Returns {"status": "written" | "already", "why": str, "row": the row or None}.
    Raises TradeRecordError (nothing written) when a pick's giver doesn't hold it, or the
    file is unreadable; the file read back by gm_snapshot.draft_picks must pass, else the
    old bytes go back and it raises."""
    from .data_loader import CURRENT_SEASON, MANAGERS, _LEAGUE_CONFIG
    base = Path(base)
    season = season or CURRENT_SEASON
    teams = dict(teams if teams is not None else (_LEAGUE_CONFIG.get("manager_to_team") or {}))
    managers = list(managers if managers is not None else MANAGERS)
    if approved_at.tzinfo is None:
        raise TradeRecordError("the approval time must be on the league clock")
    day = day or approved_at.date()
    _sides(entry)                                      # a trade, or it raises (before any lookup)
    p = base / TRADES_FILE
    old = p.read_bytes() if p.is_file() else None
    doc = read(base)
    why = already(doc, entry)
    if why:
        return {"status": "already", "why": why, "row": None}
    new = copy.deepcopy(doc)
    move_picks(new["draft_pick_ownership"], pick_moves(entry))
    tid = max((int(t.get("trade_id") or 0) for t in new["trades"]), default=0) + 1
    row = build_row(entry, trade_id=tid, season=season, day=day, approved_at=approved_at, teams=teams, by=by)
    new["trades"].append(row)
    tmp = p.with_suffix(p.suffix + ".tmp")
    with open(tmp, "w", encoding="utf-8", newline="\n") as f:
        f.write(_dump(new))
    os.replace(tmp, p)
    try:
        from . import gm_snapshot
        gm_snapshot.draft_picks(base, managers, season)
    except Exception as e:
        if old is not None:
            p.write_bytes(old)
        raise TradeRecordError(f"{TRADES_FILE.as_posix()} would not read back ({type(e).__name__}: {e}); "
                               "the old file is restored") from None
    return {"status": "written", "why": f"trade {tid} (ledger entry {entry['id']})", "row": row}
