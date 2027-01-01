"""tests/test_af2_trusted_sources.py -- AF2: a drafted return date is cited from a trusted outlet, or there is none
(claude/HANDOFF_AF2_DRAFTER_TRUSTED_SOURCES_2026-12-16.md; the 12-16 card whose only date came from an SEO page).

  A. THE CHECK: an untrusted citation is read as "unknown", whatever its kind, and names the outlet by its url's
     host; a trusted one is unchanged; only the cited source is judged; subdomains and lookalike hosts.
  B. THE NIGHT: the card's words, a flag's card too; the no-date re-check schedule; a trusted outlet giving the same
     date later is news, also after a refused date from before AF2; the run's line names the outlet.
  C. THE PROMPT names the config's list; the config key is required and checked.
  D. (real state, read-only) every stored answer, by the same check: counts and domains only.
No network and no model: the API, the Worker and GitHub are faked (test_id1's). Made-up players.
"""
from __future__ import annotations

import copy
import json
import sys
from collections import Counter
from datetime import date
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))
sys.path.insert(0, str(ROOT / "tests"))

from modules import flag_cards as fc                     # noqa: E402
from modules import gm_issue                             # noqa: E402
from modules import injury_drafts as idr                 # noqa: E402
from test_af1_injury_rechecks import D0, P, League, ans, at, entry, on, span  # noqa: E402
from test_id1_injury_drafts import ENV, ESPN, Fake, Worker, cfg_full, rec_row, report  # noqa: E402

TRUSTED = ["nba.com", "espn.com", "nytimes.com", "sports.yahoo.com"]
SEO = "https://statz.ai/nba/when-is-alpha-player-coming-back"
WIRE = "https://bytewire.news/alpha-player-update"
TODAY = date(2026, 12, 16)
WHY = "No trusted source gives a date yet (only statz.ai)."


@pytest.fixture(autouse=True)
def _a_no_date_card_on_the_first_night(monkeypatch):
    """IC1 (1-01) holds a new player's "no date" card until he has missed 3 games (tests/test_ic1_new_news.py); these
    tests are about what came before it."""
    monkeypatch.setattr(idr, "NO_DATE_GAMES", 0)



def src(n, url, outlet="x"):
    return {"n": n, "title": "Update", "outlet": outlet, "date": "2026-12-15", "url": url}


def cite(a, url=SEO, *, outlet="Statz", more=()):
    """The answer `a`, its timeline cited from `url`; more: the other listed sources' urls."""
    a = copy.deepcopy(a)
    a["sources"] = [src(1, url, outlet)] + [src(i, u) for i, u in enumerate(more, 2)]
    return a


def check(a, *, trusted=tuple(TRUSTED), searched=None):
    urls = searched or [s["url"] for s in a["sources"]]
    return idr.check_answer(a, {idr.norm_url(u): {"url": u, "title": "t"} for u in urls}, TODAY, reeval_buffer_days=7,
                            trusted_domains=list(trusted))


KINDS = {"date": on("2027-01-02"), "range": span(2, 3, "weeks", "2026-12-14"), "season": ans("season"),
         "reeval": span(10, 14, "days", "2026-12-14", "reeval"), "reeval-day": ans("reeval", date="2026-12-24")}


# =============================================================================
# A. the check
# =============================================================================

@pytest.mark.parametrize("kind", sorted(KINDS))
def test_an_untrusted_citation_drafts_no_date_whatever_its_kind(kind):
    ck = check(cite(KINDS[kind], more=[WIRE]))
    assert (ck["kind"], ck["date"], ck["no_trusted_source"], ck["no_source"], ck["outlet"]) == (
        "unknown", None, True, False, "statz.ai")
    assert ck["estimate"] is ck["basis"] is ck["quote"] is None and "reeval_end" not in ck
    assert ck["problems"] == ["only statz.ai gave a date: no trusted outlet, no date"]
    assert [s["url"] for s in ck["sources"]] == [SEO, WIRE]                       # still listed
    assert idr.no_timeline({"checked": ck}) and idr.news_key(ck) is None
    for k, status in (("new", "card"), ("update", "no-date")):
        c = {"kind": k, "player": P, "entry": {"player_name": P, "return_date": "2026-12-20"}}
        assert idr.entry_line(c, ck, TODAY) == (status, None, WHY, "No return date from a trusted source")


