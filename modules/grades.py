"""grades.py -- trade and draft grades for League > History (G0, 12-14).

Nick, 12-11: "For League -> History, for the Draft and Trades sections, would
be cool if we assigned trade grades to each team for each trade (past seasons
only) and how it turned out, and we could do the same for draft picks too
(24-25 and on only, ofc)". What a grade measures (12-11, 9:21 AM) and the mock
(claude/REDESIGN_MOCK_BATCH3_2026-12-13.md, approved 12-14): a letter per side
of each trade and per pick and per manager's draft, one plain line, chips
showing the parts; money/title counts only a little; letters against the
league's own history; a "Vs projection" column from 2026-27.

THE UNIT is fantasy points (Nick: "points vs slot"), in the one game set
draft_values.pick_game defines: a START for the manager whose log it is, in
that season's REGULAR SEASON, on a day he PLAYED. Bench points never count.
Missed games count against (a player who sat out scored nothing).

DRAFT PICKS (drafts in data/historical/DRAFT_ROUND_VALUES.json: the finished
keeper-era drafts whose order is trusted, 2024-25 on; modules/draft_values).
  points     the pick's points for the manager who drafted him (draft_values'
             pick_lines `fp`; his starts are the Games column).
  expected   draft_values' fitted total_fp curve, a + b*ln(t), read PER SLOT:
             t = round - 1/2 + (j - 1/2)/n for the j-th of the round's n picks,
             so round r spans [r - 1/2, r + 1/2) on the axis the curve was
             fitted on (round means at t = r). One curve pooled over every
             pick of every graded draft, never a slot's own 2-3 picks.
  vs slot    points / expected - 1 (the table's %).
  kept       kept for the next season by ANY manager (keeper_history): the
             pick became a keeper. Credit: grades.keeper_credit_points.
  value      points - expected + keeper credit. The pick's letter.
  A MANAGER'S DRAFT: the mean value of his picks, as a z-score against the
  league's graded picks (mean mu, sd sigma): z = (mean - mu) / (sigma/sqrt n),
  its percentile Phi(z) the letter (manager_draft = "mean_z"). So an average
  of 7 picks is judged against how much an average of 7 picks varies, and a
  manager with a traded-in extra pick is neither helped nor hurt by the count.

TRADES (past seasons; data/historical/all_trades.json), each side apart:
  (a) season points: what his incoming players scored in HIS starts from the
      trade's first day to the end of that regular season, minus what his
      outgoing players scored in the OTHER side's starts over the same span
      (= the other side's incoming). A player counts only on the days the
      log has him on that roster, so a re-trade or a drop ends his count.
      Past seasons had no effective-Monday rule (LEAGUE_RULES rule 13 is
      2026-27's): Yahoo applied the trade and the log shows the day.
  (b) keepers: incoming players he kept for the next season, at the keeper
      credit each, net of the keepers the other side kept from it.
  (c) picks: what each traded pick became, by (1)'s measure in absolute
      terms: the drafted player's points for the manager who used it, plus
      the keeper credit if he was kept. A pick into a keeper-era draft that
      is not graded (order punted, 2021-22 to 2023-24; or not finished) is
      the curve's expected points at its slot (or round), marked "est.". A
      pick for a 2020 or earlier draft is listed, not valued (LEAGUE_RULES).
      Net of the picks the other side got.
  (d) money: his net dollars that season, both pots (modules/money; the
      season's standings), times grades.trade_weights.money_points_per_dollar.
      His own, not net: it is the "a little for money or a title" Nick kept.
  The side's value is w_points*(a) + (b) + w_picks*(c) + (d). Every chip
  carries one part's value and the chips sum to the value.

LETTERS: A+ to F by percentile against the league's own history
(grades.letters: [letter, lowest percentile]): picks against every graded
pick, trade sides against every graded trade side. Percentile = share of the
reference below the value, ties counting half.

VS PROJECTION (2026-27 on; grades.preseason_projection names each season's
opening-day PLAYERLIST snapshot): the player's actual points over the
fantasy regular season (data/player_actuals.json, every game) against
Yahoo's preseason total pro-rated to his NBA team's games in that span. A
season with no snapshot named returns None (a dash). WHILE THE SEASON RUNS
the span ends at the last day the actuals hold (R3), so points so far meet
the projection for his team's games so far, never the whole season's.

THE STORED FILE (R3): data/historical/GRADES.json, public history like
DRAFT_ROUND_VALUES.json. build() grades everything once, at the season reset
(scripts/build_grades.py; modules/season_reset's "grades" step, and again
when the new draft's keepers are recorded), and the hub reads the file through load(): it
never grades. A finished season's Vs projection is carried over from the
file it was first stored in (its daily points leave data/ at the reset).

A missing config key RAISES (GradesConfigError); nothing is defaulted.
"""
from __future__ import annotations

import json
import math
import re
from pathlib import Path
from typing import Callable, Dict, List, Optional

