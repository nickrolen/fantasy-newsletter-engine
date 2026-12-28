"""FX2 (2026-12-23; claude/HANDOFF_BUG_FIXES_2026-12-23.md, BUG_HUNT_C): the move ledger, the checklist,
the re-check, the roster plan and the Yahoo bot on the awkward weeks: a claim whose pickup can't happen
(C1), a blocked team's drop (C4, C5), an IL player dropped for a newly hurt one (C6), a player claimed,
given up and claimed again (C9), a claim that depends on a carried one (C10), a game that has started
(C11), picks draft by draft (C12), the trade deadline (C2), one odd pending trade (C19), one player with no
Yahoo id (C20), and the injury entries' schedule and dates (C16, C18).

Made-up leagues only (test_move_ledger's world); Yahoo is a fake that enforces its own rules (Strict).
Nothing here writes a league file."""
import json
import random
import sys
from datetime import date, datetime, timedelta
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
for _p in (ROOT, ROOT / "scripts", ROOT / "tests"):
    sys.path.insert(0, str(_p))

import bot_apply as ba                                       # noqa: E402
from modules import injury_entries as ie                     # noqa: E402
from modules import move_ledger as ml                        # noqa: E402
from modules import roster_plan as rp                        # noqa: E402
from modules import trade_picks as tp                        # noqa: E402
from modules import yahoo_bot as yb                          # noqa: E402
from modules.data_loader import PlayerIndex                  # noqa: E402
from test_bot_pages import FormPage, FormYahoo, TEAM_KEYS, session  # noqa: E402
from test_move_ledger import FREE, M, at, enter, make_world, refused  # noqa: E402

MON = "2026-11-09"
OPEN = at(MON, 0, 5)
TUE = at("2026-11-10", 0, 10)


def texts(cl):
    return [x["text"] for x in cl["lines"]]


def monday(w, rows, states=(), when=OPEN):
    w.now = when
    return ml.checklist(w, rows, list(states), 4)


def healthy(w, name):
    """His injury tag goes (the world reads its tags once: so its index too)."""
    w.tags.pop(name)
    w._tag_idx = None


def why_stopped(cl, team):
    return next(s for s in cl["stopped"] if s["team"] == team)


# =============================================================================
# Yahoo, with its own rules
# =============================================================================

class Strict(FormYahoo):
    """The recon's three forms over a World's league, refusing what Yahoo refuses: a 16th active player, a
    third IL slot, an IL slot for a player with no eligible tag, any add while a healthy player sits in an
    IL slot (rule 3). `log`: what it did, as the transaction log would show it."""

    def __init__(self, w, fail=()):
        super().__init__()
        everyone = list(dict.fromkeys(list(w.universe)))
        self.ids = {n: str(1000 + i) for i, n in enumerate(everyone)}
        self.names = {i: n for n, i in self.ids.items()}
        self.w = w
        self.rosters = {m: {self.ids[n]: ("IL" if n in w.il[m] else "BN") for n in w.rosters[m]} for m in w.managers}
        taken = {i for r in self.rosters.values() for i in r}
        self.fa = {i for i in self.names if i not in taken}
        self.fail, self.log, self.posts = set(fail), [], []
        self.clock = OPEN

    def eligible(self, pid):
        return ml.tag_il_eligible(self.w.tag(self.names[pid]), self.w.eligible_tags)

    def read_roster(self, team):
        r = super().read_roster(team)
        return dict(r, tags={n: self.w.tag(n) or "HEALTHY" for n in r["players"]})

    def _tx(self, action, pid, team):
        self.clock += timedelta(minutes=1)
        side = {"type": "team", "manager": team}
        self.log.append({"key": f"t{len(self.log) + 1}", "time": self.clock.isoformat(), "league_day": MON, "type": action,
                         "players": [{"name": self.names[pid], "action": action, "from": side if action == "drop" else None,
                                      "to": side if action == "add" else None, "player_key": f"478.p.{pid}"}]})

    def post(self, team, form, data):
        moved = list(data["dpids"]) + ([data["apid"]] if data["apid"] else []) + list(data["slots"])
        if any((form, self.names[p]) in self.fail for p in moved):
            return
        after = dict(self.rosters[team])
        after.update(data["slots"])
        for p in data["dpids"]:
            after.pop(p)
        if data["apid"]:
            after[data["apid"]] = "BN"
        il = [p for p, s in after.items() if s == "IL"]
        blocked = [p for p in il if not self.eligible(p)]
        assert len(after) - len(il) <= 15, f"{team}: {len(after) - len(il)} active after {form} {data}"
        assert len(il) <= 2, f"{team}: {len(il)} in IL after {form}"
        assert form == "commishdropplayer" or not blocked, f"{team}: {form} while {self.names[blocked[0]]} blocks it"
        assert not data["apid"] or data["apid"] in self.fa, f"{self.names[data['apid']]} is not a free agent"
        super().post(team, form, data)
        for p in data["dpids"]:
            self._tx("drop", p, team)
        if data["apid"]:
            self._tx("add", data["apid"], team)


def run_bot(w, cl, tmp_path, *, y=None, mode="on", no_id=(), started=None, fail=()):
    y = y or Strict(w, fail=fail)
    page = FormPage(y, date=MON, il_offered=[i for i in y.names if y.eligible(i)])
    b = yb.YahooBot(mode=mode, team_keys=TEAM_KEYS, out_dir=tmp_path / "shots", launcher=lambda s, d: page,
                    window_date=MON)
    b.open_session(session())
    lines = yb.resolve_player_ids(cl["lines"], [(n, int(i)) for n, i in y.ids.items() if n not in no_id])
    res = yb.apply_lines(lines, mode, y.read_roster, b, sleep=lambda s: None, confirm_reads=1, confirm_wait_s=0,
                         il_eligible_tags=w.eligible_tags, started=started)
    return res, y


