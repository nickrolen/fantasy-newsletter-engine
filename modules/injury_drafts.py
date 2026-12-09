"""
injury_drafts.py -- ID1 (STATUS item 29; claude/HANDOFF_ID1_DRAFTED_INJURY_ENTRIES_2026-12-09.md;
Nick's four answers in claude/DESIGN_DECISIONS_2026-12-08.md "Item 29"): DRAFTED INJURY ENTRIES.
The engine spots the player, Claude reads the news, Nick saves.

    facts(base, now)                       what the engine already knows tonight (read only)
    candidates(facts, record, cfg, now)    WHO gets a draft (the engine decides; no model)
    ask_one(...)                           one API call per player, with the web search tool
    check_answer(answer, searched, today)  the answer, checked: no source, no date
    entry_line(cand, checked, today)       the draft as a phone-entry line (the engine writes it)
    precheck(base, line, now)              that line through overrides.py's own checks (a dry run)
    run(base, now, ...)                    the nightly step: the Worker's states, candidates, drafts, push

WHO (the engine's rule, every night after the tags and the NBA report; Nick, 12-08 answers 1, 2, 4):
  THE POOL: every rostered player, and the free agents a stash row could show -- projected FPPG at or
  above live_refresh.o_nudge.free_agent_min_projected_fppg, the O-past-3-games nudge's own threshold
  (modules/o_nudge.config: one definition of "the top free agents" for injury entries).
  A NEW ENTRY: a player in the pool with NO injury entry, and either
    - Yahoo's tag O or OFS (the raw tag in tonight's tag record), except an O that TO1 holds as
      unconfirmed (an overnight O after a late scratch: modules/unconfirmed_o), or
    - the NBA report has him Out, for an injury ("Injury/Illness ..."), on a game today or later.
    These are overrides.py check's list 1 ("tagged O or OFS with no override") plus the report's injury
    Outs. A player Nick ruled "plays" (an IA1 plays entry) is not drafted.
  AN UPDATE: a player in the pool WITH an injury entry, when one of these holds tonight:
    - "report-plays": the NBA report has him Available or Probable before his entry's return date;
    - "report-out": the report has him Out (injury) on or after his entry's return date;
    - "tag-plays": Yahoo has him healthy or P while his entry keeps him out today (or, for an
      out-for-season entry, any tag but O or OFS);
    - "due": his return date is within injury_drafts.due_days of today (or has passed) and Yahoo
      still has him O or OFS.
  NOT DRAFTED:
    - a player whose last draft's card is open (on the Worker: waiting, or being saved);
    - a player whose last draft Nick CANCELLED, until his Yahoo tag differs from the tag at that draft;
    - a player whose last draft ended any other way (expired, saved, refused, nothing to change, no
      date in the news) until his SIGNATURE changes: (new or update, which trigger, his raw tag, the
      report's status, his entry's return date). So a draft is redrafted only when something changed;
    - a rest: a report Out whose reason isn't an injury (Rest, G League, Personal, ...) is no trigger.
  THE CAP: injury_drafts.per_night a night, rostered before free agents, newest tag first (the start of
  his current unbroken tag streak in the tag records), then the name.

THE DRAFT (one call per player, on the newsletter's key and workspace: modules/auto_newsletter_api's
Conversation, so the usage log data/newsletter_usage.jsonl and the newsletter's monthly cap apply; plus
this step's own share, injury_drafts.monthly_cap_usd, counted from the same log's "injury draft" rows).
The model searches (web_search, max_uses injury_drafts.web_search_max_uses) and answers ONE JSON object:
    {"injury", "return": {"kind": date|range|season|unknown, "date", "low", "high", "unit", "from",
     "source", "quote"}, "reason", "sources": [{"n", "title", "outlet", "date", "url"}], "confidence"}
THE ACCURACY RULES (check_answer):
  - a source counts only if its URL is one the search returned in this call (the API's own results);
    any other is dropped and said;
  - NO SOURCE, NO DATE: a date, a range or "out for season" needs a counted source and its quote, or
    it is not saveable ("No source, no date");
  - "unknown" is a valid answer: it drafts no date;
  - the MODEL NEVER COMPUTES A DATE from a duration: a range comes back as {low, high, unit, from} and
    the ENGINE makes the date: `from` + the LATER end ("2 to 3 weeks" from 12-05 = 12-26), marked
    "estimate" in the entry's notes and on the card; "at least N" uses N, marked "at least";
  - the quote is cut to QUOTE_WORDS words.
THE LINE (entry_line), in the phone grammar (modules/phone_entries):
    new, a date or range   Injury: <player> <injury>, back MM/DD
    new, season            Injury: <player> <injury>, out for season
    update, a date         Injury: <player> back MM/DD          (set-return; only when it differs)
  An update whose news date equals his entry's is "unchanged" (no card); an update with no date is
  "no date" (no card); an update to "out for season" is a card that can't be saved (no phone form turns
  a dated entry into a season one: remove it and add it).
  Then PRE-CHECKED by overrides.py's own functions (precheck: scripts/apply_entry.injury_change, the same
  path a phone issue and the Save take; it writes nothing): a line that fails shows the reason and can't
  be saved.

THE CARD AND SAVE: the drafts go to the GM Worker (POST /injury_drafts, the upload token; the commissioner's
only), and his GM shows one card per draft (deploy/gm-worker/public/drafts.js). Save is a GM4 receipt
(a code and the Worker's time) applied by entry.yml -> run.yml -> scripts/apply_entry.py apply --gm ->
modules/gm_moves.apply_injury, through the same injury_change and overrides.apply as a phone issue.
Cancel is recorded on the Worker; a card not answered in injury_drafts.valid_days expires there. The
next night's step reads every draft's state back (GET /injury_drafts) before choosing candidates. With no
Worker configured or reachable, nothing is drafted (nothing would show, and an open card can't be seen).

THE RECORD: output/injury_drafts.json (league state; the reviewer adds it to the manifest): every draft,
its signature, the checked answer, the line, the card's state on the Worker, and its dollars. Kept
injury_drafts.keep_days.

PRIVACY AND THE KEY: the key is read by auto_newsletter_api.read_key only and never printed. The step's
detail names counts and players (as the nudge's does), never a source's text.
"""

