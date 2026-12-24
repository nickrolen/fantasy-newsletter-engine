"""
SG1 (claude/HANDOFF_SG1_TRADE_IDEAS_SANITY_AND_NIGHT_GUARD_2026-12-21.md): trade ideas a manager would take; a
refused night can't hide behind a green run; one decimal in the matchup paragraphs.

A. the value check (modules/trade_ideas.py, docstring 8): each side's value by hand, the split adding up to
   the next-season line, the bar both ways, the plain-words reason, the build's wiring, the card's lines.
B. the night guard (scripts/run_guard.py, modules/nightly.py): 12-21's night replayed (two refusals, then the
   later firings retry), the attempt limit pinned to the Nightly job's firings, the no-op's words both ways,
   the CLI's exit, notice and step summary, the marker's error, the run's night line.
C. the paragraph's one decimal (modules/hub_matchups.py): 12-21's exact scores.

Made-up names only (Marcus, Dana, Jordan, Tyler; players "Core 1" and the like).
"""
from __future__ import annotations

import json
import sys
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace
from zoneinfo import ZoneInfo

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tests"))
sys.path.insert(0, str(ROOT / "scripts"))

from modules import hub_matchups as hm                   # noqa: E402
from modules import nightly                              # noqa: E402
from modules import trade_ideas as ti                    # noqa: E402
from modules.hub_v2.text import num1                     # noqa: E402

LA = ZoneInfo("America/Los_Angeles")
rg = nightly.run_guard()


# =============================================================================
# A. the value check
# =============================================================================

def _ns(score, va, K=2, pick=lambda p: 40.0 - 2.0 * (p.round - 1)):
    return ti.NextSeason(score=score, K={"Dana": K, "Marcus": K}, missing={0: 1.0}, va=va, pick_value=pick)


ROSTER = ["Core 1", "Core 2", "Young 1", "Vet 1", "Vet 2", "Bench 1"]
SCORE = {"Core 1": 3.0, "Core 2": 2.5, "Young 1": 2.0, "Vet 1": 0.5, "Vet 2": 0.4, "Bench 1": 0.1, "Star 9": 2.8,
         "Free 1": 0.0}
VA = {"Core 1": 40.0, "Core 2": 36.0, "Young 1": 34.0, "Vet 1": 22.0, "Vet 2": 20.0, "Bench 1": 15.0, "Star 9": 38.0,
      "Free 1": None}
NOW = {"Core 1": 300.0, "Core 2": 200.0, "Young 1": 0.0, "Vet 1": 120.0, "Vet 2": 90.0, "Bench 1": 0.0,
       "Star 9": 250.0, "Free 1": 0.0}


def test_a_sides_value_by_hand_and_the_split_adds_up_to_the_next_season_line():
    ns = _ns(SCORE, VA)
    floor = lambda p: 32.0
    pick_over = lambda p: ns.pick_value(p) - floor(p)
    mine = ti.PickRef(2028, 1, "Dana")                   # 40.0 -> 8.0 over the last live round
    theirs = ti.PickRef(2027, 8, "Marcus")               # 26.0 -> -6.0
    v = ti.side_value("Dana", ROSTER, ["Young 1", "Bench 1"], ["Vet 9", "Free 1"], [mine], [theirs], ns=ns,
                      now_over=lambda n: NOW.get(n, 110.0), pick_over=pick_over, games=50.0)
    # this season: the players he gives and his drop, against the players he gets and his add
    assert v.now_gives == pytest.approx(0.0 + 0.0) and v.now_gets == pytest.approx(110.0 + 0.0)
    # next season: the keepers he loses, then the keepers he gains on the roster after, each pick over the floor,
    # in points per team game times the season's games
    mid = ["Core 1", "Core 2", "Vet 1", "Vet 2"]
    after = mid + ["Vet 9", "Free 1"]
    k_g = ns.keepers("Dana", ROSTER) - ns.keepers("Dana", mid)
    k_r = ns.keepers("Dana", after) - ns.keepers("Dana", mid)
    assert v.next_gives == pytest.approx(50.0 * (k_g + 8.0))
    assert v.next_gets == pytest.approx(50.0 * (k_r - 6.0))
    # gets - gives on next season is the filter's next-season change (keepers after - before + picks) x games
    held_before, held_after = [mine], [theirs]
    line = ns.keepers("Dana", after) + ns.picks(held_after) - ns.keepers("Dana", ROSTER) - ns.picks(held_before)
    assert (v.next_gets - v.next_gives) == pytest.approx(50.0 * line)
    assert v.gives == pytest.approx(v.now_gives + v.next_gives) and v.gets == pytest.approx(v.now_gets + v.next_gets)
    assert set(v.public()) == {"gives", "gets", "now_gives", "now_gets", "next_gives", "next_gets"}


