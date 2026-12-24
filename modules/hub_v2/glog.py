"""
hub_v2/glog.py -- PC2 (claude/HANDOFF_PC2_PLAYER_CARD_REWORK_2026-12-09.md):
the player card's game log, its seasons (the points-by-game dropdown and the
career calendar), the career table and every remaining week of the schedule.
ENGINE SIDE: build() makes the data with the payload (hub_state, where the
inputs live; it rides in the side file under v2.players); the *_view
functions make the card's strings (card.view calls them); page_players
prints them. No number is made in the page.

THE GAME LOG (s.2): every game of his team this season through the last
finished day, newest first, for every player the actuals cache tracks.
  - a day he played (player_actuals: games 1): FP (the cache's points, the
    one FPPG everywhere), vs proj (s.3), MIN (min_days), the league's eleven
    counts (cat_days: PTS REB AST STL BLK TO 3PM, FG m-a, FT m-a) and Start.
  - a team game he missed: one row, its reason (reason_of):
        a Yahoo tag that day (the tag record before the day's first tip, else
            the day's last): "Out · <Yahoo's note> (<tag>)", "Out (<tag>)";
        else an injury entry covering the day (the overrides as at that day,
            override_history.as_of): "Out (injury entry)";
        else a rest entry live that day whose night it is (b2b: the second
            night of his team's back-to-back; 1 in N: any night): "Rest";
        else "Did not play". Never a reason nobody recorded.
  - "his team" on a day: the projection log's team that day (a "day" row,
    else his week's capture: projection_log.team_on), else his team now.
  - Start: "s" when his league manager started him that day (PLAYERLOG
    started), "b" when rostered and benched (an IL slot included), "" when
    not rostered that day.
  - FP IDENTITY: the counts x the league's values equal the day's FP, except
    on a day player_actuals holds a stat correction for (cat_corrections:
    the counts score Yahoo's corrected total; the FP shown stays the cache's,
    the season's sum). A test checks every tracked player's every game.
  - not tracked: no log; the card says so.

VS PROJ (s.3): FP minus the projection_log reader's projection for that
game ("day": the night's; "week": that week's capture); none recorded, a dash.

THE SEASONS (s.4, s.5): this season from the game log's rows; each past season
from data/historical/NBA_GAMELOGS.json (nba_gamelogs), scored at TODAY's
league values. A season: its games in order [iso, opp, FP or None (missed),
reason], his team(s), and this season's remaining team games (the calendar's
grey). The chart and the calendar read the same list, so they always agree.

THE CAREER TABLE (s.5): per season Team (TOT and the teams when traded), GP,
MIN a game, FPPG (the season's list), NBA rank (his FPPG among every NBA
player with at least RANK_MIN_GP games that season, NBA_SEASONS.json at
today's values; "—" this season and under the minimum) and In this league
(the card's ownership timeline and drafts, with each stint's drop from the
logs: stints()).

THE SCHEDULE (s.6): every fantasy week from this one to the season's last,
from the stored NBA schedule BY TEAM (one copy: "teams"), each week labeled
from config postseason_format (Semis, Final, Cup).
"""

from __future__ import annotations

import time
from datetime import date, datetime, timedelta
from typing import Callable, Dict, List, Optional

from .text import day_text, span_text, num1

DASH = "—"
NDASH = "–"
MINUS = "−"
DOT = "·"
CHECK = "✓"
PER = 10                                   # the game log: rows a page (hub_v2/pager)
RANK_MIN_GP = 20                           # NBA rank: games-played minimum
BANDS = (20.0, 35.0)                       # the calendar's shades: under 20, 20-35, 35 and up (fixed)
SHOW = ("PTS", "REB", "AST", "ST", "BLK", "TO", "3PTM")      # the log's count columns, in order
ROUND_LABEL = {"Semifinals": "Semis", "Final": "Final"}      # config playoffs round name -> the week's label
NOT_TRACKED = "No game log: he isn't one of the players the hub tracks."
LAG = "His game log fills in after tonight's stats fetch."
LOG_ERR = "The game log couldn't update on this run."
WEEKS_ERR = "The schedule couldn't update on this run."


class GlogError(RuntimeError):
    """A game-log input is missing or inconsistent; named."""


def _iso(d) -> str:
    return d.isoformat() if isinstance(d, date) else str(d)[:10]


# =============================================================================
# the missed games' reasons
# =============================================================================

