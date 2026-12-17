// IS1 (claude/HANDOFF_IS1_INJURY_LEDGER_MINUTES_REST_2026-12-17.md; Nick 12-17): the cards for rest patterns that end and for
// minutes limits. The four new kinds are taken, with their lines; a limit's card never supersedes an injury or a rest card;
// a line that ends in a limit saves as one entry; each receipt's words. Made-up league (Marcus is the commissioner here).
import { test, beforeEach } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { DatabaseSync } from "node:sqlite";

import worker, { normInvite, sha256 } from "../src/index.js";
import { checkDraft, DraftRefused, FLAG_KINDS, draftsText } from "../src/drafts.js";
import { draftCardView, refusedWhy } from "../public/drafts.js";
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
const status = async (m) => jsonOf(await as(m, "/move_status"));


const q = (over = {}) => { const d = draft(); return { key: d.key, card: "flag", flag_kind: "rest-end", flag_key: d.key,
  subject: "rest", player: "Alpha Player", scope: "rostered", owner: "Marcus", title: "End his rest pattern?",
  why: "He played both nights of his last back-to-back (Sat 12-12 and Sun 12-13).", note: null, news: null,
  choices: [{ label: "End his rest pattern", line: "Rest remove: Alpha Player" }, { label: "Keep it as is", keep: true }],
  drafted_at: d.drafted_at, valid_until: d.valid_until, ...over }; };
const limit = (over = {}) => q({ flag_kind: "limit-check", subject: "minutes", title: "Is his limit lifted?",
  why: "The 3 games his 17-minute limit covered are over.", note: "He played 28 minutes Sun 12-20 (box score).",
  choices: [{ label: "Lifted", line: "Minutes remove: Alpha Player" },
    { label: "Keep it 3 more games", line: "Minutes: Alpha Player 17 for 3 games" }], ...over });

test("the new kinds and lines are taken, and nothing looser", () => {
  for (const k of ["rest-term", "rest-end", "rest-keep", "limit-check"]) assert.ok(FLAG_KINDS.includes(k));
  assert.equal(checkDraft(q()).choices[0].line, "Rest remove: Alpha Player");
  assert.equal(checkDraft(limit()).subject, "minutes");
  assert.equal(checkDraft(draft({ line: "Minutes: Alpha Player 17 for 3 games" })).line, "Minutes: Alpha Player 17 for 3 games");
  assert.throws(() => checkDraft(draft({ line: "Minutes remove: Alpha Player" })), DraftRefused);      // a draft never lifts one
  for (const bad of ["Minute: X 17", "Minutes: ", "Trade: X"]) {
    assert.throws(() => checkDraft(limit({ choices: [{ label: "x", line: bad }] })), DraftRefused);
  }
  assert.throws(() => checkDraft(limit({ subject: "moves" })), DraftRefused);
});

test("one player's limit, rest and injury cards stand side by side", async () => {
  await signUp("Marcus");
  assert.equal((await push([draft(), q(), limit()])).status, 200);
  let [, b] = await status("Marcus");
  assert.equal(b.drafts.filter((d) => d.state === "checked").length, 3);
  await push([limit()]);                                                                  // a newer limit card: only the limit's
  [, b] = await status("Marcus");
  assert.deepEqual(b.drafts.filter((d) => d.state === "expired").map((d) => d.flag_kind), ["limit-check"]);
});

test("his tap saves the stored line, and the receipt's words", async () => {
  await signUp("Marcus");
  fakeNet();
  await push([draft({ draft_kind: "update", line: "Injury remove: Alpha Player, minutes 17 for 3 games", quote: null,
    return_text: "He's back, on a 17-minute limit: \"on a 17-minute restriction\". Remove his entry?" }), limit({ player: "Beta Player",
    choices: [{ label: "Lifted", line: "Minutes remove: Beta Player" }] }),
  draft({ player: "Gamma Player", draft_kind: "update", line: "Minutes: Gamma Player 20 for 3 games" })]);
  let [, b] = await status("Marcus");
  const of = (p) => b.drafts.find((d) => d.player === p);
  assert.deepEqual(draftCardView(of("Alpha Player")).buttons, ["cancel", "remove"]);
  assert.equal(draftCardView(of("Gamma Player")).head, "Save his minutes limit?");
  await as("Marcus", "/draft_save", { move: of("Alpha Player").id });
  await as("Marcus", "/draft_save", { move: of("Beta Player").id, choice: 0 });
  const [, job] = await jsonOf(await get(`/move_job/${of("Alpha Player").id}`));
  assert.equal(job.text, "Injury remove: Alpha Player, minutes 17 for 3 games");
  for (const p of ["Alpha Player", "Beta Player"]) await post("/move_applied", { move: of(p).id, verdict: "applied" });
  [, b] = await status("Marcus");
  assert.match(draftCardView(of("Alpha Player")).note, /^Removed Alpha Player's injury entry and recorded his minutes limit \(GM #/);
  assert.match(draftCardView(of("Beta Player")).note, /^Saved: Minutes remove: Beta Player \(GM #/);
});

test("a refusal never sends him elsewhere, and his GM can read the cards", () => {
  assert.equal(refusedWhy("X has no limit. Enter `Minutes: X 17`."), "X has no limit.");
  const t = draftsText([{ state: "checked", text: null, check: { ...limit(), player: "Beta Player" } }]);
  assert.match(t, /Beta Player \(Marcus's\): Is his limit lifted\?/); assert.match(t, /"Minutes remove: Alpha Player"/);
});
