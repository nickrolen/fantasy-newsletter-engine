"""
absence.py -- A2, the absence model. The one implementation.

simulator_betting (and through week_score_matrices the playoff and Cup
simulators) and marginal_value all call this module. Nothing else in the tree
turns a Yahoo injury tag into missed games.

WHAT IT REPLACES
----------------
INJURY_DECAY, a per-CALENDAR-DAY availability curve drawn independently each
day. It let a player tagged OUT play his next game 20% of the time, made the
same tag cost a Tue/Thu/Sat team less than a Mon/Wed/Fri team, and produced
play-miss-play weeks no real absence has.

THE MODEL
---------
Count the player's OWN TEAM'S games from the tag's anchor date: g1, g2, g3.
Each chain tag is an absorbing chain -- once he plays, the absence is over --
given by P(play g_k | he missed every earlier game), k = 1, 2, 3:

    config/league_config.json absence_chain     Q (least severe), D, O

The numbers live THERE, not here, with their provenance: they are NICK'S
STATED JUDGEMENT (Q and O 2026-10-19, D 2026-10-22) and are NOT MEASURED.
Q's g2 is LOWER than its g1 on purpose: a questionable player who then
actually sat is in worse shape than the tag said. O's g1 is 0.00 by
definition of the tag. See CALIBRATION.

THE THREE-GAME CAP IS A DESIGN INVARIANT, NOT A MEDICAL CLAIM
--------------------------------------------------------------
An absence longer than three games is a KNOWN absence and belongs in
INJURY_OVERRIDES. The two inputs partition the space, so a CHAIN tag alone
never costs more than MAX_TAG_GAMES games. OFS is the one designation that
is not a short-horizon signal, and it is deliberately exempt: it is not a
chain at all (TAGS below).

ONE DRAW, NOT A WALK
--------------------
The chain collapses to a distribution over k = games missed, and the missed
games are always the FIRST k, contiguous. So: draw k once per (simulation,
player, tag), mark his first k team games out. Blocks by construction, no
state carried across days. The distribution is DERIVED from the chain in
code (missed_distribution) -- never typed in a second time.

PRECEDENCE (callers implement steps 1-2 and 7; this module owns 3-6;
amended IA1, Nick 11-28; IA2, 11-29)
------------------------------------------------------------------
  0. an OFS tag                            -> out, every remaining game.
  1. INJURY_OVERRIDES out_weeks / out_from -> out. The tag does not apply.
  2. return_date in return_week            -> out before the date.
                                              After it (not on it), RB5: the
                                              baseline (baseline_applies).
  3. the NBA report, for a game it covers  -> that game: plays / Q's step /
     (his team submitted)                     D's step / a certain miss.
  4. Nick's "plays" entry                  -> from its date, the tag does not
                                              apply (untagged: the rate only).
  4b. a rest night (IJ2, REST NIGHTS)      -> the report has him Out, reason
                                              exactly "Rest": the tag does not
                                              apply after that game.
  5. otherwise a Q/D/O tag                 -> the chain.
  6. Nick's rest entry (IA2)               -> a game 1-5 leave: b2b, his
                                              team's second night is a miss;
                                              1 in N, a keyed 1/N draw; b2b
                                              1 in N (IJ2), that draw on his
                                              team's second nights only.
  6b. a return ramp (RR1, return_ramp)     -> on the same games as 6: his
                                              team's second nights in his first
                                              days back, an extra keyed chance
                                              ("ramp", player, date) OR'd with
                                              6 (TagBlock.rest_missed).
  7. otherwise the caller's per-game rate (with a rest entry: "net" or "keep",
     REST ENTRIES below).
Steps 3-6 are ONE function, plan_games (DECIDED GAMES below); every engine
calls it. Where an out entry (1-2) and the report disagree -- the entry has him
out, the report lists him available, Q or D, or not at all -- the ENTRY wins and
the run says so (nba_injury_report.assess "conflicts": a flag, an issue, a hub
line asking whether to update the entry). An OFS tag with a live "plays" entry
raises (PlaysEntryConflict).
OFS is step 0, ahead of the overrides, because "out for season" is not a week
an override can hand back -- and an override that states a RETURN for him is
a contradiction between the two inputs, so it raises
(check_season_out_override) rather than either input quietly winning.
An override entry that touches the tag's week (out_weeks contains it, it is
the return_week, or out_from falls in it) SUPPRESSES the tag entirely:
Nick's file is the better-informed input (tag_suppressed).

OBSERVED TRUNCATION (for B2's as-of re-simulation)
---------------------------------------------------
Mid-week, the log says what already happened to g1..gn. missed_distribution
takes those outcomes and returns the chain conditioned on them:
  - played some g_j          -> absorbing healthy: 0 more missed;
  - missed g1..gn (n < 3)    -> restart the chain at g_{n+1};
  - missed three or more     -> the chain is spent: 0 more from the tag.
A FRESH tag from a later Yahoo fetch is a new anchor and restarts at g1; the
caller does that by passing the new anchor and no observations.
An O player observed PLAYING g1 is a zero-probability event under the model;
the observation wins and he is healthy.

TAGS -- THE 2026-27 VOCABULARY
------------------------------
Yahoo retired the old designations for 2026-27. The injury set is now
P, Q, D, O, OFS, and only O or OFS may occupy an IL slot. Measured against
the live API on 2026-10-22 (460 players): HEALTHY 390, O 37, Q 30, D 3, and
no GTD, DTD, INJ, IL or IL+ anywhere. Nick ruled on the new set 2026-10-22:

    Q, D, O   drive the chain (config absence_chain), least to most severe
    P         healthy
    OFS       out for season: not a chain at all. A hard out for every
              remaining game, applied by setting his REMAINING PROJECTED GP
              to 0 (effective_projected_gp), so absence_baseline's rate is
              (remaining - 0) / remaining = 1.0 and he misses everything.
              That reuses the hazard instead of adding a special case, and
              it nets against the projection with no double charge.
              MAX_TAG_GAMES DOES NOT APPLY TO IT: that invariant was written
              when every tag was a short-horizon signal, and OFS is the
              first that is not (season_out; missed_distribution refuses it).
    SUSP, NA  no-effect, and LOGGED (NOTE_TAGS). They are not injury
              designations, and the old code mapped both to O -- charging an
              injury-shaped three-game recovery for a suspension, or for a
              player not on an NBA roster at all. Their absence is already
              carried by the baseline hazard, which reads
              (remaining team games - projected_gp): a suspended or
              unrostered player carries a reduced GP, so the hazard charges
              those games automatically, block-shaped, with no tag rule.
              INJURY_OVERRIDES is the backstop when Yahoo's GP has not
              caught up -- which is why each one is named in the build
              output and the report metadata rather than passed over.
    retired   GTD, DTD, INJ, IL, IL+ RAISE, naming the vocabulary change:
              seeing one now means the data source changed.
    anything
    else      RAISES UnmodelledTag. A silent HEALTHY is how Q went
              unmodelled before A2, and how D would halt the 10-26 build.

WHY INJURY_OVERRIDES MATTERS MORE UNDER THIS VOCABULARY
-------------------------------------------------------
A player a week into a six-week injury still shows only O, or even D, and
the chain caps at three games. Measured against the live API 2026-10-22,
free agents that appear in PLAYERLIST, by Yahoo's projected remaining GP:

    HEALTHY   100 players   mean 69.6   range 59-82
    Q           9 players   mean 69.1   range 65-75   <- no discount at all
    O           5 players   mean 64.2   range 55-78   <- about 5 games

So Yahoo's GP partly absorbs an O absence (and the baseline hazard charges
those games), but a Q tag moves it by NOTHING. For a questionable player the
chain's three games are therefore the ENTIRE absence signal in the system,
and a long absence showing as Q is invisible to the engine without an
INJURY_OVERRIDES entry. WEEKLY_WORKFLOW.md says so where that file is
updated.

CALIBRATION (not done; do not guess)
------------------------------------
The chain probabilities are Nick's stated judgement, in config
absence_chain with their provenance. Measuring them from
data/historical/HISTORICAL_PLAYERLOG.json is NOT a measurement waiting to
be taken: the log records is_injured, not the tag that was showing, and the
tags those seasons carried are the retired vocabulary -- so recovering Q and
D from it needs an assumption about how GTD and DTD map onto them. That is
a judgement for Nick (handoff 2026-10-22 sec.5), not this module's to make.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime, timedelta
from typing import Iterable, Optional, Sequence

import numpy as np

from . import crn

# Design invariant: a CHAIN tag alone never costs more than this many games.
# OFS is exempt by construction -- it is not a chain (see TAGS above).
MAX_TAG_GAMES = 3

# Out for season: a hard out for every remaining game, carried by the
# baseline hazard at projected GP 0, never by the chain.
SEASON_OUT_TAGS = frozenset({"OFS"})

# Not an absence signal.
NO_EFFECT_TAGS = frozenset({"HEALTHY"})

# No-effect, but named in the build output and the report metadata: not
# injury designations, and the baseline hazard already carries their games
# through projected GP. Nick, 2026-10-22.
NOTE_TAGS = frozenset({"SUSP", "NA"})

# Retired when Yahoo replaced the vocabulary for 2026-27. These RAISE: one
# of them now means the data source changed, which is worth knowing loudly.
RETIRED_TAGS = frozenset({"GTD", "DTD", "INJ", "IL", "IL+"})

# P (probable) is healthy. Nick, 2026-10-19.
TAG_ALIASES: dict = {"P": "HEALTHY"}


def _validate_chain(probs: Sequence[float]) -> None:
    assert len(probs) == MAX_TAG_GAMES, probs
    assert all(0.0 <= p <= 1.0 for p in probs), probs


def chain_play(config: dict = None) -> dict:
    """config absence_chain: tag -> (p1, p2, p3). Missing raises; there is no
    default, and the probabilities are not duplicated in code."""
    if config is None:
        from .data_loader import _LEAGUE_CONFIG as config
    try:
        raw = config["absence_chain"]
    except KeyError:
        raise KeyError("config/league_config.json has no absence_chain; the chain "
                       "probabilities have no built-in default") from None
    out = {}
    for tag, probs in raw.items():
        if tag.startswith("_"):
            continue
        probs = tuple(float(x) for x in probs)
        _validate_chain(probs)
        out[tag.upper()] = probs
    if not out:
        raise KeyError("config/league_config.json absence_chain lists no tags")
    return out


# P(play g_k | missed every earlier game in the chain), k = 1, 2, 3.
CHAIN_PLAY = chain_play()


class UnmodelledTag(ValueError):
    """A Yahoo tag the absence model has no rule for."""


class SeasonOutConflict(ValueError):
    """OFS says the season is over for him; an override says he is coming back."""


def normalised_tag(status) -> str:
    """The tag as the model names it: upper-case, trimmed, aliases applied."""
    s = str(status if status is not None else "HEALTHY").upper().strip() or "HEALTHY"
    return TAG_ALIASES.get(s, s)


def tag_kind(status) -> str:
    """'chain', 'season_out' or 'none'. Anything else RAISES."""
    s = normalised_tag(status)
    if s in CHAIN_PLAY:
        return "chain"
    if s in SEASON_OUT_TAGS:
        return "season_out"
    if s in NO_EFFECT_TAGS or s in NOTE_TAGS:
        return "none"
    if s in RETIRED_TAGS:
        raise UnmodelledTag(
            f"injury tag {status!r} was retired when Yahoo replaced the injury "
            f"vocabulary for 2026-27. The designations are now "
            f"{', '.join(sorted(CHAIN_PLAY) + sorted(SEASON_OUT_TAGS) + ['P']) }, with "
            f"{', '.join(sorted(NOTE_TAGS))} separate and no-effect. Seeing {s} now means "
            "the data source changed: check modules/fetch_injury_statuses.py "
            "(normalize_injury_status) before mapping it to anything.")
    raise UnmodelledTag(
        f"injury tag {status!r} has no absence rule. The 2026-27 designations are "
        f"{', '.join(sorted(CHAIN_PLAY) + sorted(SEASON_OUT_TAGS) + ['P'])}; "
        f"{', '.join(sorted(NOTE_TAGS))} are no-effect. Add it to config "
        "absence_chain (a chain), or to modules/absence.py SEASON_OUT_TAGS, "
        "NO_EFFECT_TAGS, NOTE_TAGS or TAG_ALIASES.")


def chain_tag(status) -> Optional[str]:
    """The chain this tag drives, or None.

    None means NO CHAIN, which is not the same as no absence: OFS returns
    None here and is a season-long out through the baseline hazard
    (season_out, effective_projected_gp). Raises UnmodelledTag for a tag with
    no rule -- a silent HEALTHY is how Q went unmodelled before A2.
    """
    return normalised_tag(status) if tag_kind(status) == "chain" else None


def season_out(status) -> bool:
    """He plays no more games this season (OFS)."""
    return tag_kind(status) == "season_out"


def effective_projected_gp(status, projected_gp) -> float:
    """His pre-season projected GP, or 0 for a season-long out.

    This is the whole of OFS's implementation: at 0 the durability miss rate
    is 1.0, so he misses every remaining game, and his expected misses are
    exactly his remaining games -- with no double charge.
    """
    return 0.0 if season_out(status) else float(projected_gp or 0.0)


def noted_tags(statuses: dict) -> list:
    """['Player (SUSP)', ...] -- the no-effect tags that are not injury
    designations. Not fatal; named so Nick can judge whether an
    INJURY_OVERRIDES entry is warranted (2026-10-22)."""
    out = []
    for name in (statuses or {}):
        if normalised_tag(statuses[name]) in NOTE_TAGS:
            out.append(f"{name} ({str(statuses[name]).strip().upper()})")
    return sorted(out)


def _stated_return(return_week=None, return_date=None, return_games=None) -> str:
    return ", ".join(f"{k}={v!r}" for k, v in
                     (("return_week", return_week), ("return_date", return_date),
                      ("return_games", return_games)) if v)


SEASON_OUT_FLAG = "--allow-season-out-conflict"


def _season_out_conflict_message(lines) -> str:
    return (
        "out-for-season tag against a stated return in config/INJURY_OVERRIDES.json: " +
        "; ".join(lines) + ". One of the two inputs is stale, and nothing here guesses "
        f"which. If Yahoo has not caught up -- a player cleared to return whose tag still "
        f"says OFS -- pass {SEASON_OUT_FLAG}: the OVERRIDE WINS (the better-informed "
        "input, as everywhere else in the precedence chain), the run continues, and the "
        "conflict is recorded in the report metadata and the point-in-time capture. If the "
        "season really is over for him, clear the return from the overrides file instead.")


def season_out_conflict_line(player: str, status, return_week=None, return_date=None,
                             return_games=None) -> str:
    return (f"{player} is tagged {str(status).strip().upper()} but the overrides file returns "
            f"him ({_stated_return(return_week, return_date, return_games)})")


def check_season_out_override(player: str, status, return_week=None,
                              return_date=None, return_games=None) -> None:
    """OFS plus an INJURY_OVERRIDES entry that returns him is a contradiction
    between the two inputs. Raise rather than silently pick one: a plain
    `out_weeks` entry agrees with OFS and is fine, a stated RETURN does not.

    This is the engines' backstop. A build resolves the conflict at its
    boundary instead (resolve_season_out_conflicts), where the escape flag and
    the recording live, so by the time a simulator runs there is nothing left
    to raise about.
    """
    if not season_out(status):
        return
    if return_week is None and return_date is None and not return_games:
        return
    raise SeasonOutConflict(_season_out_conflict_message(
        [season_out_conflict_line(player, status, return_week, return_date, return_games)]))


def season_out_conflicts(statuses: dict, projections) -> list:
    """Every OFS tag an INJURY_OVERRIDES entry states a return for.

    projections: name -> anything carrying return_week / return_date /
    return_games (a PlayerProjection, an MVPlayer). Names resolve through
    PlayerIndex, so a Yahoo respelling cannot hide a conflict.
    """
    from .data_loader import PlayerIndex
    idx = projections if isinstance(projections, PlayerIndex) else PlayerIndex(projections or {})
    out = []
    for name in (statuses or {}):
        if not season_out(statuses[name]):
            continue
        p = idx.get(name)
        if p is None:
            continue
        rw, rd, rg = (getattr(p, "return_week", None), getattr(p, "return_date", None),
                      getattr(p, "return_games", None))
        if rw is None and rd is None and not rg:
            continue
        out.append({
            "player": str(idx.canonical(name) or name),
            "status_key": name,
            "tag": str(statuses[name]).strip().upper(),
            "stated_return": _stated_return(rw, rd, rg),
            "resolution": ("the override wins: the tag was dropped for this run, so "
                           "config/INJURY_OVERRIDES.json governs his absence"),
            "line": season_out_conflict_line(name, statuses[name], rw, rd, rg),
        })
    return sorted(out, key=lambda c: c["player"])


def resolve_season_out_conflicts(statuses: dict, projections, allow: bool = False) -> tuple:
    """(statuses to simulate, conflicts). Raises unless `allow`.

    When allowed, the OFS tag is DROPPED for the run -- replaced by HEALTHY, so
    the overrides file alone decides his absence and the baseline hazard carries
    the rest of his season from his projected GP. Dropping the key instead would
    read as "Yahoo gave no status for him", which is a different fact.
    """
    conflicts = season_out_conflicts(statuses, projections)
    if not conflicts:
        return statuses, []
    if not allow:
        raise SeasonOutConflict(_season_out_conflict_message([c["line"] for c in conflicts]))
    from .data_loader import PlayerIndex
    plain = dict(dict.items(statuses))
    for c in conflicts:
        # replace the key AS STORED, so one spelling does not become two
        plain[c["status_key"]] = "HEALTHY"
    return PlayerIndex(plain), conflicts


def check_tags(statuses: dict, players: Iterable[str]) -> None:
    """Raise once, naming every simulated player whose tag is unmodelled."""
    bad, why = [], []
    for n in players:
        if n not in statuses:
            continue
        try:
            tag_kind(statuses[n])
        except UnmodelledTag as e:
            bad.append(f"{n} ({statuses[n]})")
            why.append(str(e))
    if bad:
        raise UnmodelledTag(
            "no absence rule for these tags: " + ", ".join(sorted(bad)) + ". " + why[0])


class UnresolvedTagName(ValueError):
    """A tag whose player name matches no rostered player."""


def resolve_tags(statuses: dict, rostered: Iterable[str]) -> tuple:
    """(statuses keyed by the ROSTER's spelling, healthy names that matched
    nobody, rostered players with no status).

    Every name goes through data_loader.PlayerIndex -- accents, suffixes and
    Yahoo's initials ("S. Gilgeous-Alexander", 10-05). A NON-HEALTHY tag whose
    name resolves to no rostered player RAISES: dropping it would price that
    player healthy, which is how the 10-21 spelling bug hid. A HEALTHY name
    that matches nobody costs nothing and is returned for the record, as are
    rostered players Yahoo gave no status (a roster file out of sync).
    """
    from .data_loader import PlayerIndex
    roster = PlayerIndex({n: n for n in rostered})
    out = PlayerIndex()
    bad, unmatched, clash = [], [], []
    for name, status in (statuses or {}).items():
        key = roster.canonical(name)
        st = str(status if status is not None else "HEALTHY").upper().strip() or "HEALTHY"
        if key is None:
            (unmatched if st == "HEALTHY" else bad).append(f"{name} ({status})" if st != "HEALTHY" else name)
            continue
        if key in dict.keys(out) and str(dict.__getitem__(out, key)).upper() != st:
            clash.append(f"{key}: {dict.__getitem__(out, key)} vs {status} (from {name})")
        out[key] = status
    if bad or clash:
        msg = []
        if bad:
            msg.append("injury tags for players matching no rostered player: " + ", ".join(sorted(bad)) +
                       ". Either the spelling is beyond data_loader.PlayerIndex (add the case) or "
                       "config/ROSTERS.json is missing the player (sync transactions).")
        if clash:
            msg.append("two Yahoo names resolve to one rostered player with different tags: " +
                       "; ".join(clash))
        raise UnresolvedTagName(" ".join(msg))
    missing = sorted(n for n in dict.keys(roster) if n not in dict.keys(out))
    return out, sorted(unmatched), missing


def missed_distribution(tag: str, observed: Sequence[bool] = ()) -> tuple:
    """P(he misses exactly r MORE games from the tag), r = 0..MAX_TAG_GAMES.

    Derived from CHAIN_PLAY. `observed` is played/missed for g1..gn in order,
    already resolved (B2). With no observations this is the full distribution
    of games missed, the first r games, contiguous.
    """
    if tag not in CHAIN_PLAY:
        raise UnmodelledTag(
            f"{tag!r} is not a chain tag, so it has no games-missed distribution. "
            f"OFS is a season-long out carried by the baseline hazard "
            f"(effective_projected_gp), deliberately exempt from MAX_TAG_GAMES.")
    probs = CHAIN_PLAY[tag]
    _validate_chain(probs)
    n = 0
    for played in observed:
        if played:                          # absorbing: the absence is over
            return (1.0,) + (0.0,) * MAX_TAG_GAMES
        n += 1
    if n >= MAX_TAG_GAMES:                  # chain spent; g4 onward is 1.00
        return (1.0,) + (0.0,) * MAX_TAG_GAMES
    out = [0.0] * (MAX_TAG_GAMES + 1)
    still_out = 1.0
    for r, k in enumerate(range(n, MAX_TAG_GAMES)):
        out[r] = still_out * probs[k]       # plays g_{k+1} after r more misses
        still_out *= 1.0 - probs[k]
    out[MAX_TAG_GAMES - n] += still_out     # missed through g3; g4 is certain
    total = sum(out)
    assert abs(total - 1.0) < 1e-12, (tag, observed, out)
    return tuple(out)


def expected_missed(tag: str, observed: Sequence[bool] = ()) -> float:
    return sum(r * p for r, p in enumerate(missed_distribution(tag, observed)))


def missed_from_uniform(u, tag: str, observed: Sequence[bool] = ()):
    """Inverse CDF: uniform(s) in [0,1) -> games missed. Scalar or ndarray."""
    cdf = np.cumsum(missed_distribution(tag, observed))
    cdf[-1] = 1.0
    k = np.searchsorted(cdf, np.asarray(u, dtype=float), side="right")
    k = np.minimum(k, MAX_TAG_GAMES)
    return int(k) if np.ndim(k) == 0 else k


def keyed_uniforms(seed, player: str, anchor: date, n: int) -> np.ndarray:
    """Common random numbers: n uniforms keyed by (seed, "absence", player,
    anchor), via modules/crn.py -- the one CRN implementation. The anchor
    stands for the tag's week; the iteration is the array position.
    """
    return crn.keyed_uniforms(seed, "absence", player, anchor, n=n)


def team_games_from(anchor: date, team_dates: Iterable[date]) -> list:
    """The team's game dates on or after the anchor, ascending."""
    return sorted(d for d in set(team_dates) if d >= anchor)


