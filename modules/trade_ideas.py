"""
trade_ideas.py -- V3: Advice suggests trades (claude/HANDOFF_V3_ADVICE_TRADE_IDEAS_2026-12-11.md; Nick's
answers DESIGN_DECISIONS_2026-12-10.md "V3"; ADVICE_V2_DESIGN decision 5).

    Rules.from_config(cfg=None)              config trade_ideas (every key required; never defaulted)
    build(ctx, *, rules, sims, now, ...) -> dict     the night's ideas (the state file's content)
    write(base, blob) / read(base)           output/trade_ideas.json (LF, compact)
    current(blob, *, rosters, owners, free_agents, window_week, today, deadline) -> dict
                                             the ideas still true now (stale ones dropped, named)
    team_view(blob, manager) -> dict         one team's card strings (the hub's Advice and the GM)

NICK'S DECISIONS (12-10, 3:30-3:50 PM): (1) on his Advice page and in his GM; (2) everyone sees every team's
ideas; (3) only ideas that help the other team on at least one line (next 2 weeks, title odds, or next
season); (4) up to 3 ideas a team, refreshed nightly; (5) steered by team status, especially with picks:
"A win now team will very likely want to give up draft capital for FP production, while a rebuilding team
will very likely not want to trade their premium draft capitol, but may if they are getting youth or upside
or a game changing kind of player, of course."; (6) picks for the next draft and 2028, a 2028 pick valued at
the average slot of its round. Also in force: both sides graded side by side, never one "who won" score
(ADVICE_V2 d5); 1-for-1 and 2-for-1 (the engine-chosen drop and fill, G2b); an equal pick swap, a better
pick for a worse, as the balancer -- never a pick added alone (LEAGUE_RULES "Traded draft picks"); no ideas
after the deadline; MN1: a trade agreed now takes effect the next window (gm_trade.window_of, rule 13).

HOW AN IDEA IS MADE (no model; every number from the engine's own functions):
 1. THE CANDIDATES. From advice's inputs (gm_context: the rosters as of the trade's window, the ledger's
    pending moves applied): every 1-for-1 between two teams' active players; for each player a team gets,
    2-for-1s whose two players come from the `pair_pool` best 1-for-1 partners for him (the screen below);
    and, for a trade only one side gains from on the screen, the smallest equal pick swap (his pick for a
    worse one of the other team's) that makes the other side gain next season. What a team GIVES never
    includes a player his own status protects (advice_v2.protected_for, V5's one protection: Balanced's
    top 4 / little-left 6, win-now's top 4, rebuild's 6 keeper candidates); IL-slot players are never
    traded (gm_trade's rule). Picks: only live-round picks the side holds (gm_snapshot.draft_picks, the
    tracker) of the drafts the tracker holds (the next draft and 2028), never a keeper round.
 2. THE SCREEN (cheap; ranking and the shortlist only, never shown):
    - near: each horizon week's points change of the static active roster (marginal_value.roster_week_totals
      on advice's screen context: advice_v2._mv_ctx, screen_sims, the one screen value) times that week's
      margin density (the engine's price of a point over its price of a win: advice_v2.title_point_values /
      advice_v2.title_leverage) -- a win-chance change;
    - title: the sum over the regular season's remaining weeks of the points change x the week's title value
      of a point (advice_v2.title_point_values: AR2's Rest-of-season screen value) -- a title-odds change;
    - next season: NextSeason below.
    A 2-for-1's short side gets the best healthy free agent's projection in its open spot (G2b fills it with
    its best free agent when priced); the over side is screened with 16 (its drop is G2b's when priced).
 3. NEXT SEASON (an engine number for screening, ranking and the filter's fourth line; never on the card):
    keepers = sum over his roster of P(kept) x V x A -- keepability v3's keep chance at next season's count
    (keepability_v3.probabilities_from_scores on the roster after the trade: a keep chance depends on the
    roster only through its players' scores, keepability_v3.scores' docstring), times POT's underlying
    value V (ratings "pot_value": next season's FPPG estimate) and DUR's A (ratings "dur_value"). The keep
    chances sum to his keeper count before and after, so the change is what the trade adds to his keeper
    set, in points per team game. Picks = draft_values' fppg measure (what a pick in that round has given
    per started game), its round value spread across the round's slots by the curve's own slope (the
    slot's place on the round axis, round - 1/2 + (slot - 1/2)/N; the round's slots average to its round
    value), weighted by the slot odds for the next draft (the latest title-odds run's regular-season
    finish distribution, the draft order's reverse) and the average slot for 2028 (Nick, decision 6) and
    for a round of fewer picks than teams. Next season = keepers + picks held, in points per game.
 4. THE SHORTLIST: a candidate passes the screen when BOTH sides gain on at least one screened line (near:
    a week's win change at least the goals' title floor; title: at least the title floor; next season: at
    least `next_season_min`). Each team's candidates (he is a side) are ranked by HIS score (below); his
    best `finalists_per_team`, no two sharing a player he trades, go to the pricing (at most `max_priced`
    trades in all, taken round-robin; a trade shortlisted for both of its teams is priced once).
 5. THE PRICING: gm_trade.check (every rule, the rule's words), G2b's choices (gm_trade_choice.choose), and
    gm_trade.price -- the card's every number, at `sims` (config simulations.trade_sims), the week's live
    seed, against ONE baseline pass shared by every trade (run_passes' base_pass: the pass each pricing
    would run itself). Nothing is priced a second way.
    B4 (Nick, 12-23): a side whose trade includes a free agent is priced against the season in which he makes his
    own best add and no trade (gm_trade.without_trade, one pass a manager for the night): a trade must beat the best
    add that team could make without it. The screen does the same with its stand-in (screen_add): its free agent in
    the place of the player he'd miss least.
 6. THE FILTER (decision 3): an idea is kept only if EACH side gains beyond the noise on at least one line:
    a week's win %, title odds or expected money (the priced change, positive and outside G2's bar:
    gm_trade's "within"), or next season (at least `next_season_min`, recounted on the trade as priced,
    with the engine's chosen drops and adds).
 7. THE STEER (decision 5), the rank for the team it's for: each line's change over its bar (a week's win %
    and title odds over the priced bar, next season over `next_season_min`), weighted by his status's
    `weights` (config: balanced 1/1/1, no steer), summed. Rebuild also keeps his premium picks (rounds up to
    `premium_rounds`): an idea where he gives one is dropped unless he gets youth (age at most keepability
    v3's YOUNG_AGE, 23), upside (POT - OVR at least `upside_min`) or a game-changer (projected FPPG among the
    league's top `game_changer_rank`). Up to `per_team` ideas with a positive score, no two sharing a
    player he trades; fewer when fewer pass, and the card says so.
 8. THE VALUE CHECK (SG1, 12-21; Nick: "a joke of a trade", "borderline laughable"): after the filter, an idea
    is dropped when one side GIVES FAR MORE VALUE THAN IT GETS, whatever his status's weighting (the filter
    needs only one line to gain, so Daniels + Lendeborg for Nurkic passed on Hayden's week's win %). A side's
    value, in points, is the same measure both ways (side_value):
    - this season: each player's points over the rest of the regular season (the screen's own
      marginal_value.roster_week_totals for him alone, summed over the title weeks) above the best healthy
      free agent's (best_fill: anyone can add him), never below zero -- the players he gives and the
      engine's drops, against the players he gets and the engine's adds (an add is a free agent: ~0);
    - next season: NextSeason's own line split in two (the keepers he loses, then the keepers he gains on
      the roster after: the two add up to the filter's next-season change exactly), and each pick over his
      draft's last live round (the pick he'd have anyway) -- in points per team game, times a regular
      season's team games (season_games: next season's points, as a season).
    gives - gets at least FAIR_GAP_POINTS and at least FAIR_GAP_SHARE of what he gives = far more; the fate
    says so in plain words ("Hayden gives far more than he gets: ..."). Pricing is never changed: this only
    filters what is shown.
 9. THE SAME CHECK AT THE SCREEN (CV1, 12-22; SG1's D4: that day all 12 pricings went to trades 8 then dropped, and
    the hub showed none). Every trade that passes the screen (4) is measured by side_value on the screen's own
    stand-ins (its drop, screen_drop; its fill, best_fill), and the shortlist is made from the fair ones, so the
    pricings go to trades that can survive. Up to UNFILTERED_SLOTS pricings stay for the best trades the check
    failed only because of a stand-in drop (drop_decides): the engine's own drop can differ. A trade it failed any
    other way is not given one: the priced check would find the same players and picks. With none to look at again,
    the fair ones take those slots. The priced check (8) stays the final word.

READ-ONLY but for write(): nothing else is written.
"""

