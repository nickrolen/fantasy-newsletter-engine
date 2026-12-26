"""FO2: the Front office redesign (claude/HANDOFF_FO2_FRONT_OFFICE_REDESIGN_2026-12-03.md;
Nick's decisions: claude/FRONT_OFFICE_REDESIGN_2026-12-03.md). Synthetic (the
made-up league, tests/hub_v2_front_fixture.py). The numbers-equal-their-source
tests stay in tests/test_fo1_front_office.py; this file covers what FO2 adds:
the card order, the pills, the Next move card (Market > Advice's own strings),
the GM link (own team's viewer only), the tiles, the footer row, the ladder,
the text rule, fonts, taps and the parts' sizes. R2a (12-14) moved the cards
into the batch-2 mock's order (Where you stand, Suggested moves, the Trade
Center, ...): these tests follow it; tests/test_r2a_my_team.py covers the rest."""

import html as _html
import json
import re
from datetime import timedelta

import pytest

import hub_v2_front_fixture as FF
import test_hub_v2 as H

from modules.hub_v2 import advice_page, fonts, front_office as fo, page, publish, publish_check as PC, tones, view
from hub_names import plain                            # NB3: a name's color is tests/test_nb3_names.py's


@pytest.fixture(scope="module")
def syn():
    p = FF.add_front(H.synth_payload())
    vm = view.build(p, mode="preview", now=H.GEN + timedelta(hours=2))
    return p, vm, fo.parts_html(vm)


def _model(p, m="Marcus"):
    return p["v2"]["front"]["teams"][m]


def _card(h, key):
    """One card's HTML (its data-fo-card element up to the next card)."""
    i = h.index(f'data-fo-card="{key}"')
    j = h.find("data-fo-card=", i + 10)
    return h[i:] if j < 0 else h[i:j]


# ---------------------------------------------------------------- the order

def test_the_cards_run_in_r2as_order_and_the_suggested_moves_card_holds_the_best_move(syn):
    _p, _vm, parts = syn
    for m, h in parts.items():
        cards = re.findall(r'data-fo-card="(\w+)"', h)
        assert cards == ["stand", "moves", "trade", "chart", "ranks", "weeks", "keepers"]
        assert 'data-fo-card="stand"' in h.split('data-section="front">', 1)[1][:120]   # Where you stand is first
        assert 'data-fo-part="next"' in _card(h, "moves")                      # FO2's Next move, inside it


# ---------------------------------------------------------------- the races (the hero)

def test_the_pills_are_the_old_status_sentences_parts(syn):
    p, _vm, parts = syn
    inp = FF.inputs(p)
    for m in FF.MGRS:
        sp = fo.status_parts(inp, m)
        want = [sp["rank"]] + [x[:1].upper() + x[1:] for x in (sp["gb"], sp["series"]) if x]
        assert [x["t"] for x in _model(p, m)["pills"]] == want
        pills = re.findall(r'<span class="v2-fo-pill[^"]*">([^<]*)</span>', plain(_card(parts[m], "stand")))
        assert [_html.unescape(x) for x in pills] == want
        assert 'class="v2-fo-pill v2-fo-pill--rank">' + sp["rank"] in parts[m]


def test_the_hero_is_league_champion_big_and_playoffs_cup_and_money_tiles_under_it(syn):
    p, _vm, parts = syn
    for m in FF.MGRS:
        rs = {r["key"]: r for r in _model(p, m)["races"]}
        c = _card(parts[m], "stand")
        assert re.search(r'<b class="v2-fo-big"[^>]*>([^<]*)</b>', c).group(1) == rs["title"]["value"]
        assert "League Champion" in c and ">Champion<" not in c                 # never a bare "champion"
        tiles = re.findall(r'<span class="lh-label">([^<]*)</span><span class="lh-kpi__value">([^<]*)</span>', c)
        assert tiles == [("Playoffs", rs["playoff"]["value"]), ("Cup", rs["cup"]["value"]),
                         ("Money", _model(p, m)["money"]["value"])]
        for k in ("title", "playoff", "cup"):                                   # rule A.1: whole percents
            assert re.fullmatch(r"\d+\.\d%|<0\.1%|>99\.9%|—", rs[k]["value"]), rs[k]["value"]      # Nick 12-16: one decimal
            if rs[k]["change"]:
                assert _html.escape(rs[k]["delta"], quote=False) in c
        if rs["cup"]["sub"]:
            assert rs["cup"]["sub"] in c
        tr = _model(p, m)["trend"]
        assert f'points="{tr["spark"]["points"]}"' in c and tr["from"] in c and tr["to"] in c
        assert 'href="#/league/standings"' in c.split("v2-mfoot", 1)[1]          # the footer: League >


