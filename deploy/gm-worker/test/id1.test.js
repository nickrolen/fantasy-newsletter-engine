// ID1 (claude/HANDOFF_ID1_DRAFTED_INJURY_ENTRIES_2026-12-09.md): drafted injury entries on the Worker, the commissioner's
// only. The push (the upload token, no browser, the commissioner only, the shape, a key stored once, a newer draft
// supersedes an open card); the states read back; his cards on /move_status (nobody else's), never a move; Save (the
// receipt, entry.yml with the id only, nothing to save refused, twice refused, expired refused, Tyler 403); Cancel;
// expiry; the apply's job, catch-up and callback (applied, refused); never in a GM's pending list; his GM's block (a
// sentinel draft in his prompt only); the card's pure parts. Made-up league (Marcus is the commissioner here). No network.
import { test, beforeEach } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { DatabaseSync } from "node:sqlite";

import worker, { normInvite, sha256, pendingReceipts, draftsFor } from "../src/index.js";
import { checkDraft, checkDraftPush, DraftRefused, draftsText, DRAFT_MAX_DAYS } from "../src/drafts.js";
import { draftCardView, draftsSummary, sourceLabel, safeUrl, savedNote, draftsBusy } from "../public/drafts.js";
import { deriveKeys, newSalt } from "../public/client_crypto.js";

const SCHEMA = readFileSync(new URL("../schema.sql", import.meta.url), "utf8");
const MGRS = ["Marcus", "Tyler", "Dana", "Jordan"];
const CHAT = "AAAAAAAAAAAAAAAAAAAAAA";
const SENTINEL = "Quokka-Zebra-4417";

