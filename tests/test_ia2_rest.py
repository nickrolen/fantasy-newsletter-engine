"""IA2 (claude/HANDOFF_IA2_REST_PATTERNS_2026-11-29.md): rest patterns.

  A. Nick's rest entries: the grammar (phone and desk, both shapes, removal,
     every refusal, a review date given and defaulted), storage and history;
     the precedence (step 6: the report beats it both ways, Yahoo's chain
     beats it, an override's week has none, OFS plus an entry raises); b2b
     misses every second night and no other; "1 in N" misses about 1/N, keyed
     and reproducible; the rate rule ("net" / "keep"); the review issue opens
     on the review date and closes on a new date or a removal.
  B. the data's flags: the counts, 3 of 4 second nights flags, 1 of 4 doesn't,
     an entry closes it.
  C. the NBA report's wrapped reasons join their player's line.
  one function: the line, the season pass's default path and the hub's grid
     read the same nights; Kyrie's case on his real schedule; draw-for-draw:
     no rest entries prices exactly as before.
"""
from __future__ import annotations

import json
import sys
from datetime import date, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace
from zoneinfo import ZoneInfo

import numpy as np
import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))
sys.path.insert(0, str(ROOT / "tests"))

import overrides as ov                                            # noqa: E402
import returns_issue as ri                                        # noqa: E402
from modules import absence                                       # noqa: E402
from modules import hub_state as hs                               # noqa: E402
from modules import nba_injury_report as nr                       # noqa: E402
from modules import nightly                                       # noqa: E402
from modules import override_history as oh                        # noqa: E402
from modules import phone_entries as pe                           # noqa: E402
from modules import rest_patterns as rp                           # noqa: E402
from modules import simulator_betting as sb                       # noqa: E402
from modules import tag_records                                   # noqa: E402
from modules.data_loader import _LEAGUE_CONFIG                    # noqa: E402
from modules.fetch_injury_statuses import Tags                    # noqa: E402
from modules.projections import TeamProjections                   # noqa: E402
from test_absence import MON, _betting_data, _proj                # noqa: E402

LA = ZoneInfo("America/Los_Angeles")
N = 20000
B2B = {"kind": "b2b"}
# BOS: Mon, Tue (a back-to-back), Thu, Fri (another), Sun
DAYS = [MON, MON + timedelta(days=1), MON + timedelta(days=3), MON + timedelta(days=4), MON + timedelta(days=6)]
SECOND = {DAYS[1], DAYS[3]}
ENTRY = (None,) * 4 + (None, None, None, True)
NO_BASELINE_WEEK = (None,) * 4 + (None, None, None, False)        # an override governs the week


def _blocks(tag=None, decided=None, n=N, seed=7, days=DAYS, player="A"):
    data = _betting_data({"BOS": days})
    teams = {"Nick": TeamProjections("Nick", {player: _proj(player, "BOS")})}
    statuses = {player: tag} if tag else {}
    return sb.tag_blocks(data, teams, statuses, sb.KeyedDraws(seed, n), MON, decided=decided).get(player)


def _avail(block, base=None, n=N, days=DAYS, entry=ENTRY):
    return np.stack([sb.entry_available(n, entry, d, None, block, base) for d in days], axis=1)


class _NeverOut:
    season_out = False

    def missed(self, d):
        return np.zeros(N, dtype=bool)


class _AlwaysOut:
    season_out = False

    def missed(self, d):
        return np.ones(N, dtype=bool)


# =============================================================================
# A. the grammar, storage and history
# =============================================================================

@pytest.mark.parametrize("title,form", [
    ("Rest: Kyrie Irving b2b", "rest"),
    ("Rest: Kyrie Irving 1 in 4", "rest"),
    ("Rest: Kyrie Irving b2b review 12/31", "rest"),
    ("Rest: Kyrie Irving 1 in 3 review 01/05", "rest"),
    ("Rest remove: Kyrie Irving", "rest-remove"),
])
def test_the_rest_forms_parse_and_round_trip(title, form):
    p = pe.parse_title(title, ["Nick"])
    assert p["form"] == form and pe.format_title(p) == title
    assert "Rest: <player> b2b  (optional: review MM/DD)" in pe.forms_text()


def test_the_rest_forms_read_any_case_and_their_shapes():
    p = pe.parse_title("REST: kyrie irving B2B Review 1/5", ["Nick"])
    assert p["spec"] == B2B and p["md"] == (1, 5) and p["name"] == "kyrie irving"
    assert pe.parse_title("Rest: Kyrie Irving 1 in 4", ["Nick"])["spec"] == {"kind": "one_in", "n": 4}


