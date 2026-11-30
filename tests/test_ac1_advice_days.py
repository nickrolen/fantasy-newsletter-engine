"""AC1: the Advice card rebuilt around days (claude/HANDOFF_AC1_ADVICE_CARD_DAYS_2026-11-26.md;
the design: claude/ADVICE_CARD_DAYS_MOCK_2026-11-25.md). The day strip counts like Team >
Schedule, day by day; the marks, lines and totals; the tiles (Proj points, Win %, Title odds);
the footer; the depth rule; the strip following the "Play for" choice; the page (one tap
control per week with its own readout, 44-point week chips). Synthetic only (the made-up league)."""

from copy import copy
from datetime import date

import pytest

import hub_5d2_world as W
import hub_ac1_fixture as F
import hub_v2_market_fixture as MF
from modules import advice_live as al
from modules.hub_v2 import ranges as R
from modules.hub_v2 import schedule as S

MINUS = "\u2212"


def _plain_av(av, m, roster, extra_info):
    a = copy(av)
    a.rosters = {**av.rosters, m: list(roster)}
    a.info = {**extra_info, **av.info}
    return a


# =============================================================================
# the strip against Team > Schedule
# =============================================================================

def test_the_strip_counts_like_team_schedule_day_by_day():
    """Each box's count is Team > Schedule's own (its Day, sure players), the
    starts under it are the strip's printed starts (schedule.strip_day "s"),
    and the box's change is the same day_fill on an independent route (a real
    Availability copy with the roster replaced), day by day, over week 7 (14
    days) and week 8."""
    w = W.world(today=F.TODAY)
    src, fa_av, m = w["src"], w["fa_av"], "Marcus"
    il = w["next_av"].il.get(m) or {}
    active = [n for n in w["next_av"].rosters[m] if n not in il]
    days = list(w["wk_dates"][7]) + list(w["wk_dates"][8])
    kinds, checked = set(), 0
    for add in w["fa"][:8]:
        for drop in active[-2:]:
            xs = R.move_days(src, fa_av, m, [], {"add": add, "drop": drop, "to_il": None}, days)
            for x, d in zip(xs, days):
                team = src.day(m, d)
                sd = S.strip_day(src, m, d, F.TODAY, {})
                assert x["d"] == d and x["n"] == team.count[0] and x["s"] == sd["s"] == team.starts[0]
                av = src.av_on(d)
                roster = [n for n in av.rosters[m] if n != drop] + [add]
                plain = _plain_av(av, m, roster, fa_av.info)
                plain.grid_status = (lambda base, fa, a_: (lambda n, dd: fa.grid_status(n, dd) if n == a_
                                                           else base.grid_status(n, dd)))(av, fa_av, add)
                b = R.day_fill(plain, m, d, src.light_max, src.standins, src.nba(d))
                assert x["delta"] == b.starts[0] - sd["s"]
                assert x["pts"] == pytest.approx(b.pts[0] - team.pts[0], abs=1e-3)
                box = al.week_block(7, [x])["days"][0]
                assert box["n"] == str(team.count[0])
                kinds.add(box["k"])
                checked += 1
    assert checked == 8 * 2 * len(days)
    assert {"up", "down", "same", "full"} <= kinds                 # every mark is exercised


def test_move_starts_and_the_strip_are_one_source():
    w = W.world(today=F.TODAY)
    src, fa_av, m = w["src"], w["fa_av"], "Tyler"
    days = list(w["wk_dates"][7])
    mv = {"add": w["fa"][3], "drop": w["next_av"].rosters[m][12], "to_il": None}
    xs = R.move_days(src, fa_av, m, [], mv, days)
    ex = R.move_starts(src, fa_av, m, [], mv, days)
    assert ex["delta"] == sum(x["delta"] for x in xs)
    assert ex["gained"] == [x["d"] for x in xs if x["delta"] > 0]
    assert ex["lost"] == [x["d"] for x in xs if x["delta"] < 0]


# =============================================================================
# the engine's strings
# =============================================================================

def _x(**kw):
    x = {"d": date(2026, 12, 1), "nba": 6, "n": 8, "s": 8, "delta": 0, "pts": 0.0, "ins": [], "outs": [],
         "in_names": ["Add Guy"], "drop_names": ["Drop Guy"], "out_names": ["Drop Guy"], "full": False}
    x.update(kw)
    return x


def test_marks_and_the_tapped_days_line():
    up = _x(delta=1, pts=31.44, ins=["Add Guy"])
    assert al.day_kind(up) == "up" and al.DAY_MARK["up"] == "+"
    assert al.day_line(up) == ("Tue 12-01 \u00b7 8 of yours play \u00b7 Add Guy plays, Drop Guy doesn\u2019t: "
                               "+1 start (+31.4 pts).")
    down = _x(delta=-1, pts=-24.0, outs=["Drop Guy"])
    assert al.day_kind(down) == "down" and al.day_line(down).endswith(
        f"Add Guy doesn\u2019t play, Drop Guy does: {MINUS}1 start ({MINUS}24.0 pts).")
    both = _x(pts=5.0, ins=["Add Guy"], outs=["Drop Guy"])
    assert al.day_kind(both) == "same" and "both play: the same starts (+5.0 pts)." in al.day_line(both)
    neither = _x()
    assert "neither plays: the same starts." in al.day_line(neither)
    full = _x(n=11, ins=["Add Guy"], full=True)
    assert al.day_kind(full) == "full" and "no room: 11 already play, so no extra start." in al.day_line(full)
    off = _x(nba=0, n=0)
    assert al.day_kind(off) == "off" and al.day_line(off) == "Tue 12-01 \u00b7 no NBA games."
    one = _x(n=1)
    assert "1 of yours plays" in al.day_line(one)


