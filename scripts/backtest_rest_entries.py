"""
backtest_rest_entries.py -- RB3 (Nick 12-08: "Back-test first"): a b2b rest
entry makes his team's back-to-back second nights certain misses. What should
his miss rate be on his OTHER nights? Three readings, scored on real history.
A STUDY HARNESS: it changes no engine file and no price. It reads league data
and writes only under _to_delete/ (real data never leaves scratch).

    python scripts/backtest_rest_entries.py --config CFG --out _to_delete/rb3/real --part history --seasons 2017-18 2018-19
    python scripts/backtest_rest_entries.py --config CFG --out _to_delete/rb3/real --part season
    python scripts/backtest_rest_entries.py --config CFG --out _to_delete/rb3/real --part live
    python scripts/backtest_rest_entries.py --config CFG --out _to_delete/rb3/real --part report

CFG is a copy of config/league_config.json (pin it to HEAD with `git show
HEAD:config/league_config.json`). Every part is resumable: `history` writes one
file per season, `report` reads whatever is there.

Every engine definition is CALLED, never copied: absence.remaining_team_games,
rest_absence, b2b_second_nights (through rest_absence), baseline_rate,
absent_probabilities, durability_miss_rate; rest_patterns.season_counts and
flagged (the detector); scripts/enrich_historical_playerlog.bbref_schedule and
cup_final (cache only: a missing page skips the season, nothing is fetched).

=============================================================================
THE PRE-REGISTRATION (claude/RB3_RESULT_2026-12-09.md; _to_delete/rb3/PREREG.md),
written 2026-12-09 before any outcome was computed
=============================================================================

THE READINGS. At the entry day t, player p on NBA team T (his team on his last
observed game before t), T's regular-season dates S, plain prior rate mr:
  R = remaining_team_games(S, t)      k = T's second nights on/after t
  s = short_share x short_mean_games / mean absence length (0.2814 at config)
  N, net (today)  baseline_rate(mr, R, (k, k))            = (mr R - k) / (R - k), >= 0
  K, keep         baseline_rate(mr, R, (0, 0))            = mr
  M, middle (IA2) baseline_rate(mr, R, (k, min(k, s mr R))) = (mr R - min(k, s mr R)) / (R - k)
Per-game P(miss) on a non-b2b game: absent_probabilities(rate, n, healthy=True)
over ALL of T's games from t in order, read at the non-b2b positions (the
live rule healthy_at_anchor; sensitivity: stationary, p = rate).

THE SAMPLE. History (primary): 2017-18, 2018-19, 2021-22..2025-26 regular
seasons from HISTORICAL_PLAYERLOG (rostered nights only; a miss = 0.0 fantasy
points), schedules from the bbref cache (2025-26: data/nba_schedule_2025-26.json),
Cup final out, each team's first 82 games. This season beside it:
player_actuals against the refetched 2026-27 schedule, and the three real
entries (Embiid and VanVleet from 11-30, Haliburton from 12-04).
The detector: config absence_rest_entry.flag through rest_patterns (2 of the
last 4 second nights after a played first night), on his games on T before t;
t = the first day the flag holds, T has played >= 15 games before t, and he
played at least one of T's last two games before t (both observed). One entry
per player-season. Strict sensitivity: 3 of 4.
Scored: T's games from t while he is observed and on T; his horizon ends at
the first team game he isn't observed for, or one on another team.
Horizons: before t + 14 days, before t + 42 days, the rest of the season.

THE PRIORS. History primary: (m + 41 L) / (g + 41), m and g his misses and team
games over the two seasons on file before the scored one, L the pooled league
rate over every season on file except the scored one and 2019-20/2020-21.
Secondary: L. This season: the real prior (Yahoo pre-season GP).

THE METRIC. Non-b2b games: mean log loss (p clipped to [0.001, 0.999]) and
Brier, pooled over games; 95% percentile bootstrap by player, 4,000 resamples,
seed 20261209, paired. Also: calibration bins, the double count (predicted vs
actual total misses), and how often he actually sat the second nights after t.

THE RULE. On history, primary prior, healthy start: a challenger (K or M)
beats N if its log loss is lower at every horizon AND the paired interval of
LL(N) - LL(X) excludes 0 at every horizon. Neither: N stays (a tie keeps N).
One: it wins. Both: the one that beats the other by the same test; if they
don't separate, K (a config value; M needs code).
"""
from __future__ import annotations