@pytest.mark.parametrize("title,why", [
    ("Rest: Kyrie Irving 1 in 1", "N is 2 or more"),
    ("Rest: Kyrie Irving", "starts like a rest entry"),
    ("Rest: Kyrie Irving b2b sometimes", "starts like a rest entry"),
    ("Rest Kyrie Irving b2b", "starts like a rest entry"),
])
def test_a_malformed_rest_title_refuses(title, why):
    with pytest.raises(pe.TitleRefused, match=why):
        pe.parse_title(title, ["Nick"])


NOW = datetime(2026, 11, 11, 14, 14, tzinfo=LA)


def _project_with_tag(tmp_path, tag="HEALTHY"):
    from test_phone_entries import _project
    base = _project(tmp_path, entries=[])
    tag_records.append(base, Tags({"Coby White": tag}, {"Jayson Tatum": "HEALTHY"}), run_id="r1",
                       mode="nightly", week=4, now=datetime(2026, 11, 11, 0, 5, tzinfo=LA))
    return base


def _blob(base):
    return json.loads((base / "config" / "INJURY_OVERRIDES.json").read_text())


def test_a_rest_entry_is_stored_with_its_review_date_and_history(tmp_path):
    base = _project_with_tag(tmp_path)
    ch = ov.rest_change(base, "Coby White", B2B, now=NOW, by="issue #31", issue=31)
    ov.apply(base, ch)
    blob = _blob(base)
    days = absence.rest_config()["review_after_days"]
    assert blob["rest"] == [{"player_name": "Coby White", "nba_team": "AAA", "kind": "b2b",
                             "review_on": (NOW.date() + timedelta(days=days)).isoformat(),
                             "set_at": "2026-11-11T14:14:00-08:00", "set_by": "issue #31"}]
    assert blob["players"] == []
    row = oh.read(base)[-1]
    assert row["action"] == "rest" and row["issue"] == 31 and row["before"] is None
    rebuilt, _ = oh.as_of(blob, oh.read(base), datetime(2026, 11, 10, tzinfo=LA))
    assert rebuilt["players"] == []                       # as_of passes over the rest list
    assert pe.cause_of("rest", "Coby White", ch["after"]) == \
        "commissioner's call: Coby White rests on back-to-backs"
    # a second entry replaces the first and says so; a review date given is kept
    ch2 = ov.rest_change(base, "Coby White", {"kind": "one_in", "n": 4}, review_on=date(2026, 12, 31),
                         now=NOW, by="desk")
    assert any(s.startswith("REPLACES his rest entry (rests on back-to-backs") for s in ch2["shown"])
    ov.apply(base, ch2)
    assert [(e["kind"], e.get("n"), e["review_on"]) for e in _blob(base)["rest"]] == [("one_in", 4, "2026-12-31")]
    assert oh.read(base)[-1]["before"]["kind"] == "b2b"
    # removal
    ch3 = ov.remove_rest_change(base, "Coby White", now=NOW, by="issue #32", issue=32)
    ov.apply(base, ch3)
    assert _blob(base)["rest"] == [] and oh.read(base)[-1]["action"] == "rest-remove"
    assert pe.cause_of("rest-remove", "Coby White", None) == "rest entry removed: Coby White"
    with pytest.raises(ov.ie.EntryRefused, match="has no rest entry"):
        ov.remove_rest_change(base, "Coby White", now=NOW, by="desk")


@pytest.mark.parametrize("tag,name,spec,review,why", [
    ("OFS", "Coby White", B2B, None, "out for season"),
    ("HEALTHY", "Nobody Atall", B2B, None, "Nobody Atall"),
    ("HEALTHY", "Coby White", B2B, date(2026, 11, 11), "not after today"),
    ("HEALTHY", "Coby White", B2B, date(2027, 6, 1), "outside the 2026-27 fantasy season"),
    ("HEALTHY", "Coby White", {"kind": "one_in", "n": 1}, None, "N a whole number >= 2"),
    ("HEALTHY", "Coby White", {"kind": "sometimes"}, None, "is not one of"),
])
def test_a_rest_entry_refuses_rather_than_guesses(tmp_path, tag, name, spec, review, why):
    base = _project_with_tag(tmp_path, tag)
    with pytest.raises(ov.ie.EntryRefused, match=why):
        ov.rest_change(base, name, spec, review_on=review, now=NOW, by="desk")


