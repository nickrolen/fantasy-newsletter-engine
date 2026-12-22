"""MC1 (12-02): the matchup card as a scoreboard, with "vs proj"
(claude/HANDOFF_MC1_MATCHUP_CARD_2026-12-02.md). Synthetic: the made-up
league (tests/test_hub_v2.py) and its box score (tests/hub_v2_box_fixture.py,
week 9 banked through Wed 12-02). No real name anywhere."""

import copy
import inspect
import json
import math
import re
from datetime import datetime, timedelta, timezone

import pytest

import hub_v2_box_fixture as BF
import test_hub_v2 as H
from modules import box_score as bx
from modules import vs_proj as vp
from modules.hub_v2 import data as v2data, page, tokens

UP, DOWN, MINUS = "\u25b2", "\u25bc", "\u2212"


@pytest.fixture(scope="module")
def week9():
    """(Inputs, the week-9 views) of the synthetic box score."""
    I = BF.inputs()
    return I, bx.week_views(I, 9)


def _starts_from_rows(I, m, days):
    """An independent count from team_stats' rows: (starts, points) of the
    games m's players played in a starting seat on `days`."""
    rs = [r for r in I.S.rows if r.manager == m and r.date in days and not r.il and r.had_game
          and not r.is_injured and r.starter]
    return len(rs), math.fsum(r.fp for r in rs)


# =============================================================================
# vs proj: the one definition
# =============================================================================

def test_vs_proj_counts_the_started_games_only(week9):
    I, xs = week9
    for x in xs:
        for m in (x["a"], x["b"]):
            T = x["week"]["teams"][m]
            v = vp.team(T, I.projection)
            n, pts = _starts_from_rows(I, m, x["banked"])
            assert v["starts"] == n and v["left_out"] == []
            assert v["points"] == pytest.approx(pts, abs=0.011) == pytest.approx(T["score"], abs=0.011)
            # the sum equals the per-player rows, each its points minus projection x starts
            for r in v["rows"]:
                assert r["diff"] == pytest.approx(r["points"] - I.projection(r["name"]) * r["starts"])
            assert v["diff"] == pytest.approx(math.fsum(r["diff"] for r in v["rows"]))
            assert v["diff"] == pytest.approx(v["points"] - v["proj"])


def test_a_missed_game_adds_nothing(week9):
    """Dana Wing missed Tue 12-01 (is_injured): that night's vs proj has no row
    for him, and his week counts only the games he played."""
    I, xs = week9
    x = next(x for x in xs if "Dana" in (x["a"], x["b"]))
    day = x["days"]["2026-12-01"]
    T = day["teams"]["Dana"]
    assert T["players"]["Dana Wing"]["missed_dates"] == ["2026-12-01"]
    v = vp.team(T, I.projection)
    assert "Dana Wing" not in {r["name"] for r in v["rows"]}
    n, pts = _starts_from_rows(I, "Dana", ["2026-12-01"])
    assert v["starts"] == n and v["points"] == pytest.approx(pts, abs=0.011)
    wk = vp.team(x["week"]["teams"]["Dana"], I.projection)
    wing = next(r for r in wk["rows"] if r["name"] == "Dana Wing")
    assert wing["starts"] == len(x["week"]["teams"]["Dana"]["players"]["Dana Wing"]["start"]["dates"])
    assert "2026-12-01" not in x["week"]["teams"]["Dana"]["players"]["Dana Wing"]["start"]["dates"]


def test_empty_seats_add_nothing(week9):
    """Every night some starting seats are idle (the player's team doesn't
    play): the starts counted are fewer than 10 a night, and no projection is
    charged for the idle seats."""
    I, xs = week9
    x = xs[0]
    for m in (x["a"], x["b"]):
        v = vp.team(x["week"]["teams"][m], I.projection)
        assert v["starts"] < 10 * len(x["banked"])
        assert v["proj"] == pytest.approx(math.fsum(I.projection(r["name"]) * r["starts"] for r in v["rows"]))


