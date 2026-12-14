"""S7 (claude/HANDOFF_S7_SMALL_JOBS_2026-12-02.md): the week colours
(hub_v2/tones), Starts per week, Keeper Core's module and back-test (not
shipped: its pre-registered back-test lost to the simple average), and the
two small fixes. Synthetic league only (Marcus, Tyler, Dana, Jordan)."""

import html as _html
import json
import re
from datetime import timedelta

import pytest

import hub_v2_front_fixture as FF
import test_hub_v2 as H

from modules import keeper_core as kc, team_stats as ts
from modules.hub_v2 import front_office as fo, page, publish_check as PC, tones, view

C = {"_comment": "", "starts_abs": 3, "starts_pct": 0.05, "light": 1, "overflow": 1, "empty": 3}


# ---------------------------------------------------------------- tones: one rule

@pytest.mark.parametrize("kind,value,avg,want,arrow", [
    # starts: more is better; band max(3, 5% of the average)
    ("starts", 53, 50, "mid", ""), ("starts", 52.9, 50, "mid", ""), ("starts", 53.1, 50, "good", "▲"),
    ("starts", 47, 50, "mid", ""), ("starts", 46.9, 50, "bad", "▼"),
    ("starts", 105, 100, "mid", ""), ("starts", 105.1, 100, "good", "▲"), ("starts", 94.9, 100, "bad", "▼"),
    ("starts", (48, 52), 50, "mid", ""),                                 # a range: judged at its middle
    # light / overflow: fewer is better; band 1. The arrow is the direction, not good or bad
    ("light", 3, 2, "mid", ""), ("light", 3.1, 2, "bad", "▲"), ("light", 0.9, 2, "good", "▼"),
    ("light", 1, 2, "mid", ""),
    ("over", 2, 1, "mid", ""), ("over", 2.5, 1, "bad", "▲"), ("over", 0.5, 1.5, "mid", ""),
    ("over", 0, 1.25, "good", "▼"),
    # empty seats: fewer is better; band 3
    ("empty", 13, 10, "mid", ""), ("empty", 13.5, 10, "bad", "▲"), ("empty", 6.5, 10, "good", "▼"),
    ("empty", 7, 10, "mid", ""),
])
def test_each_kind_has_its_direction_and_band_edges(kind, value, avg, want, arrow):
    t = tones.tone(kind, value, avg, C)
    assert (t["tone"], t["arrow"]) == (want, arrow)


def test_the_aria_label_says_it_in_words():
    assert tones.tone("starts", 56, 50.5, C, "56")["aria"] == "56 starts, better than the league average of 50.5"
    assert tones.tone("light", 6, 4, C)["aria"] == "6 light days, worse than the league average of 4"
    assert tones.tone("over", 2, 2.5, C)["aria"] == "2 overflow days, about the league average of 2.5"
    assert tones.tone("empty", 31, 24, C)["aria"] == "31 empty seats, worse than the league average of 24"
    assert tones.tone("starts", (48, 52), 49, C, "48–52")["aria"].startswith("48–52 starts, about")


def test_the_average_is_all_four_teams_of_the_week():
    got = tones.tone_week("starts", {"A": 40, "B": 53, "C": 60, "D": 67}, "ABCD", C)
    assert {t["avg"] for t in got.values()} == {"55"}                # his own number included
    assert [got[m]["tone"] for m in "ABCD"] == ["bad", "mid", "good", "good"]
    with pytest.raises(tones.ToneError, match="D"):
        tones.tone_week("starts", {"A": 40, "B": 50, "C": 60}, "ABCD", C)


def test_the_bands_are_config_and_required():
    real = tones.config()
    assert {k: real[k] for k in tones.CONFIG_KEYS[1:]} == {k: C[k] for k in tones.CONFIG_KEYS[1:]}
    assert real["_comment"]
    for k in tones.CONFIG_KEYS:
        with pytest.raises(tones.ToneError, match=k):
            tones.config({x: v for x, v in C.items() if x != k})
    with pytest.raises(tones.ToneError, match="week_tones is missing"):
        tones.config([])                                             # no block at all


def test_the_colours_are_the_hubs_status_tokens_only():
    assert not re.search(r"#[0-9a-fA-F]{3,6}\b", tones.CSS) and not re.search(r"\d+px", tones.CSS)
    for tok in ("--up", "--down", "--status-q", "--status-q-tint", "--status-out-tint", "--grade-a-tint"):
        assert f"var({tok})" in tones.CSS
    assert tones.CSS in page.LAYOUT_CSS                              # on the first load: every screen has it


# ---------------------------------------------------------------- the three screens

@pytest.fixture(scope="module")
def syn():
    p = FF.add_front(H.synth_payload())
    vm = view.build(p, mode="preview", now=H.GEN + timedelta(hours=2))
    return p, vm, fo.parts_html(vm), page.render(vm)


