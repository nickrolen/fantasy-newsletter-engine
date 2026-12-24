"""
season_outcomes.py

Who won what in a season, computed one way.

This used to live in scripts/rollup_season_to_history.py, while
scripts/rollover_leaguehistory.py had its own version that assumed the
postseason was the last two weeks of the season. From 2026-27 the last two
weeks are the CUP, so that version credited the Cup winner as Playoff
Champion and wrote it into LEAGUEHISTORY.xlsx, permanently.

Three different titles come out of a season here and they are not
interchangeable:

    League Champion   best record over the regular season (weeks 1-15 from
                      2026-27, 1-21 before). Decides the draft order and the
                      payouts. This league's real champion.
    Playoff Champion  winner of the bracket -- best-of-3 semifinals and final
                      from 2026-27, single games before it.
    Cup Champion      winner of weeks 22-23. New in 2026-27; earns an extra
                      keeper rather than money. NOT the playoff champion.

Every week boundary comes from league_config via data_loader, so none of it
has to be restated when the format changes again.
"""

from collections import defaultdict
from datetime import date, timedelta

from .data_loader import (
    MANAGERS, cup_winner, is_regular_season_week, regular_season_weeks_for,
    stage_rounds, stage_weeks, uses_three_stage_format,
)


def _scores_by_week(records):
    out = {}
    for mgr, rows in records.get("weekly_scores", {}).items():
        if not isinstance(rows, list):
            continue
        for row in rows:
            week = row.get("week")
            if week is None:
                continue
            out.setdefault(int(week), {})[mgr] = float(row.get("score", 0.0) or 0.0)
    return out


# =============================================================================
# WHICH WEEKS ARE OVER, AND WHO PLAYS WHOM AFTER WEEK 15 (FX3, 12-23)
# =============================================================================
#
# config/SCHEDULE.json's weeks 16-23 hold Yahoo's round robin: the bracket and
# the Cup are seeded, so their pairings are not known until the weeks before
# them are played. They used to wait for a person to edit that file. They are
# worked out here instead, with the bracket's and the Cup's own functions
# (simulator_playoff_odds._seeded_pairs and _play_series, simulator_cup_odds.
# rank_cup and _play_week), and data_loader.load_all_data puts them into
# data.schedule, so every reader of the schedule's pairings gets them.

def _complete(scores):
    """Every manager has a score and somebody scored: a preview or preseason
    build writes a week of zeros into RECORDS.json before it is played."""
    return bool(scores) and set(MANAGERS) <= set(scores) and any(scores[m] for m in MANAGERS)


def last_logged_day(data):
    """The last day LINEUPS covers (a row for every rostered player every
    day, game or not), or None with no logs."""
    lu = getattr(data, "lineups", None)
    if lu is None or not len(lu):
        return None
    return date.fromisoformat(str(lu["date"].astype(str).str[:10].max()))


def final_week_scores(data, week):
    """{manager: score} of a week that is OVER, else None.

    Over = its LAST day is in the daily logs. A week with some of its days
    played is not (its played days are banked by week_state, the rest are
    simulated). The score is RECORDS.json's when the weekly build has recorded
    the week, else the logs' own (week_state's banked points, rounded to the
    cent). A week that is over and cannot be read RAISES (week_state.
    MissingLogDay names the day): it is never played again in a simulation as
    if it had not happened.
    """
    weeks = (getattr(data, "schedule", None) or {}).get("weeks", [])
    entry = next((w for w in weeks if int(w["week"]) == int(week)), None)
    through = last_logged_day(data)
    if entry is None or through is None:
        return None
    end = date.fromisoformat(str(entry["end_date"])[:10])
    if through < end:
        return None
    recorded = _scores_by_week(data.records).get(int(week))
    if _complete(recorded):
        return {m: recorded[m] for m in MANAGERS}
    from .week_state import week_state
    banked = week_state(data, int(week), end + timedelta(days=1), team_projections={}).banked
    return {m: round(float(banked[m]), 2) for m in MANAGERS}