def test_a_starter_with_no_first_tip_projection_is_left_out_and_named(week9):
    I, xs = week9
    x = xs[0]
    T = x["week"]["teams"]["Marcus"]
    full = vp.team(T, I.projection)
    gone = full["rows"][0]["name"]
    zero = full["rows"][1]["name"]
    proj = lambda n: None if n == gone else 0.0 if n == zero else I.projection(n)
    v = vp.team(T, proj)
    assert {e["name"] for e in v["left_out"]} == {gone, zero}
    assert gone not in {r["name"] for r in v["rows"]}
    kept = [r for r in full["rows"] if r["name"] not in (gone, zero)]
    assert v["diff"] == pytest.approx(math.fsum(r["diff"] for r in kept))
    assert v["starts"] == sum(r["starts"] for r in kept)
    p = vp.pill(v, "Glass Cannons")
    assert p["tip"]["f"].startswith("Not counted (no projection at the first tip): ") and gone in p["tip"]["f"]


def _v(diff, points=100.0, starts=4, left=()):
    return {"diff": diff, "points": points, "proj": points - diff, "starts": starts, "rows": [],
            "left_out": list(left)}


def test_the_pill_up_down_and_even():
    up = vp.pill(_v(41.34), "Glass Cannons")
    assert up["dir"] == "up" and up["text"] == f"{UP} 41.3 vs proj"
    assert up["tip"] == {"h": "Glass Cannons \u00b7 vs proj",
                         "b": "+41.3: 100.0 points in 4 starts, projected 58.7", "f": ""}
    dn = vp.pill(_v(-12.5, points=1234.5), "Zone Defense")
    assert dn["dir"] == "down" and dn["text"] == f"{DOWN} 12.5 vs proj"        # DEC1: one decimal
    assert dn["tip"]["b"] == f"{MINUS}12.5: 1,234.5 points in 4 starts, projected 1,247.0"
    ev = vp.pill(_v(0.04), "Zone Defense")                                  # DEC1: even only when it prints 0.0
    assert ev["dir"] == "even" and ev["text"] == "even with proj" and ev["tip"]["b"].startswith("0.0:")
    assert vp.pill(_v(0.4), "x")["text"] == f"{UP} 0.4 vs proj" and vp.pill(_v(-0.49), "x")["dir"] == "down"
    one = vp.pill(_v(3.0, points=30.0, starts=1), "x")
    assert "in 1 start," in one["tip"]["b"]
    none = vp.pill(_v(0.0, points=0.0, starts=0), "x")
    assert none["dir"] == "even" and none["tip"]["b"] == "No starts yet this week"


def test_tip_projection_reads_the_first_tip_playerlist_through_the_one_resolver(tmp_path, monkeypatch):
    """The projections are playerlist_at_tip's file (not data.playerlist), names
    resolved through PlayerIndex (an accent, a first initial), 0 is no projection."""
    import pandas as pd
    from modules import closing_line, price_lock
    from modules.data_loader import FantasyData
    f = tmp_path / "PLAYERLIST_week09.xlsx"
    pd.DataFrame([{"player_name": "Marko \u0160ari\u0107", "player_nba_team": "AAA", "player_position(s)": "C",
                   "player_total_proj_FP": 500.0, "player_proj_GP": 10, "projectedFPPG": 50.0},
                  {"player_name": "T. Longname-Smith", "player_nba_team": "BBB", "player_position(s)": "PG",
                   "player_total_proj_FP": 450.0, "player_proj_GP": 10, "projectedFPPG": 45.0},
                  {"player_name": "Zero Guy", "player_nba_team": "CCC", "player_position(s)": "SF",
                   "player_total_proj_FP": 0.0, "player_proj_GP": 0, "projectedFPPG": 0.0}]).to_excel(f, index=False)
    tip = datetime(2026, 11, 30, 16, 0, tzinfo=timezone(timedelta(hours=-8)))
    seen = {}

    def at_tip(base, week, first):
        seen.update(week=week, first=first)
        return {"path": f, "rel": "config/snapshots/pretip/PLAYERLIST_week09.xlsx", "fetched_at": tip - timedelta(hours=1),
                "source": "pretip copy"}
    monkeypatch.setattr(closing_line, "playerlist_at_tip", at_tip)
    monkeypatch.setattr(price_lock, "first_tip", lambda d, s=None: tip)
    data = FantasyData()
    data.schedule = {"weeks": [{"week": 9, "start_date": "2026-11-30"}]}
    data.playerlist = pd.DataFrame({"player_name": ["Marko Saric"], "projectedFPPG": [99.0]})   # the live file: unused
    proj, src = vp.tip_projection(tmp_path, data, 9)
    assert seen == {"week": 9, "first": tip}
    assert proj("Marko Saric") == 50.0 and proj("Tyrell Longname-Smith") == 45.0
    assert proj("Nobody Here") is None
    assert src["file"].endswith("PLAYERLIST_week09.xlsx") and src["first_tip"] == tip.isoformat()
    assert data.get_player_projection("Marko Saric") == 99.0                         # data itself untouched
    v = vp.team({"players": {"Zero Guy": {"name": "Zero Guy", "start": {"g": 2, "fpts": 40.0}}}}, proj)
    assert v["left_out"] == [{"name": "Zero Guy", "starts": 2, "points": 40.0}] and v["starts"] == 0


