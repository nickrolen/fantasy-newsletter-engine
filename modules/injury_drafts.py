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
    or (IC1, Nick 1-01) Yahoo has him D: Cooper Flagg, D since the morning a reporter said he would miss time, had no
    rule here at all, and the line said "0 missed".
    or (IJ2, Nick 12-21) Yahoo has him Q and he sat his team's last Q_SAT_GAMES games by the box scores (sat_last):
    checked like an O player from there. Not every Q: most play. A Q with no box scores is named, never guessed.
    The first two are overrides.py check's list 1 ("tagged O or OFS with no override") plus the report's injury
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
    - UNTRUSTED (AF3): his entry's date was cited from an outlet that isn't trusted, and he hasn't been looked at under
      AF2's rule since (rests_on_untrusted): at once, one time;
    - CHANGED: something the engine tracks is new in it (his SIGNATURE: new or update, the trigger, his tag, the
      report, his entry's return date): at once;
    - NO DATE yet (the last check found no timeline, no source for one, or an unreadable answer): after
      recheck_no_date_days league days;
    - A DATE not saved (a new player): after recheck_dated_days, and the day after that date comes (AF3);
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
  NO NIGHTLY LIMIT (AF3, Nick 12-17): everyone due is checked that night. injury_drafts.per_night is a safety ceiling
  against a runaway night (60; 12-16's busiest had 22 due), parallel_checks calls run side by side (check_all), a failed
  one is tried once more, and one that hangs is left CALL_GRACE_S after step_budget_s. Two calls at once never pass a
  cap together: each holds its worst case (shared_log). Whoever isn't reached is named on the summary line.

THE DRAFT (one call per player, on the newsletter's key and workspace: modules/auto_newsletter_api's
Conversation, so the usage log data/newsletter_usage.jsonl and the newsletter's monthly cap apply; plus
this step's own share, injury_drafts.monthly_cap_usd, counted from the same log's "injury draft" rows).
The model searches (web_search, max_uses injury_drafts.web_search_max_uses) and answers ONE JSON object:
    {"injury", "return": {"kind": back|date|range|season|reeval|unknown, "date", "low", "high", "unit", "from",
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
    "estimate" in the entry's notes and on the card; "at least N" uses N plus reeval_buffer_days (IC1);
  - "reeval" (AF1 Part 4, Nick 12-16): a source gives only when he is RE-EVALUATED ("re-evaluated in 10-14
    days"). The engine's return date is the window's later end (or the stated day; kept as "reeval_end") plus
    injury_drafts.reeval_buffer_days ("a week AFTER the window ends, so we are erring on the conservative
    side"), marked "re-eval". A stated return date always beats it. A window that has ALREADY PASSED never moves an
    entry (window_passed; Nick 12-30: Franz Wagner's card dated him from a check due 12-23): no date, his entry stands;
  - QUESTIONABLE IS NOT A RETURN DATE (status_only; Nick 12-30: Jalen Duren's card said "back 12/30" on "questionable for
    Wednesday's game"): a "date" whose quote gives only a game's status is read as "unknown";
  - the quote is cut to QUOTE_WORDS words.
THE LINE (entry_line), in the phone grammar (modules/phone_entries):
    new, a date or range   Injury: <player> <injury>, back MM/DD
    new, season            Injury: <player> <injury>, out for season
    update, a date         Injury: <player> back MM/DD          (set-return; only when it differs). The card has three
                           choices (Nick 12-30: "I wish that was an option on the cards as well"): "Change to <day>",
                           "Keep entry as is", "Remove entry"
    he's back              Injury remove: <player>              (AF3: is_back, the one definition; the button "Remove entry")
  An update whose news date equals his entry's is "unchanged", one with no date is "no date": no card on a routine
  re-check; "Keep entry as is" / "Remove entry" when something contradicts the entry (asks; AF3). An update to "out for
  season" pushes his return to the season's last day (season_choice: no phone form turns a dated entry into a season one).
  NEW NEWS ONLY (IC1, Nick 1-01: "The idea is to track NEW information"): a routine re-check changes a date only on news
  whose own source is newer than the last time he settled the entry (old_news, word_at); "at least N weeks" gets
  reeval_buffer_days too; an injury list's "EST. Return date" is no date (listing_only); a new player with no date in the
  news is a card only after NO_DATE_GAMES missed games, or at once when he is D or a trusted outlet says he'll miss time
  (too_soon). tests/test_ic1_new_news.py.
  NO TIMELINE (NT1, Nick 1-01): a player O or D with no entry who has missed NO_DATE_GAMES straight and has no date in the
  news is a card with estimated dates to choose from, or "he plays" (ask_date): a flag card, so there is no Cancel and
  he is waiting for Nick until he picks. tests/test_nt1_no_timeline.py.
  A saved update moves the date only (the phone grammar's set-return carries no notes): "re-eval" and "est." are
  then on the card, not in the entry's notes.
  Then PRE-CHECKED by overrides.py's own functions (precheck: scripts/apply_entry.injury_change, the same
  path a phone issue and the Save take; it writes nothing): a line that fails shows the reason and can't
  be saved.

EVERY CARD SETTLES IN ONE TAP (AF3, Nick 12-17: "when I'm done, I'm fully confident that the injury file is fully up to
date and accurate"; settle): Save, Remove entry, Keep entry as is (no entry written; record_ack keeps his word in the
record's "confirmed": the player, the entry as it stood, the time), or Dismiss where there is no entry and nothing to
save. No card sends him somewhere else (plain_refusal). A card he hasn't settled never lapses or goes stale in silence
(refresh): each night it is closed when its question is, or sent again, rebuilt from its stored answer.

COVERAGE AND THE LINE (AF3): each night everyone rostered whom Yahoo has O, OFS or INJ, and every free agent at the bar,
has an entry, an open card, a scheduled re-check or a ruling (coverage); anyone who hasn't is checked tonight
(missed_candidates: an O that TO1 holds as unconfirmed is one), so a miss lasts one night at most. Then the summary line
goes to his page in its own POST (summary): "Injury file up to date as of ...", or the counts, and in red, with names,
whatever was missed, not checked as scheduled (the cap, the time, a failed call) or not sent.

THE NEWEST NEWS, OR A CARD THAT SAYS IT COULDN'T BE FOUND (IF1, Nick 12-19: "checking days old reports is completely
useless when the idea is to check for any new reports or information ... I want this airtight"; Haliburton's 12-19 check
cited 12-16 and 12-18 pieces after Shams's 12-18 report, Wilson's 12-17 check made one search and missed ESPN):
  - THE PROMPT asks for at least injury_drafts.min_searches searches, the first one dated ("<player> injury <yesterday>"),
    then his team and the injury; it tells the model what the league already knows, with times (Yahoo's tag and since
    when, his NBA report line and when it was filed, his entry and when it last changed: facts' "tag_at",
    "report_line", "report_changed_at"), and asks every source's published day and time (SEARCH);
  - THE GATE (freshness, the one definition, engine-side, never the model's word): the call made at least min_searches
    searches (the API's own count), and its newest TRUSTED source (source_time: the page's published time, else the start
    of its day, capped by the search engine's page_age) is within fresh_hours of the run, or nothing the engine tracks
    changed since it (changed_since: Yahoo's tag; his NBA report line, its cut-off reasons read as the same: same_reason);
  - THE RE-CHECK (check_one): a failing answer is asked once more on injury_drafts.escalate_model with escalate_max_uses
    searches and the same facts, through the same gate. Its usage rows are "injury draft (re-check)": the drafts' monthly
    share counts them;
  - NEVER STALE IN SILENCE: still failing (or the re-check not made: the cap, the step's time, a failed call), the card
    says so ("The newest news found is from Wed 12-16; Yahoo changed his tag to O on Fri 12-18. Check this one
    yourself.") -- a check that would have been quiet becomes a card (settle(stale=True)) -- and the summary line counts
    it ("2 re-checked on Fable - 1 stale"). A card that passed shows "newest news: Fri 12-18 5:26 PM PT" (with_fresh; a
    flag's card too). A stale card closes once a later check finds fresh news (refresh). fresh_hours 0 turns it off.
  - replay(base): the gate over the stored checks, read only (scripts/injury_drafts.py replay).

THE INJURY'S SHAPE (IS1, Nick 12-17: the file becomes a ledger he can analyse later): the answer's "details" -- body part,
side, type, grade -- each kept only when the quote given for them says it and a trusted outlet's page is cited
(trusted_claim, injury_ledger.trace; what fails is in the checked answer's "dropped"). Nothing on a card and no price
reads them: modules/injury_ledger does.

A MINUTES LIMIT (IS1; modules/minutes_limits): the answer's "minutes", checked the same way. It ends the line he saves
("Injury remove: X, minutes 17 for 3 games"; limit_line), is on the card ("Back Thu 12-18 / 17-minute limit"), and is news
of its own: an entry whose date stands gets the card "Minutes: X 17 for 3 games" (limit_news).

TEMPORARY REST ENTRIES (IS1; rest_due): re-checked in the same step, on the same model, caps and clock: one question, "is
he still sitting back-to-backs, or cleared to play both nights?" (rest_prompt, check_rest). Their checks are the
record's "rest_checks", apart from "drafts", so a rest check never counts as a look at his injury. "Cleared" from a
trusted outlet, or both nights of a back-to-back in the box scores (no call), is a card: "End his rest pattern"
(flag_cards.questions). The summary line counts the rest entries, and names an overdue one in red.

THE CARD AND SAVE: the drafts go to the GM Worker (POST /injury_drafts, the upload token; the commissioner's
only), and his GM shows one card per draft (deploy/gm-worker/public/drafts.js). Save is a GM4 receipt
(a code and the Worker's time) applied by entry.yml -> run.yml -> scripts/apply_entry.py apply --gm ->
modules/gm_moves.apply_injury, through the same injury_change and overrides.apply as a phone issue.
Cancel is recorded on the Worker; a card not answered in injury_drafts.valid_days expires there (AF3: and comes back). The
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
THE RECORD gains "confirmed" (AF3: above), "last_run" (AF1: the night's counts and who was held back, and why; AF3: the coverage, the seconds, the line), "flag_cards" (every flag card, its key, its flag's key, its choices, its state on the Worker,
which choice was saved) and "acks" (each "Keep it as is" saved: record_ack, from gm_moves.apply_injury).
"""

from __future__ import annotations

import hashlib
import json
import re
import sys
import threading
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
KINDS = ("back", "date", "range", "season", "reeval", "unknown")
OUT_TAGS = ("O", "OFS")
HURT_TAGS = (*OUT_TAGS, "D")              # IC1 (Nick 1-01, Cooper Flagg): Doubtful is checked every night, like O
NO_DATE_GAMES = 3                         # IC1: a new player with no date in the news is a card once he has missed this many
Q_SAT_GAMES = 2                           # IJ2 (Nick 12-21): a Q who sat this many of his team's games in a row is checked
PLAYS_STATUSES = ("Available", "Probable")
INJURY_REASON = re.compile(r"^\s*injury\s*/\s*illness", re.I)
OPEN_STATES = ("checked", "confirmed")    # the Worker's: a card waiting, or being saved
REQUIRED = ("mode", "model", "per_night", "parallel_checks", "due_days", "valid_days", "effort", "max_tokens", "web_search_max_uses",
            "monthly_cap_usd", "step_budget_s", "keep_days", "flag_cards", "recheck_no_date_days",
            "recheck_dated_days", "recheck_entry_days", "reeval_buffer_days", "recheck_rest_days", "rest_played_row",
            "trusted_domains", "min_searches", "fresh_hours", "escalate_model", "escalate_max_uses")
DOMAIN = re.compile(r"[a-z0-9-]+(\.[a-z0-9-]+)+")         # a trusted domain: bare and lower case ("nba.com")
EPISODE_GAP_DAYS = 7                      # a player Yahoo doesn't have O: checks further apart are two absences
ID1_FORMS = ("add", "season", "set-return", "remove", "minutes")  # a drafted entry (ID1); AF3: its removal; IS1: a limit
CARD_FORMS = ("set-return", "remove", "rest", "rest-remove", "rest-no-entry", "rest-term", "minutes",
              "minutes-remove",                                   # a flag card's choices (ID2; IS1: the last three)
              "add", "plays")                                     # NT1: a new entry with an estimated date; he plays
NO_TIMELINE_SKIP = 2                      # NT1: the first choice's date: he misses this many more games (ask_date)
NO_TIMELINE_DAYS = ((14, "About 2 weeks"), (28, "About a month"))  # NT1: the longer choices
CALL_GRACE_S = 150                        # AF3: past step_budget_s, a call in flight is waited for this long, then left
PUSH_MAX = 30                             # AF3: cards a POST (the Worker takes 40, 200 KB)
EXPIRING = timedelta(hours=36)            # AF3: a card that would lapse before the next night is sent again
LINE_NAMES = 6                            # AF3: names a part of the summary line lists before "and N more"
UNANSWERED = ("refused", "needs_nick")    # the Worker's: he tapped Save and nothing was saved
NO_LONGER = "No longer needed: "          # a closed card's reason (= flag_cards.NO_LONGER, the Worker's check)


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
    if not isinstance(out["model"], str) or not out["model"]:
        raise InjuryDraftsConfigError(f"injury_drafts.model must be a model id, not {out['model']!r}")
    if out["effort"] not in EFFORTS:
        raise InjuryDraftsConfigError(f"injury_drafts.effort must be one of {EFFORTS}, not {out['effort']!r}")
    for k, lo, hi in (("per_night", 1, 100), ("parallel_checks", 1, 4), ("due_days", 0, 14), ("valid_days", 1, 7), ("max_tokens", 1024, 64000),
                      ("web_search_max_uses", 1, 10), ("step_budget_s", 30, 840), ("keep_days", 7, 365),
                      ("recheck_no_date_days", 0, 14), ("recheck_dated_days", 0, 30), ("recheck_entry_days", 0, 30),
                      ("reeval_buffer_days", 0, 60), ("recheck_rest_days", 0, 30), ("rest_played_row", 1, 10),
                      ("min_searches", 1, 10), ("fresh_hours", 0, 720), ("escalate_max_uses", 1, 10)):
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
    if not isinstance(out["escalate_model"], str) or not out["escalate_model"]:          # IF1
        raise InjuryDraftsConfigError(f"injury_drafts.escalate_model must be a model id, not {out['escalate_model']!r}")
    if out["fresh_hours"]:
        for k in ("web_search_max_uses", "escalate_max_uses"):
            if out[k] < out["min_searches"]:
                raise InjuryDraftsConfigError(f"injury_drafts.{k} ({out[k]}) is below min_searches ({out['min_searches']}): "
                                              "no answer could pass the freshness gate (IF1)")
    return out


def api_config(cfg: dict, full: dict = None, *, escalate: bool = False) -> dict:
    """The Conversation's settings: this step's own model (injury_drafts.model; Nick 12-17: Sonnet 5.5, the newsletter
    stays on its model) priced from the NEWSLETTER's price list, under the newsletter's monthly cap (one key, one
    workspace, one price list: auto_newsletter_api.newsletter_config), with this step's effort, max_tokens and
    searches. A model with no prices in newsletter.drafting.prices_usd_per_mtok raises. escalate (IF1): the re-check's
    model and searches instead (injury_drafts.escalate_model, escalate_max_uses)."""
    import copy
    from .auto_newsletter_api import newsletter_config
    if full is None:
        from .data_loader import _LEAGUE_CONFIG
        full = _LEAGUE_CONFIG
    mine = copy.deepcopy(full)
    mine["newsletter"]["drafting"]["model"] = cfg["escalate_model"] if escalate else cfg["model"]
    nl = newsletter_config(mine)
    return {"model": nl["model"], "effort": cfg["effort"], "cap": nl["cap"],
            "max_tokens": {"injury": cfg["max_tokens"]},
            "web_search_max_uses": cfg["escalate_max_uses"] if escalate else cfg["web_search_max_uses"],
            "prices": nl["prices"]}


# =============================================================================
# the record (league state)
# =============================================================================

def read_record(base) -> dict:
    """The record: {"schema", "drafts", "flag_cards" (ID2), "acks" (ID2)}; the ID2 lists default empty (a
    record from before ID2)."""
    p = Path(base) / RECORD_REL
    if not p.is_file():
        return {"schema": SCHEMA, "drafts": [], "flag_cards": [], "acks": [], "confirmed": [], "rest_checks": []}
    blob = json.loads(p.read_text(encoding="utf-8"))
    if blob.get("schema") != SCHEMA or not isinstance(blob.get("drafts"), list):
        raise ValueError(f"{RECORD_REL.as_posix()} is not a schema-{SCHEMA} drafts record")
    for k in ("flag_cards", "acks", "confirmed", "rest_checks"):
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
                                                "confirmed": [a for a in rec.get("confirmed") or []
                                                              if datetime.fromisoformat(a["at"]) >= cut],
                                                "rest_checks": [a for a in rec.get("rest_checks") or []
                                                                if datetime.fromisoformat(a["at"]) >= cut],
                                                **({"last_run": rec["last_run"]} if rec.get("last_run") else {})})


def record_ack(base, key: str, code: str, at: datetime) -> dict:
    """ID2: "Keep it as is" saved on flag card `key` (gm_moves.apply_injury, receipt `code` at `at`): its flag goes
    quiet (open_flags.kept) until the flag's signature changes. AF3: and "Keep entry as is" on a draft's card
    (keep_card). Either one on an injury entry is also Nick's word that the entry is right: a "confirmed" row, the
    player, the entry as it stood at the tap, the time. {"verdict": "applied" | "already", "player", "flag_key"}.
    RAISES ValueError when the card isn't in the record, or a draft's entry is gone (nothing written)."""
    from .data_loader import atomic_write_json
    rec = read_record(base)
    c = next((c for c in rec["flag_cards"] if c.get("key") == key), None)
    d = None if c is not None else next((d for d in rec["drafts"] if d.get("key") == key and d.get("choices")), None)
    if c is None and d is None:
        raise ValueError("that card isn't in the drafts record (output/injury_drafts.json): nothing was kept")
    who, fkey = (c or d)["player"], c["flag_key"] if c is not None else d["key"]
    if any(a.get("code") == code for a in [*rec["acks"], *rec["confirmed"]]):
        return {"verdict": "already", "player": who, "flag_key": fkey}
    stamp = at.isoformat(timespec="seconds")
    e = entry_of(base, who) if c is None or c.get("subject") == "injury" else None
    if c is None and e is None:
        raise ValueError(f"{who} has no injury entry now: there was nothing to keep")
    if c is not None:
        rec["acks"].append({"flag_key": fkey, "player": who, "kind": c["flag_kind"], "key": key, "code": code,
                            "at": stamp})
    if e is not None:
        rec["confirmed"].append({"player": who, "entry": entry_shape(e), "key": key, "code": code, "at": stamp})
    atomic_write_json(Path(base) / RECORD_REL, rec)
    return {"verdict": "applied", "player": who, "flag_key": fkey}


def entry_shape(e: dict) -> dict:
    """What an entry says, as a confirmation keeps it."""
    return {k: e.get(k) for k in ("return_date", "notes", "updated_at")}


def entry_of(base, player: str) -> Optional[dict]:
    """His injury entry as the file stands, or None."""
    from .data_loader import PlayerIndex
    blob = json.loads((Path(base) / "config" / "INJURY_OVERRIDES.json").read_text(encoding="utf-8"))
    return PlayerIndex({str(e["player_name"]): e for e in blob.get("players") or []}).get(player)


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
        if d.get("card") == "flag" or d.get("choices"):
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


def _when(text) -> Optional[datetime]:
    """An ISO time with its offset, or None (a bare date, a time with no offset, anything else)."""
    try:
        t = datetime.fromisoformat(str(text).strip().replace("Z", "+00:00"))
    except (TypeError, ValueError):
        return None
    return t if t.tzinfo is not None and len(str(text).strip()) > 10 else None


def report_lines(rows: list, upto: datetime = None) -> dict:
    """IF1: {folded player: [{"at" (the report's filed time, ISO), "status", "reason"}], oldest first}: his line in every
    NBA report read at or before upto (output/nba_injury_reports.jsonl's ok rows, same_as resolved; a report read twice
    counts once), the first game each report lists him for."""
    by_id = {r.get("run_id"): r for r in rows}
    got, seen = [], set()
    for r in rows:
        if r.get("outcome") != "ok":
            continue
        ra = _when(r.get("read_at"))
        if upto is not None and ra is not None and ra > upto:
            continue
        src = by_id.get(r["same_as"]) if "same_as" in r else r
        fa = _when((src or {}).get("filed_at") or r.get("filed_at"))
        if src is None or "entries" not in src or fa is None or fa in seen:
            continue
        seen.add(fa)
        got.append((fa, src["entries"]))
    out = {}
    for fa, entries in sorted(got, key=lambda x: x[0]):
        first = {}
        for e in entries:
            f, g = _fold(e.get("player") or ""), str(e.get("game_date") or "")
            if f and (f not in first or g < first[f][0]):
                first[f] = (g, str(e.get("status") or ""), str(e.get("reason") or ""))
        for f, (_g, st, why) in first.items():
            out.setdefault(f, []).append({"at": fa.isoformat(), "status": st, "reason": why})
    return out


def same_reason(a, b) -> bool:
    """IF1: two NBA report reasons say the same thing. The report's PDF cuts a reason off on some nights ("Right Metacarpal
    Fracture", "Right Metacarpal", then the whole again) and leaves it blank on others: a blank one, or one the other
    starts with, is the same reason."""
    def norm(s):
        return " ".join(re.sub(r"^\s*injury\s*/\s*illness\s*-\s*", "", str(s or ""), flags=re.I).lower().split())
    x, y = norm(a), norm(b)
    return not x or not y or x.startswith(y) or y.startswith(x)


def report_change(lines: list) -> tuple:
    """IF1: (his latest NBA report line, the filed time it last changed: ISO) from report_lines' rows, or (None, None). A
    change is a status other than his previous listed line's, or a reason that isn't the same (same_reason); his first
    listing is one."""
    last, at = None, None
    for x in lines:
        if last is None or x["status"] != last["status"] or not same_reason(x["reason"], last["reason"]):
            at = x["at"]
        last = x
    return last, at


def season_last(base) -> date:
    """The fantasy season's last day (phone_entries.season_bounds: the last day the phone grammar takes)."""
    from . import phone_entries as pe
    return pe.season_bounds(json.loads((Path(base) / "config" / "SCHEDULE.json").read_text(encoding="utf-8")))[1]


def sat_last(days: Optional[dict], team_dates, today: date, n: int) -> Optional[bool]:
    """IJ2: whether he sat every one of his team's last n games before today, by the box scores (days:
    player_actuals.find_days'). None: not known (no box scores for him, a game missing from them, under n games)."""
    last = sorted(d for d in team_dates or () if d < today)[-n:]
    got = [(days or {}).get(d.isoformat()) for d in last]
    if len(last) < n or any(v is None for v in got):
        return None
    return all(int(v[1] or 0) < 1 for v in got)


def q_sat(base, pool: dict, today: date) -> dict:
    """IJ2: pool rows tagged Q with no entry and no ruling get "q_sat" (sat_last). {"unknown": [names nothing is known
    of], "error": why none could be read, or None}. SOFT: it never costs the night's other checks, and it says so."""
    qs = {n: c for n, c in pool.items() if c["tag"] == "Q" and c["entry"] is None and not c["plays"]}
    out = {"unknown": [], "error": None}
    if not qs:
        return out
    try:
        from . import flag_cards as fc, player_actuals as pa
        dates, actuals = fc.team_dates(base), pa.load(base, required=False)
        for n, c in qs.items():
            c["q_sat"] = sat_last(pa.find_days(actuals, n) if actuals else None,
                                  dates.get(str(c.get("nba_team") or "").upper()), today, Q_SAT_GAMES)
            if c["q_sat"] is None:
                out["unknown"].append(n)
    except Exception as e:                               # noqa: BLE001 -- named in the run's notes
        out["error"] = f"{type(e).__name__}: {e}"
    return out


def facts(base, now: datetime, *, records: list = None, report: dict = None, cfg_full: dict = None,
          also=(), history: list = None) -> dict:
    """What the engine already knows, read from state (nothing fetched, nothing written):
    {"today", "week", "run_id", "pool": {name: {...}}, "entries", "plays", "report_ok", "raw_rostered",
    "raw_free_agents" (None: the tag record has no free-agent list)}. also (ID2): free agents in the pool
    whatever their projection (a passed return date's flag: its news check). IF1: each pool row also has "tag_at" (when
    Yahoo's tag as it is now began: episode_start, or None), "report_line" and "report_changed_at" (report_change, from
    history: the NBA report rows, read from output/nba_injury_reports.jsonl when None)."""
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
    limits = PlayerIndex({str(e["player_name"]): e for e in blob.get("minutes") or []})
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
    season_end = season_last(base).isoformat()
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
                      "entry": entries.get(name), "plays": plays.get(name) is not None, "season_end": season_end,
                      "minutes": limits.get(name)}
    for n, tg in raw_r.items():
        add(n, tg, "rostered")
    for n, tg in raw_fa.items():
        if n not in pool:
            add(n, tg, "free agent")
    index = tag_index(records)
    rl = report_lines(nr.read_rows(base) if history is None else history, upto=now)
    for n, v in pool.items():
        v["since"] = tag_since(index, n, v["tag"]) or row["league_day"]
        v["episode"] = episode_start(index, n, v["tag"]) if v["tag"] in OUT_TAGS or v["report"] else None
        v["tag_at"] = episode_start(index, n, v["tag"])                  # IF1: the freshness gate's "what changed"
        v["report_line"], v["report_changed_at"] = report_change(rl.get(_fold(n), []))
    tagged = PlayerIndex({n: True for n in raw_r})
    q = q_sat(base, pool, today)                         # IJ2
    return {"today": today, "q": q, "week": int(row.get("week") or 0), "tag_run": row["run_id"], "pool": pool,
            "all_entries": [str(e["player_name"]) for e in blob.get("players") or []],
            "untagged": sorted(str(n) for names in rosters.values() for n in names if tagged.get(str(n)) is None),
            "rest": [dict(e) for e in blob.get("rest") or []], "tags": PlayerIndex({**raw_fa, **raw_r}), "entries": entries,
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
        if c["tag"] == "D":                              # IC1
            return "new", "tag-d", f"Yahoo has had him D since {_md(date.fromisoformat(c['since']))}, with no injury entry"
        if c["tag"] == "Q" and c.get("q_sat"):           # IJ2
            return "new", "tag-q", (f"Yahoo has him Q and he sat his team's last {Q_SAT_GAMES} games, "
                                    "with no injury entry")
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
    if c["tag"] in HURT_TAGS and (rd - today).days <= due_days:
        what = "passed" if rd < today else "is due"
        return "update", "due", f"his entry's return {_md(rd)} {what} and Yahoo still has him {c['tag']}"
    if (rd - today).days > due_days and (c["tag"] in HURT_TAGS or _report_first(c, ("Out",), injury_only=True)):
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
    if (s.get("report") == "Out" and s.get("tag") in OUT_TAGS) or (s.get("report") == "Doubtful" and s.get("tag") == "D"):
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
    if ck.get("kind") in ("season", "back"):
        return (ck["kind"],)
    return ("date", ck["date"]) if ck.get("date") else None


def seen_key(d: dict) -> Optional[tuple]:
    """news_key of a card he has seen: one that asked to remove his entry said "back", whatever the answer's kind."""
    return ("back",) if d.get("back") else news_key(d.get("checked"))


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


def check_due(c: dict, kind: str, code: str, sig: dict, hist: list, cfg: dict, now: datetime,
              untrusted: bool = False) -> dict:
    """Is he checked tonight? (AF1: the docstring's WHEN HE IS CHECKED AGAIN; the one rule.) {"due", "first" (a
    first-time check), "rule" ("first" | "changed" | "no-date" | "dated" | "entry" | "passed" | "reeval" |
    "untrusted"),
    "last" (the league day of his last check, or None), "on" (the day he is due, or None: never), "why" (the
    words for a player held back), "context"}. hist: checks_by_player's, his. untrusted: rests_on_untrusted's."""
    today = now.date()
    ctx = context(c, kind, hist, now)
    out = {"due": True, "first": True, "rule": "first", "last": None, "on": today, "why": None, "context": ctx}
    if untrusted:                                        # AF3: now, not on the entry's schedule
        return {**out, "first": False, "rule": "untrusted",
                "last": _league_day(hist[-1]["drafted_at"], now) if hist else None}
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
    nd = _date(((last or {}).get("checked") or {}).get("date")) if kind == "new" and code != "recheck-entry" else None
    if nd is not None and on is not None and max(nd, checked) + timedelta(days=1) < on:
        on, rule = max(nd, checked) + timedelta(days=1), "passed"     # AF3: the news's own day came and he is still out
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


def is_news(c: dict, ck: dict, back: Optional[str] = None) -> bool:
    """AF1 rule 4: whether tonight's answer is news to him: only a date or a kind other than what he last saw, and
    (an update) other than his entry's. A question he has seen no card about: a new player's answer is news
    whatever it says (the "no date yet" card too), an update's when it has a date. The first check of an update
    keeps ID1's own words for no change ("unchanged", "no-date"; asks() says which of them is a card).
    AF3: back (is_back's evidence) is news until he has seen the card that asks to remove the entry; an entry that rested
    on an untrusted outlet (rule "untrusted") is news unless a trusted one confirms its date."""
    if c["kind"] == "update" and limit_news(c, ck):      # IS1: a minutes limit he hasn't seen
        return True
    k, seen = ("back",) if back else news_key(ck), last_seen(c.get("context") or [])
    first = not c.get("context") and c.get("trigger") != "recheck-entry"
    if c["kind"] == "update":
        his = str(c["entry"].get("return_date") or "")[:10]
        if k == ("date", his):
            return first
        if k == ("season",) and (not his or his == c.get("season_end")):
            return False                                 # the entry has him out to the season's last day already
        if c.get("rule") == "untrusted" and not (k is not None and seen is not None and seen_key(seen) == k):
            return True
    if seen is not None:
        return k is not None and seen_key(seen) != k
    return k is not None or c["kind"] == "new" or first


def limit_news(c: dict, ck: dict) -> bool:
    """IS1: the answer gives a minutes limit other than the one he has on file or was last shown."""
    m = ck.get("minutes")
    if not m:
        return False
    shown = ((last_seen(c.get("context") or []) or {}).get("checked") or {}).get("minutes")
    return not any(x and x.get("limit") == m["limit"] for x in (c.get("minutes"), shown))


def rests_on_untrusted(c: dict, raw_hist: list, trusted_domains) -> bool:
    """AF3 (Nick 12-17): his entry's return date is one a check cited from an outlet that isn't trusted (from before
    AF2), no check cited it from a trusted one, and he hasn't been looked at under AF2's rule since: due now. One
    check under the rule ends it. raw_hist: checks_by_player's, his, as drafted."""
    e = c["entry"]
    if e is None:
        return False
    rd = str(e.get("return_date") or "")[:10]
    made = [d for d in raw_hist if (d.get("checked") or {}).get("cited") and not d["checked"].get("no_trusted_source")
            and (d["checked"].get("date") == rd if rd else d["checked"].get("kind") == "season")]
    if not made or any(trusted_host(d["checked"]["cited"], trusted_domains) for d in made):
        return False
    return not any("no_trusted_source" in (d.get("checked") or {}) for d in raw_hist
                   if d["drafted_at"] > made[-1]["drafted_at"])


def _order(c: dict) -> tuple:
    return (not c["first"], c["scope"] != "rostered", 0 if c["first"] else (c["last_check"] or date.min).toordinal(),
            -date.fromisoformat(c["since"]).toordinal(), c["player"])


def _candidate(c: dict, kind: str, code: str, why: str, sig: dict, due: dict) -> dict:
    return {**c, "kind": kind, "trigger": code, "why": why, "signature": sig, "first": due["first"],
            "rule": due["rule"], "last_check": due["last"], "context": due["context"]}


def candidates(fx: dict, rec: dict, cfg: dict, now: datetime) -> tuple:
    """([candidate], [(player, why held back)]), candidates in the docstring's order. Not capped here (run()
    takes per_night, the safety ceiling, and names the rest)."""
    raw = checks_by_player(rec)
    hist = {f: [by_trust(d, cfg["trusted_domains"]) for d in ds] for f, ds in raw.items()}
    out, blocked = [], []
    for name, c in fx["pool"].items():
        t = trigger_of(c, fx["today"], cfg["due_days"])
        shaky = rests_on_untrusted(c, raw.get(_fold(name)) or [], cfg["trusted_domains"])
        if shaky and (t is None or t[1] == "recheck-entry"):
            t = ("update", "recheck-entry", "his entry's return date came from an outlet that isn't on the trusted list")
        if t is None:
            if c["entry"] is None and c["tag"] in HURT_TAGS:           # nobody out is passed over in silence
                blocked.append((name, "you ruled he plays" if c["plays"] else
                                "his O isn't confirmed yet (a late scratch)"))
            continue
        kind, code, why = t
        sig = signature(c, kind, code)
        due = check_due(c, kind, code, sig, hist.get(_fold(name)) or [], cfg, now, untrusted=shaky)
        if not due["due"]:
            blocked.append((name, due["why"]))
            continue
        out.append(_candidate(c, kind, code, why, sig, due))
    out.sort(key=_order)
    return out, sorted(blocked)


# =============================================================================
# AF3: coverage -- nobody out is unaccounted for
# =============================================================================

def _tag_code(tag: str) -> str:
    """A new player's trigger by his Yahoo tag alone."""
    return {"OFS": "tag-ofs", "D": "tag-d", "Q": "tag-q"}.get(tag, "tag-o")


def open_cards(rec: dict, now: datetime) -> dict:
    """{(folded player, subject): card} for every card waiting for him or being saved, as the record knows: the newest
    card of each player and subject (the Worker expires the older one), when it is open (flag_cards.is_open)."""
    from .flag_cards import is_open
    last = {}
    for d in rec["drafts"]:
        if d.get("status") == "card" and not d.get("folded") and not d.get("superseded"):
            k = (_fold(d["player"]), "injury")
            if k not in last or _sent(d) >= _sent(last[k]):
                last[k] = d
    for c in rec.get("flag_cards") or []:
        k = (_fold(c["player"]), c["subject"])
        if c.get("pushed") and (k not in last or _sent(c) >= _sent(last[k])):
            last[k] = c
    return {k: c for k, c in last.items() if is_open(c, now)}


def _sent(d: dict) -> datetime:
    return datetime.fromisoformat(d.get("sent_at") or d["drafted_at"])


def coverage(fx: dict, rec: dict, cfg: dict, now: datetime) -> dict:
    """Is everyone who is out accounted for? (AF3 3.4, the one definition of "covered".) Every ROSTERED player tagged O,
    OFS or INJ, and every FREE AGENT at the drafter's bar (the pool) tagged so, is covered by his injury entry, his
    open card, a scheduled re-check (a check of this absence in the record, and a schedule), or Nick's ruling that he
    plays. {"covered": {how: n}, "missed": [{"player", "scope", "why"}]}. A rostered player Yahoo's tags don't list at
    all is missed too: nobody knows whether he is out. IC1 (Nick 1-01): D counts too, and a Q who sat his team's last
    Q_SAT_GAMES games: everyone the checker is meant to check. Any other Q is left out."""
    hist = {f: [by_trust(d, cfg["trusted_domains"]) for d in ds] for f, ds in checks_by_player(rec).items()}
    cards = open_cards(rec, now)
    covered, missed = {}, []
    for name, c in fx["pool"].items():
        if c["tag"] not in (*HURT_TAGS, "INJ") and not (c["tag"] == "Q" and c.get("q_sat")):
            continue
        f = _fold(name)
        how = "entry" if c["entry"] is not None else "ruled" if c["plays"] else "card" if (f, "injury") in cards else None
        if how is None:                                  # check_due is the one schedule: a check, and a day for the next
            code = _tag_code(c["tag"])
            due = check_due(c, "new", code, signature(c, "new", code), hist.get(f) or [], cfg, now)
            how = "re-check" if not due["first"] and due["on"] is not None else None
        if how is not None:
            covered[how] = covered.get(how, 0) + 1
        else:
            missed.append({"player": name, "scope": c["scope"],
                           "why": "his O isn't confirmed yet (a late scratch)" if c["unconfirmed"] else
                           f"Yahoo has him {c['tag']}, with no entry, card or check"})
    missed += [{"player": n, "scope": "rostered", "why": "Yahoo's tags don't list him"} for n in fx["untagged"]]
    return {"covered": covered, "missed": missed}


def missed_candidates(fx: dict, missed: list, cands: list) -> list:
    """The missed players nothing else checks tonight, as candidates: so a miss lasts one night at most."""
    have = {c["player"] for c in cands}
    out = []
    for m in missed:
        c = fx["pool"].get(m["player"])
        if c is None or m["player"] in have:
            continue
        code = _tag_code(c["tag"])
        why = f"Yahoo has him {c['tag']}, with no injury entry"
        out.append(_candidate(c, "new", code, why, signature(c, "new", code),
                              {"first": True, "rule": "missed", "last": None, "context": []}))
    return out


# =============================================================================
# IS1: temporary rest entries
# =============================================================================

def rest_due(base, fx: dict, rec: dict, cfg: dict, now: datetime) -> dict:
    """Which temporary rest entries' news is checked tonight, by rest_patterns.check_day: {"due": [jobs for check_all, the
    longest unchecked first], "later": {player: the day he is due}, "quiet": {player: why nothing checks him}}. Not
    checked: one the box scores already answer, one whose "cleared" news has a card waiting, and a player who is out
    (Yahoo's O or OFS, or an injury entry with a return to come): his injury is what's followed."""
    from . import absence, flag_cards as fc, player_actuals as pa, rest_patterns as rp
    from .data_loader import PlayerIndex
    out = {"due": [], "later": {}, "quiet": {}}
    today = now.date()
    mine = [e for e in fx["rest"] if e.get("term") == "temporary"]
    if not mine:
        return out
    dates, actuals = fc.team_dates(base), pa.load(base, required=False)
    for e in mine:
        n = str(e["player_name"])
        tag, inj = _tag(fx["tags"].get(n)), fx["entries"].get(n)
        rd = _date((inj or {}).get("return_date"))
        team = dates.get(str(e.get("nba_team") or "").upper()) or []
        checks = rest_checks_of(rec, e)
        if tag in OUT_TAGS or (inj is not None and (rd is None or rd > today)):
            out["quiet"][n] = "he's out: his injury is followed"
            continue
        days = pa.find_days(actuals, n) if actuals else None
        if rp.entry_question(e, days, team, today - timedelta(days=1), cfg["rest_played_row"]):
            out["quiet"][n] = "the box scores answer it"
            continue
        if checks and checks[-1]["status"] == "cleared" and not any(
                a.get("flag_key") == fc.question_key(fc.cleared_question(e, checks[-1])) for a in rec.get("acks") or []):
            out["quiet"][n] = "his card is open"
            continue
        last = _league_day(checks[-1]["at"], now) if checks else None
        on = rp.check_day(e, last, team, today, cfg["recheck_rest_days"])
        if on is None:
            out["quiet"][n] = "re-checks are off in the config"
        elif on > today:
            out["later"][n] = on
        else:
            second = next((d for d in sorted(absence.b2b_second_nights(team)) if d > today), None)
            out["due"].append({"player": n, "kind": "rest", "rest": e, "tag": tag, "since": rp.rest_since(e).isoformat(),
                               "last": last, "nights": [second - timedelta(days=1), second] if second else None})
    out["due"].sort(key=lambda j: (j["last"] or date.min, j["player"]))
    return out


def rest_checks_of(rec: dict, e: dict) -> list:
    """The answered checks of this rest entry (this pattern: from the day it began), oldest first."""
    from .rest_patterns import rest_since
    f, since = _fold(e["player_name"]), rest_since(e).isoformat()
    return sorted((x for x in rec.get("rest_checks") or [] if _fold(x["player"]) == f and x["since"] == since),
                  key=lambda x: x["at"])


# =============================================================================
# the model
# =============================================================================

SYSTEM = ("You check NBA injury news for the commissioner of a small fantasy basketball league. Search the web for "
          "the newest reporting on one player's injury and his expected return, then answer with ONE JSON object and "
          "nothing else: no preamble, no code fence.")

RULES = """Rules:
1. Use only what your search results say. Every source you list must be a page your search returned; number them 1, 2, ...
2. return.kind: the first of these that a source gives, from the newest reporting:
   - "back": a source says he has ALREADY returned from this injury: he has played, or he is cleared and off the injury
     report. Give "date" as YYYY-MM-DD: the day he played again or was cleared. "Expected to return", "probable", "could
     return" and "his next chance to play" are NOT "back".
   - "date": a source states a specific return date, or the game he returns in or is probable for. Give "date" as
     YYYY-MM-DD. A stated return date always beats a re-evaluation, whether it is sooner or later. "Questionable",
     "doubtful" or "a game-time decision" for a game is NOT a return date. Neither is the "est. return date" an injury list
     or a game preview prints beside every player: look for what the team or a reporter said.
   - "range": a source states how long he will be out ("two to three weeks", "at least a month"). Give "low" and "high" as
     numbers (high null for "at least"; both the same for a single figure), "unit" ("days" or "weeks") and "from"
     (YYYY-MM-DD: the date the source counts from, usually its own date or the injury's).
     Do NOT turn a duration into a date yourself.
   - "season": a source says he is out for the rest of the season.
   - "reeval": a source says only when he will be re-evaluated, re-examined or next checked ("will be re-evaluated in 10-14
     days", "re-evaluated Dec. 24", "his next check is in two weeks"). Give the window as a range's "low", "high", "unit" and
     "from", or the stated day as "date". It is NOT a return date: do not add time to it or turn it into one; say in the
     reason that it is a re-evaluation.
   - "unknown": only when no source gives any timeline at all: "day-to-day", "questionable", "no timetable" or "out
     indefinitely", with no date, duration or re-evaluation anywhere.
3. return.source: the number of the source the timeline comes from; return.quote: its exact words giving the timeline (at most
   25 words; for "back", the words that say he returned). Both empty for "unknown".
4. Trusted outlets: <TRUSTED> (and their subdomains). When any of them gives a timeline, answer with the newest one they give
   and cite that outlet, even if another site gives the same one or a more exact one: only the source you cite is judged.
   If only other sites give a timeline, still answer with it and cite the site it comes from. Never cite an outlet for a
   timeline it doesn't give.
5. Prefer the newest reporting. When sources disagree, follow the newest team announcement or national reporter and say so in
   the reason.
6. injury: the injury in a few words ("left hamstring strain"), no commas; null if no source names it.
7. reason: one short sentence for the commissioner. confidence: "high", "medium" or "low".
8. details: what the injury is, for the league's injury record. source: the number of the trusted outlet that describes it
   best; quote: its exact words naming the injury (at most 25 words). Then, ONLY what that quote itself says, null for the
   rest: body_part (one of <PARTS>); side ("left" or "right"); type (one of <TYPES>); grade (1, 2 or 3, a sprain's or a
   strain's). Never infer one: "ankle injury" has no type. With two injuries, the one keeping him out longest. The
   whole of details is null when no trusted outlet describes it.
9. minutes: only when a trusted outlet says his minutes are, or will be, limited when he plays ("on a 17-minute restriction",
   "limited to about 20 minutes", "he'll be on a minutes limit"), and nothing newer says it was lifted. source: its number;
   quote: its exact words (at most 25 words); limit: the number in the quote (the higher of a range), null when it gives none;
   for: the quote's own words for how long ("his first few games", "through the weekend"), null when it doesn't say.
   Otherwise minutes is null.
10. absence: only when a trusted outlet says he will miss more than his team's next game, or that there is no timetable for
   him ("expected to miss time", "out indefinitely", "won't travel on the trip"). source: its number; quote: its exact words
   (at most 25 words). "Out tonight" or "day-to-day" alone is not that: then absence is null.

The JSON object:
{"injury": "...", "return": {"kind": "back|date|range|season|reeval|unknown", "date": null, "low": null, "high": null, "unit": null,
 "from": null, "source": null, "quote": ""}, "reason": "...", "sources": [{"n": 1, "title": "...", "outlet": "...",
 "date": "YYYY-MM-DD", "published": null, "url": "https://..."}], "confidence": "medium",
 "details": {"body_part": null, "side": null, "type": null, "grade": null, "source": null, "quote": ""},
 "minutes": null or {"limit": null, "for": null, "source": 1, "quote": "..."},
 "absence": null or {"source": 1, "quote": "..."}}"""

REST_RULES = """The league's file has him sitting out back-to-backs for now, while he eases back. Find whether that still holds.
Rules:
1. Use only what your search results say. Every source you list must be a page your search returned; number them 1, 2, ...
2. rest.status, from the newest reporting:
   - "cleared": a source says he is cleared, expected or planned to play BOTH nights of a back-to-back, or that the restriction
     on back-to-backs is over. "Cleared to play" in one game, or off the injury report, is NOT enough.
   - "resting": a source says he is still being held out of one night of back-to-backs.
   - "unknown": no source says either.
3. rest.source: the number of the source that says so; rest.quote: its exact words (at most 25). Both empty for "unknown".
4. Trusted outlets: <TRUSTED> (and their subdomains). Cite one of them when any says so: only the source you cite is judged.
5. reason: one short sentence for the commissioner. confidence: "high", "medium" or "low".

The JSON object:
{"rest": {"status": "cleared|resting|unknown", "source": null, "quote": ""}, "reason": "...", "sources": [{"n": 1, "title": "...",
 "outlet": "...", "date": "YYYY-MM-DD", "url": "https://..."}], "confidence": "medium"}"""


def rest_prompt(c: dict, today: date, trusted_domains) -> str:
    """IS1: a temporary rest entry's question (rest_due's row)."""
    from .absence import rest_text
    e = c["rest"]
    lines = [f"Today is {today.isoformat()} (US Pacific).", f"Player: {c['player']}"
             + (f" ({e['nba_team']})" if e.get("nba_team") else ""), f"Yahoo's status: {c['tag']}",
             f"The league's entry: he {rest_text({k: e[k] for k in ('kind', 'n') if k in e})}, since {c['since']}."]
    if c.get("nights"):
        lines.append("His team's next back-to-back: " + " and ".join(d.isoformat() for d in c["nights"]) + ".")
    return "\n".join(lines) + "\n\n" + REST_RULES.replace("<TRUSTED>", ", ".join(trusted_domains))


SEARCH = """How to search (IF1: the newest reporting is the whole point; reporting from days ago is not enough):
- Search at least <MIN> times. Your FIRST search is exactly: <FIRST>
- Then search his team and the injury, with today's date (for example: <SECOND>), and follow anything newer the results
  point to (a team announcement, a national reporter, a beat writer).
- Read the newest results first. Find reporting NEWER than what the league already knows (above).
- For every source you list, give the day the page itself says it was published or updated ("date"), and "published":
  that moment with its time and UTC offset ("2026-12-18T17:26-05:00") when the page shows a time, else null. Never
  today's date unless the page says so."""


def _words(d: date) -> str:
    return f"{d:%B} {d.day}"


def prompt(c: dict, today: date, trusted_domains, *, min_searches: int = None, now: datetime = None) -> str:
    """One player's question. trusted_domains: the config's (RULES names them: one definition). min_searches (IF1): the
    search rules (SEARCH: at least that many, the first a dated one) and what the league already knows, with its times:
    Yahoo's tag and since when, his NBA report line and when it was filed, his entry and when it was last changed."""
    if c.get("rest"):
        return rest_prompt(c, today, trusted_domains)
    from . import injury_ledger as il
    now = now or datetime(today.year, today.month, today.day, 12)
    ta = _when(c.get("tag_at"))
    since = f" (since {when_text(ta, now)})" if ta is not None and now.tzinfo is not None else ""
    lines = [f"Today is {today.isoformat()} (US Pacific).", f"Player: {c['player']}"
             + (f" ({c['nba_team']})" if c.get("nba_team") else ""),
             f"Yahoo's status: {c.get('yahoo_status') or c['tag']}{since}" + (f"; Yahoo's note: {c['yahoo_note']}"
                                                                             if c.get("yahoo_note") else "")]
    for r in (c.get("report") or [])[:3]:
        lines.append(f"NBA official injury report: {r['status']} for the game on {r['game_date']}"
                     + (f" ({r['reason']})" if r["reason"] else ""))
    rl = c.get("report_line") or {}
    ra = _when(rl.get("at"))
    if min_searches and ra is not None and now.tzinfo is not None:
        changed = _when(c.get("report_changed_at"))
        lines.append(f"His latest NBA report line (the report filed {when_text(ra, now)}): {rl.get('status')}"
                     + (f" ({rl['reason']})" if rl.get("reason") else "")
                     + (f"; listed so since {when_text(changed, now)}" if changed is not None and changed != ra else ""))
    e = c.get("entry")
    if e is not None:
        ch = _when(e.get("updated_at"))
        lines.append("The league's current injury entry for him: "
                     + (f"back {e['return_date']}" if e.get("return_date") else "out for the season")
                     + (f" (notes: {e['notes']})" if e.get("notes") else "")
                     + (f", last changed {when_text(ch, now)}" if min_searches and ch is not None and now.tzinfo is not None
                        else "")
                     + ". Check whether the news still supports it.")
    lines.append(f"Why we're asking: {c['why']}.")
    head = "\n".join(lines)
    if min_searches:
        hurt = re.sub(r"[,;]", " ", str((e or {}).get("notes") or c.get("yahoo_note") or "injury")).split()
        team = c.get("nba_team") or "his team"
        head = ("What the league already knows (find reporting newer than this):\n" + head + "\n\n"
                + SEARCH.replace("<MIN>", str(int(min_searches)))
                .replace("<FIRST>", f"\"{c['player']} injury {_words(today - timedelta(days=1))}\"")
                .replace("<SECOND>", f"\"{team} {c['player']} {' '.join(hurt[:4])} update {_words(today)}\""))
    return head + "\n\n" + RULES.replace("<TRUSTED>", ", ".join(trusted_domains)).replace(
        "<PARTS>", ", ".join(il.BODY_PARTS)).replace("<TYPES>", ", ".join(il.TYPES))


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


def counted_sources(ans: dict, searched: dict) -> tuple:
    """(the answer's sources the search really returned, {its number: source}, [what was dropped])."""
    srcs, by_n, problems = [], {}, []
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
               "url": hit["url"],
               # IF1: the engine's own read of when it was published (source_time); the Worker keeps only the four above
               "published": str(s.get("published")).strip()[:40] if _when(s.get("published")) else None,
               "page_age": str(hit.get("page_age") or "")[:40] or None}
        if len(srcs) < MAX_SOURCES:
            srcs.append(row)
            if isinstance(s.get("n"), int):
                by_n[s["n"]] = row
    return srcs, by_n, problems


def trusted_claim(claim, by_n: dict, trusted_domains, what: str) -> tuple:
    """IS1: the source and quote a claim rests on, as a return date's are judged (AF2): (source, quote, None), or
    (None, None, why it is dropped)."""
    src = by_n.get(claim.get("source")) if isinstance(claim.get("source"), int) else None
    quote = _quote(claim.get("quote"))
    if src is None or not quote:
        return None, None, f"{what}: no source from the search results, or no quote"
    if not trusted_host(src["url"], trusted_domains):
        return None, None, f"{what}: only {url_host(src['url']) or 'an unnamed site'} says it: not a trusted outlet"
    return src, quote, None


def check_details(ans: dict, by_n: dict, trusted_domains) -> tuple:
    """IS1: ("details": {"body_part", "side", "type", "grade", "quote", "url", "outlet"} or None, "minutes":
    minutes_limits.check's or None, [what was dropped and why])."""
    from . import injury_ledger as il, minutes_limits as ml
    dropped, details, minutes = [], None, None
    d, m = ans.get("details"), ans.get("minutes")
    if isinstance(d, dict) and any(d.get(f) is not None for f in il.FIELDS):
        src, quote, why = trusted_claim(d, by_n, trusted_domains, "the injury's details")
        if why:
            dropped.append(why)
        else:
            fields, no = il.trace(d, quote)
            dropped += no
            if any(v is not None for v in fields.values()):
                details = {**fields, "quote": quote, "url": src["url"], "outlet": src["outlet"]}
    if isinstance(m, dict):
        src, quote, why = trusted_claim(m, by_n, trusted_domains, "the minutes limit")
        if why:
            dropped.append(why)
        else:
            minutes, no = ml.check(m, quote, src)
            dropped += no
    return details, minutes, dropped


def check_rest(ans: dict, searched: dict, trusted_domains) -> dict:
    """IS1: a rest check's answer, checked: {"status": "cleared" | "resting" | "unknown", "quote", "url", "outlet",
    "reason", "confidence", "sources", "problems"}. A status that isn't quoted from a trusted page is "unknown"."""
    srcs, by_n, problems = counted_sources(ans, searched)
    r = ans.get("rest") if isinstance(ans.get("rest"), dict) else {}
    status = r.get("status") if r.get("status") in ("cleared", "resting") else "unknown"
    out = {"status": status, "quote": None, "url": None, "outlet": None, "reason": _clean(ans.get("reason"), REASON_CHARS) or None,
           "confidence": ans.get("confidence") if ans.get("confidence") in ("high", "medium", "low") else None,
           "sources": srcs, "problems": problems}
    if status != "unknown":
        src, quote, why = trusted_claim(r, by_n, trusted_domains, f"\"{status}\"")
        if why:
            problems.append(why)
            out["status"] = "unknown"
        else:
            out.update(quote=quote, url=src["url"], outlet=src["outlet"])
    return out


GAME_STATUS = r"(?:questionable|doubtful|iffy|day[- ]to[- ]day|(?:a )?game[- ]time (?:decision|call))"
STATUS_RE = re.compile(rf"\b{GAME_STATUS}\b", re.I)
WILL_BE_STATUS = re.compile(rf"\b(?:will|should|is|are|was|expected to|likely to|set to)(?: \w+){{0,2}} (?:be )?(?:listed )?(?:as )?"
                            rf"{GAME_STATUS}\b|\b{GAME_STATUS} to (?:return|play)\b", re.I)
RETURN_WORDS = re.compile(r"\b(?:will|should|expect\w*|likely|set|slated|scheduled|on track|hop(?:es?|ing)|plans?|planning|"
                          r"aim(?:s|ing)?|target\w*|cleared|probable|available|upgraded to probable|return(?:s|ing)?)\b", re.I)


LISTING_RE = re.compile(r"\best(?:\.|imated)?\s+return\b|\b(?:expected|projected|potential)\s+return(?:\s+date)?\s*:", re.I)


def listing_only(quote) -> bool:
    """IC1 (Nick 1-01): whether a "date" answer's words are an injury list's stock estimate ("out, knee, EST. Return date:
    Jan. 10", a game preview on Cade Cunningham): a site's guess, never an announcement."""
    return bool(LISTING_RE.search(str(quote or "")))


def status_only(quote) -> bool:
    """Whether a "date" answer's own words give only his status for a game ("questionable for Wednesday's game"): not a
    return date. False when they also say he is to return ("questionable, but expected to play Friday")."""
    q = str(quote or "")
    return bool(STATUS_RE.search(q)) and not RETURN_WORDS.search(WILL_BE_STATUS.sub(" ", q))


def window_passed(c: dict, ck: dict, today: date) -> dict:
    """The answer as it bears on an ENTRY: a re-evaluation whose window ended before today gives no date (it says when
    he was to be looked at, and that day has come and gone with him still out): "date" None, "window_passed" its words.
    A player with no entry keeps the engine's date (window + buffer), which is better than none."""
    end = _date(ck.get("reeval_end"))
    if c.get("kind") != "update" or ck.get("kind") not in ("reeval", "range") or end is None or end >= today:
        return ck
    return {**ck, "date": None, "estimate": None, "window_passed": ck.get("basis")}


def check_answer(ans: dict, searched: dict, today: date, *, reeval_buffer_days: int = None,
                 trusted_domains=None) -> dict:
    """The model's answer, checked (the accuracy rules in the docstring). Returns {"injury", "kind",
    "date" (ISO or None: the ENGINE's), "estimate" ("estimate" | "at least" | "re-eval" | None), "basis", "quote",
    "sources" (counted only), "reason", "confidence", "problems": [str], "no_source": bool, "no_trusted_source":
    bool}; a "reeval" also has "reeval_end" (ISO: the window's later end) and "buffer_days" (reeval_buffer_days, the
    config's: required for one, never defaulted); one refused for its outlet has "outlet" (as_untrusted). IS1: and
    "details", "minutes" and "dropped" (check_details), whatever its timeline.
    trusted_domains: the config's, always required (never defaulted)."""
    if not trusted_domains:
        raise InjuryDraftsConfigError("injury_drafts.trusted_domains is required to check an answer (AF2; never "
                                      "defaulted)")
    srcs, by_n, problems = counted_sources(ans, searched)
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
    out["details"], out["minutes"], out["dropped"] = check_details(ans, by_n, trusted_domains)        # IS1
    if isinstance(ans.get("absence"), dict):             # IC1: a trusted outlet says he will miss time, date or no date
        src, q, why = trusted_claim(ans["absence"], by_n, trusted_domains, "absence")
        if src is not None:
            out["absence"] = {"quote": q, "url": src["url"], "outlet": src["outlet"]}
        else:
            out["dropped"] = [*(out["dropped"] or []), why]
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
    if kind == "back":                                   # AF3: the day he played again (else the source's own day)
        d = _date(ret.get("date")) or _date(cited.get("date"))
        if d is None or d < today - timedelta(days=60):
            out["no_source"] = True
            problems.append(f"it says he is back, with no day in the last 60 days ({ret.get('date')!r})")
            return out
        if d <= today:
            out["date"], out["basis"] = d.isoformat(), f"back since {_md(d)}"
            return out
        out["kind"] = kind = "date"                      # a day to come is a return date, not a return
        ret = {**ret, "date": d.isoformat()}
    if kind == "date":
        d = _date(ret.get("date"))
        if d is None:
            out["no_source"] = True
            problems.append(f"the date {ret.get('date')!r} isn't YYYY-MM-DD")
            return out
        if status_only(quote):                           # "questionable for Wednesday's game"
            out["kind"], out["status_only"] = "unknown", True
            problems.append(f"{d.isoformat()} is a game he is questionable for, not a return date")
            return out
        if listing_only(quote):                          # IC1: "EST. Return date: Jan. 10"
            out["kind"], out["listing_only"] = "unknown", True
            problems.append(f"{d.isoformat()} is an injury list's estimate, not an announcement")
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
    if kind == "reeval" or high is None:                 # IC1 (Nick 1-01): "at least 2 weeks" is a floor, as a check-up is
        if reeval_buffer_days is None:
            raise InjuryDraftsConfigError("injury_drafts.reeval_buffer_days is required to date a re-evaluation "
                                          "or an \"at least\" (AF1, IC1; never defaulted)")
        back = d + timedelta(days=int(reeval_buffer_days))
        out.update(date=back.isoformat(), estimate="re-eval" if kind == "reeval" else "at least", basis=rng, reeval_end=d.isoformat(),
                   buffer_days=int(reeval_buffer_days))
        return out
    out.update(date=d.isoformat(), estimate="estimate", basis=rng)
    return out


def word_at(c: dict, rec: dict, now: datetime) -> Optional[datetime]:
    """IC1: when his entry was last settled, as news is compared with it: the time of the last news check he answered a
    card about (not the tap's: news from between the two is still new), or of the entry's own last change when that was
    made by hand. None: neither is on record."""
    e = c.get("entry")
    if e is None:
        return None
    mine = [d for d in rec.get("drafts") or [] if _fold(d["player"]) == _fold(c["player"]) and d.get("status") == "card"
            and d.get("worker_state") in ("applied", "cancelled")]
    got = [_when(d["drafted_at"]) for d in mine]
    conf = {r.get("key") for r in rec.get("confirmed") or [] if _fold(r.get("player")) == _fold(c["player"])}
    got += [_when(d["drafted_at"]) for d in rec.get("drafts") or [] if d.get("key") in conf]
    up, rd = _when(e.get("updated_at")), str(e.get("return_date") or "")[:10]
    made = rd and any(d["worker_state"] == "applied" and f"back {rd[5:7]}/{rd[8:10]}" in str(d.get("line") or "")
                      and up is not None and _when(d["drafted_at"]) <= up for d in mine)
    if up is not None and not made:
        got.append(up)
    got = [t for t in got if t is not None]
    return max(got) if got else None


def old_news(c: dict, ck: dict, now: datetime) -> dict:
    """IC1 (Nick 1-01: "The idea is to track NEW information"; Myles Turner's 1-01 card moved him on a 12-03 story): on a
    ROUTINE re-check, a date whose own source was published before he last settled the entry (word_at) is no news: "date"
    None, "old_news" its words, the entry stands. Judged by the source the date is CITED from, never by the newest one
    listed. A source dated only by its day, that same day, counts as new: missing it would be worse. Out for the season,
    a check something contradicts, and a day that has come with him still out are never held back."""
    at = c.get("word_at")
    if c.get("kind") != "update" or c.get("trigger") != "recheck-entry" or c.get("rule") == "untrusted" or at is None \
            or not ck.get("date") or ck.get("kind") == "back":
        return ck
    src = next((s for s in ck.get("sources") or [] if s.get("url") == ck.get("cited")), None)
    t = said_time(src, now) if src else None
    at = at.astimezone(now.tzinfo)
    if t is not None:
        t = t.astimezone(now.tzinfo)
        if t >= at or (t == _day_start(t.date(), now) and t.date() == at.date()):
            return ck
    when = f"is from {when_text(t, now)}" if t is not None else "has no date of its own"
    return {**ck, "date": None, "estimate": None,
            "old_news": f"the newest timeline {when}, and you last settled his entry {when_text(at, now)}"}


def mark_text(ck: dict, *, notes: bool = False) -> str:
    """How an engine-made date was made: "estimate: 2-3 weeks from 12-05", "at least: ...", "re-eval 10-14 days from
    12-14, + 7 days"; notes: the entry's own short form ("est. ...", no commas: the phone grammar's separator)."""
    b = int(ck.get("buffer_days") or 0)                  # IC1: an "at least" has them too
    plus = f"{' ' if notes else ', '}+ {b} day{'' if b == 1 else 's'}" if b else ""
    if ck["estimate"] == "re-eval":
        return f"re-eval {ck['basis']}{plus}"
    if ck["estimate"] == "at least":
        return f"{'est. ' if notes else ''}{ck['basis']}{plus}"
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
        rt = ("Questionable, with no return date" if ck.get("status_only") else
              "Expected to miss time, with no return date yet" if ck.get("absence") else
              "No return date in the news (only an injury list's estimate)" if ck.get("listing_only") else
              "No return date in the news")
        if c["kind"] == "update":
            return "no-date", None, None, rt
        return "card", None, "No return date in the news yet: nothing to save.", rt
    if ck["no_source"]:
        return "card", None, "No source, no date: the timeline had no source from the search.", "No source"
    if ck["kind"] == "season":
        if c["kind"] == "update":
            return "card", None, "The news has him out for the season.", "Out for the season"
        notes = f" {ck['injury']}" if ck["injury"] else ""
        return "card", f"Injury: {c['player']}{notes}, out for season", None, "Out for the season"
    if ck.get("old_news"):                               # IC1
        return "no-date", None, None, f"No new date: {ck['old_news']}"
    if ck.get("window_passed"):
        return "no-date", None, None, f"No new date: his re-evaluation ({ck['window_passed']}) has passed"
    d = date.fromisoformat(ck["date"])
    if ck["kind"] == "back":                             # his entry's removal is settle()'s; here nothing dates him
        return ("no-date" if c["kind"] == "update" else "card", None,
                "The news says he's back, so there is no return date to save.", f"Back since {d:%a} {_md(d)} (the news)")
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


def limit_of(ck: dict, today: date) -> Optional[tuple]:
    """IS1: the answer's minutes limit as (the phone grammar's words, the card's words), or None: no limit, or one whose
    last day has passed. How long: the source's words read by the engine (minutes_limits.span_of)."""
    from . import minutes_limits as ml, phone_entries as pe
    m = ck.get("minutes")
    if not m:
        return None
    span = ml.span_of(m.get("for"), _date(m.get("date")) or today, ml.config()["default_games"])
    if span["until"] is not None and span["until"] < today:
        return None
    return pe.limit_text(ml.spec(m["limit"], span)), ml.text(m["limit"])


def limit_line(c: dict, ck: dict, line: Optional[str], status: str, today: date) -> tuple:
    """IS1: (the line with his minutes limit, the card's words for it), or (None, None): at the end of the entry's own
    line, or, when the check changes nothing else about a dated entry, an entry of its own."""
    from .phone_entries import format_title
    got = limit_of(ck, today) if c["kind"] == "new" or limit_news(c, ck) else None
    if got is None:
        return None, None
    if line and not line.endswith("out for season"):
        return f"{line}, minutes {got[0]}", got[1]
    if line is None and c["kind"] == "update" and status in ("unchanged", "no-date") and c["entry"].get("return_date"):
        bare = format_title({"kind": "injury", "form": "minutes", "name": c["entry"]["player_name"], "limit": {}})
        return bare.removesuffix("limited") + got[0], got[1]
    return None, None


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
    (ID1's drafts: a new entry, a return date or a removal; ID2's flag cards: CARD_FORMS). The words are the
    card's (plain_refusal: what is wrong, never where else to go)."""
    from . import injury_entries as ie, phone_entries as pe
    ae = _apply_entry()
    try:
        p = pe.parse_title(line)
        if p.get("kind") != "injury" or p.get("form") not in forms:
            return ("the draft isn't a new entry, a return date or a removal" if tuple(forms) == ID1_FORMS
                    else f"not one of a card's entries ({p.get('form')})")
        ae.injury_change(Path(base), p, created_at=now, now=now, by="ID1 pre-check", issue=None)
    except (pe.TitleRefused, ie.EntryRefused) as e:
        return plain_refusal(str(e))
    return None


# an instruction to go and do it somewhere else: a phone entry's text, a desk command, a GitHub issue
ELSEWHERE = re.compile(r"`|\b(Injury|Rest)( remove)?:|phone entry|GitHub|\bissue\b|overrides\.py|on the desk|--\w", re.I)


def plain_refusal(text: str) -> str:
    """AF3 ("no card may say go do X somewhere else"): the checks' refusal as a card says it: its sentences that tell
    Nick to enter something elsewhere are dropped, and the desk's flag names with them."""
    s = re.sub(r"--(back|out) (?=\d)", "", str(text).split("\n\n")[0]).strip()
    keep = [x for x in re.split(r"(?<=[.!?])\s+(?=[A-Z])", s) if not ELSEWHERE.search(x)]
    return " ".join(keep).strip() or "the engine's checks refused it."


# =============================================================================
# AF3: he's back, and the one tap that settles each card
# =============================================================================

def entry_start(base, e: dict, now: datetime) -> Optional[date]:
    """The day his entry as it stands speaks from: the league day it was last changed, else the first day of its first
    week out (an entry from before updated_at). None when it has neither."""
    at = _league_day(e.get("updated_at"), now)
    if at is not None:
        return at
    weeks = [int(w) for w in e.get("out_weeks") or []] or ([int(e["return_week"])] if e.get("return_week") else [])
    if not weeks:
        return None
    from . import injury_entries as ie
    sched = json.loads((Path(base) / "config" / "SCHEDULE.json").read_text(encoding="utf-8"))
    return ie.week_bounds(sched, min(weeks))[0]


def is_back(c: dict, ck: dict, today: date, *, start: Optional[date], played: Optional[date]) -> Optional[str]:
    """AF3 3.1, the one definition of "he's back" (only for a player with an entry), by its evidence:
      "source"  a trusted outlet says he returned (the answer's kind "back"), on or after his entry's start;
      "date"    the answer's return date is today or earlier and Yahoo has him healthy;
      "played"  the game logs have him playing after his entry's start, and Yahoo hasn't put him out again since.
    None otherwise, and whenever something says he is out NOW: the answer dates his return to a day to come or has him
    out for the season, or the NBA report has him Out, injured, for a game today or later."""
    if c.get("entry") is None:
        return None
    d = _date(ck.get("date"))
    if ck.get("kind") == "season" or (d is not None and d > today):
        return None
    if _report_first(c, ("Out",), injury_only=True, on_or_after=today):
        return None
    if ck.get("kind") == "back" and d is not None and (start is None or d >= start):
        return "source"
    if ck.get("kind") == "date" and d is not None and c["tag"] in ("HEALTHY", "P"):
        return "date"
    if played is not None and (start is None or played > start) \
            and not (c["tag"] in HURT_TAGS and played < date.fromisoformat(c["since"])):
        return "played"
    return None


def back_text(ev: str, ck: dict, played: Optional[date]) -> str:
    """The Remove card's words: "He's back: <quote or the box score>. Remove his entry?"."""
    if ev in ("source", "date") and ck.get("quote"):
        said = '"' + ck["quote"].rstrip(" .") + '"'
    else:
        said = f"he played {played:%a} {_md(played)} (box score)"
    return f"He's back: {said}. Remove his entry?"


def season_choice(base, name: str) -> dict:
    """"Out for the season" on a player who has an entry already, in one tap: the phone grammar has no form that turns a
    dated entry into a season one, so his return goes to the fantasy season's last day."""
    d = season_last(base)
    return {"label": f"Out for the season (back {d:%a} {_md(d)}, its last day)",
            "line": f"Injury: {name} back {d.month:02d}/{d.day:02d}"}


def game_text(base, team, today: date, back: Optional[date] = None) -> Optional[str]:
    """"His team's next game: Thu 12-31.", and, when the card's date is a day it doesn't play, the first game from it.
    None when his team or its schedule isn't known. SOFT: the card goes without it."""
    from .flag_cards import day_text, next_game, team_dates
    try:
        dates = team_dates(base).get(str(team or "").upper()) or []
    except Exception:                                    # noqa: BLE001 -- a note only
        return None
    nxt = next_game(dates, today - timedelta(days=1))
    if nxt is None:
        return None
    out = f"His team's next game: {'today' if nxt == today else day_text(nxt)}."
    first = next_game(dates, back - timedelta(days=1)) if back is not None else None
    if first is not None and first not in (back, nxt):
        out += f" No game {day_text(back)}: he'd play {day_text(first)}."
    elif first is not None and first != back:
        out += f" No game {day_text(back)}."
    return out


def games_out(base, c: dict, today: date, seen: dict) -> Optional[int]:
    """IC1: how many of his team's games in a row he has missed: by the box scores, or since Yahoo's tag as it is now,
    whichever is more. None when his team's schedule isn't known. seen: the night's cache."""
    from . import flag_cards as fc, player_actuals as pa
    if "dates" not in seen:
        seen["dates"], seen["actuals"] = fc.team_dates(base), pa.load(Path(base), required=False)
    dates = seen["dates"].get(str(c.get("nba_team") or "").upper())
    if not dates:
        return None
    days = pa.find_days(seen["actuals"], c["player"]) if seen["actuals"] else None
    n = 0
    while n < NO_DATE_GAMES and sat_last(days, dates, today, n + 1):
        n += 1
    since = date.fromisoformat(c["since"])
    return max(n, sum(1 for d in dates if since <= d < today))


def too_soon(base, c: dict, ck: dict, s: dict, today: date, seen: dict) -> bool:
    """IC1 (Nick 1-01): a new player with no date in the news and nothing to save is no card yet: a night or two out with
    an illness. He is on the summary's note and checked again the next night. Always a card: he has missed NO_DATE_GAMES,
    Yahoo has him D or OFS, a trusted outlet says he will miss time ("absence"), or his games can't be counted."""
    if c["kind"] != "new" or s["status"] != "card" or s["line"] or s.get("refused_line") or c["tag"] in ("D", "OFS") \
            or ck.get("absence"):
        return False
    n = games_out(base, c, today, seen)
    return n is not None and n < NO_DATE_GAMES


def ask_date(base, c: dict, ck: dict, s: dict, today: date, now: datetime, seen: dict) -> Optional[list]:
    """NT1 (Nick 1-01, on Jusuf Nurkic, O for a fourth straight game and Advice's first add: "simply force a guy to have an
    entry in the overrides file once he misses 3 or more games"): the choices of a card that only his answer closes, for a
    player Yahoo has O or D, with no entry, who has missed NO_DATE_GAMES straight and has no date in the news that could be
    saved. None: not such a player. The engine alone calls him healthy after three misses; such players really missed 2.2
    of their next 4 games (claude/LONG_ABSENCES_TEST_2027-01-01.md).
      the first choice   he misses NO_TIMELINE_SKIP more games: a date, which is all or nothing, set so the games he plays
                         NEXT WEEK come out about right (2 of 4; really 1.8), not at the median return
      the longer ones    the first game from NO_TIMELINE_DAYS on: Nick's own read of a long one
      he plays           a "plays from" entry on his team's next game
    Every date says it is an estimate, on the card and in the entry. Q is left out: a Q who sat two played his next game 24
    of 33 times. No Keep and no Cancel: until he answers he is "waiting for you"."""
    if c["kind"] != "new" or c["tag"] not in ("O", "D") or s["status"] != "card" or s["line"] or s["back"] \
            or ck.get("kind") in ("season", "back"):
        return None
    n = games_out(base, c, today, seen)
    if n is None or n < NO_DATE_GAMES:
        return None
    games = sorted(d for d in seen["dates"][str(c["nba_team"]).upper()] if d >= today)
    if not games:
        return None
    days = [(f"{NO_TIMELINE_SKIP} more games", games[NO_TIMELINE_SKIP])] if len(games) > NO_TIMELINE_SKIP else []
    days += [(lab, next((d for d in games if d >= today + timedelta(days=k)), None)) for k, lab in NO_TIMELINE_DAYS]
    notes = f" {ck['injury']}" if ck.get("injury") else ""
    out = []
    for lab, d in days:
        if d is None:
            continue
        line = f"Injury: {c['player']}{notes} (est. no timeline), back {d.month:02d}/{d.day:02d}"
        if len(line) > LINE_CHARS:
            line = f"Injury: {c['player']} (est. no timeline), back {d.month:02d}/{d.day:02d}"
        out.append({"label": f"{lab}: back {d:%a} {_md(d)} (est.)", "line": line})
    g = games[0]
    out.append({"label": f"He plays {'today' if g == today else f'{g:%a} {_md(g)}'}",
                "line": f"Injury: {c['player']} plays from {g.month:02d}/{g.day:02d}"})

    def ok(line):
        try:
            return precheck(base, line, now, CARD_FORMS) is None
        except Exception:                                # noqa: BLE001 -- that choice is left off, the card goes on
            return False
    return [x for x in out if ok(x["line"])] or None


def said_why(ck: dict, s: dict) -> Optional[str]:
    """NT1: what ask_date's card still says of the news: its date that has passed, or its missing source."""
    return s.get("why_not") if s.get("refused_line") or ck.get("no_source") else None


def asks(c: dict, status: str) -> bool:
    """Whether a check that changes nothing (entry_line's "no-date" or "unchanged") still needs his word. A routine
    re-check (recheck-entry) doesn't: the entry stands and is looked at again. One that something contradicts does
    (the tag, the report, its day has come with no date in the news, its date came from an untrusted outlet). His
    entry's day coming with the news agreeing needs nothing."""
    if status == "no-date":
        return c.get("trigger") != "recheck-entry" or c.get("rule") == "untrusted"
    return status == "unchanged" and c.get("trigger") in ("tag-plays", "report-plays", "report-out")


def settle(base, c: dict, ck: dict, today: date, now: datetime, *, stale: bool = False) -> dict:
    """AF3: the checked answer as a card he settles in one tap: {"status", "line", "why_not", "return_text", "back",
    "choices", "refused_line"}.
      back (is_back)                 the removal of his entry: the line "Injury remove: X", the button "Remove entry"
      a saveable line (entry_line)   the entry or the new date: "Save"
      an entry, nothing to save      choices: "Keep entry as is" (no entry written: record_ack) and "Remove entry", and
                                     first "Out for the season" when the news says so
      no entry, nothing to save      why_not: "Dismiss"
      a minutes limit (IS1)          ends the line, or is one of its own (limit_line)
      an entry, a date to change it to (Nick 12-30)   choices: "Change to <day>", "Keep entry as is", "Remove entry"
    "next_text": his team's next game, and the first one from the card's date when that day has none (game_text).
    A routine no-change (asks) keeps entry_line's status and no card, unless the news is STALE (IF1: the freshness gate
    failed even after the re-check): then it is a card too, so stale news is never silent. WRITES NOTHING."""
    from .flag_cards import last_played
    e = c.get("entry")
    out = {"line": None, "why_not": None, "back": None, "choices": None, "next_text": None}
    ck = old_news(c, window_passed(c, ck, today), now)
    if e is not None:
        start = entry_start(base, e, now)
        played = last_played(base, e["player_name"], start or date.min, today)
        out["back"] = is_back(c, ck, today, start=start, played=played)
    if out["back"]:
        status, line, rt = "card", f"Injury remove: {e['player_name']}", back_text(out["back"], ck, played)
    else:
        status, line, out["why_not"], rt = entry_line(c, ck, today)
    if line:
        refusal = precheck(base, line, now)
        if refusal:
            d = None if out["back"] else _date(ck.get("date"))
            out.update(refused_line=line, why_not=f"Not saveable: {refusal}" if d is None or d > today else
                       f"The news had him back {d:%a} {_md(d)} and he's still out, so there is no date to save.")
            line = None
    if not out.get("refused_line"):                      # IS1: the minutes limit the news gives, in the same tap
        full, words = limit_line(c, ck, line, status, today)
        if full and precheck(base, full, now) is None:
            status, line, out["why_not"] = "card", full, None
            rt = rt.replace("He's back:", f"He's back, on a {words}:", 1) if out["back"] else f"{rt} \N{MIDDLE DOT} {words}"
    out.update(status=status, line=line, return_text=rt)
    d = _date(ck.get("date")) if line and line.startswith("Injury: ") else None
    out["next_text"] = game_text(base, c.get("nba_team") or (e or {}).get("nba_team"), today, d)
    if c["kind"] == "update" and d is not None and not out["back"]:
        # Nick 12-30: the date is one of three taps, never the only one
        words = f" \N{MIDDLE DOT} {rt.split(chr(0xB7))[-1].strip()}" if ", minutes " in line else ""
        remove = {"label": "Remove entry", "line": f"Injury remove: {e['player_name']}"}
        out["choices"] = [{"label": f"Change to {d:%a} {_md(d)}{words}"[:80], "line": line},
                          {"label": "Keep entry as is", "keep": True}, remove]
    if c["kind"] == "update" and line is None and (status == "card" or asks(c, status) or stale):
        name = e["player_name"]
        out["status"] = "card"
        cs = [{"label": "Keep entry as is", "keep": True}]
        remove = {"label": "Remove entry", "line": f"Injury remove: {name}"}
        season = [season_choice(base, name)] if ck.get("kind") == "season" else []
        out["choices"] = [x for x in season + cs + [remove] if x.get("keep") or precheck(base, x["line"], now,
                                                                                        CARD_FORMS) is None]
    return out


# =============================================================================
# IF1: the freshness gate -- the newest news, or a card that says it couldn't be found
# =============================================================================

AGO = re.compile(r"^\s*(\d+)\s+(minute|hour|day|week)s?\s+ago\s*$", re.I)


def page_time(text, now: datetime):
    """The API's page_age for a result: a datetime (an ISO time with an offset, "5 hours ago"), a date ("December 8,
    2026", "Dec 8, 2026", "2026-12-08"), or None."""
    s = str(text or "").strip()
    t = _when(s)
    if t is not None:
        return t
    m = AGO.match(s)
    if m:
        return now - timedelta(**{m.group(2).lower() + "s": int(m.group(1))})
    d = _date(s) if re.match(r"^\d{4}-\d{2}-\d{2}", s) else None
    if d is not None:
        return d
    for fmt in ("%B %d, %Y", "%b %d, %Y", "%B %d %Y", "%b %d %Y", "%b. %d, %Y"):
        try:
            return datetime.strptime(s, fmt).date()
        except ValueError:
            continue                                     # the next form; none: None, no date
    return None


def _day_start(d: date, now: datetime) -> datetime:
    return datetime(d.year, d.month, d.day, tzinfo=now.tzinfo)


def source_time(s: dict, now: datetime) -> Optional[datetime]:
    """IF1, the one definition of when a listed source was published (the gate reads it; the model's verdict never
    decides): its "published" time when the model gives one with an offset, else the START of its "date" on the league
    clock (a bare day is read as early as it can be); then capped by the API's own page_age for that page, the older of
    the two (a page is never newer than the search engine says it is; a page_age that is a day caps only an earlier
    day). None when nothing dates it."""
    t = _when(s.get("published"))
    t = t.astimezone(now.tzinfo) if t is not None else None
    d = _date(s.get("date")) if re.match(r"^\d{4}-\d{2}-\d{2}", str(s.get("date") or "")) else None
    if t is None and d is not None:
        t = _day_start(d, now)
    pa = page_time(s.get("page_age"), now)
    if isinstance(pa, datetime):
        pa = pa.astimezone(now.tzinfo)
        t = pa if t is None or pa < t else t
    elif isinstance(pa, date):
        t = _day_start(pa, now) if t is None or pa < t.date() else t
    return t


def said_time(s: dict, now: datetime) -> Optional[datetime]:
    """IC1: when the source says it was published (source_time without the search engine's cap, which is used only when the
    source gives no day). The cap dates a player's running news page by the day the page was made ("59 days ago"): right
    for the gate, where older means looking again, and wrong here, where older means saying nothing."""
    return source_time({**s, "page_age": None}, now) or source_time(s, now)


def newest_source(ck: Optional[dict], now: datetime, trusted_domains) -> tuple:
    """(the newest time among the answer's sources from TRUSTED outlets, that source), or (None, None). Only a trusted
    outlet's page dates the news: a date can only be saved from one (AF2), so it is their newest reporting that counts."""
    best = (None, None)
    for s in (ck or {}).get("sources") or []:
        if not trusted_host(s.get("url"), trusted_domains):
            continue
        t = source_time(s, now)
        if t is not None and (best[0] is None or t > best[0]):
            best = (t, s)
    return best


def when_text(t: datetime, now: datetime) -> str:
    """"Fri 12-18 5:26 PM PT" on the league clock; "Wed 12-16" when only the day is known (midnight: a bare day)."""
    t = t.astimezone(now.tzinfo)
    day = f"{t:%a} {_md(t.date())}"
    return day if (t.hour, t.minute, t.second) == (0, 0, 0) else f"{day} {t.hour % 12 or 12}:{t:%M %p} PT"


def changed_since(c: dict, since: Optional[datetime], now: datetime) -> list:
    """IF1: what the engine has seen change about him after `since` (None: on record at all), oldest first, as
    [(time, words)]: Yahoo's tag (tag_at) and his NBA report line (report_changed_at). His entry's own changes are the
    league's, not news, and don't count."""
    out = []
    def day(t):
        t = t.astimezone(now.tzinfo)
        return f"{t:%a} {_md(t.date())}"
    ta = _when(c.get("tag_at"))
    if ta is not None and (since is None or ta > since):
        tag = "healthy" if c.get("tag") == "HEALTHY" else c.get("tag")
        out.append((ta, f"Yahoo changed his tag to {tag} on {day(ta)}"))
    ra, line = _when(c.get("report_changed_at")), c.get("report_line") or {}
    if ra is not None and (since is None or ra > since):
        out.append((ra, f"the NBA report listed him {line.get('status') or 'again'} on {day(ra)}"))
    return sorted(out, key=lambda x: x[0])


def freshness(c: dict, ck: Optional[dict], searches: int, now: datetime, cfg: dict) -> dict:
    """IF1, the one definition (engine-side, never the model's word) of an answer fresh enough to stand:
      - the call made at least min_searches searches (the API's own count: the usage record's web_searches), and
      - its newest trusted source (newest_source, source_time) is within fresh_hours of the run, OR nothing the engine
        tracks has changed since that source (changed_since: Yahoo's tag, his NBA report line).
    An answer that couldn't be read (ck None) fails; so does one with no dated trusted source while anything is on
    record. {"ok", "searches", "newest" (ISO or None), "outlet", "changed": [words], "why": [what failed]}.
    fresh_hours 0: the gate is off ("off": True, ok)."""
    out = {"ok": True, "searches": int(searches), "newest": None, "outlet": None, "changed": [], "why": []}
    if not cfg["fresh_hours"]:
        return {**out, "off": True}
    if ck is None:
        out["why"].append("the answer couldn't be read")
    if searches < cfg["min_searches"]:
        out["why"].append(f"{searches} search{'' if searches == 1 else 'es'}, fewer than {cfg['min_searches']}")
    t, s = newest_source(ck, now, cfg["trusted_domains"])
    if t is not None:
        out["newest"], out["outlet"] = t.isoformat(timespec="minutes"), url_host(s.get("url")).removeprefix("www.")
    if ck is not None and (t is None or now - t > timedelta(hours=cfg["fresh_hours"])):
        ch = changed_since(c, t, now)
        out["changed"] = [w for _t, w in ch]
        if ch or t is None:
            out["why"].append((f"its newest trusted source is from {when_text(t, now)}" if t is not None
                               else "no dated source from a trusted outlet") + (f", and since then {'; '.join(out['changed'])}"
                                                                                  if ch and t is not None else ""))
    out["ok"] = not out["why"]
    return out


def fresh_text(fr: Optional[dict], now: datetime, *, stale: bool, recheck: str = None) -> Optional[str]:
    """IF1: the card's words. A check that passed: "newest news: Fri 12-18 5:26 PM PT". One still stale after the
    re-check: "The newest news found is from Wed 12-16; Yahoo changed his tag to O on Fri 12-18. Check this one
    yourself." recheck: why the re-check itself didn't happen or couldn't be read. None: the gate is off."""
    if not fr or fr.get("off"):
        return None
    t = _when(fr.get("newest"))
    if not stale:
        return f"newest news: {when_text(t, now)}" if t is not None else None
    head = (f"The newest news found is from {when_text(t, now)}" if t is not None
            else "No dated news from a trusted outlet was found")
    tail = list(fr.get("changed") or [])
    if recheck:
        tail.append(f"it couldn't be re-checked ({recheck})")
    elif fr["searches"] < 1:
        tail.append("the re-check made no search")
    return head + (f"; {'; '.join(tail)}" if tail else "") + ". Check this one yourself."


def replay(base, *, cfg_full: dict = None, since: str = None) -> dict:
    """IF1, READ ONLY: the freshness gate over the record's stored checks, as each night saw them -- the searches (the
    draft's own "searches", else the usage log's injury-draft row of the same run and dollars), Yahoo's tags and the NBA
    report as they stood at the check (records taken and reports read by then). since: ISO, the first drafted_at
    replayed. {"checks", "gate": {"passed", "escalate", "unknown searches"}, "why": {reason: n}, "by_model": {...},
    "rows": [{"player", "drafted_at", "model", "searches", "ok", "why", "newest"}]}. Nothing is written or called."""
    from . import auto_newsletter_api as ana, nba_injury_report as nr, tag_records
    base = Path(base)
    cfg = config(cfg_full)
    rec, usage = read_record(base), ana.UsageLog(base / ana.USAGE_REL).rows()
    index = tag_index(tag_records.read(base))
    reports = nr.read_rows(base)
    by_run = {}
    for r in usage:
        if str(r.get("call", "")).startswith(CALL):
            by_run.setdefault(r.get("run"), []).append(r)
    out = {"checks": 0, "gate": {"passed": 0, "escalate": 0, "unknown searches": 0}, "why": {}, "by_model": {}, "rows": []}
    for d in sorted(rec["drafts"], key=lambda d: d["drafted_at"]):
        if d.get("status") in ("failed", "cap") or (since and d["drafted_at"] < since):
            continue
        now = datetime.fromisoformat(d["drafted_at"])
        hits = [r for r in by_run.get(d.get("run_id"), []) if round(float(r.get("usd") or 0), 6) == round(float(d.get("usd") or 0), 6)]
        searches = d.get("searches", sum(int(r.get("web_searches") or 0) for r in hits) if hits else None)
        model = hits[0].get("model") if hits else d.get("model")
        idx = [x for x in index if datetime.fromisoformat(x[0]) <= now]
        tag = next((_tag(g) for _a, _d, ros, fas in idx for g in [_tag_in(ros, fas, d["player"])] if g is not None),
                   d.get("tag"))
        line, at = report_change(report_lines(reports, upto=now).get(_fold(d["player"]), []))
        c = {"player": d["player"], "tag": tag, "tag_at": episode_start(idx, d["player"], tag), "report_line": line,
             "report_changed_at": at}
        out["checks"] += 1
        m = out["by_model"].setdefault(model or "?", {"checks": 0, "escalate": 0, "unknown searches": 0})
        m["checks"] += 1
        if searches is None:
            out["gate"]["unknown searches"] += 1
            m["unknown searches"] += 1
        fr = freshness(c, d.get("checked") if d.get("status") != "bad-answer" else None,
                       cfg["min_searches"] if searches is None else searches, now, cfg)
        out["gate"]["passed" if fr["ok"] else "escalate"] += 1
        if not fr["ok"]:
            m["escalate"] += 1
        for w in fr["why"]:
            k = ("too few searches" if "fewer than" in w else "no dated trusted source" if w.startswith("no dated") else
                 "unreadable" if "read" in w else "newest trusted source old, and something changed since")
            out["why"][k] = out["why"].get(k, 0) + 1
        out["rows"].append({"player": d["player"], "drafted_at": d["drafted_at"], "model": model, "searches": searches,
                            "ok": fr["ok"], "why": fr["why"], "newest": fr["newest"]})
    return out


def drafts_spend(log, now: datetime) -> float:
    ym = now.strftime("%Y-%m")
    return round(sum(float(r.get("usd") or 0) for r in log.rows()
                     if str(r.get("at", ""))[:7] == ym and str(r.get("call", "")).startswith(CALL)), 6)


def shared_log(path):
    """AF3: the usage log for checks that run side by side: one lock on the file, and each call in flight holds its worst
    case, so two calls can never pass a cap together that one of them alone would have stopped at."""
    from . import auto_newsletter_api as ana

    class SharedLog(ana.UsageLog):
        def __init__(self, p):
            super().__init__(p)
            self.cond, self.held = threading.Condition(threading.RLock()), {}

        def rows(self):
            with self.cond:
                return super().rows()

        def append(self, row):
            with self.cond:
                super().append(row)

        def others(self):
            me = threading.get_ident()
            return sum(v for k, v in self.held.items() if k != me)

        def month_total(self, now):
            with self.cond:
                return round(super().month_total(now) + self.others(), 6)

        def hold(self, worst, now, cap, total_cap):
            """Waits while only the calls in flight stand in the way of a cap (the drafts' share, the newsletter's
            month); then holds worst. Returns the drafts' spend: the caller refuses, when it is over on its own."""
            with self.cond:
                while True:
                    spent, total = drafts_spend(self, now), super().month_total(now)
                    near = spent + self.others() + worst > cap or total + self.others() + worst > total_cap
                    if not near or not self.others():
                        self.held[threading.get_ident()] = worst
                        return spent
                    self.cond.wait(1.0)

        def release(self):
            with self.cond:
                self.held.pop(threading.get_ident(), None)
                self.cond.notify_all()
    return SharedLog(path)


def ask_one(client, api: dict, c: dict, today: date, *, log, now_fn, run_id: str, week: int, cap: float,
            trusted_domains, key: str = None, min_searches: int = None, call: str = CALL) -> tuple:
    """(answer text, searched results, usd, searches: the API's own count over the call's requests). Raises CapRefused
    (either cap) or ApiError. log: shared_log's. call: the usage log's name (IF1: the re-check's starts with CALL too,
    so it counts toward the drafts' monthly share)."""
    from . import auto_newsletter_api as ana
    text = prompt(c, today, trusted_domains, min_searches=min_searches, now=now_fn())
    req = {"system": [{"type": "text", "text": SYSTEM}],
           "tools": [{"type": "web_search_20250305", "name": "web_search", "max_uses": api["web_search_max_uses"]}],
           "messages": [{"role": "user", "content": [{"type": "text", "text": text}]}],
           "max_tokens": api["max_tokens"]["injury"]}
    worst = ana.worst_case_usd(req, api["prices"], api["web_search_max_uses"])
    spent = log.hold(worst, now_fn(), cap, api["cap"])
    try:
        if spent + worst > cap:
            raise ana.CapRefused(f"{CALL}: this month's drafts spend is ${spent:.2f}; this call could cost up to "
                                 f"${worst:.2f}, which would pass the drafts' ${cap:.2f} share "
                                 "(injury_drafts.monthly_cap_usd). Nothing was sent.")
        conv = ana.Conversation(client, api, system=SYSTEM, uploads=[], usage_log=log, now=now_fn, run=run_id,
                                week=week, echo=lambda *_a, **_k: None, key=key)
        out = conv.ask(text, call, "injury")
        return out, searched_results(conv.messages), conv.usd, conv.total.web_searches
    finally:
        log.release()


def read_answer(text: str, searched: dict, today: date, cfg: dict) -> Optional[dict]:
    """check_answer of a call's text, or None when it can't be read."""
    try:
        return check_answer(parse_json(text), searched, today, reeval_buffer_days=cfg["reeval_buffer_days"],
                            trusted_domains=cfg["trusted_domains"])
    except (ValueError, json.JSONDecodeError):
        return None


def check_one(ask, c: dict, cfg: dict, now: datetime, *, clock, start_by: float) -> dict:
    """IF1: one player's news check -- the call, the freshness gate (freshness) and, when the answer fails it, ONE re-check
    on injury_drafts.escalate_model with escalate_max_uses searches and the same facts, through the same gate. ask(c,
    escalate) is ask_one's. {"text", "searched", "checked" (check_answer's, or None: unreadable), "usd" (both calls),
    "searches" (the kept answer's call), "kept" ("first" | "re-check"), "fresh" (the gate on the kept answer), "stale" (still failing after the re-check,
    or the re-check couldn't be made), "escalated": None | {"model", "first" (the first answer's gate), "searches",
    "usd", "error" (why the re-check didn't happen or couldn't be read)}}. The first call's errors are raised (check_all
    names them); the re-check's never are: its failure is said on his card. No re-check begins after start_by."""
    from . import auto_newsletter_api as ana
    text, searched, usd, n = ask(c, False)
    ck = read_answer(text, searched, now.date(), cfg)
    fr = freshness(c, ck, n, now, cfg)
    out = {"text": text, "searched": searched, "checked": ck, "usd": usd, "searches": n, "fresh": fr, "stale": False,
           "escalated": None, "kept": "first"}
    if fr["ok"]:
        return out
    esc = {"model": cfg["escalate_model"], "first": {k: fr[k] for k in ("searches", "newest", "why")},
           "searches": None, "usd": 0.0, "error": None}
    out.update(escalated=esc, stale=True)
    if clock() > start_by:
        esc["error"] = "the step's time ran out"
        return out
    try:
        t2, s2, u2, n2 = ask(c, True)
    except ana.CapRefused:
        esc["error"] = "the monthly cap is reached"
        return out
    except Exception as e:                               # noqa: BLE001 -- the first answer stands, and the card says so
        esc["error"] = "the call failed"
        esc["detail"] = f"{type(e).__name__}: {str(e)[:200]}"
        return out
    esc.update(searches=n2, usd=u2)
    out["usd"] = round(usd + u2, 6)
    ck2 = read_answer(t2, s2, now.date(), cfg)
    if ck2 is None and ck is not None:                   # the re-check couldn't be read: the first answer stands
        esc["error"] = "its answer couldn't be read"
        return out
    fr2 = freshness(c, ck2, n2, now, cfg)
    out.update(text=t2, searched=s2, checked=ck2, searches=n2, fresh=fr2, stale=not fr2["ok"], kept="re-check")
    return out


def model_name(mid: str) -> str:
    """"claude-fable-5-2" -> "Fable" (the summary line's word)."""
    p = str(mid).split("-")
    return p[1].capitalize() if len(p) > 1 and p[0] == "claude" else str(mid)


def dated_by(d: dict) -> Optional[str]:
    """IC1: where a card's date comes from, and when that was published: "espn.com, Tue 12-29 12:18 PM PT". None with no
    date. The news a card stands on, never the newest page listed."""
    ck = d.get("checked") or {}
    src = next((s for s in ck.get("sources") or [] if s.get("url") == ck.get("cited")), None)
    if src is None or not ck.get("date") and ck.get("kind") != "season":
        return None
    at = datetime.fromisoformat(d["drafted_at"])
    t = said_time(src, at)
    return url_host(src["url"]).removeprefix("www.") + (f", {when_text(t, at)}" if t is not None else "")


def with_fresh(rt: Optional[str], d: dict) -> Optional[str]:
    """IF1: a card's return words with its freshness words after them ("Back Mon 12-22 - newest news: Fri 12-18 5:26 PM
    PT"), at most the Worker's 400 characters. IJ2: then how long injuries like his have lasted (history_text: always
    with its count), unless the card says he's back."""
    by = None if d.get("stale") or d.get("back") or not d.get("fresh_text") else dated_by(d)          # IC1
    fresh = f"from {by}" if by else d.get("fresh_text")
    s = " \N{MIDDLE DOT} ".join(x for x in (rt, fresh, None if d.get("back") else d.get("history_text")) if x)
    return _clean(s, 400) if s else None


def check_all(jobs: list, ask, *, workers: int, clock, start_by: float, give_up_at: float) -> tuple:
    """AF3 3.2: the night's checks, `workers` side by side, begun in order. ({i: ("ok", ask's value) | ("cap", why) |
    ("failed", why) | ("late", why)}, why it stopped early: "cap" | "time" | None). No check begins after start_by or
    once a cap refused one; one still unanswered at give_up_at is left ("late"; a thread that hangs never holds the
    night's cards back). An unexpected error is that player's failure, not the step's."""
    from . import auto_newsletter_api as ana
    lock, order, got, begun = threading.Lock(), iter(range(len(jobs))), {}, []
    state = {"stop": None, "closed": False}

    def work():
        while True:
            with lock:
                if state["stop"] or state["closed"]:
                    return
                i = next(order, None)
                if i is None:
                    return
                if clock() > start_by:
                    state["stop"] = "time"
                    return
                begun.append(i)
            try:
                r = ("ok", ask(jobs[i]))
            except ana.CapRefused as e:
                r = ("cap", str(e))
            except Exception as e:                       # noqa: BLE001 -- ApiError, or anything else: his failure
                r = ("failed", str(e) if isinstance(e, ana.ApiError) else f"{type(e).__name__}: {e}")
            with lock:
                if state["closed"]:
                    return
                got[i] = r
                if r[0] == "cap":
                    state["stop"] = "cap"
    ts = [threading.Thread(target=work, daemon=True) for _ in range(max(1, min(workers, len(jobs))))]
    for t in ts:
        t.start()
    for t in ts:
        while t.is_alive() and clock() <= give_up_at:
            t.join(0.02)
    with lock:
        state["closed"] = True
        for i in begun:
            got.setdefault(i, ("late", "no answer in time"))
        return dict(got), state["stop"]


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
    if d.get("choices"):
        return keep_payload(d)
    if d.get("back"):                                    # the quote is in "He's back: ..." already
        ck = {**ck, "quote": None}
    return {"key": d["key"], "player": d["player"], "scope": d["scope"], "owner": d.get("owner"),
            "draft_kind": d["kind"], "trigger": d["why"], "line": d.get("line"), "saveable": bool(d.get("line")),
            "why_not": d.get("why_not"), "injury": ck.get("injury"), "return_text": with_fresh(d.get("return_text"), d),
            "quote": ck.get("quote") or (ck.get("absence") or {}).get("quote"), "reason": " ".join(x for x in (ck.get("reason"), d.get("next_text")) if x) or None, "sources": ck.get("sources") or [],
            "confidence": ck.get("confidence"), "drafted_at": d["drafted_at"], "valid_until": d["valid_until"]}


def keep_payload(d: dict) -> dict:
    """AF3: the card of an entry the check changes nothing about, with its choices ("Keep entry as is" first, unless the
    news has him out for the season): a flag card to the Worker (one Save per choice, Keep's receipt), flag_kind
    "entry-check", its flag_key the draft's own key."""
    ck, e = d.get("checked") or {}, d.get("entry") or {}
    asked = d.get("kind") == "new"                           # NT1: no entry; he is asked for a date
    dated = bool(d.get("line"))
    rd = _date(e.get("return_date"))
    why = d["why"][:1].upper() + d["why"][1:]
    quote = ck.get("quote")
    by = dated_by(d) if dated and d.get("fresh_text") and not d.get("stale") and not d.get("back") else None
    if by and quote:                                     # IC1: the news leads the card: who said it, when, the words
        lead = f'{by}: "{quote.rstrip(" .")}".'
        why, quote = _clean(lead if d.get("trigger") == "recheck-entry" else f"{lead} {why}", 299), None  # the Worker's 300
    return {"key": d["key"], "card": "flag", "flag_kind": "entry-check", "flag_key": d["key"], "subject": "injury",
            "player": d["player"], "scope": d["scope"], "owner": d.get("owner"),
            "title": "Out, no timeline: pick a date" if asked else "Change his return date?" if dated else "Check his entry",
            "why": why + ("" if why.endswith(".") else "."),
            "note": " ".join(x for x in (f"He has missed {NO_DATE_GAMES} or more straight. Without an entry the engine has him "
                                         "healthy." if asked else
                                         f"His entry: {f'back {rd:%a} {_md(rd)}' if rd else 'out for the season'}.",
                                         d.get("next_text")) if x),
            "news": {"status": "no-date", "return_text": with_fresh(d.get("return_text"), d), "quote": quote,
                     "reason": " ".join(x for x in (ck.get("reason"), d.get("why_not")) if x) or None,
                     "sources": ck.get("sources") or [], "confidence": ck.get("confidence"), "date": None},
            "choices": d["choices"], "drafted_at": d["drafted_at"], "valid_until": d["valid_until"]}


def push(url: str, token: str, manager: str, cards: list, built_at: str, renew=(), closed=()) -> dict:
    """POST /injury_drafts: the cards (ID1's drafts and ID2's flag cards), the open flag cards to renew (their
    keys and new valid_until) and the cards whose flag closed ({key, why})."""
    from .flag_cards import card_payload as flag_payload
    from .gm_issue import JobError, _call
    body = {"manager": manager, "drafts": [d if d.get("card") == "summary" else flag_payload(d)
                                           if d.get("card") == "flag" else card_payload(d) for d in cards],
            "built_at": built_at}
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


def _closed_why(d: dict, c: Optional[dict], today: date, due_days: int, now: datetime) -> Optional[str]:
    """Why an unsettled draft's question no longer stands, or None. c: his pool row tonight."""
    if d["kind"] == "new":
        if c is not None and c["entry"] is not None:
            return NO_LONGER + "he has an entry now."
        if c is None or c["plays"] or (trigger_of(c, today, due_days) is None and c["tag"] not in (*OUT_TAGS, "INJ")) \
                or not context(c, "new", [d], now):
            return NO_LONGER + "he isn't out now, or it's another injury."
        return None
    if c is None or c["entry"] is None:
        return NO_LONGER + "his entry was removed."
    return None if context(c, "update", [d], now) else NO_LONGER + "his entry was changed."


def refresh(base, fx: dict, rec: dict, cfg: dict, now: datetime, *, skip=()) -> tuple:
    """AF3: a drafted card Nick hasn't settled never lapses or goes stale in silence. Each player's newest draft card
    that isn't saved, being saved or cancelled, with no model call:
      its question closed (he has an entry now, his entry changed, he isn't out)     the card closes, with the reason;
      tonight's facts settle it otherwise (he's back; its date has passed), or it    it is sent again, rebuilt from
      was never sent, its Save failed, or it would lapse before the next night       its stored answer (settle).
    Returns ([rows to send], [{"key", "why"}] to close). skip: folded names a new card or a flag's card covers tonight.
    The row is updated in place (a new key, "sent_at"); drafted_at stays the check's own day, which the schedule reads."""
    from .flag_cards import is_open
    today = now.date()
    pool = {_fold(n): c for n, c in fx["pool"].items()}
    fresh_at = {}                                        # IF1: his newest check whose news passed the freshness gate
    for d in rec["drafts"]:
        if d.get("checked") and (d.get("fresh") or {}).get("ok") and not d.get("stale"):
            f = _fold(d["player"])
            fresh_at[f] = max(fresh_at.get(f, ""), d["drafted_at"])
    last = {}
    for d in rec["drafts"]:
        if d.get("status") == "card" and not d.get("folded") and not d.get("superseded") and d.get("checked"):
            f = _fold(d["player"])
            if f not in last or _sent(d) >= _sent(last[f]):
                last[f] = d
    send, closed, seen = [], [], {}
    for f, d in last.items():
        st, reason = d.get("worker_state"), str(d.get("worker_reason") or "")
        if f in skip or st in ("applied", "cancelled", "confirmed") \
                or (st == "expired" and (reason.startswith(NO_LONGER) or "newer" in reason)):
            continue
        live = is_open(d, now)
        c = pool.get(f)
        if c is None and d["scope"] != "rostered" and fx["raw_free_agents"] is None:
            continue                                     # the free agents weren't fetched: nothing is known tonight
        why = _closed_why(d, c, today, cfg["due_days"], now)
        if why is None and d.get("stale") and fresh_at.get(f, "") > d["drafted_at"]:
            why = NO_LONGER + "a later check found fresh news."             # IF1
        if why is None:
            c = {**c, "kind": d["kind"], "trigger": d["trigger"], "why": d["why"], "rule": d.get("rule"),
                 "word_at": word_at(c, rec, now) if cfg["fresh_hours"] else None}
            ck = by_trust(d, cfg["trusted_domains"])["checked"]
            s = settle(base, c, ck, today, now, stale=bool(d.get("stale")))
            if s["status"] != "card":
                why = NO_LONGER + ("his entry stands." if d["kind"] == "update" else "his entry already says it.")
            elif (pick := ask_date(base, c, ck, s, today, now, seen)):                        # NT1
                s.update(choices=pick, why_not=said_why(ck, s))
            elif not d.get("stale") and too_soon(base, c, ck, s, today, seen):                   # IC1
                why = NO_LONGER + "there is nothing to save yet. He's checked again every night."
        if why is not None:
            if live:
                closed.append({"key": d["key"], "why": why})
            d["superseded"] = True
            continue
        same = (s["line"], s["return_text"], s["choices"]) == (d.get("line"), d.get("return_text"), d.get("choices"))
        if live and same and d.get("pushed") and datetime.fromisoformat(d["valid_until"]) > now + EXPIRING:
            continue
        for k in ("refused_line", "code", "worker_reason", "choice"):
            d.pop(k, None)
        d.update(s, key=draft_key(d["player"], d["signature"], now), pushed=False, worker_state=None,
                 sent_at=now.isoformat(timespec="seconds"),
                 valid_until=(now + timedelta(days=cfg["valid_days"])).isoformat(timespec="seconds"),
                 entry=entry_shape(c["entry"]) if c["entry"] is not None else None)
        send.append(d)
    return send, closed


def names_text(names: list) -> str:
    """"A, B, C": up to LINE_NAMES, then "and N more"."""
    n = len(names)
    return ", ".join(names[:LINE_NAMES]) + (f" and {n - LINE_NAMES} more" if n > LINE_NAMES else "")


def time_text(now: datetime) -> str:
    """"Thu 12-17, 12:14 AM Pacific" (the league clock)."""
    return f"{now:%a} {_md(now.date())}, {now.hour % 12 or 12}:{now:%M %p} Pacific"


UNTAGGED = "Yahoo's tags don't list him"
LEFT = {"the spending cap: tried again the next night": "the monthly cap is reached",
        "the step's time ran out: next in line": "the step's time ran out",
        "no news calls tonight (no key)": "the news key is missing"}                  # hold()'s words, for the line


def _settled(c: Optional[dict], today: date) -> bool:
    """An entry that needs no following though nothing checks it: out for the season in Yahoo too, or its return day is
    here and he isn't out."""
    if c is None or c["entry"] is None:
        return False
    rd = _date(c["entry"].get("return_date"))
    return c["tag"] == "OFS" if rd is None else (rd <= today and c["tag"] in ("HEALTHY", "P"))


def summary(now: datetime, *, entries: int, followed: int, unchecked: list, missed: list, confirmed: int = 0,
            unfollowed=(), other=(), rest: int = 0, rest_late=(), rechecked: int = 0, stale: int = 0,
            recheck_model: str = None, score: str = None, waits=()) -> dict:
    """AF3 3.3: the line over his cards, in the engine's words (the Worker and the page only count the open cards into
    it). unchecked: [(player, why)] due tonight and not checked; missed: [(player, why)] coverage's; other: [str], what
    else went wrong. rest (IS1): how many rest entries there are; rest_late: [(player, why)] the temporary ones due
    tonight and not checked. IF1: rechecked, how many checks were asked again on recheck_model (the freshness gate); stale,
    how many still failed it (each has a card that says so): "- 2 re-checked on Fable - 1 stale" (middle dots), 0s left out.
    {"card": "summary", "key", "head", "tail", "red" (the parts in red, named), "clear" (the words when
    every count is clear), "note", "stale" (the words once no later night has written a line), "built_at",
    "valid_until"}."""
    red = []

    def part(rows, what):
        by = {}
        for n, w in rows:
            by.setdefault(w, []).append(n)
        red.extend(f"{len(ns)} {what} ({w}): {names_text(ns)}." for w, ns in by.items())
    part(missed, "missed")
    part(unchecked, "not checked as scheduled")
    part(rest_late, "rest entry not checked as scheduled" if len(rest_late) == 1 else "rest entries not checked as scheduled")
    red.extend(other)
    at = time_text(now)
    ok = followed - len(unchecked) - sum(1 for _n, w in missed if w != UNTAGGED)
    note = " ".join(x for x in (f"Not re-checked (not in Yahoo's player list, or not O there): {names_text(list(unfollowed))}."
                                if unfollowed else None,
                                f"No return date in the news yet, checked again tonight: {names_text(list(waits))}." if waits
                                else None, score) if x)              # IJ2: score, the month's (injury_score.line)
    out = {"card": "summary", "key": hashlib.sha256(f"summary {now.isoformat()}".encode()).hexdigest()[:12],
           "head": f"Injury file: {entries} {'entry' if entries == 1 else 'entries'} \N{MIDDLE DOT} {ok} checked on "
                   "schedule" + (f" \N{MIDDLE DOT} {rest - len(rest_late)} rest {'entry' if rest - len(rest_late) == 1 else 'entries'} "
                                 "checked" if rest else "")
                   + (f" \N{MIDDLE DOT} {rechecked} re-checked on {model_name(recheck_model)}" if rechecked else "")
                   + (f" \N{MIDDLE DOT} {stale} stale" if stale else "")
                   + (f" \N{MIDDLE DOT} {confirmed} confirmed by you" if confirmed else ""),
           "tail": f"{len(missed)} missed", "red": red, "clear": f"Injury file up to date as of {at}",
           "note": _clean(note, 400) or None,
           "stale": f"The injury file hasn't been checked since {at}.",
           "built_at": now.isoformat(timespec="seconds"),
           "valid_until": (now + timedelta(days=7)).isoformat(timespec="seconds")}
    return out


def summary_text(s: dict, waiting: int) -> str:
    """The line as the page shows it with `waiting` open cards (public/drafts.js fileLineView: the same joins)."""
    if not s["red"] and not waiting:
        return s["clear"]
    return " ".join([f"{s['head']} \N{MIDDLE DOT} {waiting} waiting for you \N{MIDDLE DOT} {s['tail']}", *s["red"]])


def run(base, now: datetime, *, run_id: str, week: int = None, client=None, env=None, dry_run: bool = False,
        cfg_full: dict = None, records: list = None, report: dict = None, echo=None, clock=time.monotonic) -> dict:
    """The nightly step. Returns {"detail", "candidates", "blocked", "drafted", "cards", "usd", "notes",
    "drafts": [{player, status, saveable}], "flags": {open, new, renewed, closed}, "coverage", "line" (the summary's
    words), "seconds"}. Never writes in a dry run (no Worker, no API: candidates, coverage and the flag cards' plan
    only). Raises only on a config error or a broken record; the Worker, the API and the flags are soft (named in
    "notes")."""
    import copy
    from . import auto_newsletter_api as ana, flag_cards as fc, open_flags as of
    base = Path(base)
    cfg = config(cfg_full)
    out = {"candidates": 0, "blocked": 0, "drafted": 0, "cards": 0, "usd": 0.0, "notes": [], "drafts": [], "same": 0,
           "flags": {"open": 0, "new": 0, "renewed": 0, "closed": 0}, "escalated": 0, "stale": 0}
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
    if fx["q"]["error"]:                                 # IJ2
        out["notes"].append(f"THE Q PLAYERS WEREN'T CHECKED ({fx['q']['error']})")
    elif fx["q"]["unknown"]:
        out["notes"].append(f"Q with no box scores to go by: {names_text(fx['q']['unknown'])}")
    cands, blocked = candidates(fx, rec, cfg, now)
    # AF3: nobody out is unaccounted for: whoever coverage misses is checked tonight, before the re-checks
    out["coverage"] = coverage(fx, rec, cfg, now)
    extra = missed_candidates(fx, out["coverage"]["missed"], cands)
    if extra:
        cands = sorted(cands + extra, key=_order)
        blocked = [(n, w) for n, w in blocked if n not in {c["player"] for c in extra}]
    out["candidates"] = len(cands)
    out["candidate_list"] = [{"player": c["player"], "scope": c["scope"], "kind": c["kind"], "trigger": c["trigger"],
                              "rule": c["rule"]} for c in cands]

    def hold(more=()):
        """The held-back list, everyone with his reason (AF1 rule 6): the rules', then tonight's leftovers."""
        rows = list(blocked) + [(c["player"], w) for c, w in more]
        out["blocked"], out["blocked_list"] = len(rows), [{"player": n, "why": w} for n, w in rows]
        return ("; held back: " + ", ".join(f"{n} ({w})" for n, w in rows)) if rows else ""
    over = f"over tonight's limit of {cfg['per_night']}: next in line"       # the safety ceiling (AF3)
    # IS1: the temporary rest entries due a look at the news, and what the box scores and the limits ask
    rests, questions = {"due": [], "later": {}, "quiet": {}}, []
    if block is not None:
        try:
            rests = rest_due(base, fx, rec, cfg, now)
        except Exception as e:                           # noqa: BLE001 -- the rest entries never stop the drafts
            out["notes"].append(f"the rest entries couldn't be read ({type(e).__name__}: {e})")
    out["rest"] = {"entries": len(fx["rest"]), "due": [j["player"] for j in rests["due"]],
                   "later": {n: d.isoformat() for n, d in rests["later"].items()}, "quiet": rests["quiet"], "checked": 0}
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
        try:                                             # IS1
            questions[:] = fc.questions(base, now, blob, r, fx, cfg)
        except Exception as e:                           # noqa: BLE001 -- named; the flags' own cards go on
            out["notes"].append(f"the rest entries' and limits' cards couldn't be made ({type(e).__name__}: {e})")
        return fc.plan(base, now, r, block, blob, fx=fx, cfg=cfg, precheck=card_precheck, review_days=review_days,
                       questions=questions,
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
                         + held_text
                         + (f"; rest entries due: {', '.join(out['rest']['due'])}" if rests["due"] else "")
                         + (f"; not covered: {names_text([m['player'] for m in out['coverage']['missed']])}"
                            if out["coverage"]["missed"] else ""))
        return out
    from .data_loader import COMMISSIONER
    if not COMMISSIONER:
        raise InjuryDraftsConfigError("the league config names no commissioner: the drafts have no reader")
    unsent = [d for d in rec["drafts"] if d.get("status") == "card" and not d.get("pushed") and not d.get("folded")
              and not d.get("superseded")]
    to_push = []
    key, done, answered, carded, stopped = None, set(), set(), set(), None
    counted, waits = {}, []                              # IC1: games_out's cache; who has no date yet and no card
    past = {}                                            # IJ2: injury_history.load's, read once a night

    def history(c, ck):
        """IJ2: the card's history line, or None. SOFT: a failure is named in the run's notes, once."""
        try:
            from . import injury_history as ih
            if "absences" not in past:
                past["absences"] = []
                past["absences"] = ih.load(base)["absences"]
            return ih.card_text(past["absences"], c["player"], ck.get("details"), c.get("report_line"), cfg_full)
        except Exception as e:                           # noqa: BLE001 -- the card goes without it
            if not past.get("failed"):
                past["failed"] = True
                out["notes"].append(f"INJURY HISTORY FAILED ({type(e).__name__}: {e})")
            return None
    unread, failed, flag_trouble = {}, {}, block is None and cfg["flag_cards"] == "on"
    try:
        key = ana.read_key(env)                          # read here so every message is redacted with it
    except ana.ApiError as e:
        out["notes"].append(f"no news calls: {e}")
        stopped = "no news calls tonight (no key)"
    rest_jobs, rest_late = rests["due"], {j["player"]: "no news calls tonight (no key)" for j in rests["due"]}
    if key is not None and (cands or rest_jobs):
        api = api_config(cfg, cfg_full)
        log = shared_log(base / ana.USAGE_REL)
        if client is None:
            client = ana.Client(key)
        week = fx["week"] if week is None else week
        tonight = cands[:cfg["per_night"]]               # the cap counts model calls only (ID2)
        n_inj = len(tonight)
        tonight = tonight + rest_jobs[:cfg["per_night"] - n_inj]                # IS1: after the injuries
        rest_late = {j["player"]: over for j in rest_jobs[cfg["per_night"] - n_inj:]}

        api_esc = api_config(cfg, cfg_full, escalate=True) if cfg["fresh_hours"] else None      # IF1
        start_by = t0 + cfg["step_budget_s"]

        def ask(c, escalate=False):
            return ask_one(client, api_esc if escalate else api, c, fx["today"], log=log, now_fn=lambda: now,
                           run_id=run_id, week=week, cap=cfg["monthly_cap_usd"], trusted_domains=cfg["trusted_domains"],
                           key=key, min_searches=cfg["min_searches"], call=CALL + (" (re-check)" if escalate else ""))

        def job(c):                                      # IF1: an injury check goes through the freshness gate
            return ask(c) if c.get("kind") == "rest" else check_one(ask, c, cfg, now, clock=clock, start_by=start_by)
        got, stop = check_all(tonight, job, workers=cfg["parallel_checks"], clock=clock, start_by=start_by,
                              give_up_at=start_by + CALL_GRACE_S)
        again = [i for i in sorted(got) if got[i][0] == "failed"] if stop is None else []
        if again:                                        # AF3: a failed call is tried once more, one at a time
            got2, stop = check_all([tonight[i] for i in again], job, workers=1, clock=clock, start_by=start_by,
                                   give_up_at=start_by + CALL_GRACE_S)
            got.update({again[j]: r for j, r in got2.items()})
        if stop == "time":
            out["notes"].append(f"stopped at the step's budget ({cfg['step_budget_s']} s): the rest wait for "
                                "tomorrow")
            stopped = "the step's time ran out: next in line"
        at = now
        for i, j in enumerate(tonight[n_inj:], start=n_inj):                    # IS1: the rest checks
            how, val = got.get(i, (None, stopped or "not reached tonight"))
            if how != "ok":
                rest_late[j["player"]] = ("the call failed" if how == "failed" else "no answer in time" if how == "late"
                                          else "the spending cap: tried again the next night" if how == "cap" else val)
                if how in ("failed", "cap"):
                    out["notes"].append(f"{j['player']}'s rest check: {ana.redact(val, key)}")
                continue
            text, searched, usd, _n = val
            out["usd"] = round(out["usd"] + usd, 6)
            try:
                ck = check_rest(parse_json(text), searched, cfg["trusted_domains"])
            except (ValueError, json.JSONDecodeError):
                rest_late[j["player"]] = "its answer couldn't be read"
                continue
            rec["rest_checks"].append({"player": j["player"], "since": j["since"], "at": at.isoformat(timespec="seconds"),
                                       "run_id": run_id, "usd": usd, **ck})
            out["rest"]["checked"] += 1
            out["drafts"].append({"player": j["player"], "status": f"rest: {ck['status']}", "saveable": False})
        for i, c in enumerate(tonight[:n_inj]):          # in the candidates' order, whichever came back first
            if i not in got:
                continue
            how, val = got[i]
            d = {"key": draft_key(c["player"], c["signature"], at), "player": c["player"], "scope": c["scope"],
                 "owner": c.get("owner"), "kind": c["kind"], "trigger": c["trigger"], "why": c["why"],
                 "signature": c["signature"], "tag": c["tag"], "drafted_at": at.isoformat(timespec="seconds"),
                 "valid_until": (at + timedelta(days=cfg["valid_days"])).isoformat(timespec="seconds"),
                 "run_id": run_id, "line": None, "why_not": None, "pushed": False, "usd": 0.0, "rule": c["rule"]}
            rec["drafts"].append(d)
            if how == "cap":
                d.update(status="cap", error=val)
                out["notes"].append(f"stopped: {val}")
                stopped = "the spending cap: tried again the next night"
                continue
            # from here the call was made (or failed): he isn't left over tonight
            done.add(c["player"])
            if how != "ok":
                d.update(status="failed", error=ana.redact(val, key))
                out["notes"].append(f"{c['player']}: the call failed ({d['error']})")
                failed[c["player"]] = "the call failed" if how == "failed" else "no answer in time"
                continue
            usd, esc, stale = val["usd"], val["escalated"], val["stale"]                    # IF1: check_one's
            d.update(usd=usd, searches=val["searches"], fresh=val["fresh"], stale=stale,
                     model=cfg["escalate_model"] if val["kept"] == "re-check" else cfg["model"])
            if esc is not None:
                d["escalated"] = esc
                out["escalated"] += esc["searches"] is not None
            out["usd"] = round(out["usd"] + usd, 6)
            out["drafted"] += 1
            ck = None if val["checked"] is None else window_passed(c, val["checked"], fx["today"])
            if ck is None:
                d.update(status="bad-answer", error="the answer couldn't be read", stale=False)
                out["drafts"].append({"player": c["player"], "status": "bad-answer", "saveable": False})
                unread[c["player"]] = "its answer couldn't be read"
                continue
            d["checked"] = ck
            d["history_text"] = history(c, ck)           # IJ2
            d["fresh_text"] = fresh_text(val["fresh"], now, stale=stale, recheck=(esc or {}).get("error"))
            out["stale"] += stale
            if ck["no_trusted_source"]:                  # said in the run's line even when no card goes
                out["notes"].append(f"{c['player']}: no trusted source gives a date (only {ck['outlet']})")
            answered.add(_fold(c["player"]))
            folded = _fold(c["player"]) in flagged       # ID2: his news goes on his flag's card
            c = {**c, "word_at": word_at(c, rec, now) if cfg["fresh_hours"] else None}   # IC1
            s = settle(base, c, ck, fx["today"], now, stale=stale)
            early, pick = False, None
            if not folded:
                try:
                    pick = ask_date(base, c, ck, s, fx["today"], now, counted)                # NT1
                    if pick:
                        s.update(choices=pick, why_not=said_why(ck, s))
                    early = not stale and not pick and too_soon(base, c, ck, s, fx["today"], counted)
                except Exception as e:                   # noqa: BLE001 -- named; he gets his card
                    out["notes"].append(f"{c['player']}'s missed games couldn't be counted ({type(e).__name__}: {e})")
            if pick:                                     # NT1: only his answer ends it
                quiet = False
            elif stale:                                  # IF1: stale news is never silent
                quiet = False
            elif folded:                                 # AF1: the card he has already says this
                prev = fc.news_for(rec, c["player"], (c["entry"] or {}).get("return_date"), but=d)
                quiet = prev is not None and seen_key(prev) == (("back",) if s["back"] else news_key(ck))
            else:
                quiet = early or not is_news(c, ck, s["back"])
            if early:
                waits.append(c["player"])
            if quiet:                                    # AF1 rule 4: recorded, no card; the next interval starts
                d.update(status="same", return_text=s["return_text"])
                out["same"] += 1
                out["drafts"].append({"player": c["player"], "status": "same", "saveable": False})
                continue
            d.update(s, entry=entry_shape(c["entry"]) if c["entry"] is not None else None)
            if folded:
                d.update(folded=True, choices=None)      # his flag's card has the choices
            out["drafts"].append({"player": c["player"], "status": "folded" if folded else s["status"],
                                  "saveable": bool(s["line"] or (s["choices"] and not folded))})
            if s["status"] == "card" and not folded:
                to_push.append(d)
                carded.add(_fold(c["player"]))
    # AF1: an older card that never reached his GM gives way to tonight's answer about the same player
    for d in unsent:
        if _fold(d["player"]) in answered:
            d["superseded"] = True
    # AF3: the cards he hasn't settled: sent again, rebuilt or closed (no model call)
    resend, shut_drafts = refresh(base, fx, rec, cfg, now, skip=carded | flagged)
    to_push += resend
    if resend:
        out["notes"].append(f"{len(resend)} unsettled card(s) sent again")
    left = [(c, over if i >= cfg["per_night"] else stopped or "not reached tonight")
            for i, c in enumerate(cands) if c["player"] not in done]
    held_text = hold(left)
    fl = {"new": [], "renew": [], "closed": [], "notes": [], "open": 0, "no_card": []}
    if block is not None:
        fl = flag_plan(rec)
        out["notes"] += fl["notes"]
    out["flags"] = {"open": fl["open"], "new": len(fl["new"]), "renewed": len(fl["renew"]), "closed": len(fl["closed"])}
    sending, closing = to_push + fl["new"], fl["closed"] + shut_drafts
    unsent_n = 0
    if sending or fl["renew"] or closing:
        until = {c["key"]: c["valid_until"] for c in rec.get("flag_cards") or []}
        groups = [sending[k:k + PUSH_MAX] for k in range(0, len(sending), PUSH_MAX)] or [[]]
        try:
            older = 0
            for k, group in enumerate(groups):
                ans = push(url, token, COMMISSIONER, group, now.isoformat(timespec="seconds"),
                           renew=[{"key": x, "valid_until": until[x]} for x in fl["renew"]] if k == 0 else (),
                           closed=closing if k == 0 else ())
                for d in group:
                    d["pushed"] = True
                out["cards"] += len(group)
                older += (ans.get("superseded") or 0) if isinstance(ans, dict) else 0
                if k == 0:
                    shut = {c["key"]: c["why"] for c in closing}
                    for c in [*(rec.get("flag_cards") or []), *rec["drafts"]]:     # the Worker closed them: so does
                        if c["key"] in shut:                                       # the record, at once
                            c.update(worker_state="expired", worker_reason=shut[c["key"]])
                            c.pop("closing", None)
            if older:
                out["notes"].append(f"{older} older card(s) superseded")
        except WorkerUnavailable as e:
            out["notes"].append(f"the cards weren't sent ({e}): the next run sends them")
            unsent_n = sum(1 for d in sending if not d["pushed"])
    # AF3: the line over his cards
    cov = coverage(fx, rec, cfg, now)
    out["coverage"] = {**cov, "before": len(out["coverage"]["missed"])}
    reason = {**{c["player"]: "the night's safety limit" if w == over else LEFT.get(w, w) for c, w in left}, **failed,
              **unread}
    gone = {m["player"] for m in cov["missed"]}
    pool_of = {_fold(n): c for n, c in fx["pool"].items()}
    followed = {_fold(c["player"]) for c in cands} | {
        _fold(n) for n, _w in blocked if not pool_of[_fold(n)]["plays"]}
    idle = [n for n in fx["all_entries"] if _fold(n) not in followed and not _settled(pool_of.get(_fold(n)), fx["today"])]
    waiting = sum(1 for c in open_cards(rec, now).values() if c.get("worker_state") != "confirmed")
    words = {(r["player"], json.dumps(r["entry"], sort_keys=True)) for r in rec["confirmed"]}
    conf = sum(1 for c in fx["pool"].values() if c["entry"] is not None and (
        c["player"], json.dumps(entry_shape(c["entry"]), sort_keys=True)) in words)
    other = ([f"{unsent_n} card{'' if unsent_n == 1 else 's'} couldn't be sent."] if unsent_n else []) \
        + ([f"{len(fl['no_card'])} open flag{'' if len(fl['no_card']) == 1 else 's'} with no card: "
            f"{names_text(fl['no_card'])}."] if fl["no_card"] else []) \
        + (["The hub's flags couldn't be read."] if flag_trouble else []) \
        + (["The free agents weren't read."] if fx["raw_free_agents"] is None else []) \
        + ([] if fx["report_ok"] else ["The NBA injury report wasn't read."])
    try:                                                 # IJ2: the injury file's return dates, scored once a month
        from . import injury_score
        scored = injury_score.monthly(base, now)
    except Exception as e:                               # noqa: BLE001 -- named here and in the record
        scored = {"month": f"{now:%Y-%m}", "wrote": False, "line": None, "error": f"{type(e).__name__}: {e}"}
        out["notes"].append(f"THE MONTHLY SCORE FAILED ({scored['error']})")
    line = summary(now, entries=len(fx["all_entries"]), followed=len(followed),
                   unchecked=[(n, w) for n, w in reason.items() if n not in gone],
                   missed=[(m["player"], reason.get(m["player"]) or (
                       UNTAGGED if m["player"] in fx["untagged"] else "no entry, card or check")) for m in cov["missed"]],
                   confirmed=conf, unfollowed=idle, other=other, rest=len(fx["rest"]) if block is not None else 0,
                   rest_late=[(n, "the night's safety limit" if w == over else LEFT.get(w, w)) for n, w in rest_late.items()],
                   rechecked=out["escalated"], stale=out["stale"], recheck_model=cfg["escalate_model"],
                   score=scored["line"], waits=waits)
    out["line"] = summary_text(line, waiting)
    out["score"] = scored
    try:                                                 # on its own, last: a line never costs the cards their push
        push(url, token, COMMISSIONER, [line], now.isoformat(timespec="seconds"))
    except WorkerUnavailable as e:
        out["notes"].append(f"the summary line wasn't sent ({e})")
    out["seconds"] = round(clock() - t0, 1)
    rec["last_run"] = {"run_id": run_id, "at": now.isoformat(timespec="seconds"), "candidates": len(cands),
                       "drafted": out["drafted"], "same": out["same"], "usd": out["usd"], "held_back": out["blocked_list"],
                       "seconds": out["seconds"], "coverage": out["coverage"], "line": out["line"], "rest": out["rest"],
                       "escalated": out["escalated"], "stale": out["stale"], "score": scored}
    write_record(base, rec, now, cfg["keep_days"])
    try:                                                 # IS1: tonight's news and last night's games, onto the ledger
        from . import injury_ledger
        out["ledger"] = injury_ledger.sync(base, now)
    except Exception as e:                               # noqa: BLE001 -- named; the next night makes it up
        out["notes"].append(f"the injury ledger wasn't updated ({type(e).__name__}: {e})")
    saved = sum(1 for x in out["drafts"] if x["saveable"])
    f = out["flags"]
    out["detail"] = (f"{out['line']} -- {len(cands)} candidate(s), {out['blocked']} held back; {out['drafted']} drafted "
                     f"(${out['usd']:.2f}, {out['seconds']:.0f} s), {out['cards']} card(s) sent, {saved} saveable"
                     + (f", {out['escalated']} re-checked on {model_name(cfg['escalate_model'])}, {out['stale']} stale"
                        if out["escalated"] or out["stale"] else "")
                     + (": " + ", ".join(f"{x['player']} ({x['status']})" for x in out["drafts"]) if out["drafts"] else "")
                     + (f"; flag cards: {f['open']} open, {f['new']} new, {f['renewed']} renewed, {f['closed']} closed"
                        if cfg["flag_cards"] == "on" else "")
                     + held_text
                     + (f"; rest entries: {out['rest']['checked']} of {len(rest_jobs)} due checked" if rest_jobs else "")
                     + (f"; ledger: {', '.join(f'{n} {k}' for k, n in out['ledger'].items())}" if out.get("ledger") else "")
                     + ("; " + "; ".join(out["notes"]) if out["notes"] else ""))
    return out