from __future__ import annotations

import json
import math
import time
from dataclasses import dataclass, field
from datetime import date, datetime
from itertools import combinations
from pathlib import Path
from typing import Callable, Dict, List, Mapping, Optional, Sequence

SCHEMA = 1
FILE = Path("output") / "trade_ideas.json"
STATUSES = ("balanced", "win_now", "rebuild")
LINES = ("near", "title", "next")
CONFIG_KEYS = ("per_team", "finalists_per_team", "max_priced", "pair_pool", "next_season_min", "premium_rounds",
               "upside_min", "game_changer_rank", "max_seconds", "partner_min_score", "weights")
GAIN_WORDS = {"title": "title odds", "money": "money", "next": "next season"}
NONE_TEXT = "No trade helps both sides today."
FEW_TEXT = "Only {n} idea helps both sides today."
FEW_TEXT_N = "Only {n} ideas help both sides today."
STALE_TEXT = "Tonight's run brings new ideas."
DEADLINE_TEXT = "The trade deadline has passed."
MOVED_TEXT = "An idea whose players moved is gone."
# SG1 (12-21): the value check (docstring, 8). Proposed config keys trade_ideas.fair_gap_points and
# trade_ideas.fair_gap_share (_to_delete/sg1/config_patch.json; TR2 owns league_config.json today): until the
# reviewer merges them, these constants are the rule.
FAIR_GAP_POINTS = 100.0        # a side gives at least this many points of value more than it gets ...
FAIR_GAP_SHARE = 0.25          # ... and at least this share of what it gives: "far more"
UNFILTERED_SLOTS = 3           # CV1: pricings kept for trades only the screen's stand-in drop failed (docstring, 9)


class IdeasError(RuntimeError):
    """An input the ideas need is missing or malformed; named. Never defaulted."""


# =============================================================================
# config
# =============================================================================

@dataclass(frozen=True)
class Rules:
    per_team: int
    finalists_per_team: int
    max_priced: int
    pair_pool: int
    next_season_min: float
    premium_rounds: int
    upside_min: float
    game_changer_rank: int
    max_seconds: float
    partner_min_score: float
    weights: Mapping[str, Mapping[str, float]]

    @staticmethod
    def from_config(cfg: dict = None) -> "Rules":
        """config trade_ideas: every key required, each checked (a missing or malformed one RAISES)."""
        if cfg is None:
            from .data_loader import _LEAGUE_CONFIG as full
            cfg = full.get("trade_ideas")
        if not isinstance(cfg, dict):
            raise IdeasError("config trade_ideas is missing: the trade ideas' rules are never defaulted")
        miss = [k for k in CONFIG_KEYS if k not in cfg]
        if miss:
            raise IdeasError(f"config trade_ideas lacks {miss}")
        ints = ("per_team", "finalists_per_team", "max_priced", "pair_pool", "premium_rounds", "game_changer_rank")
        for k in ints:
            v = cfg[k]
            if isinstance(v, bool) or not isinstance(v, int) or v < 0:
                raise IdeasError(f"config trade_ideas.{k} must be a whole number >= 0, not {v!r}")
        for k in ("next_season_min", "upside_min", "max_seconds"):
            v = cfg[k]
            if isinstance(v, bool) or not isinstance(v, (int, float)) or not v > 0:
                raise IdeasError(f"config trade_ideas.{k} must be a number > 0, not {v!r}")
        v = cfg["partner_min_score"]
        if isinstance(v, bool) or not isinstance(v, (int, float)):
            raise IdeasError(f"config trade_ideas.partner_min_score must be a number, not {v!r}")
        w = cfg["weights"]
        if not isinstance(w, dict) or sorted(k for k in w if not k.startswith("_")) != sorted(STATUSES):
            raise IdeasError(f"config trade_ideas.weights must have exactly {list(STATUSES)}, not {w!r}")
        out = {}
        for s in STATUSES:
            x = w[s]
            if not isinstance(x, dict) or sorted(k for k in x if not k.startswith("_")) != sorted(LINES):
                raise IdeasError(f"config trade_ideas.weights.{s} must have exactly {list(LINES)}, not {x!r}")
            for k in LINES:
                if isinstance(x[k], bool) or not isinstance(x[k], (int, float)) or x[k] < 0:
                    raise IdeasError(f"config trade_ideas.weights.{s}.{k} must be a number >= 0, not {x[k]!r}")
            out[s] = {k: float(x[k]) for k in LINES}
        return Rules(per_team=int(cfg["per_team"]), finalists_per_team=int(cfg["finalists_per_team"]),
                     max_priced=int(cfg["max_priced"]), pair_pool=int(cfg["pair_pool"]),
                     next_season_min=float(cfg["next_season_min"]), premium_rounds=int(cfg["premium_rounds"]),
                     upside_min=float(cfg["upside_min"]), game_changer_rank=int(cfg["game_changer_rank"]),
                     max_seconds=float(cfg["max_seconds"]), partner_min_score=float(cfg["partner_min_score"]),
                     weights=out)

    def public(self) -> dict:
        return {"per_team": self.per_team, "finalists_per_team": self.finalists_per_team,
                "max_priced": self.max_priced, "pair_pool": self.pair_pool, "next_season_min": self.next_season_min,
                "premium_rounds": self.premium_rounds, "upside_min": self.upside_min,
                "game_changer_rank": self.game_changer_rank, "max_seconds": self.max_seconds,
                "partner_min_score": self.partner_min_score,
                "weights": {s: dict(v) for s, v in self.weights.items()}}


def status_of(inputs, manager: str) -> str:
    """His team status as Advice reads it (MondayInputs.team_status: a StatusRule for win-now or rebuild;
    absent = Balanced, set or not)."""
    rule = (getattr(inputs, "team_status", None) or {}).get(manager)
    return "balanced" if rule is None else str(rule.status)


# =============================================================================
# next season: keepers and picks (the screen's and the filter's fourth line)
# =============================================================================

@dataclass(frozen=True)
class PickRef:
    """A live-round pick: draft year, round, original owner (its slot follows his finish)."""
    year: int
    round: int
    owner: str

    def text(self) -> str:
        from .gm_trade import ordinal
        return f"{self.owner}'s {self.year} {ordinal(self.round)}"


def slot_values(round_value: float, slope: float, rnd: int, n: int) -> list:
    """[value of slot 1..n] in round `rnd`: the round's value spread by the curve's slope over each slot's
    place on the round axis (round - 1/2 + (slot - 1/2)/n), centred so the slots average to the round's
    value (draft_values' curve is a + b ln(round), fitted on round means)."""
    xs = [math.log(rnd - 0.5 + (s - 0.5) / n) for s in range(1, n + 1)]
    mx = sum(xs) / n
    return [float(round_value) + float(slope) * (x - mx) for x in xs]


@dataclass
class NextSeason:
    """THE NEXT SEASON LINE (module docstring, 3). score: {name: keepability v3 score}; K: {manager: next
    season's keeper count}; missing: the as-of point's missing-keeper mixture; va: {name: V x A or None};
    pick_value(PickRef) -> points per game."""
    score: Mapping[str, float]
    K: Mapping[str, int]
    missing: Mapping
    va: Mapping[str, Optional[float]]
    pick_value: Callable

    def keepers(self, manager: str, roster: Sequence[str]) -> float:
        from .keepability_v3 import probabilities_from_scores
        sc = [(n, float(self.score[n])) for n in roster if n in self.score]
        if not sc:
            return 0.0
        p = probabilities_from_scores({manager: sc}, int(self.K[manager]), dict(self.missing))[manager]
        return float(sum(p[n] * float(self.va[n]) for n, _s in sc if self.va.get(n) is not None))

    def picks(self, held: Sequence[PickRef]) -> float:
        return float(sum(self.pick_value(p) for p in held))


