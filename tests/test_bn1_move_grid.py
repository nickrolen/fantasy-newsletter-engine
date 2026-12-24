"""BN1 (claude/HANDOFF_BN1_MOVE_GRID_BENCH_2026-12-04.md): the move grid shows
the with-the-move numbers, bench included. Nick, 12-04: "Priority one is that
ALL THE NUMBERS ARE ACCURATE."

    1. an INDEPENDENT RECOUNT of every cell of every move grid on the made-up
       league (tests/hub_5d2_world.py through the AR1 fixture's day): the roster
       with the move applied from its joining day, IL slots out, each player's
       game status, and the lineup seats matched here by hand (a maximum
       matching over schedule_strength.SLOT_DEFINITIONS) -- never ranges' fill;
    2. Nick's case (12-16 / 12-26) and its opposite, both-change days;
    3. the GM's pricing: bench before / after, the changed days' text;
    4. the base grid is untouched; the page: the legend, no arrows.
Made-up names only."""

from datetime import date, timedelta
from types import SimpleNamespace

import pytest

import hub_ar1_fixture as AF

NDASH, DOT = "–", "·"


# =============================================================================
# the recount: first principles, no ranges fill
# =============================================================================

def _seats():
    from modules.schedule_strength import SLOT_DEFINITIONS
    return [(n, frozenset(e)) for n, e, cap in SLOT_DEFINITIONS for _ in range(cap)]


def _max_seated(players, positions):
    """The most players seated at once: a maximum bipartite matching of the
    players onto the lineup's seats (Kuhn's augmenting paths)."""
    seats = _seats()
    owner = [None] * len(seats)

    def place(p, seen):
        for i, (_n, elig) in enumerate(seats):
            if i in seen or not (set(positions(p)) & elig):
                continue
            seen.add(i)
            if owner[i] is None or place(owner[i], seen):
                owner[i] = p
                return True
        return False
    return sum(1 for p in players if place(p, set()))


def _apply(roster, il, steps):
    ros, il, added = list(roster), set(il), set()
    for s in steps:
        for n in s.get("activate") or []:
            il.discard(n)
        if s.get("drop") in ros:
            ros.remove(s["drop"])
        if s.get("to_il"):
            il.add(s["to_il"])
        if s.get("add") and s["add"] not in ros:
            ros.append(s["add"])
            added.add(s["add"])
    return ros, il, added


def recount(w, m, d, steps):
    """One day for team m with `steps` applied, from first principles."""
    src, fa_av = w["src"], w["fa_av"]
    av = src.av_on(d)                                    # the rosters that count on d (this week / next)
    ros, il, added = _apply(av.rosters[m], [n for n in av.rosters[m] if n in (av.il.get(m) or ())], steps)
    info = lambda n: (fa_av if n in added else av).info[n]       # noqa: E731 (PlayerIndex: the hub's name rules)
    team_dates = av.team_dates
    sure, maybe = [], []
    for n in ros:
        if n in il:
            continue                                     # an IL slot does not score
        st = (fa_av if n in added else av).grid_status(n, d)
        if st in ("plays", "maybe"):
            assert d in set(team_dates[info(n)["nba_team"]]), (n, d, "plays without a game")
        (sure if st == "plays" else maybe if st == "maybe" else []).append(n)
    pos = lambda n: info(n)["positions"]                 # noqa: E731
    lo, hi = len(sure), len(sure) + len(maybe)
    s_lo, s_hi = _max_seated(sure, pos), _max_seated(sure + maybe, pos)
    nba = sum(1 for ds in team_dates.values() if d in ds) // 2
    kind = "off" if not nba else "over" if hi > 10 else "light" if hi <= src.light_max else "normal"
    bench = max(lo - s_lo, hi - s_hi)
    lost = max(0, min(10, lo) - s_lo)
    return {"nba": nba, "count": (lo, hi), "starts": (s_lo, s_hi), "bench": bench, "lost": lost, "kind": kind}


def _rng(a, b):
    return str(a) if a == b else f"{a}{NDASH}{b}"


