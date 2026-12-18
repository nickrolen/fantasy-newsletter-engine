"""R4b (claude/HANDOFF_R4_RULES_SWEEP_2026-12-16.md s.5, s.7): the design rules
on the frame, Home, Matchups, Teams, League and the manager card.

    A. the formats (hub_v2/text): each number rounded once, from the engine's
       own value (never from a printed "64.5%")
    B. the recount: on the made-up hub, every chance and share on these
       screens is its engine value through text.pct0, and every whole point
       the engine's points rounded once
    C. what moved is still on the page, where the result's s.7 table says
    D. the rules themselves: names, ranks, tiles, back bars, keepers, wraps

The banned forms are tests/test_r4_rules_audit.py's."""
import copy
import html as _html
import re
from datetime import date, datetime, timezone

import pytest

import hub_mv1_fixture as MV1
import hub_v2_league_fixture as LF
import hub_v2_tstats_fixture as TF
import test_hub_v2 as T2
from modules.hub_v2 import (data as D, home as H, infotips, league as L, money_view as MV, page, page_league as PL,
                            page_money, schedule as S, team_stats_parts as P, text as T)

MINUS, NDASH = "−", "–"


def _text(h: str) -> str:
    return " ".join(_html.unescape(re.sub(r"<[^>]*>", " ", h)).split())


@pytest.fixture(scope="module")
def syn():
    p = T2.synth_payload()
    return p, T2.render(copy.deepcopy(p))


def _screen(h: str, route: str) -> str:
    i = h.index(f'data-route="{route}"')
    j = h.find('<section class="v2-screen"', i)
    return h[i:j if j > 0 else len(h)]


def _tpl(h: str, tid: str) -> str:
    i = h.index(f'<template id="{tid}">')
    return h[i:h.index("</template>", i)]


def _card(h: str, section: str) -> str:
    i = h.index(f'data-section="{section}"')
    return h[i:h.index("</section>", i)]


# =============================================================================
# A. the formats
# =============================================================================

def test_a_percent_is_rounded_once_from_the_engines_own_value():
    # DEC1 (12-18): a share has one decimal (text.share1; pct0 retired), rounded once from the raw value
    assert [T.share1(x) for x in (0, 0.04, 0.96, 1, 17.46, 64.46, 64.54, 99, 99.2, 100)] == \
        ["0.0%", "0.0%", "1.0%", "1.0%", "17.5%", "64.5%", "64.5%", "99.0%", "99.2%", "100.0%"]
    # a share below zero (turnovers' share of the points) keeps its sign: the real state has twelve
    assert [T.share1(x) for x in (-16.04, -0.04)] == [f"{MINUS}16.0%", "0.0%"] and \
        P.fmt("rate", -0.1604) == f"{MINUS}16.0%"
    assert T.pct_move1(2.46) == ("▲ 2.5", "up") and T.pct_move1(-2.54) == ("▼ 2.5", "down")
    assert T.pct_move1(0.44) == ("▲ 0.4", "up") and T.pct_move1(-0.97) == ("▼ 1.0", "down")
    assert T.pct_move1(0.04) == ("", "flat")
    assert [T.pct_signed1(x) for x in (1.54, -1.2, 0.41, -0.04)] == ["+1.5%", f"{MINUS}1.2%", "+0.4%", "0.0%"]


def test_the_dates_and_weeks_have_one_form():
    a, b = date(2026, 12, 14), date(2026, 12, 20)
    assert (T.md_text(a), T.day_text(a), T.span_text(a, b)) == ("Dec 14", "Mon Dec 14", f"Dec 14{NDASH}20")
    assert T.span_text(date(2026, 11, 30), date(2026, 12, 6)) == f"Nov 30{NDASH}Dec 6"
    assert T.stamp(datetime(2026, 12, 14, 0, 5)) == "Mon Dec 14, 12:05 AM"
    for engine, hub in (("IL · back 12-14", "IL · back Dec 14"), ("Mon 11/30", "Mon Nov 30"), ("rests (review 12-21)", "rests (review Dec 21)"),
                        ("the trade deadline (02-28)", "the trade deadline (Feb 28)"),
                        ("points through 2026-12-01", "points through Dec 1"), ("through week 8", "through Week 8"),
                        ("the week-6 closing line", "the Week 6 closing line"), ("20-21 wk 17", "20-21 Wk 17"),
                        ("season ended wk19", "season ended Wk 19"),
                        ("3-0, 14-15 and 10-2", "3-0, 14-15 and 10-2"), ("64.5% of 320", "64.5% of 320")):
        assert T.hub_words(engine) == hub


