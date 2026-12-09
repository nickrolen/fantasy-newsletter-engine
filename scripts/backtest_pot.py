"""
backtest_pot.py -- POT's pre-registered gate, rebuilt as a committed harness (PG1;
claude/HANDOFF_PG1_POT_GATE_HARNESS_2026-12-09.md). 4a4's gate scripts went with
_to_delete\\4a4; this reproduces their published numbers (claude/PG1_RESULT_2026-12-09.md).

    python scripts/backtest_pot.py [--through-season 2026-27] [--out _to_delete\\pg1\\gate_rerun.json]

Read-only: it writes only --out (under _to_delete\\). Needs basketball-reference's
pages in data/.cache/ (local only, on Nick's machine; the ages the NBA aging curve
is fitted with -- backtest_minutes_ovr.minutes_and_ages); a missing page RAISES
naming it. Nothing is fetched: BBREF_AGES.json is read for the seasons it holds,
never extended.

THE GATE (4a4 s.2.6; 4A4_PROGRESS s.3.5; 4A_RESULT s.4 for the machinery)
  rows     the keeper decisions 2021-22 .. (keeper_history), each manager's roster at
           the `end` as-of point of the season before the decision (S), labelled
           with who he kept; K = the keepers present.
  model    keepability v3's choose-K-of-N conditional logit with ITS fit and prior
           (keepability_v3.fit), ONE feature, leave-one-decision-out.
  metric   held-out log-likelihood, summed over decisions; top-6 hits per roster.
  shipped  POT as ratings._skill_of computes it (ratings.skill + ratings.skill.pot):
           V = E x m(age) [x (1 + w m(age+1)) / (1 + w), w = next_year_weight 0],
           E the NBA-history estimate at the season's end with his NBA season S as
           this season; m the NBA aging curve fitted POINT IN TIME (NBA_SEASONS
           pairs with t+1 <= S; ages from basketball-reference's cache).
  4a       4a's POT, the reference: V = L x m_l(age) x (1 + w m_l(age+1)), L
           keepability v3's level, m_l this league's own curve point in time (log
           seasons, 20+ games both, weight min(games), pairs with t+1 <= S; its
           2026-27 fold IS config ratings.pot.age_curve: the slow test checks it), w chosen
           leave-one-decision-out from {0, 0.5, 1}.
  pass     non-inferiority (4a4): shipped - 4a total held-out log-likelihood >= 0
           AND the bootstrap 95% interval's lower end >= -7 (MARGIN); 2,000
           resamples of the 24+ rosters, seed 2412.
  reported FPPG so far (4a's original bar; 0 for a candidate with no game, as 4a
           scored it), the same estimate on 4a's league-curve form (w chosen per fold),
           and the shipped POT with its next-year weight re-chosen per fold from
           {0, 0.5, 1} (it must nest the shipped number at next_year_weight: RAISES
           past 1e-9). A missing value takes the decision's mean (none today).
APRIL (--through-season S, the last finished season): every decision d >= 2021-22
with prev(d) <= S whose keepers are recorded; a decision whose keepers aren't
recorded yet (the next one, until the fall draft) is named, not scored. Each
decision's rows see no NBA season, draft or log season after its S.
Exit 0 PASS, 1 FAIL, 2 not run (the reason printed).
"""
from __future__ import annotations

import argparse
import json
import math
import sys
from pathlib import Path
from types import SimpleNamespace

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

FIRST_DECISION = "2021-22"
MARGIN = -7.0                     # 4a4's stated margin on the lower bound
W_GRID = (0.0, 0.5, 1.0)          # 4a's next-year weight, chosen leave-one-decision-out
LEAGUE_MIN_GAMES = 20             # 4a's league curve: 20+ games in both seasons
TOP_K = 6
BOOT_N, BOOT_SEED = 2000, 2412
PUBLISHED = {                     # 4A4_PROGRESS s.3.5 and 4A_RESULT s.4
    "shipped": {"ll": -92.8, "hits": 116},
    "4a": {"ll": -113.5, "hits": 110, "by_decision": {"2021-22": -22.95, "2022-23": -16.84, "2023-24": -18.39,
                                                    "2024-25": -14.97, "2025-26": -22.60, "2026-27": -17.79}},
    "fppg": {"ll": -148.4, "hits": 103},
    "estimate x league curve": {"ll": -98.4},
    "diff": (20.8, 4.5, 37.9),
}


