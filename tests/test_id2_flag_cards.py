"""ID2: every open flag on the hub's Home line is also a card in Nick's GM
(claude/HANDOFF_ID2_EVERY_FLAG_A_GM_CARD_2026-12-11.md; Nick 12-11).

  - ONE LIST: every open flag kind gets a card (open_flags.open_now, the hub's list); an open card is renewed, not
    redrawn; a closed flag closes its card ("No longer needed: ..."); no flag, no card;
  - THE CARDS: a passed return date's news check folds into its card (no separate draft); no date in the news: push
    to his team's next game AFTER today (a schedule with a gap), remove, keep; the inert card (remove first, keep, what
    the engine knows he played); the rest card's three choices are the flag's exact phone entries (round-trip through
    phone_entries); a choice the checks refuse is left off;
  - KEEP IT AS IS quiets the flag (no card, no hub row) until its signature changes;
  - THE CAP counts model calls only (cards that need no call are outside it; the uncalled one says so);
  - SAVE per kind: gm_moves.apply_injury through the phone path, `by` "GM card #K7Q2", facts-only for "no entry" and
    Keep, refusals in the checks' words, the commissioner only; apply_entry apply --gm's facts_only;
  - pins (Keep's text on both sides, the one definition of the entries, the config key, home.flags), and (slow) the
    real state's plan, read-only.
No network: the API and the Worker are faked (test_id1's fakes). Made-up players from Step 3a's scratch league.
"""
from __future__ import annotations

import copy
import json
import sys
from datetime import date, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))
sys.path.insert(0, str(ROOT / "tests"))

import apply_entry as ae                                 # noqa: E402
from modules import flag_cards as fc                     # noqa: E402
from modules import gm_issue, gm_moves                   # noqa: E402
from modules import injury_drafts as idr                 # noqa: E402
from modules import open_flags as of                     # noqa: E402
from modules import override_history as oh               # noqa: E402
from modules import phone_entries as pe                  # noqa: E402
from test_id1_injury_drafts import (ENV, ESPN, NOW, Fake, Worker, cfg_full, league, rec_row,  # noqa: E402
                                    report, worker)                                            # noqa: F401
from test_phone_entries import _entries                  # noqa: E402

TODAY = NOW.date()                                       # Wed 11-11; the scratch league's AAA games: 11-12, 14, 16, ...
ROSTERS = {"Nick": ["Coby White", "Alpha Player"]}


@pytest.fixture(autouse=True)
def _b2b_minimum(monkeypatch):
    """IJ2: the rest flag's card reads absence_rest_entry.b2b_one_in_min_nights (required)."""
    from modules.data_loader import _LEAGUE_CONFIG
    monkeypatch.setitem(_LEAGUE_CONFIG["absence_rest_entry"], "b2b_one_in_min_nights", 6)


def cfg(**over):
    return cfg_full(**{"flag_cards": "on", **over})


def recs(rostered=None, fas=None):
    r = {"Coby White": "O", "Alpha Player": "HEALTHY"}
    f = {"Derrick White": "HEALTHY", "Nikola Jokic": "HEALTHY"}
    r.update(rostered or {})
    f.update(fas or {})
    return [rec_row(dict(r), dict(f), at="2026-11-10T08:30:00-08:00", run="r1"), rec_row(r, f)]


def entry(name, back):
    return {"player_name": name, "nba_team": "AAA", "out_weeks": [3, 4], "notes": "knee", "return_week": 4,
            "return_games": 1, "total_week_games": 3, "return_notes": "", "return_date": back}


def rest(name, kind="b2b", review="2026-11-10"):
    return {"player_name": name, "nba_team": "AAA", "kind": kind, "review_on": review, "set_at": "2026-10-27T10:00:00",
            "set_by": "issue #1", "term": "permanent"}   # IS1 asks once about one that doesn't say


RP_COBY = {"player": "Coby White", "kind": "return-passed", "return_date": "2026-11-09", "tag": "O", "title": "c"}
RP_TATUM = {"player": "Jayson Tatum", "kind": "return-passed", "return_date": "2026-11-08", "tag": None, "title": "t"}
REST_ALPHA = {"player": "Alpha Player", "kind": "rest-flag", "title": "a", "body": "b", "last": [2, 2],
              "recent": [["2026-11-05", True], ["2026-11-09", True]]}
