#!/usr/bin/env python3
r"""
actions_minutes.py -- the Actions minutes GitHub BILLS, recomputed: the
private state repo's workflows only (step 3b; recounted in 40b, 11-13).
Standard library only.

    python scripts/actions_minutes.py                    the month's estimate, from today
    python scripts/actions_minutes.py --from 2026-11-16 --json
    python scripts/actions_minutes.py --usage-csv _to_delete\actions\usage.csv

WHAT COUNTS (40b): the free plan's 2,000 minutes a month are charged only for
PRIVATE repos. The engine (its ci.yml, Pages) and the hub (Pages) are public,
so their minutes are free; GitHub's detailed usage report for 11-01..11-13
showed 964 gross minutes of which 801 were public. Only the state repo's
workflows (config/STATE_MANIFEST.json private_repo) count, and only they are
modelled here. The public repos come from the run workflow's ENGINE_REPO and
HUB_REPO; a repo in a usage report that is none of the three RAISES.

THE MODEL, per job, because GitHub bills each job rounded UP to a whole
minute (a guard job that exits in seconds bills one):
  - every cron-job.org firing (deploy/state-repo/cron-job-org.json, the plan
    of record) starts a guard job: GUARD_MIN, or 2 when a Monday poll
    inside it runs long (worst);
  - every admitted run is a run job: ceil((SETUP + its run's seconds) / 60).
    Its seconds by mode (RUN_SECONDS, measured from output/nightly_runs.jsonl
    12-01..12-11), plus the advice step's for every mode that prices, READ FROM
    THAT LOG on every call (advice_seconds, H53 F2: the median and the 90th
    percentile of each mode's recent runs, window Mondays' nightlies on their
    own), plus the free agents' actuals pass (40b, ~1 s a night: a handful of
    calls, inside RUN_SECONDS' margin);
  - which runs are admitted comes from scripts/run_guard.py's own functions
    over the season: one nightly a night, the afternoon run the guard picks
    on non-window game days, the Monday pre-tip runs and polls; a poll that
    finds a change starts a refresh (POLL_REFRESHES_PER_MONDAY);
  - WR1 (12-21): a window refresh prices Advice's goals too, so its advice step
    is taken as a window Monday's nightly's (the run that prices every goal);
    Tuesday to Sunday's other firings and Sunday evening's check, and
    CHECK_REFRESH_SHARE of them find a change. An entry's refresh on a Monday
    prices the goals too; it is modelled as any entry's, a few minutes under;
  - phone and desk entries (entry.yml, overrides-push.yml) are one refresh
    run each, ENTRIES_PER_WEEK;
  - H52: the closing run, right after Monday's window closes (the guard's
    "closing" firings, two in its 30 minutes): CLOSING_RUNS_PER_MONDAY run
    jobs -- one when it prices, two when it refuses and is retried. Its
    seconds are the closing step (11-10, 11-17: 32-41 s) plus actuals and the
    hub. The 12:05 AM nightly no longer prices it, a saving inside the
    nightly's own range, not modelled;
  - D7 (12-23): the hub GMs' pricings (ask.yml, one job each,
    GM_PRICINGS_PER_DAY) and the newsletter (newsletter.yml: its firings'
    guards, one draft a window Monday, Nick's approve and the hub's refresh
    after it). Left out: a GM's move checks, trade offers and team statuses
    (moves are off; nothing counts them yet: BUG_HUNT_D's D2).
worst = every run twice as slow, the advice step at its 90th percentile, the
long polls, the busy entry weeks.
--usage-csv calibrates it: the report's state-repo minutes by workflow and
UTC day beside this model's for the same days (tests/test_40b_fa_actuals.py
pins the reader and the model's pieces).
"""

from __future__ import annotations

import argparse
import csv
import json
import math
import re
import statistics
import sys
from datetime import date, datetime, time, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
import run_guard as rg                                   # noqa: E402

