"""
gm_snapshot.py -- the league as the hub's GM chat sees it: one compact JSON
document built after each run and pushed to the GM Worker
(claude/HUB_GM_CHAT_DESIGN_2026-12-01.md s.4; deploy/gm-worker/).

    build(ctx) -> dict              PURE on a gm_context.Context: every part below
    build_live(base) -> dict        the files -> build
    push(snapshot, url, token)      POST it to the Worker's /snapshot (stdlib only)

READ-ONLY. Every number comes from the module that defines it; nothing is
recounted here:
  teams          gm_scout.scout for every manager (record, odds and trend,
                 roster, adds and pending claims, the next 3 weeks' grid,
                 Team > Stats lines, his Advice, his trades), plus each Advice
                 goal's top options from output/advice_latest.json;
  stakes         output/stakes.json: each manager's title odds and, per
                 regular-season week from this one, his win chance, his title
                 odds if he wins or loses it, and the week's causal leverage;
  free_agents    the advice pool (advice_live.build's inputs.pool), the best
                 FA_N by projected FPPG: team, positions, FPPG, tag, return
                 date, games he will play in each of the next 3 weeks
                 (ranges.Source.player_games on the free agents' Availability:
                 Team > Schedule's count), and whose Advice lists him;
  trade_block    config/TRADE_BLOCK.json (trade_block.load);
  rules          docs/gm_agent/RULES_DIGEST.md (the league's rules, short).

A part that fails is named in "missing" with its error and left out: the GM
says it doesn't have it, never guesses. The teams part never fails soft (no
snapshot is pushed without it).
"""

from __future__ import annotations

import json
import time
import urllib.error
import urllib.request
from datetime import datetime
from pathlib import Path
from typing import Optional

SCHEMA = 1
FA_N = 40
OPTIONS_N = 3
WEEKS_N = 3
# The Worker refuses a bigger body; the design keeps the snapshot under about
# 40k tokens (~ 4 characters a token) so it caches cheaply.
MAX_CHARS = 200_000
RULES_FILE = Path("docs") / "gm_agent" / "RULES_DIGEST.md"
# Cloudflare refuses urllib's default "Python-urllib" agent (error 1010, 12-01)
USER_AGENT = "newsletter-gm/1.0"
# Said once in the snapshot, so the model never mixes them up
UNITS = {"teams.*.odds": "percent (title = League Champion, playoff = Playoff Champion, cup = Cup)",
         "teams.*.advice_options[].options[].title_odds": "change in title odds as a fraction (0.026 = +2.6 points)",
         "teams.*.advice_options[].options[].win_change": "change in win chance by week number, as a fraction (0.074 = +7.4 points)",
         "stakes": "probabilities 0-1. leverage is measured among near-tie outcomes (what that week itself causes), so it is smaller than title_if_win minus title_if_loss: quote the two odds, and use leverage only to rank weeks",
         "fppg": "fantasy points per game; projected_fppg is Yahoo's projection",
         "games": "games he will play in that fantasy week, from today (injuries and tags applied)",
         "teams.*.roster.players[].keep": "keep chance, a fraction: the chance he is one of this manager's keepers NEXT season "
                                  "(2027-28: 5 keepers, 6 for this season's Cup winner). Keepers have no cost "
                                  "(the rules: Drafts and keepers)"}


class SnapshotError(RuntimeError):
    """The snapshot cannot be built or pushed; the reason is named."""


def _r(x, k=1):
    return None if x is None else round(float(x), k)


def _options(latest: Optional[dict], manager: str, n: int = OPTIONS_N) -> list:
    """Each Advice goal's top n options for the manager, as the hub lists them.
    An option's win-chance change is keyed by WEEK (win_change): a claim goal's
    dwp is its claim's own weeks (week 9's claim: weeks 9 and 10), any other
    goal's the move's horizon weeks. 12-01: the first answer read a claim
    goal's [wk 9, wk 10] as weeks 8 and 9."""
    if not latest:
        return []
    move_weeks = [w for w in ((latest.get("horizon") or {}).get("weeks") or []) if w is not None]
    g = latest.get("goals") or {}
    chip = {x.get("key"): x.get("chip") for x in g.get("goals") or []}
    out = []
    for key, ge in ((g.get("managers") or {}).get(manager) or {}).items():
        cl = ge.get("claim") or None
        weeks = [w for w in (((cl or {}).get("horizon") or {}).get("weeks") or move_weeks) if w is not None]
        opts = []
        for o in (ge.get("options") or [])[:n]:
            row = {k: o.get(k) for k in ("rank", "kind", "add", "drop", "to_il", "title_odds",
                                         "near_top", "noise", "back_week", "standin_week")
                   if o.get(k) is not None}
            if o.get("dwp") is not None:
                row["win_change"] = {str(w): x for w, x in zip(weeks, o["dwp"])}
            opts.append(row)
        if opts or ge.get("error"):
            out.append({"goal": chip.get(key, key), "key": key, "options": opts,
                        **({"claim": {"how": cl.get("head"), "joins": cl.get("joins"),
                                      "uses_adds_of_week": cl.get("budget_week")}} if cl else {}),
                        **({"error": ge["error"]} if ge.get("error") else {})})
    return out


