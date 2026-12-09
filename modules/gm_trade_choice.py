"""
gm_trade_choice.py -- G2b: the engine picks a trade's forced drop and the short side's fill
(claude/HANDOFF_G2B_TRADE_DROP_AND_FILL_2026-12-09.md; Nick's words claude/G2B_NOTES_2026-12-08.md).

    after_inputs(inputs, trade) -> MondayInputs     advice's inputs with the trade applied
    choose(inputs, trade, settings=None, rules=None, limits=LIMITS) -> {manager: record}
    with_choices(trade, chosen) -> Trade            (gm_trade) the drops and adds put in the trade

THE QUESTION (Nick, 12-08): "it should pick whatever the player to drop... that would be best for the
manager's 'Balanced' percentage values"; "keyonte may be the best guy to drop for LeBron, but he might not
be the best guy to drop for Sabonis... Lebron and Sabonis have different positions, and schedules"; and
"if I did make this trade, my next move would be to then go add a player to get my roster back to a full
15". So, for each side of a checked trade (gm_trade.check):
  - OVER its active spots with too few drops named: the engine chooses the rest, the set that costs that
    team least on its own Balanced value ON ITS ROSTER AFTER THE TRADE;
  - an open spot THE TRADE OPENS, no add named: the engine adds that team's best free agent on its own
    Balanced value on its roster after the trade, within the window's adds;
  - a named drop or add is honoured (a protected keeper's named drop is noted, not refused).
Both sides are chosen in this ONE pass, each on its own roster after the trade; then gm_trade prices the
trade (its two season passes) with the choices as known moves. READ-ONLY.

HOW (advice's own functions; nothing priced a second way):
  - THE ROSTER AFTER THE TRADE (after_inputs): the advice inputs gm_context loads (advice_live.build: the
    clock's horizon, whose first week IS the trade's window -- gm_trade.window_of), with the trade's known
    moves (gm_trade.Trade.known: its named drops and adds) merged into the roster plan's known moves
    (advice_v2.PlanSpec, advice_v2.merge_known), and each side's active roster moved: the incoming in, the
    outgoing out. An incoming player carries his keep chance (advice_live's and the plan's activation
    rule's own reading: "a player traded in carries his"). The plan with the trade and nothing chosen (P0)
    fixes what is not chosen its own way -- an over-full side by the one activation rule, an open spot by
    a replacement-level stand-in -- and it is every candidate's base AND every opponent's roster in the
    horizon (advice_v2._price_base), so the trade partner's roster is the after-trade one.
  - THE VALUE: Balanced = advice_v2.RECOMMENDED's score (the two horizon weeks' win chance with the 0.5
    title penalty): the plan rebuilt with the candidate as known moves at the window (advice_v2._plan),
    measured against P0 (advice_v2._measure against advice_v2._price_base: exactly how advice_v2.price
    and AR4's advice_goals.price_package measure a move), ranked by advice_v2.rank_key. Every candidate
    has the same base, so the best is the largest; "value" is that score against P0.
  - THE DROPS: candidates are the side's active players after the trade (an IL player is never one: only
    the active roster is over), never a protected player (advice_v2.protected_for: the top
    Settings.protected by keep chance -- ADVICE_V2_DESIGN 3a -- or the keeper candidates when the team has
    little left to play for; the one protection function, roster_plan.protected_players), read on his
    roster after the trade BEFORE any drop (protected_after: a named drop of a keeper doesn't move the next
    player into the top). Two drops are a
    SET priced as one (AR4's packages), never two singles. Screen: every candidate set by the static
    roster's horizon points without it (advice_v2.screen_total, the one screen value); the best
    LIMITS.drops_priced sets are priced in full.
  - THE FILL: candidates are the free agents at the window (MondayInputs.pool: on nobody's roster, not
    claimed in the chat -- rule 10), not out for the season; screened as advice screens an add (the
    roster plus him: screen_total; the best Settings.adds_screen), and the best LIMITS.adds_priced sets of
    k (k open spots; for k > 1 the sets of the best LIMITS.combo_pool singles, screened) priced in full.
    THE ADDS: roster_plan.window_adds (the one budget rule) at the window, less the stand-ins P0 adds there
    for an IL placement or an injured drop (the plan's step 3 fills those first); named adds first. With
    none left the spot waits: the trade pass leaves it to the plan, whose stand-in fills it at the next
    window (today's rule), and the record says which Monday.
  - THE NOISE: the runner-up is "within the noise" when its value is within the goals' bar of the pick's
    (advice_goals.NoiseRules.bar for a near goal: noise_z x the paired SE, at least noise_floor), the SE
    from the two horizon weeks' per-draw win difference (advice_v2._win_draws on the same keyed draws).
    The title penalty's part is counted as measured (it has no per-draw spread here).
"""