def size(y, m):
    return len(y.rosters[m])


def on(y, m, name):
    return y.ids[name] in y.rosters[m]


def st(res):
    return [x.status for x in res.lines]


# =============================================================================
# C1: no drop is made for a claim whose add can't happen
# =============================================================================

def test_a_claim_on_a_voided_drop_is_held_whole_and_the_recheck_says_so_days_before():
    w, rows = make_world(), []
    enter(w, rows, "Garrett move: -Pat Garrett01")
    enter(w, rows, "Hayden move: +Pat Garrett01 -Pat Hayden02")
    assert ml.recheck(w, rows, []) == [(1, "ok"), (2, "ok")]
    rows.append({"row": "void", "entry": 1, "by": "Nick", "on": "x", "reason": "a typo"})
    (eid, why), = ml.recheck(w, rows, [])                        # Thursday, the window is Monday
    assert eid == 2 and "is on Garrett's roster" in why and "no recorded move takes him off" in why
    new, flags = ml.recheck_changes(w, rows, [], stamp="s", run_id="r")
    assert [(r["entry"], r["ok"]) for r in new] == [(2, False)]
    assert "nothing of it is made at that window" in flags[0] and "lines stop" not in flags[0]
    assert ml.recheck_changes(w, rows, new, stamp="s2", run_id="r2") == ([], [])               # said once
    card, = ml.recheck_cards(w, rows, [])["Hayden"]
    assert card["why"] == ("Pat Garrett01 won't be off Garrett's roster by then, so he can't be added. Nothing of the "
                           "plan is made, so nobody is dropped for him.")
    cl = monday(w, rows)
    assert cl["lines"] == [] and why_stopped(cl, "Hayden")["waits"] is True


def test_a_claim_on_a_stopped_teams_drop_names_that_teams_entry():
    w, rows = make_world(), []
    enter(w, rows, "Garrett move: -Pat Garrett01 IL-Sarr")
    enter(w, rows, "Hayden move: +Pat Garrett01 -Pat Hayden02")
    w.il["Garrett"] = []                                             # Sarr is gone: Garrett's order is Nick's
    w.rosters["Garrett"].remove("Alex Sarr")                         # (12-28: already up would be half done, not broken)
    cl = monday(w, rows)
    assert cl["lines"] == [] and "waits" not in why_stopped(cl, "Garrett")
    assert "Garrett's move that frees him (entry 1) isn't made there" in why_stopped(cl, "Hayden")["reason"]


def test_a_held_claim_leaves_the_teams_other_moves_alone(tmp_path):
    w, rows = make_world(), []
    enter(w, rows, "Garrett move: -Pat Garrett01")
    enter(w, rows, "Hayden move: +Pat Garrett01 -Pat Hayden02")
    enter(w, rows, "Hayden move: +Bane -Pat Hayden03")
    rows.append({"row": "void", "entry": 1, "by": "Nick", "on": "x", "reason": "a typo"})
    cl = monday(w, rows)
    assert texts(cl) == ["Hayden: drop Pat Hayden03", "Hayden: add Desmond Bane"]
    res, y = run_bot(w, cl, tmp_path)
    assert st(res) == ["applied", "applied"] and on(y, "Hayden", "Pat Hayden02") and size(y, "Hayden") == 17


def test_the_drop_that_frees_a_player_comes_before_the_drop_made_for_him(tmp_path):
    w, rows = make_world(), []                                     # Nick's lines would sort first
    enter(w, rows, "Benton move: +Bane -Pat Benton01")
    enter(w, rows, "Nick move: +Pat Benton01 -Pat Nick01")
    cl = monday(w, rows)
    assert texts(cl) == ["Benton: drop Pat Benton01", "Nick: drop Pat Nick01", "Nick: add Pat Benton01",
                         "Benton: add Desmond Bane"]
    assert [x.get("after") for x in cl["lines"]] == [None, [1], [1], None]
    res, y = run_bot(w, cl, tmp_path)
    assert st(res) == ["applied"] * 4 and res.short == []


def test_when_the_freeing_drop_fails_nobody_is_dropped_for_him(tmp_path):
    w, rows = make_world(), []
    enter(w, rows, "Garrett move: +Bane -Pat Garrett01")
    enter(w, rows, "Benton move: +Pat Garrett01 -Pat Benton02")
    enter(w, rows, "Benton move: +Miles Bridges -Pat Benton03")
    cl = monday(w, rows)
    res, y = run_bot(w, cl, tmp_path, fail=[("commishdropplayer", "Pat Garrett01")])
    got = {(x.team, x.player): (x.status, x.reason) for x in res.lines}
    assert got[("Garrett", "Pat Garrett01")][0] == "stopped"
    assert got[("Benton", "Pat Benton02")][0] == "stopped" and "depends on it" in got[("Benton", "Pat Benton02")][1]
    assert got[("Benton", "Pat Garrett01")][0] == "stopped"
    assert got[("Benton", "Miles Bridges")][0] == "applied"         # his other claim goes on
    assert size(y, "Benton") == 15 and on(y, "Benton", "Pat Benton02") and res.short == []


def test_a_chat_claims_add_is_checked_before_its_drop(tmp_path):
    w, rows = make_world(), []
    enter(w, rows, "Hayden move: +Bane -Pat Hayden02")
    cl = monday(w, rows)
    y = Strict(w)
    y.fa.discard(y.ids["Desmond Bane"])
    y.rosters["Benton"][y.ids["Desmond Bane"]] = "BN"                # someone added him in Yahoo first
    res, y = run_bot(w, cl, tmp_path, y=y)
    assert st(res) == ["stopped", "stopped"] and y.posts == [] and on(y, "Hayden", "Pat Hayden02")
    assert "nobody was dropped for it" in res.lines[0].reason and "not tried" in res.lines[1].reason


