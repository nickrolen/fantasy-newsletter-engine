"""IW1: the mid-week IL watch (modules/il_watch; claude/HANDOFF_IW1_MIDWEEK_IL_WATCH_2026-12-18.md).

Made-up league (Marcus, Dana, Jordan, Tyler) on a made-up schedule: week 1 Mon 2030-01-07 to Sun 01-13, week 2 the
14-day week Mon 01-14 to Sun 01-27 (one window), week 3 Mon 01-28 to Sun 02-03. Steps come from hub_moves.il_steps
over the lineups, as in the nightly. The real back-test runs on the league folder's own logs when they are there.
"""

from __future__ import annotations

import inspect
import json
import sys
from datetime import date, timedelta
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))

from modules import il_watch  # noqa: E402
from modules.hub_moves import il_steps  # noqa: E402

SCHEDULE = {"season_year": 2030, "total_weeks": 3, "weeks": [
    {"week": 1, "start_date": "2030-01-07", "end_date": "2030-01-13"},
    {"week": 2, "start_date": "2030-01-14", "end_date": "2030-01-27"},
    {"week": 3, "start_date": "2030-01-28", "end_date": "2030-02-03"},
]}
D = date.fromisoformat


def roster(**slots):
    """Dana's lineup for a day: the starters and bench every test shares, then the named players' slots."""
    base = {"Pat Quill": "PG", "Rory Vance": "SG", "Sol Teague": "C", "Ike Moss": "BN", "Ned Hale": "IL"}
    base.update(slots)
    return base


def rows(days: dict, manager="Dana"):
    """LINEUPS rows from {iso day: {player: slot}}."""
    return [{"date": d, "manager": manager, "player_name": p, "slot": s}
            for d, ps in sorted(days.items()) for p, s in ps.items()]


def span(a: str, b: str):
    d, end = D(a), D(b)
    while d <= end:
        yield d.isoformat()
        d += timedelta(days=1)


def run(days, today, *, live=None, rosters=None, manager="Dana"):
    lu = rows(days, manager)
    return il_watch.check(il_steps(lu, live, rosters), lu, SCHEDULE, D(today))


def test_window_day_step_is_not_flagged():
    days = {d: roster() for d in span("2030-01-07", "2030-01-13")}
    days.update({d: roster(**{"Ned Hale": "BN", "Ike Moss": "IL"}) for d in span("2030-01-14", "2030-01-20")})
    assert run(days, "2030-01-21") == []                       # the swap is on Mon 01-14, week 2's window


def test_midweek_swap_flagged_with_its_words():
    days = {d: roster() for d in span("2030-01-28", "2030-01-30")}
    days.update({d: roster(**{"Ned Hale": "BN", "Ike Moss": "IL"}) for d in span("2030-01-31", "2030-02-01")})
    out = run(days, "2030-02-02")
    assert len(out) == 1
    i = out[0]
    assert i["kind"] == il_watch.KIND and i["manager"] == "Dana" and i["player"] == "Ned Hale" and i["week"] == 3
    assert i["title"] == "Mid-week IL change: Dana activated Ned Hale on Thu 01-31 (Ike Moss to IL)"
    assert i["starts"] == [] and i["starts_line"] == ""
    assert "Keep Ned Hale on the bench through Sun 02-03 with the commissioner tools, and tell Dana." in i["body"]
    assert "Rule 5:" in i["body"] and "until the end of the season" in i["body"]     # no week 4 in this schedule
    assert "Not in a starting slot on any day the log has since the change (through Fri 02-01)." in i["body"]