from __future__ import annotations

from dataclasses import dataclass, replace
from itertools import combinations
from typing import Optional, Sequence


@dataclass(frozen=True)
class Limits:
    """How many candidates are priced in full (the screen keeps the rest out). G2b section 4: cut these if
    the card runs past 3 minutes."""
    drops_priced: int = 8      # drop sets priced in full per side
    adds_priced: int = 8       # free-agent sets priced in full per side
    combo_pool: int = 8        # k > 1 open spots: the best singles by the screen whose k-sets are screened


LIMITS = Limits()
OPEN_SPOT = "Replacement for open spot"          # roster_plan's name for an open spot's stand-in


def _refuse(why: str):
    from .gm_trade import TradeRefused
    return TradeRefused(why)


def _empty() -> dict:
    return {"il_place": [], "drop": [], "add": [], "il_activate": []}


def _on(name: str, names) -> Optional[str]:
    from .data_loader import PlayerIndex
    return PlayerIndex({n: n for n in names}).canonical(name)


# =============================================================================
# the roster after the trade
# =============================================================================

def after_inputs(inputs, trade):
    """advice's MondayInputs with the trade applied (the module's THE ROSTER AFTER THE TRADE). Refuses when
    the trade's window is not the inputs' horizon, or a traded player is not where the advice inputs have
    him (the ledger's view and advice's disagree: never priced on a guess)."""
    from . import advice_v2 as av
    w = int(trade.window_week)
    if int(inputs.horizon[0]) != w:
        raise _refuse(f"the trade's window (week {w}) is not advice's horizon (week {inputs.horizon[0]})")
    plan = av.PlanSpec({**inputs.plan.args, "known": av.merge_known(inputs.plan.args.get("known") or {},
                                                                     trade.known())})
    mans = dict(inputs.managers)
    added = set()
    for m, gets, gives in ((trade.a, trade.a_gets, trade.b_gets), (trade.b, trade.b_gets, trade.a_gets)):
        o = trade.b if m == trade.a else trade.a
        st, so = inputs.managers[m], inputs.managers[o]
        gv = []
        for n in gives:
            hit = _on(n, st.active)
            if hit is None:
                raise _refuse(f"{n} is not on {m}'s active roster in advice's inputs (the ledger and advice "
                              "disagree): the trade can't be priced on a guess")
            gv.append(hit)
        gt_ = []
        for n in gets:
            hit = _on(n, so.active)
            if hit is None:
                raise _refuse(f"{n} is not on {o}'s active roster in advice's inputs (the ledger and advice "
                              "disagree): the trade can't be priced on a guess")
            gt_.append(hit)
        named_adds = list(trade.adds.get(m, ()))
        added |= set(named_adds)
        out = set(gv) | {(_on(n, list(st.active) + gt_) or n) for n in trade.drops.get(m, ())}
        inn = gt_ + named_adds

        def moved(active, out=out, inn=inn):
            return tuple(n for n in active if n not in out) + tuple(n for n in inn if n not in out
                                                                     and n not in active)
        keep = dict(st.keep)
        keep.update({n: so.keep[n] for n in gt_ if n in so.keep})
        joining = frozenset(st.joining) | {n for n in gt_ if n in so.joining} | set(named_adds)
        later = None if st.later is None else (moved(st.later[0]), tuple(st.later[1]))
        mans[m] = replace(st, active=moved(st.active), keep=keep, joining=joining, later=later)
    pool = tuple(n for n in inputs.pool if n not in added)
    return replace(inputs, plan=plan, managers=mans, pool=pool, prior={}, locked={}, _ctx={})


# =============================================================================
# pricing a candidate (advice's own measure)
# =============================================================================

def _base(ai, m, settings, memo):
    from . import advice_v2 as av
    k = ("base", m)
    if k not in memo:
        memo[k] = av._price_base(ai, m, settings)
    return memo[k]


def win_draws(ai, m, settings, b, P):
    """Per draw, the score's win part (RECOMMENDED's w1, w2 x each horizon week's win indicator,
    advice_v2._win_draws on _scores' keyed draws, against b's opponents): what the paired SE is taken on.
    None when neither week has a matchup."""
    import numpy as np
    from . import advice_v2 as av
    wts = (av.RECOMMENDED.w1, av.RECOMMENDED.w2)
    tot = None
    for k, w in enumerate(b["hz"]):
        if w is None or b["opp_sc"][k] is None:
            continue
        sc = av._scores(ai, m, *av.plan_roster(P, m, w), w, settings)[0]
        x = wts[k] * av._win_draws(sc, b["opp_sc"][k], b["ties"][k])
        tot = x if tot is None else tot + x
    return None if tot is None else np.asarray(tot, float)


