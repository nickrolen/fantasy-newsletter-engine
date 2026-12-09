"""AN2: the newsletter drafter's season log and the Betting Lines' record
(claude/HANDOFF_AN2_SEASON_LOG_2026-12-09.md s.4).

The API is FAKED in every test (auto_newsletter_api.FakeClient): no network,
never a real call. The league is the made-up one (Marcus, Tyler, Dana, Jordan).
"""

from __future__ import annotations

import importlib.util
import json
import re
import subprocess
from pathlib import Path

import pytest

from modules import auto_newsletter as an
from modules import auto_newsletter_api as api
from modules import prepare_prompts as pp
from modules import season_log as slog

ROOT = Path(__file__).resolve().parent.parent
WORKFLOW = ROOT / "deploy/state-repo/.github/workflows/newsletter.yml"


def _load(name, rel):
    spec = importlib.util.spec_from_file_location(name, str(ROOT / rel))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


an1 = _load("an2_an1_fixtures", "tests/test_an1_auto_newsletter.py")      # its pipeline() and made-up issue
ppt = _load("an2_pp_fixtures", "tests/test_prepare_prompts.py")            # its fixture league
NOW = an1.NOW
KEY = an1.KEY
ENTRY = an1.LOG_ENTRY


def entry_for(week):
    return ENTRY.replace("**Lead:** Marcus beat Tyler and took first place.", f"**Lead:** week {week}'s lead story.")


# =============================================================================
# the entry and the file
# =============================================================================

def test_a_good_entry_passes_and_its_wrapping_is_removed():
    wrapped = "```markdown\n## Week 9\n" + ENTRY.replace("**Settled:**", "**Settled**:") + \
        "\n**Dek:** a dek the model wrote\n<!-- lore:x -->\n```"
    body, probs = slog.clean_entry(wrapped, 9)
    assert probs == [] and body.startswith("**Lead:**") and "**Dek:**" not in body and "lore" not in body
    assert "**Settled:**" in body


@pytest.mark.parametrize("change, why", [
    (lambda e: e.replace("**Settled:**\n- none\n", ""), "**Settled:** part appears 0 times"),
    (lambda e: e + "\n**Threads:**\n- again", "**Threads:** part appears 2 times"),
    (lambda e: e.replace("**Lead:**", "**Lede:**"), "Lead"),
    (lambda e: e + "\n| Marcus | 6-3 |", "table row"),
    (lambda e: e + "\n### Standings", "heading"),
    (lambda e: e + "\n- " + "x" * 3000, "characters"),
    (lambda e: "**Lead:** x", "characters"),
    (lambda e: "Intro.\n" + e, "before **Lead:**"),
    (lambda e: e.replace("**Threads:**", "**Tmp:**").replace("**Settled:**", "**Threads:**").replace(
        "**Tmp:**", "**Settled:**"), "out of order"),
])
def test_a_malformed_entry_is_refused_never_patched(change, why):
    _body, probs = slog.clean_entry(change(ENTRY), 9)
    assert probs and any(why in p for p in probs), probs


def test_append_writes_the_header_once_and_keeps_order(tmp_path):
    f = tmp_path / "config/SEASON_LOG.md"
    slog.append(f, 1, slog.block(1, "the first dek", ENTRY), "2026-27")
    slog.append(f, 2, slog.block(2, None, ENTRY), "2026-27")
    text = f.read_text(encoding="utf-8")
    assert text.startswith("# Season log -- 2026-27") and text.count("# Season log") == 1
    assert slog.weeks_in(text) == [1, 2]
    head, blocks = slog.parse(text)
    assert blocks[1].split("\n")[1:5] == ["## Week 1", "", "**Lead:** Marcus beat Tyler and took first place.",
                                          "**Dek:** the first dek"]
    assert "**Dek:** none" in blocks[2]
    assert "takes no number from this file" in head
    with pytest.raises(slog.LogRefused, match="already"):
        slog.append(f, 2, slog.block(2, None, ENTRY), "2026-27")
    slog.append(f, 4, slog.block(4, None, ENTRY), "2026-27")
    with pytest.raises(slog.LogRefused, match="in order"):
        slog.append(f, 3, slog.block(3, None, ENTRY), "2026-27")
    assert b"\r\n" not in f.read_bytes()


