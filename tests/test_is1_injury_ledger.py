"""IS1: the injury ledger, minutes limits, and rest entries re-checked like injury entries
(claude/HANDOFF_IS1_INJURY_LEDGER_MINUTES_REST_2026-12-17.md; Nick 12-17).

  A. THE FIELDS: each is in the quote or dropped, with the reason; the first timeline in days from the injury.
  B. THE LEDGER: an episode opens on a Save, takes every later update, and gets its real return from the game logs only,
     one closed early included; it is idempotent, append-only and cross-season.
  C. MINUTES LIMITS: Duren's real shape; the card; the scaling with apply on, none with it off; "Is his limit lifted?".
  D. REST ENTRIES: a term in one tap; a temporary one re-checked, ended by the news or by the box scores; a permanent one
     never checked by the model; the summary line.
  E. Real state, read only (slow): counts.
No network and no model: the API, the Worker and GitHub are faked (test_id1's). Made-up players.
"""
from __future__ import annotations

import copy
import hashlib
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

import apply_entry as ae                                 # noqa: E402
import overrides as ov                                   # noqa: E402
from modules import flag_cards as fc                     # noqa: E402
from modules import injury_drafts as idr                 # noqa: E402
from modules import injury_entries as ie                 # noqa: E402
from modules import injury_ledger as il                  # noqa: E402
from modules import minutes_limits as ml                 # noqa: E402
from modules import override_history as oh               # noqa: E402
from modules import phone_entries as pe                  # noqa: E402
from modules import rest_patterns as rp                  # noqa: E402
from modules.data_loader import _LEAGUE_CONFIG           # noqa: E402
from test_af1_injury_rechecks import P, UNKNOWN, ans, at, entry, on, span  # noqa: E402
from test_af3_airtight import Lg, receipt                # noqa: E402
from test_id1_injury_drafts import ESPN, cfg_full, rec_row        # noqa: E402

STATZ = "https://www.statz.ai/x"
TRUSTED = ["espn.com", "nba.com"]
# AAA's games: back-to-backs 12-12/13, 12-19/20 and 12-26/27
DAYS = ["2026-11-12", "2026-11-14", "2026-11-16", "2026-11-18", "2026-11-20", "2026-12-01", "2026-12-05", "2026-12-08",
        "2026-12-10", "2026-12-12", "2026-12-13", "2026-12-16", "2026-12-19", "2026-12-20", "2026-12-23", "2026-12-26",
        "2026-12-27", "2026-12-30", "2027-01-02", "2027-01-05"]
GRADE2 = "has a grade 2 left hamstring strain and will be re-evaluated in two weeks"


@pytest.fixture(autouse=True)
def _actuals(monkeypatch):
    from modules import player_actuals as pa

    def load(base, *, required=True):
        p = Path(base) / "data" / "player_actuals.json"
        return json.loads(p.read_text()) if p.is_file() else None
    monkeypatch.setattr(pa, "load", load)
    monkeypatch.setattr(pa, "find_days", lambda blob, name: next(
        (r["days"] for r in (blob or {"players": {}})["players"].values() if r["name"] == name), None))


def logs(base, played: dict, *, through: str, name=P):
    """His box scores, {day: minutes}, and a 0 for each other AAA game through `through`."""
    days = {d: [30.0 if d in played else 0.0, int(d in played)] for d in {*DAYS, *played, through} if d <= through}
    rec = {"name": name, "days": days, "min_days": {d: played.get(d, 0) for d in days}}
    (base / "data" / "player_actuals.json").write_text(json.dumps({"players": {"1": rec}}))


def lg(tmp_path, monkeypatch, *, entries=(), tag="O", rest=(), minutes=()):
    g = Lg(tmp_path, monkeypatch, entries=entries, tag=tag, cfg=cfg_full(flag_cards="on"))
    (g.base / "data" / "nba_schedule_2026-27.json").write_text(json.dumps(
        {"games": [{"date": f"{d}T00:00:00Z", "home": "AAA", "away": "ZZZ"} for d in DAYS]}))
    blob = json.loads((g.base / "config" / "INJURY_OVERRIDES.json").read_text())
    blob.update(rest=list(rest), minutes=list(minutes))
    (g.base / "config" / "INJURY_OVERRIDES.json").write_text(json.dumps(blob))
    (g.base / "output" / "nightly_runs.jsonl").write_text(json.dumps({"run_id": "n", "returns": {"removed": [], "issues": []}}) + "\n")
    return g


def blob_of(g):
    return json.loads((g.base / "config" / "INJURY_OVERRIDES.json").read_text())


def rest(term=None, kind="b2b", since="2026-12-01", **k):
    return {"player_name": P, "nba_team": "AAA", "kind": kind, **({"term": term} if term else {}), "review_on": "2027-01-20",
            "set_at": f"{since}T10:00:00-08:00", "set_by": "issue #1", **k}


def det(quote, source=1, **f):
    return {"body_part": None, "side": None, "type": None, "grade": None, "source": source, "quote": quote, **f}


def lim(quote, limit=None, said=None, source=1):
    return {"limit": limit, "for": said, "source": source, "quote": quote}


def checked(a, *urls, today="2026-12-14"):
    return idr.check_answer(a, {idr.norm_url(u): {"url": u, "title": "t"} for u in urls or (ESPN,)},
                            date.fromisoformat(today), reeval_buffer_days=7, trusted_domains=TRUSTED)


def rest_answer(status, quote="cleared to play both ends of back-to-backs", url=ESPN):
    return {"rest": {"status": status, "source": None if status == "unknown" else 1, "quote": "" if status == "unknown" else quote},
            "reason": "As reported.", "confidence": "high",
            "sources": [{"n": 1, "title": "Update", "outlet": "ESPN", "date": "2026-12-14", "url": url}]}


