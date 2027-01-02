"""
bot_apply.py -- the Yahoo bot's run at a Monday window (G3b, 2026-12-07;
claude/HANDOFF_G3B_YAHOO_BOT_WIRING_2026-12-07.md, claude/SELF_RUNNING_DESIGN.md s.6.5).

The window-day nightly publishes the Monday checklist (modules/nightly.py step 5b,
output/move_checklist_week{N}.json) and commits it. Then, in the same job (run.yml, so
inside the one newsletter-state concurrency group), this script:

    due     decides whether the bot runs now: roster_moves.auto_apply is not "off"; a
            checklist on file whose window is TODAY on the league clock; the window not
            yet closed; and this window not run before (its result file). In "on", a
            checklist with no lines is not due. Under the workflow it writes due=, week=
            and mode= to $GITHUB_OUTPUT.
    run     applies the checklist's lines through modules/yahoo_bot.apply_lines in the
            config's mode, the session from the YAHOO_BOT_SESSION secret, each move
            confirmed through the read-only API (--oauth). The result and the screenshots
            go to output/bot_runs/week{N}/ (state, in the manifest). A "started" result
            is written BEFORE the browser opens, so a run that dies half way is never
            run again: the issue says so and a person checks Yahoo.
    issue   the window's issue (label bot-run, one per window): what the bot did, or in
            dry_run would have done, line by line; what is left for a person; the
            fresh-sign-in text when the session expired.

MODES (config roster_moves.auto_apply, required: modules/yahoo_bot.auto_apply_mode)
    off      the bot never runs; the checklist is for a person.
    dry_run  walks each line to Yahoo's submit and stops (screenshot); also opens each
             of the commissioner's team's three pages (the page check), so a window with
             no lines still shows whether the session works from the runner.
    on       submits, confirms through the API, stops a team at its first surprise.

TR1 (2026-12-19; claude/HANDOFF_TR1_BOT_APPROVES_TRADES_2026-12-19.md): the bot approves a pending
trade at the window when it exactly matches Nick's trade entry (config roster_moves.approve_trades,
required whenever a checklist has a trade line: off / dry_run / on; yahoo_bot.TradeContext). After
a confirmed approval ("on" only), the trade is written into config/TRADES.json
(modules/trade_record.record, once). The issue gains a Trades section: what each trade line found,
Yahoo's pending trades no entry matched, the record, and the window's pick-only trades (no
checklist line, so a person approves them).

TR2 (2026-12-21; claude/HANDOFF_TR2_TRADES_AND_BOT_2026-12-21.md): the trade pages are Yahoo's own
View Trade page, opened straight by its trade id (yahoo_bot.TRADE_PAGES, from Nick's recon), the ids
from the read-only API's pending trades (yahoo_bot.make_pending_trade_ids); a trade entry's drop that
rides with it must be the drop Yahoo's trade carries. A team blocked by a healthy player in its IL
slot makes its own clearing lines first, and the bot confirms its IL slots are valid (the config's
il_eligible_tags) before the rest. `pending-ids` prints what the read-only API lists as pending
trades and the page the bot would open for each (read-only; for Nick, while a trade is pending).

G3d (Nick, 12-08: "At 12:01 AM, ~10 min earlier"): on a window Monday the bot runs from the
window's 12:01 AM run (`nightly.py --window`, before the nightly; `run --phase window`), a few
minutes after the window opens. If that run didn't publish the checklist, the nightly does and
G3b's steps after the night's commit run the bot (`--phase nightly`, the fallback). due() and the
result file keep it to once a window either way; the issue says which phase it ran in.

FX2 (2026-12-23; BUG_HUNT_C): a move that can't be made is left alone, whole, and nobody is dropped for it;
the issue lists it apart ("Not made at this window"). If an add fails after its drop all the same, the issue
opens with the team that is a player short. The bot is told whose games have started (_started: a drop of such
a player says "tomorrow"), and a player with no Yahoo id costs his own move, not the window.

It prints the checklist's own lines and nothing else of the league; never the session.

    python scripts/bot_apply.py due   --base-path .
    python scripts/bot_apply.py run   --base-path . --week 8 --oauth oauth2.json [--phase window]
    python scripts/bot_apply.py issue --base-path . --week 8 --run-url URL --repo-url URL \
        --title-out t.txt --body-out b.md
    python scripts/bot_apply.py pending-ids --base-path . --oauth oauth2.json      (TR2, read-only)
    python scripts/bot_apply.py check --out-dir DIR      (12-31: is the bot signed in? botcheck.yml, on any day)
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
from datetime import date, datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from modules import yahoo_bot as yb                     # noqa: E402  (no Playwright at import)

RUNS_DIR = Path("output") / "bot_runs"                  # state: config/STATE_MANIFEST.json dirs
CHECKLIST_GLOB = "move_checklist_week*.json"            # modules/move_ledger.checklist_path
RESULT_NAME = "result.json"
SCHEMA = 1
LABEL = "bot-run"
PHASES = ("window", "nightly")       # G3d: the window's 12:01 AM run, or after the nightly (the fallback)

MODE_WORDS = {
    "dry_run": ("Dry run", "the bot walked each line to Yahoo's submit button and stopped there. "
                           "Nothing was submitted: the checklist is still for a person."),
    "on": ("On", "the bot made the moves below in Yahoo, each confirmed through the read-only "
                 "API; anything not applied is for a person."),
}
TRADE_WORDS = {yb.APPLIED: "approved", yb.SKIPPED: "already approved in Yahoo", yb.STOPPED: "left for a person"}
STATUS_WORDS = {
    yb.DRY_RUN: "would do",
    yb.APPLIED: "applied",
    yb.SKIPPED: "already in Yahoo",
    yb.STOPPED: "STOPPED",
    yb.NOT_REACHED: "not reached",
    yb.UNUSED: "backup not needed",
}


class BotApplyError(RuntimeError):
    """Something bot_apply cannot decide (two checklists for one day, a bad file)."""


# =============================================================================
# files
# =============================================================================

def run_dir(base, week: int) -> Path:
    return Path(base) / RUNS_DIR / f"week{int(week)}"


def result_path(base, week: int) -> Path:
    return run_dir(base, week) / RESULT_NAME


def read_config(base) -> dict:
    p = Path(base) / "config" / "league_config.json"
    with open(p, encoding="utf-8") as f:
        return json.load(f)


def _write_json(path: Path, data: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    with open(tmp, "w", encoding="utf-8", newline="\n") as f:
        json.dump(data, f, indent=1, ensure_ascii=False)
        f.write("\n")
    os.replace(tmp, path)


def todays_checklist(base, today: date):
    """(week, checklist) for the checklist whose window is `today`, or (None, None).
    Two for one day raises."""
    found = []
    for p in sorted((Path(base) / "output").glob(CHECKLIST_GLOB)):
        m = re.fullmatch(r"move_checklist_week(\d+)\.json", p.name)
        if not m:
            continue
        with open(p, encoding="utf-8") as f:
            cl = json.load(f)
        if cl.get("window") == today.isoformat():
            if int(cl.get("week", -1)) != int(m.group(1)):
                raise BotApplyError(f"{p.name} says week {cl.get('week')}")
            found.append((int(m.group(1)), cl))
    if len(found) > 1:
        raise BotApplyError(f"{len(found)} checklists for {today}: "
                            + ", ".join(f"week {w}" for w, _ in found))
    return found[0] if found else (None, None)


def _aware(ts: str, tz) -> datetime:
    d = datetime.fromisoformat(ts)
    return d if d.tzinfo else d.replace(tzinfo=tz)


def _now(now=None) -> datetime:
    from modules.league_clock import league_now, league_tz
    if now is None:
        return league_now()
    d = datetime.fromisoformat(now) if isinstance(now, str) else now
    return d if d.tzinfo else d.replace(tzinfo=league_tz())


# =============================================================================
# due
# =============================================================================

def due(base, now=None, cfg: dict = None) -> dict:
    """{"due": bool, "why": str, "week": N or None, "mode": str}. Raises only on what it
    cannot decide (the config key missing, two checklists for one day)."""
    from modules.league_clock import league_tz
    cfg = read_config(base) if cfg is None else cfg
    mode = yb.auto_apply_mode(cfg)
    now = _now(now)
    out = {"due": False, "why": "", "week": None, "mode": mode}
    if mode == "off":
        out["why"] = "roster_moves.auto_apply is off: the checklist is for a person"
        return out
    week, cl = todays_checklist(base, now.date())
    if cl is None:
        out["why"] = (f"no checklist for {now.date()}: not a window day, or the nightly did not "
                      "publish one")
        return out
    out["week"] = week
    closes = _aware(cl["closes"], league_tz())
    if now >= closes:
        out["why"] = f"week {week}'s window closed at {cl['closes']}"
        return out
    if result_path(base, week).exists():
        out["why"] = f"week {week}'s window has a bot run already ({RUNS_DIR.as_posix()}/week{week})"
        return out
    if mode == "on" and not cl.get("lines"):
        out["why"] = f"week {week}'s checklist has no lines"
        return out
    out["due"] = True
    out["why"] = (f"week {week}'s window ({cl['window']}): {len(cl.get('lines') or [])} line(s), "
                  f"mode {mode}")
    return out


def _gh_output(pairs: dict) -> None:
    path = os.environ.get("GITHUB_OUTPUT")
    if not path:
        return
    with open(path, "a", encoding="utf-8") as f:
        for k, v in pairs.items():
            f.write(f"{k}={v}\n")


# =============================================================================
# run
# =============================================================================

def _team_keys(base, cfg: dict, lines: list) -> dict:
    from modules.data_loader import team_key_managers
    need = sorted({x["team"] for x in lines} | {cfg["commissioner"]})
    return yb.team_keys_from(team_key_managers(base_path=base), managers=need)


def _id_pairs(base) -> list:
    from modules.move_ledger import yahoo_id_pairs
    from modules.transaction_log import transactions
    return [(n, y) for _src, n, y in yahoo_id_pairs(base, transactions(base))]


def _league(oauth_file):
    """The read-only API's League (as check_rosters.live_rosters builds it)."""
    from modules.fetch_injury_statuses import OAuth2, YAHOO_API_AVAILABLE, get_league
    from modules.yahoo_auth import build_oauth
    if not YAHOO_API_AVAILABLE:
        raise RuntimeError("yahoo_oauth / yahoo_fantasy_api are not installed")
    p = Path(oauth_file)
    if not p.is_file():
        raise RuntimeError(f"no {p.name} (the read-only API's credentials)")
    return get_league(build_oauth(str(p), OAuth2=OAuth2))


