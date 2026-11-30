"""
hub_v2/page_stats.py -- Team > Stats, the renderer (TS2, 11-29;
claude/HANDOFF_TS2_TEAM_STATS_PAGES_2026-11-29.md, the approved mock
claude/TEAM_STATS_MOCK_2026-11-29.md). Prints the parts' strings
(hub_v2/team_stats_parts: every value, rank, league average, bar height and
small line is made there, from modules/team_stats, the one definition); no
arithmetic here (tests pin it, as for the hub's other pages).

THE SHAPE
    Team page: Roster . Schedule . Moves . Keepers . Stats. The Stats tab's
    pane holds one ref: the team's FRAME (frame_html: the six chips, the
    season picker, the team / All teams switch, and the refs of every chip
    part), opened on the tab's first show. Each chip is its own part: one per
    (season, team, chip) (team_chip_html) and one per (season, chip) for All
    teams (all_chip_html), opened when shown. Published, each is an encrypted
    part (publish.stats_files: the frame's ref rides inside the team screen's
    own encrypted part); in the preview, each is a <template> (templates()).
    Nothing reaches the first load.
    Routes: #/teams/<m>/stats[/<chip>][?season=<s>&all=1]. The chip, the
    season and the switch are remembered for the session (TS in the JS);
    a route sets all three (no season: this season; no all: the team).
"""

from __future__ import annotations

import json

from .text import clean, colh_btn

CHIP_LABELS = (("summary", "Summary"), ("scoring", "Scoring"), ("lineups", "Lineups"), ("health", "Health"),
               ("roster", "Roster"), ("luck", "Luck"))
CHIP_KEYS = tuple(k for k, _l in CHIP_LABELS)

# each chip's sections: (title, the stat keys in it); a key no section names
# lands in "More" (none today: tests pin that every row is drawn)
SECTIONS = {
    "scoring": (("Totals", ("points_for", "points_against", "avg_week", "median_week", "best_week",
                            "worst_week", "consistency")),
                ("Volume vs quality", ("starter_points", "points_per_start", "more_starts", "better_starts")),
                ("Against expectations", ("vs_projection", "top_heavy"))),
    "lineups": (("Starts", ("starts", "start_rate", "seats_filled")),
                ("Lineup mistakes", ("blunders", "blunder_points", "dead_starts", "potential_gain",
                                     "lineup_cost_losses")),
                ("The bench", ("bench_games", "overflow", "bench_points"))),
    "health": (("What absences cost", ("points_lost", "starts_lost")),
               ("How banged up", ("missed_games", "il_games", "games_out", "out_rate")),
               ("IL slots", ("il_slot_days", "il_slot_share"))),
    "roster": (("How the points arrived", ("share_keepers", "share_draft", "share_pickups", "share_trades")),
               ("Moves", ("pickups", "points_per_pickup", "pickups_stuck", "players_used", "players_rostered")),
               ("Today's roster", ("avg_age", "team_ovr")),
               ("Honours", ("potw_wins",))),
    "luck": (("Your record, four ways", ("record", "all_play", "median_record", "all_play_wins", "luck")),
             ("Who you played", ("points_against", "opp_vs_avg", "schedule_strength", "close_record")),
             ("Against the line", ("ats_record", "line_wins", "vs_closing")),
             ("Drama", ("time_ahead",))),
}

TAP_CLASSES = ("v2-ts-tile", "v2-ts-lab", "v2-ts-swb")