WEEKS_PER_MONTH = 4.35
DAYS_PER_MONTH = 30.4
DAYS = ("Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun")
FREE_MINUTES = 2000
DOLLARS_PER_MINUTE = 0.006               # past the free minutes, a Linux minute (Nick's billing page, 12-21)
BUDGET_DOLLARS = 15.0                    # his Actions budget (12-22; was $10): GitHub stops the runs past it

# (typical, worst). Calibrated on the 11-01..11-13 usage report (40b): a
# nightly of 100-115 s billed 3 minutes, an afternoon run of 57-62 s 2, so the
# job's own setup (checkouts, the venv restore, the overlay, the commit and the
# hub push) is 20-58 s.
SETUP_SECONDS = (45, 90)
GUARD_MIN = (1, 1)
POLL_GUARD_MIN = (1, 2)                  # a guard job that also polled Yahoo (Monday)
# H53 F2, recalibrated 12-11 (the reviewer) on December 1-11's BILLED jobs (the API's job times,
# each rounded up as GitHub bills) and output/nightly_runs.jsonl's steps: the nightly run job
# billed 7 min median (1-12, n 47), an afternoon run 4, an entry run 3 (1-5), every guard 1.
RUN_SECONDS = {                          # the python run, without advice (output/nightly_runs.jsonl)
    "nightly": (150, 280),               # 12-01..12-11: total 321 s median (203-549) less advice 173 (112-270)
    "pretip": (45, 90),                  # 11-09: 33-52 s
    "poll": (145, 225),                  # WR1: 12-14's three: 129 s, plus Value to you for one changed roster
                                         # (~15 s a manager in the cloud, VTY1's estimate); worst, all four
    "afternoon": (105, 115),             # 12-01..12-11: total 163 s median (99-179) less advice 58
    "afternoon_unchanged": (30, 60),     # the line came back unchanged: no title odds, no hub
    "refresh": (80, 125),                # 12-01..12-11: total 128 s median (36-196) less advice 49
    "closing": (55, 110),                # H52: the closing step 32-41 s (11-10, 11-17) + actuals + hub
}
CLOSING_RUNS_PER_MONDAY = (1, 2)         # H52: priced at the first firing; worst, refused and retried once
PRICES = {"nightly", "nightly_monday", "pretip", "poll", "afternoon", "refresh"}
RUN_AS = {"nightly_monday": "nightly",   # a window Monday's nightly: its own advice, the nightly's other steps
          "check": "poll"}               # WR1: Tuesday to Sunday's check that found a change
ADVICE_AS = {"poll": "nightly_monday",   # WR1: with every goal priced again (AP1's reprice_goals)
             "check": "refresh"}         # no goals: an entry's refresh
RUN_LOG = "output/nightly_runs.jsonl"    # modules/nightly.py's run record: every run's advice.seconds
ADVICE_DAYS = 21                         # the log's last three weeks: two window Mondays or more, the engine as it is
ADVICE_MIN_RUNS = 3                      # fewer than this in those weeks: the mode's last three, however old
ADVICE_PERCENTILE = 90                   # the worst case's
SHARE_PRICED_AFTERNOON = (0.7, 1.0)      # afternoons whose line changed (tags move most days)
# WR1: between two tag records 12-25 minutes apart, 48% of the time a rostered or listed player's tag had
# moved (27 pairs, 11-04..12-21; the records bunch where news is, so a third is the typical guess). Worst:
# every check that isn't itself blocked by the refresh before it
POLL_REFRESHES_PER_MONDAY = (15, 22)
CHECK_REFRESH_SHARE = (0.75, 1.0)        # WR1: 2-5 hours apart: 33 of 41 pairs had a change
ENTRIES_PER_WEEK = (16, 30)              # 12-01..12-11: 25 entry runs in 11 days (phone + GM); worst once every GM saves
GM_PRICINGS_PER_DAY = (4, 12)            # worst: every manager's three (deploy/gm-worker DAILY_PRICINGS), every day
GM_PRICING_MIN = (1, 3)                  # 12-01..12-11: 1 billed minute each; worst, a plan of several weeks
NEWSLETTER_FIRINGS_PER_WEEK = 6          # cron-job.org's "Newsletter Mon": 18:20 to 20:50 (AN1_RESULT s.4)
NEWSLETTER_DRAFT_MIN = (20, 35)          # newsletter.yml's own note: a draft is 20-35 minutes
NEWSLETTER_COMMAND_MIN = (3, 6)          # Nick's approve (the recap and the log), and a revise at worst
PLAN_SINCE = date(2026, 11, 11)          # task 6f: cron-job.org's plan; before it, GitHub's own crons