@pytest.mark.parametrize("kind, want", [
    ("date", ("date", "2027-01-02", None, "back 01-02")), ("season", ("season", None, None, "out for the season")),
    ("range", ("range", "2027-01-04", "estimate", "2-3 weeks from 12-14")),
    ("reeval", ("reeval", "2027-01-04", "re-eval", "10-14 days from 12-14")),
    ("reeval-day", ("reeval", "2026-12-31", "re-eval", "12-24"))])
def test_a_trusted_citation_is_dated_as_before(kind, want):
    ck = check(cite(KINDS[kind], ESPN, more=[SEO]))
    assert (ck["kind"], ck["date"], ck["estimate"], ck["basis"]) == want
    assert ck["no_trusted_source"] is False and ck["quote"] == "his words" and ck["cited"] == ESPN and not ck["problems"]


def test_only_the_cited_source_is_judged():
    """The model cites the untrusted page while a trusted one is listed beside it: refused; citing the trusted one isn't."""
    ck = check(cite(on("2027-01-02"), SEO, more=[ESPN]))
    assert ck["no_trusted_source"] and ck["date"] is None and ESPN in [s["url"] for s in ck["sources"]]
    a = cite(on("2027-01-02"), SEO, more=[ESPN])
    a["return"]["source"] = 2
    assert check(a)["date"] == "2027-01-02"


def test_the_outlet_is_the_urls_never_the_models_word():
    ck = check(cite(on("2027-01-02"), "https://www.statz.ai/x", outlet="ESPN"))
    assert ck["no_trusted_source"] and ck["outlet"] == "statz.ai"


@pytest.mark.parametrize("url, ok", [
    ("https://www.nba.com/thunder/news/x", True), ("https://nba.com/x", True), ("https://NBA.com/x", True),
    ("https://sports.yahoo.com/nba/x", True), ("https://ca.sports.yahoo.com/x", True), ("https://nba.com./x", True),
    ("https://www.espn.com:443/x", True),
    ("https://nba.com.evil.io/x", False), ("https://fakeespn.com/x", False), ("https://notnba.com", False),
    ("https://evil.io/www.nba.com/x", False), ("https://evil.io/?u=https://nba.com", False),
    ("https://nba.com@evil.io/x", False), ("https://evil.io\\@nba.com/x", False), ("https://evil.io#nba.com", False),
    ("https://www.yahoo.com/x", False), ("https://news.yahoo.com/x", False), ("https://com/x", False),
    ("https://[bad/x", False), ("", False), (None, False)])
def test_subdomains_are_trusted_and_lookalikes_are_not(url, ok):
    assert idr.trusted_host(url, TRUSTED) is ok


def test_no_source_still_comes_first():
    a = cite(on("2027-01-02"))
    a["return"]["quote"] = ""
    ck = check(a)
    assert ck["no_source"] and not ck["no_trusted_source"]
    ck = check(cite(on("2027-01-02")), searched=[ESPN])                          # cited, but never in the results
    assert ck["no_source"] and not ck["no_trusted_source"] and ck["sources"] == []
    unk = check(ans("unknown"))
    assert not unk["no_trusted_source"] and "outlet" not in unk


# =============================================================================
# B. the night
# =============================================================================

@pytest.fixture
def lg(tmp_path, monkeypatch):
    return League(tmp_path, monkeypatch)


def night(lg, n, a, **k):
    """League.night, with every source the answer lists among the search results (its own fake returns ESPN's only)."""
    now = at(n)
    lg.records.append(rec_row({"Jayson Tatum": "HEALTHY", **lg.tags}, dict(lg.fas), at=now.isoformat(), run=f"r{n}"))
    w = Worker(states=[{"key": key, "state": v, "code": None, "reason": None} for key, v in lg.states.items()])
    lg.mp.setattr(gm_issue, "_call", w)
    fake = Fake(lambda c: (a, [(s["url"], "Update") for s in a["sources"]]))
    out = idr.run(lg.base, now, run_id=f"n{n}", client=fake, env=ENV, cfg_full=lg.cfg, records=list(lg.records),
                  report=report())
    cards = [d for p in w.pushed for d in p["drafts"]]
    lg.states.update({d["key"]: "checked" for d in cards})
    return out, cards, len(fake.requests)


