"""
gm_scout.py -- a manager's situation, before talking to him: the GM agent's
second tool (claude/HANDOFF_G1_GM_ENGINE_TOOLS_2026-11-30.md s.2;
GM_AGENT_BRAINSTORM s.3).

    scout(ctx, manager) -> dict       PURE on a gm_context.Context: numbers only
    scout_live(base, manager)         the files -> scout
    summary_text(result)              the short text (an issue comment, a chat)

READ-ONLY. Every number is read from the one place that defines it; nothing
is recounted here:
  record, odds    output/title_odds_latest.json (title_odds_run.load_latest:
                  the record with this week's banked results, title = P(League
                  Champion), playoff = P(Playoff Champion), Cup) and their trend
                  from output/title_odds_history.jsonl (the rows as written);
  roster          the advice inputs (advice_live.build): the roster as it will
                  stand at the move's window (the ledger's pending claims
                  applied), positions, "fppg" (his average over every NBA game he
                  played this season: the Players tab's FPPG, season_average),
                  "engine_level" (PlayerProjection.effective_fppg: the points a
                  game the engine prices him at), the keep chance (the keeper watch advice protects
                  with), the tag, an injury entry's return date; IL slots;
  adds            the ledger's counter (move_ledger.adds_used) for this week
                  and next; pending claims (the ledger's live entries);
  the grid        Team > Schedule's numbers (hub_v2.ranges.Source.team: games,
                  starts, idle, empty, light and overflow days) for the next 3
                  weeks from today, and the empty seats by the seat's name
                  (gm_price._empty_seats: the same exact fill);
  weak spots      the seats he leaves empty most often, and the days; his
                  Team > Stats lines with their ranks (team_stats.season_stats
                  and rank_all: points lost, starts lost, blunders, bench
                  points, seats filled, out rate, vs projection, luck);
  his Advice      output/advice_latest.json: Balanced's plan, and each goal
                  whose plan differs from Balanced or is a claim (what he is
                  likely to want);
  trades          data/historical/all_trades.json (completed trades, every
                  season) and this season's config/TRADES.json: with whom,
                  how many, players and picks each way.
"""

from __future__ import annotations

import json
import time
from datetime import date, datetime
from pathlib import Path
from typing import Optional

REPORT_WEEKS = 3
STATS = ("points_for", "points_lost", "starts_lost", "blunders", "blunder_points", "bench_points",
         "seats_filled", "start_rate", "out_rate", "vs_projection", "luck", "pickups")


def _r(x, k=4):
    return None if x is None else round(float(x), k)


def _odds(base: Path, manager: str, week_start: datetime = None) -> dict:
    """The record, the three odds and their trend. week_start (FO1): the
    fantasy week's first moment on the league clock; with it, "change" is
    each odds' move this week: the latest run's against this week's first
    run, which has last week's results in it (E4, 12-23: the last run before
    the week began had last Sunday's games still to play). None with no run
    since the week began."""
    from . import title_odds_run as tor
    t = tor.load_latest(base)
    rec = (t.get("records_after_banked") or t.get("records") or {}).get(manager)
    out = {"run_id": t.get("run_id"), "as_of": t.get("as_of"), "record": rec,
           "record_before_banked": (t.get("records") or {}).get(manager),
           "title": _r((t.get("title_odds") or {}).get(manager), 3),
           "playoff": _r((t.get("playoff_odds") or {}).get(manager), 3),
           "cup": _r((t.get("cup_odds") or {}).get(manager), 3),
           "finish": {k: _r(v, 2) for k, v in ((t.get("finish_distribution") or {}).get(manager) or {}).items()},
           "units": "percent"}
    hist = []
    p = base / "output" / "title_odds_history.jsonl"
    if p.is_file():
        for line in p.read_text(encoding="utf-8").splitlines():
            if not line.strip():
                continue
            row = json.loads(line)
            hist.append({"as_of": row.get("as_of"), "week": row.get("week"),
                         "title": _r((row.get("title_odds") or {}).get(manager), 3),
                         "playoff": _r((row.get("playoff_odds") or {}).get(manager), 3),
                         "cup": _r((row.get("cup_odds") or {}).get(manager), 3)})
    hist = [h for h in hist if h["title"] is not None]
    out["trend"] = hist[-8:]
    from .title_odds_history import week_end_days, week_rows
    by_week = {w: dict(h, week=w) for w, h in week_rows(hist, "title", week_end_days(base)).items()}   # the one rule
    out["by_week"] = [by_week[w] for w in sorted(by_week)][-6:]
    if week_start is not None:                   # FO1: the change this week
        since = [h for h in hist if h["as_of"] and datetime.fromisoformat(h["as_of"]) >= week_start]
        now_week = max((int(h["week"]) for h in since if h["week"] is not None), default=None)
        # (the weekly build files its row under the week it reports, the one before)
        b = next((h for h in since if h["week"] is not None and int(h["week"]) == now_week), None)
        out["change"] = {k: (None if b is None or out[k] is None or b[k] is None else round(out[k] - b[k], 3))
                         for k in ("title", "playoff", "cup")}
    return out