ROOT = Path(__file__).resolve().parents[1]
FILE = Path("data") / "historical" / "GRADES.json"
SCHEMA = 1
MINUS = "−"
ARROW = "→"
MANAGER_DRAFT_METHODS = ("mean_z",)
TRADE_WEIGHT_KEYS = ("season_points", "picks", "money_points_per_dollar")
_NUM = re.compile(r"\d[\d,]*(?:\.\d+)?")


class GradesError(RuntimeError):
    pass


class GradesConfigError(GradesError):
    """A grades rule is missing or malformed in league_config.json."""


# =============================================================================
# config
# =============================================================================

def rules(cfg: Optional[dict] = None) -> dict:
    """The grades block, validated. Every key required; nothing defaulted."""
    if cfg is None:
        from .data_loader import _LEAGUE_CONFIG as cfg
    g = cfg.get("grades")
    if not isinstance(g, dict):
        raise GradesConfigError("league_config.json has no grades block")
    for k in ("keeper_credit_points", "trade_weights", "letters", "manager_draft", "preseason_projection"):
        if k not in g:
            raise GradesConfigError(f"league_config grades.{k} is not set; the engine will not guess it")
    kc = g["keeper_credit_points"]
    if isinstance(kc, bool) or not isinstance(kc, (int, float)) or kc < 0:
        raise GradesConfigError(f"grades.keeper_credit_points {kc!r} is not a non-negative number")
    tw = g["trade_weights"]
    if not isinstance(tw, dict):
        raise GradesConfigError("grades.trade_weights is not an object")
    for k in TRADE_WEIGHT_KEYS:
        v = tw.get(k)
        if k not in tw:
            raise GradesConfigError(f"grades.trade_weights.{k} is not set")
        if isinstance(v, bool) or not isinstance(v, (int, float)) or v < 0:
            raise GradesConfigError(f"grades.trade_weights.{k} {v!r} is not a non-negative number")
    if g["manager_draft"] not in MANAGER_DRAFT_METHODS:
        raise GradesConfigError(f"grades.manager_draft {g['manager_draft']!r} is not one of {MANAGER_DRAFT_METHODS}")
    cuts = g["letters"]
    if not isinstance(cuts, list) or len(cuts) < 2:
        raise GradesConfigError("grades.letters needs at least two [letter, lowest percentile] pairs")
    prev = None
    for c in cuts:
        if (not isinstance(c, list) or len(c) != 2 or not isinstance(c[0], str)
                or isinstance(c[1], bool) or not isinstance(c[1], (int, float))):
            raise GradesConfigError(f"grades.letters entry {c!r} is not [letter, percentile]")
        if prev is not None and not c[1] < prev:
            raise GradesConfigError("grades.letters' percentiles must fall strictly, best letter first")
        prev = c[1]
    if cuts[-1][1] != 0:
        raise GradesConfigError("grades.letters' last (lowest) letter must start at percentile 0")
    if len({c[0] for c in cuts}) != len(cuts):
        raise GradesConfigError("grades.letters repeats a letter")
    pp = g["preseason_projection"]
    if not isinstance(pp, dict):
        raise GradesConfigError("grades.preseason_projection is not an object {season: snapshot path}")
    return g


# =============================================================================
# letters and formatting
# =============================================================================

def percentile(value: float, reference: List[float]) -> float:
    """Share of `reference` below `value` (ties count half), 0-100."""
    if not reference:
        raise GradesError("a letter needs a reference distribution; it is empty")
    below = sum(1 for r in reference if r < value)
    same = sum(1 for r in reference if r == value)
    return 100.0 * (below + 0.5 * same) / len(reference)


def letter(pct: float, cuts: list) -> str:
    """The first letter whose lowest percentile `pct` reaches."""
    for name, lo in cuts:
        if pct >= lo:
            return name
    raise GradesError(f"percentile {pct} is below every letter")      # cuts end at 0: unreachable


def phi(z: float) -> float:
    return 0.5 * (1.0 + math.erf(z / math.sqrt(2.0)))


def signed(v: float) -> str:
    """+1,240.5 / −1,240.5 / 0.0: DEC1's one decimal (hub_v2/text.signed1; was whole, "±0")."""
    from .hub_v2.text import signed1
    return signed1(v)


def pct_text(x: float) -> str:
    """+71.6% / −52.0% / 0.0%: DEC1's one decimal (hub_v2/text.pct_signed1; was whole, "±0%")."""
    from .hub_v2.text import pct_signed1
    return pct_signed1(100 * x)


def numbers_in(text: str) -> List[str]:
    """Every number token in a text (for the line-equals-chips check)."""
    return _NUM.findall(text)


# =============================================================================
# the curve: draft_values' total_fp fit, read per slot
# =============================================================================

def curve_ab(table: dict) -> tuple:
    c = table["measures"]["total_fp"]["curve"]
    if c.get("form") != "a + b * ln(round)":
        raise GradesError(f"draft_values' total_fp curve is {c.get('form')!r}, not 'a + b * ln(round)'")
    return float(c["a"]), float(c["b"])