@pytest.mark.parametrize("gives,gets,far", [
    (229.5, 49.5, True),        # 12-21's t5 shape: two good players for one lesser and a free agent
    (437.3, 297.3, True),       # 12-21's t3 shape: a youngster and a 1st for two veterans and a late pick
    (292.0, 215.5, False),      # 76.5 more: under the 100-point bar (26% of what he gives)
    (269.7, 253.9, False),      # a fair-looking 2-for-1
    (1000.0, 860.0, False),     # 140 more, but 14% of a big deal: not "far more"
    (300.0, 200.0, True),       # exactly 100 points and a third
    (399.0, 299.5, False),      # 99.5: just under the points bar
    (100.0, 0.0, True),
])
def test_far_more_is_both_bars(gives, gets, far):
    v = ti.SideValue(now_gives=gives, now_gets=gets, next_gives=0.0, next_gets=0.0)
    assert ti.lopsided(v) is far
    assert ti.FAIR_GAP_POINTS == 100.0 and ti.FAIR_GAP_SHARE == 0.25


def test_the_reason_is_plain_words_at_one_decimal():
    v = ti.SideValue(now_gives=206.8, now_gets=49.6, next_gives=22.75, next_gets=-0.1)
    t = ti.value_reason("Dana", v)
    assert t == ("Dana gives far more than he gets: 229.6 points of value for 49.5 (this season 206.8 for 49.6, "
                 "next season 22.8 for \u22120.1)")
    assert ti.value_line("Dana", v.public()) == f"Dana gets {num1(v.gets)} for {num1(v.gives)}"


def test_season_games_is_the_regular_seasons_mean_team_games(monkeypatch):
    from modules import simulator_betting as sb
    d0 = date(2026, 10, 20)
    weeks = {1: [d0 + timedelta(days=i) for i in range(7)], 2: [d0 + timedelta(days=7 + i) for i in range(7)],
             3: [d0 + timedelta(days=14 + i) for i in range(7)]}
    teams = {"AAA": [d0, d0 + timedelta(days=2), d0 + timedelta(days=9), d0 + timedelta(days=16)],
             "BBB": [d0 + timedelta(days=1), d0 + timedelta(days=12)]}
    monkeypatch.setattr(sb, "schedule_week_dates", lambda data: weeks)
    monkeypatch.setattr(sb, "team_season_dates", lambda data: teams)
    assert ti.season_games(None, 2) == pytest.approx((3 + 2) / 2)      # weeks 1-2 only
    with pytest.raises(ti.IdeasError, match="week"):
        ti.season_games(None, 4)


@pytest.fixture(scope="module")
def league():
    import test_g2b_trade_choice as G
    return G._inputs(G._fixture())


@pytest.mark.slow    # the whole screen on G2b's league, twice (test_v3_trade_ideas' builds: ~8 s each on 3.14)
def test_build_drops_a_lopsided_idea_with_its_reason_and_keeps_a_fair_one(league, monkeypatch):
    import test_v3_trade_ideas as V
    monkeypatch.setattr(ti, "lopsided", lambda v, **k: True)
    monkeypatch.setattr(ti, "screen_fair", lambda c: True)          # CV1: past the screen's check, to the priced one
    blob, seen, _tw = V._build(league, monkeypatch, V._helps_all)
    assert seen and blob["trades"] == {}
    for r in blob["shortlist"]:
        if r.get("id"):
            assert r["fate"].startswith("dropped: ") and "gives far more than he gets: " in r["fate"], r["fate"]
            assert set(r["value"]) == set(r["teams"]) and "drops" in r and "adds" in r
    monkeypatch.setattr(ti, "lopsided", lambda v, **k: False)
    blob, seen, _tw = V._build(league, monkeypatch, V._helps_all)
    assert blob["trades"]
    for t in blob["trades"].values():
        assert set(t["value"]) == {t["a"], t["b"]}
        for m in (t["a"], t["b"]):
            assert t["value"][m]["gives"] == pytest.approx(t["value"][m]["now_gives"] + t["value"][m]["next_gives"],
                                                           abs=0.02)


