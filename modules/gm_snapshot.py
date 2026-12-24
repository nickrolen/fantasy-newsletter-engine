"""
gm_snapshot.py -- the league as the hub's GM chat sees it: one compact JSON
document built after each run and pushed to the GM Worker
(claude/HUB_GM_CHAT_DESIGN_2026-12-01.md s.4; deploy/gm-worker/).

    build(ctx) -> dict              PURE on a gm_context.Context: every part below
    build_live(base) -> dict        the files -> build
    push(snapshot, url, token)      POST it to the Worker's /snapshot (stdlib only)
    journal_payload(base)           GM5: the commissioner's journal, for HIS GM only
    push_journal(payload, url, token)   POST it to the Worker's /journal (its own KV key)

GM5 (claude/HANDOFF_GM5_NICKS_GM_MOVES_IN_2026-12-07.md): THE JOURNAL IS NEVER IN
THE SNAPSHOT. Every manager's GM reads the same cached snapshot, and the journal
(config/GM_JOURNAL.md) is Nick's private notes: it goes to its own route and KV
key, and the Worker puts it only in the commissioner's (uncached) manager block.
Its push is soft like the snapshot's, and no message here ever quotes its text.

READ-ONLY. Every number comes from the module that defines it; nothing is
recounted here:
  teams          gm_scout.scout for every manager (record, odds and trend,
                 roster, adds and pending claims, the next 3 weeks' grid,
                 Team > Stats lines, his Advice, his trades), plus each Advice
                 goal's top options from output/advice_latest.json;
  stakes         output/stakes.json: each manager's title odds and, per
                 regular-season week from this one, his win chance, his title
                 odds if he wins or loses it, and the week's causal leverage;
  free_agents    the advice pool (advice_live.build's inputs.pool), the best
                 FA_N by projected FPPG: team, positions, FPPG, tag, return
                 date, games he will play in each of the next 3 weeks
                 (ranges.Source.player_games on the free agents' Availability:
                 Team > Schedule's count), and whose Advice lists him;
  trade_block    config/TRADE_BLOCK.json (trade_block.load);
  draft_picks    who owns which pick in the drafts still to come (12-07: the GM
                 told Nick it couldn't see pick ownership): config/TRADES.json's
                 draft_pick_ownership for every draft after this season's
                 ("2027" = the 2027-28 draft). Only picks that changed hands are
                 listed; every other pick is its original team's. Each manager's
                 view: the picks he holds of others', and his own held by others;
  rules          docs/gm_agent/RULES_DIGEST.md (the league's rules, short);
  ledger         GM4: the move ledger's last entry id and the GM receipt codes it holds
                 (ledger_mark): the Worker drops a receipt from every GM's "Pending moves"
                 once a snapshot's ledger carries its entry;
GT1 (claude/GM_TOOLS_DESIGN_2026-12-02.md s.2, the always-on core):
  season_weeks   each team's games and starts in every remaining regular-
                 season week (this week from today on), Team > Schedule's
                 numbers: ranges.Source.team, the hub's range source, over
                 the week's days (light and overflow days too). The regular
                 season's last week is config postseason_format's
                 (ranges.stage_weeks_cfg, the Rest-of-season range's);
  ratings        each roster row's OVR, POT, DUR and age as the Players tab
                 shows them: the Players rows of the hub's side file
                 (output/hub_players.json, checked against the payload it was
                 built with: gm_pack.load_hub), matched through PlayerIndex;
  league.weeks   every fantasy week's dates from this week on, and the
                 stages (regular season, Semifinals, Final, Cup);
  league.slots   each manager's hub colour (hub_v2.data.team_slots), for the
                 chat page's charts;
  league.trade_deadline   T2: the trade deadline (yahoo_settings.trade_deadline,
                 move_ledger's reader): the Worker sends and accepts no trade
                 offer after it (missing: named in "missing", and no offer goes);
  run.id         the run's id, the same one the data pack carries (run_id).
  bets           BT1: the bet markets (modules/bets.markets_part): this week's lines per matchup,
                 the season markets, today's first tip and the cap. The Worker moves it to its own
                 KV key at /snapshot (never in the GM's prompt) and prices bets only from it;
                 missing: named in "missing", and bets stay closed.
  trade_ideas    V3: every team's trade ideas (output/trade_ideas.json, the nightly's own step;
                 trade_ideas.current drops an idea whose players moved), each with G2's priced card
                 as text and its one-line why for each side (trade_ideas_part).
  ledger_recheck GM6: each manager's pending ledger entries that no longer hold (move_ledger.
                 recheck_cards: the RECHECK flag's own check), in words for him. PRIVATE: the Worker
                 takes it out of the snapshot at /snapshot (its own KV key) and shows each manager
                 his own only, so it never reaches the prompt every GM shares. DEPLOY THE WORKER
                 FIRST: one from before GM6 would leave it in.
  player_news    GM6: what the GM's news search trusts (config injury_drafts.trusted_domains and
                 fresh_hours, the injury drafter's own list): the Worker keeps no copy of it.
The size budget is BUDGET_CHARS (about 35K tokens, the design's): over it,
the free agents past FA_CORE_N move to the pack (a lookup), and the snapshot
says so ("free_agents_note"). MAX_CHARS stays the hard limit.

A part that fails is named in "missing" with its error and left out: the GM
says it doesn't have it, never guesses. The teams part never fails soft (no
snapshot is pushed without it).
"""

