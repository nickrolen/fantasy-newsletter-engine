"""S3 (claude/HANDOFF_S3_SMALL_JOBS_2026-11-30.md): small follow-ups.

  3. IA1's verdicts for free agents: the NBA report decides a free agent's
     covered games by the same rule as a rostered player's (assess's
     fa_report -> Tags.free_agent_decided), recorded only -- never in a line's
     cache key or the closing line's decided; the hub's Market counts them
     (Availability.for_free_agents); the advice screen (marginal_value) decides
     anyone with a verdict or a plays entry through absence.plan_games, and
     with none draws exactly as before; verify_project_integrity checks the
     plays list's shape.
"""
from __future__ import annotations

import sys
from datetime import date, datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

import numpy as np
import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))
sys.path.insert(0, str(ROOT / "tests"))

from modules import absence                                       # noqa: E402
from modules import hub_state as hs                               # noqa: E402
from modules import marginal_value as mv                          # noqa: E402
from modules import nba_injury_report as nr                       # noqa: E402
from modules import week_state as ws                              # noqa: E402
from modules.fetch_injury_statuses import Tags, free_agent_decided_checked   # noqa: E402
from modules.projections import PlayerProjection                  # noqa: E402

LA = ZoneInfo("America/Los_Angeles")
CFG = nr.config()

# =============================================================================
# 3. IA1's verdicts for free agents
# =============================================================================

TODAY = date(2026, 11, 17)
TOMORROW = date(2026, 11, 18)
KNOWN = {"Zion Williamson": "NOP", "Coby White": "CHA", "Herb Jones": "NOP", "Jose Alvarado": "NOP",
         "Miles Bridges": "CHA", "Nikola Jovi\u0107": "MIA", "Yves Missi": "NOP"}
ROSTERS = {"Nick": ["Zion Williamson", "Coby White", "Herb Jones"]}
FREE = {"Jose Alvarado": "HEALTHY", "Miles Bridges": "Q", "Nikola Jovic": "HEALTHY", "Yves Missi": "O"}
TEAM_DATES = {"NOP": [TODAY, TOMORROW], "CHA": [TODAY], "MIA": [TOMORROW]}


def _e(player, status, day=TODAY, team="New Orleans Pelicans"):
    first, last = player.split(" ", 1)
    return {"game_date": day.isoformat(), "game_time": "08:00 (ET)", "matchup": "NOP@MIA", "team": team,
            "name": f"{last}, {first}", "player": player, "status": status, "reason": ""}


def _assess(entries, not_submitted=(), free=FREE, out_on=None):
    rep = {"filed_at": "2026-11-17T13:00-05:00", "entries": list(entries), "not_submitted": list(not_submitted)}
    tags = Tags({"Herb Jones": "Q"}, dict(free) if free is not None else None)
    return nr.assess(rep, tags, ROSTERS, lambda n: False, TODAY, KNOWN,
                     now=datetime(2026, 11, 17, 15, 30, tzinfo=LA), cfg=CFG, team_dates=TEAM_DATES,
                     override_out_on_date=out_on)


ENTRIES = [_e("Zion Williamson", "Available"), _e("Herb Jones", "Questionable"),
           _e("Yves Missi", "Out"), _e("Jose Alvarado", "Doubtful", day=TOMORROW),
           _e("Miles Bridges", "Probable", team="Charlotte Hornets")]


def test_free_agents_get_the_same_verdicts_by_the_same_rule():
    a = _assess(ENTRIES, not_submitted=[{"game_date": TOMORROW.isoformat(), "matchup": "MIA@X",
                                          "team": "Miami Heat"}])
    t, m = TODAY.isoformat(), TOMORROW.isoformat()
    fa = a["fa_report"]
    assert fa["Yves Missi"] == {t: "O", m: "plays"}                # Out tonight; not listed tomorrow
    assert fa["Jose Alvarado"] == {t: "plays", m: "D"}             # not listed tonight; Doubtful tomorrow
    assert fa["Miles Bridges"] == {t: "plays"}                     # Probable plays
    assert "Nikola Jovic" not in fa                                # MIA did not submit for its only game
    assert not set(fa) & set(ROSTERS["Nick"])                      # rostered players never in it
    assert not any(c["player"] in fa for c in a["conflicts"]) and not any(
        d["player"] in fa for d in a["decisions"])


