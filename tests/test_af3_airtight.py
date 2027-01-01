"""AF3: an airtight injury file, settled from the GM's cards (claude/HANDOFF_AF3_AIRTIGHT_INJURY_FILE_2026-12-17.md; Nick
12-17: "every morning I open GM, go through the cards, and when I'm done, I'm fully confident that the injury file is
fully up to date and accurate, and i want that to be airtight").

  A. EVERY CARD SETTLES IN ONE TAP: he's back -> "Injury remove: X" saves through the phone path; an entry a check changes
     nothing about -> "Keep entry as is", recorded; every flag kind has a choice; no card sends him somewhere else; an
     unsettled card never lapses.
  B. NO NIGHTLY LIMIT: 22 due are all checked inside the step's time, at the measured seconds a check; the caps hold
     with calls side by side; a hung call never holds the night back.
  C. THE LINE AND THE COVERAGE: clear, waiting, red with names.
  D. Real state, read only (slow): counts.
No network and no model: the API, the Worker and GitHub are faked (test_id1's). Made-up players.
"""
from __future__ import annotations

import copy
import json
import re
import sys
import threading
import time
from datetime import date, datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))
sys.path.insert(0, str(ROOT / "tests"))

from modules import auto_newsletter_api as ana           # noqa: E402
from modules import flag_cards as fc                     # noqa: E402
from modules import gm_issue, gm_moves                   # noqa: E402
from modules import injury_drafts as idr                 # noqa: E402
from modules import phone_entries as pe                  # noqa: E402
from test_af1_injury_rechecks import (P, SEASON, UNKNOWN, League, ans, at, entry, flagged, on, shown, span)  # noqa: E402
from test_id1_injury_drafts import DRAFTS, ENV, ESPN, INJ, Fake, Worker, cfg_full, league, rec_row, report  # noqa: E402
from test_id2_flag_cards import cards_of, flagged_league, no_date, night as id2_night        # noqa: E402

STATZ = "https://www.statz.ai/x"


@pytest.fixture(autouse=True)
def _a_no_date_card_on_the_first_night(monkeypatch):
    """IC1 (1-01) holds a new player's "no date" card until he has missed 3 games (tests/test_ic1_new_news.py); these
    tests are about what came before it."""
    monkeypatch.setattr(idr, "NO_DATE_GAMES", 0)



def back(d, quote="returned from a 23-game absence in Wednesday night's loss."):
    return ans("back", date=d, quote=quote)


def play(base, *days, name=P):
    """His box scores: a game played on each day (the engine's actuals cache, as flag_cards.last_played reads it)."""
    blob = {"players": {"1": {"name": name, "days": {d: [30.0, 1] for d in days}}}}
    (base / "data").mkdir(exist_ok=True)
    (base / "data" / "player_actuals.json").write_text(json.dumps(blob))


@pytest.fixture(autouse=True)
def _b2b_minimum(monkeypatch):
    """IJ2: the rest flag's card reads absence_rest_entry.b2b_one_in_min_nights (required)."""
    from modules.data_loader import _LEAGUE_CONFIG
    monkeypatch.setitem(_LEAGUE_CONFIG["absence_rest_entry"], "b2b_one_in_min_nights", 6)


@pytest.fixture(autouse=True)
def _actuals(monkeypatch):
    from modules import player_actuals as pa

    def load(base, *, required=True):
        p = Path(base) / "data" / "player_actuals.json"
        return json.loads(p.read_text()) if p.is_file() else None
    monkeypatch.setattr(pa, "load", load)


class Lg(League):
    """AF1's league, keeping each night's fake Worker, so the summary line can be read."""

    def night(self, n, *a, **k):
        seen = []
        real = Worker.__init__

        def init(w, *x, **y):
            real(w, *x, **y)
            seen.append(w)
        self.mp.setattr(Worker, "__init__", init)
        r = super().night(n, *a, **k)
        self.mp.setattr(Worker, "__init__", real)
        r.lines = seen[-1].lines
        return r


def receipt(lg, card, n, *, choice=None, code="K7Q2"):
    """Nick's tap, as the Worker writes it: a draft's line, or a flag-shaped card's choice by its index."""
    text = card["line"] if choice is None else (
        fc.keep_text(card["player"]) if card["choices"][choice].get("keep") else card["choices"][choice]["line"])
    when = at(n)
    return gm_moves.apply_receipt(lg.base, {
        "id": "A" * 22, "code": code, "manager": "Nick", "kind": "injury", "text": text, "confirmed_at": when.isoformat(),
        "card": "draft" if choice is None else "flag", "key": card["key"]}, when)


# =============================================================================
# A. one tap
# =============================================================================