from __future__ import annotations

import hashlib
import json
import re
import sys
import time
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Optional

ROOT = Path(__file__).resolve().parent.parent
RECORD_REL = Path("output") / "injury_drafts.json"
SCHEMA = 1
CALL = "injury draft"                     # the usage log's call name: this step's share is counted by it
QUOTE_WORDS = 25
INJURY_CHARS = 48
REASON_CHARS = 300
MAX_SOURCES = 5
LINE_CHARS = 256                          # a phone entry's limit (a GitHub issue title)
KINDS = ("date", "range", "season", "unknown")
OUT_TAGS = ("O", "OFS")
PLAYS_STATUSES = ("Available", "Probable")
INJURY_REASON = re.compile(r"^\s*injury\s*/\s*illness", re.I)
OPEN_STATES = ("checked", "confirmed")    # the Worker's: a card waiting, or being saved
REQUIRED = ("mode", "per_night", "due_days", "valid_days", "effort", "max_tokens", "web_search_max_uses",
            "monthly_cap_usd", "step_budget_s", "keep_days")


class InjuryDraftsConfigError(ValueError):
    """A key under injury_drafts is missing or malformed (never defaulted)."""


class WorkerUnavailable(RuntimeError):
    """The GM Worker isn't configured or can't be reached: nothing is drafted."""


# =============================================================================
# the config
# =============================================================================

def config(cfg: dict = None) -> dict:
    """league_config.injury_drafts, checked. Every key required (InjuryDraftsConfigError)."""
    from .auto_newsletter_api import EFFORTS
    if cfg is None:
        from .data_loader import _LEAGUE_CONFIG
        cfg = _LEAGUE_CONFIG
    blob = cfg.get("injury_drafts")
    if not isinstance(blob, dict):
        raise InjuryDraftsConfigError("config/league_config.json has no injury_drafts (ID1; never defaulted)")
    missing = [k for k in REQUIRED if k not in blob]
    if missing:
        raise InjuryDraftsConfigError(f"config/league_config.json: injury_drafts.{missing[0]} is required "
                                      "(ID1; never defaulted)")
    out = {k: blob[k] for k in REQUIRED}
    if out["mode"] not in ("on", "off"):
        raise InjuryDraftsConfigError(f"injury_drafts.mode must be \"on\" or \"off\", not {out['mode']!r}")
    if out["effort"] not in EFFORTS:
        raise InjuryDraftsConfigError(f"injury_drafts.effort must be one of {EFFORTS}, not {out['effort']!r}")
    for k, lo, hi in (("per_night", 1, 20), ("due_days", 0, 14), ("valid_days", 1, 7), ("max_tokens", 1024, 64000),
                      ("web_search_max_uses", 1, 10), ("step_budget_s", 30, 840), ("keep_days", 7, 365)):
        v = out[k]
        if isinstance(v, bool) or not isinstance(v, int) or not lo <= v <= hi:
            raise InjuryDraftsConfigError(f"injury_drafts.{k} must be an integer {lo}-{hi}, not {v!r}")
    cap = out["monthly_cap_usd"]
    if isinstance(cap, bool) or not isinstance(cap, (int, float)) or cap <= 0:
        raise InjuryDraftsConfigError(f"injury_drafts.monthly_cap_usd must be a positive number, not {cap!r}")
    out["monthly_cap_usd"] = float(cap)
    return out


def api_config(cfg: dict, full: dict = None) -> dict:
    """The Conversation's settings: the NEWSLETTER's model, prices and monthly cap (one key, one workspace, one
    price list: auto_newsletter_api.newsletter_config), with this step's effort, max_tokens and searches."""
    from .auto_newsletter_api import newsletter_config
    if full is None:
        from .data_loader import _LEAGUE_CONFIG
        full = _LEAGUE_CONFIG
    nl = newsletter_config(full)
    return {"model": nl["model"], "effort": cfg["effort"], "cap": nl["cap"],
            "max_tokens": {"injury": cfg["max_tokens"]}, "web_search_max_uses": cfg["web_search_max_uses"],
            "prices": nl["prices"]}


# =============================================================================
# the record (league state)
# =============================================================================

def read_record(base) -> dict:
    p = Path(base) / RECORD_REL
    if not p.is_file():
        return {"schema": SCHEMA, "drafts": []}
    blob = json.loads(p.read_text(encoding="utf-8"))
    if blob.get("schema") != SCHEMA or not isinstance(blob.get("drafts"), list):
        raise ValueError(f"{RECORD_REL.as_posix()} is not a schema-{SCHEMA} drafts record")
    return blob


