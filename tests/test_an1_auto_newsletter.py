"""AN1: the automatic newsletter, stage 1 (claude/HANDOFF_AN1_AUTOMATIC_NEWSLETTER_2026-12-07.md s.6).

The API is FAKED in every test (modules/auto_newsletter_api.FakeClient, or a fake
opener under the real Client): no network, never a real call. The config comes
from a fixture (the reviewer adds the newsletter keys to config/league_config.json).
Money here is made up.
"""

from __future__ import annotations

import io
import http.client
import json
import re
import urllib.error
from collections import namedtuple
from datetime import datetime, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

import pytest

from modules import auto_newsletter as an
from modules import auto_newsletter_api as api
from modules.prepare_prompts import ONLY_UPLOADED

ROOT = Path(__file__).resolve().parent.parent
PT = ZoneInfo("America/Los_Angeles")
NOW = datetime(2026, 12, 21, 19, 40, tzinfo=PT)
KEY = "sk-ant-api03-TESTKEY-not-real-0123456789abcdefXYZ"
F = namedtuple("F", "kind section line token sentence")

NL = {
    "figures": {},
    "publish": "approve",
    "recap": "nick",
    "drafting": {
        "model": "claude-fable-5-2", "effort": "high", "monthly_cap_usd": 50,
        "max_tokens": {"draft": 64000, "editor": 64000, "fix": 16000, "revise": 64000, "recap": 16000,
                       "season_log": 16000},
        "web_search_max_uses": 8,
        "prices_usd_per_mtok": {"claude-fable-5-2": {
            "input": 8.0, "cache_write_5m": 10.0, "cache_write_1h": 16.0, "cache_read": 0.2,
            "output": 40.0, "web_search_per_1000": 10.0}},
    },
}


def cfg(**over):
    nl = json.loads(json.dumps(NL))
    for k, v in over.items():
        if k in nl["drafting"]:
            nl["drafting"][k] = v
        else:
            nl[k] = v
    return {"newsletter": nl, "season": {"current": "2026-27"}}


# -----------------------------------------------------------------------------
# a synthetic issue (the made-up league: Marcus, Tyler, Dana, Jordan)
# -----------------------------------------------------------------------------

TITLE = "## **CHS Alumni Fantasy Basketball League — Week 9 Newsletter**\n\n**Season 2026-27 | Week 9 (Dec 21 to Dec 27)**\n"
SEC = {
    1: "### **1. Matchup Summaries**\n\n**Marcus 1500.10 def. Tyler 1400.20**\n\nMarcus won by 99.90 points. "
       "He has won 3 straight. <!--lore:marcus_streak-->\n\n**Pull quote:** Marcus won by 99.90 points.\n",
    2: "### **2. Report Cards**\n\n**Marcus (A)**\n\nA clean week with 44 starts.\n",
    3: "### **3. Betting Lines**\n\n| Team | Spread |\n|---|---|\n| Marcus | -4.5 |\n| Tyler | +4.5 |\n\n"
       "Marcus is favoured.\n\n**On the hub:** the full line is on Matchups.\n",
    4: "### **4. Player of the Week**\n\nA big week: 212.50 points.\n",
    5: "### **5. Fun Facts**\n\n- Dana's bench scored 88.00.\n",
    6: "### **6. What If?**\n\nClean lineups all round.\n",
    7: "### **7. Power Rankings**\n\n| Rank | Team | Record |\n|---|---|---|\n| 1 | Marcus | 6-3 |\n\nMarcus leads.\n",
    8: "### **8. Stats Corner**\n\nA quiet week for records.\n",
    9: "### **9. Around the NBA**\n\nA star returned on Friday.\n",
    10: "### **10. Rumor Mill**\n\nNothing on the block.\n\n**On the hub:** free-agent targets are on the Advice page.\n",
}
DEK = "**Dek:** Marcus beats Tyler by 99.90 and takes first place at 6-3."
# AN2: a season-log entry the fake model writes (the made-up league)
LOG_ENTRY = ("**Lead:** Marcus beat Tyler and took first place.\n"
             "**Threads:**\n- continued: Marcus's win streak\n- opened: Tyler's slide\n"
             "**Predictions and callbacks:**\n- the line has Marcus favoured next week (open)\n"
             "**Settled:**\n- none\n"
             "**Angles and lines used:**\n- opened on the streak; the 'first place at last' framing\n"
             "**Running jokes and nicknames:**\n- none")


def log_with(weeks):
    """config/SEASON_LOG.md with an entry for each of `weeks` (made-up)."""
    from modules import season_log as slog
    text = slog.HEADER.format(season="2026-27")
    for w in weeks:
        text = text.rstrip("\n") + "\n\n" + slog.block(w, f"Week {w}'s dek.", LOG_ENTRY)
    return text
CLOSE = "---\n\n**End of Week 9 Newsletter**\n"


def part(n):
    if n == 1:
        return TITLE + "\n---\n\n" + "\n---\n\n".join(SEC[i] for i in (1, 2, 3, 4))
    if n == 2:
        return "\n---\n\n".join(SEC[i] for i in (5, 6, 7, 8))
    return "\n---\n\n".join(SEC[i] for i in (9, 10)) + "\n" + CLOSE + "\n" + DEK + "\n"


def full_draft():
    return an.assemble(an.extract_part(part(1), 1), an.extract_part(part(2), 2), an.extract_part(part(3), 3))


# =============================================================================
# the assembly
# =============================================================================

def test_assembly_moves_the_dek_under_the_title_lines():
    d = full_draft()
    lines = [l for l in d.split("\n") if l.strip()]
    assert lines[0].startswith("## **CHS Alumni")
    assert lines[1].startswith("**Season 2026-27")
    assert lines[2] == DEK
    assert d.count("**Dek:**") == 1
    assert d.rstrip().endswith("**End of Week 9 Newsletter**")
    assert an.sections_in(d) == list(range(1, 11))
    from modules.newsletter_page import dek_of, dek_problems
    assert dek_of(d) and not dek_problems(dek_of(d), 9)


def test_extract_part_takes_the_text_from_a_fence_or_after_a_preamble():
    fenced = "```markdown\n" + part(2) + "```"
    assert an.extract_part(fenced, 2).startswith("### **5.")
    chatty = "Here are Sections 5-8.\n\n" + part(2)
    assert an.extract_part(chatty, 2).startswith("### **5.")
    p3 = an.extract_part(part(3) + "\nLet me know if you want changes.\n", 3)
    assert p3.rstrip().endswith(DEK)


def test_extract_part_refuses_the_wrong_part():
    with pytest.raises(an.Refused, match="Section 5"):
        an.extract_part(part(3), 2)
    with pytest.raises(an.Refused, match="sections"):
        an.extract_part(part(1).replace("### **4. Player of the Week**", "### **4x Player**"), 1)
    with pytest.raises(an.Refused, match="Dek"):
        an.extract_part(part(3).replace(DEK, ""), 3)


