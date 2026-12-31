"""12-31 (claude/BUG_IL_SWAP_FAILS_ADVICE_2026-12-30.md): a player back from IL whose slot goes to a hurt teammate. The
step said who comes back and who is dropped, not who goes to IL, so his roster read 16 active and he got no advice."""
import pytest

from modules import advice_live as al, advice_v2 as av
from test_advice_v2 import FAST
from test_ap1_real_plans import REAL
from test_il_returns import payload, returner_fixture
from test_advice_activation import chat_inputs


def swap_inputs():
    """15 active: 13 fillers, Weak, and Achy, who is out for week 2; Hurt is back at week 2's window."""
    return real(chat_inputs(returner_fixture(nick_active=13, il_candidate=True)))


def real(inp):
    """Real plans, as the config has them."""
    a = inp.plan.args
    inp.plan = av.PlanSpec({**a, "real": REAL, "rules": {**a["rules"], "replacement_rank": REAL["replacement_rank"]}})
    return inp


def test_the_step_names_the_swap_and_the_roster_holds():
    inp = swap_inputs()
    st, step = inp.managers["Nick"], av.activation_step(inp, "Nick")
    assert len(st.active) == 15 and st.il == ("Hurt",)
    assert (step["back"], step["drops"], step["place"]) == (["Hurt"], [], ["Achy"])
    active, il, back = av.after_step(st, step)
    assert len(active) == 15 and "Hurt" in active and "Achy" not in active and il == ("Achy",) and back == ("Hurt",)
    v = av._plan(inp)[inp.horizon[0]]["Nick"]
    assert set(active) == set(v["active"]) and set(il) == set(v["il"])            # the plan's own roster


def test_the_move_is_priced_on_that_roster():
    inp = swap_inputs()
    step = av.activation_step(inp, "Nick")
    w = inp.horizon[0]
    mo = av.Move("Nick", "add_drop", "Add", "Weak")
    e = av.known_for(mo, w, step=step)[w]["Nick"]
    assert (e["il_activate"], e["il_place"], e["drop"], e["add"]) == (["Hurt"], ["Achy"], ["Weak"], ["Add"])
    v = av._plan(inp, av.known_for(mo, w, step=step))[w]["Nick"]
    assert len(v["active"]) == 15 and {"Hurt", "Add"} <= set(v["active"]) and set(v["il"]) == {"Achy"}


def test_he_gets_advice_and_a_full_plan():
    inp = swap_inputs()
    p = payload(returner_fixture(nick_active=13, il_candidate=True), inp)
    e = p["managers"]["Nick"]
    assert not e.get("error") and e["move"] is not None
    for q in [e["move"]] + list(e.get("plan") or []):
        assert q.get("drop") != "Achy" or q["kind"] != "add_drop"
    assert e["activation"]["place"] == ["Achy"] and e["activation"]["drops"] == []
    assert e["activation"]["text"] == "Hurt is back for week 2: activate him and move Achy to IL. It costs no add."


def test_a_second_step_starts_from_the_swapped_roster():
    inp = swap_inputs()
    p = av.price(inp, "Nick", [av.Move("Nick", "add_drop", "Add", "Weak")], FAST)[0]
    out = av.apply_step(inp, "Nick", p, first=True)
    st = out.managers["Nick"]
    assert len(st.active) == 15 and st.il == ("Achy",) and {"Hurt", "Add"} <= set(st.active)
    assert av.activation_step(out, "Nick") is None
    P = av._plan(out)[inp.horizon[0]]["Nick"]
    assert set(st.active) == set(P["active"]) and set(st.il) == set(P["il"])


def test_no_swap_no_key():
    inp = chat_inputs(returner_fixture())
    step = av.activation_step(inp, "Nick")
    assert "place" not in step and "place" not in al.step_dict(step)


@pytest.mark.parametrize("step,text", [
    ({"back": ["A B"], "drops": [], "place": ["C D"]}, "activate him and move C D to IL."),
    ({"back": ["A B"], "drops": ["E F"], "place": ["C D"]}, "activate him, move C D to IL and drop E F."),
    ({"back": ["A B"], "drops": ["E F"], "place": []}, "activate him and drop E F."),
    ({"back": ["A B"], "drops": [], "place": []}, "activate him (there is room: nobody goes)."),
])
def test_the_sentence(step, text):
    assert text in al.step_text({"week": 3, "returns": {}, "standins": [], **step})


def test_two_hurt_players_and_one_slot_only_the_swap_is_the_steps():
    """Seed 34 of the made-up leagues: Held keeps one slot, Hurt comes back and leaves the other, and two active players
    are out. The step puts ONE in IL; who holds the last slot is the plan's own decision, and no move uses a third."""
    fx = returner_fixture(nick_active=12, il_candidate=True)
    fx.player("Ailing", [(w, d) for w in range(1, 7) for d in (0, 2)], 28.0, manager="Nick", keep=0.03, status="O",
              out_weeks=[2, 3])
    fx.player("Held", [(w, d) for w in range(1, 7) for d in (1, 3)], 22.0, manager="Nick", il=True, keep=0.03,
              status="O", out_weeks=[2])
    inp = real(chat_inputs(fx))
    step = av.activation_step(inp, "Nick")
    assert step["back"] == ["Hurt"] and len(step["place"]) == 1
    active, il, _back = av.after_step(inp.managers["Nick"], step)
    assert len(active) == 15 and len(il) == 2 and "Held" in il
    for mo in av.candidate_moves(inp, "Nick", FAST):
        assert mo.kind != "il_add"
    e = payload(fx, inp)["managers"]["Nick"]
    assert not e.get("error")
