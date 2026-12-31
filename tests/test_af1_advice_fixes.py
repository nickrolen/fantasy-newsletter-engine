"""tests/test_af1_advice_fixes.py -- AF1 part 1 (claude/HANDOFF_AF1_ADVICE_AND_INJURY_DRAFT_FIXES_2026-12-16.md).

A. THE SHAPE that failed two nights running (12-15, 12-16: Garrett, VanVleet
   and Knueppel): 15 active and 2 IL; the plan activates one returner at the
   window (dropping an active player), then activates a mid-week returner
   early and drops the FIRST RETURNER for him. The step drops him straight
   from IL: after it, 15 active, nobody in IL, and he is on no roster.
   Every number is recounted on rosters built here by hand
   (test_ab1_advice_batch.recount).
B. ONE MANAGER'S FAILURE IS HIS ALONE: the others' advice is bit for bit what
   it is without him failing; his entry, his page, the run's block, log and
   summary say so; a failure of everyone's still fails the step.

Made-up names only.
"""

from __future__ import annotations

import copy
from datetime import datetime
from types import SimpleNamespace

import pytest

import advice_v2_scenarios as S
from modules import advice_goals as ag
from modules import advice_live as al
from modules import advice_v2 as av
from modules import do_nothing as dn
from modules.hub_v2 import advice_page as ap
from test_ab1_advice_batch import _close, recount
from test_advice_v2 import FAST, _every_week
from test_il_returns import chat_hz, returner_fixture

FILLERS = [f"Filler {i}" for i in range(14)]


def two_returners():
    """Nick (a chat move of week 1, weeks 2-3): 14 fillers and Weak active.
    In IL: First (O today, no injury entry: the plan has him back at week 2's
    window; 8 FPPG, one crowded night) and Late (35 FPPG, two open nights;
    back on week 2's Wednesday). The plan: First back, Weak (the cheapest)
    out; then Late activated early, and First, now the cheapest, out for him."""
    fx = returner_fixture(hurt=False)
    fx.player("First", _every_week(1), 8.0, manager="Nick", il=True, keep=0.04, status="O")
    fx.player("Late", _every_week(5, 6), 35.0, manager="Nick", il=True, keep=0.05, status="O", out_weeks=[1])
    p = fx.proj["Late"]
    p.return_date, p.return_week = S.day(2, 2).isoformat(), 2
    return fx


def _inp(fx=None, **kw):
    return (fx or two_returners()).inputs(now=S.at(1, 2), close=S.close_of(1), balance=True, **kw)


# =============================================================================
# A. the step drops a returner it activates
# =============================================================================

def test_the_step_drops_its_own_returner_from_il_and_fifteen_stay_active():
    inp = _inp()
    st = inp.managers["Nick"]
    assert len(st.active) == 15 and sorted(st.il) == ["First", "Late"]
    v = av._plan(inp)[2]["Nick"]
    assert sorted(v["activated"]) == ["First", "Late"] and v["activation_drops"] == ["Weak", "First"]   # the shape
    step = av.activation_step(inp, "Nick")                     # RAISED before AF1
    assert sorted(step["back"]) == ["First", "Late"] and step["drops"] == ["Weak", "First"]
    assert av.step_stays(step) == ("Late",) and av.step_il_drops(step) == ("First",)
    active, il, back = av.after_step(st, step)
    assert sorted(active) == sorted(FILLERS + ["Late"]) and len(active) == 15 and il == () and back == ("Late",)
    assert sorted(v["active"]) == sorted(active) and v["il"] == []               # exactly the plan's roster
    # the step as known moves (what every move is priced with) is the plan as it stands, every week
    only = av._plan(inp, {2: {"Nick": {"il_place": [], "add": [], "drop": list(step["drops"]),
                                       "il_activate": list(av.step_stays(step))}}})
    base = av._plan(inp)
    for w in base:
        assert only[w]["Nick"]["active"] == base[w]["Nick"]["active"] and only[w]["Nick"]["il"] == base[w]["Nick"]["il"]