# =============================================================================
# the editor's guard
# =============================================================================

def test_the_guard_passes_an_edit_that_only_touches_prose():
    d = full_draft()
    e = d.replace("A clean week with 44 starts.", "Clean, with 44 starts.").replace(
        "Marcus is favoured.", "Marcus is the favourite.")
    assert an.editor_problems(d, e, week=9, pull_allowed=True) == []


@pytest.mark.parametrize("change, why", [
    (lambda d: d.replace("212.50", "212.5"), "numbers changed"),
    (lambda d: d.replace("44 starts", "forty-four starts"), "numbers changed"),
    (lambda d: d.replace("| Tyler | +4.5 |\n", ""), "table rows"),
    (lambda d: d.replace("| 1 | Marcus | 6-3 |", "| 1 | Marcus  | 6-3 |"), "table rows"),
    (lambda d: d.replace("<!--lore:marcus_streak-->", "<!--lore:marcus_run-->"), "lore tags"),
    (lambda d: d.replace("<!--lore:marcus_streak-->", ""), "lore tags"),
    (lambda d: d.replace("### **6. What If?**", "### **6. What If**"), "headings"),
    (lambda d: d.replace("**On the hub:** the full line is on Matchups.", "See Matchups."), "On the hub"),
    (lambda d: d.replace(DEK + "\n", ""), "dek"),
    (lambda d: d.replace("**Pull quote:** Marcus won by 99.90 points.\n", ""), "pull quote"),
])
def test_the_guard_refuses(change, why):
    d = full_draft()
    probs = an.editor_problems(d, change(d), week=9, pull_allowed=True)
    assert probs and any(why in p for p in probs), probs


def test_a_refused_edit_keeps_the_pre_edit_draft(tmp_path):
    p, client = pipeline(tmp_path, editor=lambda d: d.replace("212.50", "213.50"))
    res = p.run_draft()
    assert res["editor"] == {"applied": False, "problems": [res["editor"]["problems"][0]]}
    assert "212.50" in res["draft"] and "213.50" not in res["draft"]
    body = (tmp_path / "out" / "post_00.md").read_text(encoding="utf-8")
    assert "**Editor pass:** refused, the pre-edit draft kept: numbers changed" in body


# =============================================================================
# the fix loop
# =============================================================================

def test_targets_and_in_place_replacements():
    d = full_draft()
    ln = next(i for i, l in enumerate(d.split("\n"), 1) if "Marcus won by 99.90 points. He has" in l)
    fs = [F("unsupported_number", 1, ln, "3", "He has won 3 straight.")]
    targets, left = an.targets_for(d, fs)
    assert left == [] and len(targets) == 1 and targets[0].text.startswith("He has won 3 straight.")
    reps = an.parse_replacements('{"replacements": [{"id": 1, "text": "He has won 2 straight. '
                                 '<!--lore:marcus_streak-->"}]}', targets)
    out = an.apply_replacements(d, targets, reps)
    line = out.split("\n")[ln - 1]
    assert line == "Marcus won by 99.90 points. He has won 2 straight. <!--lore:marcus_streak-->"
    assert out.replace(line, "") == d.replace(d.split("\n")[ln - 1], "")      # nothing else moved


def test_table_rows_and_line_zero_go_to_nick():
    d = full_draft()
    row = next(i for i, l in enumerate(d.split("\n"), 1) if l.startswith("| Marcus | -4.5"))
    fs = [F("unsupported_number", 3, row, "4.5", "Marcus -4.5"), F("report_card_order", 2, 0, "", "order")]
    targets, left = an.targets_for(d, fs)
    assert targets == [] and len(left) == 2 and "table row" in left[0]


def test_a_malformed_fix_answer_refuses():
    t = [an.Target(1, 5, "x", False)]
    for bad in ("not json", '{"replacements": [{"id": 9, "text": "x"}]}',
                '{"replacements": [{"id": 1, "text": "two\\nlines"}]}', '{"replacements": [{"id": 1, "text": "| a |"}]}'):
        with pytest.raises(an.Refused):
            an.parse_replacements(bad, t)


def test_the_fix_loop_stops_at_three_rounds_and_leaves_the_rest_to_nick(tmp_path):
    calls = []

    def check(draft, final):
        calls.append(final)
        ln = next(i for i, l in enumerate(draft.split("\n"), 1) if "A big week" in l)
        return [F("unsupported_number", 4, ln, "212.50", "A big week: 212.50 points.")], ""
    p, client = pipeline(tmp_path, check=check, fix=lambda prompt: None)      # the model never fixes it
    res = p.run_draft()
    assert res["fix_rounds"] == 3
    assert calls == [False, False, False, True]
    assert len(res["left"]) == 1 and "212.50" in res["left"][0]
    fix_calls = [r for r in client.requests if "THE FLAGGED SENTENCES" in r["messages"][-1]["content"][-1]["text"]]
    assert len(fix_calls) == 3
    # each round sends only the flagged sentence, never the draft
    assert all("Marcus beats Tyler" not in r["messages"][-1]["content"][-1]["text"] for r in fix_calls)


def test_the_fix_loop_fixes_in_place_and_stops_when_clean(tmp_path):
    def check(draft, final):
        if "212.50" not in draft:
            return [], ""
        ln = next(i for i, l in enumerate(draft.split("\n"), 1) if "A big week" in l)
        return [F("unsupported_number", 4, ln, "212.50", "A big week: 212.50 points.")], ""
    p, client = pipeline(tmp_path, check=check, fix=lambda prompt: "A big week: 210.25 points.")
    res = p.run_draft()
    assert res["fix_rounds"] == 1 and res["left"] == []
    assert "A big week: 210.25 points." in res["draft"]


# =============================================================================
# money
# =============================================================================

def test_cost_is_computed_from_the_price_list():
    nc = api.newsletter_config(cfg())
    u = api.Usage.from_api({"input_tokens": 1_000_000, "output_tokens": 100_000, "cache_read_input_tokens": 500_000,
                            "cache_creation_input_tokens": 200_000,
                            "cache_creation": {"ephemeral_1h_input_tokens": 200_000},
                            "server_tool_use": {"web_search_requests": 5}})
    assert api.cost_usd(u, nc["prices"]) == pytest.approx(8.0 + 4.0 + 0.1 + 3.2 + 0.05)


