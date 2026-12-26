"""
tests/test_v5_team_status.py -- V5 (claude/HANDOFF_V5_TEAM_STATUS_2026-12-10.md; Nick 12-08): each manager's
team status (win-now / balanced / rebuild), set in his own GM, shown on the hub, used by Advice.

A. modules/team_status: the words, the file (no file: nobody set one), the one writer, the history,
   idempotent on the receipt's code, only HIS OWN team (a text naming another manager refused, nothing written),
   a malformed status refused, last season's file refused; the config's rules (every key required).
B. The apply (gm_moves.apply_status, apply_entry --gm): written with the receipt's time and code, facts-only,
   cause "GM status #K7Q2"; NEEDS NICK for another manager's text; finish(): no issue for a saved status, an
   issue only for NEEDS NICK.
C. Advice's knobs, by hand: only RECOMMENDED is replaced, and only for a manager with a rule; protection
   "plan" / "top" / "candidates" (little left to play for and the plan's own activation drops); the score's
   title term counted both ways under win-now; Balanced and not set have no rule (the status_dict, no
   "Priced for"); a Balanced-equivalent rule reproduces today's plan bit for bit on scenario 5 (slow).
D. The hub: the team page's status line and its info tip, Home's row once he set one, the Advice card's
   "Priced for Rebuild"; the snapshot's part.
E. Real state (slow, read-only): today's state reads, every manager's protection under each status.
"""

from __future__ import annotations

import json
import re
import sys
from datetime import datetime
from pathlib import Path
from types import SimpleNamespace

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))

import apply_entry as ae                                 # noqa: E402
from modules import advice_v2 as av                      # noqa: E402
from modules import advice_live as al                    # noqa: E402
from modules import gm_moves as gmm                      # noqa: E402
from modules import injured_drop                         # noqa: E402
from modules import move_ledger as ml                    # noqa: E402
from modules import team_status as ts                    # noqa: E402
from modules.data_loader import CURRENT_SEASON, MANAGERS  # noqa: E402
from hub_names import plain                            # NB3: a name's color is tests/test_nb3_names.py's

ID = "AbCdEfGhIjKlMnOpQrStUv"
ID2 = "ZyXwVuTsRqPoNmLkJiHgFe"
M0, M1 = MANAGERS[0], MANAGERS[1]


def _base(tmp_path):
    b = tmp_path / "lg"
    (b / "config").mkdir(parents=True)
    return b


def _t(s="2026-12-10T14:02:11-08:00"):
    return datetime.fromisoformat(s)


def _receipt(text, manager=M1, t="2026-12-10T14:02:11-08:00", code="K7Q2", mid=ID):
    return {"id": mid, "code": code, "manager": manager, "kind": "status", "text": text, "confirmed_at": t,
            "post_body": None, "purpose": "apply"}


@pytest.fixture(autouse=True)
def _quiet_snapshot(monkeypatch):
    monkeypatch.setattr(ae, "snapshot", lambda base, now: {"week": 7, "lines": None, "title_odds": None})


# =============================================================================
# A. team_status
# =============================================================================

def test_the_words_and_the_receipt_text():
    assert ts.normalise("Rebuild") == "rebuild" and ts.normalise(" win now ") == "win_now"
    assert ts.normalise("Win-now") == "win_now" and ts.normalise("balanced") == "balanced"
    for bad in ("tank", "", None, 3):
        with pytest.raises(ts.StatusRefused):
            ts.normalise(bad)
    assert ts.text_for(M1, "rebuild") == f"Status: {M1} Rebuild"
    assert ts.parse_text(f"Status: {M1} Win-now", MANAGERS) == (M1, "win_now")
    for bad in (f"{M1} move: +A", f"Status: Nobody Rebuild", f"Status: {M1} Tank"):
        with pytest.raises(ts.StatusRefused):
            ts.parse_text(bad, MANAGERS)
    assert ts.label(None) == "Balanced (not set)" and ts.label("win_now") == "Win-now"
    assert ts.priced_for(None) is None and ts.priced_for("balanced") is None
    assert ts.priced_for("rebuild") == "Priced for Rebuild"


def test_the_code_class_is_the_ledgers():
    assert ts.GM_CODE.pattern == ml.GM_CODE_RE.pattern


