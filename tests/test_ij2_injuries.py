"""IJ2 (claude/HANDOFF_IJ2_INJURIES_2026-12-22.md): the injury system, more airtight. Made-up players and leagues.

  1. a rest night costs one game: who is one (the report's last word, exactly "Rest"), how long it holds, what wins over
     it, the precedence with it in, and every reader: the draw, the health percent, the hub, the advice screen, the closing line
  2. a Q who sat his team's last 2 games is checked like an O
  3. how long injuries have lasted: the absences, the open ones as open, the card's words
  4. the return dates scored: days late, small samples small, once a month
  6. "b2b 1 in N": the grammar, the draw on second nights only, the flag card's count and default
The parts that live in files IJ2 doesn't own (its patches) skip until those are in (PATCHED).
"""
from __future__ import annotations

import json
import sys
from datetime import date, datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

import numpy as np
import pytest

ROOT = Path(__file__).resolve().parent.parent
for p in (str(ROOT), str(ROOT / "scripts"), str(ROOT / "tests")):
    sys.path.insert(0, p)

from modules import absence, flag_cards as fc, hub_state as hs, injury_drafts as idr          # noqa: E402
from modules import injury_history as ih, injury_ledger as il, injury_score as sc             # noqa: E402
from modules import nba_injury_report as nr, phone_entries as pe, rest_patterns as rp         # noqa: E402
from modules import simulator_betting as sb                                                   # noqa: E402
from modules.data_loader import _LEAGUE_CONFIG                                                # noqa: E402
from modules.fetch_injury_statuses import Tags                                                # noqa: E402
from test_absence import MON                                                                  # noqa: E402
from test_id1_injury_drafts import worker                                                     # noqa: E402,F401
from test_ia2_rest import DAYS, SECOND, _NeverOut, _avail, _blocks, _hub                      # noqa: E402

LA = ZoneInfo("America/Los_Angeles")
PATCHED = hasattr(hs.Availability, "rest_night")
patched = pytest.mark.skipif(not PATCHED, reason="IJ2's patches to hub_state and the others aren't applied yet")
ISO = [d.isoformat() for d in DAYS]
SOME = {"kind": "b2b_one_in", "n": 2}


def nt(i, back=None):
    """A rest night as it's recorded: DAYS[i], and his team's next game."""
    return {"night": ISO[i], "back": ISO[i + 1] if back is None else back}


@pytest.fixture(autouse=True)
def _config(monkeypatch):
    """The two new config keys, passed in: the file gets them by config_patch.json."""
    monkeypatch.setitem(_LEAGUE_CONFIG["absence_rest_entry"], "b2b_one_in_min_nights", 6)
    monkeypatch.setitem(_LEAGUE_CONFIG, "injury_history", {"min_cases": 5})


# =============================================================================
# 1. a rest night
# =============================================================================

BOS, NYK = "Boston Celtics", "New York Knicks"


def rep(filed, *entries, not_submitted=(), run=None):
    """A stored report row. entries: (player, status, game day, reason[, team])."""
    return {"run_id": run or filed, "outcome": "ok", "filed_at": f"{filed}-05:00", "read_at": f"{filed}-05:00",
            "entries": [{"player": e[0], "status": e[1], "game_date": e[2], "reason": e[3],
                         "team": e[4] if len(e) > 4 else BOS} for e in entries],
            "not_submitted": [{"team": t, "game_date": d} for t, d in not_submitted]}


def rested(rows):
    return {x["player"]: x["game_date"] for x in nr.rest_listings(rows) if not x.get("managed")}


def test_a_rest_night_is_the_last_word_and_exactly_rest():
    a = rep("2026-10-26T18:00", ("Ann Oak", "Out", ISO[0], "Rest"), ("Bo Elm", "Out", ISO[0], "Injury/Illness - Rest"),
            ("Cy Fir", "Questionable", ISO[0], "Rest"), ("Di Ash", "Out", ISO[0], "Left Knee Injury Management"),
            ("Ed Yew", "Out", ISO[0], "rest"), ("Flo Bay", "Out", ISO[0], ""))
    assert rested([a]) == {"Ann Oak": ISO[0]}
    # a later report that lists him, whatever it says, is his last word
    for status, why in (("Questionable", "Rest"), ("Out", "Injury/Illness - Left Knee; Soreness"), ("Available", "Rest")):
        assert rested([a, rep("2026-10-27T12:00", ("Ann Oak", status, ISO[1], why))]) == {}
    # one that covers his game without him takes it back; his team not submitted, or another day's report, doesn't
    other = ("Gus Ivy", "Out", ISO[0], "Injury/Illness - Left Foot; Sprain", NYK)
    assert rested([a, rep("2026-10-26T19:00", other)]) == {}
    assert rested([a, rep("2026-10-26T19:00", other, not_submitted=[(BOS, ISO[0])])]) == {"Ann Oak": ISO[0]}
    assert rested([a, rep("2026-10-27T19:00", ("Gus Ivy", "Out", ISO[2], "Rest", NYK))]) == {"Ann Oak": ISO[0], "Gus Ivy": ISO[2]}
    # two games on one report: the later one is his word
    assert rested([rep("2026-10-26T18:00", ("Ann Oak", "Out", ISO[0], "Rest"),
                       ("Ann Oak", "Out", ISO[1], "Injury/Illness - Left Knee; Soreness"))]) == {}
    # the order is the filing's, and an unreadable or repeated row says nothing
    assert rested([{"run_id": "x", "outcome": "unreadable"}, dict(a, run_id="b"),
                   {"run_id": "c", "outcome": "ok", "filed_at": a["filed_at"], "same_as": "b"}]) == {"Ann Oak": ISO[0]}


