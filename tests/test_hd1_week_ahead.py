"""HD1 (claude/HANDOFF_HD1_HOME_AND_MATCHUPS_2026-12-21.md): "The week ahead" card on a matchup's Summary, the final
card's O/U tile, Monday's early look. Made-up league only (tests/hub_5d2_world.py, tests/test_hub_v2.py)."""

import copy
import json
import re
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace

import pytest

import hub_5d2_world as W
import hub_v2_sched_fixture as SF
import test_hub_v2 as H
from modules import hub_matchups as hm
from modules.hub_v2 import data as v2data, page, schedule, view, week_ahead as wa
from modules.hub_v2.ranges import rng
from hub_names import plain                            # NB3: a name's color is tests/test_nb3_names.py's

TZ = timezone(timedelta(hours=-8))
MON, WED, SUN = date(2026, 11, 23), date(2026, 11, 25), date(2026, 11, 29)      # week 6, seven days
NOW = {"Marcus": "0.0", "Tyler": "0.0"}


def league(today, a="Marcus", b="Tyler", now=("0.0", "0.0"), proj=("1,512.7", "1,681.0"), tip=None, change=None):
    """(ctx, the matchup, its payload card): the made-up league on `today`, the matchup's nights as data.build makes
    them from the same source."""
    w = W.world(today=today)
    if change:
        change(w)
    src, week = w["src"], w["week"]
    days = w["wk_dates"][week]
    nights = []
    for d in days:
        if d < today:
            nights.append({"iso": d.isoformat(), "k": "b", "a": 120.5, "b": 100.0})
        else:
            nights.append({"iso": d.isoformat(), "k": "p", "a": 100.0, "b": 90.0,
                           "sa": rng(*src.day(a, d).starts), "sb": rng(*src.day(b, d).starts)})
    sched = tip and {"games": []}
    ctx = {"ranges": src, "week": week, "today": today, "now": tip, "data": SimpleNamespace(nba_schedule=sched)}
    mu = {"id": "w6-0", "a": a, "b": b, "nights": v2data.night_cells(nights, a, b)}
    side = lambda m, i: {"manager": m, "now": now[i], "proj": proj[i]}
    return ctx, mu, {"a": side(a, 0), "b": side(b, 1)}, w


def rows(x):
    return {r["k"]: r for r in x["rows"]}


# ---- the table agrees with the page (s.3)

@pytest.mark.parametrize("today", [MON, WED, SUN])
def test_points_left_plus_the_score_is_the_headers_proj(today):
    ctx, mu, c, _w = league(today, now=("612.3", "640.8") if today != MON else ("0.0", "0.0"))
    r = rows(wa.card(mu, c, ctx))["left"]
    for s in ("a", "b"):
        assert round(wa._val(r[s]) + wa._val(c[s]["now"]), 1) == wa._val(c[s]["proj"])


@pytest.mark.parametrize("today", [MON, WED, SUN])
def test_starts_left_is_the_sum_of_the_nights(today):
    ctx, mu, c, _w = league(today)
    r = rows(wa.card(mu, c, ctx))["starts"]
    for s in ("a", "b"):
        assert r[s] == rng(*wa.night_sum(mu["nights"], s)) and r[s] != "0"
    mu["nights"][-1]["sa"] = "99"
    with pytest.raises(wa.AheadError, match="Marcus.*night chart"):
        wa.card(mu, c, ctx)


def test_the_counts_are_team_schedules_and_starts_plus_overflow_is_games():
    sctx = SF.sched_ctx(today=WED)
    sched, _nw = schedule.build(sctx)
    ctx, mu, c, _w = league(WED)
    r = rows(wa.card(mu, c, ctx))
    for s, m in (("a", "Marcus"), ("b", "Tyler")):
        pane = sched["teams"][m]["panes"][0]
        tile = {t["k"]: t["v"] for t in pane["tiles"]}
        assert pane["w"] == 6
        assert (r["starts"][s], r["games"][s], r["over"][s]) == (tile["starts"], tile["games"], tile["idle"])
        t = ctx["ranges"].team(m, [d for d in W.week_dates()[6] if d >= WED])
        assert [x + y for x, y in zip(t.starts, (t.games[0] - t.starts[0], t.games[1] - t.starts[1]))] == list(t.games)


