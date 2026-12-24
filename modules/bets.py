"""
bets.py -- bets on the lines, record keeping only (BT1; claude/HANDOFF_BT1_BETS_2026-12-17.md,
Nick's words in claude/BETS_IDEA_2026-12-11.md, the mock he approved 12-17). THE ONE DEFINITION of
the markets, the odds a bet carries, how a bet is decided, a manager's net from bets and the fewest
payments that settle the league. The GM Worker (deploy/gm-worker/src/bets.js) keeps the bets
themselves (D1 "bets"); it prices only from what this module puts in the snapshot, and it uses the
same cents arithmetic (a test pins both sides to the same table).

NOTHING IS PAID THROUGH THE APP. No cut, no money held. Bets net with the season's pots in April
(settle_up), as the league already settles its money.

THE MARKETS (markets_part -> the snapshot's "bets"; the Worker strips it from the GM's prompt)
  matchups   every matchup this week, from the live line (live_lines_page.payload_path, the one
             file the hub's line comes from): moneyline (the engine's win chance as American odds,
             simulator_betting.probability_to_american_odds, no vig), spread and total (the
             engine's 50/50 points: EVEN MONEY both sides, +100). A matchup whose win chance
             prints 0.0% or 100.0% (or under 0.1% / over 99.9%) is decided: not offered.
  season     League Champion (title_odds), Playoff Champion (playoff_odds), Cup winner
             (cup_odds): one yes/no market per manager, odds from his chance (no vig). Each side
             under 0.1% or over 99.9% isn't offered. Each market ends on its stage's last day.
  custom only  regular-season win totals and the points leader (weeks 1-15): the engine prices
             neither (the season pass keeps no win distribution and no points race), so they are
             offered at custom odds only, never estimated (the handoff, s.1.5).
  custom     free text, both agree on the words and the odds; the commissioner marks the result.

THE ODDS ON A BET. American odds O on stake S (whole dollars, at most rules().cap_dollars):
  O < 0: the side wins S * 100 / |O|;  O > 0: the side wins S * O / 100 (to_win_cents, in cents,
  half up). The accepter takes the exact other side: he risks what the proposer would win, to win
  the proposer's stake (-140 on $20: the proposer risks $20 to win $14.29; the accepter risks
  $14.29 to win $20).

THE CAP (Nick 12-23): the most EITHER side can lose. rules().cap_dollars bounds the stake and what
the stake would win (the accepter's risk): $50 at +9900 would have had the other side owing $4,950.

THE ONE INTEGRITY RULE: no betting against your own team (Nick 12-11), futures included.
  against(m, market, side): his matchup's other side (moneyline, spread), the Under on his own
  matchup's total, and "no" on himself in a season market. Checked for the proposer's side and for
  the accepter's (the other) side, by the Worker at propose / accept and again here at settle.

SETTLING (settle_all; scripts/bets.py settle, the nightly's step before the run)
  a matchup  from RECORDS.json weekly_scores (calibration_log.weekly_scores: the same numbers the
             published lines are settled on), once both sides have a score. Win, lose, or PUSH on an
             exact spread, total or tie. Every run decides every matched bet again, so a stat
             correction that changes RECORDS re-settles a bet (the Worker keeps the earlier result
             and the time it changed).
  a season   when its stage's last week is in RECORDS for every manager: season_outcomes' League
  market     Champion, Playoff Champion and Cup winner.
  custom     the commissioner's tap in his GM (the Worker decides it; this module only checks it).
  void       a bet that breaks a rule on the re-check (either side over the cap, against his own team, matched
             after the first tip): void, with the reason, for Nick.

THE SEASON (season_money, settle_up): each manager's pots (money.nets, once decided) plus his bets
net to one number; the nets sum to 0.00; settle_up finds the FEWEST payments that clear every
balance (an exact search over the league's zero-sum groups: n - groups payments).
"""

from __future__ import annotations

import json
import re
from datetime import date, datetime
from pathlib import Path
from typing import Dict, Iterable, List, Optional, Tuple

SCHEMA = 1
BETS_JSON = Path("output") / "bets_ledger.json"
KINDS = ("moneyline", "spread", "total")
SEASON_MARKETS = (("title", "League Champion", "title_odds", "ros"),
                  ("playoff", "Playoff Champion", "playoff_odds", "finals"),
                  ("cup", "Cup winner", "cup_odds", "cup"))
