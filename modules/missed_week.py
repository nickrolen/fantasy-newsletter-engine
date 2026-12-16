"""
missed_week.py -- AN3: the as-of folder a missed week's issue is built in
(claude/HANDOFF_AN3_MISSED_WEEK_2026-12-16.md s.3.3).

Issue N is normally built on the Monday night week N+1's window closes. Asked
for days later (newsletter.yml's missed_week), Steps 2-7 read files that have
moved on: the logs hold week N+1's games, the injury entries and tags are
today's, Yahoo has new projections. An issue built on those prints week N+1's
numbers as week N's ("season" totals, the record book, hot streaks, title odds).

So a missed week is built in a COPY of the engine folder (build), outside the
live one, with every input that moves set back to what week N+1's CLOSING LINE
read (modules/closing_line: the one definition of "as at the close"; nothing is
redefined here):
    data/LINEUPS.xlsx, PLAYERLOG.xlsx   the rows before week N+1's Monday
    data/PLAYERLIST.xlsx                the projections as at Monday's first tip
                                        (closing_line.playerlist_at_tip)
    data/IL_SLOTS.json                  the IL slots as at the close (il_at_close)
    output/stakes.json                  the stakes as at the tip (stakes_at_tip)
    config/INJURY_OVERRIDES.json        the entries as at the tip (override_history.
                                        as_of; the rest/plays lists by their own rows)
    config/ROSTERS.json                 the rosters as at the close (rosters_at_close)
    config/MOVE_LEDGER.json + states    the claims posted by the close
    config/TRADE_BLOCK.json + history   the trade block as at the close
    data/transaction_log.jsonl          Yahoo's transactions by the close
    data/waivers_weekM.txt              weeks after N+1 left out
    output/title_odds_history.jsonl     the runs by the close
    output/awards_history.jsonl         the weeks through N
Every step then runs there unchanged: none of them knows about a missed week,
except Step 6, which takes the tags from the closing line's own tag record and
the close as its clock (generate_stats_report.py --as-of-close; tags_at_close).

collect() brings the steps' outputs back to the live folder. It copies only
state files (config/STATE_MANIFEST.json) the steps wrote. Three things never
come back: the inputs set back above (a step that wrote one RAISES), output/
title_odds_latest.json and output/stakes.json (the hub's live title odds and
stakes: the missed week's are old), and the folder itself. The title-odds
history gains only the new rows, stamped with the close and put in time order.
Until collect() runs, the live folder is untouched: a failed run leaves nothing.

RAISE, NEVER GUESS: no pre-tip tags, projections, stakes or IL copy, rosters
that can't be placed, or RECORDS.json past week N refuse (MissedWeekRefused).
"""

from __future__ import annotations

import copy
import hashlib
import json
import os
import shutil
import subprocess
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from pathlib import Path

MARKER = "MISSED_WEEK.json"
LOGS = ("data/LINEUPS.xlsx", "data/PLAYERLOG.xlsx")
HISTORY = "output/title_odds_history.jsonl"
# the hub's live numbers: a missed week's are old, so they never come back
NOT_BACK = ("output/title_odds_latest.json", "output/stakes.json")
# what no step reads, or must not be copied about: left out of the folder
LEFT_OUT_DIRS = ("archive/", "tests/", "deploy/", "output/bot_runs/", "output/team_pictures/")
LEFT_OUT = ("output/hub_salt.json", "output/advice_history.jsonl", "output/nightly_runs.jsonl",
            "output/hub_state.json")
ARCHIVE_DIR = "output/hub_archive"                    # read in place (a link), and never brought back
# a dry run's folder has none of these (the cloud's needs them: the claim check saves the lore, with a backup)
PRIVATE = ("config/LEAGUE_LORE.json", "config/LORE_USAGE.json", "oauth2.json", "data/lore_backups/")


class MissedWeekRefused(RuntimeError):
    """The week's inputs can't be set back to the close, or its outputs can't
    come back; nothing in the live folder was changed."""


# =============================================================================
# when: the week, its Monday, the tip, the close
# =============================================================================

