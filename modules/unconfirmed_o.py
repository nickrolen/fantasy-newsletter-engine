"""
unconfirmed_o.py -- TO1 (Nick, 12-03): an O that appears overnight right after
a late scratch stays "unconfirmed". The one definition.

WHY (claude/TAG_O_OVERNIGHT_MEASUREMENT_2026-12-03.md)
    An O tag that Yahoo shows at an overnight run right after the player
    missed that night's game mostly describes the game just missed: 3 in 4
    were back to Q or P by morning and 22 of 30 played their very next game.
    Other overnight O's are real (15 of 18 missed their next game).

THE RULE (HANDOFF_TO1_OVERNIGHT_O_2026-12-03 s.1)
    An O at a run is UNCONFIRMED when
      (a) his tag at the previous run (the previous tag record) was not O --
          healthy, P, Q or D;
      (b) his NBA team had a game on the league day before this run's league
          day (the scratch);
      (c) the logs say he did not play it: rostered, PLAYERLOG (the DNP
          signal week_state.observed reads, week_state.log_played); else
          data/player_actuals.json's games played. Unknown in both: the rule
          does not apply (today's behaviour);
      (d) the run is OVERNIGHT: taken between OVERNIGHT_FROM and
          OVERNIGHT_UNTIL on the league clock -- the measurement's own window
          (a run between midnight and 3 AM Pacific). A fresh O at a morning or
          afternoon run is outside what was measured and stands
          (reviewer's-call default in the result, decision 1; Nick to overrule).
    While unconfirmed he is priced as his PREVIOUS tag: Q stays Q and D stays D
    (their chains keep their own anchors, week_state.reconcile_tags sees the
    tag unchanged); healthy or P becomes a Q chain (a new tag: anchored at this
    run). The missed game is never charged again.

    It is CONFIRMED -- the O chain from then on, as today's re-anchor -- by:
      1. the NBA report listing him Out for a game (the run's decided verdicts);
      2. his next game after the scratch, missed (the logs, at the next run
         after it); the O chain is then anchored AT that missed game, so the
         miss is the chain's first (observed) game, never charged twice
         (CONFIRMED_FIELD carries the anchor; reconcile_tags' anchor_at);
      3. an injury entry of Nick's for him (INJURY_OVERRIDES "players"); the
         entry already suppresses the tag, as today.
    A later run still showing O confirms NOTHING (Nick, 12-03: Yahoo can be
    late to fix a tag). It GOES AWAY when Yahoo's tag is no longer O.

WHERE THE STATE LIVES
    In the tag record (output/tag_records.jsonl, written by every run that
    fetches tags, locked or not), on the Tags: "unconfirmed_o" {player: entry}
    and "o_confirmed" {player: {how, anchor, on, yahoo}} (fetch_injury_statuses.
    Tags). The record keeps Yahoo's own tag in "rostered"/"free_agents" (tags
    as facts); Tags.from_json lays the unconfirmed entries over it, so every
    reader of a Tags -- the live and closing lines, the season pass, Advice,
    gm_price, the hub (tag_records.hub_tags) -- prices the effective tag
    (effective_tag, the ONE place an unconfirmed O changes a tag). A run with
    no previous record (the very first) behaves as today. A week's first run
    is not special: the previous record is the previous run's, whatever week.
"""

from __future__ import annotations

from datetime import date, datetime, time, timedelta
from typing import Callable, Optional

OVERNIGHT_FROM = time(0, 0)
OVERNIGHT_UNTIL = time(3, 0)          # the measurement's window: midnight to 3 AM Pacific
FIELD = "unconfirmed_o"
CONFIRMED_FIELD = "o_confirmed"
STARTS_FROM = ("HEALTHY", "P", "Q", "D")    # (a): a previous tag the rule starts from
TIP_TEXT = "Unconfirmed until the NBA report or his next game"   # Nick 12-03 (the hub text rule)
MARK = "O?"


class UnconfirmedOError(ValueError):
    pass


def is_o(tag) -> bool:
    from . import absence
    return tag is not None and absence.normalised_tag(tag) == "O"


def priced_as(previous_tag) -> str:
    """The tag an unconfirmed O is priced as: Q stays Q, D stays D, healthy or
    P (no chain) becomes Q (he did just miss a game)."""
    from . import absence
    t = absence.normalised_tag(previous_tag)
    return t if t in ("Q", "D") else "Q"


def effective_tag(raw, entry: Optional[dict]):
    """THE ONE PLACE an unconfirmed O changes a tag: his priced-as tag while the
    entry stands on an O; otherwise the raw tag unchanged. An entry on a tag
    that is not O is a broken record: it raises."""
    if not entry:
        return raw
    if not is_o(raw):
        raise UnconfirmedOError(f"an unconfirmed-O entry sits on tag {raw!r}, not O")
    pa = str(entry.get("priced_as") or "")
    if pa not in ("Q", "D"):
        raise UnconfirmedOError(f"unconfirmed-O entry priced_as {pa!r}: only Q or D")
    return pa


