"""
hub_v2/league.py -- the League tab's strings (4c4; claude/HANDOFF_4C4_LEAGUE_
2026-11-19.md): Standings . History . Awards . Archive.

ENGINE SIDE. Every number the League tab shows is a string made here; floats
ride along only to place a chart point (the title-odds lines). The view joins
(a manager to his team mark, a card key to its route) and scales the chart;
the page prints.

    gather(base, ...) -> inputs        reads the files (the real run)
    build(inputs) -> (league, history) pure: the same inputs give the same strings

league (payload v2.league, the first load):
  standings  the regular season, weeks 1-15, in data_loader.standings_order
             (the one ranking rule): W-L-T (a tied week is a T), PF, the
             streak (LEAGUE_RULES "Streaks": every week counts, a T ends a
             streak), the title odds and their change since the run before
             (the power rows' own strings); a tie the rules broke is marked
             and said in the note
  chart      the regular-season title odds by run (output/title_odds_history.
             jsonl, every row with title_odds, in as_of order; before the
             history began, the published weekly reports, as the current
             hub's chart has them). Event markers where the engine knows the
             cause: a week's results (the first run after the week ended), a
             closing line (a "closing" run), a trade (TRADES.json, the first
             run after it). No text on the chart: each marker's words are its
             tooltip {h, b, f}
  races      HL1 (12-17): the same chart for the other two races, {"playoff",
             "cup"}: the chance of the Playoff Championship and of the Cup by
             run, from the same history rows (its playoff_odds / cup_odds).
             Only what a run recorded is drawn: the weekly reports before the
             history carry title odds alone, so these lines begin with the
             first run that kept them (and the readout says when)
  power      the published power rankings at each week's end (output/
             stats_report_weekN.json), newest first, with the change in rank
  awards     4c5: the awards races (modules/awards: the hub build's awards
             step, every string made there) and Player of the Week history
             (config/POTW_HISTORY.json), newest first; a week whose points
             were not recorded (2025-26 weeks 1-13) gets them from the league
             log: his started games that week (potw_from_log). The whole
             segment is lazy (its own encrypted part, publish.league_files)
  money      MV1: League > Money (modules/hub_v2/money_view.py), from the latest
             title-odds run's ledger; soft ({"error"}), its own encrypted part
  archive    every archived issue, newest first (payload newsletter): the week,
             the dates, the headline when an issue has one (from 4d)

history (its own lazy files, 4c4 s.2; v2.league_history in the side file):
  champions, alltime, h2h, records, draft, trades -- see each builder.
  R3 (12-16): draft and trades carry the grades in data/historical/
  GRADES.json (modules/grades, built at the season reset; nothing is graded
  here): stored_grades() reads it softly and graded() joins it.

RAISE RATHER THAN DEFAULT: a missing input raises LeagueError naming it.
"""

from __future__ import annotations

import json
from datetime import date, datetime, time as _time, timedelta
from pathlib import Path
from typing import Dict, List, Optional

from .. import record_book as RB
from .text import share1, pct_move1, num1, signed1, day_text, md_text, stamp, span_text, hub_words, win_pct1, chance1 # R4: the hub's formats

MINUS = "\u2212"
DASH = "\u2014"
NDASH = "\u2013"
DOT = " \u00b7 "
UP, DOWN = "\u25b2", "\u25bc"
CHIPS = [("champions", "Champions"), ("alltime", "All-time"), ("h2h", "Head to head"), ("records", "Records"),
         ("draft", "Draft"), ("trades", "Trades")]
SEGS = [("standings", "Standings"), ("money", "Money"), ("history", "History"), ("awards", "Awards"),
        ("archive", "Archive")]
TOP_SWINGS = 2
# HL1: the odds chart's races: (key, the toggle's label, the words the tap text names it by). The history
# row's field is hub_state.ODDS_KEY[key]. LEAGUE_RULES: the bracket's winner and the Cup's are always named
# as such, so never a bare "champion"
RACES = (("title", "Title", "Title odds"), ("playoff", "Playoffs", "Playoff Champion odds"),
         ("cup", "Cup", "Cup Champion odds"))
RACE_WORDS = {k: words for k, _tab, words in RACES}
EVENT_MOVE = 0.05          # percentage points: a cause that moved no line gets no marker (as hub_v2.data's)


class LeagueError(RuntimeError):
    pass


# =============================================================================
# formatting
# =============================================================================

def _int(x) -> str:
    """A measured number (points, a margin): DEC1's one decimal (text.num1). The name is history."""
    return num1(x)


def _d1(x) -> str:
    return num1(x)


def _signed1(x) -> str:
    return signed1(x)


def _slug(name: str) -> str:
    from ..headshots import player_slug
    return player_slug(name)


def _place(n: int) -> str:
    """A team's rank, in words (rule A.8): "1st"."""
    from .team_stats_parts import ORD
    return ORD.get(int(n), f"{int(n)}th")


def _place_tone(n: int, of: int) -> str:
    """The one rank badge's colour rule (team_stats_parts._tone): green 1st, red last."""
    from .team_stats_parts import _tone
    return _tone(_place(n), of)


def _rec(w: int, l: int, t: int = 0) -> str:
    return f"{w}-{l}" + (f"-{t}" if t else "")


# =============================================================================
# gather: the files (the real run)
# =============================================================================

def _json(p: Path):
    if not p.is_file():
        raise LeagueError(f"{p.as_posix()} is missing")
    return json.loads(p.read_text(encoding="utf-8"))


def _drafts(base) -> list:
    """Past drafts with H56's rule applied (modules/draft_history): a punted
    season's picks carry no pick number or round; 2018-19 is dropped."""
    from .. import draft_history
    try:
        return draft_history.read(base)
    except FileNotFoundError as e:
        raise LeagueError(str(e)) from None


def stored_grades(base, season: str, all_drafts: list, echo=print) -> dict:
    """R3: the two grade inputs, each soft on its own. {"grades": GRADES.json's
    object or None, "grades_error": None or why it couldn't be read,
    "projection": this season's grades.Projection or None}. A missing file is
    a log line (History shows no grades); a malformed one, or one whose picks
    are not all_drafts' (check_picks), is an error the page states."""
    from .. import grades as G
    out = {"grades": None, "grades_error": None, "projection": None}
    try:
        out["grades"] = G.load(base)
        if out["grades"] is None:
            echo(f"HISTORY GRADES: no {G.FILE.as_posix()}, so History shows none (python scripts/build_grades.py)")
        else:
            check_picks(out["grades"], all_drafts)
    except Exception as e:                       # noqa: BLE001 -- the page says they couldn't load
        out["grades"] = None
        out["grades_error"] = f"{type(e).__name__}: {e}".splitlines()[0][:300]
        echo(f"HISTORY GRADES FAILED (the hub goes on without them): {out['grades_error']}")
    try:
        out["projection"] = G.projection_for(season, base)
    except Exception as e:                       # noqa: BLE001 -- the column is a dash
        echo(f"VS PROJECTION FAILED (the draft goes on without it): {type(e).__name__}: {e}".splitlines()[0][:300])
    return out


def check_picks(obj: dict, all_drafts: list) -> None:
    """Every live pick of a graded draft is graded, under its own player and
    manager, and no other: else LeagueError (a stale file)."""
    stored = {(p["season"], int(p["pick_number"])): (p["player"], p["manager"]) for p in obj["picks"]}
    live = {(r["season"], int(r["pick_number"])): (r["player_name"], r["manager"]) for r in all_drafts
            if r["season"] in obj["drafts"] and not r.get("is_keeper")}
    wrong = sorted(k for k in set(stored) | set(live) if stored.get(k) != live.get(k))
    if wrong:
        raise LeagueError(f"GRADES.json and all_drafts.json differ on {len(wrong)} pick(s), first {wrong[0]}: "
                          "run python scripts/build_grades.py")


def _odds_view(base, data, managers: list, power: dict) -> dict:
    """R4: the odds and their change as every screen prints them (data.power_odds)."""
    from .data import power_odds
    return power_odds(base, data, managers, power)


def gather(base, *, data, power: dict, managers: list, teams: dict, newsletter: dict, now: datetime,
           ratings: Optional[dict] = None, ratings_error: Optional[str] = None, live=None,
           awards: Optional[dict] = None) -> dict:
    """Every input build() reads, from the files and the run's own objects.
    teams: v2.teams ({manager: {slot, mono, team}}); ratings: ratings.for_today's
    result (draft "now"); live: the run's shared keeper_history live inputs
    (this season's opening-day OVR, Player of the Week's missing points);
    awards: the hub build's awards step record (hub_state.awards_step)."""
    from .. import title_odds_history as toh, draft_ovr, title_odds_run as tor
    from ..data_loader import stage_weeks
    from ..data_loader import (CURRENT_SEASON, SEASON_STRUCTURE, regular_season_weeks_for,
                               keeper_rules_for, _LEAGUE_CONFIG)
    from ..hub_archive import load_index
    import pandas as pd
    base = Path(base)
    hist = base / "data" / "historical"
    reports = {}
    for p in sorted((base / "output").glob("stats_report_week*.json")):
        try:
            wk = int(p.stem.replace("stats_report_week", ""))
        except ValueError:
            continue
        reports[wk] = json.loads(p.read_text(encoding="utf-8"))
    lh = pd.read_excel(base / "data" / "LEAGUEHISTORY.xlsx")
    lh_rows = [{k: (None if (isinstance(v, float) and v != v) else v) for k, v in r.items()}
               for r in lh.to_dict("records")]
    drafts = _drafts(base)
    trades_cfg = _json(base / "config" / "TRADES.json")
    if not isinstance(trades_cfg.get("trades"), list):
        raise LeagueError("config/TRADES.json has no trades list")
    potw = _json(base / "config" / "POTW_HISTORY.json")
    cur_draft = _json(base / "config" / "DRAFT_PICKS_CURRENT.json")
    idx = load_index(base)
    plain = {i["enc"]: i["plain"] for i in idx.get("issues", [])}
    heads = {i["enc"]: (i.get("headline") or "") for i in idx.get("issues", [])}
    # this season's opening-day OVR (draft "then"), computed live; past seasons from the cache
    live_then, live_error = None, None
    if live is not None:
        try:
            from ..ratings import team_dates, schedule_last_day
            from ..data_loader import load_nba_schedule, _schedule_path
            sched = load_nba_schedule(_schedule_path(base), today=now.date())
            if ratings is None or not (ratings.get("basis") or {}).get("history"):
                raise draft_ovr.DraftOvrError("the ratings failed on this run, so the NBA history is not loaded")
            live_then = draft_ovr.live_then(live, team_dates(sched), schedule_last_day(base),
                                            history=ratings["basis"]["history"])
        except Exception as e:                       # noqa: BLE001 -- the column says why
            live_error = f"{type(e).__name__}: {e}".splitlines()[0][:300]
    else:
        live_error = "the live log could not be built"
    now_ovr = None
    if ratings is not None:
        now_ovr = {n: p["ovr"] for n, p in ratings["players"].items()}
        # 5c: free agents are rated since 5b (the Players tab's); the draft's
        # "Now" showed them as "free agents have no OVR" (the text audit)
        for n, p in (ratings.get("free_agents") or {}).items():
            now_ovr.setdefault(n, p["ovr"])
    # 4c5 (4c4 decision 9): a week the latest title-odds run banked whole from
    # the logs counts here exactly as Home's record column counts it
    try:
        latest = tor.load_latest(base)
        banked = tor.banked_results(latest, data.schedule.get("weeks") or [])
    except (FileNotFoundError, ValueError) as e:
        raise LeagueError(f"the latest title-odds run cannot be read: {e}") from None
    seasons = sorted({r["season"] for r in _json(hist / "all_matchups.json")} | {CURRENT_SEASON})
    cup_weeks = {}
    for s in seasons:
        span = stage_weeks(s, "cup")
        cup_weeks[s] = list(range(span[0], span[1] + 1)) if span else []
    potw_seasons = potw.get("seasons") or {}
    out = {
        "managers": list(managers), "teams": {m: dict(teams[m]) for m in managers},
        "season": CURRENT_SEASON, "now": now, "reg_weeks": int(regular_season_weeks_for(CURRENT_SEASON)),
        "weeks": data.schedule.get("weeks") or [], "weekly_scores": data.records.get("weekly_scores") or {},
        "records_week": data.records.get("last_updated_week"),
        "power": power, "odds": _odds_view(base, data, managers, power),
        "history_rows": toh.read(base), "reports": reports,
        "season_structure": SEASON_STRUCTURE, "pre_data_era": _LEAGUE_CONFIG.get("pre_data_era") or {},
        "base": base,
        "cup_winners": (keeper_rules_for() or {}).get("cup_winners") if callable(keeper_rules_for) else {},
        "leaguehistory": lh_rows,
        "all_standings": _json(hist / "all_standings.json"), "all_matchups": _json(hist / "all_matchups.json"),
        "all_drafts": drafts, "all_trades": _json(hist / "all_trades.json"),
        "all_teams": _json(hist / "all_teams.json"),
        "season_teams": (data.records.get("team_name_history") or {}).get(CURRENT_SEASON) or {},
        "trades_now": trades_cfg["trades"], "potw": potw_seasons,
        "potw_fill": potw_from_log(potw_seasons, live[0].log if live is not None else {}),
        "banked": banked, "cup_weeks": cup_weeks,
        "latest": latest,                        # MV1: League > Money reads the run's ledger
        "awards_rec": awards,
        **_awards_past_input(base),
        **stored_grades(base, CURRENT_SEASON, drafts),   # R3: History's grades and the draft's Vs projection
        "records_alltime": data.records.get("all_time") or {},
        "draft_current": cur_draft, "draft_ovr": draft_ovr.load(base),
        "live_then": live_then, "live_error": live_error, "now_ovr": now_ovr, "ratings_error": ratings_error,
        "newsletter": newsletter, "issue_plain": plain, "issue_heads": heads,
    }
    return with_record_book(out, record_book_inputs(base, data, out))


# =============================================================================
# the season's results (RECORDS' weekly scores + SCHEDULE's pairings)
# =============================================================================

def week_results(inp: dict) -> Dict[int, list]:
    """{week: [(a, b, score_a, score_b, outcome "a"|"b"|"tie")]} for every week
    in RECORDS' weekly scores where both sides have a score and they are not
    both 0 (LEAGUE_RULES: 0-0 is not played)."""
    from ..data_loader import week_outcome
    scores: Dict[int, dict] = {}
    for m, entries in (inp["weekly_scores"] or {}).items():
        for e in entries if isinstance(entries, list) else []:
            if e.get("week") is not None:
                scores.setdefault(int(e["week"]), {})[m] = float(e["score"])
    # 4c5: a week banked whole overnight, not yet recorded by the weekly build
    # (title_odds_run.banked_results: the rule Home's record column counts by)
    for w, sc in (inp.get("banked") or {}).items():
        if int(w) not in scores:
            scores[int(w)] = {m: float(v) for m, v in sc.items()}
    out = {}
    pairs = {int(w["week"]): w.get("matchups") or [] for w in inp["weeks"]}
    for w in sorted(scores):
        rows = []
        for mu in pairs.get(w, []):
            a, b = mu["manager_a"], mu["manager_b"]
            sa, sb = scores[w].get(a), scores[w].get(b)
            if sa is None or sb is None or (sa == 0 and sb == 0):
                continue
            rows.append((a, b, sa, sb, week_outcome(sa, sb)))
        if rows:
            out[w] = rows
    return out


