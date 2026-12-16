"""
tests/test_v4_advice_scorecard.py -- V4: the Advice scorecard
(modules/advice_scorecard.py; claude/HANDOFF_V4_ADVICE_SCORECARD_2026-12-08.md).

A tiny made-up league (Marcus v Tyler; invented players; 2-day weeks) built
as the real frames are (LINEUPS, PLAYERLOG, the actuals cache with box-score
categories, the schedule, the history rows, Yahoo's log, the ledger), so the
picks, the followed rule, the real-points definition and the independent
recount run on the real code paths. One real-state test, read-only, skips
without the files.
"""

from __future__ import annotations

import gzip
import inspect
import json
import random
import sys
from pathlib import Path

import pandas as pd
import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from modules import advice_scorecard as sc          # noqa: E402
from modules.data_loader import CURRENT_SEASON       # noqa: E402

CATS = ["FGM", "FGA", "FTM", "FTA", "3PTM", "PTS", "REB", "AST", "ST", "BLK", "TO"]
VALUES = [1.0, -0.45, 1.0, -0.75, 3.0, 0.5, 1.5, 2.0, 3.0, 3.0, -2.0]
WEEKS = {5: ("2026-11-16", "2026-11-17"), 6: ("2026-11-18", "2026-11-19"), 7: ("2026-11-20", "2026-11-21")}
DAYS = ["2026-11-16", "2026-11-17", "2026-11-18", "2026-11-19", "2026-11-20", "2026-11-21"]
LOGGED = DAYS[:5]                                     # 11-21 not played yet: week 7 in progress

# (name, positions); Marcus's actives: 11 with "Bo Bench" (PG), so a crowded day benches someone
MARCUS = [("Al Point", "PG"), ("Bo Bench", "PG"), ("Cy Guard", "SG"), ("Di Wing", "SG,SF"), ("Ed Forward", "SF"),
          ("Fy Power", "PF"), ("Gu Big", "PF,C"), ("Hy Center", "C"), ("Io Center", "C"), ("Ju Util", "SF,PF"),
          ("Ka Combo", "PG,SG")]
MARCUS_IL = ("Lo Hurt", "PF")
TYLER = [(f"Ty Player{i}", p) for i, p in enumerate(["PG", "SG", "SF", "PF", "C", "C", "PG,SG", "SF,PF", "PF,C",
                                                     "SG", "PG"])]
FREE = [("Zed Free", "C"), ("Yu Free", "PF,C"), ("Xi Free", "SG")]


def _cats(rng):
    pts, reb, ast = rng.randint(4, 40), rng.randint(0, 14), rng.randint(0, 9)
    return [0, 0, 0, 0, 0, pts, reb, ast, 0, 0, 0]


def _fp(c):
    return round(sum(a * b for a, b in zip(c, VALUES)), 2)


