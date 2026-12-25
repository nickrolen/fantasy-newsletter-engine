"""The GM chat's league snapshot (modules/gm_snapshot.py;
claude/HUB_GM_CHAT_DESIGN_2026-12-01.md s.4). Made-up data, except the one
real-state test (-m real)."""

from __future__ import annotations

import json
import sys
import threading
from datetime import date, datetime
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from types import SimpleNamespace as NS
from zoneinfo import ZoneInfo

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from modules import gm_snapshot as gs                    # noqa: E402

PT = ZoneInfo("America/Los_Angeles")

LATEST = {"run_id": "r1", "as_of": "2026-12-01T00:10:00-08:00", "horizon": {"weeks": [8, 9]},
          "goals": {"goals": [{"key": "next", "chip": "Wk 8"}, {"key": "ros", "chip": "Rest of season"}],
                    "managers": {"Marcus": {
                        "next": {"options": [{"rank": i, "kind": "add_drop", "add": f"FA {i}", "drop": "Bench",
                                              "title_odds": 0.01 * i, "dwp": [0.02, 0.01], "extra": "x"}
                                             for i in range(1, 6)]},
                        "ros": {"options": [{"rank": 1, "kind": "il_stash", "add": "Hurt Star", "title_odds": 0.026,
                                             "back_week": 13}]},
                        "week:9": {"claim": {"head": "Claim in the chat during week 8 · joins Mon 12-21",
                                             "joins": "2026-12-21", "budget_week": 8,
                                             "horizon": {"weeks": [9, 10]}},
                                   "options": [{"rank": 1, "kind": "add_drop", "add": "LeBron", "drop": "Big",
                                                "dwp": [0.074, -0.006]}]},
                        "week:12": {"error": "not priced"}}}}}


def test_options_keep_the_top_three_of_each_goal_and_only_their_fields():
    out = gs._options(LATEST, "Marcus")
    by = {g["key"]: g for g in out}
    assert by["next"]["goal"] == "Wk 8" and [o["add"] for o in by["next"]["options"]] == ["FA 1", "FA 2", "FA 3"]
    assert "extra" not in by["next"]["options"][0] and "dwp" not in by["next"]["options"][0]
    assert by["next"]["options"][0]["win_change"] == {"8": 0.02, "9": 0.01}           # the move's weeks
    assert by["week:9"]["options"][0]["win_change"] == {"9": 0.074, "10": -0.006}    # the claim's own weeks
    assert by["week:9"]["claim"] == {"how": "Claim in the chat during week 8 · joins Mon 12-21",
                                     "joins": "2026-12-21", "uses_adds_of_week": 8}
    assert by["ros"]["options"] == [{"rank": 1, "kind": "il_stash", "add": "Hurt Star", "title_odds": 0.026,
                                     "back_week": 13}]
    assert by["week:12"] == {"goal": "week:12", "key": "week:12", "options": [], "error": "not priced"}
    assert gs._options(None, "Marcus") == [] and gs._options(LATEST, "Tyler") == []


def test_stakes_from_this_week_on(tmp_path):
    (tmp_path / "output").mkdir()
    (tmp_path / "output" / "stakes.json").write_text(json.dumps({
        "run_id": "r1", "as_of": "x", "teams": {"Marcus": {"rs_title": 0.19276, "regular_season": {
            "6": {"n_win": 1, "n_loss": 1, "n_tie": 0},
            "7": {"n_win": 3, "n_loss": 1, "n_tie": 0, "p_if_win": 0.2265, "p_if_loss": 0.0986,
                  "rs_leverage_causal": 0.0792}}}}}), encoding="utf-8")
    s = gs._stakes(tmp_path, 7)
    assert s["teams"]["Marcus"] == {"title": 0.193, "weeks": {"7": {"win": 0.75, "title_if_win": 0.227,
                                                                   "title_if_loss": 0.099, "leverage": 0.079}}}
    seen = []

    def opponents(weeks):
        seen.append(weeks)
        return {"Marcus": {7: "Tyler"}}, {}
    s = gs._stakes(tmp_path, 7, opponents)
    assert seen == [[7]] and s["teams"]["Marcus"]["weeks"]["7"]["opponent"] == "Tyler"

    def broken(weeks):
        raise KeyError("SCHEDULE.json has no week 7")
    s = gs._stakes(tmp_path, 7, broken)                 # review 12-02: the stakes stay, without opponents
    assert s["teams"]["Marcus"]["weeks"]["7"] == {"win": 0.75, "title_if_win": 0.227, "title_if_loss": 0.099,
                                                  "leverage": 0.079}