def test_one_print_of_the_odds_and_their_change():
    # Nick 12-16: title odds and their change at one decimal everywhere (text.chance1, pct_move1)
    v = D.odds_view({"A": 40.46, "B": 0.03, "C": 24.0, "D": 9.0}, {"A": 37.9, "B": 0.43, "C": 24.02})
    assert v["A"] == {"odds": "40.5%", "delta": "▲ 2.6", "dir": "up"}       # 2.56, rounded once
    assert v["B"] == {"odds": "<0.1%", "delta": "▼ 0.4", "dir": "down"}
    assert v["C"] == {"odds": "24.0%", "delta": NDASH, "dir": "flat"}
    assert v["D"] == {"odds": "9.0%", "delta": "—", "dir": "none"}
    assert [T.chance1(x) for x in (0, 0.04, 0.05, 64.46, 99.94, 99.96, 100)] == \
        ["0.0%", "<0.1%", "0.1%", "64.5%", "99.9%", ">99.9%", "100.0%"]
    assert D.odds_view({"A": 1.0}, None)["A"]["dir"] == "none"


# =============================================================================
# B. the recount (the made-up hub)
# =============================================================================

def test_recount_home_teams_standings_and_the_manager_cards_say_the_same_odds(syn):
    p, h = syn
    teams = p["v2"]["teams"]
    rows = {r["m"]: r for r in p["v2"]["league"]["standings"]["rows"]}
    for m, t in teams.items():
        want = T.chance1(t["spark"]["values"][-1])
        assert t["odds"] == t["kpi"]["odds"]["value"] == t["spark"]["texts"][-1] == rows[m]["odds"] == want
        assert t["spark"]["texts"] == [T.chance1(x) for x in t["spark"]["values"]]
        mc = _screen(h, f"manager/{m}")
        assert f'<b>{want}</b>' in mc and f"{m} {want}" in mc, m
        power = _card(h, "power")
        assert f'aria-label="{m}: title odds {want}, on the chart"' in power


def test_recount_the_win_charts_and_the_title_odds_chart(syn):
    p, _h = syn
    n = 0
    for mu in p["v2"]["matchups"]:
        for pt in mu["win"]["points"]:
            assert (pt["ta"], pt["tb"]) == (T.chance1(pt["a"]), T.chance1(pt["b"]))
            n += 1
    for pt in p["v2"]["league"]["chart"]["points"]:
        assert pt["texts"] == {m: T.chance1(v) for m, v in pt["vals"].items()}
        for m, t in pt["texts"].items():
            assert f"{m} {t}" in pt["body"]
            n += 1
    assert n > 40


def test_recount_the_money_view():
    run = MV1.latest("alive")
    mv = MV.build(run, MV1.MGRS)
    fd = run["finish_distribution"]
    for r in mv["finish"]["rows"]:
        assert [c["t"] for c in r["cells"]] == [T.chance1(fd[r["m"]][str(k)]) for k in (1, 2, 3, 4)]
    blk = run["ledger"]["managers"]
    for c in mv["cards"]:
        dist = blk[c["m"]]["distribution"]
        assert [x["p"] for x in c["rows"]] == [T.chance1(100 * float(dist[str(o["net"])])) for o in run["ledger"]["outcomes"]]


def test_recount_the_team_stats():
    st = TF.season_stats(TF.CUR, True)
    parts = P.build({TF.CUR: st}, TF.title_odds())
    unit = {s.key: s.unit for s in P.ts.STATS}
    n = 0
    for m in st["managers"]:
        for chip, rows in parts["teams"][(TF.CUR, m)]["chips"].items():
            if chip == "summary":
                continue
            for r in rows:
                v = st["values"][m].get(r["key"])
                if r["why_not"] or v is None or unit.get(r["key"]) not in ("rate", "signed"):
                    continue
                want = T.share1(100 * v) if unit[r["key"]] == "rate" else T.pct_signed1(100 * v)
                assert r["value"] == want, (m, r["key"])
                n += 1
    assert n > 20
    odds = TF.title_odds()
    for m in st["managers"]:
        t = next(x for x in parts["teams"][(TF.CUR, m)]["chips"]["summary"] if x["key"] == "title_odds")
        assert t["value"] == T.chance1(odds[m]["v"])