def season_average(blob: Optional[dict], name: str, through) -> tuple:
    """B5: (fantasy points a game, games) over every NBA game he played this season through `through`
    (data/player_actuals.json, `blob`): the Players tab's FPPG. (None, None) when his days aren't all on file;
    (None, 0) with no game played."""
    from . import player_actuals as pa
    days = pa.find_days(blob, name) if blob else None
    if days is None:
        return None, None
    want = [d.isoformat() for d in pa.days_between(date.fromisoformat(blob["first_day"]), through)]
    if any(d not in days for d in want):
        return None, None
    pts = [float(days[d][0]) for d in want if int(days[d][1]) >= 1]
    return (sum(pts) / len(pts) if pts else None), len(pts)


def actuals_through(ctx) -> tuple:
    """(data/player_actuals.json or None, the last finished league day): season_average's inputs."""
    from datetime import timedelta
    from . import player_actuals as pa
    return pa.load(ctx.base, required=False), ctx.now.date() - timedelta(days=1)


def _roster(ctx, manager: str) -> dict:
    inp = ctx.inputs
    st = inp.managers[manager]
    rows = []
    blob, through = actuals_through(ctx)
    for n in list(st.active) + list(st.il):
        p = inp.projection(n)
        avg, games = season_average(blob, n, through)
        rows.append({"player": n, "slot": "IL" if n in st.il else "active", "nba_team": p.nba_team,
                     "positions": list(p.positions), "fppg": _r(avg, 1), "games_played": games,
                     "engine_level": _r(p.effective_fppg, 1),
                     "projected_fppg": _r(p.projected_fppg, 1), "keep": _r(st.keep.get(n)),
                     "tag": inp.status(n), "return_date": p.return_date,
                     "joining": n in st.joining})
    try:                                          # S3: Yahoo's own words for a tag, where it gave any
        from . import tag_records
        said = tag_records.notes_for(tag_records.latest(Path(ctx.base)), [r["player"] for r in rows])
    except tag_records.TagRecordError:
        said = {}
    for r in rows:
        nt = said.get(r["player"]) or {}
        r["yahoo_note"] = nt.get("injury_note") or nt.get("status_full")
    rows.sort(key=lambda r: (r["slot"] != "active", -(r["engine_level"] or 0.0)))
    by_pos = {}
    for r in rows:
        if r["slot"] != "active":
            continue
        for pos in r["positions"]:
            by_pos.setdefault(pos, []).append(r["player"])
    return {"players": rows, "by_position": {k: v for k, v in sorted(by_pos.items())},
            "il": list(st.il), "il_capacity": st.il_capacity, "active_capacity": st.active_capacity}


def _adds(ctx, manager: str) -> dict:
    from . import move_ledger as ml
    budget = ctx.world.budget
    week = ctx.grid().week
    out = {"budget": budget, "weeks": []}
    for w in (week, week + 1):
        if w not in ctx.world.weeks:
            continue
        used = ctx.adds_used(w).get(manager, [])
        out["weeks"].append({"week": w, "used": list(used), "left": budget - len(used)})
    pend = []
    for e in ctx.live_entries():
        if e.get("kind") != "move" or e["parsed"]["manager"] != manager:
            continue
        if ml.state_of(e, ctx.states) != "pending":
            continue
        pend.append({"entry": e["id"], "text": e["text"], "claim_week": e["claim_week"],
                     "window": e["window"]})
    out["pending_claims"] = pend
    out["move_budget_week"] = int(ctx.hz.budget_week)
    out["move_adds_left"] = int(ctx.inputs.managers[manager].adds_left)
    return out