def test_a_drop_on_no_roster_at_all_still_raises(monkeypatch):
    inp = _inp()
    P = copy.deepcopy({w: {m: {k: v for k, v in e.items() if k != "standins"} for m, e in by.items()}
                       for w, by in av._plan(inp).items()})
    for by in P.values():
        for e in by.values():
            e["standins"] = {}
    P[2]["Nick"]["activation_drops"] = ["Weak", "Nobody"]
    monkeypatch.setattr(av, "_plan", lambda *a, **k: P)
    with pytest.raises(ValueError, match="the plan and the ledger's view disagree"):
        av.activation_step(inp, "Nick")


@pytest.mark.slow
def test_the_activation_and_a_pick_are_priced_on_fifteen_active_recounted_by_hand():
    fx = two_returners()
    inp = _inp(fx)
    after = FILLERS + ["Late"]                                  # 15: the dropped returner is on no roster
    start = FILLERS + ["Weak"]
    a = av.price_activation(inp, "Nick", FAST)                  # against doing nothing: both stay in IL
    _close(a, recount(inp, "Nick", {2: (after, []), 3: (after, [])},
                      {2: (start, ["First", "Late"]), 3: (start, ["First", "Late"])}, fx))
    (p,) = av.price(inp, "Nick", [av.Move("Nick", "add_drop", "Add", drop="Filler 13")], FAST)
    won = [n for n in after if n != "Filler 13"] + ["Add"]
    assert len(won) == 15
    _close(p, recount(inp, "Nick", {2: (won, []), 3: (won, [])}, {2: (after, []), 3: (after, [])}, fx))


@pytest.mark.slow
def test_the_whole_plan_runs_its_steps_telescope_and_no_step_names_him():
    inp = _inp()
    pl = av.plan_for(inp, "Nick", FAST, av.RECOMMENDED, 2)
    assert pl.steps and pl.activation.step["drops"] == ["Weak", "First"]
    for k in (0, 1):
        assert pl.activation.dwp[k] + sum(s.priced.dwp[k] for s in pl.steps) == pytest.approx(pl.total.dwp[k], abs=1e-9)
        assert pl.activation.dpts[k] + sum(s.priced.dpts[k] for s in pl.steps) == pytest.approx(pl.total.dpts[k], abs=1e-6)
    for s in pl.steps:
        for _sc, p in s.rec.ranked:
            assert not {"First", "Weak"} & {p.move.add, p.move.drop, p.move.to_il, p.followup_drop}
    after = av.apply_step(inp, "Nick", pl.steps[0].priced, first=True).managers["Nick"]
    assert len(after.active) == 15 and "First" not in after.all_names() and "Late" in after.active
    # an IL move has both slots open after the step
    R, il, _b = av.after_step(inp.managers["Nick"], av.activation_step(inp, "Nick"))
    assert il == () and av.il_open_at_window(inp, "Nick")


@pytest.mark.slow
def test_keeping_them_in_il_holds_both_and_the_goals_price():
    inp = _inp()
    step = av.activation_step(inp, "Nick")
    h, why = av.price_hold(inp, "Nick", FAST)
    assert why == "" and sorted(h.step["back"]) == ["First", "Late"]
    P = av._plan(inp, av.hold_one_known(inp, "Nick", step))
    assert sorted(P[2]["Nick"]["il"]) == ["First", "Late"] and sorted(P[2]["Nick"]["active"]) == sorted(FILLERS + ["Weak"])
    assert len(P[3]["Nick"]["active"]) == 15 and list(h.next_drops) == P[3]["Nick"]["activation_drops"]
    # a package and a goal read the same step (advice_goals, unchanged)
    mo = av.Move("Nick", "add_drop", "Add", drop="Filler 13")
    assert ag.package_chain(inp, "Nick", [mo], FAST) == (None,)
    assert ag.package_chain(inp, "Nick", [av.Move("Nick", "add_drop", "Add", drop="First")], FAST) is None