def entries_checked(blob, field: str = FIELD) -> dict:
    """{player: entry} or {} -- shape only (dicts with the fields a reader needs)."""
    if not blob:
        return {}
    if not isinstance(blob, dict):
        raise UnconfirmedOError(f"{field} must be a {{player: entry}} mapping")
    need = ("since", "scratch", "priced_as", "yahoo") if field == FIELD else ("how", "on", "yahoo")
    out = {}
    for n, e in blob.items():
        if not isinstance(e, dict) or any(k not in e for k in need):
            raise UnconfirmedOError(f"{field} entry for {n!r} lacks {[k for k in need if not isinstance(e, dict) or k not in e]}")
        out[str(n)] = dict(e)
    return out


def overnight(now: datetime) -> bool:
    t = now.timetz().replace(tzinfo=None)
    return OVERNIGHT_FROM <= t < OVERNIGHT_UNTIL


def anchor_at(tags) -> dict:
    """{player: date} -- the anchor a missed-game confirmation gives his O chain
    (week_state.reconcile_tags' anchor_at). Empty for a plain dict."""
    out = {}
    for n, e in (getattr(tags, "o_confirmed", None) or {}).items():
        if e.get("anchor"):
            out[n] = date.fromisoformat(str(e["anchor"])[:10])
    return out


def _lookup(idx, name):
    from .data_loader import PlayerIndex
    if not idx:
        return None
    return (idx if isinstance(idx, PlayerIndex) else PlayerIndex(dict(idx))).get(name)


def judge(current: dict, previous: Optional[dict], *, now: datetime, today: date,
          team_days: Callable, played: Callable, report_out: Callable, has_entry: Callable) -> dict:
    """The rule, pure. current: {player: Yahoo's tag now} (both populations);
    previous: the previous tag record's Tags.to_json() (or None: no record).
    team_days(name) -> his NBA team's game dates (None: unknown team);
    played(name, d) -> True / False / None (unknown); report_out(name) -> the
    NBA report has him Out for a game at this run; has_entry(name) -> Nick has
    an injury entry for him.

    {"unconfirmed": {player: entry}, "confirmed": {player: entry with an
    anchor}, "events": [{"player", "event", ...}]}."""
    from .data_loader import PlayerIndex
    from . import absence
    prev = previous or {}
    p_raw = PlayerIndex({**dict(prev.get("free_agents") or {}), **dict(prev.get("rostered") or {})})
    p_unc = PlayerIndex(entries_checked(prev.get(FIELD)))
    p_conf = PlayerIndex(entries_checked(prev.get(CONFIRMED_FIELD), CONFIRMED_FIELD))
    stamp = now.isoformat(timespec="seconds")
    unc, conf, events = {}, {}, []

    for name, e in sorted(p_unc.items()):          # entries the tag moved off
        cur = _lookup(current, name)
        if cur is None or not is_o(cur):
            events.append({"player": name, "event": "cleared", "tag": None if cur is None else str(cur),
                           "since": e["since"], "scratch": e["scratch"]})

    for name, raw in sorted(current.items()):
        if not is_o(raw):
            continue
        pu, pc = p_unc.get(name), p_conf.get(name)
        if pu is not None:
            how, anchor = None, None
            if report_out(name):
                how = "report"
            elif has_entry(name):
                how = "entry"
            else:
                after = [d for d in (team_days(name) or ())
                         if date.fromisoformat(pu["scratch"]) < d < today]
                if after:
                    seen = played(name, after[0])
                    if seen is False:
                        how, anchor = "missed game", after[0]
            if how is None:
                unc[name] = dict(pu, yahoo=str(raw))
                continue
            ev = {"player": name, "event": "confirmed", "how": how, "since": pu["since"],
                  "scratch": pu["scratch"], "priced_as": pu["priced_as"]}
            if anchor is not None:
                conf[name] = {"how": how, "anchor": anchor.isoformat(), "on": stamp, "yahoo": str(raw)}
                ev["anchor"] = anchor.isoformat()
            events.append(ev)
            continue
        if pc is not None:                          # confirmed earlier, still O: kept for the line
            conf[name] = dict(pc, yahoo=str(raw))
            continue
        if previous is None:
            continue                                # no record at all: today's behaviour
        before = p_raw.get(name)
        before_n = absence.normalised_tag(before)
        if before_n == "O" or before_n not in STARTS_FROM:
            continue                                # (a)
        if not overnight(now):
            continue                                # (d)
        scratch = today - timedelta(days=1)
        if scratch not in set(team_days(name) or ()):
            continue                                # (b)
        if played(name, scratch) is not False:
            continue                                # (c): played, or unknown
        if report_out(name) or has_entry(name):
            events.append({"player": name, "event": "confirmed at once",
                           "how": "report" if report_out(name) else "entry", "scratch": scratch.isoformat()})
            continue
        unc[name] = {"since": stamp, "scratch": scratch.isoformat(), "priced_as": priced_as(before),
                     "previous": before_n, "yahoo": str(raw)}
        events.append({"player": name, "event": "unconfirmed", "since": stamp,
                       "scratch": scratch.isoformat(), "priced_as": unc[name]["priced_as"],
                       "previous": before_n})
    return {"unconfirmed": unc, "confirmed": conf, "events": events}