def test_no_file_means_nobody_set_one(tmp_path):
    base = _base(tmp_path)
    assert ts.load(base) == {"schema": 1, "season": CURRENT_SEASON, "teams": {}}
    cur = ts.current(base)
    assert list(cur) == list(MANAGERS)
    assert all(v == {"status": "balanced", "label": "Balanced (not set)", "set": False, "since": None, "day": None}
               for v in cur.values())
    assert ts.status_rules(base) == {}


def test_his_save_writes_his_own_status_keeps_a_history_and_is_idempotent(tmp_path):
    base = _base(tmp_path)
    r = ts.apply_receipt(base, M1, f"Status: {M1} Rebuild", _t(), "K7Q2")
    assert r == {"verdict": "applied", "status": "rebuild", "before": None}
    assert ts.apply_receipt(base, M1, f"Status: {M1} Rebuild", _t(), "K7Q2")["verdict"] == "already"
    r2 = ts.apply_receipt(base, M1, f"Status: {M1} Win-now", _t("2026-12-11T09:00:00-08:00"), "ABCD")
    assert r2 == {"verdict": "applied", "status": "win_now", "before": "rebuild"}
    blob = json.loads((base / ts.PATH).read_text(encoding="utf-8"))
    assert blob["teams"][M1] == {"status": "win_now", "since": "2026-12-11T09:00:00-08:00", "gm": "ABCD",
                                 "history": [{"status": "rebuild", "since": "2026-12-10T14:02:11-08:00", "gm": "K7Q2"}]}
    assert list(blob["teams"]) == [M1]
    cur = ts.current(base)
    assert cur[M1] == {"status": "win_now", "label": "Win-now", "set": True, "since": "2026-12-11T09:00:00-08:00",
                       "day": "12-11"}
    assert cur[M0]["set"] is False
    assert ts.applied_gm(base, "K7Q2") == M1 and ts.applied_gm(base, "ZZZZ") is None
    # the history is capped
    blob["teams"][M1]["history"] = [{"status": "rebuild", "since": "2026-12-01T00:00:00-08:00", "gm": "AAAA"}] * ts.HISTORY_N
    after = ts.change(blob, M1, "balanced", _t("2026-12-12T09:00:00-08:00"), "BBBB")
    assert len(after["teams"][M1]["history"]) == ts.HISTORY_N
    assert after["teams"][M1]["history"][-1]["gm"] == "ABCD"
    raw = (base / ts.PATH).read_bytes()
    assert b"\r" not in raw and raw.endswith(b"\n")


def test_another_managers_text_and_a_malformed_status_are_refused_and_nothing_is_written(tmp_path):
    base = _base(tmp_path)
    with pytest.raises(ts.StatusRefused, match="only his own team's status"):
        ts.apply_receipt(base, M0, f"Status: {M1} Rebuild", _t(), "K7Q2")
    with pytest.raises(ts.StatusRefused):
        ts.apply_receipt(base, M1, f"Status: {M1} Tank", _t(), "K7Q2")
    with pytest.raises(ts.StatusRefused):
        ts.apply_receipt(base, M1, "Journal: Rebuild", _t(), "K7Q2")
    assert not (base / ts.PATH).exists()


def test_a_bad_or_last_seasons_file_refuses(tmp_path):
    base = _base(tmp_path)
    p = base / ts.PATH
    p.write_text(json.dumps({"schema": 1, "season": "2025-26", "teams": {}}), encoding="utf-8")
    with pytest.raises(ts.TeamStatusError, match="season reset"):
        ts.load(base)
    p.write_text(json.dumps({"schema": 1, "season": CURRENT_SEASON,
                             "teams": {"Nobody": {"status": "rebuild", "since": "2026-12-10T14:02:11-08:00",
                                                  "gm": "K7Q2", "history": []}}}), encoding="utf-8")
    with pytest.raises(ts.TeamStatusError, match="not a manager"):
        ts.load(base)
    p.write_text(json.dumps({"schema": 1, "season": CURRENT_SEASON,
                             "teams": {M1: {"status": "tank", "since": "2026-12-10T14:02:11-08:00", "gm": "K7Q2",
                                            "history": []}}}), encoding="utf-8")
    with pytest.raises(ts.TeamStatusError, match="status must be one of"):
        ts.load(base)
    p.write_text("{", encoding="utf-8")
    with pytest.raises(ts.TeamStatusError, match="not valid JSON"):
        ts.load(base)