def write_record(base, rec: dict, now: datetime, keep_days: int) -> None:
    from .data_loader import atomic_write_json
    cut = now - timedelta(days=keep_days)
    keep = [d for d in rec["drafts"] if datetime.fromisoformat(d["drafted_at"]) >= cut]
    atomic_write_json(Path(base) / RECORD_REL, {"schema": SCHEMA, "drafts": keep})


def _fold(name) -> str:
    from .move_ledger import _fold as f
    return f(str(name))


def latest_by_player(rec: dict) -> dict:
    """{folded name: his newest draft}."""
    out = {}
    for d in sorted(rec["drafts"], key=lambda d: d["drafted_at"]):
        out[_fold(d["player"])] = d
    return out


def merge_states(rec: dict, states: list) -> int:
    """The Worker's states (GET /injury_drafts) onto the record's drafts, by key. Returns how many changed."""
    by_key = {str(s.get("key")): s for s in states if isinstance(s, dict)}
    n = 0
    for d in rec["drafts"]:
        s = by_key.get(d.get("key"))
        if not s:
            continue
        new = {"worker_state": s.get("state"), "code": s.get("code"), "worker_reason": s.get("reason")}
        if any(d.get(k) != v for k, v in new.items()):
            d.update(new)
            n += 1
    return n


# =============================================================================
# the facts (read only)
# =============================================================================

def _tag(t) -> str:
    from .absence import normalised_tag
    return normalised_tag(t)


def _date(text) -> Optional[date]:
    try:
        return date.fromisoformat(str(text)[:10])
    except (TypeError, ValueError):
        return None


def tag_since(records: list, name: str, tag: str) -> Optional[str]:
    """The league day of the earliest record of his unbroken streak of `tag` ending with the latest record
    (o_nudge.o_since's rule, for any tag), or None."""
    from .data_loader import PlayerIndex
    start = None
    for r in sorted(records, key=lambda r: r["taken_at"], reverse=True):
        t = r.get("tags") or {}
        got = PlayerIndex(dict(t.get("rostered") or {})).get(name)
        if got is None:
            got = PlayerIndex(dict(t.get("free_agents") or {})).get(name)
        if got is None or _tag(got) != tag:
            break
        start = r["league_day"]
    return start


def facts(base, now: datetime, *, records: list = None, report: dict = None, cfg_full: dict = None) -> dict:
    """What the engine already knows, read from state (nothing fetched, nothing written):
    {"today", "week", "run_id", "pool": {name: {...}}, "entries", "plays", "report_ok"}."""
    import pandas as pd
    from . import nba_injury_report as nr, o_nudge, tag_records
    from .data_loader import PlayerIndex
    base = Path(base)
    today = now.date()
    records = records if records is not None else tag_records.read(base)
    if not records:
        raise ValueError("no tag record yet: nothing to draft from")
    row = max(records, key=lambda r: datetime.fromisoformat(r["taken_at"]))
    t = row.get("tags") or {}
    raw_r = dict(t.get("rostered") or {})
    raw_fa = dict(t.get("free_agents") or {})
    unconf = tag_records.unconfirmed(row)
    notes = PlayerIndex(dict(t.get("notes") or {}))
    blob = json.loads((base / "config" / "INJURY_OVERRIDES.json").read_text(encoding="utf-8"))
    entries = PlayerIndex({str(e["player_name"]): e for e in blob.get("players") or []})
    plays = PlayerIndex({str(e["player_name"]): e for e in blob.get("plays") or []})
    rosters = json.loads((base / "config" / "ROSTERS.json").read_text(encoding="utf-8")).get("rosters") or {}
    owner = PlayerIndex({str(n): m for m, names in rosters.items() for n in names})
    frame = pd.read_excel(base / "data" / "PLAYERLIST.xlsx")
    pl = {str(r["player_name"]): r for r in frame.to_dict("records") if isinstance(r.get("player_name"), str)}
    plx = PlayerIndex({n: n for n in pl})
    fa_min = o_nudge.config(cfg_full)["fa_min"]
    if report is None:
        lat = nr.latest(base)
        rep = lat["report"] if lat["attempt"] and lat["attempt"].get("outcome") == "ok" else None
    else:
        rep = report
    rep_by = {}
    for e in (rep or {}).get("entries") or []:
        g = _date(e.get("game_date"))
        if g is None or g < today:
            continue
        rep_by.setdefault(_fold(e.get("player")), []).append({"status": str(e.get("status") or ""),
                                                              "game_date": g.isoformat(),
                                                              "reason": str(e.get("reason") or "")})
    pool = {}

    def add(name, tag, scope):
        p = plx.get(name)
        row_ = pl.get(p) if p else None
        fppg = float(row_["projectedFPPG"]) if row_ is not None and row_.get("projectedFPPG") == row_.get(
            "projectedFPPG") else None
        if scope == "free agent" and (fppg is None or fppg < fa_min):
            return
        nt = notes.get(name) or {}
        pool[name] = {"player": name, "scope": scope, "owner": owner.get(name) if scope == "rostered" else None,
                      "tag": _tag(tag), "unconfirmed": unconf.get(name) is not None,
                      "nba_team": (str(row_["player_nba_team"]) if row_ is not None else None),
                      "fppg": fppg, "yahoo_note": str(nt.get("injury_note") or "") or None,
                      "yahoo_status": str(nt.get("status_full") or "") or None,
                      "report": sorted(rep_by.get(_fold(name), []), key=lambda x: x["game_date"]),
                      "entry": entries.get(name), "plays": plays.get(name) is not None}
    for n, tg in raw_r.items():
        add(n, tg, "rostered")
    for n, tg in raw_fa.items():
        if n not in pool:
            add(n, tg, "free agent")
    for n, v in pool.items():
        v["since"] = tag_since(records, n, v["tag"]) or row["league_day"]
    return {"today": today, "week": int(row.get("week") or 0), "tag_run": row["run_id"], "pool": pool,
            "report_ok": rep is not None}


