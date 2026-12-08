"""
backtest_minutes_ovr.py -- 4a5's pre-registered back-test: minutes in OVR
(claude/HANDOFF_4A5_MINUTES_IN_OVR_2026-12-08.md s.2; the pre-registration
_to_delete/4a5/PREREG.md, sha256 in claude/4A5_RESULT_2026-12-08.md).

    python scripts/backtest_minutes_ovr.py [--out _to_delete\\4a5\\gate_rerun.json]

Read-only. Needs basketball-reference's pages in data/.cache/ (local only, on
Nick's machine: bbref_totals_<season>.html 2014-15..2022-23 and
bbref_per_game_<season>.html 2023-24..2024-25), which carry each season's
minutes (MP) and ages; a missing page RAISES naming it. Nothing is fetched.

WHAT IT DOES (4a4's OVR gate, rebuilt: 4a4's scratch scripts are gone)
  cells    each league-log season 2017-18..2025-26 at week 2, mid and the
           deadline point (and the season's end for target B); the rostered
           players (keeper_history snapshot); this season so far from the log.
  A        rest-of-season FPPG per game played (NBA season minus the log to
           date when rostered every logged day, else logged games after the
           day; < 5 games dropped): 1,516 rows.
  B        next season's FPPG (NBA_SEASONS, every game, >= 10 games), estimate
           at the season's end on the NBA season; rows with a logged game: 464.
  shipped  modules/skill.estimate with ratings.skill + ratings.skill.ovr, the
           aging curve fitted point in time (pairs before the season).
  M1 / M2  the history per minute: RATE (fantasy points per minute, age-moved,
           recency x minutes) x ROLE (minutes per game, recency r_m); M2 adds
           this season's minutes per game to ROLE with weight c_m per game (B
           only: no past season has in-season minutes). r_m = 0.6, c_m = 0 is
           the shipped model exactly (checked: it RAISES past 1e-9).
           Grid r_m {0.6, 0.3, 0.1} x c_m {0, 0.5, 1}, leave-one-season-out.
  pass     on both targets: MAE below the shipped model's with the bootstrap
           95% interval (players within cells, 2,000, seed 4505) below 0, and
           Spearman no worse by more than 0.01.
The 12-08 result: FAIL (A -0.029 [-0.062, +0.005]; M2 B -0.027 [-0.056, +0.003]).
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

MP_SEASONS = {**{s: "totals" for s in ("2014-15", "2015-16", "2016-17", "2017-18", "2018-19", "2019-20",
                                       "2020-21", "2021-22", "2022-23")},
              "2023-24": "per_game", "2024-25": "per_game"}
RM, CM = (0.6, 0.3, 0.1), (0.0, 0.5, 1.0)
SHIPPED = (0.6, 0.0)


class BacktestError(RuntimeError):
    pass


# ---------------------------------------------------------------------------
# minutes and ages from the local basketball-reference cache
# ---------------------------------------------------------------------------

def _page_rows(doc: str, per_game: bool) -> list:
    from modules import nba_seasons_bbref as B
    tid = "per_game_stats" if per_game else "totals_stats"
    m = re.search(r'<table[^>]+id="' + tid + r'".*?</table>', doc, re.S)
    if not m:
        raise BacktestError(f"no {tid} table")
    by, order = {}, []
    for row in re.findall(r"<tr[^>]*>(.*?)</tr>", m.group(0), re.S):
        idm = re.search(r'data-append-csv="([^"]+)"', row)
        name = B._cell(row, ("name_display", "player"))
        if not idm or not name or name in ("Player", "League Average"):
            continue
        rec = {"bbref_id": idm.group(1), "name": name.rstrip("*").strip(),
               "team": B._cell(row, ("team_name_abbr", "team_id")) or "", "g": B._cell(row, ("games", "g")),
               "mp": B._cell(row, ("mp_per_g",) if per_game else ("mp",)), "age": B._cell(row, ("age",))}
        if rec["bbref_id"] not in by:
            order.append(rec["bbref_id"])
        by.setdefault(rec["bbref_id"], []).append(rec)
    out = []
    for bid in order:
        rs = by[bid]
        tot = [r for r in rs if B.TOTAL_ROW.match(r["team"])]
        if len(rs) > 1 and len(tot) != 1:
            continue
        r = tot[0] if tot else rs[0]
        try:
            g, mp = int(r["g"]), float(r["mp"])
        except (TypeError, ValueError):
            continue
        out.append({"bbref_id": bid, "name": r["name"], "gp": g, "mp": mp * g if per_game else mp,
                    "age": int(r["age"]) if (r["age"] or "").isdigit() else None})
    return out


def minutes_and_ages(root, blob) -> tuple:
    """({Yahoo id: {season: MP}}, {Yahoo id: {season: age}}, {season: coverage}),
    matched with nba_seasons_bbref's matcher; a season whose games disagree with
    NBA_SEASONS.json is left without minutes."""
    from modules import nba_seasons_bbref as B
    idx = B.build_index(B.yahoo_names(root, [blob]))
    mp, ages, rep = {}, {}, {}
    for s, kind in MP_SEASONS.items():
        page = Path(root) / "data" / ".cache" / f"bbref_{kind}_{s}.html"
        if not page.is_file():
            raise BacktestError(f"{page} is missing: the back-test reads basketball-reference's cached pages "
                                "(local only, on Nick's machine); nothing is fetched")
        rows = _page_rows(page.read_text(encoding="utf-8"), kind == "per_game")
        matched, _u, _a = B.match([{"name": r["name"], "bbref_id": r["bbref_id"], "gp": r["gp"]} for r in rows], idx)
        by = {r["bbref_id"]: r for r in rows}
        stored = disagree = 0
        for pid, r in matched.items():
            e = (blob["players"].get(pid) or {}).get("seasons", {}).get(s)
            if e is None:
                continue
            x = by[r["bbref_id"]]
            if int(e["gp"]) != x["gp"]:
                disagree += 1
                continue
            mp.setdefault(pid, {})[s] = round(x["mp"], 1)
            if x["age"] is not None:
                ages.setdefault(pid, {})[s] = x["age"]
            stored += 1
        played = sum(1 for p in blob["players"].values() if int((p["seasons"].get(s) or {}).get("gp") or 0) > 0)
        rep[s] = {"source": kind, "played": played, "with_minutes": stored, "games_disagree": disagree}
    return mp, ages, rep


# ---------------------------------------------------------------------------
# the cells
# ---------------------------------------------------------------------------

def build_cells(root, blob, values, ages) -> list:
    from modules import keeper_history as kh, keepability_v3 as M, draft_ovr as DO, nba_prior as NP
    inputs = kh.Inputs.load(root)
    lp = M.level_config(M.load_params())
    frac = DO.deadline_fraction(root)
    held = json.loads((Path(root) / kh.AGES_FILE).read_text(encoding="utf-8"))["seasons"]
    bb_ages = kh.load_ages(sorted(held), root)

    def age_of(pid, name, season):
        d = ages.get(pid) if pid else None
        if d:
            s0, a0 = sorted(d.items())[0]
            return a0 + NP.season_year(season) - NP.season_year(s0)
        try:
            return kh.age_for(bb_ages, season, name)[0]
        except (kh.AgeNotFound, KeyError):
            return None

    def fp(e):
        return sum(float(e["stats"][k]) * float(v) for k, v in values.items())

    cells = []
    for season in sorted(s for s in inputs.log if s >= "2017-18"):
        rows = inputs.log[season]
        idx = NP.Index(blob, NP.ids_from_rows(rows))
        pts = {"week2": kh.as_of_point(rows, season, "week2")[1], "mid": kh.as_of_point(rows, season, "mid")[1],
               "deadline": DO.points_of(rows, frac)[1], "end": kh.as_of_point(rows, season, "end")[1]}
        by_p = {}
        for r in rows:
            by_p.setdefault(r["player_name"], []).append(r)
        days = sorted({r["date"] for r in rows})
        for point, D in pts.items():
            snap = kh.snapshot(inputs, kh.next_season(season), "end", ages=None, check=False, labels=False, as_of=D)
            ndays = sum(1 for d in days if d <= D)
            out = []
            for c in snap.candidates:
                pid, _how = idx.resolve(c.player)
                r = {"player": c.player, "pid": pid, "g": c.games, "F": c.fppg,
                     "L": float(M.level_of(c, lp)[0]), "age": age_of(pid, c.player, season)}
                seasons = ((blob["players"].get(pid) or {}).get("seasons") or {}) if pid else {}
                e = seasons.get(season)
                after = [x for x in by_p[c.player] if x["date"] > D and kh.appeared(x)]
                if c.days_rostered == ndays and e is not None and int(e["gp"]) >= c.games:
                    done = sum(x["fantasy_points"] for x in by_p[c.player] if x["date"] <= D and kh.appeared(x))
                    n = int(e["gp"]) - c.games
                    r["A"], r["nA"] = ((fp(e) - done) / n if n > 0 else None), n
                else:
                    r["A"], r["nA"] = (sum(x["fantasy_points"] for x in after) / len(after) if after else None), len(after)
                nxt = seasons.get(kh.next_season(season))
                r["B"] = fp(nxt) / int(nxt["gp"]) if nxt and int(nxt["gp"]) >= 10 else None
                if e is not None and int(e["gp"]) > 0:
                    r["season_gp"], r["season_fppg"] = int(e["gp"]), fp(e) / int(e["gp"])
                out.append(r)
            cells.append({"season": season, "point": point, "as_of": D, "rows": out})
    return cells


# ---------------------------------------------------------------------------
# the estimates
# ---------------------------------------------------------------------------

class Model:
    def __init__(self, root, blob, values, mp, ages):
        from modules import nba_drafts as ND, ratings, skill as SK, nba_prior as NP
        self.SK, self.NP = SK, NP
        self.P, self.values, self.mp, self.ages = blob["players"], values, mp, ages
        self.drafts = ND.load(str(root))
        self.sc0 = ratings.skill_config(ratings.config(), "ovr")
        self._ctx, self._sc = {}, {}

    def _age(self, pid, season):
        d = self.ages.get(pid)
        if not d:
            return None
        s0, a0 = sorted(d.items())[0]
        return a0 + self.NP.season_year(season) - self.NP.season_year(s0)

    def sc(self, season):
        """ratings.skill (ovr's weights) with the aging curve fitted point in time."""
        if season not in self._sc:
            allS = {x for e in self.P.values() for x in e["seasons"]}
            pairs = self.SK.age_pairs(self.P, self.values, self._age, seasons=[s for s in allS if s < season])
            self._sc[season] = dict(self.sc0, age_curve=self.SK.fit_age_curve(pairs))
        return self._sc[season]

    def ctx(self, season):
        if season not in self._ctx:
            SK = self.SK
            sc = self.sc(season)
            self._ctx[season] = (SK.baseline_table(self.P, self.values, season, sc),
                                 SK.fit_rookie_curve(SK.rookie_rows(self.P, self.drafts, self.values), season, sc))
        return self._ctx[season]

    def pick(self, pid):
        d = (self.drafts.get("players") or {}).get(pid) if pid else None
        return None if d is None else int(d["pick"])

    def estimate(self, r, season, g, F, r_m=0.6, c_m=0.0, mpg_now=None, force_minutes=False) -> tuple:
        """(E, how). The shipped estimate, or with the history per minute."""
        SK = self.SK
        sc = self.sc(season)
        base, rc = self.ctx(season)
        e = self.P.get(r["pid"]) if r["pid"] else None
        out = SK.estimate(e, season, r["age"], g, F, self.values, sc, base, rc, self.pick(r["pid"]))
        if ((r_m, c_m) == SHIPPED and not force_minutes) or out["kind"] != "history":
            return out["E"], "shipped"
        h = out["hist"]
        mpd = self.mp.get(r["pid"]) or {}
        S = SK.season_year(season)
        num = den = role_mp = role_g = 0.0
        for (s, gp, _f, _af, _w) in h["used"]:
            if mpd.get(s, 0) <= 0:
                return out["E"], "shipped (no minutes on file)"
            back = S - SK.season_year(s)
            x = e["seasons"][s]
            af = 1.0 if r["age"] is None else SK.age_move(r["age"] - back, r["age"], sc["age_curve"])
            rec = float(sc["recency"]) ** (back - 1)
            num += rec * SK.fppg(x, self.values) * int(x["gp"]) * af
            den += rec * mpd[s]
            v = r_m ** (back - 1)
            role_mp += v * mpd[s]
            role_g += v * int(x["gp"])
        role = role_mp / role_g
        if c_m and g and mpg_now:
            role = (role_g * role + c_m * g * mpg_now) / (role_g + c_m * g)
        H = num / den * role
        ex = min(max(h["experience"], 1), int(sc["baseline"]["max_experience"]))
        k = float(sc["k_history"])
        Pp = (h["n"] * H + k * base[ex]) / (h["n"] + k)
        W, c = h["n"] + k, float(sc["this_season_weight"])
        gg = int(g or 0)
        return ((W * Pp + c * gg * float(F)) / (W + c * gg) if (gg and F is not None) else Pp), "minutes"


# ---------------------------------------------------------------------------
# scoring
# ---------------------------------------------------------------------------

def _rank(a):
    a = np.asarray(a, float)
    o = np.argsort(a, kind="mergesort")
    s = a[o]
    r = np.empty(len(a))
    i = 0
    while i < len(a):
        j = i
        while j + 1 < len(a) and s[j + 1] == s[i]:
            j += 1
        r[o[i:j + 1]] = (i + j) / 2.0 + 1
        i = j + 1
    return r


def spearman(x, y) -> float:
    return float(np.corrcoef(_rank(x), _rank(y))[0, 1])


def score(x, ys, keys) -> tuple:
    """(MAE pooled over rows, Spearman mean over cells)."""
    sp = [spearman(x[[i for i, k in enumerate(keys) if k == kk]], ys[[i for i, k in enumerate(keys) if k == kk]])
          for kk in sorted(set(keys))]
    return float(np.mean(np.abs(x - ys))), float(np.mean(sp))


def boot_diff(xa, xb, ys, keys, n=2000, seed=4505) -> tuple:
    """(MAE(a) - MAE(b), 2.5%, 97.5%): players resampled within cells."""
    rng = np.random.default_rng(seed)
    d = np.abs(xa - ys) - np.abs(xb - ys)
    groups = {}
    for i, k in enumerate(keys):
        groups.setdefault(k, []).append(i)
    gl = [np.array(v) for _, v in sorted(groups.items())]
    stats = [d[np.concatenate([g[rng.integers(0, len(g), len(g))] for g in gl])].mean() for _ in range(n)]
    return float(d.mean()), float(np.percentile(stats, 2.5)), float(np.percentile(stats, 97.5))


def loso(grid, ys, keys, allowed) -> tuple:
    seasons = sorted({k[0] for k in keys})
    x, chosen = np.empty(len(ys)), {}
    for s in seasons:
        tr = np.array([k[0] != s for k in keys])
        best = min(allowed, key=lambda p: (round(float(np.mean(np.abs(grid[p][tr] - ys[tr]))), 9), p != SHIPPED))
        chosen[s] = list(best)
        x[~tr] = grid[best][~tr]
    return x, chosen


def run(root=ROOT) -> dict:
    from modules import nba_seasons as NS
    blob = NS.load(str(root))
    values = NS.stat_values(str(root))
    mp, ages, cov = minutes_and_ages(root, blob)
    cells = build_cells(root, blob, values, ages)
    m = Model(root, blob, values, mp, ages)
    A = [(c, r, r["A"]) for c in cells if c["point"] != "end" for r in c["rows"] if r["A"] is not None and r["nA"] >= 5]
    B = [(c, r, r["B"]) for c in cells if c["point"] == "end" and c["season"] < "2025-26" for r in c["rows"]
         if r["B"] is not None and r["g"] > 0]

    def xB(c, r, rm, cm, force=False):
        S, mpd = c["season"], m.mp.get(r["pid"]) or {}
        mpg = mpd[S] / r["season_gp"] if (S in mpd and r.get("season_gp")) else None
        return m.estimate(r, S, r.get("season_gp") or 0, r.get("season_fppg"), rm, cm, mpg, force)[0]

    # the nesting check: the per-minute path at the shipped point IS the shipped model
    worst = max(abs(m.estimate(r, c["season"], r["g"], r["F"])[0]
                    - m.estimate(r, c["season"], r["g"], r["F"], force_minutes=True)[0]) for c, r, _ in A)
    if worst > 1e-9:
        raise BacktestError(f"the per-minute path at r_m 0.6, c_m 0 differs from the shipped model by {worst}")
    gA = {(rm, 0.0): np.array([m.estimate(r, c["season"], r["g"], r["F"], rm)[0] for c, r, _ in A]) for rm in RM}
    gB = {(rm, cm): np.array([xB(c, r, rm, cm) for c, r, _ in B]) for rm in RM for cm in CM}
    yA, kA = np.array([y for *_, y in A]), [(c["season"], c["point"]) for c, _, _ in A]
    yB, kB = np.array([y for *_, y in B]), [(c["season"], c["point"]) for c, _, _ in B]
    base = {"FPPG so far": (np.array([r["F"] or 0.0 for _, r, _ in A]),
                            np.array([r.get("season_fppg") or 0.0 for _, r, _ in B])),
            "4a's L": (np.array([r["L"] for _, r, _ in A]), np.array([r["L"] for _, r, _ in B]))}
    res = {"rows": {"A": len(A), "B": len(B)}, "minutes_coverage": cov, "nesting_max_diff": worst,
           "shipped": {"A": score(gA[SHIPPED], yA, kA), "B": score(gB[SHIPPED], yB, kB)},
           "baselines": {n: {"A": score(a, yA, kA), "B": score(b, yB, kB)} for n, (a, b) in base.items()}}
    m1A, chA = loso(gA, yA, kA, [(rm, 0.0) for rm in RM])
    m1B, chB1 = loso(gB, yB, kB, [(rm, 0.0) for rm in RM])
    m2B, chB2 = loso(gB, yB, kB, [(rm, cm) for rm in RM for cm in CM])
    for name, xb, chb in (("M1", m1B, chB1), ("M2", m2B, chB2)):
        dA, dB = boot_diff(m1A, gA[SHIPPED], yA, kA), boot_diff(xb, gB[SHIPPED], yB, kB)
        sA, sB = score(m1A, yA, kA), score(xb, yB, kB)
        res[name] = {"A": sA, "B": sB, "dA": dA, "dB": dB, "chosen": {"A": chA, "B": chb},
                     "PASS": bool(dA[2] < 0 and dB[2] < 0 and sA[1] >= res["shipped"]["A"][1] - 0.01
                                  and sB[1] >= res["shipped"]["B"][1] - 0.01)}
    res["grid"] = {"A": {str(p): score(v, yA, kA) for p, v in gA.items()},
                   "B": {str(p): score(v, yB, kB) for p, v in gB.items()}}
    return res


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="4a5's pre-registered back-test of minutes in OVR (read-only)")
    ap.add_argument("--out", default=str(Path("_to_delete") / "4a5" / "gate_rerun.json"))
    a = ap.parse_args(argv)
    res = run(ROOT)
    out = Path(a.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(res, indent=1), encoding="utf-8")
    f = lambda t: f"MAE {t[0]:.3f}, Spearman {t[1]:.3f}"
    g = lambda d: f"{d[0]:+.3f} [{d[1]:+.3f}, {d[2]:+.3f}]"
    print(f"rows: A {res['rows']['A']}, B {res['rows']['B']}")
    print(f"shipped   A {f(res['shipped']['A'])}   B {f(res['shipped']['B'])}")
    for n, b in res["baselines"].items():
        print(f"{n:9} A {f(b['A'])}   B {f(b['B'])}")
    for n in ("M1", "M2"):
        r = res[n]
        print(f"{n}        A {f(r['A'])}   B {f(r['B'])}   vs shipped: A {g(r['dA'])}, B {g(r['dB'])}   "
              f"{'PASS' if r['PASS'] else 'FAIL'}")
    print(f"written {out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