def world(followed: bool = True, seed: int = 7):
    """The made-up league. followed: Marcus made his Monday pick (+Zed Free
    -Bo Bench) at 01:00 on the window day."""
    rng = random.Random(seed)
    games = {}                       # (day, name) -> cats or None (no game) or "dnp"
    everyone = MARCUS + [MARCUS_IL] + TYLER + FREE
    for d in DAYS:
        for n, _p in everyone:
            r = rng.random()
            games[(d, n)] = None if r < 0.3 else ("dnp" if r < 0.38 else _cats(rng))
    games[("2026-11-16", "Zed Free")] = _cats(rng)                 # he plays the window day
    lineups, plog = [], []
    for d in LOGGED:
        wk = next(w for w, (a, b) in WEEKS.items() if a <= d <= b)
        roster = list(MARCUS)
        if followed:
            roster = [x for x in roster if x[0] != "Bo Bench"] + [("Zed Free", "C")]
        for m, rs, il in (("Marcus", roster, [MARCUS_IL]), ("Tyler", TYLER, [])):
            seats = iter(["PG", "SG", "G", "SF", "PF", "F", "C", "C", "Util", "Util"])
            for n, pos in rs + il:
                g = games[(d, n)]
                slot = "IL" if (n, pos) in il else next(seats, "BN")
                lineups.append({"season_year": "2026-2027", "week": wk, "date": d, "manager": m, "player_name": n,
                                "positions": pos, "slot": slot, "nba_opponent": "OPP" if g is not None else None,
                                "fantasy_points": (0.0 if g == "dnp" else _fp(g)) if g is not None else None})
                if g is not None:
                    plog.append({"date": d, "manager": m, "player_name": n, "is_injured": g == "dnp",
                                 "fantasy_points": 0.0 if g == "dnp" else _fp(g)})
    ids = {n: 1000 + i for i, (n, _p) in enumerate(everyone)}
    actuals = {"version": 2, "season": "2026-27", "cats": {"order": CATS, "values": VALUES},
               "players": {}, "roster_names": {}}
    for n, _p in everyone:
        days, cat_days = {}, {}
        for d in DAYS:
            if d not in LOGGED:
                continue
            g = games[(d, n)]
            if g is None or g == "dnp":
                days[d], cat_days[d] = [0.0, 0], [0] * len(CATS)
            else:
                days[d], cat_days[d] = [_fp(g), 1], list(g)
        actuals["players"][str(ids[n])] = {"name": n, "days": days, "cat_days": cat_days}

    class Data:
        pass
    data = Data()
    data.lineups = pd.DataFrame(lineups)
    data.playerlog = pd.DataFrame(plog)
    data.playerlist = pd.DataFrame([{"player_name": n, "player_position(s)": p, "yahoo_id": ids[n]}
                                    for n, p in everyone])
    data.schedule = {"weeks": [{"week": w, "start_date": a, "end_date": b,
                                "matchups": [{"manager_a": "Marcus", "manager_b": "Tyler"}]}
                               for w, (a, b) in WEEKS.items()]}
    return {"data": data, "actuals": actuals, "games": games}


def mv(add, drop=None, kind="add_drop", to_il=None, followup=None, dpts=(10.0, 5.0), dwp=(0.03, 0.01), title=0.002):
    return {"kind": kind, "add": add, "drop": drop, "to_il": to_il, "followup_drop": followup, "score": 0.04,
            "flat": False, "dwp": list(dwp), "wp_base": [0.5, 0.5], "dpts": list(dpts), "dstarts": [1.0, 0.0],
            "dT_horizon": 0.0, "dT_later": 0.0, "dT_rs": 0.0, "dT_po": 0.0, "dpts_later": 0.0, "title_odds": title}


def hrow(as_of, kind, weeks, budget, effective, closes, managers, league_day=None, error=None):
    return {"schema": 1, "run_id": as_of, "mode": "nightly", "cause": "nightly", "as_of": as_of,
            "league_day": league_day or as_of[:10], "published": False,
            "horizon": {"kind": kind, "weeks": weeks, "budget_week": budget, "effective": effective,
                        "closes": closes, "label": kind},
            "managers": {m: {"top": t, "backup": b} for m, (t, b) in managers.items()}, "error": error}


CLOSE5 = "2026-11-16T19:00-08:00"


def history():
    return [
        hrow("2026-11-15T00:05:00-08:00", "chat", [5, 6], 4, "2026-11-16", "2026-11-09T19:00-08:00",
             {"Marcus": (mv("Yu Free", "Bo Bench"), None)}),
        hrow("2026-11-16T00:02:00-08:00", "monday", [5, 6], 5, "2026-11-16", CLOSE5, {}, error="boom"),
        hrow("2026-11-16T00:05:00-08:00", "monday", [5, 6], 5, "2026-11-16", CLOSE5,
             {"Marcus": (mv("Zed Free", "Bo Bench"), mv("Yu Free", "Bo Bench")),
              "Tyler": (mv("Xi Free", "Ty Player10"), None)}),
        hrow("2026-11-16T09:00:00-08:00", "monday", [5, 6], 5, "2026-11-16", CLOSE5,
             {"Marcus": (mv("Xi Free", "Cy Guard"), None)}),
        hrow("2026-11-16T20:00:00-08:00", "chat", [6, 7], 5, "2026-11-18", CLOSE5,
             {"Marcus": (mv("Yu Free", "Ed Forward"), None)}),
        hrow("2026-11-17T00:05:00-08:00", "chat", [6, 7], 5, "2026-11-18", CLOSE5,
             {"Marcus": (mv("Xi Free", "Ed Forward"), None)}),
    ]