class Reasons:
    """reason_of(name, iso, team_dates) for a missed game (the module
    docstring's order). tags: {iso: ({name: tag}, {name: note})} (PlayerIndex
    maps); entries_on(iso) -> [injury entries as at that day] or None (not
    knowable); rest: [{"player", "kind", "from", "to"}] (to None: still live);
    week_of(iso) -> week or None."""

    def __init__(self, tags: Dict[str, tuple], entries_on: Callable, rest: List[dict], week_of: Callable):
        from ..data_loader import PlayerIndex
        self.tags = tags
        self.entries_on = entries_on
        self.week_of = week_of
        self.rest = PlayerIndex()
        for r in rest:
            k = self.rest.canonical(r["player"])
            if k is None:
                self.rest[r["player"]] = [r]
            else:
                dict.__getitem__(self.rest, k).append(r)
        self._ent: Dict[str, object] = {}

    def _entry(self, name: str, iso: str) -> bool:
        from ..data_loader import PlayerIndex
        if iso not in self._ent:
            es = self.entries_on(iso)
            self._ent[iso] = None if es is None else PlayerIndex({str(e.get("player_name")): e for e in es})
        ix = self._ent[iso]
        e = None if ix is None else ix.get(name)
        if e is None:
            return False
        w = self.week_of(iso)
        if w is None or int(w) not in [int(x) for x in (e.get("out_weeks") or [])]:
            return False
        rd = e.get("return_date")
        return not (rd and iso >= str(rd)[:10])

    def _rest(self, name: str, iso: str, team_dates) -> bool:
        for r in self.rest.get(name) or []:
            if r["from"] > iso or (r["to"] is not None and r["to"] <= iso):
                continue
            if r["kind"] == "b2b":
                prev = (date.fromisoformat(iso) - timedelta(days=1)).isoformat()
                if prev in team_dates:
                    return True
            else:
                return True
        return False

    def reason_of(self, name: str, iso: str, team_dates) -> str:
        t = self.tags.get(iso)
        if t is not None:
            tag = t[0].get(name)
            if tag and str(tag).upper() != "HEALTHY":
                note = str(t[1].get(name) or "").strip()
                if note:
                    return f"Out {DOT} {note[:1].lower() + note[1:]} ({tag})"
                return f"Out ({tag})"
        if self._entry(name, iso):
            return "Out (injury entry)"
        if self._rest(name, iso, team_dates):
            return "Rest"
        return "Did not play"


def tag_days(records: List[dict], first_tip: Callable) -> Dict[str, tuple]:
    """{iso: ({name: tag}, {name: Yahoo's note})} from the tag records: each
    league day's last record taken before its first tip, else its last."""
    from ..data_loader import PlayerIndex
    by: Dict[str, list] = {}
    for r in records:
        by.setdefault(str(r["league_day"])[:10], []).append(r)
    out = {}
    for iso, rs in by.items():
        rs = sorted(rs, key=lambda r: str(r["taken_at"]))
        ft = first_tip(date.fromisoformat(iso))
        pre = [r for r in rs if ft is None or datetime.fromisoformat(str(r["taken_at"])) < ft]
        r = (pre or rs)[-1]
        t = r["tags"]
        tags = dict(t.get("free_agents") or {})
        tags.update(t.get("rostered") or {})
        notes = {n: (v or {}).get("injury_note") for n, v in (t.get("notes") or {}).items()}
        out[iso] = (PlayerIndex(tags), PlayerIndex(notes))
    return out


def rest_spans(history: List[dict], current: dict) -> List[dict]:
    """[{"player", "kind", "from", "to"}]: each rest entry's live span, from
    the override history's "rest" / "rest-remove" rows, and the file's live
    entries (an entry with no row: from its set_at)."""
    spans, open_ = [], {}
    for r in history:
        a = r.get("action")
        if a == "rest":
            prev = open_.pop(r["player"], None)
            if prev is not None:
                prev["to"] = str(r["at"])[:10]
            sp = {"player": r["player"], "kind": (r.get("after") or {}).get("kind") or "", "from": str(r["at"])[:10],
                  "to": None}
            spans.append(sp)
            open_[r["player"]] = sp
        elif a == "rest-remove":
            sp = open_.pop(r["player"], None)
            if sp is not None:
                sp["to"] = str(r["at"])[:10]
    for e in (current or {}).get("rest") or []:
        n = e.get("player_name")
        if n and n not in open_ and e.get("set_at"):
            spans.append({"player": n, "kind": e.get("kind") or "", "from": str(e["set_at"])[:10], "to": None})
    return spans


# =============================================================================
# the game log
# =============================================================================

def started_days(playerlog) -> Dict[str, Dict[str, bool]]:
    """{name: {iso: started}} from PLAYERLOG (the league's rostered days)."""
    from ..data_loader import PlayerIndex
    out = PlayerIndex()
    if playerlog is None or len(playerlog) == 0:
        return out
    for n, d, s in zip(playerlog["player_name"], playerlog["date"], playerlog["started"]):
        k = out.canonical(str(n))
        if k is None:
            out[str(n)] = {}
            k = str(n)
        dict.__getitem__(out, k)[str(d)[:10]] = bool(s)
    return out


def team_day(projix, name: str, iso: str, week: Optional[int], team_now: Optional[str],
             team_dates: Dict[str, set]) -> tuple:
    """(his NBA team on iso, whether it had a game then): the projection log's team that day, else his team now."""
    from .. import projection_log as PL
    team = PL.team_on(projix, name, iso, week) or team_now or ""
    return team, iso in (team_dates.get(team) or set())


class Missed:
    """B8: the "Missed" columns (Team > Roster, Players), by the game log's own rule (team_day): the games of the
    team he was on that day, so a trade never makes his new team's earlier games his. days() -> [iso, ...]."""

    def __init__(self, projix, wk_dates: dict, team_dates: dict, first: date, through: date):
        self.projix = projix
        self.team_dates = {t: {_iso(d) for d in ds} for t, ds in team_dates.items()}
        self.week = {_iso(d): int(w) for w, ds in wk_dates.items() for d in ds}
        self.span = [(first + timedelta(days=i)).isoformat() for i in range((through - first).days + 1)]

    @classmethod
    def read(cls, base, wk_dates: dict, team_dates: dict, first: date, through: date) -> "Missed":
        from .. import projection_log as PL
        return cls(PL.Index(PL.read(base)), wk_dates, team_dates, first, through)

    def days(self, name: str, played, team_now: Optional[str]) -> List[str]:
        return [iso for iso in self.span if iso not in played
                and team_day(self.projix, name, iso, self.week.get(iso), team_now, self.team_dates)[1]]