CSS = """
.v2-ts{display:flex;flex-direction:column;gap:var(--space-10)}
.lh-seg[data-seg="team"]{grid-auto-columns:auto}
.lh-seg[data-seg="team"] button{padding:0 var(--space-4);white-space:nowrap}
.v2-ts-load{padding:var(--space-16);color:var(--ink-2);font-size:var(--type-body-size)}
.v2-ts-chip{display:flex;flex-direction:column;gap:var(--space-10)}
.v2-ts-chips{display:flex;gap:var(--space-6);overflow-x:auto;padding-bottom:var(--space-2);scrollbar-width:none}
.v2-ts-chips::-webkit-scrollbar{display:none}
.v2-ts-chips .v2-fchip{flex:none}
.v2-ts-bar{display:flex;flex-wrap:wrap;justify-content:space-between;align-items:center;gap:var(--space-8)}
.v2-ts-sw{display:inline-flex;border:var(--hairline) solid var(--line);border-radius:var(--radius-pill);overflow:hidden;background:var(--surface)}
.v2-ts-swb{all:unset;cursor:pointer;min-height:var(--tap-min);padding:0 var(--space-12);font-size:var(--type-meta-size);font-weight:700;color:var(--ink-2);display:inline-flex;align-items:center;max-width:9em;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
.v2-ts-swb[aria-pressed="true"]{background:var(--dark);color:var(--ink-on-dark)}
.v2-ts-body{display:flex;flex-direction:column;gap:var(--space-10);min-height:var(--tap-min)}
.v2-ts-tiles{display:grid;grid-template-columns:minmax(0,1fr) minmax(0,1fr);gap:var(--space-8)}
.v2-ts-tile{text-decoration:none;color:var(--ink);min-height:var(--tap-min)}
.v2-ts-tile .lh-kpi__value{font-size:var(--type-display-row-size)}
.v2-ts-tile .lh-kpi__ctx{line-height:1.35}
.v2-ts-rk{display:inline-block;font-size:var(--type-label-size);font-weight:800;padding:var(--hairline) var(--space-6);border-radius:var(--radius-pill);background:var(--surface-sunken);color:var(--ink-2);margin-left:var(--space-4);white-space:nowrap;letter-spacing:0;text-transform:none}
.v2-ts-rk--top{background:var(--grade-a-tint);color:var(--grade-a)}
.v2-ts-rk--bot{background:var(--status-out-tint);color:var(--status-out)}
.v2-ts-row{display:grid;grid-template-columns:minmax(0,1fr) auto auto;gap:var(--space-8);align-items:baseline;padding:var(--space-6) 0;border-top:var(--hairline) solid var(--line-soft);font-size:var(--type-body-size)}
.v2-ts-row:first-of-type{border-top:0}
.v2-ts-n{min-width:0;color:var(--ink-2)}
.v2-ts-n em{display:block;font-style:normal;font-size:var(--type-small-size);color:var(--ink-3);margin-top:var(--hairline)}
.v2-ts-x{font-weight:800;text-align:right;white-space:nowrap}
.v2-ts-none{color:var(--ink-3)}
.v2-ts-a{font-size:var(--type-small-size);color:var(--ink-3);text-align:right;min-width:4.6em;white-space:nowrap}
.v2-ts-n .lh-info{display:inline-flex;vertical-align:middle}
.v2-ts-bars>button.v2-bar{position:relative}
.v2-ts-bars .v2-ts-partial>span:first-child{opacity:.5}
.v2-ts-avgmark{position:absolute;left:0;right:0;height:0;border-top:var(--space-2) solid var(--ink-strong);pointer-events:none}
.v2-ts-split{display:flex;height:var(--space-10);border-radius:var(--radius-pill);overflow:hidden;margin:var(--space-6) 0 var(--space-4);background:var(--track)}
.v2-ts-split i{display:block}
.v2-ts-split .v2-ts-s1{background:var(--status-out)}
.v2-ts-split .v2-ts-s2{background:var(--axis-strong)}
.v2-ts-mini{display:flex;gap:var(--space-8);align-items:baseline;padding:var(--space-6) 0;border-top:var(--hairline) solid var(--line-soft);font-size:var(--type-body-size)}
.v2-ts-mini:first-of-type{border-top:0}
.v2-ts-nm{flex:1;min-width:0}
.v2-ts-nm em{display:block;font-style:normal;font-size:var(--type-small-size);color:var(--ink-3)}
.v2-ts-q{font-weight:800;text-align:right;white-space:nowrap}
.v2-ts-tbl{width:100%;border-collapse:collapse;font-size:var(--type-meta-size)}
.v2-ts-tbl th{font-size:var(--type-small-size);color:var(--ink-3);font-weight:700;text-align:right;padding:var(--space-6) var(--space-4);border-bottom:var(--hairline) solid var(--line);white-space:nowrap}
.v2-ts-tbl td{text-align:right;padding:var(--space-6) var(--space-4);border-bottom:var(--hairline) solid var(--line-soft);white-space:nowrap}
.v2-ts-tbl th:first-child,.v2-ts-tbl td:first-child{text-align:left;white-space:normal}
.v2-ts-tbl td b{font-weight:800;color:var(--ink-strong)}
.v2-ts-tbl td.v2-ts-why{text-align:left;color:var(--ink-3);font-size:var(--type-small-size);white-space:normal}
.v2-ts-tbl .lh-swatch{margin-right:var(--space-2)}
.v2-ts-lab{all:unset;cursor:pointer;color:var(--ink-2);min-height:var(--tap-min);display:inline-flex;align-items:center;text-decoration:underline dotted var(--axis-strong);text-underline-offset:.2em}
.v2-ts-notes summary{cursor:pointer;min-height:var(--tap-min);display:flex;align-items:center;font-size:var(--type-meta-size);font-weight:700;color:var(--ink-2)}
"""


