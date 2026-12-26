// GT1 (claude/HANDOFF_GT1_GM_TOOLS_2026-12-02.md): the data pack's upload (/pack), the GM's lookups
// (src/tools.js) against a fixture pack, name resolution, result caps, and the tool loop in /chat against a
// fake Anthropic. Made-up league (Marcus, Tyler, Dana, Jordan). node --test; node:sqlite plays D1.
import { test, beforeEach } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { DatabaseSync } from "node:sqlite";

import worker, { LIMITS, LIMIT_TEXT, moveBreakpoint, normInvite, sha256, leagueDay, cost } from "../src/index.js";
import { resolve, fold, runTool, toolDefs, lookupLabel, ftsQuery, RESULT_CHARS, MAX_LOOKUPS, result } from "../src/tools.js";
import { deriveKeys, newSalt } from "../public/client_crypto.js";

const SCHEMA = readFileSync(new URL("../schema.sql", import.meta.url), "utf8");
const MIGRATION = readFileSync(new URL("../migrations/0002_pack.sql", import.meta.url), "utf8");
const MGRS = ["Marcus", "Tyler", "Dana", "Jordan"];

function d1(schema = SCHEMA) {
  const db = new DatabaseSync(":memory:");
  db.exec(schema);
  const stmt = (sql, args = []) => ({
    bind: (...a) => stmt(sql, a),
    first: async () => db.prepare(sql).get(...args) ?? null,
    all: async () => ({ results: db.prepare(sql).all(...args) }),
    run: async () => { const r = db.prepare(sql).run(...args); return { success: true, meta: { changes: r.changes } }; },
    _run: () => db.prepare(sql).run(...args),
  });
  return { raw: db, prepare: (sql) => stmt(sql), batch: async (stmts) => {
    db.exec("BEGIN");
    try { for (const s of stmts) s._run(); db.exec("COMMIT"); } catch (e) { db.exec("ROLLBACK"); throw e; }
    return stmts.map(() => ({ success: true }));
  } };
}
function kv() {
  const m = new Map();
  return { put: async (k, v, o = {}) => { m.set(k, { v, meta: o.metadata ?? null }); },
    get: async (k) => (m.has(k) ? m.get(k).v : null),
    getWithMetadata: async (k) => (m.has(k) ? { value: m.get(k).v, metadata: m.get(k).meta } : { value: null, metadata: null }) };
}

let env, waits;
const ctx = { waitUntil: (p) => waits.push(p) };
beforeEach(() => {
  env = { DB: d1(), KV: kv(), MANAGERS: MGRS.join(","), MODEL: "claude-sonnet-5-5", DAILY_MESSAGES: "40",
    ANTHROPIC_API_KEY: "sk-test-key", UPLOAD_TOKEN: "up-test-token" };
  waits = [];
});

async function call(path, body, { origin = "https://gm.test", headers = {}, noLength = false } = {}) {
  const h = { "Content-Type": "application/json", "CF-Connecting-IP": "198.51.100.7", ...headers };
  if (origin) h.Origin = origin;
  const text = JSON.stringify(body);
  if (!noLength) h["Content-Length"] = String(Buffer.byteLength(text));
  return worker.fetch(new Request(`https://gm.test${path}`, { method: "POST", headers: h, body: text }), env, ctx);
}
const up = (body) => call("/pack", body, { origin: null, headers: { Authorization: "Bearer up-test-token" } });
const jsonOf = async (r) => [r.status, await r.json()];

// ------------------------------------------------------------------ the fixture pack (made up)

const rec = (key, section, data, search = []) => ({ key, section, json: JSON.stringify(data), search,
  hash: Buffer.from(key + JSON.stringify(data)).toString("hex").slice(0, 32).padEnd(32, "0") });
const PLAYERS = [["Theo Banks", "theo-banks", "Marcus"], ["Nikola Jokić", "nikola-jokic", "Tyler"],
  ["Amen Thompson", "amen-thompson", "Dana"], ["Ausar Thompson", "ausar-thompson", "Jordan"],
  ["Nickeil Alexander-Walker", "nickeil-alexander-walker", "Marcus"], ["Sam Free", "sam-free", null]];