def test_no_first_tip_playerlist_leaves_every_pill_out_softly(week9, monkeypatch):
    from modules import closing_line
    import dataclasses
    I, xs = week9

    def refuse(base, data, week):
        raise closing_line.ClosingRefused("data/PLAYERLIST.xlsx was fetched after Monday's first tip, and there "
                                          "is no pre-tip copy")
    monkeypatch.setattr(vp, "tip_projection", refuse)
    J = dataclasses.replace(I, week_projection=vp.week_projections(None, None, I.projection), _weeks={})
    tipped, xs = xs, bx.week_views(J, 9)                  # HL1: the Box score goes on, on the baseline
    assert all(x["week"]["teams"][x["a"]]["vsp"]["starts"] for x in xs)
    v2 = {"matchups": [{"id": f"w9-{i}", "a": x["a"], "b": x["b"], "vsp": None} for i, x in enumerate(xs)]}
    raw = {f"w9-{i}": x for i, x in enumerate(xs)}
    said = []
    v2data.vsp_soft(None, v2, raw, {"team_of": BF.TEAMS, "week": 9}, echo=said.append)
    assert all(mu["vsp"] is None for mu in v2["matchups"])
    assert v2["vsp_error"].startswith("V2Error: ClosingRefused: data/PLAYERLIST.xlsx")
    assert said and said[0].startswith("VS PROJ FAILED")
    notes = v2data.soft_notes({"v2": v2})
    assert any(n.startswith("The matchup cards' vs proj couldn't update: V2Error: ClosingRefused") for n in notes)
    # with the projections, every matchup gets both pills; before the week's first night, none
    xs = tipped
    raw = {f"w9-{i}": x for i, x in enumerate(xs)}
    v2data.vsp_soft(None, v2, raw, {"team_of": BF.TEAMS, "week": 9})
    assert v2["vsp_error"] is None and all(set(mu["vsp"]) == {"a", "b"} for mu in v2["matchups"])
    assert v2["matchups"][0]["vsp"]["a"] == vp.pill(vp.team(xs[0]["week"]["teams"][xs[0]["a"]], I.projection),
                                                    xs[0]["a"])       # R4: the manager, not his team
    before = {k: dict(x, week=None) for k, x in raw.items()}
    v2data.vsp_soft(None, v2, before, {"team_of": BF.TEAMS, "week": 9})
    assert v2["vsp_error"] is None and all(mu["vsp"] is None for mu in v2["matchups"])


# =============================================================================
# the day line and the win labels (hub_v2/data)
# =============================================================================