def streaks(results: Dict[int, list], managers: list) -> Dict[str, str]:
    """"W3", "L2", "T1" or DASH: the current run of one outcome, over every
    week of the season (postseason included); a T ends a streak (Nick, 10-30)."""
    seq = {m: [] for m in managers}
    for w in sorted(results):
        for a, b, _sa, _sb, o in results[w]:
            ra, rb = ("W", "L") if o == "a" else (("L", "W") if o == "b" else ("T", "T"))
            seq.setdefault(a, []).append(ra)
            seq.setdefault(b, []).append(rb)
    out = {}
    for m in managers:
        s = seq.get(m) or []
        if not s:
            out[m] = DASH
            continue
        k = 1
        while k < len(s) and s[-1 - k] == s[-1]:
            k += 1
        out[m] = f"{s[-1]}{k}"
    return out


# =============================================================================
# Standings
# =============================================================================

def standings(inp: dict, results: dict) -> dict:
    from ..data_loader import results_from, standings_order, Record
    managers, reg = inp["managers"], inp["reg_weeks"]
    scores = {}
    for w, rows in results.items():
        for a, b, sa, sb, _o in rows:
            scores.setdefault(w, {})[a] = sa
            scores.setdefault(w, {})[b] = sb
    pairs = {int(w["week"]): w.get("matchups") or [] for w in inp["weeks"]}
    records, h2h, points = results_from({w: s for w, s in scores.items() if w <= reg}, pairs, reg)
    order = standings_order(records, h2h, points, managers)
    # PF as Home shows it: the weeks the weekly build has recorded (a week
    # banked overnight counts in the record at once, in PF after the build)
    banked = sorted(int(w) for w in (inp.get("banked") or {}) if int(w) <= reg
                    and not any(int(e.get("week", -1)) == int(w) for es in (inp["weekly_scores"] or {}).values()
                                for e in (es if isinstance(es, list) else [])))
    pf = results_from({w: s for w, s in scores.items() if w <= reg and w not in banked}, pairs, reg)[2]
    # the ties the rules had to break: their groups and how
    rec = {m: records.get(m, Record()) for m in managers}
    groups: dict = {}
    for m in managers:
        groups.setdefault(rec[m].win_pct, []).append(m)
    tied, notes = set(), []
    if any(r.games for r in rec.values()):
        for pct, ms in groups.items():
            if len(ms) < 2:
                continue
            tied |= set(ms)
            ms_o = [m for m in order if m in ms]
            within = {m: sum((h2h.get(m, {}).get(o, Record()).standing for o in ms if o != m), 0) for m in ms}
            if len({within[m] for m in ms}) == len(ms):
                how = "head-to-head"
            else:
                how = "total points (head-to-head could not separate them)"
            notes.append(f"{', '.join(ms_o[:-1])} and {ms_o[-1]} are level at {rec[ms_o[0]]}: "
                         f"ordered on {how}.")
    power = {r["manager"]: r for r in inp["power"]["rows"]}
    od = inp["odds"]
    st = streaks(results, managers)
    done = sorted(w for w in results if w <= reg)
    through = done[-1] if done else 0
    rows = []
    for i, m in enumerate(order, 1):
        pr = power.get(m)
        if pr is None:
            raise LeagueError(f"the power rows have no {m}")
        rows.append({"rank": str(i), "place": _place(i), "tone": _place_tone(i, len(order)), "m": m, "record": str(rec[m]), "pf": _int(pf.get(m, 0.0)),
                     "streak": st[m], "odds": od[m]["odds"], "delta": od[m]["delta"], "dir": od[m]["dir"],
                     "tie": m in tied})
    note = (f"Through Week {through}." if through else "No week recorded yet.")
    # HC1 L1: the order and streak rules are the title_odds InfoTip's; L6: the banked week, short
    if banked:
        note += f" Week {', '.join(str(w) for w in banked)} is in the record; its points join PF on Monday."
    # one source (4c4 decision 9): Standings and Home never disagree
    shown = {r["manager"]: r["record"] for r in inp["power"]["rows"]}
    off = [m for m in managers if shown.get(m) != str(rec[m])]
    if off:
        raise LeagueError("Standings and Home disagree on " + ", ".join(f"{m} ({rec[m]} vs {shown.get(m)})"
                                                                     for m in off))
    return {"title": "Regular season", "meta": f"weeks 1{NDASH}{reg}", "odds_label": inp["power"]["label"],
            "rows": rows, "note": note, "ties": notes}


# =============================================================================
# the title-odds chart
# =============================================================================

def _aware(s: str, tz) -> datetime:
    dt = datetime.fromisoformat(s)
    return dt if dt.tzinfo else dt.replace(tzinfo=tz)


def chart(inp: dict, results: dict, tz, race: str = "title") -> dict:
    """Every run's odds in one race (RACES; "title": the regular season's), in
    time order, x the moment's place between the season's first day and now
    (0..1); the event markers with their tooltips; the week ticks. The tap text
    names the race."""
    from ..hub_state import ODDS_KEY
    key, words = ODDS_KEY[race], RACE_WORDS[race]
    managers = inp["managers"]
    weeks = sorted(inp["weeks"], key=lambda w: int(w["week"]))
    if not weeks:
        raise LeagueError("config/SCHEDULE.json has no weeks")
    start = datetime.combine(date.fromisoformat(str(weeks[0]["start_date"])[:10]), _time(0), tzinfo=tz)
    rows = sorted((r for r in inp["history_rows"] if r.get(key)), key=lambda r: _aware(r["as_of"], tz))
    pts = []
    first_hist = _aware(rows[0]["as_of"], tz) if rows else None
    starts = {int(w["week"]): date.fromisoformat(str(w["start_date"])[:10]) for w in weeks}
    for wk in sorted(inp["reports"]) if race == "title" else ():      # a weekly report holds title odds alone
        rep = inp["reports"][wk]
        meta = rep.get("metadata") or {}
        if meta.get("run_mode") != "publish":
            raise LeagueError(f"stats_report_week{wk}.json is not a published report")
        day = starts.get(wk + 1)
        if day is None:
            raise LeagueError(f"stats_report_week{wk}.json: week {wk + 1} is not in config/SCHEDULE.json")
        at = datetime.combine(day, _time(0), tzinfo=tz)
        if first_hist is not None and at >= datetime.combine(first_hist.date(), _time(0), tzinfo=tz):
            continue                                        # the history covers it
        vals = {p["manager"]: float(p["title_odds"]) for p in rep.get("power_rankings") or []}
        if set(vals) != set(managers):
            raise LeagueError(f"stats_report_week{wk}.json's power rankings lack title odds for every manager")
        pts.append({"at": at, "vals": vals, "src": f"the published Week {wk} report", "kind": "report",
                    "week": wk})
    for r in rows:
        vals = {m: float(v) for m, v in r[key].items()}
        if set(vals) != set(managers):
            raise LeagueError(f"title-odds run {r['run_id']} has {key} odds for {sorted(vals)}, not {sorted(managers)}")
        pts.append({"at": _aware(r["as_of"], tz), "vals": vals, "src": f"{r.get('kind') or 'run'} run",
                    "kind": r.get("kind") or "run", "week": r.get("week")})
    pts.sort(key=lambda p: p["at"])
    now = inp["now"]
    end = max([now] + [p["at"] for p in pts])
    span = (end - start).total_seconds() or 1.0
    out = []
    for p in pts:
        x = min(max((p["at"] - start).total_seconds() / span, 0.0), 1.0)
        when = stamp(p["at"])
        order = sorted(managers, key=lambda m: (-p["vals"][m], m))
        out.append({"x": x, "vals": {m: p["vals"][m] for m in managers},
                    "texts": {m: chance1(p["vals"][m]) for m in managers},
                    "head": f"{when}{DOT}{p['src']}",
                    "body": f"{words}: " + ", ".join(f"{m} {chance1(p['vals'][m])}" for m in order)})
    # --- events
    events = []

    def mark(i: int, b: str):
        if i <= 0 or i >= len(pts):
            return
        prev, cur = pts[i - 1]["vals"], pts[i]["vals"]
        sw = {m: cur[m] - prev[m] for m in managers}
        top = sorted(managers, key=lambda m: (-abs(sw[m]), m))
        m0 = top[0]
        if abs(sw[m0]) < EVENT_MOVE:
            return
        f = DOT.join(f"{m} {t}" for m, t in ((m, pct_move1(sw[m])[0]) for m in top[:TOP_SWINGS]) if t)
        if any(e["i"] == i for e in events):              # one marker per run: the causes join
            e = next(e for e in events if e["i"] == i)
            e["tip"]["b"] += "; " + b
            return
        events.append({"i": i, "m": m0, "dir": "up" if sw[m0] > 0 else "down",
                       "tip": {"h": stamp(pts[i]["at"]), "b": b, "f": f}})
    reg_end = {int(w["week"]): datetime.combine(date.fromisoformat(str(w["end_date"])[:10]) + timedelta(days=1),
                                                _time(0), tzinfo=tz) for w in weeks}
    for w in sorted(results):
        ended = reg_end.get(w)
        if ended is None:
            continue
        i = next((k for k, p in enumerate(pts) if p["at"] >= ended), None)
        if i is None:
            continue
        won = []
        for a, b, sa, sb, o in results[w]:
            won.append(f"{a} beat {b}" if o == "a" else f"{b} beat {a}" if o == "b" else f"{a} and {b} tied")
        mark(i, f"Week {w} final: " + ", ".join(won))
    for i, p in enumerate(pts):
        if p["kind"] == "closing":
            mark(i, f"Week {p['week']} closing line priced")
    for t in inp["trades_now"]:
        when = _trade_moment(t, inp["season"], tz)
        if when is None:
            continue
        i = next((k for k, p in enumerate(pts) if p["at"] >= when), None)
        if i is not None:
            mark(i, f"Trade: {t['trader_manager']} {chr(8644)} {t['tradee_manager']}")
    events.sort(key=lambda e: e["i"])
    # 12-02 (Nick: "get rid of the little circles in this chart too"): no
    # markers on the chart; each cause joins its run's tap text instead, so
    # tapping that point still says what moved the odds (and by how much)
    for e in events:
        pt = out[e["i"]]
        pt["head"] += f"{DOT}{e['tip']['b']}"
        pt["body"] += f" ({e['tip']['f']})"
    causes = events
    events = []
    # --- ticks: each week's first day
    ticks = []
    for w in weeks:
        d = datetime.combine(date.fromisoformat(str(w["start_date"])[:10]), _time(0), tzinfo=tz)
        if d > end:
            break
        ticks.append({"x": (d - start).total_seconds() / span, "w": int(w["week"])})
    last = out[-1] if out else None
    aria = (f"{words} by run, every manager on one 0-100% scale"
            + (": now " + last["body"].split(": ", 1)[1] if last else ": no run yet")
            + (", each run's tap text naming a week's result, a closing line or a trade that moved them"
               if causes else "")
            + ".")
    yticks = [{"v": float(v), "t": share1(v)} for v in (0, 25, 50, 75, 100)]           # DEC1
    return {"points": out, "events": events, "ticks": ticks, "yticks": yticks, "aria": aria,
            "note": "",                                  # HC1 L3: the markers are in the title_odds InfoTip
            # HL1: a race the history holds only from some run on says so where a tap's text goes
            "begins": (f"{words} are kept from {day_text(pts[0]['at'])} on." if out and race != "title" else ""),
            "empty": "" if out else ("No title-odds run yet." if race == "title" else f"No run with {words} yet.")}


def _trade_moment(t: dict, season: str, tz) -> Optional[datetime]:
    from ..keeper_history import trade_dates
    if str(t.get("season")) != season:
        return None
    if t.get("timestamp"):
        return datetime.fromtimestamp(int(t["timestamp"]), tz)
    first, _last = trade_dates(t.get("date"), season)
    return datetime.combine(date.fromisoformat(first) + timedelta(days=1), _time(0), tzinfo=tz)


# =============================================================================
# power rankings by week
# =============================================================================

def power_history(inp: dict) -> dict:
    weeks = []
    prev = None
    for wk in sorted(inp["reports"]):
        rep = inp["reports"][wk]
        pr = rep.get("power_rankings") or []
        if not pr:
            raise LeagueError(f"stats_report_week{wk}.json has no power rankings")
        rank = {p["manager"]: int(p["rank"]) for p in pr}
        rows = []
        for p in sorted(pr, key=lambda x: int(x["rank"])):
            m = p["manager"]
            if prev is None or m not in prev:
                move, d = DASH, "none"
            else:
                k = prev[m] - rank[m]
                move, d = ((f"{UP} {k}", "up") if k > 0 else (f"{DOWN} {-k}", "down") if k < 0 else (NDASH, "flat"))
            rows.append({"rank": str(rank[m]), "m": m, "record": str(p["record"]),
                         # C3: from the final regular-season week a report's odds are the playoffs'
                         "odds": DASH if rep.get("is_playoff_week") else chance1(p["title_odds"]),
                         "move": move, "dir": d})
        d0 = (rep.get("metadata") or {}).get("date_range") or {}
        # R4: the dates alone (the label beside them says the week)
        sub = (span_text(date.fromisoformat(str(d0["start"])[:10]), date.fromisoformat(str(d0["end"])[:10]))
               if d0.get("start") else "")
        weeks.append({"week": str(wk), "label": f"Week {wk}", "sub": sub, "rows": rows})
        prev = rank
    weeks.reverse()
    return {"weeks": weeks, "note": "Each week's published power rankings.",     # HC1 L4
            "empty": "" if weeks else "No week published yet.",
            "pending": power_pending(inp)}


def power_pending(inp: dict) -> str:
    """5f item 6: one muted line when a FINISHED week has no published report
    yet (power_history reads each published stats_report_weekN.json, and the
    weekly build publishes it): "Week 5 appears when its report is
    published." "" when every finished week is published. Finished: the
    week's last day is before today (the league clock)."""
    from ..league_clock import league_tz
    now = inp.get("now")
    if now is None:
        return ""
    today = (now.astimezone(league_tz()) if now.tzinfo else now).date()
    done = sorted(int(w["week"]) for w in inp.get("weeks") or []
                  if date.fromisoformat(str(w["end_date"])[:10]) < today)
    have = {int(w) for w in inp.get("reports") or {}}
    last = max(have) if have else 0
    missing = [w for w in done if w > last and w not in have]
    if not missing:
        return ""
    if len(missing) == 1:
        return f"Week {missing[0]} appears when its report is published."
    return f"Weeks {missing[0]}{NDASH}{missing[-1]} appear when their reports are published."


