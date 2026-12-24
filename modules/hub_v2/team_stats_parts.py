"""
hub_v2/team_stats_parts.py -- Team > Stats' payload (TS1, 11-29; TS2 draws
the pages). Everything here is formatted: the page computes nothing
(invariant 5).

    build(all_stats, title_odds=None) -> {"teams": {(season, manager): part},
                                          "all": {(season, chip): part},
                                          "records": {season: numbers}}
        all_stats: {season: team_stats.season_stats(...)} (team_stats.
        all_seasons). title_odds: this season's {manager: {"pct", "spark"}}
        (title_odds(), from output/title_odds_history.jsonl), or None.

    A TEAM PART (one team, one season): {"v": 1, "season", "manager",
    "status", "current", "chips": {chip: [row]}, "detail": {chip: {...}},
    "bars": points by week (_weekly)}; a row is {"key", "label", "value", "rank",
    "avg", "better", "tip", "why_not"} with every value a string ("" when
    the season can't support the stat; why_not says why).
    AN ALL-TEAMS PART (one season, one chip): {"v": 1, "season", "chip",
    "teams", "rows": [{"key", "label", "tip", "values", "lead", "why_not"}]}
    (lead: the leaders' indexes, bold on the page).

    seal(parts, root_key, terms) -> ({rel path: bytes}, {part id: {"file",
    "key"}}, {part id: bytes}): each part gzipped and sealed by its content,
    as the team pages' lazy parts are (publish.screen_files). Nothing here
    goes on the first load.

TS2 (11-29) adds, all formatted here (the page prints them):
    - a row's "tone" ("top" for 1st, "bot" for last, else ""): the rank
      badge's colour; a Summary tile's "sub" (its small line) and "chip"
      (the chip it opens);
    - the weekly bars' geometry ("h", "avg_h": a share of the plot's top, the
      engine's scaling as card.bars does it) and each bar's tap text;
    - title odds ranked (team_stats.rank_values) with the sparkline's points;
    - an all-teams part for Summary too;
    - roster_today(): average age and team OVR, today's roster (the Players
      rows the team page carries), this season only;
    - add_history_group(): the season counts and the one-week blunders as
      History > Records lists (RK1: modules/record_book places them);
    - to_payload() / from_payload(): the parts as JSON (string keys) for the
      payload's side file (hub_v2/data.tstats_soft).
"""

from __future__ import annotations

import json
import math
from datetime import date, datetime
from pathlib import Path
from typing import Optional

from .. import team_stats as ts
from .text import share1, pct_signed1, num1, signed1, md_text, day_text, stamp, chance1 # R4, DEC1: the hub's formats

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
    if unit in ("n1", "pts"):
        return num1(v)
    if unit == "pts_signed":
        return signed1(v)
    if unit == "rate":
        return share1(100 * v)                         # DEC1: a share has one decimal
    if unit == "signed":
        return pct_signed1(100 * v)
    if unit == "wins":                                 # DEC1: expected wins, one decimal (was two)
        return num1(v)
    if unit == "wins_signed":
        return signed1(v)
    raise ValueError(f"no format for unit {unit!r}")


def _md(iso) -> str:
    return md_text(date.fromisoformat(str(iso)[:10]))


def _at(as_of) -> Optional[str]:
    """A run's moment on the league clock: "Mon Nov 9, 9:05 PM" (None when the run kept none)."""
    if not as_of:
        return None
    from ..league_clock import league_tz
    t = datetime.fromisoformat(str(as_of))
    return stamp(t.astimezone(league_tz()) if t.tzinfo else t)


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
    return f"Through Week {fw[-1]}" if fw else "No finished week yet"


def title_odds(root=ts.ROOT) -> Optional[dict]:
    """This season's title odds per manager: the latest run's and a sparkline
    of each week's end (output/title_odds_history.jsonl, read only; its week_rows, the one rule)."""
    from ..title_odds_history import week_end_days, week_rows
    p = Path(root) / "output" / "title_odds_history.jsonl"
    if not p.is_file():
        return None
    rows = [json.loads(x) for x in p.read_text(encoding="utf-8").splitlines() if x.strip()]
    rows = [r for r in rows if "title_odds" in r]
    if not rows:
        return None
    last = rows[-1]["title_odds"]
    by_week = {w: r["title_odds"] for w, r in week_rows(rows, ends=week_end_days(root)).items()}
    return {m: {"pct": chance1(v), "v": float(v),
                "spark": [round(by_week[w].get(m, 0.0), 1) for w in sorted(by_week)],
                "spark_t": [chance1(by_week[w].get(m, 0.0)) for w in sorted(by_week)]}
            for m, v in last.items()}


