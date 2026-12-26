"""
hub_v2/front_office.py -- Teams > <team> > Front office (FO1, 12-01;
claude/HANDOFF_FO1_FRONT_OFFICE_2026-12-01.md, the mock Nick approved 12-01).
FO2 (12-03, claude/HANDOFF_FO2_FRONT_OFFICE_REDESIGN_2026-12-03.md and Nick's
decisions, claude/FRONT_OFFICE_REDESIGN_2026-12-03.md): the same numbers, laid
out again. Every number is gathered from the one place that defines it
(nothing is recounted here; the page prints strings).

THE CARDS, top to bottom (R2a, 12-14: the batch-2 mock Nick approved 12-13;
claude/HANDOFF_R2A_MY_TEAM_TRADE_CENTER_2026-12-14.md s.2.2; data-fo-card
hooks in brackets). Every card: its eyebrow with the ⓘ right after it, at most
one meta on the right, its links in its footer (design rules A.3, A.5, A.6).
  [stand]    Where you stand (FO2's races): chips (rank, games back or ahead,
             the season series: status_parts), League Champion big (whole %,
             rule A.1) with its change this week and its trend, then the
             Playoffs, Cup and Money tiles. Footer: League ›
  [moves]    Suggested moves (Nick 12-13: it suggests, it doesn't summarise):
             FO2's Next move and Moves & Advice merged: the Moves chips and
             pending claims, Balanced's move big ("Best move · Balanced"), the
             other goals' first moves under it, and "Price another move with
             your GM" (only for this team's own "I'm..." viewer: viewer_css).
             Advice's own strings, no new pricing. Footer: Advice ›
  [trade]    the Trade Center (hub_v2/trade_center: the block, scouting on the
             other three teams, the ideas, the trade history). Footer: History ›
  [chart]    where your title odds are decided (FO1's chart). Footer: Advice ›
  [ranks]    how you rank: Team > Stats' rows, one rank badge each (rule A.8).
             Footer: Stats ›
  [weeks]    next 3 weeks, three tiles (the colours' legend in the ⓘ, rule
             A.6). Footer: Schedule ›
  [keepers]  keepers outlook. Footer: Keepers ›
WHERE THINGS WENT (R2a; nothing removed): FO2's footer rows: the trades line is
the Trade Center's footnote; the other teams are the team header's monograms
(page.py). FO2's rank ladder: the rank badge says the same.

    gather(base, payload, ctx) -> inp      the hub build's own inputs (below)
    compose(inp) -> {"order", "teams": {manager: model}}   PURE: strings only
    part_html(model, team, gm_url) -> str  one team's part (its CSS inside)
    pane(tp, mode) -> str                  the team page's Front office pane
    CSS (in the part), JS (the page's), TAP_CLASSES

WHERE EACH CARD'S NUMBERS COME FROM (one definition each)
  pills       (FO1's status sentence, now in parts: status_parts)
              League > Standings' rows (v2.league.standings: rank, record);
              games back by data_loader.parse_record_string(...).standing and
              format_games_count (the betting preview's and the standings
              storyline's own parser and formatter); the season series is
              League > History > Head to head's line for this season
              (league.h2h, its regular-season part). (The title odds and
              their change this week are the races' League Champion.)
  title chart output/stakes.json through drop_inputs.read_stakes and _row
              (the reader advice uses): each remaining regular-season week's
              rs_leverage_causal (P(League Champion | wins week w) -
              P(... | loses week w), advice_v2.title_leverage's number) and,
              from the SAME run's rows, the win chance n_win / (n_win + n_loss
              + n_tie). A week whose leverage is null is left out, never drawn
              as 0. Opponents: advice_live.opponents_for (the run's own).
  money       R2a: League > Money's own card (money_view: the expected net,
              both pots, this season), its string as printed there; no
              change line (no money history is kept)
  races       gm_scout._odds: League Champion (title), Playoff Champion
              (playoff) and Cup Champion (cup), each with its change this week
              and its last six weeks (by_week, the rows as written); the Cup
              seed now is Home's power row ("seed N": hub_state.season_points,
              get_cup_seeds). FO2's trend under League Champion: the same
              rows (trend()), on their own range.
  next move   Market > Advice's view only (next_move): Balanced's first move
              as its move card heads it (advice_page's "head", with "joins
              <Monday>"), its value and label, the header's adds and window;
              no move: Balanced's own line, as Advice prints it.
  moves       Market > Advice's own header strings (v2.market.advice: adds
              left, the window) and each claim week's adds line; the pending
              claims are the roster block's lines (the ledger's live view,
              move_ledger, as Team > Roster prints them).
  next 3 wks  gm_scout.grid_summary on the hub's own range source
              (ranges.Source.team: Team > Schedule's numbers; the empty seats
              by gm_price._empty_seats, their total and the top three). S7:
              each number toned against that week's league average of the
              same four teams' numbers (hub_v2/tones).
  advice      Market > Advice's view (v2.market.advice: advice_page made every
              string): each goal's first row, Balanced and every goal whose
              first move differs from Balanced's.
  ranks       Team > Stats' own rows (v2.tstats parts, this season: the
              value, the rank and its tone, team_stats_parts.stat_row). FO2's
              ladder step is read off that rank text (_ladder_pos).
  keepers     the roster block's keep chances (the keeper watch) in their
              keep order, the bars' widths v2.teams[m].roster.keep_w, and the
              cut at NEXT season's keeper count (data_loader.keeper_rules_for,
              cup_winner; never a literal). The keep chances are "one of your K
              keepers" (keepability_v3.line_for): a K other than the cut RAISES.
  trades      gm_scout._trades (all_trades.json + TRADES.json): per partner
              the trades and the last one's month; FO2's footer row: the same
              counts on one line and the latest month of all. No "won by
              value": no per-trade value exists for every trade (Trade of the
              Year ranks only its top trades of a season), so it's left out.

THE FINDING over the chart is templated from the data (finding()): the
opponent whose weeks lead, "twice" (or "three times") only when the ratio
says so, a single week that leads, or "No week stands out". Its thresholds
are the constants below (presentation, not a league rule).
"""

from __future__ import annotations

import json
import math
import re
from datetime import date, datetime
from typing import Optional
from urllib.parse import quote

from . import names
from .text import clean, chance1, pct_move1, num1

DOT = " · "
DASH = "—"
MINUS = "−"
ORD = {1: "1st", 2: "2nd", 3: "3rd", 4: "4th"}
NUM_WORD = {1: "one", 2: "two", 3: "three", 4: "four", 5: "five", 6: "six", 7: "seven", 8: "eight", 9: "nine"}

RANK_KEYS = ("points_per_start", "start_rate", "vs_projection", "bench_points", "out_rate", "points_for",
             "starts_per_week")                     # S7: Starts per week (Team > Stats' own row)
REPORT_WEEKS = 3                 # the next 3 weeks (gm_scout.REPORT_WEEKS)
EMPTY_TOP = 3                    # next 3 weeks: the three seats left empty most (a 14-day week names eight)
KEEP_EXTRA = 2                   # keepers card: the players just under the cut, too
# the finding (finding()): a group of weeks "stands out" when its lowest week
# is at least STANDS_OUT x the best other week; "twice" from TWICE x on
STANDS_OUT = 1.25
TWICE = 2.0
FLAT_PTS = 0.5                   # no week moves the title odds by this many points: "no week moves them much"
BIG_SHARE = 1 / 3                # the weeks drawn in the team colour: the top third by leverage (ties in)

TREND_PAD = 1.0                  # FO2: the League Champion trend's range, this many points past its rows
TILE_LONG = 5                    # FO2: a tile's starts longer than this ("128–131") in the smaller size

TAP_CLASSES = ("v2-oteam", "v2-mt-pick")      # R2a: the team header's other teams, My team's list


class FrontOfficeError(RuntimeError):
    """An input the Front office cannot read; the run row says why (soft)."""


# =============================================================================
# small strings
# =============================================================================

def _rng(a) -> str:
    lo, hi = a
    return str(lo) if lo == hi else f"{lo}–{hi}"


def _games(gb) -> str:
    from ..data_loader import format_games_count
    g = float(gb)
    return "a game" if g == 1 else "half a game" if g == 0.5 else f"{format_games_count(gb)} games"


def _rec(s: str):
    from ..data_loader import parse_record_string
    return parse_record_string(s)


def _month(d: str) -> str:
    try:
        return datetime.strptime(str(d)[:10], "%Y-%m-%d").strftime("%b %Y")
    except ValueError:
        return DASH


# =============================================================================
# gather: the hub build's own inputs (hub_state.build, after Team > Stats)
# =============================================================================