def test_the_cap_refuses_before_anything_is_sent(tmp_path):
    log = api.UsageLog(tmp_path / "data/newsletter_usage.jsonl")
    log.append({"at": "2026-12-03T19:00:00-08:00", "usd": 48.5})
    log.append({"at": "2026-11-30T19:00:00-08:00", "usd": 40.0})            # last month: doesn't count
    assert log.month_total(NOW) == 48.5
    client = api.FakeClient(lambda req: ("x", {}))
    conv = api.Conversation(client, api.newsletter_config(cfg()), system="s", uploads=[("a.md", "x" * 1000)],
                            usage_log=log, now=lambda: NOW, run="t", week=9, echo=lambda s: None)
    with pytest.raises(api.CapRefused, match=r"\$48.50.*\$50.00 cap"):
        conv.ask("hello", "part 1", "draft")
    assert client.requests == []
    # the same call under a larger cap goes, and is logged with its prices
    conv.nc = api.newsletter_config(cfg(monthly_cap_usd=500))
    conv.ask("hello", "part 1", "draft")
    row = log.rows()[-1]
    assert row["call"] == "part 1" and row["prices_usd_per_mtok"]["output"] == 40.0 and "usd" in row


def test_a_refused_cap_opens_the_failure_issue(tmp_path):
    p, client = pipeline(tmp_path)
    api.UsageLog(tmp_path / "base/data/newsletter_usage.jsonl").append({"at": NOW.isoformat(), "usd": 49.99})
    res = p.run_draft()
    assert "cap" in res["failed"] and client.requests == []
    plan = json.loads((tmp_path / "out/plan.json").read_text())
    assert plan["labels"] == [an.LABEL_FAILED] and "the draft stopped" in plan["title"]
    rec = an.read_record(tmp_path / "base", 9)
    assert rec["state"] == "failed"


# =============================================================================
# the config
# =============================================================================

@pytest.mark.parametrize("path", [("publish",), ("recap",), ("drafting", "model"), ("drafting", "effort"),
                                  ("drafting", "monthly_cap_usd"), ("drafting", "max_tokens"),
                                  ("drafting", "web_search_max_uses"), ("drafting", "prices_usd_per_mtok")])
def test_every_key_is_required(path):
    c = cfg()
    d = c["newsletter"]
    for k in path[:-1]:
        d = d[k]
    del d[path[-1]]
    with pytest.raises(api.NewsletterConfigError, match="required|prices"):
        api.newsletter_config(c)


def test_bad_values_raise():
    for c in (cfg(publish="yes"), cfg(effort="adaptive"), cfg(model="claude-opus-5-5"),
              cfg(monthly_cap_usd=0), cfg(web_search_max_uses=0)):
        with pytest.raises(api.NewsletterConfigError):
            api.newsletter_config(c)


# =============================================================================
# the commands
# =============================================================================

def test_parse_command():
    assert an.parse_command("approve") == ("approve", None)
    assert an.parse_command("  Approve.\n") == ("approve", None)
    assert an.parse_command("stop") == ("stop", None)
    assert an.parse_command("revise: cut Section 5 to three bullets\nand drop the joke") == \
        ("revise", "cut Section 5 to three bullets\nand drop the joke")
    for no in ("approve it now please", "looks good", "revise:", "stop\nwait", ""):
        assert an.parse_command(no) == (None, None)


def event(tmp_path, body, user=an.NICK, sender=an.NICK, labels=(an.LABEL,), title="Week 9 draft ready"):
    e = {"issue": {"number": 42, "title": title, "labels": [{"name": l} for l in labels]},
         "comment": {"body": body, "user": {"login": user}}, "sender": {"login": sender}}
    p = tmp_path / "event.json"
    p.write_text(json.dumps(e))
    return p


@pytest.mark.parametrize("user, sender", [("benton", "benton"), ("nickrolen", "benton"), ("benton", "nickrolen")])
def test_a_command_from_anyone_else_is_ignored(tmp_path, monkeypatch, user, sender):
    from scripts import auto_newsletter as cli
    called = []
    monkeypatch.setattr(an.Pipeline, "command", lambda *a, **k: called.append(a) or {"done": True})
    out = tmp_path / "out"
    rc = cli.main(["--base-path", str(ROOT), "command", "--event", str(event(tmp_path, "approve", user, sender)),
                   "--out-dir", str(out)])
    assert rc == 0 and called == [] and not (out / "plan.json").exists()


def test_a_comment_that_isnt_a_command_or_isnt_on_a_draft_issue_does_nothing(tmp_path, monkeypatch):
    from scripts import auto_newsletter as cli
    called = []
    monkeypatch.setattr(an.Pipeline, "command", lambda *a, **k: called.append(a) or {"done": True})
    for ev in (event(tmp_path, "nice one"), event(tmp_path, "approve", labels=("move-ledger",)),
               event(tmp_path, "approve", title="Week 9 published")):
        assert cli.main(["--base-path", str(ROOT), "command", "--event", str(ev), "--out-dir",
                         str(tmp_path / "o")]) == 0
    assert called == []


def test_a_second_firing_finds_it_drafted_and_does_nothing(tmp_path):
    p, client = pipeline(tmp_path)
    p.run_draft()
    rec = (tmp_path / "base/output/auto_newsletter_week9.json").read_bytes()
    n = len(client.requests)
    res = p.run_draft()
    assert "drafted already" in res["skipped"] and len(client.requests) == n
    assert (tmp_path / "base/output/auto_newsletter_week9.json").read_bytes() == rec      # untouched
    assert json.loads((tmp_path / "out/plan.json").read_text())["kind"] == "none"


def test_a_failed_week_can_be_retried(tmp_path):
    p, client = pipeline(tmp_path)
    api.UsageLog(tmp_path / "base/data/newsletter_usage.jsonl").append({"at": NOW.isoformat(), "usd": 49.99})
    assert p.run_draft()["failed"]
    (tmp_path / "base/data/newsletter_usage.jsonl").write_text("")
    res = p.run_draft()
    assert not res.get("failed") and an.read_record(tmp_path / "base", 9)["state"] == "awaiting_approval"


def test_without_its_state_in_the_manifest_nothing_is_called(tmp_path):
    p, client = pipeline(tmp_path, manifest=False)
    m = json.loads((ROOT / "config/STATE_MANIFEST.json").read_text(encoding="utf-8"))
    m["files"] = [f for f in m["files"] if f.get("path") != "data/newsletter_usage.jsonl"]
    (tmp_path / "base/config/STATE_MANIFEST.json").write_text(json.dumps(m), encoding="utf-8")
    res = p.run_draft()
    assert "not in config/STATE_MANIFEST.json" in res["failed"] and client.requests == []
    assert an.read_record(tmp_path / "base", 9) is None


def test_stop(tmp_path):
    p, _ = pipeline(tmp_path)
    p.run_draft()
    res = p.command("stop")
    assert res == {"action": "stop", "done": True}
    assert an.read_record(tmp_path / "base", 9)["state"] == "stopped"
    plan = json.loads((tmp_path / "out/plan.json").read_text())
    assert plan["kind"] == "comments" and plan["close"] is True
    # a second command finds nothing to do
    assert p.command("approve")["done"] is False