# =============================================================================
# Awards: the races (modules/awards, 4c5) and Player of the Week
# =============================================================================

def potw_from_log(potw: dict, log: dict) -> dict:
    """{(season, week): {"total_fp", "games", "fppg"}} for each Player of the
    Week entry without recorded points (2025-26 weeks 1-13, 4c4 decision 14):
    the credited player's STARTED games that week for the credited manager
    (in the starting lineup, and played: keeper_history.appeared) -- the
    newsletter's own measure (report_builder.build_player_of_week: total FP
    over games started). Checked 4c5 against 2025-26 weeks 14-23, where both
    exist: 10 of 10 equal. A winner not found in the log stays unrecorded."""
    from ..data_loader import PlayerIndex
    from ..keeper_history import appeared
    out = {}
    for s, entries in (potw or {}).items():
        rows = (log or {}).get(s) or []
        if not rows:
            continue
        idx = PlayerIndex({r["player_name"]: r["player_name"] for r in rows})
        for e in entries:
            if all(e.get(k) is not None for k in ("total_fp", "games", "fppg")):
                continue
            n = idx.canonical(e["player"])
            mine = [r for r in rows if n is not None and int(r["week"]) == int(e["week"]) and r["player_name"] == n
                    and r["manager"] == e["manager"] and r["started"] and appeared(r)]
            if mine:
                tot = sum(float(r["fantasy_points"]) for r in mine)
                out[(s, int(e["week"]))] = {"total_fp": round(tot, 2), "games": len(mine),
                                            "fppg": round(tot / len(mine), 2)}
    return out


def _awards_past_input(base) -> dict:
    """4c6: data/historical/AWARDS_PAST.json (public history, modules/
    awards_past), or why it cannot be shown. Never fails the League."""
    from .. import awards_past
    try:
        blob = awards_past.load(base)
        return {"awards_past": blob, "awards_past_error": None if blob is not None else
                "Past seasons' awards are not built yet (python scripts\\build_awards_past.py)."}
    except Exception as e:                           # noqa: BLE001 -- the Awards and Records say why
        return {"awards_past": None,
                "awards_past_error": f"Past seasons' awards cannot be read: {type(e).__name__}: {e}"[:300]}


PAST_UNITS = {"mvp": "PAR", "trade": "PAR gap", "improved": "FPPG", "pickup": "PAR", "roy": "PAR",
              "bust": "pts short"}
PAST_TILES = {"mvp": "Best MVP season", "trade": "Most lopsided trade", "improved": "Most improved season",
              "pickup": "Best pickup", "roy": "Best rookie season", "bust": "Biggest bust",
              "lineup": "Most seats filled", "draft": "Best Draft of the year", "waiver": "Best waiver season",
              "unlucky": "Unluckiest season", "potw_wins": "Most Player of the Week wins",
              "potw_week": "Best Player of the Week"}
# 4c7: the tiles' measure (awards_past.best): a season's PAR total is per regular-season week
TILE_PER_WEEK = ("mvp", "roy", "draft", "waiver")


def _past_value(k: str, v: float) -> str:
    return _signed1(v) if k == "improved" else _d1(v)


def _past_sub(k: str, w: dict) -> str:
    if k == "trade":
        return DOT.join(f"{m} got {', '.join(sd['got']) or 'no player'}"
                        + (f" + {', '.join(sd['picks'])}" if sd.get("picks") else "")
                        + f" ({_d1(sd['par'])} PAR)" for m, sd in w["sides"].items())
    return w["sub"]


PAR_TIP = "PAR: a started game's points minus that week's replacement level. Bench points never count."


def _label(r: dict) -> str:
    """A race row's name; a trade's carries its date ("Marcus \u21c4 Tyler, 10-19" ->
    "Marcus \u21c4 Tyler, Oct 19"; the engine's label is MM-DD)."""
    return str(r["label"]) if r.get("player") else _trade_label(r["label"])


def _trade_label(t: str) -> str:
    import re as _re
    m = _re.fullmatch(r"(.*\u21c4.*), (\d\d)-(\d\d)", str(t))
    return f"{m.group(1)}, {md_text(date(2000, int(m.group(2)), int(m.group(3))))}" if m else str(t)


def _trade_chart(c: Optional[dict]) -> Optional[dict]:
    """The trade race's chart: awards.race_chart names its lines by the trade's
    day alone ("10-19"); here "Oct 19", on the line's end and in each week's tap."""
    import re as _re
    if not c:
        return c
    rx = _re.compile(r"(\d\d)-(\d\d)(?= |$)")

    def day(t: str) -> str:
        m = rx.match(t)
        return md_text(date(2000, int(m.group(1)), int(m.group(2)))) + t[m.end():] if m else t
    return dict(c, series=[dict(s, end=day(s["end"])) for s in c["series"]],
                points=[dict(p, body=DOT.join(day(x) for x in p["body"].split(DOT))) for p in c["points"]])


def hub_race(a: dict) -> dict:
    """HC1 (12-01): an award race as the hub shows it. L24: PAR's definition
    goes into the MVP InfoTip; L25: no "Not eligible" line (each award's
    InfoTip states its rule); L26: the Bust's source, plain; L27: a race that
    could not be computed says so in a line (the nightly's record keeps why
    and the command); L23: no "Odds history: from week N" line ("none yet"
    stays). The engine's own race (output, history, prompts) is unchanged."""
    a = dict(a)
    if a.get("key") == "mvp":
        a["info"] = f'{a["info"]} {PAR_TIP}'
    a["excluded"] = ""
    if str(a.get("source") or "").startswith("Yahoo's preseason projection"):
        a["source"] = "Against Yahoo's preseason projection."
    if str(a.get("error") or "").startswith("Not computed:"):
        a["error"] = "Not computed on this run."
    a["meta"] = hub_words(str(a.get("meta") or ""))
    for k in ("leader", "empty", "source", "error", "info", "excluded"):
        a[k] = hub_words(str(a.get(k) or ""))
    a["rows"] = [dict(r, label=_label(r), shown=hub_words(r["shown"]), sub=hub_words(r.get("sub") or ""))
                 for r in a.get("rows") or []]
    if a.get("key") == "trade":
        a["chart"] = _trade_chart(a.get("chart"))
    od = a.get("odds")
    if od:
        od = a["odds"] = dict(od, as_of=hub_words(str(od.get("as_of") or "")))
    if od and str(od.get("history") or "").startswith("Odds history: from week"):
        a["odds"] = dict(od, history="")
    return a


def plain_none(season: str, text: str) -> str:
    """HC1 L29: why a past season has no winner, without job codes and
    method: "2018-19 has no draft list." / "First season on record."; any
    other reason as the history file has it."""
    t = str(text or "")
    if "has no draft list" in t:
        return f"{season} has no draft list."
    if t.startswith("the first season in the league log"):
        return "First season on record."
    return t


def plain_sub(text: str) -> str:
    """HC1 L29: a past pickup's line without the daily rosters' reasoning
    ("added 12-22; drop not paired (the daily rosters show ...)" -> "added 12-22")."""
    import re as _re
    return _re.sub(r"; drop not paired \(the daily rosters show [^)]*\)", "", str(text or ""))


def awards_past(inp: dict) -> dict:
    """League > Awards' "Past winners" (4c6): per award, every past season's
    winner (season, winner, team, the shown-with figure), newest first, or
    why a season has none. Engine strings only."""
    from ..awards import NAMES
    blob = inp.get("awards_past")
    if blob is None:
        return {"error": inp.get("awards_past_error") or "", "by_award": {}, "note": ""}
    by = {}
    for k in blob["awards"]:
        rows = []
        for s in sorted(blob["seasons"], reverse=True):
            v = blob["seasons"][s]
            a = v["awards"][k]
            w = a["winner"]
            if w is None:
                rows.append({"season": s, "none": plain_none(s, a["none"]), "label": "", "player": None, "card": "", "m": "",
                             "team_name": "", "value": "", "unit": "", "shown": "", "sub": ""})
                continue
            rows.append({"season": s, "none": "", "label": _label(w), "player": w.get("player"),
                         "card": _slug(w["player"]) if w.get("player") else "", "m": w["m"],
                         "team_name": _season_team(inp, s, w["m"]), "value": _past_value(k, w["value"]),
                         "unit": PAST_UNITS[k], "shown": hub_words(plain_sub(w["shown"])), "sub": hub_words(_past_sub(k, w))})   # HC1 L29
        by[k] = {"name": NAMES[k], "rows": rows}
    lens = sorted({v["regular_weeks"] for v in blob["seasons"].values()})
    # HC1 L28: the method is in claude/HUB_NOTES_REFERENCE.md
    note = (f"Past winners, {min(blob['seasons'])} to {max(blob['seasons'])} (seasons ran {lens[0]} to "
            f"{lens[-1]} weeks, so totals aren't like for like).")
    return {"error": "", "by_award": by, "note": note, "managers": _managers_past(blob),
            "potw": _potw_past(inp, blob)}


def _mvalue(k: str, v: float) -> str:
    """A manager award's measure: the lineup's share of seats a whole percent
    (rule A.1), the rest as the award prints it."""
    from ..manager_awards import value_text
    return share1(100.0 * float(v)) if k == "lineup" else value_text(k, v)


def _mshown(k: str, t: dict) -> str:
    """Its shown-with line; the lineup's is the value again, so it says it the same way."""
    return share1(100.0 * float(t["value"])) if k == "lineup" and str(t["shown"]).endswith("%") else hub_words(t["shown"])


def _managers_past(blob: dict) -> dict:
    """4c7: each manager award's past winners, newest first (co-winners joined)."""
    from ..manager_awards import KEYS, NAMES, UNITS
    out = {}
    for k in KEYS:
        rows = []
        for s in sorted(blob["seasons"], reverse=True):
            a = blob["seasons"][s]["managers"][k]
            if not a["top"]:
                rows.append({"season": s, "none": plain_none(s, a["none"]), "ms": [], "value": "", "unit": "",
                             "shown": "", "sub": ""})                                  # HC1 L29
                continue
            t = a["top"][0]
            rows.append({"season": s, "none": "", "ms": list(a["winners"]), "value": _mvalue(k, t["value"]),
                         "unit": UNITS[k], "shown": _mshown(k, t), "sub": hub_words(t["sub"])})
        out[k] = {"name": NAMES[k], "rows": rows}
    return out


def _potw_past(inp: dict, blob: dict) -> list:
    """4c7: Player of the Week by past season: the most wins and the best
    winning week, newest first."""
    out = []
    for s, v in sorted((blob.get("potw_seasons") or {}).items(), reverse=True):
        b = v.get("best_week")
        out.append({"season": s, "weeks": str(v["weeks"]),
                    "most": [{"player": x["player"], "card": _slug(x["player"]), "ms": list(x["ms"]),
                              "wins": f"{x['wins']} wins"} for x in v["most_wins"]],
                    "best": None if b is None else
                    {"player": b["player"], "card": _slug(b["player"]), "m": b["m"], "pts": _int(b["total_fp"]),
                     "sub": f"Wk {b['week']}{DOT}{b['games']} games{DOT}{_d1(b['fppg'])} FPPG"},   # HC1 L32
                    "unrecorded": ", ".join(str(w) for w in v["unrecorded"])})
    return out


def award_tiles(inp: dict) -> list:
    """League > History > Records (4c6): one tile per past award, its
    all-time best season (AWARDS_PAST best: the largest measure)."""
    blob = inp.get("awards_past")
    if blob is None:
        return []
    from ..manager_awards import UNITS as MUNITS, NAMES as MNAMES
    n = len(blob["seasons"])
    out = []
    for k in blob["awards"]:
        b = blob["best"].get(k)
        if b is None:
            continue
        who = (f"{b['label']}{DOT}{b['m']}" if b.get("player") else _trade_label(b["label"]))
        pw = k in TILE_PER_WEEK
        out.append({"key": f"award_{k}", "label": PAST_TILES[k],
                    "value": (f"{_d1(b['per_week'])} PAR a week" if pw else
                              f"{_past_value(k, b['value'])} {PAST_UNITS[k]}"), "who": who,
                    "ctx": (f"{b['season']}{DOT}{_d1(b['value'])} PAR over {b['regular_weeks']} weeks" if pw
                            else f"{b['season']}{DOT}{b['regular_weeks']}-week season"),
                    "tip": {"h": f"{PAST_TILES[k]}, {b['season']}", "b": hub_words(f"{b['shown']}{DOT}{_past_sub(k, b)}"
                                           if _past_sub(k, b) else b["shown"]),
                            "f": f"{b['regular_weeks']}-week regular season; the best of {n} "
                                 f"past seasons by the award's own measure"
                                 + (" per regular-season week" if pw else "")}})
    for k in blob.get("manager_awards") or []:       # 4c7: the manager awards' best seasons
        b = blob["best"].get(k)
        if b is None:
            continue
        pw = k in TILE_PER_WEEK
        out.append({"key": f"award_{k}", "label": PAST_TILES[k],
                    "value": (f"{_d1(b['per_week'])} PAR a week" if pw else _mvalue(k, b["value"])
                              + ("" if k == "lineup" else f" {MUNITS[k]}")), "who": b["m"],
                    "ctx": (f"{b['season']}{DOT}{_d1(b['value'])} PAR over {b['regular_weeks']} weeks" if pw
                            else f"{b['season']}{DOT}{b['regular_weeks']}-week season"),
                    "tip": {"h": f"{MNAMES[k]}, {b['season']}: {b['m']}",
                            "b": _mshown(k, b) + (f"{DOT}{hub_words(b['sub'])}" if b.get("sub") else ""),
                            "f": f"{b['regular_weeks']}-week regular season; the best of {n} past seasons"
                                 + (" per regular-season week" if pw else "")}})
    b = blob["best"].get("potw_wins")
    if b is not None:
        out.append({"key": "award_potw_wins", "label": PAST_TILES["potw_wins"], "value": f"{b['wins']} wins",
                    "who": f"{b['player']}{DOT}{', '.join(b['ms'])}",
                    "ctx": f"{b['season']}{DOT}{blob['potw_seasons'][b['season']]['weeks']} weeks",
                    "tip": {"h": f"{PAST_TILES['potw_wins']}, {b['season']}",
                            "b": f"{b['player']} won {b['wins']} of {blob['potw_seasons'][b['season']]['weeks']} weeks",
                            "f": "Player of the Week history starts in 2025-26"}})
    b = blob["best"].get("potw_week")
    if b is not None:
        out.append({"key": "award_potw_week", "label": PAST_TILES["potw_week"], "value": f"{_int(b['total_fp'])} pts",
                    "who": f"{b['player']}{DOT}{b['m']}", "ctx": f"{b['season']}{DOT}Wk {b['week']}",
                    "tip": {"h": f"{PAST_TILES['potw_week']}, {b['season']} Week {b['week']}",
                            "b": f"{b['games']} games{DOT}{_d1(b['fppg'])} FPPG"
                                 + (f"{DOT}from the league log" if b["from_log"] else ""),
                            "f": "The winning week with the most points; history starts in 2025-26"}})
    return out