def next_season_inputs(base, data, *, finish: Mapping[str, Mapping], managers, picks_in_round: Callable,
                       next_draft: int, kw: dict = None, ratings_result: dict = None) -> tuple:
    """(NextSeason, info): keepability v3's keep_watch (scores, the line's K, the mixture) and the ratings'
    V, A, POT, OVR and age, on today's live inputs (hub_state.build's own calls: keeper_history.live_inputs,
    keepability_v3.keeper_watch, hub_state.ratings_step); the draft values' fppg rounds and curve.
    info: {name: {"age", "pot", "ovr"}}. finish: {manager: {place: percent}} (title_odds_latest's
    finish_distribution). RAISES IdeasError on a missing input."""
    from . import draft_values as dv, keeper_history as kh, keepability_v3 as kv3
    from .data_loader import PlayerIndex
    base = Path(base)
    if kw is None or ratings_result is None:
        live = kh.live_inputs(base, kh.Inputs.load(base))
        if kw is None:
            kw = kv3.keeper_watch(data, int(data.current_week), root=base, live=live)
        if ratings_result is None:
            from . import player_actuals as pa
            from .hub_state import ratings_step
            rt = ratings_step(base, live, pa.load(base), echo=lambda *_a, **_k: None)
            if rt.get("error"):
                raise IdeasError(f"the ratings (next season's V and A) couldn't be built: {rt['error']}")
            ratings_result = rt["result"]
    rp = ratings_result.get("players") or {}
    idx = PlayerIndex({n: n for n in rp})
    score, va, info = {}, {}, {}
    for p in kw["players"]:
        n = p["player_name"]
        score[n] = float(p["score"])
        hit = idx.canonical(n)
        r = rp.get(hit) if hit else None
        v = None if r is None else r.get("pot_value")
        a = None if r is None else r.get("dur_value")
        va[n] = None if v is None or a is None else float(v) * float(a)
        info[n] = {"age": p.get("age"), "pot": None if r is None else r.get("pot"),
                   "ovr": None if r is None else r.get("ovr")}
    K = {m: int(kv3.line_for(kw, m)) for m in managers}
    table = dv.load(base)
    meas = (table.get("measures") or {}).get("fppg")
    if not meas or "rounds" not in meas or "curve" not in meas:
        raise IdeasError("data/historical/DRAFT_ROUND_VALUES.json has no fppg measure: picks can't be valued")
    slope = float(meas["curve"]["b"])
    k = len(list(managers))

    def pick_value(p: PickRef) -> float:
        rv = dv.value(table, "fppg", int(p.round))["value"]
        n = int(picks_in_round(int(p.year), int(p.round)))
        if int(p.year) != int(next_draft) or n < k:
            return float(rv)                 # 2028 (decision 6), or a round of fewer picks: the average slot
        fd = finish.get(p.owner)
        if not fd:
            raise IdeasError(f"no regular-season finish distribution for {p.owner}: his pick can't be placed")
        vals = slot_values(rv, slope, int(p.round), n)
        tot = sum(float(v) for v in fd.values())
        # the draft order is the reverse of the regular-season finish: place k picks first
        return float(sum(float(fd[str(pl)]) / tot * vals[k - int(pl)] for pl in range(1, k + 1)))

    memo = {}

    def cached(p: PickRef) -> float:
        if p not in memo:
            memo[p] = pick_value(p)
        return memo[p]

    return NextSeason(score=score, K=K, missing=dict(kw["missing_keepers"]), va=va, pick_value=cached), info


def holdings(tw) -> dict:
    """{manager: [PickRef held]} for every live round of every draft the tracker holds (gm_trade.TradeWorld:
    owners for the picks that changed hands, every other pick its original team's)."""
    out = {m: [] for m in tw.managers}
    for y in tw.drafts:
        for r in range(1, int(tw.live_rounds(y)) + 1):
            for o in tw.managers:
                out[tw.owners.get((int(y), r, o), o)].append(PickRef(int(y), r, o))
    return out


# =============================================================================
# the screen
# =============================================================================

@dataclass
class Cand:
    """A candidate trade: a and b (MANAGERS order for a 1-for-1), what each gives (players, and at most one
    pick each: the balancer)."""
    a: str
    b: str
    a_gives: tuple
    b_gives: tuple
    a_pick: Optional[PickRef] = None
    b_pick: Optional[PickRef] = None
    screen: dict = field(default_factory=dict)       # {manager: {"near": [..], "title", "next", "gains", "rank"}}

    def key(self) -> tuple:
        return (self.a, self.b, tuple(sorted(self.a_gives)), tuple(sorted(self.b_gives)), self.a_pick, self.b_pick)

    def gives(self, m: str) -> tuple:
        return self.a_gives if m == self.a else self.b_gives

    def gets(self, m: str) -> tuple:
        return self.b_gives if m == self.a else self.a_gives

    def other(self, m: str) -> str:
        return self.b if m == self.a else self.a

    def picks_out(self, m: str) -> list:
        p = self.a_pick if m == self.a else self.b_pick
        return [p] if p else []

    def picks_in(self, m: str) -> list:
        p = self.b_pick if m == self.a else self.a_pick
        return [p] if p else []

    def text(self) -> str:
        it = lambda ps, pk: ", ".join(list(ps) + ([pk.text()] if pk else []))
        return f"{self.a} gives {it(self.a_gives, self.a_pick)}; {self.b} gives {it(self.b_gives, self.b_pick)}"


class Screen:
    """The cheap lines (module docstring, 2) on advice's inputs."""

    def __init__(self, inputs, settings, reg_through: int):
        from . import advice_v2 as av
        self.inputs, self.settings = inputs, settings
        self.near_weeks = [int(w) for w in inputs.weeks()]
        h0 = self.near_weeks[0]
        last = max(int(x["week"]) for x in inputs.world.schedule["weeks"])
        self.title_weeks = list(range(h0, min(int(reg_through), last) + 1))
        self.weeks = sorted(set(self.near_weeks) | set(self.title_weeks))
        self.ctx = av._mv_ctx(inputs, self.weeks, settings.screen_sims, settings.seed)
        self.tpv, self.density = {}, {}
        for m in inputs.managers:
            tpv = av.title_point_values(inputs, m)
            self.tpv[m] = {int(w): float(v) for w, v in tpv.items() if int(w) in self.title_weeks}
            d = {}
            for w in self.near_weeks:
                lev = av.title_leverage(inputs, m, w)
                if lev and tpv.get(w):
                    d[w] = float(tpv[w]) / float(lev)      # P(win) per point: the point's price over the win's
            self.density[m] = d
        self.base = {m: self.points(list(st.active)) for m, st in inputs.managers.items()}

    def points(self, roster: Sequence[str]) -> dict:
        import numpy as np
        from . import marginal_value as mv
        bw, _s = mv.roster_week_totals(self.ctx, list(roster), self.weeks)
        return {int(w): float(np.mean(v)) for w, v in bw.items()}

    def lines(self, m: str, roster: Sequence[str]) -> dict:
        pts = self.points(roster)
        d = {w: pts[w] - self.base[m][w] for w in self.weeks}
        near = [d[w] * self.density[m].get(w, 0.0) for w in self.near_weeks]
        title = sum(d[w] * v for w, v in self.tpv[m].items())
        return {"near": near, "title": title, "pts": {w: d[w] for w in self.near_weeks}}


