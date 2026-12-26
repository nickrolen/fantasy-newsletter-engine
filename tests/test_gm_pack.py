"""The GM's data pack (modules/gm_pack.py; claude/HANDOFF_GT1_GM_TOOLS_2026-12-02.md s.2). A made-up
league (Marcus, Tyler, Dana, Jordan) in tmp_path, except the real-state test (-m real, slow)."""

from __future__ import annotations

import builtins
import hashlib
import json
import sys
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from modules import gm_pack as gp                         # noqa: E402

G = "2026-12-01T00:20:00-08:00"
CANARY = "LORE-CANARY-7731"
MGRS = ["Marcus", "Tyler", "Dana", "Jordan"]


def _row(name, key, m, kind):
    return {"key": key, "name": name, "kind": kind, "m": m, "chip": {"text": "PG", "team": f"{m}'s team" if m else "Free agent"},
            "pos": "PG,SG", "nba": "BOS", "age": "27", "fppg": "40.1", "l14": "38.0", "l14_ctx": "▼ 2.1 vs season",
            "gp": "19", "team_gp": "21", "total": "760", "total_rank": "#5 of 68 rostered", "avail": "90%",
            "ovr": "88", "ovr_k": 88, "ovr_d": {"long": "▲ 1 this week"}, "pot": "85", "pot_k": 85,
            "pot_d": {"long": "No change"}, "dur": "70", "dur_k": 70, "dur_d": {"long": "No change"}, "prov": False,
            "keep": "56%" if m else "—", "keep_rank": "#3" if m else "", "chips": [{"text": "Q", "kind": "q"}],
            "grades": [{"key": "scoring", "letter": "A", "pct": "90th pct", "w": "90%", "p": 90.1, "cls": "lh-g-a"}],
            "q": f"{name.lower()} bos {m.lower() if m else 'free agent'}", "ring": {"hero": "1 2"}, "f": {"pos": ["PG"]},
            "cmp": [{"t": "88", "k": 88}], "min_g": {}, "opp_g": {}}


def _issue_html(week, visible):
    return (f"<html><head><title>Week {week}</title><style>.x{{color:red}}</style></head><body>"
            f"<h1>The Week {week} Newsletter</h1><p>{visible}</p>"
            f"<script>var lore = '{CANARY}';</script><!-- lore:{CANARY} -->"
            "<table><tr><td>Marcus</td><td>1,609.0</td></tr></table>"
            "<svg><text>chart words</text></svg></body></html>")


def _worth(v, k, t, vs, kind):
    return {"v": v, "k": k, "t": t, "tk": None if t == "\u2014" else 1.0, "a": "1", "b": "1", "vs": vs, "kind": kind,
            "from": None}


