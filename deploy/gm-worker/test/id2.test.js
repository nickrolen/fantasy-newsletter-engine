// ID2 (claude/HANDOFF_ID2_EVERY_FLAG_A_GM_CARD_2026-12-11.md; Nick 12-11): every open flag on the hub's Home line is
// also a card in the commissioner's GM. The flag card's push (its shape refusals, never quoting it); renew and closed
// ("No longer needed: ..."); a newer card supersedes by player AND subject (a rest card never replaces an injury one; a
// flag card replaces a drafted entry for the same player); his cards with their choices on /move_status (nobody else's);
// Save names a choice and the Worker writes the STORED line (or Keep's); a bad choice, a choice on a drafted entry;
// the apply's job and receipts say "card" and "key"; the states read back with the choice; applied ("Saved: <line>"),
// Keep ("Kept as is"), refused ("Not saved: ..."), closed; his GM's block names the choices (a sentinel in his prompt
// only, never Tyler's). Made-up league (Marcus is the commissioner here). No network.
import { test, beforeEach } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { DatabaseSync } from "node:sqlite";

import worker, { normInvite, sha256, pendingReceipts, draftsFor } from "../src/index.js";
import { checkDraft, checkFlagCard, choiceText, DraftRefused, draftsText, KEEP_PREFIX, DRAFT_MAX_DAYS } from "../src/drafts.js";
import { draftCardView, draftsSummary } from "../public/drafts.js";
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
let n = 0;
function flag(over = {}) {
  n += 1;
  return { key: (0xa00000 + n).toString(16).padStart(12, "0"), card: "flag", flag_kind: "rest-flag",
    flag_key: (0xf00000 + n).toString(16).padStart(12, "0"), subject: "rest", player: "Alpha Player", scope: "rostered",
    owner: "Marcus", title: "Rest pattern", why: "Sat 2 of his last 2 back-to-back second nights.", note: null, news: null,
    choices: [{ label: "Every second night", line: "Rest: Alpha Player b2b" },
      { label: "Now and then", line: "Rest: Alpha Player 1 in 4" },
      { label: "Not a pattern: stop asking", line: "Rest: Alpha Player no entry" }],
    drafted_at: "2026-12-11T00:20:00-08:00", valid_until: new Date(Date.now() + 3 * 86400e3).toISOString(), ...over };
}
const passed = (over = {}) => flag({ flag_kind: "return-passed", subject: "injury", title: "Return date passed",
  why: "Return date 12-10 passed; Yahoo still has him O.",
  news: { status: "no-date", return_text: "No new date in the news", reason: "Day-to-day.", quote: null,
    sources: [{ title: "U", outlet: "ESPN", date: "2026-12-10", url: ESPN }], confidence: "medium", date: null },
  choices: [{ label: "Push to his next game (Sat 12-12)", line: "Injury: Alpha Player back 12/12" },
    { label: "Remove the entry", line: "Injury remove: Alpha Player" }, { label: "Keep it as is", keep: true }], ...over });
let k = 0;
function draft(over = {}) {
  k += 1;
  return { key: k.toString(16).padStart(12, "0"), player: "Alpha Player", scope: "rostered", owner: "Marcus", draft_kind: "update",
    trigger: "due", line: "Injury: Alpha Player back 12/20", saveable: true, why_not: null, injury: null,
    return_text: "Back Sun 12-20", quote: "back Dec. 20", reason: "r", sources: [{ title: "U", outlet: "ESPN", date: "2026-12-08", url: ESPN }],
    confidence: "high", drafted_at: "2026-12-09T00:20:00-08:00", valid_until: new Date(Date.now() + 3 * 86400e3).toISOString(), ...over };
}
const push = (drafts, extra = {}, manager = "Marcus", o = runner) =>
  post("/injury_drafts", { manager, drafts, built_at: "2026-12-11T00:20:00-08:00", ...extra }, o);
const rows = () => env.DB.raw.prepare("SELECT * FROM moves WHERE kind = 'injury' ORDER BY created, rowid").all();
const status = async (m) => jsonOf(await as(m, "/move_status"));
const byKey = (key) => env.DB.raw.prepare("SELECT * FROM moves WHERE json_extract(check_json, '$.key') = ?").get(key);

