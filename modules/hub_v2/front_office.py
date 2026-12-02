"""
hub_v2/front_office.py -- Teams > <team> > Front office (FO1, 12-01;
claude/HANDOFF_FO1_FRONT_OFFICE_2026-12-01.md, the mock Nick approved 12-01).
One screen a GM would want before talking to the manager: nine cards, in
decision 1's order, every number gathered from the one place that defines it
(nothing is recounted here; the page prints strings).

    gather(base, payload, ctx) -> inp      the hub build's own inputs (below)
    compose(inp) -> {"order", "teams": {manager: model}}   PURE: strings only
    part_html(model, team) -> str          one team's part (its CSS inside)
    pane(tp, mode) -> str                  the team page's Front office pane
    CSS (in the part), JS (the page's), TAP_CLASSES

WHERE EACH CARD'S NUMBERS COME FROM (one definition each)
  status      League > Standings' rows (v2.league.standings: rank, record);
              games back by data_loader.parse_record_string(...).standing and
              format_games_count (the betting preview's and the standings
              storyline's own parser and formatter); the season series is
              League > History > Head to head's line for this season
              (league.h2h, its regular-season part); title odds from
              gm_scout._odds (title_odds_latest.json) and their change this
              week (gm_scout._odds' "change": the latest run against the last
              run before this fantasy week began, title_odds_history.jsonl).
  title chart output/stakes.json through drop_inputs.read_stakes and _row
              (the reader advice uses): each remaining regular-season week's
              rs_leverage_causal (P(League Champion | wins week w) -
              P(... | loses week w), advice_v2.title_leverage's number) and,
              from the SAME run's rows, the win chance n_win / (n_win + n_loss
              + n_tie). A week whose leverage is null is left out, never drawn
              as 0. Opponents: advice_live.opponents_for (the run's own).
  races       gm_scout._odds: League Champion (title), Playoff Champion
              (playoff) and Cup Champion (cup), each with its change this week
              and its last six weeks (by_week, the rows as written); the Cup
              seed now is Home's power row ("seed N": hub_state.season_points,
              get_cup_seeds).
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
              value, the rank and its tone, team_stats_parts.stat_row).
  keepers     the roster block's keep chances (the keeper watch) in their
              keep order, the bars' widths v2.teams[m].roster.keep_w, and the
              cut at NEXT season's keeper count (data_loader.keeper_rules_for,
              cup_winner; never a literal). The keep chances are "one of your K
              keepers" (keepability_v3.line_for): a K other than the cut RAISES.
  trades      gm_scout._trades (all_trades.json + TRADES.json): per partner
              the trades and the last one's month. No "won by value": no
              per-trade value exists for every trade (Trade of the Year ranks
              only its top trades of a season), so the column is left out.

THE FINDING over the chart is templated from the data (finding()): the
opponent whose weeks lead, "twice" (or "three times") only when the ratio
says so, a single week that leads, or "No week stands out". Its thresholds
are the constants below (presentation, not a league rule).
"""

from __future__ import annotations

import json
import math
from datetime import date, datetime
from typing import Optional
from urllib.parse import quote

from .text import clean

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

TAP_CLASSES = ("v2-fo-sw",)


class FrontOfficeError(RuntimeError):
    """An input the Front office cannot read; the run row says why (soft)."""


# =============================================================================
# small strings
# =============================================================================

def _pct(x) -> str:
    return DASH if x is None else f"{float(x):.1f}%"


def _delta(d) -> tuple:
    """(text, dir) as Home's power rows write a change: "▲ 1.2",
    "▼ 1.2", "– 0.0"; (DASH, "none") with no earlier run."""
    if d is None:
        return DASH, "none"
    d = float(d)
    if d > 0.05:
        return f"▲ {d:.1f}", "up"
    if d < -0.05:
        return f"▼ {abs(d):.1f}", "down"
    return "– 0.0", "flat"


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
    return {"m": m, "team": inp["team_of"][m], "status": status(inp, m), "chart": chart(inp, m),
            "races": races(inp, m), "moves": moves(inp, m), "weeks": next_weeks(inp, m),
            "advice": advice(inp, m), "ranks": ranks(inp, m), "keepers": keepers(inp, m),
            "trades": trades(inp, m), "others": [o for o in inp["managers"] if o != m]}