def test_the_rostered_verdicts_are_unchanged_by_the_free_agents():
    with_fa, without = _assess(ENTRIES), _assess(ENTRIES, free=None)
    assert with_fa["report"] == without["report"] and with_fa["decisions"] == without["decisions"]
    assert with_fa["conflicts"] == without["conflicts"] and without["fa_report"] == {}


def test_an_injury_entry_wins_for_a_free_agent_and_asks_nothing():
    a = _assess(ENTRIES, out_on=lambda n, d: n == "Jose Alvarado" and d == TODAY)
    assert a["fa_report"]["Jose Alvarado"] == {TOMORROW.isoformat(): "D"}
    assert not a["conflicts"]


def test_a_lookalike_name_leaves_a_free_agents_game_undecided():
    # "Jose Alvaredo" (NOP) is no known player: it could be Jose Alvarado, so his game tonight is undecided
    a = _assess([_e("Jose Alvaredo", "Out")] + ENTRIES[:2])
    assert TODAY.isoformat() not in a["fa_report"].get("Jose Alvarado", {})


def test_the_record_keeps_them_apart_from_decided():
    dec = {"nba_report": {"Herb Jones": {"2026-11-17": "Q"}}}
    fad = {"nba_report": {"Yves Missi": {"2026-11-17": "O"}}}
    t = Tags({"Herb Jones": "Q"}, {"Yves Missi": "O"}, decided=dec, free_agent_decided=fad)
    j = t.to_json()
    assert j["free_agent_decided"] == fad and j["decided"] == dec
    back = Tags.from_json(j)
    assert back.free_agent_decided == fad and back.decided == dec
    assert "free_agent_decided" not in Tags({"A": "Q"}, {}).to_json()          # absent when empty
    assert Tags.from_json({"rostered": {}, "free_agents": {}}).free_agent_decided == {}   # older records
    # the line's cache key reads `decided` only: the free agents' verdicts never move it
    assert t.decided == dec and "Yves Missi" not in str(t.decided)


@pytest.mark.parametrize("bad", [{"plays": {"X": "2026-11-17"}}, {"rest": {}}, {"nba_report": {"X": {"bad": "O"}}},
                                 {"nba_report": {"X": {"2026-11-17": "Out"}}}])
def test_the_free_agents_part_refuses_anything_but_verdicts(bad):
    with pytest.raises(Exception):
        free_agent_decided_checked(bad)


MON = date(2026, 10, 26)
MWF = [MON, MON + timedelta(days=2), MON + timedelta(days=4)]


def _fa_av(tag, decided):
    info = {"A": {"nba_team": "BOS"}, "F": {"nba_team": "BOS"}}
    weeks = {1: (MON, MON + timedelta(days=6))}
    av = hs.Availability({"Nick": ["A"]}, {}, {"A": "HEALTHY"}, {"players": []}, 1, info,
                         {"BOS": MWF}, weeks, MON)
    return av.for_free_agents(["F"], {"F": tag}, decided=decided)


@pytest.mark.parametrize("tag,verdict,before,after", [
    ("HEALTHY", "O", 3, 2),         # the report's Out costs him that game
    ("HEALTHY", "D", 3, 2),         # D is out (the hub's one D rule)
    ("HEALTHY", "Q", 3, 3),         # Q counts as playing (the range's high end)
    ("D", "plays", 2, 3),           # Yahoo's D next game, the report has him playing
    ("O", "plays", 0, 3),           # O's three games; he plays game 1 and is healthy after (the chain's rule)
])
def test_markets_count_reads_a_free_agents_verdict(tag, verdict, before, after):
    rec = [{"player_name": "F", "projectedFPPG": 20.0}]
    with_v = hs.rank_free_agents(rec, _fa_av(tag, {"nba_report": {"F": {MWF[0].isoformat(): verdict}}}), MWF)[0]
    without = hs.rank_free_agents(rec, _fa_av(tag, None), MWF)[0]
    assert (int(without["g1"]), int(with_v["g1"])) == (before, after)
    assert float(with_v["pts"]) == 20.0 * after


def test_with_no_verdicts_a_free_agent_reads_as_before():
    a, b = _fa_av("O", None), _fa_av("O", {})
    assert [a.plays("F", d) for d in MWF] == [b.plays("F", d) for d in MWF] == [False, False, False]