from __future__ import annotations

import json
import os
import time
import urllib.error
import urllib.request
from datetime import datetime
from pathlib import Path
from typing import Optional

SCHEMA = 1
FA_N = 40
FA_CORE_N = 20            # GT1: kept in the core when it is over BUDGET_CHARS (the rest: the pack)
OPTIONS_N = 3
WEEKS_N = 3
# The Worker refuses a bigger body; the design keeps the snapshot under about
# 40k tokens (~ 4 characters a token) so it caches cheaply.
MAX_CHARS = 200_000
# GT1 (the handoff's budget, 12-02): the snapshot stays under this. Measured 12-01,
# the real snapshot is ~2 characters a token (83K characters = 42-44K tokens), so
# this is a characters budget, not the design's 35K tokens: see the GT1 result.
BUDGET_CHARS = 140_000
RULES_FILE = Path("docs") / "gm_agent" / "RULES_DIGEST.md"
# Cloudflare refuses urllib's default "Python-urllib" agent (error 1010, 12-01)
USER_AGENT = "newsletter-gm/1.0"
# Said once in the snapshot, so the model never mixes them up
UNITS = {"teams.*.odds": "percent (title = League Champion, playoff = Playoff Champion, cup = Cup)",
         "teams.*.advice_options[].options[].title_odds": "change in title odds as a fraction (0.026 = +2.6 points)",
         "teams.*.advice_options[].options[].win_change": "change in win chance by week number, as a fraction (0.074 = +7.4 points)",
         "stakes": "probabilities 0-1. leverage is measured among near-tie outcomes (what that week itself causes), so it is smaller than title_if_win minus title_if_loss: quote the two odds, and use leverage only to rank weeks",
         "fppg": "his fantasy points per game this season, over every NBA game he played (games_played): the hub's FPPG. "
                 "Quote this one as his average",
         "engine_level": "the points a game the engine expects of him from here and prices every move on: Yahoo's "
                         "projection blended with his season so far. Not his average",
         "projected_fppg": "Yahoo's projection for the rest of the season",
         "games": "games he will play in that fantasy week, from today (injuries and tags applied)",
         "season_weeks": "per team, every remaining regular-season week (this one from today): games and starts as "
                         "[low, high] (high counts Q-tagged players as playing), light and overflow days: Team > "
                         "Schedule's numbers, on rosters as they will stand after the pending moves",
         "teams.*.roster.players[].ovr/pot/dur": "the Players tab's ratings (0-100): OVR = value now, POT = value as "
                                                 "a keeper (next season), DUR = durability; prov = provisional",
         "teams.*.roster.players[].keep": "keep chance, a fraction: the chance he is one of this manager's keepers NEXT season "
                                  "(2027-28: 5 keepers, 6 for this season's Cup winner). Keepers have no cost "
                                  "(the rules: Drafts and keepers)"}


class SnapshotError(RuntimeError):
    """The snapshot cannot be built or pushed; the reason is named."""


TRADES_FILE = Path("config") / "TRADES.json"
_ORD = {1: "1st", 2: "2nd", 3: "3rd"}


def _round_name(r: int) -> str:
    return _ORD.get(r, f"{r}th")


