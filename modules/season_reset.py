"""
season_reset.py -- the season reset (task 19c) as one ordered, resumable
procedure. Built 12-08 and dry-run on a copy; it runs for real after the
season ends in April (Nick, 12-08: "build it this week, dry-run on a copy").

    python scripts/season_reset.py --dry-run --root _to_delete/19c/copy
    python scripts/season_reset.py --real
    python scripts/season_reset.py --real --confirm cup_winner=Hayden
    python scripts/season_reset.py --real --status

THE STEPS (STEPS below, in order; each one's reads, writes, network, cloud and
check are on the Step itself and printed by --plan):

  preflight .. cloud_paused .. season_over .. outcomes      the season is over and its results are known
  rollup_history .. leaguehistory                           the season into the permanent history
  archive .. reset_files                                    every state file archived, then reset or moved
  next_config .. post_reset_checks                          next season's config; nothing week-keyed left
  draft_shape .. draft_order                                2027-28's draft (10 live rounds, the 10th with 3)
  nba_seasons_fetch .. age_curve_refit .. gates             the ratings refit (4A4_RESULT s.10)
  round_values .. grades .. draft_ovr                       DRAFT_ROUND_VALUES / GRADES / DRAFT_OVR rebuilt
  yahoo_league_key .. nba_drafts_fetch .. schedule ..       the summer's steps, each when its input exists
    nba_window .. fantasy_calendar .. durability_snapshot ..
    draft_pull .. grades_kept .. keepability_refit
  cloud_resume                                              the hub's season switch: the first nightly

A step is one of four kinds: "check" (reads and checks), "auto" (does the
work), "gate" (needs Nick's answer: --confirm KEY=VALUE, kept in the run's
decisions.json) and "nick" (needs Nick's command, usually the network; the
step finds its output when it exists, so it completes on its own after it).
A step that cannot run yet STOPS with its reason and the commands: never
skipped silently. Each step names the steps it needs; a stopped step holds
only the steps that need it, so the summer's steps wait independently.

THE STEP LOG: <root>/archive/reset_<season>/log.json (archive/ is state: the
log rides with state.py push). A done step is never run again; a stopped or
failed one runs again on the next invocation (resume). Each step's output is
kept beside the log (NN_<step>.txt).

THE REAL FOLDER: --real runs only on this engine folder, and nothing but
--real may touch it. --dry-run needs --root, refuses this folder, and runs
every step in a child process whose writes into this folder RAISE
(RealFolderRefused) and whose reads of this folder's data (not code) are
listed in the step's result. In that child every modules.* and scripts/*
module sees its __file__ under the copy, so data_loader reads the copy's
league_config.json and each script's PROJECT_ROOT is the copy.

THE DRY RUN'S SEASON END (--synthesize-end, a copy only): the weeks not yet
played get seeded synthetic scores (each manager's mean so far, +-12%), the
playoff and Cup matchups seeded by the engine's own rules (standings_order;
Cup seeds by points weeks 1-21), and LEAGUEHISTORY's current-season columns
made to match. Marked "synthetic" in the copy's log. Never the real folder.
"""

from __future__ import annotations

import builtins
import importlib
import importlib.abc
import importlib.machinery
import importlib.util
import io
import json
import os
import re
import shutil
import subprocess
import sys
import time
import traceback
from dataclasses import dataclass, field
from datetime import date, datetime
from pathlib import Path
from typing import Callable, Dict, List, Optional, Tuple

REAL_ROOT = Path(__file__).resolve().parent.parent
SCHEMA = 1
CODE_DIRS = ("modules", "scripts", "templates", "tests", "docs", "design", "deploy", "assets/fonts")
CODE_SUFFIXES = (".py", ".pyc", ".md", ".css", ".js", ".woff2", ".ttf", ".txt")


class ResetError(RuntimeError):
    """The reset refused: nothing in this step was written."""


class RealFolderRefused(ResetError):
    """A dry run tried to write the real folder, or the real folder was named without --real."""


class StepStopped(Exception):
    """The step can't run yet: its reason, Nick's commands, and the --confirm that answers it."""

    def __init__(self, reason: str, commands: Optional[List[str]] = None, confirm: Optional[str] = None,
                 when: Optional[str] = None):
        super().__init__(reason)
        self.reason, self.commands, self.confirm, self.when = reason, list(commands or []), confirm, when


class Rehearsed(Exception):
    """Dry run only: the step ran on what the copy holds, but April's input isn't there yet."""

    def __init__(self, reason: str, detail: dict):
        super().__init__(reason)
        self.reason, self.detail = reason, detail


# =============================================================================
# seasons
# =============================================================================

def _season_parts(season: str) -> int:
    m = re.fullmatch(r"(\d{4})-(\d{2})", str(season or ""))
    if not m or (int(m.group(1)) + 1) % 100 != int(m.group(2)):
        raise ResetError(f"{season!r} is not a season label like 2026-27")
    return int(m.group(1))


def next_season(season: str) -> str:
    y = _season_parts(season) + 1
    return f"{y}-{(y + 1) % 100:02d}"


def prior_season(season: str) -> str:
    y = _season_parts(season) - 1
    return f"{y}-{(y + 1) % 100:02d}"


def long_label(season: str) -> str:
    y = _season_parts(season)
    return f"{y}-{y + 1}"


def draft_year(season: str) -> str:
    """The draft held for `season` is in its first calendar year: 2027-28's is "2027"."""
    return str(_season_parts(season))


# =============================================================================
# roots and modes
# =============================================================================

def _under(p: Path, top: Path) -> bool:
    try:
        p.relative_to(top)
        return True
    except ValueError:
        return False


def resolve_mode(root, *, real: bool, dry_run: bool) -> Tuple[Path, str]:
    """(root, "real" | "dry"). Only --real touches this engine folder, and --real touches nothing else."""
    if real and dry_run:
        raise ResetError("--real and --dry-run together: pick one")
    if real:
        r = Path(root).resolve() if root else REAL_ROOT
        if r != REAL_ROOT:
            raise ResetError(f"--real runs only on this engine folder ({REAL_ROOT}), not {r}")
        return r, "real"
    if not dry_run:
        raise ResetError("say --dry-run --root <a copy>, or --real for this folder (after the season, in April)")
    if not root:
        raise ResetError("--dry-run needs --root <a copy> (e.g. _to_delete/19c/copy)")
    r = Path(root).resolve()
    if r == REAL_ROOT or _under(REAL_ROOT, r):
        raise RealFolderRefused(f"--dry-run refuses the real folder {r}: the dry run writes only a copy "
                                "(--real is the only way to run on this folder)")
    if not (r / "config" / "league_config.json").is_file():
        raise ResetError(f"{r} is not a copy: it has no config/league_config.json (make one with --make-copy)")
    return r, "dry"


# =============================================================================
# the step log and Nick's answers
# =============================================================================

def log_dir(root, season: str) -> Path:
    return Path(root) / "archive" / f"reset_{season}"


def _read_json(p: Path, default=None):
    if not p.is_file():
        return default
    return json.loads(p.read_text(encoding="utf-8"))


def _write_json(p: Path, obj) -> None:
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_name(p.name + ".tmp")
    with open(tmp, "w", encoding="utf-8", newline="\n") as f:
        f.write(json.dumps(obj, indent=1, ensure_ascii=False) + "\n")
    os.replace(tmp, p)


def config_of(root) -> dict:
    return json.loads((Path(root) / "config" / "league_config.json").read_text(encoding="utf-8"))


def closing_season(root) -> str:
    """The season this reset closes: the config's, or -- once next_config has
    moved the config on -- the prior season whose reset log is still open."""
    cur = config_of(root)["season"]["current"]
    prev = prior_season(cur)
    lg = _read_json(log_dir(root, prev) / "log.json")
    if lg is not None and not lg.get("complete"):
        return prev
    return cur


def read_log(root, season: str) -> dict:
    return _read_json(log_dir(root, season) / "log.json",
                      {"schema": SCHEMA, "season": season, "steps": {}, "complete": False})


def decisions(root, season: str) -> dict:
    return _read_json(log_dir(root, season) / "decisions.json", {})


def confirm(root, season: str, key: str, value) -> dict:
    """Record one of Nick's answers (--confirm KEY[=VALUE]) in decisions.json."""
    if key not in GATE_KEYS:
        raise ResetError(f"--confirm {key}: not a question the reset asks ({', '.join(sorted(GATE_KEYS))})")
    d = decisions(root, season)
    d[key] = {"value": value, "at": datetime.now().astimezone().isoformat(timespec="seconds")}
    _write_json(log_dir(root, season) / "decisions.json", d)
    return d


def answer(ctx: "Ctx", key: str):
    e = ctx.decisions.get(key)
    return None if e is None else e.get("value")


# =============================================================================
# league_config.json: targeted text edits (the file is hand-formatted)
# =============================================================================

class _Spans:
    """Every JSON value's (start, end) in the text, keyed by its path; for an
    object also where its members end (to add a key)."""

    def __init__(self, text: str):
        self.t, self.i, self.spans, self.last_member = text, 0, {}, {}
        self._value(())
        self._ws()
        if self.i != len(text):
            raise ResetError("league_config.json: trailing text after the JSON value")

    def _ws(self):
        while self.i < len(self.t) and self.t[self.i] in " \t\r\n":
            self.i += 1

    def _string(self) -> str:
        j = self.i + 1
        while self.t[j] != '"':
            j += 2 if self.t[j] == "\\" else 1
        s = json.loads(self.t[self.i:j + 1])
        self.i = j + 1
        return s

    def _value(self, path):
        self._ws()
        start, c = self.i, self.t[self.i]
        if c == "{":
            self.i += 1
            self._ws()
            if self.t[self.i] == "}":
                self.i += 1
            else:
                while True:
                    self._ws()
                    key = self._string()
                    self._ws()
                    assert self.t[self.i] == ":"
                    self.i += 1
                    self._value(path + (key,))
                    self.last_member[path] = (self.spans[path + (key,)][1], key)
                    self._ws()
                    if self.t[self.i] == ",":
                        self.i += 1
                        continue
                    assert self.t[self.i] == "}"
                    self.i += 1
                    break
        elif c == "[":
            self.i += 1
            self._ws()
            n = 0
            if self.t[self.i] == "]":
                self.i += 1
            else:
                while True:
                    self._value(path + (n,))
                    n += 1
                    self._ws()
                    if self.t[self.i] == ",":
                        self.i += 1
                        continue
                    assert self.t[self.i] == "]"
                    self.i += 1
                    break
        elif c == '"':
            self._string()
        else:
            m = re.compile(r"-?\d+(\.\d+)?([eE][-+]?\d+)?|true|false|null").match(self.t, self.i)
            if not m:
                raise ResetError(f"league_config.json: cannot read a value at character {self.i}")
            self.i = m.end()
        self.spans[path] = (start, self.i)