def make_hub(base: Path, big_draft=False, long_issue=False):
    out = base / "output"
    (out / "hub_archive").mkdir(parents=True)
    issues = []
    for w, text in ((2, "Marcus beat Tyler by 65.6 and Theo Banks scored 62.9."), (1, "Week one began.")):
        if long_issue and w == 2:
            text = " ".join(f"Line {i}: Theo Banks had a big night, and the \"quotes\" and \\ slashes count." for i in range(900))
        raw = _issue_html(w, text).encode("utf-8")
        name = f"week{w:02d}-{hashlib.sha256(raw).hexdigest()[:12]}"
        (out / "hub_archive" / f"{name}.html").write_bytes(raw)
        issues.append({"week": str(w), "label": f"Week {w}", "file": f"{name}.enc"})
    # files NOT on the input list, each carrying the canary: none may reach the pack
    (base / "config").mkdir()
    (base / "config" / "LEAGUE_LORE.json").write_text(json.dumps({"lore": CANARY}), encoding="utf-8")
    (base / "config" / "GM_JOURNAL.md").write_text(f"# journal {CANARY}", encoding="utf-8")
    (out / "lore_for_drafting.json").write_text(json.dumps({"x": CANARY}), encoding="utf-8")
    (out / "hub_archive" / "index.json").write_text(json.dumps({"keys": CANARY}), encoding="utf-8")
    (out / "hub_salt.json").write_text(json.dumps({"salt": CANARY}), encoding="utf-8")
    payload = {"generated_at": G, "engine": {"key": "abc"},
               "newsletter": {"current": issues[0], "archive": issues[1:]},
               "v2": {"players_file": {"rows": 3, "generated_at": G, "league_history": True},
                      "worth": {"error": None, "ranges": [{"key": "next", "label": "Next week", "sub": "Week 8"},
                                                          {"key": "ros", "label": "Rest of season", "sub": "Weeks 8-15"}],
                                "default": "ros", "noise": {"ros": {"value": 20.0, "edge": 5.0}},
                                "owner": {"Theo Banks": "Marcus"},
                                "values": {"Sam Free": {"ros": {"Marcus": _worth("+12", 12.0, "+0.3", "Al Big", "fa")}},
                                           "Theo Banks": {"ros": {"Marcus": _worth("+80", 80.0, "+1.6", "Sam Free", "own"),
                                                                  "Tyler": _worth("+95", 95.0, "\u2014", "Sam Free", "roster")}}}}}}
    rows = [_row("Theo Banks", "theo-banks", "Marcus", "rostered"), _row("Sam Free", "sam-free", "", "fa"),
            _row("Nikola Jokić", "nikola-jokic", "Tyler", "rostered")]
    draft_rows = [{"pick": f"{r}.0{i}", "m": MGRS[i % 4], "player": f"Player {r}-{i}", "card": "x", "keeper": r > 12,
                   "then": "80", "later": "77", "chg": "▼3"} for r in range(1, 16) for i in range(1, 5)]
    if big_draft:
        draft_rows = draft_rows * 20
    side = {"schema": 1, "generated_at": G, "engine": "abc",
            "players": {"rows": rows, "groups": {"cells": {"proj": ["40.0", "30.5", "50.0"], "nx3": ["12", "11", "—"]},
                                                 "cols": {"proj": {"label": "Proj"}, "nx3": {"label": "Next 3 wks"}}}},
            "league_history": {
                "champions": {"rows": [{"season": "2025-26", "m": "Marcus", "lines": [{"k": "Runner-up", "t": "Tyler"}]}]},
                "alltime": {"rows": [{"m": "Marcus", "record": "143-86"}]},
                "h2h": {"order": MGRS, "grid": {"reg": [{"m": "Marcus", "cells": [None, {"t": "43-19", "key": "Marcus|Tyler"}]}]}},
                "records": {"tiles": [{"label": "Highest week", "value": "2,773", "tip": {"h": "x"}}],
                            "groups": [{"label": "Team weeks", "lists": [{"label": "Highest week", "rows": [{"rank": "1", "value": "2,773"}]}]}]},
                "trades": {"items": [{"date": "Feb 2–8, 2026", "season": "2025-26", "sides": [
                    {"m": "Marcus", "gets": [{"t": "Theo Banks", "card": "theo-banks"}]}, {"m": "Tyler", "gets": [{"t": "a 2027 8th"}]}]}]},
                "awards_past": {"by_award": {"mvp": {"name": "MVP", "rows": [{"season": "2025-26", "player": "Theo Banks"}]}}},
                "draft": {"seasons": [{"season": "2025-26", "rows": draft_rows}]}},
            "moved": {
                "tstats.parts": {"teams": {f"2026-27|{m}": {"status": "Through week 6", "chips": {"summary": [
                    {"key": "points_for", "label": "Points for", "value": "9,797.8", "rank": "2nd", "tip": "ts_pf", "tone": ""}]},
                    "bars": {"bars": [{"label": "Week 1: 1,561.8 points", "h": "82%"}]}} for m in MGRS} | {
                    "2025-26|Marcus": {"status": "Final", "chips": {"summary": [{"label": "Points for", "value": "30,001"}]}}},
                    "all": {"2026-27|summary": {"status": "Through week 6", "teams": MGRS,
                                                "rows": [{"label": "Points for", "values": ["1", "2", "3", "4"], "lead": [3]}]}}},
                "sched.teams": {"Marcus": {"ov": [{"label": "Week 8", "starts": "53"}], "panes": [
                    {"label": "Week 8", "sub": "Mon 12-14 to Sun 12-20", "opp": {"m": "Tyler", "text": "T"},
                     "heads": [{"dow": "M", "d": "14"}, {"dow": "T", "d": "15"}],
                     "tiles": [{"label": "Startable", "v": "53", "ctx": "#1 of 4"}],
                     "strip": [{"dd": {"head": "Mon 12-14", "lines": [["Start", "10", "Theo Banks"]]}}],
                     "rows": [{"name": "Theo Banks", "cells": [{"c": "s"}, {"c": ""}], "g": "1", "s": "1"}]}]}},
                "league.managers": {"cards": {"Marcus": {"career": {"rows": [{"s": "2025-26", "team": "M", "fin": "1st ★",
                                                                              "wl": "17-4", "ppw": "1,645", "po": "Semi"}]},
                                                         "overview": {"chart": {"vb": "0 0 356 170", "aria": "Title odds, by week",
                                                                                "grid": [{"x1": "1"}]}}},
                                              "Tyler": {"career": {"rows": [{"s": "2025-26", "team": "T", "fin": "2nd",
                                                                             "wl": "10-11"}]}}}},
                "market.moves": {"items": [{"ms": ["Marcus"], "when": "Mon 11-30", "time": "3:58 PM", "wk": "7",
                                            "head": "Marcus", "parts": [{"segs": [{"t": "added "}, {"t": "Sam Free", "card": "sam-free"}]}],
                                            "state": "Applied"}]},
                "box.views": {"w6-0": {"views": {"week": {"head": "Final", "a": "Marcus", "b": "Tyler",
                                                           "cmp": [{"label": "Fantasy points", "a": "1,609", "b": "1,674", "wa": "49%"}],
                                                           "boxes": {"Marcus": {"team": "M", "rows": [{"sec": "Starters"},
                                                                     {"name": "Theo Banks", "card": "theo-banks",
                                                                      "cells": [{"t": "155.8", "cls": "b"}, {"t": "B"}]}]}}}}}},
                "box.past": {"6": {"title": "Week 6", "cards": [{"id": "w6-0", "a": "Marcus", "score_a": "1,609",
                                                                 "win": {"points": [{"x": 0.1}]}}]}},
                "market.ranges": {"list": [{"key": "next", "label": "Next week", "sub": "Week 8"}],
                                  "avail": {"next": {"weeks": [{"label": "Wk 8"}], "rows": [{"name": "Sam Free", "cells": {"fppg": "31"}}]}},
                                  "stash": {"next": [{"name": "Hurt Guy", "games": "0"}]}},
                "league.awards": {"races": [{"award": "MVP", "leader": "Theo Banks"}]}}}
    (out / "hub_state.json").write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
    (out / "hub_players.json").write_text(json.dumps(side, ensure_ascii=False), encoding="utf-8")
    (out / "hub_cards.json").write_text(json.dumps({"generated_at": G, "cards": {}}), encoding="utf-8")
    return payload, side


