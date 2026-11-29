"""
hub_v2/team_stats_parts.py -- Team > Stats' payload (TS1, 11-29; TS2 draws
the pages). Everything here is formatted: the page computes nothing
(invariant 5).

    build(all_stats, title_odds=None) -> {"teams": {(season, manager): part},
                                          "all": {(season, chip): part},
                                          "records": [...]}
        all_stats: {season: team_stats.season_stats(...)} (team_stats.
        all_seasons). title_odds: this season's {manager: {"pct", "spark"}}
        (title_odds(), from output/title_odds_history.jsonl), or None.

    A TEAM PART (one team, one season): {"v": 1, "season", "manager",
    "status", "chips": {chip: [row]}, "detail": {chip: {...}}, "weekly":
    [...], "notes": [...]}; a row is {"key", "label", "value", "rank",
    "avg", "better", "tip", "why_not"} with every value a string ("" when
    the season can't support the stat; why_not says why).
    AN ALL-TEAMS PART (one season, one chip): {"v": 1, "season", "chip",
    "teams", "rows": [{"key", "label", "tip", "values", "lead", "why_not"}]}
    (lead: the leaders' indexes, bold on the page).

    seal(parts, root_key, terms) -> ({rel path: bytes}, {part id: {"file",
    "key"}}, {part id: bytes}): each part gzipped and sealed by its content,
    as the team pages' lazy parts are (publish.screen_files). Nothing here
    goes on the first load; publish.build does not call this yet (TS2 wires
    it).
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Optional

from .. import team_stats as ts

MINUS = "−"
ORD = {1: "1st", 2: "2nd", 3: "3rd", 4: "4th"}


def _sign(text: str, v: float) -> str:
    return (MINUS + text.lstrip("-")) if v < 0 else ("+" + text)


def fmt(unit: str, v) -> str:
    """One value as the page shows it."""
    if v is None:
        return ""
    if unit == "record":
        return f"{v['w']}-{v['l']}" + (f"-{v['t']}" if v["t"] else "")
    if unit == "n":
        return f"{int(v):,}"
    if unit == "pts":
        s = f"{abs(v):,.1f}"
        return (MINUS + s) if v < 0 else s
    if unit == "pts_signed":
        return _sign(f"{abs(v):,.1f}", v) if round(v, 1) else "0.0"
    if unit == "rate":
        return f"{100 * v:.1f}%"
    if unit == "signed":
        return _sign(f"{abs(100 * v):.1f}%", v) if round(100 * v, 1) else "0.0%"
    if unit == "wins":
        return f"{v:.2f}"
    if unit == "wins_signed":
        return _sign(f"{abs(v):.2f}", v) if round(v, 2) else "0.00"
    raise ValueError(f"no format for unit {unit!r}")


def _rank_text(rows: dict, m: str) -> Optional[str]:
    r = rows[m]["rank"]
    if r is None:
        return None
    tied = sum(1 for x in rows.values() if x["rank"] == r) > 1
    return ("T-" if tied else "") + ORD.get(r, f"{r}th")


def _status(st: dict) -> str:
    if not st["current"]:
        return "Final"
    fw = st["finished_weeks"]
    return f"Through week {fw[-1]}" if fw else "No finished week yet"


def title_odds(root=ts.ROOT) -> Optional[dict]:
    """This season's title odds per manager: the latest run's and a sparkline
    of each week's last run (output/title_odds_history.jsonl, read only)."""
    p = Path(root) / "output" / "title_odds_history.jsonl"
    if not p.is_file():
        return None
    by_week: dict = {}
    last = None
    for line in p.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        r = json.loads(line)
        if "title_odds" not in r:
            continue
        by_week[int(r["week"])] = r["title_odds"]
        last = r["title_odds"]
    if last is None:
        return None
    return {m: {"pct": f"{v:.1f}%", "spark": [round(by_week[w].get(m, 0.0), 1) for w in sorted(by_week)]}
            for m, v in last.items()}


