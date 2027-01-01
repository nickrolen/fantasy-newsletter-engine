"""IF1: the injury checks find the newest news, or say they couldn't
(claude/HANDOFF_IF1_INJURY_CHECK_FRESHNESS_2026-12-19.md; Nick 12-19: "checking days old reports is completely useless
when the idea is to check for any new reports or information ... I want this airtight").

  - THE GATE (modules/injury_drafts.freshness, one definition, engine-side): at least min_searches searches (the API's
    own count), and the newest TRUSTED source within fresh_hours of the run, or nothing changed since it (Yahoo's tag,
    his NBA report line);
  - THE RE-CHECK (check_one): a failing answer is asked again once on escalate_model with escalate_max_uses searches,
    through the same gate; still failing, or not made (the cap, the time, a failed call), the card says so plainly and
    the summary line counts it; a card that passed shows "newest news: ...";
  - the prompt (the dated first query, the minimum, what the league already knows); source_time; the report's noise;
    the config; and (slow) the replay over the real record: Wilson's 12-17 check and Haliburton's 12-19 check escalate.
No network: the API and the Worker are faked. Made-up players (the scratch league's).
"""
from __future__ import annotations

import inspect
import json
import sys
from datetime import date, datetime, timedelta
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))

from modules import auto_newsletter_api as ana           # noqa: E402
from modules import flag_cards as fc                     # noqa: E402
from modules import injury_drafts as idr                 # noqa: E402
from modules.data_loader import _LEAGUE_CONFIG           # noqa: E402
from test_id1_injury_drafts import (ENV, ESPN, LA, NOW, cfg_full, drafted, league, rec_row, records, report,  # noqa: E402
                                    run, worker)                                                     # noqa: F401

SONNET, FABLE = "claude-sonnet-5-5", "claude-fable-5-2"
ON = {"min_searches": 2, "fresh_hours": 36, "escalate_model": FABLE, "escalate_max_uses": 4}
ROTO = "https://www.rotowire.com/basketball/news/1"
BLOG = "https://hoopsnightly-example.com/2"
DOT = "\N{MIDDLE DOT}"


def on(**over):
    return cfg_full(**{**ON, "trusted_domains": ["nba.com", "espn.com", "nytimes.com", "sports.yahoo.com", "rotowire.com"],
                       **over})


def ans(*srcs, kind="unknown", ret_date=None):
    """An answer citing source 1 for a date (kind "date"), or no timeline. srcs: (url, date, published)."""
    r = {"kind": kind, "source": None, "quote": ""}
    if kind == "date":
        r = {"kind": "date", "date": ret_date, "source": 1, "quote": "expected back next week"}
    return {"injury": "left hamstring strain", "return": r, "reason": "No new timetable.", "confidence": "medium",
            "sources": [{"n": i + 1, "title": "t", "outlet": "o", "date": d, "published": p, "url": u}
                        for i, (u, d, p) in enumerate(srcs)]}


class FakeG:
    """The API with search, per model: plan(player, model) -> (answer, [(url, page_age)], searches)."""

    def __init__(self, plan):
        self.plan, self.requests = plan, []

    def send(self, req):
        self.requests.append(json.loads(json.dumps(req)))
        text = req["messages"][0]["content"][-1]["text"]
        player = text.split("Player: ", 1)[1].split("\n")[0].split(" (")[0]
        a, results, n = self.plan(player, req["model"])
        blocks = [{"type": "server_tool_use", "id": "srvtoolu_1", "name": "web_search", "input": {"query": player}},
                  {"type": "web_search_tool_result", "tool_use_id": "srvtoolu_1", "content": [
                      {"type": "web_search_result", "url": u, "title": "t", "page_age": pa, "encrypted_content": "e"}
                      for u, pa in results]},
                  {"type": "text", "text": a if isinstance(a, str) else json.dumps(a)}]
        return ana.Reply(blocks, "end_turn", ana.Usage.from_api(
            {"input_tokens": 21000, "output_tokens": 1500, "server_tool_use": {"web_search_requests": n}}))

    def to(self, player):
        return [r for r in self.requests if f"Player: {player}" in r["messages"][0]["content"][-1]["text"]]


FRESH = (ans((ESPN, "2026-11-11", None)), [(ESPN, "November 11, 2026")], 2)