def _rk(rank, tone: str) -> str:
    if not rank:
        return ""
    return f'<span class="v2-ts-rk{" v2-ts-rk--" + tone if tone else ""}">{clean(rank)}</span>'


def _info(ids, key: str) -> str:
    from . import page
    return page._info(ids, key)


def _row(r: dict, ids, sub: str = "") -> str:
    """One stat: its name and InfoTip (and its small line, or why the season
    can't support it), the value, its rank of 4 and the league average."""
    why = r.get("why_not")
    em = why or sub or r.get("sub") or ""
    val = (f'<span class="v2-ts-x v2-ts-none">&mdash;</span>' if why else
           f'<span class="v2-ts-x">{clean(r["value"])}</span>')
    side = "" if why else (_rk(r["rank"], r.get("tone", "")) + (f'<br>avg {clean(r["avg"])}' if r["avg"] else ""))
    return (f'<div class="v2-ts-row" data-ts-key="{clean(r["key"])}"><span class="v2-ts-n">{clean(r["label"])}'
            f'{_info(ids, r["tip"])}' + (f"<em>{clean(em)}</em>" if em else "") + f"</span>{val}"
            f'<span class="v2-ts-a">{side}</span></div>')


def _card(title: str, body: str, meta: str = "") -> str:
    return (f'<section class="lh-card v2-gap8"><div class="lh-sechead"><h2 class="lh-eyebrow">{clean(title)}</h2>'
            + (f'<span class="lh-meta">{clean(meta)}</span>' if meta else "") + f"</div>{body}</section>")


def _notes(part: dict) -> str:
    if not part["notes"]:
        return ""
    return ('<details class="v2-ts-notes lh-card"><summary>About these numbers</summary>'
            + "".join(f'<p class="lh-sub">{clean(n)}</p>' for n in part["notes"]) + "</details>")


def _sections(chip: str, rows: list, ids) -> str:
    by = {r["key"]: r for r in rows}
    used, out = set(), []
    for title, keys in SECTIONS[chip]:
        rs = [by[k] for k in keys if k in by]
        if rs:
            used |= {r["key"] for r in rs}
            out.append(_card(title, "".join(_row(r, ids) for r in rs)))
    rest = [r for r in rows if r["key"] not in used]
    if rest:
        out.append(_card("More", "".join(_row(r, ids) for r in rest)))
    return "".join(out)


def _mini(name: str, sub: str, q: str) -> str:
    return (f'<div class="v2-ts-mini"><span class="v2-ts-nm">{clean(name)}' + (f"<em>{clean(sub)}</em>" if sub else "")
            + f'</span><span class="v2-ts-q">{clean(q)}</span></div>')


# ---------------------------------------------------------------- one team's chip

class _PIds:
    """Element ids inside one part (an InfoTip's popover, the bars' readout):
    prefixed by the part's own key, so two parts open on the page never share
    one, and a part's HTML doesn't change when another part is added."""
    def __init__(self, prefix: str):
        self.prefix, self.n = prefix, 0

    def next(self, p: str) -> str:
        self.n += 1
        return f"{self.prefix}{p}{self.n}"


def _idp(pid: str) -> str:
    import hashlib
    return "ts" + hashlib.sha256(pid.encode("utf-8")).hexdigest()[:8] + "-"


