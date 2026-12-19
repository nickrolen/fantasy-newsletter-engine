"""
totals_bias.py -- TB1: do the lines' totals run low? A READ-ONLY STUDY
(claude/HANDOFF_TB1_TOTALS_BIAS_2026-12-19.md). It changes no engine file and
no price. It reads league data and writes only under _to_delete/ (real data
never leaves scratch).

    python scripts/totals_bias.py --out _to_delete/tb1/real --part units
    python scripts/totals_bias.py --out _to_delete/tb1/real --part pills
    python scripts/totals_bias.py --out _to_delete/tb1/real --part skew
    python scripts/totals_bias.py --out _to_delete/tb1/real --part report

`units` reads the calibration log, the closing and live line files, RECORDS,
PLAYERLOG, the projection log and player_actuals (no engine run). `pills` runs
the hub's own box score code (box_score.inputs / week_views; vs_proj.team, the
one definition) over every finished week. `skew` prices one full week in a DRY
RUN through refresh_lines.prepare/compute (writes nothing) and reads the
simulated totals' shape. `report` prints the verdict from what is there.

Every definition the lines use is READ, never re-derived: the closing lines
come through lines_calibration.lines (calibration_log's one reader, one line
per matchup-week); a team's projected final is the record's projected_*; the
nightly projection is the line file's own daily_expected (refresh_lines.daily_flow);
the actual is RECORDS.json's weekly score (calibration_log.weekly_scores).

=============================================================================
THE PRE-REGISTRATION (claude/TB1_RESULT_2026-12-19.md s.1), written Sat
2026-12-19 11:45 AM Phoenix, before any real outcome was computed
=============================================================================

THE UNIT IS THE WEEK. The four teams of one week share an engine, a scoring
environment and (two by two) a matchup; the 8 closing and 10 opening lines are
mostly the same weeks. A week's value is one observation; the estimate is the
mean of the week values, its SE their SD / sqrt(weeks), and the 95% interval
Student's t with weeks - 1 degrees of freedom.

P1 (primary): closing-line team-weeks, weeks 4-7. r = (actual - projected) /
   projected per team-week; a week's value = the mean of its four r.
P2 (robustness, mostly P1's weeks plus week 8): closing-line team-nights,
   weeks 5-8 (week 4's file has no daily_expected), each night's projected
   started points (daily_expected) against its actual started points (the
   week's live line's daily_banked; a settled week's last night is RECORDS'
   total minus the others), week 8 through its last finished night. A week's
   value = (sum actual - sum projected) / sum projected over its teams' nights.
SUPPORTED: P1's interval excludes 0 AND P2's does, same sign, AND both
   |estimates| >= 2% AND the post-task-32 weeks (closing priced on or after
   2026-11-25: weeks 7, 8; P2's method, pooled) show the same sign at >= 1%.
   Failing only the last: "a bias in engines that no longer price lines", a
   hint at most.
HINT: not supported, but P1 and P2 agree in sign and one is >= 2%.
NONE: anything else.
WEEKS NEEDED: ceil(((1.96 + 0.84) * s / B) ** 2), s the larger week SD, for
   B = 2% and B = the observed estimate (80% power, two-sided 5%, normal).
OUTSIDE THE RULE (descriptive): the opening lines (P1's method), BT1's
   over/under counts by week, player-games (projection log day rows, FP - proj
   and FP - eff on played games, SE clustered by night), the vs-proj pills, the
   total's statistic (mean or median; the simulated total's skew).
The cause split runs only if the bar is cleared.
"""

from __future__ import annotations

import argparse
import json
import math
import sys
from datetime import date
from pathlib import Path
from typing import Dict, Iterable, List, Optional, Sequence

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

# ---- the pre-registered constants (pinned by tests/test_tb1_totals_bias.py)
P1_WEEKS = (4, 5, 6, 7)
P2_WEEKS = (5, 6, 7, 8)
MIN_SIZE = 0.02            # 2% of the projection
POST32_FROM = "2026-11-25"  # task 32 (73a0c0c) deployed
POST32_MIN = 0.01
Z_ALPHA, Z_POWER = 1.96, 0.84