def draft_picks(base, managers, season: str) -> dict:
    """Pick ownership for every draft after `season`'s (config/TRADES.json,
    draft_pick_ownership: {"<year>": {"<round>_<original owner>": "<owner>"}}).
    RAISES on a malformed key, an unknown manager, or a pick listed as owned by
    its original team (the file lists changed hands only)."""
    doc = json.loads((Path(base) / TRADES_FILE).read_text(encoding="utf-8"))
    own = doc.get("draft_pick_ownership")
    if not isinstance(own, dict):
        raise SnapshotError(f"{TRADES_FILE} has no draft_pick_ownership")
    try:
        first = int(str(season)[:4]) + 1          # 2026-27 -> the 2027 draft is the next one
    except ValueError:
        raise SnapshotError(f"season {season!r} is not YYYY-YY")
    mgrs = list(managers)
    drafts = {}
    for year in sorted(k for k in own if not k.startswith("_")):
        if not year.isdigit():
            raise SnapshotError(f"{TRADES_FILE}: draft {year!r} is not a year")
        if int(year) < first:
            continue
        moved = []
        for key, to in sorted((own[year] or {}).items()):
            r, _, frm = key.partition("_")
            if not r.isdigit() or frm not in mgrs or to not in mgrs:
                raise SnapshotError(f"{TRADES_FILE} {year}: {key!r} -> {to!r} is not round_manager -> manager")
            if frm == to:
                raise SnapshotError(f"{TRADES_FILE} {year}: {key!r} is listed as owned by its own team")
            moved.append({"round": int(r), "pick": f"{frm}'s {year} {_round_name(int(r))}", "from": frm, "owner": to})
        moved.sort(key=lambda x: (x["round"], x["from"]))
        drafts[year] = {
            "draft": f"the {year} draft ({year}-{str(int(year) + 1)[2:]} season)",
            "changed_hands": moved,
            "by_manager": {m: {"holds_others": [x["pick"] for x in moved if x["owner"] == m],
                               "own_held_by_others": [f"{x['pick']} (held by {x['owner']})" for x in moved
                                                      if x["from"] == m]} for m in mgrs}}
    return {"note": "Every pick not listed under changed_hands belongs to its original team. Only live-round "
                    "picks trade (keeper rounds can't). Source: the league's pick tracker, updated after each trade.",
            "drafts": drafts}


def _season() -> str:
    from .data_loader import CURRENT_SEASON
    return CURRENT_SEASON


def _r(x, k=1):
    return None if x is None else round(float(x), k)


def _options(latest: Optional[dict], manager: str, n: int = OPTIONS_N) -> list:
    """Each Advice goal's top n options for the manager, as the hub lists them.
    An option's win-chance change is keyed by WEEK (win_change): a claim goal's
    dwp is its claim's own weeks (week 9's claim: weeks 9 and 10), any other
    goal's the move's horizon weeks. 12-01: the first answer read a claim
    goal's [wk 9, wk 10] as weeks 8 and 9."""
    if not latest:
        return []
    move_weeks = [w for w in ((latest.get("horizon") or {}).get("weeks") or []) if w is not None]
    g = latest.get("goals") or {}
    chip = {x.get("key"): x.get("chip") for x in g.get("goals") or []}
    out = []
    for key, ge in ((g.get("managers") or {}).get(manager) or {}).items():
        cl = ge.get("claim") or None
        weeks = [w for w in (((cl or {}).get("horizon") or {}).get("weeks") or move_weeks) if w is not None]
        opts = []
        for o in (ge.get("options") or [])[:n]:
            row = {k: o.get(k) for k in ("rank", "kind", "add", "drop", "to_il", "title_odds",
                                         "near_top", "noise", "back_week", "standin_week")
                   if o.get(k) is not None}
            if o.get("dwp") is not None:
                row["win_change"] = {str(w): x for w, x in zip(weeks, o["dwp"])}
            opts.append(row)
        if opts or ge.get("error"):
            out.append({"goal": chip.get(key, key), "key": key, "options": opts,
                        **({"claim": {"how": cl.get("head"), "joins": cl.get("joins"),
                                      "uses_adds_of_week": cl.get("budget_week")}} if cl else {}),
                        **({"error": ge["error"]} if ge.get("error") else {})})
    return out