def test_a_player_with_no_tag_record_entry_can_still_get_one(tmp_path):
    base = _project_with_tag(tmp_path)
    ch = ov.rest_change(base, "Derrick White", B2B, now=NOW, by="desk")   # not in the tag record
    assert ch["after"]["player_name"] == "Derrick White"


def test_a_phone_rest_entry_applies_through_the_same_workflow(tmp_path):
    import apply_entry as ae
    base = _project_with_tag(tmp_path)
    out = ae.apply_one(base, "Rest: Coby White b2b review 11/30", 41, NOW, NOW)
    assert out["verdict"] == "applied" and out["cause"] == "commissioner's call: Coby White rests on back-to-backs"
    assert "**Applied:** rest Coby White" in out["comment"]
    assert _blob(base)["rest"][0]["review_on"] == "2026-11-30"
    out2 = ae.apply_one(base, "Rest remove: Coby White", 42, NOW, NOW)
    assert out2["verdict"] == "applied" and _blob(base)["rest"] == []
    refused = ae.apply_one(base, "Rest: Coby White 1 in 1", 43, NOW, NOW)
    assert refused["verdict"] == "refused"


def test_the_desk_forms(tmp_path, monkeypatch):
    base = _project_with_tag(tmp_path)
    monkeypatch.setattr(ov, "league_now", lambda: NOW)
    assert ov.main(["--base-path", str(base), "rest", "Coby White", "--b2b", "--one-in", "3", "--yes"]) == 2
    assert ov.main(["--base-path", str(base), "rest", "Coby White", "--one-in", "3",
                    "--review", "2026-12-20", "--yes"]) == 0
    assert _blob(base)["rest"][0]["n"] == 3
    assert ov.main(["--base-path", str(base), "remove-rest", "Coby White", "--yes"]) == 0
    assert _blob(base)["rest"] == []


def test_the_history_checks_the_rest_rows():
    good = oh.make_row(at=NOW, action="rest", player="A", before=None, after={"kind": "b2b"},
                       last_updated_before=None, last_updated_after=None, by="desk")
    oh.check_row(good, "t")
    with pytest.raises(oh.OverrideHistoryError):
        oh.check_row(dict(good, action="rest-remove"), "t")       # a removal has a before


# =============================================================================
# A. the engine: b2b, 1 in N, precedence, the rate rule
# =============================================================================

def test_a_back_to_backs_second_night_is_the_one_definition():
    assert absence.b2b_second_nights(DAYS) == frozenset(SECOND)
    assert absence.b2b_second_nights([MON, MON + timedelta(days=2)]) == frozenset()
    for f in ("modules/simulator_betting.py", "modules/hub_state.py", "modules/rest_patterns.py"):
        src = (ROOT / f).read_text(encoding="utf-8")
        assert "b2b_second_nights" in src or f == "modules/simulator_betting.py", f
    sb_src = (ROOT / "modules" / "simulator_betting.py").read_text(encoding="utf-8")
    assert sb_src.count("absence.plan_games(") == 1          # the rest nights come through the one function


def test_b2b_misses_every_second_night_and_no_other():
    blk = _blocks(decided={"rest": {"A": B2B}})
    av = _avail(blk, _NeverOut())
    for j, d in enumerate(DAYS):
        assert (not av[:, j].any()) if d in SECOND else av[:, j].all(), d
    assert "Commissioner's call: rests on back-to-backs" in blk.basis


def test_one_in_n_misses_about_one_in_n_keyed_and_reproducible():
    spec = {"kind": "one_in", "n": 4}
    a = _avail(_blocks(decided={"rest": {"A": spec}}), _NeverOut())
    assert (1 - a.mean()) == pytest.approx(0.25, abs=0.01)
    b = _avail(_blocks(decided={"rest": {"A": spec}}), _NeverOut())
    assert (a == b).all()                                     # keyed: the same draws again
    c = _avail(_blocks(decided={"rest": {"B": spec}}, player="B"), _NeverOut())
    assert (a != c).any()                                     # another player, other draws
    # the draws are ("rest", player, date): the same night in a later week's call reads the same
    d = sb.KeyedDraws(7, N).uniforms("rest", "A", DAYS[2]) < 0.25
    assert (~a[:, 2] == d).all()


