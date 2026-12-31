"""12-31 (claude/MANAGED_BACK_TO_BACKS_2026-12-31.md): sitting a back-to-back's second night for "Management" costs that
game only, as a rest night does."""
from datetime import date

import pytest

from modules import nba_injury_report as nr
from modules.fetch_injury_statuses import Tags

D = [date(2026, 12, 27), date(2026, 12, 29), date(2026, 12, 30), date(2027, 1, 1), date(2027, 1, 4)]
FIRST, SECOND, NEXT = "2026-12-29", "2026-12-30", "2027-01-01"
WHY = "Injury/Illness - Low Back/Sciatica Management"
PHI, NYK = "Philadelphia 76ers", "New York Knicks"
OTHER = lambda d: ("Gus Ivy", "Out", d, "Injury/Illness - Left Foot; Sprain", NYK)          # noqa: E731
IS = {"night": SECOND, "back": NEXT}


def rep(filed, *entries):
    return {"run_id": filed, "outcome": "ok", "filed_at": f"{filed}-05:00", "not_submitted": [],
            "entries": [{"player": e[0], "status": e[1], "game_date": e[2], "reason": e[3],
                         "team": e[4] if len(e) > 4 else PHI} for e in entries]}


def out(rows, tag, today, *, entry=False, days=D):
    r = dict(rows[-1], rest_listings=nr.rest_listings(rows))
    a = nr.assess(r, Tags({"Ann Oak": tag}, {}), {"Nick": ["Ann Oak"]}, lambda n: False, today, {"Ann Oak": "PHI"},
                  cfg={"stale_hours": 72}, team_dates={"PHI": days}, override_out_on_date=lambda n, d: entry)
    return a["rest_out"].get("Ann Oak")


def night(status="Questionable", why=WHY, first=FIRST):
    return [rep("2026-12-29T18:15", *([("Ann Oak", status, first, WHY)] if status else []), OTHER(FIRST)),
            rep("2026-12-30T18:15", ("Ann Oak", "Out", SECOND, why), OTHER(SECOND))]


def test_he_misses_that_game_only():
    assert out(night(), "O", date(2026, 12, 30)) == IS
    for tag in ("O", "Q", "D"):
        assert out(night(), tag, date(2026, 12, 31)) == IS                   # LeBron, 12-31: Yahoo had him Q
    assert out(night(status=None), "Q", date(2026, 12, 31)) == IS            # not on the first night's report at all
    assert out(night(), "HEALTHY", date(2026, 12, 31)) is None               # nothing left to stop


def test_what_is_not_one():
    today = date(2026, 12, 31)
    assert out(night(status="Out"), "O", today) is None                      # he sat the first night too
    assert out(night(why="Injury/Illness - Low Back; Soreness"), "O", today) is None
    assert out(night(), "O", today, days=[D[0], D[2], D[3]]) is None          # no game the night before
    assert out(night()[1:], "O", today) is None                              # no report of the first night: not known
    assert out(night(), "OFS", today) is None
    assert out(night(), "O", today, entry=True) is None                      # Nick's injury entry wins


@pytest.mark.parametrize("status", ["Questionable", "Doubtful", "Out", "Available"])
def test_a_later_report_that_lists_him_decides(status):
    rows = night() + [rep("2026-12-31T17:15", ("Ann Oak", status, NEXT, WHY), OTHER(NEXT))]
    assert out(rows, "Q", date(2026, 12, 31)) is None
    rows = night() + [rep("2026-12-30T20:15", ("Ann Oak", "Available", SECOND, WHY), OTHER(SECOND))]
    assert out(rows, "Q", date(2026, 12, 31)) is None                        # cleared late that night


def test_a_first_night_he_was_scratched_from_late_counts_as_sat():
    rows = night()
    rows.insert(1, rep("2026-12-29T21:15", ("Ann Oak", "Out", FIRST, WHY), OTHER(FIRST)))
    assert out(rows, "O", date(2026, 12, 31)) is None
