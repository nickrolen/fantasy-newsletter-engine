// GC1 (12-02, claude/HANDOFF_GC1_GM_CHATS_2026-12-02.md): separate chats (storage, routes, the page's
// pure parts), the prompt's "earlier runs" rule, and the chart's reference label. node --test.
// D1 is node:sqlite with the real schema.sql (and the migration on a pre-GC1 schema), KV a Map.
import { test, beforeEach } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { DatabaseSync } from "node:sqlite";

import worker, { LIMITS, CHAT_ID_RE, newChatId as workerChatId, normInvite, sha256 } from "../src/index.js";
import { GENERAL } from "../src/prompt.js";
import { deriveKeys, newSalt, seal, open, aadFor, aadForTitle } from "../public/client_crypto.js";
import { FRESH_AFTER_HOURS, needsFresh, titleOf, chatDate, chatName, newChatId, isChatId, sealTitle, openTitle,
  TITLE_CHARS } from "../public/chats.js";
import { validate, svg, tableOf, refText, refSpot } from "../public/charts.js";

const SCHEMA = readFileSync(new URL("../schema.sql", import.meta.url), "utf8");
const MIGRATION = readFileSync(new URL("../migrations/0003_chats.sql", import.meta.url), "utf8");
const pub = (f) => readFileSync(new URL(`../public/${f}`, import.meta.url), "utf8");
const ITER = 1000;
const H = 3600 * 1000;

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
  return {
    raw: db,
    prepare: (sql) => stmt(sql),
    batch: async (stmts) => {
      db.exec("BEGIN");
      try { for (const s of stmts) s._run(); db.exec("COMMIT"); } catch (e) { db.exec("ROLLBACK"); throw e; }
      return stmts.map(() => ({ success: true }));
    },
  };
}

function kv() {
  const m = new Map();
  return { put: async (k, v) => { m.set(k, v); }, get: async (k) => m.get(k) ?? null,
    getWithMetadata: async (k) => ({ value: m.get(k) ?? null, metadata: null }) };
}

let env;
const ctx = { waitUntil: () => {} };
beforeEach(() => {
  env = { DB: d1(), KV: kv(), MANAGERS: "Marcus,Tyler,Dana,Jordan", MODEL: "claude-sonnet-5-5", DAILY_MESSAGES: "40" };
});

async function call(path, body) {
  const text = JSON.stringify(body);
  return worker.fetch(new Request(`https://gm.test${path}`, { method: "POST", body: text,
    headers: { "Content-Type": "application/json", Origin: "https://gm.test", "Content-Length": String(Buffer.byteLength(text)),
      "CF-Connecting-IP": "198.51.100.7" } }), env, ctx);
}
const jsonOf = async (r) => [r.status, await r.json()];
const post = async (path, body) => {
  const [s, b] = await jsonOf(await call(path, body));
  assert.equal(s, 200, `${path}: ${JSON.stringify(b)}`);
  return b;
};

async function signUp(manager = "Marcus", code = "K7Q2-M9XA-3PD8") {
  env.DB.raw.prepare("INSERT INTO invites (code_hash, manager, created_at, expires_at) VALUES (?, ?, ?, ?)")
    .run(await sha256(normInvite(code)), manager, "now", Math.floor(Date.now() / 1000) + 3600);
  const salt = newSalt();
  const { token, key } = await deriveKeys("correct horse battery", salt, ITER);
  await post("/claim", { invite: code, salt, verifier: token });
  return { manager, token, key };
}

// one question and its answer, sealed as the page seals them
async function pair(me, q, a = `answer to ${q}`) {
  return [{ role: "user", ...(await seal(me.key, q, aadFor(me.manager, "user"))) },
    { role: "assistant", ...(await seal(me.key, a, aadFor(me.manager, "assistant"))) }];
}

async function store(me, chatId, q, { title = undefined } = {}) {
  const body = { manager: me.manager, token: me.token, turns: await pair(me, q) };
  if (chatId) body.chat_id = chatId;
  if (title) body.title = await sealTitle(me.key, me.manager, chatId, title);
  return post("/store", body);
}