# Student's t, 0.975 quantile (no scipy on the cloud or the VM)
_T975 = {1: 12.706, 2: 4.303, 3: 3.182, 4: 2.776, 5: 2.571, 6: 2.447, 7: 2.365, 8: 2.306, 9: 2.262,
         10: 2.228, 11: 2.201, 12: 2.179, 13: 2.160, 14: 2.145, 15: 2.131, 16: 2.120, 17: 2.110,
         18: 2.101, 19: 2.093, 20: 2.086, 25: 2.060, 30: 2.042, 40: 2.021, 60: 2.000, 120: 1.980}


class StudyError(RuntimeError):
    pass


def t975(df: int) -> float:
    if df < 1:
        raise StudyError("no degrees of freedom: one observation has no interval")
    if df in _T975:
        return _T975[df]
    lower = max(k for k in _T975 if k < df) if df < 120 else 120
    return _T975[lower]          # the next smaller df's quantile: slightly wide, never narrow


# =============================================================================
# the statistics
# =============================================================================

def week_stats(values: Dict[int, float]) -> dict:
    """{week: value} -> n, mean, sd, se, lo, hi (t interval over weeks)."""
    ws = sorted(values)
    xs = [float(values[w]) for w in ws]
    n = len(xs)
    out = {"n": n, "weeks": ws, "values": {w: values[w] for w in ws}}
    if not n:
        return out
    m = math.fsum(xs) / n
    out["mean"] = m
    if n < 2:
        out.update(sd=None, se=None, lo=None, hi=None)
        return out
    sd = math.sqrt(math.fsum((x - m) ** 2 for x in xs) / (n - 1))
    se = sd / math.sqrt(n)
    t = t975(n - 1)
    out.update(sd=sd, se=se, lo=m - t * se, hi=m + t * se, t=t)
    return out


def excludes_zero(st: dict) -> bool:
    return st.get("lo") is not None and (st["lo"] > 0 or st["hi"] < 0)


def cluster_mean(rows: Sequence[dict], value: str, cluster: str) -> dict:
    """Mean of rows[value] with a cluster-robust SE (CR1): G/(G-1) * sum over
    clusters of (sum of residuals)^2, over N^2. A t interval on G - 1 df."""
    xs = [float(r[value]) for r in rows]
    n = len(xs)
    out = {"n": n}
    if not n:
        return out
    m = math.fsum(xs) / n
    groups: dict = {}
    for r in rows:
        groups.setdefault(r[cluster], []).append(float(r[value]) - m)
    g = len(groups)
    out.update(mean=m, clusters=g)
    if g < 2:
        out.update(se=None, lo=None, hi=None)
        return out
    var = g / (g - 1) * math.fsum(math.fsum(v) ** 2 for v in groups.values()) / n ** 2
    se = math.sqrt(var)
    t = t975(g - 1)
    out.update(se=se, lo=m - t * se, hi=m + t * se)
    return out


def weeks_needed(sd: float, size: float) -> Optional[int]:
    if sd is None or not size:
        return None
    return int(math.ceil(((Z_ALPHA + Z_POWER) * sd / abs(size)) ** 2))


# =============================================================================
# the units
# =============================================================================

def team_weeks(lines: Iterable[dict]) -> List[dict]:
    """One row per team-week from settled line records (calibration_log shape):
    projected = projected_<side>, actual = actual_<side>, r = (a - p) / p."""
    out = []
    for r in lines:
        if r.get("actual_a") is None or r.get("actual_b") is None:
            continue
        for s in ("a", "b"):
            if float(r.get(f"banked_{s}") or 0.0) != 0.0:
                raise StudyError(f"week {r['week']}: a line priced after the team banked points is not a "
                                 "full-week projection")
            p, a = float(r[f"projected_{s}"]), float(r[f"actual_{s}"])
            if not p > 0:
                raise StudyError(f"week {r['week']} {r[f'manager_{s}']}: projected {p}")
            out.append({"week": int(r["week"]), "manager": r[f"manager_{s}"], "projected": p, "actual": a,
                        "error": a - p, "r": (a - p) / p, "as_of": str(r.get("as_of"))[:10],
                        "engine": str(r.get("engine_commit"))[:7]})
    return out


