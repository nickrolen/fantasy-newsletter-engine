#!/usr/bin/env python3
"""
fetch_injury_statuses.py

Fetches current injury statuses from the Yahoo Fantasy API for every rostered
player AND every PLAYERLIST free agent (Nick, 10-28). Returns a Tags: a
mapping of ROSTERED player_name -> status (e.g. "Q", "O", "HEALTHY"), exactly
as before, with the free agents' tags apart in Tags.free_agents -- so nothing
that reads the mapping can mistake a free agent for a rostered player.

Used by generate_stats_report.py to provide accurate injury data to betting simulations.

A FAILED FETCH IS NOT "NOBODY IS HURT" (Nick, 10-21)
----------------------------------------------------
Every line and every odds figure reads these tags, and they change every
week. fetch_injury_statuses() RAISES InjuryFetchError on every failure path
(no Yahoo libraries, no oauth2.json, auth failure, no rostered players
returned, the player-details call failing) -- it never returns {} to mean
"failed". A successful fetch returns a status for every rostered player,
HEALTHY included, so "fetched, nobody tagged" is a full dict of HEALTHY and
"failed" is an exception: the two can no longer look alike.

injury_input() is the one decision for a build: resolve the names, settle any
out-for-season tag that contradicts the overrides file, and if the tags are
needed but unavailable, refuse unless the caller passed the explicit override.
Its record() goes into the report metadata and the point-in-time capture
either way.
"""

import unicodedata
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable, Optional

try:
    from yahoo_oauth import OAuth2
    import yahoo_fantasy_api as yfa
    YAHOO_API_AVAILABLE = True
except ImportError:
    YAHOO_API_AVAILABLE = False


# ---------- CONFIGURATION (from league_config.json via data_loader) ----------

from .data_loader import PlayerIndex, LEAGUE_KEY, TEAM_TO_MANAGER, YAHOO_GAME_CODE

# Alias for backwards compatibility
FANTASY_TEAM_TO_MANAGER = TEAM_TO_MANAGER


class InjuryFetchError(RuntimeError):
    """The Yahoo injury fetch failed or returned nothing."""


class InjuryStatusesUnavailable(RuntimeError):
    """Tags are needed for this run and there are none: refuse."""


def nba_outs_checked(outs) -> dict:
    """{player: "YYYY-MM-DD"}, checked: a malformed date or a non-mapping raises."""
    from datetime import date as _date
    if outs in (None, {}):
        return {}
    if not isinstance(outs, dict):
        raise ValueError(f"nba_outs must be {{player: YYYY-MM-DD}}, not {type(outs).__name__}")
    out = {}
    for k, v in outs.items():
        _date.fromisoformat(str(v))                      # raises on a malformed date
        out[str(k)] = str(v)
    return out


NOTE_FIELDS = ("status_full", "injury_note")        # S3: Yahoo's own words, kept as Yahoo gives them


def notes_checked(blob) -> dict:
    """Tags.notes, checked (S3, IA2 decision 12): {player: {"status_full":
    text, "injury_note": text}}, each field only when Yahoo gave a non-empty
    one, a player only when he has one. A field outside NOTE_FIELDS, or text
    that is not a string, raises."""
    if blob in (None, {}):
        return {}
    if not isinstance(blob, dict):
        raise ValueError(f"notes must be {{player: {{field: text}}}}, not {type(blob).__name__}")
    out = {}
    for name, fields in blob.items():
        if not isinstance(fields, dict):
            raise ValueError(f"notes for {name} must be {{field: text}}")
        bad = set(fields) - set(NOTE_FIELDS)
        if bad:
            raise ValueError(f"notes for {name}: unknown field(s) {sorted(bad)} (only {NOTE_FIELDS})")
        row = {}
        for k in NOTE_FIELDS:
            v = fields.get(k)
            if v is None:
                continue
            if not isinstance(v, str):
                raise ValueError(f"notes for {name}: {k} must be text, not {type(v).__name__}")
            if v.strip():
                row[k] = v.strip()
        if row:
            out[str(name)] = row
    return dict(sorted(out.items()))