def test_front_office_weeks_are_toned_against_all_four_teams(syn):
    p, _vm, _parts, _h = syn
    g = {m: {w["week"]: w for w in FF.grid(i)} for i, m in enumerate(FF.MGRS)}
    for m in FF.MGRS:
        for row, w in zip(p["v2"]["front"]["teams"][m]["weeks"], FF.grid(FF.MGRS.index(m))):
            wk = w["week"]
            want = {"starts": tones.tone_week("starts", {o: tuple(g[o][wk]["starts"]) for o in FF.MGRS}, FF.MGRS, C,
                                              {m: row["starts"]})[m],
                    "light": tones.tone_week("light", {o: g[o][wk]["light_days"] for o in FF.MGRS}, FF.MGRS, C)[m],
                    "over": tones.tone_week("over", {o: g[o][wk]["over_days"] for o in FF.MGRS}, FF.MGRS, C)[m],
                    "empty": tones.tone_week("empty", {o: sum(g[o][wk]["empty_seats"].values()) for o in FF.MGRS},
                                             FF.MGRS, C, {m: row["empty_n"]})[m]}
            assert row["tones"] == want
            assert row["empty_n"] == str(sum(w["empty_seats"].values()))


def test_front_office_chips_carry_the_tone_arrow_and_label(syn):
    p, _vm, parts, _h = syn
    h = parts["Marcus"]
    wk = p["v2"]["front"]["teams"]["Marcus"]["weeks"][0]
    assert f'>{wk["empty_n"]} empty<' in h and f'<li class="v2-fo-seats">{wk["empty"]}</li>' in h   # FO2's tile: "3 empty", "G×2 · C×1"
    for k, t in wk["tones"].items():
        assert f'v2-tone--{t["tone"]}" aria-label="{t["aria"]}"' in h, k
    # R2a (rule A.6): the colours' legend is in Next 3 weeks' tip, not standing text
    assert h.count('data-tone-legend="1"') == 0 and tones.LEGEND in _html.unescape(h)


def _screen(h: str, route: str) -> str:
    m = re.search(r'<section class="v2-screen" data-route="' + re.escape(route) + r'".*?(?=<section class="v2-screen" |</main>|$)',
                  h, re.S)
    assert m, route
    return m.group(0)


def test_team_schedule_rows_and_tiles_are_toned(syn):
    p, vm, _parts, h = syn
    sc = p["v2"]["sched"]
    for i, w in enumerate(sc["weeks"]):
        rows = {m: sc["teams"][m]["ov"][i] for m in FF.MGRS}
        assert len({r["tone"]["avg"] for r in rows.values()}) == 1      # one average: the four teams'
        for m, r in rows.items():
            assert r["tone"]["aria"].startswith(f'{r["starts"]} starts, ')
            tiles = {t["k"]: t for t in sc["teams"][m]["panes"][i]["tiles"]}
            assert tiles["starts"]["tones"] == [r["tone"]]
            assert len(tiles["days"]["tones"]) == 2 and tiles["days"]["parts"] == tiles["days"]["v"].split(" / ")
            assert tiles["empty"]["tones"][0]["aria"].startswith(f'{tiles["empty"]["v"]} empty seats, ')
    from modules.hub_v2 import page_sched as ps
    t0 = vm["teams"][0]
    tp = next(x for x in vm["team_pages"] if x["m"] == t0["manager"])
    pane = ps.schedule_pane(tp["sched2"], t0, lambda n, c: n)
    # R2b (rule A.6): the legend lives in the week card's InfoTip (startable), not as standing text
    assert pane.count('data-tone-legend="1"') == 0 and "v2-tone--" in pane
    from modules.hub_v2.infotips import tip
    assert "better or worse than the league that week" in tip("startable")[1]


def test_matchups_next_week_cards_are_toned_once_legended(syn):
    p, _vm, _parts, h = syn
    nw = p["v2"]["next_week"]
    sides = [s for c in nw["cards"] for s in (c["a"], c["b"])]
    assert len(sides) == 4
    for k in ("starts", "light", "over"):
        assert len({s["tones"][k]["avg"] for s in sides}) == 1
    # R1 (rule A.11, the mock Nick approved 12-12): the cards' numbers are in team colour, the light
    # days an amber chip; the tones (and their legend) stay on Team > Schedule, not on these cards
    scr = _screen(h, "matchups")
    assert scr.count('data-tone-legend="1"') == 0
    assert all(f'{s["light"]} light' in scr and f'{s["over"]} overflow' in scr for s in sides)


def test_the_games_grid_is_untouched(syn):
    _p, _vm, _parts, h = syn
    for g in re.findall(r'<table class="v2-sgrid".*?</table>', h, re.S):
        assert "v2-tone" not in g


