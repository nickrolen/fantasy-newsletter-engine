"""NT1: three straight missed games and no return date anywhere is a card Nick has to answer (Nick, 2027-01-01, on Jusuf
Nurkic: "simply force a guy to have an entry in the overrides file once he misses 3 or more games"; the numbers:
claude/LONG_ABSENCES_TEST_2027-01-01.md). No network, made-up players (the scratch league's)."""
from __future__ import annotations

import json
import sys
from datetime import date, datetime
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from modules import flag_cards as fc, gm_moves, injury_drafts as idr        # noqa: E402
from test_af1_injury_rechecks import P, UNKNOWN, League, at, on, rec_row    # noqa: E402

GAMES = [date(2026, 12, d) for d in (8, 10, 12, 14, 16, 18, 20, 22, 29)] + [date(2027, 1, 12), date(2027, 1, 14)]
TODAY = date(2026, 12, 15)
NOW = datetime.fromisoformat("2026-12-15T00:09:00-08:00")
OPEN = {"status": "card", "line": None, "back": None}


def cand(**k):
    return {"player": P, "kind": "new", "tag": "O", "nba_team": "AAA", "since": "2026-12-10", **k}


@pytest.fixture
def pick(tmp_path, monkeypatch):
    monkeypatch.setattr(idr, "precheck", lambda *a: None)

    def _pick(c=None, ck=None, s=None, days=GAMES, today=TODAY):
        return idr.ask_date(tmp_path, c or cand(), {"kind": "unknown", "injury": "right foot", **(ck or {})},
                               s or OPEN, today, NOW, {"dates": {"AAA": days}, "actuals": None})
    return _pick


def test_the_choices_by_hand(pick):
    got = pick()                                         # he missed 12-10, 12-12 and 12-14
    assert got == [
        {"label": "2 more games: back Sun 12-20 (est.)", "line": f"Injury: {P} right foot (est. no timeline), back 12/20"},
        {"label": "About 2 weeks: back Tue 12-29 (est.)", "line": f"Injury: {P} right foot (est. no timeline), back 12/29"},
        {"label": "About a month: back Tue 01-12 (est.)", "line": f"Injury: {P} right foot (est. no timeline), back 01/12"},
        {"label": "He plays Wed 12-16", "line": f"Injury: {P} plays from 12/16"}]
    assert len(got) <= 4                                 # the Worker's CHOICES_MAX
    assert not any(x.get("keep") for x in got)           # nothing but an answer


def test_who_gets_it(pick):
    assert pick(cand(since="2026-12-12")) is None        # two missed games
    assert pick(cand(tag="D")) and not pick(cand(tag="Q")) and not pick(cand(tag="OFS"))
    assert not pick(cand(kind="update")) and not pick(cand(nba_team="ZZZ"))
    assert not pick(s={**OPEN, "line": "Injury: X, back 12/20"}) and not pick(s={**OPEN, "back": "news"})
    assert not pick(ck={"kind": "season"}) and not pick(ck={"kind": "back"})
    # a date that has passed with him still out is no date
    assert pick(ck={"kind": "date", "date": "2026-12-12"}, s={**OPEN, "refused_line": "x"})
    assert len(pick(days=GAMES[:5])) == 1                # the season's last game: only "he plays"


class Lg(League):
    """The scratch league with a December schedule, and its tag record on disk as a real night has it."""

    def night(self, n, *a, **k):
        r = super().night(n, *a, **k)
        self.write()
        return r

    def write(self):
        (self.base / "output" / "tag_records.jsonl").write_text("".join(json.dumps(r) + "\n" for r in self.records))


@pytest.fixture
def lg(tmp_path, monkeypatch):
    n, lg = [3], Lg(tmp_path, monkeypatch)
    monkeypatch.setattr(fc, "team_dates", lambda base: {"AAA": GAMES, "ZZZ": GAMES})
    monkeypatch.setattr(idr, "games_out", lambda base, c, today, seen: (seen.setdefault("dates", fc.team_dates(base)), n[0])[1])
    lg.records.append(rec_row({P: "O", "Jayson Tatum": "HEALTHY"}, {}, at=at(-1).isoformat(), run="r-1"))
    lg.write()
    lg.n = n
    return lg


def test_it_stays_until_he_answers_then_the_entry_is_saved(lg):
    lg.n[0] = 1
    assert not lg.night(0, UNKNOWN).pushed               # one night out: the note, no card
    lg.n[0] = 3
    c, = lg.night(1, UNKNOWN).pushed
    assert c["card"] == "flag" and c["flag_kind"] == "entry-check" and c["title"] == "Out, no timeline: pick a date"
    assert "the engine has him healthy" in c["note"] and "His entry" not in c["note"] and len(c["title"]) <= 60
    assert all(len(x["label"]) <= 80 for x in c["choices"])
    r = lg.night(2, UNKNOWN)                             # no answer: he is asked again, with that day's dates
    assert [x["player"] for x in r.pushed] == [P] and r.out["coverage"]["missed"] == []
    assert "1 waiting for you" in r.out["line"]
    line = r.pushed[0]["choices"][0]["line"]
    res = gm_moves.apply_receipt(lg.base, {"id": "B" * 22, "code": "K7Q9", "manager": "Nick", "kind": "injury",
                                           "text": line, "confirmed_at": at(2).isoformat(), "card": "flag",
                                           "key": r.pushed[0]["key"]}, at(2))
    assert res["verdict"] == "applied", res
    e = lg.entry()
    assert f"{e['return_date'][5:7]}/{e['return_date'][8:10]}" == line[-5:] and "est. no timeline" in str(e)
    lg.settle("applied")
    r = lg.night(3, UNKNOWN)
    assert r.pushed == [] and "waiting" not in r.out["line"]


def test_he_plays_is_an_answer_too(lg):
    c, = lg.night(1, UNKNOWN).pushed
    line = c["choices"][-1]["line"]
    assert " plays from " in line
    res = gm_moves.apply_receipt(lg.base, {"id": "C" * 22, "code": "K7Q8", "manager": "Nick", "kind": "injury",
                                           "text": line, "confirmed_at": at(1).isoformat(), "card": "flag",
                                           "key": c["key"]}, at(1))
    assert res["verdict"] == "applied", res


def test_a_date_in_the_news_still_wins(lg):
    c, = lg.night(1, on("2026-12-28")).pushed
    assert c.get("card") != "flag" and c["saveable"] and c["line"].endswith("back 12/28")
