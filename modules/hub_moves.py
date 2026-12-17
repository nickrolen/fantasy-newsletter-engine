"""
hub_moves.py -- the hub's moves: every move of the season, by budget week (task 43).

The hub's "Moves" section used to show the last 7 days. It now shows every
move of the season under a week picker, each move under the BUDGET WEEK it
counts in (LEAGUE_RULES rules 6-7, 14; Nick, 11-05):

  - a Yahoo add is placed by transaction_rulings.add_budget_week, the one
    function that decides an add's week, with the same `ledger` argument
    adds_by_budget_week uses (transaction_rulings.ledger_by_mode: the move
    ledger's claims in "on" mode, the claim_week rulings alone in "shadow").
    Never a second rule;
  - a drop paired with an add (one Yahoo add/drop) is shown with its add;
    a standalone drop and a trade are shown under the week they happened in;
  - a voided add (TRANSACTION_RULINGS "void": Paul George 10-26, Franz Wagner
    10-25) counts nowhere and is HIDDEN (Nick, 11-05: hidden completely, not
    struck). A real drop in the same Yahoo transaction is a real move: it is
    shown as an ordinary drop under the week it happened in (Hayden's
    Wagner add/drop: the Buzelis drop). A move that was only the voided add
    is not shown at all. (A later, separate drop of the same player stayed
    until 11-10; task 48h's rule (a) below now hides it -- Garrett's Paul
    George drop, 10-26 07:29, and Hayden's Wagner drop, 10-25 22:40 --
    flagged for Nick in claude/HUB_POLISH3_RESULT_2026-11-10.md);
  - a ROUND-TRIP DROP is hidden too (task 48h; Nick, 11-10), display only:
    counts, logs and scoring are unchanged. A drop of player P by manager M
    is hidden when a voided add of P by M cancels it, one drop per voided
    add: (b) the drop just before the voided add, so the drop was undone
    (Benton's 11-09 Anthony Davis drop); otherwise (a) the drop just after
    it, so the drop removes a player who never really arrived (Benton's
    11-09 Ty Jerome drop). A real drop after a voided re-add stays (Nick's
    11-23 Daniels drop for Durant). NOT "the same transaction as
    a voided add": that would hide Hayden's 10-25 Buzelis drop, a real drop
    Nick kept on 11-05 (pinned by a test). A move that loses every part this
    way is not shown at all (round_trip_drops);
  - a VOIDED DROP (TRANSACTION_RULINGS "void" with "type": "drop"; Nick,
    11-23; 5f) is hidden the same way: taken out of its move before the
    feed is built, the move dropped when nothing else is left. The round
    trips above are computed on Yahoo's log as before, so a voided drop
    never shifts which drop a voided add cancels; a drop both rules hide is
    hidden once (transaction_rulings.voided_drops);
  - a pre-season move (before the season's first fantasy day; rule 14:
    counted nowhere) is shown under "Pre-season";
  - a group-chat entry in the move ledger that is not applied yet (pending),
    or was flagged (missing, conflict), is shown under its claim week with its
    state. An applied entry is its Yahoo transaction, shown once; a pending
    entry whose adds are already in Yahoo's log (Monday, before the night's
    verification) is shown once, as the Yahoo move. A ledger void is Nick's
    typo (never posted), not a move: not shown;
  - IL STEPS (HL1, 12-17): each player put in an IL slot and each one taken off
    it onto the active roster is an item of its own, under the week of its day
    (il_steps). Yahoo's transaction log has no slot changes, so they are read
    from what Yahoo recorded day by day: every finished day's lineup
    (data/LINEUPS.xlsx, each rostered player's slot) against the day before,
    and, for today, the live IL slots the last sync kept (data/IL_SLOTS.json)
    against the last finished day. A step has a day and no time (none is
    recorded); nothing is inferred: a player dropped or traded from an IL slot
    is that move alone, and who was in IL on the first day has no step. It uses
    no add. A pending chat entry of IL parts alone that the slots already show
    is shown once, as the steps;
  - each week opens with the adds each manager used of the budget: the one
    counter's totals (adds_by_budget_week), plus, in "on" mode, the week's
    live chat claims not yet in Yahoo (the power table's own rule). The
    Yahoo adds placed here must equal adds_by_budget_week's, week by week and
    manager by manager, or the build RAISES: the transaction log and the
    synced waivers files disagree, and the page would show two counts.

The page computes nothing: every week's tab is built here, every value a
string (hub_page prints them).
"""