# ---------------------------------------------------------------- Starts per week

def test_starts_per_week_is_a_team_stat_beside_starts():
    s = ts.STAT["starts_per_week"]
    assert (s.chip, s.unit, s.better, s.scope) == ("lineups", "n1", "higher", "all")
    keys = [x.key for x in ts.STATS]
    assert keys.index("starts_per_week") == keys.index("starts") + 1
    from modules.hub_v2 import infotips, page_stats, team_stats_parts as tp
    assert infotips.tip("ts_starts_per_week")[1]
    assert "starts_per_week" in dict(page_stats.SECTIONS["lineups"])["Starts"]
    assert tp.fmt("n1", 46.333) == "46.3" and tp.fmt("n1", 1234.0) == "1,234.0"


@pytest.mark.slow
def test_starts_per_week_is_team_stats_starts_over_its_finished_weeks():
    S = ts.load_season("2024-25", ts.ROOT)
    st = ts.season_stats(S, ts.ROOT)
    fin = set(st["finished_weeks"])
    for m in st["managers"]:
        wk = [e for e in st["weekly"][m] if e["week"] in fin]
        assert st["values"][m]["starts_per_week"] == pytest.approx(sum(e["starts"] for e in wk) / len(fin))
        assert st["values"][m]["starts_per_week"] * len(fin) == pytest.approx(st["values"][m]["starts"])  # all done


def test_the_front_office_ranks_starts_per_week_from_team_stats(syn):
    p, _vm, parts, _h = syn
    assert fo.RANK_KEYS[-1] == "starts_per_week" and len(fo.RANK_KEYS) == 7
    tsr, _e = fo.tstats_from(p["v2"]["tstats"], FF.MGRS)
    for m in FF.MGRS:
        rows = {r["key"]: r for r in p["v2"]["front"]["teams"][m]["ranks"]["rows"]}
        src = tsr[m]["starts_per_week"]
        assert (rows["starts_per_week"]["value"], rows["starts_per_week"]["rank"]) == (src["value"], src["rank"])
        assert parts[m].count('class="v2-fo-rk"') == 7                  # seven tiles (FO2's ladders): Keeper Core not shipped


# ---------------------------------------------------------------- Keeper Core (the module; not shipped)

KC = {"_comment": "", "late_rounds": 2, "statistic": "median", "anchors": [[33.1, 50], [42.9, 70], [58.4, 90]],
      "trend_rising": 2, "trend_aging": -2}


def _p(name, p, V, A, age=25, ovr=80, pot=80, dur=80):
    return {"player": name, "p": p, "V": V, "A": A, "age": age, "ovr": ovr, "pot": pot, "dur": dur}


def test_keeper_core_counts_surplus_over_the_bar_weighted_by_keep_chance():
    star = _p("Star", 1.0, 60.0, 0.9)                 # 54 a game, 24 over a 30 bar
    border = _p("Border", 0.8, 32.0, 0.9)             # 28.8: under the bar, counts 0
    quarter = _p("Quarter", 0.23, 50.0, 0.8)          # 40: 10 over, at 23%: 2.3
    t = kc.team([star, border, quarter], 30.0, 5)
    assert t["raw"] == pytest.approx(24.0 + 0.0 + 2.3)
    by = {x["player"]: x for x in t["players"]}
    assert by["Border"]["surplus"] == 0.0 and by["Quarter"]["surplus"] == pytest.approx(10.0)
    assert t["simple"] == pytest.approx((60 + 32 + 50) / 3)          # mean V of the top K by keep chance
    gone = kc.team([star, _p("Unrated", 0.9, None, 0.9)], 30.0, 5)
    assert (gone["used"], gone["left_out"], gone["raw"]) == (1, 1, pytest.approx(24.0))


def test_keeper_core_reads_are_keep_weighted():
    rows = [_p("A", 1.0, 50, 0.9, age=22, ovr=70, pot=76, dur=90), _p("B", 0.5, 40, 0.8, age=34, ovr=85, pot=79, dur=60)]
    t = kc.team(rows, 30.0, 5)
    assert t["age"] == pytest.approx((22 + 0.5 * 34) / 1.5)
    assert t["trend"] == pytest.approx((6 + 0.5 * -6) / 1.5)            # POT - OVR
    assert t["health"] == pytest.approx((90 + 0.5 * 60) / 1.5)
    assert [kc.trend_word(x, KC) for x in (2.0, 1.9, -1.9, -2.0)] == ["Rising", "Steady", "Steady", "Aging"]
    assert kc.score(42.9, KC) == 70 and kc.score(58.4, KC) == 90 and 40 <= kc.score(0.0, KC) < 50


