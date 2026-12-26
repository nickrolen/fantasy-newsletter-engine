"""HC1 phase 2 (claude/HANDOFF_HC1_PHASE2_2026-12-01.md; Nick, 11-30: "your
proposals", claude/HC1_DECISIONS_2026-11-30.md): the hub copy cuts.

On the synthetic league published as the tap sweep publishes it (every
screen, segment, lazy screen, History and Awards part, card and Compare):
  - every deleted or shortened standing text is gone from every piece;
  - the eight new InfoTips (M1, T7, T13, K2, L15, L16, L19, L31) are drawn
    beside their headings in the page's own InfoTip pattern (a button that
    opens its popover by aria-controls, its title and words inside), and the
    page's script opens any such button;
  - the publish check still passes (champion and title words, rule numbers,
    the Money language rule, the fonts).
The words each cut removed that are "for us" are in claude/HUB_NOTES_REFERENCE.md."""

import html as _html
import re
import sys

import pytest

import league_state                                    # noqa: F401
import test_hub_v2 as T2
from modules.hub_v2 import infotips, page, publish_check as pc

# the old standing text, row by row (claude/HC1_INVENTORY_2026-11-30.md): a
# phrase that only the removed text had
DELETED = {
    "X3": "Then they lock until the 12:01 AM update",
    "X5": "Lines priced by the previous engine version",
    "H1": "on each matchup's Win % chart",
    "H2": "and now; every line on one scale",
    "H7": "Five minutes before tonight's last game starts",
    "M1": "Shaded by rank within each week",
    "M2": "the favourite by the spread, against the final scores",
    "M3": "Tap a matchup for its box score and charts",
    "M4": "Simulation run ",
    "M5": "Startable games: the same numbers as Team",
    "M6": "From the title-odds simulation",
    "M12": "of 10 lineup spots (0",
    "M14": "priced once after Monday's window",
    "M15": "the engine's run history starts in week",
    "T2": "Detailed picks a group of columns",
    "T3": "when there is none:",
    "T4": "against the best free agent in his place (",
    "T5": "Title \u0394 prices a point at this week's stakes",
    "T6": "Floor, Ceil, Boom % and Bust % show from",
    "T7": "Startable: games the team can actually start",
    "T8": "who sits and who is out",
    "T9": "are the ones a pickup can still fill",
    "T10": "Claims made now are applied in",
    "T12": "Not advice: what a pickup is worth",
    "T13": "a back-to-back's second night) \u00b7 IL",
    "T14": "his injury entry and tags applied",
    "T16": "Rank is his place on the team by keep chance; the top",
    "T18": "Every tile opens its chip",
    "T19": "have standings only (no logs)",
    "T20": "(a seat was open)",
    "T21": "how banged up the roster was, not what it cost",
    "T22": "by the stat's own direction (fewest",
    "P1": "Every player the hub has a card for",
    "P1b": "Open any player and tap Compare",
    "P3": "it appears once a published rating is at least",
    "P4": "he has no rating on this run",
    "P7": "Nothing here is a verdict",
    "K2": "so a late range can surface players",
    "K3": "Tap a game count for the days",
    "K7": "can go straight into an IL slot",
    "K10": "(who plays and fits a seat)",
    "K12": "within the noise of standing pat",
    "K13": "Priced in the nightly",
    "K13b": "after the nightly run",
    "K20": "Yahoo logs no IL slot changes",
    "L1": "the chance of finishing first in weeks",
    "L1b": "Streaks count every week",
    "L3": "Every pricing run since the history began",
    "L4": "then the projected finish",
    "L6": "banked overnight",
    "L8": "simulated seasons. Nothing is re-priced",
    "L10": "From 2,000 simulated seasons",
    "L11": "not a forecast of any one",
    "L13": "The champion is the League Champion",
    "L14": "The record book (config/",
    "L15": "Scope: every season with records",
    "L16": "count for the manager the player won them for",
    "L17": "Postseason = the bracket and the third-place series",
    "L18": "(data/historical/AWARDS_PAST.json)",
    "L19": "OVR then = his OVR on the season's opening day",
    "L20": "(data/historical/all_trades.json)",
    "L21": "the league reversed",
    "L23": "no earlier week has odds (they began",
    "L24": "Each race chart draws today's top 5",
    "L25": "Not eligible:",
    "L28": "so totals are not like for like",
    "L29": "(H56",
    "L29b": "drop not paired (the daily rosters show",
    "L29c": "no earlier season to measure against",
    "L31": "among rostered players (the newsletter's pick)",
    "G2": "from Yahoo, this season live through week",
    "G5": "This season's bar is faint",
    "G6": "his started games over every daily slot",
    "G7": "the awards' own count",
    "G8": "(Yahoo's final standings and brackets); no weekly",
    "G9": "so this won't sum to his career record",
    "G10": "Runs count every meeting in a row",
    "G12": "the record book's franchise player",
    "G13": "From each finished season's five best pickups",
    "G15": "Draft of the year's measure",
    "G16": "picks estimated; his side's minus",
    "G17": "Ages on February 1",
    "G18": "League Championships: first in the regular season; Playoff titles: the bracket",
    "G19": "low marks and the closest game are not counted",
    "G20": "everyone but the winner paid in full",
}