def gather(base, payload: dict, ctx: dict) -> dict:
    """compose()'s inputs from the payload as hub_state.build has made it so
    far (v2.league, v2.league_history, v2.market, v2.tstats, v2.teams, the
    roster blocks, the power rows) and ctx: data, now, today, week,
    wk_dates, ranges (the range source). Reads files only through the
    readers named in the module docstring."""
    from pathlib import Path
    from .. import advice_live as al, drop_inputs as di, gm_scout as gs
    from ..data_loader import CURRENT_SEASON, keeper_rules_for, cup_winner, _prior_season
    base = Path(base)
    v2 = payload["v2"]
    order = list(v2["team_order"])
    week, today = int(ctx["week"]), ctx["today"]
    wk = {int(w): list(v) for w, v in ctx["wk_dates"].items()}
    first = wk.get(week, [today])[0]
    tz = ctx["now"].tzinfo
    week_start = datetime(first.year, first.month, first.day, tzinfo=tz)
    inp = {"managers": order, "season": CURRENT_SEASON, "week": week, "today": today,
           "team_of": {m: v2["teams"][m]["team"] for m in order}}
    st = ((v2.get("league") or {}).get("standings") or {}).get("rows")
    if not st:
        raise FrontOfficeError("League > Standings wasn't built on this run")
    inp["standings"] = st
    pairs = ((v2.get("league_history") or {}).get("h2h") or {}).get("pairs") or {}
    inp["series"] = series_from(pairs, order, CURRENT_SEASON) if pairs else None
    inp["odds"] = {m: gs._odds(base, m, week_start=week_start) for m in order}
    inp["seeds"] = {r["manager"]: r.get("seed") for r in payload["power"]["rows"]}
    # the title chart: the stakes run's rows (one run: leverage and win chance)
    blob, note = di.read_stakes(base)
    inp["stakes"] = stakes_from(blob, di.stakes_path(base), order, week) if blob is not None else None
    inp["stakes_note"] = note
    opp_weeks = {w for s in (inp["stakes"] or {}).values() for w in s}
    grid_weeks = [w for w in range(week, week + REPORT_WEEKS) if w in wk]
    opp, _ties = al.opponents_for(ctx["data"], sorted(opp_weeks | set(grid_weeks)), order)
    inp["opponents"] = opp
    g = _Grid(ctx["ranges"], wk, today)
    inp["grid"] = {m: gs.grid_summary(g, m, grid_weeks) for m in order}
    inp["week_first"] = {w: wk[w][0] for w in grid_weeks}
    from . import tones
    inp["tones"] = tones.config()                           # S7: the week colours' bands
    inp["advice"] = ((v2.get("market") or {}).get("advice")) or None
    inp["rosters"] = {m: payload["rosters"][m] for m in order}
    inp["keep_w"] = {m: list(v2["teams"][m]["roster"]["keep_w"]) for m in order}
    inp["keep_line"] = {m: int(v2["teams"][m]["roster"]["keep_line"]) for m in order}
    nxt = _next_season(CURRENT_SEASON)
    rule = keeper_rules_for(nxt)
    inp["keeper_rule"] = {"season": nxt, "base": int(rule["base"]), "bonus": int(rule["cup_winner_bonus"]),
                          "winner": cup_winner(_prior_season(nxt))}
    inp["tstats"], inp["tstats_error"] = tstats_from(v2.get("tstats") or {}, order)
    inp["trades"] = {m: gs._trades(base, m) for m in order}
    # R2a: League > Money's net per team (the Where you stand tile), and the Trade Center's own inputs
    mv = ((v2.get("league") or {}).get("money")) or {}
    inp["money"] = ({c["m"]: c["net"] for c in mv.get("cards") or []} if not mv.get("error") else {})
    from . import trade_center
    inp["tc"] = trade_center.gather(base, payload, inp)
    return inp


def series_from(pairs: dict, order: list, season: str) -> dict:
    """{m: {o: his regular-season record against o this season, or None}}:
    League > History > Head to head's line for the season (league.h2h),
    its regular-season part (the text before the first " · ")."""
    return {m: {o: next((ln["t"].split(DOT)[0] for ln in (pairs.get(f"{m}|{o}") or {}).get("lines") or []
                         if ln["season"] == season), None)
                for o in order if o != m} for m in order}


def stakes_from(blob: dict, path, order: list, week: int) -> dict:
    """{m: {w: {"lev", "win"}}} for every regular-season week from `week`
    the stakes run covers: its rs_leverage_causal (None stays None) and,
    from the same row, n_win / (n_win + n_loss + n_tie). Each row through
    drop_inputs._row (the reader advice uses; a malformed row raises)."""
    from .. import drop_inputs as di
    out = {}
    for m in order:
        rs = (blob["teams"].get(m) or {}).get("regular_season") or {}
        out[m] = {}
        for w in sorted(int(k) for k in rs):
            if w < week:
                continue
            r = di._row(path, blob, m, "regular_season", w)
            n = int(r["n_win"]) + int(r["n_loss"]) + int(r["n_tie"])
            out[m][w] = {"lev": r["rs_leverage_causal"], "win": (int(r["n_win"]) / n) if n else None}
    return out


def tstats_from(ts: dict, order: list) -> tuple:
    """({m: {stat key: Team > Stats' row}} for this season, None) from
    v2.tstats (team_stats_parts' rows, as Team > Stats prints them); (None,
    why) when Team > Stats failed or wasn't built."""
    if ts.get("error") or not ts.get("current"):
        return None, ts.get("error") or "Team > Stats wasn't built on this run"
    teams = (ts.get("parts") or {}).get("teams") or {}
    out = {}
    for m in order:
        part = teams.get(f"{ts['current']}|{m}")
        out[m] = {r["key"]: r for rows in ((part or {}).get("chips") or {}).values() for r in rows}
    return out, None


class _Grid:
    """gm_scout.grid_summary's view of the hub's range source (gm_context.Grid's fields)."""

    def __init__(self, src, wk_dates, today):
        self.src, self.wk_dates, self.today = src, wk_dates, today


def _next_season(season: str) -> str:
    a = int(str(season)[:4]) + 1
    return f"{a}-{(a + 1) % 100:02d}"


# =============================================================================
# compose: the strings
# =============================================================================

def compose(inp: dict) -> dict:
    order = list(inp["managers"])
    return {"order": order, "season": inp["season"], "week": str(inp["week"]),
            "teams": {m: team(inp, m) for m in order}}


def team(inp: dict, m: str) -> dict:
    """One team's model, in FO2's card order (the module docstring)."""
    from . import trade_center
    tr = trades(inp, m)
    return {"m": m, "team": inp["team_of"][m], "pills": pills(inp, m), "races": races(inp, m),
            "trend": trend(inp, m), "money": money(inp, m), "ranks": ranks(inp, m), "chart": chart(inp, m),
            "next": next_move(inp, m), "moves": moves(inp, m), "advice": advice(inp, m),
            "weeks": next_weeks(inp, m), "keepers": keepers(inp, m), "trades": tr,
            "tc": trade_center.compose(inp, m, tr), "others": [o for o in inp["managers"] if o != m]}


def status_parts(inp: dict, m: str) -> dict:
    """The standing, in parts (FO1's status sentence, the one definition;
    FO2 draws each as a pill and the title odds as the races' big number):
    {"rank": "2nd", "gb": "a game behind B" | "", "series": "B leads your
    season series 2-1" | "", "other": the team above (for the leader, the
    team below), or None}. Games back by the record parser and
    format_games_count; the series is League > History > Head to head's."""
    rows = inp["standings"]
    ms = [r["m"] for r in rows]
    if m not in ms:
        raise FrontOfficeError(f"League > Standings has no row for {m}")
    i = ms.index(m)
    me = rows[i]
    out = {"rank": ORD.get(int(me["rank"]), f"{me['rank']}th"), "gb": "", "series": "", "other": None}
    if len(rows) < 2:
        return out
    other = rows[i - 1] if i > 0 else rows[1]
    on = out["other"] = other["m"]
    a, b = (other, me) if i > 0 else (me, other)
    gb = _rec(a["record"]).standing - _rec(b["record"]).standing
    if not (_rec(me["record"]).games or _rec(other["record"]).games):
        pass                                     # nobody has played: the rank alone
    elif gb == 0:
        out["gb"] = f"level with {on} on record"
    elif i > 0:
        out["gb"] = f"{_games(gb)} behind {on}"
    else:
        out["gb"] = f"{_games(gb)} ahead of {on}"
    if inp.get("series") is not None:
        s = inp["series"][m].get(on)
        if not s:
            out["series"] = f"You haven’t played {on} yet"
        else:
            r = _rec(s)
            t = f"-{r.ties}" if r.ties else ""
            if r.wins > r.losses:
                out["series"] = f"You lead your season series with {on} {r.wins}-{r.losses}{t}"
            elif r.wins < r.losses:
                out["series"] = f"{on} leads your season series {r.losses}-{r.wins}{t}"
            else:
                out["series"] = f"Your season series with {on} is level at {s}"
    return out


def _cap(s: str) -> str:
    return s[:1].upper() + s[1:]


