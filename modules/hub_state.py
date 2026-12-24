"""
hub_state.py -- the hub's one payload, output/hub_state.json (Step 1b).

The hub (claude/SELF_RUNNING_DESIGN.md s.3) is a page that displays and never
computes: every number on it is a string in this payload, formatted here.
This module assembles it from what the engine already computes, through the
same builders the newsletter uses, so the hub cannot disagree with the
newsletter (design invariant 17):

  header       the league clock, the engine, price_lock.status and its message,
               the line's own freshness
  matchups     output/live_lines_weekN.json, as live_lines_page decomposes it
               (refuses a payload from another engine: EngineMismatch)
  power        report_builder.build_power_rankings, its order; title odds from
               the latest row of output/title_odds_history.jsonl, change since
               the row before it; adds used through
               transaction_rulings.adds_by_budget_week (add_budget_week)
  rosters      FPPG and L14 from data/player_actuals.json (Yahoo daily lines;
               modules/player_actuals), Proj = PLAYERLIST projectedFPPG, GL,
               Keep = keepability v3 (computed here, never saved: only the
               Monday-published keep chances are scored),
               status = report_builder.build_current_team_health's, joined
               dates through season_performers.joined_dates
  grid         games by players who will play (s.1a of the 1b handoff); the
               next-week tab as rosters will stand with the ledger's pending
               moves applied in the checklist's order (task 43a)
  free_agents  data_loader.free_agents, every one with his status (the latest
               tag record's free-agent tags and INJURY_OVERRIDES), two columns
               of games counting only the games he will play (the grid's
               Availability rule), ranked by projected points over those two
               (Yahoo's FPPG x those games), top N (task 39). Until this week's
               Monday window closes the columns are the rest of this week (GL)
               and next week; after it, the next two weeks, since a pickup now
               joins next Monday (rule 7; task 41: free_agent_columns)
  stash        the free agents tagged O or OFS (rule 2: only they can go
               straight into an IL slot), by projection, top N (task 42)
  advice       advice v2 (V2 s.7), behind league_config advice.hub: null while
               it is "off" (the page shows the empty slot); when "on", the
               view's strings, advice_live.hub_view of output/advice_latest.json
               (written by the run's advice step) in power-rankings order
  moves        every move of the season by budget week (modules/hub_moves,
               task 43): Yahoo's transactions placed by add_budget_week, the
               ledger's pending entries under their claim week
  trade_block  (task 49) its own view, linked from the power rankings card:
               trade_block.current (config/TRADE_BLOCK.json, less a player no
               longer on that roster) in power-rankings order, the mode as a
               chip, each player with the roster's position and NBA team and
               "since MM-DD" (trade_block_view)
  newsletter   the archive index (modules/hub_archive)
  cards        (task 40) every player name above gets a card key beside it
               and is listed here with his live status (modules/hub_cards.
               annotate); the cards themselves are built from the same run's
               data and published as their own encrypted files, never in
               this payload or the page bundle

D (Nick, 11-11): a D-tagged player is out for his next game everywhere the
hub counts games -- the rosters' GL, the free agents' columns and points,
the grid -- through the one rule, Availability.out(). Display only: the
lines and title odds keep the chain and never read Availability.

RAISES (HubInputError, or the builder's own error) on a missing input, naming
the file. The pieces that come later (the ledger, the Monday checklist,
advice) are labelled empty states, never invented data.
"""

from __future__ import annotations

import json
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Dict, List, Optional

SCHEMA = 1
PAYLOAD_RELPATH = Path("output") / "hub_state.json"
# 4c2 (4c1 decision 8): the new hub's Players rows, beside the payload, not in
# it: regenerable (every hub build writes it), not state (the manifest's
# excluded), read back by the v2 page's builder (hub_v2.data.attach_players)
PLAYERS_RELPATH = Path("output") / "hub_players.json"
MOVES_DAYS = 7                     # the ledger view's feed window (move_ledger.hub_view)
WEEKDAY_LETTER = "MTWTFSS"
MINUS = "\u2212"
DASH = "\u2014"
FREE_AGENTS = "(free agents)"      # the Availability "roster" the listed free agents form


class HubInputError(RuntimeError):
    """An input the hub needs is missing or inconsistent; the file is named."""


# =============================================================================
# config
# =============================================================================

def hub_config(league_config: dict = None) -> dict:
    """league_config.json -> "hub". Every key required."""
    if league_config is None:
        from .data_loader import _LEAGUE_CONFIG as league_config
    hub = league_config.get("hub")
    if not isinstance(hub, dict):
        raise HubInputError("config/league_config.json has no \"hub\" block")
    out = {}
    for k in ("free_agents_top_n", "light_night_max", "stash_top_n"):
        v = hub.get(k)
        if not isinstance(v, int) or isinstance(v, bool) or v < 1:
            raise HubInputError(f"config/league_config.json hub.{k} must be a positive integer, "
                                f"not {v!r}")
        out[k] = v
    return out


# =============================================================================
# formatting: every number leaves this module as a string
# =============================================================================

def _pct(x: float) -> str:
    return f"{float(x):.1f}%"


def _num(x: float) -> str:
    """A measured number (points, a projection, a total): DEC1's one decimal,
    "1,756.0" (modules/hub_v2/text.num1, the one definition)."""
    from .hub_v2.text import num1
    return num1(x)


def _signed(x: float) -> str:
    """A spread: DEC1's one decimal with its sign, "\u2212181.5", "+3.0"
    (modules/hub_v2/text.signed1)."""
    from .hub_v2.text import signed1
    return signed1(x)


def _odds(x) -> str:
    n = int(x)
    return f"+{n}" if n > 0 else str(n).replace("-", MINUS)


def _md(d: date) -> str:
    return f"{d.month:02d}-{d.day:02d}"


def _and_list(xs) -> str:
    """"4", "4 and 5", "4, 5 and 6"."""
    xs = list(xs)
    return xs[0] if len(xs) == 1 else ", ".join(xs[:-1]) + " and " + xs[-1]


def _mon_d(d: date) -> str:
    return f"{d.strftime('%a')} {d.strftime('%b')} {d.day}"


def _clock_text(dt: datetime) -> str:
    h = dt.strftime("%I").lstrip("0") or "12"
    return f"{_mon_d(dt.date())}, {h}:{dt.strftime('%M')} {dt.strftime('%p')} Pacific"


# =============================================================================
# the header and the matchups
# =============================================================================

def load_line(base: Path, week: int) -> dict:
    p = base / "output" / f"live_lines_week{week}.json"
    if not p.is_file():
        raise HubInputError(f"{p.relative_to(base)} is missing: the hub shows the live line, and "
                            f"week {week} has none. Run python scripts/refresh_lines.py --week {week}")
    payload = json.loads(p.read_text(encoding="utf-8"))
    if int(payload.get("week", -1)) != week:
        raise HubInputError(f"{p.relative_to(base)} is for week {payload.get('week')}, not {week}")
    return payload


def lock_note(status: dict, base: Path, week: int) -> dict:
    """price_lock.status -> the header's note. When locked, the waiting count
    is the refresh service's own (its runs record), else no count is claimed.
    "short": the same for the header's one line ("tip" True when it ends in a
    time, so "Pacific" follows it; Nick, 12-22: the header was too tall)."""
    from . import price_lock
    if not status["first_tip"]:
        return {"locked": False, "text": "No games today: lines are live.", "short": "No games today", "tip": False}
    tip = datetime.fromisoformat(status["first_tip"])
    tip_text = f"{tip.strftime('%I').lstrip('0')}:{tip.strftime('%M')} {tip.strftime('%p')} Pacific"
    if not status["locked"]:
        return {"locked": False,
                "text": f"Lines lock at today's first tip, {tip_text}.",          # HC1 X3
                "short": f"Lines lock {tip_text.removesuffix(' Pacific')}", "tip": True}
    # Step 3a: each refresh that found the lock on (an entry made while games
    # are on) is one change waiting for the 12:01 AM run (nightly_runs.jsonl)
    from .jsonl_log import read_rows
    waiting = 0
    for r in read_rows(base / "output" / "nightly_runs.jsonl"):
        if r.get("mode") in ("refresh", "poll", "afternoon") and r.get("outcome") == "locked" \
                and datetime.fromisoformat(str(r.get("started_at"))) >= tip:
            waiting += 1
    if waiting:
        return {"locked": True, "text": price_lock.lock_message(waiting), "short": "Lines locked", "tip": False}
    return {"locked": True, "text": f"Lines locked while games are on (first tip {tip_text}); "
                                    "priced after tonight's games.", "short": "Lines locked", "tip": False}


def nba_note(base: Path, block: dict = None) -> dict:
    """The header's small NBA-report note (step 3b s.4): {"text", "flags":
    [lines], "ok"}, both "" / [] when no run has read a report. ok False: the
    report is missing or too old, so the header says so. block: this run's
    "nba_report" block; else the latest run row's (nightly_runs.jsonl)."""
    if block is None:
        from .jsonl_log import read_rows
        for r in reversed(read_rows(base / "output" / "nightly_runs.jsonl")):
            if r.get("nba_report") is not None:
                block = r["nba_report"]
                break
    if not block:
        return {"text": "", "flags": [], "ok": True}
    if block.get("outcome") != "ok" or not block.get("filed_at"):
        why = str(block.get("summary") or "unavailable")
        why = why[:160] + ("\u2026" if len(why) > 160 else "")
        return {"text": why if why.startswith("NBA report") else f"NBA report unavailable ({why})",
                "flags": [], "ok": False}
    from .league_clock import league_tz
    at = datetime.fromisoformat(block["filed_at"]).astimezone(league_tz())
    text = (f"NBA injury report filed {at.strftime('%a')} {at.strftime('%I').lstrip('0')}:"
            f"{at.strftime('%M')} {at.strftime('%p')} Pacific.")
    if block.get("stale"):
        text += " Too old to apply."
    flags = [f["text"] for f in block.get("flags") or []]
    flags += [f"NBA report lists {x['name']} ({x['team']}), not matched: is it {x['maybe']}?"
              for x in block.get("loud") or []]
    flags += [c["text"] for c in block.get("conflicts") or []]       # IA1: the entry wins; ask Nick
    return {"text": text, "flags": flags, "ok": not block.get("stale")}


def build_matchups(line: dict, mviews: dict = None) -> dict:
    """The cards; with mviews (hub_matchups.build_views), each card's three
    view ids and the last week's block (tasks 48a-48c)."""
    done = len(line.get("completed_dates") or [])
    left = len(line.get("remaining_dates") or [])
    cards = []
    for ln in line["lines"]:
        a_fav = float(ln["spread_a"]) < float(ln["spread_b"])
        fav, spread = (ln["manager_a"], ln["spread_a"]) if a_fav else (ln["manager_b"], ln["spread_b"])
        if float(ln["spread_a"]) == float(ln["spread_b"]):
            spread_text = "Pick'em"
        else:
            spread_text = f"{fav} {_signed(spread)}"
        side = lambda s: {"team": ln[f"team_name_{s}"], "manager": ln[f"manager_{s}"],
                          "now": _num(ln[f"banked_{s}"]), "proj": _num(ln[f"projected_final_{s}"]),
                          "win": _pct(ln[f"win_prob_{s}"])}
        cards.append({"a": side("a"), "b": side("b"), "bar_a": _pct(ln["win_prob_a"]),
                      "spread": spread_text, "total": _num(ln["over_under"]),
                      "moneyline": f"{_odds(ln['moneyline_a'])} / {_odds(ln['moneyline_b'])}"})
    total = done + left
    clock = (f"{done} of {total} game days played" if total else "no game days this week")
    if mviews is not None:
        if len(mviews["cards_views"]) != len(cards):
            raise HubInputError("the matchup views do not match the line's matchups")
        for c, v in zip(cards, mviews["cards_views"]):
            c["views"] = v
    return {"clock": clock, "cards": cards, "buttons": {"sum": "Summary", "win": "Win %", "flow": "Game flow"},
            "last": (mviews or {}).get("last")}


# =============================================================================
# power rankings
# =============================================================================

def _parse_expected(text: str) -> tuple:
    parts = [float(x) for x in str(text).split("-")]
    if len(parts) == 2:
        return parts[0], parts[1], 0.0
    if len(parts) == 3:
        return tuple(parts)
    raise HubInputError(f"expected record {text!r} is not W-L or W-L-T")


def odds_kind(week: int, season_config: dict, cup_weeks: list) -> str:
    """"title" through the regular season's next-to-last week; "playoff" from
    its last week (s.3: from week 15); "cup" in the Cup weeks."""
    if week in set(cup_weeks or []):
        return "cup"
    if week >= int(season_config["regular_season_weeks"]):
        return "playoff"
    return "title"


ODDS_LABEL = {"title": "Title odds", "playoff": "Playoff odds", "cup": "Cup odds"}
ODDS_KEY = {"title": "title_odds", "playoff": "playoff_odds", "cup": "cup_odds"}


def title_odds_inputs(base: Path, data, managers) -> tuple:
    """(TitleOddsResult for build_power_rankings, the latest run's whole
    result, the history row before that run's or None).

    Step 1c: the latest title-odds run's result is output/title_odds_latest.json
    (modules/title_odds_run, written by the nightly run and the weekly build
    alike): its odds, expected records (build_power_rankings' second sort
    term) and finish distributions, from ONE run. It no longer comes from
    stats_report_weekN.json, so the Monday-ordering refusal of 1b is gone.

    The run must describe today's standings. The league's records (RECORDS)
    must equal either the records the run saw, or those plus every week the
    run had fully banked from the logs (a 12:01 AM Monday run, before the
    weekly build records the week): otherwise the build refuses."""
    from . import title_odds_history as toh
    from . import title_odds_run as tor_mod
    from .simulator_title_odds import TitleOddsResult
    try:
        latest = tor_mod.load_latest(base)
    except (FileNotFoundError, ValueError) as e:
        raise HubInputError(str(e)) from None
    if set(latest["title_odds"]) != set(managers):
        raise HubInputError(f"the latest title-odds run {latest['run_id']} has odds for "
                            f"{sorted(latest['title_odds'])}, not {sorted(managers)}")
    records = {m: data.get_manager_record(m) for m in managers}
    now = {m: str(records[m]) for m in managers}
    if now != latest["records"] and now != latest["records_after_banked"]:
        moved = ", ".join(f"{m} {latest['records'][m]} -> {now[m]}" for m in managers
                          if now[m] != latest["records"][m])
        raise HubInputError(
            f"the records moved since the title-odds run {latest['run_id']} ({moved}): its odds no "
            "longer describe the standings. Run python scripts\\nightly.py")
    rows = toh.read(base)
    ids = [r["run_id"] for r in rows]
    if latest["run_id"] not in ids:
        raise HubInputError(f"the latest title-odds run {latest['run_id']} has no row in "
                            f"{toh.HISTORY_FILE}: the two were not written by one run")
    prev_rows = rows[:ids.index(latest["run_id"])]
    prev = prev_rows[-1] if prev_rows else None
    tor = TitleOddsResult(
        num_simulations=int(latest["num_simulations"]), current_week=int(latest["pass_current_week"]),
        title_odds={m: float(latest["title_odds"][m]) for m in managers},
        expected_record={m: tuple(float(x) for x in latest["expected_record"][m]) for m in managers},
        finish_distribution={m: {int(k): float(v) for k, v in latest["finish_distribution"][m].items()}
                             for m in managers},
        magic_numbers={}, current_records=records, h2h_records={}, title_odds_delta={})
    return tor, latest, prev


