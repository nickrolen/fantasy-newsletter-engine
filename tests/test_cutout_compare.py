"""
12-02 follow-up to PC1's cut-outs (Nick: "guys are missing shoulders a lot of
the time", about 1 in 3): `compare` cuts a few named players several ways side
by side, and the full run takes a model, a cut and an erode. Drawn figures only;
no real headshot is opened.
"""

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tests"))

from modules import headshot_cutouts as hc                                        # noqa: E402
from test_pc1_player_card import _figure, _lib, _remover                           # noqa: E402


def test_erode_pulls_the_edge_in_and_a_looser_cut_keeps_more():
    import numpy as np
    _img, mask = _figure()
    a0 = hc.tidy_mask(mask, erode=0, feather=0)
    a2 = hc.tidy_mask(mask, erode=2, feather=0)
    assert (a2 > 0).sum() < (a0 > 0).sum() and ((a2 > 0) & (a0 == 0)).sum() == 0   # only shrinks
    soft = mask.copy()
    soft[230:, :] = np.where(soft[230:, :] > 0, 90, 0)                           # shoulders the model is half-sure of
    assert hc.tidy_mask(soft, thresh=128, feather=0)[285, 100] == 0
    assert hc.tidy_mask(soft, thresh=64, feather=0)[285, 100] == 255


def test_the_compare_sheet_shows_each_player_each_way_and_changes_nothing(tmp_path):
    _lib(tmp_path)
    asked = []

    def remover_for(model):
        asked.append(model)
        return _remover()
    n = hc.compare_sheet(tmp_path, ["alpha-drawn", "beta-drawn"], tmp_path / "c.html", remover_for=remover_for)
    html = (tmp_path / "c.html").read_text(encoding="utf-8")
    assert n == 2 and html.count("<tr><th>") == 3                  # the header + 2
    assert all(lab in html for lab, *_ in hc.COMPARE)
    assert html.count("data:image/webp;base64,") == 2 * len(hc.COMPARE) * 2       # two bands per cell
    assert sorted(asked) == sorted({m for _l, m, _t, _e in hc.COMPARE})           # one remover per model
    assert not hc.cut_dir(tmp_path).exists()                                     # the library is untouched


def test_the_script_compares_by_name_and_redoes_all_one_way(tmp_path):
    sys.path.insert(0, str(ROOT / "scripts"))
    import headshot_cutouts as script
    _lib(tmp_path)
    said = []
    assert script.main(["--base-path", str(tmp_path), "compare", "Alpha Drawn", "Beta Drawn"],
                       out=said.append, remover=_remover()) == 0
    assert said[-1].startswith("Comparison:") and (tmp_path / script.COMPARE_SHEET).is_file()
    assert not hc.cut_dir(tmp_path).exists()
    said.clear()
    assert script.main(["--base-path", str(tmp_path), "compare", "Nobody"], out=said.append) == 1
    assert said[0].startswith("REFUSED")
    said.clear()
    assert script.main(["--base-path", str(tmp_path), "--force", "--thresh", "64", "--erode", "1"],
                       out=said.append, remover=_remover()) == 0
    assert any(x.startswith("2 made") for x in said)


def test_a_model_that_wont_load_or_run_shows_in_its_column_and_the_rest_go_on(tmp_path):
    _lib(tmp_path)
    loaded, said = [], []
    models = [m for _l, m, _t, _e in hc.COMPARE]

    def remover_for(model):
        if model == models[-1]:
            raise MemoryError("bad allocation")
        loaded.append(model)
        if model == models[-2]:
            def boom(im):
                raise RuntimeError("Failed to allocate memory")
            return boom
        return _remover()
    hc.compare_sheet(tmp_path, ["alpha-drawn"], tmp_path / "c.html", remover_for=remover_for, echo=said.append)
    html = (tmp_path / "c.html").read_text(encoding="utf-8")
    assert f"{models[-1]} would not load: MemoryError" in html and f"{models[-2]} failed: RuntimeError" in html
    assert html.count("data:image/webp;base64,") == 2 * (len(hc.COMPARE) - 2)
    assert loaded == list(dict.fromkeys(models[:-1]))                              # one at a time, in order
    assert any("would not load" in x for x in said)