def _team_part(st: dict, m: str, ranks: dict, to: Optional[dict]) -> dict:
    chips = {c: [] for c in ts.CHIPS}
    for s in ts.STATS:
        why = st["support"].get(s.key)
        v = st["values"][m].get(s.key)
        rr = {mm: ranks[mm][s.key] for mm in st["managers"]}
        chips[s.chip].append({
            "key": s.key, "label": s.label, "value": "" if why else fmt(s.unit, v),
            "rank": None if why else _rank_text(rr, m),
            "avg": "" if (why or rr[m]["league_avg"] is None or s.unit == "record") else fmt(s.unit, rr[m]["league_avg"]),
            "better": s.better, "tip": f"ts_{s.key}", "why_not": why})
    by_key = {r["key"]: r for c in ts.CHIPS for r in chips[c]}
    for k in ts.SUMMARY:
        if k == "title_odds":
            if not st["current"]:
                chips["summary"].append({"key": k, "label": "Title odds", "value": "", "rank": None, "avg": "",
                                         "better": "higher", "tip": "ts_title_odds",
                                         "why_not": "title odds are this season's only"})
            else:
                x = (to or {}).get(m)
                chips["summary"].append({"key": k, "label": "Title odds", "value": x["pct"] if x else "",
                                         "rank": None, "avg": "", "better": "higher", "tip": "ts_title_odds",
                                         "spark": x["spark"] if x else [],
                                         "why_not": None if x else "no title-odds run on file"})
            continue
        row = dict(by_key[k])
        if k == "starts_lost" and not row["why_not"]:
            row["sub"] = by_key["points_lost"]["value"] + " points lost"
        if k == "blunders" and not row["why_not"]:
            row["sub"] = by_key["blunder_points"]["value"] + " points"
        chips["summary"].append(row)
    d = st["detail"][m]
    detail = {
        "scoring": {
            "best_week": d["best_week"], "worst_week": d["worst_week"],
            "positions": [{"group": g, "points": fmt("pts", e["points"]), "starts": fmt("n", e["starts"]),
                           "per_start": fmt("pts", e["points_per_start"]), "share": fmt("rate", e["share"])}
                          for g, e in d["positions"].items()],
            "categories": None if d["categories"] is None else
            [{"cat": k, "points": fmt("pts", e["points"]), "share": fmt("rate", e["share"])}
             for k, e in sorted(d["categories"].items(), key=lambda kv: -kv[1]["points"])],
            "categories_why_not": st["support"].get("by_category"),
            "by_weekday": [{"day": k, "points": fmt("pts", v)} for k, v in d["by_weekday"].items()],
        },
        "lineups": {"lineup_cost_losses": [{"week": w, "lost_by": fmt("pts", lb), "potential": fmt("pts", pg)}
                                           for w, lb, pg in d["lineup_cost_losses"]]},
        "health": {
            "who_it_cost": [{"player": e["player"], "missed": fmt("n", e["missed"]),
                             "starts_lost": fmt("n", e["starts_lost"]), "points": fmt("pts", e["points"]),
                             "il_games": fmt("n", e["il_games"])} for e in d["who_it_cost"][:12]],
            "longest_absence": None if not d["longest_absence"] else
            {**d["longest_absence"], "games": fmt("n", d["longest_absence"]["games"])},
            "unvalued_missed": d["unvalued_missed"],
        },
        "roster": {
            "top_points": [{"player": e["player"], "points": fmt("pts", e["points"])} for e in d["top_points"]],
            "most_starts": [{"player": e["player"], "starts": fmt("n", e["starts"])} for e in d["most_starts"]],
            "best_game": None if not d["best_game"] else
            {**d["best_game"], "points": fmt("pts", d["best_game"]["points"])},
        },
        "luck": {
            "opponents": [{"week": e["week"], "opp": e["opp"], "score": fmt("pts", e["score"]),
                           "vs_avg": fmt("pts_signed", e["vs_avg"])} for e in d["opponents"]],
            # upset_won / upset_lost: the closing win chance and the opponent;
            # comeback / collapse: the lowest (highest) win chance of a week
            # won (lost) and the run's time
            "lines": None if d["lines"] is None else {
                k: (None if v is None else {"week": v[0], "win_pct": f"{100 * v[1]:.0f}%",
                                            ("opp" if k.startswith("upset") else "when"): v[2]})
                for k, v in d["lines"].items()},
            "drama_why_not": st["support"].get("drama"),
        },
    }
    return {"v": 1, "season": st["season"], "manager": m, "status": _status(st), "chips": chips,
            "detail": detail, "notes": list(st["notes"]),
            "weekly": [{"week": e["week"], "points": fmt("pts", e["points"]), "partial": e["partial"],
                        "starts": fmt("n", e["starts"])} for e in st["weekly"][m]]}