def same_answer(first, second=None, who="Alpha Player"):
    """plan: `who`'s first call answers `first` (answer, results, searches), his re-check `second` (default the same);
    everyone else's news is fresh."""
    return lambda player, model: FRESH if player != who else (second or first) if model == FABLE else first


def o_since_today():
    """Alpha Player: healthy in the 11-10 record, O from the 11-11 08:30 one (a tag change on record)."""
    ros = {"Coby White": "O", "Jayson Tatum": "HEALTHY"}
    fas = {"Derrick White": "HEALTHY", "Nikola Jokic": "HEALTHY"}
    return [rec_row({**ros, "Alpha Player": "HEALTHY"}, dict(fas), at="2026-11-10T08:30:00-08:00", run="r1"),
            rec_row({**ros, "Alpha Player": "O"}, dict(fas))]


def draft_of(base, player):
    return [d for d in drafted(base) if d["player"] == player][-1]


def card_of(w, player):
    return [c for b in w.pushed for c in b["drafts"] if c["player"] == player][-1]


def head(w):
    return w.lines[-1]["head"]


# =============================================================================
# the five cases (made-up players)
# =============================================================================

def test_fresh_passes_with_one_call_and_its_card_says_how_new(tmp_path, worker, monkeypatch):
    monkeypatch.setattr(idr, "NO_DATE_GAMES", 0)         # IC1: a no-date card on the first night (tests/test_ic1_new_news.py)
    base = league(tmp_path, entries=[])
    fake = FakeG(lambda p, m: (ans((ESPN, "2026-11-11", None)), [(ESPN, "November 11, 2026")], 2))
    out = run(base, fake, recs=o_since_today(), cfg=on())
    assert len(fake.to("Alpha Player")) == 1 and out["escalated"] == 0 and out["stale"] == 0
    d = draft_of(base, "Alpha Player")
    assert d["fresh"]["ok"] and not d.get("escalated") and d["searches"] == 2 and d["model"] == SONNET
    assert card_of(worker, "Alpha Player")["news"]["return_text"].endswith(f"{DOT} newest news: Wed 11-11")
    assert "re-checked" not in head(worker) and "stale" not in head(worker)


def test_one_search_escalates_and_the_recheck_that_passes_is_kept(tmp_path, worker):
    base = league(tmp_path, entries=[])
    first = (ans((ESPN, "2026-11-11", None)), [(ESPN, "November 11, 2026")], 1)
    second = (ans((ESPN, "2026-11-11", "2026-11-11T12:30:00-05:00")), [(ESPN, "November 11, 2026")], 3)
    fake = FakeG(same_answer(first, second))
    out = run(base, fake, recs=o_since_today(), cfg=on())
    reqs = fake.to("Alpha Player")
    assert [r["model"] for r in reqs] == [SONNET, FABLE] and reqs[1]["tools"][0]["max_uses"] == 4
    assert reqs[1]["messages"][0]["content"][-1]["text"] == reqs[0]["messages"][0]["content"][-1]["text"]   # same facts
    d = draft_of(base, "Alpha Player")
    assert d["escalated"]["first"]["why"] == ["1 search, fewer than 2"] and d["escalated"]["searches"] == 3
    assert d["model"] == FABLE and not d["stale"] and d["fresh_text"] == "newest news: Wed 11-11 9:30 AM PT"
    assert out["escalated"] == 1 and out["stale"] == 0 and f"{DOT} 1 re-checked on Fable" in head(worker)
    assert "stale" not in head(worker)
    rows = ana.UsageLog(base / ana.USAGE_REL).rows()                 # the re-check counts toward the drafts' share
    assert [r["call"] for r in rows if r["model"] == FABLE] == ["injury draft (re-check)"]
    assert idr.drafts_spend(ana.UsageLog(base / ana.USAGE_REL), NOW) == pytest.approx(sum(r["usd"] for r in rows))