def test_the_hub_reads_a_free_agents_verdicts_from_the_record_and_a_dropped_players_from_decided():
    row = {"tags": {"free_agent_decided": {"nba_report": {"Yves Missi": {"2026-11-17": "O"}}},
                    "decided": {"nba_report": {"Herb Jones": {"2026-11-17": "Q"}}}}}
    got = hs.free_agent_decided(row, ["Yves Missi", "Herb Jones", "Nobody"])
    assert got == {"nba_report": {"Yves Missi": {"2026-11-17": "O"}, "Herb Jones": {"2026-11-17": "Q"}}}
    assert hs.free_agent_decided({"tags": {}}, ["Yves Missi"]) == {}               # a record before S3
    with pytest.raises(Exception):
        hs.free_agent_decided({"tags": {"free_agent_decided": {"plays": {"X": "2026-11-17"}}}}, ["X"])


def test_the_hub_callers_pass_the_free_agents_verdicts():
    import inspect
    from modules import gm_context
    from modules.hub_v2 import players as v2players
    for src in (inspect.getsource(hs.market_block) if hasattr(hs, "market_block") else
                open(hs.__file__, encoding="utf-8").read(),
                inspect.getsource(v2players), inspect.getsource(gm_context)):
        for line in [x for x in src.splitlines() if ".for_free_agents(" in x and "def " not in x]:
            i = src.index(line)
            assert "decided=free_agent_decided(" in src[i:i + 300], line


# ---- the advice screen (marginal_value): the same verdicts, through plan_games

def _mv_ctx(status, decided, sims=4000):
    d0 = MON
    weeks = [{"week": 2, "start_date": d0.isoformat(), "end_date": (d0 + timedelta(days=6)).isoformat()}]
    nba = {"games": [{"date": d.isoformat(), "home": "BOS", "away": "MIA"} for d in MWF]}
    projs = {"R": PlayerProjection(player_name="R", nba_team="NYK", positions=["C"], projected_fppg=10.0,
                                   projected_gp=70.0),
             "F": PlayerProjection(player_name="F", nba_team="BOS", positions=["PG"], projected_fppg=30.0,
                                   projected_gp=70.0)}
    return mv.build_context(projs, {"Nick": ["R"]}, nba, weeks, "this_week", 1, injury_statuses={"F": status},
                            extra_players=["F"], sims=sims, seed=11, decided=decided)


@pytest.fixture
def _season(monkeypatch):
    monkeypatch.setattr(mv, "stage_weeks", lambda season, stage: {"regular_season": (1, 3)}.get(stage))


def _avail(ctx):
    p = ctx.players["F"]
    return np.stack([mv._draws(ctx, p, d, 2) for d in MWF], axis=1)


def test_the_screen_with_no_verdicts_draws_exactly_as_before(_season):
    a, b = _avail(_mv_ctx("O", None)), _avail(_mv_ctx("O", {"nba_report": {"Other": {MWF[0].isoformat(): "O"}}}))
    assert (a == b).all() and _mv_ctx("O", {}).decided is None


@pytest.mark.parametrize("tag,verdicts,expect", [
    ("O", {0: "plays"}, [1.0, 1.0, None]),         # plays: he plays; the O chain's other games read played
    ("HEALTHY", {0: "O"}, [0.0, None, None]),      # a reported Out: a certain miss
    ("O", {0: "Q"}, [0.6, None, None]),            # Q replaces game 1's step
])
def test_the_screen_decides_through_plan_games(_season, tag, verdicts, expect):
    ctx = _mv_ctx(tag, {"nba_report": {"F": {MWF[i].isoformat(): v for i, v in verdicts.items()}}})
    got = _avail(ctx).mean(axis=0)
    for g, e in zip(got, expect):
        if e is not None:
            assert abs(g - e) < 0.03, (got, expect)
    if tag == "O" and verdicts == {0: "plays"}:
        assert abs(got[2] - 1.0) < 1e-9


def test_the_screen_and_the_lines_agree_on_a_reported_q(_season):
    """The same plan (plan_games) and the same keyed draw ("absence", player, anchor) as the lines."""
    from modules import simulator_betting as sb
    ctx = _mv_ctx("O", {"nba_report": {"F": {MWF[0].isoformat(): "Q"}}})
    plan = absence.plan_games("O", MWF, (), MON, {MWF[0]: "Q"}, None)
    u = absence.keyed_uniforms(11, "F", MON, 4000)
    k = absence.missed_from_steps(u, plan.runs[0].probs)
    got = mv.tag_missed(ctx, ctx.players["F"])
    for i, d in enumerate(MWF):
        assert (got[d] == (k > i)).all()