import argparse
import importlib.util
import json
import math
import sys
from collections import defaultdict
from datetime import date, datetime, timedelta
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from modules import absence, rest_patterns  # noqa: E402

READINGS = ("N", "K", "M")
HORIZONS = (("H14", 14), ("H42", 42), ("ROS", None))
CLIP = 1e-3
SHRINK_GAMES = 41
MIN_TEAM_GAMES = 15
SEED = 20261209
BOOT = 4000
BIN_EDGES = (0.0, 0.05, 0.10, 0.15, 0.20, 0.30, 1.0 + 1e-9)
HIST_SEASONS = ("2017-18", "2018-19", "2021-22", "2022-23", "2023-24", "2024-25", "2025-26")
SHORT_SEASONS = ("2019-20", "2020-21")
LIVE_ANCHOR = date(2026, 12, 14)
D = date.fromisoformat


# =============================================================================
# THE READINGS (pure; the engine's own functions)
# =============================================================================

def short_absence_share(params) -> float:
    """The short-absence share of the projection's misses at the configured
    shape: short_share x short_mean / mean absence length (IA2's ~28%)."""
    return params.short_share * params.short_mean / params.mean_length


def readings_from_counts(mr: float, R: int, k: int, params) -> dict:
    """{N, K, M: rate on the non-b2b nights} from the plain rate, the remaining
    team games and the remaining second nights."""
    s = short_absence_share(params)
    return {"N": absence.baseline_rate(mr, R, (k, float(k))),
            "K": absence.baseline_rate(mr, R, (0, 0.0)),
            "M": absence.baseline_rate(mr, R, (k, min(float(k), s * mr * R)))}


def readings(mr: float, team_dates, t: date, params) -> dict:
    """readings_from_counts at entry day t, with R and k counted by the engine
    (remaining_team_games; rest_absence's b2b count, the N reading's own
    netted pair). Adds R and k to the result."""
    R = absence.remaining_team_games(team_dates, t, params)
    netted = absence.rest_absence({"kind": "b2b"}, team_dates, t, R)
    out = readings_from_counts(mr, R, int(netted[0]), params)
    out.update(R=R, k=int(netted[0]))
    return out


def game_probs(rate: float, team_dates, t: date, params, healthy: bool) -> dict:
    """{team game on/after t: P(miss) by the chain}, b2b nights holding their
    places (the engine's chain runs over every team game)."""
    games = sorted(d for d in set(team_dates) if d >= t)
    p = absence.absent_probabilities(rate, len(games), params, healthy)
    return dict(zip(games, (float(x) for x in p)))


# =============================================================================
# THE DETECTOR (rest_patterns, on games before t only)
# =============================================================================

def entry_day(days: dict, team_dates, flag_cfg: dict, min_team_games: int = MIN_TEAM_GAMES,
              last_day: date = None):
    """The day his entry would have been written, or None.

    days: {YYYY-MM-DD: [points, played 0/1]} of his OBSERVED games on this team
    (rest_patterns' shape). t = the day after a team game, the first one such
    that the team has played >= min_team_games before t, he played at least
    one of the team's last two games before t (both observed), and
    rest_patterns.flagged holds on season_counts through t - 1. Only days
    before t are read (sliced here, and season_counts reads through t - 1)."""
    team = sorted(set(team_dates))
    for i in range(min_team_games - 1, len(team)):
        t = team[i] + timedelta(days=1)
        if last_day is not None and t > last_day + timedelta(days=1):
            return None
        last_two = [team[i - 1].isoformat(), team[i].isoformat()] if i >= 1 else [team[i].isoformat()]
        if not all(x in days for x in last_two) or not any(int(days[x][1]) >= 1 for x in last_two):
            continue
        past = {iso: v for iso, v in days.items() if D(iso) < t}
        c = rest_patterns.season_counts(past, team, t - timedelta(days=1))
        if rest_patterns.flagged(c, flag_cfg):
            return t
    return None