def test_the_report_beats_a_rest_entry_both_ways():
    dec = {"rest": {"A": B2B}, "nba_report": {"A": {DAYS[1].isoformat(): "plays", DAYS[2].isoformat(): "O"}}}
    av = _avail(_blocks(decided=dec), _NeverOut())
    assert av[:, 1].all()                                     # available on a b2b night: plays
    assert not av[:, 2].any()                                 # Out on a non-b2b night: out
    assert not av[:, 3].any()                                 # the next second night: the entry


def test_yahoos_chain_on_a_b2b_night_is_the_chains_step_not_a_certain_miss():
    plain = _avail(_blocks("Q"), _NeverOut())
    rested = _avail(_blocks("Q", {"rest": {"A": B2B}}), _NeverOut())
    # the chain's games are its first three (Mon, Tue, Thu): Tue is a b2b night the chain decides
    assert (plain[:, :3] == rested[:, :3]).all()
    assert plain[:, 1].mean() > 0.5                           # mostly plays: the chain's step
    assert not rested[:, 3].any() and rested[:, 4].all()      # Fri: the entry; Sun: played


def test_an_overrides_week_has_no_rest_and_ofs_plus_an_entry_raises():
    blk = _blocks(decided={"rest": {"A": B2B}})
    assert _avail(blk, _AlwaysOut(), entry=NO_BASELINE_WEEK).all()   # neither the entry nor the rate
    with pytest.raises(absence.RestEntryConflict):
        _blocks("OFS", {"rest": {"A": B2B}})


def test_a_plays_entry_turns_the_tag_off_and_the_rest_entry_still_applies():
    av = _avail(_blocks("O", {"plays": {"A": DAYS[0].isoformat()}, "rest": {"A": B2B}}), _NeverOut())
    assert av[:, 0].all() and not av[:, 1].any() and av[:, 2].all() and not av[:, 3].any()


def test_the_rate_rule_net_and_keep():
    params = absence.baseline_params()
    dates = [MON + timedelta(days=k) for k in range(0, 80)]   # every day: 79 second nights
    kw = dict(start=MON, tagged=False)
    plain = absence.BaselineBlocks(1, "s", "A", dates, MON, 0.25, 100, params, **kw)
    spec = absence.rest_absence(B2B, dates, MON, plain.remaining)
    assert spec == (79, 79.0)
    net = absence.BaselineBlocks(1, "s", "A", dates, MON, 0.25, 100, params, rest=(10, 10.0), **kw)
    assert net.rate == pytest.approx((0.25 * plain.remaining - 10) / (plain.remaining - 10))
    assert plain.rate == absence.baseline_rate(0.25, plain.remaining)
    r = plain.remaining
    one = absence.rest_absence({"kind": "one_in", "n": 4}, dates, MON, r)
    q = absence.baseline_rate(0.25, r, one)
    assert 0.25 + 0.75 * q == pytest.approx(0.25)             # P(miss) per game stays the projection's
    # the config rule is required
    with pytest.raises(KeyError, match="absence_rest_entry"):
        absence.rest_config({})
    bad = {"absence_rest_entry": dict(_LEAGUE_CONFIG["absence_rest_entry"], baseline="maybe")}
    with pytest.raises(ValueError, match="baseline"):
        absence.rest_config(bad)


def test_keep_leaves_the_rate_and_net_lowers_it_through_baseline_blocks(monkeypatch):
    data = _betting_data({"BOS": DAYS})
    teams = {"Nick": TeamProjections("Nick", {"A": _proj("A", "BOS", gp=60.0)})}
    dec = {"rest": {"A": B2B}}
    monkeypatch.setitem(_LEAGUE_CONFIG["absence_rest_entry"], "baseline", "keep")
    keep = sb.baseline_blocks(data, teams, sb.KeyedDraws(1, 50), MON, decided=dec)["A"]
    none = sb.baseline_blocks(data, teams, sb.KeyedDraws(1, 50), MON)["A"]
    monkeypatch.setitem(_LEAGUE_CONFIG["absence_rest_entry"], "baseline", "net")
    net = sb.baseline_blocks(data, teams, sb.KeyedDraws(1, 50), MON, decided=dec)["A"]
    assert keep.rate == none.rate and net.rate < none.rate
    assert net.rate == pytest.approx(absence.baseline_rate(none.miss_rate, none.remaining, (2, 2.0)))


# =============================================================================
# one function: the line, the pass's default path, the hub
# =============================================================================

def _week():
    return {"week": 1, "start_date": MON.isoformat(), "end_date": (MON + timedelta(days=6)).isoformat()}