def game_log(rec: dict, name: str, *, first: date, through: date, team_now: Optional[str],
             team_dates: Dict[str, set], opp_of: Dict[str, Dict[str, str]], week_of: Callable,
             projix, started: Dict[str, bool], reasons: Reasons) -> List[list]:
    """His rows, OLDEST first: [iso, team, opp, fp|None, proj|None, kind
    ("day"/"week"/""), min|None, counts|None, start ("s"/"b"/""), why ("" or
    the missed game's reason)]."""
    from .. import projection_log as PL
    days, cats, mins = rec["days"], rec.get("cat_days") or {}, rec.get("min_days") or {}
    out = []
    d = first
    while d <= through:
        iso = d.isoformat()
        w = week_of(iso)
        team, had_game = team_day(projix, name, iso, w, team_now, team_dates)
        tds = team_dates.get(team) or set()
        pts, games = (days.get(iso) or [0.0, 0])
        played = int(games) == 1
        if played or had_game:
            opp = (opp_of.get(team) or {}).get(iso) or ""
            st = started.get(iso)
            start = "" if st is None else ("s" if st else "b")
            if played:
                pj = PL.game_projection(projix, name, iso, w)
                out.append([iso, team, opp, float(pts), None if pj is None else pj["proj"],
                            "" if pj is None else pj["kind"], mins.get(iso), cats.get(iso), start, ""])
            else:
                out.append([iso, team, opp, None, None, "", None, None, start,
                            reasons.reason_of(name, iso, tds)])
        d += timedelta(days=1)
    return out


# =============================================================================
# the seasons, the table, the league's stints
# =============================================================================

def past_seasons(blob: Optional[dict], name: str, values: Dict[str, float]) -> List[dict]:
    """[{"s", "teams", "g": [[iso, opp, fp|None, reason or ""]], "min": [minutes played]}]
    oldest first, from NBA_GAMELOGS.json (scored at today's values)."""
    from .. import nba_gamelogs as G
    if not blob:
        return []
    bid = G.index(blob).get(name)
    if bid is None:
        return []
    stats = blob["stats"]
    out = []
    for s in sorted(blob["players"][bid]["seasons"]):
        games = blob["players"][bid]["seasons"][s]
        teams = list(dict.fromkeys(g[1] for g in games))
        out.append({"s": s, "teams": teams,
                    "g": [[g[0], g[2], None if g[3] is None else G.game_fp(g[3], stats, values), g[5] or ""]
                          for g in games],
                    "min": [g[4] for g in games if g[3] is not None and g[4] is not None]})
    return out


def this_season(season: str, log: List[list], future: List[list]) -> dict:
    """The season's entry from his game log (oldest first) and his team's
    remaining games ([[iso, opp]]: the calendar's grey)."""
    return {"s": season, "teams": list(dict.fromkeys(r[1] for r in log if r[1])),
            "g": [[r[0], r[2], r[3], r[9]] for r in log], "min": [r[6] for r in log if r[3] is not None and r[6] is not None],
            "future": [[iso, opp] for iso, opp in future]}


def nba_ranks(blob: dict, values: Dict[str, float], min_gp: int = RANK_MIN_GP) -> Dict[str, dict]:
    """{season: {"of": players ranked, "rank": PlayerIndex {name: rank}}} from
    NBA_SEASONS.json at today's values: every player with min_gp games."""
    from ..data_loader import PlayerIndex
    out = {}
    by: Dict[str, list] = {}
    for pid, p in (blob.get("players") or {}).items():
        for s, e in p["seasons"].items():
            gp = int(e.get("gp") or 0)
            if gp >= min_gp:
                fp = sum(e["stats"][k] * values[k] for k in values)
                by.setdefault(s, []).append((fp / gp, p["name"]))
    for s, rows in by.items():
        rows.sort(key=lambda x: -x[0])
        rk = PlayerIndex()
        for i, (v, n) in enumerate(rows):
            r = 1 + sum(1 for w, _n in rows[:i] if w > v)
            if rk.canonical(n) is None:
                rk[n] = r
        out[s] = {"of": len(rows), "rank": rk}
    return out


def stints(hist_rows: List[dict], cur_rows: List[dict], season_now: str, rostered_now: Optional[str],
           season_last: Dict[str, str]) -> Dict[str, list]:
    """{season: [[manager, dropped]]} -- his league stints in order, built as
    the card's ownership timeline builds them (a run of days with one
    manager), each marked dropped when it ended without a trade to the next
    manager... the trade is the timeline's to say, so here: dropped when the
    stint is not the season's last (the view checks the next stint's way in),
    or it is the last and ended before the season's last logged day (this
    season: when he is on no roster now)."""
    by: Dict[str, list] = {}
    for g in sorted(hist_rows, key=lambda r: str(r["date"])):
        sk, m = str(g.get("season_key") or ""), g.get("manager") or ""
        if not sk or not m:
            continue
        st = by.setdefault(sk, [])
        if st and st[-1][0] == m:
            st[-1][2] = str(g["date"])[:10]
        else:
            st.append([m, str(g["date"])[:10], str(g["date"])[:10]])
    for g in sorted(cur_rows, key=lambda r: str(r["date"])):
        m = g.get("manager") or ""
        if not m:
            continue
        st = by.setdefault(season_now, [])
        if st and st[-1][0] == m:
            st[-1][2] = str(g["date"])[:10]
        else:
            st.append([m, str(g["date"])[:10], str(g["date"])[:10]])
    if rostered_now:
        st = by.setdefault(season_now, [])
        if not st or st[-1][0] != rostered_now:
            st.append([rostered_now, None, None])
    out = {}
    for sk, st in by.items():
        rows = []
        for i, (m, _a, b) in enumerate(st):
            if i < len(st) - 1:
                rows.append([m, "next"])                    # the view: dropped unless the next came by trade
            elif sk == season_now:
                rows.append([m, not rostered_now])
            else:
                rows.append([m, bool(b and season_last.get(sk) and b < season_last[sk])])
        out[sk] = rows
    return out