def clock(base, week: int) -> dict:
    """{"week": N, "next": N+1, "end": week N's last day, "monday", "first_tip",
    "close"}: week N+1's window day and its moments, the closing line's own."""
    from . import price_lock
    from .data_loader import DEFAULT_PATHS, _schedule_path, load_nba_schedule, load_schedule
    base = Path(base)
    weeks = {int(w["week"]): w for w in load_schedule(base / DEFAULT_PATHS["schedule"]).get("weeks", [])}
    n = int(week)
    if n not in weeks or n + 1 not in weeks:
        raise MissedWeekRefused(f"week {n if n not in weeks else n + 1} is not in config/SCHEDULE.json")
    monday = date.fromisoformat(str(weeks[n + 1]["start_date"])[:10])
    nba = load_nba_schedule(_schedule_path(base))
    tip = price_lock.first_tip(monday, nba)
    if tip is None:
        raise MissedWeekRefused(f"week {n + 1} opens {monday}, a day with no NBA games: no window to close")
    return {"week": n, "next": n + 1, "end": date.fromisoformat(str(weeks[n]["end_date"])[:10]),
            "start": date.fromisoformat(str(weeks[n]["start_date"])[:10]),
            "monday": monday, "first_tip": tip, "close": price_lock.window_close(monday, nba)}


def read_marker(base) -> dict:
    """The as-of folder's marker. Step 6's --as-of-close refuses without it:
    the flag means nothing on live inputs."""
    p = Path(base) / MARKER
    if not p.is_file():
        raise MissedWeekRefused(f"{MARKER} is missing: --as-of-close runs only in a missed week's as-of "
                                "folder (modules/missed_week.build)")
    m = json.loads(p.read_text(encoding="utf-8"))
    return dict(m, first_tip=datetime.fromisoformat(m["first_tip"]), close=datetime.fromisoformat(m["close"]),
                monday=date.fromisoformat(m["monday"]))


# =============================================================================
# the inputs, as the closing line read them
# =============================================================================

def overrides_at_tip(base, moment: datetime) -> dict:
    """config/INJURY_OVERRIDES.json as it stood at `moment` (the raw file, not
    resolved). The injury entries: override_history.as_of, the closing line's
    reading. The "plays", "rest" and "rest_no_entry" lists, which as_of passes
    over: an item set after `moment` goes back to its history row's `before`
    (dropped when there was none); one set later with no row RAISES."""
    from . import override_history as oh
    base = Path(base)
    raw = json.loads((base / "config" / "INJURY_OVERRIDES.json").read_text(encoding="utf-8"))
    rows = oh.read(base)
    out, later = oh.as_of(raw, rows, moment)
    out = copy.deepcopy(out)
    for key, actions in (("plays", oh.PLAYS_ACTIONS), ("rest", ("rest", "rest-remove")),
                         ("rest_no_entry", ("rest-no-entry",))):
        if key not in out:
            continue
        by = {str(e.get("player_name")): e for e in out[key] or []}
        for r in reversed([r for r in later if r["action"] in actions]):
            if r["before"] is None:
                by.pop(str(r["player"]), None)
            else:
                by[str(r["player"])] = copy.deepcopy(r["before"])
        left = [n for n, e in by.items() if e.get("set_at") and datetime.fromisoformat(e["set_at"]) > moment]
        if left:
            raise MissedWeekRefused(f"config/INJURY_OVERRIDES.json's {key} list: {', '.join(sorted(left))} set "
                                    f"after {moment.isoformat(timespec='minutes')} with no history row to undo")
        out[key] = list(by.values())
    return out


def overrides_text(base, week: int) -> str:
    """The file's text at week N+1's first tip (an upload of a missed week)."""
    from .override_history import OverrideHistoryError
    try:
        blob = overrides_at_tip(base, clock(base, week)["first_tip"])
    except OverrideHistoryError as e:
        raise MissedWeekRefused(f"the injury entries at the tip: {e}") from None
    return json.dumps(blob, indent=2, ensure_ascii=False) + "\n"