def final_scores(data):
    """{week: {manager: score}} for every week that is over (final_week_scores),
    from week 1 up to the first one that is not."""
    out = {}
    for w in sorted(int(x["week"]) for x in (data.schedule or {}).get("weeks", [])):
        s = final_week_scores(data, w)
        if s is None:
            break
        out[w] = s
    return out


def postseason(season, scores, schedule):
    """{week: {"pairs": [(a, b), (c, d)], "seeds": {manager: seed}}} for every
    bracket and Cup week whose pairing is settled by `scores`, {week:
    {manager: score}} of the weeks that are over. The higher seed is first in
    each pair; the first pair is the one that matters (the final, not the
    third-place series).

        semifinals     once every regular-season week is over
        final, third   once every semifinal week is over
        Cup semifinals once every week before the Cup is over (seeded on total
                       points, ties to the better regular-season finish)
        Cup final      once the Cup semifinal is over

    {} for a season without the three-stage format, or before week 15 is over.
    """
    if not uses_three_stage_format(season):
        return {}
    last = int(regular_season_weeks_for(season))
    if not all(w in scores for w in range(1, last + 1)):
        return {}
    from .data_loader import results_from, standings_order
    from . import simulator_playoff_odds as po, simulator_cup_odds as co
    managers = [m for m in MANAGERS if m in scores[1]] or sorted(scores[1])
    mus = {int(w["week"]): w.get("matchups", []) for w in schedule.get("weeks", [])}
    records, h2h, points = results_from({w: scores[w] for w in range(1, last + 1)}, mus, last)
    order = standings_order(records, h2h, points, managers)
    seeds = {m: i for i, m in enumerate(order, 1)}
    out = {}

    def put(rnd_weeks, pairs, by):
        pairs = [tuple(sorted(p, key=lambda m: by[m])) for p in pairs]
        for w in range(rnd_weeks[0], rnd_weeks[1] + 1):
            out[w] = {"pairs": pairs, "seeds": dict(by)}

    def seeded(stage, name, by):
        rnd = next((r for r in stage_rounds(season, stage) if r["name"] == name), None)
        if rnd is None or not rnd.get("seeds"):
            raise ValueError(f"postseason_format.{stage} has no '{name}' round with seeds")
        return rnd["weeks"], po._seeded_pairs(by, rnd["seeds"])

    def over(first, end):
        return all(w in scores for w in range(first, end + 1))

    if stage_weeks(season, "playoffs"):
        semi_weeks, semis = seeded("playoffs", po.SEMIFINAL_ROUND, seeds)
        put(semi_weeks, semis, seeds)
        if over(*semi_weeks):
            res = po._play_series(semis, semi_weeks, seeds, scores, {}, {})
            final_weeks = po.bracket_rounds(season)[po.FINAL_ROUND]
            put(final_weeks, [tuple(r[0] for r in res), tuple(r[1] for r in res)], seeds)
    cup = stage_weeks(season, "cup")
    if cup and over(1, cup[0] - 1):
        total = {m: sum(scores[w][m] for w in range(1, cup[0])) for m in managers}
        cseeds = co.rank_cup(total, seeds)
        semi_weeks, semis = seeded("cup", co.CUP_SEMIFINAL_ROUND, cseeds)
        put(semi_weeks, semis, cseeds)
        if over(*semi_weeks):
            res = co._play_week(semis, semi_weeks[0], cseeds, scores, {}, {})
            put(co.cup_rounds(season)[co.CUP_FINAL_ROUND],
                [tuple(r[0] for r in res), tuple(r[1] for r in res)], cseeds)
    return out


def with_pairings(season, schedule, post, keep_unsettled=False):
    """A copy of a SCHEDULE.json dict with `post`'s pairings (postseason) in its
    bracket and Cup weeks. One whose pairing is not settled yet has NO matchups
    (the file's are Yahoo's placeholders); keep_unsettled leaves the file's."""
    if not schedule or not uses_three_stage_format(season):
        return schedule
    last = int(regular_season_weeks_for(season))
    weeks = []
    for w in schedule.get("weeks", []):
        n = int(w["week"])
        if n > last and (n in post or not keep_unsettled):
            w = dict(w, matchups=[{"manager_a": a, "manager_b": b} for a, b in post[n]["pairs"]] if n in post else [])
        weeks.append(w)
    return dict(schedule, weeks=weeks)


