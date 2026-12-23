"""
rest_patterns.py -- IA2 (Nick, 11-28): the data FLAGS a rest pattern; Nick
decides, by a rest entry (modules/absence.py REST ENTRIES). Nothing here
changes a price: a flag is an issue with the exact phone entry to accept it.

THE COUNTS (one player, one season)
    second nights   his team's back-to-back second nights (absence.
                    b2b_second_nights, the one definition) up to the count's day
    after a played first night
                    the second nights whose first night he PLAYED. Only these
                    say anything about rest: a player out for a week misses both
                    nights of every back-to-back in it, and that is an injury,
                    not a rest pattern. This is the count's denominator.
    sat             of those, the second nights he did not play
    one-game misses his team's games he missed having played his team's game
                    before and the game after, other than a counted second
                    night: the rest-shaped misses outside back-to-backs. The
                    logs cannot tell a maintenance day from a one-game knock
                    (TEAM_STATS_BRAINSTORM s.2a: a missed game is "hurt, resting
                    or otherwise out"), so this is reported, never flagged on.

SOURCES
    this season    data/player_actuals.json (Yahoo's games played per day, 1 or
                   0, for every day of the season: rostered players and the
                   hub's extras) against his CURRENT NBA team's schedule
                   (PLAYERLIST player_nba_team; simulator_betting.
                   team_season_dates). A player traded mid-season is counted on
                   his current team's dates: the count says so when his days
                   don't fit them (a played game on a day his team was idle).
    past seasons   data/historical/HISTORICAL_PLAYERLOG.json: rows only while a
                   league manager rostered him, had_game per day, is_injured =
                   "had a game and 0.0 FP" (a past 0.0 game reads as missed).
                   Context only, and partial: the nights nobody rostered him
                   are not there.
    team_stats     owns the roster counts (missed games on a manager's roster);
                   it has no per-player, per-NBA-schedule count, so nothing here
                   recounts one of its numbers.

THE FLAG (config absence_rest_entry.flag): a rostered player with no rest
entry who sat at least `sat_at_least` of his last `last_second_nights` second
nights after a played first night. One issue per player, the title stable
while the pattern holds (the passed-return flow dedupes by title and closes an
issue tonight's run no longer lists: an entry set, or the pattern faded).
NEVER applied without Nick's entry.

"NO ENTRY" (HF1, 12-03): Nick's `Rest: <player> no entry` (config/
INJURY_OVERRIDES.json "rest_no_entry", scripts/overrides.py) says he looked
at the flag and wants no rest entry. scan leaves the player out while it
HOLDS, and flags him again (if the flag's rule still holds) once it is
STRENGTHENED: he sat another second night after a played first night ON OR
AFTER the day of the "no entry" (the flag Nick answered counted through the
day before). no_entry_holds is the one definition; the hub's "still open"
filter (modules/open_flags) calls it. A rest entry for him replaces it.

AN ENTRY'S TERM (IS1, Nick 12-17: "the minute it comes out that he's going to play, we need to make sure that the model
understands that"). A rest entry is "permanent" (LeBron James rests back-to-backs for good) or "temporary" (Trey Murphy
easing back from an injury): its "term", Nick's word; an entry without one is asked about once. A TEMPORARY one is
re-checked in the news (modules/injury_drafts; check_day) and ends on the logs alone once he plays both nights of a
back-to-back. A PERMANENT one costs no news check: entry_question asks whether to keep it once he plays both nights of
the last injury_drafts.rest_played_row counted back-to-backs in a row. Only nights from the day the pattern's entry began
(rest_since) count: the same second nights after a played first night as above.

THE NBA REPORT'S REASON is context only (IA2 C): a second night he sat that a
stored report listed him for shows its reason ("the report gave Rest on
11-24"). It never sets or decides anything.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, timedelta
from typing import Dict, Iterable, List, Optional

from . import absence


@dataclass
class Counts:
    """One player's counts over one season (the module docstring)."""
    second_nights: int = 0
    after_played: int = 0
    sat: int = 0
    one_game_misses: int = 0
    recent: List[tuple] = field(default_factory=list)   # [(second night, sat)], oldest first
    off_schedule: int = 0                                # days he played with no team game listed

    def text(self) -> str:
        return f"{self.sat} of {self.after_played}"