def _stakes(base: Path, week: int, opponents=None) -> dict:
    """stakes.json from this week on. opponents (ctx.opponents, optional): each
    week's opponent too, so the GM (and the chat's starter question, 12-02)
    can name him for any remaining week, not only the scout's next three."""
    p = base / "output" / "stakes.json"
    s = json.loads(p.read_text(encoding="utf-8"))
    out = {"run_id": s.get("run_id"), "as_of": s.get("as_of"), "teams": {}}
    opp = {}
    if opponents is not None:
        wanted = sorted({int(w) for t in (s.get("teams") or {}).values()
                         for w in (t.get("regular_season") or {}) if int(w) >= int(week)})
        try:
            opp = opponents(wanted)[0] if wanted else {}
        except Exception:                    # noqa: BLE001 -- review 12-02: a schedule gap costs the
            opp = {}                         # opponents only, never the stakes themselves
    for m, t in (s.get("teams") or {}).items():
        weeks = {}
        for w, r in sorted((t.get("regular_season") or {}).items(), key=lambda kv: int(kv[0])):
            if int(w) < int(week):
                continue
            n = (r.get("n_win") or 0) + (r.get("n_loss") or 0) + (r.get("n_tie") or 0)
            weeks[str(w)] = {"win": _r((r.get("n_win") or 0) / n, 3) if n else None,
                             "title_if_win": _r(r.get("p_if_win"), 3),
                             "title_if_loss": _r(r.get("p_if_loss"), 3),
                             "leverage": _r(r.get("rs_leverage_causal"), 3)}
            if opp.get(m, {}).get(int(w)):
                weeks[str(w)]["opponent"] = opp[m][int(w)]
        out["teams"][m] = {"title": _r(t.get("rs_title"), 3), "weeks": weeks}
    out["units"] = "probabilities 0-1; leverage = title odds if he wins the week minus if he loses it (near ties)"
    return out


def _free_agents(ctx, latest: Optional[dict], n: int = FA_N) -> list:
    inp = ctx.inputs
    g = ctx.grid()
    weeks = [w for w in range(g.week, g.week + WEEKS_N) if w in g.wk_dates]
    wanted = {}
    for m, by in (((latest or {}).get("goals") or {}).get("managers") or {}).items():
        for ge in by.values():
            for o in ge.get("options") or []:
                if o.get("add"):
                    wanted.setdefault(o["add"], set()).add(m)
    pool = sorted(inp.pool, key=lambda f: (-float(inp.projection(f).projected_fppg or 0.0), f))[:n]
    out = []
    for f in pool:
        p = inp.projection(f)
        games = {}
        for w in weeks:
            days = [d for d in g.wk_dates[int(w)] if d >= g.today]
            if days:
                games[str(w)] = g.src.player_games(f, days, av=g.fa_av)
        out.append({"player": f, "nba_team": p.nba_team, "positions": list(p.positions),
                    "fppg": _r(p.effective_fppg), "projected_fppg": _r(p.projected_fppg),
                    "tag": inp.status(f), "return_date": p.return_date, "games": games,
                    "in_advice_of": sorted(wanted.get(f, ()))})
    return out


def _move_text(hz) -> str:
    """What a manager can do right now, in words (12-01: the first answer read
    the past window close as a closed claim)."""
    if getattr(hz, "kind", None) == "chat":
        return (f"The Monday window is closed. A claim posted in the group chat now joins Mon "
                f"{hz.effective:%m-%d} and uses a week-{int(hz.budget_week)} add.")
    return (f"The Monday window is open until {hz.closes:%a %m-%d %I:%M %p} Pacific: moves are made in Yahoo now "
            f"and use week-{int(hz.budget_week)} adds.")


