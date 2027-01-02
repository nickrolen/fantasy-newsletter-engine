"""S5: the move ledger and the phone entries take "+X to IL" -- AR3's honest
stash as a chat claim (claude/HANDOFF_S5_STASH_CLAIMS_2026-12-01.md).

The form: "<Manager> move: +<add> to IL", one part only; parsed as
"add_il": [X] beside add / drop / il_place / il_activate (old rows have none).
The slot must be open by the ledger's own facts -- Yahoo's IL now minus the
IL- parts recorded for that window (Nick, 12-01: "recorded slots only"); a
returner the plan would bring back is named in the refusal with the entry to
post first. Rule 2: a claim needs an injury entry out the whole joining week;
at the window his Yahoo tag alone decides.

Made-up players only, on a world built in memory (move_ledger.World); the
ledger files are written in tmp_path. The calendar is the real 2026-27 one
(week 3: 11-02, week 4's window Mon 11-09), as tests/test_roster_plan.py's.
"""
import json
import sys
from datetime import date, datetime, time
from pathlib import Path
from zoneinfo import ZoneInfo

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))

from modules import move_ledger as ml                  # noqa: E402
from modules import phone_entries as pe                # noqa: E402

LA = ZoneInfo("America/Los_Angeles")
M = ["Nick", "Hayden", "Garrett", "Benton"]
WEEKS = {2: (date(2026, 10, 26), date(2026, 11, 1)), 3: (date(2026, 11, 2), date(2026, 11, 8)),
         4: (date(2026, 11, 9), date(2026, 11, 15)), 5: (date(2026, 11, 16), date(2026, 11, 22))}
FREE = ["Hurt Star", "Q Guy", "Fit Guy", "Wire One", "Wire Two", "Wire Three"]
ENTRIES = {
    "Hurt Star": {"player_name": "Hurt Star", "out_weeks": [2, 3, 4, 5, 6], "return_date": "2026-11-30",
                  "return_week": 7},
    "Long Out": {"player_name": "Long Out", "out_weeks": list(range(2, 11)), "return_date": "2027-01-05",
                 "return_week": 11},
    "Back Soon": {"player_name": "Back Soon", "out_weeks": [2, 3], "return_date": "2026-11-06",
                  "return_week": 3},
    "Also Out": {"player_name": "Also Out", "out_weeks": list(range(2, 11)), "return_date": "2027-01-05",
                 "return_week": 11},
}
WINDOW = date(2026, 11, 9)
NOW = datetime(2026, 11, 5, 12, 0, tzinfo=LA)              # Thursday, week 3: a claim joins 11-09
AFTER = datetime(2026, 11, 10, 0, 5, tzinfo=LA)


def at(day, hh=12, mm=0):
    return datetime.combine(date.fromisoformat(day), time(hh, mm), tzinfo=LA)


def roster(m):
    return [f"{m}_{j}" for j in range(15)]


def make_world(il=("Long Out",), now=NOW, tags=None, entries=("Hurt Star", "Long Out", "Back Soon", "Also Out"),
               txs=(), il_after=None, il_week=3, yahoo=None):
    """Nick: 15 active (Nick_0 .. Nick_14) plus his IL occupants `il`; the
    others 15 active and an empty IL. Tags: the IL occupants and Hurt Star O,
    Back Soon healthy (he is back 11-06), Q Guy Q."""
    rosters = {m: roster(m) for m in M}
    rosters["Nick"] = roster("Nick") + list(il)
    t = {"Long Out": "O", "Also Out": "O", "Back Soon": "HEALTHY", "Hurt Star": "O", "Q Guy": "Q",
         "Fit Guy": "HEALTHY", "Wire One": "HEALTHY"}
    t.update(tags or {})
    everyone = [n for v in rosters.values() for n in v] + FREE
    yahoo = yahoo or {}
    return ml.World(now=now, weeks=WEEKS, window_close=lambda d: datetime.combine(d, time(18, 55), tzinfo=LA),
                    managers=M, rosters=rosters,
                    il=il_after if il_after is not None else {"Nick": list(il), "Hayden": [], "Garrett": [],
                                                               "Benton": []},
                    il_week=il_week, playerlist=everyone, universe=everyone, tags=t,
                    overrides=[ENTRIES[n] for n in entries],
                    yahoo_adds=lambda claims: json.loads(json.dumps(yahoo), object_hook=lambda d: {
                        int(k) if k.isdigit() else k: v for k, v in d.items()}),
                    transactions=list(txs), verify_from=date(2026, 11, 3),
                    eligible_tags=("O", "OFS", "Q", "D"))