@pytest.mark.slow
def test_an_early_activation_names_only_its_own_drop():
    """The step drops Weak for First whatever is done about Late; Late kept in IL
    by the plan and activated early drops First: only First is his."""
    fx = two_returners()
    inp = _inp(fx)
    P0 = av._plan(inp)
    v = P0[2]["Nick"]
    # the same world with the plan keeping Late in IL (the 44b s.4 decision, forced the other way)
    kept = {2: {"Nick": {"il_place": [], "drop": [], "add": [], "il_activate": [], "il_keep": ["Late"]}}}
    spec = av.PlanSpec({**inp.plan.args, "known": kept})
    from dataclasses import replace
    held = replace(inp, plan=spec)
    assert spec.plan()[2]["Nick"]["activation_drops"] == ["Weak"]
    real = spec.plan

    def plan(extra=None):
        if extra and (extra.get(2) or {}).get("Nick", {}).get("il_early"):
            return inp.plan.plan(None)                          # activated early: the plan of the shape above
        return real(extra)
    spec.plan = plan
    (e,) = av.price_early(held, "Nick", FAST)
    assert v["activation_drops"] == ["Weak", "First"]
    assert e.player == "Late" and e.drops == ("First",) and e.il_drops == ("First",)
    assert al.early_text({"player": "Late", "drops": ["First"], "il_drops": ["First"]}) == \
        "Activate Late now (no add), dropping First from IL."
    assert ap.early_line({"player": "Late", "drops": ["First"], "il_drops": ["First"]}) == \
        "activate Late now (no add), dropping First from IL."


def test_the_step_says_drop_him_from_il_never_activate_him():
    step = av.activation_step(_inp(), "Nick")
    t = al.step_text(step)
    assert t == f"Late is back {al._day(S.day(2, 2).isoformat())}, for week 2: activate him, drop Weak and drop First " \
                "from IL. It costs no add."
    d = al.step_dict(step)
    assert d["il_drops"] == ["First"] and sorted(d["back"]) == ["First", "Late"]
    one = {"week": 2, "back": ["First", "Late"], "drops": ["First"], "standins": [], "returns": {}}
    assert al.step_text(one) == "Late is back for week 2: activate him and drop First from IL. It costs no add."
    # no returner dropped: the words and the keys of before
    old = {"week": 2, "back": ["Hurt"], "drops": ["Weak"], "standins": [], "returns": {}}
    assert al.step_text(old) == "Hurt is back for week 2: activate him and drop Weak. It costs no add."
    assert "il_drops" not in al.step_dict(old)
    # the other places a drop can be a player in IL
    hz = {"weeks": [2, 3]}
    assert al.followup_text({"add": "Add", "to_il": "Achy", "followup_drop": "Achy"}, hz) == \
        "Then, in week 3's window: drop Achy from IL."
    assert al.followup_text({"add": "Add", "to_il": "Achy", "followup_drop": "Weak"}, hz) == \
        "Then, in week 3's window: drop Weak when Achy returns."
    assert al.drops_text(["Weak", "First"], ["First", "Late"]) == "Weak and First from IL"
    assert ap.il_lines({"kind": "il_add", "add": "Add", "to_il": "Achy", "followup_drop": "Achy"})[-1] == \
        "Achy dropped from IL at the next window"


# =============================================================================
# B. one manager's failure is his alone
# =============================================================================

def _break(monkeypatch, who="Garrett", where="activation_step"):
    real = getattr(av, where)

    def f(inp, manager, *a, **k):
        if manager == who:
            raise ValueError(f"{who}: the plan and the ledger's view disagree (test)\nsecond line")
        return real(inp, manager, *a, **k)
    monkeypatch.setattr(av, where, f)


def _payload(fx, inp, errors=None):
    adv = av.advise_all(inp, FAST, av.RECOMMENDED, max_steps=2, errors=errors)
    return al.latest_payload(run_id="af1", mode="nightly", cause=None, now=S.at(1, 2), inputs=inp, hz=chat_hz(fx),
                             meta={}, advice=adv, weighting=av.RECOMMENDED.name, settings=FAST, seconds={},
                             errors=errors)