def test_approve_publishes_the_checked_draft_and_refuses_a_changed_one(tmp_path):
    p, _ = pipeline(tmp_path)
    p.run_draft()
    d = tmp_path / "base/assets/WEEK9_DRAFT.md"
    good = d.read_text(encoding="utf-8")
    d.write_text(good + "\nA line added by hand.\n", encoding="utf-8")
    res = p.command("approve")
    assert res["done"] is False and "changed since it was checked" in res["why"]
    d.write_text(good, encoding="utf-8")
    res = p.command("approve")
    assert res["done"] is True
    ran = [a[0] for a in p.ran]
    assert ran[-2:] == ["scripts/newsletter_html_generator.py", "scripts/archive_issue.py"]
    step9 = p.ran[-2]
    assert "--no-log" not in step9 and str(tmp_path / "base/output/WEEK9_NEWSLETTER.html") in step9
    assert an.read_record(tmp_path / "base", 9)["state"] == "published"


def test_revise_counts_and_stops_at_three(tmp_path):
    p, client = pipeline(tmp_path)
    p.run_draft()
    for i in range(1, 4):
        res = p.command("revise", "shorter Section 5")
        assert res["done"] is True
        assert an.read_record(tmp_path / "base", 9)["revisions"] == i
    sent = [r for r in client.requests if "asks for these changes" in r["messages"][-1]["content"][-1]["text"]]
    assert len(sent) == 3 and "shorter Section 5" in sent[0]["messages"][-1]["content"][-1]["text"]
    res = p.command("revise", "again")
    assert res["done"] is False and "no revisions left" in res["why"]


# =============================================================================
# stage 2's switch
# =============================================================================

def test_auto_publishes_only_a_clean_run(tmp_path):
    p, _ = pipeline(tmp_path, config=cfg(publish="auto"))
    res = p.run_draft()
    assert res["published"] and an.read_record(tmp_path / "base", 9)["state"] == "published"
    plan = json.loads((tmp_path / "out/plan.json").read_text())
    assert plan["published"] is True and plan["title"] == "Week 9 published"


@pytest.mark.parametrize("dirty", ["finding", "editor", "table"])
def test_auto_falls_back_to_approval(tmp_path, dirty):
    kw = {}
    if dirty == "finding":
        kw["check"] = lambda draft, final: ([F("unsupported_number", 2, 0, "44", "x")], "")
    if dirty == "editor":
        kw["editor"] = lambda d: d.replace("212.50", "1")
    p, _ = pipeline(tmp_path, config=cfg(publish="auto"), table_ok=dirty != "table", **kw)
    res = p.run_draft()
    assert not res.get("published")
    if dirty == "table":
        assert "preview" in res["failed"]
        return
    assert "auto_fallback" in res
    assert an.read_record(tmp_path / "base", 9)["state"] == "awaiting_approval"
    plan = json.loads((tmp_path / "out/plan.json").read_text())
    assert plan["title"] == "Week 9 draft ready" and plan["labels"] == [an.LABEL]


# =============================================================================
# the issue
# =============================================================================

def test_the_body_splits_at_sections_and_rejoins_exactly():
    d = full_draft() * 1
    big = d + ("\n---\n\n### **x**\n\n" + "A sentence of prose. " * 400 + "\n") * 12
    pieces = an.split_markdown(big, 6000)
    assert len(pieces) > 1 and all(len(x) <= 6000 for x in pieces)
    assert "".join(pieces) == big


def test_a_long_draft_goes_into_comments_in_order(tmp_path):
    p, _ = pipeline(tmp_path)
    head = ["status"]
    long = full_draft() + ("\n---\n\n" + "Prose. " * 3000) * 6
    texts = p.body_and_comments(head, long)
    assert len(texts) > 2 and all(len(t) <= an.BODY_LIMIT for t in texts)
    assert texts[0].startswith("status") and "follows in" in texts[0]
    joined = "".join(re.sub(r"^\*Draft, part \d+ of \d+\*\n\n", "", t) for t in texts[1:])
    assert joined == long


def test_the_ready_issue_carries_everything_nick_needs(tmp_path):
    p, _ = pipeline(tmp_path)
    res = p.run_draft()
    plan = json.loads((tmp_path / "out/plan.json").read_text())
    assert plan == {"kind": "issue", "title": "Week 9 draft ready", "labels": [an.LABEL], "close": False,
                    "files": ["post_00.md"]}
    body = (tmp_path / "out/post_00.md").read_text(encoding="utf-8")
    for want in ("**Dek:** Marcus beats Tyler", "**Claim check:** no findings", "**Table check:** every checked table",
                 "**Editor pass:** applied", "**Figures:**", "**Cost:** this run $", "of $50.00",
                 "`approve`", "`revise: <your instructions>`", "`stop`", "### **10. Rumor Mill**"):
        assert want in body, want
    assert res["draft"] in body


# =============================================================================
# the lore file, and the key
# =============================================================================

def test_the_lore_file_is_never_read_or_sent(tmp_path, monkeypatch):
    real_read = Path.read_text
    real_open = open
    seen = []

    def guard(p):
        if "LEAGUE_LORE" in str(p):
            seen.append(str(p))
            raise AssertionError(f"read {p}")

    monkeypatch.setattr(Path, "read_text", lambda self, *a, **k: guard(self) or real_read(self, *a, **k))
    monkeypatch.setattr("builtins.open", lambda f, *a, **k: guard(f) or real_open(f, *a, **k))
    p, client = pipeline(tmp_path)
    (tmp_path / "base/config/LEAGUE_LORE.json").write_bytes(b'{"entries": [{"text": "SECRET-LORE"}]}')
    res = p.run_draft()
    assert not res.get("failed") and seen == []
    sent = json.dumps(client.requests)
    assert "SECRET-LORE" not in sent and "lore_for_drafting.json" in sent
    titles = [b["title"] for b in client.requests[0]["messages"][0]["content"] if b.get("type") == "document"]
    assert "LEAGUE_LORE.json" not in titles


def test_an_upload_list_naming_the_lore_file_refuses(tmp_path, monkeypatch):
    import modules.prepare_prompts as pp
    p, client = pipeline(tmp_path)
    (tmp_path / "base/config/LEAGUE_LORE.json").write_text("{}")
    monkeypatch.setattr(pp, "upload_paths", lambda base, week: [Path("config/LEAGUE_LORE.json")])
    res = p.run_draft()
    assert "only output/lore_for_drafting.json is ever sent" in res["failed"] and client.requests == []


def test_the_source_never_opens_the_lore_file():
    for f in ("modules/auto_newsletter.py", "modules/auto_newsletter_api.py", "modules/auto_newsletter_guard.py",
              "scripts/auto_newsletter.py"):
        code = (ROOT / f).read_text(encoding="utf-8").split('"""', 2)[2]      # past the docstring
        assert code.count("LEAGUE_LORE") <= 1, f      # only the one name it refuses (LORE_FILE)