from __future__ import annotations

from datetime import date, datetime

PRE = "pre"


class MovesError(RuntimeError):
    """The moves cannot be placed; the reason is named."""


def _first_day(schedule: dict) -> date:
    starts = [date.fromisoformat(str(w["start_date"])[:10]) for w in (schedule or {}).get("weeks", [])]
    if not starts:
        raise MovesError("no fantasy weeks in config/SCHEDULE.json: no move can be placed")
    return min(starts)


def _weeks(schedule: dict) -> dict:
    return {int(w["week"]): (date.fromisoformat(str(w["start_date"])[:10]),
                             date.fromisoformat(str(w["end_date"])[:10]))
            for w in (schedule or {}).get("weeks", [])}


def week_label(w: int, weeks: dict) -> str:
    a, b = weeks[w]
    tail = f"{b.day}" if b.month == a.month else f"{b.strftime('%b')} {b.day}"
    return f"Week {w} \u00b7 {a.strftime('%b')} {a.day}\u2013{tail}"


def happened_in(t: dict, first: date):
    """The week a transaction happened in (its logged fantasy week, the league
    clock), PRE before the season, else RAISES (after the season, or a
    logged week of None inside it)."""
    if t.get("fantasy_week") is not None:
        return int(t["fantasy_week"])
    if date.fromisoformat(t["league_day"]) < first:
        return PRE
    raise MovesError(f"transaction {t['key']} ({t['league_day']}) is in no fantasy week and not "
                     "before the season: it cannot be placed")


def _voided(rulings, day: str, manager: str, player: str) -> bool:
    return any(r.kind == "void" and r.matches(day, manager, "add", player) for r in rulings)


def round_trip_drops(transactions: list, rulings) -> dict:
    """Task 48h: {transaction key: [players whose drop is hidden]}. Each voided
    add of player P by manager M cancels exactly ONE drop of P by M:
      (b) the drop just before it, when that is M's latest move of P and on
          the same league day -- the drop was undone by the voided re-add
          (Benton's 11-09 Anthony Davis);
      (a) otherwise the drop just after it -- the drop removes a player who
          never really arrived (Benton's 11-09 Ty Jerome; Garrett's Paul
          George, Hayden's Wagner).
    One voided add, one hidden drop (Nick, 11-23: "I want the moves ledger to
    make sense"). Before, rule (a) also hid a REAL drop that followed a
    voided re-add: Nick's 11-23 test dropped Daniels (1:19), re-added him
    (1:33, void) and then dropped him for Durant (1:43, real); the voided
    re-add paired with the 1:19 drop AND the 1:43 one, and the real drop
    vanished from Market > Moves. Adds and drops are ordered by Yahoo's
    timestamp; a player is matched as transaction_rulings matches him
    (accents, suffixes)."""
    from .transaction_rulings import _same_player
    moves = []                              # (ts, key, action, manager, player, day)
    for t in transactions:
        if t["type"] == "trade":
            continue
        for p in t["players"]:
            if p["action"] == "add" and (p.get("to") or {}).get("type") == "team":
                moves.append((int(t["timestamp"]), t["key"], "add", p["to"]["manager"], p["name"],
                              t["league_day"]))
            elif p["action"] == "drop" and (p.get("from") or {}).get("type") == "team":
                moves.append((int(t["timestamp"]), t["key"], "drop", p["from"]["manager"], p["name"],
                              t["league_day"]))
    moves.sort(key=lambda x: (x[0], x[1], x[2] != "add"))
    hidden: dict = {}
    done = set()                            # indexes of drops already cancelled
    for i, (ts, key, act, m, n, day) in enumerate(moves):
        if act != "add" or not _voided(rulings, day, m, n):
            continue
        seq = [j for j, x in enumerate(moves) if x[3] == m and _same_player(x[4], n)]
        k = seq.index(i)
        prev = seq[k - 1] if k > 0 else None
        nxt = seq[k + 1] if k + 1 < len(seq) else None
        if prev is not None and moves[prev][2] == "drop" and prev not in done and moves[prev][5] == day:
            pick = prev                     # (b) the voided re-add undid this drop (the same league day:
            #                                 a drop weeks earlier was real -- Nick's 11-09 Quickley drop)
        elif nxt is not None and moves[nxt][2] == "drop" and nxt not in done:
            pick = nxt                      # (a) he never really arrived
        else:
            continue
        done.add(pick)
        hidden.setdefault(moves[pick][1], []).append(moves[pick][4])
    return hidden