def read_log(base=ROOT, path=None) -> list:
    """The run record's rows. Missing RAISES: it is league state (the desk's
    copy comes with state.py pull), and a guess is what H53 F2 was."""
    p = Path(path) if path else base / RUN_LOG
    if not p.is_file():
        raise FileNotFoundError(f"{p} is missing: the advice step's seconds are read from the run record "
                                "(python scripts\\state.py pull, or --log PATH)")
    return [json.loads(x) for x in p.read_text(encoding="utf-8").splitlines() if x.strip()]


def percentile(xs, q: float) -> float:
    """The nearest-rank percentile: a value that happened, never between two."""
    xs = sorted(xs)
    return xs[max(0, math.ceil(q / 100 * len(xs)) - 1)]


def advice_seconds(rows: list) -> dict:
    """H53 F2: {mode: {"seconds": (median, 90th percentile), "runs": how many,
    "from", "to": their days}} for every mode in PRICES, from the run record.

    A run counts when its advice step priced: advice.seconds.total is there and
    the step has no error (12-15's failed ones took 11-19 s and say nothing
    about pricing). A nightly whose advice priced a Monday move is
    "nightly_monday": twice a weekday's work. The runs are the log's last
    ADVICE_DAYS days, or the mode's last ADVICE_MIN_RUNS when those weeks hold
    fewer. A mode the log has never priced RAISES."""
    by = {}
    for r in rows:
        a = r.get("advice") or {}
        secs = (a.get("seconds") or {}).get("total")
        if secs is None or a.get("error"):
            continue
        mode = r["mode"]
        if mode == "nightly" and a.get("horizon") == "Monday move":       # advice_v2.Horizon.label
            mode = "nightly_monday"
        by.setdefault(mode, []).append((date.fromisoformat(r["started_at"][:10]), float(secs)))
    missing = sorted(PRICES - set(by))
    if missing:
        raise ValueError(f"the run record has no priced advice step for: {', '.join(missing)}")
    since = max(date.fromisoformat(r["started_at"][:10]) for r in rows) - timedelta(days=ADVICE_DAYS)
    out = {}
    for mode in sorted(PRICES):
        runs = sorted(by[mode])
        recent = [x for x in runs if x[0] > since]
        use = recent if len(recent) >= ADVICE_MIN_RUNS else runs[-ADVICE_MIN_RUNS:]
        xs = [s for _d, s in use]
        out[mode] = {"seconds": (statistics.median(xs), percentile(xs, ADVICE_PERCENTILE)), "runs": len(use),
                     "from": use[0][0].isoformat(), "to": use[-1][0].isoformat()}
    return out


def run_job_minutes(mode: str, case: int, advice: dict) -> int:
    """One run job, billed: ceil((setup + run [+ advice]) / 60), at least 1.
    advice: advice_seconds' answer."""
    secs = SETUP_SECONDS[case] + RUN_SECONDS[RUN_AS.get(mode, mode)][case]
    if RUN_AS.get(mode, mode) in PRICES:
        secs += advice[ADVICE_AS.get(mode, mode)]["seconds"][case]
    return max(1, math.ceil(secs / 60))


