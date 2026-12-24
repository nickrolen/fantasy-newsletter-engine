#!/usr/bin/env python3
"""
monday_poll.py -- has anything changed that the hub's advice rests on?
(step 3b's Monday poll, for transactions; WR1, 12-21: everything a manager acts on)

    python3 engine/scripts/monday_poll.py --base-path engine --state-dir live --oauth oauth2.json \\
        --mode pretip --repo owner/name --run-id 123

Run by the workflow's GUARD job on a firing scripts/run_guard.py marked
poll=true: every 15 minutes while Monday's window is open, the Tuesday-to-Sunday
firings that are not the pre-tip refresh, and Sunday evening. That job bills its
minute whatever it does, so a check that finds nothing costs nothing extra: no run
job starts, nothing is written, committed or published. A change writes go=true and
found=<json> to $GITHUB_OUTPUT, and the run job runs `nightly.py --poll`.

WHAT IT COMPARES (WR1): Yahoo now, against THE HUB AS IT STANDS -- the snapshot
("live") in the run record's (output/nightly_runs.jsonl) latest row of a run that
priced and built the hub (baseline). Never against the last check: one change starts
one refresh, whose own snapshot then holds it. A run that refused, or a facts-only
refresh, leaves no baseline, so what it saw is still a change. Nor does a run whose
hub never went out (12-23, bug hunt A7: the night's marker names the run on
display, published_run); a hub built and not published is itself a change, so the
next check starts the refresh that publishes one. A tag that flips back
is a change again. Compared (changes):
  transactions  a Yahoo transaction key not in data/transaction_log.jsonl
  rosters, IL   each team's players, and who sits in an IL slot
  tags          every rostered player's, and the hub's listed free agents'
                (Market's lists and the Stash), as the tag the engine prices: Q, D, O,
                OFS, or none (P, NA and SUSP price as none)
  the NBA's     each of those players' status, on every game from today on. NOT "a new
  report        report was filed": the NBA files one every 15 minutes, so that alone
                would refresh on every check. An Out for a player Yahoo already has O
                or OFS changes nothing (the engine's own rule).

THE SAME READS AS THE RUN'S, or a difference between two Yahoo lists would look like a
change for ever: the rosters and statuses as modules/fetch_injury_statuses reads them
(tests pin the two on one made-up league). A change two refreshes failed to land is
held (held()): it starts no third one today.

ONE AT A TIME (busy): a change found while a run holds or waits for the state's queue
starts nothing on a Monday -- the next check, 15 minutes on, finds it again if that run
didn't cover it. GitHub keeps one waiting run per group and cancels an older one, so a
second waiting refresh could cancel a phone entry or the closing run.

STANDARD LIBRARY plus the two Yahoo client packages, pinned in run.yml's poll
step (yahoo-oauth, yahoo-fantasy-api): the guard job installs nothing else, so
this file must not import the engine's modules (they need pandas). modules/nightly.py
imports THIS file for the snapshot and the comparison: one definition of a change.
Tests: tests/test_tag_freshness.py, tests/test_wr1_hub_current.py.

RAISE, NEVER GUESS: a missing file, a malformed line, no baseline, or a Yahoo read that
fails three times over about 80 seconds exits 1 and the workflow's guard-failed job
opens the failure issue. One flaky read is retried and never turns the day red. The NBA
report is the exception, as everywhere: unavailable is said, and changes nothing.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
import time
import unicodedata
import urllib.request
import zlib
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

POLL_COUNT = 25
LOG_REL = "data/transaction_log.jsonl"
RUNS_REL = "output/nightly_runs.jsonl"
MARKER_REL = "output/nightly_last.json"     # run_guard's; its "published" names the run whose hub is on display
PUBLISH_WAIT = timedelta(minutes=10)        # a run this fresh may still be publishing its hub
RETRY_WAITS_S = (20, 60)            # a failed Yahoo read is tried again after each: three tries
MAX_ATTEMPTS = 2                    # refreshes one change may start before it is held for the day
MOVE_STATUSES = ("successful",)     # modules/transaction_log.STATUSES and TYPES (tests pin them): a record that
MOVE_TYPES = ("add", "drop", "add/drop", "trade")   # isn't a completed move is never logged, so never "new"
IL_SLOTS = ("IL", "IL+")            # modules/data_loader.IL_SLOTS (tests pin the two)
PRICED_TAGS = ("Q", "D", "O", "OFS")
LONG_TAGS = {"QUESTIONABLE": "Q", "DOUBTFUL": "D", "OUT": "O", "OUT FOR SEASON": "OFS",
             "OUT FOR THE SEASON": "OFS"}
REPORT_TAG = {"Out": "O", "Doubtful": "D", "Questionable": "Q", "Probable": "", "Available": ""}
TAG_WORD = {"": "healthy", "Q": "Q", "D": "D", "O": "O", "OFS": "OFS"}
REPORT_WORD = {"O": "out", "D": "doubtful", "Q": "questionable", "": "expected to play"}
# every job in the newsletter-state concurrency group, by its own name (tests pin it to the workflows)
GROUP_JOBS = ("run", "draft", "season-log", "command")
SNAP_VERSION = 1


class PollError(RuntimeError):
    pass


# =============================================================================
# the state files
# =============================================================================

def _jsonl(path: Path, rel: str) -> list:
    if not path.is_file():
        raise PollError(f"{rel} is missing under {path.parents[1]}: the poll compares against it")
    rows = []
    for i, line in enumerate(path.read_text(encoding="utf-8").splitlines(), start=1):
        if not line.strip():
            continue
        try:
            rows.append(json.loads(line))
        except ValueError as e:
            raise PollError(f"{rel} line {i} is not JSON ({e})") from None
    return rows


def logged_keys(state_dir) -> set:
    """Every transaction key in the state's transaction log."""
    keys = set()
    for i, row in enumerate(_jsonl(Path(state_dir) / LOG_REL, LOG_REL), start=1):
        if row.get("row") == "transaction":
            if not row.get("key"):
                raise PollError(f"{LOG_REL} line {i}: a transaction row with no key")
            keys.add(row["key"])
    return keys