def slot_position(rnd: int, j: int, n: int) -> float:
    """The j-th of n picks in round `rnd` on the curve's round axis."""
    if not (1 <= j <= n):
        raise GradesError(f"slot {j} of {n} picks in round {rnd}")
    return int(rnd) - 0.5 + (j - 0.5) / n


def expected(table: dict, rnd: int, j: Optional[int] = None, n: Optional[int] = None) -> float:
    """Expected points: at the slot when (j, n) is given, else at the round."""
    a, b = curve_ab(table)
    t = float(rnd) if j is None else slot_position(rnd, j, n)
    return a + b * math.log(t)


# =============================================================================
# draft grades
# =============================================================================

def pick_rows(table: dict, kept_next: Dict[str, Optional[dict]], canon: Dict[str, Callable],
              rules_: dict, slots_per_round: Callable[[str, int], int]) -> list:
    """Every graded pick: {season, round, j, slot, pick_number, manager,
    player, points, games, expected, vs_slot, kept, kept_by, keeper_round,
    keeper_credit, value}. kept_next[season]: {canon name: (manager, round)}
    of the next season's keepers, or None when not decided yet (kept None).
    canon[season]: name -> the log spelling."""
    K = float(rules_["keeper_credit_points"])
    lines = sorted(table["lines"], key=lambda ln: (ln["season"], int(ln["pick_number"])))
    seen: dict = {}
    out = []
    for ln in lines:
        s, r = ln["season"], int(ln["round"])
        seen[(s, r)] = seen.get((s, r), 0) + 1
        j = seen[(s, r)]
        n = slots_per_round(s, r)
        exp = expected(table, r, j, n)
        kn = kept_next.get(s)
        if kn is None:
            kept, by, krd = None, None, None
        else:
            hit = kn.get(canon[s](ln["player"]))
            kept, by, krd = (hit is not None), (hit[0] if hit else None), (hit[1] if hit else None)
        credit = K if kept else 0.0
        fp = float(ln["fp"])
        out.append({"season": s, "round": r, "j": j, "slot": f"{r}.{j:02d}", "pick_number": int(ln["pick_number"]),
                    "manager": ln["manager"], "player": ln["player"], "points": fp, "games": int(ln["starts"]),
                    "expected": exp, "vs_slot": fp / exp - 1.0, "kept": kept, "kept_by": by, "keeper_round": krd,
                    "keeper_credit": credit, "value": fp - exp + credit})
    for s, r in seen:
        if seen[(s, r)] != slots_per_round(s, r):
            raise GradesError(f"{s} round {r}: {seen[(s, r)]} live picks, the round holds {slots_per_round(s, r)}")
    return out


def grade_picks(picks: list, rules_: dict) -> list:
    """Letters on pick_rows' output, against all of them."""
    ref = [p["value"] for p in picks]
    for p in picks:
        p["pct"] = percentile(p["value"], ref)
        p["letter"] = letter(p["pct"], rules_["letters"])
    return picks


def manager_drafts(picks: list, rules_: dict) -> list:
    """One grade per (season, manager), from his graded picks (grade_picks'
    output): mean value per pick as a z-score against every graded pick."""
    vals = [p["value"] for p in picks]
    if len(vals) < 2:
        raise GradesError("a manager's draft grade needs at least two graded picks in the reference")
    mu = math.fsum(vals) / len(vals)
    sd = math.sqrt(math.fsum((v - mu) ** 2 for v in vals) / (len(vals) - 1))
    if sd <= 0:
        raise GradesError("every graded pick has the same value: no spread to grade against")
    by: dict = {}
    for p in picks:
        by.setdefault((p["season"], p["manager"]), []).append(p)
    out = []
    for (s, m), ps in sorted(by.items()):
        n = len(ps)
        mean = math.fsum(p["value"] for p in ps) / n
        z = (mean - mu) / (sd / math.sqrt(n))
        pct = 100.0 * phi(z)
        beat = sum(1 for p in ps if p["points"] > p["expected"])
        kept = [p for p in ps if p["kept"]]
        best = max(ps, key=lambda p: (p["value"], -p["pick_number"]))
        chips = [
            {"key": "per_pick", "value": mean, "text": f"Per pick {signed(mean)} vs slot"},
            {"key": "beat", "value": beat, "text": f"Beat slot: {beat} of {n}"},
            {"key": "kept", "value": len(kept), "text": f"Kept: {len(kept)}"},
            {"key": "best", "value": best["vs_slot"], "text": f"Best: {best['player']} {best['slot']} {pct_text(best['vs_slot'])}"},
        ]
        bits = [f"{beat} of {n} picks beat their slot"]
        if any(p["kept"] is None for p in ps):
            bits.append("keepers not chosen yet")
        elif kept:
            bits.append(f"{len(kept)} kept ({', '.join(p['player'] for p in kept)})")
        else:
            bits.append("none kept")
        bits.append(f"best {best['player']} ({best['slot']}, {pct_text(best['vs_slot'])})")
        out.append({"season": s, "manager": m, "picks": n, "mean": mean, "z": z, "pct": pct,
                    "letter": letter(pct, rules_["letters"]), "chips": chips, "line": "; ".join(bits) + ".",
                    "best": best["player"], "worst": min(ps, key=lambda p: (p["value"], p["pick_number"]))["player"]})
    return out


