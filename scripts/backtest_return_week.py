"""
backtest_return_week.py -- RB4 (RB1's two untested findings): how should the
engine price a returning player (a) on the rest of his return week, after the
return date, and (b) in the first games after his entry's weeks are over?
A STUDY HARNESS: it changes no engine file and no price. It reads league data
and writes only under _to_delete/ (real data never leaves scratch).

    python scripts/backtest_return_week.py --config CFG --out _to_delete/rb4/real --part history --seasons 2017-18 2018-19
    python scripts/backtest_return_week.py --config CFG --out _to_delete/rb4/real --part season
    python scripts/backtest_return_week.py --config CFG --out _to_delete/rb4/real --part live
    python scripts/backtest_return_week.py --config CFG --out _to_delete/rb4/real --part report

CFG is a copy of config/league_config.json (pin it to HEAD with `git show
HEAD:config/league_config.json`). `history` writes one file per season and is
resumable; `report` reads whatever is there.

Every engine definition is CALLED, never copied: absence.baseline_params,
absent_probabilities (the healthy-start ramp), durability_miss_rate,
parse_return_date, override_governs; and RB3's harness for the data and the
metric (scripts/backtest_rest_entries.py: history_schedule, load_log,
league_rate, own_prior, season_schedule_2627, logloss, brier, BIN_EDGES).

=============================================================================
THE PRE-REGISTRATION (claude/RB4_RESULT_2026-12-09.md; _to_delete/rb4/PREREG.md),
written 2026-12-09 before any outcome was computed
=============================================================================

RETURNS (RB1's detection). On his NBA team T's regular-season schedule (the
real 82 games: bbref cache, 2025-26 from its schedule file, Cup final out), a
game is OBSERVED when he has a log row that day on T with had_game; a miss is
an observed game with 0.0 fantasy points. A RETURN = an observed played game
right after a run of >= 4 consecutive observed misses; a run whose next team
game is unobserved is cut (a roster move). Ra = the fantasy week of the return.
His horizon runs over T's next games while observed. Seasons: 2017-18,
2018-19, 2021-22..2024-25 ("2017-25") and 2025-26. 2026-27: the same rule on
player_actuals (real prior), and the real entries (RB1's detection from
output/override_history.jsonl), descriptive.

PRIORS (mr). Primary: his own, RB3's: (misses + 41 L) / (games + 41) over the
two seasons on file before the scored one, L the pooled league rate over every
other season (2019-20, 2020-21 out); L if nothing on file. Secondary: L for
everyone (RB1's). 2026-27: the real prior (Yahoo pre-season GP).

(a) THE RETURN WEEK: T's games in week Ra after the return game.
  P (today)  p = 0: certain plays (the entry governs the week)
  B          p = mr: the baseline runs (stationary, an entry player's chain)
  H          p = absent_probabilities(mr, n, healthy=True)[i-1] on the i-th
             team game after the return game (the healthy-start ramp)
(b) AFTER THE ENTRY'S WEEKS: T's games in weeks Ra+1 .. Ra+h, h = 1, 2, 4.
  C (today, RB2)  p = mr (stationary)
  K               p = min(1, f mr) on team games 1..N after the return game, mr
                  after. N = 15 (fixed, not tuned). f, leave-one-season-out:
                  for scored season s, f = sum(missed) / sum(mr) over every
                  return's bump-window games (after the entry's weeks, 1..N
                  after the return, observed) in the OTHER history seasons,
                  the same prior. 2026-27: f over all seven seasons (own prior).

THE METRIC. Log loss (p clipped to [0.001, 0.999]) and Brier pooled over
games; mean predicted vs actual; calibration bins (RB3's edges); 95% percentile
bootstrap by player (player_id across seasons), 4,000 resamples, seed
20261209, paired.

THE RULE (the pooled seven seasons, own prior).
(a) X in {B, H} beats P if LL(X) < LL(P) and the paired interval of
    LL(P) - LL(X) excludes 0. Neither: P stays. One: it wins. Both: the one
    that beats the other by the same test; not separated: B (the smaller code
    change; the builder's tie-break, set before scoring; Nick to overrule).
(b) K beats C if LL(K) < LL(C) at every horizon with the paired interval of
    LL(C) - LL(K) excluding 0 at every horizon. Otherwise C stays.
Noted before scoring: under P a missed game scores -ln 0.001 = 6.91 by the
clip, so (a)'s log-loss verdict against P is near-mechanical once misses
exist; Brier (no clip) is reported beside it.

SENSITIVITIES (reported, not in the rule): the league prior; 2017-25 and
2025-26 separately; runs >= 8 (f re-estimated on that subset); (b) at N = 8 and
N = 30; f by season; 2026-27.
"""
from __future__ import annotations