def postseason_of(data):
    """postseason() for the season `data` holds, on its own logs and RECORDS."""
    from .data_loader import CURRENT_SEASON
    end = next((str(w["end_date"])[:10] for w in (getattr(data, "schedule", None) or {}).get("weeks", [])
                if int(w["week"]) == int(regular_season_weeks_for(CURRENT_SEASON))), None)
    through = last_logged_day(data)
    if end is None or through is None or through < date.fromisoformat(end):
        return {}
    return postseason(CURRENT_SEASON, final_scores(data), data.schedule)


def settle_pairings(data):
    """Put the settled bracket and Cup pairings into data.schedule (load_all_data
    calls it once the logs are read). Returns data."""
    from .data_loader import CURRENT_SEASON
    data.schedule = with_pairings(CURRENT_SEASON, data.schedule, postseason_of(data))
    return data


def paired(season, records, schedule):
    """A SCHEDULE.json dict read straight from the file, with the pairings
    RECORDS.json's own scores settle; every other week as the file has it. For
    the readers that work from the two files (build_matchups, lore)."""
    scores = {w: s for w, s in _scores_by_week(records).items() if _complete(s)}
    return with_pairings(season, schedule, postseason(season, scores, schedule or {}), keep_unsettled=True)


# =============================================================================
# THE WEEK'S SCORES AGAINST YAHOO'S OWN (FX3, 12-23, bug hunt B10)
# =============================================================================
#
# Yahoo's final score for a week can move after the night's log is pulled (the
# NBA corrects a stat line days later) and the league goes by Yahoo's. This
# compares and says so. It changes no score and no result: that is Nick's.

SCORE_TOL = 0.005           # both sides carry two decimals
SCORE_NOTE_MAX = 1.0        # 12-24: under a point and no result changed: a stat correction, noted in the night's
                            # record and never an issue (week 8: Benton 0.45, one missed shot)


def yahoo_week_scores(raw):
    """{manager: points} from Yahoo's scoreboard for one week, the answer to
    ONE call, league.matchups(week): GET league/<league key>/scoreboard;week=N.
    Each team's team_points.total, the team known by its key. Raises on
    anything but every manager once with a number."""
    from .data_loader import manager_for_team
    out = {}
    board = raw["fantasy_content"]["league"][1]["scoreboard"]["0"]["matchups"]
    for i in range(int(board.get("count", 0))):
        teams = board[str(i)]["matchup"]["0"]["teams"]
        for j in range(int(teams["count"])):
            meta, numbers = teams[str(j)]["team"][:2]
            got = {k: v for d in meta if isinstance(d, dict) for k, v in d.items() if k in ("team_key", "name")}
            m = manager_for_team(got.get("name"), team_key=got.get("team_key"))
            if m in out:
                raise ValueError(f"Yahoo's scoreboard has {m} twice")
            out[m] = float(numbers["team_points"]["total"])
    if set(out) != set(MANAGERS):
        raise ValueError(f"Yahoo's scoreboard has {sorted(out)}, not every manager")
    return out


def score_differences(ours, yahoo, pairs):
    """[(manager, our score, Yahoo's)] where they differ, and whether a
    matchup's result does: (differences, result_changes)."""
    diffs = [(m, ours[m], yahoo[m]) for m in MANAGERS if abs(ours[m] - yahoo[m]) > SCORE_TOL]

    def sign(s, a, b):
        d = round(s[a] - s[b], 2)
        return (d > 0) - (d < 0)
    return diffs, any(sign(ours, a, b) != sign(yahoo, a, b) for a, b in pairs)


