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
  (modules/o_nudge.config: one definition of "the top free agents" for injury entries); and (AF1) every free agent
  with an injury entry, whatever his projection: an entry is checked as long as it stands.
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
      still has him O or OFS;
    - "recheck-entry" (AF1): his return date is further off than that and he is still out (Yahoo's O or
      OFS, or the report's injury Out): his news is looked at again on a schedule (below).
  NOT A CANDIDATE: a rest (a report Out whose reason isn't an injury: Rest, G League, Personal, ...).

WHEN HE IS CHECKED AGAIN (AF1, 12-16: check_due. Nick, 12-15: "make sure that this change makes that system
foolproof"; Jalen Johnson's 10-14 days news came the day after his cancelled "no date" card, and nothing looked
again). A card's state -- open, cancelled, expired, ignored, not sent -- never stops a re-check:
    - the FIRST TIME: never checked in this absence (an episode: no other Yahoo tag since);
    - CHANGED: something the engine tracks is new in it (his SIGNATURE: new or update, the trigger, his tag, the
      report, his entry's return date): at once;
    - NO DATE yet (the last check found no timeline, no source for one, or an unreadable answer): after
      recheck_no_date_days league days;
    - A DATE not saved (a new player): after recheck_dated_days;
    - AN ENTRY: after recheck_entry_days, counted from the last check or the entry's own last change; and at
      once when its return date has passed since the last check;
    - A RE-EVALUATION (the last check was "reeval"): on the first league day after the window's end
      (reeval_end), whatever the schedule says.
  Only a saved entry ends the first three (the entry's own schedule starts), or him no longer being a
  candidate. 0 turns a schedule off. Nobody is held back silently: every one is in "blocked_list", the run's
  line ("held back: ...") and the record's "last_run", with his reason or the day he is due.
  NO NAGGING (news_key, is_news): a check whose news is what he last saw -- the same return date, or the same
  "no date", or the date his entry already has -- sends no card: the draft is recorded with status "same", and
  its day starts the next interval.
  THE ORDER: the first-time checks, then the re-checks; rostered before free agents in each; then newest tag
  first (the re-checks: the longest unchecked first, so a full night never starves one), then the name.
  THE CAP: injury_drafts.per_night model calls a night; the rest are named and wait for the next one.

THE DRAFT (one call per player, on the newsletter's key and workspace: modules/auto_newsletter_api's
Conversation, so the usage log data/newsletter_usage.jsonl and the newsletter's monthly cap apply; plus
this step's own share, injury_drafts.monthly_cap_usd, counted from the same log's "injury draft" rows).
The model searches (web_search, max_uses injury_drafts.web_search_max_uses) and answers ONE JSON object:
    {"injury", "return": {"kind": date|range|season|reeval|unknown, "date", "low", "high", "unit", "from",
     "source", "quote"}, "reason", "sources": [{"n", "title", "outlet", "date", "url"}], "confidence"}
THE ACCURACY RULES (check_answer):
  - a source counts only if its URL is one the search returned in this call (the API's own results);
    any other is dropped and said;
  - NO SOURCE, NO DATE: a date, a range or "out for season" needs a counted source and its quote, or
    it is not saveable ("No source, no date");
  - NO TRUSTED SOURCE, NO DATE (AF2, Nick 12-16: Chet Holmgren "back 01/02" rested on statz.ai alone): the source
    the timeline is CITED from must be one of injury_drafts.trusted_domains or a subdomain of one (trusted_host, by
    the url's host: never by the outlet's name as the model gives it). Otherwise the answer is read as "unknown",
    with "no_trusted_source" and "outlet" (as_untrusted): no date, the "no date" re-check schedule, and a card that
    names the outlet. Only the cited source is judged: an untrusted citation is refused even when a trusted page in
    the results says the same. The prompt asks for a trusted citation; the engine makes the call. The other sources
    stay listed. The record's answers from before AF2 are read by the same rule when the next check is planned
    (candidates), so a refused date he has seen never hides the same date from a trusted outlet;
  - "unknown" is a valid answer: it drafts no date;
  - the MODEL NEVER COMPUTES A DATE from a duration: a range comes back as {low, high, unit, from} and
    the ENGINE makes the date: `from` + the LATER end ("2 to 3 weeks" from 12-05 = 12-26), marked
    "estimate" in the entry's notes and on the card; "at least N" uses N, marked "at least";
  - "reeval" (AF1 Part 4, Nick 12-16): a source gives only when he is RE-EVALUATED ("re-evaluated in 10-14
    days"). The engine's return date is the window's later end (or the stated day; kept as "reeval_end") plus
    injury_drafts.reeval_buffer_days ("a week AFTER the window ends, so we are erring on the conservative
    side"), marked "re-eval". A stated return date always beats it;
  - the quote is cut to QUOTE_WORDS words.
THE LINE (entry_line), in the phone grammar (modules/phone_entries):
    new, a date or range   Injury: <player> <injury>, back MM/DD
    new, season            Injury: <player> <injury>, out for season
    update, a date         Injury: <player> back MM/DD          (set-return; only when it differs)
  An update whose news date equals his entry's is "unchanged" (no card); an update with no date is
  "no date" (no card); an update to "out for season" is a card that can't be saved (no phone form turns
  a dated entry into a season one: remove it and add it).
  A saved update moves the date only (the phone grammar's set-return carries no notes): "re-eval" and "est." are
  then on the card, not in the entry's notes.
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

ID2 (claude/HANDOFF_ID2_EVERY_FLAG_A_GM_CARD_2026-12-11.md; Nick 12-11): EVERY OPEN FLAG ON THE HUB'S LINE IS ALSO
A CARD (modules/flag_cards; injury_drafts.flag_cards "on"). The step reads the latest run's returns block
(open_flags.latest_block: the nightly's Run step wrote it just before) and INJURY_OVERRIDES; open_flags.open_now
is the list. A passed return date for a player in the pool is ID1's "due" news check as before -- the free agents
below the stash threshold are added to the pool for it (facts(also=...)) -- but its result is FOLDED into the
flag's card (no separate draft card for him). Cards that need no call (inert, rest, keep) are outside the cap: the
cap (per_night) counts model calls only. With no key, the calls are skipped and the flag cards still go. The push
also renews the open flag cards (renew: their valid_until) and closes the cards whose flag closed (closed).
A flag "Keep it as is" quieted keeps its player in the pool, so his re-checks go on (AF1); news of a new date is
then an ordinary drafted card.
THE RECORD gains "last_run" (AF1: the night's counts and who was held back, and why), "flag_cards" (every flag card, its key, its flag's key, its choices, its state on the Worker,
which choice was saved) and "acks" (each "Keep it as is" saved: record_ack, from gm_moves.apply_injury).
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
from urllib.parse import urlsplit

ROOT = Path(__file__).resolve().parent.parent
RECORD_REL = Path("output") / "injury_drafts.json"
SCHEMA = 1
CALL = "injury draft"                     # the usage log's call name: this step's share is counted by it
QUOTE_WORDS = 25
INJURY_CHARS = 48
REASON_CHARS = 300
MAX_SOURCES = 5
LINE_CHARS = 256                          # a phone entry's limit (a GitHub issue title)
KINDS = ("date", "range", "season", "reeval", "unknown")
OUT_TAGS = ("O", "OFS")
PLAYS_STATUSES = ("Available", "Probable")
INJURY_REASON = re.compile(r"^\s*injury\s*/\s*illness", re.I)
OPEN_STATES = ("checked", "confirmed")    # the Worker's: a card waiting, or being saved
REQUIRED = ("mode", "per_night", "due_days", "valid_days", "effort", "max_tokens", "web_search_max_uses",
            "monthly_cap_usd", "step_budget_s", "keep_days", "flag_cards", "recheck_no_date_days",
            "recheck_dated_days", "recheck_entry_days", "reeval_buffer_days", "trusted_domains")
DOMAIN = re.compile(r"[a-z0-9-]+(\.[a-z0-9-]+)+")         # a trusted domain: bare and lower case ("nba.com")
EPISODE_GAP_DAYS = 7                      # a player Yahoo doesn't have O: checks further apart are two absences
ID1_FORMS = ("add", "season", "set-return")                       # a drafted entry (ID1)
CARD_FORMS = ("set-return", "remove", "rest", "rest-remove", "rest-no-entry")   # a flag card's choices (ID2)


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
    if out["flag_cards"] not in ("on", "off"):
        raise InjuryDraftsConfigError(f"injury_drafts.flag_cards must be \"on\" or \"off\", not "
                                      f"{out['flag_cards']!r}")
    if out["effort"] not in EFFORTS:
        raise InjuryDraftsConfigError(f"injury_drafts.effort must be one of {EFFORTS}, not {out['effort']!r}")
    for k, lo, hi in (("per_night", 1, 20), ("due_days", 0, 14), ("valid_days", 1, 7), ("max_tokens", 1024, 64000),
                      ("web_search_max_uses", 1, 10), ("step_budget_s", 30, 840), ("keep_days", 7, 365),
                      ("recheck_no_date_days", 0, 14), ("recheck_dated_days", 0, 30), ("recheck_entry_days", 0, 30),
                      ("reeval_buffer_days", 0, 60)):
        v = out[k]
        if isinstance(v, bool) or not isinstance(v, int) or not lo <= v <= hi:
            raise InjuryDraftsConfigError(f"injury_drafts.{k} must be an integer {lo}-{hi}, not {v!r}")
    cap = out["monthly_cap_usd"]
    if isinstance(cap, bool) or not isinstance(cap, (int, float)) or cap <= 0:
        raise InjuryDraftsConfigError(f"injury_drafts.monthly_cap_usd must be a positive number, not {cap!r}")
    out["monthly_cap_usd"] = float(cap)
    doms = out["trusted_domains"]
    if not isinstance(doms, list) or not doms:
        raise InjuryDraftsConfigError(f"injury_drafts.trusted_domains must be a list of domains, not {doms!r}")
    for d in doms:
        if not isinstance(d, str) or not DOMAIN.fullmatch(d) or d.startswith("www."):
            raise InjuryDraftsConfigError("injury_drafts.trusted_domains: each must be a bare domain like \"nba.com\" "
                                          f"(no https://, www. or path), not {d!r}")
    out["trusted_domains"] = list(doms)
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
    """The record: {"schema", "drafts", "flag_cards" (ID2), "acks" (ID2)}; the ID2 lists default empty (a
    record from before ID2)."""
    p = Path(base) / RECORD_REL
    if not p.is_file():
        return {"schema": SCHEMA, "drafts": [], "flag_cards": [], "acks": []}
    blob = json.loads(p.read_text(encoding="utf-8"))
    if blob.get("schema") != SCHEMA or not isinstance(blob.get("drafts"), list):
        raise ValueError(f"{RECORD_REL.as_posix()} is not a schema-{SCHEMA} drafts record")
    for k in ("flag_cards", "acks"):
        if not isinstance(blob.setdefault(k, []), list):
            raise ValueError(f"{RECORD_REL.as_posix()}: {k} is not a list")
    return blob


def write_record(base, rec: dict, now: datetime, keep_days: int) -> None:
    """Drafts older than keep_days go; a flag card goes once it is closed AND older than keep_days (an open
    flag's card stays while it is open); the acknowledgements stay (plan() drops them as their flags close)."""
    from .data_loader import atomic_write_json
    from .flag_cards import is_open
    cut = now - timedelta(days=keep_days)
    keep = [d for d in rec["drafts"] if datetime.fromisoformat(d["drafted_at"]) >= cut]
    cards = [c for c in rec.get("flag_cards") or [] if is_open(c, now)
             or datetime.fromisoformat(c["drafted_at"]) >= cut]
    atomic_write_json(Path(base) / RECORD_REL, {"schema": SCHEMA, "drafts": keep, "flag_cards": cards,
                                                "acks": list(rec.get("acks") or []),
                                                **({"last_run": rec["last_run"]} if rec.get("last_run") else {})})


def record_ack(base, key: str, code: str, at: datetime) -> dict:
    """ID2: "Keep it as is" saved on flag card `key` (gm_moves.apply_injury, receipt `code` at `at`): its flag goes
    quiet (open_flags.kept) until the flag's signature changes. {"verdict": "applied" | "already", "player",
    "flag_key"}. RAISES ValueError when the card isn't in the record (nothing written)."""
    from .data_loader import atomic_write_json
    rec = read_record(base)
    c = next((c for c in rec["flag_cards"] if c.get("key") == key), None)
    if c is None:
        raise ValueError("that card isn't in the drafts record (output/injury_drafts.json): nothing was kept")
    if any(a.get("code") == code for a in rec["acks"]):
        return {"verdict": "already", "player": c["player"], "flag_key": c["flag_key"]}
    rec["acks"].append({"flag_key": c["flag_key"], "player": c["player"], "kind": c["flag_kind"], "key": key,
                        "code": code, "at": at.isoformat(timespec="seconds")})
    atomic_write_json(Path(base) / RECORD_REL, rec)
    return {"verdict": "applied", "player": c["player"], "flag_key": c["flag_key"]}


def _fold(name) -> str:
    from .move_ledger import _fold as f
    return f(str(name))


def checks_by_player(rec: dict) -> dict:
    """{folded name: [his drafts that got an answer, oldest first]}: a failed call or a refused one (the cap) is
    no check -- nothing came back, so he is tried again the next night (AF1)."""
    out = {}
    for d in sorted(rec["drafts"], key=lambda d: d["drafted_at"]):
        if d.get("status") not in ("failed", "cap"):
            out.setdefault(_fold(d["player"]), []).append(d)
    return out


def merge_states(rec: dict, states: list) -> int:
    """The Worker's states (GET /injury_drafts) onto the record's drafts and (ID2) flag cards, by key; a flag
    card's saved choice too. Returns how many changed."""
    by_key = {str(s.get("key")): s for s in states if isinstance(s, dict)}
    n = 0
    for d in list(rec["drafts"]) + list(rec.get("flag_cards") or []):
        s = by_key.get(d.get("key"))
        if not s:
            continue
        new = {"worker_state": s.get("state"), "code": s.get("code"), "worker_reason": s.get("reason")}
        if d.get("card") == "flag":
            new["choice"] = s.get("choice")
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


def tag_index(records: list) -> list:
    """[(taken_at, league_day, the rostered tags, the free agents')], newest first, the tags as PlayerIndexes: built
    once a night (AF1: tag_since rebuilt them for every player, 22 s on 12-16's records)."""
    from .data_loader import PlayerIndex
    out = []
    for r in sorted(records, key=lambda r: r["taken_at"], reverse=True):
        t = r.get("tags") or {}
        out.append((r["taken_at"], r["league_day"], PlayerIndex(dict(t.get("rostered") or {})),
                    PlayerIndex(dict(t.get("free_agents") or {}))))
    return out


def _tag_in(ros, fas, name: str):
    got = ros.get(name)
    return fas.get(name) if got is None else got


def tag_since(index: list, name: str, tag: str) -> Optional[str]:
    """The league day of the earliest record of his unbroken streak of `tag` ending with the latest record
    (o_nudge.o_since's rule, for any tag), or None. index: tag_index's."""
    start = None
    for _at, day, ros, fas in index:
        got = _tag_in(ros, fas, name)
        if got is None or _tag(got) != tag:
            break
        start = day
    return start


def episode_start(index: list, name: str, tag: str) -> Optional[str]:
    """AF1: when his absence as Yahoo has it now began: the taken_at of the first record after the latest one with
    ANOTHER tag (a record that doesn't list him says nothing), or None when no record has another. His drafts
    from before it are another absence's. index: tag_index's."""
    start = None
    for at, _day, ros, fas in index:
        got = _tag_in(ros, fas, name)
        if got is None:
            continue
        if _tag(got) != tag:
            return start
        start = at
    return None


def facts(base, now: datetime, *, records: list = None, report: dict = None, cfg_full: dict = None,
          also=()) -> dict:
    """What the engine already knows, read from state (nothing fetched, nothing written):
    {"today", "week", "run_id", "pool": {name: {...}}, "entries", "plays", "report_ok", "raw_rostered",
    "raw_free_agents" (None: the tag record has no free-agent list)}. also (ID2): free agents in the pool
    whatever their projection (a passed return date's flag: its news check)."""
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
    also_x = PlayerIndex({str(n): True for n in also or ()})

    def add(name, tag, scope):
        p = plx.get(name)
        row_ = pl.get(p) if p else None
        fppg = float(row_["projectedFPPG"]) if row_ is not None and row_.get("projectedFPPG") == row_.get(
            "projectedFPPG") else None
        if scope == "free agent" and (fppg is None or fppg < fa_min) and also_x.get(name) is None \
                and entries.get(name) is None:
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
    index = tag_index(records)
    for n, v in pool.items():
        v["since"] = tag_since(index, n, v["tag"]) or row["league_day"]
        v["episode"] = episode_start(index, n, v["tag"]) if v["tag"] in OUT_TAGS or v["report"] else None
    return {"today": today, "week": int(row.get("week") or 0), "tag_run": row["run_id"], "pool": pool,
            "report_ok": rep is not None, "raw_rostered": list(raw_r),
            "raw_free_agents": list(raw_fa) if "free_agents" in t else None}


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
    if (rd - today).days > due_days and (c["tag"] in OUT_TAGS or _report_first(c, ("Out",), injury_only=True)):
        return "update", "recheck-entry", (f"his entry has him back {_md(rd)}: the news is checked again while "
                                           "he's out")                       # AF1 (check_due says which night)
    return None


def signature(c: dict, kind: str, code: str) -> dict:
    e = c["entry"] or {}
    rep = c["report"][0]["status"] if c["report"] else None
    return {"kind": kind, "trigger": code, "tag": c["tag"], "report": rep,
            "entry_return": e.get("return_date") if c["entry"] is not None else None}


def _sig_key(s: Optional[dict]) -> dict:
    """A signature as "changed" compares it: the report listing a player Out whom Yahoo already has O says nothing
    new (its games come and go from night to night); any other status does."""
    s = dict(s or {})
    if s.get("report") == "Out" and s.get("tag") in OUT_TAGS:
        s["report"] = None
    return s


def _league_day(text, now: datetime) -> Optional[date]:
    """The league day of an ISO time (a record's, an entry's updated_at), or None."""
    try:
        at = datetime.fromisoformat(str(text))
    except (TypeError, ValueError):
        return None
    return (at.astimezone(now.tzinfo) if at.tzinfo is not None else at).date()


def no_timeline(d: dict) -> bool:
    """Whether a check found nothing to date him by: no timeline in the news, none with a source, or an answer
    that couldn't be read."""
    ck = d.get("checked") or {}
    return not ck or ck.get("kind") == "unknown" or bool(ck.get("no_source"))


def news_key(ck: Optional[dict]) -> Optional[tuple]:
    """What a check's news says, as no-nagging compares it (AF1 rule 4: "a different return date or kind", never
    the text): ("season",), ("date", ISO) for any dated kind, None for no timeline."""
    ck = ck or {}
    if ck.get("no_source"):
        return None
    if ck.get("kind") == "season":
        return ("season",)
    return ("date", ck["date"]) if ck.get("date") else None


def _kind(d: dict) -> Optional[str]:
    return d.get("kind") or (d.get("signature") or {}).get("kind")


def context(c: dict, kind: str, hist: list, now: datetime) -> list:
    """His earlier checks about the same question, oldest first: a new player's in this absence (episode_start;
    without Yahoo's O, no gap over EPISODE_GAP_DAYS), an update's about the entry's return date as it stands."""
    if kind == "update":
        want = str((c["entry"] or {}).get("return_date") or "")[:10]
        return [d for d in hist if _kind(d) == "update"
                and str((d.get("signature") or {}).get("entry_return") or "")[:10] == want]
    ep = datetime.fromisoformat(c["episode"]) if c.get("episode") else None
    out = [d for d in hist if _kind(d) == "new" and (ep is None or datetime.fromisoformat(d["drafted_at"]) >= ep)]
    if c["tag"] not in OUT_TAGS and out \
            and (now.date() - _league_day(out[-1]["drafted_at"], now)).days > EPISODE_GAP_DAYS:
        return []
    return out


def check_due(c: dict, kind: str, code: str, sig: dict, hist: list, cfg: dict, now: datetime) -> dict:
    """Is he checked tonight? (AF1: the docstring's WHEN HE IS CHECKED AGAIN; the one rule.) {"due", "first" (a
    first-time check), "rule" ("first" | "changed" | "no-date" | "dated" | "entry" | "passed" | "reeval"),
    "last" (the league day of his last check, or None), "on" (the day he is due, or None: never), "why" (the
    words for a player held back), "context"}. hist: checks_by_player's, his."""
    today = now.date()
    ctx = context(c, kind, hist, now)
    out = {"due": True, "first": True, "rule": "first", "last": None, "on": today, "why": None, "context": ctx}
    if code == "recheck-entry":
        # the entry's own schedule: from the last news check of any kind, or the entry's last change
        last = hist[-1] if hist else None
        days, rule = cfg["recheck_entry_days"], "entry"
        seen = [x for x in (_league_day(last["drafted_at"], now) if last else None,
                            _league_day((c["entry"] or {}).get("updated_at"), now)) if x is not None]
        base = max(seen) if seen else None
        checked = _league_day(last["drafted_at"], now) if last else None
    else:
        if not ctx:
            return out
        if _sig_key(sig) not in [_sig_key(d.get("signature")) for d in ctx]:
            return {**out, "first": False, "rule": "changed", "last": _league_day(ctx[-1]["drafted_at"], now)}
        last = ctx[-1]
        base = checked = _league_day(last["drafted_at"], now)
        days, rule = ((cfg["recheck_no_date_days"], "no-date") if no_timeline(last) else
                      (cfg["recheck_entry_days"], "entry") if kind == "update" else
                      (cfg["recheck_dated_days"], "dated"))
    on = None if not days else today if base is None else base + timedelta(days=days)
    end = _date(((last or {}).get("checked") or {}).get("reeval_end"))
    if end is not None and checked <= end and (on is None or end + timedelta(days=1) < on):
        on, rule = end + timedelta(days=1), "reeval"     # the window's end: look again, whatever the schedule
    rd = _date((c["entry"] or {}).get("return_date")) if kind == "update" else None
    if rd is not None and rd < today and checked is not None and checked <= rd:
        on, rule = today, "passed"                       # his return came and went since the last check
    due = on is not None and on <= today
    why = None
    if not due:
        st, card = (last or {}).get("worker_state"), (last or {}).get("status") == "card"
        live = bool((last or {}).get("valid_until")) and datetime.fromisoformat(last["valid_until"]) > now
        head = ("his card is being saved; " if st == "confirmed" else
                "his card waits to be sent; " if card and not last.get("pushed") and live and not last.get("folded")
                else "his card is open; " if card and live and st in (None, "checked") and last.get("pushed") else "")
        why = head + (f"re-check due {_md(on)}" if on is not None else "re-checks are off in the config")
    return {"due": due, "first": False, "rule": rule, "last": checked, "on": on, "why": why, "context": ctx}


def last_seen(ctx: list) -> Optional[dict]:
    """The last of these checks he was shown: a card that reached his GM, or news folded into a flag's card."""
    return next((d for d in reversed(ctx) if d.get("folded") or (d.get("status") == "card" and d.get("pushed"))), None)


def is_news(c: dict, ck: dict) -> bool:
    """AF1 rule 4: whether tonight's answer is news to him: only a date or a kind other than what he last saw, and
    (an update) other than his entry's. A question he has seen no card about: a new player's answer is news
    whatever it says (the "no date yet" card too), an update's when it has a date. The first check of an update
    keeps ID1's own words for no change ("unchanged", "no-date": no card either way)."""
    k, seen = news_key(ck), last_seen(c.get("context") or [])
    first = not c.get("context") and c.get("trigger") != "recheck-entry"
    if c["kind"] == "update" and k == ("date", str(c["entry"].get("return_date") or "")[:10]):
        return first
    if seen is not None:
        return k is not None and news_key(seen.get("checked")) != k
    return k is not None or c["kind"] == "new" or first


def candidates(fx: dict, rec: dict, cfg: dict, now: datetime) -> tuple:
    """([candidate], [(player, why held back)]), candidates in the docstring's order. Not capped here (run()
    takes per_night and names the rest)."""
    hist = {f: [by_trust(d, cfg["trusted_domains"]) for d in ds] for f, ds in checks_by_player(rec).items()}
    out, blocked = [], []
    for name, c in fx["pool"].items():
        t = trigger_of(c, fx["today"], cfg["due_days"])
        if t is None:
            if c["entry"] is None and c["tag"] in OUT_TAGS:            # nobody out is passed over in silence
                blocked.append((name, "you ruled he plays" if c["plays"] else
                                "his O isn't confirmed yet (a late scratch)"))
            continue
        kind, code, why = t
        sig = signature(c, kind, code)
        due = check_due(c, kind, code, sig, hist.get(_fold(name)) or [], cfg, now)
        if not due["due"]:
            blocked.append((name, due["why"]))
            continue
        out.append({**c, "kind": kind, "trigger": code, "why": why, "signature": sig, "first": due["first"],
                    "rule": due["rule"], "last_check": due["last"], "context": due["context"]})
    out.sort(key=lambda c: (not c["first"], c["scope"] != "rostered",
                            0 if c["first"] else (c["last_check"] or date.min).toordinal(),
                            -date.fromisoformat(c["since"]).toordinal(), c["player"]))
    return out, sorted(blocked)


# =============================================================================
# the model
# =============================================================================

SYSTEM = ("You check NBA injury news for the commissioner of a small fantasy basketball league. Search the web for "
          "the newest reporting on one player's injury and his expected return, then answer with ONE JSON object and "
          "nothing else: no preamble, no code fence.")

RULES = """Rules:
1. Use only what your search results say. Every source you list must be a page your search returned; number them 1, 2, ...
2. return.kind: the first of these that a source gives, from the newest reporting:
   - "date": a source states a specific return date, or the game he returns in or is probable for. Give "date" as
     YYYY-MM-DD. A stated return date always beats a re-evaluation, whether it is sooner or later.
   - "range": a source states how long he will be out ("two to three weeks", "at least a month"). Give "low" and "high" as
     numbers (high null for "at least"; both the same for a single figure), "unit" ("days" or "weeks") and "from"
     (YYYY-MM-DD: the date the source counts from, usually its own date or the injury's).
     Do NOT turn a duration into a date yourself.
   - "season": a source says he is out for the rest of the season.
   - "reeval": a source says only when he will be re-evaluated, re-examined or next checked ("will be re-evaluated in 10-14
     days", "re-evaluated Dec. 24", "his next check is in two weeks"). Give the window as a range's "low", "high", "unit" and
     "from", or the stated day as "date". It is NOT a return date: do not add time to it or turn it into one; say in the
     reason that it is a re-evaluation.
   - "unknown": only when no source gives any timeline at all: "day-to-day", "no timetable" or "out indefinitely", with no
     date, duration or re-evaluation anywhere.
3. return.source: the number of the source the timeline comes from; return.quote: its exact words giving the timeline (at most
   25 words). Both empty for "unknown".
4. Trusted outlets: <TRUSTED> (and their subdomains). When any of them gives a timeline, answer with the newest one they give
   and cite that outlet, even if another site gives the same one or a more exact one: only the source you cite is judged.
   If only other sites give a timeline, still answer with it and cite the site it comes from. Never cite an outlet for a
   timeline it doesn't give.
5. Prefer the newest reporting. When sources disagree, follow the newest team announcement or national reporter and say so in
   the reason.
6. injury: the injury in a few words ("left hamstring strain"), no commas; null if no source names it.
7. reason: one short sentence for the commissioner. confidence: "high", "medium" or "low".

The JSON object:
{"injury": "...", "return": {"kind": "date|range|season|reeval|unknown", "date": null, "low": null, "high": null, "unit": null,
 "from": null, "source": null, "quote": ""}, "reason": "...", "sources": [{"n": 1, "title": "...", "outlet": "...",
 "date": "YYYY-MM-DD", "url": "https://..."}], "confidence": "medium"}"""


def prompt(c: dict, today: date, trusted_domains) -> str:
    """One player's question. trusted_domains: the config's (RULES names them: one definition)."""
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
    return "\n".join(lines) + "\n\n" + RULES.replace("<TRUSTED>", ", ".join(trusted_domains))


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


def url_host(url) -> str:
    """The host a url really goes to, lower case, or "" (a malformed one; one with a backslash or a space, which
    browsers and parsers read differently)."""
    u = str(url or "")
    if re.search(r"[\\\s]", u):
        return ""
    try:
        return (urlsplit(u).hostname or "").rstrip(".")
    except ValueError:
        return ""


def trusted_host(url, trusted_domains) -> bool:
    """AF2, the one definition: the url's host is a trusted domain or a subdomain of one ("www.nba.com"; never
    "nba.com.evil.io" or "fakeespn.com")."""
    h = url_host(url)
    return any(h == d or h.endswith("." + d) for d in trusted_domains)


def as_untrusted(ck: dict, url: str) -> dict:
    """A checked answer whose timeline is cited from an outlet that isn't trusted, read as "unknown" (AF2): no date,
    "no_trusted_source", "outlet" (the url's host) and a problem line; its sources stay listed."""
    h = url_host(url)
    outlet = _clean(h[4:] if h.startswith("www.") else h, 60) or "an unnamed site"
    out = {k: v for k, v in ck.items() if k not in ("reeval_end", "buffer_days")}
    out.update(kind="unknown", date=None, estimate=None, basis=None, quote=None, cited=url, no_source=False,
               no_trusted_source=True, outlet=outlet,
               problems=[*(ck.get("problems") or []), f"only {outlet} gave a date: no trusted outlet, no date"])
    return out


def by_trust(d: dict, trusted_domains) -> dict:
    """A draft of the record as AF2 reads it: one from before it whose date was cited from an untrusted outlet counts
    as "no date" (a copy: the record keeps what was drafted)."""
    ck = d.get("checked") or {}
    if not ck.get("cited") or ck.get("no_trusted_source") or trusted_host(ck["cited"], trusted_domains):
        return d
    return {**d, "checked": as_untrusted(ck, ck["cited"])}


def check_answer(ans: dict, searched: dict, today: date, *, reeval_buffer_days: int = None,
                 trusted_domains=None) -> dict:
    """The model's answer, checked (the accuracy rules in the docstring). Returns {"injury", "kind",
    "date" (ISO or None: the ENGINE's), "estimate" ("estimate" | "at least" | "re-eval" | None), "basis", "quote",
    "sources" (counted only), "reason", "confidence", "problems": [str], "no_source": bool, "no_trusted_source":
    bool}; a "reeval" also has "reeval_end" (ISO: the window's later end) and "buffer_days" (reeval_buffer_days, the
    config's: required for one, never defaulted); one refused for its outlet has "outlet" (as_untrusted).
    trusted_domains: the config's, always required (never defaulted)."""
    if not trusted_domains:
        raise InjuryDraftsConfigError("injury_drafts.trusted_domains is required to check an answer (AF2; never "
                                      "defaulted)")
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
           "problems": problems, "no_source": False, "no_trusted_source": False}
    if kind == "unknown":
        return out
    cited = by_n.get(ret.get("source")) if isinstance(ret.get("source"), int) else None
    if cited is None or not quote:
        out["no_source"] = True
        problems.append("its timeline had no source from the search results, or no quote: no source, no date")
        return out
    if not trusted_host(cited["url"], trusted_domains):  # AF2: whatever the kind, before any date is made
        return as_untrusted(out, cited["url"])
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
    frm = _date(ret.get("from"))
    stated = _date(ret.get("date")) if kind == "reeval" and _num(ret.get("low")) is None else None
    if stated is not None:                               # "re-evaluated Dec. 24": the window's end is the day
        d, rng = stated, f"{_md(stated)}"
        if stated < today - timedelta(days=60):
            out["no_source"] = True
            problems.append(f"its re-evaluation day {stated.isoformat()} is more than 60 days ago")
            return out
    else:
        low, high = _num(ret.get("low")), _num(ret.get("high")) if ret.get("high") is not None else None
        unit = ret.get("unit")
        if low is None or unit not in ("days", "weeks") or frm is None or (ret.get("high") is not None and high is None) \
                or (high is not None and high < low) or frm > today or frm < today - timedelta(days=60):
            out["no_source"] = True
            problems.append("its range isn't low/high/unit/from as asked (from within the last 60 days)")
            return out
        k = 7 if unit == "weeks" else 1
        end = high if high is not None else low
        d = frm + timedelta(days=int(-(-float(end) * k // 1)))   # the LATER end, whole days, rounded up
        n = (f"{_n(low)}" if high == low else f"{_n(low)}-{_n(high)}" if high is not None else f"at least {_n(low)}")
        rng = f"{n} {unit[:-1] if n == '1' else unit} from {_md(frm)}"
    if kind == "reeval":
        if reeval_buffer_days is None:
            raise InjuryDraftsConfigError("injury_drafts.reeval_buffer_days is required to date a re-evaluation "
                                          "(AF1; never defaulted)")
        back = d + timedelta(days=int(reeval_buffer_days))
        out.update(date=back.isoformat(), estimate="re-eval", basis=rng, reeval_end=d.isoformat(),
                   buffer_days=int(reeval_buffer_days))
        return out
    out.update(date=d.isoformat(), estimate="at least" if high is None else "estimate", basis=rng)
    return out


def mark_text(ck: dict, *, notes: bool = False) -> str:
    """How an engine-made date was made: "estimate: 2-3 weeks from 12-05", "at least: ...", "re-eval 10-14 days from
    12-14, + 7 days"; notes: the entry's own short form ("est. ...", no commas: the phone grammar's separator)."""
    if ck["estimate"] == "re-eval":
        b = int(ck["buffer_days"])
        plus = f"{' ' if notes else ', '}+ {b} day{'' if b == 1 else 's'}" if b else ""
        return f"re-eval {ck['basis']}{plus}"
    return f"est. {ck['basis']}" if notes else f"{ck['estimate']}: {ck['basis']}"


def _n(v) -> str:
    return str(int(v)) if float(v).is_integer() else f"{v:g}"


def entry_line(c: dict, ck: dict, today: date) -> tuple:
    """(status, line or None, why_not or None, return_text) -- status "card" (a card to push), "unchanged"
    (an update whose news date is his entry's) or "no-date" (an update with nothing to change)."""
    name = (c.get("entry") or {}).get("player_name") or c["player"]
    if ck.get("no_trusted_source"):                      # AF2 (an update: the words are for his flag's card)
        return ("no-date" if c["kind"] == "update" else "card", None,
                f"No trusted source gives a date yet (only {ck['outlet']}).", "No return date from a trusted source")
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
    rt = f"Back {d:%a} {_md(d)}" + (f" ({mark_text(ck)})" if ck["estimate"] else "")
    if c["kind"] == "update":
        if str(c["entry"].get("return_date") or "")[:10] == ck["date"]:
            return "unchanged", None, None, rt
        return "card", f"Injury: {name} back {d.month:02d}/{d.day:02d}", None, rt
    bits = [ck["injury"]] if ck["injury"] else []
    if ck["estimate"]:
        bits.append(f"({mark_text(ck, notes=True)})")   # "(est. 2-3 weeks from 12-05)", "(re-eval 10-14 days ...)"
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


def precheck(base, line: str, now: datetime, forms=ID1_FORMS) -> Optional[str]:
    """None when `line` passes the phone path's own checks (phone_entries.parse_title, then
    apply_entry.injury_change -> overrides.py's own: the name, the date in the season and not past, the entry's
    existence, a rest entry's shape); else the refusal's words. WRITES NOTHING. forms: the phone forms allowed
    (ID1's drafts: a new entry or a return date; ID2's flag cards: CARD_FORMS)."""
    from . import injury_entries as ie, phone_entries as pe
    ae = _apply_entry()
    try:
        p = pe.parse_title(line)
        if p.get("kind") != "injury" or p.get("form") not in forms:
            return ("the draft isn't a new entry or a return date" if tuple(forms) == ID1_FORMS
                    else f"not one of a card's entries ({p.get('form')})")
        ae.injury_change(Path(base), p, created_at=now, now=now, by="ID1 pre-check", issue=None)
    except (pe.TitleRefused, ie.EntryRefused) as e:
        return str(e).split("\n\n")[0].strip()
    return None


def drafts_spend(log, now: datetime) -> float:
    ym = now.strftime("%Y-%m")
    return round(sum(float(r.get("usd") or 0) for r in log.rows()
                     if str(r.get("at", ""))[:7] == ym and str(r.get("call", "")).startswith(CALL)), 6)


def ask_one(client, api: dict, c: dict, today: date, *, log, now_fn, run_id: str, week: int, cap: float,
            trusted_domains, key: str = None) -> tuple:
    """(answer text, searched results, usd). Raises CapRefused (either cap) or ApiError."""
    from . import auto_newsletter_api as ana
    text = prompt(c, today, trusted_domains)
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


def push(url: str, token: str, manager: str, cards: list, built_at: str, renew=(), closed=()) -> dict:
    """POST /injury_drafts: the cards (ID1's drafts and ID2's flag cards), the open flag cards to renew (their
    keys and new valid_until) and the cards whose flag closed ({key, why})."""
    from .flag_cards import card_payload as flag_payload
    from .gm_issue import JobError, _call
    body = {"manager": manager, "drafts": [flag_payload(d) if d.get("card") == "flag" else card_payload(d)
                                           for d in cards], "built_at": built_at}
    if renew:
        body["renew"] = list(renew)
    if closed:
        body["closed"] = list(closed)
    try:
        return _call("POST", url, token, "/injury_drafts", body)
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
    "drafts": [{player, status, saveable}], "flags": {open, new, renewed, closed}}. Never writes in a dry run
    (no Worker, no API: candidates and the flag cards' plan only). Raises only on a config error or a broken
    record; the Worker, the API and the flags are soft (named in "notes")."""
    import copy
    from . import auto_newsletter_api as ana, flag_cards as fc, open_flags as of
    base = Path(base)
    cfg = config(cfg_full)
    out = {"candidates": 0, "blocked": 0, "drafted": 0, "cards": 0, "usd": 0.0, "notes": [], "drafts": [], "same": 0,
           "flags": {"open": 0, "new": 0, "renewed": 0, "closed": 0}}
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
    # ID2: the open flags (the hub's list); a passed return date's player is in the pool for his news check
    block = blob = None
    issues, passed = [], []
    if cfg["flag_cards"] == "on":
        try:
            block = of.latest_block(base)
            blob = json.loads((base / "config" / "INJURY_OVERRIDES.json").read_text(encoding="utf-8"))
            issues = of.open_now(block, blob, now.date(), rec.get("acks") or [])
            # AF1: a kept flag's player stays in the pool too, so "Keep it as is" never ends his re-checks
            passed = [i["player"] for i in of.open_now(block, blob, now.date(), [])
                      if of.kind_of(i) == "return-passed"]
        except Exception as e:                           # noqa: BLE001 -- the flags never stop the drafts
            out["notes"].append(f"the flags couldn't be read ({type(e).__name__}: {e}): no flag cards tonight")
            block = blob = None
            issues, passed = [], []
    flagged = {_fold(i["player"]) for i in issues if of.kind_of(i) == "return-passed"}
    fx = facts(base, now, records=records, report=report, cfg_full=cfg_full, also=passed)
    if not fx["report_ok"]:
        out["notes"].append("no NBA report read: tags only")
    cands, blocked = candidates(fx, rec, cfg, now)
    out["candidates"] = len(cands)
    out["candidate_list"] = [{"player": c["player"], "scope": c["scope"], "kind": c["kind"], "trigger": c["trigger"],
                              "rule": c["rule"]} for c in cands]

    def hold(more=()):
        """The held-back list, everyone with his reason (AF1 rule 6): the rules', then tonight's leftovers."""
        rows = list(blocked) + [(c["player"], w) for c, w in more]
        out["blocked"], out["blocked_list"] = len(rows), [{"player": n, "why": w} for n, w in rows]
        return ("; held back: " + ", ".join(f"{n} ({w})" for n, w in rows)) if rows else ""
    over = f"over tonight's limit of {cfg['per_night']}: next in line"
    held_text = hold([(c, over) for c in cands[cfg["per_night"]:]])
    review_days = None

    def card_precheck(line):
        try:
            return precheck(base, line, now, CARD_FORMS)
        except Exception as e:                           # noqa: BLE001 -- that choice is left off, the card goes on
            return f"the check failed ({type(e).__name__}: {str(e)[:200]})"

    def flag_plan(r):
        nonlocal review_days
        if review_days is None:
            from .absence import rest_config
            review_days = int(rest_config()["review_after_days"])
        return fc.plan(base, now, r, block, blob, fx=fx, cfg=cfg, precheck=card_precheck, review_days=review_days,
                       checked_tonight=[_fold(c["player"]) for c in cands])

    if dry_run:
        fl = flag_plan(copy.deepcopy(rec)) if block is not None else None
        if fl is not None:
            out["flags"] = {"open": fl["open"], "new": len(fl["new"]), "renewed": len(fl["renew"]),
                            "closed": len(fl["closed"])}
            out["flag_list"] = [{"player": c["player"], "kind": c["flag_kind"],
                                 "choices": [x.get("line") or "keep" for x in c["choices"]],
                                 "news": (c.get("news") or {}).get("status")} for c in fl["new"]]
        out["detail"] = (f"dry run: {len(cands)} candidate(s), {out['blocked']} held back; "
                         + "; ".join(f"{c['player']} ({c['kind']}: {c['trigger']})" for c in cands[:cfg["per_night"]])
                         + (f"; flag cards: {out['flags']['open']} open, {out['flags']['new']} new" if fl else "")
                         + held_text)
        return out
    from .data_loader import COMMISSIONER
    if not COMMISSIONER:
        raise InjuryDraftsConfigError("the league config names no commissioner: the drafts have no reader")
    to_push = [d for d in rec["drafts"] if d.get("status") == "card" and not d.get("pushed") and not d.get("folded")
               and not d.get("superseded")
               and _fold(d["player"]) not in flagged and datetime.fromisoformat(d["valid_until"]) > now]
    unsent = list(to_push)
    key, done, answered, stopped = None, set(), set(), None
    try:
        key = ana.read_key(env)                          # read here so every message is redacted with it
    except ana.ApiError as e:
        out["notes"].append(f"no news calls: {e}")
        stopped = "no news calls tonight (no key)"
    if key is not None and cands:
        api = api_config(cfg, cfg_full)
        log = ana.UsageLog(base / ana.USAGE_REL)
        if client is None:
            client = ana.Client(key)
        week = fx["week"] if week is None else week
        for c in cands[:cfg["per_night"]]:               # the cap counts model calls only (ID2)
            if clock() - t0 > cfg["step_budget_s"]:
                out["notes"].append(f"stopped at the step's budget ({cfg['step_budget_s']} s): the rest wait for "
                                    "tomorrow")
                stopped = "the step's time ran out: next in line"
                break
            at = now
            d = {"key": draft_key(c["player"], c["signature"], at), "player": c["player"], "scope": c["scope"],
                 "owner": c.get("owner"), "kind": c["kind"], "trigger": c["trigger"], "why": c["why"],
                 "signature": c["signature"], "tag": c["tag"], "drafted_at": at.isoformat(timespec="seconds"),
                 "valid_until": (at + timedelta(days=cfg["valid_days"])).isoformat(timespec="seconds"),
                 "run_id": run_id, "line": None, "why_not": None, "pushed": False, "usd": 0.0, "rule": c["rule"]}
            try:
                text, searched, usd = ask_one(client, api, c, fx["today"], log=log, now_fn=lambda: now,
                                              run_id=run_id, week=week, cap=cfg["monthly_cap_usd"],
                                              trusted_domains=cfg["trusted_domains"], key=key)
            except ana.CapRefused as e:
                d.update(status="cap", error=str(e))
                out["notes"].append(f"stopped: {e}")
                rec["drafts"].append(d)
                stopped = "the spending cap: tried again the next night"
                break
            # from here the call was made (or failed): he isn't left over tonight
            except ana.ApiError as e:
                done.add(c["player"])
                d.update(status="failed", error=ana.redact(str(e), key))
                out["notes"].append(f"{c['player']}: the call failed ({d['error']})")
                rec["drafts"].append(d)
                continue
            done.add(c["player"])
            d["usd"] = usd
            out["usd"] = round(out["usd"] + usd, 6)
            out["drafted"] += 1
            try:
                ck = check_answer(parse_json(text), searched, fx["today"], reeval_buffer_days=cfg["reeval_buffer_days"],
                                  trusted_domains=cfg["trusted_domains"])
            except (ValueError, json.JSONDecodeError) as e:
                d.update(status="bad-answer", error=f"the answer couldn't be read ({e})")
                rec["drafts"].append(d)
                out["drafts"].append({"player": c["player"], "status": "bad-answer", "saveable": False})
                continue
            d["checked"] = ck
            if ck["no_trusted_source"]:                  # said in the run's line even when no card goes
                out["notes"].append(f"{c['player']}: no trusted source gives a date (only {ck['outlet']})")
            answered.add(_fold(c["player"]))
            folded = _fold(c["player"]) in flagged       # ID2: his news goes on his flag's card
            if folded:                                   # AF1: the card he has already says this
                prev = fc.news_for(rec, c["player"], (c["entry"] or {}).get("return_date"))
                quiet = prev is not None and news_key(prev.get("checked")) == news_key(ck)
            else:
                quiet = not is_news(c, ck)
            status, line, why_not, rt = entry_line(c, ck, fx["today"])
            if quiet:                                    # AF1 rule 4: recorded, no card; the next interval starts
                d.update(status="same", return_text=rt)
                rec["drafts"].append(d)
                out["same"] += 1
                out["drafts"].append({"player": c["player"], "status": "same", "saveable": False})
                continue
            d.update(status=status, return_text=rt)
            if line:
                refusal = precheck(base, line, now)
                if refusal:
                    d["refused_line"] = line             # the record keeps what failed; the card can't save it
                    why_not, line = f"Not saveable: {refusal}", None
            d.update(line=line, why_not=why_not)
            if folded:
                d["folded"] = True
            rec["drafts"].append(d)
            out["drafts"].append({"player": c["player"], "status": "folded" if folded else status,
                                  "saveable": bool(line)})
            if status == "card" and not folded:
                to_push.append(d)
    # AF1: an older card that never reached his GM gives way to tonight's answer about the same player
    for d in [d for d in unsent if d in to_push]:
        if _fold(d["player"]) in answered:
            d["superseded"] = True
            to_push.remove(d)
    held_text = hold([(c, over if i >= cfg["per_night"] else stopped or "not reached tonight")
                      for i, c in enumerate(cands) if c["player"] not in done])
    fl = {"new": [], "renew": [], "closed": [], "notes": [], "open": 0}
    if block is not None:
        fl = flag_plan(rec)
        out["notes"] += fl["notes"]
    out["flags"] = {"open": fl["open"], "new": len(fl["new"]), "renewed": len(fl["renew"]), "closed": len(fl["closed"])}
    sending = to_push + fl["new"]
    if sending or fl["renew"] or fl["closed"]:
        until = {c["key"]: c["valid_until"] for c in rec.get("flag_cards") or []}
        try:
            ans = push(url, token, COMMISSIONER, sending, now.isoformat(timespec="seconds"),
                       renew=[{"key": k, "valid_until": until[k]} for k in fl["renew"]], closed=fl["closed"])
            for d in sending:
                d["pushed"] = True
            shut = {c["key"]: c["why"] for c in fl["closed"]}
            for c in rec.get("flag_cards") or []:        # the Worker closed them: the record says so at once
                if c["key"] in shut:
                    c.update(worker_state="expired", worker_reason=shut[c["key"]])
                    c.pop("closing", None)
            out["cards"] = len(sending)
            if isinstance(ans, dict) and ans.get("superseded"):
                out["notes"].append(f"{ans['superseded']} older card(s) superseded")
        except WorkerUnavailable as e:
            out["notes"].append(f"the cards weren't sent ({e}): the next run sends them")
    rec["last_run"] = {"run_id": run_id, "at": now.isoformat(timespec="seconds"), "candidates": len(cands),
                       "drafted": out["drafted"], "same": out["same"], "usd": out["usd"], "held_back": out["blocked_list"]}
    write_record(base, rec, now, cfg["keep_days"])
    saved = sum(1 for x in out["drafts"] if x["saveable"])
    f = out["flags"]
    out["detail"] = (f"{len(cands)} candidate(s), {out['blocked']} held back; {out['drafted']} drafted "
                     f"(${out['usd']:.2f}), {out['cards']} card(s) sent, {saved} saveable"
                     + (": " + ", ".join(f"{x['player']} ({x['status']})" for x in out["drafts"]) if out["drafts"] else "")
                     + (f"; flag cards: {f['open']} open, {f['new']} new, {f['renewed']} renewed, {f['closed']} closed"
                        if cfg["flag_cards"] == "on" else "")
                     + held_text
                     + ("; " + "; ".join(out["notes"]) if out["notes"] else ""))
    return out
