"""IC1: the injury cards track NEW information (Nick, 2027-01-01: "not one mention of cooper Flagg", "I also just don't
like when it tells me to change a return date but cites a report that happened like a week or two ago", "The idea is to
track NEW information"; claude/INJURY_CARDS_FAULTS_2026-01-01_2027.md).

  1. Doubtful is checked every night and counts as missed (Questionable only after sitting 2 straight, as before);
  2. a routine re-check moves a date only on news published after he last settled the entry;
  3. an injury list's "EST. Return date" is no return date;
  4. a new player with no date in the news is no card until he has missed 3 games;
  5. the card leads with its news: the outlet, the day, the words;
  6. "at least 2 weeks" gets the same 7 days a re-evaluation gets.
No network, made-up players (the scratch league's).
"""
from __future__ import annotations

import copy
import sys
from datetime import date, datetime, timedelta
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from modules import injury_drafts as idr                                    # noqa: E402
from test_af1_injury_rechecks import D0, ESPN, P, UNKNOWN, League, ans, at, entry, on, report, span     # noqa: E402
from test_id1_injury_drafts import cfg_full                                 # noqa: E402

GATE = {"min_searches": 2, "fresh_hours": 36, "escalate_model": "claude-fable-5-2", "escalate_max_uses": 4}      # IF1's


def dated(answer, day, published=None):
    a = copy.deepcopy(answer)
    a["sources"][0].update(date=day, published=published)
    return a


@pytest.fixture
def make(tmp_path, monkeypatch):
    def _make(entries=(), tag="O"):
        # the gate itself is IF1's (tests/test_if1_freshness.py): here every check passes it
        monkeypatch.setattr(idr, "freshness", lambda c, ck, n, now, cfg: {
            "ok": True, "searches": 2, "newest": now.isoformat(), "outlet": "espn.com", "changed": [], "why": []})
        monkeypatch.setattr(idr, "page_time", lambda *a: None)              # the fake stamps every page December 8
        return League(tmp_path, monkeypatch, entries=entries, tag=tag, cfg=cfg_full(**GATE))
    return _make


# --- 1. Doubtful --------------------------------------------------------------------------------------------------

def row(**k):
    return {"player": P, "scope": "rostered", "owner": "Nick", "tag": "D", "unconfirmed": False, "nba_team": "AAA",
            "fppg": 40.0, "report": [], "entry": None, "plays": False, "since": "2026-12-14", "episode": None, **k}


def test_doubtful_is_checked_and_questionable_still_waits_for_two():
    today = date(2026, 12, 15)
    kind, code, why = idr.trigger_of(row(), today, 2)
    assert (kind, code) == ("new", "tag-d") and why == "Yahoo has had him D since 12-14, with no injury entry"
    assert idr.trigger_of(row(plays=True), today, 2) is None                # Nick ruled he plays
    assert idr.trigger_of(row(tag="Q"), today, 2) is None                   # hurt once: not yet
    assert idr.trigger_of(row(tag="Q", q_sat=True), today, 2)[1] == "tag-q"
    # with an entry, D is out like O: looked at on the schedule, and when its day comes
    e = {"player_name": P, "return_date": "2026-12-30"}
    assert idr.trigger_of(row(entry=e), today, 2)[1] == "recheck-entry"
    assert idr.trigger_of(row(entry={**e, "return_date": "2026-12-16"}), today, 2)[1] == "due"


def test_a_doubtful_player_gets_his_card_the_first_night(make):
    """Flagg, 1-01: D since the morning, no date anywhere. He is named, never silent."""
    lg = make(tag="D")
    r = lg.night(0, UNKNOWN)
    assert r.calls == [P] and [c["player"] for c in r.pushed] == [P]
    assert r.out["coverage"]["missed"] == []


@pytest.mark.parametrize("tag,q_sat,missed", [("D", None, True), ("Q", True, True), ("Q", False, False), ("O", None, True)])
def test_missed_counts_everyone_the_checker_should_check(make, tag, q_sat, missed):
    lg = make(tag=tag)
    fx = {"today": D0.date(), "pool": {P: row(tag=tag, q_sat=q_sat)}, "untagged": []}
    cov = idr.coverage(fx, idr.read_record(lg.base), idr.config(lg.cfg), at(0))
    assert [m["player"] for m in cov["missed"]] == ([P] if missed else [])


