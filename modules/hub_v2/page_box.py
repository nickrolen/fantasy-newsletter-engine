"""
hub_v2/page_box.py -- the matchup Box score and the Matchups week picker,
the renderer (BX1, 11-29; claude/HANDOFF_BX1_BOX_SCORE_2026-11-29.md, the
approved mock claude/BOX_SCORE_MOCK_2026-11-29.md). Prints the parts'
strings (hub_v2/box_parts: every number formatted there, from
modules/box_score, which counts through team_stats, blunders and
player_actuals); no arithmetic here (tests pin it).

THE BOX SCORE (a segment of every matchup page: this week's, last week's
and every earlier week's)
    The pane holds one ref: the matchup's FRAME (frame_html: the day chips,
    each with its night's ref, and the Week view inline), opened on the
    segment's first show. A night is its own part, opened when its chip is
    tapped. Published, each is an encrypted part (publish.box_files: data-
    part, so the publish check opens every one); in the preview, a
    <template> (templates()). Nothing reaches the first load.
THE WEEK PICKER (top of Matchups)
    "Week N . <dates> . this week" opens every week of the season, this week
    first, then each finished week, newest first. A finished week is one
    part: its matchup cards and, for weeks before last week, their matchup
    pages (screens moved into the page when it opens; last week's pages are
    the page's own lazy screens). Routes: #/matchups/week/<n> (the list) and
    #/matchups/w<n>-<i>[/<segment>] (a matchup page; a page of an earlier
    week opens its week's part first).
"""

from __future__ import annotations

import json

from . import names
from .text import clean, colh_btn

TAP_CLASSES = ("v2-bx-day", "v2-bx-tm", "v2-mw-btn", "v2-mw-opt")

COLS = (("fpts", "FPTS"), ("gr", "GR"), ("pm", "+/−"), ("g", "G"), ("min", "MIN"), ("pts", "PTS"),
        ("reb", "REB"), ("ast", "AST"), ("stl", "STL"), ("blk", "BLK"), ("tpm", "3PM"), ("to", "TO"),
        ("fg", "FG"), ("ft", "FT"))
SPAN_ROW, SPAN_CELLS = "15", "14"         # the box's columns with the name, and without (a test pins them)
ABS_COLS = (("missed", "Missed games"), ("lost_starts", "Starts lost"), ("lost_points", "Points lost"),
            ("il", "IL games"), ("dead", "Dead starts"))

