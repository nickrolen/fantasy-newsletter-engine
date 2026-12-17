// AF3 (claude/HANDOFF_AF3_AIRTIGHT_INJURY_FILE_2026-12-17.md; Nick 12-17): every card settles in one tap, and one line says
// whether the injury file is complete. A removal ("Injury remove: X") is a draft's line: stored, saved down GM4's path,
// "Removed X's injury entry (GM #...)"; an entry-check card's Keep and Remove; the summary row: checked, one a night,
// never a card, never saved, the commissioner's only; the page's line in each state (clear, waiting, saving, red, a Save
// refused, stale); no words that send him somewhere else. Made-up league (Marcus is the commissioner here). No network.
import { test, beforeEach } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { DatabaseSync } from "node:sqlite";

import worker, { normInvite, sha256, draftsFor } from "../src/index.js";
import { checkDraft, DraftRefused } from "../src/drafts.js";
import { draftCardView, draftsSummary, fileLineView, cardsOnly, removedNote, refusedWhy, LINE_STALE_MS } from "../public/drafts.js";
import { deriveKeys, newSalt } from "../public/client_crypto.js";

const SCHEMA = readFileSync(new URL("../schema.sql", import.meta.url), "utf8");
const MGRS = ["Marcus", "Tyler", "Dana", "Jordan"];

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

function fakeNet() {
  const seen = { github: [] };
  globalThis.fetch = async (url, init) => { seen.github.push({ url: String(url), body: JSON.parse(init.body) }); return new Response(null, { status: 204 }); };
  return seen;
}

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

const NOW_ISO = () => new Date().toISOString();
function summary(over = {}) {
  k += 1;
  return { card: "summary", key: k.toString(16).padStart(12, "0"), head: "Injury file: 21 entries · 25 checked on schedule",
    tail: "0 missed", red: [], clear: "Injury file up to date as of Thu 12-17, 12:14 AM Pacific", note: null,
    stale: "The injury file hasn't been checked since Thu 12-17, 12:14 AM Pacific.", built_at: NOW_ISO(),
    valid_until: new Date(Date.now() + 7 * 86400e3).toISOString(), ...over };
}
const remove = (over = {}) => draft({ draft_kind: "update", line: "Injury remove: Alpha Player", quote: null,
  return_text: 'He\'s back: "returned from a 23-game absence in Wednesday night\'s loss". Remove his entry?', ...over });
const check = (over = {}) => { const d = draft(); return { key: d.key, card: "flag", flag_kind: "entry-check", flag_key: d.key,
  subject: "injury", player: "Beta Player", scope: "rostered", owner: "Marcus", title: "Check his entry",
  why: "Yahoo has him healthy but his entry keeps him out until 12-18.", note: "His entry: back Fri 12-18.",
  news: { status: "no-date", return_text: "No return date in the news", quote: null, reason: "Day-to-day.", sources: [], confidence: "low", date: null },
  choices: [{ label: "Keep entry as is", keep: true }, { label: "Remove entry", line: "Injury remove: Beta Player" }],
  drafted_at: d.drafted_at, valid_until: d.valid_until, ...over }; };