def status(inp: dict, m: str) -> str:
    rows = inp["standings"]
    ms = [r["m"] for r in rows]
    if m not in ms:
        raise FrontOfficeError(f"League > Standings has no row for {m}")
    i = ms.index(m)
    me = rows[i]
    rank = ORD.get(int(me["rank"]), f"{me['rank']}th")
    out = []
    if len(rows) > 1:
        other = rows[i - 1] if i > 0 else rows[1]
        a, b = (other, me) if i > 0 else (me, other)
        gb = _rec(a["record"]).standing - _rec(b["record"]).standing
        if not (_rec(me["record"]).games or _rec(other["record"]).games):
            out.append(f"{rank}.")
        elif gb == 0:
            out.append(f"{rank}, level with {other['m']} on record.")
        elif i > 0:
            out.append(f"{rank}, {_games(gb)} behind {other['m']}.")
        else:
            out.append(f"{rank}, {_games(gb)} ahead of {other['m']}.")
    o = inp["odds"][m]
    ch = (o.get("change") or {}).get("title")
    tail = ""
    if ch is not None:
        tail = (f", up {abs(ch):.1f} this week" if ch > 0.05 else f", down {abs(ch):.1f} this week"
                if ch < -0.05 else ", unchanged this week")
    if o.get("title") is not None:
        out.append(f"Title odds {_pct(o['title'])}{tail}.")
    if len(rows) > 1 and inp.get("series") is not None:
        on = other["m"]
        s = inp["series"][m].get(on)
        if not s:
            out.append(f"You haven’t played {on} yet.")
        else:
            r = _rec(s)
            t = f"-{r.ties}" if r.ties else ""
            if r.wins > r.losses:
                out.append(f"You lead your season series with {on} {r.wins}-{r.losses}{t}.")
            elif r.wins < r.losses:
                out.append(f"{on} leads your season series {r.losses}-{r.wins}{t}.")
            else:
                out.append(f"Your season series with {on} is level at {s}.")
    return " ".join(out)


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
        val = f"{x['pts']:.1f}" if abs(x["pts"]) < 1 else f"{x['pts']:.0f}"
        out.append({"w": f"Wk {x['w']}", "opp": x["opp"] or DASH, "win": _pct0(x["win"]),
                    "val": val.replace("-", MINUS), "h": f"{100 * h:.1f}%",
                    "big": top > 0 and x["pts"] >= cut and x["pts"] > low, "now": x["w"] == int(inp["week"]),
                    "aria": f"Week {x['w']} vs {x['opp'] or DASH}: a win is worth {val} title-odds points; "
                            f"win chance {_pct0(x['win'])}"})
    return {"weeks": out, "finding": finding(weeks), "empty": ""}


def _pct0(x) -> str:
    return DASH if x is None else f"{100 * float(x):.0f}%"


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
        ratio = (lo / hi) if hi > 0 else math.inf
        if ratio >= STANDS_OUT and len(grp) > 1:
            n = NUM_WORD.get(len(grp), str(len(grp)))
            head = f"Your {n} weeks against {lead} are worth"
            return f"{head} {_times(ratio)} any other week." if ratio >= TWICE else f"{head} the most."
        if ratio >= STANDS_OUT:
            head = f"Week {grp[0]['w']} against {lead} is worth"
            return f"{head} {_times(ratio)} any other week." if ratio >= TWICE else f"{head} the most."
    s = sorted(weeks, key=lambda x: -x["pts"])
    if s[1]["pts"] > 0 and s[0]["pts"] / s[1]["pts"] >= STANDS_OUT:
        r = s[0]["pts"] / s[1]["pts"]
        head = f"Week {s[0]['w']} against {s[0]['opp']} is worth"
        return f"{head} {_times(r)} any other week." if r >= TWICE else f"{head} the most."
    return "No week stands out: each is worth about the same."