def place(t: dict, rulings, schedule: dict, ledger, first: date) -> dict:
    """Where one logged transaction is shown: {"bucket": week | PRE, "adds":
    [(manager, player)] that count there, "void": [players whose add is
    voided]}. Adds through add_budget_week; RAISES on an add that counts
    nowhere for no recorded reason, and on two adds of one transaction
    counting in different weeks (one move, one week)."""
    from . import transaction_rulings as tr
    when = happened_in(t, first)
    adds = [p for p in t["players"] if p["action"] == "add" and (p.get("to") or {}).get("type") == "team"]
    if t["type"] == "trade" or not adds:
        return {"bucket": when, "adds": [], "void": []}
    buckets, counted, void = set(), [], []
    for p in adds:
        m, n = p["to"]["manager"], p["name"]
        bw = tr.add_budget_week({"date": t["league_day"], "manager": m, "player": n}, rulings, schedule,
                                ledger)
        if bw is not None:
            buckets.add(int(bw))
            counted.append((m, n))
        elif _voided(rulings, t["league_day"], m, n):
            buckets.add(when)
            void.append(n)
        elif when == PRE:
            buckets.add(PRE)
        else:
            raise MovesError(f"the add {t['league_day']} {m} {n} counts in no week, and it is neither "
                             "voided nor pre-season: it cannot be placed")
    if len(buckets) != 1:
        raise MovesError(f"transaction {t['key']} has adds counting in different weeks "
                         f"({sorted(map(str, buckets))}): one move is shown in one week")
    return {"bucket": buckets.pop(), "adds": counted, "void": void}


def yahoo_item(t: dict, pl: dict, schedule: dict, hide_drops=()):
    """transaction_log.feed_item with every voided add left out (task 45:
    hidden, not struck) and every round-trip drop in `hide_drops` left out
    (task 48h), or None when nothing else was in the move. What is
    left of an add/drop is shown as what it now is (a drop). When the add
    counts in a week other than the one it happened in and no ruling says so:
    "week N claim"."""
    from . import transaction_log as tlog
    it = tlog.feed_item(t, schedule)
    it["parts"] = [dict(x) for x in it["parts"]]
    for n in pl["void"]:
        hit = [x for x in it["parts"] if x["kind"] == "add" and x["text"] == f"added {n}"]
        if len(hit) != 1:
            raise MovesError(f"transaction {t['key']}: the voided add of {n} is not one part of its move")
        it["parts"].remove(hit[0])
    for n in hide_drops:
        hit = [x for x in it["parts"] if x["kind"] == "drop" and x["text"] == f"dropped {n}"]
        if len(hit) != 1:
            raise MovesError(f"transaction {t['key']}: the round-trip drop of {n} is not one part of its move")
        it["parts"].remove(hit[0])
    if pl["void"] or hide_drops:
        if not it["parts"]:
            return None                                  # only the voided add: no move to show
        it["what"] = ", ".join(x["text"] for x in it["parts"])
        it["note"] = "; ".join(x for x in it["note"].split("; ") if x and x != "voided: counts nowhere")
        kinds = {x["kind"] for x in it["parts"]}
        it["kind"] = "add" if kinds == {"add"} else "drop" if kinds == {"drop"} else "add-drop"
    when = t.get("fantasy_week")
    if isinstance(pl["bucket"], int) and when is not None and pl["bucket"] != int(when) \
            and f"week {pl['bucket']}" not in it["note"]:
        it["note"] = "; ".join(x for x in (it["note"], f"week {pl['bucket']} claim") if x)
    return it


