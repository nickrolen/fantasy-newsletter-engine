"""
hub_v2/page.py -- the new hub's renderer: the view model (view.py) as one
self-contained HTML page. Built beside modules/hub_page.py; the rules of its
docstring all carry over.

THE PAGE DISPLAYS; THE ENGINE COMPUTES. Every number printed is a payload
string, through clean() (the lore-tag strip and HTML escaping, rule 21). The
renderer does no arithmetic (tests pin it: no round/float/sum/sorted/max/min
in render's source). The page's script does none either, beyond the
payload's AGE in words (the reader's clock) and the stale banner after
STALE_HOURS -- hub_page's own rule, the same words -- and reordering table
rows by the orders the payload carries.

ONE SOURCE FOR EVERY VALUE: the stylesheet is tokens.css(LAYOUT_CSS):
tokens.json compiled into custom properties, the fonts embedded, bundle.css
as it is, then LAYOUT_CSS -- which may hold no hex colour and no px literal
(var(--token) only; media-query widths as {{token}}).

OFFLINE: no http(s) anywhere in the page, fonts embedded, icons inline SVG.

ROUTES (hash): #/home, #/matchups, #/matchups/<id>[/<segment>] and #/matchups/week/<n> (BX1:
page_box.py), #/teams, #/teams/<manager>,
#/players, #/players/<key>, #/players/compare/<a>[/<b>], #/market (4c3: page_market.py), #/league. Every screen is in the page; the script shows
the one the hash names (an unknown hash shows Home), so the back button
works and a deep link opens its screen after the unlock (the decrypt shell
keeps the hash).

PLAYER NAMES open the NEW player card (4c1): #/players/<key>, the card
rendered at build time (page_players.card_html) -- inline in preview, its
encrypted file published (HUB.cards() gives the index, HUB.part the card,
HUB.photo the headshot) -- with the 404 message "The hub has been updated:
reload the page to open player cards." Players, the card and Compare are
page_players.py; routes #/players, #/players/<key>, #/players/compare/<a>
(pick the second player) and #/players/compare/<a>/<b>.

MODES: preview (plaintext, output/hub_v2_preview.html, links to the current
page's sections from the placeholders) and publish (inside the decrypt shell;
publish.py; issues open through window.HUB).
"""

from __future__ import annotations

import json
from datetime import datetime
from urllib.parse import quote

from .text import clean, colh, colh_btn
from .infotips import tip
from . import page_players as pp
from . import page_market as pm
from . import page_league as pl
from . import page_sched as ps
from . import tones
from . import page_manager as pmg
from . import page_stats as pst
from . import page_box as pbx
from . import front_office as pfo
from . import names

# tap targets: an interactive element carries one of these classes (or sits
# in one of TAP_PARENTS); each class's CSS gives it at least tap-min (or
# row-min) of height. tests/test_hub_v2.py checks both halves. Chart tap
# strips (lh-c-hit) are the design's per-point hit areas: full plot height,
# keyboard-reachable, as wide as the point's share of the axis.
# HF1 (12-03, reviewer): "v2-fe-b", the flags' Copy buttons (min-height: --tap-min)
TAP_CLASSES = ("lh-card", "lh-rank", "lh-issuebar", "lh-back", "lh-link", "lh-iconbtn", "v2-tap", "lh-c-hit",
               "v2-fchip", "v2-btn", "v2-pick", "v2-bar", "v2-gtile", "v2-cell", "v2-dchip", "v2-ev-hit",
               "v2-oddslink", "v2-rank-team", "v2-tc-link", "v2-mc-link",
               "v2-fe-b", "v2-fit-a",
               "v2-nt-n") + pm.TAP_CLASSES + pl.TAP_CLASSES + ps.TAP_CLASSES \
    + pmg.TAP_CLASSES + pst.TAP_CLASSES + pbx.TAP_CLASSES + pfo.TAP_CLASSES
# 4c2: the roster table's Detailed chip groups (roster.GROUPS, plus "all"): the
# CSS shows a column when the table's data-group is one of its groups
DETAIL_GROUPS = ("value", "form", "schedule", "health", "keeper", "profile", "all")
TAP_PARENTS = ("lh-tabbar", "lh-seg", "lh-toggle", "lh-info")
# 5c (the tap sweep): a .v2-tap's 44-point area (its ::after) is centred on
# it, so where two tap targets sit one above the other (a player's name over
# his team chip: the draft, awards, Market's lists, trades) the later one's
# area lay over the bottom or top of the other: a tap on the drawn name
# opened the team. CSS cannot order every area under every target (the areas
# would fall under the rows' boxes), so the page's first click listener does
# it (PAGE_JS, "a tap reaches what is drawn"): a tap that reached a .v2-tap
# through its area, on a point where another tap target is drawn, goes to
# that target instead.

ICONS = {
    "home": 'M3 11l9-7 9 7v9a1 1 0 0 1-1 1h-5v-6h-6v6H4a1 1 0 0 1-1-1z',
    "matchups": 'M4 7h10M4 7l3-3M4 7l3 3M20 17H10M20 17l-3-3M20 17l-3 3',
    "teams": ('M16 11a3 3 0 1 0 0-6 3 3 0 0 0 0 6zM8 11a3 3 0 1 0 0-6 3 3 0 0 0 0 6zM2 20c0-3 3-5 6-5s6 2 6 5'
              'M14 15c3 0 8 1 8 5'),
    "players": 'M12 12a4 4 0 1 0 0-8 4 4 0 0 0 0 8zM4 21c0-4 4-6 8-6s8 2 8 6',
    "market": 'M4 7h16l-1.5 11a2 2 0 0 1-2 2h-9a2 2 0 0 1-2-2zM9 7a3 3 0 0 1 6 0',
    "league": 'M8 21h8M12 17v4M7 4h10v5a5 5 0 0 1-10 0zM7 6H4a3 3 0 0 0 3 4M17 6h3a3 3 0 0 1-3 4',
}

LAYOUT_CSS = """
.v2-app{min-height:100vh;display:flex;flex-direction:column;padding-bottom:var(--tabbar-height)}
.v2-main{width:100%;max-width:var(--page-max);margin:0 auto;flex:1}
[hidden]{display:none !important}
.v2-stack{display:flex;flex-direction:column;gap:var(--space-20);padding:var(--space-16)}
.v2-sec{display:flex;flex-direction:column;gap:var(--space-10)}
.v2-col{display:flex;flex-direction:column;gap:var(--space-20);min-width:0}
.v2-cols{display:flex;flex-direction:column;gap:var(--space-20)}
.v2-minw{min-width:0;display:flex;flex-direction:column}
.v2-gap8{gap:var(--space-8)}
.v2-p{margin:0;font-size:var(--type-body-size);line-height:var(--type-body-lh);color:var(--ink-2)}
.v2-stale-hd{display:flex;gap:var(--space-8);align-items:center;justify-content:space-between}
.v2-hdr-btns{display:flex;gap:var(--space-4);align-items:center}
.v2-me .v2-me-l{font-size:var(--type-meta-size);font-weight:800;white-space:nowrap}
.v2-mesheet{display:flex;flex-direction:column;gap:var(--space-8);margin:var(--space-8) var(--space-12) 0}
.v2-mesheet[hidden]{display:none}
.v2-me-teams{display:grid;grid-template-columns:minmax(0,1fr) minmax(0,1fr);gap:var(--space-8)}
.v2-me-pick{display:grid;grid-template-columns:auto minmax(0,1fr);gap:var(--space-8);align-items:center;text-align:left;background:var(--surface-subtle);border:var(--hairline) solid var(--line);border-radius:var(--radius-9);padding:var(--space-8);min-height:var(--tap-min);font:inherit;color:var(--ink);cursor:pointer}
.v2-me-pick[aria-pressed="true"]{border-color:var(--team);box-shadow:inset 0 0 0 var(--hairline) var(--team)}
.v2-me-none{background:none;border:0;color:var(--accent);font:inherit;font-size:var(--type-meta-size);font-weight:700;min-height:var(--tap-min);text-align:left;cursor:pointer}
.v2-vu,.v2-vu-chip,.v2-vu-v{display:none}
#hub .v2-mgr{font-weight:800;color:var(--team-ink)}
.v2-hm-sub{display:flex;justify-content:space-between;gap:var(--space-8);font-size:var(--type-label-size);font-weight:800;letter-spacing:var(--type-label-ls);text-transform:uppercase;color:var(--ink-3);margin-top:var(--space-4)}
.v2-hm-sub span+span{text-transform:none;letter-spacing:0;font-weight:600;text-align:right}
.v2-hm-best{display:grid;grid-template-columns:auto minmax(0,1fr) auto auto;align-items:center;gap:var(--space-8);min-height:var(--tap-min);border-bottom:var(--hairline) solid var(--line-soft)}
.v2-hm-mks{display:flex;flex-direction:column;align-items:flex-end;gap:var(--space-2)}
.lh-mono.v2-hm-fa{background:var(--surface-sunken);color:var(--ink-2)}
.v2-hm-fp{font-family:var(--font-display);font-size:var(--type-display-row-size);font-weight:700;white-space:nowrap}
.v2-hm-big small{font-family:var(--font-sans);font-size:var(--type-label-size);font-weight:700;color:var(--ink-3);margin-left:var(--space-2)}
.v2-hm-swing{display:flex;justify-content:space-between;align-items:center;gap:var(--space-8);min-height:var(--tap-min);padding:0 var(--space-10);background:var(--surface-subtle);border-radius:var(--radius-6);text-decoration:none;color:var(--ink);font-size:var(--type-body-size);font-weight:700}
.v2-hm-ton{display:flex;flex-direction:column;gap:var(--space-2);border-bottom:var(--hairline) solid var(--line-soft);padding-bottom:var(--space-6)}
.v2-hm-tlink{display:grid;grid-template-columns:auto minmax(0,1fr) auto;align-items:center;gap:var(--space-8);min-height:var(--tap-min);text-decoration:none;color:var(--ink)}
.v2-hm-big{font-family:var(--font-display);font-size:var(--type-display-sm-size);font-weight:700;white-space:nowrap}
.v2-hm-tags{display:flex;flex-wrap:wrap;gap:var(--space-6);align-items:center;padding-left:calc(var(--mono-36) + var(--space-8))}
.v2-hm-word{font-size:var(--type-label-size);font-weight:800;border-radius:var(--radius-pill);padding:var(--space-2) var(--space-8);background:var(--surface-sunken);color:var(--ink-2)}
.v2-hm-word--light{background:var(--status-q-tint);color:var(--status-q)}
.v2-hm-out{font-size:var(--type-meta-size);font-weight:700;color:var(--down)}
.v2-hm-win{display:flex;flex-direction:column;gap:var(--space-4);background:var(--surface-subtle);color:var(--ink);border-radius:var(--radius-9);padding:var(--space-10) var(--space-12)}
.v2-hm-win b{font-family:var(--font-display);font-size:var(--type-display-row-size);font-weight:700}
.v2-hm-win span{font-size:var(--type-meta-size);color:var(--ink-2)}
.v2-hm-open b{color:var(--up)}
.v2-hm-adds{display:grid;grid-template-columns:repeat(4,minmax(0,1fr));gap:var(--space-6)}
.v2-hm-ad{display:flex;flex-direction:column;align-items:center;gap:var(--space-2);background:var(--surface-subtle);border-radius:var(--radius-9);padding:var(--space-6);text-decoration:none;color:var(--ink);min-height:var(--tap-min)}
.v2-hm-ad b{font-family:var(--font-display);font-size:var(--type-display-row-size)}
.v2-hm-ad > span:last-child{font-size:var(--type-label-size);color:var(--ink-3);font-weight:700}
.v2-hm-ad.v2-hm-zero b{color:var(--down)}
.v2-hm-mv{display:grid;grid-template-columns:auto minmax(0,1fr);gap:var(--space-8);align-items:center;padding:var(--space-4) 0;font-size:var(--type-body-size)}
.v2-hm-block{display:grid;grid-template-columns:auto minmax(0,1fr);gap:var(--space-6);background:var(--surface-subtle);border-left:var(--space-4) solid var(--down);border-radius:var(--radius-6);padding:var(--space-8);font-size:var(--type-body-size)}
.v2-hm-foot{display:flex;justify-content:flex-end;gap:var(--space-16);border-top:var(--hairline) solid var(--line-soft)}
.v2-hm-err{color:var(--down);font-weight:700}
.v2-hm-planned{border-left-color:var(--ink-3)}
.v2-hm-block a,.v2-hm-mv a{white-space:nowrap}
.v2-hdr .lh-info{display:inline-flex}
.v2-hdr .lh-info>button{color:var(--ink-on-dark-2)}
.v2-hd-times>span{display:block;margin-top:var(--space-4)}
.v2-lock{font-size:var(--type-small-size);line-height:var(--type-small-lh);color:var(--ink-on-dark-3)}
.lh-tabbar{position:fixed;left:0;right:0;bottom:0;z-index:4}
.lh-seg button{min-height:var(--tap-min)}
.v2-tap{position:relative;cursor:pointer}
.v2-tap::after{content:"";position:absolute;left:0;right:0;top:50%;height:var(--tap-min);min-width:var(--tap-min);transform:translateY(-50%)}
button.v2-pl{all:unset;position:relative;cursor:pointer;color:var(--ink);font-weight:var(--type-row-weight);text-decoration:underline dotted var(--axis-strong);text-underline-offset:var(--space-2)}
a.v2-pl,a.lh-name{color:var(--ink);text-decoration:underline dotted var(--axis-strong);text-underline-offset:var(--space-2)}
button.lh-name{all:unset;position:relative;cursor:pointer;font-size:var(--type-row-size);font-weight:var(--type-row-weight);display:block;max-width:100%;overflow-wrap:anywhere;white-space:normal;color:var(--ink)}
.lh-name{white-space:normal;overflow:visible;text-overflow:clip;overflow-wrap:anywhere}
.v2-topbar{background:var(--surface);border-bottom:var(--hairline) solid var(--line);padding:0 var(--space-16);display:flex;align-items:center;justify-content:space-between;gap:var(--space-8)}
.v2-mono-72{--s:var(--mono-72)}
.v2-mono-36{--s:var(--mono-36)}
.v2-mono-28{--s:var(--mono-28)}
.v2-pic{position:relative}
.v2-pic::after{content:"";position:absolute;inset:0;border-radius:inherit;background:transparent center/cover no-repeat}
.v2-bigpic{position:absolute;inset:0;width:100%;height:100%;object-fit:cover;border-radius:inherit;opacity:0}
.v2-bigpic-on .v2-bigpic{opacity:1}
.v2-bigpic-on::after{content:none}
.v2-mcard{text-decoration:none;color:var(--ink);gap:var(--space-12);position:relative}
.v2-mc-res{display:inline-block;font-family:var(--font-sans);font-size:var(--type-small-size);line-height:var(--type-small-lh);font-weight:800;border-radius:var(--radius-pill);padding:var(--space-2) var(--space-8);background:var(--surface-sunken);color:var(--ink-3)}
.v2-mc-res--won{background:var(--team-tint);color:var(--team-ink)}
.v2-mc-chips{display:flex;flex-wrap:wrap;gap:var(--space-4);justify-content:center}
.v2-bchip{display:inline-flex;align-items:center;font-family:var(--font-sans);font-size:var(--type-small-size);line-height:var(--type-small-lh);font-weight:700;border-radius:var(--radius-pill);padding:var(--space-2) var(--space-8);background:var(--surface-sunken);color:var(--ink-2);white-space:nowrap}
.v2-bchip--light{background:var(--status-q-tint);color:var(--status-q)}
.v2-bchip--team{background:var(--team-tint);color:var(--team-ink)}
.v2-bchip--up{color:var(--up);background:color-mix(in srgb,var(--up) 10%,var(--surface))}
.v2-bchip--down{color:var(--down);background:color-mix(in srgb,var(--down) 10%,var(--surface))}
.v2-bchips{display:flex;flex-wrap:wrap;gap:var(--space-6)}
.v2-wa{width:100%;border-collapse:collapse;table-layout:fixed;font-variant-numeric:tabular-nums}
.v2-wa th,.v2-wa td{padding:var(--space-6) 0;text-align:right;vertical-align:top;font-size:var(--type-body-size);font-weight:600;overflow-wrap:anywhere}
.v2-wa tbody th{text-align:left;color:var(--ink-2)}
.v2-wa thead th{font-size:var(--type-meta-size);font-weight:800}
.v2-wa tbody tr{border-top:var(--hairline) solid var(--line-soft)}
.v2-wa thead td{width:44%}
.v2-wa td b{font-weight:800}
.v2-wa td .lh-sub{display:block;font-weight:600}
.v2-wa-h{margin:0;padding-top:var(--space-8);font-size:var(--type-meta-size);font-weight:800;color:var(--ink-2)}
.v2-wa-chips{display:flex;flex-wrap:wrap;gap:var(--space-6);align-items:center}
.v2-wa-chips .lh-chip{white-space:normal;min-width:0;max-width:100%;overflow-wrap:anywhere;box-sizing:border-box}
.v2-wa-tag--out{color:var(--status-out)}.v2-wa-tag--q{color:var(--status-q)}
.v2-wa-watch{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:var(--space-12)}
.v2-wa-p{display:flex;flex-direction:column;align-items:flex-start;min-height:var(--tap-min);min-width:0;max-width:100%;overflow-wrap:anywhere}
.v2-wa-p .v2-pl,.v2-wa-p>span:first-child{font-size:var(--type-body-size);font-weight:700;text-align:left;min-width:0;max-width:100%;white-space:normal}
.v2-wa-watch>div{gap:var(--space-8)}
.v2-nt{display:flex;flex-direction:column;gap:var(--space-8)}
.v2-nt-row{display:grid;grid-template-columns:repeat(7,minmax(0,1fr));gap:var(--space-4);align-items:end}
button.v2-nt-n{all:unset;box-sizing:border-box;display:flex;flex-direction:column;align-items:center;gap:var(--space-4);min-height:var(--tap-min);min-width:0;cursor:pointer}
button.v2-nt-n:focus-visible{outline:var(--space-2) solid var(--accent);outline-offset:var(--space-2)}
.v2-nt-top{font-size:var(--type-small-size);font-weight:800;color:var(--ink-3);min-height:var(--space-14);white-space:nowrap}
.v2-nt-top.lh-team-text{color:var(--team)}
.v2-nt-bars{display:flex;gap:var(--space-2);align-items:flex-end;height:calc(var(--space-24) * 4)}
.v2-nt-b{display:block;width:var(--space-12);background:var(--team);border-radius:var(--radius-3) var(--radius-3) 0 0}
.v2-nt-p .v2-nt-b{background:transparent;box-shadow:inset 0 0 0 var(--hairline) var(--team);border:var(--hairline) dashed var(--team);border-bottom:0}
.v2-nt-d{display:flex;flex-direction:column;align-items:center;font-size:var(--type-small-size);font-weight:700;color:var(--ink-2);line-height:1.1}
.v2-nt-d small{font-size:var(--type-small-size);font-weight:600;color:var(--ink-3)}
.v2-blurb{display:flex;flex-direction:column;gap:var(--space-6)}
.v2-blurb + .v2-blurb{border-top:var(--hairline) solid var(--line-soft);padding-top:var(--space-12)}
.v2-blurb .v2-p b{font-weight:800}
.v2-blurb[data-blurb="issue"]{gap:var(--space-10)}
button.v2-from{border:0;background:none;padding:0;font-family:inherit;cursor:pointer;align-self:flex-end}
.v2-mc-link{position:absolute;inset:0;border-radius:inherit;min-height:var(--tap-min);z-index:0}
.v2-mcard>span{position:relative;pointer-events:none}
.v2-mc-who{display:grid;grid-template-columns:auto minmax(0,1fr) minmax(0,1fr) auto;align-items:center;column-gap:var(--space-8)}
.v2-mc-id--b{text-align:right;align-items:flex-end}
.v2-mc-sb{display:grid;grid-template-columns:minmax(0,1fr) auto minmax(0,1fr);align-items:start;column-gap:var(--space-6);text-align:center}
.v2-mc-t{display:flex;flex-direction:column;align-items:center;gap:var(--space-4);min-width:0}
.v2-mc-score{display:block;font-size:var(--type-display-hero-size);line-height:var(--type-display-hero-lh);font-weight:var(--type-display-hero-weight);letter-spacing:var(--type-display-hero-ls);color:var(--team)}
.v2-mc-vs{align-self:start;padding-top:var(--space-10);font-family:var(--font-sans);font-size:var(--type-body-size);font-weight:800;letter-spacing:var(--type-eyebrow-ls);color:var(--ink-3)}
.v2-mc-pill{all:unset;position:relative;cursor:pointer;pointer-events:auto;z-index:1;display:inline-block;font-family:var(--font-sans);font-size:var(--type-small-size);line-height:var(--type-small-lh);font-weight:800;white-space:nowrap;border-radius:var(--radius-pill);padding:var(--space-2) var(--space-6);background:var(--surface-sunken);color:var(--ink-3)}
.v2-bet-tile{position:relative;z-index:1;text-decoration:none;color:inherit;border:var(--hairline) solid var(--accent);background:var(--surface)}
.v2-bet-tile .v2-bet-go{font-size:var(--type-small-size);font-weight:800;color:var(--accent)}
.v2-bet-strip{display:block;font-size:var(--type-small-size);font-weight:700;color:var(--up)}
.v2-bet-line{display:block}
.v2-mc-pill--up{color:var(--up);background:color-mix(in srgb,var(--up) 10%,var(--surface))}
.v2-mc-pill--down{color:var(--down);background:color-mix(in srgb,var(--down) 10%,var(--surface))}
.v2-mc-proj{font-weight:600}
.v2-mc-wlab{display:flex;justify-content:space-between;gap:var(--space-8);margin-top:calc(-1 * var(--space-6));font-size:var(--type-meta-size);font-weight:800}
.v2-mc-day{text-align:center;margin-top:calc(-1 * var(--space-8));font-size:var(--type-meta-size);font-weight:700;color:var(--ink-3)}
.v2-mpts{display:flex;flex-direction:column;align-items:flex-end}
.lh-mrow__name{white-space:normal;overflow-wrap:anywhere}
.v2-banked{font-size:var(--type-display-sm-size);font-weight:600}
.v2-mfoot{display:flex;align-items:center;justify-content:space-between;gap:var(--space-8);padding-top:var(--space-10)}
.v2-note{font-size:var(--type-meta-size);color:var(--ink-2);min-width:0}
.v2-details{font-size:var(--type-meta-size);font-weight:700;color:var(--accent);white-space:nowrap}
.v2-name14{font-size:var(--type-row-size)}
.v2-dsp-sm{font-size:var(--type-display-sm-size);font-weight:700}
.v2-teamgrid{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:var(--space-10)}
.v2-tcard{text-decoration:none;color:var(--ink);gap:var(--space-10);position:relative}
.v2-tc-link{position:absolute;inset:0;border-radius:inherit;min-height:var(--tap-min);z-index:0}
.v2-tcard .v2-tc-top,.v2-tcard .v2-nested2{position:relative;pointer-events:none}
.v2-tcard .v2-tc-odds{pointer-events:auto;position:relative;z-index:1}
.v2-oddslink{text-decoration:none;color:inherit;min-height:var(--tap-min);cursor:pointer}
.v2-rankrow{display:grid;grid-template-columns:minmax(0,1fr) auto;align-items:stretch;column-gap:var(--space-8);border-top:var(--hairline) solid var(--line-soft)}
.v2-rank-team{display:grid;grid-template-columns:var(--space-20) calc(2 * var(--space-14)) minmax(0,1fr);align-items:center;column-gap:var(--space-8);min-height:var(--row-min);text-decoration:none;color:var(--ink)}
.v2-rank-odds{display:grid;grid-template-columns:calc(4 * var(--space-16)) calc(5 * var(--space-10));align-items:center;column-gap:var(--space-8);min-height:var(--row-min)}
.lh-chart.v2-hl [data-m]{opacity:.22;transition:opacity .15s}
.lh-chart.v2-hl [data-m].v2-hl-on{opacity:1}
.lh-chart.v2-hl [data-m].v2-hl-on .lh-c-line{stroke-width:3.5}
.v2-tc-top{display:flex;align-items:center;gap:var(--space-8);min-width:0}
.v2-tname{font-size:var(--type-row-size);font-weight:800;overflow-wrap:anywhere}
.v2-nested2{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:var(--space-6)}
.v2-tb{display:flex;flex-direction:column;gap:var(--space-6);padding-top:var(--space-10)}
.v2-tb-head{display:flex;align-items:center;justify-content:space-between;gap:var(--space-8)}
.v2-tb-team{display:flex;align-items:center;gap:var(--space-8);font-size:var(--type-body-size);font-weight:800;color:var(--ink);text-decoration:none}
.v2-tb-text{font-size:var(--type-body-size);line-height:var(--type-body-lh);color:var(--ink-2)}
.v2-heat{grid-template-columns:minmax(0,2fr) repeat(var(--n),minmax(0,1fr))}
.v2-heat--tot{grid-template-columns:minmax(0,2fr) repeat(var(--n),minmax(0,1fr)) minmax(0,1fr)}
.v2-heat-h{font-size:var(--type-small-size);font-weight:800;color:var(--ink-3);text-transform:uppercase;letter-spacing:var(--type-label-ls)}
.v2-heat-h span{text-align:center;display:flex;flex-direction:column}
.v2-heat-lab{font-size:var(--type-meta-size);font-weight:800;display:flex;align-items:center;gap:var(--space-6);min-width:0;overflow-wrap:anywhere}
.v2-heat-tot{font-family:var(--font-display);font-size:var(--type-display-sm-size);font-weight:700;text-align:right}
.v2-heat-rows{display:flex;flex-direction:column;gap:var(--space-4)}
.lh-heat__cell.v2-s0{background:var(--surface-sunken);color:var(--ink-3)}
.v2-heat-a{color:var(--ink);text-decoration:none;display:flex;align-items:center;gap:var(--space-6);min-width:0}
.lh-chart .v2-c-dash{stroke-dasharray:6 4}
.lh-chart .v2-c-dot{stroke-dasharray:1.5 4}
.lh-chart .v2-c-mirror{stroke-width:1.5;opacity:.45}
.lh-chart .v2-c-pt{fill:var(--team);stroke:var(--surface);stroke-width:1.5}
.lh-chart .v2-c-pt.v2-c-dash,.lh-chart .v2-c-pt.v2-c-dot{fill:var(--surface);stroke:var(--team);stroke-width:2;stroke-dasharray:none}
.lh-chart .v2-c-lab-dash,.lh-chart .v2-c-lab-dot{font-style:italic}
.lh-chart .v2-c-lead{stroke:var(--team);stroke-width:1;opacity:.6}
.lh-chart .v2-c-ytitle{font-size:var(--type-small-size);fill:var(--ink-3);font-weight:700}
.v2-colh{background:none;border:0;padding:0;margin:0;font:inherit;color:inherit;text-transform:inherit;letter-spacing:inherit;cursor:pointer;min-height:var(--tap-min);text-align:inherit}
.v2-heat-h .v2-colh{display:flex;flex-direction:column;align-items:center;justify-content:center;width:100%}
.v2-cmp-lab.v2-colh{justify-self:center}
.v2-colpop{z-index:30;width:auto;max-width:min(calc(100vw - 2 * var(--space-16)),calc(24 * var(--space-12)))}
.v2-colpop span{display:block}
.v2-colsort{display:flex!important;align-items:center;gap:var(--space-10);margin-top:var(--space-8)}
.v2-colsort-b{min-height:var(--tap-min);padding:0 var(--space-16);background:var(--surface);color:var(--ink);border:0;border-radius:var(--radius-pill);font-weight:800}
.v2-colsort-st{color:var(--ink-on-dark-2)}
.v2-issuerow{display:flex;align-items:stretch;background:var(--surface);border-bottom:var(--hairline) solid var(--line)}
.v2-issuerow .lh-issuebar{flex:1;min-width:0;border-bottom:0}
.v2-allissues{padding:0 var(--space-16);white-space:nowrap;flex:none}
button.lh-issuebar{width:100%;border:0;border-bottom:var(--hairline) solid var(--line);cursor:pointer;text-align:left}
.v2-ib{display:flex;align-items:center;gap:var(--space-10);min-width:0;color:var(--ink-2)}
.v2-mside a{color:var(--ink);text-decoration:none}
.lh-chart .lh-c-hit{outline:none}
.lh-chart .v2-dot{fill:var(--team)}
.lh-chart .v2-sel{fill:none;stroke:var(--ink-strong);stroke-width:1.5}
.v2-mhead{background:var(--surface);border-bottom:var(--hairline) solid var(--line);padding:var(--space-14) var(--space-16);display:flex;flex-direction:column;gap:var(--space-12)}
.v2-mside{display:grid;grid-template-columns:auto minmax(0,1fr) auto;align-items:center;column-gap:var(--space-10)}
.v2-score{font-family:var(--font-display);font-size:var(--type-display-xl-size);line-height:var(--type-display-xl-lh);font-weight:700;font-variant-numeric:tabular-nums;text-align:right}
.v2-wbar-l{display:flex;justify-content:space-between;font-size:var(--type-meta-size);font-weight:800}
.v2-pane{display:flex;flex-direction:column;gap:var(--space-14)}
.v2-para{display:flex;flex-direction:column;gap:var(--space-4)}
.v2-para + .v2-para{border-top:var(--hairline) solid var(--line-soft);padding-top:var(--space-10)}
.v2-missing{display:grid;grid-template-columns:auto minmax(0,1fr) auto;column-gap:var(--space-10);align-items:center;min-height:var(--row-min)}
.v2-scroll{overflow-x:auto}
.v2-rt[data-mode="simple"] .v2-det{display:none}
.v2-rt .v2-sticky{position:sticky;left:0;background:var(--surface);z-index:1;max-width:45vw}
.v2-rt th.v2-sticky{background:var(--surface-subtle)}
.v2-rt tr.lh-inactive .v2-sticky{background:var(--row-inactive)}
.v2-chips{display:inline-flex;gap:var(--space-4);margin-left:var(--space-4);vertical-align:middle}
.v2-pad{padding:var(--space-12) var(--space-14)}
.v2-fit{display:flex;flex-direction:column;margin:0 var(--space-14) var(--space-8);padding:0 var(--space-10);border-left:var(--space-2) solid var(--status-q)}
.v2-fit-h{display:flex;align-items:center;gap:var(--space-4);min-height:var(--tap-min)}
.v2-fit-a{display:inline-flex;align-items:center;min-height:var(--tap-min);font-size:var(--type-body-size);font-weight:700;color:var(--accent);text-decoration:none}
.v2-fit-x{display:flex;flex-wrap:wrap;align-items:center;column-gap:var(--space-6);font-size:var(--type-meta-size);color:var(--ink-2)}
.v2-fit-x .v2-fit-a{font-size:inherit}
.v2-keep{display:grid;grid-template-columns:var(--space-32) minmax(0,1fr) minmax(0,1fr) auto;column-gap:var(--space-8);align-items:center;min-height:var(--row-min);border-top:var(--hairline) solid var(--line-soft)}
.v2-keepv{font-size:var(--type-body-size);font-weight:700;text-align:right}
.v2-keep--out .lh-bar-h>span{background:var(--seq-2)}
.v2-keep-cut{display:flex;align-items:center;gap:var(--space-8);font-size:var(--type-label-size);font-weight:700;color:var(--ink-3)}
.v2-keep-cut::before{content:"";flex:1;border-top:var(--hairline) dashed var(--ink-3)}
.v2-keep-cut + .v2-keep{border-top:0}
.v2-move{display:grid;grid-template-columns:minmax(0,1fr) auto;column-gap:var(--space-10);padding-top:var(--space-10);align-items:start}
.v2-mvp{display:block;font-size:var(--type-body-size);line-height:var(--type-body-lh)}
.v2-mk{font-weight:800;display:inline-block;min-width:var(--space-14)}
.v2-mk--add{color:var(--up)}.v2-mk--drop{color:var(--down)}.v2-mk--trade{color:var(--ink-2)}
.v2-hdr-team{display:flex;align-items:center;gap:var(--space-14);padding:var(--space-14) var(--space-16);background:var(--surface);border-bottom:var(--hairline) solid var(--line)}
.v2-tstat{display:flex;flex-wrap:wrap;align-items:center;column-gap:var(--space-6);margin-top:var(--space-4)}
.v2-hdr-name{margin:0;font-family:var(--font-display);font-size:var(--type-display-lg-size);line-height:var(--type-display-lg-lh);font-weight:700}
.v2-kpi-head{display:flex;align-items:center;gap:var(--space-4)}
.lh-kpi .lh-delta,.lh-kpi .lh-kpi__ctx{white-space:normal}
.v2-readout-h{font-weight:800;color:var(--ink)}
.v2-issue{position:fixed;inset:0;background:var(--surface);z-index:10;display:flex;flex-direction:column}
.v2-issue iframe{flex:1;border:0;width:100%}
.lh-sechead>.lh-info{flex:1;align-items:center}
.lh-sechead .v2-info-meta{order:1;margin-left:auto;padding-left:var(--space-10)}
.lh-sechead .lh-meta{text-align:right}
.v2-dchips,.v2-ts-chips,.v2-lg-chips,.v2-bx-days{scrollbar-width:none;-webkit-mask-image:linear-gradient(90deg,var(--ink) 88%,transparent);mask-image:linear-gradient(90deg,var(--ink) 88%,transparent)}
.v2-dchips::after,.v2-ts-chips::after,.v2-lg-chips::after,.v2-bx-days::after{content:"";flex:none;width:var(--space-32)}
.v2-foot{padding:var(--space-16);font-size:var(--type-small-size);color:var(--ink-2);text-align:center}
.v2-forget{all:unset;position:relative;cursor:pointer;color:var(--accent);font-weight:700}
.v2-ask{position:fixed;left:0;right:0;bottom:var(--tabbar-height);z-index:12;display:flex;justify-content:center;padding:var(--space-16)}
.v2-ask-box{width:100%;max-width:var(--reading-max);background:var(--dark);color:var(--ink-on-dark);border-radius:var(--radius-14);padding:var(--space-14) var(--space-16);display:flex;flex-direction:column;gap:var(--space-12);font-size:var(--type-body-size);line-height:var(--type-body-lh);text-align:left}
.v2-ask-row{display:flex;gap:var(--space-8);justify-content:flex-end}
.lh-info__pop{max-width:calc(100vw - 2 * var(--space-16))}
.lh-info__pop.v2-pop-out{z-index:30}
.v2-banner{background:var(--status-out-tint);color:var(--status-out);padding:var(--space-10) var(--space-16);font-size:var(--type-body-size);font-weight:700}
.v2-calm{background:var(--surface-sunken);color:var(--ink-2);padding:var(--space-10) var(--space-16);font-size:var(--type-body-size)}
.v2-check{background:var(--dark);color:var(--ink-on-dark);padding:var(--space-10) var(--space-16);font-size:var(--type-meta-size);white-space:pre-wrap}
.lh-heat__cell.v2-cell{min-height:var(--tap-min);height:auto;width:100%;border:0;padding:0;font-family:inherit;cursor:pointer}
.v2-cell--sub{flex-direction:column;gap:0;line-height:1.1}
.v2-cell-sub{font-size:var(--type-small-size);font-weight:700}
.v2-cell[aria-expanded="true"]{outline:var(--hairline) solid var(--ink-strong);outline-offset:var(--space-2)}
.lh-chart .v2-ev--up{stroke:var(--up)}
.lh-chart .v2-ev-hit{fill:transparent;cursor:pointer;outline:none}
.lh-chart .v2-ev-hit:focus-visible{stroke:var(--accent);stroke-width:2}
.lh-table th button.v2-tap{position:relative}
.v2-rt th button.v2-tap{min-width:var(--tap-min);justify-content:flex-end}
.v2-rt th.v2-sticky button.v2-tap{justify-content:flex-start}
.v2-rt .v2-dc{display:none}
.v2-rt[data-mode="detailed"] .v2-sc{display:none}
.v2-dchips{display:flex;gap:var(--space-6);overflow-x:auto;padding:0 var(--space-14) var(--space-8)}
button.v2-dchip{min-height:var(--tap-min);padding:0 var(--space-12);border:var(--hairline) solid var(--line);border-radius:var(--radius-pill);background:var(--surface);font-family:inherit;font-size:var(--type-meta-size);font-weight:800;color:var(--ink-2);white-space:nowrap;cursor:pointer}
button.v2-dchip[aria-selected="true"]{background:var(--dark);color:var(--ink-on-dark);border-color:var(--dark)}
.v2-gnote{display:none}
.v2-ovrd{font-size:var(--type-small-size);font-weight:700;margin-left:var(--space-2)}
.v2-ovrd--up{color:var(--up)}.v2-ovrd--down{color:var(--down)}.v2-ovrd--flat{color:var(--ink-3)}
.v2-rt .lh-spark{display:inline-block;vertical-align:middle}
.v2-lcard{text-decoration:none;color:var(--ink);gap:var(--space-8)}
.v2-lline{font-size:var(--type-meta-size);color:var(--ink-2)}
.v2-lverdict{font-size:var(--type-meta-size);font-weight:800;color:var(--ink)}
.v2-won{font-weight:800}
@media (min-width:{{bp-mid}}){
 .lh-kpis{grid-template-columns:repeat(4,minmax(0,1fr))}
}
@media (min-width:{{bp-wide}}){
 .v2-app{padding-bottom:0}
 .v2-ask{bottom:0}
 .v2-hdr{order:-3}
 .v2-stale-wrap{order:-2}
 .lh-tabbar{order:-1;position:sticky;top:0;bottom:auto;height:auto;border-top:0;border-bottom:var(--hairline) solid var(--line);display:flex;justify-content:center;gap:var(--space-24);padding:var(--space-4) var(--space-16)}
 .lh-tabbar a{flex-direction:row;gap:var(--space-6);font-size:var(--type-body-size);padding:0 var(--space-8)}
 .v2-cols{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));align-items:start}
}
"""
# HF1: Home's flags line (shown only to the commissioner's "I'm...": flags_css)
LAYOUT_CSS += (
    ".v2-flags{display:none;background:var(--status-q-tint);border-radius:var(--radius-14);overflow:hidden}"
    ".v2-fl-head{display:flex;justify-content:space-between;align-items:center;gap:var(--space-10);"
    "min-height:var(--tap-min);padding:0 var(--space-16);color:var(--status-q);cursor:pointer;list-style:none}"
    ".v2-fl-head::-webkit-details-marker{display:none}"
    ".v2-flags[open] .v2-fl-chev{transform:rotate(90deg)}"
    ".v2-fl-body{background:var(--surface)}"
    ".v2-fl,.v2-fl-err{padding:var(--space-10) var(--space-16);border-top:var(--hairline) solid var(--line)}"
    ".v2-fl-w{display:block;color:var(--ink-2)}"
    ".v2-fe{display:flex;align-items:center;justify-content:space-between;gap:var(--space-8);"
    "background:var(--surface-sunken);border-radius:var(--radius-9);padding:var(--space-6) var(--space-10);"
    "margin-top:var(--space-6)}"
    ".v2-fe i{display:block;font-style:normal;font-size:var(--type-label-size);color:var(--ink-3)}"
    ".v2-fe code{font:inherit;font-weight:600}"
    ".v2-fe-b{border:0;border-radius:var(--radius-6);background:var(--accent);color:var(--ink-on-dark);"
    "font:inherit;font-weight:700;padding:0 var(--space-16);min-height:var(--tap-min)}"
    ".v2-fl-err{margin:0;color:var(--status-out);font-weight:700}"
    ".v2-fl-gh{display:flex;justify-content:space-between;align-items:center;min-height:var(--tap-min);"
    "padding:0 var(--space-16);border-top:var(--hairline) solid var(--line);font-weight:700}"
    # ID2 (Nick 12-11): each flag is also a card in his GM; the row links to it beside the Copy buttons
    ".v2-fl-gm{display:inline-flex;align-items:center;min-height:var(--tap-min);font-weight:700}"
    # IW2 (Nick 12-19): a mid-week IL change leads the line in red; its row has a red edge, chips and no Copy
    ".v2-fl-ilh{color:var(--status-out)}"
    ".v2-fl-il{border-left:var(--space-4) solid var(--status-out)}"
    ".v2-fl-m{color:var(--ink-2)}"
    ".v2-fl-chips{display:flex;flex-wrap:wrap;gap:var(--space-6);margin-top:var(--space-6)}"
    ".v2-fl-chips .lh-chip{white-space:normal;min-width:0}"
    ".v2-fl-hot{background:var(--status-out-tint);color:var(--status-out)}"
)
LAYOUT_CSS += ps.CSS                       # 5d2: Team > Schedule, Matchups > Next week
LAYOUT_CSS += tones.CSS                    # S7: the week colours (every screen that tones a week)
# 4c2: one rule per Detailed chip group: the table shows a column when its
# data-group is one of the column's groups; the group's note shows likewise
LAYOUT_CSS += "".join(f'.v2-rt[data-mode="detailed"][data-group="{g}"] .v2-g-{g}{{display:table-cell}}\n'
                      f'.v2-rtwrap[data-mode="detailed"][data-group="{g}"] .v2-gnote[data-gnote="{g}"]'
                      '{display:block}\n' for g in DETAIL_GROUPS)