def test_text_before_and_missing_weeks():
    text = an1.log_with([1, 2, 3, 5])
    t3 = slog.text_before(text, 3)
    assert slog.weeks_in(t3) == [1, 2] and t3.startswith("# Season log")
    assert "No entry before week 1" in slog.text_before(text, 1)
    assert slog.missing_weeks(text, 7) == [4, 6] and slog.missing_weeks(None, 3) == [1, 2]
    assert slog.missing_weeks(None, 1) == []
    assert slog.ranges([1, 2, 3, 5, 7, 8]) == "1-3, 5, 7-8"
    assert slog.parse_weeks("1-7") == list(range(1, 8)) and slog.parse_weeks("8") == [8]
    for bad in ("7-1", "0", "x", "1-", ""):
        with pytest.raises(slog.LogRefused):
            slog.parse_weeks(bad)


# =============================================================================
# the approve path (AN1's pipeline, faked)
# =============================================================================

def _log(tmp_path):
    return (tmp_path / "base/config/SEASON_LOG.md").read_text(encoding="utf-8")


def test_approve_appends_one_entry_after_the_recap_in_its_conversation(tmp_path):
    p, client = an1.pipeline(tmp_path, config=an1.cfg(recap="api"))
    p.run_draft()
    n = len(client.requests)
    res = p.command("approve")
    assert res["done"] is True and "appended" in res["published"]["season_log"]
    assert slog.weeks_in(_log(tmp_path)) == list(range(1, 10))
    blk = slog.parse(_log(tmp_path))[1][9]
    assert "## Week 9" in blk and an1.DEK in blk          # the issue's own dek, written by the program
    recap, entry = client.requests[n], client.requests[n + 1]
    assert "Now update LAST_WEEK_RECAP.md" in recap["messages"][0]["content"][-1]["text"]
    # the entry is a second ask in the recap's conversation: the same first turn, then the recap's answer
    assert len(entry["messages"]) == 3 and entry["messages"][0] == recap["messages"][0]
    assert "season log's entry for week 9" in entry["messages"][2]["content"][-1]["text"]
    docs = {b["title"]: b["source"]["data"] for b in recap["messages"][0]["content"] if b["type"] == "document"}
    assert slog.weeks_in(docs["SEASON_LOG.md"]) == list(range(1, 9))        # the entries before 9 only
    rows = api.UsageLog(tmp_path / "base/data/newsletter_usage.jsonl").rows()
    assert rows[-1]["call"] == "season log week 9"
    comment = (tmp_path / "out/post_00.md").read_text(encoding="utf-8")
    assert "- The season log: week 9's entry appended" in comment


def test_approve_with_nicks_recap_makes_one_lean_call(tmp_path):
    p, client = an1.pipeline(tmp_path)          # recap "nick"
    p.run_draft()
    n = len(client.requests)
    p.command("approve")
    new = client.requests[n:]
    assert len(new) == 1
    req = new[0]
    assert len(req["messages"]) == 1 and not [b for b in req["messages"][0]["content"] if b["type"] == "document"]
    assert "cache_control" not in json.dumps(req["messages"])         # one call: nothing worth caching
    text = req["messages"][0]["content"][-1]["text"]
    assert "THE NEWSLETTER AS PUBLISHED: WEEK 9" in text and "### **10. Rumor Mill**" in text
    assert "<!-- season-log week=8 -->" in text and req["system"][0]["text"] == slog.LOG_SYSTEM_PROMPT
    assert slog.weeks_in(_log(tmp_path))[-1] == 9


def test_a_revisions_approve_appends_once(tmp_path):
    p, client = an1.pipeline(tmp_path)
    p.run_draft()
    p.command("revise", "tighten Section 5")
    p.command("approve")
    assert slog.weeks_in(_log(tmp_path)).count(9) == 1
    assert sum("season log's entry" in r["messages"][-1]["content"][-1]["text"] for r in client.requests) == 1
    # a second approve finds the issue published: nothing more
    assert p.command("approve")["done"] is False and slog.weeks_in(_log(tmp_path)).count(9) == 1