def team_chip_html(part: dict, chip: str, team: dict, idp: str) -> str:
    """One team's chip for one season (a part)."""
    ids = _PIds(idp)
    rows = part["chips"][chip]
    d = part["detail"]
    o = [f'<div class="v2-ts-chip" data-ts-chip="{clean(chip)}">']
    if chip == "summary":
        o.append(_summary(part, team, ids))
    elif chip == "scoring":
        o.append(_sections(chip, rows, ids))
        sc = d["scoring"]
        o.append(_card("By position", _table((("group", "Group"), ("points", "Points"), ("starts", "Starts"),
                                              ("per_start", "Per start"), ("share", "Share")),
                                             [(x["group"], x["points"], x["starts"], x["per_start"], x["share"])
                                              for x in sc["positions"]]),
                       "starters' points"))
        if sc["categories"] is None:
            o.append(_card("By category", f'<p class="v2-p">{clean(sc["categories_why_not"] or "")}</p>'))
        else:
            o.append(_card("By category", _table((("cat", "Category"), ("points", "Points"), ("share", "Share")),
                                                 [(x["cat"], x["points"], x["share"]) for x in sc["categories"]]),
                           "starts played"))
        o.append(_card("By day of the week", _table((("day", "Day"), ("day_avg", "Average points")),
                                                    [(x["day"], x["points"]) for x in sc["by_weekday"]])))
    elif chip == "lineups":
        o.append(_sections(chip, rows, ids))
        sp = d["lineups"]["split"]
        if sp:
            o.append(_card("Bench games, split",
                           f'<div class="v2-ts-split" role="img" aria-label="{clean(sp["bench"])} bench games: '
                           f'{clean(sp["blunders"])} blunders, {clean(sp["overflow"])} overflow">'
                           f'<i class="v2-ts-s1" style="width:{clean(sp["w_blunders"])}"></i>'
                           f'<i class="v2-ts-s2" style="width:{clean(sp["w_overflow"])}"></i></div>'
                           f'<span class="lh-sub">{clean(sp["blunders"])} blunders (a seat was open) + '
                           f'{clean(sp["overflow"])} overflow (no seat without benching a starter who played) = '
                           f'{clean(sp["bench"])} bench games.</span>'))
        lc = d["lineups"]["lineup_cost_losses"]
        o.append(_card("Lineup-cost losses", "".join(_mini(f"Week {x['week']}", f"lost by {x['lost_by']}",
                                                           f"{x['potential']} possible") for x in lc)
                       if lc else '<p class="v2-p">No week lost by less than the lineup could have added.</p>'))
    elif chip == "health":
        o.append(_sections(chip, rows, ids))
        h = d["health"]
        who = h["who_it_cost"]
        o.append(_card("Who it cost", "".join(
            _mini(x["player"], f"Starts lost {x['starts_lost']} · missed {x['missed']}"
                  + (f" · IL games {x['il_games']}" if x["il_games"] != "0" else ""),
                  (("−" + x["points"]) if x["points"] not in ("0.0", "") else "0"))
            for x in who) if who else '<p class="v2-p">Nobody missed a game.</p>', "points lost, most first"))
        la = h["longest_absence"]
        if la:
            o.append(_card("Longest absence", _mini(la["player"], f"{la['from']} to {la['to']}",
                                                     f"{la['games']} games")))
        o.append('<p class="lh-sub">Points lost: what the missed games would have added to the day\'s best lineup. '
                 'Missed games count every game a player sat (hurt, resting or otherwise out): how banged up the '
                 'roster was, not what it cost. IL games are games by players in IL slots.</p>')
    elif chip == "roster":
        o.append(_sections(chip, rows, ids))
        r = d["roster"]
        o.append(_card("Top contributors", "".join(_mini(x["player"], "", x["points"]) for x in r["top_points"])
                       or '<p class="v2-p">No points yet.</p>', "starters' points"))
        o.append(_card("Most starts", "".join(_mini(x["player"], "", x["starts"]) for x in r["most_starts"])
                       or '<p class="v2-p">No starts yet.</p>'))
        bg = r["best_game"]
        if bg:
            o.append(_card("Best single game", _mini(bg["player"], bg["date"], bg["points"])))
    elif chip == "luck":
        o.append(_sections(chip, rows, ids))
        lk = d["luck"]
        ln = lk["lines"]
        if ln is None:
            o.append(_card("Upsets and drama", f'<p class="v2-p">{clean(lk["lines_why_not"] or "")}</p>'))
        else:
            def ev(k, title, what):
                v = ln.get(k)
                if not v:
                    return _mini(title, "none yet", "—")
                return _mini(title, f"week {v['week']} · {what} {v.get('opp') or v.get('when') or ''}".strip(),
                             v["win_pct"])
            body = (ev("upset_won", "Biggest upset won", "vs") + ev("upset_lost", "Biggest upset lost", "vs"))
            body2 = (ev("comeback", "Biggest comeback (lowest win chance, won)", "at")
                     + ev("collapse", "Biggest collapse (highest win chance, lost)", "at")
                     if not lk["drama_why_not"] else f'<p class="v2-p">{clean(lk["drama_why_not"])}</p>')
            o.append(_card("Upsets", body, "the closing win chance"))
            o.append(_card("Comebacks and collapses", body2, "from every run's win %"))
        op = lk["opponents"]
        if op:
            o.append(_card("Week by week", "".join(_mini(f"Week {x['week']} vs {x['opp']}", f"{x['vs_avg']} vs "
                                                         "their average", x["score"]) for x in op),
                           "what they scored against you"))
    else:
        raise ValueError(f"no Stats chip {chip!r}")
    o.append(_notes(part))
    o.append("</div>")
    return "".join(o)