def test_durens_shape_he_played_and_his_entry_says_18_a_remove_card_that_saves(tmp_path, monkeypatch):
    """Jalen Duren, 12-17: played 12-16, Yahoo healthy, entry back 12-18; the card said "Not saveable ... remove the
    entry: `Injury remove: <player>`"."""
    lg = Lg(tmp_path, monkeypatch, entries=[entry("2026-12-18", updated="2026-12-04T06:42:47-08:00")], tag="HEALTHY")
    play(lg.base, "2026-12-16")
    r = lg.night(3, on("2026-12-16"))                                    # 12-17, as the model answered it that night
    (c,) = r.pushed
    assert c["line"] == f"Injury remove: {P}" and c["saveable"] and c["why_not"] is None
    assert c["return_text"] == 'He\'s back: "his words". Remove his entry?' and c["sources"]
    assert pe.parse_title(c["line"]) == {"kind": "injury", "form": "remove", "name": P}
    assert "1 waiting for you" in r.out["line"]
    res = receipt(lg, c, 3.3)
    assert res["verdict"] == "applied" and res["action"] == "remove" and lg.entry() is None
    assert res["cause"] == f"injury removed: {P}"
    assert receipt(lg, c, 3.3)["verdict"] == "already"                   # the same tap twice
    again = receipt(lg, c, 3.4, code="M9XA")                             # another removal, the entry gone: harmless
    assert again["verdict"] == "refused" and "has no injury entry" in again["reason"]
    lg.settle("applied")
    r = lg.night(4)
    assert r.pushed == [] and r.out["line"] == "Injury file up to date as of Fri 12-18, 12:10 AM Pacific"


def test_the_stored_answer_of_an_open_card_becomes_the_remove_card_with_no_new_call(tmp_path, monkeypatch):
    """The card on Nick's page the night AF3 goes live: made by the old code, unsaveable, its next check days away."""
    lg = Lg(tmp_path, monkeypatch, entries=[entry("2026-12-20", updated="2026-12-04T06:42:47-08:00")], tag="HEALTHY")
    lg.night(3, on("2026-12-16"))
    rec = idr.read_record(lg.base)
    d = rec["drafts"][-1]
    d.update(line=None, back=None, why_not="Not saveable: 12/16 is in the past.", return_text="Back Wed 12-16")
    (lg.base / idr.RECORD_REL).write_text(json.dumps(rec))
    r = lg.night(4)
    assert r.calls == [] and [c["line"] for c in r.pushed] == [f"Injury remove: {P}"]


@pytest.mark.parametrize("tag,answer,played,rep,want", [
    ("O", back("2026-12-16"), [], None, "source"),                       # a trusted outlet says so; Yahoo is late
    ("HEALTHY", on("2026-12-16"), [], None, "date"),                     # his day has come and Yahoo has him healthy
    ("O", on("2026-12-16"), [], None, None),                             # VanVleet's: "his next chance is Wednesday"
    ("HEALTHY", UNKNOWN, ["2026-12-16"], None, "played"),                # the box score alone
    ("Q", UNKNOWN, ["2026-12-16"], (P, "Available", "2026-12-18", ""), "played"),
    ("O", UNKNOWN, ["2026-12-13"], None, None),                          # he played, then Yahoo put him out again
    ("HEALTHY", on("2026-12-26"), ["2026-12-16"], None, None),           # the news dates his return to a day to come
    ("HEALTHY", SEASON, ["2026-12-16"], None, None),
    ("HEALTHY", back("2026-12-16"), ["2026-12-16"], (P, "Out", "2026-12-18", INJ), None),    # out again on the report
    ("HEALTHY", back("2026-11-20"), [], None, None),                     # an earlier absence's return
])
def test_back_is_one_definition(tmp_path, monkeypatch, tag, answer, played, rep, want):
    lg = Lg(tmp_path, monkeypatch, entries=[entry("2026-12-18", updated="2026-12-12T06:00:00-08:00")], tag="HEALTHY")
    play(lg.base, *played)
    lg.night(0, tags={P: "HEALTHY"})                                     # ... and Yahoo's tag as it goes
    r = lg.night(3, answer, tags={P: tag}, rep=report(rep) if rep else None)
    d = lg.drafts()[-1]
    assert d.get("back") == want or (want is None and not d.get("back"))
    lines = [c.get("line") for c in r.pushed]
    assert (f"Injury remove: {P}" in lines) is (want is not None)


def test_back_is_read_from_the_prompt_and_checked_like_any_timeline():
    srch = {idr.norm_url(ESPN): {"url": ESPN, "title": "u"}, idr.norm_url(STATZ): {"url": STATZ, "title": "u"}}

    def ck(a):
        return idr.check_answer(a, srch, date(2026, 12, 17), reeval_buffer_days=7, trusted_domains=DRAFTS["trusted_domains"])
    assert (ck(back("2026-12-16"))["kind"], ck(back("2026-12-16"))["date"]) == ("back", "2026-12-16")
    assert ck(ans("back"))["date"] == "2026-12-14"                       # no day given: the source's own
    assert ck(back("2026-12-20"))["kind"] == "date"                      # a day to come is a return date
    assert ck(back("2026-09-01"))["no_source"] and ck({**back("2026-12-16"), "sources": []})["no_source"]
    far = back("2026-12-16")
    far["sources"][0]["url"] = STATZ
    assert ck(far)["no_trusted_source"] and ck(far)["kind"] == "unknown"
    assert '"back": a source says he has ALREADY returned' in idr.RULES and 'are NOT "back"' in idr.RULES


