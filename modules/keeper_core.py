"""
keeper_core.py -- Keeper Core: how much a team's likely keepers add next
season over what those draft picks would give anyway (S7, Nick 12-02: "go
with keeper core"; claude/HANDOFF_S7_SMALL_JOBS_2026-12-02.md s.2.2; the
back-test pre-registered in _to_delete/s7/PREREG.md before any result).

EVERY INPUT FROM WHERE IT IS DEFINED (nothing is re-derived here):
  V  next season's value: POT's underlying number (ratings: "pot_value", the
     NBA-history estimate of his FPPG with POT's weights, moved one season
     along the aging curve: modules/skill.py), not the display rating.
  A  health: DUR's underlying estimate (ratings: "dur_value", 0..1, the
     expected share of his team's games he plays: skill.durability).
     V x A is his expected points per team game next season.
  p  his keep chance, "one of your K keepers" at NEXT season's count
     (keepability_v3's keep_k5 / keep_k6 at keepability_v3.line_for: 5 each,
     6 for this season's Cup winner, keeper_rules).
  bar  THE LATE-PICK BAR. Keepers fill a manager's last-round picks
     (LEAGUE_RULES: keepers sit at the end of the draft; no other cost), so a
     keeper's surplus is his value minus what a pick at that point gives
     anyway: the MEDIAN, over the picks in the last `late_rounds` live rounds
     of every draft whose order is trusted (draft_history.order_trusted,
     live_rounds), of the same V x A on that season's opening day (E, POT's
     estimate with this season's games at 0, times A, at his age that
     season). Median, not mean: one late-round breakout should not move it.
     Earlier drafts carry no rounds (H56 punted their order).

    Keeper Core (raw) = sum over his roster of p x max(0, V x A - bar)
                        (points per game over late picks; below the bar counts 0)
    the score           skill.to_rating(raw, config keeper_core.anchors):
                        a fixed 40-99 scale like POT's, anchors set from the
                        back-test's spread (PREREG: 10th pct -> 50, median ->
                        70, 90th -> 90)
    the reads           keep-weighted (weights p) over his roster: age; POT -
                        OVR (display ratings) -> "Rising" / "Steady" / "Aging"
                        (config trend_rising, trend_aging); DUR

A player with no V or no A (no age on record, not matched in the NBA
history) is left out of the sums and the reads; the count is returned.

THE BACK-TEST (scripts/keeper_core_backtest.py): backtest_stats() is a pure
function of the team-season rows the script saves, so the script's --check
reproduces its reported numbers from its inputs.

Config: league_config.json keeper_core, every key required (missing raises).
"""

from __future__ import annotations

import math
import statistics
from pathlib import Path
from typing import Dict, Iterable, List, Optional, Sequence

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
CONFIG_KEYS = ("_comment", "late_rounds", "statistic", "anchors", "trend_rising", "trend_aging")
STATISTICS = {"median": statistics.median, "mean": statistics.mean}
RISING, STEADY, AGING = "Rising", "Steady", "Aging"


class KeeperCoreError(ValueError):
    """A missing config key or input. Never defaulted."""


# =============================================================================
# config
# =============================================================================

def config(cfg: Optional[dict] = None) -> dict:
    """league_config.json keeper_core, every key checked."""
    if cfg is None:
        from .data_loader import _LEAGUE_CONFIG as full
        cfg = full.get("keeper_core")
    if not isinstance(cfg, dict):
        raise KeeperCoreError("league_config.json has no keeper_core block: Keeper Core's bar and scale "
                              "are not guessed")
    miss = [k for k in CONFIG_KEYS if k not in cfg]
    if miss:
        raise KeeperCoreError(f"league_config.json keeper_core lacks {miss}")
    lr = cfg["late_rounds"]
    if isinstance(lr, bool) or not isinstance(lr, int) or lr < 1:
        raise KeeperCoreError(f"keeper_core.late_rounds must be a whole number of rounds >= 1, not {lr!r}")
    if cfg["statistic"] not in STATISTICS:
        raise KeeperCoreError(f"keeper_core.statistic must be one of {sorted(STATISTICS)}, not {cfg['statistic']!r}")
    a = cfg["anchors"]
    if (not isinstance(a, list) or len(a) < 2 or any(not isinstance(x, list) or len(x) != 2 for x in a)
            or any(a[i][0] >= a[i + 1][0] or a[i][1] >= a[i + 1][1] for i in range(len(a) - 1))):
        raise KeeperCoreError(f"keeper_core.anchors must be [[raw, rating], ...] rising in both, not {a!r}")
    for k in ("trend_rising", "trend_aging"):
        if isinstance(cfg[k], bool) or not isinstance(cfg[k], (int, float)):
            raise KeeperCoreError(f"keeper_core.{k} must be a number, not {cfg[k]!r}")
    if not cfg["trend_aging"] < cfg["trend_rising"]:
        raise KeeperCoreError("keeper_core.trend_aging must be below trend_rising")
    return cfg