def by_week_mean_r(rows: Sequence[dict], weeks: Sequence[int]) -> Dict[int, float]:
    out: dict = {}
    for w in weeks:
        rs = [x["r"] for x in rows if x["week"] == w]
        if rs:
            out[w] = math.fsum(rs) / len(rs)
    return out


def actual_nights(live: dict, closing: dict, week_totals: Optional[Dict[str, float]],
                  finished_through: str) -> Dict[str, Dict[str, float]]:
    """{manager: {date: actual started points}} for every date of the week (the
    closing line's remaining_dates) up to finished_through. Banked days from the
    live line; a missing LAST day of a settled week = RECORDS' total - the rest.
    Any other gap raises: a night is never invented."""
    days = [d for d in closing["remaining_dates"] if d <= finished_through]
    out: dict = {}
    for ln in live["lines"]:
        for s in ("a", "b"):
            m = ln[f"manager_{s}"]
            banked = {d: float(v) for d, v in (ln.get(f"daily_banked_{s}") or {}).items()}
            row = {}
            missing = [d for d in days if d not in banked]
            for d in days:
                if d in banked:
                    row[d] = banked[d]
            if missing:
                last = closing["remaining_dates"][-1]
                if missing != [last] or week_totals is None or m not in week_totals:
                    raise StudyError(f"week {closing['week']} {m}: nights {missing} not banked and not "
                                     "derivable (only a settled week's last night is)")
                row[last] = round(float(week_totals[m]) - math.fsum(row.values()), 2)
                if row[last] < -0.005:
                    raise StudyError(f"week {closing['week']} {m}: the last night derives negative")
            out[m] = row
    return out


def team_nights(closing: dict, actual: Dict[str, Dict[str, float]]) -> List[dict]:
    rows = []
    for ln in closing["lines"]:
        for s in ("a", "b"):
            m = ln[f"manager_{s}"]
            exp = ln.get(f"daily_expected_{s}")
            if not exp:
                raise StudyError(f"week {closing['week']}: the closing file has no daily_expected")
            tot = math.fsum(float(v) for v in exp.values())
            if abs(tot - float(ln[f"projected_final_{s}"])) > 0.1 + 0.005 * len(exp):
                raise StudyError(f"week {closing['week']} {m}: daily_expected sums to {tot:.2f}, "
                                 f"the projected final is {ln[f'projected_final_{s}']}")
            for d, a in sorted(actual[m].items()):
                rows.append({"week": int(closing["week"]), "manager": m, "date": d,
                             "expected": float(exp[d]), "actual": float(a)})
    return rows


def ratio_by_week(rows: Sequence[dict]) -> Dict[int, float]:
    out: dict = {}
    for w in sorted({r["week"] for r in rows}):
        e = math.fsum(r["expected"] for r in rows if r["week"] == w)
        a = math.fsum(r["actual"] for r in rows if r["week"] == w)
        out[w] = (a - e) / e
    return out


def pooled_ratio(rows: Sequence[dict]) -> Optional[float]:
    e = math.fsum(r["expected"] for r in rows)
    return None if not e else (math.fsum(r["actual"] for r in rows) - e) / e


def over_under(lines: Iterable[dict]) -> dict:
    """BT1's count, and by week (two matchups a week share it)."""
    out = {"over": 0, "under": 0, "push": 0, "by_week": {}}
    for r in lines:
        t = round(float(r["actual_a"]) + float(r["actual_b"]), 2)
        k = "over" if t > float(r["total"]) else "under" if t < float(r["total"]) else "push"
        out[k] += 1
        out["by_week"].setdefault(int(r["week"]), []).append(k)
    return out


