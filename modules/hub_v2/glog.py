"""
hub_v2/glog.py -- PC2 (claude/HANDOFF_PC2_PLAYER_CARD_REWORK_2026-12-09.md):
the player card's game log, its seasons (the Stats tab's chart, log and averages, and
the career calendar), the career table and every remaining week of the schedule.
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
reason, minutes, counts ("8.15.4...", in the actuals' order)], his team(s), and
this season's remaining team games (the calendar's grey). card_blob puts them on
the card once: the Stats tab and the calendar both read that one list, so they
always agree.

BEFORE THE GAME LOGS (NB2, 12-25): NBA_SEASONS.json's totals for a season with no game log
(2014-15 to 2016-17): games and the eleven counts, no minutes. "All seasons" lists them;
the calendar can't. Nothing before 2014-15 is on file, so a career figure says where it starts.

WHY HE'S UP / DOWN (NB2; why_raw): the last L14_DAYS days against his whole season, in fantasy
points a game, in four parts that add to the change exactly (a: the season, b: the 14 days):
  minutes   (MIN_b - MIN_a) x FP_a / MIN_a
  shots     (FGA_b - MIN_b x FGA_a / MIN_a) x v + (FTA_b - MIN_b x FTA_a / MIN_a) x w
  shooting  what his shots made in b, less FGA_b x v + FTA_b x w
  the rest  the remainder: rebounds, assists, steals, blocks and turnovers a minute (and a stat
            correction's points, on the days that have one)
  v: what one field goal attempt of his is worth at his season's rates, w: one free throw attempt.
  WHERE THE SHOOTING VALUES BELONG: the league scores FGM, FGA, FTM, FTA and 3PTM as well as PTS, so a
  shot's worth has them all: v = (FGM + FGA + 3PTM values + the points of the makes) / FGA, w = (FTM +
  FTA values + the made free throws' points) / FTA. A miss costs him in "shots", never in "the rest".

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

import re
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

def _counts(c, src: List[str], order: List[str]) -> Optional[str]:
    """A game's counts as "8.15.4..." in the card's order (None: none on file)."""
    if c is None:
        return None
    by = dict(zip(src, c))
    return None if any(by[k] is None for k in order) else ".".join(str(int(by[k])) for k in order)


def past_seasons(blob: Optional[dict], name: str, values: Dict[str, float],
                 order: Optional[List[str]] = None) -> List[dict]:
    """[{"s", "teams", "g": [[iso, opp, fp|None, reason or "", minutes|None, counts|None]], "min": [minutes
    played]}] oldest first, from NBA_GAMELOGS.json (scored at today's values). order: the counts' order
    (the actuals'; None: the file's own)."""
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
                    "g": [[g[0], g[2], None if g[3] is None else G.game_fp(g[3], stats, values), g[5] or "",
                           None if g[3] is None else g[4], _counts(g[3], stats, order or stats)] for g in games],
                    "min": [g[4] for g in games if g[3] is not None and g[4] is not None]})
    return out


def this_season(season: str, log: List[list], future: List[list]) -> dict:
    """The season's entry from his game log (oldest first) and his team's
    remaining games ([[iso, opp]]: the calendar's grey)."""
    return {"s": season, "teams": list(dict.fromkeys(r[1] for r in log if r[1])),
            "g": [[r[0], r[2], r[3], r[9], None if r[3] is None or r[6] is None else int(r[6]),
                   None if r[3] is None or r[7] is None or None in r[7] else ".".join(str(int(x)) for x in r[7])]
                  for r in log], "min": [r[6] for r in log if r[3] is not None and r[6] is not None],
            "future": [[iso, opp] for iso, opp in future]}


def past_totals(blob: Optional[dict], ix, name: str, have, before: str, order: List[str],
                values: Dict[str, float]) -> List[dict]:
    """[{"s", "gp", "f": his fantasy points in hundredths at today's values, "c": his counts in order}], oldest
    first: the seasons on file as totals alone (NBA_SEASONS.json), i.e. not in have (the game logs') and before
    this one. ix: totals_index(blob)."""
    pid = ix.get(name)
    if pid is None:
        return []
    out = []
    for s, e in sorted(blob["players"][pid]["seasons"].items()):
        gp = int(e.get("gp") or 0)
        if gp and s < before and s not in have:
            out.append({"s": s, "gp": gp, "f": int(round(100 * sum(e["stats"][k] * values[k] for k in values))),
                        "c": [int(e["stats"][k]) for k in order]})
    return out


def totals_index(blob: Optional[dict]):
    """{name: player id} of NBA_SEASONS.json (PlayerIndex); a name two players share is nobody's (never guessed)."""
    from ..data_loader import PlayerIndex
    ix, twice = PlayerIndex(), PlayerIndex()
    for pid, p in ((blob or {}).get("players") or {}).items():
        if ix.canonical(p["name"]) is None:
            ix[p["name"]] = pid
        else:
            twice[p["name"]] = pid

    class _One:
        @staticmethod
        def get(name):
            return None if twice.canonical(name) is not None else ix.get(name)
    return _One


def why_raw(log: Optional[List[list]], order: List[str], values: Dict[str, float], through: date) -> Optional[dict]:
    """The numbers behind "Why he's up" (the module docstring): {"n": games in the last 14 days, "gp", "fp":
    [season, 14 days] a game, "min", "fga", "fg" (FG%), "parts": [minutes, shots, shooting, the rest]}, from his
    game log's rows. None when a played game has no minutes or counts on file, or he hasn't played."""
    from ..player_actuals import L14_DAYS
    played = [r for r in log or [] if r[3] is not None]
    if not played:
        return None
    lo = (through - timedelta(days=L14_DAYS - 1)).isoformat()
    now = [r for r in played if r[0] >= lo]
    out = {"n": len(now), "gp": len(played)}
    if any(r[6] is None or r[7] is None or None in r[7] for r in played):
        return dict(out, parts=None)
    v = [float(values[k]) for k in order]
    ix = {k: i for i, k in enumerate(order)}

    def tot(rows):
        n = len(rows)
        c = [sum(r[7][i] for r in rows) / n for i in range(len(order))]
        pts = values["PTS"]
        fgm, tpm, ftm, fta, fga = (c[ix[k]] for k in ("FGM", "3PTM", "FTM", "FTA", "FGA"))
        return {"fp": sum(r[3] for r in rows) / n, "min": sum(r[6] for r in rows) / n, "fga": fga, "fta": fta, "fgm": fgm,
                "field": fgm * v[ix["FGM"]] + fga * v[ix["FGA"]] + tpm * v[ix["3PTM"]] + (2 * fgm + tpm) * pts,
                "line": ftm * v[ix["FTM"]] + fta * v[ix["FTA"]] + ftm * pts}
    a = tot(played)
    if not now or a["min"] <= 0:
        return dict(out, parts=None)
    b = tot(now)
    shot = a["field"] / a["fga"] if a["fga"] else 0.0
    ft = a["line"] / a["fta"] if a["fta"] else 0.0
    mins = (b["min"] - a["min"]) * a["fp"] / a["min"]
    shots = (b["fga"] - b["min"] * a["fga"] / a["min"]) * shot + (b["fta"] - b["min"] * a["fta"] / a["min"]) * ft
    shooting = b["field"] + b["line"] - b["fga"] * shot - b["fta"] * ft
    return dict(out, fp=[a["fp"], b["fp"]], min=[a["min"], b["min"]], fga=[a["fga"], b["fga"]],
                fg=[None if not x["fga"] else 100 * x["fgm"] / x["fga"] for x in (a, b)],
                parts=[mins, shots, shooting, b["fp"] - a["fp"] - mins - shots - shooting])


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
    out = {}
    for sk, st in stint_spans(hist_rows, cur_rows, season_now, rostered_now).items():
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


def stint_spans(hist_rows: List[dict], cur_rows: List[dict], season_now: str,
                rostered_now: Optional[str]) -> Dict[str, list]:
    """{season: [[manager, first day, last day]]}: each run of days on one manager's roster, from the logs (a
    current owner with no logged day yet: no days)."""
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
    return by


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
    order = list(actuals["cats"]["order"])
    tix = totals_index(nba_seasons)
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
        seasons = past_seasons(gamelogs, name, values, order)
        totals = past_totals(nba_seasons, tix, name, {x["s"] for x in seasons}, season, order, values)
        if log is not None:
            seasons.append(this_season(season, log, future))
        tr = {}
        for s in [x["s"] for x in seasons]:
            rk = ranks.get(s)
            got = None if rk is None else rk["rank"].get(name)
            tr[s] = None if got is None else [int(got), int(rk["of"])]
        who = e.get("m") if e.get("kind") == "rostered" else None
        st = stints(hist_by.get(name) or [], cur_by.get(name) or [], season, who, season_last)
        cards[key] = {"log": None if log is None else list(reversed(log)), "lag": lag, "seasons": seasons,
                      "ranks": tr, "stints": st, "team": team_now or "", "totals": totals,
                      "spans": stint_spans(hist_by.get(name) or [], cur_by.get(name) or [], season, who),
                      "why": why_raw(log, order, values, through),
                      "owners": owner_days(hist_by.get(name) or [], cur_by.get(name) or [])}
    return {"cards": cards, "through": through.isoformat(), "season": season, "bands": list(BANDS),
            "rank_min_gp": RANK_MIN_GP, "order": order, "error": None}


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


CAL_OUT_MIN = 10                            # CC1: a shortcut for an absence of this many team games or more
CAL_OUT_SHOW = 4
CAL_SIDE = 15                               # ... and the games he played before and after it


def _num(x, k: int = 1) -> str:
    """A number of the career cards: num1 (one decimal), or k = 2 decimals (FP per min alone)."""
    if k == 1:
        return num1(x)
    t = f"{abs(x):.2f}"
    return (MINUS if x < 0 and float(t) else "") + t


def _vs(now: str, career: str, k: int = 1) -> str:
    """"+1.2 vs career": the difference of the two numbers as printed; "" when there is none."""
    if DASH in (now, career):
        return ""
    e = 10 ** k
    d = round(e * float(now.replace(MINUS, "-"))) - round(e * float(career.replace(MINUS, "-")))
    return "" if not d else f"{'+' if d > 0 else MINUS}{abs(d) / e:.{k}f} vs career"


def cal_summary(games: List[list], career: Optional[List[list]] = None, own: Optional[dict] = None) -> dict:
    """A stretch of the calendar as its six cards (NB2): FPPG, MPG, FP per min, Played, Best game, Longest out.
    games, career: [[iso, fp or None, owner or None, minutes or None]] in order; career: the games the first
    three are set against (None: no comparison). own: {"fppg", "mpg"}, the card's own strings when the stretch
    is exactly this season (one FPPG everywhere).
    The page's script (page_players.CARD_JS, tiles) makes the same cards for any stretch a person picks; this
    prints the whole career before he touches anything, and tests/test_nb2_card.py holds the two together.
    Sums are in whole hundredths of a point, so both sides divide the same two integers.
    FP per min: all his points over all his minutes, never an average of averages."""
    def nums(gs):
        fp = [round(100 * g[1]) for g in gs if g[1] is not None]
        tm = [(round(100 * g[1]), g[3]) for g in gs if g[1] is not None and len(g) > 3 and g[3] is not None]
        m = sum(x for _f, x in tm)
        return [_num(sum(fp) / (100 * len(fp))) if fp else DASH, _num(m / len(tm)) if tm else DASH,
                _num(sum(f for f, _x in tm) / (100 * m), 2) if m else DASH]
    a = nums(games)
    if own:
        a[0], a[1] = own.get("fppg") or a[0], own.get("mpg") or a[1]
    c = nums(career) if career is not None else [DASH] * 3
    run = longest = 0
    best = None
    owners: Dict[str, list] = {}
    for g in games:
        run = run + 1 if g[1] is None else 0
        longest = max(longest, run)
        if g[1] is not None:
            if best is None or g[1] > best[1]:
                best = g
            if g[2]:
                owners.setdefault(g[2], []).append(round(100 * g[1]))
    n = sum(1 for g in games if g[1] is not None)
    return {"tiles": [["FPPG", a[0], _vs(a[0], c[0])], ["MPG", a[1], _vs(a[1], c[1])],
                      ["FP per min", a[2], _vs(a[2], c[2], 2)],
                      ["Played", f"{n} of {len(games)}",
                       f"{_num(100 * (len(games) - n) / len(games))}% missed" if games else ""],
                      ["Best game", DASH if best is None else _num(best[1]), "" if best is None else _day_year(best[0])],
                      ["Longest out", str(longest), "game in a row" if longest == 1 else "games in a row"]],
            "owners": [[m, f"{len(v)} game{'' if len(v) == 1 else 's'} {DOT} {_num(sum(v) / (100 * len(v)))} FPPG"]
                       for m, v in sorted(owners.items(), key=lambda kv: (-len(kv[1]), kv[0]))]}


def _day_year(iso: str) -> str:
    d = date.fromisoformat(iso)
    return f"{d:%b} {d.day}, {d.year}"


def calendar_view(seasons: List[dict], owners: Optional[Dict[str, str]] = None,
                  own: Optional[Dict[str, dict]] = None) -> dict:
    """One row a season, oldest at top; one cell a team game: its band
    (l / m / h), "x" missed or "f" this season's games to come; each row's
    aria text says the season in words (the cells are a picture: the game
    log carries every game for the keyboard). Under the cells, "line": whose roster he was on, day by day
    ([manager, left %, width %]; a game on a day no roster had him: no line). own: {season: {"fppg",
    "mpg"}}, this season's own strings. The games themselves are the card's blob (card_blob)."""
    rows, flat, outs = [], [], []
    owners, own = owners or {}, own or {}
    for sea in seasons:
        n = sum(1 for g in sea["g"] if g[2] is not None)
        fut = sea.get("future") or []
        width = len(sea["g"]) + len(fut)
        nxt = [[g[0], g[2], owners.get(g[0]), g[4] if len(g) > 4 else None] for g in sea["g"]]
        i = 0
        while i < len(nxt):                       # CC1: the long absences, inside one season
            j = i
            while j < len(nxt) and nxt[j][1] is None:
                j += 1
            if j - i >= CAL_OUT_MIN:
                outs.append((j - i, len(flat) + i, len(flat) + j - 1, nxt[i][0]))
            i = max(j, i + 1)
        line = []
        for i, g in enumerate(nxt):
            if g[2] and line and line[-1][0] == g[2] and line[-1][2] == i:
                line[-1][2] = i + 1
            elif g[2]:
                line.append([g[2], i, i + 1])
        mine = cal_summary(nxt, own=own.get(sea["s"]))["tiles"]
        rows.append({"s": sea["s"], "cells": "".join("x" if g[1] is None else _band(g[1]) for g in nxt) + "f" * len(fut),
                     "line": [[m, f"{100 * a / width:.2f}%", f"{100 * (b - a) / width:.2f}%"] for m, a, b in line],
                     "fppg": mine[0][1], "mpg": mine[1][1], "gp": str(n), "a": len(flat), "n": len(nxt),
                     "miss": mine[3][2].split("%")[0] + "%" if nxt else DASH,
                     "aria": f"{sea['s']}: played {n} of {len(sea['g'])} team games"
                             + (f", {len(fut)} to come" if fut else "")})
        flat += nxt
    N = len(flat)
    quick = [("Career", 0, N - 1)] if N else []
    if N and len(seasons) > 1 and rows[-1]["n"]:
        if seasons[-1]["s"] in own:
            quick.append(("This season", rows[-1]["a"], N - 1))
        if len(seasons) > 3:
            quick.append(("Last 3 seasons", rows[-3]["a"], N - 1))
    quick += [(f"Last {k} games", N - k, N - 1) for k in (82, CAL_SIDE) if N > k]
    # CV1: an absence with no game on either side (a rookie who hasn't played) has nothing to compare
    on = [i for i, g in enumerate(flat) if g[1] is not None]
    outs = [x for x in outs if on and (on[0] < x[1] or on[-1] > x[2])]
    longest = sorted(sorted(outs, reverse=True)[:CAL_OUT_SHOW], key=lambda x: -x[1])
    return {"rows": rows, "quick": quick, "side": CAL_SIDE,
            "sum": cal_summary(flat, own=own.get(seasons[0]["s"]) if len(seasons) == 1 else None),
            "mgrs": sorted({g[2] for g in flat if g[2]}),
            "outs": [(f"{date.fromisoformat(iso):%b %Y} {DOT} {k} games", a, b) for k, a, b, iso in longest]}


def card_blob(cl: dict, log: dict, order: List[str], season_now: str, own: dict, teams: Dict[str, str]) -> dict:
    """The games the card's script reads (page_players.CARD_JS), once a card: the Stats tab's chart, log and
    averages and the calendar all come from it. Every string in it is already escaped (clean), so the script
    may put it on the page as it is.
      {"now": this season, "side", "k": the counts' order, "cls": {manager: class}, "S": [season, oldest first:
        "s", "tm", "d0" and "d" (its games' days: the first, then each one's days after it), "op", "v" (FP, two
        decimals; "" missed), "mn", "c" (counts), "w" {reason: "3,7": the missed games it covers}, "m" and "o"
        (the managers, and one index a game: whose roster; "-" nobody's); this season also "f" and "mp" (the
        card's own FPPG and MIN), "vs" and "vw" (vs proj; 1: against the week's projection), "st" (Start) and
        "fd" / "fo" (the games to come: days and opponents)],
       "T": [the seasons with totals alone: "s", "gp", "f", "c"]}
    log: log_view's rows (this season's, newest first)."""
    from .text import clean
    S = []
    owners = cl.get("owners") or {}
    for sea in cl.get("seasons") or []:
        g, fut = sea["g"], sea.get("future") or []
        d0 = date.fromisoformat((g or fut)[0][0]) if g or fut else None
        ms = sorted({owners[x[0]] for x in g if x[0] in owners})
        why: Dict[str, list] = {}
        for i, x in enumerate(g):
            if x[2] is None and x[3]:
                why.setdefault(clean(x[3]), []).append(str(i))
        r = {"s": sea["s"], "tm": clean(", ".join(sea.get("teams") or [])), "d0": d0.isoformat() if d0 else "",
             "d": ",".join(str((date.fromisoformat(x[0]) - d0).days) for x in g), "op": ",".join(clean(x[1] or "") for x in g),
             "v": ",".join("" if x[2] is None else f"{x[2]:.2f}" for x in g),
             "mn": ",".join("" if x[4] is None else str(x[4]) for x in g), "c": ",".join(x[5] or "" for x in g),
             "w": {k: ",".join(v) for k, v in why.items()}, "m": ms,
             "o": "".join(str(ms.index(owners[x[0]])) if x[0] in owners else "-" for x in g)}
        if sea["s"] == season_now:
            rows = list(reversed(log["rows"]))
            r.update(f=clean(own.get("fppg") or ""), mp=clean(own.get("mpg") or ""),
                     vs=",".join("" if x["miss"] else x["vs"] for x in rows),
                     vw="".join("1" if x.get("vw") else "0" for x in rows),
                     st="".join({CHECK: "s", NDASH: "b"}.get(x["start"], "-") for x in rows),
                     fd=",".join(str((date.fromisoformat(iso) - d0).days) for iso, _o in fut),
                     fo=",".join(clean(o) for _i, o in fut))
        S.append(r)
    return {"now": season_now, "side": CAL_SIDE, "k": list(order), "cls": teams, "S": S,
            "T": [{k: t[k] for k in ("s", "gp", "f", "c")} for t in cl.get("totals") or []]}


_ROI = "{label} ({roi} FPPG vs the slot)"


def league_events(card: dict, spans: Dict[str, list], st: Dict[str, list]) -> List[dict]:
    """"In this league" (NB2, 12-25): kept, drafted, traded, added, dropped, OLDEST FIRST, in the order things
    happened: [{"season", "text"}]. One list from what the
    History tab showed as three (ownership, drafts, trades); nothing of theirs is dropped:
      - how each stint began: the card builder's one rule (ownership_timeline), its day the stint's first in the
        logs (spans, stint_spans);
      - a draft or a keeper pick: its round and pick where the season's order is trusted, and how it turned out;
        one the timeline doesn't show (he was moved before the first logged day) still has its line;
      - every trade, with what came back; a trade is one line, not also "added";
      - a drop: stints()'s own marks, on the stint's last day. When the logs and the timeline disagree on the
        managers, a season's drops are left out (never guessed)."""
    trades: Dict[str, list] = {}
    for t in card.get("trade_history") or []:
        trades.setdefault(t["season"], []).append(t)
    drafts: Dict[str, list] = {}
    for d in card.get("draft_history") or []:
        drafts.setdefault(d["season"], []).append(d)
    line = {t["season"]: t.get("events") or [] for t in card.get("ownership_timeline") or []}
    out = []
    for sk in sorted(set(line) | set(trades) | set(drafts) | set(spans)):
        evs = line.get(sk) or [{"manager": m, "acquired_via": ""} for m, _a, _b in spans.get(sk) or []]
        sp, marks = spans.get(sk) or [], st.get(sk) or []
        ok = [m for m, _a, _b in sp] == [e["manager"] for e in evs] and len(marks) == len(evs)
        rows = []                                         # (day or "", order, text)
        left = list(trades.get(sk) or [])
        used = set()
        for d in drafts.get(sk) or []:
            verb, r = "kept" if d.get("is_keeper") else "drafted", d.get("round")
            bits = [x for x in (f"round {r}" if r and d.get("pick_number") is not None else "",
                                f"pick {d['pick_number']}" if d.get("pick_number") is not None else "") if x]
            text = f"{d['manager']} {verb} him" + (f" ({', '.join(bits)})" if bits else "")
            if d.get("roi_label"):
                text += f" {DOT} " + _ROI.format(label=d["roi_label"], roi=_signed1(float(d["roi"])))
            rows.append((f"{sk[:4]}-10-15", len(rows), text))      # before any logged day, after a summer trade
            used.add(d["manager"])
        for i, e in enumerate(evs):
            m, how = e["manager"], e.get("acquired_via") or ""
            first, last = (sp[i][1], sp[i][2]) if ok else (None, None)
            if how == "trade" and any(t["to_manager"] == m for t in left):
                t = next(t for t in left if t["to_manager"] == m)
                left.remove(t)
                rows.append(_trade(t, first, len(rows)))
            elif how in ("draft", "keeper") and m in used:
                pass                                                         # his draft line has it
            else:
                verb = {"draft": "drafted", "keeper": "kept", "trade": "traded for", "waiver": "added"}.get(how, "had")
                day = first if how in ("waiver", "trade") else None
                rows.append((day or "", len(rows), f"{m} {verb} him" + (f" {DOT} {_md(day)}" if day else "")))
            if ok:
                flag = marks[i][1]
                if flag == "next":
                    flag = i + 1 < len(evs) and evs[i + 1].get("acquired_via") != "trade"
                if flag:
                    rows.append((last or "", len(rows), f"{m} dropped him" + (f" {DOT} {_md(last)}" if last else "")))
        rows += [_trade(t, None, len(rows) + k) for k, t in enumerate(left)]
        # in the order they happened: a line with no day of its own stays after the one above it
        day, keyed = "", []
        for d, k, text in rows:
            day = d or day
            keyed.append((day, k, text))
        out += [{"season": sk, "text": text} for _d, _k, text in sorted(keyed)]
    return out


def _md(iso: str) -> str:
    d = date.fromisoformat(iso)
    return f"{d:%b} {d.day}"


_WEEK_OF = re.compile(r"([A-Z][a-z]{2}) (\d{1,2}) - ([A-Z][a-z]{2}) (\d{1,2})")


def _trade_day(when: str) -> tuple:
    """A past trade's (day, the day as shown): ("2024-01-27", "Jan 27"); its season's line has the year. Two old
    trades are known only to their week, as the record gives it ("Feb 2 - Feb 8"): ("", "Feb 2\u20138"). Any
    other shape raises."""
    wk = _WEEK_OF.fullmatch(when)
    if wk:
        a, b, c, d = wk.groups()
        return "", f"{a} {int(b)}{NDASH}" + (str(int(d)) if a == c else f"{c} {int(d)}")
    return date.fromisoformat(when).isoformat(), _md(when)


def _trade(t: dict, first: Optional[str], k: int) -> tuple:
    """A trade's (day, order, line); a trade with no day of its own is placed by his first day on the new roster."""
    back = ", ".join(t.get("received_back") or [])
    day, shown = _trade_day(str(t["date"])) if t.get("date") else ("", "")
    return (day or first or "", k, f"Traded: {t['from_manager']} to {t['to_manager']}" + (f", for {back}" if back else "")
            + (f" {DOT} {shown}" if shown else ""))


def table_view(cl: dict, season_now: str, gp_now: Optional[str]) -> Dict[str, dict]:
    """{season: {"team", "gp", "rank"}}: the rest of a season's line in the calendar. This season's GP is the
    card's own (the Players row's); its rank waits for the season's end."""
    out = {}
    for sea in cl.get("seasons") or []:
        s = sea["s"]
        rk = (cl.get("ranks") or {}).get(s)
        out[s] = {"team": ", ".join(sea.get("teams") or []) or DASH,
                  "gp": gp_now if s == season_now and gp_now else str(sum(1 for g in sea["g"] if g[2] is not None)),
                  "rank": "" if rk is None or s == season_now else f"#{rk[0]}"}
    return out


WHY_PARTS = (("More minutes", "Fewer minutes"), ("More shots", "Fewer shots"), ("Better shooting", "Worse shooting"),
             ("Everything else", "Everything else"))


def why_view(raw: Optional[dict], l14: str, fppg: str, cut: float, need: int) -> Optional[dict]:
    """"Why he's up / down" (NB2, 12-25): {"title", "total", "dir", "say", "games", "rows": [{"name", "sub", "v",
    "dir", "w"}]}. l14, fppg: the card's own printed numbers, so the total is the Last 14 tile's; the four parts
    as printed add to it (the last is the remainder). cut: under it (either way) he's about the same, with no
    breakdown (config hub.card_why_min_change); need: games in the 14 days (MIN's own rule).
    THE SENTENCES were tested on 7,804 two-week stretches (12-25): of a change, about 33% of the minutes part was
    still there over the next two weeks, 19% of the shots part, 7% of the shooting part. A smaller role did not
    last, so that one says no more."""
    if raw is None or fppg == DASH:
        return None
    n = raw["n"]
    out = {"title": "His last 14 days", "total": "", "dir": "", "games": f"{n} game" + ("" if n == 1 else "s"), "rows": []}
    if n < need:
        return dict(out, say=f"Too few games to say why: it takes {need}.")
    tot = round(float(l14.replace(MINUS, "-")) - float(fppg.replace(MINUS, "-")), 1)
    out.update(total=_signed1(tot), dir="up" if tot > 0 else "down" if tot < 0 else "")
    if abs(tot) < cut:
        return dict(out, say="About the same as his season.")
    if raw["parts"] is None:
        return dict(out, say="The box scores behind it aren't all in yet.")
    parts = [round(x, 1) + 0.0 for x in raw["parts"][:3]]
    parts.append(round(tot - sum(parts), 1) + 0.0)
    role, shoot, rest = parts[0] + parts[1], parts[2], parts[3]
    up = tot > 0
    if role * tot > 0 and abs(role) >= abs(shoot) and abs(role) >= abs(rest):
        say = "Mostly a bigger role. That tends to last longer than hot shooting." if up else "Mostly a smaller role."
    elif shoot * tot > 0 and abs(shoot) >= abs(rest):
        say = ("Mostly hot shooting, which usually cools off." if up else
               "Mostly cold shooting, which usually comes back.")
    elif rest * tot > 0 and abs(rest) > abs(role) and abs(rest) > abs(shoot):
        say = "Mostly the rest of his game, not his minutes or his shooting."
    else:
        say = "No one reason stands out."
    subs = [f"{num1(raw['min'][1])} a game, {num1(raw['min'][0])} on the season",
            f"{num1(raw['fga'][1])} a game, {num1(raw['fga'][0])} on the season",
            f"{DASH if raw['fg'][1] is None else num1(raw['fg'][1]) + '%'} from the field, "
            f"{DASH if raw['fg'][0] is None else num1(raw['fg'][0]) + '%'} on the season",
            "rebounds, assists, steals, blocks, turnovers"]
    top = max(abs(x) for x in parts) or 1.0
    rows = [{"name": WHY_PARTS[i][0 if v >= 0 else 1], "sub": subs[i], "v": _signed1(v),
             "dir": "up" if v > 0 else "down" if v < 0 else "", "w": f"{50 * abs(v) / top:.1f}%"} for i, v in enumerate(parts)]
    return dict(out, title=f"Why he's {'up' if up else 'down'}", say=say, rows=rows)


def _span(isos: List[str]) -> str:
    return span_text(date.fromisoformat(isos[0]), date.fromisoformat(isos[-1]))


def weeks_view(cw: Optional[dict], team: str, fit_cells: Dict[str, str]) -> dict:
    """Every remaining week and its days: {"error", "rows": [{"w",
    "label", "now", "dates", "games", "b2b", "opps", "cells": [{"dow", "d", "opp",
    "b2b", "bb", "past", "cls"}]}]}. b2b: a back-to-back's second night (what the week's count counts); bb: either of
    its nights (what the line marks: the design, 12-25), over the week's edge too. fit_cells: {iso: the 3-week grid's fit classes}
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
            nxt = (date.fromisoformat(iso) + timedelta(days=1)).isoformat()
            past = iso < today
            if opp and not past:
                n += 1
                opps.append(opp)
                b2b += 1 if is_b2b else 0
            day = date.fromisoformat(iso)
            cells.append({"dow": f"{day:%a}", "d": str(day.day), "opp": opp,
                          "b2b": is_b2b, "bb": bool(opp and (is_b2b or nxt in games)), "past": past, "cls": fit_cells.get(iso, "")})
        rows.append({"w": f"Wk {w['w']}", "label": w["label"] or "", "now": i == 0, "dates": _span(w["days"]),
                     "games": str(n), "b2b": str(b2b), "opps": " ".join(opps) or DASH, "cells": cells})
    return {"error": "", "rows": rows}