def test_the_card_carries_each_sides_value_line_and_an_old_idea_none():
    import test_v3_trade_ideas as V
    pub = V._mock_card()
    idea = {"id": "t1", "a": "Marcus", "b": "Dana", "request": pub["request"],
            "cards": {"Marcus": pub["card"], "Dana": pub["card_partner"]},
            "why": {"Marcus": "Helps Marcus: title odds", "Dana": "Helps Dana: win % wk 9"},
            "lines": {"Marcus": {"status": "balanced"}, "Dana": {"status": "rebuild"}}, "schedule_fit": False}
    cur = {"teams": {"Dana": {"ideas": [idea], "note": None}}, "error": None}
    assert ti.team_view(cur, "Dana")["ideas"][0]["value"] is None           # priced before the value check
    idea["value"] = {"Marcus": {"gives": 199.84, "gets": 294.0}, "Dana": {"gives": 292.0, "gets": 215.46}}
    assert ti.team_view(cur, "Dana")["ideas"][0]["value"] == ["Dana gets 215.5 for 292.0",
                                                              "Marcus gets 294.0 for 199.8"]   # his side first


def test_one_definition_and_pricing_untouched():
    src = Path(ti.__file__).read_text(encoding="utf-8")
    build = src.split("def build(")[1].split("\ndef price_one(")[0]
    for s in ("return side_value(m, list(st[m].roster()), list(c.gives(m)) + list(drops), list(c.gets(m)) + list(adds),",
              "value[m] = value_of(c, m, gv[len(c.gives(m)):], gt_[len(c.gets(m)):])", "lopsided(value[m])", "value_reason(m, value[m])",
              "scr.points([n])", "season_games(ctx.data, regular_through(CURRENT_SEASON))", "ns.pick_value(p)",
              "tw.live_rounds(p.year)", "price_fn(trade, base_pass)"):
        assert s in build, s
    assert "team_season_dates(data)" in src.split("def season_games(")[1].split("\ndef ")[0]
    # the check only filters: nothing it computes reaches the pricing
    pricing = build.split("# --- the pricing")[1].split("# --- the filter")[0]
    assert "value" not in pricing and "lopsided" not in pricing


# =============================================================================
# B. the night guard
# =============================================================================

def _cron_nightly_times():
    blob = json.loads((ROOT / "deploy" / "state-repo" / "cron-job-org.json").read_text(encoding="utf-8"))
    return next(j for j in blob["jobs"] if j["name"] == "Nightly")["times"]


def test_the_attempt_limit_is_the_nightly_jobs_firings():
    assert rg.NIGHTLY_MAX_ATTEMPTS == len(_cron_nightly_times()) == 4


def _fire(day, hhmm):
    h, m = (int(x) for x in hhmm.split(":"))
    return datetime(day.year, day.month, day.day, h, m, tzinfo=LA).astimezone(timezone.utc)


def test_12_21_replayed_two_refusals_then_the_later_firings_retry(tmp_path):
    """12-21: 00:01 and 00:35 refused (a hub check); the 01:01 and 01:35 firings used to stop at the guard
    ("waiting for a run by hand") and go green. Now each later firing retries."""
    day = date(2026, 12, 21)
    seen = []
    for i, t in enumerate(_cron_nightly_times()):
        v = rg.nightly_verdict(_fire(day, t), LA, rg.read_marker(tmp_path))
        seen.append((v["go"], v["kind"]))
        assert v["go"], (t, v)
        at = datetime.combine(day, datetime.strptime(t, "%H:%M").time(), tzinfo=LA) + timedelta(minutes=8)
        nightly.record_night(tmp_path, {"run_id": f"r{i}", "finished_at": at.isoformat(timespec="seconds"),
                                        "error": "StepRefused: the new hub cannot publish whole\nmore"},
                             ok=False, now=at)
    assert seen == [(True, "first"), (True, "retry"), (True, "retry"), (True, "retry")]
    mk = rg.read_marker(tmp_path)
    assert (mk["attempts"], mk["ok"], mk["error"]) == (4, False, "StepRefused: the new hub cannot publish whole")
    v = rg.nightly_verdict(_fire(day, "01:50"), LA, mk)            # a late or extra firing: attempts used up
    assert (v["go"], v["kind"]) == (False, "used_up") and rg.night_not_ok(v)