def _expect_cell(c, r):
    assert c["off"] == (not r["nba"]) and c["kind"] == r["kind"], (c["iso"], c["kind"], r)
    if not r["nba"]:
        assert c["n"] == "" and c["em"] == ""
        return
    assert c["n"] == _rng(*r["starts"]), (c["iso"], c["n"], r)
    assert c["hole"] == bool(r["lost"]), (c["iso"], r)
    if r["lost"]:
        assert c["em"].startswith(f"{_rng(*r['count'])} play {DOT} ") and c["em"].endswith(" empty"), (c["em"], r)
    else:
        assert c["em"] == (f"+{r['bench']}" if r["bench"] else ""), (c["iso"], c["em"], r)


def _shown(r):
    """What the cell shows of the bench: the "+N", or a positional day's count."""
    return ("hole", r["count"]) if r["lost"] else ("bench", r["bench"])


def _expect_border(r0, r1):
    if r1["starts"] != r0["starts"]:
        i = 0 if r1["starts"][0] != r0["starts"][0] else 1
        return "up" if r1["starts"][i] > r0["starts"][i] else "dn"
    return "bn" if r1["nba"] and _shown(r1) != _shown(r0) else ""


# =============================================================================
# the synthetic league's moves, through Advice's own path (Builder.days, moved_view)
# =============================================================================

@pytest.fixture(scope="module")
def w():
    return AF.world()


def _builder(w, eff=None):
    from modules.hub_v2 import advice_page, grid as gd, schedule as sc
    b = advice_page.Builder.__new__(advice_page.Builder)
    b.src, b.fa_av, b.today, b.week, b.memo = w["src"], w["fa_av"], w["today"], w["week"], {}
    b.eff = eff or w["today"]                   # the plan's own day (hz "effective"): the earlier steps join
    b.wk = {int(k): list(v) for k, v in w["wk_dates"].items()}
    b.weeks = gd.days_of(sc.shown_weeks(b.week, b.wk, b.today))
    return b


def _moves(w):
    """(label, team, earlier steps, the move, joining day, the earlier steps'
    day): an add/drop now, a claim joining two Mondays on, an IL placement, a
    stash, an activation first, a claim after an activation (BN1 decision 2:
    the activation shows from its own day, before the claim joins), and
    another team whose roster changes next week."""
    wk, week, today = w["wk_dates"], w["week"], w["today"]
    av, fa, fa_av = w["av"], w["fa"], w["fa_av"]
    act = {m: [n for n in av.rosters[m] if n not in (av.il.get(m) or ())] for m in w["managers"]}
    il = {m: [n for n in av.rosters[m] if n in (av.il.get(m) or ())] for m in w["managers"]}
    days = [d for k in (week, week + 1, week + 2) for d in wk[k] if d >= today]
    healthy = [n for n in fa if n not in (fa[2], fa[5])]
    busiest = sorted(healthy, key=lambda n: -len(fa_av.playable(n, days)))
    quiet = sorted(healthy, key=lambda n: len(fa_av.playable(n, days)))
    M = act["Marcus"]
    actv = [{"activate": [il["Marcus"][0]]}, {"drop": M[4]}]
    return [
        ("add/drop now", "Marcus", [], {"add": busiest[0], "drop": M[0]}, today, today),
        ("add/drop quiet for busy", "Marcus", [], {"add": quiet[0], "drop": M[1]}, today, today),
        ("a Q free agent", "Tyler", [], {"add": fa[2], "drop": act["Tyler"][4]}, today, today),
        ("claim joins later", "Marcus", [], {"add": busiest[1], "drop": M[2]}, wk[week + 2][0], today),
        ("IL move", "Marcus", [], {"add": busiest[2], "drop": None, "to_il": M[3]}, wk[week + 1][0], today),
        ("stash", "Marcus", [], {"add": fa[5], "drop": None, "to_il": fa[5]}, today, today),
        ("activation first", "Marcus", actv, {"add": busiest[3], "drop": M[5]}, wk[week + 1][0], wk[week + 1][0]),
        ("claim after an activation", "Marcus", actv, {"add": busiest[3], "drop": M[5]}, wk[week + 2][0],
         wk[week + 1][0]),
        ("activation today, move later", "Marcus", actv, {"add": busiest[1], "drop": M[2]}, wk[week + 1][0], today),
        ("next week's roster", "Dana", [], {"add": busiest[4], "drop": act["Dana"][0]}, today, today),
    ]