def _summary(part: dict, team: dict, ids) -> str:
    from . import page
    tiles = part["chips"]["summary"]
    q = "" if part["current"] else f"?season={part['season']}"
    o = ['<div class="lh-kpis v2-ts-tiles">']
    for t in tiles:
        head = f'<span class="lh-label">{clean(t["label"])}{_rk(t["rank"], t.get("tone", ""))}</span>'
        val = (f'<span class="lh-kpi__value v2-ts-none">&mdash;</span>' if t["why_not"] else
               f'<span class="lh-kpi__value">{clean(t["value"])}</span>')
        sub = t["why_not"] or t.get("sub") or ""
        spark = (page._spark(t["spark"], t.get("spark_aria") or "Title odds by week")
                 if (t.get("spark") and not t["why_not"]) else "")
        inner = head + val + (f'<span class="lh-kpi__ctx">{clean(sub)}</span>' if sub else "") + spark
        if t.get("chip"):
            href = f"#/teams/{team['manager']}/stats/{t['chip']}{q}"
            o.append(f'<a class="lh-kpi v2-ts-tile {team["cls"]}" href="{clean(href)}" '
                     f'aria-label="{clean(t["label"])}: {clean(t["value"] or "none")}. Opens {clean(t["chip"])}.">'
                     f"{inner}</a>")
        elif t["key"] == "title_odds" and not t["why_not"] and team.get("odds_href"):
            o.append(f'<a class="lh-kpi v2-ts-tile {team["cls"]}" href="{team["odds_href"]}" '
                     f'aria-label="{clean(t["label"])} {clean(t["value"])}, on the chart">{inner}</a>')
        else:
            o.append(f'<div class="lh-kpi v2-ts-tile {team["cls"]}">{inner}</div>')
    o.append("</div>")
    b = part["bars"]
    if b["bars"]:
        cid = ids.next("tsbars")
        bars = []
        for x in b["bars"]:
            mark = (f'<span class="v2-ts-avgmark" style="bottom:{clean(x["avg_h"])}"></span>' if x["avg_h"] else "")
            bars.append(f'<button type="button" class="v2-bar{" v2-ts-partial" if x["partial"] else ""}" '
                        f'aria-pressed="false" aria-label="{clean(x["label"])}" data-label="{clean(x["label"])}">'
                        f'<span style="height:{clean(x["h"])}"></span>{mark}</button>')
        o.append(_card("Points by week",
                       f'<div class="lh-bars v2-bars v2-ts-bars {team["cls"]}" role="group" '
                       f'aria-label="{clean(b["aria"])}" data-bars="{cid}">' + "".join(bars) + "</div>"
                       + '<div class="v2-axis">' + "".join(f"<span>{clean(t)}</span>" for t in b["axis"]) + "</div>"
                       + f'<div class="lh-readout" aria-live="polite" data-readout="{cid}">Tap a bar for the week: '
                       "points, starts, the result.</div>"
                       + (f'<span class="lh-sub">{clean(b["partial_note"])}</span>' if b["partial_note"] else ""),
                       "the mark is the league average"))
    o.append('<p class="lh-sub">Every tile opens its chip. Rank is of 4; ties share a rank (T-2nd).</p>')
    return "".join(o)


def _table(heads: tuple, rows: list) -> str:
    """heads: ((column key, label)): each header opens its definition
    (infotips.COLUMNS["tstats"])."""
    return ('<table class="v2-ts-tbl"><thead><tr>' + "".join(f'<th>{colh_btn("tstats", k, clean(h))}</th>'
                                                             for k, h in heads)
            + "</tr></thead><tbody>" + "".join("<tr>" + "".join(f"<td>{clean(c)}</td>" for c in r) + "</tr>"
                                              for r in rows) + "</tbody></table>")