def shown_record(latest: dict, manager: str) -> str:
    """The W-L the hub prints for `manager`: the latest title-odds run's
    records_after_banked (F5, 11-10). The Monday 12:01 AM run banks the week
    that just finished from the logs, so the hub's records move overnight,
    before the weekly build records the week in RECORDS (title_odds_inputs
    has already checked that RECORDS equals the run's records or these).
    Missing raises: never fall back to a stale record."""
    after = latest.get("records_after_banked") or {}
    if manager not in after:
        raise HubInputError(f"the latest title-odds run {latest.get('run_id')} has no "
                            f"records_after_banked for {manager}")
    return str(after[manager])


def build_power(base: Path, data, managers, keeper_watch: dict, week: int, adds: dict,
                budget: int, season_config: dict, cup_weeks: list, *, chart: bool = True) -> tuple:
    """(the power block, the build_power_rankings rows it was ordered by).
    chart=False (HUB-B, HB1 decision 2: hub.version "v2"): no "chart" or
    "chart_title" -- the current page's title-odds chart, which no v2 reader
    reads (v2 draws League's own, hub_v2.data), is not built."""
    from .report_builder import build_power_rankings
    from .data_loader import MANAGER_TO_TEAM
    tor, latest, prev = title_odds_inputs(base, data, managers)
    pf = season_points(data, latest)
    ranked = build_power_rankings(tor, data.records, data.leaguehistory, keeper_watch=keeper_watch)
    kind = odds_kind(week, season_config, cup_weeks)
    key = ODDS_KEY[kind]
    if kind != "title" and not latest.get(key):
        raise HubInputError(f"week {week} shows {ODDS_LABEL[kind].lower()}, and the latest title-odds "
                            f"row {latest['run_id']} has no {key}")
    shown = latest[key]
    before = (prev or {}).get(key) if prev else None
    rows = []
    for pr in ranked:
        m = pr["manager"]
        if before and m in before:
            d = float(shown[m]) - float(before[m])
            delta = (f"\u25b2 {d:.1f}" if d > 0.05 else f"\u25bc {abs(d):.1f}" if d < -0.05 else "\u2013 0.0")
            ddir = "up" if d > 0.05 else "down" if d < -0.05 else "flat"
        else:
            delta, ddir = DASH, "none"
        used = len((adds or {}).get(m, []))
        rows.append({"rank": str(pr["rank"]), "manager": m, "team": MANAGER_TO_TEAM.get(m, m),
                     "record": shown_record(latest, m), "odds": _pct(shown[m]), "delta": delta,
                     "delta_dir": ddir, "adds": f"{used} / {budget}",
                     "adds_over": used > budget,
                     "pf": _num(pf["points"][m]), "seed": f"seed {pf['seeds'][m]}"})
    as_of = datetime.fromisoformat(latest["as_of"])
    note = (f"Change is since the run before ({_clock_text(datetime.fromisoformat(prev['as_of']))})."
            if prev else "Change appears from the second run in the history.")
    block = {"kind": kind, "label": ODDS_LABEL[kind], "rows": rows, "run_id": latest["run_id"],
             "as_of": f"{ODDS_LABEL[kind]} as of {_clock_text(as_of)}",
             "note": note + f" Adds are this week's, out of {budget}, and count chat claims in the "
                           "week they were made. " + pf["note"]}
    if chart:
        block["chart_title"] = TITLE_CHART_LABEL
        block["chart"] = title_chart(base, data, season_config, cup_weeks)
    return block, ranked


TITLE_CHART_LABEL = "Title odds"


def season_points(data, latest: dict) -> dict:
    """Task 48e: each manager's points over the COMPLETED weeks and his Cup
    seed now, through simulator_cup_odds.cup_seeding_points and get_cup_seeds
    -- never a second sum. They read RECORDS' weekly scores (the weeks the
    weekly build has recorded), the same completed weeks as the record
    column; between a Monday 12:01 run that banks the week from the logs and
    that week's weekly build, the record column already counts the week and
    PF does not yet: the note says so. A tie on points would go to
    get_cup_seeds' tiebreak (the standings so far, mid-season)."""
    from .simulator_cup_odds import cup_seeding_points, get_cup_seeds, cup_seeding_weeks
    points = cup_seeding_points(data)
    seeds = get_cup_seeds(data)
    first, last = cup_seeding_weeks()
    have = {}
    for m, entries in (data.records.get("weekly_scores") or {}).items():
        for e in entries if isinstance(entries, list) else []:
            w = e.get("week")
            if w is not None and first <= int(w) <= last:
                have.setdefault(int(w), set()).add(m)
    done = sorted(w for w, ms in have.items() if set(points) <= ms)
    n = done[-1] if done else 0
    if done != list(range(first, n + 1)):
        raise HubInputError(f"RECORDS' weekly scores cover weeks {done}, not weeks {first}-{n} in a row: "
                            "the season points cannot be shown")
    # the seed itself is no longer shown under PF (Nick, 11-11); the note still
    # says what PF decides
    note = (f"PF: points over weeks {first}\u2013{n} completed; the Cup seeds on weeks "
            f"{first}\u2013{last}." if n else
            f"PF: no week completed yet; the Cup seeds on weeks {first}\u2013{last}.")
    if latest.get("records") != latest.get("records_after_banked"):
        note += (" The record column already counts the week banked overnight; its points join PF "
                 "after the weekly build records the week.")
    return {"points": points, "seeds": seeds, "weeks": n, "note": note}


def title_chart(base: Path, data, season_config: dict, cup_weeks: list) -> dict:
    """Task 48d (Nick, 11-10): one line chart of the REGULAR-SEASON title odds
    (title_odds) for the whole season, through hub_charts. Points: each
    league day's last title-odds history row; before the history began, the
    published stats reports, each on the Monday its data describe."""
    from . import title_odds_history as toh, hub_charts as hc
    from .data_loader import MANAGERS
    rows = toh.read(base)
    sched = data.schedule
    starts = {int(w["week"]): date.fromisoformat(str(w["start_date"])[:10]) for w in sched["weeks"]}
    first_hist = min((datetime.fromisoformat(r["as_of"]).date() for r in rows if r.get("title_odds")),
                     default=None)
    reports = []
    for p in sorted((base / "output").glob("stats_report_week*.json")):
        try:
            wk = int(p.stem.replace("stats_report_week", ""))
        except ValueError:
            continue
        day = starts.get(wk + 1)
        if first_hist is not None and day is not None and day >= first_hist:
            continue                                            # the history covers that day
        reports.append(json.loads(p.read_text(encoding="utf-8")))
    try:
        pts = hc.title_points(rows, reports, sched)
        ch = hc.title_odds_chart(pts, sched, list(MANAGERS),
                                 playoff_week=int(season_config["regular_season_weeks"]) + 1,
                                 cup_week=int(cup_weeks()[0]) if callable(cup_weeks) else int(cup_weeks[0]),
                                 label=TITLE_CHART_LABEL)
    except hc.ChartError as e:
        raise HubInputError(str(e)) from None
    return ch


# =============================================================================
# availability: who plays on a day (the grid's rule, s.1a)
# =============================================================================

def override_out_on(entry: dict, d: date, week: int, week_start: date) -> bool:
    """An INJURY_OVERRIDES entry covering day d (of fantasy week `week`):
    the week in out_weeks (from out_from on, when out_from falls in it), or the
    return week before return_date. The same reading as schedule_strength,
    plus out_from (absence.out_from_applies)."""
    from . import absence
    out_from = absence.parse_out_from(entry.get("out_from"))
    if week in set(entry.get("out_weeks") or []):
        if out_from is not None and week_start <= out_from:
            return absence.out_from_applies(d, week_start, out_from)
        return True
    if entry.get("return_week") == week:
        ret = absence.parse_return_date(entry.get("return_date"), entry.get("player_name"))
        if ret is not None and d < ret:
            return True
    return False


