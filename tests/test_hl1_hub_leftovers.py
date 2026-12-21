"""HL1 (claude/HANDOFF_HL1_HUB_LEFTOVERS_2026-12-17.md): the hub's leftovers.

1. The odds chart's Title / Playoffs / Cup toggle (League > Standings): each
   race drawn from its own field of the history's rows, only the runs that kept
   it, one decimal, the tap text naming the race; Playoffs and Cup are parts of
   their own when published.
2. IL steps in Moves: recounted from the day-by-day slots, on made-up rows.
3. Home's join line says "(carried)" for a claim the ledger carried.
4. The Box score's vs projection is the matchup card's pill, one sum; a finished
   week's card has the pill when its first-tip projections are on file.

Made-up leagues only; the last section reads the real state when it is here
(read only, compared, never printed)."""
import copy
import html as _html
import json
import math
import re
from datetime import date, datetime
from pathlib import Path

import pytest

import hub_v2_box_fixture as BF
import hub_v2_league_fixture as LF
import test_hub_v2 as H
from modules import box_score as bx, hub_moves as hm, vs_proj as vp
from modules.hub_v2 import box_parts as bp, data as v2data, home, league as L, market, page, publish_check as PC, text

ROOT = Path(__file__).resolve().parent.parent
M = H.MGRS


@pytest.fixture(scope="module")
def syn():
    return H.synth_payload()


@pytest.fixture(scope="module")
def html():
    return H.render()


# =============================================================================
# 1. the odds chart's toggle
# =============================================================================

def _toggle(h):
    return re.search(r'<section class="lh-card v2-gap8" data-section="title-odds">.*?</section>', h, re.S).group(0)


def test_the_races_fields_are_the_hubs_one_map():
    from modules.hub_state import ODDS_KEY
    assert [k for k, _t, _w in L.RACES] == ["title", "playoff", "cup"] == list(ODDS_KEY)
    assert [t for _k, t, _w in L.RACES] == ["Title", "Playoffs", "Cup"]


@pytest.mark.parametrize("race,key,words", [("title", "title_odds", "Title odds"),
                                            ("playoff", "playoff_odds", "Playoff Champion odds"),
                                            ("cup", "cup_odds", "Cup Champion odds")])
def test_each_race_draws_its_own_odds_by_run_and_names_itself(syn, race, key, words):
    lg = syn["v2"]["league"]
    c = lg["chart"] if race == "title" else lg["races"][race]
    power = syn["power"]
    rows = [r for r in sorted(LF.history_rows(dict(power, run_id=LF.power_run_id(syn))), key=lambda r: r["as_of"])
            if r.get(key)]
    pts = c["points"][-len(rows):]
    assert len(pts) == len(rows) and (race == "title" or len(c["points"]) == len(rows))      # only what a run kept
    for p, r in zip(pts, rows):
        assert p["vals"] == {m: float(v) for m, v in r[key].items()}
        assert p["texts"] == {m: text.chance1(v) for m, v in r[key].items()}                 # one decimal, once
        assert p["body"].startswith(words + ": ")
        for m in M:
            assert f"{m} {text.chance1(r[key][m])}" in p["body"]
    if race != "title":
        assert c["begins"] == f"{words} are kept from {text.day_text(datetime.fromisoformat(rows[0]['as_of']))} on."
        assert not any("report" in p["head"] for p in c["points"])                         # no weekly report has them
    assert c["aria"].startswith(words + " by run")


def test_the_three_charts_share_one_time_axis(syn):
    """A run sits at the same place on every race's chart: switching never moves the weeks."""
    lg = syn["v2"]["league"]
    at = {p["head"].split(" \u00b7 ")[0] + p["head"].split(" \u00b7 ")[1]: p["x"] for p in lg["chart"]["points"]}
    for k in ("playoff", "cup"):
        assert lg["races"][k]["ticks"] == lg["chart"]["ticks"]
        for p in lg["races"][k]["points"]:
            assert at["".join(p["head"].split(" \u00b7 ")[:2])] == p["x"]