class _Resp(io.BytesIO):
    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


def test_the_key_is_never_logged(tmp_path, monkeypatch, capsys):
    monkeypatch.setenv(api.KEY_ENV, KEY)

    def opener(req, timeout):
        assert req.get_header("X-api-key") == KEY                      # sent in the header, and only there
        assert KEY not in req.data.decode("utf-8")
        body = json.dumps({"error": {"type": "authentication_error", "message": f"bad key {KEY}"}}).encode()
        raise urllib.error.HTTPError(api.API_URL, 401, "no", {}, io.BytesIO(body))

    client = api.Client(api.read_key(), opener=opener, sleep=lambda s: None)
    p, _ = pipeline(tmp_path, client=client, key=KEY)
    res = p.run_draft()
    assert "authentication_error" in res["failed"]
    out = capsys.readouterr()
    blob = out.out + out.err + "\n".join(p.log) + json.dumps(res)
    for f in (tmp_path).rglob("*"):
        if f.is_file():
            blob += f.read_text(encoding="utf-8", errors="replace")
    assert KEY not in blob and KEY[-12:] not in blob


def test_redact():
    assert api.redact(f"x {KEY} y", KEY) == "x [key] y"
    assert api.redact("nothing", None) == "nothing"


def test_a_missing_key_refuses():
    with pytest.raises(api.ApiError, match="ANTHROPIC_NEWSLETTER_KEY is not set"):
        api.read_key({})


# =============================================================================
# the stream
# =============================================================================

def sse(*events):
    return [f"event: {e['type']}\ndata: {json.dumps(e)}\n\n" for e in events]


def test_the_stream_keeps_every_block_whole():
    lines = []
    for chunk in sse(
            {"type": "message_start", "message": {"usage": {"input_tokens": 10, "cache_read_input_tokens": 5,
                                                             "output_tokens": 1}}},
            {"type": "content_block_start", "index": 0, "content_block": {"type": "thinking", "thinking": ""}},
            {"type": "content_block_delta", "index": 0, "delta": {"type": "thinking_delta", "thinking": "hm"}},
            {"type": "content_block_delta", "index": 0, "delta": {"type": "signature_delta", "signature": "SIG"}},
            {"type": "content_block_stop", "index": 0},
            {"type": "content_block_start", "index": 1, "content_block": {"type": "text", "text": ""}},
            {"type": "content_block_delta", "index": 1, "delta": {"type": "text_delta", "text": "Searching."}},
            {"type": "content_block_stop", "index": 1},
            {"type": "content_block_start", "index": 2, "content_block": {"type": "server_tool_use", "id": "s1",
                                                                          "name": "web_search", "input": {}}},
            {"type": "content_block_delta", "index": 2, "delta": {"type": "input_json_delta",
                                                                  "partial_json": '{"query": "nba"}'}},
            {"type": "content_block_stop", "index": 2},
            {"type": "content_block_start", "index": 3, "content_block": {
                "type": "web_search_tool_result", "tool_use_id": "s1",
                "content": [{"type": "web_search_result", "url": "u", "encrypted_content": "E"}]}},
            {"type": "content_block_stop", "index": 3},
            {"type": "content_block_start", "index": 4, "content_block": {"type": "text", "text": ""}},
            {"type": "content_block_delta", "index": 4, "delta": {"type": "text_delta", "text": "### **9."}},
            {"type": "content_block_delta", "index": 4, "delta": {"type": "citations_delta", "citation": {"url": "u"}}},
            {"type": "content_block_stop", "index": 4},
            {"type": "message_delta", "delta": {"stop_reason": "end_turn"},
             "usage": {"output_tokens": 77, "server_tool_use": {"web_search_requests": 1}}},
            {"type": "message_stop"}):
        lines += chunk.split("\n")
    rep = api.read_stream(lines)
    assert rep.stop == "end_turn"
    assert rep.blocks[0] == {"type": "thinking", "thinking": "hm", "signature": "SIG"}
    assert rep.blocks[2]["input"] == {"query": "nba"}
    assert rep.blocks[3]["content"][0]["encrypted_content"] == "E"
    assert rep.blocks[4]["citations"] == [{"url": "u"}]
    assert api.reply_text(rep.blocks) == "### **9."           # the text after the last search
    assert (rep.usage.input_tokens, rep.usage.cache_read, rep.usage.output_tokens, rep.usage.web_searches) == \
        (10, 5, 77, 1)


def test_a_broken_stream_raises():
    with pytest.raises(api.ApiError, match="without a stop reason"):
        api.read_stream(sse({"type": "message_start", "message": {"usage": {}}})[0].split("\n"))


def test_the_three_parts_are_one_conversation_on_one_cached_prefix(tmp_path):
    p, client = pipeline(tmp_path)
    p.run_draft()
    r = client.requests
    first, third = r[0], r[2]
    assert len(third["messages"]) == 5                              # user, assistant, user, assistant, user
    assert third["messages"][0]["content"][:-1] == first["messages"][0]["content"][:-1]   # the same uploads
    docs = [b for b in first["messages"][0]["content"] if b["type"] == "document"]
    assert docs[-1]["cache_control"] == {"type": "ephemeral", "ttl": "1h"}
    assert all(x["tools"] == first["tools"] and x["system"] == first["system"] for x in r)   # one prefix
    assert all(x["model"] == "claude-fable-5-2" and x["output_config"] == {"effort": "high"} for x in r)
    assert first["messages"][0]["content"][-1]["text"].startswith(ONLY_UPLOADED)    # the prompt as written
    # the editor, the fix rounds and a revision start a fresh conversation on the same uploads
    ed = next(x for x in r if "THE DRAFT:" in x["messages"][-1]["content"][-1]["text"])
    assert len(ed["messages"]) == 1 and ed["messages"][0]["content"][:len(docs)] == first["messages"][0]["content"][:len(docs)]


# =============================================================================
# the guard (the real config and schedule; a made-up state checkout)
# =============================================================================

def guard_decide(state, now, **kw):
    from modules import auto_newsletter_guard as g
    return g.decide(now.astimezone(timezone.utc), ROOT, state, **kw)


def window_day():
    """Week 9's window day and its close, from the real schedule."""
    import importlib.util
    spec = importlib.util.spec_from_file_location("rg", str(ROOT / "scripts/run_guard.py"))
    rg = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(rg)
    sched = json.loads((ROOT / "config/SCHEDULE.json").read_text(encoding="utf-8"))
    day = next(datetime.fromisoformat(w["start_date"][:10]).date() for w in sched["weeks"] if int(w["week"]) == 9)
    _start, close = rg.window_open(ROOT, day, PT)
    return day, close