def _tone(rank_text: Optional[str], n: int) -> str:
    """The rank badge's colour: "top" for 1st (tied or not), "bot" for last."""
    if not rank_text:
        return ""
    r = rank_text[2:] if rank_text.startswith("T-") else rank_text
    return "top" if r == "1st" else ("bot" if r == ORD.get(n) else "")


def _rank_of(rk: dict, k) -> Optional[str]:
    """Rank text from team_stats.rank_values' result ("T-" when shared)."""
    r = rk[k]["rank"]
    if r is None:
        return None
    tied = sum(1 for x in rk.values() if x["rank"] == r) > 1
    return ("T-" if tied else "") + ORD.get(r, f"{r}th")


def _odds_rows(to: Optional[dict], managers: list) -> dict:
    """{manager: the Title odds tile} this season, ranked by team_stats'
    one rule, with the sparkline on the four teams' shared scale."""
    from .view import spark
    to = to or {}
    rk = ts.rank_values({m: (to[m]["v"] if m in to else None) for m in managers}, "higher")
    vmax = max([1.0] + [x for m in managers if m in to for x in to[m]["spark"]])
    out = {}
    for m in managers:
        x = to.get(m)
        rt = _rank_of(rk, m) if x else None
        out[m] = {"key": "title_odds", "label": "Title odds", "value": x["pct"] if x else "", "rank": rt,
                  "tone": _tone(rt, len(managers)), "avg": "", "better": "higher", "tip": "ts_title_odds",
                  "spark": spark(x["spark"], vmax) if x and x["spark"] else None,
                  "spark_aria": (f"Title odds by week: {', '.join(x['spark_t'])}"
                                 if x and x["spark"] else ""),
                  "sub": "" if x else "", "chip": "",
                  "why_not": None if x else "no title-odds run on file"}
    return out


SUB_STATIC = {"all_play": "Your record if you'd played everyone, every week",
              "ats_record": "Monday's closing line"}
PAST_ODDS = "title odds are this season's only"
TODAY_ONLY = "today's roster: this season only"


def _neutral_rank(s, m: str, st: dict, n: int) -> Optional[str]:
    """Nick, 11-30: a stat with no better direction (points against, the bench,
    IL slot-days) is ranked too, most to least, as a plain badge that says so
    ("most", "2nd most", "T-2nd most", "least"): never coloured as good or bad.
    The ranking is team_stats.rank_values' own, read as "higher first"."""
    if s.unit == "record":
        return None
    rk = ts.rank_values({mm: st["values"][mm].get(s.key) for mm in st["values"]}, "higher")
    r = rk[m]["rank"]
    if r is None:
        return None
    tied = sum(1 for x in rk.values() if x["rank"] == r) > 1
    word = "most" if r == 1 else ("least" if r == n else ORD.get(r, f"{r}th") + " most")
    return ("T-" if tied else "") + word


def _row(s, m: str, st: dict, rr: dict, n: int) -> dict:
    why = st["support"].get(s.key)
    v = st["values"][m].get(s.key)
    rank = None if why else _rank_text(rr, m)
    neutral = rank is None and not why and s.better is None
    if neutral:
        rank = _neutral_rank(s, m, st, n)
    return {"key": s.key, "label": s.label, "value": "" if why else fmt(s.unit, v), "rank": rank,
            "tone": "" if neutral else _tone(rank, n),
            "avg": "" if (why or rr[m]["league_avg"] is None or s.unit == "record") else fmt("n1" if s.unit == "n" else s.unit, rr[m]["league_avg"]),   # DEC1: an average of counts has one decimal
            "better": s.better, "tip": f"ts_{s.key}", "why_not": why}


def stat_row(st: dict, ranks: dict, key: str, m: str) -> dict:
    """One stat's row for one manager exactly as Team > Stats shows it (its
    value string, its rank text, a neutral stat's "most"/"2nd most" badge):
    st is team_stats.season_stats' result, ranks team_stats.rank_all's. The
    GM scout reads it (S4, 12-01): one formatter, never a second copy."""
    rr = {mm: ranks[mm][key] for mm in st["managers"]}
    return _row(ts.STAT[key], m, st, rr, len(st["managers"]))