CUSTOM_ONLY = (("wins", "Regular-season wins, weeks 1\u201315"),
               ("points", "Points leader, weeks 1\u201315"))
MIN_PCT = 0.1                 # a side under 0.1% (or over 99.9%) is decided: not offered
EVEN = 100                    # spreads and totals: even money both sides
ODDS_MAX = 10000              # |American odds| on a custom bet: 100..10000
CUSTOM_TEXT_MAX = 200
MINUS = "\u2212"
MANAGER_RE = re.compile(r"[A-Za-z][A-Za-z0-9 _.\-]{0,31}")


class BetsError(RuntimeError):
    """A rule, a market or a bet the module can't place; named."""


# =============================================================================
# the rules (league_config "bets", every key required)
# =============================================================================

def rules(cfg: Optional[dict] = None) -> dict:
    """{"live", "cap_dollars", "custom_days"} from league_config bets. RAISES BetsError on a missing
    or malformed key (never defaulted)."""
    if cfg is None:
        from .data_loader import _LEAGUE_CONFIG as cfg
    b = cfg.get("bets")
    if not isinstance(b, dict):
        raise BetsError("league_config.json has no bets block (BT1): add it; the engine will not guess it")
    for k in ("live", "cap_dollars", "custom_days"):
        if k not in b:
            raise BetsError(f"league_config.json bets.{k} is missing: add it; the engine will not guess it")
    live = b["live"]
    if not (live is True or live is False or (isinstance(live, list) and all(isinstance(x, str) and x for x in live))):
        raise BetsError(f"bets.live must be false, true or a list of managers, not {live!r}")
    cap = b["cap_dollars"]
    if type(cap) is not int or not 1 <= cap <= 1000:
        raise BetsError(f"bets.cap_dollars must be whole dollars, 1 to 1000, not {cap!r}")
    days = b["custom_days"]
    if type(days) is not int or not 1 <= days <= 60:
        raise BetsError(f"bets.custom_days must be 1 to 60 days, not {days!r}")
    return {"live": live, "cap_dollars": cap, "custom_days": days}


def hub_live(r: dict) -> bool:
    """The hub shows its Bet links when bets are on for anyone (the page can't know its viewer;
    the Worker says no to anyone not in BETS_LIVE)."""
    return r["live"] is True or (isinstance(r["live"], list) and bool(r["live"]))


# =============================================================================
# the money (cents; the Worker's toWinCents is the same arithmetic)
# =============================================================================

def check_odds(odds) -> int:
    if type(odds) is not int or abs(odds) < 100 or abs(odds) > ODDS_MAX:
        raise BetsError(f"American odds are whole numbers from 100 to {ODDS_MAX} either way, not {odds!r}")
    return odds


def to_win_cents(stake_cents: int, odds: int) -> int:
    """What a side with these American odds wins on this stake, in cents, half up.
    -140 on 2000 -> 1429; +140 on 1429 -> 2001; +100 on 2000 -> 2000."""
    if type(stake_cents) is not int or stake_cents <= 0:
        raise BetsError(f"a stake is a positive number of cents, not {stake_cents!r}")
    o = check_odds(odds)
    if o < 0:
        return (stake_cents * 100 * 2 + (-o)) // (2 * (-o))
    return (stake_cents * o * 2 + 100) // 200


def sides_cents(stake_cents: int, odds: int) -> dict:
    """{"proposer": {"risk", "win"}, "accepter": {"risk", "win"}}: the accepter takes the exact
    other side (no vig)."""
    w = to_win_cents(stake_cents, odds)
    return {"proposer": {"risk": stake_cents, "win": w}, "accepter": {"risk": w, "win": stake_cents}}


def american(chance_pct: float) -> int:
    """A chance (0-100) as American odds: the engine's one conversion (no vig, rounded to 5)."""
    from .simulator_betting import probability_to_american_odds
    return int(probability_to_american_odds(float(chance_pct) / 100.0))


def offered(chance_pct: float) -> bool:
    v = float(chance_pct)
    return MIN_PCT <= v <= 100.0 - MIN_PCT