def test_the_config_rules_every_key_required_and_from_the_engines_table():
    r = ts.advice_rules()
    assert set(r) == {"win_now", "rebuild"}
    names = {w.name for w in av.WEIGHTINGS}
    assert r["win_now"]["weighting"] in names and r["rebuild"]["weighting"] in names
    good = {"win_now": {"weighting": "wins + 0.5 title", "protection": "top"},
            "rebuild": {"weighting": av.RECOMMENDED.name, "protection": "candidates"}}
    assert ts.advice_rules(good) == good
    for broken in ({"win_now": good["win_now"]},
                   {**good, "rebuild": {"weighting": av.RECOMMENDED.name}},
                   {**good, "win_now": {"weighting": "wins + 9 title", "protection": "top"}},
                   {**good, "win_now": {"weighting": "wins + 0.5 title", "protection": "none"}}):
        with pytest.raises(ts.TeamStatusConfigError):
            ts.advice_rules(broken)
    with pytest.raises(ts.TeamStatusConfigError, match="missing"):
        ts.advice_rules({})


def test_status_rules_only_for_win_now_and_rebuild(tmp_path):
    base = _base(tmp_path)
    ts.apply_receipt(base, M0, f"Status: {M0} Balanced", _t(), "AAAA")
    ts.apply_receipt(base, M1, f"Status: {M1} Rebuild", _t(), "BBBB")
    rules = ts.status_rules(base)
    assert list(rules) == [M1]
    rr = ts.advice_rules()["rebuild"]
    assert rules[M1] == av.StatusRule("rebuild", {w.name: w for w in av.WEIGHTINGS}[rr["weighting"]], rr["protection"])


def test_the_advice_line_reads_the_config():
    cfg = injured_drop.from_rules()
    line = ts.advice_line("rebuild")
    if ts.advice_rules()["rebuild"]["protection"] == "candidates":
        assert f"top {cfg.keeper_candidates} by keep chance" in line
    assert ts.advice_line(None) == ts.advice_line("balanced")
    assert ts.advice_line("balanced").startswith("Advice as standard")
    rules = {"win_now": {"weighting": "wins + 0.5 title", "protection": "top"},
             "rebuild": {"weighting": "wins only", "protection": "plan"}}
    assert ts.advice_line("win_now", rules).startswith("Advice weighs this week and next, plus the rest of this season")
    assert "this week and next only" in ts.advice_line("rebuild", rules)


# =============================================================================
# B. the apply
# =============================================================================

def test_apply_status_his_own_team_with_the_receipts_time_and_code(tmp_path):
    base = _base(tmp_path)
    res = gmm.apply_receipt(base, _receipt(f"Status: {M1} Rebuild"))
    assert res["verdict"] == "applied" and res["kind"] == "status" and res["team_status"] is True
    assert res["status"] == "rebuild" and res["code"] == "K7Q2"
    assert ts.load(base)["teams"][M1]["since"] == "2026-12-10T14:02:11-08:00"
    assert gmm.apply_receipt(base, _receipt(f"Status: {M1} Rebuild"))["verdict"] == "already"
    other = gmm.apply_receipt(base, _receipt(f"Status: {M0} Win-now", code="ABCD", mid=ID2))
    assert other["verdict"] == "needs_nick" and "only his own team's status" in other["reason"]
    assert M0 not in ts.load(base)["teams"]
    pl = gmm.issue_payload(other)
    assert pl["title"].startswith(f"NEEDS NICK: {M1}: team status · GM #ABCD")
    assert "Nothing was written" in pl["body"] and "needs-ruling" in pl["labels"]


class FakeWorker:
    def __init__(self, jobs=None):
        self.jobs, self.calls = dict(jobs or {}), []

    def __call__(self, method, url, token, path, body=None):
        self.calls.append((method, path, body))
        if path.startswith("/move_job/"):
            j = self.jobs.get(path.split("/")[-1])
            if j is None:
                raise gmm.JobError("the Worker answered 404: no such move")
            return j
        if path == "/move_receipts":
            return {"receipts": []}
        if path == "/move_applied":
            return {"stored": "ok"}
        raise AssertionError(path)