@pytest.mark.slow
@pytest.mark.parametrize("where", ["activation_step", "recommend", "plan_for"])
def test_the_others_advice_is_bit_for_bit_the_same_and_his_entry_says_so(monkeypatch, where):
    fx = two_returners()
    # Garrett has no adds here: his plan is nobody's "also wanted by", so every byte must match
    good = _payload(fx, _inp(fx, adds={"Garrett": 0}))
    _break(monkeypatch, where=where)
    with pytest.raises(ValueError, match="disagree"):           # every other caller: raised, as before
        av.advise_all(_inp(fx, adds={"Garrett": 0}), FAST, av.RECOMMENDED, max_steps=2)
    errors = {}
    bad = _payload(fx, _inp(fx, adds={"Garrett": 0}), errors)
    assert list(errors) == ["Garrett"] and bad["error"] is None
    assert list(bad["managers"]) == sorted(good["managers"])
    for m in ("Nick", "Hayden", "Benton"):
        a, b = good["managers"][m], bad["managers"][m]
        assert a == b, m
    e = bad["managers"]["Garrett"]
    assert e["error"].startswith("ValueError: Garrett: the plan") and e["move"] is None and e["empty"] == al.MANAGER_FAILED
    assert set(good["managers"]["Garrett"]) <= set(e)           # every key a reader reads
    assert bad["failed"] == {"Garrett": e["error"]} and bad["failed_traceback"]["Garrett"]
    assert "failed" not in good
    row = al.history_row(bad, published=False)
    assert row["error"] is None and row["managers"]["Garrett"]["error"] and row["managers"]["Garrett"]["top"] is None
    assert "error" not in row["managers"]["Nick"]
    lines = al.summary_lines(bad)
    assert [x for x in lines if "FAILED" in x] == \
        ["ADVICE FAILED for Garrett: ValueError: Garrett: the plan and the ledger's view disagree (test)"]
    assert len(lines) == 4
    card = {c["manager"]: c for c in al.hub_view(bad, [{"manager": m, "team": m} for m in bad["managers"]])["cards"]}
    assert card["Garrett"]["empty"] == "Advice could not be updated." and not card["Garrett"]["move"]
    assert card["Nick"]["move"]


def test_a_failure_of_everyones_still_fails_the_step(monkeypatch):
    fx = two_returners()
    real = av.PlanSpec.plan
    monkeypatch.setattr(av.PlanSpec, "plan", lambda self, *a, **k: (_ for _ in ()).throw(RuntimeError("the plan build")))
    with pytest.raises(RuntimeError, match="the plan build"):
        av.advise_all(fx.inputs(now=S.at(1, 2), close=S.close_of(1), balance=False), FAST, errors={})
    monkeypatch.setattr(av.PlanSpec, "plan", real)
    monkeypatch.setattr(av, "recommend", lambda inp, m, *a, **k: (_ for _ in ()).throw(KeyError(m)))
    with pytest.raises(KeyError, match="Benton"):               # all four: the first one's, the step's failure
        av.advise_all(fx.inputs(now=S.at(1, 2), close=S.close_of(1), balance=False), FAST, errors={})


@pytest.mark.slow
def test_run_step_publishes_three_and_records_the_fourth_loudly(tmp_path, monkeypatch):
    fx = two_returners()
    inp = _inp(fx)
    hz = chat_hz(fx)
    monkeypatch.setattr(al, "build", lambda *a, **k: (inp, hz, {"week_first_day": S.day(1, 0).isoformat()}))
    seen = {}

    def goals(*a, failed=(), **k):
        seen["failed"] = list(failed)
        return {"as_of": "x", "mode": "nightly", "error": None, "goals": [], "managers": {}}
    monkeypatch.setattr(al, "goals_payload", goals)
    _break(monkeypatch)
    out = al.run_step(tmp_path, S.at(1, 2), run_id="r", mode="nightly", cause="nightly", settings=FAST)
    assert out["block"]["error"] is None and list(out["block"]["failed"]) == ["Garrett"] and seen["failed"] == ["Garrett"]
    assert "Garrett FAILED (recorded; the others publish): ValueError: Garrett" in out["detail"]
    assert any(x.startswith("ADVICE FAILED for Garrett: ValueError") for x in out["lines"])
    latest = al.read_latest(tmp_path)
    assert latest["managers"]["Nick"]["move"] and latest["managers"]["Garrett"]["error"]
    assert al.read_history(tmp_path)[0]["managers"]["Garrett"]["error"]