CSS = """
.v2-bx{display:flex;flex-direction:column;gap:var(--space-10);min-height:var(--tap-min)}
.v2-bx-load{padding:var(--space-16);color:var(--ink-2);font-size:var(--type-body-size)}
.v2-bx-head{margin:0 var(--space-2);font-size:var(--type-meta-size);color:var(--ink-2)}
.v2-bx-days{display:flex;gap:var(--space-6);overflow-x:auto;padding-bottom:var(--space-2);scrollbar-width:none}
.v2-bx-days::-webkit-scrollbar{display:none}
.v2-bx-days .v2-fchip{flex:none;flex-direction:column;justify-content:center;gap:0;line-height:1.1;padding:0 var(--space-10)}
.v2-bx-days .v2-fchip small{font-size:var(--type-label-size);font-weight:600;color:inherit;opacity:.75}
.v2-bx-days .v2-fchip[aria-disabled="true"]{opacity:.45;cursor:default}
.v2-bx-day{min-height:var(--tap-min);min-width:var(--tap-min)}
.v2-bx-tm{min-height:var(--tap-min)}
.v2-bx-body{display:flex;flex-direction:column;gap:var(--space-10)}
.v2-bx-view{display:flex;flex-direction:column;gap:var(--space-10)}
.v2-bx-ls{width:100%;border-collapse:collapse;font-size:var(--type-meta-size);font-variant-numeric:tabular-nums}
.v2-bx-ls th{font-size:var(--type-label-size);color:var(--ink-3);font-weight:700;padding:var(--space-4) var(--space-2);text-align:center;border-bottom:var(--hairline) solid var(--line)}
.v2-bx-ls th small{display:block;font-weight:600}
.v2-bx-ls td{text-align:center;padding:var(--space-6) var(--space-2);border-bottom:var(--hairline) solid var(--line-soft)}
.v2-bx-ls th:first-child,.v2-bx-ls td:first-child{text-align:left;white-space:nowrap}
.v2-bx-ls td:first-child .lh-swatch{margin-right:var(--space-4)}
.v2-bx-lu{padding:var(--space-8) 0;border-top:var(--hairline) solid var(--line-soft)}
.v2-bx-lu:first-of-type{border-top:0}
.v2-bx-luh{display:grid;grid-template-columns:minmax(0,1fr) auto auto;gap:var(--space-8);align-items:baseline;font-size:var(--type-body-size)}
.v2-bx-luh .v2-bx-n{color:var(--ink);font-weight:700;overflow-wrap:anywhere}
.v2-bx-luh .v2-bx-n .lh-swatch{margin-right:var(--space-4)}
.v2-bx-luh .v2-bx-x{font-weight:800;white-space:nowrap}
.v2-bx-luh .v2-bx-a{font-size:var(--type-small-size);color:var(--ink-3);white-space:nowrap}
.v2-bx-bls{margin:var(--space-4) 0 0;padding:0 0 0 var(--space-16);font-size:var(--type-small-size);color:var(--ink-2);line-height:1.45}
.lh-seg[data-seg="matchup"],.lh-seg[data-seg="lastmu"],.lh-seg[data-seg="pastmu"]{grid-auto-columns:auto;overflow-x:auto;scrollbar-width:none}
.lh-seg[data-seg="matchup"] button,.lh-seg[data-seg="lastmu"] button,.lh-seg[data-seg="pastmu"] button{padding:0 var(--space-4);white-space:nowrap}
.v2-bx-ls td b{font-weight:800;color:var(--ink-strong)}
.v2-bx-ls .v2-bx-dim{color:var(--ink-3)}
.v2-bx-ls .v2-bx-tot{font-weight:800}
.v2-bx-ls td.v2-bx-hot{color:var(--status-out);font-weight:800}
.v2-bx-ls.v2-bx-lsd{font-size:var(--type-small-size)}
.v2-bx-ls.v2-bx-lsd th,.v2-bx-ls.v2-bx-lsd td{padding-left:var(--hairline);padding-right:var(--hairline)}
.v2-bx-lsd td:first-child .lh-swatch{margin-right:0}
.v2-bx-lsn{position:absolute;width:var(--hairline);height:var(--hairline);overflow:hidden;clip:rect(0 0 0 0);white-space:nowrap}
@media (min-width:{{bp-mid}}){.v2-bx-ls.v2-bx-lsd{font-size:var(--type-meta-size)}
.v2-bx-ls.v2-bx-lsd th,.v2-bx-ls.v2-bx-lsd td{padding-left:var(--space-2);padding-right:var(--space-2)}
.v2-bx-lsd td:first-child .lh-swatch{margin-right:var(--space-4)}
.v2-bx-lsn{position:static;width:auto;height:auto;overflow:visible;clip:auto}}
.v2-bx-lsh{font-size:var(--type-small-size);color:var(--ink-3);font-weight:700;margin:var(--space-6) 0 0}
.v2-bx-mini{display:flex;gap:var(--space-8);align-items:center;padding:var(--space-6) 0;border-top:var(--hairline) solid var(--line-soft);font-size:var(--type-body-size)}
.v2-bx-mini:first-of-type{border-top:0}
.v2-bx-nm{flex:1;min-width:0;overflow-wrap:anywhere}
.v2-bx-nm em{display:block;font-style:normal;font-size:var(--type-small-size);color:var(--ink-3)}
.v2-bx-lab{display:block;font-size:var(--type-label-size);font-weight:800;letter-spacing:.06em;text-transform:uppercase;color:var(--ink-3)}
.v2-bx-q{font-weight:800;text-align:right;white-space:nowrap;min-width:3.4em}
.v2-bx-q.r{color:var(--status-out)}
.v2-bx-q.m{color:var(--ink-3)}
.v2-bx-gr{display:inline-block;min-width:1.9em;text-align:center;font-weight:800;border-radius:var(--radius-6);padding:var(--hairline) var(--space-4);font-size:var(--type-label-size);background:var(--surface-sunken);color:var(--ink-2)}
.v2-bx-gr.gA{background:var(--grade-a-tint);color:var(--grade-a)}
.v2-bx-gr.gB{background:var(--grade-b-tint);color:var(--grade-b)}
.v2-bx-gr.gC{background:var(--grade-c-tint);color:var(--grade-c)}
.v2-bx-gr.gD{background:var(--grade-d-tint);color:var(--grade-d)}
.v2-bx-gr.gF{background:var(--status-out-tint);color:var(--status-out)}
.v2-bx-cmp{padding:var(--space-4) 0}
.v2-bx-cl{display:grid;grid-template-columns:auto minmax(0,1fr) auto;gap:var(--space-8);align-items:baseline;font-size:var(--type-meta-size)}
.v2-bx-cl>span:nth-child(2){text-align:center;color:var(--ink-3);font-size:var(--type-small-size);display:inline-flex;justify-content:center;align-items:center;gap:var(--space-2)}
.v2-bx-cl b{font-weight:800;color:var(--ink-2);font-variant-numeric:tabular-nums}
.v2-bx-cl b.v2-bx-hi{color:var(--ink-strong)}
.v2-bx-bars{display:flex;gap:var(--space-2);height:var(--space-8);margin-top:var(--space-2)}
.v2-bx-bars i{display:block;border-radius:var(--radius-pill);background:var(--team);opacity:.4}
.v2-bx-bars i.v2-bx-hi{opacity:1}
.v2-bx-row{display:grid;grid-template-columns:minmax(0,1fr) auto auto;gap:var(--space-8);align-items:baseline;padding:var(--space-6) 0;border-top:var(--hairline) solid var(--line-soft);font-size:var(--type-body-size)}
.v2-bx-row:first-of-type{border-top:0}
.v2-bx-row .v2-bx-n{color:var(--ink-2);min-width:0}
.v2-bx-row .v2-bx-n em{display:block;font-style:normal;font-size:var(--type-small-size);color:var(--ink-3)}
.v2-bx-row .v2-bx-x{font-weight:800;text-align:right;white-space:nowrap}
.v2-bx-row .v2-bx-a{font-size:var(--type-small-size);color:var(--ink-3);text-align:right;white-space:nowrap}
.v2-bx-note{margin:var(--space-6) 0 0;font-size:var(--type-small-size);color:var(--ink-2);line-height:1.4}
.v2-bx-sw{display:flex;gap:var(--space-6);flex-wrap:wrap}
.v2-bx-sw .v2-fchip{max-width:100%;overflow-wrap:anywhere}
.v2-bx-scroll{overflow-x:auto;margin:0 calc(-1 * var(--space-14));padding:0 var(--space-14)}
.v2-bx-tbl{border-collapse:separate;border-spacing:0;font-size:var(--type-small-size);font-variant-numeric:tabular-nums;white-space:nowrap}
.v2-bx-tbl th{font-size:var(--type-label-size);color:var(--ink-3);font-weight:700;text-align:right;padding:var(--space-4);border-bottom:var(--hairline) solid var(--line);background:var(--surface-subtle)}
.v2-bx-tbl td{text-align:right;padding:var(--space-6) var(--space-4);border-bottom:var(--hairline) solid var(--line-soft)}
.v2-bx-tbl th:first-child,.v2-bx-tbl td:first-child{text-align:left;position:sticky;left:0;z-index:1;background:var(--surface);white-space:normal;min-width:7.5em;max-width:10.5em;overflow-wrap:anywhere}
.v2-bx-tbl th:first-child{background:var(--surface-subtle)}
.v2-bx-tbl td:first-child em{display:block;font-style:normal;font-size:var(--type-label-size);color:var(--ink-3)}
.v2-bx-tbl .v2-bx-sec td{background:var(--surface-sunken);font-size:var(--type-label-size);font-weight:800;letter-spacing:.06em;text-transform:uppercase;color:var(--ink-3)}
.v2-bx-tbl .v2-bx-totr td{font-weight:800;border-top:var(--hairline) solid var(--line)}
.v2-bx-tbl td.b{font-weight:800;color:var(--ink-strong)}
.v2-bx-tbl td.g{color:var(--up)}
.v2-bx-tbl td.r{color:var(--down)}
.v2-bx-tbl td.tag{text-align:left;color:var(--ink-3);font-size:var(--type-label-size)}
.v2-bx-tbl td.v2-bx-dnp{text-align:left;color:var(--ink-3);font-style:italic;white-space:normal}
.v2-bx-bl{display:inline-block;font-size:var(--type-label-size);font-weight:800;color:var(--status-out);background:var(--status-out-tint);border-radius:var(--radius-6);padding:0 var(--space-4);margin-left:var(--space-4);font-style:normal}
.v2-bx-foot{margin:var(--space-6) 0 0;font-size:var(--type-small-size);color:var(--ink-2)}
.v2-mw{position:relative}
.v2-mw-btn{all:unset;position:relative;box-sizing:border-box;cursor:pointer;width:100%;display:flex;align-items:center;justify-content:space-between;gap:var(--space-8);min-height:var(--tap-min);padding:var(--space-8) var(--space-12);background:var(--surface);border:var(--hairline) solid var(--line);border-radius:var(--radius-9);font-size:var(--type-body-size);color:var(--ink-2)}
.v2-mw-btn b{color:var(--ink-strong);font-weight:800}
.v2-mw-btn:focus-visible{outline:var(--hairline) solid var(--accent)}
.v2-mw-sheet{display:flex;flex-direction:column;padding:var(--space-4) 0;margin-top:var(--space-6)}
.v2-mw-opt{display:flex;justify-content:space-between;align-items:center;gap:var(--space-8);min-height:var(--tap-min);padding:0 var(--space-14);font-size:var(--type-body-size);color:var(--ink);text-decoration:none;border-top:var(--hairline) solid var(--line-soft)}
.v2-mw-opt:first-child{border-top:0}
.v2-mw-opt[aria-current="true"]{font-weight:800}
.v2-mw-opt em{font-style:normal;color:var(--ink-3);font-size:var(--type-meta-size)}
.v2-mw-past{display:flex;flex-direction:column;gap:var(--space-14)}
"""