def il_steps(lineups, live: dict = None, rosters: dict = None) -> list:
    """Every IL step Yahoo's own daily records show (the module docstring):
    [{"day": date, "manager", "player", "to": "il" | "active"}], by day,
    manager, then placements before activations, then name. lineups: the
    LINEUPS rows (dicts: date, manager, player_name, slot), finished days;
    live: IL_SLOTS.json ({"fetched_at", "slots"}) with rosters (ROSTERS.json's
    {manager: [names]}): its day counts only when it is after the last
    finished one."""
    from .data_loader import IL_SLOTS, PlayerIndex
    by: dict = {}
    for r in lineups:
        by.setdefault(str(r["manager"]), {}).setdefault(str(r["date"])[:10], {})[str(r["player_name"])] = \
            str(r["slot"]).upper() in IL_SLOTS
    out = []

    def steps(m, day, was: dict, now: dict):
        idx = PlayerIndex(was)
        for n, il in now.items():
            before = idx.get(n)                      # None: he was not on this roster that day
            if il and not before:
                out.append({"day": date.fromisoformat(day), "manager": m, "player": n, "to": "il"})
            elif before and not il:
                out.append({"day": date.fromisoformat(day), "manager": m, "player": n, "to": "active"})
    for m, days in by.items():
        ds = sorted(days)
        for a, b in zip(ds, ds[1:]):
            steps(m, b, days[a], days[b])
        if live and rosters and ds:
            day = str(live["fetched_at"])[:10]       # the league clock's own day (its offset rides in it)
            if day > ds[-1]:
                if m not in rosters or m not in live["slots"]:
                    raise MovesError(f"data/IL_SLOTS.json and config/ROSTERS.json must both name {m}")
                here = PlayerIndex({n: True for n in live["slots"][m]})
                steps(m, day, days[ds[-1]], {n: bool(here.get(n)) for n in rosters[m]})
    out.sort(key=lambda s: (s["day"], s["manager"], s["to"] != "il", s["player"]))
    return out


def il_item(s: dict) -> dict:
    """One IL step as the feed shows it (transaction_log.feed_item's shape; the
    part's words are move_ledger.feed_item's own). No time is recorded: "", and
    the day's timed moves are listed above it."""
    from .league_clock import league_tz
    d = s["day"]
    text = f"{s['player']} {'to' if s['to'] == 'il' else 'off'} IL"
    return {"_ts": int(datetime(d.year, d.month, d.day, tzinfo=league_tz()).timestamp()), "day": d.strftime("%a"),
            "date": f"{d.month}/{d.day}", "time": "", "who": s["manager"], "what": text,
            "parts": [{"kind": "il", "marker": "IL", "text": text}], "note": "", "state": "Applied", "kind": "il"}


def _il_done(e: dict, steps: list) -> bool:
    """A ledger move of IL parts alone, every one of which Yahoo's slots show
    on its window's day or after."""
    from .transaction_rulings import _same_player
    p = e["parsed"]
    if e["kind"] != "move" or p["add"] or p["drop"] or p.get("add_il"):
        return False
    w = date.fromisoformat(e["window"])
    want = [(n, "il") for n in p["il_place"]] + [(n, "active") for n in p["il_activate"]]
    return bool(want) and all(any(s["to"] == to and s["manager"] == p["manager"] and s["day"] >= w
                                  and _same_player(s["player"], n) for s in steps) for n, to in want)