def test_the_advice_screen_merges_both_sets_and_the_prices_read_only_decided():
    from modules import advice_v2 as av2
    import inspect
    inp = type("I", (), {})()
    inp.decided = {"nba_report": {"A": {"2026-11-17": "Q"}}, "plays": {"B": "2026-11-18"},
                   "rest": {"C": {"kind": "b2b"}}}
    inp.fa_decided = {"nba_report": {"F": {"2026-11-17": "O"}}}
    got = av2.screen_decided(inp)
    assert got == {"nba_report": {"F": {"2026-11-17": "O"}, "A": {"2026-11-17": "Q"}}, "plays": {"B": "2026-11-18"}}
    # the screen's context gets both; nothing else in advice_v2 reads the free agents' verdicts
    assert "decided=screen_decided(inputs)" in inspect.getsource(av2._mv_ctx)
    # the week engine's inputs: decided, and (IJ2) of the free agents' only their rest nights, one game each
    src = inspect.getsource(av2._scores)
    assert src.count("fa_decided") == 1 and '(inputs.fa_decided or {}).get("rest_out")' in src
    assert inspect.getsource(av2).count("inputs.fa_decided") == 4       # screen_decided's docstring and its read, IJ2's rest nights


# ---- verify_project_integrity: the plays list's shape

def _vpi():
    import verify_project_integrity as vpi
    return vpi


GOOD = {"player_name": "Kyrie Irving", "nba_team": "DAL", "plays_from": "2026-11-30", "tag_at_entry": "O",
        "set_at": "2026-11-29T10:00:00-08:00", "set_by": "issue #31"}


def test_the_plays_list_passes_when_well_formed():
    vpi = _vpi()
    assert vpi._check_plays_entries({}) == [] and vpi._check_plays_entries({"plays": []}) == []
    assert vpi._check_plays_entries({"plays": [GOOD, dict(GOOD, player_name="Ja Morant", nba_team=None)]}) == []


@pytest.mark.parametrize("bad,word", [
    ({"plays": {"Kyrie Irving": GOOD}}, "must be a list"),
    ({"plays": ["Kyrie"]}, "is not an entry"),
    ({"plays": [{k: v for k, v in GOOD.items() if k != "set_by"}]}, "missing set_by"),
    ({"plays": [dict(GOOD, why="x")]}, "unknown key(s) why"),
    ({"plays": [dict(GOOD, plays_from="11/30")]}, "is not YYYY-MM-DD"),
    ({"plays": [dict(GOOD, tag_at_entry="P")]}, "is not Q, D or O"),
    ({"plays": [dict(GOOD, tag_at_entry="OFS")]}, "is not Q, D or O"),
    ({"plays": [dict(GOOD, tag_at_entry="ZZ")]}, "tag_at_entry"),
    ({"plays": [dict(GOOD, set_at="yesterday")]}, "is not an ISO time"),
    ({"plays": [dict(GOOD, set_by="")]}, "set_by must say who"),
    ({"plays": [dict(GOOD, player_name="")]}, "player_name must be a name"),
    ({"plays": [dict(GOOD, nba_team=3)]}, "nba_team must be"),
    ({"plays": [GOOD, dict(GOOD, player_name="Kyrie  Irving".replace("  ", " "))]}, "a second plays entry"),
])
def test_the_plays_list_refusals(bad, word):
    out = _vpi()._check_plays_entries(bad)
    assert out and any(word in x for x in out), out


def test_the_integrity_check_runs_the_plays_check():
    import inspect
    src = inspect.getsource(_vpi()._check_injury_overrides_current)
    assert "_check_plays_entries(blob)" in src


# =============================================================================
# 4. names through PlayerIndex: the ledger's windows and the trade block
# =============================================================================