# BX2: the day preview's CSS rides at the top of each matchup frame that has a
# projected night (frame_html), as the Front office's and Money's do: the
# first load carries none of it
PV_CSS = """
.v2-bx-days .v2-fchip[data-fut]{border-style:dashed;border-color:var(--ink-3)}
.v2-bx-days .v2-fchip[data-fut][aria-pressed="true"]{border-style:solid}
.v2-bx-days .v2-fchip[data-now]{position:relative}
.v2-bx-days .v2-fchip[data-now]::after{content:"";position:absolute;top:var(--space-4);right:var(--space-6);width:var(--space-6);height:var(--space-6);border-radius:var(--radius-pill);background:var(--up)}
.v2-pv-day{display:flex;justify-content:space-between;align-items:baseline;gap:var(--space-8);margin:0 var(--space-2);font-size:var(--type-meta-size);color:var(--ink-2)}
.v2-pv-pill{flex:none;font-size:var(--type-label-size);font-weight:800;color:var(--ink-2);background:var(--surface-sunken);border:var(--hairline) dashed var(--ink-3);border-radius:var(--radius-pill);padding:0 var(--space-8)}
.v2-pv .lh-card{border-style:dashed}
.v2-pv-sw{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:var(--space-8)}
.v2-pv-sw>span{display:flex;flex-direction:column;align-items:center;padding:var(--space-8);border-radius:var(--radius-9);background:var(--surface-subtle);border:var(--hairline) solid var(--line-soft)}
.v2-pv-sw>span small{font-size:var(--type-label-size);font-weight:700;color:var(--ink-3)}
.v2-pv-sw>span b{font-size:var(--type-title-size);font-weight:800;color:var(--ink-strong);font-variant-numeric:tabular-nums}
.v2-pv-sw>span.r{background:var(--status-out-tint)}
.v2-pv-sw>span.r b{color:var(--down)}
.v2-pv-sw>span.g{background:var(--grade-a-tint)}
.v2-pv-sw>span.g b{color:var(--up)}
.v2-pv-tag{display:inline-block;margin-top:var(--space-8);font-size:var(--type-label-size);font-weight:800;color:var(--status-q);background:var(--status-q-tint);border-radius:var(--radius-pill);padding:0 var(--space-8)}
.v2-pv .v2-bx-bars i{background-image:repeating-linear-gradient(135deg,transparent 0 var(--space-4),var(--surface) var(--space-4) var(--space-6))}
.v2-pv-w{display:grid;grid-template-columns:auto minmax(0,1fr);gap:var(--space-8);align-items:start;padding:var(--space-6) 0;border-top:var(--hairline) solid var(--line-soft);font-size:var(--type-body-size)}
.v2-pv-w:first-of-type{border-top:0}
.v2-pv-w p{margin:0;min-width:0;overflow-wrap:anywhere}
.v2-pv-w small{display:block;font-size:var(--type-small-size);color:var(--ink-3)}
.v2-pv-wi{font-size:var(--type-label-size);font-weight:800;border-radius:var(--radius-6);padding:var(--hairline) var(--space-6);white-space:nowrap;background:var(--surface-sunken);color:var(--ink-2)}
.v2-pv-wi.q,.v2-pv-wi.d,.v2-pv-wi.rest{background:var(--status-q-tint);color:var(--status-q)}
.v2-pv-wi.empty{background:var(--status-out-tint);color:var(--status-out)}
.v2-pv-grp{font-size:var(--type-label-size);font-weight:800;letter-spacing:.06em;text-transform:uppercase;color:var(--ink-3);margin:var(--space-10) 0 var(--space-2)}
.v2-pv-lu{display:grid;grid-template-columns:2.8em minmax(0,1fr) auto;gap:var(--space-8);align-items:center;padding:var(--space-6) 0;border-top:var(--hairline) solid var(--line-soft);font-size:var(--type-body-size)}
.v2-pv-slot{font-size:var(--type-label-size);font-weight:800;text-align:center;color:var(--ink-2);background:var(--surface-sunken);border-radius:var(--radius-6);padding:var(--hairline) 0}
.v2-pv-who{min-width:0;overflow-wrap:anywhere}
.v2-pv-who small{display:block;font-size:var(--type-small-size);color:var(--ink-3)}
.v2-pv-who .lh-status{margin-left:var(--space-4)}
.v2-pv-pv{text-align:right;white-space:nowrap}
.v2-pv-pv b{display:block;font-weight:800;font-variant-numeric:tabular-nums}
.v2-pv-pv small{font-size:var(--type-small-size);font-weight:700;color:var(--ink-3)}
.v2-pv-pv small.up{color:var(--up)}
.v2-pv-pv small.down{color:var(--down)}
.v2-pv-lu.v2-pv-empty .v2-pv-who>b{color:var(--status-out)}
.v2-pv-tot{display:flex;justify-content:space-between;gap:var(--space-8);margin-top:var(--space-8);font-weight:800;font-size:var(--type-body-size)}
.v2-fut-card{display:flex;flex-direction:column;gap:var(--space-6);text-decoration:none;color:inherit}
"""