def _tile(k: str, by_key: dict, odds: Optional[dict], current: bool) -> dict:
    """One Summary tile: its chip's row, its small line and the chip it opens."""
    if k == "title_odds":
        if not current:
            return {"key": k, "label": "Title odds", "value": "", "rank": None, "tone": "", "avg": "",
                    "better": "higher", "tip": "ts_title_odds", "spark": None, "spark_aria": "", "sub": "",
                    "chip": "", "why_not": PAST_ODDS}
        return dict(odds)
    row = dict(by_key[k])
    row["chip"] = ts.STAT[k].chip
    sub = ""
    if not row["why_not"]:
        if k == "points_lost":
            sub = (f"{by_key['starts_lost']['value']} starts lost"
                   + (f" · league avg {row['avg']}" if row["avg"] else ""))
        elif k == "blunders":
            sub = (f"{by_key['blunder_points']['value']} points"
                   + (f" · league avg {row['avg']}" if row["avg"] else ""))
        elif k == "luck":
            rec = by_key["record"]["value"]
            sub = f"{rec} record, {by_key['all_play_wins']['value']} wins expected from all-play"
        elif k in SUB_STATIC:
            sub = SUB_STATIC[k]
        elif row["avg"]:
            sub = f"League avg {row['avg']}"
    row["sub"] = sub
    return row


def _weekly(st: dict, m: str) -> dict:
    """Points by week: each bar's height and the league average's (a share
    of the plot's top), its tap text, the axis, and the chart's description."""
    ms = st["managers"]
    by = {mm: {e["week"]: e for e in st["weekly"][mm]} for mm in ms}
    opp = {e["week"]: e for e in st["detail"][m]["opponents"]}
    weeks = [e["week"] for e in st["weekly"][m]]
    avg = {}
    for w in weeks:
        vals = [by[mm][w]["points"] for mm in ms if w in by[mm]]
        avg[w] = sum(vals) / len(vals) if len(vals) == len(ms) else None
    top = max([1.0] + [by[m][w]["points"] for w in weeks] + [a for a in avg.values() if a is not None])
    top = 100.0 * math.ceil(top / 100.0)
    bars = []
    for w in weeks:
        e = by[m][w]
        pts = e["points"]
        lab = (f"Week {w}{' (in progress)' if e['partial'] else ''}: {fmt('pts', pts)} points, "
               f"{fmt('n', e['starts'])} starts")
        if avg[w] is not None:
            lab += f" · league avg {fmt('pts', avg[w])}"
        o = opp.get(w)
        if o is not None and not e["partial"]:
            res = "W" if pts > o["score"] + 1e-9 else ("L" if pts < o["score"] - 1e-9 else "T")
            lab += f" · {res} {fmt('pts', pts)}–{fmt('pts', o['score'])} vs {o['opp']}"
        bars.append({"week": w, "points": fmt("pts", pts), "partial": e["partial"], "starts": fmt("n", e["starts"]),
                     "h": f"{100.0 * max(pts, 0.0) / top:.1f}%",
                     "avg_h": "" if avg[w] is None else f"{100.0 * max(avg[w], 0.0) / top:.1f}%", "label": lab})
    full = [w for w in weeks if not by[m][w]["partial"]]
    best = max(full, key=lambda w: (by[m][w]["points"], -w)) if full else None
    axis = ([f"Wk {weeks[0]}"] + ([f"Best: Wk {best}, {fmt('pts', by[m][best]['points'])}"] if best else [])
            + ([f"Wk {weeks[-1]}"] if len(weeks) > 1 else [])) if weeks else []
    aria = (f"Points in each of {len(weeks)} weeks" + (f"; best: Week {best}, {fmt('pts', by[m][best]['points'])}"
                                                      if best else "") + "; a mark on each bar is the league average")
    return {"bars": bars, "axis": axis, "aria": aria,
            "partial_note": "A pale bar is the week in progress." if any(b["partial"] for b in bars) else ""}