def missed_dates(games_from_anchor: Sequence[date], k: int) -> frozenset:
    """The first k of his team's games -- the block he misses."""
    return frozenset(list(games_from_anchor)[:int(k)])


# --- overrides (precedence steps 1-2) ---------------------------------------

def parse_out_from(value) -> Optional[date]:
    """INJURY_OVERRIDES out_from: YYYY-MM-DD or null. A malformed date RAISES
    (return_date's silent ignore is the trap this field does not repeat)."""
    if value in (None, ""):
        return None
    if isinstance(value, date):
        return value
    try:
        return date.fromisoformat(str(value).strip())
    except ValueError:
        raise ValueError(f"INJURY_OVERRIDES out_from {value!r} is not YYYY-MM-DD")


def parse_return_date(value, player: str = None) -> Optional[date]:
    """INJURY_OVERRIDES return_date: YYYY-MM-DD (a longer ISO string is read
    by its first ten characters), a date, or null. A malformed date RAISES,
    naming the player. The ONE parser for return_date: every site that reads
    one goes through here, so none can treat a typo as "fully available"
    (schedule_strength did, until 10-28)."""
    if value in (None, ""):
        return None
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    try:
        return date.fromisoformat(str(value).strip()[:10])
    except ValueError:
        who = f" for {player}" if player else ""
        raise ValueError(f"INJURY_OVERRIDES return_date {value!r}{who} is not YYYY-MM-DD "
                         "(config/INJURY_OVERRIDES.json)") from None