KNOWN = {"Ann Oak": "BOS", "Bo Elm": "BOS", "Fay Free": "BOS"}


def judged(rows, tags, today, *, entry_out=(), fas=None):
    t = Tags(tags, fas or {})
    r = dict(rows[-1], rest_listings=nr.rest_listings(rows))
    return nr.assess(r, t, {"Nick": ["Ann Oak", "Bo Elm"]}, lambda n: False, today, KNOWN,
                     cfg={"stale_hours": 48}, team_dates={"BOS": DAYS},
                     override_out_on_date=lambda n, d: (n, d.isoformat()) in set(entry_out))


def test_a_rest_night_holds_until_his_teams_next_game():
    rows = [rep("2026-10-26T18:00", ("Ann Oak", "Out", ISO[0], "Rest"), ("Fay Free", "Out", ISO[0], "Rest"))]
    night = judged(rows, {"Ann Oak": "HEALTHY", "Bo Elm": "HEALTHY"}, DAYS[0], fas={"Fay Free": "O"})
    assert night["rest_out"] == {"Ann Oak": nt(0)} and night["fa_rest_out"] == {"Fay Free": nt(0)}
    assert night["flags"][0]["text"] == "NBA report: Ann Oak out tonight: rest (Yahoo: no tag)"
    assert "Ann Oak out for rest 10-26: that game only" in nr.summary(rows[0], night)
    # the morning after: no report lists him, Yahoo still has him O
    assert judged(rows, {"Ann Oak": "O"}, DAYS[1])["rest_out"] == {"Ann Oak": nt(0)}
    # Yahoo cleared him: nothing left to stop. His team has played since: the O is about something else
    assert judged(rows, {"Ann Oak": "HEALTHY"}, DAYS[1])["rest_out"] == {}
    assert judged(rows, {"Ann Oak": "O"}, DAYS[2])["rest_out"] == {}


def test_nicks_injury_entry_wins_over_a_rest_night():
    rows = [rep("2026-10-26T18:00", ("Ann Oak", "Out", ISO[0], "Rest"))]
    assert judged(rows, {"Ann Oak": "O"}, DAYS[0], entry_out=[("Ann Oak", ISO[0])])["rest_out"] == {}


def test_a_player_out_for_the_season_is_never_a_rest_night():
    """With one recorded the line would refuse (PlaysEntryConflict: OFS against a day he plays from)."""
    rows = [rep("2026-10-26T18:00", ("Ann Oak", "Out", ISO[0], "Rest"))]
    for today in DAYS[:2]:
        assert judged(rows, {"Ann Oak": "OFS"}, today)["rest_out"] == {}


def test_the_o_chain_stops_after_the_rest_night():
    night = {"nba_report": {"A": {ISO[0]: "O"}}, "rest_out": {"A": nt(0)}}
    for tag in ("O", "Q", "D", None):
        av = _avail(_blocks(tag, night), _NeverOut())
        assert not av[:, 0].any() and av[:, 1:].all(), tag           # that game and no other
    # the same as "plays from" the next game, draw for draw; without it the O costs more
    as_entry = {"nba_report": night["nba_report"], "plays": {"A": ISO[1]}}
    assert (_avail(_blocks("O", night), _NeverOut()) == _avail(_blocks("O", as_entry), _NeverOut())).all()
    assert _avail(_blocks("O", {"nba_report": night["nba_report"]}), _NeverOut())[:, 1].mean() == pytest.approx(0.5, abs=0.01)
    assert "NBA report: out for rest 2026-" in _blocks("O", night).basis and "Commissioner" not in _blocks("O", night).basis


def test_the_precedence_with_the_rest_night_in_it():
    base = {"nba_report": {"A": {ISO[0]: "O"}}, "rest_out": {"A": nt(0)}}
    # the report beats it on the next game
    av = _avail(_blocks("O", {**base, "nba_report": {"A": {ISO[0]: "O", ISO[1]: "O"}}}), _NeverOut())
    assert not av[:, :2].any() and av[:, 2:].all()
    # a rest entry still decides the games after it
    av = _avail(_blocks("O", {**base, "rest": {"A": {"kind": "b2b"}}}), _NeverOut())
    assert [bool(av[:, j].all()) for j in range(5)] == [False, False, True, False, True]
    # Nick's "plays" entry keeps its own date
    assert absence.plays_dates({**base, "plays": {"A": ISO[3]}}) == {"A": ISO[3]}
    # an override's own week has no tag at all (tag_suppressed: tests/test_absence.py); OFS: the next test
    assert absence.plays_dates({"rest_out": {"A": nt(1)}}) == {"A": DAYS[2]}          # his team's next game, not the next day
    assert isinstance(absence.plays_dates(base)["A"], absence.AfterRest)