def usd(cents: int, sign: bool = False) -> str:
    """$14.29; with sign: +$14.29, \u2212$14.29, $0.00."""
    c = int(cents)
    t = f"${abs(c) // 100:,}.{abs(c) % 100:02d}"
    if not sign:
        return ("\u2212" if c < 0 else "") + t
    return "+" + t if c > 0 else ("\u2212" + t if c < 0 else t)


def odds_text(odds: int) -> str:
    return f"+{odds}" if odds > 0 else f"\u2212{-odds}"


# =============================================================================
# markets
# =============================================================================

def matchup_markets(line: dict) -> List[dict]:
    """The week's matchup markets from a live-line payload (live_lines_page's file). Each:
    {"id": matchup_id, "week", "a", "b", "spread": {"a", "b"}, "total", "ml": {"a", "b"},
    "win": {"a", "b"} (percent), "open": bool, "why": "" or why it isn't offered}."""
    from .simulator_betting import matchup_id
    week = int(line["week"])
    out = []
    for ln in line.get("lines") or []:
        a, b = ln["manager_a"], ln["manager_b"]
        wa, wb = float(ln["win_prob_a"]), float(ln["win_prob_b"])
        if abs(wa + wb - 100.0) > 0.01:
            raise BetsError(f"week {week} {a} v {b}: the win chances sum to {wa + wb}, not 100")
        sa, sb = float(ln["spread_a"]), float(ln["spread_b"])
        if sa != -sb:
            raise BetsError(f"week {week} {a} v {b}: the spreads {sa} and {sb} aren't one line")
        ok = offered(wa)
        out.append({"id": matchup_id(a, b), "week": week, "a": a, "b": b,
                    "spread": {"a": sa, "b": sb}, "total": float(ln["over_under"]),
                    "ml": {"a": american(wa), "b": american(wb)}, "win": {"a": round(wa, 1), "b": round(wb, 1)},
                    "open": ok, "why": "" if ok else "decided: the win chance is past 99.9%"})
    return out


def season_markets(latest: dict, ends: Dict[str, str]) -> List[dict]:
    """The season markets from the latest title-odds run (output/title_odds_latest.json). ends:
    {"title": ISO day, ...} (each stage's last day). Each: {"id", "label", "ends", "as_of",
    "sides": [{"m", "chance", "yes", "no", "open"}]}: yes/no odds from his chance, no vig. ends may be {} (the hub's
    view, which shows no end)."""
    out = []
    for mid, label, key, _stage in SEASON_MARKETS:
        odds = latest.get(key)
        if not isinstance(odds, dict) or not odds:
            raise BetsError(f"the title-odds run has no {key}: the {label} market can't be priced")
        tot = sum(float(v) for v in odds.values())
        if abs(tot - 100.0) > 0.05:
            raise BetsError(f"the title-odds run's {key} sum to {tot:.3f}, not 100")
        sides = []
        for m in sorted(odds, key=lambda x: (-float(odds[x]), x)):
            c = float(odds[m])
            ok = offered(c)
            sides.append({"m": m, "chance": round(c, 1), "yes": american(c) if ok else None,
                          "no": american(100.0 - c) if ok else None, "open": ok})
        out.append({"id": mid, "label": label, "ends": (ends or {}).get(mid), "as_of": latest.get("as_of"), "sides": sides})
    return out


def stage_ends(wk_dates: dict) -> Dict[str, str]:
    """{"title", "playoff", "cup": the last day of the stage that decides it} (config postseason_format,
    ranges.stage_weeks_cfg, the one reader)."""
    from .hub_v2.ranges import stage_weeks_cfg
    st = stage_weeks_cfg()
    out = {}
    for mid, _label, _key, stage in SEASON_MARKETS:
        last = int(st[stage][1])
        days = wk_dates.get(last) or wk_dates.get(str(last))
        if not days:
            raise BetsError(f"week {last} has no dates: the {mid} market can't end")
        d = days[-1]
        out[mid] = d.isoformat() if isinstance(d, date) else str(d)[:10]
    return out