def test_started_two_later_days_is_one_issue_with_both_days():
    days = {d: roster() for d in span("2030-01-07", "2030-01-08")}
    days["2030-01-09"] = roster(**{"Ned Hale": "BN", "Ike Moss": "IL"})
    days["2030-01-10"] = roster(**{"Ned Hale": "UTIL", "Ike Moss": "IL"})
    days["2030-01-11"] = roster(**{"Ned Hale": "BN", "Ike Moss": "IL"})
    days["2030-01-12"] = roster(**{"Ned Hale": "pf", "Ike Moss": "IL"})        # the log's case is Yahoo's: folded
    out = run(days, "2030-01-13")
    assert len(out) == 1
    assert [s["day"] for s in out[0]["starts"]] == ["2030-01-10", "2030-01-12"]
    assert out[0]["starts_line"] == "Started anyway: Thu 01-10 (UTIL), Sat 01-12 (PF)."
    assert out[0]["starts_line"] in out[0]["body"]
    # the title holds night after night: the flow (deduped by title) opens it once
    days["2030-01-13"] = roster(**{"Ned Hale": "SF", "Ike Moss": "IL"})
    later = run(days, "2030-01-14")
    assert [i["title"] for i in later] == [out[0]["title"]]
    assert later[0]["starts_line"].endswith("Sun 01-13 (SF).")


def test_fourteen_day_weeks_middle_monday_is_flagged():
    days = {d: roster() for d in span("2030-01-14", "2030-01-20")}
    days.update({d: roster(**{"Ned Hale": "C", "Sol Teague": "BN", "Ike Moss": "IL"})
                 for d in span("2030-01-21", "2030-01-23")})
    out = run(days, "2030-01-24")
    assert [(i["week"], i["day"], i["player"]) for i in out] == [(2, "2030-01-21", "Ned Hale")]
    assert "Mon 01-21" in out[0]["title"]
    assert [s["day"] for s in out[0]["starts"]] == ["2030-01-21", "2030-01-22", "2030-01-23"]
    assert "through Sun 01-27" in out[0]["body"] and "the next window (Mon 01-28)" in out[0]["body"]


def test_past_week_step_is_not_reported_and_the_issue_closes_after_the_next_window():
    days = {d: roster() for d in span("2030-01-07", "2030-01-08")}
    days.update({d: roster(**{"Ned Hale": "PG", "Pat Quill": "BN", "Ike Moss": "IL"})
                 for d in span("2030-01-09", "2030-01-15")})
    assert len(run(days, "2030-01-13")) == 1                     # its own week
    monday = run(days, "2030-01-14")                             # Monday's nightly still sees Sunday
    assert len(monday) == 1 and "Week 1 is over" in monday[0]["body"]
    assert run(days, "2030-01-15") == []                         # Tuesday's: closed (no longer listed)
    assert run(days, "2030-01-24") == []


def test_step_the_schedule_cant_place_raises():
    days = {"2030-02-03": roster(), "2030-02-04": roster(**{"Ned Hale": "BN", "Ike Moss": "IL"})}
    with pytest.raises(il_watch.IlWatchError, match="in no fantasy week"):
        run(days, "2030-02-03")


def test_unknown_slot_raises():
    days = {"2030-01-08": roster(), "2030-01-09": roster(**{"Ned Hale": "BN", "Ike Moss": "IL"}),
            "2030-01-10": roster(**{"Ned Hale": "XX", "Ike Moss": "IL"})}
    with pytest.raises(il_watch.IlWatchError, match="slot 'XX'"):
        run(days, "2030-01-11")


def test_commissioner_bench_move_is_no_step_and_no_start():
    days = {d: roster() for d in span("2030-01-28", "2030-01-29")}
    days["2030-01-30"] = roster(**{"Ned Hale": "UTIL", "Ike Moss": "IL"})      # the mid-week activation
    days["2030-01-31"] = roster(**{"Ned Hale": "BN", "Ike Moss": "IL"})        # the commissioner benches him
    days["2030-02-01"] = roster(**{"Ned Hale": "BN", "Ike Moss": "IL"})
    lu = rows(days)
    steps = il_steps(lu)
    assert [(s["day"].isoformat(), s["to"]) for s in steps] == [("2030-01-30", "il"), ("2030-01-30", "active")]
    out = il_watch.check(steps, lu, SCHEDULE, D("2030-02-02"))
    assert len(out) == 1 and [s["day"] for s in out[0]["starts"]] == ["2030-01-30"]


