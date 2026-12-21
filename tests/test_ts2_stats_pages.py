"""TS2: Team > Stats, the pages (claude/HANDOFF_TS2_TEAM_STATS_PAGES_2026-11-29.md).
Synthetic (the made-up league: tests/hub_v2_tstats_fixture.py) where the rule
is the page's; one slow test on the real logs (every season, every part)."""

import html as _html
import inspect
import json
import re
from datetime import timedelta
from pathlib import Path

import pytest

import hub_v2_tstats_fixture as TF
import test_hub_v2 as H

from modules import team_stats as ts
from modules.hub_v2 import page, page_stats as pst, publish, publish_check as PC, team_stats_parts as tp, view

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture(scope="module")
def syn():
    p = H.synth_payload()
    vm = view.build(p, mode="preview", now=H.GEN + timedelta(hours=2))
    return p, vm, pst.parts_html(vm)


def _visible(h):
    return PC.visible_text(h)


# ---------------------------------------------------------------- the tab and the chips

def test_the_team_page_has_a_stats_tab_last_and_its_pane_is_a_ref(syn):
    p, vm, _ = syn
    h = page.render(vm)
    for m in H.MGRS:
        scr = re.search(rf'<section class="v2-screen" data-route="teams/{m}".*?</section>\n', h, re.S).group(0)
        seg = re.search(r'data-seg="team">(.*?)</div>', scr).group(1)
        assert re.findall(r'data-pane="(\w+)"', seg) == ["front", "roster", "schedule", "stats", "keepers", "moves"]   # R2a: My team's order
        pane = re.search(r'data-pane-of="stats".*', scr, re.S).group(0)
        assert f"data-ts-ref='&quot;v2-ts-f-{m}&quot;'" in pane      # the preview: the frame's template
        assert "v2-ts-chip" not in pane                               # no chip inline: each is a part


def test_every_chip_renders_for_every_team_and_season_with_every_row(syn):
    p, vm, parts = syn
    raw = tp.from_payload(p["v2"]["tstats"]["parts"])
    for (season, m), part in raw["teams"].items():
        for chip in pst.CHIP_KEYS:
            h = parts[f"teams:{season}|{m}|{chip}"]
            assert f'data-ts-chip="{chip}"' in h
            if chip == "summary":
                assert h.count('class="lh-kpi v2-ts-tile') == len(ts.SUMMARY)
                continue
            keys = re.findall(r'class="v2-ts-row" data-ts-key="([a-z_]+)"', h)
            assert keys == [r["key"] for r in _in_section_order(chip, part["chips"][chip])], (season, m, chip)
    for (season, chip), part in raw["all"].items():
        h = parts[f"all:{season}|{chip}"]
        assert re.findall(r'<tr data-ts-key="([a-z_]+)"', h) == [r["key"] for r in part["rows"]]


def _in_section_order(chip, rows):
    by = {r["key"]: r for r in rows}
    order = [k for _t, keys in pst.SECTIONS[chip] for k in keys if k in by]
    return [by[k] for k in order] + [r for r in rows if r["key"] not in order]


def test_every_unsupported_stat_shows_its_reason_never_a_blank(syn):
    p, vm, parts = syn
    raw = tp.from_payload(p["v2"]["tstats"]["parts"])
    past = raw["teams"][(TF.PAST, "Marcus")]
    whys = {r["key"]: r["why_not"] for c in pst.CHIP_KEYS for r in past["chips"][c] if r["why_not"]}
    assert whys["ats_record"] == ts.NO_LINES and whys["vs_projection"] == ts.NO_PROJ
    assert whys["title_odds"] == "title odds are this season's only"
    assert whys["avg_age"] == whys["team_ovr"] == tp.TODAY_ONLY
    for chip in pst.CHIP_KEYS:
        h = parts[f"teams:{TF.PAST}|Marcus|{chip}"]
        for k, why in whys.items():
            if any(r["key"] == k for r in past["chips"][chip]):
                row = re.search(rf'data-ts-key="{k}">.*?</div>', h) if chip != "summary" else None
                assert _html.escape(why, quote=False) in h or why in _html.unescape(h), (chip, k)
                if row:
                    assert "&mdash;" in row.group(0)
        al = parts[f"all:{TF.PAST}|{chip}"]
        for r in raw["all"][(TF.PAST, chip)]["rows"]:
            if r["why_not"]:
                assert re.search(rf'<tr data-ts-key="{r["key"]}">.*?v2-ts-why', al)