def _started(base):
    """C11: (name -> his game's tip when it has started by now, else None; "" or why it couldn't be set up):
    move_ledger.started_games on the schedule every reader reads. A failure here is said in the issue and
    never stops the window: Yahoo's own page still refuses such a drop."""
    from modules.league_clock import league_now
    try:
        from modules import nba_reference, nba_schedule
        from modules.data_loader import load_nba_schedule
        from modules.move_ledger import started_games
        ref = nba_reference.Reference(base)
        f = started_games(load_nba_schedule(nba_schedule.schedule_path(base)), lambda n: ref.team_for(n)[0])
        f("nobody", league_now())
    except Exception as e:                           # noqa: BLE001
        return None, f"whose games have started couldn't be read ({type(e).__name__}: {e})"
    return (lambda name: f(name, league_now())), ""


def _rel(base, p) -> str:
    try:
        return Path(p).resolve().relative_to(Path(base).resolve()).as_posix()
    except ValueError:
        return Path(p).as_posix()


def run(base, week: int, *, oauth=None, now=None, cfg: dict = None, session=None,
        launcher=None, read_roster=None, pairs=None, key_managers=None, pages=None, started=None,
        confirm_reads: int = yb.CONFIRM_READS, confirm_wait_s: float = yb.CONFIRM_WAIT_S,
        phase: str = "nightly", trade_pages=None, trade_ids=None) -> dict:
    """Apply week `week`'s checklist (see the module's doc). The keyword arguments after
    `cfg` are the tests' fakes; the workflow passes none of them but `phase` (G3d: "window",
    the 12:01 AM run, or "nightly", after the night). Returns the result."""
    from modules.league_clock import league_now
    if phase not in PHASES:
        raise BotApplyError(f"phase must be one of {PHASES}, not {phase!r}")
    base = Path(base)
    cfg = read_config(base) if cfg is None else cfg
    d = due(base, now=now, cfg=cfg)
    if not d["due"] or d["week"] != int(week):
        print(f"bot: not due ({d['why'] or 'another week is due'})")
        return {}
    mode = d["mode"]
    with open(base / "output" / f"move_checklist_week{int(week)}.json", encoding="utf-8") as f:
        cl = json.load(f)
    lines = list(cl.get("lines") or [])
    # -- TR1: the trade phase's mode, read BEFORE the run starts (a missing key refuses here, never
    # half-way through a window). approve_trades is required when the checklist has a trade line;
    # with none, and the key absent (a config from before TR1), the phase is off
    extra = {}
    has_trade = any(x.get("phase") == "trade" for x in lines)
    amode = yb.approve_trades_mode(cfg) if (has_trade or "approve_trades" in (cfg.get("roster_moves") or {})) \
        else "off"
    tmode = yb.trade_phase_mode(mode, amode) if amode != "off" else "off"
    out_dir = run_dir(base, week)
    stamp = (now if isinstance(now, str) else (now or league_now()).isoformat(timespec="seconds"))
    record = {"schema": SCHEMA, "week": int(week), "window": cl["window"], "mode": mode,
              "phase": phase, "status": "started", "started_at": stamp, "finished_at": None,
              "checklist_built_at": cl.get("built_at"), "checklist_run_id": cl.get("run_id"),
              "checklist_stopped": [{"team": s["team"], "reason": s["reason"]}
                                    for s in cl.get("stopped") or [] if not s.get("waits")],
              # FX2 (C1): one move the window can't make (it depends on a move that isn't made, ...)
              "checklist_not_made": [{"team": s["team"], "entries": list(s["entries"]), "reason": s["reason"]}
                                     for s in cl.get("stopped") or [] if s.get("waits")],
              # G3c: the commissioner's queued moves the checklist itself refused at the window
              "queue_stopped": [{"label": s["label"], "text": s["text"], "reason": s["reason"]}
                                for s in (cl.get("queue") or {}).get("stopped") or []],
              "page_check": None, "session_expired": "", "aborted": "", "lines": []}
    # written FIRST: a run that dies after this is never run again (due() sees the file)
    _write_json(result_path(base, week), record)

    def finish(res=None, page_check=None, aborted=""):
        if res is not None:
            r = res.to_dict()
            for x in r["lines"]:
                x["screenshots"] = [_rel(base, p) for p in x["screenshots"]]
                src = next((y for y in lines if int(y["n"]) == x["n"]), {})
                x["text"] = src.get("text") or ""
                for k in ("queue", "backup_for"):        # G3c
                    if src.get(k) is not None:
                        x[k] = src[k]
            record.update({"session_expired": r["session_expired"], "lines": r["lines"],
                           "aborted": r["aborted"] or aborted})
            for k in ("trades", "approved", "pending", "short"):   # TR1: only when the trade phase ran; C1
                if k in r:
                    record[k] = r[k]
        else:
            record["aborted"] = aborted
        record.update(extra)                                    # TR1 (empty when the phase is off)
        record["page_check"] = page_check
        record["status"] = "done"
        record["finished_at"] = league_now().isoformat(timespec="seconds") if now is None else stamp
        _write_json(result_path(base, week), record)
        if res is not None:
            for ln in yb.format_result(res):
                print(ln)
        if record["aborted"]:
            print(f"bot: {record['aborted']}")
        return record

    # -- the ids, before anything opens: a name with no id, or two, and that move alone isn't made (C20)
    pairs = _id_pairs(base) if pairs is None else pairs
    lines = yb.resolve_player_ids(lines, pairs)
    trades = None
    if tmode != "off":
        try:
            trades, notes = trade_context(base, cfg, cl, lines, amode, pairs)
        except Exception as e:                       # the trade phase only: the lines go on as G3a's
            trades, notes = None, [f"the trade phase couldn't start ({type(e).__name__}: {e}): a trade line "
                                   "stops its team for a person"]
        extra.update(approve_trades=amode, trade_phase=tmode if trades is not None else "off",
                     trade_notes=notes, trade_records=[])
    try:
        keys = _team_keys(base, cfg, lines) if key_managers is None else \
            yb.team_keys_from(key_managers,
                              managers=sorted({x["team"] for x in lines} | {cfg["commissioner"]}))
    except (ValueError, KeyError) as e:
        return finish(aborted=f"the team keys: {e}")

    # -- the session (the secret); an expired or missing one stops every line
    try:
        st = yb.storage_state_from_env() if session is None else session
    except yb.BotSessionExpired:
        res = yb.ApplyResult(mode=mode, lines=[], session_expired=yb.FRESH_SIGNIN_TEXT)
        for x in sorted(lines, key=lambda x: x["n"]):
            res.lines.append(yb.LineResult(int(x["n"]), x["team"], x["phase"], x["player"],
                                           x.get("entry"), yb.NOT_REACHED,
                                           "the bot's session ran out: " + yb.FRESH_SIGNIN_TEXT))
        return finish(res)
    if read_roster is None:
        try:
            lg = _league(oauth)
            read_roster = yb.make_read_roster(lg, keys)
            if trades is not None and trade_ids is None:          # TR2: the pending trades' ids
                trade_ids = yb.make_pending_trade_ids(lg, keys)
        except Exception as e:                       # never the credentials' contents
            return finish(aborted=f"the read-only API could not be reached ({type(e).__name__})")
    if trades is not None:
        trades.trade_ids = trade_ids
    il_tags = None                                   # TR2: the rule-3 check after a blocked team's first lines
    if any(x.get("unblock") for x in lines):
        from modules.move_ledger import il_eligible_tags
        il_tags = il_eligible_tags(cfg)
    if started is None:                              # C11
        started, why = _started(base)
        if why:
            print(f"bot: {why}")
            extra["started_check"] = why
    bot = yb.YahooBot(mode=mode, team_keys=keys, out_dir=out_dir, pages=pages, launcher=launcher,
                      window_date=cl["window"], trade_mode=amode if trades is not None else "off",
                      trade_pages=trade_pages, trade_team=cfg["commissioner"])
    page_check = None
    try:
        bot.open_session(st)
        if mode == "dry_run":
            try:
                shots = bot.page_check(cfg["commissioner"])
                page_check = {"team": cfg["commissioner"], "ok": True, "reason": "",
                              "screenshots": [_rel(base, p) for p in shots]}
            except yb.BotSessionExpired:
                page_check = {"team": cfg["commissioner"], "ok": False,
                              "reason": yb.FRESH_SIGNIN_TEXT, "screenshots": []}
                res = yb.ApplyResult(mode=mode, lines=[], session_expired=yb.FRESH_SIGNIN_TEXT)
                for x in sorted(lines, key=lambda x: x["n"]):
                    res.lines.append(yb.LineResult(int(x["n"]), x["team"], x["phase"], x["player"],
                                                   x.get("entry"), yb.NOT_REACHED,
                                                   "the bot's session ran out: " + yb.FRESH_SIGNIN_TEXT))
                return finish(res, page_check)
            except yb.BotError as e:
                page_check = {"team": cfg["commissioner"], "ok": False,
                              "reason": f"{type(e).__name__}: {e}", "screenshots": []}
        res = yb.apply_lines(lines, mode, read_roster, bot, confirm_reads=confirm_reads,
                             confirm_wait_s=confirm_wait_s, trades=trades, il_eligible_tags=il_tags,
                             started=started)
    finally:
        bot.close()
    if trades is not None and res.approved:          # TR1: a confirmed approval, "on" only
        extra["trade_records"] = record_trades(base, trades, res.approved, now=now, week=week)
    return finish(res, page_check)


