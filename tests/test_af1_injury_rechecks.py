"""tests/test_af1_injury_rechecks.py -- AF1 parts 3 and 4: the injury drafter never misses a news change
(claude/HANDOFF_AF1_ADVICE_AND_INJURY_DRAFT_FIXES_2026-12-16.md Part 3, claude/HANDOFF_AF1_ADDENDUM_REEVAL_2026-12-16.md).

  A. THE RE-CHECKS, one per path, each a card on changed news and quiet ("same") on unchanged news: a no-date card
     (cancelled, open, expired, not sent), a dated card (expired, cancelled, ignored), an entry 10 days out, an
     entry whose date passed, a second injury, a kept flag; the order, the cap, the names held back; the config.
  B. A RE-EVALUATION is its own kind: the engine dates it a week after the window, conservatively; the window's end
     brings a check; a stated date replaces it.
  C. A CARD'S FIRST CHOICE never contradicts its news, over every card shape.
No network and no model: the API, the Worker and GitHub are faked (test_id1's). Made-up players.
"""
from __future__ import annotations

import itertools
import json
import sys
from datetime import date, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))
sys.path.insert(0, str(ROOT / "tests"))

from modules import flag_cards as fc                     # noqa: E402
from modules import gm_issue, gm_moves                   # noqa: E402
from modules import injury_drafts as idr                 # noqa: E402
from modules import open_flags as of                     # noqa: E402
from modules import phone_entries as pe                  # noqa: E402
from test_id1_injury_drafts import (DRAFTS, ENV, ESPN, INJ, LA, Fake, Worker, cfg_full, league, rec_row, report)  # noqa: E402

D0 = datetime(2026, 12, 14, 0, 10, tzinfo=LA)            # the first night (a nightly, a few minutes after midnight)
P = "Alpha Player"                                       # rostered (Nick)


@pytest.fixture(autouse=True)
def _a_no_date_card_on_the_first_night(monkeypatch):
    """IC1 (1-01) holds a new player's "no date" card until he has missed 3 games (tests/test_ic1_new_news.py); these
    tests are about what came before it."""
    monkeypatch.setattr(idr, "NO_DATE_GAMES", 0)



def at(n: float) -> datetime:
    return D0 + timedelta(days=n)


# --- the news, as the model answers it --------------------------------------------------------------------------

def ans(kind, *, reason="As reported.", **ret):
    body = {"kind": kind, "source": None if kind == "unknown" else 1, "quote": "" if kind == "unknown" else "his words"}
    return {"injury": "left ankle sprain", "return": {**body, **ret}, "reason": reason, "confidence": "high",
            "sources": [{"n": 1, "title": "Update", "outlet": "ESPN", "date": "2026-12-14", "url": ESPN}]}


UNKNOWN = ans("unknown", reason="Day-to-day; no timetable.")
SEASON = ans("season")


def on(d):
    return ans("date", date=d)


def span(lo, hi, unit, frm, kind="range"):
    return ans(kind, low=lo, high=hi, unit=unit, **{"from": frm})


def line_of(c):
    """A card's entry: its own line, or (Nick 12-30: a new date on an entry he has is one of three taps) its first choice's."""
    return c.get("line") or c["choices"][0].get("line")


REEVAL = span(10, 14, "days", "2026-12-14", "reeval")


