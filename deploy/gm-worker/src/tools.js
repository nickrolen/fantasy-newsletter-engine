// The GM's lookups (claude/GM_TOOLS_DESIGN_2026-12-02.md s.4; GT1): read-only
// tools the Worker answers from the data pack (D1 table `pack`, uploaded after
// each cloud run by scripts/gm_pack.py) and, for free agents, the snapshot.
// Nothing here computes a league number: every value is a string or number
// the hub's own builders made. Each result names the run it's from and is cut
// to RESULT_CHARS, trimmed to what was asked.
//
//   player(name)                          his Players row, every column, his card
//   team(manager, part, season?)          stats | schedule | history | moves
//   box(week, manager?)                   that week's box score
//   history(kind, ...)                    h2h, trades, records, awards, champions,
//                                         alltime, standings, draft, keepers, moves
//   newsletter(week, part?)               that issue's text
//   search(text)                          players, trades, moves and newsletter lines
//   free_agents(position?, week?, min_games?, min_fppg?)   the free agents

export const RESULT_CHARS = 24000;
export const MAX_LOOKUPS = 5;

const FOLD = { "ø": "o", "đ": "d", "ł": "l", "ß": "ss", "æ": "ae", "œ": "oe",
  "ı": "i", "ð": "d", "þ": "th" };

// The hub's search rule (hub_v2.players.fold, page.py's fq): NFKD, marks dropped, lower case, a few letters mapped.
export function fold(s) {
  return String(s || "").normalize("NFKD").replace(/[̀-ͯ]/g, "").toLowerCase()
    .replace(/[øđłßæœıðþ]/g, (c) => FOLD[c]).trim();
}

const words = (s) => fold(s).replace(/[^a-z0-9' -]/g, " ").split(/[\s-]+/).map((w) => w.replace(/'/g, "")).filter(Boolean);

const KINDS = ["h2h", "trades", "records", "awards", "champions", "alltime", "standings", "draft", "keepers", "moves"];
const PARTS = ["stats", "schedule", "history", "moves"];

export function toolDefs(managers) {
  const who = { type: "string", enum: [...managers] };
  const part = { type: "integer", minimum: 1, maximum: 20, description: "a later part of a long record (the result says 'part 1 of 3')" };
  return [
    { name: "player",
      description: "One player on the hub's Players tab (rostered, or a free agent the hub names): his Players row and every column, OVR/POT/DUR, keep chance, his card (every game this season, last 5 with minutes, career by season, draft/ownership/trade history), his moves this season, games by week ahead.",
      input_schema: { type: "object", properties: { name: { type: "string" }, part }, required: ["name"] } },
    { name: "team",
      description: "A team's hub pages. part: stats (Team > Stats, every row and rank; season for an earlier one; manager \"league\" for the four side by side), schedule (Team > Schedule by day, the next 3 weeks, and the playoff/Cup weeks), history (his manager card: seasons, rivals, trophies), moves (his moves this season).",
      input_schema: { type: "object", properties: { manager: { type: "string", enum: [...managers, "league"] },
        part: { type: "string", enum: PARTS }, season: { type: "string", description: "e.g. 2024-25 (stats only)" }, part_no: part },
      required: ["manager", "part"] } },
    { name: "box",
      description: "A fantasy week's box score: with a manager, his matchup (every player's line, by day, the comparison, absences); without, both matchups' summaries.",
      input_schema: { type: "object", properties: { week: { type: "integer", minimum: 1, maximum: 23 }, manager: who },
        required: ["week"] } },
    { name: "history",
      description: "League > History. kind: h2h (manager vs other), trades (manager? : every completed trade), records (group? e.g. team-weeks, player-games), awards (season?), champions, alltime, standings (season), draft (season, manager?), keepers (season: the draft's kept players), moves (week: the moves feed).",
      input_schema: { type: "object", properties: { kind: { type: "string", enum: KINDS }, manager: who, other: who,
        season: { type: "string", description: "e.g. 2025-26" }, group: { type: "string" },
        week: { type: "integer", minimum: 1, maximum: 23 }, part }, required: ["kind"] } },
    { name: "newsletter",
      description: "A published weekly newsletter's text (the hub's archive), in parts.",
      input_schema: { type: "object", properties: { week: { type: "integer", minimum: 1, maximum: 30 }, part },
        required: ["week"] } },
    { name: "search",
      description: "Find text in the pack: players, trades, moves and newsletter lines. Gives the matching lines and which lookup to use next.",
      input_schema: { type: "object", properties: { text: { type: "string" } }, required: ["text"] } },
    { name: "free_agents",
      description: "The free agents the snapshot and the hub list, filtered: position (PG, SG, G, SF, PF, F, C), games in a fantasy week (week + min_games), a projected FPPG floor. Sorted by projected FPPG.",
      input_schema: { type: "object", properties: { position: { type: "string" }, week: { type: "integer", minimum: 1, maximum: 23 },
        min_games: { type: "integer", minimum: 0, maximum: 14 }, min_fppg: { type: "number" } } } },
  ];
}