def test_a_dry_run_walks_a_claim_on_a_player_whose_drop_it_only_walked(tmp_path):
    w, rows = make_world(), []
    enter(w, rows, "Garrett move: +Bane -Pat Garrett01")
    enter(w, rows, "Benton move: +Pat Garrett01 -Pat Benton02")
    res, y = run_bot(w, monday(w, rows), tmp_path, mode="dry_run")
    assert set(st(res)) == {"dry_run"} and y.posts == []


def test_an_add_that_fails_after_the_drop_stops_the_team_and_heads_the_issue(tmp_path):
    w, rows = make_world(), []
    enter(w, rows, "Hayden move: +Bane -Pat Hayden02")
    enter(w, rows, "Hayden move: +Miles Bridges -Pat Hayden03")
    cl = monday(w, rows)
    res, y = run_bot(w, cl, tmp_path, fail=[("commishaddplayer", "Desmond Bane")])
    assert [(x["dropped"], x["adds"]) for x in res.short if "Bane" in x["adds"][0]] == [("Pat Hayden02", ["Desmond Bane"])]
    assert res.lines[-1].status == "not_reached"
    d = res.to_dict()
    record = {"week": 4, "window": MON, "mode": "on", "phase": "window", "status": "done", "started_at": None,
              "lines": [dict(x, text=cl["lines"][i]["text"]) for i, x in enumerate(d["lines"])], "short": d["short"]}
    body = ba.issue_body(record, run_url="RUN", repo_url="REPO")
    assert body.startswith("**Hayden is a player short: Pat Hayden02 was dropped, and Desmond Bane was not added")
    assert "short" not in yb.ApplyResult(mode="on", lines=[]).to_dict()


def test_a_blocked_teams_clearing_drop_is_checked_through_the_api(tmp_path):
    def week():
        w, rows = make_world(), []
        w.rosters["Garrett"].remove("Pat Garrett15")                 # an open active spot
        enter(w, rows, "Garrett move: +Bane -Alex Sarr")            # Sarr sits in the IL slot...
        healthy(w, "Alex Sarr")                                      # ...and is healthy by Monday
        return w, monday(w, rows)
    w, cl = week()
    assert [(x["phase"], x.get("unblock")) for x in cl["lines"]] == [("drop_from_il", True), ("add", None)]
    res, y = run_bot(w, cl, tmp_path)
    assert st(res) == ["applied", "applied"] and "on no other team's roster (API)" in res.lines[0].reason
    w, cl = week()
    y = Strict(w)
    y.fa.discard(y.ids["Desmond Bane"])
    y.rosters["Benton"][y.ids["Desmond Bane"]] = "BN"
    res, y = run_bot(w, cl, tmp_path, y=y)
    assert res.lines[0].status == "stopped" and on(y, "Garrett", "Alex Sarr") and "Benton's roster" in res.lines[0].reason


# =============================================================================
# C4, C5, C10: a blocked team
# =============================================================================

def blocked_world(txs=(), when=TUE):
    w = make_world(now=when, txs=txs, il_week=4)
    healthy(w, "Alex Sarr")
    w.window_tags = lambda wk: {"run_id": "rT", "taken_at": "2026-11-09T18:00:00-08:00",
                                "tags": {"rostered": {"Tyrese Haliburton": "O", "Chet Holmgren": "O",
                                                      "Paolo Banchero": "OFS"}}}
    w.close_il = lambda wk: w.il
    w.yahoo_max_adds = 6
    return w


def drop_tx(name, manager, key="t1"):
    return {"key": key, "time": at(MON, 9).isoformat(), "league_day": MON, "type": "drop",
            "players": [{"name": name, "action": "drop", "from": {"type": "team", "manager": manager}, "to": None}]}


def test_a_blocked_teams_plain_drop_is_on_the_checklist_and_its_claim_isnt(tmp_path):
    w, rows = make_world(), []
    enter(w, rows, "Garrett move: +Bane -Pat Garrett02")
    enter(w, rows, "Garrett move: -Pat Garrett01")
    enter(w, rows, "Hayden move: +Pat Garrett01 -Pat Hayden02")
    healthy(w, "Alex Sarr")
    cl = monday(w, rows)
    assert texts(cl) == ["Garrett: drop Pat Garrett01", "Hayden: drop Pat Hayden02", "Hayden: add Pat Garrett01"]
    s, = cl["stopped"]
    assert s["team"] == "Garrett" and s["entries"] == [1] and "rule 3" in s["reason"]
    res, y = run_bot(w, cl, tmp_path)
    assert st(res) == ["applied"] * 3 and on(y, "Garrett", "Pat Garrett02")


def test_with_only_a_plain_drop_a_blocked_team_isnt_stopped_at_all():
    w, rows = make_world(), []
    enter(w, rows, "Garrett move: -Pat Garrett01")
    healthy(w, "Alex Sarr")
    cl = monday(w, rows)
    assert texts(cl) == ["Garrett: drop Pat Garrett01"] and cl["stopped"] == []