def _info_text(ids, title: str, body: str) -> str:
    """An InfoTip whose words are payload strings (the grade's rule comes from
    the config): the same markup as page._info."""
    from . import page
    pid = ids.next("tip")
    return (f'<span class="lh-info"><button type="button" aria-expanded="false" aria-controls="{pid}" '
            f'aria-label="What {clean(title)} means">{page.INFO}</button><span class="lh-info__pop" id="{pid}" '
            f'role="note" hidden><b>{clean(title)}</b>{clean(body)}</span></span>')


def _info(ids, key: str) -> str:
    from . import page
    return page._info(ids, key)


def _pl(name: str, card) -> str:
    from . import page
    return page._pl(name, card)


def _mono(team: dict) -> str:
    from . import page
    return page._mono(team)


def _card(title: str, body: str, meta: str = "", tip: str = "") -> str:
    return (f'<section class="lh-card v2-gap8"><div class="lh-sechead"><h2 class="lh-eyebrow">{clean(title)}</h2>'
            + tip + (f'<span class="lh-meta">{clean(meta)}</span>' if meta else "") + f"</div>{body}</section>")


def _ref_attr(ref) -> str:
    return f"data-part='{clean(json.dumps(ref, separators=(',', ':')))}'"


# =============================================================================
# a view
# =============================================================================

def _lines(tabs: list, teams: dict) -> str:
    o = []
    for t in tabs:
        if t["title"]:
            o.append(f'<p class="v2-bx-lsh">{clean(t["title"])}</p>')
        # DEC1 (reviewer 12-18): seven nights and a total at one decimal fit a phone only with the
        # names left to the swatch (each team's colour, as on the card above) and the small type, below
        # bp-mid; a screen reader still reads them (v2-bx-lsn); bp-mid and up shows the names
        o.append('<table class="v2-bx-ls v2-bx-lsd"><thead><tr><td></td>')
        for c in t["cols"]:
            o.append(f'<th aria-label="{clean(c["aria"])}">'
                     + colh_btn("box_line", "day", f'{clean(c["label"])}<small>{clean(c["sub"])}</small>') + "</th>")
        o.append((f'<th>{colh_btn("box_line", "tot", clean(t["total_head"]))}</th>' if t["total_head"] else "<td></td>")
                 + "</tr></thead><tbody>")
        for r in t["rows"]:
            tm = teams[r["m"]]
            o.append(f'<tr class="{tm["cls"]}"><td><span class="lh-swatch"></span>'
                     f'<span class="v2-bx-lsn">{clean(r["m"])}</span></td>')
            for c in r["cells"]:
                t_ = clean(c["t"])
                o.append(f'<td class="v2-bx-dim">{t_}</td>' if c["dim"] else
                         f"<td>{'<b>' + t_ + '</b>' if c['b'] else t_}</td>")
            o.append(f'<td class="v2-bx-tot">{clean(r["total"])}</td></tr>')
        o.append("</tbody></table>")
    return "".join(o)


def _star(s: dict) -> str:
    return (f'<div class="v2-bx-mini"><span class="v2-bx-nm">'
            + (f'<span class="v2-bx-lab">{clean(s["label"])}</span>' if s["label"] else "")
            + f'{_pl(s["name"], s["card"])} <span class="lh-sub">{clean(s["team"])}</span><em>{clean(s["sub"])}</em></span>'
            + (f'<span class="v2-bx-gr {clean(s["gcls"])}">{clean(s["grade"])}</span>' if s["grade"] else "")
            + "</div>")


def _cmp(rows: list, a: dict, b: dict, ids) -> str:
    o = []
    for r in rows:
        ha, hb = (" v2-bx-hi" if r["hi"] == "a" else ""), (" v2-bx-hi" if r["hi"] == "b" else "")
        o.append(f'<div class="v2-bx-cmp" data-bx-cmp="{clean(r["key"])}"><div class="v2-bx-cl">'
                 f'<b class="{ha.strip()}">{clean(r["a"])}</b><span>{clean(r["label"])}{_info(ids, r["tip"])}</span>'
                 f'<b class="{hb.strip()}">{clean(r["b"])}</b></div><div class="v2-bx-bars">'
                 f'<i class="{a["cls"]}{ha}" style="width:{clean(r["wa"])}"></i>'
                 f'<i class="{b["cls"]}{hb}" style="width:{clean(r["wb"])}"></i></div></div>')
    return "".join(o)


def _won(w: dict, teams_ab: tuple) -> str:
    o = []
    for r in w["rows"]:
        cls = teams_ab[0]["cls"] if r["lead"] == "a" else teams_ab[1]["cls"] if r["lead"] == "b" else ""
        o.append(f'<div class="v2-bx-row" data-bx-won="{clean(r["key"])}"><span class="v2-bx-n">{clean(r["label"])}</span>'
                 f'<span class="v2-bx-x {cls}{" lh-team-text" if cls else ""}">{clean(r["text"])}</span>'
                 f'<span class="v2-bx-a">{clean(r["counts"])}</span></div>')
    o.append(f'<p class="v2-bx-note">{clean(w["note"])}</p>')
    return "".join(o)


def _abs(ab: dict, teams: dict, ids) -> str:
    o = ['<table class="v2-bx-ls"><thead><tr><td></td>']
    for k, lab in ABS_COLS:
        o.append(f"<th>{colh_btn('box_abs', k, clean(lab))}</th>")
    o.append("</tr></thead><tbody>")
    for r in ab["rows"]:
        tm = teams[r["m"]]
        o.append(f'<tr class="{tm["cls"]}"><td><span class="lh-swatch"></span>{clean(r["m"])}</td>')
        for i, c in enumerate(r["cells"]):
            o.append(f'<td class="v2-bx-hot">{clean(c)}</td>' if i == r["hot"] else f"<td>{clean(c)}</td>")
        o.append("</tr>")
    o.append("</tbody></table>")
    for x in ab["who"]:
        o.append(f'<div class="v2-bx-mini"><span class="v2-bx-nm">{_pl(x["name"], x["card"])} '
                 f'<span class="lh-sub">{clean(x["team"])}</span><em>{clean(x["sub"])}</em></span>'
                 f'<span class="v2-bx-q {clean(x["kind"])}">{clean(x["value"])}</span></div>')
    o.append(f'<p class="v2-bx-note">{clean(ab["note"])}</p>')
    return "".join(o)