def yahoo_note(player: dict) -> dict:
    """S3: the NOTE_FIELDS a Yahoo player dict carries, non-empty text only ({} when none)."""
    out = {}
    for k in NOTE_FIELDS:
        v = player.get(k) if isinstance(player, dict) else None
        if isinstance(v, str) and v.strip():
            out[k] = v.strip()
    return out


def free_agent_decided_checked(blob) -> dict:
    """Tags.free_agent_decided, checked (S3): the report's verdicts only
    ({"nba_report": ...}, absence.decided_checked's shape; IJ2: and his rest
    night, "rest_out"); a plays or rest part (Nick's entries are for rostered
    players) or anything else raises."""
    from .absence import decided_checked
    if blob in (None, {}):
        return {}
    if isinstance(blob, dict) and set(blob) - {"nba_report", "rest_out"}:
        raise ValueError(f"free_agent_decided holds the NBA report's verdicts only, not "
                         f"{sorted(set(blob) - {'nba_report', 'rest_out'})}")
    return decided_checked(blob)


class Tags(PlayerIndex):
    """Yahoo tags for one run, in two populations kept apart.

    The mapping itself: ROSTERED players -> tag -- what every simulator has
    always read; a free agent is never in it.
    free_agents: PLAYERLIST free agents -> tag (a PlayerIndex), or None when
    they were not fetched. The roster plan's stand-in level reads it: a free
    agent out for the season must not set the level (roster_plan).
    free_agents_assumed_healthy: True only on a run that is explicitly priced
    without tags (--no-tags, --allow-no-injury-statuses, --repro): nobody is
    tagged, free agents included, and the run already records that it has no
    tags. Never set to paper over a fetch that left free agents out.

    A dict(...) or PlayerIndex(...) copy keeps only the rostered tags; the
    roster plan then RAISES rather than treat every free agent as healthy.

    nba_outs (step 3b): {rostered player: "YYYY-MM-DD"} -- the NBA's official
    injury report has him Out in that day's game and nothing else covers it
    (modules/nba_injury_report.assess): a certain miss of that one game. The
    line, the title odds' week in progress and the closing line read it from
    here (simulator_betting.tag_blocks); the tag record keeps it, so the closing
    line prices what the pre-tip line priced. Empty: nothing applied.

    free_agent_nba_outs (H52): the same for the PLAYERLIST FREE AGENTS -- the
    NBA report has him Out that day and his Yahoo tag is not O/OFS. Nothing
    prices them while he is a free agent; the tag record keeps them beside the
    free agents' tags so the closing line can bring a player added after the
    last pre-tip record in WITH his Out (closing_line.align_to_close). Absent
    from older records: none.

    decided (IA1, Nick 11-28): {"nba_report": {rostered player: {"YYYY-MM-DD":
    "plays"|"Q"|"D"|"O"}}, "plays": {rostered player: "YYYY-MM-DD"}} -- the NBA
    report's verdict on every game it covers (his team submitted; not listed is
    "plays"), and Nick's LIVE plays entries with their dates, both as judged at
    this run (nba_injury_report.assess, absence.plays_entry_state). Every
    engine reads it through absence.plan_games (simulator_betting.tag_blocks);
    the tag record keeps it, so the closing line prices what the pre-tip line
    priced. Absent from older records and when empty: nothing decided.

    free_agent_decided (S3, 11-30): {"nba_report": {free agent: {"YYYY-MM-DD":
    verdict}}} -- the same verdicts for the PLAYERLIST free agents
    (nba_injury_report.assess's fa_report). RECORDED ONLY: the hub's Market
    and the advice screen (marginal_value) read it; no line, title odds or
    advice price does, and it is not part of a line's cache key (only
    `decided` is). Absent from older records and when empty.

    notes (S3, IA2 decision 12, Nick 11-29): {player: {"status_full",
    "injury_note"}} -- Yahoo's own words for a tag, for rostered players and
    free agents, only when Yahoo gave any (notes_checked). Read by people and
    the GM agent (tag_records.notes_for, gm_scout); NOTHING prices, ranks or
    keys on it. Absent from older records and when empty.

    unconfirmed_o, o_confirmed (TO1, Nick 12-03; modules/unconfirmed_o): an O
    that appeared overnight right after a late scratch is UNCONFIRMED and
    priced as his previous tag. The mapping (and free_agents) then hold the
    EFFECTIVE tag (unconfirmed_o.effective_tag, the one place it changes), so
    every engine prices it; raw() and to_json() keep Yahoo's own tag, and the
    record carries the entries beside it ({player: {since, scratch, priced_as,
    previous, yahoo}}; o_confirmed {player: {how, anchor, on, yahoo}}: a
    missed-game confirmation's anchor for the line). A copy (dict(...),
    Tags(dict(tags), ...)) keeps the effective tags and drops the entries.
    Absent from older records and when empty.
    """

    def __init__(self, rostered=None, free_agents=None, free_agents_assumed_healthy=False,
                 nba_outs=None, free_agent_nba_outs=None, decided=None, free_agent_decided=None,
                 notes=None, unconfirmed_o=None, o_confirmed=None):
        super().__init__(rostered or {})
        self.free_agents = PlayerIndex(free_agents) if free_agents is not None else None
        self.free_agents_assumed_healthy = bool(free_agents_assumed_healthy)
        self.nba_outs = nba_outs_checked(nba_outs)
        self.free_agent_nba_outs = nba_outs_checked(free_agent_nba_outs)
        self.decided = decided
        self.free_agent_decided = free_agent_decided
        self.notes = notes_checked(notes)
        self.unconfirmed_o, self.o_confirmed = {}, {}
        if unconfirmed_o or o_confirmed:
            self.hold_unconfirmed(unconfirmed_o, o_confirmed)

    def _slot(self, name):
        """(the mapping holding his tag, its key) -- rostered first -- or (None, None)."""
        k = self.canonical(name)
        if k is not None:
            return self, k
        fa = self.free_agents
        k = fa.canonical(name) if fa is not None else None
        return (fa, k) if k is not None else (None, None)

    def hold_unconfirmed(self, unconfirmed_o=None, o_confirmed=None) -> None:
        """TO1: lay unconfirmed-O entries over Yahoo's tags (replacing any held
        before). Each entry must land on a player tagged O, or it raises."""
        from .unconfirmed_o import CONFIRMED_FIELD, effective_tag, entries_checked
        for name, e in (self.unconfirmed_o or {}).items():     # back to Yahoo's own first
            where, k = self._slot(name)
            if where is not None:
                where[k] = e["yahoo"]
        unc = entries_checked(unconfirmed_o)
        for name, e in unc.items():
            where, k = self._slot(name)
            if where is None:
                from .unconfirmed_o import UnconfirmedOError
                raise UnconfirmedOError(f"unconfirmed O for {name}, who has no tag in this record")
            where[k] = effective_tag(where[k], e)
        self.unconfirmed_o = unc
        self.o_confirmed = entries_checked(o_confirmed, CONFIRMED_FIELD)

    def _raw_of(self, mapping) -> dict:
        out = dict(mapping)
        idx = PlayerIndex({k: k for k in out})
        for name, e in (self.unconfirmed_o or {}).items():
            k = idx.get(name)
            if k is not None:
                out[k] = e["yahoo"]
        return out

    def raw(self) -> dict:
        """Yahoo's own rostered tags (an unconfirmed O shows as O)."""
        return self._raw_of(self)

    @property
    def free_agent_decided(self) -> dict:
        return self._free_agent_decided

    @free_agent_decided.setter
    def free_agent_decided(self, blob) -> None:
        self._free_agent_decided = free_agent_decided_checked(blob)

    @property
    def decided(self) -> dict:
        return self._decided

    @decided.setter
    def decided(self, blob) -> None:
        from .absence import decided_checked
        self._decided = decided_checked(blob)

    @classmethod
    def none(cls) -> "Tags":
        """No tags at all, on a run priced without them (see the class docstring)."""
        return cls({}, None, free_agents_assumed_healthy=True)

    def to_json(self) -> dict:
        out = {"rostered": self.raw(),       # Yahoo's own tags (TO1: never the effective one)
               "free_agents": None if self.free_agents is None else self._raw_of(self.free_agents),
               "free_agents_assumed_healthy": self.free_agents_assumed_healthy}
        if self.nba_outs:                    # absent when empty: older records read the same
            out["nba_outs"] = dict(self.nba_outs)
        if self.free_agent_nba_outs:         # H52; absent when empty, as nba_outs
            out["free_agent_nba_outs"] = dict(self.free_agent_nba_outs)
        if self.decided:                     # IA1; absent when empty, as nba_outs
            out["decided"] = self.decided
        if self.free_agent_decided:          # S3; absent when empty, as nba_outs
            out["free_agent_decided"] = self.free_agent_decided
        if self.notes:                       # S3; absent when empty
            out["notes"] = dict(self.notes)
        if self.unconfirmed_o:               # TO1; absent when empty
            out["unconfirmed_o"] = dict(self.unconfirmed_o)
        if self.o_confirmed:                 # TO1; absent when empty
            out["o_confirmed"] = dict(self.o_confirmed)
        return out

    @classmethod
    def from_json(cls, blob: dict) -> "Tags":
        """{"rostered": ..., "free_agents": ..., "nba_outs": ...}; or a flat
        {player: tag} file from before 10-28, which carries no free agents
        (free_agents None)."""
        if isinstance(blob, dict) and "rostered" in blob:
            return cls(blob.get("rostered") or {}, blob.get("free_agents"),
                       bool(blob.get("free_agents_assumed_healthy")), blob.get("nba_outs"),
                       blob.get("free_agent_nba_outs"), blob.get("decided"),
                       blob.get("free_agent_decided"), blob.get("notes"),
                       blob.get("unconfirmed_o"), blob.get("o_confirmed"))
        return cls(blob or {}, None)