# =============================================================================
# small pieces
# =============================================================================

def _icon(path: str, size: str = "20") -> str:
    return (f'<svg width="{size}" height="{size}" viewBox="0 0 24 24" fill="none" stroke="currentColor" '
            f'stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">'
            f'<path d="{path}"/></svg>')


WARN = ('<svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" '
        'aria-hidden="true"><circle cx="12" cy="12" r="9"/><path d="M12 7v6M12 16h.01"/></svg>')
INFO = ('<svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" '
        'aria-hidden="true"><circle cx="12" cy="12" r="9"/><path d="M12 11v5M12 8h.01"/></svg>')
DOC = ('<svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" '
       'aria-hidden="true"><rect x="4" y="3" width="16" height="18" rx="2"/><path d="M8 8h8M8 12h8M8 16h5"/></svg>')
CHAT = ('<svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" '
        'stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">'
        '<path d="M21 12a8 8 0 0 1-11.6 7.1L4 20l1.1-4.6A8 8 0 1 1 21 12z"/></svg>')
CHEV = ('<svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" '
        'aria-hidden="true"><path d="M9 6l6 6-6 6"/></svg>')
BACK = ('<svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" '
        'aria-hidden="true"><path d="M15 6l-6 6 6 6"/></svg>')


class _Ids:
    def __init__(self):
        self.n = 0

    def next(self, p: str) -> str:
        self.n += 1
        return f"{p}{self.n}"


def _status_line(st: dict, ids: "_Ids") -> str:
    """V5: the team page header's status ("Rebuild \u00b7 set 12-10", or "Balanced (not set)") and its info tip:
    who sets it and what it does to Advice (the config's words, team_status.advice_line)."""
    return (f'<span class="v2-tstat"><span class="lh-label">Team status</span>'
            f'<span class="lh-status lh-status--neutral">{clean(st["chip"])}</span>'
            + _info_text(ids, "Team status", st["tip"]) + "</span>")


def _info_text(ids: "_Ids", title: str, body: str) -> str:
    """_info with its words given (V5: a tip whose text is the config's, per team)."""
    pid = ids.next("tip")
    return (f'<span class="lh-info"><button type="button" aria-expanded="false" aria-controls="{pid}" '
            f'aria-label="What {clean(title)} means">{INFO}</button><span class="lh-info__pop" id="{pid}" role="note" '
            f'hidden><b>{clean(title)}</b>{clean(body)}</span></span>')


def _info(ids: _Ids, key: str, meta: str = "") -> str:
    title, body = tip(key)
    pid = ids.next("tip")
    return (f'<span class="lh-info">' + (f'<span class="lh-meta v2-info-meta">{clean(meta)}</span>' if meta else "")
            + f'<button type="button" aria-expanded="false" aria-controls="{pid}" aria-label="What {clean(title)} means">'
            f'{INFO}</button><span class="lh-info__pop" id="{pid}" role="note" hidden><b>{clean(title)}</b>'
            f'{clean(body)}</span></span>')


def _pictures_style(pics: list) -> str:
    """4c3: each team picture once, as its slot's TeamMark background (data
    URIs: the page stays offline; encrypted in publish mode). Only base64
    characters reach the style, so nothing in it can close it."""
    import re as _re
    rules = []
    for p in pics:
        if not _re.fullmatch(r"data:image/(jpeg|png|gif|webp);base64,[A-Za-z0-9+/=]+", p["uri"]) \
                or p["slot"] not in ("blue", "orange", "teal", "plum"):
            raise ValueError(f"a team picture that is not a base64 image data URI (slot {p['slot']!r})")
        rules.append(f'.v2-pic-{p["slot"]}::after{{background-image:url("{p["uri"]}")}}')
    return f'<style id="v2-pics">{"".join(rules)}</style>' if rules else ""


def _pl(name: str, card, cls: str = "v2-pl v2-tap") -> str:
    """A player's name: a button that opens his current card when he has one."""
    if card:
        return f'<button type="button" class="{cls}" data-card="{clean(card)}">{clean(name)}</button>'
    return f'<span>{clean(name)}</span>'


def _mono(team: dict, size: str = "") -> str:
    """TeamMark: the monogram in the manager's colour, with his picture drawn
    over it when the page has one (4c3; v2-pic-<slot>, defined once in the
    page's pictures style). A picture that fails to draw leaves the monogram."""
    pic = f' v2-pic v2-pic-{team["slot"]}' if team.get("pic") else ""
    ref = team.get("pic_ref") if size == "72" else None      # 5b: the full picture, a lazy part
    big = f" data-pic='{clean(json.dumps(ref, separators=(',', ':')))}'" if ref else ""
    return f'<span class="lh-mono {team["cls"]}{" v2-mono-" + size if size else ""}{pic}"{big} aria-hidden="true">' \
           f'{clean(team["mono"])}</span>'


def _chip(c: dict) -> str:
    kind = {"out": "out", "q": "q", "il": "il"}.get(c["kind"], "neutral")
    return f'<span class="lh-status lh-status--{kind}">{clean(c["text"])}</span>'


def _spark(sp: dict, aria: str) -> str:
    return (f'<svg class="lh-spark" width="{sp["w"]}" height="{sp["h"]}" viewBox="0 0 {sp["w"]} {sp["h"]}" '
            f'role="img" aria-label="{clean(aria)}"><polyline points="{sp["points"]}"/>'
            f'<circle cx="{sp["cx"]}" cy="{sp["cy"]}" r="3"/></svg>')


def _segs(segs) -> str:
    out = []
    for x in segs:
        if x.get("card"):
            out.append(_pl(x["t"], x["card"]))
        else:
            t = x["t"]
            lead, trail = t[:len(t) - len(t.lstrip())], t[len(t.rstrip()):]
            out.append((lead + clean(t) + trail) if t.strip() else t.replace("<", "").replace(">", ""))
    return "".join(out)


LAZY_TOKEN = "@@v2-screen-part-{n}@@"


def _lazy(html: str, vm: dict) -> str:
    """5b (the first load): published, a screen whose route is in
    vm["lazy_screens"] (the team pages and last week's matchup pages,
    publish.LAZY_SCREENS) leaves the page: its content is kept in
    vm["_screen_html"] (publish.build seals each as a part) and the page
    keeps the screen's own tag, its top bar and "Opening...", with
    data-screen-part (LAZY_TOKEN, filled with the part's ref by
    publish.build). route() opens the part on the screen's first show and
    routes again. Anywhere else (the preview), the screen as it is."""
    import re as _re
    import html as _h
    lz = vm.get("lazy_screens")
    if not lz:
        return html
    m = _re.match(r'(<section class="v2-screen" data-route="([^"]+)"[^>]*>)(.*)</section>\Z', html, _re.S)
    if not m or _h.unescape(m.group(2)) not in lz:
        return html
    store = vm.setdefault("_screen_html", [])
    n = len(store)
    # NB3: the managers' names in their colors, here since the part leaves the page before render's own pass
    store.append({"route": _h.unescape(m.group(2)), "html": names.paint(m.group(3), names.of(vm["teams"]))})
    top = _re.match(r'<div class="v2-topbar">.*?</div>', m.group(3), _re.S)
    return (m.group(1)[:-1] + f" data-screen-part='{LAZY_TOKEN.format(n=n)}'>" + (top.group(0) if top else "")
            + '<p class="v2-card-load v2-screen-load">Opening&hellip;</p></section>')


def _topbar(href: str, label: str, age: str) -> str:
    """Every detail page's bar (rule A.7): "\u2039 where you came from" and the
    hub's age. The label is the page's own way out until the script knows the
    page before it (cameFrom); the button goes back there."""
    return (f'<div class="v2-topbar"><button type="button" class="lh-back" data-back="{href}">{BACK}{clean(label)}</button>'
            f'<span class="lh-meta">Updated <span class="v2-age">{clean(age)}</span></span></div>')


def _seg(group: str, panes: list) -> str:
    """SegmentedTabs over panes [(key, label)]; the first is selected."""
    return (f'<div class="lh-seg" role="tablist" data-seg="{group}">'
            + "".join(f'<button type="button" role="tab" data-pane="{k}" aria-selected="{"true" if i == 0 else "false"}">'
                      f'{clean(lab)}</button>' for i, (k, lab) in enumerate(panes)) + "</div>")


X_TITLE, Y_TITLE = 40, 8          # 5d1 s.7: the axis title, top left of the plot, clear of the y labels