function fixture() {
  const out = [rec("index:players", "index", PLAYERS.map(([n, k, m]) => ({ n, k, q: fold(`${n} ${m || "free agent"}`), t: m ? `${m}'s team` : "free agent" })))];
  for (const [n, k, m] of PLAYERS) {
    out.push(rec(`player:${k}`, "players", { name: n, manager: m, fppg: "40.1", player_card: { last_games: ["Mon 11-30 at HOU: 30.3"] } },
      [[`${n} · ${m || "free agent"}`, `player("${n}")`]]));
  }
  out.push(rec("team:Marcus:stats", "teams", { season: "2026-27", rows: { summary: [{ label: "Points for", value: "9,797.8", rank: "2nd" }] } }));
  out.push(rec("team:Marcus:stats:2024-25", "teams", { season: "2024-25", rows: { summary: [{ label: "Points for", value: "30,001", rank: "1st" }] } }));
  out.push(rec("team:league:stats:2026-27", "teams", { season: "2026-27", groups: { summary: [{ stat: "Points for", Marcus: "9,797.8" }] } }));
  out.push(rec("team:Marcus:schedule", "teams", { manager: "Marcus", panes: [{ week: "Week 8" }] }));
  out.push(rec("box:6:Marcus-Tyler", "box", { week: "6", status: "Final", a: "Marcus", b: "Tyler", compare: [], boxes: { Marcus: { rows: [] } } }));
  out.push(rec("box:6:Dana-Jordan", "box", { week: "6", status: "Final", a: "Dana", b: "Jordan", compare: [] }));
  out.push(rec("history:h2h", "history", { order: MGRS, grid: { reg: [{ m: "Marcus", cells: [null, { t: "43-19", key: "Marcus|Tyler" }, { t: "38-24", key: "Marcus|Dana" }] }] } }));
  out.push(rec("history:trades", "history", { trades: ["2025-26 Feb 2: Marcus gets X; Tyler gets Y", "2024-25 Jan 1: Dana gets Z; Jordan gets W"] },
    [["2025-26 Feb 2: Marcus gets Theo Banks; Tyler gets a pick", 'history("trades")']]));
  out.push(rec("history:draft:2025-26", "history", { season: "2025-26", rows: [{ pick: "1.01", m: "Marcus", player: "Theo Banks", keeper: true },
    { pick: "1.02", m: "Tyler", player: "Sam Free", keeper: false }] }));
  out.push(rec("history:standings:2025-26", "history", { season: "2025-26", standings: [{ manager: "Marcus", finish: "1st" }] }));
  out.push(rec("newsletter:6", "newsletters", { week: "6", part: "1 of 2", next: "newsletter:6~2", text: "Marcus won the week." },
    [["Theo Banks scored 62.9 on Sunday in a rout", "newsletter(6, part 1)"]]));
  out.push(rec("newsletter:6~2", "newsletters", { week: "6", part: "2 of 2", text: "Part two." }));
  out.push(rec("market:pool", "market", { free_agents: [{ player: "Sam Free", positions: "PG,SG", fppg: "31.0", Proj: "30.5", Next: "4" },
    { player: "Big Center", positions: "C", fppg: "28.0", Proj: "29.0" }], value_to_you: "Value to you over Rest of season (Weeks 8-15)" }));
  out.push(rec("market:moves:7", "market", { week: "7", moves: ["Mon 11-30 · Marcus: added Sam Free"] }));
  return out;
}
const SNAP = { schema: 1, built_at: "2026-12-01T00:20:00-08:00", run: { id: "gh-1-1", label: "the 12:20 AM run" },
  league: { slots: { Marcus: "blue", Tyler: "orange", Dana: "teal", Jordan: "plum" } },
  teams: { Marcus: {}, Tyler: {}, Dana: {}, Jordan: {} },
  free_agents: [{ player: "Sam Free", nba_team: "BOS", positions: ["PG", "SG"], fppg: 31, projected_fppg: 30.5, games: { "8": 4, "9": 2 } }] };

async function loadPack(records = fixture(), run = "gh-1-1") {
  let [s, b] = await jsonOf(await up({ op: "put", run, records }));
  assert.equal(s, 200, JSON.stringify(b));
  [s, b] = await jsonOf(await up({ op: "done", run, label: "the 12:20 AM run", built_at: "x", keys: records.map((r) => r.key) }));
  assert.equal(s, 200, JSON.stringify(b));
}
const tool = async (name, input, snapshot = SNAP) => JSON.parse(await runTool(env, name, input, { managers: MGRS, snapshot }));

// ------------------------------------------------------------------ /pack

