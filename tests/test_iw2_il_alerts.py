"""IW2: the mid-week IL change on the hub's flags line and as a GM card (claude/HANDOFF_IW2_IL_ALERTS_HUB_AND_GM_2026-12-19.md;
Nick 12-19, the mock MOCK_IL_ALERTS_2026-12-19 "first options look good to me").

  1. One flag, three places: il_watch's issue is open_flags' kind "il-midweek" (the hub's row, first, red, no Copy,
     "In your GM ›") and flag_cards' IL card ("Benched, Dana told" | "Keep it open"); the summary's head counts it alone.
  2. Benched quiets it until he starts again (a new start, or a starting slot tonight the card didn't warn of: the card
     is back with every start); Keep it open saves nothing; the flag is gone the night after the window.
  3. The afternoon: today's starting slots (the sync's own fetch) warn before tip; post_il pushes the new IL card only.
  4. The real state, read only: counts.
Made-up league (Marcus, Dana, Jordan, Tyler) on IW1's made-up schedule, plus a week 4 (a window Mon 02-04).
"""
from __future__ import annotations

import inspect
import json
import sys
from datetime import date, datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))
sys.path.insert(0, str(ROOT / "tests"))

import returns_issue as ri                                        # noqa: E402
from modules import flag_cards as fc                              # noqa: E402
from modules import gm_issue, gm_moves, il_watch                  # noqa: E402
from modules import injury_drafts as idr                          # noqa: E402
from modules import open_flags as of                              # noqa: E402
from modules.hub_moves import il_steps                            # noqa: E402
from test_iw1_il_watch import SCHEDULE, D, roster, span           # noqa: E402

LA = ZoneInfo("America/Los_Angeles")
S4 = {**SCHEDULE, "total_weeks": 4, "weeks": SCHEDULE["weeks"] + [
    {"week": 4, "start_date": "2030-02-04", "end_date": "2030-02-10"}]}
NYK_BOS = {"date": "2030-02-02T00:00:00Z", "home": "NYK", "away": "BOS", "tip_utc": "2030-02-03T03:00:00Z"}   # 7 PM PT


def rows(days: dict, manager="Dana"):
    """LINEUPS rows, with each player's NBA team (Ned Hale plays for NYK)."""
    return [{"date": d, "manager": manager, "player_name": p, "slot": s, "nba_team": "NYK" if p == "Ned Hale" else "AAA"}
            for d, ps in sorted(days.items()) for p, s in ps.items()]


def swap(through="2030-02-01", started=(), manager="Dana"):
    """Dana's week 3: Ned Hale up from IL on Thu 01-31 (Ike Moss to IL), on the bench but on `started` days."""
    days = {d: roster() for d in span("2030-01-28", "2030-01-30")}
    for d in span("2030-01-31", through):
        days[d] = roster(**{"Ned Hale": "UTIL" if d in started else "BN", "Ike Moss": "IL"})
    return days


def check(days, today, *, slots=None, games=None, extra=()):
    lu = rows(days) + list(extra)
    return il_watch.check(il_steps(lu), lu, S4, D(today), slots, games)


RET = {"player": "Coby White", "kind": "return-passed", "return_date": "2030-01-30", "tag": "O",
       "title": "Coby White's return date 01-30 has passed; he is still tagged O"}
REST = [{"player": n, "kind": "rest-flag", "title": f"{n} keeps sitting", "last": [3, 4], "recent": []}
        for n in ("Kai Moreno", "Jalen Okoro")]
BLOB = {"players": [{"player_name": "Coby White", "nba_team": "AAA", "return_date": "2030-01-30"}]}


def night(base, today, block, *, rec=None):
    """flag_cards.plan as the nightly runs it (IL flags need no news, no precheck, no team dates)."""
    rec = rec if rec is not None else idr.read_record(base)
    now = datetime.fromisoformat(f"{today}T00:20:00").replace(tzinfo=LA)
    out = fc.plan(base, now, rec, block, {}, fx={}, cfg={"valid_days": 3}, precheck=lambda line: None, review_days=7)
    for c in out["new"]:
        c["pushed"], c["worker_state"] = True, "checked"
    idr.write_record(base, rec, now, 60)
    return out