def _chart(ch: dict, cid: str) -> str:
    o = [f'<svg class="lh-chart" width="100%" viewBox="{ch["vb"]}" role="group" aria-label="{clean(ch["aria"])}" '
         f'data-chart="{cid}">']
    o += [f'<line class="{g["cls"]}" x1="{g["x1"]}" y1="{g["y1"]}" x2="{g["x2"]}" y2="{g["y2"]}"/>' for g in ch["grid"]]
    o += [f'<text x="{t["x"]}" y="{t["y"]}" text-anchor="{t["anchor"]}">{clean(t["t"])}</text>' for t in ch["labels"]]
    if ch.get("ytitle"):                          # 5d1 s.7: what the axis is ("PAR so far", not odds)
        o.append(f'<text class="v2-c-ytitle" x="{X_TITLE}" y="{Y_TITLE}">{clean(ch["ytitle"])}</text>')
    for ln in ch["lines"]:
        st = f' v2-c-{ln["style"]}' if ln.get("style") else ""
        if ln.get("dot"):                            # 5d1 s.7: a one-point series is a dot
            o.append(f'<g class="{ln["cls"]}"><circle class="v2-c-pt{st}" cx="{ln["dot"]["cx"]}" '
                     f'cy="{ln["dot"]["cy"]}" r="3.5"/></g>')
            continue
        dm = f' data-m="{clean(ln["m"])}"' if ln.get("m") else ""
        o.append(f'<g class="{ln["cls"]}"{dm}><polyline class="lh-c-line{" lh-c-proj" if ln["proj"] else ""}{st}" '
                 f'points="{ln["points"]}"/></g>')
    for e in ch["events"]:
        dm = f' data-m="{clean(e["m"])}"' if e.get("m") else ""          # 5d1 s.4: dimmed with its line
        o.append(f'<circle class="lh-c-event v2-ev--{clean(e["dir"])}"{dm} cx="{e["cx"]}" cy="{e["cy"]}" r="4"/>')
    if ch["dot"]:
        d = ch["dot"]
        o.append(f'<g class="{d["cls"]}"><circle class="v2-dot" cx="{d["cx"]}" cy="{d["cy"]}" r="3"/></g>')
    for e in ch["ends"]:
        lead = e.get("lead")
        lead_h = (f'<line class="v2-c-lead" x1="{lead["x1"]}" y1="{lead["y1"]}" x2="{lead["x2"]}" y2="{lead["y2"]}"/>'
                  if lead else "")
        st = f' v2-c-lab-{e["style"]}' if e.get("style") else ""
        dm = f' data-m="{clean(e["m"])}"' if e.get("m") else ""
        o.append(f'<g class="{e["cls"]}"{dm}>{lead_h}<text class="lh-c-label{st}" x="{e["x"]}" y="{e["y"]}">'
                 f'{clean(e["t"])}</text></g>')
    o.append('<circle class="v2-sel" r="4.5" cx="-20" cy="-20"/>')
    for h in ch["hits"]:
        o.append(f'<rect class="lh-c-hit" x="{h["x"]}" y="{h["y"]}" width="{h["w"]}" height="{h["h"]}" tabindex="0" '
                 f'role="button" aria-label="{clean(h["label"])}" data-cx="{h["cx"]}" data-cy="{h["cy"]}" '
                 f'data-head="{clean(h["head"])}" data-body="{clean(h["body"])}"/>')
    for e in ch["events"]:                         # on top of the strips: a 44-px circle per marker
        o.append(f'<circle class="v2-ev-hit" cx="{e["cx"]}" cy="{e["cy"]}" r="22" tabindex="0" role="button" '
                 f'aria-label="{clean(e["label"])}"{_tip_attrs(e["tip"])}/>')
    o.append("</svg>")
    r0 = ch.get("readout0") or {"head": ch.get("empty") or "", "body": ""}
    o.append(f'<div class="lh-readout" aria-live="polite" data-readout="{cid}">'
             f'<span class="v2-readout-h">{clean(r0["head"])}</span> <span>{clean(r0["body"])}</span></div>')
    if ch.get("empty"):
        o.append(f'<p class="v2-p">{clean(ch["empty"])}</p>')
    return "".join(o)


def _tip_attrs(tip: dict) -> str:
    """The one tooltip (4c2): its three strings on the element that opens it."""
    return (f' data-tip-h="{clean(tip["h"])}" data-tip-b="{clean(tip["b"])}"'
            + (f' data-tip-f="{clean(tip["f"])}"' if tip.get("f") else "") + ' aria-expanded="false"')


def _tip_label(tip: dict, n: str) -> str:
    return clean(" \u00b7 ".join(x for x in (tip["h"], n, tip["b"], tip.get("f", "")) if x))


def _cell(c: dict) -> str:
    """A games-grid cell: a tap that opens its tooltip (the days, who starts)."""
    cls = "lh-s" + str(c["b"]) if c["b"] else "v2-s0"
    if not c.get("tip"):
        return f'<span class="lh-heat__cell {cls}">{clean(c["n"])}</span>'
    sub = c.get("sub") or ""                        # Nick 11-30: "+2", games left on the bench
    return (f'<button type="button" class="lh-heat__cell v2-cell{" v2-cell--sub" if sub else ""} {cls}"'
            f'{_tip_attrs(c["tip"])} aria-label="{_tip_label(c["tip"], c["n"])}">{clean(c["n"])}'
            + (f'<small class="v2-cell-sub">{clean(sub)}</small>' if sub else "") + '</button>')


def _starts_left(st: dict) -> str:
    """The matchup Summary's Starts left grid. Nick, 11-30: a 14-day week
    (week 7, the All-Star week) is two rows of 7 days, not 14 squeezed into
    one; the week's Total sits on the last row. The teams read by their
    monogram (the page header's "LM 87.2%"), so the label never truncates."""
    cols = [{"label": d["dow"], "sub": d["day"]} for d in st["days"]]
    lab = (lambda r: f'<span class="lh-swatch"></span>{clean(r["team"]["mono"])}')
    out = []
    for i in range(0, len(cols), 7):
        rows = [dict(r, cells=r["cells"][i:i + 7]) for r in st["rows"]]
        out.append(_heat(rows, cols[i:i + 7], total=i + 7 >= len(cols), label_of=lab))
    return "".join(out)


def _heat(rows: list, cols: list, *, total: bool, label_of, total_head: dict = None) -> str:
    n = len(cols)
    cls = "v2-heat--tot" if total else "v2-heat"
    o = [f'<div class="v2-heat-rows"><div class="lh-heat {cls} v2-heat-h" style="--n:{n}"><span></span>']
    # 5d1 s.5: a week's header and the Idle/Total header open their definitions
    o += [colh_btn("grid", "week", f'<span>{clean(c["label"])}</span><span>{clean(c.get("sub", ""))}</span>')
          for c in cols]
    if total and total_head:                       # 5b: the games grid's Idle
        o.append(colh_btn("grid", "idle", f'<span>{clean(total_head["label"])}</span>'
                                          f'<span>{clean(total_head.get("sub", ""))}</span>'))
    elif total:
        o.append(colh_btn("grid", "total", '<span>Total</span>'))
    o.append("</div>")
    for r in rows:
        o.append(f'<div class="lh-heat {cls}{" " + r["team"]["cls"] if r.get("team") else ""}" style="--n:{n}">'
                 f'<span class="v2-heat-lab">{label_of(r)}</span>')
        o += [_cell(c) for c in r["cells"]]
        if total:
            o.append(f'<span class="v2-heat-tot">{clean(r["total"])}</span>')
        o.append("</div>")
    o.append("</div>")
    return "".join(o)


# =============================================================================
# components
# =============================================================================

def _matchup_card(mu: dict, i: int = 0) -> str:
    """This week's matchup card: a scoreboard (MC1, B3; Nick 12-02: "I don't
    love that the win% values are so much bigger and more colorful than the
    actual scoreboard"). Each team's score large in its colour, a small "VS"
    between them; under each score vs proj's pill (a tap opens its sums; none
    before the week's first banked night) and the projected final. The win
    bar with its labels small under it, then the day line; the lines row and
    the footer as before. The card opens the matchup (one link stretched
    under it, as the team card's: the pill is a tap of its own on top)."""
    a, b = mu["sides"]
    o = [f'<div class="lh-card v2-mcard" data-matchup="{mu["id"]}"{_own(mu, i)}>'
         f'<a class="v2-mc-link" href="{mu["href"]}" aria-label="{clean(mu["title"])}: details"></a>'
         '<span class="v2-mc-who">']
    for k, s in (("a", a), ("b", b)):
        t = s["team"]
        ident = (f'<span class="v2-minw v2-mc-id v2-mc-id--{k}"><span class="lh-mrow__name">{clean(s["name"])}</span>'
                 f'<span class="lh-sub">{clean(s["manager"])} &middot; {clean(s["record"])}</span></span>')
        o.append(_mono(t) + ident if k == "a" else ident + _mono(t))
    o.append('</span><span class="v2-mc-sb">')
    for k, s in (("a", a), ("b", b)):
        if k == "b":
            o.append('<span class="v2-mc-vs" aria-hidden="true">VS</span>')
        o.append(f'<span class="v2-mc-t {s["team"]["cls"]}"><span class="lh-dsp v2-mc-score">{clean(s["now"])}</span>'
                 f'{_vsp_pill(s)}<span class="lh-sub v2-mc-proj">proj {clean(s["proj"])}</span></span>')
    o.append('</span>')
    o.append(f'<span class="lh-winbar" role="img" aria-label="{clean(mu["bar_aria"])}">'
             f'<span class="{a["team"]["cls"]}" style="width:{clean(mu["bar_a"])}"></span>'
             f'<span class="{b["team"]["cls"]}"></span></span>'
             f'<span class="v2-mc-wlab"><span class="lh-team-text {a["team"]["cls"]}">{clean(a["wlab"])}</span>'
             f'<span class="lh-team-text {b["team"]["cls"]}">{clean(b["wlab"])}</span></span>'
             f'<span class="v2-mc-day">{clean(mu["day"])}</span>')
    bt = mu.get("bet")                               # BT1: while bets are on, each tile opens the bet slip in his GM
    if bt and bt.get("strip"):
        o.append(f'<span class="v2-bet-strip">{clean(bt["strip"])}</span>')
    o.append('<span class="lh-tiles3">')
    for lab, key in (("Spread", "spread"), ("Total", "total"), ("Moneyline", "moneyline")):
        inner = f'<span class="lh-label">{lab}</span><span class="lh-kpi__value">{clean(mu[key])}</span>'
        if bt:
            o.append(f'<a class="lh-kpi lh-kpi--nested v2-bet-tile v2-tap" href="{clean(bt["href"][key])}" '
                     f'aria-label="Bet the {lab.lower()}: {clean(mu[key])}">{inner}<span class="v2-bet-go">Bet &rsaquo;</span></a>')
        else:
            o.append(f'<span class="lh-kpi lh-kpi--nested">{inner}</span>')
    o.append('</span>')
    for line in (bt or {}).get("matched") or []:     # BT1: this matchup's matched bets, under the tiles
        o.append(f'<span class="lh-sub v2-bet-line">{clean(line)}</span>')
    o.append(f'<span class="lh-divider v2-mfoot"><span class="v2-note" data-note="{clean(mu["note_src"])}">'
             f'{clean(mu["note"])}</span><span class="v2-details">Details &rsaquo;</span></span></div>')
    return "".join(o)


def _vsp_pill(s: dict) -> str:
    """vs proj's pill under a side's score (MC1; HL1: a final card's too): a tap
    opens its sums. "" without one."""
    v = s.get("vsp")
    return (f'<button type="button" class="v2-mc-pill v2-mc-pill--{clean(v["dir"])} v2-tap"'
            f'{_tip_attrs(v["tip"])} aria-label="{_tip_label(v["tip"], v["text"])}">{clean(v["text"])}</button>') if v else ""


def _own(c: dict, i: int) -> str:
    """R1 (rule B.1): a matchup card's managers and its place in the engine's
    order, for the page's script: the viewer's game moves first (client side,
    the "I'm..." pick lives in the browser); nobody picked, the engine's order."""
    return f' data-mgr="{clean(c["mgrs"])}" data-ord="{i}"'


def _mc_who(sides: list, sub_key: str = "record") -> str:
    """The card family's top row (R1, the live card's): each team's mark,
    name, and manager with his record."""
    o = ['<span class="v2-mc-who">']
    for k, s in zip(("a", "b"), sides):
        t = s["team"]
        sub = f'{clean(s["manager"])}' + (f' &middot; {clean(s[sub_key])}' if s.get(sub_key) else "")
        ident = (f'<span class="v2-minw v2-mc-id v2-mc-id--{k}"><span class="lh-mrow__name">{clean(s["name"])}</span>'
                 f'<span class="lh-sub">{sub}</span></span>')
        o.append(_mono(t) + ident if k == "a" else ident + _mono(t))
    o.append('</span>')
    return "".join(o)


def _mc_bar(sides: list, bar_a: str, la: str, lb: str, cap: str, aria: str) -> str:
    """The card family's win bar, its two labels in team colour (rule A.1:
    "Dana 48%") and the caption under it."""
    a, b = sides
    return (f'<span class="lh-winbar" role="img" aria-label="{clean(aria)}">'
            f'<span class="{a["team"]["cls"]}" style="width:{clean(bar_a)}"></span>'
            f'<span class="{b["team"]["cls"]}"></span></span>'
            f'<span class="v2-mc-wlab"><span class="lh-team-text {a["team"]["cls"]}">{clean(la)}</span>'
            f'<span class="lh-team-text {b["team"]["cls"]}">{clean(lb)}</span></span>'
            f'<span class="v2-mc-day">{clean(cap)}</span>')


def _mc_tiles(tiles: list) -> str:
    return ('<span class="lh-tiles3">' + "".join(
        f'<span class="lh-kpi lh-kpi--nested"><span class="lh-label">{clean(t["label"])}</span>'
        f'<span class="lh-kpi__value">{clean(t["value"])}</span>'
        + (f'<span class="lh-kpi__ctx">{clean(t["ctx"])}</span>' if t.get("ctx") else "") + '</span>' for t in tiles)
            + '</span>')


def _mc_foot(note: str, link: str) -> str:
    return (f'<span class="lh-divider v2-mfoot"><span class="v2-note">{clean(note)}</span>'
            f'<span class="v2-details">{clean(link)} &rsaquo;</span></span>')


def final_mcard(lc: dict, i: int = 0) -> str:
    """R1 (rule B.2): a finished matchup's card in the live card's shape: the
    final scores in team colour, Won / Lost under them, the bar at the closing
    line's win chance ("At the close"; no closing line: no bar, the note), the
    tiles Line / Margin / O/U (HD1: it replaced Covered), the footer "Final charts" (Details)."""
    a, b = lc["sides"]
    o = [f'<div class="lh-card v2-mcard" data-last="{clean(lc["id"])}"{_own(lc, i)}>'
         f'<a class="v2-mc-link" href="{lc["href"]}" aria-label="{clean(lc["title"])}: final, details"></a>',
         _mc_who(lc["sides"]), '<span class="v2-mc-sb">']
    for k, s in (("a", a), ("b", b)):
        if k == "b":
            o.append('<span class="v2-mc-vs" aria-hidden="true">FINAL</span>')
        o.append(f'<span class="v2-mc-t {s["team"]["cls"]}"><span class="lh-dsp v2-mc-score">{clean(s["score"])}</span>'
                 f'<span class="v2-mc-res{" v2-mc-res--won" if s["won"] else ""}">{clean(s["res"])}</span>{_vsp_pill(s)}</span>')
    o.append('</span>')
    cb = lc["close_bar"]
    if cb:
        o.append(_mc_bar(lc["sides"], cb["bar_a"], cb["la"], cb["lb"], lc["close_cap"],
                         f'At the close: {cb["la"]}, {cb["lb"]}'))
    else:
        o.append(f'<span class="v2-mc-day">{clean(lc["close_cap"])}</span>')
    o.append(_mc_tiles(lc["tiles"]) + _mc_foot("Final charts", "Details") + '</div>')
    return "".join(o)


def upcoming_mcard(fc: dict, i: int = 0) -> str:
    """R1: an upcoming week's matchup (the week picker) in the live card's
    shape: startable games for the big numbers, the light days as a chip
    (amber: rule A.11), no bar (no line yet), the footer "Each night,
    projected" (Preview)."""
    a, b = fc["sides"]
    o = [f'<div class="lh-card v2-mcard" data-upcoming="{clean(fc["id"])}"{_own(fc, i)}>'
         f'<a class="v2-mc-link" href="{fc["href"]}" aria-label="{clean(fc["title"])}: preview"></a>',
         _mc_who(fc["sides"]), '<span class="v2-mc-sb">']
    for k, s in (("a", a), ("b", b)):
        if k == "b":
            o.append('<span class="v2-mc-vs" aria-hidden="true">VS</span>')
        chip = (f'<span class="v2-mc-chips"><span class="v2-bchip v2-bchip--light">{clean(s["light"])} light</span></span>'
                if s.get("light") else "")
        o.append(f'<span class="v2-mc-t {s["team"]["cls"]}"><span class="lh-dsp v2-mc-score">{clean(s["starts"])}</span>'
                 f'<span class="lh-sub v2-mc-proj">startable games</span>{chip}</span>')
    o.append('</span>' + _mc_foot("Each night, projected", "Preview") + '</div>')
    return "".join(o)


def _chips(chips: list, teams: dict) -> str:
    """R1: a blurb's chip row (data.timeline_view's chips): a manager's in his
    team's tint, a move up or down in green or red (with its arrow), the rest
    plain."""
    o = []
    for c in chips:
        if c.get("sides"):                         # the win chance: the favorite's, or the viewer's side's
            ms = list(c["sides"])
            d = f' v2-bchip--{c["dir"]}' if c["dir"] else ""
            o.append(f'<span class="v2-bchip v2-wc-fav{d}" data-wc-of="|{clean("|".join(ms))}|">{clean(c["t"])}</span>')
            for m in ms:
                sv = c["sides"][m]
                d = f' v2-bchip--{sv["dir"]}' if sv["dir"] else ""
                o.append(f'<span class="v2-bchip v2-wc-v{d}" data-m="{clean(m)}">{clean(sv["t"])}</span>')
            continue
        if c.get("m"):
            o.append(f'<span class="v2-bchip v2-bchip--team {teams[c["m"]]["cls"]}">{clean(c["t"])}</span>')
        elif c.get("dir") in ("up", "down"):
            o.append(f'<span class="v2-bchip v2-bchip--{c["dir"]}">{clean(c["t"])}</span>')
        else:
            o.append(f'<span class="v2-bchip">{clean(c["t"])}</span>')
    return '<div class="v2-bchips">' + "".join(o) + '</div>' if o else ""


def _named(text: str, teams: dict) -> str:
    """R1 (rule B.4): a blurb's text with each manager's name in his team
    colour (the text itself as written: cleaned, then each name wrapped: names.paint)."""
    return names.paint(clean(text), {m: t for m, t in teams.items() if m})


def _runs(runs: list, teams: dict) -> str:
    """MS1: a published paragraph's runs ([text, style, href], hub_matchups.
    issue_summaries) as safe HTML: every run's text is escaped (clean) before
    a tag goes round it, and the only tags are bold, italic and an https
    link; names in team colour (_named) unless teams is None."""
    o = []
    for t, st, href in runs:
        h = _named(t, teams) if teams else clean(t)
        h = (" " if t[:1] == " " else "") + h + (" " if t[-1:] == " " and t.strip() else "")   # clean() trims
        if "i" in st:
            h = f"<em>{h}</em>"
        if "b" in st:
            h = f"<strong>{h}</strong>"
        if href:
            h = f'<a class="v2-tap" href="{clean(href)}" target="_blank" rel="noopener noreferrer">{h}</a>'
        o.append(h)
    return "".join(o)


def _issue_blurb(it: dict, teams: dict) -> str:
    """MS1: the published issue's matchup summary, word for word: its
    paragraphs, its pull quote in the issue's own style (lh-pull), and the
    link that opens the issue."""
    k, v = it["issue"]["attr"]
    return ("".join(f'<blockquote class="lh-pull">{_runs(x["runs"], None)}</blockquote>' if x["k"] == "pull" else
                    f'<p class="v2-p">{_runs(x["runs"], teams)}</p>' for x in it["parts"])
            + f'<button type="button" class="lh-link v2-from" {k}="{clean(v)}">{clean(it["issue"]["text"])} &rsaquo;</button>')


def _timeline(items: list, teams: dict) -> str:
    """R1 (Nick 12-12: "essentially making a timeline of the week"): the
    blurbs, newest first, each with its date as the eyebrow, its chips and
    the managers' names in colour; Monday's preview last. MS1: a finished
    week's first blurb is the published issue's matchup summary."""
    if not items:
        return ""
    o = ['<section class="lh-card v2-gap8" data-section="timeline">']
    for it in items:
        o.append(f'<div class="v2-blurb" data-blurb="{clean(it["kind"])}"><h3 class="lh-eyebrow">{clean(it["eyebrow"])}</h3>'
                 + _chips(it["chips"], teams)
                 + "".join(f'<p class="v2-p">{_named(t, teams)}</p>' for t in it["texts"])
                 + (_issue_blurb(it, teams) if it["kind"] == "issue" else "") + '</div>')
    o.append('</section>')
    return "".join(o)


def _ahead(mu: dict, ids: _Ids) -> str:
    """HD1: the Summary's first card, "The week ahead" / "The rest of the
    week" (week_ahead.card's strings): the table (the better number bold in
    its team's colour), what could swing it, players to watch."""
    x = mu.get("ahead")
    if not x:
        return ""
    a, b = x["sides"]
    o = ['<section class="lh-card v2-gap8" data-section="ahead"><div class="lh-sechead">'
         f'<h2 class="lh-eyebrow">{clean(x["title"])}</h2>{_info(ids, "week_ahead")}</div>'
         f'<span class="lh-sub">{clean(x["sub"])}</span>'
         '<table class="v2-wa"><thead><tr><td></td>']
    for t in (a, b):
        o.append(f'<th scope="col" class="{t["cls"]}"><span class="lh-swatch"></span> {clean(t["manager"])}</th>')
    o.append('</tr></thead><tbody>')
    for r in x["rows"]:
        o.append(f'<tr data-row="{clean(r["k"])}"><th scope="row">{clean(r["label"])}</th>')
        for k, t in (("a", a), ("b", b)):
            v = clean(r[k])
            if r["best"] == k:
                v = f'<b class="lh-team-text {t["cls"]}">{v}</b>'
            o.append(f'<td>{v}' + (f'<span class="lh-sub">{clean(r["was_" + k])}</span>' if r["was_" + k] else "") + '</td>')
        o.append('</tr>')
    o.append('</tbody></table>')
    if x["chips"]:
        o.append('<h3 class="v2-wa-h">What could swing it</h3><div class="v2-wa-chips">')
        for c in x["chips"]:
            tag = f'<b class="v2-wa-tag--{clean(c["kind"])}">{clean(c["tag"])}</b> &middot; ' if c["tag"] else ""
            o.append(f'<span class="lh-chip lh-chip--fa {c["team"]["cls"]}"><span class="lh-swatch"></span>'
                     f'<span>{clean(c["name"])} &middot; {tag}{clean(c["text"])}</span></span>')
        o.append((f'<span class="lh-sub">{clean(x["more"])}</span>' if x["more"] else "") + '</div>')
    if x["watch"]["a"] or x["watch"]["b"]:
        o.append('<h3 class="v2-wa-h">Players to watch</h3><div class="v2-wa-watch">')
        for k, t in (("a", a), ("b", b)):
            o.append(f'<div class="v2-minw {t["cls"]}">' + "".join(
                f'<span class="v2-wa-p">{_pl(p["name"], p["card"])}<span class="lh-sub">{clean(p["text"])}</span></span>'
                for p in x["watch"][k]) + '</div>')
        o.append('</div>')
    return "".join(o) + '</section>'


def _nights(mu: dict, ids: _Ids) -> str:
    """R1: the Summary's lead chart, "The week, night by night"
    (data.night_cells' strings): both teams' points side by side each night,
    banked solid with the night winner's margin on top in his colour, nights
    to come dashed (projected) with each team's starts left; a tap opens that
    night in the Box score. Rows of seven (a 14-day week: two rows, as the
    old Starts left grid). Its legend is the card's InfoTip (rule A.6)."""
    a, b = mu["sides"]
    o = ['<section class="lh-card v2-gap8" data-section="nights"><div class="lh-sechead">'
         f'<h2 class="lh-eyebrow">The week, night by night</h2>{_info(ids, "mu_nights")}</div>'
         '<div class="v2-nt">']
    rows = [mu["nights"][i:i + 7] for i in range(0, len(mu["nights"]), 7)]
    for row in rows:
        o.append('<div class="v2-nt-row">')
        for n in row:
            wcls = next((s["team"]["cls"] for s in mu["sides"] if s["manager"] == n["top_m"]), "") if n["top_m"] else ""
            o.append(f'<button type="button" class="v2-nt-n{" v2-nt-p" if n["k"] == "p" else ""}" '
                     f'data-bx-go="{clean(n["iso"])}" aria-label="{clean(n["aria"])}">'
                     f'<span class="v2-nt-top{" lh-team-text " + wcls if wcls else ""}">{clean(n["top"])}</span>'
                     f'<span class="v2-nt-bars"><span class="v2-nt-b {a["team"]["cls"]}" style="height:{clean(n["ha"])}"></span>'
                     f'<span class="v2-nt-b {b["team"]["cls"]}" style="height:{clean(n["hb"])}"></span></span>'
                     f'<span class="v2-nt-d">{clean(n["dow"])}<small>{clean(n["d"])}</small></span></button>')
        o.append('</div>')
    o.append('</div><span class="lh-sub">Tap a night for its box score.</span></section>')
    return "".join(o)