def test_the_guard(tmp_path):
    day, close = window_day()
    st = tmp_path / "state"
    (st / "output").mkdir(parents=True)
    from datetime import timedelta
    before = guard_decide(st, close - timedelta(minutes=10))
    assert before["go"] is False and "closes" in before["why"]
    after = close + timedelta(minutes=30)
    morning = datetime.combine(day + timedelta(days=1), datetime.min.time(), tzinfo=PT).replace(hour=9)
    noon = morning.replace(hour=12, minute=30)
    d = guard_decide(st, after)
    assert d["go"] is False and "closing line isn't on file" in d["why"]
    (st / "output/closing_line_week9.json").write_text("{}")
    d = guard_decide(st, after)
    assert d == {"go": True, "week": 8, "mode": "draft", "refuse": "", "why": d["why"]}
    # the morning after, before noon: still; a week asked for that isn't the window's: refused
    assert guard_decide(st, morning)["go"] is True
    assert guard_decide(st, noon)["go"] is False
    assert guard_decide(st, after, week=7)["refuse"]
    # a record (any state) stops every later firing; retry only reopens a failed one
    (st / "output/auto_newsletter_week8.json").write_text(json.dumps({"week": 8, "state": "failed"}))
    assert guard_decide(st, after)["go"] is False
    assert guard_decide(st, after, retry=True)["go"] is True
    (st / "output/auto_newsletter_week8.json").write_text(json.dumps({"week": 8, "state": "awaiting_approval"}))
    assert guard_decide(st, after, retry=True)["go"] is False
    (st / "output/auto_newsletter_week8.json").unlink()
    (st / "assets").mkdir()
    (st / "assets/WEEK8_DRAFT.md").write_text("by hand")
    assert "by hand" in guard_decide(st, after)["why"]
    (st / "assets/WEEK8_DRAFT.md").unlink()
    (st / "output/hub_archive").mkdir()
    (st / "output/hub_archive/index.json").write_text(json.dumps({"version": 1, "issues": [{"week": 8}]}))
    assert "archived" in guard_decide(st, after)["why"]
    (st / "output/hub_archive/index.json").unlink()
    (st / "output/closing_line_week9.json").unlink()
    (st / "output/closing_none_week9.json").write_text("{}")
    assert "no closing line" in guard_decide(st, after)["refuse"]


def test_the_seasons_last_issue_waits_for_the_last_night_not_a_window(tmp_path):
    """FX5 (A6): week 23 has no window after it, so its issue could never be drafted."""
    weeks = json.loads((ROOT / "config/SCHEDULE.json").read_text(encoding="utf-8"))["weeks"]
    last = max(weeks, key=lambda w: int(w["week"]))
    n, over = int(last["week"]), datetime.fromisoformat(last["end_date"][:10] + "T00:00:00").date()
    from datetime import timedelta
    day = over + timedelta(days=1)

    def at(h, d=0):
        return datetime.combine(day + timedelta(days=d), datetime.min.time(), tzinfo=PT).replace(hour=h)

    def night(d, ok=True):
        (tmp_path / "output/nightly_last.json").write_text(json.dumps(
            {"league_day": d.isoformat(), "attempts": 1, "ok": ok}))
    (tmp_path / "output").mkdir()
    assert "waits for" in guard_decide(tmp_path, at(20))["why"]                 # no night on file
    night(over)
    assert guard_decide(tmp_path, at(20))["go"] is False                        # Sunday night isn't banked yet
    night(day, ok=False)
    assert guard_decide(tmp_path, at(20))["go"] is False
    night(day)
    d = guard_decide(tmp_path, at(20))
    assert (d["go"], d["week"], d["mode"], d["refuse"]) == (True, n, "draft", "")
    assert guard_decide(tmp_path, at(9, 1))["go"] is True                       # the morning after
    assert guard_decide(tmp_path, at(13, 1))["go"] is False                     # a firing later: no
    assert guard_decide(tmp_path, at(13, 3), week=n)["go"] is True              # Nick asks for it: yes
    assert guard_decide(tmp_path, at(13, 3), week=n - 1)["go"] is False
    assert "normal way" in guard_decide(tmp_path, at(13, 3), week=n, missed_week=True)["refuse"]
    (tmp_path / "output" / f"auto_newsletter_week{n}.json").write_text(json.dumps({"week": n, "state": "failed"}))
    assert guard_decide(tmp_path, at(20))["go"] is False and guard_decide(tmp_path, at(20), retry=True)["go"] is True


def test_the_last_issues_empty_projections_stop_nothing(tmp_path):
    p, _ = pipeline(tmp_path)
    (tmp_path / "base/config").mkdir(exist_ok=True)
    (tmp_path / "base/config/SCHEDULE.json").write_text(json.dumps({"weeks": [{"week": 8}, {"week": 9}]}))
    p.runner = lambda argv: (1, "below 5.0 FPPG") if argv[0] == "scripts/check_playerlist.py" else (0, "ok")
    assert any("the season is over" in x for x in p.preconditions())
    p.week = 8
    with pytest.raises(an.Refused, match="check_playerlist failed"):
        p.preconditions()


def test_the_guard_preview_needs_no_window(tmp_path):
    d = guard_decide(tmp_path, NOW, preview_week=6)
    assert d["go"] and d["mode"] == "preview" and d["week"] == 6


def test_the_guard_module_is_standard_library_only():
    src = (ROOT / "modules/auto_newsletter_guard.py").read_text(encoding="utf-8")
    imports = set(re.findall(r"(?m)^(?:from|import) ([a-zA-Z_.]+)", src))
    assert imports <= {"__future__", "importlib.util", "json", "re", "datetime", "pathlib"}, imports


WORKFLOW = ROOT / "deploy/state-repo/.github/workflows/newsletter.yml"


def test_the_workflow():
    wf = WORKFLOW.read_text(encoding="utf-8")
    import yaml
    d = yaml.safe_load(wf)
    jobs = d["jobs"]
    for j in ("draft", "command"):
        assert jobs[j]["concurrency"] == {"group": "newsletter-state", "cancel-in-progress": False}
        assert jobs[j]["timeout-minutes"] == 90
    assert "github.event.comment.user.login == 'nickrolen'" in jobs["command"]["if"]
    assert "github.event.sender.login == 'nickrolen'" in jobs["command"]["if"]
    # the key reaches exactly three steps (the draft, the commands, AN2's season log), never a run line
    assert wf.count("secrets.ANTHROPIC_NEWSLETTER_KEY") == 3
    assert not re.search(r"(?m)^\s*run:.*ANTHROPIC_NEWSLETTER_KEY", wf)
    assert "echo \"$ANTHROPIC" not in wf
    assert jobs["hub-after-approve"]["uses"] == "./.github/workflows/run.yml"
    assert jobs["hub-after-approve"]["with"]["mode"] == "refresh"


# =============================================================================
# the fixture: a made-up week in a temp base, a fake API, faked scripts
# =============================================================================