def pills(inp: dict, m: str) -> list:
    """The races card's pills: the rank, games back (or ahead), the season
    series, each status_parts' string (a pill starts with a capital)."""
    sp = status_parts(inp, m)
    return ([{"k": "rank", "t": sp["rank"]}] + ([{"k": "gb", "t": _cap(sp["gb"])}] if sp["gb"] else [])
            + ([{"k": "series", "t": _cap(sp["series"])}] if sp["series"] else []))


def chart(inp: dict, m: str) -> dict:
    """Where the title is decided: one bar per remaining regular-season week
    with a leverage (title-odds points per win), its win chance and opponent."""
    if inp.get("stakes") is None:
        return {"weeks": [], "finding": "", "empty": "No title-odds run has priced the weeks yet."}
    rows = inp["stakes"].get(m) or {}
    opp = inp["opponents"].get(m) or {}
    weeks = []
    for w in sorted(rows):
        lev = rows[w]["lev"]
        if lev is None:                      # never won or never lost in the band: no number, not 0
            continue
        weeks.append({"w": w, "pts": 100.0 * float(lev), "win": rows[w]["win"], "opp": opp.get(w)})
    if not weeks:
        return {"weeks": [], "finding": "", "empty": "No regular-season week is left to price."}
    top = max(x["pts"] for x in weeks)
    k = max(1, math.ceil(len(weeks) * BIG_SHARE))
    cut = sorted((x["pts"] for x in weeks), reverse=True)[k - 1]
    low = min(x["pts"] for x in weeks)               # a flat league colours nothing: only weeks above the lowest
    out = []
    for x in weeks:
        h = 0.0 if top <= 0 else max(0.0, x["pts"]) / top
        val = num1(x["pts"])                                     # DEC1: one decimal
        out.append({"w": f"Wk {x['w']}", "opp": x["opp"] or DASH, "win": _pct0(x["win"]),
                    "val": val, "h": f"{100 * h:.1f}%",
                    "big": top > 0 and x["pts"] >= cut and x["pts"] > low, "now": x["w"] == int(inp["week"]),
                    "aria": f"Week {x['w']} vs {x['opp'] or DASH}: a win is worth {val} title-odds points; "
                            f"win chance {_pct0(x['win'])}"})
    return {"weeks": out, "finding": finding(weeks), "empty": ""}


def _pct0(x) -> str:
    return DASH if x is None else chance1(100 * float(x))


def _times_over(a: float, b: float) -> float:
    """How many times b's title-odds points a is worth: inf when a is worth something and b nothing (or
    less), 0 when a is worth nothing."""
    return 0.0 if a <= 0 else math.inf if b <= 0 else a / b


def _worth(head: str, ratio: float) -> str:
    """"... twice any other week.", or "... the most." (under twice, and when no other week is worth
    anything: E11, infinitely many times has no number)."""
    return f"{head} {_times(ratio)} any other week." if TWICE <= ratio < math.inf else f"{head} the most."


def finding(weeks: list) -> str:
    """The chart's title, from the data: [{"w", "pts", "opp"}]."""
    if len(weeks) == 1:
        x = weeks[0]
        return f"Week {x['w']} against {x['opp']} is your last regular-season week with a title stake."
    if max(abs(x["pts"]) for x in weeks) < FLAT_PTS:
        return "No week left moves your title odds by much."
    by_opp: dict = {}
    for x in weeks:
        by_opp.setdefault(x["opp"], []).append(x)
    lead = max(by_opp, key=lambda o: (sum(x["pts"] for x in by_opp[o]) / len(by_opp[o]), str(o)))
    grp = by_opp[lead]
    rest = [x for x in weeks if x["opp"] != lead]
    if rest:
        lo, hi = min(x["pts"] for x in grp), max(x["pts"] for x in rest)
        ratio = _times_over(lo, hi)
        if ratio >= STANDS_OUT and len(grp) > 1:
            n = NUM_WORD.get(len(grp), str(len(grp)))
            return _worth(f"Your {n} weeks against {lead} are worth", ratio)
        if ratio >= STANDS_OUT:
            return _worth(f"Week {grp[0]['w']} against {lead} is worth", ratio)
    s = sorted(weeks, key=lambda x: -x["pts"])
    r = _times_over(s[0]["pts"], s[1]["pts"])
    if r >= STANDS_OUT:
        return _worth(f"Week {s[0]['w']} against {s[0]['opp']} is worth", r)
    # E10: "about the same" only when the lowest bar is too (the same 1.25 bar)
    return ("No week stands out: each is worth about the same." if _times_over(s[0]["pts"], s[-1]["pts"]) < STANDS_OUT
            else "No one week stands out.")


def _times(r: float) -> str:
    n = int(math.floor(r))
    return "twice" if n == 2 else f"{NUM_WORD.get(n, str(n))} times"


RACE_TILE = {"title": "League Champion", "playoff": "Playoffs", "cup": "Cup"}   # R2a: the labels (the mock's
# tiles; the big number keeps its full name: "title" alone is never printed, LEAGUE_RULES)


def _move(d) -> tuple:
    """R2a: a change in odds points as text.pct_move1 prints it (DEC1: "▼ 6.0", "▲ 0.4");
    (DASH, "none") with no earlier run, ("", "flat") when it rounds to nothing."""
    if d is None:
        return DASH, "none"
    t, dr = pct_move1(d)
    return t, dr


def races(inp: dict, m: str) -> list:
    from .view import spark
    o = inp["odds"][m]
    out = []
    seed = (inp.get("seeds") or {}).get(m)
    for key, label in (("title", "League Champion"), ("playoff", "Playoff Champion"), ("cup", "Cup Champion")):
        d, dr = _move((o.get("change") or {}).get(key))
        vals = [float(h[key]) for h in o.get("by_week") or [] if h.get(key) is not None]
        sp = spark(vals, max(vals) or 1.0) if len(vals) > 1 else None
        out.append({"key": key, "label": label, "tile": RACE_TILE[key],
                    "value": DASH if o.get(key) is None else chance1(o[key]), "delta": d, "dir": dr,
                    "change": "" if dr in ("none", "flat") else f"{d} this week",       # FO2: the hero's change line
                    "spark": sp, "aria": f"{label} odds by week: " + ", ".join(chance1(v) for v in vals),
                    "sub": (f"{seed} now" if (key == "cup" and seed) else "")})
    return out


def money(inp: dict, m: str) -> dict:
    """R2a: the Money tile: League > Money's expected net (both pots, this season) as printed there, or a dash
    when the Money view couldn't update (it says why on its own page)."""
    v = (inp.get("money") or {}).get(m)
    return {"value": v or DASH, "sub": "both pots" if v else ""}


def trend(inp: dict, m: str) -> Optional[dict]:
    """FO2: the League Champion trend under the big number: the races' own
    six weekly rows (gm_scout._odds' by_week), drawn by view.spark on the
    rows' own range (their lowest to highest, TREND_PAD points either side),
    with the first and last row's week. None with fewer than two rows."""
    from .view import spark
    rows = [h for h in inp["odds"][m].get("by_week") or [] if h.get("title") is not None]
    if len(rows) < 2:
        return None
    vals = [float(h["title"]) for h in rows]
    lo, hi = min(vals) - TREND_PAD, max(vals) + TREND_PAD
    return {"spark": spark([v - lo for v in vals], hi - lo), "from": f"Wk {rows[0]['week']}",
            "to": f"Wk {rows[-1]['week']}",
            "aria": "League Champion odds by week: " + ", ".join(chance1(v) for v in vals)}


def next_move(inp: dict, m: str) -> dict:
    """FO2: the Next move card, every string Market > Advice's own: Balanced's
    first move as its move card heads it (advice_page's move "head": the
    add, the drop, and "joins <Monday>" when it joins a later Monday), its
    value and label as its row prints them, and the team's header strings
    (adds left, the window). No move: Balanced's own line (standing pat,
    no adds, the window closed, not priced), or Advice's error."""
    adv = inp.get("advice") or {}
    href = f"#/market/advice/{quote(m, safe='')}"
    out = {"move": "", "value": "", "label": "", "meta": "", "stop": "", "href": href}
    if adv.get("error") or adv.get("empty"):
        return dict(out, stop=adv.get("error") or adv.get("empty"))
    tv = (adv.get("teams") or {}).get(m)
    if not tv:
        return dict(out, stop="Advice isn’t in this build.")
    out["meta"] = DOT.join(x for x in (tv["head"]["adds"], tv["head"]["window"]) if x)
    out["href"] = f"{href}/balanced"
    bal = (tv.get("panes") or {}).get("balanced") or {}
    if not bal.get("rows"):
        return dict(out, stop=bal.get("stop") or "No move to suggest this run.")
    r = bal["rows"][0]
    mv = (tv.get("moves") or {}).get(r["id"])
    if not mv or not mv.get("head"):
        raise FrontOfficeError(f"Market > Advice: {m}'s Balanced move {r['id']} has no move card")
    return dict(out, move=mv["head"] if _row_moves(r) else _no_add(r), value=r["value"], label=r["label"])


