"""TO1 (HANDOFF_TO1_OVERNIGHT_O_2026-12-03): an O that appears overnight right
after a late scratch stays "unconfirmed" -- priced as his previous tag until the
NBA report lists him Out, he misses his next game, or Nick's injury entry.
modules/unconfirmed_o is the one definition; Tags carries it to every engine."""
import inspect
import re
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import pytest

from modules import unconfirmed_o as uo
from modules import week_state as ws
from modules import simulator_betting as sb
from modules.fetch_injury_statuses import Tags

ROOT = Path(__file__).resolve().parents[1]
PT = timezone(timedelta(hours=-8))
SCRATCH = date(2026, 12, 2)                 # KAT's shape: missed 12-02 right before tip
DAY = date(2026, 12, 3)
NIGHT = datetime(2026, 12, 3, 0, 5, tzinfo=PT)
MORNING = datetime(2026, 12, 3, 8, 30, tzinfo=PT)
GAMES = [date(2026, 11, 30), SCRATCH, date(2026, 12, 4), date(2026, 12, 6)]
P = "Karl-Anthony Towns"


def _judge(current, previous, now=NIGHT, today=DAY, played=None, report=(), entry=(), days=GAMES):
    played = played if played is not None else {SCRATCH: False}
    return uo.judge(current, previous, now=now, today=today,
                    team_days=lambda n: days if n == P else [],
                    played=lambda n, d: played.get(d) if n == P else None,
                    report_out=lambda n: n in report, has_entry=lambda n: n in entry)


def _rec(tag, unc=None, conf=None):
    blob = {"rostered": {P: tag, "Other Guy": "O"}, "free_agents": {}}
    if unc:
        blob["unconfirmed_o"] = unc
    if conf:
        blob["o_confirmed"] = conf
    return blob


# ---------------------------------------------------------------- the rule

def test_kat_overnight_o_after_a_late_scratch_is_unconfirmed_and_priced_as_his_q():
    r = _judge({P: "O"}, _rec("Q"))
    e = r["unconfirmed"][P]
    assert e["priced_as"] == "Q" and e["scratch"] == "2026-12-02" and e["previous"] == "Q"
    assert e["yahoo"] == "O" and e["since"].startswith("2026-12-03T00:05")
    assert [x["event"] for x in r["events"]] == ["unconfirmed"]


@pytest.mark.parametrize("before,priced", [(None, "Q"), ("HEALTHY", "Q"), ("P", "Q"), ("Q", "Q"), ("D", "D")])
def test_priced_as_his_previous_tag_healthy_or_p_become_q(before, priced):
    prev = {"rostered": {} if before is None else {P: before}, "free_agents": {}}
    assert _judge({P: "O"}, prev)["unconfirmed"][P]["priced_as"] == priced


def test_a_not_previous_o():
    """(a): an O already O at the previous run is a real O, as today."""
    assert _judge({P: "O"}, _rec("O"))["unconfirmed"] == {}


def test_b_no_game_the_night_before():
    assert _judge({P: "O"}, _rec("Q"), days=[date(2026, 11, 30), DAY])["unconfirmed"] == {}


def test_c_he_played_it_or_the_logs_cannot_say():
    assert _judge({P: "O"}, _rec("Q"), played={SCRATCH: True})["unconfirmed"] == {}
    assert _judge({P: "O"}, _rec("Q"), played={})["unconfirmed"] == {}       # unknown: today's behaviour


def test_d_a_fresh_o_at_a_daytime_run_stands():
    assert _judge({P: "O"}, _rec("Q"), now=MORNING)["unconfirmed"] == {}


def test_no_previous_record_at_all_is_todays_behaviour():
    assert _judge({P: "O"}, None)["unconfirmed"] == {}


def test_a_report_out_or_an_entry_at_the_same_run_confirms_at_once():
    for kw, how in (({"report": {P}}, "report"), ({"entry": {P}}, "entry")):
        r = _judge({P: "O"}, _rec("Q"), **kw)
        assert r["unconfirmed"] == {} and r["events"][0]["event"] == "confirmed at once"
        assert r["events"][0]["how"] == how