def price_set(ai, m, kind: str, names: Sequence[str], settings, memo) -> Optional[dict]:
    """One candidate set (kind "drop" or "add") priced as one: the plan with it as known moves at the
    window, measured against P0 (advice_v2._measure / _price_base). None when the plan refuses it."""
    from . import advice_v2 as av
    w = int(ai.horizon[0])
    e = _empty()
    e[kind] = list(names)
    try:
        P = av._plan(ai, {w: {m: e}})
    except (ValueError, KeyError, AssertionError):
        return None
    b = _base(ai, m, settings, memo)
    r = av._measure(ai, m, settings, b, P)
    pp = av.Priced(av.Move(m, f"trade_{kind}", names[0]), r["dwp"], b["wp_base"], r["dpts"], r["dstarts"],
                   r["dT_horizon"], r["dT_later"], r["dpts_later"], b["lbar"], None, r["by_week"], r["dT_rs"],
                   r["dT_po"], rs_draws=r["rs_draws"])
    key = av.rank_key(av.RECOMMENDED, pp)
    return {"players": list(names), "value": float(key[0]), "pts": float(key[1]), "key": key, "priced": pp,
            "wins": win_draws(ai, m, settings, b, P), "plan": P}


def _rank(ai, m, kind, sets, settings, rules, memo) -> dict:
    """The sets priced and ranked; the pick, the runner-up and whether it is within the noise."""
    import numpy as np
    from . import advice_goals as ag
    rows = [r for r in (price_set(ai, m, kind, s, settings, memo) for s in sets) if r is not None]
    if not rows:
        raise _refuse(f"no {('drop' if kind == 'drop' else 'free agent')} for {m} could be priced on his roster "
                      "after the trade (the roster plan refused every candidate)")
    rows.sort(key=lambda r: (-r["key"][0], -r["key"][1], tuple(r["players"])))
    best = rows[0]
    out = {"players": best["players"], "value": round(best["value"], 6), "pts": round(best["pts"], 3),
           "priced": len(rows), "ranked": [{"players": r["players"], "value": round(r["value"], 6)} for r in rows],
           "_rows": rows}
    if len(rows) > 1:
        ru = rows[1]
        gap = float(best["key"][0] - ru["key"][0])
        se = None
        if best["wins"] is not None and ru["wins"] is not None and len(best["wins"]) > 1:
            d = best["wins"] - ru["wins"]
            se = float(np.std(d, ddof=1) / np.sqrt(d.size))
        bar = None
        if rules is not None and se is not None:
            bal = ag.Goal("balanced", "Balanced", "", tuple(w for w in ai.horizon if w is not None), ag.NEAR,
                          "balanced")
            bar = float(rules.bar(bal, int(ai.horizon[0]), se))
        out["runner_up"] = {"players": ru["players"], "value": round(ru["value"], 6), "gap": round(gap, 6),
                            "se": None if se is None else round(se, 6), "bar": None if bar is None else round(bar, 6),
                            "within": None if bar is None else bool(gap <= bar)}
    return out


# =============================================================================
# the choices
# =============================================================================

def protected_after(inputs, trade, m: str, settings) -> frozenset:
    """m's protected players on his roster after the trade, BEFORE any drop (a named drop doesn't move
    another keeper into the top: advice_v2.protected_for on the trade without its drops)."""
    from . import advice_v2 as av
    return av.protected_for(after_inputs(inputs, replace(trade, drops={})), m, settings)


def choose_drops(ai, m: str, k: int, settings, rules, limits: Limits = LIMITS, memo=None, prot=None) -> dict:
    """The k drops that cost m least on his Balanced value on his roster after the trade (the module's
    THE DROPS). prot: his protected players (protected_after); default, read on `ai`."""
    from . import advice_v2 as av
    memo = {} if memo is None else memo
    st = ai.managers[m]
    prot = av.protected_for(ai, m, settings) if prot is None else frozenset(prot)
    cands = sorted(n for n in st.active if n not in prot)
    if len(cands) < k:
        raise _refuse(f"{m} must drop {k} after the trade, but only {len(cands)} of his active players aren't "
                      f"protected keepers ({', '.join(sorted(prot))}): name his drop{'s' if k > 1 else ''}")
    R = list(st.active)
    sets = list(combinations(cands, int(k)))
    scr = {s: av.screen_total(ai, settings, [n for n in R if n not in s])[0] for s in sets}
    order = sorted(sets, key=lambda s: (-scr[s], s))[:limits.drops_priced]
    out = _rank(ai, m, "drop", order, settings, rules, memo)
    out.update(candidates=len(cands), screened=len(sets), protected=sorted(prot))
    return out