def test_stop_appends_nothing(tmp_path):
    p, client = an1.pipeline(tmp_path)
    p.run_draft()
    before = _log(tmp_path)
    p.command("stop")
    assert _log(tmp_path) == before
    assert not any("season log" in r["messages"][-1]["content"][-1]["text"] for r in client.requests)


def test_a_failed_entry_never_undoes_the_publish(tmp_path):
    p, client = an1.pipeline(tmp_path)
    p.run_draft()
    real = client.answer

    def junk(req):
        last = req["messages"][-1]["content"][-1]["text"]
        if "season log's entry" in last or "can't be filed" in last:
            return "| Marcus | 6-3 |", {"output_tokens": 5}
        return real(req)
    client.answer = junk
    res = p.command("approve")
    assert res["done"] is True and an.read_record(tmp_path / "base", 9)["state"] == "published"
    assert res["published"]["season_log"].startswith("NOT written (week 9's entry was malformed twice")
    assert 'season_log_weeks "9"' in res["published"]["season_log"]
    assert 9 not in slog.weeks_in(_log(tmp_path))


def test_a_draft_refuses_while_an_earlier_week_has_no_entry(tmp_path):
    p, client = an1.pipeline(tmp_path)
    (tmp_path / "base/config/SEASON_LOG.md").write_text(an1.log_with([1, 2, 3, 4, 6, 7, 8]), encoding="utf-8")
    res = p.run_draft()
    assert "no entry for week(s) 5" in res["failed"] and 'season_log_weeks "5"' in res["failed"]
    assert client.requests == [] and an.read_record(tmp_path / "base", 9) is None
    (tmp_path / "base/config/SEASON_LOG.md").unlink()
    assert 'season_log_weeks "1-8"' in p.run_draft()["failed"]
    # a preview reports it and goes on
    p.opts.mode = "preview"
    assert p.log_check() == "MISSING weeks 1-8 (preview: not a refusal)"


def test_the_drafter_gets_only_the_entries_before_its_issue(tmp_path):
    p, _ = an1.pipeline(tmp_path)
    (tmp_path / "base/config/SEASON_LOG.md").write_text(an1.log_with(range(1, 12)), encoding="utf-8")
    ups = dict(p.uploads())
    assert slog.weeks_in(ups["SEASON_LOG.md"]) == list(range(1, 9))
    names = [n for n, _ in p.uploads()]
    assert names.index("SEASON_LOG.md") == names.index("LAST_WEEK_RECAP.md") + 1


def test_the_manifest_check_names_the_log(tmp_path):
    p, client = an1.pipeline(tmp_path)
    m = json.loads((tmp_path / "base/config/STATE_MANIFEST.json").read_text(encoding="utf-8"))
    m["files"] = [f for f in m["files"] if f.get("path") != "config/SEASON_LOG.md"]
    (tmp_path / "base/config/STATE_MANIFEST.json").write_text(json.dumps(m), encoding="utf-8")
    res = p.run_draft()
    assert "config/SEASON_LOG.md" in res["failed"] and client.requests == []


# =============================================================================
# the backfill
# =============================================================================

def backfill_base(tmp_path, published=(1, 2, 3), drafts=(1, 2, 3, 4)):
    base = tmp_path / "base"
    for w in drafts:
        p = base / f"assets/WEEK{w}_DRAFT.md"
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(an1.full_draft().replace("Week 9", f"Week {w}"), encoding="utf-8")
    (base / "output/hub_archive").mkdir(parents=True)
    (base / "output/hub_archive/index.json").write_text(
        json.dumps({"version": 1, "issues": [{"week": w} for w in published]}), encoding="utf-8")
    (base / "config").mkdir(exist_ok=True)
    (base / "config/STATE_MANIFEST.json").write_bytes((ROOT / "config/STATE_MANIFEST.json").read_bytes())
    return base