def _stakes(base: Path, week: int, opponents=None) -> dict:
    """stakes.json from this week on. opponents (ctx.opponents, optional): each
    week's opponent too, so the GM (and the chat's starter question, 12-02)
    can name him for any remaining week, not only the scout's next three."""
    p = base / "output" / "stakes.json"
    s = json.loads(p.read_text(encoding="utf-8"))
    out = {"run_id": s.get("run_id"), "as_of": s.get("as_of"), "teams": {}}
    opp = {}
    if opponents is not None:
        wanted = sorted({int(w) for t in (s.get("teams") or {}).values()
                         for w in (t.get("regular_season") or {}) if int(w) >= int(week)})
        try:
            opp = opponents(wanted)[0] if wanted else {}
        except Exception:                    # noqa: BLE001 -- review 12-02: a schedule gap costs the
            opp = {}                         # opponents only, never the stakes themselves
    for m, t in (s.get("teams") or {}).items():
        weeks = {}
        for w, r in sorted((t.get("regular_season") or {}).items(), key=lambda kv: int(kv[0])):
            if int(w) < int(week):
                continue
            n = (r.get("n_win") or 0) + (r.get("n_loss") or 0) + (r.get("n_tie") or 0)
            weeks[str(w)] = {"win": _r((r.get("n_win") or 0) / n, 3) if n else None,
                             "title_if_win": _r(r.get("p_if_win"), 3),
                             "title_if_loss": _r(r.get("p_if_loss"), 3),
                             "leverage": _r(r.get("rs_leverage_causal"), 3)}
            if opp.get(m, {}).get(int(w)):
                weeks[str(w)]["opponent"] = opp[m][int(w)]
        out["teams"][m] = {"title": _r(t.get("rs_title"), 3), "weeks": weeks}
    out["units"] = "probabilities 0-1; leverage = title odds if he wins the week minus if he loses it (near ties)"
    return out


def _free_agents(ctx, latest: Optional[dict], n: int = FA_N) -> list:
    inp = ctx.inputs
    g = ctx.grid()
    weeks = [w for w in range(g.week, g.week + WEEKS_N) if w in g.wk_dates]
    wanted = {}
    for m, by in (((latest or {}).get("goals") or {}).get("managers") or {}).items():
        for ge in by.values():
            for o in ge.get("options") or []:
                if o.get("add"):
                    wanted.setdefault(o["add"], set()).add(m)
    from .gm_scout import actuals_through, season_average
    pool = sorted(inp.pool, key=lambda f: (-float(inp.projection(f).projected_fppg or 0.0), f))[:n]
    out = []
    blob, through = actuals_through(ctx)
    for f in pool:
        p = inp.projection(f)
        avg, played = season_average(blob, f, through)
        games = {}
        for w in weeks:
            days = [d for d in g.wk_dates[int(w)] if d >= g.today]
            if days:
                games[str(w)] = g.src.player_games(f, days, av=g.fa_av)
        out.append({"player": f, "nba_team": p.nba_team, "positions": list(p.positions),
                    "fppg": _r(avg, 1), "games_played": played, "engine_level": _r(p.effective_fppg, 1),
                    "projected_fppg": _r(p.projected_fppg, 1),
                    "tag": inp.status(f), "return_date": p.return_date, "games": games,
                    "in_advice_of": sorted(wanted.get(f, ()))})
    return out


def run_id(base, env=None) -> str:
    """The run's id, the same for the snapshot and the data pack (gm_pack):
    GitHub's run id and attempt in a cloud run (one job: both steps see the
    same), else the hub payload's generated_at (a local build), else
    "local"."""
    env = os.environ if env is None else env
    if env.get("GITHUB_RUN_ID"):
        return f"gh-{env['GITHUB_RUN_ID']}-{env.get('GITHUB_RUN_ATTEMPT') or '1'}"
    try:
        p = Path(base) / "output" / "hub_state.json"
        return "local-" + str(json.loads(p.read_text(encoding="utf-8"))["generated_at"])
    except Exception:                                # noqa: BLE001 -- an id, never a failure
        return "local"


def season_weeks(ctx, managers) -> dict:
    """{manager: [{week, days, games, starts, light_days, over_days}]} for
    every remaining regular-season week: Team > Schedule's numbers
    (ranges.Source.team, gm_scout.grid_summary's rule: the week's days from
    today on). The regular season ends at the Rest-of-season range's week."""
    from .hub_v2.ranges import stage_weeks_cfg
    g = ctx.grid()
    last = int(stage_weeks_cfg()["ros"][1])
    out = {}
    for m in managers:
        rows = []
        for w in range(int(g.week), last + 1):
            days = [d for d in g.wk_dates.get(w) or [] if d >= g.today]
            if not days:
                continue
            t = g.src.team(m, days)
            rows.append({"week": w, "days": t.days, "games": list(t.games), "starts": list(t.starts),
                         "light_days": t.light_days, "over_days": t.over_days})
        out[m] = rows
    return out