def _times(r: float) -> str:
    n = int(math.floor(r))
    return "twice" if n == 2 else f"{NUM_WORD.get(n, str(n))} times"


def races(inp: dict, m: str) -> list:
    from .view import spark
    o = inp["odds"][m]
    out = []
    seed = (inp.get("seeds") or {}).get(m)
    for key, label in (("title", "League Champion"), ("playoff", "Playoff Champion"), ("cup", "Cup Champion")):
        d, dr = _delta((o.get("change") or {}).get(key))
        vals = [float(h[key]) for h in o.get("by_week") or [] if h.get(key) is not None]
        sp = spark(vals, max(vals) or 1.0) if len(vals) > 1 else None
        out.append({"key": key, "label": label, "value": _pct(o.get(key)), "delta": d, "dir": dr,
                    "spark": sp, "aria": f"{label} odds by week: " + ", ".join(f"{v:.1f}%" for v in vals),
                    "sub": (f"{seed} now" if (key == "cup" and seed) else "")})
    return out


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
        es = DOT.join(f"{k}×{v}" for k, v in list(w["empty_seats"].items())[:EMPTY_TOP]) or "none"
        n_e = _empty_n(w)
        shown = {"starts": _rng(w["starts"]), "light": str(w["light_days"]), "over": str(w["over_days"]),
                 "empty": str(n_e)}
        vals = {"starts": lambda x: tuple(x["starts"]), "light": lambda x: x["light_days"],
                "over": lambda x: x["over_days"], "empty": _empty_n}
        tn = {k: tones.tone_week(k, {o: (f(by[o][wk]) if wk in by[o] else None) for o in order}, order, c,
                                 {m: shown[k]})[m] for k, f in vals.items()}
        out.append({"label": f"Wk {wk}" + (f"{DOT}rest" if rest else ""), "opp": opp.get(wk) or DASH,
                    "starts": shown["starts"], "light": shown["light"], "over": shown["over"],
                    "empty": es, "empty_n": shown["empty"], "tones": tn})
    return out


def _sig(row: dict) -> tuple:
    return (row["add"]["name"], tuple((x.get("sign"), x.get("name")) for x in row.get("lines") or []))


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
        rows.append({"goal": chips.get(key, key), "add": r["add"], "lines": list(r.get("lines") or []),
                     "value": r["value"], "label": r["label"], "stop": "", "href": f"{href}/{quote(key, safe='')}"})
    return {"rows": rows, "note": "" if rows else "No move to suggest this run.", "href": href}


def ranks(inp: dict, m: str) -> dict:
    if inp.get("tstats") is None:
        return {"rows": [], "note": f"Team stats couldn’t update: {inp.get('tstats_error')}"}
    have = inp["tstats"].get(m) or {}
    rows = []
    for k in RANK_KEYS:
        r = have.get(k)
        if r is None or not r.get("value"):
            continue
        rows.append({"key": k, "label": r["label"], "value": r["value"], "rank": r.get("rank") or "",
                     "tone": r.get("tone") or ""})
    return {"rows": rows, "note": "" if rows else "No team stats yet this season."}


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
    t = inp["trades"][m]
    rows = [{"partner": o, "n": str(v["trades"]), "last": _month(v.get("last") or "")}
            for o, v in sorted(t["partners"].items(), key=lambda kv: (-kv[1]["trades"], kv[0]))]
    return {"rows": rows, "note": "" if rows else "No trades in this league yet."}


# =============================================================================
# the page: the pane, the part
# =============================================================================