def by_week(transactions: list, rulings, schedule: dict, ledger, counts: dict, *, week: int,
            managers, budget: int, mode: str, ledger_entries=(), ledger_states=(),
            live_claims=(), il=()) -> dict:
    """The moves block: one tab per week from Pre-season (if any move is
    pre-season) to `week`, the current one by default. `counts` is
    adds_by_budget_week's {budget week: {manager: [players]}} (by mode);
    `live_claims` the hub view's live chat claims (move_ledger.hub_view);
    `il` the season's IL steps (il_steps)."""
    from . import move_ledger as ml
    first = _first_day(schedule)
    weeks = _weeks(schedule)
    if mode not in ml.MODES:
        raise MovesError(f"ledger mode {mode!r}: one of {ml.MODES}")
    buckets: dict = {}
    placed: dict = {}
    from . import transaction_rulings as tr
    hidden = round_trip_drops(transactions, rulings)
    for key, names in tr.voided_drops(transactions, rulings).items():
        have = hidden.setdefault(key, [])
        have += [n for n in names if n not in have]      # both rules: hidden once, not an error
    for t in transactions:
        pl = place(t, rulings, schedule, ledger, first)
        it = yahoo_item(t, pl, schedule, hidden.get(t["key"], ()))
        if it is not None:
            buckets.setdefault(pl["bucket"], []).append(it)
        for m, n in pl["adds"]:
            placed.setdefault(pl["bucket"], {}).setdefault(m, []).append(n)

    # the one counter's totals and the log's placement must be the same adds
    def norm(c):
        from .transaction_log import strip_accents
        return {int(w): {m: sorted(strip_accents(n) for n in v) for m, v in by.items() if v}
                for w, by in c.items() if any(by.values())}
    if norm(placed) != norm(counts):
        a, b = norm(placed), norm(counts)
        diff = [f"week {w} {m}: log {a.get(w, {}).get(m, [])} vs counter {b.get(w, {}).get(m, [])}"
                for w in sorted(set(a) | set(b)) for m in sorted(set(a.get(w, {})) | set(b.get(w, {})))
                if a.get(w, {}).get(m, []) != b.get(w, {}).get(m, [])]
        raise MovesError("the transaction log's adds, placed by add_budget_week, differ from "
                         "adds_by_budget_week's (the synced waivers files): " + "; ".join(diff)
                         + ". Run python scripts\\nightly.py (or python scripts\\state.py pull)")

    # the ledger: entries not yet applied (or flagged), under their claim week;
    # a carried claim (S6, rule 16) at its new window, shown "Carried"
    for e in ml.carried(ledger_entries, ledger_states):
        st = ml.state_of(e, ledger_states)
        if st not in ("pending", "missing", "conflict"):
            continue
        claims = [{"manager": e["parsed"]["manager"], "player": n, "window": e["window"]}
                  for n in ml.entry_adds(e["parsed"])] if e["kind"] == "move" else []   # S5: a stash's add too
        if st == "pending" and claims and all(ml.claim_in_log(transactions, c) for c in claims):
            continue                                   # Yahoo's move shows it
        if st == "pending" and _il_done(e, il):
            continue                                   # HL1: the IL steps show it
        claimed = datetime.fromisoformat(e["claimed_at"])
        it = ml.feed_item(e, st, claimed, date.fromisoformat(e["window"]))
        buckets.setdefault(int(e["claim_week"]), []).append(it)

    for s in il:                                       # HL1: under the week of the step's day
        k = next((w for w, (a, b) in weeks.items() if a <= s["day"] <= b), PRE if s["day"] < first else None)
        if k is None:
            raise MovesError(f"the IL step {s['day']} {s['manager']} {s['player']} is in no fantasy week")
        buckets.setdefault(k, []).append(il_item(s))

    pending = {}
    if mode == "on":                                   # a claim is used once posted (rule 12)
        for c in live_claims:
            if not ml.claim_in_log(transactions, c):
                pending.setdefault(int(c["claim_week"]), {}).setdefault(c["manager"], []).append(c["player"])

    bad = [k for k in buckets if k != PRE and (int(k) > int(week) or int(k) not in weeks)]
    if bad:
        raise MovesError(f"moves placed in week(s) {sorted(bad)}, after the current week {week}: "
                         "a move counts in the week it was made or claimed, never a later one")
    keys = ([PRE] if PRE in buckets else []) + [w for w in sorted(weeks) if w <= int(week)]
    if int(week) not in weeks:
        raise MovesError(f"week {week} is not in config/SCHEDULE.json")
    tabs = []
    for k in keys:
        items = sorted(buckets.get(k, []), key=lambda x: x["_ts"], reverse=True)
        items = [{kk: vv for kk, vv in x.items() if kk != "_ts"} for x in items]
        if k == PRE:
            tabs.append({"key": PRE, "label": "Pre-season", "used": None,
                         "used_note": "Pre-season moves count in no week and have no limit.",
                         "items": items})
            continue
        used = []
        for m in managers:
            n = len((counts.get(k) or {}).get(m, [])) + len((pending.get(k) or {}).get(m, []))
            used.append({"manager": m, "text": f"{m} {n} of {budget}", "over": n > int(budget)})
        tabs.append({"key": str(k), "label": week_label(k, weeks), "used": used,
                     "used_note": ("Adds used: a group-chat claim counts the moment it is posted."
                                   if mode == "on" else
                                   "Adds used: a group-chat claim counts in the week it was made "
                                   "once its claim-week ruling is written; listed as Pending until "
                                   "then (the ledger runs in shadow mode)."),
                     "items": items})
    return {"weeks": tabs, "default": str(int(week)),
            "empty": "No moves in this week.",
            "note": ("Every move of the season, under the week whose add budget it used: a "
                     "group-chat claim under the week it was claimed in, though it joins the roster "
                     "the next Monday; a drop with the add it was paired with; a drop or a "
                     "trade on its own under the week it happened. Times are Pacific.")}