def grid_summary(g, manager: str, weeks) -> list:
    """Per week, Team > Schedule's numbers (ranges.Source.team over the
    week's days from today) and the empty seats by the seat's name."""
    from . import gm_price as gp
    out = []
    for w in weeks:
        days = [d for d in g.wk_dates[int(w)] if d >= g.today]
        if not days:
            continue
        t = g.src.team(manager, days)
        seats, empty_days, light, over = {}, [], [], []
        for d in days:
            day = g.src.day(manager, d)
            e = gp._empty_seats(g.src.av_on(d), manager, d, day)
            for k, v in e.items():
                seats[k] = seats.get(k, 0) + v
            if day.empty[0] > 0:
                empty_days.append(d.isoformat())
            if day.light:
                light.append(d.isoformat())
            if day.over:
                over.append(d.isoformat())
        out.append({"week": int(w), "days": t.days, "nba_days": t.nba_days, "games": list(t.games),
                    "starts": list(t.starts), "idle": list(t.idle), "empty": list(t.empty),
                    "pts": [_r(t.pts[0], 1), _r(t.pts[1], 1)], "light_days": t.light_days,
                    "over_days": t.over_days, "light": light, "over": over, "empty_days": empty_days,
                    "empty_seats": dict(sorted(seats.items(), key=lambda kv: -kv[1]))})
    return out


def _stats(ctx, manager: str) -> dict:
    from . import team_stats as ts
    from .data_loader import CURRENT_SEASON
    from .hub_v2 import team_stats_parts as tsp
    root = Path(ctx.base).resolve()
    S = ts.load_season(CURRENT_SEASON, root, ctx.data)
    st = ts.season_stats(S, root)
    ranks = ts.rank_all(st)
    rk = ranks.get(manager) or {}
    label = {s.key: s.label for s in ts.STATS}
    better = {s.key: s.better for s in ts.STATS}
    out = []
    for k in STATS:
        x = rk.get(k)
        if x is None:
            continue
        row = tsp.stat_row(st, ranks, k, manager)         # S4: Team > Stats' own strings
        out.append({"key": k, "label": label.get(k, k), "value": x.get("value"), "rank": x.get("rank"),
                    "of": len(st.get("managers") or []), "league_avg": x.get("league_avg"),
                    "better": better.get(k), "unsupported": (st.get("support") or {}).get(k),
                    "text": row["value"], "rank_text": row["rank"]})
    return {"season": CURRENT_SEASON, "through": st.get("last_day") and str(st.get("last_day")),
            "lines": out}


def _advice(ctx, manager: str) -> dict:
    latest = ctx.advice_latest()
    if not latest:
        return {"run_id": None, "note": "no output/advice_latest.json"}
    e = (latest.get("managers") or {}).get(manager) or {}
    plan = [{"step": s.get("step"), "describe": s.get("describe"), "dwp": s.get("dwp"),
             "title_odds": s.get("title_odds"), "also_wanted_by": s.get("also_wanted_by")}
            for s in e.get("plan") or []]
    g = latest.get("goals") or {}
    chip = {x.get("key"): x.get("chip") for x in g.get("goals") or []}
    goals = []
    for key, ge in ((g.get("managers") or {}).get(manager) or {}).items():
        if ge.get("vs_balanced") in ("different", "claim"):
            goals.append({"goal": chip.get(key, key), "key": key, "vs_balanced": ge["vs_balanced"],
                          "plan": [s.get("describe") for s in ge.get("plan") or []]})
    return {"run_id": latest.get("run_id"), "as_of": latest.get("as_of"), "adds_left": e.get("adds_left"),
            "balanced": plan, "empty": e.get("note") or None, "goals": goals}


def trade_day(t: dict) -> Optional[str]:
    """A trade's day as YYYY-MM-DD (FO1): all_trades.json's ISO date as it
    is; a chat trade's "Feb 2 - Feb 8" (its first day) in its season's year
    (August on: the season's first year, else its second). None when the
    record has neither."""
    import re
    d = str(t.get("date") or "").strip()
    if re.fullmatch(r"\d{4}-\d{2}-\d{2}", d[:10]):
        return d[:10]
    m = re.match(r"([A-Z][a-z]{2}) (\d{1,2})\b", d)
    sm = re.fullmatch(r"(\d{4})-\d{2}", str(t.get("season") or ""))
    if not m or not sm:
        return None
    try:
        mon = datetime.strptime(m.group(1), "%b").month
    except ValueError:
        return None
    y = int(sm.group(1)) + (0 if mon >= 8 else 1)
    return f"{y}-{mon:02d}-{int(m.group(2)):02d}"


