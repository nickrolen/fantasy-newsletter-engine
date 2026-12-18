"""
il_watch.py -- IW1 (Nick, 12-18: "lets have the nightly check for mid-week IL changes in the future, so I am notified
of them and can make sure the wrongly activated player stays on the bench for the rest of the matchup"). THE ONE
DEFINITION OF THE MID-WEEK IL CHECK.

THE RULE (claude/LEAGUE_RULES.md, rules 4, 5 and 9): IL slots change only in the week's window, the Monday the fantasy
week starts (weeks 7 and 17 are 14 days with one window; their middle Monday is not one). After a mid-week IL change
the player brought up from IL stays on the bench, scoring nothing, until the next window; the player sent down stays
where he is. Yahoo can't undo the change, so the commissioner benches him by hand and tells the manager.

WHAT IS FLAGGED (check):
  1. A MID-WEEK IL CHANGE: an IL step (hub_moves.il_steps: a player into or out of an IL slot, from Yahoo's own daily
     lineups, and today's live IL slots) on a day that isn't a window day. The window test is hub_moves.
     window_il_steps, the feed's own: a step is mid-week exactly when the feed leaves it out. Never a second copy.
  2. THE BENCHED PLAYER STARTED ANYWAY: each day of the same fantasy week, from the change on, that the lineup log has
     the player brought up in a starting slot (data_loader.STARTER_SLOTS; BN and IL are not starts). A slot the log
     has that is none of starting, bench or IL RAISES.
One issue per team and player per week: the player brought up (or, a change that only sent players down, each player
sent down). Its title names the day of the change and stays the same all week, so the issue flow (scripts/
returns_issue.py: deduped by title) opens it once; a later night's start is the same issue's comment ("starts_line").
A second mid-week change of the same player in the same week is folded into the first's issue ("again").

WHICH WEEKS: the week of the last day the log has (yesterday, the league clock) and today's week. So Monday's
nightly still sees the week that ended on Sunday (a Sunday start is reported), and the issue closes the night after
the next window (it is no longer listed). Never an issue for an earlier week: those are ruled
(LEAGUE_RULES "Rulings on the record").

NOT FLAGGED: a step on the window day; an early window move (Nick, 12-18; _early_window_move: the night before a
window day, seen once the day is over, the player brought up not started that day); the commissioner's own bench move (a starting slot to BN is no IL step: the
lineup log shows it as a day the player didn't start). A step the schedule can't place in a fantasy week RAISES
(IlWatchError): never guessed. The nightly turns a raise into one issue of its own (FAILED_TITLE), never a stopped run.

check() is pure (no I/O); read_inputs() reads what it needs from the league folder.
"""

from __future__ import annotations

from datetime import date, timedelta

KIND = "il-midweek"                     # an issue of the check
FAILED_KIND = "il-midweek-failed"       # the check itself raised (nightly)
FAILED_TITLE = "The mid-week IL check failed"
TITLE_PREFIX = "Mid-week IL change: "
RULE_LINE = ("Rule 5: IL slots change only in the Monday window. After a mid-week change, the player brought up from IL "
             "stays on the bench, scoring nothing, until the next window; the player sent down stays where he is.")


class IlWatchError(RuntimeError):
    """The check can't be made (a step in no fantasy week, a slot it doesn't know); the reason is named."""


def _day(d: date) -> str:
    from .flag_cards import day_text                 # "Fri 12-18": the cards' own
    return day_text(d)


def _names(xs) -> str:
    xs = list(xs)
    return xs[0] if len(xs) == 1 else ", ".join(xs[:-1]) + " and " + xs[-1]


def _week_of(schedule: dict, d: date) -> int:
    from .transaction_log import week_containing
    w = week_containing(schedule, d)
    if w is None:
        raise IlWatchError(f"an IL step on {d.isoformat()} is in no fantasy week of config/SCHEDULE.json: "
                           "it can't be told whether it was made in a window")
    return w


def _slot_kind(slot) -> str:
    from .data_loader import BENCH_SLOTS, IL_SLOTS, STARTER_SLOTS
    s = str(slot).upper()
    if s in STARTER_SLOTS:
        return "start"
    if s in BENCH_SLOTS:
        return "bench"
    if s in IL_SLOTS:
        return "il"
    raise IlWatchError(f"lineup slot {slot!r} is none of starting {STARTER_SLOTS}, bench {BENCH_SLOTS} or IL "
                       f"{IL_SLOTS}: data_loader's slot lists must name it")