def test_recount_the_awards_lineup_from_its_own_counts(syn):
    p, _h = syn
    a = next(x for x in p["v2"]["league"]["awards"]["managers"] if x["key"] == "lineup")
    assert a["rows"]
    for r in a["rows"]:
        n, of = (int(x.replace(",", "")) for x in re.match(r"([\d,]+) of ([\d,]+) slots", r["sub"]).groups())
        assert r["value"] == r["shown"] == T.share1(100.0 * n / of)
    with pytest.raises(L.LeagueError, match="no seat counts"):
        L.hub_mgr_award({"key": "lineup", "meta": "", "rows": [{"shown": "90.0%", "sub": "a full card"}]})


def test_recount_the_whole_points(syn):
    _p, _h = syn
    assert [H._pts(x) for x in (90.0, 76.4, 76.6, 1234.2)] == ["90.0", "76.4", "76.6", "1,234.2"]   # DEC1
    inp = LF.inputs(T2.synth_payload())
    _lg, hist = L.build(inp)
    r16 = next(r for r in hist["champions"]["rows"] if r["season"] == "2016-17")
    assert r16["lines"][1]["t"].endswith(f"1,500.0{NDASH}1,400.2")            # 1,500.00 and 1,400.25 (DEC1)


# =============================================================================
# C. what moved (the result's s.7 table)
# =============================================================================

def _pop(h: str, words: str) -> bool:
    """The words are inside an InfoTip's popover."""
    return any(words in _text(m.group(0)) for m in
               re.finditer(r'<(?:span|div) class="lh-info__pop".*?</(?:span></span|div></div)>', h, re.S))


def test_the_prizes_are_in_the_money_cards_info_tip(syn):
    p, h = syn
    m = _tpl(h, "v2-lg-money")
    tip = m[m.index('id="mny-tip"'):m.index('data-section="money-card"')]
    assert len(p["v2"]["league"]["money"]["prizes"]) == 3
    for x in p["v2"]["league"]["money"]["prizes"]:
        assert _html.escape(x["h"], quote=False) in tip and _html.escape(x["t"], quote=False) in tip
    assert "Tap a card’s bars for every way his season can end." in tip
    assert p["v2"]["league"]["money"]["as_of"] in m and m.count("The prizes") == 1
    # a run not priced through the Cup has no cards: no label without its group
    assert "mny-tip" not in page_money.money_html({"error": "", "why": "why", "as_of": "x", "prizes": [], "cards": [],
                                                   "finish": None}, lambda t: "")


def test_the_awards_status_is_said_once_at_the_top(syn):
    p, h = syn
    aw = p["v2"]["league"]["awards"]
    part = _tpl(h, "v2-lg-awards")
    line = PL._aw_line(aw["races"][0])
    assert line and _text(part).count(line) == 1 and part.index("data-aw-status") < part.index('data-section="award"')
    one = copy.deepcopy(aw)
    one["races"][2]["status"] = "Final"                     # a card that differs says its own
    assert PL._aw_common(one) == line and PL._aw_line(one["races"][2]).startswith("Final")
    assert "Final" in PL._aw_info(one["races"][2], "", line) and "lh-meta" not in PL._aw_info(one["races"][0], "", line)


def test_the_engine_line_shows_once_at_the_bottom_of_the_archive(syn):
    _p, h = syn
    assert len(re.findall(r"Engine abc1234", h)) == 1
    arch = h[h.index('data-section="archive"'):]
    assert arch.index("Engine abc1234 · actual points through Dec 1") < arch.index("</main>")
    assert "Engine" not in h[h.index('<footer class="v2-foot">'):h.index("</footer>")]
    pub = T2.render(T2.synth_payload(), mode="publish")
    foot = pub[pub.index('<footer class="v2-foot">'):pub.index("</footer>")]
    assert "Forget this phone" in foot and "Engine" not in foot