def _ctx(tmp_path, scout_fails=False):
    (tmp_path / "docs" / "gm_agent").mkdir(parents=True)
    (tmp_path / "docs" / "gm_agent" / "RULES_DIGEST.md").write_text("# rules", encoding="utf-8")
    wk = {7: [date(2026, 11, 30), date(2026, 12, 13)], 8: [date(2026, 12, 14), date(2026, 12, 20)]}
    g = NS(week=7, today=date(2026, 12, 1), wk_dates=wk)
    hz = NS(label=lambda: "Chat move (effective Mon 12-14)", kind="chat", effective=date(2026, 12, 14),
            closes=datetime(2026, 11, 30, 18, 55, tzinfo=PT), budget_week=7, weeks=(8, 9))
    return NS(base=tmp_path, now=datetime(2026, 12, 1, 12, tzinfo=PT), meta={"tags_run": "t1"},
              managers=["Marcus", "Tyler"], hz=hz, grid=lambda: g, advice_latest=lambda: LATEST)


def test_a_failing_part_is_named_and_left_out(tmp_path, monkeypatch):
    monkeypatch.delenv("GITHUB_RUN_ID", raising=False)      # set in the public CI: the run is then "gh-..."
    from modules import gm_scout
    monkeypatch.setattr(gm_scout, "scout", lambda ctx, m: {"manager": m, "as_of": "x", "seconds": 1, "roster": {}})
    monkeypatch.setattr(gs, "_free_agents", lambda ctx, latest: (_ for _ in ()).throw(KeyError("pool")))
    snap = gs.build(_ctx(tmp_path))
    assert set(snap["teams"]) == {"Marcus", "Tyler"}
    assert "seconds" not in snap["teams"]["Marcus"] and snap["teams"]["Marcus"]["advice_options"]
    assert "free_agents" not in snap and snap["missing"]["free_agents"].startswith("KeyError")
    assert "stakes" in snap["missing"]                  # no output/stakes.json in this folder
    assert snap["rules"] == "# rules" and snap["league"]["move"]["weeks"] == [8, 9]
    assert snap["league"]["move"]["now"] == ("The Monday window is closed. A claim posted in the group chat now "
                                             "joins Mon 12-14 and uses a week-7 add.")
    assert snap["run"]["label"] == "the 12:00 PM Pacific run on Tue 12-01"
    assert snap["units"] and snap["chars"] == len(gs.dumps({k: v for k, v in snap.items() if k not in ("chars", "core_chars")}))
    assert snap["core_chars"] == snap["chars"] and snap["run"]["id"].startswith("local")
    for k in ("season_weeks", "ratings", "slots"):                   # GT1's parts: soft, named (no grid source,
        assert k in snap["missing"], k                                # no hub files, a made-up league here)
    assert snap["league"]["weeks"] == {"7": ["2026-11-30", "2026-12-13"], "8": ["2026-12-14", "2026-12-20"]}


def test_no_snapshot_without_every_team(tmp_path, monkeypatch):
    from modules import gm_scout

    def scout(ctx, m):
        if m == "Tyler":
            raise RuntimeError("no roster")
        return {}
    monkeypatch.setattr(gm_scout, "scout", scout)
    with pytest.raises(gs.SnapshotError, match="Tyler: the scout failed"):
        gs.build(_ctx(tmp_path))


def test_too_big_raises(tmp_path, monkeypatch):
    from modules import gm_scout
    monkeypatch.setattr(gm_scout, "scout", lambda ctx, m: {"roster": "x" * 120_000})
    with pytest.raises(gs.SnapshotError, match="over 200,000"):
        gs.build(_ctx(tmp_path))


