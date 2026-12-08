// GM5 (claude/HANDOFF_GM5_NICKS_GM_MOVES_IN_2026-12-07.md; design s.8 phase (c)): Nick's GM moves into the hub.
// The journal reaches the commissioner's GM only (its own KV key; his uncached block; a sentinel line in no other
// manager's prompt, no route's answer to another manager and no log line); the push refuses any other manager;
// propose_journal in his tool list only, live whatever MOVES_LIVE says; Save is GM4's receipt and apply (entry.yml,
// the id only), with no post; a journal row is never in a GM's pending list and never a move's; the callback's
// refused; the line blanked once settled; the page's pure parts; the prompt's GM5 lines (the desk GM's habits).
// Made-up league (Marcus, Tyler, Dana, Jordan; Marcus is the commissioner here). node --test; node:sqlite plays D1.
import { test, beforeEach } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { DatabaseSync } from "node:sqlite";

import worker, { normInvite, sha256, buildRequest, commissioner, journalFor, pendingReceipts } from "../src/index.js";
import { CODE_RE } from "../src/moves.js";
import { GENERAL, managerBlock, COMMISSIONER_HABITS } from "../src/prompt.js";
import { normJournal, JournalRefused, journalText, JOURNAL_RULES, JOURNAL_DEF, JOURNAL_PROMPT_CHARS, journalKey,
  JOURNAL_VALID_S } from "../src/journal.js";
import { deriveKeys, newSalt } from "../public/client_crypto.js";
import { cardTurn, parseCard, cardText } from "../public/pricing.js";
import { journalCardView, journalOutcome, journalCardText, savedText } from "../public/journal.js";

const SCHEMA = readFileSync(new URL("../schema.sql", import.meta.url), "utf8");
const M0005 = readFileSync(new URL("../migrations/0005_moves.sql", import.meta.url), "utf8");
const MGRS = ["Marcus", "Tyler", "Dana", "Jordan"];
const CHAT = "AAAAAAAAAAAAAAAAAAAAAA";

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
    DAILY_PRICINGS: "3", ANTHROPIC_API_KEY: "sk-test-key", UPLOAD_TOKEN: "up-test-token",
    GITHUB_DISPATCH_TOKEN: "ghp-test-dispatch", GITHUB_REPO: "nickrolen/newsletter-state", GITHUB_WORKFLOW: "ask.yml",
    GITHUB_MOVE_WORKFLOW: "entry.yml", GITHUB_REF: "main", MOVES_LIVE: "false", COMMISSIONER: "Marcus" };
  waits = [];
});

async function call(path, body, { origin = "https://gm.test", headers = {}, method = "POST" } = {}) {
  const h = { "Content-Type": "application/json", "CF-Connecting-IP": "198.51.100.7", ...headers };
  if (origin) h.Origin = origin;
  const text = method === "GET" ? undefined : JSON.stringify(body);
  if (text !== undefined) h["Content-Length"] = String(Buffer.byteLength(text));
  return worker.fetch(new Request(`https://gm.test${path}`, { method, headers: h, body: text }), env, ctx);
}
const jsonOf = async (r) => [r.status, await r.json()];
const runner = { origin: null, headers: { Authorization: "Bearer up-test-token" } };
const getJob = (id, o = runner) => call(`/move_job/${id}`, null, { ...o, method: "GET" });
const post = (path, b, o = runner) => call(path, b, o);

const tokens = {};
async function signUp(manager = "Marcus") {
  const code = `K7Q2-M9XA-${manager.slice(0, 4).toUpperCase().padEnd(4, "X")}`;
  env.DB.raw.prepare("INSERT INTO invites (code_hash, manager, created_at, expires_at) VALUES (?, ?, ?, ?)")
    .run(await sha256(normInvite(code)), manager, "now", Math.floor(Date.now() / 1000) + 3600);
  const salt = newSalt();
  const { token } = await deriveKeys("correct horse battery " + manager, salt, 1000);
  const [s] = await jsonOf(await call("/claim", { manager, invite: code, salt, verifier: token }));
  assert.equal(s, 200);
  tokens[manager] = token;
  return token;
}
const SNAP = { schema: 1, built_at: "2026-12-07T06:04:00-08:00", run: { id: "gh-1-1", label: "the 6:04 AM run" },
  league: { week: 7, move: { kind: "chat", effective: "2026-12-14", budget_week: 7, weeks: [8, 9] } },
  ledger: { last_entry: 40, gm_receipts: [] }, teams: { Marcus: {}, Tyler: {}, Dana: {}, Jordan: {} } };