def test_a_rest_night_rides_on_the_tags_and_is_checked():
    t = Tags({"A": "O"}, {}, decided={"rest_out": {"A": nt(0)}})
    assert Tags.from_json(json.loads(json.dumps(t.to_json()))).decided == {"rest_out": {"A": nt(0)}}
    assert Tags({}, {}, decided={"rest_out": {}}).decided == {}
    for bad in ("soon", ISO[0], {"night": ISO[0]}, nt(0, ISO[0]), {**nt(0), "x": 1}):
        with pytest.raises(ValueError):
            absence.decided_checked({"rest_out": {"A": bad}})
    import copy
    import pickle
    d = absence.after_rest(ISO[0], ISO[1])
    for same in (pickle.loads(pickle.dumps(d)), copy.deepcopy(d)):
        assert same == DAYS[1] and same.night == DAYS[0]
    assert absence.rest_night_text(DAYS[0], DAYS[0]) == "Out tonight: rest"
    assert absence.rest_night_text(DAYS[1], DAYS[0]) == absence.rest_night_text(DAYS[1]) == "Out Tue 10-27: rest"
    assert absence.rest_night_text(DAYS[0], DAYS[1]) == "Rested Mon 10-26: that game only"


@patched
def test_the_health_percent_and_whos_missing_count_one_game():
    from test_team_health import by_player, health, world
    from modules import report_builder as rb
    decided = {"nba_report": {"Chet Holmgren": {"2026-11-04": "O"}}, "rest_out": {"Chet Holmgren": {"night": "2026-11-04", "back": "2026-11-06"}}}
    for tag in ("O", "HEALTHY"):                                   # Yahoo caught up or not
        t = Tags({"Chet Holmgren": tag}, {}, decided=decided)
        c = by_player(health(world(slots={}), t), "Hayden")["Chet Holmgren"]
        assert (c["expected_missed"], c["week_games"], c["availability_pct"]) == (1.0, 4, 75)
        assert c["why"] == "Out Wed 11-04: rest, 1 of 4 games"
        # the hub's shape, by name: plain tags, the record's decided beside them (12-22: the "plays" entry was dropped here)
        hub = rb.build_current_team_health(world(slots={}), 2, injury_statuses={"Chet Holmgren": tag}, decided=decided)
        assert by_player(hub, "Hayden")["Chet Holmgren"] == c
    # a rest night in another week costs this one nothing
    t = Tags({"Chet Holmgren": "O"}, {}, decided={"rest_out": {"Chet Holmgren": {"night": "2026-10-30", "back": "2026-11-02"}}})
    assert "Chet Holmgren" not in by_player(health(world(slots={}), t), "Hayden")


@patched
def test_the_hub_says_why_and_counts_one_game():
    dec = {"nba_report": {"A": {ISO[0]: "O"}}, "rest_out": {"A": nt(0)}}
    av = _hub("O", dec)
    assert [av.plays("A", d) for d in DAYS] == [False, True, True, True, True]
    assert [c["text"] for c in av.decided_chips("A")] == ["Out tonight: rest"]
    assert hs.free_agent_status(av, "A", "O", DAYS)["chips"] == [{"text": "Out tonight: rest", "kind": "out"}]
    after = _hub("O", {"rest_out": {"A": nt(0)}}, today=DAYS[1])
    assert all(after.plays("A", d) for d in DAYS[1:])
    assert [c["text"] for c in after.decided_chips("A")] == ["Rested Mon 10-26: that game only"]
    # Nick's own entry still reads as his
    assert [c["text"] for c in _hub("O", {"plays": {"A": ISO[1]}}).decided_chips("A")] == \
        [f"Commissioner's call: plays from Tue {ISO[1][5:]}"]


@patched
def test_the_closing_line_the_advice_screen_and_the_free_agents_carry_it():
    from types import SimpleNamespace
    from modules import advice_v2 as av2, closing_line as cl
    t = Tags({"A": "O", "B": "O"}, {}, decided={"rest_out": {"A": nt(0), "B": nt(0)}},
             free_agent_decided={"rest_out": {"F": nt(2)}})
    out, _left, _joined = cl.align_to_close(t, ["A"])
    assert out.decided == {"rest_out": {"A": nt(0)}}
    assert Tags.from_json(t.to_json()).free_agent_decided == {"rest_out": {"F": nt(2)}}
    got = av2.screen_decided(SimpleNamespace(decided=t.decided, fa_decided=t.free_agent_decided))
    assert got["plays"] == {"A": ISO[1], "B": ISO[1], "F": ISO[3]}
    row = {"run_id": "r", "tags": t.to_json()}
    assert hs.free_agent_decided(row, ["F", "A"]) == {"rest_out": {"F": nt(2), "A": nt(0)}}


# =============================================================================
# 2. a Q who sat his team's last 2 games
# =============================================================================

def test_sat_last_reads_the_last_games_and_guesses_nothing():
    today = DAYS[3]
    sat, played = [0.0, 0], [21.0, 1]
    assert idr.sat_last({ISO[1]: sat, ISO[2]: sat, ISO[0]: played}, DAYS, today, 2) is True
    assert idr.sat_last({ISO[1]: sat, ISO[2]: played}, DAYS, today, 2) is False
    assert idr.sat_last({ISO[1]: played, ISO[2]: sat, ISO[3]: sat}, DAYS, today, 2) is False      # tonight isn't played yet
    assert idr.sat_last({ISO[2]: sat}, DAYS, today, 2) is None                                 # a box score is missing
    assert idr.sat_last(None, DAYS, today, 2) is None and idr.sat_last({ISO[0]: sat}, DAYS, DAYS[1], 2) is None


def _q(**k):
    return {"player": "Ann Oak", "tag": "Q", "entry": None, "plays": False, "unconfirmed": False, "report": [],
            "since": "2026-10-26", **k}