def markets_part(ctx) -> dict:
    """The snapshot's "bets" (gm_snapshot.build): what the Worker prices from. RAISES (the part is
    then named in "missing" and the Worker keeps bets closed: it never prices without one)."""
    from . import live_lines_page, price_lock, title_odds_run
    from .gm_snapshot import run_id
    r = rules()
    g = ctx.grid()
    today = g.today
    line = live_lines_page.load_payload(live_lines_page.payload_path(int(g.week), ctx.base))
    if int(line.get("week", -1)) != int(g.week):
        raise BetsError(f"the live line is for week {line.get('week')}, not {g.week}")
    latest = title_odds_run.load_latest(ctx.base)
    sched = getattr(ctx.data, "nba_schedule", None)
    tip = price_lock.first_tip(today, sched)
    from .data_loader import CURRENT_SEASON
    return {"schema": SCHEMA, "league_season": CURRENT_SEASON, "run": run_id(ctx.base), "today": today.isoformat(),
            "first_tip": tip.isoformat(timespec="minutes") if tip else None,
            "cap_dollars": r["cap_dollars"], "custom_days": r["custom_days"],
            "line": {"week": int(line["week"]), "as_of": line.get("generated_at") or line.get("as_of")},
            "matchups": matchup_markets(line),
            "season": season_markets(latest, stage_ends(g.wk_dates)),
            "custom_only": [{"id": k, "label": v} for k, v in CUSTOM_ONLY]}


# =============================================================================
# a bet's market and sides (the Worker's row, as /bets_ledger gives it)
# =============================================================================

SIDES = {"moneyline": ("a", "b"), "spread": ("a", "b"), "total": ("over", "under"), "season": ("yes", "no"),
         "custom": ("proposer",)}


def other(kind: str, side: str) -> str:
    s = SIDES[kind]
    if len(s) == 1:
        return "accepter"
    if side not in s:
        raise BetsError(f"{kind} has no side {side!r}")
    return s[1] if side == s[0] else s[0]


def kind_of(market: dict) -> str:
    k = market.get("k")
    if k == "m":
        if market.get("kind") not in KINDS:
            raise BetsError(f"a matchup market's kind is one of {KINDS}, not {market.get('kind')!r}")
        return market["kind"]
    if k == "s":
        return "season"
    if k == "c":
        return "custom"
    raise BetsError(f"not a market: {market!r}")


def against(m: str, market: dict, side: str) -> bool:
    """The one integrity rule (Nick 12-11): would `m` on `side` be betting against his own team?
    His matchup's other side (moneyline, spread), the Under on his own matchup, "no" on himself.
    A custom bet can't be read: the commissioner's call (False here)."""
    kind = kind_of(market)
    if kind in ("moneyline", "spread"):
        a, b = market["a"], market["b"]
        return (m == a and side == "b") or (m == b and side == "a")
    if kind == "total":
        return m in (market["a"], market["b"]) and side == "under"
    if kind == "season":
        return market["m"] == m and side == "no"
    return False


def describe(market: dict, side: str, line=None) -> str:
    """The side in words: "Marcus to beat Tyler", "Marcus \u221238.5", "Over 3,410", "Marcus to be
    League Champion", "Marcus not to be League Champion", or the custom text."""
    kind = kind_of(market)
    if kind == "moneyline":
        w, o = (market["a"], market["b"]) if side == "a" else (market["b"], market["a"])
        return f"{w} to beat {o}"
    if kind == "spread":
        who = market["a"] if side == "a" else market["b"]
        v = float(line)
        sign = "+" if v > 0 else (MINUS if v < 0 else "")
        return f"{who} {sign}{abs(v):g}"
    if kind == "total":
        return f"{'Over' if side == 'over' else 'Under'} {float(line):,.1f}"   # DEC1: one decimal, as the GM's numText
    if kind == "season":
        label = dict((k, v) for k, v, _a, _b in SEASON_MARKETS).get(market["id"], market["id"])
        return f"{market['m']} {'to be' if side == 'yes' else 'not to be'} {label}" if market["id"] != "cup" \
            else f"{market['m']} {'to win' if side == 'yes' else 'not to win'} the Cup"
    return str(market.get("text") or "")


# =============================================================================
# settling
# =============================================================================

def finals(records: dict) -> Dict[int, Dict[str, float]]:
    """{week: {manager: score}}: RECORDS.json's weekly scores (calibration_log.weekly_scores, the
    one reader; the published lines are settled on the same numbers)."""
    from .calibration_log import weekly_scores
    return weekly_scores(records)


def stage_done(fin: dict, managers: Iterable[str], last_week: int) -> bool:
    ms = list(managers)
    return all(m in (fin.get(w) or {}) for w in range(1, int(last_week) + 1) for m in ms)