def out_from_applies(d: date, week_start: date, out_from: Optional[date]) -> bool:
    """out_from: unavailable on and after it, within ITS fantasy week.

    True when out_from falls in the week that starts at week_start and d is
    on or after it. The mirror of return_date; together they bound any
    within-week window.
    """
    return out_from is not None and week_start <= out_from <= d


def tag_suppressed(week: int, week_dates: Sequence[date], out_weeks=(),
                   return_week=None, out_from: Optional[date] = None) -> bool:
    """An INJURY_OVERRIDES entry touching the tag's week overrides the tag."""
    if week in set(out_weeks or ()):
        return True
    if return_week is not None and return_week == week:
        return True
    if out_from is not None and week_dates and min(week_dates) <= out_from <= max(week_dates):
        return True
    return False


def override_governs(week, week_dates: Sequence[date], out_weeks=(), return_week=None,
                     out_from: Optional[date] = None) -> bool:
    """An INJURY_OVERRIDES entry touches this week, so it -- not the tag, not
    the baseline -- decides the player's availability in it."""
    return tag_suppressed(week, week_dates, out_weeks, return_week, out_from)


def baseline_applies(week, d: date, week_dates: Sequence[date], out_weeks=(), return_week=None,
                     return_date=None, out_from: Optional[date] = None, *,
                     player: str = None) -> bool:
    """Does the baseline hazard (precedence step 7) apply to this player on
    game day d of `week`? Per GAME, where override_governs is per WEEK.

    It is `not override_governs(...)`, EXCEPT True on a game of his RETURN
    WEEK strictly AFTER his return_date: RB4's reading B (claude/
    RB4_RESULT_2026-12-09.md: history's returners missed 16.8% of those
    games, which the engine priced as certain plays), built by RB5 (Nick
    12-09: "I say yes, if you agree"). There he misses at his plain rate:
    the stationary chain's own draws (BaselineBlocks), like any other game
    no entry decides.

    Unchanged (RB5, pinned by tests/test_rb5_return_week_baseline.py):
      - the return-date game itself: a certain play (RB4 scored only the
        games after it); games before it: out (the callers' eligibility);
      - a return_games entry without a date: its pro-rate, and no baseline
        anywhere in that week;
      - an out_weeks week, and a week with out_from inside it: governed
        whole (no baseline);
      - tags: tag_suppressed stays per week, so a Q/D/O tag stays
        suppressed for the whole return week;
      - the chain's start: override_absence still counts every game of the
        return week as governed, so an entry player keeps the STATIONARY
        start through his return week (RB2), even with the anchor after his
        return date (a healthy start there would be RB4's H, not chosen).
    override_governs stays the per-week answer for its other readers (the
    tag gate, the state hash, the calibration log, team health).

    return_date goes through parse_return_date, the one parser (a malformed
    date raises, naming `player`). d must be a day of week_dates' span: a
    caller asking about another week's day RAISES."""
    if week_dates and not (min(week_dates) <= d <= max(week_dates)):
        raise ValueError(f"baseline_applies: {d} is not in week {week} "
                         f"({min(week_dates)} to {max(week_dates)})")
    if not override_governs(week, week_dates, out_weeks, return_week, out_from):
        return True
    if return_week is None or return_week != week or week in set(out_weeks or ()):
        return False
    if out_from is not None and tag_suppressed(week, week_dates, (), None, out_from):
        return False                    # an out_from inside the week governs it whole
    rd = parse_return_date(return_date, player)
    return rd is not None and d > rd


# =============================================================================
# DECIDED GAMES (IA1, Nick 11-28): the NBA report for the game it covers, and
# Nick's "plays" entry -- the one place either becomes a chain
# =============================================================================
#
# THE NBA REPORT DECIDES THE GAME IT COVERS (precedence step 3). The league
# office files a report per game the day before and on game day
# (modules/nba_injury_report). Once the report covering a game has been read
# and his team SUBMITTED for it (it is not in the report's not_submitted list),
# his status there decides that one game, ahead of Yahoo's tag:
#
#     not listed, Available, Probable  -> "plays"   (he plays it)
#     Questionable                     -> "Q"       Q's chain step for that game
#     Doubtful                         -> "D"       D's chain step for that game
#     Out                              -> "O"       a certain miss
#
# A team that did not submit gives no information: Yahoo's tag stands. Only the
# games a filed report covers are decided; later games keep Yahoo's tag and its
# chain. A "plays" game is an observation in advance: the chain ends there (he
# is healthy afterwards, as when the logs see him play). Q or D replace that
# game's step and the chain goes on from it. The verdicts are worked out once a
# run (nba_injury_report.assess), recorded with the run's tags (Tags.decided)
# and read from there by every consumer.
#
# "PLAYS" ENTRIES (precedence step 4). Nick's call the other way: "<player>
# plays from <date>". From that date Yahoo's Q/D/O tag does not apply -- the
# player is untagged, the baseline rate only. It never overrules the report (a
# filed report that has him Out still means out) or OFS (an entry plus OFS
# raises, as an out entry's return plus OFS does). It expires on its own,
# whichever comes first: Yahoo changes his tag (a new tag, or a cleared one),
# a filed report lists him Out on or after its date, or absence_plays_entry.expires_after_days after
# its date (plays_entry_state). Whether it is live is judged once a run, at the
# report step, and recorded with the tags (Tags.decided["plays"]).

# REST NIGHTS (IJ2, Nick 12-21: "when a guy is out for rest and presumably will
# play the next game after"; claude/REST_NIGHTS_2026-12-21.md). When the latest
# NBA report that lists him has him Out with a reason of exactly REST_REASON,
# he misses THAT GAME ONLY: Yahoo's chain stops there, the same effect as a
# "plays" entry from his team's next game. Automatic: no entry is written. Judged once
# a run by nba_injury_report.assess, recorded with the tags as
# Tags.decided["rest_out"] {player: {"night", "back"}} (YYYY-MM-DD: the game he
# rests, his team's next one), and read by every engine through decided_index /
# decided_for, which hand it on as the day his tag stops applying (plays_dates). A back-to-back's second night Out for
# "... Management", its first not Out, is one too (Nick 12-31). "Management" on any other night and every other reason
# keep the chain. What wins over it: Nick's injury entry (its weeks have no
# tag), his "plays" entry (its own date stands), his rest entry (it still
# decides the games after), and a later report that lists him.

REPORT_VERDICTS = ("plays", "Q", "D", "O")
REST_REASON = "Rest"            # the report's reason, exactly (IJ2; and a managed back-to-back, 12-31: nba_injury_report.rest_listings)
# the report's printed statuses (nba_injury_report.STATUSES) -> a verdict
REPORT_STATUS_VERDICT = {"Available": "plays", "Probable": "plays", "Questionable": "Q",
                         "Doubtful": "D", "Out": "O"}