def season_counts(days: Dict[str, list], team_dates: Iterable[date], through: date) -> Counts:
    """This season's counts from player_actuals' days ({YYYY-MM-DD: [points,
    games]}) against his team's game dates, up to `through` (inclusive)."""
    team = sorted(d for d in set(team_dates) if d <= through)
    tset = set(team)
    played = {}
    out = Counts()
    for iso, v in (days or {}).items():
        d = date.fromisoformat(iso)
        if d > through:
            continue
        g = int(v[1])
        if d in tset:
            played[d] = g >= 1
        elif g >= 1:
            out.off_schedule += 1
    second = absence.b2b_second_nights(team)
    counted = set()
    for d in sorted(second):
        if d not in played or (d - timedelta(days=1)) not in played:
            continue
        out.second_nights += 1
        if not played[d - timedelta(days=1)]:
            continue
        out.after_played += 1
        counted.add(d)
        sat = not played[d]
        out.sat += int(sat)
        out.recent.append((d, sat))
    for i, d in enumerate(team):
        if d in counted or d not in played or played[d]:
            continue
        if 0 < i < len(team) - 1 and played.get(team[i - 1]) and played.get(team[i + 1]):
            out.one_game_misses += 1
    return out


def history_counts(rows: Iterable[dict], name: str) -> Dict[str, Counts]:
    """{season key: Counts} from HISTORICAL_PLAYERLOG rows for one player (names
    through PlayerIndex): only the nights a league manager rostered him."""
    from .data_loader import PlayerIndex
    by_season: Dict[str, Dict[date, tuple]] = {}
    for r in rows:
        if not PlayerIndex({str(r.get("player_name")): True}).get(name):
            continue
        s = str(r.get("season_key"))
        d = date.fromisoformat(str(r["date"])[:10])
        by_season.setdefault(s, {})[d] = (bool(r.get("had_game")), bool(r.get("is_injured")))
    out = {}
    for s, dd in sorted(by_season.items()):
        c = Counts()
        games = {d for d, (g, _i) in dd.items() if g}
        for d in sorted(absence.b2b_second_nights(games)):
            c.second_nights += 1
            first = dd[d - timedelta(days=1)]
            if first[1]:
                continue                        # missed the first night too: not rest-shaped
            c.after_played += 1
            sat = dd[d][1]
            c.sat += int(sat)
            c.recent.append((d, sat))
        out[s] = c
    return out


def history_index(rows: Iterable[dict], names: Iterable[str]) -> Dict[str, Dict[str, Counts]]:
    """history_counts for several players in one pass over the log."""
    from .data_loader import PlayerIndex
    want = PlayerIndex({n: n for n in names})
    keep: Dict[str, list] = {}
    for r in rows:
        hit = want.get(str(r.get("player_name")))
        if hit is not None:
            keep.setdefault(hit, []).append(r)
    return {n: history_counts(keep.get(n, []), n) for n in names}


def flagged(c: Counts, cfg: dict) -> bool:
    """sat at least `sat_at_least` of his last `last_second_nights` second
    nights after a played first night."""
    last = c.recent[-int(cfg["last_second_nights"]):]
    return sum(1 for _d, s in last if s) >= int(cfg["sat_at_least"])


def no_entry_on(entry: dict) -> date:
    """A "no entry"'s day (its "on", YYYY-MM-DD). Missing RAISES."""
    v = entry.get("on")
    try:
        return date.fromisoformat(str(v).strip()[:10])
    except ValueError:
        raise ValueError(f"the \"no entry\" for {entry.get('player_name')} has no \"on\" date "
                         f"(config/INJURY_OVERRIDES.json rest_no_entry): {v!r}") from None


def no_entry_holds(on: date, recent) -> bool:
    """THE definition (HF1): a "no entry" made on `on` holds until he sits a
    back-to-back second night after a played first night on or after `on`
    (strengthened). recent: [(second night, sat)] as Counts.recent, dates or
    ISO strings; None (a flag row from before HF1): it holds."""
    for d, sat in recent or ():
        d = d if isinstance(d, date) else date.fromisoformat(str(d)[:10])
        if sat and d >= on:
            return False
    return True