def test_only_a_q_who_sat_both_with_no_entry_is_checked():
    today = DAYS[3]
    kind, code, why = idr.trigger_of(_q(q_sat=True), today, 2)
    assert (kind, code) == ("new", "tag-q") and "sat his team's last 2 games" in why
    for c in (_q(q_sat=False), _q(q_sat=None), _q(), _q(q_sat=True, plays=True), _q(q_sat=True, tag="D"),
              _q(q_sat=True, tag="HEALTHY")):
        assert idr.trigger_of(c, today, 2) is None
    # with an entry he stays on the entry's own rules
    e = {"player_name": "Ann Oak", "return_date": "2026-12-20"}
    assert idr.trigger_of(_q(q_sat=True, entry=e), today, 2) is None


def test_the_step_checks_him_like_an_o(tmp_path, monkeypatch):
    from test_id1_injury_drafts import NOW, cands, league, names, records
    from modules import player_actuals as pa
    base = league(tmp_path)
    games = [NOW.date() - timedelta(days=k) for k in (3, 1)]
    monkeypatch.setattr(fc, "team_dates", lambda _b: {"AAA": games + [NOW.date()], "BBB": games, "CCC": games, "DEN": games})
    days = {"Alpha Player": {g.isoformat(): [0.0, 0] for g in games}, "Jayson Tatum": {g.isoformat(): [9.0, 1] for g in games}}
    monkeypatch.setattr(pa, "load", lambda *a, **k: {"players": {}})
    monkeypatch.setattr(pa, "find_days", lambda _a, n: days.get(n))
    r = records({"Alpha Player": "Q", "Jayson Tatum": "Q"}, {"Nikola Jokic": "Q"})
    got = names(cands(base, r)[0])
    assert ("Alpha Player", "new", "tag-q") in got
    assert not any(n in ("Jayson Tatum", "Nikola Jokic") for n, _k, _t in got)
    fx = idr.facts(base, NOW, records=r, report={"entries": []}, history=[])
    assert fx["q"] == {"unknown": ["Nikola Jokic"], "error": None}         # named, never guessed
    monkeypatch.setattr(pa, "load", lambda *a, **k: 1 / 0)
    assert "ZeroDivisionError" in idr.facts(base, NOW, records=r, report={"entries": []}, history=[])["q"]["error"]


# =============================================================================
# 3. how long injuries have lasted
# =============================================================================

D0 = date(2026, 11, 11)
TEAM = [D0 + timedelta(days=2 * i) for i in range(-3, 12)]            # every other day, three games before the reports begin


def day(i):
    return (D0 + timedelta(days=2 * i)).isoformat()


def hurt(name, *games, why="Injury/Illness - Left Ankle Sprain", status="Out"):
    return [(name, status, day(i), why) for i in games]


def history(entries, played, through=11, every=True):
    """One report a game day; the box scores: `played` {player: the games he played}, 0 on every other day."""
    rows = [rep(f"{day(i)}T18:00", *[e for e in entries if e[2] == day(i)], ("Someone Else", "Out", day(i), "G League", NYK))
            for i in range(0, through + 1)] if every else []
    span = [(TEAM[0] + timedelta(days=k)).isoformat() for k in range((date.fromisoformat(day(through)) - TEAM[0]).days + 1)]
    logs = {p: {d: [9.0, 1] if d in {day(i) for i in g} else [0.0, 0] for d in span} for p, g in played.items()}
    return ih.build(rows, logs.get, {"BOS": TEAM, "NYK": TEAM}, date.fromisoformat(day(through)))


def one(h, name="Ann Oak"):
    got = [a for a in h["absences"] if a["player"] == name]
    assert len(got) == 1, got
    return got[0]


def test_an_absence_runs_from_the_first_game_missed_to_the_first_one_back():
    a = one(history(hurt("Ann Oak", 2, 3, 4), {"Ann Oak": [0, 1, 5, 6]}))
    assert (a["first_missed"], a["back"], a["games"], a["days"], a["open"]) == (day(2), day(5), 3, 6, False)
    assert (a["body_part"], a["side"], a["type"], a["began_before"]) == ("ankle", "left", "sprain", False)
    # a missed game before it that a report covered without him (the coach's choice) isn't part of it
    a = one(history(hurt("Ann Oak", 2, 3), {"Ann Oak": [0, 4]}))
    assert a["first_missed"] == day(2)
    # two injuries, a game played between: two absences
    h = history(hurt("Ann Oak", 1) + hurt("Ann Oak", 4, why="Injury/Illness - Left Knee Soreness"), {"Ann Oak": [0, 2, 3, 5]})
    assert [(x["body_part"], x["days"]) for x in h["absences"]] == [("ankle", 2), ("knee", 2)]


def test_an_open_absence_is_open_and_an_old_one_is_not_counted():
    a = one(history(hurt("Ann Oak", 9, 10, 11), {"Ann Oak": list(range(0, 9))}))
    assert a["open"] and a["back"] is None and a["days"] == 5            # at least: the last logged day included
    h = history(hurt("Ann Oak", 0, 1), {"Ann Oak": [2]})                 # out before the first report: three games more
    assert one(h)["began_before"] and one(h)["first_missed"] == TEAM[0].isoformat() and h["coverage"]["counted"] == 0


