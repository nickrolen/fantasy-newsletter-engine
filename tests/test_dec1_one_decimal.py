"""DEC1 (claude/HANDOFF_DEC1_ONE_DECIMAL_2026-12-18.md; Nick 12-17: "every single number presented on
both the hub and the newsletter should have one decimal point. FP, percents, all of it, everywhere"):
every measured number has one decimal on the hub, in the newsletter and in the GM; counts, records,
ranks, dates, American odds and money stay as they are; "favourite" is "favorite" in what a reader sees.

    1. the formats (modules/hub_v2/text.py, once each) and the retired whole ones
    2. recounts: Home's matchup card, a Box score, Team > Stats, League > Standings: every printed
       number is its source value rounded once to one decimal
    3. the newsletter: the report's tables, the figures, the prompts, the claim check, hub_matchups
    4. the GM: the prompt's rule (the cards' formatter: deploy/gm-worker/test/dec1.test.js)
    5. "favorite"
    6. the source pins: no whole print of a measured number left in the hub's modules
The audit over the whole made-up hub is test_r4_rules_audit.py's "whole" check."""
import json
import re
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT / "tests"), str(ROOT), str(ROOT / "scripts")]

from modules.hub_v2 import text as T                     # noqa: E402

MINUS, UP, DOWN = "\u2212", "\u25b2", "\u25bc"


# =============================================================================
# 1. the formats
# =============================================================================

def test_the_one_decimal_formats():
    assert [T.num1(x) for x in (1756, 1756.04, -12.46, 0.04, -0.04, 1e6)] == \
        ["1,756.0", "1,756.0", f"{MINUS}12.5", "0.0", "0.0", "1,000,000.0"]
    assert [T.signed1(x) for x in (51, -181.53, 0.04, -0.04)] == ["+51.0", f"{MINUS}181.5", "0.0", "0.0"]
    assert [T.share1(x) for x in (64, 0.4, 100, -16.04)] == ["64.0%", "0.4%", "100.0%", f"{MINUS}16.0%"]
    assert [T.pct_signed1(x) for x in (2, -0.44, 0.01)] == ["+2.0%", f"{MINUS}0.4%", "0.0%"]
    assert T.pct_move1(3.25) == (f"{UP} 3.2", "up") and T.pct_move1(-1) == (f"{DOWN} 1.0", "down")
    assert T.pct_move1(0.04) == ("", "flat")
    # the rounding every one-decimal print already used (Python's: an exact tie goes to even)
    assert (T.num1(43.25), T.num1(43.75), T.num1(2.675)) == ("43.2", "43.8", "2.7")
    # a sum's float drift is taken off: 866.55 summed night by night prints as the line's own 866.55
    assert T.num1(sum([300.1, 266.2, 300.25])) == T.num1(866.55) == "866.5"
    # a difference beside its parts is the printed parts' (12-16's rule)
    assert T.printed1(738.94) == 738.9 and T.diff1(738.94, 582.06) == "+156.8"
    with pytest.raises(T.NotAString):
        T.num1(None)


def test_the_whole_formats_are_retired():
    for gone in ("pct0", "pct_move", "pct_signed"):
        assert not hasattr(T, gone), gone
    src = "".join(p.read_text(encoding="utf-8") for p in (ROOT / "modules" / "hub_v2").glob("*.py"))
    assert not re.search(r"\bpct0\(|\bpct_move\(|\bpct_signed\(", src)


# =============================================================================
# 2. recounts
# =============================================================================

def _line():
    """A made-up live line (simulator_betting's keys)."""
    return {"completed_dates": ["2026-12-14", "2026-12-15"], "remaining_dates": ["2026-12-16"] * 5, "lines": [
        {"manager_a": "Marcus", "manager_b": "Tyler", "team_name_a": "Glass Cannons", "team_name_b": "Zone Defense",
         "spread_a": -181.5, "spread_b": 181.5, "banked_a": 804.55, "banked_b": 760.04, "projected_final_a": 1755.96,
         "projected_final_b": 1574.46, "win_prob_a": 88.21, "win_prob_b": 11.79, "over_under": 3330.42,
         "moneyline_a": -748, "moneyline_b": 748}]}