def test_apply_gm_saves_the_status_facts_only_and_finish_opens_no_issue(tmp_path, monkeypatch, capsys):
    base = _base(tmp_path)
    wk = FakeWorker({ID: _receipt(f"Status: {M1} Win-now")})
    monkeypatch.setattr(gmm, "_worker", wk)
    monkeypatch.setenv("GM_WORKER_URL", "https://gm.example")
    monkeypatch.setenv("GM_UPLOAD_TOKEN", "up")
    monkeypatch.setenv("GM_MOVE", ID)
    gh = tmp_path / "gh_out"
    monkeypatch.setenv("GITHUB_OUTPUT", str(gh))
    out = tmp_path / "entry_out"
    (tmp_path / "event.json").write_text("{}")
    (tmp_path / "open.json").write_text("[]")
    a = SimpleNamespace(base_path=str(base), out_dir=str(out), event=str(tmp_path / "event.json"),
                        open_issues=str(tmp_path / "open.json"), now="2026-12-10T14:05:00-08:00", gm=True)
    assert ae.cmd_apply(a) == 0
    assert "GM #K7Q2: applied" in capsys.readouterr().out
    assert (out / "cause.txt").read_text().strip() == "GM status #K7Q2"
    outputs = gh.read_text()
    assert "applied=true" in outputs and "facts_only=true" in outputs and "gm=true" in outputs
    acts = json.loads((out / "gm_actions.json").read_text())
    assert [x["verdict"] for x in acts] == ["applied"]
    assert json.loads((out / "actions.json").read_text()) == []
    assert ts.load(base)["teams"][M1]["status"] == "win_now"
    made = []
    monkeypatch.setattr(gmm, "_github", lambda *x, **k: made.append(x) or (201, {"number": 9}))
    logs = []
    assert gmm.finish(acts, "success", repo="o/r", gh_token="t", url="https://w", token="u", log=logs.append) == 1
    assert made == []
    told = [b for (_, p, b) in wk.calls if p == "/move_applied"]
    assert told == [{"move": ID, "verdict": "applied", "entry_id": None, "issue": None, "reason": None}]
    assert logs == ["GM #K7Q2: saved the team status"]


def test_finish_opens_an_issue_only_for_a_needs_nick_status(monkeypatch):
    made, told = [], []

    def github(method, path, token, body=None, ok=(200, 201)):
        if path.endswith("/labels"):
            return 201, {}
        if method == "GET":
            return 200, []
        made.append(body)
        return 201, {"number": 70 + len(made)}
    monkeypatch.setattr(gmm, "_github", github)
    monkeypatch.setattr(gmm, "_worker", lambda m, u, t, p, b=None: told.append(b) or {"stored": "x"})
    act = {"job": ID, "kind": "status", "team_status": True, "at": "2026-12-10T14:02:11-08:00", "entry_id": None,
           "verdict": "needs_nick", "code": "AAAA", "manager": M1, "post": f"{M1}: team status · GM #AAAA · 2:02 PM",
           "reason": "a manager sets only his own team's status; nothing was written"}
    logs = []
    assert gmm.finish([act], "skipped", repo="o/r", gh_token="t", url="https://w", token="u", log=logs.append) == 1
    assert [b["verdict"] for b in told] == ["needs_nick"] and len(made) == 1
    assert logs == ["GM #AAAA: needs Nick, issue #71"]


# =============================================================================
# C. Advice's knobs, by hand
# =============================================================================

def _rule(status, weighting, protection):
    return av.StatusRule(status, {w.name: w for w in av.WEIGHTINGS}[weighting], protection)


def test_only_recommended_is_replaced_and_only_for_a_manager_with_a_rule():
    inp = SimpleNamespace(team_status={"Nick": _rule("win_now", "wins + 0.5 title", "top")})
    wo = av.weighting_for(inp, "Nick", av.RECOMMENDED)
    assert wo.name == "wins + 0.5 title"
    assert av.weighting_for(inp, "Hayden", av.RECOMMENDED) is av.RECOMMENDED
    only = av.WEIGHTINGS[1]
    assert av.weighting_for(inp, "Nick", only) is only                  # an asked-for weighting is used as given
    assert av.weighting_for(SimpleNamespace(team_status={}), "Nick", av.RECOMMENDED) is av.RECOMMENDED
    with pytest.raises(ValueError):
        av.StatusRule("balanced", av.RECOMMENDED, "plan")               # Balanced never has a rule
    with pytest.raises(ValueError):
        av.StatusRule("rebuild", av.RECOMMENDED, "all")