test("/pack: the upload token, no browser, a length; hashes, put, done", async () => {
  let [s] = await jsonOf(await call("/pack", { op: "hashes" }, { origin: null }));
  assert.equal(s, 401);
  [s] = await jsonOf(await call("/pack", { op: "hashes" }, { origin: null, headers: { Authorization: "Bearer nope" } }));
  assert.equal(s, 401);
  [s] = await jsonOf(await call("/pack", { op: "hashes" }, { headers: { Authorization: "Bearer up-test-token" } }));
  assert.equal(s, 403);                                    // never from a browser page
  assert.equal((await call("/pack", { op: "hashes" }, { origin: null, noLength: true,
    headers: { Authorization: "Bearer up-test-token" } })).status, 411);
  let b;
  [s, b] = await jsonOf(await up({ op: "hashes" }));
  assert.equal(s, 200); assert.deepEqual(b.hashes, {});
  const recs = fixture();
  [s, b] = await jsonOf(await up({ op: "put", run: "r1", records: recs }));
  assert.equal(s, 200); assert.equal(b.stored, recs.length); assert.equal(b.changed.length, recs.length);
  [s, b] = await jsonOf(await up({ op: "put", run: "r2", records: recs.slice(0, 2) }));
  assert.deepEqual(b.changed, []);                         // the same hashes: nothing changed
  [s, b] = await jsonOf(await up({ op: "hashes" }));
  assert.equal(Object.keys(b.hashes).length, recs.length); assert.equal(b.hashes["index:players"], recs[0].hash);
  // done: a record no longer in the pack is dropped (and its search lines), the run is set
  [s, b] = await jsonOf(await up({ op: "done", run: "r2", label: "the 3:30 PM run", keys: recs.slice(1).map((r) => r.key) }));
  assert.equal(s, 200); assert.equal(b.deleted, 1);
  assert.equal(env.DB.raw.prepare("SELECT COUNT(*) n FROM pack WHERE key = 'index:players'").get().n, 0);
  assert.equal(env.DB.raw.prepare("SELECT v FROM pack_meta WHERE k = 'label'").get().v, "the 3:30 PM run");
  assert.equal(env.DB.raw.prepare("SELECT run FROM pack WHERE key = 'player:theo-banks'").get().run, "r2");
  [s] = await jsonOf(await up({ op: "nope" }));
  assert.equal(s, 400);
});

test("/pack: limits on size, count, keys and sections", async () => {
  const one = fixture()[1];
  const bad = async (records, want = 400) => {
    const [s] = await jsonOf(await up({ op: "put", run: "r", records }));
    assert.equal(s, want, String(JSON.stringify(records[0])).slice(0, 80));
  };
  await bad([{ ...one, key: "<script>" }]);
  await bad([{ ...one, key: "x".repeat(200) }]);
  await bad([{ ...one, section: "lore" }]);
  await bad([{ ...one, hash: "zz" }]);
  await bad([{ ...one, json: "x".repeat(LIMITS.recordChars + 1) }], 413);
  await bad([{ ...one, search: [["x".repeat(LIMITS.searchChars + 1), "n"]] }]);
  await bad([{ ...one, search: "text" }]);
  await bad(Array.from({ length: LIMITS.packRecords + 1 }, (_, i) => ({ ...one, key: `player:p${i}` })));
  await bad([]);
  const [s] = await jsonOf(await up({ op: "put", run: "", records: [one] }));
  assert.equal(s, 400);                                    // a run id is required
  const big = { op: "put", run: "r", records: [one], pad: "x".repeat(LIMITS.packBytes) };
  assert.equal((await up(big)).status, 413);
  const [s2] = await jsonOf(await up({ op: "done", run: "r", keys: ["ok:a", "bad key!"] }));
  assert.equal(s2, 400);
});

test("the migration adds the pack and the lookups column to a pre-GT1 database", () => {
  const old = SCHEMA.replace(/\s*lookups\s+INTEGER[^\n]*\n/, "\n").split("-- GT1 (claude/GM_TOOLS")[0];
  assert.ok(!old.includes("lookups") && !old.includes("pack_search"));
  const db = d1(old + MIGRATION);
  assert.ok(db.raw.prepare("SELECT lookups FROM usage").all());
  assert.ok(db.raw.prepare("SELECT * FROM pack_search").all());
});

// ------------------------------------------------------------------ names

test("names resolve like the hub's search: accents, case, last names, an initial; ambiguous asks", () => {
  const idx = PLAYERS.map(([n, k, m]) => ({ n, k, q: fold(`${n} ${m || "free agent"}`) }));
  assert.equal(resolve(idx, "nikola jokic").hit.n, "Nikola Jokić");
  assert.equal(resolve(idx, "Jokić").hit.n, "Nikola Jokić");
  assert.equal(resolve(idx, "JOKIC").hit.n, "Nikola Jokić");
  assert.equal(resolve(idx, "N. Alexander-Walker").hit.n, "Nickeil Alexander-Walker");
  assert.equal(resolve(idx, "Alexander-Walker").hit.n, "Nickeil Alexander-Walker");
  assert.equal(resolve(idx, "nickeil-alexander-walker").hit.n, "Nickeil Alexander-Walker");   // the card key
  assert.deepEqual(resolve(idx, "Thompson").ambiguous.sort(), ["Amen Thompson", "Ausar Thompson"]);
  const miss = resolve(idx, "Theodore Banks");
  assert.ok(miss.miss && miss.near.includes("Theo Banks"), JSON.stringify(miss));
  assert.ok(resolve(idx, "").miss);
});