class Availability:
    """Who of a roster has a game on a day and will play it."""

    # IA1: nothing decided unless __init__ says so (an instance built without it reads none)
    _report: dict = {}
    _plays: dict = {}
    _rest_out: dict = {}
    _rest: dict = {}
    _rest_review: dict = {}
    decided: dict = {}

    def __init__(self, rosters: dict, il_slots: dict, tags: dict, overrides: dict,
                 this_week: int, player_info: dict, team_dates: dict, weeks: dict, today: date,
                 nba_outs: dict = None, decided: dict = None, ramps: dict = None):
        """team_dates: {NBA team: its game dates}; weeks: {fantasy week:
        (first day, last day)}. from_data() reads both from the engine.
        today: the league day; an O tag counts its games from here.
        nba_outs (step 3b): {player: "YYYY-MM-DD"}, the NBA report's Outs the
        run applied (Tags.nba_outs, kept in the tag record): the grid shows
        that game out, marked (grid_status). Nothing else here reads it.
        decided (IA1): Tags.decided, kept in the tag record -- the NBA report's
        verdict on each game it covers (it decides that game, ahead of the
        tag: plays / Q's range / D out / Out marked) and Nick's live plays
        entries (his tag does not count from their date). The same verdicts
        the lines price through absence.plan_games. IA2: decided["rest"],
        Nick's live rest entries: a b2b entry's second nights show him out,
        marked as a rest (rests(), grid status "rest"); a "1 in N" entry
        changes no night here (which night is a draw), only his chip.
        ramps (RR1): {player: return_ramp.Ramp} (projections._ramps; None with
        return_ramp.apply "off"): his status line's note while it has games to
        come (decided_chips). It changes no night here (its sits are chances)."""
        from .data_loader import PlayerIndex
        from . import absence
        if not isinstance(today, date):
            raise HubInputError("Availability needs today's league date: an O tag's games count from it")
        self.rosters, self.this_week, self.today = rosters, this_week, today
        self.overrides = overrides or {"players": []}
        self.il = {m: PlayerIndex({n: True for n in v}) for m, v in (il_slots or {}).items()}
        self.tags = PlayerIndex(dict(tags or {}))
        self.over = PlayerIndex({e["player_name"]: e for e in (overrides or {}).get("players", [])})
        self.team_dates = {t: set(v) for t, v in team_dates.items()}
        self.info = player_info
        self.weeks = dict(weeks)
        self.absence = absence
        self.nba_outs = PlayerIndex({k: date.fromisoformat(str(v)) for k, v in (nba_outs or {}).items()})
        self.decided = absence.decided_checked(decided)
        self._report = PlayerIndex({k: {date.fromisoformat(d): x for d, x in v.items()}
                                    for k, v in (self.decided.get("nba_report") or {}).items()})
        # IJ2: Nick's plays entries, and his team's next game after each rest night (absence.AfterRest)
        self._plays = PlayerIndex({k: v if isinstance(v, date) else date.fromisoformat(v)
                                   for k, v in absence.plays_dates(self.decided).items()})
        self._rest_out = PlayerIndex({k: date.fromisoformat(v["night"])
                                       for k, v in (self.decided.get("rest_out") or {}).items()})
        self._rest = PlayerIndex(dict(self.decided.get("rest") or {}))
        self._rest_review = PlayerIndex({str(e.get("player_name")): str(e.get("review_on") or "")
                                         for e in (self.overrides.get("rest") or [])})
        self.ramps = ramps
        for m, names in rosters.items():
            for n in names:
                if (self.info.get(n) or {}).get("nba_team") is None:
                    raise HubInputError(f"{n} ({m}) has no NBA team in PLAYERLIST or LINEUPS: his "
                                        "games cannot be counted")

    @classmethod
    def from_data(cls, data, rosters, il_slots, tags, overrides, this_week, player_info, today,
                  nba_outs: dict = None, decided: dict = None):
        from .simulator_betting import team_season_dates
        from .projections import _ramps
        weeks = {int(w["week"]): (date.fromisoformat(str(w["start_date"])[:10]),
                                  date.fromisoformat(str(w["end_date"])[:10]))
                 for w in data.schedule.get("weeks", [])}
        return cls(rosters, il_slots, tags, overrides, this_week, player_info,
                   team_season_dates(data), weeks, today, nba_outs, decided, _ramps(data))

    def week_of(self, d: date) -> int:
        for w, (a, b) in self.weeks.items():
            if a <= d <= b:
                return w
        raise HubInputError(f"{d} is in no fantasy week of config/SCHEDULE.json")

    def has_game(self, name: str, d: date) -> bool:
        return d in self.team_dates.get(self.info[name]["nba_team"], ())

    def o_tag_dates(self, name: str) -> set:
        """An O tag with no injury entry costs at most absence.MAX_TAG_GAMES
        games (Nick, 11-01; the engine's cap): his team's next ones from today,
        across a week boundary if need be (Nick, 11-03: "maximum of 3 missed
        games into the future"). Longer absences go in INJURY_OVERRIDES."""
        dates = sorted(x for x in self.team_dates.get(self.info[name]["nba_team"], ()) if x >= self.today)
        out = set()
        pf = self.plays_from(name)
        for d in dates[:self.absence.MAX_TAG_GAMES]:
            if pf is not None and d >= pf:
                break                       # IA1: the commissioner's call -- the tag stops here
            if self.verdict(name, d) == "plays":
                break                       # IA1: the report has him playing: healthy after
            out.add(d)
        return out

    # --- IA1: the NBA report's verdicts and Nick's plays entries
    def verdict(self, name: str, d: date):
        """The NBA report's verdict on his game on d ("plays", "Q", "D", "O"), or None."""
        v = self._report.get(name)
        return v.get(d) if v else None

    def plays_from(self, name: str):
        """The day his tag stops counting: his live plays entry's date, or (IJ2) his
        team's next game after his rest night. None: neither."""
        return self._plays.get(name)

    def rest_night(self, name: str):
        """IJ2: the game the NBA report has him Out of for rest (that one only), or None."""
        return self._rest_out.get(name)

    # --- IA2: Nick's rest entries
    def rest_of(self, name: str):
        """His live rest entry's shape (absence.rest_spec), or None."""
        return self._rest.get(name)

    def rests(self, name: str, d: date) -> bool:
        """His b2b rest entry sits him on d: his team's back-to-back second
        night (absence.b2b_second_nights, the one definition) that nothing
        above the entry decides (absence.py step 6) -- not an out entry or OFS
        (out_firm), not a game the NBA report covers (its verdict decides, its
        Out included), not a step-3b Out, and not one of his team's next
        MAX_TAG_GAMES games while a Q/D/O tag counts (the chain decides those).
        A "1 in N" entry decides no single night here: False."""
        spec = self.rest_of(name)
        if not spec or spec.get("kind") != "b2b" or not self.has_game(name, d):
            return False
        team = self.team_dates.get(self.info[name]["nba_team"], ())
        if d not in self.absence.b2b_second_nights(team):
            return False
        if self.verdict(name, d) is not None or self.nba_outs.get(name) == d or self.out_firm(name, d):
            return False
        tag = self.tag_on(name, d)
        if tag is not None and self.absence.chain_tag(tag) is not None:
            nxt = sorted(x for x in team if x >= self.today)[:self.absence.MAX_TAG_GAMES]
            if d in nxt:
                return False
        return True

    def tag_on(self, name: str, d: date):
        """His Yahoo tag as it counts on d: None from a live plays entry's date."""
        pf = self.plays_from(name)
        if pf is not None and d >= pf:
            return None
        return self.tags.get(name)

    def decided_chips(self, name: str) -> list:
        """The status line's IA1 text (Nick, 11-28: visible to the league):
        "Commissioner's call: plays from Mon 11-30" for a live plays entry;
        "NBA report: available for Mon 11-30" (or Questionable, Doubtful, Out)
        when the report decides his next game -- for a player with a Q/D/O
        tag, or any player the report has less than available."""
        out = []
        pf = self.plays_from(name)
        night = self.rest_night(name)
        if night is not None:                    # IJ2: the reason, in place of the report's "Out"
            out.append({"text": self.absence.rest_night_text(night, self.today), "kind": "note"})
        if pf is not None and not isinstance(pf, self.absence.AfterRest):
            out.append({"text": f"Commissioner's call: plays from {pf:%a} {pf.month:02d}-{pf.day:02d}",
                        "kind": "note"})
        spec = self.rest_of(name)
        if spec:                             # IA2: the commissioner's rest call
            rv = self._rest_review.get(name)
            when = ""
            if rv:
                r = date.fromisoformat(rv[:10])
                when = f" (review {r.month:02d}-{r.day:02d})"
            out.append({"text": f"Commissioner's call: {self.absence.rest_text(spec)}{when}", "kind": "note"})
        nxt = self.next_game(name)
        v = self.verdict(name, nxt) if nxt is not None else None
        if v is not None:
            tag = self.tags.get(name)
            chained = tag is not None and self.absence.chain_tag(tag) is not None
            if (chained or v != "plays") and nxt != night:
                word = {"plays": "available", "Q": "Questionable", "D": "Doubtful", "O": "Out"}[v]
                out.append({"text": f"NBA report: {word} for {nxt:%a} {nxt.month:02d}-{nxt.day:02d}",
                            "kind": "note"})
        r = self.ramps.get(name) if self.ramps else None
        if r is not None and max(list(r.factors) + list(r.b2b) + [r.return_game]) >= self.today:
            from .return_ramp import note
            said = note(r, self.today)                             # RR1: once, while it has games to come (B14)
            if said:
                out.append({"text": said, "kind": "note"})
        return out

    def for_free_agents(self, names, tags: dict, extra_info: dict = None,
                        decided: dict = None) -> "Availability":
        """The same rule for the listed free agents (task 39): this instance's
        schedule, weeks, overrides, player info and today, with the free
        agents' own tags, as one "roster" (FREE_AGENTS) with no IL slots.
        Raises, as the constructor does, for a free agent with no NBA team.
        extra_info (5c): player-info entries for free agents the info lacks
        (their team from the reference fallback, hub_v2.players.fa_team); an
        entry the info already has is never replaced.
        decided (S3): the free agents' NBA-report verdicts (free_agent_decided:
        {"nba_report": ...}), read exactly as a rostered player's (verdict(),
        out(), grid_status()); None: none decided, as before."""
        info = self.info
        if extra_info:
            from .data_loader import PlayerIndex
            info = PlayerIndex(dict(self.info))
            for n, v in extra_info.items():
                if (info.get(n) or {}).get("nba_team") is None:
                    info[n] = v
        return Availability({FREE_AGENTS: list(names)}, {}, tags, self.overrides, self.this_week,
                            info, self.team_dates, self.weeks, self.today, None, decided, self.ramps)

    def with_rosters(self, rosters: dict, il_slots: dict, tags: dict,
                     joiner_decided: dict = None) -> "Availability":
        """The same rule for other rosters (task 43a: next week's, with the
        ledger's pending moves applied): this instance's schedule, weeks,
        overrides, player info and today. joiner_decided (S3): the joining
        free agents' verdicts (free_agent_decided), added to this instance's."""
        dec = self.decided
        for part in ("nba_report", "rest_out"):          # IJ2: a joiner's rest night too
            if joiner_decided and joiner_decided.get(part):
                dec = {**dec, part: {**dict(dec.get(part) or {}), **joiner_decided[part]}}
        return Availability(rosters, il_slots, tags, self.overrides, self.this_week, self.info,
                            self.team_dates, self.weeks, self.today, dict(self.nba_outs), dec, self.ramps)

    def plays(self, name: str, d: date) -> bool:
        """His team plays on d and he is not out (OFS, an O tag's next 3
        games, a D tag's next game, an injury entry's dates). The one rule the
        grid and the free agents' GL, Next and points all count with. IL slots
        are the roster's, applied by players(). DISPLAY ONLY: the lines and
        title odds never read Availability (they keep the chain, CHAIN_PLAY;
        tests/test_trade_block.py pins it)."""
        return self.has_game(name, d) and not self.out(name, d)

    def playable(self, name: str, days) -> List[date]:
        """The days of `days` he will play (plays())."""
        return [d for d in days if self.plays(name, d)]

    def override_covers(self, name: str, days) -> Optional[dict]:
        """His INJURY_OVERRIDES entry when it keeps him out on any of `days`,
        else None (an entry whose dates have passed, or start later, is not
        his status now)."""
        e = self.over.get(name)
        if e is None:
            return None
        for d in days:
            w = self.week_of(d)
            if override_out_on(e, d, w, self.weeks[w][0]):
                return e
        return None

    def out(self, name: str, d: date) -> bool:
        """Out on d: firmly (out_firm: OFS, an O tag's next 3 games, an injury
        entry's dates), or a D tag's next game (Nick, 11-11: "treat D as out
        for his next game everywhere the hub counts games" -- the rosters'
        games left, the free agents' columns and points, the grid), or a game
        the NBA's injury report has him Out for (Nick, 11-11: the same, for the
        report). The one home of both rules; display only -- the lines and
        title odds read the report through the tags' chain, not this."""
        if self.out_firm(name, d):
            return True
        v = self.verdict(name, d)
        if v is not None:                    # IA1: the report decides the game it covers
            return v in ("O", "D")
        if self.nba_outs.get(name) == d:
            return True
        tag = self.tag_on(name, d)
        if (tag is not None and self.absence.normalised_tag(tag) == "D"
                and d == self.next_game(name)):
            return True
        return self.rests(name, d)           # IA2: a b2b rest entry's second night

    def out_firm(self, name: str, d: date) -> bool:
        """OFS, an O tag's next 3 games, an injury entry's dates. IA1: a game
        the NBA report decides is not an O tag's (verdict), and a live plays
        entry ends the O tag's games (o_tag_dates)."""
        tag = self.tags.get(name)
        if tag is not None and self.absence.season_out(tag):
            return True
        if (tag is not None and self.absence.normalised_tag(tag) == "O" and self.verdict(name, d) is None
                and d in self.o_tag_dates(name)):
            return True
        e = self.over.get(name)
        if e is not None:
            w = self.week_of(d)
            if override_out_on(e, d, w, self.weeks[w][0]):
                return True
        return False

    def players(self, manager: str, d: date) -> List[str]:
        il = self.il.get(manager) or {}
        return [n for n in self.rosters.get(manager, []) if n not in il and self.plays(n, d)]

    # --- the games grid's own display (step 3b s.5; Nick 11-08/11-10): the Q
    # range and the NBA report's mark are the GRID ONLY. D is out() itself
    # (11-11), so every count agrees with the grid on D. The lines and title
    # odds keep the chain.
    def next_game(self, name: str):
        """His team's next game from today (today's included), or None."""
        ds = sorted(x for x in self.team_dates.get(self.info[name]["nba_team"], ()) if x >= self.today)
        return ds[0] if ds else None

    def grid_status(self, name: str, d: date) -> str:
        """"none" (no game), "out", "nba" (out: the NBA report has him Out that
        game), "rest" (out: his b2b rest entry's second night, IA2), "maybe"
        (a Q tag's next game: the range's high end counts him, the low end
        doesn't) or "plays".
          O       unchanged: out for his team's next 3 games (out_firm());
          D       out for his next game only (out(), the one D rule); later
                  games count as playing;
          Q       his next game is a range (option C, on trial);
          NBA Out that game is out, marked (before D, as since 3b: a D
                  player Out on the report shows the mark)."""
        if not self.has_game(name, d):
            return "none"
        v = self.verdict(name, d)
        if v == "O" and not self.out_firm(name, d):
            tag = self.tags.get(name)
            # an O-tagged player the report also has Out shows out, as since 3b
            if tag is not None and self.absence.normalised_tag(tag) == "O" and \
                    d in set(sorted(x for x in self.team_dates.get(self.info[name]["nba_team"], ())
                                    if x >= self.today)[:self.absence.MAX_TAG_GAMES]):
                return "out"
            return "nba"
        if self.out_firm(name, d):
            return "out"
        if v is not None:                    # IA1: the report decides the game it covers
            return {"plays": "plays", "Q": "maybe", "D": "out"}[v]
        if self.nba_outs.get(name) == d:
            return "nba"
        if self.rests(name, d):              # IA2: out, marked as a rest
            return "rest"
        if self.out(name, d):
            return "out"
        tag = self.tag_on(name, d)
        norm = self.absence.normalised_tag(tag) if tag is not None else None
        if norm == "Q" and d == self.next_game(name):
            return "maybe"
        return "plays"

    def grid_players(self, manager: str, d: date) -> tuple:
        """(sure, maybe, nba_out): who plays for certain, who is a Q's next
        game, and who is out on the NBA report, IL slots excluded."""
        il = self.il.get(manager) or {}
        sure, maybe, nba = [], [], []
        for n in self.rosters.get(manager, []):
            if n in il:
                continue
            st = self.grid_status(n, d)
            (sure if st == "plays" else maybe if st == "maybe" else nba if st == "nba" else []).append(n)
        return sure, maybe, nba


# =============================================================================
# free agents: status, playable games, the two-week ranking (task 39)
# =============================================================================

# TO1 (unconfirmed_o): the status chip of a player whose O is unconfirmed, and
# its one plain line (a note under his status, as the NBA report's call is)
from .unconfirmed_o import MARK as UNCONFIRMED_MARK, TIP_TEXT as UNCONFIRMED_TIP   # noqa: E402

PTS_LABEL = "Pts (3 wks)"
PTS_LABELS = {3: "Pts (3 wks)", 2: "Pts (2 wks)"}   # by the count of shown columns (48g)


def free_agent_tags(tag_row: dict, names) -> dict:
    """{free agent (PLAYERLIST's spelling): his tag} from a tag record (the
    latest, tag_records.latest). The record's free-agent tags first (every
    PLAYERLIST free agent since 1c-i); a player dropped since the fetch is
    found among its rostered tags. A record with no free-agent tags, a free
    agent in neither, or a tag with no rule RAISES: an untagged free agent
    is never read as healthy (the 10-29 preview's Zubac lesson)."""
    from .data_loader import PlayerIndex
    from . import absence
    from .tag_records import as_tags
    fa_blob = (tag_row.get("tags") or {}).get("free_agents")
    if fa_blob is None:
        raise HubInputError(f"the latest tag record ({tag_row.get('run_id')}) carries no free-agent tags"
                            + (" (a run priced without tags)" if (tag_row.get("tags") or {})
                               .get("free_agents_assumed_healthy") else "")
                            + ": the free agents' statuses cannot be shown. Run python scripts\\nightly.py")
    eff = as_tags(tag_row)                   # TO1: the effective tags, as the engines price them
    fa_idx = PlayerIndex(dict(eff.free_agents))
    ro_idx = PlayerIndex(dict(eff))
    out, missing, bad = {}, [], []
    for n in names:
        t = fa_idx.get(n)
        if t is None:
            t = ro_idx.get(n)
        if t is None:
            missing.append(n)
            continue
        try:
            absence.tag_kind(t)
        except absence.UnmodelledTag as e:
            bad.append(f"{n}: {e}")
            continue
        out[n] = str(t)
    if missing:
        raise HubInputError(f"the latest tag record ({tag_row.get('run_id')}) has no tag for free "
                            f"agent(s) {', '.join(missing)}: run python scripts\\nightly.py")
    if bad:
        raise HubInputError("; ".join(bad))
    return out


def free_agent_decided(tag_row: dict, names) -> dict:
    """S3: {"nba_report": {free agent (the caller's spelling): {"YYYY-MM-DD":
    verdict}}} for `names`, from a tag record: the record's free-agent verdicts
    (Tags.free_agent_decided) first; a player dropped since the run is found
    among its rostered verdicts (decided), as free_agent_tags finds his tag.
    Names through PlayerIndex. A record from before S3 has none: {} (nothing
    decided; Yahoo's tag stands, as before). A malformed part raises."""
    from .data_loader import PlayerIndex
    from .fetch_injury_statuses import free_agent_decided_checked
    from . import absence
    t = tag_row.get("tags") or {}
    out = {}
    for part in ("nba_report", "rest_out"):              # IJ2: and his rest night
        fa = PlayerIndex(dict(free_agent_decided_checked(t.get("free_agent_decided")).get(part) or {}))
        ro = PlayerIndex(dict(absence.decided_checked(t.get("decided")).get(part) or {}))
        rep = {}
        for n in names:
            v = fa.get(n)
            if v is None:
                v = ro.get(n)
            if v:
                rep[n] = dict(v)
        if rep:
            out[part] = rep
    return out


def override_back(entry: dict, weeks: dict) -> Optional[date]:
    """When an injury entry says he is back: its return_date, else the first
    day of its return_week, else None (report_builder.build_current_team_health's
    "override, back MM-DD" reads it the same way)."""
    from .absence import parse_return_date
    ret = parse_return_date(entry.get("return_date"), entry.get("player_name"))
    if ret is not None:
        return ret
    rw = entry.get("return_week")
    if rw is not None and int(rw) in weeks:
        return weeks[int(rw)][0]
    return None


def override_chip(entry: dict, av: Availability) -> dict:
    """An injury entry's chip: "O \u00b7 back MM-DD" (or "O \u00b7 no return date")."""
    back = override_back(entry, av.weeks)
    text = f"O \u00b7 back {_md(back)}" if back is not None else "O \u00b7 no return date"
    return {"text": text, "kind": "out"}