def watched_weeks(schedule: dict, today: date) -> set:
    """The weeks the check reports on: yesterday's (the last day the log has) and today's."""
    from .transaction_log import week_containing
    return {w for w in (week_containing(schedule, today - timedelta(days=1)), week_containing(schedule, today))
            if w is not None}


def check(steps, lineups, schedule: dict, today: date) -> list:
    """The issues (the module docstring), in the order of their days. steps: hub_moves.il_steps's list; lineups: the
    LINEUPS rows (dicts with date, manager, player_name, slot); schedule: config/SCHEDULE.json; today: the league
    clock's date. Each issue: {"kind", "manager", "player", "week", "day", "brought_up", "sent_down", "again",
    "starts": [{"day", "slot"}], "logged_through", "title", "starts_line", "body"}. RAISES IlWatchError."""
    from .data_loader import PlayerIndex
    from .hub_moves import _weeks, window_il_steps
    weeks = _weeks(schedule)
    in_window = {id(s) for s in window_il_steps(steps, schedule)}
    # every step is placed (a step in no week raises), then the window's are left out
    groups: dict = {}
    for s in steps:
        w = _week_of(schedule, s["day"])
        if id(s) in in_window:
            continue
        g = groups.setdefault((w, s["day"], s["manager"]), {"up": [], "down": []})
        g["up" if s["to"] == "active" else "down"].append(s["player"])
    watch = watched_weeks(schedule, today)
    early = early_window_rule()
    # the lineup log: {manager: {day: {player: slot}}}
    log: dict = {}
    for r in lineups:
        log.setdefault(str(r["manager"]), {}).setdefault(date.fromisoformat(str(r["date"])[:10]), {})[
            str(r["player_name"])] = r["slot"]
    issues: dict = {}
    for (w, d, m), g in sorted(groups.items(), key=lambda kv: (kv[0][1], kv[0][2])):
        if w not in watch:
            continue
        start, end = weeks[w]
        nxt = weeks.get(w + 1, (None, None))[0]
        subjects = [(p, True) for p in sorted(g["up"])] or [(p, False) for p in sorted(g["down"])]
        for p, up in subjects:
            key = (w, m, p, up)
            same = next((k for k in issues if k[0] == w and k[1] == m and k[3] == up
                         and PlayerIndex({k[2]: True}).get(p) is not None), None)
            if same is not None:
                issues[same]["again"].append(d.isoformat())
                continue
            issues[key] = {"kind": KIND, "manager": m, "player": p, "week": w, "day": d.isoformat(),
                           "brought_up": up, "sent_down": sorted(g["down"]) if up else [p], "again": [],
                           "week_end": end.isoformat(), "next_window": nxt.isoformat() if nxt else None}
    out = []
    for it in issues.values():
        d, end = date.fromisoformat(it["day"]), date.fromisoformat(it["week_end"])
        days = log.get(it["manager"]) or {}
        it["starts"], seen = [], [x for x in sorted(days) if d <= x <= end]
        if it["brought_up"]:
            for x in seen:
                who = PlayerIndex(days[x])
                hit = who.canonical(it["player"])
                if hit is None:
                    continue                             # not on his roster that day (dropped or traded)
                slot = dict.__getitem__(who, hit)
                if _slot_kind(slot) == "start":
                    it["starts"].append({"day": x.isoformat(), "slot": str(slot).upper()})
        it["logged_through"] = seen[-1].isoformat() if seen else None
        if early and _early_window_move(it, weeks, today):
            continue
        _words(it, today)
        out.append(it)
    return out


def early_window_rule() -> bool:
    """Rule 5's early window (Nick, 12-18; config roster_moves.il_early_window, required): "night_before" or "none"."""
    from .data_loader import league_rule
    v = league_rule("roster_moves", "il_early_window")
    if v not in ("night_before", "none"):
        raise IlWatchError(f"roster_moves.il_early_window must be \"night_before\" or \"none\", not {v!r}")
    return v == "night_before"


def _early_window_move(it: dict, weeks: dict, today: date) -> bool:
    """Nick, 12-18: a change on the night before a window day, after that day's last game has started, is an early
    window move (making his IL slots valid for 12:01 AM). The daily lineups carry no time of day, so it is read from
    what can be seen: the change is on the day before a week's first day, that day is over (today is later: the
    nightly, not the afternoon run before the first tip, which still flags it), and the player brought up did not
    start that day (a change before the last tip that let him score is still a violation)."""
    d = date.fromisoformat(it["day"])
    if not any(start == d + timedelta(days=1) for start, _ in weeks.values()) or d >= today:
        return False
    return not (it["brought_up"] and any(s["day"] == it["day"] for s in it["starts"]))