def test_the_captions_that_moved_into_info_tips(syn):
    _p, h = syn
    last = h[h.index('data-section="last"'):]
    last = last[:last.index("</section>")]
    assert _pop(last, infotips.tip("last_week")[1]) and 'class="lh-sub">How last week' not in h
    assert any(_pop(m.group(0), infotips.tip("past_week")[1])
               for m in re.finditer(r'<template id="v2-bx-t\d+"><section class="v2-sec" data-section="last">.*?</template>',
                                    h, re.S))
    strip = _screen(h, "manager/Marcus")
    for w in ("League Championship", "no playoffs that season", "Dashed: standings and brackets only",
              "Outlined: this season, so far"):
        assert w in infotips.tip("mgr_strip")[1]
    assert _pop(strip, infotips.tip("mgr_strip")[1]) and "mc-legend" not in h
    keep = _card(h, "keep-all")
    for w in ("one of this team's keepers next season", "Everyone on this team, in IL slots too", "ranked by keep chance"):
        assert w in infotips.tip("keep_all")[1]
    assert _pop(keep, infotips.tip("keep_all")[1]) and "keepers" not in infotips.COLUMNS


def test_team_names_that_left_the_lists_are_one_tap_away(syn):
    p, h = syn
    champs = _tpl(h, "v2-lg-champions")
    for r in p["v2"]["league_history"]["champions"]["rows"]:
        assert not any("(" in x["t"] for x in r["lines"] if x["k"] in ("Runner-up", "Playoff champion")), r["season"]
    assert "Cannons Two" not in _text(champs)
    career = _screen(h, "manager/Marcus")                      # ... and on his own card, Season by season
    assert "Cannons Two" in _text(career[career.index('data-pane-of="career"'):])
    past = _tpl(h, "v2-lg-awards")
    for a in p["v2"]["league"]["awards"]["races"]:
        for r in (a.get("past") or {}).get("rows") or []:
            if r.get("m") and r.get("team_name"):
                assert f'aria-label="{r["m"]}, {_html.escape(r["team_name"])}"' in past


# =============================================================================
# D. the rules
# =============================================================================

def test_lists_name_the_manager(syn):
    _p, h = syn
    for sec in ("power", "nightly", "window", "grid"):
        t = _text(_card(h, sec))
        assert not any(x in t for x in T2.TEAMS.values()), sec
        assert all(m in t or sec == "window" for m in T2.MGRS), sec
    for tid in ("v2-lg-awards", "v2-lg-alltime"):
        t = _text(_tpl(h, tid))
        assert not any(x in t for x in T2.TEAMS.values()), tid


def test_standings_and_all_time_gain_the_one_rank_badge(syn):
    p, h = syn
    for sec in (_card(h, "standings"), _tpl(h, "v2-lg-alltime")):
        got = re.findall(r'<span class="v2-ts-rk([^"]*)">(\w+)</span>', sec)
        assert [x[1] for x in got] == ["1st", "2nd", "3rd", "4th"]
        assert [x[0].strip() for x in got] == ["v2-ts-rk--top", "", "", "v2-ts-rk--bot"]
    assert [r["rank"] for r in p["v2"]["league"]["standings"]["rows"]] == ["1", "2", "3", "4"]


def test_the_power_rankings_picker_says_week_once(syn):
    _p, h = syn
    c = _card(h, "power-history")
    assert "Week Week" not in _text(c) and re.search(r'<label class="v2-fchip v2-spick"><select data-pwk', c)
    assert re.search(rf'<span class="lh-label">Week \d+</span><span class="lh-meta">\w{{3}} \d+{NDASH}', c)


def test_every_detail_page_has_the_same_bar(syn):
    _p, h = syn
    bars = re.findall(r'<div class="v2-topbar">(.*?)</div>', h, re.S)
    assert len(bars) > 8
    for b in bars:
        assert re.match(r'<button type="button" class="lh-back" (?:data-back="#/[^"]*"|id="issue-close")>', b), b[:120]
        assert "Updated" in b and "v2-age" in b, b[:200]
    labels = {_text(re.search(r"<button.*?</button>", b, re.S).group(0)) for b in bars}
    assert {"Matchups", "League", "Archive"} <= labels and "Back to the hub" not in labels
    js = page.script()
    assert "function cameFrom(scr,parts)" in js and "cameFrom(target,r.split('/'))" in js
    assert "HERE==='League'?'Archive':HERE" in js