def test_the_day_line():
    assert v2data.day_line({"completed_dates": ["a", "b"], "remaining_dates": list("cdefghijklmn")}) == \
        ("2 of 14 days played", False)
    assert v2data.day_line({"completed_dates": [], "remaining_dates": list("abcdefg")}) == ("0 of 7 days played", False)
    assert v2data.day_line({"completed_dates": list("abcdefg"), "remaining_dates": []}) == ("Final", True)
    assert v2data.day_line({"completed_dates": [], "remaining_dates": []}) == ("No game days this week", False)


def test_the_win_labels():
    # R1 (rules A.1, A.2; Nick 12-12 "Names are good"): each manager's win chance, one decimal (Nick 12-16)
    c = {"a": {"win": "77.7%", "manager": "Dana"}, "b": {"win": "22.3%", "manager": "Jordan"}}
    ln = {"win_prob_a": 77.7, "win_prob_b": 22.3, "banked_a": 514.05, "banked_b": 486.0}
    assert v2data.win_labels(c, ln, False) == {"a": "Dana 77.7%", "b": "Jordan 22.3%"}
    assert v2data.win_labels(c, dict(ln, win_prob_a=40.0, win_prob_b=60.0), False) == {"a": "Dana 40.0%",
                                                                                        "b": "Jordan 60.0%"}
    assert v2data.win_labels(c, dict(ln, win_prob_a=50.0, win_prob_b=50.0), False) == {"a": "Dana 50.0%",
                                                                                        "b": "Jordan 50.0%"}
    assert v2data.win_labels(c, dict(ln, win_prob_a=99.6, win_prob_b=0.4), False) == {"a": "Dana 99.6%",
                                                                                       "b": "Jordan 0.4%"}
    assert v2data.win_labels(c, dict(ln, win_prob_a=99.96, win_prob_b=0.04), False) == {"a": "Dana >99.9%",
                                                                                         "b": "Jordan <0.1%"}
    assert v2data.win_labels(c, ln, True) == {"a": "Won", "b": "Lost"}
    assert v2data.win_labels(c, dict(ln, banked_a=1.0), True) == {"a": "Lost", "b": "Won"}
    assert v2data.win_labels(c, dict(ln, banked_a=486.0), True) == {"a": "Tied", "b": "Tied"}


# =============================================================================
# the card
# =============================================================================

def _cards(h: str) -> list:
    return re.findall(r'<div class="lh-card v2-mcard" data-matchup="[^"]+"[^>]*>.*?</span></span></div>', h, re.S)


def _matchup_sections(h: str) -> list:
    return re.findall(r'<section class="v2-sec"(?: data-section="matchups")?>(<div class="lh-sechead">'
                      r'<h2 class="lh-eyebrow">This week\'s matchups</h2>.*?)</section>', h, re.S)


@pytest.fixture(scope="module")
def syn():
    return H.synth_payload()