def test_a_blocked_teams_claim_carries_though_its_drop_was_made_and_never_drops_twice():
    rows = []
    enter(make_world(), rows, "Garrett move: +Bane -Pat Garrett01")
    w = blocked_world(txs=[drop_tx("Pat Garrett01", "Garrett")])
    new, rep = ml.verify(w, rows, [], run_id="r")
    c = next(r for r in new if r["row"] == "state")
    assert c["state"] == "carried" and c["dropped"] == ["Pat Garrett01"] and c["transactions"] == ["t1"]
    assert rep["missing"] == []
    e, = ml.entries(rows, new)
    assert e["parsed"]["drop"] == [] and e["first_parsed"]["drop"] == ["Pat Garrett01"] and rows[0]["parsed"]["drop"]
    w.rosters["Garrett"].remove("Pat Garrett01")                     # the sync after it
    w.tags["Alex Sarr"], w._tag_idx = "O", None
    assert ml.recheck(w, rows, new) == [(1, "ok")]
    w.now, w.il_week = at("2026-11-16", 0, 5), 5
    assert texts(ml.checklist(w, rows, new, 5)) == ["Garrett: add Desmond Bane"]
    w.transactions = w.transactions + [{"key": "t9", "time": at("2026-11-16", 1).isoformat(), "league_day": "2026-11-16",
                                        "type": "add", "players": [{"name": "Desmond Bane", "action": "add", "from": None,
                                                                    "to": {"type": "team", "manager": "Garrett"}}]}]
    w.now = at("2026-11-17", 0, 10)
    done, rep = ml.verify(w, rows, new, run_id="r2")
    a = next(r for r in done if r["row"] == "state")
    assert a["state"] == "applied" and a["transactions"] == ["t1", "t9"]


def test_a_claim_that_depends_on_a_carried_one_carries_too_and_so_on_down():
    w0, rows = make_world(), []
    enter(w0, rows, "Garrett move: +Bane -Pat Garrett01")            # 1: blocked on Monday
    enter(w0, rows, "Benton move: +Pat Garrett01 -Pat Benton02")     # 2: claims the player 1 drops
    enter(w0, rows, "Hayden move: +Pat Benton02 -Pat Hayden02")      # 3: claims the player 2 drops
    enter(w0, rows, "Nick move: +Miles Bridges -Pat Nick01")         # 4: depends on nothing
    w = blocked_world()
    # before the window: the re-check and the checklist hold the same three
    pre = make_world()
    healthy(pre, "Alex Sarr")
    assert [e for e, why in ml.recheck(pre, rows, []) if why != "ok"] == [2, 3]
    cl = monday(pre, rows)
    assert texts(cl) == ["Nick: drop Pat Nick01", "Nick: add Miles Bridges"]
    assert {s["team"] for s in cl["stopped"]} == {"Garrett", "Benton", "Hayden"}
    new, rep = ml.verify(w, rows, [], run_id="r")
    by = {r["entry"]: r for r in new if r["row"] == "state"}
    assert [by[i]["state"] for i in (1, 2, 3, 4)] == ["carried", "carried", "carried", "missing"]
    assert by[2]["waits_on"] == 1 and by[3]["waits_on"] == 2 and by[2]["window"] == "2026-11-16"
    assert "the week 3 add stays used" in by[2]["why"]
    fa = ml.pool(w, ml.live(w, ml.entries(rows), new))
    assert not {"Desmond Bane", "Pat Garrett01", "Pat Benton02"} & set(fa)          # still reserved
    item = ml.feed_item(ml.entries(rows, new)[1], "pending", at("2026-11-05"), date(2026, 11, 16))
    assert item["state"] == "Carried" and "waits for another move" in item["note"]
    # the next window, valid again: all three, in the one order
    w.tags["Alex Sarr"], w._tag_idx = "O", None
    w.now, w.il_week = at("2026-11-16", 0, 5), 5
    assert texts(ml.checklist(w, rows, new, 5)) == [
        "Garrett: drop Pat Garrett01", "Benton: drop Pat Benton02", "Hayden: drop Pat Hayden02",
        "Hayden: add Pat Benton02", "Garrett: add Desmond Bane", "Benton: add Pat Garrett01"]


def test_a_dependent_claim_waits_while_rule_16_cant_say_yet():
    rows = []
    w0 = make_world()
    enter(w0, rows, "Garrett move: +Bane -Pat Garrett01")
    enter(w0, rows, "Benton move: +Pat Garrett01 -Pat Benton02")
    w = blocked_world()
    w.close_il, w.il_week = (lambda wk: None), 3
    new, rep = ml.verify(w, rows, [], run_id="r")
    assert [r for r in new if r["row"] == "state"] == [] and len(rep["pending"]) == 2


def test_a_drop_of_a_claimed_player_carries_with_his_claim():
    w0, rows = make_world(), []
    enter(w0, rows, "Garrett move: +Bane -Pat Garrett01")
    enter(w0, rows, "Garrett move: -Bane")
    enter(w0, rows, "Hayden move: +Bane -Pat Hayden02")
    new, _ = ml.verify(blocked_world(), rows, [], run_id="r")
    assert [r["state"] for r in new if r["row"] == "state"] == ["carried"] * 3


# =============================================================================
# C6, C9: the order
# =============================================================================

def test_the_order_is_written_once():
    assert yb.CHECKLIST_PHASE_ORDER is ml.CHECKLIST_ORDER and yb.UNBLOCK_PHASE_ORDER is ml.UNBLOCK_ORDER
    assert set(ml.PHASE_TEXT) == set(ml.PHASES)
    assert set(yb.BOT_ACTION_FOR_PHASE) | set(yb.PERSON_PHASES) == set(ml.CHECKLIST_ORDER)