def moves(inp: dict, m: str) -> dict:
    adv = inp.get("advice") or {}
    tv = (adv.get("teams") or {}).get(m)
    chips = []
    if tv:
        chips.append(tv["head"]["adds"])
        for p in (tv.get("panes") or {}).values():
            if p.get("adds") and p["adds"] not in chips:
                chips.append(p["adds"])
        chips.append(tv["head"]["window"])
    else:
        chips.append(f"{inp['rosters'][m]['adds']} adds used")
    pend = [j["text"] for j in inp["rosters"][m].get("pending") or []]
    return {"chips": chips, "pending": pend, "none": "" if pend else "No pending claims"}


def _empty_n(w: dict) -> int:
    """The week's empty seats in all (the seats' own counts, summed)."""
    return sum(int(v) for v in w["empty_seats"].values())


def next_weeks(inp: dict, m: str) -> list:
    """Each week's starts, light days, overflow and empty seats, each toned
    against that week's league average (S7: hub_v2/tones, the one rule) from
    the same numbers for all four teams (gm_scout.grid_summary's, as shown)."""
    from . import tones
    c = inp["tones"] if "tones" in inp else tones.config()
    out = []
    opp = inp["opponents"].get(m) or {}
    order = list(inp["managers"])
    by = {o: {int(x["week"]): x for x in inp["grid"][o]} for o in order}
    for w in inp["grid"][m]:
        wk = int(w["week"])
        rest = inp["week_first"].get(wk) is not None and inp["week_first"][wk] < inp["today"]
        # the seats he leaves empty most (gm_scout sorts them, most first): the top EMPTY_TOP
        seats = list(w["empty_seats"].items())
        rest_n = sum(int(v) for _k, v in seats[EMPTY_TOP:])      # B20: what the three leave out, so they add up
        es = DOT.join([f"{k}×{v}" for k, v in seats[:EMPTY_TOP]] + ([f"+{rest_n} more"] if rest_n else [])) or "none"
        n_e = _empty_n(w)
        shown = {"starts": _rng(w["starts"]), "light": str(w["light_days"]), "over": str(w["over_days"]),
                 "empty": str(n_e)}
        vals = {"starts": lambda x: tuple(x["starts"]), "light": lambda x: x["light_days"],
                "over": lambda x: x["over_days"], "empty": _empty_n}
        tn = {k: tones.tone_week(k, {o: (f(by[o][wk]) if wk in by[o] else None) for o in order}, order, c,
                                 {m: shown[k]})[m] for k, f in vals.items()}
        out.append({"label": f"Wk {wk}" + (f"{DOT}rest" if rest else ""), "opp": opp.get(wk) or DASH,
                    "starts": shown["starts"], "light": shown["light"], "over": shown["over"],
                    "empty": es, "empty_n": shown["empty"], "tones": tn,
                    "long": len(shown["starts"]) > TILE_LONG})
    return out


def _row_moves(row: dict) -> list:
    """An Advice row's moves: a plan's own ("moves"; AP1, [] for a held start with no add), or the
    row itself, one move."""
    return list(row["moves"]) if "moves" in row else [row]


def _sig(row: dict) -> tuple:
    return tuple((x["add"]["name"], tuple((y.get("sign"), y.get("name")) for y in x.get("lines") or []))
                 for x in _row_moves(row))


def _no_add(row: dict) -> str:
    """A plan of no add, in its own first line ("Kay Knox stays in IL this week")."""
    return (row.get("il") or ["No add"])[0]


def advice(inp: dict, m: str) -> dict:
    """Balanced's first row and each goal whose first move differs from it,
    as Market > Advice prints them; each links to that goal's chip."""
    adv = inp.get("advice") or {}
    href = f"#/market/advice/{quote(m, safe='')}"
    if adv.get("error") or adv.get("empty"):
        return {"rows": [], "note": adv.get("error") or adv.get("empty"), "href": href}
    tv = (adv.get("teams") or {}).get(m)
    if not tv:
        return {"rows": [], "note": "Advice isn’t in this build.", "href": href}
    chips = {c["key"]: c["chip"] for c in tv.get("chips") or []}
    panes = tv.get("panes") or {}
    bal = panes.get("balanced") or {}
    bsig = _sig(bal["rows"][0]) if bal.get("rows") else None
    rows = []
    for key in [c["key"] for c in tv.get("chips") or []]:
        p = panes.get(key) or {}
        if not p.get("rows"):
            if key == "balanced" and p.get("stop"):
                rows.append({"goal": chips.get(key, key), "add": None, "lines": [], "value": "", "label": "",
                             "stop": p["stop"], "href": f"{href}/{quote(key, safe='')}"})
            continue
        r = p["rows"][0]
        if key != "balanced" and _sig(r) == bsig:
            continue
        mvs = _row_moves(r)
        if not mvs:                                    # AP1: a held start alone
            rows.append({"goal": chips.get(key, key), "add": None, "lines": [], "value": r["value"],
                         "label": r["label"], "stop": _no_add(r), "href": f"{href}/{quote(key, safe='')}"})
            continue
        lines = []
        for i, x in enumerate(mvs):
            # E20: a player who goes straight to an IL slot says so, as his Advice row does
            lines += (([{"kind": "add", "sign": "+", "name": x["add"]["name"]}] if i else [])
                      + ([{"kind": "il", "sign": "", "name": x["to_il"]}] if x.get("to_il") else [])
                      + list(x.get("lines") or []))
        rows.append({"goal": chips.get(key, key), "add": mvs[0]["add"], "lines": lines,
                     "value": r["value"], "label": r["label"], "stop": "", "href": f"{href}/{quote(key, safe='')}"})
    return {"rows": rows, "note": "" if rows else "No move to suggest this run.", "href": href}


def _ladder_pos(rank: str, n: int) -> Optional[int]:
    """The ladder's filled step (1..n) from Team > Stats' own rank text:
    "1st", "T-2nd", and a neutral stat's "most", "3rd most", "least"
    (team_stats_parts' words). None for no rank; anything else raises."""
    t = (rank or "").strip()
    if not t:
        return None
    t = t[2:] if t.startswith("T-") else t
    if t == "most":
        return 1
    if t == "least":
        return int(n)
    t = t[:-len(" most")] if t.endswith(" most") else t
    hit = re.fullmatch(r"(\d+)(?:st|nd|rd|th)", t)
    if not hit or not 1 <= int(hit.group(1)) <= int(n):
        raise FrontOfficeError(f"Team > Stats' rank {rank!r} has no step on a {n}-team ladder")
    return int(hit.group(1))


def ranks(inp: dict, m: str) -> dict:
    n = len(inp["managers"])
    if inp.get("tstats") is None:
        return {"rows": [], "n": n, "note": f"Team stats couldn’t update: {inp.get('tstats_error')}"}
    have = inp["tstats"].get(m) or {}
    rows = []
    for k in RANK_KEYS:
        r = have.get(k)
        if r is None or not r.get("value"):
            continue
        rows.append({"key": k, "label": r["label"], "value": r["value"], "rank": r.get("rank") or "",
                     "tone": r.get("tone") or "", "pos": _ladder_pos(r.get("rank") or "", n)})
    return {"rows": rows, "n": n, "note": "" if rows else "No team stats yet this season."}


def keepers(inp: dict, m: str) -> dict:
    rule = inp["keeper_rule"]
    base, bonus, winner = int(rule["base"]), int(rule["bonus"]), rule.get("winner")
    if winner:
        n = base + (bonus if m == winner else 0)
        label = f"{n} keep next season"
    else:
        n = base
        label = (f"{base} keep next season{DOT}{base + bonus} if you win the Cup" if bonus
                 else f"{base} keep next season")
    if int(inp["keep_line"][m]) != n:
        raise FrontOfficeError(f"{m}'s keep chances are for {inp['keep_line'][m]} keepers, and next season "
                               f"({rule['season']}) keeps {n}: the keeper watch and keeper_rules disagree")
    rb = inp["rosters"][m]
    ps = rb["players"]
    order = list(rb["orders"]["keep"])
    rows = []
    for pos, i in enumerate(order[:n + KEEP_EXTRA]):
        p = ps[i]
        rows.append({"name": p["name"], "card": p.get("card") or "", "keep": str(p["keep"]),
                     "w": inp["keep_w"][m][i], "out": pos >= n})
    return {"rows": rows, "cut": n, "label": label}


def trades(inp: dict, m: str) -> dict:
    """Per partner (most trades first) and, for FO2's footer row, the same
    counts on one line and the month of the last trade with anyone."""
    t = inp["trades"][m]
    rows = [{"partner": o, "n": str(v["trades"]), "last": _month(v.get("last") or "")}
            for o, v in sorted(t["partners"].items(), key=lambda kv: (-kv[1]["trades"], kv[0]))]
    days = [str(v["last"])[:10] for v in t["partners"].values() if v.get("last")]
    return {"rows": rows, "line": DOT.join(f"{r['partner']} {r['n']}" for r in rows),
            "last": _month(max(days)) if days else "", "note": "" if rows else "No trades in this league yet."}