def _team_part(st: dict, m: str, ranks: dict, odds: Optional[dict]) -> dict:
    n = len(st["managers"])
    chips = {c: [] for c in ts.CHIPS}
    for s in ts.STATS:
        rr = {mm: ranks[mm][s.key] for mm in st["managers"]}
        chips[s.chip].append(_row(s, m, st, rr, n))
    by_key = {r["key"]: r for c in ts.CHIPS for r in chips[c]}
    for k in ts.SUMMARY:
        chips["summary"].append(_tile(k, by_key, (odds or {}).get(m), st["current"]))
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
                                           for w, lb, pg in d["lineup_cost_losses"]],
                    # bench games = blunders + overflow (the identity): the split's two widths
                    "split": _split(st["values"][m])},
        "health": {
            "who_it_cost": [{"player": e["player"], "missed": fmt("n", e["missed"]),
                             "starts_lost": fmt("n", e["starts_lost"]), "points": fmt("pts", e["points"]),
                             "il_games": fmt("n", e["il_games"])} for e in d["who_it_cost"][:12]],
            "longest_absence": None if not d["longest_absence"] else
            {**d["longest_absence"], "games": fmt("n", d["longest_absence"]["games"]),
             "from": _md(d["longest_absence"]["from"]), "to": _md(d["longest_absence"]["to"])},
            "unvalued_missed": d["unvalued_missed"],
        },
        "roster": {
            "top_points": [{"player": e["player"], "points": fmt("pts", e["points"])} for e in d["top_points"]],
            "most_starts": [{"player": e["player"], "starts": fmt("n", e["starts"])} for e in d["most_starts"]],
            "best_game": None if not d["best_game"] else
            {**d["best_game"], "points": fmt("pts", d["best_game"]["points"]),
             "date": day_text(date.fromisoformat(str(d["best_game"]["date"])[:10]))},
        },
        "luck": {
            "opponents": [{"week": e["week"], "opp": e["opp"], "score": fmt("pts", e["score"]),
                           "vs_avg": fmt("pts_signed", e["vs_avg"])} for e in d["opponents"]],
            # upset_won / upset_lost: the closing win chance and the opponent;
            # comeback / collapse: the lowest (highest) win chance of a week
            # won (lost) and the run's time
            "lines": None if d["lines"] is None else {
                k: (None if v is None else {"week": v[0], "win_pct": chance1(100 * v[1]),
                                            **({"opp": v[2]} if k.startswith("upset") else {"when": _at(v[2])})})
                for k, v in d["lines"].items()},
            "lines_why_not": st["support"].get("ats_record"),
            "drama_why_not": st["support"].get("drama") or st["support"].get("time_ahead"),
        },
    }
    return {"v": 1, "season": st["season"], "manager": m, "status": _status(st), "current": st["current"],
            "chips": chips, "detail": detail, "bars": _weekly(st, m)}
    # S3 (11-30): no "notes" -- the page has shown none since "About these numbers" went (0d999d6);
    # they stay in team_stats.season_stats' result ("notes"), for us, not for the page


def _split(v: dict) -> Optional[dict]:
    """Bench games split into blunders + overflow: each one's share of the
    bar (the identity bench games = blunders + overflow). PF1: when the
    overflow holds starts lost to positions (team_stats' split: overflow = by
    count + lost to positions), the bar gains a third part ("positions": its
    count, "w_positions": its width) and "w_overflow" is the rest of the
    overflow (by count); "positions" is "" when there are none."""
    b, bl, ov = v.get("bench_games"), v.get("blunders"), v.get("overflow")
    if not b or bl is None or ov is None:
        return None
    lp = int(v.get("lost_to_positions") or 0)
    return {"blunders": fmt("n", bl), "overflow": fmt("n", ov), "bench": fmt("n", b),
            "w_blunders": f"{100.0 * bl / b:.1f}%", "w_overflow": f"{100.0 * (ov - lp) / b:.1f}%",
            "positions": fmt("n", lp) if lp else "", "w_positions": f"{100.0 * lp / b:.1f}%" if lp else ""}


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


def _all_summary(st: dict, teams: dict) -> dict:
    """Summary with All teams on: the eight tiles as rows, one value per
    team, the leader bold (rank 1)."""
    ms = list(st["managers"])
    rows = []
    for k in ts.SUMMARY:
        tiles = [next(r for r in teams[(st["season"], m)]["chips"]["summary"] if r["key"] == k) for m in ms]
        why = tiles[0]["why_not"] if all(t["why_not"] for t in tiles) else None
        lead = [] if why else [i for i, t in enumerate(tiles) if (t["rank"] or "").lstrip("T-") == "1st"]
        rows.append({"key": k, "label": tiles[0]["label"], "tip": f"ts_{k}",
                     "values": ["" if why else t["value"] for t in tiles], "lead": lead, "why_not": why})
    return {"v": 1, "season": st["season"], "chip": "summary", "status": _status(st), "teams": ms, "rows": rows}