class BacktestError(RuntimeError):
    pass


def season_year(s: str) -> int:
    return int(s[:4])


def label(y: int) -> str:
    return f"{y}-{(y + 1) % 100:02d}"


def prev(s: str) -> str:
    return label(season_year(s) - 1)


# ---------------------------------------------------------------------------
# the data
# ---------------------------------------------------------------------------

def decisions_through(inputs, through: str) -> tuple:
    """([decisions scored], [(decision, why not)]): every d from FIRST_DECISION with
    prev(d) <= through, its season in the log and its keepers recorded."""
    from modules import keeper_history as kh
    if through not in inputs.log:
        raise BacktestError(f"--through-season {through}: the league log has no such season "
                            f"(it has {sorted(inputs.log)[0]} .. {sorted(inputs.log)[-1]})")
    out, skipped = [], []
    d = FIRST_DECISION
    while season_year(prev(d)) <= season_year(through):
        try:
            kh.keepers_of(inputs, d)
            out.append(d)
        except KeyError as e:
            skipped.append((d, f"its keepers aren't recorded yet ({e.args[0]}): they're chosen at the draft"))
        d = label(season_year(d) + 1)
    return out, skipped


def bbref_ages(root, decisions) -> dict:
    """keeper_history's ages ({season: PlayerIndex}) for the seasons BBREF_AGES.json
    already holds -- never fetched, never written."""
    from modules import keeper_history as kh
    held = json.loads((Path(root) / kh.AGES_FILE).read_text(encoding="utf-8"))["seasons"]
    return kh.load_ages([s for s in kh.age_seasons(decisions) if s in held], root)


def cut_blob(blob: dict, through: str) -> dict:
    """NBA_SEASONS with no season after `through` (point in time)."""
    return {**blob, "players": {pid: {**e, "seasons": {s: x for s, x in (e.get("seasons") or {}).items()
                                                        if s <= through}}
                                for pid, e in blob["players"].items()}}


def cut_drafts(drafts: dict, through: str) -> dict:
    y = season_year(through)
    return {**drafts, "players": {pid: d for pid, d in (drafts.get("players") or {}).items() if int(d["year"]) <= y}}


def age_from(ages_by_pid: dict):
    def age(pid, season):
        d = ages_by_pid.get(pid)
        if not d:
            return None
        s0, a0 = sorted(d.items())[0]
        return a0 + season_year(season) - season_year(s0)
    return age


# ---------------------------------------------------------------------------
# the curves
# ---------------------------------------------------------------------------

def nba_curve(blob_S: dict, values: dict, age_of, S: str) -> dict:
    """The NBA aging curve as of the end of S: pairs with t+1 <= S."""
    from modules import skill as SK
    seasons = sorted({x for e in blob_S["players"].values() for x in e["seasons"] if x <= S})
    return SK.fit_age_curve(SK.age_pairs(blob_S["players"], values, age_of, seasons=seasons))


def league_lines(inputs) -> dict:
    """{season: {name: (games, FPPG)}} from the league log (appearances, bench included)."""
    from modules import keeper_history as kh
    out = {}
    for s, rows in inputs.log.items():
        by = {}
        for r in rows:
            if kh.appeared(r):
                by.setdefault(r["player_name"], []).append(r["fantasy_points"])
        out[s] = {n: (len(v), sum(v) / len(v)) for n, v in by.items()}
    return out


def league_curve(lines: dict, ages: dict, S: str, center: float = 27.0) -> dict:
    """4a's own curve as of the end of S: consecutive log seasons with t+1 <= S, 20+
    games in both, log(FPPG t+1 / FPPG t) on age at t, weight min(games), WLS
    (the recipe that reproduces config ratings.pot.age_curve exactly)."""
    from modules import keeper_history as kh
    pairs = []
    for t in sorted(lines):
        t1 = kh.next_season(t)
        if t1 not in lines or t1 > S:
            continue
        for n, (g0, f0) in lines[t].items():
            if n not in lines[t1]:
                continue
            g1, f1 = lines[t1][n]
            if g0 < LEAGUE_MIN_GAMES or g1 < LEAGUE_MIN_GAMES or f0 <= 0 or f1 <= 0:
                continue
            try:
                a = kh.age_for(ages, t, n)[0]
            except kh.AgeNotFound:
                continue
            pairs.append((a, math.log(f1 / f0), min(g0, g1)))
    if len(pairs) < 30:
        raise BacktestError(f"only {len(pairs)} league pairs through {S}: too few for 4a's curve")
    a = np.array([p[0] for p in pairs], float) - center
    y = np.array([p[1] for p in pairs], float)
    w = np.sqrt(np.array([p[2] for p in pairs], float))
    X = np.column_stack([np.ones_like(a), a, a * a])
    beta, *_ = np.linalg.lstsq(X * w[:, None], y * w, rcond=None)
    return {"center": center, "coef": [round(float(b), 6) for b in beta], "pairs": len(pairs)}


