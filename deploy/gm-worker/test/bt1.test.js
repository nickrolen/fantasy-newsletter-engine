// BT1 (claude/HANDOFF_BT1_BETS_2026-12-17.md): bets on the lines, record keeping only. The math (pinned to the engine's
// modules/bets.py table: tests/test_bt1_bets.py holds the same rows), the markets from the snapshot only (stripped from
// the GM's prompt), the hours, the cap, the own-team rule (futures included), propose / accept / the line-moved confirm /
// counter / decline / withdraw, expiry, a matched bet final, the engine's ledger and settle (its arithmetic checked; a
// stat correction re-settles), the commissioner's custom marks, BETS_LIVE false / true / a list, the GM's propose_bet
// (the slip only), the migration, and PRIVACY SENTINELS (a proposal to Dana never reaches Tyler: routes, prompt, logs,
// the engine's ledger). Made-up league (Marcus, Tyler, Dana, Jordan); Anthropic is a fake.
import { test, beforeEach, afterEach } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { DatabaseSync } from "node:sqlite";

import worker, { normInvite, sha256 } from "../src/index.js";
import { betsLive, toWinCents, sidesCents, usd, oddsText, hoursOf, marketOf, against, describe, checkProposal, BetRefused,
  slipFromTool, betsText, marketsText, netOf, pacificDay, dayEndSec, PROPOSE_BET_DEF, BETS_RULES } from "../src/bets.js";
import { slipView, betCardView, betFromHash, betView, betsSummary } from "../public/bets.js";
import { deriveKeys, newSalt } from "../public/client_crypto.js";

const SCHEMA = readFileSync(new URL("../schema.sql", import.meta.url), "utf8");
const MIG7 = readFileSync(new URL("../migrations/0007_bets.sql", import.meta.url), "utf8");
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

// ------------------------------------------------------------------ the markets, as the engine writes them
const TODAY = pacificDay(Date.now());
const LATER = new Date(Date.now() + 6 * 3600e3).toISOString();
const EARLIER = new Date(Date.now() - 60e3).toISOString();
const ENDS = "2099-02-07";
function markets(over = {}) {
  return { schema: 1, league_season: "2026-27", run: "gh-1-1", today: TODAY, first_tip: LATER, cap_dollars: 50, custom_days: 7,
    line: { week: 9, as_of: "x" },
    matchups: [
      { id: "Marcus|Tyler", week: 9, a: "Marcus", b: "Tyler", spread: { a: -38.5, b: 38.5 }, total: 3410, ml: { a: -140, b: 140 },
        win: { a: 58.4, b: 41.6 }, open: true, why: "" },
      { id: "Dana|Jordan", week: 9, a: "Dana", b: "Jordan", spread: { a: 12, b: -12 }, total: 3300, ml: { a: 115, b: -115 },
        win: { a: 46.5, b: 53.5 }, open: true, why: "" }],
    season: [{ id: "title", label: "League Champion", ends: ENDS, as_of: "x", sides: [
      { m: "Marcus", chance: 41.2, yes: 145, no: -145, open: true }, { m: "Tyler", chance: 30.5, yes: 230, no: -230, open: true },
      { m: "Dana", chance: 28.3, yes: 255, no: -255, open: true }, { m: "Jordan", chance: 0.0, yes: null, no: null, open: false }] }],
    custom_only: [{ id: "wins", label: "Regular-season wins, weeks 1–15" }], ...over };
}
const snapOf = (bets = markets()) => ({ schema: 1, built_at: new Date().toISOString(), run: { id: "gh-1-1", label: "the run" },
  league: { week: 9 }, teams: { Marcus: {}, Tyler: {}, Dana: {}, Jordan: {} }, ...(bets ? { bets } : {}) });

let env, waits, logs, keep;
const ctx = { waitUntil: (p) => waits.push(p) };
beforeEach(() => {
  env = { DB: d1(), KV: kv(), MANAGERS: MGRS.join(","), MODEL: "claude-sonnet-5-5", DAILY_MESSAGES: "40", DAILY_PRICINGS: "3",
    ANTHROPIC_API_KEY: "sk-test-key", UPLOAD_TOKEN: "up-test-token", BETS_LIVE: "true", COMMISSIONER: "Marcus" };
  waits = []; logs = [];
  keep = { log: console.log, error: console.error, warn: console.warn, info: console.info };
  for (const k of Object.keys(keep)) console[k] = (...a) => { logs.push(a.map(String).join(" ")); };
});
afterEach(() => { Object.assign(console, keep); });

