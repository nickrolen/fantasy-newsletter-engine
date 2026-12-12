"""Nick 12-12: Matchups > Box score let him open a no-game Wednesday (an all-zeros
night, because every day up to the logs' last day counted as banked) but not a
no-game Friday (after the last day). A day with no NBA game now has its own chip:
grayed, "no NBA games", never a night to open, before or after the last banked
day; days with games keep the old rule. Future weeks' previews skip such days too."""
from __future__ import annotations

import copy
from datetime import date
from types import SimpleNamespace

import pytest

import hub_v2_box_fixture as BF

from modules import box_score as bx
from modules.hub_v2 import box_parts as bp, page_box as pb, preview_parts as pp


@pytest.fixture(scope="module")
def I():
    return BF.inputs()


def _parts(x, mid="w7-0"):
    return bp.matchup_parts(x, mid, team_of=BF.TEAMS, card_of=lambda n: None,
                            values=dict(zip(BF.ORDER, BF.VALUES)), today=None)


def test_no_game_days_reads_the_schedule_and_is_soft():
    sched = {"2026-12-09": [], "2026-12-10": [{"home": "BOS", "away": "NYK"}]}
    I = SimpleNamespace(S=SimpleNamespace(data=SimpleNamespace(
        get_nba_games_for_date=lambda d: sched.get(d.isoformat(), []))))
    assert bx.no_game_days(I, ["2026-12-09", "2026-12-10", "2026-12-11"]) == ["2026-12-09", "2026-12-11"]
    assert bx.no_game_days(SimpleNamespace(S=SimpleNamespace(data=None)), ["2026-12-09"]) == []

    def boom(d):
        raise ValueError("no schedule")
    I2 = SimpleNamespace(S=SimpleNamespace(data=SimpleNamespace(get_nba_games_for_date=boom)))
    assert bx.no_game_days(I2, ["2026-12-09"]) == []


def test_a_banked_day_with_no_games_is_gray_and_has_no_night(I):
    x = copy.deepcopy(bx.week_views(I, 7)[0])
    banked = list(x["banked"])
    assert len(banked) >= 2
    off = banked[1]
    x["no_games"] = [off]
    mp = _parts(x)
    chip = next(c for c in mp["chips"] if c["key"] == off)
    assert chip["off"] and not chip["on"] and chip["aria"].endswith("no NBA games")
    assert off not in mp["views"]
    for d in banked:
        if d != off:
            c = next(c for c in mp["chips"] if c["key"] == d)
            assert c["on"] and not c.get("off") and d in mp["views"]


def test_the_frame_never_links_a_no_game_day(I, monkeypatch):
    x = copy.deepcopy(bx.week_views(I, 7)[0])
    off = x["banked"][0]
    x["no_games"] = [off]
    mp = _parts(x)
    # a preview can't turn it into a projected night either
    pp.attach(mp, {off: {"kind": "preview_night"}}, off)
    chip = next(c for c in mp["chips"] if c["key"] == off)
    assert not chip.get("fut") and off not in mp["views"]
    asked = []

    def ref_of(k):
        asked.append(k)
        return None
    monkeypatch.setattr(pb, "any_view_html", lambda *a, **k: "")
    html = pb.frame_html(mp, BF.TEAMS, ref_of, "", None)
    assert off not in asked
    btn = next(b for b in html.split("<button")[1:] if f'data-bx-day="{off}"' in b)
    assert 'aria-disabled="true"' in btn and "data-off" in btn and 'title="No NBA games"' in btn


def test_a_future_weeks_no_game_day_is_not_projected(monkeypatch):
    days = [date(2026, 12, 14), date(2026, 12, 15)]
    I = SimpleNamespace(today=date(2026, 12, 12), src=SimpleNamespace(nba=lambda d: 0 if d.day == 15 else 5))
    monkeypatch.setattr(pp, "week_view", lambda *a, **k: {"kind": "preview_week"})
    monkeypatch.setattr(pp, "night", lambda *a, **k: {"kind": "preview_night"})
    mp = pp.future_parts(I, "w8-0", "A", "B", days, "Week 8")
    c14 = next(c for c in mp["chips"] if c["key"] == "2026-12-14")
    c15 = next(c for c in mp["chips"] if c["key"] == "2026-12-15")
    assert c14["fut"] and "2026-12-14" in mp["views"]
    assert c15["off"] and not c15.get("fut") and "2026-12-15" not in mp["views"]