// What the page shows while a lookup runs ("Looking up Franz Wagner…"): plain, short, no markup.
export function lookupLabel(name, input = {}) {
  const t = (s) => String(s ?? "").replace(/[\u0000-\u001f\u007f<>]/g, "").trim().slice(0, 40);
  switch (name) {
    case "player": return `Looking up ${t(input.name) || "a player"}`;
    case "team": return input.manager === "league" ? "Looking up the league's Team stats"
      : `Looking up ${t(input.manager)}'s ${t(input.part) || "team"}`;
    case "box": return `Looking up week ${t(input.week)}'s box score`;
    case "history": return `Looking up the league's ${t(input.kind) || "history"}`;
    case "newsletter": return `Reading the week ${t(input.week)} newsletter`;
    case "search": return `Searching for “${t(input.text)}”`;
    case "free_agents": return "Looking through the free agents";
    case "player_news": return `Checking the news on ${t(input.player) || "a player"}`;      // GM6
    default: return "Looking something up";
  }
}

export class ToolError extends Error {}

async function rec(env, key) {
  const r = await env.DB.prepare("SELECT key, run, json FROM pack WHERE key = ?").bind(key).first();
  if (!r) return null;
  return { key: r.key, run: r.run, data: JSON.parse(r.json) };
}

async function keysLike(env, prefix) {
  const r = await env.DB.prepare("SELECT key FROM pack WHERE key >= ? AND key < ? ORDER BY key")
    .bind(prefix, prefix + "￿").all();
  return (r.results || []).map((x) => x.key);
}

async function meta(env) {
  const r = await env.DB.prepare("SELECT k, v FROM pack_meta").all();
  const m = {};
  for (const x of r.results || []) m[x.k] = x.v;
  return m;
}

const partKey = (key, part) => (Number(part) > 1 ? `${key}~${Math.floor(Number(part))}` : key);

// The result: which run, what was looked up, the data; cut to RESULT_CHARS (said).
export function result(head, data) {
  const body = { ...head, data };
  let s = JSON.stringify(body);
  if (s.length <= RESULT_CHARS) return s;
  const cut = `cut at ${RESULT_CHARS.toLocaleString("en-US")} characters: ask for less (a part, a season, a manager)`;
  const whole = JSON.stringify(data);
  let n = RESULT_CHARS - JSON.stringify({ ...head, cut, data: "" }).length;
  // the cut text is a JSON string inside JSON: its escapes count, so shrink until it fits
  for (;;) {
    let d = whole.slice(0, Math.max(0, n));
    if (/[\uD800-\uDBFF]$/.test(d)) d = d.slice(0, -1);              // never half an emoji
    s = JSON.stringify({ ...head, cut, data: d });
    if (s.length <= RESULT_CHARS || n <= 0) return s;
    n -= Math.max(50, s.length - RESULT_CHARS);
  }
}

// ------------------------------------------------------------------ names