// ------------------------------------------------------------------ the tools

test("player: his record, the run named; a did-you-mean; a later part", async () => {
  await loadPack();
  let r = await tool("player", { name: "theo banks" });
  assert.equal(r.name, "Theo Banks"); assert.equal(r.run, "the 12:20 AM run"); assert.equal(r.data.fppg, "40.1");
  assert.equal(r.record, "player:theo-banks"); assert.equal(r.note_run, undefined);
  r = await tool("player", { name: "Thompson" });
  assert.deepEqual(r.data.did_you_mean.sort(), ["Amen Thompson", "Ausar Thompson"]);
  r = await tool("player", { name: "Nobody Atall" });
  assert.match(r.data.not_found, /no player named/);
  await assert.rejects(tool("player", { name: "Theo Banks", part: 2 }), /no record/);
  r = await tool("player", { name: "Theo Banks" }, { ...SNAP, run: { id: "gh-2-1", label: "the 3:30 PM run" } });
  assert.match(r.note_run, /this lookup is from the 12:20 AM run; the core numbers are from the 3:30 PM run/);
});

test("team: stats now and by season, the league side by side, schedule; refusals name what exists", async () => {
  await loadPack();
  let r = await tool("team", { manager: "Marcus", part: "stats" });
  assert.equal(r.data.season, "2026-27");
  r = await tool("team", { manager: "Marcus", part: "stats", season: "2024-25" });
  assert.equal(r.data.rows.summary[0].value, "30,001");
  r = await tool("team", { manager: "league", part: "stats" });
  assert.equal(r.record, "team:league:stats:2026-27");
  r = await tool("team", { manager: "Marcus", part: "schedule" });
  assert.equal(r.data.panes[0].week, "Week 8");
  await assert.rejects(tool("team", { manager: "Marcus", part: "stats", season: "2010-11" }), /seasons: 2024-25/);
  await assert.rejects(tool("team", { manager: "Nobody", part: "stats" }), /no manager/);
  await assert.rejects(tool("team", { manager: "Marcus", part: "lore" }), /part is one of/);
});

test("box, history, newsletter, search, free_agents", async () => {
  await loadPack();
  let r = await tool("box", { week: 6, manager: "Tyler" });
  assert.equal(r.record, "box:6:Marcus-Tyler");
  r = await tool("box", { week: 6 });
  assert.equal(r.data.length, 2); assert.ok(!("boxes" in r.data[0]));        // both summaries, no box lines
  await assert.rejects(tool("box", { week: 12 }), /no box score for week 12/);
  r = await tool("history", { kind: "h2h", manager: "Marcus", other: "Tyler" });
  assert.deepEqual(r.data.reg[0].cells, [{ t: "43-19", key: "Marcus|Tyler" }]);
  r = await tool("history", { kind: "trades", manager: "Dana" });
  assert.deepEqual(r.data.trades, ["2024-25 Jan 1: Dana gets Z; Jordan gets W"]);
  r = await tool("history", { kind: "keepers", season: "2025-26" });
  assert.deepEqual(r.data.keepers.map((k) => k.player), ["Theo Banks"]);
  r = await tool("history", { kind: "keepers", season: "2026" });              // "2026" means 2025-26
  assert.equal(r.season, "2025-26");
  r = await tool("history", { kind: "draft", season: "2025-26", manager: "Tyler" });
  assert.deepEqual(r.data.rows.map((x) => x.player), ["Sam Free"]);
  r = await tool("history", { kind: "standings", season: "2025-26" });
  assert.equal(r.data.standings[0].manager, "Marcus");
  r = await tool("history", { kind: "moves", week: 7 });
  assert.deepEqual(r.data.moves, ["Mon 11-30 · Marcus: added Sam Free"]);
  await assert.rejects(tool("history", { kind: "standings", season: "1999-00" }), /seasons: 2025-26/);
  await assert.rejects(tool("history", { kind: "gossip" }), /kind is one of/);
  r = await tool("newsletter", { week: 6 });
  assert.equal(r.data.part, "1 of 2"); assert.equal(r.data.next, "newsletter:6~2");
  r = await tool("newsletter", { week: 6, part: 2 });
  assert.equal(r.data.text, "Part two.");
  await assert.rejects(tool("newsletter", { week: 3 }), /published: weeks 6/);
  r = await tool("search", { text: "rout Banks" });
  assert.equal(r.data[0].look_next, "newsletter(6, part 1)");
  r = await tool("search", { text: "Jokic" });                                 // diacritics folded by the index
  assert.equal(r.data[0].look_next, 'player("Nikola Jokić")');
  r = await tool("search", { text: "zzzz qqqq" });
  assert.deepEqual(r.data, []);
  r = await tool("search", { text: 'NEAR(") OR * "' });                        // never FTS syntax from the model
  assert.ok(Array.isArray(r.data));
  r = await tool("free_agents", { position: "G" });
  assert.equal(r.data[0].player, "Sam Free"); assert.equal(r.data[0].hub.next_week_games, "4");
  assert.ok(!r.data.some((f) => f.player === "Big Center"));
  assert.match(JSON.stringify(r), /Value to you over Rest of season/);          // 12-26: which weeks the values cover, said once
  r = await tool("free_agents", { week: 8, min_games: 4 });
  assert.deepEqual(r.data.map((f) => f.player), ["Sam Free"]); assert.match(r.note, /no game count/);
  r = await tool("free_agents", { min_fppg: 30 }, { ...SNAP, free_agents_more: [{ player: "Deep Guy", positions: ["C"], projected_fppg: 33 }] });
  assert.deepEqual(r.data.map((f) => f.player), ["Deep Guy", "Sam Free"]);   // the snapshot's extra list too
});

