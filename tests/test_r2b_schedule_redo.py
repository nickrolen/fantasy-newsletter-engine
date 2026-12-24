"""R2b (2026-12-14): the Team > Schedule redo (claude/HANDOFF_R2B_SCHEDULE_REDO_2026-12-14.md;
the mock Nick approved 12-13, screens C and D). Synthetic only: the made-up league of
tests/hub_5d2_world.py through the real engine (modules/hub_v2/schedule.build) and the real
renderer (modules/hub_v2/page_sched.schedule_pane).

Accuracy first: every number is recounted from the payload against the range source
(hub_v2/ranges.py) or the week dates, and nothing today's Schedule printed is dropped."""

import copy
import html
import re
import statistics
from datetime import date

import pytest

import hub_5d2_world as W
import hub_v2_sched_fixture as SF
from modules.hub_v2 import schedule as S, ranges as R, page_sched as PS

T = {"cls": "lh-t-blue", "slot": "blue"}
DOT = "·"


def _pane(sched: dict, m: str, info=None) -> str:
    return PS.schedule_pane({"weeks": sched["weeks"], "open": sched["open"], "note": sched["note"],
                             "team": sched["teams"][m]}, T, lambda n, c: f'<button class="lh-name v2-tap">{n}</button>',
                            info=info)


def _info(key: str, meta: str = "") -> str:
    return f'<span class="lh-info" data-tipkey="{key}"></span>'


def _week_html(h: str, w) -> str:
    m = re.search(r'<div class="v2-swpane v2-sw-pane" data-swpane="' + str(w) + r'"[^>]*>(.*?)(?=<div class="v2-swpane|$)',
                  h, re.S)
    assert m, w
    return m.group(1)


@pytest.fixture(scope="module")
def built():
    ctx = SF.sched_ctx()
    sched, nw = S.build(ctx)
    return ctx, sched, nw


# =============================================================================
# the week chips and the week card (screen C)
# =============================================================================

def test_week_chips_carry_each_weeks_startable_and_a_playoffs_chip(built):
    ctx, sched, _nw = built
    for m in W.MGRS:
        h = _pane(sched, m)
        chips = re.findall(r'<button type="button" class="v2-wchip" data-swk="([^"]+)" aria-pressed="(true|false)">'
                           r'<span>([^<]*)</span><b>([^<]*)</b></button>', h)
        assert [c[0] for c in chips] == [str(w["w"]) for w in sched["weeks"]] + ["po"]
        for (k, pressed, lab, num), w, row in zip(chips, sched["weeks"], sched["teams"][m]["ov"]):
            assert lab == w["chip"] and num == row["starts"]
            assert (pressed == "true") == (sched["weeks"].index(w) == sched["open"])
        assert chips[-1][2:] == ("Playoffs", sched["teams"][m]["playoffs"]["chip"])
        # rule A.10: chips say "Wk 8", never "W8" or "week 8"
        assert all(re.fullmatch(r"Wk \d+( · (rest|\d+ days))?", c[2]) for c in chips[:-1])


