"""BX1: the matchup box score, the week picker and names over chips
(claude/HANDOFF_BX1_BOX_SCORE_2026-11-29.md). Synthetic (the made-up league:
tests/hub_v2_box_fixture.py) where the rule is the page's or the engine's;
one slow test on the real logs (every matchup of the season so far)."""

import html as _html
import inspect
import json
import re
from datetime import timedelta
from pathlib import Path

import pytest

import hub_v2_box_fixture as BF
import test_hub_v2 as H

from modules import box_score as bx, team_stats as ts
from modules.hub_v2 import box_parts as bp, page, page_box as pbx, page_market as pmk, publish, \
    publish_check as PC, view, infotips
from hub_names import plain                            # NB3: a name's color is tests/test_nb3_names.py's

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture(scope="module")
def I():
    return BF.inputs()


@pytest.fixture(scope="module")
def syn():
    p = H.synth_payload()
    vm = view.build(p, mode="preview", now=H.GEN + timedelta(hours=2))
    return p, vm, page.render(vm)


# ---------------------------------------------------------------- the engine's identities

def _views(I):
    for w in (7, 8, 9):
        for x in bx.week_views(I, w):
            yield w, x, "week", x["week"]
            for d, v in x["days"].items():
                yield w, x, d, v


def test_every_box_adds_to_its_score_and_the_line_score_to_the_score(I):
    n = 0
    for w, x, key, v in _views(I):
        for m in (x["a"], x["b"]):
            T = v["teams"][m]
            starters = sum(p["start"]["fpts"] for p in T["players"].values())
            assert abs(starters - T["score"]) < 0.011, (w, key, m)
            assert abs(sum(T["line"].values()) - T["score"]) < 0.011, (w, key, m)
            assert T["score"] == pytest.approx(T["counts"].starter_points, abs=0.011)
            n += 1
    assert n == 2 * 2 * (3 * 1 + 7 + 7 + 3)       # 2 teams x 2 matchups x (3 week views + 17 nights)


def test_where_its_won_adds_to_the_score_difference(I):
    keys = set()
    for w, x, key, v in _views(I):
        W = v["won"]
        diff = v["teams"][x["a"]]["score"] - v["teams"][x["b"]]["score"]
        assert sum(r["diff"] for r in W["rows"]) == pytest.approx(diff, abs=0.02), (w, key)
        assert [r["key"] for r in W["rows"]][:7] and {g[0] for g in bx.GROUPS} <= {r["key"] for r in W["rows"]}
        keys |= {r["key"] for r in W["rows"]}
    assert "corrections" in keys                    # the fixture's corrected game (week 8) has its own row


def test_a_corrected_game_counts_as_scored_and_its_correction_is_a_row(I):
    x = bx.week_views(I, 8)[0]
    T = x["week"]["teams"]["Tyler"]
    assert T["corrections"] == pytest.approx(BF.CORRECTED[2])
    row = next(r for r in x["week"]["won"]["rows"] if r["key"] == "corrections")
    assert row["b"] == pytest.approx(BF.CORRECTED[2])


def test_absences_and_lineups_equal_team_stats_for_the_same_days(I):
    for w, x, key, v in _views(I):
        days = v["days"]
        for m in (x["a"], x["b"]):
            C = ts.counts(I.S, weeks=[w], managers=[m], starts_lost=True, swaps=False, keep_days=True)[m]
            tot = ts.Counts()
            for d, c, _det in C["days"]:
                if d in days:
                    tot = tot + c
            T = v["teams"][m]["counts"]
            for f in ("missed_games", "starts_lost", "il_games", "dead_starts", "blunders", "overflow", "starts",
                      "bench_games"):
                assert getattr(T, f) == getattr(tot, f), (w, key, m, f)
            assert T.points_lost == pytest.approx(tot.points_lost) and T.bench_points == pytest.approx(tot.bench_points)


def test_who_it_cost_is_team_stats_one_definition():
    src = inspect.getsource(bx.view)
    assert "ts.who_it_cost(" in src and "ts.category_points(" in src and "vs_proj.team(" in src      # HL1: the card's pill's sum
    assert "who_it_cost(C[m][\"days\"]" in inspect.getsource(ts.season_stats)
    assert "category_points(" in inspect.getsource(ts.categories)
    assert "best_lineup(" not in src and "bl.day(" not in src      # nothing recounted here


