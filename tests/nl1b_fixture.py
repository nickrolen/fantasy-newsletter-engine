"""NL1B's made-up league (Marcus, Tyler, Dana, Jordan): one week whose report,
logs, daily numbers, moves and odds fire all 16 figures. Every number is
invented; the tests recount each figure from these inputs, never from the
figure's own data."""

from datetime import date, datetime, timedelta

from modules.league_clock import league_tz
from modules.team_stats import Row

M = ("Marcus", "Tyler", "Dana", "Jordan")
TEAM = {"Marcus": "Glass Cannons", "Tyler": "Zone Defense", "Dana": "Night Shift", "Jordan": "Fast Break Bros"}
SLOT = {"Marcus": "blue", "Tyler": "teal", "Dana": "plum", "Jordan": "orange"}
MONO = {"Marcus": "GC", "Tyler": "ZD", "Dana": "NS", "Jordan": "FB"}
WEEK = 12
DAYS = [date(2027, 1, 11) + timedelta(days=i) for i in range(7)]            # a Monday
SEASON_START = date(2026, 12, 14)
PAIRS = (("Marcus", "Tyler"), ("Dana", "Jordan"))

# each manager's starters: name -> (positions, slot, {day index: points})
STARTS = {
    "Marcus": {"Dev Okafor": ("C", "C", {0: 58.5, 2: 61.0, 4: 94.0, 6: 52.5}),
               "Arlo Finch": ("PG,SG", "G", {1: 41.0, 3: 55.5, 5: 38.0}),
               "Luca Brandt": ("SF,PF", "F", {0: 33.0, 3: 47.5, 6: 29.0}),
               "Omar Reyes": ("SG", "SG", {2: 24.5, 4: 31.0})},
    "Tyler": {"Kade Moss": ("PG", "PG", {0: 44.0, 1: 52.0, 3: 63.0, 5: 47.0}),
              "Theo Marsh": ("PG,SG", "Util", {1: 39.5, 3: 58.5, 5: 41.0}),
              "Nico Vale": ("SG", "SG", {0: 36.0, 2: 31.5, 6: 40.0}),
              "Eli Stroud": ("PF,C", "C", {2: 22.0, 4: 12.5}),
              "Ben Iyer": ("SF", "SF", {1: 28.0, 6: 24.0})},
    "Dana": {"Rafael Quint": ("C,PF", "C", {0: 49.0, 3: 71.0, 5: 45.5}),
             "Bram Ivesdale": ("SF", "SF", {1: 30.5, 3: 44.0, 6: 35.0}),
             "Milo Serrat": ("PG", "PG", {2: 38.0, 4: 27.5, 6: 33.0})},
    "Jordan": {"Ike Mbeki": ("PF,SF", "PF", {0: 46.5, 2: 39.0, 4: 42.0}),
               "Sam Hale": ("SG,PG", "G", {1: 34.0, 3: 52.5, 5: 29.5}),
               "Cal Winters": ("C", "C", {2: 31.0, 6: 37.5})},
}
# bench: one night that would have won it for Tyler (started: Eli Stroud, 12.5)
BENCH = {"Tyler": {"Dorian Dunmore": ("C", {4: 61.5})}}


def rows(starts=STARTS, days=DAYS, bench=BENCH, week=WEEK):
    out = []
    for m, ps in starts.items():
        for n, (pos, slot, by) in ps.items():
            for i, fp in by.items():
                out.append(Row(season="2026-27", week=week, date=days[i].isoformat(), manager=m, player=n,
                               positions=frozenset(pos.split(",")), pos_str=pos, slot=slot, had_game=True,
                               is_injured=False, fp=fp))
    for m, ps in bench.items():
        for n, (pos, by) in ps.items():
            for i, fp in by.items():
                out.append(Row(season="2026-27", week=week, date=days[i].isoformat(), manager=m, player=n,
                               positions=frozenset(pos.split(",")), pos_str=pos, slot="BN", had_game=True,
                               is_injured=False, fp=fp))
    return out