def test_the_week_cards_numbers_recount(built):
    """The big number, the rank badge, the league average, the opponent and the difference."""
    ctx, sched, _nw = built
    src = ctx["ranges"]
    for i, wk in enumerate(sched["weeks"]):
        days = [date.fromisoformat(d["iso"]) for d in wk["days"]]
        tr = {m: src.team(m, days) for m in W.MGRS}
        lo = statistics.mean(tr[m].starts[0] for m in W.MGRS)
        hi = statistics.mean(tr[m].starts[1] for m in W.MGRS)
        for m in W.MGRS:
            row = sched["teams"][m]["ov"][i]
            assert row["starts"] == R.rng(*tr[m].starts)
            n = 1 + sum(tr[x].starts > tr[m].starts for x in W.MGRS)               # E17: the same starts, one place
            tied = sum(tr[x].starts == tr[m].starts for x in W.MGRS) > 1
            assert row["rk"] == ("T-" if tied else "") + {1: "1st", 2: "2nd", 3: "3rd", 4: "4th"}[n]
            assert row["rk_tone"] == ("top" if n == 1 else "bot" if n == 4 else "")      # rule A.8
            assert row["avg"] == R.rng(f"{lo:.1f}", f"{hi:.1f}")
            o = row["opp"]["m"]
            if o:
                assert row["ostarts"] == R.rng(*tr[o].starts) and row["opp"]["text"] == o     # rule A.2: the name
                e = tr[m].starts[1] - tr[o].starts[1]                    # the difference of two shown numbers
                assert row["edge"] == (f"+{e} for you" if e > 0 else f"−{-e} for you" if e < 0 else "even")
            # the card prints them
            h = _week_html(_pane(sched, m), wk["w"])
            assert f'<b class="lh-dsp v2-wnum">{row["starts"]}</b><span class="lh-sub">startable games</span>' in h
            tone = f' v2-ts-rk--{row["rk_tone"]}' if row["rk_tone"] else ""
            assert f'<span class="v2-ts-rk{tone}">{row["rk"]}</span>' in h
            assert f"<span>League avg {row['avg']}</span>" in h
            if o:
                assert f'<b>{o}</b> {row["ostarts"]}' in h and row["edge"] in h
                assert f'<span class="lh-meta">{wk["sub"]} &middot; vs {o}</span>' in h
            assert h.index("<h2 class=\"lh-eyebrow\">") < h.index("v2-wnum")


def test_six_tiles_labels_only_and_their_numbers(built):
    ctx, sched, _nw = built
    src = ctx["ranges"]
    for i, wk in enumerate(sched["weeks"]):
        days = [date.fromisoformat(d["iso"]) for d in wk["days"]]
        for m in W.MGRS:
            tx = src.team(m, days).texts()
            h = _week_html(_pane(sched, m), wk["w"])
            card = h[:h.index("</section>")]
            tiles = re.findall(r'<span class="lh-kpi lh-kpi--nested"><span class="lh-label">([^<]+)</span>'
                               r'<span class="lh-kpi__value">(.*?)</span></span>', card)
            vals = {lab: re.sub(r"<[^>]+>|[▲▼]", "", v) for lab, v in tiles}
            assert list(vals) == ["Empty slots", "Light days", "Overflow", "Total games", "Idle", "Pts if all play"]
            assert vals == {"Empty slots": tx["empty"], "Light days": tx["light"], "Overflow": tx["over"],
                            "Total games": tx["games"], "Idle": tx["idle"], "Pts if all play": tx["pts"]}
            # labels only (rule A.6): the explanations are the InfoTip's, not standing text
            for gone in ("starting slots no one fills", "players who will play", "games by players who sit",
                         "your starters", "days (4 or fewer"):
                assert gone not in card


# =============================================================================
# the day bars: the Preview's, counting starts (R1's function)
# =============================================================================