def tx(day, time, manager, adds=(), drops=()):
    ps = [{"action": "add", "name": n, "to": {"manager": manager}, "from": {"manager": None}} for n in adds]
    ps += [{"action": "drop", "name": n, "from": {"manager": manager}, "to": {"manager": None}} for n in drops]
    return {"league_day": day, "time": f"{day}T{time}-08:00", "players": ps, "status": "successful", "key": time}


def ledger_entry(eid, manager, adds, drops, claimed_at, claim_week, window):
    return {"id": eid, "kind": "move", "voided": None, "claimed_at": claimed_at, "claim_week": claim_week,
            "window": window, "parsed": {"manager": manager, "add": list(adds), "drop": list(drops),
                                         "il_place": [], "il_activate": []}}


def moves(followed=True, extra=(), entries=()):
    t = [tx("2026-11-16", "01:00:00", "Marcus", ["Zed Free"], ["Bo Bench"])] if followed else []
    return sc.Moves(t + list(extra), list(entries), [])


def card(followed=True, extra=(), entries=(), hist=None):
    w = world(followed)
    c = sc.compute(ROOT, data=w["data"], actuals=w["actuals"], history=hist or history(),
                   moves=moves(followed, extra, entries))
    return c, w


def pick(c, week, kind, m, role="top"):
    return next(p for p in c.picks if p.key == (week, kind, m, role))


# =============================================================================
# s.1 the picks
# =============================================================================

def test_the_monday_pick_is_the_first_error_free_row_on_the_window_day():
    c, _w = card()
    p = pick(c, 5, sc.MONDAY, "Marcus")
    assert p.as_of == "2026-11-16T00:05:00-08:00"          # not the failed 00:02, not the 09:00
    assert (p.move["add"], p.move["drop"]) == ("Zed Free", "Bo Bench")
    b = pick(c, 5, sc.MONDAY, "Marcus", "backup")
    assert b.move["add"] == "Yu Free" and b.role == sc.BACKUP
    assert p.horizon == [5, 6] and p.first_day == "2026-11-16"


def test_the_chat_pick_is_the_first_chat_row_after_the_close_and_needs_the_history_to_cover_it():
    c, _w = card()
    p = pick(c, 5, sc.CHAT, "Marcus")
    assert p.as_of == "2026-11-16T20:00:00-08:00" and p.horizon == [6, 7] and p.first_day == "2026-11-18"
    # week 4's chat row is the first in the history, after week 4's close: no week-4 chat pick
    assert not [x for x in c.picks if x.week == 4]
    fr = sc.frozen_rows(history(), {4: "2026-11-09", **{w: a for w, (a, _b) in WEEKS.items()}})
    assert (4, sc.CHAT) not in fr["rows"] and (5, sc.CHAT) in fr["rows"]
    assert any(n.startswith("week 4: no chat pick") for n in fr["notes"])


def test_a_manager_with_no_move_has_no_pick():
    h = history()
    h[2]["managers"]["Tyler"] = {"top": None, "backup": None}
    c, _w = card(hist=h)
    assert not [p for p in c.picks if p.manager == "Tyler"]


# =============================================================================
# s.2 followed, partly, taken, not; excluded; names through PlayerIndex
# =============================================================================

def test_followed_through_playerindex_names():
    w = world(True)
    t = [tx("2026-11-16", "01:00:00", "Marcus", ["zed free"], ["BO BENCH"])]
    c = sc.compute(ROOT, data=w["data"], actuals=w["actuals"], history=history(), moves=sc.Moves(t, [], []))
    assert pick(c, 5, sc.MONDAY, "Marcus").status == sc.FOLLOWED
    assert sc.same("N. Alexander-Walker", "Nickeil Alexander-Walker")
    assert sc.same("Jusuf Nurkić", "Jusuf Nurkic")


def test_partly_both_ways_and_not():
    _c, w = card()
    def status(t):
        c = sc.compute(ROOT, data=w["data"], actuals=w["actuals"], history=history(), moves=sc.Moves(t, [], []))
        return pick(c, 5, sc.MONDAY, "Marcus")
    p = status([tx("2026-11-16", "01:00:00", "Marcus", ["Zed Free"], ["Al Point"])])
    assert p.status == sc.PARTLY and p.status_detail["dropped_instead"] == ["Al Point"]
    p = status([tx("2026-11-16", "01:00:00", "Marcus", ["Xi Free"], ["Bo Bench"])])
    assert p.status == sc.PARTLY and p.status_detail["added_instead"] == ["Xi Free"]
    assert status([]).status == sc.NOT