// ------------------------------------------------------------------ the push

test("a flag card's push: its shape is checked, never quoted; the commissioner's only", async () => {
  assert.equal((await push([flag()], {}, "Tyler")).status, 403);
  for (const bad of [flag({ choices: [{ label: "x", line: "Nick move: +Alpha Player" }] }),
    flag({ choices: [{ label: "a", keep: true }, { label: "b", keep: true }] }),
    flag({ choices: Array(5).fill({ label: "x", line: "Rest: Alpha Player b2b" }) }),
    flag({ flag_kind: "nonsense" }), flag({ subject: "other" }), flag({ flag_key: "nothex" }),
    flag({ choices: [{ label: "x\ny", line: "Rest: Alpha Player b2b" }] }),
    flag({ news: { status: "date", sources: [{ url: "http://espn.com/x" }] } })]) {
    const [s, b] = await jsonOf(await push([bad]));
    assert.equal(s, 400, JSON.stringify(b));
    assert.ok(!JSON.stringify(b).includes("Alpha Player"));
  }
  for (const bad of [{ renew: [{ key: "nothex", valid_until: "x" }] }, { closed: [{ key: "a".repeat(12), why: "gone" }] }]) {
    assert.equal((await push([], bad)).status, 400);
  }
  assert.equal(rows().length, 0);
  assert.equal(checkFlagCard(flag({ choices: [] })).saveable, false);           // no choice: it says why (Dismiss)
});

test("renew moves an open flag card on; closed says 'No longer needed'; supersede is by player AND subject", async () => {
  const d = draft(), rp = passed(), rs = flag();
  let [, b] = await jsonOf(await push([d]));
  assert.equal(b.stored, 1);
  [, b] = await jsonOf(await push([rs]));                       // a rest card never replaces the injury draft
  assert.deepEqual([b.stored, b.superseded], [1, 0]);
  [, b] = await jsonOf(await push([rp]));                       // a passed return date's card replaces his drafted entry
  assert.deepEqual([b.stored, b.superseded], [1, 1]);
  assert.equal(byKey(d.key).state, "expired"); assert.equal(byKey(d.key).reason, "A newer card replaced it.");
  assert.equal(byKey(rs.key).state, "checked");
  const until = new Date(Date.now() + 5 * 86400e3).toISOString();
  [, b] = await jsonOf(await push([], { renew: [{ key: rs.key, valid_until: until }, { key: d.key, valid_until: until }] }));
  assert.equal(b.renewed, 1);                                   // only an open flag card renews
  assert.equal(byKey(rs.key).valid_until, Math.floor(Date.parse(until) / 1000));
  [, b] = await jsonOf(await push([], { renew: [{ key: rs.key, valid_until: new Date(Date.now() + 30 * 86400e3).toISOString() }] }));
  assert.ok(byKey(rs.key).valid_until <= Math.floor(Date.now() / 1000) + DRAFT_MAX_DAYS * 86400);     // capped
  [, b] = await jsonOf(await push([], { closed: [{ key: rs.key, why: "No longer needed: his rest entry was changed." }] }));
  assert.equal(b.closed, 1);
  assert.deepEqual([byKey(rs.key).state, byKey(rs.key).reason], ["expired", "No longer needed: his rest entry was changed."]);
  assert.equal(draftCardView({ card: "flag", state: "expired", reason: "No longer needed: his rest entry was changed." }).reason,
    "No longer needed: his rest entry was changed.");
});

// ------------------------------------------------------------------ his cards, the choices, Save

test("his flag cards ride /move_status with their choices; nobody else sees one", async () => {
  await signUp("Marcus"); await signUp("Tyler");
  await push([flag({ player: SENTINEL, choices: [{ label: "Every second night", line: `Rest: ${SENTINEL} b2b` }] })]);
  const [, b] = await status("Marcus");
  assert.equal(b.drafts.length, 1);
  const v = b.drafts[0];
  assert.deepEqual([v.card, v.flag_kind, v.title, v.chosen], ["flag", "rest-flag", "Rest pattern", null]);
  assert.deepEqual(v.choices, [{ label: "Every second night", line: `Rest: ${SENTINEL} b2b` }]);
  const [, t] = await status("Tyler");
  assert.equal(t.drafts, undefined); assert.ok(!JSON.stringify(t).includes(SENTINEL));
  assert.equal((await as("Tyler", "/draft_save", { move: v.id, choice: 0 })).status, 403);
  assert.equal(draftsSummary(b.drafts), "Waiting for you · 1");
});