def scored_games(days: dict, team_dates, t: date, skip=(), last_day: date = None) -> list:
    """[(date, days after t, b2b second night?, missed 0/1)] for the team's
    games from t while he is observed: a game in `skip` (bad row) is passed
    over, the first unobserved one (or one past last_day) ends the horizon."""
    b2b = absence.b2b_second_nights(team_dates)
    skip = set(skip)
    out = []
    for d in sorted(x for x in set(team_dates) if x >= t):
        if last_day is not None and d > last_day:
            break
        iso = d.isoformat()
        if d in skip:
            continue
        if iso not in days:
            break
        out.append((d, (d - t).days, d in b2b, 0 if int(days[iso][1]) >= 1 else 1))
    return out


def build_entry(label: str, player: str, pkey: str, team: str, team_dates, t: date, days: dict,
                priors: dict, params, skip=(), last_day: date = None) -> dict:
    """One entry: its readings under each prior, and every scored game's
    P(miss) under each (prior, start, reading)."""
    games = scored_games(days, team_dates, t, skip, last_day)
    probs, rates = {}, {}
    for prior_name, mr in priors.items():
        r = readings(mr, team_dates, t, params)
        rates[prior_name] = {"mr": mr, "R": r["R"], "k": r["k"], **{x: r[x] for x in READINGS}}
        for start, healthy in (("healthy", True), ("stationary", False)):
            for x in READINGS:
                gp = game_probs(r[x], team_dates, t, params, healthy)
                probs[f"{prior_name}|{start}|{x}"] = [round(gp[g[0]], 6) for g in games]
    return {"season": label, "player": player, "pkey": pkey, "team": team, "t": t.isoformat(),
            "rates": rates, "games": [[g[0].isoformat(), g[1], int(g[2]), g[3]] for g in games],
            "probs": probs}


# =============================================================================
# THE METRIC (pure)
# =============================================================================

def logloss(p, y) -> np.ndarray:
    p = np.clip(np.asarray(p, float), CLIP, 1.0 - CLIP)
    y = np.asarray(y, float)
    return -(y * np.log(p) + (1.0 - y) * np.log(1.0 - p))


def brier(p, y) -> np.ndarray:
    return (np.asarray(p, float) - np.asarray(y, float)) ** 2


def in_horizon(offset: int, horizon) -> bool:
    return horizon is None or offset < horizon


def _boot_idx(n_players: int, B: int, seed: int) -> np.ndarray:
    return np.random.default_rng(seed).integers(0, n_players, size=(B, n_players))


def _ci(x: np.ndarray) -> list:
    return [float(np.percentile(x, 2.5)), float(np.percentile(x, 97.5))]


def table(entries: list, variant: str, horizon, B: int = BOOT, seed: int = SEED) -> dict:
    """Non-b2b games in the horizon, one variant ("prior|start"): per reading
    the mean log loss and Brier with bootstrap intervals (by player), the
    paired differences, the mean predicted P and the realized miss rate."""
    per = defaultdict(lambda: np.zeros(3 + 3 + 3 + 2))   # ll NKM, br NKM, p NKM, misses, games
    for e in entries:
        idx = [j for j, g in enumerate(e["games"]) if not g[2] and in_horizon(g[1], horizon)]
        if not idx:
            continue
        y = np.array([e["games"][j][3] for j in idx], float)
        row = per[e["pkey"]]
        for i, x in enumerate(READINGS):
            p = np.array([e["probs"][f"{variant}|{x}"][j] for j in idx], float)
            row[i] += logloss(p, y).sum()
            row[3 + i] += brier(p, y).sum()
            row[6 + i] += p.sum()
        row[9] += y.sum()
        row[10] += len(idx)
    if not per:
        return {"games": 0, "players": 0}
    M = np.array(list(per.values()))
    n = M[:, 10].sum()
    pt = M.sum(0) / n
    bi = _boot_idx(len(M), B, seed)
    S = M[bi].sum(1)                                     # [B, 11]
    bs = S / S[:, 10:11]
    out = {"games": int(n), "players": len(M), "misses": int(M[:, 9].sum()), "actual": float(pt[9]),
           "ll": {}, "brier": {}, "pred": {}, "diff_ll": {}, "diff_brier": {}}
    for i, x in enumerate(READINGS):
        out["ll"][x] = [float(pt[i])] + _ci(bs[:, i])
        out["brier"][x] = [float(pt[3 + i])] + _ci(bs[:, 3 + i])
        out["pred"][x] = float(pt[6 + i])
    for a, b in (("N", "K"), ("N", "M"), ("K", "M")):
        ia, ib = READINGS.index(a), READINGS.index(b)
        out["diff_ll"][f"{a}-{b}"] = [float(pt[ia] - pt[ib])] + _ci(bs[:, ia] - bs[:, ib])
        out["diff_brier"][f"{a}-{b}"] = [float(pt[3 + ia] - pt[3 + ib])] + _ci(bs[:, 3 + ia] - bs[:, 3 + ib])
    return out