def enter(w, rows, text, states=()):
    row = ml.make_entry(w, text, rows, list(states), entered_by="test")
    rows.append(row)
    return row


def refused(w, rows, text, *bits):
    with pytest.raises(ml.EntryRefused) as e:
        ml.make_entry(w, text, rows, [])
    for b in bits:
        assert b in str(e.value), str(e.value)
    return str(e.value)


def txn(i, when, players):
    t = datetime.fromisoformat(when)
    return {"row": "transaction", "key": f"t.{i}", "id": i, "type": players[0][0], "status": "successful",
            "timestamp": int(t.timestamp()), "time": when, "league_day": t.date().isoformat(),
            "players": [{"name": n, "action": a,
                         "from": {"type": "team" if f else "freeagents", "manager": f},
                         "to": {"type": "team" if to else "freeagents", "manager": to}}
                        for a, n, f, to in players], "rulings": []}


# =============================================================================
# the form
# =============================================================================

STASH = {"kind": "move", "manager": "Nick", "add": [], "drop": [], "il_place": [], "il_activate": [],
         "add_il": ["Hurt Star"]}


@pytest.mark.parametrize("text", ["Nick move: +Hurt Star to IL", "nick MOVE: +Hurt Star TO il",
                                  "Nick move:   +Hurt Star   to  IL  "])
def test_the_ledger_parses_the_stash(text):
    assert ml.parse(text, M) == STASH


def test_old_forms_parse_as_before_with_no_add_il():
    assert ml.parse("Nick move: +Wire One -Nick_3", M) == {
        "kind": "move", "manager": "Nick", "add": ["Wire One"], "drop": ["Nick_3"], "il_place": [],
        "il_activate": []}


def test_the_phone_title_parses_and_round_trips():
    p = pe.parse_title("nick move: +Hurt Star to il", M)
    assert p["kind"] == "ledger" and p["parsed"] == STASH
    canon = "Nick move: +Hurt Star to IL"
    assert pe.format_title(p) == canon
    assert pe.format_title(pe.parse_title(canon, M)) == canon
    assert any("+<add> to IL" in f for f in pe.FORMS)


@pytest.mark.parametrize("text", [
    "Nick move: +Hurt Star to IL -Nick_3",
    "Nick move: -Nick_3 +Hurt Star to IL",
    "Nick move: IL-Back Soon +Hurt Star to IL",
    "Nick move: +Hurt Star to IL IL-Back Soon",
    "Nick move: +Hurt Star to IL IL+Nick_2",
])
def test_a_stash_with_any_other_part_refuses_and_says_why(text):
    with pytest.raises(ml.EntryRefused) as e:
        ml.parse(text, M)
    s = str(e.value)
    assert "one part only" in s and "no drop and no other IL part" in s
    assert "`Nick move: +Hurt Star to IL`" in s


def test_only_an_add_goes_to_il_this_way():
    for text in ("Nick move: -Nick_3 to IL", "Nick move: IL+Nick_3 to IL"):
        with pytest.raises(ml.EntryRefused, match="only an add goes straight into an IL slot"):
            ml.parse(text, M)


def test_add_and_il_plus_of_one_player_refuses_pointing_to_the_new_form():
    with pytest.raises(ml.EntryRefused) as e:
        ml.parse("Nick move: +Hurt Star IL+Hurt Star", M)
    assert "named twice" in str(e.value) and "write `+Hurt Star to IL`" in str(e.value)
    with pytest.raises(ml.EntryRefused) as e:                 # other duplicates: no pointer
        ml.parse("Nick move: +Wire One -Wire One", M)
    assert "named twice" in str(e.value) and "to IL" not in str(e.value)
    # gm_price's Price: grammar: one pattern (the ledger's), and the pointer said once
    from modules import gm_price as gp
    assert gp.TO_IL_RE is ml.TO_IL_RE
    with pytest.raises(gp.PriceRefused) as e:
        gp.parse("Nick: +Hurt Star IL+Hurt Star", M)
    assert str(e.value).count("write `+Hurt Star to IL`") == 1, str(e.value)