def test_this_season_carries_todays_roster_rows_and_title_odds(syn):
    p, vm, parts = syn
    raw = tp.from_payload(p["v2"]["tstats"]["parts"])
    cur = raw["teams"][(TF.CUR, "Tyler")]
    rows = {r["key"]: r for r in cur["chips"]["roster"]}
    assert rows["team_ovr"]["value"] and rows["team_ovr"]["rank"] and not rows["team_ovr"]["why_not"]
    assert rows["avg_age"]["value"] and rows["avg_age"]["rank"] is None        # age has no direction
    odds = next(r for r in cur["chips"]["summary"] if r["key"] == "title_odds")
    assert odds["value"] == "51.4%" and odds["rank"] == "1st" and odds["tone"] == "top" and odds["spark"]
    h = parts[f"teams:{TF.CUR}|Tyler|summary"]
    assert 'class="lh-spark"' in h and "#/league/standings?hl=Tyler" in h


def test_the_summary_leads_with_points_lost_and_each_tile_opens_its_chip(syn):
    p, vm, parts = syn
    assert ts.SUMMARY[4] == "points_lost" and "starts_lost" not in ts.SUMMARY
    raw = tp.from_payload(p["v2"]["tstats"]["parts"])
    tile = next(r for r in raw["teams"][(TF.CUR, "Dana")]["chips"]["summary"] if r["key"] == "points_lost")
    starts = next(r for r in raw["teams"][(TF.CUR, "Dana")]["chips"]["health"] if r["key"] == "starts_lost")
    assert tile["sub"].startswith(f"{starts['value']} starts lost")
    health = [r["key"] for r in raw["teams"][(TF.CUR, "Dana")]["chips"]["health"]]
    assert health.index("points_lost") < health.index("starts_lost")
    h = parts[f"teams:{TF.CUR}|Dana|summary"]
    for chip in ("scoring", "luck", "health", "lineups"):
        assert f'href="#/teams/Dana/stats/{chip}"' in h
    hp = parts[f"teams:{TF.PAST}|Dana|summary"]
    assert f'href="#/teams/Dana/stats/health?season={TF.PAST}"' in hp


def test_ranks_show_ties_and_the_league_average(syn):
    p, vm, parts = syn
    raw = tp.from_payload(p["v2"]["tstats"]["parts"])
    st = TF.season_stats(TF.CUR, True)
    rk = ts.rank_all(st)
    for m in H.MGRS:
        for r in raw["teams"][(TF.CUR, m)]["chips"]["lineups"]:
            want = rk[m][r["key"]]["rank"]
            if want is None:
                if r["better"] is None and not r["why_not"] and r["value"]:
                    # Nick, 11-30: a stat with no direction ranks most to least, uncoloured
                    assert r["rank"].split("-")[-1] in ("most", "least") or r["rank"].endswith(" most")
                    assert r["tone"] == ""
                else:
                    assert r["rank"] is None
                continue
            tied = sum(1 for mm in H.MGRS if rk[mm][r["key"]]["rank"] == want) > 1
            assert r["rank"] == ("T-" if tied else "") + tp.ORD[want]
            assert r["avg"]
    # the record (ties in the fixture: two teams share a rank)
    assert any(r["rank"].startswith("T-") for m in H.MGRS for r in raw["teams"][(TF.CUR, m)]["chips"]["luck"]
               if r["rank"])


def test_the_all_teams_leader_follows_each_stats_direction(syn):
    p, vm, parts = syn
    raw = tp.from_payload(p["v2"]["tstats"]["parts"])
    st = TF.season_stats(TF.CUR, True)
    for chip in pst.CHIP_KEYS:
        if chip == "summary":
            continue
        for r in raw["all"][(TF.CUR, chip)]["rows"]:
            s = ts.STAT.get(r["key"])
            if s is None or not s.better or r["why_not"]:
                assert r["lead"] == [] or s is None
                continue
            vals = [st["values"][m][r["key"]] for m in H.MGRS]
            vals = [v["wins"] if isinstance(v, dict) else v for v in vals]
            best = (max if s.better == "higher" else min)(vals)
            assert r["lead"] == [i for i, v in enumerate(vals) if abs(v - best) < 1e-9], r["key"]
            h = parts[f"all:{TF.CUR}|{chip}"]
            row = re.search(rf'<tr data-ts-key="{r["key"]}">(.*?)</tr>', h).group(1)
            cells = re.findall(r"<td>(.*?)</td>", row)[1:]                    # the first is the row's name
            assert [i for i, c in enumerate(cells) if c.startswith("<b>")] == r["lead"], r["key"]
    lower = [k for k in ("points_lost", "blunders", "out_rate") if ts.STAT[k].better == "lower"]
    assert lower == ["points_lost", "blunders", "out_rate"]