export function resolve(index, name) {
  const q = fold(name);
  if (!q) return { miss: "no name given" };
  const rows = index.map((r) => ({ ...r, f: fold(r.n) }));
  const exact = rows.filter((r) => r.f === q || r.k === q.replace(/[^a-z0-9]+/g, "-"));
  if (exact.length === 1) return { hit: exact[0] };
  const qw = words(name);
  const nameHas = rows.filter((r) => r.f.includes(q));
  if (nameHas.length === 1) return { hit: nameHas[0] };
  const allIn = rows.filter((r) => qw.length && qw.every((w) => words(r.n).includes(w) || fold(r.q).split(" ").includes(w)));
  if (allIn.length === 1) return { hit: allIn[0] };
  // "N. Alexander-Walker": an initial and a last name
  const m = /^([a-z])\.?\s+(.+)$/.exec(q);
  if (m) {
    const ini = rows.filter((r) => r.f.startsWith(m[1]) && r.f.endsWith(m[2]));
    if (ini.length === 1) return { hit: ini[0] };
  }
  const last = rows.filter((r) => qw.length === 1 && words(r.n).at(-1) === qw[0]);
  if (last.length === 1) return { hit: last[0] };
  const many = [...new Set([...exact, ...nameHas, ...allIn, ...last].map((r) => r.n))].slice(0, 6);
  if (many.length) return { ambiguous: many };
  // a near miss: the names sharing the most words
  const near = rows.map((r) => ({ n: r.n, s: qw.filter((w) => words(r.n).some((x) => x.startsWith(w.slice(0, 4)))).length }))
    .filter((r) => r.s > 0).sort((a, b) => b.s - a.s).slice(0, 4).map((r) => r.n);
  return { miss: `no player named "${String(name).slice(0, 40)}" on the hub's Players tab (rostered players and the free agents the hub names)`, near };
}

// GM6: a news search's player, by the lookups' own name rule: the hub's players, else the snapshot's rosters and free agents.
// {hit: his full name, team, engine: the snapshot's word on him} or {ambiguous} or {miss}: free text is never passed on.
export async function playerOf(env, name, snap) {
  const rows = [];
  for (const t of Object.values(snap?.teams || {})) rows.push(...(Array.isArray(t?.roster?.players) ? t.roster.players : []));
  rows.push(...(snap?.free_agents || []), ...(snap?.free_agents_more || []));
  const idx = (await rec(env, "index:players"))?.data || rows.filter((r) => r?.player)
    .map((r) => ({ n: r.player, k: fold(r.player).replace(/[^a-z0-9]+/g, "-"), q: "" }));
  const r = resolve(idx, name);
  if (!r.hit) return r.ambiguous ? { ambiguous: r.ambiguous } : { miss: true };
  const mine = rows.find((x) => x?.player && fold(x.player) === fold(r.hit.n));
  return { hit: r.hit.n, team: typeof mine?.nba_team === "string" ? mine.nba_team : "",
    engine: mine ? { tag: mine.tag || null, back: mine.return_date || null } : "not in the snapshot" };
}

// ------------------------------------------------------------------ the tools

async function player(env, input) {
  const idx = await rec(env, "index:players");
  if (!idx) throw new ToolError("the data pack isn't there yet: it arrives after the next run");
  const r = resolve(idx.data, input.name);
  if (r.ambiguous) return { head: { lookup: "player", asked: input.name }, data: { did_you_mean: r.ambiguous } };
  if (!r.hit) return { head: { lookup: "player", asked: input.name }, data: { not_found: r.miss, ...(r.near?.length ? { did_you_mean: r.near } : {}) } };
  const x = await rec(env, partKey(`player:${r.hit.k}`, input.part));
  if (!x) throw new ToolError(`no record for ${r.hit.n}${input.part > 1 ? ` part ${input.part}` : ""}`);
  return { head: { lookup: "player", name: r.hit.n }, rec: x };
}

async function team(env, input, managers) {
  const m = String(input.manager || "");
  const part = String(input.part || "");
  if (m !== "league" && !managers.includes(m)) throw new ToolError(`no manager ${m}`);
  if (!PARTS.includes(part)) throw new ToolError(`part is one of ${PARTS.join(", ")}`);
  let key;
  if (m === "league") {
    if (part !== "stats") throw new ToolError("\"league\" has stats only");
    let season = input.season;
    if (!season) {
      const ks = await keysLike(env, "team:league:stats:");
      season = ks.map((k) => k.split(":")[3]).filter((s) => /^\d{4}-\d{2}$/.test(s)).sort().at(-1);
    }
    key = `team:league:stats:${season}`;
  } else if (part === "stats" && input.season) {
    const cur = await rec(env, `team:${m}:stats`);
    key = cur && cur.data.season === input.season ? `team:${m}:stats` : `team:${m}:stats:${input.season}`;
  } else key = `team:${m}:${part}`;
  const x = await rec(env, partKey(key, input.part_no));
  if (!x) {
    const seasons = (await keysLike(env, `team:${m}:stats:`)).map((k) => k.split(":")[3]);
    throw new ToolError(`no ${part} for ${m}${input.season ? ` in ${input.season}` : ""}`
      + (seasons.length ? ` (seasons: ${seasons.join(", ")})` : ""));
  }
  return { head: { lookup: "team", manager: m, part, ...(input.season ? { season: input.season } : {}) }, rec: x };
}