def test_two_searches_an_old_source_and_a_tag_change_since_escalate_and_still_stale_says_so(tmp_path, worker):
    base = league(tmp_path, entries=[])
    old = (ans((ESPN, "2026-11-08", None)), [(ESPN, "November 8, 2026")], 2)
    fake = FakeG(same_answer(old, (old[0], old[1], 4)))
    out = run(base, fake, recs=o_since_today(), cfg=on())   # O since the 11-11 08:30 record
    assert [r["model"] for r in fake.to("Alpha Player")] == [SONNET, FABLE]
    d = draft_of(base, "Alpha Player")
    assert d["stale"] and d["escalated"]["first"]["why"] == [
        "its newest trusted source is from Sun 11-08, and since then Yahoo changed his tag to O on Wed 11-11"]
    words = ("The newest news found is from Sun 11-08; Yahoo changed his tag to O on Wed 11-11. Check this one "
             "yourself.")
    assert d["fresh_text"] == words
    card = card_of(worker, "Alpha Player")
    assert card["return_text"] == f"No return date in the news {DOT} {words}"
    assert out["stale"] == 1 and f"{DOT} 1 re-checked on Fable {DOT} 1 stale" in head(worker)
    assert "1 re-checked on Fable, 1 stale" in out["detail"]


def test_nothing_changed_since_an_old_source_passes(tmp_path, worker):
    base = league(tmp_path, entries=[])                  # Coby White: O in every record, no report line
    fake = FakeG(lambda p, m: (ans((ESPN, "2026-11-08", None)), [(ESPN, "November 8, 2026")], 2))
    out = run(base, fake, recs=records(), cfg=on())
    assert len(fake.to("Coby White")) == 1 and out["escalated"] == 0
    assert draft_of(base, "Coby White")["fresh_text"] == "newest news: Sun 11-08"


def test_a_stale_routine_recheck_of_an_entry_is_a_card_not_silence(tmp_path, worker):
    """With fresh news the same answer is a routine re-check with nothing new: no card (AF3). Stale, it asks."""
    base = league(tmp_path)                              # Coby White: an entry, back 11-18; O in every record
    blog = (ans((BLOG, "2026-11-11", None)), [(BLOG, "November 11, 2026")], 2)      # no trusted outlet at all
    run(base, FakeG(same_answer(blog, (blog[0], blog[1], 4), who="Coby White")), recs=records(), cfg=on())
    d = draft_of(base, "Coby White")
    assert d["stale"] and d["status"] == "card" and [x["label"] for x in d["choices"]] == ["Keep entry as is", "Remove entry"]
    card = card_of(worker, "Coby White")
    assert card["news"]["return_text"].endswith(
        "No dated news from a trusted outlet was found; Yahoo changed his tag to O on Tue 11-10. Check this one yourself.") \
        or card["news"]["return_text"].endswith("No dated news from a trusted outlet was found. Check this one yourself.")
    fresh = (ans((ESPN, "2026-11-11", None)), [(ESPN, "November 11, 2026")], 2)
    base2 = league(tmp_path / "b")
    worker.pushed.clear()
    run(base2, FakeG(lambda p, m: fresh), recs=records(), cfg=on())
    assert draft_of(base2, "Coby White")["status"] != "card"


# =============================================================================
# the two named shapes (made-up players, the real checks' shapes)
# =============================================================================

@pytest.mark.parametrize("searches", [1, 2])
def test_haliburtons_shape_a_fresh_untrusted_piece_over_old_trusted_news_is_rechecked(tmp_path, worker, searches):
    """12-19: Rotowire 12-16 and a 12-18 aggregator; Yahoo changed his tag Fri 12-18 afternoon (Shams, 12-18 1:10 PM)."""
    base = league(tmp_path, entries=[])
    recs = [rec_row({"Coby White": "O", "Alpha Player": "HEALTHY", "Jayson Tatum": "HEALTHY"}, {}, at="2026-11-09T08:30:00-08:00", run="r0"),
            rec_row({"Coby White": "O", "Alpha Player": "O", "Jayson Tatum": "HEALTHY"}, {}, at="2026-11-10T15:00:00-08:00", run="r1"),
            rec_row({"Coby White": "O", "Alpha Player": "O", "Jayson Tatum": "HEALTHY"}, {}, at="2026-11-11T08:30:00-08:00", run="r2")]
    a = ans((ROTO, "2026-11-08", None), (BLOG, "2026-11-10", None))
    fake = FakeG(lambda p, m: (a, [(ROTO, "November 8, 2026"), (BLOG, "November 10, 2026")], searches))
    run(base, fake, recs=recs, cfg=on())
    assert [r["model"] for r in fake.to("Alpha Player")] == [SONNET, FABLE]
    why = draft_of(base, "Alpha Player")["escalated"]["first"]["why"]
    assert why[-1] == "its newest trusted source is from Sun 11-08, and since then Yahoo changed his tag to O on Tue 11-10"