def rosters_at_close(base, ck: dict) -> tuple:
    """({manager: [players]}, where from). With no Yahoo transaction since the
    close, config/ROSTERS.json. After a later window, the last day of week N+1
    the logs hold after its Monday: rosters move only in a Monday window
    (rule 4), and LINEUPS has a row for every rostered player every day."""
    from . import transaction_log as tlog
    from .data_loader import load_lineups
    base = Path(base)
    blob = json.loads((base / "config" / "ROSTERS.json").read_text(encoding="utf-8"))
    late = tlog.after(base, ck["close"])
    if not late:
        synced = datetime.fromisoformat(str(blob.get("_last_sync")))
        if synced < ck["close"]:
            raise MissedWeekRefused(f"config/ROSTERS.json was synced {blob.get('_last_sync')}, before week "
                                    f"{ck['next']}'s close: run a nightly first")
        return blob["rosters"], "config/ROSTERS.json (no transaction since the close)"
    lu = load_lineups(base / "data" / "LINEUPS.xlsx")
    days = sorted(d for d in set(lu[lu["week"] == ck["next"]]["date"]) if d > ck["monday"].isoformat())
    if not days:
        raise MissedWeekRefused(f"{len(late)} Yahoo transaction(s) since week {ck['next']}'s close and no day of "
                                f"week {ck['next']} after its Monday in LINEUPS: the rosters as at the close "
                                "can't be placed")
    inside = [t for t in late if t["league_day"] <= days[-1]]
    if inside:
        raise MissedWeekRefused("transaction(s) after the window closed, inside the week: "
                                + ", ".join(f"{t['key']} {t['time']}" for t in inside)
                                + ". Moves after the window break rule 4: ask Nick")
    day = lu[lu["date"] == days[-1]]
    got = {m: sorted(day[day["manager"] == m]["player_name"]) for m in blob["rosters"]}
    if not all(got.values()):
        raise MissedWeekRefused(f"LINEUPS {days[-1]} has no rows for "
                                + ", ".join(m for m, v in got.items() if not v))
    return got, f"LINEUPS {days[-1]} ({len(late)} transaction(s) since the close)"


def tags_at_close(base):
    """Step 6's tags in the as-of folder: the closing line's (the Monday pre-tip
    record, tag_records.for_close, re-sorted to the rosters as at the close,
    closing_line.align_to_close). Raises when there is none."""
    from . import tag_records
    from .closing_line import align_to_close
    m = read_marker(base)
    row = tag_records.for_close(base, m["monday"], m["first_tip"])
    ros = json.loads((Path(base) / "config" / "ROSTERS.json").read_text(encoding="utf-8"))["rosters"]
    tags, _left, _joined = align_to_close(tag_records.as_tags(row), [n for v in ros.values() for n in v])
    return tags


def _cut_rows(path: Path, before: str) -> int:
    """Delete the workbook's rows dated `before` or later, in place (openpyxl:
    every kept cell stays as it was). Returns how many went."""
    from openpyxl import load_workbook
    wb = load_workbook(path)
    ws = wb.active
    head = [str(c.value).strip() if c.value is not None else "" for c in ws[1]]
    if "date" not in head:
        raise MissedWeekRefused(f"{path.name} has no date column")
    col = head.index("date")
    gone = []
    for i, row in enumerate(ws.iter_rows(min_row=2, values_only=True), start=2):
        v = row[col]
        if v is None:
            if any(x is not None for x in row):
                raise MissedWeekRefused(f"{path.name} row {i} has no date")
            continue
        d = v.date().isoformat() if isinstance(v, datetime) else str(v)[:10]
        date.fromisoformat(d)
        if d >= before:
            gone.append(i)
    # runs of neighbouring rows, last first, so an index never moves under us
    while gone:
        end = start = gone.pop()
        while gone and gone[-1] == start - 1:
            start = gone.pop()
        ws.delete_rows(start, end - start + 1)
    wb.save(path)
    return end_count(path, before)


def end_count(path: Path, before: str) -> int:
    """Check the cut: no row dated `before` or later is left. Returns the rows kept."""
    import pandas as pd
    d = pd.to_datetime(pd.read_excel(path)["date"]).dt.strftime("%Y-%m-%d")
    if (d >= before).any():
        raise MissedWeekRefused(f"{path.name} still holds rows from {before} on after the cut")
    return int(len(d))