@pytest.mark.parametrize("answer,words", [
    (UNKNOWN, "No return date in the news"),
    (on("2026-12-18"), "Back Fri 12-18"),                                # the same date, and Yahoo has him healthy
    ({**on("2026-12-30"), "sources": [{"n": 1, "title": "t", "outlet": "statz", "date": "2026-12-14", "url": ESPN + "z"}]},
     "No source"),
])
def test_keep_entry_as_is_writes_no_entry_and_records_his_word(tmp_path, monkeypatch, answer, words):
    lg = Lg(tmp_path, monkeypatch, entries=[entry("2026-12-18")], tag="HEALTHY")
    (c,) = lg.night(1, answer).pushed
    assert c["flag_kind"] == "entry-check" and [x["label"] for x in c["choices"]] == ["Keep entry as is", "Remove entry"]
    assert c["news"]["return_text"] == words and c["note"] == "His entry: back Fri 12-18."
    before = (lg.base / "config" / "INJURY_OVERRIDES.json").read_bytes()
    res = receipt(lg, c, 1.3, choice=0)
    assert res["verdict"] == "applied" and res["action"] == "keep" and res["facts_only"]
    assert (lg.base / "config" / "INJURY_OVERRIDES.json").read_bytes() == before
    (k,) = idr.read_record(lg.base)["confirmed"]
    assert (k["player"], k["entry"]["return_date"], k["code"]) == (P, "2026-12-18", "K7Q2")
    assert k["at"] == at(1.3).isoformat(timespec="seconds")
    assert receipt(lg, c, 1.3, choice=0)["verdict"] == "already" and len(idr.read_record(lg.base)["confirmed"]) == 1
    lg.settle("applied")
    r = lg.night(2, answer)                                              # the next night: the line says so, no new card
    assert r.pushed == [] and "1 confirmed by you" in r.lines[-1]["head"]


def test_keep_needs_an_entry_and_remove_on_the_same_card_works(tmp_path, monkeypatch):
    lg = Lg(tmp_path, monkeypatch, entries=[entry("2026-12-18")], tag="HEALTHY")
    (c,) = lg.night(1).pushed
    assert receipt(lg, c, 1.2, choice=1)["verdict"] == "applied" and lg.entry() is None
    res = receipt(lg, c, 1.3, choice=0, code="M9XA")
    assert res["verdict"] == "refused" and "no injury entry now" in res["reason"]
    assert idr.read_record(lg.base)["confirmed"] == []


def test_a_routine_recheck_with_nothing_new_asks_nothing(tmp_path, monkeypatch):
    lg = Lg(tmp_path, monkeypatch, entries=[entry("2026-12-30")])
    r = lg.night(4)
    assert r.calls == [P] and r.pushed == [] and r.out["line"].startswith("Injury file up to date as of")


def test_out_for_the_season_on_a_dated_entry_is_one_tap(tmp_path, monkeypatch):
    lg = Lg(tmp_path, monkeypatch, entries=[entry("2026-12-30")])
    (c,) = lg.night(4, SEASON).pushed
    assert [x["label"] for x in c["choices"]] == ["Out for the season (back Sun 04-11, its last day)", "Keep entry as is",
                                                  "Remove entry"]
    assert receipt(lg, c, 4.3, choice=0)["verdict"] == "applied" and lg.entry()["return_date"] == "2027-04-11"
    lg.settle("applied")
    assert lg.night(8.5, SEASON).pushed == []                            # the entry says so already


def test_no_entry_and_nothing_to_save_is_dismiss(tmp_path, monkeypatch):
    lg = Lg(tmp_path, monkeypatch)
    (c,) = lg.night(0).pushed
    assert c["saveable"] is False and c["why_not"] and "choices" not in c


@pytest.mark.parametrize("a,first", [(back("2026-12-16"), "Remove the entry"),
                                     (SEASON, "Out for the season (back Sun 04-11, its last day)")])
def test_a_flags_card_settles_those_two_first(tmp_path, monkeypatch, a, first):
    lg = flagged(tmp_path, monkeypatch, "2026-12-15")
    c, labels = shown(lg.night(2, a))
    assert labels[0] == first and any(x.get("keep") for x in c["choices"])