async function box(env, input) {
  const w = Math.floor(Number(input.week));
  const keys = (await keysLike(env, `box:${w}:`)).filter((k) => !k.includes("~"));
  if (!keys.length) throw new ToolError(`no box score for week ${w} (the hub has weeks it has played)`);
  if (input.manager) {
    const k = keys.find((x) => x.split(":")[2].split("-").includes(input.manager));
    if (!k) throw new ToolError(`${input.manager} has no matchup in week ${w}`);
    return { head: { lookup: "box", week: w, manager: input.manager }, rec: await rec(env, k) };
  }
  const out = [];
  let run = null;
  for (const k of keys) {
    const x = await rec(env, k);
    run = run || x.run;
    const d = x.data;
    if (k.endsWith(":summary")) out.push({ summary: d });
    else out.push({ matchup: `${d.a} vs ${d.b}`, status: d.status, by_day: d.by_day, compare: d.compare, mvp: d.mvp,
      player_of_the_game: d.player_of_the_game, won: d.won });
  }
  return { head: { lookup: "box", week: w, note: "ask with a manager for his matchup's every player" },
    rec: { key: `box:${w}`, run, data: out } };
}

function seasonOf(s) {
  const m = /^(\d{4})(?:-(\d{2}))?$/.exec(String(s || "").trim());
  if (!m) return null;
  return m[2] ? `${m[1]}-${m[2]}` : `${Number(m[1]) - 1}-${m[1].slice(2)}`;   // "2026" = 2025-26
}

async function history(env, input) {
  const kind = String(input.kind || "");
  if (!KINDS.includes(kind)) throw new ToolError(`kind is one of ${KINDS.join(", ")}`);
  const season = input.season ? seasonOf(input.season) : null;
  const need = (x, what) => { if (!x) throw new ToolError(what); return x; };
  const head = { lookup: "history", kind, ...(season ? { season } : {}) };
  switch (kind) {
    case "h2h": {
      const x = need(await rec(env, "history:h2h"), "no head-to-head table yet");
      if (input.manager) {
        const pick = (grid) => (grid || []).filter((r) => r.m === input.manager).map((r) => ({
          ...r, cells: (r.cells || []).filter((c) => c && (!input.other || c.key === `${input.manager}|${input.other}`)) }));
        const d = {};
        for (const [k, v] of Object.entries(x.data.grid || {})) d[k] = pick(v);
        return { head: { ...head, manager: input.manager, other: input.other || null, note: "record as wins-losses, regular season (reg) and playoffs (post)" },
          rec: { ...x, data: d } };
      }
      return { head, rec: x };
    }
    case "trades": {
      const x = need(await rec(env, "history:trades"), "no trades yet");
      if (input.manager) {
        const t = (x.data.trades || []).filter((s) => s.includes(input.manager));
        return { head: { ...head, manager: input.manager }, rec: { ...x, data: { trades: t } } };
      }
      return { head, rec: x };
    }
    case "records": {
      if (!input.group) return { head, rec: need(await rec(env, partKey("history:records", input.part)), "no records yet") };
      const slug = fold(input.group).replace(/[^a-z0-9]+/g, "-").replace(/^-|-$/g, "");
      const x = await rec(env, partKey(`history:records:${slug}`, input.part));
      if (!x) {
        const gs = (await keysLike(env, "history:records:")).map((k) => k.split(":")[2]).filter((k) => !k.includes("~"));
        throw new ToolError(`no records group "${input.group}" (groups: ${gs.join(", ")})`);
      }
      return { head: { ...head, group: slug }, rec: x };
    }
    case "awards": {
      if (season && season >= (await currentSeason(env))) {
        return { head, rec: need(await rec(env, partKey("history:awards:current", input.part)), "no awards races yet") };
      }
      const x = need(await rec(env, partKey("history:awards", input.part)), "no past awards yet");
      if (season && x.data.by_award) {
        const d = {};
        for (const [k, v] of Object.entries(x.data.by_award)) d[k] = { ...v, rows: (v.rows || []).filter((r) => r.season === season) };
        return { head, rec: { ...x, data: { by_award: d } } };
      }
      return { head, rec: x };
    }
    case "champions": case "alltime":
      return { head, rec: need(await rec(env, partKey(`history:${kind}`, input.part)), `no ${kind} yet`) };
    case "standings": case "draft": case "keepers": {
      const s = season || (await currentSeason(env));
      const key = kind === "standings" ? `history:standings:${s}` : `history:draft:${s}`;
      const x = await rec(env, partKey(key, input.part));
      if (!x) {
        const ss = (await keysLike(env, kind === "standings" ? "history:standings:" : "history:draft:")).map((k) => k.split(":")[2]);
        throw new ToolError(`no ${kind} for ${s} (seasons: ${ss.filter((v) => !v.includes("~")).join(", ")})`);
      }
      if (kind === "keepers") {
        const rows = (x.data.rows || x.data.data?.rows || []).filter((r) => r.keeper === true && (!input.manager || r.m === input.manager));
        return { head: { ...head, season: s, note: "the draft's kept players (keepers sit at the end of the draft; no other cost)" },
          rec: { ...x, data: { season: s, keepers: rows } } };
      }
      if (kind === "draft" && input.manager) {
        const rows = (x.data.rows || []).filter((r) => r.m === input.manager);
        return { head: { ...head, season: s, manager: input.manager }, rec: { ...x, data: { ...x.data, rows } } };
      }
      return { head: { ...head, season: s }, rec: x };
    }
    case "moves": {
      const w = input.week ? String(Math.floor(Number(input.week))) : null;
      if (!w) {
        const ks = await keysLike(env, "market:moves:");
        return { head, rec: { key: "market:moves", run: null, data: { weeks: ks.map((k) => k.split(":")[2]), note: "ask with a week" } } };
      }
      return { head: { ...head, week: w }, rec: need(await rec(env, `market:moves:${w}`), `no moves in week ${w}`) };
    }
  }
  throw new ToolError("unknown kind");
}