def _apply(obj, path, value, add: bool):
    node = obj
    for k in path[:-1]:
        node = node[k]
    if add and path[-1] in node:
        raise ResetError(f"league_config.json {'.'.join(map(str, path))} already exists")
    if not add and path[-1] not in node:
        raise ResetError(f"league_config.json {'.'.join(map(str, path))} is missing: never defaulted")
    node[path[-1]] = value


def edit_config_text(text: str, sets: Dict[tuple, object] = None, adds: Dict[tuple, object] = None) -> str:
    """The config's text with `sets` (existing keys, scalar values) replaced and
    `adds` (new keys) inserted, every other byte unchanged. The result is
    checked: it parses to exactly the old config with these changes."""
    sets, adds = dict(sets or {}), dict(adds or {})
    want = json.loads(text)
    for p, v in sets.items():
        if isinstance(v, (dict, list)):
            raise ResetError(f"set {'.'.join(map(str, p))}: one scalar at a time (the file is hand-formatted)")
        _apply(want, p, v, add=False)
    for p, v in adds.items():
        _apply(want, p, v, add=True)
    edits = []                                              # (start, end, new text)
    sp = _Spans(text)
    for p, v in sets.items():
        a, b = sp.spans[p]
        edits.append((a, b, json.dumps(v, ensure_ascii=False)))
    for p, v in adds.items():
        parent = p[:-1]
        if parent not in sp.last_member:
            raise ResetError(f"add {'.'.join(map(str, p))}: its parent is not a non-empty object")
        end, last_key = sp.last_member[parent]
        ka = sp.spans[parent + (last_key,)][0]
        line_start = text.rfind("\n", 0, ka) + 1
        key_at = text.rfind('"' + last_key.replace('"', '\\"') + '"', line_start, ka)
        indent = text[line_start:key_at] if key_at >= line_start and not text[line_start:key_at].strip() else " " * 4
        edits.append((end, end, ",\n" + indent + json.dumps(p[-1]) + ": " + json.dumps(v, ensure_ascii=False)))
    out = text
    for a, b, s in sorted(edits, key=lambda e: (e[0], e[1]), reverse=True):
        out = out[:a] + s + out[b:]
    if json.loads(out) != want:
        raise ResetError("league_config.json: the edited text does not parse to the intended config")
    return out


def write_config(root, sets=None, adds=None) -> dict:
    p = Path(root) / "config" / "league_config.json"
    with open(p, encoding="utf-8", newline="") as f:
        text = f.read()
    new = edit_config_text(text, sets, adds)
    if new != text:
        with open(p, "w", encoding="utf-8", newline="") as f:
            f.write(new)
    return {"changed": [".".join(map(str, k)) for k in list((sets or {})) + list((adds or {}))]}


# =============================================================================
# the child process: the copy's view of the engine, and the real-folder guard
# =============================================================================

class _RebaseLoader(importlib.abc.Loader):
    def __init__(self, inner, real: Path, root: Path):
        self.inner, self.real, self.root = inner, real, root

    def create_module(self, spec):
        return None

    def exec_module(self, module):
        f = getattr(module, "__file__", None)
        if f and _under(Path(f).resolve(), self.real):
            module.__file__ = str(self.root / Path(f).resolve().relative_to(self.real))
        self.inner.exec_module(module)


class _RebaseFinder(importlib.abc.MetaPathFinder):
    """modules.* found where they are, but each one's __file__ under the copy:
    every Path(__file__)-relative data path (data_loader's config, ratings'
    ROOT, draft_values' ROOT ...) reads the copy."""

    def __init__(self, real: Path, root: Path):
        self.real, self.root = real, root

    def find_spec(self, name, path, target=None):
        if not (name == "modules" or name.startswith("modules.")):
            return None
        spec = importlib.machinery.PathFinder.find_spec(name, path)
        if spec is not None and spec.loader is not None and spec.origin:
            spec.loader = _RebaseLoader(spec.loader, self.real, self.root)
        return spec


class Guard:
    """In a dry run's child: a write into the real folder (outside the copy)
    raises RealFolderRefused; a read of the real folder's data is listed."""

    def __init__(self, real: Path, root: Path):
        self.real, self.root, self.reads = real, root, set()
        self._orig = {}

    def _abs(self, p) -> Optional[Path]:
        if isinstance(p, int):
            return None
        try:
            return Path(os.path.abspath(os.fsdecode(p)))
        except TypeError:
            return None

    def check_write(self, p) -> None:
        a = self._abs(p)
        if a is not None and _under(a, self.real) and not _under(a, self.root):
            raise RealFolderRefused(f"a dry run tried to write the real folder: {a}")

    def note_read(self, p) -> None:
        a = self._abs(p)
        if a is None or not _under(a, self.real) or _under(a, self.root):
            return
        rel = a.relative_to(self.real).as_posix()
        if rel.startswith(CODE_DIRS) or a.suffix in (".py", ".pyc") or "__pycache__" in rel:
            return
        self.reads.add(rel)

    def install(self) -> None:
        g = self
        o_open = builtins.open
        self._orig["open"] = o_open

        def g_open(file, mode="r", *a, **k):
            if not isinstance(file, int):
                if any(c in mode for c in "wax+"):
                    g.check_write(file)
                else:
                    g.note_read(file)
            return o_open(file, mode, *a, **k)

        builtins.open = g_open
        io.open = g_open

        def wrap(mod, name, nargs):
            f = getattr(mod, name)

            def w(*a, **k):
                for x in a[:nargs]:
                    g.check_write(x)
                for key in ("dst", "path", "name"):
                    if key in k:
                        g.check_write(k[key])
                return f(*a, **k)
            setattr(mod, name, w)

        for name, n in (("replace", 2), ("rename", 2), ("remove", 1), ("unlink", 1), ("rmdir", 1),
                        ("mkdir", 1), ("utime", 1), ("truncate", 1)):
            wrap(os, name, n)
        for name, n in (("copy2", 2), ("copyfile", 2), ("copy", 2), ("move", 2), ("rmtree", 1), ("copytree", 2)):
            wrap(shutil, name, n)


def bind(root: Path, mode: str) -> Optional[Guard]:
    """Set up a step's child process for `root`."""
    for p in (str(REAL_ROOT / "scripts"), str(REAL_ROOT)):
        if p not in sys.path:
            sys.path.insert(0, p)
    if mode == "real":
        return None
    for name in [n for n in sys.modules if n == "modules" or n.startswith("modules.")]:
        del sys.modules[name]
    sys.meta_path.insert(0, _RebaseFinder(REAL_ROOT, root))
    g = Guard(REAL_ROOT, root)
    g.install()
    return g


def load_script(name: str, root: Path):
    """scripts/<name>.py as a module whose __file__ (so its PROJECT_ROOT) is under `root`."""
    real = REAL_ROOT / "scripts" / f"{name}.py"
    spec = importlib.util.spec_from_file_location(f"_reset_{name}", real)
    mod = importlib.util.module_from_spec(spec)
    mod.__file__ = str(Path(root) / "scripts" / f"{name}.py")
    sys.modules[spec.name] = mod
    spec.loader.exec_module(mod)
    return mod


def run_script_main(mod, argv: List[str]) -> int:
    old = sys.argv
    sys.argv = [mod.__file__] + list(argv)
    try:
        rc = mod.main()
    except SystemExit as e:
        rc = e.code if isinstance(e.code, int) else (0 if e.code is None else 1)
    finally:
        sys.argv = old
    return 0 if rc is None else int(rc)


# =============================================================================
# the steps
# =============================================================================

@dataclass
class Ctx:
    root: Path
    mode: str                      # "real" | "dry"
    season: str                    # the season being closed
    today: date
    decisions: dict
    out: Path                      # this run's log dir

    @property
    def cfg(self) -> dict:
        return config_of(self.root)

    @property
    def new(self) -> str:
        return next_season(self.season)

    def p(self, rel: str) -> Path:
        return self.root / rel


@dataclass
class Step:
    name: str
    title: str
    kind: str                       # check | auto | gate | nick
    needs: Tuple[str, ...]
    reads: str
    writes: str
    network: str                    # "" or Nick's command's source
    cloud: str                      # "paused" | "any"
    check: str
    when: str                       # when it can run, in the real year
    fn: Callable = None


STEPS: List[Step] = []
GATE_KEYS = {"cloud_paused", "cup_winner", "leaguehistory", "yahoo_league_key", "gates", "nba_window",
             "keepability_refit", "durability_snapshot", "cloud_resumed"}


def step(name, title, kind, needs=(), *, reads="", writes="", network="", cloud="paused", check="", when=""):
    def deco(fn):
        STEPS.append(Step(name, title, kind, tuple(needs), reads, writes, network, cloud, check, when, fn))
        return fn
    return deco


def by_name(name: str) -> Step:
    for s in STEPS:
        if s.name == name:
            return s
    raise ResetError(f"no step {name!r}")


def _sns(ctx):
    return load_script("start_new_season", ctx.root)


# ---- 1. preflight -----------------------------------------------------------

SECRET_NAMES = ("oauth2.json", "oauth2_backup.json", "private.json", ".dev.vars", "output/hub_salt.json",
                "output/hub_archive/index.json", "config/LEAGUE_LORE.json")


@step("preflight", "the folder, the mode, every state file classified", "check",
      reads="config/league_config.json, config/STATE_MANIFEST.json, every present state path (names only)",
      writes="nothing", check="every manifest file has a reset class (start_new_season.STATE_CLASSES); "
      "a copy holds no secret or lore", when="any time")