def test_a_change_that_only_sends_a_player_down():
    days = {d: roster() for d in span("2030-01-07", "2030-01-08")}
    days.update({d: roster(**{"Ike Moss": "IL"}) for d in span("2030-01-09", "2030-01-10")})
    out = run(days, "2030-01-11")
    assert [i["title"] for i in out] == ["Mid-week IL change: Dana put Ike Moss on IL on Wed 01-09"]
    assert "Nothing to bench: Ike Moss stays where he is. Tell Dana." in out[0]["body"]
    assert out[0]["brought_up"] is False and out[0]["starts"] == []


def test_the_live_slots_flag_todays_change_before_any_lineup():
    days = {d: roster() for d in span("2030-01-28", "2030-01-30")}
    names = list(roster())
    live = {"fetched_at": "2030-01-31T00:01:00-08:00", "slots": {"Dana": ["Ike Moss"]}}
    out = run(days, "2030-01-31", live=live, rosters={"Dana": names})
    assert [i["title"] for i in out] == ["Mid-week IL change: Dana activated Ned Hale on Thu 01-31 (Ike Moss to IL)"]
    assert "No lineup logged since the change yet." in out[0]["body"]


def test_two_teams_and_the_same_player_again_in_a_week():
    days = {d: roster() for d in span("2030-01-28", "2030-01-29")}
    days["2030-01-30"] = roster(**{"Ned Hale": "BN", "Ike Moss": "IL"})
    days["2030-01-31"] = roster(**{"Ned Hale": "IL", "Ike Moss": "BN"})
    days["2030-02-01"] = roster(**{"Ned Hale": "BN", "Ike Moss": "IL"})
    lu = rows(days) + rows({d: {"Ty Lark": "IL" if d < "2030-01-31" else "G", "Bo Penn": "BN" if d < "2030-01-31" else "IL"}
                            for d in span("2030-01-28", "2030-02-01")}, "Tyler")
    out = il_watch.check(il_steps(lu), lu, SCHEDULE, D("2030-02-02"))
    titles = [i["title"] for i in out]
    # Dana: Ned up Wed (one issue, again Fri), Ike up Thu; Tyler: Ty up Thu
    assert titles == ["Mid-week IL change: Dana activated Ned Hale on Wed 01-30 (Ike Moss to IL)",
                      "Mid-week IL change: Dana activated Ike Moss on Thu 01-31 (Ned Hale to IL)",
                      "Mid-week IL change: Tyler activated Ty Lark on Thu 01-31 (Bo Penn to IL)"]
    assert out[0]["again"] == ["2030-02-01"] and "The same change again on Fri 02-01." in out[0]["body"]
    assert [s["day"] for s in out[2]["starts"]] == ["2030-01-31", "2030-02-01"]


def test_run_turns_a_raise_into_one_failure_issue(tmp_path, monkeypatch):
    def boom(base):
        raise RuntimeError("no logs")
    monkeypatch.setattr(il_watch, "read_inputs", boom)
    res = il_watch.run(tmp_path, SCHEDULE, D("2030-01-10"))
    assert res["il_watch_error"] == "RuntimeError: no logs"
    assert [i["title"] for i in res["il_issues"]] == [il_watch.FAILED_TITLE]
    assert res["il_issues"][0]["kind"] == il_watch.FAILED_KIND


def test_no_logs_yet_is_no_issue(tmp_path):
    assert il_watch.run(tmp_path, SCHEDULE, D("2030-01-10")) == {"il_issues": []}


def test_one_window_definition():
    """The window test is hub_moves.window_il_steps (the feed's own), never a second copy."""
    src = inspect.getsource(il_watch)
    assert "window_il_steps(steps, schedule)" in src
    assert "start_date" not in src and "weekday()" not in src