async function call(path, body, { origin = "https://gm.test", headers = {}, method = "POST" } = {}) {
  const h = { "Content-Type": "application/json", "CF-Connecting-IP": "198.51.100.7", ...headers };
  if (origin) h.Origin = origin;
  const text = method === "GET" ? undefined : JSON.stringify(body);
  if (text !== undefined) h["Content-Length"] = String(Buffer.byteLength(text));
  return worker.fetch(new Request(`https://gm.test${path}`, { method, headers: h, body: text }), env, ctx);
}
const jsonOf = async (r) => [r.status, await r.json()];
const runner = { origin: null, headers: { Authorization: "Bearer up-test-token" } };
const putSnap = async (s = snapOf()) => { const [st, b] = await jsonOf(await call("/snapshot", s, runner)); assert.equal(st, 200, JSON.stringify(b)); };
const ledger = async () => jsonOf(await call("/bets_ledger", null, { ...runner, method: "GET" }));
const settle = async (results) => jsonOf(await call("/bets_settle", { results }, runner));

const TOK = {};
async function signUp(manager) {
  const code = `${manager.toUpperCase().padEnd(4, "X").slice(0, 4)}-M9XA-3PD8`;
  env.DB.raw.prepare("INSERT INTO invites (code_hash, manager, created_at, expires_at) VALUES (?, ?, ?, ?)")
    .run(await sha256(normInvite(code)), manager, "now", Math.floor(Date.now() / 1000) + 3600);
  const salt = newSalt();
  const k = await deriveKeys("correct horse battery " + manager, salt, 1000);
  const [s] = await jsonOf(await call("/claim", { manager, invite: code, salt, verifier: k.token }));
  assert.equal(s, 200);
  TOK[manager] = k.token;
  return k.token;
}
const as = (m, body = {}) => ({ manager: m, token: TOK[m], ...body });
async function everyone() { for (const m of MGRS) await signUp(m); }
const bet = (id) => env.DB.raw.prepare("SELECT * FROM bets WHERE id = ?").get(id);
const propose = async (m, b) => jsonOf(await call("/bet_propose", as(m, b)));
const act = async (path, m, id, extra = {}) => jsonOf(await call(path, as(m, { bet: id, ...extra })));
const status = async (m) => (await jsonOf(await call("/bet_status", as(m))))[1];

// ------------------------------------------------------------------ the pure parts

// THE SHARED TABLE: tests/test_bt1_bets.py asserts these same rows against modules/bets.to_win_cents.
const WIN_TABLE = [[2000, -140, 1429], [1429, 140, 2001], [2000, 100, 2000], [1000, -115, 870], [1000, 115, 1150],
  [5000, -10000, 50], [100, -105, 95], [100, 105, 105], [3700, -230, 1609], [4500, 145, 6525], [100, -300, 33], [100, -150, 67]];

test("the money: the shared cents table, the accepter takes the exact other side, $ text", () => {
  for (const [s, o, w] of WIN_TABLE) assert.equal(toWinCents(s, o), w, `${s} at ${o}`);
  assert.deepEqual(sidesCents(2000, -140), { proposer: { risk: 2000, win: 1429 }, accepter: { risk: 1429, win: 2000 } });
  assert.equal(usd(1429), "$14.29"); assert.equal(usd(-1429, true), "−$14.29"); assert.equal(usd(0, true), "$0.00");
  assert.equal(oddsText(-140), "−140"); assert.equal(oddsText(140), "+140");
  for (const bad of [99, -99, 0, 10001, 1.5]) assert.throws(() => toWinCents(1000, bad), BetRefused);
  assert.equal(netOf(2000, -140, "proposer"), 1429); assert.equal(netOf(2000, -140, "accepter"), -2000);
  assert.equal(netOf(2000, -140, "push"), 0); assert.equal(netOf(2000, -140, "void"), 0);
});

test("BETS_LIVE: false (and unset) is nobody; true is everyone; a list is those managers", () => {
  assert.equal(betsLive({}, "Marcus"), false);
  assert.equal(betsLive({ BETS_LIVE: "false" }, "Marcus"), false);
  assert.equal(betsLive({ BETS_LIVE: "true" }, "Dana"), true);
  assert.equal(betsLive({ BETS_LIVE: "Marcus, Dana" }, "Dana"), true);
  assert.equal(betsLive({ BETS_LIVE: "Marcus, Dana" }, "Tyler"), false);
});

test("the hours: open from the night's snapshot until today's first tip; closed while games are on; no snapshot: closed", () => {
  assert.equal(hoursOf(null).open, false);
  assert.equal(hoursOf(markets({ today: "2000-01-01" })).open, false);
  assert.match(hoursOf(markets({ first_tip: EARLIER })).why, /closed while games are on/);
  assert.equal(hoursOf(markets()).open, true);
  assert.equal(hoursOf(markets({ first_tip: null })).open, true);          // no games today: open all day
  // the end of a Pacific day, both sides of daylight saving
  assert.equal(new Date(dayEndSec("2026-12-18") * 1000).toISOString(), "2026-12-19T08:00:00.000Z");
  assert.equal(new Date(dayEndSec("2027-07-01") * 1000).toISOString(), "2027-07-02T07:00:00.000Z");
});