def test_netted_a_move_made_and_undone_in_the_window_is_no_move():
    _c, w = card()
    t = [tx("2026-11-16", "01:00:00", "Marcus", ["Zed Free"], ["Bo Bench"]),
         tx("2026-11-16", "01:10:00", "Marcus", ["Bo Bench"], ["Zed Free"])]
    c = sc.compute(ROOT, data=w["data"], actuals=w["actuals"], history=history(), moves=sc.Moves(t, [], []))
    assert pick(c, 5, sc.MONDAY, "Marcus").status == sc.NOT
    assert sc.net_change([(1, ["A"], ["B"]), (2, ["B"], ["A"])]) == ([], [])


def test_taken_by_another_manager():
    c, _w = card(followed=False, extra=[tx("2026-11-16", "02:00:00", "Tyler", ["Zed Free"], ["Ty Player3"])])
    p = pick(c, 5, sc.MONDAY, "Marcus")
    assert p.status == sc.TAKEN and p.status_detail == {"by": "Tyler"}


def test_followed_backup_counts_the_week_as_followed():
    _c, w = card()
    t = [tx("2026-11-16", "01:00:00", "Marcus", ["Yu Free"], ["Bo Bench"])]
    c = sc.compute(ROOT, data=w["data"], actuals=w["actuals"], history=history(), moves=sc.Moves(t, [], []))
    assert pick(c, 5, sc.MONDAY, "Marcus", "backup").status == sc.FOLLOWED
    v = sc.hub_view(c, {}, ["Marcus", "Tyler"])
    row = next(r for r in v["teams"]["Marcus"]["rows"] if r["kind"] == sc.MONDAY)
    assert row["status"] == "Followed backup" and "Top pick: +Zed Free" in row["meta"]
    assert c.season("Marcus")["followed"] >= 1


def test_excluded_when_he_moved_before_the_advice_ran_but_not_for_a_claim_applied():
    early = [tx("2026-11-16", "00:01:00", "Marcus", ["Xi Free"], ["Cy Guard"])]
    c, _w = card(followed=False, extra=early)
    assert pick(c, 5, sc.MONDAY, "Marcus").excluded == "moved before the advice ran"
    # the same add applying his chat claim for this window doesn't exclude him
    ent = ledger_entry(1, "Marcus", ["Xi Free"], ["Cy Guard"], "2026-11-12T10:00:00-08:00", 4, "2026-11-16")
    w = world(False)
    m = sc.Moves(early, [ent], [{"manager": "Marcus", "player": "Xi Free", "window": "2026-11-16",
                                 "claim_week": 4, "entry": 1}])
    c = sc.compute(ROOT, data=w["data"], actuals=w["actuals"], history=history(), moves=m)
    assert pick(c, 5, sc.MONDAY, "Marcus").excluded is None


def test_the_chat_pick_is_followed_through_the_ledger():
    ent = ledger_entry(2, "Marcus", ["Yu Free"], ["Ed Forward"], "2026-11-16T21:00:00-08:00", 5, "2026-11-18")
    c, _w = card(entries=[ent])
    assert pick(c, 5, sc.CHAT, "Marcus").status == sc.FOLLOWED
    before = ledger_entry(3, "Marcus", ["Xi Free"], ["Ed Forward"], "2026-11-16T19:30:00-08:00", 5, "2026-11-18")
    c, _w = card(entries=[before])
    assert pick(c, 5, sc.CHAT, "Marcus").excluded == "claimed before the advice ran"


# =============================================================================
# s.3 the real points: the one definition, its days, in progress; the recount
# =============================================================================