@pytest.fixture
def league(tmp_path, monkeypatch):
    from modules import data_loader
    monkeypatch.setattr(data_loader, "MANAGERS", list(MGRS))
    monkeypatch.setattr(data_loader, "CURRENT_SEASON", "2026-27")
    make_hub(tmp_path)
    return tmp_path


def _recs(pack):
    return {r["key"]: r for r in pack["records"]}


def test_every_section_from_the_hubs_own_models(league):
    pack = gp.build(league, run="gh-9-1")
    r = _recs(pack)
    assert set(gp.summary(pack)) == {"players", "index", "teams", "box", "history", "newsletters", "market"}
    assert pack["missing"].keys() == {"cards"}                       # no card views in this fixture: named
    p = json.loads(r["player:theo-banks"]["json"])
    assert p["name"] == "Theo Banks" and p["manager"] == "Marcus" and p["ovr"] == "88" and p["keep"] == "56%"
    assert p["columns"] == {"Proj": "40.0", "Next 3 wks": "12"} and p["grades"] == ["scoring A (90th pct)"]
    assert p["weeks_ahead"] == {"Week 8": {"games": "1", "starts": "1"}}
    assert "ring" not in p and "q" not in p and "cmp" not in p          # drawing-only fields dropped
    assert json.loads(r["player:sam-free"]["json"])["moves_this_season"] == ["Mon 11-30 3:58 PM · Marcus: added Sam Free (Applied)"]
    assert json.loads(r["player:nikola-jokic"]["json"])["columns"] == {"Proj": "50.0"}     # the dash is no value
    idx = json.loads(r["index:players"]["json"])
    assert [x["n"] for x in idx] == ["Theo Banks", "Sam Free", "Nikola Jokić"] and idx[0]["q"].startswith("theo banks")
    st = json.loads(r["team:Marcus:stats"]["json"])
    assert st["rows"]["summary"] == [{"key": "points_for", "label": "Points for", "value": "9,797.8", "rank": "2nd"}]
    assert json.loads(r["team:Marcus:stats:2025-26"]["json"])["rows"]["summary"][0]["value"] == "30,001"
    assert json.loads(r["team:league:stats:2026-27"]["json"])["groups"]["summary"] == [
        {"stat": "Points for", "Marcus": "1", "Tyler": "2", "Dana": "3", "Jordan": "4", "leader": ["Jordan"]}]
    sc = json.loads(r["team:Marcus:schedule"]["json"])
    assert sc["panes"][0]["players"] == [{"player": "Theo Banks", "games": "1", "starts": "1", "days": ["M 14 start"]}]
    assert json.loads(r["team:Marcus:history"]["json"])["overview"]["chart"] == "Title odds, by week"   # a chart: its words
    assert json.loads(r["team:Marcus:moves"]["json"])["moves_this_season"][0].endswith("added Sam Free (Applied)")
    bx = json.loads(r["box:6:Marcus-Tyler"]["json"])
    assert bx["boxes"]["Marcus"]["rows"] == [{"section": "Starters", "player": "Theo Banks", "FPTS": "155.8", "GR": "B"}]
    assert bx["compare"] == [{"label": "Fantasy points", "a": "1,609", "b": "1,674"}]
    assert "win" not in json.loads(r["box:6:summary"]["json"])["matchups"][0]
    assert json.loads(r["history:standings:2025-26"]["json"])["standings"][0]["manager"] == "Marcus"
    assert json.loads(r["history:trades"]["json"])["trades"] == ["2025-26 Feb 2–8, 2026: Marcus gets Theo Banks; Tyler gets a 2027 8th"]
    assert "history:records:team-weeks" in r and "history:awards:current" in r and "history:draft:2025-26" in r
    mk = json.loads(r["market:pool"]["json"])["free_agents"]
    assert [f["player"] for f in mk] == ["Sam Free"] and mk[0]["value_to_you"] == {"Marcus": "+12"}
    # VTY2: the pages' number on the range they open on, the drop it pairs with, and every rostered player's too
    assert mk[0]["value_to_you_drop"] == {"Marcus": "Al Big"} and mk[0]["value_to_you_title_odds"] == {"Marcus": "+0.3"}
    assert "Rest of season (Weeks 8-15)" in json.loads(r["market:pool"]["json"])["value_to_you"]
    assert json.loads(r["player:theo-banks"]["json"])["value_to_you"] == {"Rest of season": {
        "to": {"Marcus": "+80", "Tyler": "+95"}, "title_odds": {"Marcus": "+1.6"}, "worth_more_to": "Tyler +15"}}
    assert json.loads(r["market:value"]["json"])["ranges"][1]["too_close_to_call_under"] == {"value": 20.0, "edge": 5.0}
    assert "market:range:next" in r and "market:stash" in r and "market:moves:7" in r
    n2 = json.loads(r["newsletter:2"]["json"])
    assert "Marcus beat Tyler by 65.6" in n2["text"] and "Marcus | 1,609.0" in n2["text"]
    assert pack["issues"] == [("2", next(i for i in pack["inputs"] if "week02" in i).rsplit("/", 1)[1]), ("1", pack["issues"][1][1])]


