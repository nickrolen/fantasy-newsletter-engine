"""
team_status.py -- each manager's team status: win-now, balanced or rebuild (V5;
claude/HANDOFF_V5_TEAM_STATUS_2026-12-10.md; Nick, 12-08, DESIGN_DECISIONS_2026-12-08 "V5"):

  1. "Each manager sets his own in his GM chat (a Save card); shown on the hub to everyone."
  2. "It changes Advice's weighting (win-now weights this season more; rebuild weights next
     season -- keepers, picks -- more) and is shown. Replaces ADVICE_V2_DESIGN decision 5's
     inferred weighting for a manager who set one."

THE ONE DEFINITION of a team status: its keys, labels and words, the file, the apply, and what
each status does to Advice (advice_rules: league_config advice.team_status, every key required).

    config/TEAM_STATUS.json      league state (config/STATE_MANIFEST.json; written only here)

THE FILE
    {"schema": 1, "season": "2026-27",
     "teams": {"Hayden": {"status": "rebuild", "since": "2026-12-10T14:02:11-08:00", "gm": "K7Q2",
                          "history": [{"status": "win_now", "since": "...", "gm": "ABCD"}]}}}
  - only a manager who has set one is a key (any of the config's managers, and only they);
  - status is win_now, balanced or rebuild; since is the receipt's time on the league clock (his
    Save on the Worker); gm is the receipt's code;
  - history: his earlier statuses, oldest first, at most HISTORY_N.
  NO FILE means nobody has set one this season: every manager is "Balanced (not set)". A season
  other than the config's RAISES (the season reset moves the file aside: class "move").

WHO WRITES IT: apply_receipt() only (modules/gm_moves.apply_status: his Save on his GM's card, a
GM4 receipt of kind "status"). A manager sets HIS OWN team's status only: the Worker takes the
manager from his signed-in session (never the model's text or the request body), and the apply
refuses a receipt whose text names another manager. Idempotent on the receipt's code.

WHO READS IT
  current(base)      every manager's status for the hub, the snapshot and the GMs (public:
                     decision 1), "balanced" with set False for a manager who never set one;
  advice_live.build  the Advice rule of each manager who set win-now or rebuild
                     (advice_v2.StatusRule): Balanced, or not set, is exactly today's Advice.
"""

from __future__ import annotations

import json
import os
import re
import tempfile
from datetime import datetime
from pathlib import Path
from typing import Mapping, Optional

SCHEMA = 1
PATH = Path("config") / "TEAM_STATUS.json"
STATUSES = ("win_now", "balanced", "rebuild")
LABEL = {"win_now": "Win-now", "balanced": "Balanced", "rebuild": "Rebuild"}
NOT_SET = "Balanced (not set)"
HISTORY_N = 20
PROTECTIONS = ("plan", "top", "candidates")
TEXT_HEAD = "Status:"
GM_CODE = re.compile(r"^[ABCDEFGHJKMNPQRSTUVWXYZ23456789]{4}$")   # = move_ledger.GM_CODE_RE (a test pins it)


class TeamStatusError(RuntimeError):
    """The file is malformed, or is last season's."""


class StatusRefused(ValueError):
    """A status entry that cannot be applied; nothing was written. The message says why."""


class TeamStatusConfigError(RuntimeError):
    """league_config advice.team_status is missing a key or holds a bad value (never defaulted)."""


# =============================================================================
# the words
# =============================================================================

_WORDS = {"winnow": "win_now", "win now": "win_now", "win-now": "win_now", "win_now": "win_now",
          "balanced": "balanced", "rebuild": "rebuild", "rebuilding": "rebuild"}


def normalise(word) -> str:
    """'Win-now' / 'win now' / 'rebuild' / 'Balanced' -> its key. RAISES StatusRefused."""
    if not isinstance(word, str):
        raise StatusRefused("no status given")
    k = re.sub(r"\s+", " ", word.strip().lower())
    if k not in _WORDS:
        raise StatusRefused(f"{word.strip()[:40]!r} is not a team status (Win-now, Balanced or Rebuild)")
    return _WORDS[k]


def label(status: Optional[str]) -> str:
    """The status's label; None (never set) is NOT_SET."""
    return NOT_SET if status is None else LABEL[status]


def text_for(manager: str, status: str) -> str:
    """The receipt's text: 'Status: Hayden Rebuild' (the Worker writes it from his session)."""
    return f"{TEXT_HEAD} {manager} {LABEL[status]}"


def parse_text(text: str, managers) -> tuple:
    """(manager, status) of a receipt's text. RAISES StatusRefused."""
    if not isinstance(text, str) or not text.startswith(TEXT_HEAD + " "):
        raise StatusRefused("not a team status entry")
    rest = text[len(TEXT_HEAD) + 1:].strip()
    for m in sorted(managers, key=len, reverse=True):
        if rest.startswith(m + " "):
            return m, normalise(rest[len(m) + 1:])
    raise StatusRefused("a team status entry names a manager of the league")


# =============================================================================
# the file
# =============================================================================

def path_for(base) -> Path:
    return Path(base) / PATH