def test_an_identity_failure_raises_naming_the_matchup(I):
    x = bx.week_views(I, 9)[0]
    v = x["week"]
    T = dict(v["teams"][x["a"]], score=v["teams"][x["a"]]["score"] + 5)
    with pytest.raises(bx.IdentityError, match=r"Marcus"):
        bx._check_team(T, "week 9 Marcus vs Tyler", "Marcus")


def test_a_player_who_started_and_sat_shows_in_both_sections(I):
    both = []
    for w, x, key, v in _views(I):
        for m in (x["a"], x["b"]):
            for p in v["teams"][m]["players"].values():
                if p["start"]["g"] and p["bench"]["g"]:
                    both.append((w, key, p["name"]))
    # the fixture seats no one in two roles; build a box with one and check how it is shown
    vw = bx.week_views(I, 9)[0]["week"]
    p = next(iter(vw["teams"]["Marcus"]["players"].values()))
    p["bench"] = dict(p["bench"], g=1, fpts=10.0, cats=p["start"]["cats"], no_line=0, no_min=0, min=20)
    p["bench_overflow"] = 1
    part = bp.box_part(vw, "Marcus", BF.TEAMS, lambda n: None)
    rows = [r for r in part["rows"] if r.get("name") == p["name"]]
    assert len(rows) == 2 and rows[0]["also"] == "also on the bench" and rows[1]["also"] == "also started"
    assert both == []


# ---------------------------------------------------------------- the grade

def test_the_grade_at_each_cut_off_and_none_without_a_game_or_a_projection():
    cfg = bx.config()
    cuts = cfg["cuts"]
    assert [g for g, _x in cuts] == ["A+", "A", "B+", "B", "C+", "C", "D"] and cfg["below"] == "F"
    for g, x in cuts:
        got, pm, ratio = bx.grade(100.0 * (1 + x), 50.0, 2, cfg)        # exactly on the line
        assert got == g and ratio == pytest.approx(x) and pm == pytest.approx(100.0 * x)
        below = bx.grade(100.0 * (1 + x) - 0.01, 50.0, 2, cfg)[0]
        assert below != g
    assert bx.grade(10.0, 50.0, 2, cfg)[0] == "F"
    assert bx.grade(80.0, 40.0, 0, cfg) == (None, None, None)
    assert bx.grade(80.0, None, 2, cfg) == (None, None, None)
    assert bx.grade(80.0, 0.0, 2, cfg) == (None, None, None)


def test_the_grade_cut_offs_are_required_and_ordered():
    for bad in ({}, {"box_score": {}}, {"box_score": {"grade_cutoffs": [["A", 0.1]]}},
                {"box_score": {"grade_cutoffs": [["A", 0.1], ["B", 0.2]], "grade_below": "F"}},
                {"box_score": {"grade_cutoffs": [["A", 0.1], ["A", 0.0]], "grade_below": "F"}},
                {"box_score": {"grade_cutoffs": [["A", 0.1]], "grade_below": "A"}},
                {"box_score": {"grade_cutoffs": [], "grade_below": "F"}}):
        with pytest.raises(bx.BoxScoreError):
            bx.config(bad)
    rule = bp.grade_rule(bx.config())
    assert rule.startswith("His points against his projection") and "A+ from +20%" in rule and "F below" in rule


# ---------------------------------------------------------------- reasons