def test_projected_per_start_is_points_left_over_the_middle_of_starts_left():
    ctx, mu, c, _w = league(WED, now=("300.0", "310.0"))
    r = rows(wa.card(mu, c, ctx))
    for s in ("a", "b"):
        lo, hi = wa.night_sum(mu["nights"], s)
        assert abs(wa._val(r["per"][s]) - wa._val(r["left"][s]) / ((lo + hi) / 2)) <= 0.0501


def test_the_same_plan_as_the_line_and_the_win_chance():
    """The players the card counts are the ones the line prices this week: roster_plan's current week, which is the
    rosters and IL slots as they stand once the window has closed (while Monday's window is open the line may also play
    the window's own moves; Team > Schedule and the night chart don't: HD1's result, s.3)."""
    from modules import roster_plan as rp
    from modules.data_loader import PlayerIndex
    from test_roster_plan import RULES, GP
    ctx, mu, c, w = league(WED)
    plan = rp.build(start_week=6, il_slots=w["il"], rosters=w["rosters"], windows=[], players=PlayerIndex({}),
                    statuses=w["tags"], rules=RULES, standin_gp=GP)[6]
    src, days = w["src"], [d for d in w["wk_dates"][6] if d >= WED]
    x = rows(wa.card(mu, c, ctx))
    for s, m in (("a", "Marcus"), ("b", "Tyler")):
        lo = hi = 0
        for d in days:                              # the page's fill on the line's own active players
            by = {}
            for n in plan[m]["active"]:
                by.setdefault(src.av.grid_status(n, d), []).append(n)
            sure = by.get("plays", [])
            from modules.hub_v2.ranges import fill
            lo, hi = lo + len(fill(src.av, sure)[0]), hi + len(fill(src.av, sure + by.get("maybe", []))[0])
        assert x["starts"][s] == rng(lo, hi)


# ---- Monday, midweek, Sunday, finished

def test_monday_before_the_tip():
    ctx, mu, c, _w = league(MON)
    x = wa.card(mu, c, ctx, monday={"Marcus": {"starts": "44"}})
    assert (x["title"], x["sub"]) == ("The week ahead", "6 nights left")          # no NBA games on the Thursday
    assert all(r["was_a"] == r["was_b"] == "" for r in x["rows"])


def test_the_title_turns_at_the_weeks_first_tip(monkeypatch):
    from modules import price_lock
    tip = datetime(2026, 11, 23, 16, 0, tzinfo=TZ)
    monkeypatch.setattr(price_lock, "first_tip", lambda d, s=None: tip if d == MON else None)
    for now, title in ((tip - timedelta(minutes=1), "The week ahead"), (tip, "The rest of the week")):
        ctx, mu, c, _w = league(MON, tip=now)
        x = wa.card(mu, c, ctx)
        assert x["title"] == title and x["sub"] == "6 nights left"          # nothing banked: nobody leads


def test_midweek_the_was_numbers_and_the_leader():
    ctx, mu, c, _w = league(WED, now=("612.3", "640.8"))
    mon = {"Marcus": {"starts": "44", "games": "47", "over": "3", "left": "1,512.7"}}
    x = wa.card(mu, c, ctx, monday=mon)
    assert x["title"] == "The rest of the week"
    assert x["sub"].endswith("nights left \u00b7 Tyler leads by 28.5") and "Tyler leads by 28.5" in x["sub"]
    r = rows(x)
    assert [r[k]["was_a"] for k in ("starts", "games", "over", "per", "left")] == \
        ["was 44", "was 47", "was 3", "", "was 1,512.7"]
    assert all(r[k]["was_b"] == "" for k in r)                               # no record for Tyler: nothing made up
    assert all(y["was_a"] == "" for y in wa.card(mu, c, ctx)["rows"])        # no record at all


def test_sunday_one_night_left_and_a_tied_score():
    ctx, mu, c, _w = league(SUN, now=("1,200.0", "1,200.0"))
    assert wa.card(mu, c, ctx)["sub"] == "1 night left \u00b7 tied at 1,200.0"


def test_a_finished_week_has_no_card():
    ctx, mu, c, _w = league(SUN)
    for n in mu["nights"]:
        n["k"] = "b"
    assert wa.card(mu, c, ctx) is None