# ---------------------------------------------------------------- the page computes nothing

def test_every_value_on_a_chip_is_the_parts_string(syn):
    p, vm, parts = syn
    from modules.hub_v2 import infotips
    known = " ".join(H.strings(p["v2"]["tstats"])) + " " + " ".join(
        " ".join(infotips.TIPS[k]) for k in infotips.TIPS) + " " + " ".join(pst.CHIP_KEYS)
    static = {"4", "2", "2017", "18", "1st", "2nd", "3rd", "4th"}
    for pid, h in parts.items():
        text = re.sub(r"<template.*?</template>", "", _visible(h), flags=re.S)
        for n in re.findall(r"\d+(?:[.,]\d+)*", text):
            assert n in known or n in static, f"{n!r} in {pid} is in no part string"


def test_the_stats_renderer_does_no_arithmetic():
    src = inspect.getsource(pst)
    for banned in ("round", "float", "sum", "sorted", "max", "min", "int", "abs"):
        assert not re.search(rf"\b{banned}\(", src), f"page_stats calls {banned}("
    assert ".sort(" not in pst.JS and "Math." not in pst.JS and "parseFloat" not in pst.JS


# ---------------------------------------------------------------- routes and the session

def test_routes_resolve_and_the_script_reads_them():
    js = page.script()
    assert "parts[2]==='stats'" in js and "window.tsRoute" in js and "tsRoute(target" in js
    for href in ("teams/Marcus/stats", "teams/Marcus/stats/luck", "teams/Marcus/stats/luck?season=2025-26&all=1"):
        assert H.dyn_route(href) == "teams/Marcus"
    rt = PC.routes('<section class="v2-screen" data-route="teams/Marcus"></section>'
                   '<a href="#/teams/Marcus/stats/health?season=2025-26&amp;all=1">x</a>')
    assert rt["unresolved"] == []


def test_the_chip_season_and_switch_are_remembered_for_the_session_and_written_to_the_route():
    js = pst.JS
    assert "var TS={chip:'summary',all:false,season:''}" in js          # one object for the page's life
    assert "history.replaceState(null,'',h)" in js                     # a control's change is the route
    assert "TS.chip=t.getAttribute('data-tschip')" in js and "TS.season=t.value" in js
    assert "TS.all=t.getAttribute('data-tsall')==='1'" in js


def test_the_season_picker_lists_every_season_newest_first(syn):
    p, vm, _ = syn
    tsd = vm["tstats"]
    f = pst.frame_html("Marcus", vm["teams"][0], tsd, lambda pid: pid)
    assert re.findall(r'<option value="([^"]+)"', f) == [TF.CUR, TF.PAST]
    assert re.search(rf'<option value="{TF.CUR}" selected>', f)
    refs = json.loads(_html.unescape(re.search(r"data-ts-refs='([^']*)'", f).group(1)))
    assert len(refs) == 2 * 6 * 2 and refs[f"{TF.PAST}|luck"] == f"teams:{TF.PAST}|Marcus|luck"
    assert refs[f"all|{TF.CUR}|summary"] == f"all:{TF.CUR}|summary"


def test_a_failed_run_says_so_on_the_tab(syn):
    p = H.synth_payload()
    p["v2"]["tstats"] = {"seasons": [], "current": None, "parts": {"teams": {}, "all": {}},
                         "error": "TeamStatsError: a made-up failure", "seconds": 0.0}
    h = page.render(view.build(p, mode="preview", now=H.GEN + timedelta(hours=2)))
    assert "The team stats couldn&#x27;t update on this run: TeamStatsError: a made-up failure" in h \
        or "couldn't update on this run: TeamStatsError: a made-up failure" in _html.unescape(h)
    del p["v2"]["tstats"]
    h = page.render(view.build(p, mode="preview", now=H.GEN + timedelta(hours=2)))
    assert "predates Team &gt; Stats" in h or "predates Team > Stats" in _html.unescape(h)