CSS = """
.v2-fo{display:flex;flex-direction:column;gap:var(--space-12)}
.v2-fo-load{padding:var(--space-16);color:var(--ink-2);font-size:var(--type-body-size)}
.v2-fo .lh-card{display:flex;flex-direction:column;gap:var(--space-10)}
.v2-fo-head{display:flex;justify-content:space-between;align-items:center;gap:var(--space-8)}
.v2-fo-head>.v2-fo-sws{flex:none;flex-wrap:nowrap}
.v2-fo-status{margin:0;font-size:var(--type-body-size);font-weight:600;color:var(--ink);line-height:var(--type-body-lh)}
.v2-fo-find{margin:0;font-size:var(--type-body-size);font-weight:700;color:var(--ink)}
.v2-fo-lev{display:grid;grid-auto-flow:column;grid-auto-columns:minmax(0,1fr);gap:var(--space-4);align-items:end;height:calc(var(--tap-min) * 3)}
.v2-fo-wk{display:flex;flex-direction:column;align-items:center;justify-content:flex-end;height:100%;gap:var(--space-2);min-width:0}
.v2-fo-wk em{font-style:normal;font-family:var(--font-display);font-weight:700;font-size:var(--type-meta-size);color:var(--ink)}
.v2-fo-bar{width:100%;border-radius:var(--radius-6) var(--radius-6) var(--radius-3) var(--radius-3);background:var(--seq-1)}
.v2-fo-bar--big{background:var(--team,var(--ink-2))}
.v2-fo-bar--now{outline:var(--hairline) solid var(--ink);outline-offset:var(--hairline)}
.v2-fo-labs{display:grid;grid-auto-flow:column;grid-auto-columns:minmax(0,1fr);gap:var(--space-4);text-align:center}
.v2-fo-labs span{display:flex;flex-direction:column;font-size:var(--type-label-size);line-height:1.25;color:var(--ink-3);min-width:0;overflow:hidden;text-overflow:ellipsis}
.v2-fo-labs b{color:var(--ink);font-size:var(--type-meta-size)}
.v2-fo-labs i{font-style:normal;font-weight:700;color:var(--ink-2)}
.v2-fo-races{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:var(--space-8)}
.v2-fo-race{background:var(--surface-subtle);border:var(--hairline) solid var(--line-soft);border-radius:var(--radius-9);padding:var(--space-10);display:flex;flex-direction:column;gap:var(--space-2);min-width:0}
.v2-fo-race .lh-label{white-space:normal}
.v2-fo-race b{font-family:var(--font-display);font-size:var(--type-display-row-size);font-weight:700;line-height:1.05}
.v2-fo-chips{display:flex;flex-wrap:wrap;gap:var(--space-6)}
.v2-fo-chip{background:var(--surface-sunken);border-radius:var(--radius-pill);padding:var(--space-6) var(--space-10);font-size:var(--type-meta-size);font-weight:700;color:var(--ink-2)}
.v2-fo-chip--t{background:var(--team-tint,var(--surface-sunken));color:var(--team-ink,var(--ink-2))}
.v2-fo-row{display:grid;grid-template-columns:minmax(0,1fr) auto;gap:var(--space-8);align-items:center;padding:var(--space-6) 0;border-bottom:var(--hairline) solid var(--line-soft)}
.v2-fo-row:last-child{border-bottom:0}
.v2-fo-wkrow{display:flex;flex-direction:column;gap:var(--space-4);padding:var(--space-6) 0;border-bottom:var(--hairline) solid var(--line-soft)}
.v2-fo-wkrow:last-child{border-bottom:0}
.v2-fo-wkrow .v2-fo-chips{gap:var(--space-4)}
.v2-fo-goal{font-size:var(--type-label-size);font-weight:800;color:var(--ink-2);background:var(--surface-sunken);border-radius:var(--radius-6);padding:var(--space-2) var(--space-6);white-space:nowrap;align-self:start}
.v2-fo-adv{display:grid;grid-template-columns:auto minmax(0,1fr) auto;gap:var(--space-10);align-items:center;padding:var(--space-8) 0;border-bottom:var(--hairline) solid var(--line-soft);text-decoration:none;color:var(--ink)}
.v2-fo-adv:last-child{border-bottom:0}
.v2-fo-mv{display:flex;flex-direction:column;font-size:var(--type-meta-size);font-weight:700;min-width:0}
.v2-fo-up{color:var(--up)}.v2-fo-down{color:var(--down)}.v2-fo-il{color:var(--status-il)}
.v2-fo-val{font-family:var(--font-display);font-weight:700;font-size:var(--type-body-size);text-align:right;white-space:nowrap}
.v2-fo-val small{display:block;font-family:var(--font-sans);font-weight:600;font-size:var(--type-label-size);color:var(--ink-3)}
.v2-fo-ranks{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:var(--space-8)}
.v2-fo-ranks .lh-kpi{min-width:0}
.v2-fo-ranks .v2-ts-rk{align-self:flex-start;margin-left:0}
.v2-fo-keep{display:grid;grid-template-columns:minmax(0,9em) minmax(0,1fr) 3.2em;gap:var(--space-8);align-items:center;font-size:var(--type-meta-size)}
.v2-fo-keep--out .lh-bar-h>span{background:var(--seq-2)}
.v2-fo-keep .lh-num{text-align:right;font-weight:700}
.v2-fo-keeps{display:flex;flex-direction:column;gap:var(--space-6)}
.v2-fo-cut{border-top:var(--hairline) dashed var(--seq-2);margin:var(--space-10) 0 var(--space-6);position:relative}
.v2-fo-cut span{position:absolute;right:0;top:calc(var(--space-8) * -1);background:var(--surface);padding:0 var(--space-6);font-size:var(--type-label-size);font-weight:700;color:var(--ink-3)}
.v2-fo-sws{display:flex;flex-wrap:wrap;gap:var(--space-6);align-items:center}
.v2-fo-gm{display:flex;justify-content:space-between;align-items:center;gap:var(--space-12);background:var(--dark);border-color:var(--dark);color:var(--ink-on-dark)}
.v2-fo-gm b{font-size:var(--type-body-size)}
.v2-fo-gm p{margin:var(--space-2) 0 0;font-size:var(--type-meta-size);color:var(--ink-on-dark-2)}
.v2-fo-gmgo{display:inline-flex;align-items:center;min-height:var(--tap-min);padding:0 var(--space-16);border-radius:var(--radius-9);background:var(--accent);color:var(--ink-on-dark);font-weight:700;text-decoration:none;white-space:nowrap}
.v2-fo-sw{display:inline-flex;align-items:center;min-height:var(--tap-min);padding:0 var(--space-12);border:var(--hairline) solid var(--line);border-radius:var(--radius-pill);font-size:var(--type-meta-size);font-weight:700;color:var(--ink-2);text-decoration:none;background:var(--surface)}
"""