def test_a_lore_like_string_outside_the_input_list_never_reaches_the_pack(league, monkeypatch):
    opened = []
    real_open, real_text, real_bytes = builtins.open, Path.read_text, Path.read_bytes

    def spy(file, *a, **k):
        opened.append(str(file))
        return real_open(file, *a, **k)

    def spy_text(self, *a, **k):
        opened.append(str(self))
        return real_text(self, *a, **k)

    def spy_bytes(self):
        opened.append(str(self))
        return real_bytes(self)
    monkeypatch.setattr(builtins, "open", spy)
    monkeypatch.setattr(Path, "read_text", spy_text)            # pathlib's reads
    monkeypatch.setattr(Path, "read_bytes", spy_bytes)
    pack = gp.build(league, run="r")
    blob = json.dumps(pack, ensure_ascii=False)
    assert CANARY not in blob                                          # nor the issue's <script> or comment
    assert "chart words" not in blob and ".x{color" not in blob        # SVG and style text stay out too
    mine = [p for p in opened if str(league) in p]
    allowed = {str(league / "output" / "hub_state.json"), str(league / "output" / "hub_players.json"),
               str(league / "output" / "hub_cards.json")}
    for p in mine:
        assert p in allowed or (Path(p).parent == league / "output" / "hub_archive" and gp.ISSUE_FILE.match(Path(p).name)), p
    assert sorted(set(pack["inputs"])) == sorted(set(Path(p).as_posix() for p in mine)), (pack["inputs"], mine)
    ins = gp.Inputs(league)
    for bad in (lambda: ins.path("lore"), lambda: ins.text("issue", "index.json"),
                lambda: ins.text("issue", "../../config/LEAGUE_LORE.json"), lambda: gp.Inputs(league, state=league / "lore_state.json").path("payload")):
        with pytest.raises(gp.PackError):
            bad()