def test_every_flag_kind_has_a_choice_even_when_the_checks_refuse_them_all(tmp_path, monkeypatch):
    w = Worker()
    monkeypatch.setattr(gm_issue, "_call", w)
    base = flagged_league(tmp_path)
    monkeypatch.setattr(idr, "precheck", lambda *a, **k: "the file can't be read.")
    out = id2_night(base, Fake(no_date))
    got = cards_of(w.pushed[0])
    kinds = {c["flag_kind"] for c in got.values()}
    assert kinds == {"return-passed", "rest-flag", "rest-review", "rest-ofs"}
    for c in got.values():
        assert [x for x in c["choices"] if x.get("keep")] and "can be saved tonight: the file can't be read." in c["note"]
    assert "5 waiting for you" in out["line"]
    # each Keep quiets its flag (the rest ones too), and one on an injury entry is his confirmation
    for i, (p, c) in enumerate(sorted(got.items())):
        res = gm_moves.apply_receipt(base, {"id": "A" * 22, "code": f"K7Q{'23456'[i]}", "manager": "Nick", "kind": "injury",
                                            "text": fc.keep_text(p), "confirmed_at": "2026-11-11T22:30:00Z", "card": "flag",
                                            "key": c["key"]}, datetime(2026, 11, 11, 14, 30, tzinfo=ZoneInfo("America/Los_Angeles")))
        assert res["verdict"] == "applied", res
    rec = idr.read_record(base)
    assert len(rec["acks"]) == 5 and {k["player"] for k in rec["confirmed"]} == {"Coby White", "Jayson Tatum"}


def test_a_flag_that_gets_no_card_is_named_on_the_line(tmp_path, monkeypatch):
    w = Worker()
    monkeypatch.setattr(gm_issue, "_call", w)
    base = flagged_league(tmp_path)
    real = fc.build
    monkeypatch.setattr(fc, "build", lambda i, ctx: (_ for _ in ()).throw(fc.FlagCardError("x")) if i["player"] == "Alpha Player"
                        else real(i, ctx))
    out = id2_night(base, Fake(no_date))
    assert "1 open flag with no card: Alpha Player." in w.lines[-1]["red"] and "no card: Alpha Player" in out["line"]


GO_ELSEWHERE = re.compile(r"Injury remove:|phone entry|GitHub|\bissue\b|`|overrides\.py", re.I)


def texts(card):
    """Every word a card shows outside its lines (the model's own reason and quote left out: here they're the test's)."""
    out = []
    for k, v in card.items():
        if k in ("line", "key", "flag_key", "sources", "drafted_at", "valid_until", "flag_kind", "subject"):
            continue
        if k == "choices":
            out += [x["label"] for x in v]
        elif isinstance(v, dict):
            out += texts(v)
        elif isinstance(v, list):
            out += [str(x) for x in v]
        elif isinstance(v, str):
            out.append(v)
    return out


@pytest.mark.slow     # 176 combinations: 8-15 s, over the fast tier's 8 s on busy machines (12-18)
def test_no_card_sends_him_somewhere_else(tmp_path, monkeypatch):
    """Every answer x his tag x an entry or none x a passed-date flag, and every flag kind with its lines refused."""
    cards, n = [], 0
    answers = [UNKNOWN, SEASON, on("2026-12-10"), on("2026-12-16"), on("2026-12-18"), on("2026-12-30"), on("2027-06-20"),
               back("2026-12-16"), span(1, 2, "weeks", "2026-12-14"), span(10, 14, "days", "2026-12-14", "reeval"),
               {**on("2026-12-30"), "sources": []}]
    for tag in ("O", "OFS", "HEALTHY"):
        for e in (None, "2026-12-16", "2026-12-18", "2026-12-30", "season"):
            for flag in (False, True) if e == "2026-12-16" and tag == "O" else (False,):
                for a in answers:
                    n += 1
                    d = tmp_path / str(n)
                    if flag:
                        lg = flagged(d, monkeypatch, "2026-12-15")
                    else:
                        es = [] if e is None else [{**entry(None), "return_date": None, "out_weeks": list(range(8, 24))}
                                                   if e == "season" else entry(e)]
                        lg = Lg(d, monkeypatch, entries=es, tag=tag)
                    r = lg.night(2.5, a)
                    cards += [(c, r) for c in r.pushed]
                    assert not GO_ELSEWHERE.search(r.out["line"])
                    for c in r.pushed:                                   # and one tap settles it: a Save, a choice or Dismiss
                        assert c.get("line") or c.get("choices") or c["why_not"]
                        if not c.get("line") and not c.get("choices"):
                            assert e is None, (c, e)                     # Dismiss only where there is no entry
    assert len(cards) > 40
    for c, _r in cards:
        for t in texts(c):
            assert not GO_ELSEWHERE.search(t), t
    w = Worker()
    monkeypatch.setattr(gm_issue, "_call", w)
    for k, refuse in enumerate((None, "12/16 (2026-12-16) is in the past. If he is back, remove the entry: `Injury remove: X`.")):
        if refuse:
            monkeypatch.setattr(idr, "precheck", lambda *a, **k: idr.plain_refusal(refuse))
        id2_night(flagged_league(tmp_path / f"f{k}"), Fake(no_date))
    for c in [d for p in w.pushed for d in p["drafts"]]:
        for t in texts(c):
            assert not GO_ELSEWHERE.search(t), t