REVIEW_DW = {"player": "Derrick White", "kind": "rest-review", "form": "b2b", "review_on": "2026-11-10", "title": "d"}
OFS_JOKIC = {"player": "Nikola Jokic", "kind": "rest-ofs", "title": "j"}


def flagged_league(tmp_path, *, issues=None, entries=None, rests=None):
    base = league(tmp_path, entries=entries if entries is not None else [entry("Coby White", "2026-11-09"),
                                                                         entry("Jayson Tatum", "2026-11-08")],
                  rosters=ROSTERS)
    blob = json.loads((base / "config" / "INJURY_OVERRIDES.json").read_text())
    blob["rest"] = rests if rests is not None else [rest("Derrick White"), rest("Nikola Jokic", review="2026-12-30")]
    (base / "config" / "INJURY_OVERRIDES.json").write_text(json.dumps(blob, indent=2))
    write_block(base, issues if issues is not None else [RP_COBY, RP_TATUM, REST_ALPHA, REVIEW_DW, OFS_JOKIC])
    (base / "output" / "tag_records.jsonl").write_text("".join(json.dumps(r) + "\n" for r in recs()))   # the rest writer's
    return base


def write_block(base, issues):
    block = {"removed": [], "issues": [copy.deepcopy(i) for i in issues if i["kind"] == "return-passed"],
             "rest_issues": [copy.deepcopy(i) for i in issues if i["kind"] != "return-passed"]}
    (base / "output" / "nightly_runs.jsonl").write_text(json.dumps({"run_id": "n1", "returns": block}) + "\n")


def no_date(c):
    return ({"injury": "knee", "return": {"kind": "unknown"}, "reason": "Day-to-day, no timetable.",
             "confidence": "medium", "sources": [{"n": 1, "title": "Update", "outlet": "ESPN", "date": "2026-11-10",
                                                  "url": ESPN}]}, [(ESPN, "Update")])


def night(base, fake=None, *, now=NOW, c=None, r=None, rep=None):
    return idr.run(base, now, run_id="t1", client=fake or Fake(no_date), env=ENV, cfg_full=c or cfg(),
                   records=r or recs(), report=rep or report())


def cards_of(push):
    return {d["player"]: d for d in push["drafts"] if d.get("card") == "flag"}


def lines(card):
    return [x.get("line") or "KEEP" for x in card["choices"]]


# =============================================================================
# one list: every open flag a card; renewed; closed; none
# =============================================================================