def test_a_moved_race_names_its_own_move(syn):
    """The cause in a run's tap text carries that race's change, not the title's."""
    pts = syn["v2"]["league"]["races"]["cup"]["points"]
    hit = [(a, b) for a, b in zip(pts, pts[1:]) if "final:" in b["head"]]
    assert hit
    for a, b in hit:
        moves = {m: b["vals"][m] - a["vals"][m] for m in M}
        top = max(M, key=lambda m: abs(moves[m]))
        assert f"{top} {text.pct_move1(moves[top])[0]}" in b["body"]


def test_a_race_no_run_kept_says_so_and_draws_nothing(syn):
    inp = {"managers": list(M), "weeks": [{"week": 1, "start_date": "2026-10-19", "end_date": "2026-10-25"}],
           "history_rows": [LF._run(datetime(2026, 10, 27, 0, 5, tzinfo=H.TZ), "nightly", 2,
                                    {m: 25.0 for m in M})], "reports": {}, "now": H.GEN, "trades_now": [],
           "season": "2026-27"}
    c = L.chart(inp, {}, H.TZ, "playoff")
    assert c["points"] == [] and c["begins"] == "" and c["empty"] == "No run with Playoff Champion odds yet."
    assert len(L.chart(inp, {}, H.TZ)["points"]) == 1


def test_the_toggle_on_the_page(html):
    s = _toggle(html)
    assert re.findall(r'data-pane="(\w+)" aria-selected="(\w+)">(\w+)<', s) == [
        ("title", "true", "Title"), ("playoff", "false", "Playoffs"), ("cup", "false", "Cup")]
    assert re.findall(r'<div data-pane-of="(\w+)"( hidden)?>', s) == [("title", ""), ("playoff", " hidden"),
                                                                     ("cup", " hidden")]
    assert re.findall(r'data-chart="([\w-]+)"', s) == ["lg-odds", "lg-odds-playoff", "lg-odds-cup"]
    assert 'data-seg="odds"' in s and "Odds over the season" in s
    # the publish check knows the toggle's "Title"; a bare "title" anywhere else still refuses
    assert PC.champion_audit({"x": s}) == []
    assert PC.champion_audit({"x": "<p>Title race</p>"})


def test_published_the_other_two_races_are_parts_of_their_own(tmp_path):
    from modules.hub_v2 import publish
    p = H.synth_payload()
    e = H._archive(tmp_path)
    p["v2"]["issue"]["file"] = e["enc"]
    out = tmp_path / "pub"
    rep = publish.build(tmp_path, p, H.PASS, salt=b"\x01" * 16, out_dir=out, iterations=1000, terms=H.TERMS, now=H.GEN)
    assert {"odds", "odds-playoff", "odds-cup"} <= set(rep["league_parts"]["bytes"])
    pg = PC.open_page((out / "index.html").read_text(encoding="utf-8"), H.PASS)["page"]
    s = _toggle(pg)
    assert "<svg" not in s.split('data-pane-of="title"')[1]                      # no chart in the first load
    for k in ("odds", "odds-playoff", "odds-cup"):
        ref = json.loads(_html.unescape(re.search(rf'data-lhpart-of="{k}" data-part=\'([^\']*)\'', s).group(1)))
        assert f'data-chart="lg-{k}"' in PC.open_part(out, ref)["html"]


# =============================================================================
# 2. IL steps
# =============================================================================

def _log(slots: dict) -> list:
    """{manager: {day: {player: slot}}} as LINEUPS rows."""
    return [{"date": d, "manager": m, "player_name": n, "slot": s} for m, ds in slots.items()
            for d, ps in ds.items() for n, s in ps.items()]


LOG = {"Marcus": {"2026-11-02": {"Al One": "PG", "Bo Two": "IL", "Cy Three": "BN"},
                  "2026-11-03": {"Al One": "PG", "Bo Two": "IL", "Cy Three": "BN"},
                  "2026-11-09": {"Al One": "IL", "Bo Two": "Util", "Cy Three": "BN", "New Guy": "BN"},
                  "2026-11-10": {"Al One": "IL+", "Cy Three": "BN", "New Guy": "IL"}},
       "Dana": {"2026-11-02": {"Di Four": "IL", "Ed Five": "C"}, "2026-11-03": {"Ed Five": "C"}}}


