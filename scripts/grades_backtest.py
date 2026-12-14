#!/usr/bin/env python3
"""
grades_backtest.py -- G0's back-test: grade every graded draft pick, every
manager's graded draft and every past trade side on the real data
(modules/grades), and write a readable report for Nick.

    python scripts/grades_backtest.py                       report in _to_delete\\g0\\
    python scripts/grades_backtest.py --out _to_delete\\g0b  another scratch folder

READ ONLY: it reads the league log, the drafts, the trades, the standings
and draft_values' file, and writes only into --out, which must be inside
_to_delete\\ (league data stays on this machine; the report is for Nick).
Prints counts and letter distributions only, no names.

The report also carries the checks the reviewer reads: the sensitivity of
the letters to the weights (keeper credit, money), the players part against
Trade of the Year's PAR (AWARDS_PAST.json) where both exist, and Vs
projection on 2026-27 so far (a smoke check: no season is graded on it yet).
"""
from __future__ import annotations

import argparse
import copy
import json
import math
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

SENSITIVITY = (("keeper_credit_points", 0), ("keeper_credit_points", 250), ("keeper_credit_points", 1000),
               ("money_points_per_dollar", 0), ("money_points_per_dollar", 2))


def _fmt(v: float) -> str:
    from modules.grades import signed
    return signed(v)


def run(root: Path, cfg: dict) -> dict:
    from modules import grades as G
    ctx = G.Context(root, cfg)
    picks, mgr = ctx.draft_grades()
    trades = ctx.trade_grades(picks)
    return {"ctx": ctx, "picks": picks, "managers": mgr, "trades": trades}


def regrade(ctx, cfg: dict) -> dict:
    """The same data under other weights (pure: re-reads nothing heavy)."""
    from modules import grades as G
    ctx.rules = G.rules(cfg)
    ctx.cfg = cfg
    picks, mgr = ctx.draft_grades()
    return {"picks": picks, "managers": mgr, "trades": ctx.trade_grades(picks)}


def letters_of(res: dict) -> dict:
    out = {("pick", p["season"], p["slot"]): p["letter"] for p in res["picks"]}
    out.update({("draft", m["season"], m["manager"]): m["letter"] for m in res["managers"]})
    out.update({("side", t["season"], t["first"], t["a"], t["b"], s): v["letter"]
                for t in res["trades"] for s, v in t["sides"].items()})
    return out


def ordinal(n: float) -> str:
    from modules.trade_picks import ordinal as o
    return o(int(round(n)))


def tier(letter: str) -> str:
    return letter[0]


def toy_check(root: Path, trades: list) -> dict:
    """The players part against Trade of the Year's players PAR (the awards'
    top rows per season): does the side that won on points win on PAR?"""
    p = root / "data" / "historical" / "AWARDS_PAST.json"
    blob = json.loads(p.read_text(encoding="utf-8"))
    agree, disagree, compared = 0, [], 0
    by = {(t["season"], t["first"], frozenset((t["a"], t["b"]))): t for t in trades}
    for s, v in blob["seasons"].items():
        for r in ((v.get("awards") or {}).get("trade") or {}).get("top") or []:
            ms = list((r.get("sides") or {}).keys())
            if len(ms) != 2:
                continue
            t = by.get((s, str(r.get("date")), frozenset(ms)))
            if t is None:
                continue
            compared += 1
            a, b = ms
            par = r["sides"][a]["players_par"] - r["sides"][b]["players_par"]
            pts = t["sides"][a]["points_in"] - t["sides"][a]["points_out"]
            if (par > 0) == (pts > 0) or abs(par) < 1e-9 or abs(pts) < 1e-9:
                agree += 1
            else:
                disagree.append({"season": s, "date": t["first"], "par_gap": round(par, 1), "points_gap": round(pts, 1)})
    return {"compared": compared, "agree": agree, "disagree": disagree}