test("the markets: by key from the snapshot only; even money on spread and total; words", () => {
  const bm = markets();
  const ml = marketOf(bm, "m:9:Marcus|Tyler:moneyline");
  assert.deepEqual(ml.sides, { a: { line: null, odds: -140 }, b: { line: null, odds: 140 } });
  assert.deepEqual(marketOf(bm, "m:9:Marcus|Tyler:spread").sides.b, { line: 38.5, odds: 100 });
  assert.deepEqual(marketOf(bm, "m:9:Marcus|Tyler:total").sides.under, { line: 3410, odds: 100 });
  assert.equal(marketOf(bm, "s:title:Tyler").sides.no.odds, -230);
  assert.equal(marketOf(bm, "s:title:Jordan").open, false);                  // decided: not offered
  for (const bad of ["m:9:Marcus|Dana:moneyline", "s:title:Zed", "x", "m:9:Marcus|Tyler:parlay"]) assert.throws(() => marketOf(bm, bad), BetRefused);
  const mk = ml.market;
  assert.equal(describe(mk, "a"), "Marcus to beat Tyler");
  assert.equal(describe({ ...mk, kind: "spread" }, "a", -38.5), "Marcus −38.5");
  assert.equal(describe({ ...mk, kind: "total" }, "over", 3410), "Over 3,410.0");   // DEC1: one decimal
  assert.equal(describe({ k: "s", id: "title", m: "Dana" }, "no"), "Dana not to be League Champion");
  assert.equal(describe({ k: "s", id: "cup", m: "Dana" }, "yes"), "Dana to win the Cup");
});

test("THE ONE RULE: no betting against your own team, futures included", () => {
  const mk = { k: "m", week: 9, id: "Marcus|Tyler", a: "Marcus", b: "Tyler", kind: "moneyline" };
  assert.equal(against("Marcus", mk, "b"), true); assert.equal(against("Marcus", mk, "a"), false);
  assert.equal(against("Tyler", { ...mk, kind: "spread" }, "a"), true);
  assert.equal(against("Dana", mk, "b"), false);
  assert.equal(against("Marcus", { ...mk, kind: "total" }, "under"), true);
  assert.equal(against("Marcus", { ...mk, kind: "total" }, "over"), false);
  assert.equal(against("Dana", { ...mk, kind: "total" }, "under"), false);
  assert.equal(against("Dana", { k: "s", id: "title", m: "Dana" }, "no"), true);
  assert.equal(against("Dana", { k: "s", id: "title", m: "Tyler" }, "no"), false);
  const bm = markets();
  assert.throws(() => checkProposal(bm, MGRS, "Marcus", { market: "m:9:Marcus|Tyler:moneyline", side: "b", stake: 10 }), /own team/);
  assert.throws(() => checkProposal(bm, MGRS, "Dana", { market: "s:title:Dana", side: "no", stake: 10 }), /own team/);
  // a proposal to one manager whose side would be against his own team
  assert.throws(() => checkProposal(bm, MGRS, "Dana", { market: "m:9:Marcus|Tyler:moneyline", side: "a", stake: 10, to: "Marcus" }), /Marcus would be betting/);
  assert.throws(() => checkProposal(bm, MGRS, "Dana", { market: "m:9:Marcus|Tyler:moneyline", side: "a", stake: 51 }), /Up to \$50/);
  assert.throws(() => checkProposal(bm, MGRS, "Dana", { market: "m:9:Marcus|Tyler:moneyline", side: "a", stake: 10.5 }), /whole dollars/);
  assert.throws(() => checkProposal(bm, MGRS, "Dana", { market: "c", stake: 10, custom_odds: 100, text: "hi" }), /few words/);
  assert.throws(() => checkProposal(bm, MGRS, "Dana", { market: "c", stake: 10, text: "Tyler tops 1,000 in week 9" }), /needs its odds/);
  const ok = checkProposal(bm, MGRS, "Dana", { market: "m:9:Marcus|Tyler:spread", side: "a", stake: 20 });
  assert.deepEqual([ok.line, ok.odds, ok.stake_cents, ok.receiver], [-38.5, 100, 2000, null]);
});