class League:
    """The scratch league over several nights: the tags, the entries and the fake Worker's card states carry over."""

    def __init__(self, tmp_path, monkeypatch, entries=(), tag="O", cfg=None):
        self.base = league(tmp_path, entries=list(entries), rosters={"Nick": [P], "Hayden": ["Jayson Tatum"]})
        (self.base / "output" / "tag_records.jsonl").write_text("")            # injury_change's rest writer reads it
        self.mp, self.cfg, self.tags, self.records = monkeypatch, cfg or cfg_full(), {P: tag}, []
        self.fas = {"Derrick White": "HEALTHY", "Nikola Jokic": "HEALTHY", "Coby White": "HEALTHY"}
        self.states, self.calls = {}, []

    def night(self, n, answer=UNKNOWN, *, rep=None, tags=None, fas=None, fail_push=False, cfg=None):
        """One nightly run at D0 + n days: {"out", "pushed" (the cards sent), "calls" (the players checked)}."""
        self.tags.update(tags or {})
        self.fas.update(fas or {})
        now = at(n)
        ros = {"Jayson Tatum": "HEALTHY", **self.tags}
        self.records.append(rec_row(ros, dict(self.fas), at=now.isoformat(), run=f"r{n}"))
        w = Worker(states=[{"key": k, "state": v, "code": None, "reason": None} for k, v in self.states.items()],
                   fail_push=fail_push)
        self.mp.setattr(gm_issue, "_call", w)
        called = []

        def answer_for(c):
            called.append(c["player"])
            a = answer(c["player"]) if callable(answer) else answer
            return a, [(ESPN, "Update")]
        out = idr.run(self.base, now, run_id=f"n{n}", client=Fake(answer_for), env=ENV, cfg_full=cfg or self.cfg,
                      records=list(self.records), report=rep or report())
        cards = [d for p in w.pushed for d in p["drafts"]]
        for d in cards:
            self.states[d["key"]] = "checked"
        return SimpleNamespace(out=out, pushed=cards, calls=called, push=w.pushed)

    def settle(self, state):
        """His newest card's state on the Worker."""
        self.states[self.drafts()[-1]["key"]] = state

    def drafts(self, player=P):
        return [d for d in idr.read_record(self.base)["drafts"] if d["player"] == player]

    def entry(self):
        blob = json.loads((self.base / "config" / "INJURY_OVERRIDES.json").read_text())
        return next((e for e in blob["players"] if e["player_name"] == P), None)

    def save(self, line, n, code="K7Q2"):
        """Nick's Save, through the phone path."""
        when = at(n)
        res = gm_moves.apply_receipt(self.base, {"id": "A" * 22, "code": code, "manager": "Nick", "kind": "injury",
                                                 "text": line, "confirmed_at": when.isoformat()}, when)
        assert res["verdict"] == "applied", res
        return res


@pytest.fixture
def lg(tmp_path, monkeypatch):
    return League(tmp_path, monkeypatch)


def entry(back, updated="2026-12-14T06:00:00-08:00", name=P):
    return {"player_name": name, "nba_team": "AAA", "out_weeks": [8], "notes": "ankle", "return_week": 9,
            "return_games": 1, "total_week_games": 3, "return_notes": "", "return_date": back, "updated_at": updated}


# =============================================================================
# A. the re-checks
# =============================================================================

def test_jj_a_cancelled_no_date_card_is_checked_again_the_next_day(lg):
    """Jalen Johnson, 12-13: "No return date in the news", cancelled; the 10-14 days news came the next day."""
    r = lg.night(0)
    assert r.calls == [P] and [c["why_not"] for c in r.pushed] == ["No return date in the news yet: nothing to save."]
    lg.settle("cancelled")
    r = lg.night(1, on("2026-12-28"))
    assert [c["line"] for c in r.pushed] == [f"Injury: {P} left ankle sprain, back 12/28"]


def test_jj_unchanged_stays_quiet_and_is_looked_at_again_every_day(lg):
    lg.night(0)
    lg.settle("cancelled")
    for n in (1, 2, 3):
        r = lg.night(n)
        assert r.calls == [P] and r.pushed == [] and lg.drafts()[-1]["status"] == "same"
        assert r.out["same"] == 1 and "(same)" in r.out["detail"]
    r = lg.night(4, on("2026-12-28"))
    assert r.pushed[0]["saveable"]


@pytest.mark.parametrize("state", ["checked", "expired", "cancelled", "refused"])
def test_wagner_a_no_date_card_is_checked_again_whatever_its_state(lg, state):
    """Franz Wagner, 12-13: his card was still open when the 7-10 days news came."""
    lg.night(0)
    lg.settle(state)
    assert lg.night(0.4).calls == []                                    # the same league day: not twice
    r = lg.night(1, span(7, 10, "days", "2026-12-14"))
    assert r.calls == [P] and r.pushed[0]["line"].endswith("back 12/24")