def check_yahoo_scores(data, league, weeks=None):
    """[{"week", "differences", "result_changes", "text"}] for `weeks` (default:
    the last week that is over), one Yahoo call each. text: one line, starting
    YAHOO SCORE CHECK FAILED (the words nightly.soft_failures reads) when a result
    changes or a score differs by SCORE_NOTE_MAX or more; a smaller difference is
    said in plain words, and opens no issue. [] when no week is over."""
    over = final_scores(data)
    out = []
    for w in (sorted(over)[-1:] if weeks is None else weeks):
        ours = over[int(w)]
        pairs = [(m["manager_a"], m["manager_b"]) for m in data.get_week_matchups(int(w))]
        diffs, flips = score_differences(ours, yahoo_week_scores(league.matchups(int(w))), pairs)
        small = not flips and all(abs(a - b) < SCORE_NOTE_MAX for _m, a, b in diffs)
        text = (f"week {w}: every score matches Yahoo's" if not diffs else
                (f"week {w}, a small correction in Yahoo: " if small else f"YAHOO SCORE CHECK FAILED: week {w}: ")
                + ", ".join(f"{m} {a:,.2f} here and {b:,.2f} in Yahoo" for m, a, b in diffs)
                + (". A RESULT CHANGES" if flips else ". No result changes") + " (nothing was changed here)")
        out.append({"week": int(w), "differences": diffs, "result_changes": flips, "text": text})
    return out


def build_matchups(season_key, records, schedule):
    """Rows in the all_matchups.json schema, in week order. Weeks 16-23 of a
    three-stage season are paired by the seeds (paired), never by the file's
    placeholders.

    Ties leave winner and loser as None. No season on file has one -- scores
    carry two decimals -- but inventing a winner would be worse than saying
    there wasn't one.
    """
    scores = _scores_by_week(records)
    schedule = paired(season_key, records, schedule)
    rows = []
    for wk in sorted(schedule.get("weeks", []), key=lambda w: w.get("week", 0)):
        week = wk.get("week")
        if week is None:
            continue
        week = int(week)
        for mu in wk.get("matchups", []):
            a, b = mu.get("manager_a"), mu.get("manager_b")
            sa = scores.get(week, {}).get(a)
            sb = scores.get(week, {}).get(b)
            if a is None or b is None or sa is None or sb is None:
                continue
            winner = a if sa > sb else b if sb > sa else None
            loser = b if sa > sb else a if sb > sa else None
            rows.append({
                "season": season_key, "week": week,
                "manager_a": a, "manager_b": b,
                "score_a": round(sa, 2), "score_b": round(sb, 2),
                "winner": winner, "loser": loser,
                "margin": round(abs(sa - sb), 2),
            })
    return rows


def _reg_seeds(season_key, rows):
    """{manager: seed} from the rows' regular-season weeks (standings_order)."""
    from .data_loader import results_from, standings_order
    reg = [r for r in rows if is_regular_season_week(season_key, r["week"])]
    scores, mus = {}, {}
    for r in reg:
        a, b = r["manager_a"], r["manager_b"]
        scores.setdefault(r["week"], {}).update({a: r["score_a"], b: r["score_b"]})
        mus.setdefault(r["week"], []).append({"manager_a": a, "manager_b": b})
    records, h2h, points = results_from(scores, mus, max(scores, default=0))
    managers = sorted({m for r in rows for m in (r["manager_a"], r["manager_b"])})
    return {m: i for i, m in enumerate(standings_order(records, h2h, points, managers), 1)}


def _winner_of(row, rule_key, seeds):
    """A postseason week's (winner, loser). A tied one goes to the higher seed
    (tiebreaker_rules.<rule_key>), the simulations' own rule (_week_winner);
    `seeds` is called only for a tie."""
    if row["winner"]:
        return row["winner"], row["loser"]
    from .data_loader import league_rule
    from .simulator_playoff_odds import _week_winner
    a, b = row["manager_a"], row["manager_b"]
    win = _week_winner((a, b), {a: row["score_a"], b: row["score_b"]}, seeds(),
                       league_rule("tiebreaker_rules", rule_key))
    return win, b if win == a else a


