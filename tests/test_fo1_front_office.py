"""FO1: Teams > <team> > Front office (claude/HANDOFF_FO1_FRONT_OFFICE_2026-12-01.md).
Synthetic (the made-up league: tests/hub_v2_front_fixture.py): every card's
numbers equal their source, the chart's finding follows the data, any team
renders, the "I'm..." link, the audits, the parts and the first load.
FO2 (12-03): the same numbers in the new layout; the status sentence is now
the races card's pills (status_parts); tests/test_fo2_front_office.py has
FO2's own (order, Next move, the GM link, tiles, the footer, text, taps)."""

import html as _html
import json
import re
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import pytest

import hub_v2_front_fixture as FF
import test_hub_v2 as H

from modules.hub_v2 import data as v2data, front_office as fo, page, publish, publish_check as PC, view


@pytest.fixture(scope="module")
def syn():
    p = FF.add_front(H.synth_payload())
    vm = view.build(p, mode="preview", now=H.GEN + timedelta(hours=2))
    return p, vm, fo.parts_html(vm)


def _model(p, m="Marcus"):
    return p["v2"]["front"]["teams"][m]


# ---------------------------------------------------------------- the cards' numbers = their sources

def test_the_pills_read_the_standings_and_the_series(syn):
    p, _vm, _ = syn
    rows = p["v2"]["league"]["standings"]["rows"]
    inp = FF.inputs(p)
    for i, r in enumerate(rows):
        m = r["m"]
        pills = _model(p, m)["pills"]
        assert pills[0] == {"k": "rank", "t": fo.ORD[int(r["rank"])]}
        other = rows[i - 1]["m"] if i else rows[1]["m"]
        assert other in pills[1]["t"] and pills[1]["k"] == "gb"
        rec = inp["series"][m][other]
        if rec:
            w, l = (int(x) for x in rec.split("-")[:2])
            assert pills[2]["k"] == "series" and other in pills[2]["t"]
            if w != l:
                assert f"{max(w, l)}-{min(w, l)}" in pills[2]["t"]
        assert not any("Title odds" in x["t"] for x in pills)        # the odds are the races' big number
    # the made-up standings: Marcus 5-3 over Tyler 4-3-1 is half a game
    assert [x["t"] for x in _model(p)["pills"]][:2] == ["1st", "Half a game ahead of Tyler"]


def test_status_parts_by_the_record_parser():
    inp = {"standings": [{"rank": "1", "m": "A", "record": "6-2"}, {"rank": "2", "m": "B", "record": "4-4"},
                         {"rank": "3", "m": "C", "record": "4-4"}],
           "odds": {m: {"title": 10.0, "change": {"title": None}} for m in "ABC"},
           "series": {"A": {"B": "1-1", "C": None}, "B": {"A": "1-1", "C": "0-2"}, "C": {"B": "2-0", "A": None}}}
    # FO1's sentences, part by part ("1st, 2 games ahead of B. ... Your season series with B is level at 1-1.")
    assert fo.status_parts(inp, "A") == {"rank": "1st", "gb": "2 games ahead of B", "other": "B",
                                         "series": "Your season series with B is level at 1-1"}
    assert fo.status_parts(inp, "C") == {"rank": "3rd", "gb": "level with B on record", "other": "B",
                                         "series": "You lead your season series with B 2-0"}
    assert fo.status_parts(inp, "B") == {"rank": "2nd", "gb": "2 games behind A", "other": "A",
                                         "series": "Your season series with A is level at 1-1"}
    inp["series"]["B"]["A"] = None
    assert fo.status_parts(inp, "B")["series"] == "You haven\u2019t played A yet"
    assert [x["t"] for x in fo.pills(inp, "B")] == ["2nd", "2 games behind A", "You haven\u2019t played A yet"]
    assert [x["t"] for x in fo.pills(inp, "C")] == ["3rd", "Level with B on record",
                                                    "You lead your season series with B 2-0"]
    inp["standings"] = [dict(r, record="0-0") for r in inp["standings"]]
    assert fo.pills(dict(inp, series=None), "A") == [{"k": "rank", "t": "1st"}]   # nobody has played