def _team(ctx, manager: str, latest: Optional[dict]) -> dict:
    from . import gm_scout
    s = gm_scout.scout(ctx, manager)
    for k in ("seconds", "as_of", "manager"):
        s.pop(k, None)
    s["advice_options"] = _options(latest, manager)
    return s


def build(ctx) -> dict:
    """The snapshot (the module docstring). RAISES SnapshotError when a team
    can't be scouted; any other part that fails is named in "missing"."""
    from . import trade_block
    t0 = time.perf_counter()
    base = Path(ctx.base)
    latest = ctx.advice_latest()
    g = ctx.grid()
    hz = ctx.hz
    snap = {"schema": SCHEMA, "built_at": ctx.now.isoformat(timespec="seconds"),
            "run": {"label": f"the {ctx.now:%I:%M %p} Pacific run on {ctx.now:%a %m-%d}".replace(" 0", " "),
                    "tags_run": ctx.meta.get("tags_run"), "advice_run": (latest or {}).get("run_id"),
                    "advice_as_of": (latest or {}).get("as_of")},
            "league": {"week": int(g.week), "today": g.today.isoformat(), "managers": list(ctx.managers),
                       "move": {"label": hz.label(), "kind": getattr(hz, "kind", None),
                                "now": _move_text(hz),
                                "effective": str(getattr(hz, "effective", "") or ""),
                                "closes": getattr(hz, "closes", None) and hz.closes.isoformat(timespec="minutes"),
                                "budget_week": int(hz.budget_week),
                                "weeks": [w for w in hz.weeks if w is not None]},
                       "weeks": {str(w): [g.wk_dates[w][0].isoformat(), g.wk_dates[w][-1].isoformat()]
                                 for w in range(g.week, g.week + WEEKS_N) if w in g.wk_dates}},
            "units": UNITS, "teams": {}, "missing": {}}
    for m in ctx.managers:
        try:
            snap["teams"][m] = _team(ctx, m, latest)
        except Exception as e:                       # noqa: BLE001 -- no snapshot without every team
            raise SnapshotError(f"{m}: the scout failed ({type(e).__name__}: {e})") from e
    parts = {"stakes": lambda: _stakes(base, g.week, getattr(ctx, "opponents", None)),
             "free_agents": lambda: _free_agents(ctx, latest),
             "trade_block": lambda: (trade_block.load(base) or {}).get("teams") or {},
             "rules": lambda: (base / RULES_FILE).read_text(encoding="utf-8")}
    for k, fn in parts.items():
        try:
            snap[k] = fn()
        except Exception as e:                       # noqa: BLE001 -- named, never a silent gap
            snap["missing"][k] = f"{type(e).__name__}: {str(e)[:200]}"
    snap["seconds"] = round(time.perf_counter() - t0, 2)
    size = len(dumps(snap))
    if size > MAX_CHARS:
        raise SnapshotError(f"the snapshot is {size:,} characters, over {MAX_CHARS:,}: trim a part first")
    snap["chars"] = size
    return snap


def dumps(snap: dict) -> str:
    return json.dumps(snap, default=str, ensure_ascii=False, separators=(",", ":"))


def build_live(base_path=".", now: datetime = None) -> dict:
    from . import gm_context
    return build(gm_context.load(base_path, now))


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *a, **k):
        return None                                   # a 30x becomes an HTTPError, said below


def push(snap: dict, url: str, token: str, timeout: float = 30.0) -> dict:
    """POST the snapshot to the Worker (<url>/snapshot, the upload token as a
    bearer token). Returns the Worker's JSON answer; RAISES SnapshotError on
    any failure, with the status and the Worker's own words."""
    if not url or not token:
        raise SnapshotError("no Worker URL or upload token")
    if not url.startswith("https://"):
        raise SnapshotError("the Worker URL must start with https:// (the token would go out unencrypted)")
    body = dumps(snap).encode("utf-8")
    req = urllib.request.Request(url.rstrip("/") + "/snapshot", data=body, method="POST",
                                 headers={"Content-Type": "application/json", "User-Agent": USER_AGENT,
                                          "Authorization": f"Bearer {token}"})
    opener = urllib.request.build_opener(_NoRedirect)    # never follow a redirect with the token
    try:
        with opener.open(req, timeout=timeout) as r:
            return json.loads(r.read().decode("utf-8") or "{}")
    except urllib.error.HTTPError as e:
        said = e.read().decode("utf-8", "replace")[:300]
        raise SnapshotError(f"the Worker answered {e.code}: {said}") from None
    except (urllib.error.URLError, TimeoutError, OSError) as e:
        raise SnapshotError(f"could not reach the Worker: {e}") from None