def _grid(w, m, earlier, mv, joins, eff):
    """Advice's own path: Builder.days, then moved_view against the base grid's
    Days (decision 1: what "no move" shows)."""
    from modules.hub_v2 import grid as gd
    b = _builder(w, eff)
    base = gd.week_view(w["src"], m, b.weeks, w["today"])
    by = b.days(m, earlier, mv, joins)
    assert by is not None
    return b, base, gd.moved_view(base, by, lambda n: [], lambda d: w["src"].day(m, d))


def test_the_recount_agrees_with_every_cell_of_every_move_grid(w):
    """Every day of every grid: the with-the-move cell's numbers and fill equal
    the recount (the earlier steps from their own day, the move from its
    joining day); its border is the recount against the BASE grid's day (BN1
    decision 1: every cell that differs from "no move" is bordered, nothing
    else); the week line is the recount's sums and its change exactly the
    with-the-move total minus the base total. "delta" stays the move's own."""
    checked = borders = pre_days = 0
    seen = set()
    for label, m, earlier, mv, joins, eff in _moves(w):
        b, base, mvw = _grid(w, m, earlier, mv, joins, eff)
        for wk_b, wk_m in zip(base, mvw["weeks"]):
            s_lo = s_hi = own = b_lo = 0
            for cb, cm, d in zip(wk_b["cells"], wk_m["cells"], [x for x in b.weeks if x["w"] == wk_b["w"]][0]["days"]):
                r_base = recount(w, m, d, [])
                _expect_cell(cb, r_base)                                   # the base grid itself
                live = d >= joins
                steps0 = list(earlier) if (earlier and d >= eff) else []   # the earlier steps, from their own day
                r0 = recount(w, m, d, steps0)
                r1 = recount(w, m, d, steps0 + [mv]) if live else r0
                if steps0 and not live:
                    pre_days += 1
                _expect_cell(cm, r1)
                want = _expect_border(r_base, r1)                          # decision 1: against "no move"
                assert cm.get("mv", "") == want, (label, d, cm.get("mv"), want, r_base, r1)
                if not want:                                               # unbordered: shows what "no move" shows
                    assert (cm["n"], cm["em"], cm["hole"]) == (cb["n"], cb["em"], cb["hole"]), (label, d)
                assert "→" not in cm["n"] + cm["em"] + cm["aria"]
                s_lo, s_hi, b_lo = s_lo + r1["starts"][0], s_hi + r1["starts"][1], b_lo + r_base["starts"][0]
                own += r1["starts"][0] - r0["starts"][0]
                checked += 1
                borders += bool(want)
                seen.add(want)
            assert wk_m["total"] == f"{_rng(s_lo, s_hi)} starts", (label, wk_m["w"])
            assert b_lo == wk_b["lo"]
            ch = s_lo - wk_b["lo"]
            sign = f"+{ch}" if ch > 0 else (f"−{-ch}" if ch < 0 else "+0")
            assert wk_m["change"] == f"{sign} start" + ("" if abs(ch) == 1 else "s"), (label, wk_m["w"], wk_m["change"], ch)
            assert mvw["delta"][int(wk_m["w"])] == own, (label, wk_m["w"])
    assert checked >= 10 * 20 and borders >= 10 and pre_days >= 7          # decision 2's days are reached
    assert {"up", "dn", "bn"} <= seen, seen                                  # the fixture reaches all three