def _preflight(ctx: Ctx):
    sns = _sns(ctx)
    from modules import state_manifest as SM
    man = SM.load(ctx.root)
    present = man.present(ctx.root)
    unclassified = sorted(p for p in present if sns.state_class(p) is None)
    if unclassified:
        raise ResetError(f"{len(unclassified)} state file(s) with no reset class (start_new_season."
                         f"STATE_CLASSES): {unclassified[:12]}")
    detail = {"season": ctx.season, "mode": ctx.mode, "state_files": len(present),
              "by_class": {}}
    for p in present:
        c = sns.state_class(p)[0]
        detail["by_class"][c] = detail["by_class"].get(c, 0) + 1
    if ctx.mode == "dry":
        bad = [s for s in SECRET_NAMES if (ctx.root / s).exists()]
        bad += [p for p in present if "lore" in p.lower()]
        if bad:
            raise ResetError(f"the copy holds a secret or lore file: {bad} (make the copy with --make-copy)")
    return detail


# ---- 2. the cloud -------------------------------------------------------------

@step("cloud_paused", "the cloud paused, and state pulled", "gate",
      reads="decisions.json", writes="nothing", cloud="paused",
      check="Nick's confirmation (--confirm cloud_paused)", when="the morning after the Cup final (Mon 04-12)")
def _cloud_paused(ctx: Ctx):
    if ctx.mode == "dry":
        return {"note": "not needed on a copy: the cloud never writes it"}
    if answer(ctx, "cloud_paused") is True:
        return {"confirmed": ctx.decisions["cloud_paused"]["at"]}
    raise StepStopped(
        "the cloud must be paused for the whole reset (STATUS 11-05: between pull and push, cloud paused): "
        "a nightly during it would rewrite the files being archived and reset",
        commands=["cron-job.org: disable every firing (Nightly, Afternoon tags, Pre-tip, Closing)",
                  "GitHub > newsletter-state > Actions: check no run is going",
                  "python scripts\\state.py pull"],
        confirm="cloud_paused")


# ---- 3. the season is over ------------------------------------------------------

@step("season_over", "every week played, and the season's last day passed", "check", ("preflight",),
      reads="config/SCHEDULE.json, config/RECORDS.json", writes="nothing",
      check="every manager has a score in every week 1..total_weeks; today is after the last week's end",
      when="after week 23 (04-11)")
def _season_over(ctx: Ctx):
    sched = _read_json(ctx.p("config/SCHEDULE.json"))
    recs = _read_json(ctx.p("config/RECORDS.json"))
    if str(sched.get("season_year", "")) not in (ctx.season, long_label(ctx.season)):
        raise ResetError(f"config/SCHEDULE.json is season {sched.get('season_year')!r}, not {ctx.season}")
    weeks = sorted(int(w["week"]) for w in sched["weeks"])
    last_end = max(date.fromisoformat(w["end_date"]) for w in sched["weeks"])
    missing = {}
    for m, rows in (recs.get("weekly_scores") or {}).items():
        have = {int(r["week"]) for r in rows}
        gap = [w for w in weeks if w not in have]
        if gap:
            missing[m] = gap
    if not recs.get("weekly_scores"):
        missing["(everyone)"] = weeks
    if missing or ctx.today <= last_end:
        why = []
        if ctx.today <= last_end:
            why.append(f"today {ctx.today} is not after the season's last day {last_end}")
        if missing:
            why.append("weeks with no score: " + "; ".join(f"{m} {v[0]}-{v[-1]} ({len(v)})"
                                                            for m, v in missing.items()))
        raise StepStopped("the season isn't over: " + "; ".join(why), when=f"after {last_end}")
    return {"weeks": len(weeks), "last_day": last_end.isoformat()}


# ---- 4. the three titles and the Cup winner ----------------------------------------

def outcomes_of(season: str, records: dict, schedule: dict) -> dict:
    """The season's three results from the engine's one definition
    (modules/season_outcomes), the Cup derived from weeks 22-23 whatever the
    config has recorded."""
    from unittest import mock
    from modules import season_outcomes as SO
    rows = SO.build_matchups(season, records, schedule)
    standings = SO.build_standings(season, rows)
    with mock.patch.object(SO, "cup_winner", lambda s: None):
        derived_cup = SO.cup_champion(season, rows)
    return {"league_champion": SO.league_champion(standings), "playoff_champion": SO.playoff_champion(standings),
            "cup_champion": derived_cup, "games": len(rows)}


@step("outcomes", "the League Champion, the Playoff Champion and the Cup winner; the Cup winner recorded",
      "gate", ("season_over",),
      reads="config/RECORDS.json, config/SCHEDULE.json, league_config keeper_rules.cup_winners",
      writes="config/league_config.json keeper_rules.cup_winners[<season>]",
      check="the Cup winner from weeks 22-23 equals Nick's answer (--confirm cup_winner=<manager>) and any "
      "value already recorded", when="with season_over")
def _outcomes(ctx: Ctx):
    recs = _read_json(ctx.p("config/RECORDS.json"))
    sched = _read_json(ctx.p("config/SCHEDULE.json"))
    o = outcomes_of(ctx.season, recs, sched)
    if not (o["league_champion"] and o["playoff_champion"] and o["cup_champion"]):
        raise ResetError(f"could not derive every result from the weeks: {o}")
    recorded = (ctx.cfg.get("keeper_rules", {}).get("cup_winners") or {}).get(ctx.season)
    if recorded is not None and recorded != o["cup_champion"]:
        raise ResetError(f"keeper_rules.cup_winners[{ctx.season}] says {recorded}, weeks 22-23 say "
                         f"{o['cup_champion']}: settle it before the reset")
    if recorded == o["cup_champion"]:
        return dict(o, recorded="already")
    said = answer(ctx, "cup_winner")
    if said is None:
        raise StepStopped(
            f"the {ctx.season} Cup winner decides 2027-28's keepers (6 for him, 5 for the others): weeks "
            f"22-23 say {o['cup_champion']}; League Champion {o['league_champion']}, Playoff Champion "
            f"{o['playoff_champion']}. Confirm the Cup winner to record it",
            commands=[f"python scripts\\season_reset.py --real --confirm cup_winner={o['cup_champion']}"],
            confirm="cup_winner")
    if said != o["cup_champion"]:
        raise ResetError(f"the answer cup_winner={said} disagrees with weeks 22-23 ({o['cup_champion']})")
    write_config(ctx.root, sets={("keeper_rules", "cup_winners", ctx.season): said})
    return dict(o, recorded="now")


# ---- 5-6. the permanent history ------------------------------------------------------

@step("rollup_history", "the season's player log, draft, matchups, standings, teams and trades into "
      "data/historical/", "auto", ("outcomes",),
      reads="data/PLAYERLOG.xlsx, data/LINEUPS.xlsx, config/RECORDS.json, SCHEDULE.json, TRADES.json, "
      "DRAFT_PICKS_CURRENT.json, data/historical/*",
      writes="data/historical/HISTORICAL_PLAYERLOG.json, all_drafts, all_matchups, all_standings, all_teams, "
      "all_trades, historical_summary (engine files: commit them)",
      check="rollup_season_to_history's own re-read and verify (exit 0); it refuses a season already present",
      when="after outcomes")
def _rollup(ctx: Ctx):
    mod = load_script("rollup_season_to_history", ctx.root)
    rc = run_script_main(mod, ["--execute"])
    if rc != 0:
        raise ResetError(f"rollup_season_to_history --execute exited {rc} (its output is in this step's file)")
    hist = _read_json(ctx.p("data/historical/HISTORICAL_PLAYERLOG.json"))
    rows = hist if isinstance(hist, list) else hist.get("rows", hist.get("players", []))
    n = sum(1 for r in rows if isinstance(r, dict) and r.get("season_key") == ctx.season)
    if n == 0:
        raise ResetError(f"HISTORICAL_PLAYERLOG.json has no {ctx.season} rows after the rollup")
    return {"season_rows": n}


@step("leaguehistory", "LEAGUEHISTORY.xlsx: the season folded into the to-date columns", "gate",
      ("rollup_history",),
      reads="data/LEAGUEHISTORY.xlsx, config/RECORDS.json, SCHEDULE.json",
      writes="data/LEAGUEHISTORY.xlsx (and its .bak)",
      check="rollover_leaguehistory's verify from disk; Nick says add or zero_only (the sheet can't tell)",
      when="after rollup_history")
def _leaguehistory(ctx: Ctx):
    how = answer(ctx, "leaguehistory")
    if how not in ("add", "zero_only"):
        raise StepStopped(
            "rollover_leaguehistory ADDS the season to the to-date columns (not the points: the weekly update "
            "keeps those, and they're checked against the matchup scores); it can't tell whether the others "
            "already include it (2025-26 was double-counted that way). Check the preview, then answer",
            commands=["python scripts\\rollover_leaguehistory.py",
                      "python scripts\\season_reset.py --real --confirm leaguehistory=add",
                      "   (or leaguehistory=zero_only if the to-date totals already include the season)"],
            confirm="leaguehistory")
    mod = load_script("rollover_leaguehistory", ctx.root)
    rc = run_script_main(mod, ["--execute"] + (["--zero-only"] if how == "zero_only" else []))
    if rc != 0:
        raise ResetError(f"rollover_leaguehistory exited {rc} (its output is in this step's file)")
    return {"mode": how}


# ---- 7-8. archive, reset ---------------------------------------------------------------

@step("archive", "every state file archived into archive/<season>/: copied, or moved when next season "
      "starts with none", "auto", ("leaguehistory",),
      reads="every present state file and the season's engine files (start_new_season.get_archive_files)",
      writes="archive/<season>/** (state); the moved files leave their live paths",
      check="each copy's size and each move's destination verified; a differing archived file refuses",
      when="after leaguehistory")
def _archive(ctx: Ctx):
    sns = _sns(ctx)
    res = sns.archive_files(ctx.season, execute=True)
    if res["failed"]:
        raise ResetError(f"archive verification failed: {res['failed'][:5]}")
    return {k: (len(v) if isinstance(v, list) else v) for k, v in res.items()}


