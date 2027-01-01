"""ID1: drafted injury entries -- the engine spots, Claude reads the news, Nick saves
(claude/HANDOFF_ID1_DRAFTED_INJURY_ENTRIES_2026-12-09.md; Nick's answers, DESIGN_DECISIONS_2026-12-08 "Item 29").

  - WHO (modules/injury_drafts.candidates, no model): a new O / OFS tag, the NBA report's injury Out, an entry
    the report or the tag contradicts, an entry due; not drafted: an open card, a cancelled one until his tag
    changes, anything else until his signature changes, a rest Out, an unconfirmed O, a plays entry; the free
    agents' threshold; the cap and the order;
  - THE DRAFT (the API faked): a date becomes the entry line; a range becomes its later end, marked; "unknown"
    drafts no date; no source, no date; a source not in the search results is dropped; the pre-check's refusal
    shows its words; an update with the same date changes nothing; the drafts' share of the cap refuses before
    anything is sent; the key is never logged;
  - THE WORKER (faked): no Worker, no drafts; the cards pushed; one not sent is sent the next night without a new
    call; the states read back;
  - SAVE: gm_moves.apply_injury through apply_entry.injury_change (the phone path), the commissioner only, the
    receipt's time and code, idempotent, a refusal in the checks' words; apply_entry apply --gm's cause; finish()
    opens no issue for it;
  - the one path (source pins), the config, and (slow) tonight's real candidates, read-only.
No network: the API, the Worker and GitHub are faked everywhere.
"""
from __future__ import annotations

import copy
import hashlib
import json
import sys
from datetime import datetime, timedelta
from pathlib import Path
from types import SimpleNamespace
from zoneinfo import ZoneInfo

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))

import apply_entry as ae                                 # noqa: E402
from modules import auto_newsletter_api as ana           # noqa: E402
from modules import gm_issue, gm_moves                   # noqa: E402
from modules import injury_drafts as idr                 # noqa: E402
from modules import override_history as oh               # noqa: E402
from modules.data_loader import _LEAGUE_CONFIG           # noqa: E402
from test_phone_entries import _project, _entries        # noqa: E402  (Step 3a's scratch league)

LA = ZoneInfo("America/Los_Angeles")
NOW = datetime(2026, 11, 11, 14, 14, tzinfo=LA)          # Wed, week 4; the scratch league's games: 11-12, 14, 16, 18, 20 ...
KEY = "sk-ant-api03-SECRETSECRETSECRET-abcdefghijklmnop"
ENV = {"GM_WORKER_URL": "https://gm.test", "GM_UPLOAD_TOKEN": "up-test", "ANTHROPIC_NEWSLETTER_KEY": KEY}
ESPN = "https://www.espn.com/nba/story/_/id/1/x"
ATH = "https://www.nytimes.com/athletic/2/y"
DRAFTS = {"mode": "on", "model": "claude-sonnet-5-5", "per_night": 6, "parallel_checks": 1, "due_days": 2, "valid_days": 3, "effort": "medium", "max_tokens": 8000,
          "web_search_max_uses": 3, "monthly_cap_usd": 25, "step_budget_s": 420, "keep_days": 60,
          "flag_cards": "off", "recheck_no_date_days": 1, "recheck_dated_days": 3, "recheck_entry_days": 4,
          "reeval_buffer_days": 7, "recheck_rest_days": 4, "rest_played_row": 2,   # IS1's two; ID2's flag cards: tests/test_id2_flag_cards.py
          "trusted_domains": ["nba.com", "espn.com", "nytimes.com", "sports.yahoo.com"],   # tests/test_af2_trusted_sources.py
          # IF1's freshness gate is OFF here (fresh_hours 0): these suites pin the behaviour from before it, with fakes whose
          # sources are days old; tests/test_if1_freshness.py runs it on, with the real config's values
          "min_searches": 2, "fresh_hours": 0, "escalate_model": "claude-fable-5-2", "escalate_max_uses": 4}


@pytest.fixture(autouse=True)
def _a_no_date_card_on_the_first_night(monkeypatch):
    """IC1 (1-01) holds a new player's "no date" card until he has missed 3 games (tests/test_ic1_new_news.py); these
    tests are about what came before it."""
    monkeypatch.setattr(idr, "NO_DATE_GAMES", 0)



def cfg_full(**over):
    c = copy.deepcopy(_LEAGUE_CONFIG)
    c["injury_drafts"] = {**DRAFTS, **over}
    return c


def league(tmp_path, entries=None, rosters=None):
    base = _project(tmp_path / "lg", entries)
    (base / "config" / "ROSTERS.json").write_text(json.dumps({"rosters": rosters or {
        "Nick": ["Coby White", "Alpha Player"], "Hayden": ["Jayson Tatum"]}}))
    return base


def rec_row(rostered, fas, *, at="2026-11-11T08:30:00-08:00", run="r2", unconfirmed=None, notes=None):
    t = {"rostered": rostered, "free_agents": fas, "free_agents_assumed_healthy": False}
    if unconfirmed:
        t["unconfirmed_o"] = unconfirmed
    if notes:
        t["notes"] = notes
    return {"run_id": run, "mode": "nightly", "taken_at": at, "league_day": at[:10], "week": 4, "tags": t}