def test_a_no_date_card_never_sent_is_checked_again_and_the_new_one_goes(lg):
    lg.night(0, fail_push=True)
    assert not lg.drafts()[-1]["pushed"]
    r = lg.night(1, on("2026-12-28"))
    assert [c["line"] for c in r.pushed] == [f"Injury: {P} left ankle sprain, back 12/28"]      # only tonight's
    assert lg.drafts()[0]["superseded"]
    assert lg.night(2).pushed == []                                     # ... and the old one never comes back


@pytest.mark.parametrize("state", ["cancelled", "checked"])          # checked: ignored, still waiting (expired: AF3)
def test_a_dated_card_not_saved_is_checked_again_after_three_days(lg, state):
    assert lg.night(0, on("2026-12-28")).pushed[0]["saveable"]
    lg.settle(state)
    for n in (1, 2):
        r = lg.night(n)
        assert r.calls == [] and any(b["player"] == P and b["why"].endswith("re-check due 12-17")
                                     for b in r.out["blocked_list"])
    r = lg.night(3, on("2026-12-28"))                                   # the same date: quiet, the next interval starts
    assert r.calls == [P] and r.pushed == [] and lg.drafts()[-1]["status"] == "same"
    assert lg.night(5).calls == [] and lg.drafts()[-1]["checked"]["date"] == "2026-12-28"
    r = lg.night(6, on("2027-01-04"))                                   # a new date: a card
    assert [c["line"] for c in r.pushed] == [f"Injury: {P} left ankle sprain, back 01/04"]


def test_the_comparison_is_the_date_never_the_text_and_a_lost_timeline_is_quiet(lg):
    lg.night(0, on("2026-12-28"))
    lg.settle("cancelled")
    r = lg.night(3, span(2, 2, "weeks", "2026-12-14"))                  # other words, the same day
    assert r.calls == [P] and r.pushed == []
    r = lg.night(6)                                                     # no timeline now: nothing new to act on
    assert r.calls == [P] and r.pushed == [] and lg.drafts()[-1]["status"] == "same"
    assert lg.night(7, on("2026-12-28")).pushed == []                   # he has seen 12-28
    r = lg.night(10, SEASON)
    assert [c["line"] for c in r.pushed] == [f"Injury: {P} left ankle sprain, out for season"]


def test_a_setback_is_seen_on_day_four_and_no_change_is_quiet(tmp_path, monkeypatch):
    for k, (news, card) in enumerate([(on("2027-01-10"), f"Injury: {P} back 01/10"), (on("2026-12-24"), None)]):
        lg = League(tmp_path / str(k), monkeypatch, entries=[entry("2026-12-24")])    # back in 10 days
        for n in (0, 1, 2, 3):
            r = lg.night(n)
            assert r.calls == []
            assert {"player": P, "why": "re-check due 12-18"} in r.out["blocked_list"]
        r = lg.night(4, news)
        assert r.calls == [P] and [line_of(c) for c in r.pushed] == ([card] if card else [])
        d = lg.drafts()[-1]
        assert (d["kind"], d["trigger"], d["rule"]) == ("update", "recheck-entry", "entry")
        assert d["status"] == ("card" if card else "same")
        assert lg.night(7).calls == []                                  # that check starts the next interval
    lg = League(tmp_path / "q", monkeypatch, entries=[entry("2026-12-24")], tag="Q")
    assert lg.night(5).calls == []                                      # a Q with no report Out: left out (gap d)
    r = lg.night(6, rep=report((P, "Out", "2026-12-21", INJ)))          # the report has him out: checked
    assert r.calls == [P]


def test_an_update_he_cancelled_is_not_sent_again_until_the_news_moves(tmp_path, monkeypatch):
    lg = League(tmp_path, monkeypatch, entries=[entry("2026-12-30")])
    assert len(lg.night(4, on("2027-01-05")).pushed) == 1
    lg.settle("cancelled")
    r = lg.night(8, on("2027-01-05"))
    assert r.calls == [P] and r.pushed == [] and lg.drafts()[-1]["status"] == "same"
    assert [line_of(c) for c in lg.night(12, on("2027-01-08")).pushed] == [f"Injury: {P} back 01/08"]