def best_fill(inputs) -> Optional[str]:
    """The best healthy free agent by projected FPPG (not O/OFS, not out at the window): the screen's stand-in
    for the open spot a 2-for-1 leaves (G2b fills it with its best free agent when priced)."""
    from . import advice_v2 as av
    best = None
    for n in inputs.pool:
        if inputs.status(n) in av.OUT_TAGS or av._out_at_window(inputs, n):
            continue
        p = inputs.projections[n]
        if best is None or float(p.projected_fppg) > float(inputs.projections[best].projected_fppg):
            best = n
    return best


def score_lines(lines: dict, *, floor: float, next_min: float) -> list:
    """The screened lines a side gains on (module docstring, 4)."""
    out = []
    for i, x in enumerate(lines["near"]):
        if x >= floor:
            out.append(f"wk{i}")
    if lines["title"] >= floor:
        out.append("title")
    if lines["next"] >= next_min:
        out.append("next")
    return out


def screen_drop(inputs, roster: Sequence[str], protected) -> str:
    """The screen's stand-in for G2b's chosen drop on a side over its active spots: his lowest projected FPPG
    outside his protected players (G2b prices the real one, on his Balanced value)."""
    cands = [n for n in roster if n not in protected] or list(roster)
    return min(cands, key=lambda n: (float(inputs.projection(n).projected_fppg), n))


def screen_add(m: str, scr: "Screen", active: Sequence[str], droppable: Sequence[str], spots: int, fill: Optional[str],
               keepers_change: Callable, status: str, rules: Rules, floor: float) -> Optional[dict]:
    """B4: the screen's lines of the best add m could make without a trade (`fill`, screen_drop's kind of stand-in for
    the engine's own pick), over who he drops for him (no one while a spot is open), or None when it helps nothing."""
    if not fill:
        return None
    best = None
    for d in list(droppable) + ([None] if len(active) < spots else []):
        ln = scr.lines(m, [n for n in active if n != d] + [fill])
        ln["next"] = keepers_change(d)
        r = screen_rank(ln, status, rules, floor)
        if r > 0 and (best is None or r > best[0]):
            best = (r, ln)
    return best[1] if best else None


def screen_ok(c: "Cand", rules: Rules) -> bool:
    """The shortlist's test (module docstring, 4): both sides gain on a screened line (decision 3), each
    side's own score is at least partner_min_score (both would plausibly take it), and no rebuild gate."""
    return all(c.screen[m]["gains"] and c.screen[m]["rank"] >= rules.partner_min_score and not c.screen[m]["gate"]
               for m in (c.a, c.b))


def screen_fair(c: "Cand") -> bool:
    """The value check at the screen (module docstring, 9): neither side gives far more than it gets."""
    return not any(lopsided(c.screen[m]["value"]) for m in (c.a, c.b))


def drop_decides(c: "Cand") -> bool:
    """A trade the screen's value check fails only because of its stand-in drop: with that drop costing nothing
    ("value_no_drop"), every side that failed passes, so the engine's own drop could turn it. Any other failure is
    the priced check's too (the same players and picks, and an added free agent is worth about nothing), so pricing
    it could only drop it."""
    bad = [m for m in (c.a, c.b) if lopsided(c.screen[m]["value"])]
    return bool(bad) and all(c.screen[m]["drops"] and not lopsided(c.screen[m]["value_no_drop"]) for m in bad)


def shortlist(cands: Sequence["Cand"], managers: Sequence[str], per_team: int, cap: int) -> list:
    """Each team's best `per_team` by his own rank, no two sharing a player he trades, taken round-robin (a trade on
    two teams' lists once), at most `cap` in all."""
    lists = {}
    for m in managers:
        mine = sorted([c for c in cands if m in (c.a, c.b) and c.screen[m]["rank"] > 0],
                      key=lambda c: -c.screen[m]["rank"])
        pick, used = [], set()
        for c in mine:
            names = set(c.gives(m)) | set(c.gets(m))
            if names & used:
                continue
            pick.append(c)
            used |= names
            if len(pick) >= per_team:
                break
        lists[m] = pick
    order, seen = [], set()
    for i in range(per_team):
        for m in managers:
            if i < len(lists[m]) and lists[m][i].key() not in seen:
                seen.add(lists[m][i].key())
                order.append(lists[m][i])
    return order[:max(0, cap)]


def rank_value(norm: Mapping[str, float], weights: Mapping[str, float]) -> float:
    """His score: each line's change over its bar, weighted by his status (config trade_ideas.weights)."""
    return float(sum(float(weights[k]) * float(norm[k]) for k in LINES))


def screen_rank(lines: dict, status: str, rules: Rules, floor: float) -> float:
    return rank_value({"near": sum(lines["near"]) / floor, "title": lines["title"] / floor,
                       "next": lines["next"] / rules.next_season_min}, rules.weights[status])


def gate(m: str, gives_picks: Sequence[PickRef], gets: Sequence[str], status: str, rules: Rules, info: Mapping,
         fppg_rank: Mapping[str, int]) -> Optional[str]:
    """Rebuild keeps his premium picks (decision 5): None when allowed, else why not. A pick in a round up to
    premium_rounds goes only for youth (age <= keepability_v3.YOUNG_AGE), upside (POT - OVR >= upside_min)
    or a game-changer (projected FPPG rank <= game_changer_rank)."""
    from .keepability_v3 import YOUNG_AGE
    if status != "rebuild" or not any(int(p.round) <= rules.premium_rounds for p in gives_picks):
        return None
    for n in gets:
        i = info.get(n) or {}
        if i.get("age") is not None and int(i["age"]) <= YOUNG_AGE:
            return None
        if i.get("pot") is not None and i.get("ovr") is not None and \
                float(i["pot"]) - float(i["ovr"]) >= rules.upside_min:
            return None
        if fppg_rank.get(n) is not None and int(fppg_rank[n]) <= rules.game_changer_rank:
            return None
    return f"{m} is rebuilding: a premium pick goes only for youth, upside or a game-changer"


# =============================================================================
# the value check (SG1; docstring, 8)
# =============================================================================

def season_games(data, reg_through: int) -> float:
    """A regular season's team games: the mean over the NBA's teams of their games in fantasy weeks 1 to
    reg_through (simulator_betting.team_season_dates, schedule_week_dates): the next-season line (points per
    team game) as a season's points. RAISES IdeasError when the schedule can't say."""
    from .simulator_betting import schedule_week_dates, team_season_dates
    wk = schedule_week_dates(data)
    miss = [w for w in range(1, int(reg_through) + 1) if w not in wk]
    if miss:
        raise IdeasError(f"SCHEDULE.json lacks regular-season week(s) {miss}: a season's games can't be counted")
    days = [d for w in range(1, int(reg_through) + 1) for d in wk[w]]
    lo, hi = min(days), max(days)
    tg = team_season_dates(data)
    if not tg:
        raise IdeasError("the NBA schedule has no games: a season's games can't be counted")
    return float(sum(sum(1 for d in ds if lo <= d <= hi) for ds in tg.values()) / len(tg))


@dataclass(frozen=True)
class SideValue:
    """What one side of a trade gives and gets, in points of value (docstring, 8)."""
    now_gives: float
    now_gets: float
    next_gives: float
    next_gets: float

    @property
    def gives(self) -> float:
        return self.now_gives + self.next_gives

    @property
    def gets(self) -> float:
        return self.now_gets + self.next_gets

    def public(self) -> dict:
        return {"gives": round(self.gives, 2), "gets": round(self.gets, 2),
                "now_gives": round(self.now_gives, 2), "now_gets": round(self.now_gets, 2),
                "next_gives": round(self.next_gives, 2), "next_gets": round(self.next_gets, 2)}