def test_returns_issue_carries_the_kind(tmp_path):
    import returns_issue as ri
    days = {d: roster() for d in span("2030-01-07", "2030-01-08")}
    days.update({d: roster(**{"Ned Hale": "PG", "Pat Quill": "BN", "Ike Moss": "IL"})
                 for d in span("2030-01-09", "2030-01-10")})
    iss = run(days, "2030-01-11")
    block = {"removed": [{"player": "Zed Ray", "return_date": "2030-01-09", "tag": "none"}], "issues": [],
             "il_issues": iss + [il_watch.failed_issue(ValueError("x"))]}
    f = tmp_path / "runs.jsonl"
    f.write_text(json.dumps({"returns": block}) + "\n", encoding="utf-8")
    got = ri.labelled(ri.returns_block(str(f), 0))
    assert got == [("il-midweek", iss[0]["title"]), ("il-midweek", il_watch.FAILED_TITLE)]
    assert "il-midweek" in ri.LABELS
    body = ri.body(block, iss[0]["title"], "https://run")
    assert body.startswith(iss[0]["body"]) and "Removed tonight" not in body and body.endswith("Run: https://run\n")
    assert ri.comment(block, iss[0]["title"]) == "Started anyway: Wed 01-09 (PG), Thu 01-10 (PG)."
    assert ri.comment(block, il_watch.FAILED_TITLE) == ""
    assert ri.label({"kind": "rest-flag"}) == "rest-flag" and ri.label({"kind": "rest-review"}) == "return-passed"


def test_open_flags_reads_the_il_issues_since_iw2():
    """CHANGED ON PURPOSE by IW2 (claude/HANDOFF_IW2_IL_ALERTS_HUB_AND_GM_2026-12-19.md s.2a): IW1 pinned that the hub's
    flag line and the GM cards (open_flags.flags) ignored the IL issues; since IW2 they are flags of kind il-midweek
    (the check's own failure issue is still no flag). tests/test_iw2_il_alerts.py tests the rest."""
    from modules import open_flags
    il = {"kind": il_watch.KIND, "player": "Ned Hale", "title": "t", "manager": "Dana", "next_window": "2030-01-14"}
    block = {"issues": [], "il_issues": [il, il_watch.failed_issue(ValueError("x"))]}
    assert open_flags.flags(block) == [il]
    assert [r["kind"] for r in open_flags.hub_view(block, {}, D("2030-01-10"))["rows"]] == [il_watch.KIND]


def test_nightly_hands_the_issues_to_the_returns_block():
    from modules import nightly
    src = inspect.getsource(nightly.Run.step_returns)
    assert "self._il_watch()" in src and 'self.ctx["returns"].update(il)' in src
    assert "il_watch.run(self.base, schedule, self.today, live_slots=" in inspect.getsource(nightly.Run._il_watch)   # IW2


# ---------------------------------------------------------------------------- the real back-test
def _sunday_swap(sunday_slot="BN"):
    """Dana's lineups for week 1, Ned Hale brought up (Ike Moss to IL) on Sun 01-13, the night before week 2's window."""
    days = {d: roster() for d in span("2030-01-07", "2030-01-12")}
    days["2030-01-13"] = roster(**{"Ned Hale": sunday_slot, "Ike Moss": "IL"})
    return days


def test_early_window_move_the_night_before_a_window_is_not_flagged():
    """Nick, 12-18: a change on the night before a window, after that day's last game has started, is an early
    window move. Seen by Monday's nightly, with the player brought up not started Sunday: no issue."""
    assert run(_sunday_swap(), "2030-01-14") == []
    days = {d: roster() for d in span("2030-01-07", "2030-01-12")}
    days["2030-01-13"] = roster(**{"Ike Moss": "IL", "Ned Hale": "IL"})          # sends a player down only
    lu = rows(days)
    assert il_watch.check(il_steps(lu), lu, SCHEDULE, D("2030-01-14")) == []


