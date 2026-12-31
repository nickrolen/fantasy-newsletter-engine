"""Pytest configuration: make the project root importable."""
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))


# ---------------------------------------------------------------------------
# The price lock (modules/price_lock, step 1a). Re-pricing is refused from a
# league day's first tip until the day ends, judged on the wall clock -- so a
# test that re-prices would pass at 10 AM and fail at 8 PM, and every test
# whose fixture schedule has no tip times would refuse. Every test therefore
# sees prices UNLOCKED, unless it is marked real_price_lock: those (all in
# tests/test_price_lock.py) run the real lock, including the check that every
# re-price path consults it. Production code has no such switch.
# ---------------------------------------------------------------------------
import pytest  # noqa: E402


def pytest_configure(config):
    config.addinivalue_line(
        "markers", "real_price_lock: run against the real price lock, not the test default "
                   "(prices unlocked)")


@pytest.fixture(autouse=True)
def _no_yahoo_pages(monkeypatch):
    """YD1: a run's step reads Yahoo's website once a day; no test ever does."""
    from modules import yahoo_daily

    def refuse(url):
        raise RuntimeError("no network in the tests")
    monkeypatch.setattr(yahoo_daily, "fetch_page", refuse)
    monkeypatch.setattr(yahoo_daily, "pause", lambda s: None)


@pytest.fixture(autouse=True)
def _prices_unlocked_unless_marked(request, monkeypatch):
    if request.node.get_closest_marker("real_price_lock"):
        return
    from modules import price_lock

    def unlocked(now=None, schedule=None):
        return {"locked": False, "league_day": None, "now": None, "first_tip": None,
                "_test_default": True}
    monkeypatch.setattr(price_lock, "status", unlocked)


# ---------------------------------------------------------------------------
# Two tiers (task 50, 11-16; pytest.ini). A builder runs the fast tier,
#     python -m pytest -m "not slow" -n 3 -q -p no:cacheprovider
# and it has to stay fast: tests drift. In a run that deselects "slow", any
# test NOT marked slow whose setup + call takes over FAST_TIER_LIMIT_S is named
# at the end of the run, with its time. A WARNING, not a failure (Nick, 12-24:
# a slow laptop turned 11 to 14 good tests red, twice in two days, beside the
# one real failure). tests/test_tiers.py tests this guard.
# ---------------------------------------------------------------------------
# 8 s, not 3 (11-17): under -n 3 on the VM's 2 cores a 0.1 s test took 5.2 s and a
# first git status 4-7 s. The guard is for a test that really belongs in the slow tier
# (those take 10 s and up), not for contention noise.
FAST_TIER_LIMIT_S = 8.0


def fast_tier_run(markexpr):
    """True when the run's -m expression deselects the slow tier."""
    return bool(markexpr) and "not slow" in " ".join(str(markexpr).split())


def tier_overrun(is_slow, markexpr, seconds, limit=FAST_TIER_LIMIT_S):
    """The warning for a fast-tier test over the limit, else None."""
    if is_slow or not fast_tier_run(markexpr) or seconds <= limit:
        return None
    return (f"this test is not marked slow but took {seconds:.1f} s (setup + call) in the fast "
            f"tier (limit {limit:.0f} s). Make it faster, or mark it @pytest.mark.slow "
            f"(pytest.ini, tests/conftest.py).")


@pytest.hookimpl(hookwrapper=True)
def pytest_runtest_makereport(item, call):
    outcome = yield
    rep = outcome.get_result()
    if rep.when == "setup":
        item._tier_setup_s = rep.duration if rep.passed else None
        return
    if rep.when != "call" or not rep.passed or getattr(item, "_tier_setup_s", None) is None:
        return
    # S3: a shared one-time build (tests/shared_build.py) is not this test's cost
    shared = _shared_spent() - item._tier_shared0 if getattr(item, "_tier_shared0", None) is not None else 0.0
    msg = tier_overrun(item.get_closest_marker("slow") is not None,
                       item.config.option.markexpr, item._tier_setup_s + rep.duration - shared)
    if msg:
        rep.user_properties.append((OVERRUN, f"{item._tier_setup_s + rep.duration - shared:.1f} s  {rep.nodeid}"))


OVERRUN = "over the fast tier's limit"          # user_properties reach the terminal through xdist