def season_winners(season: str, records: dict, schedule, managers: Iterable[str]) -> Dict[str, Optional[str]]:
    """{"title", "playoff", "cup": the winner, or None until the stage's last week is in RECORDS for
    every manager} (season_outcomes: the League Champion, the Playoff Champion, the Cup winner)."""
    from .hub_v2.ranges import stage_weeks_cfg
    from . import season_outcomes as so
    fin = finals(records)
    st = stage_weeks_cfg()
    ready = {mid: stage_done(fin, managers, st[stage][1]) for mid, _l, _k, stage in SEASON_MARKETS}
    if not any(ready.values()):
        return {mid: None for mid, *_ in SEASON_MARKETS}
    lc, pc, cc, _ = so.season_outcomes(season, records, schedule)
    got = {"title": lc, "playoff": pc, "cup": cc}
    return {mid: (got[mid] if ready[mid] else None) for mid, *_ in SEASON_MARKETS}


def recheck(bet: dict, r: dict, first_tip_of=None) -> Optional[str]:
    """The rules again, at settle (the Worker checked them at propose and accept). A reason when the
    bet breaks one (the bet is then void, for Nick), else None. first_tip_of(day) -> the day's first
    tip (aware datetime) or None; None skips the timing check (custom bets have no market close)."""
    stake = bet.get("stake_cents")
    if type(stake) is not int or stake <= 0 or stake % 100:
        return "the stake isn't whole dollars"
    if stake > r["cap_dollars"] * 100:
        return f"the stake is over the ${r['cap_dollars']} cap"
    try:
        check_odds(bet.get("odds"))
        kind = kind_of(bet["market"])
    except BetsError as e:
        return str(e)
    if to_win_cents(stake, bet["odds"]) > r["cap_dollars"] * 100:
        return f"the other side could lose more than the ${r['cap_dollars']} cap"
    if bet.get("proposer") == bet.get("accepter"):
        return "a manager can't take both sides"
    if kind != "custom":
        side = bet.get("side")
        if side not in SIDES[kind]:
            return f"{kind} has no side {side!r}"
        if against(bet["proposer"], bet["market"], side):
            return f"{bet['proposer']} bet against his own team"
        if against(bet["accepter"], bet["market"], other(kind, side)):
            return f"{bet['accepter']} took the side against his own team"
        if kind in ("spread", "total") and not bet.get("custom_odds") and bet["odds"] != EVEN:
            return "a spread or total at the engine's line is even money"
        if first_tip_of is not None and bet.get("matched_at"):
            t = datetime.fromisoformat(str(bet["matched_at"]).replace("Z", "+00:00"))
            from .league_clock import league_tz
            lt = t.astimezone(league_tz())
            tip = first_tip_of(lt.date())
            if tip is not None and lt >= tip:
                return "it was matched after the day's first tip"
    return None


def decide(bet: dict, fin: dict, winners: dict) -> Optional[Tuple[str, str]]:
    """(result, words) for a matched bet once its market is decided, else None. result: "proposer"
    (his side won), "accepter", "push" (an exact spread, total or tie: stakes back). Custom bets are
    the commissioner's (None here)."""
    mk = bet["market"]
    kind = kind_of(mk)
    side = bet["side"]
    if kind == "custom":
        return None
    if kind == "season":
        w = (winners or {}).get(mk["id"])
        if not w:
            return None
        yes = w == mk["m"]
        won = yes if side == "yes" else not yes
        return ("proposer" if won else "accepter"), f"{w} won it"
    sc = fin.get(int(mk["week"])) or {}
    sa, sb = sc.get(mk["a"]), sc.get(mk["b"])
    if sa is None or sb is None:
        return None
    sa, sb = round(float(sa), 2), round(float(sb), 2)
    words = f"{mk['a']} {sa:,.2f}, {mk['b']} {sb:,.2f}"
    if kind == "moneyline":
        if sa == sb:
            return "push", words + ": a tie"
        a_won = sa > sb
        return ("proposer" if a_won == (side == "a") else "accepter"), words
    if kind == "spread":
        ln = float(bet["line"])                       # the proposer's side's number
        mine, theirs = (sa, sb) if side == "a" else (sb, sa)
        d = round(mine + ln - theirs, 2)
        if d == 0:
            return "push", words + ": exactly the spread"
        return ("proposer" if d > 0 else "accepter"), words
    tot = round(sa + sb, 2)
    ln = float(bet["line"])
    if tot == ln:
        return "push", words + ": exactly the total"
    over = tot > ln
    return ("proposer" if over == (side == "over") else "accepter"), words + f" (total {tot:,.2f})"