# ---------------------------------------------------------------- All teams

def all_chip_html(part: dict, teams: dict) -> str:
    """One season's chip with All teams on: a column per team, the leader
    bold (the part's lead: rank 1 by the stat's own direction); a row's name
    opens its definition (the one tooltip)."""
    from . import page
    from .infotips import tip
    ms = part["teams"]
    o = [f'<div class="v2-ts-chip" data-ts-chip="{clean(part["chip"])}" data-ts-all="1"><section class="lh-card">'
         f'<div class="v2-scroll"><table class="v2-ts-tbl"><thead><tr><th>{colh_btn("tstats", "stat", "Stat")}</th>']
    for m in ms:
        t = teams.get(m)
        o.append(f'<th class="{t["cls"]}">{colh_btn("tstats", "team", "<span class=" + chr(34) + "lh-swatch" + chr(34) + "></span>" + clean(m))}</th>'
                 if t else f'<th>{colh_btn("tstats", "team", clean(m))}</th>')
    o.append("</tr></thead><tbody>")
    for r in part["rows"]:
        h, b = tip(r["tip"])
        lab = (f'<button type="button" class="v2-ts-lab"{page._tip_attrs({"h": h, "b": b})}>'
               f'{clean(r["label"])}</button>')
        if r["why_not"]:
            o.append(f'<tr data-ts-key="{clean(r["key"])}"><td>{lab}</td>'
                     f'<td class="v2-ts-why" colspan="{len(ms)}">{clean(r["why_not"])}</td></tr>')
            continue
        cells = "".join(f"<td>{'<b>' + clean(v) + '</b>' if i in r['lead'] else clean(v)}</td>"
                        for i, v in enumerate(r["values"]))
        o.append(f'<tr data-ts-key="{clean(r["key"])}"><td>{lab}</td>{cells}</tr>')
    o.append('</tbody></table></div><p class="lh-sub v2-pad">The leader in each row is bold, by the stat\'s own '
             "direction (fewest for points lost, blunders, out rate). Tap a row's name for what it means.</p>"
             f'<p class="lh-sub v2-pad">{clean(part["status"])}.</p></section></div>')
    return "".join(o)


# ---------------------------------------------------------------- the frame and the pane

def frame_html(m: str, team: dict, meta: dict, ref_of) -> str:
    """The Stats tab's frame for one team: the chips, the season picker
    (every season the logs allow, newest first: 2017-18 on), the team / All
    teams switch, and the refs of every chip part (ref_of(part id): a part's
    {"file", "key"} published, its template's id in the preview)."""
    seasons = meta["seasons"]
    refs = {}
    for s in seasons:
        for c in CHIP_KEYS:
            refs[f"{s}|{c}"] = ref_of(f"teams:{s}|{m}|{c}")
            refs[f"all|{s}|{c}"] = ref_of(f"all:{s}|{c}")
    o = [f'<div class="v2-ts-chips" role="group" aria-label="Stats">']
    for i, (k, lab) in enumerate(CHIP_LABELS):
        o.append(f'<button type="button" class="v2-fchip" data-tschip="{k}" aria-pressed="{"true" if i == 0 else "false"}">'
                 f"{clean(lab)}</button>")
    o.append('</div><div class="v2-ts-bar"><label class="v2-fchip v2-spick">Season<select data-ts-season '
             'aria-label="Stats season">')
    for s in seasons:
        o.append(f'<option value="{clean(s)}"{" selected" if s == meta["current"] else ""}>{clean(s)}</option>')
    o.append('</select></label><span class="v2-ts-sw" role="group" aria-label="Show">'
             f'<button type="button" class="v2-ts-swb" data-tsall="0" aria-pressed="true">{clean(team["team"])}</button>'
             '<button type="button" class="v2-ts-swb" data-tsall="1" aria-pressed="false">All teams</button></span></div>')
    o.append(f"<div class=\"v2-ts-body\" data-ts-refs='{clean(json.dumps(refs, separators=(',', ':')))}'>"
             '<p class="v2-ts-load">Opening&hellip;</p></div>'
             '<p class="lh-sub">Seasons before 2017-18 have standings only (no logs), so they aren\'t here.</p>')
    return "".join(o)