def tap(base, card, choice, when):
    """Nick's tap on the IL card, as the Worker writes it (choiceText: only a Keep is a receipt)."""
    c = card["choices"][choice]
    assert c.get("keep"), "Keep it open sends nothing"
    return gm_moves.apply_receipt(base, {"id": "A" * 22, "code": "K7Q2", "manager": "Nick", "kind": "injury",
                                         "text": fc.keep_text(card["player"]), "confirmed_at": when.isoformat(),
                                         "card": "flag", "key": card["key"]}, when)


# =============================================================================
# 1. one flag, three places
# =============================================================================

def test_one_change_on_the_line_the_row_and_the_card():
    iss = check(swap(started={"2030-01-31"}), "2030-02-02")
    assert len(iss) == 1
    i = iss[0]
    assert i["why"] == ("Taken off IL Thu 01-31 (Ike Moss to IL), a mid-week day. Keep him on the bench through Sun 02-03 "
                        "and tell Dana.")
    assert i["chips"] == [{"text": "Started anyway: Thu 01-31 (UTIL)", "hot": True},
                          {"text": "Next window Mon 02-04", "hot": False}]
    v = of.hub_view({"issues": [RET], "rest_issues": REST, "il_issues": iss}, BLOB, D("2030-02-02"))
    assert v["summary"] == "1 mid-week IL change \u00b7 3 need an entry \u00b7 1 return date passed \u00b7 2 rest patterns"
    assert v["il_count"] == 1 and [r["kind"] for r in v["rows"]][0] == "il-midweek"           # first
    r = v["rows"][0]
    assert r["entries"] == [] and r["manager"] == "Dana" and r["key"] == of.flag_key(i) and r["why"] == i["why"]
    c = fc.il_card(i, {"today": D("2030-02-02"), "acks": []})
    assert (c["title"], c["why"], c["subject"], c["owner"], c["flag_key"]) == (
        "Mid-week IL change", "Dana took Ned Hale off IL.", "il", "Dana", r["key"])               # the same flag
    assert [x["text"] for x in c["lines"]] == [
        "Thu 01-31 \u00b7 week 3 \u00b7 not a window day", "Ned Hale up from IL \u00b7 Ike Moss to IL",
        "The rule: IL slots change only in the Monday window. The player brought up sits on the bench, scoring nothing, "
        "until the next window (Mon 02-04).", "Started anyway: Thu 01-31 (UTIL)."]
    assert c["note"] == ("Bench him in Yahoo: Commissioner Tools \u203a Manage Other Teams \u203a Edit Rosters \u203a Edit Roster for Dana's team: BN on each day "
                         "he has a game, before tip, through Sun 02-03 (it changes only that day's lineup).")
    assert c["choices"] == [{"label": "Benched, Dana told", "keep": True}, {"label": "Keep it open", "open": True}]
    pay = fc.card_payload(c)
    assert pay["lines"] == c["lines"] and pay["choices"] == c["choices"] and pay["flag_kind"] == "il-midweek"