# the first load's share (page.render's style): the team page's six segments
# fit a 390-point phone (the buttons' side padding trimmed), and scroll if not
PAGE_CSS = ('.lh-seg[data-seg="team"]{overflow-x:auto;scrollbar-width:none}'
            '.lh-seg[data-seg="team"] button{padding:0 var(--space-2)}')


def _link(href: str, label: str) -> str:
    return f'<a class="lh-link v2-tap" href="{clean(href)}">{clean(label)} &rsaquo;</a>'


def _head(title: str, link: str = "", info: str = "") -> str:
    return (f'<div class="v2-fo-head"><h2 class="lh-eyebrow">{clean(title)}</h2>'
            + (f'<span class="v2-fo-sws">{info}{link}</span>' if (link or info) else "") + "</div>")


def _info(pid: str, title: str, body: str) -> str:
    from .page import INFO
    return (f'<span class="lh-info"><button type="button" aria-expanded="false" aria-controls="{pid}" '
            f'aria-label="What {clean(title)} means">{INFO}</button><span class="lh-info__pop" id="{pid}" '
            f'role="note" hidden><b>{clean(title)}</b>{clean(body)}</span></span>')


def _pl(p: dict) -> str:
    from .page import _pl as pl
    return pl(p["name"], p.get("card") or "", "v2-pl v2-tap")