def test_wilsons_shape_one_search_and_only_an_untrusted_outlet_is_rechecked(tmp_path, worker):
    """12-17: one search, one source (a team blog), the entry's date resting on it; ESPN had the news."""
    base = league(tmp_path)                              # Coby White's entry
    a = ans(("https://allchgo-example.com/x", "2026-11-10", None))
    fake = FakeG(lambda p, m: (a, [("https://allchgo-example.com/x", "November 10, 2026")], 1 if m == SONNET else 3))
    run(base, fake, recs=records(), cfg=on())
    assert [r["model"] for r in fake.to("Coby White")] == [SONNET, FABLE]
    assert draft_of(base, "Coby White")["escalated"]["first"]["why"] == [
        "1 search, fewer than 2", "no dated source from a trusted outlet"]


# =============================================================================
# the NBA report: a change counts, its noise doesn't
# =============================================================================

def write_reports(base, *lines):
    rows = [{"run_id": f"q{i}", "outcome": "ok", "filed_at": at, "read_at": at, "entries": [
        {"player": "Coby White", "status": st, "reason": why, "game_date": at[:10]}]} for i, (at, st, why) in enumerate(lines)]
    (base / "output").mkdir(exist_ok=True)
    (base / "output" / "nba_injury_reports.jsonl").write_text("".join(json.dumps(r) + "\n" for r in rows))


@pytest.mark.parametrize("second, rechecked", [
    (("2026-11-10T12:00:00-05:00", "Out", "Injury/Illness - Left Hamstring"), False),           # the PDF cut it off
    (("2026-11-10T12:00:00-05:00", "Out", ""), False),                                          # left blank
    (("2026-11-10T12:00:00-05:00", "Questionable", "Injury/Illness - Left Hamstring; Strain"), True),
    (("2026-11-10T12:00:00-05:00", "Out", "Injury/Illness - Right Calf; Strain"), True)])
def test_a_report_line_that_changed_after_the_source_escalates_and_its_noise_does_not(tmp_path, worker, second, rechecked):
    base = league(tmp_path, entries=[])
    write_reports(base, ("2026-11-08T12:00:00-05:00", "Out", "Injury/Illness - Left Hamstring; Strain"), second)
    fake = FakeG(lambda p, m: (ans((ESPN, "2026-11-09", None)), [(ESPN, "November 9, 2026")], 2))
    run(base, fake, recs=records(), cfg=on())
    assert (len(fake.to("Coby White")) == 2) is rechecked


def test_same_reason_and_report_change():
    assert idr.same_reason("Injury/Illness - Right Metacarpal Fracture", "Injury/Illness - Right Metacarpal")
    assert idr.same_reason("", "Injury/Illness - Left Ankle") and idr.same_reason("Rest", "rest")
    assert not idr.same_reason("Injury/Illness - Left Hamstring Injury Management", "Injury/Illness - Left Hamstring Tightness")
    lines = [{"at": "a", "status": "Out", "reason": "Injury/Illness - Right Knee Arthroscopy"},
             {"at": "b", "status": "Out", "reason": "Injury/Illness - Right Knee"},
             {"at": "c", "status": "Out", "reason": "Injury/Illness - Right Knee Arthroscopy"}]
    assert idr.report_change(lines) == (lines[-1], "a")
    assert idr.report_change(lines + [{"at": "d", "status": "Questionable", "reason": ""}])[1] == "d"
    assert idr.report_change([]) == (None, None)


# =============================================================================
# source_time (the one definition of when a source was published)
# =============================================================================