def records(rostered=None, fas=None, **k):
    r = {"Coby White": "O", "Alpha Player": "HEALTHY", "Jayson Tatum": "HEALTHY"}
    f = {"Derrick White": "HEALTHY", "Nikola Jokic": "HEALTHY"}
    r.update(rostered or {})
    f.update(fas or {})
    earlier = rec_row(dict(r), dict(f), at="2026-11-10T08:30:00-08:00", run="r1")
    return [earlier, rec_row(r, f, **k)]


def report(*entries):
    return {"entries": [{"game_date": g, "player": p, "status": s, "reason": why} for p, s, g, why in entries]}


INJ = "Injury/Illness - Left Hamstring; Strain"


def fx(base, recs=None, rep=None, cfg=None):
    return idr.facts(base, NOW, records=recs or records(), report=rep or report(), cfg_full=cfg or cfg_full())


def cands(base, recs=None, rep=None, rec=None, cfg=None):
    f = fx(base, recs, rep, cfg)
    return idr.candidates(f, rec or {"schema": 1, "drafts": []}, idr.config(cfg or cfg_full()), NOW)


def names(cs):
    return [(c["player"], c["kind"], c["trigger"]) for c in cs]


# =============================================================================
# who
# =============================================================================

def test_a_new_o_or_ofs_tag_with_no_entry_is_a_candidate(tmp_path):
    base = league(tmp_path, entries=[])
    cs, _ = cands(base, records({"Alpha Player": "O"}, {"Nikola Jokic": "OFS"}))
    assert ("Alpha Player", "new", "tag-o") in names(cs)
    assert ("Nikola Jokic", "new", "tag-ofs") in names(cs)
    assert ("Coby White", "new", "tag-o") in names(cs)            # his only entry was removed: O, no entry
    assert all(c["entry"] is None for c in cs)


def test_the_reports_injury_out_is_a_candidate_but_a_rest_or_g_league_out_is_not(tmp_path):
    base = league(tmp_path)
    rep = report(("Jayson Tatum", "Out", "2026-11-12", INJ), ("Alpha Player", "Out", "2026-11-12", "Rest"),
                 ("Derrick White", "Out", "2026-11-12", "G League - Two-Way"),
                 ("Nikola Jokic", "Out", "2026-11-10", INJ))               # yesterday's game: not tonight's news
    got = names(cands(base, rep=rep)[0])
    assert ("Jayson Tatum", "new", "report-out") in got
    assert not any(n in ("Alpha Player", "Derrick White", "Nikola Jokic") for n, _k, _t in got)


def test_an_unconfirmed_o_waits_and_a_plays_entry_is_never_drafted(tmp_path):
    base = league(tmp_path)
    blob = json.loads((base / "config" / "INJURY_OVERRIDES.json").read_text())
    blob["plays"] = [{"player_name": "Jayson Tatum", "nba_team": "AAA", "plays_from": "2026-11-11", "tag_at_entry": "O",
                      "set_at": "x", "set_by": "x"}]
    (base / "config" / "INJURY_OVERRIDES.json").write_text(json.dumps(blob))
    un = {"Alpha Player": {"since": "2026-11-11", "scratch": "2026-11-10", "priced_as": "Q", "yahoo": "O"}}
    got = names(cands(base, records({"Alpha Player": "O", "Jayson Tatum": "O"}, unconfirmed=un))[0])
    assert not any(n in ("Alpha Player", "Jayson Tatum") for n, _k, _t in got)
    # the report's injury Out confirms the news is real: drafted
    got = names(cands(base, records({"Alpha Player": "O"}, unconfirmed=un),
                      report(("Alpha Player", "Out", "2026-11-12", INJ)))[0])
    assert ("Alpha Player", "new", "report-out") in got


def test_an_entry_the_report_or_the_tag_contradicts_or_that_is_due_is_an_update(tmp_path):
    base = league(tmp_path)                                        # Coby White: entry, back 11-18
    got = names(cands(base, rep=report(("Coby White", "Available", "2026-11-12", "")))[0])
    assert ("Coby White", "update", "report-plays") in got
    got = names(cands(base, rep=report(("Coby White", "Out", "2026-11-20", INJ)))[0])
    assert ("Coby White", "update", "report-out") in got
    got = names(cands(base, records({"Coby White": "HEALTHY"}))[0])
    assert ("Coby White", "update", "tag-plays") in got
    got = names(cands(base)[0])                                    # O, back 11-18: 7 days away, not due:
    assert ("Coby White", "update", "recheck-entry") in got        # AF1: the entry's own schedule (never checked)
    got = names(cands(base, cfg=cfg_full(due_days=7))[0])
    assert ("Coby White", "update", "due") in got