test("the slip's view (screen B): his own team's other side greyed, what he risks and wins, the send label", () => {
  const sv = slipView(markets(), "Marcus", MGRS, { market: "m:9:Marcus|Tyler:moneyline", side: "a", stake: 20, to: "anyone" });
  assert.deepEqual(sv.sides.map((s) => [s.label, s.disabled]), [["Marcus −140", false], ["Tyler +140", true]]);
  assert.equal(sv.note, "You can't bet against your own team.");
  assert.deepEqual([sv.risk, sv.win, sv.ready, sv.send], ["$20.00", "$14.29", true, "Send to the league"]);
  const s2 = slipView(markets(), "Marcus", MGRS, { market: "m:9:Marcus|Tyler:moneyline", side: "a", stake: 20, to: "Dana" });
  assert.equal(s2.send, "Send to Dana");
  const s3 = slipView(markets(), "Marcus", MGRS, { market: "m:9:Marcus|Tyler:moneyline", side: "a", stake: 20, custom: true, custom_odds: 100 });
  assert.deepEqual([s3.risk, s3.win], ["$20.00", "$20.00"]);
  assert.equal(betFromHash("#bet=" + encodeURIComponent("m:9:Marcus|Tyler:total")), "m:9:Marcus|Tyler:total");
  assert.equal(betFromHash("#bet=s%3Atitle%3ADana"), "s:title:Dana");
  for (const bad of ["#ask=x", "#bet=", "#bet=m:9:x:parlay", "#bet=%E0%A4%A"]) assert.equal(betFromHash(bad), null);
});

// ------------------------------------------------------------------ the routes