def test_a_cells_tap_is_the_with_the_move_fill_and_the_base_detail_is_never_copied_twice(w):
    from modules.hub_v2 import grid as gd
    label, m, earlier, mv, joins, eff = _moves(w)[0]
    b, base, mvw = _grid(w, m, earlier, mv, joins, eff)
    for wk_b, wk_m in zip(base, mvw["weeks"]):
        for cb, cm in zip(wk_b["cells"], wk_m["cells"]):
            if "dd" not in cm:
                continue                                                   # the base grid's own detail
            assert cm["dd"] != cb["dd"] and cm["dd"]["head"].endswith(f"{DOT} with the move")
            lines = {ln[0]: ln for ln in cm["dd"]["lines"]}
            d = date.fromisoformat(cm["iso"])
            r = recount(w, m, d, [mv])
            assert lines["Play"][1] == _rng(*r["count"])
            assert "Start" in lines and "before" not in " ".join(ln[0] for ln in cm["dd"]["lines"]).lower()
            if mv["add"] in lines["Play"][2]:
                assert mv["add"] in lines["Play"][2] and mv["drop"] not in lines["Play"][2]


# =============================================================================
# Nick's case, 12-16 / 12-26, its opposite, and both changing
# =============================================================================

D = date(2026, 12, 16)


def _one_day(players, adds, idle=()):
    """A one-team league whose players [(name, positions)] all play on D,
    except those in `idle` (their NBA team is off that day). adds: free agents
    [(name, positions, plays on D)]."""
    from modules.hub_state import Availability
    from modules.hub_v2 import ranges
    info, team_dates = {}, {}
    allp = [(n, p, n not in idle) for n, p in players] + list(adds)
    for i, (n, pos, plays) in enumerate(allp):
        t = f"T{i:02d}"
        info[n] = {"positions": list(pos), "proj_fppg": 40.0 - i, "nba_team": t}
        team_dates[t] = [D] if plays else [D + timedelta(days=30)]       # off all week
    team_dates["ZZA"], team_dates["ZZB"] = [D], [D]
    wk = {8: [D - timedelta(days=2) + timedelta(days=k) for k in range(7)]}
    weeks = {8: (wk[8][0], wk[8][-1])}
    av = Availability({"Marcus": [n for n, _p in players]}, {"Marcus": []}, {}, {"players": []}, 8, info,
                      team_dates, weeks, wk[8][0], {})
    fa = av.for_free_agents([n for n, _p, _x in adds], {}) if adds else None
    src = ranges.Source(av, av, 8, wk, 4, {})
    return SimpleNamespace(src=src, fa_av=fa, wk_dates=wk, today=wk[8][0], week=8)


TEN = [("A Guard", ["PG"]), ("B Guard", ["SG"]), ("C Wing", ["SF"]), ("D Four", ["PF"]), ("E Center", ["C"]),
       ("F Center", ["C"]), ("G Guard", ["PG"]), ("H Wing", ["SF"]), ("I Four", ["PF"]), ("J Guard", ["SG"])]


def _cell_on_d(g, mv):
    from modules.hub_v2 import grid as gd, ranges
    weeks = [{"w": 8, "label": "Wk 8", "days": g.wk_dates[8]}]
    base = gd.week_view(g.src, "Marcus", weeks, g.today)
    xs = ranges.move_days(g.src, g.fa_av, "Marcus", [], mv, g.wk_dates[8])
    mvw = gd.moved_view(base, {8: xs}, lambda n: [], lambda d: g.src.day("Marcus", d))
    i = g.wk_dates[8].index(D)
    return base[0]["cells"][i], mvw["weeks"][0]["cells"][i], mvw


def test_nicks_case_a_bench_player_goes_and_the_day_reads_10_with_a_blue_border():
    # 12-16 / 12-26: 11 play before (10 and one on the bench); the move drops
    # one who plays (Siakam's shape) and adds one with no game (Braun's)
    g = _one_day(TEN + [("Sia Kam", ["PF"])], [("Bra Un", ["SF"], False)])
    cb, cm, _ = _cell_on_d(g, {"add": "Bra Un", "drop": "Sia Kam"})
    assert (cb["n"], cb["em"]) == ("10", "+1")                           # his grid before
    assert (cm["n"], cm["em"], cm["mv"]) == ("10", "", "bn")             # with the move: exactly 10
    assert "bench changed" in cm["aria"] and "+1" not in cm["aria"]