def roster_ratings(base, teams: dict, state=None) -> dict:
    """Each roster row's OVR, POT, DUR and age, from the Players tab's rows
    (gm_pack.load_hub: the side file checked against its payload), matched
    through PlayerIndex. In place; returns where they came from. RAISES when
    the side file is missing or stale (the part is then named in missing)."""
    from . import gm_pack
    from .data_loader import PlayerIndex
    payload, side = gm_pack.load_hub(base, state)
    rows = PlayerIndex({r["name"]: r for r in side["players"]["rows"]})
    unmatched = []
    for t in teams.values():
        for p in (t.get("roster") or {}).get("players") or []:
            r = rows.get(p["player"])
            if r is None:
                unmatched.append(p["player"])
                continue
            for k in ("ovr", "pot", "dur"):
                if r.get(f"{k}_k") is not None:
                    p[k] = r[f"{k}_k"]
            if str(r.get("age") or "").isdigit():
                p["age"] = int(r["age"])
            if r.get("prov"):
                p["prov"] = True
    return {"from": "the Players tab (output/hub_players.json)", "hub_built": payload.get("generated_at"),
            **({"not_on_the_players_tab": unmatched} if unmatched else {})}


def all_weeks(ctx) -> dict:
    """Every fantasy week's first and last day from this week on, and the
    stages' weeks (config postseason_format, ranges.stage_weeks_cfg)."""
    from .hub_v2.ranges import stage_weeks_cfg
    g = ctx.grid()
    weeks = {str(w): [g.wk_dates[w][0].isoformat(), g.wk_dates[w][-1].isoformat()]
             for w in sorted(g.wk_dates) if w >= g.week and g.wk_dates[w]}
    st = stage_weeks_cfg()
    names = {"ros": "regular season", "semis": "Semifinals", "finals": "Final", "cup": "Cup"}
    return {"weeks": weeks, "stages": {names[k]: list(v) for k, v in st.items()}}


def _move_text(hz) -> str:
    """What a manager can do right now, in words (12-01: the first answer read
    the past window close as a closed claim)."""
    if getattr(hz, "kind", None) == "chat":
        return (f"The Monday window is closed. A claim posted in the group chat now joins Mon "
                f"{hz.effective:%m-%d} and uses a week-{int(hz.budget_week)} add.")
    return (f"The Monday window is open until {hz.closes:%a %m-%d %I:%M %p} Pacific: moves are made in Yahoo now "
            f"and use week-{int(hz.budget_week)} adds. No group-chat claims until it closes.")


def _team(ctx, manager: str, latest: Optional[dict]) -> dict:
    from . import gm_scout
    s = gm_scout.scout(ctx, manager)
    for k in ("seconds", "as_of", "manager"):
        s.pop(k, None)
    s["advice_options"] = _options(latest, manager)
    return s