def pipeline(tmp_path, *, config=None, check=None, editor=None, fix=None, table_ok=True, client=None, key=None,
             manifest=True):
    base = tmp_path / "base"
    for rel, text in {
        "output/stats_report_week9.md": "# report\nMarcus 1500.10\n",
        "templates/VOICE.md": "voice\n", "templates/newsletter_template.md": "template\n",
        "config/LAST_WEEK_RECAP.md": "recap\n", "config/RECENT_CONTENT.json": "{}\n",
        "config/SEASON_LOG.md": log_with(range(1, 9)),
        "config/INJURY_OVERRIDES.json": "{}\n", "output/lore_for_drafting.json": '{"entries": []}\n',
        "output/stats_report_week9.json": json.dumps({"pull_quote_allowed": True, "metadata": {"week": 9}}),
        "output/prompts_week9.md": "# header\n\n" + "".join(
            f"## PART {i}\n\n**Prompt:**\n\n```\n{ONLY_UPLOADED}\n\nWrite part {i}.\n```\n\n" for i in (1, 2, 3)),
    }.items():
        (base / rel).parent.mkdir(parents=True, exist_ok=True)
        (base / rel).write_text(text, encoding="utf-8")

    def answer(req):
        last = req["messages"][-1]["content"][-1]["text"]
        if "season log's entry" in last or "can't be filed" in last:
            return LOG_ENTRY, {"output_tokens": 300}
        if "THE FLAGGED SENTENCES:" in last:
            ids = re.findall(r"(?m)^(\d+)\. Line \d+ -- .*\n(.*)$", last)
            return json.dumps({"replacements": [{"id": int(i), "text": (fix(s) if fix and fix(s) else s)}
                                                for i, s in ids]}), {"output_tokens": 10}
        if "asks for these changes" in last:
            return last.split("THE DRAFT:\n\n", 1)[1], {"output_tokens": 10}
        if "THE DRAFT:" in last and "LAST_WEEK_RECAP" not in last:
            d = last.split("THE DRAFT:\n\n", 1)[1]
            return (editor(d) if editor else d), {"output_tokens": 10}
        n = sum(1 for m in req["messages"] if m["role"] == "user")
        return part(n), {"input_tokens": 100, "output_tokens": 1000}

    client = client or api.FakeClient(answer)
    ran = []

    def runner(argv):
        ran.append(argv)
        if argv[0] == "scripts/newsletter_html_generator.py":
            return (0, "table check: every checked table reconciles") if table_ok else \
                (1, "TABLE CHECK: 1 finding(s) -- do not send this page.")
        return 0, "ok"
    if manifest:
        m = json.loads((ROOT / "config/STATE_MANIFEST.json").read_text(encoding="utf-8"))
        if not any(f.get("path") == "data/newsletter_usage.jsonl" for f in m["files"]):
            m["files"].append({"path": "data/newsletter_usage.jsonl", "what": "AN1 (test)"})
        if not any(x["dir"] == "output" and x["name"] == "auto_newsletter_week*.json" for x in m["patterns"]):
            m["patterns"].append({"dir": "output", "name": "auto_newsletter_week*.json", "what": "AN1 (test)"})
        (base / "config/STATE_MANIFEST.json").write_text(json.dumps(m), encoding="utf-8")
    p = an.Pipeline(base, 9, client, config or cfg(), an.Options(mode="draft", out_dir=tmp_path / "out"),
                    now=lambda: NOW, runner=runner, claim_check=check or (lambda draft, final: ([], "")),
                    echo=lambda s: None, key=key)
    p.engine_check = lambda: "test engine"
    p.ran = ran
    return p, client


# =============================================================================
# 12-08: the first preview run (week 6) failed on Part 3's dek line
# =============================================================================

@pytest.mark.parametrize("label", ["**Dek**:", "Dek:", "__Dek:__", "*Dek*:", "**dek:**"])
def test_a_dek_labelled_another_way_is_put_back_in_the_template_form(label):
    p3 = an.extract_part(part(3).replace("**Dek:**", label), 3)
    assert p3.rstrip().endswith(DEK)


def test_a_dek_given_above_section_9_is_moved_to_the_end():
    reply = DEK + "\n\n" + part(3).replace(DEK, "")
    assert an.extract_part(reply, 3).rstrip().endswith(DEK)


def test_dek_shape_names_labels_only():
    s = an.dek_shape("x\n**Dek**: Marcus beats Tyler by 99.90 and takes first\ny")
    assert s.startswith("1 line(s)") and "Tyler" not in s and "99.90" not in s


def test_no_dek_at_all_asks_for_it_alone_once(tmp_path):
    asked = []

    def answer(req):
        last = req["messages"][-1]["content"][-1]["text"]
        if last == an.DEK_ONLY:
            asked.append(1)
            return DEK, {"output_tokens": 20}
        n = sum(1 for m in req["messages"] if m["role"] == "user")
        return (part(3).replace(DEK, "") if n == 3 else part(n)), {"input_tokens": 100, "output_tokens": 1000}
    p, _ = pipeline(tmp_path, client=api.FakeClient(answer))
    conv = p.conversation(p.uploads())
    d = p.draft(conv)
    assert asked == [1] and d.count("**Dek:**") == 1


def test_a_comma_after_a_number_is_punctuation_not_part_of_it():
    # 12-08: the week-6 preview's editor pass was refused for "18," vs "18"
    before = "He went 18, 4 games later 1,500.25 points.\n"
    after = "He went 18 games, then 4, scoring 1,500.25 points.\n"
    assert an._numbers(before) == an._numbers(after)
    assert an._numbers("12,345 and 3.5") == an._numbers("3.5 and 12,345")


# =============================================================================
# 12-22: what issues 7 and 8 got wrong
# =============================================================================

def test_a_recap_that_fails_does_not_unpublish_the_issue(tmp_path, monkeypatch):
    """The archive runs before the recap: "Not published" was false, twice."""
    p, _ = pipeline(tmp_path, config=cfg(recap="api"))
    p.run_draft()
    ask = an.api.Conversation.ask

    def ask_(self, text, label, *a, **k):
        if label == "recap":
            raise an.api.ApiError("recap: the answer ran out of room (max_tokens 32,000)")
        return ask(self, text, label, *a, **k)
    monkeypatch.setattr(an.api.Conversation, "ask", ask_)
    res = p.command("approve")
    assert res["done"] is True and "NOT written" in res["published"]["recap"]
    assert an.read_record(tmp_path / "base", 9)["state"] == "published"
    said = json.dumps(json.loads((tmp_path / "out/plan.json").read_text())) + "".join(
        f.read_text(encoding="utf-8") for f in (tmp_path / "out").iterdir() if f.suffix == ".md")
    assert "Not published" not in said and "Published" in said and "ran out of room" in said


# =============================================================================
# FX5 (D4): after the archive the issue is published, whatever breaks next
# =============================================================================