def _hd_times(vm: dict, ids: _Ids) -> str:
    """The header's one line (Nick, 12-22: four status lines pushed his matchup down the screen):
    "Updated 1:01 PM · Lines lock 4:00 PM Pacific", and an info tip with every time. When a later
    check found nothing new, checked() makes the line's first part "Checked 2:15 PM"."""
    gen, lock = vm["generated_text"].removesuffix(" Pacific"), vm["lock"]
    short = lambda t: t.replace(" Pacific", "")                  # the tip's title says it once
    pid = ids.next("tip")
    rows = [f'<span><span id="fresh-p">Updated {clean(gen)}</span>: when this page was last rebuilt.</span>',
            '<span id="v2-checked" hidden></span>', f'<span>{clean(short(vm["line_text"]))}.</span>',
            f'<span>{clean(short(lock["text"]))}</span>']
    if (vm.get("nba") or {}).get("text"):
        rows.append(f'<span>{clean(short(vm["nba"]["text"]))}</span>')
    return (f'<span><span id="fresh-t">Updated {clean(gen)}</span>{"" if lock["tip"] else " Pacific"} &middot; '
            f'{clean(lock["short"])}{" Pacific" if lock["tip"] else ""}</span>'
            f'<span class="lh-info"><button type="button" aria-expanded="false" aria-controls="{pid}" '
            f'aria-label="When the hub was updated">{INFO}</button><span class="lh-info__pop v2-hd-times" id="{pid}" '
            'role="note" hidden><b>Times (Pacific)</b>' + "".join(rows) + '</span></span>')


def _mc_head(vm: dict, ids: _Ids) -> str:
    """This week's matchups' section header (Home and Matchups). MC1: each card
    says "N of M days played" under its win bar, so the header no longer repeats it;
    vs proj's InfoTip sits here when a card shows the pill."""
    tip = _info(ids, "mc_vs_proj") if any(s.get("vsp") for mu in vm["matchups"] for s in mu["sides"]) else ""
    return ('<div class="lh-sechead"><h2 class="lh-eyebrow">This week\'s matchups</h2>' + tip + '</div>')


def _me_sheet(vm: dict, ids: _Ids) -> str:
    """5e (5D2 decision 1): the "I'm..." picker, opened from the header on
    every tab. Cosmetic: remembered in this browser (the script's HUBVIEW),
    never sent anywhere; its InfoTip says anyone can pick any team."""
    o = ['<div class="lh-card v2-mesheet" id="me-sheet" hidden><div class="lh-sechead">'
         f'<h2 class="lh-eyebrow">I&rsquo;m&hellip;</h2>{_info(ids, "me")}</div><div class="v2-me-teams">']
    for t in vm["teams"]:
        o.append(f'<button type="button" class="v2-me-pick v2-tap {t["cls"]}" data-me-pick="{clean(t["manager"])}" '
                 f'data-mono="{clean(t["mono"])}" data-cls="{clean(t["cls"])}" aria-pressed="false">{_mono(t)}'
                 f'<span class="v2-minw"><span class="lh-mrow__name">{clean(t["team"])}</span>'
                 f'<span class="lh-sub">{clean(t["manager"])}</span></span></button>')
    o.append('</div><button type="button" class="v2-me-none v2-tap" data-me-pick="" aria-pressed="true">'
             'Nobody: show the hub the same for everyone</button></div>')
    return "".join(o)


def flags_css(vm: dict) -> str:
    """HF1: the flags line shows only for the commissioner's "I'm..." (the
    viewer, home.flags), client side like the picker itself."""
    f = (vm.get("home") or {}).get("flags") or {}
    v = f.get("viewer")
    if not v or not ("error" in f or f.get("rows") or f.get("check_failed")):
        return ""                            # nothing to show (_flags draws nothing either)
    return f'#hub[data-viewer="{clean(v)}"] .v2-flags{{display:block}}'


def _flags(vm: dict) -> str:
    """HF1: the open flags, at the top of Home: one amber line (the count),
    a tap opens one row per flag with its exact entries and a Copy button
    each, and the new-issue link. Nothing when nothing is open."""
    f = (vm.get("home") or {}).get("flags")
    if not f:
        return ""
    if "error" in f:                         # soft: the commissioner sees it couldn't update
        return '<div class="v2-flags"><p class="v2-fl-err">Flags couldn\u2019t update on this run.</p></div>'
    if not f["rows"] and not f["check_failed"]:
        return ""
    head, *rest = f["summary"].split(" \u00b7 ")
    il = f'<b class="v2-fl-ilh">{clean(head)}</b>' if f.get("il_count") else f'<b>{clean(head)}</b>'   # IW2: red, first
    o = ['<details class="v2-flags" data-section="flags"><summary class="v2-fl-head"><span>'
         + il + "".join(f" &middot; {clean(x)}" for x in rest)
         + '</span><span class="v2-fl-chev" aria-hidden="true">&rsaquo;</span></summary><div class="v2-fl-body">']
    if f["check_failed"]:
        o.append(f'<p class="v2-fl-err">{clean(f["check_failed"])}</p>')
    gm = f'{vm["gm_url"]}#cards' if f.get("in_gm") and vm.get("gm_url") else None   # ID2: his GM's cards
    for r in f["rows"]:
        if r["kind"] == "il-midweek":            # IW2: the red edge, the manager, the chips, the GM; no Copy
            o.append(f'<div class="v2-fl v2-fl-il"><b>{clean(r["player"])}</b>'
                     f'<span class="v2-fl-m"> &middot; {clean(r.get("manager") or "")}</span>'
                     f'<span class="v2-fl-w">{clean(r["why"])}</span>'
                     + ('<span class="v2-fl-chips">' + "".join(
                         f'<span class="lh-chip {"v2-fl-hot" if c["hot"] else "lh-chip--fa"}">{clean(c["text"])}</span>'
                         for c in r.get("chips") or []) + "</span>" if r.get("chips") else "")
                     + (f'<a class="v2-fl-gm lh-link" href="{clean(gm)}">In your GM&nbsp;&rsaquo;</a>' if gm else "")
                     + "</div>")
            continue
        o.append(f'<div class="v2-fl"><b>{clean(r["player"])}</b>'
                 f'<span class="v2-fl-w">{clean(r["why"])}</span>'
                 + (f'<a class="v2-fl-gm lh-link" href="{clean(gm)}">In your GM&nbsp;&rsaquo;</a>' if gm else "")
                 + "".join(f'<div class="v2-fe"><span class="v2-minw"><i>{clean(lab)}</i><code>{clean(e)}</code></span>'
                           '<button type="button" class="v2-fe-b" data-copy>Copy</button></div>'
                           for lab, e in r["entries"]) + "</div>")
    o.append(f'<a class="v2-fl-gh lh-link" href="{clean(f["new_issue"])}" target="_blank" rel="noopener">'
             'New issue in newsletter-state<span aria-hidden="true">&rsaquo;</span></a></div></details>')
    return "".join(o)


def viewer_css(managers: list) -> str:
    """5e: the viewer's own strings (one per manager in each Value to you
    cell) and the viewer-only columns and chips, shown once a team is picked."""
    return ("".join(f'#hub[data-viewer="{m}"] .v2-vu-v[data-m="{m}"]{{display:inline}}' for m in managers)
            + "#hub[data-viewer] th.v2-vu,#hub[data-viewer] td.v2-vu{display:table-cell}"
            + "#hub[data-viewer] .v2-vu-chip{display:inline-flex}"
            # R1 (Nick 12-14): a blurb's win chance is the viewer's own side's in his game
            + ".v2-wc-v{display:none}"
            + "".join(f'#hub[data-viewer="{m}"] .v2-wc-v[data-m="{m}"]{{display:inline-flex}}'
                      f'#hub[data-viewer="{m}"] .v2-wc-fav[data-wc-of*="|{m}|"]{{display:none}}' for m in managers))


def _my_team(vm: dict, ids: "_Ids") -> str:
    """R2a (the mock's screen E): "Whose team is this?" -- each team a row (mark, team, manager and record) that
    picks him as the viewer (data-me-pick: the "I'm..." choice) and opens his page."""
    o = ['<section class="v2-screen" data-route="teams" hidden><div class="v2-stack"><section class="lh-card" '
         'data-section="my-team"><div class="lh-sechead v2-sechead-l"><h2 class="lh-eyebrow">Whose team is this?</h2>'
         f'{_info(ids, "my_team")}</div>']
    for tp in vm["team_pages"]:
        t = tp["team"]
        o.append(f'<button type="button" class="v2-mt-pick v2-tap {t["cls"]}" data-me-pick="{clean(t["manager"])}" '
                 f'data-mt-go="1" data-mono="{clean(t["mono"])}" data-cls="{clean(t["cls"])}" aria-pressed="false">'
                 f'{_mono(t)}<span class="v2-minw"><span class="lh-mrow__name">{clean(t["team"])}</span>'
                 f'<span class="lh-sub">{clean(t["manager"])} &middot; {clean(tp["record"])}</span></span>'
                 '<span class="v2-details" aria-hidden="true">&rsaquo;</span></button>')
    o.append('<p class="lh-meta">Pick yours once; this phone remembers it.</p></section></div></section>')
    return "".join(o)


def _team_card(tp: dict, odds_label: str) -> str:
    t = tp["team"]
    tiles = [("Record", tp["record"]), (odds_label, tp["odds"]), ("Adds left", tp["adds_left"]),
             ("Injured", tp["injured"])]
    # 5d1 s.4: the card is one link to the team's page (stretched over it),
    # and the title-odds tile is its own link, on top, to the chart
    def tile(lab, v):
        inner = (f'<span class="lh-label">{clean(lab)}</span><span class="lh-kpi__value">{clean(v)}</span>')
        if lab == odds_label:
            return (f'<a class="lh-kpi lh-kpi--nested v2-oddslink v2-tc-odds" href="{t["odds_href"]}" '
                    f'aria-label="{clean(t["team"])}: {clean(lab)} {clean(v)}, on the chart">{inner}</a>')
        return f'<span class="lh-kpi lh-kpi--nested">{inner}</span>'
    return (f'<div class="lh-card v2-tcard {t["cls"]}"><a class="v2-tc-link" href="{t["href"]}" '
            f'aria-label="{clean(t["team"])}, {clean(t["manager"])}"></a>'
            f'<span class="v2-tc-top">{_mono(t)}<span class="v2-minw"><span class="v2-tname">{clean(t["team"])}</span>'
            f'<span class="lh-sub">{clean(t["manager"])}</span></span></span><span class="v2-nested2">'
            + "".join(tile(lab, v) for lab, v in tiles)
            + "</span></div>")


def _ranking(vm: dict, ids: _Ids) -> str:
    o = ['<section class="lh-card v2-gap8" data-section="power"><div class="lh-sechead">'
         f'<h2 class="lh-eyebrow">Power rankings</h2>{_info(ids, "title_odds", vm["rank_meta"])}</div>']
    for r in vm["ranking"]:
        t = r["team"]
        d = r["dir"] if r["dir"] in ("up", "down") else "flat"
        # 5d1 s.4: the team (rank, mark, name) opens his page; the right side (the
        # sparkline, the %, the change) opens the title-odds chart with his line highlighted
        o.append(f'<div class="v2-rankrow {t["cls"]}"><a class="v2-rank-team" href="{t["href"]}" title="{clean(t["team"])}">'
                 f'<span class="lh-rank__n">{clean(r["rank"])}</span>'
                 f'{_mono(t, "28")}<span class="v2-minw"><span class="lh-mrow__name v2-name14">{clean(t["manager"])}</span>'
                 f'<span class="lh-sub lh-num">{clean(r["record"])} &middot; {clean(r["pf"])} PF'
                 + (f' &middot; {clean(r["status"]["label"])}' if r["status"]["set"] else "")   # V5: once he set one
                 + '</span></span></a>'
                 f'<a class="v2-oddslink v2-rank-odds" href="{t["odds_href"]}" '
                 f'aria-label="{clean(t["manager"])}: title odds {clean(r["odds"])}, on the chart">'
                 f'{_spark(r["spark"], r["aria"])}<span class="lh-rank__right lh-num">'
                 f'<span class="lh-dsp v2-dsp-sm">{clean(r["odds"])}</span>'
                 f'<span class="lh-delta lh-delta--{d}">{clean(r["delta"])}</span></span></a></div>')
    o.append('</section>')                         # HC1 H2: no scale note
    return "".join(o)


def _cant(name: str, n: dict) -> str:
    return (f'<p class="v2-p v2-hm-err">Couldn\u2019t update on this run.</p>'
            f'<span class="lh-sub">{clean(n["error"])}</span>')


def _nightly(vm: dict, ids: _Ids) -> str:
    """5e: Home's Last night . Tonight (modules/hub_v2/home.py's strings)."""
    n = vm["home"]["nightly"]
    o = ['<section class="lh-card v2-gap8" data-section="nightly"><div class="lh-sechead">'
         f'<h2 class="lh-eyebrow">Last night &middot; Tonight</h2>{_info(ids, "nightly", n.get("run", ""))}</div>']
    if "error" in n:
        return "".join(o) + _cant("Last night \u00b7 Tonight", n) + "</section>"
    ln = n["last"]
    o.append(f'<div class="v2-hm-sub"><span>Last night</span><span>{clean(ln["sub"])}</span></div>')
    if ln["empty"]:
        o.append(f'<p class="v2-p">{clean(ln["empty"])}</p>')
    for x in ln["best"]:
        t = x["team"]
        who = (f'<a class="lh-name v2-tap" href="{x["href"]}">{clean(x["name"])}</a>' if x["href"] else
               f'<b>{clean(x["name"])}</b>')
        o.append(f'<div class="v2-hm-best {t["cls"]}">{_mono(t)}<span class="v2-minw">{who}'
                 f'<span class="lh-sub">{clean(t["manager"] or t["team"])}' + (f' &middot; {clean(x["nba"])}' if x["nba"] else "")
                 + "</span></span>"
                 + '<span class="v2-hm-mks">'
                 + ('<span class="lh-status lh-status--neutral v2-hm-topmk">Top</span>' if x["top"] else "")
                 + ('<span class="lh-status lh-status--neutral v2-hm-bench">Bench</span>' if x.get("bench") else "")
                 + "</span>"
                 + f'<span class="v2-hm-fp lh-num">{clean(x["fp_text"])}</span></div>')
    if n["swings"]:
        o.append(f'<div class="v2-hm-sub"><span>{clean(n["swing_head"])}</span><span></span></div>')
        for sw in n["swings"]:
            o.append(f'<a class="v2-hm-swing v2-tap" href="{sw["href"]}">{clean(sw["text"])}'
                     '<span class="v2-details">&rsaquo;</span></a>')
        if n["swing_note"]:
            o.append(f'<span class="lh-sub">{clean(n["swing_note"])}</span>')
    t = n["tonight"]
    o.append(f'<div class="v2-hm-sub"><span>Tonight</span><span>{clean(t["sub"])}</span></div>')
    if t["empty"]:
        o.append(f'<p class="v2-p">{clean(t["empty"])}</p>')
    for r in t["rows"]:
        tm = r["team"]
        tags = []
        if r["word"]:
            tags.append(f'<span class="v2-hm-word v2-hm-word--{clean(r["word_kind"])}">{clean(r["word"])}</span>')
        if r["out"]:
            tags.append('<span class="v2-hm-out">&dagger; Out: ' + ", ".join(
                (f'<a class="v2-pl v2-tap" href="{x["href"]}">{clean(x["last"])}</a>' if x["href"] else clean(x["last"]))
                for x in r["out"]) + "</span>")
        o.append(f'<div class="v2-hm-ton {tm["cls"]}"><a class="v2-hm-tlink v2-tap" href="{tm["href"]}">{_mono(tm)}'
                 f'<span class="v2-minw"><span class="lh-mrow__name">{clean(tm["manager"])}</span></span>'
                 f'<span class="v2-hm-big lh-num">{clean(r["big"])}<small> {clean(r["of"])}</small></span></a>'
                 + (f'<span class="v2-hm-tags">{"".join(tags)}</span>' if tags else "") + "</div>")
    return "".join(o) + "</section>"


def _window(vm: dict, ids: _Ids) -> str:
    """5e: Home's Moves window (modules/hub_v2/home.py's strings)."""
    w = vm["home"]["window"]
    o = ['<section class="lh-card v2-gap8" data-section="window"><div class="lh-sechead">'
         f'<h2 class="lh-eyebrow">Moves window</h2>{_info(ids, "window")}</div>']
    if "error" in w:
        return "".join(o) + _cant("Moves window", w) + "</section>"
    o.append(f'<div class="v2-hm-win{" v2-hm-open" if w["open"] else ""}"><b>{clean(w["head"])}</b>'
             + (f'<span>{clean(w["sub"])}</span>' if w["sub"] else "") + "</div>")
    o.append(f'<div class="v2-hm-sub"><span>Adds left &middot; Week {clean(str(w["adds_week"]))}</span>'
             f'<span>{clean(w["adds_of"])}</span></div><div class="v2-hm-adds">')
    for x in w["adds"]:
        t = x["team"]
        o.append(f'<a class="v2-hm-ad v2-tap {t["cls"]}{" v2-hm-zero" if x["zero"] else ""}" href="{t["href"]}" '
                 f'aria-label="{clean(t["manager"])}: {clean(x["left"])} {clean(w["adds_of"])} adds left">{_mono(t)}'
                 f'<b class="lh-num">{clean(x["left"])}</b><span>left</span></a>')
    o.append("</div>")
    if w["moves"]:
        o.append(f'<div class="v2-hm-sub"><span>Pending chat moves</span><span>{clean(w["moves_sub"])}</span></div>')
        for x in w["moves"]:
            t = x["team"]
            txt = clean(x["text"])
            if x["href"]:
                txt = txt.replace(clean(x["player"]), f'<a class="v2-pl v2-tap" href="{x["href"]}">{clean(x["player"])}</a>', 1)
            o.append(f'<div class="v2-hm-mv {t["cls"]}">{_mono(t)}<span class="v2-minw"><b>{txt}</b>'
                     f'<span class="lh-sub">{clean(x["sub"])}</span></span></div>')
    for x in w["blocked"]:
        txt = clean(x["text"])
        if x["href"]:
            txt = txt.replace(clean(x["player"]), f'<a class="v2-pl v2-tap" href="{x["href"]}">{clean(x["player"])}</a>', 1)
        ok = x.get("planned")
        o.append(f'<div class="v2-hm-block{" v2-hm-planned" if ok else ""}" role="note">{INFO if ok else WARN}<span>{txt}</span></div>')
    o.append('<div class="v2-hm-foot"><a class="lh-link v2-tap" href="#/market?seg=moves">Moves &rsaquo;</a>'
             '<a class="lh-link v2-tap" href="#/market?seg=advice">Advice &rsaquo;</a></div></section>')
    return "".join(o)


SIMPLE_COLS = [("name", "Player", False), ("fppg", "FPPG", False), ("gp", "GP", False), ("proj", "Proj", False),
               ("next", "Next", False)]


def _dcell(c: dict) -> str:
    """A Detailed cell's inside: the engine's string; OVR with its weekly
    change; Trend as its sparkline (the view's geometry)."""
    if c.get("spark"):
        return _spark(c["spark"], c["aria"])
    t = clean(c["t"])
    if c.get("d"):
        t += f'<span class="v2-ovrd v2-ovrd--{clean(c["d"]["dir"])}">{clean(c["d"]["t"])}</span>'
    return t


def _fit(f, ids: _Ids) -> str:
    """PF1: Team > Roster's one line above the table (hub_v2/fit's strings):
    the starts lost to positions over the next 3 weeks, a tap to Team >
    Schedule on the first such day, and what would fix it, with Market's
    free agents at that position. Nothing when nothing is lost."""
    if not f:
        return ""
    x = f["fix"]
    return (f'<div class="v2-fit" data-fit-line><div class="v2-fit-h"><a class="v2-fit-a" href="{clean(f["href"])}">'
            f'{clean(f["line"])}&nbsp;&rsaquo;</a>{_info(ids, "pos_fit")}</div>'
            f'<div class="v2-fit-x"><span>{clean(x["text"])}.</span>'
            f'<a class="v2-fit-a" href="{clean(x["href"])}">{clean(x["link"])}&nbsp;&rsaquo;</a></div></div>')


def _roster(tp: dict, ids: _Ids, vm: dict = None) -> str:
    """The RosterTable: Simple (FPPG, GP, Proj, Next) and Detailed, whose chip
    row (Value, Form, Schedule, Health, Keeper, Profile, All) picks the columns
    shown; the name stays pinned and the table scrolls sideways. Every cell is
    a payload string; sorting uses the payload's orders. VTY2: vm (Market's ranges, the
    Players rows): Value to you, Title delta, Worth more to and Games follow the one range (WORTH_JS;
    each cell starts as the engine's own string, this team's over the default range)."""
    from .roster import WORTH_COLS as RW
    r = tp["roster"]
    vm = vm or {}
    rg = ((vm.get("market") or {}).get("available") or {}).get("ranges") or {}
    at = {x["name"]: str(x["i"]) for x in (vm.get("players") or {}).get("rows") or []}
    cls_of = {t["manager"]: t["cls"] for t in vm.get("teams") or []}

    def inside(c):
        if c["k"] == "wmore" and " " in c["t"]:            # "Dana +12": his name in his color
            m, _sp, by = c["t"].partition(" ")
            return names.one(m, cls_of.get(m, "")) + " " + clean(by)
        return _dcell(c)

    default = r["default"]
    groups = r["groups"]
    g0 = groups[0]["key"]
    o = [f'<section class="lh-card lh-card--flush v2-rtwrap" data-section="roster" data-mode="simple" '
         f'data-group="{clean(g0)}"><div class="lh-sechead v2-pad">'
         f'<h2 class="lh-eyebrow">Roster</h2>{_info(ids, "proj")}'
         '<div class="lh-toggle" role="group" aria-label="Table detail"><button type="button" aria-pressed="true" '
         'data-mode="simple">Simple</button><button type="button" aria-pressed="false" data-mode="detailed">Detailed'
         '</button></div></div>' + _fit(tp.get("fit"), ids) +
         '<div class="v2-dchips" role="tablist" aria-label="Columns" hidden>'
         + "".join(f'<button type="button" class="v2-dchip" role="tab" data-dgroup="{clean(g["key"])}" '
                   f'aria-selected="{"true" if g["key"] == g0 else "false"}">{clean(g["label"])}</button>' for g in groups)
         + '</div>'
         # VTY2: the one range, with the groups that show its columns
         + "".join(f'<div class="v2-gnote" data-gnote="{g}"><div class="v2-fchips v2-pad v2-wrg">'
                   f'{pm.range_chip(rg["tabs"], rg["default"])}<span class="lh-sub" data-wsub></span></div></div>'
                   for g in ("value", "all") if rg.get("tabs")) +
         f'<div class="v2-scroll"><table class="lh-table v2-rt" data-mode="simple" data-group="{clean(g0)}" '
         f'data-wt="" data-wm="{clean(tp["m"])}" '
         f'data-sort="{clean(default)}" data-dir="1" '
         f'data-orders=\'{clean(json.dumps(r["orders"], separators=(",", ":")))}\'><thead><tr>']
    for k, lab, _det in SIMPLE_COLS:
        cls = "v2-sticky" if k == "name" else "v2-sc"
        sort = f' aria-sort="descending"' if k == default else ""
        o.append(f'<th class="{cls}"{sort} data-k="{k}"><button type="button" '
                 f'class="v2-tap" data-sort="{k}"{colh("roster", k)}>{clean(lab)}<span class="v2-arrow">'
                 f'{" &#9662;" if k == default else ""}</span></button></th>')
    for k in r["keys"]:
        gcls = " ".join(f"v2-g-{g}" for g in r["gs"][k])
        wc = f' data-wc="{RW[k]}"' if k in RW else ""
        o.append(f'<th class="v2-dc {gcls}"{wc} data-k="d_{k}"><button type="button" class="v2-tap" data-sort="d_{k}"'
                 f'{colh("roster", k)}>{clean(r["cols"][k]["label"])}<span class="v2-arrow"></span></button></th>')
    o.append("</tr></thead>")

    def row(p, inactive):
        cells = [f'<td class="v2-sticky">{_pl(p["name"], p["card"], "lh-name v2-tap")}'
                 f'<span class="lh-sub">{clean(p["meta"])}'
                 + (f'<span class="v2-chips">{"".join(_chip(c) for c in p["chips"])}</span>' if p["chips"] else "")
                 + "".join(f" &middot; {clean(n)}" for n in p["notes"]) + "</span></td>"]
        for k, _lab, _det in SIMPLE_COLS[1:]:
            cells.append(f'<td class="v2-sc">{clean(p["cells"][k])}</td>')
        for c in p["dcells"]:
            gcls = " ".join(f"v2-g-{g}" for g in r["gs"][c["k"]])
            wc = f' data-wc="{RW[c["k"]]}"' if c["k"] in RW else ""
            cells.append(f'<td class="v2-dc {gcls}"{wc}>{inside(c)}</td>')
        return f'<tr data-i="{p["i"]}" data-w="{clean(at.get(p["name"], ""))}"{" class=" + chr(34) + "lh-inactive" + chr(34) if inactive else ""}>' + "".join(cells) + "</tr>"
    o.append('<tbody class="v2-active">' + "".join(row(p, False) for p in r["active"]) + "</tbody>")
    if r["il"]:
        o.append(f'<tbody class="v2-il"><tr class="lh-group"><td colspan="{len(SIMPLE_COLS) + len(r["keys"])}">IL slots'
                 '</td></tr>' + "".join(row(p, True) for p in r["il"]) + "</tbody>")
    o.append("</table></div>"
             '<div class="lh-table-note" data-wnote hidden></div>'
             f'<div class="lh-table-note">{clean(tp["size"])}.</div>')          # HC1 T2
    # HC1 T3: no group definition lines (each column header opens its definition)
    o.append("".join(f'<div class="lh-table-note v2-gnote" data-gnote="{clean(g["key"])}">{clean(n)}</div>'
                     for g in groups for n in r["notes"]))
    o.append("".join(f'<div class="lh-table-note">{clean(x)}</div>' for x in tp["pending"]) + "</section>")
    return "".join(o)