def test_the_free_agents_are_the_nudges_own_threshold(tmp_path):
    base = league(tmp_path)
    c = cfg_full()
    c["live_refresh"] = copy.deepcopy(c["live_refresh"])
    c["live_refresh"]["o_nudge"]["free_agent_min_projected_fppg"] = 31.0     # the scratch league's are all 30.0
    got = names(cands(base, records(fas={"Nikola Jokic": "O"}), cfg=c)[0])
    assert not any(n == "Nikola Jokic" for n, _k, _t in got)
    got = names(cands(base, records(fas={"Nikola Jokic": "O"}))[0])
    assert ("Nikola Jokic", "new", "tag-o") in got


def _last(player, **k):
    d = {"key": "a" * 12, "player": player, "status": "card", "pushed": True, "tag": "O",
         "checked": {"kind": "date", "date": "2026-11-20", "sources": []},
         "drafted_at": (NOW - timedelta(days=1)).isoformat(), "valid_until": (NOW + timedelta(days=2)).isoformat(),
         "signature": {"kind": "new", "trigger": "tag-o", "tag": "O", "report": None, "entry_return": None}}
    d.update(k)
    return {"schema": 1, "drafts": [d]}


def test_an_open_card_a_cancel_and_an_unchanged_signature_hold_him_back(tmp_path):
    base = league(tmp_path, entries=[])
    recs = records({"Alpha Player": "O"})
    is_c = lambda rec: any(n == "Alpha Player" for n, _k, _t in names(cands(base, recs, rec=rec)[0]))  # noqa: E731
    assert is_c(None)
    assert not is_c(_last("Alpha Player", worker_state="checked"))           # open
    assert not is_c(_last("Alpha Player", worker_state="confirmed"))         # being saved
    assert not is_c(_last("Alpha Player", worker_state="cancelled"))         # yesterday's date: not due yet (AF1: 3 days)
    assert not is_c(_last("Alpha Player", worker_state="expired"))           # nothing changed
    assert is_c(_last("Alpha Player", worker_state="expired",
                      signature={"kind": "new", "trigger": "report-out", "tag": "O", "report": "Out",
                                 "entry_return": None}))                     # something changed
    assert is_c(_last("Alpha Player", status="failed", worker_state=None, pushed=False))   # nothing came back
    cs, held = cands(base, recs, rec=_last("Alpha Player", worker_state="checked"))
    assert ("Alpha Player", "his card is open; re-check due 11-13") in held


def test_rostered_before_free_agents_newest_tag_first_and_the_cap(tmp_path, worker):
    base = league(tmp_path, entries=[])
    old = rec_row({"Coby White": "O", "Alpha Player": "HEALTHY", "Jayson Tatum": "HEALTHY"},
                  {"Derrick White": "O", "Nikola Jokic": "HEALTHY"}, at="2026-11-09T08:30:00-08:00", run="r0")
    recs = [old] + records({"Alpha Player": "O"}, {"Derrick White": "O", "Nikola Jokic": "O"})
    cs, _ = cands(base, recs)
    order = [c["player"] for c in cs]
    assert order[:2] == ["Alpha Player", "Coby White"]       # rostered first; Alpha's O since 11-11, Coby's since 11-09
    assert order[2:] == ["Nikola Jokic", "Derrick White"]    # then the free agents, newest streak first
    fake = Fake(lambda c: (good_date("2026-11-20"), [(ESPN, "x")]))
    out = run(base, fake, recs=recs, cfg=cfg_full(per_night=3))
    assert [x["player"] for x in out["drafts"]] == order[:3] and len(fake.requests) == 3


# =============================================================================
# the draft (the API faked)
# =============================================================================

class Fake:
    """The API with search: each call returns a search result block (the urls) and the JSON answer."""

    def __init__(self, answer, usage=None):
        self.answer, self.requests = answer, []
        self.usage = usage or {"input_tokens": 21000, "output_tokens": 1500, "server_tool_use": {"web_search_requests": 2}}

    def send(self, req):
        self.requests.append(json.loads(json.dumps(req)))
        text = req["messages"][0]["content"][-1]["text"]
        player = text.split("Player: ", 1)[1].split("\n")[0].split(" (")[0]
        ans, results = self.answer({"player": player, "req": req})
        blocks = [{"type": "server_tool_use", "id": "srvtoolu_1", "name": "web_search", "input": {"query": player}},
                  {"type": "web_search_tool_result", "tool_use_id": "srvtoolu_1", "content": [
                      {"type": "web_search_result", "url": u, "title": t, "page_age": "December 8, 2026",
                       "encrypted_content": "e"} for u, t in results]},
                  {"type": "text", "text": ans if isinstance(ans, str) else json.dumps(ans)}]
        return ana.Reply(blocks, "end_turn", ana.Usage.from_api(self.usage))


def good_date(d, injury="left hamstring strain", src=1, url=ESPN):
    return {"injury": injury, "return": {"kind": "date", "date": d, "source": src,
                                         "quote": "expected to return Nov. 20 against Dallas"},
            "reason": "The team said he'll be back next week.", "confidence": "high",
            "sources": [{"n": 1, "title": "Update", "outlet": "ESPN", "date": "2026-11-10", "url": url}]}