@step("reset_files", "per-season files reset to their empty forms", "auto", ("archive",),
      reads="the per-season files", writes="config/RECENT_CONTENT, POTW_HISTORY (seasons kept), "
      "INJURY_OVERRIDES, PROJECTION_OVERRIDES, TRANSACTION_RULINGS, ROSTERS, TRADES (future picks kept), "
      "RECORDS (all_time kept), DRAFT_PICKS_CURRENT, LAST_WEEK_RECAP, .leaguehistory_applied_weeks, "
      "LORE_USAGE (never read), GM_JOURNAL; PLAYERLOG/LINEUPS/PLAYERLIST header only",
      check="each reset file reads back as its empty form; every 'move' file is gone from its live path",
      when="after archive")
def _reset_files(ctx: Ctx):
    sns = _sns(ctx)
    sns.reset_phase(True, int(draft_year(ctx.new)))
    left = [sns.rel(p) for p in sns.get_delete_files()]
    if left:
        raise ResetError(f"{len(left)} file(s) still at their live path after the archive moved them: {left[:8]}")
    recs = _read_json(ctx.p("config/RECORDS.json"))
    if recs.get("weekly_scores") or recs.get("manager_season_totals"):
        raise ResetError("RECORDS.json still holds the season's weekly scores or totals")
    if (_read_json(ctx.p("config/ROSTERS.json")) or {}).get("rosters"):
        raise ResetError("ROSTERS.json still holds rosters")
    return {"reset": "ok", "trades_years_kept": sorted(k for k in (_read_json(
        ctx.p("config/TRADES.json")) or {}).get("draft_pick_ownership", {}) if not k.startswith("_"))}


# ---- 9-10. next season's config; the post-reset checks ------------------------------------

def next_config_changes(cfg: dict, season: str) -> Tuple[dict, dict]:
    """(sets, adds) that move league_config.json from `season` to the next.
    Everything knowable now; the rest is a gate (yahoo_league_key, nba_window,
    fantasy_calendar, durability_snapshot)."""
    new = next_season(season)
    s = cfg["season"]
    if s["current"] != season:
        raise ResetError(f"the config is season {s['current']}, not {season}")
    ykeys = cfg["yahoo"].get("historical_league_keys", {})
    sets = {("season", "current"): new, ("season", "current_long"): long_label(new),
            ("season", "data_era_season_number"): int(s["data_era_season_number"]) + 1,
            ("season", "league_season_number"): int(s["league_season_number"]) + 1,
            ("season", "nba_schedule_file"): f"data/nba_schedule_{new}.json",
            # until the gate: empty, so a Yahoo call refuses rather than read last season's league
            ("yahoo", "current_league_key"): "",
            ("season", "nba_unscheduled_window", "from"): None,
            ("season", "nba_unscheduled_window", "to"): None,
            ("season", "nba_unscheduled_window", "cup_final"): None,
            ("season", "nba_unscheduled_window", "source"):
                f"season reset {season} -> {new}: set at the nba_window step from the NBA's key dates"}
    adds = {("keeper_rules", "cup_winners", new): None}
    if season in ykeys:
        if ykeys[season] != cfg["yahoo"]["current_league_key"]:
            raise ResetError(f"yahoo.historical_league_keys[{season}] is already {ykeys[season]}, "
                             f"not the current key {cfg['yahoo']['current_league_key']}")
    else:
        if not cfg["yahoo"]["current_league_key"]:
            raise ResetError("yahoo.current_league_key is empty: the finished season's key is unknown")
        adds[("yahoo", "historical_league_keys", season)] = cfg["yahoo"]["current_league_key"]
    return sets, adds


@step("next_config", "league_config.json moved to next season (what's knowable now)", "auto",
      ("reset_files",),
      reads="config/league_config.json",
      writes="config/league_config.json: season.current/current_long/both season numbers/nba_schedule_file; "
      "yahoo.historical_league_keys[<season>]; yahoo.current_league_key emptied until its gate; "
      "nba_unscheduled_window dates nulled until its gate; keeper_rules.cup_winners[<next>] = null",
      check="the edited text parses to exactly the old config plus these changes; every other byte unchanged",
      when="after reset_files")
def _next_config(ctx: Ctx):
    cfg = ctx.cfg
    if cfg["season"]["current"] == ctx.new:
        return {"note": f"already {ctx.new}"}
    sets, adds = next_config_changes(cfg, ctx.season)
    write_config(ctx.root, sets, adds)
    after = ctx.cfg
    return {"season": after["season"]["current"], "numbers": [after["season"]["data_era_season_number"],
            after["season"]["league_season_number"]], "changed": len(sets) + len(adds)}


WEEK_KEYED = ("output/closing_line_week*.json", "output/closing_none_week*.json", "output/live_lines_week*",
              "output/move_checklist_week*.json", "output/auto_newsletter_week*.json", "output/bot_runs/*/*",
              "output/hub_archive/*", "output/stats_report_week*", "output/prompts_week*.md",
              "assets/WEEK*_DRAFT.md", "data/waivers_week*.txt")


@step("post_reset_checks", "nothing week-keyed or season-keyed left for next season to misread", "check",
      ("next_config",),
      reads="the live state paths", writes="nothing",
      check="no week-keyed file left (closing lines, live lines, move checklists, bot runs, the newsletter "
      "archive, auto-newsletter runs); no TRADE_BLOCK, MOVE_LEDGER, transaction log or override history; "
      "RECORDS' season sections empty; the logs header-only; the 17d refetch skip is off for next season",
      when="after next_config")
def _post_reset_checks(ctx: Ctx):
    sns = _sns(ctx)
    left = []
    for pat in WEEK_KEYED:
        for p in sorted(ctx.root.glob(pat)):
            if p.is_file() and sns.rel(p) not in sns.showcase_newsletters() and not sns.is_tracked_exception(
                    sns.rel(p)):
                left.append(sns.rel(p))
    gone = [r for r in ("config/TRADE_BLOCK.json", "config/MOVE_LEDGER.json", "data/transaction_log.jsonl",
                        "output/override_history.jsonl") if ctx.p(r).exists()]
    import openpyxl
    rows = {}
    for f in ("data/PLAYERLOG.xlsx", "data/LINEUPS.xlsx"):
        if ctx.p(f).is_file():
            wb = openpyxl.load_workbook(ctx.p(f), read_only=True)
            rows[f] = wb.active.max_row
            wb.close()
    problems = left + gone + [f"{f} has {n - 1} data rows" for f, n in rows.items() if n > 1]
    if problems:
        raise ResetError(f"{len(problems)} thing(s) left for next season to misread: {problems[:12]}")
    return {"week_keyed_left": 0, "season_files_left": 0, "logs": rows}


# ---- 11-12. the draft -------------------------------------------------------------------

def draft_shape(season: str, cfg: dict) -> dict:
    """The draft for `season` from the config alone: each manager's keepers and
    live picks (data_loader.keepers_for / live_picks_for, the one definition,
    read on this config) against draft_history's live rounds and picks per
    round. Raises when the two disagree (e.g. a Cup winner not recorded: four
    in a round meant to hold three)."""
    from modules import data_loader as DL, draft_history as DH
    keep = DL.keepers_for(season)
    live = DL.live_picks_for(season)
    n_teams = len(DL.MANAGERS)
    rounds = DH.live_rounds(season, cfg)
    per_round = [DH.picks_in_round(season, r, n_teams, cfg) for r in range(1, rounds + 1)]
    board = [sum(1 for m in DL.MANAGERS if live[m] >= r) for r in range(1, rounds + 1)]
    problems = []
    if max(live.values()) != rounds:
        problems.append(f"the most live picks is {max(live.values())}, draft_history says {rounds} rounds")
    if board != per_round:
        problems.append(f"picks per round from the keepers {board} != draft_history's {per_round}")
    total = int(DL.TOTAL_ROUNDS)
    if sum(keep.values()) + sum(live.values()) != total * n_teams:
        problems.append(f"keepers {sum(keep.values())} + live {sum(live.values())} != {total} x {n_teams}")
    out = {"season": season, "keepers": keep, "live_picks": live, "live_rounds": rounds,
           "picks_per_round": per_round, "live_total": sum(live.values()), "keepers_total": sum(keep.values())}
    if problems:
        raise ResetError(f"{season}'s draft shape doesn't add up: " + "; ".join(problems) + f" ({out})")
    return out


@step("draft_shape", "next season's draft shape from the config", "check", ("next_config",),
      reads="league_config: keeper_rules (cup_winners), draft_history.live_rounds_default, league_structure",
      writes="nothing",
      check="2027-28: 10 live rounds, the 10th with 3 picks; the Cup winner keeps 6 and drafts 9, the others "
      "keep 5 and draft 10: 39 live + 21 keepers = 15 x 4",
      when="after next_config")
def _draft_shape(ctx: Ctx):
    return draft_shape(ctx.new, ctx.cfg)


@step("draft_order", "next season's draft order, traded picks applied", "check", ("draft_shape",),
      reads="archive/<season>/config/RECORDS.json and SCHEDULE.json (the reset cleared the live ones), "
      "config/TRADES.json draft_pick_ownership[<year>]",
      writes="nothing (the board is in this step's output file)",
      check="build_draft_order: reverse regular-season standings, the same every round; every manager's "
      "pick count equals his live picks (pick-for-pick trades keep counts even); exit 0",
      when="after draft_shape")
def _draft_order(ctx: Ctx):
    mod = load_script("build_draft_order", ctx.root)
    rc = run_script_main(mod, ["--season", ctx.new])
    if rc != 0:
        raise ResetError(f"build_draft_order exited {rc}: an uneven pick count or missing standings "
                         "(the board is in this step's output file)")
    return {"draft": draft_year(ctx.new)}


# ---- 13-17. the ratings refit ----------------------------------------------------------------

def _nba_seasons_has(root: Path, season: str) -> int:
    from modules import nba_seasons as NS
    blob = NS.load(str(root))
    return NS.played_count(blob, season)


@step("nba_seasons_fetch", "the finished NBA season in NBA_SEASONS.json", "nick", ("preflight",),
      reads="data/historical/NBA_SEASONS.json", writes="data/historical/NBA_SEASONS.json (Nick's command)",
      network="Yahoo (Nick's command)", cloud="any",
      check="the season has played players (nba_seasons.played_count >= 400)",
      when="after the NBA regular season ends (mid-April)")