def _by_hand(w, manager, add, out, days):
    """The definition written out a third way: per day, the real active roster
    with add in and out out (and the reverse), each lineup's best total by
    brute force over every subset that fits the seats."""
    import itertools
    from modules.lineup_fill import exact_fill
    lu = w["data"].lineups
    total = 0.0
    for d in days:
        rows = lu[(lu.date == d) & (lu.manager == manager) & (lu.slot != "IL")]
        act = [n for n in rows.player_name if n not in (add, out)]
        posd = {n: p for n, p in MARCUS + [MARCUS_IL] + TYLER + FREE}

        def pts(n):
            g = w["games"][(d, n)]
            return 0.0 if g is None or g == "dnp" else _fp(g)

        def best(names):
            pool = [(n, frozenset(posd[n].split(",")), pts(n)) for n in names if pts(n) > 0]
            bestv = 0.0
            for k in range(min(10, len(pool)), -1, -1):
                for combo in itertools.combinations(pool, k):
                    s, _b, _a = exact_fill(list(combo))
                    if len(s) == k:
                        bestv = max(bestv, sum(x[2] for x in combo))
            return bestv
        total += best(act + [add]) - best(act + ([out] if out else []))
    return round(total, 2)


def test_real_points_is_the_written_definition_followed_and_not():
    for followed in (True, False):
        c, w = card(followed)
        p = pick(c, 5, sc.MONDAY, "Marcus")
        assert p.finished and p.days_scored == p.days_total == 4
        assert p.real == pytest.approx(_by_hand(w, "Marcus", "Zed Free", "Bo Bench", DAYS[:4]), abs=0.011)
    # the same move on the same days is worth the same whether he made it or not
    a, _ = card(True)
    b, _ = card(False)
    # (the rosters around them differ only by the move itself)
    assert pick(a, 5, sc.MONDAY, "Marcus").real == pytest.approx(pick(b, 5, sc.MONDAY, "Marcus").real, abs=0.011)


def test_a_horizon_not_finished_is_in_progress_with_the_points_so_far():
    c, _w = card()
    p = pick(c, 5, sc.CHAT, "Marcus")                 # weeks 6-7; 11-21 not logged
    assert not p.finished and p.days_scored == 3 and p.days_total == 4
    v = sc.hub_view(c, {}, ["Marcus", "Tyler"])
    row = next(r for r in v["teams"]["Marcus"]["rows"] if r["kind"] == sc.CHAT)
    assert row["pts_sub"] == "so far"


def test_the_outgoing_player_by_kind():
    assert sc.outgoing(mv("A", "B"), 0) == "B" and sc.outgoing(mv("A", "B"), 1) == "B"
    assert sc.outgoing(mv("A", kind="add_open"), 0) is None
    il = mv("A", kind="il_add", to_il="C", followup="D")
    assert sc.outgoing(il, 0) == "C" and sc.outgoing(il, 1) == "D"
    assert sc.outgoing(mv("A", "B", kind="il_swap", to_il="C"), 1) == "C"
    with pytest.raises(sc.ScorecardError):
        sc.outgoing(mv("A", kind="il_stash"), 0)


def test_a_stash_is_not_scored_and_says_so():
    h = history()
    h[2]["managers"]["Marcus"]["top"] = mv("Zed Free", kind="il_stash")
    c, _w = card(hist=h)
    p = pick(c, 5, sc.MONDAY, "Marcus")
    assert p.real is None and "stash" in p.unscored
    v = sc.hub_view(c, {}, ["Marcus"])
    assert next(r for r in v["teams"]["Marcus"]["rows"] if r["kind"] == sc.MONDAY)["pts"] == "Not scored"


def test_a_followed_picks_matchup_results_are_facts_from_the_scores():
    c, w = card()
    p = pick(c, 5, sc.MONDAY, "Marcus")
    from modules import team_stats as ts
    S = ts.load_season(CURRENT_SEASON, ROOT, w["data"], values=False)
    for wk in (5, 6):
        a, b = S.weeks[wk].scores["Marcus"], S.weeks[wk].scores["Tyler"]
        assert p.results[wk] == ("W" if a > b else "L" if a < b else "T")


def test_the_independent_recount_agrees_and_catches_a_planted_error():
    c, w = card()
    rc = sc.recount(c, ROOT, data=w["data"], actuals=w["actuals"])
    assert rc["checked"] == len([p for p in c.picks if p.real is not None and not p.excluded]) > 0
    assert rc["days"] > 0 and rc["mismatches"] == [] and rc["unrecountable"] == []
    # negative control: one day's primary value off by a point is caught
    p = pick(c, 5, sc.MONDAY, "Marcus")
    d, v, a, o = p.trace[0]
    p.trace[0] = (d, v + 1.0, a, o)
    rc = sc.recount(c, ROOT, data=w["data"], actuals=w["actuals"])
    assert any(m.day == d for m in rc["mismatches"])