def test_the_total_the_week_lines_and_the_14_day_week():
    assert al.games_text(4, 3) == "+1 \u00b7 4 gained, 3 lost"
    assert al.games_text(1, 3) == f"{MINUS}2 \u00b7 1 gained, 3 lost"
    assert al.games_text(0, 0) == "0 \u00b7 no day changes"
    w = W.world(today=F.TODAY)
    xs = R.move_days(w["src"], w["fa_av"], "Marcus", [], {"add": w["fa"][5], "drop": "x-nobody"}, w["wk_dates"][7])
    b = al.week_block(7, xs)
    assert len(b["days"]) == 14 and b["sub"] == "14 days" and b["line"].startswith("Wk 7 (14 days): ")
    assert b["days"][0]["col"] == 0 and all(x["col"] is None for x in b["days"][1:])
    assert [x["dow"] for x in b["days"][:7]] == list("MTWTFSS")
    assert al.between_text(date(2026, 11, 30), [7, 8], -3) == f"Joins Mon 11-30. Weeks 7\u20138: {MINUS}3 games"
    assert al.between_text(date(2026, 11, 30), [7], 1) == "Joins Mon 11-30. Week 7: +1 game"


def test_the_depth_rule_and_its_thresholds():
    assert (al.DEPTH_MAX_NET, al.DEPTH_MAX_PTS, al.DEPTH_MIN_WIN, al.DEPTH_MIN_TITLE) == (1, 20.0, 0.010, 0.005)
    assert al.is_depth(0, 5.0, 0.012, None) and al.is_depth(-1, -20.0, 0.010, None)
    assert not al.is_depth(2, 5.0, 0.05, None)                      # the days moved
    assert not al.is_depth(0, 21.0, 0.05, None)                     # the points moved (a better player)
    assert not al.is_depth(0, 5.0, 0.009, None)                     # no real gain
    assert al.is_depth(1, 3.0, None, 0.005) and not al.is_depth(1, 3.0, None, 0.004)   # Rest of season


def test_footer_strings():
    assert al.join_text({"kind": "chat", "effective": "2026-11-30"}) == "Joins Mon 11-30 (chat claim)"
    assert al.join_text({"kind": "monday", "effective": "2026-11-30"}) is None
    assert al.adds_text(2) == "Uses 1 of your 2 adds left this week"
    assert al.adds_text(1) == "Uses your last add this week"
    with pytest.raises(al.AdviceInputError):
        al.adds_text(0)
    assert al.keep_text("Drop Guy", "4%") == "Drop Guy\u2019s keep chance: 4%"


# =============================================================================
# the card, by "Play for" choice
# =============================================================================

def _view():
    from test_hub_v2_market import _payload
    p = _payload(advice=F.advice())
    F.advice_view(p)
    return p["v2"]["market"]["advice"]


def _row(cards, m, k=0):
    return next(c for c in cards if c["m"] == m)["rows"][k]


def test_a_three_week_goals_win_rows_are_its_own_pricing_week_by_week():
    # S2: every goal week's change against standing pat, adding up to the step's target
    d = {"dwp": [0.052, 0.047], "target": 0.142, "dwp_weeks": {"7": 0.052, "8": 0.047, "9": 0.043}}
    rows = al.goal_win(d, [7, 8, 9], [7, 8])
    assert rows == [("Wk 7", 0.052), ("Wk 8", 0.047), ("Wk 9", 0.043)]
    assert sum(v for _l, v in rows) == pytest.approx(d["target"])
    tile = al.day_tiles(None, rows, None)[0]
    assert [r["value"] for r in tile["rows"]] == ["+5.2%", "+4.7%", "+4.3%"]
    # a week with no matchup stays a dash; a goal week missing from the step's own pricing raises
    assert al.goal_win(dict(d, dwp_weeks={"7": 0.05, "8": None, "9": 0.04}), [7, 8, 9], [7, 8])[1] == ("Wk 8", None)
    with pytest.raises(al.AdviceInputError, match=r"no change for week\(s\) \[9\]"):
        al.goal_win(dict(d, dwp_weeks={"7": 0.05, "8": 0.04}), [7, 8, 9], [7, 8])
    # an entry priced before S2 (no dwp_weeks): Balanced's two weeks, the third a dash until the next run
    old = al.goal_win({"dwp": [0.052, 0.047], "target": 0.142}, [7, 8, 9], [7, 8])
    assert old == [("Wk 7", 0.052), ("Wk 8", 0.047), ("Wk 9", None)]
    assert al.day_tiles(None, old, None)[0]["rows"][2]["value"] == "\u2014"


# =============================================================================
# the page
# =============================================================================

def _page():
    import test_hub_v2 as T2
    from test_hub_v2_market import _payload
    p = _payload(advice=F.advice())
    F.advice_view(p)
    return T2.render(p)


# AR1 (11-30): AC1's per-card strip (market.DayCards, the per-goal cards, the strip's tap control) was
# replaced by the 3-week grid; its hub tests moved to tests/test_ar1_advice_redesign.py. The engine pieces
# above (move_days, the strings) stand.