def test_the_row_has_no_copy_a_red_edge_and_links_to_the_gm():
    from modules.hub_v2 import fonts, page
    import test_hub_v2 as T
    iss = check(swap(started={"2030-01-31"}), "2030-02-02")
    v = of.hub_view({"issues": [RET], "rest_issues": REST, "il_issues": iss}, BLOB, D("2030-02-02"))
    h = page._flags({"home": {"flags": dict(v, viewer="Marcus", in_gm=True)}, "gm_url": "https://gm.test/"})
    assert '<b class="v2-fl-ilh">1 mid-week IL change</b> &middot; 3 need an entry' in h
    il = h[h.index('<div class="v2-fl v2-fl-il">'):]
    il = il[:il.index("</div>") + 6]
    assert "data-copy" not in il and "<code>" not in il
    assert '<b>Ned Hale</b><span class="v2-fl-m"> &middot; Dana</span>' in il
    assert '<span class="lh-chip v2-fl-hot">Started anyway: Thu 01-31 (UTIL)</span>' in il
    assert '<span class="lh-chip lh-chip--fa">Next window Mon 02-04</span>' in il
    assert 'href="https://gm.test/#cards">In your GM&nbsp;&rsaquo;</a>' in il
    assert h.count("data-copy") == 2 + 2 * 3                                     # the others keep theirs
    assert h.index("v2-fl-il") < h.index("Coby White")                          # first
    assert fonts.audit({"flags": h})["uncovered"] == []
    txt = T.visible_text(h)
    assert not __import__("re").search(r"\brule \d|\b(champion|title)\b|\$", txt, __import__("re").I)
    css = page.LAYOUT_CSS
    for sel in (".v2-fl-ilh{", ".v2-fl-il{", ".v2-fl-hot{", ".v2-fl-chips{"):
        rule = css[css.index(sel):css.index("}", css.index(sel))]
        assert "var(--" in rule and "#" not in rule and "px" not in rule, sel            # the tokens only


def test_two_teams_are_two_rows_counted_together():
    tyler = [{"date": d, "manager": "Tyler", "player_name": p, "slot": s, "nba_team": "AAA"}
             for d in span("2030-01-28", "2030-02-01")
             for p, s in (("Ty Lark", "IL" if d < "2030-01-30" else "BN"), ("Bo Penn", "BN" if d < "2030-01-30" else "IL"))]
    iss = check(swap(), "2030-02-02", extra=tyler)
    v = of.hub_view({"il_issues": iss}, {}, D("2030-02-02"))
    assert v["summary"] == "2 mid-week IL changes" and [(r["player"], r["manager"]) for r in v["rows"]] == [
        ("Ty Lark", "Tyler"), ("Ned Hale", "Dana")]


def test_a_change_that_only_sends_a_player_down_fits_its_buttons():
    days = {d: roster() for d in span("2030-01-28", "2030-01-29")}
    days.update({d: roster(**{"Ike Moss": "IL"}) for d in span("2030-01-30", "2030-02-01")})
    i = check(days, "2030-02-02")[0]
    assert i["why"] == "Put on IL Wed 01-30, a mid-week day. Nothing to bench: he stays where he is. Tell Dana."
    assert i["chips"] == [{"text": "Next window Mon 02-04", "hot": False}]
    c = fc.il_card(i, {"today": D("2030-02-02"), "acks": []})
    assert c["why"] == "Dana put Ike Moss on IL." and c["note"] is None
    assert [x["label"] for x in c["choices"]] == ["Done, Dana told", "Keep it open"]
    assert "Ike Moss to IL" in [x["text"] for x in c["lines"]]
    assert any("nothing to bench until the next window (Mon 02-04)" in x["text"] for x in c["lines"])


def test_the_summary_counts():
    def row(k):
        return {"kind": k}
    assert of.summary([row("il-midweek")], None) == "1 mid-week IL change"
    assert of.summary([row("il-midweek"), row("il-midweek"), row("return-passed")], None) == \
        "2 mid-week IL changes \u00b7 1 needs an entry \u00b7 1 return date passed"
    assert of.summary([row("rest-flag")], "x", "y") == "1 needs an entry \u00b7 1 rest pattern \u00b7 rest check failed \u00b7 IL check failed"
    v = of.hub_view({"il_issues": [il_watch.failed_issue(ValueError("x"))], "il_watch_error": "ValueError: x"}, {},
                    D("2030-02-02"))
    assert v["rows"] == [] and v["check_failed"] == of.IL_CHECK_FAILED + "." and v["summary"] == "IL check failed"


# =============================================================================
# 2. Benched, Keep it open, and the close
# =============================================================================