# =============================================================================
# A. the fields
# =============================================================================

FULL = dict(body_part="hamstring", side="left", type="strain", grade=2)


def test_a_field_is_kept_only_when_the_quote_says_it():
    assert il.trace(FULL, GRADE2) == (FULL, [])
    got, why = il.trace(FULL, "will miss time with a left hamstring injury")
    assert got == {"body_part": "hamstring", "side": "left", "type": None, "grade": None}
    assert why == ["type 'strain': not in the quote", "grade 2: only a sprain or a strain has one"]
    got, why = il.trace({**FULL, "grade": 3}, GRADE2)
    assert got["grade"] is None and why == ["grade 3: not in the quote"]
    assert il.trace({"body_part": "knee", "type": "strain"}, GRADE2)[0] == {**dict.fromkeys(il.FIELDS), "type": "strain"}
    assert il.trace({"body_part": "leg"}, "a leg injury")[1] == ["body_part 'leg': not on the list"]
    assert il.trace({"type": "other"}, "undisclosed")[0] == dict.fromkeys(il.FIELDS)


@pytest.mark.parametrize("part,side,typ,ok", [
    ("hamstring", "right", "strain", True), ("ankle", "left", "sprain", True),
    ("hamstring", "left", "strain", False), ("hamstring", "right", "sprain", False)])
def test_two_injuries_in_one_quote_never_cross(part, side, typ, ok):
    q = "out with a right hamstring strain and left ankle sprain"
    got, why = il.trace({"body_part": part, "side": side, "type": typ}, q)
    assert (got["side"] == side and got["type"] == typ) is ok and bool(why) is not ok
    assert il.read_quote(q) == dict.fromkeys(il.FIELDS)                  # the backfill guesses neither


def test_back_is_a_body_part_only_when_it_is_one():
    for q in ("expected back in two weeks", "he will be back Dec. 20", "could return on back-to-back nights"):
        assert "back" not in il.body_parts_in(q), q
    for q in ("out with back spasms", "lower back soreness"):
        assert il.body_parts_in(q) == ["back"], q
    assert il.types_in("out for the rest of the season") == [] and il.types_in("held out to rest") == ["rest"]


def test_the_check_reads_the_fields_by_the_dates_own_rules():
    """A counted source, a quote, a trusted outlet; the timeline is judged on its own."""
    a = {**span(2, 2, "weeks", "2026-12-14", "reeval"), "details": det(GRADE2, **FULL)}
    ck = checked(a)
    assert ck["details"] == {**FULL, "quote": GRADE2, "url": ESPN, "outlet": "ESPN"} and ck["dropped"] == []
    assert ck["kind"] == "reeval" and ck["date"] == "2027-01-04"
    ck = checked({**a, "details": det(GRADE2, source=7, **FULL)})
    assert ck["details"] is None and ck["dropped"] == ["the injury's details: no source from the search results, or no quote"]
    bad = {**copy.deepcopy(a), "sources": [{**a["sources"][0], "url": STATZ}]}
    ck = checked(bad, STATZ)
    assert ck["details"] is None and ck["no_trusted_source"]
    assert ck["dropped"] == ["the injury's details: only www.statz.ai says it: not a trusted outlet"]
    assert checked(UNKNOWN)["details"] is None                           # an answer without the fields is fine


def test_the_prompt_offers_the_codes_own_lists():
    t = idr.prompt({"player": P, "tag": "O", "report": [], "why": "x"}, date(2026, 12, 14), TRUSTED)
    assert ", ".join(il.BODY_PARTS) in t and ", ".join(il.TYPES) in t and "<PARTS>" not in t and "<TYPES>" not in t


@pytest.mark.parametrize("basis,kind,want", [
    ("4-6 weeks from 12-02", "range", [28, 42]), ("at least 4 weeks from 12-04", "range", [30, None]),
    ("10 days from 12-02", "range", [10, 10]), ("2 weeks from 12-03", "reeval", [15, 15])])
def test_the_first_timeline_in_days_from_the_injury(basis, kind, want):
    t = il.timeline({"kind": kind, "basis": basis, "quote": "q", "date": "2027-01-13"}, date(2026, 12, 5))
    assert il.timeline_days(t, "2026-12-02") == want and t["kind"] == kind


def test_the_timelines_year_and_what_is_no_timeline():
    t = il.timeline({"kind": "range", "basis": "2 weeks from 12-30", "quote": "q"}, date(2027, 1, 2))
    assert t["from"] == "2026-12-30"
    assert il.timeline({"kind": "date", "date": "2026-12-10", "quote": "q"}, date(2026, 12, 14)) is None    # he's back, not how long
    assert il.timeline({"kind": "date", "date": "2026-12-20", "no_trusted_source": True}, date(2026, 12, 14)) is None
    assert il.timeline_days(il.timeline({"kind": "season", "quote": "q"}, date(2026, 12, 14)), "2026-12-01") is None


# =============================================================================
# B. the ledger
# =============================================================================