def build(all_stats: dict, title_odds: Optional[dict] = None, roster: Optional[dict] = None) -> dict:
    """roster: roster_today()'s result, added to this season's Roster chip."""
    teams, alls = {}, {}
    for season, st in all_stats.items():
        ranks = ts.rank_all(st)
        odds = _odds_rows(title_odds, st["managers"]) if st["current"] else None
        for m in st["managers"]:
            teams[(season, m)] = _team_part(st, m, ranks, odds)
        for m in st["managers"]:
            rows = (roster or {}).get("rows", {}).get(m) if st["current"] else None
            teams[(season, m)]["chips"]["roster"] += rows if rows else _today_why(roster, st["current"])
        for chip in ts.CHIPS:
            alls[(season, chip)] = (_all_summary(st, teams) if chip == "summary" else _all_part(st, chip, ranks))
        alls[(season, "roster")]["rows"] += _today_all(roster, st["managers"], st["current"])
    # RK1: what History > Records' season counts need, still as numbers: the record book's week is
    # known only where they join it (add_history_group)
    recs = {s: {k: st[k] for k in ("current", "managers", "values", "support", "by_week", "weeks_logged",
                                   "last_week", "regular_weeks")} for s, st in all_stats.items()}
    return {"teams": teams, "all": alls, "records": recs}


# -- today's roster: average age and team OVR (this season; the team page's own data)

TODAY = (("avg_age", "Average age", None), ("team_ovr", "Team OVR (average)", "higher"))


def roster_today(rows: list, managers: list) -> dict:
    """{"rows": {manager: [row]}, "all": [row]} from the Players rows the
    team page already carries (v2.players.rows: each rostered player's
    "age" and "ovr_k"): the average age and the average OVR of today's
    roster, IL slots included, ranked by team_stats' one rule (age has no
    direction: no rank). A player with no age or no OVR on this run is left
    out of that average, and the line says how many it covers."""
    per = {m: {"age": [], "ovr": [], "n": 0} for m in managers}
    for r in rows:
        if r.get("kind") != "rostered" or r.get("m") not in per:
            continue
        e = per[r["m"]]
        e["n"] += 1
        try:
            e["age"].append(float(r["age"]))
        except (TypeError, ValueError):
            pass
        if r.get("ovr_k") is not None:
            e["ovr"].append(float(r["ovr_k"]))
    vals = {"avg_age": {m: (sum(e["age"]) / len(e["age"]) if e["age"] else None) for m, e in per.items()},
            "team_ovr": {m: (sum(e["ovr"]) / len(e["ovr"]) if e["ovr"] else None) for m, e in per.items()}}
    cover = {"avg_age": {m: len(e["age"]) for m, e in per.items()}, "team_ovr": {m: len(e["ovr"]) for m, e in per.items()}}
    out = {m: [] for m in managers}
    allrows = []
    for key, label, better in TODAY:
        rk = ts.rank_values(vals[key], better)
        for m in managers:
            v = vals[key][m]
            rt = _rank_of(rk, m) if v is not None else None
            out[m].append({"key": key, "label": label, "value": "" if v is None else f"{v:.1f}", "rank": rt,
                           "tone": _tone(rt, len(managers)),
                           "avg": "" if rk[m]["league_avg"] is None else f"{rk[m]['league_avg']:.1f}",
                           "better": better, "tip": f"ts_{key}",
                           "sub": f"today's roster: {cover[key][m]} of {per[m]['n']} players",
                           "why_not": None if v is not None else "no player on today's roster has one on this run"})
        lead = [i for i, m in enumerate(managers) if better and rk[m]["rank"] == 1]
        allrows.append({"key": key, "label": label, "tip": f"ts_{key}",
                        "values": ["" if vals[key][m] is None else f"{vals[key][m]:.1f}" for m in managers],
                        "lead": lead, "why_not": None})
    return {"rows": out, "all": allrows}