def test_the_scoreboard(syn):
    h = H.render(copy.deepcopy(syn))
    cards = _cards(h)
    assert len(cards) == 4                                            # Home and Matchups, two each
    for c, mu in zip(cards, syn["v2"]["matchups"] * 2):
        sa, sb = re.findall(r'<span class="v2-mc-t (lh-t-[a-z]+)"><span class="lh-dsp v2-mc-score">([^<]+)</span>', c)
        assert sa[0] == "lh-t-" + H.SLOTS[mu["a"]] and sb[0] == "lh-t-" + H.SLOTS[mu["b"]]
        # "VS" between the two scores; the pill and "proj" under each
        assert c.index("v2-mc-score") < c.index('class="v2-mc-vs"') < c.rindex("v2-mc-score")
        assert c.count('class="v2-mc-pill v2-mc-pill--') == 2 and c.count("v2-mc-proj") == 2
        for s in ("a", "b"):
            v = mu["vsp"][s]
            assert f'v2-mc-pill--{v["dir"]} v2-tap"' in c and f'>{v["text"]}</button>' in c
            assert f'data-tip-b="{v["tip"]["b"]}"' in c
        # the win labels small under the bar, then the day line, then the lines row; no big win %
        assert "lh-mrow__win" not in c
        i = [c.index(k) for k in ("lh-winbar", "v2-mc-wlab", "v2-mc-day", "lh-tiles3", "v2-mfoot")]
        assert i == sorted(i)
        assert f'>{mu["wlab"]["a"]}</span>' in c and f'>{mu["wlab"]["b"]}</span>' in c
        assert '<span class="v2-mc-day">3 of 7 days played</span>' in c
        assert [x for x in re.findall(r'<span class="lh-label">([^<]+)</span>', c)] == ["Spread", "Total", "Moneyline"]
        assert '<a class="v2-mc-link" href="#/matchups/' in c and "Details &rsaquo;" in c
    css = page.LAYOUT_CSS
    assert re.search(r"\.v2-mc-score\{[^}]*color:var\(--team\)", css)
    assert re.search(r"\.v2-mc-score\{[^}]*font-size:var\(--type-display-hero-size\)", css)      # HL1: one size up
    assert re.search(r"\.v2-mc-vs\{[^}]*font-family:var\(--font-sans\)[^}]*font-weight:800[^}]*letter-spacing", css)
    assert re.search(r"\.v2-mc-wlab\{[^}]*font-size:var\(--type-meta-size\)", css)
    assert re.search(r"\.v2-mc-day\{[^}]*color:var\(--ink-3\)", css)
    # the section header: no "N of M game days played" (each card says it); vs proj's InfoTip there
    secs = _matchup_sections(h)
    assert len(secs) == 2
    for s in secs:
        assert "game days played" not in s.split("</div>")[0] and 'aria-label="What vs proj means"' in s


def test_before_the_week_no_pill_day_0_scores_0(syn):
    p = copy.deepcopy(syn)
    for c in p["matchups"]["cards"]:
        c["a"]["now"] = c["b"]["now"] = "0"
    for mu in p["v2"]["matchups"]:
        mu.update(day="0 of 7 days played", vsp=None)
    h = H.render(p)
    for c in _cards(h):
        assert "v2-mc-pill" not in c and '<span class="v2-mc-day">0 of 7 days played</span>' in c
        assert c.count('<span class="lh-dsp v2-mc-score">0</span>') == 2
    assert "What vs proj means" not in h                               # no pill, no InfoTip for it


def test_a_final_week_won_lost_final_and_the_pill_stays(syn):
    p = copy.deepcopy(syn)
    for mu in p["v2"]["matchups"]:
        mu.update(day="Final", wlab={"a": "Won", "b": "Lost"})
    h = H.render(p)
    for c in _cards(h):
        assert '<span class="v2-mc-day">Final</span>' in c and ">Won</span>" in c and ">Lost</span>" in c
        assert c.count('class="v2-mc-pill ') == 2


def test_the_page_rules_on_the_card(syn):
    h = H.render(copy.deepcopy(syn))
    doc = "<body>" + "".join(_cards(h)) + "</body>"
    assert not H.tap_violations(doc), H.tap_violations(doc)[:3]
    assert "v2-mc-link" in page.TAP_CLASSES
    css = page.LAYOUT_CSS
    for rule in re.findall(r"([^{}]*\.v2-mc[^{}]*)\{([^}]*)\}", css):
        assert "ellipsis" not in rule[1] and "nowrap" not in rule[1] or "pill" in rule[0], rule
    assert re.search(r"\n\.lh-mrow__name\{white-space:normal;overflow-wrap:anywhere", css)
    vals = tokens.values()
    for name in set(re.findall(r"var\(--([a-z0-9-]+)", css)):
        assert name in vals or name in ("team", "team-tint", "team-ink", "g", "g-tint", "s", "n", "y"), name


def _lum(hx):
    r, g, b = (int(hx[i:i + 2], 16) / 255 for i in (1, 3, 5))
    f = lambda c: c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4
    return 0.2126 * f(r) + 0.7152 * f(g) + 0.0722 * f(b)


def _ratio(x, y):
    a, b = sorted((_lum(x), _lum(y)), reverse=True)
    return (a + 0.05) / (b + 0.05)