def test_a_ledger_window_finds_a_player_under_either_spelling():
    from modules.move_ledger import _Team
    t = _Team(["Nikola Jovi\u0107", "N. Alexander-Walker"], ["Paolo Banchero"])
    assert t.has("Nikola Jovic") and t.in_active("Nikola Jovic") == "Nikola Jovi\u0107"
    assert t.in_il("Paolo Banchero") == "Paolo Banchero" and t.in_il("Nikola Jovic") is None
    assert t.take("Nikola Jovic") == "Nikola Jovi\u0107" and t.active == ["N. Alexander-Walker"]
    assert t.take("paolo banchero") == "Paolo Banchero" and t.il == []
    assert not t.has("Nikola Jokic")


def test_the_trade_block_finds_a_listed_player_under_either_spelling():
    from modules import trade_block as tb
    team = {lst: [] for lst in tb.LISTS}
    team[tb.LISTS[0]].append({"player": "Nikola Jovi\u0107", "set": "2026-11-20"})
    assert tb._where(team, "Nikola Jovic") == (tb.LISTS[0], team[tb.LISTS[0]][0])
    assert tb._where(team, "Nikola Jokic") == (None, None)


def test_no_plain_name_comparison_comes_back_in_the_fixed_places():
    """The source pin (S3 item 4): the ledger's window simulation and the trade
    block compare names only through PlayerIndex (_Team, _in, _same)."""
    import inspect
    import re
    from modules import move_ledger as ml, trade_block as tb
    sim = inspect.getsource(ml.simulate)
    bad = re.findall(r"\b\w+(?:\[\"\w+\"\])? (?:not )?in (?:t|giver|teams\[[^\]]+\])\.(?:il|active)\b"
                     r"|\.(?:il|active)\.remove\((?:n|x\[\"player\"\]|sw\[\"player\"\])\)", sim)
    assert not bad, bad
    team_src = inspect.getsource(ml._Team)
    assert " in self.active" not in team_src and " in self.il" not in team_src
    tsrc = inspect.getsource(tb)
    assert not re.findall(r"\[\"player\"\] ?(?:==|!=) ?\w+", tsrc), "a plain name comparison in trade_block"


# =============================================================================
# 5. Yahoo's injury notes in the tag record (IA2 decision 12)
# =============================================================================

from modules import tag_records                                   # noqa: E402
import importlib                                                   # noqa: E402
fis = importlib.import_module("modules.fetch_injury_statuses")     # (the package exports a function of that name)

NOTES = {"Kyrie Irving": {"status_full": "Out", "injury_note": "Knee: out until at least Dec 1"},
         "Yves Missi": {"status_full": "Questionable"}}


def _tags(notes=None):
    return Tags({"Kyrie Irving": "O", "Herb Jones": "HEALTHY"}, {"Yves Missi": "Q", "Jose Alvarado": "HEALTHY"},
                decided={"nba_report": {"Kyrie Irving": {"2026-11-30": "plays"}}}, notes=notes)


def test_the_record_carries_the_notes_only_when_yahoo_gave_some():
    j = _tags(NOTES).to_json()
    assert j["notes"] == NOTES
    assert "notes" not in _tags().to_json() and "notes" not in _tags({"X": {"injury_note": " "}}).to_json()
    back = Tags.from_json(j)
    assert back.notes == NOTES and dict(back) == dict(_tags()) and back.decided == _tags().decided
    assert dict(back.free_agents) == dict(_tags().free_agents)
    assert Tags.from_json({"rostered": {}, "free_agents": {}}).notes == {}         # an older record


@pytest.mark.parametrize("bad", [["x"], {"A": "Out"}, {"A": {"note": "x"}}, {"A": {"injury_note": 3}}])
def test_malformed_notes_raise(bad):
    with pytest.raises(ValueError):
        fis.notes_checked(bad)


def test_yahoo_note_keeps_yahoos_words_and_drops_empties():
    assert fis.yahoo_note({"status": "O", "status_full": "Out", "injury_note": "Knee"}) == \
        {"status_full": "Out", "injury_note": "Knee"}
    assert fis.yahoo_note({"status": "Q", "status_full": "", "injury_note": None}) == {}
    assert fis.yahoo_note({"status": "Q"}) == {}