def net_of(bet: dict, result: str) -> Dict[str, int]:
    """{proposer: cents, accepter: cents} for a result (they sum to 0)."""
    s = sides_cents(int(bet["stake_cents"]), int(bet["odds"]))
    if result == "proposer":
        v = s["proposer"]["win"]
    elif result == "accepter":
        v = -s["proposer"]["risk"]
    elif result in ("push", "void"):
        v = 0
    else:
        raise BetsError(f"not a result: {result!r}")
    return {bet["proposer"]: v, bet["accepter"]: -v}


def settle_all(bets: Iterable[dict], fin: dict, winners: dict, r: dict, first_tip_of=None) -> List[dict]:
    """Every matched or settled engine-decided bet, decided again (a stat correction re-settles):
    [{"id", "result", "net_proposer_cents", "why"}]. Custom bets are left to the commissioner; a
    custom bet the commissioner marked is re-checked for the cap only."""
    out = []
    for b in bets:
        if b.get("state") not in ("matched", "settled"):
            continue
        kind = kind_of(b["market"])
        bad = recheck(b, r, None if kind == "custom" or kind == "season" else first_tip_of)
        if bad:
            out.append({"id": b["id"], "result": "void", "net_proposer_cents": 0, "why": f"Void: {bad}."})
            continue
        if kind == "custom":
            continue
        d = decide(b, fin, winners)
        if d is None:
            continue
        res, why = d
        out.append({"id": b["id"], "result": res, "net_proposer_cents": net_of(b, res)[b["proposer"]], "why": why})
    return out


# =============================================================================
# the season: nets and the fewest payments
# =============================================================================

def bet_nets(bets: Iterable[dict], managers: Iterable[str]) -> Dict[str, int]:
    """Each manager's net from settled bets, in cents (sums to 0)."""
    out = {m: 0 for m in managers}
    for b in bets:
        if b.get("state") != "settled" or b.get("result") not in ("proposer", "accepter", "push", "void"):
            continue
        for m, v in net_of(b, b["result"]).items():
            if m not in out:
                raise BetsError(f"a bet names {m}, who isn't one of the league's managers")
            out[m] += v
    if sum(out.values()) != 0:
        raise BetsError(f"the bets' nets sum to {sum(out.values())} cents, not 0")
    return out


def settle_up(nets: Dict[str, int]) -> List[dict]:
    """The FEWEST payments that clear every balance (cents; nets sum to 0). Exact: the most disjoint
    zero-sum groups (a bitmask search; a group of k settles in k - 1 payments, none fewer), then in
    each group the biggest debtor pays the biggest creditor. [{"from", "to", "cents"}]."""
    if sum(nets.values()) != 0:
        raise BetsError(f"the nets sum to {sum(nets.values())} cents, not 0: nothing can settle them")
    people = sorted([m for m, v in nets.items() if v != 0])
    n = len(people)
    if n == 0:
        return []
    if n > 16:
        raise BetsError("settle_up is exact for up to 16 managers")
    val = [nets[m] for m in people]
    full = (1 << n) - 1
    total = [0] * (1 << n)
    for mask in range(1, 1 << n):
        low = mask & -mask
        total[mask] = total[mask ^ low] + val[low.bit_length() - 1]
    # best[mask]: the most zero-sum groups mask splits into (mask itself sums to 0)
    best = [-1] * (1 << n)
    choice = [0] * (1 << n)
    best[0] = 0
    for mask in range(1, 1 << n):
        if total[mask] != 0:
            continue
        low = mask & -mask
        sub = mask
        while sub:
            if sub & low and total[sub] == 0 and best[mask ^ sub] >= 0 and best[mask ^ sub] + 1 > best[mask]:
                best[mask], choice[mask] = best[mask ^ sub] + 1, sub
            sub = (sub - 1) & mask
    pays = []
    mask = full
    while mask:
        g = choice[mask]
        bal = {people[i]: val[i] for i in range(n) if g >> i & 1}
        while any(bal.values()):
            d = min(bal, key=lambda m: (bal[m], m))       # the most owed by
            c = max(bal, key=lambda m: (bal[m], m))       # the most owed to
            x = min(-bal[d], bal[c])
            pays.append({"from": d, "to": c, "cents": x})
            bal[d] += x
            bal[c] -= x
        mask ^= g
    return pays