def calibration(entries: list, variant: str, horizon=None) -> dict:
    """{reading: [[bin lo, hi, games, mean predicted, realized]]} on non-b2b games."""
    out = {}
    for x in READINGS:
        ps, ys = [], []
        for e in entries:
            for j, g in enumerate(e["games"]):
                if not g[2] and in_horizon(g[1], horizon):
                    ps.append(e["probs"][f"{variant}|{x}"][j])
                    ys.append(g[3])
        ps, ys = np.array(ps, float), np.array(ys, float)
        rows = []
        for lo, hi in zip(BIN_EDGES[:-1], BIN_EDGES[1:]):
            m = (ps >= lo) & (ps < hi)
            rows.append([lo, min(hi, 1.0), int(m.sum()),
                         float(ps[m].mean()) if m.any() else None,
                         float(ys[m].mean()) if m.any() else None])
        out[x] = rows
    return out


def double_count(entries: list, variant: str, B: int = BOOT, seed: int = SEED) -> dict:
    """Per player-season over his scored ROS games: predicted total misses (1
    per b2b second night + P on the others) vs actual, per reading; the
    projection's own count (mr x games); and the entry's b2b nights sat."""
    prior = variant.split("|")[0]
    per = defaultdict(lambda: np.zeros(3 + 1 + 1 + 1 + 2))  # pred NKM, proj, actual, entries, b2b n, b2b sat
    for e in entries:
        if not e["games"]:
            continue
        y = np.array([g[3] for g in e["games"]], float)
        b2b = np.array([g[2] for g in e["games"]], bool)
        row = per[e["pkey"]]
        for i, x in enumerate(READINGS):
            p = np.array(e["probs"][f"{variant}|{x}"], float)
            row[i] += np.where(b2b, 1.0, p).sum()
        row[3] += e["rates"][prior]["mr"] * len(y)
        row[4] += y.sum()
        row[5] += 1
        row[6] += b2b.sum()
        row[7] += y[b2b].sum()
    if not per:
        return {"entries": 0}
    M = np.array(list(per.values()))
    tot = M.sum(0)
    bs = M[_boot_idx(len(M), B, seed)].sum(1)
    out = {"entries": int(tot[5]), "players": len(M), "actual_per_entry": float(tot[4] / tot[5]),
           "projection_per_entry": float(tot[3] / tot[5]), "pred_per_entry": {}, "bias_per_entry": {},
           "b2b_nights": int(tot[6]), "b2b_sat": int(tot[7]),
           "b2b_sat_rate": float(tot[7] / tot[6]) if tot[6] else None}
    for i, x in enumerate(READINGS):
        out["pred_per_entry"][x] = float(tot[i] / tot[5])
        out["bias_per_entry"][x] = [float((tot[i] - tot[4]) / tot[5])] + _ci((bs[:, i] - bs[:, 4]) / bs[:, 5])
    out["bias_per_entry"]["projection"] = [float((tot[3] - tot[4]) / tot[5])] + _ci((bs[:, 3] - bs[:, 4]) / bs[:, 5])
    return out


def verdict(rows: dict) -> dict:
    """THE RULE (pre-registered) on {horizon name: table()} rows."""
    def beats(a, b):                                   # a beats b?
        for h, _ in HORIZONS:
            r = rows[h]
            key = f"{a}-{b}" if f"{a}-{b}" in r["diff_ll"] else f"{b}-{a}"
            d, lo, hi = r["diff_ll"][key]
            if key == f"{a}-{b}":                      # a - b: a better when negative
                d, lo, hi = -d, -hi, -lo
            if not (d > 0 and lo > 0):                 # LL(b) - LL(a) > 0, interval excludes 0
                return False
        return True
    k, m = beats("K", "N"), beats("M", "N")
    if k and m:
        win = "M" if beats("M", "K") else "K"
        why = ("both beat N; M beats K" if win == "M" else
               "both beat N; K beats M" if beats("K", "M") else "both beat N, not separated: K (the rule)")
    elif k:
        win, why = "K", "K beats N; M does not"
    elif m:
        win, why = "M", "M beats N; K does not"
    else:
        win, why = "N", ("N beats both" if beats("N", "K") and beats("N", "M") else "no challenger beats N: N stays")
    return {"winner": win, "why": why, "K_beats_N": k, "M_beats_N": m,
            "N_beats_K": beats("N", "K"), "N_beats_M": beats("N", "M"),
            "K_beats_M": beats("K", "M"), "M_beats_K": beats("M", "K")}