def test_the_opposite_a_full_day_gains_a_player_who_cant_start_reads_10_plus_1_blue():
    g = _one_day(TEN + [("K Idle", ["PF"])], [("L Plays", ["SF"], True)], idle=("K Idle",))
    cb, cm, _ = _cell_on_d(g, {"add": "L Plays", "drop": "K Idle"})
    assert (cb["n"], cb["em"]) == ("10", "")
    assert (cm["n"], cm["em"], cm["mv"]) == ("10", "+1", "bn")


def test_starts_and_bench_both_change_the_starts_colour_and_the_after_count():
    # gained: 11 play, one C, so a C seat is empty (9 start); a C who plays in, a guard out: 10 start, +1
    one_c = [p for p in TEN if p[0] != "F Center"] + [("K Guard", ["PG"]), ("L Guard", ["PG"])]
    g = _one_day(one_c, [("M Center", ["C"], True)])
    cb, cm, _ = _cell_on_d(g, {"add": "M Center", "drop": "K Guard"})
    assert cb["n"] == "9" and cb["hole"] and cb["em"].endswith("C empty")
    assert (cm["n"], cm["em"], cm["mv"]) == ("10", "+1", "up") and not cm["hole"]
    # lost: 11 play (10 + 1); one who plays dropped, another to IL, one with no game in: 9, no bench
    g = _one_day(TEN + [("K Four", ["PF"])], [("N Idle", ["SF"], False)])
    cb, cm, _ = _cell_on_d(g, {"add": "N Idle", "drop": "A Guard", "to_il": "B Guard"})
    assert (cb["n"], cb["em"]) == ("10", "+1")
    assert (cm["n"], cm["em"], cm["mv"]) == ("9", "", "dn")


def test_a_day_the_move_does_not_reach_has_no_border_and_no_copy_of_the_detail():
    g = _one_day(TEN + [("K Idle", ["PF"])], [("O Idle", ["SF"], False)], idle=("K Idle",))
    cb, cm, _ = _cell_on_d(g, {"add": "O Idle", "drop": "K Idle"})
    assert "mv" not in cm and "dd" not in cm and (cm["n"], cm["em"]) == (cb["n"], cb["em"])


# =============================================================================
# the GM's pricing
# =============================================================================

def _gm_result(mv):
    return {"_known": {"act_before": None, "act_after": None, "claim_week": None},
            "steps": [{"kind": "monday", "move": {"add": mv["add"], "drop": mv.get("drop"),
                                                  "to_il": mv.get("to_il"), "kind": "add_drop"}}],
            "horizon": {"first_week": 8, "kind": "monday", "budget_week": 8}, "report_weeks": [8]}


def _em_bench(c):
    return int(c["em"][1:]) if c["em"].startswith("+") else 0