# =============================================================================
# rule 2: eligible on the joining Monday (claim) / by his tag at the window
# =============================================================================

def test_a_claim_with_an_entry_out_all_of_the_joining_week_passes():
    w, rows = make_world(), []
    row = enter(w, rows, "Nick move: +Hurt Star to IL")
    assert row["parsed"] == {k: v for k, v in STASH.items() if k != "kind"} and row["claim_week"] == 3 and row["window"] == "2026-11-09"
    assert any("+Hurt Star to IL: tagged O now" in c for c in row["checks"])
    assert any("Nick after the 11-09 window: 15 active, 2 IL" in c for c in row["checks"])


@pytest.mark.parametrize("tag", ["O", "Q", "D", "OFS"])
def test_the_tag_is_the_only_test_at_entry_and_at_the_window(tag):
    """IL2 (Nick, 2027-01-01): "O, Q, D, and OFS tags are all valid IL tags, having one of those tags should be the one only
    prerequisite to moving a guy into an IL slot, either from your roster or picking up a FA". No injury entry at all."""
    rows = []
    row = enter(make_world(tags={"Q Guy": tag}, entries=("Long Out",)), rows, "Nick move: +Q Guy to IL")
    assert any(f"+Q Guy to IL: tagged {tag} now" in c for c in row["checks"]) and not row.get("warnings")
    win = make_world(now=at("2026-11-09", 10), tags={"Q Guy": tag}, entries=("Long Out",))
    assert ml.recheck(win, rows, []) == [(1, "ok")]
    cl = ml.checklist(win, rows, [], 4)
    assert [x["text"] for x in cl["lines"]] == ["Nick: add Q Guy straight into an open IL slot (no drop)"]
    gone = make_world(now=at("2026-11-09", 10), tags={"Q Guy": "P"}, entries=("Long Out",))
    assert ml.checklist(gone, rows, [], 4)["lines"] == []          # the tag gone by Monday: not made


def test_an_entry_over_the_window_with_no_tag_is_taken_with_il_plus_s_warning():
    row = enter(make_world(tags={"Hurt Star": "HEALTHY"}), [], "Nick move: +Hurt Star to IL")
    assert any("+Hurt Star to IL: not tagged O/OFS/Q/D in Yahoo now: he must be by Monday's window" in w
               for w in row["warnings"])


def test_a_healthy_free_agent_refuses_both_ways():
    refused(make_world(), [], "Nick move: +Fit Guy to IL", "Fit Guy is tagged HEALTHY in Yahoo", "may go into an IL slot")
    rows = []
    enter(make_world(), rows, "Nick move: +Hurt Star to IL")
    win = make_world(now=at("2026-11-09", 10), tags={"Hurt Star": "HEALTHY"})
    (eid, why), = ml.recheck(win, rows, [])
    assert "Hurt Star is tagged HEALTHY in Yahoo" in why
    cl = ml.checklist(win, rows, [], 4)
    assert cl["lines"] == [] and cl["stopped"][0]["team"] == "Nick"


# =============================================================================
# the slot: open after the window's RECORDED activations (Nick, 12-01)
# =============================================================================

def test_a_full_il_refuses_naming_the_returner_and_the_entry_to_post_first():
    w = make_world(il=("Long Out", "Back Soon"))
    s = refused(w, [], "Nick move: +Hurt Star to IL", "Nick's IL slots are full at the 11-09 window "
                "(Long Out, Back Soon)", "counted after that window's recorded activations")
    assert ("Back Soon is back by then and the plan would activate him there, but the ledger counts only "
            "recorded moves: post his activation first, `Nick move: IL-Back Soon -<drop>`, then this entry") in s
    # nobody coming back: the drop-paired form instead
    w2 = make_world(il=("Long Out", "Also Out"))
    refused(w2, [], "Nick move: +Hurt Star to IL", "nobody in them is back by then",
            "Write `+Hurt Star -<drop>` instead")