def _nba_seasons_fetch(ctx: Ctx):
    n = _nba_seasons_has(ctx.root, ctx.season)
    if n >= 400:
        return {"players": n}
    raise StepStopped(
        f"NBA_SEASONS.json has {n} {ctx.season} players: fetch the finished season (Yahoo)",
        commands=[f"python scripts\\fetch_nba_seasons.py --first {ctx.season} --last {ctx.season}",
                  "python scripts\\fetch_nba_seasons.py --check"],
        when="after the NBA regular season ends (about 04-12)")


def age_curve_refit(root: Path, seasons_needed: Optional[str] = None) -> dict:
    """Refit ratings.skill.age_curve (modules/skill.fit_age_curve) on every
    NBA_SEASONS player's consecutive seasons, with basketball-reference's ages
    (the 4a4 recipe, as scripts/backtest_minutes_ovr.py rebuilt it). numpy's
    lstsq does the sums: the same on every Python."""
    from modules import nba_seasons as NS, skill as SK, nba_prior as NP
    bt = load_script("backtest_minutes_ovr", root)
    blob = NS.load(str(root))
    values = NS.stat_values(str(root))
    _mp, ages, _cov = bt.minutes_and_ages(root, blob)

    def age(pid, season):
        d = ages.get(pid)
        if not d:
            return None
        s0, a0 = sorted(d.items())[0]
        return a0 + NP.season_year(season) - NP.season_year(s0)

    pairs = SK.age_pairs(blob["players"], values, age)
    fit = SK.fit_age_curve(pairs, center=27.0)
    seasons = sorted({x for e in blob["players"].values() for x in e["seasons"]})
    return {"fit": fit, "seasons": seasons, "last_pair_season": max(p[0] for p in pairs)}


@step("age_curve_refit", "the NBA aging curve refit with the finished season", "auto", ("nba_seasons_fetch",),
      reads="data/historical/NBA_SEASONS.json, data/.cache (basketball-reference's ages)",
      writes="config/league_config.json ratings.skill.age_curve.coef (engine: commit it)",
      check="before the season is added the refit reproduces the stored curve exactly (3,777 pairs on "
      "12-08); old and new coefficients printed",
      when="after nba_seasons_fetch")
def _age_curve_refit(ctx: Ctx):
    stored = ctx.cfg["ratings"]["skill"]["age_curve"]
    r = age_curve_refit(ctx.root)
    fit = r["fit"]
    if ctx.season not in r["seasons"]:
        same = fit["coef"] == list(stored["coef"])
        if ctx.mode == "dry":
            raise Rehearsed(f"NBA_SEASONS.json has no {ctx.season} yet: refit on {r['seasons'][0]}.."
                            f"{r['seasons'][-1]} {'REPRODUCES' if same else 'DIFFERS FROM'} the stored curve",
                            {"fit": fit, "stored": stored["coef"], "reproduces": same})
        raise StepStopped(f"NBA_SEASONS.json has no {ctx.season}: run nba_seasons_fetch first")
    write_config(ctx.root, sets={("ratings", "skill", "age_curve", "coef", i): v for i, v in enumerate(fit["coef"])})
    return {"old": stored["coef"], "new": fit["coef"], "pairs": fit["pairs"]}


@step("gates", "both rating gates re-run with the finished season", "nick", ("age_curve_refit",),
      reads="NBA_SEASONS, NBA_DRAFTS, the league log, data/.cache", writes="_to_delete\\ (the gates' output)",
      cloud="any",
      check="the POT gate ends 'POT gate: PASS' (exit 0); Nick's confirmation after reading both (--confirm gates)",
      when="after age_curve_refit; minutes on Nick's machine")
def _gates(ctx: Ctx):
    if answer(ctx, "gates") is not None:
        return {"confirmed": answer(ctx, "gates")}
    raise StepStopped(
        "re-run both gates (4A4_RESULT s.10). The OVR gate's harness is scripts/backtest_minutes_ovr.py "
        "(4a5: it scores the shipped model first; that line must hold). The POT gate's is "
        "scripts/backtest_pot.py (PG1): it must end 'POT gate: PASS' (exit 0). It scores keeper "
        f"decisions, so {ctx.new}'s joins only once the draft records its keepers",
        commands=["python scripts\\backtest_minutes_ovr.py",
                  f"python scripts\\backtest_pot.py --through-season {ctx.season}",
                  "python scripts\\season_reset.py --real --confirm gates=\"<what they printed>\""],
        confirm="gates")


@step("round_values", "DRAFT_ROUND_VALUES.json refit on the trusted, finished drafts", "auto",
      ("next_config", "rollup_history"),
      reads="data/historical/all_drafts.json, HISTORICAL_PLAYERLOG.json, league_config draft_history",
      writes="data/historical/DRAFT_ROUND_VALUES.json (engine: commit it)",
      check="the drafts used are trusted-order, keeper-era and finished (never the season in progress): "
      "the closed season joins; sums with math.fsum",
      when="after next_config")