test("Save names a choice; the Worker writes the STORED line; the receipt says card and key", async () => {
  await signUp("Marcus");
  const seen = fakeNet();
  const rs = flag(), rp = passed({ player: "Beta Player", choices: passed().choices.map((c) => (c.keep ? c
    : { ...c, line: c.line.replace("Alpha Player", "Beta Player") })) });
  const gd = draft({ player: "Gamma Player", line: "Injury: Gamma Player back 12/20" });
  await push([rs, rp, gd]);
  const [, b] = await status("Marcus");
  const by = Object.fromEntries(b.drafts.map((d) => [d.player, d]));
  assert.equal((await as("Marcus", "/draft_save", { move: by["Alpha Player"].id, choice: 3 })).status, 400);   // no such
  assert.equal((await as("Marcus", "/draft_save", { move: by["Alpha Player"].id })).status, 400);             // none named
  assert.equal((await as("Marcus", "/draft_save", { move: by["Alpha Player"].id, choice: "1" })).status, 400);
  assert.equal((await as("Marcus", "/draft_save", { move: by["Gamma Player"].id, choice: 0 })).status, 400);   // a draft has none
  assert.equal(seen.github.length, 0);
  // the page can't send a line: only the index; the stored line is the receipt
  const [s, r] = await jsonOf(await as("Marcus", "/draft_save", { move: by["Alpha Player"].id, choice: 1, text: "Rest: Alpha Player b2b" }));
  assert.equal(s, 200);
  assert.equal(r.draft.state, "confirmed"); assert.equal(r.draft.line, "Rest: Alpha Player 1 in 4"); assert.equal(r.draft.chosen, 1);
  assert.deepEqual(seen.github[0].body.inputs, { move: by["Alpha Player"].id });           // entry.yml: the id only
  assert.equal((await as("Marcus", "/draft_save", { move: by["Alpha Player"].id, choice: 0 })).status, 409);   // once
  // Keep: its text is KEEP_PREFIX + the player
  const [, k2] = await jsonOf(await as("Marcus", "/draft_save", { move: by["Beta Player"].id, choice: 2 }));
  assert.equal(k2.draft.line, `${KEEP_PREFIX}Beta Player`);
  const [, job] = await jsonOf(await get(`/move_job/${by["Alpha Player"].id}`));
  assert.deepEqual([job.purpose, job.kind, job.text, job.card, job.key], ["apply", "injury", "Rest: Alpha Player 1 in 4", "flag", rs.key]);
  await as("Marcus", "/draft_save", { move: by["Gamma Player"].id });
  const [, rec] = await jsonOf(await get("/move_receipts"));
  assert.deepEqual(rec.receipts.map((x) => [x.text, x.card, x.key]).sort(), [
    ["Injury: Gamma Player back 12/20", "draft", gd.key],
    [`${KEEP_PREFIX}Beta Player`, "flag", rp.key], ["Rest: Alpha Player 1 in 4", "flag", rs.key]].sort());
  assert.equal((await pendingReceipts(env, SNAP)).length, 0);                               // never a GM's pending move
  // the states read back, with the choice
  const [, st] = await jsonOf(await get("/injury_drafts"));
  const s1 = st.drafts.find((x) => x.key === rs.key), s2 = st.drafts.find((x) => x.key === rp.key);
  assert.deepEqual([s1.state, s1.choice, s2.choice], ["confirmed", 1, 2]);
  // applied: the chosen line; Keep: kept; refused: Not saved
  await post("/move_applied", { move: by["Alpha Player"].id, verdict: "applied" });
  await post("/move_applied", { move: by["Beta Player"].id, verdict: "applied" });
  const [, after] = await status("Marcus");
  const v = Object.fromEntries(after.drafts.map((d) => [d.player, d]));
  assert.equal(draftCardView(v["Alpha Player"]).note, `Saved: Rest: Alpha Player 1 in 4 (GM #${v["Alpha Player"].code}).`);
  assert.equal(draftCardView(v["Beta Player"]).note, `Kept as is (GM #${v["Beta Player"].code}).`);
});