# =============================================================================
# the run's inputs
# =============================================================================

def inputs(base_path, tags, data=None, actuals=None) -> dict:
    """judge()'s callables for a run, from what is on disk: the NBA schedule
    and PLAYERLIST teams, PLAYERLOG (rostered), data/player_actuals.json, the
    injury entries, and the run's own report verdicts (tags.decided /
    tags.free_agent_decided)."""
    from pathlib import Path
    from .data_loader import PlayerIndex, load_all_data
    from .schedule_strength import build_player_info_map
    from .simulator_betting import team_season_dates
    from . import player_actuals as pa
    from . import week_state as ws
    base = Path(base_path)
    data = data or load_all_data(base, current_week=None)
    info = PlayerIndex(build_player_info_map(data.playerlist))
    teams = team_season_dates(data)
    if actuals is None:
        actuals = pa.load(base, required=False)
    rostered = PlayerIndex({n: n for v in data.get_current_rosters().values() for n in v})
    entries = PlayerIndex({e["player_name"]: e for e in (data.injury_overrides or {}).get("players", [])})
    rep = PlayerIndex({**dict(((getattr(tags, "free_agent_decided", None) or {}).get("nba_report")) or {}),
                       **dict(((getattr(tags, "decided", None) or {}).get("nba_report")) or {})})

    def team_days(name):
        i = info.get(name)
        t = (i or {}).get("nba_team")
        return teams.get(str(t).upper()) if t else None

    def played(name, d):
        if rostered.get(name) is not None:
            seen = ws.log_played(data, name, d)
            if seen is not None:
                return seen
        days = pa.find_days(actuals, name) if actuals else None
        v = (days or {}).get(d.isoformat())
        if v is None:
            return None
        return str(v[1]) == "1"

    def report_out(name):
        v = rep.get(name) or {}
        return any(str(x) == "O" for x in v.values())

    return {"team_days": team_days, "played": played, "report_out": report_out,
            "has_entry": lambda n: entries.get(n) is not None}


def previous_record(base_path):
    """The previous tag record's Tags json, or None (no record yet)."""
    from . import tag_records
    rows = tag_records.read(base_path)
    if not rows:
        return None
    return tag_records.latest(base_path)["tags"]


def apply(base_path, tags, *, now: datetime, today: date = None, data=None, previous="read",
          actuals=None) -> dict:
    """Judge this run's tags against the previous record and lay the result on
    `tags` (Tags.hold_unconfirmed): the run's block for the run record,
    {"unconfirmed": [...], "events": [...]}. A run priced without tags is left
    alone."""
    if getattr(tags, "free_agents_assumed_healthy", False) or not hasattr(tags, "hold_unconfirmed"):
        return {"unconfirmed": [], "events": [], "skipped": "no tags"}
    today = today or now.date()
    prev = previous_record(base_path) if previous == "read" else previous
    current = {**dict(getattr(tags, "free_agents", None) or {}), **dict(tags.raw())}
    if any(is_o(t) for t in current.values()):
        calls = inputs(base_path, tags, data, actuals)
    else:                           # nobody is O: judge() asks nothing (it only clears)
        calls = {k: (lambda *a: None) for k in ("team_days", "played", "report_out", "has_entry")}
    res = judge(current, prev, now=now, today=today, **calls)
    tags.hold_unconfirmed(res["unconfirmed"], res["confirmed"])
    return {"unconfirmed": [dict(e, player=n) for n, e in sorted(res["unconfirmed"].items())],
            "events": res["events"]}


def carry_latest(base_path, tags, *, now: datetime = None) -> dict:
    """For a run that fetches Yahoo itself and records nothing (the weekly build,
    refresh_lines by hand, the advice preview): the same judgement against the
    latest record, so it prices what the cloud's last line priced. Its overnight
    condition (d) keeps a daytime fetch from starting a new one."""
    from .league_clock import league_now
    now = now or league_now()
    return apply(base_path, tags, now=now)
