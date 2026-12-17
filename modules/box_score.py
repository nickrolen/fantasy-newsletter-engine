"""
box_score.py -- the matchup box score's numbers (BX1, 11-29;
claude/HANDOFF_BX1_BOX_SCORE_2026-11-29.md, the design
claude/BOX_SCORE_BRAINSTORM_2026-11-29.md, the approved mock
claude/BOX_SCORE_MOCK_2026-11-29.md).

Nick, 11-29: "a 'box score' page ... that tracks player and team stats for the
current matchup. Also, like 2k, or actual basketball." This module counts
nothing of its own. Every count comes from the one definition:
    team_stats.counts (the s.2a counts per manager-day: starts, missed games,
        dead starts, starts and points lost, IL games, bench games, blunders,
        overflow, bench points; team_stats.day calls blunders.day)
    team_stats.who_it_cost (each player's missed games, starts lost, points
        lost, IL games, dead starts)
    team_stats.category_points (a category line as fantasy points)
    vs_proj.team (the starters' points against their projections, the matchup
        card's vs proj pill: HL1, 12-17, one function for both), on the week's
        first-tip projections (vs_proj.week_projections; a week with none on
        file: weekly_stats.projection_baseline, as Team > Stats reads it)
    player_actuals.json (each game's category line, cat_days, and minutes,
        min_days)
and the rows themselves (team_stats.Row: slot, points, is_injured) say which
section a player's game sits in. hub_v2/box_parts formats; hub_v2/page_box
prints.

A VIEW is one matchup over a set of banked days: the whole week so far (the
default) or one night. Banked days only: the logs (and player_actuals) never
hold today's partial lines, so tonight's games arrive with the 12:05 AM run.

THE BOX (each team)
    Starters   every player who started a game he played in the view: his
               starts only (G = starts, FPTS = his points in them)
    Bench      every player who played a game on the bench: those games only,
               each a blunder (blunders.day) or overflow; a bench game that
               scored 0 or less is neither (team_stats' "bench zero")
    DNP        every player with no game played in the view who missed a game
               (hurt, resting or otherwise out: the logs can't tell) or sat in
               an IL slot on a day his team played
    A player who both started and sat on the bench in the view is in both
    sections, each with its own games (Nick asked how: shown twice).
THE GRADE AND THE +/- (starts only)
    +/-     his FPTS minus projection x starts (vs_proj.team's own rows: the
            team's total is their sum, the card's pill)
    grade   from FPTS / (projection x starts) - 1 against config box_score.
            grade_cutoffs (highest first; below the last: grade_below). No
            projection or no start: no grade.
WHERE IT'S BEING WON
    each team's starters' category lines as fantasy points (category_points),
    grouped: "Points, shooting" (PTS, FG and FT makes and misses), Threes,
    Rebounds, Assists, Steals, Blocks, Turnovers. Two more rows when they are
    not zero, so the rows always add to the score difference:
        corrections   a game's points as scored (the logs, the matchup's
                      score) minus its category line's points: Yahoo
                      corrected the line after it counted (player_actuals'
                      cat_corrections; 9 games this season by 11-29)
        no line       the points of a game whose category line isn't cached
                      (the backfill hasn't reached it)
THE IDENTITIES (IdentityError names the matchup and the view)
    each team's Starters' FPTS add to its score over the view's days
    the line score adds to the score
    the Starters' +/- add to the team's vs proj (vs_proj.team)
    the category rows add to the score difference
    the box's missed games, IL games, dead starts, starts lost and bench
    points equal team_stats' for the same days
REASONS (for a missed game)
    "rest" when the NBA injury report read that league day lists the game
    with a Reason that says rest (IA2's whole reasons); else his Yahoo tag
    that day (O, OFS, Q, D: output/tag_records.jsonl, the last record taken
    that league day); else the report's status for the game (Out, Doubtful,
    Questionable as O, D, Q); else none. Records start 11-03 (tags) and 11-11
    (the report): an earlier game has no reason.
"""

from __future__ import annotations


import re
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path
from typing import Callable, Optional

from . import team_stats as ts

ROOT = Path(__file__).resolve().parent.parent

