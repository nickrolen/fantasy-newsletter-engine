// GM4 (claude/HANDOFF_GM4_MOVES_THROUGH_THE_GM_2026-12-07.md; LEAGUE_RULES rule 17): moves through the GM.
// propose_move only when MOVES_LIVE; the check job's store and dispatch (the id only); the runner's routes; the
// Confirm card's expiry (its time, and a conflicting receipt); one receipt with a unique code a Confirm; another
// manager's later check or Confirm for the same player refused with the first receipt named; the pending list in
// every GM's context; the callback's states; every route authenticated, same-origin, his own only; the 0005
// migration; the page's pure parts; and the flow end to end (propose -> check -> Confirm -> apply -> callback).
// Made-up league (Marcus, Tyler, Dana, Jordan). node --test; node:sqlite plays D1; GitHub and Anthropic are fakes.
import { test, beforeEach } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { DatabaseSync } from "node:sqlite";

import worker, { normInvite, sha256, buildRequest, movesLive } from "../src/index.js";
import { normMove, addsOf, newCode, CODE_ALPHABET, CODE_RE, MoveRefused, MOVE_DEF, postLine, pendingText, VALID_S,
  CHECK_TIMEOUT_S } from "../src/moves.js";
import { MOVES_ON, MOVES_OFF, GENERAL } from "../src/prompt.js";
import { deriveKeys, newSalt } from "../public/client_crypto.js";
import { cardTurn, parseCard, cardText } from "../public/pricing.js";
import { moveCardView, outcomeOf, moveCardText, moveBody, doneText } from "../public/moves.js";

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
    GITHUB_MOVE_WORKFLOW: "entry.yml", GITHUB_REF: "main", MOVES_LIVE: "true" };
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

// ------------------------------------------------------------------ the pure parts

test("normMove: his own move in the ledger grammar's shape, or his own trade block; nothing else", () => {
  assert.deepEqual(normMove(MGRS, "Marcus", "+Chet Holmgren to IL"), { kind: "move", text: "Marcus move: +Chet Holmgren to IL" });
  assert.deepEqual(normMove(MGRS, "Marcus", "marcus move:  +A  -B"), { kind: "move", text: "Marcus move: +A -B" });
  assert.deepEqual(normMove(MGRS, "Marcus", "Marcus: IL-Theo Banks -Sam Free"), { kind: "move", text: "Marcus move: IL-Theo Banks -Sam Free" });
  assert.deepEqual(normMove(MGRS, "Marcus", "Block: marcus on the block Theo Banks"), { kind: "block", text: "Block: Marcus on the block Theo Banks" });
  for (const [t, why] of [["Tyler move: +A -B", /only Marcus's own/], ["Block: Tyler selling", /only Marcus's own trade block/],
    ["Trade: Marcus gets A; Tyler gets B", /trades/], ["Injury: A knee, back 12/20", /ledger grammar/], ["claim Chet", /ledger grammar/],
    ["", /no move/], [null, /no move/], ["+A\n-B", /one line/], ["+A <b>", /ledger grammar/], ["+" + "A".repeat(400), /limited/]]) {
    assert.throws(() => normMove(MGRS, "Marcus", t), (e) => e instanceof MoveRefused && why.test(e.message), String(t));
  }
  assert.deepEqual(addsOf("Marcus move: +Chet Holmgren -Sam Free IL+Theo Banks"), ["Chet Holmgren"]);
  assert.deepEqual(addsOf("Marcus move: +Chet Holmgren to IL"), ["Chet Holmgren"]);
  assert.deepEqual(addsOf("Marcus move: IL-Nickeil Alexander-Walker -Sam Free"), []);
});

test("a receipt's code: 4 characters, no 0/O or 1/I/L (move_ledger.GM_CODE_RE)", () => {
  assert.equal(CODE_ALPHABET.length, 31);
  for (const c of "01OIL") assert.ok(!CODE_ALPHABET.includes(c));
  for (let i = 0; i < 200; i++) assert.match(newCode(), CODE_RE);
  assert.equal(postLine({ post_body: "Tyler: +Chet Holmgren to IL (claim, joins Mon 12-14)" }, "K7Q2", Date.parse("2026-12-09T22:14:00Z")),
    "Tyler: +Chet Holmgren to IL (claim, joins Mon 12-14) · GM #K7Q2 · 2:14 PM");
});

// ------------------------------------------------------------------ the switch