def test_the_free_agents_fetch_fills_their_notes_under_playerlists_spelling():
    class LG:
        def free_agents(self, kind):
            return [{"name": "Nikola Jovi\u0107", "status": "Q", "status_full": "Questionable",
                     "injury_note": "Hamstring"}, {"name": "Jose Alvarado", "status": ""}]
    notes = {}
    tags = fis.fetch_free_agent_tags(LG(), ["Nikola Jovic", "Jose Alvarado"], notes=notes)
    assert dict(tags) == {"Nikola Jovic": "Q", "Jose Alvarado": "HEALTHY"}
    assert notes == {"Nikola Jovic": {"status_full": "Questionable", "injury_note": "Hamstring"}}
    assert dict(fis.fetch_free_agent_tags(LG(), ["Nikola Jovic"])) == {"Nikola Jovic": "Q"}   # notes optional


def test_the_record_round_trip_and_the_reader(tmp_path):
    now = datetime(2026, 11, 30, 0, 5, tzinfo=LA)
    row = tag_records.append(tmp_path, _tags(NOTES), run_id="r1", mode="nightly", week=7, now=now)
    assert tag_records.latest(tmp_path)["tags"]["notes"] == NOTES
    got = tag_records.notes_for(row, ["Kyrie Irving", "Herb Jones", "yves missi"])
    assert got == {"Kyrie Irving": NOTES["Kyrie Irving"], "yves missi": NOTES["Yves Missi"]}
    assert tag_records.notes_for({"tags": {}}, ["Kyrie Irving"]) == {}


def test_the_cache_key_and_the_closing_lines_reading_are_unchanged_by_notes():
    a, b = _tags(NOTES), _tags()
    assert ws.tags_fingerprint(a, {}) == ws.tags_fingerprint(b, {})
    ra, rb = {"tags": a.to_json()}, {"tags": b.to_json()}
    ta, tb = tag_records.as_tags(ra), tag_records.as_tags(rb)
    for attr in ("nba_outs", "free_agent_nba_outs", "decided", "free_agent_decided"):
        assert getattr(ta, attr) == getattr(tb, attr)
    assert dict(ta) == dict(tb) and dict(ta.free_agents) == dict(tb.free_agents)


def test_a_week_priced_from_a_record_with_notes_is_draw_for_draw_the_same():
    from modules import simulator_betting as sb
    from modules.projections import TeamProjections
    from test_absence import MON as AMON, MWF as AMWF, _betting_data, _proj
    data = _betting_data({"BOS": AMWF})
    teams = {"Nick": TeamProjections("Nick", {"A": _proj("A", "BOS")})}
    week = {"week": 1, "start_date": AMON.isoformat(), "end_date": (AMON + timedelta(days=6)).isoformat()}
    out = []
    for notes in ({"A": {"injury_note": "Ankle"}}, None):
        t = tag_records.as_tags({"tags": Tags({"A": "Q"}, {}, notes=notes).to_json()})
        out.append(sb.simulate_week_matrix(data, teams, week, t, sb.KeyedDraws(3, 2000), AMON, managers=["Nick"]))
    assert (out[0]["Nick"]["score"] == out[1]["Nick"]["score"]).all()


def test_the_record_size_with_notes():
    """The record's growth on a fixture: about 60 B a noted player (the measure for the result)."""
    import json
    a, b = _tags(NOTES).to_json(), _tags().to_json()
    grow = len(json.dumps(a)) - len(json.dumps(b))
    assert 0 < grow < 200, grow


# =============================================================================
# 6. Team > Stats: the notes nobody shows are not in the parts
# =============================================================================

def test_the_team_parts_carry_no_notes_and_team_stats_still_has_them():
    import test_hub_v2 as T2
    import hub_v2_tstats_fixture as TF
    from modules.hub_v2 import team_stats_parts as tp
    p = T2.synth_payload()
    raw = tp.from_payload(p["v2"]["tstats"]["parts"])
    assert raw["teams"] and not any("notes" in v for v in raw["teams"].values())
    import inspect
    from modules import team_stats
    assert '"notes"' in inspect.getsource(team_stats.season_stats)       # kept for us, in the engine's result


# =============================================================================
# 1. the tap sweep's switches and its on-tap parts (the sweep itself: test_5c_page, slow)
# =============================================================================

def _sweep():
    import hub_tap_sweep as sw
    return sw


@pytest.mark.parametrize("env,val,want", [("HUB_SWEEP_ALL_POPOVERS", None, False),
                                          ("HUB_SWEEP_ALL_POPOVERS", "1", True),
                                          ("HUB_SWEEP_ALL_STATES", "0", False),
                                          ("HUB_SWEEP_ALL_STATES", "1", True)])