def _trades(base: Path, manager: str) -> dict:
    rows = []
    p = base / "data" / "historical" / "all_trades.json"
    if p.is_file():
        rows += json.loads(p.read_text(encoding="utf-8"))
    tp = base / "config" / "TRADES.json"
    if tp.is_file():
        rows += [t for t in (json.loads(tp.read_text(encoding="utf-8")).get("trades") or [])
                 if not any(t.get("season") == r.get("season") and t.get("date") == r.get("date")
                            and t.get("trader_manager") == r.get("trader_manager") for r in rows)]
    mine = [t for t in rows if manager in (t.get("trader_manager"), t.get("tradee_manager"))]
    partners, listed = {}, []
    for t in mine:
        o = t["tradee_manager"] if t.get("trader_manager") == manager else t.get("trader_manager")
        got = [x["player_name"] for x in t.get("players") or [] if x.get("to_manager") == manager]
        gave = [x["player_name"] for x in t.get("players") or [] if x.get("from_manager") == manager]
        picks = [x for x in t.get("draft_picks") or []]
        pg = sum(1 for x in picks if x.get("to_manager") == manager)
        pv = sum(1 for x in picks if x.get("from_manager") == manager)
        pp = partners.setdefault(o, {"trades": 0, "seasons": set(), "players_in": 0, "players_out": 0,
                                     "picks_in": 0, "picks_out": 0, "last": None})
        pp["trades"] += 1
        day = trade_day(t)                       # FO1: the last trade's day with him
        if day and (pp["last"] is None or day > pp["last"]):
            pp["last"] = day
        pp["seasons"].add(t.get("season"))
        pp["players_in"] += len(got)
        pp["players_out"] += len(gave)
        pp["picks_in"] += pg
        pp["picks_out"] += pv
        listed.append({"season": t.get("season"), "date": t.get("date"), "with": o, "got": got, "gave": gave,
                       "picks_in": pg, "picks_out": pv})
    return {"count": len(mine), "partners": {o: {**v, "seasons": sorted(s for s in v["seasons"] if s)}
                                             for o, v in sorted(partners.items())},
            "recent": listed[-4:], "source": "data/historical/all_trades.json + config/TRADES.json"}


def scout(ctx, manager: str) -> dict:
    """The manager's situation (the module docstring), numbers only."""
    if manager not in ctx.managers:
        raise ValueError(f"{manager!r} is not a manager ({', '.join(ctx.managers)})")
    t0 = time.perf_counter()
    g = ctx.grid()
    weeks = [w for w in range(g.week, g.week + REPORT_WEEKS) if w in g.wk_dates]
    opp, _ties = ctx.opponents(weeks)
    out = {"manager": manager, "as_of": ctx.now.isoformat(timespec="seconds"),
           "horizon": ctx.hz.label(), "odds": _odds(Path(ctx.base), manager),
           "opponents": {str(w): opp[manager].get(w) for w in weeks},
           "roster": _roster(ctx, manager), "adds": _adds(ctx, manager),
           "grid": grid_summary(g, manager, weeks)}
    seats = {}
    for w in out["grid"]:
        for k, v in w["empty_seats"].items():
            seats[k] = seats.get(k, 0) + v
    out["weak_spots"] = {"empty_seats_3wk": dict(sorted(seats.items(), key=lambda kv: -kv[1])),
                         "empty_days_3wk": sum(len(w["empty_days"]) for w in out["grid"]),
                         "light_days_3wk": sum(w["light_days"] for w in out["grid"])}
    try:
        out["stats"] = _stats(ctx, manager)
    except Exception as e:                       # noqa: BLE001 -- said in the output, never a silent gap
        out["stats"] = {"lines": [], "error": f"{type(e).__name__}: {str(e)[:200]}"}
    out["advice"] = _advice(ctx, manager)
    out["trades"] = _trades(Path(ctx.base), manager)
    out["seconds"] = round(time.perf_counter() - t0, 2)
    return out


def scout_live(base_path=".", manager: str = "", now: datetime = None, ctx=None) -> dict:
    from . import gm_context
    t0 = time.perf_counter()
    if ctx is None:
        ctx = gm_context.load(base_path, now)
    t_ctx = round(time.perf_counter() - t0, 2)
    hit = [m for m in ctx.managers if m.casefold() == str(manager).strip().casefold()]
    if not hit:
        raise ValueError(f"{manager!r} is not a manager ({', '.join(ctx.managers)})")
    res = scout(ctx, hit[0])
    res["seconds"] = {"context": t_ctx, "scout": res["seconds"], "total": round(time.perf_counter() - t0, 2)}
    res["sources"] = {"tags_run": ctx.meta.get("tags_run"), "title_odds_run": res["odds"].get("run_id"),
                      "advice_run": res["advice"].get("run_id")}
    return res


# =============================================================================
# the text
# =============================================================================

def _pc(x) -> str:
    return "\u2014" if x is None else f"{float(x):.1f}%"


def _rng(a) -> str:
    lo, hi = a
    return str(lo) if lo == hi else f"{lo}\u2013{hi}"