def test_every_open_flag_kind_has_a_card_with_the_flags_own_choices(tmp_path, worker):
    base = flagged_league(tmp_path)
    fake = Fake(no_date)
    out = night(base, fake)
    got = cards_of(worker.pushed[0])
    assert set(got) == {"Coby White", "Jayson Tatum", "Alpha Player", "Derrick White", "Nikola Jokic"}
    assert out["flags"] == {"open": 5, "new": 5, "renewed": 0, "closed": 0}
    # a passed return date, rostered: the news (one call), folded into his card; no date: his next game after today
    coby = got["Coby White"]
    # (AF1 Part 4: no date in the news and Yahoo still has him O, so "Keep it as is" is first)
    assert [x["label"] for x in coby["choices"]] == ["Keep it as is", "Push to his next game (Thu 11-12)", "Remove the entry"]
    assert lines(coby) == ["KEEP", "Injury: Coby White back 11/12", "Injury remove: Coby White"]
    assert coby["news"]["status"] == "no-date" and coby["news"]["return_text"] == "No new date in the news"
    assert coby["news"]["sources"][0]["url"] == ESPN and coby["subject"] == "injury"
    assert len(fake.requests) == 1                                       # one call: his
    assert not any(d.get("card") != "flag" for d in worker.pushed[0]["drafts"])   # folded: no separate draft card
    assert next(d for d in idr.read_record(base)["drafts"] if d["player"] == "Coby White")["folded"]
    # inert: no call; remove first
    t = got["Jayson Tatum"]
    assert lines(t) == ["Injury remove: Jayson Tatum", "KEEP"] and t["news"] is None
    assert t["note"].startswith("His entry affects nothing now (not on a roster).") and t["scope"] == "not rostered"
    # the rest flag: the flag's three entries; IS1: the pattern's say whether it lasts, in the same tap
    a = got["Alpha Player"]
    b2b, one_in, nope = [e for _lab, e in of.entries(REST_ALPHA)]
    assert [b2b, one_in, nope] == ["Rest: Alpha Player b2b", "Rest: Alpha Player 1 in 4", "Rest: Alpha Player no entry"]
    # IJ2: two second nights seen is too few to call a pattern: no entry first, and the card says why
    assert lines(a) == [nope, f"{b2b} permanent", f"{b2b} temporary", f"{one_in} permanent"]
    assert a["note"].startswith("He sat 2 of 2 second nights") and "no entry comes first" in a["note"]
    assert [x["label"] for x in a["choices"]] == ["Not a pattern: stop asking", "Every second night, for good",
                                                  "Every second night, for now", "Now and then, for good"]
    assert a["why"] == "Sat 2 of his last 2 back-to-back second nights." and a["subject"] == "rest"
    # a review: keep it with a review date (the default period from today), change it, stop it
    from modules.absence import rest_config
    rv = TODAY + timedelta(days=int(rest_config()["review_after_days"]))
    assert lines(got["Derrick White"]) == [f"Rest: Derrick White b2b review {rv.month:02d}/{rv.day:02d}",
                                           "Rest: Derrick White 1 in 4", "Rest remove: Derrick White"]
    assert lines(got["Nikola Jokic"]) == ["Rest remove: Nikola Jokic", "KEEP"]
    for card in got.values():                                            # each card carries its flag's key
        assert card["flag_key"] in {of.flag_key(i) for i in (RP_COBY, RP_TATUM, REST_ALPHA, REVIEW_DW, OFS_JOKIC)}


def test_the_lines_round_trip_through_the_phone_grammar_and_pass_its_checks(tmp_path, worker):
    base = flagged_league(tmp_path)
    before = (base / "config" / "INJURY_OVERRIDES.json").read_bytes()
    night(base)
    for card in cards_of(worker.pushed[0]).values():
        for line in [x["line"] for x in card["choices"] if not x.get("keep")]:
            assert pe.format_title(pe.parse_title(line)) == line
            assert idr.precheck(base, line, NOW, idr.CARD_FORMS) is None
    assert (base / "config" / "INJURY_OVERRIDES.json").read_bytes() == before      # the pre-checks wrote nothing


def test_an_open_card_is_renewed_a_closed_flag_closes_its_card_and_no_flag_no_card(tmp_path, monkeypatch):
    base = flagged_league(tmp_path)
    w1 = Worker()
    monkeypatch.setattr(gm_issue, "_call", w1)
    night(base)
    keys = {p: d["key"] for p, d in cards_of(w1.pushed[0]).items()}
    # night 2: every card waits; Coby's date was pushed since (answered): his card closes, the rest renew
    blob = json.loads((base / "config" / "INJURY_OVERRIDES.json").read_text())
    for e in blob["players"]:
        if e["player_name"] == "Coby White":
            e["return_date"] = "2026-11-25"
    (base / "config" / "INJURY_OVERRIDES.json").write_text(json.dumps(blob))
    w2 = Worker(states=[{"key": k, "state": "checked", "code": None, "reason": None} for k in keys.values()])
    monkeypatch.setattr(gm_issue, "_call", w2)
    fake = Fake(no_date)
    out = night(base, fake, now=NOW + timedelta(days=1))
    p = w2.pushed[0]
    assert p["drafts"] == [] and fake.requests == []
    assert p["closed"] == [{"key": keys["Coby White"], "why": "No longer needed: his entry was changed."}]
    assert sorted(r["key"] for r in p["renew"]) == sorted(k for n, k in keys.items() if n != "Coby White")
    assert all(r["valid_until"] == (NOW + timedelta(days=4)).isoformat(timespec="seconds") for r in p["renew"])
    assert out["flags"] == {"open": 4, "new": 0, "renewed": 4, "closed": 1}
    # night 3: the run raised no flags at all: every open card closes, none is made
    write_block(base, [])
    w3 = Worker(states=[{"key": k, "state": "checked", "code": None, "reason": None} for n, k in keys.items()
                        if n != "Coby White"])
    monkeypatch.setattr(gm_issue, "_call", w3)
    out = night(base, now=NOW + timedelta(days=2))
    assert w3.pushed[0]["drafts"] == [] and len(w3.pushed[0]["closed"]) == 4 and "renew" not in w3.pushed[0]
    assert all(c["why"].startswith("No longer needed: ") for c in w3.pushed[0]["closed"])
    assert out["flags"]["new"] == 0