def new_transactions(raw: list, keys: set) -> list:
    """Yahoo's completed moves whose key is not logged, as Yahoo returned them. A
    disallowed trade (or anything else the log skips) is not one: it would be
    "new" on every check (12-23, bug hunt A1)."""
    out = []
    for r in raw or []:
        k = r.get("transaction_key") if isinstance(r, dict) else None
        if not k:
            raise PollError(f"a Yahoo transaction with no key: {r!r:.200}")
        if r.get("status") not in MOVE_STATUSES or r.get("type") not in MOVE_TYPES:
            continue
        if k not in keys:
            out.append(r)
    return out


def _config(base) -> dict:
    p = Path(base) / "config" / "league_config.json"
    if not p.is_file():
        raise PollError(f"config/league_config.json is missing under {base}")
    return json.loads(p.read_text(encoding="utf-8"))


def league_key(base) -> str:
    k = (_config(base).get("yahoo") or {}).get("current_league_key")
    if not k:
        raise PollError("config/league_config.json does not specify yahoo.current_league_key")
    return str(k)


def managers_by_team(base, state_dir) -> tuple:
    """({team key: manager}, {team name: manager}): the key first (it survives a rename), as
    modules/data_loader.manager_for_team."""
    cfg = _config(base)
    names = {t: m for m, t in (cfg.get("manager_to_team") or {}).items()}
    p = Path(state_dir) / "config" / "RECORDS.json"
    if not p.is_file():
        raise PollError(f"config/RECORDS.json is missing under {state_dir}: the teams' keys are read from it")
    prefix = league_key(base) + ".t."
    keys = {}
    for season in (json.loads(p.read_text(encoding="utf-8")).get("team_name_history") or {}).values():
        for k, v in (season or {}).items():
            if str(k).startswith(prefix) and isinstance(v, dict) and v.get("manager"):
                keys[str(k)] = v["manager"]
    return keys, names


# =============================================================================
# a snapshot: what a run read, or what Yahoo says now
# =============================================================================

def strip_accents(text) -> str:
    return unicodedata.normalize("NFKD", str(text)).encode("ascii", "ignore").decode("ascii")


def fold(name) -> str:
    """One player's name however it is spelled: no accents, case, dots or generational suffix."""
    s = re.sub(r"[^a-z ]", "", strip_accents(name).lower().replace("-", " "))
    return " ".join(w for w in s.split() if w not in ("jr", "sr", "ii", "iii", "iv"))