def test_an_entry_whose_date_passed_since_its_last_check_is_checked_the_next_day(tmp_path, monkeypatch):
    lg = League(tmp_path, monkeypatch, entries=[entry("2026-12-17")])
    r = lg.night(1, on("2026-12-17"))                                   # due in 2 days: the news agrees
    assert r.calls == [P] and r.pushed == [] and lg.drafts()[-1]["status"] == "unchanged"
    assert lg.night(2).calls == [] and lg.night(3).calls == []
    r = lg.night(4, on("2026-12-26"))                                   # 12-18: it passed and he is still O
    assert r.calls == [P] and lg.drafts()[-1]["rule"] == "passed"
    assert [line_of(c) for c in r.pushed] == [f"Injury: {P} back 12/26"]


def test_a_second_injury_is_a_new_absence_and_says_so_again(lg):
    lg.night(0)
    lg.settle("expired")
    lg.night(1, tags={P: "HEALTHY"})
    lg.night(10, tags={P: "HEALTHY"})
    r = lg.night(20, tags={P: "O"})                                     # the same words, another injury: a card
    assert r.calls == [P] and len(r.pushed) == 1 and lg.drafts()[-1]["rule"] == "first"


def test_an_unreadable_answer_and_a_failed_call_hold_nobody(lg):
    r = lg.night(0, "no json here")
    assert lg.drafts()[-1]["status"] == "bad-answer" and r.pushed == []
    r = lg.night(1)
    assert r.calls == [P] and len(r.pushed) == 1                        # he has seen nothing yet: the no-date card


def test_playing_again_or_healthy_ends_the_re_checks(lg):
    lg.night(0)
    r = lg.night(1, tags={P: "HEALTHY"})
    assert r.calls == [] and r.out["blocked_list"] == []


def test_a_free_agent_with_an_entry_is_checked_below_the_stash_bar_too(tmp_path, monkeypatch):
    """CJ McCollum (23.3 FPPG, under the 26 bar), 12-16: once his passed-date flag closed, nothing looked at him."""
    c = cfg_full()
    c["live_refresh"] = json.loads(json.dumps(c["live_refresh"]))
    c["live_refresh"]["o_nudge"]["free_agent_min_projected_fppg"] = 31.0          # the scratch league's are 30.0
    lg = League(tmp_path, monkeypatch, entries=[entry("2026-12-29", name="Derrick White")], tag="HEALTHY", cfg=c)
    r = lg.night(4, on("2027-01-05"), fas={"Derrick White": "O", "Nikola Jokic": "O"})
    assert r.calls == ["Derrick White"]                                   # Jokic: no entry, under the bar
    assert [line_of(x) for x in r.pushed] == ["Injury: Derrick White back 01/05"]


def test_the_report_listing_him_out_again_is_no_change_and_probable_is(lg):
    lg.night(0, on("2026-12-28"))
    lg.settle("cancelled")
    assert lg.night(1, rep=report((P, "Out", "2026-12-15", INJ))).calls == []
    r = lg.night(2, rep=report((P, "Probable", "2026-12-17", "")))
    assert r.calls == [P] and lg.drafts()[-1]["rule"] == "changed"


def test_a_player_held_back_by_a_ruling_is_named_too(lg):
    blob = json.loads((lg.base / "config" / "INJURY_OVERRIDES.json").read_text())
    blob["plays"] = [{"player_name": P, "nba_team": "AAA", "plays_from": "2026-12-14", "tag_at_entry": "O",
                      "set_at": "x", "set_by": "x"}]
    (lg.base / "config" / "INJURY_OVERRIDES.json").write_text(json.dumps(blob))
    r = lg.night(0)
    assert r.calls == [] and r.out["blocked_list"] == [{"player": P, "why": "you ruled he plays"}]


def test_the_order_first_timers_then_rostered_then_the_longest_unchecked_and_the_caps_names(lg):
    six = cfg_full(per_night=2)
    lg.night(0, fas={"Derrick White": "O"}, cfg=cfg_full(per_night=6))       # Alpha (rostered) and Derrick: checked
    r = lg.night(1, fas={"Nikola Jokic": "O"}, cfg=six)
    assert r.calls == ["Nikola Jokic", P]                               # a first-timer (a free agent), then rostered
    held = {b["player"]: b["why"] for b in r.out["blocked_list"]}
    assert held == {"Derrick White": "over tonight's limit of 2: next in line"}
    assert "held back: Derrick White (over tonight's limit of 2: next in line)" in r.out["detail"]
    assert idr.read_record(lg.base)["last_run"]["held_back"] == r.out["blocked_list"]
    r = lg.night(2, cfg=six)                                            # rostered before free agents ...
    assert r.calls == [P, "Derrick White"]                              # ... then the longest unchecked: never starved
    r = lg.night(3, cfg=six)
    assert r.calls == [P, "Nikola Jokic"]