def test_the_better_number():
    n = lambda t, v: {"text": {"starts": t, "over": t}, "val": {"starts": v, "over": v}}
    assert wa.better("starts", n("44", 44), n("41", 41)) == "a" and wa.better("over", n("44", 44), n("41", 41)) == "b"
    assert wa.better("starts", n("44", 44), n("44", 44)) == ""
    assert wa.better("starts", n("43\u201345", 44), n("44", 44)) == ""       # the range's middle is the other's number
    assert wa.better("starts", n("40\u201341", 40.5), n("40", 40)) == "a"
    assert wa.better("starts", n("\u2014", None), n("40", 40)) == ""


# ---- what could swing it

def test_the_chips_by_status(monkeypatch):
    w = W.world(today=MON)
    av, days = w["av"], w["wk_dates"][6]
    ch = {c["name"]: c for c in wa.swing_chips(av, W.MGRS, days)}
    g = lambda n: sum(av.has_game(n, d) for d in days)
    for m in W.MGRS:
        q = w["rosters"][m][3]
        assert (ch[q]["tag"], ch[q]["kind"], ch[q]["text"]) == ("Q", "q", wa._plural(g(q), "game"))
        assert not any(n in ch for n in w["il"][m])
    d6, o = w["rosters"]["Marcus"][6], w["rosters"]["Tyler"][2]
    assert ch[d6]["tag"] == "D" and (ch[o]["tag"], ch[o]["kind"]) == ("O", "out") and g(o) > 1
    pts = [c["_pts"] for c in wa.swing_chips(av, W.MGRS, days)]
    assert pts == sorted(pts, reverse=True)
    # an O with one game left misses it: Who's missing, not here
    last = [d for d in days if av.has_game(o, d)][-1]
    assert o not in {c["name"] for c in wa.swing_chips(av, W.MGRS, [last])}


def with_entries(today, **kw):
    """The league with injury entries, rest entries or limits on healthy players."""
    w = W.world(today=today)
    av = w["av"]
    over = {"players": list(w["overrides"]["players"]) + kw.get("players", []), "minutes": kw.get("minutes", [])}
    from modules.hub_state import Availability
    return w, Availability(w["rosters"], w["il"], w["tags"], over, w["week"], w["info"], w["team_dates"],
                           {k: (v[0], v[-1]) for k, v in w["wk_dates"].items()}, today, {}, {"rest": kw.get("rest", {})})


def test_rest_entries_limits_and_injury_entries():
    w0 = W.world(today=MON)
    days, ros = w0["wk_dates"][6], w0["rosters"]["Marcus"]
    b2b = next(n for m in W.MGRS for n in w0["rosters"][m] if n not in w0["tags"] and n not in w0["il"][m] and
               any(d + timedelta(days=1) in w0["team_dates"][w0["info"][n]["nba_team"]] and d + timedelta(days=1) in days
                   for d in days if w0["av"].has_game(n, d)))
    healthy = [n for n in ros if n not in w0["tags"] and n not in w0["il"]["Marcus"] and n != b2b]
    lim, one, gone, back = healthy[:4]
    gd = lambda n: [d for d in days if w0["av"].has_game(n, d)]
    w, av = with_entries(
        MON, rest={b2b: {"kind": "b2b"}, one: {"kind": "one_in", "n": 4}},
        minutes=[{"player_name": lim, "nba_team": w0["info"][lim]["nba_team"], "limit": 17, "from": MON.isoformat(),
                  "games": 1, "until": None, "usual": 34.0}],
        players=[{"player_name": gone, "out_weeks": [6]},
                 {"player_name": back, "return_date": (gd(back)[0] + timedelta(days=1)).isoformat()}])
    ch = {c["name"]: c for c in wa.swing_chips(av, W.MGRS, days)}
    n = sum(av.rests(b2b, d) for d in gd(b2b))
    assert n and ch[b2b]["text"] == f"sits back-to-backs \u00b7 {n} of {len(gd(b2b))}" and ch[b2b]["tag"] == ""
    assert ch[one]["text"] == f"sits 1 in 4 \u00b7 {wa._plural(len(gd(one)), 'game')}"
    assert ch[lim]["text"] == f"17-minute limit \u00b7 1 of {len(gd(lim))}"
    assert ch[lim]["_pts"] == pytest.approx(w["info"][lim]["proj_fppg"] * 0.5)
    assert gone not in ch and back not in ch                        # out all week; a known return date