def season_money(managers: List[str], bets_cents: Dict[str, int], pots: Optional[Dict[str, int]]) -> dict:
    """{"final": bool, "rows": {m: {"pots", "bets", "net"}} (cents; pots None before they're decided),
    "payments": settle_up of the nets}. pots: money.nets' dollars, both pots decided, in cents; None:
    "so far", bets only."""
    rows = {}
    for m in managers:
        p = None if pots is None else int(pots[m])
        rows[m] = {"pots": p, "bets": int(bets_cents.get(m, 0)), "net": (p or 0) + int(bets_cents.get(m, 0))}
    nets = {m: r["net"] for m, r in rows.items()}
    return {"final": pots is not None, "rows": rows, "payments": settle_up(nets)}


def pots_cents(season: str, records: dict, schedule, managers: List[str]) -> Optional[Dict[str, int]]:
    """Both pots' nets in cents once the Final's last week is in RECORDS for every manager (the
    regular season and the bracket both played), else None ("so far": bets only). The places come
    from season_outcomes' standings; money.nets is the one payout reader."""
    from .hub_v2.ranges import stage_weeks_cfg
    from . import money, season_outcomes as so
    if not stage_done(finals(records), managers, stage_weeks_cfg()["finals"][1]):
        return None
    standings = so.season_outcomes(season, records, schedule)[3]
    reg = [r["manager"] for r in sorted(standings, key=lambda r: r["regular_season_rank"])]
    br = so.bracket({r["manager"]: r["playoff_rank"] for r in standings})
    nets = money.nets(season, reg, br)
    return {m: 100 * (int(v["regular"]) + int(v["playoffs"] or 0)) for m, v in nets.items()}


# =============================================================================
# the ledger file (output/bets_ledger.json: state; the hub reads it)
# =============================================================================

def this_season(worker: dict, season: str) -> dict:
    """The Worker's /bets_ledger answer cut to one season's bets (each market carries the season it was
    proposed in, from the snapshot): last season's bets are never decided again on this season's weeks,
    and never netted into this season's money."""
    keep = [b for b in worker.get("bets") or [] if (b.get("market") or {}).get("season") == season]
    return {"bets": keep, "open_public": sum(1 for b in keep if b.get("state") == "open" and b.get("receiver") is None)}


def ledger_doc(worker: dict, results: List[dict], managers: List[str], now: datetime, run: str) -> dict:
    """The hub's ledger from the Worker's /bets_ledger answer, after this run's results were posted
    (applied here the same way the Worker applies them). Only league-visible bets: matched,
    settled, and the open proposals offered to anyone (a proposal to one manager stays between the
    two: never here)."""
    by = {x["id"]: x for x in results}
    bets = []
    for b in worker.get("bets") or []:
        b = dict(b)
        x = by.get(b["id"])
        if x is not None and b.get("state") in ("matched", "settled"):
            b["state"], b["result"], b["why"] = "settled", x["result"], x["why"]
        bets.append(b)
    nets = bet_nets(bets, managers)
    return {"schema": SCHEMA, "as_of": now.isoformat(timespec="seconds"), "run": run,
            "bets": bets, "open_public": int(worker.get("open_public") or 0), "nets_cents": nets}


def read_ledger(base) -> Optional[dict]:
    p = Path(base) / BETS_JSON
    if not p.is_file():
        return None
    d = json.loads(p.read_text(encoding="utf-8"))
    if d.get("schema") != SCHEMA:
        raise BetsError(f"{BETS_JSON.as_posix()} is schema {d.get('schema')}, not {SCHEMA}")
    return d


def write_ledger(base, doc: dict) -> Path:
    p = Path(base) / BETS_JSON
    p.parent.mkdir(parents=True, exist_ok=True)
    with open(p, "w", encoding="utf-8", newline="\n") as f:
        f.write(json.dumps(doc, ensure_ascii=False, indent=1) + "\n")
    return p