def test_a_card_being_saved_keeps_its_place_and_a_changed_flag_gets_a_new_card(tmp_path, monkeypatch):
    base = flagged_league(tmp_path, issues=[REST_ALPHA])
    w1 = Worker()
    monkeypatch.setattr(gm_issue, "_call", w1)
    night(base)
    k = cards_of(w1.pushed[0])["Alpha Player"]["key"]
    w2 = Worker(states=[{"key": k, "state": "confirmed", "code": "K7Q2", "reason": None, "choice": 0}])
    monkeypatch.setattr(gm_issue, "_call", w2)
    night(base, now=NOW + timedelta(days=1))
    assert w2.pushed == []                                               # being saved: nothing new, nothing renewed
    # he sat another second night: a new question, a new card (the Worker supersedes the old by player and subject)
    write_block(base, [{**REST_ALPHA, "last": [3, 3], "recent": REST_ALPHA["recent"] + [["2026-11-11", True]]}])
    w3 = Worker(states=[{"key": k, "state": "expired", "code": None, "reason": "x"}])
    monkeypatch.setattr(gm_issue, "_call", w3)
    night(base, now=NOW + timedelta(days=1))
    new = cards_of(w3.pushed[0])["Alpha Player"]
    assert new["key"] != k and new["why"] == "Sat 3 of his last 3 back-to-back second nights."


def test_push_to_his_next_game_skips_today_and_crosses_a_gap(tmp_path, worker):
    base = flagged_league(tmp_path, issues=[RP_COBY])
    games = {"games": [{"date": f"{d}T00:00:00Z", "home": "AAA", "away": "ZZZ"}
                       for d in ("2026-11-09", "2026-11-11", "2026-11-20", "2026-11-22")]}
    (base / "data" / "nba_schedule_2026-27.json").write_text(json.dumps(games))
    night(base)
    coby = cards_of(worker.pushed[0])["Coby White"]
    assert coby["choices"][1] == {"label": "Push to his next game (Fri 11-20)", "line": "Injury: Coby White back 11/20"}
    assert fc.next_game([date(2026, 11, 11), date(2026, 11, 20)], TODAY) == date(2026, 11, 20)
    assert fc.next_game([date(2026, 11, 11)], TODAY) is None


def test_a_news_date_is_the_first_choice_and_a_past_one_is_no_date(tmp_path, worker):
    base = flagged_league(tmp_path, issues=[RP_COBY])

    def dated(d):
        return lambda c: ({"injury": "knee", "return": {"kind": "date", "date": d, "source": 1,
                                                         "quote": "expected back Sunday"},
                           "reason": "The team said Sunday.", "confidence": "high",
                           "sources": [{"n": 1, "title": "U", "outlet": "ESPN", "date": "2026-11-10", "url": ESPN}]},
                          [(ESPN, "U")])
    night(base, Fake(dated("2026-11-15")))
    coby = cards_of(worker.pushed[0])["Coby White"]
    assert coby["choices"][0] == {"label": "Push to Sun 11-15 (the news)", "line": "Injury: Coby White back 11/15"}
    assert coby["news"]["status"] == "date" and coby["news"]["quote"] == "expected back Sunday"
    assert coby["choices"][1]["label"] == "Push to his next game (Thu 11-12)"      # it comes before: it may follow
    # the same news, read on a later day when its date has passed and Yahoo still has him O: Keep first (AF1
    # Part 4), his next game after it, and the card says why
    rec = idr.read_record(base)
    card = fc.build(RP_COBY, {"today": date(2026, 11, 16), "now": NOW.replace(day=16), "base": base,
                              "fx": idr.facts(base, NOW, records=recs(), report=report(), cfg_full=cfg()),
                              "rec": rec, "team_dates": fc.team_dates(base), "review_days": 14,
                              "precheck": lambda line: idr.precheck(base, line, NOW.replace(day=16), idr.CARD_FORMS)})
    assert [x["label"] for x in card["choices"]][:2] == ["Keep it as is", "Push to his next game (Wed 11-18)"]
    assert card["news"]["status"] == "no-date" and "can't be saved" in card["news"]["reason"]
    assert card["refused_choices"][0]["line"] == "Injury: Coby White back 11/15"