def test_the_title_chart_is_the_stakes_runs_leverage_and_win_chance(syn):
    p, _vm, _ = syn
    inp = FF.inputs(p)
    for m in FF.MGRS:
        ch = _model(p, m)["chart"]
        src = inp["stakes"][m]
        want = [w for w in sorted(src) if src[w]["lev"] is not None]
        assert [x["w"] for x in ch["weeks"]] == [f"Wk {w}" for w in want]          # week 15 (null) left out
        top = max(100 * src[w]["lev"] for w in want)
        for x, w in zip(ch["weeks"], want):
            pts = 100 * src[w]["lev"]
            assert x["val"] == f"{pts:.1f}".replace("-", "\u2212")          # DEC1: one decimal
            assert x["h"] == f"{100 * pts / top:.1f}%"
            assert x["win"] == f"{100 * src[w]['win']:.1f}%"      # Nick 12-16: one decimal
            assert x["opp"] == FF.opponents([w])[m][w]
            assert x["now"] == (w == FF.WEEK)
        big = [x["w"] for x in ch["weeks"] if x["big"]]
        assert len(big) >= 1 and all(x["big"] for x in ch["weeks"] if x["val"] == max(
            ch["weeks"], key=lambda y: float(y["val"]))["val"])


def test_the_finding_follows_the_data():
    wk = lambda w, pts, opp: {"w": w, "pts": pts, "opp": opp}     # noqa: E731
    lead = [wk(7, 21, "T"), wk(8, 8, "D"), wk(9, 8, "J"), wk(10, 21, "T"), wk(11, 8, "D")]
    assert fo.finding(lead) == "Your two weeks against T are worth twice any other week."
    mild = [wk(7, 12, "T"), wk(8, 8, "D"), wk(9, 8, "J"), wk(10, 12, "T")]
    assert fo.finding(mild) == "Your two weeks against T are worth the most."
    flat = [wk(w, 8 + 0.1 * (w % 2), o) for w, o in zip(range(7, 13), "TDJTDJ")]
    assert fo.finding(flat) == "No week stands out: each is worth about the same."
    one = [wk(7, 30, "T"), wk(8, 8, "D"), wk(9, 8, "J"), wk(10, 9, "T")]
    assert fo.finding(one) == "Week 7 against T is worth three times any other week."
    quiet = [wk(7, 0.2, "T"), wk(8, 0.1, "D")]
    assert fo.finding(quiet) == "No week left moves your title odds by much."
    assert "twice" not in fo.finding(mild) and "twice" not in fo.finding(flat)


def test_a_flat_league_says_no_week_stands_out():
    p = H.synth_payload()
    FF.add_front(p, stakes=FF.stakes({m: {w: 0.08 for w in range(7, 15)} for m in FF.MGRS}))
    for m in FF.MGRS:
        assert _model(p, m)["chart"]["finding"] == "No week stands out: each is worth about the same."
        assert not any(x["big"] for x in _model(p, m)["chart"]["weeks"])     # nothing coloured


def test_no_stakes_run_draws_no_bars():
    p = H.synth_payload()
    FF.add_front(p, stakes=None)
    ch = _model(p)["chart"]
    assert ch["weeks"] == [] and ch["empty"]


def test_the_races_are_the_odds_their_change_and_the_seed(syn):
    p, _vm, _ = syn
    inp = FF.inputs(p)
    for m in FF.MGRS:
        rs = {r["key"]: r for r in _model(p, m)["races"]}
        assert [r["label"] for r in _model(p, m)["races"]] == ["League Champion", "Playoff Champion", "Cup Champion"]
        o = inp["odds"][m]
        for k in ("title", "playoff", "cup"):                                 # R2a (rule A.1): R1's formatters
            assert rs[k]["value"] == v2data.chance1(o[k])                 # Nick 12-16: one decimal
            assert rs[k]["delta"] == (v2data.pct_move1(o["change"][k])[0] if o["change"][k] is not None else "—")
            assert rs[k]["spark"] is not None
        assert rs["cup"]["sub"] == f"{inp['seeds'][m]} now"
        for k in ("title", "playoff", "cup"):                                 # FO2: "▲ 1 this week"
            assert rs[k]["change"] == ("" if rs[k]["dir"] in ("none", "flat") else rs[k]["delta"] + " this week")
        tr = _model(p, m)["trend"]                                            # FO2: the same six rows
        rows = [h for h in o["by_week"] if h.get("title") is not None]
        vals = [h["title"] for h in rows]
        lo, hi = min(vals) - fo.TREND_PAD, max(vals) + fo.TREND_PAD
        assert tr["spark"] == view.spark([v - lo for v in vals], hi - lo)
        assert (tr["from"], tr["to"]) == (f"Wk {rows[0]['week']}", f"Wk {rows[-1]['week']}")
        assert tr["aria"] == rs["title"]["aria"]