def playerlist_free_agents(base_path=".") -> list:
    """PLAYERLIST players on no roster in config/ROSTERS.json, PLAYERLIST's spelling.
    Raises if either file is missing: the free-agent guarantee needs both."""
    import json
    import pandas as pd
    base = Path(base_path)
    pl, ros = base / "data" / "PLAYERLIST.xlsx", base / "config" / "ROSTERS.json"
    for p in (pl, ros):
        if not p.is_file():
            raise InjuryFetchError(f"{p} is missing: cannot list the free agents to fetch tags for")
    rosters = json.loads(ros.read_text(encoding="utf-8")).get("rosters") or {}
    on = PlayerIndex({n: n for v in rosters.values() if isinstance(v, list) for n in v})
    names = [str(n) for n in pd.read_excel(pl)["player_name"].dropna()]
    return [n for n in names if on.canonical(n) is None and on.canonical(strip_accents(n)) is None]


def fetch_free_agent_tags(lg, names, verbose: bool = False, notes: dict = None) -> PlayerIndex:
    """{PLAYERLIST name: tag} for every name, from Yahoo's available players
    (lg.free_agents('P'): every NBA player on no team in this league, with his
    status). Raises InjuryFetchError naming anyone Yahoo does not list as
    available -- rostered since the last sync, or a spelling PlayerIndex
    cannot bridge -- never a guessed HEALTHY. notes (S3): a dict to fill with
    each free agent's Yahoo note (yahoo_note), under his PLAYERLIST name, when
    Yahoo's list carries one."""
    try:
        available = lg.free_agents("P")
    except Exception as e:
        raise InjuryFetchError(f"could not list Yahoo's available players: {e}") from e
    if not available:
        raise InjuryFetchError("Yahoo returned no available players")
    idx, said = PlayerIndex(), PlayerIndex()
    for p in available:
        idx[strip_accents(str(p.get("name") or ""))] = normalize_injury_status(p.get("status"))
        nt = yahoo_note(p)
        if nt:
            said[strip_accents(str(p.get("name") or ""))] = nt
    out, missing = PlayerIndex(), []
    for name in names:
        key = idx.canonical(name) or idx.canonical(strip_accents(name))
        if key is None:
            missing.append(name)
        else:
            out[name] = dict.__getitem__(idx, key)
            if notes is not None and said.get(key) is not None:
                notes[name] = dict(said.get(key))
    if missing:
        raise InjuryFetchError(
            "no Yahoo tag for PLAYERLIST free agent(s) " + ", ".join(sorted(missing)) +
            ": Yahoo does not list them as available. Rostered since the last roster sync "
            "(run scripts/sync_transactions.py), or a spelling data_loader.PlayerIndex "
            "cannot bridge (add the case).")
    if verbose:
        tagged = sorted(f"{n} ({t})" for n, t in out.items() if t != "HEALTHY")
        print(f"Free agents: {len(out)} PLAYERLIST free agents tagged, {len(tagged)} non-healthy"
              + (": " + ", ".join(tagged) if tagged else ""))
    return out