def report(res: dict, sens: list, toy: dict, proj: dict, cfg_g: dict) -> str:
    L = []
    w = cfg_g["trade_weights"]
    L.append("# G0 back-test: trade and draft grades (for Nick; stays on this machine)\n")
    L.append("Weights: keeper credit {} points; trade season points x{}, picks x{}, money {} point(s) per dollar. "
             "Letters by percentile against the league's own history: {}.\n".format(
                 cfg_g["keeper_credit_points"], w["season_points"], w["picks"], w["money_points_per_dollar"],
                 ", ".join(f"{a} {b}+" for a, b in cfg_g["letters"])))
    # ---- drafts
    L.append("## Drafts\n")
    for s in sorted({p["season"] for p in res["picks"]}):
        L.append(f"### {s}\n")
        for m in sorted((x for x in res["managers"] if x["season"] == s), key=lambda x: -x["pct"]):
            L.append(f"- **{m['letter']}** {m['manager']}: {m['line']}  ")
            L.append(f"  chips: {' | '.join(c['text'] for c in m['chips'])} (z {m['z']:.2f}, {ordinal(m['pct'])} percentile)")
        ps = [p for p in res["picks"] if p["season"] == s]
        L.append("")
        L.append("| Pick | Player | Manager | Grade | Points | Games | Expected | Vs slot | Kept next season | Value |")
        L.append("|---|---|---|---|---|---|---|---|---|---|")
        for p in sorted(ps, key=lambda p: p["pick_number"]):
            kept = ("pending" if p["kept"] is None else
                    f"Kept by {p['kept_by']} (round {p['keeper_round']})" if p["kept"] else "No")
            L.append(f"| {p['slot']} | {p['player']} | {p['manager']} | {p['letter']} | {p['points']:,.0f} | {p['games']} | "
                     f"{p['expected']:,.0f} | {p['vs_slot']*100:+.0f}% | {kept} | {_fmt(p['value'])} |")
        best = sorted(ps, key=lambda p: -p["value"])[:3]
        worst = sorted(ps, key=lambda p: p["value"])[:3]
        L.append("")
        L.append("Best: " + "; ".join(f"{p['player']} {p['slot']} ({p['letter']}, {_fmt(p['value'])})" for p in best))
        L.append("Worst: " + "; ".join(f"{p['player']} {p['slot']} ({p['letter']}, {_fmt(p['value'])})" for p in worst))
        L.append("")
    # ---- trades
    L.append("## Trades\n")
    for s in sorted({t["season"] for t in res["trades"]}):
        L.append(f"### {s}\n")
        for t in sorted((x for x in res["trades"] if x["season"] == s), key=lambda x: x["first"]):
            L.append(f"**{t['first']}** ({t['date']}): {t['a']} ⇄ {t['b']}  ")
            for m in (t["a"], t["b"]):
                v = t["sides"][m]
                got = ", ".join(v["got"] + v["picks_got"]) or "nothing"
                L.append(f"- **{v['letter']}** {m} got {got}. {v['line']}  ")
                L.append(f"  chips: {' | '.join(c['text'] for c in v['chips'])} = {_fmt(v['value'])} ({ordinal(v['pct'])} percentile)")
            L.append("")
    # ---- distributions
    L.append("## Letter distributions\n")
    for name, xs in (("Picks", [p["letter"] for p in res["picks"]]),
                     ("Manager drafts", [m["letter"] for m in res["managers"]]),
                     ("Trade sides", [v["letter"] for t in res["trades"] for v in t["sides"].values()])):
        c = Counter(xs)
        L.append(f"- {name} ({len(xs)}): " + ", ".join(f"{a} {c[a]}" for a, _ in cfg_g["letters"] if c[a]))
    L.append("\n## Sensitivity (letters that change, and letter tiers A/B/C/D/F that change)\n")
    for row in sens:
        L.append(f"- {row['key']} = {row['value']}: {row['changed']} of {row['n']} letters change, "
                 f"{row['tier_changed']} change tier")
    L.append("\n## The players part against Trade of the Year (PAR)\n")
    L.append(f"{toy['compared']} trades compared (the awards keep each season's top rows): the side ahead on points is "
             f"ahead on PAR in {toy['agree']}.")
    for d in toy["disagree"]:
        L.append(f"- {d['season']} {d['date']}: PAR gap {d['par_gap']}, points gap {d['points_gap']}")
    L.append("\n## Vs projection, 2026-27 so far (a smoke check, not a grade)\n")
    L.append(json.dumps(proj))
    return "\n".join(L) + "\n"


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--out", default=str(Path("_to_delete") / "g0"))
    a = ap.parse_args(argv)
    out = (ROOT / a.out).resolve()
    if (ROOT / "_to_delete").resolve() not in out.parents and out != (ROOT / "_to_delete").resolve():
        print(f"--out must be inside _to_delete (league data stays in scratch): {out}")
        return 2
    from modules.data_loader import _LEAGUE_CONFIG
    from modules import grades as G
    cfg = copy.deepcopy(_LEAGUE_CONFIG)
    res = run(ROOT, cfg)
    ctx = res["ctx"]
    base = letters_of(res)
    sens = []
    for key, val in SENSITIVITY:
        c2 = copy.deepcopy(cfg)
        if key == "keeper_credit_points":
            c2["grades"][key] = val
        else:
            c2["grades"]["trade_weights"][key] = val
        r2 = letters_of(regrade(ctx, c2))
        changed = sum(1 for k in base if base[k] != r2[k])
        tiers = sum(1 for k in base if tier(base[k]) != tier(r2[k]))
        sens.append({"key": key, "value": val, "n": len(base), "changed": changed, "tier_changed": tiers})
    ctx.rules, ctx.cfg = G.rules(cfg), cfg
    toy = toy_check(ROOT, res["trades"])
    # Vs projection on 2026-27 so far: every drafted (and kept) player of the current draft
    proj = {"season": ctx.current, "note": "points so far vs the preseason total pro-rated to his team's games "
                                           "over the whole regular season: a smoke check only"}
    fn = ctx.projection(ctx.current)
    if fn is None:
        proj["result"] = "no preseason snapshot named for this season"
    else:
        vals = [fn(p["player_name"]) for p in ctx.inputs.picks.get(ctx.current, [])]
        got = [v for v in vals if v is not None]
        proj.update({"players": len(vals), "with_value": len(got),
                     "median_projected": round(sorted(v["projected"] for v in got)[len(got) // 2], 1) if got else None})
    out.mkdir(parents=True, exist_ok=True)
    text = report(res, sens, toy, proj, ctx.rules)
    (out / "G0_BACKTEST_REPORT.md").write_text(text, encoding="utf-8", newline="\n")
    blob = {"picks": res["picks"], "managers": res["managers"], "trades": res["trades"], "sensitivity": sens,
            "toy_check": toy, "projection": proj}
    (out / "G0_BACKTEST.json").write_text(json.dumps(blob, indent=1, ensure_ascii=False, default=str) + "\n",
                                          encoding="utf-8", newline="\n")
    # counts only on screen
    print(f"picks {len(res['picks'])} in drafts {sorted({p['season'] for p in res['picks']})}; "
          f"manager drafts {len(res['managers'])}; trades {len(res['trades'])} ({2 * len(res['trades'])} sides)")
    for name, xs in (("picks", [p["letter"] for p in res["picks"]]),
                     ("manager drafts", [m["letter"] for m in res["managers"]]),
                     ("trade sides", [v["letter"] for t in res["trades"] for v in t["sides"].values()])):
        c = Counter(xs)
        print(f"  {name}: " + ", ".join(f"{a} {c[a]}" for a, _ in ctx.rules["letters"] if c[a]))
    for row in sens:
        print(f"  sensitivity {row['key']}={row['value']}: {row['changed']}/{row['n']} letters, {row['tier_changed']} tiers")
    print(f"  Trade of the Year check: {toy['agree']}/{toy['compared']} agree on the players part's sign")
    print(f"  vs projection {proj.get('season')}: {proj.get('with_value')}/{proj.get('players')} players with a value")
    print(f"report: {(out / 'G0_BACKTEST_REPORT.md').relative_to(ROOT)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