def score(m, starts=STARTS):
    return round(sum(sum(by.values()) for _p, _s, by in starts[m].values()), 2)


def _group(pos):
    tags = pos.split(",")
    g, f, c = (sum(t in s for t in tags) for s in (("PG", "SG"), ("SF", "PF"), ("C",)))
    return "center" if c >= max(g, f) else "forward" if f >= g else "guard"


# next week's grid: starts a day, each manager
GRID = {"Marcus": (5, 4, 7, 10, 3, 9, 8), "Tyler": (4, 6, 6, 7, 2, 6, 6), "Dana": (5, 4, 7, 5, 3, 8, 7),
        "Jordan": (6, 5, 6, 8, 4, 6, 7)}
# each roster's projected FPPG: [(player, positions, fppg)]
ROSTER = {
    "Marcus": [("Dev Okafor", "C", 55.0), ("Hal Brix", "C", 41.0), ("Arlo Finch", "PG,SG", 36.0),
               ("Luca Brandt", "SF,PF", 34.0), ("Omar Reyes", "SG", 24.0)],
    "Tyler": [("Kade Moss", "PG", 46.0), ("Theo Marsh", "PG,SG", 42.0), ("Nico Vale", "SG", 35.0),
              ("Eli Stroud", "PF,C", 21.0), ("Ben Iyer", "SF", 27.0)],
    "Dana": [("Rafael Quint", "C,PF", 48.0), ("Bram Ivesdale", "SF", 33.0), ("Milo Serrat", "PG", 38.0),
             ("Vik Anand", "SG", 31.0)],
    "Jordan": [("Ike Mbeki", "PF,SF", 44.0), ("Sam Hale", "SG,PG", 39.0), ("Cal Winters", "C", 30.0),
               ("Ray Cobb", "PG", 28.0)],
}