def test_the_recount_names_a_day_it_cannot_recount():
    c, w = card()
    for rec in w["actuals"]["players"].values():
        if rec["name"] == "Zed Free":
            rec["cat_days"].pop("2026-11-16")
    rc = sc.recount(c, ROOT, data=w["data"], actuals=w["actuals"])
    assert any(d == "2026-11-16" and "categories" in why for _k, d, why in rc["unrecountable"])


def test_the_search_agrees_with_exact_fill_on_random_rosters():
    from modules.team_stats import best_lineup
    rng = random.Random(3)
    opts = ["PG", "SG", "SF", "PF", "C", "PG,SG", "SG,SF", "SF,PF", "PF,C"]
    for _ in range(300):
        n = rng.randint(6, 16)
        ps = [(rng.choice(opts).split(","), round(rng.uniform(-5, 60), 2)) for _i in range(n)]
        a = best_lineup([(i, frozenset(p), v) for i, (p, v) in enumerate(ps)])[0]
        b = sc.search_best([(frozenset(p), v) for p, v in ps])
        assert a == pytest.approx(b, abs=1e-6)


def test_one_definition_the_lineup_is_team_stats_best_lineup():
    src = inspect.getsource(sc.day_value)
    assert "best_lineup" in src and "exact_fill" not in inspect.getsource(sc.real_points)


# =============================================================================
# s.4 the season line, the hub's strings, the size
# =============================================================================

def test_the_season_line():
    c, _w = card()
    line = c.season("Marcus")
    assert line["picks"] == 2 and line["followed"] == 1
    assert line["followed_points"] == pytest.approx(pick(c, 5, sc.MONDAY, "Marcus").real)
    assert line["every_pick_points"] == pytest.approx(pick(c, 5, sc.MONDAY, "Marcus").real)   # the chat pick isn't finished
    v = sc.season_view(line)
    assert v["head"] == "Followed 1 of 2"
    assert [t["label"] for t in v["tiles"]] == ["Followed picks", "Every pick"]
    none = sc.season_view({"picks": 1, "followed": 0, "partly": 0, "followed_points": 0.0,
                           "every_pick_points": 0.0, "finished": 0, "followed_finished": 0,
                           "followed_so_far": 0.0, "followed_started": 0})
    assert [t["value"] for t in none["tiles"]] == ["—", "—"]


# --- AF1 (Nick 12-14): the backup followed partly, and the followed picks still in progress

def _p(week, kind, role, status, real, finished, *, add="Zed Free", drop="Bo Bench", detail=None, days=5, m="Marcus"):
    p = sc.Pick(week=week, kind=kind, role=role, manager=m, run_id="x", as_of="2026-11-16T00:05:00-08:00",
                horizon=[week, week + 1], first_day="2026-11-16", move=mv(add, drop))
    p.status, p.real, p.finished, p.status_detail, p.days_scored = status, real, finished, detail or {}, days
    return p


def nicks_shape():
    """Two followed picks in progress, one finished taken pick whose backup he followed partly."""
    return [_p(7, sc.MONDAY, sc.TOP, sc.FOLLOWED, 120.5, False), _p(7, sc.CHAT, sc.TOP, sc.FOLLOWED, 52.2, False),
            _p(6, sc.MONDAY, sc.TOP, sc.TAKEN, 31.0, True, detail={"by": "Tyler"}),
            _p(6, sc.MONDAY, sc.BACKUP, sc.PARTLY, 8.0, True, add="Yu Free")]


def _card(picks):
    return sc.Card(picks, [], "2026-12-14", ["Marcus", "Tyler"], [6, 7])