def test_the_day_bars_are_strip_day_and_count_starts(built):
    ctx, sched, _nw = built
    src = ctx["ranges"]
    light_seen = over_seen = 0
    for i, wk in enumerate(sched["weeks"]):
        days = [date.fromisoformat(d["iso"]) for d in wk["days"]]
        for m in W.MGRS:
            p = sched["teams"][m]["panes"][i]
            # the one function (R1): the pane's bars are schedule.strip_day's, nothing recomputed
            assert p["strip"] == [S.strip_day(src, m, d, ctx["today"], {}) for d in days]
            h = _week_html(_pane(sched, m), wk["w"])
            bars = re.findall(r'<button type="button" class="v2-sday" data-sday="([^"]+)"[^>]*>'
                              r'<span class="v2-sn( v2-sn-[il])?">([^<]*)</span>', h)
            assert [b[0] for b in bars] == [d.isoformat() for d in days]
            for (iso, kcls, lab), x, d in zip(bars, p["strip"], days):
                # recount from the team's schedule that day (the players-by-day rows)
                j = days.index(d)
                sure = sum(1 for r in p["rows"] if r["cells"][j]["c"] == "s")
                maybe = sum(1 for r in p["rows"] if r["cells"][j]["c"] == "q")
                y = src.day(m, d)
                assert x["s"] == sure == y.starts[0] and x["s"] + x["q"] == y.starts[1] <= sure + maybe
                if x["off"]:
                    assert lab == "" and not kcls
                elif x["i"]:
                    assert lab == f'+{x["i"]}' and kcls == " v2-sn-i" and x["i"] == y.idle[1]   # grey "+N"
                    over_seen += 1
                else:
                    assert lab == R.rng(sure, y.starts[1])                                   # the starts
                    light = src.day(m, d).kind == "light"
                    assert (kcls == " v2-sn-l") == light                                     # amber on a light day
                    light_seen += light
    assert light_seen and over_seen
    assert ".v2-sn-l{color:var(--status-q)}" in PS.CSS and ".v2-sn-i{color:var(--ink-3)}" in PS.CSS


def test_light_is_the_configs_threshold_read_by_day_fill():
    w = W.world(today=SF.DAY)
    for m in W.MGRS:
        for d in w["wk_dates"][8]:
            x = w["src"].day(m, d)
            if x.nba:
                assert (x.kind == "light") == (x.count[1] <= w["src"].light_max and x.count[1] <= R.SEATS)


def test_a_bars_tap_shows_the_grids_detail_and_a_14_day_week_draws_two_rows():
    w = W.world(today=date(2026, 11, 24))
    ctx = dict(SF.sched_ctx(), ranges=w["src"], week=6, today=date(2026, 11, 24), wk_dates=w["wk_dates"],
               fcols={"mode": "ahead", "join": w["wk_dates"][7][0]}, fa_av=w["fa_av"], stakes=None,
               range_list=R.ranges(w["wk_dates"][7][0], 7, w["wk_dates"]))
    sched, _ = S.build(ctx)
    h = _week_html(_pane(sched, "Marcus"), 7)
    strip = h[h.index('data-strip="blue-7"'):]
    assert strip.count('<div class="v2-strip" style="--n:7">') == 2            # 14 days: two rows of 7
    p = sched["teams"]["Marcus"]["panes"][1]
    cells = {c["iso"]: c for g in p["grid"] for c in g["cells"]}
    for x in p["strip"]:
        dd = cells[x["iso"]]["dd"]
        assert f'<div class="v2-sdd" data-sdd="{x["iso"]}" hidden><h4>{dd["head"]}</h4>' in h
        if x["off"] is False:
            assert "<p><b>Play (" in h                                         # who plays: the grid's line


# =============================================================================
# Fill the gaps and Who plays when
# =============================================================================

def test_fill_the_gaps_is_the_join_weeks_and_shows_every_number(built):
    ctx, sched, _nw = built
    src = ctx["ranges"]
    for m in W.MGRS:
        pk = sched["teams"][m]["pickups"]
        h = _pane(sched, m)
        gaps = _week_html(h, pk["w"])
        assert gaps.count("Fill the gaps") == 1 and "Fill the gaps" not in _week_html(h, sched["weeks"][0]["w"])
        g = gaps[gaps.index("Fill the gaps"):]
        g = g[:g.index("</section>")]
        days = ctx["wk_dates"][pk["w"]]
        for c, lt in zip(pk["chips"], pk["chip_light"]):
            assert f'<span class="v2-bchip{" v2-bchip--light" if lt else ""}">{c}</span>' in g
        assert len(pk["chips"]) == len(src.empty_days(m, days))
        assert pk["adds"] in g and pk["join"] in g and pk["window"] not in g      # mode "ahead": the join date
        for f in pk["fas"]:
            assert f["n"] == str(src.games_on_empty(m, f["name"], ctx["fa_av"], days))
            assert f'<b>{f["n"]}</b><span class="lh-sub">on your gap days</span>' in g
            assert f'{f["meta"]} &middot; {f["g"]} game' in g
        assert f'<a class="lh-link" href="{html.escape(pk["href"])}">Market &rsaquo;</a></div></section>' in gaps  # A.5