def _lineups(ls: list, teams: dict) -> str:
    o = []
    for x in ls:
        tm = teams[x["m"]]
        o.append(f'<div class="v2-bx-lu {tm["cls"]}"><div class="v2-bx-luh"><span class="v2-bx-n">'
                 f'<span class="lh-swatch"></span>{clean(x["name"])}</span><span class="v2-bx-x">{clean(x["main"])}</span>'
                 f'<span class="v2-bx-a">{clean(x["pts"])}</span></div>')
        if x["blunders"]:
            o.append('<ul class="v2-bx-bls">' + "".join(f'<li>{_pl(b["name"], b["card"])} {clean(b["text"])}</li>'
                                                       for b in x["blunders"]) + "</ul>")
        else:
            o.append(f'<p class="v2-bx-note">{clean(x["sub"])}</p>')
        o.append("</div>")
    return "".join(o)


def _box(bx: dict, team: dict, ids, rule: str) -> str:
    o = [f'<div class="v2-bx-scroll"><table class="v2-bx-tbl"><thead><tr>'
         f'<th>{colh_btn("box", "name", "Player")}</th>']
    for k, lab in COLS:
        o.append(f"<th>{colh_btn('box', k, clean(lab))}</th>")
    o.append("</tr></thead><tbody>")
    for r in bx["rows"]:
        if "sec" in r:
            o.append(f'<tr class="v2-bx-sec"><td colspan="{SPAN_ROW}">{clean(r["sec"])}</td></tr>')
            continue
        name = _pl(r["name"], r["card"])
        if "dnp" in r:
            o.append(f'<tr><td>{name}</td><td class="v2-bx-dnp" colspan="{SPAN_CELLS}">{clean(r["dnp"])}</td></tr>')
            continue
        em = " · ".join(x for x in (r.get("also") or "", r.get("note") or "") if x)
        o.append(f"<tr><td>{name}" + (f"<em>{clean(em)}</em>" if em else "") + "</td>")
        for i, c in enumerate(r["cells"]):
            if i == 1 and c["cls"] not in ("", "tag"):
                o.append(f'<td><span class="v2-bx-gr {clean(c["cls"])}">{clean(c["t"])}</span></td>')
            elif i == 1 and c["cls"] == "tag":
                bl = '<span class="v2-bx-bl">blunder</span>' if r.get("blunder") else ""
                o.append(f'<td class="tag" colspan="2">{clean(c["t"])}{bl}</td>')
            elif i == 2 and c["cls"] == "tag":
                continue
            else:
                o.append(f'<td class="{clean(c["cls"])}">{clean(c["t"])}</td>' if c["cls"] else f"<td>{clean(c['t'])}</td>")
        o.append("</tr>")
    o.append('<tr class="v2-bx-totr"><td>Totals</td>')
    for c in bx["total"]:
        o.append(f'<td class="{clean(c["cls"])}">{clean(c["t"])}</td>' if c["cls"] else f"<td>{clean(c['t'])}</td>")
    o.append("</tr></tbody></table></div>")
    o.append(f'<p class="v2-bx-foot">{clean(bx["foot"])}</p>')
    return "".join(o)


def view_html(vp: dict, teams: dict, ids, rule: str) -> str:
    """One view (the week so far or a night), from its part's strings."""
    a, b = teams[vp["a"]], teams[vp["b"]]
    o = [f'<div class="v2-bx-view" data-bx-view="{clean(vp["view"])}"><p class="v2-bx-head">{clean(vp["head"])}</p>']
    if vp["empty"]:
        o.append(f'<section class="lh-card"><p class="v2-p">{clean(vp["note"])}</p></section></div>')
        return "".join(o)
    if vp.get("lines"):
        o.append(_card("Line score", _lines(vp["lines"], teams), "points by day · the day’s winner bold"))
    stars = ([_star(vp["mvp"])] if vp["mvp"] else []) + [_star(s) for s in vp["pog"]]
    if stars:
        o.append(_card("Matchup MVP" if vp["view"] == "week" else "Player of the night", "".join(stars),
                       "the top fantasy line" + (" this week" if vp["view"] == "week" else " of the night")))
    o.append(_card("Team comparison", _cmp(vp["cmp"], a, b, ids),
                   f'{a["manager"]} left, {b["manager"]} right · the better side bold'))
    o.append(_card("Where it’s being won", _won(vp["won"], (a, b)), "fantasy points by category",
                   _info(ids, "bx_won")))
    o.append(_card("Absences", _abs(vp["abs"], teams, ids), "who sat, and what it cost", _info(ids, "bx_abs")))
    o.append(_card("Lineups", _lineups(vp["lineups"], teams), "bench games · blunders · overflow"))
    sw = ['<div class="v2-bx-sw" role="group" aria-label="Team">']
    for i, m in enumerate((vp["a"], vp["b"])):
        sw.append(f'<button type="button" class="v2-fchip v2-bx-tm" data-bx-team="{i}" '
                  f'aria-pressed="{"true" if i == 0 else "false"}">{clean(m)}</button>')
    sw.append("</div>")
    boxes = []
    for i, m in enumerate((vp["a"], vp["b"])):
        boxes.append(f'<div data-bx-box="{i}"{"" if i == 0 else " hidden"}>'
                     + _box(vp["boxes"][m], teams[m], ids, rule) + "</div>")
    o.append(_card("Box", "".join(sw) + "".join(boxes), "swipe the table for every column",
                   _info_text(ids, "The grade and +/−", rule)))
    o.append("</div>")
    return "".join(o)


# =============================================================================
# BX2: a night that hasn't happened yet (hub_v2/preview_parts' strings)
# =============================================================================

PILL = '<span class="v2-pv-pill">projected</span>'


def _swing(sw: dict, teams: dict, ids) -> str:
    tip = _info(ids, "bx_swing")
    if sw.get("absent"):
        return _card("How this night changes the week", f'<p class="v2-p">{clean(sw["absent"])}</p>', "", tip)
    t = teams[sw["m"]]
    body = ('<div class="v2-pv-sw">'
            f'<span class="r"><small>Bad night</small><b>{clean(sw["bad"])}</b></span>'
            f'<span><small>Now</small><b>{clean(sw["now"])}</b></span>'
            f'<span class="g"><small>Good night</small><b>{clean(sw["good"])}</b></span></div>'
            + ('<span class="v2-pv-tag">The week&rsquo;s swing night: the biggest gap left</span>' if sw["tag"] else "")
            + f'<p class="v2-bx-note">{clean(sw["note"])}</p>')
    from .preview_parts import possessive
    return _card("How this night changes the week", body, f'{possessive(t["manager"])} week win chance', tip)