NOT_LISTED = "plays"            # his team submitted and he is not on it


class PlaysEntryConflict(ValueError):
    """A "plays" entry against OFS: one of Nick's inputs is stale."""


class AfterRest(date):
    """IJ2: a plays_from that a REST NIGHT made (his team's next game), not an
    entry of Nick's: the same day to every engine, other words in a line's
    basis. night: the game he rests."""

    night: date = None

    def __reduce__(self):
        return after_rest, (self.night.isoformat(), self.isoformat())


def after_rest(night, back) -> AfterRest:
    """The day Yahoo's tag stops applying after a rest night: `back`, his team's
    next game."""
    n, b = (date.fromisoformat(str(x)[:10]) for x in (night, back))
    if b <= n:
        raise ValueError(f"a rest night's next game {b} is not after the night {n}")
    out = AfterRest(b.year, b.month, b.day)
    out.night = n
    return out


def rest_night_text(night: date, today: Optional[date] = None) -> str:
    """The words for a rest night, everywhere a status is shown: "Out tonight:
    rest" on the day; before it (or with no day given) "Out Wed 12-23: rest";
    after it "Rested Mon 12-21: that game only"."""
    if today is not None and night == today:
        return "Out tonight: rest"
    day = f"{night:%a} {night.month:02d}-{night.day:02d}"
    return f"Rested {day}: that game only" if today is not None and night < today else f"Out {day}: rest"


def report_verdict(status) -> str:
    """The NBA report's printed status -> "plays" | "Q" | "D" | "O". Anything
    else RAISES: a status this reader does not know decides nothing."""
    s = str(status or "").strip()
    v = REPORT_STATUS_VERDICT.get(s)
    if v is None:
        raise UnmodelledTag(f"NBA report status {status!r} has no verdict; known: "
                            f"{', '.join(REPORT_STATUS_VERDICT)} (and not listed: plays)")
    return v


def verdict_step(verdict: str, position: int) -> float:
    """P(he plays this game | he missed every earlier game of its chain) when
    the report decides it: 1 for "plays", 0 for "O", Q's or D's chain step at
    the game's position (0 = the chain's first game)."""
    if verdict == "plays":
        return 1.0
    if verdict == "O":
        return 0.0
    if verdict not in ("Q", "D"):
        raise UnmodelledTag(f"report verdict {verdict!r} is not one of {REPORT_VERDICTS}")
    if not 0 <= int(position) < MAX_TAG_GAMES:
        raise ValueError(f"a {verdict} verdict at chain position {position}: a chain has "
                         f"{MAX_TAG_GAMES} games")
    return CHAIN_PLAY[verdict][int(position)]


def missed_distribution_steps(probs: Sequence[float], observed: Sequence[bool] = ()) -> tuple:
    """missed_distribution for an explicit chain: probs[k] = P(play g_{k+1} |
    missed every earlier game), k = 0..MAX_TAG_GAMES-1. The same arithmetic,
    term for term, so a tag's own steps give exactly missed_distribution(tag)."""
    probs = tuple(float(p) for p in probs)
    _validate_chain(probs)
    n = 0
    for played in observed:
        if played:
            return (1.0,) + (0.0,) * MAX_TAG_GAMES
        n += 1
    if n >= MAX_TAG_GAMES:
        return (1.0,) + (0.0,) * MAX_TAG_GAMES
    out = [0.0] * (MAX_TAG_GAMES + 1)
    still_out = 1.0
    for r, k in enumerate(range(n, MAX_TAG_GAMES)):
        out[r] = still_out * probs[k]
        still_out *= 1.0 - probs[k]
    out[MAX_TAG_GAMES - n] += still_out
    total = sum(out)
    assert abs(total - 1.0) < 1e-12, (probs, observed, out)
    return tuple(out)


def missed_from_steps(u, probs: Sequence[float], observed: Sequence[bool] = ()):
    """missed_from_uniform for an explicit chain (missed_distribution_steps)."""
    cdf = np.cumsum(missed_distribution_steps(probs, observed))
    cdf[-1] = 1.0
    k = np.searchsorted(cdf, np.asarray(u, dtype=float), side="right")
    k = np.minimum(k, MAX_TAG_GAMES)
    return int(k) if np.ndim(k) == 0 else k


@dataclass(frozen=True)
class ChainRun:
    """One absorbing chain over a block of his games: he misses the first k.
    games: its dates, in order. probs: P(play | missed every earlier one),
    padded with 1.0 to MAX_TAG_GAMES. observed: the logs' outcomes for its
    first len(observed) games (the tag's own chain only). source: "tag" (Yahoo's
    chain, drawn from its own key) or "report" (a chain the report starts,
    keyed by its first game). custom: probs are not the tag's own steps."""
    games: tuple
    probs: tuple
    observed: tuple = ()
    source: str = "tag"
    custom: bool = False


@dataclass(frozen=True)
class GamePlan:
    """What decides each of one player's games beyond the baseline, for one
    run. rest_nights (IJ2): a "b2b 1 in N" entry's ((second night, 1/N), ...),
    on the games nothing above decides: a keyed chance each, not a certain miss.
    runs: the chains (Yahoo's first, then any the report starts). out:
    the report's Outs (certain misses, ahead of everything but OFS and Nick's
    out entries). plays: the report's "plays" games (he plays: no tag, no
    baseline). tagged: whether Yahoo's chain is still live at his first open
    game, for where his baseline chain starts (absence.tagged's role).
    notes: one line per decision, for the line's basis. rest / rest_p (IA2):
    a rest entry's nights (b2b) or chance per game (1 in N), on the games the
    chains and the report leave (REST ENTRIES)."""
    runs: tuple = ()
    out: frozenset = frozenset()
    plays: frozenset = frozenset()
    tagged: bool = False
    notes: tuple = ()
    rest: frozenset = frozenset()     # IA2: b2b second nights nothing above decides -- certain misses
    rest_p: float = 0.0               # IA2: "1 in N": P(he sits) on each game nothing above decides
    rest_nights: tuple = ()           # IJ2: "b2b 1 in N": ((night, P(he sits)), ...), second nights only


def plan_games(tag: Optional[str], chain_games: Sequence[date], observed: Sequence[bool],
               open_from: date, verdicts: dict = None, plays_from: Optional[date] = None,
               rest: Optional[dict] = None, team_games: Sequence[date] = ()) -> GamePlan:
    """THE ONE FUNCTION: what decides each of one player's games, given

      tag          Yahoo's chain tag (Q, D, O) or None -- after an
                   INJURY_OVERRIDES entry suppressed it (tag_suppressed);
      chain_games  his team's first MAX_TAG_GAMES games from the tag's anchor;
      observed     the logs' outcomes for the chain games before open_from (all
                   of them, or () when the logs miss one);
      open_from    the first day not yet played (the window's start);
      verdicts     {date: "plays"|"Q"|"D"|"O"}: the NBA report on his team's
                   covered games (Tags.decided["nba_report"]); days before
                   open_from are ignored (the logs decide them);
      plays_from   a live "plays" entry's date (or, IJ2, his team's next game
                   after a rest night: AfterRest), or None;
      rest         a live rest entry's shape (rest_spec), or None (IA2);
      team_games   his team's game dates (the season), for a b2b rest entry.

    Yahoo's chain runs over its games before plays_from. On a game the report
    covers, the verdict replaces that game's step; a "plays" ends the chain
    (later uncovered chain games read as played, as after a game the logs saw
    him play). Covered games the chain does not decide -- after the chain, after
    a "plays" in it, on or after plays_from, or for an untagged player -- start
    a chain of their own: consecutive Q/D/O games, each at its position's step,
    a "plays" game played. With no verdicts and no plays entry this is Yahoo's
    chain exactly (one run, its own steps, custom False).

    A rest entry (step 6) takes the games none of that decides -- not a chain's
    game (Yahoo's, observed or open, or one the report starts) and not a game
    the report covers: b2b -> its second nights from open_from (GamePlan.rest);
    1 in N -> rest_p = 1/N (entry_available skips the decided games itself);
    b2b 1 in N (IJ2) -> rest_nights, 1/N on each of those second nights.
    No rest entry: rest empty, rest_p 0 -- the plan exactly as before."""
    V = {d: v for d, v in (verdicts or {}).items() if d >= open_from}
    for d, v in V.items():
        if v not in REPORT_VERDICTS:
            raise UnmodelledTag(f"report verdict {v!r} on {d} is not one of {REPORT_VERDICTS}")
    runs, used, notes = [], set(), []
    out = {d for d, v in V.items() if v == "O"}
    plays = {d for d, v in V.items() if v == "plays"}
    tagged = False
    if tag is not None:
        own = CHAIN_PLAY[tag]
        G = list(chain_games)
        if plays_from is not None:
            cut = [g for g in G if g >= plays_from]
            G = [g for g in G if g < plays_from]
            if cut:
                notes.append(f"NBA report: out for rest {plays_from.night.isoformat()}, that game only "
                             f"({tag} no longer applies)" if isinstance(plays_from, AfterRest) else
                             f"Commissioner's call: plays from {plays_from.isoformat()} "
                             f"({tag} no longer applies)")
        obs = tuple(bool(x) for x in observed)[:len(G)]
        probs = list(own)
        games, absorbed = [], any(obs)
        first_open = None
        for i, g in enumerate(G):
            if i < len(obs):
                games.append(g)
                continue
            if first_open is None:
                first_open = g
            v = V.get(g)
            if absorbed:
                if v is not None:
                    continue                        # the report decides it below
                games.append(g)                     # healthy after: reads as played
                continue
            games.append(g)
            if v is not None:
                used.add(g)
                probs[i] = verdict_step(v, i)
                notes.append(f"NBA report: {_verdict_text(v)} {g.isoformat()}")
                if v == "plays":
                    absorbed = True
        if games:
            custom = tuple(probs) != tuple(own)
            runs.append(ChainRun(tuple(games), tuple(probs), obs, "tag", custom))
        tagged = (bool(G) and not (plays_from is not None and plays_from <= open_from)
                  and not (first_open is not None and V.get(first_open) == "plays"))
    cur = None
    for d in sorted(V):
        if d in used:
            continue
        v = V[d]
        if v == "plays":
            cur = None
            continue
        if cur is None:
            cur = ([], [])
            runs.append(cur)
        cur[0].append(d)
        cur[1].append(verdict_step(v, len(cur[0]) - 1))
        notes.append(f"NBA report: {_verdict_text(v)} {d.isoformat()}")
    runs = [r if isinstance(r, ChainRun) else
            ChainRun(tuple(r[0]), tuple(r[1]) + (1.0,) * (MAX_TAG_GAMES - len(r[1])), (), "report", True)
            for r in runs]
    for d in sorted(plays - used):
        notes.append(f"NBA report: {_verdict_text('plays')} {d.isoformat()}")
    rest_nights, rest_p, chances = frozenset(), 0.0, ()
    if rest:
        spec = rest_spec(rest)
        decided_days = set(V) | {g for r in runs for g in r.games}
        if spec["kind"] == "one_in":
            rest_p = rest_probability(spec)
        else:
            seconds = frozenset(d for d in b2b_second_nights(team_games)
                                if d >= open_from and d not in decided_days)
            if spec["kind"] == "b2b":
                rest_nights = seconds
            else:                                   # IJ2: a chance on each of them
                chances = tuple((d, rest_probability(spec)) for d in sorted(seconds))
        notes.append(f"Commissioner's call: {rest_text(spec)}")
    return GamePlan(tuple(runs), frozenset(out), frozenset(plays), bool(tagged), tuple(notes),
                    rest_nights, rest_p, chances)