def test_keeper_core_config_is_required():
    assert kc.config(KC) is KC
    for k in kc.CONFIG_KEYS:
        with pytest.raises(kc.KeeperCoreError, match=k):
            kc.config({x: v for x, v in KC.items() if x != k})
    with pytest.raises(kc.KeeperCoreError, match="no keeper_core"):
        kc.config([])                                                # no block at all
    with pytest.raises(kc.KeeperCoreError, match="no keeper_core"):
        kc.config(None)                                              # not shipped: league_config has none
    with pytest.raises(kc.KeeperCoreError, match="statistic"):
        kc.config(dict(KC, statistic="mode"))


def test_late_picks_are_the_last_live_rounds_of_trusted_drafts():
    def pk(r, keeper=False):
        return {"round": r, "is_keeper": keeper, "player_name": f"P{r}"}
    picks = {"2023-24": [{"round": None, "is_keeper": False, "player_name": "Punted"}],
             "2025-26": [pk(r) for r in range(1, 8)] + [pk(9, True)],
             "2026-27": [pk(r) for r in range(1, 10)]}
    got = [(s, p["round"]) for s, p in kc.late_picks(picks, None, 2)]
    assert got == [("2025-26", 6), ("2025-26", 7), ("2026-27", 8), ("2026-27", 9)]
    assert kc.bar([20.0, 30.0, 26.0, None], "median") == 26.0


def test_spearman_and_the_backtest_are_reproducible_from_the_rows():
    assert kc.spearman([1, 2, 3, 4], [10, 20, 30, 40]) == pytest.approx(1.0)
    assert kc.spearman([1, 2, 3, 4], [4, 3, 2, 1]) == pytest.approx(-1.0)
    assert kc.spearman([1, 1, 2, 3], [5, 6, 7, 8]) == pytest.approx(0.9486833)   # ties: average ranks
    rows = [{"decision": d, "manager": m, "core": float((i * 7 + j * 3) % 11), "simple": float((i + 2 * j) % 5),
             "outcome": float((i * 5 + j * 11) % 13)} for i, d in enumerate(("a", "b", "c", "d")) for j, m in
            enumerate("WXYZ")]
    r1 = kc.backtest_stats(rows, 7, 200)
    assert r1 == kc.backtest_stats(json.loads(json.dumps(rows)), 7, 200)
    assert r1["ship"] == (r1["core"]["rho"] >= r1["simple"]["rho"])
    import sys
    sys.path.insert(0, str(ts.ROOT / "scripts"))
    import keeper_core_backtest as B
    obj = {"params": {"seed": 7, "n_boot": 200}, "rows": rows, "result": json.loads(json.dumps(r1)),
           "anchors": kc.anchors_from([r["core"] for r in rows])}
    assert B.check(obj) == []
    obj["rows"][0]["outcome"] += 100.0
    assert "result" in B.check(obj)


def test_the_backtest_is_pre_registered_and_its_constants_are_the_prereg():
    import sys
    sys.path.insert(0, str(ts.ROOT / "scripts"))
    import keeper_core_backtest as B
    assert (B.POINT, B.K, B.LATE_ROUNDS, B.STATISTIC, B.SEED, B.N_BOOT) == ("mid", 6, 2, "median", 20261202, 5000)
    assert B.DECISIONS == ("2021-22", "2022-23", "2023-24", "2024-25", "2025-26", "2026-27")


def test_keeper_core_is_not_shipped():
    """The pre-registered back-test (S7_RESULT s.2): Keeper Core lost to the
    simple average, so neither is on the hub until Nick and the reviewer decide."""
    assert "keeper_core" not in ts.STAT
    assert not any("keeper_core" in k for k in fo.RANK_KEYS)


# ---------------------------------------------------------------- the two small fixes

def test_advice_history_rows_keep_each_options_points_by_week():
    from modules import advice_live as al
    opt = {"rank": 1, "kind": "add", "add": "X", "drop": "Y", "dwp": 0.01, "dwp_grid": {"7": 0.01},
           "dpts_grid": {"7": 12.5, "8": -3.0}, "secret": 1}
    goals = {"managers": {"Marcus": {"wk8": {"options": [opt]}}}, "balanced": {"Marcus": {"options": [opt]}}}
    got = al._hist_options(goals)["Marcus"]
    for key in ("balanced", "wk8"):
        assert got[key][0]["dpts_grid"] == {"7": 12.5, "8": -3.0} and got[key][0]["dwp_grid"] == {"7": 0.01}
        assert "secret" not in got[key][0]


def test_team_stats_shows_the_win_pct_history_and_never_scores_it():
    src = (ts.ROOT / "modules" / "team_stats.py").read_text(encoding="utf-8")
    for word in ("brier", "log_loss", "logloss", "calibrat", "score_run"):
        assert word not in src.lower(), word