def _push_plain(gs, snap, url, token):
    """push() over the test server's plain http: the https check is tested on its own."""
    real = url
    fake = "https://" + url[len("http://"):]
    import urllib.request as ur
    orig_open = ur.OpenerDirector.open

    def open_http(self, req, *a, **k):
        req.full_url = req.full_url.replace(fake.rstrip("/"), real.rstrip("/"))
        return orig_open(self, req, *a, **k)
    ur.OpenerDirector.open = open_http
    try:
        return gs.push(snap, fake, token)
    finally:
        ur.OpenerDirector.open = orig_open


class _Worker(BaseHTTPRequestHandler):
    seen = []
    agents = []

    def do_POST(self):                                   # noqa: N802
        n = int(self.headers.get("Content-Length") or 0)
        _Worker.seen.append((self.path, self.headers.get("Authorization"), self.rfile.read(n)))
        _Worker.agents.append(self.headers.get("User-Agent"))
        ok = self.headers.get("Authorization") == "Bearer good"
        self.send_response(200 if ok else 401)
        self.end_headers()
        self.wfile.write(json.dumps({"stored": "ok"} if ok else {"error": "bad token"}).encode())

    def log_message(self, *a):
        pass


def test_push_posts_with_the_bearer_token_and_names_a_refusal():
    srv = HTTPServer(("127.0.0.1", 0), _Worker)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    url = f"http://127.0.0.1:{srv.server_address[1]}/"
    try:
        with pytest.raises(gs.SnapshotError, match="https://"):
            gs.push({"schema": 1}, url, "good")         # never the token over plain http
        assert _push_plain(gs, {"schema": 1}, url, "good") == {"stored": "ok"}
        path, auth, body = _Worker.seen[-1]
        assert path == "/snapshot" and auth == "Bearer good" and json.loads(body) == {"schema": 1}
        assert _Worker.agents[-1] == gs.USER_AGENT            # never urllib's default: Cloudflare refuses it (1010)
        with pytest.raises(gs.SnapshotError, match="answered 401"):
            _push_plain(gs, {"schema": 1}, url, "bad")
        with pytest.raises(gs.SnapshotError, match="no Worker URL"):
            gs.push({}, "", "good")
    finally:
        srv.shutdown()


class _Redirect(BaseHTTPRequestHandler):
    hits = []

    def do_POST(self):                                   # noqa: N802
        _Redirect.hits.append((self.path, self.headers.get("Authorization")))
        self.send_response(307)
        self.send_header("Location", "/elsewhere")
        self.end_headers()

    def log_message(self, *a):
        pass


def test_push_never_follows_a_redirect_with_the_token():
    srv = HTTPServer(("127.0.0.1", 0), _Redirect)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    try:
        with pytest.raises(gs.SnapshotError, match="answered 307"):
            _push_plain(gs, {"schema": 1}, f"http://127.0.0.1:{srv.server_address[1]}/", "good")
        assert [p for p, _a in _Redirect.hits] == ["/snapshot"]
    finally:
        srv.shutdown()


def test_the_cli_skips_quietly_when_the_chat_is_not_set_up(monkeypatch, capsys):
    import importlib.util
    spec = importlib.util.spec_from_file_location("gmsnap_cli", ROOT / "scripts" / "gm_snapshot.py")
    cli = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(cli)
    monkeypatch.delenv("GM_WORKER_URL", raising=False)
    monkeypatch.delenv("GM_UPLOAD_TOKEN", raising=False)
    assert cli.main(["--push"]) == 0
    assert "not pushed" in capsys.readouterr().out


def test_the_rules_digest_names_the_champion_and_rule_16():
    t = (ROOT / gs.RULES_FILE).read_text(encoding="utf-8")
    assert "League Champion" in t and "carries to the next window" in t and "pick is traded only for a pick, in equal numbers each way" in t and "Two picks for one is not allowed" in t and "Players can ride along" in t