# ---------------------------------------------------------------------------
# the features, one decision at a time
# ---------------------------------------------------------------------------

def decision_rows(ctx, d: str, this_season: str = "nba", curve_rule: str = "pit") -> dict:
    """{"snap", "values": {feature: [value per candidate]}, "curves", "unplaced"} for decision d.
    Every input is cut at S = prev(d)."""
    from modules import keeper_history as kh, keepability_v3 as M, nba_prior as NP, ratings, skill as SK
    S = prev(d)
    snap = kh.snapshot(ctx.inputs, d, "end", ages=ctx.ages)
    blob_S = cut_blob(ctx.blob, S)
    hist = NP.History(blob_S, ctx.values, NP.ids_from_rows(ctx.inputs.log[S]))
    hist.drafts = cut_drafts(ctx.drafts, S)
    cfg = ratings.config()
    sc = ratings.skill_config(cfg, "pot")
    if curve_rule == "pit":
        curve = nba_curve(blob_S, ctx.values, ctx.age_of, S)
    elif curve_rule == "pit_before":
        curve = nba_curve(cut_blob(ctx.blob, prev(S)), ctx.values, ctx.age_of, prev(S))
    elif curve_rule == "config":
        curve = dict(sc["age_curve"])
    else:
        raise BacktestError(f"unknown curve rule {curve_rule!r}")
    sc = dict(sc, age_curve={"center": curve["center"], "coef": curve["coef"]})
    sco = dict(ratings.skill_config(cfg, "ovr"), age_curve=sc["age_curve"])
    sx = {"sc": sc, "sco": sco, "prov": int(cfg["skill"]["provisional_games"]),
          "base": SK.baseline_table(blob_S["players"], ctx.values, S, sc),
          "rc": SK.fit_rookie_curve(SK.rookie_rows(blob_S["players"], hist.drafts, ctx.values), S, sc),
          "scale": sc["scale"]["anchors"], "dur": sc["durability"]["anchors"]}
    lcurve = league_curve({s: v for s, v in ctx.lines.items() if s <= S}, ctx.ages, S)
    lp = M.level_config(ctx.params)
    tg = NP.team_games(S, sc)
    vals = {"shipped": [], "fppg": [], **{f"4a w={w:g}": [] for w in W_GRID},
            **{f"est x league w={w:g}": [] for w in W_GRID}, **{f"shipped w={w:g}": [] for w in W_GRID}}
    w_cfg = float(sc["next_year_weight"])
    unplaced, rows, worst = [], [], 0.0
    for c in snap.candidates:
        pid, how = hist.index.resolve(c.player)
        e = (blob_S["players"].get(pid) or {}).get("seasons", {}).get(S) if pid else None
        if this_season == "nba":
            g = int(e["gp"]) if e else 0
            f = SK.fppg(e, ctx.values) if (e and int(e["gp"]) > 0) else None
        elif this_season == "log":
            g, f = int(c.games or 0), c.fppg
        else:
            raise BacktestError(f"unknown this-season rule {this_season!r}")
        sk = ratings._skill_of(c.player, S, c.age, g, f, tg, hist, sx)
        V = sk["V"]
        if V is None:
            unplaced.append((c.player, sk["v_reason"]))
        vals["shipped"].append(V)
        L = float(M.level_of(c, lp)[0])
        for w in W_GRID:
            vals[f"4a w={w:g}"].append(ratings.pot_value(L, c.age, lcurve, w))
            E_ok = sk["E"] is not None and c.age is not None
            # reported: the same estimate on 4a's league-curve form (4a4: -98.4), and the
            # NBA curve's next-year weight re-chosen (4a4: 0 in every fold)
            vals[f"est x league w={w:g}"].append(sk["E"] * ratings.pot_value(1.0, c.age, lcurve, w) if E_ok else None)
            vw = (sk["E"] * SK.age_step(c.age, curve) * (1.0 + w * SK.age_step(c.age + 1, curve)) / (1.0 + w)
                  if E_ok else None)
            vals[f"shipped w={w:g}"].append(vw)
            if w == w_cfg and V is not None:
                worst = max(worst, abs(vw - V))
        vals["fppg"].append(c.fppg or 0.0)          # 4a's FPPG row: 0 for a candidate with no game
        rows.append({"manager": c.manager, "player": c.player, "kept_next": bool(c.kept_next), "age": c.age,
                     "nba": how, "g": g, "E": sk["E"], "V": V, "L": L})
    if w_cfg not in W_GRID or worst > 1e-9:
        raise BacktestError(f"the reported next-year-weight grid does not nest the shipped POT "
                            f"(next_year_weight {w_cfg}, largest difference {worst})")
    for k, v in vals.items():                       # a missing value: the decision's mean (PREREG 3)
        known = [x for x in v if x is not None]
        m = float(np.mean(known)) if known else 0.0
        vals[k] = [m if x is None else float(x) for x in v]
    return {"snap": snap, "values": vals, "rows": rows, "unplaced": unplaced,
            "curves": {"nba": curve, "league": lcurve}}