@pytest.mark.parametrize("posted", [
    ["Hayden move: +Bane IL+Pat Hayden01 -Holmgren"],
    ["Hayden move: -Holmgren", "Hayden move: +Bane IL+Pat Hayden01"],
    ["Hayden move: IL+Pat Hayden01 -Holmgren", "Hayden move: +Bane"],
])
def test_an_il_player_is_dropped_to_make_room_for_a_newly_hurt_one(tmp_path, posted):
    w, rows = make_world(), []                                      # both of Hayden's IL slots are full
    for t in posted:
        enter(w, rows, t)
    cl = monday(w, rows)
    assert texts(cl) == ["Hayden: drop Chet Holmgren (from his IL slot)", "Hayden: move Pat Hayden01 into an IL slot",
                         "Hayden: add Desmond Bane"]
    res, y = run_bot(w, cl, tmp_path)
    assert st(res) == ["applied"] * 3
    assert_the_plan_agrees(tmp_path, rows, w, y)


def test_a_full_il_with_no_drop_is_still_refused():
    refused(make_world(), [], "Hayden move: +Bane IL+Pat Hayden01", "IL slots are full")


def test_claimed_given_up_and_claimed_again(tmp_path):
    w, rows = make_world(), []
    for t in ("Nick move: +Bane -Pat Nick01", "Nick move: -Bane", "Hayden move: +Bane -Pat Hayden02"):
        enter(w, rows, t)
    cl = monday(w, rows)
    assert texts(cl) == ["Nick: drop Pat Nick01", "Nick: add Desmond Bane", "Nick: drop Desmond Bane (just added; rule 12)",
                         "Hayden: drop Pat Hayden02", "Hayden: add Desmond Bane"]
    res, y = run_bot(w, cl, tmp_path)
    assert st(res) == ["applied"] * 5 and size(y, "Hayden") == 17
    assert_the_plan_agrees(tmp_path, rows, w, y)
    w.transactions, w.now, w.il_week = y.log, TUE, 4
    new, rep = ml.verify(w, rows, [], run_id="r")
    assert rep["conflict"] == [] and [r["state"] for r in new if r["row"] == "state"] == ["applied"] * 3


def test_an_add_by_a_team_the_ledger_never_gave_him_to_is_still_a_conflict():
    w, rows = make_world(), []
    enter(w, rows, "Nick move: +Bane -Pat Nick01")
    w.transactions = [{"key": "t1", "time": at(MON, 1).isoformat(), "league_day": MON, "type": "add", "players": [
        {"name": "Desmond Bane", "action": "add", "from": None, "to": {"type": "team", "manager": "Hayden"}}]}]
    w.now, w.il_week = TUE, 4
    _new, rep = ml.verify(w, rows, [], run_id="r")
    assert len(rep["conflict"]) == 1


def test_a_claim_may_name_the_player_claimed_before_as_its_drop(tmp_path):
    w, rows = make_world(), []                                      # the plan always took it; the ledger refused
    enter(w, rows, "Hayden move: +Bane -Pat Hayden02")
    enter(w, rows, "Hayden move: +Miles Bridges -Bane")
    res, y = run_bot(w, monday(w, rows), tmp_path)
    assert set(st(res)) == {"applied"} and on(y, "Hayden", "Miles Bridges") and not on(y, "Hayden", "Desmond Bane")
    assert_the_plan_agrees(tmp_path, rows, w, y)


def test_two_blockers_one_swapped_one_activated_are_in_the_bots_order():
    w = make_world(il={"Nick": ["Paolo Banchero", "Anthony Edwards"], "Hayden": [], "Garrett": [], "Benton": []},
                   tags={"Pat Nick01": "O"})
    rows = []
    enter(w, rows, "Nick move: IL-Edwards -Pat Nick02")
    enter(w, rows, "Nick move: IL-Banchero -Pat Nick03")
    enter(w, rows, "Nick move: IL+Pat Nick01")
    for n in ("Paolo Banchero", "Anthony Edwards"):
        healthy(w, n)
    yb.check_lines(monday(w, rows)["lines"])                         # it raised, and the whole window with it


# =============================================================================
# the four readers on weeks nobody chose
# =============================================================================

def assert_the_plan_agrees(tmp_path, rows, w, y):
    """roster_plan's own reading of the same entries (known_moves, _apply_known) ends on the same rosters."""
    (tmp_path / "config").mkdir(exist_ok=True)
    (tmp_path / "config" / "MOVE_LEDGER.json").write_text(json.dumps({"schema": 1, "rows": rows}), encoding="utf-8")
    known = ml.known_moves(tmp_path, now=at("2026-11-08")).get(4, {})
    state = {m: {"active": [n for n in w.rosters[m] if n not in w.il[m]], "il": list(w.il[m])} for m in M}
    players = PlayerIndex({n: True for n in w.universe})
    for m in M:
        if m in known:
            rp._apply_known(state, m, known[m], 4, players, {"il_slots": 2, "active_spots": 15})
    for m in M:
        r = y.read_roster(m)
        assert set(state[m]["il"]) == set(r["il"]), m
        assert set(state[m]["active"]) == set(r["players"]) - set(r["il"]), m


def a_week(rng, w):
    """Up to nine entries the ledger takes, claims of each other's dropped players among them."""
    rows, tries = [], 0
    while len(rows) < 9 and tries < 40:
        tries += 1
        m = rng.choice(M)
        coming = ml.simulate(w, ml.live(w, ml.entries(rows), []), 4, strict=set())["teams"][m]
        fa = [n for n, by in ml.pool(w, ml.live(w, ml.entries(rows), [])).items()]
        freed = [n for n, by in ml.pool(w, ml.live(w, ml.entries(rows), [])).items() if by]
        bits = []
        if rng.random() < 0.75 and fa:
            bits.append("+" + rng.choice(freed if freed and rng.random() < 0.6 else fa))
        if rng.random() < 0.75:
            bits.append("-" + rng.choice(coming.active if rng.random() < 0.8 or not coming.il else coming.il))
        # (a player activated and then put back by a later entry of the same window stops his team, as before)
        if rng.random() < 0.3:
            bits.append("IL+" + rng.choice([n for n in coming.active if n not in w.il[m]]))
        if rng.random() < 0.25 and coming.il:
            bits.append("IL-" + rng.choice(coming.il))
        if not bits:
            continue
        try:
            rows.append(ml.make_entry(w, f"{m} move: {' '.join(bits)}", rows, []))
        except ml.EntryRefused:
            continue
    return rows