# =============================================================================
# THE DATA (read only)
# =============================================================================

def _no_fetch(url):
    raise RuntimeError(f"no network in the back-test: {url} is not in data/.cache")


def _enrich_module():
    spec = importlib.util.spec_from_file_location("rb3_enrich", ROOT / "scripts" / "enrich_historical_playerlog.py")
    mod = importlib.util.module_from_spec(spec)
    sys.path.insert(0, str(ROOT / "scripts"))
    spec.loader.exec_module(mod)
    return mod


def regular_season(team_games: dict, n: int = 82) -> dict:
    """{team: its first n game dates}; fewer than n RAISES."""
    out = {}
    for tm, ds in team_games.items():
        ds = sorted(set(ds))
        if len(ds) < n:
            raise ValueError(f"{tm}: {len(ds)} games, fewer than {n}")
        out[tm] = ds[:n]
    return out


def history_schedule(season: str) -> dict:
    """{team: 82 regular-season dates} (Cup final out); RAISES if a page is missing."""
    if season == "2025-26":
        nba = json.loads((ROOT / "data" / "nba_schedule_2025-26.json").read_text(encoding="utf-8"))
        final = [g for g in nba["games"] if str(g["date"])[:10] == "2025-12-16"
                 and {g.get("home"), g.get("away")} == {"NYK", "SAS"}]
        if len(final) != 1:
            raise ValueError("expected exactly one 2025-26 Cup final (NYK v SAS, 12-16)")
        tg = defaultdict(set)
        for g in nba["games"]:
            if g is final[0] or not g.get("home") or not g.get("away"):
                continue
            d = D(str(g["date"])[:10])
            tg[g["home"].upper()].add(d)
            tg[g["away"].upper()].add(d)
        return regular_season({t: v for t, v in tg.items() if len(v) >= 82})
    sched, _final = _enrich_module().bbref_schedule(season, fetch=_no_fetch)
    tg = defaultdict(set)
    for d, teams in sched.items():
        for tm in teams:
            tg[tm.upper()].add(D(d))
    return regular_season(tg)


def load_log() -> dict:
    rows = json.loads((ROOT / "data" / "historical" / "HISTORICAL_PLAYERLOG.json").read_text(encoding="utf-8"))
    by = defaultdict(list)
    for r in rows:
        by[r["season_key"]].append(r)
    return by


def _pkey(r) -> str:
    return str(r.get("player_id") or r["player_name"])


def league_rate(by_season: dict, scored: str) -> float:
    m = g = 0
    for s, rr in by_season.items():
        if s == scored or s in SHORT_SEASONS:
            continue
        for r in rr:
            if r["had_game"]:
                g += 1
                m += r["fantasy_points"] == 0.0
    return m / g


def own_prior(by_season: dict, scored: str, L: float, shrink: int = SHRINK_GAMES) -> dict:
    """{player key: (m + shrink L) / (g + shrink)} over the two seasons on file before `scored`."""
    keys = sorted(by_season)
    prev = keys[max(0, keys.index(scored) - 2):keys.index(scored)]
    mg = defaultdict(lambda: [0, 0])
    for s in prev:
        for r in by_season[s]:
            if r["had_game"]:
                x = mg[_pkey(r)]
                x[0] += r["fantasy_points"] == 0.0
                x[1] += 1
    return {k: (m + shrink * L) / (g + shrink) for k, (m, g) in mg.items()}


def prev_pattern(by_season: dict, scored: str, pk: str):
    """POST-HOC (added after scoring; read before t only): [sat, after a played
    first night] over his previous season on file (rest_patterns.history_counts,
    the flag body's own count), or None."""
    keys = sorted(by_season)
    i = keys.index(scored)
    if i == 0:
        return None
    rows = [r for r in by_season[keys[i - 1]] if _pkey(r) == pk]
    if not rows:
        return None
    c = rest_patterns.history_counts(rows, rows[0]["player_name"]).get(keys[i - 1])
    return None if c is None else [c.sat, c.after_played]