# =============================================================================
# trade grades
# =============================================================================

def side_points(rows: list, manager: str, players: set, first_day: str, reg: int) -> tuple:
    """(points, starts): `players`' points in `manager`'s starts from
    first_day through the regular season (draft_values.pick_game's set)."""
    from .draft_values import pick_game
    pts, n = [], 0
    for r in rows:
        if r["manager"] == manager and r["player_name"] in players and r["date"] >= first_day and pick_game(r, reg):
            pts.append(float(r["fantasy_points"]))
            n += 1
    return math.fsum(pts), n


def _money_chip(net_dollars: Optional[float], titles: tuple, w: float) -> Optional[dict]:
    if net_dollars is None:
        return None
    lc, pc = titles
    v = w * float(net_dollars)
    word = ("League and Playoff Champion" if lc and pc else "League Champion" if lc
            else "Playoff Champion" if pc else "Money")
    return {"key": "money", "value": v, "text": f"{word} {_money_signed(v)}"}


def _money_signed(v: float) -> str:
    """The money chip's net, whole dollars (DEC1: money stays whole where it's a pot; the chip is his
    net dollars that season, at money_points_per_dollar): "+90", "\u221275", "\u00b10"."""
    n = int(round(v))
    if n == 0:
        return "\u00b10"
    return ("+" if n > 0 else MINUS) + f"{abs(n):,}"


def trade_side(t: dict, me: str, other: str, *, got: Dict[str, set], points: Dict[str, float],
               keepers: Optional[Dict[str, list]], picks: Dict[str, list], money: Optional[Dict[str, float]],
               titles: Dict[str, tuple], rules_: dict) -> dict:
    """One side's grade inputs, chips and line. picks[m]: [(value, text,
    valued)] for the picks m got; keepers[m]: incoming players m kept next
    season (None: no keeper decision, or not decided yet)."""
    tw = rules_["trade_weights"]
    K = float(rules_["keeper_credit_points"])
    chips = []
    pnet = float(tw["season_points"]) * (points[me] - points[other])
    chips.append({"key": "points", "value": pnet, "text": f"Season points {signed(pnet)}"})
    kv = None
    if keepers is not None:
        kv = K * (len(keepers[me]) - len(keepers[other]))
        if keepers[me] or keepers[other]:
            names = ", ".join(keepers[me]) if keepers[me] else "none"
            chips.append({"key": "keepers", "value": kv, "text": f"Kept: {names} {signed(kv)}"})
    dv = None
    if picks[me] or picks[other]:
        mine = math.fsum(v for v, _t, ok in picks[me] if ok)
        theirs = math.fsum(v for v, _t, ok in picks[other] if ok)
        dv = float(tw["picks"]) * (mine - theirs)
        names = "; ".join(tx for _v, tx, _ok in picks[me]) if picks[me] else "none"
        chips.append({"key": "picks", "value": dv, "text": f"Picks: {names} {signed(dv)}"})
    mc = _money_chip(None if money is None else money.get(me), titles.get(me, (False, False)),
                     float(tw["money_points_per_dollar"]))
    if mc is not None:
        chips.append(mc)
    value = math.fsum(c["value"] for c in chips)
    # the line: each clause from a chip, so every number in it is a chip's
    got_players = sorted(got.get(me) or [])
    who = ", ".join(got_players) if got_players else "No players back"
    bits = [f"{who}: {signed(pnet)} season points against what he gave up"]
    if keepers is not None and (keepers[me] or keepers[other]):
        bits.append(f"kept {', '.join(keepers[me])}" if keepers[me] else f"{other} kept {', '.join(keepers[other])}")
    if dv is not None and picks[me] and any(ok for _v, _t, ok in picks[me] + picks[other]):
        est = any("(est.)" in tx for _v, tx, _ok in picks[me])
        bits.append(f"picks {signed(dv)}" + (" (est.)" if est else ""))
    if mc is not None and mc["key"] == "money" and not mc["text"].startswith("Money"):
        bits.append(mc["text"].rsplit(" ", 1)[0] + " that season")
    line = "; ".join(bits)
    return {"manager": me, "other": other, "got": got_players, "picks_got": [tx for _v, tx, _ok in picks[me]],
            "kept": None if keepers is None else list(keepers[me]), "points_in": points[me], "points_out": points[other],
            "chips": chips, "value": value, "line": line + "."}


def grade_sides(trades: list, rules_: dict) -> list:
    """Letters on every graded side, against all of them (in place)."""
    ref = [s["value"] for t in trades for s in t["sides"].values()]
    for t in trades:
        for s in t["sides"].values():
            s["pct"] = percentile(s["value"], ref)
            s["letter"] = letter(s["pct"], rules_["letters"])
    return trades


# =============================================================================
# vs projection (2026-27 on)
# =============================================================================