def test_the_save_opens_the_episode_and_the_logs_close_it(tmp_path, monkeypatch):
    """Hurt 12-13; "grade 2 left hamstring strain, re-evaluated in two weeks"; the card saved; a new date later; back 12-30."""
    g = lg(tmp_path, monkeypatch)
    logs(g.base, {"2026-12-12": 31, "2026-12-13": 12}, through="2026-12-13")
    r = g.night(0, {**span(2, 2, "weeks", "2026-12-14", "reeval"), "details": det(GRADE2, **FULL)})
    (c,) = r.pushed
    assert il.load(g.base) == []                                         # a card is no entry yet
    assert receipt(g, c, 0.4)["verdict"] == "applied"
    (e,) = il.load(g.base)
    assert {k: e[k] for k in il.FIELDS} == FULL and e["entry_open"] and e["ended"] is None
    assert e["fields_from"]["url"] == ESPN and e["first_timeline"]["kind"] == "reeval" and e["first_timeline"]["said"] == "his words"
    g.settle("applied")
    g.states.clear()
    logs(g.base, {"2026-12-12": 31, "2026-12-13": 12}, through="2026-12-27")
    r = g.night(14, on("2027-01-05"))                                    # the re-evaluation: a new date
    (e,) = il.load(g.base)
    assert e["started"] == "2026-12-13" and e["started_from"] == "last game" and e["first_timeline_days"] == [15, 15]
    assert [(u["from"], u["return_date"]) for u in e["updates"]] == [("news", "2027-01-05")]
    assert receipt(g, next(x for x in r.pushed if x.get("choices")), 14.4, code="M9XA", choice=0)["verdict"] == "applied"
    assert [(u["from"], u["return_date"]) for u in il.load(g.base)[0]["updates"]] == [("news", "2027-01-05"), ("entry", "2027-01-05")]
    logs(g.base, {"2026-12-12": 31, "2026-12-13": 12, "2026-12-30": 18}, through="2026-12-30")
    il.sync(g.base, at(17))
    (e,) = il.load(g.base)
    assert e["returned"] == "2026-12-30" and e["ended"] == "returned" and e["days_out"] == 17 and e["entry_open"]
    assert il.time_out([e]) == [{"body_part": "hamstring", "type": "strain", "n": 1, "back": 1, "median_days": 17}]


def test_an_episode_closed_early_still_gets_its_real_return(tmp_path, monkeypatch):
    g = lg(tmp_path, monkeypatch)
    logs(g.base, {"2026-12-13": 30}, through="2026-12-13")
    g.save(f"Injury: {P} ankle, back 12/19", 0.4)
    ov.apply(g.base, ov.remove_change(g.base, P, now=at(2), by="test"))
    (e,) = il.load(g.base)
    assert e["closed"] == "2026-12-16" and e["returned"] is None and e["ended"] is None
    assert all(e[f] is None for f in il.FIELDS)                          # a phone entry with no card: nothing guessed
    assert e["entry_notes"] == "ankle"
    g.save(f"Injury: {P} ankle, back 12/26", 3, code="AAAA")             # back on the file before he has played: the same one
    (e,) = il.load(g.base)
    assert e["entry_open"] and e["closed"] is None and e["entry_return"] == "2026-12-26"
    ov.apply(g.base, ov.remove_change(g.base, P, now=at(4), by="test"))
    logs(g.base, {"2026-12-13": 30, "2026-12-23": 22}, through="2026-12-23")
    il.sync(g.base, at(10))
    (e,) = il.load(g.base)
    assert e["returned"] == "2026-12-23" and e["days_out"] == 10 and e["ended"] == "returned"
    g.save(f"Injury: {P} knee, back 01/05", 12, code="BBBB")             # hurt again after it: a new episode
    assert [x["started"] for x in il.load(g.base)] == ["2026-12-13", None] and len(il.load(g.base)) == 2


def test_an_entry_made_the_night_he_was_hurt_is_no_return(tmp_path, monkeypatch):
    g = lg(tmp_path, monkeypatch)
    g.save(f"Injury: {P} ankle, back 12/23", 2.9)                        # Wed 12-16, 9:46 PM: he left that night's game
    logs(g.base, {"2026-12-13": 30, "2026-12-16": 9}, through="2026-12-20")
    il.sync(g.base, at(7))
    (e,) = il.load(g.base)
    assert e["started"] == "2026-12-16" and e["returned"] is None


def test_an_entry_from_before_the_history_takes_the_longest_stretch(tmp_path, monkeypatch):
    """It has only its first week out (here week 4, from 11-09): he played twice that week, then was out from 11-14."""
    e0 = {**entry("2026-12-18"), "out_weeks": [4, 5, 6, 7]}
    g = lg(tmp_path, monkeypatch, entries=[e0])
    logs(g.base, {"2026-11-12": 30, "2026-11-14": 8, "2026-12-16": 17}, through="2026-12-16")
    il.sync(g.base, at(3))
    (e,) = il.load(g.base)
    assert e["opened_from"] == "first out week" and (e["started"], e["returned"], e["days_out"]) == ("2026-11-14", "2026-12-16", 32)


def test_the_sync_is_idempotent_append_only_and_takes_the_other_machines_copy(tmp_path, monkeypatch):
    g = lg(tmp_path, monkeypatch)
    logs(g.base, {"2026-12-13": 30}, through="2026-12-13")
    g.save(f"Injury: {P} ankle, back 12/19", 0.4)
    p = g.base / il.LEDGER_REL
    one = p.read_bytes()
    assert il.sync(g.base, at(1)) == {} and p.read_bytes() == one
    logs(g.base, {"2026-12-13": 30, "2026-12-19": 20}, through="2026-12-19")
    assert il.sync(g.base, at(6)) == {"started": 1, "returned": 1} and p.read_bytes().startswith(one)
    before = il.load(g.base)
    p.write_bytes(p.read_bytes() + one)                                  # state.py's merge: both sides' lines
    assert il.load(g.base) == before and il.sync(g.base, at(6)) == {}


def test_a_ledger_that_fails_never_costs_the_entry(tmp_path, monkeypatch, capsys):
    g = lg(tmp_path, monkeypatch)
    (g.base / il.LEDGER_REL).write_text("not json\n")
    g.save(f"Injury: {P} ankle, back 12/19", 0.4)
    assert g.entry() is not None and len(oh.read(g.base)) == 1
    r = g.night(1)
    assert "the injury ledger wasn't updated (LogCorrupt" in r.out["detail"]