def _jsonl_cut(path: Path, keep) -> int:
    if not path.is_file():
        return 0
    lines = path.read_text(encoding="utf-8").splitlines()
    out = [ln for ln in lines if not ln.strip() or keep(json.loads(ln))]
    path.write_bytes(("\n".join(out) + ("\n" if out else "")).encode("utf-8"))
    return len(lines) - len(out)


def _write_json(path: Path, blob) -> None:
    path.write_bytes((json.dumps(blob, indent=2, ensure_ascii=False) + "\n").encode("utf-8"))


# =============================================================================
# the folder
# =============================================================================

@dataclass
class Folder:
    path: Path
    live: Path
    clock: dict
    seed: int                                   # week N+1's seed: the closing line's own
    set_back: dict = field(default_factory=dict)     # {rel: what it was set back to}
    given: dict = field(default_factory=dict)        # {state rel: sha256 as the steps found it}
    copied: dict = field(default_factory=dict)       # {state rel: sha256 in the live folder then}

    def env(self) -> dict:
        """The steps' environment: git answers for the live checkout (the
        folder has no .git), against this folder's files, and writes nothing."""
        return dict(os.environ, GIT_DIR=str((self.live / ".git").resolve()),
                    GIT_WORK_TREE=str(self.path.resolve()), GIT_OPTIONAL_LOCKS="0")


