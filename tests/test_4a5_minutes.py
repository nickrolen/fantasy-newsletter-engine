"""4a5: minutes in OVR (the back-test: FAIL, so OVR is unchanged) and the
minutes-trend tags (claude/HANDOFF_4A5_MINUTES_IN_OVR_2026-12-08.md).

1. the tags' rules on fixture games (up, breakout, down, none, too few)
2. the config is required and checked, naming the bad key
3. the minutes source: missing RAISES naming the fix; one player loading is a reason
4. the switch: off adds nothing (byte-identical ratings); on adds only minutes_tag
5. OVR and the ratings history are untouched (the gate failed)
6. the back-test's per-minute estimate: nested in the shipped one, role and this season's minutes
7. the gate reruns to the recorded numbers (slow; needs the local basketball-reference cache)
8. the real state, read-only (slow; skipped without it)
"""
import copy
import json
from pathlib import Path

import pytest

from modules import ratings

ROOT = Path(__file__).resolve().parents[1]
MT = {"enabled": True, "last_games": 5, "min_before_games": 8, "role_change_minutes": 5,
      "breakout_rate_share": 0.95, "labels": {"up": "Minutes up", "breakout": "Role breakout", "down": "Minutes down"}}


def games(before, last, fppm_before=1.0, fppm_last=1.0):
    """[(iso, minutes, points)]: len(before) games then len(last) games, minutes as given."""
    out, d = [], 0
    for m in before:
        d += 1
        out.append((f"2026-11-{d:02d}", m, m * fppm_before))
    for m in last:
        d += 1
        out.append((f"2026-11-{d:02d}", m, m * fppm_last))
    return out


# 1 -------------------------------------------------------------------------

def test_minutes_up_with_the_rate_held_is_a_role_breakout():
    t = ratings.minutes_trend(games([20] * 8, [26] * 5), MT)
    assert t["tag"] == "breakout" and t["text"] == "Role breakout"
    assert (t["last_mpg"], t["before_mpg"], t["last_games"], t["before_games"]) == (26.0, 20.0, 5, 8)


def test_minutes_up_with_the_rate_down_is_minutes_up():
    t = ratings.minutes_trend(games([20] * 8, [26] * 5, 1.0, 0.9), MT)
    assert t["tag"] == "up" and t["text"] == "Minutes up"
    assert t["last_fppm"] == 0.9 and t["before_fppm"] == 1.0


def test_the_rate_share_is_inclusive():
    assert ratings.minutes_trend(games([20] * 8, [26] * 5, 1.0, 0.95), MT)["tag"] == "breakout"
    assert ratings.minutes_trend(games([20] * 8, [26] * 5, 1.0, 0.949), MT)["tag"] == "up"


def test_minutes_down():
    t = ratings.minutes_trend(games([30] * 10, [24] * 5), MT)
    assert t["tag"] == "down" and t["text"] == "Minutes down"


def test_a_change_under_the_threshold_is_no_tag():
    t = ratings.minutes_trend(games([30] * 10, [34.8] * 5), MT)
    assert t["tag"] is None and t["text"] is None and t["reason"] is None
    assert ratings.minutes_trend(games([30] * 10, [35] * 5), MT)["tag"] == "breakout"      # exactly 5: inclusive


def test_too_few_games_has_no_reading_and_says_when():
    t = ratings.minutes_trend(games([30] * 7, [40] * 5), MT)
    assert t["tag"] is None and t["reason"] == "12 games: reads after 13"
    assert ratings.minutes_trend(games([], [30]), MT)["reason"] == "1 game: reads after 13"


def test_only_the_last_games_count_as_last():
    # one big game long ago does not make a trend; the last five decide
    g = games([40] + [20] * 9, [20] * 5)
    assert ratings.minutes_trend(g, MT)["tag"] is None


# 2 -------------------------------------------------------------------------

def test_the_block_is_required():
    cfg = copy.deepcopy(ratings.config())
    del cfg["minutes_tags"]
    with pytest.raises(ratings.RatingsInputError, match="ratings.minutes_tags"):
        ratings.config(cfg)


@pytest.mark.parametrize("key,bad", [("enabled", "no"), ("last_games", 0), ("min_before_games", 1.5),
                                     ("role_change_minutes", True), ("breakout_rate_share", 3),
                                     ("labels", {"up": "x", "down": "y"})])
def test_a_bad_key_raises_naming_it(key, bad):
    cfg = copy.deepcopy(ratings.config())
    cfg["minutes_tags"][key] = bad
    with pytest.raises(ratings.RatingsInputError, match=f"ratings.minutes_tags.{key}"):
        ratings.config(cfg)


def test_the_shipped_config_is_on():
    # on since 12-09 (HUB-B: the card shows the chip; Nick approved the definitions 12-08)
    assert ratings.config()["minutes_tags"]["enabled"] is True


# 3 -------------------------------------------------------------------------