def test_no_history_rows_no_trend_and_no_change():
    p = H.synth_payload()
    o = {m: dict(FF.odds(i), by_week=[], change={"title": None, "playoff": None, "cup": None})
         for i, m in enumerate(FF.MGRS)}
    FF.add_front(p, odds=o)
    md = _model(p)
    assert md["trend"] is None and all(r["change"] == "" for r in md["races"])
    vm = view.build(p, mode="preview", now=H.GEN + timedelta(hours=2))
    c = _card(fo.parts_html(vm)["Marcus"], "stand")
    assert "v2-fo-trend" not in c and "v2-fo-delta" not in c and "this week</span>" not in c   # (the tip says "this week")


# ---------------------------------------------------------------- how you rank: the ladder

def test_the_ladder_step_is_read_off_team_stats_rank_text():
    assert [fo._ladder_pos(t, 4) for t in ("1st", "T-1st", "2nd", "T-3rd", "4th")] == [1, 1, 2, 3, 4]
    assert [fo._ladder_pos(t, 4) for t in ("most", "2nd most", "T-2nd most", "3rd most", "least")] == [1, 2, 2, 3, 4]
    assert fo._ladder_pos("", 4) is None
    for bad in ("5th", "top", "1st place"):
        with pytest.raises(fo.FrontOfficeError):
            fo._ladder_pos(bad, 4)


def test_each_rank_is_one_badge_in_team_stats_tone(syn):
    """R2a (rule A.8): one rank badge, green for 1st and red for 4th (Team > Stats' tones); the ladder went
    (the badge says the same)."""
    p, _vm, parts = syn
    for m in FF.MGRS:
        c = _card(parts[m], "ranks")
        rows = _model(p, m)["ranks"]["rows"]
        assert "v2-fo-ladder" not in c
        for r in rows:
            badge = re.search(r'<span class="v2-ts-rk([^"]*)"[^>]*>' + re.escape(r["rank"]) + "</span>",
                              c[c.index(_html.escape(r["label"], quote=False)):])
            assert badge and badge.group(1) == (" v2-ts-rk--" + r["tone"] if r["tone"] else "")
            if r["rank"] in ("1st", "4th"):
                assert r["tone"] == {"1st": "top", "4th": "bot"}[r["rank"]]
        assert "How you rank" in c and ">of 4<" in c


# ---------------------------------------------------------------- the Next move card

def test_next_move_is_balanceds_first_move_as_market_advice_prints_it(syn):
    p, _vm, parts = syn
    adv = p["v2"]["market"]["advice"]["teams"]
    tv = adv["Marcus"]
    r = tv["panes"]["balanced"]["rows"][0]
    nx = _model(p)["next"]
    assert nx["move"] == tv["moves"][r["id"]]["head"]                   # the move card's own head ("· joins Mon 12-14")
    assert "joins" in nx["move"]                                         # the synthetic Balanced move is a chat move
    assert (nx["value"], nx["label"]) == (r["value"], r["label"])
    assert nx["meta"] == f'{tv["head"]["adds"]} · {tv["head"]["window"]}'
    assert nx["stop"] == "" and nx["href"] == "#/market/advice/Marcus/balanced"
    c = _card(parts["Marcus"], "moves")
    assert 'data-fo-part="next" href="#/market/advice/Marcus/balanced"' in c
    for x in (nx["move"], nx["value"], nx["label"], nx["meta"], "Best move"):
        assert _html.escape(x, quote=False) in c