def build(ctx, hub_state=None) -> dict:
    """The snapshot (the module docstring). RAISES SnapshotError when a team
    can't be scouted; any other part that fails is named in "missing".
    hub_state: a scratch hub payload for the ratings (default
    output/hub_state.json and its side file)."""
    from . import trade_block
    t0 = time.perf_counter()
    base = Path(ctx.base)
    latest = ctx.advice_latest()
    g = ctx.grid()
    hz = ctx.hz
    snap = {"schema": SCHEMA, "built_at": ctx.now.isoformat(timespec="seconds"),
            "run": {"id": run_id(base),
                    "label": f"the {ctx.now:%I:%M %p} Pacific run on {ctx.now:%a %m-%d}".replace(" 0", " "),
                    "tags_run": ctx.meta.get("tags_run"), "advice_run": (latest or {}).get("run_id"),
                    "advice_as_of": (latest or {}).get("as_of")},
            "league": {"week": int(g.week), "today": g.today.isoformat(), "managers": list(ctx.managers),
                       "move": {"label": hz.label(), "kind": getattr(hz, "kind", None),
                                "now": _move_text(hz),
                                "effective": str(getattr(hz, "effective", "") or ""),
                                "closes": getattr(hz, "closes", None) and hz.closes.isoformat(timespec="minutes"),
                                "budget_week": int(hz.budget_week),
                                "weeks": [w for w in hz.weeks if w is not None]},
                       "weeks": {str(w): [g.wk_dates[w][0].isoformat(), g.wk_dates[w][-1].isoformat()]
                                 for w in range(g.week, g.week + WEEKS_N) if w in g.wk_dates}},
            "units": UNITS, "teams": {}, "missing": {}}
    for m in ctx.managers:
        try:
            snap["teams"][m] = _team(ctx, m, latest)
        except Exception as e:                       # noqa: BLE001 -- no snapshot without every team
            raise SnapshotError(f"{m}: the scout failed ({type(e).__name__}: {e})") from e
    parts = {"stakes": lambda: _stakes(base, g.week, getattr(ctx, "opponents", None)),
             "free_agents": lambda: _free_agents(ctx, latest),
             "trade_block": lambda: (trade_block.load(base) or {}).get("teams") or {},
             "draft_picks": lambda: draft_picks(base, ctx.managers, _season()),
             "rules": lambda: (base / RULES_FILE).read_text(encoding="utf-8"),
             "ledger": lambda: ledger_mark(base),                                     # GM4
             "season_weeks": lambda: season_weeks(ctx, list(snap["teams"])),          # GT1
             "ratings": lambda: roster_ratings(base, snap["teams"], hub_state),                  # GT1: in the roster rows
             "calendar": lambda: all_weeks(ctx),                                      # GT1: into league
             "slots": lambda: _slots(list(ctx.managers)),                             # GT1: into league
             "team_status": lambda: team_status_part(base, list(ctx.managers)),        # V5: public, all four
             "trade_deadline": lambda: _trade_deadline(),                             # T2: into league
             "trade_ideas": lambda: trade_ideas_part(ctx),                            # V3: public, every team's
             "bets": lambda: _bets_part(ctx),                                         # BT1: the Worker's markets
             "player_news": lambda: player_news_part(),                               # GM6
             "ledger_recheck": lambda: recheck_part(ctx)}                             # GM6: private, per manager
    for k, fn in parts.items():
        try:
            snap[k] = fn()
        except Exception as e:                       # noqa: BLE001 -- named, never a silent gap
            snap["missing"][k] = f"{type(e).__name__}: {str(e)[:200]}"
    for k in ("calendar", "slots", "trade_deadline"):    # league facts: they live under league
        if k in snap:
            v = snap.pop(k)
            if k == "calendar":
                snap["league"]["weeks"] = v["weeks"]
                snap["league"]["stages"] = v["stages"]
            elif k == "trade_deadline":
                snap["league"]["trade_deadline"] = v
            else:
                snap["league"]["slots"] = v
    budget(snap)
    snap["seconds"] = round(time.perf_counter() - t0, 2)
    size = len(dumps(snap))
    if size > MAX_CHARS:
        raise SnapshotError(f"the snapshot is {size:,} characters, over {MAX_CHARS:,}: trim a part first")
    core = core_chars(snap)
    snap["chars"] = size
    snap["core_chars"] = core
    return snap


def _bets_part(ctx) -> dict:
    """BT1: the markets the GM Worker prices bets from (bets.markets_part: this week's lines, the
    season markets, today's first tip, the cap). The Worker takes it out of the snapshot before the
    GM's prompt is built (its own KV key), so the model never quotes a price the Worker owns."""
    from . import bets
    return bets.markets_part(ctx)


def recheck_part(ctx) -> dict:
    """GM6: {"as_of", "by_manager": {manager: [card]}} (move_ledger.recheck_cards on this run's world, rows and
    states). The Worker keeps it out of every prompt but the manager's own."""
    from . import move_ledger as ml
    return {"as_of": ctx.now.isoformat(timespec="seconds"),
            "by_manager": ml.recheck_cards(ctx.world, ctx.rows, ctx.states)}


def player_news_part(cfg: dict = None) -> dict:
    """GM6: {"trusted_domains", "fresh_hours"} from config injury_drafts (AF2's list, IF1's hours): the GM's news
    search trusts what the injury drafter trusts. A missing key raises (named in "missing": the search is off)."""
    if cfg is None:
        from .data_loader import _LEAGUE_CONFIG as cfg
    c = cfg["injury_drafts"]
    doms, hrs = c["trusted_domains"], c["fresh_hours"]
    if not isinstance(doms, list) or not doms or not all(isinstance(d, str) and d for d in doms):
        raise SnapshotError("injury_drafts.trusted_domains must be a list of domains")
    if isinstance(hrs, bool) or not isinstance(hrs, (int, float)) or hrs <= 0:
        raise SnapshotError("injury_drafts.fresh_hours must be over 0")
    return {"trusted_domains": list(doms), "fresh_hours": hrs}