# =============================================================================
# the page: the pane, the part
# =============================================================================

CSS = """
.v2-fo{display:flex;flex-direction:column;gap:var(--space-12)}
.v2-fo-load{padding:var(--space-16);color:var(--ink-2);font-size:var(--type-body-size)}
.v2-fo .lh-card{display:flex;flex-direction:column;gap:var(--space-10)}
.v2-fo-head{display:flex;justify-content:space-between;align-items:center;gap:var(--space-8)}
.v2-fo-head>.v2-fo-sws{flex:none;flex-wrap:nowrap}
.v2-fo-ti{display:flex;align-items:center;gap:var(--space-2);min-width:0}
.v2-fo-links{display:flex;gap:var(--space-14);flex:none;white-space:nowrap}
.v2-fo .lh-tiles3 .lh-kpi__value{white-space:nowrap}
.v2-fo-lab{font-size:var(--type-meta-size);font-weight:700;color:var(--ink-3)}
.v2-fo-pills{display:flex;flex-wrap:wrap;gap:var(--space-6)}
.v2-fo-pill{background:var(--surface-sunken);border-radius:var(--radius-pill);padding:var(--space-4) var(--space-10);font-size:var(--type-body-size);font-weight:700;color:var(--ink-2);line-height:var(--type-meta-lh)}
.v2-fo-pill--rank{background:var(--dark);color:var(--ink-on-dark)}
.v2-fo-lc{display:grid;grid-template-columns:auto minmax(0,1fr);gap:var(--space-14);align-items:end;padding-bottom:var(--space-14);border-bottom:var(--hairline) solid var(--line-soft)}
.v2-fo-lcn{display:flex;flex-direction:column;align-items:flex-start;min-width:0}
.v2-fo-big{font-family:var(--font-display);font-weight:700;font-size:calc(var(--type-display-hero-size) * 1.4);line-height:.95;letter-spacing:-.02em;color:var(--ink)}
.v2-fo-delta{display:inline-block;margin-top:var(--space-6);font-size:var(--type-body-size);font-weight:800;border-radius:var(--radius-6);padding:var(--space-2) var(--space-8);background:var(--surface-sunken);white-space:nowrap}
.v2-fo-delta.lh-delta--up{background:var(--grade-a-tint)}
.v2-fo-delta.lh-delta--down{background:var(--status-out-tint)}
.v2-fo-trend{display:flex;flex-direction:column;gap:var(--space-2);min-width:0;max-width:calc(var(--tap-min) * 1.75 * 64 / 24)}
.v2-fo-trend svg{display:block;width:100%;height:auto;max-height:calc(var(--tap-min) * 1.75);overflow:visible}
.v2-fo-trend polyline{fill:none;stroke:var(--team,var(--accent));stroke-width:1.6;stroke-linejoin:round;stroke-linecap:round;vector-effect:non-scaling-stroke}
.v2-fo-trend circle{fill:var(--team,var(--accent))}
.v2-fo-tlabs{display:flex;justify-content:space-between;font-size:var(--type-small-size);font-weight:600;color:var(--ink-3)}
.v2-fo-two{display:grid;grid-template-columns:repeat(2,minmax(0,1fr))}
.v2-fo-two>div{display:flex;flex-direction:column;gap:var(--space-2);padding-right:var(--space-12);min-width:0}
.v2-fo-two>div+div{border-left:var(--hairline) solid var(--line-soft);padding:0 0 0 var(--space-14)}
.v2-fo-mid{font-family:var(--font-display);font-weight:700;font-size:var(--type-display-lg-size);line-height:var(--type-display-lg-lh);color:var(--ink)}
.v2-fo-two small{font-size:var(--type-meta-size);font-weight:700}
.v2-fo-two .lh-sub{font-size:var(--type-meta-size)}
.v2-fo-find{margin:0;font-size:var(--type-heading-size);font-weight:700;color:var(--ink);line-height:var(--type-heading-lh)}
.v2-fo-lev{display:grid;grid-auto-flow:column;grid-auto-columns:minmax(0,1fr);gap:var(--space-4);align-items:end;height:calc(var(--tap-min) * 3.2)}
.v2-fo-wk{display:flex;flex-direction:column;align-items:center;justify-content:flex-end;height:100%;gap:var(--space-2);min-width:0}
.v2-fo-wk em{font-style:normal;font-family:var(--font-display);font-weight:700;font-size:var(--type-body-size);color:var(--ink)}
.v2-fo-bar{width:100%;border-radius:var(--radius-6) var(--radius-6) var(--radius-3) var(--radius-3);background:var(--seq-1)}
.v2-fo-bar--big{background:var(--team,var(--ink-2))}
.v2-fo-bar--now{outline:var(--hairline) solid var(--ink);outline-offset:var(--hairline)}
.v2-fo-labs{display:grid;grid-auto-flow:column;grid-auto-columns:minmax(0,1fr);gap:var(--space-4);text-align:center;margin-top:var(--space-4)}
.v2-fo-labs span{display:flex;flex-direction:column;font-size:var(--type-small-size);line-height:1.25;color:var(--ink-3);min-width:0;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
.v2-fo-labs b{color:var(--ink);font-family:var(--font-display);font-size:max(var(--type-small-size),min(var(--type-heading-size),3.9vw))}
.v2-fo-labs i{font-style:normal;font-weight:700;color:var(--ink-2)}
.v2-fo-next{display:flex;flex-direction:row;align-items:center;gap:var(--space-8);min-height:var(--tap-min);border-radius:var(--radius-12);background:var(--surface-subtle);text-decoration:none;color:var(--ink);padding:var(--space-10) var(--space-12)}
.v2-fo-bm{font-family:var(--font-display);font-size:var(--type-display-sm-size);font-weight:700;line-height:1.2;overflow-wrap:anywhere}
.v2-fo-ntag{flex:none;font-size:var(--type-small-size);font-weight:800;letter-spacing:.08em;text-transform:uppercase;color:var(--accent)}
.v2-fo-nt{flex:1;display:flex;flex-direction:column;gap:var(--space-2);min-width:0;font-size:var(--type-row-size);line-height:var(--type-row-lh)}
.v2-fo-nt b{font-weight:800}
.v2-fo-nv{font-weight:700;color:var(--ink-2)}
.v2-fo-nv small{font-size:var(--type-meta-size);font-weight:600;color:var(--ink-3)}
.v2-fo-ns{font-weight:600;color:var(--ink-2)}
.v2-fo-go{flex:none;font-size:var(--type-display-sm-size);color:var(--accent)}
.v2-fo-chips{display:flex;flex-wrap:wrap;gap:var(--space-6)}
.v2-fo-chip{background:var(--surface-sunken);border-radius:var(--radius-pill);padding:var(--space-6) var(--space-10);font-size:var(--type-meta-size);font-weight:700;color:var(--ink-2)}
.v2-fo-chip--t{background:var(--team-tint,var(--surface-sunken));color:var(--team-ink,var(--ink-2))}
.v2-fo-advs{display:flex;flex-direction:column;border-top:var(--hairline) solid var(--line-soft)}
.v2-fo-goal{font-size:var(--type-label-size);font-weight:800;color:var(--ink-2);background:var(--surface-sunken);border-radius:var(--radius-6);padding:var(--space-2) var(--space-6);white-space:nowrap;align-self:start}
.v2-fo-goal--top{background:var(--team-tint,var(--surface-sunken));color:var(--team-ink,var(--ink-2))}
.v2-fo-adv{display:grid;grid-template-columns:auto minmax(0,1fr) auto;gap:var(--space-10);align-items:center;padding:var(--space-8) 0;border-bottom:var(--hairline) solid var(--line-soft);text-decoration:none;color:var(--ink)}
.v2-fo-adv:last-child{border-bottom:0}
.v2-fo-mv{display:flex;flex-direction:column;font-size:var(--type-meta-size);font-weight:700;min-width:0}
.v2-fo-up{color:var(--up)}.v2-fo-down{color:var(--down)}.v2-fo-il{color:var(--status-il)}
.v2-fo-val{font-family:var(--font-display);font-weight:700;font-size:var(--type-body-size);text-align:right;white-space:nowrap}
.v2-fo-val small{display:block;font-family:var(--font-sans);font-weight:600;font-size:var(--type-label-size);color:var(--ink-3)}
.v2-fo-ask{display:none;justify-content:space-between;align-items:center;gap:var(--space-8);min-height:var(--tap-min);padding:0 var(--space-14);border-radius:var(--radius-12);background:var(--surface-subtle);border:var(--hairline) solid var(--line-soft);text-decoration:none;color:var(--ink);font-size:var(--type-row-size);font-weight:700}
.v2-fo-ask span{color:var(--accent);font-size:var(--type-display-sm-size)}
.v2-fo-tiles{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:var(--space-8)}
.v2-fo-tile{display:flex;flex-direction:column;align-items:flex-start;gap:var(--space-2);background:var(--surface-subtle);border:var(--hairline) solid var(--line-soft);border-radius:var(--radius-12);padding:var(--space-10) var(--space-8);min-width:0}
.v2-fo-tl{font-size:var(--type-meta-size);font-weight:800;color:var(--ink-2);white-space:nowrap}
.v2-fo-tile>.lh-sub{white-space:nowrap;overflow:hidden;text-overflow:ellipsis;max-width:100%}
.v2-fo-tn{font-family:var(--font-display);font-weight:700;font-size:max(var(--type-heading-size),min(var(--type-display-lg-size),7.7vw));line-height:1;margin-top:var(--space-4);white-space:nowrap;color:var(--ink)}
.v2-fo-tn--sm{font-size:var(--type-display-row-size)}
.v2-fo-tn.v2-tone{border-radius:var(--radius-6);padding:var(--space-2) var(--space-4)}
.v2-fo-tu{font-size:var(--type-small-size);font-weight:700;color:var(--ink-3)}
.v2-fo-tile ul{list-style:none;margin:var(--space-6) 0 0;padding:0;display:flex;flex-direction:column;align-items:flex-start;gap:var(--space-2);font-size:var(--type-small-size);font-weight:600;color:var(--ink-2);max-width:100%}
.v2-fo-tile li.v2-tone{border-radius:var(--radius-6);padding:0 var(--space-4)}
.v2-fo-tile li.v2-fo-seats{white-space:normal;color:var(--ink-3)}
.v2-fo-plusn{display:inline-block;margin-left:var(--space-2);font-family:var(--font-display);font-weight:700;font-size:var(--type-label-size);padding:0 var(--space-4);border-radius:var(--radius-3);background:var(--status-q-tint);color:var(--status-q)}
.v2-fo-ranks{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:var(--space-14) var(--space-16)}
.v2-fo-rk{display:flex;flex-direction:column;gap:var(--space-2);min-width:0}
.v2-fo-rkrow{display:flex;justify-content:space-between;align-items:baseline;gap:var(--space-6)}
.v2-fo-rkrow b{font-family:var(--font-display);font-weight:700;font-size:var(--type-display-sm-size);line-height:1.1;white-space:nowrap}
.v2-fo-rkrow .v2-ts-rk{margin-left:0}
.v2-fo-ladder{display:grid;grid-auto-flow:column;grid-auto-columns:minmax(0,1fr);gap:var(--space-2);margin-top:var(--space-4)}
.v2-fo-ladder i{height:var(--space-6);border-radius:var(--radius-3);background:var(--seq-1)}
.v2-fo-ladder i.v2-fo-me{background:var(--team,var(--ink-2))}
.v2-fo-keep{display:grid;grid-template-columns:minmax(0,9em) minmax(0,1fr) 3.2em;gap:var(--space-8);align-items:center;font-size:var(--type-meta-size)}
.v2-fo-keep--out .lh-bar-h>span{background:var(--seq-2)}
.v2-fo-keep .lh-num{text-align:right;font-weight:700}
.v2-fo-keeps{display:flex;flex-direction:column;gap:var(--space-6)}
.v2-fo-cut{border-top:var(--hairline) dashed var(--seq-2);margin:var(--space-10) 0 var(--space-6);position:relative}
.v2-fo-cut span{position:absolute;right:0;top:calc(var(--space-8) * -1);background:var(--surface);padding:0 var(--space-6);font-size:var(--type-label-size);font-weight:700;color:var(--ink-3)}
.v2-fo-foot{display:flex;flex-direction:column;gap:var(--space-8)}
.v2-fo-frow{display:flex;justify-content:space-between;align-items:center;gap:var(--space-10);padding:var(--space-4) var(--space-14);min-height:var(--tap-min);border-radius:var(--radius-12);background:var(--surface);border:var(--hairline) solid var(--line);font-size:var(--type-body-size);color:var(--ink-2)}
.v2-fo-frow b{color:var(--ink)}
.v2-fo-ft{min-width:0}
.v2-fo-frow>.lh-link{flex:none}
.v2-fo-sws{display:flex;flex-wrap:wrap;gap:var(--space-6);align-items:center;justify-content:flex-end}
.v2-fo-sw{display:inline-flex;align-items:center;min-height:var(--tap-min);padding:0 var(--space-12);border:var(--hairline) solid var(--line);border-radius:var(--radius-pill);font-size:var(--type-meta-size);font-weight:700;color:var(--ink-2);text-decoration:none;background:var(--surface-sunken)}
"""