def test_the_checks_refusals_keep_what_is_wrong_and_drop_the_errand():
    f = idr.plain_refusal
    assert f("12/16 (2026-12-16) is in the past (today is 2026-12-17, league clock). If he is back, remove the entry: "
             "`Injury remove: <player>`.\n\nAccepted forms: x") == \
        "12/16 (2026-12-16) is in the past (today is 2026-12-17, league clock)."
    assert f("--back 2026-12-17 is not after --out 2026-12-17.") == "2026-12-17 is not after 2026-12-17."
    assert f("X already has an injury entry: change it with 'Injury: X back MM/DD'") == "the engine's checks refused it."


# --- a card he hasn't settled

def test_an_unanswered_card_never_lapses_and_a_cancelled_one_stays_away(tmp_path, monkeypatch):
    """AF1's card for the same news was quiet for good once it expired (its test's "expired" case)."""
    lg = Lg(tmp_path, monkeypatch)
    (c,) = lg.night(0, on("2026-12-28")).pushed
    assert lg.night(1).pushed == []                                      # it waits: 3 days
    r = lg.night(2)                                                      # it would lapse before tomorrow night
    assert r.calls == [] and [x["line"] for x in r.pushed] == [c["line"]] and r.pushed[0]["key"] != c["key"]
    assert "1 waiting for you" in r.out["line"]
    lg.states[r.pushed[0]["key"]] = "expired"                            # ... or did, with nobody looking
    r = lg.night(3, on("2026-12-28"))
    assert r.calls == [P] and [x["line"] for x in r.pushed] == [c["line"]]
    lg.states[r.pushed[0]["key"]] = "cancelled"
    assert all(lg.night(n, on("2026-12-28")).pushed == [] for n in (4, 5, 6, 7))


def test_a_save_that_was_refused_comes_back_and_a_closed_question_closes(tmp_path, monkeypatch):
    lg = Lg(tmp_path, monkeypatch)
    (c,) = lg.night(0, on("2026-12-28")).pushed
    lg.states[c["key"]] = "refused"
    (c2,) = lg.night(1).pushed
    assert c2["line"] == c["line"]
    lg.save("Injury: Alpha Player knee, back 12/30", 1.5)                # he entered it himself
    r = lg.night(2)
    assert r.pushed == [] and r.push[0]["closed"] == [{"key": c2["key"], "why": "No longer needed: he has an entry now."}]
    assert r.out["line"].startswith("Injury file up to date")
    assert lg.drafts()[0]["worker_state"] == "expired"
    assert lg.night(3).push == []                                        # once


def test_a_date_that_passed_while_the_card_waited_is_not_offered(tmp_path, monkeypatch):
    lg = Lg(tmp_path, monkeypatch, cfg=cfg_full(valid_days=7))
    lg.night(0, on("2026-12-16"))
    r = lg.night(2.1, UNKNOWN)                                           # 12-16: "back today" can't be entered
    (c,) = r.pushed
    assert c["line"] is None and c["why_not"] == \
        "The news had him back Wed 12-16 and he's still out, so there is no date to save."
    assert lg.night(3, on("2026-12-26")).calls == [P]                    # its day came: looked at the next night


# =============================================================================
# B. no nightly limit; the time; the caps
# =============================================================================

MANY = [f"Player {a}{b}" for a in "ABCDE" for b in "abcde"][:22]
SECONDS = (16.4, 13.8, 24.4, 12.1, 18.6, 30.2, 15.4, 10.5)              # of data/newsletter_usage.jsonl's 58 checks


def many(tmp_path, monkeypatch, client, *, cfg=None, clock=time.monotonic, names=MANY, n=0):
    base = league(tmp_path, entries=[], rosters={"Nick": names})
    w = Worker()
    monkeypatch.setattr(gm_issue, "_call", w)
    recs = [rec_row({p: "O" for p in names}, {}, at=at(n).isoformat())]
    out = idr.run(base, at(n), run_id="t", client=client, env=ENV, cfg_full=cfg or cfg_full(per_night=60, parallel_checks=2),
                  records=recs, report=report(), clock=clock)
    return base, w, out


def slow_fake(scale, seconds=SECONDS):
    k = iter(range(10 ** 6))
    f = Fake(lambda c: (UNKNOWN, [(ESPN, "u")]))
    send = f.send

    def wait(req):
        time.sleep(seconds[next(k) % len(seconds)] / scale)
        return send(req)
    f.send = wait
    return f


def test_22_due_are_all_checked_inside_the_steps_budget(tmp_path, monkeypatch):
    scale = 400.0
    t0 = time.monotonic()
    base, w, out = many(tmp_path, monkeypatch, slow_fake(scale), clock=lambda: (time.monotonic() - t0) * scale)
    assert out["candidates"] == out["drafted"] == 22 and out["seconds"] < DRAFTS["step_budget_s"]
    assert sum(len(p["drafts"]) for p in w.pushed) == 22 and w.lines[-1]["red"] == []
    assert [d["player"] for d in idr.read_record(base)["drafts"]] == MANY          # the order, whoever came back first
    assert len(ana.UsageLog(base / ana.USAGE_REL).rows()) == 22
    assert "22 checked on schedule \N{MIDDLE DOT} 22 waiting for you \N{MIDDLE DOT} 0 missed" in out["line"]