# =============================================================================
# the late-pick bar
# =============================================================================

def late_picks(picks_by_season: Dict[str, list], dh_config: Optional[dict] = None,
               late_rounds: int = 2) -> List[tuple]:
    """[(season, pick)] for every pick in the last `late_rounds` live rounds
    of every draft whose order is trusted (modules/draft_history: a punted
    season's rounds are never used). Keepers are not picks here."""
    from . import draft_history as dh
    out = []
    for season in sorted(picks_by_season):
        if not dh.keeper_era(season) or not dh.order_trusted(season, dh_config):
            continue
        n = dh.live_rounds(season, dh_config)
        for p in picks_by_season[season]:
            if p.get("is_keeper"):
                continue
            r = p.get("round")
            if r is None:
                raise KeeperCoreError(f"{season}: a trusted draft's pick has no round ({p.get('player_name')})")
            if n - late_rounds < int(r) <= n:
                out.append((season, p))
    return out


def bar(values: Sequence[float], statistic: str) -> float:
    vals = [float(v) for v in values if v is not None]
    if not vals:
        raise KeeperCoreError("the late-pick bar has no picks to stand on")
    return float(STATISTICS[statistic](vals))


def opening_values(inputs, season: str, picks: list, root=ROOT, ratings_cfg: Optional[dict] = None) -> list:
    """[{"player", "manager", "round", "E", "A", "value", "age"}] for a
    season's picks on its OPENING DAY (no games this season yet): E is POT's
    estimate (ratings._skill_of: the NBA history before the season, his age
    that season), A DUR's, value E x A. A pick the history can't place, or
    with no age, has value None (and is left out of the bar)."""
    from . import keeper_history as kh, ratings, draft_ovr
    cfg = ratings.config(ratings_cfg)
    rows = inputs.log.get(season) or []
    if not rows:
        raise KeeperCoreError(f"{season}: no log rows (the opening day's names)")
    names = kh.Names(rows)
    hist = draft_ovr.history_for(inputs, season, root)
    sx = ratings._skill_ctx(hist, season, cfg)
    ages = kh.load_ages([s for s in (kh.prev_season(season), season, kh.next_season(season))
                         if s in _age_seasons(root)], root, fetch=ratings._nofetch)
    out = []
    for p in picks:
        n = names.canon(p["player_name"], p.get("player_key")) or p["player_name"]
        try:
            age = kh.age_for(ages, season, n)[0]
        except kh.AgeNotFound:
            age = None
        sk = skill_of(n, season, age, 0, None, 0, hist, sx)
        E, A = sk.get("E"), sk.get("dur_value")
        out.append({"season": season, "player": n, "manager": p.get("manager"), "round": p.get("round"),
                    "age": age, "E": E, "A": A,
                    "value": (E * A) if (E is not None and A is not None and age is not None) else None})
    return out


def skill_of(name: str, season: str, age, g, f, tg, hist, sx) -> dict:
    """ratings._skill_of (POT, DUR and OVR's numbers for one player), or every
    number None when the NBA history can't place him. (ratings._skill_of's own
    unmatched branch names UNMATCHED, which ratings.py doesn't define: it
    would raise NameError. Raised for the reviewer in S7's result; not fixed
    here, ratings.py being outside this job.)"""
    from . import ratings
    _pid, how = hist.index.resolve(name)
    if how == "unmatched":
        return {"E": None, "V": None, "pot": None, "dur": None, "dur_value": None, "ovr": None,
                "unmatched": True}
    return ratings._skill_of(name, season, age, g, f, tg, hist, sx)


def _age_seasons(root) -> set:
    import json
    from . import keeper_history as kh
    held = json.loads((Path(root) / kh.AGES_FILE).read_text(encoding="utf-8")).get("seasons", {})
    return set(held)


def bar_values(inputs, cfg: dict, root=ROOT, ratings_cfg: Optional[dict] = None) -> list:
    """Every late pick's opening-day value (opening_values) over the trusted drafts."""
    by: Dict[str, list] = {}
    for s, p in late_picks(inputs.picks, None, int(cfg["late_rounds"])):
        by.setdefault(s, []).append(p)
    out = []
    for s in sorted(by):
        out += opening_values(inputs, s, by[s], root, ratings_cfg)
    return out


# =============================================================================
# one team
# =============================================================================