def summary_text(res: dict) -> str:
    m = res["manager"]
    o = res["odds"]
    L = [f"**Scout:** {m} (as of {res['as_of'][:16].replace('T', ' ')} Pacific)"]
    rec = o.get("record") or "\u2014"
    L.append(f"Record {rec}. Title odds (League Champion) {_pc(o.get('title'))}, "
             f"Playoff Champion {_pc(o.get('playoff'))}, Cup {_pc(o.get('cup'))}.")
    if o.get("by_week"):
        L.append("Title odds by week: " + ", ".join(f"wk {h['week']} {_pc(h['title'])}" for h in o["by_week"]))
    r = res["roster"]
    L.append("")
    L.append("Roster (as of the window; FPPG this season, the engine's expected points a game, keep chance, tag):")
    for p in r["players"]:
        bits = [f"{p['fppg']:.1f}" if p["fppg"] is not None else "\u2014",
                *([f"engine expects {p['engine_level']:.1f}"] if p.get("engine_level") is not None else []),
                "keep \u2014" if p["keep"] is None else f"keep {100 * p['keep']:.1f}%"]   # DEC1
        if p["tag"] and p["tag"] != "HEALTHY":
            bits.append(p["tag"])
        if p.get("return_date"):
            bits.append(f"back {p['return_date'][5:]}")
        if p.get("joining"):
            bits.append("joining")
        if p.get("yahoo_note"):                   # S3: Yahoo's own words
            bits.append(f"Yahoo: {p['yahoo_note']}")
        L.append(f"  {'IL ' if p['slot'] == 'IL' else ''}{p['player']} ({'/'.join(p['positions'])}): "
                 + ", ".join(bits))
    a = res["adds"]
    L.append("Adds left: " + "; ".join(f"week {w['week']} {w['left']} of {a['budget']}" for w in a["weeks"])
             + (". Pending claims: " + "; ".join(c["text"] for c in a["pending_claims"])
                if a["pending_claims"] else ". No pending claims."))
    L.append("")
    L.append("Next weeks (Team \u203a Schedule's count; opponent):")
    for w in res["grid"]:
        es = ", ".join(f"{k}\u00d7{v}" for k, v in w["empty_seats"].items()) or "none"
        opp = res["opponents"].get(str(w["week"])) or "\u2014"
        L.append(f"  Wk {w['week']} vs {opp}: starts "
                 f"{_rng(w['starts'])} of {_rng(w['games'])} games; empty {_rng(w['empty'])}; light days "
                 f"{w['light_days']}, overflow days {w['over_days']}; empty seat-days {es}")
    ws = res["weak_spots"]
    L.append("Weak spots (3 weeks): empty seat-days "
             + (", ".join(f"{k}\u00d7{v}" for k, v in ws["empty_seats_3wk"].items()) or "none")
             + f" on {ws['empty_days_3wk']} days; {ws['light_days_3wk']} light days.")
    st = res.get("stats") or {}
    if st.get("error"):
        L.append("")
        L.append(f"Team \u203a Stats: not available here ({st['error']}).")
    if st.get("lines"):
        L.append("")
        L.append("Team \u203a Stats (rank of 4):")
        for x in st["lines"]:                         # S4: Team > Stats' strings, value and rank
            if x.get("unsupported") or x.get("value") is None:
                continue
            L.append(f"  {x['label']}: {x['text']}" + (f" ({x['rank_text']})" if x.get("rank_text") else ""))
    ad = res.get("advice") or {}
    L.append("")
    if ad.get("balanced"):
        L.append("His Advice (Balanced): " + "; ".join(s["describe"] for s in ad["balanced"]))
    else:
        L.append("His Advice (Balanced): " + (ad.get("empty") or "no move"))
    for g in ad.get("goals") or []:
        L.append(f"  {g['goal']} ({g['vs_balanced']}): " + "; ".join(g["plan"]))
    tr = res.get("trades") or {}
    L.append("")
    L.append(f"Trades in this league: {tr.get('count', 0)}"
             + ("; " + "; ".join(f"{o} {v['trades']} ({', '.join(v['seasons'])})" for o, v in tr["partners"].items())
                if tr.get("partners") else ""))
    for t in tr.get("recent") or []:
        L.append(f"  {t['season']} {t['date']} with {t['with']}: got {', '.join(t['got']) or 'picks'}"
                 f"; gave {', '.join(t['gave']) or 'picks'}"
                 + (f" (picks {t['picks_in']} in, {t['picks_out']} out)" if t["picks_in"] or t["picks_out"] else ""))
    sec = res.get("seconds") or {}
    if isinstance(sec, dict):
        L.append("")
        L.append(f"Seconds: {sec.get('total')}.")
    return "\n".join(L)