def test_records_stay_under_the_cap_split_into_named_parts(tmp_path, monkeypatch):
    from modules import data_loader
    monkeypatch.setattr(data_loader, "MANAGERS", list(MGRS))
    monkeypatch.setattr(data_loader, "CURRENT_SEASON", "2026-27")
    make_hub(tmp_path, big_draft=True, long_issue=True)
    pack = gp.build(tmp_path, run="r")
    r = _recs(pack)
    assert all(len(x["json"]) <= gp.CAP for x in pack["records"]), max(len(x["json"]) for x in pack["records"])
    parts = sorted(k for k in r if k.startswith("history:draft:2025-26"))
    assert len(parts) > 1 and parts[0] == "history:draft:2025-26"
    first = json.loads(r["history:draft:2025-26"]["json"])
    assert first["part"] == f"1 of {len(parts)}" and first["next"] == "history:draft:2025-26~2"
    nl = sorted(k for k in r if k.startswith("newsletter:2"))
    assert len(nl) > 1 and json.loads(r["newsletter:2~2"]["json"])["part"] == f"2 of {len(nl)}"
    assert not any("~2~" in k for k in r)                                # a part is never split again
    text = "".join(json.loads(r[k]["json"])["text"] for k in nl).replace("\n", "")   # the one long line, in pieces
    assert text.count("Theo Banks had a big night") == 900               # nothing lost between parts
    assert gp.split("k", {"a": "x" * 100}) == [("k", {"a": "x" * 100})]
    for _k, o in gp.split("k", {"s": "é\"\\" * 20000}):
        assert len(gp.dumps(o)) <= gp.CAP                                # escapes counted
    for _k, o in gp.split("k", [{"x": "y" * 30000}, 1, 2]):
        assert len(gp.dumps(o)) <= gp.CAP


def test_the_run_id_is_the_snapshots_and_on_every_upload(league, monkeypatch):
    from modules import gm_snapshot as gs
    monkeypatch.setenv("GITHUB_RUN_ID", "12345")
    monkeypatch.setenv("GITHUB_RUN_ATTEMPT", "2")
    assert gs.run_id(league) == "gh-12345-2"
    assert gp.build(league)["run"] == "gh-12345-2"
    monkeypatch.delenv("GITHUB_RUN_ID")
    assert gs.run_id(league) == f"local-{G}" == gp.build(league)["run"]   # a local build: the hub's time
    assert gs.run_id(league / "nowhere", env={}) == "local"


def test_a_stale_side_file_is_never_used(league):
    side = json.loads((league / "output" / "hub_players.json").read_text(encoding="utf-8"))
    side["generated_at"] = "2026-11-28T00:00:00-08:00"
    (league / "output" / "hub_players.json").write_text(json.dumps(side), encoding="utf-8")
    with pytest.raises(gp.PackError, match="the Players file was built for 2026-11-28"):
        gp.build(league)