def _sha(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()


def engine_files(base) -> list:
    """The checkout's files: tracked, plus new ones git doesn't ignore."""
    out = subprocess.run(["git", "ls-files", "-z", "-c", "-o", "--exclude-standard"], cwd=str(base),
                         capture_output=True, timeout=120)
    if out.returncode != 0:
        raise MissedWeekRefused("git can't list the engine's files: "
                                + out.stderr.decode("utf-8", "replace").strip()[:200])
    return [f for f in out.stdout.decode("utf-8").split("\0") if f]


def _left_out(rel: str, private: bool) -> bool:
    return (rel in LEFT_OUT or rel.startswith(LEFT_OUT_DIRS) or rel.startswith(ARCHIVE_DIR + "/")
            or (not private and rel.startswith(PRIVATE)))


def check_order(base, week: int) -> None:
    """RECORDS.json holds weeks 1..N-1 (or N: a rerun). Past N, week N's
    update would be skipped or overwrite a later one: refuse."""
    recs = json.loads((Path(base) / "config" / "RECORDS.json").read_text(encoding="utf-8"))
    at = int(recs.get("last_updated_week") or 0)
    if at not in (int(week) - 1, int(week)):
        raise MissedWeekRefused(f"config/RECORDS.json is at week {at}, so week {week} can't be added in order "
                                f"(it needs week {int(week) - 1})")


def build(base, dest, week: int, *, now: datetime, private: bool = True, echo=print) -> Folder:
    """Make the as-of folder for missed week `week` at `dest` (which must not
    exist). private=False (a dry run): no lore file and no Yahoo credentials in
    it. Raises MissedWeekRefused, with the live folder untouched."""
    try:
        return _build(base, dest, week, now, private, echo)
    except MissedWeekRefused:
        raise
    except (ValueError, RuntimeError, OSError) as e:    # a source's own refusal (a history that disagrees, ...)
        raise MissedWeekRefused(f"week {int(week)}'s inputs as at the close: {type(e).__name__}: {e}") from e


def _build(base, dest, week: int, now: datetime, private: bool, echo) -> Folder:
    from . import closing_line as cl, state_manifest, transaction_log as tlog
    from .tag_records import for_close
    base, dest = Path(base).resolve(), Path(dest)
    ck = clock(base, week)
    if now < ck["close"]:
        raise MissedWeekRefused(f"week {ck['next']}'s window closes {ck['close'].isoformat(timespec='minutes')}: "
                                f"week {week} isn't missed yet")
    check_order(base, week)
    if dest.exists():
        raise MissedWeekRefused(f"{dest} exists already: the as-of folder is made new each time")
    nxt, close, tip, cut = ck["next"], ck["close"], ck["first_tip"], ck["monday"].isoformat()
    # every input's refusal comes before anything is copied
    pl, il = cl.playerlist_at_tip(base, nxt, tip), cl.il_at_close(base, nxt, close)
    stakes = cl.stakes_at_tip(base, nxt, tip)
    for_close(base, ck["monday"], tip)
    rosters, ros_from = rosters_at_close(base, ck)
    overrides = overrides_at_tip(base, tip)
    sp = base / "output" / f"live_lines_week{nxt}.state.json"
    if not sp.is_file():
        raise MissedWeekRefused(f"output/live_lines_week{nxt}.state.json is missing: the week's seed is in it")
    seed = int(json.loads(sp.read_text(encoding="utf-8"))["seed"])

    man = state_manifest.load(base)
    state = [r for r in man.present(base) if not _left_out(r, private)]
    files = [f for f in engine_files(base) if not _left_out(f, private) and (base / f).is_file()]
    if private and (base / "oauth2.json").is_file():
        files.append("oauth2.json")                     # Step 6's season performers (Yahoo's daily lines)
    both = sorted(set(files) | set(state))
    for d in sorted({(dest / r).parent for r in both}):
        d.mkdir(parents=True, exist_ok=True)

    def one(rel):                                       # read once: copied and hashed
        body = (base / rel).read_bytes()
        (dest / rel).write_bytes(body)
        return rel, hashlib.sha256(body).hexdigest()
    with ThreadPoolExecutor(16) as ex:                  # 1,100 small files; dict() raises the first failure
        sha = dict(ex.map(one, both))
    if (base / ARCHIVE_DIR).is_dir():
        (dest / "output").mkdir(parents=True, exist_ok=True)
        try:
            os.symlink(base / ARCHIVE_DIR, dest / ARCHIVE_DIR, target_is_directory=True)
        except OSError:                                 # Windows, where making a link needs a right
            shutil.copytree(base / ARCHIVE_DIR, dest / ARCHIVE_DIR)
    f = Folder(dest, base, ck, seed, copied={r: sha[r] for r in state})

    sb = f.set_back
    for rel in LOGS:
        kept = _cut_rows(dest / rel, cut)
        sb[rel] = f"the rows before {cut} ({kept})"
    shutil.copyfile(pl["path"], dest / "data" / "PLAYERLIST.xlsx")
    sb["data/PLAYERLIST.xlsx"] = f"{pl['rel']} (fetched {pl['fetched_at'].isoformat(timespec='minutes')})"
    _write_json(dest / "data" / "IL_SLOTS.json", il["blob"])
    sb["data/IL_SLOTS.json"] = f"{il['rel']} (fetched {il['fetched_at'].isoformat(timespec='minutes')})"
    shutil.copyfile(stakes["path"], dest / "output" / "stakes.json")
    _write_json(dest / "config" / "INJURY_OVERRIDES.json", overrides)
    sb["config/INJURY_OVERRIDES.json"] = f"the entries at {tip.isoformat(timespec='minutes')}"
    ros = json.loads((dest / "config" / "ROSTERS.json").read_text(encoding="utf-8"))
    ros["rosters"] = rosters
    _write_json(dest / "config" / "ROSTERS.json", ros)
    sb["config/ROSTERS.json"] = ros_from
    sb.update(_cut_ledger(dest, close))
    sb.update(_cut_trade_block(dest, close))
    n = _jsonl_cut(dest / tlog.LOG_FILE,
                   lambda r: r["row"] != "transaction" or datetime.fromisoformat(r["time"]) <= close)
    keys = {t["key"] for t in tlog.transactions(dest)}
    _jsonl_cut(dest / tlog.LOG_FILE, lambda r: r["key"] in keys)     # a ruling of a transaction left out
    sb[Path(tlog.LOG_FILE).as_posix()] = f"the transactions by the close ({n} later left out)"
    for p in sorted((dest / "data").glob("waivers_week*.txt")):
        if int(p.stem[len("waivers_week"):]) > nxt:
            p.unlink()
            sb[f"data/{p.name}"] = "left out (after the close)"
    n = _jsonl_cut(dest / HISTORY, lambda r: datetime.fromisoformat(r["as_of"]) <= close)
    sb[HISTORY] = f"the runs by the close ({n} later left out)"
    n = _jsonl_cut(dest / "output" / "awards_history.jsonl", lambda r: int(r["week"]) <= int(week))
    sb["output/awards_history.jsonl"] = f"weeks through {week} ({n} line(s) later left out)"
    _write_json(dest / MARKER, {
        "week": int(week), "next": nxt, "monday": cut, "first_tip": tip.isoformat(), "close": close.isoformat(),
        "built_at": now.isoformat(timespec="seconds"), "set_back": sb})
    f.given = {r: (_sha(dest / r) if r in sb or r in NOT_BACK else sha[r]) for r in man.present(dest)
               if not r.startswith(ARCHIVE_DIR + "/")}
    for rel, what in sb.items():
        echo(f"  set back: {rel}: {what}")
    return f


def _cut_ledger(dest: Path, close: datetime) -> dict:
    """The chat claims posted by the close, and their states."""
    from . import move_ledger as ml
    p = dest / ml.LEDGER_FILE
    if not p.is_file():
        return {}
    blob = json.loads(p.read_text(encoding="utf-8"))
    ids = {r["id"] for r in blob["rows"] if r["row"] == "entry" and datetime.fromisoformat(r["claimed_at"]) <= close}
    before = len(blob["rows"])
    blob["rows"] = [r for r in blob["rows"] if (r["id"] if r["row"] == "entry" else r["entry"]) in ids]
    _write_json(p, blob)
    _jsonl_cut(dest / ml.STATES_FILE, lambda r: r.get("row") != "state" or r["entry"] in ids)
    ml.read_rows(dest), ml.read_states(dest)            # still a valid ledger, or it raises
    n = before - len(blob["rows"])
    return {Path(ml.LEDGER_FILE).as_posix(): f"the claims posted by the close ({n} later left out)",
            Path(ml.STATES_FILE).as_posix(): "their states"}


def _cut_trade_block(dest: Path, close: datetime) -> dict:
    """The trade block as at the close: every later history row undone, newest
    first. A team that isn't what its last row left RAISES."""
    from . import trade_block as tb
    p = tb.path_for(dest)
    if not p.is_file():
        return {}
    blob = json.loads(p.read_text(encoding="utf-8"))
    later = [r for r in tb.read_history(dest) if datetime.fromisoformat(r["at"]) > close]
    for r in reversed(later):
        for m, was in r["before"].items():
            if blob["teams"].get(m) != r["after"][m]:
                raise MissedWeekRefused(f"{tb.PATH.as_posix()}: {m}'s block isn't what the change at {r['at']} left")
            blob["teams"][m] = was
    _write_json(p, blob)
    _jsonl_cut(tb.history_path(dest), lambda r: datetime.fromisoformat(r["at"]) <= close)
    tb.load(dest)                                       # still a valid file, or it raises
    return {tb.PATH.as_posix(): f"the trade block at the close ({len(later)} later change(s) undone)",
            tb.HISTORY.as_posix(): "its history to then"}


# =============================================================================
# the outputs, back to the live folder
# =============================================================================

def changed(f: Folder) -> list:
    """The state files the steps wrote in the folder, beside what they were given."""
    from . import state_manifest
    return [r for r in state_manifest.load(f.path).present(f.path)
            if not r.startswith(ARCHIVE_DIR + "/") and f.given.get(r) != _sha(f.path / r)]


def collect(f: Folder, *, write: bool = True) -> dict:
    """Bring the steps' outputs back. {"back": [rel], "rows": n title-odds rows
    added, "kept_out": [rel]}. Checks everything before it writes anything: a
    step that wrote an input set back here, or a live file that changed while
    the folder was in use, RAISES and writes nothing. write=False (a dry run)
    reports what would come back."""
    out = {"back": [], "rows": 0, "kept_out": []}
    new_rows = []
    for rel in changed(f):
        if rel in NOT_BACK:
            out["kept_out"].append(rel)
            continue
        if rel == HISTORY:
            new_rows = _new_history_rows(f)
            out["rows"] = len(new_rows)
            continue
        if rel in f.set_back:
            raise MissedWeekRefused(f"a step wrote {rel}, which was set back to week {f.clock['next']}'s close: "
                                    "it can't come back over today's. Nothing was brought back")
        live = f.live / rel
        if (_sha(live) if live.is_file() else None) != f.copied.get(rel):
            raise MissedWeekRefused(f"{rel} changed in the live folder while week {f.clock['week']} was being "
                                    "built. Nothing was brought back")
        out["back"].append(rel)
    merged = _merged_history(f.live, new_rows) if new_rows else None
    if write:
        for rel in out["back"]:
            _replace(f.live / rel, (f.path / rel).read_bytes())
        if merged is not None:
            _replace(f.live / HISTORY, merged)
    return out


def _replace(p: Path, body: bytes) -> None:
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_name(p.name + ".tmp")
    tmp.write_bytes(body)
    os.replace(tmp, p)


def _new_history_rows(f: Folder) -> list:
    lines = (f.path / HISTORY).read_text(encoding="utf-8").splitlines()
    live = {json.loads(ln)["run_id"] for ln in (f.live / HISTORY).read_text(encoding="utf-8").splitlines()}
    rows = [json.loads(ln) for ln in lines if json.loads(ln)["run_id"] not in live]
    for r in rows:
        if datetime.fromisoformat(r["as_of"]) != f.clock["close"] or r.get("kind") != "weekly_build":
            raise MissedWeekRefused(f"the missed week's title-odds row is {r.get('kind')} as of {r['as_of']}, not a "
                                    f"weekly build as of the close ({f.clock['close'].isoformat()})")
    return rows


def _merged_history(live: Path, new_rows: list) -> bytes:
    """The live title-odds history with the new rows in time order: after the
    last row as of the same moment or before. In order, not at the end: the
    hub reads the file's LAST row as today's title odds (hub_v2/
    team_stats_parts.title_odds). No existing line changes."""
    lines = (live / HISTORY).read_text(encoding="utf-8").splitlines()
    for r in new_rows:
        at = datetime.fromisoformat(r["as_of"])
        i = max([k for k, ln in enumerate(lines, 1) if datetime.fromisoformat(json.loads(ln)["as_of"]) <= at],
                default=0)
        lines.insert(i, json.dumps(r, sort_keys=True))
    return ("\n".join(lines) + "\n").encode("utf-8")


def built_line(f: Folder) -> str:
    """For Nick's issue: what the week was built as of, and whether its title
    odds are the closing run's (same inputs, same seed; they differ only when
    the engine's pricing changed since)."""
    ck = f.clock
    closing = f"closing-week{ck['next']}"
    rows = [json.loads(ln) for ln in (f.path / HISTORY).read_text(encoding="utf-8").splitlines()]
    then = next((r["title_odds"] for r in rows if r["run_id"] == closing), None)
    new = _new_history_rows(f)
    if then is None or not new:
        odds = "no closing run's title odds to compare with"
    else:
        gap = max(abs(new[-1]["title_odds"][m] - then[m]) for m in then)
        odds = ("title odds are the closing run's" if gap < 0.0005 else
                f"title odds are up to {gap:.1f} points from the closing run's (the engine changed since)")
    return (f"built as of {ck['close']:%a %b} {ck['close'].day}, {ck['close']:%H:%M} Pacific, when week "
            f"{ck['next']}'s window closed; {odds}.")


def remove(f: Folder) -> None:
    """Delete the folder (the cloud: it holds a copy of the Yahoo credentials).
    The archive link goes first, never what it points at."""
    link = f.path / ARCHIVE_DIR
    if link.is_symlink():
        link.unlink()
    shutil.rmtree(f.path, ignore_errors=True)


# =============================================================================
# what the model is told (one line of Part 1)
# =============================================================================

def _d(d: date) -> str:
    return f"{d:%b} {d.day}"


def prompt_line(ck: dict, today: date) -> str:
    return (f"MISSED WEEK: this is week {ck['week']}'s issue, published late (on {_d(today)}). It covers week "
            f"{ck['week']} only ({_d(ck['start'])} to {_d(ck['end'])}). Nothing after {_d(ck['end'])} is news for this "
            f"issue, in any section, web searches included. Every number in the documents is as week {ck['week']} "
            f"ended; the rosters, injuries, title odds and lines are as of Monday {_d(ck['monday'])}, when the "
            f"week {ck['next']} window closed, and where a document says \"today\" it means then. Week "
            f"{ck['next']} has started since: give no result and no news from it.")