# the first load's share (page.render's style). R2a: the team page's six tabs
# (Front office first) are a scrolling row of pills with a right-edge fade
# (rule A.12: a segmented bar holds five at most), and the team header's other
# teams (monograms, each opening that team on the same tab)
PAGE_CSS = ('.lh-seg[data-seg="team"]{display:flex;overflow-x:auto;scrollbar-width:none;gap:var(--space-6);'
            'background:transparent;padding:0;border-radius:0;'
            '-webkit-mask-image:linear-gradient(90deg,var(--ink) 85%,transparent);mask-image:linear-gradient(90deg,var(--ink) 85%,transparent)}'
            '.lh-seg[data-seg="team"]::-webkit-scrollbar{display:none}'
            '.lh-seg[data-seg="team"] button{flex:none;padding:0 var(--space-12);border-radius:var(--radius-pill);'
            'background:var(--surface-sunken)}'
            '.lh-seg[data-seg="team"] button[aria-selected="true"]{background:var(--dark);color:var(--ink-on-dark);box-shadow:none}'
            '.lh-seg[data-seg="team"] button:last-child{margin-right:var(--space-24)}'
            '.v2-others{display:flex;align-items:center;justify-content:space-between;gap:var(--space-8);'
            'margin-top:var(--space-8);padding-top:var(--space-8);border-top:var(--hairline) solid var(--line-soft)}'
            '.v2-others>span:last-child{display:flex;gap:var(--space-6)}'
            '.v2-oteam{display:inline-flex;align-items:center;justify-content:center;min-width:var(--tap-min);'
            'min-height:var(--tap-min);text-decoration:none}'
            '.v2-mt-pick{display:grid;grid-template-columns:auto minmax(0,1fr) auto;gap:var(--space-10);align-items:center;'
            'width:100%;min-height:var(--row-min);padding:var(--space-8) 0;border:0;border-top:var(--hairline) solid '
            'var(--line-soft);background:transparent;text-align:left;cursor:pointer;color:var(--ink)}'
            '.v2-mt-pick:first-of-type{border-top:0}'
            '.v2-sechead-l{justify-content:flex-start;gap:var(--space-2)}')


def _link(href: str, label: str) -> str:
    return f'<a class="lh-link v2-tap" href="{clean(href)}">{clean(label)} &rsaquo;</a>'


def _head(title: str, meta: str = "", info: str = "") -> str:
    """R2a (rule A.3): the eyebrow, the ⓘ right after it, at most one meta on the right."""
    return (f'<div class="v2-fo-head"><span class="v2-fo-ti"><h2 class="lh-eyebrow">{clean(title)}</h2>{info}</span>'
            + (f'<span class="lh-meta">{clean(meta)}</span>' if meta else "") + "</div>")


def _foot(*links, note: str = "") -> str:
    """R2a (rule A.5): a card's way out, in its footer, bottom right (two links at most)."""
    return (f'<div class="lh-divider v2-mfoot"><span class="v2-note">{clean(note)}</span>'
            f'<span class="v2-fo-links">{"".join(links)}</span></div>')


def _info(pid: str, title: str, body: str) -> str:
    from .page import INFO
    return (f'<span class="lh-info"><button type="button" aria-expanded="false" aria-controls="{pid}" '
            f'aria-label="What {clean(title)} means">{INFO}</button><span class="lh-info__pop" id="{pid}" '
            f'role="note" hidden><b>{clean(title)}</b>{clean(body)}</span></span>')


def _tip(slot: str, n: int, key: str) -> str:
    from .infotips import tip
    t, b = tip(key)
    return _info(f"fotip-{slot}-{n}", t, b)


def _pl(p: dict) -> str:
    from .page import _pl as pl
    return pl(p["name"], p.get("card") or "", "v2-pl v2-tap")


def _tchip(t, text: str) -> str:
    """A week number's chip, toned (hub_v2/tones): its colour, its arrow and
    the aria-label that says it in words."""
    from . import tones
    aria = f' aria-label="{clean(t["aria"])}"' if t else ""
    return f'<span class="v2-fo-chip{tones.cls(t)}"{aria}>{clean(text)}{tones.arrow_html(t)}</span>'