test("a refused choice reads 'Not saved'; an expired or closed card can't be saved; Dismiss a card with no choice", async () => {
  await signUp("Marcus");
  fakeNet();
  const a = passed(), c = flag({ player: "C", choices: [] }), d = flag({ player: "D", choices: [{ label: "x", line: "Rest: D b2b" }] });
  await push([a, c, d]);
  const [, b] = await status("Marcus");
  const by = Object.fromEntries(b.drafts.map((x) => [x.player, x]));
  await as("Marcus", "/draft_save", { move: by["Alpha Player"].id, choice: 0 });
  await post("/move_applied", { move: by["Alpha Player"].id, verdict: "refused", reason: "12/12 is in the past" });
  const [s, e] = await jsonOf(await as("Marcus", "/draft_save", { move: by.C.id, choice: 0 }));
  assert.equal(s, 400); assert.match(e.error, /no such choice/);
  assert.equal((await as("Marcus", "/move_cancel", { move: by.C.id })).status, 200);
  await push([], { closed: [{ key: d.key, why: "No longer needed: the data no longer flags a pattern." }] });
  assert.equal((await as("Marcus", "/draft_save", { move: by.D.id, choice: 0 })).status, 409);
  const [, after] = await status("Marcus");
  const v = Object.fromEntries(after.drafts.map((x) => [x.player, draftCardView(x)]));
  assert.equal(v["Alpha Player"].reason, "Not saved: 12/12 is in the past.");
  assert.equal(v.C.head, "Dismissed");
  assert.deepEqual([v.D.head, v.D.reason], ["Closed", "No longer needed: the data no longer flags a pattern."]);
  assert.equal(draftCardView({ ...b.drafts[0], card: "flag", state: "checked", expires: Date.now() / 1000 - 1 }).head, "Closed");
});

test("his GM's block names a flag card's choices; a sentinel reaches his prompt only, never Tyler's", async () => {
  await signUp("Marcus"); await signUp("Tyler");
  env.KV.put("snapshot", JSON.stringify(SNAP));
  await push([flag({ player: SENTINEL, choices: [{ label: "Every second night", line: `Rest: ${SENTINEL} b2b` },
    { label: "Keep it", keep: true }] })]);
  const text = await draftsFor(env, "Marcus");
  assert.match(text, /^Cards waiting for him/);
  assert.ok(text.includes(`${SENTINEL} (Marcus's): Rest pattern. Sat 2 of his last 2 back-to-back second nights. Choices: "Rest: ${SENTINEL} b2b" | keep it as is.`));
  assert.equal(await draftsFor(env, "Tyler"), "");
  const seen = fakeNet([[start, ...words("Fine."), ...end]]);
  for (const m of ["Marcus", "Tyler"]) {
    const r = await call("/chat", { manager: m, token: tokens[m], chat_id: CHAT, message: "Any cards?", turns: [] });
    assert.equal(r.status, 200); await r.text(); await Promise.all(waits);
  }
  const [nick, tyler] = seen.anthropic;
  assert.ok(nick.system[2].text.includes(SENTINEL) && !nick.system[2].cache_control);
  assert.ok(!nick.system[0].text.includes(SENTINEL) && !nick.system[1].text.includes(SENTINEL));
  assert.ok(!JSON.stringify(tyler).includes(SENTINEL) && !JSON.stringify(tyler).includes("Cards waiting for him"));
});

test("the choice's text: the stored line, or Keep's; nothing else", () => {
  const c = checkFlagCard(passed());
  assert.equal(choiceText(c, 0), "Injury: Alpha Player back 12/12");
  assert.equal(choiceText(c, 2), `${KEEP_PREFIX}Alpha Player`);
  assert.throws(() => choiceText(c, 3), DraftRefused);
  assert.throws(() => choiceText(checkDraft(draft()), 0), DraftRefused);
  assert.equal(KEEP_PREFIX, "Keep as is: ");
  assert.match(draftsText([{ state: "checked", text: "", check: c }]), /Choices: "Injury: Alpha Player back 12\/12" \| "Injury remove: Alpha Player" \| keep it as is\./);
});
