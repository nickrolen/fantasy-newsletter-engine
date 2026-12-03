"""
12-02 (Nick, from his phone): League tab tidy-ups.
- Power rankings by week: "maybe this should be a dropdown menu where you
  select a week instead of a long list of cards that grows longer each week".
- Champions: the season in progress has no champion yet, so its mark was an
  empty space ("looks weird empty like this"): a grey "?" mark.
"""

import re

import league_state                                    # noqa: F401
from test_hub_v2 import synth_payload, render, tap_violations
import hub_v2_league_fixture as LF
from modules.hub_v2 import league as L, page_league as PL, view


def _league_html(h: str) -> str:
    i = h.index('data-route="league"')
    return h[i:h.index("</main>", i)]


def test_power_rankings_show_one_week_picked_from_a_menu_newest_first():
    h = render()
    sec = h[h.index('data-section="power-history"'):]
    sec = sec[:sec.index("</section>")]
    sel = re.search(r'<select data-pwk[^>]*>(.*?)</select>', sec, re.S)
    assert sel, "a week menu"
    opts = re.findall(r'<option value="(\d+)"( selected)?>([^<]+)</option>', sel.group(1))
    panes = re.findall(r'<div class="v2-lg-wk" data-pwk-of="(\d+)"( hidden)?>', sec)
    assert len(opts) == len(panes) >= 2, (opts, panes)
    assert [o[0] for o in opts] == [p[0] for p in panes]
    assert opts[0][1] == " selected" and not any(o[1] for o in opts[1:])
    assert panes[0][1] == "" and all(p[1] == " hidden" for p in panes[1:])         # one week shown
    nums = [int(re.search(r"\d+", o[2]).group(0)) for o in opts]
    assert nums == sorted(nums, reverse=True)                                       # newest first
    assert ".v2-lg-wk[hidden]{display:none}" in PL.CSS
    assert "[data-pwk]" in PL.JS and "data-pwk-of" in PL.JS
    assert not tap_violations(h)


def test_a_season_with_no_champion_yet_shows_a_grey_question_mark():
    h = render()
    t = h[h.index('<template id="v2-lg-champions">'):]
    t = t[:t.index("</template>")]
    i = t.index("2026-27")
    row = t[t.rindex('<div class="v2-lg-champ">', 0, i):i]
    assert '<span class="lh-mono v2-mono-28 v2-lg-tbd" aria-hidden="true">?</span>' in row
    assert ".v2-lg-tbd{background:var(--surface-sunken);color:var(--ink-3)}" in PL.CSS