def _keep_bars(rows: list, tp: dict) -> str:
    """Keepers are bars with the cut line everywhere (rule A.13; Front
    office's drawing): each player's keep chance in keep order, the line after
    the last one who is kept."""
    o = []
    for k in rows:
        o.append(f'<div class="v2-keep {tp["team"]["cls"]}{" v2-keep--out" if k["out"] else ""}">'
                 f'<span class="lh-rank__n">{clean(k["rank"])}</span>'
                 f'<span class="v2-minw">{_pl(k["name"], k["card"])}<span class="lh-sub">{clean(k["meta"])}</span></span>'
                 f'<span class="lh-bar-h" role="img" aria-label="Keep chance {clean(k["keep"])}">'
                 f'<span style="width:{clean(k["w"])}"></span></span>'
                 f'<span class="lh-num v2-keepv">{clean(k["keep"])}</span></div>')
        if k["cut"]:
            o.append(f'<div class="v2-keep-cut">{clean(tp["keep_cut"])}</div>')
    return "".join(o)


# R2a (Nick 12-13): My team's tabs, Front office first, as a scrolling row (front_office.PAGE_CSS)
TEAM_TABS = [("front", "Front office"), ("roster", "Roster"), ("schedule", "Schedule"), ("stats", "Stats"),
             ("keepers", "Keepers"), ("moves", "Moves")]


def _others(tp: dict, vm: dict) -> str:
    """R2a: the other teams as monograms in the team header; each opens that team's page on the same tab
    (the script keeps the segment: seen['team'])."""
    o = ['<div class="v2-others"><span class="lh-label">Other teams</span><span>']
    for t in vm["teams"]:
        if t["manager"] == tp["m"]:
            continue
        o.append(f'<a class="v2-oteam v2-tap" href="#/teams/{clean(quote(t["manager"], safe=""))}" '
                 f'aria-label="{clean(t["team"])}, {clean(t["manager"])}">{_mono(t, "28")}</a>')
    o.append("</span></div>")
    return "".join(o)


def _team_page(tp: dict, vm: dict, ids: _Ids) -> str:
    """R2a: My team's page. A tab root (the hub's header shows, no back bar): it opens on Front office; the
    other teams are the header's monograms."""
    t = tp["team"]
    o = [f'<section class="v2-screen" data-route="{clean(tp["route"])}" hidden>',
         f'<div class="v2-hdr-team">{_mono(t, "72")}<div class="v2-minw"><h1 class="v2-hdr-name">{clean(t["team"])}</h1>'
         + (f'<span class="lh-meta">{pmg.mlink(tp["m"])} &middot; {clean(tp["msub"])}</span>' if tp.get("msub") is not None
            else f'<span class="lh-meta">{clean(tp["sub"])}</span>')
         + _status_line(tp["status"], ids)                                     # V5: his team status
         + _others(tp, vm)                                                     # R2a: the other teams
         + '</div></div><div class="v2-stack">',
         _seg("team", TEAM_TABS)]
    # front office (FO1; R2a: the first tab): the part's ref (published) or template (preview)
    o.append(pfo.pane(tp, vm["mode"], first=True))
    # roster: the table alone (Nick, 12-24: the four tiles and Likely keepers are on Front office, Stats,
    # Schedule, Keepers, Home and Matchups)
    o.append('<div class="v2-pane" data-pane-of="roster" hidden>'
             + _roster(tp, ids, vm) + "</div>")
    # schedule (5d2 s.1: the redesign, modules/hub_v2/page_sched.py)
    o.append('<div class="v2-pane" data-pane-of="schedule" hidden>'
             + ps.schedule_pane(tp["sched2"], t, lambda n, c: _pl(n, c, "lh-name v2-tap"),
                                info=lambda key, meta="": _info(ids, key, meta)) + "</div>")
    # moves
    o.append('<div class="v2-pane" data-pane-of="moves" hidden><section class="lh-card v2-gap8">'
             '<div class="lh-sechead"><h2 class="lh-eyebrow">Moves</h2><span class="lh-meta">newest first</span></div>')
    if not tp["moves"]:
        o.append('<p class="v2-p">No moves this season.</p>')
    for mv in tp["moves"]:
        o.append('<div class="lh-divider v2-move"><div class="v2-minw">'
                 '<span class="lh-sub">' + " &middot; ".join(clean(x) for x in (mv["week"], mv["when"], mv["time"]) if x)
                 + '</span>'
                 + "".join(f'<span class="v2-mvp"><span class="v2-mk v2-mk--{clean(x["kind"])}">{clean(x["marker"])}</span>'
                           f'{_segs(x["segs"]) if x.get("segs") else clean(x["text"])}</span>' for x in mv["parts"])
                 + (f'<span class="lh-sub">{clean(mv["note"])}</span>' if mv["note"] else "")
                 + f'</div><span class="lh-status lh-status--neutral">{clean(mv["state"])}</span></div>')
    o.append("</section></div>")
    # keepers
    # R4 (rule A.13): bars with the cut line, the drawing Front office uses;
    # the old table's column definitions are in the InfoTip
    o.append('<div class="v2-pane" data-pane-of="keepers" hidden><section class="lh-card v2-gap8" data-section="keep-all">'
             f'<div class="lh-sechead"><h2 class="lh-eyebrow">Keep chance</h2>{_info(ids, "keep_all")}</div>'
             + _keep_bars(tp["keep_all"], tp) + '</section></div>')
    # stats (TS2): the frame's ref (published) or template (preview), opened on the tab's first show
    o.append(pst.pane(tp, vm["mode"]))
    o.append("</div></section>")
    return "".join(o)


def _matchup_page(mu: dict, vm: dict, ids: _Ids) -> str:
    o = [f'<section class="v2-screen" data-route="{clean(mu["route"])}" data-detail="1" hidden>',
         _topbar("#/matchups", "Matchups", vm["age"]), '<div class="v2-mhead">']
    for s in mu["sides"]:
        t = s["team"]
        o.append(f'<div class="v2-mside {t["cls"]}">{_mono(t, "36")}<span class="v2-minw">'
                 f'<a class="lh-mrow__name v2-tap" href="{t["href"]}">{clean(s["name"])}</a>'
                 f'<span class="lh-sub">{pmg.mlink(s["manager"]) if t.get("mhref") else clean(s["manager"])} &middot; '
                 f'{clean(s["record"])} &middot; proj {clean(s["proj"])}</span>'
                 f'</span><span class="v2-score">{clean(s["now"])}</span></div>')
    a, b = mu["sides"]
    o.append(f'<span class="lh-winbar" role="img" aria-label="{clean(mu["bar_aria"])}">'
             f'<span class="{a["team"]["cls"]}" style="width:{clean(mu["bar_a"])}"></span><span class="{b["team"]["cls"]}"></span></span>'
             f'<span class="v2-wbar-l"><span class="{a["team"]["cls"]} lh-team-text">{clean(a["wlab"])}</span>'
             f'{_info(ids, "win")}'
             f'<span class="{b["team"]["cls"]} lh-team-text">{clean(b["wlab"])}</span></span>'
             f'<span class="lh-meta">{clean(mu["sub"])}</span></div><div class="v2-stack">')
    o.append(_seg("matchup", [("summary", "Summary"), ("win", "Win %"), ("flow", "Game flow"), ("lines", "Lines"),
                              ("box", "Box score")]))
    # summary (R1): the week night by night (Starts left's numbers live in it now: each night to
    # come carries both teams' starts left), the blurbs as the week's timeline, who's missing
    tm = {s["manager"]: s["team"] for s in mu["sides"]}
    o.append('<div class="v2-pane" data-pane-of="summary">' + _ahead(mu, ids) + _nights(mu, ids) + _timeline(mu["timeline"], tm)
             + '<section class="lh-card v2-gap8"><h2 class="lh-eyebrow">Who\'s missing</h2>')
    if not mu["missing"]:
        o.append('<p class="v2-p">Everyone is available.</p>')
    for x in mu["missing"]:
        o.append(f'<div class="v2-missing lh-divider {x["team"]["cls"]}"><span class="lh-swatch"></span>'
                 f'<span class="v2-minw">{_pl(x["name"], x["card"])}<span class="lh-sub">{clean(x["sub"])}</span></span>'
                 f'{_chip(x["chip"])}</div>')
    o.append("</section></div>")
    # win %
    o.append('<div class="v2-pane" data-pane-of="win" hidden><section class="lh-card v2-gap8"><div class="lh-sechead">'
             f'<h2 class="lh-eyebrow">Win chance this week</h2>{_info(ids, "win", a["team"]["manager"])}</div>'
             + _chart(mu["win"], ids.next("ch")) + "</section></div>")
    # game flow
    o.append('<div class="v2-pane" data-pane-of="flow" hidden><section class="lh-card v2-gap8"><div class="lh-sechead">'
             '<h2 class="lh-eyebrow">Game flow</h2><span class="lh-meta">Points by day &middot; dashed = projected</span></div>'
             + _chart(mu["flow"], ids.next("ch")) + "</section></div>")
    # lines
    o.append('<div class="v2-pane" data-pane-of="lines" hidden><section class="lh-card v2-gap8"><div class="lh-sechead">'
             f'<h2 class="lh-eyebrow">The lines</h2>{_info(ids, "lines")}</div><div class="lh-kpis">')
    for r in mu["lines"]["rows"]:
        o.append(f'<div class="lh-kpi lh-kpi--nested"><span class="lh-label">{clean(r["label"])}</span>'
                 f'<span class="lh-kpi__value">{clean(r["value"])}</span><span class="lh-kpi__ctx">{clean(r["ctx"])}</span></div>')
    o.append(f'</div><span class="lh-sub">{clean(mu["lines"]["note"])}</span></section></div>')
    o.append(_box_pane(mu, vm))                     # BX1
    o.append("</div></section>")
    return "".join(o)


def _box_pane(mu: dict, vm: dict) -> str:
    """BX1: a matchup page's Box score pane (page_box.pane): the frame's ref,
    or why the run has none."""
    bxd = vm.get("box") or {}
    if bxd.get("error"):
        return pbx.pane(None, note=f"The box score couldn't update on this run: {bxd['error']}")
    return pbx.pane((bxd.get("refs") or {}).get(mu.get("box_id")))


def _final_lines(lc: dict, ids: _Ids) -> str:
    """BX1: a finished matchup's Lines pane: the closing line it had."""
    o = ['<div class="v2-pane" data-pane-of="lines" hidden><section class="lh-card v2-gap8"><div class="lh-sechead">'
         f'<h2 class="lh-eyebrow">The closing line</h2>{_info(ids, "lines")}</div>']
    if lc["lines"]["rows"]:
        o.append('<div class="lh-kpis">')
        for r in lc["lines"]["rows"]:
            o.append(f'<div class="lh-kpi lh-kpi--nested"><span class="lh-label">{clean(r["label"])}</span>'
                     f'<span class="lh-kpi__value">{clean(r["value"])}</span>'
                     f'<span class="lh-kpi__ctx">{clean(r["ctx"])}</span></div>')
        o.append("</div>")
    o.append(f'<span class="lh-sub">{clean(lc["lines"]["note"])}</span></section></div>')
    return "".join(o)


def _final_win(lc: dict, ids: _Ids) -> str:
    a = lc["sides"][0]
    o = ['<div class="v2-pane" data-pane-of="win" hidden><section class="lh-card v2-gap8">'
         f'<div class="lh-sechead"><h2 class="lh-eyebrow">Win chance through the week</h2>'
         f'{_info(ids, "win", a["team"]["manager"])}</div>']
    o.append(_chart(lc["win"], ids.next("ch")) if lc["win"] is not None else f'<p class="v2-p">{clean(lc["win_note"])}</p>')
    o.append("</section></div>")
    return "".join(o)


def _final_head(lc: dict, vm: dict) -> list:
    o = [f'<section class="v2-screen" data-route="{clean(lc["route"])}" data-detail="1" hidden>',
         _topbar("#/matchups", "Matchups", vm["age"]), '<div class="v2-mhead">']
    for s in lc["sides"]:
        t = s["team"]
        o.append(f'<div class="v2-mside {t["cls"]}">{_mono(t, "36")}<span class="v2-minw">'
                 f'<a class="lh-mrow__name v2-tap" href="{t["href"]}">{clean(s["name"])}</a>'
                 f'<span class="lh-sub">{clean(s["manager"])} &middot; final</span>'
                 f'</span><span class="v2-score">{clean(s["score"])}</span></div>')
    a, b = lc["sides"]
    o.append(f'<span class="lh-winbar" role="img" aria-label="{clean(lc["bar_aria"])}">'
             f'<span class="{a["team"]["cls"]}" style="width:{clean(lc["bar_a"])}"></span><span class="{b["team"]["cls"]}"></span></span>'
             f'<span class="lh-meta">{clean(lc["result"])} &middot; {clean(lc["sub"])}</span></div><div class="v2-stack">')
    return o


def _final_summary(lc: dict, ids) -> str:
    """A finished matchup's Summary (last week's, R1; every earlier week's too
    since MS1): the week night by night, the timeline (the published issue's
    matchup summary or the Final paragraph first, Monday's preview last), the
    closing line and how it went."""
    tm = {s["manager"]: s["team"] for s in lc["sides"]}
    return ('<div class="v2-pane" data-pane-of="summary">'
            + (_nights(lc, ids) if lc["nights"] else "") + _timeline(lc["timeline"], tm)
            + '<section class="lh-card v2-gap8"><h2 class="lh-eyebrow">The closing line</h2>'
            f'<p class="v2-p">{clean(lc["line"])}</p>'
            + (f'<p class="v2-p"><b>{clean(lc["verdict"])}</b></p>' if lc["verdict"] else "")
            + '</section></div>')


def _past_page(lc: dict, vm: dict, ids) -> str:
    """BX1: a matchup of a week before last week, as it ended (the week
    picker's part carries it): Summary (MS1), Win %, Game flow, the closing
    line, Box score."""
    o = _final_head(lc, vm)
    o.append(_seg("pastmu", [("summary", "Summary"), ("win", "Win %"), ("flow", "Game flow"), ("lines", "Lines"),
                             ("box", "Box score")]))
    o.append(_final_summary(lc, ids))
    o.append(_final_win(lc, ids))
    o.append('<div class="v2-pane" data-pane-of="flow" hidden><section class="lh-card v2-gap8"><div class="lh-sechead">'
             '<h2 class="lh-eyebrow">Game flow</h2><span class="lh-meta">Points by day &middot; final</span></div>'
             + _chart(lc["flow"], ids.next("ch")) + "</section></div>")
    o.append(_final_lines(lc, ids))
    o.append(_box_pane(lc, vm))
    o.append("</div></section>")
    return "".join(o)


def _last_week(lw: dict, ids, heading: str = "Last week", tipkey: str = "last_week") -> str:
    """Matchups' Last week (4b decision 11): final scores and how the closing
    line did; each opens the matchup as it stood at the end. BX1: the week
    picker's earlier weeks are drawn the same way, headed "Final scores"."""
    o = ['<section class="v2-sec" data-section="last"><div class="lh-sechead">'
         f'<h2 class="lh-eyebrow">{clean(heading)}</h2>{_info(ids, tipkey)}'
         f'<span class="lh-meta lh-meta--canvas">{clean(lw["title"])}</span></div>']
    # R1 (rule B.2): the live card's shape (final_mcard); the result and the closing line's
    # verdict live in the card's tiles and the page's Summary and Lines
    o += [final_mcard(lc, i) for i, lc in enumerate(lw["cards"])]
    o.append("</section>")                           # R4 (rule A.6): the caption is the InfoTip's
    return "".join(o)


def _future_week(fw: dict) -> str:
    """BX2: an upcoming week in the week picker: its matchups, each opening its
    page (the Box score, every night projected)."""
    # R1: "Week 11" as the title, its dates and "no line yet" as the meta (mock A2)
    wk, _sep, dates = fw["title"].partition(" \u00b7 ")
    o = ['<section class="v2-sec" data-section="upcoming"><div class="lh-sechead">'
         f'<h2 class="lh-eyebrow">{clean(wk)}</h2>'
         f'<span class="lh-meta lh-meta--canvas">{clean(dates) + " &middot; " if dates else ""}no line yet</span></div>']
    o += [upcoming_mcard(fc, i) for i, fc in enumerate(fw["cards"])]
    o.append((f'<span class="lh-sub">{clean(fw["note"])}</span>' if fw["note"] else "") + "</section>")
    return "".join(o)


def _future_page(fc: dict, vm: dict) -> str:
    """BX2: an upcoming week's matchup page: the two teams, and the Box score
    (its only pane, shown: every night a projection, pbx.preview_html)."""
    o = [f'<section class="v2-screen" data-route="{clean(fc["route"])}" data-detail="1" hidden>',
         _topbar("#/matchups", "Matchups", vm["age"]), '<div class="v2-mhead">']
    for s_ in fc["sides"]:
        t = s_["team"]
        o.append(f'<div class="v2-mside {t["cls"]}">{_mono(t, "36")}<span class="v2-minw">'
                 f'<a class="lh-mrow__name v2-tap" href="{t["href"]}">{clean(s_["name"])}</a>'
                 f'<span class="lh-sub">{clean(s_["manager"])} &middot; {clean(s_["record"])}</span>'
                 '</span></div>')
    o.append(f'<span class="lh-meta">{clean(fc["sub"])}</span></div><div class="v2-stack">')
    bxd = vm.get("box") or {}
    if bxd.get("error"):
        o.append(pbx.pane(None, note=f"The box score couldn't update on this run: {bxd['error']}", shown=True))
    else:
        o.append(pbx.pane((bxd.get("refs") or {}).get(fc["box_id"]), shown=True))
    o.append("</div></section>")
    return "".join(o)


def _last_page(lc: dict, vm: dict, ids: _Ids) -> str:
    """Last week's matchup as it stood at the end: Summary (the issue's
    matchup summary or the final paragraph, Monday's preview, the closing line), Win %, Game flow, the
    closing line (BX1) and the Box score (BX1)."""
    o = _final_head(lc, vm)
    o.append(_seg("lastmu", [("summary", "Summary"), ("win", "Win %"), ("flow", "Game flow"), ("lines", "Lines"),
                             ("box", "Box score")]))
    o.append(_final_summary(lc, ids))
    o.append(_final_win(lc, ids))
    o.append('<div class="v2-pane" data-pane-of="flow" hidden><section class="lh-card v2-gap8"><div class="lh-sechead">'
             '<h2 class="lh-eyebrow">Game flow</h2><span class="lh-meta">Points by day &middot; final</span></div>'
             + _chart(lc["flow"], ids.next("ch")) + "</section></div>")
    o.append(_final_lines(lc, ids))
    o.append(_box_pane(lc, vm))
    o.append("</div></section>")
    return "".join(o)


# =============================================================================
# the page
# =============================================================================