def owner_days(hist_rows: List[dict], cur_rows: List[dict]) -> Dict[str, str]:
    """{day: manager} -- whose roster he was on, each logged day (CC1: the career calendar's
    owners). A day with no row is nobody's: never filled in from the days around it."""
    return {str(g["date"])[:10]: str(g["manager"]) for g in list(hist_rows) + list(cur_rows) if g.get("manager")}


# =============================================================================
# the schedule: every remaining week
# =============================================================================

def week_labels(weeks: List[int], stages: dict) -> Dict[int, str]:
    """{week: "Semis" | "Final" | "Cup" | ""} from config postseason_format.
    An unknown playoffs round name RAISES (the label would be a guess)."""
    out = {int(w): "" for w in weeks}
    for rd in (stages.get("playoffs") or {}).get("rounds") or []:
        if rd["name"] not in ROUND_LABEL:
            if rd["name"] == "Third Place":
                continue                       # the same weeks as the final
            raise GlogError(f"config postseason_format's playoffs round {rd['name']!r} has no label here")
        for w in range(int(rd["weeks"][0]), int(rd["weeks"][1]) + 1):
            if w in out:
                out[w] = ROUND_LABEL[rd["name"]]
    cw = (stages.get("cup") or {}).get("weeks")
    if cw:
        for w in range(int(cw[0]), int(cw[1]) + 1):
            if w in out:
                out[w] = "Cup"
    return out


def weeks_block(week: int, wk_dates: Dict[int, list], team_dates: Dict[str, set], opp_of: Dict[str, Dict[str, str]],
                stages: dict, today: date) -> dict:
    """{"weeks": [{"w", "label", "days": [iso]}], "teams": {team: {iso: opp}}
    (every game from the day before this week to the season's last: one copy
    per NBA team), "today"}."""
    ws = sorted(int(w) for w in wk_dates if int(w) >= int(week))
    labels = week_labels(ws, stages)
    first = min(wk_dates[ws[0]]) - timedelta(days=1)
    last = max(wk_dates[ws[-1]])
    teams = {}
    for t, ds in team_dates.items():
        row = {}
        for d in sorted(ds):
            dd = d if isinstance(d, date) else date.fromisoformat(str(d)[:10])
            if first <= dd <= last:
                row[dd.isoformat()] = (opp_of.get(t) or {}).get(dd.isoformat()) or "TBD"
        teams[t] = row
    return {"weeks": [{"w": w, "label": labels[w], "days": [_iso(d) for d in wk_dates[w]]} for w in ws],
            "teams": teams, "today": today.isoformat()}


# =============================================================================
# build (the payload's side file: v2.players.card_log / card_weeks)
# =============================================================================

def build(entries: List[dict], *, actuals: dict, through: date, season: str, team_dates: Dict[str, set],
          opp_of: Dict[str, Dict[str, str]], week_of: Callable, projix, started, reasons: Reasons,
          gamelogs: Optional[dict], nba_seasons: Optional[dict], values: Dict[str, float],
          hist_rows: List[dict], cur_rows: List[dict], season_last: Dict[str, str]) -> dict:
    """{"cards": {key: {"log": rows NEWEST first or None, "seasons": [...],
    "table_ranks": {season: [rank, of] or None}, "stints": {season: ...},
    "team": his team now}}, "through", "season", "bands", "rank_min_gp"}.
    entries: [{"key", "name", "kind", "m", "nba"}] (the Players rows)."""
    from .. import player_actuals as pa
    from ..data_loader import PlayerIndex
    first = date.fromisoformat(actuals["first_day"])
    ranks = nba_ranks(nba_seasons or {}, values)
    hist_by = PlayerIndex()
    for r in hist_rows:
        k = hist_by.canonical(r["player_name"])
        if k is None:
            hist_by[r["player_name"]] = [r]
        else:
            dict.__getitem__(hist_by, k).append(r)
    cur_by = PlayerIndex()
    for r in cur_rows:
        k = cur_by.canonical(r["player_name"])
        if k is None:
            cur_by[r["player_name"]] = [r]
        else:
            dict.__getitem__(cur_by, k).append(r)
    cards = {}
    for e in entries:
        key, name = e.get("key"), e["name"]
        if not key:
            continue
        team_now = e.get("nba") if e.get("nba") not in (None, "", DASH) else None
        rec = pa.find_record(actuals, name)
        log, lag = None, False
        if rec is not None and any((first + timedelta(days=i)).isoformat() not in rec["days"]
                                   for i in range((through - first).days + 1)):
            rec, lag = None, True                # a gap in the cache is not a missed game (card_lines' rule)
        if rec is not None:
            log = game_log(rec, name, first=first, through=through, team_now=team_now, team_dates=team_dates,
                           opp_of=opp_of, week_of=week_of, projix=projix, started=started.get(name) or {},
                           reasons=reasons)
        future = []
        if team_now:
            for d in sorted(team_dates.get(team_now) or ()):
                iso = _iso(d)
                if iso > through.isoformat():
                    future.append([iso, (opp_of.get(team_now) or {}).get(iso) or "TBD"])
        seasons = past_seasons(gamelogs, name, values)
        if log is not None:
            seasons.append(this_season(season, log, future))
        tr = {}
        for s in [x["s"] for x in seasons]:
            rk = ranks.get(s)
            got = None if rk is None else rk["rank"].get(name)
            tr[s] = None if got is None else [int(got), int(rk["of"])]
        st = stints(hist_by.get(name) or [], cur_by.get(name) or [], season,
                    e.get("m") if e.get("kind") == "rostered" else None, season_last)
        cards[key] = {"log": None if log is None else list(reversed(log)), "lag": lag, "seasons": seasons,
                      "ranks": tr, "stints": st, "team": team_now or "",
                      "owners": owner_days(hist_by.get(name) or [], cur_by.get(name) or [])}
    return {"cards": cards, "through": through.isoformat(), "season": season, "bands": list(BANDS),
            "rank_min_gp": RANK_MIN_GP, "order": list(actuals["cats"]["order"]), "error": None}