@pytest.mark.slow                                  # 12-03: ~8 s on Nick's laptop (the fast tier's 8 s limit)
@pytest.mark.real
def test_the_real_snapshot_has_every_team_and_fits():
    snap = gs.build_live(ROOT)
    from modules.data_loader import MANAGERS
    missing = dict(snap["missing"])
    if "built for" in missing.get("ratings", ""):     # a local folder's side file is from an older hub build
        missing.pop("ratings")
    assert set(snap["teams"]) == set(MANAGERS) and not missing, missing
    assert snap["chars"] < gs.MAX_CHARS and len(snap["free_agents"]) == gs.FA_N
    # GT1: the always-on core's budget (the handoff's 140,000 characters)
    assert snap["core_chars"] < gs.BUDGET_CHARS, snap["core_chars"]
    assert set(snap["season_weeks"]) == set(MANAGERS) and snap["league"]["slots"] and len(snap["league"]["weeks"]) >= 3
    assert snap["draft_picks"]["drafts"] and all(set(d["by_manager"]) == set(MANAGERS)
                                                 for d in snap["draft_picks"]["drafts"].values())
    print(f"the core: {snap['core_chars']:,} characters")


# =============================================================================
# 12-07: who owns which pick (the GM said it couldn't see it)
# =============================================================================

def _trades(tmp_path, own):
    (tmp_path / "config").mkdir(exist_ok=True)
    (tmp_path / "config" / "TRADES.json").write_text(json.dumps({"trades": [], "draft_pick_ownership": own}),
                                                     encoding="utf-8")


def test_draft_picks_lists_every_draft_after_this_seasons_with_both_sides(tmp_path):
    _trades(tmp_path, {"_note": "x", "2026": {"1_Marcus": "Tyler"},
                       "2027": {"2_Dana": "Tyler", "1_Marcus": "Dana"}, "2028": {}})
    d = gs.draft_picks(tmp_path, ["Marcus", "Tyler", "Dana"], "2026-27")
    assert list(d["drafts"]) == ["2027", "2028"]                      # this season's 2026 draft is history
    x = d["drafts"]["2027"]
    assert x["draft"] == "the 2027 draft (2027-28 season)"
    assert [(p["round"], p["from"], p["owner"]) for p in x["changed_hands"]] == [(1, "Marcus", "Dana"), (2, "Dana", "Tyler")]
    assert x["by_manager"]["Dana"] == {"holds_others": ["Marcus's 2027 1st"],
                                       "own_held_by_others": ["Dana's 2027 2nd (held by Tyler)"]}
    assert x["by_manager"]["Marcus"]["own_held_by_others"] == ["Marcus's 2027 1st (held by Dana)"]
    assert d["drafts"]["2028"]["changed_hands"] == [] and "original team" in d["note"]


@pytest.mark.parametrize("own, msg", [
    ({"2027": {"first_Marcus": "Tyler"}}, "not round_manager"),
    ({"2027": {"1_Zed": "Tyler"}}, "not round_manager"),
    ({"2027": {"1_Marcus": "Marcus"}}, "its own team"),
    ({"next": {}}, "not a year"),
])
def test_draft_picks_refuses_a_malformed_tracker(tmp_path, own, msg):
    _trades(tmp_path, own)
    with pytest.raises(gs.SnapshotError, match=msg):
        gs.draft_picks(tmp_path, ["Marcus", "Tyler"], "2026-27")


def test_draft_picks_is_a_snapshot_part_named_when_it_fails(tmp_path, monkeypatch):
    from modules import gm_scout
    monkeypatch.setattr(gm_scout, "scout", lambda ctx, m: {"manager": m, "as_of": "x", "roster": {}})
    ctx = _ctx(tmp_path)
    snap = gs.build(ctx)                                              # no config/TRADES.json here
    assert "draft_picks" not in snap and "draft_picks" in snap["missing"]
    _trades(tmp_path, {"2027": {"3_Tyler": "Marcus"}})
    monkeypatch.setattr(gs, "_season", lambda: "2026-27")
    snap = gs.build(ctx)
    assert snap["draft_picks"]["drafts"]["2027"]["by_manager"]["Marcus"]["holds_others"] == ["Tyler's 2027 3rd"]


# =============================================================================
# GT1: the always-on core's additions
# =============================================================================