def test_a_reason_is_rest_from_the_report_else_the_tag_else_the_reports_status(tmp_path):
    out = tmp_path / "output"
    out.mkdir()
    tags = {"run_id": "r1", "mode": "nightly", "taken_at": "2026-11-17T00:05:00-08:00", "league_day": "2026-11-17",
            "week": 7, "tags": {"rostered": {"Ari Vance": "Q", "Bo Tull": "HEALTHY"}, "free_agents": {}}}
    (out / "tag_records.jsonl").write_text(json.dumps(tags) + "\n", encoding="utf-8")
    rep = {"schema": 1, "run_id": "n1", "mode": "nightly", "read_at": "2026-11-17T15:00:00-08:00", "outcome": "ok",
           "entries": [{"game_date": "2026-11-17", "player": "Ari Vance", "status": "Out", "reason": "Rest"},
                       {"game_date": "2026-11-17", "player": "Bo Tull", "status": "Doubtful",
                        "reason": "Injury/Illness - Left Ankle; Sprain"}]}
    (out / "nba_injury_reports.jsonl").write_text(json.dumps(rep) + "\n", encoding="utf-8")
    r = bx.reason_finder(tmp_path)
    assert r("Ari Vance", "2026-11-17") == "rest"        # the report's Reason says rest: over the tag
    assert r("Bo Tull", "2026-11-17") == "D"             # healthy tag: the report's status
    assert r("Cy Moreno", "2026-11-17") is None          # nothing says why
    assert r("Ari Vance", "2026-11-16") is None          # no record that day


# ---------------------------------------------------------------- the segment, as drawn

def _screen(h: str, route: str) -> str:
    """One screen's HTML: from its tag to the next screen (cards inside are sections too)."""
    i = h.index(f'<section class="v2-screen" data-route="{route}"')
    j = min([k for k in (h.find('<section class="v2-screen"', i + 1), h.find("</main>", i), h.find("</template>", i))
             if k > 0] or [len(h)])
    return h[i:j]


def test_the_matchup_pages_have_a_fifth_segment_and_its_pane_is_a_ref(syn):
    p, vm, h = syn
    for mid in ("w9-0", "w9-1"):
        scr = _screen(h, f'matchups/{mid}')
        seg = re.search(r'data-seg="matchup">(.*?)</div>', scr).group(1)
        assert re.findall(r'data-pane="(\w+)"', seg) == ["summary", "win", "flow", "lines", "box"]
        pane = re.search(r'data-pane-of="box".*', scr, re.S).group(0)
        assert re.search(r"class=\"v2-bx\" data-part='&quot;v2-bx-t\d+&quot;'", pane)
        assert "v2-bx-view" not in pane                         # nothing inline: the frame is a part
    for mid in ("w8-0", "w8-1"):                                   # last week's: Lines and Box score too
        scr = _screen(h, f'matchups/{mid}')
        seg = re.search(r'data-seg="lastmu">(.*?)</div>', scr).group(1)
        assert re.findall(r'data-pane="(\w+)"', seg) == ["summary", "win", "flow", "lines", "box"]


def _templates(h):
    return dict(re.findall(r'<template id="(v2-bx-t\d+)">(.*?)</template>', h, re.S))


def test_the_frame_has_a_chip_per_day_and_the_unbanked_ones_are_off(syn):
    p, vm, h = syn
    T = _templates(h)
    ref = re.search(r'data-route="matchups/w9-0".*?class="v2-bx" data-part=\'&quot;(v2-bx-t\d+)&quot;\'', h, re.S).group(1)
    fr = T[ref]
    days = re.findall(r'data-bx-day="([^"]+)"', fr)
    assert days[0] == "week" and len(days) == 8
    refs = re.findall(r"data-bx-day=\"(\d{4}-\d\d-\d\d)\" data-part='&quot;(v2-bx-t\d+)&quot;'( data-fut)?", fr)
    # BX2: the unbanked days are no longer disabled: each is a projected night (dashed, data-fut)
    on = [(d, r) for d, r, fut in refs if not fut]
    assert [d for d, _r in on] == ["2026-11-30", "2026-12-01", "2026-12-02"]
    assert [d for d, _r, fut in refs if fut] == ["2026-12-03", "2026-12-04", "2026-12-05", "2026-12-06"]
    assert fr.count('aria-disabled="true"') == 0
    assert "Through Wed Dec 2" in fr and "Thursday" in fr
    for d, r in on:                                          # each night opens, and is one night
        assert f'data-bx-view="{d}"' in T[r] and "one night" in T[r]
    # the week view carries every card of the mock
    for title in ("Line score", "Matchup MVP", "Team comparison", "Where it’s being won", "Absences",
                  "Lineups", "Box"):
        assert f">{title}</h2>" in fr.replace("&rsquo;", "’"), title


