"""S10 (12-07): data_loader.PlayerIndex copies and pickles faithfully.

Before S10 a PlayerIndex pickled but could not be unpickled (pickle set the
entries before the tables existed), and copy.deepcopy / copy.copy re-indexed
every key on top of the copied tables, doubling the fallback lists (copy.copy
appended into the ORIGINAL's lists, which it shared). HB1's shared real hub
build had to hand these objects out by reference for that reason.

Every copy here (pickle at every protocol, deepcopy, copy.copy) must equal
the original in its entries, its class, every lookup table (list order and
the normalised-collision winner included) and every lookup."""
import copy
import hashlib
import pickle
from pathlib import Path

import pytest

from league_state import needs_state
from modules import data_loader as dl
from modules.data_loader import PlayerIndex

ROOT = Path(__file__).resolve().parents[1]

NAMES = {
    "Nikola Jokić": 1,                 # accent
    "Luka Dončić": 2,
    "Bobby Portis Jr.": 3,                  # suffix
    "Gary Trent Jr.": 4,
    "Robert Williams III": 5,
    "S. Gilgeous-Alexander": 6,             # initial
    "Lonzo Ball": 7,                        # two Balls: an initial probe is ambiguous
    "LaMelo Ball": 8,
    "Jaren Jackson Jr.": 9,
    "Jalen Williams": 10,
    "Jaylin Williams": 11,
}
PROBES = sorted(set(NAMES) | {
    "Nikola Jokic", "nikola jokic", "Luka Doncic", "Bobby Portis", "Gary Trent", "Robert Williams",
    "Shai Gilgeous-Alexander", "S Gilgeous Alexander", "L. Ball", "Lonzo Ball", "J. Williams",
    "Jaren Jackson", "Jaren Jackson Jr", "Nobody Atall", "", "Jalen Williams Jr.",
})


def made_up() -> PlayerIndex:
    idx = PlayerIndex(NAMES)
    # the paths a rebuild from the entries could not reproduce:
    idx["Nikola Jokic"] = 12                # a second spelling of one name: _normalised's winner moves
    idx["Nikola Jokić"] = 13           # ... and back (a re-set)
    idx["Tim Hardaway Jr."] = 14
    del idx["Gary Trent Jr."]               # a delete prunes all three tables
    return idx


def tables(idx):
    return (idx._normalised, idx._nosuffix, idx._initial)


def answers(idx):
    return {p: (idx.canonical(p), idx.get(p, "MISS"), p in idx) for p in PROBES}


COPIERS = {f"pickle{p}": (lambda o, p=p: pickle.loads(pickle.dumps(o, protocol=p)))
           for p in range(pickle.HIGHEST_PROTOCOL + 1)}
COPIERS.update(deepcopy=copy.deepcopy, copy=copy.copy)


def assert_faithful(c, idx):
    assert type(c) is type(idx)
    assert c == idx and list(dict.items(c)) == list(dict.items(idx))       # entries, in order
    assert tables(c) == tables(idx)
    # list order too (== on lists already checks it), and nothing doubled
    for t in (c._nosuffix, c._initial):
        assert all(len(v) == len(set(v)) for v in t.values()), t
    assert answers(c) == answers(idx)
    assert set(c.__dict__) == set(idx.__dict__)


@pytest.mark.parametrize("how", sorted(COPIERS))
def test_a_copy_equals_the_original_in_every_table_and_lookup(how):
    idx = made_up()
    before = (dict(idx), copy.deepcopy(tables(idx)))
    c = COPIERS[how](idx)
    assert_faithful(c, idx)
    assert (dict(idx), tables(idx)) == before                               # the original untouched


@pytest.mark.parametrize("how", sorted(COPIERS))
def test_a_copy_is_independent_of_the_original(how):
    idx = made_up()
    want = (dict(idx), copy.deepcopy(tables(idx)))
    c = COPIERS[how](idx)
    assert all(c._nosuffix[k] is not idx._nosuffix[k] for k in idx._nosuffix)   # no shared list
    c["Gary Trent Jr."] = 99
    c["Bobby Portis Jr."] = 100
    del c["Lonzo Ball"]
    assert (dict(idx), tables(idx)) == want
    assert "Gary Trent" not in idx and c["Gary Trent"] == 99 and "Lonzo Ball" in idx


def test_a_deep_copy_copies_the_values_a_shallow_copy_shares_them():
    idx = PlayerIndex({"Nikola Jokić": {"fppg": [60.1]}})
    deep, shallow = copy.deepcopy(idx), copy.copy(idx)
    assert deep["Nikola Jokic"] is not idx["Nikola Jokic"] and deep == idx
    assert shallow["Nikola Jokic"] is idx["Nikola Jokic"]


def test_a_deep_copy_keeps_a_value_that_refers_back_to_the_index():
    idx = PlayerIndex({"Nikola Jokić": None})
    idx["Nikola Jokić"] = {"index": idx}
    c = copy.deepcopy(idx)
    assert c["Nikola Jokic"]["index"] is c
    p = pickle.loads(pickle.dumps(idx))
    assert p["Nikola Jokic"]["index"] is p