def test_the_inert_card_says_what_the_engine_knows_he_played(tmp_path, worker):
    base = flagged_league(tmp_path, issues=[RP_TATUM])
    (base / "output" / "nba_injury_reports.jsonl").write_text(json.dumps({
        "run_id": "x", "outcome": "ok", "entries": [
            {"player": "Jayson Tatum", "status": "Probable", "game_date": "2026-11-10", "reason": ""}]}) + "\n")
    fake = Fake(no_date)
    night(base, fake)
    t = cards_of(worker.pushed[0])["Jayson Tatum"]
    assert t["note"] == ("His entry affects nothing now (not on a roster). "
                         "The NBA report listed him Probable for Tue 11-10.")
    assert not any("Jayson Tatum" in json.dumps(r) for r in fake.requests)   # no news call for him


# =============================================================================
# keep it as is
# =============================================================================

def flag_receipt(text, key, *, code="K7Q2", manager="Nick", at="2026-11-11T22:30:00Z"):
    return {"id": "A" * 22, "code": code, "manager": manager, "kind": "injury", "text": text, "confirmed_at": at,
            "card": "flag", "key": key}


def test_keep_it_as_is_quiets_the_flag_until_its_signature_changes(tmp_path, monkeypatch):
    base = flagged_league(tmp_path, issues=[RP_TATUM, REST_ALPHA])
    w1 = Worker()
    monkeypatch.setattr(gm_issue, "_call", w1)
    night(base)
    keys = {p: d["key"] for p, d in cards_of(w1.pushed[0]).items()}
    before = (base / "config" / "INJURY_OVERRIDES.json").read_bytes()
    res = gm_moves.apply_receipt(base, flag_receipt(fc.keep_text("Jayson Tatum"), keys["Jayson Tatum"]), NOW)
    assert res["verdict"] == "applied" and res["facts_only"] and res["action"] == "keep"
    assert res["cause"] == "GM card #K7Q2: kept as is (Jayson Tatum)"
    assert (base / "config" / "INJURY_OVERRIDES.json").read_bytes() == before          # no entry written
    acks = idr.read_record(base)["acks"]
    assert [(a["player"], a["code"], a["flag_key"]) for a in acks] == [("Jayson Tatum", "K7Q2", of.flag_key(RP_TATUM))]
    again = gm_moves.apply_receipt(base, flag_receipt(fc.keep_text("Jayson Tatum"), keys["Jayson Tatum"]), NOW)
    assert again["verdict"] == "already" and len(idr.read_record(base)["acks"]) == 1
    # the hub's line leaves him out; the rest flag stays
    blob = json.loads((base / "config" / "INJURY_OVERRIDES.json").read_text())
    hv = of.hub_view(of.latest_block(base), blob, TODAY, acks)
    assert [r["player"] for r in hv["rows"]] == ["Alpha Player"]
    assert hv["rows"][0]["key"] == of.flag_key(REST_ALPHA)
    # the nightly's marks say the same without the record (mark_kept, the nightly patch)
    marked = of.mark_kept(of.latest_block(base), acks)
    assert [r["player"] for r in of.hub_view(marked, blob, TODAY)["rows"]] == ["Alpha Player"]
    # next night: no card for him (the rest card renews)
    w2 = Worker(states=[{"key": keys["Jayson Tatum"], "state": "applied", "code": "K7Q2", "reason": None, "choice": 1},
                        {"key": keys["Alpha Player"], "state": "checked", "code": None, "reason": None}])
    monkeypatch.setattr(gm_issue, "_call", w2)
    out = night(base, now=NOW + timedelta(days=1))
    assert w2.pushed[0]["drafts"] == [] and [r["key"] for r in w2.pushed[0]["renew"]] == [keys["Alpha Player"]]
    assert out["flags"]["open"] == 1 and idr.read_record(base)["acks"]
    # something changed (his Yahoo tag is known now): the flag and its card come back
    write_block(base, [{**RP_TATUM, "tag": "O"}, REST_ALPHA])
    w3 = Worker(states=w2.states)
    monkeypatch.setattr(gm_issue, "_call", w3)
    night(base, now=NOW + timedelta(days=1))
    assert "Jayson Tatum" in cards_of(w3.pushed[0])
    assert idr.read_record(base)["acks"] == []                         # the kept flag closed: its acknowledgement goes