def _tchip(t, text: str) -> str:
    """A week number's chip, toned (hub_v2/tones): its colour, its arrow and
    the aria-label that says it in words."""
    from . import tones
    aria = f' aria-label="{clean(t["aria"])}"' if t else ""
    return f'<span class="v2-fo-chip{tones.cls(t)}"{aria}>{clean(text)}{tones.arrow_html(t)}</span>'


def part_html(model: dict, team: dict, gm_url: str = None) -> str:
    """One team's Front office (decision 1's order). team: the view's team
    dict (cls, team, manager, slot). gm_url: the GM chat page (vm["gm_url"]),
    its card last; None leaves it out."""
    from . import tones
    from .infotips import tip
    from .page import _spark
    m = model["m"]
    slot = clean(team.get("slot") or m)
    mq = quote(m, safe="")
    o = [f"<style>{CSS}</style>", f'<div class="v2-fo {team.get("cls", "")}" data-section="front">']
    # status
    o.append(f'<section class="lh-card"><p class="v2-fo-status">{clean(model["status"])}</p></section>')
    # where the title is decided
    ch = model["chart"]
    t, b = tip("fo_leverage")
    o.append('<section class="lh-card" data-fo-card="chart">'
             + _head("Where your title odds are decided", _link(f"#/market/advice/{mq}", "Advice"),
                     _info(f"fotip-{slot}-1", t, b)))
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
    o.append("</section>")
    # the races
    o.append('<section class="lh-card" data-fo-card="races">'
             + _head("The races", _link("#/league/standings", "League")) + '<div class="v2-fo-races">')
    for r in model["races"]:
        sp = _spark(r["spark"], r["aria"]) if r["spark"] else ""
        o.append(f'<div class="v2-fo-race"><span class="lh-label">{clean(r["label"])}</span><b>{clean(r["value"])}</b>'
                 f'<span class="lh-delta lh-delta--{clean(r["dir"])}">{clean(r["delta"])}</span>'
                 + (f'<span class="lh-sub">{clean(r["sub"])}</span>' if r["sub"] else "") + f"{sp}</div>")
    o.append("</div></section>")
    # moves
    mv = model["moves"]
    o.append('<section class="lh-card" data-fo-card="moves">' + _head("Moves", _link(f"#/market/advice/{mq}", "Market"))
             + '<div class="v2-fo-chips">'
             + "".join(f'<span class="v2-fo-chip{" v2-fo-chip--t" if i == 0 else ""}">{clean(c)}</span>'
                       for i, c in enumerate(mv["chips"]))
             + (f'<span class="v2-fo-chip">{clean(mv["none"])}</span>' if mv["none"] else "") + "</div>"
             + "".join(f'<p class="lh-sub">{clean(x)}</p>' for x in mv["pending"]) + "</section>")
    # next 3 weeks
    o.append('<section class="lh-card" data-fo-card="weeks">'
             + _head("Next 3 weeks", _link(f"#/teams/{mq}", "Schedule")))
    if model["weeks"]:
        o.append(tones.legend_html())                     # S7: the colours' legend, once on this screen
    for w in model["weeks"]:
        tn = w.get("tones") or {}
        empty = f'{w.get("empty_n", "")} empty' + (f"{DOT}{w['empty']}" if w["empty"] != "none" else "")
        o.append(f'<div class="v2-fo-wkrow"><span><b>{clean(w["label"])}</b> <span class="lh-sub">vs {clean(w["opp"])}</span></span>'
                 '<span class="v2-fo-chips">'
                 + "".join(_tchip(tn.get(k), txt) for k, txt in (
                     ("starts", f'{w["starts"]} starts'), ("light", f'{w["light"]} light'),
                     ("over", f'{w["over"]} overflow'), ("empty", empty)))
                 + "</span></div>")
    if not model["weeks"]:
        o.append('<p class="v2-p">No weeks left this season.</p>')
    o.append("</section>")
    # advice
    ad = model["advice"]
    o.append('<section class="lh-card" data-fo-card="advice">' + _head("Advice", _link(ad["href"], "Advice")))
    for r in ad["rows"]:
        if r["stop"]:
            o.append(f'<a class="v2-fo-adv v2-tap" href="{clean(r["href"])}"><span class="v2-fo-goal">{clean(r["goal"])}</span>'
                     f'<span class="v2-fo-mv lh-sub">{clean(r["stop"])}</span><span></span></a>')
            continue
        lines = "".join(f'<span class="v2-fo-{"il" if x.get("kind") == "il" else "down"}">{clean(x["sign"])} '
                        f'{clean(x["name"])}</span>' for x in r["lines"])
        o.append(f'<a class="v2-fo-adv v2-tap" href="{clean(r["href"])}"><span class="v2-fo-goal">{clean(r["goal"])}</span>'
                 f'<span class="v2-fo-mv"><span class="v2-fo-up">+ {clean(r["add"]["name"])}</span>{lines}</span>'
                 f'<span class="v2-fo-val">{clean(r["value"])}<small>{clean(r["label"])}</small></span></a>')
    if ad["note"]:
        o.append(f'<p class="v2-p">{clean(ad["note"])}</p>')
    o.append("</section>")
    # how you rank
    rk = model["ranks"]
    o.append('<section class="lh-card" data-fo-card="ranks">'
             + _head("How you rank (of 4)", _link(f"#/teams/{mq}/stats", "Stats")) + '<div class="v2-fo-ranks">')
    for r in rk["rows"]:
        tone = f" v2-ts-rk--{clean(r['tone'])}" if r["tone"] else ""
        o.append(f'<div class="lh-kpi"><span class="lh-label">{clean(r["label"])}</span>'
                 f'<span class="lh-kpi__value">{clean(r["value"])}</span>'
                 + (f'<span class="v2-ts-rk{tone}">{clean(r["rank"])}</span>' if r["rank"] else "") + "</div>")
    o.append("</div>" + (f'<p class="v2-p">{clean(rk["note"])}</p>' if rk["note"] else "") + "</section>")
    # keepers outlook
    kp = model["keepers"]
    o.append('<section class="lh-card" data-fo-card="keepers">'
             + _head("Keepers outlook", _link(f"#/teams/{mq}", "Keepers")) + '<div class="v2-fo-keeps">')
    for i, r in enumerate(kp["rows"]):
        if i == kp["cut"]:
            o.append(f'<div class="v2-fo-cut"><span>{clean(kp["label"])}</span></div>')
        o.append(f'<div class="v2-fo-keep{" v2-fo-keep--out" if r["out"] else ""}"><span class="v2-minw">{_pl(r)}</span>'
                 f'<span class="lh-bar-h" role="img" aria-label="Keep chance {clean(r["keep"])}">'
                 f'<span style="width:{clean(r["w"])}"></span></span><span class="lh-num">{clean(r["keep"])}</span></div>')
    if len(kp["rows"]) <= kp["cut"]:
        o.append(f'<div class="v2-fo-cut"><span>{clean(kp["label"])}</span></div>')
    o.append("</div></section>")
    # trades by partner
    tr = model["trades"]
    o.append('<section class="lh-card" data-fo-card="trades">'
             + _head("Trades by partner", _link("#/league/history/trades", "History")))
    for r in tr["rows"]:
        o.append(f'<div class="v2-fo-row"><span><b>{clean(r["partner"])}</b></span>'
                 f'<span class="lh-sub">{clean(r["n"])} trade{"" if r["n"] == "1" else "s"}{DOT}last '
                 f'{clean(r["last"])}</span></div>')
    if tr["note"]:
        o.append(f'<p class="v2-p">{clean(tr["note"])}</p>')
    o.append("</section>")
    # your GM (12-02, Nick: the last card): the chat on its own address
    if gm_url:
        o.append('<section class="lh-card v2-fo-gm" data-fo-card="gm"><div><b>Your GM</b>'
                 '<p>Ask about your team in plain words.</p></div>'
                 f'<a class="v2-fo-gmgo v2-tap" href="{clean(gm_url)}">Open &rsaquo;</a></section>')
    # other teams (decision 3: any team, the same cards)
    o.append('<div class="v2-fo-sws" data-fo-card="others"><span class="lh-sub">Other teams</span>'
             + "".join(f'<a class="v2-fo-sw" href="#/teams/{clean(quote(x, safe=""))}/front">{clean(x)}</a>'
                       for x in model["others"]) + "</div>")
    o.append("</div>")
    return "".join(o)