def free_agent_status(av: Availability, name: str, tag: str, window) -> dict:
    """A free agent's status chip(s) and source, from his tag and his injury
    entry, in the roster's precedence: OFS, then an injury entry keeping him
    out in the window (the rest of this week and next), then his tag.
      OFS                  "OFS \u00b7 season"
      injury entry         "O \u00b7 back MM-DD" (or "O \u00b7 no return date")
      O tag alone          "O \u00b7 up to 3 games" (absence.MAX_TAG_GAMES)
      Q, D                 "Q", "D"
      SUSP, NA (no effect) the tag, as a note
      healthy, P           no chip"""
    from . import absence
    norm = absence.normalised_tag(tag)
    if absence.season_out(tag):
        return {"source": "season_out", "chips": [{"text": "OFS \u00b7 season", "kind": "out"}]}
    e = av.override_covers(name, window)
    if e is not None:
        return {"source": "override", "chips": [override_chip(e, av)]}
    night = av.rest_night(name)
    if night is not None:                    # IJ2: that game only, and why
        return {"source": "tag", "chips": [{"text": absence.rest_night_text(night, av.today),
                                            "kind": "out" if night >= av.today else "q"}]}
    if norm == "O":
        return {"source": "tag", "chips": [{"text": f"O \u00b7 up to {absence.MAX_TAG_GAMES} games",
                                            "kind": "out"}]}
    if absence.tag_kind(tag) == "chain":
        return {"source": "tag", "chips": [{"text": norm, "kind": "q"}]}
    if norm in absence.NOTE_TAGS:
        return {"source": "note", "chips": [{"text": norm, "kind": "q"}]}
    return {"source": "healthy", "chips": []}


def range_free_agents(fa_records, dropped_recs, fa_av, range_list, top_n: int, later: set, this_days: set,
                      col_days, listed: set) -> tuple:
    """5e (5D2 decision 2): ({range key: [name, best first]}, [extra rows]):
    each range's top_n free agents by projected points over ITS days
    (rank_free_agents' rule: Yahoo's projected FPPG x the games he will
    play), so Semifinals, Finals and Cup surface their own players. A player
    dropped in the chat (rule 11) counts from the next window only (`later`:
    those names while this week's window is open; their games on this_days
    don't count). Players not already `listed` come back as rows in the free
    agents' shape (col_days' columns), for their cards and Players rows."""
    out, need = {}, []
    for r_ in range_list:
        days = list(r_.days)
        rows = rank_free_agents(fa_records, fa_av, days)
        if dropped_recs:
            rows += rank_free_agents(dropped_recs, fa_av, [d for d in days if d not in this_days]) \
                if later else rank_free_agents(dropped_recs, fa_av, days)
            rows.sort(key=lambda x: (-x["_pts"], -x["_proj"], x["name"]))
        out[r_.key] = [x["name"] for x in rows[:top_n]]
        need += [n for n in out[r_.key] if n not in listed and n not in need]
    by = {r["player_name"]: r for r in list(fa_records) + list(dropped_recs or [])}
    extra = rank_free_agents([by[n] for n in need], fa_av, *col_days) if need else []
    return out, [{k: v for k, v in r.items() if not k.startswith("_")} for r in extra]


def rank_free_agents(fa_records, av: Availability, *col_days) -> List[dict]:
    """Every free agent, ranked by projected points over the columns' days
    (free_agent_columns: three since task 48g -- the rest of this week, next
    week and the week after, or the next three weeks; any count is accepted,
    one list of days per column, g1, g2, g3 ...) counting only the games he will play (Yahoo's projected FPPG x
    av.playable games), then higher Proj, then name. Injured players stay on
    the list (an O/OFS player can go straight into an open IL slot, rule 2),
    with what they will actually score. `av` is Availability.for_free_agents.
    Each row carries every value formatted: g1, g2, g3 are the columns'
    games; the "_" keys are the sort's and are dropped by the caller."""
    import math
    window = [d for days in col_days for d in days]
    rows = []
    for r in fa_records:
        n = r["player_name"]
        proj = float(r["projectedFPPG"])
        if math.isnan(proj):
            raise HubInputError(f"free agent {n} has no projectedFPPG in data/PLAYERLIST.xlsx")
        games = [len(av.playable(n, days)) for days in col_days]
        pts = proj * sum(games)
        st = free_agent_status(av, n, av.tags.get(n) or "HEALTHY", window)
        row = {"name": n, "pos": str(r.get("player_position(s)") or ""),
               "nba": av.info[n]["nba_team"], "proj": f"{proj:.1f}"}
        row.update({f"g{i + 1}": str(g) for i, g in enumerate(games)})
        row.update({"pts": f"{pts:.1f}", "tags": st["chips"], "status": st["source"], "_pts": pts,
                    "_proj": proj})
        rows.append(row)
    rows.sort(key=lambda x: (-x["_pts"], -x["_proj"], x["name"]))
    return rows


def free_agent_columns(now: datetime, week: int, wk_dates: dict, nba_schedule, games_on) -> dict:
    """Which games the free-agent table counts (task 41; Nick, 11-05, STATUS
    16q): decided by the BUILD'S CLOCK against this week's Monday window close
    (price_lock.window_close, rule 4), never by weekday name.

      before the close  "this": the rest of this week (GL), next week (Next)
                        and the week after ("Wk N+2"): a pickup in the
                        window joins this week.
      from the close    "ahead": the next three weeks ("Wk N+1", "Wk N+2",
                        "Wk N+3"): a pickup now is a group-chat claim and
                        joins the following Monday (rule 7).
    Three columns since task 48g (Nick, 11-10; two before). The Cup's
    stand-in games carry no marker here (Nick, 11-10): they count as games,
    as the schedule counts them.

    The 12:01 AM Monday build and Monday's pre-tip build show this week;
    Tuesday's 12:01 build switches. A 14-day fantasy week (weeks 7 and 17,
    rule 9) is one column. A week past the season's last fantasy week has no
    column (label DASH, no days): no add rule ends before the last week in
    LEAGUE_RULES or the config, so free agents are counted through it. A
    shown week whose days hold no NBA game RAISES: the schedule is missing,
    not empty. games_on(d) -> the NBA games on day d.

    {"mode", "cols": [{"label", "days", "week"} x 3], "join": the Monday a
    pickup made now joins (None when none can), "closes": the close}."""
    from . import price_lock
    if week not in wk_dates:
        raise HubInputError(f"week {week} is not in config/SCHEDULE.json")
    first = wk_dates[week][0]
    try:
        closes = price_lock.window_close(first, nba_schedule)
    except price_lock.NoGames as e:
        raise HubInputError(str(e)) from None
    today = now.date()

    def col(label, w, days=None):
        if w not in wk_dates:
            return {"label": DASH, "days": [], "week": None}
        if not any(games_on(d) for d in wk_dates[w]):
            raise HubInputError(f"fantasy week {w} ({wk_dates[w][0]} to {wk_dates[w][-1]}) has no NBA "
                                "game in the stored schedule: refetch it (python scripts/"
                                "fetch_nba_schedule.py) -- its free-agent column cannot be counted")
        return {"label": label, "days": list(wk_dates[w] if days is None else days), "week": w}

    if now < closes:
        cols = [col("GL", week, [d for d in wk_dates[week] if d >= today]), col("Next", week + 1),
                col(f"Wk {week + 2}", week + 2)]
        mode, join = "this", first
    else:
        cols = [col(f"Wk {week + 1}", week + 1), col(f"Wk {week + 2}", week + 2),
                col(f"Wk {week + 3}", week + 3)]
        mode = "ahead"
        join = wk_dates[week + 1][0] if (week + 1) in wk_dates else None
    return {"mode": mode, "cols": cols, "join": join, "closes": closes}


def stash_rows(fa_records, av: Availability, window, top_n: int) -> List[dict]:
    """The stash candidates (task 42): free agents TAGGED O or OFS -- only
    they can go straight into an IL slot; a Q or healthy player with
    an injury entry cannot -- by Yahoo's projected FPPG, then name, top N.
    LONG ABSENCES ONLY (task 48f; Nick, 11-10): an O-tagged player is listed
    only when INJURY_OVERRIDES has a live entry for him -- one that keeps him
    out on some day of `window` (Availability.override_covers, the grid's own
    lookup); an O tag alone (at most 3 games) is not a stash. OFS stays as it
    was. So the chips here are only "O \u00b7 back 11-23" (the entry's) and
    "OFS \u00b7 season": the "O \u00b7 up to 3 games" status has no path into
    this table (it stays in free_agent_status for the free agents). `av` is
    the free agents' Availability (their tags). The eligible tags are the
    ledger's own (roster_moves.il_eligible_tags, the rule's one home in the
    config). A display, not advice."""
    from . import absence
    from .move_ledger import il_eligible_tags, tag_il_eligible
    eligible = il_eligible_tags()
    rows = []
    for r in fa_records:
        n = r["player_name"]
        tag = av.tags.get(n)
        if not tag_il_eligible(tag, eligible):           # the ledger's own rule (task 47)
            continue
        season = bool(absence.season_out(tag))
        if season:
            st = {"source": "season_out", "chips": [{"text": "OFS \u00b7 season", "kind": "out"}]}
        else:
            e = av.override_covers(n, window)
            if e is None:                                # an O tag alone: a short absence (48f)
                continue
            st = {"source": "override", "chips": [override_chip(e, av)]}
        proj = float(r["projectedFPPG"])
        rows.append({"name": n, "pos": str(r.get("player_position(s)") or ""), "nba": av.info[n]["nba_team"],
                     "proj": f"{proj:.1f}", "tags": st["chips"], "status": st["source"],
                     "season": season,
                     "season_note": "an IL slot all season: keeper value only" if season else "",
                     "_proj": proj})
    rows.sort(key=lambda x: (-x["_proj"], x["name"]))
    return [{k: v for k, v in x.items() if not k.startswith("_")} for x in rows[:int(top_n)]]


def open_il_text(managers, il_slots: dict, il_cap: int) -> str:
    """Teams with an open IL slot now (Yahoo's IL slots as synced)."""
    open_ = [(m, il_cap - len(il_slots.get(m, []))) for m in managers if len(il_slots.get(m, [])) < il_cap]
    if not open_:
        return "No team has an open IL slot now."
    return "Open IL slots now: " + ", ".join(f"{m} {k}" for m, k in open_) + "."


def _rng(lo: int, hi: int) -> str:
    """A count, or a range "3\u20134" when a Q's next game makes it uncertain
    (step 3b s.5): a payload string, so the page computes nothing."""
    return str(lo) if lo == hi else f"{lo}\u2013{hi}"


def build_grid_tab(av: Availability, managers, days: List[date], light_max: int,
                   nba_games_on: Dict[date, int], standins: dict = None) -> dict:
    """One tab: per manager, per day, the count who will play; overflow over
    10; Starts = the positional fit (schedule_strength.fill_daily_lineup_detail,
    the newsletter grid's own fit; never more than 10); Idle = count - starts.
    standins: {NBA team: {dates}} of the schedule's stand-ins for games the NBA
    has not scheduled (nba_schedule.standin_team_dates, task 46): a cell
    counting any is "est": "1" -- an estimated day, not a sure game.
    5d2: the day itself is hub_v2.ranges.day_fill, the one home of this rule."""
    from .schedule_strength import MAX_STARTERS_PER_DAY
    from .hub_v2.ranges import day_fill
    standins = standins or {}
    rows = []
    for m in managers:
        cells, st_lo, st_hi, id_lo, id_hi = [], 0, 0, 0, 0
        for d in days:
            x = day_fill(av, m, d, light_max, standins, nba_games_on.get(d, 0))
            (lo, hi), (s_lo, s_hi) = x.count, x.starts
            st_lo, st_hi = st_lo + s_lo, st_hi + s_hi
            id_lo, id_hi = id_lo + x.idle_s[0], id_hi + x.idle_s[1]
            cells.append({"n": _rng(lo, hi), "kind": x.kind,
                          "overflow": str(max(0, hi - MAX_STARTERS_PER_DAY)),
                          "starts": _rng(s_lo, s_hi), "est": "1" if x.est else "",
                          "rng": "1" if hi != lo else "", "nba": "1" if x.nba_out else "",
                          "nba_names": ", ".join(x.nba_out)})
            if x.idle[1]:                         # Nick 11-30: games left on the bench (Team > Schedule's "+N")
                cells[-1]["idle"] = str(x.idle[1])
        rows.append({"manager": m, "cells": cells, "starts": _rng(st_lo, st_hi),
                     "idle": _rng(min(id_lo, id_hi), max(id_lo, id_hi)),
                     "rng": "1" if (st_lo, id_lo) != (st_hi, id_hi) else "", "_starts": (st_lo, st_hi)})
    rows.sort(key=lambda r: (-r["_starts"][0], -r["_starts"][1], r["manager"]))
    for r in rows:
        del r["_starts"]
    return {"days": [{"dow": WEEKDAY_LETTER[d.weekday()], "day": str(d.day), "date": d.isoformat()}
                     for d in days],
            "range": (f"{days[0].strftime('%b')} {days[0].day}\u2013"
                      f"{days[-1].strftime('%b')+' ' if days[-1].month != days[0].month else ''}{days[-1].day}"
                      if days else ""),
            "rows": rows,
            "has_range": "1" if any(c["rng"] for r in rows for c in r["cells"]) else "",
            "has_nba": "1" if any(c["nba"] for r in rows for c in r["cells"]) else ""}


# =============================================================================
# the trade block (task 49): its own view, linked from the power rankings card
# =============================================================================

MODE_CHIP_KIND = {"buying": "buy", "selling": "sell", "neutral": "neu"}
TRADE_BLOCK_EMPTY = "Nothing listed."


def trade_block_view(block: dict, power_rows: list, roster_blocks: dict, deadline: date,
                     today: date) -> dict:
    """The view's payload, every value a string: one card per team in power-
    rankings order (power_rows), the mode as a chip with the day it was set,
    the two lists (only those with a player) with each player's position, NBA
    team and "since MM-DD" (the roster's own pos and NBA strings), "Nothing
    listed." for a team with no player listed, and the foot. `block` is
    trade_block.current (a player no longer on the roster is not in it).
    R2a: each row's "since_day" ("since Dec 3", rule A.10) and each card's
    "looking" (the "looking for" line as typed, "" when none; the page
    cleans it) and "looking_since" ("since Dec 14")."""
    from .trade_block import LISTS, LIST_LABEL, MODE_LABEL, md

    def mon_day(day) -> str:
        d = date.fromisoformat(str(day))
        return f"since {d:%b} {d.day}"
    cards = []
    for r in power_rows:
        m = r["manager"]
        t = block["teams"].get(m)
        if t is None:
            raise HubInputError(f"the trade block has no team for {m}")
        on = {p["name"]: p for p in roster_blocks[m]["players"]}
        lists = []
        for lst in LISTS:
            rows = []
            for e in t[lst]:
                p = on.get(e["player"])
                if p is None:
                    raise HubInputError(f"{e['player']} is on {m}'s trade block but not in his roster block")
                rows.append({"name": p["name"], "pos": p["pos"], "nba": p["nba"],
                             "since": f"since {md(e['set'])}", "since_day": mon_day(e["set"])})
            if rows:
                lists.append({"label": LIST_LABEL[lst], "key": lst, "rows": rows})
        cards.append({"manager": m, "team": r["team"],
                      "mode": {"text": MODE_LABEL[t["mode"]], "kind": MODE_CHIP_KIND[t["mode"]]},
                      "mode_since": f"since {md(t['mode_set'])}" if t["mode_set"] else "",
                      "lists": lists, "empty": "" if lists else TRADE_BLOCK_EMPTY,
                      "looking": (t.get("looking_for") or {}).get("text") or "",
                      "looking_since": mon_day(t["looking_for"]["set"]) if t.get("looking_for") else ""})
    dl = f"{deadline:%a} {deadline:%b} {deadline.day}"                      # R4a (rule A.10); no name in the words
    foot = (f"Text the commissioner to change your block. Clears at the trade deadline ({dl})." if today <= deadline
            else f"The trade deadline ({dl}) has passed: the block was cleared and stays closed until "
                 "next season.")
    return {"title": "Trade block", "link": "Trade block", "cards": cards, "foot": foot}