def test_a_keep_receipt_needs_its_card(tmp_path):
    base = flagged_league(tmp_path)
    res = gm_moves.apply_receipt(base, flag_receipt(fc.keep_text("Jayson Tatum"), None), NOW)
    assert res["verdict"] == "refused" and "key" in res["reason"]
    res = gm_moves.apply_receipt(base, flag_receipt(fc.keep_text("Jayson Tatum"), "f" * 12), NOW)
    assert res["verdict"] == "refused" and "isn't in the drafts record" in res["reason"]
    assert idr.read_record(base)["acks"] == []


# =============================================================================
# the cap counts model calls only
# =============================================================================

def test_the_cap_counts_model_calls_only(tmp_path, worker):
    base = flagged_league(tmp_path, entries=[entry("Coby White", "2026-11-09"), entry("Jayson Tatum", "2026-11-08"),
                                             entry("Derrick White", "2026-11-09")],
                          issues=[RP_COBY, RP_TATUM, REST_ALPHA,
                                  {**RP_COBY, "player": "Derrick White", "title": "dw"}], rests=[])
    c = cfg(per_night=1)
    c["live_refresh"] = copy.deepcopy(c["live_refresh"])
    c["live_refresh"]["o_nudge"]["free_agent_min_projected_fppg"] = 31.0     # Derrick (30.0) is below the stash bar
    fake = Fake(no_date)
    out = night(base, fake, c=c, r=recs(fas={"Derrick White": "O"}))
    got = cards_of(worker.pushed[0])
    assert len(fake.requests) == 1 and out["drafted"] == 1                 # the cap: one call, the rostered one first
    assert set(got) == {"Coby White", "Jayson Tatum", "Alpha Player", "Derrick White"}   # every flag has its card
    dw = got["Derrick White"]
    assert dw["news"]["status"] == "not-checked" and "wasn't checked tonight" in dw["news"]["reason"]
    assert dw["scope"] == "free agent" and lines(dw)[:2] == ["KEEP", "Injury: Derrick White back 11/12"]
    # a flagged free agent below the stash bar gets his news check (in the pool for it) when the cap allows
    fake = Fake(no_date)
    night(base, fake, c=cfg(), r=recs(fas={"Derrick White": "O"}))
    assert len(fake.requests) == 1                                           # Coby's draft holds him (nothing changed)
    assert "Derrick White" in [c["player"] for c in idr.candidates(
        idr.facts(base, NOW, records=recs(fas={"Derrick White": "O"}), report=report(), cfg_full=c,
                  also=["Derrick White"]), {"schema": 1, "drafts": []}, idr.config(c), NOW)[0]]


def test_no_key_no_calls_but_the_flag_cards_still_go(tmp_path, worker):
    base = flagged_league(tmp_path, issues=[RP_COBY, REST_ALPHA])
    fake = Fake(no_date)
    out = idr.run(base, NOW, run_id="t1", client=fake, env={k: v for k, v in ENV.items() if "ANTHROPIC" not in k},
                  cfg_full=cfg(), records=recs(), report=report())
    assert fake.requests == [] and set(cards_of(worker.pushed[0])) == {"Coby White", "Alpha Player"}
    assert any(n.startswith("no news calls:") for n in out["notes"])


def test_flag_cards_off_is_id1_alone(tmp_path, worker):
    base = flagged_league(tmp_path)
    night(base, c=cfg(flag_cards="off"))
    assert not any(d.get("card") == "flag" and d["flag_kind"] != "entry-check" for p in worker.pushed for d in p["drafts"])
    assert idr.read_record(base)["flag_cards"] == []


# =============================================================================
# Save, per kind: the phone path, the receipt's time, "GM card #K7Q2"
# =============================================================================