def soft(base, payload: dict, ctx: dict, echo=print) -> None:
    """hub_state's step: v2.players.card_log and card_weeks, each soft on its
    own (a failure is its "error": the cards say they couldn't update, the
    hub goes on). ctx: {"data", "actuals", "yesterday", "av", "ranges",
    "today", "week", "wk_dates", "opp_of"}."""
    v2 = payload["v2"]
    pl = v2["players"]
    t0 = time.perf_counter()
    try:
        pl["card_log"] = build_from(base, payload, ctx)
    except Exception as e:                       # noqa: BLE001 -- the card's tabs fail softly
        err = f"{type(e).__name__}: {e}".splitlines()[0][:400]
        pl["card_log"] = {"cards": {}, "error": err}
        echo(f"THE CARDS' GAME LOG FAILED (the hub goes on): {err}")
    pl["card_log"]["seconds"] = round(time.perf_counter() - t0, 2)
    t1 = time.perf_counter()
    try:
        from ..data_loader import league_rule
        src = ctx["ranges"]
        pl["card_weeks"] = weeks_block(src.week, src.wk_dates, src.av.team_dates, ctx["opp_of"],
                                       league_rule("postseason_format", "stages"), ctx["today"])
        pl["card_weeks"]["error"] = None
    except Exception as e:                       # noqa: BLE001
        err = f"{type(e).__name__}: {e}".splitlines()[0][:400]
        pl["card_weeks"] = {"weeks": [], "teams": {}, "error": err}
        echo(f"THE CARDS' SCHEDULE WEEKS FAILED (the hub goes on): {err}")
    pl["card_weeks"]["seconds"] = round(time.perf_counter() - t1, 2)


def build_from(base, payload: dict, ctx: dict) -> dict:
    """build() from the folder's own files (the real run)."""
    import json
    from pathlib import Path
    from .. import projection_log as PL, nba_gamelogs as G, tag_records, override_history as OH, price_lock
    from ..data_loader import CURRENT_SEASON
    from .pcard import entries_of
    data = ctx["data"]
    actuals = ctx["actuals"]
    src = ctx["ranges"]
    weeks = {int(w): [_iso(d) for d in ds] for w, ds in src.wk_dates.items()}

    def week_of(iso):
        for w, ds in weeks.items():
            if ds and ds[0] <= iso <= ds[-1]:
                return w
        return None
    try:
        projix = PL.Index(PL.read(base))
    except PL.ProjectionLogError:
        raise
    tags = tag_days(tag_records.read(base), lambda d: price_lock.first_tip(d, data.nba_schedule))
    blob_now = json.loads((Path(base) / "config" / "INJURY_OVERRIDES.json").read_text(encoding="utf-8"))
    hist = OH.read(base)

    def entries_on(iso):
        ft = price_lock.first_tip(date.fromisoformat(iso), data.nba_schedule)
        if ft is None:
            return None
        try:
            return list((OH.as_of(blob_now, hist, ft)[0] or {}).get("players") or [])
        except OH.OverrideHistoryError:
            return None                          # the file and its history disagree that day: not knowable
    reasons = Reasons(tags, entries_on, rest_spans(hist, blob_now), week_of)
    from .. import nba_seasons as ns
    values = ns.stat_values(base)
    hp = Path(base) / "data" / "historical" / "HISTORICAL_PLAYERLOG.json"
    hist_rows = json.loads(hp.read_text(encoding="utf-8")) if hp.is_file() else []
    season_last = {}
    for r in hist_rows:
        sk = str(r.get("season_key") or "")
        d = str(r.get("date") or "")[:10]
        if sk and d > season_last.get(sk, ""):
            season_last[sk] = d
    pl = data.playerlog
    cur_rows = [] if pl is None or len(pl) == 0 else [
        {"player_name": str(n), "date": str(d)[:10], "manager": str(m)}
        for n, d, m in zip(pl["player_name"], pl["date"], pl["manager"])]
    nsb = None
    nsp = Path(base) / ns.RELPATH
    if nsp.is_file():
        nsb = json.loads(nsp.read_text(encoding="utf-8"))
    return build(entries_of(payload["v2"]["players"]["rows"]), actuals=actuals, through=ctx["yesterday"], season=CURRENT_SEASON,
                 team_dates={t: {_iso(d) for d in ds} for t, ds in src.av.team_dates.items()},
                 opp_of=ctx["opp_of"], week_of=week_of, projix=projix, started=started_days(pl),
                 reasons=reasons, gamelogs=G.load(base), nba_seasons=nsb, values=values,
                 hist_rows=hist_rows, cur_rows=cur_rows, season_last=season_last)