def test_moves_are_market_advices_header_and_the_pending_lines(syn):
    p, _vm, _ = syn
    adv = p["v2"]["market"]["advice"]["teams"]
    for m in FF.MGRS:
        mv = _model(p, m)["moves"]
        assert mv["chips"][0] == adv[m]["head"]["adds"] and mv["chips"][-1] == adv[m]["head"]["window"]
        assert mv["pending"] == [j["text"] for j in p["rosters"][m]["pending"]]
    p2 = H.synth_payload()
    p2["rosters"]["Marcus"]["pending"] = [{"text": "Joins Mon 12-14: +Ari Vance (chat claim)"}]
    FF.add_front(p2)
    assert _model(p2)["moves"]["pending"] == ["Joins Mon 12-14: +Ari Vance (chat claim)"]
    assert _model(p2)["moves"]["none"] == ""


def test_next_three_weeks_are_the_grid_summarys(syn):
    p, _vm, _ = syn
    for i, m in enumerate(FF.MGRS):
        g = FF.grid(i)
        rows = _model(p, m)["weeks"]
        assert [r["label"] for r in rows] == ["Wk 7 · rest", "Wk 8", "Wk 9"]   # the current week: its rest
        for r, w in zip(rows, g):
            assert r["starts"] == fo._rng(w["starts"]) and r["light"] == str(w["light_days"])
            assert r["over"] == str(w["over_days"])
            top, more = list(w["empty_seats"].items())[:fo.EMPTY_TOP], sum(list(w["empty_seats"].values())[fo.EMPTY_TOP:])
            assert r["empty"] == (" · ".join([f"{k}×{v}" for k, v in top] + ([f"+{more} more"] if more else [])) or "none")
            assert r["long"] == (len(r["starts"]) > fo.TILE_LONG)


def test_advice_is_market_advices_rows_balanced_and_the_goals_that_differ(syn):
    p, _vm, _ = syn
    adv = p["v2"]["market"]["advice"]["teams"]
    for m in FF.MGRS:
        tv = adv[m]
        rows = _model(p, m)["advice"]["rows"]
        assert rows[0]["goal"] == "Balanced"
        if not tv["panes"]["balanced"]["rows"]:                      # no move: Market's own stop line
            assert rows[0]["stop"] == tv["panes"]["balanced"]["stop"] and rows[0]["add"] is None
            continue
        bal = tv["panes"]["balanced"]["rows"][0]
        assert rows[0]["value"] == bal["value"] and rows[0]["label"] == bal["label"]
        chips = {c["chip"]: c["key"] for c in tv["chips"]}
        for r in rows[1:]:
            pr = tv["panes"][chips[r["goal"]]]["rows"][0]
            assert (r["add"], r["value"], r["label"]) == (pr["add"], pr["value"], pr["label"])
            assert fo._sig(pr) != fo._sig(bal)
            assert r["href"] == f"#/market/advice/{m}/" + chips[r["goal"]].replace(":", "%3A")
        shown = {r["goal"] for r in rows}
        for c in tv["chips"]:
            pr = (tv["panes"][c["key"]].get("rows") or [None])[0]
            if pr and c["key"] != "balanced" and fo._sig(pr) == fo._sig(bal):
                assert c["chip"] not in shown                            # same move as Balanced: left out


def test_ranks_are_team_stats_own_strings(syn):
    p, _vm, _ = syn
    ts, _e = fo.tstats_from(p["v2"]["tstats"], FF.MGRS)
    for m in FF.MGRS:
        rows = _model(p, m)["ranks"]["rows"]
        assert [r["key"] for r in rows] == list(fo.RANK_KEYS)
        for r in rows:
            src = ts[m][r["key"]]
            assert (r["label"], r["value"], r["rank"], r["tone"]) == (src["label"], src["value"], src["rank"],
                                                                     src["tone"] or "")
            assert r["pos"] == fo._ladder_pos(src["rank"], 4)