def render(vm: dict, *, cards: dict = None) -> str:
    """The page as one HTML string. cards: the preview's plaintext new-card
    bundle ({"cards": {key: {"html", "photo"}}}, publish.preview_cards),
    embedded only in preview."""
    from . import tokens
    if cards is not None and vm["mode"] != "preview":
        raise ValueError("the cards are embedded only in the plaintext preview")
    ids = _Ids()
    # BX1: the preview's box score and week parts as templates, first (the
    # matchup pages and the week picker carry their template ids); published,
    # publish.box_files filled the refs before this call
    bx_tpl = pbx.templates(vm) if vm["mode"] == "preview" else ""
    o = ["<!DOCTYPE html>", '<html lang="en"><head><meta charset="utf-8">',
         '<meta name="viewport" content="width=device-width,initial-scale=1">', '<meta name="robots" content="noindex">',
         f"<title>{clean(vm['title'])}</title>",
         f"<style>{tokens.css(LAYOUT_CSS + pp.CSS + pm.CSS + pl.CSS + pmg.MGR_LINK_CSS + pst.CSS + pbx.CSS + pfo.PAGE_CSS + viewer_css([t['manager'] for t in vm['teams']]) + flags_css(vm))}"
         "</style>",
         _pictures_style(vm.get("pictures") or []) + "</head><body>",
         f'<div class="v2-app" id="hub" data-epoch="{vm["epoch"]}" data-stale-hours="{vm["stale_hours"]}">']
    # header (tab roots), then the banners, then the tab bar (a top bar on desktop)
    o.append('<header class="lh-header lh-on-dark v2-hdr" id="app-header"><div class="v2-stale-hd">'
             f'<span class="v2-minw"><span class="lh-header__title">{clean(vm["title"])}</span>'
             f'<span class="lh-header__date">{clean(vm["week_label"])}</span></span>'
             f'<span class="v2-hdr-btns"><button type="button" class="lh-iconbtn v2-me" id="me-btn" data-me '
             f'aria-expanded="false" aria-controls="me-sheet" aria-label="I\'m: pick your team">'
             f'<span class="v2-me-l">I&rsquo;m&hellip;</span></button>'
             f'<button type="button" class="lh-iconbtn" data-go="search" aria-label="Search players">{pp.SEARCH}</button>'
             '</span></div>'
             f'<div class="lh-fresh"><span class="lh-fresh__dot" id="fresh-dot"{" hidden" if vm["stale"] else ""}></span>'
             + _hd_times(vm, ids) + '</div>'
             # a report that is missing or too old still shows on the header itself
             + (f'<span class="v2-lock">{clean(vm["nba"]["text"])}</span>'
                if (vm.get("nba") or {}).get("text") and not vm["nba"].get("ok") else "")
             + '</header>')
    o.append(_me_sheet(vm, ids))                       # 5e: the "I'm..." picker
    o.append('<div class="v2-stale-wrap">')
    if vm["mismatch"]:
        o.append(f'<div class="v2-banner" role="status"><b>Do not price anything off this page.</b> '
                 f'{clean(vm["mismatch"])}.</div>')
    if vm["engine_note"]:
        o.append(f'<div class="v2-calm">{clean(vm["engine_note"])}</div>')
    if vm.get("closing_note"):                     # H52: a refused closing line, the night went on
        o.append(f'<div class="v2-calm">{clean(vm["closing_note"])}</div>')
    for f in (vm.get("nba") or {}).get("flags") or []:     # 5a: the NBA report's flags, as the current header shows them
        o.append(f'<div class="v2-calm">{clean(f)}</div>')
    o.append(f'<div class="lh-stale" id="stale" role="status"{"" if vm["stale"] else " hidden"}>{WARN}'
             f'<span>{clean(vm["stale_text"])}</span></div></div>')
    o.append('<nav class="lh-tabbar" aria-label="Main">' + "".join(
        f'<a href="{t["href"]}" data-tab="{t["key"]}"{" aria-current=" + chr(34) + "page" + chr(34) if t["key"] == "home" else ""}>'
        f'{_icon(ICONS[t["key"]], "22")}<span>{clean(t["label"])}</span></a>' for t in vm["tabs"]) + "</nav>")
    o.append('<main class="v2-main">')

    # ---------------------------------------------------------------- home
    o.append('<section class="v2-screen" data-route="home">')
    o.append(_flags(vm))                     # HF1: the open flags, for the commissioner's "I'm..." only
    if vm["issue"]:
        k, v = vm["issue"]["attr"]
        o.append(f'<div class="v2-issuerow"><button type="button" class="lh-issuebar" {k}="{clean(v)}"><span class="v2-ib">{DOC}'
                 f'<span class="v2-note"><strong>Latest issue</strong> &middot; {clean(vm["issue"]["text"])}</span></span>'
                 f'{CHEV}</button>'
                 # 5d1 s.6 (Nick, 11-20: past newsletters are hard to find): League > Archive
                 '<a class="lh-link v2-allissues" href="#/league/archive">All issues &rsaquo;</a></div>')
    if vm.get("gm_url"):
        # the GM chat (Nick, 12-02: a row right under Latest issue); its own address
        o.append(f'<a class="lh-issuebar v2-gmbar" href="{clean(vm["gm_url"])}"><span class="v2-ib">{CHAT}'
                 '<span class="v2-note"><strong>Your GM</strong> &middot; Ask about your team</span></span>'
                 f'{CHEV}</a>')
    o.append('<div class="v2-stack"><div class="v2-cols"><div class="v2-col">'
             '<section class="v2-sec" data-section="matchups">' + _mc_head(vm, ids)
             + "".join(_matchup_card(mu, i) for i, mu in enumerate(vm["matchups"])) + "</section>"
             + _ranking(vm, ids)                     # HD1 (Nick 12-21): right under This week's matchups
             + _nightly(vm, ids) + '</div><div class="v2-col">'
             # R1 (Nick 12-11, 12-12): Home's Teams card is gone (every team name opens its team;
             # the Teams tab keeps the cards)
             + _window(vm, ids)                      # 5e: where the trade block was (it lives on Market)
             + "</div></div></div></section>")

    # ---------------------------------------------------------------- matchups
    g = vm["grid3"]
    o.append('<section class="v2-screen" data-route="matchups" hidden><div class="v2-stack">'
             + pbx.picker_html(vm.get("mweeks")) + '<div class="v2-cols" data-mw-now>'
             '<section class="v2-sec">' + _mc_head(vm, ids)
             + "".join(_matchup_card(mu, i) for i, mu in enumerate(vm["matchups"])) + "</section>"
             + '<section class="lh-card v2-gap8" data-section="grid"><div class="lh-sechead"><h2 class="lh-eyebrow">Games grid</h2>'
             + _info(ids, "games_grid", "starts per week") + '</div>'
             + _heat(g["rows"], g["cols"], total=bool(g.get("idle_label")), total_head=g.get("idle_label"),
                     label_of=lambda r: f'<a class="v2-heat-a v2-tap {r["team"]["cls"]}" href="{r["team"]["href"]}">'
                                        f'<span class="lh-swatch"></span>{clean(r["team"]["manager"])}</a>')
             + '</section>'
             + (_last_week(vm["last"], ids) if vm["last"] else "")
             # 5e (Nick's note 1): Next week at the bottom: This week, the grid, Last week, then Next week
             + (ps.next_week(vm["next_week"], {t["manager"]: t for t in vm["teams"]}, _mono,
                             _info(ids, "next_week")) if vm["next_week"] else "")
             + "</div></div></section>")
    for mu in vm["matchups"]:
        o.append(_lazy(_matchup_page(mu, vm, ids), vm))           # R1: a lazy part, published
    for lc in (vm["last"] or {}).get("cards", []):
        o.append(_lazy(_last_page(lc, vm, ids), vm))
    nw = vm["next_week"]
    for c in (nw or {}).get("cards", []):                      # 5d2 s.2: next week's previews
        o.append(_lazy(ps.next_page(c, nw, vm["next_strips"].get(c["id"], {}),
                                    {t["manager"]: t for t in vm["teams"]}, _mono,
                                    _topbar("#/matchups", "Matchups", vm["age"]), _info(ids, "next_week")), vm))

    # ---------------------------------------------------------------- teams
    # R2a: My team. With a team picked the script opens his team's page on Front office (#/teams ->
    # #/teams/<m>/front); with nobody picked, this list: a row picks (the same choice as "I'm...") and opens it
    o.append(_my_team(vm, ids))
    for tp in vm["team_pages"]:
        o.append(_lazy(_team_page(tp, vm, ids), vm))

    # ---------------------------------------------------------------- players (4c1)
    o.append(pp.players_screen(vm, ids))
    o.append(pp.card_screen(vm))
    o.append(pp.compare_screens(vm))

    # ---------------------------------------------------------------- market (4c3)
    o.append(pm.market_screen(vm, ids, _info, lambda t: _mono(t)))

    # ---------------------------------------------------------------- league (4c4)
    if vm["mode"] == "preview" and vm["league"].get("awards") is not None:    # 4c5: Awards, a template
        vm["league"]["awards_html"] = pl.awards_html(vm["league"]["awards"], _mono, _chart, INFO)
    if vm["mode"] == "preview" and vm["league"].get("money") is not None:     # MV1: Money, a template
        vm["league"]["money_html"] = pl.money_html(vm["league"]["money"], _mono)
    o.append(pl.league_screen(vm, ids, _info, _mono, _chart, DOC, CHEV))

    # ---------------------------------------------------------------- the manager cards (MC2)
    o.append(pmg.screens(vm, BACK, _chart, _tip_attrs, _lazy))

    # ---------------------------------------------------------------- placeholders
    for ph in vm["placeholders"]:
        o.append(f'<section class="v2-screen" data-route="{ph["key"]}" hidden><div class="v2-stack"><section class="lh-card">'
                 f'<h2 class="lh-eyebrow">{clean(ph["label"])}</h2><p class="v2-p">{clean(ph["text"])}</p>'
                 + "".join(f'<a class="lh-link" href="{clean(x["href"])}">{clean(x["t"])} on the current hub &rsaquo;</a>'
                           for x in ph["links"]) + "</section></div></section>")
    o.append("</main>")
    # R4 (rule A.6): the engine's line is League > Archive's alone
    o.append('<footer class="v2-foot">'
             + ('<button type="button" class="v2-forget v2-tap" id="forget" aria-haspopup="dialog" '
                'aria-controls="forget-ask">Forget this phone</button>'
                if vm["mode"] == "publish" else "Local preview, not published") + "</footer>")
    if vm["mode"] == "publish":
        # 5c (Nick, 11-20): Forget asks first, in the page (no browser confirm())
        o.append(FORGET_ASK)
    o.append('<div class="v2-issue" id="issue-view" hidden><div class="v2-topbar"><button type="button" class="lh-back" '
             f'id="issue-close">{BACK}Archive</button><span class="lh-meta">Updated <span class="v2-age">{clean(vm["age"])}'
             '</span></span></div><iframe id="issue-frame" title="Newsletter"></iframe></div>')
    o.append("</div>")
    if vm["mode"] == "preview":                    # 4c4: History's chips, plaintext, this machine only
        o.append(pl.templates(vm["league"], _mono))
        o.append(pst.templates(vm))                # TS2: Team > Stats' frames and chips, the same way
        o.append(pfo.templates(vm))                # FO1: each team's Front office, the same way
        o.append(bx_tpl)                           # BX1: the box score and the week picker's weeks
    # 5d1 s.5: every column's definition, once (the header popovers read it). HUB-C5: published, a
    # lazy part (publish.coldefs_files), fetched right after unlock (the page's colLoad)
    if vm.get("coldefs_ref") is not None:
        o.append(f"<div data-coldefs data-part='{clean(json.dumps(vm['coldefs_ref'], separators=(',', ':')))}' "
                 "hidden></div>")
    else:
        o.append(coldefs_html())
    if cards is not None:
        blob = json.dumps(cards, separators=(",", ":"), ensure_ascii=True).replace("</", "<\\/")
        o.append(f'<script type="application/json" id="v2-cards">{blob}</script>')
    o.append(f"<script>{script()}</script></body></html>")
    return names.paint("\n".join(o), names.of(vm["teams"]))      # NB3: every manager's name in the page, in his color


def coldefs_html() -> str:
    """5d1 s.5: every column's definition, once (#v2-coldefs, infotips.columns_flat; the header
    popovers read it): inline in the preview; published (HUB-C5), this exactly, as one lazy part
    (publish.coldefs_files) that the page puts where its placeholder was."""
    from .infotips import columns_flat
    cdefs = json.dumps(columns_flat(), separators=(",", ":"), ensure_ascii=True).replace("</", "<\\/")
    return f'<script type="application/json" id="v2-coldefs">{cdefs}</script>'


def strip_script_comments(html: str) -> str:
    """HUB-C (12-10): the published page with its own script (script(), the
    page's one plain <script>) carried without its full-line // comments and
    without each line's leading indent: the same code, fewer bytes (about
    4 KB gzipped). Safe because no string in the script runs across a line
    end: with a backtick or a line ending in a backslash anywhere in it, the
    page comes back unchanged. The preview keeps the script as written."""
    js = script()
    whole = f"<script>{js}</script>"
    if html.count(whole) != 1 or "`" in js or any(ln.endswith("\\") for ln in js.split("\n")):
        return html
    lean = "\n".join(ln.lstrip(" \t") for ln in js.split("\n") if not ln.lstrip(" \t").startswith("//"))
    return html.replace(whole, f"<script>{lean}</script>")


# 5c: "Forget this phone" asks first (Nick, 11-20; the reviewer's call): an
# in-page confirm, never the browser's confirm() dialog
FORGET_ASK = ('<div class="v2-ask" id="forget-ask" role="alertdialog" aria-modal="true" aria-labelledby="forget-q" '
              'hidden><div class="v2-ask-box"><span id="forget-q">Forget this phone? You\'ll need the passphrase '
              'again.</span><span class="v2-ask-row"><button type="button" class="lh-btn v2-btn" id="forget-no">'
              'Cancel</button><button type="button" class="lh-btn v2-btn" id="forget-yes">Forget</button></span>'
              '</div></div>')


def script() -> str:
    """The page's one script: PAGE_JS with each tab's own script INSIDE its
    closure, before the first route() (4c4). Market's (4c3) used to follow the
    closure, where sortTable was not defined: its Sort select threw
    "sortTable is not defined". League's needs pick() and movedBox() too, and
    its routes must exist before the first route()."""
    tail = "route();check130();\n})();\n"
    if not PAGE_JS.endswith(tail):
        raise ValueError("PAGE_JS no longer ends with its first route() call")
    return PAGE_JS[:-len(tail)] + WORTH_JS + pm.JS + pl.JS + ps.JS + pp.JS + pst.JS + pbx.JS + pfo.JS + FLAGS_JS + tail


# HF1: a flag's Copy button copies its entry (the <code> beside it), then says
# "Copied" for a moment. The clipboard API where the page may use it, else a
# selected text area (older phones); either failing leaves the entry on screen.
FLAGS_JS = r"""
document.addEventListener('click',function(e){var b=e.target.closest&&e.target.closest('[data-copy]');if(!b){return;}
var t=b.parentNode.querySelector('code').textContent;
function ok(){b.textContent='Copied';setTimeout(function(){b.textContent='Copy';},1500);}
function old(){var a=document.createElement('textarea');a.value=t;document.body.appendChild(a);a.select();
try{if(document.execCommand('copy')){ok();}}catch(x){}document.body.removeChild(a);}
try{navigator.clipboard.writeText(t).then(ok,old);}catch(x){old();}});
"""


# VTY2 (Nick, 12-25: "I'd love to get all 3 of these tables to agree with each other"): VALUE TO YOU'S CELLS.
# Every table that shows a range's numbers (data-wt: Market's, Players' Value and All, a roster's Detailed) has
# empty cells (data-wc: which number, worth.COLS) on rows that name their player (data-w: his v2.players row).
# wFill writes the tables on screen from the range's ONE block (worth.page_table, a [data-worth] script in that
# range's Market part; mkLoad opens it), for the viewer, or on a roster with nobody picked for that team
# (data-wm); again on a new range or viewer, keeping the table's sort. data-wt's value is the column a table is
# first sorted by. No number is made here: strings are placed and the engine's orders followed. A tap on a number
# (data-wx) opens its math in the column definitions' popover.
WORTH_JS = r"""
var WK={vtv:'v',vtd:'t',edge:'e',vht:'h',wg:'g',d_tv:'v',d_tdelta:'t',d_wmore:'b',d_wg:'g'},WD={},DA='\u2014',MN='\u2212';
function wMe(t,D){return D.m.indexOf(VIEWER||t.getAttribute('data-wm')||'');}
function wRow(el){return WD[MK.r].r[el.closest('tr').getAttribute('data-w')];}
function wFill(){
  var k=MK.r,b=document.querySelector('[data-section="available"] div[data-mkrange="'+k+'"]'),
    ts=[].filter.call(document.querySelectorAll('table[data-wt]'),function(t){return t.offsetParent;});
  document.querySelectorAll('[data-mkr]').forEach(function(s){s.value=k;});
  if(!ts.length||!b){return;}
  mkLoad(b).then(function(){
    var s=b.querySelector('[data-worth]');if(!s||MK.r!==k){return;}
    WD[k]=WD[k]||JSON.parse(s.textContent);ts.forEach(function(t){wTable(t,WD[k]);});},function(){});
}
function wTable(t,D){
  var me=wMe(t,D),m=D.m[me],c=t.closest('section');
  if(t.wDone===D.k+me){return;}t.wDone=D.k+me;
  t.querySelectorAll('tr[data-w] td[data-wc]').forEach(function(d){var r=wRow(d);wCell(d,d.getAttribute('data-wc'),r,r&&r.c[me],m);});
  var n=c.querySelector('[data-wnote]'),x=D.s&&(D.s.all||D.s[m])||'';
  if(n){n.textContent=x;n.hidden=!x;}
  c.querySelectorAll('[data-wsub]').forEach(function(u){u.textContent=D.w;});
  var P=t.hasAttribute('data-porders'),a=P?'data-pcol':'data-sort',by=t.getAttribute(a),i=(t.getAttribute(P?'data-pdir':'data-dir')===(P?'a':'-1'))+1;
  if(!WK[by]&&!t.wBy&&me>=0){by=t.getAttribute('data-wt');i=1;}
  if(WK[by]){t.wBy=1;t.setAttribute(a,'');while(i--){if(P){plSort(by,t);}else{sortTable(t,by);}}}
}
function wCell(td,c,r,x,m){
  var v=!r?'':c==='g'?r.g:c==='h'?r.h:c==='b'?r.b&&r.b[1]:x&&x['vte'.indexOf(c)];
  td.textContent='';
  if(!v||v===DA){td.textContent=DA;return;}
  if(c==='b'){td.append(wName(r.b[0]),' ');}
  if('bgt'.indexOf(c)>=0){td.append(v);return;}
  // red is "worse", and never on his own players (every one is measured against the same free agent)
  var b=mk('button','v2-wx'+(c==='e'&&x[3]?' v2-wq':v.charAt(0)===MN&&(c==='e'||c==='v'&&r.o!==m)?' v2-wneg':''),v);
  b.setAttribute('data-wx',c);b.setAttribute('aria-label',r.n+' '+v+': see the math');td.append(b);
}
function wName(m){var p=viewerPick(m);return mk('span','v2-mgr '+(p?p.getAttribute('data-cls'):''),m);}
function wOrd(t,key,up){
  var c=WK[key],D=WD[MK.r];if(!c){return null;}if(!D){return [];}
  var at={},o=[];
  t.querySelectorAll('tr[data-w]').forEach(function(r){at[r.getAttribute('data-w')]=r.getAttribute('data-i');});
  (D.o['vte'.indexOf(c)<0?c:c+wMe(t,D)]||[]).forEach(function(k){if(at[k]){o.push(at[k]);delete at[k];}});
  return (up?o.reverse():o).concat(Object.values(at));
}
function wOpen(b){
  var t=b.closest('table'),D=WD[MK.r],r=wRow(b),c=b.getAttribute('data-wx'),j=c==='h'?D.m.indexOf(r.o):wMe(t,D),m=D.m[j],
    you=m===VIEWER,x=r.c[j],box=colBox(),g=mk('div','v2-wmath'),say,L,
    S=function(k){return you?D.t[k]:D.t[k].replace(/you/g,'they');},
    to=function(z){return ['Value to ',z===VIEWER?'you':wName(z)];};
  if(c==='e'){L=[[to(m),x[0]],[to(r.o),r.h],[['Edge'],x[2]]];
    say=S(x[3]?'q':x[2].charAt(0)===MN?'n':'p');}
  else{L=[[[r.n+' in ',you?'your':wName(m),you?' lineups':'\u2019s lineups'],x[4]],
      [[x[6]?x[6]+S(r.o?'b':'l'):S('s')],
        x[5]==='0'?'0':x[5].charAt(0)===MN?x[5].slice(1):MN+x[5]],[to(m),x[0]]];
    say=S(!r.o?'a':r.o===m?'w':'x')+(r.f?S('f')+r.f+'.':'');}
  L.forEach(function(l){var e=mk('span');e.append.apply(e,l[0]);g.append(e,mk('span','',l[1]));});
  box.textContent='';
  box.append(mk('b','',r.n),mk('span','lh-sub',D.l+', points'),g,mk('span','',say));
  box.hidden=false;colFor=b;b.setAttribute('aria-expanded','true');placePop(b,box);
}
"""