def viewer_css(m: str) -> str:
    """FO2: the GM link shows only when the "I'm..." viewer is this team's
    manager (HF1's way: #hub[data-viewer], the picker's attribute), scoped
    to this team's link so a part opened earlier can't show it on another."""
    if not re.fullmatch(r"[A-Za-z0-9 _.\-]+", m or ""):
        raise FrontOfficeError(f"{m!r}: not a manager name the viewer rule can quote")
    return f'#hub[data-viewer="{m}"] .v2-fo-ask[data-m="{m}"]{{display:flex}}'


def _trend_svg(tr: dict) -> str:
    sp = tr["spark"]
    return (f'<svg viewBox="0 0 {sp["w"]} {sp["h"]}" role="img" aria-label="{clean(tr["aria"])}">'
            f'<polyline points="{sp["points"]}"/><circle cx="{sp["cx"]}" cy="{sp["cy"]}" r="1.6"/></svg>')


def _stand(model: dict, slot: str, cls: str) -> str:
    """Where you stand (FO2's races, restyled): the chips, the title odds big with the trend, three tiles."""
    rs = {r["key"]: r for r in model["races"]}
    o = [f'<section class="lh-card {clean(cls)}" data-fo-card="stand">' + _head("Where you stand", info=_tip(slot, 1, "fo_stand"))]
    if model["pills"]:
        o.append('<div class="v2-fo-pills">' + "".join(
            f'<span class="v2-fo-pill{" v2-fo-pill--rank" if p["k"] == "rank" else ""}">{clean(p["t"])}</span>'
            for p in model["pills"]) + "</div>")
    lc = rs["title"]
    tr = model.get("trend")
    o.append(f'<div class="v2-fo-lc"><div class="v2-fo-lcn"><span class="lh-label">{clean(lc["tile"])}</span>'
             f'<b class="v2-fo-big" aria-label="{clean(lc["label"])} {clean(lc["value"])}">{clean(lc["value"])}</b>'
             + (f'<span class="v2-fo-delta lh-delta--{clean(lc["dir"])}">{clean(lc["change"])}</span>'
                if lc["change"] else "") + "</div>"
             + (f'<div class="v2-fo-trend">{_trend_svg(tr)}<span class="v2-fo-tlabs" aria-hidden="true">'
                f'<span>{clean(tr["from"])}</span><span>{clean(tr["to"])}</span></span></div>' if tr else "<div></div>")
             + '</div><span class="lh-tiles3">')
    for k in ("playoff", "cup"):
        r = rs[k]
        sub = DOT.join(x for x in ((f'<span class="lh-delta lh-delta--{clean(r["dir"])}">{clean(r["delta"])}</span>'
                                     if r["change"] else ""), clean(r["sub"])) if x)
        o.append(f'<span class="lh-kpi lh-kpi--nested" data-fo-tile="{k}"><span class="lh-label">{clean(r["tile"])}</span>'
                 f'<span class="lh-kpi__value">{clean(r["value"])}</span>'
                 + (f'<span class="lh-sub">{sub}</span>' if sub else "") + "</span>")
    mn = model.get("money") or {"value": DASH, "sub": ""}
    o.append('<span class="lh-kpi lh-kpi--nested" data-fo-tile="money"><span class="lh-label">Money</span>'
             f'<span class="lh-kpi__value">{clean(mn["value"])}</span>'
             + (f'<span class="lh-sub">{clean(mn["sub"])}</span>' if mn["sub"] else "") + "</span></span>")
    o.append(_foot(_link("#/league/standings", "League")) + "</section>")
    return "".join(o)


def _moves(model: dict, slot: str, gm_url: str = None) -> str:
    """Suggested moves: FO2's Next move and Moves & Advice in one card (Advice's own strings)."""
    nx, mv, ad, m = model["next"], model["moves"], model["advice"], model["m"]
    o = ['<section class="lh-card" data-fo-card="moves">'
         + _head("Suggested moves", "the engine’s advice", _tip(slot, 2, "fo_moves"))
         + '<div class="v2-fo-chips">'
         + "".join(f'<span class="v2-fo-chip{" v2-fo-chip--t" if i == 0 else ""}">{clean(c)}</span>'
                   for i, c in enumerate(mv["chips"]))
         + (f'<span class="v2-fo-chip">{clean(mv["none"])}</span>' if mv["none"] else "") + "</div>"
         + "".join(f'<p class="lh-sub">{clean(x)}</p>' for x in mv["pending"])]
    # Balanced's move, big (FO2's Next move)
    if nx["move"]:
        body = (f'<b class="v2-fo-bm">{clean(nx["move"])}</b><span class="v2-fo-nv">{clean(nx["value"])} '
                f'<small>{clean(nx["label"])}</small></span>')
    else:
        body = f'<span class="v2-fo-ns">{clean(nx["stop"])}</span>'
    o.append(f'<a class="v2-fo-next v2-tap" data-fo-part="next" href="{clean(nx["href"])}">'
             '<span class="v2-fo-nt"><span class="lh-label">Best move &middot; Balanced</span>' + body
             + (f'<span class="lh-sub">{clean(nx["meta"])}</span>' if nx["meta"] else "")
             + '</span><span class="v2-fo-go" aria-hidden="true">&rsaquo;</span></a>')
    rows = [r for r in ad["rows"] if r["goal"] != "Balanced"]
    if rows:
        o.append('<div class="v2-fo-advs">')
        for r in rows:
            goal = f'<span class="v2-fo-goal">{clean(r["goal"])}</span>'
            if r["stop"]:
                o.append(f'<a class="v2-fo-adv v2-tap" href="{clean(r["href"])}">{goal}'
                         f'<span class="v2-fo-mv lh-sub">{clean(r["stop"])}</span><span></span></a>')
                continue
            lines = "".join(f'<span class="v2-fo-{"il" if x.get("kind") == "il" else "down"}">{clean(x["sign"])} '
                            f'{clean(x["name"])}</span>' for x in r["lines"])
            o.append(f'<a class="v2-fo-adv v2-tap" href="{clean(r["href"])}">{goal}'
                     f'<span class="v2-fo-mv"><span class="v2-fo-up">+ {clean(r["add"]["name"])}</span>{lines}</span>'
                     f'<span class="v2-fo-val">{clean(r["value"])}<small>{clean(r["label"])}</small></span></a>')
        o.append("</div>")
    if ad["note"] and not nx["stop"]:
        o.append(f'<p class="v2-p">{clean(ad["note"])}</p>')
    if gm_url:          # FO2 (Nick, 12-03): his own team only (viewer_css shows it)
        o.append(f'<a class="v2-fo-ask v2-tap" data-m="{clean(m)}" href="{clean(gm_url)}">'
                 'Price another move with your GM<span aria-hidden="true">&rsaquo;</span></a>')
    o.append(_foot(_link(ad["href"], "Advice")) + "</section>")
    return "".join(o)


def _ranks(model: dict, slot: str, mq: str) -> str:
    rk = model["ranks"]
    n = int(rk.get("n") or 4)
    o = ['<section class="lh-card" data-fo-card="ranks">'
         + _head("How you rank", f"of {n}", _tip(slot, 5, "fo_ranks")) + '<div class="v2-fo-ranks">']
    for r in rk["rows"]:
        tone = f" v2-ts-rk--{clean(r['tone'])}" if r["tone"] else ""
        o.append(f'<div class="v2-fo-rk"><span class="lh-label">{clean(r["label"])}</span>'
                 f'<span class="v2-fo-rkrow"><b>{clean(r["value"])}</b>'
                 + (f'<span class="v2-ts-rk{tone}" aria-label="{clean(r["label"])}: {clean(r["rank"])} of {n}">'
                    f'{clean(r["rank"])}</span>' if r["rank"] else "") + "</span></div>")
    o.append("</div>" + (f'<p class="v2-p">{clean(rk["note"])}</p>' if rk["note"] else "")
             + _foot(_link(f"#/teams/{mq}/stats", "Stats")) + "</section>")
    return "".join(o)


def _chart(model: dict, slot: str, mq: str) -> str:
    ch = model["chart"]
    o = ['<section class="lh-card" data-fo-card="chart">'
         + _head("Where your title odds are decided", info=_tip(slot, 4, "fo_leverage"))]
    if ch["weeks"]:
        o.append(f'<p class="v2-fo-find">{clean(ch["finding"])}</p><div class="v2-fo-lev" role="list">')
        for x in ch["weeks"]:
            cls = "v2-fo-bar" + (" v2-fo-bar--big" if x["big"] else "") + (" v2-fo-bar--now" if x["now"] else "")
            o.append(f'<div class="v2-fo-wk" role="listitem" aria-label="{clean(x["aria"])}"><em>{clean(x["val"])}</em>'
                     f'<span class="{cls}" style="height:{clean(x["h"])}"></span></div>')
        o.append('</div><div class="v2-fo-labs" aria-hidden="true">')
        for x in ch["weeks"]:
            o.append(f'<span><i>{clean(x["w"])}</i><b>{clean(x["win"])}</b>{clean(x["opp"])}</span>')
        o.append("</div>")
    else:
        o.append(f'<p class="v2-p">{clean(ch["empty"])}</p>')
    o.append(_foot(_link(f"#/market/advice/{mq}", "Advice")) + "</section>")
    return "".join(o)