def test_next_move_without_a_move_says_what_advice_says(syn):
    p, _vm, parts = syn
    adv = p["v2"]["market"]["advice"]["teams"]
    for m in ("Tyler", "Dana", "Jordan"):                                # standing pat, within the noise, no adds
        stop = adv[m]["panes"]["balanced"]["stop"]
        nx = _model(p, m)["next"]
        assert stop and nx["stop"] == stop and nx["move"] == ""
        assert nx["meta"] == f'{adv[m]["head"]["adds"]} · {adv[m]["head"]["window"]}'
        assert _html.escape(stop, quote=False) in _card(parts[m], "moves")


def test_next_move_after_the_window_closed_and_when_advice_failed():
    p = H.synth_payload()
    tv = p["v2"]["market"]["advice"]["teams"]["Marcus"]
    tv["panes"]["balanced"] = dict(tv["panes"]["balanced"], rows=[], stop=advice_page.CLOSED_TEXT)
    tv["head"] = dict(tv["head"], window="Window closed · next window Mon 12-14")
    FF.add_front(p)
    nx = _model(p)["next"]
    assert nx["stop"] == advice_page.CLOSED_TEXT and nx["meta"].endswith("Window closed · next window Mon 12-14")
    p2 = H.synth_payload()
    p2["v2"]["market"]["advice"] = dict(p2["v2"]["market"]["advice"], error="Advice could not be updated.")
    FF.add_front(p2)
    assert _model(p2)["next"]["stop"] == "Advice could not be updated." and _model(p2)["next"]["meta"] == ""
    p3 = H.synth_payload()
    del p3["v2"]["market"]["advice"]["teams"]["Marcus"]
    FF.add_front(p3)
    assert _model(p3)["next"]["stop"] == "Advice isn’t in this build."


def test_a_balanced_row_without_its_move_card_raises():
    p = H.synth_payload()
    tv = p["v2"]["market"]["advice"]["teams"]["Marcus"]
    tv["moves"].pop(tv["panes"]["balanced"]["rows"][0]["id"])
    with pytest.raises(fo.FrontOfficeError, match="no move card"):
        fo.compose(FF.inputs(p))


# ---------------------------------------------------------------- Moves & Advice, the GM link

def test_suggested_moves_is_one_card_chips_the_best_move_then_the_other_goals(syn):
    p, _vm, parts = syn
    for m in FF.MGRS:
        c = _card(parts[m], "moves")
        mv, ad = _model(p, m)["moves"], _model(p, m)["advice"]
        for x in mv["chips"]:
            assert _html.escape(x, quote=False) in c
        others = [r for r in ad["rows"] if r["goal"] != "Balanced"]
        assert len(re.findall(r'class="v2-fo-adv v2-tap"', c)) == len(others)
        assert c.index("v2-fo-chips") < c.index('data-fo-part="next"')
        if others:
            assert c.index('data-fo-part="next"') < c.index("v2-fo-adv")
        assert "Suggested moves" in c and "Moves &amp; Advice" not in c
        assert f'href="#/market/advice/{m}"' in c.split("v2-mfoot", 1)[1]        # the footer: Advice >


def test_the_gm_link_is_in_every_part_and_shown_only_for_its_own_manager(syn):
    _p, vm, parts = syn
    for m, h in parts.items():
        css = re.search(r"<style>(.*?)</style>", h, re.S).group(1)
        body = h.split("</style>", 1)[1]
        links = re.findall(r'<a class="v2-fo-ask v2-tap" data-m="([^"]+)" href="([^"]+)">', body)
        assert links == [(m, vm["gm_url"])]
        assert "Price another move with your GM" in _card(h, "moves")
        assert re.search(r"\.v2-fo-ask\{display:none;", css)                      # hidden by default (no pick)
        shows = re.findall(r'#hub\[data-viewer="([^"]+)"\] \.v2-fo-ask\[data-m="([^"]+)"\]\{display:flex\}', css)
        assert shows == [(m, m)]                                                    # his own pick only
        assert css.count(".v2-fo-ask[") == 1                     # (R2a: the ideas' GM links have their own rules)
        # another pick: no rule in ANY part shows this team's link (each rule needs data-m to match its viewer)
        for o, oh in parts.items():
            rules = re.findall(r'#hub\[data-viewer="([^"]+)"\] \.v2-fo-ask\[data-m="([^"]+)"\]', oh)
            assert all(v == dm == o for v, dm in rules)