# =============================================================================
# who
# =============================================================================

def _report_first(c: dict, statuses, *, injury_only=False, on_or_after: date = None, before: date = None):
    for r in c["report"]:
        g = date.fromisoformat(r["game_date"])
        if r["status"] not in statuses:
            continue
        if injury_only and not INJURY_REASON.match(r["reason"]):
            continue
        if on_or_after is not None and g < on_or_after:
            continue
        if before is not None and g >= before:
            continue
        return r
    return None


def _md(d: date) -> str:
    return f"{d.month:02d}-{d.day:02d}"


def trigger_of(c: dict, today: date, due_days: int):
    """(kind "new" | "update", trigger code, why) for a pool player tonight, or None."""
    e = c["entry"]
    if e is None:
        if c["plays"]:
            return None                                  # Nick ruled he plays (IA1)
        if c["tag"] == "OFS":
            return "new", "tag-ofs", "Yahoo has him out for the season, with no injury entry"
        if c["tag"] == "O" and not c["unconfirmed"]:
            return "new", "tag-o", f"Yahoo has had him O since {_md(date.fromisoformat(c['since']))}, with no injury entry"
        r = _report_first(c, ("Out",), injury_only=True)
        if r:
            return "new", "report-out", (f"the NBA report has him Out on {_md(date.fromisoformat(r['game_date']))} "
                                         f"({r['reason'][:80]}), with no injury entry")
        return None
    rd = _date(e.get("return_date"))
    if rd is None:                                       # an out-for-season entry
        if c["tag"] not in OUT_TAGS:
            return "update", "tag-plays", f"Yahoo has him {c['tag']}; his entry has him out for the season"
        r = _report_first(c, PLAYS_STATUSES)
        if r:
            return "update", "report-plays", (f"the NBA report has him {r['status']} on "
                                              f"{_md(date.fromisoformat(r['game_date']))}; his entry has him out "
                                              "for the season")
        return None
    r = _report_first(c, PLAYS_STATUSES, before=rd)
    if r:
        return "update", "report-plays", (f"the NBA report has him {r['status']} on "
                                          f"{_md(date.fromisoformat(r['game_date']))}, before his entry's return {_md(rd)}")
    r = _report_first(c, ("Out",), injury_only=True, on_or_after=rd)
    if r:
        return "update", "report-out", (f"the NBA report has him Out on {_md(date.fromisoformat(r['game_date']))}, "
                                        f"on or after his entry's return {_md(rd)}")
    if c["tag"] in ("HEALTHY", "P") and rd > today:
        return "update", "tag-plays", f"Yahoo has him {c['tag'].lower() if c['tag'] == 'HEALTHY' else 'P'} but his entry keeps him out until {_md(rd)}"
    if c["tag"] in OUT_TAGS and (rd - today).days <= due_days:
        what = "passed" if rd < today else "is due"
        return "update", "due", f"his entry's return {_md(rd)} {what} and Yahoo still has him {c['tag']}"
    return None


def signature(c: dict, kind: str, code: str) -> dict:
    e = c["entry"] or {}
    rep = c["report"][0]["status"] if c["report"] else None
    return {"kind": kind, "trigger": code, "tag": c["tag"], "report": rep,
            "entry_return": e.get("return_date") if c["entry"] is not None else None}


def blocked_by(last: Optional[dict], c: dict, sig: dict, now: datetime) -> Optional[str]:
    """Why his newest draft keeps him from a new one tonight, or None."""
    if last is None:
        return None
    st = last.get("worker_state")
    live = datetime.fromisoformat(last["valid_until"]) > now if last.get("valid_until") else False
    if last.get("status") == "card" and (st in OPEN_STATES or (st is None and last.get("pushed") and live)):
        return "his card is open"
    if last.get("status") == "card" and not last.get("pushed") and live:
        return "his card waits to be sent" if last.get("signature") == sig else None
    if st == "cancelled":
        return "you cancelled his last draft (until his tag changes)" if last.get("tag") == c["tag"] else None
    if last.get("status") in ("failed", "cap"):
        return None                                      # nothing came back: try again
    return "nothing changed since his last draft" if last.get("signature") == sig else None


def candidates(fx: dict, rec: dict, cfg: dict, now: datetime) -> tuple:
    """([candidate], [(player, why blocked)]), candidates in order: rostered before free agents, newest
    tag streak first, then the name. Not capped here (run() takes per_night)."""
    last = latest_by_player(rec)
    out, blocked = [], []
    for name, c in fx["pool"].items():
        t = trigger_of(c, fx["today"], cfg["due_days"])
        if t is None:
            continue
        kind, code, why = t
        sig = signature(c, kind, code)
        b = blocked_by(last.get(_fold(name)), c, sig, now)
        if b:
            blocked.append((name, b))
            continue
        out.append({**c, "kind": kind, "trigger": code, "why": why, "signature": sig})
    out.sort(key=lambda c: (c["scope"] != "rostered", -date.fromisoformat(c["since"]).toordinal(), c["player"]))
    return out, sorted(blocked)