def team(rows: Iterable[dict], bar_value: float, K: int) -> dict:
    """rows: his roster, each {"player", "p", "V", "A", "age", "ovr", "pot",
    "dur"} (p: keep chance at K). Returns {"raw", "simple", "age", "trend",
    "health", "used", "left_out", "players": [{"player", "p", "value",
    "surplus"}]}. simple: the mean V of his top K by keep chance (the
    back-test's alternative)."""
    rows = list(rows)
    used = [r for r in rows if r.get("V") is not None and r.get("A") is not None]
    out_rows, raw = [], 0.0
    for r in used:
        v = float(r["V"]) * float(r["A"])
        s = max(0.0, v - float(bar_value))
        raw += float(r["p"]) * s
        out_rows.append({"player": r["player"], "p": float(r["p"]), "value": v, "surplus": s})
    top = sorted(used, key=lambda r: (-float(r["p"]), r["player"]))[:int(K)]
    simple = statistics.mean(float(r["V"]) for r in top) if top else None
    return {"raw": raw, "simple": simple, "age": _wmean(used, "age"), "trend": _wmean(used, "_trend"),
            "health": _wmean(used, "dur"), "used": len(used), "left_out": len(rows) - len(used),
            "players": sorted(out_rows, key=lambda x: (-x["p"] * x["surplus"], x["player"]))}


def _wmean(rows: list, key: str) -> Optional[float]:
    num = den = 0.0
    for r in rows:
        if key == "_trend":
            x = None if (r.get("pot") is None or r.get("ovr") is None) else float(r["pot"]) - float(r["ovr"])
        else:
            x = r.get(key)
        if x is None:
            continue
        num += float(r["p"]) * float(x)
        den += float(r["p"])
    return num / den if den > 0 else None


def score(raw: float, cfg: dict) -> int:
    """The fixed 40-99 scale (skill.to_rating, POT's map) through the anchors."""
    from .skill import to_rating
    return int(to_rating(float(raw), cfg["anchors"]))


def trend_word(x: Optional[float], cfg: dict) -> Optional[str]:
    if x is None:
        return None
    if x >= float(cfg["trend_rising"]):
        return RISING
    if x <= float(cfg["trend_aging"]):
        return AGING
    return STEADY


# =============================================================================
# the hub: today's teams
# =============================================================================

def for_hub(ratings_result: dict, keeper_watch: dict, bar_value: float, cfg: dict) -> dict:
    """{manager: {"raw", "score", "age", "trend", "trend_word", "health",
    "used", "left_out", "K"}} for today: each rostered player's keep chance
    at his team's line (keepability_v3.line_for) and the ratings step's own
    pot_value, dur_value, OVR, POT, DUR and age (joined by PlayerIndex)."""
    from .data_loader import PlayerIndex
    from .keepability_v3 import line_for
    if not ratings_result or not ratings_result.get("players"):
        raise KeeperCoreError("the ratings weren't built on this run")
    if not keeper_watch or not keeper_watch.get("players"):
        raise KeeperCoreError("the keep chances weren't built on this run")
    rp = ratings_result["players"]
    idx = PlayerIndex({n: n for n in rp})
    by: Dict[str, list] = {}
    for kp in keeper_watch["players"]:
        m = kp["manager"]
        K = line_for(keeper_watch, m)
        p = kp.get(f"keep_k{K}")
        if p is None:
            raise KeeperCoreError(f"{kp['player_name']} ({m}) has no keep chance at K = {K}")
        hit = idx.canonical(kp["player_name"])
        r = rp.get(hit) if hit else None
        by.setdefault(m, []).append({
            "player": kp["player_name"], "p": float(p),
            "V": None if r is None else r.get("pot_value"), "A": None if r is None else r.get("dur_value"),
            "age": (None if r is None else (r.get("components") or {}).get("age")) if r else kp.get("age"),
            "ovr": None if r is None else r.get("ovr"), "pot": None if r is None else r.get("pot"),
            "dur": None if r is None else r.get("dur")})
    out = {}
    for m, rows in by.items():
        K = line_for(keeper_watch, m)
        t = team(rows, bar_value, K)
        out[m] = {"raw": t["raw"], "score": score(t["raw"], cfg), "age": t["age"], "trend": t["trend"],
                  "trend_word": trend_word(t["trend"], cfg), "health": t["health"], "used": t["used"],
                  "left_out": t["left_out"], "K": K}
    return out


def live_bar(live: tuple, cfg: dict, root=ROOT) -> dict:
    """{"bar", "picks": [...]} for today from the live inputs
    (keeper_history.live_inputs: every trusted draft, this season's included)."""
    inputs, _season = live
    vals = bar_values(inputs, cfg, root)
    return {"bar": bar([v["value"] for v in vals], cfg["statistic"]), "picks": vals}