def player_games(day_rows: Iterable[dict], actual_of, last_finished: str) -> dict:
    """The projection log's day rows on finished nights against player_actuals.
    actual_of(name, date) -> (points, games) or None (unmatched: counted, never
    invented). Played rows carry fp - proj and fp - eff."""
    played, missed, unmatched, noproj = [], 0, 0, 0
    for r in day_rows:
        if r.get("kind") != "day" or str(r["date"]) > last_finished:
            continue
        got = actual_of(r["player"], str(r["date"]))
        if got is None:
            unmatched += 1
            continue
        fp, games = got
        if not games:
            missed += 1
            continue
        if r.get("proj") is None or r.get("eff") is None:
            noproj += 1
            continue
        played.append({"date": str(r["date"]), "player": r["player"], "fp": float(fp),
                       "proj": float(r["proj"]), "eff": float(r["eff"]),
                       "d_proj": float(fp) - float(r["proj"]), "d_eff": float(fp) - float(r["eff"])})
    n_all = len(played) + missed
    sp = math.fsum(x["proj"] for x in played)
    se_ = math.fsum(x["eff"] for x in played)
    fp = math.fsum(x["fp"] for x in played)
    return {"played": len(played), "missed": missed, "unmatched": unmatched, "no_projection": noproj,
            "miss_share": (missed / n_all) if n_all else None,
            "nights": len({x["date"] for x in played}),
            "vs_proj": cluster_mean(played, "d_proj", "date"), "vs_eff": cluster_mean(played, "d_eff", "date"),
            "ratio_proj": (fp / sp - 1) if sp else None, "ratio_eff": (fp / se_ - 1) if se_ else None,
            "share_over_proj": (sum(1 for x in played if x["d_proj"] > 0) / len(played)) if played else None,
            "rows": played}