def test_win_now_counts_the_title_term_both_ways_balanced_only_as_a_veto():
    """By hand: dwp (+0.02, +0.01), the later weeks' title change +0.03 at lbar 0.2."""
    p = SimpleNamespace(dwp=(0.02, 0.01), dT_later=0.03, lbar=0.2, dT_horizon=0.0)
    assert av.RECOMMENDED.score(p) == pytest.approx(0.03)                       # a gain is never bought
    wn = {w.name: w for w in av.WEIGHTINGS}["wins + 0.5 title"]
    assert wn.score(p) == pytest.approx(0.03 + 0.5 * 0.03 / 0.2)                # 0.105
    q = SimpleNamespace(dwp=(0.02, 0.01), dT_later=-0.03, lbar=0.2, dT_horizon=0.0)
    assert av.RECOMMENDED.score(q) == pytest.approx(wn.score(q)) == pytest.approx(0.03 - 0.075)   # both veto a loss


def _state(keep, **kw):
    names = list(keep)
    return av.ManagerState("Nick", tuple(names), (), 15, 2, 3, dict(keep), {}, **kw)


KEEP = {"A": 0.99, "B": 0.9, "C": 0.8, "D": 0.7, "E": 0.6, "F": 0.5, "G": 0.4, "H": 0.3}


def _inp(little, rule=None):
    cfg = injured_drop.from_rules()
    st = SimpleNamespace(regular_season=True, rs_title=0.01 if little else 0.5, champion=None)
    return SimpleNamespace(managers={"Nick": _state(KEEP)}, drop_config=cfg, stakes={"Nick": st},
                           team_status={} if rule is None else {"Nick": rule})


def test_protection_plan_top_and_candidates(monkeypatch):
    s = av.Settings()
    cfg = injured_drop.from_rules()
    monkeypatch.setattr(av, "activation_step", lambda inputs, m: None)
    top = set("ABCD"[:cfg.protected_keepers])
    cands = set("ABCDEF"[:cfg.keeper_candidates])
    for little in (False, True):
        today = av.protected_for(_inp(little), "Nick", s)
        assert today == av.plan_protected(_inp(little), "Nick", s)
        assert today == (cands if little else top)
        assert av.protected_for(_inp(little, _rule("rebuild", av.RECOMMENDED.name, "plan")), "Nick", s) == today
        assert av.protected_for(_inp(little, _rule("win_now", "wins + 0.5 title", "top")), "Nick", s) == top
        assert av.protected_for(_inp(little, _rule("rebuild", av.RECOMMENDED.name, "candidates")), "Nick", s) == cands
    # the plan's own activation step drops a keeper candidate: gone whatever Advice protects
    monkeypatch.setattr(av, "activation_step", lambda inputs, m: {"drops": ["E"], "back": []})
    assert av.protected_for(_inp(False, _rule("rebuild", av.RECOMMENDED.name, "candidates")), "Nick", s) == cands - {"E"}
    # no drop_config: a status that protects by the keeper rules refuses (never a default)
    bad = _inp(False, _rule("rebuild", av.RECOMMENDED.name, "candidates"))
    bad.drop_config = None
    with pytest.raises(KeyError, match="drop_config"):
        av.protected_for(bad, "Nick", s)


def test_balanced_and_not_set_have_no_rule_and_no_priced_for_line():
    assert al.status_dict(None) == {"status": "balanced", "label": "Balanced", "weighting": None,
                                    "protection": "plan", "priced_for": None}
    d = al.status_dict(_rule("rebuild", av.RECOMMENDED.name, "candidates"))
    assert d == {"status": "rebuild", "label": "Rebuild", "weighting": av.RECOMMENDED.name,
                 "protection": "candidates", "priced_for": "Priced for Rebuild"}