# the eight new InfoTips and where each is drawn (the heading it sits beside)
NEW_TIPS = {"games_grid": "Games grid", "startable": "Week ", "players_by_day": "Who plays when",   # R2b
            "best_available": "Best available", "alltime": "All-time standings", "trophy_case": "Trophy case",
            "draft": " draft", "potw": "Player of the Week"}


@pytest.fixture(scope="module")
def shown(tmp_path_factory):
    """The tap sweep's synthetic publish (tests/test_5c_page.py), through the
    publish check with every piece it read."""
    from test_hub_v2_players import synth_cards
    import hub_v2_market_fixture as MF
    import hub_ag3a_fixture as AG3A
    tmp = tmp_path_factory.mktemp("hc1")
    base = tmp / "base"
    base.mkdir()
    import json
    e = T2._archive(base)                             # a real archived issue: every link to the made-up one points at it
    p = T2.synth_payload()
    adv = AG3A.advice()
    MF.add_market(p, advice=adv)
    AG3A.advice_view(p, adv)
    p = json.loads(json.dumps(p).replace("week08-aaaaaaaaaaaa.enc", e["enc"]))
    rep = pc.check(base, p, synth_cards(p), base / "_to_delete" / "hc1" / "publish", now=T2.GEN, pictures=[],
                   terms=T2.TERMS, echo=lambda *a, **k: None, keep_shown=True)
    return rep


def _standing(h: str) -> str:
    """What a manager sees without a tap: the piece's text, without its
    InfoTip popovers, its attributes and its data blocks (the moved words
    live in the InfoTips now, by design)."""
    h = re.sub(r"<(script|style)\b[^>]*>.*?</\1>", " ", h, flags=re.S | re.I)
    h = re.sub(r'<span class="lh-info__pop"[^>]*>.*?</span>', " ", h, flags=re.S)
    return " ".join(_html.unescape(re.sub(r"<[^>]*>", " ", h)).split())


@pytest.mark.slow
def test_the_publish_check_passes_on_the_synthetic_hub(shown):
    assert shown["ok"], shown["problems"]          # champion/title words, rule numbers, Money, fonts: all in "ok"


@pytest.mark.slow
def test_every_deleted_string_is_gone_from_every_screen(shown):
    pieces = {k: _standing(h) for k, h in shown["shown"].items()}
    assert len(pieces) > 50                                   # the page, lazy screens, parts, cards
    left = [(row, s, where) for row, s in DELETED.items() for where, t in pieces.items() if s in t]
    assert not left, left[:20]


@pytest.mark.slow
def test_every_new_infotip_is_drawn_and_opens(shown):
    allh = "".join(shown["shown"].values())
    script = page.script()
    # the page's one InfoTip handler: a button directly inside .lh-info opens the element its aria-controls names
    assert "closest('.lh-info > button')" in script and "getElementById(t.getAttribute('aria-controls'))" in script
    for key, heading in NEW_TIPS.items():
        title, body = infotips.tip(key)
        rx = (r'<span class="lh-info">(?:<span class="lh-meta[^"]*">[^<]*</span>)?<button type="button" '
              r'aria-expanded="false" aria-controls="([^"]+)" aria-label="What ' + re.escape(_html.escape(title, quote=True))
              + r' means">')
        found = re.findall(rx, allh)
        assert found, key
        for pid in found:
            pop = re.search(r'<span class="lh-info__pop" id="' + re.escape(pid) + r'" role="note" hidden><b>(.*?)</b>(.*?)</span>',
                            allh)
            assert pop and _html.unescape(pop.group(1)) == title and _html.unescape(pop.group(2)) == body, key
            assert allh.count(f'id="{pid}"') == 1, (key, pid)                     # one popover per id
        i = allh.index(f'aria-label="What {_html.escape(title, quote=True)} means"')
        assert heading in _html.unescape(re.sub(r"<[^>]*>", " ", allh[max(0, i - 900):i])), key