def _round_values(ctx: Ctx):
    from modules import draft_values as DV
    obj = DV.build(ctx.root)
    if ctx.season not in obj["drafts"]:
        raise ResetError(f"DRAFT_ROUND_VALUES would not include {ctx.season}: {obj['drafts']}")
    if ctx.new in obj["drafts"]:
        raise ResetError(f"DRAFT_ROUND_VALUES would include the season in progress {ctx.new}")
    old = _read_json(ctx.p(str(DV.FILE)))
    ctx.p(str(DV.FILE)).write_text(json.dumps(obj, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    return {"drafts": obj["drafts"], "picks": obj["picks"], "before": (old or {}).get("drafts")}


def _write_grades(ctx: Ctx) -> dict:
    from modules import grades as G
    from modules.league_clock import league_now
    obj, changed = G.write(ctx.root, built_at=league_now().isoformat(timespec="seconds"))
    return {"changed": changed, "drafts": obj["drafts"], "picks": len(obj["picks"]),
            "sides": 2 * len(obj["trades"]), "trade_seasons": sorted({t["season"] for t in obj["trades"]}),
            "vs_projection": {s: len(v) for s, v in obj["vs_projection"].items()},
            "pending": sum(1 for p in obj["picks"] if p["kept"] is None)}


@step("grades", "GRADES.json: the closed season's draft and trades graded, every letter against the longer "
      "history", "auto", ("round_values",),
      reads="data/historical/ (the log, all_drafts, all_trades, all_standings, DRAFT_ROUND_VALUES, GRADES); the "
      "closed season's Vs projection from its snapshot and archive/<season>/ (player_actuals, SCHEDULE: the "
      "archive step moved them)",
      writes="data/historical/GRADES.json (engine: commit it)",
      check="the closed season's draft and trades are in it, with a final Vs projection; grades.check (chips sum "
      "to each side's value); its picks' Kept is pending until grades_kept",
      when="after round_values")
def _grades(ctx: Ctx):
    d = _write_grades(ctx)
    if ctx.season not in d["drafts"]:
        raise ResetError(f"GRADES.json would not include {ctx.season}'s draft: {d['drafts']}")
    if ctx.new in d["drafts"] or ctx.new in d["trade_seasons"]:
        raise ResetError(f"GRADES.json would grade the season in progress {ctx.new}")
    return d


@step("draft_ovr", "DRAFT_OVR.json rebuilt with the finished season", "auto",
      ("age_curve_refit", "rollup_history", "next_config"),
      reads="the league log, NBA_SEASONS, NBA_DRAFTS, data/.cache (basketball-reference's month pages)",
      writes="data/historical/DRAFT_OVR.json (engine: commit it)",
      check="draft_ovr.build_cache; the closed season appears; seconds",
      when="after age_curve_refit (4A4_RESULT s.10: refit, gates, then build_draft_ovr)")
def _draft_ovr(ctx: Ctx):
    from modules import draft_ovr as DO
    obj = DO.build_cache(ctx.root)
    if ctx.season not in obj["seasons"]:
        raise ResetError(f"DRAFT_OVR has no {ctx.season}")
    out = ctx.root / DO.CACHE_RELPATH
    out.write_text(json.dumps(obj, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    return {"seasons": len(obj["seasons"]), "picks": sum(len(s["picks"]) for s in obj["seasons"].values())}


@step("figure_history", "the newsletter figures' \"top 5% ever\" rebuilt with the finished season", "auto",
      ("rollup_history", "next_config"),
      reads="the league log, all_matchups, NBA_SEASONS",
      writes="data/historical/FIGURE_HISTORY.json (engine: commit it)",
      check="nl_history.build; the closed season is the last one counted; seconds",
      when="after rollup_history (NL1B)")
def _figure_history(ctx: Ctx):
    from modules import nl_history as NH
    blob = NH.build(ctx.root)
    if blob["seasons"][-1] != ctx.season:
        raise ResetError(f"FIGURE_HISTORY ends at {blob['seasons'][-1]}, not {ctx.season}")
    (ctx.root / NH.FILE).write_text(json.dumps(blob, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    return {"seasons": blob["seasons"], "measures": sum(len(v) for v in blob["measures"].values())}


# ---- the summer's steps -----------------------------------------------------------------------

@step("yahoo_league_key", "next season's Yahoo league key", "gate", ("next_config",),
      reads="decisions.json", writes="config/league_config.json yahoo.current_league_key",
      cloud="any", check="NNN.l.NNNNN, and not any past season's key",
      when="when Yahoo renews the league (late summer)")
def _yahoo_league_key(ctx: Ctx):
    cur = ctx.cfg["yahoo"]["current_league_key"]
    if cur:
        return {"key": cur, "note": "already set"}
    k = answer(ctx, "yahoo_league_key")
    if not k:
        raise StepStopped(f"the {ctx.new} league's Yahoo key: renew the league in Yahoo, then give its key "
                          "(the league page's URL, or the key Yahoo's API shows)",
                          commands=["python scripts\\season_reset.py --real --confirm yahoo_league_key=<NNN.l.NNNNN>"],
                          confirm="yahoo_league_key", when="late summer")
    if not re.fullmatch(r"\d+\.l\.\d+", str(k)) or k in ctx.cfg["yahoo"]["historical_league_keys"].values():
        raise ResetError(f"yahoo_league_key={k!r}: not a new league key")
    write_config(ctx.root, sets={("yahoo", "current_league_key"): k})
    return {"key": k}


@step("nba_drafts_fetch", "the NBA draft in NBA_DRAFTS.json", "nick", ("preflight",),
      reads="data/historical/NBA_DRAFTS.json", writes="data/historical/NBA_DRAFTS.json (Nick's command)",
      network="basketball-reference (Nick's command)", cloud="any",
      check="the draft year is in the file", when="after the NBA draft (late June)")
def _nba_drafts_fetch(ctx: Ctx):
    y = int(draft_year(ctx.new))
    blob = _read_json(ctx.p("data/historical/NBA_DRAFTS.json")) or {}
    years = {int(d.get("year")) for d in (blob.get("players") or {}).values() if d.get("year")}
    years |= {int(k) for k in (blob.get("drafts") or {}) if str(k).isdigit()}
    if y in years:
        return {"draft": y, "drafts": len(years)}
    raise StepStopped(f"NBA_DRAFTS.json has no {y} NBA draft",
                      commands=[f"python scripts\\fetch_nba_seasons.py --drafts --draft-last {y}"],
                      when=f"after the {y} NBA draft (late June)")


@step("schedule", "next season's NBA schedule", "nick", ("next_config",),
      reads="data/nba_schedule_<next>.json", writes="data/nba_schedule_<next>.json (engine: commit it)",
      network="basketball-reference (Nick's command)", cloud="any",
      check="the file exists with games; 17d: the old season's refetch stays quiet once its last game is past",
      when="when the NBA posts the schedule (August)")
def _schedule(ctx: Ctx):
    rel = ctx.cfg["season"]["nba_schedule_file"]
    blob = _read_json(ctx.p(rel)) or {}
    if blob.get("games"):
        return {"file": rel, "games": len(blob["games"])}
    raise StepStopped(f"{rel} isn't there yet",
                      commands=[f"python scripts\\fetch_nba_schedule.py --season {ctx.new} --output {rel}"],
                      when="August")


@step("nba_window", "season.nba_unscheduled_window for next season's NBA Cup knockout", "gate", ("next_config",),
      reads="decisions.json", writes="config/league_config.json season.nba_unscheduled_window",
      cloud="any", check="from <= to < cup_final, all in the new season; or none (every game scheduled)",
      when="from the NBA's key dates (August)")
def _nba_window(ctx: Ctx):
    w = ctx.cfg["season"]["nba_unscheduled_window"]
    if w.get("from") is not None or str(w.get("source", "")).startswith("NBA key dates"):
        return {"window": [w.get("from"), w.get("to"), w.get("cup_final")], "note": "already set"}
    v = answer(ctx, "nba_window")
    if v is None:
        raise StepStopped("the NBA Cup knockout dates (the NBA's key dates): the days its last regular-season "
                          "games stay unposted, and the final's day",
                          commands=["python scripts\\season_reset.py --real --confirm nba_window=YYYY-MM-DD:YYYY-MM-DD:YYYY-MM-DD",
                                    "   (from:to:cup_final; or nba_window=none if every game is posted)"],
                          confirm="nba_window", when="August")
    y = _season_parts(ctx.new)
    if v == "none":
        a = b = c = None
    else:
        try:
            a, b, c = (date.fromisoformat(x).isoformat() for x in str(v).split(":"))
        except ValueError as e:
            raise ResetError(f"nba_window={v!r}: from:to:cup_final as YYYY-MM-DD ({e})")
        if not (a <= b < c) or not (f"{y}-10-01" <= a and c <= f"{y + 1}-06-30"):
            raise ResetError(f"nba_window={v!r}: not from <= to < cup_final inside {ctx.new}")
    write_config(ctx.root, sets={("season", "nba_unscheduled_window", "from"): a,
                                 ("season", "nba_unscheduled_window", "to"): b,
                                 ("season", "nba_unscheduled_window", "cup_final"): c,
                                 ("season", "nba_unscheduled_window", "source"):
                                     f"NBA key dates for {ctx.new} (season reset, Nick's answer)"})
    return {"window": [a, b, c]}


@step("fantasy_calendar", "next season's SCHEDULE.json and week shape", "nick", ("next_config",),
      reads="config/SCHEDULE.json, league_config season.*_weeks", writes="config/SCHEDULE.json (Nick, from Yahoo)",
      cloud="any",
      check="SCHEDULE.json is the new season's; its weeks match season.total_weeks and the stages",
      when="when Yahoo sets the league's schedule (September)")
def _fantasy_calendar(ctx: Ctx):
    sched = _read_json(ctx.p("config/SCHEDULE.json")) or {}
    if str(sched.get("season_year")) in (ctx.new, long_label(ctx.new)):
        tw = int(ctx.cfg["season"]["total_weeks"])
        if len(sched.get("weeks", [])) != tw:
            raise ResetError(f"SCHEDULE.json has {len(sched.get('weeks', []))} weeks, season.total_weeks {tw}")
        return {"weeks": tw}
    raise StepStopped(f"config/SCHEDULE.json is still {sched.get('season_year')!r}: create the {ctx.new} one "
                      "(matchups and dates) once Yahoo sets the schedule, and check season.regular_season_weeks, "
                      "playoff_start_week and total_weeks against it (an All-Star 14-day week changes the count)",
                      when="September")


@step("durability_snapshot", "the pre-season PLAYERLIST snapshot the durability prior reads", "gate",
      ("next_config",), reads="config/snapshots/, league_config durability_prior.snapshot",
      writes="config/league_config.json durability_prior.snapshot", cloud="any",
      check="the snapshot file exists and was taken before week 1 (verify_project_integrity checks it too)",
      when="the week before opening night (October)")
def _durability_snapshot(ctx: Ctx):
    snap = ctx.cfg["durability_prior"]["snapshot"]
    y = str(_season_parts(ctx.new))
    if y in Path(snap).name and ctx.p(snap).is_file():
        return {"snapshot": snap}
    v = answer(ctx, "durability_snapshot")
    if not v:
        raise StepStopped(f"durability_prior.snapshot is still {snap}: take the {ctx.new} pre-season snapshot",
                          commands=["python scripts\\check_playerlist.py --snapshot",
                                    "python scripts\\season_reset.py --real --confirm durability_snapshot=config/snapshots/PLAYERLIST_<date>.xlsx"],
                          confirm="durability_snapshot", when="October, before week 1")
    if not ctx.p(v).is_file() or y not in Path(v).name:
        raise ResetError(f"durability_snapshot={v!r}: no such {y} file")
    write_config(ctx.root, sets={("durability_prior", "snapshot"): v})
    return {"snapshot": v}


@step("draft_pull", "the league draft recorded (DRAFT_PICKS_CURRENT and all_drafts)", "nick",
      ("draft_order",), reads="config/DRAFT_PICKS_CURRENT.json", writes="(Nick: pull_current_draft.py; the file by hand)",
      network="Yahoo (Nick's command)", cloud="any",
      check="DRAFT_PICKS_CURRENT.json is the new season's, keepers flagged",
      when="after the league's draft")
def _draft_pull(ctx: Ctx):
    d = _read_json(ctx.p("config/DRAFT_PICKS_CURRENT.json")) or {}
    if d.get("season") in (ctx.new, long_label(ctx.new)) and d.get("picks"):
        return {"picks": len(d["picks"]), "keepers": sum(1 for p in d["picks"] if p.get("is_keeper"))}
    raise StepStopped("the league draft isn't recorded yet",
                      commands=["python scripts\\pull_current_draft.py",
                                "rebuild config\\DRAFT_PICKS_CURRENT.json from Yahoo's results, is_keeper flagged"],
                      when="after the draft")


@step("grades_kept", "GRADES.json again, now that the closed draft's keepers are known", "auto",
      ("draft_pull", "grades"),
      reads="as grades, and config/DRAFT_PICKS_CURRENT.json (is_keeper)",
      writes="data/historical/GRADES.json (engine: commit it)",
      check="no pick's Kept is pending", when="after draft_pull")
def _grades_kept(ctx: Ctx):
    d = _write_grades(ctx)
    if d["pending"]:
        raise StepStopped(f"{d['pending']} graded picks still don't know whether they were kept: "
                          f"config/DRAFT_PICKS_CURRENT.json has no {ctx.new} keepers flagged",
                          commands=["flag is_keeper in config\\DRAFT_PICKS_CURRENT.json (the draft_pull step)"],
                          when="after the draft")
    return d


@step("keepability_refit", "keepability v3 refit on the new keeper decisions (with math.fsum)", "gate",
      ("draft_pull", "rollup_history"),
      reads="HISTORICAL_PLAYERLOG, all_drafts (is_keeper), keeper_history.DECISIONS",
      writes="config/keepability_v3_params.json, output/keeper_backtest.json", cloud="any",
      check="SEASON_RESET.md step 8; EP1 (b): keeper_history's averages to math.fsum in the same commit",
      when="after the keepers are chosen")
def _keepability_refit(ctx: Ctx):
    if answer(ctx, "keepability_refit") is not None:
        return {"confirmed": answer(ctx, "keepability_refit")}
    raise StepStopped(
        "refit keepability v3 on the new keeper decisions (SEASON_RESET.md step 8). EP1's recommendation (b): "
        "switch keeper_history's three averages (lines 402, 473, 589) to math.fsum in the same commit as "
        "this refit, so every Python builds the same dataset. FIRST add the new decision to "
        "keeper_history.DECISIONS (it ends at 2026-27 today; PG1). Then the POT gate's real re-score: "
        "scripts/backtest_pot.py scores the new keeper decision now that the draft recorded it, and must end "
        "'POT gate: PASS' (PG1, Nick 12-09)",
        commands=["python scripts\\keeper_backtest.py --json output\\keeper_backtest.json",
                  "python scripts\\fit_keepability_v3.py",
                  f"python scripts\\backtest_pot.py --through-season {ctx.season}",
                  "python scripts\\season_reset.py --real --confirm keepability_refit=<the fit's dataset sha>"],
        confirm="keepability_refit", when="after the keepers are chosen")


@step("cloud_resume", "the cloud back on: the hub's season switch", "gate",
      ("post_reset_checks", "yahoo_league_key", "schedule", "nba_window", "fantasy_calendar",
       "durability_snapshot", "draft_pull", "grades_kept", "keepability_refit", "draft_ovr", "round_values",
       "gates"),
      reads="decisions.json", writes="nothing (Nick's commands)", cloud="paused",
      check="Nick's confirmation; the first forced Nightly builds the new season's hub and GM snapshot",
      when="before opening night")
def _cloud_resume(ctx: Ctx):
    if ctx.mode == "dry":
        return {"note": "not needed on a copy"}
    if answer(ctx, "cloud_resumed") is True:
        return {"confirmed": ctx.decisions["cloud_resumed"]["at"]}
    raise StepStopped(
        "everything for the new season is in place: commit the engine files the reset changed, push state, "
        "deploy, re-enable the firings, and force the first Nightly (it builds the new season's hub and the "
        "GM's snapshot; the newsletter archive starts empty)",
        commands=["git add <the engine files this log lists> && git commit", "git push",
                  "python scripts\\state.py push", "python scripts\\state.py set-engine",
                  "cron-job.org: re-enable every firing",
                  "GitHub > newsletter-state > Actions > Nightly > Run workflow (force)",
                  "python scripts\\season_reset.py --real --confirm cloud_resumed"],
        confirm="cloud_resumed")


# =============================================================================
# the runner (parent) and the child entry
# =============================================================================

def _status_of(log: dict, name: str) -> Optional[str]:
    return (log["steps"].get(name) or {}).get("status")


def _satisfied(log: dict, name: str, mode: str) -> bool:
    """A need is met when that step is done. In a dry run also when it was
    rehearsed, or is a "nick" step stopped for April's input: the steps after
    it then rehearse on what the copy holds, so the dry run reaches them."""
    s = _status_of(log, name)
    if s == "done":
        return True
    return mode == "dry" and (s == "rehearsed" or (s == "stopped" and by_name(name).kind == "nick"))


def run_child(root: Path, mode: str, name: str, season: str, today: date) -> dict:
    """In the child process: run one step and return its record."""
    guard = bind(root, mode)
    ctx = Ctx(root=root, mode=mode, season=season, today=today, decisions=decisions(root, season),
              out=log_dir(root, season))
    st = by_name(name)
    rec = {"status": "done", "at": datetime.now().astimezone().isoformat(timespec="seconds")}
    try:
        rec["detail"] = st.fn(ctx)
    except StepStopped as e:
        rec.update(status="stopped", reason=e.reason, commands=e.commands, confirm=e.confirm, when=e.when)
    except Rehearsed as e:
        rec.update(status="rehearsed", reason=e.reason, detail=e.detail)
    except Exception as e:                                          # noqa: BLE001 -- recorded, the run stops
        rec.update(status="failed", reason=f"{type(e).__name__}: {e}"[:1500],
                   trace=traceback.format_exc()[-2500:])
    if guard is not None:
        rec["reads_outside_copy"] = sorted(guard.reads)
    if mode == "dry":
        rec["synthetic"] = bool(_read_json(log_dir(root, season) / "synthetic.json"))
    return rec


def run(root: Path, mode: str, *, today: date, only: Optional[List[str]] = None,
        python: str = sys.executable, echo=print, budget_s: Optional[float] = None) -> dict:
    """Run every step not yet done, in order, each in its own child process.
    A step whose needs aren't done waits; a stopped step holds only its
    dependents; a failed step stops the run (real) or its dependents (dry)."""
    season = closing_season(root)
    out = log_dir(root, season)
    out.mkdir(parents=True, exist_ok=True)
    log = read_log(root, season)
    log.update(root=str(root), mode=mode)
    t_run = time.time()
    for i, st in enumerate(STEPS, 1):
        if budget_s is not None and time.time() - t_run > budget_s:
            echo(f"  time budget ({budget_s:.0f} s) reached before {st.name}: run again to go on")
            break
        if only and st.name not in only:
            continue
        if _status_of(log, st.name) == "done":
            continue
        waiting = [n for n in st.needs if not _satisfied(log, n, mode)]
        if waiting:
            log["steps"][st.name] = {"status": "waiting", "on": waiting}
            _write_json(out / "log.json", log)
            echo(f"  {i:>2}. {st.name:<20} waiting on {', '.join(waiting)}")
            continue
        res_path = out / f".{st.name}.result.json"
        cmd = [python, str(REAL_ROOT / "scripts" / "season_reset.py"), "--_child", st.name, "--root", str(root),
               "--_mode", mode, "--_season", season, "--_result", str(res_path), "--as-of", today.isoformat()]
        t0 = time.time()
        _write_json(res_path, {"status": "pending"})     # overwritten by the child; never deleted
        with open(out / f"{i:02d}_{st.name}.txt", "w", encoding="utf-8", newline="\n") as f:
            cp = subprocess.run(cmd, cwd=str(root), stdout=f, stderr=subprocess.STDOUT, text=True)
        rec = _read_json(res_path)
        if rec is None or rec.get("status") == "pending":
            rec = {"status": "failed", "reason": f"the step's process exited {cp.returncode} with no result "
                                                  f"(see {i:02d}_{st.name}.txt)"}
        rec["seconds"] = round(time.time() - t0, 1)
        rec["attempts"] = int((log["steps"].get(st.name) or {}).get("attempts", 0)) + 1
        log["steps"][st.name] = rec
        _write_json(out / "log.json", log)
        line = f"  {i:>2}. {st.name:<20} {rec['status'].upper()}"
        if rec.get("reason"):
            line += f": {rec['reason'][:300]}"
        echo(line)
        for c in rec.get("commands") or []:
            echo(f"        > {c}")
        if rec.get("reads_outside_copy"):
            echo(f"        read from the real folder: {rec['reads_outside_copy'][:6]}")
        if rec["status"] == "failed" and mode == "real":
            echo("  STOPPED: fix the failure, then run again (done steps are not repeated).")
            break
    log["complete"] = all(_status_of(log, s.name) == "done" for s in STEPS)
    _write_json(out / "log.json", log)
    return log


def plan_text() -> str:
    lines = []
    for i, s in enumerate(STEPS, 1):
        lines.append(f"{i:>2}. {s.name} [{s.kind}] {s.title}")
        lines.append(f"      needs: {', '.join(s.needs) or '-'} | when: {s.when} | cloud: {s.cloud}"
                     + (f" | network: {s.network}" if s.network else ""))
        lines.append(f"      reads: {s.reads}")
        lines.append(f"      writes: {s.writes}")
        lines.append(f"      check: {s.check}")
    return "\n".join(lines)


# =============================================================================
# the dry run's copy and its synthetic season end (a copy only)
# =============================================================================

# the engine files the reset reads or writes, besides the state: every config
# and data file at those two levels (league_config, SCHEDULE, DRAFT_PICKS_CURRENT,
# ROOKIE_SEASONS, the NBA schedules ...), the history, basketball-reference's
# cached pages (public; the age refit and DRAFT_OVR read them) and index.html
# (the showcase issues). Secrets, lore and backups never (_never_copy).
COPY_ENGINE_GLOBS = ("config/*.json", "config/*.md", "data/*.json", "index.html")
COPY_ENGINE_DIRS = ("data/historical", "data/.cache")


def _never_copy(rel: str) -> bool:
    low = rel.lower()
    return ("lore" in low or rel in SECRET_NAMES or "oauth" in low or "token" in low or "secret" in low
            or low.endswith("_backup.json") or low.endswith("_backup.xlsx") or low.endswith(".bak"))


COPY_MARKER = ".season_reset_copy"


def make_copy(dest, echo=print, budget_s: float = 150.0) -> dict:
    """The dry run's copy: today's state (the manifest's present files) and the
    engine files the reset reads or writes, minus every secret and lore file.
    Only inside _to_delete/<job>/ of this folder; a new folder, or one this
    started (its marker): RESUMABLE -- a file already copied (same size and
    mtime) is skipped, and it stops after `budget_s` seconds with what's left
    (the remote shell's calls end at 3 minutes): run it again."""
    dest = Path(dest).resolve()
    if not _under(dest, REAL_ROOT / "_to_delete") or dest == REAL_ROOT / "_to_delete":
        raise ResetError(f"the copy goes in _to_delete/<job>/ inside this folder, not {dest}")
    if dest.exists() and any(dest.iterdir()) and not (dest / COPY_MARKER).is_file():
        raise ResetError(f"{dest} exists, isn't empty and isn't a copy this started: name a new folder")
    dest.mkdir(parents=True, exist_ok=True)
    (dest / COPY_MARKER).write_text("a season_reset dry-run copy (19c): league data, never commit, never "
                                    "move off this machine\n", encoding="utf-8")
    sys.path.insert(0, str(REAL_ROOT))
    from modules import state_manifest as SM
    man = SM.load(REAL_ROOT)
    rels = list(man.present(REAL_ROOT))
    for g in COPY_ENGINE_GLOBS:
        rels += [p.relative_to(REAL_ROOT).as_posix() for p in REAL_ROOT.glob(g) if p.is_file()]
    for d in COPY_ENGINE_DIRS:
        rels += [p.relative_to(REAL_ROOT).as_posix() for p in (REAL_ROOT / d).rglob("*") if p.is_file()]
    rels += [pth for pth in man.public_exceptions if (REAL_ROOT / pth).is_file()]
    sns_mod = load_script("start_new_season", REAL_ROOT)
    rels += sorted(sns_mod.showcase_newsletters())
    left_out = sorted({r for r in rels if _never_copy(r)})
    todo = sorted(set(rels) - set(left_out))
    t0, copied, skipped, left = time.time(), 0, 0, 0
    for r in todo:
        src = REAL_ROOT / r
        if not src.is_file():
            continue
        dst = dest / r
        st = src.stat()
        if dst.is_file() and dst.stat().st_size == st.st_size and int(dst.stat().st_mtime) == int(st.st_mtime):
            skipped += 1
            continue
        if time.time() - t0 > budget_s:
            left += 1
            continue
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(src, dst)
        copied += 1
    done = left == 0
    echo(f"{'DONE' if done else 'NOT DONE (run again)'}: copied {copied}, already there {skipped}, left {left}, "
         f"into {dest}; left out {len(left_out)} (secrets, lore, backups): {left_out[:12]}")
    return {"copied": copied, "skipped": skipped, "left": left, "left_out": left_out, "done": done}


def synthesize_end(root: Path, *, seed: int = 2027, echo=print) -> dict:
    """The copy's season played out: every week without a score gets a seeded
    synthetic one; the playoff and Cup weeks' matchups are set by the engine's
    own seeding (data_loader.standings_order; Cup seeds by points weeks 1-21,
    the regular-season finish breaking a tie); LEAGUEHISTORY's current-season
    record and points made to match. A copy only. Marked in synthetic.json."""
    import random
    root = Path(root).resolve()
    resolve_mode(root, real=False, dry_run=True)
    sys.path.insert(0, str(REAL_ROOT))
    cfg = config_of(root)
    season = cfg["season"]["current"]
    recs = _read_json(root / "config" / "RECORDS.json")
    sched = _read_json(root / "config" / "SCHEDULE.json")
    from modules.data_loader import results_from, standings_order
    managers = list(cfg["managers"]) if isinstance(cfg["managers"], list) else list(cfg["managers"])
    rng = random.Random(seed)
    ws = recs["weekly_scores"]
    weeks = {int(w["week"]): w for w in sched["weeks"]}
    have = {m: {int(r["week"]): float(r["score"]) for r in ws[m]} for m in managers}
    mean = {m: sum(v.values()) / len(v) for m, v in have.items()}
    played_before = max(max(v) for v in have.values())
    fmt = cfg["postseason_format"]["stages"]
    reg_last = int(fmt["regular_season"]["weeks"][1])
    po = fmt["playoffs"]
    cup = fmt["cup"]

    def score(m, wk):
        days = int(weeks[wk].get("days", 7))
        return round(mean[m] * days / 7 * rng.uniform(0.88, 1.12), 1)

    for wk in range(played_before + 1, reg_last + 1):
        for m in managers:
            have[m][wk] = score(m, wk)

    def table(last):
        sbw = {w: {m: have[m][w] for m in managers if w in have[m]} for w in range(1, last + 1)}
        mbw = {w: weeks[w]["matchups"] for w in range(1, last + 1)}
        return results_from(sbw, mbw, last)
    recs_reg, h2h, pts = table(reg_last)
    order = standings_order(recs_reg, h2h, pts, managers)
    seed_of = {m: i + 1 for i, m in enumerate(order)}

    def by_seed(s):
        return order[s - 1]

    def set_week(wk, pairs):
        weeks[wk]["matchups"] = [{"manager_a": a, "manager_b": b} for a, b in pairs]
        for m in managers:
            have[m][wk] = score(m, wk)

    def series(pairs, wks):
        """The winner and loser of each pair over wks (a tied week to the higher seed)."""
        res = []
        for a, b in pairs:
            wins = {a: 0, b: 0}
            for wk in wks:
                sa, sb = have[a][wk], have[b][wk]
                w = a if sa > sb else b if sb > sa else (a if seed_of[a] < seed_of[b] else b)
                wins[w] += 1
            win = a if wins[a] > wins[b] else b
            res.append((win, b if win == a else a))
        return res

    semis_r, final_r = po["rounds"][0], po["rounds"][1]
    semi_pairs = [(by_seed(x), by_seed(y)) for x, y in semis_r["seeds"]]
    sw = list(range(semis_r["weeks"][0], semis_r["weeks"][1] + 1))
    for wk in sw:
        set_week(wk, semi_pairs)
    sres = series(semi_pairs, sw)
    fpairs = [(sres[0][0], sres[1][0]), (sres[0][1], sres[1][1])]
    for wk in range(final_r["weeks"][0], final_r["weeks"][1] + 1):
        set_week(wk, fpairs)
    cup_last_seed_week = int(po["weeks"][1])
    tot = {m: sum(v for w, v in have[m].items() if w <= cup_last_seed_week) for m in managers}
    cup_order = sorted(managers, key=lambda m: (-tot[m], seed_of[m]))
    cseed = {m: i + 1 for i, m in enumerate(cup_order)}
    c_semi = cup["rounds"][0]
    cpairs = [(cup_order[x - 1], cup_order[y - 1]) for x, y in c_semi["seeds"]]
    cw = int(c_semi["weeks"][0])
    set_week(cw, cpairs)
    cres = []
    for a, b in cpairs:
        sa, sb = have[a][cw], have[b][cw]
        win = a if sa > sb else b if sb > sa else (a if cseed[a] < cseed[b] else b)
        cres.append((win, b if win == a else a))
    set_week(int(cup["rounds"][1]["weeks"][0]), [(cres[0][0], cres[1][0]), (cres[0][1], cres[1][1])])
    total_weeks = max(weeks)
    ws_new = {m: [{"week": w, "score": have[m][w]} for w in sorted(have[m])] for m in managers}
    recs["weekly_scores"] = ws_new
    allrec, _, _ = table(total_weeks)
    recs["manager_season_totals"] = {m: {"wins": recs_reg[m].wins, "losses": recs_reg[m].losses,
                                         "total_points": round(sum(have[m].values()), 2)} for m in managers}
    recs["last_updated_week"] = total_weeks
    sched["weeks"] = [weeks[w] for w in sorted(weeks)]
    _write_json(root / "config" / "RECORDS.json", recs)
    _write_json(root / "config" / "SCHEDULE.json", sched)
    import openpyxl
    lh = root / "data" / "LEAGUEHISTORY.xlsx"
    wb = openpyxl.load_workbook(lh)
    sh = wb.active
    col = {c.value: i + 1 for i, c in enumerate(sh[1]) if c.value}
    for r in range(2, sh.max_row + 1):
        m = sh.cell(row=r, column=col["manager_name"]).value
        if m in managers:
            sh.cell(row=r, column=col["record_current_season"], value=f"({allrec[m].wins}-{allrec[m].losses})")
            cur, new = sh.cell(row=r, column=col["total_points_current_season"]), round(sum(have[m].values()), 2)
            td = sh.cell(row=r, column=col["total_points_scored_to_date"])         # the weekly update adds to both
            td.value = round(float(td.value or 0) + new - float(cur.value or 0), 2)
            cur.value = new
    wb.save(lh)
    meta = {"seed": seed, "season": season, "weeks_synthesized": [played_before + 1, total_weeks],
            "playoff_seeds": order, "cup_seeds": cup_order, "at": datetime.now().astimezone().isoformat()}
    _write_json(log_dir(root, season) / "synthetic.json", meta)
    echo(f"synthesized weeks {played_before + 1}-{total_weeks} (seed {seed}); playoff seeds {order}; "
         f"Cup seeds {cup_order}")
    return meta


# =============================================================================
# the command
# =============================================================================

def _parse_value(v: str):
    if v is None:
        return True
    low = v.strip().lower()
    return True if low == "true" else False if low == "false" else v.strip()


def main(argv=None) -> int:
    import argparse
    ap = argparse.ArgumentParser(description="The season reset (19c): ordered, resumable, a copy or --real.")
    ap.add_argument("--root", default=None, help="the folder to reset (a copy, with --dry-run)")
    ap.add_argument("--dry-run", action="store_true", help="run on a copy (--root); never this folder")
    ap.add_argument("--real", action="store_true", help="run on this engine folder (after the season)")
    ap.add_argument("--confirm", action="append", default=[], metavar="KEY[=VALUE]",
                    help="record one of Nick's answers, then run")
    ap.add_argument("--only", action="append", default=[], metavar="STEP", help="run only these steps")
    ap.add_argument("--status", action="store_true", help="print the step log and stop")
    ap.add_argument("--plan", action="store_true", help="print every step (reads, writes, network, cloud, check)")
    ap.add_argument("--as-of", default=None, help="the league day (a dry run only; default today)")
    ap.add_argument("--make-copy", default=None, metavar="DIR", help="make a dry run's copy in _to_delete/<job>/")
    ap.add_argument("--synthesize-end", action="store_true", help="play the copy's season out (a copy only)")
    ap.add_argument("--seed", type=int, default=2027)
    ap.add_argument("--budget", type=float, default=None, help="start no step after this many seconds")
    ap.add_argument("--_child", default=None, help=argparse.SUPPRESS)
    ap.add_argument("--_mode", default=None, help=argparse.SUPPRESS)
    ap.add_argument("--_season", default=None, help=argparse.SUPPRESS)
    ap.add_argument("--_result", default=None, help=argparse.SUPPRESS)
    a = ap.parse_args(argv)

    if a._child:
        root = Path(a.root).resolve()
        rec = run_child(root, a._mode, a._child, a._season, date.fromisoformat(a.as_of))
        _write_json(Path(a._result), rec)
        return 0
    if a.plan:
        print(plan_text())
        return 0
    if a.make_copy:
        make_copy(a.make_copy)
        return 0
    try:
        root, mode = resolve_mode(a.root, real=a.real, dry_run=a.dry_run)
    except ResetError as e:
        print(f"REFUSED: {e}")
        return 1
    if a.as_of and mode == "real":
        print("REFUSED: --as-of is for a dry run; the real reset uses the league clock's today")
        return 1
    if a.synthesize_end:
        synthesize_end(root, seed=a.seed)
        return 0
    if a.as_of:
        today = date.fromisoformat(a.as_of)
    else:
        sys.path.insert(0, str(REAL_ROOT))
        from modules import league_clock
        today = league_clock.league_today()
    season = closing_season(root)
    for c in a.confirm:
        k, _, v = c.partition("=")
        confirm(root, season, k.strip(), _parse_value(v if "=" in c else None))
    if a.status:
        print(json.dumps(read_log(root, season), indent=1)[:20000])
        return 0
    print(f"SEASON RESET {season} -> {next_season(season)}  [{mode}]  root {root}  as of {today}")
    log = run(root, mode, today=today, only=a.only or None, budget_s=a.budget)
    n = {}
    for s in STEPS:
        st = _status_of(log, s.name) or "not run"
        n[st] = n.get(st, 0) + 1
    print("  " + ", ".join(f"{k} {v}" for k, v in sorted(n.items())))
    print(f"  the log: {log_dir(root, season) / 'log.json'}")
    return 0 if not any(_status_of(log, s.name) == "failed" for s in STEPS) else 1