def test_keepers_cut_at_next_seasons_count_from_the_rule(syn):
    p, _vm, _ = syn
    for m in FF.MGRS:
        kp = _model(p, m)["keepers"]
        n = int(p["v2"]["teams"][m]["roster"]["keep_line"])
        assert kp["cut"] == n and kp["label"] == f"{n} keep next season · {n + 1} if you win the Cup"
        order = p["rosters"][m]["orders"]["keep"]
        assert [r["name"] for r in kp["rows"]] == [p["rosters"][m]["players"][i]["name"] for i in order[:n + 2]]
        assert [r["out"] for r in kp["rows"]] == [k >= n for k in range(len(kp["rows"]))]
    # the Cup decided: its winner's count, no "if you win"
    p2 = H.synth_payload()
    n = int(p2["v2"]["teams"]["Marcus"]["roster"]["keep_line"])
    kl = {m: n + (1 if m == "Tyler" else 0) for m in FF.MGRS}       # the watch's K follows the Cup (line_for)
    FF.add_front(p2, keeper_rule={"season": "2027-28", "base": n, "bonus": 1, "winner": "Tyler"}, keep_line=kl)
    assert _model(p2)["keepers"]["label"] == f"{n} keep next season"
    assert _model(p2, "Tyler")["keepers"]["label"] == f"{n + 1} keep next season"
    # the keeper watch's K and the rule disagree: raise (never a silent cut)
    with pytest.raises(fo.FrontOfficeError, match="disagree"):
        fo.compose(FF.inputs(H.synth_payload(), keeper_rule={"season": "2027-28", "base": n + 2, "bonus": 1,
                                                              "winner": None}))


def test_trades_by_partner_and_no_won_by_value(syn):
    p, _vm, parts = syn
    for m in FF.MGRS:
        rows = _model(p, m)["trades"]["rows"]
        src = FF.trades(m)["partners"]
        assert [r["partner"] for r in rows] == sorted(src, key=lambda o: (-src[o]["trades"], o))
        for r in rows:
            assert r["n"] == str(src[r["partner"]]["trades"])
            assert r["last"] == datetime.strptime(src[r["partner"]]["last"], "%Y-%m-%d").strftime("%b %Y")
        assert "won by value" not in parts[m].lower()
        tr = _model(p, m)["trades"]
        assert tr["line"] == " · ".join(f"{o} {src[o]['trades']}" for o in sorted(src, key=lambda o: (-src[o]["trades"], o)))
        assert tr["last"] == datetime.strptime(max(v["last"] for v in src.values()), "%Y-%m-%d").strftime("%b %Y")


# ---------------------------------------------------------------- gather's readers

def test_series_from_reads_this_seasons_regular_season_part():
    pairs = {"A|B": {"lines": [{"season": "2026-27", "t": "2-1 · postseason 0-1"}, {"season": "2025-26", "t": "4-3"}]},
             "B|A": {"lines": [{"season": "2025-26", "t": "3-4"}]}}
    s = fo.series_from(pairs, ["A", "B"], "2026-27")
    assert s == {"A": {"B": "2-1"}, "B": {"A": None}}


def test_stakes_from_reads_each_row_through_drop_inputs(tmp_path):
    from modules.title_odds_run import STAKES_SCHEMA
    row = lambda lev, nw, nl: {"n_win": nw, "n_loss": nl, "n_tie": 0, "rs_leverage_causal": lev,  # noqa: E731
                               "margin_mean": 10.0, "margin_sd": 200.0}
    blob = {"schema": STAKES_SCHEMA, "season": "2026-27", "week": 7, "as_of": "x",
            "teams": {"A": {"regular_season": {"6": row(0.3, 1, 1), "7": row(0.2, 30, 10), "8": row(None, 5, 5)}}}}
    out = fo.stakes_from(blob, tmp_path / "stakes.json", ["A"], 7)
    assert out == {"A": {7: {"lev": 0.2, "win": 0.75}, 8: {"lev": None, "win": 0.5}}}
    bad = json.loads(json.dumps(blob))
    del bad["teams"]["A"]["regular_season"]["7"]["margin_sd"]
    from modules.drop_inputs import StakesFileError
    with pytest.raises(StakesFileError):
        fo.stakes_from(bad, tmp_path / "stakes.json", ["A"], 7)