def test_the_line_and_the_pass_default_path_agree():
    data = _betting_data({"BOS": DAYS})
    teams = {"Nick": TeamProjections("Nick", {"A": _proj("A", "BOS")})}
    dec = {"rest": {"A": B2B}}
    a = sb.simulate_week_matrix(data, teams, _week(), Tags({}, {}, decided=dec), sb.KeyedDraws(3, 4000), MON,
                                managers=["Nick"])
    b = sb.simulate_week_matrix(data, teams, _week(), {}, sb.KeyedDraws(3, 4000), MON, managers=["Nick"],
                                decided=dec)
    assert (a["Nick"]["score"] == b["Nick"]["score"]).all()
    assert a["Nick"]["games"].max() <= 3                      # two of five nights are rests


def _hub(tag, decided, overrides=None, today=MON):
    info = {"A": {"nba_team": "BOS"}}
    weeks = {1: (MON, MON + timedelta(days=6))}
    return hs.Availability({"Nick": ["A"]}, {}, {"A": tag} if tag else {}, overrides or {"players": []}, 1,
                           info, {"BOS": DAYS}, weeks, today, decided=decided)


def test_the_hub_grid_reads_the_same_nights():
    av = _hub(None, {"rest": {"A": B2B}})
    assert [av.grid_status("A", d) for d in DAYS] == ["plays", "rest", "plays", "rest", "plays"]
    assert [av.plays("A", d) for d in DAYS] == [True, False, True, False, True]
    eng = _avail(_blocks(decided={"rest": {"A": B2B}}), _NeverOut())
    assert [bool(eng[:, j].all()) for j in range(len(DAYS))] == [av.plays("A", d) for d in DAYS]
    # the report beats it, the chain's games are the chain's, an out entry is out
    rep = _hub(None, {"rest": {"A": B2B}, "nba_report": {"A": {DAYS[1].isoformat(): "plays"}}})
    assert rep.grid_status("A", DAYS[1]) == "plays"
    q = _hub("Q", {"rest": {"A": B2B}})
    assert q.grid_status("A", DAYS[1]) == "plays" and q.grid_status("A", DAYS[3]) == "rest"
    one = _hub(None, {"rest": {"A": {"kind": "one_in", "n": 4}}})
    assert [one.grid_status("A", d) for d in DAYS] == ["plays"] * 5   # no single night is a rest


def test_the_hub_shows_the_commissioners_call_with_its_review_date():
    ovr = {"players": [], "rest": [{"player_name": "A", "kind": "b2b", "review_on": "2026-12-20"}]}
    av = _hub(None, {"rest": {"A": B2B}}, ovr)
    assert [c["text"] for c in av.decided_chips("A")] == \
        ["Commissioner's call: rests on back-to-backs (review 12-20)"]
    av4 = _hub(None, {"rest": {"A": {"kind": "one_in", "n": 4}}})
    assert [c["text"] for c in av4.decided_chips("A")] == ["Commissioner's call: sits about 1 in 4"]


def test_the_schedule_grid_marks_a_rest():
    src = (ROOT / "modules" / "hub_v2" / "page_sched.py").read_text(encoding="utf-8")
    assert '"rest": \'<span class="v2-sx">REST</span>\'' in src
    assert "av.rests(n, d)" in (ROOT / "modules" / "hub_v2" / "schedule.py").read_text(encoding="utf-8")


# =============================================================================
# the record, the closing line, draw-for-draw
# =============================================================================

def test_rest_entries_ride_on_the_tags_and_are_checked():
    t = Tags({"A": "P"}, {}, decided={"rest": {"A": {"kind": "one_in", "n": 3}}})
    assert Tags.from_json(t.to_json()).decided == {"rest": {"A": {"kind": "one_in", "n": 3}}}
    with pytest.raises(ValueError):
        Tags({}, {}, decided={"rest": {"A": {"kind": "one_in", "n": 1}}})
    assert Tags({}, {}, decided={"rest": {}}).decided == {}


def test_the_closing_line_keeps_a_rostered_players_rest_entry_only():
    from modules import closing_line as cl
    t = Tags({"A": "P", "B": "P"}, {}, decided={"rest": {"A": B2B, "B": B2B}})
    out, left, _ = cl.align_to_close(t, ["A"])
    assert left == ["B"] and out.decided == {"rest": {"A": B2B}}