def test_an_issue_whose_bytes_dont_match_its_name_is_refused(league):
    f = next((league / "output" / "hub_archive").glob("week02-*.html"))
    f.write_bytes(f.read_bytes() + b" ")
    pack = gp.build(league, run="r")
    assert "its bytes don't match its name" in pack["missing"]["newsletters"]


def test_card_views_become_the_players_card(league, monkeypatch):
    from modules.hub_v2 import card
    view = {"hero": {"notes": ["since 11-23"]}, "season": {"kpis": [{"label": "FPPG", "value": "40.1", "ctx": "▲ 1.0"}],
                                                          "bars": {"bars": [{"label": f"Game {i}: {i}.0", "h": "1%"} for i in range(20)]},
                                                          "last": [{"day": "Mon 11-30", "opp": "@HOU", "fp": "30.3", "min": "37"}],
                                                          "keep": {"text": "56% to be kept"}},
            "career": {"rows": [{"season": "2025-26", "gp": "60"}], "chart": {"vb": "x"}},
            "keeper": {"keep": "56%", "curve": {"vb": "x", "aria": "curve"}}, "history": {"own": [{"season": "2025-26", "text": "Marcus (draft)"}]}}
    monkeypatch.setattr(card, "views", lambda payload, obj: {k: view for k in ("theo-banks", "sam-free", "nikola-jokic")})
    pack = gp.build(league, run="r")
    assert "cards" not in pack["missing"]
    p = json.loads(_recs(pack)["player:theo-banks"]["json"])["player_card"]
    assert p["last_games"] == [f"Game {i}: {i}.0" for i in range(5, 20)]        # the last 15, as the card shows them
    assert p["season"] == ["FPPG: 40.1 (▲ 1.0)"] and p["notes"] == ["since 11-23"]
    assert p["career"] == {"rows": [{"season": "2025-26", "gp": "60"}]} and p["keeper"] == {"keep": "56%"}


def test_chunks_keep_to_the_workers_limits():
    recs = [{"key": f"newsletter:{i}", "json": "x" * 1000, "search": [["line", "n"]] * 300} for i in range(40)]
    ch = gp.chunks(recs)
    assert sum(len(c) for c in ch) == 40 and all(sum(len(r["search"]) for r in c) <= gp.CHUNK_LINES for c in ch)
    many = [{"key": f"player:p{i}", "json": "x", "search": []} for i in range(1000)]
    assert [len(c) for c in gp.chunks(many)] == [gp.CHUNK_RECORDS, gp.CHUNK_RECORDS, 200]
    big = [{"key": f"k{i}", "json": "x" * 200_000, "search": []} for i in range(5)]
    assert all(len(gp.dumps(c).encode()) <= gp.CHUNK_BYTES or len(c) == 1 for c in gp.chunks(big))
    assert gp.CHUNK_RECORDS < 500 and gp.CHUNK_LINES < 4000          # the Worker's LIMITS (src/index.js)


class _Worker(BaseHTTPRequestHandler):
    store, posts = {}, []

    def do_POST(self):                                       # noqa: N802
        n = int(self.headers.get("Content-Length") or 0)
        body = json.loads(self.rfile.read(n))
        _Worker.posts.append((self.headers.get("Authorization"), self.headers.get("User-Agent"), body))
        if self.headers.get("Authorization") != "Bearer good":
            self.send_response(401); self.end_headers(); self.wfile.write(b'{"error":"bad upload token"}')
            return
        if body["op"] == "hashes":
            out = {"hashes": {k: v["hash"] for k, v in _Worker.store.items()}}
        elif body["op"] == "put":
            for r in body["records"]:
                _Worker.store[r["key"]] = {**r, "run": body["run"]}
            out = {"stored": len(body["records"])}
        else:
            gone = [k for k in _Worker.store if k not in set(body["keys"])]
            for k in gone:
                del _Worker.store[k]
            out = {"deleted": len(gone)}
        self.send_response(200); self.end_headers(); self.wfile.write(json.dumps(out).encode())

    def log_message(self, *a):
        pass