async function withSnapshot(snap = SNAP) {
  const [s] = await jsonOf(await call("/snapshot", snap, runner));
  assert.equal(s, 200);
}

function fakeNet({ github = 204, rounds = [] } = {}) {
  const seen = { github: [], anthropic: [], rounds, base: 0 };
  globalThis.fetch = async (url, init) => {
    if (String(url).startsWith("https://api.github.com/")) {
      seen.github.push({ url: String(url), body: JSON.parse(init.body) });
      const st = typeof github === "function" ? github() : github;
      return new Response(st === 204 ? null : JSON.stringify({ message: "secret detail" }), { status: st });
    }
    const body = JSON.parse(init.body);
    seen.anthropic.push(structuredClone(body));
    const rs = seen.rounds;
    const ev = rs[Math.min(seen.anthropic.length - 1 - seen.base, rs.length - 1)] || [];
    return new Response(sse(ev), { status: 200, headers: { "content-type": "text/event-stream" } });
  };
  return seen;
}
function sse(events) {
  const text = events.map((e) => `event: ${e.type}\ndata: ${JSON.stringify(e)}\n\n`).join("");
  return new ReadableStream({ start(c) { c.enqueue(new TextEncoder().encode(text)); c.close(); } });
}
const start = { type: "message_start", message: { usage: { input_tokens: 5, cache_read_input_tokens: 0, cache_creation_input_tokens: 0, output_tokens: 1 } } };
const toolUse = (i, id, name, input) => [{ type: "content_block_start", index: i, content_block: { type: "tool_use", id, name, input: {} } },
  { type: "content_block_delta", index: i, delta: { type: "input_json_delta", partial_json: JSON.stringify(input) } },
  { type: "content_block_stop", index: i }];
const textBlock = (i, t) => [{ type: "content_block_start", index: i, content_block: { type: "text", text: "" } },
  { type: "content_block_delta", index: i, delta: { type: "text_delta", text: t } }, { type: "content_block_stop", index: i }];
const end = (reason) => [{ type: "message_delta", delta: { stop_reason: reason }, usage: { output_tokens: 3 } }, { type: "message_stop" }];
async function events(r) {
  const text = await r.text();
  return text.trim().split("\n\n").map((b) => { const [e, d] = b.split("\n"); return { event: e.slice(7), data: JSON.parse(d.slice(6)) }; });
}
const row = (id) => env.DB.raw.prepare("SELECT * FROM moves WHERE id = ?").get(id);

// The GM proposes a move in Marcus's chat; returns the events and the move id.
async function propose(manager, move, seen) {
  const before = seen.anthropic.length;
  seen.rounds = proposeRounds(move);
  seen.base = before;
  const r = await call("/chat", { manager, token: tokens[manager], chat_id: CHAT, message: "do it", turns: [] });
  assert.equal(r.status, 200);
  const evs = await events(r);
  await Promise.all(waits);
  const mv = evs.find((e) => e.event === "move");
  return { evs, mid: mv?.data?.mid, sent: seen.anthropic.slice(before) };
}
const proposeRounds = (move) => [[start, ...toolUse(0, "m1", "propose_move", { move, why: "he asked" }), ...end("tool_use")],
  [start, ...textBlock(0, "Checking it now."), ...end("end_turn")]];

// What the check job posts back (gm_moves.check's shape; tests/test_gm4_moves.py pins the real one).
function checked(manager, text, players, adds, extra = {}) {
  return { verdict: "ok", kind: "move", manager, text, body: text.replace(/^\w+ move: /, ""), what: "claim, joins Mon 12-14",
    when: "joins Mon 12-14 · uses your week-7 add (0 left)",
    post_body: `${manager}: ${text.replace(/^\w+ move: /, "")} (claim, joins Mon 12-14)`, joins: "2026-12-14", claim_week: 7,
    window_week: 8, adds, adds_left: 0, il_slot: [], players, warnings: [], checks: [], pending_seen: [], pending_skipped: [],
    checked_at: new Date().toISOString(), valid_until: new Date(Date.now() + VALID_S * 1000).toISOString(), ...extra };
}
async function runCheck(id, res) {
  const [s, j] = await jsonOf(await getJob(id));
  assert.equal(s, 200); assert.equal(j.purpose, "check");
  const [s2, b] = await jsonOf(await post("/move_checked", { job: id, verdict: res.verdict, result: res }));
  assert.equal(s2, 200, JSON.stringify(b));
  return j;
}
const status = async (m) => jsonOf(await call("/move_status", { manager: m, token: tokens[m] }));
const confirm = async (m, id) => jsonOf(await call("/move_confirm", { manager: m, token: tokens[m], move: id }));