def _actuals(min_days=True):
    days = {f"2026-11-{d:02d}": [20.0 + d, 1] for d in range(1, 15)}
    rec = {"name": "Alpha One", "days": days}
    if min_days:
        rec["min_days"] = {i: (20 if int(i[-2:]) <= 9 else 27) for i in days}
    beta = {"name": "Beta Two", "days": dict(days),
            "min_days": {i: 20 for i in list(days)[:-1]}}          # his last day's minutes still loading
    return {"first_day": "2026-11-01", "roster_names": {"Alpha One": 1, "Beta Two": 2},
            "players": {"1": rec, "2": beta}}


def test_no_actuals_raises_naming_the_fix():
    with pytest.raises(ratings.RatingsInputError, match="fetch_player_actuals"):
        ratings.minutes_tags_for(None, ["Alpha One"], "2026-11-14", MT)


def test_a_cache_with_no_minutes_raises_naming_the_fix():
    a = _actuals(min_days=False)
    del a["players"]["2"]
    with pytest.raises(ratings.RatingsInputError, match="min_days"):
        ratings.minutes_tags_for(a, ["Alpha One"], "2026-11-14", MT)


def test_tags_from_the_cache_and_a_reason_for_a_player_still_loading():
    t = ratings.minutes_tags_for(_actuals(), ["Alpha One", "Beta Two", "Nobody Here"], "2026-11-14", MT)
    assert t["Alpha One"]["tag"] in ("up", "breakout") and t["Alpha One"]["last_mpg"] == 27.0
    assert t["Beta Two"]["tag"] is None and t["Beta Two"]["reason"] == "minutes still loading"
    assert t["Nobody Here"]["tag"] is None and t["Nobody Here"]["reason"] == "no daily lines cached for him"


# 4 -------------------------------------------------------------------------

@pytest.fixture(scope="module")
def history():
    from modules import keeper_history as kh
    return kh.Inputs.load(ROOT)


def log_schedule(inputs, season):
    """{team: dates} from the log itself (as test_ratings: any fixed schedule will do)."""
    out = {}
    for r in inputs.log[season]:
        if r["had_game"] and r["nba_team"]:
            out.setdefault(r["nba_team"], set()).add(r["date"])
            opp = str(r.get("nba_opponent") or "").lstrip("@")
            if opp:
                out.setdefault(opp, set()).add(r["date"])
    return {t: sorted(v) for t, v in out.items()}


def _rate(inputs, cfg, minutes_tags, actuals=None):
    from modules import keeper_history as kh
    season = "2024-25"
    snap = kh.snapshot(inputs, kh.next_season(season), "mid", ages=None, check=False, labels=False)
    return ratings.rate(snap, inputs, log_schedule(inputs, season), inputs.log[season][-1]["date"], cfg=cfg,
                        actuals=actuals, minutes_tags=minutes_tags)


def _strip(players):
    return json.dumps({n: {k: v for k, v in p.items() if k != "minutes_tag"} for n, p in players.items()},
                      sort_keys=True, default=str)


@pytest.mark.slow
def test_switch_off_is_byte_identical_and_on_adds_only_the_tag(history):
    off_cfg = copy.deepcopy(ratings.config())
    off_cfg["minutes_tags"]["enabled"] = False             # on in the config since 12-09
    a = _actuals()
    plain = _rate(history, off_cfg, False, actuals=a)
    off = _rate(history, off_cfg, True, actuals=a)         # the live call with the switch off
    assert json.dumps(off["players"], sort_keys=True, default=str) == \
        json.dumps(plain["players"], sort_keys=True, default=str)
    assert not any("minutes_tag" in p for p in off["players"].values())
    assert off["basis"]["minutes_tags"] is False
    on_cfg = copy.deepcopy(off_cfg)
    on_cfg["minutes_tags"]["enabled"] = True
    with pytest.raises(ratings.RatingsInputError, match="player_actuals"):
        _rate(history, on_cfg, True)                       # on, with no minutes source: hard
    on = _rate(history, on_cfg, True, actuals=a)
    assert all("minutes_tag" in p for p in on["players"].values())
    assert _strip(on["players"]) == _strip(plain["players"])
    assert on["basis"]["minutes_tags"] is True
    back = _rate(history, on_cfg, False, actuals=a)        # the back-tests never set it
    assert not any("minutes_tag" in p for p in back["players"].values())


# 5 -------------------------------------------------------------------------

def test_the_ratings_history_versions_are_unchanged():
    assert ratings.HISTORY_VERSIONS == {"ovr": 2, "pot": 2, "dur": 1}


def test_ovr_reads_no_minutes():
    import inspect
    from modules import skill
    assert "min" not in inspect.signature(skill.estimate).parameters
    assert "minutes" not in inspect.getsource(skill)
    assert "minutes_in_ovr" not in json.dumps(ratings.config())


# 6 -------------------------------------------------------------------------