def _playoff_placing(season_key, rows):
    """{manager: 1..4} from the bracket, or {} if no bracket was played.

    The final is whichever last-week matchup is between the two managers who
    won in the first bracket week; the other is the consolation game. Derived
    rather than assumed, because the bracket is not always the same weeks and
    from 2026-27 it is six of them.
    """
    span = stage_weeks(season_key, "playoffs")
    if not span:
        return {}
    first, last = span
    def series_winners(lo, hi):
        tally = {}
        for r in rows:
            if not (lo <= r["week"] <= hi):
                continue
            winner, loser = _winner_of(r, "series_week", lambda: _reg_seeds(season_key, rows))
            key = tuple(sorted((r["manager_a"], r["manager_b"])))
            tally.setdefault(key, {})
            tally[key][winner] = tally[key].get(winner, 0) + 1
            tally[key].setdefault(loser, 0)
        out = []
        for (x, y), w in tally.items():
            if w.get(x, 0) == w.get(y, 0):
                continue
            win = x if w.get(x, 0) > w.get(y, 0) else y
            out.append((win, y if win == x else x))
        return out

    # Semifinal round is the first half of the bracket; the final round is
    # whatever is left. For a two-week bracket that is one week each.
    mid = first + (last - first) // 2
    semis = series_winners(first, mid if last > first else first)
    if len(semis) != 2:
        return {}
    advanced = {w for w, _ in semis}
    finals = series_winners(mid + 1 if last > first else last, last)
    placing = {}
    for win, lose in finals:
        if win in advanced and lose in advanced:
            placing[win], placing[lose] = 1, 2
        elif win not in advanced and lose not in advanced:
            placing[win], placing[lose] = 3, 4
    return placing if len(placing) == 4 else {}


def build_standings(season_key, rows):
    """Rows in the all_standings.json schema, plus explicit scope fields.

    WHAT `rank` ACTUALLY MEANS. Checked against all eight stored seasons: it
    is the rank by ALL-GAMES W-L -- regular season and postseason added
    together and sorted. It is not the playoff finish and it is not the
    league title. In 2020-21 it has Nick 1st; Hayden won that bracket. In
    2017-18 it has Nick 2nd and Hayden 3rd; the bracket finished Hayden 2nd
    and Nick 3rd. It coincides with the regular-season order most years,
    which is exactly why nobody noticed.

    That number answers no question this league asks, and from 2026-27 it
    gets worse -- it would blend 15 regular-season games with a six-week
    bracket and a two-week Cup. It is preserved as-is for continuity with the
    eight seasons already written, tagged with `rank_basis` so it can never
    be mistaken again, and joined by the two ranks that mean something:

        regular_season_rank  the League Champion order -- what decides the
                             title, the draft order and the payouts
        playoff_rank         the bracket finish -- the Playoff Champion
    """
    from collections import defaultdict as _dd
    from modules.data_loader import Record, standings_order
    allw = _dd(lambda: [0, 0, 0])   # wins, losses, ties
    regw = _dd(Record)              # regular season W-L-T
    points = _dd(float)
    h2h = _dd(dict)                 # {m: {opp: Record}}, regular season

    def credit(m, opp, outcome):
        regw[m] = regw[m].add(outcome)
        h2h[m][opp] = h2h[m].get(opp, Record()).add(outcome)

    for r in rows:
        points[r["manager_a"]] += r["score_a"]
        points[r["manager_b"]] += r["score_b"]
        in_reg = is_regular_season_week(season_key, r["week"])
        if not r["winner"]:
            allw[r["manager_a"]][2] += 1
            allw[r["manager_b"]][2] += 1
            # a tied regular-season week is a T for both (tiebreaker_rules)
            if in_reg:
                credit(r["manager_a"], r["manager_b"], "tie")
                credit(r["manager_b"], r["manager_a"], "tie")
            continue
        allw[r["winner"]][0] += 1
        allw[r["loser"]][1] += 1
        if in_reg:
            credit(r["winner"], r["loser"], "win")
            credit(r["loser"], r["winner"], "loss")

    managers = sorted(allw)

    # Regular-season rank: wins, then head-to-head AMONG THE TIED GROUP, then
    # total points -- the rule in league_config.tiebreaker_rules, and the same
    # one build_draft_order.py applies.
    #
    # "Among the tied group" is the part that matters and the part that is
    # easy to get wrong. Summing a manager's head-to-head wins against the
    # whole league just recovers their win total and changes nothing, so the
    # tie silently falls through to points. In 2025-26 that would have ranked
    # Garrett 2nd on points when Benton had actually won the season series
    # 4-3 -- and this rank sets the draft order.
    #
    # Since 10-20 this is data_loader.standings_order -- the one ranking rule
    # (winning percentage with a T as half a win, then head-to-head among the
    # tied group, then total points). Its last key used to be the manager's
    # NAME; the rule now raises instead, since the league has no such rule.
    reg_points = _dd(float)
    for r in rows:
        if is_regular_season_week(season_key, r["week"]):
            reg_points[r["manager_a"]] += r["score_a"]
            reg_points[r["manager_b"]] += r["score_b"]
    reg_order = standings_order(dict(regw), dict(h2h), dict(reg_points), managers)
    reg_rank = {m: i for i, m in enumerate(reg_order, 1)}

    placing = _playoff_placing(season_key, rows)

    # The file's own convention: all-games W-L, ties broken on points.
    all_games_order = sorted(managers,
                             key=lambda m: (-allw[m][0], -points[m], m))
    all_games_rank = {m: i for i, m in enumerate(all_games_order, 1)}

    out = []
    for m in managers:
        wins, losses, ties = allw[m]
        out.append({
            "season": season_key,
            "manager": m,
            "rank": all_games_rank[m],
            "rank_basis": "all_games_record",
            "wins": wins,
            "losses": losses,
            "ties": ties,
            "points_for": round(points[m], 1),
            "reg_wins": regw[m].wins,
            "reg_losses": regw[m].losses,
            "reg_ties": regw[m].ties,
            "regular_season_rank": reg_rank[m],
            "playoff_rank": placing.get(m),
        })
    out.sort(key=lambda r: r["rank"])
    return out