class Worker:
    def __init__(self, states=(), fail_push=False, fail_get=False):
        self.states, self.pushed, self.fail_push, self.fail_get = list(states), [], fail_push, fail_get
        self.lines = []                                  # AF3: the summary lines (their own POST), kept apart

    def __call__(self, method, url, token, path, body=None, timeout=30.0):
        assert url == ENV["GM_WORKER_URL"] and token == ENV["GM_UPLOAD_TOKEN"] and path == "/injury_drafts"
        if method == "GET":
            if self.fail_get:
                raise gm_issue.JobError("could not reach the Worker (URLError)")
            return {"drafts": self.states}
        if self.fail_push:
            raise gm_issue.JobError("the Worker answered 503")
        if [d.get("card") for d in body["drafts"]] == ["summary"]:
            self.lines += body["drafts"]
            return {"stored": 1}
        assert not any(d.get("card") == "summary" for d in body["drafts"])
        self.pushed.append(body)
        return {"stored": len(body["drafts"])}


@pytest.fixture
def worker(monkeypatch):
    w = Worker()
    monkeypatch.setattr(gm_issue, "_call", w)
    return w


def run(base, client, *, recs=None, rep=None, cfg=None, env=ENV, now=NOW):
    return idr.run(base, now, run_id="t1", client=client, env=env, cfg_full=cfg or cfg_full(),
                   records=recs or records(), report=rep or report())


def drafted(base):
    return idr.read_record(base)["drafts"]


def test_a_dated_draft_becomes_the_entry_line_and_passes_the_precheck(tmp_path, worker):
    base = league(tmp_path, entries=[])
    before = (base / "config" / "INJURY_OVERRIDES.json").read_bytes()
    out = run(base, Fake(lambda c: (good_date("2026-11-20"), [(ESPN, "Update")])), recs=records({"Alpha Player": "O"}))
    d = next(x for x in drafted(base) if x["player"] == "Alpha Player")
    assert d["status"] == "card" and d["line"] == "Injury: Alpha Player left hamstring strain, back 11/20"
    assert d["why_not"] is None and d["return_text"] == "Back Fri 11-20"
    assert d["checked"]["sources"] == [{"title": "Update", "outlet": "ESPN", "date": "2026-11-10", "url": ESPN,
                                        "published": None, "page_age": "December 8, 2026"}]   # IF1: the gate's inputs
    assert (base / "config" / "INJURY_OVERRIDES.json").read_bytes() == before        # the pre-check wrote nothing
    card = next(c for c in worker.pushed[0]["drafts"] if c["player"] == "Alpha Player")
    assert card["saveable"] and card["line"] == d["line"] and worker.pushed[0]["manager"] == "Nick"
    assert out["cards"] >= 1


def test_a_range_becomes_its_later_end_marked_estimate_and_at_least_uses_its_floor(tmp_path, worker):
    base = league(tmp_path, entries=[])
    rng = {"injury": "sprained ankle", "return": {"kind": "range", "low": 1, "high": 2, "unit": "weeks", "from": "2026-11-10",
                                                  "source": 1, "quote": "expected to miss one to two weeks"},
           "reason": "Reported 11-10.", "confidence": "medium",
           "sources": [{"n": 1, "title": "t", "outlet": "The Athletic", "date": "2026-11-10", "url": ATH}]}
    run(base, Fake(lambda c: (rng, [(ATH, "t")])), recs=records({"Alpha Player": "O"}))
    d = next(x for x in drafted(base) if x["player"] == "Alpha Player")
    assert d["checked"]["date"] == "2026-11-24" and d["checked"]["estimate"] == "estimate"     # 11-10 + 2 weeks
    assert d["line"] == "Injury: Alpha Player sprained ankle (est. 1-2 weeks from 11-10), back 11/24"
    assert d["return_text"] == "Back Tue 11-24 (estimate: 1-2 weeks from 11-10)"
    least = copy.deepcopy(rng)
    least["return"].update(low=10, high=None, unit="days")
    ck = idr.check_answer(least, {idr.norm_url(ATH): {"url": ATH, "title": "t"}}, NOW.date(),
                          reeval_buffer_days=7, trusted_domains=DRAFTS["trusted_domains"])
    assert ck["date"] == "2026-11-27" and ck["estimate"] == "at least" and ck["basis"] == "at least 10 days from 11-10"
    assert "Do NOT turn a duration into a date yourself" in idr.RULES                     # the model never computes it


def test_unknown_drafts_no_date(tmp_path, worker):
    base = league(tmp_path)                       # Coby White has an entry; Alpha Player none
    unk = {"injury": "knee soreness", "return": {"kind": "unknown", "source": None, "quote": ""},
           "reason": "Day-to-day; no timetable.", "confidence": "medium", "sources": []}
    run(base, Fake(lambda c: (unk, [])), recs=records({"Alpha Player": "O", "Coby White": "HEALTHY"}))
    new = next(x for x in drafted(base) if x["player"] == "Alpha Player")
    upd = next(x for x in drafted(base) if x["player"] == "Coby White")
    assert new["status"] == "card" and new["line"] is None
    # NT1: O for 3+ games with no entry and no date: he is asked for one (tests/test_nt1_no_timeline.py)
    assert new["why_not"] is None and [x["label"].split(":")[0] for x in new["choices"]][:1] == ["2 more games"]
    # AF3: Yahoo has him healthy, his entry keeps him out and the news has no date: he is asked (entry-check)
    assert upd["status"] == "card" and upd["line"] is None and [x["label"] for x in upd["choices"]] == [
        "Keep entry as is", "Remove entry"]
    assert [c["player"] for c in worker.pushed[0]["drafts"]] == ["Alpha Player", "Coby White"]