async function texts(me, turns) {
  return Promise.all(turns.map((t) => open(me.key, t.iv, t.ct, aadFor(me.manager, t.role))));
}

// ------------------------------------------------------------------ storage

// schema.sql as it was before GC1 (the messages table without chat_id, no chats table)
function preGc1() {
  const old = SCHEMA
    .replace(/,\n\s*chat_id\s+TEXT[^\n]*\n/, "\n")
    .replace(/CREATE INDEX IF NOT EXISTS messages_by_chat[^\n]*\n/, "")
    .replace(/-- GC1 \(12-02\): each manager's separate chats[\s\S]*?CREATE INDEX IF NOT EXISTS chats_by_updated[^\n]*\n/, "")
    // GP1 (12-03) came after GC1: a pre-GC1 database has no pricing table either
    .replace(/-- GP1 \(12-03\): the GM's engine pricings[\s\S]*?CREATE INDEX IF NOT EXISTS price_jobs_by_manager[^\n]*\n/, "")
    // GM4 (12-07) too: no moves tables
    .replace(/-- GM4 \(12-07\): moves through the GM[\s\S]*?CREATE INDEX IF NOT EXISTS move_players_by_player[^\n]*\n/, "");
  assert.ok(!/chat_id|chats/.test(old.replace(/--[^\n]*/g, "")), "the pre-GC1 schema still has GC1's parts");
  return old;
}

test("the migration puts each manager's existing messages in one untitled chat", async () => {
  env.DB = d1(preGc1());
  const ins = env.DB.raw.prepare("INSERT INTO messages (manager, ts, role, iv, ct) VALUES (?, ?, ?, 'aa', 'bb')");
  ins.run("Marcus", "2026-12-01T10:00:00.000Z", "user"); ins.run("Marcus", "2026-12-01T10:00:00.000Z", "assistant");
  ins.run("Tyler", "2026-11-30T09:00:00.000Z", "user"); ins.run("Marcus", "2026-12-02T08:00:00.000Z", "user");
  env.DB.raw.exec(MIGRATION);
  const chats = env.DB.raw.prepare("SELECT * FROM chats ORDER BY manager").all();
  assert.equal(chats.length, 2);
  const [m, t] = chats;
  assert.equal(m.manager, "Marcus"); assert.equal(t.manager, "Tyler");
  for (const c of chats) {
    assert.match(c.id, CHAT_ID_RE);                           // the Worker's chat-id rule accepts it
    assert.equal(c.title_iv, null); assert.equal(c.title_ct, null);
  }
  assert.equal(m.created_at, "2026-12-01T10:00:00.000Z"); assert.equal(m.updated_at, "2026-12-02T08:00:00.000Z");
  assert.equal(env.DB.raw.prepare("SELECT COUNT(*) n FROM messages WHERE chat_id IS NULL").get().n, 0);
  assert.equal(env.DB.raw.prepare("SELECT COUNT(*) n FROM messages WHERE chat_id = ?").get(m.id).n, 3);
  // a second run stops at its first line, before touching anything
  assert.throws(() => env.DB.raw.exec(MIGRATION), /duplicate column/);
  assert.equal(env.DB.raw.prepare("SELECT COUNT(*) n FROM chats").get().n, 2);
});

test("after the migration: /chats lists the earlier chat, and /history opens it", async () => {
  env.DB = d1(preGc1());
  // his account, set up before GC1 (the claim route now also clears chats, a table this schema lacks)
  const salt = newSalt();
  const { token, key } = await deriveKeys("correct horse battery", salt, ITER);
  env.DB.raw.prepare("INSERT INTO accounts (manager, salt, verifier_hash, created_at) VALUES ('Marcus', ?, ?, 'then')")
    .run(salt, await sha256(token));
  const me = { manager: "Marcus", token, key };
  const [u, a] = await pair(me, "old question");
  for (const t of [u, a]) {
    env.DB.raw.prepare("INSERT INTO messages (manager, ts, role, iv, ct) VALUES ('Marcus', '2026-12-01T10:00:00.000Z', ?, ?, ?)")
      .run(t.role, t.iv, t.ct);
  }
  env.DB.raw.exec(MIGRATION);
  const { chats } = await post("/chats", { manager: "Marcus", token: me.token });
  assert.equal(chats.length, 1);
  assert.equal(chats[0].messages, 2); assert.equal(chats[0].title_ct, null);
  assert.equal(chatName(await openTitle(me.key, "Marcus", chats[0].id, chats[0].title_iv, chats[0].title_ct)), "Earlier chat");
  const h = await post("/history", { manager: "Marcus", token: me.token, chat_id: chats[0].id });
  assert.deepEqual(await texts(me, h.turns), ["old question", "answer to old question"]);
  assert.equal(h.chat_id, chats[0].id);
});

test("/store makes a chat with its title; /chats and /history by chat", async () => {
  const me = await signUp();
  const a = newChatId(), b = newChatId();
  let r = await store(me, a, "How do I beat Tyler in week 9?", { title: "How do I beat Tyler in week 9?" });
  assert.deepEqual(r, { stored: 2, chat_id: a });
  await store(me, a, "and week 10?", { title: "a later title is ignored" });
  await store(me, b, "Who should I add?", { title: "Who should I add?" });
  const { chats } = await post("/chats", { manager: "Marcus", token: me.token });
  assert.deepEqual(chats.map((c) => [c.id, c.messages]), [[b, 2], [a, 4]]);        // newest first
  for (const c of chats) assert.ok(c.created_at && c.updated_at && c.title_iv && c.title_ct);
  assert.equal(await openTitle(me.key, "Marcus", a, chats[1].title_iv, chats[1].title_ct), "How do I beat Tyler in week 9?");
  // the Worker never sees a title in the clear
  const row = env.DB.raw.prepare("SELECT * FROM chats WHERE id = ?").get(a);
  assert.ok(!JSON.stringify(row).includes("Tyler in week"));
  let h = await post("/history", { manager: "Marcus", token: me.token, chat_id: a });
  assert.deepEqual(await texts(me, h.turns), ["How do I beat Tyler in week 9?", "answer to How do I beat Tyler in week 9?",
    "and week 10?", "answer to and week 10?"]);
  assert.equal(h.chat.id, a);
  assert.ok(h.turns.every((t) => typeof t.ts === "string"));                         // the page's 6-hour rule reads ts
  h = await post("/history", { manager: "Marcus", token: me.token, chat_id: b });
  assert.deepEqual(await texts(me, h.turns), ["Who should I add?", "answer to Who should I add?"]);
  // a chat he hasn't stored yet (a new chat): empty, no error
  const c = newChatId();
  h = await post("/history", { manager: "Marcus", token: me.token, chat_id: c });
  assert.deepEqual(h.turns, []); assert.equal(h.chat, null); assert.equal(h.chat_id, c);
  // bad ids and titles
  for (const bad of ["short", "x".repeat(23), "a/b".padEnd(22, "c"), 7]) {
    assert.equal((await call("/history", { manager: "Marcus", token: me.token, chat_id: bad })).status, 400);
    assert.equal((await call("/store", { manager: "Marcus", token: me.token, chat_id: bad, turns: await pair(me, "q") })).status, 400);
  }
  assert.equal((await call("/store", { manager: "Marcus", token: me.token, chat_id: c, turns: await pair(me, "q"),
    title: { iv: "a b", ct: "c" } })).status, 400);
  assert.equal((await call("/store", { manager: "Marcus", token: me.token, chat_id: c, turns: await pair(me, "q"),
    title: { iv: "aa", ct: "x".repeat(LIMITS.titleChars + 1) } })).status, 400);
});

test("keep 30: the 31st chat drops the oldest, with its messages, in one batch", async () => {
  const me = await signUp();
  const ids = [];
  for (let i = 0; i < 30; i++) { ids.push(newChatId()); await store(me, ids[i], `q${i}`, { title: `q${i}` }); }
  // spread the times (one millisecond apart could tie): chat i last used i hours ago, so ids[29] is the oldest
  ids.forEach((id, i) => env.DB.raw.prepare("UPDATE chats SET updated_at = ?, created_at = ? WHERE id = ?")
    .run(new Date(Date.now() - (i + 1) * H).toISOString(), new Date(Date.now() - (i + 1) * H).toISOString(), id));
  assert.equal(env.DB.raw.prepare("SELECT COUNT(*) n FROM chats").get().n, 30);
  const newest = newChatId();
  await store(me, newest, "the 31st", { title: "the 31st" });
  const left = env.DB.raw.prepare("SELECT id FROM chats WHERE manager = 'Marcus'").all().map((r) => r.id);
  assert.equal(left.length, LIMITS.keepChats);
  assert.ok(!left.includes(ids[29]) && left.includes(newest) && left.includes(ids[28]));
  assert.equal(env.DB.raw.prepare("SELECT COUNT(*) n FROM messages WHERE chat_id = ?").get(ids[29]).n, 0);
  assert.equal(env.DB.raw.prepare("SELECT COUNT(*) n FROM messages").get().n, 60);
  // another manager's chats don't count toward Marcus's 30
  const ty = await signUp("Tyler", "ZZZZ-YYYY-XXXX");
  await store(ty, newChatId(), "Tyler's");
  assert.equal(env.DB.raw.prepare("SELECT COUNT(*) n FROM chats WHERE manager = 'Marcus'").get().n, 30);
  assert.equal(env.DB.raw.prepare("SELECT COUNT(*) n FROM chats WHERE manager = 'Tyler'").get().n, 1);
});

test("the 500-turn cap stays, and a chat it empties goes too", async () => {
  const me = await signUp();
  const a = newChatId(), b = newChatId();
  await store(me, a, "first");
  for (let i = 0; i < LIMITS.keepTurns / 2; i++) await store(me, b, `q${i}`);
  assert.equal(env.DB.raw.prepare("SELECT COUNT(*) n FROM messages").get().n, LIMITS.keepTurns);
  assert.equal(env.DB.raw.prepare("SELECT COUNT(*) n FROM chats WHERE id = ?").get(a).n, 0);
});

test("/delete_chat: one of his chats; another manager's token is refused; his own chats only", async () => {
  const me = await signUp();
  const ty = await signUp("Tyler", "ZZZZ-YYYY-XXXX");
  const a = newChatId(), b = newChatId();
  await store(me, a, "keep me"); await store(me, b, "delete me");
  await store(ty, b, "Tyler's chat with the same id");                               // (manager, id) is his own
  // Tyler's token can't delete Marcus's chat
  let [s] = await jsonOf(await call("/delete_chat", { manager: "Marcus", token: ty.token, chat_id: b }));
  assert.equal(s, 401);
  // Tyler deleting "b" deletes his own "b" only
  assert.deepEqual(await post("/delete_chat", { manager: "Tyler", token: ty.token, chat_id: b }), { deleted: true });
  assert.equal(env.DB.raw.prepare("SELECT COUNT(*) n FROM messages WHERE manager = 'Marcus' AND chat_id = ?").get(b).n, 2);
  assert.deepEqual(await post("/delete_chat", { manager: "Marcus", token: me.token, chat_id: b }), { deleted: true });
  assert.equal(env.DB.raw.prepare("SELECT COUNT(*) n FROM messages WHERE chat_id = ?").get(b).n, 0);
  assert.deepEqual((await post("/chats", { manager: "Marcus", token: me.token })).chats.map((c) => c.id), [a]);
  assert.deepEqual(await post("/delete_chat", { manager: "Marcus", token: me.token, chat_id: b }), { deleted: false });
  [s] = await jsonOf(await call("/delete_chat", { manager: "Marcus", token: me.token }));
  assert.equal(s, 400);
});

test("/clear deletes every chat and message of his, nobody else's", async () => {
  const me = await signUp();
  const ty = await signUp("Tyler", "ZZZZ-YYYY-XXXX");
  await store(me, newChatId(), "a"); await store(me, newChatId(), "b"); await store(ty, newChatId(), "t");
  assert.deepEqual(await post("/clear", { manager: "Marcus", token: me.token }), { cleared: true });
  assert.equal(env.DB.raw.prepare("SELECT COUNT(*) n FROM chats WHERE manager = 'Marcus'").get().n, 0);
  assert.equal(env.DB.raw.prepare("SELECT COUNT(*) n FROM messages WHERE manager = 'Marcus'").get().n, 0);
  assert.equal(env.DB.raw.prepare("SELECT COUNT(*) n FROM chats WHERE manager = 'Tyler'").get().n, 1);
  assert.deepEqual((await post("/chats", { manager: "Marcus", token: me.token })).chats, []);
});

test("a new invite deletes his chats with his history", async () => {
  const first = await signUp("Marcus", "AAAA-BBBB-CCCC");
  await store(first, newChatId(), "old");
  await signUp("Marcus", "DDDD-EEEE-FFFF");
  assert.equal(env.DB.raw.prepare("SELECT COUNT(*) n FROM chats").get().n, 0);
});

test("old pages (no chat_id) still work: they continue his newest chat", async () => {
  const me = await signUp();
  // his first store ever, from an old page: a chat is made for it
  let r = await store(me, null, "from the old page");
  assert.match(r.chat_id, CHAT_ID_RE);
  const first = r.chat_id;
  r = await store(me, null, "again");
  assert.equal(r.chat_id, first);
  const b = newChatId();
  await store(me, b, "a new chat on the new page");
  // the old page's /history: the newest chat, as before
  let h = await post("/history", { manager: "Marcus", token: me.token, limit: 50 });
  assert.equal(h.chat_id, b);
  assert.deepEqual(await texts(me, h.turns), ["a new chat on the new page", "answer to a new chat on the new page"]);
  // and its sign-in check (limit 1) works
  h = await post("/history", { manager: "Marcus", token: me.token, limit: 1 });
  assert.equal(h.turns.length, 1);
  // no chats at all: nothing, no error
  await post("/clear", { manager: "Marcus", token: me.token });
  h = await post("/history", { manager: "Marcus", token: me.token });
  assert.deepEqual(h.turns, []); assert.equal(h.chat_id, null); assert.equal(h.chat, null);
});

test("turns stored with no chat (between the migration and the deploy) join one untitled chat", async () => {
  const me = await signUp();
  const [u, a] = await pair(me, "stored by the old Worker");
  for (const t of [u, a]) {
    env.DB.raw.prepare("INSERT INTO messages (manager, ts, role, iv, ct) VALUES ('Marcus', '2026-12-02T10:00:00.000Z', ?, ?, ?)")
      .run(t.role, t.iv, t.ct);
  }
  const { chats } = await post("/chats", { manager: "Marcus", token: me.token });
  assert.equal(chats.length, 1); assert.equal(chats[0].messages, 2); assert.equal(chats[0].title_ct, null);
  assert.equal(env.DB.raw.prepare("SELECT COUNT(*) n FROM messages WHERE chat_id IS NULL").get().n, 0);
});

test("the Worker's own chat ids match the page's", () => {
  for (let i = 0; i < 50; i++) { assert.match(workerChatId(), CHAT_ID_RE); assert.ok(isChatId(newChatId())); }
  assert.notEqual(newChatId(), newChatId());
});

// ------------------------------------------------------------------ the page's pure parts

test("a title is sealed to its manager and chat (AAD gm-title-v1|manager|chat)", async () => {
  const { key } = await deriveKeys("correct horse battery", newSalt(), ITER);
  const a = newChatId(), b = newChatId();
  const box = await sealTitle(key, "Marcus", a, "Who should I add?");
  assert.equal(await openTitle(key, "Marcus", a, box.iv, box.ct), "Who should I add?");
  assert.equal(await open(key, box.iv, box.ct, aadForTitle("Marcus", a)), "Who should I add?");
  assert.equal(new TextDecoder().decode(aadForTitle("Marcus", a)), `gm-title-v1|Marcus|${a}`);
  await assert.rejects(open(key, box.iv, box.ct, aadForTitle("Marcus", b)));        // another chat
  await assert.rejects(open(key, box.iv, box.ct, aadForTitle("Tyler", a)));         // another manager
  await assert.rejects(open(key, box.iv, box.ct, aadFor("Marcus", "user")));        // not a turn
  assert.equal(await openTitle(key, "Marcus", b, box.iv, box.ct), "");              // won't open: no title
  assert.equal(await openTitle(key, "Marcus", a, null, null), "");
  const again = await sealTitle(key, "Marcus", a, "Who should I add?");
  assert.notEqual(again.iv, box.iv);                                                 // a fresh IV each time
  // the turns' AAD is unchanged, so turns stored before GC1 still open
  assert.equal(new TextDecoder().decode(aadFor("Marcus", "user")), "gm-turn-v1|Marcus|user");
});

test("the 6-hour rule: a pure function with an injected clock", () => {
  assert.equal(FRESH_AFTER_HOURS, 6);
  const now = Date.parse("2026-12-02T20:00:00.000Z");
  assert.equal(needsFresh("2026-12-02T14:00:00.000Z", now), false);              // exactly 6 hours: stays
  assert.equal(needsFresh("2026-12-02T14:01:00.000Z", now), false);
  assert.equal(needsFresh("2026-12-02T13:59:00.000Z", now), true);
  assert.equal(needsFresh("2026-12-02T13:00:00.000Z", now + 0), true);              // 7 hours
  assert.equal(needsFresh(null, now), false);                                        // an empty chat
  assert.equal(needsFresh("not a date", now), false);
  assert.equal(needsFresh("2026-12-02T19:00:00.000Z", now + 7 * H), true);           // the clock moved 7 hours
});

test("titles: the first question, cut to about 60 characters", () => {
  assert.equal(titleOf("  How do I   beat Tyler\nin week 9? "), "How do I beat Tyler in week 9?");
  const long = "What happens to my title odds if I drop Theo Banks for the best free agent this week and next?";
  const t = titleOf(long);
  assert.ok(t.length <= TITLE_CHARS && t.endsWith("…") && long.startsWith(t.slice(0, -1)), t);
  assert.ok(!/\s…$/.test(t));
  assert.ok(titleOf("x".repeat(200)).length <= TITLE_CHARS);
  assert.equal(chatName(""), "Earlier chat");
  assert.equal(chatName("Who should I add?"), "Who should I add?");
});

test("chat dates: today's time, this year's day, older with the year", () => {
  const now = new Date(2026, 11, 2, 15, 0).getTime();
  assert.equal(chatDate(new Date(2026, 11, 2, 9, 5).toISOString(), now), "9:05 AM");
  assert.equal(chatDate(new Date(2026, 11, 2, 13, 41).toISOString(), now), "1:41 PM");
  assert.equal(chatDate(new Date(2026, 11, 1, 22, 0).toISOString(), now), "Tue 12-01");
  assert.equal(chatDate(new Date(2025, 10, 30, 22, 0).toISOString(), now), "11-30-25");
  assert.equal(chatDate("nope", now), "");
});

test("the page: only the open chat's turns go with a question; the menu and the chats sheet", () => {
  const js = pub("app.js");
  // the question's turns are the open chat's (loadChat replaces them; startNew empties them)
  // (GP1: a pricing card goes to the GM as its plain text, forModel; the stream is shared with the GM's read)
  assert.match(js, /const prior = fitTurns\(turns\.map\(forModel\), text, who\.manager, who\.token\);/);
  assert.match(js, /await stream\(\{ manager: who\.manager, token: who\.token, chat_id: open0\.id, turns: prior, message: text \}, bubble,/);
  assert.match(js, /async function startNew\([^)]*\) \{\n\s+chat = \{ id: newChatId\(\), title: "", stored: false \};\n\s+turns = \[\];/);
  assert.match(js, /chat_id: open0\.id/);
  // still: model text only through render(), nothing secret in localStorage, the session record
  const inner = [...js.matchAll(/\.innerHTML\s*=\s*([^;]+);/g)].map((m) => m[1].trim());
  assert.deepEqual([...new Set(inner)], ["render(text)", "render(answer)"]);
  assert.deepEqual([...js.matchAll(/localStorage\.setItem\(([^,]+),/g)].map((m) => m[1].trim()), ["SEEN"]);
  assert.match(js, /st\.put\(id, CHAT\)/);                          // the open chat's id, beside the session
  const html = pub("index.html");
  const menu = [...html.matchAll(/role="menuitem" id="(\w+)"[^>]*>([^<]+)</g)].map((m) => m[2]);
  assert.deepEqual(menu, ["New chat", "Chats", "Add to Home Screen", "Clear my history", "Sign out on this phone"]);
  assert.match(html, /id="chats" hidden/); assert.match(html, /id="sub" hidden/);
  assert.match(js, /"Delete this chat\?"\), document\.createTextNode\(" This can't be undone\."\)/);
});

// ------------------------------------------------------------------ the prompt

test("GENERAL: earlier answers may come from an earlier run; don't correct them", () => {
  assert.match(GENERAL, /Earlier answers in this chat may come from an earlier run\. Numbers move between runs; that's not an error\./);
  assert.match(GENERAL, /Don't correct or apologise for them\./);
  assert.match(GENERAL, /since the 8:06 AM run, Garrett's odds went from 72\.9% to 73\.9%/);
  assert.match(GENERAL, /Answer the question asked\. Bring up an earlier answer only when he asks about it, or when it was wrong on the same run's data\./);
});

// ------------------------------------------------------------------ the chart's reference label

test("refText: the value isn't appended when the label already says it", () => {
  assert.equal(refText({ label: "season avg 40.1", value: 40.1 }, "pts"), "season avg 40.1");     // as written
  assert.equal(refText({ label: "season avg 40.1 pts", value: 40.1 }, "pts"), "season avg 40.1 pts");   // with the unit
  assert.equal(refText({ label: "avg 40.1", value: 40.123 }, "pts"), "avg 40.1");                // at the chart's precision
  assert.equal(refText({ label: "50% line", value: 50 }, "%"), "50% line");
  assert.equal(refText({ label: "floor −2", value: -2 }, ""), "floor −2");
  // the other case: the value is added
  assert.equal(refText({ label: "season avg", value: 40.1 }, "pts"), "season avg 40.1 pts");
  assert.equal(refText({ label: "coin flip", value: 50 }, "%"), "coin flip 50.0%");     // DEC1
  assert.equal(refText({ label: "140.1 line", value: 40.1 }, ""), "140.1 line 40.1");            // not inside another number
  assert.equal(refText({ label: "avg 40", value: 40.1 }, ""), "avg 40 40.1");
  assert.equal(refText({ label: "", value: 7 }, "games"), "7 games");
  // and in the drawn bar chart
  const v = validate({ kind: "bar", title: "t", unit: "pts", labels: ["a", "b"], series: [{ name: "s", values: [44, 38] }],
    ref: { value: 40.1, label: "season avg 40.1" } });
  assert.ok(v.ok);
  const out = svg(v.spec, 360);
  assert.ok(out.includes(">season avg 40.1</text>") && !out.includes("40.1 40.1"));
});

// the ref label's text box and the drawn marks, read back from the SVG
function refBox(out) {
  const m = out.match(/<text x="([\d.]+)" y="([\d.]+)" class="gm-r"( text-anchor="(\w+)")? font-size="11">([^<]*)<\/text>/);
  if (!m) return null;
  const x = Number(m[1]), y = Number(m[2]), w = Math.ceil(m[5].length * 11 * 0.58) + 2;
  return { x0: m[4] === "end" ? x - w : x, x1: m[4] === "end" ? x : x + w, y0: y - 9, y1: y + 3, words: m[5] };
}
function marksOf(out) {
  const pts = [...out.matchAll(/<circle cx="([\d.]+)" cy="([\d.]+)" r="3"/g)].map((m) => ({ x: +m[1], y: +m[2] }));
  const segs = [];
  for (const m of out.matchAll(/<polyline points="([^"]+)"/g)) {
    const p = m[1].split(" ").map((q) => q.split(",").map(Number));
    for (let i = 1; i < p.length; i++) segs.push([p[i - 1], p[i]]);
  }
  return { pts, segs };
}
function clear(box, { pts, segs }) {
  for (const p of pts) {
    const cx = Math.max(box.x0, Math.min(p.x, box.x1)), cy = Math.max(box.y0, Math.min(p.y, box.y1));
    if ((cx - p.x) ** 2 + (cy - p.y) ** 2 < 9) return false;
  }
  for (const [[a, b], [c, d]] of segs) {
    for (let k = 0; k <= 200; k++) {
      const x = a + ((c - a) * k) / 200, y = b + ((d - b) * k) / 200;
      if (x > box.x0 && x < box.x1 && y > box.y0 && y < box.y1) return false;
    }
  }
  return true;
}
const lineSpec = (values, ref, more = {}) => {
  const v = validate({ kind: "line", title: "Last 15", unit: "pts", labels: values.map((_, i) => `G${i + 1}`),
    series: [{ name: "Franz Wagner", values }], ref, ...more });
  assert.ok(v.ok, v.reason);
  return v.spec;
};

test("the ref label sits in clear space: points on the ref line", () => {
  const spec = lineSpec(Array(15).fill(40.1), { value: 40.1, label: "season avg 40.1" });
  for (const W of [300, 362, 480]) {
    const out = svg(spec, W);
    const box = refBox(out);
    assert.ok(box, "the label is drawn");
    assert.equal(box.words, "season avg 40.1");
    assert.ok(clear(box, marksOf(out)), `W=${W}: over a mark ${JSON.stringify(box)}`);
  }
});

test("the ref label moves below the line when the data is above it on the right", () => {
  const vals = [30, 31, 29, 33, 32, 35, 36, 42, 42.5, 42, 43, 42, 42.5, 42, 43];   // just above the line on the right
  const out = svg(lineSpec(vals, { value: 40.1, label: "season avg" }), 362);
  const box = refBox(out);
  assert.ok(box && box.words === "season avg 40.1 pts");
  assert.ok(clear(box, marksOf(out)));
  const yRef = Number(out.match(/<line x1="[\d.]+" x2="[\d.]+" y1="([\d.]+)"[^>]*class="gm-ref"/)[1]);
  assert.ok(box.y0 > yRef, "below the line");
});

test("no room: no label on the chart, and the Numbers table has the line", () => {
  // a zigzag through the ref line everywhere: nowhere clear
  const vals = Array.from({ length: 30 }, (_, i) => (i % 2 ? 44 : 36));
  const spec = lineSpec(vals, { value: 40, label: "season avg" });
  const out = svg(spec, 300);
  assert.equal(refBox(out), null);
  assert.ok(out.includes('class="gm-ref"'));                      // the line itself is drawn, with its <title>
  assert.deepEqual(tableOf(spec).foot, [["season avg", "40.0 pts"]]);   // DEC1
  // refSpot directly: a box hemmed in everywhere is refused
  const F = { L: 40, R: 300, T: 20, B: 200 };
  const wall = [{ x1: 40, y1: 90, x2: 300, y2: 90 }, { x1: 40, y1: 110, x2: 300, y2: 110 }];
  assert.equal(refSpot(80, 100, F, wall), null);
  assert.deepEqual(refSpot(80, 100, F, []), { x: 300, y: 90, anchor: "end" });
});