def test_an_il_freed_by_a_recorded_activation_at_the_same_window_passes_end_to_end():
    """Nick's two-entry sequence: the activation with its drop first, then the
    stash -- accepted, and the window simulated with him in IL."""
    w, rows = make_world(il=("Long Out", "Back Soon")), []
    a = enter(w, rows, "Nick move: IL-Back Soon -Nick_14")
    b = enter(w, rows, "Nick move: +Hurt Star to IL")
    assert a["window"] == b["window"] == "2026-11-09"
    ra = ml.rosters_after(w, rows, [], 4)
    assert sorted(ra["il"]["Nick"]) == ["Hurt Star", "Long Out"]
    act = [n for n in ra["rosters"]["Nick"] if n not in ra["il"]["Nick"]]
    assert len(act) == 15 and "Back Soon" in act and "Nick_14" not in act and "Hurt Star" not in act
    assert ra["lines"] == ["Nick: drop Nick_14", "Nick: activate Back Soon from the IL slot",
                           "Nick: add Hurt Star straight into an open IL slot (no drop)"]
    # rule 3 at the window: Back Soon sits healthy in an IL slot, so Yahoo allows Nick no move but a
    # drop until he leaves it. TR2 (12-21): Nick's own lines take him out (the drop, then the
    # activation), so they go first, marked "unblock", and the stash follows (until TR2 the team
    # stopped for Nick to order)
    cl = ml.checklist(make_world(il=("Long Out", "Back Soon"), now=at("2026-11-09", 10)), rows, [], 4)
    assert cl["stopped"] == [] and [(x["phase"], bool(x.get("unblock"))) for x in cl["lines"]] == [
        ("drop", True), ("il_activate", True), ("add_il", False)]
    # still tagged O at the window: no block, and the lines in the checklist's order
    cl = ml.checklist(make_world(il=("Long Out", "Back Soon"), now=at("2026-11-09", 10),
                                 tags={"Back Soon": "O"}), rows, [], 4)
    assert [x["phase"] for x in cl["lines"]] == ["drop", "il_activate", "add_il"]
    # the stash entered first refuses; the activation then frees the slot for it
    w3, rows3 = make_world(il=("Long Out", "Back Soon")), []
    refused(w3, rows3, "Nick move: +Hurt Star to IL", "post his activation first")


def test_a_second_stash_into_the_same_slot_refuses():
    w, rows = make_world(), []
    enter(w, rows, "Nick move: +Hurt Star to IL")
    ENTRIES["Wire One"] = {"player_name": "Wire One", "out_weeks": [4], "return_date": "2026-11-16",
                           "return_week": 5}
    try:
        refused(make_world(entries=("Hurt Star", "Long Out", "Wire One")), rows,
                "Nick move: +Wire One to IL", "IL slots are full", "Long Out, Hurt Star")
    finally:
        del ENTRIES["Wire One"]


# =============================================================================
# simulate, adds, the pool
# =============================================================================

def test_at_the_joining_window_he_is_in_il_not_active_and_the_add_counts_in_the_claim_week():
    w, rows = make_world(), []
    enter(w, rows, "Nick move: +Hurt Star to IL")
    ents = ml.entries(rows)
    sim = ml.simulate(w, ents, 4, strict=set())
    t = sim["teams"]["Nick"]
    assert "Hurt Star" in t.il and "Hurt Star" not in t.active and len(t.active) == 15
    assert [x["phase"] for x in sim["lines"][4]["lines"]] == ["add_il"]
    assert ml.adds_used(w, ents, [], 3) == {"Nick": ["Hurt Star"]}
    assert ml.adds_used(w, ents, [], 4) == {}
    assert ml.budget_claims(ents) == [{"manager": "Nick", "player": "Hurt Star", "window": "2026-11-09",
                                       "claim_week": 3, "entry": 1}]
    assert "Hurt Star" not in ml.pool(w, ents) and ml.reserved_by(ents, "Hurt Star")["id"] == 1
    refused(w, rows, "Hayden move: +Hurt Star to IL", "Hurt Star is reserved: Nick claimed him")
    item = ml.feed_item(ents[0], "pending", NOW, WINDOW)
    assert item["what"] == "claimed Hurt Star to IL" and "week 3 budget" in item["note"]


def test_a_stash_uses_one_of_the_weeks_three_adds():
    w = make_world(yahoo={3: {"Nick": ["Wire One", "Wire Two", "Wire Three"]}})
    refused(w, [], "Nick move: +Hurt Star to IL", "has used 3 of 3 adds in week 3")