def _config():
    from .data_loader import CURRENT_SEASON, MANAGERS
    if not CURRENT_SEASON:
        raise TeamStatusError("league_config.json season.current is missing")
    return list(MANAGERS), CURRENT_SEASON


def empty(season: str = None) -> dict:
    return {"schema": SCHEMA, "season": season or _config()[1], "teams": {}}


def _time(v, where: str) -> datetime:
    try:
        t = datetime.fromisoformat(str(v))
    except ValueError:
        raise TeamStatusError(f"{where}: {v!r} is not an ISO time") from None
    if t.tzinfo is None:
        raise TeamStatusError(f"{where}: {v!r} carries no offset (the league clock has one)")
    return t


def _check_entry(e, where: str) -> None:
    if not isinstance(e, dict) or e.get("status") not in STATUSES:
        raise TeamStatusError(f"{where}: the status must be one of {', '.join(STATUSES)}")
    _time(e.get("since"), where)
    if not GM_CODE.match(str(e.get("gm") or "")):
        raise TeamStatusError(f"{where}: {e.get('gm')!r} is not a GM receipt code")


def validate(blob: dict, managers=None, season: str = None, where: str = PATH.as_posix()) -> None:
    cm, cs = _config() if managers is None or season is None else (None, None)
    managers, season = list(managers or cm), season or cs
    if not isinstance(blob, dict) or blob.get("schema") != SCHEMA or not isinstance(blob.get("teams"), dict):
        raise TeamStatusError(f"{where} is not a schema-{SCHEMA} team status file")
    if blob.get("season") != season:
        raise TeamStatusError(f"{where} is season {blob.get('season')!r}, the config's is {season!r}: "
                              "the season reset has not moved it")
    for m, t in blob["teams"].items():
        if m not in managers:
            raise TeamStatusError(f"{where}: {m!r} is not a manager of the league")
        _check_entry(t, f"{where} {m}")
        h = t.get("history")
        if not isinstance(h, list) or len(h) > HISTORY_N:
            raise TeamStatusError(f"{where} {m}: the history must be a list of at most {HISTORY_N}")
        for i, e in enumerate(h):
            _check_entry(e, f"{where} {m} history {i + 1}")


def load(base, managers=None, season: str = None) -> dict:
    """The validated file; no file: nobody has set a status this season."""
    p = path_for(base)
    if not p.is_file():
        return empty(season)
    try:
        blob = json.loads(p.read_text(encoding="utf-8"))
    except json.JSONDecodeError as e:
        raise TeamStatusError(f"{PATH.as_posix()} is not valid JSON: {e}") from None
    validate(blob, managers, season)
    return blob


def status_of(blob: dict, manager: str) -> Optional[str]:
    """His status, or None when he never set one."""
    t = (blob.get("teams") or {}).get(manager)
    return None if t is None else t["status"]


def current(base, managers=None) -> dict:
    """{manager: {"status", "label", "set", "since", "day"}} for every manager of the league:
    a manager who never set one is "balanced", set False, labelled NOT_SET."""
    ms = list(managers or _config()[0])
    blob = load(base, ms)
    out = {}
    for m in ms:
        t = blob["teams"].get(m)
        if t is None:
            out[m] = {"status": "balanced", "label": NOT_SET, "set": False, "since": None, "day": None}
        else:
            at = _time(t["since"], m)
            out[m] = {"status": t["status"], "label": LABEL[t["status"]], "set": True, "since": t["since"],
                      "day": at.strftime("%m-%d")}
    return out


def applied_gm(base, code: str) -> Optional[str]:
    """The manager whose current or earlier status came from this receipt code, or None."""
    blob = load(base)
    for m, t in blob["teams"].items():
        if t["gm"] == code or any(e["gm"] == code for e in t.get("history") or []):
            return m
    return None


def change(blob: dict, manager: str, status: str, at: datetime, code: str) -> dict:
    """The file after his status is set (a new dict; blob is unchanged). RAISES StatusRefused."""
    if status not in STATUSES:
        raise StatusRefused(f"{status!r} is not a team status")
    if at.tzinfo is None:
        raise StatusRefused("the receipt's time carries no offset")
    if not GM_CODE.match(str(code or "")):
        raise StatusRefused("not a GM receipt code")
    new = json.loads(json.dumps(blob))
    old = new["teams"].get(manager)
    hist = []
    if old is not None:
        hist = list(old.get("history") or []) + [{"status": old["status"], "since": old["since"], "gm": old["gm"]}]
        hist = hist[-HISTORY_N:]
    new["teams"][manager] = {"status": status, "since": at.isoformat(timespec="seconds"), "gm": code,
                             "history": hist}
    return new


