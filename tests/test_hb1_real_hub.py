"""HB1 (12-07): one REAL hub build per test process (league_state.real_hub).
hub_state.build is stubbed here: these check the fixture (built once per
process, copies handed out -- the cards' data and the ratings' basis too,
since S10 -- an error kept and raised again, the keepability guard) and pin
which test files still build the real hub themselves, and why."""
import re
from pathlib import Path

import pytest

import league_state

ROOT = Path(__file__).resolve().parents[1]


class _Stub:
    """hub_state.build's stand-in: counts its calls and fills every out."""

    def __init__(self, raise_=None, publish=False):
        self.calls, self.raise_, self.publish = 0, raise_, publish

    def __call__(self, root, *, now, allow_engine_mismatch, echo, players_out, ratings_out, awards_out, cards_out):
        self.calls += 1
        assert Path(root).resolve() == ROOT and allow_engine_mismatch and now.tzinfo is not None
        if self.raise_ is not None:
            raise self.raise_
        if self.publish:
            from modules import keepability_v3
            keepability_v3.publish_snapshot("anything")
        players_out.update(moved={"matchups": [{"id": "w7-0"}]})
        ratings_out.update(result={"players": {"A": 1}, "basis": {"history": [1, 2]}}, error=None)
        awards_out.update(races={"mvp": []}, error=None)
        cards_out.update(data={"rows": [1]}, keeper_watch={"A": 0.5})
        return {"v2": {"players_file": {"moved": ["matchups"]}}, "generated_at": "x"}


@pytest.fixture
def stub(monkeypatch):
    from modules import hub_state

    def make(**kw):
        s = _Stub(**kw)
        monkeypatch.setattr(hub_state, "build", s)
        return s
    monkeypatch.setattr(league_state, "_REAL_HUB", {"builds": 0})        # a fresh process's cache
    return make


def test_it_builds_once_per_process_and_hands_out_copies(stub):
    s = stub()
    a = league_state.real_hub()
    b = league_state.real_hub()
    c = league_state.real_hub(cards=True)
    assert s.calls == 1 and league_state.real_hub_builds() == 1           # the count: one build, three hand-outs
    assert a["payload"] == b["payload"] and a["payload"] is not b["payload"]
    a["payload"]["v2"]["players_file"]["moved"].append("changed")          # a caller's copy is its own
    a["players"]["moved"].clear()
    assert league_state.real_hub()["payload"] == b["payload"] and league_state.real_hub()["players"]["moved"]
    assert set(a) == {"payload", "players", "ratings", "awards", "cards_error", "now", "keep_before", "keep_after"}
    assert "cards" not in a and c["cards"] == {"data": {"rows": [1]}, "keeper_watch": {"A": 0.5}}
    assert a["ratings"]["result"]["basis"] == c["ratings"]["result"]["basis"] == {"history": [1, 2]}
    assert a["ratings"]["result"]["basis"] is not c["ratings"]["result"]["basis"]   # copies (S10)
    assert a["awards"]["races"] == {"mvp": []} and a["cards_error"] is None
    assert s.calls == 1


def test_a_build_that_raised_raises_again_without_rebuilding(stub):
    from modules import hub_state
    s = stub(raise_=hub_state.HubInputError("no line today"))
    for _ in range(3):
        with pytest.raises(hub_state.HubInputError, match="no line today"):
            league_state.real_hub()
    assert s.calls == 1 and league_state.real_hub_builds() == 1


@pytest.mark.parametrize("which", ["cards", "basis"])
def test_the_cards_and_the_basis_are_copies_too(stub, which):
    # S10: until data_loader.PlayerIndex could be unpickled, these were shared
    # by reference and fingerprinted; now a caller's change stays its own
    s = stub()
    r = league_state.real_hub(cards=True)
    if which == "cards":
        r["cards"]["data"]["rows"].append(2)
        r["cards"]["keeper_watch"]["A"] = 0.0
    else:
        r["ratings"]["result"]["basis"]["history"].append(3)
    again = league_state.real_hub(cards=True)
    assert again["cards"] == {"data": {"rows": [1]}, "keeper_watch": {"A": 0.5}}
    assert again["ratings"]["result"]["basis"] == {"history": [1, 2]}
    assert league_state.real_hub()["ratings"]["result"]["basis"] == {"history": [1, 2]}
    assert s.calls == 1