def test_benched_quiets_it_until_he_starts_again_then_the_card_is_back_with_every_start(tmp_path):
    b1 = {"il_issues": check(swap(through="2030-01-31", started={"2030-01-31"}), "2030-02-01")}
    n1 = night(tmp_path, "2030-02-01", b1)
    assert [c["flag_kind"] for c in n1["new"]] == ["il-midweek"]
    card = n1["new"][0]
    when = datetime(2030, 2, 1, 9, 5, tzinfo=LA)
    got = tap(tmp_path, card, 0, when)                                           # "Benched, Dana told"
    assert got["verdict"] == "applied" and got["action"] == "keep" and got["facts_only"] is True
    rec = idr.read_record(tmp_path)
    assert [a["kind"] for a in rec["acks"]] == ["il-midweek"] and rec["confirmed"] == []   # no injury entry is confirmed
    for c in rec["flag_cards"]:
        c["worker_state"] = "applied"
    idr.write_record(tmp_path, rec, when, 60)
    # the next night: benched on 02-01, no new start -> quiet: no card, no row, and the issue still listed
    b2 = {"il_issues": check(swap(through="2030-02-01", started={"2030-01-31"}), "2030-02-02")}
    assert night(tmp_path, "2030-02-02", b2)["new"] == []
    acks = of.acks_of(tmp_path)
    assert of.hub_view(b2, {}, D("2030-02-02"), acks)["rows"] == []
    of.mark_kept(b2, acks)
    assert b2["il_issues"][0]["kept"] is True and ri.titles(b2) == [b2["il_issues"][0]["title"]]   # IW1's issue unchanged
    # he starts again on 02-02: the card comes back with every start
    b3 = {"il_issues": check(swap(through="2030-02-02", started={"2030-01-31", "2030-02-02"}), "2030-02-03")}
    n3 = night(tmp_path, "2030-02-03", b3)
    assert len(n3["new"]) == 1
    texts = [x["text"] for x in n3["new"][0]["lines"]]
    assert "Started anyway: Thu 01-31 (UTIL), Sat 02-02 (UTIL)." in texts
    assert "Started again: Sat 02-02 (UTIL) (you marked him benched Fri 02-01)." in texts
    assert len(idr.read_record(tmp_path)["acks"]) == 1                           # the change is open: the ack stays
    assert [r["player"] for r in of.hub_view(b3, {}, D("2030-02-03"), of.acks_of(tmp_path))["rows"]] == ["Ned Hale"]


def test_keep_it_open_saves_nothing_and_the_card_waits(tmp_path):
    b = {"il_issues": check(swap(), "2030-02-02")}
    card = night(tmp_path, "2030-02-02", b)["new"][0]
    with pytest.raises(AssertionError, match="Keep it open sends nothing"):
        tap(tmp_path, card, 1, datetime(2030, 2, 2, 9, tzinfo=LA))
    assert card["choices"][1] == {"label": "Keep it open", "open": True}            # no line, no keep: no receipt
    assert idr.read_record(tmp_path)["acks"] == []
    again = night(tmp_path, "2030-02-03", {"il_issues": check(swap(through="2030-02-02"), "2030-02-03")})
    assert again["new"] == [] and again["renew"] == [card["key"]]                   # the same card, waiting on


def test_the_flag_is_gone_the_night_after_the_window(tmp_path):
    days = swap(through="2030-02-03", started={"2030-01-31"})
    days.update({d: roster(**{"Ned Hale": "PG", "Pat Quill": "BN", "Ike Moss": "IL"}) for d in span("2030-02-04", "2030-02-05")})
    card = night(tmp_path, "2030-02-02", {"il_issues": check(days, "2030-02-02")})["new"][0]
    monday = check(days, "2030-02-04")                                           # the window day: still listed
    assert len(monday) == 1 and of.still_open(monday[0], {}, D("2030-02-04"))
    assert "Week 3 is over: nothing left to bench." in monday[0]["why"]
    assert check(days, "2030-02-05") == []                                       # the night after: gone
    assert not of.still_open(monday[0], {}, D("2030-02-05"))                     # a stale block closes it too
    out = night(tmp_path, "2030-02-05", {"issues": []})
    assert out["closed"] == [{"key": card["key"], "why": "No longer needed: the next window has passed."}]