def test_what_is_no_injury_is_left_out_and_the_unseen_are_named():
    h = history(hurt("Ann Oak", 2, why="Rest") + hurt("Bo Elm", 2, why="Injury/Illness - Left Knee Injury Management")
                + hurt("Cy Fir", 2, status="Questionable") + hurt("Di Ash", 2),
                {n: [0, 1, 3] for n in ("Ann Oak", "Bo Elm", "Cy Fir")})
    assert h["absences"] == [] and h["unseen"] == ["Di Ash"]
    assert h["coverage"]["players_hurt"] == 2 and h["coverage"]["players_unseen"] == 1
    # the heading's own "Illness" is no type; two injuries in one reason name neither
    assert one(history(hurt("Ann Oak", 2, why="Injury/Illness - Left Ankle"), {"Ann Oak": [3]}))["type"] is None
    two = one(history(hurt("Ann Oak", 2, why="Injury/Illness - Right Hamstring Strain, Left Ankle Sprain"), {"Ann Oak": [3]}))
    assert two["body_part"] is None
    assert one(history(hurt("Ann Oak", 2, why="Injury/Illness - Illness"), {"Ann Oak": [3]}))["type"] == "illness"


def case(days, open_=False, part="ankle", typ="sprain", player="X", before=False):
    return {"player": player, "body_part": part, "type": typ, "days": days, "open": open_, "began_before": before}


def test_the_median_counts_an_open_absence_as_open():
    assert ih.median_days([case(d) for d in (2, 4, 6, 8)]) == 5.0          # none open: the plain median
    assert ih.median_days([case(d) for d in (2, 4, 30)]) == 4.0
    # one still out after 3 days is "at least 3": as a finished case it would read 3
    assert ih.median_days([case(2), case(3, True), case(10)]) == 10.0
    assert ih.median_days([case(2), case(20, True), case(30, True)]) is None    # over half could still be out
    assert ih.median_days([]) is None


def test_the_card_says_its_count_and_nothing_under_the_minimum():
    sprains = [case(d, player=f"P{d}") for d in (4, 8, 12, 16, 20)]
    line = {"reason": "Injury/Illness - Left Ankle Sprain"}
    assert ih.card_text(sprains, "Me", None, line) == "The last 5 ankle sprains: 12.0 days missed (median)"
    assert ih.card_text(sprains[:4], "Me", None, line) is None
    assert ih.card_text(sprains, "P20", None, line) is None                      # his own is no comparison
    assert ih.card_text(sprains[:4] + [case(9, True)], "Me", None, line).endswith("(median), 1 still out")
    assert ih.card_text(sprains[:1] + [case(30, True)] * 4, "Me", None, line) == \
        "The last 5 ankle sprains: 4 still out, so no typical length yet"
    assert ih.card_text(sprains + [case(99, before=True)] * 9, "Me", None, line).startswith("The last 5 ")


def test_a_sprained_ankle_is_never_compared_with_a_broken_one():
    mixed = [case(d, player=f"P{d}") for d in (4, 8, 12, 16, 20)] + [case(80, typ="fracture", player="F")]
    assert ih.card_text(mixed, "Me", {"body_part": "ankle", "type": "fracture"}, None) is None
    assert ih.card_text(mixed, "Me", {"body_part": "ankle", "type": "sprain"}, None).startswith("The last 5 ankle sprains")
    # only the body part known: every kind, and it says so
    assert ih.card_text(mixed, "Me", {"body_part": "ankle", "type": None}, {"reason": "Injury/Illness - Left Ankle"}) == \
        "The last 6 ankle injuries of any kind: 14.0 days missed (median)"
    # the report's type is about the report's part only
    assert ih.shape_for({"body_part": "knee"}, {"reason": "Injury/Illness - Left Ankle Sprain"}) == ("knee", None)
    assert ih.card_text(mixed, "Me", None, None) is None


def test_the_history_minimum_is_required(monkeypatch):
    with pytest.raises(KeyError, match="min_cases"):
        ih.config({})
    with pytest.raises(ValueError):
        ih.config({"injury_history": {"min_cases": 0}})
    assert ih.card_text([], "Me", None, {"reason": "Injury/Illness - Left Ankle"}, {}) is None      # nothing to say, nothing read


def test_the_history_rides_on_the_cards_return_line():
    d = {"fresh_text": "newest news: Fri 12-18", "history_text": "The last 8 ankle sprains: 12.0 days missed (median)"}
    assert idr.with_fresh("Back Mon 12-22", d) == ("Back Mon 12-22 \u00b7 newest news: Fri 12-18 \u00b7 "
                                                   "The last 8 ankle sprains: 12.0 days missed (median)")
    assert "ankle" not in idr.with_fresh("He's back", {**d, "back": "played"})
    assert len(idr.with_fresh("x" * 390, d)) <= 400                              # the Worker's limit


# =============================================================================
# 4. the return dates, scored
# =============================================================================

GAMES = [date(2026, 12, 1) + timedelta(days=2 * i) for i in range(15)]             # Dec 1, 3, 5, ...


def ep(said, back, *, frm="entry", url=None, t=None, season="S", player="Ann Oak"):
    return {"season": season, "player": player, "nba_team": "BOS", "opened_from": frm, "first_return": said, "returned": back,
            "first_timeline": t or ({"kind": "date", "date": said, "url": url} if url else None)}


def scored(*eps, today=date(2026, 12, 22)):
    return sc.score(list(eps), {"BOS": GAMES}, "S", today)


def test_days_late_count_from_the_game_the_date_promised():
    s = scored(ep("2026-12-04", "2026-12-05"), ep("2026-12-05", "2026-12-09"), ep("2026-12-09", "2026-12-07"))
    assert [r["late"] for r in s["rows"]] == [0, 4, -2]                  # 12-04 is an off day: his next game was the 5th
    assert (s["file"]["later"], s["file"]["sooner"], s["file"]["on_day"], s["file"]["median"]) == (1, 1, 1, 0.0)