def side_value(m: str, roster: Sequence[str], out_players: Sequence[str], in_players: Sequence[str],
               picks_out: Sequence[PickRef], picks_in: Sequence[PickRef], *, ns: NextSeason,
               now_over: Callable[[str], float], pick_over: Callable[[PickRef], float], games: float) -> SideValue:
    """His side of a trade (docstring, 8). out_players: the players he gives and the engine's drops; in_players:
    the players he gets and the engine's adds; roster: his whole roster before (IL slots included, as the
    next-season line reads it). now_over(name): points over the best free agent this regular season (>= 0);
    pick_over(pick): its value over his draft's last live round, per team game; games: season_games."""
    out_set = set(out_players)
    mid = [n for n in roster if n not in out_set]
    after = _after(roster, out_players, in_players)
    k_gives = ns.keepers(m, list(roster)) - ns.keepers(m, mid)
    k_gets = ns.keepers(m, after) - ns.keepers(m, mid)
    return SideValue(now_gives=float(sum(now_over(n) for n in out_players)),
                     now_gets=float(sum(now_over(n) for n in in_players)),
                     next_gives=float(games) * (k_gives + sum(pick_over(p) for p in picks_out)),
                     next_gets=float(games) * (k_gets + sum(pick_over(p) for p in picks_in)))


def lopsided(v: SideValue, *, points: float = FAIR_GAP_POINTS, share: float = FAIR_GAP_SHARE) -> bool:
    """He gives far more than he gets: at least `points` more, and at least `share` of what he gives."""
    gap = v.gives - v.gets
    return gap >= float(points) and gap >= float(share) * v.gives


def value_reason(m: str, v: SideValue) -> str:
    """The plain-words reason an idea is dropped (the fate)."""
    from .hub_v2.text import num1
    return (f"{m} gives far more than he gets: {num1(v.gives)} points of value for {num1(v.gets)} "
            f"(this season {num1(v.now_gives)} for {num1(v.now_gets)}, next season {num1(v.next_gives)} for "
            f"{num1(v.next_gets)})")


def value_line(m: str, v: Mapping) -> str:
    """One side's value as the card can show it ("Nick gets 294.0 for 199.8": points of value, docstring 8)."""
    from .hub_v2.text import num1
    return f"{m} gets {num1(v['gets'])} for {num1(v['gives'])}"


# =============================================================================
# the build
# =============================================================================

def _after(roster: Sequence[str], gives: Sequence[str], gets: Sequence[str]) -> list:
    out = [n for n in roster if n not in set(gives)] + list(gets)
    return list(dict.fromkeys(out))


def _priced_lines(pub: dict, m: str) -> dict:
    t = pub["teams"][m]
    near = set(pub.get("near_weeks") or [x["week"] for x in t["weeks"]][:2])      # GD1: the ideas' lines stay at two weeks
    return {"weeks": [{"week": x["week"], "change": x["change"], "bar": x["bar"], "within": x["within"]}
                      for x in t["weeks"] if x["week"] in near],
            "title": {k: t["title"][k] for k in ("change", "bar", "within")},
            "money": {k: t["money"][k] for k in ("change", "bar", "within")}}


def _gain(x: dict) -> bool:
    return x.get("change") is not None and x.get("within") is False and float(x["change"]) > 0


def priced_gains(pl: dict, nxt: float, rules: Rules) -> list:
    """The lines a side gains on beyond the noise (decision 3): a week's win %, title odds, expected money
    (G2's change, positive and not within its bar), next season (at least next_season_min)."""
    out = [f"wk {x['week']}" for x in pl["weeks"] if _gain(x)]
    out += [k for k in ("title", "money") if _gain(pl[k])]
    if nxt >= rules.next_season_min:
        out.append("next")
    return out


def priced_rank(pl: dict, nxt: float, status: str, rules: Rules) -> float:
    """His score on the priced trade (module docstring, 7)."""
    near = 0.0
    for x in pl["weeks"]:
        if x["change"] is None or not x["bar"]:
            continue
        near += float(x["change"]) / float(x["bar"])
    t = pl["title"]
    title = 0.0 if t["change"] is None or not t["bar"] else float(t["change"]) / float(t["bar"])
    return rank_value({"near": near, "title": title, "next": nxt / rules.next_season_min}, rules.weights[status])


def why_line(m: str, gains: Sequence[str]) -> str:
    """One short line: the lines the trade helps him on ("Helps Nick: win % wk 8, title odds")."""
    words = [GAIN_WORDS.get(g) or f"win % {g}" for g in gains]
    return f"Helps {m}: " + ", ".join(words)


