"""FX3 (12-23, bug hunt B2): the weekly build prices on everything the closing
run did.

Issue 8 printed Garrett 57.5% to win the title beside a closing line whose own
run had him at 52.0%: the build read the live tags and nothing else, so the rest
entries, the "plays" entries and the NBA report were left out of its odds.
"""
import inspect
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))

import generate_stats_report as g                                 # noqa: E402
from league_state import needs_state                              # noqa: E402
from modules import closing_line as cl, tag_records               # noqa: E402
from modules.fetch_injury_statuses import Tags                    # noqa: E402

CLOSED = sorted(int(p.stem.split("week")[1]) for p in (ROOT / "output").glob("closing_line_week*.json")
                if p.stem.split("week")[1].isdigit())


@pytest.mark.slow
@pytest.mark.real
@needs_state("output/title_odds_history.jsonl", "output/tag_records.jsonl", "config/ROSTERS.json",
             why="the closing run's inputs and the weekly build's are the league's own files")
@pytest.mark.skipif(not CLOSED, reason="no closing line on file")
def test_the_same_state_gives_the_same_odds_in_both(tmp_path):
    from modules import title_odds_run as tor
    from modules.data_loader import load_all_data
    from modules.league_clock import league_now
    week = CLOSED[-1]
    d = load_all_data(ROOT, current_week=week - 1)
    src = cl.for_weekly_build(ROOT, week - 1, d.schedule["weeks"], d.nba_schedule, now=league_now())
    assert src["kind"] == "closing"
    at = g.closing_inputs(ROOT, src, d.nba_schedule)
    closing = cl.price(ROOT, week, sims=100, title_sims=60, write=False, out_base=tmp_path)["row"]
    sp = tor.run_pass(at["data"], seed=at["seed"], sims=60, statuses=at["tags"])
    got = tor.readouts(sp)
    for k in ("title_odds", "playoff_odds", "cup_odds"):
        assert got[k] == closing[k], k
    assert not list(tmp_path.rglob("*.json*"))                      # nothing written


def _row():
    tags = Tags({"A Man": "O"})
    tags.decided = {"rest": {"B Man": {"kind": "b2b"}}}
    tags.nba_outs = {"C Man": "2026-12-21"}
    return {"tags": tags, "run_id": "r1", "taken_at": "2026-12-21T09:00:00-08:00"}


def test_a_build_on_live_tags_gets_the_rest_plays_and_nba_report_verdicts(monkeypatch):
    row = _row()
    monkeypatch.setattr(tag_records, "latest", lambda base: row)
    monkeypatch.setattr(tag_records, "as_tags", lambda r: r["tags"])
    monkeypatch.setattr(cl, "align_to_close", lambda tags, rostered: (tags, [], []))
    live = Tags({"A Man": "GTD"})
    text = g.carry_verdicts(ROOT, live, ["A Man"])
    assert dict(live) == {"A Man": "GTD"}                            # the live tag stays the live tag
    assert live.decided == row["tags"].decided and live.nba_outs == row["tags"].nba_outs
    assert "r1" in text and "WARNING" not in text


def test_no_tag_record_says_what_the_odds_leave_out(monkeypatch):
    def none(base):
        raise tag_records.TagRecordError("no records")
    monkeypatch.setattr(tag_records, "latest", none)
    assert g.carry_verdicts(ROOT, Tags({}), []).startswith("WARNING: no rest entries")


def test_an_issue_that_prints_the_closing_line_reads_its_inputs_and_its_seed():
    src = inspect.getsource(g.main)
    assert "at_close = closing_inputs(base_path, line_source, data.nba_schedule)" in src
    assert 'data = at_close["data"]' in src and 'at_close["seed"]' in src and 'at_close["tags"]' in src
    assert "carry_verdicts(base_path, injury_statuses, _rostered)" in src