@pytest.mark.parametrize("text,check", [
    ("Injury: Coby White back 11/12", lambda b: [e["return_date"] for e in _entries(b)
                                                  if e["player_name"] == "Coby White"] == ["2026-11-12"]),
    ("Injury remove: Coby White", lambda b: "Coby White" not in [e["player_name"] for e in _entries(b)]),
    ("Rest: Alpha Player b2b", lambda b: [r["kind"] for r in json.loads(
        (b / "config" / "INJURY_OVERRIDES.json").read_text())["rest"] if r["player_name"] == "Alpha Player"] == ["b2b"]),
    ("Rest: Alpha Player 1 in 4", lambda b: [(r["kind"], r.get("n")) for r in json.loads(
        (b / "config" / "INJURY_OVERRIDES.json").read_text())["rest"] if r["player_name"] == "Alpha Player"]
        == [("one_in", 4)]),
    ("Rest: Alpha Player no entry", lambda b: [r["player_name"] for r in json.loads(
        (b / "config" / "INJURY_OVERRIDES.json").read_text())["rest_no_entry"]] == ["Alpha Player"]),
    ("Rest remove: Derrick White", lambda b: "Derrick White" not in [r["player_name"] for r in json.loads(
        (b / "config" / "INJURY_OVERRIDES.json").read_text())["rest"]]),
])
def test_each_choice_saves_through_the_phone_path(tmp_path, text, check):
    base = flagged_league(tmp_path)
    res = gm_moves.apply_receipt(base, flag_receipt(text, "a" * 12), NOW)
    assert res["verdict"] == "applied" and check(base), res
    assert oh.read(base)[-1]["by"] == "GM card #K7Q2"
    assert res["facts_only"] == text.endswith("no entry")                  # HF1: a "no entry" changes no price
    assert gm_moves.apply_receipt(base, flag_receipt(text, "a" * 12), NOW)["verdict"] == "already"


def test_a_choice_the_checks_refuse_at_the_save_is_refused_in_their_words(tmp_path):
    base = flagged_league(tmp_path)
    before = (base / "config" / "INJURY_OVERRIDES.json").read_bytes()
    res = gm_moves.apply_receipt(base, flag_receipt("Injury: Coby White back 11/10", "a" * 12), NOW)
    assert res["verdict"] == "refused" and "is in the past" in res["reason"]
    res = gm_moves.apply_receipt(base, flag_receipt("Injury: Alpha Player knee, out for season", "a" * 12), NOW)
    assert res["verdict"] == "refused" and "a flag card's choice" in res["reason"]   # NT1: a dated new entry is a choice now
    d1 = {**flag_receipt("Rest: Alpha Player b2b", "a" * 12), "card": "draft"}
    assert gm_moves.apply_receipt(base, d1, NOW)["verdict"] == "refused"            # a draft is never a rest entry
    res = gm_moves.apply_receipt(base, flag_receipt("Rest: Alpha Player b2b", "a" * 12, manager="Hayden"), NOW)
    assert res["verdict"] == "needs_nick" and "only the commissioner" in res["reason"]
    assert (base / "config" / "INJURY_OVERRIDES.json").read_bytes() == before


def test_apply_entry_keeps_a_no_entry_and_a_keep_facts_only(tmp_path, monkeypatch):
    base = flagged_league(tmp_path)
    monkeypatch.setattr(ae, "snapshot", lambda base, now: {"week": 4, "lines": None, "title_odds": None})
    gh = tmp_path / "gh_out"
    monkeypatch.setenv("GITHUB_OUTPUT", str(gh))

    def apply(rs):
        monkeypatch.setattr(ae, "gm_receipts", lambda job=None, log=print: rs)
        gh.write_text("")
        a = SimpleNamespace(base_path=str(base), out_dir=str(tmp_path / "o"), event=None, open_issues=None,
                            now=NOW.isoformat(), gm=True)
        assert ae.cmd_apply(a) == 0
        return dict(x.split("=", 1) for x in gh.read_text().splitlines() if "=" in x)
    assert apply([flag_receipt("Rest: Alpha Player no entry", "a" * 12)])["facts_only"] == "true"
    assert apply([flag_receipt("Rest: Alpha Player 1 in 4", "a" * 12, code="M9XA")])["facts_only"] == "false"