class _Src:
    def __init__(self):
        self.calls = []

    def team(self, m, days):
        self.calls.append((m, list(days)))
        n = len(days)
        return NS(days=n, games=(4 * n, 4 * n + 1), starts=(3 * n, 3 * n), light_days=1, over_days=0)


def test_season_weeks_are_team_schedules_numbers_for_every_remaining_regular_season_week(monkeypatch):
    from modules.hub_v2 import ranges
    monkeypatch.setattr(ranges, "stage_weeks_cfg", lambda *a: {"ros": (1, 9), "semis": (10, 11), "finals": (12, 12), "cup": (13, 13)})
    days = lambda a, n: [date(2026, 11, 30 + i) if 30 + i <= 30 else date(2026, 12, 30 + i - 30) for i in range(a, a + n)]   # noqa: E731
    wk = {7: [date(2026, 11, 30)] + [date(2026, 12, d) for d in range(1, 14)],
          8: [date(2026, 12, d) for d in range(14, 21)], 9: [date(2026, 12, d) for d in range(21, 28)],
          10: [date(2026, 12, 28)]}
    src = _Src()
    g = NS(week=7, today=date(2026, 12, 2), wk_dates=wk, src=src)
    out = gs.season_weeks(NS(grid=lambda: g), ["Marcus", "Tyler"])
    assert [r["week"] for r in out["Marcus"]] == [7, 8, 9]                    # through the regular season's last week
    assert out["Marcus"][0] == {"week": 7, "days": 12, "games": [48, 49], "starts": [36, 36], "light_days": 1, "over_days": 0}
    assert src.calls[0] == ("Marcus", [d for d in wk[7] if d >= date(2026, 12, 2)])   # this week from today
    assert set(out) == {"Marcus", "Tyler"}
    cal = gs.all_weeks(NS(grid=lambda: g))
    assert list(cal["weeks"]) == ["7", "8", "9", "10"] and cal["weeks"]["8"] == ["2026-12-14", "2026-12-20"]
    assert cal["stages"]["regular season"] == [1, 9] and cal["stages"]["Cup"] == [13, 13]


def _hub_pair(base, rows, gen="2026-12-01T00:20:00-08:00", side_gen=None):
    (base / "output").mkdir(parents=True, exist_ok=True)
    (base / "output" / "hub_state.json").write_text(json.dumps({"generated_at": gen, "engine": {"key": "k"},
        "v2": {"players_file": {"rows": len(rows), "generated_at": gen}}}), encoding="utf-8")
    (base / "output" / "hub_players.json").write_text(json.dumps({"schema": 1, "generated_at": side_gen or gen,
        "engine": "k", "players": {"rows": rows}}), encoding="utf-8")


def test_roster_rows_get_the_players_tabs_ratings_and_age(tmp_path):
    _hub_pair(tmp_path, [{"name": "Nikola Jokić", "ovr_k": 98, "pot_k": 99, "dur_k": 79, "age": "31"},
                         {"name": "Al Rookie", "ovr_k": 74, "pot_k": 79, "dur_k": 77, "age": "20", "prov": True},
                         {"name": "Bo Nofield", "ovr_k": None, "pot_k": None, "dur_k": None, "age": "—"}])
    teams = {"Marcus": {"roster": {"players": [{"player": "Nikola Jokic"}, {"player": "Al Rookie"}]}},
             "Tyler": {"roster": {"players": [{"player": "Bo Nofield"}, {"player": "Not Listed"}]}}}
    note = gs.roster_ratings(tmp_path, teams)
    assert teams["Marcus"]["roster"]["players"][0] == {"player": "Nikola Jokic", "ovr": 98, "pot": 99, "dur": 79, "age": 31}
    assert teams["Marcus"]["roster"]["players"][1]["prov"] is True
    assert teams["Tyler"]["roster"]["players"][0] == {"player": "Bo Nofield"}          # no rating: nothing made up
    assert note["not_on_the_players_tab"] == ["Not Listed"]
    _hub_pair(tmp_path, [], side_gen="2026-11-28T00:00:00-08:00")
    from modules import gm_pack
    with pytest.raises(gm_pack.PackError, match="built for 2026-11-28"):              # a stale side file: the part is named
        gs.roster_ratings(tmp_path, teams)