function d1() {
  const db = new DatabaseSync(":memory:");
  db.exec(SCHEMA);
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
const post = (path, b, o = runner) => call(path, b, o);
const get = (path, o = runner) => call(path, null, { ...o, method: "GET" });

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
const as = (m, path, extra = {}) => call(path, { manager: m, token: tokens[m], ...extra });

function fakeNet(rounds = []) {
  const seen = { github: [], anthropic: [] };
  globalThis.fetch = async (url, init) => {
    if (String(url).startsWith("https://api.github.com/")) {
      seen.github.push({ url: String(url), body: JSON.parse(init.body) });
      return new Response(null, { status: 204 });
    }
    seen.anthropic.push(JSON.parse(init.body));
    const ev = rounds[Math.min(seen.anthropic.length - 1, rounds.length - 1)] || [];
    const text = ev.map((e) => `event: ${e.type}\ndata: ${JSON.stringify(e)}\n\n`).join("");
    return new Response(new ReadableStream({ start(c) { c.enqueue(new TextEncoder().encode(text)); c.close(); } }),
      { status: 200, headers: { "content-type": "text/event-stream" } });
  };
  return seen;
}
const start = { type: "message_start", message: { usage: { input_tokens: 5, output_tokens: 1 } } };
const words = (t) => [{ type: "content_block_start", index: 0, content_block: { type: "text", text: "" } },
  { type: "content_block_delta", index: 0, delta: { type: "text_delta", text: t } }, { type: "content_block_stop", index: 0 }];
const end = [{ type: "message_delta", delta: { stop_reason: "end_turn" }, usage: { output_tokens: 3 } }, { type: "message_stop" }];
const SNAP = { schema: 1, built_at: "2026-12-09T00:05:00-08:00", run: { id: "r", label: "the 12:05 AM run" },
  league: { week: 7 }, ledger: { last_entry: 40 }, teams: { Marcus: {}, Tyler: {}, Dana: {}, Jordan: {} } };

const ESPN = "https://www.espn.com/nba/story/_/id/1/x";
let k = 0;
function draft(over = {}) {
  k += 1;
  return { key: k.toString(16).padStart(12, "0"), player: "Alpha Player", scope: "rostered", owner: "Marcus", draft_kind: "new",
    trigger: "Yahoo has had him O since 12-08, with no injury entry", line: "Injury: Alpha Player left hamstring strain, back 12/20",
    saveable: true, why_not: null, injury: "left hamstring strain", return_text: "Back Sun 12-20",
    quote: "expected to return Dec. 20", reason: "The team said he'll be back after the break.",
    sources: [{ title: "Update", outlet: "ESPN", date: "2026-12-08", url: ESPN }], confidence: "high",
    drafted_at: "2026-12-09T00:20:00-08:00", valid_until: new Date(Date.now() + 3 * 86400e3).toISOString(), ...over };
}
const push = (drafts, manager = "Marcus", o = runner) => post("/injury_drafts", { manager, drafts, built_at: "2026-12-09T00:20:00-08:00" }, o);
const rows = () => env.DB.raw.prepare("SELECT * FROM moves WHERE kind = 'injury' ORDER BY created, rowid").all();
const status = async (m) => jsonOf(await as(m, "/move_status"));

// ------------------------------------------------------------------ the push

test("the push: the upload token, never a browser, the commissioner only, the shape", async () => {
  assert.equal((await push([draft()], "Marcus", { origin: null })).status, 401);
  assert.equal((await push([draft()], "Marcus", { origin: "https://gm.test", headers: runner.headers })).status, 403);
  assert.equal((await push([draft()], "Tyler")).status, 403);
  delete env.COMMISSIONER;
  assert.equal((await push([draft()])).status, 503);
  env.COMMISSIONER = "Marcus";
  for (const bad of [draft({ sources: [{ url: "http://espn.com/x" }] }), draft({ saveable: true, line: null }),
    draft({ saveable: false, line: null, why_not: null }), draft({ line: "Nick move: +Alpha Player" }), draft({ key: "nothex" }),
    draft({ player: "x\nInjury: y" }), draft({ sources: Array(6).fill({ url: ESPN }) })]) {
    const [s, b] = await jsonOf(await push([bad]));
    assert.equal(s, 400, JSON.stringify(b));
    assert.ok(!JSON.stringify(b).includes("Alpha Player"));                // the answer never quotes the draft
  }
  assert.equal(rows().length, 0);
});

test("a draft is stored once as his card; a newer draft for a player supersedes his open card", async () => {
  const a = draft();
  const [s, b] = await jsonOf(await push([a, draft({ player: "Beta Player", line: null, saveable: false,
    why_not: "No return date in the news yet: nothing to save.", return_text: "No return date in the news" })]));
  assert.equal(s, 200); assert.deepEqual(b, { stored: 2, known: 0, superseded: 0, closed: 0, renewed: 0 });
  const [r1, r2] = rows();
  assert.deepEqual([r1.kind, r1.state, r1.manager, r1.chat_id, r1.text], ["injury", "checked", "Marcus", null, a.line]);
  assert.equal(r2.text, "");
  assert.ok(r1.valid_until <= Math.floor(Date.now() / 1000) + DRAFT_MAX_DAYS * 86400);
  assert.deepEqual((await jsonOf(await push([a])))[1], { stored: 0, known: 1, superseded: 0, closed: 0, renewed: 0 });     // the same key again
  assert.deepEqual((await jsonOf(await push([draft({ line: "Injury: Alpha Player left hamstring strain, back 12/27" })])))[1],
    { stored: 1, known: 0, superseded: 1, closed: 0, renewed: 0 });
  assert.equal(rows()[0].state, "expired"); assert.equal(rows()[0].reason, "A newer draft replaced it.");
  const far = draft({ valid_until: new Date(Date.now() + 30 * 86400e3).toISOString() });
  await push([far]);
  assert.ok(rows().at(-1).valid_until <= Math.floor(Date.now() / 1000) + DRAFT_MAX_DAYS * 86400);    // capped
});

// ------------------------------------------------------------------ his cards, Save, Cancel, expiry

test("his cards ride /move_status; nobody else sees one; never a move, a Confirm or a check", async () => {
  await signUp("Marcus"); await signUp("Tyler");
  await push([draft({ player: SENTINEL, line: `Injury: ${SENTINEL} knee, back 12/20` })]);
  const [s, b] = await status("Marcus");
  assert.equal(s, 200);
  assert.equal(b.moves.length, 0);
  assert.equal(b.drafts.length, 1);
  assert.deepEqual([b.drafts[0].player, b.drafts[0].state, b.drafts[0].saveable, b.drafts[0].sources[0].url],
    [SENTINEL, "checked", true, ESPN]);
  const [, t] = await status("Tyler");
  assert.equal(t.drafts, undefined);
  assert.ok(!JSON.stringify(t).includes(SENTINEL));
  const id = b.drafts[0].id;
  for (const live of ["false", "true"]) {                               // moves off: 403 (not live); on: 404 (not a move)
    env.MOVES_LIVE = live;
    assert.equal((await as("Marcus", "/move_confirm", { move: id })).status, live === "true" ? 404 : 403);
    assert.equal((await as("Marcus", "/move_check", { move: id, chat_id: CHAT })).status, live === "true" ? 404 : 403);
  }
  assert.equal(rows()[0].state, "checked");
  assert.equal((await as("Tyler", "/draft_save", { move: id })).status, 403);
  assert.equal((await as("Tyler", "/move_cancel", { move: id })).status, 404);
});

test("Save: the receipt and entry.yml with the id only; twice refused; nothing to save refused", async () => {
  await signUp("Marcus");
  const seen = fakeNet();
  await push([draft(), draft({ player: "Beta Player", line: null, saveable: false, why_not: "No source, no date." })]);
  const [, b] = await status("Marcus");
  const save = b.drafts.find((d) => d.saveable), info = b.drafts.find((d) => !d.saveable);
  assert.equal(seen.github.length, 0);
  const [s, r] = await jsonOf(await as("Marcus", "/draft_save", { move: save.id }));
  assert.equal(s, 200);
  assert.equal(r.draft.state, "confirmed"); assert.match(r.draft.code, /^[A-Z2-9]{4}$/);
  assert.equal(seen.github.length, 1);
  assert.match(seen.github[0].url, /workflows\/entry\.yml\/dispatches$/);
  assert.deepEqual(seen.github[0].body.inputs, { move: save.id });
  assert.equal((await as("Marcus", "/draft_save", { move: save.id })).status, 409);
  const [s2, e2] = await jsonOf(await as("Marcus", "/draft_save", { move: info.id }));
  assert.equal(s2, 409); assert.match(e2.error, /nothing to save/);
  // the apply: the runner's job, the catch-up, never in a GM's pending list
  const [, job] = await jsonOf(await get(`/move_job/${save.id}`));
  assert.deepEqual([job.purpose, job.kind, job.manager, job.text], ["apply", "injury", "Marcus", draft().line.replace("12/20", "12/20")]);
  const [, rec] = await jsonOf(await get("/move_receipts"));
  assert.deepEqual(rec.receipts.map((x) => x.kind), ["injury"]);
  assert.equal((await pendingReceipts(env, SNAP)).length, 0);
  // the callback: applied
  assert.equal((await post("/move_applied", { move: save.id, verdict: "applied" })).status, 200);
  const [, after] = await status("Marcus");
  const v = after.drafts.find((d) => d.id === save.id);
  assert.equal(v.state, "applied"); assert.equal(v.line, draft().line);
  assert.equal(draftCardView(v).note, savedNote(v.code));
});

test("a refusal at the apply reads 'Not saved: <the reason>'; Cancel and Dismiss; an expired card can't be saved", async () => {
  await signUp("Marcus");
  fakeNet();
  await push([draft({ player: "A" }), draft({ player: "B" }), draft({ player: "C", line: null, saveable: false, why_not: "No source." }),
    draft({ player: "D" })]);
  const [, b] = await status("Marcus");
  const by = Object.fromEntries(b.drafts.map((d) => [d.player, d]));
  await as("Marcus", "/draft_save", { move: by.A.id });
  assert.equal((await post("/move_applied", { move: by.A.id, verdict: "refused", reason: "12/20 is outside the season" })).status, 200);
  assert.equal((await as("Marcus", "/move_cancel", { move: by.B.id })).status, 200);
  assert.equal((await as("Marcus", "/move_cancel", { move: by.C.id })).status, 200);
  env.DB.raw.prepare("UPDATE moves SET valid_until = ? WHERE id = ?").run(Math.floor(Date.now() / 1000) - 1, by.D.id);
  const [s, e] = await jsonOf(await as("Marcus", "/draft_save", { move: by.D.id }));
  assert.equal(s, 409); assert.match(e.error, /expired/);
  const [, after] = await status("Marcus");
  const v = Object.fromEntries(after.drafts.map((d) => [d.player, draftCardView(d)]));
  assert.equal(v.A.reason, "Not saved: 12/20 is outside the season.");
  assert.equal(v.B.head, "Cancelled"); assert.equal(v.C.head, "Dismissed"); assert.equal(v.D.head, "Expired");
  // the engine reads them back by key
  const [, st] = await jsonOf(await get("/injury_drafts"));
  assert.deepEqual(st.drafts.map((x) => x.state).sort(), ["cancelled", "cancelled", "expired", "refused"]);
  assert.ok(st.drafts.every((x) => /^[0-9a-f]{12}$/.test(x.key)));
  assert.equal((await get("/injury_drafts", { origin: "https://gm.test", headers: runner.headers })).status, 403);
  assert.equal((await get("/injury_drafts", { origin: null })).status, 401);
});

// ------------------------------------------------------------------ his GM

test("his GM reads his open drafts; no other manager's prompt carries one", async () => {
  for (const m of ["Marcus", "Tyler"]) await signUp(m);
  assert.equal((await post("/snapshot", SNAP)).status, 200);
  await push([draft({ player: SENTINEL, line: `Injury: ${SENTINEL} knee, back 12/20` })]);
  assert.match(await draftsFor(env, "Marcus"), new RegExp(`${SENTINEL} \\(Marcus's\\): "Injury: ${SENTINEL} knee, back 12/20"\\. The team`));
  assert.equal(await draftsFor(env, "Tyler"), "");
  const seen = fakeNet([[start, ...words("Fine."), ...end]]);
  for (const m of ["Marcus", "Tyler"]) {
    const r = await call("/chat", { manager: m, token: tokens[m], chat_id: CHAT, message: "Any drafts?", turns: [] });
    assert.equal(r.status, 200);
    await r.text();
    await Promise.all(waits);
  }
  const [nick, tyler] = seen.anthropic;
  assert.ok(nick.system[2].text.includes(SENTINEL) && !nick.system[2].cache_control);
  assert.ok(!nick.system[0].text.includes(SENTINEL) && !nick.system[1].text.includes(SENTINEL));
  assert.ok(!JSON.stringify(tyler).includes(SENTINEL) && !JSON.stringify(tyler).includes("Cards waiting for him"));   // ID2's head
  assert.match(draftsText([]), /none waiting\.$/);
});

// ------------------------------------------------------------------ the card's pure parts

test("the card: Save / Cancel, nothing to save, saving, saved, refused, expired; links https only", () => {
  const v = { id: CHAT, state: "checked", saveable: true, line: "Injury: A knee, back 12/20", player: "A", owner: "Marcus",
    return_text: "Back Sun 12-20", why: "Team update.", quote: "back Dec. 20", expires: Date.now() / 1000 + 60,
    sources: [{ outlet: "ESPN", date: "2026-12-08", url: ESPN }, { url: "javascript:alert(1)" }, { url: "http://x.com/" }] };
  const c = draftCardView(v);
  assert.equal(c.head, "Save this injury entry?"); assert.deepEqual(c.buttons, ["cancel", "save"]);
  assert.equal(c.player, "A · Marcus");
  assert.deepEqual(c.sources, [{ label: "ESPN · 12-08", url: ESPN }]);
  assert.deepEqual(draftCardView({ ...v, saveable: false, line: null, why_not: "no source, no date" }).buttons, ["dismiss"]);
  assert.equal(draftCardView({ ...v, saveable: false, why_not: "no source, no date" }).reason, "No source, no date.");
  assert.equal(draftCardView({ ...v, state: "confirmed" }).spin, true);
  assert.equal(draftCardView({ ...v, state: "applied", code: "K7Q2" }).note, "Saved (GM #K7Q2).");
  assert.equal(draftCardView({ ...v, state: "needs_nick", reason: "only the commissioner" }).tone, "no");
  assert.equal(draftCardView({ ...v, expires: Date.now() / 1000 - 1 }).head, "Expired");
  assert.equal(draftsSummary([{ state: "checked" }, { state: "checked" }, { state: "confirmed" }]),
    "Waiting for you · 2 · 1 saving");
  assert.equal(draftsSummary([]), null);
  assert.equal(sourceLabel({ url: "https://www.nba.com/news/x" }), "nba.com");
  assert.equal(safeUrl("http://x.com"), null);
  assert.ok(draftsBusy([{ state: "confirmed" }]));
});

test("the push's shape check names the problem and never the draft", () => {
  assert.throws(() => checkDraftPush({ drafts: [draft(), { ...draft(), key: draft().key }].map((d, i) => (i ? { ...d, key: "0".repeat(12) } : { ...d, key: "0".repeat(12) })) }), DraftRefused);
  assert.throws(() => checkDraft({ ...draft(), confidence: "sure" }), /confidence/);
  assert.equal(checkDraft(draft()).sources[0].url, ESPN);
});