GROUPS = (                                    # (key, label, category_points keys)
    ("shooting", "Points, shooting", ("PTS", "FG makes", "FG misses", "FT makes", "FT misses")),
    ("threes", "Threes", ("3PTM",)),
    ("rebounds", "Rebounds", ("REB",)),
    ("assists", "Assists", ("AST",)),
    ("steals", "Steals", ("ST",)),
    ("blocks", "Blocks", ("BLK",)),
    ("turnovers", "Turnovers", ("TO",)),
)
EXTRA_ROWS = (("corrections", "Stat corrections"), ("no_line", "Games with no category line yet"))
# the box's counting columns, in player_actuals' category names
BOX_CATS = ("PTS", "REB", "AST", "ST", "BLK", "3PTM", "TO", "FGM", "FGA", "FTM", "FTA")
REASON_TAGS = ("O", "OFS", "Q", "D")
REPORT_STATUS = {"Out": "O", "Doubtful": "D", "Questionable": "Q"}


class BoxScoreError(ValueError):
    """An input the box score cannot read. Never defaulted."""


class IdentityError(BoxScoreError):
    """A box score identity failed: names the matchup and the view."""


# =============================================================================
# config (league_config.json "box_score"; every key required)
# =============================================================================

def config(cfg: Optional[dict] = None) -> dict:
    if cfg is None:
        from .data_loader import _LEAGUE_CONFIG as cfg
    bx = cfg.get("box_score")
    if not isinstance(bx, dict):
        raise BoxScoreError("league_config.json has no box_score block")
    for k in ("grade_cutoffs", "grade_below"):
        if k not in bx:
            raise BoxScoreError(f"league_config.json box_score lacks {k!r}: the engine will not guess it")
    cuts = bx["grade_cutoffs"]
    if not isinstance(cuts, list) or not cuts:
        raise BoxScoreError("box_score.grade_cutoffs must be a list of [grade, ratio], highest first")
    prev = None
    seen = set()
    for c in cuts:
        if not (isinstance(c, list) and len(c) == 2 and isinstance(c[0], str) and c[0]
                and isinstance(c[1], (int, float)) and not isinstance(c[1], bool)):
            raise BoxScoreError(f"box_score.grade_cutoffs: {c!r} is not [grade, ratio]")
        if prev is not None and not c[1] < prev:
            raise BoxScoreError("box_score.grade_cutoffs must run highest first, each below the one before")
        if c[0] in seen:
            raise BoxScoreError(f"box_score.grade_cutoffs names {c[0]!r} twice")
        seen.add(c[0])
        prev = c[1]
    below = bx["grade_below"]
    if not isinstance(below, str) or not below or below in seen:
        raise BoxScoreError("box_score.grade_below must be a grade of its own (the grade below the last cut-off)")
    return {"cuts": [(str(g), float(x)) for g, x in cuts], "below": below}


def grade(fpts: float, proj: Optional[float], games: int, cfg: dict) -> tuple:
    """(grade or None, +/- or None, ratio or None) for FPTS over `games`
    games against a per-game projection."""
    if games < 1 or proj is None or proj <= 0:
        return None, None, None
    exp = proj * games
    ratio = fpts / exp - 1
    for g, cut in cfg["cuts"]:
        if ratio >= cut - 1e-12:
            return g, fpts - exp, ratio
    return cfg["below"], fpts - exp, ratio


# =============================================================================
# the season's inputs, once per build
# =============================================================================

@dataclass
class Inputs:
    S: object                       # team_stats.Season (this season, values on)
    blob: dict                      # player_actuals.json
    rec_of: Callable                # name -> player_actuals record (PlayerIndex rules), or None
    projection: Callable            # name -> per-game projection (team_stats.vs_projection's), or None
    cfg: dict
    last: str                       # the last banked day (the logs' last day with a game)
    reasons: Callable               # (player, iso) -> reason or None
    week_projection: Optional[Callable] = None   # week -> {"of", "tip", "why"} (vs_proj.week_projections)
    _weeks: dict = field(default_factory=dict)

    def week_proj(self, week: int) -> dict:
        """The projections `week` is judged on (HL1): its first-tip ones, else
        (no source given) `projection`, not a first-tip one."""
        if self.week_projection is None:
            return {"of": self.projection, "tip": False, "why": "no first-tip projections were given"}
        return self.week_projection(int(week))

    def counts(self, week: int, managers) -> dict:
        key = (int(week), tuple(sorted(managers)))
        if key not in self._weeks:
            self._weeks[key] = ts.counts(self.S, weeks=[int(week)], managers=list(managers), starts_lost=True,
                                         swaps=False, keep_days=True)
        return self._weeks[key]


