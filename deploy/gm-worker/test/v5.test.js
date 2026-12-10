// V5 (claude/HANDOFF_V5_TEAM_STATUS_2026-12-10.md; Nick 12-08): each manager's TEAM STATUS. propose_status is in
// every manager's tool list, live with moves off; the model gives the status word only and the Worker writes the entry
// from the SIGNED-IN manager ("Status: Tyler Rebuild"), so a forged manager in the tool call or the body never reaches a
// row; Save is GM4's receipt and apply (entry.yml with the id only); a status row is never in a GM's pending list, a
// move's conflict, /move_confirm or /move_check; the card's states; the snapshot's line; the page's pure parts.
// Made-up league (Marcus, Tyler, Dana, Jordan; Marcus is the commissioner here). node --test; node:sqlite plays D1.
import { test, beforeEach } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { DatabaseSync } from "node:sqlite";

import worker, { normInvite, sha256, buildRequest, pendingReceipts } from "../src/index.js";
import { CODE_RE } from "../src/moves.js";
import { GENERAL } from "../src/prompt.js";
import { normStatus, StatusRefused, statusText, statusOfText, adviceLine, STATUS_DEF, STATUS_RULES, STATUS_VALID_S,
  proposedText } from "../src/status.js";
import { deriveKeys, newSalt } from "../public/client_crypto.js";
import { cardTurn, parseCard, cardText } from "../public/pricing.js";
import { statusCardView, statusOutcome, statusCardText, savedText } from "../public/status.js";

const SCHEMA = readFileSync(new URL("../schema.sql", import.meta.url), "utf8");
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
const getJob = (id) => call(`/move_job/${id}`, null, { ...runner, method: "GET" });
const post = (path, b) => call(path, b, runner);

const tokens = {};
async function signUp(manager) {
  const code = `K7Q2-M9XA-${manager.slice(0, 4).toUpperCase().padEnd(4, "X")}`;
  env.DB.raw.prepare("INSERT INTO invites (code_hash, manager, created_at, expires_at) VALUES (?, ?, ?, ?)")
    .run(await sha256(normInvite(code)), manager, "now", Math.floor(Date.now() / 1000) + 3600);
  const salt = newSalt();
  const { token } = await deriveKeys("correct horse battery " + manager, salt, 1000);
  const [s] = await jsonOf(await call("/claim", { manager, invite: code, salt, verifier: token }));
  assert.equal(s, 200);
  tokens[manager] = token;
}
const ADVICE = { win_now: "Advice weighs this week and next, plus the rest of this season's weeks and his title odds; only his top 4 by keep chance are protected from drops.",
  balanced: "Advice as standard: this week and next, with a check that a move doesn't hurt his title odds.",
  rebuild: "Advice weighs this week and next, with a check that a move doesn't hurt his title odds; his top 6 by keep chance (his keeper candidates) are never dropped." };
const SNAP = { schema: 1, built_at: "2026-12-10T06:04:00-08:00", run: { id: "gh-1-1", label: "the 6:04 AM run" },
  league: { week: 7, move: { kind: "chat", effective: "2026-12-14", budget_week: 7, weeks: [8, 9] } },
  ledger: { last_entry: 40, gm_receipts: [] }, teams: { Marcus: {}, Tyler: {}, Dana: {}, Jordan: {} },
  team_status: { teams: { Marcus: { status: "balanced", label: "Balanced (not set)", set: false, since: null, day: null },
    Tyler: { status: "win_now", label: "Win-now", set: true, since: "2026-12-09T10:00:00-08:00", day: "12-09" },
    Dana: { status: "balanced", label: "Balanced (not set)", set: false, since: null, day: null },
    Jordan: { status: "balanced", label: "Balanced (not set)", set: false, since: null, day: null } }, advice: ADVICE } };
async function withSnapshot(snap = SNAP) {
  const [s] = await jsonOf(await call("/snapshot", snap, runner));
  assert.equal(s, 200);
}