def last_count(c: Counts, cfg: dict) -> tuple:
    """(sat, of) over his last `last_second_nights` second nights after a
    played first night: the flag's own count ("2 of his last 4")."""
    last = c.recent[-int(cfg["last_second_nights"]):]
    return sum(1 for _d, s in last if s), len(last)


def rest_since(entry: dict) -> date:
    """IS1: the day a rest entry's pattern began ("since", else the day it was set)."""
    return date.fromisoformat(str(entry.get("since") or entry["set_at"])[:10])


def entry_question(entry: dict, days: Optional[Dict[str, list]], team_dates: Iterable[date], through: date,
                   played_row: int) -> Optional[tuple]:
    """IS1: what the box scores ask about a live rest entry: ("rest-end", the second night) when it is temporary and
    he has played both nights of a back-to-back since it began; ("rest-keep", the last one) when it is permanent and he
    has played both nights of the last `played_row` in a row; else None. Only a b2b entry: a "1 in N" says nothing about
    back-to-backs, and (IJ2) a "b2b 1 in N" expects him to play some of them: neither is ended by one he played."""
    if entry.get("kind") != "b2b" or not entry.get("term"):
        return None
    start = rest_since(entry)
    nights = [(d, sat) for d, sat in season_counts(days or {}, team_dates, through).recent if d >= start]
    both = [d for d, sat in nights if not sat]
    if entry["term"] == "temporary":
        return ("rest-end", both[-1]) if both else None
    last = nights[-played_row:]
    return ("rest-keep", last[-1][0]) if len(last) == played_row and not any(sat for _d, sat in last) else None


def check_day(entry: dict, last: Optional[date], team_dates: Iterable[date], today: date, every: int) -> Optional[date]:
    """IS1: the day a temporary entry's news is due: `every` days after its last check (or the day it began), and the day
    after each of his team's back-to-backs since, whichever is first. None: never (every 0)."""
    if not every:
        return None
    base = max(d for d in (last, rest_since(entry)) if d is not None)
    nights = [d + timedelta(days=1) for d in absence.b2b_second_nights(team_dates) if base <= d < today]
    return min([base + timedelta(days=every), *nights])


def title(name: str) -> str:
    """Stable while the pattern holds (the passed-return flow dedupes by title)."""
    return f"{name} keeps sitting back-to-back second nights: a rest entry?"


def body(name: str, c: Counts, past: Dict[str, Counts], reasons: List[str], cfg: dict) -> str:
    k, n_last = last_count(c, cfg)
    seasons = [f"{s}: {x.text()}" for s, x in sorted(past.items(), reverse=True) if x.after_played][:3]
    lines = [f"{name} sat {c.text()} back-to-back second nights this season (the second nights after he "
             f"played the first; {k} of his last {n_last})"
             + (f" ({'; '.join(seasons)}, the nights a league manager rostered him)" if seasons else "")
             + ".",
             "",
             f"Second nights: " + ", ".join(f"{d:%m-%d} {'sat' if s else 'played'}" for d, s in c.recent) + ".",
             f"One-game misses outside back-to-backs (played the game before and after): "
             f"{c.one_game_misses}. The logs can't tell a rest day from a one-game knock."]
    if reasons:
        lines.append("The NBA report: " + "; ".join(reasons) + ".")
    from .open_flags import entries_md                   # HF1: the entries' one definition
    lines += ["", entries_md({"kind": "rest-flag", "player": name}),
              "(A rest entry takes ` review MM/DD` at the end for a review date other than the default.)",
              "",
              "Nothing changes until you enter one. This issue closes by itself once an entry is set, "
              "you answer `no entry` (it stays closed unless he sits another second night), or the "
              "pattern fades."]
    return "\n".join(lines)