def test_scouts_odds_change_is_this_weeks(tmp_path, monkeypatch):
    from modules import gm_scout as gs, title_odds_run as tor
    tz = timezone(timedelta(hours=-8))
    rows = [{"as_of": "2026-11-24T10:00:00-08:00", "week": 5, "title_odds": {"A": 30.0}, "playoff_odds": {"A": 40.0},
             "cup_odds": {"A": 20.0}},
            {"as_of": "2026-11-29T23:00:00-08:00", "week": 6, "title_odds": {"A": 25.0}, "playoff_odds": {"A": 41.0},
             "cup_odds": {"A": 19.0}},
            {"as_of": "2026-11-30T00:05:00-08:00", "week": 7, "title_odds": {"A": 27.0}, "playoff_odds": {"A": 40.5},
             "cup_odds": None},
            {"as_of": "2026-12-01T10:00:00-08:00", "week": 7, "title_odds": {"A": 19.5}, "playoff_odds": {"A": 42.0},
             "cup_odds": {"A": 21.0}}]
    (tmp_path / "output").mkdir()
    (tmp_path / "output" / "title_odds_history.jsonl").write_text("\n".join(json.dumps(r) for r in rows) + "\n",
                                                                   encoding="utf-8")
    monkeypatch.setattr(tor, "load_latest", lambda base: {"run_id": "r", "as_of": rows[-1]["as_of"], "records": {},
                                                          "title_odds": {"A": 19.5}, "playoff_odds": {"A": 42.0},
                                                          "cup_odds": {"A": 21.0}})
    o = gs._odds(tmp_path, "A", week_start=datetime(2026, 11, 30, tzinfo=tz))
    # E4 (12-23): week 7's first run, not the 11-29 row (last Sunday's games weren't in it); it had no Cup
    assert o["change"] == {"title": -7.5, "playoff": 1.5, "cup": None}
    assert "change" not in gs._odds(tmp_path, "A")                              # scout's own call: unchanged


# ---------------------------------------------------------------- the page

def test_any_team_renders_the_same_cards_in_decision_ones_order(syn):
    p, vm, parts = syn
    for m in FF.MGRS:
        h = parts[m]
        assert re.findall(r'data-fo-card="(\w+)"', h) == ["stand", "moves", "trade", "chart", "ranks", "weeks",
                                                         "keepers"]                           # R2a's order
        assert "v2-fo-status" not in h                                              # the old status sentence went
        # R2a: the other teams are the team header's monograms (page._others), not a footer row
        scr = re.search(rf'<section class="v2-screen" data-route="teams/{m}".*?</section>\n', page.render(vm),
                        re.S).group(0)
        others = re.findall(r'class="v2-oteam v2-tap" href="#/teams/([^"/]+)"', scr)
        assert sorted(others) == sorted(x for x in FF.MGRS if x != m)              # the switcher: the other three
        # the GM chat (FO2): a link in Suggested moves to its own address (config hub.gm_chat_url), no card
        assert re.findall(r'<a class="v2-fo-ask v2-tap" data-m="[^"]+" href="([^"]+)"', h) == [vm["gm_url"]]
        assert 'data-fo-card="gm"' not in h and "Your GM" not in PC.visible_text(h)
        assert vm["gm_url"] == v2data.gm_chat_url() and vm["gm_url"].startswith("https://")


def test_no_gm_address_no_gm_card_and_no_home_row(syn):
    p, vm, _ = syn
    bare = dict(vm, gm_url=None)
    for m, h in fo.parts_html(bare).items():
        assert "v2-fo-ask" not in h.split("</style>", 1)[1] and "data-viewer" not in h
    home = page.render(bare).split('data-route="home"', 1)[1].split('data-route="matchups"', 1)[0]
    assert "v2-gmbar" not in home
    home = page.render(vm).split('data-route="home"', 1)[1].split('data-route="matchups"', 1)[0]
    assert home.count(f'class="lh-issuebar v2-gmbar" href="{vm["gm_url"]}"') == 1
    i = home.index("v2-gmbar")
    assert home.index("lh-issuebar") <= i < home.index('data-section="matchups"')   # under Latest issue, on top