UNC = {P: {"since": "2026-12-03T00:05:00-08:00", "scratch": "2026-12-02", "priced_as": "Q",
           "previous": "Q", "yahoo": "O"}}


def test_a_later_run_still_showing_o_confirms_nothing():
    r = _judge({P: "O"}, _rec("O", UNC), now=MORNING)
    assert r["unconfirmed"][P]["since"] == UNC[P]["since"] and r["events"] == []
    r = _judge({P: "O"}, _rec("O", UNC), now=datetime(2026, 12, 4, 0, 5, tzinfo=PT), today=date(2026, 12, 4))
    assert P in r["unconfirmed"]                                  # a second overnight O: still held


def test_confirmed_by_the_nba_report():
    r = _judge({P: "O"}, _rec("O", UNC), now=MORNING, report={P})
    assert r["unconfirmed"] == {} and r["confirmed"] == {}         # re-anchored at the run, as today
    assert r["events"][0] == {"player": P, "event": "confirmed", "how": "report", "since": UNC[P]["since"],
                              "scratch": "2026-12-02", "priced_as": "Q"}


def test_confirmed_by_nicks_entry():
    r = _judge({P: "O"}, _rec("O", UNC), now=MORNING, entry={P})
    assert r["unconfirmed"] == {} and r["events"][0]["how"] == "entry"


def test_confirmed_by_his_missed_next_game_anchored_at_it():
    nxt = date(2026, 12, 4)
    r = _judge({P: "O"}, _rec("O", UNC), now=datetime(2026, 12, 5, 0, 5, tzinfo=PT), today=date(2026, 12, 5),
               played={SCRATCH: False, nxt: False})
    assert r["unconfirmed"] == {}
    assert r["confirmed"][P]["anchor"] == "2026-12-04" and r["confirmed"][P]["how"] == "missed game"
    # and the anchor is kept while he stays O (the line may price it at a later run)
    r2 = _judge({P: "O"}, _rec("O", None, r["confirmed"]), now=datetime(2026, 12, 5, 8, 30, tzinfo=PT),
                today=date(2026, 12, 5))
    assert r2["confirmed"][P]["anchor"] == "2026-12-04"
    assert _judge({P: "Q"}, _rec("O", None, r["confirmed"]))["confirmed"] == {}   # dropped once off O


def test_he_played_his_next_game_and_yahoo_still_says_o_stays_unconfirmed():
    r = _judge({P: "O"}, _rec("O", UNC), now=datetime(2026, 12, 5, 0, 5, tzinfo=PT), today=date(2026, 12, 5),
               played={SCRATCH: False, date(2026, 12, 4): True})
    assert P in r["unconfirmed"]


def test_the_tag_moving_off_o_clears_it():
    r = _judge({P: "Q"}, _rec("O", UNC), now=MORNING)
    assert r["unconfirmed"] == {} and r["events"][0]["event"] == "cleared" and r["events"][0]["tag"] == "Q"


# ---------------------------------------------------------------- the Tags carry it

def _tags_unc():
    t = Tags({P: "O", "B1": "Q"}, {"Free Guy": "O"})
    t.hold_unconfirmed(UNC, {})
    return t


def test_tags_price_the_effective_tag_and_record_yahoos_own():
    t = _tags_unc()
    assert t[P] == "Q" and dict(t)[P] == "Q" and t.raw()[P] == "O"
    blob = t.to_json()
    assert blob["rostered"][P] == "O" and blob["unconfirmed_o"][P]["priced_as"] == "Q"
    back = Tags.from_json(blob)
    assert back[P] == "Q" and back.unconfirmed_o[P]["scratch"] == "2026-12-02"
    assert back.to_json() == blob                                  # a round trip changes nothing
    assert "unconfirmed_o" not in Tags({P: "O"}, {}).to_json()      # absent when empty: old records read the same


def test_an_entry_on_a_tag_that_is_not_o_raises():
    with pytest.raises(uo.UnconfirmedOError):
        Tags({P: "Q"}, {}, unconfirmed_o=UNC)
    with pytest.raises(uo.UnconfirmedOError):
        Tags({"Someone Else": "O"}, {}, unconfirmed_o=UNC)