def hub_mgr_award(a: dict) -> dict:
    """A manager award's card (manager_awards.view's strings) with its weeks and
    dates in the hub's forms. The lineup's share is a whole percent (rule
    A.1), worked out from the card's own two counts ("96 of 320 slots
    filled"), never from the award's one-decimal text."""
    rows = []
    for r in a["rows"]:
        r = dict(r, shown=hub_words(str(r["shown"])), sub=hub_words(str(r.get("sub") or "")))
        if a["key"] == "lineup":
            r["value"] = r["shown"] = _seat_share(r["sub"])
        rows.append(r)
    return dict(a, meta=hub_words(str(a.get("meta") or "")), info=hub_words(str(a.get("info") or "")), rows=rows)


def _seat_share(sub: str) -> str:
    """"96 of 320 slots filled ..." -> "30%"."""
    import re as _re
    m = _re.match(r"([\d,]+) of ([\d,]+) slots filled", sub)
    if not m:
        raise LeagueError(f"the lineup award's row has no seat counts: {sub[:60]!r}")
    n, of = (int(x.replace(",", "")) for x in m.groups())
    return share1(100.0 * n / of)


def trophy_what(inp: dict, k: str, x: dict) -> str:
    """One trophy's figure (trophy_case's "what") in the hub's forms: a trade's
    date, a week, the lineup's share whole from the award file's own value."""
    t = str(x["what"])
    if k == "trade":
        return _trade_label(t)
    if k == "lineup":
        return _mshown(k, inp["awards_past"]["seasons"][x["season"]]["managers"][k]["top"][0])
    return hub_words(t)


def awards(inp: dict) -> dict:
    seasons = []
    fill = inp.get("potw_fill") or {}
    for s in sorted(inp["potw"], reverse=True):
        rows = []
        for e in sorted(inp["potw"][s], key=lambda x: -int(x["week"])):
            for k in ("week", "player", "manager"):
                if e.get(k) is None:
                    raise LeagueError(f"POTW_HISTORY {s} lacks {k}: {e}")
            have = all(e.get(k) is not None for k in ("total_fp", "games", "fppg"))
            f = None if have else fill.get((s, int(e["week"])))
            src = e if have else f
            rows.append({"week": f"Wk {int(e['week'])}", "player": e["player"], "card": _slug(e["player"]),
                         "m": e["manager"], "pts": _int(src["total_fp"]) if src else DASH,
                         "sub": (f"{int(src['games'])} games{DOT}{_d1(src['fppg'])} FPPG"
                                 + ("" if have else f"{DOT}from the league log") if src else
                                 "points not recorded for this week")})
        seasons.append({"season": s, "rows": rows})
    rec = inp.get("awards_rec")
    mrec = (rec or {}).get("managers") or {}        # 4c7: the manager awards, this season live
    if rec is None or not mrec:
        mgr, mgr_err = [], "The manager awards were not computed in this build."
    elif mrec.get("error") or not mrec.get("view"):
        mgr, mgr_err = [], f"The manager awards could not be computed: {mrec.get('error') or rec.get('error') or ''}"
    else:
        mgr, mgr_err = [hub_mgr_award(a) for a in mrec["view"]], ""
    if rec is None:
        races, err, par_note, note = [], "The awards were not computed in this build.", "", ""
    elif rec.get("error") or not rec.get("races"):
        races, err, par_note, note = [], f"The awards could not be computed: {rec.get('error')}", "", ""
    else:
        races, err = [hub_race(a) for a in rec["races"]["awards"]], ""
        par_note, note = "", ""                      # HC1 L24: PAR is in the MVP InfoTip; the method is ours
    return {"potw": seasons, "potw_current": inp.get("season") or "",
            "potw_note": "",                         # HC1 L31: the potw InfoTip
            "races": races, "races_error": err, "par_note": par_note, "races_note": note,
            "managers": mgr, "managers_error": mgr_err,
            "managers_note": ("Manager awards, regular season only. Biggest blowout and closest game are in "
                              "History > Records.")}


# =============================================================================
# Archive
# =============================================================================

def archive(inp: dict) -> dict:
    nl = inp["newsletter"]
    issues = ([nl["current"]] if nl.get("current") else []) + list(nl.get("archive") or [])
    out = []
    for i in issues:
        if i["file"] not in inp["issue_plain"]:
            raise LeagueError(f"archived issue {i['file']} is not in the archive's index")
        out.append({"week": i["week"], "label": i["label"], "headline": inp["issue_heads"].get(i["file"], ""),
                    "file": i["file"], "plain": inp["issue_plain"][i["file"]], "size": i["size"]})
    return {"issues": out, "empty": nl.get("empty") or "No issue archived yet.",
            "note": "Every issue. Headlines start with the new newsletter."}


# =============================================================================
# History: Champions
# =============================================================================

def _season_team(inp: dict, season: str, m: str) -> str:
    teams = inp["all_teams"].get(season) or (inp["season_teams"] if season == inp["season"] else {})
    for v in teams.values():
        if v.get("manager") == m:
            return v.get("team_name") or m
    return m


# =============================================================================
# The two seasons before the Yahoo data (5f; Nick, 11-23): standings and brackets
# =============================================================================

PRE_ERA_KEYS = ("league_champion", "league_runner_up", "playoff_champion", "playoff_runner_up")


def _pts(x, where: str) -> float:
    if isinstance(x, bool) or not isinstance(x, (int, float)) or x < 0:
        raise LeagueError(f"{where}: points {x!r} are not a number")
    return float(x)


def _match(x, where: str, managers) -> dict:
    """One single matchup: {"a", "a_pts", "b", "b_pts"} -> with winner and loser."""
    if not isinstance(x, dict) or set(x) != {"a", "a_pts", "b", "b_pts"}:
        raise LeagueError(f"{where} needs exactly a, a_pts, b, b_pts")
    a, b = x["a"], x["b"]
    for m in (a, b):
        if m not in managers:
            raise LeagueError(f"{where}: {m!r} is not one of the season's managers")
    if a == b:
        raise LeagueError(f"{where}: {a} plays himself")
    pa, pb = _pts(x["a_pts"], where), _pts(x["b_pts"], where)
    if pa == pb:
        raise LeagueError(f"{where}: {a} and {b} tie at {pa:,.2f}; no rule on file settles it here")
    w, l = (a, b) if pa > pb else (b, a)
    return {"a": a, "a_pts": pa, "b": b, "b_pts": pb, "winner": w, "loser": l,
            "score": _int(max(pa, pb)) + NDASH + _int(min(pa, pb))}                # DEC1: one decimal


def _pre_era_one(season: str, v: dict) -> dict:
    """One season's full results, validated (pre_era_season's work)."""
    where = f"league_config pre_data_era.seasons {season}"
    if not isinstance(v, dict) or any(k not in v for k in PRE_ERA_KEYS):
        raise LeagueError(f"{where} needs {PRE_ERA_KEYS}")
    for k in ("regular_season_games", "standings", "bracket"):
        if k not in v:
            raise LeagueError(f"{where} lacks {k!r}: the full results (Nick, 11-23) are required")
    games = v["regular_season_games"]
    if isinstance(games, bool) or not isinstance(games, int) or games < 1:
        raise LeagueError(f"{where}: regular_season_games {games!r} is not a number of games")
    rows = v["standings"]
    if not isinstance(rows, list) or not rows:
        raise LeagueError(f"{where}: standings is not a list")
    need = {"finish", "manager", "team", "w", "l", "pts"}
    out_rows, seen = [], set()
    for r in rows:
        if not isinstance(r, dict) or set(r) != need:
            raise LeagueError(f"{where}: a standings row needs exactly {sorted(need)}: {r!r}")
        m = r["manager"]
        if m in seen:
            raise LeagueError(f"{where}: {m} has two standings rows")
        seen.add(m)
        if not str(r["team"] or "").strip():
            raise LeagueError(f"{where}: {m} has no team name")
        for k in ("w", "l", "finish"):
            if isinstance(r[k], bool) or not isinstance(r[k], int) or r[k] < 0:
                raise LeagueError(f"{where}: {m}'s {k} {r[k]!r} is not a count")
        if r["w"] + r["l"] != games:
            raise LeagueError(f"{where}: {m} is {r['w']}-{r['l']}, {r['w'] + r['l']} games, not {games}")
        out_rows.append({"finish": r["finish"], "manager": m, "team": str(r["team"]).strip(),
                         "w": r["w"], "l": r["l"], "record": f"{r['w']}-{r['l']}",
                         "pts": _pts(r["pts"], f"{where} {m}")})
    if sorted(x["finish"] for x in out_rows) != list(range(1, len(out_rows) + 1)):
        raise LeagueError(f"{where}: the finishes are not 1 to {len(out_rows)} once each")
    out_rows.sort(key=lambda x: x["finish"])
    if sum(x["w"] for x in out_rows) != sum(x["l"] for x in out_rows):
        raise LeagueError(f"{where}: the wins and losses do not balance (every game has a winner)")
    for hi, lo in zip(out_rows, out_rows[1:]):
        if hi["w"] < lo["w"]:
            raise LeagueError(f"{where}: {hi['manager']} finished {hi['finish']} at {hi['record']} above "
                              f"{lo['manager']} at {lo['record']}: the finish follows the records")
        if hi["w"] == lo["w"]:
            raise LeagueError(f"{where}: {hi['manager']} and {lo['manager']} are both {hi['record']}; the "
                              "tiebreak that ordered them is not on file")
    by_finish = {x["finish"]: x["manager"] for x in out_rows}
    if by_finish[1] != v["league_champion"] or by_finish.get(2) != v["league_runner_up"]:
        raise LeagueError(f"{where}: the regular season's 1st and 2nd ({by_finish[1]}, {by_finish.get(2)}) "
                          f"are not league_champion / league_runner_up ({v['league_champion']}, "
                          f"{v['league_runner_up']})")
    br = v["bracket"]
    if not isinstance(br, dict) or set(br) != {"semifinals", "final", "third_place"}:
        raise LeagueError(f"{where}: bracket needs exactly semifinals, final, third_place")
    mgrs = set(by_finish.values())
    if len(out_rows) != 4:
        raise LeagueError(f"{where}: a four-team bracket needs four managers, not {len(out_rows)}")
    if not isinstance(br["semifinals"], list) or len(br["semifinals"]) != 2:
        raise LeagueError(f"{where}: two semifinals")
    semis = [_match(x, f"{where} semifinal", mgrs) for x in br["semifinals"]]
    seed = {m: f for f, m in by_finish.items()}
    pairs = sorted(tuple(sorted((seed[x["a"]], seed[x["b"]]))) for x in semis)
    if pairs != [(1, 4), (2, 3)]:
        raise LeagueError(f"{where}: the semifinals pair seeds {pairs}, not 1 v 4 and 2 v 3")
    final = _match(br["final"], f"{where} final", mgrs)
    third = _match(br["third_place"], f"{where} 3rd place", mgrs)
    if {final["a"], final["b"]} != {x["winner"] for x in semis}:
        raise LeagueError(f"{where}: the final is not the semifinals' winners")
    if {third["a"], third["b"]} != {x["loser"] for x in semis}:
        raise LeagueError(f"{where}: the 3rd-place game is not the semifinals' losers")
    if (final["winner"], final["loser"]) != (v["playoff_champion"], v["playoff_runner_up"]):
        raise LeagueError(f"{where}: the final's winner and loser ({final['winner']}, {final['loser']}) are "
                          f"not playoff_champion / playoff_runner_up ({v['playoff_champion']}, "
                          f"{v['playoff_runner_up']})")
    for x in semis:
        x["seeds"] = (seed[x["a"]], seed[x["b"]])
    return {"season": season, **{k: v[k] for k in PRE_ERA_KEYS}, "regular_season_games": games,
            "standings": out_rows, "teams": {x["manager"]: x["team"] for x in out_rows},
            "bracket": {"semifinals": semis, "final": final, "third_place": third}}


def pre_era_seasons(pre: dict = None) -> dict:
    """{season: its full results} for the seasons before the Yahoo data
    (config pre_data_era.seasons: 2014-15 and 2016-17; 2015-16 was not played),
    each validated by _pre_era_one, and the seasons' winners against the
    config's titles_won / playoff_championships totals. THE ONE READER of these
    facts: Champions here and the manager card (MC2) call it. RAISES
    (LeagueError) on a missing or contradictory fact. pre: the config's
    pre_data_era (default: config/league_config.json's)."""
    if pre is None:
        from ..data_loader import _LEAGUE_CONFIG
        pre = _LEAGUE_CONFIG.get("pre_data_era")
    pre = pre or {}
    pc, tw, ps = pre.get("playoff_championships") or {}, pre.get("titles_won") or {}, pre.get("seasons") or {}
    if not pc or not tw or not ps:
        raise LeagueError("league_config pre_data_era lacks playoff_championships, titles_won or seasons")
    for s, v in ps.items():
        old = sorted(set(v) & {"champion", "runner_up", "regular_season", "regular_season_runner_up"})
        if old or any(k not in v for k in PRE_ERA_KEYS):
            raise LeagueError(f"league_config pre_data_era.seasons {s} needs exactly {PRE_ERA_KEYS}"
                              + (f"; it uses the old key(s) {old}" if old else ""))
    for key, total, field in (("playoff_champion", pc, "playoff_championships"), ("league_champion", tw, "titles_won")):
        counted: dict = {}
        for s, v in ps.items():
            counted[v[key]] = counted.get(v[key], 0) + 1
        if {m: n for m, n in counted.items() if n} != {m: n for m, n in total.items() if n}:
            raise LeagueError(f"league_config pre_data_era.seasons' {key}s {counted} disagree with its {field} {total}")
    return {s: _pre_era_one(s, ps[s]) for s in sorted(ps)}


def pre_era_season(season: str, pre: dict = None) -> dict:
    """One pre-Yahoo season's full results (pre_era_seasons); RAISES for a
    season that is not one of them (2015-16 was not played)."""
    seasons = pre_era_seasons(pre)
    if season not in seasons:
        raise LeagueError(f"{season} is not a pre-Yahoo season on file ({', '.join(seasons)})")
    return seasons[season]