# =============================================================================
# the model
# =============================================================================

SYSTEM = ("You check NBA injury news for the commissioner of a small fantasy basketball league. Search the web for "
          "the newest reporting on one player's injury and his expected return, then answer with ONE JSON object and "
          "nothing else: no preamble, no code fence.")

RULES = """Rules:
1. Use only what your search results say. Every source you list must be a page your search returned; number them 1, 2, ...
2. return.kind:
   - "date": a source states a specific return date or game. Give "date" as YYYY-MM-DD.
   - "range": a source states a duration ("two to three weeks", "at least a month"). Give "low" and "high" as numbers
     (high null for "at least"), "unit" ("days" or "weeks") and "from" (YYYY-MM-DD: the date the source counts from, usually
     its own date or the injury's). Do NOT turn a duration into a date yourself.
   - "season": a source says he is out for the rest of the season.
   - "unknown": no timeline in the sources ("day-to-day", "no timetable"). A re-evaluation date is NOT a return date: answer
     unknown and say so in the reason.
3. return.source: the number of the source the timeline comes from; return.quote: its exact words giving the timeline (at most
   25 words). Both empty for "unknown".
4. Prefer the newest reporting. When sources disagree, follow the newest team announcement or national reporter and say so in
   the reason.
5. injury: the injury in a few words ("left hamstring strain"), no commas; null if no source names it.
6. reason: one short sentence for the commissioner. confidence: "high", "medium" or "low".

The JSON object:
{"injury": "...", "return": {"kind": "date|range|season|unknown", "date": null, "low": null, "high": null, "unit": null,
 "from": null, "source": null, "quote": ""}, "reason": "...", "sources": [{"n": 1, "title": "...", "outlet": "...",
 "date": "YYYY-MM-DD", "url": "https://..."}], "confidence": "medium"}"""


def prompt(c: dict, today: date) -> str:
    lines = [f"Today is {today.isoformat()} (US Pacific).", f"Player: {c['player']}"
             + (f" ({c['nba_team']})" if c.get("nba_team") else ""),
             f"Yahoo's status: {c.get('yahoo_status') or c['tag']}" + (f"; Yahoo's note: {c['yahoo_note']}"
                                                                     if c.get("yahoo_note") else "")]
    for r in c["report"][:3]:
        lines.append(f"NBA official injury report: {r['status']} for the game on {r['game_date']}"
                     + (f" ({r['reason']})" if r["reason"] else ""))
    e = c.get("entry")
    if e is not None:
        lines.append("The league's current injury entry for him: "
                     + (f"back {e['return_date']}" if e.get("return_date") else "out for the season")
                     + (f" (notes: {e['notes']})" if e.get("notes") else "")
                     + ". Check whether the news still supports it.")
    lines.append(f"Why we're asking: {c['why']}.")
    return "\n".join(lines) + "\n\n" + RULES


def searched_results(messages: list) -> dict:
    """{normalised url: {"url", "title", "page_age"}} of every web search result the API returned in this
    conversation (the assistant turns' web_search_tool_result blocks)."""
    out = {}
    for m in messages:
        if m.get("role") != "assistant" or not isinstance(m.get("content"), list):
            continue
        for b in m["content"]:
            if b.get("type") != "web_search_tool_result" or not isinstance(b.get("content"), list):
                continue
            for r in b["content"]:
                if isinstance(r, dict) and r.get("type") == "web_search_result" and isinstance(r.get("url"), str):
                    out[norm_url(r["url"])] = {"url": r["url"], "title": str(r.get("title") or ""),
                                               "page_age": r.get("page_age")}
    return out


def norm_url(u: str) -> str:
    u = str(u or "").strip()
    u = u.split("#", 1)[0]
    return u[:-1] if u.endswith("/") else u


def parse_json(text: str) -> dict:
    t = str(text or "").strip()
    i, j = t.find("{"), t.rfind("}")
    if i < 0 or j <= i:
        raise ValueError("the answer has no JSON object")
    v = json.loads(t[i:j + 1])
    if not isinstance(v, dict):
        raise ValueError("the answer isn't a JSON object")
    return v


def _clean(text, n: int) -> str:
    s = re.sub(r"\s+", " ", str(text or "")).strip()
    return s if len(s) <= n else s[:n - 1].rstrip() + "\N{HORIZONTAL ELLIPSIS}"


def _quote(text) -> str:
    w = str(text or "").split()
    return " ".join(w) if len(w) <= QUOTE_WORDS else " ".join(w[:QUOTE_WORDS]) + " \N{HORIZONTAL ELLIPSIS}"


def _num(v):
    if isinstance(v, bool) or not isinstance(v, (int, float)) or v <= 0 or v > 400:
        return None
    return v