def test_a_failure_in_the_run_is_soft_and_named_for_the_run_row(tmp_path):
    from modules.hub_v2 import data as v2data
    p = H.synth_payload()
    del p["v2"]["tstats"]
    said = []
    v2data.tstats_soft(tmp_path, p, {"data": None}, echo=said.append)     # no logs under tmp_path
    assert p["v2"]["tstats"]["error"] and said and said[0].startswith("TEAM STATS FAILED")
    assert any(x.startswith("Team stats couldn't update:") for x in v2data.soft_notes(p))
    assert ("tstats", "parts") in v2data.SIDE_KEYS


# ---------------------------------------------------------------- History > Records

def test_the_season_records_are_record_book_lists(syn):
    """RK1: each season count in its card of the record book (record_book.CARDS), beside the book's own lists."""
    p, vm, _ = syn
    gs = vm["league"]["history"]["records"]["groups"]
    mine = {lst["key"]: lst for g in gs for lst in g["lists"] if lst["key"].startswith(tp.LIST_KEY)}
    assert set(mine) == {tp.LIST_KEY + r[1] for r in ts.SEASON_RECORDS}
    assert len({g["label"] for g in gs}) == len(gs)             # one card per name: the GM reads them by it
    lost = mine[tp.LIST_KEY + "points_lost"]["rows"]
    assert lost[0]["who"] in H.MGRS and lost[0]["ctx"].startswith((TF.PAST, f"{TF.CUR} so far"))
    assert all(r["ctx"].startswith(TF.PAST) for r in mine[tp.LIST_KEY + "start_rate"]["rows"])   # a rate waits
    from modules.hub_v2 import page_league
    h = page_league.chip_html(vm["league"]["history"], "records", page._mono)
    assert "Most points lost" in h and ">Injuries</h2>" in h


# ---------------------------------------------------------------- publish: lazy, small, checked

def test_published_nothing_reaches_the_first_load_and_every_part_opens(tmp_path):
    e = H._archive(tmp_path)
    p = H.synth_payload()
    p["v2"]["issue"]["file"] = e["enc"]
    out = tmp_path / "pub"
    rep = publish.build(tmp_path, p, H.PASS, salt=b"\x01" * 16, out_dir=out, iterations=1000, terms=H.TERMS,
                        now=H.GEN)
    inner = publish.open_inner(H.PASS, json.loads(re.search(r'id="hub-bundle">(.*?)</script>',
                                                             (out / "index.html").read_text(encoding="utf-8"),
                                                             re.S).group(1)))
    pg = inner["page"]
    assert "data-ts-ref='" not in pg and "data-ts-refs='" not in pg and 'class="v2-ts-chip' not in pg  # lazy only
    sr = rep["stats_parts"]
    assert sr["parts"] == 4 * 6 * 2 + 6 * 2 + 4 and sr["largest"] < publish.LAZY_CAP_BYTES
    # every frame, and every chip part each names, opens with its own key
    opened = 0
    for raw in re.findall(r"data-screen-part='([^']*)'", pg):
        scr = PC.open_part(out, json.loads(_html.unescape(raw)))["html"]
        for fr in re.findall(r"data-ts-ref='([^']*)'", scr):
            fh = PC.open_part(out, json.loads(_html.unescape(fr)))["html"]
            refs = json.loads(_html.unescape(re.search(r"data-ts-refs='([^']*)'", fh).group(1)))
            for k, r in refs.items():
                assert "v2-ts-chip" in PC.open_part(out, r)["html"], k
                opened += 1
    assert opened == 4 * 24
    # the first load with Team > Stats and without it: only the tab's CSS and script
    p2 = H.synth_payload()
    p2["v2"]["issue"]["file"] = e["enc"]
    del p2["v2"]["tstats"]
    rep2 = publish.build(tmp_path, p2, H.PASS, salt=b"\x01" * 16, out_dir=tmp_path / "pub2", iterations=1000,
                         terms=H.TERMS, now=H.GEN)
    assert rep["served_bytes"] - rep2["served_bytes"] < 4_000, (rep["served_bytes"], rep2["served_bytes"])