def test_the_seasons_end_and_out_of_reach(tmp_path, monkeypatch):
    g = lg(tmp_path, monkeypatch)
    logs(g.base, {"2026-12-13": 30}, through="2026-12-13")
    g.save(f"Injury: {P} knee surgery, out for season", 0.4)
    last = idr.season_last(g.base)
    il.sync(g.base, datetime.combine(last + timedelta(days=1), datetime.min.time(), tzinfo=at(0).tzinfo))
    assert [e["ended"] for e in il.load(g.base)] == ["out for the season"]
    g2 = lg(tmp_path / "b", monkeypatch)
    logs(g2.base, {"2026-12-13": 30}, through="2026-12-13")
    g2.save(f"Injury: {P} knee, back 12/19", 0.4)
    ov.apply(g2.base, ov.remove_change(g2.base, P, now=at(1), by="test"))
    logs(g2.base, {"2026-12-16": 30}, through="2027-02-01", name="Someone Else")      # nobody logs him now
    il.sync(g2.base, at(50))
    assert [e["ended"] for e in il.load(g2.base)] == ["out of reach"]


# =============================================================================
# C. minutes limits
# =============================================================================

Q17 = "returned from a 23-game absence on a 17-minute restriction in Wednesday night's loss"


def durens(g_tag="HEALTHY", **k):
    return {**ans("back", date="2026-12-16", quote="returned from a 23-game absence in Wednesday night's loss"),
            "minutes": lim(Q17, 17), **k}


@pytest.mark.parametrize("claim,quote,want,why", [
    (lim(None, 17, "his first few games"), "will be on a 17-minute limit for his first few games", (17, "his first few games"), 0),
    (lim(None, 17), "will be on a minutes limit", (None, None), 1),
    (lim(None, 60), "on a 60-minute limit", (None, None), 1),
    (lim(None, None, "the next month"), "his minutes will be limited", (None, None), 1),
    (lim(None, 17), "he scored 17 points", None, 1)])
def test_the_limit_is_in_the_quote_or_dropped(claim, quote, want, why):
    got, dropped = ml.check(claim, quote, {"url": ESPN, "outlet": "ESPN", "date": "2026-12-16"})
    assert (got and (got["limit"], got["for"])) == want and len(dropped) == why


@pytest.mark.parametrize("said,games,until", [
    ("his first few games", 3, None), ("a couple of games", 2, None), ("the next five games", 5, None), ("his first game", 1, None),
    ("through the weekend", None, "2026-12-20"), ("for two weeks", None, "2026-12-31"), (None, 3, None), ("a while", 3, None)])
def test_how_long_is_the_engines_reading(said, games, until):
    assert ml.span_of(said, date(2026, 12, 17), 3) == {"games": games, "until": until and date.fromisoformat(until)}


CANONICAL = ["Minutes: Coby White 17 for 3 games", "Minutes: Coby White limited", "Minutes: Coby White 20 until 12/20",
             "Minutes remove: Coby White", "Injury remove: Coby White, minutes 17 for 3 games",
             "Injury: Coby White back 12/18, minutes 20", "Injury: Tatum knee, back 12/09, minutes limited for 1 game",
             "Rest: Coby White b2b temporary", "Rest: Coby White b2b permanent review 12/31", "Rest: Coby White 1 in 4 temporary",
             "Rest: Coby White permanent", "Rest: Coby White temporary"]


@pytest.mark.parametrize("t", CANONICAL)
def test_the_phone_grammar_round_trips(t):
    assert pe.format_title(pe.parse_title(t)) == t


@pytest.mark.parametrize("t", ["Minutes: Coby White", "Minutes: Coby White 0", "Minutes: Coby White 17 for 99 games", "Minutes Coby 17",
                               "Injury: Tatum knee, out for season, minutes 17", "Injury remove: X plays, minutes 17"])
def test_the_phone_grammar_refuses(t):
    with pytest.raises(pe.TitleRefused):
        pe.parse_title(t)


def test_durens_shape_one_tap_removes_the_entry_and_records_the_limit(tmp_path, monkeypatch):
    g = lg(tmp_path, monkeypatch, entries=[entry("2026-12-18", updated="2026-12-04T06:42:47-08:00")], tag="HEALTHY")
    logs(g.base, {"2026-12-01": 28, "2026-12-05": 30, "2026-12-08": 10, "2026-12-16": 17}, through="2026-12-16")
    r = g.night(3, durens())
    (c,) = r.pushed
    assert c["line"] == f"Injury remove: {P}, minutes 17 for 2 games" and c["saveable"]
    assert c["return_text"] == ('He\'s back, on a 17-minute limit: "returned from a 23-game absence in Wednesday night\'s loss". '
                                "Remove his entry?")
    res = receipt(g, c, 3.3)
    assert res["verdict"] == "applied" and res["action"] == "remove" and res["facts_only"] is False and g.entry() is None
    (m,) = blob_of(g)["minutes"]
    assert (m["limit"], m["from"], m["games"], m["until"], m["usual"]) == (17, "2026-12-16", 2, None, 28.0)     # the median: 28, 30, 10
    assert [x["action"] for x in oh.read(g.base)] == ["remove", "minutes"]
    assert receipt(g, c, 3.3)["verdict"] == "already"
    assert ml.limited_days(m, [date.fromisoformat(d) for d in DAYS]) == [date(2026, 12, 16), date(2026, 12, 19)]
    (e,) = il.load(g.base)
    assert e["returned"] == "2026-12-16" and not e["entry_open"]
    g.settle("applied")
    assert g.night(4).pushed == []