def trade_context(base, cfg: dict, cl: dict, lines: list, amode: str, pairs) -> tuple:
    """TR1: (yahoo_bot.TradeContext, notes) for this window: the ledger's trade entries behind
    the checklist's trade lines, their players' Yahoo ids (never raising), the next draft, the
    deadline. notes: this window's pick-only trades (no checklist line: a person approves them)."""
    from modules import move_ledger as ml
    from modules.data_loader import CURRENT_SEASON
    rows = ml.read_rows(base)
    ents = {e["id"]: e for e in ml.entries(rows) if e["kind"] == "trade" and not e.get("voided")}
    eids = {x.get("entry") for x in lines if x.get("phase") == "trade"}
    mine = {i: ents[i] for i in eids if i in ents}
    names = [n for e in mine.values() for s in e["parsed"]["sides"]
             for n in list(s["gets"]) + list(s.get("drops") or [])]          # TR2: a riding drop's id too
    ids, problems = yb.resolve_trade_ids(names, pairs)
    states = ml.read_states(base)
    notes = [f"entry {e['id']} ({e['text']}): picks only, so the checklist has no line for it and the bot "
             "doesn't approve it: a person approves it in Yahoo"
             for e in ents.values() if e["window"] == cl["window"] and e["id"] not in eids
             and not any(s["gets"] for s in e["parsed"]["sides"]) and ml.state_of(e, states) == "pending"]
    ctx = yb.TradeContext(mode=amode, entries=mine, ids=ids, id_problems=problems,
                          next_draft=int(str(CURRENT_SEASON)[:4]) + 1, deadline=ml.trade_deadline(cfg),
                          window_day=date.fromisoformat(cl["window"]))
    return ctx, notes