def build(ctx, *, rules: Rules, sims: int, now: datetime, noise=None, ns: NextSeason = None, info: dict = None,
          finish: Mapping = None, settings=None, log=None, price_fn=None, games: float = None) -> dict:
    """The night's ideas (the state file's content). ctx: gm_context.Context. ns/info: next_season_inputs'
    (built here when None). price_fn(trade, base_pass) -> gm_trade.price's result (tests); default the real
    pricing. games: season_games (counted on ctx.data when None). Writes nothing."""
    from . import advice_goals as ag, advice_v2 as av, gm_trade as gt
    from .data_loader import CURRENT_SEASON
    from .draft_values import regular_through
    log = log or (lambda *_a, **_k: None)
    t0 = time.perf_counter()
    secs = {}
    inputs = ctx.inputs
    settings = settings or av.Settings()
    if noise is None:
        noise = ag.NoiseRules.from_config()
    floor = float(noise.title_floor)
    managers = list(ctx.managers)
    ww, wday = gt.window_of(ctx)
    tw = gt.trade_world(ctx, ww, wday)
    out = {"schema": SCHEMA, "as_of": now.isoformat(timespec="seconds"), "league_day": now.date().isoformat(),
           "season": CURRENT_SEASON, "window": {"week": int(ww), "day": wday.isoformat()}, "sims": int(sims),
           "rules": rules.public(), "status": {m: status_of(inputs, m) for m in managers},
           "sources": {"tags_run": ctx.meta.get("tags_run"), "horizon": ctx.hz.label()},
           "trades": {}, "teams": {m: {"ideas": [], "note": None} for m in managers}, "shortlist": [],
           "error": None, "note": None, "seconds": secs}
    if tw.today > tw.deadline:
        out["note"] = DEADLINE_TEXT
        for m in managers:
            out["teams"][m]["note"] = DEADLINE_TEXT
        return out
    next_draft = int(CURRENT_SEASON[:4]) + 1
    if finish is None:
        tol = json.loads((Path(ctx.base) / "output" / "title_odds_latest.json").read_text(encoding="utf-8"))
        finish = tol.get("finish_distribution") or {}
    if ns is None:
        ns, info = next_season_inputs(ctx.base, ctx.data, finish=finish, managers=managers,
                                      picks_in_round=tw.picks_in_round, next_draft=next_draft)
    info = info or {}
    held = holdings(tw)
    secs["inputs"] = round(time.perf_counter() - t0, 2)
    log(f"inputs in {secs['inputs']} s")

    # --- the screen
    t1 = time.perf_counter()
    scr = Screen(inputs, settings, regular_through(CURRENT_SEASON))
    st = {m: inputs.managers[m] for m in managers}
    prot = {m: frozenset(av.protected_for(inputs, m, settings)) for m in managers}
    status = out["status"]
    tradable = {m: [n for n in st[m].active if n not in prot[m]] for m in managers}
    allp = sorted(inputs.projections, key=lambda n: -float(inputs.projections[n].projected_fppg))
    fppg_rank = {n: i + 1 for i, n in enumerate(allp)}
    fill = best_fill(inputs)
    base_next = {m: ns.keepers(m, list(st[m].roster())) + ns.picks(held[m]) for m in managers}
    alone = {m: screen_add(m, scr, list(st[m].active), tradable[m], int(tw.active_spots), fill,
                           lambda d, m=m: (0.0 if d is None else
                                           ns.keepers(m, [n for n in st[m].roster() if n != d]) + ns.picks(held[m])
                                           - base_next[m]), status[m], rules, floor) for m in managers}

    def evaluate(c: Cand) -> Cand:
        for m in (c.a, c.b):
            gv, gt_ = c.gives(m), c.gets(m)
            act = _after(st[m].active, gv, gt_)
            drops, adds = [], []
            if len(act) < len(st[m].active) and fill:
                adds = [fill]
                act = act + adds
            while len(act) > len(st[m].active):
                drops.append(screen_drop(inputs, act, prot[m]))
                act.remove(drops[-1])
            ln = scr.lines(m, act)
            ln["drops"], ln["adds"] = drops, adds                 # CV1: the stand-ins the screen's value check reads
            roster = _after(st[m].roster(), gv, gt_)
            hp = [p for p in held[m] if p not in c.picks_out(m)] + c.picks_in(m)
            ln["next"] = ns.keepers(m, roster) + ns.picks(hp) - base_next[m]
            if adds and alone[m]:                                 # B4: over the add he could make without the trade
                ln["near"] = [x - y for x, y in zip(ln["near"], alone[m]["near"])]
                ln["title"], ln["next"] = ln["title"] - alone[m]["title"], ln["next"] - alone[m]["next"]
                ln["pts"] = {w: v - alone[m]["pts"][w] for w, v in ln["pts"].items()}
            ln["gains"] = score_lines(ln, floor=floor, next_min=rules.next_season_min)
            ln["rank"] = screen_rank(ln, status[m], rules, floor)
            ln["gate"] = gate(m, c.picks_out(m), gt_, status[m], rules, info, fppg_rank)
            c.screen[m] = ln
        return c

    pairs = [(a, b) for i, a in enumerate(managers) for b in managers[i + 1:]]
    singles = []
    for a, b in pairs:
        for x in tradable[a]:
            for y in tradable[b]:
                singles.append(evaluate(Cand(a, b, (x,), (y,))))
    secs["screen_1for1"] = round(time.perf_counter() - t1, 2)
    log(f"screened {len(singles)} 1-for-1s in {secs['screen_1for1']} s")
    t2 = time.perf_counter()
    doubles = []
    for big, small in [(p, q) for a, b in pairs for p, q in ((a, b), (b, a))]:
        # small gives ONE player y; big gives two, from y's best 1-for-1 partners (both sides' rank summed)
        for y in tradable[small]:
            partners = [c for c in singles if {c.a, c.b} == {big, small} and c.gives(small) == (y,)]
            partners.sort(key=lambda c: -(c.screen[big]["rank"] + c.screen[small]["rank"]))
            pool = [c.gives(big)[0] for c in partners[:rules.pair_pool]]
            for x1, x2 in combinations(pool, 2):
                c = Cand(big, small, (x1, x2), (y,)) if managers.index(big) < managers.index(small) else \
                    Cand(small, big, (y,), (x1, x2))
                doubles.append(evaluate(c))
    secs["screen_2for1"] = round(time.perf_counter() - t2, 2)
    log(f"screened {len(doubles)} 2-for-1s in {secs['screen_2for1']} s")

    # --- the balancer: one side gains, the other doesn't -> the smallest equal pick swap that makes it gain
    t3 = time.perf_counter()
    swaps = []
    pv = {m: sorted(((ns.pick_value(p), p) for p in held[m]), key=lambda x: (x[0], x[1].year, x[1].round))
          for m in managers}
    for c in singles + doubles:
        ga, gb = bool(c.screen[c.a]["gains"]), bool(c.screen[c.b]["gains"])
        if ga == gb:
            continue
        w, l_ = (c.a, c.b) if ga else (c.b, c.a)
        # "the pick that evens it" (ADVICE_V2 d5): the smallest swap bringing the other side's own score to the
        # partner bar and his next-season line to next_season_min
        per = rules.weights[status[l_]]["next"] / rules.next_season_min
        need = max(rules.next_season_min - c.screen[l_]["next"],
                   (rules.partner_min_score - c.screen[l_]["rank"]) / per if per else math.inf)
        best = None
        for vw, pw in pv[w]:
            for vl, pl in pv[l_]:
                if pw.year != pl.year:                  # C12: picks match within each draft (Nick, 12-23)
                    continue
                gain = vw - vl
                if gain < need or gain <= 0:
                    continue
                if best is None or gain < best[0]:
                    best = (gain, pw, pl)
        if best is None:
            continue
        _g, pw, pl = best
        k = Cand(c.a, c.b, c.a_gives, c.b_gives, a_pick=pw if w == c.a else pl, b_pick=pw if w == c.b else pl)
        k = evaluate(k)
        if screen_ok(k, rules):
            swaps.append(k)
    secs["screen_balancer"] = round(time.perf_counter() - t3, 2)
    log(f"screened {len(swaps)} pick-swap balancers in {secs['screen_balancer']} s")
    every = singles + doubles + swaps
    passed = [c for c in every if screen_ok(c, rules)]
    out["screened"] = {"singles": len(singles), "doubles": len(doubles), "swaps": len(swaps), "passed": len(passed)}

    # --- the value check's inputs (docstring, 8): each player's points over the best free agent this regular
    # season, on the screen's own context; each pick over his draft's last live round; a season's games
    if games is None:
        games = season_games(ctx.data, regular_through(CURRENT_SEASON))
    if not fill:
        raise IdeasError("no healthy free agent: the value check has no replacement level")
    reg = set(scr.title_weeks)
    season_pts = {}

    def now_over(n: str) -> float:
        if n not in season_pts:
            season_pts[n] = sum(v for w, v in scr.points([n]).items() if w in reg)
        return max(0.0, season_pts[n] - season_pts[fill]) if n != fill else 0.0

    now_over(fill)

    def pick_over(p: PickRef) -> float:
        return float(ns.pick_value(p)) - float(ns.pick_value(PickRef(int(p.year), int(tw.live_rounds(p.year)),
                                                                     p.owner)))

    def value_of(c: Cand, m: str, drops: Sequence[str], adds: Sequence[str]) -> SideValue:
        return side_value(m, list(st[m].roster()), list(c.gives(m)) + list(drops), list(c.gets(m)) + list(adds),
                          c.picks_out(m), c.picks_in(m), ns=ns, now_over=now_over, pick_over=pick_over, games=games)

    # --- the value check at the screen (docstring, 9; CV1), on the screen's own drop and fill
    t5 = time.perf_counter()
    for c in passed:
        for m in (c.a, c.b):
            x = c.screen[m]
            x["value"] = value_of(c, m, x["drops"], x["adds"])
            if x["drops"] and lopsided(x["value"]):
                x["value_no_drop"] = value_of(c, m, [], x["adds"])
    fair = [c for c in passed if screen_fair(c)]
    out["screened"]["fair"] = len(fair)
    secs["screen_value"] = round(time.perf_counter() - t5, 2)
    log(f"{len(fair)} of {len(passed)} pass the value check at the screen in {secs['screen_value']} s")

    # --- the shortlist: the fair ones, and up to UNFILTERED_SLOTS the stand-in drop may have failed wrongly
    second = shortlist([c for c in passed if drop_decides(c)], managers, rules.finalists_per_team, UNFILTERED_SLOTS)
    order = shortlist(fair, managers, rules.finalists_per_team, rules.max_priced - len(second)) + second
    secs["screen"] = round(time.perf_counter() - t1, 2)

    # --- the pricing (G2's, one shared baseline)
    t4 = time.perf_counter()
    if price_fn is None:
        args = gt.pricing_args(ctx, tw)
        without = {}                                             # B4: {manager: his season with his own best add}

        def price_fn(trade, base_pass):
            return price_one(ctx, trade, sims=int(sims), now=now, noise=noise, base_pass=base_pass, args=args,
                             without=without)
    base_pass = None
    priced = []
    for i, c in enumerate(order):
        rec = {"trade": c.text(), "teams": [c.a, c.b],
               "screen": {m: {k: (round(v, 6) if isinstance(v, float) else v) for k, v in c.screen[m].items()
                              if k in ("title", "next", "rank", "gains")} | {"near": [round(x, 6) for x in
                                                                                       c.screen[m]["near"]]}
                          for m in (c.a, c.b)}, "fate": None}
        out["shortlist"].append(rec)
        if time.perf_counter() - t0 > rules.max_seconds:
            rec["fate"] = "not priced: the step's time budget (trade_ideas.max_seconds) ran out"
            continue
        from .gm_trade import Pick, TradeRequest, TradeRefused, check, format_request
        gives = tuple(c.a_gives) + ((Pick(c.a_pick.year, c.a_pick.round, c.a_pick.owner),) if c.a_pick else ())
        gets = tuple(c.b_gives) + ((Pick(c.b_pick.year, c.b_pick.round, c.b_pick.owner),) if c.b_pick else ())
        req = TradeRequest(c.a, c.b, gives, gets)
        req = TradeRequest(c.a, c.b, gives, gets, text=format_request(req))
        try:
            trade = check(req, tw)
            ts = time.perf_counter()
            res = price_fn(trade, base_pass)
        except TradeRefused as e:
            rec["fate"] = f"refused: {str(e).splitlines()[0]}"
            continue
        base_pass = (res.get("_passes") or (None,))[0] or base_pass
        res.pop("_passes", None)
        pub = gt.public(res)
        rec["seconds"] = round(time.perf_counter() - ts, 2)
        priced.append((c, trade, pub, rec))
        log(f"priced {i + 1} of {len(order)} in {rec['seconds']} s")
    secs["pricing"] = round(time.perf_counter() - t4, 2)

    # --- the filter, the value check and the steer
    for c, rec in zip(order, out["shortlist"]):                  # CV1: what the screen's value check said
        rec["screen_value"] = {m: c.screen[m]["value"].public() for m in (c.a, c.b)}
        rec["slot"] = "fair" if screen_fair(c) else "second look"
    for n, (c, trade, pub, rec) in enumerate(priced, 1):
        tid = f"t{n}"
        lines, ok, value = {}, True, {}
        for m in (c.a, c.b):
            gv = list(c.gives(m)) + list((pub.get("drops") or {}).get(m) or [])
            gt_ = list(c.gets(m)) + list((pub.get("adds") or {}).get(m) or [])
            roster = _after(st[m].roster(), gv, gt_)
            hp = [p for p in held[m] if p not in c.picks_out(m)] + c.picks_in(m)
            nxt = ns.keepers(m, roster) + ns.picks(hp) - base_next[m]
            own = (pub.get("without") or {}).get(m)
            if own:                                              # B4: next season too, over his own best add
                kept = _after(st[m].roster(), [own["drop"]] if own.get("drop") else [], [own["add"]])
                nxt -= ns.keepers(m, kept) + ns.picks(held[m]) - base_next[m]
            pl = _priced_lines(pub, m)
            gains = priced_gains(pl, nxt, rules)
            lines[m] = {"next": round(nxt, 4), "gains": gains, "rank": round(priced_rank(pl, nxt, status[m], rules), 4),
                        "status": status[m], "gate": c.screen[m]["gate"]}
            ok = ok and bool(gains) and lines[m]["rank"] >= rules.partner_min_score
            value[m] = value_of(c, m, gv[len(c.gives(m)):], gt_[len(c.gets(m)):])
        fit = all(any(_gain(x) for x in _priced_lines(pub, m)["weeks"]) for m in (c.a, c.b))
        rec["id"] = tid
        rec["priced"] = {m: {k: lines[m][k] for k in ("next", "gains", "rank")} for m in (c.a, c.b)}
        rec["drops"], rec["adds"] = pub.get("drops") or {}, pub.get("adds") or {}
        rec["value"] = {m: value[m].public() for m in (c.a, c.b)}
        why_not = [f"no line helps {m} beyond the noise" for m in (c.a, c.b) if not lines[m]["gains"]]
        why_not += [f"{m}'s own score {lines[m]['rank']:+.2f} is under the partner bar" for m in (c.a, c.b)
                    if lines[m]["gains"] and lines[m]["rank"] < rules.partner_min_score]
        unfair = [value_reason(m, value[m]) for m in (c.a, c.b) if lopsided(value[m])]
        why_not += unfair
        ok = ok and not unfair
        rec["fate"] = "kept: helps both sides" if ok else "dropped: " + "; ".join(why_not)
        if not ok:
            continue
        out["trades"][tid] = {
            "id": tid, "request": pub["request"], "a": c.a, "b": c.b, "window": pub["window"],
            "gives": {c.a: list(c.a_gives), c.b: list(c.b_gives)},
            "picks": {c.a: [vars(p) for p in c.picks_out(c.a)], c.b: [vars(p) for p in c.picks_out(c.b)]},
            "drops": pub.get("drops") or {}, "adds": pub.get("adds") or {},
            "cards": {c.a: pub["card"], c.b: pub["card_partner"]},
            "summary": {c.a: pub["summary"] if "summary" in pub else gt.summary_text(pub),
                        c.b: pub["summary_partner"]},
            "lines": lines, "schedule_fit": fit, "value": rec["value"],
            "why": {m: why_line(m, lines[m]["gains"]) for m in (c.a, c.b)}}
    for m in managers:
        mine = sorted([t for t in out["trades"].values() if m in (t["a"], t["b"]) and t["lines"][m]["rank"] > 0],
                      key=lambda t: -t["lines"][m]["rank"])
        pick, used = [], set()
        for t in mine:
            names = set(t["gives"][t["a"]]) | set(t["gives"][t["b"]])
            if names & used:
                continue
            pick.append(t["id"])
            used |= names
            if len(pick) >= rules.per_team:
                break
        out["teams"][m]["ideas"] = pick
        out["teams"][m]["note"] = few_text(len(pick), rules.per_team)
    secs["total"] = round(time.perf_counter() - t0, 2)
    return out