def test_a_limit_is_news_when_the_date_isnt(tmp_path, monkeypatch):
    """The entry says 12-19 and so does the news, which adds a 20-minute limit: one card, "Minutes: ...", once."""
    g = lg(tmp_path, monkeypatch, entries=[entry("2026-12-19", updated="2026-12-08T06:00:00-08:00")])
    a = {**on("2026-12-19"), "minutes": lim("limited to about 20 minutes", 20)}
    (c,) = g.night(0, a).pushed
    assert c["line"] == f"Minutes: {P} 20 for 2 games" and c["return_text"] == "Back Sat 12-19 \N{MIDDLE DOT} 20-minute limit"
    res = receipt(g, c, 0.3)
    assert res["facts_only"] is False and blob_of(g)["minutes"][0]["from"] == "2026-12-19"        # his return, not today; it prices (scaling on, 12-19)
    g.settle("applied")
    assert g.night(4, a).pushed == []                                    # the same again: nothing
    (c,) = g.night(8, {**on("2026-12-26"), "minutes": lim("limited to about 20 minutes", 20)}).pushed
    assert c["choices"][0]["line"] == f"Injury: {P} back 12/26"                         # the limit stands, and starts on the new date
    e = {**blob_of(g)["minutes"][0]}
    assert ml.limited_days(e, [date.fromisoformat(d) for d in DAYS], date(2026, 12, 26))[0] == date(2026, 12, 26)


def test_a_new_entry_carries_the_limit_and_drops_the_last_one(tmp_path, monkeypatch):
    old = {"player_name": P, "nba_team": "AAA", "limit": 15, "from": "2026-12-01", "games": 3, "until": None, "usual": 30.0,
           "usual_from": "x", "set_at": "2026-12-01T10:00:00-08:00", "set_by": "x"}
    g = lg(tmp_path, monkeypatch, minutes=[old])
    (c,) = [x for x in g.night(0, {**on("2026-12-23"), "minutes": lim("he'll be on a minutes limit", None)}).pushed if not x.get("card")]
    assert c["line"] == f"Injury: {P} left ankle sprain, back 12/23, minutes limited for 2 games"
    receipt(g, c, 0.3)
    (m,) = blob_of(g)["minutes"]
    assert m["limit"] is None and m["from"] == "2026-12-23" and m["usual"] is None
    assert [x["action"] for x in oh.read(g.base)] == ["add", "minutes-remove", "minutes"]
    g2 = lg(tmp_path / "b", monkeypatch, minutes=[old])
    g2.save(f"Injury: {P} knee, back 12/23", 0.3)
    assert blob_of(g2)["minutes"] == []


def C(**k):
    return {**{x: _LEAGUE_CONFIG["minutes_limits"][x] for x in ml.REQUIRED}, **k}


def test_the_factor():
    c = C(unknown_factor=0.75, factor_floor=0.3, factor_cap=1.0)
    assert ml.factor({"limit": 17, "usual": 34.0}, c) == 0.5
    assert ml.factor({"limit": 5, "usual": 34.0}, c) == 0.3 and ml.factor({"limit": 40, "usual": 34.0}, c) == 1.0
    assert ml.factor({"limit": None, "usual": 34.0}, c) == ml.factor({"limit": 17, "usual": None}, c) == 0.75


def test_the_projection_is_scaled_on_the_limited_games_and_only_with_apply_on(monkeypatch):
    from modules import data_loader as dl, projections as pj, simulator_betting as sb
    import pandas as pd
    e = {"player_name": P, "nba_team": "AAA", "limit": 17, "from": "2026-12-16", "games": 2, "until": None, "usual": 34.0}
    data = SimpleNamespace(playerlist=pd.DataFrame([{"player_name": n, "player_position(s)": "C", "player_nba_team": "AAA",
                                                     "projectedFPPG": 40.0, "player_proj_GP": 60, "player_total_proj_FP": 2400.0}
                                                    for n in (P, "Beta Player")]),
                           injury_overrides={"players": [], "minutes": [e]}, get_player_injury_weeks=lambda n: [],
                           get_player_return_info=lambda n: {}, get_player_out_from=lambda n: None)
    monkeypatch.setattr(sb, "team_season_dates", lambda d: {"AAA": [date.fromisoformat(x) for x in DAYS]})
    for apply_, k in (("off", 1.0), ("on", 0.5)):
        c = copy.deepcopy(_LEAGUE_CONFIG)
        c["minutes_limits"]["apply"] = apply_
        monkeypatch.setattr(dl, "_LEAGUE_CONFIG", c)
        got = pj.load_player_projections(data)
        p, other = got[P], got["Beta Player"]
        full = pj.game_fp_params(p)
        assert full == pj.game_fp_params(other) == (40.0, 40.0 * pj.DEFAULT_PLAYER_VARIANCE) and p.effective_fppg == 40.0
        for d in ("2026-12-16", "2026-12-19"):
            assert pj.game_fp_params(p, game_date=date.fromisoformat(d)) == (full[0] * k, full[1] * k)
            assert pj.game_fp_params(other, game_date=date.fromisoformat(d)) == full
        assert pj.game_fp_params(p, game_date=date(2026, 12, 20)) == full            # the third game: over
        assert (p.minutes_factors is None) is (apply_ == "off")