def check(base, *, session=None, launcher=None, now=None, out_dir, key_managers=None, out=print) -> int:
    """12-31 (Nick: a way to test the sign-in before a window): open the commissioner's three pages as the bot and say
    whether Yahoo let it in. ALWAYS dry_run, whatever roster_moves.auto_apply says: nothing is touched, every write is
    blocked, no checklist is read and no result file is written, so the window's own run is never affected. 0: signed in and
    the pages are the ones the bot knows. 1: not signed in, or a page isn't what it expects (the words say which).
    TF1 B: then one "TRADES:" line for each thing it can see about pending trades (check_trades); they never change the
    answer above."""
    from modules.data_loader import team_key_managers
    who = read_config(base)["commissioner"]
    keys = yb.team_keys_from(team_key_managers(base_path=base) if key_managers is None else key_managers, managers=[who])
    trades = []
    bot = None
    try:
        st = yb.storage_state_from_env() if session is None else session
        bot = yb.YahooBot(mode="dry_run", team_keys=keys, out_dir=out_dir, launcher=launcher,
                          window_date=_now(now).date().isoformat(), trade_mode="dry_run", trade_team=who)
        bot.open_session(st)
        shots = bot.page_check(who)
        try:
            trades = check_trades(base, bot, keys, now=now)
        except Exception as e:                       # noqa: BLE001 -- the sign-in's answer stands
            trades = [f"not checked ({type(e).__name__}: {e})"]
    except yb.BotSessionExpired:
        out(f"NOT SIGNED IN. {yb.FRESH_SIGNIN_TEXT}, then paste it into the {yb.SECRET_NAME} secret.")
        return 1
    except yb.PageMismatch as e:
        out(f"SIGNED IN, but a page isn't what the bot expects: {e}")
        return 1
    except Exception as e:                           # the browser or the network: says nothing about the sign-in
        out(f"NOT CHECKED: {type(e).__name__}: {e}")
        return 1
    finally:
        if bot is not None:
            bot.close()
    out(f"SIGNED IN. The bot opened its {len(shots)} pages in Yahoo with today's date. Nothing was changed.")
    for x in trades:
        out(f"TRADES: {x}")
    return 0