test("each result is cut to its cap and says so; trimmed results stay whole JSON", async () => {
  const big = { rows: Array.from({ length: 3000 }, (_, i) => ({ i, text: "x".repeat(20) })) };
  const s = result({ lookup: "t", run: "r" }, big);
  assert.ok(s.length <= RESULT_CHARS, String(s.length));
  const o = JSON.parse(s);
  assert.match(o.cut, /cut at 24,000 characters/);
  assert.equal(JSON.parse(result({ a: 1 }, { b: 2 })).data.b, 2);
});

test("the labels the page shows while a lookup runs: plain and short", () => {
  assert.equal(lookupLabel("player", { name: "Franz Wagner" }), "Looking up Franz Wagner");
  assert.equal(lookupLabel("player", { name: "<img src=x>\u0007" + "y".repeat(80) }).includes("<"), false);
  assert.ok(lookupLabel("player", { name: "y".repeat(80) }).length < 60);
  assert.equal(lookupLabel("search", { text: "LeBron" }), "Searching for “LeBron”");
  assert.equal(lookupLabel("team", { manager: "Dana", part: "stats" }), "Looking up Dana's stats");
  assert.equal(ftsQuery('a "b" OR c*'), '"or"');            // quoted words only: never an operator; one letter is too short
  assert.equal(ftsQuery("Theo Ban"), '"theo" "ban"*');
  const defs = toolDefs(MGRS);
  assert.deepEqual(defs.map((d) => d.name), ["player", "team", "box", "history", "newsletter", "search", "free_agents"]);
  for (const d of defs) assert.equal(d.input_schema.type, "object");
});

test("a worst-case search and lookup stay far under the Worker's 10 ms of CPU (JS work, D1 apart)", async () => {
  // a pack the size of the real one: 300 records, 7,000 search lines
  const recs = fixture();
  for (let i = 0; i < 280; i++) recs.push(rec(`player:p${i}`, "players", { name: `Player ${i}`, pad: "x".repeat(8000) },
    Array.from({ length: 25 }, (_, j) => [`Player ${i} line ${j} with Banks and rebounds and assists`, `player("Player ${i}")`])));
  for (let k = 0; k < Math.ceil(recs.length / 50); k++) {
    const [s] = await jsonOf(await up({ op: "put", run: "r", records: recs.slice(k * 50, k * 50 + 50) }));
    assert.equal(s, 200);
  }
  await jsonOf(await up({ op: "done", run: "r", label: "L", keys: recs.map((r) => r.key) }));
  // JS time only: wrap the D1 calls and subtract their time (on Cloudflare D1 is I/O, not the Worker's CPU)
  let dbMs = 0;
  const inner = env.DB.prepare;
  env.DB.prepare = (sql) => {
    const st = inner(sql);
    const wrap = (s) => ({ ...s, bind: (...a) => wrap(s.bind(...a)),
      first: async () => { const t = performance.now(); const v = await s.first(); dbMs += performance.now() - t; return v; },
      all: async () => { const t = performance.now(); const v = await s.all(); dbMs += performance.now() - t; return v; } });
    return wrap(st);
  };
  const time = async (name, input) => {
    let best = Infinity;
    for (let i = 0; i < 5; i++) {
      dbMs = 0;
      const t = performance.now();
      await runTool(env, name, input, { managers: MGRS, snapshot: SNAP });
      best = Math.min(best, performance.now() - t - dbMs);
    }
    return best;
  };
  const s = await time("search", { text: "Banks rebounds assists" });
  const p = await time("player", { name: "Player 279" });
  console.log(`# worst-case JS ms: search ${s.toFixed(2)}, player ${p.toFixed(2)}`);
  assert.ok(s < 5 && p < 5, `search ${s} ms, player ${p} ms`);
  // and a 500 KB upload's parse (the client's chunk)
  const body = JSON.stringify({ op: "put", run: "r", records: recs.slice(0, 24) });
  const t = performance.now();
  JSON.parse(body);
  console.log(`# a ${Math.round(body.length / 1000)} KB put parses in ${(performance.now() - t).toFixed(2)} ms`);
});