def inputs(root=ROOT, data=None, *, cfg: Optional[dict] = None) -> Inputs:
    """This season's rows (team_stats.load_season, values on: starts lost and
    points lost), player_actuals.json, the projection and the reasons."""
    from .data_loader import CURRENT_SEASON, PlayerIndex
    from . import player_actuals as pa
    from . import vs_proj
    from .weekly_stats import projection_baseline
    root = Path(root)
    S = ts.load_season(CURRENT_SEASON, root, data=data, values=True)
    blob = pa.load(root)
    if not blob.get("cats") or list(blob["cats"]["order"]) != list(_CATS_ORDER(blob)):
        raise BoxScoreError("player_actuals.json carries no category header (cats.order, cats.values)")
    idx = PlayerIndex()
    for rec in (blob.get("players") or {}).values():
        idx[rec["name"]] = rec
    proj_cache: dict = {}

    def projection(n):
        if n not in proj_cache:
            proj_cache[n] = projection_baseline(S.data, n)
        return proj_cache[n]
    played = [r.date for r in S.rows if r.had_game]
    if not played:
        raise BoxScoreError(f"{CURRENT_SEASON}: no day with a game in the logs")
    return Inputs(S=S, blob=blob, rec_of=idx.get, projection=projection, cfg=config(cfg), last=max(played),
                  reasons=reason_finder(root), week_projection=vs_proj.week_projections(root, S.data, projection))


def _CATS_ORDER(blob):
    order = list(blob["cats"]["order"])
    missing = [c for c in BOX_CATS if c not in order]
    if missing:
        raise BoxScoreError(f"player_actuals.json cats.order lacks {missing}")
    return order


# =============================================================================
# reasons (module docstring)
# =============================================================================

def reason_finder(root=ROOT) -> Callable:
    from .data_loader import PlayerIndex
    from . import tag_records, nba_injury_report as nir
    root = Path(root)
    tags_by_day: dict = {}
    try:
        trows = tag_records.read(root)
    except FileNotFoundError:
        trows = []
    for r in trows:
        d = r["league_day"]
        if d not in tags_by_day or r["taken_at"] > tags_by_day[d]["taken_at"]:
            tags_by_day[d] = r
    tidx: dict = {}
    for d, r in tags_by_day.items():
        ix = PlayerIndex()
        for n, t in (r["tags"].get("rostered") or {}).items():
            ix[n] = str(t)
        tidx[d] = ix
    try:
        nrows = nir.read_rows(root)
    except FileNotFoundError:
        nrows = []
    by_run = {r["run_id"]: r for r in nrows}
    rep_by_day: dict = {}
    for r in nrows:
        if r.get("outcome") != "ok":
            continue
        d = str(r["read_at"])[:10]                     # read_at carries the league clock's offset
        if d not in rep_by_day or r["read_at"] > rep_by_day[d]["read_at"]:
            rep_by_day[d] = r
    ridx: dict = {}
    for d, r in rep_by_day.items():
        src = r
        if r.get("same_as"):
            src = by_run.get(r["same_as"])
            if src is None:
                raise BoxScoreError(f"the NBA report read {r['run_id']} is the same as {r['same_as']}, "
                                    "which output/nba_injury_reports.jsonl does not hold")
        ix = PlayerIndex()
        for e in src.get("entries") or []:
            if e.get("game_date") == d and e.get("player"):
                ix[e["player"]] = e
        ridx[d] = ix
    rest = re.compile(r"\brest\b", re.I)

    def reason(player: str, iso: str) -> Optional[str]:
        e = ridx[iso].get(player) if iso in ridx else None
        if e is not None and rest.search(str(e.get("reason") or "")):
            return "rest"
        t = tidx[iso].get(player) if iso in tidx else None
        if t in REASON_TAGS:
            return t
        if e is not None and e.get("status") in REPORT_STATUS:
            return REPORT_STATUS[e["status"]]
        return None
    return reason