def _plain(monkeypatch, url):
    import urllib.request as ur
    fake = "https://" + url[len("http://"):]
    real_open = ur.OpenerDirector.open

    def open_http(self, req, *a, **k):
        req.full_url = req.full_url.replace(fake.rstrip("/"), url.rstrip("/"))
        return real_open(self, req, *a, **k)
    monkeypatch.setattr(ur.OpenerDirector, "open", open_http)
    return fake


def test_push_sends_only_changed_records_in_chunks_and_drops_the_gone(league, monkeypatch):
    from modules import gm_snapshot as gs
    srv = HTTPServer(("127.0.0.1", 0), _Worker)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    try:
        url = _plain(monkeypatch, f"http://127.0.0.1:{srv.server_address[1]}/")
        _Worker.store.clear(); _Worker.posts.clear()
        pack = gp.build(league, run="r1")
        monkeypatch.setattr(gp, "CHUNK_BYTES", 2_000)
        res = gp.push(pack, url, "good")
        assert res["sent"] == len(pack["records"]) and res["unchanged"] == 0
        puts = [b for _a, _u, b in _Worker.posts if b["op"] == "put"]
        assert len(puts) > 1 and all(len(b["records"]) == 1 or len(gp.dumps(b["records"]).encode()) <= 2_000 + 100 for b in puts)
        assert all(a == "Bearer good" and u == gs.USER_AGENT for a, u, _b in _Worker.posts)
        assert {r["run"] for r in _Worker.store.values()} == {"r1"}
        _Worker.posts.clear()
        res = gp.push(gp.build(league, run="r2"), url, "good")        # nothing changed: nothing sent
        assert res["sent"] == 0 and res["unchanged"] == len(pack["records"])
        assert [b["op"] for _a, _u, b in _Worker.posts] == ["hashes", "done"]
        assert _Worker.posts[-1][2]["run"] == "r2"
        p2 = gp.build(league, run="r3")                               # one record changes, one goes
        p2["records"] = [dict(r, json=r["json"].replace("Theo Banks", "Theo Bankz"), hash="0" * 32)
                         if r["key"] == "player:theo-banks" else r for r in p2["records"] if r["key"] != "player:sam-free"]
        res = gp.push(p2, url, "good")
        assert res["sent"] == 1 and res["deleted"] == 1 and "player:sam-free" not in _Worker.store
        with pytest.raises(gp.PackError, match="answered 401"):
            gp.push(p2, url, "bad")
        with pytest.raises(gp.PackError, match="https://"):
            gp.push(p2, "http://example.test", "good")
    finally:
        srv.shutdown()


def test_the_cli_skips_quietly_when_the_chat_is_not_set_up(monkeypatch, capsys):
    import importlib.util
    spec = importlib.util.spec_from_file_location("gmpack_cli", ROOT / "scripts" / "gm_pack.py")
    cli = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(cli)
    monkeypatch.delenv("GM_WORKER_URL", raising=False)
    monkeypatch.delenv("GM_UPLOAD_TOKEN", raising=False)
    assert cli.main(["--push"]) == 0
    assert "not pushed" in capsys.readouterr().out


def test_the_workflow_pushes_the_pack_softly_after_the_snapshot():
    import yaml
    wf = yaml.safe_load((ROOT / "deploy" / "state-repo" / ".github" / "workflows" / "run.yml").read_text(encoding="utf-8"))
    steps = [s for job in wf["jobs"].values() for s in job.get("steps") or []]
    st = next(s for s in steps if s.get("id") == "gm-pack")
    snap = next(s for s in steps if s.get("id") == "gm-snapshot")
    assert st["continue-on-error"] is True and st["if"] == snap["if"] and st["env"] == snap["env"]
    assert st["working-directory"] == "engine" and st["run"].strip() == "python scripts/gm_pack.py --push"
    assert steps.index(st) == steps.index(snap) + 1


@pytest.mark.slow
@pytest.mark.real
def test_the_real_pack_fits_its_caps():
    """The real hub's pair (output/hub_state.json and its side file) when they match; else skipped."""
    try:
        pack = gp.build(ROOT, run="real-test")
    except gp.PackError as e:
        pytest.skip(f"no matching hub pair on disk: {e}")
    assert all(len(r["json"]) <= gp.CAP for r in pack["records"])
    assert {"players", "teams", "box", "history", "market", "index"} <= set(gp.summary(pack))
    assert CANARY not in json.dumps(pack)