def held_last_season(e: dict) -> bool:
    """POST-HOC subgroup: the pattern held last season (>= 3 second nights after
    a played first night, half or more sat). Pre-entry information only."""
    p = e.get("prev")
    return bool(p) and p[1] >= 3 and p[0] >= 0.5 * p[1]


def kept_resting(e: dict) -> bool:
    """POST-HOC, OUTCOME-CONDITIONED (descriptive only): after t he sat half or
    more of the second nights whose first night he played (>= 2 such nights)."""
    by = {g[0]: g for g in e["games"]}
    n = s = 0
    for g in e["games"]:
        if g[2]:
            first = by.get((D(g[0]) - timedelta(days=1)).isoformat())
            if first is not None and first[3] == 0:
                n += 1
                s += g[3]
    return n >= 2 and s >= 0.5 * n


def history_entries(season: str, by_season: dict, flag_cfg: dict, params) -> tuple:
    """(entries, info) for one past season."""
    sched = history_schedule(season)
    L = league_rate(by_season, season)
    own = own_prior(by_season, season, L)
    rows = by_season[season]
    unknown_teams = sorted({str(r["nba_team"]).upper() for r in rows if r.get("nba_team")} - set(sched))
    by_player = defaultdict(list)
    for r in rows:
        by_player[_pkey(r)].append(r)
    entries, mism, own_hits = [], 0, 0
    for pk, rr in by_player.items():
        best = None
        for team in sorted({str(r["nba_team"]).upper() for r in rr if r.get("nba_team")}):
            if team not in sched:
                continue
            tset = set(sched[team])
            days, skip = {}, set()
            for r in rr:
                if str(r.get("nba_team")).upper() != team:
                    continue
                d = D(r["date"][:10])
                if d not in tset:
                    continue
                if not r["had_game"]:
                    skip.add(d)
                    continue
                days[d.isoformat()] = [r["fantasy_points"], 0 if r["fantasy_points"] == 0.0 else 1]
            mism += len(skip)
            t = entry_day(days, sched[team], flag_cfg)
            if t is not None and (best is None or t < best[1]):
                best = (team, t, days, skip)
        if best is None:
            continue
        team, t, days, skip = best
        priors = {"own": own.get(pk, L), "league": L}
        own_hits += pk in own
        e = build_entry(season, rr[0]["player_name"], pk, team, sched[team], t, days, priors, params, skip)
        e["prev"] = prev_pattern(by_season, season, pk)
        entries.append(e)
    info = {"season": season, "league_rate": L, "players": len(by_player), "entries": len(entries),
            "own_prior_found": own_hits, "had_game_false_on_a_team_game": mism,
            "log_teams_not_in_schedule": unknown_teams,
            "teams": len(sched)}
    return entries, info


def season_schedule_2627() -> dict:
    nba = json.loads((ROOT / "data" / "nba_schedule_2026-27.refetched.json").read_text(encoding="utf-8"))
    tg = defaultdict(set)
    for g in nba["games"]:
        if not g.get("home") or not g.get("away"):
            continue
        d = D(str(g["date"])[:10])
        tg[g["home"].upper()].add(d)
        tg[g["away"].upper()].add(d)
    return {t: sorted(v) for t, v in tg.items()}