def pane(tp: dict, mode: str) -> str:
    """The team page's Stats pane: the frame's ref (published) or template
    id (preview), opened on the tab's first show; or why there are no
    stats on this run."""
    st = tp.get("stats") or {}
    if st.get("error") or not st.get("seasons"):
        msg = (f"The team stats couldn't update on this run: {st['error']}" if st.get("error") else
               "The team stats aren't in this build.")
        return f'<div class="v2-pane" data-pane-of="stats" hidden><section class="lh-card"><p class="v2-p">{clean(msg)}' \
               "</p></section></div>"
    ref = tp.get("stats_ref") if mode == "publish" else f"v2-ts-f-{tp['m']}"
    if ref is None:
        return ('<div class="v2-pane" data-pane-of="stats" hidden><section class="lh-card"><p class="v2-p">'
                "The team stats' files weren't built with this page.</p></section></div>")
    return (f'<div class="v2-pane" data-pane-of="stats" hidden><div class="v2-ts" '
            f"data-ts=\"{clean(tp['m'])}\" data-ts-ref='{clean(json.dumps(ref, separators=(',', ':')))}'>"
            '<p class="v2-ts-load">Opening the stats&hellip;</p></div></div>')


def parts_html(vm: dict) -> dict:
    """{part id: its HTML} for every chip part ("teams:<season>|<m>|<chip>",
    "all:<season>|<chip>"), from the payload's parts (vm["tstats"])."""
    tsd = vm.get("tstats") or {}
    teams = {t["manager"]: t for t in vm["teams"]}
    out = {}
    for pid, part in ((tsd.get("parts") or {}).get("teams") or {}).items():
        team = teams.get(part["manager"])
        if team is None:                          # a past season's manager no longer in the league
            team = {"manager": part["manager"], "cls": "", "team": part["manager"], "mono": part["manager"][:1],
                    "slot": "", "odds_href": ""}
        for c in CHIP_KEYS:
            out[f"teams:{pid}|{c}"] = team_chip_html(part, c, team, _idp(f"{pid}|{c}"))
    for pid, part in ((tsd.get("parts") or {}).get("all") or {}).items():
        out[f"all:{pid}"] = all_chip_html(part, teams)
    return out


def templates(vm: dict) -> str:
    """The preview's Stats: each frame and each chip part in a <template>
    (plaintext, this machine only; the published page never carries them)."""
    tsd = vm.get("tstats") or {}
    if tsd.get("error") or not tsd.get("seasons"):
        return ""
    parts = parts_html(vm)
    tid = {pid: f"v2-ts-p{i}" for i, pid in enumerate(parts)}
    out = [f'<template id="{tid[pid]}">{h}</template>' for pid, h in parts.items()]
    for tp in vm["team_pages"]:
        out.append(f'<template id="v2-ts-f-{clean(tp["m"])}">'
                   + frame_html(tp["m"], tp["team"], tsd, lambda pid: tid.get(pid)) + "</template>")
    return "".join(out)