def _all_part(st: dict, chip: str, ranks: dict) -> dict:
    ms = list(st["managers"])
    rows = []
    for s in ts.STATS:
        if s.chip != chip:
            continue
        why = st["support"].get(s.key)
        vals = [st["values"][m].get(s.key) for m in ms]
        lead = []
        if not why and s.better:
            rs = [ranks[m][s.key]["rank"] for m in ms]
            lead = [i for i, r in enumerate(rs) if r == 1]
        rows.append({"key": s.key, "label": s.label, "tip": f"ts_{s.key}",
                     "values": ["" if why else fmt(s.unit, v) for v in vals], "lead": lead, "why_not": why})
    return {"v": 1, "season": st["season"], "chip": chip, "status": _status(st), "teams": ms, "rows": rows}


def build(all_stats: dict, title_odds: Optional[dict] = None) -> dict:
    teams, alls = {}, {}
    for season, st in all_stats.items():
        ranks = ts.rank_all(st)
        for m in st["managers"]:
            teams[(season, m)] = _team_part(st, m, ranks, title_odds if st["current"] else None)
        for chip in ts.CHIPS:
            if chip != "summary":
                alls[(season, chip)] = _all_part(st, chip, ranks)
    recs = [{"name": r["name"], "rows": [{"season": x["season"], "manager": x["manager"],
                                            "value": fmt(ts.STAT[r["key"]].unit, x["value"]), "final": x["final"]}
                                           for x in r["rows"]]}
            for r in ts.season_records(all_stats)]
    return {"teams": teams, "all": alls, "records": recs}


def part_id(key: tuple) -> str:
    return "|".join(str(k) for k in key)


def seal(parts: dict, root_key: bytes, terms=()) -> tuple:
    """({rel path: sealed bytes}, {part id: {"file", "key"}}, {part id:
    bytes}) for build()'s "teams" and "all" parts, sealed as the team pages'
    lazy parts (gzipped JSON, hub_crypto.seal_by_content under the cards
    key)."""
    import hashlib
    from .. import hub_crypto, hub_cards
    from .publish import PART_DIR
    K = hub_crypto.subkey(root_key, hub_crypto.CARDS_INFO)
    files, refs, sizes = {}, {}, {}
    for group in ("teams", "all"):
        for key, part in parts[group].items():
            k, blob = hub_crypto.seal_by_content(K, hub_cards._gz(part), terms)
            rel = f"{PART_DIR}/{hashlib.sha256(blob).hexdigest()[:16]}.enc"
            pid = f"{group}:{part_id(key)}"
            files[rel] = blob
            refs[pid] = {"file": rel, "key": hub_crypto.b64(k)}
            sizes[pid] = len(blob)
    return files, refs, sizes


def text_of(part: dict) -> str:
    """Every visible string in a part (the publish check's text audit reads
    the parts like any other page text)."""
    out = []

    def walk(x):
        if isinstance(x, str):
            out.append(x)
        elif isinstance(x, dict):
            for k, v in x.items():
                if k not in ("key", "tip", "better", "chip", "v", "season", "manager", "file"):
                    walk(v)
        elif isinstance(x, (list, tuple)):
            for v in x:
                walk(v)
    walk(part)
    return " · ".join(out)