def price_one(ctx, trade, *, sims: int, now: datetime, noise, base_pass=None, args: dict = None,
              without: dict = None) -> dict:
    """One checked trade priced exactly as G2's price_live prices it: G2b's choices (gm_trade_choice.choose on
    advice's inputs) when a side is over or short, then gm_trade.price with price_live's own inputs
    (gm_trade.pricing_args) and its extras (gm_trade.live_extras) -- against base_pass, the shared baseline
    (None: its own). without (B4): the night's {manager: his season with his own best add} (gm_trade.without_trade's
    cache)."""
    from . import gm_trade as gt
    if trade.need_drops or trade.fill_spots or trade.adds or trade.drops:
        from . import gm_trade_choice as gc
        trade = gt.with_choices(trade, gc.choose(ctx.inputs, trade, rules=noise))
    if args is None:
        args = gt.pricing_args(ctx, gt.trade_world(ctx, *gt.window_of(ctx)))
    own, base_pass = gt.without_trade(ctx, trade, args=args, sims=int(sims), now=now, base_pass=base_pass, cache=without)
    res = gt.price(ctx.data, trade, sims=int(sims), now=now, rules=noise, base_pass=base_pass, without=own, **args)
    res.update(gt.live_extras(ctx, trade))
    return res


def few_text(n: int, cap: int) -> Optional[str]:
    if n >= cap:
        return None
    if n == 0:
        return NONE_TEXT
    return (FEW_TEXT if n == 1 else FEW_TEXT_N).format(n=n)


# =============================================================================
# the file
# =============================================================================

def write(base, blob: dict, path=None) -> Path:
    p = Path(path) if path is not None else Path(base) / FILE
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_suffix(p.suffix + ".tmp")
    tmp.write_text(json.dumps(blob, ensure_ascii=False, separators=(",", ":"), sort_keys=True) + "\n",
                   encoding="utf-8", newline="\n")
    tmp.replace(p)
    return p


def read(base, path=None) -> Optional[dict]:
    """The file, or None when it is missing. A malformed file or another schema RAISES IdeasError."""
    p = Path(path) if path is not None else Path(base) / FILE
    if not p.is_file():
        return None
    try:
        blob = json.loads(p.read_text(encoding="utf-8"))
    except ValueError as e:
        raise IdeasError(f"{FILE.as_posix()} is not JSON: {e}") from None
    if not isinstance(blob, dict) or blob.get("schema") != SCHEMA:
        raise IdeasError(f"{FILE.as_posix()} is schema {blob.get('schema') if isinstance(blob, dict) else '?'}, "
                         f"not {SCHEMA}")
    return blob


