"""GD1 s.4 (claude/HANDOFF_GD1_PRICING_CARDS_AND_GRIDS_2026-12-21.md; BUG_HUNT_NOTES 12-21 item 4): the IL choice
values an early return. Nick, 12-21: two players out all week, one IL slot, the sooner one (due 12-28) in it and the
later one (due 01-04) on the active roster: the later one belongs in the slot, so an early return can play.

The rule (advice_v2.il_swap_offer) on a hand-made plan -- the synthetic league's roster plan refuses the
injured-drop decision this case takes (advice_v2_scenarios: "no fixture needs one") -- its pricing's logic
(price_il_swap: taken or re-decided by the plan, recommended only without a loss beyond the noise), and the texts
the hub's "First:" line shows. Made-up names only (Marcus's roster)."""

from __future__ import annotations

import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from modules import advice_v2 as av                    # noqa: E402
from modules.data_loader import PlayerIndex            # noqa: E402
from modules.projections import PlayerProjection       # noqa: E402

W = 9


def _p(name, out_weeks=(), ret=None):
    return PlayerProjection(name, "T01", ["SF"], 30.0, projected_gp=70.0, out_weeks=list(out_weeks), return_date=ret)


def _world(il, active, *, eligible=None, players=None, dropped_next=()):
    """Marcus's plan as it stands at week 9's window (il / active) and week 10 (dropped_next: real players the
    plan drops there); inputs with the players' injury entries."""
    base = {"Bench A": _p("Bench A"), "Bench B": _p("Bench B"),
            "Fran Wagoner": _p("Fran Wagoner", [9], "2026-12-28"),
            "Jay Jonsen": _p("Jay Jonsen", [9, 10], "2027-01-04"),
            "Long Gone": _p("Long Gone", [9, 10, 11], "2027-02-01"),
            "Q Later": _p("Q Later", [9], None)}
    base.update(players or {})
    P = {W: {"Marcus": {"active": list(active), "il": list(il), "standins": {}, "dropped": []}},
         W + 1: {"Marcus": {"active": list(active), "il": list(il), "standins": {}, "dropped": list(dropped_next)}}}
    ok = set(eligible if eligible is not None else base)
    inp = SimpleNamespace(prior={}, horizon=(W, W + 1), plan=SimpleNamespace(args={"players": PlayerIndex(base)}),
                          il_ok=lambda n: n in ok)
    return inp, P


@pytest.fixture
def plan(monkeypatch):
    box = {}
    monkeypatch.setattr(av, "_plan", lambda inputs, extra=None, **k: box["P"] if extra is None else box["P1"])
    return box


def test_the_sooner_returner_in_the_slot_and_the_later_one_active_is_offered(plan):
    inp, plan["P"] = _world(["Fran Wagoner", "Long Gone"], ["Bench A", "Bench B", "Jay Jonsen"])
    o = av.il_swap_offer(inp, "Marcus")
    assert o == {"week": 9, "activate": "Fran Wagoner", "place": "Jay Jonsen", "activate_back": "2026-12-28",
                 "place_back": "2027-01-04"}
    k = av.swap_known(inp, "Marcus", o)
    assert k == {9: {"Marcus": {"il_place": ["Jay Jonsen"], "drop": [], "add": [], "il_activate": ["Fran Wagoner"]}}}


@pytest.mark.parametrize("il, active, eligible, why", [
    (["Jay Jonsen", "Long Gone"], ["Bench A", "Fran Wagoner"], None, "already the later one in the slot"),
    (["Fran Wagoner", "Long Gone"], ["Bench A", "Jay Jonsen"], {"Fran Wagoner", "Long Gone"}, "Y not IL-eligible"),
    (["Fran Wagoner", "Long Gone"], ["Bench A", "Q Later"], None, "Y has no return date: never swapped"),
    (["Fran Wagoner", "Long Gone"], ["Bench A", "Bench B"], None, "nobody out on the active roster"),
])
def test_no_offer_when_the_rule_does_not_hold(plan, il, active, eligible, why):
    inp, plan["P"] = _world(il, active, eligible=eligible)
    assert av.il_swap_offer(inp, "Marcus") is None, why


def test_a_later_plan_step_has_no_offer(plan):
    inp, plan["P"] = _world(["Fran Wagoner", "Long Gone"], ["Bench A", "Jay Jonsen"])
    inp.prior = {"Marcus": {9: {}}}
    assert av.il_swap_offer(inp, "Marcus") is None


def test_the_price_is_the_plan_with_the_swap_or_says_the_plan_redecided_it(plan, monkeypatch):
    inp, plan["P"] = _world(["Fran Wagoner", "Long Gone"], ["Bench A", "Bench B", "Jay Jonsen"],
                            dropped_next=["Bench B"])
    # the plan's own IL rule put Fran back in the slot: not taken, no numbers, the reason
    _i, plan["P1"] = _world(["Fran Wagoner", "Long Gone"], ["Bench A", "Bench B", "Jay Jonsen"])
    x = av.price_il_swap(inp, "Marcus", av.Settings())
    assert x is not None and x.taken is False and "re-decided" in x.why and not x.recommended
    # taken: measured like H55's early activation (stubbed measure); level is recommended, a loss is not
    _i, plan["P1"] = _world(["Jay Jonsen", "Long Gone"], ["Bench A", "Bench B", "Fran Wagoner"])
    base = {"wp_base": (0.5, 0.5), "lbar": 0.01}

    def meas(dwp, later=0.0):
        return lambda *a, **k: {"dwp": dwp, "dpts": (0.0, 3.0), "dstarts": (0.0, 1.0), "dT_horizon": 0.0,
                                "dT_later": later, "dpts_later": 4.0, "dT_rs": later, "dT_po": 0.0, "by_week": ()}
    monkeypatch.setattr(av, "_price_base", lambda *a, **k: base)
    monkeypatch.setattr(av, "_measure", meas((0.0, 0.0)))
    x = av.price_il_swap(inp, "Marcus", av.Settings())
    assert x.taken and x.recommended and x.drops_base == ("Bench B",)
    monkeypatch.setattr(av, "_measure", meas((0.0, -0.08)))
    x = av.price_il_swap(inp, "Marcus", av.Settings())
    assert x.taken and not x.recommended


def test_the_texts_name_both_and_the_reason():
    from modules import advice_live as al
    d = {"activate": "Fran Wagoner", "place": "Jay Jonsen", "activate_back": "2026-12-28",
         "place_back": "2027-01-04"}
    assert al.il_swap_text(d) == ("Swap Fran Wagoner and Jay Jonsen in your IL slots: Wagoner onto the active "
                                  "roster, Jonsen into IL (no add, no drop).")
    w = al.il_swap_why(d)
    assert w.startswith("Jonsen is due back later (") and w.endswith("so Wagoner can play an early return.")
    assert "rule" not in w.lower() and "rule" not in al.il_swap_text(d).lower()   # the hub's text audit: no rule numbers


def test_an_offer_the_plan_redecided_is_recorded_without_numbers():
    from modules import advice_live as al
    sp = av.SwapPriced({"week": 9, "activate": "Fran Wagoner", "place": "Jay Jonsen", "activate_back": "2026-12-28",
                        "place_back": "2027-01-04"}, False, "the roster plan's own IL rule re-decided the slots")
    d = al.il_swap_dict(sp, hz=SimpleNamespace(weeks=(9, 10)), cfg=None, horizon={}, opponents={}, show_title=False)
    assert d["taken"] is False and d["recommended"] is False and "dwp" not in d and d["why_not"].startswith("the roster")