def test_week_seven_of_fourteen_days_is_two_rows_of_seven(I):
    x = bx.week_views(I, 7)[0]
    x14 = dict(x, all_days=x["all_days"] + [f"2026-11-{23 + i}" for i in range(7)])
    tabs = bp.line_tables(x14, x["week"], BF.TEAMS)
    assert len(tabs) == 2 and [len(t["cols"]) for t in tabs] == [7, 7]
    assert tabs[0]["total_head"] == "" and tabs[1]["total_head"] == "Tot" and tabs[0]["title"] == "Days 1–7"
    assert all(c["t"] == "–" for r in tabs[1]["rows"] for c in r["cells"])     # not banked: a dash


def test_the_box_columns_lead_with_fpts_grade_and_plus_minus_and_every_header_has_a_definition(syn):
    p, vm, h = syn
    T = _templates(h)
    fr = next(v for v in T.values() if 'data-bx-day="week"' in v)
    heads = re.findall(r'data-colh="box\|([a-z]+)"', fr)
    assert heads[:4] == ["name", "fpts", "gr", "pm"] and heads[4:15] == [k for k, _l in pbx.COLS[3:]]
    for t, k in set(re.findall(r'data-colh="(box\w*)\|([a-z_]+)"', fr)):
        assert infotips.column(t, k)
    assert pbx.SPAN_ROW == str(len(pbx.COLS) + 1) and pbx.SPAN_CELLS == str(len(pbx.COLS))
    assert ">STARTERS<" in fr.upper() and "Did not play" in fr and "IL slot" in fr
    assert fr.count('data-bx-box="') == 2 and 'data-bx-box="1" hidden' in fr


def test_every_number_in_a_view_is_a_parts_string(syn):
    p, vm, h = syn
    known = set()
    for mp in p["v2"]["box"]["views"].values():
        for v in mp["views"].values():
            known |= set(H.strings(v))
    known |= {k for mp in p["v2"]["box"]["views"].values() for c in mp["chips"] for k in (c["label"], c["sub"])}
    text = " ".join(known) + " " + p["v2"]["box"]["grade_rule"] + " " + " ".join(
        " ".join(v) for v in infotips.TIPS.values())
    for tid, fr in _templates(h).items():
        if "data-bx-view" not in fr:
            continue
        for n in re.findall(r"\d+(?:[.,]\d+)*", PC.visible_text(fr)):
            assert n in text, (tid, n)


def test_the_box_renderer_does_no_arithmetic():
    src = inspect.getsource(pbx)
    for banned in ("round", "float", "sum", "sorted", "max", "min", "int", "abs"):
        assert not re.search(rf"\b{banned}\(", src), f"page_box calls {banned}("
    assert ".sort(" not in pbx.JS and "Math." not in pbx.JS and "parseFloat" not in pbx.JS


# ---------------------------------------------------------------- the week picker

def test_the_picker_lists_this_week_then_every_finished_week_newest_first(syn):
    p, vm, h = syn
    pk = re.search(r'<div class="v2-mw".*?data-mw-past hidden></div>', h, re.S).group(0)
    opts = re.findall(r'data-mw="(\d+)"', pk)
    assert opts == ["11", "10", "9", "8", "7"]                 # BX2: the two upcoming weeks above this week
    assert 'data-mw="9" data-mw-label="Week 9 · Nov 30–Dec 6" data-mw-st="this week" aria-current="true">' in pk
    assert "data-part" not in re.search(r'<a class="v2-mw-opt[^>]*data-mw="9"[^>]*>', pk).group(0)
    for w in ("8", "7"):
        assert re.search(rf"<a class=\"v2-mw-opt[^>]*data-mw=\"{w}\"[^>]*data-part='", pk)
    assert 'data-mw-now' in h                                  # today's list sits in its own block, unchanged