def rich_world():
    """test_move_ledger's league with a few more tagged players and free agents, so weeks fill up."""
    w = make_world(tags={f"Pat {m}{i:02d}": "O" for m in M for i in (1, 2, 3)})
    more = [f"Wire {i}" for i in range(12)]
    w.playerlist = w.playerlist + more
    w.universe = w.playerlist
    return w


@pytest.mark.parametrize("seed", [*range(20), 2050])       # 2050: a later entry's activation took an earlier one's slot
def test_any_week_the_ledger_takes_is_made_line_by_line(tmp_path, seed):
    rng = random.Random(seed)
    w = rich_world()
    rows = a_week(rng, w)
    assert ml.recheck(w, rows, []) == [(r["id"], "ok") for r in rows]
    cl = monday(w, rows)
    assert cl["stopped"] == []
    res, y = run_bot(w, cl, tmp_path)                                # Strict refuses what Yahoo would
    assert set(st(res)) <= {"applied"} and res.short == [] and res.aborted == ""
    assert_the_plan_agrees(tmp_path, rows, w, y)
    w.transactions, w.now, w.il_week = y.log, TUE, 4
    w.il = {m: y.read_roster(m)["il"] for m in M}
    new, rep = ml.verify(w, rows, [], run_id="r")
    assert {r["state"] for r in new if r["row"] == "state"} <= {"applied"}, rep


@pytest.mark.parametrize("seed", [*range(20), 3021, 3043, 9045])   # a clearing drop that waits; one whose room a later add needs
def test_whatever_goes_wrong_no_drop_is_made_for_a_claim_that_cant_happen(tmp_path, seed):
    rng = random.Random(1000 + seed)
    w = rich_world()
    rows = a_week(rng, w)
    hurt = [n for m in M for n in w.il[m]]
    for n in rng.sample(hurt, 2):
        healthy(w, n)                                                # healthy by Monday: his team is blocked
    cl = monday(w, rows)
    drops = [x["player"] for x in cl["lines"] if x["phase"] in ml.DROP_PHASES]
    fail = [("commishdropplayer", n) for n in drops if rng.random() < 0.25]
    res, y = run_bot(w, cl, tmp_path, fail=fail)
    assert res.aborted == ""
    # a team is left short only by a surprise of its OWN on Yahoo's page, never by another team's
    own = {x.team for x in res.lines if ("commishdropplayer", x.player) in fail and x.phase in ml.DROP_PHASES}
    assert {x["team"] for x in res.short} <= own
    before = {m: len(w.rosters[m]) for m in M}
    for m in M:
        plain = sum(1 for r in rows if r["parsed"]["manager"] == m and ml._only_drops(r))
        fills = sum(1 for r in rows if r["parsed"]["manager"] == m and r["parsed"]["add"] and not r["parsed"]["drop"])
        acts = sum(1 for r in rows if r["parsed"]["manager"] == m and r["parsed"]["drop"] and not r["parsed"]["add"]) - plain
        if m not in own:
            assert before[m] - plain - acts <= size(y, m) <= before[m] + fills


# =============================================================================
# C11: a player whose game has started
# =============================================================================

def test_a_started_players_drop_is_not_tried_and_says_tomorrow(tmp_path):
    w, rows = make_world(), []
    enter(w, rows, "Hayden move: +Bane -Pat Hayden02")
    enter(w, rows, "Hayden move: +Miles Bridges -Pat Hayden03")
    tip = at(MON, 16)
    w.started = lambda n, now: tip if n == "Pat Hayden02" and now >= tip else None
    assert len(monday(w, rows)["lines"]) == 4                       # 12:05 AM: nothing has started
    cl = monday(w, rows, when=at(MON, 16, 5))
    assert texts(cl) == ["Hayden: drop Pat Hayden03", "Hayden: add Miles Bridges"]
    assert "until tomorrow" in why_stopped(cl, "Hayden")["reason"] and why_stopped(cl, "Hayden")["waits"]
    early = monday(make_world(), rows)                              # a list built before his tip, run after it
    res, y = run_bot(w, early, tmp_path, started=lambda n: w.started(n, at(MON, 16, 5)))
    got = {x.player: x.status for x in res.lines}
    assert got == {"Pat Hayden02": "stopped", "Pat Hayden03": "applied", "Desmond Bane": "stopped",
                   "Miles Bridges": "applied"}
    assert "until tomorrow" in next(x.reason for x in res.lines if x.player == "Pat Hayden02")


def test_a_trade_with_a_started_player_waits_too():
    w, rows = make_world(), []
    enter(w, rows, "Trade: Benton gets Pat Nick01; Nick gets Pat Benton01")
    w.started = lambda n, now: at(MON, 16) if n == "Pat Benton01" else None
    cl = monday(w, rows, when=at(MON, 16, 5))
    assert cl["lines"] == [] and {s["team"] for s in cl["stopped"]} == {"Nick", "Benton"}


def test_started_games_reads_his_own_teams_tip():
    sched = {"games": [{"date": MON, "home": "BOS", "away": "NYK", "tip_utc": "2026-11-10T00:00:00Z"},
                       {"date": MON, "home": "LAL", "away": "DEN", "tip_utc": "2026-11-10T03:00:00Z"}]}
    f = ml.started_games(sched, {"A": "BOS", "B": "LAL", "C": None, "D": "MIA"}.get)
    assert f("A", at(MON, 15, 59)) is None and f("A", at(MON, 16)) == at(MON, 16)
    assert f("B", at(MON, 16)) is None and f("C", at(MON, 20)) is None and f("D", at(MON, 20)) is None