def test_draw_for_draw_no_rest_entries_prices_exactly_as_before():
    for tag in ("O", "Q", "D", None):
        a, b = _blocks(tag), _blocks(tag, {"rest": {"Z": B2B}})   # an entry for someone else
        if a is None:
            assert b is None
            continue
        assert (a.k == b.k).all() and b.rest == frozenset() and b.rest_draw == ()
    data = _betting_data({"BOS": DAYS})
    teams = {"Nick": TeamProjections("Nick", {"A": _proj("A", "BOS")})}
    x = sb.simulate_week_matrix(data, teams, _week(), {"A": "Q"}, sb.KeyedDraws(5, 3000), MON, managers=["Nick"])
    y = sb.simulate_week_matrix(data, teams, _week(), {"A": "Q"}, sb.KeyedDraws(5, 3000), MON, managers=["Nick"],
                                decided={"rest": {"Nobody": B2B}})
    assert (x["Nick"]["score"] == y["Nick"]["score"]).all()
    # a plan with no rest entry is the plan exactly as before
    p = absence.plan_games("Q", DAYS[:3], (), MON)
    assert p.rest == frozenset() and p.rest_p == 0.0


# =============================================================================
# the review: the nightly's judgement and the issue flow
# =============================================================================

def _nightly_with_rest(tmp_path, monkeypatch, review_on, tag="P", now=datetime(2026, 11, 20, 0, 5, tzinfo=LA)):
    from test_phone_entries import _project
    base = _project(tmp_path, entries=[])
    blob = _blob(base)
    blob["rest"] = [{"player_name": "Coby White", "nba_team": "AAA", "kind": "b2b", "review_on": review_on,
                     "set_at": "2026-11-11T14:14:00-08:00", "set_by": "issue #9"}]
    (base / "config" / "INJURY_OVERRIDES.json").write_text(json.dumps(blob))
    import pandas as pd
    from modules import data_loader
    monkeypatch.setattr(data_loader, "load_all_data", lambda *a, **k: SimpleNamespace(
        get_current_rosters=lambda: {"Nick": ["Coby White"]},
        playerlist=pd.DataFrame({"player_name": ["Coby White"], "player_nba_team": ["AAA"]})))
    run = nightly.Run(base, "nightly", now=now)
    run.ctx["tags"] = Tags({"Coby White": tag}, {})
    return base, run


def test_the_review_issue_opens_on_the_review_date_and_the_entry_keeps_applying(tmp_path, monkeypatch):
    base, run = _nightly_with_rest(tmp_path, monkeypatch, "2026-11-20")
    rest = run._rest_entries(run.ctx["tags"])
    assert rest["live"] == {"Coby White": B2B}                 # due, and still applying
    assert rest["due"] == [{"player": "Coby White", "review_on": "2026-11-20",
                            "text": "rests on back-to-backs", "form": "b2b"}]
    run.ctx["nba_report"] = {"rest": rest}
    run.step_returns()
    block = run.ctx["returns"]
    title = "Rest entry for Coby White is due for review (11-20): keep, change or remove"
    assert ri.titles(block) == [title]
    body = ri.body(block, title)
    assert "`Rest: Coby White b2b review MM/DD`" in body and "`Rest remove: Coby White`" in body
    assert "Removed tonight" not in body


def test_a_new_review_date_or_a_removal_closes_it(tmp_path, monkeypatch):
    base, run = _nightly_with_rest(tmp_path, monkeypatch, "2026-11-21")   # the day before: not due
    rest = run._rest_entries(run.ctx["tags"])
    assert rest["due"] == [] and rest["live"] == {"Coby White": B2B}
    run.ctx["nba_report"] = {"rest": rest}
    run.step_returns()
    assert ri.titles(run.ctx["returns"]) == []                  # not listed: the workflow closes it
    base2, run2 = _nightly_with_rest(tmp_path / "b", monkeypatch, "2026-11-20")
    blob = _blob(base2)
    blob["rest"] = []
    (base2 / "config" / "INJURY_OVERRIDES.json").write_text(json.dumps(blob))
    assert run2._rest_entries(run2.ctx["tags"]) == {"live": {}, "due": [], "ofs": [], "inert": [], "lines": []}


def test_an_ofs_player_s_entry_is_kept_out_of_the_run_and_asked_about(tmp_path, monkeypatch):
    base, run = _nightly_with_rest(tmp_path, monkeypatch, "2026-12-20", tag="OFS")
    rest = run._rest_entries(run.ctx["tags"])
    assert rest["live"] == {} and rest["ofs"] == [{"player": "Coby White", "text": "rests on back-to-backs"}]
    run.ctx["nba_report"] = {"rest": rest}
    run.step_returns()
    assert ri.titles(run.ctx["returns"]) == ["Rest entry for Coby White: Yahoo tags him out for the season"]