def vs_projection(actual_days: Dict[str, list], proj_total: float, span: tuple, team_games_span: int,
                  team_games_season: int) -> dict:
    """{"actual", "projected", "pct"}: actual points over the span's days
    (actual_days {YYYY-MM-DD: [points, games]}) against the preseason total
    pro-rated to his NBA team's games in the span."""
    if team_games_season <= 0:
        raise GradesError("a team with no games in the season")
    d0, d1 = span
    act = math.fsum(float(v[0]) for d, v in actual_days.items() if d0 <= d <= d1)
    proj = float(proj_total) * team_games_span / team_games_season
    return {"actual": act, "projected": proj, "pct": (act / proj - 1.0) if proj > 0 else None}


# =============================================================================
# the real data
# =============================================================================

class Context:
    """Everything the grades read, loaded once (read only)."""

    def __init__(self, root=ROOT, cfg: Optional[dict] = None):
        from . import keeper_history as kh, draft_values as DV, draft_history as DH, trade_picks as TP
        from .data_loader import CURRENT_SEASON
        self.root = Path(root)
        if cfg is None:
            from .data_loader import _LEAGUE_CONFIG as cfg
        self.cfg = cfg
        self.rules = rules(cfg)
        self.current = CURRENT_SEASON
        self.inputs = kh.Inputs.load(self.root)
        self.table = DV.load(self.root)
        self.teams = len(cfg["managers"])
        self.names = {s: kh.Names(rows) for s, rows in self.inputs.log.items()}
        drafts = {}
        for s, rows in self.inputs.picks.items():
            if DH.order_trusted(s) and rows and all(r.get("pick_number") is not None for r in rows):
                drafts[s] = rows
        self.became = TP.Became(drafts)
        self.drafts = drafts
        self.standings = json.loads((self.root / "data" / "historical" / "all_standings.json").read_text(encoding="utf-8"))
        self._kept: dict = {}

    # ---- names, keepers
    def canon(self, season: str) -> Callable:
        nm = self.names.get(season)
        if nm is None:
            raise GradesError(f"{season} has no league log")
        return lambda n, pid=None: nm.canon(n, pid) or n

    def kept_for(self, decision: str) -> Optional[dict]:
        """{canon name (previous season's log): (manager, Yahoo round)} kept
        FOR `decision`; None when that draft has no keepers on file yet."""
        from . import keeper_history as kh, draft_history as DH
        if decision in self._kept:
            return self._kept[decision]
        if not DH.keeper_era(decision) or not any(p.get("is_keeper") for p in self.inputs.picks.get(decision, [])):
            self._kept[decision] = None
            return None
        ks = kh.keepers_of(self.inputs, decision)
        canon = self.canon(kh.prev_season(decision))
        rnd = {}
        for p in self.inputs.picks[decision]:
            if p.get("is_keeper"):
                rnd[(p["manager"], canon(p["player_name"], p.get("player_key")))] = p.get("round")
        out = {n: (m, rnd.get((m, n))) for m, names in ks.items() for n in names}
        self._kept[decision] = out
        return out

    def slots_per_round(self, season: str, rnd: int) -> int:
        from . import draft_history as DH
        return DH.picks_in_round(season, rnd, self.teams, self.cfg)

    # ---- draft grades
    def draft_grades(self) -> tuple:
        from . import keeper_history as kh
        seasons = sorted({ln["season"] for ln in self.table["lines"]})
        kept_next = {s: self.kept_for(kh.next_season(s)) for s in seasons}
        canon = {s: self.canon(s) for s in seasons}
        picks = grade_picks(pick_rows(self.table, kept_next, canon, self.rules, self.slots_per_round), self.rules)
        return picks, manager_drafts(picks, self.rules)

    # ---- a traded pick's value
    def pick_value(self, p: dict, graded: Dict[tuple, dict]) -> tuple:
        """(value, text, valued) for a traded pick: (c) of the trade recipe."""
        from . import draft_history as DH, trade_picks as TP
        label = TP.pick_label(p)
        if not DH.keeper_era(p["draft"]):
            return 0.0, f"{label} (not valued)", False
        hit = self.became.row(p)
        if hit is not None:
            name, rnd, j = hit["player_name"], int(p["round"]), hit["in_round"]
            slot = TP.slot_text(rnd, j)
            row = graded.get((p["draft"], slot))
            if row is not None:
                if row["player"] != name:
                    raise GradesError(f"{label}: Became says {name}, the graded draft says {row['player']} at {slot}")
                v = row["points"] + row["keeper_credit"]
                kept = " (kept)" if row["kept"] else ""
                return v, f"{label} {ARROW} {name}{kept}", True
            v = expected(self.table, rnd, j, self.slots_per_round(p["draft"], rnd))
            return v, f"{label} {ARROW} {name} (est.)", True
        return expected(self.table, int(p["round"])), f"{label} (est.)", True

    # ---- money and titles
    def money(self, season: str) -> tuple:
        """({manager: net dollars}, {manager: (League Champion, Playoff Champion)})."""
        from . import money as MO
        from .season_outcomes import bracket as bracket_of, league_champion, playoff_champion
        rows = [r for r in self.standings if r["season"] == season]
        if len(rows) != self.teams:
            raise GradesError(f"{season}: all_standings has {len(rows)} rows, not {self.teams}")
        order = [r["manager"] for r in sorted(rows, key=lambda r: int(r["regular_season_rank"]))]
        bracket = None
        if (self.cfg["season_structure"].get(season) or {}).get("bracket") is not False:
            try:
                bracket = bracket_of({r["manager"]: r["playoff_rank"] for r in rows})
            except ValueError as e:
                raise GradesError(f"{season}: {e}") from None
        nets = MO.nets(season, order, bracket, self.cfg)
        lc, pc = league_champion(rows), playoff_champion(rows)
        return ({m: float(v["regular"] or 0) + float(v["playoffs"] or 0) for m, v in nets.items()},
                {m: (m == lc, m == pc) for m in nets})

    # ---- trade grades
    def trade_grades(self, picks: list) -> list:
        from . import keeper_history as kh, draft_values as DV, trade_picks as TP
        graded = {(p["season"], p["slot"]): p for p in picks}
        out = []
        for t in self.inputs.trades:
            s = t["season"]
            if s >= self.current:
                continue
            first, _last = kh.trade_dates(t.get("date"), s)
            ma, mb = t["trader_manager"], t["tradee_manager"]
            canon = self.canon(s)
            got = {ma: set(), mb: set()}
            for mv in t.get("players") or []:
                if mv["to_manager"] not in got or mv["from_manager"] not in got:
                    raise GradesError(f"{s} {first}: {mv['player_name']} moves outside {ma} and {mb}")
                got[mv["to_manager"]].add(canon(mv["player_name"]))
            reg = DV.regular_through(s)
            rows = self.inputs.log[s]
            pts = {m: side_points(rows, m, got[m], first, reg)[0] for m in (ma, mb)}
            kn = self.kept_for(kh.next_season(s))
            keepers = None if kn is None else {
                m: sorted(n for n in got[m] if kn.get(n, (None,))[0] == m) for m in (ma, mb)}
            plist = t["draft_picks"] if "draft_picks" in t else TP.label_picks(t, s)
            pk = {ma: [], mb: []}
            for p in plist:
                if p["to_manager"] not in pk:
                    raise GradesError(f"{s} {first}: a pick goes to {p['to_manager']}, not {ma} or {mb}")
                pk[p["to_manager"]].append(self.pick_value(p, graded))
            money, titles = self.money(s)
            sides = {m: trade_side(t, m, o, got=got, points=pts, keepers=keepers, picks=pk, money=money,
                                   titles=titles, rules_=self.rules)
                     for m, o in ((ma, mb), (mb, ma))}
            out.append({"key": trade_key(t), "season": s, "date": str(t.get("date")), "first": first, "a": ma, "b": mb,
                        "sides": sides})
        return grade_sides(out, self.rules)

    # ---- vs projection
    def projection(self, season: str) -> Optional["Projection"]:
        """projection_for() on this context's folder, config and rules."""
        return projection_for(season, self.root, self.cfg, self.rules)