def report_reasons(report_rows: Iterable[dict], name: str, nights: Iterable[date]) -> List[str]:
    """"the report gave <reason> on MM-DD" for each of `nights` a stored NBA
    report listed him for (the last read's entry for that game). Context only."""
    from .data_loader import PlayerIndex
    want = {d.isoformat() for d in nights}
    got: Dict[str, tuple] = {}
    for r in report_rows:
        for e in r.get("entries") or []:
            gd = str(e.get("game_date"))
            if gd in want and PlayerIndex({str(e.get("player")): True}).get(name):
                got[gd] = (e.get("status"), (e.get("reason") or "").strip())
    out = []
    for gd in sorted(got):
        status, reason = got[gd]
        out.append(f"{status}, {reason or 'no reason printed'} on {gd[5:]}")
    return out


def scan(data, actuals: dict, through: date, rest_entries: Iterable[str], cfg: dict,
         report_rows: Iterable[dict] = (), history: Optional[list] = None,
         no_entries: Optional[dict] = None) -> dict:
    """Every rostered player's counts this season, and the flags.

    {"players": {name: {"manager", "team", "second_nights", "after_played",
    "sat", "one_game_misses", "recent", "has_entry", "no_entry"}}, "flags":
    [{"player", "title", "body", "counts", "last": [sat, of], "recent":
    [[YYYY-MM-DD, sat]]}], "missing": [names with no actuals or team]}.
    rest_entries: the players with a rest entry (never flagged). no_entries
    (HF1): {player: the day of his "no entry"}; he is flagged only once it no
    longer holds (no_entry_holds). history: the
    HISTORICAL_PLAYERLOG rows (default data.historical_playerlog), read only
    for the flagged players."""
    from .data_loader import PlayerIndex
    from . import player_actuals as pa
    from .simulator_betting import team_season_dates
    teams = PlayerIndex({str(r["player_name"]): str(r["player_nba_team"]).upper()
                         for r in data.playerlist.to_dict("records") if r.get("player_nba_team")})
    dates = team_season_dates(data)
    have = PlayerIndex({n: True for n in rest_entries})
    nope = PlayerIndex(dict(no_entries or {}))
    out = {"players": {}, "flags": [], "missing": []}
    hits = []
    for m, names in sorted(data.get_current_rosters().items()):
        for n in names:
            team = teams.get(n)
            days = pa.find_days(actuals, n) if actuals else None
            if team is None or days is None or team not in dates:
                out["missing"].append(n)
                continue
            c = season_counts(days, dates[team], through)
            entry = have.get(n) is not None
            ne = nope.get(n)
            out["players"][n] = {"manager": m, "team": team, "second_nights": c.second_nights,
                                 "after_played": c.after_played, "sat": c.sat,
                                 "one_game_misses": c.one_game_misses, "off_schedule": c.off_schedule,
                                 "recent": [[d.isoformat(), s] for d, s in c.recent],
                                 "has_entry": entry, "no_entry": ne.isoformat() if ne else None}
            if not entry and flagged(c, cfg) and (ne is None or not no_entry_holds(ne, c.recent)):
                hits.append((n, c))
    if hits:
        past = history_index(history if history is not None else (data.historical_playerlog or []),
                             [n for n, _c in hits])
        rows = list(report_rows or [])
        for n, c in hits:
            sat_nights = [d for d, s in c.recent if s]
            out["flags"].append({"player": n, "title": title(n),
                                 "body": body(n, c, past.get(n) or {}, report_reasons(rows, n, sat_nights), cfg),
                                 "counts": c.text(), "last": list(last_count(c, cfg)),
                                 "recent": [[d.isoformat(), s] for d, s in c.recent]})
    return out


def threshold_table(players: dict, shapes: Iterable[tuple]) -> List[dict]:
    """For the result: how many players each (last_second_nights,
    sat_at_least) would flag (entries ignored)."""
    out = []
    for a, b in shapes:
        cfg = {"last_second_nights": a, "sat_at_least": b}
        names = []
        for n, p in players.items():
            c = Counts(recent=[(date.fromisoformat(d), s) for d, s in p["recent"]])
            if flagged(c, cfg):
                names.append(n)
        out.append({"last_second_nights": a, "sat_at_least": b, "flags": len(names), "players": sorted(names)})
    return out