def test_recount_homes_matchup_card():
    """Nick 12-17's card: "804" in the big score and "804.5" under it, "51 vs proj", "proj 1,756",
    "Spread Garrett −182", "Total 3,330". Every one is its value rounded once to one decimal now."""
    from modules import hub_state
    ln = _line()["lines"][0]
    c = hub_state.build_matchups(_line())["cards"][0]
    assert (c["a"]["now"], c["b"]["now"]) == (T.num1(ln["banked_a"]), T.num1(ln["banked_b"])) == ("804.5", "760.0")
    assert (c["a"]["proj"], c["b"]["proj"]) == ("1,756.0", "1,574.5")
    assert c["spread"] == f"Marcus {MINUS}181.5" and c["total"] == "3,330.4"
    assert c["moneyline"] == f"{MINUS}748 / +748"                              # American odds stay whole
    from modules import vs_proj as vp
    pill = vp.pill({"diff": 51.04, "points": 804.55, "proj": 753.51, "starts": 21, "left_out": []}, "Glass Cannons")
    assert pill["text"] == f"{UP} 51.0 vs proj" and pill["tip"]["b"].startswith("+51.0: 804.5 points in 21 starts")


def test_recount_a_box_score():
    import hub_v2_box_fixture as BF
    from modules import box_score as bx
    from modules.hub_v2 import box_parts as bp
    I = BF.inputs()
    values = dict(zip(BF.ORDER, BF.VALUES))
    n = 0
    for x in bx.week_views(I, 8):
        for vw in (x.get("days") or {}).values():
            if vw is None:
                continue
            a, b = vw["a"], vw["b"]
            rows = {r["key"]: r for r in bp.cmp_rows(vw, values)}
            for k, src in (("points_for", lambda m: vw["teams"][m]["score"]),
                           ("points_lost", lambda m: vw["teams"][m]["counts"].points_lost),
                           ("bench_points", lambda m: vw["teams"][m]["counts"].bench_points)):
                assert (rows[k]["a"], rows[k]["b"]) == (T.num1(src(a)), T.num1(src(b))), k
                n += 1
            assert rows["starts"]["a"] == str(vw["teams"][a]["counts"].starts)          # a count stays whole
            assert re.fullmatch(r"\d+", rows["REB"]["a"])                                # the NBA's own counts
    assert n > 10


def test_recount_team_stats():
    import hub_v2_tstats_fixture as TF
    from modules.hub_v2 import team_stats_parts as P
    st = TF.season_stats(TF.CUR, True)
    parts = P.build({TF.CUR: st}, TF.title_odds())
    unit = {s.key: s.unit for s in P.ts.STATS}
    n = 0
    for m in st["managers"]:
        for chip, rows in parts["teams"][(TF.CUR, m)]["chips"].items():
            for r in rows:
                v = st["values"][m].get(r.get("key"))
                if chip == "summary" or r.get("why_not") or v is None:
                    continue
                u = unit.get(r["key"])
                want = {"pts": T.num1, "n1": T.num1, "pts_signed": T.signed1, "wins": T.num1,
                        "wins_signed": T.signed1, "rate": lambda x: T.share1(100 * x),
                        "signed": lambda x: T.pct_signed1(100 * x), "n": lambda x: f"{int(x):,}"}.get(u)
                if want is None:
                    continue
                assert r["value"] == want(v), (m, r["key"], r["value"])
                n += 1
    assert n > 40