def _verdict_text(v: str) -> str:
    return {"plays": "available", "Q": "questionable", "D": "doubtful", "O": "out"}[v]


def plays_expiry_days(config: dict = None) -> int:
    """config absence_plays_entry.expires_after_days; missing raises."""
    if config is None:
        from .data_loader import _LEAGUE_CONFIG as config
    try:
        n = config["absence_plays_entry"]["expires_after_days"]
    except KeyError:
        raise KeyError("config/league_config.json has no absence_plays_entry.expires_after_days: "
                       "a plays entry's expiry has no built-in default") from None
    if isinstance(n, bool) or not isinstance(n, int) or n < 1:
        raise ValueError(f"absence_plays_entry.expires_after_days must be a whole number of days >= 1, not {n!r}")
    return n


def plays_entry_state(entry: dict, tag_now, verdicts: dict, today: date,
                      expires_after_days: int = None) -> tuple:
    """("live" | "expired" | "inert", why). One "plays" entry on the run's day.

      expired: today is expires_after_days or more after plays_from; Yahoo's
               tag is not the one he had when the entry was set (a new tag or
               a cleared one); or a filed report (verdicts, his covered games
               from today and from plays_from) lists him Out;
      inert:   his tag is unknown this run (not in Yahoo's lists): nothing
               applies it and nothing expires it but the date;
      live:    otherwise. An OFS tag with a live entry RAISES
               (PlaysEntryConflict)."""
    name = entry.get("player_name")
    pf = parse_plays_from(entry.get("plays_from"), name)
    n = plays_expiry_days() if expires_after_days is None else int(expires_after_days)
    if today >= pf + timedelta(days=n):
        return "expired", f"{n} days after {pf.isoformat()}"
    # An Out before plays_from is what the entry already expects (he plays
    # FROM that date): only an Out on or after it, from today, contradicts it
    # (the reviewer's call, IA1 review 11-28; Nick to overrule).
    outs = sorted(d for d, v in (verdicts or {}).items() if v == "O" and d >= max(today, pf))
    if outs:
        return "expired", f"the NBA report lists him Out for {outs[0].isoformat()}"
    if "tag_at_entry" not in entry:
        raise ValueError(f"the plays entry for {name} has no tag_at_entry (config/INJURY_OVERRIDES.json)")
    then = normalised_tag(entry.get("tag_at_entry"))
    if tag_now is None:
        return "inert", "his Yahoo tag is unknown this run"
    now = normalised_tag(tag_now)
    if now != then:
        return "expired", f"Yahoo's tag changed ({then} to {now})"
    if season_out(tag_now):
        raise PlaysEntryConflict(
            f"{name} is tagged {now} (out for season) and has a plays entry from "
            f"{pf.isoformat()} (config/INJURY_OVERRIDES.json): one is stale. Remove the entry "
            "(`Injury remove: <player>`) if the season is over for him.")
    return "live", None


def parse_plays_from(value, player: str = None) -> date:
    """A plays entry's plays_from: YYYY-MM-DD. Missing or malformed RAISES."""
    if isinstance(value, date):
        return value
    try:
        return date.fromisoformat(str(value).strip()[:10])
    except ValueError:
        who = f" for {player}" if player else ""
        raise ValueError(f"INJURY_OVERRIDES plays_from {value!r}{who} is not YYYY-MM-DD") from None


def decided_checked(blob) -> dict:
    """Tags.decided, checked: {"nba_report": {player: {YYYY-MM-DD: verdict}},
    "plays": {player: YYYY-MM-DD}, "rest": {player: rest_spec} (IA2),
    "rest_out": {player: {"night", "back"}} (IJ2: his rest night, his team's
    next game; both YYYY-MM-DD)}. Empty parts are
    dropped; a malformed date, verdict or rest shape RAISES."""
    if blob in (None, {}):
        return {}
    if not isinstance(blob, dict):
        raise ValueError(f"decided must be a mapping, not {type(blob).__name__}")
    unknown = set(blob) - {"nba_report", "plays", "rest", "rest_out"}
    if unknown:
        raise ValueError(f"decided has unknown part(s) {sorted(unknown)}")
    out = {}
    rep = {}
    for name, days in (blob.get("nba_report") or {}).items():
        if not isinstance(days, dict):
            raise ValueError(f"decided nba_report for {name} must be {{date: verdict}}")
        row = {}
        for d, v in days.items():
            date.fromisoformat(str(d))
            if v not in REPORT_VERDICTS:
                raise UnmodelledTag(f"decided nba_report verdict {v!r} for {name} on {d}")
            row[str(d)] = str(v)
        if row:
            rep[str(name)] = dict(sorted(row.items()))
    if rep:
        out["nba_report"] = dict(sorted(rep.items()))
    plays = {}
    for name, d in (blob.get("plays") or {}).items():
        date.fromisoformat(str(d))
        plays[str(name)] = str(d)
    if plays:
        out["plays"] = dict(sorted(plays.items()))
    rest = {str(name): rest_spec(spec) for name, spec in (blob.get("rest") or {}).items()}
    if rest:
        out["rest"] = dict(sorted(rest.items()))
    nights = {}
    for name, x in (blob.get("rest_out") or {}).items():             # IJ2
        if not isinstance(x, dict) or set(x) != {"night", "back"}:
            raise ValueError(f"decided rest_out for {name} must be {{night, back}}, not {x!r}")
        b = after_rest(x["night"], x["back"])                         # both days checked
        nights[str(name)] = {"night": b.night.isoformat(), "back": b.isoformat()}
    if nights:
        out["rest_out"] = dict(sorted(nights.items()))
    return out


def plays_dates(decided: dict) -> dict:
    """{player: the day Yahoo's tag stops applying to him}: Nick's live "plays"
    entries as recorded (YYYY-MM-DD), and (IJ2) his team's next game after each
    rest night (AfterRest). A player with both keeps Nick's date. The one place a rest
    night becomes a date an engine reads."""
    from .data_loader import PlayerIndex
    d = decided or {}
    out = dict(d.get("plays") or {})
    have = PlayerIndex({n: True for n in out})
    for name, x in (d.get("rest_out") or {}).items():
        if have.get(name) is None:
            out[str(name)] = after_rest(x["night"], x["back"])
    return out


def decided_for(decided: dict, name: str, index=None) -> tuple:
    """({date: verdict}, plays_from or None) for one player from Tags.decided,
    names through PlayerIndex (index: a prebuilt pair, decided_index). IJ2:
    plays_from is also his team's next game after his rest night (plays_dates)."""
    rep, ply = index if index is not None else decided_index(decided)
    v = rep.get(name) or {}
    p = ply.get(name)
    return ({date.fromisoformat(d): x for d, x in v.items()},
            p if p is None or isinstance(p, date) else date.fromisoformat(p))


def decided_index(decided: dict) -> tuple:
    from .data_loader import PlayerIndex
    d = decided or {}
    return PlayerIndex(dict(d.get("nba_report") or {})), PlayerIndex(plays_dates(d))


def rest_index(decided: dict):
    """IA2: Tags.decided's live rest entries, {player: shape} through PlayerIndex
    (None when there are none)."""
    from .data_loader import PlayerIndex
    r = (decided or {}).get("rest") or {}
    return PlayerIndex(dict(r)) if r else None


def rest_for(index, name: str) -> Optional[dict]:
    """One player's live rest entry shape (rest_index), or None."""
    return None if index is None else index.get(name)


# =============================================================================
# REST ENTRIES (IA2, Nick 11-28): "Rest: <player> b2b" / "Rest: <player> 1 in N"
# =============================================================================
#
# Nick, 11-28: "a guy is an iron man until he gets older, and then he starts
# missing b2bs ... I just don't think historical data is the only thing that can
# tell the story here." So NICK DECIDES, by an entry; the data only flags
# (modules/rest_patterns). An entry is one of two shapes:
#
#   b2b      he sits the SECOND NIGHT OF EVERY BACK-TO-BACK: a game of his team's
#            the day after another game of his team's (b2b_second_nights, the one
#            definition). A certain miss on that night.
#   one_in   a maintenance day: each game he sits with probability 1/N (N a whole
#            number >= 2), drawn keyed ("rest", player, date) -- the same night
#            reads the same draw in every engine and every week.
#   b2b_one_in   (IJ2, Nick 12-22: "sometimes sits second nights") the same
#            keyed 1/N draw, on his team's back-to-back second nights ONLY. A
#            kind of its own, so a reader that knows only "b2b" never shows a
#            chance as a certain sit. Typed "b2b 1 in N" (rest_form).
#
# PRECEDENCE (step 6, between Yahoo's chain and the rate). A rest entry decides
# only a game nothing above it decides: OFS, Nick's out entries (an override's
# week has no rest, as it has no rate), the NBA report on a game it covers (its
# "available" is played and its Out is out, whatever the entry says), and
# Yahoo's chain on the games it covers (the entry adds nothing to the chain).
# A "plays" entry (step 4) turns Yahoo's tag off and decides no game itself:
# from its date he is untagged, so the rest entry applies as the rate does.
# plan_games works the rest nights out with the rest of the plan (GamePlan.rest,
# .rest_p); simulator_betting.entry_available applies them on the games the
# chain, the report and the overrides leave.
#
# THE RATE (absence_rest_entry.baseline; measured in claude/IA2_RESULT):
#   "net"   the entry's expected misses come OUT of the projection's
#           (baseline_rate's `netted` term, rest_absence; an INJURY entry's no
#           longer do, RB2 -- NO DOUBLE CHARGE below): the
#           projection says how many games he misses, the entry says which. The
#           rate on the other nights falls; it never goes below 0, so an entry
#           that expects more misses than the projection adds the excess.
#   "keep"  the rate is untouched on the other nights: the entry's misses are
#           news on top of the projection (which already carries some rest).
# A rest entry for an OFS player RAISES (RestEntryConflict): the season is over
# for him; the nightly keeps such an entry out of the run and asks Nick instead.