def test_the_runs_line_names_each_held_back_player_with_his_reason(lg):
    lg.night(0, lambda p: UNKNOWN if p == P else on("2026-12-30"), fas={"Derrick White": "O"})
    r = lg.night(1)
    assert r.calls == [P]
    assert "held back: Derrick White (his card is open; re-check due 12-17)" in r.out["detail"]
    dry = idr.run(lg.base, at(1.1), run_id="x", dry_run=True, cfg_full=lg.cfg, records=lg.records, report=report())
    assert "held back: " in dry["detail"] and f"{P} (his card" not in dry["detail"]      # 'same' tonight: not open
    assert {b["player"] for b in dry["blocked_list"]} == {P, "Derrick White"}


def test_the_three_keys_are_required_and_checked_and_zero_is_never(tmp_path, monkeypatch):
    for k in ("recheck_dated_days", "recheck_entry_days", "reeval_buffer_days"):
        c = cfg_full()
        del c["injury_drafts"][k]
        with pytest.raises(idr.InjuryDraftsConfigError, match=f"{k} is required"):
            idr.config(c)
        for bad in (-1, 2.5, True, "3"):
            with pytest.raises(idr.InjuryDraftsConfigError, match=k):
                idr.config(cfg_full(**{k: bad}))
        assert f"_{k}" in json.loads((ROOT / "config" / "league_config.json").read_text(encoding="utf-8"))["injury_drafts"]
    real = idr.config()
    assert (real["recheck_no_date_days"], real["recheck_dated_days"], real["recheck_entry_days"],
            real["reeval_buffer_days"]) == (1, 3, 4, 7)
    lg = League(tmp_path, monkeypatch, entries=[entry("2027-01-20")], cfg=cfg_full(recheck_entry_days=0))
    r = lg.night(30)
    assert r.calls == [] and r.out["blocked_list"] == [{"player": P, "why": "re-checks are off in the config"}]


# =============================================================================
# B. a re-evaluation
# =============================================================================

SRCH = {idr.norm_url(ESPN): {"url": ESPN, "title": "Update"}}


def check(a, today=date(2026, 12, 14), buffer=7):
    return idr.check_answer(a, SRCH, today, reeval_buffer_days=buffer, trusted_domains=DRAFTS["trusted_domains"])


def test_the_engine_dates_a_re_evaluation_a_week_after_its_window():
    ck = check(REEVAL)
    assert (ck["kind"], ck["reeval_end"], ck["date"], ck["estimate"]) == ("reeval", "2026-12-28", "2027-01-04", "re-eval")
    ck = check(ans("reeval", date="2026-12-24"))
    assert (ck["reeval_end"], ck["date"]) == ("2026-12-24", "2026-12-31")
    assert check(REEVAL, buffer=0)["date"] == "2026-12-28"                       # 0: the window's end
    ck = check(span(2, 2, "weeks", "2026-12-10", "reeval"))
    assert ck["reeval_end"] == "2026-12-24" and ck["basis"] == "2 weeks from 12-10"
    with pytest.raises(idr.InjuryDraftsConfigError, match="reeval_buffer_days"):      # never defaulted
        idr.check_answer(REEVAL, SRCH, date(2026, 12, 14), trusted_domains=DRAFTS["trusted_domains"])