# ---------------------------------------------------------------------------
# the gate
# ---------------------------------------------------------------------------

def rosters_for(dec: dict, decisions, feature: str, drop_empty: bool = True):
    """keepability_v3.Rosters with one feature; labels (decision, manager, candidates)
    as fit_keepability_v3.top_k reads them."""
    from modules import keepability_v3 as M
    Xs, chosen, K, labels = [], [], [], []
    for d in decisions:
        snap, v = dec[d]["snap"], dec[d]["values"][feature]
        byi = {}
        for i, c in enumerate(snap.candidates):
            byi.setdefault(c.manager, []).append(i)
        for m in sorted(byi):
            idx = sorted(byi[m], key=lambda i: snap.candidates[i].player)
            cands = [snap.candidates[i] for i in idx]
            ch = np.array([c.kept_next for c in cands])
            if drop_empty and not ch.any():
                continue
            Xs.append(np.array([[v[i]] for i in idx], float))
            chosen.append(ch)
            K.append(int(ch.sum()))
            labels.append((d, m, cands))
    return M.Rosters(Xs, chosen, K, labels)


def top_k(ros, beta, k=TOP_K) -> list:
    """Per roster, the k highest scores, ties by name (fit_keepability_v3.top_k's rule)."""
    out = []
    for r, (_d, _m, cands) in enumerate(ros.labels):
        s = ros.X[r, :len(cands)] @ beta
        order = sorted(range(len(cands)), key=lambda i: (-s[i], cands[i].player))
        out.append([cands[i].player for i in order[:k]])
    return out


def lodo(dec: dict, decisions, feature: str) -> dict:
    """Leave one decision out: {held: {"beta", "ll", "ll_rosters", "managers", "hits", "train"}}."""
    return {held: lodo_one(dec, held, [d for d in decisions if d != held], feature) for held in decisions}


def lodo_choose(dec: dict, decisions, features: list) -> dict:
    """A feature chosen per fold from a grid (4a's w): each fold takes the grid point
    whose fit on ITS training decisions has the best log-likelihood (never looking
    at the held-out one); ties to the later grid point (the published 1)."""
    from modules import keepability_v3 as M
    out = {}
    for held in decisions:
        train = [d for d in decisions if d != held]
        best = max(features, key=lambda f: (round(M.fit(rosters_for(dec, train, f))["loglik"], 9), features.index(f)))
        r = lodo_one(dec, held, train, best)
        r["chosen"] = best
        out[held] = r
    return out