def adds_left(ai, m: str, P0: dict) -> int:
    """The adds m has at the trade's window for its open spots: roster_plan.window_adds (the one budget
    rule), less the stand-ins the plan as it stands with the trade (P0) adds there for an IL placement or
    an injured drop (its step 3 fills those first)."""
    from . import roster_plan as rp
    a = ai.plan.args
    w = int(ai.horizon[0])
    budget = rp.window_adds(a["rules"], w, a["start_week"], a.get("start_adds_used") or {}, m)
    v = (P0.get(w) or {}).get(m) or {}
    other = [n for n in v.get("added") or [] if not str(n).startswith(OPEN_SPOT)]
    return max(0, budget - len(other))


def next_window(ai) -> Optional[str]:
    """The plan's next window day after the trade's (ISO), or None: none left this season."""
    w = int(ai.horizon[0])
    nxt = sorted((int(x), d) for x, d in ai.plan.args.get("windows") or [] if int(x) > w)
    return nxt[0][1].isoformat() if nxt else None


def choose_fill(ai, m: str, k: int, settings, rules, limits: Limits = LIMITS, memo=None) -> dict:
    """m's best k free agents on his Balanced value on his roster after the trade (the module's THE FILL)."""
    from . import absence, advice_v2 as av
    memo = {} if memo is None else memo
    st = ai.managers[m]
    pool = [f for f in ai.pool if not absence.season_out(ai.status(f))]
    if len(pool) < k:
        raise _refuse(f"only {len(pool)} free agents can fill {m}'s open spots")
    R = list(st.active)
    one = {f: av.screen_total(ai, settings, R + [f])[0] for f in pool}
    top = sorted(pool, key=lambda f: (-one[f], f))[:settings.adds_screen]
    if int(k) == 1:
        order = [(f,) for f in top][:limits.adds_priced]
        screened = len(pool)
    else:
        sets = list(combinations(top[:limits.combo_pool], int(k)))
        scr = {s: av.screen_total(ai, settings, R + list(s))[0] for s in sets}
        order = sorted(sets, key=lambda s: (-scr[s], s))[:limits.adds_priced]
        screened = len(pool)
    out = _rank(ai, m, "add", order, settings, rules, memo)
    out.update(candidates=len(pool), screened=screened)
    return out


def choose(inputs, trade, *, settings=None, rules=None, limits: Limits = LIMITS) -> dict:
    """{manager: record} for both sides of a checked trade, each chosen on its own roster after the trade:
      "drops": choose_drops' record (when it is over its active spots with too few drops named);
      "adds": choose_fill's record (when the trade opens a spot no add names, and an add is left);
      "waits": {"spots", "until", "week"} (open spots with no add left at the window: the plan's
               stand-in fills them at the next window, as today);
      "named_drops", "protected_named": the drops he named, and which of them are protected keepers;
      "named_adds", "adds_left": his named adds, and the adds the window leaves for the open spots.
    RAISES TradeRefused: more named adds than adds left (rule 6), or a choice nobody can make."""
    from . import advice_v2 as av
    settings = settings or av.Settings()
    ai = after_inputs(inputs, trade)
    memo = {}
    out = {}
    P0 = None
    for m in (trade.a, trade.b):
        e = {}
        named_d = list(trade.drops.get(m, ()))
        k = int((trade.need_drops or {}).get(m, 0))
        prot = protected_after(inputs, trade, m, settings) if (named_d or k) else frozenset()
        if named_d:
            e["named_drops"] = named_d
            e["protected_named"] = [n for n in named_d if _on(n, prot) is not None]
        if k:
            e["drops"] = choose_drops(ai, m, k, settings, rules, limits, memo, prot=prot)
        named_a = list(trade.adds.get(m, ()))
        k_f = int((trade.fill_spots or {}).get(m, 0))
        if named_a or k_f:
            if P0 is None:
                P0 = av._plan(ai)
            left = adds_left(ai, m, P0)
            e["named_adds"], e["adds_left"] = named_a, left
            if len(named_a) > left:
                raise _refuse(f"{m} names {len(named_a)} add{'s' if len(named_a) > 1 else ''} at the "
                              f"{trade.window_day:%a %m-%d} window but has {left} week-{trade.window_week} add"
                              f"{'' if left == 1 else 's'} left for it: 3 adds per team per fantasy week (rule 6).")
            n = min(k_f, left - len(named_a))
            if n > 0:
                e["adds"] = choose_fill(ai, m, n, settings, rules, limits, memo)
            if k_f > n:
                e["waits"] = {"spots": k_f - n, "until": next_window(ai), "week": int(trade.window_week)}
        if e:
            out[m] = e
    return out


def public(chosen: dict) -> dict:
    """The record without the internal rows (JSON-able)."""
    out = {}
    for m, e in (chosen or {}).items():
        x = {}
        for k, v in e.items():
            x[k] = {kk: vv for kk, vv in v.items() if not kk.startswith("_")} if isinstance(v, dict) else v
        out[m] = x
    return out