def test_a_stash_dropped_in_the_window_he_joins_never_takes_the_slot(tmp_path):
    w, rows = make_world(), []
    enter(w, rows, "Nick move: +Hurt Star to IL")
    enter(w, rows, "Nick move: -Hurt Star")                      # rule 12
    ra = ml.rosters_after(w, rows, [], 4)
    assert "Hurt Star" not in ra["rosters"]["Nick"] and ra["il"]["Nick"] == ["Long Out"]
    ml.write_entries(tmp_path, [], rows)
    k = ml.known_moves(tmp_path, now=NOW)
    assert k == {4: {"Nick": {"il_place": [], "drop": ["Hurt Star"], "add": ["Hurt Star"], "il_activate": []}}}


# =============================================================================
# the roster plan's known moves
# =============================================================================

def test_the_plan_built_from_the_ledger_has_him_in_il_with_no_stand_in(tmp_path):
    from modules import advice_v2 as av
    from modules import roster_plan as rp
    from modules.data_loader import MANAGERS, PlayerIndex
    import test_roster_plan as trp
    w, rows = make_world(), []
    enter(w, rows, "Nick move: +Hurt Star to IL")
    ml.write_entries(tmp_path, [], rows)
    known = ml.known_moves(tmp_path, now=NOW)
    assert known == av.known_for(av.Move("Nick", "il_stash", "Hurt Star"), 4)     # the one encoding
    assert known[4]["Nick"]["add_il"] == ["Hurt Star"]
    players = {}
    rosters = {}
    for m in MANAGERS:
        rosters[m] = roster(m)
        for j, n in enumerate(rosters[m]):
            players[n] = trp._p(n, 40.0 - j)
    for j in range(8):
        players[f"Wire {j}"] = trp._p(f"Wire {j}", 30.0 - j)
    players["Hurt Star"] = trp._p("Hurt Star", 35.0, out=[2, 3, 4, 5, 6], ret="2026-11-30")
    players["Long Out"] = trp._p("Long Out", 20.0, out=list(range(2, 11)), ret="2027-01-05")
    rosters["Nick"] = rosters["Nick"] + ["Long Out"]
    tags = {n: "HEALTHY" for n in players}
    tags.update({"Hurt Star": "O", "Long Out": "O"})

    def plan(k):
        return rp.build(start_week=2, il_slots={"Nick": ["Long Out"]}, rosters=rosters, windows=trp.WINDOWS,
                        players=PlayerIndex(players), statuses=tags, rules=trp.RULES, standin_gp=trp.GP,
                        order=list(MANAGERS), known=k, drops=trp.activation_ctx(players))
    p = plan(known)
    v = p[4]["Nick"]
    assert sorted(v["il"]) == ["Hurt Star", "Long Out"] and "Hurt Star" not in v["active"]
    assert v["known"] == ["+Hurt Star", "IL+Hurt Star"]
    assert len(v["active"]) == 15 and not any("Hurt Star" in s for s in v["added"])   # no stand-in for him
    assert p == plan(av.known_for(av.Move("Nick", "il_stash", "Hurt Star"), 4))


# =============================================================================
# the sync (verify): Yahoo logs only "add X"
# =============================================================================

def _stash_rows():
    w, rows = make_world(), []
    enter(w, rows, "Nick move: +Hurt Star to IL")
    return rows


ADD = [txn(1, "2026-11-09T08:00:00-08:00", [("add", "Hurt Star", None, "Nick")])]


def test_yahoos_add_with_him_in_an_il_slot_after_the_window_matches():
    w = make_world(now=AFTER, txs=ADD, il_week=4,
                   il_after={"Nick": ["Long Out", "Hurt Star"], "Hayden": [], "Garrett": [], "Benton": []})
    new, rep = ml.verify(w, _stash_rows(), [], run_id="r1")
    assert [(r["entry"], r["state"], r["why"], r["transactions"]) for r in new] == [
        (1, "applied", "matched in Yahoo", ["t.1"])]
    assert rep["flags"] == []


def test_him_active_after_the_window_is_a_flag_not_a_failure():
    w = make_world(now=AFTER, txs=ADD, il_week=4,
                   il_after={"Nick": ["Long Out"], "Hayden": [], "Garrett": [], "Benton": []})
    new, rep = ml.verify(w, _stash_rows(), [], run_id="r1")
    assert [(r["entry"], r["state"]) for r in new] == [(1, "applied")]
    assert "Yahoo shows him in Nick's active roster, not an IL slot" in new[0]["why"]
    assert len(rep["flags"]) == 1 and "Yahoo logs only the add" in rep["flags"][0]
    assert rep["missing"] == [] and rep["conflict"] == []