def _today_why(roster: Optional[dict], current: bool) -> list:
    """The two rows with their reason: a past season's (today's roster only),
    or this season's when today's roster couldn't be read on this run."""
    why = TODAY_ONLY if not current else ((roster or {}).get("error") or "today's roster wasn't read on this run")
    return [{"key": k, "label": lab, "value": "", "rank": None, "tone": "", "avg": "", "better": b,
             "tip": f"ts_{k}", "why_not": why} for k, lab, b in TODAY]


def _today_all(roster: Optional[dict], managers: list, current: bool) -> list:
    if current and roster and roster.get("all"):
        return [dict(r) for r in roster["all"]]
    why = TODAY_ONLY if not current else ((roster or {}).get("error") or "today's roster wasn't read on this run")
    return [{"key": k, "label": lab, "tip": f"ts_{k}", "values": [""] * len(managers), "lead": [], "why_not": why}
            for k, lab, _b in TODAY]


# -- History > Records: the season counts and the one-week blunders

LIST_KEY = "team_season_"
WEEK_KEY = "team_week_blunders"


def add_history_group(records: dict, season_records: dict) -> dict:
    """History > Records with team_stats' lists in their cards (record_book.
    CARDS) and the "New" card made again with them in. season_records: build's
    "records". In place (idempotent: this module's lists are replaced);
    returns records. A list that fails is left out and named in "skipped"."""
    from .. import record_book as RB
    keep = [lst for g in records["groups"] for lst in g["lists"]
            if lst["key"] != WEEK_KEY and not lst["key"].startswith(LIST_KEY)]
    try:
        mine = history_lists(season_records, records.get("week"))
    except Exception as e:                           # noqa: BLE001 -- the rest of the record book stands
        mine = []
        records.setdefault("skipped", []).append(f"the season counts: {type(e).__name__}: {e}".splitlines()[0][:300])
    records["groups"] = [{"lists": keep + mine}]
    return RB.arrange(records)


def history_lists(all_stats: dict, week: Optional[int]) -> list:
    """team_stats.season_records and week_records as record-book lists, through
    the latest recorded week (none: past seasons only): rank, value, who (the
    manager), ctx (the season, "so far" while it runs, and its weeks), new
    (against the same lists the week before)."""
    from .. import record_book as RB
    now = ts.season_records(all_stats, through=week)
    was = {r["list"]: r["rows"] for r in ts.season_records(all_stats, through=week - 1)} if week else {}
    out = []

    def add(key, rows, new, ctx, value):
        label, name, _k = RB.LISTS[key]
        out.append({"key": key, "label": label, "name": name,
                    "rows": [{"rank": str(j), "value": value(x), "who": x["manager"], "ctx": ctx(x), "card": None,
                              "player": "", "tip": None, "new": bool(n)} for j, (x, n) in enumerate(zip(rows, new), 1)]})
    for r in now:
        if r["rows"]:
            new = RB.new_since(r["rows"], was[r["list"]], RB.TEAM_HOLDER) if week else [False] * len(r["rows"])
            add(LIST_KEY + r["list"], r["rows"], new,
                lambda x: f"{x['season']}{'' if x['final'] else ' so far'} \u00b7 {x['weeks']} week"
                          f"{'' if x['weeks'] == 1 else 's'}",
                lambda x, u=ts.STAT[r["key"]].unit: fmt(u, x["value"]))
    rows = ts.week_records(all_stats, "blunders", through=week)
    if rows:
        cur = next((s for s, st in all_stats.items() if st["current"]), None)
        add(WEEK_KEY, rows, RB.new_in_week(rows, cur, week),
            lambda x: f"{x['season']} \u00b7 Wk {x['week']} \u00b7 {fmt('pts', x['points'])} blunder points",
            lambda x: fmt("n", x["value"]))
    return out


# -- the payload's side file: the parts as JSON

def to_payload(parts: dict) -> dict:
    return {"teams": {part_id(k): v for k, v in parts["teams"].items()},
            "all": {part_id(k): v for k, v in parts["all"].items()}}


def from_payload(obj: dict) -> dict:
    """to_payload's inverse: tuple keys again ((season, manager), (season, chip))."""
    return {"teams": {tuple(k.split("|", 1)): v for k, v in obj["teams"].items()},
            "all": {tuple(k.split("|", 1)): v for k, v in obj["all"].items()}}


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