def test_il_steps_are_the_day_by_day_slot_changes():
    got = [(s["day"].isoformat(), s["manager"], s["player"], s["to"]) for s in hm.il_steps(_log(LOG))]
    assert got == [("2026-11-09", "Marcus", "Al One", "il"), ("2026-11-09", "Marcus", "Bo Two", "active"),
                   ("2026-11-10", "Marcus", "New Guy", "il")]
    # in IL on the first logged day: no step; gone from an IL slot (Di Four, dropped): his drop alone;
    # IL to IL+ is no step; a day with no games between two logged days changes nothing


def test_todays_step_comes_from_the_live_slots_only_after_the_last_finished_day():
    live = {"fetched_at": "2026-11-11T05:09:04-08:00", "slots": {"Marcus": ["Cy Three", "New Guy"], "Dana": []}}
    ros = {"Marcus": ["Al One", "Cy Three", "New Guy"], "Dana": ["Ed Five"]}
    new = hm.il_steps(_log(LOG), live, ros)[3:]
    assert [(s["day"].isoformat(), s["player"], s["to"]) for s in new] == [
        ("2026-11-11", "Cy Three", "il"), ("2026-11-11", "Al One", "active")]
    old = dict(live, fetched_at="2026-11-10T23:50:00-08:00")                        # the finished day's log rules
    assert len(hm.il_steps(_log({"Marcus": LOG["Marcus"]}), old, ros)) == 3
    with pytest.raises(hm.MovesError, match="must both name Marcus"):
        hm.il_steps(_log(LOG), dict(live, slots={"Dana": []}), ros)


def test_accents_and_suffixes_are_the_same_player():
    a = {"Marcus": {"2026-11-02": {"Nikola Joki\u0107": "IL", "Ty Ames Jr.": "C"},
                    "2026-11-03": {"Nikola Jokic": "IL", "Ty Ames": "C"}}}
    assert hm.il_steps(_log(a)) == []


def test_a_step_is_an_item_of_its_own_under_its_days_week(tmp_path):
    import test_hub_fa_moves as FM
    steps = [{"day": date(2026, 11, 2), "manager": "Nick", "player": "Hurt Guy", "to": "il"},
             {"day": date(2026, 10, 28), "manager": "Benton", "player": "Back Guy", "to": "active"}]
    base = FM.moves(tmp_path)
    from modules import transaction_log as tlog
    kw = dict(week=3, managers=FM.MGRS, budget=3, mode="shadow")
    args = (tlog.transactions(tmp_path), [FM.VOID, FM.CLAIMED], FM.SCHEDULE, None, FM.COUNTS)
    feed = hm.by_week(*args, **kw, il=steps)
    for t, t0 in zip(feed["weeks"], base["weeks"]):
        assert t["used"] == t0["used"]                                          # a step uses no add
        assert [x for x in t["items"] if x["kind"] != "il"] == t0["items"]      # nothing else moves
    got = {t["key"]: [(x["who"], x["what"], x["day"], x["date"], x["time"]) for x in t["items"] if x["kind"] == "il"]
           for t in feed["weeks"]}
    assert got["3"] == [("Nick", "Hurt Guy to IL", "Mon", "11/2", "")]
    assert got["2"] == [("Benton", "Back Guy off IL", "Wed", "10/28", "")]
    # a pending chat entry of that IL part alone is shown once, as the step; another player's stays
    e = FM.entry(1, "Nick", claim_week=2, window="2026-11-02", claimed="2026-10-30T08:00:00-07:00")
    e["parsed"]["il_place"] = ["Hurt Guy"]
    ledger = lambda f: [x["what"] for t in f["weeks"] for x in t["items"] if x["kind"] == "ledger"]      # noqa: E731
    assert ledger(hm.by_week(*args, **kw, il=steps, ledger_entries=[e])) == []
    assert ledger(hm.by_week(*args, **kw, il=steps[1:], ledger_entries=[e])) == ["Hurt Guy to IL"]
    with pytest.raises(hm.MovesError, match="in no fantasy week"):
        hm.by_week(*args, **kw, il=[dict(steps[0], day=date(2028, 1, 1))])