def shape(xs: Sequence[float]) -> dict:
    """Mean, median, sample skewness, and P(x > mean) of simulated totals."""
    v = sorted(float(x) for x in xs)
    n = len(v)
    m = math.fsum(v) / n
    med = v[n // 2] if n % 2 else (v[n // 2 - 1] + v[n // 2]) / 2
    sd = math.sqrt(math.fsum((x - m) ** 2 for x in v) / n)
    sk = (math.fsum((x - m) ** 3 for x in v) / n) / sd ** 3 if sd else 0.0
    return {"n": n, "mean": m, "median": med, "mean_minus_median": m - med, "sd": sd, "skew": sk,
            "p_over_mean": sum(1 for x in v if x > m) / n}


# =============================================================================
# the verdict (the pre-registered rule)
# =============================================================================

def verdict(p1: dict, p2: dict, post32: Optional[float]) -> dict:
    """SUPPORTED / POST32_ONLY_OLD (a hint at most) / HINT / NONE, with why."""
    why = []
    m1, m2 = p1.get("mean"), p2.get("mean")
    same = m1 is not None and m2 is not None and (m1 > 0) == (m2 > 0) and m1 != 0 and m2 != 0
    big = m1 is not None and m2 is not None and abs(m1) >= MIN_SIZE and abs(m2) >= MIN_SIZE
    c1, c2 = excludes_zero(p1), excludes_zero(p2)
    why.append(f"P1 interval excludes 0: {c1}; P2: {c2}; same sign: {same}; both >= {MIN_SIZE:.0%}: {big}")
    if c1 and c2 and same and big:
        ok32 = post32 is not None and (post32 > 0) == (m1 > 0) and abs(post32) >= POST32_MIN
        why.append(f"post-task-32 weeks: {post32 if post32 is None else round(post32, 4)} -> {ok32}")
        return {"verdict": "SUPPORTED" if ok32 else "OLD_ENGINES_ONLY", "why": why}
    if same and m1 is not None and (abs(m1) >= MIN_SIZE or abs(m2) >= MIN_SIZE):
        return {"verdict": "HINT", "why": why}
    return {"verdict": "NONE", "why": why}


# =============================================================================
# the real data (read-only)
# =============================================================================

def _read_json(p: Path):
    return json.loads(p.read_text(encoding="utf-8"))


def real_units(base: Path) -> dict:
    from modules import calibration_log as cl
    from modules import lines_calibration as lc
    from modules.data_loader import PlayerIndex
    ls = lc.lines(base)
    records = _read_json(base / "config" / "RECORDS.json")
    totals = cl.weekly_scores(records)
    closing_tw = [r for r in team_weeks(ls["closing"]) if r["week"] in P1_WEEKS]
    opening_tw = team_weeks(ls["opening"])
    p1 = week_stats(by_week_mean_r(closing_tw, P1_WEEKS))

    # P2: the closing files' nights
    live8 = _read_json(base / "output" / "live_lines_week8.json")
    last_finished = max(live8["completed_dates"])     # the last finished night (week 8's live line)
    nights = []
    for w in P2_WEEKS:
        closing = _read_json(base / "output" / f"closing_line_week{w}.json")
        live = _read_json(base / "output" / f"live_lines_week{w}.json")
        wt = totals.get(w)
        fin = closing["remaining_dates"][-1] if wt and len(wt) == 4 else max(live["completed_dates"])
        nights += team_nights(closing, actual_nights(live, closing, wt, fin))
    p2 = week_stats(ratio_by_week(nights))
    closing_asof = {int(r["week"]): str(r["as_of"])[:10] for r in ls["closing"]}
    c8 = _read_json(base / "output" / "closing_line_week8.json")
    closing_asof.setdefault(8, str(c8["closing"]["as_of"])[:10] if "closing" in c8 else str(c8["as_of"])[:10])
    post_weeks = sorted(w for w in P2_WEEKS if closing_asof.get(w, "") >= POST32_FROM)
    post32 = pooled_ratio([n for n in nights if n["week"] in post_weeks])

    # an independent recount of the nights: PLAYERLOG's started rows
    recount = playerlog_nights(base)
    diffs = [abs(recount.get((n["manager"], n["date"]), 0.0) - n["actual"]) for n in nights]

    # player-games
    rows = [json.loads(x) for x in (base / "data" / "projection_log.jsonl").read_text(encoding="utf-8").splitlines() if x.strip()]
    blob = _read_json(base / "data" / "player_actuals.json")
    idx = PlayerIndex()
    for rec in (blob.get("players") or {}).values():
        idx[rec["name"]] = rec

    def actual_of(name, d):
        rec = idx.get(name)
        if rec is None:
            return None
        v = (rec.get("days") or {}).get(d)
        if v is None:
            return None
        g = v[1]
        return float(v[0]), (int(g) if str(g).isdigit() else 0)
    pg = player_games(rows, actual_of, max(live8["completed_dates"]))

    return {"p1": p1, "p2": p2, "post32_weeks": post_weeks, "post32": post32,
            "p1_by_engine_date": {w: closing_asof.get(w) for w in P1_WEEKS},
            "opening": week_stats(by_week_mean_r(opening_tw, sorted({r["week"] for r in opening_tw}))),
            "opening_weeks": sorted({r["week"] for r in opening_tw}),
            "over_under_closing": over_under(ls["closing"]), "over_under_opening": over_under(ls["opening"]),
            "team_weeks_closing": closing_tw, "team_weeks_opening": opening_tw,
            "nights": nights, "nights_n": len(nights), "last_finished": last_finished,
            "recount_max_diff": max(diffs) if diffs else None, "recount_n": len(diffs),
            "player_games": {k: v for k, v in pg.items() if k != "rows"}, "player_game_rows": pg["rows"],
            "verdict": verdict(p1, p2, post32)}


def playerlog_nights(base: Path) -> dict:
    """{(manager, date): started points} from PLAYERLOG.xlsx (started rows):
    no line file and no engine code."""
    import openpyxl
    wb = openpyxl.load_workbook(base / "data" / "PLAYERLOG.xlsx", read_only=True)
    ws = wb.worksheets[0]
    it = ws.iter_rows(values_only=True)
    h = {k: i for i, k in enumerate(next(it))}
    out: dict = {}
    for r in it:
        if r[h["started"]] is True:
            k = (r[h["manager"]], str(r[h["date"]])[:10])
            out[k] = out.get(k, 0.0) + float(r[h["fantasy_points"]] or 0.0)
    wb.close()
    return out


def real_pills(base: Path) -> dict:
    """Every finished week's vs-proj per team, through the hub's own code."""
    from modules import box_score as bxs
    from modules.data_loader import load_all_data
    data = load_all_data(base)
    I = bxs.inputs(base, data)
    out = []
    for w in range(1, 30):
        try:
            views = bxs.week_views(I, w)
        except bxs.BoxScoreError:
            break
        for x in views:
            v = x["week"]
            if v is None or not v["proj_tip"]:
                continue
            for m in (x["a"], x["b"]):
                t = v["teams"][m]["vsp"]
                out.append({"week": w, "final": bool(x["final"]), "manager": m, "diff": t["diff"],
                            "proj": t["proj"], "starts": t["starts"], "left_out": len(t["left_out"])})
    return {"pills": out}


def real_skew(base: Path, week: int, as_of: date, sims: int, seed: int) -> dict:
    """A DRY RUN (refresh_lines.prepare/compute write nothing): one full week
    priced as of its first day, no tags (the shape question), and the
    simulated totals' mean, median and skew per team and per matchup."""
    import importlib.util
    spec = importlib.util.spec_from_file_location("_tb1_refresh", base / "scripts" / "refresh_lines.py")
    rl = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(rl)
    # reseed: this run's own seed (a dry run writes no seed, so nothing is re-seeded on disk)
    p = rl.prepare(base, week=week, as_of=as_of, seed=seed, no_tags=True, dry_run=True, reseed=True)
    if p.state.completed:
        raise StudyError("the skew run must be a full week (no banked day)")
    res, payload = rl.compute(p, sims)
    teams = {m: shape(arr["score"]) for m, arr in res.remaining.items()}
    matchups = []
    for ln in res.lines:
        tot = res.remaining[ln.manager_a]["score"] + res.remaining[ln.manager_b]["score"]
        s = shape(tot)
        s["published_total"] = ln.over_under
        s["p_over_published"] = float((tot > ln.over_under).mean())
        matchups.append(s)
    return {"week": week, "as_of": as_of.isoformat(), "sims": sims, "seed": seed,
            "teams": list(teams.values()), "matchups": matchups}


# =============================================================================
# the report
# =============================================================================

def _pct(x):
    return "n/a" if x is None else f"{100 * x:+.1f}%"


def report_lines(u: dict) -> List[str]:
    o = []
    for key, name in (("p1", "P1 closing team-weeks (weeks 4-7)"), ("p2", "P2 closing team-nights (weeks 5-8)"),
                      ("opening", "opening team-weeks (descriptive)")):
        s = u[key]
        o.append(f"{name}: n weeks {s['n']}, mean {_pct(s.get('mean'))}, se {_pct(s.get('se'))}, "
                 f"95% [{_pct(s.get('lo'))}, {_pct(s.get('hi'))}]; by week "
                 + ", ".join(f"{w}: {_pct(v)}" for w, v in s["values"].items()))
    o.append(f"post-task-32 weeks {u['post32_weeks']}: pooled {_pct(u['post32'])}")
    o.append(f"verdict: {u['verdict']['verdict']} ({'; '.join(u['verdict']['why'])})")
    sd = max(x for x in (u["p1"].get("sd"), u["p2"].get("sd")) if x is not None)
    o.append(f"weeks needed (s = {_pct(sd)}): B 2% -> {weeks_needed(sd, MIN_SIZE)}; B observed P1 "
             f"{_pct(u['p1'].get('mean'))} -> {weeks_needed(sd, u['p1'].get('mean'))}")
    return o


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="TB1: do the totals run low? (read-only)")
    ap.add_argument("--out", required=True, help="a scratch folder under _to_delete/")
    ap.add_argument("--part", required=True, choices=("units", "pills", "skew", "report"))
    ap.add_argument("--base", default=str(ROOT))
    ap.add_argument("--week", type=int, default=9)
    ap.add_argument("--as-of", default="2026-12-21")
    ap.add_argument("--sims", type=int, default=10000)
    ap.add_argument("--seed", type=int, default=20261219)
    a = ap.parse_args(argv)
    out = Path(a.out)
    if "_to_delete" not in out.resolve().parts:
        raise SystemExit(f"--out must be under _to_delete/ (real league data stays in scratch): {out}")
    out.mkdir(parents=True, exist_ok=True)
    base = Path(a.base)
    if a.part == "units":
        u = real_units(base)
        (out / "units.json").write_text(json.dumps(u, indent=1, default=str), encoding="utf-8")
        print("\n".join(report_lines(u)))
    elif a.part == "pills":
        (out / "pills.json").write_text(json.dumps(real_pills(base), indent=1), encoding="utf-8")
        print("pills written")
    elif a.part == "skew":
        s = real_skew(base, a.week, date.fromisoformat(a.as_of), a.sims, a.seed)
        (out / "skew.json").write_text(json.dumps(s, indent=1), encoding="utf-8")
        print(json.dumps({k: v for k, v in s.items() if k != "teams"}, indent=1))
    else:
        print("\n".join(report_lines(json.loads((out / "units.json").read_text(encoding="utf-8")))))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