def test_viewer_css_refuses_a_name_it_cannot_quote():
    assert fo.viewer_css("Nick") == '#hub[data-viewer="Nick"] .v2-fo-ask[data-m="Nick"]{display:flex}'
    for bad in ('a"b', "x]{}", ""):
        with pytest.raises(fo.FrontOfficeError):
            fo.viewer_css(bad)


# ---------------------------------------------------------------- next 3 weeks: tiles

def test_the_tiles_are_the_grids_numbers(syn):
    p, _vm, parts = syn
    for i, m in enumerate(FF.MGRS):
        c = _card(parts[m], "weeks")
        tiles = c.split('<div class="v2-fo-tile">')[1:]
        weeks = _model(p, m)["weeks"]
        assert len(tiles) == len(weeks) == 3
        for t, w, g in zip(tiles, weeks, FF.grid(i)):
            assert w["starts"] == fo._rng(g["starts"])
            assert re.search(r'<b class="v2-fo-tn[^"]*"[^>]*>' + re.escape(w["starts"]), t)
            assert f'{w["light"]} light' in t and f'{w["over"]} overflow' in t and f'{w["empty_n"]} empty' in t
            assert w["light"] == str(g["light_days"]) and w["over"] == str(g["over_days"])
            assert w["empty_n"] == str(sum(g["empty_seats"].values()))
            assert ">+N<" in t                                                 # the starts grids' overflow mark
            assert _html.escape(w["label"], quote=False) in t
        assert tones.LEGEND in _html.unescape(c)                                # S7's legend, once
        assert "Wk 7 · rest" in _html.unescape(c)


def test_a_three_digit_week_shrinks_rather_than_wraps():
    p = H.synth_payload()
    g = {m: FF.grid(i) for i, m in enumerate(FF.MGRS)}
    for i, m in enumerate(FF.MGRS):
        g[m][0]["starts"] = [118 + i, 123 + i]
    FF.add_front(p, grid=g)
    vm = view.build(p, mode="preview", now=H.GEN + timedelta(hours=2))
    assert _model(p)["weeks"][0]["long"] and not _model(p)["weeks"][1]["long"]
    c = _card(fo.parts_html(vm)["Marcus"], "weeks")
    assert re.search(r'<b class="v2-fo-tn v2-fo-tn--sm[^"]*"[^>]*>118–123', c)
    assert re.search(r"\.v2-fo-tn\{[^}]*white-space:nowrap", fo.CSS)


# ---------------------------------------------------------------- the footer rows

def test_trades_fold_into_the_trade_centers_footnote_linking_history(syn):
    """R2a: FO2's footer row is the Trade Center's footnote (Nick 12-13: "trade history as a sidenote at the
    bottom is a-ok")."""
    p, _vm, parts = syn
    for m in FF.MGRS:
        c = _card(parts[m], "trade")
        foot = c[c.index('data-fo-card-part="history"'):]
        tr = _model(p, m)["trades"]
        text = re.sub(r"\s+", " ", PC.visible_text(foot[foot.index(">") + 1:])).strip()
        assert text.startswith(f"Trades · {tr['line']} · last one {tr['last']}")
        assert 'href="#/league/history/trades"' in foot
    p2 = H.synth_payload()
    FF.add_front(p2, trades={m: {"count": 0, "partners": {}, "recent": [], "source": "x"} for m in FF.MGRS})
    assert _model(p2)["trades"]["line"] == "" and _model(p2)["trades"]["last"] == ""
    vm2 = view.build(p2, mode="preview", now=H.GEN + timedelta(hours=2))
    c = _card(fo.parts_html(vm2)["Marcus"], "trade")
    assert "Trades · No trades in this league yet." in re.sub(r"\s+", " ", PC.visible_text(c))


# ---------------------------------------------------------------- the text rule, fonts, taps, sizes