REST_KINDS = ("b2b", "one_in", "b2b_one_in")
REST_BASELINES = ("net", "keep")


class RestEntryConflict(ValueError):
    """A rest entry against OFS: one of Nick's inputs is stale."""


def rest_spec(blob) -> dict:
    """A rest entry's shape, checked: {"kind": "b2b"}, {"kind": "one_in", "n": N}
    or (IJ2) {"kind": "b2b_one_in", "n": N}, N a whole number >= 2. Anything
    else RAISES."""
    if not isinstance(blob, dict):
        raise ValueError(f"a rest entry's shape must be a mapping, not {blob!r}")
    kind = blob.get("kind")
    if kind == "b2b":
        if set(blob) - {"kind"}:
            raise ValueError(f"a b2b rest entry has no other keys: {blob!r}")
        return {"kind": "b2b"}
    if kind in ("one_in", "b2b_one_in"):
        n = blob.get("n")
        if isinstance(n, bool) or not isinstance(n, int) or n < 2:
            raise ValueError(f"a '1 in N' rest entry needs N a whole number >= 2, not {n!r}")
        if set(blob) - {"kind", "n"}:
            raise ValueError(f"a '1 in N' rest entry has only kind and n: {blob!r}")
        return {"kind": kind, "n": n}
    raise ValueError(f"rest entry kind {kind!r} is not one of {REST_KINDS}")


def rest_text(spec: dict) -> str:
    """The words a person reads: "rests on back-to-backs" / "sits about 1 in 4" /
    "sits about 1 in 2 back-to-back second nights"."""
    s = rest_spec(spec)
    if s["kind"] == "b2b":
        return "rests on back-to-backs"
    return f"sits about 1 in {s['n']}" + (" back-to-back second nights" if s["kind"] == "b2b_one_in" else "")


def rest_form(spec: dict) -> str:
    """The phone grammar's words for the shape: "b2b", "1 in 4", "b2b 1 in 2"."""
    s = rest_spec(spec)
    return "b2b" if s["kind"] == "b2b" else ("b2b " if s["kind"] == "b2b_one_in" else "") + f"1 in {s['n']}"


def b2b_second_nights(team_dates: Iterable[date]) -> frozenset:
    """THE definition of a back-to-back's second night: a game date whose day
    before is also a game date of the same team. Every reader (the engine, the
    hub, rest_patterns' counts) calls this."""
    ds = set(team_dates)
    return frozenset(d for d in ds if d - timedelta(days=1) in ds)


def rest_probability(spec: dict) -> float:
    """P(he sits) on a night the entry decides: 1 on a b2b second night (b2b),
    1/N on every game (one_in), 1/N on a b2b second night (b2b_one_in)."""
    s = rest_spec(spec)
    return 1.0 if s["kind"] == "b2b" else 1.0 / s["n"]


def rest_config(config: dict = None) -> dict:
    """config absence_rest_entry, checked: review_after_days (whole days >= 1),
    baseline (REST_BASELINES), flag {last_second_nights, sat_at_least}. A
    missing key RAISES: none has a built-in default."""
    if config is None:
        from .data_loader import _LEAGUE_CONFIG as config
    c = config.get("absence_rest_entry")
    if not isinstance(c, dict):
        raise KeyError("config/league_config.json has no absence_rest_entry: rest entries have no "
                       "built-in review period, rate rule or flag threshold")
    for k in ("review_after_days", "baseline", "flag"):
        if k not in c:
            raise KeyError(f"config/league_config.json absence_rest_entry lacks {k!r}")
    n = c["review_after_days"]
    if isinstance(n, bool) or not isinstance(n, int) or n < 1:
        raise ValueError(f"absence_rest_entry.review_after_days must be a whole number of days >= 1, not {n!r}")
    if c["baseline"] not in REST_BASELINES:
        raise ValueError(f"absence_rest_entry.baseline {c['baseline']!r} is not one of {REST_BASELINES}")
    f = c["flag"]
    if not isinstance(f, dict) or set(f) - {"_comment"} != {"last_second_nights", "sat_at_least"}:
        raise KeyError("absence_rest_entry.flag must have last_second_nights and sat_at_least")
    a, b = f["last_second_nights"], f["sat_at_least"]
    for k, v in (("last_second_nights", a), ("sat_at_least", b)):
        if isinstance(v, bool) or not isinstance(v, int) or v < 1:
            raise ValueError(f"absence_rest_entry.flag.{k} must be a whole number >= 1, not {v!r}")
    if b > a:
        raise ValueError(f"absence_rest_entry.flag.sat_at_least ({b}) is more than last_second_nights ({a})")
    return c


def b2b_one_in_min_nights(config: dict = None) -> int:
    """IJ2: config absence_rest_entry.b2b_one_in_min_nights: how many second
    nights (after a played first night) must be seen before the rest flag's card
    offers "b2b 1 in N". Missing RAISES. Typing the entry never reads it."""
    c = rest_config(config)
    n = c.get("b2b_one_in_min_nights")
    if n is None:
        raise KeyError("config/league_config.json absence_rest_entry lacks 'b2b_one_in_min_nights' (IJ2; never defaulted)")
    if isinstance(n, bool) or not isinstance(n, int) or n < 1:
        raise ValueError(f"absence_rest_entry.b2b_one_in_min_nights must be a whole number >= 1, not {n!r}")
    return n


def rest_review_on(entry: dict) -> date:
    """A rest entry's review date (review_on, YYYY-MM-DD). Missing RAISES."""
    v = entry.get("review_on")
    try:
        return date.fromisoformat(str(v).strip()[:10])
    except ValueError:
        raise ValueError(f"the rest entry for {entry.get('player_name')} has no review_on date "
                         f"(config/INJURY_OVERRIDES.json): {v!r}") from None


def rest_entry_due(entry: dict, today: date) -> bool:
    """Due for review: today is on or after its review date. It KEEPS APPLYING
    (the nightly asks Nick: keep, change or remove)."""
    return today >= rest_review_on(entry)


def rest_absence(spec: Optional[dict], team_dates: Iterable[date], anchor: date,
                 remaining: int) -> tuple:
    """(games the entry governs, the expected games it takes) from the anchor,
    for the "net" rate (baseline_rate's `netted` term; since RB2 the only thing
    netted out of the rate: an injury entry's misses are not).
    b2b: his team's scheduled second nights on or after the anchor, each a miss
    -- (k, k). one_in: every remaining game (remaining_team_games: the
    unscheduled ones too) at 1/N -- (R/N, R/N), so the rate on the rest of each
    game is (m - 1/N) / (1 - 1/N) and P(miss) per game stays m. None: (0, 0.0).
    A second night the chain, the report or an override decides is still
    counted here (the entry expects it missed either way)."""
    if not spec:
        return (0, 0.0)
    s = rest_spec(spec)
    if s["kind"] in ("b2b", "b2b_one_in"):
        k = sum(1 for d in b2b_second_nights(team_dates) if d >= anchor)
        if s["kind"] == "b2b_one_in":               # IJ2: 1/N of each, as one_in over those nights
            return (k / s["n"], k / s["n"])
        return (k, float(k))
    r = int(remaining) / s["n"]
    return (r, r)


# =============================================================================
# THE BASELINE HAZARD -- untagged absences
# =============================================================================
#
# Tags and INJURY_OVERRIDES cover the absences someone has announced. Every
# other game a player misses -- the rest night, the ankle he turns on
# Wednesday, the six weeks he loses in January -- is this. Without it nobody
# in the simulator ever misses a game (handoff 2026-10-21): +6 started games
# a manager-week, +24% points, and a subsidy to whoever rosters the least
# durable players.
#
# THE LEVEL IS THE PROJECTION, NOT A PARAMETER
#   miss rate per team game = (82 - PRE-SEASON projected GP) / 82
# and the expected misses over a window are that rate times the window's
# team games. 82 is absence_baseline.nba_games_per_team, which counts the
# NBA Cup games the schedule file does not list yet.
#
# The GP comes from data_loader.DurabilityPrior -- a PRE-SEASON snapshot,
# named in config -- and NOT from the live PLAYERLIST, whose GP column stops
# meaning "games of 82 he will play" the moment the season starts and starts
# meaning "games of those remaining", marked down only for a known absence
# (measured 2026-10-22: sd 4.9 pre-season against 2.74 live, and taking it
# live would drop this rate from about 16% to about 1.5%). It is also not
# the roster's maximum projected GP, which was marginal_value's old
# denominator, about 71.
#
# A RATE, not a count of games, is also what makes a mid-season anchor
# right: with 40 games left a pre-season projection of 69 is not "69 of the
# 40 remaining", it is a durability of 69/82 applied to those 40.
#
# THE SHAPE IS MEASURED (config absence_baseline)
# Absences are blocks. A two-state chain over the player's TEAM GAMES:
#   healthy -> absent with probability h per game, the absence short or long
#   (short_share), each game of a short/long absence ends it with
#   1/short_mean_games / 1/long_mean_games. h is solved so the stationary
#   share of games missed is exactly the rate.
#
# WHERE THE CHAIN STARTS (handoff 32, 11-25; config absence_chain_start)
# A player with NO TAG and NO OVERRIDE at the run's anchor is known to be
# available then: anything longer than a rest night would carry a tag or an
# override. So his chain starts HEALTHY at the anchor (rule
# "healthy_at_anchor"): the step into his first game on or after the chain's
# start is a fresh absence starting (probability h), and the chain relaxes to
# its stationary rate over his next ~20 games, by its own block shape. Nine
# seasons of the log show exactly that ramp: a player who played his last
# game before the week misses 5.9% / 8.6% / 11.5% of his next games against
# 17.6% for everyone (claude/32_PHASE1_2026-11-25.md s.2c). Starting him in
# the stationary state charged him the long absences that, in reality, would
# already carry a tag -- the +6% totals bias on the published lines.
#   hold_season_total: h is multiplied by the factor that makes a season
#   started healthy total exactly (82 - GP) expected misses
#   (healthy_start_scale; about 1.08 at this league's rates). Yahoo's GP is a
#   whole season, healthy start included, so its plateau sits above
#   (82 - GP) / 82. Computed from the chain; not a configured number.
# A tagged player, an override's player and OFS keep the stationary start:
# his tag or override already says what his state is. Rule "stationary" is
# the chain as it was before 11-25, for every player (what tests use to
# compare against).
# The chain's START is the run's anchor, or later: a mid-week live refresh
# and a mid-week season pass start it at the first day not banked (as_of),
# the refresh's own time (Nick, 11-25). The rate arithmetic (remaining
# games, override_absence) keeps the anchor.
#
# ONE SEASON PER ITERATION
# The chain runs over the player's whole season, keyed by
# (seed, "baseline", season, player) -- never by week or by who is asking.
# So simulation i's absences are the same blocks in every week that reads
# them: a betting line for week 6 and the season pass's week 6 see the same
# injury, and a long absence in week 5 is still there in week 6. That
# persistence is the dispersion the engine was missing; a hazard redrawn
# each week would fix the level and not the variance.
#
# NO DOUBLE CHARGE (precedence step 4)
# On a game an override or a tag decides, the baseline does not apply.
#   - A TAG is news Yahoo's GP projection has not absorbed: his expected
#     misses are the tag's block plus `rate` times the games it does not
#     cover. The rate is not reduced (handoff 3.4).
#   - An INJURY_OVERRIDES absence decides the games of the weeks it governs
#     (out before the return date, played after it: entry_available turns the
#     rate off there). ONCE ITS WEEKS ARE OVER HE MISSES AT HIS PLAIN RATE:
#       rate = miss rate (durability_miss_rate), on every game no entry governs
#     The entry's misses do NOT come out of his later rate (RB2, Nick 12-08:
#     "C"). Until RB2 they did (10-21, Knueppel: "the GP projection already
#     counts it"): rate = (miss rate x remaining - entry misses) / (remaining -
#     governed), anchored at the fetch date (A) and from TA1 at the pass's
#     anchor (B). RB1 back-tested all three on 280 past returns (claude/
#     RB1_RESULT_2026-12-08.md): returning players go on to miss at or above
#     their plain rate; netting under-predicted them at every horizon and
#     priced long entries (return weeks 12-22) never to miss once back (a 0.000
#     rate); C predicted best. So a player's expected misses are now the
#     entry's plus miss rate x the games no entry governs -- more than miss
#     rate x remaining, by design.
#     A REST entry (IA2) still nets under absence_rest_entry.baseline "net"
#     (rest_absence: baseline_rate's `netted` term); RB1 did not test it.