def check_trades(base, bot, keys: dict, *, now=None, pairs=None) -> list:
    """TF1 B, read-only: what the bot will find at the window, in words. The accepted trades Yahoo shows it on My
    Team (find_trades), and for each pending trade entry in the move ledger for today's window or later, whether one
    matches it exactly. An offer Yahoo doesn't let the commissioner allow is counted, never described."""
    from modules import move_ledger as ml
    found = bot.find_trades()
    ready = [p for p in found if p.allowable]
    names = {k: m for m, k in keys.items()}
    out = [f"{len(ready)} on My Team the bot could approve"
           + (": " + ", ".join(f"trade {p.trade_id} ({' and '.join(names[k] for k in p.teams)})" for p in ready)
              if ready else "")]
    rest = len(found) - len(ready) + len(bot.unread_trades)
    if rest:
        out.append(f"{rest} more there that it can't (not accepted yet, a player in it has started today, or a page "
                   "it couldn't read)")
    if not (Path(base) / "config" / "MOVE_LEDGER.json").is_file():
        return out
    states, today = ml.read_states(base), _now(now).date().isoformat()
    cfg = read_config(base)
    pairs = _id_pairs(base) if pairs is None else pairs
    for e in ml.entries(ml.read_rows(base)):
        if e["kind"] != "trade" or e["window"] < today or ml.state_of(e, states) != "pending":
            continue
        ctx, _notes = trade_context(base, cfg, {"window": e["window"]}, [{"phase": "trade", "entry": e["id"]}],
                                    "dry_run", pairs)
        exp, why = yb.expected_trade(e, bot.allow.team_keys, ctx)
        match = None
        if exp is not None:
            match, why = yb.match_pending(exp, yb.shown_found(exp, found))
        out.append(f"entry {e['id']} " + (f"matches trade {match.trade_id}"
                                         + ("" if match.allowable else ", but Yahoo shows no Allow on it yet")
                                         if match is not None else f"has no match: {why}"))
    return out