# =============================================================================
# the back-test's statistics (pure: the script saves its rows, --check reruns this)
# =============================================================================

def _ranks(xs: Sequence[float]) -> List[float]:
    order = sorted(range(len(xs)), key=lambda i: xs[i])
    r = [0.0] * len(xs)
    i = 0
    while i < len(order):
        j = i
        while j + 1 < len(order) and xs[order[j + 1]] == xs[order[i]]:
            j += 1
        for k in range(i, j + 1):
            r[order[k]] = (i + j) / 2.0 + 1.0
        i = j + 1
    return r


def spearman(x: Sequence[float], y: Sequence[float]) -> Optional[float]:
    """Spearman's rho (average ranks for ties); None when either side is constant."""
    if len(x) != len(y) or len(x) < 2:
        raise KeeperCoreError("spearman needs two equal series of 2 or more")
    rx, ry = _ranks(list(x)), _ranks(list(y))
    mx, my = statistics.mean(rx), statistics.mean(ry)
    sxy = sum((a - mx) * (b - my) for a, b in zip(rx, ry))
    sx = math.sqrt(sum((a - mx) ** 2 for a in rx))
    sy = math.sqrt(sum((b - my) ** 2 for b in ry))
    return None if sx == 0 or sy == 0 else sxy / (sx * sy)


def centred(rows: list, key: str) -> List[float]:
    """Each row's `key` minus the mean of its decision's rows."""
    means: Dict[str, float] = {}
    for d in {r["decision"] for r in rows}:
        means[d] = statistics.mean(float(r[key]) for r in rows if r["decision"] == d)
    return [float(r[key]) - means[r["decision"]] for r in rows]


def _rhos(rows: list, centre: bool = True) -> tuple:
    f = (lambda k: centred(rows, k)) if centre else (lambda k: [float(r[k]) for r in rows])
    y = f("outcome")
    return spearman(f("core"), y), spearman(f("simple"), y)


def backtest_stats(rows: list, seed: int, n_boot: int) -> dict:
    """rows: [{"decision", "manager", "core", "simple", "outcome"}]. The
    pre-registered statistics: the centred pooled Spearman of each score,
    a decision-cluster bootstrap (n_boot resamples of the decisions, with
    replacement, numpy's default_rng(seed); EP1: the project draws only from
    numpy, test_title_odds) for each and their paired difference;
    the same without the newest decision; the uncentred pooled rho."""
    decs = sorted({r["decision"] for r in rows})
    by = {d: [r for r in rows if r["decision"] == d] for d in decs}
    core, simple = _rhos(rows)
    rng = np.random.default_rng(seed)
    bc, bs, bd = [], [], []
    for _ in range(int(n_boot)):
        pick = [decs[int(i)] for i in rng.integers(0, len(decs), size=len(decs))]
        rs = []
        for i, d in enumerate(pick):                     # each draw its own cluster (a repeat is a new one)
            rs += [dict(r, decision=f"{d}#{i}") for r in by[d]]
        c, s = _rhos(rs)
        if c is None or s is None:
            continue
        bc.append(c)
        bs.append(s)
        bd.append(c - s)

    def ci(v):
        v = sorted(v)
        return [v[int(0.025 * (len(v) - 1))], v[int(math.ceil(0.975 * (len(v) - 1)))]] if v else [None, None]
    full = [r for r in rows if r["decision"] != decs[-1]]
    c2, s2 = _rhos(full) if len(full) >= 2 else (None, None)
    cu, su = _rhos(rows, centre=False)
    return {"n": len(rows), "decisions": decs, "seed": int(seed), "n_boot": int(n_boot), "kept_draws": len(bd),
            "core": {"rho": core, "ci": ci(bc)}, "simple": {"rho": simple, "ci": ci(bs)},
            "difference": {"rho": (core - simple) if (core is not None and simple is not None) else None,
                           "ci": ci(bd)},
            "ship": bool(core is not None and simple is not None and core >= simple),
            "without_newest": {"decisions": decs[:-1], "n": len(full), "core": c2, "simple": s2},
            "uncentred": {"core": cu, "simple": su}}


def anchors_from(raws: Sequence[float]) -> list:
    """PREREG: the 10th percentile -> 50, the median -> 70, the 90th -> 90
    (rounded to 0.1), from the back-test's Keeper Core values."""
    v = sorted(float(x) for x in raws)

    def q(p):
        k = (len(v) - 1) * p
        lo, hi = math.floor(k), math.ceil(k)
        return v[lo] + (v[hi] - v[lo]) * (k - lo)
    return [[round(q(0.10), 1), 50], [round(q(0.50), 1), 70], [round(q(0.90), 1), 90]]