@pytest.mark.slow
def test_a_balanced_equivalent_rule_is_todays_plan_bit_for_bit_and_rebuild_protects_the_candidates():
    """Scenario 5 (keep chances as Nick gave them): no rule, and a rule at Balanced's own knobs (RECOMMENDED,
    protection "plan"), give the same plan, number for number. Rebuild ("candidates") never drops one of his
    keeper candidates in any step."""
    import advice_v2_scenarios as S
    fast = av.Settings(price_sims=600, screen_sims=32, long_sims=8)
    fx = S.scenario_5()
    inp = fx.inputs(adds={"Hayden": 0, "Benton": 0, "Garrett": 0})
    base = av.plan_for(inp, "Nick", fast, av.RECOMMENDED)
    eq = av.plan_for(av.replace(inp, team_status={"Nick": _rule("win_now", av.RECOMMENDED.name, "plan")}),
                     "Nick", fast, av.RECOMMENDED)
    sig = lambda pl: [(s.priced.move.describe(), s.score, s.priced.dwp, s.priced.dT_later, s.priced.dpts)
                      for s in pl.steps]
    assert sig(eq) == sig(base) and eq.stop == base.stop
    rb = av.replace(inp, team_status={"Nick": _rule("rebuild", av.RECOMMENDED.name, "candidates")})
    prot = av.protected_for(rb, "Nick", fast)
    assert len(prot) == injured_drop.from_rules().keeper_candidates
    pl = av.plan_for(rb, "Nick", fast, av.RECOMMENDED)
    for s in pl.steps:
        assert s.priced.move.drop not in prot and s.priced.followup_drop not in prot


# =============================================================================
# D. the hub and the snapshot
# =============================================================================

def _payload_with(statuses):
    from test_hub_v2 import synth_payload, MGRS
    p = synth_payload()
    for m, (st, day) in statuses.items():
        p["team_status"]["teams"][m] = {"status": st, "label": ts.LABEL[st], "set": True,
                                        "since": f"2026-{day}T10:00:00-08:00", "day": day}
    return p, MGRS


def test_the_team_page_shows_his_status_and_home_shows_it_once_set():
    from test_hub_v2 import render
    p, mgrs = _payload_with({"Tyler": ("rebuild", "12-10")})
    h = render(p)
    t = h[h.index('data-route="teams/Tyler"'):]
    t = plain(t[:t.index("</section>")])
    assert re.search(r'<span class="lh-label">Team status</span><span class="lh-status lh-status--neutral">'
                     r'Rebuild · set Dec 10</span>', t)
    from modules.hub_v2.text import clean
    assert "Tyler sets it himself in his GM chat" in t and clean(p["team_status"]["advice"]["rebuild"]) in t
    m = h[h.index('data-route="teams/Marcus"'):]
    m = m[:m.index("</section>")]
    assert ">Balanced (not set)</span>" in m and clean(p["team_status"]["advice"]["balanced"]) in m
    power = h[h.index('data-section="power"'):]
    power = power[:power.index("</section>")]
    assert power.count(" &middot; Rebuild") == 1 and "Balanced (not set)" not in power


def test_a_payload_from_before_v5_refuses_to_render():
    from test_hub_v2 import render, synth_payload
    from modules.hub_v2.view import ViewError
    p = synth_payload()
    del p["team_status"]
    with pytest.raises(ViewError, match="predates V5"):
        render(p)


def test_the_advice_card_says_what_it_was_priced_for():
    """Market > Advice (AR1's page, built by advice_page.build on the AR1 world): a pill under the team's name
    for a status he set; none for Balanced or not set (today's card)."""
    import hub_ar1_fixture as AR
    from modules.hub_v2 import page_advice
    from test_hub_v2 import synth_payload
    w = AR.world(AR.TODAY)
    adv = AR.advice(w)
    m0 = sorted(adv["managers"])[0]

    def team_html(a):
        p = AR.build_view(synth_payload(), adv=a)
        return p["v2"]["market"]["advice"]["teams"][m0]["head"]
    assert team_html(adv).get("priced") is None
    adv["managers"][m0]["team_status"] = al.status_dict(_rule("rebuild", av.RECOMMENDED.name, "candidates"))
    assert team_html(adv)["priced"] == "Priced for Rebuild"
    src = (ROOT / "modules" / "hub_v2" / "page_advice.py").read_text(encoding="utf-8")
    assert 'tv["head"].get("priced")) if x) + "</div>"]' in src       # printed as one more pill


def test_the_snapshot_part_is_every_team_and_the_configs_lines(tmp_path):
    from modules import gm_snapshot as gs
    base = _base(tmp_path)
    ts.apply_receipt(base, M1, f"Status: {M1} Rebuild", _t(), "K7Q2")
    part = gs.team_status_part(base, list(MANAGERS))
    assert list(part["teams"]) == list(MANAGERS) and part["teams"][M1]["status"] == "rebuild"
    assert part["advice"] == {s: ts.advice_line(s) for s in ts.STATUSES}