def test_the_hub_prints_a_step_in_its_own_words_on_both_feeds(html, syn):
    mk = re.search(r'id="mk-moves">.*?</section>', html, re.S).group(0)
    row = re.search(r'<div class="v2-mv" data-ms="Marcus"><span class="v2-mv-mark v2-mv-il" aria-hidden="true">IL</span>'
                    r'.*?</span></span></div>', mk, re.S).group(0)
    seen = " ".join(re.sub(r"<[^>]+>", " ", row).split())
    assert "Marcus Hurt \u2192 IL" in seen and "IL Marcus Hurt" not in seen and "Mon Nov 30" in seen and "PM" not in seen and "AM" not in seen
    team = re.search(r'data-route="teams/Tyler".*?data-pane-of="moves" hidden>(.*?)</section>', html, re.S).group(1)
    seen = " ".join(re.sub(r"<[^>]+>", " ", team).split())
    assert "Tyler Bench IL \u2192 active" in seen
    assert "Mon Nov 23 &middot; <" not in team and "&middot; </span>" not in team          # no empty time
    with pytest.raises(market.MarketError, match="cannot read"):
        market.part_segs({"kind": "il", "marker": "IL", "text": "X parked"})


def test_the_moves_order_of_a_day_puts_the_timeless_step_last():
    mv = {"weeks": [{"key": "9", "label": "Week 9", "used": None, "items": [
        {k: v for k, v in hm.il_item({"day": date(2026, 11, 30), "manager": "Marcus", "player": "P Q", "to": "il"}).items()},
        {"day": "Mon", "date": "11/30", "time": "12:05 AM", "who": "Marcus", "what": "added A B", "note": "",
         "state": "Applied", "kind": "add", "parts": [{"kind": "add", "marker": "+", "text": "added A B"}]}]}]}
    out = market.moves(mv, list(M), date(2026, 10, 19))["items"]
    assert [x["mkind"] for x in out] == ["add", "il"]


# =============================================================================
# 3. Home's "(carried)"
# =============================================================================

def test_homes_join_line_says_carried_for_a_claim_the_ledger_carried(tmp_path, monkeypatch):
    import test_s6_blocked_claims as S6
    from modules import move_ledger as ml
    rows, new, _w = S6.claim_and_carry()
    e = ml.entries(rows, new)[0]
    (tmp_path / "config").mkdir()
    (tmp_path / "data").mkdir()
    (tmp_path / ml.LEDGER_FILE).write_text(json.dumps({"schema": 1, "_comment": "", "rows": rows}), encoding="utf-8")
    plain = home.carried_entries(tmp_path)                        # no state rows yet: nothing carried
    (tmp_path / ml.STATES_FILE).write_text("".join(json.dumps(r, sort_keys=True) + "\n" for r in new), encoding="utf-8")
    assert plain == set() and home.carried_entries(tmp_path) == {e["id"]} and home.carried_entries(None) == set()
    import test_5e as T5
    _w, ctx = T5._world_ctx(date(2026, 11, 24))
    m = ctx["managers"][0]
    claim = {"manager": m, "player": "Wire One", "window": ctx["wk_dates"][ctx["week"] + 1][0].isoformat(),
             "claim_week": ctx["week"] - 1, "entry": e["id"]}
    other = dict(claim, player="Wire Two", entry=e["id"] + 1)
    led = {"live_claims": [claim, other], "dropped": {}}
    subs = {x["player"]: x["sub"] for x in home.window(dict(ctx, ledger=led, base=tmp_path))["moves"]}
    assert re.fullmatch(r"joins Mon \w+ \d+ \(carried\) \u00b7 used one of Week \d+'s adds", subs["Wire One"])
    assert "(carried)" not in subs["Wire Two"]
    assert "base=base" in __import__("inspect").getsource(v2data.home_soft)


# =============================================================================
# 4. vs projection: the Box score and the card
# =============================================================================

@pytest.fixture(scope="module")
def I():
    return BF.inputs()


def _rows(I, m, days):
    return [r for r in I.S.rows if r.manager == m and r.date in days and not r.il and r.had_game and not r.is_injured
            and r.starter]


def _num(t):
    return float(t.replace("\u2212", "-").replace("+", "").replace(",", ""))