# =============================================================================
# vs projection: the season's files (no Context: the hub build needs only this)
# =============================================================================

class Projection:
    """One season's Vs projection: call it with a name -> vs_projection()'s
    dict, or None (a dash: no preseason projection or no daily points for
    him). `through`: the last day counted; `so_far`: the season still runs."""

    def __init__(self, season: str, proj, days, span: tuple, through: str, span_n, season_n):
        self.season, self.span, self.through = season, span, through
        self.so_far = through < span[1]
        self._proj, self._days, self._span_n, self._season_n = proj, days, span_n, season_n

    def __call__(self, name: str) -> Optional[dict]:
        p, d = self._proj.get(name), self._days.get(name)
        if p is None or d is None:
            return None
        tm, tot = p
        return vs_projection(d, tot, (self.span[0], self.through), self._span_n[tm], self._season_n[tm])


def _season_json(root: Path, season: str, rel: str, season_of: Callable) -> dict:
    """A season's own copy of a per-season file: the live one while it is
    still that season's, else the reset's archive/<season>/ copy."""
    for p in (root / rel, root / "archive" / season / rel):
        if p.is_file():
            blob = json.loads(p.read_text(encoding="utf-8"))
            if season_of(blob) == season:
                return blob
    raise GradesError(f"no {season} copy of {rel}, live or in archive/{season}/")