JS = r"""
// TS2: Team > Stats. The frame (chips, season, switch, the parts' refs) is a
// part opened on the tab's first show; each chip is a part opened when shown
// (published: HUB.part; the preview: a template element). The chip, the season and
// the switch are remembered for the session; #/teams/<m>/stats[/<chip>]
// [?season=<s>&all=1] sets all three. Nothing computed.
var TS={chip:'summary',all:false,season:''};
var TS_CHIPS=['summary','scoring','lineups','health','roster','luck'];
function tsOpen(ref){
  if(typeof ref==='string'){var t=document.getElementById(ref);
    return t?Promise.resolve({html:t.innerHTML}):Promise.reject(new Error('missing'));}
  if(!ref||!window.HUB||!window.HUB.part){return Promise.reject(new Error('missing'));}
  return window.HUB.part(ref);
}
function tsFail(el,err){if(err&&err.message==='gone'){movedBox();}
  var p=document.createElement('p');p.className='v2-ts-load';
  p.textContent=(err&&err.message==='old browser')?'This browser is too old to open the stats.':
    'The stats could not be opened. Go back and try again.';el.textContent='';el.appendChild(p);}
function tsFrame(root){
  if(root.getAttribute('data-loaded')){return Promise.resolve();}
  if(root._f){return root._f;}
  root._f=tsOpen(JSON.parse(root.getAttribute('data-ts-ref'))).then(function(p){
    root.innerHTML=p.html;root.setAttribute('data-loaded','1');},
    function(err){root._f=null;tsFail(root,err);throw err;});
  return root._f;
}
function tsSeason(root){
  var sel=root.querySelector('[data-ts-season]');if(!sel){return '';}
  var def='';for(var d=0;d<sel.options.length;d++){if(sel.options[d].defaultSelected){def=sel.options[d].value;}}
  var ok=false;for(var i=0;i<sel.options.length;i++){if(sel.options[i].value===TS.season){ok=true;}}
  var s=ok?TS.season:def;sel.value=s;return s;
}
function tsShow(root){
  var body=root.querySelector('.v2-ts-body');if(!body){return;}
  var refs=JSON.parse(body.getAttribute('data-ts-refs'));
  var s=tsSeason(root);
  var cs=root.querySelectorAll('[data-tschip]');
  for(var i=0;i<cs.length;i++){cs[i].setAttribute('aria-pressed',String(cs[i].getAttribute('data-tschip')===TS.chip));}
  var sw=root.querySelectorAll('[data-tsall]');
  for(var j=0;j<sw.length;j++){sw[j].setAttribute('aria-pressed',String((sw[j].getAttribute('data-tsall')==='1')===TS.all));}
  var key=(TS.all?'all|':'')+s+'|'+TS.chip;
  if(body.getAttribute('data-k')===key){return;}
  body.setAttribute('data-k',key);
  var w=document.createElement('p');w.className='v2-ts-load';w.textContent='Opening…';body.textContent='';body.appendChild(w);
  tsOpen(refs[key]).then(function(p){if(body.getAttribute('data-k')===key){body.innerHTML=p.html;}},
    function(err){if(body.getAttribute('data-k')===key){body.removeAttribute('data-k');tsFail(body,err);}});
}
function tsHash(root){
  var m=root.getAttribute('data-ts'),sel=root.querySelector('[data-ts-season]'),def='';
  if(sel){for(var d=0;d<sel.options.length;d++){if(sel.options[d].defaultSelected){def=sel.options[d].value;}}}
  var q=[];var s=sel?sel.value:'';if(s&&s!==def){q.push('season='+encodeURIComponent(s));}if(TS.all){q.push('all=1');}
  var h='#/teams/'+encodeURIComponent(m)+'/stats'+(TS.chip!=='summary'?'/'+TS.chip:'')+(q.length?'?'+q.join('&'):'');
  try{history.replaceState(null,'',h);}catch(e){}
}
function tsGo(root,hash){tsFrame(root).then(function(){tsShow(root);if(hash){tsHash(root);}},function(){});}
// route(): parts = the route's parts when it is #/teams/<m>/stats..., else null
window.tsRoute=function(scr,parts,q){
  var root=scr.querySelector('.v2-ts');if(!root){return;}
  if(parts){var c=parts[3]||'summary';TS.chip=(TS_CHIPS.indexOf(c)>=0)?c:'summary';
    TS.season=(q&&q.season)||'';TS.all=!!(q&&q.all==='1');}
  if(!root.closest('[hidden]')){tsGo(root,false);}
};
document.addEventListener('click',function(e){
  if(!e.target.closest){return;}
  var t=e.target.closest('.lh-seg[data-seg="team"] button[data-pane]');
  if(t){var scr=t.closest('.v2-screen');if(!scr){return;}
    var root=scr.querySelector('.v2-ts'),m=scr.getAttribute('data-route').replace(/^teams\//,'');
    if(t.getAttribute('data-pane')==='stats'){if(root){setTimeout(function(){tsGo(root,true);},0);}}
    else if(/\/stats(\/|\?|$)/.test(location.hash)){try{history.replaceState(null,'','#/teams/'+m);}catch(x){}}
    return;}
  t=e.target.closest('[data-tschip]');
  if(t){var r1=t.closest('.v2-ts');TS.chip=t.getAttribute('data-tschip');tsShow(r1);tsHash(r1);return;}
  t=e.target.closest('[data-tsall]');
  if(t){var r2=t.closest('.v2-ts');TS.all=t.getAttribute('data-tsall')==='1';tsShow(r2);tsHash(r2);return;}
});
document.addEventListener('change',function(e){
  var t=e.target;
  if(t.matches&&t.matches('[data-ts-season]')){var r=t.closest('.v2-ts');TS.season=t.value;tsShow(r);tsHash(r);}
});
"""
