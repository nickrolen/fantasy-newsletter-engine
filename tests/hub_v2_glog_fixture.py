"""PC2: the player card's game log, seasons, career table and every remaining
week on the synthetic payload (tests/test_hub_v2.py's), by the REAL engine path
(modules/hub_v2/glog.build and weeks_block) over made-up inputs: the invented
league of tests/hub_5d2_world.py (its NBA schedule and fantasy weeks; each row
takes its pcard stand-in's team, hub_v2_pcard_fixture.stand_ins), a made-up
actuals cache whose points ARE the categories at the league's values, made-up
tag records, injury and rest entries, a projection log, past seasons (an
NBA_GAMELOGS-shaped blob), NBA_SEASONS-shaped season totals and league history.
Made-up names, teams and numbers only.

The cast (by payload row order):
  rostered #1  every reason a missed game can carry (a tag with Yahoo's note,
               an injury entry, a b2b rest entry, none), two past seasons (one
               traded: TOT), ranked; a stat-corrected day (cat_corrections)
  rostered #2  one past season, under the rank's games minimum
  last rostered  not tracked (no actuals record): "No game log"
  the free agent tracked; no projection log rows at all (vs proj a dash);
               last season on Marcus's roster, dropped
"""

import random
from datetime import date, timedelta

import hub_5d2_world as W
import hub_v2_pcard_fixture as CF

ORDER = ["FGM", "FGA", "FTM", "FTA", "3PTM", "PTS", "REB", "AST", "ST", "BLK", "TO"]
VALUES = {"FGM": 1.0, "FGA": -0.45, "FTM": 1.0, "FTA": -0.75, "3PTM": 3.0, "PTS": 0.5, "REB": 1.5, "AST": 2.0,
          "ST": 3.0, "BLK": 3.0, "TO": -2.0}
DAY = CF.DAY                                   # Wed 12-02 (week 7)
THROUGH = DAY - timedelta(days=1)
LOG_START = DAY - timedelta(days=3)            # the projection log's first "day" row
PAST = ["2024-25", "2025-26"]


def counts(rnd) -> list:
    fgm = rnd.randint(3, 12)
    fga = fgm + rnd.randint(2, 10)
    ftm = rnd.randint(0, 8)
    fta = ftm + rnd.randint(0, 3)
    tpm = rnd.randint(0, min(4, fgm))
    return [fgm, fga, ftm, fta, tpm, 2 * fgm + tpm + ftm, rnd.randint(2, 12), rnd.randint(0, 9),
            rnd.randint(0, 3), rnd.randint(0, 3), rnd.randint(0, 4)]


def fp(c: list) -> float:
    return round(sum(x * VALUES[k] for x, k in zip(c, ORDER)), 2)


def _cast(p: dict, w: dict) -> list:
    """[{"key", "name", "kind", "m", "nba"}]: the payload's rows with their stand-ins' teams."""
    teams = {e["key"]: e["nba"] for e in CF.stand_ins(p, w)}
    return [{"key": z["key"], "name": z["name"], "kind": z["kind"], "m": z["m"], "nba": teams[z["key"]]}
            for z in p["v2"]["players"]["rows"] if z.get("key")]