test("BETS_LIVE off: every bet route answers \"Bets aren't on yet\"; the status says live false; no tool, no block", async () => {
  env.BETS_LIVE = "false";
  await everyone(); await putSnap();
  assert.deepEqual((await status("Marcus")).live, false);
  for (const p of ["/bet_propose", "/bet_accept", "/bet_confirm", "/bet_counter", "/bet_decline", "/bet_withdraw", "/bet_mark"]) {
    const [s, b] = await jsonOf(await call(p, as("Marcus", { bet: "AAAAAAAAAAAAAAAAAAAAAA", market: "c" })));
    assert.equal(s, 403, p); assert.match(b.error, /aren't on yet/);
  }
  env.BETS_LIVE = "Marcus";                                   // a list: Marcus may, Dana may not; a proposal to Dana is refused
  const [s, b] = await propose("Marcus", { market: "m:9:Dana|Jordan:moneyline", side: "b", stake: 10, to: "Dana" });
  assert.equal(s, 403); assert.match(b.error, /Dana's GM doesn't take bets yet/);
});

test("the snapshot's markets go to their own key, never into the GM's prompt; a snapshot without them closes bets", async () => {
  await everyone(); await putSnap();
  assert.ok(!(await env.KV.get("snapshot")).includes("cap_dollars"));
  assert.equal(JSON.parse(await env.KV.get("bets_markets")).cap_dollars, 50);
  await putSnap(snapOf(null));
  assert.equal(await env.KV.get("bets_markets"), "null");
  const st = await status("Dana");
  assert.equal(st.hours.open, false);
  const [s] = await propose("Dana", { market: "m:9:Marcus|Tyler:moneyline", side: "a", stake: 10 });
  assert.equal(s, 409);
});

test("propose -> accept (anyone: the first takes it) -> matched and final; the hours, the cap and the rule at the routes", async () => {
  await everyone(); await putSnap();
  // the rule, the cap and a page's forged numbers
  assert.match((await propose("Marcus", { market: "m:9:Marcus|Tyler:moneyline", side: "b", stake: 10 }))[1].error, /own team/);
  assert.match((await propose("Marcus", { market: "m:9:Marcus|Tyler:moneyline", side: "a", stake: 60 }))[1].error, /Up to \$50/);
  const [s, b] = await propose("Marcus", { market: "m:9:Marcus|Tyler:moneyline", side: "a", stake: 20, odds: -105, line: 99, proposer: "Dana" });
  assert.equal(s, 200, JSON.stringify(b));
  const id = b.bet.id;
  assert.deepEqual([bet(id).proposer, bet(id).odds, bet(id).receiver, bet(id).state], ["Marcus", -140, null, "open"]);
  assert.equal(JSON.parse(bet(id).market).season, "2026-27");          // the engine settles one season's bets
  // everyone sees an anyone proposal; Tyler's side is his own: he may accept
  assert.ok((await status("Jordan")).bets.some((v) => v.id === id));
  assert.equal((await act("/bet_accept", "Marcus", id))[0], 409);           // not your own
  const [s2, b2] = await act("/bet_accept", "Tyler", id);
  assert.equal(s2, 200, JSON.stringify(b2));
  assert.equal(b2.bet.state, "matched");
  assert.deepEqual(b2.bet.accepter_side, { risk: 1429, win: 2000 });
  assert.equal((await act("/bet_accept", "Dana", id))[0], 409);             // the first to accept took it
  assert.equal((await act("/bet_withdraw", "Marcus", id))[0], 409);         // a matched bet is final
  // the season market: Dana can't take "no" on herself; a proposal "Dana yes" can't be accepted by Dana (her side is no)
  const [s3, b3] = await propose("Jordan", { market: "s:title:Dana", side: "yes", stake: 5 });
  assert.equal(s3, 200);
  assert.match((await act("/bet_accept", "Dana", b3.bet.id))[1].error, /own team/);
  // after the first tip: closed
  await putSnap(snapOf(markets({ first_tip: EARLIER })));
  const [s4, b4] = await propose("Dana", { market: "m:9:Marcus|Tyler:total", side: "over", stake: 10 });
  assert.equal(s4, 409); assert.match(b4.error, /closed while games are on/);
  assert.match((await act("/bet_accept", "Tyler", b3.bet.id))[1].error, /closed while games are on/);
});

test("the line moved: the accept waits for the proposer to confirm at the new number; moved again: the newer one", async () => {
  await everyone(); await putSnap();
  const [, b] = await propose("Jordan", { market: "m:9:Marcus|Tyler:total", side: "over", stake: 10 });
  const id = b.bet.id;
  const m2 = markets(); m2.matchups[0].total = 3455; m2.run = "gh-2-1";
  await putSnap(snapOf(m2));
  const dv = (await status("Dana")).bets.find((v) => v.id === id);
  assert.equal(dv.moved.line, 3455);
  assert.match(betCardView(dv).note, /moved from Over 3,410\.0 to Over 3,455\.0 since Jordan sent it/);
  assert.equal((await act("/bet_accept", "Dana", id))[0], 409);               // FX7 (D14): only at the number her card shows
  const [s, a] = await act("/bet_accept", "Dana", id, { saw: { odds: 100, line: 3455 } });
  assert.equal(s, 200); assert.equal(a.bet.state, "confirming");
  assert.equal((await act("/bet_confirm", "Dana", id))[0], 404);            // only the proposer confirms
  const m3 = markets(); m3.matchups[0].total = 3470; m3.run = "gh-3-1";
  await putSnap(snapOf(m3));
  const [, c1] = await act("/bet_confirm", "Jordan", id);
  assert.equal(c1.bet.state, "confirming"); assert.equal(bet(id).new_line, 3470);
  const [, c2] = await act("/bet_confirm", "Jordan", id);
  assert.equal(c2.bet.state, "matched");
  assert.deepEqual([bet(id).line, bet(id).odds, bet(id).priced_run, bet(id).accepter], [3470, 100, "gh-3-1", "Dana"]);
});

test("counter (linked; a proposal to him closes, an anyone one stays open), decline (receivers only), withdraw (the proposer only)", async () => {
  await everyone(); await putSnap();
  const [, b] = await propose("Dana", { market: "m:9:Marcus|Tyler:moneyline", side: "a", stake: 20, to: "Tyler" });
  const id = b.bet.id;
  assert.equal((await act("/bet_decline", "Marcus", id))[0], 404);          // not his to see
  const [s, c] = await act("/bet_counter", "Tyler", id, { stake: 30 });
  assert.equal(s, 200, JSON.stringify(c));
  assert.deepEqual([c.bet.from, c.bet.to, c.bet.side, c.bet.parent], ["Tyler", "Dana", "b", id]);
  assert.deepEqual([bet(id).state, bet(id).countered_by], ["countered", c.bet.id]);
  const [, any] = await propose("Dana", { market: "m:9:Marcus|Tyler:spread", side: "a", stake: 10 });
  const [, c2] = await act("/bet_counter", "Jordan", any.bet.id, { stake: 10, custom_odds: -110 });
  assert.equal(bet(any.bet.id).state, "open");
  assert.equal(bet(c2.bet.id).odds, -110);
  assert.equal((await act("/bet_withdraw", "Jordan", any.bet.id))[0], 404);
  await act("/bet_decline", "Jordan", any.bet.id);
  assert.equal(bet(any.bet.id).state, "open");                              // two others can still take it
  await act("/bet_decline", "Marcus", any.bet.id);
  await act("/bet_decline", "Tyler", any.bet.id);
  assert.equal(bet(any.bet.id).state, "declined");
  const [, w] = await propose("Dana", { market: "m:9:Marcus|Tyler:total", side: "over", stake: 10 });
  assert.equal((await act("/bet_withdraw", "Dana", w.bet.id))[1].bet.state, "withdrawn");
});

test("expiry: a matchup proposal at the first tip, a season one at its market's end, a custom one after custom_days", async () => {
  await everyone(); await putSnap();
  const [, a] = await propose("Dana", { market: "m:9:Marcus|Tyler:moneyline", side: "a", stake: 10 });
  assert.equal(bet(a.bet.id).expires, Math.floor(Date.parse(LATER) / 1000));
  const [, s] = await propose("Dana", { market: "s:title:Tyler", side: "yes", stake: 10 });
  assert.equal(bet(s.bet.id).expires, dayEndSec(ENDS));
  const [, c] = await propose("Dana", { market: "c", stake: 10, custom_odds: 150, text: "Tyler tops 1,000 in week 9" });
  assert.ok(Math.abs(bet(c.bet.id).expires - (Math.floor(Date.now() / 1000) + 7 * 86400)) < 5);
  env.DB.raw.prepare("UPDATE bets SET expires = ? WHERE id = ?").run(Math.floor(Date.now() / 1000) - 1, a.bet.id);
  await status("Dana");
  assert.equal(bet(a.bet.id).state, "expired");
});

test("the engine: the ledger (league-visible only), settle with its arithmetic checked, a stat correction re-settles", async () => {
  await everyone(); await putSnap();
  const [, b] = await propose("Marcus", { market: "m:9:Marcus|Tyler:moneyline", side: "a", stake: 20 });
  await act("/bet_accept", "Tyler", b.bet.id);
  const [, priv] = await propose("Dana", { market: "m:9:Marcus|Tyler:total", side: "over", stake: 10, to: "Jordan" });
  const [, pub] = await propose("Dana", { market: "m:9:Marcus|Tyler:total", side: "over", stake: 10 });
  assert.equal((await call("/bets_ledger", null, { method: "GET" })).status, 403);   // never from a browser
  assert.equal((await call("/bets_ledger", null, { origin: null, method: "GET" })).status, 401);
  const [s, l] = await ledger();
  assert.equal(s, 200);
  assert.deepEqual(l.bets.map((x) => x.id).sort(), [b.bet.id, pub.bet.id].sort());
  assert.ok(!l.bets.some((x) => x.id === priv.bet.id));                     // a proposal to one manager stays in the Worker
  assert.equal(l.open_public, 1);
  // a wrong number refuses the batch
  const [s1, e1] = await settle([{ id: b.bet.id, result: "proposer", net_proposer_cents: 1430, why: "x" }]);
  assert.equal(s1, 400); assert.match(e1.error, /engine says 1430 cents, the Worker 1429/);
  const [s2, r2] = await settle([{ id: b.bet.id, result: "proposer", net_proposer_cents: 1429, why: "Marcus 1,700.00, Tyler 1,650.00" }]);
  assert.equal(s2, 200); assert.equal(r2.changed, 1);
  assert.deepEqual([bet(b.bet.id).state, bet(b.bet.id).result, bet(b.bet.id).net_cents], ["settled", "proposer", 1429]);
  assert.equal((await settle([{ id: b.bet.id, result: "proposer", net_proposer_cents: 1429, why: "x" }]))[1].changed, 0);
  await settle([{ id: b.bet.id, result: "accepter", net_proposer_cents: -2000, why: "a stat correction" }]);
  assert.deepEqual([bet(b.bet.id).result, bet(b.bet.id).prev_result, !!bet(b.bet.id).resettled_at], ["accepter", "proposer", true]);
  assert.equal((await settle([{ id: pub.bet.id, result: "push", net_proposer_cents: 0 }]))[0], 409);   // open, not matched
});

test("custom bets: words and custom odds, accepted, never countered; only the commissioner marks the result", async () => {
  await everyone(); await putSnap();
  const [s, b] = await propose("Dana", { market: "c", stake: 10, custom_odds: 150, text: "Tyler tops 1,000 in week 9" });
  assert.equal(s, 200, JSON.stringify(b));
  assert.equal((await act("/bet_counter", "Jordan", b.bet.id))[0], 409);
  assert.equal((await act("/bet_accept", "Jordan", b.bet.id))[1].bet.state, "matched");
  assert.equal((await settle([{ id: b.bet.id, result: "proposer", net_proposer_cents: 1500 }]))[0], 409);   // the commissioner's
  assert.equal((await act("/bet_mark", "Dana", b.bet.id, { result: "proposer" }))[0], 403);
  const mv = (await status("Marcus")).bets.find((v) => v.id === b.bet.id);
  assert.deepEqual(mv.buttons, ["mark_proposer", "mark_accepter", "mark_void"]);
  const [s2, m2] = await act("/bet_mark", "Marcus", b.bet.id, { result: "proposer" });
  assert.equal(s2, 200);
  assert.deepEqual([m2.bet.state, m2.bet.result, m2.bet.net_cents], ["settled", "proposer", 1500]);
  assert.match(betCardView(m2.bet).note, /Dana won \$15\.00/);
});

test("the GM: propose_bet opens the slip (an event, nothing sent); the tool and the block only while live", async () => {
  await everyone(); await putSnap();
  const seen = { anthropic: [], base: 0, rounds: [] };
  globalThis.fetch = async (url, init) => {
    seen.anthropic.push(JSON.parse(init.body));
    const ev = seen.rounds[Math.min(seen.anthropic.length - 1 - seen.base, seen.rounds.length - 1)] || [];
    const text = ev.map((e) => `event: ${e.type}\ndata: ${JSON.stringify(e)}\n\n`).join("");
    return new Response(new ReadableStream({ start(c) { c.enqueue(new TextEncoder().encode(text)); c.close(); } }),
      { status: 200, headers: { "content-type": "text/event-stream" } });
  };
  const start = { type: "message_start", message: { usage: { input_tokens: 5, cache_read_input_tokens: 0, cache_creation_input_tokens: 0, output_tokens: 1 } } };
  const end = (r) => [{ type: "message_delta", delta: { stop_reason: r }, usage: { output_tokens: 3 } }, { type: "message_stop" }];
  const tool = (input) => [{ type: "content_block_start", index: 0, content_block: { type: "tool_use", id: "b1", name: "propose_bet", input: {} } },
    { type: "content_block_delta", index: 0, delta: { type: "input_json_delta", partial_json: JSON.stringify(input) } }, { type: "content_block_stop", index: 0 }];
  const words = [{ type: "content_block_start", index: 0, content_block: { type: "text", text: "" } },
    { type: "content_block_delta", index: 0, delta: { type: "text_delta", text: "It's on your slip." } }, { type: "content_block_stop", index: 0 }];
  seen.rounds = [[start, ...tool({ market: "m:9:Marcus|Tyler:moneyline", side: "a", stake: 20 }), ...end("tool_use")], [start, ...words, ...end("end_turn")]];
  const r = await call("/chat", as("Dana", { message: "bet $20 on Marcus", chat_id: "AAAAAAAAAAAAAAAAAAAAAA", turns: [] }));
  const text = await r.text();
  await Promise.all(waits);
  assert.match(text, /event: betslip/);
  assert.match(text, /"market":"m:9:Marcus\|Tyler:moneyline"/);
  assert.equal(env.DB.raw.prepare("SELECT COUNT(*) AS n FROM bets").get().n, 0);       // the slip only: nothing proposed
  const req = seen.anthropic[0];
  assert.ok(req.tools.some((t) => t.name === "propose_bet"));
  const sys = req.system.map((b) => b.text).join("\n");
  assert.ok(sys.includes("Bets between managers"));
  assert.ok(sys.includes("key m:9:Marcus|Tyler:moneyline"));
  assert.ok(!req.system[1].text.includes("cap_dollars"));                  // the cached snapshot never carries the markets
  // own team through the tool: refused back to the model, no slip
  seen.rounds = [[start, ...tool({ market: "m:9:Marcus|Tyler:moneyline", side: "b", stake: 20 }), ...end("tool_use")], [start, ...words, ...end("end_turn")]];
  seen.base = seen.anthropic.length;
  const r2 = await call("/chat", as("Marcus", { message: "bet on Tyler", chat_id: "AAAAAAAAAAAAAAAAAAAAAA", turns: [] }));
  assert.doesNotMatch(await r2.text(), /event: betslip/);
  await Promise.all(waits);
  assert.match(JSON.stringify(seen.anthropic.at(-1).messages.at(-1)), /against your own team/);
  env.BETS_LIVE = "false";
  seen.rounds = [[start, ...words, ...end("end_turn")]]; seen.base = seen.anthropic.length;
  await (await call("/chat", as("Dana", { message: "hi", chat_id: "AAAAAAAAAAAAAAAAAAAAAA", turns: [] }))).text();
  await Promise.all(waits);
  const off = seen.anthropic.at(-1);
  assert.ok(!off.tools.some((t) => t.name === "propose_bet"));
  assert.ok(!off.system.map((b) => b.text).join("\n").includes("Bets between managers"));
});

test("PRIVACY: an open proposal to Dana never reaches Tyler (routes, his prompt, the logs, the engine's ledger), declined too", async () => {
  await everyone(); await putSnap();
  const SENT = "Zed Sentinelle scores 73 on Sunday";
  const [, b] = await propose("Marcus", { market: "c", stake: 17, custom_odds: 290, text: SENT, to: "Dana" });
  const id = b.bet.id;
  const seen = { anthropic: [] };
  globalThis.fetch = async (url, init) => {
    seen.anthropic.push(JSON.parse(init.body));
    const ev = [{ type: "message_start", message: { usage: { input_tokens: 5, cache_read_input_tokens: 0, cache_creation_input_tokens: 0, output_tokens: 1 } } },
      { type: "content_block_start", index: 0, content_block: { type: "text", text: "" } },
      { type: "content_block_delta", index: 0, delta: { type: "text_delta", text: "OK." } }, { type: "content_block_stop", index: 0 },
      { type: "message_delta", delta: { stop_reason: "end_turn" }, usage: { output_tokens: 3 } }, { type: "message_stop" }];
    const text = ev.map((e) => `event: ${e.type}\ndata: ${JSON.stringify(e)}\n\n`).join("");
    return new Response(new ReadableStream({ start(c) { c.enqueue(new TextEncoder().encode(text)); c.close(); } }),
      { status: 200, headers: { "content-type": "text/event-stream" } });
  };
  const prompt = async (m) => {
    await (await call("/chat", as(m, { message: "Anything new?", chat_id: "AAAAAAAAAAAAAAAAAAAAAA", turns: [] }))).text();
    await Promise.all(waits);
    return seen.anthropic.at(-1).system.map((x) => x.text).join("\n");
  };
  for (const stage of ["open", "declined"]) {
    for (const m of ["Tyler", "Jordan"]) {
      const st = JSON.stringify(await status(m));
      assert.ok(!st.includes("Sentinelle") && !st.includes(id), `${m}'s status, ${stage}`);
      for (const p of ["/bet_accept", "/bet_decline", "/bet_withdraw", "/bet_counter", "/bet_confirm"]) {
        const [s, e] = await act(p, m, id);
        assert.equal(s, 404, `${m} ${p} ${stage}`); assert.equal(e.error, "no such bet");
      }
      assert.ok(!(await prompt(m)).includes("Sentinelle"), `${m}'s prompt, ${stage}`);
    }
    assert.ok(!JSON.stringify((await ledger())[1]).includes("Sentinelle"), `the engine's ledger, ${stage}`);
    assert.ok(JSON.stringify(await status("Dana")).includes("Sentinelle"));
    assert.ok((await prompt("Dana")).includes("Sentinelle"));
    if (stage === "open") assert.equal((await act("/bet_decline", "Dana", id))[0], 200);
  }
  assert.ok(!logs.some((l) => l.includes("Sentinelle") || l.includes(id)), "the logs");
});

test("the GM's texts: the rules, the markets with their keys, his bets in words; the tool's definition", () => {
  assert.match(BETS_RULES, /no betting against your own team/);
  assert.match(BETS_RULES, /Only his tap on Send/);
  const mt = marketsText(markets());
  assert.match(mt, /Week 9 Marcus v Tyler: moneyline Marcus −140 \/ Tyler \+140/);
  assert.match(mt, /Jordan not offered/);
  const row = { id: "x", mkey: "m:9:Marcus|Tyler:moneyline", market: JSON.stringify({ k: "m", week: 9, id: "Marcus|Tyler", a: "Marcus", b: "Tyler", kind: "moneyline" }),
    side: "a", line: null, odds: -140, custom_odds: 0, stake_cents: 2000, proposer: "Marcus", receiver: null, accepter: "Tyler",
    state: "settled", result: "proposer", net_cents: 1429 };
  assert.match(betsText([row], "Tyler"), /Marcus to beat Tyler, \$20 at −140; Marcus proposed to anyone; settled: you lost \(−\$14\.29\)/);
  assert.equal(PROPOSE_BET_DEF.name, "propose_bet");
  assert.equal(betsSummary([betView({ ...row, state: "open", accepter: null }, "Dana")]), "Bets · 1 waiting for you");
  const slip = slipFromTool(markets(), MGRS, "Dana", { market: "s:title:Tyler", side: "yes", stake: 10, to: "Jordan" });
  assert.deepEqual([slip.terms, slip.to, slip.stake], ["Tyler to be League Champion", "Jordan", 10]);
});

test("the migration: 0007 on a database without bets, twice, matches schema.sql's table", () => {
  const old = SCHEMA.slice(0, SCHEMA.indexOf("-- BT1 (12-18)"));
  const db = new DatabaseSync(":memory:");
  db.exec(old);
  assert.equal(db.prepare("SELECT name FROM sqlite_master WHERE name = 'bets'").get(), undefined);
  db.exec(MIG7); db.exec(MIG7);
  const fresh = new DatabaseSync(":memory:");
  fresh.exec(SCHEMA);
  const cols = (d) => d.prepare("PRAGMA table_info(bets)").all().map((c) => [c.name, c.type, c.notnull, c.pk]);
  const idx = (d) => d.prepare("SELECT name, sql FROM sqlite_master WHERE tbl_name = 'bets' AND type = 'index' ORDER BY name").all();
  assert.deepEqual(cols(db), cols(fresh));
  assert.deepEqual(idx(db), idx(fresh));
});