def test_no_source_no_date_and_a_source_the_search_never_returned_is_dropped(tmp_path, worker):
    base = league(tmp_path, entries=[])
    ans = good_date("2026-11-20", url="https://made-up.example.com/x")      # not among the search results
    run(base, Fake(lambda c: (ans, [(ESPN, "Update")])), recs=records({"Alpha Player": "O"}))
    d = next(x for x in drafted(base) if x["player"] == "Alpha Player")
    assert d["line"] is None and d["checked"]["no_source"] is True and d["checked"]["sources"] == []
    assert d["why_not"].startswith("No source, no date")
    assert any("wasn't in the search results" in p for p in d["checked"]["problems"])
    noquote = good_date("2026-11-20")
    noquote["return"]["quote"] = ""
    ck = idr.check_answer(noquote, {idr.norm_url(ESPN): {"url": ESPN, "title": ""}}, NOW.date(),
                          trusted_domains=DRAFTS["trusted_domains"])
    assert ck["no_source"] and ck["date"] is None


def test_the_prechecks_refusal_shows_its_words_and_cant_be_saved(tmp_path, worker):
    base = league(tmp_path, entries=[])
    run(base, Fake(lambda c: (good_date("2026-11-05"), [(ESPN, "Update")])), recs=records({"Alpha Player": "O"}))
    d = next(x for x in drafted(base) if x["player"] == "Alpha Player")
    assert d["line"] is None and d["refused_line"] == "Injury: Alpha Player left hamstring strain, back 11/05"
    assert d["why_not"] == "The news had him back Thu 11-05 and he's still out, so there is no date to save."    # AF3
    assert "is in the past" in idr.precheck(base, d["refused_line"], NOW)
    assert "Accepted forms" not in d["why_not"]
    card = worker.pushed[0]["drafts"][0]                                                 # NT1: asked, the passed date said
    assert card["card"] == "flag" and d["why_not"] in card["news"]["reason"]
    assert not any("11/05" in x["line"] for x in card["choices"])


def test_an_update_with_the_same_date_changes_nothing_and_a_new_date_is_set_return(tmp_path, worker):
    base = league(tmp_path)                                               # Coby White back 11-18
    recs = records({"Coby White": "HEALTHY"})
    run(base, Fake(lambda c: (good_date("2026-11-18"), [(ESPN, "u")])), recs=recs)
    # AF3: the news agrees with his entry but Yahoo doesn't: "Keep entry as is", never "nothing to save"
    (c,) = worker.pushed[0]["drafts"]
    assert drafted(base)[-1]["status"] == "card" and c["flag_kind"] == "entry-check" and c["choices"][0]["keep"]
    base2 = league(tmp_path / "b")
    run(base2, Fake(lambda c: (good_date("2026-11-14"), [(ESPN, "u")])), recs=recs)
    d = drafted(base2)[-1]
    assert d["line"] == "Injury: Coby White back 11/14" and d["kind"] == "update"
    assert idr.precheck(base2, d["line"], NOW) is None


def test_the_drafts_share_of_the_cap_refuses_before_anything_is_sent(tmp_path, worker):
    base = league(tmp_path, entries=[])
    log = ana.UsageLog(base / ana.USAGE_REL)
    log.append({"at": NOW.isoformat(), "call": "injury draft", "usd": 24.90})
    log.append({"at": NOW.isoformat(), "call": "draft part 1", "usd": 40.0})      # the newsletter's: not this share
    fake = Fake(lambda c: (good_date("2026-11-20"), [(ESPN, "u")]))
    out = run(base, fake, recs=records({"Alpha Player": "O"}))
    assert fake.requests == [] and out["drafted"] == 0
    assert any("injury_drafts.monthly_cap_usd" in n for n in out["notes"])
    assert drafted(base)[-1]["status"] == "cap"
    # and the newsletter's whole cap still applies (auto_newsletter_api's own check)
    base2 = league(tmp_path / "b", entries=[])
    from modules.data_loader import league_rule as _lr          # the real cap (Nick 12-19: $180), just under it
    _cap = float(_lr("newsletter", "drafting")["monthly_cap_usd"])
    ana.UsageLog(base2 / ana.USAGE_REL).append({"at": NOW.isoformat(), "call": "draft part 1", "usd": _cap - 0.1})
    fake2 = Fake(lambda c: (good_date("2026-11-20"), [(ESPN, "u")]))
    out2 = run(base2, fake2, recs=records({"Alpha Player": "O"}))
    assert fake2.requests == [] and any("newsletter.drafting.monthly_cap_usd" in n for n in out2["notes"])