def test_the_cap_the_more_and_the_short_names():
    ctx, mu, c, w = league(MON)
    many = [{"m": "Marcus", "name": f"Player Long-Surname{i}", "tag": "Q", "kind": "q", "text": "3 games", "_pts": 99 - i}
            for i in range(9)]
    real, wa.swing_chips = wa.swing_chips, lambda *a, **k: many
    try:
        x = wa.card(mu, c, ctx)
    finally:
        wa.swing_chips = real
    assert wa.card(mu, c, ctx)["more"] == ""
    assert len(x["chips"]) == wa.CHIP_CAP == 6 and x["more"] == "+3 more" and x["chips"][0]["name"] == "Player Long-Surname0"
    assert wa.shorts(["Al Webb", "Bo Webb", "Cy Hale"]) == {"Al Webb": "Al Webb", "Bo Webb": "Bo Webb", "Cy Hale": "Hale"}


def test_players_to_watch_come_from_the_fill():
    ctx, mu, c, w = league(MON)
    src, days = w["src"], w["wk_dates"][6]
    x = wa.card(mu, c, ctx)
    for s, m in (("a", "Marcus"), ("b", "Tyler")):
        st = src.player_starts(m, days)
        want = sorted(st, key=lambda n: (-st[n] * w["info"][n]["proj_fppg"], n))[:3]
        assert [p["name"] for p in x["watch"][s]] == want
        assert x["watch"][s][0]["text"] == f"{wa._plural(st[want[0]], 'game')} \u00b7 {w['info'][want[0]]['proj_fppg']:.1f} a night"
    il = w["il"]["Marcus"][0]                      # the best player in an IL slot won't start: not listed
    w["info"][il]["proj_fppg"] = 99.0
    assert il not in [p["name"] for p in wa.watch(src, "Marcus", days)]


# ---- attach: the payload, softly

def payload_with_card(today=H.GEN.date(), monday=None, tmp=None):
    p = H.synth_payload()
    ctx = SF.sched_ctx(p, week_shift=SF.SHIFT)
    src = ctx["ranges"]
    for mu in p["v2"]["matchups"]:
        for n in mu["nights"]:
            d = date.fromisoformat(n["iso"])
            if n["k"] == "p":
                n["sa"], n["sb"] = rng(*src.day(mu["a"], d).starts), rng(*src.day(mu["b"], d).starts)
        have = {n["iso"] for n in mu["nights"]}
        for d in src.wk_dates[9]:                  # the made-up week 9 is a 14-day week
            if d.isoformat() not in have:
                mu["nights"].append(dict(mu["nights"][-1], iso=d.isoformat(), sa=rng(*src.day(mu["a"], d).starts),
                                         sb=rng(*src.day(mu["b"], d).starts)))
    for mu in p["v2"]["matchups"]:                 # the fixture banks Wed; Team > Schedule counts from Wed
        n = next(x for x in mu["nights"] if x["iso"] == "2026-12-02")
        n.update(k="p", sa=rng(*src.day(mu["a"], date(2026, 12, 2)).starts), sb=rng(*src.day(mu["b"], date(2026, 12, 2)).starts))
    return p, ctx