def test_a_free_agents_unconfirmed_o_rides_the_same_way():
    t = Tags({}, {P: "O"}, unconfirmed_o=UNC)
    assert t.free_agents[P] == "Q" and t.to_json()["free_agents"][P] == "O"


def test_holding_again_replaces_the_entries():
    t = _tags_unc()
    t.hold_unconfirmed({}, {})
    assert t[P] == "O" and t.unconfirmed_o == {}


# ---------------------------------------------------------------- the persistence, across runs

def test_persists_across_runs_through_the_tag_record(tmp_path):
    """12:05 AM sets it; the 8:30 AM run reads it from the record (Yahoo still O);
    the next night's run confirms on the missed game; then Yahoo moves to Q."""
    from modules import tag_records
    base = tmp_path

    def run(raw, when, played, report=()):
        t = Tags({P: raw}, {"Free Guy": "HEALTHY"})
        rows = tag_records.read(base)
        prev = tag_records.latest(base)["tags"] if rows else None
        res = uo.judge({**dict(t.free_agents), **t.raw()}, prev, now=when, today=when.date(),
                       team_days=lambda n: GAMES if n == P else [],
                       played=lambda n, d: played.get(d) if n == P else None,
                       report_out=lambda n: n in report, has_entry=lambda n: False)
        t.hold_unconfirmed(res["unconfirmed"], res["confirmed"])
        tag_records.append(base, t, run_id=f"r{len(rows)}", mode="test", week=7, now=when)
        return t, res

    run("Q", datetime(2026, 12, 2, 15, 30, tzinfo=PT), {})                     # the afternoon: Q
    t, _ = run("O", NIGHT, {SCRATCH: False})
    assert t[P] == "Q" and P in tag_records.unconfirmed(tag_records.latest(base))
    t, _ = run("O", MORNING, {SCRATCH: False})
    assert t[P] == "Q"
    t, res = run("O", datetime(2026, 12, 5, 0, 5, tzinfo=PT), {SCRATCH: False, date(2026, 12, 4): False})
    assert t[P] == "O" and res["confirmed"][P]["anchor"] == "2026-12-04"
    assert uo.anchor_at(tag_records.as_tags(tag_records.latest(base))) == {P: date(2026, 12, 4)}
    t, res = run("Q", datetime(2026, 12, 5, 8, 30, tzinfo=PT), {})
    assert t[P] == "Q" and t.unconfirmed_o == {} and t.o_confirmed == {}


def test_hub_tags_and_free_agent_tags_read_the_effective_tag():
    from modules import tag_records
    from modules.hub_state import free_agent_tags
    row = {"run_id": "x", "tags": _tags_unc().to_json()}
    assert tag_records.hub_tags(row, [P, "B1"])[P] == "Q"
    assert P in tag_records.unconfirmed(row)
    assert free_agent_tags(row, ["Free Guy", P]) == {"Free Guy": "O", P: "Q"}
    assert tag_records.unconfirmed({"tags": {"rostered": {}}}) == {}        # a record from before TO1


# ---------------------------------------------------------------- the line

def test_reconcile_anchor_at_only_on_a_change_to_o():
    prev = {P: {"tag": "Q", "anchor": "2026-11-30"}}
    a, ev, _ = ws.reconcile_tags(prev, {P: "O"}, DAY + timedelta(days=2), date(2026, 11, 30),
                                 anchor_at={P: date(2026, 12, 4)})
    assert a[P] == date(2026, 12, 4) and "confirmed by his missed game" in ev[0]["event"]
    a, ev, _ = ws.reconcile_tags(prev, {P: "O"}, DAY + timedelta(days=2), date(2026, 11, 30))
    assert a[P] == DAY + timedelta(days=2)                                    # without: as today
    a, _, _ = ws.reconcile_tags({P: {"tag": "O", "anchor": "2026-12-01"}}, {P: "O"}, DAY + timedelta(days=2),
                                date(2026, 11, 30), anchor_at={P: date(2026, 12, 4)})
    assert a[P] == date(2026, 12, 1)                                          # unchanged O keeps its anchor
    a, _, _ = ws.reconcile_tags(None, {P: "O"}, date(2026, 11, 30), date(2026, 11, 30),
                                anchor_at={P: date(2026, 11, 29)})
    assert a[P] == date(2026, 11, 30)                                         # the week's baseline, as every tag
    a, _, _ = ws.reconcile_tags(prev, {P: "Q"}, DAY, date(2026, 11, 30))
    assert a[P] == date(2026, 11, 30)                                         # the unconfirmed O's Q: its own anchor