START_RULES = ("healthy_at_anchor", "stationary")


@dataclass(frozen=True)
class BaselineParams:
    games_per_team: int
    short_share: float
    short_mean: float
    long_mean: float
    start_rule: str                 # config absence_chain_start.rule (START_RULES)
    hold_season_total: bool         # config absence_chain_start.hold_season_total

    def __post_init__(self):
        if self.start_rule not in START_RULES:
            raise ValueError(f"absence_chain_start.rule {self.start_rule!r} is not one of {START_RULES}")
        if not isinstance(self.hold_season_total, bool):
            raise ValueError(f"absence_chain_start.hold_season_total must be true or false, "
                             f"not {self.hold_season_total!r}")
        if not (0.0 < self.short_share < 1.0):
            raise ValueError(f"absence_baseline.short_share {self.short_share} not in (0, 1)")
        if self.short_mean < 1.0 or self.long_mean < 1.0:
            raise ValueError("absence_baseline means are in games and must be >= 1")
        if int(self.games_per_team) <= 0:
            raise ValueError("absence_baseline.nba_games_per_team must be positive")

    @property
    def mean_length(self) -> float:
        return self.short_share * self.short_mean + (1 - self.short_share) * self.long_mean


def baseline_params(config: dict = None) -> BaselineParams:
    """league_config's absence_baseline and absence_chain_start. Missing
    raises: there is no default."""
    if config is None:
        from .data_loader import _LEAGUE_CONFIG as config
    try:
        c = config["absence_baseline"]
        shape = (int(c["nba_games_per_team"]), float(c["short_share"]),
                 float(c["short_mean_games"]), float(c["long_mean_games"]))
    except KeyError as e:
        raise KeyError(f"config/league_config.json absence_baseline is missing {e}; "
                       "the baseline hazard has no built-in default") from None
    try:
        st = config["absence_chain_start"]
        start = (st["rule"], st["hold_season_total"])
    except KeyError as e:
        raise KeyError(f"config/league_config.json absence_chain_start is missing {e}; "
                       "where the absence chain starts has no built-in default") from None
    return BaselineParams(*shape, str(start[0]), start[1])


def remaining_team_games(team_dates: Iterable[date], anchor: date, params: BaselineParams) -> int:
    """His team's regular-season games from the anchor: scheduled ones on or
    after it, plus the ones the schedule does not list yet."""
    dates = set(team_dates)
    unscheduled = params.games_per_team - len(dates)
    if unscheduled < 0:
        raise ValueError(f"the schedule lists {len(dates)} games for one team, more than "
                         f"absence_baseline.nba_games_per_team ({params.games_per_team})")
    return sum(1 for d in dates if d >= anchor) + unscheduled


def durability_miss_rate(prior_gp: float, params: BaselineParams) -> float:
    """Games missed per team game, from a PRE-SEASON projected GP: the one
    place a player's durability becomes a number.

    (82 - gp) / 82, clamped. A GP above a full season (or a prior that has
    nothing for him and falls back high) is no misses, never a negative rate.
    claude/DURABILITY_BLEND_DESIGN.md replaces this with a posterior that
    learns from the season; everything downstream takes a rate either way.
    """
    full = float(params.games_per_team)
    if full <= 0:
        return 0.0
    return min(1.0, max(0.0, (full - float(prior_gp)) / full))


def baseline_rate(miss_rate: float, remaining: int, netted: tuple = (0, 0.0)) -> float:
    """Per-game miss probability on the games no entry decides.

    miss_rate is the durability prior (durability_miss_rate), so the expected
    misses over the window are miss_rate x remaining. netted = (games an entry
    decides, expected games it takes) that come out of the expectation AND out
    of the denominator, so the total stays miss_rate x remaining. Since RB2
    that is a REST entry's only (rest_absence, under absence_rest_entry.
    baseline "net"): an INJURY_OVERRIDES entry is never netted, so with no
    rest entry the rate is the plain miss_rate (NO DOUBLE CHARGE above).
    BaselineBlocks is the one caller (pinned by tests/test_rb2_plain_rate.py).
    """
    governed, netted_missed = netted
    open_games = remaining - governed
    if open_games <= 0:
        return 0.0
    expected = max(0.0, float(miss_rate)) * remaining
    return min(1.0, max(0.0, (expected - netted_missed) / open_games))


def override_absence(week_dates: dict, team_dates: Iterable[date], anchor: date,
                     out_weeks=(), return_week=None, return_date: Optional[date] = None,
                     out_from: Optional[date] = None, return_games=None,
                     total_week_games=None, player: str = None) -> tuple:
    """(team games on/after the anchor in weeks an override governs, the
    expected number of those he misses because of it).

    Since RB2 neither number changes his rate (an entry's misses are not
    netted: NO DOUBLE CHARGE above). BaselineBlocks reads the first, governed,
    for where his chain starts: an entry governing a game from the anchor keeps
    the stationary start. The pair is kept whole for reports and tests.

    week_dates: {fantasy week: [its dates]} for the whole schedule. Mirrors
    the simulators exactly: out_weeks -> out; out_from -> out on and after
    it within its week; return_date -> out before it; return_games without
    a date -> out with probability 1 - return_games / total_week_games.
    """
    teams = set(team_dates)
    return_date = parse_return_date(return_date, player)
    governed, missed = 0, 0.0
    for week, dates in week_dates.items():
        if not dates or not override_governs(week, dates, out_weeks, return_week, out_from):
            continue
        start = min(dates)
        for d in dates:
            if d < anchor or d not in teams:
                continue
            governed += 1
            if (week in set(out_weeks or ()) or out_from_applies(d, start, out_from)
                    or (return_week == week and return_date is not None and d < return_date)):
                missed += 1.0
            elif return_week == week and return_date is None and return_games and total_week_games:
                missed += 1.0 - return_games / total_week_games
    return governed, missed


def _chain(rate: float, params: BaselineParams):
    """(h, short share, q_short, q_long, P(start healthy), P(start short)).

    With mean absence L, the stationary missed share is hL / (1 + hL), so
    h = rate / (L (1 - rate)). That needs h <= 1, i.e. rate <= L / (1 + L)
    (77% at the fitted shape); a rarer, worse projection lengthens both
    absence kinds by the same factor until it is reachable.
    """
    w = params.short_share
    m_s, m_l = params.short_mean, params.long_mean
    L = params.mean_length
    if rate > L / (1.0 + L):
        s = (rate / (1.0 - rate)) / L
        m_s, m_l, L = m_s * s, m_l * s, L * s
    h = min(1.0, rate / (L * (1.0 - rate)))
    p_h = 1.0 - rate
    p_s = rate * w * m_s / L
    return h, w, 1.0 / m_s, 1.0 / m_l, p_h, p_s


def baseline_mask(u: np.ndarray, rate: float, n_games: int, params: BaselineParams) -> np.ndarray:
    """[n, n_games] bool: missed, per simulation, per team game in order.

    u is [n, >= n_games + 1] uniforms: column 0 places the chain at the first
    game, column g + 1 moves it from game g to g + 1. One uniform per step,
    so a different rate re-reads the same numbers.
    """
    n = u.shape[0]
    if u.shape[1] < n_games + 1:
        raise ValueError(f"{u.shape[1]} uniform columns for {n_games} games")
    if rate <= 0.0 or n_games == 0:
        return np.zeros((n, n_games), dtype=bool)
    if rate >= 1.0:
        return np.ones((n, n_games), dtype=bool)
    h, w, q_s, q_l, p_h, p_s = _chain(rate, params)
    hw = h * w
    # one row per game, contiguous: column access on the [n, games] block is
    # what made this slow
    uT = np.ascontiguousarray(u[:, :n_games + 1].T)
    # state: 0 healthy, 1 short absence, 2 long absence
    u0 = uT[0]
    state = np.where(u0 < p_h, 0, np.where(u0 < p_h + p_s, 1, 2)).astype(np.int8)
    out = np.empty((n_games, n), dtype=bool)
    q_end = np.array([0.0, q_s, q_l])
    for g in range(n_games):
        out[g] = state > 0
        ug = uT[g + 1]
        start = np.where(ug < hw, 1, np.where(ug < h, 2, 0)).astype(np.int8)
        stay = np.where(ug < q_end[state], 0, state).astype(np.int8)
        state = np.where(state == 0, start, stay)
    return out.T