def test_nicks_row_says_both_and_the_followed_tile_shows_the_points_so_far():
    from modules.hub_v2 import page_advice as pa
    c = _card(nicks_shape())
    v = sc.hub_view(c, {"Marcus": "Glass Cannons"}, ["Marcus", "Tyler"])
    s = v["teams"]["Marcus"]
    assert s["season"]["head"] == "Followed 2 of 3 · 1 partly"              # the count is as before
    assert [r["status"] for r in s["rows"] if r["week"] == 6] == ["Taken by Tyler · backup partly"]
    assert sum("artly" in r["status"] for r in s["rows"]) == 1              # ... and one row says it
    assert s["season"]["tiles"] == [
        {"label": "Followed picks", "value": "+172.7", "sub": "so far", "dir": "up"},
        {"label": "Every pick", "value": "+31.0 pts", "sub": "", "dir": "up"}]        # finished picks only
    me, tyler = v["league"]
    assert (me["pts"], me["pts_sub"], me["every"]) == ("+172.7", "so far", "+31.0")
    assert (tyler["pts"], tyler["pts_sub"]) == ("—", "")
    h = pa.scorecard_html(sc.team_card(v, "Marcus"), "Marcus")
    assert '+172.7 <em class="ar-sf">so far</em></b>' in h and '<td>+172.7 <em class="ar-sf">so far</em></td>' in h
    assert "Taken by Tyler · backup partly" in h.replace("&middot;", "·")


def test_not_followed_backup_partly_and_the_words_that_stay():
    def st(top, back=None, **k):
        return sc._status(_p(6, sc.MONDAY, sc.TOP, top, 1.0, True, **k),
                          None if back is None else _p(6, sc.MONDAY, sc.BACKUP, back, 1.0, True))[0]
    assert st(sc.NOT, sc.PARTLY) == "Not followed · backup partly"
    assert st(sc.NOT, sc.NOT) == st(sc.NOT) == "Not followed"
    assert st(sc.TAKEN, sc.NOT, detail={"by": "Tyler"}) == "Taken by Tyler"
    assert st(sc.PARTLY, sc.PARTLY) == "Partly" and st(sc.TAKEN, sc.FOLLOWED, detail={"by": "Tyler"}) == "Followed backup"


def test_once_a_followed_pick_finishes_the_tile_is_the_finished_points_and_no_followed_pick_is_a_dash():
    ps = nicks_shape()
    ps[0].finished = True
    t = sc.season_view(_card(ps).season("Marcus"))["tiles"][0]
    assert t == {"label": "Followed picks", "value": "+120.5 pts", "sub": "", "dir": "up"}
    none = sc.season_view(_card(nicks_shape()[2:]).season("Marcus"))["tiles"][0]
    assert none["value"] == "—" and none["sub"] == ""
    soon = _card([_p(7, sc.CHAT, sc.TOP, sc.FOLLOWED, 0.0, False, days=0)])           # joins next Monday: no day yet
    assert sc.season_view(soon.season("Marcus"))["tiles"][0]["value"] == "—"
    lost = _card([_p(7, sc.MONDAY, sc.TOP, sc.FOLLOWED, -12.3, False)])
    assert sc.season_view(lost.season("Marcus"))["tiles"][0] == {"label": "Followed picks", "value": "−12.3",
                                                                "sub": "so far", "dir": "down"}


def test_a_manager_whose_advice_failed_in_the_frozen_row_is_read_from_his_next_run():
    h = history()
    h[2]["managers"]["Marcus"] = {"error": "ValueError: x", "top": None, "backup": None}
    c, _w = card(hist=h)
    p = pick(c, 5, sc.MONDAY, "Marcus")
    assert p.as_of == "2026-11-16T09:00:00-08:00" and p.move["add"] == "Xi Free"       # his first run with advice
    t = pick(c, 5, sc.MONDAY, "Tyler")
    assert t.as_of == "2026-11-16T00:05:00-08:00"                                      # the others' frozen row stands
    h[3]["managers"]["Marcus"] = {"error": "ValueError: x", "top": None, "backup": None}
    c, _w = card(hist=h)
    assert not [p for p in c.picks if p.key[:3] == (5, sc.MONDAY, "Marcus")]