def test_the_moved_words_are_in_their_infotips():
    """The approved moves (rows H1, M5, T4-T6, T16, L1, L3, L24, P1): each
    InfoTip or column definition now carries the words that left the page."""
    t = lambda k: infotips.tip(k)[1]
    assert "from the run before last night's first game" in t("nightly")              # H1 (it already had it)
    assert "Light day: 4 or fewer" in t("next_week")                                   # M5 (it already had it)
    col = infotips.column
    import modules.hub_v2.worth                                                        # noqa: F401  VTY2: its words
    assert "against the best free agent" in col("roster", "tv")[1]            # T4 (VTY2: Value to you)
    assert "League Champion through Week 15" in col("roster", "tdelta")[1]             # T5 (VTY2: each week's own race)
    assert all("Shows from 10 games." in col("roster", k)[1] for k in ("floor", "ceil", "boom", "bust"))   # T6
    assert "Rank: his place on the team by keep chance." in t("keep")                  # T16
    assert "Standings by winning percentage" in t("title_odds") and "Markers:" in t("title_odds")   # L1, L3
    assert t("players").startswith("Every rostered player, and the free agents the hub names.")   # P1


def test_new_text_uses_no_new_character():
    """The new and moved words draw only characters the hub's fonts already
    keep (AG3a's coverage check): no x sign, no new arrow."""
    from modules.hub_v2 import fonts
    words = "".join(infotips.tip(k)[0] + infotips.tip(k)[1] for k in list(NEW_TIPS) + ["players"])
    words += "".join(infotips.column("roster", k)[1] for k in ("tv", "tdelta", "boom", "bust"))
    keep = set().union(*fonts.KEEP.values())
    assert {ord(ch) for ch in words} <= keep, sorted(hex(ord(c)) for c in set(words) if ord(c) not in keep)


def test_an_award_the_run_could_not_compute_says_so_in_a_line_and_the_record_keeps_why(tmp_path):
    """L27: the hub says "Not computed on this run."; the reason and the
    command go to the nightly's record (the awards block's not_computed and
    a summary line), never to the page."""
    from modules.hub_v2 import league as L
    from modules import nightly
    why = ("Not computed: config/ROOKIE_SEASONS.json is not up to date for 2026-27: 1 players started this season "
           "are not in it (Q. Rookie). Run python scripts\\build_rookie_seasons.py --update.")
    roy = {"key": "roy", "name": "Rookie of the Year", "info": "x", "excluded": "Not eligible: 1 preseason add.",
           "source": "", "error": why, "odds": None}
    shown = L.hub_race(roy)
    assert shown["error"] == "Not computed on this run." and shown["excluded"] == "" and roy["error"] == why

    class Run:
        base = tmp_path
        ctx: dict = {}
    rec = nightly.Run._awards_record(Run(), {"pending": [], "error": None, "not_computed": {"roy": why}},
                                     published=True)
    assert rec["not_computed"] == {"roy": why}
    assert Run.ctx["awards_lines"] == [f"AWARD NOT COMPUTED (roy): {why}"]


def test_the_races_and_past_rows_read_plainly_on_the_hub():
    """L23-L26, L29: the hub's view of a race and a past season, the engine's own untouched."""
    from modules.hub_v2 import league as L
    mvp = {"key": "mvp", "info": "Most PAR.", "excluded": "Not eligible: 2 under 20 games this season.",
           "source": "", "error": "",
           "odds": {"history": "Odds history: from week 6 on; no earlier week has odds (they began in week 6).",
                    "chart": None}}
    v = L.hub_race(mvp)
    assert v["info"] == "Most PAR. " + L.PAR_TIP and v["excluded"] == "" and v["odds"]["history"] == ""
    none_yet = dict(mvp, odds={"history": "Odds history: none yet. It starts with the first week priced at its end; "
                                          "no earlier week has odds.", "chart": None})
    assert L.hub_race(none_yet)["odds"]["history"].startswith("Odds history: none yet")      # a status: kept
    bust = {"key": "bust", "info": "", "excluded": "", "error": "", "odds": None,
            "source": "Yahoo's preseason projection (config/snapshots/PLAYERLIST_2026-10-13.xlsx, fetched 2026-10-13)"}
    assert L.hub_race(bust)["source"] == "Against Yahoo's preseason projection."
    assert L.plain_none("2018-19", "2018-19 has no draft list (H56: it didn't match the opening rosters)") \
        == "2018-19 has no draft list."
    assert L.plain_none("2017-18", "the first season in the league log: no earlier season to measure against") \
        == "First season on record."
    assert L.plain_sub("added 12-22; drop not paired (the daily rosters show 3 adds and 2 departures that day)") \
        == "added 12-22"