def test_a_re_evaluation_keeps_a_ranges_accuracy_rules():
    for bad in ({**REEVAL, "return": {**REEVAL["return"], "quote": ""}},
                {**REEVAL, "return": {**REEVAL["return"], "source": None}},
                {**REEVAL, "sources": [{**REEVAL["sources"][0], "url": "https://made-up.example.com/x"}]},
                span(10, 14, "days", "2026-12-20", "reeval"),            # from a day to come
                span(14, 10, "days", "2026-12-14", "reeval"),
                ans("reeval"), ans("reeval", date="2026-09-01")):
        ck = check(bad)
        assert ck["no_source"] and ck["date"] is None and "reeval_end" not in ck, bad
        assert idr.entry_line({"kind": "new", "player": P}, ck, date(2026, 12, 14))[1] is None


def test_the_prompt_asks_for_the_re_evaluation_and_orders_the_kinds():
    r = idr.RULES
    assert r.index('"date":') < r.index('"range":') < r.index('"season":') < r.index('"reeval":') < r.index('"unknown":')
    for s in ("A stated return date always beats a re-evaluation", "It is NOT a return date: do not add time to it",
              "only when no source gives any timeline at all", "or is probable for",
              '"kind": "back|date|range|season|reeval|unknown"'):
        assert s in r, s
    assert "answer\n     unknown" not in r and "re-evaluation date is NOT" not in r           # the old rule 2
    assert set(idr.KINDS) == {"back", "date", "range", "season", "reeval", "unknown"}


def test_jj_re_evaluated_in_10_to_14_days_is_a_saveable_card_and_the_window_brings_the_real_date(lg):
    lg.night(-1)                                                        # 12-13: no date; he cancels it
    lg.settle("cancelled")
    r = lg.night(1, REEVAL)
    (c,) = r.pushed
    assert c["line"] == f"Injury: {P} left ankle sprain (re-eval 10-14 days from 12-14 + 7 days), back 01/04"
    assert c["saveable"] and c["return_text"] == "Back Mon 01-04 (re-eval 10-14 days from 12-14, + 7 days)"
    assert pe.format_title(pe.parse_title(c["line"])) == c["line"]
    assert lg.drafts()[-1]["checked"]["reeval_end"] == "2026-12-28"
    lg.save(c["line"], 1.3)
    e = lg.entry()
    assert e["return_date"] == "2027-01-04" and e["notes"] == "left ankle sprain (re-eval 10-14 days from 12-14 + 7 days)"
    called = {}
    for n in range(2, 15):                                              # 12-16 .. 12-28: the normal schedule, quiet
        r = lg.night(n, REEVAL)
        called[n] = r.calls
        assert r.pushed == []
    assert [n for n, c in called.items() if c] == [5, 9, 13]
    r = lg.night(15, on("2026-12-31"))                                  # 12-29, the day after the window: at once
    assert r.calls == [P] and lg.drafts()[-1]["rule"] == "reeval"
    (c,) = r.pushed
    assert line_of(c) == f"Injury: {P} back 12/31" and c["news"]["return_text"] == "Back Thu 12-31"
    lg.save(line_of(c), 15.3, code="M9XA")
    assert lg.entry()["return_date"] == "2026-12-31"                    # earlier: the real date replaces it


def test_the_same_re_evaluation_again_is_quiet_and_then_the_normal_schedule(lg):
    (c,) = lg.night(0, REEVAL).pushed
    lg.save(c["line"], 0.3)
    for n in range(1, 15):
        assert lg.night(n, REEVAL).pushed == []
    r = lg.night(15, REEVAL)                                            # 12-29: looked at, the same, no card
    assert r.calls == [P] and r.pushed == [] and lg.drafts()[-1]["status"] == "same"
    r = lg.night(16, REEVAL)                                            # 12-30: not again
    assert r.calls == []


def test_a_re_evaluation_card_he_did_not_save_is_checked_at_the_windows_end_too(tmp_path, monkeypatch):
    lg = League(tmp_path, monkeypatch, cfg=cfg_full(recheck_dated_days=0))         # the schedule off: the window still counts
    lg.night(0, REEVAL)
    lg.settle("cancelled")
    for n in range(1, 15):
        r = lg.night(n)
        assert r.calls == [] and r.out["blocked_list"] == [{"player": P, "why": "re-check due 12-29"}]
    r = lg.night(15, on("2027-01-09"))
    assert [c["line"] for c in r.pushed] == [f"Injury: {P} left ankle sprain, back 01/09"]


