// AF3's limits (the index.js patch): with no nightly limit a morning can hold more than 30 cards. Every open card and the
// summary line are on his page, settled ones after them; the engine reads back the newest states, not the oldest. No network.
import { test, beforeEach } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { DatabaseSync } from "node:sqlite";

import worker, { normInvite, sha256, draftsFor } from "../src/index.js";
import { fileLineView, cardsOnly } from "../public/drafts.js";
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


test("45 open cards, the line and 40 settled ones: nothing open falls off, and the newest states are read", async () => {
  await signUp("Marcus");
  for (let i = 0; i < 40; i++) await push([draft({ player: `Old ${i}` })]);
  env.DB.raw.prepare("UPDATE moves SET state = 'cancelled', finished = ?, created = created + 5").run(Math.floor(Date.now() / 1000));
  for (let p = 0; p < 2; p++) await push(Array.from({ length: p ? 15 : 30 }, (_, i) => draft({ player: `New ${p} ${i}` })));
  await push([{ card: "summary", key: "ffffffffffff", head: "h", tail: "0 missed", red: [], clear: "c", note: null, stale: "s",
    built_at: new Date().toISOString(), valid_until: new Date(Date.now() + 7 * 86400e3).toISOString() }]);
  const [, b] = await status("Marcus");
  const cards = cardsOnly(b.drafts);
  assert.equal(cards.filter((d) => d.state === "checked").length, 45);
  assert.ok(cards.slice(0, 45).every((d) => d.state === "checked")); assert.equal(cards.length, 85);
  assert.equal(fileLineView(b.drafts).text, "h · 45 waiting for you · 0 missed");
  assert.match(await draftsFor(env, "Marcus"), /\(37 more on his page\.\)/);
  const [, st] = await jsonOf(await get("/injury_drafts"));
  assert.equal(st.drafts.length, 86); assert.ok(st.drafts.some((x) => x.key === "ffffffffffff"));
});