def test_the_early_window_is_never_flagged():
    days = {d: roster() for d in span("2030-01-28", "2030-02-02")}
    days["2030-02-03"] = roster(**{"Ned Hale": "BN", "Ike Moss": "IL"})          # Sunday night, before Mon 02-04
    assert check(days, "2030-02-04") == []
    assert of.hub_view({"il_issues": []}, {}, D("2030-02-04"))["summary"] == ""


# =============================================================================
# 3. the afternoon: a starting slot tonight
# =============================================================================

SLOTS = {"Dana": {**roster(**{"Ned Hale": "UTIL", "Ike Moss": "IL"}), "Pat Quill": "BN"}}


def test_the_afternoon_warns_before_tip_on_the_line_the_card_and_the_issue():
    i = check(swap(), "2030-02-02", slots=SLOTS, games=[NYK_BOS])[0]
    assert i["tonight"] == {"day": "2030-02-02", "slot": "UTIL", "game": "vs BOS 7:00 PM"}
    assert i["tonight_line"] == "He's in a starting slot tonight (UTIL, vs BOS 7:00 PM). Bench him before tip."
    assert {"text": "In a starting slot tonight: UTIL, vs BOS 7:00 PM", "hot": True} in i["chips"]
    assert f"**{i['tonight_line']}**" in i["body"]
    assert ri.comment({"il_issues": [i]}, i["title"]) == i["tonight_line"]       # an open issue gets it as a comment
    c = fc.il_card(i, {"today": D("2030-02-02"), "acks": []})
    assert {"text": i["tonight_line"], "hot": True} in c["lines"]
    assert of.signature(i)["tonight"] == "2030-02-02"
    # no game tonight, a bench slot, a week that's over, no slots known: no warning
    assert check(swap(), "2030-02-02", slots=SLOTS, games=[])[0]["tonight"] is None
    bn = {"Dana": {**SLOTS["Dana"], "Ned Hale": "BN"}}
    assert check(swap(), "2030-02-02", slots=bn, games=[NYK_BOS])[0]["tonight"] is None
    assert check(swap(through="2030-02-03"), "2030-02-04", slots=SLOTS, games=[NYK_BOS])[0]["tonight"] is None
    assert check(swap(), "2030-02-02")[0]["tonight"] is None
    # the schedule unreadable: the warning without the game
    t = check(swap(), "2030-02-02", slots=SLOTS, games=None)[0]
    assert t["tonight_line"] == "He's in a starting slot today (UTIL). Bench him before tip."


def test_a_warning_the_card_didnt_have_brings_it_back_and_benched_on_it_covers_the_next_night():
    morning = check(swap(), "2030-02-02")[0]
    afternoon = check(swap(), "2030-02-02", slots=SLOTS, games=[NYK_BOS])[0]
    ack = {"kind": "il-midweek", "flag_key": of.flag_key(morning), "signature": of.signature(morning)}
    assert of.kept(morning, [ack]) and not of.kept(afternoon, [ack])            # back before tip
    ack2 = {"kind": "il-midweek", "flag_key": of.flag_key(afternoon), "signature": of.signature(afternoon)}
    benched = check(swap(through="2030-02-02"), "2030-02-03")[0]                 # he sat 02-02
    assert of.kept(benched, [ack2])
    played = check(swap(through="2030-02-02", started={"2030-02-02"}), "2030-02-03")[0]
    assert not of.kept(played, [ack2])                                           # he started anyway: a new start