def test_a_player_still_out_past_his_date_counts_as_late():
    s = scored(ep("2026-12-10", None), ep("2027-01-05", None), ep(None, None), ep("2026-12-01", "2026-12-01", frm="first out week"),
               ep("2026-12-01", "2026-12-01", season="old"))
    assert s["rows"] == [{"player": "Ann Oak", "said": "2026-12-10", "returned": None, "late": 11, "settled": False}]
    assert (s["file"]["still_out"], s["file"]["later"], s["not_due"], s["no_first_date"]) == (1, 1, 2, 1)


def test_small_samples_read_as_small():
    few = scored(*[ep("2026-12-05", "2026-12-07")] * 9)
    assert "Only 9 back: too few to judge." in sc.line(few) and "Typically" not in " ".join(sc.render(few))
    enough = scored(*[ep("2026-12-05", "2026-12-07")] * 10)
    assert sc.line(enough) == ("Our first return dates, through 12-22: 10 checked, 10 later than said, 0 sooner, 0 on the day. "
                               "Typically 2.0 days late (median).")
    assert sc.line(scored()) == "Our first return dates, through 12-22: none to check yet."


def test_outlets_are_ranked_only_with_five_each():
    espn, nba, si = "https://www.espn.com/x", "https://nba.com/y", "https://si.com/z"
    s = scored(*[ep("2026-12-05", "2026-12-05", url=nba)] * 5, *[ep("2026-12-05", "2026-12-09", url=espn)] * 5,
               ep("2026-12-05", "2026-12-20", url=si))
    assert [(o["outlet"], o["ranked"], o["n"]) for o in s["outlets"]] == [("espn.com", True, 5), ("nba.com", True, 5), ("si.com", False, 1)]
    assert "(median)" not in [x for x in sc.render(s) if "si.com" in x][0]
    s = scored(*[ep("2026-12-05", "2026-12-05", url=nba)] * 5, *[ep("2026-12-05", "2026-12-09", url=espn)] * 4)
    assert not any(o["ranked"] for o in s["outlets"]) and "no ranking" in " ".join(sc.render(s))
    # a range is its later end; a re-evaluation and "at least" give no return date
    rng = {"kind": "range", "from": "2026-12-01", "low": 2, "high": 4, "date": None, "url": espn}
    assert sc.outlet_date(rng) == ("espn.com", date(2026, 12, 5))
    assert sc.outlet_date({**rng, "high": None}) is None and sc.outlet_date({**rng, "kind": "reeval"}) is None


def test_the_month_is_scored_once_and_kept(tmp_path, monkeypatch):
    calls = []
    monkeypatch.setattr(sc, "of_state", lambda b, d: calls.append(d) or scored(ep("2026-12-05", "2026-12-07")))
    a = sc.monthly(tmp_path, datetime(2026, 12, 23, 0, 12, tzinfo=LA))
    b = sc.monthly(tmp_path, datetime(2026, 12, 30, 0, 12, tzinfo=LA))
    c = sc.monthly(tmp_path, datetime(2027, 1, 1, 0, 12, tzinfo=LA))
    assert (a["wrote"], b["wrote"], c["wrote"], len(calls)) == (True, False, True, 2) and a["line"] == b["line"]
    assert set(sc.read(tmp_path)["months"]) == {"2026-12", "2027-01"}
    (tmp_path / sc.SCORE_REL).write_text("{}")
    with pytest.raises(ValueError):
        sc.read(tmp_path)


def test_the_first_return_date_is_the_first_the_entry_gave():
    row = {"schema": 1, "ep": "e", "season": "S", "player": "Ann Oak", "from": "entry"}
    rows = [{**row, "event": "open", "on": "2026-11-20", "return_date": None},
            {**row, "event": "entry", "on": "2026-11-22", "return_date": "2026-12-01"},
            {**row, "event": "entry", "on": "2026-11-30", "return_date": "2026-12-20"}]
    e = il.episodes(rows)[0]
    assert (e["first_return"], e["entry_return"]) == ("2026-12-01", "2026-12-20")


def test_the_step_puts_the_history_on_the_card_and_the_score_on_the_line(tmp_path, monkeypatch, worker):
    from test_id1_injury_drafts import Fake, good_date, league, run
    sprains = [case(d, part="hamstring", typ="strain", player=f"P{d}") for d in (4, 8, 12, 16, 20)]
    quote = "expected to return Nov. 20 after a left hamstring strain"

    def answer(_c):
        a = good_date("2026-11-20")
        a["details"] = {"body_part": "hamstring", "side": "left", "type": "strain", "grade": None, "source": 1, "quote": quote}
        return a, [(a["sources"][0]["url"], "Update")]
    from test_id1_injury_drafts import records
    r = records({"Coby White": "HEALTHY", "Alpha Player": "O"})
    monkeypatch.setattr(ih, "load", lambda _b: {"absences": sprains, "coverage": {}, "unseen": []})
    monkeypatch.setattr(sc, "of_state", lambda _b, _d: scored())
    out = run(league(tmp_path, entries=[]), Fake(answer), recs=r)
    card = worker.pushed[0]["drafts"][0]
    assert card["player"] == "Alpha Player" and "The last 5 hamstring strains: 12.0 days missed (median)" in card["return_text"]
    assert worker.lines[-1]["note"].endswith("Our first return dates, through 12-22: none to check yet.") and out["score"]["wrote"]
    # both failing: the card and the line still go, and the run says so
    monkeypatch.setattr(ih, "load", lambda _b: 1 / 0)
    monkeypatch.setattr(sc, "of_state", lambda _b, _d: 1 / 0)
    base = league(tmp_path / "b", entries=[])
    out = run(base, Fake(answer), recs=r)
    said = "; ".join(out["notes"])
    assert "INJURY HISTORY FAILED (ZeroDivisionError" in said and "THE MONTHLY SCORE FAILED (ZeroDivisionError" in said
    assert "last 5" not in worker.pushed[-1]["drafts"][0]["return_text"] and said in out["detail"]
    assert "ZeroDivisionError" in idr.read_record(base)["last_run"]["score"]["error"]