def test_when_the_time_runs_out_the_rest_are_named_in_red(tmp_path, monkeypatch):
    scale = 400.0
    t0 = time.monotonic()
    _b, w, out = many(tmp_path, monkeypatch, slow_fake(scale, (100.0,)), clock=lambda: (time.monotonic() - t0) * scale)
    n = 22 - out["drafted"]
    assert 5 < n < 22
    (red,) = w.lines[-1]["red"]
    assert red.startswith(f"{n} missed (the step's time ran out): ") and red.endswith(f" and {n - 6} more.")


def test_a_call_that_hangs_never_holds_the_night_back(tmp_path, monkeypatch):
    gate = threading.Event()
    f = Fake(lambda c: (UNKNOWN, [(ESPN, "u")]))
    send = f.send
    f.send = lambda req: (gate.wait(20) if "Player Aa" in json.dumps(req) else None, send(req))[1]
    t0 = time.monotonic()
    _b, w, out = many(tmp_path, monkeypatch, f, clock=lambda: (time.monotonic() - t0) * 400)
    gate.set()
    assert out["drafted"] == 21 and w.lines[-1]["red"] == ["1 missed (no answer in time): Player Aa."]


def test_a_failed_call_is_tried_once_more_and_then_named(tmp_path, monkeypatch):
    bad = {"Player Aa": 1, "Player Ab": 9}
    f = Fake(lambda c: (UNKNOWN, [(ESPN, "u")]))
    send, lock = f.send, threading.Lock()

    def flaky(req):
        with lock:
            for p in bad:
                if p in json.dumps(req) and bad[p]:
                    bad[p] -= 1
                    raise ana.ApiError("the API refused the request: rate_limit_error (HTTP 429)")
        return send(req)
    f.send = flaky
    _b, w, out = many(tmp_path, monkeypatch, f)
    assert out["drafted"] == 21 and w.lines[-1]["red"] == ["1 missed (the call failed): Player Ab."]
    assert bad["Player Ab"] == 7                                         # twice, not more


@pytest.mark.parametrize("which", ["drafts", "newsletter"])
def test_the_cap_mid_night_names_the_rest_and_is_never_passed(tmp_path, monkeypatch, which):
    """The caps, with two calls at a time: each call in flight holds its worst case."""
    cfg = cfg_full(per_night=60, parallel_checks=2, monthly_cap_usd=1.0 if which == "drafts" else 500.0)   # Sonnet 5.5 prices (12-17); was 3.0 on Fable
    if which == "newsletter":
        cfg["newsletter"] = copy.deepcopy(cfg["newsletter"])
        cfg["newsletter"]["drafting"]["monthly_cap_usd"] = 1.0
    base, w, out = many(tmp_path, monkeypatch, slow_fake(2000.0), cfg=cfg)
    spent = sum(r["usd"] for r in ana.UsageLog(base / ana.USAGE_REL).rows())
    assert 0.5 < spent <= 1.0 and 0 < out["drafted"] < 22
    n = 22 - out["drafted"]
    (red,) = w.lines[-1]["red"]
    assert red.startswith(f"{n} missed (the monthly cap is reached): Player ") and "monthly cap" in out["line"]


def test_the_config_has_no_nightly_limit_and_the_step_fits_its_workflow():
    c = idr.config()
    assert c["monthly_cap_usd"] == 110.0 and c["per_night"] >= 50 and c["parallel_checks"] == 2
    yml = (ROOT / "deploy" / "state-repo" / ".github" / "workflows" / "run.yml").read_text(encoding="utf-8")
    step = yml.split("id: injury-drafts", 1)[1].split("run: |", 1)[0]
    minutes = int(re.search(r"timeout-minutes: (\d+)", step).group(1))
    assert c["step_budget_s"] + idr.CALL_GRACE_S + 60 <= minutes * 60
    for bad in (0, 5, True, "2"):
        with pytest.raises(idr.InjuryDraftsConfigError, match="parallel_checks"):
            idr.config(cfg_full(parallel_checks=bad))


# =============================================================================
# the untrusted entries, once (3.5)
# =============================================================================

def saved_from(lg, url, date_):
    """An entry saved before AF2, on a date cited from `url`."""
    rec = idr.read_record(lg.base)
    d = rec["drafts"][-1]
    d["checked"]["cited"] = url
    d["checked"].pop("no_trusted_source", None)
    (lg.base / idr.RECORD_REL).write_text(json.dumps(rec))
    assert d["checked"]["date"] == date_