# PC2 (12-09; Nick: "when you click on OVR, pot, or dur to see definitions, they're
# partly blocked by the selection banner"): WHY -- the card's OVR / POT / DUR popovers
# sat in the tiles with z-index 5, the same as the card's sticky tabs (.pc-tabs), which
# come later in the page and so painted over them; the hero's archetype and minutes
# popovers sat inside .pc-who / .pc-arch, each its own stacking context at z-index 2.
# THE FIX (closeTips / popLift / popHome in PAGE_JS): an open InfoTip popover is lifted
# to the hub's top level while it shows (class v2-pop-out, z-index 30: above every bar
# of every page) and put back on close; one whose button left the page is removed.
# The explanation lives here, not in the script: comments in it ride in the first load.
PAGE_JS = r"""
(function(){
var hub=document.getElementById('hub');
var header=document.getElementById('app-header');
// 5e: the "I'm..." picker (5D2 decision 1). Cosmetic, remembered in this
// browser only (storage can throw or come back empty: then nobody is picked
// and the hub is as it was). Other pages read the viewer: window.HUBVIEW.get()
// and the "hub:viewer" event.
var VIEWER='';
try{VIEWER=localStorage.getItem('hub.viewer')||'';}catch(e){VIEWER='';}
function viewerPick(m){var ps=document.querySelectorAll('[data-me-pick]');
  for(var i=0;i<ps.length;i++){if(ps[i].getAttribute('data-me-pick')===m){return ps[i];}}return null;}
if(VIEWER&&!viewerPick(VIEWER)){VIEWER='';}
function applyViewer(){
  if(VIEWER){hub.setAttribute('data-viewer',VIEWER);}else{hub.removeAttribute('data-viewer');}
  var b=document.getElementById('me-btn');
  if(b){var p=VIEWER?viewerPick(VIEWER):null;b.innerHTML='';
    if(p){var s=document.createElement('span');s.className='lh-mono v2-mono-28 '+p.getAttribute('data-cls');
      s.setAttribute('aria-hidden','true');s.textContent=p.getAttribute('data-mono');b.appendChild(s);
      b.setAttribute('aria-label','I\u2019m '+VIEWER+': change');}
    else{var l=document.createElement('span');l.className='v2-me-l';l.textContent='I\u2019m\u2026';b.appendChild(l);
      b.setAttribute('aria-label','I\u2019m: pick your team');}}
  var ps=document.querySelectorAll('[data-me-pick]');
  for(var i=0;i<ps.length;i++){ps[i].setAttribute('aria-pressed',String(ps[i].getAttribute('data-me-pick')===VIEWER));}
  ownFirst(document);
}
// R1 (rule B.1; Nick 12-12: "just put your game first, no label"): in every list of matchup
// cards (Home, Matchups, the week picker's weeks) the viewer's game is first and the rest keep
// the engine's order (data-ord); nobody picked, the engine's order. Client side only: the
// published page is the engine's order. A list's cards sit together, so they are put back
// in place, in that order, before whatever follows the last of them.
function ownFirst(root){
  var cs=(root||document).querySelectorAll('[data-mgr]'),ps=[],i,k;
  for(i=0;i<cs.length;i++){if(ps.indexOf(cs[i].parentNode)<0){ps.push(cs[i].parentNode);}}
  for(i=0;i<ps.length;i++){
    var p=ps[i],kids=[];
    for(k=0;k<p.children.length;k++){if(p.children[k].hasAttribute('data-mgr')){kids.push(p.children[k]);}}
    var after=kids[kids.length-1].nextSibling,want=[],mine=null;
    for(k=0;k<kids.length;k++){want[Number(kids[k].getAttribute('data-ord'))]=kids[k];
      if(VIEWER&&('|'+kids[k].getAttribute('data-mgr')+'|').indexOf('|'+VIEWER+'|')>=0){mine=kids[k];}}
    if(mine){p.insertBefore(mine,after);}
    for(k=0;k<want.length;k++){if(want[k]&&want[k]!==mine){p.insertBefore(want[k],after);}}
  }
}
window.ownFirst=ownFirst;
function setViewer(m){VIEWER=m||'';
  try{if(VIEWER){localStorage.setItem('hub.viewer',VIEWER);}else{localStorage.removeItem('hub.viewer');}}catch(e){}
  applyViewer();
  try{document.dispatchEvent(new CustomEvent('hub:viewer',{detail:VIEWER}));}catch(e){}
}
window.HUBVIEW={get:function(){return VIEWER;},set:setViewer};
applyViewer();
document.addEventListener('click',function(e){
  var t=e.target.closest('[data-me]');
  if(t){var sh=document.getElementById('me-sheet'),open=sh.hidden;sh.hidden=!open;
    t.setAttribute('aria-expanded',String(open));return;}
  t=e.target.closest('[data-me-pick]');
  if(t){setViewer(t.getAttribute('data-me-pick'));document.getElementById('me-sheet').hidden=true;
    var b2=document.getElementById('me-btn');if(b2){b2.setAttribute('aria-expanded','false');}
    // R2a: My team's list (or the header's pick while it shows) opens the picked team
    if(VIEWER&&(t.hasAttribute('data-mt-go')||/^#?\/?teams\/?$/.test(location.hash))){route();}}
});
var seen={};                       // segmented-tab choice per kind, for the session
// 5c: A TAP REACHES WHAT IS DRAWN. A tap that reached a .v2-tap through its
// 44-point area (outside its own box), on a point where another tap target
// is drawn (its own box), goes to that one: the areas fill blank space only.
// Pointer taps only (a keyboard click has no point). Layout only.
var TAPSEL='a[href],button,select,input,label,[role="button"],[data-tip-h],[data-card],.lh-c-hit';
function inBox(el,x,y){var b=el.getBoundingClientRect();return x>=b.left&&x<=b.right&&y>=b.top&&y<=b.bottom;}
function drawnTap(t,x,y){
  if(inBox(t,x,y)){return null;}
  var st=document.elementsFromPoint(x,y);
  for(var i=0;i<st.length;i++){var el=st[i];
    if(el===t||t.contains(el)||el.contains(t)||!inBox(el,x,y)){continue;}
    var I=el.closest(TAPSEL);
    return (I&&I!==t&&!I.contains(t)&&!t.contains(I))?I:null;}
  return null;
}
document.addEventListener('click',function(e){
  if(!e.detail||(!e.clientX&&!e.clientY)){return;}
  var t=e.target&&e.target.closest?e.target.closest('.v2-tap'):null;if(!t){return;}
  var I=drawnTap(t,e.clientX,e.clientY);if(!I){return;}
  e.preventDefault();e.stopImmediatePropagation();
  if(typeof I.click==='function'){I.click();}else{I.dispatchEvent(new MouseEvent('click',{bubbles:true,cancelable:true}));}
},true);
// 5d1 s.5 (Nick, 11-20): COLUMN DEFINITIONS. A tap on a column's header opens
// a small popover: the column's name, its definition (infotips.COLUMNS, the
// page's one copy in #v2-coldefs) and, where the table sorts, a Sort button
// with the current direction: sorting moves inside the popover. It is placed
// like an InfoTip (placePop: inside the screen), and a tap elsewhere, Escape
// or a second tap on the header closes it.
// HUB-C5: published, the definitions are a lazy part ([data-coldefs]) fetched right after unlock
// (colLoad), so a popover normally never waits; one opened before it lands says "Opening..." and
// fills in when it does (null from colDefs: not in yet).
var COLDEFS=null,COLPOP=null,colFor=null,colPass=false,colWait=false;
function colDefs(){if(!COLDEFS){var e=document.getElementById('v2-coldefs');if(!e){return null;}
  COLDEFS=JSON.parse(e.textContent);}return COLDEFS;}
var COLFAIL='This part could not be opened. Reload the page.';
function colLoad(){
  var el=document.querySelector('[data-coldefs]');
  if(!el||colWait||!window.HUB||!window.HUB.part){return;}
  colWait=true;
  window.HUB.part(JSON.parse(el.getAttribute('data-part'))).then(function(p){
    el.outerHTML=p.html;colWait=false;if(colFor){colOpen(colFor);}},
    function(){colWait=false;if(colFor){placePop(colFor,colNote(COLFAIL));}});
}
setTimeout(colLoad,0);
function colNote(t){var box=colBox();box.textContent='';box.appendChild(mk('span','',t));return box;}
function colBox(){if(!COLPOP){COLPOP=document.createElement('div');COLPOP.className='lh-info__pop v2-colpop';
  COLPOP.id='v2-colpop';COLPOP.setAttribute('role','dialog');COLPOP.hidden=true;hub.appendChild(COLPOP);}return COLPOP;}
function colDir(btn){var th=btn.closest('th'),s=th?th.getAttribute('aria-sort'):null;
  return s==='descending'?'Sorted \u25be':(s==='ascending'?'Sorted \u25b4':'Not sorted by this');}
function colClose(){if(COLPOP){COLPOP.hidden=true;}if(colFor){colFor.setAttribute('aria-expanded','false');colFor=null;}}
function colOpen(btn){
  var D=colDefs();
  if(!D){colLoad();var nb=colNote(colWait?'Opening\u2026':COLFAIL);
    nb.hidden=false;colFor=btn;btn.setAttribute('aria-expanded','true');placePop(btn,nb);return;}
  var d=D[btn.getAttribute('data-colh')];if(!d){return;}
  var box=colBox();box.textContent='';box.appendChild(mk('b','',d[0]));box.appendChild(mk('span','',d[1]));
  if(btn.hasAttribute('data-sort')||btn.hasAttribute('data-psort')){
    var row=mk('span','v2-colsort'),sb=mk('button','v2-btn v2-colsort-b','Sort'),st=mk('span','v2-colsort-st',colDir(btn));
    sb.type='button';row.appendChild(sb);row.appendChild(st);box.appendChild(row);
    sb.addEventListener('click',function(ev){ev.stopPropagation();colPass=true;try{btn.click();}finally{colPass=false;}
      st.textContent=colDir(btn);});
  }
  box.hidden=false;colFor=btn;btn.setAttribute('aria-expanded','true');placePop(btn,box);
}
document.addEventListener('click',function(e){
  var b=e.target&&e.target.closest?e.target.closest('[data-colh],[data-wx]'):null;
  if(b&&!colPass){e.preventDefault();e.stopImmediatePropagation();var same=(colFor===b);colClose();
    if(!same){if(b.hasAttribute('data-wx')){wOpen(b);}else{colOpen(b);}}return;}
  if(colFor&&!(e.target.closest&&e.target.closest('#v2-colpop'))){colClose();}
},true);
window.addEventListener('scroll',function(){if(colFor){placePop(colFor,colBox());}},true);
window.addEventListener('resize',function(){if(colFor){placePop(colFor,colBox());}});
document.addEventListener('keydown',function(e){if(e.key==='Escape'&&colFor){var f=colFor;colClose();f.focus();}});
function screens(){return document.querySelectorAll('.v2-screen');}
var depth=0,focusSearch=false;    // hash changes since the page opened (the back buttons), the header's search
function legacy(){                // 5a: the current hub's #v-... links land on their new screens
  var h=location.hash.replace(/^#/,'');if(!h||h.charAt(0)==='/'){return;}
  var m,to=null,sg=null,pn=null;
  if(h==='v-main'){to='home';}
  else if(h==='v-last'){to='matchups';}
  else if(h==='v-chart'){to='league/standings';}
  else if(h==='v-block'||h==='v-advice'){to='market';sg='market';pn=(h==='v-block')?'block':'advice';}
  else if((m=/^v-roster-(.+)$/.exec(h))){to='teams/'+m[1];}
  else if((m=/^v-mu(\d+)-(\d+)-(sum|win|flow)$/.exec(h))){to='matchups/w'+m[1]+'-'+m[2];sg='matchup';
    pn={sum:'summary',win:'win',flow:'flow'}[m[3]];}
  if(to===null){return;}
  // 12-14: since R1 this week's matchup pages are lazy parts, so their tabs aren't in the page yet: a
  // matchup's three panes are known, and the screen's route() after its part opens shows the one asked for
  if(sg&&(sg==='matchup'||document.querySelector('.lh-seg[data-seg="'+sg+'"] [data-pane="'+pn+'"]'))){seen[sg]=pn;
    if(sg==='matchup'){seen['lastmu']=pn;}}
  try{history.replaceState(null,'','#/'+to);}catch(e){location.hash='#/'+to;}
}
// R4 (rule A.7): a detail page's back button says where it goes: the screen before it, kept with the
// history entry (so it is still right after a back). HERE: the screen showing, as the tab bar names it
// (a manager's page: his name).
var HERE='Home',FROM='';
function cameFrom(scr,parts){
  var s=history.state,b=scr.querySelector('.v2-topbar [data-back]'),mg=parts[0]==='manager';
  var a=document.querySelector('.lh-tabbar a[data-tab="'+parts[0]+'"] span');
  var n=mg?decodeURIComponent(parts[1]||''):a?a.textContent:HERE;
  if(!s||!s.from){s={from:depth>0?(mg&&n===HERE?FROM:HERE):''};try{history.replaceState(s,'');}catch(e){}}
  if(b&&depth>0&&s.from){b.lastChild.nodeValue=s.from;}
  HERE=n;FROM=s.from;
  age();                                        // a lazy page's bar was written when the hub was built
}
function route(){
  legacy();
  closeTips(null);
  var r=location.hash.replace(/^#\/?/,'')||'home';
  // 5d1: a route's query (e.g. #/league/standings?hl=Garrett: the title-odds highlight)
  var q={},qi=r.indexOf('?');
  if(qi>=0){r.slice(qi+1).split('&').forEach(function(kv){var p=kv.split('=');
    if(p[0]){q[decodeURIComponent(p[0])]=decodeURIComponent(p.slice(1).join('='));}});r=r.slice(0,qi)||'home';}
  window.routeQ=q;
  // 5e: Home's Moves window links (#/market?seg=moves, ?seg=advice) open that segment
  if(r==='market'&&q.seg&&document.querySelector('.lh-seg[data-seg="market"] [data-pane="'+q.seg+'"]')){seen['market']=q.seg;}
  var parts=r.split('/'),want=r,dyn='';
  // AR1: #/market/advice/<team>[/<goal>] -- Market, its Advice segment (page_advice's arRoute reads the rest)
  if(parts[0]==='market'&&parts[1]==='advice'){want='market';
    if(document.querySelector('.lh-seg[data-seg="market"] [data-pane="advice"]')){seen['market']='advice';}}
  if(parts[0]==='league'&&parts.length>1&&parts[1]){want='league';dyn='league';}
  if(parts[0]==='manager'&&parts[1]){want='manager/'+decodeURIComponent(parts[1]);seen['mgr']=parts[2]||'overview';}
  // TS2: #/teams/<m>/stats[/<chip>][?season=&all=1] -- the team page, its Stats tab
  if(parts[0]==='teams'&&parts[1]&&parts[2]==='stats'){want='teams/'+decodeURIComponent(parts[1]);dyn='tstats';seen['team']='stats';}
  // FO1: #/teams/<m>/front -- the team page, its Front office
  if(parts[0]==='teams'&&parts[1]&&parts[2]==='front'){want='teams/'+decodeURIComponent(parts[1]);seen['team']='front';}
  // R2a: #/teams/<m>/roster|keepers|moves -- the team page on that tab (the Front office cards' footers)
  if(parts[0]==='teams'&&parts[1]&&/^(roster|keepers|moves)$/.test(parts[2]||'')){
    want='teams/'+decodeURIComponent(parts[1]);seen['team']=parts[2];}
  // R2a: My team. #/teams with a team picked opens his page on Front office; nobody picked, the list
  if(r==='teams'&&VIEWER&&document.querySelector('.v2-screen[data-route="teams/'+VIEWER+'"]')){
    try{history.replaceState(null,'','#/teams/'+encodeURIComponent(VIEWER)+'/front');}catch(e){}
    want='teams/'+VIEWER;seen['team']='front';}
  // PF1: #/teams/<m>/schedule[/<day>] -- the team page, its Schedule, that day's tap open (Roster's line)
  if(parts[0]==='teams'&&parts[1]&&parts[2]==='schedule'){want='teams/'+decodeURIComponent(parts[1]);dyn='tsched';
    seen['team']='schedule';}
  // BX1: #/matchups/week/<n> (the week picker) and #/matchups/w<n>-<i>/<segment>
  if(parts[0]==='matchups'&&parts[1]==='week'){want='matchups';dyn='mweek';}
  if(parts[0]==='matchups'&&/^w\d+-\d+$/.test(parts[1]||'')&&parts[2]){want='matchups/'+parts[1];
    seen['matchup']=seen['lastmu']=seen['pastmu']=parts[2];}
  if(parts[0]==='players'&&parts.length>1&&parts[1]){
    if(parts[1]==='compare'){dyn=(parts.length>3&&parts[3])?'compare':'compare-pick';}else{dyn='player';}
    want=dyn;
  }
  var target=null,all=screens();
  for(var i=0;i<all.length;i++){if(all[i].getAttribute('data-route')===want){target=all[i];}}
  if(!target&&window.mwFind&&window.mwFind(want)){return;}     // BX1: an earlier week's page opens its week first
  if(!target){r='home';for(var j=0;j<all.length;j++){if(all[j].getAttribute('data-route')==='home'){target=all[j];}}}
  for(var k=0;k<all.length;k++){all[k].hidden=(all[k]!==target);}
  header.hidden=!!target.getAttribute('data-detail');
  var tab=r.split('/')[0];
  var ts=document.querySelectorAll('.lh-tabbar a');
  for(var t=0;t<ts.length;t++){if(ts[t].getAttribute('data-tab')===tab){ts[t].setAttribute('aria-current','page');}
    else{ts[t].removeAttribute('aria-current');}}
  hideTip();cameFrom(target,r.split('/'));
  if(lazyScreen(target)){window.scrollTo(0,0);return;}
  if(seen['dgroup']){dgroup(seen['dgroup']);}
  var segs=target.querySelectorAll('.lh-seg[data-seg]');
  for(var s=0;s<segs.length;s++){var kind=segs[s].getAttribute('data-seg');if(seen[kind]){pick(segs[s],seen[kind]);}}
  window.scrollTo(0,0);
  bigPic(target);
  if(dyn==='player'){showCard(parts[1]);}
  else if(dyn==='compare-pick'){showPick(parts[2]);}
  else if(dyn==='compare'){showCompare(parts[2],parts[3]);}
  else if(dyn==='league'&&window.lgRoute){window.lgRoute(parts.slice(1));}
  if(window.tsRoute&&want.indexOf('teams/')===0){window.tsRoute(target,dyn==='tstats'?parts:null,q);}
  if(window.foRoute&&want.indexOf('teams/')===0){window.foRoute(target);}
  if(dyn==='tsched'&&window.sdRoute){window.sdRoute(target,parts[3]||'');}
  if(window.mwRoute&&want==='matchups'){window.mwRoute(dyn==='mweek'?(parts[2]||''):'');}
  if(window.bxRoute){window.bxRoute(target);}
  nameFit(target);wFill();
  if(window.lgOdds){window.lgOdds();}
  if(window.lgHl){window.lgHl(dyn==='league'&&parts[1]==='standings'?(q.hl||''):'');}
  if(r==='players'&&focusSearch){focusSearch=false;var sf=document.getElementById('pl-search');if(sf){sf.focus();}}
}
window.addEventListener('hashchange',function(){depth++;route();});
function age(){
  var ms=Date.now()-Number(hub.getAttribute('data-epoch'));
  var lim=Number(hub.getAttribute('data-stale-hours'))*3600000,w;
  var m=Math.floor(ms/60000);
  if(ms<60000){w='just now';}
  else if(m<60){w=m+(m===1?' minute':' minutes')+' ago';}
  else if(ms<lim){var h=Math.round(ms/3600000);w=h+(h===1?' hour':' hours')+' ago';}
  else{var d=Math.round(ms/86400000);w=d+(d===1?' day':' days')+' ago';}
  var as=document.querySelectorAll('.v2-age');for(var i=0;i<as.length;i++){as[i].textContent=w;}
  document.getElementById('stale').hidden=!(ms>=lim);
  var dot=document.getElementById('fresh-dot');if(dot){dot.hidden=(ms>=lim);}
}
// the header's times, Pacific: the time alone today, with its weekday or date on another day
function when(ms){
  var z={timeZone:'America/Los_Angeles'},d=new Date(ms),n=new Date();
  var t=d.toLocaleTimeString('en-US',{hour:'numeric',minute:'2-digit',timeZone:z.timeZone});
  if(d.toLocaleDateString('en-US',z)===n.toLocaleDateString('en-US',z)){return t;}
  return d.toLocaleDateString('en-US',n-d<6*86400000?{weekday:'short',timeZone:z.timeZone}:
    {month:'short',day:'numeric',timeZone:z.timeZone})+' '+t;
}
var checkedAt=0;
function fresh(){var f=document.getElementById('fresh-t'),p=document.getElementById('fresh-p'),
  u='Updated '+when(Number(hub.getAttribute('data-epoch')));
  if(f){f.textContent=checkedAt?'Checked '+when(checkedAt):u;}if(p){p.textContent=u;}}
// a past season's 82 thin bars: a finger (or the mouse, pressed) sliding across picks each game
document.addEventListener('pointermove',function(e){
  if(e.pointerType==='mouse'&&!e.buttons){return;}
  var row=e.target.closest&&e.target.closest('.v2-dense');if(!row){return;}
  var at=document.elementFromPoint(e.clientX,e.clientY),b=at&&at.closest('.v2-bar');
  if(b&&b.parentNode===row&&b.getAttribute('aria-pressed')!=='true'){b.click();}
});
age();fresh();setInterval(function(){age();fresh();},60000);
// WR1: when the hub was last checked, if that is later than when it was built (so nothing had changed)
function checked(){
  var el=document.getElementById('v2-checked');if(!el||!window.fetch){return;}
  fetch('https://api.github.com/repos/nickrolen/newsletter-hub/releases/tags/live-check',{cache:'no-store'})
  .then(function(r){return r.ok?r.json():null;}).then(function(j){
    var ms=j?Date.parse(String(j.body||'').trim()):NaN,on=ms>Number(hub.getAttribute('data-epoch'))&&ms<=Date.now()+60000;
    el.hidden=!on;
    checkedAt=on?ms:0;fresh();
    if(on){el.textContent='Checked '+when(ms)+': nothing new since the update.';}
  }).catch(function(){el.hidden=true;checkedAt=0;fresh();});
}
checked();setInterval(checked,300000);
// R4 (rule A.12): the chosen pill of a scrolling row is never under its right-edge fade
function mid(b){var r=b.parentNode;
  if(r.scrollWidth>r.clientWidth){r.scrollLeft=b.offsetLeft-r.offsetLeft-(r.clientWidth-b.offsetWidth)/2;}}
function pick(seg,key){
  if(!seg.querySelector('button[data-pane="'+key+'"]')){return;}   // BX1: a pane this screen lacks
  var bs=seg.querySelectorAll('button');
  for(var i=0;i<bs.length;i++){var on=bs[i].getAttribute('data-pane')===key;bs[i].setAttribute('aria-selected',String(on));
    if(on){mid(bs[i]);}}
  var root=seg.parentNode,ps=root.querySelectorAll(':scope > [data-pane-of]');
  for(var j=0;j<ps.length;j++){ps[j].hidden=(ps[j].getAttribute('data-pane-of')!==key);}
  wFill();
}
function sortTable(tbl,key){
  var orders=JSON.parse(tbl.getAttribute('data-orders'));
  var dir=(tbl.getAttribute('data-sort')===key)?-Number(tbl.getAttribute('data-dir')):1;
  var w=wOrd(tbl,key,dir<0),o0=w||orders[key];if(!o0){return;}
  var ord=o0.slice();if(dir<0&&!w){ord.reverse();}
  hideTip();
  var bodies=tbl.querySelectorAll('tbody');
  for(var b=0;b<bodies.length;b++){
    var rows={},rs=bodies[b].querySelectorAll('tr[data-i]');
    for(var i=0;i<rs.length;i++){rows[rs[i].getAttribute('data-i')]=rs[i];}
    for(var j=0;j<ord.length;j++){var r=rows[String(ord[j])];if(r){bodies[b].appendChild(r);}}
  }
  tbl.setAttribute('data-sort',key);tbl.setAttribute('data-dir',String(dir));
  if(tbl.hasAttribute('data-pg')){pgShow(tbl,1);}            // HUB-B: a sort goes back to page 1
  var ths=tbl.querySelectorAll('th[data-k]');
  for(var t=0;t<ths.length;t++){
    var on=ths[t].getAttribute('data-k')===key,ar=ths[t].querySelector('.v2-arrow');
    var down=(key==='name')?(dir<0):(dir>0);
    if(on){ths[t].setAttribute('aria-sort',down?'descending':'ascending');ar.textContent=down?' \u25be':' \u25b4';}
    else{ths[t].removeAttribute('aria-sort');ar.textContent='';}
  }
}
function readout(hit){
  var svg=hit.closest('svg'),sel=svg.querySelector('.v2-sel');
  var cy=hit.getAttribute('data-cy');
  if(cy){sel.setAttribute('cx',hit.getAttribute('data-cx'));sel.setAttribute('cy',cy);}
  var ro=document.querySelector('[data-readout="'+svg.getAttribute('data-chart')+'"]');
  ro.children[0].textContent=hit.getAttribute('data-head');ro.children[1].textContent=hit.getAttribute('data-body');
}
function closeTips(except){
  var bs=document.querySelectorAll('.lh-info > button[aria-expanded="true"]');
  for(var i=0;i<bs.length;i++){if(bs[i]!==except){bs[i].setAttribute('aria-expanded','false');
    var pp=document.getElementById(bs[i].getAttribute('aria-controls'));pp.hidden=true;popHome(pp);}}
  var L=hub.querySelectorAll('.v2-pop-out');
  for(var j=0;j<L.length;j++){if(!L[j].v2H||!L[j].v2H.isConnected){hub.removeChild(L[j]);}}
}
function popLift(p){if(p.parentNode!==hub){p.v2H=p.parentNode;hub.appendChild(p);p.classList.add('v2-pop-out');}}
function popHome(p){
  if(!p||p.parentNode!==hub){return;}
  p.classList.remove('v2-pop-out');var h=p.v2H;p.v2H=null;if(h&&h.isConnected){h.appendChild(p);}else{hub.removeChild(p);}
}
// 5c: an open InfoTip popover is placed by the page, inside the screen (Nick's
// phone, 11-20: the left KPI tile's ran off the left edge), and fixed, so no
// scrolling table clips it: below its button, above when there is no room,
// its right edge on the button's as the design has it, then moved in from
// either edge. Layout only.
function placePop(btn,pop){mgrPaint(pop);
  popLift(pop);
  var pad=8,vw=document.documentElement.clientWidth,vh=document.documentElement.clientHeight;
  pop.style.position='fixed';pop.style.right='auto';pop.style.left='0px';pop.style.top='0px';
  var a=btn.getBoundingClientRect(),w=pop.offsetWidth,h=pop.offsetHeight;
  var left=a.right+pad-w,top=a.bottom+4;
  if(top+h>vh-pad){top=a.top-4-h;}
  if(top<pad){top=pad;}
  if(left+w>vw-pad){left=vw-pad-w;}
  if(left<pad){left=pad;}
  pop.style.left=left+'px';pop.style.top=top+'px';
}
function placePops(){
  var bs=document.querySelectorAll('.lh-info > button[aria-expanded="true"]');
  for(var i=0;i<bs.length;i++){placePop(bs[i],document.getElementById(bs[i].getAttribute('aria-controls')));}
}
// THE ONE TOOLTIP (4c2; design/league-hub/components/Tooltip): a small dark
// box with the engine's three strings (data-tip-h / -b / -f). A tap opens it
// (a second tap or a tap elsewhere closes it), keyboard focus opens it, Escape
// closes it. It sits above its anchor (below when there is no room), inside
// the screen, and never over a chart's end labels. Layout only: no number is
// made here.
var TIP=null,tipFor=null,ptrFocus=false;
function tipBox(){
  if(!TIP){TIP=document.createElement('div');TIP.className='lh-tip';TIP.id='v2-tip';
    TIP.setAttribute('role','status');TIP.hidden=true;hub.appendChild(TIP);}
  return TIP;
}
function placeTip(el,box){
  mgrPaint(box);             // the names' bold first: it makes the box wider (names.JS)
  // 5c: measured at the screen's left edge, so its width is its own, not what
  // was left of the screen where the last tip stood (it grew past the edge)
  box.style.left='0px';box.style.top='0px';
  var a=el.getBoundingClientRect(),w=box.offsetWidth,h=box.offsetHeight;
  var vw=document.documentElement.clientWidth,vh=document.documentElement.clientHeight,pad=8;
  var left=a.left+a.width/2-w/2,top=a.top-h-pad;
  if(top<pad){top=a.bottom+pad;}
  if(top+h>vh-pad){top=vh-pad-h;}
  if(left+w>vw-pad){left=vw-pad-w;}
  if(left<pad){left=pad;}
  var svg=el.closest('svg');
  if(svg){
    var labs=svg.querySelectorAll('.lh-c-label');
    for(var i=0;i<labs.length;i++){var r=labs[i].getBoundingClientRect();
      if(left+w>r.left&&left<r.right&&top<r.bottom&&top+h>r.top){left=r.left-pad-w;}}
    if(left<pad){left=pad;var s=svg.getBoundingClientRect();top=s.bottom+pad;}
    // 5c (the sweep, 360 px): an end label past the screen's edge moved the
    // tip right, off the screen: back inside, below the chart
    else if(left+w>vw-pad){left=vw-pad-w;var s2=svg.getBoundingClientRect();top=s2.bottom+pad;}
    if(top+h>vh-pad){top=vh-pad-h;}
    if(top<pad){top=pad;}
  }
  box.style.left=left+'px';box.style.top=top+'px';
}
function showTip(el){
  hideTip();
  var box=tipBox();box.textContent='';
  var hd=document.createElement('b');hd.textContent=el.getAttribute('data-tip-h');box.appendChild(hd);
  var bd=document.createElement('span');bd.textContent=el.getAttribute('data-tip-b');box.appendChild(bd);
  var ft=el.getAttribute('data-tip-f');
  if(ft){var fe=document.createElement('span');fe.textContent=ft;box.appendChild(fe);}
  box.hidden=false;tipFor=el;el.setAttribute('aria-expanded','true');
  placeTip(el,box);
}
function hideTip(){
  if(TIP){TIP.hidden=true;}
  if(tipFor){tipFor.setAttribute('aria-expanded','false');tipFor=null;}
}
document.addEventListener('pointerdown',function(){ptrFocus=true;},true);
document.addEventListener('keydown',function(){ptrFocus=false;},true);
window.addEventListener('scroll',function(){hideTip();placePops();},true);
window.addEventListener('resize',function(){hideTip();placePops();});
// the roster's Detailed chip row: the group of columns shown, kept for the session
function dgroup(key){
  seen['dgroup']=key;
  var ws=document.querySelectorAll('.v2-rtwrap');
  for(var i=0;i<ws.length;i++){ws[i].setAttribute('data-group',key);
    var t=ws[i].querySelector('.v2-rt');if(t){t.setAttribute('data-group',key);}
    var cs=ws[i].querySelectorAll('.v2-dchip');
    for(var j=0;j<cs.length;j++){cs[j].setAttribute('aria-selected',String(cs[j].getAttribute('data-dgroup')===key));}}
  wFill();
}
// player cards (4c1): the NEW card, rendered at build time; inline in
// preview (#v2-cards), published as encrypted files (HUB.cards() gives the
// index, HUB.part a card, HUB.photo a headshot)
var cardsP=null,photos={},shownKey=null;
function cardIndex(){
  if(cardsP){return cardsP;}
  var el=document.getElementById('v2-cards');
  cardsP=(el?Promise.resolve(JSON.parse(el.textContent)):
    ((window.HUB&&window.HUB.cards)?window.HUB.cards():Promise.reject(new Error('no cards')))).then(function(ix){
    if(ix.css&&!document.getElementById('v2-card-css')){             // PC1: the cards' stylesheet, once
      var st=document.createElement('style');st.id='v2-card-css';st.textContent=ix.css;document.head.appendChild(st);}
    return ix;});
  cardsP.catch(function(){cardsP=null;});
  return cardsP;
}
function cardOf(key){
  return cardIndex().then(function(ix){
    var c=ix.cards[key];
    if(!c){throw new Error('no card');}
    if(c.html!==undefined){return c;}
    if(!c.got){c.got=window.HUB.part(c.card).then(function(p){return {html:p.html,photo:c.photo};});
      c.got.catch(function(){c.got=null;});}
    return c.got;});
}
function photoOf(c,key){
  if(!c.photo){return Promise.resolve(null);}
  if(typeof c.photo==='string'){return Promise.resolve(c.photo);}
  if(!photos[key]){photos[key]=window.HUB.photo(c.photo);photos[key].catch(function(){photos[key]=null;});}
  return photos[key];
}
function putPhoto(slot,url){
  if(!slot||!url){return;}
  var img=document.createElement('img');img.alt='';
  img.addEventListener('error',function(){img.remove();});     // never a broken image: the initials stay
  img.src=url;slot.appendChild(img);
}
function cardMessage(body,err){
  if(err&&err.message==='gone'){movedBox();}
  var p=document.createElement('p');p.className='v2-card-load';
  p.textContent=(err&&err.message==='old browser')?'This browser is too old to open player cards.':
    (err&&err.message==='gone')?'The hub has been updated: reload the page to open player cards.':
    'That player card could not be opened.';
  body.textContent='';body.appendChild(p);
}
function showCard(key){
  var body=document.getElementById('card-body');
  var cur=body.querySelector('[data-card-key]');
  if(cur&&cur.getAttribute('data-card-key')===key){return;}
  shownKey=key;
  var wait=document.createElement('p');wait.className='v2-card-load';wait.textContent='Opening the card\u2026';
  body.textContent='';body.appendChild(wait);
  cardOf(key).then(function(c){
    if(shownKey!==key){return;}
    body.innerHTML=c.html;                         // the engine's HTML: every string through clean()
    var seg=body.querySelector('.lh-seg[data-seg]');if(seg&&seen.card){pick(seg,seen.card);}
    photoOf(c,key).then(function(u){putPhoto(body.querySelector('[data-photo-slot]'),u);},function(){});
  },function(err){if(shownKey===key){cardMessage(body,err);}});
}
function openCard(key){location.hash='#/players/'+key;}
// the Players table: search (folded, as the engine folds the keys), filters, sort
var FOLD={'\u00f8':'o','\u0111':'d','\u0142':'l','\u00df':'ss','\u00e6':'ae','\u0153':'oe','\u0131':'i','\u00f0':'d','\u00fe':'th'};
function fq(s){
  s=String(s||'').normalize('NFKD').replace(/[\u0300-\u036f]/g,'').toLowerCase();
  return s.replace(/[\u00f8\u0111\u0142\u00df\u00e6\u0153\u0131\u00f0\u00fe]/g,function(c){return FOLD[c];}).trim();
}
var PF={k:'',pos:'',nba:'',age:'',h:''};
function plFilter(){
  var inp=document.getElementById('pl-search');if(!inp){return;}
  var q=fq(inp.value),trs=document.querySelectorAll('#pl-table tbody tr, [data-pgroup] .v2-pt tbody tr'),any=false;
  for(var i=0;i<trs.length;i++){var t=trs[i],ok=true;
    if(q&&t.getAttribute('data-q').indexOf(q)<0){ok=false;}
    if(PF.k&&t.getAttribute('data-k')!==PF.k){ok=false;}
    if(PF.pos&&(' '+t.getAttribute('data-pos')+' ').indexOf(' '+PF.pos+' ')<0){ok=false;}
    if(PF.nba&&t.getAttribute('data-nba')!==PF.nba){ok=false;}
    if(PF.age&&t.getAttribute('data-age')!==PF.age){ok=false;}
    if(PF.h&&t.getAttribute('data-h')!=='1'){ok=false;}
    t.hidden=!ok;if(ok&&t.closest('#pl-table')){any=true;}}
  document.getElementById('pl-none').hidden=any||!document.getElementById('pl-table');
  wFill();
}
function plSort(key,tbl){
  tbl=tbl||document.getElementById('pl-table');var orders=JSON.parse(tbl.getAttribute('data-porders'));
  var dir=(tbl.getAttribute('data-pcol')===key&&tbl.getAttribute('data-pdir')==='d')?'a':'d';
  var w=wOrd(tbl,key,dir==='a');if(!w&&!orders[key]){return;}
  var ord=w||orders[key][dir],body=tbl.querySelector('tbody'),rows={},rs=body.querySelectorAll('tr[data-i]');
  for(var i=0;i<rs.length;i++){rows[rs[i].getAttribute('data-i')]=rs[i];}
  for(var j=0;j<ord.length;j++){var r=rows[String(ord[j])];if(r){body.appendChild(r);}}
  tbl.setAttribute('data-pcol',key);tbl.setAttribute('data-pdir',dir);
  var ths=tbl.querySelectorAll('th[data-k]');
  for(var t=0;t<ths.length;t++){var on=ths[t].getAttribute('data-k')===key,ar=ths[t].querySelector('.v2-arrow');
    var down=(key==='name')?(dir==='a'):(dir==='d');
    if(on){ths[t].setAttribute('aria-sort',down?'descending':'ascending');ar.textContent=down?' \u25be':' \u25b4';}
    else{ths[t].removeAttribute('aria-sort');ar.textContent='';}}
}
// Compare: the better value in a row is the one whose ENGINE order key is
// larger; a missing key (null) wins nothing, and Age's keys are all null
var CMP=null,cmpA='',cmpWait=null,cmpSeq=0;
function cmpData(){if(!CMP){var e=document.getElementById('v2-cmp');if(e){CMP=JSON.parse(e.textContent);}}return CMP;}
// HUB-C5: published, the pick list and Compare's data ride in lazy parts ([data-cmppick], its
// data-parts in the list's order), opened on Compare's first show and joined as a Players table's
// are: the buttons go where the placeholder was; the data blocks (data-cmp) are read, then lifted
// out. cmpReady(fn): fn at once when the data is in (always, in the preview), else when it lands;
// only the latest call's fn runs (a later Compare screen replaces an earlier one's wait).
function cmpReady(fn){
  var n=++cmpSeq,run=function(){if(n===cmpSeq){fn();}};
  if(cmpData()){run();return;}
  var el=document.querySelector('[data-cmppick]');
  if(!el||!window.HUB||!window.HUB.part){return;}
  if(cmpWait){cmpWait.push(run);return;}
  cmpWait=[run];el.setAttribute('data-loaded','p');
  Promise.all(JSON.parse(el.getAttribute('data-parts')).map(function(r){return window.HUB.part(r);})).then(function(ps){
    var t=document.createElement('template');t.innerHTML=ps.map(function(p){return p.html;}).join('');
    var bs=t.content.querySelectorAll('script[data-cmp]'),D={rows:{}};
    for(var i=0;i<bs.length;i++){var o=JSON.parse(bs[i].textContent);
      if(o.labels){D.labels=o.labels;D.keys=o.keys;}for(var k in o.rows){D.rows[k]=o.rows[k];}bs[i].remove();}
    CMP=D;el.replaceWith(t.content);var w=cmpWait;cmpWait=null;for(var j=0;j<w.length;j++){w[j]();}},
    function(){cmpWait=null;el.setAttribute('data-loaded','1');
      var m='<p class="v2-card-load">This part could not be opened. Reload the page.</p>';el.innerHTML=m;
      var rs=document.getElementById('cmp-rows');if(rs){rs.innerHTML=m;}});
}
function mk(tag,cls,text){var e=document.createElement(tag);if(cls){e.className=cls;}if(text!==undefined){e.textContent=text;}return e;}
function cmpSide(p,key,right){
  var s=mk('div','v2-cmp-side'+(right?' v2-right':''));
  var hs=mk('div','lh-headshot v2-hs v2-hs-cmp');hs.appendChild(mk('span','v2-ini',p.ini));s.appendChild(hs);
  cardOf(key).then(function(c){return photoOf(c,key);}).then(function(u){putPhoto(hs,u);},function(){});
  var nm=mk('a','v2-cmp-name v2-tap',p.name);nm.href='#/players/'+key;s.appendChild(nm);
  var chip=mk('span',p.cls?('lh-chip v2-mini '+p.cls):'lh-chip lh-chip--fa v2-mini');
  if(p.cls){chip.appendChild(mk('span','lh-swatch'));}
  chip.appendChild(document.createTextNode(p.chip));s.appendChild(chip);
  if(p.ovr!=='\u2014'){
    var tile=mk('div','lh-kpi lh-kpi--nested v2-cmp-ovr');tile.appendChild(mk('span','lh-label','OVR'));
    tile.appendChild(mk('span','lh-kpi__value',p.ovr));s.appendChild(tile);      // R4a (rule A.9): the tile, no ring
    if(p.prov){s.appendChild(mk('span','v2-prov','Prov.'));}
  }else{s.appendChild(mk('span','lh-sub',p.fa?'Free agent: no OVR':'No OVR on this run'));}
  if(p.arch){var a=mk('span','v2-chiprow');a.appendChild(mk('span','v2-arch-h',p.arch));
    if(p.arch_preview){a.appendChild(mk('span','v2-preview','Preview'));}s.appendChild(a);}
  return s;
}
function showCompare(a,b){cmpReady(function(){
  var D=cmpData(),A=D.rows[a],B=D.rows[b],hero=document.getElementById('cmp-hero'),rows=document.getElementById('cmp-rows');
  hero.textContent='';rows.textContent='';
  if(!A||!B){rows.appendChild(mk('p','v2-p','One of these players is not in the hub any more.'));return;}
  hero.appendChild(cmpSide(A,a,false));hero.appendChild(cmpSide(B,b,true));
  for(var i=0;i<D.labels.length;i++){
    var x=A.cmp[i],y=B.cmp[i];
    var xw=(x.k!==null&&y.k!==null&&x.k>y.k),yw=(x.k!==null&&y.k!==null&&y.k>x.k);
    var r=mk('div','v2-cmp-row');
    r.appendChild(mk('span','v2-cmp-v'+(xw?' v2-win':''),x.t));
    var lb=mk('button','v2-cmp-lab v2-tap v2-colh',D.labels[i]);lb.type='button';   // 5d1 s.5: its definition
    if(D.keys){lb.setAttribute('data-colh','compare|'+D.keys[i]);lb.setAttribute('aria-haspopup','dialog');
      lb.setAttribute('aria-expanded','false');}
    r.appendChild(lb);
    r.appendChild(mk('span','v2-cmp-v'+(yw?' v2-win':''),y.t));rows.appendChild(r);
  }
});}
function showPick(a){
  cmpA=a;var inp=document.getElementById('cmp-search');inp.value='';
  cmpReady(function(){var A=cmpData().rows[a];document.getElementById('cmp-a-name').textContent=A?A.name:'';
    pickFilter();});
}
function pickFilter(){
  var q=fq(document.getElementById('cmp-search').value),bs=document.querySelectorAll('.v2-pick');
  for(var i=0;i<bs.length;i++){bs[i].hidden=(bs[i].getAttribute('data-pick')===cmpA)||(q!==''&&bs[i].getAttribute('data-q').indexOf(q)<0);}
}
function alertBox(msg){var d=document.createElement('div');d.className='lh-stale';d.setAttribute('role','status');
  d.textContent=msg;hub.insertBefore(d,hub.firstChild);}
// 5b: a lazy screen (a team page, last week's matchup page): published, its
// content is an encrypted part, opened on its first show; then route() runs
// again, so the screen is set up as if it had been there all along. True
// while it is opening.
function lazyScreen(scr){
  var ref=scr.getAttribute('data-screen-part');
  if(!ref||scr.getAttribute('data-loaded')){return false;}
  if(scr.getAttribute('data-loading')){return true;}
  if(!window.HUB||!window.HUB.part){return true;}
  scr.setAttribute('data-loading','1');
  window.HUB.part(JSON.parse(ref)).then(function(p){
    scr.innerHTML=p.html;scr.setAttribute('data-loaded','1');scr.removeAttribute('data-loading');
    if(!scr.hidden){route();}
  },function(err){
    scr.removeAttribute('data-loading');if(err&&err.message==='gone'){movedBox();}
    var e=scr.querySelector('.v2-screen-load');if(e){e.textContent=(err&&err.message==='old browser')?
      'This browser is too old to open this page.':'This page could not be opened. Go back and try again.';}
  });
  return true;
}
// 5b: a team page's full-size picture (its 72 TeamMark): an encrypted part
// opened with the page; the small copy (inline) shows until it arrives, and
// stays if it cannot be opened. Only a base64 image data URI is drawn.
function bigPic(scr){
  var el=scr.querySelector('[data-pic]');
  if(!el||el.getAttribute('data-pic-on')||!window.HUB||!window.HUB.part){return;}
  el.setAttribute('data-pic-on','1');
  window.HUB.part(JSON.parse(el.getAttribute('data-pic'))).then(function(p){
    var u=String((p&&p.pic)||'');
    if(!/^data:image\/(jpeg|png|gif|webp);base64,[A-Za-z0-9+\/=]+$/.test(u)){return;}
    var img=document.createElement('img');img.alt='';img.className='v2-bigpic';
    img.addEventListener('load',function(){el.classList.add('v2-bigpic-on');el.setAttribute('data-pic-on','2');});
    img.addEventListener('error',function(){img.remove();});      // the small copy stays
    img.src=u;el.appendChild(img);
  },function(){el.removeAttribute('data-pic-on');});
}
function movedBox(){
  if(document.getElementById('hub-moved')){return;}
  var d=document.createElement('div');d.className='lh-stale';d.id='hub-moved';d.setAttribute('role','status');
  d.appendChild(document.createTextNode('The hub has been updated: reload the page to open player cards. '));
  var b=document.createElement('button');b.type='button';b.className='lh-btn';b.textContent='Reload';
  b.addEventListener('click',function(){if(window.HUB&&window.HUB.reload){window.HUB.reload();}else{location.reload();}});
  d.appendChild(b);hub.insertBefore(d,hub.firstChild);
}
// 5c: "Forget this phone" asks first, in the page; only its Forget button forgets
function askForget(on){
  var a=document.getElementById('forget-ask');if(!a){return;}
  a.hidden=!on;var f=document.getElementById(on?'forget-no':'forget');if(f){f.focus();}
}
function openFrame(url){document.getElementById('issue-close').lastChild.nodeValue=HERE==='League'?'Archive':HERE;document.getElementById('issue-frame').src=url;document.getElementById('issue-view').hidden=false;}
document.addEventListener('click',function(e){
  var t=e.target.closest('[data-tip-h]');
  if(t){ptrFocus=false;if(tipFor===t){hideTip();}else{showTip(t);}return;}
  hideTip();
  t=e.target.closest('[data-card]');
  if(t){e.preventDefault();e.stopPropagation();openCard(t.getAttribute('data-card'));return;}
  t=e.target.closest('[data-go="search"]');
  if(t){focusSearch=true;if(location.hash==='#/players'){route();}else{location.hash='#/players';}return;}
  t=e.target.closest('[data-back]');
  if(t){if(depth>0){history.back();}else{location.hash=t.getAttribute('data-back');}return;}
  t=e.target.closest('.lh-seg[data-filter] button');
  if(t){var fs=t.closest('.lh-seg'),fb=fs.querySelectorAll('button');
    for(var f=0;f<fb.length;f++){fb[f].setAttribute('aria-selected',String(fb[f]===t));}
    PF.k=t.getAttribute('data-v');plFilter();return;}
  t=e.target.closest('button[data-filter="h"]');
  if(t){var on=t.getAttribute('aria-pressed')!=='true';t.setAttribute('aria-pressed',String(on));PF.h=on?'1':'';plFilter();return;}
  t=e.target.closest('[data-psort]');
  if(t){plSort(t.getAttribute('data-psort'),t.closest('table'));return;}
  t=e.target.closest('[data-pick]');
  if(t){location.hash='#/players/compare/'+cmpA+'/'+t.getAttribute('data-pick');return;}
  t=e.target.closest('.v2-bar');
  if(t){var bb=t.parentNode.querySelectorAll('.v2-bar');for(var q=0;q<bb.length;q++){bb[q].setAttribute('aria-pressed',String(bb[q]===t));}
    var ro=document.querySelector('[data-readout="'+t.parentNode.getAttribute('data-bars')+'"]');if(ro){ro.textContent=t.getAttribute('data-label');}return;}
  t=e.target.closest('.v2-gtile');
  if(t){var gg=t.parentNode.querySelectorAll('.v2-gtile');for(var g=0;g<gg.length;g++){gg[g].setAttribute('aria-pressed',String(gg[g]===t));}
    var gr=document.querySelector('[data-readout="'+t.getAttribute('data-grid')+'"]');if(gr){gr.textContent=t.getAttribute('data-tip');}return;}
  t=e.target.closest('.lh-info > button');
  if(t){var open=t.getAttribute('aria-expanded')==='true';closeTips(t);
    var pp=document.getElementById(t.getAttribute('aria-controls'));
    t.setAttribute('aria-expanded',String(!open));pp.hidden=open;if(!open){placePop(t,pp);}else{popHome(pp);}return;}
  if(!e.target.closest('.lh-info__pop')){closeTips(null);}
  t=e.target.closest('.lh-seg[data-seg] button');
  if(t){var seg=t.closest('.lh-seg');seen[seg.getAttribute('data-seg')]=t.getAttribute('data-pane');pick(seg,t.getAttribute('data-pane'));return;}
  t=e.target.closest('.lh-toggle button');
  if(t){var tg=t.closest('.lh-toggle'),bs=tg.querySelectorAll('button');
    for(var i=0;i<bs.length;i++){bs[i].setAttribute('aria-pressed',String(bs[i]===t));}
    var mode=t.getAttribute('data-mode');seen['detail']=mode;
    var tb=document.querySelectorAll('.v2-rt');for(var j=0;j<tb.length;j++){tb[j].setAttribute('data-mode',mode);}
    var rw=document.querySelectorAll('.v2-rtwrap');for(var w=0;w<rw.length;w++){rw[w].setAttribute('data-mode',mode);
      var ch=rw[w].querySelector('.v2-dchips');if(ch){ch.hidden=(mode!=='detailed');}}
    var tgs=document.querySelectorAll('.lh-toggle button');
    for(var k=0;k<tgs.length;k++){tgs[k].setAttribute('aria-pressed',String(tgs[k].getAttribute('data-mode')===mode));}
    wFill();return;}
  t=e.target.closest('[data-dgroup]');
  if(t){dgroup(t.getAttribute('data-dgroup'));return;}
  t=e.target.closest('[data-sort]');
  if(t){sortTable(t.closest('table'),t.getAttribute('data-sort'));return;}
  t=e.target.closest('.lh-c-hit');
  if(t){readout(t);return;}
  t=e.target.closest('[data-href]');
  if(t){openFrame(t.getAttribute('data-href'));return;}
  t=e.target.closest('[data-issue]');
  if(t){var f=t.getAttribute('data-issue');if(!window.HUB){return;}
    t.disabled=true;
    window.HUB.openIssue(f).then(function(url){t.disabled=false;openFrame(url);},
      function(){t.disabled=false;alertBox('That issue could not be opened.');});return;}
  if(e.target.closest('#issue-close')){document.getElementById('issue-view').hidden=true;
    document.getElementById('issue-frame').removeAttribute('src');return;}
  if(e.target.closest('#forget')){askForget(true);return;}
  if(e.target.closest('#forget-no')){askForget(false);return;}
  if(e.target.closest('#forget-yes')){askForget(false);if(window.HUB){window.HUB.forget();}return;}
});
// keyboard focus on a chart point reads it (its ring marks the focus)
document.addEventListener('focusin',function(e){
  var t=e.target;if(t.classList&&t.classList.contains('lh-c-hit')){readout(t);}
  if(t.getAttribute&&t.getAttribute('data-tip-h')!==null&&!ptrFocus){showTip(t);}
});
document.addEventListener('keydown',function(e){
  if(e.key==='Escape'){closeTips(null);hideTip();var fa=document.getElementById('forget-ask');
    if(fa&&!fa.hidden){askForget(false);}return;}
  var t=e.target;
  if(t.classList&&t.classList.contains('lh-c-hit')&&(e.key==='Enter'||e.key===' ')){e.preventDefault();readout(t);}
});
// scrub: a finger moving over a chart reads the strip under it
document.addEventListener('pointermove',function(e){
  if(e.pointerType==='mouse'&&!e.buttons){return;}
  var el=document.elementFromPoint(e.clientX,e.clientY);
  if(el&&el.classList&&el.classList.contains('lh-c-hit')){readout(el);}
});
// BX1 (Nick, 11-29: "The injury tag shouldn't be so big it blocks out the
// entire player's name"): NAMES OVER CHIPS. A player's name is never cut (the
// CSS lets it wrap); a chip beside it (data-short: its short text) shows its
// full text until it would have to leave the name's line, then its short text
// (the full text in its tooltip), and when even that doesn't fit it moves
// under the name (the row wraps). Layout only: run on every route, after a
// part opens and when the window resizes.
function nameFit(root){
  var cs=(root||document).querySelectorAll('[data-short]');
  for(var i=0;i<cs.length;i++){var c=cs[i];
    if(!c.hasAttribute('data-full')){c.setAttribute('data-full',c.textContent);c.title=c.textContent;}
    c.textContent=c.getAttribute('data-full');}
  for(var j=0;j<cs.length;j++){var c2=cs[j],row=c2.parentNode,nm=row?row.querySelector('[data-nm]'):null;
    if(!nm||!c2.getClientRects().length){continue;}
    if(c2.getBoundingClientRect().top>=nm.getBoundingClientRect().bottom-2){c2.textContent=c2.getAttribute('data-short');}}
}
window.nameFit=nameFit;
window.addEventListener('resize',function(){var s=document.querySelector('.v2-screen:not([hidden])');if(s){nameFit(s);}});
// the check: every player name drawn in full (none ellipsized or clipped by a
// box around it); the tap sweep and the 130% check read it
function namesCut(scr){
  var out=[],els=(scr||document).querySelectorAll('[data-card], .lh-name, [data-nm]');
  for(var i=0;i<els.length;i++){var el=els[i];
    if(el.closest('[hidden]')||!el.getClientRects().length||el.closest('template')){continue;}
    var cs=getComputedStyle(el),cut=el.scrollWidth>el.clientWidth+1&&(cs.overflow!=='visible'||cs.textOverflow==='ellipsis');
    var r=el.getBoundingClientRect(),p=el.parentElement,k=0;
    while(p&&k<5&&!cut){var pc=getComputedStyle(p);
      if(pc.overflowX==='auto'||pc.overflowX==='scroll'){break;}
      if(pc.overflow!=='visible'||pc.overflowX!=='visible'){var pr=p.getBoundingClientRect();
        if(r.right>pr.right+1||r.left<pr.left-1){cut=true;}break;}
      p=p.parentElement;k++;}
    if(cut){var w=el.closest('section[data-section], .lh-card, td, li, .adv');
      out.push((el.textContent||'').trim().slice(0,40)+' ('+(w?(w.getAttribute('data-section')||w.className||w.tagName):'')+')');}}
  return out;
}
window.namesCut=namesCut;
// preview only (#check130 after the route): the page at 130% root size, and
// every clipped text in the roster tables and matchup cards listed on top
function check130(){
  if(location.search.indexOf('check130')<0){return;}
  // every element's text 1.3x (the type is in px, so a root size alone would
  // change nothing): what a phone's larger-text setting does
  var all=document.querySelectorAll('body *'),fs=[];
  for(var a=0;a<all.length;a++){fs.push(parseFloat(getComputedStyle(all[a]).fontSize));}
  for(var b=0;b<all.length;b++){all[b].style.fontSize=(fs[b]*1.3)+'px';}
  setTimeout(function(){
    var els=document.querySelectorAll('.v2-rt td, .v2-rt th, .v2-mcard *, .v2-tcard *, .lh-kpi *, .v2-stile *, .v2-nwcard *, .v2-nxcard *, .v2-hm-best *, .v2-hm-ton *, .v2-hm-ad *, .v2-hm-win *, .v2-me-pick *, .v2-sov td'),bad=[];
    for(var i=0;i<els.length;i++){var x=els[i];
      if(x.offsetParent===null||!x.getClientRects().length||x.closest('[hidden]')){continue;}
      if(x.scrollWidth>x.clientWidth+1||x.scrollHeight>x.clientHeight+1){
        var cs=getComputedStyle(x);if(cs.overflow!=='visible'||cs.textOverflow==='ellipsis'){bad.push((x.className||x.tagName)+': '+x.textContent.slice(0,40));}}
      var box=x.closest('.lh-kpi, .v2-mcard, .v2-tcard, .v2-stile, .v2-nwcard, .v2-nxcard, .v2-hm-best, .v2-hm-ton, .v2-hm-ad, .v2-me-pick');
      if(box&&x.getBoundingClientRect().right>box.getBoundingClientRect().right+1){bad.push((x.className||x.tagName)+' (past its tile): '+x.textContent.slice(0,40));}}
    var nc=namesCut(document.querySelector('.v2-screen:not([hidden])'));        // BX1: names over chips
    for(var n=0;n<nc.length;n++){bad.push('a player name cut: '+nc[n]);}
    var d=document.createElement('div');d.className='v2-check';
    d.textContent='Text-size check at 130%: '+(bad.length?bad.length+' clipped on this screen:\n'+bad.join('\n'):'nothing clipped on this screen.');
    hub.insertBefore(d,hub.firstChild);},300);
}
document.addEventListener('input',function(e){
  if(e.target.id==='pl-search'){plFilter();}else if(e.target.id==='cmp-search'){pickFilter();}
});
document.addEventListener('change',function(e){
  var f=e.target.getAttribute&&e.target.getAttribute('data-filter');
  if(f&&e.target.tagName==='SELECT'){PF[f]=e.target.value;plFilter();}
});
route();check130();
})();
"""