def trade_ideas_part(ctx) -> dict:
    """V3: every team's trade ideas (public: Nick 12-10, decision 2), as they stand now (trade_ideas.current:
    an idea whose players moved is dropped). {"as_of", "note", "trades": {id: {"request", "teams", "summary",
    "why", "schedule_fit"}}, "teams": {manager: {"ideas": [id], "note"}}}. "summary" is G2's priced card as
    text (gm_trade.summary_text, from the first side's column); the GM talks one through and prices it with
    propose_trade, one of his 3 (Nick 12-10, decision 1). Nothing is re-priced here."""
    from . import trade_ideas as ti
    cur = ti.current(ti.read(ctx.base), **ti.live_now(ctx.base, ctx.now, ctx.data, list(ctx.managers)))
    trades, teams = {}, {}
    for m, t in (cur.get("teams") or {}).items():
        teams[m] = {"ideas": [x["id"] for x in t["ideas"]], "note": t.get("note")}
        for x in t["ideas"]:
            trades[x["id"]] = {"request": x["request"], "teams": [x["a"], x["b"]],
                               "summary": x["summary"][x["a"]], "why": [x["why"][x["a"]], x["why"][x["b"]]],
                               "schedule_fit": bool(x.get("schedule_fit")),
                               "priced_for": {k: (x["lines"][k] or {}).get("status") for k in (x["a"], x["b"])},
                               "value": x.get("value")}           # SG1: each side's gives/gets, points of value
    return {"as_of": cur.get("as_of"), "error": "the night's trade ideas couldn't be made" if cur.get("error")
            else None, "note": "Engine-made trade ideas that help both teams on at least one line (a week's win "
            "%, title odds, money, or next season: keepers and picks), where neither team gives far more value "
            "than it gets (value: this season's points over the best free agent, plus next season's keepers and "
            "picks as a season's points; each trade's value has both sides' gives and gets), priced nightly with "
            "the GM's own trade pricing. Public: every GM sees every team's.", "trades": trades, "teams": teams}


def _trade_deadline() -> str:
    """T2: the trade deadline (config yahoo_settings.trade_deadline, move_ledger's reader; missing raises and is
    named in "missing"): the GM Worker sends and accepts no trade offer after it."""
    from . import move_ledger
    return move_ledger.trade_deadline().isoformat()


def team_status_part(base, managers) -> dict:
    """V5: every manager's team status (public: Nick 12-08, decision 1) and what each status does to
    Advice, in the config's own words (team_status.advice_line). {"teams": {manager: {"status", "label",
    "set", "since", "day"}}, "advice": {status: line}}."""
    from . import team_status as ts
    return {"teams": ts.current(base, managers),
            "advice": {s: ts.advice_line(s) for s in ts.STATUSES}}


def ledger_mark(base) -> dict:
    """GM4: {"last_entry": the ledger's newest entry id (0 with none), "gm_receipts": the GM receipt codes
    it holds}: the Worker keeps a receipt in every GM's pending list until a snapshot carries it."""
    from . import move_ledger as ml
    ents = ml.entries(ml.read_rows(base))
    return {"last_entry": max((e["id"] for e in ents), default=0),
            "gm_receipts": [e["gm"] for e in ents if e.get("gm")]}


def _slots(managers) -> dict:
    from .hub_v2.data import team_slots
    return team_slots(managers=managers)


def budget(snap: dict, limit: int = None) -> Optional[int]:
    """GT1: over BUDGET_CHARS, the free agents past FA_CORE_N leave the core
    (the data pack's market section carries the whole list: gm_pack) and the
    snapshot says so. Returns how many moved (None when nothing did)."""
    limit = BUDGET_CHARS if limit is None else limit
    fa = snap.get("free_agents")
    if not isinstance(fa, list) or len(fa) <= FA_CORE_N or len(dumps(snap)) <= limit:
        return None
    moved = len(fa) - FA_CORE_N
    snap["free_agents"] = fa[:FA_CORE_N]
    snap["free_agents_more"] = fa[FA_CORE_N:]       # the Worker keeps these out of the prompt (a lookup)
    snap["free_agents_note"] = (f"the top {FA_CORE_N} by projected FPPG; {moved} more are a lookup "
                                "(free_agents), kept out of this core for its size")
    return moved