def test_the_sweeps_switches(monkeypatch, env, val, want):
    sw = _sweep()
    if val is None:
        monkeypatch.delenv(env, raising=False)
    else:
        monkeypatch.setenv(env, val)
    fn = sw.all_popovers_from_env if env.endswith("POPOVERS") else sw.all_states_from_env
    assert fn() is want


def test_a_bad_switch_raises(monkeypatch):
    monkeypatch.setenv("HUB_SWEEP_ALL_POPOVERS", "yes")
    with pytest.raises(ValueError):
        _sweep().all_popovers_from_env()


def test_the_sweep_never_waits_for_a_part_the_page_opens_on_a_tap():
    """A box score's night, a week of the picker and Market's older moves load on
    a tap: waiting for them cost 8 s a state and failed five routes ("did not open")."""
    sw = _sweep()
    src = {f: (ROOT / "modules" / "hub_v2" / f).read_text(encoding="utf-8")
           for f in ("page_box.py", "page_market.py")}
    for cls, f in (("v2-bx-day", "page_box.py"), ("v2-mw-opt", "page_box.py"), ("v2-mv-older", "page_market.py")):
        assert cls in src[f] and f".{cls}[data-part]" in sw.ON_TAP_PARTS
    assert "x.matches('\"\"\" + ON_TAP_PARTS" in (ROOT / "scripts" / "hub_tap_sweep.py").read_text(encoding="utf-8")


def test_the_reduced_pass_keeps_the_edges_and_one_per_container():
    """The JS selection (edges): first, last, leftmost, rightmost, longest text and
    one per clipping container, in document order; all=true keeps every one."""
    js = _sweep().JS_LIB
    i = js.index("function edges(list,all,textLen)")
    body = js[i:js.index("async function popovers(all)")]
    for needed in ("if(all||list.length<=2){return list;}", "keep=new Set([list[0],list[list.length-1]])",
                   "rs[i].left<rs[li].left", "rs[i].right>rs[ri].right", "textLen(list[i])>textLen(list[lg])",
                   "ctxKey(e)"):
        assert needed in body, needed
    pop = js[js.index("async function popovers(all)"):js.index("async function clicks(h0)")]
    assert pop.count("edges(") == 3                       # InfoTips, chart tooltips, column headers


# =============================================================================
# 2. the fast tier's limit does not charge a test for a shared one-time build
# =============================================================================

def _makereport(setup_s, call_s, shared0):
    import conftest

    class Opt:
        markexpr = "not slow"

    class Cfg:
        option = Opt()

    class Item:
        config = Cfg()
        _tier_setup_s = setup_s
        _tier_shared0 = shared0

        def get_closest_marker(self, name):
            return None

    class Rep:
        when, passed, outcome, longrepr = "call", True, "passed", None
        duration, nodeid = call_s, "tests/test_x.py::test_y"

        def __init__(self):
            self.user_properties = []

    class Outcome:
        def get_result(self):
            return rep

    rep = Rep()
    fn = getattr(conftest.pytest_runtest_makereport, "__wrapped__", conftest.pytest_runtest_makereport)
    gen = fn(Item(), None)
    next(gen)
    with pytest.raises(StopIteration):
        gen.send(Outcome())
    return rep


def test_a_shared_build_is_not_the_tests_cost(monkeypatch):
    import shared_build
    import conftest
    monkeypatch.setattr(shared_build, "SPENT", [6.0])
    limit = conftest.FAST_TIER_LIMIT_S
    assert not _makereport(2.0, limit - 1.0, 0.0).user_properties          # 6 s of it was the shared build
    assert _makereport(2.0, limit - 1.0, 6.0).user_properties              # the build came before: all its own
    assert not _makereport(1.0, 1.0, None).user_properties


def test_the_payload_build_is_timed_as_shared():
    import inspect
    import test_hub_v2 as T2
    src = inspect.getsource(T2.synth_payload) + inspect.getsource(T2.render)
    assert src.count("shared_build.timed()") == 2


def test_a_free_agents_unreadable_rows_never_cost_the_rostered_verdicts():
    twice = [_e("Yves Missi", "Out"), _e("Yves Missi", "Questionable")]
    a = _assess(ENTRIES[:2] + twice)
    assert a["fa_report"] == {} and "Yves Missi" in a["fa_error"]
    assert a["report"] == _assess(ENTRIES[:2], free=None)["report"]