def report():
    mus = []
    for a, b in PAIRS:
        sa, sb = score(a), score(b)
        mus.append({"manager_a": a, "manager_b": b, "score_a": sa, "score_b": sb,
                    "winner": a if sa > sb else b, "margin": abs(sa - sb)})
    ts = []
    for m in M:
        g = {k: {"total_fp": 0.0, "games": 0, "players": []} for k in ("guard", "forward", "center")}
        for n, (pos, _s, by) in STARTS[m].items():
            x = g[_group(pos)]
            x["total_fp"] = round(x["total_fp"] + sum(by.values()), 2)
            x["games"] += len(by)
            x["players"].append(n)
        k = sum(len(by) for _p, _s, by in STARTS[m].values())
        ts.append({"manager": m, "team_name": TEAM[m], "weekly_fp": score(m), "starts": k,
                   "points_per_start": round(score(m) / k, 2), "positional_stats": g})
    days2 = [DAYS[-1] + timedelta(days=1 + i) for i in range(7)]
    games = (8, 5, 9, 11, 3, 8, 7)
    seats = ["PG", "SG", "G", "SF", "PF", "F", "C", "C", "UTIL", "UTIL"]
    ms = {}
    for m in M:
        ms[m] = {"startable_games": sum(GRID[m]), "unmatched_players": [],
                 "daily_detail": [{"date": d.isoformat(), "started": s, "benched": 1 if s == 10 else 0,
                                   "open_slots": seats[s:], "benched_players": ["Hal Brix"] if s == 10 else [],
                                   "fillable": 10 - s, "injured_with_game": 0} for d, s in zip(days2, GRID[m])],
                 "player_breakdown": [{"player": n, "positions": p, "proj_fppg": f} for n, p, f in ROSTER[m]]}
    lost = score("Marcus") - score("Tyler")
    return {
        "metadata": {"week": WEEK, "season_year": "2026-2027", "lines": {"source": "closing"},
                     "date_range": {"start": DAYS[0].isoformat(), "end": DAYS[-1].isoformat()}},
        "matchup_summaries": mus, "team_stats": ts,
        "current_standings": [{"manager": m, "record": r} for m, r in
                              (("Marcus", "8-4"), ("Dana", "7-5"), ("Jordan", "5-7"), ("Tyler", "4-8"))],
        "luck_index": {"managers": {m: {"actual_wins": w, "games_played": 12, "points_for": pf * 12,
                                        "avg_points_for": pf, "avg_points_against": pa}
                                    for m, w, pf, pa in (("Marcus", 8.0, 1702.4, 1610.3), ("Dana", 7.0, 1588.1, 1571.6),
                                                         ("Jordan", 5.0, 1601.9, 1655.2),
                                                         ("Tyler", 4.0, 1688.7, 1744.0))}},
        "power_rankings": [{"manager": m, "team_name": TEAM[m], "title_odds": o} for m, o in
                           (("Marcus", 61.0), ("Dana", 22.0), ("Jordan", 12.0), ("Tyler", 5.0))],
        "player_of_week": {"winner": {"player_name": "Dev Okafor", "manager": "Marcus", "nba_team": "POR",
                                      "total_fp": 266.0, "games": 4, "fppg": 66.5}},
        "what_if": {"manager_analysis": {
            "Marcus": {"total_potential_gain": 18.0, "would_flip_matchup": False, "best_swap": None},
            "Tyler": {"total_potential_gain": 49.0, "would_flip_matchup": 49.0 > lost,
                      "best_swap": {"date": DAYS[4].isoformat(), "bench_player": "Dorian Dunmore", "bench_player_fp": 61.5,
                                    "starter_replaced": "Eli Stroud", "starter_fp": 12.5, "slot": "C", "gain": 49.0}},
            "Dana": {"total_potential_gain": 41.0, "would_flip_matchup": False, "best_swap": None},
            "Jordan": {"total_potential_gain": 30.0, "would_flip_matchup": False,
                       "best_swap": {"date": DAYS[1].isoformat(), "bench_player": "Ray Cobb", "bench_player_fp": 40.0,
                                     "starter_replaced": "Cal Winters", "starter_fp": 31.0, "slot": "C", "gain": 9.0}}}},
        "record_book": {"team_records": [{"record": "Highest Weekly Team Score", "entries": [
            {"rank": 1, "value": 2811.4, "holder": "Marcus", "season": "2026-27", "detail": f"Wk {WEEK}",
             "is_current_season": True},
            {"rank": 2, "value": 2773.1, "holder": "Tyler", "season": "2024-25", "detail": "Wk 7",
             "is_current_season": False}]}]},
        "record_updates": [],
        "waiver_roi": {"managers": {
            "Marcus": {"adds": [{"player_name": "Arlo Finch", "date": "2027-01-04", "total_fp": 260.0}]},
            "Tyler": {"adds": [{"player_name": "Theo Marsh", "date": "2026-12-21", "total_fp": 429.0},
                               {"player_name": "Theo Marsh", "date": "2026-12-14", "total_fp": 11.0}]},
            "Dana": {"adds": [{"player_name": "Milo Serrat", "date": "2027-01-04", "total_fp": 210.5}]},
            "Jordan": {"adds": []}}},
        "rosters": {m: [n for n, _p, _f in ROSTER[m]] for m in M},
        "schedule_strength": {"upcoming_week": {
            "week": WEEK + 1, "start_date": days2[0].isoformat(), "end_date": days2[-1].isoformat(),
            "nba_games_by_day": {d.isoformat(): g for d, g in zip(days2, games)}, "free_agent_pool_size": 175,
            "weekly_add_budget": 3, "add_data_synced": True, "managers": ms}},
    }