def test_the_seo_date_is_a_no_date_card_that_names_the_outlet(lg):
    out, cards, calls = night(lg, 0, cite(on("2027-01-02"), more=[WIRE]))
    (c,) = cards
    assert calls == 1 and c["saveable"] is False and c["line"] is None and c["why_not"] == WHY
    assert c["return_text"] == "No return date from a trusted source" and c["quote"] is None
    assert [s["url"] for s in c["sources"]] == [SEO, WIRE]
    assert f"{P}: no trusted source gives a date (only statz.ai)" in out["detail"]


def test_it_is_checked_again_on_the_no_date_schedule_and_a_trusted_source_is_caught(lg):
    seo = cite(on("2027-01-02"))
    night(lg, 0, seo)
    lg.settle("cancelled")
    assert night(lg, 0.4, seo)[2] == 0                                           # the same league day: not twice
    out, cards, calls = night(lg, 1, seo)                                        # recheck_no_date_days, not dated's 3
    assert (calls, cards, lg.drafts()[-1]["status"], lg.drafts()[-1]["rule"]) == (1, [], "same", "no-date")
    assert "only statz.ai" in out["detail"]                                      # no card, still said
    _out, cards, calls = night(lg, 2, cite(on("2027-01-02"), ESPN))              # the very same date, now trusted
    assert calls == 1 and [c["line"] for c in cards] == [f"Injury: {P} left ankle sprain, back 01/02"]


def test_a_date_drafted_before_af2_counts_as_no_date(lg):
    """The record's 12-16 answer: dated, cited from the SEO page, its card cancelled."""
    night(lg, 0, cite(on("2027-01-02"), ESPN))
    lg.settle("cancelled")
    p = lg.base / idr.RECORD_REL
    old = json.loads(p.read_text(encoding="utf-8"))
    ck = old["drafts"][-1]["checked"]
    ck["cited"] = ck["sources"][0]["url"] = SEO
    del ck["no_trusted_source"]                                                  # as AF1 wrote it
    p.write_text(json.dumps(old), encoding="utf-8")
    _out, cards, calls = night(lg, 1, cite(on("2027-01-02"), ESPN))              # due the next day, and news
    assert calls == 1 and [c["line"] for c in cards] == [f"Injury: {P} left ankle sprain, back 01/02"]
    assert lg.drafts()[0]["checked"] == ck                                       # the record keeps what was drafted


def test_an_entry_is_never_moved_by_an_untrusted_outlet(tmp_path, monkeypatch):
    lg = League(tmp_path, monkeypatch, entries=[entry("2026-12-15")])
    out, cards, calls = night(lg, 0, cite(on("2027-01-02")))
    # AF3: his date is here and only an untrusted outlet gives a new one: he is asked, and nothing offers that date
    assert calls == 1 and [x.get("line") for x in cards[0]["choices"]] == [None, f"Injury remove: {P}"]
    assert cards[0]["news"]["return_text"] == "No return date from a trusted source"
    assert lg.entry()["return_date"] == "2026-12-15" and "only statz.ai" in out["detail"]


@pytest.mark.parametrize("kind", ["date", "season"])
def test_a_flags_card_gives_the_reason_and_no_push_to_the_date(kind):
    ck = check(cite(KINDS[kind]))
    c = {"kind": "update", "player": P, "entry": {"player_name": P, "return_date": "2026-12-12"}}
    status, line, why, rt = idr.entry_line(c, ck, TODAY)
    nv = fc.news_view({"checked": ck, "status": status, "line": line, "why_not": why, "return_text": rt}, True)
    assert (nv["status"], nv["date"], nv["return_text"]) == ("no-date", None, "No new date in the news")
    assert nv["reason"].endswith(WHY) and len(nv["sources"]) == 1


# =============================================================================
# C. the prompt and the config
# =============================================================================