def test_the_box_total_is_the_cards_pill_recounted_from_the_logs(I):
    n = 0
    for w in (8, 9):
        for x in bx.week_views(I, w):
            pills = v2data.week_pills(x)
            for s in ("a", "b"):
                m = x[s]
                rs = _rows(I, m, x["banked"])
                want = math.fsum(r.fp - I.projection(r.player) for r in rs)            # independent of both
                part = bp.box_part(x["week"], m, BF.TEAMS, lambda n_: None)
                assert _num(part["total"][2]["t"]) == pytest.approx(want, abs=0.0501)
                tip = pills[s]["tip"]["b"].split(":")[0]
                assert tip == part["total"][2]["t"] and pills[s]["tip"]["b"].split(" in ")[1].startswith(f"{len(rs)} start")
                # the players' +/- are that sum's own rows
                assert math.fsum(p["start"]["pm"] for p in x["week"]["teams"][m]["players"].values()
                                 if p["start"]["pm"] is not None) == pytest.approx(want, abs=0.02)
                # nothing removed: the share the total used to print is in the box's last line
                exp = math.fsum(I.projection(r.player) for r in rs)
                assert f"{text.pct_signed1(100 * want / exp)} vs projection" in part["foot"]
                n += 1
    assert n == 8


def test_a_midweek_projection_change_moves_neither(I):
    """The pill and the box read the week's first-tip projection: today's moving changes nothing."""
    import dataclasses
    J = dataclasses.replace(I, projection=lambda n: 99.0, _weeks={})
    for a, b in zip(bx.week_views(I, 9), bx.week_views(J, 9)):
        assert v2data.week_pills(a) == v2data.week_pills(b)
        assert bp.box_part(a["week"], a["a"], BF.TEAMS, lambda n: None) == bp.box_part(b["week"], a["a"], BF.TEAMS,
                                                                                      lambda n: None)


def test_a_starter_with_no_first_tip_projection_is_left_out_of_both_and_named(I):
    import dataclasses
    x = bx.week_views(I, 9)[0]
    gone = next(iter(p["name"] for p in x["week"]["teams"]["Marcus"]["players"].values() if p["start"]["g"]))
    J = dataclasses.replace(I, _weeks={}, week_projection=lambda w: {
        "of": lambda n: None if n == gone else I.projection(n), "tip": True, "why": ""})
    y = bx.week_views(J, 9)[0]
    part = bp.box_part(y["week"], "Marcus", BF.TEAMS, lambda n: None)
    pill = v2data.week_pills(y)["a"]
    assert pill["tip"]["b"].split(":")[0] == part["total"][2]["t"] and gone in pill["tip"]["f"]
    assert f"no projection: {gone}" in part["foot"]
    row = next(r for r in part["rows"] if r.get("name") == gone and "cells" in r)
    assert row["cells"][1]["t"] == row["cells"][2]["t"] == bp.DASH                      # no grade, no +/-


def test_a_week_with_no_first_tip_projections_has_no_pill_and_keeps_its_box(I, monkeypatch):
    from modules import closing_line
    calls = []

    def tip(base, data, w):
        calls.append(w)
        if w < 8:
            raise closing_line.ClosingRefused("no pre-tip copy")
        return I.projection, {}
    monkeypatch.setattr(vp, "tip_projection", tip)
    of = vp.week_projections(None, None, lambda n: 1.0)
    assert of(7)["tip"] is False and of(7)["of"]("x") == 1.0 and of(7)["why"] == "ClosingRefused: no pre-tip copy"
    assert of(8)["tip"] and of(8)["of"] is I.projection and calls == [7, 8]              # once a week
    x = bx.week_views(I, 7)[0]                                                           # the fixture's week 7 has none
    assert v2data.week_pills(x) is None and bp.box_part(x["week"], x["a"], BF.TEAMS, lambda n: None)["total"][2]["t"]
    assert bp.grade_rule(I.cfg, [1, 2, 3, 4, 5]).endswith(" Weeks 1\u20135: today's projections (none were kept at the start).")
    assert " Week 7: today's" in bp.grade_rule(I.cfg, [7]) and "today's" not in bp.grade_rule(I.cfg)