def projection_for(season: str, root=ROOT, cfg: Optional[dict] = None, rules_: Optional[dict] = None
                   ) -> Optional[Projection]:
    """The season's Projection, or None for a season with no preseason
    PLAYERLIST snapshot named in grades.preseason_projection, or with no day
    played yet. Reads the snapshot, that season's daily points, its fantasy
    calendar and its NBA schedule (real games only); the closed season's from
    archive/<season>/ once the reset has moved them."""
    root = Path(root)
    if cfg is None:
        from .data_loader import _LEAGUE_CONFIG as cfg
    rules_ = rules(cfg) if rules_ is None else rules_
    rel = rules_["preseason_projection"].get(season)
    if rel is None:
        return None
    import pandas as pd
    from . import nba_schedule as NS
    from .data_loader import PlayerIndex
    path = next((p for p in (root / rel, root / "archive" / season / rel) if p.is_file()), None)
    if path is None:
        raise GradesError(f"grades.preseason_projection names {rel} for {season}: no such file")
    snap = pd.read_excel(path)
    for col in ("player_name", "player_nba_team", "player_total_proj_FP"):
        if col not in snap.columns:
            raise GradesError(f"{rel} has no {col} column")
    proj = PlayerIndex()
    for n, tm, tot in zip(snap["player_name"], snap["player_nba_team"], snap["player_total_proj_FP"]):
        if isinstance(n, str) and tot == tot:
            proj[n] = (str(tm), float(tot))
    from .player_actuals import counted                 # the NBA Cup final is no game (12-23, bug hunt B9)
    act = counted(_season_json(root, season, "data/player_actuals.json", lambda b: b.get("season")))
    days, last = PlayerIndex(), ""
    for rec in act["players"].values():
        days[rec["name"]] = rec["days"]
        last = max([last, *rec["days"]])
    sched = _season_json(root, season, "config/SCHEDULE.json", lambda b: short_season(b.get("season_year")))
    reg = int(cfg["season_structure"][season]["regular_through"])
    wk = {int(w["week"]): w for w in sched["weeks"]}
    span = (str(wk[1]["start_date"])[:10], str(wk[reg]["end_date"])[:10])
    through = min(last, span[1])
    if through < span[0]:
        return None
    games = NS.read_raw(NS.schedule_path(root, {"season": {"nba_schedule_file": f"data/nba_schedule_{season}.json"}}))["games"]
    return Projection(season, proj, days, span, through,
                      NS.team_counts([g for g in games if span[0] <= str(g["date"])[:10] <= through]),
                      NS.team_counts(games))


def short_season(label) -> str:
    """'2026-2027' or '2026-27' -> '2026-27' (SCHEDULE.json's season_year)."""
    m = re.fullmatch(r"(\d{4})-(?:\d{2})?(\d{2})", str(label))
    return f"{m.group(1)}-{m.group(2)}" if m else str(label)


# =============================================================================
# the stored file (R3)
# =============================================================================

PICK_FIELDS = ("season", "pick_number", "round", "slot", "manager", "player", "letter", "pct", "value", "points",
               "games", "expected", "vs_slot", "kept", "kept_by", "keeper_round", "keeper_credit")
MANAGER_FIELDS = ("season", "manager", "letter", "pct", "line", "chips", "picks", "mean", "z")
TRADE_FIELDS = ("key", "season", "date", "first", "a", "b", "sides")
SIDE_FIELDS = ("manager", "other", "letter", "pct", "value", "line", "chips", "got", "picks_got", "kept",
               "points_in", "points_out")
CONFIG_KEYS = ("keeper_credit_points", "trade_weights", "letters", "manager_draft", "preseason_projection")


def trade_key(t: dict) -> str:
    """One trade of all_trades.json: its season, date, managers and the
    players moved (two trades can share a day and both managers)."""
    moved = sorted(f"{p['player_name']}>{p['to_manager']}" for p in t.get("players") or [])
    return "|".join([str(t["season"]), str(t.get("date")), t["trader_manager"], t["tradee_manager"], *moved])


def _rounded(x):
    """Floats at 6 decimals: the file is the same on every Python and OS."""
    if isinstance(x, bool) or x is None or isinstance(x, (int, str)):
        return x
    if isinstance(x, float):
        return round(x, 6) + 0.0
    if isinstance(x, dict):
        return {k: _rounded(v) for k, v in x.items()}
    return [_rounded(v) for v in x]


def _vs_projection_rows(ctx: "Context", season: str, previous: Optional[dict]) -> dict:
    """{player: vs_projection()} for everyone in a finished draft, keepers
    too; {} for a season before the preseason projections were kept."""
    if season not in ctx.rules["preseason_projection"]:
        return {}
    had = ((previous or {}).get("vs_projection") or {}).get(season)
    if had:
        return had                           # final since the reset that closed the season
    fn = ctx.projection(season)
    if fn is None or fn.so_far:
        raise GradesError(f"{season} is graded, but its daily points don't cover its regular season: "
                          "its Vs projection would not be final")
    out = {p["player_name"]: fn(p["player_name"]) for p in ctx.inputs.picks[season]}
    return {n: v for n, v in out.items() if v is not None}