def pytest_terminal_summary(terminalreporter):
    slow = sorted({v for rep in terminalreporter.stats.get("passed", []) for k, v in rep.user_properties if k == OVERRUN},
                  key=lambda x: -float(x.split(" ")[0]))
    if slow:
        terminalreporter.section(f"{len(slow)} test(s) over {FAST_TIER_LIMIT_S:.0f} s: passed, only slow", sep="-")
        for x in slow:
            terminalreporter.line(x)


# ---------------------------------------------------------------------------
# The live move ledger (5f item 4). A test whose league is made up must not
# read the league's REAL move ledger (config/MOVE_LEDGER.json,
# data/move_ledger_states.jsonl): with a real entry pending (Hayden's entry 8,
# 11-23 -> 11-30) such tests failed against their made-up rosters ("week 7:
# ledger -Day'Ron Sharpe for Hayden, who is not on his roster"), and they pass
# or fail with the calendar and the state pulled. move_ledger's two readers
# raise when they are pointed at the project root from a test that is not a
# real-data test: one marked `real`, or skipped by league_state.needs_state
# when the state is absent. Give a made-up league an empty or fixture ledger
# (data.known_moves / data.start_adds_used, or a base_path under tmp_path).
# Set at configure time, not as a fixture, so a module-scoped fixture that
# builds a world is caught too (it is set up inside the first test's setup).
# ---------------------------------------------------------------------------
class LiveStateInTest(RuntimeError):
    """A made-up league read the real league's state."""


_CURRENT_TEST = {"item": None}
STATE_SKIP_REASON = "league state not in this checkout"


def real_data_test(item) -> bool:
    if item is None:
        return True                     # collection / import time: not a test's league
    if item.get_closest_marker("real") is not None:
        return True
    return any(STATE_SKIP_REASON in str(m.kwargs.get("reason", ""))
               for m in item.iter_markers("skipif"))


def _guard_live_ledger():
    from modules import move_ledger as ml
    root = PROJECT_ROOT.resolve()

    def guard(fn, rel):
        if getattr(fn, "_live_guard", False):
            return fn

        def reader(base_path=".", *a, **k):
            item = _CURRENT_TEST["item"]
            if Path(base_path).resolve() == root and not real_data_test(item):
                raise LiveStateInTest(
                    f"{item.nodeid if item else '?'} read the REAL {rel} (base {base_path!r}). A "
                    "made-up league gets an empty or fixture ledger (data.known_moves = {}, "
                    "data.start_adds_used = {}, or a base_path under tmp_path); a test of the real "
                    "league is marked @pytest.mark.real (tests/conftest.py, 5f item 4)")
            return fn(base_path, *a, **k)
        reader._live_guard = True
        reader.__wrapped__ = fn
        return reader
    ml.read_rows = guard(ml.read_rows, ml.LEDGER_FILE.as_posix())
    ml.read_states = guard(ml.read_states, ml.STATES_FILE.as_posix())


@pytest.hookimpl(tryfirst=True)
def pytest_runtest_setup(item):
    _CURRENT_TEST["item"] = item
    item._tier_shared0 = _shared_spent()
    if item.get_closest_marker("needs_yahoo_oauth") is not None and _yahoo_oauth_missing():
        pytest.skip(YAHOO_SKIP)


def _shared_spent() -> float:
    """Seconds this process has spent on shared one-time builds (tests/shared_build.py)."""
    try:
        import shared_build
    except ImportError:
        return 0.0
    return shared_build.spent()


@pytest.hookimpl(trylast=True)
def pytest_runtest_teardown(item, nextitem):
    _CURRENT_TEST["item"] = item


@pytest.hookimpl(trylast=True)
def pytest_sessionstart(session):
    session.config.addinivalue_line(
        "markers", "real: reads the league's real state on purpose (the live move ledger and "
                   "the like; 5f item 4)")
    _guard_live_ledger()


# ---------------------------------------------------------------------------
# EP1 (12-07): markers that keep a test out of both tiers unless the run's -m
# names them. Each is listed in pytest.ini with what it is and how to run it.
#   data_check     today's league against a band measured from history (the
#                  baseline hazard's ppg band): a report on the data, not a
#                  test of the code. python -m pytest -m data_check -s
#   cloud_covered  a real-state test whose work the cloud's own runs do every
#                  night (the advice pass on the real state). Left out on
#                  Nick's machine; python -m pytest -m cloud_covered runs it.
# A test with either marker is DESELECTED (counted as "deselected") from any
# run whose -m expression doesn't mention the marker's name.
# needs_yahoo_oauth: the test imports scripts/sync_transactions.py, which
# imports yahoo_oauth at the top; skipped where the package isn't installed
# (the builders' VM), run everywhere else. No test calls Yahoo.
# ---------------------------------------------------------------------------
import importlib.util  # noqa: E402
import re  # noqa: E402