function fakeNet({ github = 204 } = {}) {
  const seen = { github: [], anthropic: [], rounds: [], base: 0 };
  globalThis.fetch = async (url, init) => {
    if (String(url).startsWith("https://api.github.com/")) {
      seen.github.push({ url: String(url), body: JSON.parse(init.body) });
      return new Response(github === 204 ? null : "{}", { status: github });
    }
    seen.anthropic.push(structuredClone(JSON.parse(init.body)));
    const ev = seen.rounds[Math.min(seen.anthropic.length - 1 - seen.base, seen.rounds.length - 1)] || [];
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
const status = async (m) => jsonOf(await call("/move_status", { manager: m, token: tokens[m] }));
const save = async (m, id) => jsonOf(await call("/status_save", { manager: m, token: tokens[m], move: id }));
async function offer(manager, input, seen, rounds = null) {
  const before = seen.anthropic.length;
  seen.rounds = rounds || [[start, ...toolUse(0, "s1", "propose_status", input), ...end("tool_use")],
    [start, ...textBlock(0, "Here's the card."), ...end("end_turn")]];
  seen.base = before;
  const r = await call("/chat", { manager, token: tokens[manager], chat_id: CHAT, message: "set my status", turns: [] });
  assert.equal(r.status, 200);
  const evs = await events(r);
  await Promise.all(waits);
  return { evs, mid: evs.find((e) => e.event === "teamstatus")?.data?.mid, sent: seen.anthropic.slice(before) };
}

// ------------------------------------------------------------------ the pure parts

test("normStatus: the status word only (any manager field is ignored); statusText from the session; its key back", () => {
  assert.equal(normStatus({ status: "Rebuild" }), "rebuild");
  assert.equal(normStatus({ status: " win now " }), "win_now");
  assert.equal(normStatus({ status: "Win-now", manager: "Dana" }), "win_now");
  assert.equal(normStatus({ status: "balanced" }), "balanced");
  for (const bad of [{}, { status: "" }, { status: "tank" }, { status: 3 }, null]) assert.throws(() => normStatus(bad), StatusRefused);
  assert.equal(statusText("Tyler", "rebuild"), "Status: Tyler Rebuild");     // modules/team_status.text_for's form
  assert.equal(statusText("Tyler", "win_now"), "Status: Tyler Win-now");
  assert.throws(() => statusText("Tyler", "tank"), StatusRefused);
  assert.equal(statusOfText("Status: Tyler Win-now"), "win_now");
  assert.equal(statusOfText("Tyler move: +A"), null);
  assert.equal(adviceLine(SNAP, "rebuild"), ADVICE.rebuild);
  assert.equal(adviceLine({}, "rebuild"), "");
  assert.match(proposedText("rebuild", "x"), /^The card is on his screen: "Set your team status to Rebuild\?" \(x\)\. He taps Save/);
});

test("the tool and the rules: in EVERY manager's tool list (moves off or on); GENERAL carries the rules; the three share one prefix", () => {
  const reqs = MGRS.map((m) => buildRequest(env, m, "{}", [{ role: "user", content: "hi" }], "2026-12-10"));
  for (const q of reqs) assert.ok(q.tools.some((t) => t.name === "propose_status"));
  assert.deepEqual(reqs[0].tools.find((t) => t.name === "propose_status"), STATUS_DEF);
  assert.deepEqual(STATUS_DEF.input_schema.required, ["status"]);
  assert.deepEqual(Object.keys(STATUS_DEF.input_schema.properties), ["status"]);   // no manager to name
  assert.ok(GENERAL.includes(STATUS_RULES) && reqs[1].system[0].text.includes(STATUS_RULES));
  assert.ok(!/journal/i.test(STATUS_RULES));                                       // GENERAL never says journal (GM5's pin)
  const prefix = (q) => JSON.stringify([q.tools, q.system[0], q.system[1]]);
  assert.equal(prefix(reqs[1]), prefix(reqs[2])); assert.equal(prefix(reqs[2]), prefix(reqs[3]));
  env.MOVES_LIVE = "true";
  assert.ok(buildRequest(env, "Tyler", "{}", [], "d").tools.some((t) => t.name === "propose_status"));
});

// ------------------------------------------------------------------ the write

test("propose_status: live with moves off; the row is the SIGNED-IN manager's, whatever the tool call names; the snapshot's line", async () => {
  await signUp("Tyler"); await signUp("Dana");
  await withSnapshot();
  const seen = fakeNet();
  const p = await offer("Tyler", { status: "Rebuild", manager: "Dana" }, seen);       // a forged manager in the call
  assert.match(p.mid, /^[A-Za-z0-9_-]{22}$/);
  assert.deepEqual(p.evs.find((e) => e.event === "teamstatus").data,
    { mid: p.mid, text: "Status: Tyler Rebuild", status: "rebuild", line: ADVICE.rebuild });
  assert.equal(seen.github.length, 0);                                               // no check job
  const r = row(p.mid);
  assert.deepEqual([r.manager, r.kind, r.state, r.text, r.chat_id], ["Tyler", "status", "checked", "Status: Tyler Rebuild", CHAT]);
  assert.ok(r.valid_until >= Math.floor(Date.now() / 1000) + STATUS_VALID_S - 5);
  assert.match(p.sent[1].messages.at(-1).content[0].content, /He taps Save .* or Cancel\. Never say it's set until the card says so\./);
  assert.equal(env.DB.raw.prepare("SELECT COUNT(*) n FROM moves WHERE manager = 'Dana'").get().n, 0);
  // his status shows his card with moves off; Dana's shows nothing of his
  const [, st] = await status("Tyler");
  assert.equal(st.live, false);
  assert.deepEqual(st.moves.map((v) => [v.id, v.kind, v.state, v.status, v.line]), [[p.mid, "status", "checked", "rebuild", ADVICE.rebuild]]);
  assert.deepEqual((await status("Dana"))[1], { live: false, moves: [] });
  // a bad status is refused on the spot, in the tool result; nothing stored
  const bad = await offer("Tyler", { status: "tank" }, seen);
  assert.equal(bad.mid, undefined);
  assert.match(bad.sent[1].messages.at(-1).content[0].content, /Not proposed: a team status is Win-now, Balanced or Rebuild/);
  assert.equal(env.DB.raw.prepare("SELECT COUNT(*) n FROM moves").get().n, 1);
  // no dispatch token: not proposed
  delete env.GITHUB_DISPATCH_TOKEN;
  const nt = await offer("Tyler", { status: "Win-now" }, seen);
  assert.equal(nt.mid, undefined);
  assert.match(nt.sent[1].messages.at(-1).content[0].content, /isn't set up yet/);
});

test("one proposal an answer: a status card never shares an answer with a pricing or another card", async () => {
  await signUp("Tyler");
  await withSnapshot();
  const seen = fakeNet();
  const rounds = [[start, ...toolUse(0, "s1", "propose_status", { status: "Rebuild" }),
    ...toolUse(1, "p1", "propose_price", { moves: "+A -B", why: "x" }), ...end("tool_use")],
  [start, ...textBlock(0, "Done."), ...end("end_turn")]];
  const p = await offer("Tyler", null, seen, rounds);
  assert.equal(p.evs.filter((e) => e.event === "teamstatus").length, 1);
  assert.equal(p.evs.filter((e) => e.event === "propose").length, 0);
  assert.match(seen.anthropic[1].messages.at(-1).content[1].content, /One proposal an answer/);
});

test("Save: the receipt, entry.yml with the id only; his own card only; twice, expired, Cancel; the move routes refuse it", async () => {
  await signUp("Tyler"); await signUp("Dana");
  await withSnapshot();
  const seen = fakeNet();
  const p = await offer("Tyler", { status: "Win-now" }, seen);
  // Dana's session can't save (or cancel) Tyler's card: it isn't hers
  assert.equal((await save("Dana", p.mid))[0], 404);
  assert.equal((await jsonOf(await call("/move_cancel", { manager: "Dana", token: tokens.Dana, move: p.mid })))[0], 404);
  // a body naming Tyler with Dana's token: refused at sign-in
  assert.equal((await jsonOf(await call("/status_save", { manager: "Tyler", token: tokens.Dana, move: p.mid })))[0], 401);
  env.MOVES_LIVE = "true";
  assert.equal((await jsonOf(await call("/move_confirm", { manager: "Tyler", token: tokens.Tyler, move: p.mid })))[0], 404);
  assert.equal((await jsonOf(await call("/move_check", { manager: "Tyler", token: tokens.Tyler, move: p.mid, chat_id: CHAT })))[0], 404);
  env.MOVES_LIVE = "false";
  const [s, b] = await save("Tyler", p.mid);
  assert.equal(s, 200, JSON.stringify(b));
  assert.equal(b.move.state, "confirmed"); assert.match(b.move.code, CODE_RE); assert.equal(b.move.kind, "status");
  assert.equal(b.move.status, "win_now");
  const r = row(p.mid);
  assert.ok(Math.abs(r.confirmed_ms - Date.now()) < 5000);
  assert.equal(seen.github.length, 1);
  assert.equal(seen.github[0].url, "https://api.github.com/repos/nickrolen/newsletter-state/actions/workflows/entry.yml/dispatches");
  assert.deepEqual(seen.github[0].body, { ref: "main", inputs: { move: p.mid } });
  const [s2, e2] = await save("Tyler", p.mid);
  assert.equal(s2, 409); assert.match(e2.error, new RegExp(`already saved \\(GM #${b.move.code}\\)`));
  const q = await offer("Tyler", { status: "Rebuild" }, seen);
  env.DB.raw.prepare("UPDATE moves SET valid_until = ? WHERE id = ?").run(Math.floor(Date.now() / 1000) - 1, q.mid);
  const [s3, e3] = await save("Tyler", q.mid);
  assert.equal(s3, 409); assert.match(e3.error, /expired/);
  const c = await offer("Tyler", { status: "Balanced" }, seen);
  const [s4, b4] = await jsonOf(await call("/move_cancel", { manager: "Tyler", token: tokens.Tyler, move: c.mid }));
  assert.equal(s4, 200); assert.equal(b4.move.state, "cancelled");
  const d = await offer("Tyler", { status: "Rebuild" }, seen);
  delete env.GITHUB_DISPATCH_TOKEN;
  assert.equal((await save("Tyler", d.mid))[0], 503);
  assert.equal(row(d.mid).state, "checked");
});

test("a status receipt: never pending, never in another GM's request before the run; the runner applies it; the callback", async () => {
  await signUp("Tyler"); await signUp("Dana");
  await withSnapshot();
  const seen = fakeNet();
  const p = await offer("Tyler", { status: "Rebuild" }, seen);
  const [, b] = await save("Tyler", p.mid);
  const code = b.move.code;
  env.MOVES_LIVE = "true";
  assert.deepEqual(await pendingReceipts(env, null), []);
  seen.rounds = [[start, ...textBlock(0, "Fine."), ...end("end_turn")]]; seen.base = seen.anthropic.length;
  await call("/chat", { manager: "Dana", token: tokens.Dana, chat_id: CHAT, message: "anything pending?", turns: [] }).then((r) => r.text());
  await Promise.all(waits);
  assert.ok(!JSON.stringify(seen.anthropic.at(-1)).includes(code));
  const [sj, j] = await jsonOf(await getJob(p.mid));
  assert.equal(sj, 200);
  assert.deepEqual({ purpose: j.purpose, kind: j.kind, code: j.code, manager: j.manager, text: j.text },
    { purpose: "apply", kind: "status", code, manager: "Tyler", text: "Status: Tyler Rebuild" });
  const [, rc] = await jsonOf(await call("/move_receipts", null, { ...runner, method: "GET" }));
  assert.deepEqual(rc.receipts.map((x) => [x.id, x.kind]), [[p.mid, "status"]]);
  assert.equal((await jsonOf(await post("/move_applied", { move: p.mid, verdict: "applied" })))[0], 200);
  assert.equal(row(p.mid).state, "applied"); assert.equal(row(p.mid).text, "Status: Tyler Rebuild");   // public: kept
  const [, st] = await status("Tyler");
  const v = st.moves.find((x) => x.id === p.mid);
  assert.equal(statusCardView({ mid: p.mid, status: "rebuild" }, v).note, `Saved: your status is Rebuild (GM #${code}).`);
  // "refused" is never a status verdict (NEEDS NICK is): 400
  const q = await offer("Tyler", { status: "Win-now" }, seen);
  await save("Tyler", q.mid);
  assert.equal((await jsonOf(await post("/move_applied", { move: q.mid, verdict: "refused", reason: "x" })))[0], 400);
  assert.equal((await jsonOf(await post("/move_applied", { move: q.mid, verdict: "needs_nick", reason: "a manager sets only his own team's status" })))[1].stored, "needs_nick");
  const [, st2] = await status("Tyler");
  assert.equal(statusCardView({ mid: q.mid, status: "win_now" }, st2.moves.find((x) => x.id === q.mid)).reason,
    "Not saved: A manager sets only his own team's status.");
  assert.equal(env.DB.raw.prepare("SELECT COUNT(*) n FROM move_players").get().n, 0);   // never a move's conflict
});

// ------------------------------------------------------------------ the page's parts

test("the card: Save / Cancel with what it changes, Saving, Saved, Not saved, Cancelled, expired; its outcome; what the GM sees", () => {
  const card = { kind: "status", mid: "S".repeat(22), text: "Status: Tyler Rebuild", status: "rebuild", line: ADVICE.rebuild };
  const now = 1000;
  const open = statusCardView(card, { state: "checked", status: "rebuild", line: ADVICE.rebuild, expires: 2000 }, null, now);
  assert.equal(open.head, "Set your team status to Rebuild?"); assert.equal(open.line, ADVICE.rebuild);
  assert.deepEqual(open.buttons, ["cancel", "save"]);
  const saving = statusCardView(card, { state: "confirmed", status: "rebuild" }, null, now);
  assert.equal(saving.head, "Saving"); assert.ok(saving.spin); assert.equal(saving.note, "About a minute.");
  assert.equal(statusCardView(card, { state: "applied", code: "K7Q2" }, null, now).note, "Saved: your status is Rebuild (GM #K7Q2).");
  assert.equal(savedText("win_now", "ABCD"), "Saved: your status is Win-now (GM #ABCD).");
  assert.equal(statusCardView(card, { state: "cancelled" }, null, now).head, "Cancelled");
  assert.equal(statusCardView(card, { state: "checked", expires: 10 }, null, now).reason, "Not saved: this card expired. Ask your GM again.");
  assert.equal(statusCardView(card, null, null, now).note, "Not saved.");
  const out = statusOutcome(card, { state: "applied", code: "K7Q2", status: "rebuild" });
  assert.deepEqual(out, { kind: "sdone", mid: card.mid, text: "Status: Tyler Rebuild", status: "rebuild", state: "saved", code: "K7Q2" });
  assert.equal(statusOutcome(card, { state: "checked" }), null);
  assert.equal(statusCardView(card, null, out, now).note, "Saved: your status is Rebuild (GM #K7Q2).");
  // stored as cards (CARD + JSON), read back, and what the GM reads
  assert.deepEqual(parseCard(cardTurn(card)), card);
  assert.deepEqual(parseCard(cardTurn(out)), out);
  assert.equal(cardText(card), "[Offered to set his team status to Rebuild]");
  assert.match(cardText(out), /^\[He set his team status to Rebuild \(GM #K7Q2\)/);
  assert.equal(statusCardText({ kind: "sdone", status: "win_now", state: "cancelled" }), "[He cancelled setting his team status to Win-now]");
});