def inputs(p: dict) -> dict:
    """Every input glog.build takes, for the payload p (deterministic)."""
    from modules import projection_log as PL
    from modules.hub_v2 import glog as G
    w = W.world(today=DAY)
    rnd = random.Random(5)
    cast = _cast(p, w)
    first = w["wk_dates"][1][0]
    td = {t: {d.isoformat() for d in ds} for t, ds in w["team_dates"].items()}
    opp = CF.opponents(w["team_dates"])
    weeks = {int(k): [d.isoformat() for d in v] for k, v in w["wk_dates"].items()}

    def week_of(iso):
        return next((k for k, ds in weeks.items() if ds[0] <= iso <= ds[-1]), None)
    rostered = [e for e in cast if e["kind"] == "rostered"]
    fa = [e for e in cast if e["kind"] == "fa"]
    one, two, untracked = rostered[0], rostered[1], rostered[-1]
    # the actuals cache: every day; a team game played unless it is one of the misses below
    blob = {"first_day": first.isoformat(), "cats": {"order": list(ORDER), "values": [VALUES[k] for k in ORDER]},
            "roster_names": {}, "extra_names": {}, "players": {}}
    misses, tags, rest, entries = {}, {}, [], []
    for i, e in enumerate(cast):
        if e is untracked:
            continue
        games = sorted(x for x in td[e["nba"]] if x <= THROUGH.isoformat())
        out = set(games[3:7]) if e is one else ({games[-2]} if e is two else set())
        misses[e["name"]] = sorted(out)
        rec = {"name": e["name"], "days": {}, "cat_days": {}, "min_days": {}}
        d = first
        while d <= THROUGH:
            iso = d.isoformat()
            if iso in td[e["nba"]] and iso not in out:
                c = counts(rnd)
                rec["days"][iso] = [fp(c), 1]
                rec["cat_days"][iso] = c
                rec["min_days"][iso] = rnd.randint(18, 40)
            else:
                rec["days"][iso] = [0.0, 0]
                rec["cat_days"][iso] = [0] * 11
                rec["min_days"][iso] = 0
            d += timedelta(days=1)
        pid = str(100 + i)
        blob["players"][pid] = rec
        (blob["roster_names"] if e["kind"] == "rostered" else blob["extra_names"])[e["name"]] = int(pid)
    # a stat correction on rostered #1's first game: the counts score Yahoo's later total, the FP stays cached
    r1 = blob["players"][str(100 + cast.index(one))]
    g0 = next(iso for iso in sorted(r1["days"]) if r1["days"][iso][1] == 1)
    c0 = list(r1["cat_days"][g0])
    c0[6] += 1                                  # one more rebound in the corrected box score
    r1["cat_days"][g0] = c0
    r1["cat_corrections"] = {g0: fp(c0)}
    # rostered #1's four misses: a tag with a note, an injury entry, a rest b2b night, nothing (m1[3])
    m1 = misses[one["name"]]
    tags[m1[0]] = ({one["name"]: "O"}, {one["name"]: "Ankle"})
    entries.append((m1[1], {"player_name": one["name"], "out_weeks": [week_of(m1[1])], "return_date": None}))
    prev = (date.fromisoformat(m1[2]) - timedelta(days=1)).isoformat()
    if prev not in td[one["nba"]]:               # make it a back-to-back's second night in the invented season
        td[one["nba"]].add(prev)
    rest.append({"player": one["name"], "kind": "b2b", "from": m1[2], "to": None})
    from modules.data_loader import PlayerIndex
    tag_ix = {iso: (PlayerIndex(a), PlayerIndex(b)) for iso, (a, b) in tags.items()}
    reasons = G.Reasons(tag_ix, lambda iso: [e for d, e in entries if d == iso], rest, week_of)
    # the projection log: "day" rows from LOG_START, "week" rows for every earlier week; none for the free agent
    plog = []
    for e in cast:
        if e is untracked or e["kind"] == "fa":
            continue
        for wk in range(1, week_of(LOG_START.isoformat()) + 1):
            plog.append({"kind": "week", "week": wk, "player": e["name"], "team": e["nba"],
                         "proj": round(20.0 + wk + len(e["name"]) % 7, 2), "source": f"made-up week {wk}",
                         "fetched_at": "x", "run_id": "x", "at": "x"})
        d = LOG_START
        while d <= THROUGH:
            plog.append({"kind": "day", "date": d.isoformat(), "player": e["name"], "team": e["nba"],
                         "proj": round(25.5 + d.day % 5, 2), "eff": 26.0, "run_id": "r", "mode": "nightly", "at": "x"})
            d += timedelta(days=1)
    started = {}
    for e in rostered:
        if e is untracked:
            continue
        started[e["name"]] = {iso: (int(iso[-2:]) % 4 != 0) for iso in td[e["nba"]] if iso <= THROUGH.isoformat()}
    # past seasons (NBA_GAMELOGS-shaped): #1 two seasons, traded in the second; #2 one season
    gl = {"version": 1, "stats": list(ORDER), "players": {}}
    for e, seasons in ((one, PAST), (two, PAST[1:]), (fa[0], PAST[1:])):
        ss = {}
        for s in seasons:
            y = int(s[:4])
            rows = []
            for j in range(60):
                d = date(y, 10, 22) + timedelta(days=2 * j)
                team = "ZPH" if (s == "2025-26" and e is one and j >= 30) else "ARC"
                o = ("@" if j % 2 else "") + ("BLZ" if j % 3 else "CMT")
                if j % 11 == 5:
                    rows.append([d.isoformat(), team, o, None, None, "Did Not Play"])
                else:
                    c = counts(rnd)
                    rows.append([d.isoformat(), team, o, c, rnd.randint(20, 38), None])
            ss[s] = rows
        gl["players"][f"made{len(gl['players'])}01"] = {"name": e["name"], "yahoo": None, "seasons": ss}
    # season totals for the rank: 30 made-up players with 20+ games, #1 among them; #2 under the minimum
    ns = {"players": {}}
    for k in range(30):
        ns["players"][str(9000 + k)] = {"name": f"Filler Player {k}", "seasons": {
            s: {"gp": 60, "stats": {"FGM": 300 + 10 * k, "FGA": 600, "FTM": 100, "FTA": 130, "3PTM": 50,
                                    "PTS": 2 * (300 + 10 * k) + 150, "REB": 300, "AST": 200, "ST": 50, "BLK": 30,
                                    "TO": 100}} for s in PAST}}
    ns["players"]["8001"] = {"name": one["name"], "seasons": {s: {"gp": 54, "stats": {
        "FGM": 500, "FGA": 900, "FTM": 200, "FTA": 250, "3PTM": 80, "PTS": 1280, "REB": 400, "AST": 300, "ST": 70,
        "BLK": 40, "TO": 120}} for s in PAST}}
    ns["players"]["8002"] = {"name": two["name"], "seasons": {"2025-26": {"gp": 12, "stats": {
        "FGM": 50, "FGA": 100, "FTM": 20, "FTA": 25, "3PTM": 8, "PTS": 128, "REB": 40, "AST": 30, "ST": 7,
        "BLK": 4, "TO": 12}}}}
    # league history: #1 Marcus all of 2025-26; the free agent Marcus's until mid-season, then dropped
    hist = []
    for j in range(40):
        d = (date(2025, 10, 21) + timedelta(days=4 * j)).isoformat()
        hist.append({"season_key": "2025-26", "date": d, "manager": "Marcus", "player_name": one["name"]})
        if j < 15:
            hist.append({"season_key": "2025-26", "date": d, "manager": "Marcus", "player_name": fa[0]["name"]})
    last = {"2025-26": hist[-1]["date"], "2024-25": "2025-04-13"}
    cur = [{"player_name": e["name"], "date": iso, "manager": e["m"]}
           for e in rostered if e is not untracked for iso in sorted(started[e["name"]])]
    return {"cast": cast, "actuals": blob, "team_dates": td, "opp_of": opp, "week_of": week_of,
            "projix": PL.Index(plog), "started": PlayerIndex(started), "reasons": reasons, "gamelogs": gl,
            "nba_seasons": ns, "hist_rows": hist, "cur_rows": cur, "season_last": last, "world": w,
            "one": one, "two": two, "untracked": untracked, "fa": fa[0], "misses": misses, "plog": plog}


def card_log(p: dict, x: dict = None) -> dict:
    from modules.hub_v2 import glog as G
    x = x or inputs(p)
    return G.build(x["cast"], actuals=x["actuals"], through=THROUGH, season="2026-27", team_dates=x["team_dates"],
                   opp_of=x["opp_of"], week_of=x["week_of"], projix=x["projix"], started=x["started"],
                   reasons=x["reasons"], gamelogs=x["gamelogs"], nba_seasons=x["nba_seasons"], values=VALUES,
                   hist_rows=x["hist_rows"], cur_rows=x["cur_rows"], season_last=x["season_last"])


def card_weeks(p: dict, x: dict = None) -> dict:
    from modules.hub_v2 import glog as G
    from modules.data_loader import league_rule
    x = x or inputs(p)
    w = x["world"]
    out = G.weeks_block(w["week"], w["wk_dates"], w["team_dates"], x["opp_of"],
                        league_rule("postseason_format", "stages"), DAY)
    out["error"] = None
    return out


def add_card_log(p: dict) -> dict:
    x = inputs(p)
    p["v2"]["players"]["card_log"] = card_log(p, x)
    p["v2"]["players"]["card_weeks"] = card_weeks(p, x)
    return p