# =============================================================================
# the views (card.view calls them; strings only from here on)
# =============================================================================

def _day(iso: str) -> str:
    return day_text(date.fromisoformat(iso))                    # R4 (rule A.10): "Mon Dec 14"


def _signed1(x: float) -> str:
    return f"+{x:.1f}" if x > 0.05 else (f"{MINUS}{abs(x):.1f}" if x < -0.05 else "0.0")


def _when(iso: str, opp: str) -> str:
    o = opp or ""
    return _day(iso) + (f" at {o[1:]}" if o.startswith("@") else f" vs {o}" if o else "")


def log_view(cl: Optional[dict], order: List[str], error: str = "") -> dict:
    """The game log's strings: {"rows": [...], "pages", "note"}. order: the
    actuals' cats.order (the counts' order)."""
    if error:
        return {"rows": [], "pages": 0, "note": LOG_ERR}
    if cl is None or cl.get("log") is None:
        return {"rows": [], "pages": 0, "note": LAG if (cl or {}).get("lag") else NOT_TRACKED}
    ix = {k: i for i, k in enumerate(order)}
    rows = []
    for r in cl["log"]:
        iso, _team, opp, fp, pj, pk, mn, cats, st, why = r
        start = {"s": CHECK, "b": NDASH}.get(st, "")
        base = {"day": _day(iso), "opp": opp or DASH, "start": start}
        if fp is None:
            rows.append(dict(base, miss=why))
            continue
        vs, vdir, vw = DASH, "", False
        if pj is not None:
            dv = round(fp - pj, 1)
            vs, vdir, vw = _signed1(dv), ("up" if dv > 0.05 else "down" if dv < -0.05 else ""), pk == "week"
        c = cats or [None] * len(order)

        def n(k):
            v = c[ix[k]]
            return DASH if v is None else str(int(v))
        fg = DASH if c[ix["FGM"]] is None else f"{int(c[ix['FGM']])}-{int(c[ix['FGA']])}"
        ft = DASH if c[ix["FTM"]] is None else f"{int(c[ix['FTM']])}-{int(c[ix['FTA']])}"
        rows.append(dict(base, miss="", fp=f"{fp:.1f}", vs=vs, vdir=vdir, vw=vw,
                         min=DASH if mn is None else str(int(mn)), cats=[n(k) for k in SHOW], fg=fg, ft=ft))
    return {"rows": rows, "pages": max(1, -(-len(rows) // PER)) if rows else 0,
            "note": "" if rows else "No games for his team this season yet."}


def _band(fp: float) -> str:
    """The calendar cell's class: l (under BANDS[0]), m, h (BANDS[1] and up),
    on the points as the cell's label prints them (34.96 reads 35.0: h)."""
    v = float(f"{fp:.1f}")
    return "l" if v < BANDS[0] else ("m" if v < BANDS[1] else "h")


BAR_MIN = 1.5            # a played game at or under zero still shows (12-23: Knueppel's one game, -2.2)


def season_chart(sea: dict, avg_text: Optional[str] = None) -> dict:
    """One season's points-by-game: bars (played: height a share of the top),
    a short mark for each missed game, the average line (none when his average
    isn't over zero: there is no height to draw it at; the caption has it), the caption.
    avg_text: this season's FPPG as the card prints it (one FPPG everywhere)."""
    import math
    played = [g for g in sea["g"] if g[2] is not None]
    top = max([g[2] for g in played] + [1.0])
    top = 10.0 * math.ceil(top / 10.0)
    n = len(played)
    avg = (sum(g[2] for g in played) / n) if n else None
    if avg is not None and avg_text not in (None, DASH):
        avg = float(avg_text.replace(MINUS, "-"))
    bars = []
    for iso, opp, fp, why in sea["g"]:
        if fp is None:
            bars.append({"h": "0%", "miss": True, "label": f"{_when(iso, opp)}: missed ({why})" if why
                         else f"{_when(iso, opp)}: missed"})
        else:
            bars.append({"h": f"{max(100.0 * fp / top, BAR_MIN):.1f}%", "miss": False,
                         "label": f"{_when(iso, opp)}: {num1(fp)}"})
    best = max(played, key=lambda g: (g[2], g[0])) if played else None
    axis = []
    if sea["g"]:
        axis = [_day(sea["g"][0][0])] + ([f"Best {num1(best[2])} ({_day(best[0])})"] if best else []) \
            + [_day(sea["g"][-1][0])]
    avg_t = None if avg is None else num1(avg)
    return {"s": sea["s"], "bars": bars, "axis": axis,
            "avg": None if avg is None or avg <= 0 else {"y": f"{100.0 * avg / top:.1f}%", "t": f"avg {avg_t}"},
            "caption": f"{n} of {len(sea['g'])} games" + (f" {DOT} avg {avg_t}" if avg_t else ""),
            "aria": (f"Fantasy points in each of his {len(sea['g'])} team games of {sea['s']}: "
                     f"{n} played" + (f", averaging {avg_t}" if avg_t else "") + ".")}


CAL_OUT_MIN = 10                            # CC1: a shortcut for an absence of this many team games or more
CAL_OUT_SHOW = 4
CAL_HI = str(int(BANDS[1]))                 # the top shade's floor, as the "35+ games" tile says it
CAL_SIDE = 15                               # ... and the games he played before and after it


def cal_summary(games: List[list], career: Optional[float] = None) -> dict:
    """CC1: one stretch of the calendar in words -- games: [[iso, fp or None, owner or None]] in order.
    The page's script (page_players.JS, calSum) makes the same six tiles for any stretch a person
    picks; this one is the whole career, printed before he touches anything."""
    fps = [g[1] for g in games if g[1] is not None]
    run = longest = 0
    for g in games:
        run = run + 1 if g[1] is None else 0
        longest = max(longest, run)
    avg = sum(fps) / len(fps) if fps else None
    best = None
    for g in games:
        if g[1] is not None and (best is None or g[1] > best[1]):
            best = g
    hi = sum(1 for f in fps if _band(f) == "h")
    sub = ""
    if avg is not None and career is not None:
        d = f"{abs(avg - career):.1f}"                            # CV1: a gap that prints 0.0 has no sign
        sub = f"{'' if d == '0.0' else '+' if avg > career else MINUS}{d} vs career"
    own: Dict[str, list] = {}
    for g in games:
        if g[1] is not None and g[2]:
            own.setdefault(g[2], []).append(g[1])
    return {"tiles": [["FPPG", DASH if avg is None else f"{avg:.1f}", sub],
                      ["Played", str(len(fps)), f"of {len(games)} games"],
                      ["Missed", f"{100 * (len(games) - len(fps)) / len(games):.1f}%" if games else DASH, "of games"],
                      ["Best game", DASH if best is None else f"{best[1]:.1f}",
                       "" if best is None else _day_year(best[0])],
                      [CAL_HI + "+ games", f"{100 * hi / len(fps):.1f}%" if fps else DASH, "of games played"],
                      ["Longest out", str(longest), "game in a row" if longest == 1 else "games in a row"]],
            "owners": [[m, f"{len(v)} game{'' if len(v) == 1 else 's'} {DOT} {sum(v) / len(v):.1f} FPPG"]
                       for m, v in sorted(own.items(), key=lambda kv: (-len(kv[1]), kv[0]))]}


def _day_year(iso: str) -> str:
    d = date.fromisoformat(iso)
    return f"{d:%b} {d.day}, {d.year}"


def calendar_view(seasons: List[dict], owners: Optional[Dict[str, str]] = None,
                  fppg: Optional[Dict[str, str]] = None) -> dict:
    """One row a season, oldest at top; one cell a team game: its band
    (l / m / h), "x" missed or "f" this season's games to come; each row's
    aria text says the season in words (the cells are a picture: the season
    chart's bars carry every game for the keyboard)."""
    rows, flat, outs = [], [], []
    owners = owners or {}
    for sea in seasons:
        cells = []
        n = sum(1 for g in sea["g"] if g[2] is not None)
        for iso, opp, fp, why in sea["g"]:
            if fp is None:
                cells.append({"c": "x", "label": f"{_when(iso, opp)}: missed" + (f" ({why})" if why else "")})
            else:
                cells.append({"c": _band(fp), "label": f"{_when(iso, opp)}: {fp:.1f}"})
        fut = sea.get("future") or []
        for iso, opp in fut:
            cells.append({"c": "f", "label": f"{_when(iso, opp)}: to come"})
        d0 = date.fromisoformat(sea["g"][0][0]) if sea["g"] else None
        ms = sorted({owners[g[0]] for g in sea["g"] if g[0] in owners})
        nxt = [[g[0], g[2], owners.get(g[0])] for g in sea["g"]]
        i = 0
        while i < len(nxt):                       # CC1: the long absences, inside one season
            j = i
            while j < len(nxt) and nxt[j][1] is None:
                j += 1
            if j - i >= CAL_OUT_MIN:
                outs.append((j - i, len(flat) + i, len(flat) + j - 1, nxt[i][0]))
            i = max(j, i + 1)
        flat += nxt
        played = [g[2] for g in sea["g"] if g[2] is not None]
        own_avg = (fppg or {}).get(sea["s"])
        rows.append({"s": sea["s"], "cells": cells,
                     # CC1: the season's own two numbers, and what the page's script reads a stretch from
                     "fppg": (own_avg if own_avg not in (None, DASH) else
                              f"{sum(played) / len(played):.1f}" if played else DASH),
                     "miss": f"{100 * (len(sea['g']) - n) / len(sea['g']):.1f}%" if sea["g"] else DASH,
                     "d0": sea["g"][0][0] if sea["g"] else "",
                     "d": ",".join(str((date.fromisoformat(g[0]) - d0).days) for g in sea["g"]),
                     "v": ",".join("" if g[2] is None else f"{g[2]:.2f}" for g in sea["g"]),
                     "m": ",".join(ms),
                     "o": "".join(str(ms.index(owners[g[0]])) if g[0] in owners else "-" for g in sea["g"]),
                     "aria": f"{sea['s']}: played {n} of {len(sea['g'])} team games"
                             + (f", {len(fut)} to come" if fut else "")})
    lo, hi = (num1(b) for b in BANDS)                             # DEC1: one decimal
    N = len(flat)
    quick = [("Career", 0, N - 1)] if N else []
    if len(seasons) > 3:
        quick.append(("Last 3 seasons", N - sum(len(s["g"]) for s in seasons[-3:]), N - 1))
    quick += [(f"Last {k} games", N - k, N - 1) for k in (82, CAL_SIDE) if N > k]
    # CV1: an absence with no game on either side (a rookie who hasn't played) has nothing to compare
    on = [i for i, g in enumerate(flat) if g[1] is not None]
    outs = [x for x in outs if on and (on[0] < x[1] or on[-1] > x[2])]
    longest = sorted(sorted(outs, reverse=True)[:CAL_OUT_SHOW], key=lambda x: -x[1])
    return {"rows": rows, "quick": quick, "side": str(CAL_SIDE), "hi": CAL_HI, "sum": cal_summary(flat),
            "outs": [(f"{date.fromisoformat(iso):%b %Y} {DOT} {k} games", a, b) for k, a, b, iso in longest],
            "key": [("l", f"Under {lo}"), ("m", f"{lo}{NDASH}{hi}"), ("h", f"{hi}+"),
                                  ("x", "Missed"), ("f", "To come")]}


_HOW = {"draft": "drafted", "keeper": "kept", "trade": "traded", "waiver": "added"}


def league_phrases(card: dict, st: Dict[str, list]) -> Dict[str, str]:
    """{season: "In this league"} from the card's ownership timeline (how each
    stint began: the card builder's one rule) and draft history (the round,
    where the season's pick order is trusted), with each stint's drop from
    the logs (stints()). A stint that wasn't the season's last ended in a drop
    unless the next began by trade. When the logs' stints and the timeline
    disagree on the managers, the drops are left out (never guessed)."""
    drafts = {}
    for d in card.get("draft_history") or []:
        if d.get("pick_number") is not None and d.get("round"):
            drafts[(d["season"], d["manager"])] = int(d["round"])
    out = {}
    tl = {t["season"] for t in card.get("ownership_timeline") or []}
    for sk, mine in st.items():                  # a season the logs have and the card's timeline hasn't yet:
        if sk not in tl:                         # who, without how (nothing to say how; never guessed)
            out[sk] = " \u2192 ".join(m + (", dropped" if x is True else "") for m, x in mine)
    for t in card.get("ownership_timeline") or []:
        sk, evs = t["season"], t.get("events") or []
        mine = st.get(sk) or []
        aligned = [m for m, _x in mine] == [e["manager"] for e in evs]
        bits = []
        for i, e in enumerate(evs):
            how = _HOW.get(e.get("acquired_via") or "", e.get("acquired_via") or "")
            rd = drafts.get((sk, e["manager"])) if how in ("drafted", "kept") else None
            b = e["manager"] + (f", {how}" if how else "") + (f" R{rd}" if rd else "")    # E8: "" = nothing says how
            if aligned:
                flag = mine[i][1]
                if flag == "next":
                    flag = i + 1 < len(evs) and evs[i + 1].get("acquired_via") != "trade"
                if flag:
                    b += ", dropped"
            bits.append(b)
        out[sk] = " → ".join(bits)
    return out


def table_view(cl: dict, card: dict, season_now: str, gp_now: Optional[str], fppg_now: Optional[str],
               min_now: Optional[str]) -> List[dict]:
    """The career table's rows, oldest first. This season's GP, FPPG and MIN
    are the card's own (the Players row's strings); past seasons' from the
    game logs."""
    phrases = league_phrases(card, cl.get("stints") or {})
    rows = []
    for sea in cl.get("seasons") or []:
        s = sea["s"]
        teams = sea.get("teams") or []
        team = teams[0] if len(teams) == 1 else (f"TOT ({', '.join(teams)})" if teams else DASH)
        if s == season_now:
            gp, fppg, mn = gp_now or DASH, fppg_now or DASH, min_now or DASH
        else:
            played = [g[2] for g in sea["g"] if g[2] is not None]
            gp = str(len(played))
            fppg = f"{sum(played) / len(played):.1f}" if played else DASH
            mins = sea.get("min") or []
            mn = f"{sum(mins) / len(mins):.1f}" if mins else DASH
        rk = (cl.get("ranks") or {}).get(s)
        rows.append({"s": s, "team": team, "gp": gp, "min": mn, "fppg": fppg,
                     "rank": DASH if (rk is None or s == season_now) else f"#{rk[0]}",
                     "league": phrases.get(s) or "Not rostered"})
    return rows


def _span(isos: List[str]) -> str:
    return span_text(date.fromisoformat(isos[0]), date.fromisoformat(isos[-1]))


def weeks_view(cw: Optional[dict], team: str, fit_cells: Dict[str, str]) -> dict:
    """Every remaining week's row and its day grid: {"error", "rows": [{"w",
    "label", "now", "dates", "games", "b2b", "opps", "cells": [{"dow", "d", "opp",
    "b2b", "past", "cls"}]}]} (a day pill: "Mon" over "14", rule A.10). fit_cells: {iso: the 3-week grid's fit classes}
    (card.sched_view's), so a week inside it colours as before."""
    if not cw or cw.get("error"):
        return {"error": WEEKS_ERR, "rows": []}
    today = cw["today"]
    games = (cw.get("teams") or {}).get(team) or {}
    rows = []
    for i, w in enumerate(cw["weeks"]):
        cells, n, b2b, opps = [], 0, 0, []
        for iso in w["days"]:
            opp = games.get(iso) or ""
            prev = (date.fromisoformat(iso) - timedelta(days=1)).isoformat()
            is_b2b = bool(opp and prev in games)
            past = iso < today
            if opp and not past:
                n += 1
                opps.append(opp)
                b2b += 1 if is_b2b else 0
            day = date.fromisoformat(iso)
            cells.append({"dow": f"{day:%a}", "d": str(day.day), "opp": opp,
                          "b2b": is_b2b, "past": past, "cls": fit_cells.get(iso, "")})
        rows.append({"w": f"Wk {w['w']}", "label": w["label"] or "", "now": i == 0, "dates": _span(w["days"]),
                     "games": str(n), "b2b": str(b2b), "opps": " ".join(opps) or DASH, "cells": cells})
    return {"error": "", "rows": rows}