def test_no_dark_tile_is_left_and_yellow_means_light():
    css = page.LAYOUT_CSS
    win = re.search(r"\.v2-hm-win\{([^}]*)\}", css).group(1)
    assert "var(--surface-subtle)" in win and "--dark" not in win
    assert "--status-q" in re.search(r"\.v2-hm-word--light\{([^}]*)\}", css).group(1)
    assert "--dark" not in re.search(r"\.v2-hm-word\{([^}]*)\}", css).group(1)
    from modules.hub_v2 import page_manager as pmg
    assert not re.search(r"\.mc-tcn[^{]*\{[^}]*--dark", pmg.CSS)
    assert 'class="lh-kpi lh-kpi--nested v2-mny-tile' in "".join(
        PL.money_html(v, page._mono) for v in [_vm()["league"]["money"]])


def _vm():
    from modules.hub_v2 import view
    return view.build(T2.synth_payload(), mode="preview", now=T2.GEN)


def test_keepers_are_bars_with_the_cut_line_in_both_places(syn):
    p, h = syn
    t = _screen(h, "teams/Marcus")
    n = int(p["v2"]["teams"]["Marcus"]["roster"]["keep_line"])
    for sec in ("keepers", "keep-all"):
        c = _card(t, sec)
        before = c[:c.index("v2-keep-cut")]
        assert before.count('class="v2-keep ') == n and "v2-keep--out" not in before
        assert f"{n} keep next season" in c and 'class="lh-bar-h"' in c
    after = _card(t, "keep-all").split("v2-keep-cut", 1)[1]
    assert after.count("v2-keep--out") == len(p["rosters"]["Marcus"]["players"]) - n and "IL slot" in after


def test_links_end_in_the_arrow_and_names_wrap(syn):
    _p, h = syn
    fit = re.findall(r'<a class="v2-fit-a"[^>]*>(.*?)</a>', h)
    assert fit and all(x.endswith("&rsaquo;") for x in fit)
    css = page.LAYOUT_CSS
    assert "text-decoration:none" in re.search(r"\n\.v2-fit-a\{([^}]*)\}", css).group(1)
    for sel in (r"\.v2-heat-lab", r"\.lh-mrow__name"):
        assert "ellipsis" not in re.search(rf"\n{sel}\{{([^}}]*)\}}", css).group(1)
    assert "ellipsis" not in PL.CSS
    for row in (".v2-dchips", ".v2-ts-chips", ".v2-lg-chips", ".v2-bx-days"):
        assert re.search(rf"{re.escape(row)}[^{{]*\{{[^}}]*mask-image", css), row       # the right-edge fade


def test_the_awards_trade_race_names_its_lines_by_the_day():
    c = {"series": [{"end": "10-19", "key": "x"}], "points": [{"head": "Week 3", "body": f"10-19 {MINUS}4.5 · 12-01 2"}]}
    out = L._trade_chart(c)
    assert out["series"][0]["end"] == "Oct 19" and out["points"][0]["body"] == f"Oct 19 {MINUS}4.5 · Dec 1 2"
    assert L._trade_chart(None) is None


def test_a_bars_width_is_never_a_printed_percent():
    """"<1%" is no CSS width: the early look's bar has its own."""
    import inspect
    from modules.hub_v2 import page_sched
    assert 'style="width:{clean(lk["bar_a"])}"' in inspect.getsource(page_sched.next_mcard)
    assert '"bar_a": f"{pa:.1f}%"' in inspect.getsource(S.next_week)


def test_a_records_winning_percentage_keeps_one_decimal():
    """Nick, 12-16: career, All-time and head-to-head win % keep one decimal ("57.8%"), a record stat;
    the audit lets "W-L 57.8%" and "57.8% Win %" through and still catches a chance with a decimal."""
    import test_r4_rules_audit as audit
    from modules.hub_v2.text import win_pct1
    assert win_pct1(131 / 226) == "58.0%" and win_pct1((131 + 0.5) / 227) == "57.9%" and win_pct1(0) == "0.0%"
    assert audit.findings("percent", audit.SCREENS["manager"]) == []      # the page's own Win % and rivals' rows
    from types import SimpleNamespace as NS
    assert not audit._pct(NS(text="39-24 61.9%", where="manager/Marcus [rivals]", tag="text"))
    assert audit._pct(NS(text="Marcus 61.95% to win", where="home", tag="text"))