def test_the_config_is_required_and_is_on_for_2_games():
    assert ml.config()["apply"] == "on" and ml.config()["default_games"] == 2   # Nick 12-19: on; 2 games when the news doesn't say
    for k in ml.REQUIRED:
        c = copy.deepcopy(_LEAGUE_CONFIG)
        del c["minutes_limits"][k]
        with pytest.raises(ml.MinutesConfigError, match=k):
            ml.config(c)
    for k, v in (("apply", "yes"), ("unknown_factor", 0), ("factor_cap", 1.2), ("default_games", 0), ("unknown_factor", 0.1)):
        c = copy.deepcopy(_LEAGUE_CONFIG)
        c["minutes_limits"][k] = v
        with pytest.raises(ml.MinutesConfigError):
            ml.config(c)


def test_is_his_limit_lifted(tmp_path, monkeypatch):
    """The 3 games are over: one card; "Lifted" ends it, and "Keep it 3 more games" starts it again from today."""
    e = {"player_name": P, "nba_team": "AAA", "limit": 17, "from": "2026-12-12", "games": 3, "until": None, "usual": 30.0,
         "usual_from": "x", "set_at": "2026-12-12T10:00:00-08:00", "set_by": "x"}
    g = lg(tmp_path, monkeypatch, tag="HEALTHY", minutes=[e])
    logs(g.base, {"2026-12-12": 17, "2026-12-13": 18}, through="2026-12-13")
    assert g.night(1).pushed == []                                       # 12-16 is still to come
    logs(g.base, {"2026-12-12": 17, "2026-12-13": 18, "2026-12-16": 26}, through="2026-12-16")
    r = g.night(3)
    (c,) = r.pushed
    assert r.calls == [] and c["subject"] == "minutes" and c["title"] == "Is his limit lifted?"
    assert c["why"] == "The 3 games his 17-minute limit covered are over."
    assert c["note"] == "He played 17 minutes Sat 12-12, 18 minutes Sun 12-13, 26 minutes Wed 12-16 (box score)."
    assert [x["line"] for x in c["choices"]] == [f"Minutes remove: {P}", f"Minutes: {P} 17 for 3 games", f"Minutes: {P} 26 for 3 games"]
    assert "1 waiting for you" in r.out["line"]
    res = receipt(g, c, 3.3, choice=1)
    assert res["verdict"] == "applied" and not res["facts_only"] and blob_of(g)["minutes"][0]["from"] == "2026-12-17"   # a limit prices once the scaling is on (12-19)
    assert blob_of(g)["minutes"][0]["usual"] == 30.0                      # his minutes before he was hurt: fixed
    g.settle_key = c["key"]
    g.states[c["key"]] = "applied"
    assert g.night(4).pushed == []
    ov.apply(g.base, ae.injury_change(g.base, pe.parse_title(f"Minutes remove: {P}"), created_at=at(5), now=at(5), by="t"))
    assert blob_of(g)["minutes"] == []


def test_a_passed_dates_card_carries_the_limit_on_the_choice_that_takes_the_news(tmp_path, monkeypatch):
    g = lg(tmp_path, monkeypatch, entries=[entry("2026-12-13", updated="2026-12-08T06:00:00-08:00")])
    flag = {"player": P, "kind": "return-passed", "return_date": "2026-12-13", "tag": "O", "title": "t"}
    (g.base / "output" / "nightly_runs.jsonl").write_text(json.dumps({"run_id": "n", "returns": {"removed": [], "issues": [flag]}}) + "\n")
    (c,) = g.night(0, {**on("2026-12-19"), "minutes": lim("limited to about 20 minutes", 20)}).pushed
    assert [x.get("line") for x in c["choices"]] == [f"Injury: {P} back 12/19, minutes 20 for 2 games", f"Injury: {P} back 12/16",
                                                     f"Injury remove: {P}", None]
    assert c["choices"][0]["label"] == "Push to Sat 12-19 (the news) \N{MIDDLE DOT} 20-minute limit"


def test_the_closing_line_never_sees_a_limit_entered_after_the_tip(tmp_path, monkeypatch):
    g = lg(tmp_path, monkeypatch, tag="HEALTHY")
    for n, t in ((0, f"Minutes: {P} 17 for 3 games"), (2, f"Minutes: {P} 25 for 3 games")):
        ov.apply(g.base, ae.injury_change(g.base, pe.parse_title(t), created_at=at(n), now=at(n), by="t"))
    rows = oh.read(g.base)
    assert [x["limit"] for x in oh.as_of(blob_of(g), rows, at(3))[0]["minutes"]] == [25]
    assert [x["limit"] for x in oh.as_of(blob_of(g), rows, at(1))[0]["minutes"]] == [17]
    assert oh.as_of(blob_of(g), rows, at(-1))[0]["minutes"] == []


def test_a_limit_needs_a_day_to_start_on(tmp_path, monkeypatch):
    g = lg(tmp_path, monkeypatch, entries=[{**entry("2026-12-18"), "return_date": None, "return_week": None}])
    with pytest.raises(ie.EntryRefused, match="no return date"):
        ov.minutes_change(g.base, P, 17, now=at(0), by="t")
    g = lg(tmp_path / "b", monkeypatch)
    with pytest.raises(ie.EntryRefused, match="before the first game"):
        ov.minutes_change(g.base, P, 17, until=date(2026, 12, 10), now=at(0), by="t")


# =============================================================================
# D. rest entries
# =============================================================================

def test_an_entry_that_doesnt_say_asks_once(tmp_path, monkeypatch):
    g = lg(tmp_path, monkeypatch, tag="HEALTHY", rest=[rest()])
    r = g.night(0)
    (c,) = r.pushed
    assert r.calls == [] and c["flag_kind"] == "rest-term" and c["subject"] == "rest"
    assert [x["line"] for x in c["choices"]] == [f"Rest: {P} permanent", f"Rest: {P} temporary"]
    was = blob_of(g)["rest"][0]
    res = receipt(g, c, 0.3, choice=0)
    now = blob_of(g)["rest"][0]
    assert res["verdict"] == "applied" and res["facts_only"] is True     # no price reads it
    assert now["term"] == "permanent" and all(now[k] == was[k] for k in ("kind", "nba_team", "review_on")) and now["since"] == "2026-12-01"
    g.states[c["key"]] = "applied"
    assert g.night(1).pushed == []