def test_re_setting_a_key_no_longer_doubles_its_fallback_lists():
    idx = PlayerIndex()
    for v in range(4):
        idx["Bobby Portis Jr."] = v
        idx["S. Gilgeous-Alexander"] = v
    assert idx._nosuffix == {dl._without_suffix("Bobby Portis Jr."): ["Bobby Portis Jr."],
                             dl._without_suffix("S. Gilgeous-Alexander"): ["S. Gilgeous-Alexander"]}
    assert sorted(k for v in idx._initial.values() for k in v) == ["Bobby Portis Jr.", "S. Gilgeous-Alexander"]
    assert idx["Bobby Portis"] == 3 and idx["Shai Gilgeous-Alexander"] == 3


def test_pop_popitem_and_clear_keep_the_tables_in_step():
    # dict's own versions left the entry in the tables: `in` stayed True,
    # .get raised KeyError, and a copy (rightly) refused the stale state
    idx = made_up()
    assert idx.pop("Nikola Jokic") == 12                     # by spelling, like get and del
    assert idx.pop("Nikola Jokic", "gone") == 13             # the accented one next (it resolves now)
    assert "Nikola Jokic" not in idx and idx.get("Nikola Jokic", "MISS") == "MISS"
    assert idx.pop("Nikola Jokic", None) is None
    with pytest.raises(KeyError):
        idx.pop("Nikola Jokic")
    k, v = idx.popitem()
    assert (k, v) == ("Tim Hardaway Jr.", 14) and "Tim Hardaway" not in idx
    assert all(k in idx for k in idx._normalised.values())
    assert_faithful(copy.deepcopy(idx), idx)
    idx.clear()
    assert tables(idx) == ({}, {}, {}) and "Lonzo Ball" not in idx and len(idx) == 0
    with pytest.raises(KeyError, match="empty"):
        idx.popitem()


def test_tags_keeps_its_own_attributes_through_a_copy():
    from modules.fetch_injury_statuses import Tags
    t = Tags({"Nikola Jokić": "O", "Bobby Portis Jr.": "Q"},
             free_agents={"Ja Morant": "D", "Luka Dončić": "O"},
             free_agents_assumed_healthy=False)
    for how, cp in COPIERS.items():
        c = cp(t)
        assert_faithful(c, t)
        assert set(c.__dict__) == set(t.__dict__), how
        for k, v in t.__dict__.items():
            assert getattr(c, k) == v, (how, k)
        assert_faithful(c.free_agents, t.free_agents)
        assert c.free_agents["Luka Doncic"] == "O" and c["Bobby Portis"] == "Q"


def test_a_half_built_index_is_not_copied_as_though_it_were_empty():
    half = PlayerIndex.__new__(PlayerIndex)
    dict.__setitem__(half, "Nikola Jokic", 1)
    for how, cp in COPIERS.items():
        with pytest.raises(TypeError, match="not a built index"):
            cp(half)


def test_a_state_naming_keys_it_doesnt_hold_is_refused():
    idx = made_up()
    func, args, state = idx.__reduce__()
    bad = dict(state, _nosuffix={**state["_nosuffix"], "ghost": ["Ghost Player"]})
    with pytest.raises(ValueError, match="Ghost Player"):
        func(*args).__setstate__(bad)
    with pytest.raises(TypeError, match="has no _initial"):
        func(*args).__setstate__({k: v for k, v in state.items() if k != "_initial"})
    with pytest.raises(TypeError, match="not a PlayerIndex class"):
        dl._restore_player_index(dict, {})


PLAYERLIST = "data/PLAYERLIST.xlsx"


@pytest.mark.real
@pytest.mark.slow
@needs_state(PLAYERLIST, why="the real PLAYERLIST's index, copied")
def test_the_real_playerlist_index_copies_faithfully():
    sha = hashlib.sha256((ROOT / PLAYERLIST).read_bytes()).hexdigest()
    data = dl.load_all_data(ROOT)
    data.get_player_projection("nobody")                    # builds data._projection_index from PLAYERLIST
    real = {"projection": data._projection_index, "gp": data.durability_prior.gp}
    assert len(real["projection"]) > 100
    names = sorted({n for i in real.values() for n in i})
    probes = names + [dl.normalize_player_name(n) for n in names] + [dl._without_suffix(n) for n in names]
    for name, idx in real.items():
        for how in ("pickle5", "deepcopy", "copy"):
            c = COPIERS[how](idx)
            assert type(c) is PlayerIndex and c == idx and tables(c) == tables(idx), (name, how)
            assert {p: c.canonical(p) for p in probes} == {p: idx.canonical(p) for p in probes}, (name, how)
    # the whole league data, as the shared real hub build now copies it
    d2 = pickle.loads(pickle.dumps(data, protocol=pickle.HIGHEST_PROTOCOL))
    assert tables(d2._projection_index) == tables(data._projection_index)
    assert d2._projection_index_src is d2.playerlist                       # the cache still recognised
    assert d2.get_player_projection("Nikola Jokic") == data.get_player_projection("Nikola Jokic")
    assert hashlib.sha256((ROOT / PLAYERLIST).read_bytes()).hexdigest() == sha   # read-only