def test_recount_league_standings():
    import test_hub_v2 as T2
    import hub_v2_league_fixture as LF
    from modules.hub_v2 import league as L
    inp = LF.inputs(T2.synth_payload())
    lg, _hist = L.build(inp)
    reg = inp["reg_weeks"]
    for r in lg["standings"]["rows"]:
        weeks = [e for e in (inp["weekly_scores"] or {}).get(r["m"], []) if int(e["week"]) <= reg]
        if weeks:
            assert r["pf"] == T.num1(sum(float(e["score"]) for e in weeks)), r["m"]
        assert re.fullmatch(r"\d{1,3}(?:,\d{3})*\.\d", r["pf"]) and re.fullmatch(r"\d+-\d+(?:-\d+)?", r["record"])


# =============================================================================
# 3. the newsletter
# =============================================================================

def test_the_reports_tables_and_the_figures_print_one_decimal():
    src = (ROOT / "scripts" / "format_stats_report.py").read_text(encoding="utf-8")
    # two decimals only for the trade finder's fit score (an index, not a measured number)
    assert [l.strip() for l in src.splitlines() if re.search(r":\+?,?\.2f\}", l)] == \
        ["lines.append(f\"   - Fit score: {t.get('fit_score', 0):.2f}\")   # an index (0-1), not a measured number: DEC1 leaves it"]


def test_the_figures_formats():
    from modules import nl_figures as nf
    assert (nf.pts(1702.25), nf.p1(3), nf.signed(-0.04), nf.signed(12)) == ("1,702.2", "3.0", "0.0", "+12.0")
    assert nf._num_text(8) == "8" and nf._num_text(60.0) == "60.0" and nf._num_text(75.55) == "75.5"


def test_the_prompts_ask_for_one_decimal():
    for rel in ("templates/NEWSLETTER_PROMPTS.md", "templates/newsletter_template.md", "templates/VOICE.md"):
        t = (ROOT / rel).read_text(encoding="utf-8")
        assert "one decimal" in t.lower(), rel
    from modules import auto_newsletter as an
    assert "one decimal" in an.EDITOR_INSTRUCTION
    assert "97.35" not in (ROOT / "templates/newsletter_template.md").read_text(encoding="utf-8")


def _claim(report: dict, draft: str) -> list:
    from modules import claim_check as cc
    vocab = cc.Vocabulary(["Marcus", "Tyler"], {"Marcus": "Glass Cannons", "Tyler": "Zone Defense"}, {},
                          ["Alder Dunmore"])
    pool = cc.build_pool(vocab, [("stats_report_week9.json", report)], [])
    return [f for f in cc.check(draft, pool, vocab, {}) if f.kind == "unsupported_number"]


def test_the_claim_check_takes_one_decimal_against_the_reports_values():
    rep = {"matchups": [{"manager_a": "Marcus", "manager_b": "Tyler", "score_a": 1702.35, "score_b": 1544.08,
                         "margin": 158.27, "starts_a": 41}],
           "players": [{"player_name": "Alder Dunmore", "manager": "Marcus", "fp": 166.35, "games": 4}]}
    ok = ("Marcus beat Tyler 1,702.4 to 1,544.1, a 158.3-point win.\n\n"
          "Alder Dunmore (166.4 FP over 4 games) carried Marcus.")
    assert _claim(rep, ok) == []
    old = ("Marcus beat Tyler 1,702.35 to 1,544.08, a 158.27-point win.\n\n"
           "Alder Dunmore (166.35 FP over 4 games) carried Marcus.")
    assert _claim(rep, old) == []                                              # the old issues' two decimals too
    bad = _claim(rep, "Marcus beat Tyler 1,709.4 to 1,544.1.")
    assert [f.token for f in bad] == ["1,709.4"]                               # a slipped digit is still caught


def test_hub_matchups_reads_whole_and_one_decimal_issues():
    from modules import hub_matchups as hm
    head = ["Team", "Spread", "Total", "Moneyline"]
    old = [head, ["Glass Cannons", "-111", "o3200", "-205"], ["Zone Defense", "+111", "u3200", "+205"]]
    new = [head, ["Glass Cannons", "-111.0", "o3,200.4", "-205"], ["Zone Defense", "+111.0", "u3,200.4", "+205"]]
    assert hm.newsletter_line(old) == "Glass Cannons -111 / -205, O/U 3200"
    assert hm.newsletter_line(new) == "Glass Cannons -111.0 / -205, O/U 3,200.4"
    assert hm._signed(3.04) == "up 3.0 points" and hm._signed(-1.0) == "down 1.0 point"


