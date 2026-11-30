"""
gm_context.py -- what the GM agent's tools (gm_price, gm_scout) read, built
once per question, READ-ONLY (claude/HANDOFF_G1_GM_ENGINE_TOOLS_2026-11-30.md;
claude/GM_AGENT_BRAINSTORM_2026-11-29.md s.3).

    load(base, now=None) -> Context

Nothing here is a second definition. Each input comes from the engine's own
builder, the one the nightly or the hub uses:
  - the advice inputs: advice_live.build (the clock's horizon -- a Monday move
    before this week's window closes, a chat move after it -- the rosters with
    the ledger's pending moves applied, the pool without the reserved players,
    the adds left by budget week, the tags, the season pass's roster plan, the
    stakes, the keep chances);
  - the ledger: move_ledger.World.from_base, read_rows, read_states (who
    reserved a player, the adds used by budget week);
  - the opponents and tie values: advice_live.opponents_for;
  - the grid: Team > Schedule's own day (hub_v2.ranges.Source and day_fill)
    on the hub's Availability, built with the hub's own functions in the
    order hub_state.build calls them (Availability.from_data,
    next_week_availability, for_free_agents). Built lazily: scout and price
    need it, a parse error does not.

Writes nothing: every reader here only reads (tests/test_gm_price.py proves it
with scripts/hash_state.py's record).
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, datetime
from pathlib import Path
from typing import Optional


class GMError(RuntimeError):
    """An input the GM tools cannot read; the input is named. Never defaulted."""


@dataclass
class Grid:
    """Team > Schedule's numbers: ranges.Source over this week's and next
    week's Availability, the free agents' Availability, and the weeks' days."""
    src: object
    fa_av: object
    wk_dates: dict            # {week: [days]}
    today: date
    week: int                 # the fantasy week holding today


@dataclass
class Context:
    base: Path
    now: datetime
    data: object
    inputs: object            # advice_v2.MondayInputs (advice_live.build)
    hz: object                # advice_v2.Horizon
    meta: dict
    world: object             # move_ledger.World
    rows: list
    states: list
    _grid: Optional[Grid] = field(default=None, repr=False)
    _latest: object = field(default=None, repr=False)

    @property
    def managers(self) -> list:
        from .data_loader import MANAGERS
        return list(MANAGERS)

    def opponents(self, weeks) -> tuple:
        """({manager: {week: opponent or None}}, {(manager, week): tie value})
        for every manager: advice_live.opponents_for, the run's own."""
        from . import advice_live as al
        return al.opponents_for(self.data, [int(w) for w in weeks], self.managers)

    def grid(self) -> Grid:
        if self._grid is None:
            self._grid = build_grid(self.base, self.now, self.data, list(self.inputs.pool))
        return self._grid

    def advice_latest(self) -> Optional[dict]:
        """output/advice_latest.json (advice_live.read_latest), or None when
        it is missing or unreadable (the callers say so)."""
        if self._latest is None:
            from . import advice_live as al
            try:
                self._latest = al.read_latest(self.base)
            except Exception:                    # noqa: BLE001 -- "no advice on file" is said by the caller
                self._latest = False
        return self._latest or None

    def live_entries(self) -> list:
        from . import move_ledger as ml
        return ml.live(self.world, ml.entries(self.rows), self.states)

    def adds_used(self, week: int) -> dict:
        """{manager: [players]} counted against budget week `week`: the
        ledger's one counter (move_ledger.adds_used)."""
        from . import move_ledger as ml
        return ml.adds_used(self.world, ml.entries(self.rows), self.states, int(week))


def load(base_path=".", now: datetime = None) -> Context:
    """The context as of `now` (the league clock; default now). Raises
    GMError when no window is left this season."""
    from . import advice_live as al, move_ledger as ml
    from .data_loader import load_all_data
    from .league_clock import league_now
    base = Path(base_path)
    now = now or league_now()
    if now.tzinfo is None:
        raise GMError("the GM tools run on the league clock (an aware datetime)")
    data = load_all_data(base, current_week=None)
    inputs, hz, meta = al.build(base, now, data=data)
    if inputs is None:
        raise GMError(f"nothing to price: {meta.get('note')}")
    world = ml.World.from_base(base, now=now, data=data)
    return Context(base=base, now=now, data=data, inputs=inputs, hz=hz, meta=meta, world=world,
                   rows=ml.read_rows(base), states=ml.read_states(base))


def build_grid(base: Path, now: datetime, data, fa_names) -> Grid:
    """Team > Schedule's source, built with hub_state's own functions in
    hub_state.build's order (its lines 'the tags', 'players', 'the grid' and
    'free agents'): this week's Availability on Yahoo's rosters and IL slots,
    next week's with the ledger's pending moves (next_week_availability), the
    free agents' (for_free_agents, their own tags). fa_names: the free agents a
    move may add (the advice pool)."""
    from . import nba_schedule as ns, tag_records, week_state as ws
    from .hub_state import (Availability, HubInputError, free_agent_tags, free_agent_decided, hub_config,
                            next_week_availability)
    from .hub_v2 import ranges
    from .roster_plan import check_against_rosters, load_il_slots
    from .schedule_strength import augment_player_info_from_lineups, build_player_info_map
    from .simulator_betting import schedule_week_dates
    today = now.date()
    week = ws.week_for_date(data, today)
    rosters = {m: list(v) for m, v in data.get_current_rosters().items()}
    tag_row = tag_records.latest(base)
    tags = tag_records.hub_tags(tag_row, [n for v in rosters.values() for n in v])
    il_state = load_il_slots(base, data)
    if int(il_state.get("fantasy_week", -1)) != week:
        raise GMError(f"data/IL_SLOTS.json is for fantasy week {il_state.get('fantasy_week')}, not week "
                      f"{week}: pull the state (python scripts\\state.py pull)")
    check_against_rosters(il_state, rosters)
    il_slots = {m: list(v) for m, v in (il_state.get("slots") or {}).items()}
    info = build_player_info_map(data.playerlist)
    augment_player_info_from_lineups(info, rosters, data.lineups)
    t = tag_row.get("tags") or {}
    av = Availability.from_data(data, rosters, il_slots, tags, data.injury_overrides or {"players": []},
                                week, info, today, nba_outs=t.get("nba_outs") or {},
                                decided=t.get("decided") or {})
    try:
        next_av, _note = next_week_availability(base, now, data, av, week, tag_row, tags)
    except HubInputError as e:
        raise GMError(str(e)) from None
    wk_dates = {int(w): list(v) for w, v in schedule_week_dates(data).items()}
    src = ranges.Source(av, next_av, week, wk_dates, hub_config()["light_night_max"],
                        ns.standin_team_dates(data.nba_schedule))
    names = list(dict.fromkeys(fa_names))
    fa_av = av.for_free_agents(names, free_agent_tags(tag_row, names),
                               decided=free_agent_decided(tag_row, names))
    return Grid(src, fa_av, wk_dates, today, week)