def pending_ids(base, oauth, *, lg=None, out=print) -> int:
    """TR2, read-only: what the read-only API lists as pending trades (yahoo_bot.make_pending_trade_ids)
    and the View Trade page the bot would open for each. For Nick, while a trade is pending, before
    the window: it shows the trade id the bot will use. Nothing is opened in a browser and nothing
    is written."""
    from modules.data_loader import team_key_managers
    cfg = read_config(base)
    keys = yb.team_keys_from(team_key_managers(base_path=base))
    lg = _league(oauth) if lg is None else lg
    ids = yb.make_pending_trade_ids(lg, keys)()
    if not ids:
        out("No pending trades of yours in Yahoo (the read-only API never shows one between two other teams).")
        return 0
    f = yb.team_fields(keys[cfg["commissioner"]])
    for tid in ids:
        out(f"pending trade {tid}: " + yb._fill(yb.TRADE_PAGES["pending_page"], {**f, "trade_id": tid}))
    return 0


def record_trades(base, trades, approved: list, *, now=None, week: int = None) -> list:
    """TR1: each approved and confirmed trade into config/TRADES.json (trade_record.record,
    once). Never raises: a failure is reported in the issue, with the command to record it."""
    from modules import trade_record
    at = _now(now)
    out = []
    for eid in approved:
        try:
            r = trade_record.record(base, trades.entries[eid], approved_at=at,
                                    by=f"the bot (week {week} window)")
            out.append({"entry": eid, "status": r["status"], "why": r["why"]})
        except Exception as e:
            out.append({"entry": eid, "status": "failed", "why": f"{type(e).__name__}: {e}"})
    return out


# =============================================================================
# the issue
# =============================================================================

def issue_title(record: dict) -> str:
    wd = date.fromisoformat(record["window"])
    return f"Yahoo bot: week {record['week']} window ({wd:%a %m-%d})"


def _shot_links(paths, repo_url: str) -> str:
    if not paths:
        return ""
    return " " + " ".join(f"[screenshot {i}]({repo_url}/blob/main/{p})" for i, p in enumerate(paths, 1))