def priced_tag(tag) -> str:
    """The tag the engine prices: Q, D, O, OFS, or "" (healthy, P, NA, SUSP)."""
    t = str(tag or "").strip().upper()
    t = LONG_TAGS.get(t, t)
    return t if t in PRICED_TAGS else ""


def snapshot(slots: dict, tags: dict, free_agents: dict, report: dict = None, listed=()) -> dict:
    """slots: {manager: {player: selected_position}}; tags and free_agents: {player: Yahoo tag};
    report: report_block's, or None (none readable: Yahoo's tags stand); listed: the free agents
    the hub shows. The run record keeps it (its "live" block)."""
    return {"v": SNAP_VERSION,
            "rosters": {m: sorted(s) for m, s in sorted(slots.items())},
            "il": {m: sorted(n for n, p in s.items() if str(p).upper() in IL_SLOTS)
                   for m, s in sorted(slots.items())},
            "tags": {n: priced_tag(t) for n, t in sorted(tags.items())},
            "fa": {n: priced_tag(t) for n, t in sorted(free_agents.items())},
            "listed": sorted(set(listed)), "report": report}


def report_block(entries: list, filed_at, today: date) -> dict:
    """{"filed_at", "status": {date: {player: [status, matchup]}}, "games": {date: [matchup]}} for
    the games from today on. entries: [{"game_date", "matchup", "player", "status"}]."""
    status, games = {}, {}
    for e in entries:
        d = str(e["game_date"])[:10]
        if d < today.isoformat():
            continue
        status.setdefault(d, {})[e["player"]] = [e["status"], e["matchup"]]
        g = games.setdefault(d, [])
        if e["matchup"] not in g:
            g.append(e["matchup"])
    return {"filed_at": filed_at, "status": status, "games": games}


def for_players(report, names) -> dict:
    """The report block cut to these players (what the run record keeps)."""
    if report is None:
        return None
    want = {fold(n) for n in names}
    return dict(report, status={d: {n: v for n, v in by.items() if fold(n) in want}
                                for d, by in report["status"].items()})


# =============================================================================
# what changed (one definition: the check's, and the run's own cause)
# =============================================================================

def _report_verdicts(rep, tags: dict, before=None) -> dict:
    """{(date, folded name): tag} the report gives; `before` (the older report) adds a player who
    was on it and is off this one while his game is still listed: he plays."""
    out = {}
    for d, by in ((rep or {}).get("status") or {}).items():
        for n, (st, _mu) in by.items():
            if st not in REPORT_TAG:
                raise PollError(f"the NBA report has a status this file doesn't know: {st!r}")
            out[(d, fold(n))] = REPORT_TAG[st]
    for d, by in ((before or {}).get("status") or {}).items():
        for n, (_st, mu) in by.items():
            if (d, fold(n)) not in out and mu in ((rep or {}).get("games") or {}).get(d, []):
                out[(d, fold(n))] = ""
    return out


def changes(before: dict, after: dict, today: date) -> list:
    """[{"k", "who", "to", "text"}]: every difference that moves a price or the advice, rosters
    first. k: roster, il, tag, report."""
    out = []
    for m in sorted(set(before["rosters"]) | set(after["rosters"])):
        a, b = before["rosters"].get(m) or [], after["rosters"].get(m) or []
        new, gone = sorted(set(b) - set(a)), sorted(set(a) - set(b))
        if new or gone:
            out.append({"k": "roster", "who": m, "to": b, "text":
                        f"{m}'s roster: " + ", ".join([f"+{n}" for n in new] + [f"-{n}" for n in gone])})
        ia, ib = set(before["il"].get(m) or []), set(after["il"].get(m) or [])
        ins, outs = sorted(ib - ia), sorted((ia - ib) & set(b))      # one who left the team is the roster's line
        if ins or outs:
            bits = ([", ".join(ins) + " in"] if ins else []) + ([", ".join(outs) + " out"] if outs else [])
            out.append({"k": "il", "who": m, "to": sorted(ib), "text": f"{m}'s IL: " + ", ".join(bits)})
    old = {fold(n): t for n, t in {**before["fa"], **before["tags"]}.items()}
    now = {fold(n): t for n, t in {**after["fa"], **after["tags"]}.items()}
    watched = {fold(n): n for n in list(before["listed"]) + list(after["listed"])}
    watched.update({fold(n): n for n in after["tags"]})
    moved = {}
    for f, n in sorted(watched.items(), key=lambda kv: kv[1]):
        if f in old and f in now and old[f] != now[f]:
            moved[f] = now[f]
            out.append({"k": "tag", "who": n, "to": now[f], "text": f"{n} {TAG_WORD[now[f]]}"})
    if after.get("report") is not None:
        rb = _report_verdicts(before.get("report"), old)
        ra = _report_verdicts(after["report"], now, before.get("report"))
        same = lambda t: "O" if t == "OFS" else t                     # noqa: E731
        for (d, f), v in sorted(ra.items()):
            if d < today.isoformat() or f not in watched or moved.get(f) is not None and same(moved[f]) == v:
                continue
            if v == same(rb.get((d, f), old.get(f, ""))):
                continue
            if any(x["k"] == "report" and x["who"] == watched[f] and x["to"] == v for x in out):
                continue                                              # a back-to-back: said once
            out.append({"k": "report", "who": watched[f], "to": v, "day": d,
                        "text": f"NBA report: {watched[f]} {REPORT_WORD[v]}"})
    return out