# =============================================================================
# one matchup over a set of days
# =============================================================================

def _blank_side() -> dict:
    return {"g": 0, "fpts": 0.0, "cats": [0] * len(BOX_CATS), "min": 0, "no_line": 0, "no_min": 0,
            "cat_points": 0.0, "dates": []}


def view(I: Inputs, week: int, a: str, b: str, days: list, *, label: str = "") -> dict:
    """The box score of `a` vs `b` over `days` (banked dates of `week`), as
    numbers. Every identity is checked (module docstring)."""
    S = I.S
    where = f"week {week} {a} vs {b}" + (f" ({label})" if label else "")
    days = sorted(days)
    if not days:
        raise BoxScoreError(f"{where}: no banked day")
    if days[-1] > I.last:
        raise BoxScoreError(f"{where}: {days[-1]} is after the last banked day {I.last}")
    C = I.counts(week, (a, b))
    D = S.by_day()
    order = I.blob["cats"]["order"]
    vals = dict(zip(order, I.blob["cats"]["values"]))
    from . import vs_proj
    pj = I.week_proj(week)
    out = {"week": int(week), "a": a, "b": b, "days": days, "teams": {}, "proj_tip": pj["tip"], "proj_why": pj["why"]}
    for m in (a, b):
        cday = {d: (c, det) for d, c, det in (C.get(m) or {}).get("days", []) if d in days}
        tot = ts.Counts()
        for d in days:
            if d in cday:
                tot = tot + cday[d][0]
        players: dict = {}
        line = {d: (round(cday[d][0].starter_points, 2) if d in cday else 0.0) for d in days}
        blunder_at = {(d, x.bench_player) for d in cday for x in cday[d][1]["blunders"]}
        blunders = [x for d in days if d in cday for x in cday[d][1]["blunders"]]
        cat_pts = {k: 0.0 for k in ("PTS", "REB", "AST", "ST", "BLK", "3PTM", "TO", "FG makes", "FG misses",
                                     "FT makes", "FT misses")}
        corrections = no_line = 0.0
        for d in days:
            for r in D["by"].get((m, d), []):
                p = players.setdefault(r.player, {"name": r.player, "pos": r.pos_str, "start": _blank_side(),
                                                  "bench": _blank_side(), "bench_blunders": 0,
                                                  "bench_overflow": 0, "bench_zero": 0, "missed_dates": [],
                                                  "il_dates": []})
                if r.il:
                    if r.had_game:
                        p["il_dates"].append(d)
                    continue
                if not r.had_game:
                    continue
                if r.is_injured:
                    p["missed_dates"].append(d)
                    continue
                side = p["start"] if r.starter else p["bench"]
                side["g"] += 1
                side["fpts"] += r.fp
                side["dates"].append(d)
                rec = I.rec_of(r.player)
                cl = None if rec is None else (rec.get("cat_days") or {}).get(d)
                mn = None if rec is None else (rec.get("min_days") or {}).get(d)
                if cl is None:
                    side["no_line"] += 1
                else:
                    c = dict(zip(order, cl))
                    for i, k in enumerate(BOX_CATS):
                        side["cats"][i] += int(c[k])
                    cp = ts.category_points(c, vals)
                    side["cat_points"] += sum(cp.values())
                if mn is None:
                    side["no_min"] += 1
                else:
                    side["min"] += int(mn)
                if r.starter:
                    if cl is None:
                        no_line += r.fp
                    else:
                        for k, x in cp.items():
                            cat_pts[k] += x
                        corrections += r.fp - sum(cp.values())
                else:
                    if (d, r.player) in blunder_at:
                        p["bench_blunders"] += 1
                    elif r.fp > 0:
                        p["bench_overflow"] += 1
                    else:
                        p["bench_zero"] += 1
        # who it cost: the one definition, over these days
        cost = ts.who_it_cost([(d, cday[d][0], cday[d][1]) for d in days if d in cday],
                              {d: D["by"].get((m, d), []) for d in days if d in cday})
        for n, e in cost.items():
            p = players[n]
            p["cost"] = dict(e, points=round(e["points"], 2))
        for p in players.values():
            p.setdefault("cost", {"missed": 0, "starts_lost": 0, "points": 0.0, "il_games": 0, "dead": 0, "over": [], "empty": 0})
            p["reasons"] = []
            for d in p["missed_dates"]:
                rs = I.reasons(p["name"], d)
                if rs and (not p["reasons"] or p["reasons"][-1] != rs):
                    p["reasons"].append(rs)
            st = p["start"]
            for s in (p["start"], p["bench"]):
                s["fpts"] = round(s["fpts"], 2)
            st["proj"] = pj["of"](p["name"]) if st["g"] else None
            st["grade"], st["pm"], st["ratio"] = grade(st["fpts"], st["proj"], st["g"], I.cfg)
        vsp = vs_proj.team({"players": players}, pj["of"])      # HL1: the card's pill's own sum
        T = {"counts": tot, "line": line, "players": players, "blunders": [x.to_dict() for x in blunders],
             "cat_points": {k: round(v, 4) for k, v in cat_pts.items()}, "corrections": round(corrections, 4),
             "no_line": round(no_line, 4), "vsp": vsp, "vs_projection": (vsp["points"] / vsp["proj"] - 1) if vsp["proj"] > 0 else None,
             "score": round(tot.starter_points, 2)}
        _check_team(T, where, m)
        out["teams"][m] = T
    _check_matchup(out, where)
    out["won"] = won_rows(out)
    out["absence_swing"] = _swing(out)
    out["mvp"], out["pog"] = _stars(out)
    return out