# ---------- HELPERS ----------

def strip_accents(text: str) -> str:
    """Return ASCII-only version of a name (e.g., 'Don??i??' -> 'Doncic')."""
    if not isinstance(text, str):
        return text
    return unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode("ascii")


def get_league(oauth) -> "yfa.League":
    """Return League object for your NBA league."""
    return yfa.League(oauth, LEAGUE_KEY)


def normalize_injury_status(status: Optional[str]) -> str:
    """
    Normalize a Yahoo injury status to the designation modules/absence.py names.

    THE 2026-27 VOCABULARY (measured against the live API 2026-10-22)
        P    probable      -> healthy
        Q    questionable  -> the chain
        D    doubtful      -> the chain
        O    out           -> the chain
        OFS  out for season-> a season-long out
    Only O and OFS may occupy an IL slot. SUSP (suspended) and NA (not on an
    NBA roster) are NOT injury designations: they pass through unchanged and
    absence.py treats them as no-effect and logs them. Until 2026-10-22 both
    were mapped to O here, which charged an injury-shaped three-game recovery
    for a suspension.

    The retired designations (GTD, DTD, INJ, IL, IL+) are deliberately NOT
    mapped: anything unknown passes through unchanged so absence.py raises on
    it, naming the vocabulary change. This function normalises spelling; it
    does not decide policy.

    Returns the upper-case designation, or "HEALTHY" for no tag.
    """
    if not status or str(status).strip() == "":
        return "HEALTHY"

    status_upper = str(status).strip().upper()

    # Long forms Yahoo has been seen to use for the live designations.
    status_map = {
        "P": "P",
        "PROBABLE": "P",
        "Q": "Q",
        "QUESTIONABLE": "Q",
        "D": "D",
        "DOUBTFUL": "D",
        "O": "O",
        "OUT": "O",
        "OFS": "OFS",
        "OUT FOR SEASON": "OFS",
        "OUT FOR THE SEASON": "OFS",
        "SUSP": "SUSP",
        "SUSPENDED": "SUSP",
        "NA": "NA",
    }

    return status_map.get(status_upper, status_upper)