def test_gm_chat_url_takes_https_only():
    assert v2data.gm_chat_url({"hub": {}}) is None and v2data.gm_chat_url({"hub": {"gm_chat_url": ""}}) is None
    assert v2data.gm_chat_url({"hub": {"gm_chat_url": "https://gm.example.dev/"}}) == "https://gm.example.dev/"
    assert v2data.gm_chat_url({"hub": {"gm_chat_url": "https://gm.example.dev"}}) == "https://gm.example.dev"
    for bad in ["http://gm.example.dev/", "javascript:alert(1)", "https://x.dev/\"onmouseover=1", 7,
                "https://nickrolen.github.io/x\"/>"]:
        with pytest.raises(v2data.V2Error):
            v2data.gm_chat_url({"hub": {"gm_chat_url": bad}})


def test_the_team_page_opens_on_front_office_and_the_pane_opens_its_part(syn):
    """R2a (Nick 12-13: "yes front office is good"): Front office is the first tab, shown when the page opens;
    the pane is still a template ref (published: a part), nothing inline."""
    p, vm, _ = syn
    h = page.render(vm)
    for m in FF.MGRS:
        scr = re.search(rf'<section class="v2-screen" data-route="teams/{m}".*?</section>\n', h, re.S).group(0)
        seg = re.search(r'data-seg="team">(.*?)</div>', scr).group(1)
        assert re.findall(r'data-pane="(\w+)"', seg) == ["front", "roster", "schedule", "stats", "keepers", "moves"]
        assert re.search(r'data-pane="front" aria-selected="true">Front office<', seg)
        pane = re.search(r'<div class="v2-pane" data-pane-of="front"([^>]*)>(.*)', scr, re.S)
        assert "hidden" not in pane.group(1)                                     # shown when the page opens
        assert f'data-fo="v2-fo-{m}"' in pane.group(2) and "data-fo-card" not in pane.group(2)
        assert re.search(r'data-pane-of="roster" hidden', scr)
        assert f'<template id="v2-fo-{m}">' in h
    # R2a: My team replaces FO1's "Your front office" link: #/teams opens the viewer's team on Front office
    assert 'id="fo-mine"' not in h
    assert "'#/teams/'+encodeURIComponent(VIEWER)+'/front'" in h and "parts[2]==='front'" in h


def test_a_failed_or_missing_front_office_says_so(syn):
    p = H.synth_payload()
    vm = view.build(p, mode="preview", now=H.GEN + timedelta(hours=2))                # no v2.front: an old payload
    h = page.render(vm)
    assert "The front office isn’t in this build." in h
    p["v2"]["front"] = {"order": [], "teams": {}, "error": "FrontOfficeError: no standings"}
    h2 = page.render(view.build(p, mode="preview", now=H.GEN + timedelta(hours=2)))
    assert "couldn’t update on this run: FrontOfficeError: no standings" in h2


def test_front_soft_is_soft_and_named_for_the_run_row(tmp_path):
    p = H.synth_payload()
    p["v2"]["league"]["standings"]["rows"] = []
    said = []
    v2data.front_soft(tmp_path, p, {}, echo=said.append)
    assert p["v2"]["front"]["error"] and p["v2"]["front"]["teams"] == {}
    assert said and "FRONT OFFICE FAILED" in said[0]
    assert any(n.startswith("Front office couldn't update:") for n in v2data.soft_notes(p, None))


def test_the_parts_ride_in_the_side_file():
    assert ("front", "teams") in v2data.SIDE_KEYS
    p = FF.add_front(H.synth_payload())
    want = json.loads(json.dumps(p["v2"]["front"]["teams"]))
    obj = v2data.players_file(p)
    assert "teams" not in p["v2"]["front"] and "front.teams" in obj["moved"]
    v2data.attach_players(p, obj)
    assert p["v2"]["front"]["teams"] == want