def test_a_temporary_one_is_checked_and_cleared_news_ends_it(tmp_path, monkeypatch):
    g = lg(tmp_path, monkeypatch, tag="HEALTHY", rest=[rest("temporary")])
    r = g.night(0, rest_answer("resting", "will continue to sit one end of back-to-backs"))
    assert r.calls == [P] and r.pushed == []
    assert r.out["line"] == "Injury file up to date as of Mon 12-14, 12:10 AM Pacific"
    assert g.night(3).calls == []                                        # not due: 4 days, and no back-to-back since
    r = g.night(4, rest_answer("cleared"))
    assert r.calls == [P]
    (c,) = r.pushed
    assert c["flag_kind"] == "rest-end" and c["news"]["quote"] == "cleared to play both ends of back-to-backs"
    assert [x.get("line") or x["label"] for x in c["choices"]] == [f"Rest remove: {P}", "Keep it as is"]
    assert r.out["line"].startswith("Injury file: 0 entries \N{MIDDLE DOT} 0 checked on schedule \N{MIDDLE DOT} 1 rest entry checked")
    assert g.night(5).calls == []                                        # his card is open
    assert receipt(g, c, 5.3, choice=0)["action"] == "rest-remove" and blob_of(g)["rest"] == []
    assert idr.read_record(g.base)["drafts"] == []                       # a rest check is no look at his injury


def test_the_day_after_a_back_to_back_he_is_checked(tmp_path, monkeypatch):
    team = [date.fromisoformat(d) for d in DAYS]
    e = rest("temporary", since="2026-12-14")
    assert rp.check_day(e, None, team, date(2026, 12, 18), 4) == date(2026, 12, 18)
    assert rp.check_day(e, date(2026, 12, 18), team, date(2026, 12, 21), 4) == date(2026, 12, 21)      # 12-19/20
    assert rp.check_day(e, date(2026, 12, 21), team, date(2026, 12, 22), 4) == date(2026, 12, 25)
    assert rp.check_day(e, None, team, date(2026, 12, 18), 0) is None


def test_both_nights_in_the_box_scores_end_it_with_no_call(tmp_path, monkeypatch):
    g = lg(tmp_path, monkeypatch, tag="HEALTHY", rest=[rest("temporary")])
    logs(g.base, {"2026-12-12": 30, "2026-12-13": 28}, through="2026-12-13")
    r = g.night(0)
    (c,) = r.pushed
    assert r.calls == [] and c["flag_kind"] == "rest-end" and c["news"] is None
    assert c["why"] == "He played both nights of his last back-to-back (Sat 12-12 and Sun 12-13)."
    res = receipt(g, c, 0.3, choice=1)                                   # "Keep it as is": quiet, and re-checked again
    assert res["action"] == "keep"
    g.states[c["key"]] = "applied"
    assert g.night(1).pushed == []
    logs(g.base, {"2026-12-12": 30, "2026-12-13": 28, "2026-12-19": 31, "2026-12-20": 30}, through="2026-12-20")
    assert [x["flag_kind"] for x in g.night(7).pushed] == ["rest-end"]   # another: a new question


def test_the_nights_before_the_entry_and_a_missed_first_night_say_nothing():
    team = [date.fromisoformat(d) for d in DAYS]
    days = {d: [1.0, 1] for d in DAYS if d <= "2026-12-13"}
    q = lambda e, through, row=2: rp.entry_question(e, days, team, date.fromisoformat(through), row)      # noqa: E731
    assert q(rest("temporary", since="2026-12-14"), "2026-12-13") is None
    assert q(rest("temporary"), "2026-12-13") == ("rest-end", date(2026, 12, 13))
    assert q(rest("temporary", kind="one_in", n=4), "2026-12-13") is None and q(rest(), "2026-12-13") is None
    days["2026-12-12"] = [0.0, 0]
    assert q(rest("temporary"), "2026-12-13") is None


def test_a_permanent_one_costs_no_call_and_asks_after_two_played(tmp_path, monkeypatch):
    g = lg(tmp_path, monkeypatch, tag="HEALTHY", rest=[rest("permanent")])
    logs(g.base, {"2026-12-12": 30, "2026-12-13": 28}, through="2026-12-13")
    for n in (0, 4, 5):
        r = g.night(n)
        assert r.calls == [] and r.pushed == []
    logs(g.base, {"2026-12-12": 30, "2026-12-13": 28, "2026-12-19": 31, "2026-12-20": 30}, through="2026-12-20")
    r = g.night(7)
    (c,) = r.pushed
    assert r.calls == [] and c["flag_kind"] == "rest-keep"
    assert [x.get("line") or x["label"] for x in c["choices"]] == ["Keep it as is", f"Rest remove: {P}", f"Rest: {P} temporary"]


def test_untrusted_news_never_ends_a_pattern():
    a = rest_answer("cleared", url=STATZ)
    ck = idr.check_rest(a, {STATZ: {"url": STATZ, "title": "t"}}, TRUSTED)
    assert ck["status"] == "unknown" and "not a trusted outlet" in ck["problems"][0]