def _watch(items: list, teams: dict) -> str:
    if not items:
        return '<p class="v2-p">Nothing stands out.</p>'
    o = []
    for w in items:
        who = (_pl(w["name"], w["card"]) if w["card"] else f'<b>{clean(w["name"])}</b>' if w["name"] else "")
        link = ""
        if w.get("link") and w.get("m"):
            link = (f'<span class="v2-vu-v" data-m="{clean(w["m"])}"><a class="lh-link v2-tap" '
                    f'href="{clean(w["link"]["href"])}">{clean(w["link"]["text"])}</a></span>')
        sub = clean(w["sub"]) if w["sub"] else ""
        o.append(f'<div class="v2-pv-w" data-pv-watch="{clean(w["kind"])}"><span class="v2-pv-wi {clean(w["kind"])}">'
                 f'{clean(w["tag"])}</span><p>{who}{" " if who else ""}{clean(w["text"])}'
                 + (f"<small>{sub}{' ' if sub and link else ''}{link}</small>" if sub or link else "") + "</p></div>")
    return "".join(o)


def _pv_row(r: dict) -> str:
    if r.get("empty"):
        return (f'<div class="v2-pv-lu v2-pv-empty"><span class="v2-pv-slot">{clean(r["slot"])}</span>'
                f'<span class="v2-pv-who"><b>Empty</b><small>{clean(r["sub"])}</small></span>'
                '<span class="v2-pv-pv"><b>0</b></span></div>')
    chips = "".join(f'<span class="lh-status lh-status--{clean(c["k"])}" title="{clean(c["full"])}">'
                    f'{clean(c["t"])}</span>' for c in r["chips"])
    sub = " · ".join(x for x in (r["game"], r["min"]) if x)
    form = (f'<small class="{clean(r["dir"])}">{clean(r["form"])}</small>' if r["form"] else "")
    return (f'<div class="v2-pv-lu"><span class="v2-pv-slot">{clean(r["slot"])}</span>'
            f'<span class="v2-pv-who">{_pl(r["name"], r["card"])}{chips}<small>{clean(sub)}</small></span>'
            f'<span class="v2-pv-pv"><b>{clean(r["proj"])}</b>{form}</span></div>')


def _pv_lineup(lu: dict) -> str:
    o = ['<div class="v2-pv-grp">Starters</div>'] + [_pv_row(r) for r in lu["rows"]]
    if lu["bench"]:
        o.append('<div class="v2-pv-grp">Bench · overflow</div>')
        o += [_pv_row(r) for r in lu["bench"]]
    o.append(f'<div class="v2-pv-tot"><span>Projected tonight</span><b>{clean(lu["total"])}</b></div>')
    return "".join(o)


def preview_html(vp: dict, teams: dict, ids) -> str:
    """A projected night (BX2), from its part's strings."""
    a, b = teams[vp["a"]], teams[vp["b"]]
    o = [f'<div class="v2-bx-view v2-pv" data-bx-view="{clean(vp["view"])}" data-bx-pv="1">'
         f'<div class="v2-pv-day"><span>{clean(vp["head"])}</span>{PILL}</div>']
    o.append(_swing(vp["swing"], teams, ids))
    o.append(_card("Team comparison", _cmp(vp["cmp"], a, b, ids), f'projected · {a["manager"]} left, {b["manager"]} right'))
    o.append(_card("What to watch", _watch(vp["watch"], teams), "only what applies tonight"))
    sw = ['<div class="v2-bx-sw" role="group" aria-label="Team">']
    for i, m in enumerate((vp["a"], vp["b"])):
        sw.append(f'<button type="button" class="v2-fchip v2-bx-tm" data-bx-team="{i}" '
                  f'aria-pressed="{"true" if i == 0 else "false"}">{clean(m)}</button>')
    sw.append("</div>")
    lus = [f'<div data-bx-box="{i}"{"" if i == 0 else " hidden"}>' + _pv_lineup(vp["lineups"][m]) + "</div>"
           for i, m in enumerate((vp["a"], vp["b"]))]
    o.append(_card("Lineups", "".join(sw) + "".join(lus) + f'<p class="v2-bx-note">{clean(vp["foot"])}</p>',
                   "the expected starters"))
    o.append("</div>")
    return "".join(o)


def preview_week_html(vp: dict, teams: dict, ids) -> str:
    """A future week's Week view (BX2): the projected comparison over the week."""
    a, b = teams[vp["a"]], teams[vp["b"]]
    return (f'<div class="v2-bx-view v2-pv" data-bx-view="week" data-bx-pv="week">'
            f'<div class="v2-pv-day"><span>{clean(vp["head"])}</span>{PILL}</div>'
            + _card("Team comparison", _cmp(vp["cmp"], a, b, ids), f'projected · {a["manager"]} left, {b["manager"]} right')
            + f'<p class="v2-bx-note">{clean(vp["note"])}</p></div>')


def any_view_html(vp: dict, teams: dict, ids, rule: str) -> str:
    """A view part of either kind: BX1's played view, or BX2's projected one."""
    k = vp.get("kind")
    if k == "preview":
        return preview_html(vp, teams, ids)
    if k == "preview_week":
        return preview_week_html(vp, teams, ids)
    return view_html(vp, teams, ids, rule)


def frame_html(mp: dict, teams: dict, ref_of, rule: str, ids) -> str:
    """A matchup's frame: the day chips (each night's ref) and the Week view.
    BX2: a projected night's chip is dashed (data-fut), today's carries the
    dot (data-now) until its games are banked."""
    o = (["<style>" + PV_CSS.strip() + "</style>"] if any(c.get("fut") for c in mp["chips"]) else []) + \
        ['<div class="v2-bx-days" role="group" aria-label="Day">']
    for c in mp["chips"]:
        if c["key"] == "week":
            o.append('<button type="button" class="v2-fchip v2-bx-day" data-bx-day="week" aria-pressed="true">'
                     f'{clean(c["label"])}</button>')
            continue
        ref = ref_of(c["key"]) if (c["on"] or c.get("fut")) and not c.get("off") else None
        attr = f" {_ref_attr(ref)}" if ref is not None else ' aria-disabled="true"'
        if c.get("off"):
            attr += ' data-off title="No NBA games"'
        if c.get("fut") and ref is not None:
            attr += " data-fut" + (" data-now" if c.get("now") else "")
        o.append(f'<button type="button" class="v2-fchip v2-bx-day" data-bx-day="{clean(c["key"])}"{attr} '
                 f'aria-pressed="false" aria-label="{clean(c["aria"])}">{clean(c["label"])}<small>{clean(c["sub"])}'
                 "</small></button>")
    o.append('</div><div class="v2-bx-body">' + any_view_html(mp["views"]["week"], teams, ids, rule) + "</div>")
    return "".join(o)