# =============================================================================
# C2, C19, C20: the bot
# =============================================================================

def test_a_trade_agreed_by_the_deadline_is_approved_in_the_window_after_it(tmp_path):
    import test_tr1_trades as T1
    y = T1.TradeYahoo()
    b, page, _ = T1.trade_bot(tmp_path / "a", y)
    agreed = date.fromisoformat(T1.ENTRY["claimed_at"][:10])
    res = T1.apply(T1.LINES, "on", y, b, T1.ctx(deadline=agreed))     # the window is days after it (rule 13)
    assert ("trade", "77") in page.submits and [x.status for x in res.lines] == ["applied"] * 5
    y = T1.TradeYahoo()
    b, page, _ = T1.trade_bot(tmp_path / "b", y)
    res = T1.apply(T1.LINES, "on", y, b, T1.ctx(deadline=agreed - timedelta(days=1)))
    assert ("trade", "77") not in page.submits and "after the trade deadline" in res.lines[1].reason


def test_one_pending_trade_that_wont_read_doesnt_stop_a_good_one(tmp_path):
    good = yb.PendingTrade(trade_id="7", teams=(TEAM_KEYS["Nick"], TEAM_KEYS["Garrett"]), gets={}, text="good")

    class Page:
        blocked, dialogs = [], []

        def __init__(self):
            self.u = ""

        def goto(self, url):
            self.u = url

        def url(self):
            return self.u

        def has(self, sel):
            return True

        def has_text(self, t):
            return False

        def content(self):
            return self.u.rsplit("=", 1)[-1] if "=" in self.u else self.u.rsplit("/", 1)[-1]

        def screenshot(self, p):
            Path(p).write_bytes(b"PNG")

        def close(self):
            pass

    def reader(html, keys):
        if html == "5":
            raise yb.PageMismatch("Yahoo's View Trade page shows 3 sides, not 2")
        return [good]
    b = yb.YahooBot(mode="on", team_keys=TEAM_KEYS, out_dir=tmp_path, launcher=lambda s, d: Page(), window_date=MON,
                    trade_mode="on", trade_pages=dict(yb.TRADE_PAGES, reader=reader), trade_team="Nick")
    b.open_session(session())
    assert b.pending_trades(["5", "7"]) == [good]
    assert list(b.unread_trades) == ["5"] and "3 sides" in b.unread_trades["5"]


def test_a_player_with_no_id_costs_his_own_move_only(tmp_path):
    w, rows = make_world(), []
    enter(w, rows, "Hayden move: +Bane -Pat Hayden02")
    enter(w, rows, "Garrett move: +Miles Bridges -Pat Garrett02")
    res, y = run_bot(w, monday(w, rows), tmp_path, no_id=["Desmond Bane"])
    assert {(x.team, x.status) for x in res.lines} == {("Hayden", "stopped"), ("Garrett", "applied")}
    assert "Desmond Bane has no Yahoo id" in res.lines[0].reason and on(y, "Hayden", "Pat Hayden02")


def test_a_queued_add_with_no_id_gives_way_to_its_backup(tmp_path):
    w, rows = make_world(), []
    w.commissioner = "Nick"
    rows.append(ml.make_queue(w, "Nick queue: +Bane -Pat Nick01; if gone: +Miles Bridges", rows, []))
    res, y = run_bot(w, monday(w, rows), tmp_path, no_id=["Desmond Bane"])
    assert {x.player: x.status for x in res.lines} == {"Pat Nick01": "applied", "Desmond Bane": "stopped",
                                                       "Miles Bridges": "applied"}


def test_a_queued_add_whose_drop_isnt_made_uses_its_backup():
    w, rows = make_world(), []
    w.commissioner = "Nick"
    enter(w, rows, "Garrett move: +Anthony Black -Pat Garrett01")
    rows.append(ml.make_queue(w, "Nick queue: +Pat Garrett01 -Pat Nick01; if gone: +Miles Bridges", rows, []))
    healthy(w, "Alex Sarr")                                          # Garrett is blocked
    cl = monday(w, rows)
    assert [(x["player"], x.get("queue")) for x in cl["lines"]] == [("Pat Nick01", 1), ("Miles Bridges", 1)]
    assert cl["queue"]["accepted"][0]["used"] == "backup" and "isn't made there" in cl["queue"]["accepted"][0]["primary_refused"]


def test_a_trade_with_one_side_stopped_is_off_the_list_whole():
    w, rows = make_world(), []
    enter(w, rows, "Trade: Nick gets Pat Benton01; Benton gets Pat Nick01")
    w.rosters["Benton"].remove("Pat Benton01")
    cl = monday(w, rows)
    assert cl["lines"] == [] and why_stopped(cl, "Benton")["reason"].startswith("the trade with Nick isn't made")


def test_the_issue_names_the_moves_the_window_couldnt_make():
    rec = {"week": 4, "window": MON, "mode": "on", "phase": "window", "status": "done", "started_at": None, "lines": [],
           "checklist_not_made": [{"team": "Hayden", "entries": [2], "reason": "because"}]}
    assert "- Hayden, entry 2: because" in ba.issue_body(rec, run_url="R", repo_url="R")


# =============================================================================
# C12: picks match within each draft
# =============================================================================

@pytest.mark.parametrize("a,b,ok", [
    ([], [], True), ([2027], [2027], True), ([2027, 2028], [2028, 2027], True), ([2027, 2027], [2027, 2027], True),
    ([2027], [2028], False), ([2027, 2028], [2027, 2027], False), ([2027, 2027], [2027], False), ([2027], [], False)])