# =============================================================================
# C. a card's first choice never contradicts its news
# =============================================================================

def flagged(tmp_path, monkeypatch, back, *, today_n=2, tag="O"):
    """McCollum's shape: an entry whose return date passed, Yahoo still O, the hub's flag up."""
    lg = League(tmp_path, monkeypatch, entries=[entry(back)], tag=tag, cfg=cfg_full(flag_cards="on"))
    issue = {"player": P, "kind": "return-passed", "return_date": back, "tag": tag, "title": "c"}
    (lg.base / "output" / "nightly_runs.jsonl").write_text(
        json.dumps({"run_id": "n", "returns": {"removed": [], "issues": [issue], "rest_issues": []}}) + "\n")
    games = {"games": [{"date": f"{d}T00:00:00Z", "home": "AAA", "away": "ZZZ"}
                       for d in ("2026-12-15", "2026-12-17", "2026-12-19", "2026-12-22", "2026-12-26", "2027-01-05")]}
    (lg.base / "data" / "nba_schedule_2026-27.json").write_text(json.dumps(games))
    return lg


def shown(r):
    (c,) = [d for d in r.pushed if d.get("card") == "flag"]
    assert all(set(x) <= {"label", "line", "keep"} for x in c["choices"]) and len(c["choices"]) <= 4
    return c, [x["label"] for x in c["choices"]]


def test_mccollum_his_re_evaluation_is_pushed_a_week_after_the_window_first(tmp_path, monkeypatch):
    lg = flagged(tmp_path, monkeypatch, "2026-12-15")
    c, labels = shown(lg.night(2, span(10, 14, "days", "2026-12-15", "reeval")))      # 12-16
    assert labels == ["Push to Tue 01-05 (re-eval 10-14 days from 12-15, + 7 days)", "Push to his next game (Thu 12-17)",
                      "Remove the entry", "Keep it as is"]
    assert c["choices"][0]["line"] == f"Injury: {P} back 01/05"
    assert c["news"]["status"] == "date" and c["news"]["return_text"] == \
        "Back Tue 01-05 (re-eval 10-14 days from 12-15, + 7 days)"


def test_day_to_day_while_yahoo_has_him_o_keeps_first(tmp_path, monkeypatch):
    lg = flagged(tmp_path, monkeypatch, "2026-12-15")
    c, labels = shown(lg.night(2))
    assert labels == ["Keep it as is", "Push to his next game (Thu 12-17)", "Remove the entry"]
    assert c["news"]["status"] == "no-date"


def test_probable_for_his_next_game_is_the_next_game_first(tmp_path, monkeypatch):
    lg = flagged(tmp_path / "a", monkeypatch, "2026-12-15")
    _c, labels = shown(lg.night(2, on("2026-12-17")))                    # the news: probable Thursday
    assert labels == ["Push to his next game (Thu 12-17, the news)", "Remove the entry", "Keep it as is"]
    lg = flagged(tmp_path / "b", monkeypatch, "2026-12-15")              # no date in the news; the report: Probable
    c, labels = shown(lg.night(2, rep=report((P, "Probable", "2026-12-17", ""))))
    assert labels[0] == "Push to his next game (Thu 12-17)" and c["choices"][0]["line"] == f"Injury: {P} back 12/17"


def test_out_for_the_season_never_offers_his_next_game(tmp_path, monkeypatch):
    lg = flagged(tmp_path, monkeypatch, "2026-12-15")
    _c, labels = shown(lg.night(2, SEASON))
    assert labels == ["Out for the season (back Sun 04-11, its last day)", "Keep it as is", "Remove the entry"]    # AF3


def test_a_kept_flag_still_gets_its_re_checks_and_a_new_date_is_a_card(tmp_path, monkeypatch):
    lg = flagged(tmp_path, monkeypatch, "2026-12-15")
    c, _labels = shown(lg.night(2))
    idr.record_ack(lg.base, c["key"], "K7Q2", at(2.2))                   # Keep it as is
    r = lg.night(3)
    assert r.calls == [P] and r.pushed == []                             # quiet, and looked at
    r = lg.night(4, on("2026-12-26"))
    assert [line_of(d) for d in r.pushed] == [f"Injury: {P} back 12/26"]