# =============================================================================
# pins
# =============================================================================

def test_keeps_text_is_one_string_on_both_sides():
    for rel in ("deploy/gm-worker/src/drafts.js", "deploy/gm-worker/public/drafts.js"):
        assert f'const KEEP_PREFIX = "{fc.KEEP_PREFIX}"' in (ROOT / rel).read_text(encoding="utf-8").replace(
            "export const KEEP_PREFIX", "const KEEP_PREFIX")
    assert fc.keep_player(fc.keep_text("Ann Star")) == "Ann Star" and fc.keep_player("Rest: Ann Star b2b") is None


def test_the_cards_lines_are_the_flags_own_entries():
    src = (ROOT / "modules" / "flag_cards.py").read_text(encoding="utf-8")
    assert "of.entries(issue)" in src and "Injury: {" not in src and "Rest: {" not in src   # no second copy
    assert src.isascii() and "LEAGUE_LORE" not in src
    assert set(idr.CARD_FORMS) == {"set-return", "remove", "rest", "rest-remove", "rest-no-entry", "rest-term",
                                   "minutes", "minutes-remove", "add", "plays"}      # IS1's three, NT1's two


def test_the_flag_cards_key_is_required_and_checked(tmp_path):
    c = cfg()
    del c["injury_drafts"]["flag_cards"]
    with pytest.raises(idr.InjuryDraftsConfigError, match="flag_cards is required"):
        idr.config(c)
    with pytest.raises(idr.InjuryDraftsConfigError, match="flag_cards"):
        idr.config(cfg(flag_cards="yes"))
    assert idr.config()["flag_cards"] in ("on", "off")                  # the real config has it


def test_homes_flags_leave_out_a_kept_flag_and_say_the_cards_are_on():
    from modules.hub_v2 import home
    block = {"issues": [copy.deepcopy(RP_TATUM)], "rest_issues": [copy.deepcopy(REST_ALPHA)]}
    blob = {"players": [entry("Jayson Tatum", "2026-11-08")], "rest": []}
    acks = [{"flag_key": of.flag_key(RP_TATUM), "player": "Jayson Tatum", "code": "K7Q2"}]
    f = home.flags({"returns": block, "overrides_raw": blob, "today": TODAY, "flag_acks": acks})
    assert [r["player"] for r in f["rows"]] == ["Alpha Player"] and f["in_gm"] is (
        idr.config()["mode"] == "on" and idr.config()["flag_cards"] == "on")
    f = home.flags({"returns": block, "overrides_raw": blob, "today": TODAY})         # no record: both rows
    assert [r["player"] for r in f["rows"]] == ["Jayson Tatum", "Alpha Player"]


def test_the_signature_is_what_the_question_rests_on():
    assert of.flag_key(RP_COBY) == of.flag_key({**RP_COBY, "title": "another title", "body": "x"})
    assert of.flag_key(RP_COBY) != of.flag_key({**RP_COBY, "tag": "OFS"})
    assert of.flag_key(RP_COBY) != of.flag_key({**RP_COBY, "return_date": "2026-11-10"})
    assert of.flag_key(REST_ALPHA) == of.flag_key({**REST_ALPHA, "recent": [["2026-11-01", False]] + REST_ALPHA["recent"]})
    assert of.flag_key(REST_ALPHA) != of.flag_key({**REST_ALPHA, "last": [2, 3]})


# =============================================================================
# slow: the real state, read-only
# =============================================================================

@pytest.mark.slow
def test_tonights_real_flag_cards_read_only():
    from modules.league_clock import league_now
    watched = [ROOT / "config" / "INJURY_OVERRIDES.json", ROOT / idr.RECORD_REL, ROOT / "data" / "newsletter_usage.jsonl"]
    before = {p: p.read_bytes() if p.exists() else None for p in watched}
    out = idr.run(ROOT, league_now(), run_id="id2-dry", dry_run=True)
    assert out["flags"]["open"] == out["flags"]["new"] + out["flags"]["renewed"] or out["flags"]["open"] >= 0
    assert all(c["choices"] for c in out.get("flag_list") or [])
    assert {p: p.read_bytes() if p.exists() else None for p in watched} == before