def test_doubtful_on_yahoo_and_on_the_report_is_one_fact():
    a = {"kind": "new", "trigger": "tag-d", "tag": "D", "report": "Doubtful", "entry_return": None}
    assert idr._sig_key(a) == idr._sig_key({**a, "report": None}) != idr._sig_key({**a, "report": "Out"})


# --- 2. new news --------------------------------------------------------------------------------------------------

def upd(word, *, trigger="recheck-entry", rule="entry"):
    return {"player": P, "kind": "update", "trigger": trigger, "rule": rule, "word_at": word, "entry": {"return_date": "2027-01-18"}}


def ck(day, published=None, kind="date"):
    return {"kind": kind, "date": "2027-01-11", "estimate": None, "basis": "x", "cited": ESPN, "no_source": False, "sources": [
        {"url": "https://www.rotowire.com/new", "date": "2026-12-31", "published": None, "page_age": None},
        {"url": ESPN, "date": day, "published": published, "page_age": None}]}


NOW = datetime.fromisoformat("2027-01-01T00:09:00-08:00")
WORD = datetime.fromisoformat("2026-12-28T06:56:00-08:00")


def test_a_date_is_new_by_its_own_source_never_by_the_newest_page_listed():
    """Turner, 1-01: a 12-03 story for the date, and a 12-31 injury list beside it that passed the freshness gate."""
    got = idr.old_news(upd(WORD), ck("2026-12-03"), NOW)
    assert got["date"] is None and got["old_news"] == ("the newest timeline is from Thu 12-03, and you last settled his "
                                                       "entry Mon 12-28 6:56 AM PT")
    assert idr.entry_line(upd(WORD), got, NOW.date())[:2] == ("no-date", None)
    new = ck("2026-12-29", "2026-12-29T15:18-05:00")
    assert idr.old_news(upd(WORD), new, NOW) is new
    # the same day: the hour decides when it is known, and a bare day counts as new (missing it would be worse)
    assert idr.old_news(upd(WORD), ck("2026-12-28", "2026-12-28T05:00-08:00"), NOW)["date"] is None
    assert idr.old_news(upd(WORD), ck("2026-12-28"), NOW)["date"] == "2027-01-11"


def test_a_running_news_page_is_dated_by_what_it_says():
    """A player's page made in October, with Tuesday's news on it: the search engine says "59 days ago"."""
    c = ck("2026-12-29")
    c["sources"][1]["page_age"] = "59 days ago"
    assert idr.old_news(upd(WORD), c, NOW) is c
    c["sources"][1]["date"] = None                       # the page gives no day: the search engine's is all there is
    assert idr.old_news(upd(WORD), c, NOW)["date"] is None


def test_what_is_never_held_back_as_old():
    old = ck("2026-12-03")
    for c in (upd(WORD, trigger="due"), upd(WORD, trigger="report-out"), upd(WORD, rule="untrusted"), upd(None),
              {**upd(WORD), "kind": "new"}):
        assert idr.old_news(c, old, NOW) is old
    season = {**old, "kind": "season", "date": None}
    assert idr.old_news(upd(WORD), season, NOW) is season


def test_old_news_is_quiet_on_a_recheck_and_a_card_once_his_day_is_here(make):
    lg = make(entries=[entry("2026-12-24", updated="2026-12-14T06:00:00-08:00")])
    r = lg.night(4, dated(on("2026-12-28"), "2026-12-10"))                  # 12-18: news older than the entry
    assert r.calls == [P] and [c for c in r.pushed] == []
    assert lg.drafts()[-1]["status"] in ("no-date", "same")
    r = lg.night(9, dated(on("2026-12-28"), "2026-12-10"))                  # 12-23: due, still O
    c, = [x for x in r.pushed]
    assert c["choices"][0]["line"] == f"Injury: {P} back 12/28" and "is due" in c["why"]


def test_new_news_is_a_card(make):
    lg = make(entries=[entry("2026-12-24", updated="2026-12-14T06:00:00-08:00")])
    r = lg.night(4, dated(on("2026-12-28"), "2026-12-17", "2026-12-17T12:18-08:00"))
    c, = [x for x in r.pushed]
    assert c["choices"][0]["line"] == f"Injury: {P} back 12/28"