def test_source_time_reads_the_page_never_the_models_verdict():
    t = lambda **s: idr.source_time(s, NOW)              # noqa: E731
    assert t(date="2026-11-10", published="2026-11-10T17:26:00-05:00") == datetime(2026, 11, 10, 14, 26, tzinfo=LA)
    assert t(date="2026-11-10") == datetime(2026, 11, 10, tzinfo=LA)                # a bare day: its start
    assert t(date="2026-11-10", page_age="November 8, 2026") == datetime(2026, 11, 8, tzinfo=LA)   # older wins
    assert t(date="2026-11-10", published="2026-11-10T17:26:00-05:00", page_age="November 10, 2026") \
        == datetime(2026, 11, 10, 14, 26, tzinfo=LA)                               # the same day keeps its time
    assert t(date="2026-11-11", page_age="20 hours ago") == NOW - timedelta(hours=20)
    assert t(date="2026-11-11", published="2026-11-11T13:00:00") == datetime(2026, 11, 11, tzinfo=LA)   # no offset: a day
    assert t(date="yesterday", page_age="") is None and t() is None
    assert idr.when_text(datetime(2026, 11, 10, 14, 26, tzinfo=LA), NOW) == "Tue 11-10 2:26 PM PT"
    assert idr.when_text(datetime(2026, 11, 10, tzinfo=LA), NOW) == "Tue 11-10"
    src = inspect.getsource(idr.freshness) + inspect.getsource(idr.newest_source)
    assert "confidence" not in src and "reason" not in src.replace("reasons", "")


def test_only_a_trusted_outlets_page_dates_the_news():
    cfg = idr.config(on())
    ck = {"sources": [{"url": BLOG, "date": "2026-11-11"}, {"url": ROTO, "date": "2026-11-08"}]}
    t, s = idr.newest_source(ck, NOW, cfg["trusted_domains"])
    assert s["url"] == ROTO and t == datetime(2026, 11, 8, tzinfo=LA)


# =============================================================================
# check_one: the re-check's failures are said on the card, never raised
# =============================================================================

OLD = {idr.norm_url(ESPN): {"url": ESPN, "title": "t", "page_age": "November 8, 2026"}}
C = {"player": "Alpha Player", "tag": "O", "tag_at": "2026-11-11T08:30:00-08:00", "report_line": None,
     "report_changed_at": None}


def asker(second=None, exc=None):
    calls = []

    def ask(c, escalate=False):
        calls.append(escalate)
        if not escalate:
            return json.dumps(ans((ESPN, "2026-11-08", None))), OLD, 0.06, 2
        if exc is not None:
            raise exc
        return second
    return ask, calls


@pytest.mark.parametrize("exc, why", [(ana.CapRefused("x"), "the monthly cap is reached"),
                                      (ana.ApiError("503"), "the call failed"), (RuntimeError("boom"), "the call failed")])
def test_a_recheck_that_cant_be_made_keeps_the_first_answer_and_says_why(exc, why):
    cfg = idr.config(on())
    ask, calls = asker(exc=exc)
    got = idr.check_one(ask, C, cfg, NOW, clock=lambda: 0, start_by=10)
    assert calls == [False, True] and got["stale"] and got["kept"] == "first" and got["escalated"]["error"] == why
    assert got["checked"] is not None and got["usd"] == 0.06
    words = idr.fresh_text(got["fresh"], NOW, stale=True, recheck=why)
    assert words == (f"The newest news found is from Sun 11-08; Yahoo changed his tag to O on Wed 11-11; it couldn't be "
                     f"re-checked ({why}). Check this one yourself.")


def test_no_recheck_begins_after_the_steps_time_and_an_unreadable_recheck_keeps_the_first():
    cfg = idr.config(on())
    ask, calls = asker()
    got = idr.check_one(ask, C, cfg, NOW, clock=lambda: 11, start_by=10)
    assert calls == [False] and got["stale"] and got["escalated"]["error"] == "the step's time ran out"
    ask, calls = asker(second=("not json at all", OLD, 0.3, 4))
    got = idr.check_one(ask, C, cfg, NOW, clock=lambda: 0, start_by=10)
    assert got["kept"] == "first" and got["escalated"]["error"] == "its answer couldn't be read"
    assert got["usd"] == pytest.approx(0.36) and got["stale"]


def test_the_gate_off_makes_no_recheck_and_no_words():
    cfg = idr.config(cfg_full(**{**ON, "fresh_hours": 0}))
    ask, calls = asker()
    got = idr.check_one(ask, C, cfg, NOW, clock=lambda: 0, start_by=10)
    assert calls == [False] and not got["stale"] and got["fresh"].get("off")
    assert idr.fresh_text(got["fresh"], NOW, stale=False) is None


# =============================================================================
# the cards: a later fresh check closes a stale card; a flag's card shows the words
# =============================================================================