def test_the_stash_waits_for_the_window_to_close_and_is_missing_without_the_add():
    early = make_world(now=at("2026-11-09", 9), txs=ADD)
    new, rep = ml.verify(early, _stash_rows(), [], run_id="r1")
    assert new == [] and len(rep["pending"]) == 1
    none = make_world(now=AFTER, il_week=4, il_after={"Nick": ["Long Out"], "Hayden": [], "Garrett": [],
                                                       "Benton": []})
    new, rep = ml.verify(none, _stash_rows(), [], run_id="r1")
    assert [(r["entry"], r["state"]) for r in new] == [(1, "missing")] and "+Hurt Star" in new[0]["why"]


def test_another_team_adding_a_reserved_stash_is_a_conflict():
    txs = [txn(1, "2026-11-06T08:00:00-08:00", [("add", "Hurt Star", None, "Hayden")])]
    new, rep = ml.verify(make_world(now=AFTER, txs=txs, il_week=4), _stash_rows(), [], run_id="r1")
    assert [(r["entry"], r["state"]) for r in new if r["row"] == "state"] == [(1, "conflict")]
    assert "Hurt Star, reserved by Nick (entry 1), was added by Hayden" in rep["conflict"][0]


# =============================================================================
# the files: old rows load; add_il validated
# =============================================================================

def test_old_rows_without_add_il_still_load_beside_a_stash(tmp_path):
    w, rows = make_world(il=("Long Out", "Back Soon")), []
    enter(w, rows, "Nick move: IL-Back Soon -Nick_14")            # an old-shape row: no add_il key
    enter(w, rows, "Nick move: +Hurt Star to IL")
    assert "add_il" not in rows[0]["parsed"] and rows[1]["parsed"]["add_il"] == ["Hurt Star"]
    ml.write_entries(tmp_path, [], rows)
    back = ml.read_rows(tmp_path)
    assert back == rows
    assert [c["player"] for c in ml.budget_claims(ml.entries(back))] == ["Hurt Star"]
    k = ml.known_moves(tmp_path, now=NOW)
    assert k == {4: {"Nick": {"il_place": [], "drop": ["Nick_14"], "add": [], "il_activate": ["Back Soon"],
                              "add_il": ["Hurt Star"]}}}


@pytest.mark.parametrize("bad", [{"add_il": ["A", "B"]}, {"add_il": []}, {"add_il": ["A"], "drop": ["C"]}])
def test_a_malformed_stash_row_raises(tmp_path, bad):
    row = {"row": "entry", "id": 1, "text": "x", "kind": "move",
           "parsed": {"manager": "Nick", "add": [], "drop": [], "il_place": [], "il_activate": [], **bad},
           "claimed_at": "2026-11-05T12:00:00-08:00", "claim_week": 3, "window_week": 4,
           "window": "2026-11-09", "entered_at": "2026-11-05T12:00:00-08:00", "entered_by": "t",
           "checks": []}
    (tmp_path / "config").mkdir()
    (tmp_path / ml.LEDGER_FILE).write_text(json.dumps({"schema": 1, "rows": [row]}), encoding="utf-8")
    with pytest.raises(ml.LedgerError, match="add_il|stash"):
        ml.read_rows(tmp_path)


# =============================================================================
# the phone flow (scripts/apply_entry.py): applied like any move entry
# =============================================================================

def test_a_phone_stash_entry_is_applied_like_any_move(tmp_path, monkeypatch):
    import apply_entry as ae
    w = make_world()
    monkeypatch.setattr(ml.World, "from_base", classmethod(lambda cls, base=".", now=None, data=None: w))
    res = ae.apply_one(tmp_path, "Nick move: +Hurt Star to IL", 41, at("2026-11-05", 9, 30), NOW)
    assert res["verdict"] == "applied", res["comment"]
    assert "Nick: +Hurt Star to IL." in res["comment"]
    assert "Nick: 1 of 3 used in week 3." in res["comment"]
    row = ml.read_rows(tmp_path)[-1]
    assert row["issue"] == 41 and row["parsed"]["add_il"] == ["Hurt Star"]
    bad = ae.apply_one(tmp_path, "Nick move: +Wire One to IL -Nick_3", 42, NOW, NOW)
    assert bad["verdict"] == "refused" and "one part only" in bad["comment"]