def unscheduled_note(nba_schedule: dict, days) -> str:
    """Task 46: the one line ("2 games per team in Dec 4-11 not yet scheduled by
    the NBA; counted on estimated days") for a grid tab or the free-agent
    columns whose days touch the unscheduled window -- only while the loaded
    schedule has stand-ins (nba_schedule.info). "" otherwise."""
    from . import nba_schedule as ns
    block = ns.info(nba_schedule)
    if block is None:
        return ""
    a, b = date.fromisoformat(block["from"]), date.fromisoformat(block["to"])
    return ns.note_text(block) if any(a <= d <= b for d in days) else ""


def roster_size_text(n_rostered: int, n_in_il: int, active_cap: int, il_cap: int) -> str:
    """Active and IL counted apart, never one total "of 17" (Nick, 11-02): a
    team of 15 with both IL slots empty has a FULL active roster -- an empty
    IL slot takes only an O/OFS player (rule 2), it is not an open spot."""
    active = n_rostered - n_in_il
    if active > active_cap or n_in_il > il_cap or active < 0:
        raise HubInputError(f"a roster of {n_rostered} with {n_in_il} in IL is over the league's "
                            f"{active_cap} active + {il_cap} IL")
    return f"Active {active}/{active_cap} \u00b7 IL {n_in_il}/{il_cap}"


# =============================================================================
# the build
# =============================================================================