def test_attach_and_the_page(tmp_path):
    p, ctx = payload_with_card()
    (tmp_path / "output").mkdir()
    rec = {"schema": 1, "week": 9, "at": "x", "run_id": "r",
           "teams": {m: {"starts": "88", "games": "95", "over": "7", "left": "3,000.0"} for m in H.MGRS}}
    (tmp_path / wa.RECORD).write_text(json.dumps(rec), encoding="utf-8")
    wa.attach(p, ctx, base=tmp_path)
    assert "ahead_error" not in p["v2"], p["v2"].get("ahead_error")
    json.dumps(p["v2"]["matchups"])
    h = page.render(view.build(copy.deepcopy(p), mode="preview", now=H.GEN + timedelta(hours=2)))
    i = h.index('data-route="matchups/w9-0"')
    s = plain(h[i:h.index('data-pane-of="win"', i)])
    assert re.findall(r'data-section="(\w+)"', s)[:2] == ["ahead", "nights"]
    card = s[s.index('data-section="ahead"'):s.index('data-section="nights"')]
    assert re.findall(r'<th scope="row">([^<]+)</th>', card) == \
        ["Starts left", "Games left", "Overflow", "Projected per start", "Projected points left"]
    assert card.count("was 88") == 2 and "The rest of the week" in card and "Marcus leads by 60.0" in card
    assert "Players to watch" in card and card.count(" a night") == 6
    assert "What could swing it" in card and '<b class="v2-wa-tag--q">Q</b>' in card
    # every number the card prints is a payload string
    known = " ".join(H.strings(p))
    text = re.sub(r'<span class="lh-info__pop".*?</span>', " ", card, flags=re.S)
    for n in re.findall(r"\d+(?:[.,]\d+)*", H.visible_text(text)):
        assert n in known, n
    # not on a finished week's page
    j = h.index('data-route="matchups/w8-0"')
    assert 'data-section="ahead"' not in h[j:h.index('data-pane-of="win"', j)]
    assert not H.tap_violations(h)


def test_no_chips_hides_the_row_and_no_key_hides_the_card():
    p, ctx = payload_with_card()
    wa.attach(p, ctx)
    for mu in p["v2"]["matchups"]:
        mu["ahead"]["chips"], mu["ahead"]["more"] = [], ""
    h = page.render(view.build(p, mode="preview", now=H.GEN))
    assert 'data-section="ahead"' in h and "What could swing it" not in h
    assert 'data-section="ahead"' not in H.render()               # a payload built before the join: no card, no error


def test_a_failure_is_soft_and_says_why():
    p, ctx = payload_with_card()
    p["v2"]["matchups"][1]["nights"][-1]["sa"] = "99"
    said = []
    wa.attach(p, ctx, echo=said.append)
    assert all(mu["ahead"] is None for mu in p["v2"]["matchups"])
    assert "AheadError" in p["v2"]["ahead_error"] and said
    page.render(view.build(p, mode="preview", now=H.GEN))


# ---- Monday's record

def test_mondays_record_is_written_once_after_the_close(tmp_path, monkeypatch):
    from modules import price_lock
    (tmp_path / "output").mkdir()
    ctx, mu, c, _w = league(MON)
    mu["ahead"] = wa.card(mu, c, ctx)
    close = datetime(2026, 11, 23, 19, 25, tzinfo=TZ)
    monkeypatch.setattr(price_lock, "window_close", lambda d, s=None: close)
    go = lambda now: wa.write_monday(tmp_path, {"week": 6}, [mu], {}, now, "run-1")
    assert go(close - timedelta(minutes=1)) == "" and wa.read_monday(tmp_path, 6) is None
    assert "kept (week 6)" in go(close)
    got, r = wa.read_monday(tmp_path, 6), rows(mu["ahead"])
    assert got["Marcus"] == {k: r[k]["a"] for k in ("starts", "games", "over", "left")}
    was = json.loads((tmp_path / wa.RECORD).read_text(encoding="utf-8"))
    r["starts"]["a"] = "1"
    assert go(close + timedelta(hours=1)) == "" and json.loads((tmp_path / wa.RECORD).read_text(encoding="utf-8")) == was
    assert go(close + timedelta(days=1)) == ""                     # Tuesday: never made from a later roster
    assert wa.read_monday(tmp_path, 7) is None                     # another week's is not this week's


def test_a_bad_record_raises(tmp_path):
    (tmp_path / "output").mkdir()
    (tmp_path / wa.RECORD).write_text("[]", encoding="utf-8")
    with pytest.raises(wa.AheadError):
        wa.read_monday(tmp_path, 6)


# ---- the O/U tile (s.2)

@pytest.mark.parametrize("total,a,b,label,value,ctx", [
    ("3,420.0", "1,556.0", "1,599.8", "O/U 3,420.0", "Under", "Final total 3,155.8"),
    ("3,100.0", "1,556.0", "1,599.8", "O/U 3,100.0", "Over", "Final total 3,155.8"),
    ("3,155.8", "1,556.0", "1,599.8", "O/U 3,155.8", "Push", "Final total 3,155.8"),
    (None, "1,556.0", "1,599.8", "O/U", "No line", "")])