def test_picks_match_within_each_draft(a, b, ok):
    assert (tp.uneven_picks({"Nick": a, "Hayden": b}) == "") is ok


def test_the_ledger_refuses_a_2027_pick_for_a_2028_pick():
    with pytest.raises(ml.EntryRefused) as e:
        ml.parse("Trade: Nick gets Tatum, 2027 1st (Hayden); Hayden gets Brown, 2028 1st (Nick)", M)
    assert "within each draft" in str(e.value) and "2028 draft" in str(e.value)
    assert ml.parse("Trade: Nick gets Tatum, 2027 1st (Hayden), 2028 2nd (Hayden); "
                    "Hayden gets Brown, 2028 1st (Nick), 2027 9th (Nick)", M)["kind"] == "trade"


# =============================================================================
# C16, C18: the injury entries
# =============================================================================

WEEK_SCHED = {"weeks": [{"week": 10, "start_date": "2026-12-28", "end_date": "2027-01-03"},
                        {"week": 11, "start_date": "2027-01-04", "end_date": "2027-01-10"}]}


def sched_file(p, days):
    p.write_text(json.dumps({"games": [{"date": d, "home": "ATL", "away": "BOS", "tip_utc": None} for d in days]}),
                 encoding="utf-8")


def test_an_out_day_still_to_come_is_refused_when_he_plays_before_it():
    games = {"ATL": [date(2026, 12, 28), date(2026, 12, 30), date(2027, 1, 1)]}
    chk = lambda out, today: ie.check_out_day("ATL", out, WEEK_SCHED, games, today)
    with pytest.raises(ie.EntryRefused) as e:
        chk(date(2026, 12, 31), date(2026, 12, 23))
    assert "Mon 12-28, Wed 12-30" in str(e.value) and "after Wed 12-30's game" in str(e.value)
    chk(date(2026, 12, 28), date(2026, 12, 23))                    # the week's first day: nothing before it
    chk(date(2026, 12, 31), date(2026, 12, 31))                    # out from today: the usual entry
    chk(date(2026, 12, 31), date(2026, 12, 31) + timedelta(days=1))
    with pytest.raises(ie.EntryRefused):
        chk(date(2026, 12, 31), date(2026, 12, 30))


def test_the_desk_command_refuses_it_and_reads_the_refetched_schedule(tmp_path):
    import overrides as ov
    (tmp_path / "config").mkdir()
    (tmp_path / "data").mkdir()
    (tmp_path / "config" / "SCHEDULE.json").write_text(json.dumps(WEEK_SCHED), encoding="utf-8")
    (tmp_path / "config" / "INJURY_OVERRIDES.json").write_text(json.dumps({"players": []}), encoding="utf-8")
    sched_file(tmp_path / "data" / "nba_schedule_2026-27.json", ["2026-12-28", "2027-01-04", "2027-01-06"])
    sched_file(tmp_path / "data" / "nba_schedule_2026-27.refetched.json",
               ["2026-12-28", "2027-01-04", "2027-01-06", "2027-01-09"])            # the NBA added one

    class Ref:
        rostered = ["Trae Young"]

        def resolve(self, n):
            return n

        def team_for(self, n):
            return "ATL", "made up"
    now = at("2026-12-27")
    kw = dict(today=now.date(), reference=Ref(), now=now)
    _b, e, _s = ov.prepare_add(tmp_path, "Trae Young", "2026-12-28", "2027-01-06", **kw)
    assert (e["return_games"], e["total_week_games"]) == (2, 3)
    with pytest.raises(ie.EntryRefused, match="still to come"):
        ov.prepare_add(tmp_path, "Trae Young", "2026-12-30", "2027-01-06", **kw)


def test_a_game_the_nba_moved_since_is_a_warning_not_a_failure():
    e = {"player_name": "Trae Young", "nba_team": "ATL", "out_weeks": [10], "return_week": 11, "return_games": 1,
         "total_week_games": 2, "return_date": "2027-01-06"}
    games = {"ATL": [date(2027, 1, 4), date(2027, 1, 6), date(2027, 1, 9)]}
    fail, warn = ie.shape_problems(dict(e, updated_at="2026-12-20T10:00:00-08:00"), WEEK_SCHED, games, date(2026, 12, 23))
    assert fail == [] and len(warn) == 2
    fail, _ = ie.shape_problems(e, WEEK_SCHED, games, date(2026, 12, 23))       # a hand edit: still a failure
    assert len(fail) == 2


def test_the_integrity_check_reads_the_schedule_every_reader_reads(tmp_path, monkeypatch):
    import verify_project_integrity as vi
    from modules import nba_reference as nr

    class Ref:
        def __init__(self, base):
            pass

        def resolve(self, n):
            return n

        def in_league_files(self, n):
            return True
    monkeypatch.setattr(nr, "Reference", Ref)
    (tmp_path / "config").mkdir()
    (tmp_path / "data").mkdir()
    (tmp_path / "config" / "SCHEDULE.json").write_text(json.dumps(WEEK_SCHED), encoding="utf-8")
    sched_file(tmp_path / "data" / "nba_schedule_2026-27.json", ["2027-01-04", "2027-01-06"])
    sched_file(tmp_path / "data" / "nba_schedule_2026-27.refetched.json", ["2027-01-04", "2027-01-06", "2027-01-09"])
    e = {"player_name": "Trae Young", "nba_team": "ATL", "out_weeks": [10], "return_week": 11, "return_games": 2,
         "total_week_games": 3, "return_date": "2027-01-06"}
    assert vi._check_override_entries({"players": [e]}, [], today=date(2026, 12, 23), base=tmp_path) == []