def _mix(hx, p, base):
    return "#" + "".join("%02x" % round(int(hx[i:i + 2], 16) * p + int(base[i:i + 2], 16) * (1 - p)) for i in (1, 3, 5))


def test_contrast_on_every_team_colour_and_the_pills():
    v = tokens.values()
    for slot in ("blue", "orange", "teal", "plum"):
        # the score (large) and the win labels (12 px, 800): AA for normal text, so large text too
        assert _ratio(v[f"team-{slot}"], v["surface"]) >= 4.5, slot
    css = page.LAYOUT_CSS
    for k in ("up", "down"):
        m = re.search(rf"\.v2-mc-pill--{k}\{{color:var\(--{k}\);background:color-mix\(in srgb,var\(--{k}\) (\d+)%,"
                      r"var\(--surface\)\)\}", css)
        assert m, k
        assert _ratio(v[k], _mix(v[k], int(m.group(1)) / 100, v["surface"])) >= 4.5, k
        assert _ratio(v[k], v["surface-sunken"]) >= 4.5, k              # without color-mix: the plain fill
    assert _ratio(v["ink-3"], v["surface-sunken"]) >= 4.5                # "even with proj"


def test_the_renderer_does_no_arithmetic_on_the_card():
    src = inspect.getsource(page._matchup_card) + inspect.getsource(page._mc_head)
    for banned in ("round", "float", "sum(", "sorted", "max(", "min(", "int(", " - ", " + 1"):
        assert banned not in src, banned


def test_the_publish_check_passes_on_a_synthetic_preview(tmp_path, syn):
    from modules.hub_v2 import publish_check as PC
    p = copy.deepcopy(syn)
    e = H._archive(tmp_path)
    p["v2"]["issue"]["file"] = e["enc"]
    nl = p["newsletter"]
    nl["archive"] = []
    if nl.get("current"):
        nl["current"] = dict(nl["current"], file=e["enc"])
    rep = PC.check(tmp_path, p, None, tmp_path / "chk", now=H.GEN, terms=H.TERMS, keep_shown=True)
    # this harness publishes no card index and no issue key (as FO1's and PC1's own checks): those two only
    harness = ("the payload lists cards and the bundle has no card index", "the page opens issue ")
    assert not [x for x in rep["problems"] if not x.startswith(harness)], rep["problems"]
    shown = {k: v for k, v in rep["shown"].items() if "v2-mc-pill" in v}
    assert shown and PC.champion_audit(shown) == []


# =============================================================================
# one definition: where vs proj comes from
# =============================================================================

def test_vs_proj_is_computed_once_and_from_the_closing_lines_input():
    from pathlib import Path
    root = Path(__file__).resolve().parents[1]
    src = (root / "modules" / "vs_proj.py").read_text(encoding="utf-8")
    assert "closing_line.playerlist_at_tip(" in src and "get_player_projection" in src
    # HL1: one sum for the card and the Box score: box_score.view makes it, week_pills prints it
    d = inspect.getsource(v2data.week_pills)
    assert "vp.pill(v[\"teams\"][x[s]][\"vsp\"]" in d and "week_pills(x)" in inspect.getsource(v2data.vsp_soft)
    assert "vs_proj.team({\"players\": players}, pj[\"of\"])" in inspect.getsource(bx.view)
    assert "vs_proj.week_projections(root, S.data, projection)" in inspect.getsource(bx.inputs)
    assert "tip_projection(base, data, w)" in inspect.getsource(vp.week_projections)
    assert "vsp_soft(base, v2, this_raw, ctx" in inspect.getsource(v2data.box_soft)
    hs = (root / "modules" / "hub_state.py").read_text(encoding="utf-8")
    assert 'v2data.box_soft(base, payload, {"data": data, "week": week' in hs
    # nothing else on the hub makes the pill or reads the first-tip PLAYERLIST
    for f in (root / "modules" / "hub_v2").glob("*.py"):
        t = f.read_text(encoding="utf-8")
        assert "playerlist_at_tip" not in t, f.name
        if f.name != "data.py":
            assert "import vs_proj" not in t and "vs_proj." not in t, f.name