def _ident(cond: bool, what: str, where: str):
    if not cond:
        raise IdentityError(f"{where}: {what}")


def _close(x: float, y: float, tol: float = 0.011) -> bool:
    return abs(x - y) <= tol


def _check_team(T: dict, where: str, m: str) -> None:
    c, P = T["counts"], T["players"].values()
    w = f"{where} {m}"
    _ident(_close(sum(p["start"]["fpts"] for p in P), T["score"]),
           f"the Starters' FPTS add to {sum(p['start']['fpts'] for p in P):.2f}, the score is {T['score']:.2f}", w)
    _ident(_close(sum(p["start"]["pm"] for p in P if p["start"]["pm"] is not None), T["vsp"]["diff"]),
           "the Starters' +/- do not add to the team's vs proj", w)
    _ident(_close(sum(T["line"].values()), T["score"]), "the line score does not add to the score", w)
    _ident(sum(p["start"]["g"] for p in P) == c.starts, f"the box's starts are not team_stats' {c.starts}", w)
    _ident(sum(len(p["missed_dates"]) for p in P) == c.missed_games,
           f"the box's missed games are not team_stats' {c.missed_games}", w)
    _ident(sum(len(p["il_dates"]) for p in P) == c.il_games, f"the box's IL games are not team_stats' {c.il_games}", w)
    _ident(sum(p["cost"]["dead"] for p in P) == c.dead_starts,
           f"the box's dead starts are not team_stats' {c.dead_starts}", w)
    _ident(sum(p["cost"]["starts_lost"] for p in P) == c.starts_lost,
           f"the box's starts lost are not team_stats' {c.starts_lost}", w)
    _ident(_close(sum(p["bench"]["fpts"] for p in P), c.bench_points),
           f"the Bench's FPTS are not team_stats' bench points {c.bench_points:.2f}", w)
    _ident(sum(p["bench_blunders"] for p in P) == c.blunders, f"the box's blunders are not team_stats' {c.blunders}", w)
    _ident(sum(p["bench_overflow"] for p in P) == c.overflow, f"the box's overflow is not team_stats' {c.overflow}", w)
    _ident(_close(sum(T["cat_points"].values()) + T["corrections"] + T["no_line"], T["score"], 0.02),
           "the category points, corrections and lineless games do not add to the score", w)


def _check_matchup(out: dict, where: str) -> None:
    a, b = out["a"], out["b"]
    if set(out["teams"][a]["line"]) != set(out["teams"][b]["line"]):
        raise IdentityError(f"{where}: the two line scores cover different days")