@pytest.fixture(scope="module")
def model():
    from modules import nba_seasons as NS
    from scripts import backtest_minutes_ovr as BT
    blob = NS.load(str(ROOT))
    m = BT.Model(ROOT, blob, NS.stat_values(str(ROOT)), {}, {})
    sc0 = m.sc0
    for s in ("2024-25", "2025-26"):
        m._sc[s] = dict(sc0)                                  # the config curve: no age fit needed here
    pid = max(blob["players"], key=lambda p: sum(1 for s in ("2021-22", "2022-23", "2023-24")
                                                 if blob["players"][p]["seasons"].get(s, {}).get("gp", 0) >= 60))
    return m, pid


def _row(pid):
    return {"pid": pid, "age": 28, "g": 20, "F": 30.0}


def test_the_per_minute_path_at_the_shipped_point_is_the_shipped_estimate(model):
    m, pid = model
    gp = {s: m.P[pid]["seasons"][s]["gp"] for s in ("2021-22", "2022-23", "2023-24")}
    m.mp[pid] = {s: 30.0 * g for s, g in gp.items()}
    r = _row(pid)
    shipped, how = m.estimate(r, "2024-25", 20, 30.0)
    forced, how2 = m.estimate(r, "2024-25", 20, 30.0, force_minutes=True)
    assert how == "shipped" and how2 == "minutes" and abs(shipped - forced) < 1e-9


def test_a_bigger_latest_role_raises_the_estimate_and_this_seasons_minutes_too(model):
    m, pid = model
    gp = {s: m.P[pid]["seasons"][s]["gp"] for s in ("2021-22", "2022-23", "2023-24")}
    m.mp[pid] = {"2021-22": 20.0 * gp["2021-22"], "2022-23": 22.0 * gp["2022-23"], "2023-24": 32.0 * gp["2023-24"]}
    r = _row(pid)
    base = m.estimate(r, "2024-25", 20, 30.0)[0]
    recent = m.estimate(r, "2024-25", 20, 30.0, r_m=0.1)[0]
    assert recent > base                                      # role from his latest (bigger) minutes
    more = m.estimate(r, "2024-25", 20, 30.0, r_m=0.1, c_m=1.0, mpg_now=36.0)[0]
    less = m.estimate(r, "2024-25", 20, 30.0, r_m=0.1, c_m=1.0, mpg_now=24.0)[0]
    assert more > recent > less


def test_a_season_with_no_minutes_on_file_keeps_the_shipped_estimate(model):
    m, pid = model
    m.mp[pid] = {"2023-24": 2000.0}                           # two of his three seasons have none
    r = _row(pid)
    assert m.estimate(r, "2024-25", 20, 30.0, r_m=0.1) == (m.estimate(r, "2024-25", 20, 30.0)[0],
                                                           "shipped (no minutes on file)")


# 7 -------------------------------------------------------------------------

CACHE = [ROOT / "data" / ".cache" / f"bbref_totals_{s}.html" for s in ("2014-15", "2022-23")] + \
        [ROOT / "data" / ".cache" / f"bbref_per_game_{s}.html" for s in ("2023-24", "2024-25")]


@pytest.mark.slow
@pytest.mark.skipif(not all(p.is_file() for p in CACHE), reason="needs basketball-reference's local cache")
def test_the_gate_reruns_to_the_recorded_numbers():
    from scripts import backtest_minutes_ovr as BT
    res = BT.run(ROOT)
    assert res["rows"] == {"A": 1516, "B": 464}
    assert res["nesting_max_diff"] < 1e-9
    r3 = lambda t: [round(x, 3) for x in t]
    assert r3(res["shipped"]["A"]) == [3.787, 0.702] and r3(res["shipped"]["B"]) == [3.802, 0.746]
    assert r3(res["M1"]["dA"]) == [-0.029, -0.062, 0.005] and r3(res["M2"]["dB"]) == [-0.027, -0.056, 0.003]
    assert res["M1"]["PASS"] is False and res["M2"]["PASS"] is False


# 8 -------------------------------------------------------------------------

REAL = [ROOT / "config" / "ROSTERS.json", ROOT / "data" / "LINEUPS.xlsx", ROOT / "data" / "player_actuals.json"]


@pytest.mark.slow
@pytest.mark.skipif(not all(p.is_file() for p in REAL), reason="needs the league's real state")
def test_the_real_state_with_the_switch_on(history):
    cfg = copy.deepcopy(ratings.config())
    off = ratings.for_today(ROOT, history=history, cfg=cfg)
    cfg["minutes_tags"]["enabled"] = True
    on = ratings.for_today(ROOT, history=history, cfg=cfg)
    assert _strip(on["players"]) == _strip(off["players"])
    assert all(p["minutes_tag"]["tag"] in (None, "up", "breakout", "down") for p in on["players"].values())
    assert all((p["minutes_tag"]["tag"] is None) == (p["minutes_tag"]["text"] is None) for p in on["players"].values())