def parts_html(vm: dict) -> dict:
    """{manager: his part's HTML} from vm["front"] (the view's copy)."""
    fo = vm.get("front") or {}
    teams = {t["manager"]: t for t in vm["teams"]}
    return {m: part_html(model, teams[m], vm.get("gm_url")) for m, model in (fo.get("teams") or {}).items()
            if m in teams}


def templates(vm: dict) -> str:
    """The preview's parts, each a <template> (this machine only)."""
    return "".join(f'<template id="v2-fo-{clean(m)}">{h}</template>' for m, h in parts_html(vm).items())


def pane(tp: dict, mode: str) -> str:
    """The team page's Front office pane: the part's ref (published:
    data-part) or template id (preview: data-fo), opened on the segment's
    first show; or why there is none on this run."""
    fo = tp.get("front") or {}
    if fo.get("error") or not fo.get("on"):
        msg = (f"The front office couldn’t update on this run: {fo['error']}" if fo.get("error")
               else "The front office isn’t in this build.")
        return (f'<div class="v2-pane" data-pane-of="front" hidden><section class="lh-card"><p class="v2-p">{clean(msg)}'
                "</p></section></div>")
    if mode == "publish":
        ref = tp.get("front_ref")
        if ref is None:
            return ('<div class="v2-pane" data-pane-of="front" hidden><section class="lh-card"><p class="v2-p">'
                    "The front office’s file wasn’t built with this page.</p></section></div>")
        attr = f"data-part='{clean(json.dumps(ref, separators=(',', ':')))}'"
    else:
        attr = f'data-fo="v2-fo-{clean(tp["m"])}"'
    return (f'<div class="v2-pane" data-pane-of="front" hidden><div class="v2-fo-root" {attr}>'
            '<p class="v2-fo-load">Opening the front office&hellip;</p></div></div>')


# the page's script: the part opens on the segment's first show (published:
# HUB.part; the preview: its template), and #/teams/<m>/front opens it
JS = r"""
// FO1: Teams > <team> > Front office, one part per team, opened on the
// segment's first show; #/teams/<m>/front routes to it. Nothing computed.
function foShow(scr){
  var r=scr.querySelector('.v2-fo-root');if(!r||r.getAttribute('data-loaded')||r._f||r.closest('[hidden]')){return;}
  var raw=r.getAttribute('data-part'),ref=raw?JSON.parse(raw):r.getAttribute('data-fo');
  r._f=tsOpen(ref).then(function(p){r.innerHTML=p.html;r.setAttribute('data-loaded','1');},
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
  else if(/\/front(\?|$)/.test(location.hash)){try{history.replaceState(null,'','#/teams/'+encodeURIComponent(m));}catch(x){}}
});
function foMine(){var a=document.getElementById('fo-mine');if(!a){return;}
  var v=(window.HUBVIEW&&window.HUBVIEW.get())||'';a.hidden=!v;if(v){a.setAttribute('href','#/teams/'+encodeURIComponent(v)+'/front');}}
document.addEventListener('hub:viewer',foMine);foMine();
"""