test("a removal is a draft's line: checked, saved down the same path, its receipt's words", async () => {
  await signUp("Marcus");
  const seen = fakeNet();
  assert.equal(checkDraft(remove()).line, "Injury remove: Alpha Player");
  for (const bad of ["Injury remove: ", "Injury removes: X", "Rest remove: X", "Nick move: +X"]) {
    assert.throws(() => checkDraft(remove({ line: bad })), DraftRefused);
  }
  await push([remove()]);
  let [, b] = await status("Marcus");
  let v = draftCardView(b.drafts[0]);
  assert.equal(v.head, "Remove his injury entry?"); assert.deepEqual(v.buttons, ["cancel", "remove"]);
  assert.match(v.when, /^He's back: "returned .*"\. Remove his entry\?$/); assert.equal(v.sources.length, 1);
  const id = b.drafts[0].id;
  assert.equal((await as("Marcus", "/draft_save", { move: id })).status, 200);
  assert.deepEqual(seen.github[0].body.inputs, { move: id });
  const [, job] = await jsonOf(await get(`/move_job/${id}`));
  assert.deepEqual([job.kind, job.card, job.text], ["injury", "draft", "Injury remove: Alpha Player"]);
  await post("/move_applied", { move: id, verdict: "applied" });
  [, b] = await status("Marcus");
  v = draftCardView(b.drafts[0]);
  assert.deepEqual([v.head, v.note], ["Removed", `Removed Alpha Player's injury entry (GM #${b.drafts[0].code}).`]);
  assert.equal(v.note, removedNote("Alpha Player", b.drafts[0].code));
});

test("an entry-check card: Keep's receipt and the removal, the same words on any flag card", async () => {
  await signUp("Marcus");
  fakeNet();
  await push([check(), check({ player: "Gamma Player", choices: [{ label: "Keep entry as is", keep: true }, { label: "Remove entry", line: "Injury remove: Gamma Player" }] })]);
  let [, b] = await status("Marcus");
  const of = (p) => b.drafts.find((d) => d.player === p);
  assert.deepEqual(draftCardView(of("Beta Player")).choices.map((c) => c.label), ["Keep entry as is", "Remove entry"]);
  await as("Marcus", "/draft_save", { move: of("Beta Player").id, choice: 0 });
  await as("Marcus", "/draft_save", { move: of("Gamma Player").id, choice: 1 });
  const [, job] = await jsonOf(await get(`/move_job/${of("Beta Player").id}`));
  assert.deepEqual([job.card, job.text, job.key], ["flag", "Keep as is: Beta Player", JSON.parse(rows()[0].check_json).key]);
  for (const p of ["Beta Player", "Gamma Player"]) await post("/move_applied", { move: of(p).id, verdict: "applied" });
  [, b] = await status("Marcus");
  assert.match(draftCardView(of("Beta Player")).note, /^Kept as is \(GM #/);
  assert.match(draftCardView(of("Gamma Player")).note, /^Removed Gamma Player's injury entry \(GM #/);
});

test("the summary row: its shape, one a night, the commissioner's only, never a card to save", async () => {
  await signUp("Marcus"); await signUp("Tyler");
  for (const bad of [summary({ head: null }), summary({ red: "x" }), summary({ red: Array(13).fill("x") }), summary({ built_at: "then" }),
    summary({ clear: "a\nb" }), summary({ key: "nothex" })]) assert.equal((await push([bad])).status, 400);
  await push([draft()]);
  await push([summary()]);
  await push([summary({ red: ["1 missed (the monthly cap is reached): Delta Player."], tail: "1 missed" })]);
  const [, b] = await status("Marcus");
  const sums = b.drafts.filter((d) => d.card === "summary");
  assert.deepEqual(sums.map((d) => d.state).sort(), ["checked", "expired"]);              // the last night's only
  assert.equal(cardsOnly(b.drafts).length, 1); assert.equal(draftsSummary(cardsOnly(b.drafts)), "Waiting for you · 1");
  const line = fileLineView(b.drafts);
  assert.equal(line.red, true); assert.deepEqual(line.parts, ["1 missed (the monthly cap is reached): Delta Player."]);
  const id = sums.find((d) => d.state === "checked").id;
  assert.equal((await as("Marcus", "/draft_save", { move: id })).status, 409);
  const [, t] = await status("Tyler");
  assert.equal(t.drafts, undefined); assert.ok(!JSON.stringify(t).includes("Delta Player"));
  assert.equal((await push([summary()], "Tyler")).status, 403);
  const text = await draftsFor(env, "Marcus");
  assert.match(text, /The injury file, at the last nightly check: .*1 missed.*Delta Player/); assert.ok(!text.includes("- Injury file"));
  assert.equal(await draftsFor(env, "Tyler"), "");
});

test("the line in each state, counted from the open cards", () => {
  const t0 = Date.parse("2026-12-17T08:14:00Z");
  const { card, head, tail, clear, stale } = summary();
  const s = { id: "s", card, state: "checked", head, tail, clear, stale, red: [], note: null, built_ms: t0 };
  const c = (state, over = {}) => ({ id: "c", state, player: "Alpha Player", confirmed_ms: t0 + 1000, ...over });
  const at = (rows, h = 8) => fileLineView(rows, t0 + h * 3600e3);
  assert.equal(at([c("checked")]), null);                                                  // no summary yet: no line
  assert.deepEqual(at([s]), { text: clear, red: false, parts: [], note: "" });
  assert.equal(at([s, c("checked"), c("checked"), c("checked")]).text, "Injury file: 21 entries · 25 checked on schedule · 3 waiting for you · 0 missed");
  assert.equal(at([s, c("confirmed")]).text, "Injury file: 21 entries · 25 checked on schedule · 0 waiting for you · 1 saving · 0 missed");
  for (const st of ["applied", "cancelled", "expired"]) assert.equal(at([s, c(st)]).text, clear);      // settled
  const lost = at([s, c("refused")]);
  assert.deepEqual([lost.red, lost.parts], [true, ["1 not saved: Alpha Player. A new card comes tonight."]]);
  assert.equal(at([s, c("refused", { confirmed_ms: t0 - 1000 })]).text, clear);            // before that check: it knows
  const old = at([s], LINE_STALE_MS / 3600e3 + 1);
  assert.deepEqual([old.red, old.parts], [true, [stale]]); assert.notEqual(old.text, clear);
  const red = at([{ ...s, red: ["2 missed (no entry, card or check): A, B."] }]);
  assert.ok(red.red && red.text !== clear && red.parts[0].includes("A, B"));
});

test("a refused Save says what is wrong, never where else to go", () => {
  assert.equal(refusedWhy("12/16 (2026-12-16) is in the past (today is 2026-12-17, league clock). If he is back, remove the entry: `Injury remove: <player>`."),
    "12/16 (2026-12-16) is in the past (today is 2026-12-17, league clock).");
  assert.equal(refusedWhy("'Alpha Player' has no injury entry (entries: A, B)", "Injury remove: Alpha Player"), "there was no entry to remove");
  assert.equal(refusedWhy("`Rest: x`"), "the engine refused it"); assert.equal(refusedWhy(null), "the engine refused it");
  const v = draftCardView({ state: "refused", line: "Injury remove: Alpha Player", reason: "'Alpha Player' has no injury entry (entries: none)" });
  assert.equal(v.reason, "Not saved: There was no entry to remove.");
  const closed = draftCardView({ state: "expired", line: "Injury: A, back 12/20", reason: "No longer needed: he has an entry now." });
  assert.deepEqual([closed.head, closed.reason], ["Closed", "No longer needed: he has an entry now."]);
});