def _transition(h: float, w: float, q_s: float, q_l: float) -> np.ndarray:
    """The chain's one-game step over (healthy, short absence, long absence),
    exactly as baseline_mask and healthy_mask take it."""
    return np.array([[1.0 - h, h * w, h * (1.0 - w)],
                     [q_s, 1.0 - q_s, 0.0],
                     [q_l, 0.0, 1.0 - q_l]])


def _absent_after_healthy(T: np.ndarray, n_games: int) -> np.ndarray:
    """P(absent) at each of the n games after a game he played."""
    out = np.empty(n_games)
    v = np.array([1.0, 0.0, 0.0])
    for k in range(n_games):
        v = v @ T
        out[k] = 1.0 - v[0]
    return out


_HOLD_CACHE: dict = {}


def healthy_start_scale(rate: float, params: BaselineParams) -> float:
    """The factor on h that makes a season STARTED HEALTHY miss exactly
    rate x games_per_team in expectation (absence_chain_start.
    hold_season_total). Exact, from the chain's own step, by bisection; 1.0
    when the hold is off. Where even h = 1 cannot reach the total (a rate
    near the chain's ceiling) h is 1: the season falls short by the first
    step's healthy game, and nothing else."""
    if not params.hold_season_total or rate <= 0.0 or rate >= 1.0:
        return 1.0
    key = (float(rate), params)
    hit = _HOLD_CACHE.get(key)
    if hit is not None:
        return hit
    h, w, q_s, q_l, _p_h, _p_s = _chain(rate, params)
    n = params.games_per_team
    target = rate * n
    lo, hi = 1.0, max(1.0, 1.0 / h)          # h x hi = 1: the most a scale can do
    for _ in range(60):
        mid = 0.5 * (lo + hi)
        if _absent_after_healthy(_transition(min(1.0, h * mid), w, q_s, q_l), n).sum() < target:
            lo = mid
        else:
            hi = mid
    _HOLD_CACHE[key] = out = 0.5 * (lo + hi)
    return out


def absent_probabilities(rate: float, n_games: int, params: BaselineParams,
                         healthy: bool) -> np.ndarray:
    """Exact per-game miss probability over n games of one chain: `rate`
    everywhere from the stationary start; from a healthy start, the chain's
    relaxation (with the hold's scale on h). What the masks draw, in
    expectation -- for checks and reports, never sampled from."""
    if rate <= 0.0:
        return np.zeros(n_games)
    if rate >= 1.0:
        return np.ones(n_games)
    if not healthy:
        return np.full(n_games, float(rate))
    h, w, q_s, q_l, _p_h, _p_s = _chain(rate, params)
    h = min(1.0, h * healthy_start_scale(rate, params))
    return _absent_after_healthy(_transition(h, w, q_s, q_l), n_games)


def healthy_mask(u: np.ndarray, rate: float, n_games: int, params: BaselineParams) -> np.ndarray:
    """[n, n_games] bool: baseline_mask, but the chain is HEALTHY the game
    before game 0. Column 0 steps it into game 0, column g + 1 from game g to
    g + 1: the same columns, in the same roles, as baseline_mask (whose
    column 0 places the stationary state instead). h carries
    healthy_start_scale."""
    n = u.shape[0]
    if u.shape[1] < n_games + 1:
        raise ValueError(f"{u.shape[1]} uniform columns for {n_games} games")
    if rate <= 0.0 or n_games == 0:
        return np.zeros((n, n_games), dtype=bool)
    if rate >= 1.0:
        return np.ones((n, n_games), dtype=bool)
    h, w, q_s, q_l, _p_h, _p_s = _chain(rate, params)
    h = min(1.0, h * healthy_start_scale(rate, params))
    hw = h * w
    uT = np.ascontiguousarray(u[:, :n_games + 1].T)
    q_end = np.array([0.0, q_s, q_l])
    state = np.zeros(n, dtype=np.int8)
    out = np.empty((n_games, n), dtype=bool)
    for g in range(n_games):
        ug = uT[g]
        start = np.where(ug < hw, 1, np.where(ug < h, 2, 0)).astype(np.int8)
        stay = np.where(ug < q_end[state], 0, state).astype(np.int8)
        state = np.where(state == 0, start, stay)
        out[g] = state > 0
    return out.T


def tagged(status) -> bool:
    """A chain tag (Q, D, O) at the anchor: his state is the tag's, so his
    baseline keeps the stationary start. P and the note tags are no tag here,
    as everywhere; an unmodelled tag raises (chain_tag)."""
    return status is not None and chain_tag(status) is not None


class BaselineBlocks:
    """One player's untagged absences over a season, all n simulations.

    team_dates: every scheduled game of his team this season (the chain runs
    over all of them, so its draws do not depend on the anchor). anchor: the
    first day being simulated; only the RATE depends on it.

    miss_rate: his durability as a per-team-game probability
    (durability_miss_rate of a PRE-SEASON projected GP).

    season_out (OFS): he misses every remaining game, overrides included. His
    miss_rate is already 1.0 (effective_projected_gp zeroes his GP first), so
    the mask is all ones; the flag is what tells the callers to skip the
    override gate as well, because "out for season" is not a week an
    INJURY_OVERRIDES entry can hand back (check_season_out_override raises if
    one tries).

    override: override_absence from the anchor. Since RB2 (Nick 12-08, "C")
    it does NOT change the rate: once his entry's weeks are over a returning
    player misses at his plain miss_rate (NO DOUBLE CHARGE above). Its
    governed count still decides where the chain starts (below).

    start (required): the day the chain starts -- the anchor, or the first
    day not banked for a mid-week refresh or pass. tagged (required): a chain
    tag at the anchor (absence.tagged). rest (IA2): (games, expected misses)
    of a rest entry under absence_rest_entry.baseline "net" (rest_absence),
    netted out of the rate (baseline_rate's `netted` term; the only thing
    netted since RB2); (0, 0.0) otherwise. It does
    not change where the chain starts. Under rule "healthy_at_anchor" a
    player with no tag, no override governing a game from the anchor, and no
    OFS starts HEALTHY at his first game on or after `start` (self.healthy);
    RB2 kept that key: a player inside his entry's weeks keeps the stationary
    start, so once back he misses at the plain rate from his first game (RB1
    scored C that way; returners miss at or above the plain rate, and a
    healthy start would price his first weeks back below it). An entry whose
    weeks all end before the anchor governs nothing from it: he starts healthy
    like any untagged player;
    his games before it keep the stationary chain's draws (no simulator reads
    them: every reader starts at or after `start`). Everyone else, and every
    player under rule "stationary", runs the stationary chain over the whole
    season, as before 11-25.
    """

    def __init__(self, seed, season: str, player: str, team_dates: Iterable[date],
                 anchor: date, miss_rate: float, n: int, params: BaselineParams,
                 override: tuple = (0, 0.0), season_out: bool = False, *,
                 start: date, tagged: bool, rest: tuple = (0, 0.0)):
        if not isinstance(start, date):
            raise TypeError(f"BaselineBlocks start must be a date, not {start!r}")
        self.player = player
        self.season_out = bool(season_out)
        self.dates = sorted(set(team_dates))
        self._index = {d: i for i, d in enumerate(self.dates)}
        self.remaining = remaining_team_games(self.dates, anchor, params)
        self.override = override
        self.miss_rate = float(miss_rate)
        self.rest = rest
        # RB2 (Nick 12-08, "C"): an injury entry's misses are NOT netted -- once
        # its weeks are over he misses at his plain rate. IA2: a rest entry's
        # expected misses still net out ("net"; rest_absence) -- (0, 0.0) under
        # "keep" or no entry.
        self.rate = baseline_rate(miss_rate, self.remaining, rest)
        self.start = start
        self.tagged = bool(tagged)
        self.healthy = (params.start_rule == "healthy_at_anchor" and not self.tagged
                        and not self.season_out and not override[0])
        self.start_index = next((i for i, d in enumerate(self.dates) if d >= start), len(self.dates))
        u = crn.keyed_rng(seed, "baseline", season, player).random((int(n), params.games_per_team + 1))
        if self.healthy:
            first = self.start_index
            mask = np.empty((int(n), len(self.dates)), dtype=bool)
            mask[:, :first] = baseline_mask(u, self.rate, first, params)
            mask[:, first:] = healthy_mask(u[:, first:], self.rate, len(self.dates) - first, params)
        else:
            mask = baseline_mask(u, self.rate, len(self.dates), params)
        self._packed = np.packbits(mask, axis=1)
        self.n = int(n)
        self._params = params

    def expected_missed(self) -> np.ndarray:
        """Exact P(missed) per season game, in date order: what the mask
        draws in expectation (absent_probabilities from the start for a
        healthy start; the stationary rate everywhere else)."""
        out = absent_probabilities(self.rate, len(self.dates), self._params, False)
        if self.healthy:
            k = len(self.dates) - self.start_index
            out[self.start_index:] = absent_probabilities(self.rate, k, self._params, True)
        return out

    def missed(self, d: date):
        """bool over simulations, or None if his team does not play on d."""
        i = self._index.get(d)
        if i is None:
            return None
        return ((self._packed[:, i >> 3] >> (7 - (i & 7))) & 1).astype(bool)

    def season_mask(self) -> np.ndarray:
        return np.unpackbits(self._packed, axis=1, count=len(self.dates)).astype(bool)


def baseline_tagged(status, team_games: Iterable[date], start: date, verdicts: dict = None,
                    plays_from: Optional[date] = None) -> bool:
    """absence.tagged for the baseline's start (WHERE THE CHAIN STARTS), with
    the decided games (plan_games' `tagged`): a chain tag, unless a live plays
    entry dates from `start` or earlier, or the NBA report has him playing his
    first game on or after `start` -- then he is known healthy there, like a
    player with no tag."""
    if not tagged(status):
        return False
    if plays_from is not None and plays_from <= start:
        return False
    if verdicts:
        first = next((d for d in sorted(set(team_games)) if d >= start), None)
        if first is not None and verdicts.get(first) == "plays":
            return False
    return True