def build(root=ROOT, cfg: Optional[dict] = None, *, built_at: str, previous: Optional[dict] = None) -> dict:
    """GRADES.json's object. previous: the file as it stands (load()), for a
    finished season's Vs projection."""
    ctx = Context(root, cfg)
    picks, managers = ctx.draft_grades()
    trades = ctx.trade_grades(picks)
    drafts = sorted({p["season"] for p in picks})
    obj = {"schema": SCHEMA, "built_at": built_at,
           "note": ("Trade and draft grades (modules/grades.py says how). Built by scripts/build_grades.py at the "
                    "season reset; the hub reads it and grades nothing."),
           "config": {k: ctx.rules[k] for k in CONFIG_KEYS}, "drafts": drafts,
           "picks": [{k: p[k] for k in PICK_FIELDS} for p in picks],
           "managers": [{k: m[k] for k in MANAGER_FIELDS} for m in managers],
           "trades": [dict({k: t[k] for k in TRADE_FIELDS},
                           sides={m: {k: s[k] for k in SIDE_FIELDS} for m, s in t["sides"].items()}) for t in trades],
           "vs_projection": {s: _vs_projection_rows(ctx, s, previous) for s in drafts}}
    return check(_rounded(obj))


def same_grades(a: Optional[dict], b: Optional[dict]) -> bool:
    """Equal but for when they were built."""
    def strip(o):
        return None if o is None else {k: v for k, v in o.items() if k != "built_at"}
    return strip(a) == strip(b)


def dumps(obj: dict) -> str:
    return json.dumps(obj, indent=1, ensure_ascii=False) + "\n"


def _need(row, fields, what: str) -> None:
    missing = [k for k in fields if not isinstance(row, dict) or k not in row]
    if missing:
        raise GradesError(f"{FILE.name}: {what} lacks {', '.join(missing)}")


def check(obj) -> dict:
    """The file's object, checked. RAISES GradesError: another schema, a
    field missing, a letter off its own scale, a draft whose managers and
    picks differ, a trade not two-sided, or chips that don't sum to the
    side's value."""
    _need(obj, ("schema", "built_at", "config", "drafts", "picks", "managers", "trades", "vs_projection"), "the file")
    if obj["schema"] != SCHEMA:
        raise GradesError(f"{FILE.name} is schema {obj['schema']}, not {SCHEMA}")
    _need(obj["config"], CONFIG_KEYS, "config")
    scale = {c[0] for c in obj["config"]["letters"]}

    def lettered(row, what):
        if row["letter"] not in scale:
            raise GradesError(f"{FILE.name}: {what} has the letter {row['letter']!r}, not one of its scale's")

    for p in obj["picks"]:
        _need(p, PICK_FIELDS, "a pick")
        lettered(p, f"{p['season']} {p['slot']}")
    for m in obj["managers"]:
        _need(m, MANAGER_FIELDS, "a manager's draft")
        lettered(m, f"{m['manager']}'s {m['season']} draft")
    by_pick = {(p["season"], p["manager"]) for p in obj["picks"]}
    if by_pick != {(m["season"], m["manager"]) for m in obj["managers"]} or {s for s, _m in by_pick} != set(obj["drafts"]):
        raise GradesError(f"{FILE.name}: the managers' drafts are not the graded picks' managers and drafts")
    if len({(p["season"], p["pick_number"]) for p in obj["picks"]}) != len(obj["picks"]):
        raise GradesError(f"{FILE.name} grades one pick twice")
    if len({t.get("key") for t in obj["trades"]}) != len(obj["trades"]):
        raise GradesError(f"{FILE.name}: two trades share a key")
    for t in obj["trades"]:
        _need(t, TRADE_FIELDS, "a trade")
        if set(t["sides"]) != {t["a"], t["b"]}:
            raise GradesError(f"{FILE.name}: {t['key']} has the sides {sorted(t['sides'])}")
        for s in t["sides"].values():
            _need(s, SIDE_FIELDS, f"a side of {t['key']}")
            lettered(s, t["key"])
            if abs(math.fsum(c["value"] for c in s["chips"]) - s["value"]) > 0.001:
                raise GradesError(f"{FILE.name}: {t['key']}: {s['manager']}'s chips don't sum to his value")
    if set(obj["vs_projection"]) != set(obj["drafts"]):
        raise GradesError(f"{FILE.name}: vs_projection is for {sorted(obj['vs_projection'])}, not {obj['drafts']}")
    return obj


def load(root=ROOT) -> Optional[dict]:
    """The stored grades, checked; None when there is no file. A file that
    isn't JSON or fails check() RAISES GradesError."""
    p = Path(root) / FILE
    if not p.is_file():
        return None
    try:
        obj = json.loads(p.read_text(encoding="utf-8"))
    except ValueError as e:
        raise GradesError(f"{FILE.name} is not JSON: {e}") from None
    return check(obj)


def write(root=ROOT, cfg: Optional[dict] = None, *, built_at: str) -> tuple:
    """(object, changed): build and store the file. When only built_at would
    change, the file stays as it is."""
    old = load(root)
    obj = build(root, cfg, built_at=built_at, previous=old)
    if same_grades(old, obj):
        return old, False
    (Path(root) / FILE).write_text(dumps(obj), encoding="utf-8", newline="\n")
    return obj, True