// ------------------------------------------------------------------ the loop in /chat

async function signUp(manager = "Marcus") {
  const code = "K7Q2-M9XA-3PD8";
  env.DB.raw.prepare("INSERT INTO invites (code_hash, manager, created_at, expires_at) VALUES (?, ?, ?, ?)")
    .run(await sha256(normInvite(code)), manager, "now", Math.floor(Date.now() / 1000) + 3600);
  const salt = newSalt();
  const { token } = await deriveKeys("correct horse battery", salt, 1000);
  const [s] = await jsonOf(await call("/claim", { manager, invite: code, salt, verifier: token }));
  assert.equal(s, 200);
  return token;
}
async function withSnapshot(snap = SNAP) {
  const [s] = await jsonOf(await call("/snapshot", snap, { origin: null, headers: { Authorization: "Bearer up-test-token" } }));
  assert.equal(s, 200);
}
function sse(events) {
  const text = events.map((e) => `event: ${e.type}\ndata: ${JSON.stringify(e)}\n\n`).join("");
  return new ReadableStream({ start(c) { const b = new TextEncoder().encode(text); c.enqueue(b.slice(0, 41)); c.enqueue(b.slice(41)); c.close(); } });
}
// rounds: a list of event lists, one per Anthropic call
function fakeAnthropic(rounds) {
  const seen = [];
  globalThis.fetch = async (url, init) => {
    const body = JSON.parse(init.body);
    seen.push(structuredClone(body));
    const ev = rounds[Math.min(seen.length - 1, rounds.length - 1)];
    return new Response(sse(ev), { status: 200, headers: { "content-type": "text/event-stream" } });
  };
  return seen;
}
const start = (inp, cr = 0) => ({ type: "message_start", message: { usage: { input_tokens: inp, cache_read_input_tokens: cr, cache_creation_input_tokens: 0, output_tokens: 1 } } });
const thinking = (i, text, sig) => [{ type: "content_block_start", index: i, content_block: { type: "thinking", thinking: "" } },
  { type: "content_block_delta", index: i, delta: { type: "thinking_delta", thinking: text } },
  { type: "content_block_delta", index: i, delta: { type: "signature_delta", signature: sig } },
  { type: "content_block_stop", index: i }];
const toolUse = (i, id, name, input) => [{ type: "content_block_start", index: i, content_block: { type: "tool_use", id, name, input: {} } },
  { type: "content_block_delta", index: i, delta: { type: "input_json_delta", partial_json: JSON.stringify(input).slice(0, 5) } },
  { type: "content_block_delta", index: i, delta: { type: "input_json_delta", partial_json: JSON.stringify(input).slice(5) } },
  { type: "content_block_stop", index: i }];
const textBlock = (i, t) => [{ type: "content_block_start", index: i, content_block: { type: "text", text: "" } },
  { type: "content_block_delta", index: i, delta: { type: "text_delta", text: t } }, { type: "content_block_stop", index: i }];
const end = (reason, out) => [{ type: "message_delta", delta: { stop_reason: reason }, usage: { output_tokens: out } }, { type: "message_stop" }];
async function events(r) {
  const text = await r.text();
  return text.trim().split("\n\n").map((b) => { const [e, d] = b.split("\n"); return { event: e.slice(7), data: JSON.parse(d.slice(6)) }; });
}