def season_entries(cfg: dict, flag_cfg: dict, params) -> tuple:
    """(proxy entries, real entries, info) for 2026-27 to date."""
    from modules.data_loader import PlayerIndex, load_durability_prior
    sched = season_schedule_2627()
    act = json.loads((ROOT / "data" / "player_actuals.json").read_text(encoding="utf-8"))
    last = datetime.fromisoformat(act["updated_at"]).date() - timedelta(days=1)
    prior = load_durability_prior(ROOT, cfg)
    fell = []

    def mr_of(name):
        gp, fb = prior.gp_for(name)
        if fb:
            fell.append(name)
        return absence.durability_miss_rate(gp, params)

    def clip(days):
        return {k: v for k, v in days.items() if D(k) <= last}

    proxy, unteamed = [], 0
    for rec in act["players"].values():
        days = clip(rec["days"])
        played = {D(d) for d, v in days.items() if int(v[1]) >= 1}
        cands = [tm for tm, ds in sched.items() if played and played <= set(ds)]
        if len(cands) != 1:
            unteamed += 1
            continue
        team = cands[0]
        t = entry_day(days, sched[team], flag_cfg, last_day=last)
        if t is None:
            continue
        proxy.append(build_entry("2026-27", rec["name"], rec["name"], team, sched[team], t, days,
                                 {"real": mr_of(rec["name"])}, params, last_day=last))
    over = json.loads((ROOT / "config" / "INJURY_OVERRIDES.json").read_text(encoding="utf-8"))
    idx = PlayerIndex({rec["name"]: rec for rec in act["players"].values()})
    real = []
    for e in over.get("rest") or []:
        rec = idx.get(e["player_name"])
        if rec is None or e.get("kind") != "b2b":
            continue
        t = D(str(e["set_at"])[:10])
        team = str(e["nba_team"]).upper()
        real.append(build_entry("2026-27 real", e["player_name"], e["player_name"], team, sched[team], t,
                                clip(rec["days"]), {"real": mr_of(e["player_name"])}, params, last_day=last))
    info = {"through": last.isoformat(), "players": len(act["players"]), "unteamed": unteamed,
            "proxy_entries": len(proxy), "real_entries": len(real), "prior_fallbacks": len(set(fell))}
    return proxy, real, info


def live_players(cfg: dict, params, anchor: date = LIVE_ANCHOR) -> list:
    """Today's rest entries under N, K and M (stationary rate x games, as RB2's
    table): b2b nights and expected other-night misses through weeks 15 and 23."""
    from modules.data_loader import load_durability_prior
    sched = season_schedule_2627()
    weeks = json.loads((ROOT / "config" / "SCHEDULE.json").read_text(encoding="utf-8"))["weeks"]
    end = {int(w["week"]): D(w["end_date"][:10]) for w in weeks}
    prior = load_durability_prior(ROOT, cfg)
    over = json.loads((ROOT / "config" / "INJURY_OVERRIDES.json").read_text(encoding="utf-8"))
    fppg = _fppg()
    out = []
    for e in over.get("rest") or []:
        team = str(e["nba_team"]).upper()
        S = sched[team]
        gp, fb = prior.gp_for(e["player_name"])
        mr = absence.durability_miss_rate(gp, params)
        r = readings(mr, S, anchor, params)
        b2b = absence.b2b_second_nights(S)
        row = {"player": e["player_name"], "team": team, "kind": e["kind"], "set_at": e["set_at"][:10],
               "prior_gp": gp, "prior_fallback": fb, "plain": mr, "R": r["R"], "k": r["k"],
               "rates": {x: r[x] for x in READINGS}, "fppg": fppg.get(e["player_name"])}
        for wk in (15, 23):
            g = [d for d in S if anchor <= d <= end[wk]]
            nb = [d for d in g if d not in b2b]
            row[f"wk{wk}"] = {"games": len(g), "b2b": len(g) - len(nb), "other": len(nb),
                              **{x: r[x] * len(nb) for x in READINGS}}
        out.append(row)
    return out


def _fppg() -> dict:
    """{name: projected FPPG} from data/PLAYERLIST.xlsx, through PlayerIndex; {} if unreadable."""
    try:
        import pandas as pd
        from modules.data_loader import PlayerIndex
        df = pd.read_excel(ROOT / "data" / "PLAYERLIST.xlsx")
        col = next(c for c in df.columns if str(c).lower() in ("projectedfppg", "player_proj_fppg", "proj_fppg"))
        return PlayerIndex({str(r["player_name"]): float(r[col]) for r in df.to_dict("records")})
    except Exception:
        return {}


# =============================================================================
# THE CLI
# =============================================================================

def _scratch(out: Path) -> Path:
    out = out.resolve()
    if "_to_delete" not in out.parts:
        raise SystemExit(f"--out must be under _to_delete/ (real league data stays in scratch): {out}")
    out.mkdir(parents=True, exist_ok=True)
    return out


def _dump(path: Path, obj):
    path.write_text(json.dumps(obj, indent=1, default=str), encoding="utf-8", newline="\n")