def test_a_refused_night_retried_ok_then_the_rest_are_green_no_ops(tmp_path):
    day = date(2026, 12, 21)
    at = lambda h, m: datetime(2026, 12, 21, h, m, tzinfo=LA)
    nightly.record_night(tmp_path, {"run_id": "r1", "finished_at": at(0, 9).isoformat(), "error": "X: y"},
                         ok=False, now=at(0, 9))
    v = rg.nightly_verdict(_fire(day, "00:35"), LA, rg.read_marker(tmp_path))
    assert v["go"] and v["headline"] == "Run: tonight's nightly, attempt 2 of 4 (refused once; last: X: y)"
    nightly.record_night(tmp_path, {"run_id": "r2", "finished_at": at(0, 44).isoformat(timespec="seconds")},
                         ok=True, now=at(0, 44))
    mk = rg.read_marker(tmp_path)
    # FX1 (12-23): published is part of a night being done (scripts/night_state.py writes it)
    mk["published"] = {"run_id": "r2", "mode": "nightly", "at": at(0, 46).isoformat(timespec="seconds")}
    assert mk["ok"] is True and mk["error"] is None
    for t in ("01:01", "01:35"):
        v = rg.nightly_verdict(_fire(day, t), LA, mk)
        assert (v["go"], v["kind"], rg.night_not_ok(v)) == (False, "ran", False)
        assert v["headline"] == "No run: tonight's nightly already ran OK at 00:44"


def test_the_no_ops_words_both_ways():
    day = date(2026, 12, 21)
    used = {"league_day": day, "attempts": 4, "ok": False, "error": "StepRefused: hub"}
    v = rg.nightly_verdict(_fire(day, "01:50"), LA, used)
    assert v["headline"] == ("No run: tonight's nightly refused 4 times, attempts used up (last: StepRefused: hub); "
                             "force a Nightly once it's fixed")
    ran = {"league_day": day, "attempts": 1, "ok": True, "finished_at": "2026-12-21T00:09:42-08:00"}
    assert rg.nightly_verdict(_fire(day, "00:35"), LA, ran)["headline"] == \
        "No run: tonight's nightly already ran OK at 00:09"
    # outside the night's window: green after a good night, red after a refused night or none
    late = _fire(day, "13:00")
    assert not rg.night_not_ok(rg.nightly_verdict(late, LA, ran))
    assert rg.night_not_ok(rg.nightly_verdict(late, LA, {**used, "attempts": 2}))
    assert rg.night_not_ok(rg.nightly_verdict(late, LA, {"league_day": day - timedelta(days=1), "attempts": 1,
                                                         "ok": True}))
    # an old marker without "error" (written before SG1) still reads
    assert rg.nightly_verdict(_fire(day, "00:35"), LA, {"league_day": day, "attempts": 1, "ok": False})["go"]


def _cli(tmp_path, monkeypatch, marker, now):
    (tmp_path / "output").mkdir(exist_ok=True)
    (tmp_path / "output" / "nightly_last.json").write_text(json.dumps(marker), encoding="utf-8")
    gh, summ = tmp_path / "gh_output", tmp_path / "gh_summary"
    for f in (gh, summ):
        if f.exists():
            f.unlink()
    monkeypatch.setenv("GITHUB_OUTPUT", str(gh))
    monkeypatch.setenv("GITHUB_STEP_SUMMARY", str(summ))
    monkeypatch.setenv("GITHUB_ACTIONS", "true")
    code = rg.main(["nightly", "--now", now, "--state-dir", str(tmp_path)])
    return code, gh.read_text().splitlines(), summ.read_text(encoding="utf-8")


def test_the_cli_says_no_run_on_the_page_and_goes_red_only_when_the_night_isnt_ok(tmp_path, monkeypatch, capsys):
    now = _fire(date(2026, 12, 21), "01:35").isoformat()
    code, out, summ = _cli(tmp_path, monkeypatch, {"league_day": "2026-12-21", "attempts": 1, "ok": True,
                                                   "run_id": "r", "finished_at": "2026-12-21T00:09:42-08:00"}, now)
    printed = capsys.readouterr().out.splitlines()
    assert code == 0 and out == ["go=false", "poll=false"]
    assert summ.startswith("### No run: tonight's nightly already ran OK at 00:09\n")
    assert "::notice title=No run::No run: tonight's nightly already ran OK at 00:09" in printed
    code, out, summ = _cli(tmp_path, monkeypatch, {"league_day": "2026-12-21", "attempts": 4, "ok": False,
                                                   "run_id": "r", "finished_at": "x", "error": "StepRefused: hub"},
                           now)
    printed = capsys.readouterr().out.splitlines()
    assert code == rg.NIGHT_NOT_OK == 2 and out == ["go=false", "poll=false"]
    assert printed[-1].startswith("No run: tonight's nightly refused 4 times, attempts used up")   # the reason line
    assert summ.startswith("### No run: tonight's nightly refused 4 times")
    code, out, summ = _cli(tmp_path, monkeypatch, {"league_day": "2026-12-21", "attempts": 2, "ok": False,
                                                   "run_id": "r", "finished_at": "x"}, now)
    assert code == 0 and out == ["go=true", "poll=false"]
    assert summ.startswith("### Run: tonight's nightly, attempt 3 of 4 (refused twice)")