def landed(snap: dict, item: dict) -> bool:
    """The snapshot shows this change's new value."""
    k, who, to = item["k"], item["who"], item["to"]
    if k in ("move", "hub"):
        return False                    # an item only while it hasn't landed (not in the log; not published)
    if k == "roster":
        return (snap["rosters"].get(who) or []) == to
    if k == "il":
        return (snap["il"].get(who) or []) == to
    tags = {fold(n): t for n, t in {**snap["fa"], **snap["tags"]}.items()}
    if k == "tag":
        return tags.get(fold(who)) == to
    if k == "report":
        by = ((snap.get("report") or {}).get("status") or {}).get(item.get("day")) or {}
        got = {fold(n): REPORT_TAG.get(st) for n, (st, _m) in by.items()}
        return got.get(fold(who), "" if snap.get("report") else None) == to
    raise PollError(f"unknown change {k!r}")


# =============================================================================
# the run record: the baseline, and what was already tried
# =============================================================================

def is_baseline(row: dict) -> bool:
    """A run that priced (or found prices locked) and built the hub, with its snapshot."""
    return (row.get("outcome") in ("ok", "locked") and not row.get("facts_only")
            and isinstance((row.get("live") or {}).get("rosters"), dict))


def published_run(state_dir):
    """The run id whose hub is on display (the marker's "published"), or None: none recorded yet."""
    p = Path(state_dir) / MARKER_REL
    if not p.is_file():
        return None
    try:
        return (json.loads(p.read_text(encoding="utf-8")).get("published") or {}).get("run_id")
    except (ValueError, AttributeError) as e:
        raise PollError(f"{MARKER_REL} is malformed ({e})") from None


def _cut(rows: list, published) -> int:
    """How many rows run up to the published run's (all of them when it isn't recorded)."""
    return next((i for i in range(len(rows), 0, -1) if published and rows[i - 1].get("run_id") == published), len(rows))


def baseline(rows: list, published=None) -> dict:
    """The snapshot the hub on display was built from, or None: the latest run that built one, up to
    the published run."""
    return next((r["live"] for r in reversed(rows[:_cut(rows, published)]) if is_baseline(r)), None)


def unpublished(rows: list, published, now: datetime) -> list:
    """[the change] when a run after the published one built a hub that never went out, else []."""
    for r in rows[_cut(rows, published):]:
        built = r.get("outcome") in ("ok", "locked") and (r.get("live") or r.get("facts_only"))
        if built and now - datetime.fromisoformat(str(r.get("finished_at") or r["started_at"])) > PUBLISH_WAIT:
            return [{"k": "hub", "who": r["run_id"], "to": "", "text": "the last run's hub was never published"}]
    return []


def attempts(rows: list, item: dict, day: str) -> int:
    """How many polls of `day` ran for this change since any run last showed it landed."""
    n = 0
    for r in reversed(rows):
        if str(r.get("started_at"))[:10] != day:
            break
        if isinstance((r.get("live") or {}).get("rosters"), dict) and landed(r["live"], item):
            break
        if r.get("mode") == "poll" and any((x.get("k"), x.get("who"), x.get("to")) ==
                                           (item["k"], item["who"], item["to"]) for x in r.get("found") or []):
            n += 1
    return n


def held(rows: list, items: list, day: str) -> list:
    """The changes MAX_ATTEMPTS refreshes already failed to land today."""
    return [x for x in items if attempts(rows, x, day) >= MAX_ATTEMPTS]