def fetch_injury_statuses(
    oauth_file: str = "oauth2.json",
    verbose: bool = False,
    free_agents=None,
) -> "Tags":
    """
    Fetch current injury statuses for every rostered player and every
    PLAYERLIST free agent.

    Args:
        oauth_file: Path to Yahoo OAuth2 credentials file
        verbose: If True, print progress information
        free_agents: the PLAYERLIST free agents to cover; default
            playerlist_free_agents() of the folder holding oauth_file.

    Returns:
        Tags: rostered player -> status, one for every rostered player
        (HEALTHY included: "fetched, nobody tagged" is a full dict of
        HEALTHY, never an empty one -- see the module docstring), and
        .free_agents, one for every PLAYERLIST free agent.
        Status is one of "HEALTHY", "P", "Q", "D", "O", "OFS", or the
        non-injury "SUSP" / "NA" (normalize_injury_status).
    """
    if not YAHOO_API_AVAILABLE:
        raise InjuryFetchError("yahoo_oauth / yahoo_fantasy_api are not installed")
    if not Path(oauth_file).exists():
        raise InjuryFetchError(f"OAuth file not found at {oauth_file}")
    # Authenticate (fail-fast, never prompts).
    try:
        from .yahoo_auth import build_oauth
        oauth = build_oauth(oauth_file, OAuth2=OAuth2)
    except Exception as e:
        raise InjuryFetchError(f"Yahoo auth failed: {e}") from e
    try:
        lg = get_league(oauth)
    except Exception as e:
        raise InjuryFetchError(f"could not open the Yahoo league: {e}") from e
    
    if verbose:
        print("Fetching injury statuses from Yahoo...")
    
    # Get all teams
    try:
        teams_json = lg.teams()
    except Exception as e:
        raise InjuryFetchError(f"could not list the league's teams: {e}") from e
    
    injury_statuses = PlayerIndex()
    all_player_ids = []
    player_id_to_name = {}
    notes = {}                                   # S3: Yahoo's own words, where it gives any
    
    # First pass: collect all player IDs from rosters
    for team_key, team_data in teams_json.items():
        team_name = team_data["name"]
        team_obj = lg.to_team(team_key)
        
        # Get current roster
        try:
            roster = team_obj.roster()
        except Exception as e:
            raise InjuryFetchError(f"could not read {team_name}'s roster: {e}") from e
        
        for player in roster:
            player_id = int(player["player_id"])
            player_name = strip_accents(player["name"])
            
            all_player_ids.append(player_id)
            player_id_to_name[player_id] = player_name
            
            # Get injury status from roster data if available
            # Yahoo sometimes includes status in roster response
            status = player.get("status")
            if status:
                injury_statuses[player_name] = normalize_injury_status(status)
    
    if not all_player_ids:
        raise InjuryFetchError("Yahoo returned no rostered players")

    # Second pass: get detailed player info for more accurate injury status
    # player_details() often has more up-to-date injury info. Its failure is
    # a failed fetch: the roster pass alone is not known to carry every tag.
    if all_player_ids:
        try:
            details = lg.player_details(all_player_ids)
            
            for player_detail in details:
                player_id = int(player_detail["player_id"])
                player_name = player_id_to_name.get(player_id)
                
                if player_name:
                    nt = yahoo_note(player_detail)
                    if nt:
                        notes[player_name] = nt
                    # Check multiple possible status fields
                    status = (
                        player_detail.get("status") or 
                        player_detail.get("injury_status") or
                        player_detail.get("status_full")
                    )
                    
                    normalized = normalize_injury_status(status)
                    
                    # Only update if we found a non-healthy status
                    # (roster endpoint might have already caught it)
                    if normalized != "HEALTHY" or player_name not in injury_statuses:
                        injury_statuses[player_name] = normalized
                        
        except Exception as e:
            raise InjuryFetchError(f"player_details failed ({e}); the roster-level "
                                   "statuses alone are not a complete tag list") from e
    
    # Ensure all players have a status (default to HEALTHY)
    for player_name in player_id_to_name.values():
        if player_name not in injury_statuses:
            injury_statuses[player_name] = "HEALTHY"

    # The free agents: the same guarantee, a status for every one.
    if free_agents is None:
        free_agents = playerlist_free_agents(Path(oauth_file).resolve().parent)
    fa_tags = fetch_free_agent_tags(lg, list(free_agents), verbose=verbose, notes=notes)
    injury_statuses = Tags(injury_statuses, fa_tags, notes=notes)
    
    if verbose:
        # Count by status
        status_counts = {}
        for status in injury_statuses.values():
            status_counts[status] = status_counts.get(status, 0) + 1
        
        print(f"Fetched statuses for {len(injury_statuses)} players:")
        for status, count in sorted(status_counts.items()):
            print(f"  {status}: {count}")
        
        # Show non-healthy players
        non_healthy = {k: v for k, v in injury_statuses.items() if v != "HEALTHY"}
        if non_healthy:
            print("\nNon-healthy players:")
            for player, status in sorted(non_healthy.items()):
                print(f"  {player}: {status}")
    
    return injury_statuses