def check_pre_era_careers(seasons: dict, leaguehistory: list, all_standings: list, managers) -> None:
    """The pre-Yahoo seasons' W-L, summed, must equal LEAGUEHISTORY's career
    regular-season records minus the Yahoo seasons' (all_standings reg_wins /
    reg_losses): Nick 27-15, Hayden 22-20, Benton 20-22, Garrett 15-27
    (LEAGUE_RULES 'Season numbering'). RAISES on any difference."""
    by = {r["manager_name"]: r for r in leaguehistory}
    yahoo: dict = {}
    for r in all_standings:
        if r.get("reg_wins") is None or r.get("reg_losses") is None:
            raise LeagueError(f"all_standings {r.get('season')} {r.get('manager')} lacks reg_wins / reg_losses")
        y = yahoo.setdefault(r["manager"], [0, 0])
        y[0] += int(r["reg_wins"])
        y[1] += int(r["reg_losses"])
    diffs = []
    for m in managers:
        if m not in by:
            raise LeagueError(f"LEAGUEHISTORY has no row for {m}")
        w, l, t = _wl(by[m]["regular_season_record"])
        y = yahoo.get(m, [0, 0])
        want = (w - y[0], l - y[1])
        got = (sum(x["w"] for v in seasons.values() for x in v["standings"] if x["manager"] == m),
               sum(x["l"] for v in seasons.values() for x in v["standings"] if x["manager"] == m))
        if t or got != want:
            diffs.append(f"{m}: the pre-Yahoo seasons say {got[0]}-{got[1]}, LEAGUEHISTORY minus the Yahoo "
                         f"seasons says {want[0]}-{want[1]}" + (f" (and {t} ties)" if t else ""))
    if diffs:
        raise LeagueError("league_config pre_data_era.seasons' records disagree with LEAGUEHISTORY: "
                          + "; ".join(diffs))


def champions(inp: dict) -> dict:
    """Each season's LEAGUE CHAMPION, then its Playoff Champion (and from
    2026-27 its Cup winner).

    Nick, 11-20 (and before): the league's champion is the REGULAR-SEASON
    winner (weeks 1-15; $180), the League Champion of modules/season_outcomes.
    The bracket (weeks 16-21; $90) crowns the Playoff Champion, a lesser title;
    the Cup (weeks 22-23) earns a 6th keeper. 4c4 built this page with the
    bracket's winner as "Champion" and the real champion on a sub-line; that
    is the error this function exists not to repeat. The headline (m, who,
    team) is ALWAYS season_outcomes.league_champion; a test pins it."""
    from ..season_outcomes import league_champion, playoff_champion
    by_season: dict = {}
    for r in inp["all_standings"]:
        by_season.setdefault(r["season"], []).append(r)
    ss = inp["season_structure"]
    rows = []
    cur = inp["season"]
    cw = (inp["cup_winners"] or {}).get(cur)
    rows.append({"season": cur, "kind": "live", "lines": [
        {"k": "League champion", "t": "the regular season, weeks 1" + NDASH + str(inp["reg_weeks"]) + ": in progress"},
        {"k": "Playoff champion", "t": "weeks 16" + NDASH + "21"},
        {"k": "Cup", "t": (cw if cw else "the first Cup, weeks 22" + NDASH + "23: not played yet")}],
        "m": None, "team": "", "who": ""})
    for s in sorted(by_season, reverse=True):
        rs = by_season[s]
        first = [r for r in rs if r.get("regular_season_rank") == 1]
        second = [r for r in rs if r.get("regular_season_rank") == 2]
        if len(first) != 1 or len(second) != 1:
            raise LeagueError(f"all_standings {s}: {len(first)} regular-season winners and {len(second)} runners-up")
        f1, f2 = league_champion(rs), second[0]["manager"]
        if f1 != first[0]["manager"]:
            raise LeagueError(f"all_standings {s}: season_outcomes' League Champion {f1} is not rank 1")
        # R4 (rule A.2): a line names the manager; each season's team name is his card's Career table
        lines = [{"k": "Runner-up", "t": f2}]
        bracket = (ss.get(s) or {}).get("bracket")
        if bracket is False:
            note = (ss.get(s) or {}).get("note") or "no bracket played"
            lines.append({"k": "Playoffs", "t": f"not played: {hub_words(str(note))}"})
            kind = "nobracket"
        else:
            champ = [r for r in rs if r.get("playoff_rank") == 1]
            ru = [r for r in rs if r.get("playoff_rank") == 2]
            if len(champ) != 1 or len(ru) != 1:
                raise LeagueError(f"all_standings {s}: {len(champ)} playoff champions and {len(ru)} runners-up")
            c, r2 = playoff_champion(rs), ru[0]["manager"]
            lines.append({"k": "Playoff champion", "t": f"{c}, over {r2}"})
            kind = "played"
        rows.append({"season": s, "kind": kind, "m": f1, "team": _season_team(inp, s, f1), "who": f1,
                     "lines": lines})
    # The two seasons before the Yahoo data, season by season (Nick, 11-19):
    # 2014-15 and 2016-17 were played; 2015-16 was not. pre_data_era.seasons
    # must agree with its titles_won / playoff_championships totals, or RAISE.
    # Keys renamed 11-20 so none of them says "champion" for the bracket alone:
    # league_champion / league_runner_up (regular season), playoff_champion /
    # playoff_runner_up. The old names RAISE rather than being read.
    # 5f (Nick, 11-23): their full results, through the one reader (pre_era_season(s)),
    # checked against LEAGUEHISTORY's careers minus the Yahoo seasons.
    pre_all = pre_era_seasons(inp["pre_data_era"] or {})
    check_pre_era_careers(pre_all, inp["leaguehistory"], inp["all_standings"], inp["managers"])
    ps = pre_all
    pre_rows = {}
    for s_, v in ps.items():
        fin, t = v["bracket"]["final"], v["teams"]
        pre_rows[s_] = {"season": s_, "kind": "records", "m": v["league_champion"],
                        "team": t[v["league_champion"]], "who": v["league_champion"],
                        "lines": [{"k": "Runner-up", "t": v["league_runner_up"]},
                                  {"k": "Playoff champion",
                                   "t": f"{v['playoff_champion']}, over {v['playoff_runner_up']}, {fin['score']}"},
                                  {"k": "Standings and brackets only", "t": "no weekly scores or stats"}]}
    # newest first: the pre-data-era seasons that were played. A season the league
    # did not play (2015-16) gets NO row (Nick, 11-23: "just get rid of 2015-16
    # entirely from this list, no point in having it there"); the note says it.
    for s in sorted(ps, reverse=True):
        rows.append(pre_rows[s])
    n_played = len([r for r in rows if r["kind"] in ("played", "nobracket", "records")])
    return {"rows": rows, "meta": f"{n_played} seasons with results",
            # HC1 L13: the rows name each title; the prizes are on Money
            "note": "2014-15 and 2016-17: standings and brackets only. 2015-16 was not played."}


# =============================================================================
# History: All-time standings
# =============================================================================

def _wl(s) -> tuple:
    parts = str(s).strip().strip("()").split("-")
    if len(parts) not in (2, 3) or not all(p.strip().isdigit() for p in parts):
        raise LeagueError(f"LEAGUEHISTORY record {s!r} is not W-L or W-L-T")
    n = [int(p) for p in parts]
    return (n[0], n[1], n[2] if len(n) == 3 else 0)


def alltime(inp: dict, results: dict) -> dict:
    """Every season with records: LEAGUEHISTORY's completed seasons (2014-15 and
    2016-17 included) plus this season, live (its regular-season weeks so far).
    PF is every Yahoo matchup's score (all_matchups, as Head to head reads it)
    plus this season's: LEAGUEHISTORY's hand-kept points total was about 28,000
    too high for every manager before this season began (B7)."""
    reg = inp["reg_weeks"]
    live: dict = {m: [0, 0, 0] for m in inp["managers"]}
    live_post: dict = {m: [0, 0, 0] for m in inp["managers"]}
    live_pts: dict = {m: 0.0 for m in inp["managers"]}
    for w, rows in results.items():
        for a, b, sa, sb, o in rows:
            tgt = live if w <= reg else live_post
            live_pts[a] += sa
            live_pts[b] += sb
            ia, ib = (0, 1) if o == "a" else ((1, 0) if o == "b" else (2, 2))
            tgt[a][ia] += 1
            tgt[b][ib] += 1
    done_pts: dict = {m: 0.0 for m in inp["managers"]}
    for r in inp["all_matchups"]:
        if r["season"] != inp["season"]:
            for x in "ab":
                done_pts[r[f"manager_{x}"]] += float(r[f"score_{x}"])
    by = {r["manager_name"]: r for r in inp["leaguehistory"]}
    # MC2 (one source for titles): the Titles and Playoff columns are the trophy
    # case's (modules/trophy_case.build), as the manager card's are; a case that
    # cannot be built leaves them as dashes (its note says why), never a second source
    tcounts = _trophy_counts(inp)
    rows = []
    for m in inp["managers"]:
        r = by.get(m)
        if r is None:
            raise LeagueError(f"LEAGUEHISTORY has no row for {m}")
        for k in ("seasons_completed", "regular_season_record", "playoff_record", "titles_won",
                  "playoff_championships"):
            if r.get(k) is None:
                raise LeagueError(f"LEAGUEHISTORY {m} lacks {k}")
        w, l, t = _wl(r["regular_season_record"])
        pw, pl, pt = _wl(r["playoff_record"])
        W, L, T = w + live[m][0], l + live[m][1], t + live[m][2]
        PW, PL, PT = pw + live_post[m][0], pl + live_post[m][1], pt + live_post[m][2]
        pf = done_pts[m] + live_pts[m]
        g = W + L + T
        pct = (W + 0.5 * T) / g if g else 0.0
        rows.append({"m": m, "record": _rec(W, L, T), "pct": win_pct1(pct), "_pct": pct,
                     "pf": _int(pf), "titles": str(tcounts[m]["league"]) if tcounts else DASH,
                     "playoff_titles": str(tcounts[m]["playoff"]) if tcounts else DASH, "post": _rec(PW, PL, PT),
                     "seasons": str(int(r["seasons_completed"]) + 1)})
    rows.sort(key=lambda x: (-x["_pct"], x["m"]))
    order = {}
    for i, x in enumerate(rows):
        x["rank"], x["place"], x["tone"] = str(i + 1), _place(i + 1), _place_tone(i + 1, len(rows))
        order[x["m"]] = i
        x.pop("_pct")
    cur_through = max([w for w in results if w <= reg], default=0)
    return {"rows": rows,
            "meta": "every season with records",
            # HC1 L15: the rest is the alltime InfoTip's
            "note": (f"Every season with records, this one through Week {cur_through}. The second line is the "
                     "playoffs."),
            "seasons_note": "12 seasons", "trophy": trophy(inp)}


def _trophy_cfg(inp: dict) -> dict:
    return {"managers": list(inp["managers"]), "pre_data_era": inp.get("pre_data_era") or {},
            "keeper_rules": {"cup_winners": inp.get("cup_winners") or {}}}


def _trophy_counts(inp: dict) -> Optional[dict]:
    """{manager: trophy_case counts}, or None when the case cannot be built."""
    from .. import trophy_case as TC
    try:
        tc = TC.build(inp.get("base") or ".", past=inp.get("awards_past"), standings=inp["all_standings"],
                      cfg=_trophy_cfg(inp), managers=inp["managers"])
    except Exception:                                # noqa: BLE001 -- trophy() says why in its note
        return None
    return {r["m"]: r["counts"] for r in tc["managers"]}


TROPHY_HEAD = {"league": "League", "playoff": "Playoff", "cup": "Cup", "mvp": "MVP", "pickup": "Pickup",
               "roy": "ROY", "trade": "Trade", "improved": "MIP", "lineup": "Lineup", "draft": "Draft",
               "waiver": "Waiver", "bust": "Bust", "unlucky": "Unlucky"}


def trophy(inp: dict) -> dict:
    """4c7 B: the trophy case (modules/trophy_case.build, the one function the
    manager card will call too): one row per manager; each count taps open
    its seasons. Busts and Unluckiest seasons are shown apart, muted, never
    among the honours. Never fails All-time: an error is the section's note."""
    from .. import trophy_case as TC
    try:
        cfg = {"managers": list(inp["managers"]), "pre_data_era": inp.get("pre_data_era") or {},
               "keeper_rules": {"cup_winners": inp.get("cup_winners") or {}}}
        tc = TC.build(inp.get("base") or ".", past=inp.get("awards_past"), standings=inp["all_standings"],
                      cfg=cfg, managers=inp["managers"])
    except Exception as e:                           # noqa: BLE001 -- the section says why
        return {"error": f"The trophy case cannot be built: {type(e).__name__}: {e}"[:300], "rows": [],
                "cols": [], "note": ""}
    cols = [[k, TROPHY_HEAD[k]] for k in tc["order"]]
    rows = []
    for r in tc["managers"]:
        cells = []
        for k in tc["order"]:
            its = r["items"][k]
            cells.append({"k": k, "n": str(len(its)), "apart": k in tc["apart"],
                          "tip": None if not its else
                          {"h": f"{r['m']}: {tc['labels'][k]}",
                           "b": "; ".join(f"{x['season']} {trophy_what(inp, k, x)}".strip() for x in its)[:400],
                           "f": f"{len(its)} in all"}})
        rows.append({"m": r["m"], "cells": cells})
    return {"error": "" if inp.get("awards_past") is not None else (inp.get("awards_past_error") or ""),
            "cols": cols, "rows": rows,
            "note": "Finished seasons. Tap a count for its seasons."}      # HC1 L16: the rest is the trophy InfoTip's


# =============================================================================
# History: head to head
# =============================================================================

def _reg_through(inp: dict, season: str) -> int:
    if season == inp["season"]:
        return inp["reg_weeks"]
    ss = (inp["season_structure"].get(season) or {}).get("regular_through")
    if ss is None:
        raise LeagueError(f"league_config season_structure {season} has no regular_through")
    return int(ss)