# =============================================================================
# 4. the GM
# =============================================================================

def test_the_gms_prompt_carries_the_rule():
    js = (ROOT / "deploy" / "gm-worker" / "src" / "prompt.js").read_text(encoding="utf-8")
    general = js[js.index("export const GENERAL"):]
    assert "Write every measured number with one decimal" in general
    assert (ROOT / "deploy" / "gm-worker" / "public" / "numfmt.js").is_file()


# =============================================================================
# 5. "favorite"
# =============================================================================

def test_favorite_not_favourite_in_what_a_reader_sees():
    """Nick 12-17: "switch to favorite". Identifiers and stored keys keep their spelling (the result lists
    them): awards' favourite* keys, nightly's run record, nl_figures' figure fields, backtest_summary.json."""
    for rel in ("templates/VOICE.md", "templates/NEWSLETTER_PROMPTS.md", "templates/newsletter_template.md",
                "modules/hub_v2/infotips.py"):
        assert "favourite" not in (ROOT / rel).read_text(encoding="utf-8").lower(), rel
    strings = re.compile(r"(?<![\w_])f?\"[^\"\n]*favourite[^\"\n]*\"")
    for rel in ("modules/awards.py", "modules/hub_v2/data.py", "modules/nl_figures.py", "modules/season_log.py",
                "modules/standing_threads.py", "modules/calibration_log.py", "scripts/backtest_report.py"):
        hits = [m.group(0) for m in strings.finditer((ROOT / rel).read_text(encoding="utf-8"))
                if not re.search(r"\"(?:new_|last_)?favourite(?:_\w+)?\"|\[\"favourite|'favourite|favourite_", m.group(0))]
        assert not hits, (rel, hits)


# =============================================================================
# 6. the source pins
# =============================================================================

# the hub's last ".0f": CSS widths and heights (never printed), a definition's grade cut-offs, and the
# pickups chart's count ticks
WHOLE_OK = {
    ("data.py", 'n["ha"] = f"{100.0 * max(0.0, n[\'a\']) / top:.0f}%" if n["a"] is not None else "0%"'),
    ("data.py", 'n["hb"] = f"{100.0 * max(0.0, n[\'b\']) / top:.0f}%" if n["b"] is not None else "0%"'),
    ("box_parts.py", '"wa": f"{wa:.0f}%", "wb": f"{100 - round(wa):.0f}%", "hi": hi})'),
    ("box_parts.py", "bits.append(f\"{g} from {'+' if cut > 0 else MINUS if cut < 0 else ''}{abs(100 * cut):.0f}%\")"),
    ("manager.py", 'lambda v: f"{v:.0f}", signed=False,'),
    ("players.py", 't["w"] = f"{float(g[\'percentile\']):.0f}%"'),
}


def test_no_whole_print_of_a_measured_number_is_left_in_the_hub():
    found = set()
    for p in sorted((ROOT / "modules" / "hub_v2").glob("*.py")):
        for line in p.read_text(encoding="utf-8").splitlines():
            if re.search(r":[+,]?\.0f\}", line):
                found.add((p.name, line.strip()))
    assert found == WHOLE_OK, sorted(found - WHOLE_OK)
    for rel in ("modules/hub_state.py", "modules/hub_charts.py", "modules/vs_proj.py", "modules/keepability_v3.py",
                "modules/mvp_odds.py", "modules/grades.py", "modules/nl_figures.py", "modules/nl_svg.py"):
        t = (ROOT / rel).read_text(encoding="utf-8")
        assert not re.search(r":[+,]?\.0f\}|int\(math\.floor\(100", t), rel