async function currentSeason(env) {
  const ks = (await keysLike(env, "team:league:stats:")).map((k) => k.split(":")[3]).filter((s) => /^\d{4}-\d{2}$/.test(s));
  return ks.sort().at(-1) || "";
}

async function newsletter(env, input) {
  const w = Math.floor(Number(input.week));
  const x = await rec(env, partKey(`newsletter:${w}`, input.part));
  if (!x) {
    const ks = (await keysLike(env, "newsletter:")).filter((k) => !k.includes("~")).map((k) => Number(k.split(":")[1]));
    throw new ToolError(`no week ${w} newsletter${input.part > 1 ? ` part ${input.part}` : ""} (published: weeks ${ks.sort((a, b) => a - b).join(", ")})`);
  }
  return { head: { lookup: "newsletter", week: w }, rec: x };
}

// FTS5's query: each word quoted (no operators from the model), the last one a prefix
export function ftsQuery(text, any = false) {
  const ws = words(text).filter((w) => w.length > 1).slice(0, 8);
  if (!ws.length) return null;
  return ws.map((w, i) => `"${w}"` + (i === ws.length - 1 && w.length >= 3 ? "*" : "")).join(any ? " OR " : " ");
}

async function search(env, input) {
  const q = ftsQuery(input.text);
  if (!q) throw new ToolError("nothing to search for");
  const run = async (query) => (await env.DB.prepare(
    "SELECT key, next, snippet(pack_search, 2, '', '', '…', 24) AS text FROM pack_search WHERE pack_search MATCH ? "
    + "ORDER BY rank LIMIT 12").bind(query).all()).results || [];
  let hits = await run(q);
  let how = "all the words";
  if (!hits.length && words(input.text).length > 1) { hits = await run(ftsQuery(input.text, true)); how = "any of the words"; }
  return { head: { lookup: "search", text: String(input.text).slice(0, 80), matched: how },
    rec: { key: "search", run: null, data: hits.map((h) => ({ text: h.text, look_next: h.next })) } };
}

export function positions(p) {
  const s = Array.isArray(p) ? p : String(p || "").split(/[,/ ]+/);
  return s.map((x) => String(x).toUpperCase()).filter(Boolean);
}