def test_the_page_strings_and_the_text_rule():
    from modules.hub_v2 import page_advice as pa, infotips
    c, _w = card()
    v = sc.hub_view(c, {"Marcus": "Glass Cannons", "Tyler": "Zone Defense"}, ["Marcus", "Tyler"])
    h = pa.scorecard_html(sc.team_card(v, "Marcus"), "Marcus")
    for s in ("Scorecard", "Followed 1 of 2", "Followed picks", "Every pick", "Wks 5–6", "Monday",
              "Chat", "+ Zed Free", "− Bo Bench", "Pred +15.0", "Glass Cannons", "so far"):
        assert s in h, s
    title, body = infotips.tip("advice_scorecard")
    assert title == "Scorecard" and len(body) < 420
    # the card computes nothing: every number on it is a view string
    for r in v["teams"]["Marcus"]["rows"]:
        assert r["pts"] in h and r["when"] in h
    assert "px" not in pa.CSS.split(".ar-sc-top")[1] and "#" not in pa.CSS.split(".ar-sc-top")[1]
    from modules.hub_v2.text import clean
    err = pa.scorecard_html(sc.team_card({"error": "x"}, "Marcus"), "Marcus")
    assert clean(sc.ERROR_LINE) in err


def test_the_card_rides_in_the_teams_lazy_part_and_its_size():
    """A full season (weeks 1-21, both picks every week) stays a few KB in the
    team's part; the first load gains only the CSS."""
    from modules.hub_v2 import page_advice as pa
    picks = []
    for w in range(1, 22):
        for kind in (sc.MONDAY, sc.CHAT):
            p = sc.Pick(week=w, kind=kind, role=sc.TOP, manager="Marcus", run_id="x", as_of="2026-11-16T00:05:00-08:00",
                        horizon=[w, w + 1], first_day="2026-11-16",
                        move=mv("Kellan Rookwood-Ashgrove", "Lorcan Merriwen-Valemont"))
            p.status, p.real, p.finished, p.results = sc.FOLLOWED, 23.45, True, {w: "W", w + 1: "L"}
            picks.append(p)
    c = sc.Card(picks, [], "2027-03-28", ["Marcus", "Tyler", "Dana", "Jordan"], list(range(1, 22)))
    h = pa.scorecard_html(sc.team_card(sc.hub_view(c, {}, ["Marcus", "Tyler", "Dana", "Jordan"]), "Marcus"), "Marcus")
    assert len(gzip.compress(h.encode())) < 8_000
    assert len(pa.CSS.split(".ar-sc-top", 1)[1].encode()) < 1_600
    src = inspect.getsource(pa.team_html)
    assert "scorecard_html" in src                   # inside team_html: the team's lazy part (publish.market_files)


def test_the_soft_view_never_raises():
    lines = []
    v = sc.soft(Path("/nonexistent"), None, None, {}, ["Marcus"], echo=lines.append)
    assert v["error"] and lines and lines[0].startswith("ADVICE SCORECARD FAILED")


# =============================================================================
# s.5 the re-check
# =============================================================================

def test_the_recheck_reports_on_a_fixture():
    sys.path.insert(0, str(ROOT / "scripts"))
    import advice_recheck as ar
    rows = [{"week": 5, "kind": "monday", "manager": "Marcus", "role": "top", "dwp": [0.03, 0.01], "title_odds": -0.01,
             "real": 10.0},
            {"week": 5, "kind": "monday", "manager": "Marcus", "role": "backup", "dwp": [0.02, 0.01], "title_odds": 0.05,
             "real": 30.0},
            {"week": 6, "kind": "monday", "manager": "Marcus", "role": "top", "dwp": [0.02, 0.0], "title_odds": None,
             "real": 5.0}]
    rep = ar.report(rows)
    assert rep["events"] == 1 and rep["advice"] == 10.0
    assert rep["by_lambda"][0.0] == {"points": 10.0, "differs": 0, "skipped": 0}
    assert rep["by_lambda"][0.5]["points"] == 30.0 and rep["by_lambda"][0.5]["differs"] == 1
    c, _w = card()
    assert all(r["real"] is not None for r in sc.recheck_rows(c))


# =============================================================================
# real state, read-only (skips without it)
# =============================================================================

@pytest.mark.slow                       # 8.1 s on Nick's 3.14 (12-08): the real state's full read
@pytest.mark.real
@pytest.mark.skipif(not (ROOT / "output" / "advice_history.jsonl").is_file(), reason="no real state here")
def test_real_state_computes_and_recounts_read_only():
    c = sc.compute(ROOT)
    assert c.picks and min(p.week for p in c.picks) >= 1
    rc = sc.recount(c, ROOT)
    assert rc["mismatches"] == []