def test_the_score_is_a_note_never_a_red_part():
    s = idr.summary(datetime(2026, 12, 23, 0, 12, tzinfo=LA), entries=1, followed=1, unchecked=[], missed=[],
                    unfollowed=["Ann Oak"], score="Our first return dates: none to check yet.")
    assert s["note"] == ("Not re-checked (not in Yahoo's player list, or not O there): Ann Oak. "
                         "Our first return dates: none to check yet.")
    assert s["red"] == [] and idr.summary(datetime(2026, 12, 23, tzinfo=LA), entries=1, followed=1, unchecked=[],
                                          missed=[])["note"] is None


# =============================================================================
# 6. "sometimes sits second nights"
# =============================================================================

@pytest.mark.parametrize("title", ["Rest: Ann Oak b2b 1 in 2", "Rest: Ann Oak b2b 1 in 3 review 01/05",
                                   "Rest: Ann Oak b2b 1 in 2 temporary", "Rest: Ann Oak b2b 1 in 4 permanent review 01/05"])
def test_the_new_form_round_trips(title):
    p = pe.parse_title(title, ["Nick"])
    assert p["name"] == "Ann Oak" and p["spec"]["kind"] == "b2b_one_in" and pe.format_title(p) == title


def test_every_older_form_parses_exactly_as_before():
    rest = {"kind": "injury", "form": "rest", "name": "Ann Oak", "md": None}
    for title, want in (("Rest: Ann Oak b2b", {**rest, "spec": {"kind": "b2b"}}),
                        ("Rest: Ann Oak 1 in 4", {**rest, "spec": {"kind": "one_in", "n": 4}}),
                        ("Rest: Ann Oak b2b review 01/05", {**rest, "spec": {"kind": "b2b"}, "md": (1, 5)}),
                        ("Rest: Ann Oak 1 in 4 temporary", {**rest, "spec": {"kind": "one_in", "n": 4}, "term": "temporary"}),
                        ("Rest: Ann Oak b2b permanent", {**rest, "spec": {"kind": "b2b"}, "term": "permanent"}),
                        ("Rest: Ann Oak temporary", {"kind": "injury", "form": "rest-term", "name": "Ann Oak", "term": "temporary"}),
                        ("Rest: Ann Oak no entry", {"kind": "injury", "form": "rest-no-entry", "name": "Ann Oak"}),
                        ("Rest remove: Ann Oak", {"kind": "injury", "form": "rest-remove", "name": "Ann Oak"})):
        assert pe.parse_title(title, ["Nick"]) == want and pe.format_title(want) == title
    for bad in ("Rest: Ann Oak b2b 1 in 1", "Rest: Ann Oak b2b 1 in", "Rest: Ann Oak b2b 2 in 3", "Rest: Ann Oak b2b 1 in 0"):
        with pytest.raises(pe.TitleRefused):
            pe.parse_title(bad, ["Nick"])


def test_its_words_and_its_shape():
    assert absence.rest_text(SOME) == "sits about 1 in 2 back-to-back second nights"
    assert [absence.rest_form(s) for s in ({"kind": "b2b"}, {"kind": "one_in", "n": 4}, SOME)] == ["b2b", "1 in 4", "b2b 1 in 2"]
    assert absence.rest_probability(SOME) == 0.5
    for bad in ({"kind": "b2b_one_in"}, {"kind": "b2b_one_in", "n": 1}, {"kind": "b2b", "n": 2}):
        with pytest.raises(ValueError):
            absence.rest_spec(bad)
    assert absence.rest_absence(SOME, DAYS, MON, 82) == (1.0, 1.0)               # two second nights at a half


def test_the_plan_gives_a_chance_on_second_nights_only():
    p = absence.plan_games(None, [], (), MON, {}, None, SOME, DAYS)
    assert p.rest_nights == tuple((d, 0.5) for d in sorted(SECOND)) and p.rest == frozenset() and p.rest_p == 0.0
    # the report and the chain decide theirs first, as for "b2b"
    p = absence.plan_games("Q", DAYS[:3], (), MON, {DAYS[3]: "plays"}, None, SOME, DAYS)
    assert p.rest_nights == ()


@patched
def test_the_draw_is_a_half_of_second_nights_and_no_other_game():
    av = _avail(_blocks(decided={"rest": {"A": SOME}}), _NeverOut())
    for j, d in enumerate(DAYS):
        assert av[:, j].mean() == (pytest.approx(0.5, abs=0.01) if d in SECOND else 1.0), d
    # keyed as "1 in N" is: the same night reads the same draw
    every = _avail(_blocks(decided={"rest": {"A": {"kind": "one_in", "n": 2}}}), _NeverOut())
    assert (av[:, 1] == every[:, 1]).all()