def test_a_stale_card_closes_when_a_later_check_finds_fresh_news(tmp_path, worker):
    base = league(tmp_path)                              # Coby White: an entry, back 11-18
    blog = (ans((BLOG, "2026-11-11", None)), [(BLOG, "November 11, 2026")], 2)
    recs = records()
    run(base, FakeG(same_answer(blog, who="Coby White")), recs=recs, cfg=on(valid_days=7))
    stale = draft_of(base, "Coby White")
    assert stale["stale"] and stale["status"] == "card"
    later = NOW + timedelta(days=4)
    recs2 = recs + [rec_row({"Coby White": "O", "Alpha Player": "HEALTHY", "Jayson Tatum": "HEALTHY"},
                            {"Derrick White": "HEALTHY", "Nikola Jokic": "HEALTHY"}, at=(later - timedelta(hours=6)).isoformat(), run="r9")]
    fresh = (ans((ESPN, "2026-11-15", None)), [(ESPN, "November 15, 2026")], 2)
    fake = FakeG(lambda p, m: fresh)
    run(base, fake, recs=recs2, cfg=on(valid_days=7), now=later)
    assert len(fake.to("Coby White")) == 1
    closed = [c for b in worker.pushed for c in b.get("closed") or []]
    assert {"key": stale["key"], "why": "No longer needed: a later check found fresh news."} in closed


def test_a_flags_card_carries_the_words_and_the_worker_limit_holds():
    d = {"checked": {"kind": "date", "date": "2026-11-20", "sources": []}, "return_text": "Back Fri 11-20", "line": "x",
         "status": "card", "fresh_text": "newest news: Wed 11-11"}
    assert fc.news_view(d, True)["return_text"] == f"Back Fri 11-20 {DOT} newest news: Wed 11-11"
    d2 = {**d, "line": None, "checked": {"kind": "unknown", "sources": []}, "fresh_text": "X. Check this one yourself."}
    assert fc.news_view(d2, True)["return_text"] == f"No new date in the news {DOT} X. Check this one yourself."
    assert len(idr.with_fresh("Back Fri 11-20", {"fresh_text": "y" * 600})) == 400
    assert idr.with_fresh(None, {}) is None


# =============================================================================
# the prompt as sent
# =============================================================================

def test_the_prompt_asks_for_the_newest_first_at_least_twice_with_what_we_know():
    c = {"player": "Marcus Webb", "nba_team": "AAA", "tag": "O", "tag_at": "2026-11-10T15:05:00-08:00",
         "report": [{"status": "Out", "game_date": "2026-11-12", "reason": "Injury/Illness - Left Achilles; Strain"}],
         "report_line": {"at": "2026-11-11T12:00:00-05:00", "status": "Out", "reason": "Injury/Illness - Left Achilles; Strain"},
         "report_changed_at": "2026-11-10T17:30:00-05:00",
         "entry": {"return_date": "2026-11-30", "notes": "left Achilles strain", "updated_at": "2026-11-09T06:00:00-08:00"},
         "why": "his entry has him back 11-30: the news is checked again while he's out"}
    t = idr.prompt(c, NOW.date(), ["espn.com"], min_searches=2, now=NOW)
    assert t.startswith("What the league already knows (find reporting newer than this):\nToday is 2026-11-11")
    assert "Yahoo's status: O (since Tue 11-10 3:05 PM PT)" in t
    assert ("His latest NBA report line (the report filed Wed 11-11 9:00 AM PT): Out (Injury/Illness - Left Achilles; "
            "Strain); listed so since Tue 11-10 2:30 PM PT") in t
    assert "back 2026-11-30 (notes: left Achilles strain), last changed Mon 11-09 6:00 AM PT." in t
    assert "Search at least 2 times. Your FIRST search is exactly: \"Marcus Webb injury November 10\"" in t
    assert "\"AAA Marcus Webb left Achilles strain update November 11\"" in t
    assert "\"published\": null" in t and "Find reporting NEWER than what the league already knows" in t
    assert "Player: Marcus Webb (AAA)\n" in t                                         # the line the fakes read
    plain = idr.prompt(c, NOW.date(), ["espn.com"])                                   # without: as before IF1
    assert "Search at least" not in plain and "already knows" not in plain