def _strings(x, key=""):
    """Every string the part prints from the model (not hrefs, arias, sparks, keys)."""
    skip = {"href", "aria", "spark", "key", "k", "card", "dir", "tone", "h", "w", "m",
            "ask", "request"}                    # R2a: an idea's GM text (a link's), and G2's card (V3's own test)
    if isinstance(x, dict):
        for k, v in x.items():
            if k not in skip:
                yield from _strings(v, k)
    elif isinstance(x, list):
        for v in x:
            yield from _strings(v, key)
    elif isinstance(x, str):
        yield key, x


def test_no_standing_line_over_about_ninety_characters(syn):
    """Brief s.3: labels, numbers, one-line notes. Advice's own verbatim lines
    (a goal's stop line, shown as Market > Advice prints it) and S7's legend
    (Nick's wording, once a screen) are the two exceptions, and are named."""
    p, _vm, parts = syn
    adv = p["v2"]["market"]["advice"]["teams"]
    for m in FF.MGRS:
        advice_lines = {pn.get("stop") for pn in adv[m]["panes"].values()}
        for key, s in _strings(_model(p, m)):
            if key == "stop" and s in advice_lines:
                continue
            assert len(s) <= 90, (m, key, s)
        shown = re.sub(r"\s+", " ", PC.visible_text(parts[m]))
        assert tones.LEGEND in _html.unescape(parts[m])                    # R2a: in Next 3 weeks' tip (rule A.6)
        for x in ("Price another move with your GM", "Best move", "Suggested moves", "Where you stand",
                  "Trade Center", "Next 3 weeks"):
            assert x in shown


def test_the_parts_pass_the_font_champion_rule_and_text_audits(syn):
    _p, _vm, parts = syn
    shown = {f"front {m}": h for m, h in parts.items()}
    assert fonts.audit(shown)["uncovered"] == []                     # ▲ ▼ › · − × all drawn (KEEP / SYSTEM_FONT)
    assert PC.champion_audit(shown) == [] and PC.rule_audit(shown) == []
    ta = PC.text_audit(shown)
    assert ta["object_hits"] == [] and ta["empty_hits"] == []
    for h in parts.values():
        css = re.search(r"<style>(.*?)</style>", h, re.S).group(1)
        assert not re.search(r"#[0-9a-fA-F]{3,6}\b", css) and not re.search(r"\d+px", css)


def test_every_new_tap_target_is_44_points(syn):
    _p, _vm, parts = syn
    for cls in ("v2-fo-ask", "v2-fo-next"):
        assert re.search(r"\." + cls + r"\{[^}]*min-height:var\(--tap-min\)", fo.CSS), cls
    for h in parts.values():
        nx = re.search(r'<a class="([^"]+)" data-fo-part="next"', h).group(1).split()
        assert "v2-tap" in nx                                        # a tap class (page.TAP_CLASSES)
        for tag in re.findall(r"<(?:a|button)\b[^>]*>", h):
            if 'aria-controls="fotip-' in tag:
                continue
            cl = re.search(r'class="([^"]*)"', tag)
            assert cl and set(cl.group(1).split()) & set(page.TAP_CLASSES), tag


def test_published_parts_stay_lazy_and_under_the_cap(tmp_path):
    p = FF.add_front(H.synth_payload())
    e = H._archive(tmp_path)
    p["v2"]["issue"]["file"] = e["enc"]
    rep = publish.build(tmp_path, p, H.PASS, salt=b"\x01" * 16, out_dir=tmp_path / "pub", iterations=1000,
                        terms=H.TERMS, now=H.GEN)
    fr = rep["front_parts"]
    assert fr["parts"] == 4 and fr["largest"] < publish.LAZY_CAP_BYTES, fr
    inner = publish.open_inner(H.PASS, json.loads(re.search(r'id="hub-bundle">(.*?)</script>',
                                                             (tmp_path / "pub" / "index.html").read_text(encoding="utf-8"),
                                                             re.S).group(1)))
    assert "v2-fo-ask" not in inner["page"] and "data-fo-card" not in inner["page"]   # nothing on the first load