def test_a_keep_counts_from_the_check_not_the_tap():
    """News that broke between the midnight check and his 7 AM tap is still new the next time."""
    at0 = "2026-12-28T00:09:00-08:00"
    d = {"player": P, "status": "card", "drafted_at": at0, "worker_state": "applied", "line": None, "key": "k"}
    c = {"player": P, "entry": {"return_date": "2027-01-18", "updated_at": "2026-12-20T06:00:00-08:00"}}
    assert idr.word_at(c, {"drafts": [d], "confirmed": []}, NOW).isoformat() == at0
    # Saved from a card: the card's check, not the save
    c["entry"]["updated_at"] = "2026-12-28T07:00:00-08:00"
    assert idr.word_at(c, {"drafts": [{**d, "line": f"Injury: {P} back 01/18"}]}, NOW).isoformat() == at0
    # a date he typed himself: when he typed it
    assert idr.word_at(c, {"drafts": [d]}, NOW).isoformat() == "2026-12-28T07:00:00-08:00"
    assert idr.word_at({"player": P, "entry": {"return_date": "2027-01-18"}}, {"drafts": []}, NOW) is None
    assert idr.word_at({"player": P, "entry": None}, {"drafts": [d]}, NOW) is None


# --- 3. a list's estimate -----------------------------------------------------------------------------------------

@pytest.mark.parametrize("quote,stock", [
    ("Alpha Player (out, knee, EST. Return date: Jan. 10)", True), ("Estimated return date: Jan 10", True),
    ("Expected return: Jan. 10", True), ("He is expected to return Jan. 10", False),
    ("The team expects him to return on Jan. 10", False), ("targeting a Jan. 10 return", False)])
def test_a_lists_estimate_is_not_a_date(quote, stock):
    assert idr.listing_only(quote) is stock
    a = ans("date", date="2027-01-10")
    a["return"]["quote"] = quote
    got = idr.check_answer(a, {idr.norm_url(ESPN): {"url": ESPN, "title": "t"}}, date(2027, 1, 1), reeval_buffer_days=7,
                           trusted_domains=["espn.com"])
    assert (got["kind"], got["date"]) == (("unknown", None) if stock else ("date", "2027-01-10"))
    assert bool(got.get("listing_only")) is stock


# --- 4. no date yet -----------------------------------------------------------------------------------------------

def test_no_date_waits_for_three_games(tmp_path, monkeypatch):
    days = [date(2026, 12, d) for d in (8, 10, 12, 14, 16)]
    c = {"player": P, "kind": "new", "tag": "O", "nba_team": "AAA", "since": "2026-12-14"}
    s = {"status": "card", "line": None}
    seen = lambda box=None: {"dates": {"AAA": days}, "actuals": box}         # noqa: E731
    today = date(2026, 12, 15)
    soon = lambda c=c, ck={}, s=s, seen=seen, box=None, today=today: idr.too_soon(tmp_path, c, ck, s, today, seen(box))   # noqa: E731, B006
    assert soon()                                                           # out one night
    assert not soon(c={**c, "since": "2026-12-10"})                         # tagged for 3 games
    assert not soon(c={**c, "tag": "D"}) and not soon(c={**c, "tag": "OFS"})
    assert not soon(ck={"absence": {"quote": "expected to miss time"}})     # real news, with no date in it
    assert not soon(s={**s, "line": "Injury: X, back 01/04"}) and not soon(s={**s, "refused_line": "x"})
    assert not soon(c={**c, "kind": "update"}) and not soon(c={**c, "nba_team": "ZZZ"})       # unknown: never silent
    # the box scores count too: he sat three before Yahoo's tag changed
    from modules import player_actuals as pa
    monkeypatch.setattr(pa, "find_days", lambda *a: {d.isoformat(): [0.0, 0] for d in days})
    assert not soon(box={"players": {}})