def test_every_call_is_in_the_usage_log_and_the_key_is_never_logged(tmp_path, worker, capsys):
    base = league(tmp_path, entries=[])

    class Broken:
        requests = []

        def send(self, req):
            raise ana.ApiError(f"the API refused the request: authentication_error (HTTP 401) {KEY}")
    out = run(base, Broken(), recs=records({"Alpha Player": "O"}))
    assert any("the call failed" in n for n in out["notes"])
    run(base, Fake(lambda c: (good_date("2026-11-20"), [(ESPN, "u")])), recs=records({"Alpha Player": "O"}))
    rows = ana.UsageLog(base / ana.USAGE_REL).rows()
    assert rows and all(r["call"] == "injury draft" for r in rows) and rows[-1]["usd"] == pytest.approx(0.077)   # Sonnet 5.5 (12-17); 0.248 on Fable 5.2
    seen = (capsys.readouterr().out + json.dumps(out) + (base / idr.RECORD_REL).read_text()
            + (base / ana.USAGE_REL).read_text() + json.dumps(worker.pushed))
    assert KEY not in seen and KEY[-12:] not in seen


# =============================================================================
# the Worker (faked)
# =============================================================================

def test_no_worker_no_drafts(tmp_path, monkeypatch):
    base = league(tmp_path, entries=[])
    fake = Fake(lambda c: (good_date("2026-11-20"), [(ESPN, "u")]))
    out = run(base, fake, recs=records({"Alpha Player": "O"}), env={"ANTHROPIC_NEWSLETTER_KEY": KEY})
    assert "isn't configured" in out["detail"] and fake.requests == []
    monkeypatch.setattr(gm_issue, "_call", Worker(fail_get=True))
    out = run(base, fake, recs=records({"Alpha Player": "O"}))
    assert "couldn't be read" in out["detail"] and fake.requests == []
    assert not (base / idr.RECORD_REL).exists()


def test_a_card_not_sent_is_sent_the_next_night_without_a_new_call(tmp_path, monkeypatch):
    base = league(tmp_path, entries=[])
    monkeypatch.setattr(gm_issue, "_call", Worker(fail_push=True))
    fake = Fake(lambda c: (good_date("2026-11-20"), [(ESPN, "u")]))
    out = run(base, fake, recs=records({"Alpha Player": "O", "Coby White": "HEALTHY"}))
    assert any("weren't sent" in n for n in out["notes"]) and not drafted(base)[-1]["pushed"]
    w = Worker()
    monkeypatch.setattr(gm_issue, "_call", w)
    n = len(fake.requests)
    run(base, fake, recs=records({"Alpha Player": "O", "Coby White": "HEALTHY"}), now=NOW + timedelta(days=1))
    assert len(fake.requests) == n                                   # no new call for him
    assert [c["player"] for c in w.pushed[0]["drafts"]] == ["Alpha Player"] and drafted(base)[-1]["pushed"]


def test_the_cards_states_are_read_back_by_key(tmp_path, monkeypatch, worker):
    base = league(tmp_path, entries=[])
    run(base, Fake(lambda c: (good_date("2026-11-20"), [(ESPN, "u")])), recs=records({"Alpha Player": "O", "Coby White": "HEALTHY"}))
    key = drafted(base)[-1]["key"]
    w = Worker(states=[{"key": key, "state": "cancelled", "code": None, "reason": None}])
    monkeypatch.setattr(gm_issue, "_call", w)
    fake = Fake(lambda c: (good_date("2026-11-20"), [(ESPN, "u")]))
    out = run(base, fake, recs=records({"Alpha Player": "O", "Coby White": "HEALTHY"}), now=NOW + timedelta(days=1))
    assert drafted(base)[-1]["worker_state"] == "cancelled" and fake.requests == []
    assert {"player": "Alpha Player", "why": "re-check due 11-14"} in out["blocked_list"]      # AF1: never "cancelled"


# =============================================================================
# Save: the receipt through the phone path
# =============================================================================

def receipt(text, manager="Nick", code="K7Q2", at="2026-11-11T22:30:00Z"):
    return {"id": "A" * 22, "code": code, "manager": manager, "kind": "injury", "text": text, "confirmed_at": at}


def test_a_saved_draft_goes_through_the_phone_paths_checks_with_the_receipts_time(tmp_path):
    base = league(tmp_path, entries=[])
    res = gm_moves.apply_receipt(base, receipt("Injury: Alpha Player left hamstring strain, back 11/20"), NOW)
    assert res["verdict"] == "applied" and res["injury"] and res["player"] == "Alpha Player"
    assert res["cause"] == "injury update: Alpha Player out, back 11-20"
    e = _entries(base)[0]
    assert (e["player_name"], e["notes"], e["return_date"]) == ("Alpha Player", "left hamstring strain", "2026-11-20")
    row = oh.read(base)[-1]
    assert row["by"] == "GM draft #K7Q2" and row["issue"] is None and row["action"] == "add"
    assert res["post"].startswith("Nick: drafted injury entry \N{MIDDLE DOT} GM #K7Q2")
    again = gm_moves.apply_receipt(base, receipt("Injury: Alpha Player left hamstring strain, back 11/20"), NOW)
    assert again["verdict"] == "already" and len(_entries(base)) == 1