def _words(it: dict, today: date) -> None:
    """The issue's title, its starts line and its body, in place."""
    m, p, w = it["manager"], it["player"], it["week"]
    d, end = date.fromisoformat(it["day"]), date.fromisoformat(it["week_end"])
    nxt = date.fromisoformat(it["next_window"]) if it["next_window"] else None
    down = [x for x in it["sent_down"] if x != p] if it["brought_up"] else []
    if it["brought_up"]:
        it["title"] = (f"{TITLE_PREFIX}{m} activated {p} on {_day(d)}"
                       + (f" ({_names(down)} to IL)" if down else ""))
        what = f"{m} took {p} off IL on {_day(d)}" + (f" and put {_names(down)} on IL" if down else "") + "."
    else:
        it["title"] = f"{TITLE_PREFIX}{m} put {p} on IL on {_day(d)}"
        what = f"{m} put {p} on IL on {_day(d)}."
    it["starts_line"] = ("Started anyway: " + ", ".join(f"{_day(date.fromisoformat(s['day']))} ({s['slot']})"
                                                        for s in it["starts"]) + "." if it["starts"] else "")
    until = f"the next window ({_day(nxt)})" if nxt else "the end of the season"
    if not it["brought_up"]:
        todo = f"Nothing to bench: {p} stays where he is. Tell {m}."
    elif end >= today:
        todo = f"Keep {p} on the bench through {_day(end)} with the commissioner tools, and tell {m}."
    elif it["starts"]:
        todo = (f"Week {w} is over, so there's nothing left to bench. His starts below scored as Yahoo has them; "
                f"whether they stand is your ruling. Tell {m}.")
    else:
        todo = f"Week {w} is over and he didn't start after the change: nothing to bench. Tell {m}."
    lines = [f"{what} That was a mid-week day of week {w} (not a window).", "", RULE_LINE, "",
             f"**What to do:** {todo}"]
    if it["again"]:
        lines += ["", "The same change again on " + _names([_day(date.fromisoformat(x)) for x in it["again"]]) + "."]
    if it["brought_up"]:
        lines.append("")
        if it["starts_line"]:
            lines.append(it["starts_line"])
        elif it["logged_through"]:
            lines.append(f"Not in a starting slot on any day the log has since the change "
                         f"(through {_day(date.fromisoformat(it['logged_through']))}).")
        else:
            lines.append("No lineup logged since the change yet.")
    lines += ["", f"He stays benched until {until}. This issue closes by itself the night after "
                  f"{'that window' if nxt else 'the season ends'}; a later start is added as a comment."
              if it["brought_up"] else
              f"This issue closes by itself the night after {until}."]
    it["body"] = "\n".join(lines)


def failed_issue(err: Exception) -> dict:
    """The one issue for a check that raised (the nightly's; never a stopped run)."""
    return {"kind": FAILED_KIND, "player": None, "title": FAILED_TITLE,
            "body": (f"Tonight's mid-week IL check could not run: {type(err).__name__}: {err}\n\nNo mid-week IL "
                     "change was looked for tonight. This issue closes by itself the first night the check runs.")}


def read_inputs(base_path):
    """(steps, lineups) from the league folder: hub_moves.read_il_steps (the finished days' lineups and today's live
    IL slots) and the LINEUPS rows. ([], []) before the season's first logged day."""
    from pathlib import Path
    from .data_loader import load_lineups
    from .hub_moves import read_il_steps
    base = Path(base_path)
    log = base / "data" / "LINEUPS.xlsx"
    if not log.is_file():
        return [], []
    return read_il_steps(base), load_lineups(log)[["date", "manager", "player_name", "slot"]].to_dict("records")


def run(base_path, schedule: dict, today: date) -> dict:
    """The nightly's call: {"il_issues": [...]} or, when the check raises, {"il_issues": [failed_issue],
    "il_watch_error": "..."}. Never raises."""
    try:
        steps, lineups = read_inputs(base_path)
        return {"il_issues": check(steps, lineups, schedule, today)}
    except Exception as e:                                        # noqa: BLE001 -- a flag never stops a run
        return {"il_issues": [failed_issue(e)], "il_watch_error": f"{type(e).__name__}: {e}"}