test("the loop: a lookup's result goes back with the whole turn, thinking and signature included", async () => {
  const token = await signUp();
  await withSnapshot();
  await loadPack();
  const seen = fakeAnthropic([
    [start(900, 22000), ...thinking(0, "secret plan", "SIG-abc=="), ...textBlock(1, "Let me check."),
      ...toolUse(2, "toolu_1", "player", { name: "Theo Banks" }), ...end("tool_use", 300)],
    [start(1500, 22000), ...thinking(0, "more thoughts", "SIG-def=="), ...textBlock(1, "Theo scored 30.3."), ...end("end_turn", 200)],
  ]);
  const r = await call("/chat", { manager: "Marcus", token, message: "How's Theo?" });
  assert.equal(r.status, 200);
  const raw = await r.clone().text();
  const ev = await events(r);
  await Promise.all(waits);
  assert.ok(!raw.includes("secret plan") && !raw.includes("SIG-abc"));     // the thoughts never reach the page
  assert.deepEqual(ev.map((e) => e.event), ["status", "text", "status", "status", "text", "text", "done"]);
  assert.deepEqual(ev[2].data, { lookup: "Looking up Theo Banks" });
  assert.deepEqual(ev[3].data, { thinking: true });                         // thinking again after the lookup
  assert.equal(ev.filter((e) => e.event === "text").map((e) => e.data.t).join(""), "Let me check.\n\nTheo scored 30.3.");
  assert.equal(seen.length, 2);
  // GP1: propose_price rides last, the same in every call (the tools are in the cached prefix); G2: propose_trade after it;
  // V5: propose_status (every manager's) between the lookups and the pricing tools
  assert.deepEqual(seen[0].tools.map((t) => t.name), ["player", "team", "box", "history", "newsletter", "search", "free_agents",
    "player_news", "propose_status", "propose_price", "propose_trade"]);
  const turn = seen[1].messages.at(-2), back = seen[1].messages.at(-1);
  assert.equal(turn.role, "assistant");
  assert.deepEqual(turn.content, [{ type: "thinking", thinking: "secret plan", signature: "SIG-abc==" },
    { type: "text", text: "Let me check." }, { type: "tool_use", id: "toolu_1", name: "player", input: { name: "Theo Banks" } }]);
  assert.equal(back.role, "user");
  assert.equal(back.content[0].type, "tool_result"); assert.equal(back.content[0].tool_use_id, "toolu_1");
  assert.equal(JSON.parse(back.content[0].content).name, "Theo Banks");
  assert.deepEqual(back.content[0].cache_control, { type: "ephemeral" });  // the next round reads it from the cache
  assert.deepEqual(seen[1].system[1].cache_control, { type: "ephemeral" });
  assert.equal(seen[1].tool_choice, undefined);
  const done = ev.at(-1).data;
  assert.deepEqual(done.usage, { input_tokens: 2400, output_tokens: 500, cache_read: 44000, cache_write: 0 });
  assert.equal(done.lookups, 1);
  const u = env.DB.raw.prepare("SELECT * FROM usage").get();
  assert.equal(u.messages, 1); assert.equal(u.lookups, 1); assert.equal(u.input_tokens, 2400); assert.equal(u.output_tokens, 500);
  assert.ok(Math.abs(u.cost_usd - cost("claude-sonnet-5-5", done.usage)) < 1e-9);
});

test("the loop: at most 5 lookups; the 6th gets 'limit reached', then no more tools", async () => {
  const token = await signUp();
  await withSnapshot();
  await loadPack();
  const ask2 = (n) => [start(100), ...toolUse(0, `t${n}a`, "player", { name: "Theo Banks" }),
    ...toolUse(1, `t${n}b`, "search", { text: "Banks" }), ...end("tool_use", 50)];
  const seen = fakeAnthropic([ask2(1), ask2(2), ask2(3), [start(100), ...textBlock(0, "Done."), ...end("end_turn", 20)]]);
  const ev = await events(await call("/chat", { manager: "Marcus", token, message: "everything?" }));
  await Promise.all(waits);
  assert.equal(ev.filter((e) => e.event === "status" && e.data.lookup).length, MAX_LOOKUPS);
  const third = seen[3].messages.at(-1).content;                             // round 3's results
  assert.equal(third[1].content, LIMIT_TEXT);                                // the 6th call
  assert.match(third[0].content, /last lookup: 5 of 5/);
  assert.deepEqual(seen[3].tool_choice, { type: "none" });
  assert.equal(ev.at(-1).event, "done"); assert.equal(ev.at(-1).data.lookups, 5);
  assert.equal(env.DB.raw.prepare("SELECT lookups FROM usage").get().lookups, 5);
  assert.equal(env.DB.raw.prepare("SELECT messages FROM usage").get().messages, 1);
  // only one breakpoint among the messages at a time (the API allows four in all)
  const marks = seen[3].messages.flatMap((m) => (Array.isArray(m.content) ? m.content : [])).filter((b) => b.cache_control);
  assert.equal(marks.length, 1);
});