@dataclass
class InjuryInput:
    """The tags a build runs on, and how it got them."""
    statuses: dict                       # Tags: roster spelling -> status (+ .free_agents);
                                         # Tags.none() if unavailable
    available: bool
    problem: Optional[str] = None        # why they are unavailable
    override: bool = False               # ran anyway (--allow-no-injury-statuses)
    unmatched_healthy: list = field(default_factory=list)
    rostered_without_status: list = field(default_factory=list)
    noted: list = field(default_factory=list)   # SUSP / NA: no-effect, logged
    season_out_conflicts: list = field(default_factory=list)   # OFS vs a stated return

    def record(self) -> dict:
        return {
            "available": self.available,
            "count": len(self.statuses),
            "non_healthy": sorted(n for n, v in self.statuses.items() if str(v).upper() != "HEALTHY"),
            "problem": self.problem,
            "override": self.override,
            "unmatched_healthy": list(self.unmatched_healthy),
            "rostered_without_status": list(self.rostered_without_status),
            # Not injury designations and not an absence rule: the baseline
            # hazard already carries their games through projected GP. Named
            # here so an INJURY_OVERRIDES entry can be judged (Nick, 10-22).
            "noted_tags": list(self.noted),
            # OFS against a stated return, resolved in the overrides file's
            # favour because --allow-season-out-conflict was passed.
            "season_out_override": bool(self.season_out_conflicts),
            "season_out_conflicts": list(self.season_out_conflicts),
            # The PLAYERLIST free agents' tags (10-28): they set the roster
            # plan's stand-in level, never a rostered player's availability.
            "free_agents": _fa_record(self.statuses),
        }