def actuals():
    """player_actuals' shape: every league day from SEASON_START through the week."""
    n = (DAYS[-1] - SEASON_START).days + 1
    alld = [(SEASON_START + timedelta(days=i)).isoformat() for i in range(n)]

    def days(by):
        return {d: ([by[d], 1] if d in by else [0.0, 0]) for d in alld}

    def wk(m, p):
        return {DAYS[i].isoformat(): v for i, v in STARTS[m][p][2].items()}
    before = {f"2026-12-{d}": v for d, v in ((15, 44.0), (17, 51.5), (19, 38.0), (21, 47.0), (23, 55.0), (26, 49.5),
                                             (28, 42.0), (30, 58.0))}
    before.update({"2027-01-02": 46.0, "2027-01-04": 70.5, "2027-01-06": 40.0, "2027-01-08": 66.5})
    people = {
        "Dev Okafor": {**before, **wk("Marcus", "Dev Okafor")},
        "Arlo Finch": {"2027-01-03": 12.0, "2027-01-05": 62.5, "2027-01-07": 63.0, **wk("Marcus", "Arlo Finch")},
        "Theo Marsh": {"2026-12-20": 9.0, "2026-12-22": 80.0, "2026-12-29": 95.0, "2027-01-06": 115.0,
                       **wk("Tyler", "Theo Marsh")},
        "Milo Serrat": {"2027-01-05": 60.0, "2027-01-08": 52.0, **wk("Dana", "Milo Serrat")},
        "Gus Farrow": {"2027-01-02": 50.0, "2027-01-06": 48.5, "2027-01-12": 37.0, "2027-01-15": 41.0},
        "Pete Lang": {"2026-12-23": 88.0, "2027-01-13": 21.5},
    }
    return {"first_day": SEASON_START.isoformat(), "extra_names": {},
            "roster_names": {n: i for i, n in enumerate(people)},
            "players": {str(i): {"name": n, "days": days(by)} for i, (n, by) in enumerate(people.items())}}


def tx(day, typ, moves, void=()):
    """One transaction: moves [("add"|"drop", manager, player)]."""
    fa = {"type": "freeagents", "manager": None}
    return {"league_day": day, "type": typ, "rulings": [{"kind": "void", "player": v} for v in void],
            "players": [{"action": a, "name": p, "from": fa if a == "add" else {"type": "team", "manager": m},
                         "to": {"type": "team", "manager": m} if a == "add" else fa} for a, m, p in moves]}


def transactions():
    return [tx("2026-12-21", "drop", [("drop", "Tyler", "Pete Lang")]),
            tx("2026-12-21", "add", [("add", "Tyler", "Theo Marsh")]),
            tx("2027-01-04", "add/drop", [("add", "Marcus", "Arlo Finch"), ("drop", "Marcus", "Gus Farrow")]),
            tx("2027-01-04", "drop", [("drop", "Dana", "One Guy")]),
            tx("2027-01-04", "drop", [("drop", "Dana", "Two Guy")]),
            tx("2027-01-04", "add", [("add", "Dana", "Milo Serrat")]),
            tx("2027-01-04", "add", [("add", "Dana", "Three Guy")])]


def winprob(a, b):
    t0 = datetime(2027, 1, 11, 8, tzinfo=league_tz())
    if a == "Marcus":
        vals = (62, 71, 66, 48, 27, 39, 58, 96)
    else:
        vals = (50, 47, 55, 61, 52, 64, 70, 99)
    return [(t0 + timedelta(hours=20 * i), float(v), 100.0 - v, "") for i, v in enumerate(vals)]


def lost():
    def one(p, st):
        return {"points_lost": p, "starts_lost": st, "missed": st, "unvalued": 0, "players": []}
    return {"Marcus": one(20.0, 1), "Tyler": one(96.5, 3), "Dana": one(31.0, 1), "Jordan": one(155.0, 4)}


def title():
    return {"weeks": [8, 9, 10, 11, 12], "series": {"Marcus": [35.0, 41.0, 48.0, 47.0, 61.0],
                                                    "Tyler": [30.0, 26.0, 20.0, 19.0, 5.0],
                                                    "Dana": [20.0, 19.0, 21.0, 20.0, 22.0],
                                                    "Jordan": [15.0, 14.0, 11.0, 14.0, 12.0]}}


def sources():
    daily = {m: {d.isoformat(): 0.0 for d in DAYS} for m in M}
    for r in rows():
        if r.starter:
            daily[r.manager][r.date] = round(daily[r.manager][r.date] + r.fp, 2)
    return dict(daily=daily, lost=lost(), title=title(), winprob=winprob, rows=rows(), actuals=actuals(),
                transactions=transactions(), ledger=[])