def test_only_the_commissioners_draft_is_saved(tmp_path):
    base = league(tmp_path, entries=[])
    before = (base / "config" / "INJURY_OVERRIDES.json").read_bytes()
    res = gm_moves.apply_receipt(base, receipt("Injury: Alpha Player knee, back 11/20", manager="Hayden"), NOW)
    assert res["verdict"] == "needs_nick" and "only the commissioner" in res["reason"]
    assert (base / "config" / "INJURY_OVERRIDES.json").read_bytes() == before


def test_a_draft_the_checks_refuse_at_the_save_is_refused_in_their_words(tmp_path):
    base = league(tmp_path, entries=[])
    before = (base / "config" / "INJURY_OVERRIDES.json").read_bytes()
    res = gm_moves.apply_receipt(base, receipt("Injury: Alpha Player knee, back 11/05"), NOW)
    assert res["verdict"] == "refused" and "is in the past" in res["reason"] and "Accepted forms" not in res["reason"]
    assert (base / "config" / "INJURY_OVERRIDES.json").read_bytes() == before
    res = gm_moves.apply_receipt(base, receipt("Nick move: +Alpha Player"), NOW)
    assert res["verdict"] == "refused"                                 # a draft is only ever an injury entry


def test_apply_entry_applies_the_receipt_and_prices_it_like_a_phone_entry(tmp_path, monkeypatch):
    base = league(tmp_path, entries=[])
    monkeypatch.setattr(ae, "snapshot", lambda base, now: {"week": 4, "lines": None, "title_odds": None})
    monkeypatch.setattr(ae, "gm_receipts", lambda job=None, log=print: [receipt("Injury: Alpha Player knee, back 11/20")])
    out = tmp_path / "o"
    a = SimpleNamespace(base_path=str(base), out_dir=str(out), event=None, open_issues=None, now=NOW.isoformat(), gm=True)
    monkeypatch.delenv("GITHUB_OUTPUT", raising=False)
    assert ae.cmd_apply(a) == 0
    assert (out / "cause.txt").read_text().strip() == "injury update: Alpha Player out, back 11-20"
    acts = json.loads((out / "gm_actions.json").read_text())
    assert acts[0]["verdict"] == "applied" and acts[0]["kind"] == "injury"


def test_finish_opens_no_issue_for_a_saved_draft_and_tells_the_worker(monkeypatch):
    issues, told = [], []
    monkeypatch.setattr(gm_moves, "_github", lambda *a, **k: issues.append(a) or (201, {"number": 9}))
    monkeypatch.setattr(gm_moves, "_worker", lambda m, u, t, path, body=None: told.append((path, body)) or {})
    acts = [{"job": "A" * 22, "code": "K7Q2", "kind": "injury", "verdict": "applied", "manager": "Nick",
             "at": NOW.isoformat()},
            {"job": "B" * 22, "code": "M9XA", "kind": "injury", "verdict": "refused", "manager": "Nick",
             "reason": "11/05 is in the past", "at": NOW.isoformat()}]
    assert gm_moves.finish(acts, "success", repo="o/r", gh_token="g", url="https://gm.test", token="t", log=lambda *_: None) == 2
    assert issues == []
    assert [b["verdict"] for _p, b in told] == ["applied", "refused"]
    need = gm_moves.issue_payload({**acts[1], "verdict": "needs_nick", "post": "Nick: drafted injury entry \N{MIDDLE DOT} GM #M9XA"})
    assert need["title"].startswith("NEEDS NICK: ") and "gm-move" in need["labels"]


# =============================================================================
# the one path, the config, the pins
# =============================================================================

def test_every_injury_entry_takes_the_one_path():
    src = (ROOT / "scripts" / "apply_entry.py").read_text(encoding="utf-8")
    one = src.split("def apply_one(", 1)[1].split("\ndef ", 1)[0]
    assert "injury_change(base, p, created_at=created_at, now=now, by=by, issue=issue)" in one
    assert "ov.add_change(" not in one and "ov.set_return_change(" not in one
    assert "ae.injury_change(" in (ROOT / "modules" / "injury_drafts.py").read_text(encoding="utf-8")
    assert "ae.injury_change(" in (ROOT / "modules" / "gm_moves.py").read_text(encoding="utf-8")


def test_the_module_reads_no_lore_and_the_key_only_through_the_newsletters_client():
    src = (ROOT / "modules" / "injury_drafts.py").read_text(encoding="utf-8")
    assert "LEAGUE_LORE" not in src and "lore" not in src.lower()
    assert "ANTHROPIC_NEWSLETTER_KEY" not in src and "os.environ" not in src.replace("os.environ if env is None", "")
    assert "ana.read_key(env)" in src and "x-api-key" not in src
    assert src.isascii()