const SENTINEL = "Zebra-Quokka-7731 sentinel";
const JLINES = [
  `- 2026-12-07 14:14 Pacific · [decision] · Nick · ${SENTINEL}: hold the stash all week (GM #K7Q2)`,
  "- 2026-12-01 08:00 Pacific · [trade] · Nick · Offered a guard for a big (#5)",
];
const pushJournal = (b, o = runner) => call("/journal", b, o);
const save = async (m, id) => jsonOf(await call("/journal_save", { manager: m, token: tokens[m], move: id }));
const journalRounds = (line) => [[start, ...toolUse(0, "j1", "propose_journal", { line }), ...end("tool_use")],
  [start, ...textBlock(0, "Here's the line."), ...end("end_turn")]];
async function offer(manager, line, seen) {
  const before = seen.anthropic.length;
  seen.rounds = journalRounds(line);
  seen.base = before;
  const r = await call("/chat", { manager, token: tokens[manager], chat_id: CHAT, message: "journal that", turns: [] });
  assert.equal(r.status, 200);
  const evs = await events(r);
  await Promise.all(waits);
  return { evs, mid: evs.find((e) => e.event === "journal")?.data?.mid, sent: seen.anthropic.slice(before) };
}
function quiet() {                       // every console line the Worker writes, for the "no log line" check
  const lines = [];
  const keep = { log: console.log, error: console.error, warn: console.warn, info: console.info };
  for (const k of Object.keys(keep)) console[k] = (...a) => { lines.push(a.map(String).join(" ")); };
  return { lines, restore: () => Object.assign(console, keep) };
}

// ------------------------------------------------------------------ the pure parts

test("normJournal: one line, \"Journal:\", the characters a line can hold; everything else is the engine's", () => {
  assert.equal(normJournal("Journal: [decision] No Duren in his first few weeks back"), "Journal: [decision] No Duren in his first few weeks back");
  assert.equal(normJournal("  journal:   Garrett asked about Siakam: wants a C back "), "Journal: Garrett asked about Siakam: wants a C back");
  assert.equal(normJournal("Journal: [plan] the tag is the engine's call"), "Journal: [plan] the tag is the engine's call");   // gm_journal.parse refuses it at the apply
  for (const [bad, why] of [["", /no line/], ["No Duren", /starts "Journal:"/], ["Journal:", /no text/], ["Journal: a\nb", /one line/],
    ["Journal: " + "x".repeat(260), /limited to 256/], [42, /no line/], ["Journal: a\u0001b", /one line/]]) {
    assert.throws(() => normJournal(bad), (e) => e instanceof JournalRefused && why.test(e.message), String(bad).slice(0, 20));
  }
});