def test_an_overdue_one_is_red_and_a_player_who_is_out_is_followed_by_his_injury(tmp_path, monkeypatch):
    g = lg(tmp_path, monkeypatch, tag="HEALTHY", rest=[rest("temporary")])
    r = g.night(0, "no json here")
    assert f"1 rest entry not checked as scheduled (its answer couldn't be read): {P}." in r.out["line"]
    assert "0 rest entries checked" in r.out["line"]
    g = lg(tmp_path / "b", monkeypatch, entries=[entry("2026-12-28")], rest=[rest("temporary")])
    r = g.night(1)
    assert r.calls == [] and r.out["rest"]["quiet"] == {P: "he's out: his injury is followed"}


def test_a_review_and_an_end_are_one_card(tmp_path, monkeypatch):
    g = lg(tmp_path, monkeypatch, tag="HEALTHY", rest=[rest("temporary", review_on="2026-12-10") | {"review_on": "2026-12-10"}])
    review = {"player": P, "kind": "rest-review", "form": "b2b", "review_on": "2026-12-10", "title": "t"}
    (g.base / "output" / "nightly_runs.jsonl").write_text(json.dumps(
        {"run_id": "n", "returns": {"removed": [], "issues": [], "rest_issues": [review]}}) + "\n")
    logs(g.base, {"2026-12-12": 30, "2026-12-13": 28}, through="2026-12-13")
    assert [c["flag_kind"] for c in g.night(0).pushed] == ["rest-end"]


def test_a_changed_review_date_keeps_the_term_and_a_changed_shape_asks_again(tmp_path, monkeypatch):
    g = lg(tmp_path, monkeypatch, tag="HEALTHY", rest=[rest("temporary")])

    (g.base / "output" / "tag_records.jsonl").write_text(json.dumps(rec_row({P: "HEALTHY"}, {})) + "\n")

    def say(t, n):
        ov.apply(g.base, ae.injury_change(g.base, pe.parse_title(t), created_at=at(n), now=at(n), by="t"))
        return blob_of(g)["rest"][0]
    e = say(f"Rest: {P} b2b review 01/05", 1)
    assert e["term"] == "temporary" and e["since"] == "2026-12-01" and e["review_on"] == "2027-01-05"
    e = say(f"Rest: {P} 1 in 4", 2)
    assert "term" not in e and "since" not in e and rp.rest_since(e) == date(2026, 12, 16)


def test_no_new_card_sends_him_somewhere_else():
    """AF3's scan, over the new texts."""
    e, c = rest("temporary"), {"at": "x", "quote": "q", "sources": [], "reason": "As reported.", "confidence": "high"}
    m = {"player_name": P, "limit": 17, "from": "2026-12-12", "games": 3, "until": None, "set_at": "x"}
    cards = [fc.cleared_question(e, c), fc.limit_question(m, [date(2026, 12, 12)], [(date(2026, 12, 12), 20)], 3),
             fc.limit_question({**m, "limit": None, "games": None, "until": "2026-12-20"}, [], [], 3)]
    for q in cards:
        for t in [q["why"], q["note"] or "", fc.TITLES[q["kind"]], *(x["label"] for x in q["choices"])]:
            assert not idr.ELSEWHERE.search(t), t
        assert 1 <= len(q["choices"]) <= 4 and all(len(x["label"]) <= 80 for x in q["choices"])


def test_the_worker_takes_every_kind_the_engine_sends():
    src = (ROOT / "deploy" / "gm-worker" / "src" / "drafts.js").read_text(encoding="utf-8")
    assert all(f'"{k}"' in src for k in fc.QUESTIONS) and '"minutes"' in src
    for p in ("modules/injury_ledger.py", "modules/minutes_limits.py"):
        s = (ROOT / p).read_text(encoding="utf-8")
        assert s.isascii() and "LEAGUE_LORE" not in s


# =============================================================================
# E. the real state, read only
# =============================================================================

@pytest.mark.slow
def test_the_real_backfill_read_only(monkeypatch):
    monkeypatch.undo()
    from modules.league_clock import league_now
    watched = [ROOT / "config" / "INJURY_OVERRIDES.json", ROOT / idr.RECORD_REL, ROOT / il.LEDGER_REL]
    digest = lambda: [hashlib.sha256(p.read_bytes()).hexdigest() if p.exists() else None for p in watched]     # noqa: E731
    before = digest()
    eps = il.episodes(il.read(ROOT) + il.events(ROOT, league_now()))
    entries = json.loads(watched[0].read_text(encoding="utf-8"))["players"]
    assert sum(e["entry_open"] for e in eps) == len(entries)
    assert all(e["days_out"] >= 1 for e in eps if e["returned"])
    print({"episodes": len(eps), "returned": sum(bool(e["returned"]) for e in eps),
           **{f: sum(e[f] is not None for e in eps) for f in (*il.FIELDS, "first_timeline", "first_timeline_days")}})
    assert digest() == before


def test_a_limit_counts_only_games_he_plays(tmp_path, monkeypatch):
    """Reviewer 12-19: his team's games after the limit began, but he played none of them (his return was pushed back):
    no "Is his limit lifted?" yet. Once he has played the limit's games, the card comes."""
    e = {"player_name": P, "nba_team": "AAA", "limit": 17, "from": "2026-12-12", "games": 2, "until": None, "usual": 30.0,
         "usual_from": "x", "set_at": "2026-12-12T10:00:00-08:00", "set_by": "x"}
    g = lg(tmp_path, monkeypatch, tag="HEALTHY", minutes=[e])
    logs(g.base, {}, through="2026-12-16")                               # 12-12, 12-13, 12-16 passed; he played none
    assert [c for c in g.night(3).pushed if c.get("subject") == "minutes"] == []
    logs(g.base, {"2026-12-19": 18, "2026-12-20": 22}, through="2026-12-20")
    (c,) = [c for c in g.night(5).pushed if c.get("subject") == "minutes"]
    assert c["title"] == "Is his limit lifted?"