def pane(ref, *, note: str = "", shown: bool = False) -> str:
    """A matchup page's Box score pane: the frame's ref (published: an
    encrypted part's; the preview: a template id), or why there is none.
    shown (BX2): a future week's page has no other segment, so its pane is
    not hidden."""
    h = "" if shown else " hidden"
    if ref is None:
        return (f'<div class="v2-pane" data-pane-of="box"{h}><section class="lh-card"><p class="v2-p">'
                f'{clean(note or "The box score isn&rsquo;t in this build.")}</p></section></div>')
    return (f'<div class="v2-pane" data-pane-of="box"{h}><div class="v2-bx" {_ref_attr(ref)}>'
            '<p class="v2-bx-load">Opening the box score&hellip;</p></div></div>')


def build_parts(vm: dict, put) -> dict:
    """Render every box part through put(part id, html) -> ref, nights first
    (the frame carries their refs): each matchup's frame ("<mid>:frame") and
    each night ("<mid>:<iso>"), from vm["box"]. Returns {matchup id: the
    frame's ref}."""
    bxd = vm.get("box") or {}
    if bxd.get("error") or not bxd.get("matchups"):
        return {}
    teams = {t["manager"]: t for t in vm["teams"]}
    seal, mgrs = put, names.of(vm["teams"])         # NB3: the managers' names in their colors
    put = lambda pid, html: seal(pid, names.paint(html, mgrs))
    rule = bxd["grade_rule"]
    out = {}
    for mid, mp in bxd["matchups"].items():
        nights = {}
        for key, vp in mp["views"].items():
            if key == "week":
                continue
            nights[key] = put(f"{mid}:{key}", any_view_html(vp, teams, _PartIds(f"bx{mid}{key}"), rule))
        out[mid] = put(f"{mid}:frame", frame_html(mp, teams, nights.get, rule, _PartIds(f"bx{mid}")))
    return out


class _PartIds:
    """Ids unique to one part (InfoTip popovers inside a part must not clash
    with the page's own ids or another part's)."""

    def __init__(self, prefix: str):
        self.prefix = "".join(ch for ch in prefix if ch.isalnum())
        self.n = 0

    def next(self, p: str) -> str:
        self.n += 1
        return f"{p}{self.prefix}x{self.n}"


def templates(vm: dict) -> str:
    """The preview's box parts and week parts, each a <template> (plaintext,
    this machine only); fills vm["box"]["refs"] (matchup -> template id)
    and vm["mweeks"]["refs"] (week -> template id)."""
    out = []
    n = [0]

    def put(pid, html):
        n[0] += 1
        tid = f"v2-bx-t{n[0]}"
        out.append(f'<template id="{tid}">{html}</template>')
        return tid
    refs = build_parts(vm, put)
    if vm.get("box") is not None:
        vm["box"]["refs"] = refs
    wrefs = build_weeks(vm, put)
    if vm.get("mweeks") is not None:
        vm["mweeks"]["refs"] = wrefs
    return "".join(out)


# =============================================================================
# the week picker
# =============================================================================

def picker_html(mw: dict) -> str:
    """The week picker at the top of Matchups (this week in the page; each
    finished week a ref)."""
    if not mw:
        return ""
    refs = mw.get("refs") or {}
    o = ['<div class="v2-mw" data-mw-cur="' + clean(mw["current"]) + '">'
         f'<button type="button" class="v2-mw-btn v2-tap" aria-expanded="false" aria-controls="mw-sheet" '
         f'data-mw-open><span><b>{clean(mw["label_week"])}</b> · {clean(mw["label_dates"])} · '
         f'<span data-mw-state>{clean(mw["label_state"])}</span></span><span aria-hidden="true">&#9662;</span></button>'
         '<div class="lh-card v2-mw-sheet" id="mw-sheet" hidden>']
    for x in mw["options"]:
        ref = refs.get(x["week"])
        attr = f" {_ref_attr(ref)}" if (ref is not None and x["state"] != "this week") else ""
        o.append(f'<a class="v2-mw-opt v2-tap" href="#/matchups/week/{clean(x["week"])}" data-mw="{clean(x["week"])}"'
                 f' data-mw-label="{clean(x["label"])}" data-mw-st="{clean(x["state"])}"'
                 f'{" aria-current=" + chr(34) + "true" + chr(34) if x["state"] == "this week" else ""}{attr}>'
                 f'<span>{clean(x["label"])}</span><em>{clean(x["state"])}</em></a>')
    o.append('</div></div><div class="v2-mw-past" data-mw-past hidden></div>')
    return "".join(o)


def build_weeks(vm: dict, put) -> dict:
    """Render each finished week's part (its cards, and the matchup pages of
    weeks before last week) through put(part id, html) -> ref. Returns
    {week: ref}."""
    from . import page
    mw = vm.get("mweeks")
    if not mw:
        return {}
    ids = _PartIds("mw")
    out = {}
    for w, blk in (mw.get("weeks") or {}).items():
        if blk.get("kind") == "future":            # BX2: an upcoming week's matchups, projected
            html = page._future_week(blk["list"])
            for fc in blk.get("pages") or []:
                html += page._future_page(fc, vm)
        else:
            html = page._last_week(blk["list"], ids, heading="Final scores", tipkey="past_week")
            for lc in blk.get("pages") or []:
                html += page._past_page(lc, vm, _PartIds(f"mwp{lc['id']}"))
        out[w] = put(f"week:{w}", names.paint(html, names.of(vm["teams"])))
    return out


