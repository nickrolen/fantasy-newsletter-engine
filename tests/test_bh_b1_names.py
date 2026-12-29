"""Bug hunt B1 (12-23): a player's season is found whatever spelling the log and Yahoo's list use."""
import pytest
import sys
from pathlib import Path
from types import SimpleNamespace as NS

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from modules import projections as P                                             # noqa: E402


@pytest.mark.usefixtures("league_starts")
def test_an_accented_or_initialled_name_finds_his_games(monkeypatch):
    st = lambda g, f: {"actual_fppg": f, "games": g, "std": 9.0, "total_fp": g * f}
    monkeypatch.setattr(P, "compute_actual_stats", lambda d: {
        "Luka Doncic": st(24, 56.5), "Alperen Sengun": st(26, 43.0), "Nickeil Alexander-Walker": st(13, 28.0)})
    proj = {n: NS(actual_fppg=None, actual_games=0, actual_std=None)
            for n in ("Luka Don\u010di\u0107", "Alperen \u015eeng\u00fcn", "N. Alexander-Walker", "Nobody Atall")}
    P.populate_actual_stats(proj, None)
    assert [p.actual_games for p in proj.values()] == [24, 26, 13, 0]
    assert proj["Luka Don\u010di\u0107"].actual_fppg == 56.5 and proj["Nobody Atall"].actual_fppg is None