# =============================================================================
# now: stale ideas dropped (the day's other runs and the GM)
# =============================================================================

def stale_reason(t: dict, *, rosters: Mapping[str, Sequence[str]], il: Mapping[str, Sequence[str]],
                 owners: Mapping[tuple, str], taken: Sequence[str]) -> Optional[str]:
    """Why a priced idea no longer stands (None: it stands): a player a side gives (or drops) is no longer on
    his active roster as of the window, an added free agent is on a roster (taken: every coming roster's names,
    pending claims joined), or a pick changed hands.
    Names are compared through PlayerIndex."""
    from .data_loader import PlayerIndex
    for m in (t["a"], t["b"]):
        act = PlayerIndex({n: n for n in rosters.get(m) or []})
        ilx = PlayerIndex({n: n for n in il.get(m) or []})
        for n in list(t["gives"][m]) + list((t.get("drops") or {}).get(m) or []):
            if act.canonical(n) is None or ilx.canonical(n) is not None:
                return f"{n} moved"
        tk = PlayerIndex({n: n for n in taken})
        for n in (t.get("adds") or {}).get(m) or []:
            if tk.canonical(n) is not None:
                return f"{n} is no longer a free agent"
        for p in t["picks"][m]:
            if owners.get((int(p["year"]), int(p["round"]), p["owner"]), p["owner"]) != m:
                return f"{p['owner']}'s {p['year']} round {p['round']} changed hands"
    return None


def current(blob: Optional[dict], *, rosters, il, owners, taken, window_week: Optional[int], today: date,
            deadline: date, managers: Sequence[str]) -> dict:
    """The ideas as they stand now: {"teams": {m: {"ideas": [trade], "note"}}, "dropped": [(id, why)],
    "as_of", "error"}. Every idea goes when the window it was priced for is past (its take-effect date would
    be wrong) or after the deadline; an idea whose players moved goes alone (stale_reason)."""
    out = {"teams": {m: {"ideas": [], "note": None} for m in managers}, "dropped": [],
           "as_of": None if blob is None else blob.get("as_of"), "error": None}
    if blob is None:
        for m in managers:
            out["teams"][m]["note"] = STALE_TEXT
        return out
    if blob.get("error"):
        out["error"] = blob["error"]
    if today > deadline:
        for m in managers:
            out["teams"][m]["note"] = DEADLINE_TEXT
        return out
    if blob.get("note") == DEADLINE_TEXT:
        for m in managers:
            out["teams"][m]["note"] = DEADLINE_TEXT
        return out
    if window_week is None or int((blob.get("window") or {}).get("week", -1)) != int(window_week):
        for m in managers:
            out["teams"][m]["note"] = STALE_TEXT
        out["dropped"] = [(tid, "its window passed") for tid in (blob.get("trades") or {})]
        return out
    trades = blob.get("trades") or {}
    bad = {}
    for tid, t in trades.items():
        why = stale_reason(t, rosters=rosters, il=il, owners=owners, taken=taken)
        if why:
            bad[tid] = why
    out["dropped"] = sorted(bad.items())
    cap = int((blob.get("rules") or {}).get("per_team") or 0)
    for m in managers:
        ids = [i for i in ((blob.get("teams") or {}).get(m) or {}).get("ideas") or [] if i not in bad]
        out["teams"][m]["ideas"] = [trades[i] for i in ids]
        out["teams"][m]["note"] = few_text(len(ids), cap)
        if bad and any(i in bad for i in ((blob.get("teams") or {}).get(m) or {}).get("ideas") or []):
            out["teams"][m]["moved"] = True
    out["status"] = dict(blob.get("status") or {})
    return out


ASK_HEAD = "Price this trade: "         # R2a: the GM link's text, the trade's own request after it


def side_items(line: str, m: str) -> list:
    """R2a: one side line of G2's card ("Nick gets Booker + 2027 2nd", gm_trade._gets_line: the one definition) as
    its items ["Booker", "2027 2nd"]; "Nick gets nothing" -> []. Only a split of the card's own string (a test
    joins it back); a line that isn't "<m> gets ..." RAISES."""
    head = f"{m} gets "
    if not str(line).startswith(head):
        raise ValueError(f"{line!r} is not {m}'s side line")
    rest = str(line)[len(head):]
    return [] if rest == "nothing" else rest.split(" + ")


def team_view(cur: dict, manager: str) -> dict:
    """One team's card: {"ideas": [{"card", "why", "steer", "fit", "sides", "ask", "with", "value"}], "note",
    "error"} -- the strings the hub and the GM show (the card is G2's own card() from his side). R2a: "sides"
    [{"m", "items"}] (his first: the card's own side lines, split by side_items), "with" (the other manager) and
    "ask" (the GM link's text: ASK_HEAD + the trade's request, the text propose_trade prices). SG1: "value" [his
    line, the other's] (value_line: "Nick gets 294.0 for 199.8"), None for an idea priced before the value check."""
    from .team_status import priced_for
    t = (cur.get("teams") or {}).get(manager) or {"ideas": [], "note": None}
    ideas = []
    for x in t["ideas"]:
        o = x["b"] if x["a"] == manager else x["a"]
        card = x["cards"][manager]
        sides = [{"m": who, "items": side_items(line, who)} for who, line in zip(card["cols"], card["sides"])]
        val = x.get("value")                     # SG1: an idea priced before the value check has none
        ideas.append({"id": x["id"], "card": card, "why": [x["why"][manager], x["why"][o]],
                      "steer": priced_for((x["lines"][manager] or {}).get("status")),
                      "fit": "Schedule fit" if x.get("schedule_fit") else None, "request": x["request"],
                      "sides": sides, "with": o, "ask": ASK_HEAD + str(x["request"]),
                      "value": [value_line(manager, val[manager]), value_line(o, val[o])] if val else None})
    note = t.get("note")
    if t.get("moved") and ideas:
        note = (note + " " if note else "") + MOVED_TEXT
    # the file's error text is the run's (named in its log and the file), never shown: the card says it plainly
    return {"ideas": ideas, "note": note, "error": bool(cur.get("error"))}


def live_now(base, now: datetime, data, managers: Sequence[str]) -> dict:
    """current()'s keyword inputs on today's files: the rosters as of the window ideas are priced for now
    (advice's horizon: hub_v2.team_value.horizon; the ledger's coming rosters there, move_ledger.rosters_after,
    the view gm_trade.trade_world checks a trade on), the IL slots, the tracker's pick owners
    (gm_snapshot.draft_picks), every name on a coming roster (a pending claim joins there), the deadline and
    today (the league clock)."""
    from . import gm_snapshot, move_ledger as ml, week_state as ws
    from .data_loader import CURRENT_SEASON
    from .hub_v2.team_value import horizon
    from .simulator_betting import schedule_week_dates
    today = now.date()
    week = ws.week_for_date(data, today)
    wk = {int(w): list(v) for w, v in schedule_week_dates(data).items()}
    _kind, weeks = horizon(now, week, wk, data.nba_schedule)
    win = int(weeks[0]) if weeks else None
    world = ml.World.from_base(base, now, data=data)
    rows, states = ml.read_rows(base), ml.read_states(base)
    after = ml.rosters_after(world, rows, states, win if win is not None else week)
    il = {m: list(v) for m, v in after["il"].items()}
    act = {m: [n for n in v if n not in set(il.get(m) or [])] for m, v in after["rosters"].items()}
    dp = gm_snapshot.draft_picks(base, managers, CURRENT_SEASON)
    owners = {}
    for y, d in dp["drafts"].items():
        for x in d["changed_hands"]:
            owners[(int(y), int(x["round"]), x["from"])] = x["owner"]
    taken = sorted({n for v in after["rosters"].values() for n in v})
    return {"rosters": act, "il": il, "owners": owners, "taken": taken, "window_week": win, "today": today,
            "deadline": ml.trade_deadline(), "managers": list(managers)}