@patched
def test_the_hub_never_shows_a_chance_as_a_certain_sit():
    av = _hub(None, {"rest": {"A": SOME}})
    assert [av.grid_status("A", d) for d in DAYS] == ["plays"] * 5
    assert [c["text"] for c in av.decided_chips("A")] == ["Commissioner's call: sits about 1 in 2 back-to-back second nights"]


def test_keep_leaves_his_other_nights_alone(monkeypatch):
    from modules.projections import TeamProjections
    from test_absence import _betting_data, _proj
    data = _betting_data({"BOS": DAYS})
    teams = {"Nick": TeamProjections("Nick", {"A": _proj("A", "BOS", gp=60.0)})}
    dec = {"rest": {"A": SOME}}
    monkeypatch.setitem(_LEAGUE_CONFIG["absence_rest_entry"], "baseline", "keep")
    with_, without = (sb.baseline_blocks(data, teams, sb.KeyedDraws(1, 50), MON, decided=x)["A"] for x in (dec, None))
    assert with_.rate == without.rate and (with_.season_mask() == without.season_mask()).all()


def flag(sat, seen, **k):
    nights = [[(date(2026, 11, 1) + timedelta(days=7 * i)).isoformat(), i < sat] for i in range(seen)]
    return {"player": "Ann Oak", "kind": "rest-flag", "title": "t", "last": [2, 4], "recent": nights, **k}


def offered(sat, seen, minimum=6):
    got = fc.rest_choices(flag(sat, seen), minimum, 4)
    return [c["line"].removeprefix("Rest: Ann Oak ") for c in got["choices"]], got["note"]


def test_the_flag_card_shows_the_count_and_offers_it_only_with_enough():
    lines, note = offered(4, 8)
    assert lines == ["b2b 1 in 2 permanent", "b2b 1 in 2 temporary", "b2b permanent", "no entry"]
    assert note == "He sat 4 of 8 second nights this season after playing the first."
    assert offered(2, 6)[0][0] == "b2b 1 in 3 permanent" and offered(5, 6)[0][0] == "b2b 1 in 2 permanent"
    lines, note = offered(2, 5)
    assert lines == ["no entry", "b2b permanent", "b2b temporary", "1 in 4 permanent"]
    assert note.endswith("Under 6 is too few to call a pattern, so no entry comes first.") and "2 of 5" in note
    # every one of at least the flag's own four is the pattern itself; two of two isn't
    assert offered(4, 4)[0][0] == "b2b permanent" and offered(2, 2)[0][0] == "no entry"
    for sat, seen in ((4, 8), (2, 5), (4, 4)):
        for c in fc.rest_choices(flag(sat, seen), 6, 4)["choices"]:
            p = pe.parse_title(c["line"], ["Nick"])
            assert pe.format_title(p) == c["line"] and len(c["label"]) <= 80
        assert len(offered(sat, seen)[0]) <= 4                                   # the Worker's most


def test_the_minimum_is_required_and_a_typed_entry_never_reads_it(monkeypatch):
    c = {"absence_rest_entry": {k: v for k, v in _LEAGUE_CONFIG["absence_rest_entry"].items() if k != "b2b_one_in_min_nights"}}
    with pytest.raises(KeyError, match="b2b_one_in_min_nights"):
        absence.b2b_one_in_min_nights(c)
    monkeypatch.delitem(_LEAGUE_CONFIG["absence_rest_entry"], "b2b_one_in_min_nights")
    assert absence.plan_games(None, [], (), MON, {}, None, SOME, DAYS).rest_nights
    assert pe.parse_title("Rest: Ann Oak b2b 1 in 2", ["Nick"])["spec"] == SOME


def test_the_entry_is_stored_and_never_ends_itself(tmp_path):
    import overrides as ov
    from test_ia2_rest import NOW, _project_with_tag
    base = _project_with_tag(tmp_path)
    ch = ov.rest_change(base, "Coby White", SOME, now=NOW, by="issue #1", term="temporary")
    assert (ch["after"]["kind"], ch["after"]["n"]) == ("b2b_one_in", 2)
    assert "each back-to-back's second night he sits with probability 1 in 2, and no other game" in ch["shown"][0]
    # he is expected to play some of them, so one played ends nothing
    assert rp.entry_question(ch["after"], {}, DAYS, DAYS[-1], 2) is None
    assert ov.main(["--base-path", str(base), "rest", "Coby White", "--b2b", "--b2b-one-in", "2", "--yes"]) == 2


# =============================================================================
# real state, read only
# =============================================================================

@pytest.mark.slow
def test_real_state_the_rest_nights_since_11_11_played_their_next_game():
    """The rule's own measurement (8 of 8 on 12-22): if it stops holding, the rule needs another look."""
    from modules import player_actuals as pa
    if not (ROOT / nr.REPORT_FILE).is_file():
        pytest.skip("no stored NBA reports here")
    rows, act, dates = nr.read_rows(ROOT), pa.load(ROOT), fc.team_dates(ROOT)
    played = checked = 0
    for p, his in ih.listings(rows).items():
        for d, x in his.items():
            if x["status"] != "Out" or x["reason"] != absence.REST_REASON:
                continue
            nxt = next((g.isoformat() for g in sorted(dates[nr.TEAMS[x["team"]]]) if g.isoformat() > d), None)
            v = (pa.find_days(act, p) or {}).get(nxt)
            if v is not None:
                checked, played = checked + 1, played + (v[1] >= 1)
    assert checked >= 8 and played / checked >= 0.75, f"{played} of {checked}"