def test_the_prompt_names_the_configs_list_and_leaves_the_call_to_the_engine():
    c = {"player": P, "tag": "O", "report": [], "why": "x"}
    t = idr.prompt(c, D0.date(), ["nba.com", "example.org"])
    assert "4. Trusted outlets: nba.com, example.org (and their subdomains)." in t and "<TRUSTED>" not in t
    flat = " ".join(t.split())
    for s in ("only the source you cite is judged", "If only other sites give a timeline, still answer with it and cite",
              "Never cite an outlet for a timeline it doesn't give"):
        assert s in flat, s
    assert idr.RULES.count("<TRUSTED>") == 1 and "nba.com" not in idr.RULES         # one definition: the config's
    assert [i for i in range(1, 12) if f"\n{i}. " in idr.RULES] == [1, 2, 3, 4, 5, 6, 7, 8, 9, 10]


def test_the_key_is_required_and_checked():
    c = cfg_full()
    del c["injury_drafts"]["trusted_domains"]
    with pytest.raises(idr.InjuryDraftsConfigError, match="trusted_domains is required"):
        idr.config(c)
    for bad in ([], "nba.com", None, ["https://nba.com"], ["www.nba.com"], ["nba.com/news"], ["NBA.com"], ["com"], [""],
                ["nba.com", 3], [".nba.com"], ["*.nba.com"]):
        with pytest.raises(idr.InjuryDraftsConfigError, match="trusted_domains"):
            idr.config(cfg_full(trusted_domains=bad))
    for missing in ({}, {"trusted_domains": []}):
        with pytest.raises(idr.InjuryDraftsConfigError, match="trusted_domains is required"):
            idr.check_answer(on("2027-01-02"), {}, TODAY, reeval_buffer_days=7, **missing)
    raw = json.loads((ROOT / "config" / "league_config.json").read_text(encoding="utf-8"))["injury_drafts"]
    assert "_trusted_domains" in raw and idr.config()["trusted_domains"] == raw["trusted_domains"]
    for u in ("https://www.nba.com/x", "https://sports.yahoo.com/x", "https://www.nytimes.com/athletic/1"):
        assert idr.trusted_host(u, raw["trusted_domains"])
    assert not idr.trusted_host(SEO, raw["trusted_domains"]) and not idr.trusted_host(WIRE, raw["trusted_domains"])


# =============================================================================
# D. the stored answers (real state, read-only)
# =============================================================================

def replay(d, trusted):
    """A stored draft's answer put through check_answer again. The record keeps the CHECKED answer, not the model's
    JSON, so it is asked as a plain date: enough for the trust check, which comes before any date is made."""
    ck = d["checked"]
    sources = [{**s, "n": i} for i, s in enumerate(ck["sources"], 1)]
    n = next(s["n"] for s in sources if s["url"] == ck["cited"])
    a = {"injury": ck["injury"], "reason": ck["reason"], "confidence": ck["confidence"], "sources": sources,
         "return": {"kind": "season" if ck["kind"] == "season" else "date", "date": ck["date"], "source": n,
                    "quote": ck.get("quote") or "his words"}}
    return idr.check_answer(a, {idr.norm_url(s["url"]): {"url": s["url"], "title": ""} for s in sources}, TODAY,
                            reeval_buffer_days=7, trusted_domains=trusted)


@pytest.mark.slow
def test_the_stored_answers_read_only():
    p = ROOT / idr.RECORD_REL
    if not p.is_file():
        pytest.skip("no drafts record here")
    before, trusted = p.read_bytes(), idr.config()["trusted_domains"]
    dated = [d for d in json.loads(before)["drafts"] if (d.get("checked") or {}).get("cited")
             and not d["checked"].get("no_trusted_source")]
    refused, kept = Counter(), Counter()
    for d in dated:
        ck, host = replay(d, trusted), idr.url_host(d["checked"]["cited"])
        (refused if ck["no_trusted_source"] else kept)[host] += 1
        assert ck["no_trusted_source"] is not idr.trusted_host(d["checked"]["cited"], trusted)
        assert ck["date"] == (None if ck["no_trusted_source"] or ck.get("status_only") or ck.get("listing_only")
                              else d["checked"]["date"])                # IC1: a list's "Est. return" is no date
        assert idr.by_trust(d, trusted)["checked"].get("no_trusted_source", False) is ck["no_trusted_source"]
    print(f"\n{len(dated)} cited timelines: {sum(refused.values())} refused {dict(refused)}; "
          f"{sum(kept.values())} kept {dict(kept)}")
    assert not any(h.endswith("statz.ai") for h in kept)
    assert p.read_bytes() == before