def test_the_line_prices_an_unconfirmed_o_draw_for_draw_as_his_q():
    """The live line on the effective tag is the line on a plain Q (same anchors,
    same draws); the raw O prices differently; everyone else is untouched."""
    import test_live_lines as L
    name = "Nikola Jokić"
    data, week = L._data(through=L.D[3])
    teams = L._teams()
    st = ws.week_state(data, 2, L.D[3], teams)
    unc = {name: dict(UNC[P])}
    t = Tags({name: "O", "B1": "Q"}, {}, unconfirmed_o=unc)
    anchors = {name: L.D[3], "B1": L.MON}            # a fresh chain at the run: O and Q differ
    a = sb.simulate_week_remainder(data, teams, week, st, L.SEED, 1000, t, anchors)
    b = sb.simulate_week_remainder(data, teams, week, st, L.SEED, 1000, {name: "Q", "B1": "Q"}, anchors)
    c = sb.simulate_week_remainder(data, teams, week, st, L.SEED, 1000, {name: "O", "B1": "Q"}, anchors)
    key = lambda r: [(x.manager_a, x.spread_a, x.win_prob_a, x.over_under) for x in r.lines]
    assert key(a) == key(b)
    assert key(a) != key(c)
    assert a.tag_blocks["B1"].basis == b.tag_blocks["B1"].basis


def test_refresh_prepare_and_the_closing_lines_fresh_tags_price_the_effective_tag(monkeypatch, tmp_path):
    """The closing line prices through prepare(fresh_tags=True) on the record's
    Tags (tag_records.as_tags -> closing_line.align_to_close): the unconfirmed O
    is his Q there too, anchored at the week's start, as every tag is."""
    import importlib, sys
    import test_live_lines as L
    from modules.closing_line import align_to_close
    sys.path.insert(0, str(ROOT / "scripts"))
    rl = importlib.import_module("refresh_lines")
    monkeypatch.setattr(rl, "load_all_team_projections", lambda data: L._teams())
    name = "Nikola Jokić"
    rec = Tags({name: "O"}, {"Free Guy": "HEALTHY"}, unconfirmed_o={name: dict(UNC[P])}).to_json()
    tags, left, joined = align_to_close(Tags.from_json(rec), [n for ps in L.ROSTERS.values() for n, _, _ in ps])
    assert tags[name] == "Q"
    data, _ = L._data(through=L.MON)
    p = rl.prepare(tmp_path, week=2, as_of=L.MON, statuses=tags, dry_run=True, data=data, fresh_tags=True)
    assert p.live[name] == "Q" and p.anchors[name] == L.MON


def test_prepare_passes_a_missed_game_confirmation_to_reconcile(monkeypatch, tmp_path):
    import importlib, sys, json
    import test_live_lines as L
    sys.path.insert(0, str(ROOT / "scripts"))
    rl = importlib.import_module("refresh_lines")
    monkeypatch.setattr(rl, "load_all_team_projections", lambda data: L._teams())
    name = "Nikola Jokić"
    out = tmp_path / "output"
    out.mkdir()
    (out / "live_lines_week2.state.json").write_text(json.dumps(
        {"week": 2, "seed": 5, "as_of": L.MON.isoformat(),
         "tags": {name: {"tag": "Q", "anchor": L.MON.isoformat()}}}), encoding="utf-8")
    t = Tags({name: "O"}, {"Free Guy": "HEALTHY"},
             o_confirmed={name: {"how": "missed game", "anchor": L.D[1].isoformat(), "on": "x", "yahoo": "O"}})
    data, _ = L._data(through=L.D[3])
    p = rl.prepare(tmp_path, week=2, as_of=L.D[3], statuses=t, dry_run=True, data=data)
    assert p.anchors[name] == L.D[1] and "missed game" in p.events[0]["event"]