def test_an_entry_from_an_untrusted_outlet_is_due_tonight_once(tmp_path, monkeypatch):
    for k, (url, calls) in enumerate([(STATZ, [P]), (ESPN, [])]):
        lg = Lg(tmp_path / str(k), monkeypatch)
        (c,) = lg.night(0, on("2026-12-24")).pushed
        lg.save(c["line"], 0.2)
        saved_from(lg, url, "2026-12-24")
        r = lg.night(1)                                                  # the entry's own schedule says 12-18
        assert r.calls == calls
        if calls:
            assert lg.drafts()[-1]["rule"] == "untrusted"
            assert [x["label"] for x in r.pushed[0]["choices"]] == ["Keep entry as is", "Remove entry"]
            assert "isn't on the trusted list" in r.pushed[0]["why"]
            assert lg.night(2).calls == []                               # looked at under the rule: its schedule again
    lg = Lg(tmp_path / "ok", monkeypatch)
    (c,) = lg.night(0, on("2026-12-24")).pushed
    lg.save(c["line"], 0.2)
    saved_from(lg, STATZ, "2026-12-24")
    r = lg.night(1, on("2026-12-24"))                                    # a trusted outlet gives the same date: nothing to ask
    assert r.calls == [P] and r.pushed == []


def test_vanvleets_shape_the_date_passed_and_the_outlet_was_talkbasket(tmp_path, monkeypatch):
    lg = Lg(tmp_path, monkeypatch)
    (c,) = lg.night(0, on("2026-12-16")).pushed
    lg.save(c["line"], 0.2)
    saved_from(lg, "https://www.talkbasket.net/x", "2026-12-16")
    r = lg.night(3)
    assert r.calls == [P] and lg.drafts()[-1]["rule"] == "untrusted"


# =============================================================================
# C. coverage and the line
# =============================================================================

def test_a_free_agent_out_with_nothing_in_the_record_is_missed_then_checked_that_night(tmp_path, monkeypatch):
    """An O after a late scratch (TO1): no trigger takes him, and nothing said so on any line."""
    lg = Lg(tmp_path, monkeypatch, tag="HEALTHY")
    un = {"Derrick White": {"since": "2026-12-14", "scratch": "2026-12-13", "priced_as": "Q", "yahoo": "O"}}
    recs = [rec_row({P: "HEALTHY", "Jayson Tatum": "HEALTHY"}, {"Derrick White": "O"}, at=at(0).isoformat(), unconfirmed=un)]
    fx = idr.facts(lg.base, at(0), records=recs, report=report(), cfg_full=lg.cfg)
    cov = idr.coverage(fx, idr.read_record(lg.base), idr.config(lg.cfg), at(0))
    assert [m["player"] for m in cov["missed"]] == ["Derrick White"] and cov["covered"] == {}
    w = Worker()
    monkeypatch.setattr(gm_issue, "_call", w)
    fake = Fake(lambda c: (UNKNOWN, [(ESPN, "u")]))

    def run(env=ENV, n=0):
        return idr.run(lg.base, at(n), run_id="x", client=fake, env=env, cfg_full=lg.cfg, records=recs, report=report())
    out = run({k: v for k, v in ENV.items() if "ANTHROPIC" not in k})    # no key: he stays missed, in red, named
    assert w.lines[-1]["red"] == ["1 missed (the news key is missing): Derrick White."] and "1 missed" in out["line"]
    out = run(n=0.01)                                                    # checked that night: covered, the line is clear
    assert len(fake.requests) == 1 and w.lines[-1]["red"] == [] and out["coverage"]["missed"] == []
    assert out["coverage"]["before"] == 1 and idr.read_record(lg.base)["drafts"][-1]["rule"] == "missed"


def test_covered_by_an_entry_a_card_a_recheck_or_a_ruling(tmp_path, monkeypatch):
    lg = Lg(tmp_path, monkeypatch, entries=[entry("2026-12-30", name="Derrick White")])
    cov = lg.night(0, fas={"Derrick White": "O", "Nikola Jokic": "Q"}).out["coverage"]
    assert cov["covered"] == {"entry": 1, "card": 1} and cov["missed"] == []       # Q stays out (Nick 12-16)
    lg.settle("cancelled")
    assert lg.night(0.5).out["coverage"]["covered"] == {"entry": 1, "re-check": 1}
    blob = json.loads((lg.base / "config" / "INJURY_OVERRIDES.json").read_text())
    blob["plays"] = [{"player_name": P, "nba_team": "AAA", "plays_from": "2026-12-14", "tag_at_entry": "O", "set_at": "x",
                      "set_by": "x"}]
    (lg.base / "config" / "INJURY_OVERRIDES.json").write_text(json.dumps(blob))
    assert lg.night(1).out["coverage"]["covered"] == {"entry": 1, "ruled": 1}


def test_a_rostered_player_yahoos_tags_dont_list_is_missed(tmp_path, monkeypatch):
    lg = Lg(tmp_path, monkeypatch, tag="HEALTHY")
    (lg.base / "config" / "ROSTERS.json").write_text(json.dumps({"rosters": {"Nick": [P, "Coby White"],
                                                                              "Hayden": ["Jayson Tatum"]}}))
    r = lg.night(0)
    assert r.lines[-1]["red"] == ["1 missed (Yahoo's tags don't list him): Coby White."]