def check_answer(ans: dict, searched: dict, today: date) -> dict:
    """The model's answer, checked (the accuracy rules in the docstring). Returns {"injury", "kind",
    "date" (ISO or None: the ENGINE's), "estimate" ("estimate" | "at least" | None), "basis", "quote",
    "sources" (counted only), "reason", "confidence", "problems": [str], "no_source": bool}."""
    problems = []
    srcs, by_n = [], {}
    for s in (ans.get("sources") or [])[:MAX_SOURCES * 2]:
        if not isinstance(s, dict):
            continue
        url = str(s.get("url") or "")
        hit = searched.get(norm_url(url))
        if not url.startswith("https://") or hit is None:
            problems.append("a source that wasn't in the search results was dropped")
            continue
        row = {"title": _clean(s.get("title") or hit["title"], 160), "outlet": _clean(s.get("outlet"), 60),
               "date": (str(s.get("date"))[:10] if _date(s.get("date")) else (str(hit.get("page_age") or "")[:40]
                                                                              or None)),
               "url": hit["url"]}
        if len(srcs) < MAX_SOURCES:
            srcs.append(row)
            if isinstance(s.get("n"), int):
                by_n[s["n"]] = row
    ret = ans.get("return") if isinstance(ans.get("return"), dict) else {}
    kind = ret.get("kind") if ret.get("kind") in KINDS else "unknown"
    if ret.get("kind") not in KINDS:
        problems.append(f"the answer's return kind {ret.get('kind')!r} isn't one of {KINDS}: read as unknown")
    quote = _quote(ret.get("quote"))
    out = {"injury": _clean(re.sub(r"[,\n]", " ", str(ans.get("injury") or "")), INJURY_CHARS) or None,
           "kind": kind, "date": None, "estimate": None, "basis": None, "quote": None, "sources": srcs,
           "reason": _clean(ans.get("reason"), REASON_CHARS) or None,
           "confidence": ans.get("confidence") if ans.get("confidence") in ("high", "medium", "low") else None,
           "problems": problems, "no_source": False}
    if kind == "unknown":
        return out
    cited = by_n.get(ret.get("source")) if isinstance(ret.get("source"), int) else None
    if cited is None or not quote:
        out["no_source"] = True
        problems.append("its timeline had no source from the search results, or no quote: no source, no date")
        return out
    out["quote"] = quote
    out["cited"] = cited["url"]
    if kind == "season":
        out["basis"] = "out for the season"
        return out
    if kind == "date":
        d = _date(ret.get("date"))
        if d is None:
            out["no_source"] = True
            problems.append(f"the date {ret.get('date')!r} isn't YYYY-MM-DD")
            return out
        out["date"], out["basis"] = d.isoformat(), f"back {_md(d)}"
        return out
    low, high = _num(ret.get("low")), _num(ret.get("high")) if ret.get("high") is not None else None
    unit, frm = ret.get("unit"), _date(ret.get("from"))
    if low is None or unit not in ("days", "weeks") or frm is None or (ret.get("high") is not None and high is None) \
            or (high is not None and high < low) or frm > today or frm < today - timedelta(days=60):
        out["no_source"] = True
        problems.append("its range isn't low/high/unit/from as asked (from within the last 60 days)")
        return out
    k = 7 if unit == "weeks" else 1
    end = high if high is not None else low
    d = frm + timedelta(days=int(-(-float(end) * k // 1)))       # the LATER end, whole days, rounded up
    rng = f"{_n(low)}-{_n(high)} {unit}" if high is not None else f"at least {_n(low)} {unit}"
    out.update(date=d.isoformat(), estimate="estimate" if high is not None else "at least",
               basis=f"{rng} from {_md(frm)}")
    return out


def _n(v) -> str:
    return str(int(v)) if float(v).is_integer() else f"{v:g}"


def entry_line(c: dict, ck: dict, today: date) -> tuple:
    """(status, line or None, why_not or None, return_text) -- status "card" (a card to push), "unchanged"
    (an update whose news date is his entry's) or "no-date" (an update with nothing to change)."""
    name = (c.get("entry") or {}).get("player_name") or c["player"]
    if ck["kind"] == "unknown":
        if c["kind"] == "update":
            return "no-date", None, None, "No return date in the news"
        return "card", None, "No return date in the news yet: nothing to save.", "No return date in the news"
    if ck["no_source"]:
        return "card", None, "No source, no date: the timeline had no source from the search.", "No source"
    if ck["kind"] == "season":
        if c["kind"] == "update":
            return ("card", None, "The news has him out for the season: remove his entry, then add it with "
                    "'out for season'.", "Out for the season")
        notes = f" {ck['injury']}" if ck["injury"] else ""
        return "card", f"Injury: {c['player']}{notes}, out for season", None, "Out for the season"
    d = date.fromisoformat(ck["date"])
    rt = f"Back {d:%a} {_md(d)}" + (f" ({ck['estimate']}: {ck['basis']})" if ck["estimate"] else "")
    if c["kind"] == "update":
        if c["entry"].get("return_date") == ck["date"]:
            return "unchanged", None, None, rt
        return "card", f"Injury: {name} back {d.month:02d}/{d.day:02d}", None, rt
    bits = [ck["injury"]] if ck["injury"] else []
    if ck["estimate"]:
        bits.append(f"(est. {ck['basis']})")            # "(est. 2-3 weeks from 12-05)", "(est. at least 4 weeks ...)"
    notes = (" " + " ".join(bits)) if bits else ""
    line = f"Injury: {c['player']}{notes}, back {d.month:02d}/{d.day:02d}"
    if len(line) > LINE_CHARS:
        line = f"Injury: {c['player']}, back {d.month:02d}/{d.day:02d}"
    return "card", line, None, rt


def _apply_entry():
    sp = str(ROOT / "scripts")
    if sp not in sys.path:
        sys.path.insert(0, sp)
    import apply_entry                                  # noqa: E402 -- the phone path's own module
    return apply_entry


def precheck(base, line: str, now: datetime) -> Optional[str]:
    """None when `line` passes the phone path's own checks (phone_entries.parse_title, then
    apply_entry.injury_change -> overrides.py's add/set-return: the name, the date in the season and not
    past, the entry's existence); else the refusal's words. WRITES NOTHING."""
    from . import injury_entries as ie, phone_entries as pe
    ae = _apply_entry()
    try:
        p = pe.parse_title(line)
        if p.get("kind") != "injury" or p.get("form") not in ("add", "season", "set-return"):
            return "the draft isn't a new entry or a return date"
        ae.injury_change(Path(base), p, created_at=now, now=now, by="ID1 pre-check", issue=None)
    except (pe.TitleRefused, ie.EntryRefused) as e:
        return str(e).split("\n\n")[0].strip()
    return None


def drafts_spend(log, now: datetime) -> float:
    ym = now.strftime("%Y-%m")
    return round(sum(float(r.get("usd") or 0) for r in log.rows()
                     if str(r.get("at", ""))[:7] == ym and str(r.get("call", "")).startswith(CALL)), 6)


def ask_one(client, api: dict, c: dict, today: date, *, log, now_fn, run_id: str, week: int, cap: float,
            key: str = None) -> tuple:
    """(answer text, searched results, usd). Raises CapRefused (either cap) or ApiError."""
    from . import auto_newsletter_api as ana
    text = prompt(c, today)
    req = {"system": [{"type": "text", "text": SYSTEM}],
           "tools": [{"type": "web_search_20250305", "name": "web_search", "max_uses": api["web_search_max_uses"]}],
           "messages": [{"role": "user", "content": [{"type": "text", "text": text}]}],
           "max_tokens": api["max_tokens"]["injury"]}
    worst = ana.worst_case_usd(req, api["prices"], api["web_search_max_uses"])
    spent = drafts_spend(log, now_fn())
    if spent + worst > cap:
        raise ana.CapRefused(f"{CALL}: this month's drafts spend is ${spent:.2f}; this call could cost up to "
                             f"${worst:.2f}, which would pass the drafts' ${cap:.2f} share "
                             "(injury_drafts.monthly_cap_usd). Nothing was sent.")
    conv = ana.Conversation(client, api, system=SYSTEM, uploads=[], usage_log=log, now=now_fn, run=run_id,
                            week=week, echo=lambda *_a, **_k: None, key=key)
    out = conv.ask(text, CALL, "injury")
    return out, searched_results(conv.messages), conv.usd


# =============================================================================
# the Worker
# =============================================================================

def worker_env(env=None) -> tuple:
    import os
    env = os.environ if env is None else env
    return env.get("GM_WORKER_URL", ""), env.get("GM_UPLOAD_TOKEN", "")


def fetch_states(url: str, token: str) -> list:
    from .gm_issue import JobError, _call
    try:
        j = _call("GET", url, token, "/injury_drafts")
    except JobError as e:
        raise WorkerUnavailable(str(e)) from None
    rows = j.get("drafts")
    if not isinstance(rows, list):
        raise WorkerUnavailable("the Worker's drafts are malformed")
    return rows


def card_payload(d: dict) -> dict:
    """What the Worker stores for a card (no answer text beyond the checked fields)."""
    ck = d.get("checked") or {}
    return {"key": d["key"], "player": d["player"], "scope": d["scope"], "owner": d.get("owner"),
            "draft_kind": d["kind"], "trigger": d["why"], "line": d.get("line"), "saveable": bool(d.get("line")),
            "why_not": d.get("why_not"), "injury": ck.get("injury"), "return_text": d.get("return_text"),
            "quote": ck.get("quote"), "reason": ck.get("reason"), "sources": ck.get("sources") or [],
            "confidence": ck.get("confidence"), "drafted_at": d["drafted_at"], "valid_until": d["valid_until"]}


def push(url: str, token: str, manager: str, cards: list, built_at: str) -> dict:
    from .gm_issue import JobError, _call
    try:
        return _call("POST", url, token, "/injury_drafts",
                     {"manager": manager, "drafts": [card_payload(d) for d in cards], "built_at": built_at})
    except JobError as e:
        raise WorkerUnavailable(str(e)) from None


# =============================================================================
# the step
# =============================================================================

def draft_key(player: str, sig: dict, at: datetime) -> str:
    return hashlib.sha256(json.dumps([_fold(player), sig, at.isoformat()], sort_keys=True).encode()).hexdigest()[:12]


def run(base, now: datetime, *, run_id: str, week: int = None, client=None, env=None, dry_run: bool = False,
        cfg_full: dict = None, records: list = None, report: dict = None, echo=None, clock=time.monotonic) -> dict:
    """The nightly step. Returns {"detail", "candidates", "blocked", "drafted", "cards", "usd", "notes",
    "drafts": [{player, status, saveable}]}. Never writes in a dry run (no Worker, no API: candidates only).
    Raises only on a config error or a broken record; the Worker and the API are soft (named in "notes")."""
    from . import auto_newsletter_api as ana
    base = Path(base)
    cfg = config(cfg_full)
    out = {"candidates": 0, "blocked": 0, "drafted": 0, "cards": 0, "usd": 0.0, "notes": [], "drafts": []}
    if cfg["mode"] == "off" and not dry_run:
        out["detail"] = "off (injury_drafts.mode)"
        return out
    t0 = clock()
    rec = read_record(base)
    url, token = worker_env(env)
    if not dry_run:
        if not url or not token:
            out["detail"] = "no drafts: the GM Worker isn't configured (GM_WORKER_URL, GM_UPLOAD_TOKEN)"
            return out
        try:
            changed = merge_states(rec, fetch_states(url, token))
        except WorkerUnavailable as e:
            out["detail"] = f"no drafts: the GM Worker's draft states couldn't be read ({e})"
            return out
        if changed:
            out["notes"].append(f"{changed} card state(s) read back")
    fx = facts(base, now, records=records, report=report, cfg_full=cfg_full)
    if not fx["report_ok"]:
        out["notes"].append("no NBA report read: tags only")
    cands, blocked = candidates(fx, rec, cfg, now)
    out["candidates"], out["blocked"] = len(cands), len(blocked)
    out["candidate_list"] = [{"player": c["player"], "scope": c["scope"], "kind": c["kind"], "trigger": c["trigger"]}
                             for c in cands]
    out["blocked_list"] = [{"player": n, "why": w} for n, w in blocked]
    if dry_run:
        out["detail"] = (f"dry run: {len(cands)} candidate(s), {len(blocked)} held back; "
                         + "; ".join(f"{c['player']} ({c['kind']}: {c['trigger']})" for c in cands[:cfg["per_night"]]))
        return out
    from .data_loader import COMMISSIONER
    if not COMMISSIONER:
        raise InjuryDraftsConfigError("the league config names no commissioner: the drafts have no reader")
    api = api_config(cfg, cfg_full)
    log = ana.UsageLog(base / ana.USAGE_REL)
    try:
        key = ana.read_key(env)                          # read here so every message is redacted with it
    except ana.ApiError as e:
        out["detail"] = f"no drafts: {e}"
        return out
    if client is None:
        client = ana.Client(key)
    week = fx["week"] if week is None else week
    to_push = [d for d in rec["drafts"] if d.get("status") == "card" and not d.get("pushed")
               and datetime.fromisoformat(d["valid_until"]) > now]
    for c in cands[:cfg["per_night"]]:
        if clock() - t0 > cfg["step_budget_s"]:
            out["notes"].append(f"stopped at the step's budget ({cfg['step_budget_s']} s): the rest wait for tomorrow")
            break
        at = now
        d = {"key": draft_key(c["player"], c["signature"], at), "player": c["player"], "scope": c["scope"],
             "owner": c.get("owner"), "kind": c["kind"], "trigger": c["trigger"], "why": c["why"],
             "signature": c["signature"], "tag": c["tag"], "drafted_at": at.isoformat(timespec="seconds"),
             "valid_until": (at + timedelta(days=cfg["valid_days"])).isoformat(timespec="seconds"),
             "run_id": run_id, "line": None, "why_not": None, "pushed": False, "usd": 0.0}
        try:
            text, searched, usd = ask_one(client, api, c, fx["today"], log=log, now_fn=lambda: now, run_id=run_id,
                                          week=week, cap=cfg["monthly_cap_usd"], key=key)
        except ana.CapRefused as e:
            d.update(status="cap", error=str(e))
            out["notes"].append(f"stopped: {e}")
            rec["drafts"].append(d)
            break
        except ana.ApiError as e:
            d.update(status="failed", error=ana.redact(str(e), key))
            out["notes"].append(f"{c['player']}: the call failed ({d['error']})")
            rec["drafts"].append(d)
            continue
        d["usd"] = usd
        out["usd"] = round(out["usd"] + usd, 6)
        out["drafted"] += 1
        try:
            ck = check_answer(parse_json(text), searched, fx["today"])
        except (ValueError, json.JSONDecodeError) as e:
            d.update(status="bad-answer", error=f"the answer couldn't be read ({e})")
            rec["drafts"].append(d)
            out["drafts"].append({"player": c["player"], "status": "bad-answer", "saveable": False})
            continue
        d["checked"] = ck
        status, line, why_not, rt = entry_line(c, ck, fx["today"])
        d.update(status=status, return_text=rt)
        if line:
            refusal = precheck(base, line, now)
            if refusal:
                d["refused_line"] = line                 # the record keeps what failed; the card can't save it
                why_not, line = f"Not saveable: {refusal}", None
        d.update(line=line, why_not=why_not)
        rec["drafts"].append(d)
        out["drafts"].append({"player": c["player"], "status": status, "saveable": bool(line)})
        if status == "card":
            to_push.append(d)
    if to_push:
        try:
            ans = push(url, token, COMMISSIONER, to_push, now.isoformat(timespec="seconds"))
            for d in to_push:
                d["pushed"] = True
            out["cards"] = len(to_push)
            if isinstance(ans, dict) and ans.get("superseded"):
                out["notes"].append(f"{ans['superseded']} older card(s) superseded")
        except WorkerUnavailable as e:
            out["notes"].append(f"the cards weren't sent ({e}): the next run sends them")
    write_record(base, rec, now, cfg["keep_days"])
    saved = sum(1 for x in out["drafts"] if x["saveable"])
    out["detail"] = (f"{len(cands)} candidate(s), {len(blocked)} held back; {out['drafted']} drafted "
                     f"(${out['usd']:.2f}), {out['cards']} card(s) sent, {saved} saveable"
                     + (": " + ", ".join(f"{x['player']} ({x['status']})" for x in out["drafts"]) if out["drafts"] else "")
                     + ("; " + "; ".join(out["notes"]) if out["notes"] else ""))
    return out