def test_the_run_says_which_attempt_and_when_the_attempts_are_used_up():
    mk = lambda n, ok=False: {"attempts": n, "ok": ok}
    assert nightly.night_summary(mk(2), False) == "NIGHT REFUSED: attempt 2 of 4; any later firing tonight retries it"
    assert nightly.night_summary(mk(4), False) == ("NIGHT REFUSED: attempt 4 of 4, attempts used up: no firing "
                                                   "retries tonight; force a Nightly once it's fixed")
    assert nightly.night_summary(mk(3, True), True) == "NIGHT OK: tonight's nightly ran OK (attempt 3)"
    assert nightly.night_summary(mk(5, True), False).startswith("NIGHT OK EARLIER: this run refused (attempt 5)")


def test_the_nightly_prints_and_summarizes_its_night_line(tmp_path, monkeypatch, capsys):
    row = {"outcome": "refused", "seconds": 1.0, "error": "StepRefused: x", "exit": 1, "run_id": "r1",
           "finished_at": "2026-12-21T00:09:42-08:00"}

    class FakeRun:
        def __init__(self, *a, **k):
            self.run_id, self.ctx = "r1", {}

        def execute(self):
            return dict(row)
    monkeypatch.setattr(nightly, "Run", FakeRun)
    summ = tmp_path / "summary"
    monkeypatch.setenv("GITHUB_STEP_SUMMARY", str(summ))
    monkeypatch.delenv("GITHUB_OUTPUT", raising=False)
    assert nightly.main(["--base-path", str(tmp_path)]) == 1
    out = capsys.readouterr().out
    assert "NIGHT REFUSED: attempt 1 of 4; any later firing tonight retries it" in out
    assert summ.read_text(encoding="utf-8") == "### NIGHT REFUSED: attempt 1 of 4; any later firing tonight retries it\n"
    assert json.loads((tmp_path / "output" / "nightly_last.json").read_text())["error"] == "StepRefused: x"


def test_the_guard_stays_standard_library_only():
    src = (ROOT / "scripts" / "run_guard.py").read_text(encoding="utf-8")
    heads = [ln for ln in src.splitlines() if ln.startswith(("import ", "from "))]
    assert all(h.split()[1].split(".")[0] in {"__future__", "argparse", "json", "os", "sys", "datetime", "pathlib",
                                              "zoneinfo"} for h in heads), heads


# =============================================================================
# C. the paragraph's one decimal
# =============================================================================

def test_the_paragraph_prints_12_21s_scores_as_the_card_does():
    from modules import hub_charts as hc
    a, b = 1556.0500000000002, 1599.75
    assert hm._pts(a) == num1(a) == "1,556.0" and hm._pts(b) == num1(b) == "1,599.8"
    assert hm._margin(b, a) == hc._printed_gap(a, b) == "43.8"
    f = {"a": "Marcus", "b": "Dana", "final": True, "banked_a": a, "banked_b": b, "win_a": 0.0, "win_b": 100.0,
         "leader": "Dana", "close_a": None, "close_b": None, "swing": None, "out_a": "", "out_b": "",
         "last_day": False, "today_name": "Monday", "_extra_numbers": []}
    cfg = {"blowout_win_pct": 95.0, "comeback_close_below": 40.0, "comeback_now_at": 50.0,
           "comeback_rise_points": 20.0, "comeback_rise_was_below": 50.0, "close_low": 35.0, "close_high": 65.0}
    t = hm.night_paragraph(f, cfg, season="2026-27", week=8, day="2026-12-21")["text"]
    assert "1,556.0" in t and "1,599.8" in t and "43.8" in t and "1,556.1" not in t


def test_a_printed_tie_that_isnt_one_keeps_two_decimals():
    assert hm._margin(1556.04, 1556.0) == "0.04"                 # DEC1 D5: never "won by 0.0"
    assert hm._margin(1500.0, 1500.0) == "0.0"
    assert hm._pts(-2.0) == "\u22122.0"                         # num1's minus, like the card