def test_over_the_budget_the_free_agents_past_20_move_to_the_lookup():
    snap = {"teams": {}, "free_agents": [{"player": f"FA {i}", "pad": "x" * 200} for i in range(40)]}
    assert gs.budget(dict(snap), limit=10_000_000) is None
    s2 = dict(snap)
    assert gs.budget(s2, limit=1000) == 20
    assert [f["player"] for f in s2["free_agents"]] == [f"FA {i}" for i in range(20)]
    assert [f["player"] for f in s2["free_agents_more"]] == [f"FA {i}" for i in range(20, 40)]
    assert "lookup" in s2["free_agents_note"] and gs.core_chars(s2) < len(gs.dumps(s2))
    assert gs.FA_CORE_N == 20 and gs.BUDGET_CHARS == 140_000 and gs.MAX_CHARS == 200_000


# =============================================================================
# the invite script, the command-line try, the workflow step
# =============================================================================

def _script(name):
    import importlib.util
    spec = importlib.util.spec_from_file_location(name.replace(".", "_"), ROOT / "scripts" / name)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_invite_codes_are_readable_and_hashed_as_the_worker_does():
    inv = _script("gm_invite.py")
    import hashlib
    import re
    codes = {inv.new_code() for _ in range(200)}
    assert len(codes) == 200 and all(re.fullmatch(r"[A-HJKMNP-Z2-9]{4}(-[A-HJKMNP-Z2-9]{4}){2}", c) for c in codes)
    assert inv.code_hash("k7q2-m9xa 3pd8") == hashlib.sha256(b"K7Q2M9XA3PD8").hexdigest()
    sql = inv.sql_for("Hayden", "ab" * 32, 1_800_000_000)
    assert "DELETE FROM invites WHERE manager = 'Hayden' AND used_at IS NULL" in sql
    assert f"{1_800_000_000 + 7 * 86400})" in sql


def test_invite_refuses_a_stranger_and_dry_runs(capsys):
    inv = _script("gm_invite.py")
    assert inv.main(["Somebody"]) == 1 and "not a manager" in capsys.readouterr().out
    from modules.data_loader import MANAGERS
    assert inv.main([MANAGERS[0], "--dry-run"]) == 0 and "Would run" in capsys.readouterr().out


def test_the_try_script_derives_the_panels_token():
    t = _script("gm_chat_try.py")
    # the same vector as deploy/gm-worker/test/worker.test.js (client_crypto.js)
    assert t.token_for("correct horse battery", "AAAAAAAAAAAAAAAAAAAAAA", 1000) == \
        "etnQ0OT2OIRr4mwXg16Kq_ooC-jQ-Pvr2xqzgyUPoJs"


def test_the_workflow_pushes_softly_after_a_run():
    import yaml
    wf = yaml.safe_load((ROOT / "deploy" / "state-repo" / ".github" / "workflows" / "run.yml").read_text(encoding="utf-8"))
    steps = [s for job in wf["jobs"].values() for s in job.get("steps") or []]
    st = next(s for s in steps if s.get("id") == "gm-snapshot")
    assert st["continue-on-error"] is True and st["if"] == "steps.run.outputs.ran == 'true'"
    assert st["run"].strip() == "python scripts/gm_snapshot.py --push"
    assert st["env"] == {"GM_WORKER_URL": "${{ secrets.GM_WORKER_URL }}",
                         "GM_UPLOAD_TOKEN": "${{ secrets.GM_UPLOAD_TOKEN }}"}
    names = [s.get("name") for s in steps]
    assert names.index("Push the GM chat's snapshot") > names.index("Publish the hub (only if it changed)")


def test_the_try_script_sends_its_own_user_agent():
    t = _script("gm_chat_try.py")              # Cloudflare refuses Python-urllib's (1010): pinned after a regression
    assert t.USER_AGENT and "urllib" not in t.USER_AGENT.lower()
    assert "\"User-Agent\": USER_AGENT" in (ROOT / "scripts" / "gm_chat_try.py").read_text(encoding="utf-8")