def test_he_is_on_the_summarys_note_and_checked_again(make, monkeypatch):
    monkeypatch.setattr(idr, "games_out", lambda *a: n[0])
    n, lg, lines, real = [1], make(), [], idr.summary
    monkeypatch.setattr(idr, "summary", lambda *a, **k: lines.append(real(*a, **k)) or lines[-1])
    r = lg.night(0, UNKNOWN)
    assert r.pushed == [] and P in lines[-1]["note"] and r.out["coverage"]["missed"] == []
    n[0] = 3
    r = lg.night(1, UNKNOWN)
    assert r.calls == [P] and [c["player"] for c in r.pushed] == [P]


def test_a_reported_absence_is_kept_only_from_a_trusted_page():
    hit = {idr.norm_url(ESPN): {"url": ESPN, "title": "t"}}
    a = {**copy.deepcopy(UNKNOWN), "absence": {"source": 1, "quote": "is expected to miss the start of 2027"}}
    got = idr.check_answer(a, hit, date(2027, 1, 1), reeval_buffer_days=7, trusted_domains=["espn.com"])
    assert got["absence"]["quote"] == "is expected to miss the start of 2027"
    assert idr.entry_line({"kind": "new", "player": P}, got, date(2027, 1, 1))[3] == \
        "Expected to miss time, with no return date yet"
    got = idr.check_answer(a, hit, date(2027, 1, 1), reeval_buffer_days=7, trusted_domains=["nba.com"])
    assert "absence" not in got and any("absence" in x for x in got["dropped"])


# --- 5 and 6 ------------------------------------------------------------------------------------------------------

def test_the_card_leads_with_the_news(make):
    lg = make(entries=[entry("2026-12-24")])
    a = dated(on("2026-12-28"), "2026-12-17", "2026-12-17T12:18-08:00")
    a["return"]["quote"] = "will return Dec. 28, the team said."
    c, = [x for x in lg.night(4, a).pushed]
    assert c["why"] == 'espn.com, Thu 12-17 12:18 PM PT: "will return Dec. 28, the team said".'
    assert c["news"]["quote"] is None and "from espn.com, Thu 12-17" in c["news"]["return_text"]
    assert "back Thu 12-24" in c["note"]


def test_a_long_quote_fits_the_workers_line():
    a = {"cited": ESPN, "kind": "date", "date": "2026-12-28", "quote": "antidisestablishment " * 25, "reason": None,
         "confidence": None, "sources": [{"url": ESPN, "date": "2026-12-17"}]}
    d = {"key": "k", "player": P, "scope": "rostered", "why": "his entry's return 12-24 is due and Yahoo still has him O",
         "trigger": "due", "checked": a, "line": "x", "entry": {"return_date": "2026-12-24"}, "fresh_text": "x",
         "return_text": "Back", "choices": [{"label": "a", "line": "x"}], "drafted_at": "2026-12-22T00:09:00-08:00",
         "valid_until": "2026-12-29T00:09:00-08:00"}
    assert len(idr.keep_payload(d)["why"]) <= 300


def test_at_least_gets_the_same_week_a_reevaluation_gets():
    hit = {idr.norm_url(ESPN): {"url": ESPN, "title": "t"}}

    def of(a, today=date(2027, 1, 1)):
        return idr.check_answer(a, hit, today, reeval_buffer_days=7, trusted_domains=["espn.com"])
    least, look = of(span(2, None, "weeks", "2026-12-31")), of(span(2, 2, "weeks", "2026-12-31", "reeval"))
    assert least["date"] == look["date"] == "2027-01-21" and least["reeval_end"] == "2027-01-14"
    assert of(span(2, 3, "weeks", "2026-12-31"))["date"] == "2027-01-21"     # a real range: its later end, nothing added
    assert idr.mark_text(least) == "at least 2 weeks from 12-31, + 7 days"
    assert idr.mark_text(least, notes=True) == "est. at least 2 weeks from 12-31 + 7 days"
    # a floor that has passed with him still out dates nothing, as a passed check-up doesn't
    gone = of(span(1, None, "weeks", "2026-12-20"))
    assert idr.window_passed({"kind": "update"}, gone, date(2027, 1, 1))["date"] is None
    with pytest.raises(idr.InjuryDraftsConfigError):
        idr.check_answer(span(2, None, "weeks", "2026-12-31"), hit, date(2027, 1, 1), trusted_domains=["espn.com"])