def h2h(inp: dict, results: dict) -> dict:
    """{a: {b: per season [reg W, L, T, post W, L, T, cup W, L, T]}} over the
    data era (all_matchups, 2017-18 on) and this season live; the grid cells
    for each phase, and each pair's season-by-season breakdown. The Cup
    (data_loader.stage_weeks "cup": from 2026-27) is its own phase, not
    inside Postseason (4c4 decision 7)."""
    ms = inp["managers"]
    tally: dict = {}
    cups = inp.get("cup_weeks") or {}

    def add(season, w, a, b, sa, sb):
        k0 = 6 if w in (cups.get(season) or []) else 3 if w > _reg_through(inp, season) else 0
        oa = "a" if sa > sb else "b" if sb > sa else "tie"
        for x, y, res in ((a, b, oa), (b, a, {"a": "b", "b": "a", "tie": "tie"}[oa])):
            v = tally.setdefault(x, {}).setdefault(y, {}).setdefault(season, [0] * 9)
            v[k0 + {"a": 0, "b": 1, "tie": 2}[res]] += 1
    for r in inp["all_matchups"]:
        if r["score_a"] == 0 and r["score_b"] == 0:
            continue
        add(r["season"], int(r["week"]), r["manager_a"], r["manager_b"], float(r["score_a"]), float(r["score_b"]))
    for w, rows in results.items():
        for a, b, sa, sb, _o in rows:
            add(inp["season"], w, a, b, sa, sb)
    seasons = sorted({s for x in tally.values() for y in x.values() for s in y}, reverse=True)
    phases = [("reg", "Regular season", 0), ("post", "Postseason", 3), ("cup", "Cup", 6)]
    grid = {k: [] for k, _l, _o in phases}
    pairs = {}
    for a in ms:
        cells = {k: [] for k, _l, _o in phases}
        for b in ms:
            if a == b:
                for k in cells:
                    cells[k].append(None)
                continue
            per = (tally.get(a) or {}).get(b) or {}
            tot = [sum(v[i] for v in per.values()) for i in range(9)]
            key = f"{a}|{b}"
            for k, _l, o in phases:
                cells[k].append({"t": _rec(*tot[o:o + 3]), "key": key})
            lines = []
            for s in seasons:
                v = per.get(s)
                if not v:
                    continue
                txt = (_rec(*v[:3]) + (f"{DOT}postseason {_rec(*v[3:6])}" if any(v[3:6]) else "")
                       + (f"{DOT}Cup {_rec(*v[6:])}" if any(v[6:]) else ""))
                lines.append({"season": s, "t": txt})
            pairs[key] = {"a": a, "b": b, "title": f"{a} vs {b}",
                          "total": (f"Regular season {_rec(*tot[:3])}{DOT}postseason {_rec(*tot[3:6])}"
                                    f"{DOT}Cup {_rec(*tot[6:])}"),
                          "lines": lines}
        for k in grid:
            grid[k].append({"m": a, "cells": cells[k]})
    return {"order": ms, "grid": grid, "pairs": pairs,
            "phases": [(k, lab) for k, lab, _o in phases],
            "note": "Each row's record against each column, 2017-18 on. Tap a cell for its seasons."}   # HC1 L17


# =============================================================================
# History: the record book (RK1; modules/record_book: the layout, the lists
# computed from the log, and what is new). RECORDS.json is read, never written.
# =============================================================================

def _who_m(e):
    return e["manager"]


def _who_wl(e):
    return f"{e['winner']} over {e['loser']}"


def _who_p(e):
    return f"{e['player_name']}{DOT}{e['manager']}"


# The honours a manager's card reads (hub_v2/manager.py: his #1s and his other top-10 places), by
# (key, label, group, value, who). RK1: "Best season" was the total-points list with its W-L printed;
# it is now the regular-season record, and the points list says points.
RECORD_BOOK = [
    ("highest_weekly_score", "Highest week", "Team weeks", lambda e: _int(e["score"]), _who_m),
    ("lowest_weekly_score", "Lowest week", "Team weeks", lambda e: _int(e["score"]), _who_m),
    ("biggest_blowout", "Biggest blowout", "Team weeks", lambda e: "+" + _int(e["margin"]), _who_wl),
    ("closest_game", "Closest game", "Team weeks", lambda e: _d1(e["margin"]), _who_wl),
    ("highest_daily_team_score", "Best team day", "Team weeks", lambda e: _int(e["total_fp"]), _who_m),
    ("longest_win_streak", "Longest winning streak", "Team seasons", lambda e: f"{int(e['length'])} weeks", _who_m),
    ("longest_loss_streak", "Longest losing streak", "Team seasons", lambda e: f"{int(e['length'])} weeks", _who_m),
    ("best_season_record", "Best season", "Team seasons",
     lambda e: _rec(int(e["wins"]), int(e["losses"]), int(e["ties"])), _who_m),
    ("best_manager_season", "Most points, one season", "Team seasons", lambda e: _int(e["total_fp"]), _who_m),
    ("highest_single_game", "Best player game", "Player games", lambda e: _d1(e["fantasy_points"]), _who_p),
    ("biggest_outperformance", "Biggest game over his average", "Player games",
     lambda e: "+" + _d1(e["delta"]), _who_p),
    ("best_rookie_single_game", "Best rookie game", "Player games", lambda e: _d1(e["fantasy_points"]), _who_p),
    ("most_fp_single_week", "Best player week", "Player weeks", lambda e: _d1(e["weekly_fp"]), _who_p),
    ("best_fppg_single_week", "Best player week, per game", "Player weeks",
     lambda e: _d1(e["weekly_fppg"]) + " FPPG", _who_p),
    ("best_rookie_fantasy_week", "Best rookie week", "Player weeks", lambda e: _d1(e["weekly_fp"]), _who_p),
    ("best_season_total_fp", "Best player season", "Player seasons", lambda e: _int(e["total_fp"]), _who_p),
    ("best_season_fppg", "Best player season, per game", "Player seasons",
     lambda e: _d1(e["fppg"]) + " FPPG", _who_p),
    ("best_rookie_season_total_fp", "Best rookie season", "Player seasons", lambda e: _int(e["total_fp"]), _who_p),
    ("most_games_over_40", "Most 40-point games", "Player seasons",
     lambda e: f"{int(e['count'])} of {int(e['gp'])}", _who_p),
    ("franchise_player", "Most points for one manager", "Careers", lambda e: _int(e["total_fp"]), _who_p),
    ("career_total_fp", "Most points, career", "Careers", lambda e: _int(e["total_fp"]), _who_p),
    ("longest_player_tenure", "Longest stay with one manager", "Careers",
     lambda e: f"{int(e['consecutive_seasons'])} seasons", _who_p),
    ("best_duo_week", "Best duo, one week", "Duos", lambda e: _d1(e["combined_fp"]),
     lambda e: f"{e['player1']} and {e['player2']}{DOT}{e['manager']}"),
    ("best_duo_season", "Best duo, one season", "Duos", lambda e: _int(e["combined_fp"]),
     lambda e: f"{e['player1']} and {e['player2']}{DOT}{e['manager']}"),
    ("best_keeper_value", "Best keeper", "Moves", lambda e: _int(e["total_fp"]), _who_p),
    ("biggest_draft_steal", "Biggest draft steal", "Moves", lambda e: _signed1(e["delta"]) + " FPPG", _who_p),
    ("biggest_draft_bust", "Biggest draft bust", "Moves", lambda e: _signed1(e["delta"]) + " FPPG", _who_p),
]
# 4c7 D (one measure per idea): "Best free-agent pickup" (FPPG, this season's waiver files only) and
# "Best trade pickup" (a player's Total FP, every game) left the record book's display. The ideas are
# the awards', measured as the awards measure them: Best pickup (PAR for the manager who added him)
# and Trade of the Year (the PAR gap, picks est.), all-time lists from AWARDS_PAST (alltime_lists).

# H56: records measured against the pick's slot (its expected value): trusted
# seasons only (modules/draft_history.order_trusted)
PICK_POSITION_RECORDS = ("biggest_draft_steal", "biggest_draft_bust", "biggest_draft_steal_totalfp",
                         "biggest_draft_bust_totalfp")

# The lists record_book.compute makes; RECORDS' own copy of one of these is never shown (it takes a
# season in progress, or is measured another way: claude/RK1_RESULT_2026-12-21.md).
COMPUTED = ("most_points_in_loss", "fewest_points_in_win", "highest_matchup", "lowest_matchup",
            "best_season_record", "worst_season_record", "best_manager_season_fpweek",
            "worst_manager_season_fpweek", "best_manager_season_fppg", "worst_manager_season_fppg",
            "worst_game_minutes", "best_season_fppg", "most_consistent_player", "garbage_time_share",
            "best_rookie_season_fppg", "best_keeper_value") + PICK_POSITION_RECORDS


def _ctx(*bits) -> str:
    return DOT.join(b for b in bits if b)


def _wk(e) -> str:
    return f"Wk {int(e['week'])}" if e.get("week") is not None else ""


def _day_of(e) -> str:
    return day_text(date.fromisoformat(str(e["date"])[:10]))


def _n(v, one: str) -> str:
    return f"{int(v):,} {one}" + ("" if int(v) == 1 else "s")


def _mins(e) -> str:
    return f"{int(e['minutes'])} min" if e.get("minutes") is not None else ""


def _team_ctx(*more):
    return lambda e: _ctx(e["season"], _wk(e), *(f(e) for f in more))


def _team_day(*more):
    return lambda e: _ctx(e["season"], _wk(e), _day_of(e), *(f(e) for f in more))


def _p_week(*more):
    return lambda e: _ctx(e["manager"], e["season"], _wk(e), *(f(e) for f in more))


def _p_game(*more):
    return lambda e: _ctx(e["manager"], e["season"], _wk(e), _day_of(e), *(f(e) for f in more))


def _p_season(*more):
    return lambda e: _ctx(e["manager"], e["season"], *(f(e) for f in more))


def _points(k):
    return lambda e: f"{_d1(e[k])} points"


def _fppg(k):
    return lambda e: f"{_d1(e[k])} FPPG"


def _games(k="games"):
    return lambda e: _n(e[k], "game")


def _starters(e) -> str:
    return _n(e["starters"], "starter")


def _weeks(e) -> str:
    return _n(e["weeks"], "week")


def _finals(e) -> str:
    """Both teams' scores, the winner's first."""
    if e.get("winner_score") is None:
        return ""
    return f"{_d1(e['winner_score'])}{NDASH}{_d1(e['loser_score'])}"


def _slot(unit):
    """A pick against its slot: what he did and what his round usually gives."""
    a, b = ("fppg", "expected_fppg") if unit == "FPPG" else ("total_fp", "expected_total_fp")
    return lambda e: _ctx(e["manager"], e["season"], f"Round {int(e['round'])}",
                          f"{_d1(e[a])} {unit}, {_d1(e[b])} expected")


_VAL = {k: v for k, _l, _g, v, _w in RECORD_BOOK}


def _player(e):
    return e["player_name"]


def _duo(e):
    return f"{e['player1']} and {e['player2']}"


# key: (value, holder, context). The holder stands in bold; the context is one grey line.
SHOW = {
    "highest_weekly_score": (_VAL["highest_weekly_score"], _who_m, _team_ctx(_games(), _fppg("fppg"))),
    "lowest_weekly_score": (_VAL["lowest_weekly_score"], _who_m, _team_ctx(_games(), _fppg("fppg"))),
    "team_fppg_week_high": (_fppg("avg_fppg"), _who_m, _team_ctx(_games(), _points("total_fp"))),
    "team_fppg_week_low": (_fppg("avg_fppg"), _who_m, _team_ctx(_games(), _points("total_fp"))),
    "most_points_in_loss": (lambda e: _d1(e["score"]), _who_m,
                            _team_ctx(lambda e: f"{e['winner']} had {_d1(e['winner_score'])}")),
    "fewest_points_in_win": (lambda e: _d1(e["score"]), _who_m,
                             _team_ctx(lambda e: f"{e['loser']} had {_d1(e['loser_score'])}")),
    "biggest_blowout": (_VAL["biggest_blowout"], _who_wl, _team_ctx(_finals)),
    "closest_game": (_VAL["closest_game"], _who_wl, _team_ctx(_finals)),
    "highest_matchup": (lambda e: _d1(e["combined"]),
                        lambda e: f"{e['winner']} and {e['loser']}" if e["tied"] else _who_wl(e), _team_ctx(_finals)),
    "lowest_matchup": (lambda e: _d1(e["combined"]),
                       lambda e: f"{e['winner']} and {e['loser']}" if e["tied"] else _who_wl(e), _team_ctx(_finals)),
    "highest_daily_team_score": (_VAL["highest_daily_team_score"], _who_m, _team_day(_starters)),
    "best_daily_team_fppg": (_fppg("avg_fp"), _who_m, _team_day(_starters, _points("total_fp"))),
    "worst_daily_team_fppg": (_fppg("avg_fp"), _who_m, _team_day(_starters, _points("total_fp"))),
    "most_40plus_games_week": (lambda e: f"{int(e['count'])} of {int(e['total_games'])}", _who_m, _team_ctx()),
    "most_sub20_games_week": (lambda e: f"{int(e['count'])} of {int(e['total_games'])}", _who_m, _team_ctx()),
    "best_duo_week": (_VAL["best_duo_week"], _duo, _p_week()),
    "best_duo_day": (lambda e: _d1(e["combined_fp"]), _duo, _p_game()),
    "best_season_record": (_VAL["best_season_record"], _who_m, _team_ctx(_weeks, _points("points"))),
    "worst_season_record": (_VAL["best_season_record"], _who_m, _team_ctx(_weeks, _points("points"))),
    "longest_win_streak": (_VAL["longest_win_streak"], _who_m, _team_ctx()),
    "longest_loss_streak": (_VAL["longest_loss_streak"], _who_m, _team_ctx()),
    "best_manager_season": (_VAL["best_manager_season"], _who_m,
                            _team_ctx(_weeks, lambda e: f"{_d1(e['fppg_per_week'])} a week")),
    "best_manager_season_fpweek": (lambda e: _d1(e["fppg_per_week"]), _who_m, _team_ctx(_weeks, _points("total_fp"))),
    "worst_manager_season_fpweek": (lambda e: _d1(e["fppg_per_week"]), _who_m, _team_ctx(_weeks, _points("total_fp"))),
    "best_manager_season_fppg": (_fppg("fppg"), _who_m, _team_ctx(_weeks, _games())),
    "worst_manager_season_fppg": (_fppg("fppg"), _who_m, _team_ctx(_weeks, _games())),
    "best_duo_season": (_VAL["best_duo_season"], _duo, _p_season()),
    "highest_single_game": (_VAL["highest_single_game"], _player, _p_game(_mins)),
    "worst_game_minutes": (lambda e: _d1(e["fantasy_points"]), _player, _p_game(_mins)),
    "biggest_outperformance": (_VAL["biggest_outperformance"], _player,
                               _p_game(lambda e: f"{_d1(e['game_fp'])} on a {_d1(e['season_avg'])} average")),
    "most_fp_single_week": (_VAL["most_fp_single_week"], _player, _p_week(_games())),
    "best_fppg_single_week": (_VAL["best_fppg_single_week"], _player, _p_week(_games(), _points("weekly_fp"))),
    "best_season_total_fp": (_VAL["best_season_total_fp"], _player, _p_season(_games("gp"), _fppg("fppg"))),
    "best_season_fppg": (_VAL["best_season_fppg"], _player, _p_season(_games("gp"), _points("total_fp"))),
    "most_consistent_player": (lambda e: _d1(e["std_dev"]), _player, _p_season(_games("gp"), _fppg("avg_fp"))),
    "most_games_over_40": (_VAL["most_games_over_40"], _player, _p_season()),
    "most_games_under_20": (lambda e: f"{int(e['under_20_count'])} of {int(e['total_starts'])}", _player, _p_season()),
    "garbage_time_share": (lambda e: share1(100.0 * e["share"]), _player,
                           _p_season(lambda e: f"{int(e['under_15_count'])} of {_n(e['total_starts'], 'start')}")),
    "career_total_fp": (_VAL["career_total_fp"], _player,
                        lambda e: _ctx(e["manager"], _n(e["seasons"], "season"), _n(e["gp"], "game"))),
    "career_fppg": (_fppg("fppg"), _player,
                    lambda e: _ctx(e["manager"], _n(e["seasons"], "season"), _n(e["gp"], "game"))),
    "franchise_player": (_VAL["franchise_player"], _player,
                         lambda e: _ctx(e["manager"], _n(e["seasons"], "season"), _n(e["gp"], "game"))),
    "longest_player_tenure": (_VAL["longest_player_tenure"], _player,
                              lambda e: _ctx(e["manager"], f"{e['start_season']} to {e['end_season']}")),
    "best_rookie_single_game": (_VAL["best_rookie_single_game"], _player, _p_game(_mins)),
    "best_rookie_fantasy_week": (_VAL["best_rookie_fantasy_week"], _player, _p_week(_games())),
    "best_rookie_fppg_week": (_fppg("weekly_fppg"), _player, _p_week(_games(), _points("weekly_fp"))),
    "best_rookie_season_total_fp": (_VAL["best_rookie_season_total_fp"], _player,
                                    _p_season(_games("gp"), _fppg("fppg"))),
    "best_rookie_season_fppg": (_fppg("fppg"), _player, _p_season(_games("gp"), _points("total_fp"))),
    "biggest_draft_steal": (_VAL["biggest_draft_steal"], _player, _slot("FPPG")),
    "biggest_draft_bust": (_VAL["biggest_draft_bust"], _player, _slot("FPPG")),
    "biggest_draft_steal_totalfp": (lambda e: _signed1(e["delta"]), _player, _slot("points")),
    "biggest_draft_bust_totalfp": (lambda e: _signed1(e["delta"]), _player, _slot("points")),
    "best_keeper_value": (_VAL["best_keeper_value"], _player,
                          lambda e: _ctx(e["manager"], f"kept {_n(e['seasons_kept'], 'season')}",
                                         _n(e["gp"], "game"))),
}