def test_the_afternoon_block_stands_in_for_the_nightlys(tmp_path):
    night_i = check(swap(), "2030-02-02")
    aft = check(swap(), "2030-02-02", slots=SLOTS, games=[NYK_BOS])
    (tmp_path / "output").mkdir()
    rows_ = [{"run_id": "n", "mode": "nightly", "returns": {"issues": [RET], "il_issues": night_i}},
             {"run_id": "a", "mode": "afternoon", "il_watch": {"il_issues": aft}}]
    (tmp_path / "output" / "nightly_runs.jsonl").write_text("".join(json.dumps(r) + "\n" for r in rows_))
    b = of.latest_block(tmp_path)
    assert b["issues"] == [RET] and b["il_issues"][0]["tonight"] is not None
    assert of.latest_block(tmp_path, il_watch={"il_issues": []}).get("il_issues") is None     # this run's own, last
    from modules import nightly
    assert "open_flags_block(self.base, self.ctx[\"il_watch\"])" in inspect.getsource(nightly.Run.step_hub)


def _drafts_cfg():
    from test_id1_injury_drafts import cfg_full
    return cfg_full(flag_cards="on")


def test_post_il_pushes_the_afternoons_new_il_card_once(tmp_path, monkeypatch):
    from test_id1_injury_drafts import ENV, Worker
    w = Worker()
    monkeypatch.setattr(gm_issue, "_call", w)
    (tmp_path / "output").mkdir()
    aft = check(swap(), "2030-02-02", slots=SLOTS, games=[NYK_BOS])
    (tmp_path / "output" / "nightly_runs.jsonl").write_text(
        json.dumps({"returns": {"issues": [RET]}}) + "\n" + json.dumps({"il_watch": {"il_issues": aft}}) + "\n")
    now = datetime(2030, 2, 2, 15, 35, tzinfo=LA)
    out = fc.post_il(tmp_path, now, env=ENV, cfg_full=_drafts_cfg())
    assert (out["open"], out["new"]) == (1, 1) and out["seconds"] < 3, out
    assert len(w.pushed) == 1 and w.lines == []                                  # no summary line, nothing else
    (card,) = w.pushed[0]["drafts"]
    assert card["flag_kind"] == "il-midweek" and card["subject"] == "il" and "renew" not in w.pushed[0]
    assert {"text": aft[0]["tonight_line"], "hot": True} in card["lines"]
    again = fc.post_il(tmp_path, now, env=ENV, cfg_full=_drafts_cfg())
    assert again["new"] == 0 and len(w.pushed) == 1                              # sent once
    assert fc.post_il(tmp_path, now, env={}, cfg_full=_drafts_cfg())["detail"].startswith("no cards: the GM Worker")


def test_no_il_card_sends_him_somewhere_else():
    from test_af3_airtight import GO_ELSEWHERE, texts
    cards = [fc.il_card(i, {"today": D("2030-02-02"), "acks": []}) for i in
             check(swap(started={"2030-01-31"}), "2030-02-02", slots=SLOTS, games=[NYK_BOS])
             + check({**{d: roster() for d in span("2030-01-28", "2030-01-29")},
                      **{d: roster(**{"Ike Moss": "IL"}) for d in span("2030-01-30", "2030-02-01")}}, "2030-02-02")]
    for c in cards:
        for t in texts(fc.card_payload(c)) + [x["text"] for x in c["lines"]]:
            assert not GO_ELSEWHERE.search(t), t
        assert any(x.get("keep") for x in c["choices"])                          # one tap settles it


def test_the_sync_keeps_todays_slots_with_no_new_call():
    import check_rosters as cr
    src = inspect.getsource(cr.live_rosters)
    assert '"slots": {strip_accents(p["name"]): str(p.get("selected_position", "")).upper() for p in roster}' in src
    assert src.count(".roster()") == 1                                            # the same fetch
    st = (ROOT / "scripts" / "sync_transactions.py").read_text(encoding="utf-8")     # read: it imports yahoo_oauth
    body = st[st.index("def nightly_sync("):st.index("def write_il_file(")]
    assert '"slots": {m: dict(v.get("slots") or {}) for m, v in live.items()}' in body
    from modules import nightly
    assert '(self.ctx.get("sync") or {}).get("slots")' in inspect.getsource(nightly.Run._il_watch)