def _field(spec: str, lo: int, hi: int) -> set:
    out = set()
    for part in spec.split(","):
        step = 1
        if "/" in part:
            part, st = part.split("/")
            step = int(st)
        if part == "*":
            a, b = lo, hi
        elif "-" in part:
            a, b = (int(x) for x in part.split("-"))
        else:
            a = b = int(part)
        out.update(range(a, b + 1, step))
    return out


def cron_per_week(expr: str) -> int:
    """Firings of a 5-field UTC cron (minute hour * * dow) in one week."""
    m, h, dom, mon, dow = expr.split()
    if dom != "*" or mon != "*":
        raise ValueError(f"{expr!r}: only minute, hour and day-of-week fields are modelled")
    days = _field(dow.replace("7", "0"), 0, 6)
    return len(_field(m, 0, 59)) * len(_field(h, 0, 23)) * len(days)


def github_crons(base=ROOT) -> dict:
    out = {}
    for p in sorted((base / "deploy/state-repo/.github/workflows").glob("*.yml")):
        crons = re.findall(r"-\s*cron:\s*'([^']+)'", p.read_text(encoding="utf-8"))
        if crons:
            out[p.name] = sum(cron_per_week(c) for c in crons)
    return out


def cron_job_org(base=ROOT) -> dict:
    """{job name: firings per week}, from the plan."""
    plan = json.loads((base / "deploy/state-repo/cron-job-org.json").read_text(encoding="utf-8"))
    out = {}
    for j in plan["jobs"]:
        per_day = len(j["times"]) if "times" in j else (
            (datetime.strptime(j["to"], "%H:%M") - datetime.strptime(j["from"], "%H:%M")).seconds
            // 60 // int(j["every_minutes"]) + 1)
        out[j["name"]] = per_day * len(j["days"])
    return out


def job(base, name: str) -> dict:
    plan = json.loads((base / "deploy/state-repo/cron-job-org.json").read_text(encoding="utf-8"))
    return next(j for j in plan["jobs"] if j["name"] == name)


AFTERNOON_JOBS = ("Afternoon tags", "Sunday evening", "Last check", "Last check weekend")
_NO_STATE = Path(__file__).resolve().parent / "__no_state__"     # never created: no closing lines on file


def season_counts(start: date, base=ROOT) -> dict:
    """What the guard admits on every day from `start` to the season's end."""
    tz = rg.league_zone(base)
    weeks = json.loads((base / "config/SCHEDULE.json").read_text(encoding="utf-8"))["weeks"]
    end = date.fromisoformat(str(weeks[-1]["end_date"])[:10])
    pre = job(base, "Pre-tip")
    t0, t1 = (datetime.strptime(pre[k], "%H:%M").time() for k in ("from", "to"))
    step = timedelta(minutes=int(pre["every_minutes"]))
    afternoon, skipped, polls, pretips, mondays, game_days = 0, [], 0, 0, 0, 0
    closing_firings, closing_mondays, checks = 0, 0, 0
    d = start
    while d <= end:
        checks += sum(1 for name, t in firings_on(base, d, tz) if name in AFTERNOON_JOBS
                      and rg.afternoon_decision(t.astimezone(timezone.utc), base, base)[0] == "poll")
        plan = rg.afternoon_plan(base, d, tz, base)
        if plan["first_tip"] is not None:
            game_days += 1
            if plan["firing"]:
                afternoon += 1
            else:
                skipped.append(plan["why"])
        if d.weekday() == 0 and d in rg.window_days(base):
            mondays += 1
            t = datetime.combine(d, t0, tzinfo=tz)
            closings = 0
            while t <= datetime.combine(d, t1, tzinfo=tz):
                # the state dir is an empty folder: no week's closing line is on file
                # yet, so the guard's "closing" firings show (H52)
                kind, _ = rg.monday_decision(t.astimezone(timezone.utc), base, _NO_STATE)
                polls += kind == "poll"
                pretips += kind == "pretip"
                closings += kind == "closing"
                t += step
            closing_firings += closings
            closing_mondays += closings > 0
        d += timedelta(days=1)
    n_weeks = ((end - start).days + 1) / 7
    return {"from": start.isoformat(), "to": end.isoformat(), "weeks": round(n_weeks, 2),
            "non_window_game_days": game_days, "afternoon_runs": afternoon, "afternoon_skipped": skipped,
            "coverage": round(afternoon / game_days, 3) if game_days else None,
            "window_mondays": mondays, "polls": polls, "pretip_runs": pretips,
            "polls_per_monday": round(polls / mondays, 2) if mondays else 0.0, "checks": checks,
            "closing_firings": closing_firings, "closing_mondays": closing_mondays}


def estimate(start: date, base=ROOT, log=None) -> dict:
    """The state repo's billed minutes in a month, (typical, worst), by
    workflow, from the plan of record, the guard's admissions over the rest of
    the season and the run record's advice seconds (log: its path)."""
    advice = advice_seconds(read_log(base, log))
    sc = season_counts(start, base)
    cjo = cron_job_org(base)
    month = lambda per_week: per_week * WEEKS_PER_MONTH            # noqa: E731
    aft_runs = month(sc["afternoon_runs"] / sc["weeks"])
    checks = month(sc["checks"] / sc["weeks"])
    aft_firings = month(sum(cjo[j] for j in AFTERNOON_JOBS))
    mondays = month(sc["window_mondays"] / sc["weeks"])
    polls = sc["polls_per_monday"] * mondays
    pretips = month(sc["pretip_runs"] / sc["weeks"])
    closing_mondays = month(sc["closing_mondays"] / sc["weeks"])
    rows = []
    for i, case in enumerate(("typical", "worst")):
        share = SHARE_PRICED_AFTERNOON[i]
        other_pretip_firings = month(cjo["Pre-tip"]) - polls
        r = {
            "nightly.yml": (month(cjo["Nightly"]) * GUARD_MIN[i]
                            + (DAYS_PER_MONTH - mondays) * run_job_minutes("nightly", i, advice)
                            + mondays * run_job_minutes("nightly_monday", i, advice)),
            "pretip.yml": (other_pretip_firings * GUARD_MIN[i] + polls * POLL_GUARD_MIN[i]
                           + pretips * run_job_minutes("pretip", i, advice)
                           + mondays * POLL_REFRESHES_PER_MONDAY[i] * run_job_minutes("poll", i, advice)
                           + closing_mondays * CLOSING_RUNS_PER_MONDAY[i] * run_job_minutes("closing", i, advice)),
            "afternoon.yml": ((aft_firings - checks) * GUARD_MIN[i] + checks * POLL_GUARD_MIN[i]
                              + checks * CHECK_REFRESH_SHARE[i] * run_job_minutes("check", i, advice)
                              + aft_runs * (share * run_job_minutes("afternoon", i, advice)
                                            + (1 - share) * run_job_minutes("afternoon_unchanged", i, advice))),
            "entry.yml + overrides-push.yml": month(ENTRIES_PER_WEEK[i]) * run_job_minutes("refresh", i, advice),
            "ask.yml (GM pricings)": DAYS_PER_MONTH * GM_PRICINGS_PER_DAY[i] * GM_PRICING_MIN[i],
            "newsletter.yml": (month(NEWSLETTER_FIRINGS_PER_WEEK) * GUARD_MIN[i]
                               + mondays * (NEWSLETTER_DRAFT_MIN[i] + NEWSLETTER_COMMAND_MIN[i]
                                            + run_job_minutes("refresh", i, advice))),
        }
        total = sum(r.values())
        rows.append({"case": case, "by_workflow": {k: round(v) for k, v in r.items()}, "total": round(total),
                     "share_of_free": round(total / FREE_MINUTES, 3),
                     "dollars": round(max(0.0, total - FREE_MINUTES) * DOLLARS_PER_MINUTE, 2)})
    return {"counts": sc, "github_crons_per_week": github_crons(base), "cron_job_org_per_week": cjo,
            "run_job_minutes": {m: [run_job_minutes(m, 0, advice), run_job_minutes(m, 1, advice)]
                                for m in (*RUN_SECONDS, *RUN_AS)},
            "advice_seconds": advice,
            "estimates": rows}


# =============================================================================
# a day at a time (the calibration against GitHub's usage report)
# =============================================================================

def firings_on(base, d: date, tz: ZoneInfo) -> list:
    """[(job name, aware LA datetime)] for every cron-job.org firing on LA day d."""
    plan = json.loads((base / "deploy/state-repo/cron-job-org.json").read_text(encoding="utf-8"))
    out = []
    for j in plan["jobs"]:
        if DAYS[d.weekday()] not in j["days"]:
            continue
        if "times" in j:
            ts = [datetime.strptime(t, "%H:%M").time() for t in j["times"]]
        else:
            t = datetime.combine(d, datetime.strptime(j["from"], "%H:%M").time())
            t1 = datetime.combine(d, datetime.strptime(j["to"], "%H:%M").time())
            ts = []
            while t <= t1:
                ts.append(t.time())
                t += timedelta(minutes=int(j["every_minutes"]))
        out += [(j["name"], datetime.combine(d, t, tzinfo=tz)) for t in ts]
    return out


WORKFLOW = {"Nightly": "nightly.yml", "Pre-tip": "pretip.yml", "Afternoon tags": "afternoon.yml",
            "Sunday evening": "afternoon.yml", "Last check": "afternoon.yml", "Last check weekend": "afternoon.yml"}


def day_model(utc_day: date, advice: dict, base=ROOT, case: int = 0) -> dict:
    """{workflow: billed minutes} the plan predicts for one UTC day (the
    usage report's day), entries excluded (they follow Nick's entries, not a
    clock). Expected values: a priced share of afternoons, a Monday's poll
    refreshes spread over its polls."""
    tz, mondays = rg.league_zone(base), set(rg.window_days(base))
    out = {}
    for d in (utc_day - timedelta(days=1), utc_day, utc_day + timedelta(days=1)):
        fs = firings_on(base, d, tz)
        firsts = {}
        mon = [t for n, t in fs if n == "Pre-tip"]
        kinds = {t: rg.monday_decision(t.astimezone(timezone.utc), base, base)[0] for t in mon} \
            if mon and d in mondays else {}
        first_closing = min((t for t, k in kinds.items() if k == "closing"), default=None)
        n_polls = sum(1 for k in kinds.values() if k == "poll")
        for name, t in fs:
            if t.astimezone(timezone.utc).date() != utc_day:
                continue
            wf = WORKFLOW[name]
            m = 0.0
            if name == "Nightly":
                m += GUARD_MIN[case]
                if name not in firsts:                       # the guard admits the night's first firing
                    firsts[name] = t
                    m += run_job_minutes("nightly_monday" if d in mondays else "nightly", case, advice)
            elif name in AFTERNOON_JOBS:
                kind = rg.afternoon_decision(t.astimezone(timezone.utc), base, base)[0]
                if kind == "poll":                           # WR1: a check
                    m += POLL_GUARD_MIN[case] + CHECK_REFRESH_SHARE[case] * run_job_minutes("check", case, advice)
                else:
                    m += GUARD_MIN[case]
                if kind == "afternoon":
                    sh = SHARE_PRICED_AFTERNOON[case]
                    m += sh * run_job_minutes("afternoon", case, advice) + (1 - sh) * run_job_minutes(
                        "afternoon_unchanged", case, advice)
            else:
                kind = kinds.get(t)
                if kind == "poll":
                    m += POLL_GUARD_MIN[case] + (POLL_REFRESHES_PER_MONDAY[case] / n_polls) * run_job_minutes(
                        "poll", case, advice)
                else:
                    m += GUARD_MIN[case]
                    if kind == "pretip":
                        m += run_job_minutes("pretip", case, advice)
                    elif kind == "closing" and t == first_closing:     # H52: the first prices it
                        m += run_job_minutes("closing", case, advice)
            out[wf] = out.get(wf, 0.0) + m
    return out


# =============================================================================
# GitHub's detailed usage report
# =============================================================================

def repos(base=ROOT) -> dict:
    """{"counted": the private state repo, "free": the public repos} -- names
    without the owner, as the usage report writes them."""
    man = json.loads((base / "config/STATE_MANIFEST.json").read_text(encoding="utf-8"))
    run = (base / "deploy/state-repo/.github/workflows/run.yml").read_text(encoding="utf-8")
    pub = re.findall(r"^\s*(?:ENGINE_REPO|HUB_REPO):\s*(\S+)\s*$", run, flags=re.M)
    if len(pub) != 2:
        raise ValueError("run.yml must name ENGINE_REPO and HUB_REPO (the public repos)")
    return {"counted": man["private_repo"].split("/")[-1], "free": sorted(r.split("/")[-1] for r in pub)}


def read_usage(path, base=ROOT) -> dict:
    """GitHub's detailed usage report (CSV): Actions minutes by repo, workflow
    and day, each row marked counted (the private state repo) or free (a
    public repo). A repo that is neither RAISES; rows that are not Actions
    minutes (storage) are counted aside."""
    rp = repos(base)
    rows, other = [], 0
    with open(path, encoding="utf-8-sig", newline="") as f:
        for r in csv.DictReader(f):
            if r.get("product") != "actions" or r.get("unit_type") != "minutes":
                other += 1
                continue
            repo = r["repository"]
            if repo == rp["counted"]:
                counted = True
            elif repo in rp["free"]:
                counted = False
            else:
                raise ValueError(f"{path}: repository {repo!r} is neither the state repo ({rp['counted']}) nor "
                                 f"a public one ({', '.join(rp['free'])}): add it before counting")
            rows.append({"date": date.fromisoformat(r["date"]), "repo": repo,
                         "workflow": r["workflow_path"].split("/")[-1], "minutes": float(r["quantity"]),
                         "counted": counted})
    if not rows:
        raise ValueError(f"{path}: no Actions minutes rows")
    return {"rows": rows, "other_rows": other, "repos": rp}


def usage_summary(u: dict) -> dict:
    by = {}
    for r in u["rows"]:
        k = (r["repo"], r["workflow"], r["counted"])
        by[k] = by.get(k, 0.0) + r["minutes"]
    days = sorted({r["date"] for r in u["rows"]})
    return {"from": days[0].isoformat(), "to": days[-1].isoformat(),
            "by_workflow": [{"repo": k[0], "workflow": k[1], "counted": k[2], "minutes": round(v)}
                            for k, v in sorted(by.items(), key=lambda kv: (not kv[0][2], -kv[1]))],
            "counted": round(sum(r["minutes"] for r in u["rows"] if r["counted"])),
            "free": round(sum(r["minutes"] for r in u["rows"] if not r["counted"]))}


def calibrate(u: dict, base=ROOT, log=None) -> list:
    """The state repo's minutes by UTC day and workflow, beside day_model's
    for the same day (typical). Days before PLAN_SINCE ran on another plan."""
    act = {}
    for r in u["rows"]:
        if r["counted"]:
            act.setdefault(r["date"], {})
            act[r["date"]][r["workflow"]] = act[r["date"]].get(r["workflow"], 0.0) + r["minutes"]
    out, advice = [], advice_seconds(read_log(base, log))
    for d in sorted(act):
        model = day_model(d, advice, base)
        for wf in sorted(set(act[d]) | set(model)):
            out.append({"date": d.isoformat(), "workflow": wf, "actual": round(act[d].get(wf, 0.0)),
                        "model": None if wf not in WORKFLOW.values() else round(model.get(wf, 0.0), 1),
                        "plan_in_force": d >= PLAN_SINCE})
    return out


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Actions minutes a month: the private state repo's, recomputed")
    ap.add_argument("--from", dest="start", help="YYYY-MM-DD (default: today)")
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--log", help=f"the run record the advice seconds are read from (default: {RUN_LOG})")
    ap.add_argument("--usage-csv", help="GitHub's detailed usage report (CSV): minutes by repo and "
                                        "workflow, counted vs free, and the calibration by day")
    a = ap.parse_args(argv)
    if a.usage_csv:
        u = read_usage(a.usage_csv)
        sm = usage_summary(u)
        cal = calibrate(u, log=a.log)
        if a.json:
            print(json.dumps({"summary": sm, "calibration": cal}, indent=1))
            return 0
        print(f"usage report {sm['from']} to {sm['to']}: {sm['counted'] + sm['free']} minutes; "
              f"COUNTED {sm['counted']} (the private {u['repos']['counted']}), free {sm['free']} "
              f"(public: {', '.join(u['repos']['free'])})")
        for r in sm["by_workflow"]:
            print(f"  {'counted' if r['counted'] else 'free   '}  {r['repo']:28s} {r['workflow']:28s} {r['minutes']:6d}")
        if u["other_rows"]:
            print(f"  ({u['other_rows']} non-minute rows, e.g. storage, not counted here)")
        print("\nthe state repo by UTC day, the report beside the model (typical; entries are not modelled by day):")
        for c in cal:
            m = "-" if c["model"] is None else f"{c['model']:.1f}"
            print(f"  {c['date']}  {c['workflow']:22s} actual {c['actual']:4d}  model {m:>6s}"
                  + ("" if c["plan_in_force"] else "   (before 11-11: GitHub's own crons, another plan)"))
        return 0
    start = date.fromisoformat(a.start) if a.start else datetime.now(ZoneInfo("America/Los_Angeles")).date()
    e = estimate(start, log=a.log)
    if a.json:
        print(json.dumps(e, indent=1))
        return 0
    c = e["counts"]
    print(f"season {c['from']} to {c['to']} ({c['weeks']} weeks); counted: the private state repo only "
          "(public repos are free)")
    print(f"GitHub's own crons, firings a week: {e['github_crons_per_week']}")
    print(f"cron-job.org, firings a week: {e['cron_job_org_per_week']}")
    print(f"afternoon: {c['afternoon_runs']} of {c['non_window_game_days']} non-window game days run "
          f"({c['coverage']:.1%}), {c['checks']} checks; Mondays: {c['window_mondays']}, {c['polls']} polls, "
          f"{c['pretip_runs']} pre-tip runs")
    print(f"the advice step's seconds (median, {ADVICE_PERCENTILE}th percentile) from the run record: "
          + ", ".join(f"{m} {v['seconds'][0]:.0f}/{v['seconds'][1]:.0f} ({v['runs']} runs since {v['from'][5:]})"
                      for m, v in e["advice_seconds"].items()))
    print("run job, billed minutes (typical, worst): "
          + ", ".join(f"{m} {v[0]}/{v[1]}" for m, v in e["run_job_minutes"].items()))
    for r in e["estimates"]:
        print(f"\n{r['case']}, a month:")
        for k, v in r["by_workflow"].items():
            print(f"  {k:34s} {v:6d}")
        print(f"  {'TOTAL':34s} {r['total']:6d}   ({r['share_of_free']:.0%} of the free {FREE_MINUTES}; "
              f"${r['dollars']:.2f} of the ${BUDGET_DOLLARS:.0f} budget"
              + (": OVER IT, and GitHub would stop every run" if r["dollars"] > BUDGET_DOLLARS else "") + ")")
    return 0


if __name__ == "__main__":
    sys.exit(main())