def lodo_one(dec, held, train, feature) -> dict:
    from modules import keepability_v3 as M
    if held in train:
        raise BacktestError("leave-one-decision-out leaked the held-out decision into its fit")
    beta = M.fit(rosters_for(dec, train, feature))["beta"]
    test = rosters_for(dec, [held], feature)
    llr = M.loglik(test, beta)
    tops = top_k(test, beta)
    keepers = dec[held]["snap"].keepers
    hits = sum(len(set(t) & set(keepers.get(m, []))) for t, (_d, m, _c) in zip(tops, test.labels))
    return {"beta": [float(b) for b in beta], "ll": float(llr.sum()), "ll_rosters": [float(x) for x in llr],
            "managers": [m for _d, m, _c in test.labels], "hits": hits, "train": train}


def total(res: dict) -> tuple:
    return float(sum(r["ll"] for r in res.values())), int(sum(r["hits"] for r in res.values()))


def boot_diff(a: dict, b: dict, decisions, n=BOOT_N, seed=BOOT_SEED) -> tuple:
    """(sum of a - b, 2.5%, 97.5%): the rosters resampled with replacement."""
    da = np.concatenate([np.array(a[d]["ll_rosters"]) for d in decisions])
    db = np.concatenate([np.array(b[d]["ll_rosters"]) for d in decisions])
    if [m for d in decisions for m in a[d]["managers"]] != [m for d in decisions for m in b[d]["managers"]]:
        raise BacktestError("the two features scored different rosters")
    diff = da - db
    rng = np.random.default_rng(seed)
    stats = [diff[rng.integers(0, len(diff), len(diff))].sum() for _ in range(n)]
    return float(diff.sum()), float(np.percentile(stats, 2.5)), float(np.percentile(stats, 97.5))


def passes(diff: tuple, margin: float = MARGIN) -> bool:
    """The bar: the point estimate >= 0 and the interval's lower end >= margin."""
    return bool(diff[0] >= 0 and diff[1] >= margin)


def load(root=ROOT) -> SimpleNamespace:
    from modules import keeper_history as kh, keepability_v3 as M, nba_drafts as ND, nba_seasons as NS
    from scripts import backtest_minutes_ovr as BT
    inputs = kh.Inputs.load(root)
    blob = NS.load(str(root))
    values = NS.stat_values(str(root))
    _mp, ages_by_pid, _cov = BT.minutes_and_ages(root, blob)
    return SimpleNamespace(root=root, inputs=inputs, blob=blob, values=values, drafts=ND.load(str(root)),
                           age_of=age_from(ages_by_pid), lines=league_lines(inputs), params=M.load_params(),
                           ages=None)


def run(root=ROOT, through: str = None, this_season: str = "nba", curve_rule: str = "pit", ctx=None) -> dict:
    ctx = ctx or load(root)
    through = through or default_through(ctx.inputs)
    decisions, skipped = decisions_through(ctx.inputs, through)
    if len(decisions) < 3:
        raise BacktestError(f"only {len(decisions)} decisions with keepers through {through}")
    ctx.ages = bbref_ages(root, decisions)
    dec = {d: decision_rows(ctx, d, this_season, curve_rule) for d in decisions}
    shipped = lodo(dec, decisions, "shipped")
    a4 = lodo_choose(dec, decisions, [f"4a w={w:g}" for w in W_GRID])
    fp = lodo(dec, decisions, "fppg")
    lc = lodo_choose(dec, decisions, [f"est x league w={w:g}" for w in W_GRID])
    sw = lodo_choose(dec, decisions, [f"shipped w={w:g}" for w in W_GRID])
    d_ref = boot_diff(shipped, a4, decisions)
    d_fppg = boot_diff(shipped, fp, decisions)
    res = {"through_season": through, "decisions": decisions, "skipped": skipped,
           "this_season": this_season, "curve_rule": curve_rule,
           "rosters": sum(len(shipped[d]["ll_rosters"]) for d in decisions),
           "keepers": sum(sum(len(v) for v in dec[d]["snap"].keepers.values()) for d in decisions),
           "unplaced": {d: dec[d]["unplaced"] for d in decisions},
           "curves": {d: dec[d]["curves"] for d in decisions},
           "features": {"shipped": shipped, "4a": a4, "fppg": fp, "estimate x league curve": lc,
                        "shipped, w re-chosen": sw},
           "totals": {k: total(v) for k, v in (("shipped", shipped), ("4a", a4), ("fppg", fp),
                                               ("estimate x league curve", lc), ("shipped, w re-chosen", sw))},
           "published": PUBLISHED,
           "diff_vs_4a": d_ref, "diff_vs_fppg": d_fppg, "margin": MARGIN}
    res["PASS"] = passes(d_ref)
    return res