def test_who_plays_when_is_folded_with_its_infotip(built):
    _ctx, sched, _nw = built
    h = _pane(sched, "Marcus", info=_info)
    for i, wk in enumerate(sched["weeks"]):
        x = _week_html(h, wk["w"])
        p = sched["teams"]["Marcus"]["panes"][i]
        assert re.search(r'<h2 class="lh-eyebrow">Who plays when</h2><span class="lh-info" data-tipkey="players_by_day">'
                         r'</span><span class="lh-meta">' + re.escape(f'{p["nplayers"]} &middot; {p["label"]}'), x)
        assert '<details class="v2-wpw"><summary class="v2-wpw-s">' in x and "<details class=\"v2-wpw\" open" not in x
        assert p["nplayers"] == f"{len(p['rows'])} players"
        assert 'data-tipkey="startable"' in x
    assert "lh-table-note" not in _week_html(h, sched["weeks"][0]["w"])          # the symbols: the InfoTip's
    assert 'data-tone-legend="1"' not in h and "v2-slegend" not in h            # rule A.6: legends in the i


# =============================================================================
# the Playoffs chip (screen D)
# =============================================================================

def test_the_playoff_columns_follow_the_config(built, monkeypatch):
    ctx, sched, _nw = built
    sw = R.stage_weeks_cfg()
    po = sched["teams"]["Marcus"]["playoffs"]
    want = [(k, w) for k in ("semis", "finals", "cup") for w in range(sw[k][0], sw[k][1] + 1)]
    assert [(c["key"], c["w"]) for c in po["cols"]] == want
    assert [s["n"] for s in po["stages"]] == [sw[k][1] - sw[k][0] + 1 for k in ("semis", "finals", "cup")]
    assert po["chip"] == f"Wk {want[0][1]}–{want[-1][1]}"
    # a config with other stage weeks: the columns move with it (nothing hard-coded)
    from modules import data_loader as dl
    cfg = copy.deepcopy(dl._LEAGUE_CONFIG)
    st = cfg["postseason_format"]["stages"]
    rounds = {r["name"]: r for r in st["playoffs"]["rounds"]}
    rounds["Semifinals"]["weeks"], rounds["Final"]["weeks"], st["cup"]["weeks"] = [16, 17], [18, 19], [20, 21]
    monkeypatch.setattr(dl, "_LEAGUE_CONFIG", cfg)
    wk = ctx["wk_dates"]
    ctx2 = dict(ctx, range_list=R.ranges(wk[8][0], 8, wk))
    po2 = S.build(ctx2)[0]["teams"]["Marcus"]["playoffs"]
    assert [(c["key"], c["w"]) for c in po2["cols"]] == [("semis", 16), ("semis", 17), ("finals", 18),
                                                         ("finals", 19), ("cup", 20), ("cup", 21)]
    assert [s["n"] for s in po2["stages"]] == [2, 2, 2] and po2["chip"] == "Wk 16–21"
    assert "Weeks 16–19 count only" in po2["note"]
    h = _pane(S.build(ctx2)[0], "Marcus")
    assert h.count('<th class="v2-po-grp" colspan="2">') == 3


def test_the_long_week_flag_reads_the_week_dates(built):
    ctx, sched, _nw = built
    wk = ctx["wk_dates"]
    po = sched["teams"]["Marcus"]["playoffs"]
    for c in po["cols"]:
        n = len(wk[c["w"]])
        assert (f"{n} days" in c["flag"]) == (n > 7)
    assert any(c["flag"] for c in po["cols"])
    h = _pane(sched, "Marcus")
    long = next(c for c in po["cols"] if c["flag"])
    assert f'{long["label"]}<small>{long["flag"]}</small>' in h
    # with the week numbers shifted (the synthetic hub's calendar), the flag moves with the dates
    w = W.world(today=SF.DAY, week_shift=2)
    assert len(w["wk_dates"][19]) == 14 and len(w["wk_dates"][17]) == 7