def test_the_ou_tile(total, a, b, label, value, ctx):
    assert wa.ou_tile(total, a, b) == {"label": label, "value": value, "ctx": ctx}


def test_every_final_card_has_it():
    p = H.synth_payload()
    vm = view.build(copy.deepcopy(p), mode="preview", now=H.GEN)
    cards = list(vm["last"]["cards"])
    for w in vm["mweeks"]["weeks"].values():
        if w.get("kind") != "future":
            cards += w["list"]["cards"]
    assert len(cards) > 2
    for c in cards:
        assert [t["label"].split(" ")[0] for t in c["tiles"]] == ["Line", "Margin", "O/U"]
        ft = c["tiles"][2]["ctx"]
        if not c["lines"]["rows"]:
            assert c["tiles"][2] == {"label": "O/U", "value": "No line", "ctx": ""} and "Final total" not in page.final_mcard(c)
            continue
        assert ft == f"Final total {wa.final_total(c['sides'][0]['score'], c['sides'][1]['score'])}"
        assert all(r["ctx"] == ft for r in c["lines"]["rows"] if r["label"] == "Total")
        assert ft in page.final_mcard(c) and "Covered" not in page.final_mcard(c)


# ---- Monday's early look (s.4)

LN = {"manager_a": "Dana", "manager_b": "Marcus", "spread_a": -168.5, "spread_b": 168.5, "over_under": 3190}
WAIT = {"state": "waiting", "text": hm.WAITING, "by": {}}


def test_the_early_look_before_the_line_with_it_and_after_the_newsletter():
    before = hm.preview_paras(WAIT, "Marcus", "Dana")
    assert before == [{"head": "Monday's preview", "text": hm.WAITING}]
    assert hm.preview_paras(WAIT, "Marcus", "Dana", dict(LN, over_under=None), True) == before
    tonight = hm.preview_paras(WAIT, "Marcus", "Dana", LN, True)
    assert tonight == [{"head": "Early look", "text": "Dana is favored by 168.5 (O/U 3,190.0). "
                                                      "The full preview comes with tonight's newsletter."}]
    assert hm.preview_paras(WAIT, "Marcus", "Dana", LN)[0]["text"].endswith("comes with the newsletter.")
    issue = {"state": "issue", "text": "", "by": {("Dana", "Marcus"): {"paragraphs": ["As published."], "line": "x"}}}
    assert hm.preview_paras(issue, "Marcus", "Dana", LN, True) == hm.preview_paras(issue, "Marcus", "Dana")
    even = hm.early_look(dict(LN, spread_a=0.0, spread_b=0.0), "Marcus", "Dana", True)
    assert even.startswith("Marcus against Dana is a pick'em (O/U 3,190.0). ") and "favored" not in even


def test_the_early_looks_heading_on_the_page():
    tl = lambda paras: view.early_look(v2data.timeline_view(v2data.timeline(paras, []), "Marcus", "Dana", None))
    assert [x["eyebrow"] for x in tl(hm.preview_paras(WAIT, "Marcus", "Dana", LN, True))] == ["Early look"]
    assert [x["eyebrow"] for x in tl(hm.preview_paras(WAIT, "Marcus", "Dana"))] == ["Monday\u2019s preview"]
    night = {"head": "Tonight's update \u00b7 Tue 12-01", "night": "2026-11-30", "text": "Dana leads.", "f": None}
    assert [x["kind"] for x in tl([night] + hm.preview_paras(WAIT, "Marcus", "Dana", LN))] == ["night", "preview"]


def test_the_hub_step_keeps_mondays_numbers_softly():
    """The nightly's hub step writes the record after the payload, from the matchups its side file took out."""
    src = (Path(__file__).resolve().parents[1] / "modules" / "nightly.py").read_text(encoding="utf-8")
    step = src[src.index("    def step_hub(self):"):]
    step = step[:step.index("\n    def ", 10)]
    assert step.index("hub_state.write(self.base, payload)") < step.index("_wa.write_monday(self.base, payload, mus_")
    assert '(players_out.get("moved") or {}).get("matchups")' in step and "+ fa_rec_note + wa_note" in step
    assert "WEEK-AHEAD RECORD NOT WRITTEN" in step