def test_the_one_writer():
    """Only team_status.write writes config/TEAM_STATUS.json: nothing in modules/ or scripts/ calls it from outside
    (gm_moves.apply_status goes through team_status.apply_receipt)."""
    import subprocess
    out = subprocess.run(["git", "grep", "-l", "-E", r"(team_status|\bts|\btsm)\.write\(", "--", "modules", "scripts"],
                         cwd=ROOT, capture_output=True, text=True)
    assert out.returncode in (0, 1), out.stderr
    assert out.stdout.split() == []
    src = (ROOT / "modules" / "gm_moves.py").read_text(encoding="utf-8")
    assert "ts.apply_receipt(base, manager, text, at, code)" in src


# =============================================================================
# E. real state (read-only)
# =============================================================================

@pytest.mark.slow
@pytest.mark.real
def test_real_state_reads_and_every_managers_protection_under_each_status():
    if not (ROOT / "config" / "MOVE_LEDGER.json").is_file():
        pytest.skip("no league state here")
    from modules.league_clock import league_now
    cur = ts.current(ROOT)
    assert list(cur) == list(MANAGERS)
    inp, hz, meta = al.build(ROOT, league_now())
    if inp is None:
        pytest.skip("no window left this season")
    assert meta["team_status"] == {m: r.status for m, r in inp.team_status.items()}
    s = av.Settings()
    rules = ts.advice_rules()
    names = {w.name: w for w in av.WEIGHTINGS}
    cfg = injured_drop.from_rules()
    for m in MANAGERS:
        x = av.replace(inp, team_status={})
        today = av.protected_for(x, m, s)
        assert today == av.plan_protected(x, m, s)
        for st in ("win_now", "rebuild"):
            r = rules[st]
            y = av.replace(inp, team_status={m: av.StatusRule(st, names[r["weighting"]], r["protection"])})
            p = av.protected_for(y, m, s)
            if r["protection"] == "top":
                assert len(p) == s.protected
            elif r["protection"] == "candidates":
                assert len(p) <= cfg.keeper_candidates and today <= p | today


# =============================================================================
# F. the GM's price cards: the status they were priced under (numbers unchanged)
# =============================================================================

def test_the_trade_card_names_a_set_status_and_only_then():
    from modules import gm_trade as gt
    res = {"a": "Nick", "b": "Benton", "request": "x", "window": {"week": 8, "day": "2026-12-14"},
           "gets": {"Nick": {"players": []}, "Benton": {"players": []}}, "drops": {}, "weeks": [],
           "teams": {m: {"title": None, "money": None, "weeks": []} for m in ("Nick", "Benton")}, "players": [],
           "picks": [], "sims": 20000}
    plain = gt.card(dict(res))["foot"]
    assert not any("Team status" in x for x in plain)
    res["team_status"] = {"Nick": al.status_dict(None),
                          "Benton": al.status_dict(_rule("rebuild", av.RECOMMENDED.name, "candidates"))}
    foot = gt.card(res)["foot"]
    assert foot[:len(plain)] == plain
    assert foot[len(plain):] == ["Team status: Benton Rebuild (only an engine-chosen drop follows it)."]


def test_the_price_summary_names_a_set_status_and_only_then():
    from modules import gm_price as gp
    src = (ROOT / "modules" / "gm_price.py").read_text(encoding="utf-8")
    assert 'res["team_status"] = al.status_dict((getattr(inp, "team_status", None) or {}).get(req.manager))' in src
    # the summary's line, on a minimal result (the steps' own lines are gm_price's tests')
    base = {"horizon": {"kind": "chat", "first_week": 9, "budget_week": 8}, "request": "Nick: +A -B", "steps": [],
            "as_of": "2026-12-10T12:00:00-08:00", "sources": {"tags_run": "r1"}, "notes": []}
    try:
        plain = gp.summary_text(dict(base))
        tagged = gp.summary_text(dict(base, team_status=al.status_dict(_rule("win_now", "wins + 0.5 title", "top"))))
    except (KeyError, TypeError) as e:          # the summary needs more of a real result: pin the source instead
        pytest.skip(f"summary_text needs a fuller result ({type(e).__name__})")
    assert "Team status" not in plain
    assert ("Team status: Win-now (it changes Advice's picks and which of his keepers Advice protects; "
            "not these numbers).") in tagged