def _weeks(model: dict, slot: str, mq: str) -> str:
    from . import tones
    o = ['<section class="lh-card" data-fo-card="weeks">' + _head("Next 3 weeks", "starts", _tip(slot, 6, "fo_weeks"))]
    if not model["weeks"]:
        o.append('<p class="v2-p">No weeks left this season.</p>'
                 + _foot(_link(f"#/teams/{mq}/schedule", "Schedule")) + "</section>")
        return "".join(o)
    o.append('<div class="v2-fo-tiles">')                 # S7's legend: in the ⓘ (rule A.6)
    for w in model["weeks"]:
        tn = w.get("tones") or {}

        def li(k, text, extra=""):
            t = tn.get(k)
            aria = f' aria-label="{clean(t["aria"])}"' if t else ""
            cl = tones.cls(t).strip()
            ca = f' class="{cl}"' if cl else ""
            return f'<li{ca}{aria}>{clean(text)}{tones.arrow_html(t)}{extra}</li>'
        st = tn.get("starts")
        o.append(f'<div class="v2-fo-tile"><span class="lh-label">{clean(w["label"])}</span>'
                 f'<span class="lh-sub">vs {clean(w["opp"])}</span>'
                 f'<b class="v2-fo-tn{" v2-fo-tn--sm" if w.get("long") else ""}{tones.cls(st)}"'
                 + (f' aria-label="{clean(st["aria"])}"' if st else "")
                 + f'>{clean(w["starts"])}{tones.arrow_html(st)}</b><span class="v2-fo-tu">starts</span><ul>'
                 + li("light", f'{w["light"]} light')
                 + li("over", f'{w["over"]} overflow', '<span class="v2-fo-plusn" aria-hidden="true">+N</span>')
                 + li("empty", f'{w["empty_n"]} empty')
                 + (f'<li class="v2-fo-seats">{clean(w["empty"])}</li>' if w["empty"] != "none" else "")
                 + "</ul></div>")
    o.append("</div>" + _foot(_link(f"#/teams/{mq}/schedule", "Schedule")) + "</section>")
    return "".join(o)


def _keepers(model: dict, slot: str, mq: str) -> str:
    kp = model["keepers"]
    o = ['<section class="lh-card" data-fo-card="keepers">'
         + _head("Keepers outlook", "next season", _tip(slot, 7, "fo_keepers")) + '<div class="v2-fo-keeps">']
    for i, r in enumerate(kp["rows"]):
        if i == kp["cut"]:
            o.append(f'<div class="v2-fo-cut"><span>{clean(kp["label"])}</span></div>')
        o.append(f'<div class="v2-fo-keep{" v2-fo-keep--out" if r["out"] else ""}"><span class="v2-minw">{_pl(r)}</span>'
                 f'<span class="lh-bar-h" role="img" aria-label="Keep chance {clean(r["keep"])}">'
                 f'<span style="width:{clean(r["w"])}"></span></span><span class="lh-num">{clean(r["keep"])}</span></div>')
    if len(kp["rows"]) <= kp["cut"]:
        o.append(f'<div class="v2-fo-cut"><span>{clean(kp["label"])}</span></div>')
    o.append("</div>" + _foot(_link(f"#/teams/{mq}/keepers", "Keepers")) + "</section>")
    return "".join(o)


def part_html(model: dict, team: dict, gm_url: str = None, teams: list = None) -> str:
    """One team's Front office, in R2a's card order (the module docstring).
    team: the view's team dict (cls, team, manager, slot); teams: every
    team's (the Trade Center's colours and marks). gm_url: the GM chat page
    (vm["gm_url"]): Suggested moves' link (this team's own viewer only) and
    each trade idea's "Price it in your GM" (a viewer on either side);
    None leaves both out."""
    from . import ideas_card, trade_center
    m = model["m"]
    slot = clean(team.get("slot") or m)
    mq = quote(m, safe="")
    cls_of = {t["manager"]: t for t in (teams or [team])}
    css = CSS + trade_center.CSS + ideas_card.CSS
    if gm_url:
        css += viewer_css(m) + ideas_card.viewer_css(list(cls_of))
    return "".join([f"<style>{css}</style>",
                    f'<div class="v2-fo {team.get("cls", "")}" data-section="front">',
                    _stand(model, slot, team.get("cls", "")), _moves(model, slot, gm_url),
                    trade_center.html(model["tc"], cls_of, gm_url, slot, _tip(slot, 3, "fo_trade")),
                    _chart(model, slot, mq), _ranks(model, slot, mq), _weeks(model, slot, mq),
                    _keepers(model, slot, mq), "</div>"])


def parts_html(vm: dict) -> dict:
    """{manager: his part's HTML} from vm["front"] (the view's copy)."""
    fo = vm.get("front") or {}
    teams = {t["manager"]: t for t in vm["teams"]}
    mgrs = names.of(vm["teams"])                    # NB3: the managers' names in their colors
    return {m: names.paint(part_html(model, teams[m], vm.get("gm_url"), list(vm["teams"])), mgrs)
            for m, model in (fo.get("teams") or {}).items() if m in teams}


def templates(vm: dict) -> str:
    """The preview's parts, each a <template> (this machine only)."""
    return "".join(f'<template id="v2-fo-{clean(m)}">{h}</template>' for m, h in parts_html(vm).items())


def pane(tp: dict, mode: str, first: bool = False) -> str:
    """The team page's Front office pane: the part's ref (published:
    data-part) or template id (preview: data-fo), opened on the segment's
    first show; or why there is none on this run. first (R2a): the team
    page opens on it (shown, not hidden)."""
    hid = "" if first else " hidden"
    fo = tp.get("front") or {}
    if fo.get("error") or not fo.get("on"):
        msg = (f"The front office couldn’t update on this run: {fo['error']}" if fo.get("error")
               else "The front office isn’t in this build.")
        return (f'<div class="v2-pane" data-pane-of="front"{hid}><section class="lh-card"><p class="v2-p">{clean(msg)}'
                "</p></section></div>")
    if mode == "publish":
        ref = tp.get("front_ref")
        if ref is None:
            return (f'<div class="v2-pane" data-pane-of="front"{hid}><section class="lh-card"><p class="v2-p">'
                    "The front office’s file wasn’t built with this page.</p></section></div>")
        attr = f"data-part='{clean(json.dumps(ref, separators=(',', ':')))}'"
    else:
        attr = f'data-fo="v2-fo-{clean(tp["m"])}"'
    return (f'<div class="v2-pane" data-pane-of="front"{hid}><div class="v2-fo-root" {attr}>'
            '<p class="v2-fo-load">Opening the front office&hellip;</p></div></div>')


# the page's script: the part opens on the segment's first show (published:
# HUB.part; the preview: its template), and #/teams/<m>/front opens it;
# R2a: #/teams/<m>/front/trade (Advice's line) scrolls to the Trade Center once it's open
JS = r"""
// FO1: Teams > Front office, one part per team, opened on the
// segment's first show; #/teams/<m>/front routes to it. Nothing computed.
function foGo(r){if(!/\/front\/trade(\?|$)/.test(location.hash)){return;}
  var c=r.querySelector('.v2-fo-tc');if(c&&c.scrollIntoView){c.scrollIntoView();}}
function foShow(scr){
  var r=scr.querySelector('.v2-fo-root');if(!r||r.closest('[hidden]')){return;}
  if(r.getAttribute('data-loaded')){foGo(r);return;}if(r._f){return;}
  var raw=r.getAttribute('data-part'),ref=raw?JSON.parse(raw):r.getAttribute('data-fo');
  r._f=tsOpen(ref).then(function(p){r.innerHTML=p.html;r.setAttribute('data-loaded','1');foGo(r);},
    function(err){r._f=null;if(err&&err.message==='gone'){movedBox();}
      var p=document.createElement('p');p.className='v2-fo-load';
      p.textContent=(err&&err.message==='old browser')?'This browser is too old to open this page.':
        'The front office could not be opened. Go back and try again.';r.textContent='';r.appendChild(p);});
}
window.foRoute=function(scr){foShow(scr);};
document.addEventListener('click',function(e){
  if(!e.target.closest){return;}
  var t=e.target.closest('.lh-seg[data-seg="team"] button[data-pane]');if(!t){return;}
  var scr=t.closest('.v2-screen');if(!scr){return;}
  var m=scr.getAttribute('data-route').replace(/^teams\//,'');
  if(t.getAttribute('data-pane')==='front'){setTimeout(function(){foShow(scr);},0);
    try{history.replaceState(null,'','#/teams/'+encodeURIComponent(m)+'/front');}catch(x){}}
  else if(/\/front(\/|\?|$)/.test(location.hash)){try{history.replaceState(null,'','#/teams/'+encodeURIComponent(m));}catch(x){}}
});
"""