function fits(pos, want) {
  if (!want) return true;
  const w = want.toUpperCase();
  const g = { G: ["PG", "SG", "G"], F: ["SF", "PF", "F"] }[w];
  return pos.some((p) => p === w || (g && g.includes(p)));
}

async function freeAgents(env, input, snapshot) {
  const out = new Map();
  for (const f of [...(snapshot?.free_agents || []), ...(snapshot?.free_agents_more || [])]) {
    out.set(fold(f.player), { player: f.player, nba: f.nba_team, positions: positions(f.positions), fppg: f.fppg,
      games_played: f.games_played, engine_level: f.engine_level, projected_fppg: f.projected_fppg, tag: f.tag, return_date: f.return_date || undefined, games: f.games,
      in_advice_of: f.in_advice_of?.length ? f.in_advice_of : undefined, from: "snapshot" });
  }
  const pool = await rec(env, "market:pool");
  for (const f of pool?.data?.free_agents || []) {
    const k = fold(f.player);
    const prev = out.get(k);
    const hub = { ovr: f.ovr, pot: f.pot, dur: f.dur, next_week_games: f.Next, next_3_weeks_games: f["Next 3 wks"],
      status: f.Status, value_to_you: f.value_to_you };
    if (prev) Object.assign(prev, { hub });
    else out.set(k, { player: f.player, nba: f.nba, positions: positions(f.positions), fppg: Number(f.fppg) || null,
      projected_fppg: Number(f.Proj) || null, hub, from: "hub Players tab" });
  }
  const pos = input.position ? String(input.position).toUpperCase() : null;
  const w = input.week ? String(Math.floor(Number(input.week))) : null;
  const ming = input.min_games ?? null, minf = input.min_fppg ?? null;
  let unknownGames = 0;
  const rows = [...out.values()].filter((f) => {
    if (!fits(f.positions, pos)) return false;
    if (minf !== null && !((f.projected_fppg ?? f.fppg ?? -1) >= minf)) return false;
    if (w && ming !== null) {
      const g = f.games?.[w];
      if (g === undefined) { unknownGames++; return false; }
      return g >= ming;
    }
    return true;
  }).sort((a, b) => (b.projected_fppg ?? b.fppg ?? 0) - (a.projected_fppg ?? a.fppg ?? 0)).slice(0, 25);
  return { head: { lookup: "free_agents", filters: { position: pos, week: w, min_games: ming, min_fppg: minf },
      units: "games: by fantasy week from today (the snapshot's next 3 weeks). fppg: his average this season; " +
        "engine_level: the points a game the engine expects from here (Yahoo's projection and his season so far)",
      // the weeks the values cover, in the pack's own words (Nick 12-26: Rest of season now, the next two weeks before)
      ...(pool?.data?.value_to_you ? { value_to_you: pool.data.value_to_you } : {}),
      ...(unknownGames ? { note: `${unknownGames} more have no game count for week ${w} (only the next 3 weeks are counted)` } : {}) },
    rec: { key: "free_agents", run: snapshot?.run?.id || null, data: rows } };
}

// Run one lookup. Returns the tool_result's text; RAISES ToolError (said to the model as an error result).
export async function runTool(env, name, input, { managers, snapshot }) {
  if (!input || typeof input !== "object" || Array.isArray(input)) throw new ToolError("the input must be an object");
  let r;
  switch (name) {
    case "player": r = await player(env, input); break;
    case "team": r = await team(env, input, managers); break;
    case "box": r = await box(env, input); break;
    case "history": r = await history(env, input); break;
    case "newsletter": r = await newsletter(env, input); break;
    case "search": r = await search(env, input); break;
    case "free_agents": r = await freeAgents(env, input, snapshot); break;
    default: throw new ToolError(`no lookup named ${name}`);
  }
  const m = await meta(env);
  const snapRun = snapshot?.run?.id || null;
  const head = { ...r.head, run: m.label || null };
  if (r.rec) head.record = r.rec.key;
  if (m.run && snapRun && m.run !== snapRun) {
    head.note_run = `this lookup is from ${m.label || m.run}; the core numbers are from ${snapshot?.run?.label || snapRun}`;
  }
  return result(head, r.rec ? r.rec.data : r.data);
}