# =============================================================================
# B. the data's flags
# =============================================================================

def _days(played: dict, through: date) -> dict:
    out = {}
    d = MON - timedelta(days=30)
    while d <= through:
        out[d.isoformat()] = [10.0, 1] if played.get(d, False) else [0.0, 0]
        d += timedelta(days=1)
    return out


def _season(sat_second: list):
    """Four back-to-backs; he plays every first night and sits the second nights listed."""
    team, played = [], {}
    for k in range(4):
        first = MON + timedelta(days=4 * k)
        team += [first, first + timedelta(days=1)]
        played[first] = True
        played[first + timedelta(days=1)] = (k not in sat_second)
    return team, played


CFG = {"last_second_nights": 4, "sat_at_least": 2}


def test_three_of_four_second_nights_flags_and_one_of_four_does_not():
    team, played = _season([0, 2, 3])
    c = rp.season_counts(_days(played, team[-1]), team, team[-1])
    assert (c.second_nights, c.after_played, c.sat) == (4, 4, 3) and rp.flagged(c, CFG)
    team, played = _season([1])
    c1 = rp.season_counts(_days(played, team[-1]), team, team[-1])
    assert c1.sat == 1 and not rp.flagged(c1, CFG)


def test_a_second_night_after_a_missed_first_night_is_not_rest_shaped():
    team, played = _season([0, 1, 2, 3])
    played[team[0]] = False                                   # out both nights of the first one
    c = rp.season_counts(_days(played, team[-1]), team, team[-1])
    assert (c.second_nights, c.after_played, c.sat) == (4, 3, 3)


def test_one_game_misses_outside_back_to_backs_are_counted_not_flagged():
    team = [MON, MON + timedelta(days=2), MON + timedelta(days=4)]
    played = {team[0]: True, team[1]: False, team[2]: True}
    c = rp.season_counts(_days(played, team[-1]), team, team[-1])
    assert c.one_game_misses == 1 and c.after_played == 0 and not rp.flagged(c, CFG)


def _scan_world(rest_entries=()):
    import pandas as pd
    team, played = _season([0, 2, 3])
    data = SimpleNamespace(playerlist=pd.DataFrame({"player_name": ["A"], "player_nba_team": ["BOS"]}),
                           get_current_rosters=lambda: {"Nick": ["A"]}, historical_playerlog=[],
                           __dict__={})
    data = _betting_data({"BOS": team})
    data.playerlist = pd.DataFrame({"player_name": ["A"], "player_nba_team": ["BOS"]})
    data.historical_playerlog = []
    import modules.data_loader as dl
    actuals = {"roster_names": {"A": 1}, "players": {"1": {"name": "A", "days": _days(played, team[-1])}}}
    return data, actuals, team, rest_entries


def test_the_scan_flags_with_the_exact_entry_and_an_entry_closes_it(monkeypatch):
    data, actuals, team, _ = _scan_world()
    monkeypatch.setattr(type(data), "get_current_rosters", lambda self: {"Nick": ["A"]}, raising=False)
    res = rp.scan(data, actuals, team[-1], [], CFG)
    (f,) = res["flags"]
    assert f["title"] == "A keeps sitting back-to-back second nights: a rest entry?"
    assert f["body"].startswith("A sat 3 of 4 back-to-back second nights this season")
    assert "`Rest: A b2b`" in f["body"]
    assert rp.scan(data, actuals, team[-1], ["A"], CFG)["flags"] == []   # an entry: no flag (it closes)
    assert res["players"]["A"]["sat"] == 3


def test_the_report_s_reason_is_context_only():
    rows = [{"entries": [{"game_date": "2026-10-27", "player": "A", "status": "Out",
                          "reason": "Injury/Illness - Left Knee Injury Management"}]}]
    assert rp.report_reasons(rows, "A", [date(2026, 10, 27)]) == \
        ["Out, Injury/Illness - Left Knee Injury Management on 10-27"]


def test_the_flag_threshold_is_config_and_checked():
    f = absence.rest_config()["flag"]
    assert f["sat_at_least"] <= f["last_second_nights"]
    bad = {"absence_rest_entry": dict(_LEAGUE_CONFIG["absence_rest_entry"],
                                      flag={"last_second_nights": 2, "sat_at_least": 3})}
    with pytest.raises(ValueError, match="sat_at_least"):
        absence.rest_config(bad)