# each card's InfoTip (for Nick's approval: claude/RK1_RESULT_2026-12-21.md)
RECORD_INFOS = {
    "Team week scores": "Every week since 2017-18, playoffs included. FPPG is points per start.",
    "Matchups": "Every matchup since 2017-18, playoffs included. Highest- and lowest-scoring add both teams' points.",
    "Team days": "Starters who played. The per-game days need at least five of them.",
    "Inside the week": "Starts only. A blunder is a bench game you could have started. A duo is a team's two top "
                       "scorers.",
    "Team season results": "Best and worst go by regular-season winning percentage, then points, finished seasons "
                           "only. Streaks count every week, playoffs included.",
    "Team season scoring": "Every week of a season counts, playoffs included. Totals take this season as it runs; "
                           "averages wait until it's over.",
    "Team season lineups": "Every week of a season, playoffs included. Dead start: a starter who didn't play. Starts "
                           "lost: missed games he'd have started. Points lost: what they'd have added. Rates wait "
                           "until a season is over.",
    "Team season injuries": "Every week of a season, playoffs included. Games out: missed games plus the games "
                            "players in an IL slot didn't play. Out rate: games out as a share of all its players' games, once a season is over.",
    "Team season luck": "Finished seasons only. Luck: wins above what the team would have playing everyone every "
                        "week. Opponents: their points above their own average. Both are the regular season. "
                        "Steadiest: the smallest swing from week to week, playoffs included.",
    "Player games": f"Starts only. The worst game needs {RB.WORST_MIN_MINUTES} minutes. His average is his season with "
                    "that manager, 10 starts or more.",
    "Player weeks": "Starts only. Per game needs three starts.",
    "Player seasons": "Starts only. Per game, consistency and garbage time need 30 starts and a finished season. "
                      "Consistency is his typical swing from game to game. Garbage time is the share of his starts "
                      f"under {float(RB.GARBAGE_UNDER):.1f} points.",
    "Player careers": "Points in starts since 2017-18, any manager unless it says one.",
    "Rookies": "Starts in his first NBA season. Per game needs three starts in a week, 30 in a season, and the "
               "season finished.",
    "Draft": "A pick's regular season for the manager who drafted him, against what his round usually gives: 20 "
             "starts or more, finished seasons, 2024-25 on. Best keeper: his points in the seasons he was kept.",
    "Pickups and trades": "The awards' own measures, finished seasons only. " + PAR_TIP,
}


def record_book_inputs(base, data, inp: dict, echo=print) -> dict:
    """record_book.compute over this run's files, softly: a file that can't be
    read costs the lists that need it, never the League tab. The log is
    team_stats.history_rows' (read once a process: Team > Stats reads the same)."""
    from .. import draft_values, team_stats as ts
    from ..data_loader import league_rule
    base, season = Path(base), inp["season"]
    week = int(inp.get("records_week") or 0)
    try:
        hist = ts.history_rows(base)
        past = [r for s in sorted(hist) if s != season for r in hist[s]]
        current = list(ts.season_from_data(data).rows)
        errors: Dict[str, str] = {}

        def soft(what, fn, other):
            try:
                return fn()
            except Exception as e:                   # noqa: BLE001 -- the lists that need it say so
                errors[what] = f"{type(e).__name__}: {e}".splitlines()[0][:200]
                return other

        def none(_r):
            raise RB.RecordBookError("no minutes on this run")
        mins = soft("minutes played", lambda: RB.minutes_finder(base, season), none)
        rb = RB.compute(
            past=past, current=current, season=season, week=week, over=season_over(inp),
            finals=finals(inp, week_results(inp)), standings=inp["all_standings"],
            drafts=list(inp["all_drafts"]) + [dict(p, season=season) for p in inp["draft_current"].get("picks") or []],
            pick_values=soft("draft round values", lambda: draft_values.load(base), None),
            rookies=soft("rookie seasons", lambda: _json(base / "config" / "ROOKIE_SEASONS.json"), {}),
            minutes_of=mins, regular_through=lambda s: _reg_through(inp, s),
            tie_value=float(league_rule("tiebreaker_rules", "tie_win_value")))
        rb["details"] = soft("game details", lambda: RB.with_details(inp["records_alltime"], past + current, mins), {})
        rb["errors"].update(errors)
    except Exception as e:                           # noqa: BLE001 -- the stored lists still show
        rb = {"lists": {}, "before": {}, "details": {},
              "errors": {"the lists from the league log": f"{type(e).__name__}: {e}".splitlines()[0][:300]}}
    for k, why in rb["errors"].items():
        echo(f"RECORD BOOK: {k} left out (the rest shows): {why}")
    return rb


def season_over(inp: dict) -> bool:
    """This season is finished: its last scheduled week is recorded."""
    wks = [int(w["week"]) for w in inp["weeks"]]
    return bool(wks) and int(inp.get("records_week") or 0) >= max(wks)


def with_record_book(inp: dict, rb: dict) -> dict:
    """inp with the record book's own lists in "records_alltime" (a new dict:
    RECORDS' is never touched), so History > Records and the manager cards read
    one list: each COMPUTED list as computed, and gone when it failed; the
    player games with their minutes; and every difference taken from its parts
    as printed (DEC1): a margin, a game over an average, a pick against its slot."""
    from .text import printed1
    at = dict(inp["records_alltime"])
    at.update(rb.get("details") or {})
    for k in COMPUTED:
        at.pop(f"{k}_top10", None)
        if rb["lists"].get(k):
            at[f"{k}_top10"] = [dict(e) for e in rb["lists"][k]]

    def gap(key, a, b):
        if isinstance(at.get(f"{key}_top10"), list):
            at[f"{key}_top10"] = [dict(e, delta=round(printed1(e[a]) - printed1(e[b]), 1)) if a in e and b in e else e
                                  for e in at[f"{key}_top10"]]
    gap("biggest_outperformance", "game_fp", "season_avg")
    for k in PICK_POSITION_RECORDS:
        gap(k, *(("total_fp", "expected_total_fp") if k.endswith("_totalfp") else ("fppg", "expected_fppg")))
    idx = _match_index(inp, week_results(inp))
    for k in ("biggest_blowout", "closest_game"):
        if isinstance(at.get(f"{k}_top10"), list):
            at[f"{k}_top10"] = [_with_finals(e, idx) for e in at[f"{k}_top10"]]
    return dict(inp, records_alltime=at, record_book=rb)


def _with_finals(e: dict, idx: dict) -> dict:
    from .text import printed1
    g = idx.get((e.get("season"), int(e["week"]), e.get("winner")))
    if g is None:
        return e
    a, _b, sa, sb = g
    w, l = (sa, sb) if a == e["winner"] else (sb, sa)
    return dict(e, winner_score=w, loser_score=l, margin=round(printed1(w) - printed1(l), 1))


def finals(inp: dict, results: dict) -> list:
    """Every final once: (season, week, a, b, score a, score b)."""
    out = [(r["season"], int(r["week"]), r["manager_a"], r["manager_b"], float(r["score_a"]), float(r["score_b"]))
           for r in inp["all_matchups"] if r["season"] != inp["season"]]
    return out + [(inp["season"], int(w), a, b, sa, sb) for w, rows in results.items() for a, b, sa, sb, _o in rows]


def _match_index(inp: dict, results: dict) -> dict:
    """{(season, week, manager): (a, b, sa, sb)}: every game's final, the
    data era from all_matchups and this season from RECORDS."""
    out = {}
    for r in inp["all_matchups"]:
        t = (r["manager_a"], r["manager_b"], float(r["score_a"]), float(r["score_b"]))
        out[(r["season"], int(r["week"]), r["manager_a"])] = t
        out[(r["season"], int(r["week"]), r["manager_b"])] = t
    for w, rows in results.items():
        for a, b, sa, sb, _o in rows:
            out[(inp["season"], w, a)] = (a, b, sa, sb)
            out[(inp["season"], w, b)] = (a, b, sa, sb)
    return out


def _game_tip(e: dict, idx: dict) -> Optional[dict]:
    from .text import printed1
    s, w = e.get("season"), e.get("week")
    m = e.get("manager") or e.get("winner")
    if not s or w is None or not m or (s, int(w), m) not in idx:
        return None
    a, b, sa, sb = idx[(s, int(w), m)]
    if sa == sb:
        res = "tied"
    else:
        win = a if sa > sb else b
        res = f"{win} won by {_d1(abs(printed1(sa) - printed1(sb)))}"       # the gap of the printed scores
    head = f"{s}{DOT}Week {int(w)}" + (f"{DOT}{day_text(date.fromisoformat(str(e['date'])[:10]))}" if e.get("date") else "")
    return {"h": head, "b": f"{a} {_d1(sa)}{DOT}{b} {_d1(sb)}", "f": res}


def _named(key: str, rows: list) -> dict:
    label, name, _k = RB.LISTS[key]
    return {"key": key, "label": label, "name": name, "rows": rows}


def alltime_lists(inp: dict) -> list:
    """4c7 D: Records' "Best pickup" and "Most lopsided trade", the awards'
    own measures over every past season (AWARDS_PAST alltime: top 10). No
    file: no lists (the Awards note says why)."""
    blob = inp.get("awards_past")
    if blob is None:
        return []
    out = []
    rows = []
    for i, r in enumerate(blob["alltime"]["pickup"], 1):
        rows.append({"rank": str(i), "value": _d1(r["value"]) + " PAR", "who": r["label"],
                     "ctx": f"{r['m']}{DOT}{r['season']}{DOT}added {md_text(date.fromisoformat(str(r['add_day'])[:10]))}",
                     "card": _slug(r["player"]), "player": r["player"], "new": False,
                     "tip": {"h": f"{r['label']}, {r['season']}", "b": hub_words(r["shown"]), "f": hub_words(r["sub"])}})
    if rows:
        out.append(_named("best_pickup", rows))
    rows = []
    for i, r in enumerate(blob["alltime"]["trade"], 1):
        rows.append({"rank": str(i), "value": _d1(r["value"]) + " PAR gap", "who": _trade_label(r["label"]),
                     "ctx": f"{r['season']}{DOT}{hub_words(r['shown'])}", "card": None, "player": "", "new": False,
                     "tip": {"h": f"{_trade_label(r['label'])}, {r['season']}", "b": _past_sub("trade", r),
                             "f": "Each side's PAR in its own starts after the trade, plus its picks (est.)"}})
    if rows:
        out.append(_named("lopsided_trade", rows))
    return out


def _new_flags(inp: dict, key: str, top: list) -> list:
    """Which of a list's entries are new in the latest recorded week."""
    kind, season, week = RB.kind(key), inp["season"], int(inp.get("records_week") or 0)
    if not week or kind in ("average", "past"):
        return [False] * len(top)
    if kind == "week":
        return RB.new_in_week(top, season, week)
    if kind == "final":
        return [season_over(inp) and e.get("season") == season for e in top]
    before = ((inp.get("record_book") or {}).get("before") or {}).get(key)
    if before is None:                               # named in the record book's errors
        return [False] * len(top)
    return RB.new_since(top, before, RB.HOLDER[key])


def records(inp: dict, results: dict) -> dict:
    """League > History > Records (RK1): the lists by section and card, each
    entry with its holder, context and value; the "New in the record book"
    card; the awards' tiles. team_stats' season counts join later
    (team_stats_parts.add_history_group). A list that can't be shown is left
    out and named in "skipped"."""
    from .. import draft_history as DH
    at = inp["records_alltime"]
    idx = _match_index(inp, results)
    season, week = inp["season"], inp.get("records_week")
    over = season_over(inp)
    errors = (inp.get("record_book") or {"errors": {"the lists from the league log": "not computed"}})["errors"]
    skipped = [f"{RB.LISTS[k][1] if k in RB.LISTS else k}: {why}" for k, why in errors.items()]
    lists = []
    for key, (val, who, ctx) in SHOW.items():
        top = at.get(f"{key}_top10")
        if key in PICK_POSITION_RECORDS and isinstance(top, list):
            # H56: a record measured against the pick's slot counts only seasons
            # whose pick order is trusted (an entry from a punted season is never shown)
            top = [e for e in top if DH.order_trusted(e["season"])]
        if not isinstance(top, list) or not top:
            if key not in errors:
                skipped.append(f"{RB.LISTS[key][1]}: no entry ({'the league log' if key in COMPUTED else 'RECORDS.json'})")
            continue
        try:
            rows = []
            for i, (e, new) in enumerate(zip(top, _new_flags(inp, key, top)), 1):
                player = e.get("player_name") or ""
                live = RB.kind(key) == "running" and e.get("season") == season and not over
                rows.append({"rank": str(i), "value": val(e), "who": who(e),
                             "ctx": ctx(dict(e, season=f"{season} so far") if live else e),
                             "card": _slug(player) if player else None, "player": player, "tip": _game_tip(e, idx),
                             "new": bool(new)})
        except (KeyError, TypeError, ValueError) as ex:
            skipped.append(f"{RB.LISTS[key][1]}: row {len(rows) + 1}: {type(ex).__name__} {ex}")
            continue
        lists.append(_named(key, rows))
    lists += alltime_lists(inp)
    out = {"sections": [list(x) for x in RB.SECTIONS], "infos": dict(RECORD_INFOS), "season": season,
           "week": int(week) if week else None, "groups": [{"lists": lists}], "new": None, "skipped": skipped,
           "award_tiles": award_tiles(inp),
           "award_note": ("The awards' best seasons, 2017-18 to 2025-26. Tap a tile."      # HC1 L18
                          if inp.get("awards_past") is not None else (inp.get("awards_past_error") or "")),
           # HC1 L14
           "note": (f"2017-18 on, through Week {week}. Tap a record for its top ten." if week else
                    "2017-18 on. Tap a record for its top ten.")}
    return RB.arrange(out)