def test_the_audits_pass_on_every_part(syn):
    _p, _vm, parts = syn
    shown = {f"front {m}": h for m, h in parts.items()}
    assert PC.champion_audit(shown) == [] and PC.rule_audit(shown) == []
    ta = PC.text_audit(shown)
    assert ta["object_hits"] == [] and ta["empty_hits"] == []
    for h in parts.values():
        assert "League Champion" in h and "Playoff Champion" in h and "Cup Champion" in h
        css = re.search(r"<style>(.*?)</style>", h, re.S).group(1)
        assert not re.search(r"#[0-9a-fA-F]{3,6}\b", css) and not re.search(r"\d+px", css)   # tokens only


def test_every_link_in_the_parts_lands_on_a_screen(syn):
    _p, vm, parts = syn
    h = page.render(vm)
    rt = PC.routes(h + "".join(parts.values()))
    assert rt["unresolved"] == [], rt["unresolved"]


def test_the_tap_targets_carry_a_tap_class(syn):
    _p, _vm, parts = syn
    for h in parts.values():
        for tag in re.findall(r"<(?:a|button)\b[^>]*>", h):
            if 'aria-controls="fotip-' in tag:                    # the InfoTip's button: inside lh-info (TAP_PARENTS)
                continue
            cls = re.search(r'class="([^"]*)"', tag)
            assert cls and set(cls.group(1).split()) & set(page.TAP_CLASSES), tag


# ---------------------------------------------------------------- published: lazy, small, checked

def _pub(tmp_path, p, name):
    e = H._archive(tmp_path)
    p["v2"]["issue"]["file"] = e["enc"]
    return publish.build(tmp_path, p, H.PASS, salt=b"\x01" * 16, out_dir=tmp_path / name, iterations=1000,
                         terms=H.TERMS, now=H.GEN)


def test_published_one_part_a_team_and_the_first_load_barely_grows(tmp_path, monkeypatch):
    rep = _pub(tmp_path, FF.add_front(H.synth_payload()), "pub")
    fr = rep["front_parts"]
    assert fr["parts"] == 4 and fr["largest"] < publish.LAZY_CAP_BYTES, fr
    out = tmp_path / "pub"
    inner = publish.open_inner(H.PASS, json.loads(re.search(r'id="hub-bundle">(.*?)</script>',
                                                             (out / "index.html").read_text(encoding="utf-8"),
                                                             re.S).group(1)))
    pg = inner["page"]
    assert "v2-fo-ask" not in pg and "data-fo-card" not in pg                    # nothing of it on the first load
    opened = 0
    for raw in re.findall(r"data-screen-part='([^']*)'", pg):
        scr = PC.open_part(out, json.loads(_html.unescape(raw)))["html"]
        m = re.search(r'class="v2-fo-root" data-part=\'([^\']*)\'', scr)
        if m:
            assert 'data-section="front"' in PC.open_part(out, json.loads(_html.unescape(m.group(1))))["html"]
            opened += 1
    assert opened == 4
    # the first load without FO1 at all (its script, its CSS, its data): under ~2 KB more with it
    from modules.hub_v2 import front_office as F
    monkeypatch.setattr(F, "JS", "")
    monkeypatch.setattr(F, "PAGE_CSS", "")
    rep0 = _pub(tmp_path, H.synth_payload(), "pub0")
    assert rep["served_bytes"] - rep0["served_bytes"] < 2_000, (rep["served_bytes"], rep0["served_bytes"])


def test_the_publish_check_opens_every_front_office(tmp_path):
    p = FF.add_front(H.synth_payload())
    e = H._archive(tmp_path)
    p["v2"]["issue"]["file"] = e["enc"]
    nl = p["newsletter"]
    nl["archive"] = []
    if nl.get("current"):
        nl["current"] = dict(nl["current"], file=e["enc"])
    rep = PC.check(tmp_path, p, None, tmp_path / "chk", now=H.GEN, terms=H.TERMS, keep_shown=True)
    assert rep["opened"]["front"] == 4
    fo_shown = {k: v for k, v in rep["shown"].items() if 'data-section="front"' in v}
    assert len(fo_shown) == 4 and PC.champion_audit(fo_shown) == []
    assert not [x for x in rep["problems"] if "Front office" in x or "front" in x], rep["problems"]
    assert any("4 Front office parts" in line for line in PC.summary(rep))
