"""A manager who moves between the nightly's two Yahoo reads (the transactions, then the rosters) costs one
re-read, not the run (12-21, #352's kind)."""
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "scripts")]
pytest.importorskip("yahoo_oauth")
import sync_transactions as st  # noqa: E402


def _mismatch(n):
    e = st.RosterMismatch("a move apart")
    e.logged = {"appended": n, "total": 5, "rows": ["a"]}
    return e


def _run(monkeypatch, results, **kw):
    calls, waits = [], []

    def once(base, **k):
        calls.append(k)
        r = results[len(calls) - 1]
        if isinstance(r, Exception):
            raise r
        return r
    monkeypatch.setattr(st, "_sync_once", once)
    monkeypatch.setattr("time.sleep", waits.append)
    return calls, waits, (lambda: st.nightly_sync(".", run_id="r", **kw))


def test_a_move_between_the_reads_is_read_again_once(monkeypatch):
    ok = {"week": 9, "log": {"appended": 1, "total": 6, "rows": ["b"]}}
    calls, waits, go = _run(monkeypatch, [_mismatch(2), ok])
    out = go()
    assert len(calls) == 2 and waits == [st.MOVED_WAIT_S]
    assert out["log"] == {"appended": 3, "total": 6, "rows": ["a", "b"]}        # both reads' news


def test_a_mismatch_that_stays_is_raised(monkeypatch):
    calls, waits, go = _run(monkeypatch, [_mismatch(0), _mismatch(0)])
    with pytest.raises(st.RosterMismatch):
        go()
    assert len(calls) == 2


def test_given_data_and_other_errors_are_never_retried(monkeypatch):
    calls, waits, go = _run(monkeypatch, [_mismatch(0)], live={"Nick": {}})
    with pytest.raises(st.RosterMismatch):
        go()
    calls2, waits2, go2 = _run(monkeypatch, [RuntimeError("no schedule")])
    with pytest.raises(RuntimeError, match="no schedule"):
        go2()
    assert len(calls) == len(calls2) == 1 and not waits and not waits2