def test_an_earlier_weeks_part_holds_its_cards_and_matchup_pages(syn):
    p, vm, h = syn
    T = _templates(h)
    ref = re.search(r"data-mw=\"7\"[^>]*data-part='&quot;(v2-bx-t\d+)&quot;'", h).group(1)
    part = T[ref]
    assert "Final scores" in part and part.count('class="lh-card v2-mcard" data-last=') == 2     # R1: the card family
    for mid in ("w7-0", "w7-1"):
        scr = _screen(part, f'matchups/{mid}')
        seg = re.search(r'data-seg="pastmu">(.*?)</div>', scr).group(1)
        assert re.findall(r'data-pane="(\w+)"', seg) == ["summary", "win", "flow", "lines", "box"]    # MS1: + Summary
        assert "No Win % chart that week (they start in Week 4)." in scr      # HC1 M15
        assert "No closing line that week." in scr
        assert re.search(r"class=\"v2-bx\" data-part='&quot;v2-bx-t\d+&quot;'", scr)
    lw = T[re.search(r"data-mw=\"8\"[^>]*data-part='&quot;(v2-bx-t\d+)&quot;'", h).group(1)]
    assert "v2-screen" not in lw                                # last week's pages are the page's own


def test_routes_resolve_old_links_work_and_the_script_reads_them(syn):
    p, vm, h = syn
    js = page.script()
    assert "parts[1]==='week'" in js and "window.mwRoute" in js and "window.mwFind(want)" in js
    assert "seen['matchup']=seen['lastmu']=seen['pastmu']=parts[2]" in js
    assert "if(!seg.querySelector('button[data-pane=\"'+key+'\"]')){return;}" in js
    for href in ("matchups/week/7", "matchups/week/9"):
        assert H.dyn_route(href) == "matchups"
    assert H.dyn_route("matchups/w9-0/box") == "matchups/w9-0" and H.dyn_route("matchups/w9-0") == "matchups/w9-0"
    screens = set(re.findall(r'data-route="([^"]+)"', h))
    assert {"matchups/w9-0", "matchups/w8-0", "matchups/w7-0"} <= screens      # w7: inside its week's part
    rt = PC.routes(h)
    assert rt["unresolved"] == []


def test_the_lines_pane_of_a_finished_week(syn):
    p, vm, h = syn
    scr = _screen(h, 'matchups/w8-0')
    pane = plain(re.search(r'data-pane-of="lines".*?</section></div>', scr, re.S).group(0))
    for lab in ("Spread", "Total", "Moneyline", "Win %"):
        assert f'<span class="lh-label">{lab}</span>' in pane
    assert "Marcus covered: won by 158" in pane
    scr1 = _screen(h, 'matchups/w8-1')
    assert "No closing line that week." in re.search(r'data-pane-of="lines".*?</section></div>', scr1, re.S).group(0)
    from modules.hub_v2 import data as v2data
    assert v2data.final_lines(None, None, "a", "b", 1.0, 2.0) == {"rows": [], "note": v2data.NO_CLOSE}


# ---------------------------------------------------------------- published

def test_published_the_box_and_the_weeks_are_parts_and_every_one_opens(tmp_path):
    import test_hub_switch as HS
    p = HS._v2_world(tmp_path)
    rep = PC.check(tmp_path, p, None, tmp_path / "pc" / "publish", now=H.GEN + timedelta(hours=1), pictures=[],
                   terms=H.TERMS)
    assert rep["ok"], rep["problems"]
    b = rep["build"]["box_parts"]
    # a frame per matchup, a part per banked night; BX2: the two upcoming weeks' four
    # matchups (frames) and a part per projected night (this week's 4 left x 2, 2 weeks x 7 x 2)
    assert b["box_parts"] == 6 + 2 * (7 + 7 + 3) + 4 + (2 * 4 + 2 * 7 * 2)
    assert set(b["frames"]) == {f"w{w}-{i}" for w in (7, 8, 9, 10, 11) for i in (0, 1)}
    assert set(b["weeks"]) == {"7", "8", "10", "11"}
    assert b["box_largest"] < publish.LAZY_CAP_BYTES
    assert rep["opened"]["box"] == {"frames": 10, "weeks": 2, "previews": 36, "upcoming": 2}
    shell = (tmp_path / "pc" / "publish" / "index.html").read_text(encoding="utf-8")
    pg = PC.open_page(shell, PC.THROWAWAY_PASSPHRASE)["page"]
    assert "data-bx-view" not in pg and 'data-bx-day="' not in pg        # nothing of the box on the first load