def test_every_config_key_is_required_and_off_is_off(tmp_path, worker):
    for k in idr.REQUIRED:
        c = cfg_full()
        del c["injury_drafts"][k]
        with pytest.raises(idr.InjuryDraftsConfigError, match=k):
            idr.config(c)
    with pytest.raises(idr.InjuryDraftsConfigError):
        idr.config(cfg_full(per_night=0))
    base = league(tmp_path, entries=[])
    fake = Fake(lambda c: (good_date("2026-11-20"), [(ESPN, "u")]))
    out = run(base, fake, recs=records({"Alpha Player": "O"}), cfg=cfg_full(mode="off"))
    assert out["detail"].startswith("off") and fake.requests == [] and not worker.pushed


@pytest.mark.slow
def test_tonights_real_candidates_read_only():
    """Real state, read-only: the dry run reads the latest tag record, the NBA report, the entries and the
    drafts record, and writes nothing (no API, no Worker)."""
    def h():
        out = hashlib.sha256()
        for rel in ("output/tag_records.jsonl", "config/INJURY_OVERRIDES.json", "output/nba_injury_reports.jsonl"):
            out.update((ROOT / rel).read_bytes())
        return out.hexdigest()
    before, rec_before = h(), (ROOT / idr.RECORD_REL).exists()
    from modules.league_clock import league_now
    out = idr.run(ROOT, league_now(), run_id="read-only", dry_run=True, cfg_full=cfg_full())
    assert out["candidates"] >= 0 and out["drafted"] == 0 and out["usd"] == 0
    assert h() == before and (ROOT / idr.RECORD_REL).exists() == rec_before



# -- Nick 12-14: a "no return date" draft is asked again the next league day ------------------------------------

def _nodate(player, days_ago, **k):
    return _last(player, drafted_at=(NOW - timedelta(days=days_ago)).isoformat(),
                 checked={"kind": "unknown", "date": None, "sources": [], "reason": "no timeline yet"}, **k)


def test_a_no_date_draft_is_asked_again_after_recheck_days(tmp_path):
    base = league(tmp_path, entries=[])
    recs = records({"Alpha Player": "O"})
    is_c = lambda rec, cfg=None: any(n == "Alpha Player" for n, _k, _t in names(cands(base, recs, rec=rec, cfg=cfg)[0]))  # noqa: E731
    # yesterday's no-date card, still open on the Worker, same signature: asked again tonight
    assert is_c(_nodate("Alpha Player", 1, worker_state="checked"))
    assert is_c(_nodate("Alpha Player", 1, worker_state="expired"))
    # drafted earlier today: not yet
    assert not is_c(_nodate("Alpha Player", 0, worker_state="checked"))
    # every other day
    two = cfg_full(recheck_no_date_days=2)
    assert not is_c(_nodate("Alpha Player", 1, worker_state="checked"), two)
    assert is_c(_nodate("Alpha Player", 2, worker_state="checked"), two)
    # 0 turns it off; AF1: whatever his card's state is -- a cancel only clears the card (Jalen Johnson, 12-13)
    assert not is_c(_nodate("Alpha Player", 3, worker_state="checked"), cfg_full(recheck_no_date_days=0))
    assert is_c(_nodate("Alpha Player", 1, worker_state="cancelled"))
    assert is_c(_nodate("Alpha Player", 1, worker_state=None, pushed=False))
    # a draft WITH a date waits for its own schedule (recheck_dated_days: tests/test_af1_injury_rechecks.py)
    assert not is_c(_last("Alpha Player", worker_state="expired"))


def test_recheck_no_date_days_is_required_and_checked():
    c = cfg_full()
    del c["injury_drafts"]["recheck_no_date_days"]
    with pytest.raises(idr.InjuryDraftsConfigError, match="recheck_no_date_days"):
        idr.config(c)
    with pytest.raises(idr.InjuryDraftsConfigError, match="recheck_no_date_days"):
        idr.config(cfg_full(recheck_no_date_days=-1))


def test_the_checks_run_on_their_own_model_priced_from_the_newsletters_list():
    """Nick 12-17: the news checks on Sonnet 5.5; the newsletter keeps its own model and cap."""
    from modules.auto_newsletter_api import NewsletterConfigError, newsletter_config
    full = cfg_full()
    api = idr.api_config(idr.config(full), full)
    assert api["model"] == "claude-sonnet-5-5" and api["prices"]["input"] == 2.0 and api["prices"]["output"] == 10.0
    assert api["cap"] == newsletter_config(full)["cap"]
    assert newsletter_config(full)["model"] == full["newsletter"]["drafting"]["model"]     # the newsletter's untouched
    bad = cfg_full(model="claude-no-such-model")
    with pytest.raises(NewsletterConfigError, match="claude-no-such-model"):
        idr.api_config(idr.config(bad), bad)
    with pytest.raises(idr.InjuryDraftsConfigError, match="model"):
        idr.config(cfg_full(model=""))
    assert _LEAGUE_CONFIG["injury_drafts"]["model"] == "claude-sonnet-5-5"