# =============================================================================
# C. the report's wrapped reasons
# =============================================================================

HDR = [(23, 480, "Game"), (53, 480, "Date"), (119, 480, "Game"), (149, 480, "Time"), (200, 480, "Matchup"),
       (264, 480, "Team"), (425, 480, "Player"), (456, 480, "Name"), (585, 480, "Current"),
       (624, 480, "Status"), (666, 480, "Reason")]


def _row(y, last, first, status, reason=None, team=None):
    out = [(24, y, "11/10/2026"), (120, y, "07:30"), (201, y, "MIL@NYK")] if team else []
    if team:
        out.append((265, y, team))
    out += [(426, y, f"{last},"), (454, y, first), (586, y, status)]
    if reason:
        out.append((667, y, reason))
    return out


def test_a_wrapped_reason_joins_its_players_line():
    frags = (HDR + _row(459, "Herro", "Tyler", "Out", "Injury/Illness - Right Contusion", team="Milwaukee Bucks")
             + [(667, 444, "Injury/Illness - Left Knee Injury")] + _row(437, "Ware", "Kelel", "Out")
             + [(667, 430, "Management")] + _row(415, "Hart", "Josh", "Questionable", "Rest"))
    p = nr.parse_fragments([frags])
    assert [e["reason"] for e in p["entries"]] == ["Injury/Illness - Right Contusion",
                                                   "Injury/Illness - Left Knee Injury Management", "Rest"]
    assert p["wrap_dropped"] == 0


def test_a_part_no_line_takes_or_two_lines_tie_for_is_dropped():
    lone = HDR + _row(459, "Herro", "Tyler", "Out", "Rest", team="Milwaukee Bucks") + [(667, 300, "Stray")]
    p = nr.parse_fragments([lone])
    assert p["entries"][0]["reason"] == "Rest" and p["wrap_dropped"] == 1
    tie = (HDR + _row(459, "Herro", "Tyler", "Out", team="Milwaukee Bucks") + [(667, 448, "Between")]
           + _row(437, "Ware", "Kelel", "Out"))
    q = nr.parse_fragments([tie])
    assert [e["reason"] for e in q["entries"]] == ["", ""] and q["wrap_dropped"] == 1


@pytest.mark.slow
def test_the_stored_real_report_has_no_blank_reasons_now():
    p = nr.parse((ROOT / "tests" / "fixtures" / "nba_injury_report" / "Injury-Report_2026-11-10_05_00PM.pdf")
                 .read_bytes())
    assert len(p["entries"]) == 82 and p["wrap_dropped"] == 0
    assert sum(1 for e in p["entries"] if not e["reason"]) == 0
    beal = next(e for e in p["entries"] if e["player"] == "Bradley Beal")
    assert beal["reason"] == "Injury/Illness - Right Knee Injury Management"


# =============================================================================
# Kyrie Irving, b2b, on his real schedule for weeks 7-9
# =============================================================================

# Dallas's games 11-30 to 12-27 (data/nba_schedule_2026-27.json, read 11-29)
DAL = [date(2026, 11, 30), date(2026, 12, 2), date(2026, 12, 4), date(2026, 12, 5), date(2026, 12, 14),
       date(2026, 12, 16), date(2026, 12, 17), date(2026, 12, 19), date(2026, 12, 22), date(2026, 12, 23),
       date(2026, 12, 26)]


def test_kyrie_b2b_sits_12_05_12_17_and_12_23_and_nothing_else():
    data = _betting_data({"BOS": DAL})
    teams = {"Garrett": TeamProjections("Garrett", {"Kyrie Irving": _proj("Kyrie Irving", "BOS")})}
    blk = sb.tag_blocks(data, teams, {"Kyrie Irving": "P"}, sb.KeyedDraws(11, N), DAL[0],
                        decided={"rest": {"Kyrie Irving": B2B}}).get("Kyrie Irving")
    av = np.stack([sb.entry_available(N, ENTRY, d, None, blk, _NeverOut()) for d in DAL], axis=1)
    sits = [d for j, d in enumerate(DAL) if not av[:, j].any()]
    assert sits == [date(2026, 12, 5), date(2026, 12, 17), date(2026, 12, 23)]
    assert av[:, [j for j, d in enumerate(DAL) if d not in sits]].all()