def test_early_window_change_that_let_him_score_sunday_is_flagged():
    out = run(_sunday_swap("UTIL"), "2030-01-14")
    assert [(i["player"], i["day"], [x["day"] for x in i["starts"]]) for i in out] == [
        ("Ned Hale", "2030-01-13", ["2030-01-13"])]


def test_early_window_change_seen_the_same_day_is_flagged():
    """The afternoon run, before the first tip, sees Sunday's change on Sunday: that's before the last tip."""
    days = {d: roster() for d in span("2030-01-07", "2030-01-12")}
    live = {"fetched_at": "2030-01-13T13:00:00-08:00", "slots": {"Dana": ["Ike Moss"]}}
    out = run(days, "2030-01-13", live=live, rosters={"Dana": list(roster())})
    assert [i["title"] for i in out] == ["Mid-week IL change: Dana activated Ned Hale on Sun 01-13 (Ike Moss to IL)"]


def test_the_middle_sunday_of_a_fourteen_day_week_is_no_early_window():
    days = {d: roster() for d in span("2030-01-14", "2030-01-19")}
    days["2030-01-20"] = roster(**{"Ned Hale": "BN", "Ike Moss": "IL"})        # Mon 01-21 is no window
    out = run(days, "2030-01-21")
    assert [i["day"] for i in out] == ["2030-01-20"]


def test_early_window_rule_is_read_and_checked(monkeypatch):
    from modules import data_loader
    monkeypatch.setattr(data_loader, "league_rule", lambda *k: "none")
    assert [i["day"] for i in run(_sunday_swap(), "2030-01-14")] == ["2030-01-13"]
    monkeypatch.setattr(data_loader, "league_rule", lambda *k: "sometimes")
    with pytest.raises(il_watch.IlWatchError, match="il_early_window"):
        run(_sunday_swap(), "2030-01-14")


REAL = (ROOT / "data" / "LINEUPS.xlsx").is_file() and (ROOT / "config" / "SCHEDULE.json").is_file()


@pytest.mark.skipif(not REAL, reason="no league logs here")
def test_real_backtest_finds_the_two_ruled_swaps():
    """Every night of the season so far, the steps and lineups that night had. Hayden's two ruled swaps
    (LEAGUE_RULES "Rulings on the record") are found as ruled: week 7, Mon 12-07, the player brought up started
    12-07, 12-10 and 12-12; week 8, Fri 12-18. Every hit is on a day that is no window day."""
    schedule = json.loads((ROOT / "config" / "SCHEDULE.json").read_text(encoding="utf-8"))
    steps, lineups = il_watch.read_inputs(ROOT)
    starts = {str(w["start_date"])[:10] for w in schedule["weeks"]}
    last = max(s["day"] for s in steps) if steps else date(2026, 10, 21)
    seen = {}
    d = date(2026, 10, 21)
    while d <= last + timedelta(days=1):
        st = [s for s in steps if s["day"] <= d]
        lu = [r for r in lineups if str(r["date"])[:10] < d.isoformat()]
        # a change made the day it is checked may still prove an early window move (rule 5: that night, after the
        # last game), which only the next day's log tells: the replay counts it from the next day on
        for i in il_watch.check(st, lu, schedule, d):
            if i["day"] < d.isoformat():
                seen[i["title"]] = i
        d += timedelta(days=1)
    hits = list(seen.values())
    assert all(i["day"] not in starts for i in hits)
    wk7 = [i for i in hits if i["week"] == 7]
    assert [(i["manager"], i["day"], i["brought_up"]) for i in wk7] == [("Hayden", "2026-12-07", True)]
    assert [s["day"] for s in wk7[0]["starts"]] == ["2026-12-07", "2026-12-10", "2026-12-12"]
    if last >= date(2026, 12, 18):
        wk8 = [i for i in hits if i["week"] == 8]
        assert [(i["manager"], i["day"], i["brought_up"]) for i in wk8] == [("Hayden", "2026-12-18", True)]