# ---------------------------------------------------------------- the logs

def test_log_played_reads_the_same_dnp_signal_as_observed():
    import test_live_lines as L
    data, _ = L._data(through=L.D[3], points={("Nikola Jokić", L.D[1]): 0.0})
    assert ws.log_played(data, "Nikola Jokic", L.D[1]) is False          # accent-stripped spelling too
    assert ws.log_played(data, "Nikola Jokić", L.MON) is True
    assert ws.log_played(data, "Nikola Jokić", L.D[2]) is None           # BOS had no game
    st = ws.week_state(data, 2, L.D[3], L._teams())
    assert st.observed["Nikola Jokić"][L.D[1]] is False


# ---------------------------------------------------------------- one definition, every consumer

def _src(path):
    return (ROOT / path).read_text(encoding="utf-8")


def test_only_tags_apply_the_effective_tag():
    hits = [p.relative_to(ROOT).as_posix() for p in list((ROOT / "modules").rglob("*.py")) + list((ROOT / "scripts").glob("*.py"))
            if "effective_tag(" in p.read_text(encoding="utf-8")]
    assert sorted(hits) == ["modules/fetch_injury_statuses.py", "modules/unconfirmed_o.py"]


def test_every_consumer_reads_the_tags_through_the_one_path():
    nightly = _src("modules/nightly.py")
    # every tag record the nightly writes is judged first
    for m in re.finditer(r"tag_records\.append\(self\.base, tags", nightly):
        before = nightly[max(0, m.start() - 400):m.start()]
        assert "self._unconfirmed_o(tags)" in before
    # the line, the season pass, Advice: ctx["tags"] (judged) or the record through as_tags/hub_tags
    assert 'statuses=self.ctx["tags"]' in nightly
    assert "anchor_at=confirmed_at" in _src("scripts/refresh_lines.py")
    assert "tag_records.as_tags(row)" in _src("modules/closing_line.py")
    adv = _src("modules/advice_live.py")
    assert "tag_records.as_tags(tag_row)" in adv and "tag_records.hub_tags(tag_row" in adv
    assert "tag_records.hub_tags(tag_row" in _src("modules/gm_context.py")       # gm_price's tags
    hub = _src("modules/hub_state.py")
    assert "tag_records.hub_tags(tag_row" in hub and "as_tags(tag_row)" in hub
    assert "dict(as_tags(row))" in _src("modules/tag_records.py")
    # a fresh Yahoo fetch that prices is judged against the latest record
    for f in ("scripts/refresh_lines.py", "scripts/generate_stats_report.py", "modules/advice_runner.py"):
        assert "carry_latest(" in _src(f), f


# ---------------------------------------------------------------- the page

def test_the_hub_shows_o_question_with_its_line():
    import test_hub_v2 as H
    from modules.hub_v2 import fonts, publish_check as PC
    p4 = H._synth_payload_4b()
    m = H.MGRS[0]
    pl = p4["rosters"][m]["players"][1]
    pl["tags"] = [{"text": uo.MARK, "kind": "q"}, {"text": uo.TIP_TEXT, "kind": "note"}]
    import hub_v2_market_fixture as MF, hub_v2_league_fixture as LF, hub_v2_sched_fixture as SF
    import hub_v2_tstats_fixture as TF, hub_v2_box_fixture as BF, hub_v2_preview_fixture as PF
    import hub_v2_pcard_fixture as CF
    p = CF.add_card_sched(PF.add_previews(BF.add_box(TF.add_tstats(SF.add_sched(LF.add_league(MF.add_market(
        H.add_synth_teams(H.add_synth_players(p4)))))))))
    html = H._render(p)
    txt = H.visible_text(html)
    assert f'lh-status--q">{uo.MARK}<' in html
    assert uo.TIP_TEXT in txt
    assert fonts.audit({"page": html})["uncovered"] == []
    assert PC.champion_audit({"page": html}) == [] and PC.rule_audit({"page": html}) == []
    assert PC.money_audit({"page": html}) == []