test("propose_move only when moves are live: the tools, the rules, the routes", async () => {
  const off = { ...env, MOVES_LIVE: "false" };
  const a = buildRequest(off, "Marcus", "{}", [{ role: "user", content: "x" }], "2026-12-07");
  assert.ok(!a.tools.some((t) => t.name === "propose_move"));
  assert.equal(a.system[0].text, `${GENERAL}\n\n${MOVES_OFF}`);
  assert.match(MOVES_OFF, /Moves through the GM start soon; for now, post it in the group chat as usual\./);
  const b = buildRequest(env, "Marcus", "{}", [{ role: "user", content: "x" }], "2026-12-07", { pending: "Pending moves (binding…)" });
  assert.equal(b.tools.at(-1).name, "propose_move"); assert.deepEqual(b.tools.at(-1), MOVE_DEF);
  assert.equal(b.system[0].text, `${GENERAL}\n\n${MOVES_ON}`);
  assert.match(b.system[2].text, /Pending moves \(binding…\)$/);
  assert.match(MOVES_ON, /use propose_move/); assert.match(MOVES_ON, /Never say it's done until the receipt comes back/);
  assert.match(MOVES_ON, /Not through you: contingencies/); assert.match(MOVES_ON, /already claimed by Garrett, GM #K7Q2/);
  // the routes refuse while it's off; the status says so
  env.MOVES_LIVE = "false";
  await signUp("Marcus");
  assert.deepEqual(await status("Marcus"), [200, { live: false, moves: [] }]);
  const [s, e] = await confirm("Marcus", CHAT);
  assert.equal(s, 403); assert.match(e.error, /aren't live yet/);
  // and the GM is told if it tries anyway
  const seen = fakeNet({ rounds: proposeRounds("+Chet Holmgren to IL") });
  await withSnapshot();
  const p = await propose("Marcus", "+Chet Holmgren to IL", seen);
  assert.equal(p.mid, undefined); assert.equal(seen.github.length, 0);
  assert.match(JSON.stringify(seen.anthropic[1].messages.at(-1)), /aren't live yet/);
});

test("MOVES_LIVE: true for everyone, false for nobody, or a list of managers (Nick's test before the announcement)", async () => {
  for (const [v, m, want] of [["true", "Tyler", true], ["TRUE", null, true], ["false", "Marcus", false], ["", "Marcus", false],
    [undefined, "Marcus", false], ["Marcus", "Marcus", true], ["Marcus", "Tyler", false], ["Marcus, Dana", "Dana", true],
    ["Marcus", null, false], ["yes", "Marcus", false]]) {
    assert.equal(movesLive({ MOVES_LIVE: v }, m), want, `${v} ${m}`);
  }
  env.MOVES_LIVE = "Marcus";
  await signUp("Marcus"); await signUp("Tyler");
  assert.equal((await status("Marcus"))[1].live, true);
  assert.deepEqual(await status("Tyler"), [200, { live: false, moves: [] }]);
  assert.ok(buildRequest(env, "Marcus", "{}", [], "d").tools.some((t) => t.name === "propose_move"));
  assert.ok(!buildRequest(env, "Tyler", "{}", [], "d").tools.some((t) => t.name === "propose_move"));
});

// ------------------------------------------------------------------ the check

test("propose_move stores a check job, dispatches ask.yml with the id only, and the runner gets the move", async () => {
  await signUp("Marcus");
  await withSnapshot();
  const seen = fakeNet({ rounds: proposeRounds("+Chet Holmgren to IL") });
  const p = await propose("Marcus", "+Chet Holmgren to IL", seen);
  assert.match(p.mid, /^[A-Za-z0-9_-]{22}$/);
  assert.deepEqual(p.evs.find((e) => e.event === "move").data, { mid: p.mid, text: "Marcus move: +Chet Holmgren to IL", kind: "move" });
  assert.equal(seen.github.length, 1);
  assert.equal(seen.github[0].url, "https://api.github.com/repos/nickrolen/newsletter-state/actions/workflows/ask.yml/dispatches");
  assert.deepEqual(seen.github[0].body, { ref: "main", inputs: { job: p.mid, kind: "check" } });   // never the move
  const r = row(p.mid);
  assert.equal(r.state, "checking"); assert.equal(r.manager, "Marcus"); assert.equal(r.chat_id, CHAT);
  // one check running a manager: a second proposal is refused, and no dispatch
  const p2 = await propose("Marcus", "+Sam Free -Theo Banks", seen);
  assert.equal(p2.mid, undefined); assert.equal(seen.github.length, 1);
  // the runner: the move and the pending receipts, by the id, with the upload token only
  const [s, j] = await jsonOf(await getJob(p.mid));
  assert.equal(s, 200);
  assert.deepEqual(j, { purpose: "check", id: p.mid, manager: "Marcus", kind: "move", text: "Marcus move: +Chet Holmgren to IL", pending: [] });
  assert.equal((await getJob(p.mid, { origin: null, headers: { Authorization: "Bearer nope" } })).status, 401);
  assert.equal((await getJob(p.mid, { origin: "https://gm.test", headers: runner.headers })).status, 403);
  assert.equal((await getJob("x".repeat(22))).status, 404);
  assert.equal((await getJob("short")).status, 400);
  // the result: the Confirm card's numbers; a result that isn't his own team's move is refused
  let [s2] = await jsonOf(await post("/move_checked", { job: p.mid, verdict: "ok",
    result: checked("Tyler", "Tyler move: +Chet Holmgren to IL", ["Chet Holmgren"], ["Chet Holmgren"]) }));
  assert.equal(s2, 400);
  [s2] = await jsonOf(await post("/move_checked", { job: p.mid, verdict: "ok",
    result: checked("Marcus", "Marcus move: +Chet Holmgren to IL", ["Chet Holmgren"], ["Chet Holmgren"]) }));
  assert.equal(s2, 200);
  const after = row(p.mid);
  assert.equal(after.state, "checked");
  assert.ok(after.valid_until <= Math.floor(Date.now() / 1000) + VALID_S);
  assert.deepEqual(env.DB.raw.prepare("SELECT player FROM move_players WHERE move_id = ?").all(p.mid).map((x) => x.player), ["Chet Holmgren"]);
  const [, st] = await status("Marcus");
  assert.equal(st.moves[0].state, "checked"); assert.equal(st.moves[0].when, "joins Mon 12-14 · uses your week-7 add (0 left)");
  assert.equal(st.moves[0].check, undefined);                                // never the check's JSON
  // a late or second result is dropped
  [s2] = await jsonOf(await post("/move_checked", { job: p.mid, verdict: "ok", result: {} }));
  assert.equal(s2, 409);
});

test("a refusal shows the ledger's words, with no button; no result in 5 minutes fails (Check again)", async () => {
  await signUp("Marcus");
  await withSnapshot();
  const seen = fakeNet({ rounds: proposeRounds("+Sam Free -Theo Banks") });
  const p = await propose("Marcus", "+Sam Free -Theo Banks", seen);
  await getJob(p.mid);
  await post("/move_checked", { job: p.mid, verdict: "refused", result: { verdict: "refused", reason: "Marcus has used 3 of 3 adds in week 7" } });
  let [, st] = await status("Marcus");
  assert.equal(st.moves[0].state, "refused"); assert.equal(st.moves[0].reason, "Marcus has used 3 of 3 adds in week 7");
  const v = moveCardView({ mid: p.mid, text: "Marcus move: +Sam Free -Theo Banks" }, st.moves[0]);
  assert.equal(v.head, "Not allowed"); assert.deepEqual(v.buttons, []); assert.equal(v.reason, "Marcus has used 3 of 3 adds in week 7.");
  // a second check (no cap on checks): this one never comes back
    const p2 = await propose("Marcus", "+Sam Free -Theo Banks", seen);
  env.DB.raw.prepare("UPDATE moves SET created = created - ? WHERE id = ?").run(CHECK_TIMEOUT_S + 5, p2.mid);
  [, st] = await status("Marcus");
  const m2 = st.moves.find((m) => m.id === p2.mid);
  assert.equal(m2.state, "failed");
  assert.deepEqual(moveCardView({ mid: p2.mid, text: m2.text }, m2).buttons, ["again"]);
  assert.equal((await post("/move_checked", { job: p2.mid, verdict: "ok", result: {} })).status, 409);
  // Check again: the same text, a new check
  const [s, again] = await jsonOf(await call("/move_check", { manager: "Marcus", token: tokens.Marcus, move: p2.mid, chat_id: CHAT }));
  assert.equal(s, 200); assert.notEqual(again.move.id, p2.mid); assert.equal(again.move.text, m2.text);
  assert.deepEqual(seen.github.at(-1).body.inputs, { job: again.move.id, kind: "check" });
});

// ------------------------------------------------------------------ Confirm

test("Confirm: one receipt with a unique code, the apply dispatched with its id; the card expires on time", async () => {
  await signUp("Marcus"); await signUp("Tyler");
  await withSnapshot();
  const seen = fakeNet({ rounds: proposeRounds("+Chet Holmgren to IL") });
  const p = await propose("Marcus", "+Chet Holmgren to IL", seen);
  await runCheck(p.mid, checked("Marcus", "Marcus move: +Chet Holmgren to IL", ["Chet Holmgren"], ["Chet Holmgren"]));
  // only his own: Tyler can't confirm or cancel it
  assert.equal((await confirm("Tyler", p.mid))[0], 404);
  assert.equal((await jsonOf(await call("/move_cancel", { manager: "Tyler", token: tokens.Tyler, move: p.mid })))[0], 404);
  const [s, b] = await confirm("Marcus", p.mid);
  assert.equal(s, 200);
  assert.equal(b.move.state, "confirmed"); assert.match(b.move.code, CODE_RE);
  const r = row(p.mid);
  assert.ok(Math.abs(r.confirmed_ms - Date.now()) < 5000); assert.equal(r.confirmed_at, new Date(r.confirmed_ms).toISOString());
  assert.equal(seen.github.at(-1).url, "https://api.github.com/repos/nickrolen/newsletter-state/actions/workflows/entry.yml/dispatches");
  assert.deepEqual(seen.github.at(-1).body, { ref: "main", inputs: { move: p.mid } });   // the id, never the move
  assert.equal(r.dispatch_ok, 1);
  // twice: the second is refused, and there is still one receipt
  const [s2, e2] = await confirm("Marcus", p.mid);
  assert.equal(s2, 409); assert.match(e2.error, new RegExp(`already confirmed \\(GM #${b.move.code}\\)`));
  assert.equal(env.DB.raw.prepare("SELECT COUNT(*) n FROM moves WHERE code IS NOT NULL").get().n, 1);
  const v = moveCardView({ mid: p.mid, text: r.text }, b.move);
  assert.equal(v.note, doneText(b.move.code, r.confirmed_ms));
  assert.match(v.note, /^Done: GM #[A-Z2-9]{4}, \d{1,2}:\d\d [AP]M\. Nick will post it in the group chat\.$/);
  // a card past its time: expired, Confirm refused
    const p2 = await propose("Marcus", "+Sam Free -Theo Banks", seen);
  await runCheck(p2.mid, checked("Marcus", "Marcus move: +Sam Free -Theo Banks", ["Sam Free", "Theo Banks"], ["Sam Free"]));
  env.DB.raw.prepare("UPDATE moves SET valid_until = ? WHERE id = ?").run(Math.floor(Date.now() / 1000) - 1, p2.mid);
  const [s3, e3] = await confirm("Marcus", p2.mid);
  assert.equal(s3, 409); assert.match(e3.error, /expired/);
  assert.equal(row(p2.mid).state, "expired");
});

test("another manager's Confirm for the same player is refused with the first receipt named; his card expires", async () => {
  await signUp("Marcus"); await signUp("Tyler");
  await withSnapshot();
  const seen = fakeNet({ rounds: proposeRounds("+Chet Holmgren to IL") });
  const a = await propose("Marcus", "+Chet Holmgren to IL", seen);
    const b = await propose("Tyler", "+Chet Holmgren -Ray Doe", seen);
  // both checked before either confirmed: neither check saw the other's receipt
  await runCheck(a.mid, checked("Marcus", "Marcus move: +Chet Holmgren to IL", ["Chet Holmgren"], ["Chet Holmgren"]));
  await runCheck(b.mid, checked("Tyler", "Tyler move: +Chet Holmgren -Ray Doe", ["Chet Holmgren", "Ray Doe"], ["Chet Holmgren"]));
  const [, ok] = await confirm("Marcus", a.mid);
  const code = ok.move.code;
  // Tyler's card is stale the moment Marcus confirms: his status says so, and his Confirm is refused on the spot
  const [, st] = await status("Tyler");
  assert.equal(st.moves[0].state, "expired");
  assert.match(st.moves[0].reason, new RegExp(`^Chet Holmgren was claimed by Marcus at \\d{1,2}:\\d\\d [AP]M \\(GM #${code}\\): check again$`));
  const [s, e] = await confirm("Tyler", b.mid);
  assert.equal(s, 409); assert.match(e.error, /expired|claimed by Marcus/);
  assert.equal(env.DB.raw.prepare("SELECT COUNT(*) n FROM moves WHERE code IS NOT NULL").get().n, 1);
  // a later proposal of the same player by another manager is refused on the spot (no check dispatched)
  const n = seen.github.length;
    const c = await propose("Tyler", "+Chet Holmgren -Ray Doe", seen);
  assert.equal(c.mid, undefined); assert.equal(seen.github.length, n);
  assert.match(JSON.stringify(c.sent.at(-1).messages.at(-1)), new RegExp(`Chet Holmgren was claimed by Marcus at .* \\(GM #${code}\\)`));
  // and a later check that does run sees the receipt: the runner gets it as pending
  const d = await propose("Tyler", "+Chet -Ray Doe", seen);
  assert.match(d.mid, /^[A-Za-z0-9_-]{22}$/);
  const [, j] = await jsonOf(await getJob(d.mid));
  assert.deepEqual(j.pending.map((x) => [x.code, x.manager, x.text]), [[code, "Marcus", "Marcus move: +Chet Holmgren to IL"]]);
});

test("his own receipt since a check makes his other card stale (the same manager's adds)", async () => {
  await signUp("Marcus");
  await withSnapshot();
  const seen = fakeNet({ rounds: proposeRounds("+Chet Holmgren to IL") });
  const a = await propose("Marcus", "+Chet Holmgren to IL", seen);
  await runCheck(a.mid, checked("Marcus", "Marcus move: +Chet Holmgren to IL", ["Chet Holmgren"], ["Chet Holmgren"]));
    const b = await propose("Marcus", "+Sam Free -Theo Banks", seen);
  await runCheck(b.mid, checked("Marcus", "Marcus move: +Sam Free -Theo Banks", ["Sam Free", "Theo Banks"], ["Sam Free"]));
  const [, ok] = await confirm("Marcus", a.mid);
  const [s, e] = await confirm("Marcus", b.mid);
  assert.equal(s, 409); assert.equal(e.error, `your move GM #${ok.move.code}, confirmed since this check, changes it: check again`);
});

test("Cancel: the card says Cancelled and nothing is reserved", async () => {
  await signUp("Marcus");
  await withSnapshot();
  const seen = fakeNet({ rounds: proposeRounds("+Chet Holmgren to IL") });
  const a = await propose("Marcus", "+Chet Holmgren to IL", seen);
  await runCheck(a.mid, checked("Marcus", "Marcus move: +Chet Holmgren to IL", ["Chet Holmgren"], ["Chet Holmgren"]));
  const [s, b] = await jsonOf(await call("/move_cancel", { manager: "Marcus", token: tokens.Marcus, move: a.mid }));
  assert.equal(s, 200); assert.equal(b.move.state, "cancelled");
  assert.equal(moveCardView({ mid: a.mid, text: b.move.text }, b.move).head, "Cancelled");
  assert.equal((await confirm("Marcus", a.mid))[0], 409);
});

// ------------------------------------------------------------------ every GM's context; the apply's callback

test("the pending receipts are in every GM's context until a snapshot's ledger carries them", async () => {
  await signUp("Marcus"); await signUp("Tyler");
  await withSnapshot();
  const seen = fakeNet({ rounds: proposeRounds("+Chet Holmgren to IL") });
  const a = await propose("Marcus", "+Chet Holmgren to IL", seen);
  await runCheck(a.mid, checked("Marcus", "Marcus move: +Chet Holmgren to IL", ["Chet Holmgren"], ["Chet Holmgren"]));
  const [, ok] = await confirm("Marcus", a.mid);
  const code = ok.move.code;
  const ask = async (m) => {
    const seen2 = fakeNet({ rounds: [[start, ...textBlock(0, "ok"), ...end("end_turn")]] });
    const r = await call("/chat", { manager: m, token: tokens[m], message: "who's free?", turns: [] });
    await r.text(); await Promise.all(waits);
    return seen2.anthropic[0].system[2].text;
  };
  const tyler = await ask("Tyler");
  assert.match(tyler, /Pending moves \(binding from their receipt times/);
  assert.match(tyler, new RegExp(`- Marcus: \\+Chet Holmgren to IL \\(claim, joins Mon 12-14\\) · GM #${code} · \\d{1,2}:\\d\\d [AP]M \\(\\w{3} \\d\\d-\\d\\d\\)`));
  assert.match(await ask("Marcus"), new RegExp(`GM #${code}`));
  // the runner applies it (entry 41) and says so; Nick's issue #57
  const [, aj] = await jsonOf(await getJob(a.mid));
  assert.deepEqual(Object.keys(aj).sort(), ["code", "confirmed_at", "id", "kind", "manager", "post_body", "purpose", "state", "text"]);
  assert.equal(aj.purpose, "apply"); assert.equal(aj.code, code);
  let [s] = await jsonOf(await post("/move_applied", { move: a.mid, verdict: "applied", entry_id: 41, issue: 57 }));
  assert.equal(s, 200);
  assert.equal(row(a.mid).state, "applied");
  assert.match(await ask("Tyler"), new RegExp(`GM #${code}`));                // the snapshot's ledger stops at 40
  await withSnapshot({ ...SNAP, built_at: new Date().toISOString(), ledger: { last_entry: 41, gm_receipts: [code] } });
  assert.doesNotMatch(await ask("Tyler"), /Pending moves/);
  // while moves are off, no list
  env.MOVES_LIVE = "false";
  [s] = await jsonOf(await post("/move_applied", { move: a.mid, verdict: "needs_nick", reason: "late" }));
  assert.equal(row(a.mid).state, "applied");                                  // applied is final
});

test("the callback's states, the catch-up list and the redispatch", async () => {
  await signUp("Marcus");
  await withSnapshot();
  let gh = 500;
  const seen = fakeNet({ rounds: proposeRounds("+Chet Holmgren to IL"), github: () => gh });
  gh = 204;
  const a = await propose("Marcus", "+Chet Holmgren to IL", seen);
  await runCheck(a.mid, checked("Marcus", "Marcus move: +Chet Holmgren to IL", ["Chet Holmgren"], ["Chet Holmgren"]));
  gh = 502;                                                                    // GitHub refuses the apply's dispatch
  const [s, ok] = await confirm("Marcus", a.mid);
  assert.equal(s, 200); assert.equal(ok.move.state, "confirmed");             // still binding
  assert.equal(row(a.mid).dispatch_ok, 0);
  // the catch-up list has it
  const [, rc] = await jsonOf(await call("/move_receipts", null, { ...runner, method: "GET" }));
  assert.deepEqual(rc.receipts.map((x) => [x.id, x.code, x.manager, x.kind]), [[a.mid, ok.move.code, "Marcus", "move"]]);
  assert.equal(rc.receipts[0].post_body, "Marcus: +Chet Holmgren to IL (claim, joins Mon 12-14)");
  assert.equal((await call("/move_receipts", null, { origin: "https://gm.test", headers: runner.headers, method: "GET" })).status, 403);
  // the next sweep (a minute on) dispatches it again
  gh = 204;
  env.DB.raw.prepare("UPDATE moves SET dispatched = dispatched - 61 WHERE id = ?").run(a.mid);
  const n = seen.github.length;
  await status("Marcus");
  assert.equal(seen.github.length, n + 1); assert.deepEqual(seen.github.at(-1).body.inputs, { move: a.mid });
  assert.equal(row(a.mid).dispatch_ok, 1);
  // needs Nick, then applied (Nick re-ran it); bad inputs
  let [s2] = await jsonOf(await post("/move_applied", { move: a.mid, verdict: "needs_nick", reason: "Chet Holmgren is reserved", issue: 58 }));
  assert.equal(s2, 200); assert.equal(row(a.mid).state, "needs_nick"); assert.equal(row(a.mid).issue, 58);
  const [, st] = await status("Marcus");
  // FX7 (D1): it binds, but it isn't in: the card says so and why (it read "Move confirmed · Done")
  const nv = moveCardView({ mid: a.mid, text: "" }, st.moves[0]);
  assert.equal(nv.head, "It didn't go in"); assert.equal(nv.reason, "Chet Holmgren is reserved."); assert.match(nv.note, /Nick is ruling on it\.$/);
  [s2] = await jsonOf(await post("/move_applied", { move: a.mid, verdict: "applied", entry_id: 42 }));
  assert.equal(row(a.mid).state, "applied"); assert.equal(row(a.mid).applied_entry_id, 42); assert.equal(row(a.mid).issue, 58);
  assert.equal((await post("/move_applied", { move: a.mid, verdict: "maybe" })).status, 400);
  assert.equal((await post("/move_applied", { move: a.mid, verdict: "applied", entry_id: "41" })).status, 400);
  assert.equal((await post("/move_applied", { move: "x".repeat(22), verdict: "applied" })).status, 404);
  assert.equal((await post("/move_applied", { move: a.mid, verdict: "applied" }, { origin: null, headers: {} })).status, 401);
  const [, rc2] = await jsonOf(await call("/move_receipts", null, { ...runner, method: "GET" }));
  assert.deepEqual(rc2.receipts, []);
});

test("every page route needs his sign-in and this address; the runner's need the upload token and no browser", async () => {
  await signUp("Marcus");
  for (const p of ["/move_status", "/move_confirm", "/move_cancel", "/move_check"]) {
    assert.equal((await call(p, { manager: "Marcus", token: "x".repeat(30), move: CHAT })).status, 401, p);
    assert.equal((await call(p, { manager: "Marcus", token: tokens.Marcus, move: CHAT }, { origin: "https://evil.test" })).status, 403, p);
    assert.equal((await call(p, { manager: "Bob", token: tokens.Marcus, move: CHAT })).status, 400, p);
  }
  for (const p of ["/move_checked", "/move_applied"]) {
    assert.equal((await post(p, { job: CHAT, move: CHAT }, { origin: null, headers: { Authorization: "Bearer no" } })).status, 401, p);
    assert.equal((await post(p, { job: CHAT, move: CHAT }, { origin: "https://gm.test", headers: runner.headers })).status, 403, p);
  }
});

// ------------------------------------------------------------------ the migration; the page's parts

test("0005: on a pre-GM4 database; the same columns as schema.sql; a second run changes nothing", () => {
  const pre = SCHEMA.replace(/-- GM4 \(12-07\): moves through the GM[\s\S]*?CREATE INDEX IF NOT EXISTS move_players_by_player[^\n]*\n/, "");
  assert.ok(!/CREATE TABLE IF NOT EXISTS moves/.test(pre));
  const db = new DatabaseSync(":memory:");
  db.exec(pre);
  db.exec(M0005);
  db.exec(M0005);
  const fresh = new DatabaseSync(":memory:");
  fresh.exec(SCHEMA);
  for (const t of ["moves", "move_players"]) {
    const cols = (d) => d.prepare(`PRAGMA table_info(${t})`).all().map((c) => [c.name, c.type, c.notnull, c.pk]);
    assert.deepEqual(cols(db), cols(fresh), t);
  }
  const idx = (d) => d.prepare("SELECT name FROM sqlite_master WHERE type = 'index' AND tbl_name IN ('moves', 'move_players') ORDER BY name").all().map((x) => x.name);
  assert.deepEqual(idx(db), idx(fresh));
  // one check running a manager; a code once
  db.prepare("INSERT INTO moves (id, manager, kind, text, state, created) VALUES ('a', 'Marcus', 'move', 'x', 'checking', 1)").run();
  assert.throws(() => db.prepare("INSERT INTO moves (id, manager, kind, text, state, created) VALUES ('b', 'Marcus', 'move', 'x', 'checking', 1)").run(), /UNIQUE/);
  db.prepare("INSERT INTO moves (id, manager, kind, text, state, created, code) VALUES ('c', 'Tyler', 'move', 'x', 'confirmed', 1, 'K7Q2')").run();
  assert.throws(() => db.prepare("INSERT INTO moves (id, manager, kind, text, state, created, code) VALUES ('d', 'Dana', 'move', 'x', 'confirmed', 1, 'K7Q2')").run(), /UNIQUE/);
});

test("the move cards: views, outcomes, and what the GM sees", () => {
  const card = { kind: "move", mid: CHAT, text: "Marcus move: +Chet Holmgren to IL" };
  assert.equal(parseCard(cardTurn(card)).mid, CHAT);
  assert.equal(cardText(card), "[Proposed a move through the GM: +Chet Holmgren to IL]");
  assert.equal(moveBody("Block: Marcus on the block Theo Banks"), "Trade block: on the block Theo Banks");
  const now = 1_800_000_000;
  let v = moveCardView(card, { id: CHAT, state: "checking", text: card.text }, null, now);
  assert.equal(v.head, "Checking"); assert.ok(v.spin);
  v = moveCardView(card, { state: "checked", text: card.text, when: "joins Mon 12-14 · uses your week-7 add (0 left)", expires: now + 600 }, null, now);
  assert.equal(v.head, "Confirm this move?"); assert.deepEqual(v.buttons, ["cancel", "confirm"]);
  assert.equal(v.line, "joins Mon 12-14 · uses your week-7 add (0 left) · can't be undone");
  v = moveCardView(card, { state: "checked", text: card.text, when: "x", expires: now - 1 }, null, now);
  assert.deepEqual(v.buttons, ["again"]);                                       // past its time on the phone too
  assert.deepEqual(moveCardView(card, { state: "expired", reason: "x" }, null, now, true).buttons, []);   // checked again below
  const ms = Date.parse("2026-12-09T22:14:00Z");
  const conf = { state: "confirmed", code: "K7Q2", confirmed_ms: ms, text: card.text };
  assert.equal(moveCardView(card, conf, null, now).note, "Done: GM #K7Q2, 2:14 PM. Nick will post it in the group chat.");
  const out = outcomeOf(card, conf);
  assert.deepEqual(out, { kind: "mdone", mid: CHAT, text: card.text, state: "confirmed", code: "K7Q2", at: ms });
  assert.equal(moveCardView(card, null, out, now).head, "Move confirmed");       // after the Worker's window, from the turn
  assert.equal(moveCardText(out), "[He confirmed the move +Chet Holmgren to IL: GM #K7Q2 at 2:14 PM Pacific. It binds from then; Nick will post it in the group chat]");
  assert.equal(outcomeOf(card, { state: "checked" }), null);
  assert.equal(moveCardView(card, null, null, now).note, "Not confirmed.");
});

test("pendingText: the post lines, a needs-Nick receipt marked", () => {
  const ms = Date.parse("2026-12-09T22:14:00Z");
  const r = { state: "confirmed", code: "K7Q2", confirmed_ms: ms, check_json: JSON.stringify({ post_body: "Tyler: +Chet Holmgren to IL (claim, joins Mon 12-14)" }) };
  assert.equal(pendingText([]), "");
  assert.equal(pendingText([r, { ...r, code: "P9X3", state: "needs_nick" }]),
    "Pending moves (binding from their receipt times; confirmed through the GMs since the snapshot's run, and not in the snapshot yet):\n"
    + "- Tyler: +Chet Holmgren to IL (claim, joins Mon 12-14) · GM #K7Q2 · 2:14 PM (Wed 12-09)\n"
    + "- Tyler: +Chet Holmgren to IL (claim, joins Mon 12-14) · GM #P9X3 · 2:14 PM (Wed 12-09); it didn't go in: Nick is ruling on it");
});

// ------------------------------------------------------------------ end to end

test("end to end: propose -> check -> Confirm -> apply -> Nick's issue -> callback", async () => {
  await signUp("Marcus");
  await withSnapshot();
  const seen = fakeNet({ rounds: proposeRounds("+Chet Holmgren to IL") });
  // 1. the GM proposes; the check job is dispatched with its id
  const p = await propose("Marcus", "+Chet Holmgren to IL", seen);
  assert.deepEqual(seen.github.at(-1).body.inputs, { job: p.mid, kind: "check" });
  // 2. ask.yml's check job: fetch, the ledger's dry run (tests/test_gm4_moves.py), the result
  const job = await runCheck(p.mid, checked("Marcus", "Marcus move: +Chet Holmgren to IL", ["Chet Holmgren"], ["Chet Holmgren"]));
  assert.equal(job.text, "Marcus move: +Chet Holmgren to IL");
  // 3. the Confirm card, his tap
  let [, st] = await status("Marcus");
  assert.deepEqual(moveCardView({ mid: p.mid, text: "" }, st.moves[0]).buttons, ["cancel", "confirm"]);
  const [, ok] = await confirm("Marcus", p.mid);
  // 4. entry.yml's gm-move job: the receipt by its id
  assert.deepEqual(seen.github.at(-1).body.inputs, { move: p.mid });
  const [, receipt] = await jsonOf(await getJob(p.mid));
  assert.equal(receipt.purpose, "apply"); assert.equal(receipt.confirmed_at, ok.move.confirmed_at);
  // 5. applied (entry 41), Nick's issue #57 opened by the workflow, the callback
  await post("/move_applied", { move: p.mid, verdict: "applied", entry_id: 41, issue: 57 });
  [, st] = await status("Marcus");
  assert.deepEqual([st.moves[0].state, st.moves[0].issue, st.moves[0].code], ["applied", 57, ok.move.code]);
  assert.match(moveCardView({ mid: p.mid, text: "" }, st.moves[0]).note, new RegExp(`^Done: GM #${ok.move.code}, `));
});