# =============================================================================
# Yahoo now
# =============================================================================

def _league(oauth_file: str, key: str):            # pragma: no cover -- a live Yahoo session
    from yahoo_oauth import OAuth2
    import yahoo_fantasy_api as yfa
    oauth = OAuth2(None, None, from_file=oauth_file)
    if not oauth.token_is_valid():
        oauth.refresh_access_token()
    return yfa.League(oauth, key)


def read_league(lg, keys: dict, names: dict) -> dict:
    """{"raw": the latest transactions, "slots", "tags", "fa", "calls"} from one League, read as the
    run reads it (fetch_injury_statuses: the roster's status, then player_details'; the free agents
    from Yahoo's available players)."""
    raw = list(lg.transactions(tran_types="add,drop,trade", count=POLL_COUNT) or [])
    slots, tags, ids = {}, {}, {}
    teams = lg.teams()
    for tkey, t in teams.items():
        m = keys.get(str(tkey)) or names.get(t.get("name"))
        if not m:
            raise PollError(f"Yahoo team {t.get('name')!r} ({tkey}) is no manager's: update manager_to_team")
        slots[m] = {}
        for p in lg.to_team(tkey).roster():
            n = strip_accents(p["name"])
            ids[int(p["player_id"])] = n
            slots[m][n] = str(p.get("selected_position", "")).upper()
            if p.get("status"):
                tags[n] = p["status"]
    if not ids:
        raise PollError("Yahoo returned no rostered players")
    for d in lg.player_details(list(ids)):
        n = ids.get(int(d["player_id"]))
        st = d.get("status") or d.get("injury_status") or d.get("status_full")
        if n and st:
            tags[n] = st
    for n in ids.values():
        tags.setdefault(n, "")
    fa = {strip_accents(p.get("name") or ""): p.get("status") or "" for p in lg.free_agents("P") or []}
    if not fa:
        raise PollError("Yahoo returned no available players")
    return {"raw": raw, "slots": slots, "tags": tags, "fa": fa}


def fetch(oauth_file: str, key: str, keys: dict, names: dict) -> dict:      # pragma: no cover -- live
    return read_league(_league(oauth_file, key), keys, names)


def read_with_retries(read, waits=RETRY_WAITS_S, sleep=time.sleep, say=print):
    """read(), tried again after each wait on any Yahoo error. PollError (a rename, an empty
    roster) is retried too: Yahoo has returned both for a moment."""
    for i, w in enumerate((*waits, None)):
        try:
            return read()
        except Exception as e:                       # noqa: BLE001 -- named, retried, then refused
            why = f"{type(e).__name__}: {e}".splitlines()[0][:160]
            if w is None:
                raise PollError(f"Yahoo could not be read, {i + 1} tries ({why})") from None
            say(f"Yahoo read {i + 1} failed ({why}); trying again in {w} s")
            sleep(w)


# =============================================================================
# the NBA's report, standard library only
# =============================================================================

NAME_RE = re.compile(r"Injury-Report_(\d{4}-\d{2}-\d{2})_(\d{2})_(\d{2})(AM|PM)\.pdf")   # nba_injury_report's
USER_AGENT = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/140.0.0.0"


def http_get(url: str, timeout: float, headers: dict = None) -> bytes:      # pragma: no cover -- network
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT, **(headers or {})})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read()


def pdf_cells(pdf: bytes) -> list:
    """The report's table cells in reading order: each text object (BT ... ET) of the PDF's own
    content streams is one cell."""
    out = []
    for m in re.finditer(rb"stream\r?\n(.*?)\r?\nendstream", pdf, re.S):
        try:
            d = zlib.decompress(m.group(1))
        except zlib.error:
            continue
        if b" Tj" not in d:
            continue
        for bt in re.findall(rb"\bBT\b(.*?)\bET\b", d, re.S):
            words = re.findall(rb"\(((?:\\.|[^()\\])*)\)\s*Tj", bt)
            out.append(" ".join(re.sub(rb"\\(.)", rb"\1", w).decode("cp1252", "replace") for w in words))
    return out


def first_last(printed: str) -> str:
    """'Jackson Jr., Jaren' -> 'Jaren Jackson Jr.' (nba_injury_report.first_last's plain cases)."""
    parts = [x.strip() for x in str(printed).split(",")]
    return " ".join([parts[-1], *parts[:-1]]) if len(parts) > 1 else str(printed).strip()