def test_the_run_sends_the_search_rules(tmp_path, worker):
    base = league(tmp_path, entries=[])
    fake = FakeG(lambda p, m: (ans((ESPN, "2026-11-11", None)), [(ESPN, "November 11, 2026")], 2))
    run(base, fake, recs=o_since_today(), cfg=on())
    t = fake.to("Alpha Player")[0]["messages"][0]["content"][-1]["text"]
    assert "Your FIRST search is exactly: \"Alpha Player injury November 10\"" in t and "(since Wed 11-11 8:30 AM PT)" in t


# =============================================================================
# the config, the summary words, one definition
# =============================================================================

@pytest.mark.parametrize("key", ["min_searches", "fresh_hours", "escalate_model", "escalate_max_uses"])
def test_each_new_rule_is_required(key):
    c = on()
    del c["injury_drafts"][key]
    with pytest.raises(idr.InjuryDraftsConfigError, match=key):
        idr.config(c)


def test_no_answer_could_pass_a_minimum_above_the_searches_allowed():
    for k in ("web_search_max_uses", "escalate_max_uses"):
        with pytest.raises(idr.InjuryDraftsConfigError, match="below min_searches"):
            idr.config(on(**{k: 1}))
    idr.config(on(fresh_hours=0, escalate_max_uses=1))                                # off: nothing to pass


def test_the_real_config_has_the_gate_on():
    cfg = idr.config(_LEAGUE_CONFIG)
    assert {k: cfg[k] for k in ON} == ON
    esc = idr.api_config(cfg, _LEAGUE_CONFIG, escalate=True)
    assert esc["model"] == FABLE and esc["web_search_max_uses"] == 4 and esc["prices"]["web_search_per_1000"] > 0
    assert idr.api_config(cfg, _LEAGUE_CONFIG)["model"] == cfg["model"]


def test_the_summary_words_leave_out_the_zeros():
    s = idr.summary(NOW, entries=3, followed=2, unchecked=[], missed=[], rechecked=2, stale=1, recheck_model=FABLE)
    assert s["head"] == f"Injury file: 3 entries {DOT} 2 checked on schedule {DOT} 2 re-checked on Fable {DOT} 1 stale"
    s = idr.summary(NOW, entries=3, followed=2, unchecked=[], missed=[], rechecked=0, stale=0, recheck_model=FABLE)
    assert s["head"] == f"Injury file: 3 entries {DOT} 2 checked on schedule"
    assert idr.model_name("claude-fable-5-2") == "Fable" and idr.model_name("x") == "x"


def test_one_definition_each():
    mods = "\n".join(p.read_text(encoding="utf-8") for p in (ROOT / "modules").glob("*.py"))
    for f in ("def freshness(", "def source_time(", "def newest_source(", "def changed_since(", "def check_one(",
              "def same_reason(", "def report_change("):
        assert mods.count(f) == 1, f
    src = (ROOT / "modules" / "injury_drafts.py").read_text(encoding="utf-8")
    assert src.count("check_one(ask, c, cfg, now") == 1 and src.count("fresh_text(val[\"fresh\"]") == 1
    assert "with_fresh(" in (ROOT / "modules" / "flag_cards.py").read_text(encoding="utf-8")
    assert "v[\"tag_at\"] = episode_start(" in src                                    # the tag's change: one function


# =============================================================================
# the replay, on the real record (read only)
# =============================================================================

@pytest.mark.slow
def test_real_replay_wilson_and_haliburton_escalate(capsys):
    if not (ROOT / "output" / "injury_drafts.json").is_file():
        pytest.skip("no drafts record")
    r = idr.replay(ROOT)
    rows = {(x["player"], x["drafted_at"][:10]): x for x in r["rows"]}
    wilson = [x for (p, d), x in rows.items() if p == "Caleb Wilson" and d == "2026-12-17"]
    assert wilson and not any(x["ok"] for x in wilson)
    hali = [x for (p, d), x in rows.items() if p == "Tyrese Haliburton" and d == "2026-12-19"]
    assert not any(x["ok"] for x in hali)                 # present once the 12-19 record is pulled
    with capsys.disabled():
        print(f"\nIF1 replay: {r['checks']} checks; {r['gate']}; {r['why']}; Haliburton 12-19 in the record: {bool(hali)}")