def league_champion(standings):
    """The regular-season winner: the League Champion."""
    for row in standings:
        if row.get("regular_season_rank") == 1:
            return row["manager"]
    return None


def playoff_champion(standings):
    """The bracket winner. None when no bracket was played (2019-20)."""
    for row in standings:
        if row.get("playoff_rank") == 1:
            return row["manager"]
    return None


def bracket(places):
    """{"champion", "runner_up", "semifinal_losers": [two]} (modules/money.nets'
    shape) from {manager: playoff place}, 1 to 4; the two semifinal losers may
    share 3. Anything but one 1, one 2 and two lower places RAISES ValueError."""
    by = {}
    for m, p in places.items():
        by.setdefault({1: "champion", 2: "runner_up", 3: "semifinal_losers", 4: "semifinal_losers"}.get(p), []).append(m)
    if {k: len(v) for k, v in by.items()} != {"champion": 1, "runner_up": 1, "semifinal_losers": 2}:
        raise ValueError(f"the bracket's places {sorted(places.values(), key=str)} are not one champion, one runner-up "
                         "and two semifinal losers")
    return {"champion": by["champion"][0], "runner_up": by["runner_up"][0], "semifinal_losers": by["semifinal_losers"]}


def cup_champion(season, rows=None):
    """The Cup winner.

    Read from league_config keeper_rules.cup_winners, because the Cup decides
    next season's keeper counts and that result has to be written down rather
    than re-derived every time. Falls back to deriving it from the weeks 22-23
    matchups when the config has not been filled in yet.
    """
    recorded = cup_winner(season)
    if recorded:
        return recorded
    span = stage_weeks(season, "cup")
    if not span or not rows:
        return None
    first, last = span

    def seeds():
        from .simulator_cup_odds import rank_cup
        total = defaultdict(float)
        for r in rows:
            if r["week"] < first:
                total[r["manager_a"]] += r["score_a"]
                total[r["manager_b"]] += r["score_b"]
        return rank_cup(total, _reg_seeds(season, rows))

    semi_winners = {_winner_of(r, "cup_game", seeds)[0] for r in rows if r["week"] == first}
    for r in rows:
        if r["week"] == last and {r["manager_a"], r["manager_b"]} <= semi_winners:
            return _winner_of(r, "cup_game", seeds)[0]
    return None


def season_outcomes(season, records, schedule):
    """(league_champion, playoff_champion, cup_champion, standings)."""
    rows = build_matchups(season, records, schedule)
    if not rows:
        return None, None, None, []
    standings = build_standings(season, rows)
    return (league_champion(standings), playoff_champion(standings),
            cup_champion(season, rows), standings)