def test_his_goals_are_left_out_and_the_others_goals_price(monkeypatch):
    """goals_payload(failed=...): no goal entry for him, Balanced's entry says so; no ADVICE GOALS FAILED line."""
    got = {}

    def price_all(inputs, advice, goals, *a, **k):
        got["advice"] = advice
        return {m: {g.key: {"key": g.key, "vs_balanced": "same", "plan": [], "options": []} for g in goals}
                for m in inputs.managers}
    monkeypatch.setattr(ag, "price_all", price_all)
    monkeypatch.setattr(dn, "advice_pass", lambda *a, **k: {"nothing": {}, "only": {}, "errors": [], "trimmed": {}})
    monkeypatch.setattr(ag, "balanced_entry", lambda *a, **k: {"options": [], "steps": [], "closest": None})
    weeks = {w: [S.day(w, d) for d in range(7)] for w in range(1, 24)}
    world = SimpleNamespace(_weeks=weeks, dates=lambda w: weeks[w])
    mgr = SimpleNamespace(adds_left=2)
    inp = SimpleNamespace(drop_config=None, world=world, managers={m: mgr for m in S.MANAGERS}, weeks=lambda: [2, 3])
    hz = av.Horizon(av.CHAT, (2, 3), 1, S.day(2, 0), S.close_of(1))
    monkeypatch.setattr(al, "opponents_for", lambda d, ws, ms: ({m: {w: None for w in ws} for m in ms}, {}))
    adv = {m: SimpleNamespace(plan=None, rec=None) for m in ("Nick", "Hayden", "Benton")}
    g = al.goals_payload(".", datetime(2026, 11, 4, 0, 5, tzinfo=S.LA), mode="nightly", inputs=inp, hz=hz, advice=adv,
                         settings=FAST, data=object(), failed=["Garrett"])
    assert set(got["advice"]) == set(S.MANAGERS) and got["advice"]["Garrett"].plan is None
    assert g["managers"]["Garrett"] == {} and g["balanced"]["Garrett"]["error"] == al.MANAGER_FAILED
    assert g["managers"]["Nick"]
    assert al.goals_lines(al.goals_block(g, 1.0)) == []


def test_his_page_shows_the_line_and_the_others_stand():
    from test_ar1_advice_redesign import _view

    def fail(adv):
        m = fail.m = "Dana"
        e = adv["managers"][m]
        adv["managers"][m] = {**{k: None for k in e}, "error": "ValueError: x", "adds_left": e["adds_left"],
                              "opponents": e["opponents"], "also_wanted_by": [], "plan": [], "early": [],
                              "note": al.MANAGER_FAILED, "empty": al.MANAGER_FAILED, "v2_empty": al.MANAGER_FAILED}
    base, got = _view(), _view(fail)
    tv = got["teams"][fail.m]
    assert got["error"] == "" and [c["key"] for c in tv["chips"]] == ["balanced"]
    assert tv["panes"]["balanced"]["stop"] == ap.FAILED_TEXT and tv["panes"]["balanced"]["rows"] == []
    assert ap.FAILED_TEXT.startswith("Advice could not be updated. The last pick is not shown")
    assert tv["moves"] == {} and tv["grid"] == base["teams"][fail.m]["grid"] and "ValueError" not in str(tv)
    for m in got["teams"]:
        if m != fail.m:
            assert got["teams"][m]["panes"].keys() == base["teams"][m]["panes"].keys()
            for k, pane in base["teams"][m]["panes"].items():
                assert got["teams"][m]["panes"][k]["rows"] == pane["rows"]
                assert got["teams"][m]["panes"][k]["stop"] == pane["stop"]
    assert base["teams"]["Marcus"]["panes"]["balanced"]["rows"]


def test_the_grid_applies_the_step_as_the_engine_does():
    """advice_page's earlier steps: the returner the step drops is never activated."""
    from test_ar1_advice_redesign import _view
    seen = []
    real = ap.Builder.pane

    def pane(self, m, x, e, g, earlier0, held, moves):
        seen.append([dict(s) for s in earlier0])
        return real(self, m, x, e, g, earlier0, held, moves)
    ap.Builder.pane = pane
    try:
        def act(adv):
            m = next(iter(adv["managers"]))
            ros = sorted(adv.get("_x") or [])
            assert ros == []
            adv["managers"][m]["activation"] = {"week": 1, "back": ["First", "Late"], "drops": ["Weak", "First"],
                                                "il_drops": ["First"], "returns": {}, "text": "t"}
        _view(act)
    finally:
        ap.Builder.pane = real
    steps = next(s for s in seen if s)
    assert steps == [{"activate": ["Late"], "drop": None}, {"drop": "Weak"}, {"drop": "First"}]