def won_rows(out: dict) -> dict:
    """"Where it's being won": {"rows": [{key, label, a, b (points), diff (a -
    b), counts}], "diff", "sum"}: GROUPS by size, then the extra rows that are
    not zero. Their diffs add to the score difference (checked)."""
    a, b = out["a"], out["b"]
    A, B = out["teams"][a], out["teams"][b]
    rows = []
    for key, lab, cats in GROUPS:
        pa_ = sum(A["cat_points"][k] for k in cats)
        pb_ = sum(B["cat_points"][k] for k in cats)
        rows.append({"key": key, "label": lab, "a": pa_, "b": pb_, "diff": pa_ - pb_})
    rows.sort(key=lambda r: (-abs(r["diff"]), r["key"]))
    for key, lab in EXTRA_ROWS:
        pa_, pb_ = A[key], B[key]
        if abs(pa_) > 0.004 or abs(pb_) > 0.004:
            rows.append({"key": key, "label": lab, "a": pa_, "b": pb_, "diff": pa_ - pb_})
    diff = A["score"] - B["score"]
    tot = sum(r["diff"] for r in rows)
    _ident(_close(tot, diff, 0.02), f"the category rows add to {tot:.2f}, the score difference is {diff:.2f}",
           f"week {out['week']} {a} vs {b}")
    return {"rows": rows, "diff": diff, "sum": tot}


def _swing(out: dict) -> float:
    """(a's score + a's points lost) - (b's score + b's points lost): the
    matchup with each side given back its points lost."""
    a, b = out["a"], out["b"]
    A, B = out["teams"][a], out["teams"][b]
    return (A["score"] + A["counts"].points_lost) - (B["score"] + B["counts"].points_lost)


def _stars(out: dict) -> tuple:
    """(MVP, {manager: player of the game}): the top Starters' FPTS of the
    matchup and of each team (ties by name)."""
    best = {}
    for m, T in out["teams"].items():
        ps = [p for p in T["players"].values() if p["start"]["g"]]
        if ps:
            best[m] = sorted(ps, key=lambda p: (-p["start"]["fpts"], p["name"]))[0]["name"]
    if not best:
        return None, {}
    mvp_m = sorted(best, key=lambda m: (-out["teams"][m]["players"][best[m]]["start"]["fpts"], best[m]))[0]
    return {"manager": mvp_m, "player": best[mvp_m]}, best


# =============================================================================
# a week's matchups (every view: the week so far and each banked night)
# =============================================================================

def week_dates(I: Inputs, week: int) -> tuple:
    """(every date of the fantasy week, the banked ones)."""
    from datetime import timedelta
    W = I.S.weeks.get(int(week))
    if W is None:
        raise BoxScoreError(f"week {week} is not in the schedule")
    d0, d1 = date.fromisoformat(W.start), date.fromisoformat(W.end)
    allds = [(d0 + timedelta(days=i)).isoformat() for i in range((d1 - d0).days + 1)]
    return allds, [d for d in allds if d <= I.last]


def no_game_days(I: Inputs, days: list) -> list:
    """The days of `days` with no NBA game in the schedule (Nick 12-12: the
    Box score's day chips showed a no-game Wednesday as a tappable all-zeros
    night). A schedule that can't be read gives [] (the chips as before)."""
    get = getattr(getattr(I.S, "data", None), "get_nba_games_for_date", None)
    if get is None:
        return []
    from datetime import date as _d
    try:
        return [d for d in days if not get(_d.fromisoformat(d))]
    except Exception:                           # noqa: BLE001 -- soft: the chips as before
        return []


def week_views(I: Inputs, week: int) -> list:
    """[{"a", "b", "all_days", "banked", "final", "week": view or None, "days":
    {iso: view}}] for each matchup of `week` in the schedule's order."""
    W = I.S.weeks.get(int(week))
    if W is None:
        raise BoxScoreError(f"week {week} is not in the schedule")
    allds, banked = week_dates(I, week)
    off = no_game_days(I, allds)
    out = []
    for a, b in W.pairs:
        x = {"a": a, "b": b, "all_days": allds, "banked": banked, "final": banked == allds,
             "no_games": off, "week": None, "days": {}}
        if banked:
            x["week"] = view(I, week, a, b, banked)
            for d in banked:
                x["days"][d] = view(I, week, a, b, [d], label=d)
        out.append(x)
    return out