def test_each_weeks_cells_and_totals_recount(built):
    ctx, sched, _nw = built
    src = ctx["ranges"]
    wk = ctx["wk_dates"]
    rl = {r.key: r for r in ctx["range_list"]}
    for m in W.MGRS:
        po = sched["teams"][m]["playoffs"]
        for r in po["rows"]:
            assert r["cells"] == [str(src.player_games(r["name"], wk[c["w"]])) for c in po["cols"]]
            # the stage's own number for each player: the sum of its weeks, the Players' Schedule
            # group's Semis / Finals / Cup (pcols: src.player_games over the range's days)
            for k in ("semis", "finals", "cup"):
                idx = [i for i, c in enumerate(po["cols"]) if c["key"] == k]
                assert sum(int(r["cells"][i]) for i in idx) == src.player_games(r["name"], rl[k].days)
        assert po["team"] == [R.rng(*src.team(m, wk[c["w"]]).starts) for c in po["cols"]]
        assert po["stage_team"] == [R.rng(*src.team(m, rl[k].days).starts) for k in ("semis", "finals", "cup")]
        for k, tot in zip(("semis", "finals", "cup"), po["stage_team"]):
            idx = [i for i, c in enumerate(po["cols"]) if c["key"] == k]
            assert int(tot.split("–")[0]) == sum(int(po["team"][i].split("–")[0]) for i in idx)


def test_il_is_its_own_chip_and_the_names_stay_pinned(built):
    _ctx, sched, _nw = built
    h = _pane(sched, "Marcus")
    po = sched["teams"]["Marcus"]["playoffs"]
    il = [r for r in po["rows"] if r["il"]]
    assert il
    for r in il:
        assert (f'<span class="v2-po-nm"><button class="lh-name v2-tap">{r["name"]}</button>'
                '<span class="lh-status lh-status--il">IL</span></span>') in h
    assert "IL slot</span>" not in h[h.index('data-swpane="po"'):]
    assert ".v2-po-nm{display:flex;flex-wrap:wrap;align-items:center;column-gap:var(--space-6)" in PS.CSS
    assert ".v2-po .v2-sticky{position:sticky;left:0" in PS.CSS
    assert re.search(r'<div class="v2-swpane" data-swpane="po" hidden><section class="lh-card lh-card--flush v2-gap8">'
                     r'.*?<div class="v2-scroll"><table class="lh-table v2-po">', h, re.S)


# =============================================================================
# nothing dropped: each of today's Schedule numbers is still printed on the page
# =============================================================================