def test_one_definition_of_the_flag_and_its_words():
    """The issue's words are il_watch's (open_flags.why reads them); the ack is the existing Keep (record_ack)."""
    assert 'issue.get("why")' in inspect.getsource(of.why)
    assert "record_ack" in inspect.getsource(gm_moves.apply_injury)
    assert fc.SUBJECTS["il-midweek"] == "il" and of.IL == il_watch.KIND == fc.IL


# =============================================================================
# 4. the real state, read only
# =============================================================================

REAL = (ROOT / "data" / "LINEUPS.xlsx").is_file() and (ROOT / "output" / "nightly_runs.jsonl").is_file()


@pytest.mark.slow
@pytest.mark.skipif(not REAL, reason="no league folder here")
def test_real_state_open_flags_and_the_week_8_change(capsys):
    """This week's open flags, before IW2 (no IL row) and after (counts only); Hayden's Fri 12-18 change (week 8) as
    the hub and the card would show it: open through Monday's window (12-21), gone the day after."""
    from modules.data_loader import load_injury_overrides
    blob = load_injury_overrides(ROOT / "config" / "INJURY_OVERRIDES.json")
    block, acks = of.latest_block(ROOT), of.acks_of(ROOT)
    today = date(2026, 12, 19)
    after = of.hub_view(block, blob, today, acks)
    before = [r for r in after["rows"] if r["kind"] != "il-midweek"]
    sched = json.loads((ROOT / "config" / "SCHEDULE.json").read_text(encoding="utf-8"))
    steps, lineups = il_watch.read_inputs(ROOT)
    iss = il_watch.check(steps, lineups, sched, today)
    wk8 = [i for i in iss if i["week"] == 8 and i["day"] == "2026-12-18"]
    assert [(i["manager"], i["brought_up"]) for i in wk8] == [("Hayden", True)]
    i = wk8[0]
    assert i["next_window"] == "2026-12-21" and of.still_open(i, {}, date(2026, 12, 21))
    assert not of.still_open(i, {}, date(2026, 12, 22))
    v = of.hub_view({"il_issues": iss}, {}, today, acks)
    c = fc.il_card(i, {"today": today, "acks": acks})
    print(f"\nopen flags before IW2: {len(before)}; after: {len(after['rows'])} (il {after['il_count']}); "
          f"week 8's change alone: {v['summary']!r}; its card: {len(c['lines'])} lines, choices "
          f"{[x['label'].split(',')[0] for x in c['choices']]}, starts {len(i['starts'])}")


# =============================================================================
# the workflow (run_yml_iw2.patch: these fail until it is applied, on purpose -- the engine needs it to warn before tip)
# =============================================================================

WF = ROOT / "deploy" / "state-repo" / ".github" / "workflows" / "run.yml"
AFT_GH = r'''#!/usr/bin/env python3
import json, os, sys
a = sys.argv[1:]
with open(os.environ["GHLOG"], "a", encoding="utf-8") as f:
    f.write(json.dumps(a) + "\n")
if a[:2] == ["issue", "list"]:
    for n, title in json.load(open(os.environ["GHOPEN"], encoding="utf-8")):
        print(f"{n}\t{title}")
if a[:2] == ["issue", "view"]:
    for line in json.load(open(os.environ["GHSAID"], encoding="utf-8")).get(a[2], []):
        print(line)
'''


def _wf_step(name, wf=None):
    import yaml
    wf = wf or WF
    for job in yaml.safe_load(wf.read_text(encoding="utf-8"))["jobs"].values():
        for st in job.get("steps") or []:
            if st.get("name") == name:
                return st
    raise AssertionError(f"no step {name!r} in {wf.name}: apply _to_delete/iw2/patches/run_yml_iw2.patch")