def test_the_finished_cards_have_the_pill(html, syn):
    cards = re.findall(r'<div class="lh-card v2-mcard" data-last="(w\d+-\d+)"[^>]*>(.*?)</span></span></div>', html, re.S)
    assert cards
    by = {c["id"]: c for c in syn["v2"]["last"]["cards"]}
    for cid, h in cards:
        c = by.get(cid)
        if c is None:
            continue
        assert h.count('class="v2-mc-pill v2-mc-pill--') == 2 and h.count("v2-mc-res") >= 2
        for s in ("a", "b"):
            assert f'>{c["vsp"][s]["text"]}</button>' in h
            assert f'data-tip-b="{c["vsp"][s]["tip"]["b"]}"' in h
    # a week with none on file: the card as before
    assert all(c["vsp"] is None for c in syn["v2"]["box"]["past"]["7"]["cards"])


def test_the_scores_are_one_size_up_on_every_card_of_the_family():
    css = page.LAYOUT_CSS
    r = re.search(r"\.v2-mc-score\{([^}]*)\}", css).group(1)
    for k in ("size", "lh", "weight", "ls"):
        assert f"var(--type-display-hero-{k})" in r
    assert "display-xl" not in r


# =============================================================================
# the real state, when it is here (read only; compared, nothing printed)
# =============================================================================

def _real(*rel):
    if not all((ROOT / r).is_file() for r in rel):
        pytest.skip("no league state here")


def test_real_the_three_races_last_points_are_the_latest_runs():
    _real("output/title_odds_history.jsonl", "output/title_odds_latest.json")
    from modules import title_odds_history as toh
    rows = toh.read(ROOT)
    latest = json.loads((ROOT / "output" / "title_odds_latest.json").read_text(encoding="utf-8"))
    if rows[-1]["run_id"] != latest["run_id"]:
        pytest.skip("the history's last row is another run's")
    ms = list(latest["title_odds"])
    inp = {"managers": ms, "weeks": json.loads((ROOT / "config" / "SCHEDULE.json").read_text(encoding="utf-8"))["weeks"],
           "history_rows": rows, "reports": {}, "now": datetime.fromisoformat(latest["as_of"]), "trades_now": [],
           "season": "x"}
    from modules.hub_state import ODDS_KEY
    from modules.league_clock import league_tz
    for k, _tab, _w in L.RACES:
        c = L.chart(inp, {}, league_tz(), k)
        assert c["points"][-1]["vals"] == {m: float(latest[ODDS_KEY[k]][m]) for m in ms}
        assert len(c["points"]) == sum(1 for r in rows if r.get(ODDS_KEY[k]))


def test_real_il_steps_replay_to_yahoos_own_il_slots():
    """Every step applied in order from the season's first day gives exactly the IL slots Yahoo's snapshots hold: at
    each close on file and now."""
    _real("data/LINEUPS.xlsx", "data/IL_SLOTS.json", "config/ROSTERS.json")
    from modules.data_loader import load_lineups, PlayerIndex
    steps = hm.read_il_steps(ROOT)
    lu = load_lineups(ROOT / "data" / "LINEUPS.xlsx")
    first = lu["date"].min()
    start = {m: set(g["player_name"][g["slot"].isin(["IL", "IL+"])]) for m, g in lu[lu["date"] == first].groupby("manager")}
    on = {(d, m): set(g["player_name"]) for (d, m), g in lu.groupby(["date", "manager"])}
    sched = {int(w["week"]): str(w["start_date"])[:10] for w in json.loads(
        (ROOT / "config" / "SCHEDULE.json").read_text(encoding="utf-8"))["weeks"]}
    snaps = [(sched[int(re.search(r"week(\d+)", f.stem).group(1))], json.loads(f.read_text(encoding="utf-8")))
             for f in sorted((ROOT / "config" / "snapshots" / "close").glob("IL_SLOTS_week*.json"))]
    now = json.loads((ROOT / "data" / "IL_SLOTS.json").read_text(encoding="utf-8"))
    ros = json.loads((ROOT / "config" / "ROSTERS.json").read_text(encoding="utf-8"))["rosters"]
    n = 0
    for day, blob in snaps + [(now["fetched_at"][:10], now)]:
        if day not in set(lu["date"]) and blob is not now:
            continue
        for m, want in blob["slots"].items():
            il = set(start[m])
            for s in steps:
                if s["manager"] == m and s["day"].isoformat() <= day:
                    (il.add if s["to"] == "il" else il.discard)(s["player"])
            here = on.get((day, m)) or set(ros[m])
            il = {p for p in il if PlayerIndex({x: 1 for x in here}).get(p)}              # dropped since: his drop's row
            assert len(il) == len(want) and all(PlayerIndex({x: 1 for x in il}).get(p) for p in want), day
            n += 1
    assert n >= 4