def pdf_entries(pdf: bytes) -> list:
    """[{"game_date", "matchup", "name", "player", "status"}] -- modules/nba_injury_report.parse's rows
    (tests pin the two on a stored real report). Raises PollError when it reads no row."""
    cells, day, mu, out = pdf_cells(pdf), None, None, []
    for i, c in enumerate(cells):
        if re.fullmatch(r"\d\d/\d\d/\d{4}", c):
            day = datetime.strptime(c, "%m/%d/%Y").date().isoformat()
        elif re.fullmatch(r"[A-Z]{3}@[A-Z]{3}", c):
            mu = c
        elif c in REPORT_TAG and i:
            name = re.sub(r"(\w)- (\w)", r"\1-\2", cells[i - 1])
            if day is None or mu is None or "," not in name:
                raise PollError("the NBA report's table is not the format this check reads")
            out.append({"game_date": day, "matchup": mu, "name": name, "player": first_last(name), "status": c})
    if not out:
        raise PollError("the NBA report's table has no rows this check can read")
    return out


def read_report(base, now: datetime, get=http_get) -> tuple:
    """(report_block or None, why). Never raises: the report never stops anything."""
    try:
        c = _config(base)["live_refresh"]["nba_report"]
        tz, wait = ZoneInfo(str(c["time_zone"])), float(c["timeout_seconds"])
        found = []
        for m in NAME_RE.finditer(get(str(c["index_url"]), wait).decode("utf-8", "replace")):
            d, hh, mm, ap = m.groups()
            at = datetime.strptime(f"{d} {hh}:{mm} {ap}", "%Y-%m-%d %I:%M %p").replace(tzinfo=tz)
            if at <= now:
                found.append((at, d, hh, mm, ap))
        if not found:
            return None, "NBA report not checked: its page lists none"
        at, d, hh, mm, ap = max(found)
        pdf = get(str(c["pdf_url"]).format(date=d, hh=hh, mm=mm, ampm=ap), wait)
        league = ZoneInfo(str(_config(base)["league_structure"]["time_zone"]))
        return report_block(pdf_entries(pdf), at.isoformat(timespec="minutes"),
                            now.astimezone(league).date()), f"NBA report filed {at:%H:%M} ET"
    except Exception as e:                           # noqa: BLE001 -- said, and nothing changes
        return None, f"NBA report not checked ({type(e).__name__}: {e})"[:200]


# =============================================================================
# the state's queue (GitHub's API; read only)
# =============================================================================

def queue(repo: str, run_id: str, token: str, get=http_get) -> list:
    """[(workflow name, "running" | "waiting")]: the other runs whose job holds or waits for the
    newsletter-state group."""
    h = {"Authorization": f"Bearer {token}", "Accept": "application/vnd.github+json"}
    api = f"https://api.github.com/repos/{repo}/actions/runs"
    out = []
    for r in json.loads(get(f"{api}?per_page=50", 20, h))["workflow_runs"]:
        if r["status"] == "completed" or str(r["id"]) == str(run_id):
            continue
        for j in json.loads(get(f"{api}/{r['id']}/jobs?per_page=50", 20, h))["jobs"]:
            if j["status"] != "completed" and j["name"].split(" / ")[-1] in GROUP_JOBS:
                out.append((r["name"], "running" if j["status"] == "in_progress" else "waiting"))
    return out


def blocked(q: list, mode: str) -> str:
    """Why this change must not start a run now, or "". On a Monday any run ahead is enough (the
    next check is 15 minutes away). On another day a run already going is only queued behind; one
    already WAITING would be cancelled by ours, so that stops it."""
    ahead = [x for x in q if mode == "pretip" or x[1] == "waiting"]
    return f"{ahead[0][0]} is {ahead[0][1]}" if ahead else ""


# =============================================================================
# the check
# =============================================================================