# =============================================================================
# History: the stored grades (R3), formatted only
# =============================================================================

GRADES_ERROR = "Grades couldn\u2019t load."
PENDING = "Graded after the season"


def _letter(x: str) -> dict:
    from .box_parts import grade_cls
    return {"letter": x, "cls": grade_cls(x)}


def _pct(x: Optional[float]) -> dict:
    """{"t", "dir"}: a signed whole percent, its colour by the printed value."""
    from ..grades import pct_text
    if x is None:
        return {"t": DASH, "dir": ""}
    t = pct_text(x)
    return {"t": t, "dir": "up" if t[0] == "+" else "down" if t[0] == MINUS else "flat"}


def _kept(p: dict) -> str:
    if p["kept"] is None:
        return "Pending"
    if not p["kept"]:
        return "No"
    by = "" if p["kept_by"] == p["manager"] else f" by {p['kept_by']}"
    return f"Kept{by}{DOT}R{p['keeper_round']}"


def graded(inp: dict) -> tuple:
    """({"picks": {(season, pick number): pick}, "drafts": {season: [manager
    drafts, best first]}, "trades": {key: trade}, "proj": {season: {player:
    row}}} or None, the page's error line or "")."""
    obj = inp.get("grades")
    if inp.get("grades_error"):
        return None, GRADES_ERROR
    if obj is None:
        return None, ""
    picks = {(p["season"], int(p["pick_number"])): p for p in obj["picks"]}
    drafts: dict = {}
    for m in sorted(obj["managers"], key=lambda m: (-m["pct"], m["manager"])):
        drafts.setdefault(m["season"], []).append(m)
    return {"picks": picks, "drafts": drafts, "trades": {t["key"]: t for t in obj["trades"]},
            "proj": obj["vs_projection"]}, ""


def _grade_cells(p: dict) -> dict:
    """One graded pick's cells."""
    return {**_letter(p["letter"]), "points": _int(p["points"]), "games": str(int(p["games"])),
            "vs_slot": _pct(p["vs_slot"]), "kept": _kept(p)}


# =============================================================================
# History: the draft, OVR then and later
# =============================================================================

def draft(inp: dict) -> dict:
    """History > Draft. H56 (Nick, 11-20): a season whose pick order is
    trusted (2024-25 on, and this season) keeps its numbered picks; a punted
    season shows each team's draft class, keepers apart, by OVR then (best
    first, ties by name), with no pick numbers or rounds; a dropped season
    (2018-19) shows only its note. R3: a graded draft's picks carry their
    grade cells ("g"; a keeper's is None) and the season its managers' cards;
    "proj" is Vs projection, this season's from its daily points so far, a
    graded one's as stored (a dash before 2026-27)."""
    from .. import draft_history as DH
    grades, grades_error = graded(inp)
    so_far = inp.get("projection")
    cur = inp["season"]
    cache = inp["draft_ovr"]
    seasons = []
    rows_in = DH.apply_rule(inp["all_drafts"])        # idempotent: gather() already applied it
    by_season = DH.by_season(rows_in)
    cd = inp["draft_current"]
    if cd.get("season") != cur:
        raise LeagueError(f"config/DRAFT_PICKS_CURRENT.json is {cd.get('season')}, not {cur}")
    if not DH.order_trusted(cur):
        raise LeagueError(f"this season ({cur}) is before draft_history.order_trusted_from")
    by_season[cur] = list(cd["picks"])
    first = min(by_season) if by_season else cur
    dropped = [s for s in DH.rules()["drafts_dropped"] if s >= first and s not in by_season]
    for s in sorted(list(by_season) + dropped, reverse=True):
        if s in dropped:
            seasons.append({"season": s, "later_label": "", "meta": "", "picks": "0", "drafted": "",
                            "rows": [], "mode": "dropped", "order_note": DH.DROPPED_NOTE})
            continue
        trusted = DH.order_trusted(s)
        if trusted:
            picks = sorted(by_season[s], key=lambda x: int(x["pick_number"]))
        else:
            picks = list(by_season[s])
        if s == cur:
            lt = inp["live_then"]
            then_of = (lambda name, m=None: (tuple(lt["players"].get(name) or (None, "not in the draft")) + ("open",))[:3]) \
                if lt else (lambda name, m=None: (None, "this season's opening-day OVR could not be computed: "
                                                  + (inp["live_error"] or "unknown"), "open"))
            now = inp["now_ovr"]

            def later_of(name, m=None):
                if now is None:
                    return None, "today's ratings failed: " + (inp["ratings_error"] or "unknown")
                if name in now:
                    v = now[name]
                    return v, None if v is not None else "no OVR today"
                return None, "not rated today: on no roster and not on the Players tab"
            later_label = "Now"
            open_day = lt["open"] if lt else None
        else:
            ent = ((cache or {}).get("seasons") or {}).get(s)
            if ent is None:
                later_of = (lambda name, m=None, s=s: (None, f"not computed: data/historical/DRAFT_OVR.json has "
                                                             f"no {s} (python scripts/build_draft_ovr.py)"))
                then_of = (lambda name, m=None, f=later_of: f(name) + ("open",))
            else:
                # joined on (manager, player), never on Yahoo's pick number
                look = {(x["manager"], x["player"]): x for x in ent["picks"]}

                def then_of(name, m=None, look=look):
                    x = look.get((m, name))
                    return (x["then"], x["then_reason"], x.get("then_point", "open")) if x else \
                        (None, "not in the cache", "open")

                def later_of(name, m=None, look=look):
                    x = look.get((m, name))
                    return (x["later"], x["later_reason"]) if x else (None, "not in the cache")
            later_label = "Deadline"
            open_day = ent["open"] if ent else None
        built = []
        slots = {id(p): q["slot"] for p, q in zip(picks, DH.with_slots(picks))} if trusted else {}
        for p in picks:
            name = p["player_name"]
            t, tr, tp = then_of(name, p["manager"])
            n, nr = later_of(name, p["manager"])
            if t is not None and n is not None:
                k = int(n) - int(t)
                chg, d = ((f"{UP}{k}", "up") if k > 0 else (f"{DOWN}{-k}", "down") if k < 0 else (NDASH, "flat"))
            else:
                chg, d = "", "none"
            built.append({"pick": slots[id(p)] if trusted else "",
                          "overall": str(int(p["pick_number"])) if trusted else "",
                          "m": p["manager"], "player": name, "card": _slug(name), "keeper": bool(p.get("is_keeper")),
                          "then": (str(t) + (" (Wk 2)" if tp == "week2" else "")) if t is not None else DASH,
                          "then_why": tr or "",
                          "later": str(n) if n is not None else DASH, "later_why": nr or "",
                          "chg": chg, "dir": d, "_t": t})
        if not trusted:
            # each team's class: drafted first, then keepers; best OVR then first, ties by name
            built.sort(key=lambda r: (r["m"], r["keeper"], r["_t"] is None, -(r["_t"] or 0), r["player"]))
        rows = [{k: v for k, v in r.items() if k != "_t"} for r in built]
        is_graded = bool(grades) and s in grades["drafts"]
        proj_of = None
        if s == cur and so_far is not None:
            proj_of = so_far
        elif is_graded:
            proj_of = grades["proj"][s].get
        if is_graded:
            for p, r in zip(picks, rows):
                g = grades["picks"].get((s, int(p["pick_number"])))
                r["g"] = _grade_cells(g) if g else None
        if proj_of is not None:
            for r in rows:
                r["proj"] = _pct((proj_of(r["player"]) or {}).get("pct"))
        counts: dict = {}
        for p in picks:
            if not p.get("is_keeper"):
                counts[p["manager"]] = counts.get(p["manager"], 0) + 1
        seasons.append({"season": s, "later_label": later_label,
                        "meta": f"opening day {_day(open_day)}" if open_day else "opening day not computed",
                        "graded": is_graded,
                        "cards": [{"m": m["manager"], **_letter(m["letter"]), "line": m["line"],
                                   "chips": [c["text"] for c in m["chips"]]}
                                  for m in (grades["drafts"][s] if is_graded else [])],
                        "proj": None if proj_of is None else ("so far" if s == cur and so_far.so_far else ""),
                        "picks": str(len(picks)),
                        "drafted": DOT.join(f"{m} {counts[m]}" for m in sorted(counts)), "rows": rows,
                        "mode": "order" if trusted else "by_team",
                        "order_note": "" if trusted else DH.PUNTED_NOTE})
    # HC1 L19: OVR then and Later are the draft InfoTip's; R3: "K = a keeper" is each card's last line
    return {"seasons": seasons, "default": cur, "grades_error": grades_error}


# =============================================================================
# History: trades
# =============================================================================

def _day(iso: str) -> str:
    """A day in text: 'Mon Dec 14' (text.day_text, the hub's one date form)."""
    return day_text(date.fromisoformat(iso))


def _trade_date(t: dict, season: str) -> tuple:
    """(sort key ISO, the label): 'Wed Jan 14, 2026', or a range's days."""
    from ..keeper_history import trade_dates
    first, last = trade_dates(t.get("date"), season)
    a = date.fromisoformat(first)
    if first == last:
        return first, f"{_day(first)}, {a.year}"
    b = date.fromisoformat(last)
    return first, f"{span_text(a, b)}, {b.year}"


def _became(inp: dict):
    """H56 s.4.2: what a traded pick became, from the trusted drafts (this one included)."""
    from .. import draft_history as DH, trade_picks as TP
    rows = DH.apply_rule(inp["all_drafts"])
    d = {s: DH.order(s, rows) for s in {p["season"] for p in rows} if DH.order_trusted(s)}
    cd = inp.get("draft_current") or {}
    if cd.get("season") and cd.get("picks"):
        d[cd["season"]] = [dict(p, season=cd["season"]) for p in cd["picks"]]
    return TP.Became(d)


def trades(inp: dict) -> dict:
    """History > Trades. R3: a past trade's sides carry their stored grade
    (letter, line, chips); this season's say they are graded after it."""
    from .. import trade_picks as TP
    from ..grades import trade_key
    became = _became(inp)
    grades, grades_error = graded(inp)
    items, missing = [], 0
    for t in list(inp["all_trades"]) + list(inp["trades_now"]):
        for k in ("season", "date", "trader_manager", "tradee_manager", "players"):
            if t.get(k) is None:
                raise LeagueError(f"a trade lacks {k}: {json.dumps(t)[:120]}")
        a, b = t["trader_manager"], t["tradee_manager"]
        got = {a: [], b: []}
        for mv in t["players"]:
            if mv["to_manager"] not in got or mv["from_manager"] not in got:
                raise LeagueError(f"a {t['season']} trade moves {mv['player_name']} outside its two managers")
            got[mv["to_manager"]].append({"t": mv["player_name"], "card": _slug(mv["player_name"])})
        if "draft_picks" in t:                       # H56: Yahoo's picks (and the chat's), structured
            for p in t["draft_picks"]:
                if p["to_manager"] not in got or p["from_manager"] not in got:
                    raise LeagueError(f"a {t['season']} trade's pick moves outside its two managers")
                got[p["to_manager"]].append({"t": TP.show(p, became), "card": None})
        else:                                        # this season's, from config/TRADES.json labels
            for sender, lst in (t.get("picks") or {}).items():
                if sender not in got:
                    raise LeagueError(f"a {t['season']} trade's picks name {sender}, not one of its managers")
                other = b if sender == a else a
                got[other] += [{"t": str(x), "card": None} for x in lst]
        key, label = _trade_date(t, t["season"])
        it = {"key": key, "date": label, "season": t["season"], "ms": [a, b],
              "sides": [{"m": m, "gets": got[m], "grade": None} for m in (a, b)], "status": ""}
        if grades and t["season"] == inp.get("season"):
            it["status"] = PENDING
        elif grades:
            g = grades["trades"].get(trade_key(t))
            if g is None:
                it["status"] = "Not graded"
                missing += 1
            else:
                for sd in it["sides"]:
                    x = g["sides"][sd["m"]]
                    sd["grade"] = {**_letter(x["letter"]), "line": x["line"], "chips": [c["text"] for c in x["chips"]]}
        rev = t.get("draft_picks_reversed") or []
        if rev:                                      # a ruling took picks Yahoo records off this trade
            it["ruling"] = (f"{' and '.join(TP.pick_label(p) for p in rev)} "                    # HC1 L21
                            f"{'were' if len(rev) > 1 else 'was'} reversed outside Yahoo.")
        items.append(it)
    if missing:
        print(f"HISTORY GRADES: {missing} past trade(s) not in GRADES.json (python scripts/build_grades.py)")
    items.sort(key=lambda x: x["key"], reverse=True)
    for x in items:
        x.pop("key")
    return {"items": items, "count": str(len(items)), "current": inp.get("season") or "",
            "graded": bool(grades), "grades_error": grades_error,
            # HC1 L20
            "note": ("Every trade, newest first. A pick is named by its original owner, year and round; \u2192 "
                     "shows the player it became."),
            "empty": "No trade on record."}


# =============================================================================
# build
# =============================================================================

def build(inp: dict) -> tuple:
    """(league, history) from gather()'s inputs. RAISES LeagueError."""
    from ..league_clock import league_tz
    from . import money_view
    tz = league_tz()
    for m in inp["managers"]:
        if m not in inp["teams"]:
            raise LeagueError(f"no team mark for {m}")
    res = week_results(inp)
    league = {"segs": [list(x) for x in SEGS], "chips": [list(x) for x in CHIPS],
              "standings": standings(inp, res), "chart": chart(inp, res, tz), "power": power_history(inp),
              "races": {k: chart(inp, res, tz, k) for k, _tab, _w in RACES if k != "title"},     # HL1
              "awards": awards(inp), "archive": archive(inp),
              # MV1: League > Money, soft (its own one-line error; the run row names it)
              "money": money_view.build_soft(inp.get("latest"), list(inp["managers"]))}
    from .bets_view import build_soft as _bets                # BT1: League > Money's bets (D, E, F), soft
    league["money"]["bets"] = _bets(inp)
    history = {"chips": [list(x) for x in CHIPS], "champions": champions(inp), "alltime": alltime(inp, res),
               "h2h": h2h(inp, res), "records": records(inp, res), "draft": draft(inp), "trades": trades(inp),
               # 4c6: Awards' Past winners ride in the side file with the rest of the history
               # (static public history: off the payload's 400 KB); the Awards part reads them
               "awards_past": awards_past(inp)}
    return league, history