def default_through(inputs) -> str:
    """The last finished season whose next decision's keepers are recorded."""
    from modules import keeper_history as kh
    for s in sorted(inputs.log, reverse=True):
        try:
            kh.keepers_of(inputs, kh.next_season(s))
            return s
        except KeyError:
            continue
    raise BacktestError("no season in the log has its next decision's keepers recorded")


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="POT's pre-registered gate (PG1), read-only")
    ap.add_argument("--through-season", default=None,
                    help="the last finished season (default: the last whose next keepers are recorded)")
    ap.add_argument("--out", default=str(Path("_to_delete") / "pg1" / "gate_rerun.json"))
    a = ap.parse_args(argv)
    out = Path(a.out)
    if "_to_delete" not in out.parts:
        raise BacktestError(f"--out {out}: the gate writes only under _to_delete")
    try:
        res = run(ROOT, a.through_season)
    except BacktestError as e:
        print(f"POT gate: not run: {e}")
        return 2
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(res, indent=1, default=str), encoding="utf-8")
    F = res["features"]
    print(f"through {res['through_season']}: decisions {res['decisions'][0]} .. {res['decisions'][-1]} "
          f"({len(res['decisions'])}), {res['rosters']} rosters, {res['keepers']} keepers")
    for d, why in res["skipped"]:
        print(f"  not scored: {d}: {why}")
    print("held-out log-likelihood (top-6 hits); 4a and the reported rows show the w each fold chose")
    print("decision   shipped        4a's POT          FPPG (rep.)    est x league (rep.)  shipped, w re-chosen (rep.)")
    w_of = lambda r: r["chosen"].split("w=")[1]
    for d in res["decisions"]:
        e, sw = F["estimate x league curve"][d], F["shipped, w re-chosen"][d]
        print(f"{d}    {F['shipped'][d]['ll']:7.2f} ({F['shipped'][d]['hits']:2d})  "
              f"{F['4a'][d]['ll']:7.2f} ({F['4a'][d]['hits']:2d}) w={w_of(F['4a'][d]):3}  "
              f"{F['fppg'][d]['ll']:7.2f} ({F['fppg'][d]['hits']:2d})  "
              f"{e['ll']:7.2f} ({e['hits']:2d}) w={w_of(e):3}  {sw['ll']:7.2f} ({sw['hits']:2d}) w={w_of(sw)}")
    t = res["totals"]
    print(f"total      {t['shipped'][0]:7.1f} ({t['shipped'][1]})  {t['4a'][0]:7.1f} ({t['4a'][1]})        "
          f"{t['fppg'][0]:7.1f} ({t['fppg'][1]})  {t['estimate x league curve'][0]:7.1f} "
          f"({t['estimate x league curve'][1]})        {t['shipped, w re-chosen'][0]:7.1f} "
          f"({t['shipped, w re-chosen'][1]})")
    P = PUBLISHED
    print(f"4a4 published: shipped {P['shipped']['ll']} ({P['shipped']['hits']}), 4a {P['4a']['ll']} "
          f"({P['4a']['hits']}), FPPG {P['fppg']['ll']} ({P['fppg']['hits']}), est x league "
          f"{P['estimate x league curve']['ll']}; shipped - 4a +{P['diff'][0]} [+{P['diff'][1]}, +{P['diff'][2]}]")
    n_un = sum(len(v) for v in res["unplaced"].values())
    if n_un:
        print(f"  {n_un} candidate(s) without a shipped POT took the decision's mean (see --out)")
    g = lambda d: f"{d[0]:+.1f} [{d[1]:+.1f}, {d[2]:+.1f}]"
    print(f"shipped - FPPG (reported): {g(res['diff_vs_fppg'])}")
    print(f"shipped - 4a's POT: {g(res['diff_vs_4a'])}; bar: >= 0 with the lower end >= {MARGIN:g}")
    print(f"written {out}")
    print(f"POT gate: {'PASS' if res['PASS'] else 'FAIL'}")
    return 0 if res["PASS"] else 1


if __name__ == "__main__":
    sys.exit(main())