def test_the_publish_check_opens_and_audits_the_stats(tmp_path):
    p = H.synth_payload()
    e = H._archive(tmp_path)
    p["v2"]["issue"]["file"] = e["enc"]
    nl = p["newsletter"]                       # the check holds every listed issue to the archive: one issue
    nl["archive"] = []
    if nl.get("current"):
        nl["current"] = dict(nl["current"], file=e["enc"])
    rep = PC.check(tmp_path, p, None, tmp_path / "chk", now=H.GEN, terms=H.TERMS, keep_shown=True)
    assert rep["opened"]["stats"] == {"frames": 4, "chips": 4 * 6 * 2 + 6 * 2}
    stats = {k: v for k, v in rep["shown"].items() if k.startswith("stats")}
    assert PC.champion_audit(stats) == [] and PC.rule_audit(stats) == []
    ta = PC.text_audit(stats)
    assert ta["object_hits"] == [] and ta["empty_hits"] == []
    assert not [x for x in rep["problems"] if "Stats" in x or "stats" in x], rep["problems"]


# ---------------------------------------------------------------- the player card

def test_the_player_cards_efficiency_is_vs_projection():
    from modules import player_card_builder as pcb
    src = inspect.getsource(pcb)
    assert '"vs_projection_pct": vs_projection_pct' in src and '"efficiency_pct"' not in src
    from modules.hub_v2 import infotips
    assert infotips.tip("grade_efficiency")[0] == "Efficiency"          # the ratings' grade keeps its name


# ---------------------------------------------------------------- the real logs (Nick's machine)

@pytest.mark.slow
def test_real_every_season_every_part_is_small_and_passes_the_audits():
    from modules import hub_crypto, hub_cards
    from modules.hub_v2 import fonts
    A = ts.all_seasons(ROOT)
    P = tp.build(A, tp.title_odds(ROOT), {"error": "not read in this test"})
    seasons = sorted(A, reverse=True)
    ms = A[seasons[0]]["managers"]
    teams = {m: {"manager": m, "cls": "lh-t-blue", "team": m, "mono": m[0], "slot": "blue", "odds_href": ""}
             for m in ms}
    vm = {"tstats": {"seasons": seasons, "current": seasons[0], "parts": tp.to_payload(P), "error": None},
          "teams": list(teams.values()), "team_pages": [{"m": m, "team": teams[m]} for m in ms]}
    html = pst.parts_html(vm)
    assert len(html) == len(seasons) * (len(ms) * 6 + 6)
    K = hub_crypto.subkey(hub_crypto.derive_key("test-only", b"0123456789abcdef", 1000), hub_crypto.CARDS_INFO)
    for pid, h in html.items():
        assert len(hub_crypto.seal_by_content(K, hub_cards._gz({"html": h}), ())[1]) < publish.LAZY_CAP_BYTES, pid
    assert PC.champion_audit(html) == [] and PC.rule_audit(html) == []
    ta = PC.text_audit(html)
    assert ta["object_hits"] == [] and ta["empty_hits"] == []
    assert fonts.audit(html)["uncovered"] == []
    assert seasons[-1] == "2017-18" and "2016-17" not in seasons


def test_directionless_stats_rank_most_to_least_and_notes_are_gone(syn):
    """Nick, 11-30: points against, the bench and IL slot-days carry a rank
    too ("most", "2nd most", "least"), never coloured; "About these numbers"
    is gone from every chip."""
    p, vm, parts = syn
    raw = tp.from_payload(p["v2"]["tstats"]["parts"])
    seen = 0
    for m in H.MGRS:
        for chip, rows in raw["teams"][(TF.CUR, m)]["chips"].items():
            if not isinstance(rows, list):
                continue
            for r in rows:
                if isinstance(r, dict) and r.get("better") is None and r.get("rank") and not r.get("why_not"):
                    assert r["tone"] == "" and ("most" in r["rank"] or "least" in r["rank"]), r
                    seen += 1
    assert seen
    html = "".join(str(v) for v in parts.values()) if isinstance(parts, dict) else str(parts)
    assert "About these numbers" not in html