def issue_body(record: dict, *, run_url: str, repo_url: str, committed: str = "success") -> str:
    mode = record["mode"]
    head, say = MODE_WORDS[mode]
    out = []
    for x in record.get("short") or []:            # C1: first, before anything else
        out += [f"**{yb.short_text(x)}. Fix it in Yahoo before the window closes.**", ""]
    out += [f"**{head}** (`roster_moves.auto_apply` = `{mode}`): {say}", ""]
    st = record.get("started_at")
    when = ""
    if st:
        try:
            t = datetime.fromisoformat(st)
            when = f" at {t.strftime('%I').lstrip('0')}:{t.strftime('%M')} {t.strftime('%p')} Pacific"
        except ValueError:
            when = ""
    if record.get("phase") == "window":            # G3d
        out += [f"Ran from the window's 12:01 AM run{when}, before the nightly.", ""]
    elif record.get("phase") == "nightly":
        out += [f"Ran after the nightly{when}: the window's 12:01 AM run didn't publish the checklist "
                "(its log in the run says why), so the nightly did.", ""]
    if record.get("status") != "done":
        out += ["**The bot's run stopped before it finished** (see the run log). It will not run "
                "again for this window. **A person checks every line below in Yahoo.**", ""]
    if record.get("session_expired"):
        out += [f"**{record['session_expired']}**", "",
                "Then paste the new session into the `YAHOO_BOT_SESSION` secret (the script prints "
                "the steps). If Yahoo asked the runner itself to verify (a new address), that is a "
                "decision for Nick, not a retry.", ""]
    if record.get("aborted"):
        out += [f"**Stopped:** {record['aborted']}", ""]
    pc = record.get("page_check")
    if pc:
        if pc["ok"]:
            out += [f"Page check: {pc['team']}'s Edit Roster, Add Player and Drop Player pages "
                    f"opened as the bot, with today's date.{_shot_links(pc['screenshots'], repo_url)}", ""]
        else:
            out += [f"**Page check failed** ({pc['team']}'s pages): {pc['reason']}", ""]
    lines = record.get("lines") or []
    if lines:
        out.append("**The checklist, line by line:**")
        for x in lines:
            word = STATUS_WORDS.get(x["status"], x["status"])
            text = x.get("text") or f"{x['team']}: {x['phase']} {x['player']}"
            reason = ""
            if x["status"] in (yb.STOPPED, yb.NOT_REACHED, yb.UNUSED) or \
                    (x["status"] == yb.DRY_RUN and x["reason"] != "walked to the submit; nothing submitted"):
                reason = f" -- {x['reason']}"
            out.append(f"{x['n']}. **{word}:** {text}{reason}{_shot_links(x['screenshots'], repo_url)}")
        out.append("")
    elif record.get("status") == "done" and not record.get("aborted"):
        out += ["The checklist has no lines for the bot.", ""]
    if record.get("approve_trades"):               # TR1
        out.append(f"**Trades** (`roster_moves.approve_trades` = `{record['approve_trades']}`; the bot approves only "
                   "a pending trade that exactly matches a trade entry, and never denies one):")
        if record.get("trade_phase") == "off":
            out.append("- the trade phase didn't run this window (see below): trade lines are for a person")
        for t in record.get("trades") or []:
            out.append(f"- entry {t['entry']}: **{TRADE_WORDS.get(t['status'], t['status'])}** -- {t['reason']}")
        for r_ in record.get("trade_records") or []:
            if r_["status"] == "failed":
                out.append(f"- entry {r_['entry']}: **approved in Yahoo but not recorded** in config/TRADES.json "
                           f"({r_['why']}). After checking Yahoo: `python scripts\\ledger.py record-trade {r_['entry']}`")
            else:
                out.append(f"- entry {r_['entry']}: config/TRADES.json: {r_['why']}")
        for p in record.get("pending") or []:
            out.append(f"- {p}: left alone (post its entry, or deny it yourself)")
        for nt in record.get("trade_notes") or []:
            out.append(f"- {nt}")
        out.append("")
    # G3c: a queued add lost to the race whose backup was made is settled, not a person's
    covered = {int(x["backup_for"]) for x in lines if x.get("backup_for") is not None
               and x["status"] in (yb.APPLIED, yb.SKIPPED)}
    left = [x for x in lines if x["status"] in (yb.STOPPED, yb.NOT_REACHED, yb.DRY_RUN)
            and int(x["n"]) not in covered]
    stopped_teams = record.get("checklist_stopped") or []
    qstop = record.get("queue_stopped") or []
    if record.get("started_check"):                # C11
        out += [f"Before each drop: {record['started_check']}; Yahoo's own page was left to refuse one.", ""]
    if mode == "on" and (left or stopped_teams or record.get("status") != "done"):
        out.append("**Still for a person, in the checklist's order:**")
        out += [f"- {x['n']}. {x.get('text') or x['player']}" for x in left]
        out += [f"- {s['team']} (stopped in the checklist itself): {s['reason']}" for s in stopped_teams]
        out.append("")
    elif stopped_teams:
        out.append("Stopped in the checklist itself (the bot never had these):")
        out += [f"- {s['team']}: {s['reason']}" for s in stopped_teams]
        out.append("")
    not_made = record.get("checklist_not_made") or []
    if not_made:                                   # C1, C10: that move alone; nobody was dropped for it
        out.append("Not made at this window (the bot never had these, and nobody was dropped for them):")
        out += [f"- {s['team']}, entry {', '.join(map(str, s['entries']))}: {s['reason']}" for s in not_made]
        out.append("")
    if qstop:
        out.append("Queued moves the checklist refused at the window (the bot never had these; nothing to do "
                   "unless you still want them):")
        out += [f"- {s['label']} `{s['text']}`: {s['reason']}" for s in qstop]
        out.append("")
    if committed != "success":
        out += ["The run's result and screenshots were **not** committed to the private repo "
                f"(commit step: {committed}); the screenshot links may not open.", ""]
    res = yb.ApplyResult(mode=mode, lines=[yb.LineResult(x["n"], x["team"], x["phase"], x["player"],
                                                         x.get("entry"), x["status"], x["reason"])
                                           for x in lines],
                         session_expired=record.get("session_expired") or "",
                         aborted=record.get("aborted") or "")
    out += ["<details><summary>The bot's log</summary>", "", "```"] + yb.format_result(res) + \
           ["```", "", "</details>", "", f"Run: {run_url}"]
    return "\n".join(out) + "\n"