def test_the_lines_words_in_each_state(tmp_path, monkeypatch):
    now = datetime(2026, 12, 17, 0, 14, tzinfo=ZoneInfo("America/Los_Angeles"))
    s = idr.summary(now, entries=41, followed=38, unchecked=[], missed=[])
    assert idr.summary_text(s, 0) == "Injury file up to date as of Thu 12-17, 12:14 AM Pacific"
    dot = " \N{MIDDLE DOT} "
    assert idr.summary_text(s, 3) == dot.join(("Injury file: 41 entries", "38 checked on schedule", "3 waiting for you",
                                               "0 missed"))
    names = [f"N{i}" for i in range(8)]
    s = idr.summary(now, entries=41, followed=38, unchecked=[(n, "the monthly cap is reached") for n in names],
                    missed=[("M", "no entry, card or check")], unfollowed=["U"])
    assert s["red"] == ["1 missed (no entry, card or check): M.",
                        "8 not checked as scheduled (the monthly cap is reached): N0, N1, N2, N3, N4, N5 and 2 more."]
    assert "29 checked on schedule" in s["head"] and s["tail"] == "1 missed" and "U" in s["note"]
    assert s["clear"] not in idr.summary_text(s, 0)                      # never "up to date" with anything in red


def test_what_the_engine_couldnt_read_is_said(tmp_path, monkeypatch):
    lg = Lg(tmp_path, monkeypatch, tag="HEALTHY")
    w = Worker()
    monkeypatch.setattr(gm_issue, "_call", w)
    t = rec_row({P: "HEALTHY", "Jayson Tatum": "HEALTHY"}, {}, at=at(0).isoformat())
    del t["tags"]["free_agents"]
    idr.run(lg.base, at(0), run_id="x", client=Fake(no_date), env=ENV, cfg_full=lg.cfg, records=[t])    # no report read
    assert w.lines[-1]["red"] == ["The free agents weren't read.", "The NBA injury report wasn't read."]


def test_the_cards_that_couldnt_be_sent_turn_the_line_red_and_big_nights_go_in_parts(tmp_path, monkeypatch):
    class Half(Worker):
        def __call__(self, method, url, token, path, body=None, timeout=30.0):
            if method == "POST" and len(self.pushed) == 1 and body["drafts"][0].get("card") != "summary":
                raise gm_issue.JobError("the Worker answered 503")
            return super().__call__(method, url, token, path, body, timeout)
    names = [f"Player {a}{b}" for a in "ABCDEFG" for b in "abcde"]       # 35
    real = Worker
    import test_af3_airtight as me
    monkeypatch.setattr(me, "Worker", Half)
    base, w, _out = many(tmp_path, monkeypatch, Fake(lambda c: (UNKNOWN, [(ESPN, "u")])), names=names)
    assert [len(p["drafts"]) for p in w.pushed] == [idr.PUSH_MAX] and w.lines[-1]["red"] == ["5 cards couldn't be sent."]
    monkeypatch.setattr(me, "Worker", real)
    w = real(states=[{"key": d["key"], "state": "checked", "code": None, "reason": None}
                     for d in idr.read_record(base)["drafts"] if d["pushed"]])
    monkeypatch.setattr(gm_issue, "_call", w)
    out = idr.run(base, at(0.5), run_id="t2", client=Fake(lambda c: (UNKNOWN, [])), env=ENV, cfg_full=cfg_full(per_night=60),
                  records=[rec_row({p: "O" for p in names}, {}, at=at(0).isoformat())], report=report())
    assert out["drafted"] == 0 and [len(p["drafts"]) for p in w.pushed] == [5]
    assert "35 waiting for you" in out["line"] and w.lines[-1]["red"] == []


def test_one_definition_each():
    src = (ROOT / "modules" / "injury_drafts.py").read_text(encoding="utf-8")
    for f in ("is_back", "check_due", "coverage", "open_cards", "settle", "summary_text", "rests_on_untrusted"):
        assert src.count(f"def {f}(") == 1
    assert src.isascii() and "LEAGUE_LORE" not in src
    js = (ROOT / "deploy" / "gm-worker" / "public" / "drafts.js").read_text(encoding="utf-8")
    assert "waiting for you" in js and "checked on schedule" in js.split("export function fileLineView")[0]   # its comment only
    assert "checked on schedule" not in js.split("export function fileLineView")[1]
    assert idr.NO_LONGER == fc.NO_LONGER


# =============================================================================
# D. real state, read only
# =============================================================================

@pytest.mark.slow
def test_real_state_coverage_counts(capsys):
    from modules.league_clock import league_now
    before = {p: (ROOT / p).read_bytes() for p in ("config/INJURY_OVERRIDES.json", "output/injury_drafts.json",
                                                   "data/newsletter_usage.jsonl")}
    now = league_now()
    out = idr.run(ROOT, now, run_id="x", dry_run=True)
    cov = out["coverage"]
    with capsys.disabled():
        print(f"\ndue {out['candidates']}, held back {out['blocked']}; covered {cov['covered']}, missed {len(cov['missed'])}")
    assert sum(cov["covered"].values()) > 0
    assert before == {p: (ROOT / p).read_bytes() for p in before}