def write(base, blob: dict) -> None:
    """THE ONE WRITER: validated, then written in place of the old file (a temp file, replaced)."""
    validate(blob)
    p = path_for(base)
    p.parent.mkdir(parents=True, exist_ok=True)
    text = json.dumps(blob, indent=1, ensure_ascii=False) + "\n"
    fd, tmp = tempfile.mkstemp(dir=str(p.parent), prefix=".team_status.", suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as f:
            f.write(text)
        os.replace(tmp, p)
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


def apply_receipt(base, manager: str, text: str, at: datetime, code: str) -> dict:
    """His Save: {"verdict": "applied" | "already", "status", "before"}. RAISES StatusRefused (nothing
    written) when the text isn't a status entry or names another manager than the receipt's own."""
    from .data_loader import MANAGERS
    who, status = parse_text(text, list(MANAGERS))
    if who != manager:
        raise StatusRefused(f"a manager sets only his own team's status: this receipt is {manager}'s and "
                            f"names {who}")
    if applied_gm(base, code) is not None:
        return {"verdict": "already", "status": status, "before": None}
    blob = load(base)
    before = status_of(blob, manager)
    write(base, change(blob, manager, status, at, code))
    return {"verdict": "applied", "status": status, "before": before}


# =============================================================================
# what a status does to Advice (league_config advice.team_status; every key required)
# =============================================================================

def advice_rules(cfg: dict = None) -> dict:
    """{"win_now": {"weighting": name, "protection": p}, "rebuild": {...}}, checked. weighting names
    one of advice_v2.WEIGHTINGS (the engine's own table: no invented weights); protection is "plan"
    (today's: the top protected_keepers, the keeper candidates when the team has little left to play
    for), "top" (the top protected_keepers always) or "candidates" (the keeper candidates always).
    RAISES TeamStatusConfigError: a missing key is never defaulted."""
    from . import advice_v2 as av
    if cfg is None:
        from .data_loader import _LEAGUE_CONFIG as lc
        cfg = (lc.get("advice") or {}).get("team_status")
    if not isinstance(cfg, dict):
        raise TeamStatusConfigError("league_config advice.team_status is missing (V5: what win-now and "
                                    "rebuild do to Advice; never defaulted)")
    names = {w.name: w for w in av.WEIGHTINGS}
    out = {}
    for s in ("win_now", "rebuild"):
        r = cfg.get(s)
        if not isinstance(r, dict):
            raise TeamStatusConfigError(f"league_config advice.team_status.{s} is missing")
        for k in ("weighting", "protection"):
            if k not in r:
                raise TeamStatusConfigError(f"league_config advice.team_status.{s}.{k} is missing")
        if r["weighting"] not in names:
            raise TeamStatusConfigError(f"advice.team_status.{s}.weighting {r['weighting']!r} is not one of "
                                        f"advice_v2.WEIGHTINGS ({', '.join(names)})")
        if r["protection"] not in PROTECTIONS:
            raise TeamStatusConfigError(f"advice.team_status.{s}.protection {r['protection']!r} is not one of "
                                        f"{', '.join(PROTECTIONS)}")
        out[s] = {"weighting": r["weighting"], "protection": r["protection"]}
    return out


def status_rules(base, cfg: dict = None, managers=None) -> dict:
    """{manager: advice_v2.StatusRule} for every manager who set win-now or rebuild (Balanced and
    not set: absent, so Advice is exactly today's for him)."""
    from . import advice_v2 as av
    rules = advice_rules(cfg)
    names = {w.name: w for w in av.WEIGHTINGS}
    blob = load(base, managers)
    out = {}
    for m, t in sorted(blob["teams"].items()):
        s = t["status"]
        if s == "balanced":
            continue
        out[m] = av.StatusRule(s, names[rules[s]["weighting"]], rules[s]["protection"])
    return out


def advice_line(status: Optional[str], cfg: dict = None, drop_config=None) -> str:
    """What the status does to Advice, in one plain line (the hub's info tip, the GM's card), read
    off the config's rule (never a second copy of it)."""
    from . import advice_v2 as av
    if status in (None, "balanced"):
        return "Advice as standard: this week and next, with a check that a move doesn't hurt his title odds."
    r = advice_rules(cfg)[status]
    if drop_config is None:
        from . import injured_drop
        drop_config = injured_drop.from_rules()
    top, cands = int(drop_config.protected_keepers), int(drop_config.keeper_candidates)
    w = r["weighting"]
    if w == av.RECOMMENDED.name:
        wt = "this week and next, with a check that a move doesn't hurt his title odds"
    elif w == "wins + 0.5 title":
        wt = "this week and next, plus the rest of this season's weeks and his title odds"
    elif w == "wins only":
        wt = "this week and next only"
    else:
        wt = f"the engine's \"{w}\" weighting"
    pt = {"plan": f"his top {top} by keep chance are never dropped ({cands} when his title odds are under "
                  f"{drop_config.rs_little_left:.0%})",
          "top": f"only his top {top} by keep chance are protected from drops",
          "candidates": f"his top {cands} by keep chance (his keeper candidates) are never dropped"}[r["protection"]]
    return f"Advice weighs {wt}; {pt}."


def priced_for(status: Optional[str]) -> Optional[str]:
    """The Advice card's line ("Priced for Rebuild"); None for Balanced or not set (today's card)."""
    if status in (None, "balanced"):
        return None
    return f"Priced for {LABEL[status]}"