OPT_IN = {
    "data_check": "today's league against a band from history; a report on the data, not a code test "
                  "(python -m pytest -m data_check -s)",
    "cloud_covered": "a real-state test whose work the cloud's runs already do every night "
                     "(python -m pytest -m cloud_covered)",
}
YAHOO_SKIP = ("yahoo_oauth is not installed here (the builders' VM): this test imports "
              "scripts/sync_transactions.py. It runs on Nick's machine and in the cloud.")


def opted_out(item, markexpr):
    """The OPT_IN marker that keeps `item` out of a run with this -m expression, or None."""
    expr = str(markexpr or "")
    for name in OPT_IN:
        if item.get_closest_marker(name) is not None and not re.search(rf"\b{name}\b", expr):
            return name
    return None


# "Before a push" (EP1): the fast tier without the hub page's synthetic render and publish
# suites, whose files took 505 of the fast tier's 860 test-seconds in the VM (12-07, junit,
# -n 3). The files are marked hub_heavy here, at collection, so no test file changes. Run the
# whole fast tier instead when the push touches the hub (modules/hub_v2/, hub_*.py).
HUB_HEAVY_FILES = (
    "test_hub_v2_league.py", "test_5b.py", "test_hub_switch.py", "test_hub_v2_players.py",
    "test_ar1_advice_redesign.py", "test_pc1_player_card.py", "test_mv1_money_view.py",
    "test_4c7_awards_ext.py", "test_ts2_stats_pages.py", "test_hub_v2.py", "test_bx1_box_score.py",
    "test_hub_v2_market.py", "test_pf1_positional_fit.py", "test_5e.py", "test_4a4_ovr.py",
    "test_ln1_last_night.py", "test_5d1_page.py", "test_fo2_front_office.py", "test_5d2_page.py",
    "test_5c_page.py", "test_fo1_front_office.py", "test_ag3a_fonts.py", "test_s4_payload.py",
    "test_hf1_flags.py", "test_mc1_matchup_card.py",
)


# 12-24: the tests of the league's REAL state that had no skip of their own, so a clean checkout (the public CI)
# failed on every push and a real failure there could not be seen. tests/needs_league_state.txt lists them.
NEEDS_STATE_LIST = Path(__file__).resolve().parent / "needs_league_state.txt"


def needs_state_ids(path=NEEDS_STATE_LIST) -> frozenset:
    return frozenset(x.strip() for x in path.read_text(encoding="utf-8").splitlines()
                     if x.strip() and not x.startswith("#"))


def league_state_absent(root=PROJECT_ROOT) -> bool:
    """A checkout with no league in it at all. One file missing beside the other is a broken pull: the tests run."""
    return not any((Path(root) / r).exists() for r in ("config/RECORDS.json", "data/PLAYERLOG.xlsx"))


def pytest_collection_modifyitems(config, items):
    absent = needs_state_ids() if league_state_absent() else frozenset()
    for item in items:
        if item.nodeid.split("[")[0] in absent:
            item.add_marker(pytest.mark.skip(reason=f"{STATE_SKIP_REASON}: listed in tests/needs_league_state.txt"))
    keep, out = [], []
    for item in items:
        if Path(str(item.fspath)).name in HUB_HEAVY_FILES:
            item.add_marker(pytest.mark.hub_heavy)
        (out if opted_out(item, config.option.markexpr) else keep).append(item)
    if out:
        config.hook.pytest_deselected(items=out)
        items[:] = keep


def pytest_report_header(config):
    return ("EP1: data_check and cloud_covered tests run only when -m names them "
            "(pytest.ini); needs_yahoo_oauth skips without yahoo_oauth")


def _yahoo_oauth_missing():
    return importlib.util.find_spec("yahoo_oauth") is None


@pytest.fixture
def league_starts(monkeypatch):
    """B6 "off": a season so far is the games started in a league lineup, at k0 20. For a made-up league, which has
    no NBA box scores (data/player_actuals.json), or an answer pinned before B6 went on (12-29). "On" is
    test_fx4_value_and_prices, test_shrinkage_curve and test_projection_error."""
    from modules import data_loader as dl
    monkeypatch.setitem(dl._LEAGUE_CONFIG["projection_shrinkage"], "all_nba_games", "off")