def write_issue(base, week: int, *, run_url: str, repo_url: str, title_out, body_out,
                committed: str = "success") -> None:
    p = result_path(base, week)
    if not p.is_file():
        record = {"week": int(week), "mode": read_config(base)["roster_moves"]["auto_apply"],
                  "status": "missing", "lines": [], "aborted": "the bot left no result file"}
        with open(Path(base) / "output" / f"move_checklist_week{int(week)}.json", encoding="utf-8") as f:
            record["window"] = json.load(f)["window"]
    else:
        with open(p, encoding="utf-8") as f:
            record = json.load(f)
    Path(title_out).write_text(issue_title(record) + "\n", encoding="utf-8")
    Path(body_out).write_text(issue_body(record, run_url=run_url, repo_url=repo_url,
                                         committed=committed), encoding="utf-8")


# =============================================================================
# the command line
# =============================================================================

def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="The Yahoo bot's run at a Monday window (G3b).")
    sub = ap.add_subparsers(dest="cmd", required=True)
    a = sub.add_parser("due", help="is the bot due now? (writes due=, week=, mode= under the workflow)")
    a.add_argument("--base-path", default=".")
    a.add_argument("--now", help="an ISO time on the league clock (tests and by hand)")
    a = sub.add_parser("run", help="apply the window's checklist")
    a.add_argument("--base-path", default=".")
    a.add_argument("--week", type=int, required=True)
    a.add_argument("--oauth", required=True, help="the read-only API's oauth2.json")
    a.add_argument("--phase", choices=PHASES, default="nightly",
                   help="G3d: window (the 12:01 AM run, before the nightly) or nightly (after it)")
    a = sub.add_parser("pending-ids", help="TR2, read-only: the pending trades the read-only API lists, and "
                                           "the View Trade page the bot would open for each")
    a.add_argument("--base-path", default=".")
    a.add_argument("--oauth", required=True, help="the read-only API's oauth2.json")
    a = sub.add_parser("check", help="read-only, any day: is the bot signed in, from here?")
    a.add_argument("--base-path", default=".")
    a.add_argument("--out-dir", required=True, help="a scratch folder for the screenshots (never the state)")
    a = sub.add_parser("issue", help="write the window's issue title and body")
    a.add_argument("--base-path", default=".")
    a.add_argument("--week", type=int, required=True)
    a.add_argument("--run-url", required=True)
    a.add_argument("--repo-url", required=True)
    a.add_argument("--committed", default="success")
    a.add_argument("--title-out", required=True)
    a.add_argument("--body-out", required=True)
    args = ap.parse_args(argv)
    if args.cmd == "due":
        d = due(args.base_path, now=args.now)
        print(f"bot: {'due' if d['due'] else 'not due'}: {d['why']}")
        _gh_output({"due": str(d["due"]).lower(), "week": d["week"] or "", "mode": d["mode"]})
        return 0
    if args.cmd == "run":
        run(args.base_path, args.week, oauth=args.oauth, phase=args.phase)
        return 0
    if args.cmd == "check":
        return check(args.base_path, out_dir=args.out_dir)
    if args.cmd == "pending-ids":
        return pending_ids(args.base_path, args.oauth)
    write_issue(args.base_path, args.week, run_url=args.run_url, repo_url=args.repo_url,
                title_out=args.title_out, body_out=args.body_out, committed=args.committed)
    return 0


if __name__ == "__main__":
    sys.exit(main())