def build(base_path=".", *, now: datetime = None, data=None, allow_engine_mismatch: bool = False,
          previous_engine_ok: bool = False,
          archive_index: dict = None, echo=print, night: str = "build", night_out: dict = None,
          nba_report: dict = None, returns: dict = None, cards_out: dict = None, ratings_out: dict = None,
          players_out: dict = None, awards_out: dict = None, mvp_odds_blob: dict = None,
          v1_keys: bool = None, fa_value_out: dict = None, fa_value_reprice: bool = False) -> dict:
    """The hub's payload. night (Step 3a): "build" builds the matchup
    paragraph (the nightly run, and a desk build); "reuse" shows the nightly
    run's stored one (a refresh, a pre-tip run). night_out, when given, gets
    {"night": the built paragraphs} for the nightly run to store.
    nba_report (step 3b): the run's "nba_report" block (nightly.step_nba_report);
    a desk build reads the latest run row that carries one.
    returns (HF1): the run's "returns" block (nightly.step_returns, the flags
    it raised as issues); any other build reads the latest run row that
    carries one. Home's flags line is its flags still open against
    INJURY_OVERRIDES as it stands now (modules/open_flags).
    cards_out (task 40), when given, gets {"keeper_watch", "data"} so the
    run's player cards are built from this build's own keepability.
    ratings_out (4c1), when given, gets the ratings step's record
    (ratings_step): the nightly appends its history line once the hub is
    published, and records its error and seconds.
    awards_out (4c5), when given, gets the awards step's record
    (awards_step): the nightly appends its pending history lines (every
    finished week not on file) once the hub is published.
    mvp_odds_blob (4c6), when given, replaces output/mvp_odds.json for the
    MVP odds (a scratch preview: build_hub_state.py --mvp-odds).
    fa_value_out (VTY1), when given (the nightly run only), makes this build
    PRICE Value to you over every Market range (hub_v2.team_value.span_price)
    and gets {"record"}: the nightly writes it (team_value.write_ranges,
    output/fa_value_ranges.json). Without it -- every other run, and a desk
    build -- the build REUSES that record (team_value.reuse) and prices none.
    fa_value_reprice (WR1), with fa_value_out: reuse the record, and price
    again only each manager whose roster changed since it priced him; the
    updated {"record"} comes back with {"repriced": [managers], "seconds"}.
    Every run but the nightly passes it (nightly.step_hub).
    players_out (4c2), when given, gets the new hub's Players file
    (hub_v2.data.players_file: v2.players, stamped with this payload): the
    payload itself never holds v2.players. Write it with write_players(base,
    ...); the v2 page's builder reads it back (attach_players).
    v1_keys (HUB-B, HB1 decision 2): build the current (v1) page's own keys
    (power.chart and chart_title, grid, the matchup chart views,
    advice_empty). None (the default): only under hub.version "v1"; under
    "v2" no v2 reader reads them (store_v2 used to drop them). A test that
    checks the v1 keys on a real build passes True."""
    base = Path(base_path)
    from .league_clock import league_now
    from .data_loader import (load_all_data, MANAGERS, MANAGER_TO_TEAM, PlayerIndex,
                              free_agents as dl_free_agents, add_budget_for, CURRENT_SEASON,
                              _LEAGUE_CONFIG)
    from . import week_state as ws, price_lock, live_lines_page as llp, player_actuals as pa
    from . import nba_top_night, open_flags
    from .data_loader import load_injury_overrides
    from . import keepability_v3 as kv3
    from .report_builder import build_current_team_health
    from .simulator_betting import schedule_week_dates
    from .schedule_strength import build_player_info_map, augment_player_info_from_lineups
    from .simulator_cup_odds import cup_weeks
    from .season_performers import joined_dates, season_first_day, load_nba_schedule

    cfg = hub_config()
    now = now or league_now()
    if now.tzinfo is None:
        raise HubInputError("the hub's clock must be timezone-aware (the league clock)")
    today = now.date()
    data = data or load_all_data(base, current_week=None)
    data.plan_now = now                      # 44b s.2: the roster plan's open window, at the hub's clock
    week = ws.week_for_date(data, today)
    report_week = week - 1
    managers = list(MANAGERS)
    wk_dates = schedule_week_dates(data)
    this_days = [d for d in wk_dates[week] if d >= today]
    next_days = list(wk_dates.get(week + 1) or [])
    yesterday = today - timedelta(days=1)

    # --- the line, and its engine
    line = load_line(base, week)
    check = llp.engine_check(line, base)
    # previous_engine_ok (11-11): a run that cannot price this week's line (a
    # refresh while prices are locked, a facts-only trade-block refresh) may
    # show the line the PREVIOUS clean engine priced, right after set-engine,
    # with a calm note -- never a dirty or unknown engine's line, and never on
    # a run that prices (the nightly). It was failing every locked entry made
    # between set-engine and the next priced run.
    engine_note = None
    if not check["ok"] and previous_engine_ok and check["payload"] \
            and not str(check["payload"]).endswith(("-dirty", "-unknown")):
        engine_note = "These lines are from before today's update; they re-price at the next one."   # HC1 X5
        check = dict(check, ok=True)
    if not check["ok"] and not allow_engine_mismatch:
        raise llp.EngineMismatch(f"week {week} live line: {check['why']}")
    status = price_lock.status(now, data.nba_schedule)
    line_at = datetime.fromisoformat(line["generated_at"])
    line_text = header_line_text(base, week, line_at)
    # H52: a refused closing line no longer stops the night: the hub says so
    from . import closing_line as _cl
    closing_note = _cl.refusal_note(base, now, data) or None

    # --- the tags: the latest Yahoo fetch (output/tag_records.jsonl, step 1c),
    # facts that update every night whether or not the line was priced
    from .roster_plan import load_il_slots, check_against_rosters
    from . import tag_records
    rosters = {m: list(v) for m, v in data.get_current_rosters().items()}
    try:
        tag_row = tag_records.latest(base)
    except tag_records.TagRecordError as e:
        raise HubInputError(str(e)) from None
    tags = tag_records.hub_tags(tag_row, [n for v in rosters.values() for n in v])
    unconfirmed_o = tag_records.unconfirmed(tag_row)     # TO1: shown "O?" (UNCONFIRMED_MARK)
    il_state = load_il_slots(base, data)
    if int(il_state.get("fantasy_week", -1)) != week:
        raise HubInputError(f"data/IL_SLOTS.json is for fantasy week {il_state.get('fantasy_week')}, "
                            f"not week {week}: run python scripts/sync_transactions.py --week "
                            f"{report_week} --apply")
    check_against_rosters(il_state, rosters)
    il_slots = {m: list(v) for m, v in (il_state.get("slots") or {}).items()}

    # --- the builders
    health = build_current_team_health(data, report_week, injury_statuses=tags, il_state=il_state,
                                       decided=(tag_row.get("tags") or {}).get("decided"))
    # 4c1: the live log (keeper_history.live_inputs, ~7 s) is built once and
    # shared by the keep chances and the ratings. If it cannot be built here,
    # keeper_watch builds it itself and raises with its own words, as before.
    from . import keeper_history as kh
    try:
        live = kh.live_inputs(base, kh.Inputs.load(base))
    except Exception:                                # noqa: BLE001 -- keeper_watch names the input
        live = None
    kw = kv3.keeper_watch(data, report_week, root=base, live=live)
    keep_of = {(p["manager"], p["player_name"]): p for p in kw["players"]}
    budget = add_budget_for(CURRENT_SEASON)
    if budget is None:
        raise HubInputError(f"no add budget for {CURRENT_SEASON}")
    sched = data.schedule
    # the move ledger (step 2): facts update as soon as an entry lands
    from . import move_ledger as ml
    ledger_mode = ml.mode()
    lv = ml.hub_view(base, now, data.nba_schedule, feed_days=MOVES_DAYS)
    # the ledger's count: a claim is used the moment it is posted (rule 12);
    # one function for the hub and the weekly report (5g s.1)
    adds = ml.counted_adds(base, sched, week, lv, ledger_mode=ledger_mode)
    # HUB-B (HB1 decision 2): under hub.version "v2" the current (v1) page's own keys are
    # not built -- power.chart, grid, the matchup chart views, advice_empty (V2_UNREAD and
    # the views store_v2 cut; no v2 reader reads them). "v1" builds them, as before.
    if v1_keys is None:
        from . import hub_version
        v1_keys = hub_version.version(base) == "v1"
    power, ranked = build_power(base, data, managers, kw, week, adds, budget,
                                _LEAGUE_CONFIG["season"], cup_weeks(), chart=v1_keys)
    actuals = pa.load(base)
    first_day = date.fromisoformat(actuals["first_day"])
    joined, jfail = joined_dates(base, rosters, sched, first_day.isoformat())
    if jfail:
        raise HubInputError("when a player joined his team: " + "; ".join(jfail))

    # --- players: positions, teams, projections
    pl = data.playerlist
    info = build_player_info_map(pl)
    augment_player_info_from_lineups(info, rosters, data.lineups)
    player_info = info                       # 4c1: kept (the free-agent block reuses the name "info")
    proj = PlayerIndex({r["player_name"]: r for r in pl.to_dict("records")})
    av = Availability.from_data(data, rosters, il_slots, tags,
                                data.injury_overrides or {"players": []}, week, info, today,
                                nba_outs=(tag_row.get("tags") or {}).get("nba_outs") or {},
                                decided=(tag_row.get("tags") or {}).get("decided") or {})
    il_cap = int(_LEAGUE_CONFIG["league_structure"]["il_slots"])
    # --- the matchup views (tasks 48a-48c): Summary, Win %, Game flow per card,
    # this week's and last week's
    if archive_index is None:
        from . import hub_archive
        archive_index = hub_archive.load_index(base)
    from . import hub_matchups, hub_charts, winprob_history
    from .league_clock import league_tz
    try:
        mviews = hub_matchups.build_views(base, data, week=week, line=line, av=av, now=now,
                                          archive_index=archive_index, tz=league_tz(), night=night)
        if night_out is not None:
            night_out["night"] = mviews.get("night")
    except (hub_matchups.SummaryError, hub_charts.ChartError, winprob_history.WinProbHistoryError) as e:
        raise HubInputError(str(e)) from None
    nba_games_on = {}
    for d in this_days + next_days:
        nba_games_on[d] = sum(1 for dates in av.team_dates.values() if d in dates) // 2

    # --- the grid: this week as rosters stand; next week with the ledger's
    # pending moves applied at their windows, in the checklist's order (43a)
    next_av, pending_note = next_week_availability(base, now, data, av, week, tag_row, tags)
    # the NBA's unscheduled games (task 46): stand-ins on estimated days
    from . import nba_schedule as ns
    sdates = ns.standin_team_dates(data.nba_schedule)

    def schedule_note(days) -> str:
        return unscheduled_note(data.nba_schedule, days)

    # 5d2 s.0: every range-dependent number (Schedule, Next week, Players,
    # Market's ranges) from one source: this week's days on this week's
    # rosters, later days on next week's (the grid's own split)
    from .hub_v2 import ranges as v2ranges
    rsrc = v2ranges.Source(av, next_av, week, wk_dates, cfg["light_night_max"], sdates)
    this_tab = build_grid_tab(av, managers, this_days, cfg["light_night_max"], nba_games_on, sdates)
    next_tab = build_grid_tab(next_av, managers, next_days, cfg["light_night_max"], nba_games_on, sdates)
    grid = {"tabs": [
        dict(this_tab, key="this", label="Rest of this week", schedule_note=schedule_note(this_days),
             note=f"From {_mon_d(today)}. Counts players who will play: not in an IL slot, not "
                  "out under an O tag (at most his team's next 3 games), a D tag (his next game), "
                  "OFS, an injury entry, or the NBA's injury report (that game)."),
        dict(next_tab, key="next", label="Next week", schedule_note=schedule_note(next_days),
             note=pending_note + " IL slots as they will stand, injury entries by date, OFS out. "
                  "An O tag costs at most his team's next 3 games from today, which can reach into "
                  "next week."),
    ], "legend": {"light": f"Light night ({cfg['light_night_max']} or fewer)",
                  "over": "More than 10: some sit",
                  "est": "Estimated: games the NBA has not scheduled yet",
                  "range": "A Q-tagged player's next game (the high end counts him, the low end doesn't)",
                  "nba": "\u2020 a player out tonight on the NBA's injury report"},
        "foot": "Starts: games that fit a starting lineup. Idle: games by players who sit."}
    starts_left = {r["manager"]: r["starts"] for r in this_tab["rows"]}

    # --- rosters
    status_of = {}
    for m in managers:
        for p in health["teams"][m]["injured_players"]:
            status_of[(m, p["player"])] = {"source": p["source"], "why": p["why"]}
    over_idx = PlayerIndex({e["player_name"]: e for e in (data.injury_overrides or {}).get("players", [])})
    team_dates = av.team_dates
    roster_blocks = {}
    by_rank = {r["manager"]: r for r in power["rows"]}
    active_cap = int(_LEAGUE_CONFIG["league_structure"]["starters"]) + \
        int(_LEAGUE_CONFIG["league_structure"]["bench"])
    for m in managers:
        il_here = PlayerIndex({n: True for n in il_slots.get(m, [])})
        from .hub_v2.text import hub_minus
        players = []
        for n in rosters.get(m, []):
            row = proj.get(n)
            if row is None:
                raise HubInputError(f"{n} ({m}) is not in data/PLAYERLIST.xlsx: no Yahoo projection")
            k = keep_of.get((m, n))
            if k is None:
                raise HubInputError(f"keepability v3 has no keep chance for {n} ({m})")
            line_k = kv3.line_for(kw, m)
            keep_p = k["keep_k5"] if line_k == 5 else k["keep_k6"] if line_k == 6 else None
            if keep_p is None:
                raise HubInputError(f"{m}'s keeper line is {line_k}; keep chance exists at 5 and 6")
            s_pts, s_gp = pa.season(actuals, n, yesterday)
            l_pts, l_gp = pa.last14(actuals, n, yesterday)
            in_il = n in il_here
            # games he will play, the grid's and the free agents' rule (Nick, 11-04)
            gl = len(av.playable(n, this_days))
            st = status_of.get((m, n), {"source": "healthy", "why": ""})
            chips = []
            if in_il:
                chips.append({"text": "IL slot", "kind": "il"})
                e = over_idx.get(n)
                if e is not None and e.get("return_date"):
                    from .absence import parse_return_date
                    chips.append({"text": f"back {_md(parse_return_date(e['return_date'], n))}",
                                  "kind": "il"})
            elif st["source"] == "season_out":
                chips.append({"text": "OFS", "kind": "out"})
            elif st["source"] == "override":
                chips.append({"text": st["why"].replace("override, ", "out, "), "kind": "out"})
            elif st["source"] == "tag" and unconfirmed_o.get(n) is not None:
                # TO1: Yahoo's O after last night's late scratch, priced as his previous
                # tag until confirmed; the grid counts his priced tag's days
                chips.append({"text": UNCONFIRMED_MARK, "kind": "q"})
                chips.append({"text": UNCONFIRMED_TIP, "kind": "note"})
            elif st["source"] == "tag":
                t = "O" if av.rest_night(n) is not None else st["why"].split(" ")[0]    # IJ2: a rest night's why is words
                chips.append({"text": t, "kind": "out" if t == "O" else "q"})
            if not in_il:
                chips += av.decided_chips(n)       # IA1: the report's call and the commissioner's
            j = joined.get((m, n))
            if j:
                chips.append({"text": f"since {_md(date.fromisoformat(j))}", "kind": "new"})
            chips += (lv["chips"].get(m) or {}).get(n, [])
            sort = {"name": n.lower(),
                    "fppg": (s_pts / s_gp) if s_gp else -1.0,
                    "proj": float(row.get("projectedFPPG") or 0.0),
                    "l14": (l_pts / l_gp) if l_gp else -1.0,
                    "gl": -1 if in_il else gl, "keep": float(keep_p)}
            players.append({
                "name": n, "pos": str(row.get("player_position(s)") or ""),
                "nba": info[n]["nba_team"],
                "fppg": hub_minus(pa.fppg_text(s_pts, s_gp)), "gp": s_gp,    # gp: not shown; his card's GP equals it
                "proj": f"{float(row.get('projectedFPPG') or 0):.1f}",
                "l14": hub_minus(pa.fppg_text(l_pts, l_gp)), "gl": DASH if in_il else str(gl),
                "keep": kv3.pct(keep_p), "keep_strong": keep_p >= 0.5,
                "in_il": in_il, "tags": chips, "status": st, "_sort": sort})
        orders = {}
        for col in ("name", "fppg", "proj", "l14", "gl", "keep"):
            idx = sorted(range(len(players)),
                         key=(lambda i: (players[i]["_sort"][col], players[i]["name"])) if col == "name"
                         else (lambda i, c=col: (-players[i]["_sort"][c], players[i]["name"])))
            orders[col] = idx
        for p in players:
            del p["_sort"]
        n_il = len([x for x in rosters.get(m, []) if x in il_here])
        rk = by_rank[m]
        roster_blocks[m] = {
            "manager": m, "team": MANAGER_TO_TEAM.get(m, m),
            "subtitle": f"{m} \u00b7 {rk['record']} \u00b7 #{rk['rank']}",
            "odds": rk["odds"], "odds_label": power["label"], "adds": f"{len(adds.get(m, []))} of {budget}",
            "starts": f"{starts_left[m]} starts",
            "size": roster_size_text(len(rosters.get(m, [])), n_il, active_cap, il_cap),
            "players": players, "orders": orders, "default_order": "proj",
            "pending": [{"text": j["text"]} for j in lv["joins"].get(m, [])],
            "note": ("FPPG and L14 are actual points per game (L14: the last 14 days). Proj is "
                     "Yahoo's projection. GL is games left this week. Keep is the chance he is "
                     f"one of your {kv3.line_for(kw, m)} keepers.")}

    # --- the trade block (task 49): read once, shown on its own view
    from . import trade_block as tb
    try:
        tblock = trade_block_view(tb.current(base, rosters), power["rows"], roster_blocks,
                                  ml.trade_deadline(), today)
    except (tb.TradeBlockError, ml.LedgerError) as e:
        raise HubInputError(str(e)) from None

    # --- V5: every team's status (public: Nick 12-08, decision 1) and what each status does to Advice
    # (team_status.advice_line: the config's rule, in words); a bad file or config refuses, like the block
    from . import team_status as tsm
    try:
        tstatus = {"teams": tsm.current(base, managers),
                   "advice": {s: tsm.advice_line(s) for s in tsm.STATUSES}}
    except (tsm.TeamStatusError, tsm.TeamStatusConfigError) as e:
        raise HubInputError(str(e)) from None

    # --- free agents (tasks 39, 41): status, playable games in two columns
    # chosen by the clock against this week's window close, ranked by points
    from . import absence
    fcols = free_agent_columns(now, week, {w: list(v) for w, v in wk_dates.items()}, data.nba_schedule,
                               lambda d: sum(1 for ds in av.team_dates.values() if d in ds) // 2)
    col_days = [c["days"] for c in fcols["cols"]]
    claimed_idx = PlayerIndex(dict(lv["claimed"]))
    fa_records = [r for r in dl_free_agents(pl, rosters).to_dict("records")
                  if claimed_idx.get(r["player_name"]) is None]          # rule 10: reserved
    dropped = {}                                                         # rule 11: free next week
    for n, info in lv["dropped"].items():
        row = proj.get(n)
        if row is None:
            raise HubInputError(f"{n}, dropped in the chat (ledger entry {info['entry']}), is not in "
                                "data/PLAYERLIST.xlsx")
        dropped[row["player_name"]] = info
    fa_names = [r["player_name"] for r in fa_records] + list(dropped)
    fa_av = av.for_free_agents(fa_names, free_agent_tags(tag_row, fa_names),
                               decided=free_agent_decided(tag_row, fa_names))
    if fcols["join"] is None:                       # the season's last window has closed
        ranked_fa = []
    else:
        ranked_fa = rank_free_agents(fa_records, fa_av, *col_days)
    if dropped and fcols["join"] is not None:
        # a chat drop is free from the next window: no games in this week's column
        this_mode = fcols["mode"] == "this"
        later = rank_free_agents([proj.get(n) for n in dropped], fa_av,
                                 *([[]] + col_days[1:] if this_mode else col_days))
        for r in later:
            info = dropped[r["name"]]
            if this_mode:
                r["g1"] = DASH
            r["tags"] = [{"text": f"available from {_ml_mon(info['window'])}", "kind": "new"}] + r["tags"]
        ranked_fa = sorted(ranked_fa + later, key=lambda x: (-x["_pts"], -x["_proj"], x["name"]))
    for i, c in enumerate(fcols["cols"]):          # a week past the season: no games, a dash
        if c["week"] is None:
            for r in ranked_fa:
                r[f"g{i + 1}"] = DASH
    fa_rows = []
    top = ranked_fa[:cfg["free_agents_top_n"]]
    # a player dropped in the chat is news: always listed, in rank order, even
    # below the top N (his points count from his window only)
    top += [r for r in ranked_fa[cfg["free_agents_top_n"]:] if r["name"] in dropped]
    for r in top:
        fa_rows.append({k: v for k, v in r.items() if not k.startswith("_")})
    # 5e (5D2 decision 2): each Market range's OWN best free agents (by projected points
    # over that range's days), not the three-week list re-sorted: the names that aren't
    # in the list above ride along in range_rows (so they get cards and Players rows)
    range_names, range_rows = range_free_agents(
        fa_records, [proj.get(n) for n in dropped], fa_av, sched_ctx_ranges(
            fcols, week, today, {int(w): list(v) for w, v in wk_dates.items()}),
        cfg["free_agents_top_n"], {n for n in dropped} if fcols["mode"] == "this" else set(),
        set(this_days), col_days, {r["name"] for r in fa_rows})
    shown = [c for c in fcols["cols"] if c["week"] is not None]
    long_weeks = [c["week"] for c in shown if len(c["days"]) > 7 and c["label"] != "GL"]
    if fcols["mode"] == "this":
        aside = "by projected points, rest of this week + the next two"
        cols_note = (f"This week's window is open until {_clock_text(fcols['closes'])}: a pickup "
                     "now plays from today, so GL counts the rest of this week, Next counts next "
                     "week, and the third column the week after.")
    elif fcols["join"] is None:
        aside = "the season's last window has closed"
        cols_note = "No pickup joins a roster again this season."
    else:
        aside = (f"by projected points, weeks {_and_list([str(c['week']) for c in shown])}: a pickup "
                 f"now joins {_ml_mon(fcols['join'].isoformat())}")
        cols_note = (f"This week's window closed {_clock_text(fcols['closes'])}: a pickup now is a "
                     f"group-chat claim and joins the next Monday, so the columns are the "
                     f"next three weeks.")
        if len(shown) < 3:
            cols_note += f" Week {shown[-1]['week']} is the season's last."
    if long_weeks:
        cols_note += "".join(f" Week {w} is one fantasy week of {len(wk_dates[w])} days: "
                             f"its games are one column." for w in long_weeks)
    pts_label = PTS_LABELS.get(len(shown)) or (f"Pts ({shown[0]['label']})" if shown else PTS_LABEL)
    # no note on the unscheduled Cup games here (Nick, 11-10: "remove it"); the
    # grid's tabs keep theirs
    free = {"rows": fa_rows, "ranges": range_names, "range_rows": range_rows,
            "aside": aside, "pts_label": pts_label, "mode": fcols["mode"],
            "cols": [c["label"] for c in fcols["cols"]],
            "weeks": [c["week"] for c in fcols["cols"]],
            "empty": "No pickup joins a roster again this season.",
            "note": (f"{pts_label}: Yahoo's projected FPPG (Proj) times the games he will play in the "
                     f"columns. {cols_note} The columns count only games he will play: an injury "
                     f"entry's dates, OFS, an O tag's next {absence.MAX_TAG_GAMES} games (no injury "
                     "entry) and a D tag's next game are left out. Injured players stay listed: an O or "
                     "OFS player can go "
                     "straight into an open IL slot. A player claimed in the group chat leaves this "
                     "list at once; one dropped in the chat joins it, available from the next Monday.")}

    # --- stash candidates (task 42): free agents tagged O or OFS
    stash_recs = fa_records + [proj.get(n) for n in dropped]
    stash = {"rows": ([] if fcols["join"] is None else
                      stash_rows(stash_recs, fa_av, [d for ds in col_days for d in ds], cfg["stash_top_n"])),
             "aside": "OFS, or O with an injury entry, by projection",
             "open_il": open_il_text(managers, il_slots, il_cap),
             "empty": "No free agent is OFS, or tagged O with an injury entry.",
             # HC1 K7 (Nick, 11-30): the wrong IL sentence goes (Q and D are IL-eligible, rule 2)
             "note": "Long absences only. IL slots change only in a Monday window."}

    # --- moves: every move of the season, by budget week (task 43)
    from . import hub_moves
    try:
        moves = hub_moves.build(base, sched, week, managers=managers, budget=budget,
                                live_claims=lv["live_claims"])
    except hub_moves.MovesError as e:
        raise HubInputError(str(e)) from None

    # --- advice v2 (V2 s.7): behind the switch; the advice step wrote it
    from . import advice_live as al
    try:
        advice_raw = al.read_latest(base) if al.hub_switch() == "on" else None     # 4c3: v2 reads it too
        advice = al.hub_view(advice_raw, power["rows"]) if advice_raw is not None else None
    except al.AdviceInputError as e:
        raise HubInputError(str(e)) from None

    # --- newsletter
    newsletter = newsletter_block(archive_index, sched)

    from . import calibration_log as cal
    eng = cal.engine_version(base)
    payload = {
        "schema": SCHEMA,
        "generated_at": now.isoformat(timespec="seconds"),
        "generated_epoch_ms": int(now.timestamp() * 1000),
        "generated_text": _clock_text(now),
        "league_day": today.isoformat(),
        "week": week,
        "engine": {"commit": eng["commit"], "dirty": eng["dirty"],
                   "key": cal.engine_key({"engine_commit": eng["commit"], "engine_dirty": eng["dirty"]})},
        "header": {"title": "League Hub", "week_label": f"Week {week} \u00b7 {_mon_d(today)}",
                   "lock": lock_note(status, base, week),
                   "nba": nba_note(base, nba_report),
                   "line_text": line_text,
                   "engine_mismatch": None if check["ok"] else check["why"],
                   "engine_note": engine_note,
                   "closing_note": closing_note},
        "matchups": build_matchups(line, mviews),
        "matchup_views": (mviews["views"] if v1_keys else           # HUB-B: v2 reads the Summary views only
                          [v for v in mviews["views"] if v.get("kind") != "chart"]),
        "power": power,
        "rosters": roster_blocks,
        "grid": grid,
        "free_agents": free,
        "stash": stash,
        "advice": advice,
        "advice_empty": "Advice is being rebuilt; it returns here once it is ready.",
        "moves": moves,
        "trade_block": tblock,
        "team_status": tstatus,                              # V5
        "newsletter": newsletter,
        "cards": None,
        "sources": {"line": (Path("output") / f"live_lines_week{week}.json").as_posix(),
                    "title_odds": f"the title-odds run {power['run_id']} (modules/title_odds_run)",
                    "actuals_through": yesterday.isoformat(),
                    "tags": f"Yahoo's tags fetched {tag_row['taken_at']} ({tag_row['mode']} run "
                            f"{tag_row['run_id']})",
                    "il_slots": "data/IL_SLOTS.json",
                    "ledger": f"config/MOVE_LEDGER.json ({ledger_mode} mode)"},
    }
    if not v1_keys:                          # HUB-B: the current page's own keys (see build_power's call)
        del payload["grid"], payload["advice_empty"]
    # 4c1: the ratings (modules/ratings: OVR, POT, the grades) on this build's
    # own inputs. They fail softly until the switch-over, like v2: an error is
    # recorded (ratings_out, the run's "ratings" block) and the build goes on.
    rt = ratings_step(base, live, actuals, echo=echo)
    if ratings_out is not None:
        ratings_out.update(rt)
    # 4c5: the awards and their races (modules/awards), on the same live log;
    # soft like the ratings: the League's Awards say why, the hub goes on.
    aw = awards_step(base, live, actuals, echo=echo, mvp_odds_blob=mvp_odds_blob)
    if awards_out is not None:
        awards_out.update(aw)
    # 4b: the new hub's keys, beside the current page's (modules/hub_v2/data.py):
    # new keys only. They fail softly until the switch-over (the current page is
    # the hub): payload["v2"] is None and payload["v2_error"] says why.
    from .hub_v2 import data as v2data
    payload["v2"], payload["v2_error"] = v2data.build_soft(base, {
        "data": data, "now": now, "week": week, "managers": managers, "team_of": MANAGER_TO_TEAM,
        "power": power, "roster_blocks": roster_blocks, "wk_dates": wk_dates, "av": av, "next_av": next_av,
        "matchup_cards": payload["matchups"]["cards"], "budget": budget, "adds": adds,
        "this_days": this_days, "next_days": next_days, "grid_tabs": grid["tabs"],
        "light_max": cfg["light_night_max"], "standins": sdates, "keeper_watch": kw, "moves": moves,
        "line": line, "matchup_views": mviews["views"], "newsletter": newsletter,
        "matchups_last": payload["matchups"]["last"], "line_text": line_text, "ranges": rsrc}, echo=echo)
    # task 40: a card key beside every player name shown, and the list of cards.
    # The cards fail softly (Nick, 11-12): a failure here (an unknown
    # moves-feed form, two players with one slug, anything) leaves every name
    # plain (hub_cards.strip) and is handed to the run (cards_out["error"]) to
    # record loudly; the hub itself goes on.
    from . import hub_cards
    # CV1: everyone the hub, the newest newsletter and the GM name (modules/coverage, the one list): those on none
    # of the hub's own lists get a card, a row and the daily lines too. Soft, and said in the run's record.
    named = coverage_named(base, payload, now=now, fa_records=fa_records, fa_av=fa_av, info=player_info,
                           window=[d for ds in col_days for d in ds],
                           season_names=sorted(set(data.lineups["player_name"].dropna())), echo=echo)
    try:
        hub_cards.annotate(payload)
    except Exception as e:                           # noqa: BLE001 -- the cards fail softly
        hub_cards.strip(payload)
        err = hub_cards.failure("annotate", e)
        echo(f"PLAYER CARDS FAILED (annotate; the hub goes on with plain names): {err['error']}")
        if cards_out is not None:
            cards_out["error"] = err
    # 5b: the free agents' OVR and POT (ratings.rate_free_agents), against
    # today's rostered players, for every free agent the Players tab lists
    # (after annotate: its universe is the cards' list). Soft: a failure
    # leaves the free agents unrated, says why, and the history line keeps
    # the rostered players only.
    if payload["v2"] is not None and rt.get("result") is not None:
        ratings_fa_step(base, rt, payload, live, actuals, player_info, proj, echo=echo)
        if ratings_out is not None:
            ratings_out.update(rt)
    # 4c1: the Players tab's rows and the ratings' strings (modules/hub_v2/
    # players.py), after annotate: they carry its card keys. New keys under
    # v2 only; a failure leaves v2 out, softly (v2_error), as v2's own does.
    pctx = {"ratings": rt, "actuals": actuals, "yesterday": yesterday, "av": av, "info": player_info,
            "next_days": next_days, "proj": proj, "keeper_watch": kw, "tag_row": tag_row, "ranges": rsrc}
    if payload["v2"] is not None:
        payload["v2"], payload["v2_error"] = v2data.players_soft(base, payload, pctx, echo=echo)
    # 5d2: Team > Schedule and Matchups > Next week (modules/hub_v2/schedule.py),
    # from the one range source, after the Players rows (their card keys)
    if payload["v2"] is not None:
        payload["v2"], payload["v2_error"] = v2data.sched_soft(base, payload, sched_ctx(
            base, now=now, data=data, week=week, today=today, wk_dates=wk_dates, managers=managers,
            rsrc=rsrc, fcols=fcols, fa_av=fa_av, top=top, adds=adds, budget=budget, power=power,
            pending_note=pending_note), echo=echo)
    # 4c2: the roster table's Detailed columns (modules/hub_v2/roster.py, with
    # Team value: modules/hub_v2/team_value.py), after the Players rows they
    # share; then v2.players leaves the payload for its own file (4c1 decision 8)
    if payload["v2"] is not None:
        payload["v2"], payload["v2_error"] = v2data.teams_soft(base, payload, {
            "data": data, "now": now, "week": week, "today": today, "yesterday": yesterday,
            "actuals": actuals, "av": av, "next_av": next_av, "next_days": next_days, "wk_dates": wk_dates,
            "joined": joined, "proj": proj, "tag_row": tag_row, "tags": tags, "il_slots": il_slots,
            "pool": [r["player_name"] for r in fa_records] + list(dropped), "ranges": rsrc,
            # VTY1: Value to you follows Market's ranges; only the nightly prices them
            "range_list": sched_ctx_ranges(fcols, week, today, {int(w): list(v) for w, v in wk_dates.items()}),
            "fa_value_out": fa_value_out, "fa_value_reprice": fa_value_reprice}, echo=echo)
    # 5d2 s.3: the Players tab's Detailed groups (modules/hub_v2/pcols.py),
    # after the roster's Detailed columns, whose strings they share
    if payload["v2"] is not None:
        sw = {int(w): list(v) for w, v in wk_dates.items()}
        payload["v2"], payload["v2_error"] = v2data.pcols_soft(base, payload, {
            "actuals": actuals, "yesterday": yesterday, "proj": proj, "ranges": rsrc, "data": data,
            "fa_av": pctx.get("_fa_av"), "fa_ok": pctx.get("_fa_ok"),
            "range_list": sched_ctx_ranges(fcols, week, today, sw),
            "sched_days": [[d for d in sw.get(week, []) if d >= today], sw.get(week + 1, []), sw.get(week + 2, [])],
            "par": aw.get("par"), "potw_wins": potw_counts(base)}, echo=echo)
    # PC1: the player card's Schedule tab (modules/hub_v2/pcard.py), from the
    # one range source; soft on its own (each card says it couldn't update)
    if payload["v2"] is not None:
        v2data.card_sched_soft(base, payload, {"ranges": rsrc, "fa_av": pctx.get("_fa_av"), "today": today,
                                               "join": fcols.get("join")}, echo=echo)
    # PC2: the card's game log, seasons and career table, and every remaining week
    # (modules/hub_v2/glog.py); soft on its own, like the Schedule tab
    if payload["v2"] is not None:
        from .hub_v2 import glog as _glog
        from .hub_v2.players import schedule_opponents as _sopp, _nba_games as _ngames
        _glog.soft(base, payload, {"data": data, "actuals": actuals, "yesterday": yesterday, "ranges": rsrc,
                                   "today": today, "opp_of": _sopp(_ngames(base))}, echo=echo)
    # V4: the Advice scorecard (modules/advice_scorecard.py), soft: a failure is the card's own
    # line ("couldn't update") and the hub goes on; only while the Advice segment is shown
    scorecard = None
    if payload["v2"] is not None and advice_raw is not None:
        from . import advice_scorecard as _asc
        scorecard = _asc.soft(base, data, actuals, dict(MANAGER_TO_TEAM), list(payload["v2"]["team_order"]),
                              echo=echo)
    # 4c3: the Market tab (modules/hub_v2/market.py), after the Players rows it
    # reads (card keys, FPPG, L14), before they leave the payload
    if payload["v2"] is not None:
        payload["v2"], payload["v2_error"] = v2data.market_soft(base, payload, {
            "scorecard": scorecard,                                   # V4
            # V3: the night's trade ideas (output/trade_ideas.json), stale ones dropped; soft
            "trade_ideas": trade_ideas_step(base, now, data, list(managers), echo=echo) if advice_raw is not None
            else None,
            "fa_av": fa_av,
            "col_specs": [{"w": c["week"], "label": c["label"],
                           "sub": "rest" if (fcols["mode"] == "this" and i == 0) else "",
                           "days": list(c["days"]), "long": len(c["days"]) > 7}
                          for i, c in enumerate(fcols["cols"])],
            "advice_on": advice_raw is not None, "advice": advice_raw, "show_title": al.show_title_odds(),
            "first_day": first_day, "ranges": rsrc, "proj": proj, "wk_dates": wk_dates,
            "today": today, "week": week,                                 # AR1: the Advice grid's weeks
            "now": now,                                     # Nick 11-30: a window closed since the pricing
            "range_list": sched_ctx_ranges(fcols, week, today, {int(w): list(v) for w, v in wk_dates.items()})},
        echo=echo)
    # 5e: Home's Last night . Tonight and Moves window (modules/hub_v2/home.py), each soft
    if payload["v2"] is not None:
        v2data.home_soft(base, payload, {
            "now": now, "today": today, "week": week, "wk_dates": wk_dates, "nba_schedule": data.nba_schedule,
            "lineups": data.lineups, "managers": list(payload["v2"]["team_order"]), "src": rsrc,
            "team_of": dict(MANAGER_TO_TEAM), "budget": int(budget),
            "adds_left": {m: max(0, int(budget) - len((adds or {}).get(m, []))) for m in managers},
            "ledger": lv, "il_slots": il_slots, "tags": tags,
            # LN1: Last night's top games across the NBA (modules/nba_top_night's file,
            # read softly), and the fallback's inputs: the actuals cache, the NBA teams
            "nba_top": nba_top_night.read(base), "actuals": actuals, "player_info": player_info,
            # HF1: the open flags (this run's returns block, else the latest run row's)
            "returns": returns if returns is not None else open_flags.latest_block(base),
            "overrides_raw": load_injury_overrides(base / "config" / "INJURY_OVERRIDES.json"),
            # ID2: the flags he kept as is in his GM (the drafts record's acknowledgements): off the line
            "flag_acks": open_flags.acks_of(base)}, echo=echo)
    # 4c4: the League tab (modules/hub_v2/league.py): standings, the title-odds
    # chart, power history, awards, the archive; History goes to the side file
    if payload["v2"] is not None:
        payload["v2"], payload["v2_error"] = v2data.league_soft(base, payload, {
            "data": data, "now": now, "ratings": rt.get("result"), "ratings_error": rt.get("error"),
            "live": live, "awards": aw}, echo=echo)
    # TS2: Team > Stats (modules/team_stats via hub_v2/team_stats_parts), every
    # season; soft on its own (v2.tstats.error). After the League tab: its
    # History gets the season records; before the side file takes the parts.
    if payload["v2"] is not None:
        v2data.tstats_soft(base, payload, {"data": data}, echo=echo)
    # BX1: the matchup box score (every matchup of the season so far, every
    # view) and the week picker's earlier weeks; soft on its own (v2.box.error).
    # After annotate (each name's card key); before the side file takes the views.
    if payload["v2"] is not None:
        from .league_clock import league_tz
        v2data.box_soft(base, payload, {"data": data, "week": week, "team_of": dict(MANAGER_TO_TEAM),
                                        "today": today, "tz": league_tz(),
                                        # BX2: the day preview's range source, live line and Players rows
                                        "src": rsrc, "line": line,
                                        "players": payload["v2"].get("players")}, echo=echo)
    # FO1: Teams > Front office (modules/hub_v2/front_office), every team; soft
    # on its own (v2.front.error). Last: it gathers the keys built above (the
    # standings, History's head to head, Market > Advice, Team > Stats).
    if payload["v2"] is not None:
        v2data.front_soft(base, payload, {"data": data, "now": now, "today": today, "week": week,
                                          "wk_dates": wk_dates, "ranges": rsrc}, echo=echo)
    obj = None
    if payload["v2"] is not None:
        obj = v2data.players_file(payload)
        if players_out is not None:
            players_out.update(obj)
    payload["coverage"] = coverage_check(payload, obj, named, echo=echo)          # CV1
    if cards_out is not None:
        cards_out.update(keeper_watch=kw, data=data)
    return payload


def awards_step(base, live, actuals: dict, echo=print, mvp_odds_blob: dict = None) -> dict:
    """The awards on this build's inputs (4c5, modules/awards): every award
    as of the live log's last day, the history lines of every finished week
    not yet on file (`pending`: the nightly appends them when it publishes;
    on the first run that is the backfill, weeks 1..now), and the races'
    display model over the file's lines plus the pending ones. FAILS SOFTLY
    until the switch-over: {"races", "pending", "through", "week",
    "on_file", "error", "seconds"}; on any exception races is None, pending
    [], and AWARDS FAILED is echoed.

    4c6: the MVP odds (modules/mvp_odds) come from output/mvp_odds.json,
    the nightly's file (mvp_odds_blob, when given, replaces it: a preview).
    The pending MVP lines carry them (mvp_odds.attach: only when priced on
    that week's last day). A file that cannot be read is the MVP card's
    note, never the awards' failure."""
    import time as _time
    from . import awards
    from . import mvp_odds as _mo
    t0 = _time.perf_counter()
    out = {"races": None, "pending": [], "through": None, "week": None, "on_file": 0, "error": None,
           "seconds": None}
    try:
        if live is None:
            raise awards.AwardsInputError("the live log could not be built (the keep chances say why)")
        inp = awards.gather(base, live=live, actuals=actuals)
        if not inp["days"]:
            raise awards.AwardsInputError("the live log has no day yet")
        through = inp["days"][-1]
        res = awards.compute(inp, through)
        lines = awards.read_history(base)
        odds_err = None
        try:
            blob = mvp_odds_blob if mvp_odds_blob is not None else _mo.load(base)
        except Exception as e:                       # noqa: BLE001 -- the MVP card says why
            blob, odds_err = None, f"{type(e).__name__}: {e}".splitlines()[0][:300]
        pend = _mo.attach(awards.pending(inp, lines), blob)
        out["par"] = {r["player"]: round(float(r["value"]), 2) for r in res["awards"]["mvp"]["rows"]}   # 5d2
        out.update(races=awards.races(res, lines + pend, inp["cfg"], mvp_odds=blob, mvp_odds_error=odds_err),
                   pending=pend, through=through, week=res["week"], on_file=len(lines),
                   mvp_odds=None if blob is None else blob["through"])
        # HC1 L27 (12-01): an award the run could not compute shows "Not computed on this run." on the
        # hub; its reason and the command to fix it go to the run's record (nightly: the awards block)
        out["not_computed"] = {a["key"]: a["error"] for a in out["races"]["awards"]
                               if str(a.get("error") or "").startswith("Not computed:")}
        for k, why in out["not_computed"].items():
            echo(f"AWARD NOT COMPUTED ({k}): {why}")
        try:                                         # 4c7 C: the manager awards, soft on their own
            from . import manager_awards as _ma
            from .data_loader import MANAGERS as _MS
            out["managers"] = {"view": _ma.view(_ma.compute(inp, res, managers=list(_MS))), "error": None}
        except Exception as e:                       # noqa: BLE001 -- the Awards say why
            out["managers"] = {"view": None, "error": f"{type(e).__name__}: {e}".splitlines()[0][:500]}
            echo(f"MANAGER AWARDS FAILED (the new hub's Awards say why): {out['managers']['error']}")
    except Exception as e:                           # noqa: BLE001 -- the awards fail softly (4c5)
        out.update(races=None, pending=[], error=f"{type(e).__name__}: {e}".splitlines()[0][:500])
        echo(f"AWARDS FAILED (the new hub's Awards say why; the current hub goes on): {out['error']}")
    out["seconds"] = round(_time.perf_counter() - t0, 2)
    return out


def coverage_named(base, payload: dict, *, now, fa_records, fa_av, info, window, season_names, echo=print) -> dict:
    """CV1: coverage.named on this build's inputs, and payload["also_named"]: [{"name", "where", "tags"}], the players
    named that none of the hub's own lists has (hub_cards.annotate gives each a card key). Their chips are the free
    agents' own rule (free_agent_status); a player outside PLAYERLIST has none here (his injury entry's chip comes
    with his Players row). A PLAYERLIST free agent with no tag in the record is left out and named: he can't be shown
    as healthy, and hub_v2.players would refuse the whole build. SOFT: {"error"} and no one added."""
    from . import coverage
    payload["also_named"] = []
    try:
        vocab = coverage.vocabulary(base)
        nm = coverage.named(base, payload, now=now, fa_records=fa_records, season_names=season_names, vocab=vocab)
        for x in coverage.extra(nm):
            tag = fa_av.tags.get(x["name"])
            if tag is None and (info.get(x["name"]) or {}).get("nba_team") is not None:
                nm["errors"].setdefault("free_agents", f"no Yahoo tag for {x['name']}: left out")
                continue
            chips = free_agent_status(fa_av, x["name"], tag, window)["chips"] if tag is not None else []
            payload["also_named"].append(dict(x, tags=chips))
        return dict(nm, vocab=vocab)
    except Exception as e:                           # noqa: BLE001 -- soft: the hub shows its own lists' cards
        payload["also_named"] = []
        why = f"{type(e).__name__}: {e}".splitlines()[0][:300]
        echo(f"COVERAGE LIST FAILED (the hub goes on with its own lists' cards): {why}")
        return {"error": why}


def coverage_check(payload: dict, side, nm: dict, echo=print) -> dict:
    """CV1: coverage.check on the built payload (who is named and lacks a card, a row or stats), or {"error"}. SOFT;
    hub_v2.data.soft_notes puts its lines in the run's record."""
    from . import coverage
    if nm.get("error"):
        return {"error": nm["error"]}
    try:
        rec = coverage.check(payload, side, nm, vocab=nm["vocab"])
    except Exception as e:                           # noqa: BLE001 -- soft
        rec = {"error": f"{type(e).__name__}: {e}".splitlines()[0][:300]}
    for x in coverage.lines(rec):
        echo(f"coverage: {x}")
    return rec


def ratings_fa_step(base, rt: dict, payload: dict, live, actuals: dict, info: dict, proj: dict,
                    echo=print) -> dict:
    """5b: rt["result"]["free_agents"] for the Players tab's free agents
    (hub_v2.players.universe), and rt["line"] rebuilt with them. FAILS
    SOFTLY: rt["fa_error"] says why, the free agents stay unrated and the
    rostered ratings and their line are untouched. rt["fa_seconds"]: the
    cost."""
    import time as _time
    from . import ratings, keeper_history as kh
    from .hub_v2 import players as v2players
    t0 = _time.perf_counter()
    rt["fa_error"] = None
    res = rt["result"]
    try:
        names = [u["name"] for u in v2players.universe(payload) if u["kind"] == "fa"]
        ref = v2players.reference_teams(base)                       # 5c: the fallback team
        team_of = {n: v2players.fa_team(n, info, proj, ref) for n in names}
        ages = kh.load_ages(kh.age_seasons(), base, fetch=ratings._nofetch)
        specs = ratings.free_agent_specs(names, team_of, live[0], live[1], actuals,
                                         res["basis"]["dates_by_team"], res["as_of"], ages)
        res["free_agents"] = ratings.rate_free_agents(res, specs)
        rt["line"] = ratings.history_line(res)
    except Exception as e:                           # noqa: BLE001 -- soft: the free agents say why
        res["free_agents"] = None
        rt["fa_error"] = f"{type(e).__name__}: {e}".splitlines()[0][:500]
        echo(f"FREE-AGENT RATINGS FAILED (free agents show no OVR/POT; the rostered ratings stand): "
             f"{rt['fa_error']}")
    rt["fa_seconds"] = round(_time.perf_counter() - t0, 2)
    return rt


def trade_ideas_step(base, now, data, managers, echo=print) -> dict:
    """V3 (claude/HANDOFF_V3_ADVICE_TRADE_IDEAS_2026-12-11.md s.2b-2c): the night's trade ideas as they stand
    now (modules/trade_ideas: read, then current() on today's coming rosters, pick owners, window and
    deadline -- an idea whose players moved is dropped, every idea goes when its window passed). SOFT: on any
    error the card says "Trade ideas couldn't be made tonight." and the run's echo names why; the hub goes on."""
    from . import trade_ideas as ti
    try:
        cur = ti.current(ti.read(base), **ti.live_now(base, now, data, managers))
    except Exception as e:                           # noqa: BLE001 -- soft: the card's own line
        why = f"{type(e).__name__}: {e}".splitlines()[0][:300]
        echo(f"TRADE IDEAS NOT SHOWN (the card says so; the hub goes on): {why}")
        return {"teams": {}, "error": why, "dropped": [], "as_of": None}
    if cur.get("dropped"):
        echo(f"trade ideas: {len(cur['dropped'])} dropped as stale")
    return cur


def ratings_step(base, live, actuals: dict, echo=print) -> dict:
    """The ratings on this build's inputs (4c1): ratings.for_today with the
    shared live log and the loaded actuals, the weekly change read from
    output/ratings_history.jsonl's line at least 7 days back. FAILS SOFTLY
    until the switch-over: {"result", "error", "seconds", "previous_line",
    "line"}; on any exception result and line are None, error says why, and
    RATINGS FAILED is echoed."""
    import time as _time
    from . import ratings
    t0 = _time.perf_counter()
    out = {"result": None, "error": None, "seconds": None, "previous_line": None, "line": None}
    try:
        cfg = ratings.config()
        lines = ratings.read_history(base)
        # as_of is the live log's last day: read it from the shared inputs
        if live is None:
            raise ratings.RatingsInputError("the live log could not be built (the keep chances say why)")
        as_of = max(r["date"] for r in live[0].log[live[1]])
        prev = ratings.line_from_history(lines, as_of)
        out["previous_line"] = prev
        res0 = ratings.for_today(base, previous=ratings.history_values(prev, "ovr"), live=live,
                                 actuals=actuals, cfg=cfg)
        if res0["as_of"] != as_of:
            raise ratings.RatingsInputError(f"the ratings are as of {res0['as_of']}, the live log's last day "
                                            f"is {as_of}")
        out["result"] = res0
        out["line"] = ratings.history_line(res0)
    except Exception as e:                           # noqa: BLE001 -- the ratings fail softly (4c1)
        out["result"], out["line"] = None, None
        out["error"] = f"{type(e).__name__}: {e}".splitlines()[0][:500]
        echo(f"RATINGS FAILED (the new hub shows no OVR/POT; the current hub goes on): {out['error']}")
    out["seconds"] = round(_time.perf_counter() - t0, 2)
    return out


# =============================================================================
# moves and the newsletter
# =============================================================================

def _ml_mon(day: str) -> str:
    d = date.fromisoformat(str(day)[:10])
    return f"{d:%a} {d:%m-%d}"


def sched_ctx_ranges(fcols: dict, week: int, today, wk: dict) -> list:
    """5d2: the seven ranges (hub_v2.ranges.ranges) from the join week: this
    week before Monday's close, the next week from it; none once no pickup
    can join a roster again."""
    from .hub_v2 import ranges as v2ranges
    J = week if fcols["mode"] == "this" else week + 1
    join_day = today if J == week else (wk[J][0] if J in wk else None)
    return v2ranges.ranges(join_day, J, wk) if (fcols["join"] is not None and join_day is not None) else []


def potw_counts(base) -> Optional[dict]:
    """5d2: {player: Player of the Week wins this season} (config/POTW_HISTORY.json),
    or None when the file can't be read."""
    from .data_loader import CURRENT_SEASON
    p = Path(base) / "config" / "POTW_HISTORY.json"
    try:
        rows = (json.loads(p.read_text(encoding="utf-8")).get("seasons") or {}).get(CURRENT_SEASON) or []
    except (OSError, ValueError):
        return None
    out = {}
    for r in rows:
        out[r["player"]] = out.get(r["player"], 0) + 1
    return out


def sched_ctx(base, *, now, data, week, today, wk_dates, managers, rsrc, fcols, fa_av, top, adds, budget,
              power, pending_note) -> dict:
    """5d2: the ctx of hub_v2.schedule.build (Team > Schedule, Matchups > Next
    week): the range list, the window's words, adds left, the stakes."""
    from .data_loader import MANAGER_TO_TEAM
    from . import title_odds_run as tor
    from .hub_v2 import ranges as v2ranges
    wk = {int(w): list(v) for w, v in wk_dates.items()}
    J = week if fcols["mode"] == "this" else week + 1
    rl = sched_ctx_ranges(fcols, week, today, wk)
    if fcols["mode"] == "this":
        wtext = f"This week's window closes {_clock_text(fcols['closes'])}."
    elif J in wk:
        wtext = f"Claims join in {_ml_mon(wk[J][0].isoformat())}'s window."           # HC1 T10
    else:
        wtext = "No window is left this season."
    # the early look: the stakes through their one reader (drop_inputs.read_stakes;
    # the bootstrap gives None and the card says so), the seeds through load_latest
    from . import drop_inputs
    stakes, _note = drop_inputs.read_stakes(base)
    try:
        latest = tor.load_latest(base)
    except (FileNotFoundError, ValueError):
        latest = None
    return {"ranges": rsrc, "week": week, "today": today, "now": now, "wk_dates": wk, "managers": managers,
            "team_of": dict(MANAGER_TO_TEAM), "data": data, "fcols": fcols, "fa_av": fa_av, "fa_rows": top,
            "adds_left": {m: max(0, int(budget) - len((adds or {}).get(m, []))) for m in managers},
            "budget": int(budget),
            "window_text": wtext, "range_list": rl, "stakes": stakes, "title_latest": latest,
            "records": {r["manager"]: r["record"] for r in power["rows"]}, "pending_note": pending_note}


def next_week_availability(base: Path, now: datetime, data, av: Availability, week: int,
                           tag_row: dict, tags: dict) -> tuple:
    """(Availability for next week's grid tab, its note's opening). Next
    week's rosters as they will stand once the ledger's live entries (pending,
    window open) up to next week's window are applied, window by window in the
    checklist's order (move_ledger.rosters_after: a claimed player joins his
    new team, a dropped one leaves, IL placements and activations apply).
    A fact in both ledger modes, not a price. A joining player's tag is his
    free-agent tag, kept by the rostered rule (tag_records.kept_for_hub)."""
    from . import move_ledger as ml, tag_records
    try:
        world = ml.World.from_base(base, now, data=data)
        after = ml.rosters_after(world, ml.read_rows(base), ml.read_states(base), week + 1)
    except ml.LedgerError as e:
        raise HubInputError(f"next week's grid with the pending moves: {e}") from None
    if not after["lines"]:
        note = "As rosters stand today: no pending group-chat moves."
        if after["notes"]:
            note += " Pending parts that cannot apply: " + "; ".join(after["notes"]) + "."
        return av, note
    now_names = {n for v in av.rosters.values() for n in v}
    joiners = sorted({n for v in after["rosters"].values() for n in v} - now_names)
    tag_now = dict(tags)
    if joiners:
        tag_now.update({n: t for n, t in free_agent_tags(tag_row, joiners).items()
                        if tag_records.kept_for_hub(t)})
    note = ("As rosters stand with pending moves: the group-chat moves in the ledger applied at their "
            "Monday windows, in the checklist's order (" + "; ".join(after["lines"]) + ").")
    if after["notes"]:
        note += " Pending parts that cannot apply: " + "; ".join(after["notes"]) + "."
    return av.with_rosters(after["rosters"], after["il"], tag_now,
                           joiner_decided=free_agent_decided(tag_row, joiners) if joiners else None), note


def newsletter_block(index: dict, schedule: dict) -> dict:
    issues = sorted(index.get("issues", []), key=lambda i: int(i["week"]), reverse=True)
    weeks = {int(w["week"]): w for w in schedule.get("weeks", [])}

    def label(i):
        w = weeks.get(int(i["week"]))
        if w is None:
            raise HubInputError(f"archived issue week {i['week']} is in no fantasy week")
        a = date.fromisoformat(str(w["start_date"])[:10])
        b = date.fromisoformat(str(w["end_date"])[:10])
        tail = f"{b.day}" if b.month == a.month else f"{b.strftime('%b')} {b.day}"
        return f"Week {i['week']} \u00b7 {a.strftime('%b')} {a.day}\u2013{tail}"

    out = [{"week": str(i["week"]), "label": label(i), "file": i["enc"], "size": i["enc_size_text"]}
           for i in issues]
    return {"current": out[0] if out else None, "archive": out[1:],
            "empty": "No issue archived yet.",
            "note": "Past issues. An issue loads when you tap it."}


def header_line_text(base, week: int, line_at: datetime) -> str:
    """The header's line string. "Line priced <the live line's time>", or,
    once this week's closing line is on file AND is the latest pricing (the
    live line was priced before the window closed: the evening between the
    closing run and the 12:05 AM nightly), "Closing line priced <the close>"
    (H52 s.7, Nick: yes). From the next pricing on, the live line's time again:
    the matchup cards then show that line, not the close."""
    cp = Path(base) / "output" / f"closing_line_week{week}.json"
    if cp.is_file():
        cl = json.loads(cp.read_text(encoding="utf-8"))
        close = datetime.fromisoformat(cl["closing"]["window_close"])
        if line_at < close:
            return f"Closing line priced {_clock_text(close)}"
    return f"Line priced {_clock_text(line_at)}"


def players_path_for(state_path) -> Path:
    """Where a payload file's Players file lives: output/hub_state.json ->
    output/hub_players.json; any other (a scratch --out) -> <stem>_players.json
    beside it."""
    p = Path(state_path)
    return p.with_name("hub_players.json" if p.stem == "hub_state" else f"{p.stem}_players.json")


def write(base_path, payload: dict) -> Path:
    from .data_loader import atomic_write_json
    p = Path(base_path) / PAYLOAD_RELPATH
    atomic_write_json(p, payload, indent=1)
    return p


def write_players(base_path, players: dict) -> Path:
    """output/hub_players.json: build's players_out (4c2), beside the payload."""
    from .data_loader import atomic_write_json
    p = players_path_for(Path(base_path) / PAYLOAD_RELPATH)
    atomic_write_json(p, players, indent=None)
    return p


def load_players(state_path) -> Optional[dict]:
    """The Players file beside a payload file, or None when there is none."""
    q = players_path_for(state_path)
    if not q.is_file():
        return None
    return json.loads(q.read_text(encoding="utf-8"))


def load(base_path=".") -> dict:
    p = Path(base_path) / PAYLOAD_RELPATH
    if not p.is_file():
        raise HubInputError(f"{PAYLOAD_RELPATH} is missing: run python scripts/build_hub_state.py")
    payload = json.loads(p.read_text(encoding="utf-8"))
    if payload.get("schema") != SCHEMA:
        raise HubInputError(f"{PAYLOAD_RELPATH} is schema {payload.get('schema')}, not {SCHEMA}")
    return payload
