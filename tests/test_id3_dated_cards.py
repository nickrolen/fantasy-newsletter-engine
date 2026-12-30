"""ID3 (Nick 12-30: "definitely a flaw in the cards"; "I wish that was an option on the cards as well"): a passed
re-evaluation window never moves an entry (Franz Wagner), "questionable" is not a return date (Jalen Duren), and a new
date on an entry he has is one of three taps: change it, keep it, remove it. No network."""
from __future__ import annotations

import sys
from datetime import date
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tests"))

from modules import flag_cards as fc                     # noqa: E402
from modules import injury_drafts as idr                 # noqa: E402
from test_af1_injury_rechecks import League, P, SRCH, ans, entry, on, span  # noqa: E402
from test_af3_airtight import receipt                    # noqa: E402
from test_id1_injury_drafts import DRAFTS                # noqa: E402

DUREN = "Duren (hamstring) is questionable for Wednesday's game against the Pelicans."
OLD = span(7, 10, "days", "2026-12-01", "reeval")        # the window ended 12-11; + 7 days = 12-18


@pytest.mark.parametrize("quote,want", [
    (DUREN, True), ("listed as questionable to return Wednesday", True), ("will be a game-time decision Friday", True),
    ("is expected to be questionable for Friday", True), ("day-to-day with a sore ankle", True),
    ("questionable but expected to play Friday", False), ("is probable for Friday", False), ("his words", False),
    ("upgraded from questionable to probable", False), ("Questionable Quadriceps Est. return Dec 29", False),
    ("is targeting a Jan. 3 return", False), ("", False)])
def test_status_only(quote, want):
    assert idr.status_only(quote) is want


def test_questionable_gives_no_date():
    a = on("2026-12-30")
    a["return"]["quote"] = DUREN
    ck = idr.check_answer(a, SRCH, date(2026, 12, 30), reeval_buffer_days=7, trusted_domains=DRAFTS["trusted_domains"])
    assert (ck["kind"], ck["date"], ck["status_only"]) == ("unknown", None, True) and ck["quote"]
    assert "for a game is NOT a return date" in idr.RULES


def test_duren_is_asked_keep_or_remove_and_never_given_the_game(tmp_path, monkeypatch):
    lg = League(tmp_path, monkeypatch, entries=[entry("2026-12-17")])    # due in 2 days, still O
    a = on("2026-12-15")
    a["return"]["quote"] = DUREN
    (c,) = lg.night(1, a).pushed
    assert [x["label"] for x in c["choices"]] == ["Keep entry as is", "Remove entry"]
    assert c["title"] == "Check his entry" and c["news"]["return_text"].startswith("Questionable, with no return date")
    assert receipt(lg, c, 1.3, choice=1)["verdict"] == "applied" and lg.entry() is None


def test_franz_a_passed_window_never_moves_his_entry(tmp_path, monkeypatch):
    lg = League(tmp_path, monkeypatch, entries=[entry("2026-12-28", updated="2026-12-10T06:00:00-08:00")])
    r = lg.night(0, OLD)                                 # a routine re-check: his entry stands, no card
    assert r.calls == [P] and r.pushed == []
    ck = lg.drafts()[-1]["checked"]
    assert (ck["kind"], ck["date"], ck["window_passed"], ck["reeval_end"]) == ("reeval", None, "7-10 days from 12-01", "2026-12-11")
    assert lg.entry()["return_date"] == "2026-12-28"


def test_a_passed_window_when_his_entry_is_due_asks(tmp_path, monkeypatch):
    lg = League(tmp_path, monkeypatch, entries=[entry("2026-12-16", updated="2026-12-10T06:00:00-08:00")])
    (c,) = lg.night(0, OLD).pushed
    assert [x["label"] for x in c["choices"]] == ["Keep entry as is", "Remove entry"]
    assert c["news"]["return_text"].startswith("No new date: his re-evaluation (7-10 days from 12-01) has passed")


def test_the_windows_last_day_is_not_past_and_a_new_player_keeps_the_estimate(tmp_path, monkeypatch):
    ck = {"kind": "reeval", "date": "2026-12-21", "reeval_end": "2026-12-14", "basis": "x", "estimate": "re-eval"}
    assert idr.window_passed({"kind": "update"}, ck, date(2026, 12, 14)) is ck
    assert idr.window_passed({"kind": "update"}, ck, date(2026, 12, 15))["date"] is None
    assert idr.window_passed({"kind": "new"}, ck, date(2026, 12, 15)) is ck
    (c,) = League(tmp_path, monkeypatch).night(0, OLD).pushed           # Coby White's shape: no entry yet
    assert c["line"].endswith("back 12/18") and c["saveable"]


@pytest.mark.parametrize("choice,after", [(0, "2027-01-08"), (1, "2026-12-28"), (2, None)])
def test_a_new_date_is_one_of_three_taps(tmp_path, monkeypatch, choice, after):
    lg = League(tmp_path, monkeypatch, entries=[entry("2026-12-28", updated="2026-12-10T06:00:00-08:00")])
    monkeypatch.setattr(fc, "team_dates", lambda base: {"AAA": [date(2026, 12, 15), date(2027, 1, 9)]})
    (c,) = lg.night(0, on("2027-01-08")).pushed
    assert c["title"] == "Change his return date?"
    assert [(x["label"], x.get("line")) for x in c["choices"]] == [
        ("Change to Fri 01-08", f"Injury: {P} back 01/08"), ("Keep entry as is", None), ("Remove entry", f"Injury remove: {P}")]
    assert c["note"].startswith("His entry: back Mon 12-28.")
    res = receipt(lg, c, 0.3, choice=choice)
    assert res["verdict"] == "applied"
    assert (lg.entry() or {}).get("return_date") == after
    lg.settle("applied")
    if after:                                            # settled: the same news doesn't ask again (removed, he is a new question)
        assert lg.night(4, on("2027-01-08")).pushed == []


def test_game_text(monkeypatch):
    monkeypatch.setattr(fc, "team_dates", lambda base: {"ORL": [date(2026, 12, 29), date(2026, 12, 31), date(2027, 1, 3)]})
    t = date(2026, 12, 30)
    assert idr.game_text(".", "ORL", t) == "His team's next game: Thu 12-31."
    assert idr.game_text(".", "orl", t, date(2026, 12, 30)) == "His team's next game: Thu 12-31. No game Wed 12-30."
    assert idr.game_text(".", "ORL", t, date(2027, 1, 2)) == "His team's next game: Thu 12-31. No game Sat 01-02: he'd play Sun 01-03."
    assert idr.game_text(".", "ORL", date(2026, 12, 31), date(2026, 12, 31)) == "His team's next game: today."
    assert idr.game_text(".", None, t) is None