def test_an_open_card_stays_while_the_news_is_the_same_and_is_redrawn_when_its_game_is_played(tmp_path, monkeypatch):
    lg = flagged(tmp_path, monkeypatch, "2026-12-14")
    c, _l = shown(lg.night(1.9))                                         # 12-15, 10 PM: his next game is 12-17
    r = lg.night(2.9)                                                    # 12-16: the same news, the same choices
    assert r.calls == [P] and r.pushed == [] and lg.drafts()[-1]["status"] == "same"
    assert [x["key"] for x in r.push[0]["renew"]] == [c["key"]]
    c2, labels = shown(lg.night(3.9))                                    # 12-17: that game is today's: the next one
    assert c2["key"] != c["key"] and labels[1] == "Push to his next game (Sat 12-19)"
    c3, labels = shown(lg.night(4.9, on("2026-12-26")))                  # a date now: a new card, the date first
    assert labels[0] == "Push to Sat 12-26 (the news)"


TODAY = date(2026, 12, 16)
NEXT = date(2026, 12, 17)


@pytest.mark.parametrize("tag,plays,ok", list(itertools.product(["O", "OFS", "Q", "HEALTHY", None], [True, False],
                                                               [True, False])))
def test_the_guard_over_every_card_shape(tag, plays, ok):
    """Every news date (none, past, today, before, on and after his next game) x his tag x the report x whether the
    date can be saved x season x no next game."""
    for nd, nxt, season in itertools.product([None] + [TODAY + timedelta(days=k) for k in (-5, 0, 1, 2, 5, 20)],
                                             [None, NEXT, TODAY + timedelta(days=4)], [True, False]):
        if season and nd is not None:
            continue
        o = fc.return_choices(today=TODAY, tag=tag, news_date=nd, news_ok=ok, season=season, plays=plays, next_day=nxt)
        cs = fc.choices({"player": P, "kind": "return-passed"}, **o)
        card = {"choices": cs}
        assert fc.first_choice_problem(card, nd, TODAY) is None
        first = cs[0]
        assert 1 <= len(cs) <= 4 and sum(bool(x.get("keep")) for x in cs) == 1
        ahead = nd is not None and nd > TODAY
        if ahead and ok:
            assert date.fromisoformat(first["push_day"]) == nd           # the news's own date, first
        elif ahead or season:
            assert first.get("keep") and not any("push_day" in x for x in cs)
        elif nxt is None or (tag in ("O", "OFS", None) and not plays):
            assert first.get("keep")                                     # no timeline and still out, or no game known
        else:
            assert date.fromisoformat(first["push_day"]) == nxt


def test_the_guard_catches_a_contradiction_and_no_such_card_is_made(tmp_path, monkeypatch):
    bad = {"choices": [{"label": "x", "line": "y", "push_day": "2026-12-17"}]}
    assert "before the news's date" in fc.first_choice_problem(bad, date(2027, 1, 5), TODAY)
    lg = flagged(tmp_path, monkeypatch, "2026-12-15")
    real = fc.return_choices
    monkeypatch.setattr(fc, "return_choices", lambda **k: real(**{**k, "news_date": None}))      # the old default
    r = lg.night(2, span(10, 14, "days", "2026-12-15", "reeval"), tags={P: "O"}, rep=report((P, "Probable", "2026-12-17", "")))
    assert not [d for d in r.pushed if d.get("card") == "flag"]
    assert any("is before the news's date" in n for n in r.out["notes"])


def test_the_drafts_own_card_is_dated_by_its_news():
    for a in (on("2026-12-28"), span(1, 2, "weeks", "2026-12-14"), REEVAL):
        ck = check(a)
        for kind, e in (("new", None), ("update", {"player_name": P, "return_date": "2026-12-20"})):
            _s, line, why_not, rt = idr.entry_line({"kind": kind, "player": P, "entry": e}, ck, date(2026, 12, 14))
            d = date.fromisoformat(ck["date"])
            assert why_not is None and line.endswith(f"back {d.month:02d}/{d.day:02d}") and f"{d:%m-%d}" in rt
    assert of.flag_key({"player": P, "kind": "return-passed"})                   # (the flags' own entries: test_id2)