@pytest.mark.parametrize("case", ["nick", "opposite", "gained", "lost"])
def test_the_gms_bench_is_the_hub_cells_and_changed_days_only(case):
    from modules import gm_price
    if case == "nick":
        g, mv = _one_day(TEN + [("Sia Kam", ["PF"])], [("Bra Un", ["SF"], False)]), {"add": "Bra Un", "drop": "Sia Kam"}
    elif case == "opposite":
        g, mv = (_one_day(TEN + [("K Idle", ["PF"])], [("L Plays", ["SF"], True)], idle=("K Idle",)),
                 {"add": "L Plays", "drop": "K Idle"})
    elif case == "gained":
        g, mv = _one_day(TEN, [("P Plays", ["SF"], True)]), {"add": "P Plays", "drop": None}
    else:
        g, mv = (_one_day(TEN + [("K Four", ["PF"])], [("N Idle", ["SF"], False)]),
                 {"add": "N Idle", "drop": "A Guard", "to_il": "B Guard"})
    gr = gm_price.grid(g, "Marcus", _gm_result(mv))
    cb, cm, _ = _cell_on_d(g, mv)
    row = [r for r in gr["weeks"][0]["days"] if r["d"] == D.isoformat()][0]
    assert (row["bench_before"], row["bench_after"]) == (_em_bench(cb), _em_bench(cm))
    assert row["changed"] is True
    others = [r for r in gr["weeks"][0]["days"] if r["d"] != D.isoformat()]
    assert others and not any(r["changed"] for r in others)
    txt = gm_price.summary_text({"horizon": gr and {"kind": "monday", "first_week": 8, "budget_week": 8},
                                 "request": "Marcus: x", "sources": {}, "steps": [], "grid": gr,
                                 "as_of": "2026-12-14T00:00:00"})
    day = [ln.strip() for ln in txt.splitlines() if ln.strip().startswith("Wed 12-16:")]
    assert len(day) == 1 and sum(1 for ln in txt.splitlines() if ln.startswith("    ")) == 1
    want = {"nick": "Wed 12-16: 10 starts; bench 1 → 0",
            "opposite": "Wed 12-16: 10 starts; bench 0 → 1",
            "gained": "Wed 12-16: 10 starts; bench 0 → 1",
            "lost": "Wed 12-16: −1 start (10 → 9); bench 1 → 0"}[case]
    assert day[0] == want


def test_the_gms_day_lines():
    from modules.gm_price import day_change_text as t
    assert t({"d": "2026-12-15", "delta": 1, "before": 1, "after": 2, "bench_before": 0, "bench_after": 0}) \
        == "Tue 12-15: +1 start (1 → 2)"
    assert t({"d": "2026-12-17", "delta": 1, "before": 9, "after": 10, "bench_before": 1, "bench_after": 0}) \
        == "Thu 12-17: +1 start (9 → 10); bench 1 → 0"
    assert t({"d": "2026-12-16", "delta": 0, "before": 10, "after": 10, "bench_before": 1, "bench_after": 0}) \
        == "Wed 12-16: 10 starts; bench 1 → 0"
    assert t({"d": "2026-12-18", "delta": -2, "before": 10, "after": 8}) == "Fri 12-18: −2 starts (10 → 8)"


# =============================================================================
# the base grid and the page
# =============================================================================

def test_the_base_cell_is_day_cell_on_the_sources_day(w):
    from modules.hub_v2 import grid as gd
    for m in w["managers"]:
        for d in w["wk_dates"][w["week"]] + w["wk_dates"][w["week"] + 1]:
            x = w["src"].day(m, d)
            c = gd.cell(w["src"], m, d, w["today"])
            assert c == gd.day_cell(x, w["today"]) and "mv" not in c
            assert gd.bench_count(x) == x.idle[1]
            _expect_cell(c, recount(w, m, d, []))


def test_the_page_legend_borders_and_no_arrows(w):
    from modules.hub_v2 import infotips, page_grid as pg, page_players  # noqa: F401  (page_players: the tip's words)
    label, m, earlier, mv, joins, eff = _moves(w)[0]
    b, base, mvw = _grid(w, m, earlier, mv, joins, eff)
    h = pg.grid_html(mvw["weeks"], "Marcus-mv1", move=True)
    assert "→" not in h and "start gained" not in h                          # R4a (rules A.6): no legend on the card ...
    tip = infotips.TIPS["advice_grid"][1]                                    # ... its words are the card's InfoTip
    for s in ("green, a start gained", "red, a start lost", "blue, the bench changed", "a light day", "a seat empty"):
        assert s in tip, s
    for k in ("up", "dn", "bn"):
        n = sum(1 for wk in mvw["weeks"] for c in wk["cells"] if c.get("mv") == k)
        assert h.count({"up": "gd-mup", "dn": "gd-mdn", "bn": "gd-mbn"}[k]) == n
    assert ".gd-c.gd-mbn{border-color:var(--accent)" in pg.CSS
    hb = pg.grid_html(base, "Marcus-base")
    assert "gd-mbn" not in hb and 'data-gdd-x' not in hb
    assert 'data-gdd-x hidden' in h                                         # the base detail, shown in place