def backfill_client():
    def answer(req):
        last = req["messages"][-1]["content"][-1]["text"]
        w = int(re.search(r"entry for week (\d+)'s issue", last).group(1))
        return entry_for(w), {"input_tokens": len(last) // 3, "output_tokens": 600}
    return api.FakeClient(answer)


def run_backfill(base, tmp_path, spec, client, mode="season-log", cfg=None):
    opts = an.Options(mode=mode, out_dir=tmp_path / "out")
    return an.season_log_run(base, spec, client, cfg or an1.cfg(), opts, now=lambda: NOW,
                             echo=lambda s: None, key=KEY)


def test_the_backfill_writes_in_order_each_seeing_the_ones_before(tmp_path):
    base = backfill_base(tmp_path)
    client = backfill_client()
    res = run_backfill(base, tmp_path, "1-3", client)
    assert res["written"] == [1, 2, 3] and not res["failed"] and not res["stopped"]
    log = (base / "config/SEASON_LOG.md").read_text(encoding="utf-8")
    assert slog.weeks_in(log) == [1, 2, 3] and "week 2's lead story" in slog.parse(log)[1][2]
    sent = [r["messages"][0]["content"][-1]["text"] for r in client.requests]
    assert "(The log is empty" in sent[0]
    assert "<!-- season-log week=1 -->" in sent[1] and "<!-- season-log week=2 -->" not in sent[1]
    assert "<!-- season-log week=2 -->" in sent[2]
    plan = json.loads((tmp_path / "out/plan.json").read_text())
    assert plan["title"] == "Season log: weeks 1-3" and plan["labels"] == [an.LABEL_LOG]
    body = (tmp_path / "out/post_00.md").read_text(encoding="utf-8")
    assert "- Week 2: written" in body and "week 3's lead story" in body
    # again: every week is in the log already, nothing is sent
    n = len(client.requests)
    res = run_backfill(base, tmp_path, "1-3", client)
    assert res["written"] == [] and len(client.requests) == n


def test_the_backfill_refuses_an_unpublished_week_and_stops_there(tmp_path):
    base = backfill_base(tmp_path, published=(1, 2, 4))           # 3 isn't archived
    client = backfill_client()
    res = run_backfill(base, tmp_path, "1-4", client)
    assert res["written"] == [1, 2] and "issue 3 isn't published" in res["stopped"]
    assert slog.weeks_in((base / "config/SEASON_LOG.md").read_text(encoding="utf-8")) == [1, 2]
    assert len(client.requests) == 2                                 # nothing after the stop
    assert json.loads((tmp_path / "out/plan.json").read_text())["labels"] == [an.LABEL_FAILED]


def test_the_backfill_stops_when_an_earlier_week_is_missing(tmp_path):
    base = backfill_base(tmp_path)
    client = backfill_client()
    res = run_backfill(base, tmp_path, "2-3", client)
    assert res["written"] == [] and "no entry for week(s) 1" in res["stopped"] and client.requests == []


def test_the_backfill_checks_the_cap_before_each_call(tmp_path):
    base = backfill_base(tmp_path)
    api.UsageLog(base / "data/newsletter_usage.jsonl").append({"at": NOW.isoformat(), "usd": 49.5})
    client = backfill_client()
    res = run_backfill(base, tmp_path, "1-3", client)
    assert client.requests == [] and "cap" in res["stopped"] and res["written"] == []
    assert not (base / "config/SEASON_LOG.md").exists()
    # the cap reached mid-run: the weeks written before it are kept and reported
    base2 = backfill_base(tmp_path / "two")
    client = backfill_client()
    log = api.UsageLog(base2 / "data/newsletter_usage.jsonl")
    real = client.send

    def send(req):
        rep = real(req)
        log.append({"at": NOW.isoformat(), "usd": 49.9})        # the month fills up after week 1
        return rep
    client.send = send
    res = run_backfill(base2, tmp_path / "two", "1-3", client)
    assert res["written"] == [1] and "week 2" in res["stopped"] and "cap" in res["stopped"]


def test_the_backfill_never_logs_the_key(tmp_path):
    base = backfill_base(tmp_path)

    class Leaky:
        def send(self, req):
            raise api.ApiError(f"HTTP 401: invalid x-api-key {KEY}")
    res = run_backfill(base, tmp_path, "1", Leaky())
    assert KEY not in json.dumps(res, default=str)
    for f in (tmp_path / "out").iterdir():
        assert KEY not in f.read_text(encoding="utf-8") and KEY[-12:] not in f.read_text(encoding="utf-8")


def test_the_backfill_dry_run_writes_a_copy_only(tmp_path):
    base = backfill_base(tmp_path)
    (base / "config/SEASON_LOG.md").write_text(an1.log_with([1]), encoding="utf-8")
    before = (base / "config/SEASON_LOG.md").read_bytes()
    res = run_backfill(base, tmp_path, "1-3", backfill_client(), mode="dry-run")
    assert res["written"] == [2, 3]
    assert (base / "config/SEASON_LOG.md").read_bytes() == before
    assert not (base / "data/newsletter_usage.jsonl").exists()
    assert slog.weeks_in((tmp_path / "out/SEASON_LOG.md").read_text(encoding="utf-8")) == [1, 2, 3]
    assert "(dry run)" in json.loads((tmp_path / "out/plan.json").read_text())["title"]


def test_the_backfill_without_its_manifest_entry_calls_nothing(tmp_path):
    base = backfill_base(tmp_path)
    m = json.loads((base / "config/STATE_MANIFEST.json").read_text(encoding="utf-8"))
    m["files"] = [f for f in m["files"] if f.get("path") != "config/SEASON_LOG.md"]
    (base / "config/STATE_MANIFEST.json").write_text(json.dumps(m), encoding="utf-8")
    client = backfill_client()
    res = run_backfill(base, tmp_path, "1-3", client)
    assert "not in config/STATE_MANIFEST.json" in res["failed"] and client.requests == []


def test_the_estimate():
    nc = api.newsletter_config(an1.cfg())
    est = an.season_log_estimate(ROOT / "nowhere", [1, 2], nc)
    # 40,000-character stand-in issues: (chars / 3.3 tokens at $8 + 4,500 at $40) / 1e6 each
    for i, r in enumerate(est["weeks"]):
        chars = 40_000 + 1_500 * i + len(slog.STANDALONE_INSTRUCTION)
        assert r["usd"] == round((chars / 3.3 * 8 + 4_500 * 40) / 1e6, 4)


# =============================================================================
# the Betting Lines' record (hand-counted)
# =============================================================================

def line(week, a, b, pa, source, *, actual=None, as_of="2026-11-02T08:00:00-08:00", season="2026-27"):
    r = {"season": season, "week": week, "matchup_id": "|".join(sorted((a, b))), "source": source,
         "manager_a": a, "manager_b": b, "win_prob_a": pa, "win_prob_b": 100 - pa,
         "projected_a": 1400.0, "projected_b": 1380.0, "engine_commit": "abc1234", "engine_dirty": False,
         "line_key": f"{week}{a}{source}{as_of}", "as_of": as_of}
    if actual:
        r.update(actual_a=actual[0], actual_b=actual[1], actual_source="RECORDS.json weekly_scores",
                 settled_at="2026-11-10")
    return r


RECORD_LINES = [
    # week 2: the Monday build. Marcus 70% won (right); Jordan 60% lost to Dana (wrong)
    line(2, "Marcus", "Tyler", 70, "weekly_build", actual=(1500, 1400)),
    line(2, "Dana", "Jordan", 40, "weekly_build", actual=(1300, 1200)),
    # week 3: two Monday builds of one matchup, the later counts (Marcus 55%, lost: wrong); a tie: no call
    line(3, "Marcus", "Tyler", 90, "weekly_build", actual=(1000, 1100), as_of="2026-11-09T07:00:00-08:00"),
    line(3, "Marcus", "Tyler", 55, "weekly_build", actual=(1000, 1100), as_of="2026-11-09T09:00:00-08:00"),
    line(3, "Dana", "Jordan", 80, "weekly_build", actual=(1250, 1250)),
    # week 4: a Monday build AND a closing line: the issue printed the build (Marcus 60%, won: right);
    # closing only (Jordan 75%, won: right); a live re-price is never the printed line
    line(4, "Marcus", "Tyler", 60, "weekly_build", actual=(1600, 1500)),
    line(4, "Marcus", "Tyler", 30, "closing", actual=(1600, 1500)),
    line(4, "Dana", "Jordan", 25, "closing", actual=(1000, 1300)),
    line(4, "Dana", "Jordan", 99, "live_refresh", actual=(1000, 1300)),
    # week 5: closing, not settled; 50% is Tyler's side (calibration's rule: p > 0.5 favours a)
    line(5, "Marcus", "Tyler", 50, "closing"),
    # past the week asked for, and another season: never counted
    line(6, "Marcus", "Tyler", 99, "closing", actual=(1, 2)),
    line(2, "Marcus", "Tyler", 99, "weekly_build", actual=(1, 2), season="2025-26"),
]


def record_base(tmp_path):
    base = tmp_path / "rb"
    (base / "data/calibration").mkdir(parents=True)
    (base / "data/calibration/published_lines.json").write_text(
        json.dumps({"schema": 1, "lines": RECORD_LINES}), encoding="utf-8")
    (base / "config").mkdir()
    (base / "config/league_config.json").write_text(json.dumps({"season": {"current": "2026-27"}}), encoding="utf-8")
    return base


def test_the_record_hand_counted(tmp_path):
    rec = slog.lines_record(record_base(tmp_path), 5)
    # 7 printed lines (weeks 2-5), 6 settled; decided 5 (one tie): right 3 of 5
    # Brier: (0.7-1)^2 + (0.4-1)^2 + (0.55-0)^2 + (0.6-1)^2 + (0.25-0)^2 = 0.09+0.36+0.3025+0.16+0.0625 = 0.975 / 5
    assert (rec["lines"], rec["settled"], rec["decided"], rec["favourite_right"], rec["ties"]) == (7, 6, 5, 3, 1)
    assert rec["brier"] == pytest.approx(0.195)
    by = {b["week"]: b for b in rec["by_week"]}
    # each week's calls in matchup order (Dana|Jordan, then Marcus|Tyler)
    assert by[2]["calls"] == ["Jordan 60.0% v Dana: Dana won (wrong)", "Marcus 70.0% v Tyler: Marcus won (right)"]
    assert by[3]["calls"] == ["Dana 80.0% v Jordan: tied: no call", "Marcus 55.0% v Tyler: Tyler won (wrong)"]
    assert by[4]["source"] == "mixed"
    assert by[4]["calls"] == ["Jordan 75.0% v Dana: Jordan won (right)", "Marcus 60.0% v Tyler: Marcus won (right)"]
    assert by[5]["calls"] == ["Tyler 50.0% v Marcus: not settled yet"] and by[5]["source"] == "closing line"
    assert 6 not in by
    block = slog.record_block(rec)
    assert "The favourite won 3 of 5 decided matchups (1 tied, not counted). Brier score 0.195" in block
    assert block.count("\n- Week ") == 4


def test_the_record_with_nothing_settled(tmp_path):
    base = record_base(tmp_path)
    assert slog.record_block(slog.lines_record(base, 1)) == "No line has been settled yet this season (2026-27)."


def test_the_record_uses_calibrations_definitions():
    src = (ROOT / "modules/season_log.py").read_text(encoding="utf-8")
    assert "cal._metrics(" in src and "cal.settled(" in src and "cal.latest_per_matchup_week(" in src
    assert "brier_score(" not in src and "hit_rate(" not in src          # no second definition


def test_lines_record_cli(tmp_path, capsys):
    from scripts import auto_newsletter as cli
    assert cli.main(["--base-path", str(record_base(tmp_path)), "lines-record", "--week", "5"]) == 0
    assert "3 of 5" in capsys.readouterr().out


# =============================================================================
# the prompts: the upload, the lines, the record
# =============================================================================

def test_the_log_is_uploaded_after_the_recap_when_it_exists(tmp_path):
    b = ppt.league(tmp_path)
    out = ppt.build(b)
    assert "SEASON_LOG" not in ppt.part(out, 1) and "THE SEASON SO FAR" not in out
    assert "none yet (config\\SEASON_LOG.md doesn't exist)" in out
    (b / "config/SEASON_LOG.md").write_text(an1.log_with([1]), encoding="utf-8")
    out = ppt.build(b)
    top = out.split("## PART 1")[0]
    listed = re.findall(r"(?m)^\d+\. `([^`]+)`$", top)
    assert listed[listed.index("config\\LAST_WEEK_RECAP.md") + 1] == "config\\SEASON_LOG.md"
    p1 = ppt.part(out, 1)
    assert "- `LAST_WEEK_RECAP.md`\n- `SEASON_LOG.md`" in p1
    for line_ in ("### THE SEASON SO FAR (`SEASON_LOG.md`)", "continue or close the threads",
                  "follow up on the predictions and callbacks", "reuse no angle, opener",
                  "don't retell a season-long fact", "**No numbers from the log.**"):
        assert line_ in p1, line_
    assert pp.leftovers(out) == [] and "[IF" not in out
    assert [str(u) for u in pp.upload_paths(b, 2)][4] == str(Path("config/SEASON_LOG.md"))


def test_the_record_block_is_in_part_1_and_never_printed(tmp_path):
    b = ppt.league(tmp_path)
    out = ppt.build(b)
    p1 = ppt.part(out, 1)
    assert "### THE LINES' RECORD (for you, not for the page)\nNo line has been settled yet this season (2026-27)." in p1
    assert "**Don't print the record or any number from it**" in p1
    (b / "data/calibration").mkdir(parents=True)
    (b / "data/calibration/published_lines.json").write_text(json.dumps({"schema": 1, "lines": RECORD_LINES}),
                                                              encoding="utf-8")
    p1 = ppt.part(ppt.build(b, week=2), 1)
    assert "The favourite won 1 of 2 decided matchups" in p1                # weeks <= 2 only


def test_the_templates_carry_the_lines():
    t = (ROOT / "templates/newsletter_template.md").read_text(encoding="utf-8")
    assert "| `SEASON_LOG.md` |" in t and "**Never take a number from it**" in t
    chk = t.split("**Continuity (check LAST_WEEK_RECAP.md, SEASON_LOG.md and RECENT_CONTENT.json):**")[1][:900]
    for l in ("open threads are continued or closed", "the log lists as used is reused",
              "No season-long fact retold", "No number taken from SEASON_LOG.md"):
        assert l in chk, l
    pr = (ROOT / pp.TEMPLATE).read_text(encoding="utf-8")
    for x in (pp.IF_LOG_LINE, pp.IF_LOG_BLOCK, pp.PH_RECORD):
        assert x in pr


# =============================================================================
# the claim check never accepts a number found only in the log
# =============================================================================

def test_the_claim_check_accepts_no_number_from_the_log(tmp_path):
    import sys
    sys.path.insert(0, str(ROOT / "scripts"))
    import check_draft
    for d in ("config", "output", "assets"):
        (tmp_path / d).mkdir()
    (tmp_path / "config/league_config.json").write_bytes((ROOT / "config/league_config.json").read_bytes())
    (tmp_path / "output/stats_report_week3.json").write_text(
        json.dumps({"team_stats": [{"manager": "Nick", "weekly_fp": 1913.65}]}), encoding="utf-8")
    (tmp_path / "output/angles_week3.json").write_text(json.dumps({"money_events": []}), encoding="utf-8")
    (tmp_path / "assets/WEEK3_DRAFT.md").write_text("### **1. X**\n\nNick scored 1931.65.\n", encoding="utf-8")
    (tmp_path / "config/SEASON_LOG.md").write_text(
        an1.log_with([1, 2]).replace("took first place.", "took first place with 1931.65."), encoding="utf-8")
    assert check_draft.main(["--week", "3", "--base", str(tmp_path)]) == 1
    rep = (tmp_path / "output/claim_check_week3.md").read_text(encoding="utf-8")
    assert "1931.65" in rep and "SEASON_LOG" not in rep
    # the control: the same number in a file the check does read (the recap) is sourced
    (tmp_path / "config/LAST_WEEK_RECAP.md").write_text("Nick scored 1931.65 last week.\n", encoding="utf-8")
    assert check_draft.main(["--week", "3", "--base", str(tmp_path)]) == 0


def test_the_claim_check_has_no_route_to_the_log():
    for rel in ("scripts/check_draft.py", "modules/claim_check.py"):
        assert "SEASON_LOG" not in (ROOT / rel).read_text(encoding="utf-8"), rel


# =============================================================================
# state: the manifest, the reset class, the public .gitignore; no lore
# =============================================================================

def test_the_log_is_state_moved_at_the_reset():
    from modules.state_manifest import load
    assert load(ROOT).contains("config/SEASON_LOG.md")
    sns = _load("an2_sns", "scripts/start_new_season.py")
    assert sns.state_class("config/SEASON_LOG.md")[0] == "move"
    r = subprocess.run(["git", "check-ignore", "--no-index", "-q", "config/SEASON_LOG.md"], cwd=str(ROOT))
    assert r.returncode == 0


def test_no_lore_file_and_no_key_in_the_season_log_module():
    src = (ROOT / "modules/season_log.py").read_text(encoding="utf-8")
    assert "LEAGUE_LORE" not in src and "ANTHROPIC" not in src and "read_key" not in src


# =============================================================================
# the guard and the workflow
# =============================================================================

def test_the_guard_backfill_mode(tmp_path):
    from modules import auto_newsletter_guard as g
    d = an1.guard_decide(tmp_path, NOW, season_log_weeks="1-7")
    assert d == {"go": True, "week": "1-7", "mode": "season_log", "refuse": "", "why": d["why"]}
    assert an1.guard_decide(tmp_path, NOW, season_log_weeks="8")["week"] == "8"
    for bad in ("7-1", "x", "0", "1-7-9"):
        with pytest.raises(ValueError):
            g.season_log_spec(bad)
    with pytest.raises(ValueError, match="alone"):
        an1.guard_decide(tmp_path, NOW, season_log_weeks="1-7", week=8)


def test_the_workflow_input_and_job():
    import yaml
    wf = WORKFLOW.read_text(encoding="utf-8")
    d = yaml.safe_load(wf)
    on = d.get("on", d.get(True))
    assert on["workflow_dispatch"]["inputs"]["season_log_weeks"]["type"] == "string"
    jobs = d["jobs"]
    j = jobs["season-log"]
    assert j["concurrency"] == {"group": "newsletter-state", "cancel-in-progress": False}
    assert "needs.guard.outputs.mode == 'season_log'" in j["if"]
    assert "needs.guard.outputs.mode != 'season_log'" in jobs["draft"]["if"]
    step = next(s for s in j["steps"] if s.get("name") == "Season log")
    assert step["env"]["ANTHROPIC_NEWSLETTER_KEY"] == "${{ secrets.ANTHROPIC_NEWSLETTER_KEY }}"
    assert "auto_newsletter.py season-log --weeks \"$WEEKS\"" in step["run"] and "KEY" not in step["run"]
    assert wf.count("secrets.ANTHROPIC_NEWSLETTER_KEY") == 3
    guard = "\n".join(s.get("run", "") for s in jobs["guard"]["steps"])
    assert "--season-log-weeks \"$SEASON_LOG\"" in guard and "^[0-9]{1,2}(-[0-9]{1,2})?$" in guard
    assert "season_log_weeks goes alone" in guard
    names = [s.get("name") for s in j["steps"]]
    assert names.index("Copy the state back") > names.index("Season log")
    assert "Commit the state to the private repo" in names and "Post the issue" in names