def build(base_path, schedule: dict, week: int, *, managers, budget: int, live_claims=()) -> dict:
    """by_week from the league folder: the transaction log, the rulings, the
    ledger (entries and states), the mode and the IL steps. RAISES if the log
    is missing (the nightly sync writes it)."""
    from pathlib import Path
    from . import transaction_log as tlog, transaction_rulings as tr, move_ledger as ml
    base = Path(base_path)
    if not (base / tlog.LOG_FILE).is_file():
        raise MovesError(f"{tlog.LOG_FILE.as_posix()} is missing: run python scripts\\nightly.py "
                         "(or python scripts\\sync_transactions.py --nightly)")
    rows = ml.read_rows(base)
    return by_week(tlog.transactions(base), tr.load_all(base, schedule), schedule,
                   tr.ledger_by_mode(base), tr.adds_by_budget_week(base, schedule), week=week,
                   managers=managers, budget=budget, mode=ml.mode(), ledger_entries=ml.entries(rows),
                   ledger_states=ml.read_states(base), live_claims=live_claims,
                   il=window_il_steps(read_il_steps(base), schedule))


def window_il_steps(steps: list, schedule: dict) -> list:
    """Nick 12-17: Moves shows only the IL steps made in a window (LEAGUE_RULES rule 4: IL slots change only on the
    Monday a fantasy week starts; weeks 7 and 17 have one). A step Yahoo's lineups show on any other day is left out
    of the feed (read_il_steps keeps every step: its replay against Yahoo's own IL slots needs them all)."""
    weeks = schedule.get("weeks") if isinstance(schedule, dict) else None
    if not weeks:
        raise MovesError("the schedule has no weeks: the IL steps' window days can't be told")
    starts = {str(w["start_date"])[:10] for w in weeks}
    return [s for s in steps if s["day"].isoformat() in starts]


def read_il_steps(base_path) -> list:
    """il_steps from the league folder ([] before the season's first logged
    day)."""
    import json
    from pathlib import Path
    from .data_loader import load_lineups
    from .roster_plan import IL_FILE
    base = Path(base_path)
    log, live, ros = base / "data" / "LINEUPS.xlsx", base / IL_FILE, base / "config" / "ROSTERS.json"
    if not log.is_file():
        return []
    blob = json.loads(live.read_text(encoding="utf-8")) if live.is_file() else None
    rosters = json.loads(ros.read_text(encoding="utf-8"))["rosters"] if ros.is_file() else None
    return il_steps(load_lineups(log)[["date", "manager", "player_name", "slot"]].to_dict("records"), blob, rosters)