def said(tmp_path):
    return "".join(f.read_text(encoding="utf-8") for f in sorted((tmp_path / "out").iterdir()) if f.suffix == ".md")


def test_any_failure_after_the_archive_says_published_and_whats_left(tmp_path, monkeypatch):
    """A dropped connection in the recap raised past every handler: "Not done", on an archived issue."""
    p, _ = pipeline(tmp_path, config=cfg(recap="api"))
    p.run_draft()

    def ask_(self, *a, **k):
        raise TimeoutError("The read operation timed out")
    monkeypatch.setattr(an.api.Conversation, "ask", ask_)
    res = p.command("approve")
    assert res["done"] is True and an.read_record(tmp_path / "base", 9)["state"] == "published"
    text = said(tmp_path)
    assert "**Published**" in text and "Not published" not in text and "Not done" not in text
    todo = next(l for l in text.split("\n") if l.startswith("**Still to do:**"))
    assert "LAST_WEEK_RECAP.md" in todo and "season log's week 9 entry" in todo and "TimeoutError" in text
    assert p.command("approve")["done"] is False                # and it can't be approved twice


def test_a_record_that_cant_be_written_after_the_archive_is_named(tmp_path, monkeypatch):
    p, _ = pipeline(tmp_path)
    p.run_draft()

    def no(*a, **k):
        raise OSError("disk full")
    monkeypatch.setattr(an, "write_record", no)
    res = p.command("approve")
    assert res["done"] is True and "disk full" in said(tmp_path) and "don't approve it again" in said(tmp_path)


def test_a_publish_with_nothing_left_says_nothing_is(tmp_path):
    p, _ = pipeline(tmp_path)
    p.run_draft()
    assert p.command("approve")["published"]["left"] == [] and "Still to do" not in said(tmp_path)


class Breaks:
    """An answer whose connection breaks after `events` (urlopen's object)."""

    def __init__(self, exc, *events):
        self.exc, self.events = exc, events

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False

    def __iter__(self):
        for e in self.events:
            yield b"data: " + json.dumps(e).encode()
        raise self.exc


@pytest.mark.parametrize("exc", [TimeoutError("timed out"), ConnectionResetError("reset"),
                                 http.client.IncompleteRead(b"")])
def test_a_connection_that_breaks_mid_answer_is_an_api_error_and_its_cost_is_logged(tmp_path, exc):
    start = {"type": "message_start", "message": {"usage": {"input_tokens": 150_000, "output_tokens": 1}}}
    text = {"type": "content_block_delta", "index": 0, "delta": {"type": "text_delta", "text": "x" * 3300}}
    sent = []
    client = api.Client(KEY, opener=lambda r, timeout: sent.append(1) or Breaks(exc, start, text), sleep=lambda s: None)
    log = api.UsageLog(tmp_path / "usage.jsonl")
    conv = api.Conversation(client, api.newsletter_config(cfg()), system="s", uploads=[], usage_log=log,
                            now=lambda: NOW, run="r", week=9, echo=lambda *a: None)
    with pytest.raises(api.ApiError, match="part 1: the connection broke part way"):
        conv.ask("hi", "part 1", "draft")
    row, = log.rows()
    assert (row["stop"], row["input_tokens"], row["output_tokens"], len(sent)) == ("broken", 150_000, 1000, 1)
    assert row["usd"] == pytest.approx((150_000 * 8 + 1000 * 40) / 1e6) == pytest.approx(conv.usd)


def test_a_connection_that_fails_before_the_answer_is_tried_again_and_named():
    sent = []

    def opener(r, timeout):
        sent.append(1)
        raise TimeoutError("timed out")
    with pytest.raises(api.ApiError, match="could not be reached: TimeoutError"):
        api.Client(KEY, opener=opener, sleep=lambda s: None).send({"model": "m"})
    assert len(sent) == api.RETRIES


def test_a_draft_keeps_one_dek():
    from modules.newsletter_page import DEK_RE, dek_of
    one = full_draft()
    assert an.one_dek(one) == one
    d = dek_of(one)
    for label in ("**Dek:** ", "**Dek**: ", "Dek: "):
        two = one.replace(f"**Dek:** {d}", f"**Dek:** {d}\n\n{label}Another sentence.", 1)
        assert two != one
        got = an.one_dek(two)
        assert len(DEK_RE.findall(got)) == 1 and dek_of(got) == d and "Another sentence." not in got


def test_the_generator_refuses_two_deks():
    import importlib.util
    from pathlib import Path
    f = Path(__file__).resolve().parent.parent / "scripts" / "newsletter_html_generator.py"
    spec = importlib.util.spec_from_file_location("nhg_two_deks", f)
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    m.check_dek("**Dek:** One sentence.\n\n### **1. X**\n", 9)
    with pytest.raises(SystemExit, match="2 \\*\\*Dek"):
        m.check_dek("**Dek:** One sentence.\n\n**Dek:** Another one.\n\n### **1. X**\n", 9)


def test_the_templates_magic_number_is_against_every_rival():
    from pathlib import Path
    t = (Path(__file__).resolve().parent.parent / "templates" / "newsletter_template.md").read_text(encoding="utf-8")
    assert "2nd place team specifically" not in t and "every rival still in reach" in t
    assert "A LEAGUE RULING IS NOT AN INJURY" in t


def test_a_player_dropped_mid_run_keeps_the_run_alive(tmp_path, monkeypatch):
    """12-21, 4:45 PM: Benton dropped Murphy between the run's roster sync and its actuals read."""
    from datetime import date
    from modules import player_actuals as pa, season_performers as sp

    class Source:
        calls = 0
    rosters = {"Benton": ["Trey Murphy III", "Jayson Tatum"]}
    monkeypatch.setattr(sp, "load_rosters", lambda base: rosters)
    monkeypatch.setattr(sp, "get_yahoo_league", lambda base: object())
    monkeypatch.setattr(sp, "roster_player_ids", lambda lg, r: (
        {"Jayson Tatum": 1}, ["Trey Murphy III (Benton): not on any Yahoo roster in the league"]))
    monkeypatch.setattr(pa, "plan", lambda *a, **k: {})
    seen = {}
    monkeypatch.setattr(pa, "extra_ids", lambda base, names: (seen.setdefault("n", list(names)) and {"Trey Murphy III": 2}, []))
    kw = dict(today=date(2026, 12, 21), season="2026-27", first_day=date(2026, 10, 20), source=Source())
    r = pa.update(tmp_path, **kw)
    assert seen["n"] == ["Trey Murphy III"] and r["ids"] == {"Jayson Tatum": 1, "Trey Murphy III": 2}
    # an id nobody knows still refuses, naming him
    monkeypatch.setattr(pa, "extra_ids", lambda base, names: ({}, list(names)))
    with pytest.raises(pa.ActualsError, match="Trey Murphy III"):
        pa.update(tmp_path, **kw)