def core_chars(snap: dict) -> int:
    """The characters the GM's cached core costs: the snapshot without what
    the Worker keeps out of the prompt (free_agents_more; GM6: ledger_recheck)."""
    return len(dumps({k: v for k, v in snap.items() if k not in ("free_agents_more", "ledger_recheck")}))


def dumps(snap: dict) -> str:
    return json.dumps(snap, default=str, ensure_ascii=False, separators=(",", ":"))


def build_live(base_path=".", now: datetime = None, hub_state=None) -> dict:
    from . import gm_context
    return build(gm_context.load(base_path, now), hub_state)


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *a, **k):
        return None                                   # a 30x becomes an HTTPError, said below


def push(snap: dict, url: str, token: str, timeout: float = 30.0) -> dict:
    """POST the snapshot to the Worker (<url>/snapshot, the upload token as a
    bearer token). Returns the Worker's JSON answer; RAISES SnapshotError on
    any failure, with the status and the Worker's own words."""
    return _post("/snapshot", dumps(snap), url, token, timeout)


def journal_payload(base_path=".", now: datetime = None) -> dict:
    """GM5: {"schema", "manager", "lines", "built_at"}: the commissioner's journal entries as the file writes
    them (gm_journal.line), newest first. G3c: plus "queue": {"lines", "built_at"}, his queued window moves
    (move_ledger.queue_view), which the Worker keeps under their own key for his block only. The manager is the league config's commissioner. RAISES
    SnapshotError, never with the journal's text (a bad line is named by its number only)."""
    import re
    from . import gm_journal as gj
    from .data_loader import COMMISSIONER
    if not COMMISSIONER:
        raise SnapshotError("the league config names no commissioner")
    try:
        es = gj.read(base_path)
        lines = [gj.line(e) for e in sorted(es, key=gj.order, reverse=True)]
    except Exception as e:                           # noqa: BLE001 -- its message can quote the line
        n = re.search(r"line (\d+)", str(e))
        raise SnapshotError(f"{gj.JOURNAL.as_posix()} can't be read ({type(e).__name__}"
                            + (f", line {n[1]}" if n else "") + ")") from None
    if now is None:
        from .league_clock import league_now
        now = league_now()
    # G3c: his queued window moves ride with his journal, to their own KV key (his block only)
    from . import move_ledger as ml
    try:
        queue = ml.queue_view(ml.read_rows(base_path), now)
    except Exception as e:                           # noqa: BLE001 -- never the queue's text
        raise SnapshotError(f"{ml.LEDGER_FILE.as_posix()}'s queue can't be read ({type(e).__name__})") from None
    built = now.isoformat(timespec="seconds")
    return {"schema": 1, "manager": COMMISSIONER, "lines": lines, "built_at": built,
            "queue": {"lines": queue, "built_at": built}}


def push_journal(payload: dict, url: str, token: str, timeout: float = 30.0) -> dict:
    """GM5: POST the journal to the Worker's /journal (the upload token), never /snapshot."""
    return _post("/journal", json.dumps(payload, ensure_ascii=False, separators=(",", ":")), url, token, timeout)


def _post(path: str, text: str, url: str, token: str, timeout: float) -> dict:
    if not url or not token:
        raise SnapshotError("no Worker URL or upload token")
    if not url.startswith("https://"):
        raise SnapshotError("the Worker URL must start with https:// (the token would go out unencrypted)")
    body = text.encode("utf-8")
    req = urllib.request.Request(url.rstrip("/") + path, data=body, method="POST",
                                 headers={"Content-Type": "application/json", "User-Agent": USER_AGENT,
                                          "Authorization": f"Bearer {token}"})
    opener = urllib.request.build_opener(_NoRedirect)    # never follow a redirect with the token
    try:
        with opener.open(req, timeout=timeout) as r:
            return json.loads(r.read().decode("utf-8") or "{}")
    except urllib.error.HTTPError as e:
        said = e.read().decode("utf-8", "replace")[:300]
        raise SnapshotError(f"the Worker answered {e.code}: {said}") from None
    except (urllib.error.URLError, TimeoutError, OSError) as e:
        raise SnapshotError(f"could not reach the Worker: {e}") from None