def _fa_record(statuses) -> dict:
    fa = getattr(statuses, "free_agents", None)
    return {"count": None if fa is None else len(fa),
            "non_healthy": None if fa is None else sorted(
                f"{n} ({t})" for n, t in fa.items() if str(t).upper() != "HEALTHY"),
            "assumed_healthy": bool(getattr(statuses, "free_agents_assumed_healthy", False))}


def injury_input(fetch: Optional[Callable[[], dict]], rostered, needed: bool,
                 allow_missing: bool = False, not_fetched_reason: Optional[str] = None,
                 projections=None, allow_season_out_conflict: bool = False) -> InjuryInput:
    """Fetch (if `fetch` is given), resolve names, settle OFS, and decide.

    needed: this run prices lines/odds from the tags (simulations on, not
    --repro). Unavailable tags on a needed run RAISE InjuryStatusesUnavailable
    unless allow_missing -- then the run goes ahead on no tags and the record
    says so. A tag whose name matches no rostered player raises
    absence.UnresolvedTagName (never a dropped tag).

    projections (name -> PlayerProjection, with INJURY_OVERRIDES applied):
    an OFS tag the overrides file states a return for raises
    absence.SeasonOutConflict, unless allow_season_out_conflict -- then the
    OVERRIDE WINS, the tag is dropped for this run, and record() carries the
    conflict for the report metadata and the capture.
    """
    from . import absence
    problem = None
    raw = {}
    if fetch is None:
        problem = f"not fetched ({not_fetched_reason or 'no fetch attempted'})"
    else:
        try:
            raw = fetch()
        except InjuryFetchError as e:
            problem = f"fetch failed: {e}"
        else:
            if not raw:
                problem = "fetch returned nothing"
    if problem is not None:
        if needed and not allow_missing:
            raise InjuryStatusesUnavailable(
                f"no injury statuses: {problem}. Every betting line and odds figure would be "
                "priced as though nobody in the league is hurt. Fix the fetch, or pass "
                "--allow-no-injury-statuses to run anyway (recorded in the report metadata "
                "and the point-in-time capture).")
        # Priced without tags, and recorded as such: nobody is tagged, the
        # free agents included (Tags.none).
        return InjuryInput(Tags.none(), False, problem, override=needed)
    resolved, unmatched, missing = absence.resolve_tags(raw, rostered)
    resolved, conflicts = absence.resolve_season_out_conflicts(
        resolved, projections, allow_season_out_conflict)
    # The free agents ride apart: resolve_tags sees rostered players only.
    resolved = Tags(resolved, getattr(raw, "free_agents", None))
    return InjuryInput(resolved, True, None, False, unmatched, missing,
                       absence.noted_tags(resolved), conflicts)


if __name__ == "__main__":
    import argparse
    import json
    
    parser = argparse.ArgumentParser(
        description="Fetch current injury statuses from Yahoo Fantasy API"
    )
    parser.add_argument(
        "--output",
        type=str,
        default=None,
        help="Output file path for JSON (optional, prints to stdout if not specified)",
    )
    parser.add_argument(
        "--oauth-file",
        type=str,
        default="oauth2.json",
        help="Path to Yahoo OAuth2 credentials file",
    )
    
    args = parser.parse_args()
    
    statuses = fetch_injury_statuses(oauth_file=args.oauth_file, verbose=True)
    
    if args.output:
        with open(args.output, 'w', encoding="utf-8") as f:
            json.dump(statuses.to_json(), f, indent=2)
        print(f"\nSaved to {args.output}")
    else:
        print("\nJSON output:")
        print(json.dumps(statuses.to_json(), indent=2))