test("journalText: newest first up to the cap, how many older ones; not pushed yet; none yet", () => {
  assert.match(journalText("Nick", null), /^Nick's journal \(his own entries; quote it, never present your suggestion as his decision\): it hasn't reached you yet/);
  assert.match(journalText("Nick", { lines: [], built_at: null }), /: no entries yet\.$/);
  const t = journalText("Nick", { lines: JLINES, built_at: "2026-12-07T14:20:00-08:00" });
  assert.ok(t.startsWith("Nick's journal (his own entries; quote it, never present your suggestion as his decision), newest first (as of 2026-12-07T14:20:00-08:00):\n"));
  assert.ok(t.indexOf(JLINES[0]) < t.indexOf(JLINES[1]) && !/older/.test(t));
  const many = Array.from({ length: 60 }, (_, i) => `- 2026-11-${String(30 - (i % 28)).padStart(2, "0")} 08:00 Pacific · Nick · entry number ${i} with some words in it to fill (#${100 - i})`);
  const c = journalText("Nick", { lines: many, built_at: null });
  const shown = many.filter((l) => c.includes(l)).length;
  assert.ok(shown > 5 && shown < 60);
  assert.deepEqual(many.slice(0, shown).every((l) => c.includes(l)), true);        // the newest ones, in order
  assert.ok(c.split("\n").slice(1, -1).join("\n").length <= JOURNAL_PROMPT_CHARS);
  assert.match(c, new RegExp(`\\(${60 - shown} older entries aren't shown here\\.\\)$`));
  assert.match(journalText("Nick", { lines: many.slice(0, shown + 1), built_at: null }), /\(1 older entry isn't shown here\.\)$/);
});

test("managerBlock: the commissioner's habits, his journal's rules and his journal for him only; never a default name", () => {
  const j = journalText("Marcus", { lines: JLINES, built_at: null });
  const his = managerBlock("Marcus", "2026-12-07", "Marcus", 3, "", j);
  assert.ok(his.includes(COMMISSIONER_HABITS) && his.includes(JOURNAL_RULES) && his.includes(SENTINEL));
  assert.match(his, /He lives in Phoenix: give times in Phoenix time, with Pacific \(the league's clock\) in brackets\./);
  assert.match(his, /With him, be direct and technical; plain language when he asks\./);
  assert.ok(his.indexOf(JOURNAL_RULES) < his.indexOf(SENTINEL));
  const other = managerBlock("Tyler", "2026-12-07", "Marcus", 3, "", j);              // even if a caller passed it
  assert.ok(!other.includes(SENTINEL) && !other.includes("journal") && !other.includes("Phoenix"));
  assert.ok(!managerBlock("Marcus", "2026-12-07", null, 3, "", j).includes(SENTINEL));
  assert.match(JOURNAL_RULES, /never present your own suggestion as his decision/i);
  assert.match(JOURNAL_RULES, /Never say it's saved until the card says so/);
});

test("GENERAL (GM5): the desk GM's habits every GM shares", () => {
  assert.match(GENERAL, /A pricing's steps are priced in order, each after the ones before it, so the steps' changes add up to the whole plan\./);
  assert.match(GENERAL, /When the engine calls a change within the noise \(or flat\), never call it a gain\./);
  assert.match(GENERAL, /Playoff Champion odds move only through the bracket weeks' points, and the Cup isn't priced/);
  assert.match(GENERAL, /After he makes a move in Yahoo, the snapshot and a pricing still show his old roster until a run syncs Yahoo/);
  assert.match(GENERAL, /Pricing a trade \(propose_trade\)/);                                   // G2 replaced "doesn't price trades yet"
  assert.match(GENERAL, /You can still reason from the snapshot about what another manager needs/);
  assert.match(GENERAL, /When you need to ask him something, ask one question at a time\./);
  assert.match(GENERAL, /Show the exact moves, in order, with what each does, before anything he'll act on\./);
  assert.ok(!/journal/i.test(GENERAL));                    // the journal is never in the shared, cached block
  for (const x of [/PROJECT_BRIEF/, /STATUS/, /lore/i, /GM_JOURNAL/]) assert.ok(!x.test(GENERAL));
});

test("commissioner(): COMMISSIONER when it's a manager; unset: nobody; anyone else: an error", () => {
  assert.equal(commissioner(env), "Marcus");
  assert.equal(commissioner({ ...env, COMMISSIONER: "" }), null);
  assert.throws(() => commissioner({ ...env, COMMISSIONER: "Pat" }), /COMMISSIONER is not one of MANAGERS/);
  const wrangler = readFileSync(new URL("../wrangler.toml", import.meta.url), "utf8");
  assert.match(wrangler, /^COMMISSIONER = "Nick"$/m);
});

// ------------------------------------------------------------------ the read

test("the push: the upload token, no browser, the commissioner's only, to its own key (never the snapshot's)", async () => {
  await withSnapshot();
  const snapBefore = await env.KV.get("snapshot");
  assert.equal((await pushJournal({ manager: "Marcus", lines: JLINES }, { origin: null, headers: { Authorization: "Bearer nope" } })).status, 401);
  assert.equal((await pushJournal({ manager: "Marcus", lines: JLINES }, { origin: "https://gm.test", headers: runner.headers })).status, 403);
  const [s1, e1] = await jsonOf(await pushJournal({ manager: "Tyler", lines: JLINES }));
  assert.equal(s1, 403); assert.match(e1.error, /commissioner's only/); assert.ok(!JSON.stringify(e1).includes(SENTINEL));
  assert.equal(await env.KV.get(journalKey("Tyler")), null);
  for (const lines of [null, "x", [1], [""], ["a\nb"], ["x".repeat(1001)]]) {
    const [s, e] = await jsonOf(await pushJournal({ manager: "Marcus", lines }));
    assert.equal(s, 400); assert.equal(e.error, "bad journal lines");
  }
  const save0 = env.COMMISSIONER;
  env.COMMISSIONER = "";
  assert.equal((await pushJournal({ manager: "Marcus", lines: JLINES })).status, 503);
  env.COMMISSIONER = save0;
  const [s, b] = await jsonOf(await pushJournal({ manager: "Marcus", lines: JLINES, built_at: "2026-12-07T14:20:00-08:00" }));
  assert.equal(s, 200); assert.deepEqual(b, { stored: 2, chars: JLINES[0].length + JLINES[1].length });
  assert.ok(!JSON.stringify(b).includes(SENTINEL));
  assert.deepEqual(JSON.parse(await env.KV.get(journalKey("Marcus"))), { lines: JLINES, built_at: "2026-12-07T14:20:00-08:00" });
  assert.equal(await env.KV.get("snapshot"), snapBefore);                    // the shared snapshot is untouched
  assert.ok(!(await env.KV.get("snapshot")).includes(SENTINEL));
  assert.equal(await journalFor(env, "Tyler"), "");
  assert.ok((await journalFor(env, "Marcus")).includes(SENTINEL));
});

test("a sentinel line is in the commissioner's prompt only: no other prompt, no route's answer to another manager, no log line", async () => {
  for (const m of ["Marcus", "Tyler", "Dana"]) await signUp(m);
  await withSnapshot();
  const log = quiet();
  try {
    assert.equal((await pushJournal({ manager: "Marcus", lines: JLINES, built_at: "2026-12-07T14:20:00-08:00" })).status, 200);
    const seen = fakeNet({ rounds: [[start, ...textBlock(0, "Fine."), ...end("end_turn")]] });
    for (const m of ["Marcus", "Tyler", "Dana"]) {
      const r = await call("/chat", { manager: m, token: tokens[m], chat_id: CHAT, message: "What's in my journal?", turns: [] });
      assert.equal(r.status, 200);
      assert.ok(!(await r.text()).includes(SENTINEL));
      await Promise.all(waits);
    }
    const [nick, tyler, dana] = seen.anthropic;
    // his: in the uncached third block only, never the cached two
    assert.ok(nick.system[2].text.includes(SENTINEL) && !nick.system[2].cache_control);
    assert.ok(!nick.system[0].text.includes(SENTINEL) && !nick.system[1].text.includes(SENTINEL));
    assert.ok(nick.system[2].text.includes(JOURNAL_RULES));
    for (const req of [tyler, dana]) {
      const all = JSON.stringify(req);
      assert.ok(!all.includes(SENTINEL) && !all.includes("propose_journal") && !all.includes(JOURNAL_RULES.slice(0, 40)));
    }
    // the other three share one cached prefix (tools + the first two blocks); his is his own
    const prefix = (q) => JSON.stringify([q.tools, q.system[0], q.system[1]]);
    assert.equal(prefix(tyler), prefix(dana));
    assert.notEqual(prefix(nick), prefix(tyler));
    assert.deepEqual(nick.tools.map((t) => t.name).filter((n) => n === "propose_journal"), ["propose_journal"]);
    assert.ok(!tyler.tools.some((t) => t.name === "propose_journal"));
    // no route answers another manager with it
    for (const [path, extra] of [["/history", {}], ["/chats", {}], ["/move_status", {}], ["/price_status", {}]]) {
      const r = await call(path, { manager: "Tyler", token: tokens.Tyler, ...extra });
      assert.ok(!(await r.text()).includes(SENTINEL), path);
    }
    for (const path of ["/health", "/config"]) {
      const r = await call(path, null, { method: "GET" });
      assert.ok(!(await r.text()).includes(SENTINEL), path);
    }
  } finally { log.restore(); }
  assert.ok(!log.lines.some((l) => l.includes(SENTINEL)), "a log line carried the journal");
});

// ------------------------------------------------------------------ the write

test("propose_journal: the commissioner's tool, live with moves off; a card that waits for his Save; no check job", async () => {
  await signUp("Marcus"); await signUp("Tyler");
  await withSnapshot();
  const seen = fakeNet();
  const p = await offer("Marcus", "Journal: [decision] Hold the stash all week", seen);
  assert.match(p.mid, /^[A-Za-z0-9_-]{22}$/);
  assert.deepEqual(p.evs.find((e) => e.event === "journal").data, { mid: p.mid, text: "Journal: [decision] Hold the stash all week" });
  assert.equal(seen.github.length, 0);                                   // no check job
  const r = row(p.mid);
  assert.equal(r.kind, "journal"); assert.equal(r.state, "checked"); assert.equal(r.manager, "Marcus"); assert.equal(r.chat_id, CHAT);
  assert.ok(r.valid_until >= Math.floor(Date.now() / 1000) + JOURNAL_VALID_S - 5);
  const res = p.sent[1].messages.at(-1).content[0];
  assert.match(res.content, /He taps Save .* or Cancel\. Never say it's saved until the card says so\./);
  // moves are off: his status still shows his journal card (live false); Tyler's shows nothing
  const [, st] = await status("Marcus");
  assert.equal(st.live, false); assert.deepEqual(st.moves.map((v) => [v.id, v.kind, v.state]), [[p.mid, "journal", "checked"]]);
  assert.deepEqual((await status("Tyler"))[1], { live: false, moves: [] });
  // a bad shape is refused on the spot, in the tool result; nothing stored
  const bad = await offer("Marcus", "No Duren", seen);
  assert.equal(bad.mid, undefined);
  assert.match(bad.sent[1].messages.at(-1).content[0].content, /Not proposed: a journal line starts "Journal:"/);
  // another manager's GM can't (a forged tool call: the tool isn't in his list)
  const t = await offer("Tyler", "Journal: Tyler's note", seen);
  assert.equal(t.mid, undefined);
  assert.match(t.sent[1].messages.at(-1).content[0].content, /the journal is the commissioner's only/);
  assert.equal(env.DB.raw.prepare("SELECT COUNT(*) n FROM moves WHERE manager = 'Tyler'").get().n, 0);
});

test("one proposal an answer: a journal line and a pricing never share an answer", async () => {
  await signUp("Marcus");
  await withSnapshot();
  const seen = fakeNet();
  seen.rounds = [[start, ...toolUse(0, "j1", "propose_journal", { line: "Journal: one" }),
    ...toolUse(1, "j2", "propose_journal", { line: "Journal: two" }), ...end("tool_use")],
  [start, ...textBlock(0, "Done."), ...end("end_turn")]];
  const r = await call("/chat", { manager: "Marcus", token: tokens.Marcus, chat_id: CHAT, message: "x", turns: [] });
  const evs = await events(r);
  await Promise.all(waits);
  assert.equal(evs.filter((e) => e.event === "journal").length, 1);
  assert.match(seen.anthropic[1].messages.at(-1).content[1].content, /One proposal an answer/);
});

test("Save: the receipt (a code, this Worker's time), entry.yml with the id only; the commissioner only; a move route refuses it", async () => {
  await signUp("Marcus"); await signUp("Tyler");
  await withSnapshot();
  const seen = fakeNet();
  const p = await offer("Marcus", "Journal: [goal] Finish 2nd at worst", seen);
  // not a move: move_confirm and move_check don't know it; Tyler can't save or cancel it
  assert.equal((await jsonOf(await call("/move_confirm", { manager: "Marcus", token: tokens.Marcus, move: p.mid })))[0], 403);   // moves off
  env.MOVES_LIVE = "true";
  assert.equal((await jsonOf(await call("/move_confirm", { manager: "Marcus", token: tokens.Marcus, move: p.mid })))[0], 404);
  assert.equal((await jsonOf(await call("/move_check", { manager: "Marcus", token: tokens.Marcus, move: p.mid, chat_id: CHAT })))[0], 404);
  env.MOVES_LIVE = "false";
  assert.equal((await save("Tyler", p.mid))[0], 403);
  const [s, b] = await save("Marcus", p.mid);
  assert.equal(s, 200, JSON.stringify(b));
  assert.equal(b.move.state, "confirmed"); assert.match(b.move.code, CODE_RE); assert.equal(b.move.kind, "journal");
  const r = row(p.mid);
  assert.ok(Math.abs(r.confirmed_ms - Date.now()) < 5000); assert.equal(r.confirmed_at, new Date(r.confirmed_ms).toISOString());
  assert.equal(seen.github.length, 1);
  assert.equal(seen.github[0].url, "https://api.github.com/repos/nickrolen/newsletter-state/actions/workflows/entry.yml/dispatches");
  assert.deepEqual(seen.github[0].body, { ref: "main", inputs: { move: p.mid } });     // the id, never the line
  const [s2, e2] = await save("Marcus", p.mid);
  assert.equal(s2, 409); assert.match(e2.error, new RegExp(`already saved \\(GM #${b.move.code}\\)`));
  // an expired card: refused
  const q = await offer("Marcus", "Journal: later", seen);
  env.DB.raw.prepare("UPDATE moves SET valid_until = ? WHERE id = ?").run(Math.floor(Date.now() / 1000) - 1, q.mid);
  const [s3, e3] = await save("Marcus", q.mid);
  assert.equal(s3, 409); assert.match(e3.error, /expired: ask your GM again/);
  // Cancel works as a move's does
  const c = await offer("Marcus", "Journal: never mind", seen);
  const [s4, b4] = await jsonOf(await call("/move_cancel", { manager: "Marcus", token: tokens.Marcus, move: c.mid }));
  assert.equal(s4, 200); assert.equal(b4.move.state, "cancelled");
  // with no dispatch token: refused, nothing confirmed
  const d = await offer("Marcus", "Journal: one more", seen);
  delete env.GITHUB_DISPATCH_TOKEN;
  assert.equal((await save("Marcus", d.mid))[0], 503);
  assert.equal(row(d.mid).state, "checked");
});

test("a journal receipt: never in a GM's pending list, never a move's conflict; the runner applies it; the callback's states", async () => {
  await signUp("Marcus"); await signUp("Tyler");
  await withSnapshot();
  const seen = fakeNet();
  const p = await offer("Marcus", "Journal: [watch] Chet Holmgren's return date", seen);
  const [, b] = await save("Marcus", p.mid);
  const code = b.move.code;
  env.MOVES_LIVE = "true";
  assert.deepEqual(await pendingReceipts(env, null), []);
  seen.rounds = [[start, ...textBlock(0, "Fine."), ...end("end_turn")]]; seen.base = seen.anthropic.length;
  await call("/chat", { manager: "Tyler", token: tokens.Tyler, chat_id: CHAT, message: "anything pending?", turns: [] }).then((r) => r.text());
  await Promise.all(waits);
  assert.ok(!JSON.stringify(seen.anthropic.at(-1)).includes(code) && !JSON.stringify(seen.anthropic.at(-1)).includes("return date"));
  // the runner: a receipt to apply (kind journal), and in the catch-up list
  const [sj, j] = await jsonOf(await getJob(p.mid));
  assert.equal(sj, 200);
  assert.deepEqual({ purpose: j.purpose, kind: j.kind, code: j.code, manager: j.manager, text: j.text },
    { purpose: "apply", kind: "journal", code, manager: "Marcus", text: "Journal: [watch] Chet Holmgren's return date" });
  const [, rc] = await jsonOf(await call("/move_receipts", null, { ...runner, method: "GET" }));
  assert.deepEqual(rc.receipts.map((x) => [x.id, x.kind]), [[p.mid, "journal"]]);
  // applied: final, and the line leaves D1 (the file has it)
  assert.equal((await jsonOf(await post("/move_applied", { move: p.mid, verdict: "applied" })))[0], 200);
  assert.equal(row(p.mid).state, "applied"); assert.equal(row(p.mid).text, "");
  const [, st] = await status("Marcus");
  const v = st.moves.find((x) => x.id === p.mid);
  assert.equal(journalCardView({ mid: p.mid, text: "Journal: [watch] Chet Holmgren's return date" }, v).note, savedText(code));
  assert.equal(savedText(code), `Saved to your journal: GM #${code}.`);
  assert.equal((await jsonOf(await post("/move_applied", { move: p.mid, verdict: "refused", reason: "x" })))[1].stored, "applied");
  // refused (gm_journal.parse's words): final, the line gone; "refused" is a journal's only
  const q = await offer("Marcus", "Journal: [plan] nope", seen);
  await save("Marcus", q.mid);
  const [s5, b5] = await jsonOf(await post("/move_applied", { move: q.mid, verdict: "refused", reason: "[plan] is not a tag (decision, goal, trade, watch, note)." }));
  assert.equal(s5, 200); assert.equal(b5.stored, "refused");
  assert.equal(row(q.mid).state, "refused"); assert.equal(row(q.mid).text, "");
  const [, st2] = await status("Marcus");
  const v2 = st2.moves.find((x) => x.id === q.mid);
  assert.equal(journalCardView({ mid: q.mid, text: "Journal: [plan] nope" }, v2).reason, "Not saved: [plan] is not a tag (decision, goal, trade, watch, note).");
  assert.equal((await jsonOf(await post("/move_applied", { move: q.mid, verdict: "applied" })))[1].stored, "refused");
  // a move can't be "refused" at the apply
  env.DB.raw.prepare("INSERT INTO moves (id, manager, kind, text, state, created, code, confirmed_ms, confirmed_at) VALUES (?, 'Tyler', 'move', 'Tyler move: +A', 'confirmed', 1, 'ZZZZ', ?, 'x')")
    .run("M".repeat(22), Date.now());
  assert.equal((await jsonOf(await post("/move_applied", { move: "M".repeat(22), verdict: "refused" })))[0], 400);
  // a journal receipt is never a move's conflict (Tyler's move on the same day isn't made stale by it)
  assert.equal(env.DB.raw.prepare("SELECT COUNT(*) n FROM move_players WHERE move_id = ?").get(p.mid).n, 0);
});

// ------------------------------------------------------------------ the page's parts

test("the journal card: Save / Cancel, Saving, Saved, Not saved, expired; its outcome and what the GM sees", () => {
  const card = { kind: "journal", mid: "A".repeat(22), text: "Journal: [decision] Hold the stash" };
  const now = 1_800_000_000;
  let v = journalCardView(card, { state: "checked", expires: now + 60, text: card.text }, null, now);
  assert.deepEqual([v.head, v.text, v.buttons], ["Save to your journal?", card.text, ["cancel", "save"]]);
  v = journalCardView(card, { state: "confirmed", code: "K7Q2", text: card.text }, null, now);
  assert.deepEqual([v.head, v.spin, v.note], ["Saving", true, "About a minute."]);
  const applied = { state: "applied", code: "K7Q2", confirmed_ms: 1765145640000, text: "" };
  v = journalCardView(card, applied, null, now);
  assert.deepEqual([v.text, v.note, v.buttons], [card.text, "Saved to your journal: GM #K7Q2.", []]);
  v = journalCardView(card, { state: "refused", reason: "[plan] is not a tag", text: "" }, null, now);
  assert.equal(v.reason, "Not saved: [plan] is not a tag.");
  v = journalCardView(card, { state: "checked", expires: now - 1, text: card.text }, null, now);
  assert.equal(v.reason, "Not saved: this card expired. Ask your GM again."); assert.deepEqual(v.buttons, []);
  assert.equal(journalCardView(card, { state: "cancelled" }, null, now).head, "Cancelled");
  // outcomes (stored once, encrypted) and what the GM reads
  const out = journalOutcome(card, applied);
  assert.deepEqual(out, { kind: "jdone", mid: card.mid, text: card.text, state: "saved", code: "K7Q2", at: 1765145640000 });
  assert.equal(journalCardView(card, null, out, now).note, "Saved to your journal: GM #K7Q2.");
  assert.equal(journalOutcome(card, { state: "checked" }), null);
  assert.equal(journalOutcome(card, { state: "confirmed", code: "K7Q2" }), null);
  assert.equal(journalOutcome(card, { state: "refused", reason: "why" }).state, "refused");
  assert.equal(journalCardText(card), "[Offered a journal line: Journal: [decision] Hold the stash]");
  assert.equal(journalCardText(out), "[He saved it to his journal (GM #K7Q2): Journal: [decision] Hold the stash]");
  assert.equal(journalCardText({ kind: "jdone", text: "Journal: x", state: "refused", reason: "why" }), "[Not saved to his journal (Journal: x): why]");
  // the chat's card format carries both kinds; the GM sees them as text
  assert.deepEqual(parseCard(cardTurn(card)), card);
  assert.deepEqual(parseCard(cardTurn(out)), out);
  assert.equal(cardText(out), journalCardText(out));
  // the page: the journal event draws the card; Save posts /journal_save; polling while it's saving
  const js = readFileSync(new URL("../public/app.js", import.meta.url), "utf8");
  assert.match(js, /} else if \(ev === "journal"\) \{/);
  assert.match(js, /await api\("\/journal_save", \{ manager: who\.manager, token: who\.token, move: c\.mid \}\)/);
  assert.match(js, /v\.kind === "journal" && v\.state === "confirmed"/);
  assert.ok(!/group chat/i.test(readFileSync(new URL("../public/journal.js", import.meta.url), "utf8").split("\n").filter((l) => !l.startsWith("//")).join("\n")));
});

test("the tool's text: in the commissioner's cached tool list, his words, Save only by his tap", () => {
  assert.equal(JOURNAL_DEF.name, "propose_journal");
  assert.deepEqual(JOURNAL_DEF.input_schema.required, ["line"]);
  assert.match(JOURNAL_DEF.description, /only HIS tap on Save writes it/);
  const a = buildRequest(env, "Marcus", "{}", [{ role: "user", content: "x" }], "2026-12-07", { journal: "J" });
  const b = buildRequest(env, "Tyler", "{}", [{ role: "user", content: "x" }], "2026-12-07", { journal: "J" });
  assert.equal(a.tools.at(-1).name, "propose_journal"); assert.ok(!b.tools.some((t) => t.name === "propose_journal"));
  assert.ok(a.system[2].text.endsWith("\n\nJ")); assert.ok(!b.system[2].text.includes("J\n") && !b.system[2].text.endsWith("J"));
});