def test_a_hand_out_carries_real_player_index_copies(monkeypatch):
    # the objects HB1 had to share: a PlayerIndex in the cards' data and the basis
    from modules import hub_state
    from modules.data_loader import PlayerIndex
    monkeypatch.setattr(league_state, "_REAL_HUB", {"builds": 0})

    def build(root, *, now, allow_engine_mismatch, echo, players_out, ratings_out, awards_out, cards_out):
        idx = PlayerIndex({"Nikola Joki\u0107": 1, "Bobby Portis Jr.": 2})
        ratings_out.update(result={"basis": {"gp": idx}}, error=None)
        cards_out.update(data={"gp": idx}, keeper_watch=PlayerIndex({"S. Gilgeous-Alexander": 0.9}))
        return {}
    monkeypatch.setattr(hub_state, "build", build)
    a, b = league_state.real_hub(cards=True), league_state.real_hub(cards=True)
    assert a["cards"]["data"]["gp"] is a["ratings"]["result"]["basis"]["gp"]     # one object, as built
    assert a["cards"]["data"]["gp"] is not b["cards"]["data"]["gp"]
    a["cards"]["data"]["gp"]["Luka Doncic"] = 3
    assert "Luka Doncic" not in b["cards"]["data"]["gp"]
    assert b["cards"]["data"]["gp"]["Nikola Jokic"] == 1 and b["cards"]["data"]["gp"]["Bobby Portis"] == 2
    assert b["cards"]["keeper_watch"]["Shai Gilgeous-Alexander"] == 0.9


def test_the_build_runs_with_keepability_snapshots_refused(stub):
    from modules import keepability_v3
    orig = keepability_v3.publish_snapshot
    s = stub(publish=True)
    with pytest.raises(AssertionError, match="wrote a keepability snapshot"):
        league_state.real_hub()
    with pytest.raises(AssertionError, match="wrote a keepability snapshot"):
        league_state.real_hub()                                            # kept: every caller sees it
    assert s.calls == 1 and keepability_v3.publish_snapshot is orig        # put back


def test_only_this_checkout(stub, tmp_path):
    stub()
    with pytest.raises(ValueError, match="this checkout only"):
        league_state.real_hub(root=tmp_path)


# the files that still build the real hub themselves, each under a change the
# shared build can't carry (HB1, 12-07); every other real build is real_hub()
LEFT = {
    "tests/test_4a3_minutes.py": (2, "p0 and p1 at one clock, p1 with the minutes patched"),
    "tests/test_hub_fa_moves.py": (2, "base and led: the ledger changed between them"),
    "tests/test_hub_polish.py": (1, "hub_config patched: every free agent listed"),
    "tests/test_mvp_odds.py": (1, "its own MVP odds blob (mvp_odds_blob)"),
    "tests/test_5d2_page.py": (1, "a spy on next_week_availability"),
    "tests/test_cards_followup.py": (1, "hub_cards.part_names broken: annotate failing"),
}
SWAPPED = ("test_5b", "test_awards", "test_cards_followup", "test_hub", "test_hub_polish3", "test_hub_switch",
           "test_hub_v2", "test_hub_v2_league", "test_hub_v2_market", "test_hub_v2_players", "test_hub_v2_teams",
           "test_player_cards")


def test_every_plain_real_build_is_the_shared_one():
    pat = re.compile(r"\b(?:hs|HS|hub_state)\.build\(\s*(?:ROOT|root)\b")
    found = {}
    for f in sorted((ROOT / "tests").glob("test_*.py")):
        n = len(pat.findall(f.read_text(encoding="utf-8")))
        if n:
            found[f.relative_to(ROOT).as_posix()] = n
    assert found == {k: n for k, (n, _why) in LEFT.items()}, found
    for name in SWAPPED:
        assert "league_state.real_hub(" in (ROOT / "tests" / f"{name}.py").read_text(encoding="utf-8"), name