def test_nothing_dropped(built):
    ctx, sched, _nw = built
    for m in W.MGRS:
        tm = sched["teams"][m]
        h = _pane(sched, m)
        for i, wk in enumerate(sched["weeks"]):
            x = _week_html(h, wk["w"])
            ov, p = tm["ov"][i], tm["panes"][i]
            tl = {t["k"]: t for t in p["tiles"]}
            # the old overview table: starts, of N games, league avg, rank, opponent, his starts, the edge
            for v in (ov["starts"], tl["games"]["v"], ov["avg"], ov["rk"], ov["ostarts"], ov["edge"]):
                assert v in x, (m, wk["w"], v)
            assert ov["rank"] == "#" + ov["rk"].replace("T-", "")[0] + " of 4" + (", tied" if "T-" in ov["rk"] else "")
            # the old tiles (light / overflow as two)
            for k in ("starts", "games", "pts", "idle", "empty"):
                assert re.search(r">(<span[^>]*>)?" + re.escape(tl[k]["v"]) + r"(<i|<)", x), (k, tl[k]["v"])
            for part in tl["days"]["parts"]:
                assert f">{part}<" in x
            # the old Day by day grid's numbers: each day's starts (and the "+N"), in the bars
            for c in (c for g in p["grid"] for c in g["cells"]):
                if c["n"]:
                    xd = next(s for s in p["strip"] if s["iso"] == c["iso"])
                    assert c["n"] == R.rng(xd["s"], xd["s"] + xd["q"])
                    assert f'aria-label="{xd["aria"]}"' in x
            # the players by day: each row's G and S
            for r in p["rows"]:
                assert f'<td class="v2-stot">{r["g"]}</td><td class="v2-stot">{r["s"]}</td>' in x
        pk = tm["pickups"]
        g = _week_html(h, pk["w"])
        tl = {t["k"]: t for t in tm["panes"][[w["w"] for w in sched["weeks"]].index(pk["w"])]["tiles"]}
        assert pk["total"] == tl["empty"]["v"]                      # "Empty slots: N": the Empty slots tile
        assert pk["ndays"] == str(len(pk["chips"]))                  # "on N days": the gap-day chips
        po = tm["playoffs"]
        y = h[h.index('data-swpane="po"'):]
        for v in po["stage_team"] + po["team"]:
            assert f">{v}</td>" in y


# =============================================================================
# the rules this screen touches
# =============================================================================

def test_dates_and_weeks_follow_rule_a10(built):
    _ctx, sched, _nw = built
    h = "".join(_pane(sched, m) for m in W.MGRS)
    vis = re.sub(r"<[^>]+>", " ", h)
    assert not re.search(r"\b\d{2}-\d{2}\b", vis), re.findall(r".{20}\b\d{2}-\d{2}\b.{5}", vis)[:3]
    assert not re.search(r"\bW\d+\b|\bwk \d+|\bweek \d+", vis)
    assert S.dmd(date(2026, 12, 14)) == "Mon Dec 14" and S.date_range(date(2026, 11, 30), date(2026, 12, 6)) == \
        "Nov 30–Dec 6"


def test_tones_keep_a_neutral_middle_and_the_route_opens_a_bar():
    assert ".v2-sw .v2-tone.v2-tone--mid{background:none;color:inherit}" in PS.CSS      # rule A.11
    js = PS.JS
    assert "window.sdRoute=function(scr,iso)" in js and ".v2-sday[data-sday=\"'+iso+'\"]" in js
    assert "gd-c" not in js
    assert set(PS.TAP_CLASSES) == {"v2-sday", "v2-wchip", "v2-wpw-s"}
    for c in PS.TAP_CLASSES:
        assert re.search(r"\." + c + r"\{[^}]*min-height:var\(--tap-min\)", PS.CSS), c


def test_the_shifted_world_lines_up_with_the_synthetic_hubs_weeks():
    """R1 s.5: the synthetic hub calls Wed Dec 2 week 9; world(week_shift=2) does too, with every
    week's dates and length kept; the default is config's numbers, unchanged."""
    a, b = W.world(today=SF.DAY), W.world(today=SF.DAY, week_shift=2)
    assert a["week"] == 7 and b["week"] == 9
    assert all(b["wk_dates"][w + 2] == ds for w, ds in a["wk_dates"].items())
    assert a["team_dates"] == b["team_dates"]


def test_one_source_the_renderer_computes_nothing():
    src = (PS.__file__ and open(PS.__file__, encoding="utf-8").read())
    body = src[src.index("def _week_card("):src.index("# =============================================================================\n# Matchups")]
    assert "rng(" not in body and "sum(" not in body and "len(" not in body.replace('len(pk["chips"])', "")
    sch = open(S.__file__, encoding="utf-8").read()
    assert '"strip": [strip_day(src, m, d, today, standins) for d in days]' in sch
    assert "16–18" not in sch and "16-18" not in sch and "Weeks 16–21" not in sch