def run_afternoon_step(tmp_path, il_block, open_issues, said=None, wf=None):
    """The afternoon's "Open the mid-week IL issues" bash against a stand-in gh: the calls it makes."""
    import os
    import shutil
    import subprocess
    if os.name == "nt" or not shutil.which("bash"):
        pytest.skip("needs bash (the cloud's shell)")
    bin_ = tmp_path / "bin"
    bin_.mkdir()
    (bin_ / "gh").write_text(AFT_GH.replace("/usr/bin/env python3", sys.executable), encoding="utf-8")
    (bin_ / "gh").chmod(0o755)
    runs = tmp_path / "runs.jsonl"
    runs.write_text(json.dumps({"mode": "afternoon", "il_watch": il_block}) + "\n", encoding="utf-8")
    (tmp_path / "open.json").write_text(json.dumps(open_issues), encoding="utf-8")
    (tmp_path / "said.json").write_text(json.dumps(said or {}), encoding="utf-8")
    script = _wf_step("Open the mid-week IL issues (afternoon)", wf)["run"].replace("python3 ", f"{sys.executable} ") \
        .replace("engine/scripts/returns_issue.py", str(ROOT / "scripts" / "returns_issue.py")) \
        .replace("engine/output/nightly_runs.jsonl", str(runs))
    env = dict(os.environ, PATH=f"{bin_}{os.pathsep}{os.environ['PATH']}", RUNNER_TEMP=str(tmp_path),
               GITHUB_REPOSITORY="o/r", RUN_URL="URL", ROWS="0", GHLOG=str(tmp_path / "gh.log"),
               GHOPEN=str(tmp_path / "open.json"), GHSAID=str(tmp_path / "said.json"))
    subprocess.run(["bash", "-e", "-c", script], env=env, check=True, capture_output=True, text=True)
    log = tmp_path / "gh.log"
    calls = [json.loads(x) for x in log.read_text(encoding="utf-8").splitlines()] if log.exists() else []
    return [c for c in calls if c[:2] not in (["issue", "list"], ["label", "create"])]


def afternoon_cases(tmp_path, wf=None):
    """The afternoon step: an open issue gets tonight's warning as a comment once; a new one opens; never a close."""
    i = check(swap(), "2030-02-02", slots=SLOTS, games=[NYK_BOS])[0]
    a, b, c = tmp_path / "a", tmp_path / "b", tmp_path / "c"
    for d in (a, b, c):
        d.mkdir()
    acts = run_afternoon_step(a, {"il_issues": [i]}, [[50, i["title"]]], said={"50": ["body"]}, wf=wf)
    assert acts[-1] == ["issue", "comment", "50", "--repo", "o/r", "--body", f"{i['tonight_line']} (URL)"]
    assert run_afternoon_step(b, {"il_issues": [i]}, [[50, i["title"]]], said={"50": ["body", f"{i['tonight_line']} (URL)"]},
                              wf=wf) == [["issue", "view", "50", "--repo", "o/r", "--json", "body,comments", "--jq",
                                          ".body, .comments[].body"]]
    acts = run_afternoon_step(c, {"il_issues": [i]}, [], wf=wf)
    assert [x[:2] for x in acts] == [["issue", "create"]] and not any(x[:2] == ["issue", "close"] for x in acts)


def test_the_afternoon_step_comments_tonights_warning_once(tmp_path):
    afternoon_cases(tmp_path)


def test_the_afternoon_posts_the_il_cards_before_the_state_is_copied_back():
    import yaml
    steps = [s.get("name") for j in yaml.safe_load(Path(WF).read_text(encoding="utf-8"))["jobs"].values() for s in j.get("steps") or []]
    st = _wf_step("Mid-week IL cards (afternoon, IW2)")
    assert steps.index("Mid-week IL cards (afternoon, IW2)") < steps.index("Copy the state back")
    assert "steps.run.outputs.il_watch == 'true'" in st["if"] and "inputs.mode == 'afternoon'" in st["if"]
    assert st["continue-on-error"] is True and "python scripts/il_cards.py post" in st["run"]
    assert set(st["env"]) == {"GM_WORKER_URL", "GM_UPLOAD_TOKEN"}               # no model key, no hub passphrase