def test_a_failure_in_the_run_is_soft_and_named_for_the_run_row(tmp_path):
    from modules.hub_v2 import data as v2data
    from datetime import date
    p = H.synth_payload()
    del p["v2"]["box"]
    said = []
    v2data.box_soft(tmp_path, p, {"data": None, "week": 9, "team_of": BF.TEAMS, "today": date(2026, 12, 3),
                                  "tz": None}, echo=said.append)
    assert p["v2"]["box"]["error"] and said and said[0].startswith("BOX SCORE FAILED")
    assert any(x.startswith("Box score couldn't update:") for x in v2data.soft_notes(p))
    assert ("box", "views") in v2data.SIDE_KEYS and ("box", "past") in v2data.SIDE_KEYS
    vm = view.build(p, mode="preview", now=H.GEN + timedelta(hours=2))
    h = page.render(vm)
    assert "The box score couldn&#x27;t update on this run" in h or "The box score couldn't update on this run" in h
    assert 'class="v2-mw"' not in h                            # no picker without the weeks


# ---------------------------------------------------------------- names over chips

def test_a_players_name_is_never_ellipsized_and_the_chips_give_way():
    css = page.LAYOUT_CSS + pmk.CSS + page.ps.CSS
    assert ".lh-name{white-space:normal;overflow:visible;text-overflow:clip;overflow-wrap:anywhere}" in css
    for rule in re.findall(r"([^{}]*\.lh-name[^{}]*)\{([^}]*)\}", css):
        assert "ellipsis" not in rule[1], rule
    for sel in (".ar-p .ar-ad", ".ar-p em"):                    # AR1: the move rows
        body = re.search(re.escape(sel) + r"\{([^}]*)\}", css).group(1)
        assert "ellipsis" not in body and "nowrap" not in body, sel
    # the Advice tags carry their short text; the name is marked
    chip = pmk._tagc({"tags": ["O · up to 3 games"]})
    assert 'data-short="O"' in chip and ">O · up to 3 games<" in chip
    js = page.script()
    assert "function nameFit(" in js and "nameFit(target);" in js and "window.namesCut=namesCut" in js
    assert "a player name cut: " in js                         # the 130% check lists them


def test_the_tap_sweep_runs_the_names_check_on_every_state():
    src = (ROOT / "scripts" / "hub_tap_sweep.py").read_text(encoding="utf-8")
    assert "names:names" in src and '"names_cut": nm' in src and "a player name cut: " in src
    assert "'matchups/week/'+o.getAttribute('data-mw')" in src and "['bxday','first']" in src


# ---------------------------------------------------------------- the real logs

@pytest.mark.slow
def test_real_every_box_adds_to_the_matchup_score():
    if not (ROOT / "data" / "player_actuals.json").is_file():
        pytest.skip("no league state here")
    import contextlib
    import io
    with contextlib.redirect_stdout(io.StringIO()):
        from modules.data_loader import load_all_data
        data = load_all_data(ROOT)
    Ir = bx.inputs(ROOT, data)
    from modules.hub_matchups import week_flow
    from datetime import date
    n = 0
    for w in sorted(Ir.S.weeks):
        if Ir.S.weeks[w].start > Ir.last:
            break
        end = min(date.fromisoformat(Ir.S.weeks[w].end), date.fromisoformat(Ir.last))
        fl = week_flow(data, w, end + timedelta(days=1))
        for x in bx.week_views(Ir, w):
            for m in (x["a"], x["b"]):
                T = x["week"]["teams"][m]
                assert sum(p["start"]["fpts"] for p in T["players"].values()) == pytest.approx(
                    float(fl["total"][m]), abs=0.011), (w, m)
                n += 1
            for d, v in x["days"].items():
                assert sum(r["diff"] for r in v["won"]["rows"]) == pytest.approx(v["won"]["diff"], abs=0.02)
    assert n >= 8