JS = r"""
// BX1: the Box score segment and the Matchups week picker. Parts are opened
// as Team > Stats' are (published: HUB.part; the preview: a template
// element). Nothing computed.
function bxOpen(ref){
  if(typeof ref==='string'){var t=document.getElementById(ref);
    return t?Promise.resolve({html:t.innerHTML}):Promise.reject(new Error('missing'));}
  if(!ref||!window.HUB||!window.HUB.part){return Promise.reject(new Error('missing'));}
  return window.HUB.part(ref);
}
function bxFail(el,err){if(err&&err.message==='gone'){movedBox();}
  var p=document.createElement('p');p.className='v2-bx-load';
  p.textContent=(err&&err.message==='old browser')?'This browser is too old to open the box score.':
    'The box score could not be opened. Go back and try again.';el.textContent='';el.appendChild(p);}
function bxFrame(root){
  if(!root||root.getAttribute('data-loaded')||root._f){return;}
  root._f=bxOpen(JSON.parse(root.getAttribute('data-part'))).then(function(p){
    root.innerHTML=p.html;root.setAttribute('data-loaded','1');
    var b=root.querySelector('.v2-bx-body');if(b){root._week=b.innerHTML;}
    if(window.nameFit){window.nameFit(root);}
  },function(err){root._f=null;bxFail(root,err);});
}
window.bxRoute=function(scr){
  var bs=scr.querySelectorAll('.v2-bx[data-part]');
  for(var i=0;i<bs.length;i++){if(!bs[i].closest('[hidden]')){bxFrame(bs[i]);}}
};
function bxDay(btn){
  var root=btn.closest('.v2-bx');if(!root){return;}
  if(btn.getAttribute('aria-disabled')==='true'){return;}
  var key=btn.getAttribute('data-bx-day'),body=root.querySelector('.v2-bx-body');
  var cs=root.querySelectorAll('[data-bx-day]');
  for(var i=0;i<cs.length;i++){cs[i].setAttribute('aria-pressed',String(cs[i]===btn));}
  if(key==='week'){body.innerHTML=root._week||body.innerHTML;body.removeAttribute('data-k');return;}
  body.setAttribute('data-k',key);
  var w=document.createElement('p');w.className='v2-bx-load';w.textContent='Opening…';body.textContent='';body.appendChild(w);
  bxOpen(JSON.parse(btn.getAttribute('data-part'))).then(function(p){if(body.getAttribute('data-k')===key){
    body.innerHTML=p.html;if(window.nameFit){window.nameFit(body);}}},
    function(err){if(body.getAttribute('data-k')===key){bxFail(body,err);}});
}
// the week picker
function mwRoot(){return document.querySelector('.v2-mw');}
function mwShow(n){
  var r=mwRoot();if(!r){return;}
  var scr=r.closest('.v2-screen'),now=scr.querySelector('[data-mw-now]'),past=scr.querySelector('[data-mw-past]');
  var cur=r.getAttribute('data-mw-cur'),opt=n?r.querySelector('[data-mw="'+n+'"]'):null;
  if(!opt||n===cur){opt=r.querySelector('[data-mw="'+cur+'"]');n=cur;}
  var os=r.querySelectorAll('[data-mw]');
  for(var i=0;i<os.length;i++){if(os[i]===opt){os[i].setAttribute('aria-current','true');}else{os[i].removeAttribute('aria-current');}}
  var lab=opt.getAttribute('data-mw-label').split(' · ');
  var btn=r.querySelector('[data-mw-open]');btn.querySelector('b').textContent=lab[0];
  btn.querySelector('[data-mw-state]').textContent=opt.getAttribute('data-mw-st');
  btn.firstChild.childNodes[1].textContent=' · '+(lab[1]||'')+' · ';
  document.getElementById('mw-sheet').hidden=true;btn.setAttribute('aria-expanded','false');
  if(n===cur){past.hidden=true;now.hidden=false;return;}
  now.hidden=true;past.hidden=false;
  mwLoad(opt).then(function(html){if(r.getAttribute('data-mw-on')===n){past.innerHTML=html;
    if(window.ownFirst){window.ownFirst(past);}}},                 // R1: the viewer's game first
    function(err){bxFail(past,err);});
  r.setAttribute('data-mw-on',n);
  past.innerHTML='<p class="v2-bx-load">Opening…</p>';
}
// a week's part: its cards (returned) and its matchup pages (moved into the page once)
function mwLoad(opt){
  if(opt._w){return opt._w;}
  var ref=opt.getAttribute('data-part');
  if(!ref){return Promise.reject(new Error('missing'));}
  opt._w=bxOpen(JSON.parse(ref)).then(function(p){
    var tmp=document.createElement('div');tmp.innerHTML=p.html;
    var main=document.querySelector('main'),scs=tmp.querySelectorAll('section.v2-screen'),have={};
    var all=screens();for(var a=0;a<all.length;a++){have[all[a].getAttribute('data-route')]=1;}
    for(var i=0;i<scs.length;i++){var rt=scs[i].getAttribute('data-route');
      if(!have[rt]){scs[i].hidden=true;main.appendChild(scs[i]);}else{scs[i].remove();}}
    return tmp.innerHTML;
  },function(err){opt._w=null;throw err;});
  return opt._w;
}
window.mwRoute=function(n){mwShow(n);};
// a matchup page of an earlier week: its week's part first, then route again
window.mwFind=function(r){
  var m=/^matchups\/w(\d+)-\d+/.exec(r),root=mwRoot();if(!m||!root){return false;}
  var opt=root.querySelector('[data-mw="'+m[1]+'"][data-part]');if(!opt||opt._done){return false;}
  mwLoad(opt).then(function(){opt._done=true;route();},function(){opt._done=true;route();});
  return true;
};
document.addEventListener('click',function(e){
  if(!e.target.closest){return;}
  var t=e.target.closest('[data-bx-day]');if(t){bxDay(t);return;}
  t=e.target.closest('[data-bx-team]');
  if(t){var v=t.closest('.v2-bx-view'),k=t.getAttribute('data-bx-team');
    var bs=v.querySelectorAll('[data-bx-team]');for(var i=0;i<bs.length;i++){bs[i].setAttribute('aria-pressed',String(bs[i]===t));}
    var xs=v.querySelectorAll('[data-bx-box]');for(var j=0;j<xs.length;j++){xs[j].hidden=(xs[j].getAttribute('data-bx-box')!==k);}
    if(window.nameFit){window.nameFit(v);}return;}
  t=e.target.closest('[data-mw-open]');
  if(t){var sh=document.getElementById('mw-sheet'),open=sh.hidden;sh.hidden=!open;t.setAttribute('aria-expanded',String(open));return;}
  t=e.target.closest('.lh-seg button[data-pane="box"]');
  if(t){var scr=t.closest('.v2-screen');if(scr){setTimeout(function(){window.bxRoute(scr);},0);}return;}
  // R1: a night of the Summary's chart opens that night in the Box score (its frame first)
  t=e.target.closest('[data-bx-go]');
  if(t){var sc2=t.closest('.v2-screen'),sb=sc2?sc2.querySelector('.lh-seg button[data-pane="box"]'):null;
    if(!sb){return;}
    var key=t.getAttribute('data-bx-go'),n=0;sb.click();
    (function wait(){var c=sc2.querySelector('.v2-bx [data-bx-day='+JSON.stringify(key)+']');
      if(c){if(c.getAttribute('aria-disabled')!=='true'){bxDay(c);}return;}
      if(++n<100){setTimeout(wait,50);}})();}
});
"""