test("the loop: a tool's error becomes an error result, never a crash; an endless asker is stopped", async () => {
  const token = await signUp();
  await withSnapshot();
  await loadPack();
  env.DB.prepare = ((inner) => (sql) => {                                    // the pack table breaks mid-question
    if (/FROM pack_meta/.test(sql)) throw new Error("D1 broke");
    return inner(sql);
  })(env.DB.prepare);
  const seen = fakeAnthropic([[start(10), ...toolUse(0, "a", "box", { week: 99 }), ...toolUse(1, "b", "player", { name: "Theo Banks" }),
    ...end("tool_use", 5)], [start(10), ...textBlock(0, "Sorry."), ...end("end_turn", 5)]]);
  const ev = await events(await call("/chat", { manager: "Marcus", token, message: "box?" }));
  await Promise.all(waits);
  const res = seen[1].messages.at(-1).content;
  assert.equal(res[0].is_error, true); assert.match(res[0].content, /no box score for week 99/);
  assert.equal(res[1].is_error, true); assert.equal(res[1].content, "the lookup failed");   // never the internal error
  assert.equal(ev.at(-1).event, "done");
  // a model that keeps asking: stopped after maxRounds calls, with an error event
  const always = [start(1), ...toolUse(0, "x", "search", { text: "a b" }), ...end("tool_use", 1)];
  const seen2 = fakeAnthropic([always]);
  const ev2 = await events(await call("/chat", { manager: "Marcus", token, message: "loop?" }));
  await Promise.all(waits);
  assert.equal(seen2.length, LIMITS.maxRounds);
  assert.equal(ev2.at(-1).event, "error"); assert.match(ev2.at(-1).data.error, /kept looking things up/);
});

test("the loop: a failed second call ends with an error event; usage of the first round is kept", async () => {
  const token = await signUp();
  await withSnapshot();
  await loadPack();
  let n = 0;
  globalThis.fetch = async () => {
    n++;
    if (n === 1) return new Response(sse([start(700), ...textBlock(0, "Checking."), ...toolUse(1, "a", "player", { name: "Theo Banks" }), ...end("tool_use", 40)]), { status: 200 });
    return new Response(JSON.stringify({ error: { type: "overloaded_error", message: "secret" } }), { status: 529 });
  };
  const r = await call("/chat", { manager: "Marcus", token, message: "q" });
  const raw = await r.clone().text();
  const ev = await events(r);
  await Promise.all(waits);
  assert.equal(ev.at(-1).event, "error"); assert.match(ev.at(-1).data.error, /overloaded_error/);
  assert.ok(!raw.includes("secret"));
  assert.equal(env.DB.raw.prepare("SELECT input_tokens FROM usage").get().input_tokens, 700);
});

test("the snapshot's extra free agents stay out of the prompt and feed free_agents", async () => {
  const token = await signUp();
  await withSnapshot({ ...SNAP, free_agents_more: [{ player: "Deep Guy", positions: ["C"], projected_fppg: 33 }] });
  const stored = await env.KV.get("snapshot");
  assert.ok(!stored.includes("Deep Guy") && stored.includes("Sam Free"));
  assert.equal(JSON.parse(await env.KV.get("snapshot_more"))[0].player, "Deep Guy");
  const meta = (await env.KV.getWithMetadata("snapshot")).metadata;
  assert.equal(meta.run, "gh-1-1");
  await loadPack();
  const seen = fakeAnthropic([[start(1), ...toolUse(0, "f", "free_agents", { position: "C" }), ...end("tool_use", 1)],
    [start(1), ...textBlock(0, "Deep Guy."), ...end("end_turn", 1)]]);
  await events(await call("/chat", { manager: "Marcus", token, message: "centers?" }));
  await Promise.all(waits);
  assert.ok(!seen[0].system[1].text.includes("Deep Guy"));
  assert.match(seen[1].messages.at(-1).content[0].content, /Deep Guy/);
  // /history gives the page the hub's colours for the charts
  const [s, h] = await jsonOf(await call("/history", { manager: "Marcus", token }));
  assert.equal(s, 200); assert.deepEqual(h.slots, SNAP.league.slots);
});

test("moveBreakpoint keeps one breakpoint on the newest tool results", () => {
  const m = [{ role: "user", content: "q" }, { role: "assistant", content: [{ type: "text", text: "a" }] },
    { role: "user", content: [{ type: "tool_result", tool_use_id: "1", content: "r", cache_control: { type: "ephemeral" } }] },
    { role: "assistant", content: [{ type: "text", text: "b" }] },
    { role: "user", content: [{ type: "tool_result", tool_use_id: "2", content: "r" }, { type: "tool_result", tool_use_id: "3", content: "r" }] }];
  moveBreakpoint(m);
  assert.equal(m[2].content[0].cache_control, undefined);
  assert.deepEqual(m[4].content[1].cache_control, { type: "ephemeral" });
  assert.equal(m[4].content[0].cache_control, undefined);
});