def test_moves_shows_only_the_il_steps_made_in_a_window():
    """Nick 12-17: a step on a day that isn't a week's first Monday is against rule 4 and stays out of Moves."""
    from datetime import date
    sched = {"weeks": [{"week": 7, "start_date": "2026-11-30"}, {"week": 8, "start_date": "2026-12-14"}]}
    steps = [{"day": date(2026, 11, 29), "manager": "Marcus", "player": "A", "to": "il"},
             {"day": date(2026, 11, 30), "manager": "Marcus", "player": "B", "to": "il"},
             {"day": date(2026, 12, 7), "manager": "Dana", "player": "C", "to": "active"},
             {"day": date(2026, 12, 14), "manager": "Dana", "player": "D", "to": "active"}]
    assert [s["player"] for s in hm.window_il_steps(steps, sched)] == ["B", "D"]
    with pytest.raises(hm.MovesError):
        hm.window_il_steps(steps, {})


def test_a_chat_trade_entry_with_picks_shows_in_moves_as_a_trade_of_both_managers():
    """12-20: the first chat trade entry (TR1's pick form) broke the hub: the ledger's feed
    item (kind "ledger", who "Trade:") was read as one manager's move named "Trade:"."""
    from datetime import datetime
    from modules import move_ledger as ml
    e = {"kind": "trade", "id": 12, "claim_week": 8, "window_week": 9,
         "parsed": {"sides": [{"manager": "Marcus", "gets": ["Ned Hale", "Ike Moss"], "picks": ["2027 4th (Dana)"]},
                              {"manager": "Dana", "gets": ["Tyler Bench"], "picks": ["2027 3rd (Marcus)"]}]}}
    it = ml.feed_item(e, "pending", datetime(2026, 12, 20, 13, 26), date(2026, 12, 21))
    assert it["kind"] == "ledger" and it["who"] == "Trade:"
    assert market.is_trade(it)
    mv = {"weeks": [{"key": "8", "label": "Week 8", "used": None, "items": [it]}]}
    out = market.moves(mv, list(M), date(2026, 10, 19))["items"]
    assert len(out) == 1 and sorted(out[0]["ms"]) == ["Dana", "Marcus"]
    assert out[0]["head"] == "Trade" and out[0]["mkind"] == "trade"
    seen = " ".join(s["t"] for p in out[0]["parts"] for s in p["segs"])
    assert "Marcus gets Ned Hale, Ike Moss, 2027 4th (Dana)" in seen and "2027 3rd (Marcus)" in seen
    # a one-manager move is still one manager's, and an unknown one still refuses
    assert not market.is_trade({"kind": "ledger", "who": "Dana", "parts": [{"kind": "drop", "text": "dropped X"}]})
    bad = dict(it, parts=[{"kind": "trade", "marker": "", "text": "Nobody gets X"}])
    with pytest.raises(market.MarketError, match="names no manager"):
        market.moves({"weeks": [{"key": "8", "label": "Week 8", "used": None, "items": [bad]}]}, list(M), date(2026, 10, 19))


def test_last_weeks_final_margin_is_the_gap_of_the_printed_scores_both_ways():
    """12-21: week 8's Nick 1556.0500000000002 / Hayden 1599.7499999999995 printed 1,556.0 /
    1,599.8, but hub_matchups' result line said 43.6 (round()) and the v2 hub's said 43.8; the
    v2 hub refused the 1:01 and 1:35 AM nightlies. Both now take the printed scores' gap."""
    from modules import hub_charts as hc
    from modules.hub_v2.text import num1, printed1
    fa, fb = 1556.0500000000002, 1599.7499999999995
    assert (hc.pts(fa), hc.pts(fb)) == ("1,556.0", "1,599.8")
    assert hc._printed_gap(fa, fb) == hc.pts(abs(printed1(fa) - printed1(fb))) == "43.8"
    import inspect
    from modules import hub_matchups
    src = inspect.getsource(hub_matchups)
    assert 'result = (f"Final: {lead} by {hc._printed_gap(fa, fb)}"' in src