def report(out: Path, B: int = BOOT) -> dict:
    hist, strict, info = [], [], []
    for s in HIST_SEASONS:
        f = out / f"entries_{s}.json"
        if f.is_file():
            blob = json.loads(f.read_text(encoding="utf-8"))
            hist += blob["entries"]
            strict += blob.get("strict") or []
            info.append(blob["info"])
    res = {"seasons": info, "tables": {}}

    def block(name, entries, variants):
        res["tables"][name] = {}
        for v in variants:
            rows = {h: table(entries, v, hz, B) for h, hz in HORIZONS}
            blk = {"rows": rows, "calibration": calibration(entries, v),
                   "double_count": double_count(entries, v, B)}
            if all(rows[h].get("games") for h, _ in HORIZONS):
                blk["verdict"] = verdict(rows)
            res["tables"][name][v] = blk

    hv = ["own|healthy", "own|stationary", "league|healthy", "league|stationary"]
    if hist:
        block("history", hist, hv)
        if strict:
            block("history strict (3 of 4)", strict, ["own|healthy"])
        held = [e for e in hist if held_last_season(e)]
        if held:
            block("POST-HOC history, pattern held last season", held, ["own|healthy", "league|healthy"])
        kept = [e for e in hist if kept_resting(e)]
        if kept:
            block("POST-HOC OUTCOME-CONDITIONED history, kept resting after t", kept, ["own|healthy"])
        for s in HIST_SEASONS:
            sub = [e for e in hist if e["season"] == s]
            if sub:
                res["tables"].setdefault("by season", {})[s] = {h: table(sub, "own|healthy", hz, B)
                                                               for h, hz in HORIZONS}
    f = out / "entries_2026-27.json"
    if f.is_file():
        blob = json.loads(f.read_text(encoding="utf-8"))
        res["season_info"] = blob["info"]
        block("2026-27 proxy", blob["proxy"], ["real|healthy", "real|stationary"])
        block("2026-27 real entries", blob["real"], ["real|healthy"])
    f = out / "live.json"
    if f.is_file():
        res["live"] = json.loads(f.read_text(encoding="utf-8"))
    res["primary"] = res["tables"].get("history", {}).get("own|healthy", {}).get("verdict")
    _dump(out / "tables.json", res)
    return res


def main(argv=None):
    ap = argparse.ArgumentParser(description="RB3: rest entries, net vs keep vs middle, back-tested.")
    ap.add_argument("--config", required=True, help="a copy of config/league_config.json (pin to HEAD)")
    ap.add_argument("--out", required=True, help="a scratch folder under _to_delete/")
    ap.add_argument("--part", required=True, choices=("history", "season", "live", "report"))
    ap.add_argument("--seasons", nargs="*", default=list(HIST_SEASONS))
    ap.add_argument("--boot", type=int, default=BOOT)
    a = ap.parse_args(argv)
    cfg = json.loads(Path(a.config).read_text(encoding="utf-8"))
    params = absence.baseline_params(cfg)
    flag_cfg = absence.rest_config(cfg)["flag"]
    out = _scratch(Path(a.out))
    if a.part == "history":
        by = load_log()
        strict_cfg = {"last_second_nights": int(flag_cfg["last_second_nights"]), "sat_at_least": 3}
        for s in a.seasons:
            if s not in HIST_SEASONS:
                raise SystemExit(f"{s} is not a scored season ({HIST_SEASONS})")
            try:
                entries, info = history_entries(s, by, flag_cfg, params)
                strict, _ = history_entries(s, by, strict_cfg, params)
            except RuntimeError as e:
                print(f"{s}: SKIPPED ({e})")
                continue
            info["strict_entries"] = len(strict)
            _dump(out / f"entries_{s}.json", {"info": info, "entries": entries, "strict": strict})
            print(f"{s}: {info['entries']} entries ({info['strict_entries']} strict); L {info['league_rate']:.4f}")
    elif a.part == "season":
        proxy, real, info = season_entries(cfg, flag_cfg, params)
        _dump(out / "entries_2026-27.json", {"info": info, "proxy": proxy, "real": real})
        print(json.dumps(info))
    elif a.part == "live":
        rows = live_players(cfg, params)
        _dump(out / "live.json", rows)
        print(json.dumps(rows, indent=1, default=str))
    else:
        res = report(out, a.boot)
        print(json.dumps(res.get("primary"), indent=1))


if __name__ == "__main__":
    main()