def check(base, state_dir, oauth_file: str, now: datetime, *, reader=None, get=http_get,
          sleep=time.sleep, say=print) -> dict:
    """{"items": every change, "held": those not worth a third try, "report": its line, "seconds"}."""
    t0 = time.monotonic()
    rows = _jsonl(Path(state_dir) / RUNS_REL, RUNS_REL)
    on_display = published_run(state_dir)
    before = baseline(rows, on_display)
    if before is None:
        raise PollError("no run has recorded what it read yet: force a Nightly once")
    keys, names = managers_by_team(base, state_dir)
    logged = logged_keys(state_dir)
    lk = league_key(base)
    got = read_with_retries(lambda: (reader or fetch)(oauth_file, lk, keys, names), sleep=sleep, say=say)
    rep, rep_line = read_report(base, now, get)
    after = snapshot(got["slots"], got["tags"], got["fa"], rep, before["listed"])
    today = now.astimezone(ZoneInfo(str(_config(base)["league_structure"]["time_zone"]))).date()
    items = changes(before, after, today)
    tx = new_transactions(got["raw"], logged)
    if tx and not any(x["k"] == "roster" for x in items):
        items.insert(0, {"k": "move", "who": ",".join(r["transaction_key"] for r in tx), "to": "",
                         "text": f"{len(tx)} new transaction(s)"})
    items += unpublished(rows, on_display, now)
    return {"items": items, "held": held(rows, items, today.isoformat()), "report": rep_line,
            "seconds": round(time.monotonic() - t0, 1)}


def words(items: list, most: int = 4) -> str:
    t = [x["text"] for x in items]
    return "; ".join(t[:most]) + (f"; and {len(t) - most} more" if len(t) > most else "")


def _say(head: str, detail: str) -> None:
    """The check's one line, on the run's page too (SG1: a no-op says it is one)."""
    print(head)
    if os.environ.get("GITHUB_ACTIONS") == "true":
        msg = head.replace("%", "%25").replace("\r", "%0D").replace("\n", "%0A")
        print(f"::notice title={head.split(':')[0]}::{msg}")
    out = os.environ.get("GITHUB_STEP_SUMMARY")
    if out:
        with open(out, "a", encoding="utf-8") as f:
            f.write(f"### {head}\n\n{detail}\n")


def main(argv=None, reader=None, get=http_get, now=None, sleep=time.sleep) -> int:
    ap = argparse.ArgumentParser(description="Has anything the hub's advice rests on changed since it was built?")
    ap.add_argument("--base-path", required=True, help="the engine checkout (config/league_config.json)")
    ap.add_argument("--state-dir", required=True, help="the private repo checkout (the run record and the log)")
    ap.add_argument("--oauth", required=True, help="oauth2.json, written from the secret")
    ap.add_argument("--mode", choices=("pretip", "afternoon"), default="pretip", help="the firing's workflow")
    ap.add_argument("--repo", help="owner/name: with $GITHUB_TOKEN, look at the queue before starting a run")
    ap.add_argument("--run-id", default="", help="this run, left out of the queue")
    a = ap.parse_args(argv)
    now = now or datetime.now(timezone.utc)
    try:
        out = check(a.base_path, a.state_dir, a.oauth, now, reader=reader, get=get, sleep=sleep)
        league = ZoneInfo(str(_config(a.base_path)["league_structure"]["time_zone"]))
    except PollError as e:
        print(f"POLL REFUSED: {e}")
        return 1
    at = f"{now.astimezone(league):%H:%M}"
    detail = f"{out['report']}; the check took {out['seconds']} s"
    items, stuck = out["items"], out["held"]
    go = [x for x in items if x not in stuck]
    if not items:
        _say(f"No run: checked at {at}, nothing changed", detail)
    elif not go:
        _say(f"No run: {words(stuck)} -- {MAX_ATTEMPTS} refreshes today didn't land it; the next nightly, "
             "or a forced one, does", detail)
    else:
        why, token = "", os.environ.get("GITHUB_TOKEN")
        if a.repo and token:
            try:
                why = blocked(queue(a.repo, a.run_id, token, get), a.mode)
            except Exception as e:                   # noqa: BLE001 -- the group still runs them one by one
                detail += f"; the queue could not be read ({type(e).__name__}), so the refresh starts"
        if why:
            _say(f"No run: {words(go)} waits: {why}; the next check picks it up", detail)
            go = []
        else:
            _say(f"Run: {words(go)}", detail)
    gh = os.environ.get("GITHUB_OUTPUT")
    if gh:
        with open(gh, "a", encoding="utf-8") as f:
            f.write(f"go={'true' if go else 'false'}\nnew={len(items)}\n"
                    f"found={json.dumps(go, ensure_ascii=True, separators=(',', ':'))}\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