import argparse
import importlib.util
import json
import sys
from collections import defaultdict
from datetime import date, datetime, timedelta
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from modules import absence  # noqa: E402


def _rb3():
    spec = importlib.util.spec_from_file_location("rb4_rb3", ROOT / "scripts" / "backtest_rest_entries.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


rb3 = _rb3()

MIN_RUN = 4
BUMP_N = 15
SENS_N = (8, 30)
MAX_K = 4                                  # weeks after the return week (RB1's horizons)
HORIZONS_B = (1, 2, 4)
READ_A = ("P", "B", "H")
READ_B = ("C", "K")
SEED = 20261209
BOOT = 4000
HIST_SEASONS = rb3.HIST_SEASONS            # 2017-18, 2018-19, 2021-22 .. 2025-26
OLD = HIST_SEASONS[:-1]                    # "2017-25"
D = date.fromisoformat


# =============================================================================
# THE READINGS (pure; the engine's own functions)
# =============================================================================

def return_week_probs(mr: float, n_after: int, params) -> dict:
    """(a) {P, B, H: P(miss)} on the n team games after the return game."""
    return {"P": np.zeros(n_after),
            "B": np.full(n_after, float(mr)),
            "H": np.asarray(absence.absent_probabilities(mr, n_after, params, True), float)}


def after_probs(mr: float, js, f: float, N: int = BUMP_N) -> dict:
    """(b) {C, K: P(miss)} on games j team games after the return game."""
    js = np.asarray(js, int)
    c = np.full(len(js), float(mr))
    k = np.where((js >= 1) & (js <= N), min(1.0, float(f) * float(mr)), float(mr))
    return {"C": c, "K": k}


def bump_factor(episodes: list, prior: str, N: int = BUMP_N) -> float:
    """sum(missed) / sum(mr) over the bump-window games (weeks after the return
    week, 1..N team games after the return game) of these returns."""
    y = m = 0.0
    for e in episodes:
        mr = e["mr"][prior]
        for g in e["post"]:
            if g[1] >= 1 and 1 <= g[2] <= N:
                y += g[3]
                m += mr
    if m <= 0:
        raise ValueError("no bump-window games to estimate f from")
    return y / m


def loso_factors(episodes: list, prior: str, N: int = BUMP_N) -> dict:
    """{season: f from every OTHER season's returns} (leave-one-season-out)."""
    seasons = sorted({e["season"] for e in episodes})
    return {s: bump_factor([e for e in episodes if e["season"] != s], prior, N) for s in seasons}


# =============================================================================
# RETURNS (RB1's detection, on one team's schedule)
# =============================================================================

def find_returns(seq: list, min_run: int = MIN_RUN) -> tuple:
    """seq: [(date, observed, missed)] for T's games in order. Returns
    ([(index of the return game, run length)], runs cut by a roster move).
    A run = consecutive observed misses; it is a return when the next team
    game is observed and played, cut when that game is unobserved."""
    out, cut, i, n = [], 0, 0, len(seq)
    while i < n:
        if not (seq[i][1] and seq[i][2]):
            i += 1
            continue
        j = i
        while j < n and seq[j][1] and seq[j][2]:
            j += 1
        run = j - i
        if run >= min_run and j < n:
            if seq[j][1]:
                out.append((j, run))
            else:
                cut += 1
        i = j
    return out, cut


def episode(label: str, player: str, pkey: str, team: str, seq: list, ret_idx: int, run: int,
            week_of: dict, mr: dict, max_j: int = max(SENS_N)) -> dict:
    """One return: the games after it while observed, [iso, k (weeks after the
    return week), j (team games after the return game), missed], kept while
    k <= MAX_K or j <= max_j (the bump window's widest N)."""
    ret = seq[ret_idx][0]
    Ra = week_of[ret]
    post = []
    for j, (d, obs, miss) in enumerate(seq[ret_idx + 1:], start=1):
        if not obs:
            break
        w = week_of.get(d)
        k = (w - Ra) if w is not None else 10 ** 6
        if k > MAX_K and j > max_j:
            break
        post.append([d.isoformat(), k, j, int(miss)])
    return {"season": label, "player": player, "pkey": pkey, "team": team, "ret": ret.isoformat(),
            "Ra": Ra, "run": run, "mr": mr, "post": post}


def week_tools_from_log(rows: list) -> dict:
    """{date: fantasy week} from the log's week field (RB1's)."""
    lo, hi = {}, {}
    for r in rows:
        d, w = D(r["date"][:10]), int(r["week"])
        lo[w] = min(lo.get(w, d), d)
        hi[w] = max(hi.get(w, d), d)
    return {lo[w] + timedelta(i): w for w in lo for i in range((hi[w] - lo[w]).days + 1)}


def team_sequences(rows: list, sched: dict) -> tuple:
    """{team: [(date, observed, missed)]} for one player-season on each team
    he was logged with, and the count of bad rows (on T, a T game day, no
    had_game: treated as unobserved)."""
    by_date = {}
    for r in rows:
        by_date[D(r["date"][:10])] = r
    out, bad = {}, 0
    for team in sorted({str(r["nba_team"]).upper() for r in rows if r.get("nba_team")}):
        if team not in sched:
            continue
        seq = []
        for d in sched[team]:
            r = by_date.get(d)
            on = r is not None and str(r.get("nba_team")).upper() == team
            if on and not r["had_game"]:
                bad += 1
                on = False
            seq.append((d, on, bool(on and r["fantasy_points"] == 0.0)))
        out[team] = seq
    return out, bad


def history_episodes(season: str, by_season: dict, min_run: int = MIN_RUN) -> tuple:
    """(episodes, info) for one past season, both priors."""
    sched = rb3.history_schedule(season)
    rows = by_season[season]
    week_of = week_tools_from_log(rows)
    L = rb3.league_rate(by_season, season)
    own = rb3.own_prior(by_season, season, L)
    by_player = defaultdict(list)
    for r in rows:
        by_player[rb3._pkey(r)].append(r)
    eps, cut, bad, no_week, own_hits = [], 0, 0, 0, 0
    for pk, rr in by_player.items():
        seqs, b = team_sequences(rr, sched)
        bad += b
        for team, seq in seqs.items():
            rets, c = find_returns(seq, min_run)
            cut += c
            for idx, run in rets:
                if seq[idx][0] not in week_of:
                    no_week += 1
                    continue
                mr = {"own": own.get(pk, L), "league": L}
                own_hits += pk in own
                eps.append(episode(season, rr[0]["player_name"], pk, team, seq, idx, run, week_of, mr))
    info = {"season": season, "league_rate": L, "returns": len(eps), "cut": cut,
            "bad_rows": bad, "no_week": no_week, "own_prior_found": own_hits,
            "players": len({e["pkey"] for e in eps}), "teams": len(sched)}
    return eps, info


# =============================================================================
# 2026-27 (descriptive)
# =============================================================================

def _season_tools():
    sched = rb3.season_schedule_2627()
    weeks = json.loads((ROOT / "config" / "SCHEDULE.json").read_text(encoding="utf-8"))["weeks"]
    week_of = {}
    week_dates = {}
    for w in weeks:
        s, e = D(w["start_date"][:10]), D(w["end_date"][:10])
        ds = [s + timedelta(i) for i in range((e - s).days + 1)]
        week_dates[int(w["week"])] = ds
        for d in ds:
            week_of[d] = int(w["week"])
    return sched, week_of, week_dates


def _actuals():
    act = json.loads((ROOT / "data" / "player_actuals.json").read_text(encoding="utf-8"))
    last_day = max(D(d) for p in act["players"].values() for d in p["days"])
    last = min(last_day, datetime.fromisoformat(act["updated_at"]).date() - timedelta(days=1))
    return act, last


def _seq_from_days(days: dict, team_dates, last: date, first: date = None) -> list:
    return [(d, d.isoformat() in days, bool(d.isoformat() in days and not int(days[d.isoformat()][1])))
            for d in team_dates if d <= last and (first is None or d >= first)]


def season_episodes(cfg: dict, params) -> tuple:
    """(proxy episodes, real-entry episodes, info) for 2026-27 to date."""
    from modules.data_loader import PlayerIndex, load_durability_prior
    sched, week_of, _wd = _season_tools()
    act, last = _actuals()
    prior = load_durability_prior(ROOT, cfg)
    fell = set()

    def mr_of(name):
        gp, fb = prior.gp_for(name)
        if fb:
            fell.add(name)
        return absence.durability_miss_rate(gp, params)

    proxy, unteamed = [], 0
    for rec in act["players"].values():
        days = {k: v for k, v in rec["days"].items() if D(k) <= last}
        played = {D(k) for k, v in days.items() if int(v[1]) >= 1}
        cands = [t for t, ds in sched.items() if played and played <= set(ds)]
        if len(cands) != 1:
            unteamed += 1
            continue
        team = cands[0]
        seq = _seq_from_days(days, sched[team], last)
        for idx, run in find_returns(seq)[0]:
            if seq[idx][0] in week_of:
                proxy.append(episode("2026-27", rec["name"], rec["name"], team, seq, idx, run, week_of,
                                     {"real": mr_of(rec["name"])}))

    # the real entries (RB1's detection): first day an entry was live at the
    # 12:05 AM view -> the first played team game after at least one miss
    hist = [json.loads(x) for x in (ROOT / "output" / "override_history.jsonl").read_text(encoding="utf-8").splitlines()
            if x.strip()]
    hist = [r for r in hist if r["action"] in ("add", "remove", "set-return", "set-notes")]
    start = datetime.fromisoformat("2026-11-11T00:00:00-08:00")
    tl, seen = defaultdict(list), set()
    for r in sorted(hist, key=lambda r: r["at"]):
        p = r["player"]
        if p not in seen:
            seen.add(p)
            if r["before"] is not None:
                tl[p].append((start, r["before"]))
        tl[p].append((datetime.fromisoformat(r["at"]), r["after"]))
    cur = json.loads((ROOT / "config" / "INJURY_OVERRIDES.json").read_text(encoding="utf-8"))["players"]
    cur = cur if isinstance(cur, dict) else {e["player_name"]: e for e in cur}
    for p, e in cur.items():
        if p not in seen:
            tl[p].append((start, e))
    idx_act = PlayerIndex({rec["name"]: rec for rec in act["players"].values()})
    real, notes = [], defaultdict(int)
    for p, rows in sorted(tl.items()):
        rec = idx_act.get(p)
        team = next((e["nba_team"].upper() for _, e in reversed(rows) if e and e.get("nba_team")), None)
        if rec is None or team not in sched:
            notes["not in player_actuals"] += 1
            continue

        def live(t):
            run = datetime(t.year, t.month, t.day, 0, 5, tzinfo=start.tzinfo)
            st = None
            for at, e in rows:
                if at <= run:
                    st = e
            return st is not None

        first = next((start.date() + timedelta(i) for i in range((last - start.date()).days + 1)
                      if live(start.date() + timedelta(i))), None)
        if first is None:
            notes["no live day"] += 1
            continue
        seq = _seq_from_days({k: v for k, v in rec["days"].items() if D(k) <= last}, sched[team], last, first)
        ret = next((i for i, g in enumerate(seq) if g[1] and not g[2]), None)
        if ret is None:
            notes["no return yet"] += 1
            continue
        missed = sum(1 for g in seq[:ret] if g[2])
        if missed == 0 or seq[ret][0] not in week_of:
            notes["played his first game; not a return"] += 1
            continue
        real.append(episode("2026-27 real", p, p, team, seq, ret, missed, week_of, {"real": mr_of(p)}))
    info = {"through": last.isoformat(), "proxy_returns": len(proxy), "unteamed": unteamed,
            "real_returns": len(real), "real_notes": dict(notes), "prior_fallbacks": len(fell)}
    return proxy, real, info


def live_counts(cfg: dict, params, today: date) -> dict:
    """What a switch would move today, COUNTS ONLY: the live entries whose
    return week still has team games after the return date (a), and the games
    a bump would reach after the entry's weeks (b)."""
    from modules.data_loader import load_durability_prior
    sched, week_of, week_dates = _season_tools()
    prior = load_durability_prior(ROOT, cfg)
    cur = json.loads((ROOT / "config" / "INJURY_OVERRIDES.json").read_text(encoding="utf-8"))["players"]
    cur = list(cur.values()) if isinstance(cur, dict) else cur
    this_week = week_of.get(today)
    a = {"entries": len(cur), "with_return_week": 0, "in_return_week_now": 0, "back_by_date_now": 0,
         "entries_with_games_moving": 0, "games_after_return_date": 0, "expected_misses_B": 0.0,
         "expected_misses_H": 0.0, "pro_rated_no_date": 0, "by_return_week": defaultdict(int)}
    b = {"entries_ahead": 0, "bump_games_ahead": 0, "extra_misses_at_f": None}
    bump_mr = 0.0
    for e in cur:
        rw = e.get("return_week")
        team = str(e.get("nba_team") or "").upper()
        if rw is None or team not in sched:
            continue
        rw = int(rw)
        a["with_return_week"] += 1
        a["by_return_week"][rw] += 1
        mr = absence.durability_miss_rate(prior.gp_for(e["player_name"])[0], params)
        rd = absence.parse_return_date(e.get("return_date"), e["player_name"])
        if rw == this_week:
            a["in_return_week_now"] += 1
        if rd is None:
            a["pro_rated_no_date"] += 1          # return_games pro-rate: not an after-the-date case
            continue
        if rw == this_week and rd <= today:
            a["back_by_date_now"] += 1
        after_all = [d for d in sched[team] if d > rd]                   # games after the return date
        in_week = [d for d in after_all if week_of.get(d) == rw]
        future = [i for i, d in enumerate(in_week) if d >= today]
        if future:
            a["entries_with_games_moving"] += 1
            a["games_after_return_date"] += len(future)
            pr = return_week_probs(mr, len(in_week), params)
            a["expected_misses_B"] += float(pr["B"][future].sum())
            a["expected_misses_H"] += float(pr["H"][future].sum())
        js = [j for j, d in enumerate(after_all, start=1)
              if j <= BUMP_N and (week_of.get(d) or 0) > rw and d >= today]
        if js:
            b["entries_ahead"] += 1
            b["bump_games_ahead"] += len(js)
            bump_mr += mr * len(js)
    a["by_return_week"] = dict(sorted(a["by_return_week"].items()))
    return {"today": today.isoformat(), "week": this_week, "a": a, "b": b, "bump_mr_sum": bump_mr}


# =============================================================================
# THE METRIC (pure)
# =============================================================================

def units_a(episodes: list, prior: str, params) -> list:
    """[(player key, y, {P, B, H: p})] on each return's week-Ra games after it."""
    out = []
    for e in episodes:
        g = [x for x in e["post"] if x[1] == 0]
        if not g:
            continue
        pr = return_week_probs(e["mr"][prior], max(x[2] for x in g), params)
        js = np.array([x[2] for x in g]) - 1
        out.append((e["pkey"], np.array([x[3] for x in g], float), {r: pr[r][js] for r in READ_A}))
    return out


def units_b(episodes: list, prior: str, h: int, f_of: dict, N: int = BUMP_N) -> list:
    """[(player key, y, {C, K: p})] on weeks Ra+1 .. Ra+h. f_of: {season: f}."""
    out = []
    for e in episodes:
        g = [x for x in e["post"] if 1 <= x[1] <= h]
        if not g:
            continue
        pr = after_probs(e["mr"][prior], [x[2] for x in g], f_of[e["season"]], N)
        out.append((e["pkey"], np.array([x[3] for x in g], float), pr))
    return out


def table(units: list, readings: tuple, B: int = BOOT, seed: int = SEED) -> dict:
    """Pooled over games: per reading log loss and Brier (bootstrap intervals
    by player), mean P, the realized rate, and every paired difference."""
    if not units:
        return {"games": 0, "players": 0}
    R = len(readings)
    per = defaultdict(lambda: np.zeros(3 * R + 2))      # ll, brier, p per reading; misses; games
    for pk, y, ps in units:
        row = per[pk]
        for i, r in enumerate(readings):
            p = np.asarray(ps[r], float)
            row[i] += rb3.logloss(p, y).sum()
            row[R + i] += rb3.brier(p, y).sum()
            row[2 * R + i] += p.sum()
        row[3 * R] += y.sum()
        row[3 * R + 1] += len(y)
    M = np.array(list(per.values()))
    n = M[:, -1].sum()
    pt = M.sum(0) / n
    bi = np.random.default_rng(seed).integers(0, len(M), size=(B, len(M)))
    S = M[bi].sum(1)
    bs = S / S[:, -1:]
    ci = lambda x: [float(np.percentile(x, 2.5)), float(np.percentile(x, 97.5))]
    out = {"games": int(n), "players": len(M), "misses": int(M[:, 3 * R].sum()), "actual": float(pt[3 * R]),
           "ll": {}, "brier": {}, "pred": {}, "diff_ll": {}, "diff_brier": {}}
    for i, r in enumerate(readings):
        out["ll"][r] = [float(pt[i])] + ci(bs[:, i])
        out["brier"][r] = [float(pt[R + i])] + ci(bs[:, R + i])
        out["pred"][r] = float(pt[2 * R + i])
    for i, a in enumerate(readings):
        for j, b in enumerate(readings):
            if i != j:
                out["diff_ll"][f"{a}-{b}"] = [float(pt[i] - pt[j])] + ci(bs[:, i] - bs[:, j])
                out["diff_brier"][f"{a}-{b}"] = [float(pt[R + i] - pt[R + j])] + ci(bs[:, R + i] - bs[:, R + j])
    return out


def calibration(units: list, readings: tuple) -> dict:
    """{reading: [[lo, hi, games, mean predicted, realized]]} (RB3's bins)."""
    out = {}
    y = np.concatenate([u[1] for u in units]) if units else np.zeros(0)
    for r in readings:
        p = np.concatenate([np.asarray(u[2][r], float) for u in units]) if units else np.zeros(0)
        rows = []
        for lo, hi in zip(rb3.BIN_EDGES[:-1], rb3.BIN_EDGES[1:]):
            m = (p >= lo) & (p < hi)
            rows.append([lo, min(hi, 1.0), int(m.sum()), float(p[m].mean()) if m.any() else None,
                         float(y[m].mean()) if m.any() else None])
        out[r] = rows
    return out


def beats(rows: list, a: str, b: str, key: str = "diff_ll") -> bool:
    """a beats b in every row: LL(b) - LL(a) > 0 with its interval clear of 0."""
    for r in rows:
        d, lo, hi = r[key][f"{b}-{a}"]
        if not (d > 0 and lo > 0):
            return False
    return True


def rule_a(row: dict) -> dict:
    """THE RULE (a), pre-registered."""
    b, h = beats([row], "B", "P"), beats([row], "H", "P")
    if b and h:
        win = "H" if beats([row], "H", "B") else "B"
        why = ("both beat P; H beats B" if win == "H" else
               "both beat P; B beats H" if beats([row], "B", "H") else "both beat P, not separated: B (the tie-break)")
    elif b:
        win, why = "B", "B beats P; H does not"
    elif h:
        win, why = "H", "H beats P; B does not"
    else:
        win, why = "P", "no challenger beats P: P stays"
    return {"winner": win, "why": why, "B_beats_P": b, "H_beats_P": h,
            "B_beats_H": beats([row], "B", "H"), "H_beats_B": beats([row], "H", "B"),
            "brier_B_beats_P": beats([row], "B", "P", "diff_brier"),
            "brier_H_beats_P": beats([row], "H", "P", "diff_brier"),
            "brier_H_beats_B": beats([row], "H", "B", "diff_brier"),
            "brier_B_beats_H": beats([row], "B", "H", "diff_brier")}


def rule_b(rows: list) -> dict:
    """THE RULE (b), pre-registered: rows = one table per horizon."""
    k = beats(rows, "K", "C")
    return {"winner": "K" if k else "C",
            "why": "K beats C at every horizon" if k else "K does not beat C at every horizon: C stays",
            "K_beats_C": k, "C_beats_K": beats(rows, "C", "K"),
            "brier_K_beats_C": beats(rows, "K", "C", "diff_brier")}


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


def _blocks(eps: list, prior: str, params, f_of: dict, N: int, B: int, cal: bool = True) -> dict:
    ua = units_a(eps, prior, params)
    out = {"a": {"row": table(ua, READ_A, B)}}
    if out["a"]["row"].get("games"):
        out["a"]["verdict"] = rule_a(out["a"]["row"])
        if cal:
            out["a"]["calibration"] = calibration(ua, READ_A)
    rows = {h: table(units_b(eps, prior, h, f_of, N), READ_B, B) for h in HORIZONS_B}
    out["b"] = {"rows": rows}
    if all(rows[h].get("games") for h in HORIZONS_B):
        out["b"]["verdict"] = rule_b([rows[h] for h in HORIZONS_B])
        if cal:
            out["b"]["calibration_h4"] = calibration(units_b(eps, prior, MAX_K, f_of, N), READ_B)
    return out


def report(out: Path, params, B: int = BOOT) -> dict:
    hist, info = [], []
    for s in HIST_SEASONS:
        f = out / f"episodes_{s}.json"
        if f.is_file():
            blob = json.loads(f.read_text(encoding="utf-8"))
            hist += blob["episodes"]
            info.append(blob["info"])
    res = {"seasons": info, "N": BUMP_N, "tables": {}, "factors": {}}
    if hist:
        for prior in ("own", "league"):
            f_of = loso_factors(hist, prior)
            res["factors"][prior] = f_of
            res["tables"][f"history|{prior}"] = _blocks(hist, prior, params, f_of, BUMP_N, B)
            for lab, sub in (("2017-25", [e for e in hist if e["season"] in OLD]),
                             ("2025-26", [e for e in hist if e["season"] == "2025-26"])):
                if sub:
                    res["tables"][f"{lab}|{prior}"] = _blocks(sub, prior, params, f_of, BUMP_N, B, cal=False)
        long_ = [e for e in hist if e["run"] >= 8]
        f8 = loso_factors(long_, "own")
        res["factors"]["own run>=8"] = f8
        res["tables"]["history run>=8|own"] = _blocks(long_, "own", params, f8, BUMP_N, B, cal=False)
        for N in SENS_N:
            fN = loso_factors(hist, "own", N)
            res["factors"][f"own N={N}"] = fN
            res["tables"][f"history N={N}|own"] = {"b": {"rows": {h: table(units_b(hist, "own", h, fN, N), READ_B, B)
                                                                for h in HORIZONS_B}}}
            res["tables"][f"history N={N}|own"]["b"]["verdict"] = rule_b(
                list(res["tables"][f"history N={N}|own"]["b"]["rows"].values()))
        res["by_season"] = {s: {"a": table(units_a([e for e in hist if e["season"] == s], "own", params), READ_A, B),
                                "b4": table(units_b([e for e in hist if e["season"] == s], "own", MAX_K,
                                                    res["factors"]["own"], BUMP_N), READ_B, B)}
                            for s in HIST_SEASONS if any(e["season"] == s for e in hist)}
        res["primary"] = {"a": res["tables"]["history|own"]["a"].get("verdict"),
                          "b": res["tables"]["history|own"]["b"].get("verdict")}
    f = out / "episodes_2026-27.json"
    if f.is_file() and hist:
        blob = json.loads(f.read_text(encoding="utf-8"))
        res["season_info"] = blob["info"]
        f_all = bump_factor(hist, "own")
        res["factors"]["2026-27 (all seven, own)"] = f_all
        for lab in ("proxy", "real"):
            eps = blob[lab]
            res["tables"][f"2026-27 {lab}"] = _blocks(eps, "real", params, defaultdict(lambda: f_all),
                                                      BUMP_N, B, cal=False)
    f = out / "live.json"
    if f.is_file():
        res["live"] = json.loads(f.read_text(encoding="utf-8"))
        if "2026-27 (all seven, own)" in res["factors"]:
            lv = res["live"]
            lv["b"]["extra_misses_at_f"] = (res["factors"]["2026-27 (all seven, own)"] - 1.0) * lv["bump_mr_sum"]
    _dump(out / "tables.json", res)
    return res


def main(argv=None):
    ap = argparse.ArgumentParser(description="RB4: the return week and a returner bump, back-tested.")
    ap.add_argument("--config", required=True, help="a copy of config/league_config.json (pin to HEAD)")
    ap.add_argument("--out", required=True, help="a scratch folder under _to_delete/")
    ap.add_argument("--part", required=True, choices=("history", "season", "live", "report"))
    ap.add_argument("--seasons", nargs="*", default=list(HIST_SEASONS))
    ap.add_argument("--today", default=None, help="YYYY-MM-DD for --part live (default: today)")
    ap.add_argument("--boot", type=int, default=BOOT)
    a = ap.parse_args(argv)
    cfg = json.loads(Path(a.config).read_text(encoding="utf-8"))
    params = absence.baseline_params(cfg)
    out = _scratch(Path(a.out))
    if a.part == "history":
        by = rb3.load_log()
        for s in a.seasons:
            if s not in HIST_SEASONS:
                raise SystemExit(f"{s} is not a scored season ({HIST_SEASONS})")
            try:
                eps, info = history_episodes(s, by)
            except RuntimeError as e:
                print(f"{s}: SKIPPED ({e})")
                continue
            _dump(out / f"episodes_{s}.json", {"info": info, "episodes": eps})
            print(f"{s}: {info['returns']} returns, {info['players']} players; cut {info['cut']}; "
                  f"bad rows {info['bad_rows']}; L {info['league_rate']:.4f}")
    elif a.part == "season":
        proxy, real, info = season_episodes(cfg, params)
        _dump(out / "episodes_2026-27.json", {"info": info, "proxy": proxy, "real": real})
        print(json.dumps(info))
    elif a.part == "live":
        today = D(a.today) if a.today else date.today()
        rows = live_counts(cfg, params, today)
        _dump(out / "live.json", rows)
        print(json.dumps(rows, indent=1, default=str))
    else:
        res = report(out, params, a.boot)
        print(json.dumps(res.get("primary"), indent=1))


if __name__ == "__main__":
    main()
