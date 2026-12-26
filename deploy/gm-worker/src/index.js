// The hub's GM chat: one Cloudflare Worker (claude/HUB_GM_CHAT_DESIGN_2026-12-01.md,
// phase a). No secret is in this file: ANTHROPIC_API_KEY and UPLOAD_TOKEN are
// Worker secrets (wrangler secret put), and everything else is in wrangler.toml.
//
// The chat page itself is static (public/, Workers static assets, its headers
// in public/_headers) and lives on THIS address, not the hub's (Nick, 12-02):
// every GitHub Pages site on the account shares nickrolen.github.io, so a page
// there could read a saved sign-in. Only this address's own pages may call the
// routes below; there is no CORS.
//
//   GET  /health                      is it up; the snapshot's time
//   GET  /config                      the managers and the hub's address (the page's)
//   POST /snapshot   (upload token)   the league snapshot, after each cloud run
//   POST /pack       (upload token)   the data pack (GT1): {op: hashes | put | done}
//   POST /salt       {manager}        his salt, so a phone can derive his keys
//   POST /claim      {invite, salt, verifier, manager?}   first use of an invite;
//                                     answers {manager}: the code says whose it is
//   POST /chats      {manager, token}                    GC1: his chats, newest first (titles encrypted)
//   POST /history    {manager, token, chat_id?, limit?}  one chat's stored turns (encrypted; no chat_id:
//                                     his newest chat), today's count, the run, his starter questions
//   POST /chat       {manager, token, turns, message}    the GM's answer, streamed
//   POST /store      {manager, token, chat_id?, title?:{iv, ct}, turns:[{role, iv, ct}]}   save turns
//                                     (encrypted) to a chat, made on its first store; keeps his newest 30
//   POST /delete_chat {manager, token, chat_id}          GC1: delete one chat and its turns
//   POST /clear      {manager, token}                    delete all his chats and turns
//   POST /price      {manager, token, chat_id, moves, pid?, kind?}   GP1: start a pricing (his tap on Price it);
//                                     G2: kind "trade" prices a trade (moves: the trade in gm_trade's grammar)
//   POST /price_status {manager, token}                  GP1: his pricings left today and his undelivered jobs
//   POST /price_ack  {manager, token, job}               GP1: the page stored the result: its plain text goes
//   GET  /price_job/<id>    (upload token)               GP1: the runner fetches the job's moves by its id
//   POST /price_result      (upload token)               GP1: the runner's result {job, verdict, summary, result, run}
//   POST /move_status  {manager, token}                  GM4: his moves (checks, Confirm cards, receipts)
//   POST /move_confirm {manager, token, move}            GM4: his Confirm: the receipt (binding), the apply dispatched
//   POST /move_cancel  {manager, token, move}            GM4: Cancel on a Confirm card
//   POST /move_check   {manager, token, chat_id, move}   GM4: "Check again" (an expired or failed check, its same text)
//   GET  /move_job/<id>     (upload token)               GM4: the runner fetches a check (with the pending receipts)
//                                                        or a receipt to apply, by its id
//   POST /move_checked      (upload token)               GM4: the check's result {job, verdict, result}
//   GET  /move_receipts     (upload token)               GM4: the confirmed receipts not yet applied (the catch-up)
//   POST /move_applied      (upload token)               GM4: {move, verdict: applied | needs_nick, entry_id, issue, reason}
//                                                        (GM5: a journal receipt's verdict may also be refused)
//   POST /move_rule    {manager, token, move, ruling}    FX7: the commissioner rules on a move the ledger refused at the
//                                                        apply (needs_nick): "stands" (he has entered it) or "out"
//   POST /journal           (upload token)               GM5: the commissioner's journal {manager, lines, built_at}:
//                                                        its own KV key, read only into HIS prompt
//   POST /journal_save {manager, token, move}            GM5: his Save on a journal card: the receipt, the apply
//                                                        dispatched (the commissioner only; live whatever MOVES_LIVE says)
//                                                        G3c: /journal may also carry {queue: {lines, built_at}}, his
//                                                        queued window moves, to their own KV key (his prompt only)
//   POST /injury_drafts     (upload token)               ID1: the nightly's drafted injury entries {manager, drafts,
//                                                        built_at}: one card each (moves rows of kind "injury"),
//                                                        the commissioner's only
//                                                        ID2: also flag cards (one per open hub flag, with choices),
//                                                        "renew" [{key, valid_until}] and "closed" [{key, why}]
//   GET  /injury_drafts     (upload token)               ID1: every draft's state (by the engine's key), for the next night
//                                                        (ID2: and a flag card's saved choice)
//   POST /draft_save   {manager, token, move}            ID1: his Save on a drafted entry: the receipt, the apply dispatched
//                      (ID2: + choice)                   ID2: a flag card's Save names its choice (an index); the text is
//                                                        the STORED choice's line (or Keep's), never the page's
//                                                        (his Cancel is /move_cancel; his cards ride /move_status's "drafts")
//   POST /status_save  {manager, token, move}            V5: his Save on a team status card (every manager, his own
//                                                        team only): the receipt, the apply dispatched (Cancel is
//                                                        /move_cancel; his cards ride /move_status whatever MOVES_LIVE says)
//   POST /offer_status   {manager, token}                T2: TRADES_LIVE for him, and his trade offers (sent and received)
//   POST /offer_send     {manager, token, job}           T2: his tap on "Send to <B>": the offer, from HIS priced trade job
//                                                        (the text and the price are the job's; B is the trade's other side)
//   POST /offer_withdraw {manager, token, offer}         T2: the sender withdraws an open offer
//   POST /offer_decline  {manager, token, offer}         T2: the receiver declines it
//   POST /offer_accept   {manager, token, offer}         T2: the receiver accepts: the re-check dispatched (ask.yml, the
//                                                        job's kind "trade_check"), then Accepted (a record only)
//   POST /offer_reprice  {manager, token, offer, chat_id} T2: the receiver's free re-price, from his side (counted 0)
//   POST /offer_seen     {manager, token, offer, chat_id} T2: the receiver's page put the offer's card in a chat (once)
//
// Privacy: the browser derives the token and the encryption key from the
// passphrase (src/client_crypto.js). The Worker keeps SHA-256(token) and the
// ciphertexts, and sees a turn's plain text only while answering it; it logs no
// message text. Invites are created with wrangler (scripts/gm_invite.py).
//
// GT1 (claude/GM_TOOLS_DESIGN_2026-12-02.md): the GM can look things up. /chat
// calls Claude with read-only tools (src/tools.js, answered from the data pack
// in D1); when it stops for tool_use, the Worker runs them, sends the results
// back with the whole assistant turn unchanged (thinking blocks and their
// signatures: adaptive thinking requires it), and continues until the answer
// ends. At most MAX_LOOKUPS lookups a question; a 6th gets a "limit reached"
// result. The page sees "status" {thinking} and {lookup: "<plain label>"}
// events between the text. Usage is summed over every round; the message
// counts once.
//
// GC1 (12-02, claude/HANDOFF_GC1_GM_CHATS_2026-12-02.md): separate chats. Each manager has up to
// LIMITS.keepChats chats (D1 table chats; messages.chat_id). The page makes a chat's id (16 random bytes,
// base64url) and sends only the open chat's turns with a question. A chat's title is its first question,
// encrypted in the browser like the turns. A page from before GC1 sends no chat_id: /history gives it his
// newest chat and /store adds to it, so it keeps working.

import { GENERAL, managerBlock, snapshotBlock, movesRules } from "./prompt.js";
import { toolDefs, runTool, lookupLabel, ToolError, MAX_LOOKUPS, fold, playerOf } from "./tools.js";
import { MOVE, MOVE_DEF, MoveRefused, normMove, addsOf, newCode, CODE_RE, checkOf, claimedText, pendingText,
  checkDispatch, moveDispatch, CHECK_TIMEOUT_S, VALID_S, PENDING_DAYS, LIST_DAYS, REDISPATCH_S, MAX_DISPATCHES,
  RECEIPT_STATES, CLOSED_DAYS, WHY_CHARS as MOVE_WHY_CHARS } from "./moves.js";
import { QUEUE, QUEUE_DEF, QueueRefused, normQueue, checkQueuePush, queueText, queueKey, QUEUE_RULES } from "./queue.js";
import { JOURNAL, JOURNAL_DEF, JournalRefused, normJournal, checkPush, journalText, journalKey, JOURNAL_VALID_S,
  JOURNAL_BYTES } from "./journal.js";
import { STATUS, STATUS_DEF, StatusRefused, normStatus, statusText, adviceLine, proposedText, STATUS_VALID_S }
  from "./status.js";
import { DraftRefused, checkDraftPush, checkRenew, checkClosed, choiceText, draftView, draftsText, DRAFT_MAX_DAYS,
  DRAFT_LIST_DAYS, DRAFT_STATE_DAYS, DRAFTS_BYTES } from "./drafts.js";
import { PROPOSE, PROPOSE_DEF, JOB_ID_RE, PRICE_TIMEOUT_S, RESULT_TTL_S, WHY_CHARS, MovesRefused, normMoves,
  whenLabel, dispatchRequest, rateLimited, readMessage, PROPOSE_TRADE, PROPOSE_TRADE_DEF, TradeShapeRefused, normTrade,
  isTrade, timeoutFor } from "./pricing.js";
import { BET_ID_RE, OPEN as BETS_OPEN, OPEN_STATES as BETS_OPEN_STATES, LIST_DAYS as BETS_LIST_DAYS, GM_DAYS as BET_GM_DAYS,
  OFF_TEXT as BETS_OFF_TEXT, BetRefused, betsLive, betView, visibleTo, hoursOf, checkProposal, expiryOf as betExpiry, marketOf, lineNow, moved,
  kindOf, against, otherSide, netOf, clockText, checkRisk, worseForAccepter, sameNumber, describe, oddsText, BETS_RULES, marketsText, betsText, PROPOSE_BET, PROPOSE_BET_DEF, slipFromTool }
  from "./bets.js";                                                            // BT1: bets on the lines
import { RECHECK_KEY, takeRecheck, nextStored, rowsFor, recheckText } from "./recheck.js";      // GM6: a plan that stopped working
import { NEWS, NEWS_DEF, MAX_NEWS, NEWS_LIMIT_TEXT, NewsFailed, newsRules, searchNews } from "./news.js";   // GM6: a player's news
import { OFFER_ID_RE, OPEN, LIST_DAYS as OFFER_LIST_DAYS, GM_DAYS, AGREED_DAYS, PAYLOAD_TTL_S, TEXT_TTL_DAYS, AGREED_PUBLIC,
  OfferRefused, tradesLive, partiesOf, pairOf, deadlineOf, pastDeadline, expiryOf, offerView, offerStateText, TRADES_RULES,
  offersText, agreedText } from "./offers.js";

// GP1 (claude/HANDOFF_GP1_GM_PRICING_2026-12-03.md): the GM prices moves. The GM proposes (the
// propose_price tool: the page draws a confirm card; it never starts a pricing itself); his tap POSTs
// /price, which stores a job in D1 (price_jobs) and starts ask.yml by workflow_dispatch with ONLY the job
// id; the runner fetches the moves by id (/price_job, the upload token), prices them and posts the result
// (/price_result). The page polls /price_status, draws the result card, asks the GM for its read (/chat
// with price_read: not one of the day's messages), stores both encrypted and acks (/price_ack): the plain
// text is deleted then, or after 24 hours undelivered. DAILY_PRICINGS a manager a day (the league clock); a
// refusal, a failure or no result in 5 minutes gives the pricing back. One running pricing a manager.

// GM6 (claude/HANDOFF_GM6_GM_AND_TRADE_WATCH_2026-12-22.md): (1) A PLAN THAT STOPPED WORKING (src/recheck.js): the
// snapshot's "ledger_recheck" goes to its own KV key at /snapshot, never into the shared prompt; a manager's own rows
// ride /move_status ("plans", whatever MOVES_LIVE says) and his GM's block, nobody else's. (2) PLAYER NEWS (src/news.js):
// player_news, every GM's tool, at most MAX_NEWS a message: a separate web-search call that holds a player's name and
// fixed words only; its tokens and searches are added to the message's cost, so they count against his monthly cap.

// GM5 (claude/HANDOFF_GM5_NICKS_GM_MOVES_IN_2026-12-07.md; design s.8 phase (c)): Nick's GM moves in. COMMISSIONER
// (wrangler.toml) names him; unset, nobody gets the commissioner's lines or the journal (never a default name). His
// journal is pushed to its own KV key (POST /journal) and read only into HIS manager block (not cached: the other
// three still share one cached prefix; his own tool list differs, so his cache is his own). propose_journal is in his
// tool list only; a journal card's Save (POST /journal_save) is GM4's receipt and apply, with no post and no issue.
// A journal row is never in any GM's pending list, never a conflict for a move, and its text is blanked once applied.

// G3c (claude/HANDOFF_G3C_NICKS_QUEUED_WINDOW_MOVES_2026-12-07.md): the commissioner's QUEUED WINDOW MOVES
// (src/queue.js). propose_queue is in his tool list only, live whatever MOVES_LIVE says (a window move isn't a chat
// move). It is GM4's flow with kind "queue": the check job (gm_moves.check -> move_ledger.make_queue), his Confirm
// (/move_confirm and /move_check accept his queue rows while moves are off), the receipt and the apply
// (gm_moves.apply_queue). It reserves nobody: never in any GM's pending list; its conflicts are his own queue's. A
// queue receipt the ledger refuses at the apply is "refused" (the card: "Not queued"). His queue reaches only his
// block: the runs push it with his journal (POST /journal's "queue", its own KV key), plus his receipts since.

// ID1 (claude/HANDOFF_ID1_DRAFTED_INJURY_ENTRIES_2026-12-09.md): DRAFTED INJURY ENTRIES (src/drafts.js). The nightly
// pushes its drafts (POST /injury_drafts, the commissioner's only); each is a moves row of kind "injury", state
// "checked" (his card), never in any chat, any GM's pending list, a move's conflict, /move_confirm or /move_check. His
// cards ride /move_status ("drafts"); Save (/draft_save) is GM4's receipt and apply (gm_moves.apply_injury, the phone
// path's checks); Cancel is /move_cancel; the sweep expires an unanswered card. His GM reads the open ones (his block).
// ID2 (claude/HANDOFF_ID2_EVERY_FLAG_A_GM_CARD_2026-12-11.md): every open hub flag is also a card (src/drafts.js
// checkFlagCard): the same rows, with choices; Save names one (choiceText writes the text from the stored card); the
// apply's job and the receipts say "card" and "key" for an injury row, so the engine knows a flag card's choice.

// V5 (claude/HANDOFF_V5_TEAM_STATUS_2026-12-10.md): each manager's TEAM STATUS (src/status.js). propose_status is in
// EVERY manager's tool list, live whatever MOVES_LIVE says (a status is not a chat move); the model gives the status
// word only and the Worker writes the entry from HIS SESSION ("Status: Hayden Rebuild"), so a GM sets only its own
// manager's team. A moves row of kind "status" (state "checked", no check job) is his card; Save (/status_save) is
// GM4's receipt and apply (gm_moves.apply_status: his own team only); Cancel is /move_cancel. Never in any GM's
// pending list, never a move's conflict, never through /move_confirm or /move_check. Public: the snapshot carries all four.

// T2 (claude/HANDOFF_T2_TRADE_OFFERS_THROUGH_THE_GMS_2026-12-10.md): TRADE OFFERS between managers (src/offers.js; D1
// table offers). A's tap on "Send to <B>" (POST /offer_send) makes an offer from A's OWN priced trade job: its text and
// its result (a trade job's plain text is kept past the ack while trades are live, at most RESULT_TTL_S, for this), A from
// the session, B from the trade's head. B's page reads it (POST /offer_status: his own offers only) priced from his side
// (the engine's card_partner); Accept, Decline, Counter (a new priced trade, sent back: the offer it answers closes
// "countered"), and a free Re-price (a price job counted 0). Accept dispatches the re-check (a price job counted 0 whose
// kind is "trade_check": never shown as a pricing) and is a record only. Private until accepted: only A's and B's routes
// and blocks read a row; an agreed trade's text (never its prices) goes to every GM's block (AGREED_PUBLIC).
// TRADES_LIVE (false / true / a list) switches it, like MOVES_LIVE.

// GM4 (claude/HANDOFF_GM4_MOVES_THROUGH_THE_GM_2026-12-07.md; LEAGUE_RULES rule 17): moves through the GM,
// switched on by MOVES_LIVE = "true" (wrangler.toml; "false" in the commit: the tool isn't offered, the
// routes refuse, and the GM says moves start soon). The GM proposes (propose_move): the Worker stores a
// check job (D1 moves) and starts ask.yml (kind check) with ONLY its id; the runner fetches the move and
// the pending receipts, runs the LEDGER'S OWN checks in a dry run (modules/gm_moves.check; no league
// rule lives here) and posts the result. The page shows the Confirm card (15 minutes at most, or until a
// receipt since the check touches the same player or the same manager). His Confirm stores the receipt (a
// 4-character code and this Worker's time: the claim's time), which every GM's context lists at once
// ("Pending moves (binding)") until a snapshot's ledger carries it, and which refuses another manager's
// later check or Confirm for the same player on the spot; then entry.yml is started with the receipt's id
// (the run applies it, opens Nick's issue and calls /move_applied). No cap on checks; one running a manager.

export const LIMITS = {
  snapshotBytes: 400_000,
  bodyBytes: 120_000,
  messageChars: 4_000,
  turnChars: 8_000,
  historyTurns: 20,
  storeTurns: 3,             // GP1: his question, the answer, and a card (a proposal) at most
  ctChars: 64_000,
  keepTurns: 500,
  keepChats: 30,            // GC1: chats beyond his newest 30 are deleted, with their turns (Nick, 12-02)
  titleChars: 2_000,        // an encrypted title's ct (the page cuts the title to ~60 characters)
  failuresBeforeLock: 10,          // per manager AND address (review 12-01: no griefing a friend's lockout)
  managerFailuresBeforeLock: 200,  // per manager, any address: the backstop
  lockSeconds: 3600,
  maxTokens: 8000,          // thinking + the answer (Sonnet 5.5 thinks first by default), per round
  // GT1: the data pack's upload
  packBytes: 1_100_000,     // a POST /pack body (the client sends <= 500 KB; the handoff's cap is 1 MB)
  packRecords: 500,         // records per put
  recordChars: 30_000,      // one record's JSON (the client keeps them <= 24,000)
  searchLines: 4000,        // search lines per put
  searchChars: 400,
  packKeys: 5000,           // the pack's records in all ("done")
  maxRounds: MAX_LOOKUPS + 2 + MAX_NEWS,   // Claude calls per question: 5 lookups, 2 news searches (GM6), the limit's answer, the answer
  resultBytes: 400_000,     // GP1: a POST /price_result body (the summary and gm_price.public's JSON)
  moveResultBytes: 60_000,  // GM4: a POST /move_checked body
  checkChars: 20_000,       // GM4: the check's stored result
  summaryChars: 60_000,     // the engine's text (an issue comment's room)
};

export const PACK_SECTIONS = ["players", "teams", "box", "history", "newsletters", "market", "index"];
export const LIMIT_TEXT = `Lookup limit reached: this question has used its ${MAX_LOOKUPS} lookups. `
  + "Answer with what you have, and say plainly what you couldn't check.";

// USD per million tokens. Cache writes are the 5-minute kind.
export const PRICES = {
  "claude-sonnet-5-5": { input: 2.0, output: 10.0, cacheRead: 0.1, cacheWrite: 2.5 },
  "claude-haiku-5-5": { input: 0.1, output: 0.5, cacheRead: 0.01, cacheWrite: 0.125 },
};

// FX7 (claude/HANDOFF_BUG_FIXES_2026-12-23.md): what the counters rest on.
//   THE MONTH   a message holds HOLD_USD of his month before Anthropic is called, in one statement, and gives it back
//               when its real cost is known: messages sent at once can't all pass the cap (D8). A model with no price
//               here is refused, never counted as $0 (D10). An answer that stops before Anthropic says how long it was
//               counts CHARS_PER_TOKEN of what arrived (D9).
//   THE RUNS    every engine run a person starts (a pricing, a move's check and apply, a status or journal save, an
//               offer's re-check or re-price) counts against DAILY_RUNS, whatever comes back (D2; D1 table "runs").
//               His Confirm is counted, never refused (its check was); an injury card's Save isn't counted (one a card,
//               and the engine makes the cards).
export const HOLD_USD = 0.15;                  // about a first question (12-23: ~53,000 tokens written to the cache)
export const CHARS_PER_TOKEN = 3;
export const DAILY_RUNS = 25;                  // wrangler.toml DAILY_RUNS; this when it isn't set

export const WEB_SEARCH_USD = 0.01;            // GM6: $10 per 1,000 searches (config newsletter.drafting's web_search_per_1000)

const enc = new TextEncoder();

export class HttpError extends Error {
  constructor(status, message) {
    super(message);
    this.status = status;
  }
}

export function managers(env) {
  return String(env.MANAGERS || "").split(",").map((s) => s.trim()).filter(Boolean);
}

// GM5: the league's commissioner (COMMISSIONER), or null when it isn't set. Set to anyone but a manager: an error.
export function commissioner(env) {
  const c = String(env.COMMISSIONER || "").trim();
  if (!c) return null;
  if (!managers(env).includes(c)) throw new HttpError(500, "COMMISSIONER is not one of MANAGERS");
  return c;
}

export function leagueDay(now = new Date()) {
  return new Intl.DateTimeFormat("en-CA", { timeZone: "America/Los_Angeles", year: "numeric", month: "2-digit",
    day: "2-digit" }).format(now);
}

export async function sha256(text) {
  const d = await crypto.subtle.digest("SHA-256", enc.encode(String(text)));
  return [...new Uint8Array(d)].map((b) => b.toString(16).padStart(2, "0")).join("");
}

// Constant time for equal-length strings (both sides are SHA-256 hex here).
export function sameText(a, b) {
  a = String(a); b = String(b);
  let diff = a.length ^ b.length;
  for (let i = 0; i < Math.max(a.length, b.length); i++) diff |= (a.charCodeAt(i) | 0) ^ (b.charCodeAt(i) | 0);
  return diff === 0;
}

export function normInvite(code) {
  return String(code || "").toUpperCase().replace(/[^A-Z0-9]/g, "");
}

export function cost(model, u) {
  const p = PRICES[model];
  if (!p) return null;
  const m = (n, r) => ((n || 0) * r) / 1e6;
  return Math.round((m(u.input_tokens, p.input) + m(u.output_tokens, p.output) + m(u.cache_read, p.cacheRead)
    + m(u.cache_write, p.cacheWrite) + (u.web_searches || 0) * WEB_SEARCH_USD) * 1e6) / 1e6;
}

const API_HEADERS = { "Cache-Control": "no-store", "X-Content-Type-Options": "nosniff",
  "Referrer-Policy": "no-referrer", "Content-Security-Policy": "default-src 'none'; frame-ancestors 'none'" };

function json(status, body) {
  return new Response(JSON.stringify(body), { status,
    headers: { "Content-Type": "application/json; charset=utf-8", ...API_HEADERS } });
}

async function readJson(request, maxBytes, withText = false) {
  const raw = request.headers.get("Content-Length");
  if (raw === null) throw new HttpError(411, "a body needs a Content-Length");   // never buffer an unbounded body
  const len = Number(raw);
  if (!Number.isFinite(len) || len > maxBytes) throw new HttpError(413, "too large");
  const text = await request.text();
  if (text.length > maxBytes) throw new HttpError(413, "too large");
  let v;
  try { v = JSON.parse(text); } catch { throw new HttpError(400, "the body is not a JSON object"); }
  if (!v || typeof v !== "object" || Array.isArray(v)) throw new HttpError(400, "the body is not a JSON object");
  return withText ? { v, text } : v;
}

function needManager(env, m) {
  if (typeof m !== "string" || !managers(env).includes(m)) throw new HttpError(400, "unknown manager");
  return m;
}

function nowSec() {
  return Math.floor(Date.now() / 1000);
}

// ---------------------------------------------------------------- chats (GC1)

export const CHAT_ID_RE = /^[A-Za-z0-9_-]{22}$/;   // 16 bytes in base64url (the migration's: 22 hex)
const B64U_RE = /^[A-Za-z0-9_-]+$/;

export function newChatId() {
  const a = crypto.getRandomValues(new Uint8Array(16));
  let t = "";
  for (const b of a) t += String.fromCharCode(b);
  return btoa(t).replace(/\+/g, "-").replace(/\//g, "_").replace(/=+$/, "");
}

function chatIdOf(v, required = false) {
  if (v === undefined || v === null) {
    if (required) throw new HttpError(400, "which chat?");
    return null;
  }
  if (typeof v !== "string" || !CHAT_ID_RE.test(v)) throw new HttpError(400, "bad chat id");
  return v;
}

const NEWEST = "ORDER BY updated_at DESC, created_at DESC, id DESC";

async function newestChat(env, m) {
  return env.DB.prepare(`SELECT id, created_at, updated_at, title_iv, title_ct FROM chats WHERE manager = ? ${NEWEST} LIMIT 1`)
    .bind(m).first();
}

// Turns with no chat (stored by a pre-GC1 page between the migration and the deploy) go into one
// untitled chat, as the migration does.
async function adoptLoose(env, m) {
  const loose = await env.DB.prepare(
    "SELECT COUNT(*) AS n, MIN(ts) AS a, MAX(ts) AS b FROM messages WHERE manager = ? AND chat_id IS NULL").bind(m).first();
  if (!loose?.n) return;
  const id = newChatId();
  await env.DB.batch([
    env.DB.prepare("INSERT INTO chats (manager, id, created_at, updated_at) VALUES (?, ?, ?, ?)").bind(m, id, loose.a, loose.b),
    env.DB.prepare("UPDATE messages SET chat_id = ? WHERE manager = ? AND chat_id IS NULL").bind(id, m),
  ]);
}

// ---------------------------------------------------------------- auth

export async function authenticate(env, body, ip = "unknown") {
  const m = needManager(env, body.manager);
  if (typeof body.token !== "string" || body.token.length < 20 || body.token.length > 200) {
    throw new HttpError(401, "not signed in");
  }
  const now = nowSec();
  const a = await env.DB.prepare("SELECT verifier_hash, failures, locked_until FROM accounts WHERE manager = ?").bind(m).first();
  if (!a) throw new HttpError(401, "not set up: ask Nick for an invite");
  const f = await env.DB.prepare("SELECT locked_until FROM auth_failures WHERE manager = ? AND ip = ?").bind(m, ip).first();
  if ((a.locked_until || 0) > now || (f?.locked_until || 0) > now) {
    throw new HttpError(429, "too many wrong passphrases: try again in an hour");
  }
  if (!sameText(await sha256(body.token), a.verifier_hash)) {
    // One statement each, so parallel guesses can't all read the same count (review 12-01).
    // In SQLite every SET expression sees the row's old values.
    const L = LIMITS.failuresBeforeLock, B = LIMITS.managerFailuresBeforeLock, lock = now + LIMITS.lockSeconds;
    await env.DB.batch([
      env.DB.prepare(
        "INSERT INTO auth_failures (manager, ip, failures, locked_until) VALUES (?, ?, 1, 0) "
        + "ON CONFLICT(manager, ip) DO UPDATE SET "
        + "failures = CASE WHEN failures + 1 >= ? THEN 0 ELSE failures + 1 END, "
        + "locked_until = CASE WHEN failures + 1 >= ? THEN ? ELSE locked_until END").bind(m, ip, L, L, lock),
      env.DB.prepare(
        "UPDATE accounts SET failures = CASE WHEN failures + 1 >= ? THEN 0 ELSE failures + 1 END, "
        + "locked_until = CASE WHEN failures + 1 >= ? THEN ? ELSE locked_until END WHERE manager = ?")
        .bind(B, B, lock, m),
    ]);
    throw new HttpError(401, "wrong passphrase");
  }
  await env.DB.prepare("DELETE FROM auth_failures WHERE manager = ? AND ip = ?").bind(m, ip).run();
  if (a.failures) await env.DB.prepare("UPDATE accounts SET failures = 0 WHERE manager = ?").bind(m).run();
  return m;
}

// ---------------------------------------------------------------- handlers

async function handleSnapshot(request, env) {
  const auth = request.headers.get("Authorization") || "";
  const want = env.UPLOAD_TOKEN ? `Bearer ${env.UPLOAD_TOKEN}` : null;
  if (!want || !sameText(await sha256(auth), await sha256(want))) throw new HttpError(401, "bad upload token");
  const { v: snap, text } = await readJson(request, LIMITS.snapshotBytes, true);
  if (snap.schema !== 1 || !snap.teams || typeof snap.teams !== "object") {
    throw new HttpError(400, "not a schema-1 snapshot with teams");
  }
  const missing = managers(env).filter((m) => !snap.teams[m]);
  if (missing.length) throw new HttpError(400, `the snapshot has no team for ${missing.join(", ")}`);
  // BT1: the bet markets (the engine's modules/bets.markets_part) go to their own key, never into the prompt: the
  // Worker prices bets only from them, and the model never quotes a price the Worker owns. None: bets stay closed.
  let core = text;
  await env.KV.put("bets_markets", snap.bets && typeof snap.bets === "object" ? JSON.stringify(snap.bets) : "null");
  if ("bets" in snap) {
    delete snap.bets;
    core = JSON.stringify(snap);
  }
  // GM6: the re-check of each manager's plans is private: its own key, never in the prompt every GM shares
  let prev = null;
  try { prev = JSON.parse((await env.KV.get(RECHECK_KEY)) || "null"); } catch { prev = null; }
  await env.KV.put(RECHECK_KEY, JSON.stringify(nextStored(takeRecheck(snap), prev)));
  core = JSON.stringify(snap);
  // GT1: the free agents past the core's top ones (when the snapshot ran over its budget) stay out of the
  // prompt: the free_agents lookup reads them from here
  if (Array.isArray(snap.free_agents_more)) {
    await env.KV.put("snapshot_more", JSON.stringify(snap.free_agents_more));
    delete snap.free_agents_more;
    core = JSON.stringify(snap);
  } else {
    await env.KV.put("snapshot_more", "[]");
  }
  await env.KV.put("snapshot", core, { metadata: { built_at: snap.built_at || null, chars: core.length,
    run: snap.run?.id || null } });
  return { stored: snap.built_at || "ok", chars: core.length };
}

// GM5: POST /journal, the same auth as /snapshot: the commissioner's journal, to ITS OWN key (never the snapshot's).
// Refused for anyone but the commissioner. The answer and any error never quote a line.
async function handleJournal(request, env) {
  await uploadAuth(request, env);
  const b = await readJson(request, JOURNAL_BYTES);
  const comm = commissioner(env);
  if (!comm) throw new HttpError(503, "COMMISSIONER isn't set: the journal has no reader");
  if (b.manager !== comm) throw new HttpError(403, "the journal is the commissioner's only");
  let j;
  try { j = checkPush(b); } catch (e) {
    if (e instanceof JournalRefused) throw new HttpError(400, e.message);
    throw e;
  }
  let q = null;
  if (b.queue !== undefined && b.queue !== null) {                 // G3c: his queued window moves, their own key
    try { q = checkQueuePush(b.queue); } catch (e) {
      if (e instanceof QueueRefused) throw new HttpError(400, e.message);
      throw e;
    }
  }
  await env.KV.put(journalKey(comm), JSON.stringify(j), { metadata: { built_at: j.built_at, entries: j.lines.length } });
  if (q) await env.KV.put(queueKey(comm), JSON.stringify(q), { metadata: { built_at: q.built_at, entries: q.lines.length } });
  return { stored: j.lines.length, chars: j.lines.reduce((n, l) => n + l.length, 0), ...(q ? { queue: q.lines.length } : {}) };
}

// G3c: his queued window moves for his block (the commissioner only; "" for anyone else, whatever is stored): the
// pushed queue, and his queue receipts confirmed since (not in the ledger yet).
export async function queueFor(env, m) {
  const comm = commissioner(env);
  if (!comm || m !== comm) return "";
  let stored = null;
  try { stored = JSON.parse((await env.KV.get(queueKey(comm))) || "null"); } catch { stored = null; }
  const rows = (await env.DB.prepare("SELECT text, code FROM moves WHERE manager = ? AND kind = 'queue' AND state = 'confirmed' "
    + "ORDER BY confirmed_ms LIMIT 10").bind(comm).all()).results || [];
  return `${QUEUE_RULES}\n\n${queueText(stored, rows.map((r) => `${r.text} (GM #${r.code})`))}`;
}

// His journal's block (the commissioner only; "" for anyone else, whatever is stored).
export async function journalFor(env, m) {
  const comm = commissioner(env);
  if (!comm || m !== comm) return "";
  let stored = null;
  try { stored = JSON.parse((await env.KV.get(journalKey(comm))) || "null"); } catch { stored = null; }
  return journalText(comm, stored);
}

// GM6: the stored re-check (every reader below takes one manager's rows out of it: rowsFor, recheckText).
async function storedRecheck(env) {
  try { return JSON.parse((await env.KV.get(RECHECK_KEY)) || "null"); } catch { return null; }
}
export async function recheckFor(env, m) {
  return recheckText(await storedRecheck(env), m);
}

// ---------------------------------------------------------------- the data pack (GT1)

async function uploadAuth(request, env) {
  const auth = request.headers.get("Authorization") || "";
  const want = env.UPLOAD_TOKEN ? `Bearer ${env.UPLOAD_TOKEN}` : null;
  if (!want || !sameText(await sha256(auth), await sha256(want))) throw new HttpError(401, "bad upload token");
}

const KEY_RE = /^[a-z]+:[A-Za-z0-9:_.~' -]{1,160}$/;

function checkRun(v) {
  if (typeof v !== "string" || !v || v.length > 120) throw new HttpError(400, "bad run");
  return v;
}

// POST /pack, the same auth as /snapshot. {op: "hashes"} -> {hashes: {key: hash}};
// {op: "put", run, records: [{key, section, hash, json, search: [[text, next]]}]} -> {stored, changed};
// {op: "done", run, label, built_at, keys: [every key]} -> {deleted}: records not in keys are dropped, and
// the pack's run is set (the lookups name it).
async function handlePack(request, env) {
  await uploadAuth(request, env);
  const body = await readJson(request, LIMITS.packBytes);
  if (body.op === "hashes") {
    const r = await env.DB.prepare("SELECT key, hash FROM pack").all();
    const hashes = {};
    for (const x of r.results || []) hashes[x.key] = x.hash;
    return { hashes };
  }
  if (body.op === "put") {
    const run = checkRun(body.run);
    const recs = body.records;
    if (!Array.isArray(recs) || !recs.length || recs.length > LIMITS.packRecords) throw new HttpError(400, "bad records");
    let lines = 0;
    for (const r of recs) {
      if (!r || typeof r.key !== "string" || !KEY_RE.test(r.key)) throw new HttpError(400, "bad key");
      if (!PACK_SECTIONS.includes(r.section)) throw new HttpError(400, `bad section for ${r.key}`);
      if (typeof r.hash !== "string" || !/^[0-9a-f]{16,64}$/.test(r.hash)) throw new HttpError(400, `bad hash for ${r.key}`);
      if (typeof r.json !== "string" || !r.json || r.json.length > LIMITS.recordChars) throw new HttpError(413, `${r.key} is too large`);
      if (r.search !== undefined && !Array.isArray(r.search)) throw new HttpError(400, `bad search for ${r.key}`);
      for (const x of r.search || []) {
        if (!Array.isArray(x) || typeof x[0] !== "string" || typeof x[1] !== "string"
          || x[0].length > LIMITS.searchChars || x[1].length > 200) throw new HttpError(400, `bad search line in ${r.key}`);
      }
      lines += (r.search || []).length;
    }
    if (lines > LIMITS.searchLines) throw new HttpError(413, "too many search lines");
    const old = {};
    for (const x of (await env.DB.prepare("SELECT key, hash FROM pack").all()).results || []) old[x.key] = x.hash;
    const stmts = [];
    for (const r of recs) {
      stmts.push(env.DB.prepare(
        "INSERT INTO pack (key, section, run, hash, json) VALUES (?, ?, ?, ?, ?) ON CONFLICT(key) DO UPDATE SET "
        + "section = excluded.section, run = excluded.run, hash = excluded.hash, json = excluded.json")
        .bind(r.key, r.section, run, r.hash, r.json));
      stmts.push(env.DB.prepare("DELETE FROM pack_search WHERE key = ?").bind(r.key));
      for (const [t, n] of r.search || []) {
        stmts.push(env.DB.prepare("INSERT INTO pack_search (key, next, text) VALUES (?, ?, ?)").bind(r.key, n, t));
      }
    }
    await env.DB.batch(stmts);                  // one query against the per-invocation limit
    return { stored: recs.length, changed: recs.filter((r) => old[r.key] !== r.hash).map((r) => r.key) };
  }
  if (body.op === "done") {
    const run = checkRun(body.run);
    const keys = body.keys;
    if (!Array.isArray(keys) || keys.length > LIMITS.packKeys || keys.some((k) => typeof k !== "string" || !KEY_RE.test(k))) {
      throw new HttpError(400, "bad keys");
    }
    const keep = new Set(keys);
    const have = ((await env.DB.prepare("SELECT key FROM pack").all()).results || []).map((x) => x.key);
    const stale = have.filter((k) => !keep.has(k));
    const label = typeof body.label === "string" ? body.label.slice(0, 120) : run;
    const at = typeof body.built_at === "string" ? body.built_at.slice(0, 40) : "";
    const stmts = [];
    for (const k of stale) {
      stmts.push(env.DB.prepare("DELETE FROM pack WHERE key = ?").bind(k));
      stmts.push(env.DB.prepare("DELETE FROM pack_search WHERE key = ?").bind(k));
    }
    for (const [k, v] of [["run", run], ["label", label], ["built_at", at], ["records", String(keys.length)]]) {
      stmts.push(env.DB.prepare("INSERT INTO pack_meta (k, v) VALUES (?, ?) ON CONFLICT(k) DO UPDATE SET v = excluded.v").bind(k, v));
    }
    await env.DB.batch(stmts);
    return { deleted: stale.length, records: keys.length };
  }
  throw new HttpError(400, "op is hashes, put or done");
}

async function handleSalt(env, body) {
  const m = needManager(env, body.manager);
  const a = await env.DB.prepare("SELECT salt FROM accounts WHERE manager = ?").bind(m).first();
  if (!a) throw new HttpError(404, "not set up: ask Nick for an invite");
  return { salt: a.salt };
}

async function handleClaim(env, body) {
  const m = body.manager === undefined ? null : needManager(env, body.manager);   // the page sends none
  const code = normInvite(body.invite);
  if (code.length < 8) throw new HttpError(400, "that invite code is too short");
  if (typeof body.salt !== "string" || !/^[A-Za-z0-9_-]{22}$/.test(body.salt)) throw new HttpError(400, "bad salt");
  if (typeof body.verifier !== "string" || body.verifier.length < 20 || body.verifier.length > 200) {
    throw new HttpError(400, "bad verifier");
  }
  const h = await sha256(code);
  const vh = await sha256(body.verifier);
  const ts = new Date().toISOString();
  // Use the invite first, alone: only one claim can change the row (review 12-01: two taps at once).
  // The row says whose code it is; a manager sent along (the CLI) must match it.
  const used = await env.DB.prepare(
    "UPDATE invites SET used_at = ? WHERE code_hash = ? AND (? IS NULL OR manager = ?) AND used_at IS NULL "
    + "AND expires_at >= ? RETURNING manager").bind(ts, h, m, m, nowSec()).first();
  const owner = used?.manager;
  if (!owner || !managers(env).includes(owner)) {
    throw new HttpError(403, "that invite code isn't valid (used, expired, or for someone else): ask Nick for a new one");
  }
  // A new passphrase makes the old history unreadable, so it is deleted.
  await env.DB.batch([
    env.DB.prepare("DELETE FROM messages WHERE manager = ?").bind(owner),
    env.DB.prepare("DELETE FROM chats WHERE manager = ?").bind(owner),
    ...dropProposals(env, owner),
    env.DB.prepare("DELETE FROM auth_failures WHERE manager = ?").bind(owner),
    env.DB.prepare(
      "INSERT INTO accounts (manager, salt, verifier_hash, created_at, failures, locked_until) VALUES (?, ?, ?, ?, 0, 0) "
      + "ON CONFLICT(manager) DO UPDATE SET salt = excluded.salt, verifier_hash = excluded.verifier_hash, "
      + "created_at = excluded.created_at, failures = 0, locked_until = 0").bind(owner, body.salt, vh, ts),
  ]);
  return { ok: true, manager: owner };
}

// The three questions a new chat offers (Nick, 12-02). The third names his
// biggest remaining regular-season week and its opponent, from the snapshot.
export function starters(snap, m) {
  const out = ["Where are my title odds decided?", "What's my best move this week?"];
  const weeks = snap?.stakes?.teams?.[m]?.weeks || {};
  let best = null;
  for (const [w, r] of Object.entries(weeks)) {
    if (!r || typeof r.leverage !== "number" || !r.opponent) continue;
    if (!best || r.leverage > best.lev) best = { w: Number(w), lev: r.leverage, opp: String(r.opponent) };
  }
  out.push(best ? `How do I beat ${best.opp} in week ${best.w}?` : "Which weeks matter most for my title odds?");
  return out;
}

// GC1: his chats, newest first, with their encrypted titles and how many turns each holds.
async function handleChats(env, body, ip) {
  const m = await authenticate(env, body, ip);
  await adoptLoose(env, m);
  const r = await env.DB.prepare(
    "SELECT c.id, c.created_at, c.updated_at, c.title_iv, c.title_ct, "
    + "(SELECT COUNT(*) FROM messages x WHERE x.manager = c.manager AND x.chat_id = c.id) AS messages "
    + "FROM chats c WHERE c.manager = ? ORDER BY c.updated_at DESC, c.created_at DESC, c.id DESC LIMIT ?")
    .bind(m, LIMITS.keepChats + 5).all();
  return { chats: r.results || [] };
}

async function handleHistory(env, body, ip) {
  const m = await authenticate(env, body, ip);
  const limit = Math.max(1, Math.min(200, Math.floor(Number(body.limit)) || 50));
  await adoptLoose(env, m);
  // GC1: one chat's turns. No chat_id (a pre-GC1 page, or a phone with no open chat yet): his newest chat.
  let chatId = chatIdOf(body.chat_id);
  const chat = chatId
    ? await env.DB.prepare("SELECT id, created_at, updated_at, title_iv, title_ct FROM chats WHERE manager = ? AND id = ?")
      .bind(m, chatId).first()
    : await newestChat(env, m);
  if (!chatId) chatId = chat?.id || null;
  const r = chatId
    ? await env.DB.prepare("SELECT id, ts, role, iv, ct FROM messages WHERE manager = ? AND chat_id = ? ORDER BY id DESC LIMIT ?")
      .bind(m, chatId, limit).all()
    : { results: [] };
  const u = await env.DB.prepare("SELECT messages FROM usage WHERE manager = ? AND day = ?").bind(m, leagueDay()).first();
  let snap = null;
  try { snap = JSON.parse((await env.KV.get("snapshot")) || "null"); } catch { /* the page works without it */ }
  return { manager: m, chat_id: chatId, chat: chat || null, turns: (r.results || []).reverse(),
    today: { messages: u?.messages || 0, cap: intVar(env.DAILY_MESSAGES, 40) }, month: await monthOf(env, m),
    pricings: await pricingCounter(env, m),
    run: snap?.run?.label || null, starters: starters(snap, m), slots: snap?.league?.slots || null };
}

// D6: his cards that never became a receipt (a move or journal line he cancelled, let expire or had refused, or hasn't
// answered) are his words, not the league's records: they go with his chats. A receipt stays (LEAGUE_RULES rule 17), and
// an injury card is the engine's (the next night reads its state back).
const PROPOSALS = "manager = ? AND code IS NULL AND kind != 'injury' AND state IN ('checked', 'refused', 'failed', 'expired', 'cancelled')";
function dropProposals(env, m) {
  return [
    env.DB.prepare(`DELETE FROM move_players WHERE move_id IN (SELECT id FROM moves WHERE ${PROPOSALS})`).bind(m),
    env.DB.prepare(`DELETE FROM moves WHERE ${PROPOSALS}`).bind(m),
  ];
}

async function handleClear(env, body, ip) {
  const m = await authenticate(env, body, ip);
  await env.DB.batch([
    env.DB.prepare("DELETE FROM messages WHERE manager = ?").bind(m),
    env.DB.prepare("DELETE FROM chats WHERE manager = ?").bind(m),
    ...dropProposals(env, m),
    env.DB.prepare("DELETE FROM auth_failures WHERE manager = ? AND locked_until <= ?").bind(m, nowSec()),   // the addresses
  ]);
  return { cleared: true };
}

// GC1: one chat and its turns. Every statement names the signed-in manager, so another manager's chat
// (even one with the same id) is never touched.
async function handleDeleteChat(env, body, ip) {
  const m = await authenticate(env, body, ip);
  const id = chatIdOf(body.chat_id, true);
  const had = await env.DB.prepare("SELECT id FROM chats WHERE manager = ? AND id = ?").bind(m, id).first();
  await env.DB.batch([
    env.DB.prepare("DELETE FROM messages WHERE manager = ? AND chat_id = ?").bind(m, id),
    env.DB.prepare("DELETE FROM chats WHERE manager = ? AND id = ?").bind(m, id),
  ]);
  return { deleted: !!had };
}

function sealedOf(v, what, max) {
  for (const k of ["iv", "ct"]) {
    if (typeof v[k] !== "string" || !B64U_RE.test(v[k]) || v[k].length > max) throw new HttpError(400, `bad ${what}${k}`);
  }
}

async function handleStore(env, body, ip) {
  const m = await authenticate(env, body, ip);
  const turns = body.turns;
  if (!Array.isArray(turns) || !turns.length || turns.length > LIMITS.storeTurns) throw new HttpError(400, "bad turns");
  for (const t of turns) {
    if (!t || !["user", "assistant"].includes(t.role)) throw new HttpError(400, "bad role");
    sealedOf(t, "", LIMITS.ctChars);
  }
  // GC1: the chat. A page from before GC1 sends none: his newest chat, or a new one.
  let chatId = chatIdOf(body.chat_id);
  if (!chatId) chatId = (await newestChat(env, m))?.id || newChatId();
  let title = null;
  if (body.title !== undefined && body.title !== null) {
    if (typeof body.title !== "object") throw new HttpError(400, "bad title");
    sealedOf(body.title, "title ", LIMITS.titleChars);
    title = body.title;
  }
  const ts = new Date().toISOString();
  // The chat is made on its first store (with its title, if sent); a later store only moves updated_at.
  const stmts = [env.DB.prepare(
    "INSERT INTO chats (manager, id, created_at, updated_at, title_iv, title_ct) VALUES (?, ?, ?, ?, ?, ?) "
    + "ON CONFLICT(manager, id) DO UPDATE SET updated_at = excluded.updated_at")
    .bind(m, chatId, ts, ts, title?.iv ?? null, title?.ct ?? null)];
  for (const t of turns) {
    stmts.push(env.DB.prepare("INSERT INTO messages (manager, ts, role, iv, ct, chat_id) VALUES (?, ?, ?, ?, ?, ?)")
      .bind(m, ts, t.role, t.iv, t.ct, chatId));
  }
  stmts.push(env.DB.prepare(
    "DELETE FROM messages WHERE manager = ? AND id NOT IN (SELECT id FROM messages WHERE manager = ? ORDER BY id DESC LIMIT ?)")
    .bind(m, m, LIMITS.keepTurns));
  // Keep his newest 30 chats: older ones go, with their turns; so does a chat the 500-turn cap emptied.
  const keep = `SELECT id FROM chats WHERE manager = ? ${NEWEST} LIMIT ?`;
  stmts.push(
    env.DB.prepare(`DELETE FROM messages WHERE manager = ? AND chat_id IS NOT NULL AND chat_id NOT IN (${keep})`)
      .bind(m, m, LIMITS.keepChats),
    env.DB.prepare(`DELETE FROM chats WHERE manager = ? AND id NOT IN (${keep})`).bind(m, m, LIMITS.keepChats),
    env.DB.prepare("DELETE FROM chats WHERE manager = ? AND NOT EXISTS "
      + "(SELECT 1 FROM messages x WHERE x.manager = chats.manager AND x.chat_id = chats.id)").bind(m),
  );
  await env.DB.batch(stmts);
  return { stored: turns.length, chat_id: chatId };
}

export function cleanTurns(turns) {
  if (turns === undefined) return [];
  if (!Array.isArray(turns)) throw new HttpError(400, "turns must be a list");
  const out = [];
  for (const t of turns.slice(-LIMITS.historyTurns)) {
    if (!t || !["user", "assistant"].includes(t.role) || typeof t.text !== "string") throw new HttpError(400, "bad turn");
    let text = t.text.slice(0, LIMITS.turnChars);
    if (/[\uD800-\uDBFF]$/.test(text)) text = text.slice(0, -1);      // never half an emoji
    if (!text.trim()) continue;
    const last = out[out.length - 1];
    if (last && last.role === t.role) last.content += "\n\n" + text;   // the API wants turns to alternate
    else out.push({ role: t.role, content: text });
  }
  while (out.length && out[0].role !== "user") out.shift();            // and to start with the user
  if (out.length && out[out.length - 1].role === "user") out.pop();    // the new message is the last user turn
  return out;
}

// One statement: counts the message only while under the cap, so parallel requests can't pass it
// (review 12-01). A message counts even if Anthropic then fails: the cap is on asking.
async function bumpMessages(env, m, day, cap) {
  if (cap <= 0) return false;                              // D21: a first message has no row to compare with
  const r = await env.DB.prepare(
    "INSERT INTO usage (manager, day, messages, input_tokens, output_tokens, cache_read, cache_write, cost_usd) "
    + "VALUES (?, ?, 1, 0, 0, 0, 0, 0) ON CONFLICT(manager, day) DO UPDATE SET messages = messages + 1 "
    + "WHERE usage.messages < ? RETURNING messages").bind(m, day, cap).first();
  return !!r;
}

// A cap from wrangler.toml: "0" is off (D21), and only a missing or unreadable one is the default.
export function intVar(v, dflt) {
  if (v === undefined || v === null || String(v).trim() === "") return dflt;
  const n = Number(v);
  return Number.isFinite(n) && n >= 0 ? n : dflt;
}

// held: what holdBudget took for this message, given back as its real cost goes on.
async function addUsage(env, m, day, u, usd, lookups = 0, held = 0) {
  await env.DB.prepare(
    "UPDATE usage SET input_tokens = input_tokens + ?, output_tokens = output_tokens + ?, cache_read = cache_read + ?, "
    + "cache_write = cache_write + ?, cost_usd = MAX(0, ROUND(cost_usd + ?, 6)), lookups = lookups + ? WHERE manager = ? AND day = ?")
    .bind(u.input_tokens || 0, u.output_tokens || 0, u.cache_read || 0, u.cache_write || 0, (usd || 0) - held, lookups || 0,
      m, day).run();
}

// ---------------------------------------------------------------- his month's budget and his day's runs (FX7)

const monthCap = (env) => intVar(env.MONTHLY_USD_PER_MANAGER, 10);

// {used, cap} in dollars: his month so far (Pacific), an answer still being written at HOLD_USD.
export async function monthOf(env, m, day = leagueDay()) {
  const r = await env.DB.prepare("SELECT COALESCE(SUM(cost_usd), 0) AS usd FROM usage WHERE manager = ? AND day LIKE ?")
    .bind(m, day.slice(0, 7) + "-%").first();
  return { used: Math.round((r?.usd || 0) * 1e6) / 1e6, cap: monthCap(env) };
}

// D8: takes HOLD_USD from his month only while the month is under its cap, in one statement. false: it's used up.
async function holdBudget(env, m, day) {
  await env.DB.prepare("INSERT OR IGNORE INTO usage (manager, day) VALUES (?, ?)").bind(m, day).run();
  return !!(await env.DB.prepare("UPDATE usage SET cost_usd = cost_usd + ? WHERE manager = ? AND day = ? AND "
    + "(SELECT COALESCE(SUM(u.cost_usd), 0) FROM usage u WHERE u.manager = ? AND u.day LIKE ?) < ? RETURNING day")
    .bind(HOLD_USD, m, day, m, day.slice(0, 7) + "-%", monthCap(env)).first());
}
const releaseHold = (env, m, day) => env.DB.prepare("UPDATE usage SET cost_usd = MAX(0, ROUND(cost_usd - ?, 6)) WHERE manager = ? AND day = ?")
  .bind(HOLD_USD, m, day).run();

// D2: the engine runs he has started today, whatever came of them.
export async function runsOf(env, m, day = leagueDay()) {
  const cap = intVar(env.DAILY_RUNS, DAILY_RUNS);
  const r = await env.DB.prepare("SELECT n FROM runs WHERE manager = ? AND day = ?").bind(m, day).first();
  return { used: r?.n || 0, cap, left: Math.max(0, cap - (r?.n || 0)) };
}
const runsText = (cap) => (cap > 0 ? `you've started today's ${cap} engine runs: more after midnight Pacific`
  : "engine runs are switched off right now: ask Nick");
// Before anything is stored: refused once his day's runs are gone.
async function needRun(env, m) {
  const r = await runsOf(env, m);
  if (r.left <= 0) throw new HttpError(429, runsText(r.cap));
}
// As a run is started: counted, never refused (needRun was asked first, or it's his Confirm, which binds).
const countRun = (env, m) => env.DB.prepare("INSERT INTO runs (manager, day, n) VALUES (?, ?, 1) ON CONFLICT(manager, day) "
  + "DO UPDATE SET n = n + 1").bind(m, leagueDay()).run();
// Both in one statement, for a Save several cards can wait for at once.
async function takeRun(env, m) {
  const cap = intVar(env.DAILY_RUNS, DAILY_RUNS);
  const r = cap > 0 && await env.DB.prepare("INSERT INTO runs (manager, day, n) VALUES (?, ?, 1) ON CONFLICT(manager, day) "
    + "DO UPDATE SET n = n + 1 WHERE runs.n < ? RETURNING n").bind(m, leagueDay(), cap).first();
  if (!r) throw new HttpError(429, runsText(cap));
}

export function buildRequest(env, m, snapshotText, messages, today, { toolChoice = null, pricingsLeft = null, pending = "",
  journal = "", offers = "" } = {}) {
  const live = movesLive(env, m);
  const comm = commissioner(env);
  const isComm = !!comm && m === comm;                                // GM5: his journal and his tool, nobody else's
  return {
    model: env.MODEL,
    max_tokens: LIMITS.maxTokens,
    stream: true,
    // Adaptive thinking is Sonnet 5.5's default; effort sets how much it thinks (and costs).
    // 12-01: at the default (high) the first answer spent 1,500 tokens thinking and wrote nothing.
    thinking: { type: "adaptive" },
    output_config: { effort: env.EFFORT || "medium" },
    system: [
      { type: "text", text: `${GENERAL}\n\n${movesRules(live)}` },        // GM4: the switch is the deployment's
      { type: "text", text: snapshotBlock(snapshotText), cache_control: { type: "ephemeral" } },
      { type: "text", text: managerBlock(m, today, comm, pricingsLeft, live ? pending : "", isComm ? journal : "", offers) },   // T2: offers
    ],
    // the same list every call (GP1): it's in the cached prefix. GM4: propose_move only while moves are live.
    // GM5: propose_journal for the commissioner only (so his cached prefix is his own; the other three share one)
    // G3c: propose_queue for the commissioner only, beside his journal tool
    // G2: propose_trade for every manager, whatever MOVES_LIVE says (a pricing records nothing)
    // V5: propose_status for every manager, whatever MOVES_LIVE says (his own team's status only)
    // BT1: propose_bet while bets are live for him (BETS_LIVE): it opens his slip, never sends
    // GM6: player_news for every manager (the same list for all: the cached prefix)
    tools: [...toolDefs(managers(env)), NEWS_DEF, STATUS_DEF, PROPOSE_DEF, PROPOSE_TRADE_DEF, ...(live ? [MOVE_DEF] : []),
      ...(isComm ? [QUEUE_DEF, JOURNAL_DEF] : []), ...(betsLive(env, m) ? [PROPOSE_BET_DEF] : [])],
    ...(toolChoice ? { tool_choice: toolChoice } : {}),
    messages,
  };
}

// The newest tool results end the cached prefix, so the next round reads the earlier ones from the cache
// (a second breakpoint beside the snapshot's; the API allows four).
export function moveBreakpoint(messages) {
  for (const msg of messages) {
    if (Array.isArray(msg.content)) for (const b of msg.content) if (b && b.cache_control) delete b.cache_control;
  }
  const last = messages[messages.length - 1];
  if (last && Array.isArray(last.content) && last.content.length) {
    last.content[last.content.length - 1].cache_control = { type: "ephemeral" };
  }
}

async function callAnthropic(env, req) {
  return fetch("https://api.anthropic.com/v1/messages", {
    method: "POST",
    headers: { "x-api-key": env.ANTHROPIC_API_KEY, "anthropic-version": "2023-06-01", "content-type": "application/json" },
    body: JSON.stringify(req),
  });
}

async function failureKind(up) {
  let kind = `status ${up.status}`;
  try { kind = (await up.json())?.error?.type || kind; } catch { /* keep the status */ }
  return kind;                         // never the upstream body itself: it could echo the request
}

// One round of Anthropic's stream: text goes to the page as it comes ("event: text" {t}); a thinking block
// starting says "status" {thinking: true} (the thoughts stay unsent); every content block is kept whole,
// thinking blocks with their signatures, so the turn can be passed back unchanged (GT1).
export async function readRound(upstream, send, st) {
  const reader = upstream.body.getReader();
  const dec = new TextDecoder();
  let buf = "", stop = null, failed = null, out = 0, roundText = false, chars = 0, counted = false;
  const blocks = [], partial = {};
  try {
    for (;;) {
      const { value, done } = await reader.read();
      if (done) break;
      buf += dec.decode(value, { stream: true });
      let i;
      while ((i = buf.indexOf("\n\n")) >= 0) {
        const block = buf.slice(0, i);
        buf = buf.slice(i + 2);
        const line = block.split("\n").find((l) => l.startsWith("data:"));
        if (!line) continue;
        let ev;
        try { ev = JSON.parse(line.slice(5).trim()); } catch { continue; }
        const at = Number.isInteger(ev.index) ? ev.index : Math.max(0, blocks.length - 1);
        if (ev.type === "message_start" && ev.message?.usage) {
          const u = ev.message.usage;
          st.usage.input_tokens += u.input_tokens || 0;
          st.usage.cache_read += u.cache_read_input_tokens || 0;
          st.usage.cache_write += u.cache_creation_input_tokens || 0;
          out = u.output_tokens || 0;
        } else if (ev.type === "content_block_start" && ev.content_block) {
          const b = ev.content_block;
          if (b.type === "thinking") {
            blocks[at] = { type: "thinking", thinking: b.thinking || "", signature: b.signature || "" };
            if (!st.thinkingShown) { st.thinkingShown = true; await send("status", { thinking: true }); }
          } else if (b.type === "redacted_thinking") blocks[at] = { type: "redacted_thinking", data: b.data };
          else if (b.type === "text") blocks[at] = { type: "text", text: b.text || "" };
          else if (b.type === "tool_use") { blocks[at] = { type: "tool_use", id: b.id, name: b.name, input: {} }; partial[at] = ""; }
          else blocks[at] = { ...b };
        } else if (ev.type === "content_block_delta" && ev.delta) {
          const d = ev.delta;
          let b = blocks[at];
          chars += String(d.text || d.thinking || d.partial_json || "").length;
          if (d.type === "text_delta") {
            if (!b) b = blocks[at] = { type: "text", text: "" };
            b.text += d.text;
            if (st.wrote && !roundText) await send("text", { t: "\n\n" });   // a new round's text, after a lookup
            roundText = true;
            st.wrote = true;
            await send("text", { t: d.text });
          } else if (d.type === "thinking_delta" && b) b.thinking += d.thinking;
          else if (d.type === "signature_delta" && b) b.signature = (b.signature || "") + d.signature;
          else if (d.type === "input_json_delta") partial[at] = (partial[at] || "") + (d.partial_json || "");
        } else if (ev.type === "content_block_stop") {
          const b = blocks[at];
          if (b && b.type === "tool_use") {
            try { b.input = partial[at] ? JSON.parse(partial[at]) : {}; } catch { b.input = {}; }
          }
        } else if (ev.type === "message_delta") {
          if (Number.isFinite(ev.usage?.output_tokens)) { out = ev.usage.output_tokens; counted = true; }
          if (ev.delta?.stop_reason) stop = ev.delta.stop_reason;
        } else if (ev.type === "error") {
          failed = ev.error?.type || "error";
        }
      }
    }
  } catch {
    failed = failed || "stream_broken";               // the client left, or Anthropic's stream broke
    try { await reader.cancel(); } catch { /* already closed */ }   // stop generating (and billing)
  }
  // D9: it stopped before Anthropic said how long it was (he closed the page, or the stream broke): what arrived
  if (!counted) out = Math.max(out, Math.ceil(chars / CHARS_PER_TOKEN));
  st.usage.output_tokens += out;
  // an empty text block can't be sent back (the API refuses it); everything else goes back as it came
  return { blocks: blocks.filter((b) => b && !(b.type === "text" && !b.text)), stop, failed };
}

// The whole answer: rounds until it ends, running the lookups between them. Streams to the page; returns
// {readable, done}. onEnd(usage, lookups) records the usage (best effort) and returns the cost.
export function converse(env, ctx, first, onEnd) {
  const { readable, writable } = new TransformStream();
  const w = writable.getWriter();
  const send = (event, data) => w.write(enc.encode(`event: ${event}\ndata: ${JSON.stringify(data)}\n\n`));
  const st = { usage: { input_tokens: 0, output_tokens: 0, cache_read: 0, cache_write: 0 }, wrote: false,
    thinkingShown: false, lookups: 0, news: 0, capped: false, proposed: false };
  let snapObj;
  const snapshot = async () => {
    if (snapObj === undefined) {
      try { snapObj = JSON.parse(ctx.snapshotText); } catch { snapObj = null; }
      try { if (snapObj) snapObj.free_agents_more = JSON.parse((await env.KV.get("snapshot_more")) || "[]"); } catch { /* the core's list only */ }
    }
    return snapObj;
  };
  const pump = (async () => {
    let up = first, failed = null, stop = null;
    const messages = [...ctx.messages];
    try {
      for (let round = 1; ; round++) {
        const r = await readRound(up, send, st);
        stop = r.stop;
        if (r.failed) { failed = r.failed; break; }
        if (r.stop !== "tool_use") break;
        if (round >= LIMITS.maxRounds) { failed = "it kept looking things up"; break; }
        const results = [];
        for (const u of r.blocks.filter((b) => b.type === "tool_use")) {
          if (u.name === MOVE) {                    // GM4: a move's check, never a lookup; his Confirm records it
            let content, isError = false;
            try {
              if (!movesLive(env, ctx.manager)) throw new ToolError("Not here: moves through the GM aren't live yet. Say: \"Moves through the GM start soon; for now, post it in the group chat as usual.\"");
              if (!ctx.allowPropose) throw new ToolError("Not here: this answer reads a pricing that just came back. Don't propose a move.");
              if (st.moveProposed || st.proposed || st.journalProposed || st.statusProposed || st.betProposed) throw new ToolError("One move a proposal, one proposal an answer: its card is already on his screen.");
              const row = await moveProposal(env, ctx.manager, u.input, ctx.chatId ?? null, await snapshot());
              st.moveProposed = true;
              await send("move", { mid: row.id, text: row.text, kind: row.kind });
              content = `The check is running: "${row.text}". In about a minute a Confirm card (or the engine's refusal, in `
                + "the ledger's words) appears on his screen. Only his tap on Confirm records it, binding from that moment. "
                + "Until then never say it's done. Say in a sentence what you proposed and that it's being checked.";
            } catch (e) {
              isError = true;
              content = e instanceof ToolError ? e.message : "the move's check failed to start";
              if (!(e instanceof ToolError)) console.error("gm-worker move:", e && e.name);
            }
            results.push({ type: "tool_result", tool_use_id: u.id, content, ...(isError ? { is_error: true } : {}) });
            continue;
          }
          if (u.name === QUEUE) {                   // G3c: his queued window move's check; the commissioner only
            let content, isError = false;
            try {
              const comm = commissioner(env);
              if (!comm || ctx.manager !== comm) throw new ToolError("Not here: only the commissioner queues window moves.");
              if (!ctx.allowPropose) throw new ToolError("Not here: this answer reads a pricing that just came back. Don't queue a move.");
              if (st.proposed || st.moveProposed || st.journalProposed || st.statusProposed || st.betProposed) throw new ToolError("One proposal an answer: a card is already on his screen.");
              const row = await queueProposal(env, ctx.manager, u.input, ctx.chatId ?? null, await snapshot());
              st.moveProposed = true;
              await send("move", { mid: row.id, text: row.text, kind: row.kind });
              content = `The check is running: "${row.text}". In about a minute a card (or the engine's refusal, in the ledger's `
                + "words) appears on his screen. Only his tap queues it for the bot at the window. Until then never say it's "
                + "queued. Say in a sentence what you proposed and that it's being checked.";
            } catch (e) {
              isError = true;
              content = e instanceof ToolError ? e.message : "the queued move's check failed to start";
              if (!(e instanceof ToolError)) console.error("gm-worker queue:", e && e.name);
            }
            results.push({ type: "tool_result", tool_use_id: u.id, content, ...(isError ? { is_error: true } : {}) });
            continue;
          }
          if (u.name === JOURNAL) {                 // GM5: a journal line for his Save; the commissioner only
            let content, isError = false;
            try {
              const comm = commissioner(env);
              if (!comm || ctx.manager !== comm) throw new ToolError("Not here: the journal is the commissioner's only.");
              if (!ctx.allowPropose) throw new ToolError("Not here: this answer reads a pricing that just came back. Don't propose a journal line.");
              if (st.proposed || st.moveProposed || st.journalProposed || st.statusProposed || st.betProposed) throw new ToolError("One proposal an answer: a card is already on his screen.");
              const row = await journalProposal(env, ctx.manager, u.input, ctx.chatId ?? null);
              st.journalProposed = true;
              await send("journal", { mid: row.id, text: row.text });
              content = `The card is on his screen with the exact line: "${row.text}". He taps Save (it's written to his journal `
                + "in about a minute) or Cancel. Never say it's saved until the card says so. Say in a sentence what you offered.";
            } catch (e) {
              isError = true;
              content = e instanceof ToolError ? e.message : "the journal card failed to start";
              if (!(e instanceof ToolError)) console.error("gm-worker journal:", e && e.name);
            }
            results.push({ type: "tool_result", tool_use_id: u.id, content, ...(isError ? { is_error: true } : {}) });
            continue;
          }
          if (u.name === STATUS) {                  // V5: his own team's status for his Save; every manager
            let content, isError = false;
            try {
              if (!ctx.allowPropose) throw new ToolError("Not here: this answer reads a pricing that just came back. Don't propose a status.");
              if (st.proposed || st.moveProposed || st.journalProposed || st.statusProposed || st.betProposed) throw new ToolError("One proposal an answer: a card is already on his screen.");
              const row = await statusProposal(env, ctx.manager, u.input, ctx.chatId ?? null, await snapshot());
              st.statusProposed = true;
              const c = checkOf(row);
              await send("teamstatus", { mid: row.id, text: row.text, status: c.status, line: c.line || "" });   // not "status": that's thinking
              content = proposedText(c.status, c.line || "");
            } catch (e) {
              isError = true;
              content = e instanceof ToolError ? e.message : "the status card failed to start";
              if (!(e instanceof ToolError)) console.error("gm-worker status:", e && e.name);
            }
            results.push({ type: "tool_result", tool_use_id: u.id, content, ...(isError ? { is_error: true } : {}) });
            continue;
          }
          if (u.name === PROPOSE_BET) {             // BT1: the bet slip on his screen, filled in; only his Send proposes
            let content, isError = false;
            try {
              if (!ctx.allowPropose) throw new ToolError("Not here: this answer reads a pricing that just came back. Don't open a bet slip.");
              if (!betsLive(env, ctx.manager)) throw new ToolError(BETS_OFF_TEXT);
              if (st.proposed || st.moveProposed || st.journalProposed || st.statusProposed || st.betProposed) {
                throw new ToolError("One proposal an answer: a card is already on his screen.");
              }
              let slip;
              try { slip = slipFromTool(await betMarkets(env), managers(env), ctx.manager, u.input); } catch (e) {
                if (e instanceof BetRefused) throw new ToolError(e.message);
                throw e;
              }
              st.betProposed = true;
              await send("betslip", slip);
              content = `The bet slip is on his screen: ${slip.name}, ${slip.terms}${slip.stake ? `, $${slip.stake}` : ""}, `
                + `offered to ${slip.to || "anyone"}. Only his tap on Send makes the proposal; he can change the stake, the side `
                + "or who it's for first. Say in a sentence what you filled in.";
            } catch (e) {
              isError = true;
              content = e instanceof ToolError ? e.message : "the bet slip failed to open";
              if (!(e instanceof ToolError)) console.error("gm-worker bet:", e && e.name);
            }
            results.push({ type: "tool_result", tool_use_id: u.id, content, ...(isError ? { is_error: true } : {}) });
            continue;
          }
          if (u.name === PROPOSE || u.name === PROPOSE_TRADE) {   // GP1, G2: a proposal, never a lookup and never a pricing
            let content, isError = false;
            const trade = u.name === PROPOSE_TRADE;
            try {
              if (!ctx.allowPropose) throw new ToolError("Not here: this answer reads a pricing that just came back. Don't propose another.");
              if (st.proposed || st.moveProposed || st.journalProposed || st.statusProposed || st.betProposed) throw new ToolError("One proposal an answer: the card is already on his screen.");
              const p = await proposal(env, ctx.manager, u.input, await snapshot(), trade);
              st.proposed = true;
              await send("propose", p);
              content = trade
                ? `The confirm card is on his screen: "${p.moves}". He taps Price it (it uses 1 of his ${p.left} pricings `
                  + "left today) or Not now. The engine checks the trade's rules and prices both teams; the numbers land in "
                  + "this chat in a few minutes, as a card; until then give no number for it. Now say in a sentence or two "
                  + "why it needs pricing."
                : `The confirm card is on his screen: "${p.moves}" (${p.when || "the next window"}). He taps Price it `
                + `(it uses 1 of his ${p.left} pricings left today) or Not now. The numbers land in this chat in about a `
                + "minute, as a card; until then give no number for it. Now say in a sentence or two why it needs pricing.";
            } catch (e) {
              isError = true;
              content = e instanceof ToolError ? e.message : "the proposal failed";
              if (!(e instanceof ToolError)) console.error("gm-worker propose:", e && e.name);
            }
            results.push({ type: "tool_result", tool_use_id: u.id, content, ...(isError ? { is_error: true } : {}) });
            continue;
          }
          if (u.name === NEWS) {                    // GM6: a player's news: its own limit, its cost on this message
            let content, isError = false;
            try {
              if (!ctx.allowPropose) throw new ToolError("Not here: this answer reads a pricing that just came back. Don't search the news.");
              if (st.news >= MAX_NEWS) throw new ToolError(NEWS_LIMIT_TEXT);
              content = await newsLookup(env, u.input, await snapshot(), st, send);
            } catch (e) {
              isError = true;
              content = e instanceof ToolError ? e.message
                : e instanceof NewsFailed ? `${e.message}: say you couldn't check the news just now.` : "the news search failed";
              if (!(e instanceof ToolError)) console.error("gm-worker news:", e && e.name);
            }
            results.push({ type: "tool_result", tool_use_id: u.id, content, ...(isError ? { is_error: true } : {}) });
            continue;
          }
          if (st.lookups >= MAX_LOOKUPS) {
            st.capped = true;
            results.push({ type: "tool_result", tool_use_id: u.id, content: LIMIT_TEXT });
            continue;
          }
          st.lookups++;
          st.thinkingShown = false;                 // after a lookup, the page says "Thinking…" again
          await send("status", { lookup: lookupLabel(u.name, u.input) });
          let content, isError = false;
          try {
            content = await runTool(env, u.name, u.input, { managers: managers(env), snapshot: await snapshot() });
          } catch (e) {
            isError = true;                         // a lookup's failure is the model's to read, never a crash
            content = e instanceof ToolError ? e.message : "the lookup failed";
            if (!(e instanceof ToolError)) console.error("gm-worker lookup:", u.name, e && e.name);
          }
          if (st.lookups === MAX_LOOKUPS && !isError) content += `\n(That was this question's last lookup: ${MAX_LOOKUPS} of ${MAX_LOOKUPS}.)`;
          results.push({ type: "tool_result", tool_use_id: u.id, content, ...(isError ? { is_error: true } : {}) });
        }
        messages.push({ role: "assistant", content: r.blocks }, { role: "user", content: results });
        moveBreakpoint(messages);
        up = await callAnthropic(env, buildRequest(env, ctx.manager, ctx.snapshotText, messages, ctx.day,
          { toolChoice: st.capped ? { type: "none" } : null, pricingsLeft: ctx.pricingsLeft ?? null, pending: ctx.pending || "",
            journal: ctx.journal || "", offers: ctx.offers || "" }));
        if (!up.ok || !up.body) {
          const kind = await failureKind(up);
          failed = kind === "billing_error" || /credit/i.test(kind) ? "out of credit" : kind;
          break;
        }
      }
    } catch (e) {
      failed = failed || "stream_broken";
    }
    if (!failed && !st.wrote) failed = stop === "max_tokens" ? "it ran out of room before answering" : "no answer";
    let usd = null;
    try { usd = await onEnd(st.usage, st.lookups, !!failed && !st.wrote); } catch { /* the usage row is best effort; the answer still ends */ }
    try {
      if (failed) await send("error", { error: `the answer stopped early (${failed}): try again` });
      else await send("done", { usage: st.usage, cost_usd: usd, stop_reason: stop, lookups: st.lookups });
    } catch { /* the client is gone */ }
    try { await w.close(); } catch { /* the client is gone */ }
  })();
  return { readable, done: pump };
}

// GM6: one player_news call. Only a real player's name leaves this function (playerOf: the hub's list or a roster), with his
// NBA team and "injury" or "news"; the search's tokens and count go on the message's usage whatever it found.
async function newsLookup(env, input, snap, st, send) {
  const about = input?.about;
  if (about !== "injury" && about !== "news") throw new ToolError("about is injury or news");
  const rules = newsRules(snap);
  if (!rules) throw new ToolError("The news search isn't set up in this snapshot yet: say you can't check the news.");
  const p = await playerOf(env, input?.player, snap);
  if (!p.hit) {
    throw new ToolError(p.ambiguous ? `Which one: ${p.ambiguous.join(", ")}?` : "Not searched: that isn't a player the hub knows. Give one player's full name.");
  }
  st.news++;
  st.thinkingShown = false;
  await send("status", { lookup: lookupLabel(NEWS, { player: p.hit }) });
  const spent = (usage) => { for (const k of Object.keys(usage || {})) st.usage[k] = (st.usage[k] || 0) + usage[k]; };
  let reading;
  try {
    const got = await searchNews(env, { player: p.hit, team: p.team, about }, rules);
    spent(got.usage);
    reading = got.reading;
  } catch (e) {
    if (e instanceof NewsFailed) spent(e.usage);           // D9: a search that broke after it was asked is still billed
    throw e;
  }
  return JSON.stringify({ lookup: NEWS, player: p.hit, about, ...reading, engine_has: p.engine,
    rule: "The engine's entry still rules every number. If this news disagrees with engine_has, say so." });
}

async function handleChat(request, env, ctx, body, ip) {
  const m = await authenticate(env, body, ip);
  const read = body.price_read !== undefined && body.price_read !== null;   // GP1: the GM's read of a pricing
  let message = typeof body.message === "string" ? body.message.trim() : "";
  if (!read && !message) throw new HttpError(400, "an empty message");
  if (message.length > LIMITS.messageChars) throw new HttpError(400, `messages are limited to ${LIMITS.messageChars} characters`);
  const turns = cleanTurns(body.turns);
  if (!PRICES[env.MODEL]) throw new HttpError(503, "your GM's model has no price on file, so its cost can't be counted: ask Nick");   // D10
  const snap = await env.KV.get("snapshot");
  if (!snap) throw new HttpError(503, "the league snapshot isn't there yet: it arrives after the next run");
  const day = leagueDay();
  const cap = intVar(env.DAILY_MESSAGES, 40);
  if (cap <= 0 || monthCap(env) <= 0) throw new HttpError(503, "your GM is switched off right now: ask Nick");      // D21
  if (!(await holdBudget(env, m, day))) {
    throw new HttpError(429, "you've used this month's GM budget: it resets on the 1st (Pacific)");
  }
  let readJob = null;                                          // D12: the pricing whose read this call has claimed
  try {
    if (read) {
      // The page's automatic turn when a pricing comes back: built HERE from the stored result (never the
      // page's text), once per job, and not one of the day's messages (the handoff: it doesn't count).
      message = await priceReadMessage(env, m, body.price_read);
      readJob = body.price_read;
    } else if (!(await bumpMessages(env, m, day, cap))) {
      throw new HttpError(429, `you've used today's ${cap} messages: they reset at midnight Pacific`);
    }
    return await answerChat(env, ctx, body, { m, day, snap, turns, message, read, readJob });
  } catch (e) {                                                // no answer started: the hold and the read go back
    await releaseHold(env, m, day);
    if (readJob) await unread(env, readJob);
    throw e;
  }
}

// D12: a read that never came back can be asked for again.
const unread = (env, id) => env.DB.prepare("UPDATE price_jobs SET read_at = NULL WHERE id = ? AND delivered IS NULL").bind(id).run();

async function answerChat(env, ctx, body, { m, day, snap, turns, message, read, readJob }) {
  const counter = await pricingCounter(env, m);
  const chatId = chatIdOf(body.chat_id);                       // GM4: where a move's card belongs
  let pending = "";
  if (movesLive(env, m)) {                                     // GM4: every GM sees the binding receipts
    let snapObj = null;
    try { snapObj = JSON.parse(snap); } catch { /* no ledger mark: every recent receipt is listed */ }
    pending = pendingText(await pendingReceipts(env, snapObj), m);
  }
  const notes = await journalFor(env, m);                      // GM5: "" for everyone but the commissioner
  const q = await queueFor(env, m);                            // G3c: likewise
  const dr = await draftsFor(env, m);                          // ID1: likewise
  const journal = [notes, q, dr].filter(Boolean).join("\n\n");
  // T2: his offers (live), the league's agreed trades; BT1: his bets, the markets and the hours (while live for him)
  // GM6: first, his own plans that stopped working (never another manager's)
  const offers = [await recheckFor(env, m), await offersFor(env, m), await betsFor(env, m)].filter(Boolean).join("\n\n");
  const messages = [...turns, { role: "user", content: message }];
  const req = buildRequest(env, m, snap, messages, day, { pricingsLeft: counter.left, pending, journal, offers });
  let up = null;
  try { up = await callAnthropic(env, req); } catch { throw new HttpError(502, "the GM couldn't answer (no connection)"); }
  if (!up.ok || !up.body) {
    const kind = await failureKind(up);
    throw new HttpError(up.status === 429 || up.status === 529 ? 503 : 502,
      kind === "billing_error" || /credit/i.test(kind) ? "the GM is out of credit this month" : `the GM couldn't answer (${kind})`);
  }
  const { readable, done } = converse(env, { manager: m, day, snapshotText: snap, messages, allowPropose: !read,
    pricingsLeft: counter.left, chatId, pending, journal, offers }, up, async (u, lookups, nothing) => {
    const usd = cost(env.MODEL, u);
    await addUsage(env, m, day, u, usd, lookups, HOLD_USD);
    if (nothing && readJob) await unread(env, readJob);
    return usd;
  });
  ctx.waitUntil(done);
  return new Response(readable, { status: 200,
    headers: { "Content-Type": "text/event-stream; charset=utf-8", ...API_HEADERS } });
}

// ---------------------------------------------------------------- pricing (GP1)

export async function pricingCounter(env, m, day = leagueDay()) {
  const cap = intVar(env.DAILY_PRICINGS, 3);
  const u = await env.DB.prepare("SELECT pricings FROM usage WHERE manager = ? AND day = ?").bind(m, day).first();
  const used = Math.max(0, Number(u?.pricings) || 0);
  return { used, cap, left: Math.max(0, cap - used) };
}

function jobIdOf(v) {
  if (typeof v !== "string" || !JOB_ID_RE.test(v)) throw new HttpError(400, "bad job id");
  return v;
}

const LIVE = "('pending', 'running')";

// A job leaves pending/running once: done (counted), refused or failed (the pricing given back). The
// refund and the state change are one batch, and both are guarded by the job still being live, so a
// late or repeated result can't refund twice. Returns false when the job wasn't live.
async function settle(env, id, state, resultText = null, delivered = false) {
  const row = await env.DB.prepare(`SELECT state FROM price_jobs WHERE id = ? AND state IN ${LIVE}`).bind(id).first();
  if (!row) return false;
  const now = nowSec();
  const stmts = [];
  if (state !== "done") {
    stmts.push(env.DB.prepare("UPDATE usage SET pricings = pricings - 1 WHERE pricings > 0 AND EXISTS (SELECT 1 FROM "
      + `price_jobs j WHERE j.id = ? AND j.counted > 0 AND j.state IN ${LIVE} AND j.manager = usage.manager AND j.day = usage.day)`)
      .bind(id));
  }
  stmts.push(env.DB.prepare("UPDATE price_jobs SET state = ?, finished = ?, result = ?, "
    + "counted = CASE WHEN ? = 'done' THEN counted ELSE 0 END, delivered = CASE WHEN ? THEN ? ELSE delivered END "
    + `WHERE id = ? AND state IN ${LIVE}`).bind(state, now, resultText, state, delivered ? 1 : 0, now, id));
  await env.DB.batch(stmts);
  await offerSettled(env, id, state, resultText);          // T2: an offer's Accept re-check or free re-price
  return true;
}

// Pricings with no result 5 minutes after the tap fail (given back); plain text older than 24 hours goes.
async function sweep(env) {
  const now = nowSec();
  const stale = await env.DB.prepare(`SELECT id, moves, created FROM price_jobs WHERE state IN ${LIVE} AND created < ?`)
    .bind(now - PRICE_TIMEOUT_S).all();
  for (const r of stale.results || []) {
    if (r.created < now - timeoutFor(r.moves)) await settle(env, r.id, "failed");   // G2: a trade has longer
  }
  await env.DB.prepare("UPDATE price_jobs SET moves = NULL, result = NULL, pid = NULL, chat_id = NULL, "
    + `delivered = COALESCE(delivered, ?) WHERE state NOT IN ${LIVE} AND COALESCE(finished, created) < ? `
    + "AND (moves IS NOT NULL OR result IS NOT NULL OR delivered IS NULL)").bind(now, now - RESULT_TTL_S).run();
}

function jobView(r) {
  let result = null;
  if (r.result) { try { result = JSON.parse(r.result); } catch { result = null; } }
  return { id: r.id, chat_id: r.chat_id || null, pid: r.pid || null, moves: r.moves || null, state: r.state,
    created: r.created, finished: r.finished || null, result, kind: isTrade(r.moves) ? "trade" : "moves",
    ...(r.counted > 0 ? { n: r.counted, day: r.day } : {}),
    ...(r.offer ? { offer: r.offer } : {}) };                // T2: a free re-price of that offer (no Send on its card)
}

// The GM's propose_price, checked lightly: his own moves in the grammar's shape, pricings left, none running.
// G2: propose_trade (trade = true) the same way, the trade's shape (normTrade) in place of the moves'.
async function proposal(env, m, input, snap, trade = false) {
  let moves;
  try { moves = trade ? normTrade(managers(env), m, input?.trade) : normMoves(managers(env), m, input?.moves); } catch (e) {
    if (e instanceof MovesRefused || e instanceof TradeShapeRefused) throw new ToolError(`Not proposed: ${e.message}.`);
    throw e;
  }
  if (typeof input?.why !== "string" || !input.why.trim()) throw new ToolError("Not proposed: say why it needs pricing (why).");
  if (!env.GITHUB_DISPATCH_TOKEN) throw new ToolError("Not proposed: pricing isn't set up yet. Say so, and reason only from the numbers you have.");
  const c = await pricingCounter(env, m);
  if (c.left <= 0) {
    throw new ToolError(`Not proposed: he has used today's ${c.cap} pricings (they reset at midnight Pacific). Tell him so, `
      + "and reason only from the numbers you have, labelled as reasoning.");
  }
  const rn = await runsOf(env, m);                          // D2
  if (rn.left <= 0) {
    throw new ToolError(`Not proposed: he has started today's ${rn.cap} engine runs (more after midnight Pacific). Tell him so, `
      + "and reason only from the numbers you have, labelled as reasoning.");
  }
  const run = await env.DB.prepare(`SELECT id FROM price_jobs WHERE manager = ? AND state IN ${LIVE}`).bind(m).first();
  if (run) throw new ToolError("Not proposed: a pricing is already running for him; its numbers land in this chat soon.");
  return { pid: newChatId(), moves, when: trade ? "" : whenLabel(snap, moves), left: c.left, cap: c.cap,
    ...(trade ? { trade: true } : {}),
    why: input.why.replace(/[\u0000-\u001f\u007f]/g, " ").trim().slice(0, WHY_CHARS) };
}

async function handlePrice(env, body, ip) {
  const m = await authenticate(env, body, ip);
  let moves;
  if (body.kind !== undefined && body.kind !== null && body.kind !== "moves" && body.kind !== "trade") {
    throw new HttpError(400, "kind is moves or trade");
  }
  try { moves = body.kind === "trade" ? normTrade(managers(env), m, body.moves) : normMoves(managers(env), m, body.moves); } catch (e) {
    if (e instanceof MovesRefused || e instanceof TradeShapeRefused) throw new HttpError(400, e.message);
    throw e;
  }
  const chatId = chatIdOf(body.chat_id);
  const pid = body.pid === undefined || body.pid === null ? null : jobIdOf(body.pid);
  await sweep(env);
  if (!env.GITHUB_DISPATCH_TOKEN) throw new HttpError(503, "pricing isn't set up yet: ask Nick");
  await needRun(env, m);
  const day = leagueDay(), cap = intVar(env.DAILY_PRICINGS, 3), now = nowSec(), id = newChatId();
  try {
    await env.DB.prepare("INSERT INTO price_jobs (id, manager, chat_id, pid, moves, state, created, day, counted) "
      + "VALUES (?, ?, ?, ?, ?, 'pending', ?, ?, 0)").bind(id, m, chatId, pid, moves, now, day).run();
  } catch (e) {
    if (/UNIQUE|constraint/i.test(String(e?.message))) throw new HttpError(409, "a pricing is already running: its numbers land here soon");
    throw e;
  }
  // Counted while under the cap, in one statement (as the messages are). Given back below if GitHub
  // doesn't accept the dispatch, so a pricing counts only once it's accepted.
  const ok = cap > 0 && await env.DB.prepare(
    "INSERT INTO usage (manager, day, pricings) VALUES (?, ?, 1) ON CONFLICT(manager, day) DO UPDATE SET "
    + "pricings = pricings + 1 WHERE usage.pricings < ? RETURNING pricings").bind(m, day, cap).first();
  if (!ok) {
    await env.DB.prepare("DELETE FROM price_jobs WHERE id = ?").bind(id).run();
    throw new HttpError(429, cap > 0 ? `you've used today's ${cap} pricings: they reset at midnight Pacific`
      : "pricings are switched off right now: ask Nick");
  }
  // counted: which of his day's pricings this is (1, 2, 3), for its card; 0 = not counted
  await env.DB.prepare("UPDATE price_jobs SET counted = ? WHERE id = ?").bind(Number(ok.pricings), id).run();
  await countRun(env, m);                                 // D2: a refusal gives the pricing back, never the run
  const d = dispatchRequest(env, id);
  let r = null;
  try { r = await fetch(d.url, d.init); } catch { r = null; }
  if (!r || (r.status !== 204 && r.status !== 200)) {
    await settle(env, id, "failed", null, true);          // given back; the answer below is its delivery
    if (rateLimited(r)) throw new HttpError(503, "GitHub is busy right now: try again in a few minutes. It didn't use one of your pricings");
    throw new HttpError(502, `the pricing couldn't start (${r ? `GitHub answered ${r.status}` : "GitHub didn't answer"}). `
      + "It didn't use one of your pricings");
  }
  const row = await env.DB.prepare("SELECT * FROM price_jobs WHERE id = ?").bind(id).first();
  return { job: jobView(row), pricings: await pricingCounter(env, m, day) };
}

async function handlePriceStatus(env, body, ip) {
  const m = await authenticate(env, body, ip);
  await sweep(env);
  // T2: an offer's Accept re-check is never a pricing on his page; a free re-price says which offer it is
  const r = await env.DB.prepare("SELECT id, chat_id, pid, moves, state, created, finished, result, counted, day, "
    + "(SELECT o.id FROM offers o WHERE o.reprice_job = price_jobs.id) AS offer FROM price_jobs "
    + "WHERE manager = ? AND delivered IS NULL AND NOT EXISTS (SELECT 1 FROM offers o WHERE o.check_job = price_jobs.id) "
    + "ORDER BY created, id").bind(m).all();
  return { jobs: (r.results || []).map(jobView), pricings: await pricingCounter(env, m) };
}

async function handlePriceAck(env, body, ip) {
  const m = await authenticate(env, body, ip);
  const id = jobIdOf(body.job);
  // T2: while trades are live, his own priced trade keeps its text and result past the ack (the sweep's 24 hours at
  // most, or until he sends it: /offer_send copies them into the offer and deletes them here), so "Send to <B>" works
  const keep = tradesLive(env, m) && !!(await env.DB.prepare("SELECT 1 AS x FROM price_jobs j WHERE id = ? AND manager = ? "
    + "AND state = 'done' AND NOT EXISTS (SELECT 1 FROM offers o WHERE o.reprice_job = j.id OR o.check_job = j.id)")
    .bind(id, m).first()) && isTrade((await env.DB.prepare("SELECT moves FROM price_jobs WHERE id = ?").bind(id).first())?.moves);
  const r = keep
    ? await env.DB.prepare(`UPDATE price_jobs SET delivered = ? WHERE id = ? AND manager = ? AND state NOT IN ${LIVE} RETURNING id`)
      .bind(nowSec(), id, m).first()
    : await env.DB.prepare("UPDATE price_jobs SET delivered = ?, moves = NULL, result = NULL, pid = NULL, "
      + `chat_id = NULL WHERE id = ? AND manager = ? AND state NOT IN ${LIVE} RETURNING id`).bind(nowSec(), id, m).first();
  return { acked: !!r };
}

// The runner: the job's manager and moves, by its id (the upload token). Marks it running.
async function handlePriceJob(request, env, id) {
  await uploadAuth(request, env);
  jobIdOf(id);
  const row = await env.DB.prepare("SELECT id, manager, moves, state, created FROM price_jobs WHERE id = ?").bind(id).first();
  if (!row) throw new HttpError(404, "no such job");
  if (row.state === "pending" || row.state === "running") {
    if (row.created < nowSec() - timeoutFor(row.moves)) {
      await settle(env, id, "failed");
      throw new HttpError(409, "the job timed out");
    }
  } else throw new HttpError(409, `the job is ${row.state}`);
  await env.DB.prepare("UPDATE price_jobs SET state = 'running', fetched = COALESCE(fetched, ?) WHERE id = ? AND state IN "
    + LIVE).bind(nowSec(), id).run();
  // G2: the kind, from the job's own text (a trade's head): the runner prices a trade with gm_trade
  // T2: an offer's Accept re-check: the trade's rules only (gm_issue.check_trade_job), the accepting manager's
  const accept = !!(await env.DB.prepare("SELECT 1 AS x FROM offers WHERE check_job = ?").bind(id).first());
  return { id: row.id, manager: row.manager, moves: row.moves,
    kind: accept ? "trade_check" : isTrade(row.moves) ? "trade" : "moves" };
}

// The runner's result: answered -> done; refused -> refused (given back); error -> failed (given back).
// Unknown, finished, failed or timed-out jobs are refused: a late result is dropped.
async function handlePriceResult(request, env) {
  await uploadAuth(request, env);
  const b = await readJson(request, LIMITS.resultBytes);
  const id = jobIdOf(b.job);
  const verdict = b.verdict;
  if (!["answered", "refused", "error"].includes(verdict)) throw new HttpError(400, "verdict is answered, refused or error");
  if (typeof b.summary !== "string" || b.summary.length > LIMITS.summaryChars) throw new HttpError(400, "bad summary");
  if (b.result !== undefined && b.result !== null && (typeof b.result !== "object" || Array.isArray(b.result))) {
    throw new HttpError(400, "bad result");
  }
  const run = typeof b.run === "string" ? b.run.slice(0, 120) : null;
  const row = await env.DB.prepare("SELECT state, created, moves FROM price_jobs WHERE id = ?").bind(id).first();
  if (!row) throw new HttpError(404, "no such job");
  if (row.state !== "pending" && row.state !== "running") throw new HttpError(409, `the job is ${row.state}: dropped`);
  if (row.created < nowSec() - timeoutFor(row.moves)) {
    await settle(env, id, "failed");
    throw new HttpError(409, "too late: the job timed out (given back)");
  }
  const state = verdict === "answered" ? "done" : verdict === "refused" ? "refused" : "failed";
  const text = state === "failed" ? null : JSON.stringify({ verdict, summary: b.summary,
    result: verdict === "answered" ? (b.result || null) : null, run, priced_at: new Date().toISOString() });
  if (!(await settle(env, id, state, text))) throw new HttpError(409, "the job isn't running: dropped");
  return { stored: state };
}

// The GM's read: the automatic turn, from the stored result, once per job.
async function priceReadMessage(env, m, jobId) {
  const id = jobIdOf(jobId);
  const job = await env.DB.prepare("SELECT moves, result FROM price_jobs WHERE id = ? AND manager = ? AND state IN "
    + "('done', 'refused') AND result IS NOT NULL AND delivered IS NULL").bind(id, m).first();
  if (!job) throw new HttpError(404, "that pricing isn't waiting to be read");
  const claimed = await env.DB.prepare("UPDATE price_jobs SET read_at = ? WHERE id = ? AND read_at IS NULL RETURNING id")
    .bind(nowSec(), id).first();
  if (!claimed) throw new HttpError(409, "the GM already read that pricing");
  let res = null;
  try { res = JSON.parse(job.result); } catch { throw new HttpError(500, "the stored result is unreadable"); }
  return readMessage(job.moves || "", res);
}


// ---------------------------------------------------------------- moves through the GM (GM4)

// MOVES_LIVE: "true" (rule 17 announced: every manager), "false" (nobody), or a comma list of managers for a
// test before the announcement (Nick: `npx wrangler deploy --var MOVES_LIVE:Nick`; the next plain deploy puts
// wrangler.toml's value back).
export function movesLive(env, m = null) {
  const v = String(env.MOVES_LIVE || "").trim();
  if (v.toLowerCase() === "true") return true;
  if (!v || v.toLowerCase() === "false" || !m) return false;
  return v.split(",").map((x) => x.trim()).includes(m);
}

function needLive(env, m) {
  if (!movesLive(env, m)) throw new HttpError(403, "moves through the GM aren't live yet: post it in the group chat as usual");
}

const RECEIPTS = "('confirmed', 'applied', 'needs_nick')";
const okDispatch = (r) => !!r && (r.status === 204 || r.status === 200);

async function ghFetch(d) {
  try { return await fetch(d.url, d.init); } catch { return null; }
}

// His move as the page shows it (his own only; the check's line, never its JSON).
export function moveView(r) {
  const c = checkOf(r);
  return { id: r.id, chat_id: r.chat_id || null, kind: r.kind, text: r.text, state: r.state, created: r.created,
    expires: r.valid_until || null, code: r.code || null, confirmed_at: r.confirmed_at || null,
    confirmed_ms: r.confirmed_ms || null, issue: r.issue || null, reason: r.reason || null,
    when: typeof c.when === "string" ? c.when : null, body: typeof c.body === "string" ? c.body : null,
    warnings: Array.isArray(c.warnings) ? c.warnings.slice(0, 3).map(String) : [],
    ...(r.kind === "status" ? { status: typeof c.status === "string" ? c.status : null,
      line: typeof c.line === "string" ? c.line : "" } : {}) };     // V5: the card's status and what it changes
}

async function dispatchMove(env, id) {
  const r = await ghFetch(moveDispatch(env, id));
  const ok = okDispatch(r);
  await env.DB.prepare("UPDATE moves SET dispatch_tries = dispatch_tries + 1, dispatched = ?, dispatch_ok = ? WHERE id = ?")
    .bind(nowSec(), ok ? 1 : 0, id).run();
  return ok;
}

// Checks with no result in 5 minutes fail ("Check again"); Confirm cards past their time expire; a receipt whose
// apply never started (GitHub down) is dispatched again a minute on, and one with no callback 45 minutes on (a run
// GitHub dropped from the queue) once more: the apply is idempotent (the ledger's "gm" code).
async function moveSweep(env) {
  const now = nowSec();
  await env.DB.batch([
    env.DB.prepare("UPDATE moves SET state = 'failed', finished = ?, reason = ? WHERE state = 'checking' AND created < ?")
      .bind(now, "The check didn't come back.", now - CHECK_TIMEOUT_S),
    env.DB.prepare("UPDATE moves SET state = 'expired', finished = ?, reason = COALESCE(reason, ?) WHERE state = 'checked' AND valid_until < ?")
      .bind(now, "This check has expired.", now),
    // D6: a card that never became a receipt keeps its words only while his page can show it
    env.DB.prepare("UPDATE moves SET text = '', check_json = NULL, reason = NULL WHERE code IS NULL AND kind != 'injury' "
      + "AND state IN ('refused', 'failed', 'expired', 'cancelled') AND finished < ? AND text != ''").bind(now - CLOSED_DAYS * 86400),
  ]);
  if (!env.GITHUB_DISPATCH_TOKEN) return;
  const due = await env.DB.prepare("SELECT id FROM moves WHERE state = 'confirmed' AND dispatch_tries < ? AND "
    + "((dispatch_ok = 0 AND COALESCE(dispatched, 0) < ?) OR (dispatch_ok = 1 AND dispatched < ?)) ORDER BY confirmed_ms LIMIT 3")
    .bind(MAX_DISPATCHES, now - 60, now - REDISPATCH_S).all();
  for (const r of due.results || []) await dispatchMove(env, r.id);
}

// The receipts every GM sees (binding, rule 17): confirmed or needing Nick in the last week, and applied ones until a
// snapshot carries them (a move: the snapshot's ledger has its entry id; a block, or a move Nick ruled in and entered
// himself: a snapshot built after it). One Nick ruled out is no receipt any more: nobody's list, nobody's conflict (D1).
export async function pendingReceipts(env, snap) {
  const rows = (await env.DB.prepare(`SELECT * FROM moves WHERE state IN ${RECEIPTS} AND kind NOT IN ('journal', 'queue', 'injury', 'status') AND confirmed_ms > ? `
    + "ORDER BY confirmed_ms")
    .bind(Date.now() - LIST_DAYS * 86400e3).all()).results || [];
  const last = Number(snap?.ledger?.last_entry);
  const built = Date.parse(snap?.built_at || "") || 0;
  return rows.filter((r) => {
    if (r.state !== "applied") return true;
    if (r.kind === "block" || !Number.isInteger(r.applied_entry_id)) return !(built && r.applied_at && built > r.applied_at * 1000);
    return !(Number.isFinite(last) && r.applied_entry_id <= last);
  });
}

// On the spot (12-01 design s.10.3): another manager's receipt already claims a player this move adds, by the exact
// name (the engine's check refuses every other spelling a minute later, in the ledger's words).
async function reservedHit(env, m, text, snap) {
  const adds = addsOf(text).map(fold);
  if (!adds.length) return null;
  for (const r of await pendingReceipts(env, snap)) {
    if (r.kind !== "move" || r.manager === m) continue;
    for (const p of checkOf(r).adds || []) if (adds.includes(fold(p))) return claimedText(r, p);
  }
  return null;
}

async function startCheck(env, m, chatId, norm, snap) {
  if (!env.GITHUB_DISPATCH_TOKEN) throw new HttpError(503, "moves aren't set up yet: ask Nick");
  await needRun(env, m);                                    // D2
  await moveSweep(env);
  const hit = await reservedHit(env, m, norm.text, snap);
  if (hit) throw new HttpError(409, hit);
  const id = newChatId();
  try {
    await env.DB.prepare("INSERT INTO moves (id, manager, chat_id, kind, text, state, created) VALUES (?, ?, ?, ?, ?, 'checking', ?)")
      .bind(id, m, chatId, norm.kind, norm.text, nowSec()).run();
  } catch (e) {
    if (/UNIQUE|constraint/i.test(String(e?.message))) throw new HttpError(409, "a check is already running for you: its card lands here soon");
    throw e;
  }
  await countRun(env, m);
  const r = await ghFetch(checkDispatch(env, id));
  if (!okDispatch(r)) {
    await env.DB.prepare("UPDATE moves SET state = 'failed', finished = ?, reason = ? WHERE id = ?")
      .bind(nowSec(), "The check couldn't start.", id).run();
    if (rateLimited(r)) throw new HttpError(503, "GitHub is busy right now: try again in a few minutes");
    throw new HttpError(502, `the check couldn't start (${r ? `GitHub answered ${r.status}` : "GitHub didn't answer"})`);
  }
  return env.DB.prepare("SELECT * FROM moves WHERE id = ?").bind(id).first();
}

// The GM's propose_move: his own move in the grammar's shape; everything else is the engine's.
async function moveProposal(env, m, input, chatId, snap) {
  let norm;
  try { norm = normMove(managers(env), m, input?.move); } catch (e) {
    if (e instanceof MoveRefused) throw new ToolError(`Not proposed: ${e.message}.`);
    throw e;
  }
  if (typeof input?.why !== "string" || !input.why.trim() || input.why.length > MOVE_WHY_CHARS * 4) {
    throw new ToolError("Not proposed: say in a sentence what he asked for (why).");
  }
  try { return await startCheck(env, m, chatId, norm, snap); } catch (e) {
    if (e instanceof HttpError) throw new ToolError(`Not proposed: ${e.message}.`);
    throw e;
  }
}

// G3c: the commissioner's propose_queue: the shape only (normQueue); the engine checks everything else.
async function queueProposal(env, m, input, chatId, snap) {
  let norm;
  try { norm = normQueue(commissioner(env), m, input?.move); } catch (e) {
    if (e instanceof QueueRefused) throw new ToolError(`Not proposed: ${e.message}.`);
    throw e;
  }
  if (typeof input?.why !== "string" || !input.why.trim() || input.why.length > MOVE_WHY_CHARS * 4) {
    throw new ToolError("Not proposed: say in a sentence what he asked for (why).");
  }
  try { return await startCheck(env, m, chatId, norm, snap); } catch (e) {
    if (e instanceof HttpError) throw new ToolError(`Not proposed: ${e.message}.`);
    throw e;
  }
}

// G3c: moves are off, but the commissioner's queue is live whatever MOVES_LIVE says.
const queueLive = (env, m, row) => !!row && row.kind === "queue" && !!commissioner(env) && m === commissioner(env);

// A receipt confirmed since this check that touches the same player, or the same manager's moves (or block), and
// that the check didn't see: his card can't stand (the oldest such receipt, with the player they share).
const CONFLICT = `o.id != ?1 AND o.kind = ?2 AND o.state IN ${RECEIPTS} AND o.confirmed_ms > ?3 `
  + "AND o.code NOT IN (SELECT value FROM json_each(?4)) AND (o.manager = ?5 OR EXISTS (SELECT 1 FROM move_players a "
  + "JOIN move_players b ON a.player = b.player WHERE a.move_id = o.id AND b.move_id = ?1))";

async function conflictOf(env, row) {
  return env.DB.prepare("SELECT o.*, (SELECT a.player FROM move_players a JOIN move_players b ON a.player = b.player "
    + `WHERE a.move_id = o.id AND b.move_id = ?1 LIMIT 1) AS shared FROM moves o WHERE ${CONFLICT} ORDER BY o.confirmed_ms LIMIT 1`)
    .bind(row.id, row.kind, Date.now() - PENDING_DAYS * 86400e3, row.pending_codes || "[]", row.manager).first();
}

function conflictText(c, m) {
  return c.manager !== m && c.shared ? `${claimedText(c, c.shared)}: check again`
    : `your move GM #${c.code}, confirmed since this check, changes it: check again`;
}

async function expireMove(env, id, why) {
  await env.DB.prepare("UPDATE moves SET state = 'expired', finished = ?, reason = ? WHERE id = ? AND state = 'checked'")
    .bind(nowSec(), why, id).run();
}

function stateText(r) {
  return { checking: "it's still being checked", refused: "the engine refused it", failed: "its check didn't come back: check again",
    expired: `this check has expired${r.reason ? ` (${r.reason})` : ""}: check again`, cancelled: "you cancelled it",
    confirmed: `it's already confirmed (GM #${r.code})`, applied: `it's already confirmed (GM #${r.code})`,
    needs_nick: `it's already confirmed (GM #${r.code})`, ruled_out: `Nick ruled that it doesn't count (GM #${r.code})` }[r.state] || `it is ${r.state}`;
}

async function handleMoveStatus(env, body, ip) {
  const m = await authenticate(env, body, ip);
  const live = movesLive(env, m);
  const comm = commissioner(env);
  await moveSweep(env);                         // V5: every manager's status cards are live whatever MOVES_LIVE says
  // D1: one the ledger refused stays until Nick rules, and how he ruled stays as long as any other ending
  const since = nowSec() - CLOSED_DAYS * 86400;
  let rows = (await env.DB.prepare("SELECT * FROM moves WHERE manager = ? AND kind != 'injury' AND (created > ? OR state IN "
    + "('checking', 'checked', 'confirmed') OR (kind IN ('move', 'block') AND (state = 'needs_nick' OR (state IN ('applied', 'ruled_out') "
    + "AND MAX(COALESCE(finished, 0), COALESCE(applied_at, 0)) > ?)))) ORDER BY created, id LIMIT 60").bind(m, since, since).all()).results || [];
  if (!live) rows = rows.filter((r) => r.kind === "status" || (comm && m === comm && (r.kind === "journal" || r.kind === "queue")));   // GM5, G3c
  for (const r of rows) {
    if (r.state !== "checked" || r.kind === "journal" || r.kind === "status") continue;
    const c = await conflictOf(env, r);                   // his card expires as soon as a receipt makes it stale
    if (c) { r.reason = conflictText(c, m); await expireMove(env, r.id, r.reason); r.state = "expired"; }
  }
  const drafts = comm && m === comm ? (await draftRows(env, m)).map((r) => draftView(r, checkOf(r))) : undefined;   // ID1
  const plans = rowsFor(await storedRecheck(env), m);                          // GM6: his own, whatever MOVES_LIVE says
  const rulings = comm && m === comm ? await rulingRows(env) : [];             // D1: the moves waiting for his ruling
  return { live, moves: rows.map(moveView), ...(plans.length ? { plans } : {}), ...(drafts ? { drafts } : {}),
    ...(rulings.length ? { rulings } : {}) };
}

// D1: every move the ledger refused at the apply, for the commissioner's page: whose, the move, why, and when it was made.
async function rulingRows(env) {
  return ((await env.DB.prepare("SELECT * FROM moves WHERE state = 'needs_nick' AND kind IN ('move', 'block') ORDER BY confirmed_ms LIMIT 20")
    .all()).results || []).map((r) => ({ id: r.id, manager: r.manager, kind: r.kind, text: r.text, code: r.code,
    confirmed_ms: r.confirmed_ms, reason: r.reason || null }));
}

// D1: the commissioner's ruling. "stands": he has put it in the ledger himself (his phone entry, or ledger.py add --at): it
// reads as applied, and leaves the pending lists with the next snapshot. "out": it doesn't count: the player is free for
// everyone at once, and the manager's card says so. Only a move that is waiting for him, once.
async function handleMoveRule(env, body, ip) {
  const m = await authenticate(env, body, ip);
  const comm = commissioner(env);
  if (!comm || m !== comm) throw new HttpError(403, "only the commissioner rules on a move");
  const id = jobIdOf(body.move);
  if (body.ruling !== "stands" && body.ruling !== "out") throw new HttpError(400, "a ruling is stands or out");
  const now = nowSec();
  const r = body.ruling === "stands"
    ? await env.DB.prepare("UPDATE moves SET state = 'applied', applied_at = ?, reason = NULL WHERE id = ? AND state = 'needs_nick' "
      + "AND kind IN ('move', 'block') RETURNING id").bind(now, id).first()
    : await env.DB.prepare("UPDATE moves SET state = 'ruled_out', finished = ? WHERE id = ? AND state = 'needs_nick' "
      + "AND kind IN ('move', 'block') RETURNING id").bind(now, id).first();
  if (!r) throw new HttpError(409, "that move isn't waiting for a ruling");
  return { ruled: body.ruling, rulings: await rulingRows(env) };
}

async function handleMoveConfirm(env, body, ip) {
  const m = await authenticate(env, body, ip);
  const comm = commissioner(env);
  if (!(comm && m === comm)) needLive(env, m);                       // G3c: his queue is live whatever MOVES_LIVE says
  const id = jobIdOf(body.move);
  await moveSweep(env);
  const row = await env.DB.prepare("SELECT * FROM moves WHERE id = ? AND manager = ? AND kind NOT IN ('journal', 'injury', 'status')").bind(id, m).first();
  if (!queueLive(env, m, row)) needLive(env, m);
  if (!row) throw new HttpError(404, "no such move");
  if (row.state !== "checked") throw new HttpError(409, stateText(row));
  const c = await conflictOf(env, row);
  if (c) {
    const why = conflictText(c, m);
    await expireMove(env, id, why);
    throw new HttpError(409, why);
  }
  // One statement: confirmed only while still checked, in time, and no conflicting receipt (two taps at once,
  // or two managers at once: the second finds the first's receipt). The code is unique; a clash draws another.
  const ms = Date.now();
  let got = null;
  for (let i = 0; i < 8 && !got; i++) {
    try {
      got = await env.DB.prepare("UPDATE moves SET state = 'confirmed', code = ?6, confirmed_ms = ?7, confirmed_at = ?8, "
        + `dispatch_tries = 0, dispatch_ok = 0 WHERE id = ?1 AND manager = ?5 AND state = 'checked' AND valid_until >= ?9 `
        + `AND NOT EXISTS (SELECT 1 FROM moves o WHERE ${CONFLICT}) RETURNING *`)
        .bind(id, row.kind, ms - PENDING_DAYS * 86400e3, row.pending_codes || "[]", m, newCode(), ms,
          new Date(ms).toISOString(), nowSec()).first();
      if (!got) break;
    } catch (e) {
      if (!/UNIQUE|constraint/i.test(String(e?.message))) throw e;
    }
  }
  if (!got) {
    const now = await env.DB.prepare("SELECT * FROM moves WHERE id = ?").bind(id).first();
    const c2 = now?.state === "checked" ? await conflictOf(env, now) : null;
    if (c2) { const why = conflictText(c2, m); await expireMove(env, id, why); throw new HttpError(409, why); }
    if (now?.state === "checked") { await expireMove(env, id, "This check has expired."); throw new HttpError(409, "this check has expired: check again"); }
    throw new HttpError(409, stateText(now || row));
  }
  // the player is reserved now (every GM's context, every check); the apply starts (the sweep retries a refusal)
  if (env.GITHUB_DISPATCH_TOKEN) { await countRun(env, m); await dispatchMove(env, id); }
  return { move: moveView(await env.DB.prepare("SELECT * FROM moves WHERE id = ?").bind(id).first()) };
}

async function handleMoveCancel(env, body, ip) {
  const m = await authenticate(env, body, ip);
  const id = jobIdOf(body.move);
  const r = await env.DB.prepare("UPDATE moves SET state = 'cancelled', finished = ? WHERE id = ? AND manager = ? "
    + "AND state IN ('checking', 'checked') RETURNING *").bind(nowSec(), id, m).first();
  if (!r) {
    const row = await env.DB.prepare("SELECT * FROM moves WHERE id = ? AND manager = ?").bind(id, m).first();
    if (!row) throw new HttpError(404, "no such move");
    throw new HttpError(409, stateText(row));
  }
  return { move: moveView(r) };
}

async function handleMoveCheck(env, body, ip) {
  const m = await authenticate(env, body, ip);
  const comm = commissioner(env);
  if (!(comm && m === comm)) needLive(env, m);                       // G3c: his queue is live whatever MOVES_LIVE says
  const id = jobIdOf(body.move);
  const old = await env.DB.prepare("SELECT * FROM moves WHERE id = ? AND manager = ?").bind(id, m).first();
  if (!queueLive(env, m, old)) needLive(env, m);
  if (!old || old.kind === "journal" || old.kind === "injury" || old.kind === "status") throw new HttpError(404, "no such move");
  if (!["expired", "failed"].includes(old.state)) throw new HttpError(409, stateText(old));
  if (!old.text) throw new HttpError(409, "that one is too old to check again: ask your GM for the move");   // D6
  let snap = null;
  try { snap = JSON.parse((await env.KV.get("snapshot")) || "null"); } catch { /* the engine still checks */ }
  const row = await startCheck(env, m, chatIdOf(body.chat_id) ?? old.chat_id, { kind: old.kind, text: old.text }, snap);
  return { move: moveView(row) };
}

// The runner: a check (the move and the pending receipts it must respect) or a receipt to apply, by its id.
async function handleMoveJob(request, env, id) {
  await uploadAuth(request, env);
  jobIdOf(id);
  const row = await env.DB.prepare("SELECT * FROM moves WHERE id = ?").bind(id).first();
  if (!row) throw new HttpError(404, "no such move");
  if (row.state === "checking") {
    if (row.created < nowSec() - CHECK_TIMEOUT_S) {
      await env.DB.prepare("UPDATE moves SET state = 'failed', finished = ?, reason = ? WHERE id = ? AND state = 'checking'")
        .bind(nowSec(), "The check didn't come back.", id).run();
      throw new HttpError(409, "the check timed out");
    }
    const pend = (await env.DB.prepare(`SELECT id, code, manager, kind, text, confirmed_at FROM moves WHERE state IN ${RECEIPTS} `
      + "AND kind IN ('move', 'queue') AND confirmed_ms > ? ORDER BY confirmed_ms LIMIT 200").bind(Date.now() - PENDING_DAYS * 86400e3).all()).results || [];
    // the receipts this check saw: any other one confirmed later makes its card stale (conflictOf)
    await env.DB.prepare("UPDATE moves SET fetched = COALESCE(fetched, ?), pending_codes = ? WHERE id = ? AND state = 'checking'")
      .bind(nowSec(), JSON.stringify(pend.map((x) => x.code)), id).run();
    return { purpose: "check", id: row.id, manager: row.manager, kind: row.kind, text: row.text, pending: pend };
  }
  if (RECEIPT_STATES.includes(row.state)) {
    return { purpose: "apply", id: row.id, code: row.code, manager: row.manager, kind: row.kind, text: row.text,
      confirmed_at: row.confirmed_at, state: row.state, post_body: checkOf(row).post_body || null, ...injuryRef(row) };
  }
  throw new HttpError(409, `the move is ${row.state}`);
}

const KEEP = ["kind", "manager", "text", "body", "what", "when", "post_body", "joins", "claim_week", "window_week", "adds",
  "adds_left", "il_slot", "players", "warnings", "checks", "pending_seen", "pending_skipped", "checked_at", "valid_until"];

// The check's result: ok -> checked (the Confirm card), refused -> refused (the ledger's words), error -> failed.
async function handleMoveChecked(request, env) {
  await uploadAuth(request, env);
  const b = await readJson(request, LIMITS.moveResultBytes);
  const id = jobIdOf(b.job);
  if (!["ok", "refused", "error"].includes(b.verdict)) throw new HttpError(400, "verdict is ok, refused or error");
  const res = b.result;
  if (!res || typeof res !== "object" || Array.isArray(res)) throw new HttpError(400, "bad result");
  const row = await env.DB.prepare("SELECT * FROM moves WHERE id = ?").bind(id).first();
  if (!row) throw new HttpError(404, "no such move");
  if (row.state !== "checking") throw new HttpError(409, `the move is ${row.state}: dropped`);
  const now = nowSec();
  if (row.created < now - CHECK_TIMEOUT_S) {
    await env.DB.prepare("UPDATE moves SET state = 'failed', finished = ?, reason = ? WHERE id = ? AND state = 'checking'")
      .bind(now, "The check didn't come back.", id).run();
    throw new HttpError(409, "too late: the check timed out");
  }
  if (b.verdict !== "ok") {
    const why = b.verdict === "refused" ? String(res.reason || "The engine refused it.").slice(0, 600) : "The check failed in the engine.";
    await env.DB.prepare("UPDATE moves SET state = ?, finished = ?, reason = ? WHERE id = ? AND state = 'checking'")
      .bind(b.verdict === "refused" ? "refused" : "failed", now, why, id).run();
    return { stored: b.verdict === "refused" ? "refused" : "failed" };
  }
  // the engine's text is his own team's (the same rule the apply enforces), and its kind is the proposal's
  const head = row.kind === "block" ? `Block: ${row.manager} ` : row.kind === "queue" ? `${row.manager} queue` : `${row.manager} move: `;
  if (res.kind !== row.kind || res.manager !== row.manager || typeof res.text !== "string" || !res.text.startsWith(head)
    || res.text.length > 400 || /[\u0000-\u001f]/.test(res.text)) throw new HttpError(400, "the result isn't this move's");
  const players = Array.isArray(res.players) ? res.players : [];
  if (players.length > 30 || players.some((p) => typeof p !== "string" || !p || p.length > 80)) throw new HttpError(400, "bad players");
  const until = Math.floor(Date.parse(String(res.valid_until || "")) / 1000);
  if (!Number.isFinite(until)) throw new HttpError(400, "bad valid_until");
  const keep = {};
  for (const k of KEEP) if (res[k] !== undefined) keep[k] = res[k];
  const text = JSON.stringify(keep);
  if (text.length > LIMITS.checkChars) throw new HttpError(413, "the check's result is too large");
  const stmts = [env.DB.prepare("UPDATE moves SET state = 'checked', text = ?, check_json = ?, checked_at = ?, valid_until = ? "
    + "WHERE id = ? AND state = 'checking'").bind(res.text, text, now, Math.min(until, now + VALID_S), id)];
  for (const p of new Set(players)) stmts.push(env.DB.prepare("INSERT OR IGNORE INTO move_players (move_id, player) VALUES (?, ?)").bind(id, p));
  await env.DB.batch(stmts);
  return { stored: "checked" };
}

// The catch-up: every confirmed receipt not yet applied, oldest first (any run's apply step takes them all).
async function handleMoveReceipts(request, env) {
  await uploadAuth(request, env);
  const r = (await env.DB.prepare("SELECT id, code, manager, kind, text, confirmed_at, check_json FROM moves WHERE state = 'confirmed' "
    + "ORDER BY confirmed_ms LIMIT 50").all()).results || [];
  return { receipts: r.map((x) => ({ id: x.id, code: x.code, manager: x.manager, kind: x.kind, text: x.text,
    confirmed_at: x.confirmed_at, post_body: checkOf(x).post_body || null, ...injuryRef(x) })) };
}

// The apply's callback: applied (the ledger entry, Nick's issue) or needs Nick (the ledger refused it: a race
// outside the GM; Nick rules). Applied is final.
async function handleMoveApplied(request, env) {
  await uploadAuth(request, env);
  const b = await readJson(request, LIMITS.bodyBytes);
  const id = jobIdOf(b.move);
  if (!["applied", "needs_nick", "refused"].includes(b.verdict)) throw new HttpError(400, "verdict is applied, needs_nick or refused");
  const intOrNull = (v, what) => {
    if (v === undefined || v === null) return null;
    if (!Number.isInteger(v) || v < 1) throw new HttpError(400, `bad ${what}`);
    return v;
  };
  const entry = intOrNull(b.entry_id, "entry_id"), issue = intOrNull(b.issue, "issue");
  const row = await env.DB.prepare("SELECT state, kind FROM moves WHERE id = ?").bind(id).first();
  if (!row) throw new HttpError(404, "no such move");
  const journal = row.kind === "journal";
  const refusable = journal || row.kind === "queue" || row.kind === "injury";      // G3c: a queued move; ID1: a draft
  if (b.verdict === "refused" && !refusable) throw new HttpError(400, "only a journal entry, a queued move or a drafted injury entry is refused at the apply");
  if (refusable && row.state === "refused") return { stored: "refused" };        // GM5: final, like applied
  if (!RECEIPT_STATES.includes(row.state)) throw new HttpError(409, `the move is ${row.state}`);
  if (b.verdict === "applied") {
    // GM5: a journal line's text goes once it's in the file (the file has it; his encrypted chat keeps the card)
    await env.DB.prepare("UPDATE moves SET state = 'applied', applied_entry_id = COALESCE(?, applied_entry_id), "
      + `issue = COALESCE(?, issue), applied_at = COALESCE(applied_at, ?), reason = NULL${journal ? ", text = ''" : ""} WHERE id = ?`)
      .bind(entry, issue, nowSec(), id).run();
    return { stored: "applied" };
  }
  if (b.verdict === "refused") {                          // GM5: gm_journal refused the line: "Not saved: <why>"
    if (row.state === "applied") return { stored: "applied" };
    await env.DB.prepare(`UPDATE moves SET state = 'refused', reason = ?, finished = ?${journal ? ", text = ''" : ""} WHERE id = ?`)
      .bind(String(b.reason || (journal ? "not saved" : "not queued")).slice(0, 600), nowSec(), id).run();
    return { stored: "refused" };
  }
  if (row.state === "applied") {                          // applied is final; only a missing issue number is kept
    await env.DB.prepare("UPDATE moves SET issue = COALESCE(issue, ?) WHERE id = ?").bind(issue, id).run();
    return { stored: "applied" };
  }
  await env.DB.prepare("UPDATE moves SET state = 'needs_nick', reason = ?, issue = COALESCE(?, issue), finished = ? WHERE id = ?")
    .bind(String(b.reason || "not applied").slice(0, 600), issue, nowSec(), id).run();
  return { stored: "needs_nick" };
}

// ---------------------------------------------------------------- the journal (GM5)

// The GM's propose_journal: the line's shape only (the engine's gm_journal.parse is the rule, at the apply). A row of
// kind "journal" waits for his Save (state "checked": there is no check job).
async function journalProposal(env, m, input, chatId) {
  let text;
  try { text = normJournal(input?.line); } catch (e) {
    if (e instanceof JournalRefused) throw new ToolError(`Not proposed: ${e.message}.`);
    throw e;
  }
  if (!env.GITHUB_DISPATCH_TOKEN) throw new ToolError("Not proposed: saving to the journal isn't set up yet (ask Nick).");
  const id = newChatId(), now = nowSec();
  await env.DB.prepare("INSERT INTO moves (id, manager, chat_id, kind, text, state, created, checked_at, valid_until) "
    + "VALUES (?, ?, ?, 'journal', ?, 'checked', ?, ?, ?)").bind(id, m, chatId, text, now, now, now + JOURNAL_VALID_S).run();
  return env.DB.prepare("SELECT * FROM moves WHERE id = ?").bind(id).first();
}

function journalStateText(r) {
  return { refused: "it wasn't saved", expired: "this card has expired: ask your GM again", cancelled: "you cancelled it",
    confirmed: `it's already saved (GM #${r.code})`, applied: `it's already saved (GM #${r.code})`,
    needs_nick: `it's already saved (GM #${r.code})` }[r.state] || `it is ${r.state}`;
}

// His Save: the receipt (a code and this Worker's time), then the apply, as a GM4 receipt is. The commissioner only.
async function handleJournalSave(env, body, ip) {
  const m = await authenticate(env, body, ip);
  const comm = commissioner(env);
  if (!comm || m !== comm) throw new HttpError(403, "the journal is the commissioner's only");
  if (!env.GITHUB_DISPATCH_TOKEN) throw new HttpError(503, "saving to the journal isn't set up yet");
  const id = jobIdOf(body.move);
  await moveSweep(env);
  const row = await env.DB.prepare("SELECT * FROM moves WHERE id = ? AND manager = ? AND kind = 'journal'").bind(id, m).first();
  if (!row) throw new HttpError(404, "no such journal card");
  if (row.state !== "checked") throw new HttpError(409, journalStateText(row));
  await takeRun(env, m);                                  // D2
  const ms = Date.now();
  let got = null;
  for (let i = 0; i < 8 && !got; i++) {
    try {
      got = await env.DB.prepare("UPDATE moves SET state = 'confirmed', code = ?, confirmed_ms = ?, confirmed_at = ?, "
        + "dispatch_tries = 0, dispatch_ok = 0 WHERE id = ? AND manager = ? AND kind = 'journal' AND state = 'checked' "
        + "AND valid_until >= ? RETURNING *").bind(newCode(), ms, new Date(ms).toISOString(), id, m, nowSec()).first();
      if (!got) break;
    } catch (e) {
      if (!/UNIQUE|constraint/i.test(String(e?.message))) throw e;
    }
  }
  if (!got) {
    const now = await env.DB.prepare("SELECT * FROM moves WHERE id = ?").bind(id).first();
    if (now?.state === "checked") {
      await expireMove(env, id, "This card has expired.");
      throw new HttpError(409, "this card has expired: ask your GM again");
    }
    throw new HttpError(409, journalStateText(now || row));
  }
  await dispatchMove(env, id);                            // the sweep retries a refusal, as for a move
  return { move: moveView(await env.DB.prepare("SELECT * FROM moves WHERE id = ?").bind(id).first()) };
}

// ---------------------------------------------------------------- team status (V5)

// The GM's propose_status: the status word only; the entry text is written HERE from his session (his own team, ever).
// A row of kind "status" waits for his Save (state "checked": modules/team_status is the rule, at the apply).
async function statusProposal(env, m, input, chatId, snap) {
  let key;
  try { key = normStatus(input); } catch (e) {
    if (e instanceof StatusRefused) throw new ToolError(`Not proposed: ${e.message}.`);
    throw e;
  }
  if (!env.GITHUB_DISPATCH_TOKEN) throw new ToolError("Not proposed: setting a team status isn't set up yet (ask Nick).");
  const id = newChatId(), now = nowSec();
  const check = JSON.stringify({ status: key, line: adviceLine(snap, key) });
  await env.DB.prepare("INSERT INTO moves (id, manager, chat_id, kind, text, state, created, checked_at, valid_until, check_json) "
    + "VALUES (?, ?, ?, 'status', ?, 'checked', ?, ?, ?, ?)").bind(id, m, chatId, statusText(m, key), now, now,
    now + STATUS_VALID_S, check).run();
  return env.DB.prepare("SELECT * FROM moves WHERE id = ?").bind(id).first();
}

function statusStateText(r) {
  return { needs_nick: "it wasn't saved", expired: "this card has expired: ask your GM again", cancelled: "you cancelled it",
    confirmed: `it's already saved (GM #${r.code})`, applied: `it's already saved (GM #${r.code})` }[r.state] || `it is ${r.state}`;
}

// His Save: the receipt (a code and this Worker's time), then the apply. Every manager, his own cards only (the row's
// manager is the session's: another manager's card is "no such card").
async function handleStatusSave(env, body, ip) {
  const m = await authenticate(env, body, ip);
  if (!env.GITHUB_DISPATCH_TOKEN) throw new HttpError(503, "setting a team status isn't set up yet");
  const id = jobIdOf(body.move);
  await moveSweep(env);
  const row = await env.DB.prepare("SELECT * FROM moves WHERE id = ? AND manager = ? AND kind = 'status'").bind(id, m).first();
  if (!row) throw new HttpError(404, "no such status card");
  if (row.state !== "checked") throw new HttpError(409, statusStateText(row));
  await takeRun(env, m);                                  // D2
  const ms = Date.now();
  let got = null;
  for (let i = 0; i < 8 && !got; i++) {
    try {
      got = await env.DB.prepare("UPDATE moves SET state = 'confirmed', code = ?, confirmed_ms = ?, confirmed_at = ?, "
        + "dispatch_tries = 0, dispatch_ok = 0 WHERE id = ? AND manager = ? AND kind = 'status' AND state = 'checked' "
        + "AND valid_until >= ? RETURNING *").bind(newCode(), ms, new Date(ms).toISOString(), id, m, nowSec()).first();
      if (!got) break;
    } catch (e) {
      if (!/UNIQUE|constraint/i.test(String(e?.message))) throw e;
    }
  }
  if (!got) {
    const now = await env.DB.prepare("SELECT * FROM moves WHERE id = ?").bind(id).first();
    if (now?.state === "checked") {
      await expireMove(env, id, "This card has expired.");
      throw new HttpError(409, "this card has expired: ask your GM again");
    }
    throw new HttpError(409, statusStateText(now || row));
  }
  await dispatchMove(env, id);                            // the sweep retries a refusal, as for a move
  return { move: moveView(await env.DB.prepare("SELECT * FROM moves WHERE id = ?").bind(id).first()) };
}

// ---------------------------------------------------------------- drafted injury entries (ID1)

// ID2: an injury row's receipt says which card it is: "flag" (a flag card's choice: gm_moves takes the card's forms and
// Keep) or "draft" (ID1), and the engine's key (Keep records its acknowledgement by it). {} for any other kind.
function injuryRef(row) {
  if (row.kind !== "injury") return {};
  const c = checkOf(row);
  return { card: c.card === "flag" ? "flag" : "draft", key: typeof c.key === "string" ? c.key : null };
}

// POST /injury_drafts, the same auth as /snapshot: the night's drafts, one card each. A key already stored stores
// nothing (the engine resends a card it couldn't send); a newer draft for a player expires his older open card.
async function handleInjuryDrafts(request, env) {
  await uploadAuth(request, env);
  const b = await readJson(request, DRAFTS_BYTES);
  const comm = commissioner(env);
  if (!comm) throw new HttpError(503, "COMMISSIONER isn't set: the drafts have no reader");
  if (b.manager !== comm) throw new HttpError(403, "drafted injury entries are the commissioner's only");
  let ds, renew, closed;
  try { ds = checkDraftPush(b); renew = checkRenew(b); closed = checkClosed(b); } catch (e) {
    if (e instanceof DraftRefused) throw new HttpError(400, e.message);
    throw e;
  }
  const now = nowSec();
  // D19: one database call a step, however many cards the night has (the free plan allows 50 a request, and a night of 22
  // took 76 one at a time). ?2 / ?1 below is the step's list as JSON.
  const KEY = "json_extract(check_json, '$.key')";
  const did = async (list, sql, ...args) => (list.length ? ((await env.DB.prepare(sql).bind(...args).all()).results || []).length : 0);
  let known = 0, superseded = 0;
  // ID2: a card whose flag closed (answered, or no longer true) goes first: "No longer needed: ..."
  const closedN = await did(closed, "UPDATE moves SET state = 'expired', finished = ?1, reason = (SELECT json_extract(x.value, '$.why') "
    + `FROM json_each(?2) x WHERE json_extract(x.value, '$.key') = ${KEY} LIMIT 1) WHERE manager = ?3 AND kind = 'injury' `
    + `AND state = 'checked' AND ${KEY} IN (SELECT json_extract(x.value, '$.key') FROM json_each(?2) x) RETURNING id`,
  now, JSON.stringify(closed), comm);
  const have = new Set(ds.length ? ((await env.DB.prepare(`SELECT ${KEY} AS k FROM moves WHERE kind = 'injury' AND ${KEY} IN `
    + "(SELECT value FROM json_each(?1))").bind(JSON.stringify(ds.map((d) => d.key))).all()).results || []).map((r) => r.k) : []);
  const fresh = [], bySubject = new Map();
  for (const d of ds) {
    const until = Math.min(Math.floor(d.valid_until_ms / 1000), now + DRAFT_MAX_DAYS * 86400);
    if (have.has(d.key) || until <= now) { known++; continue; }
    have.add(d.key);
    const why = d.card === "flag" ? "A newer card replaced it." : "A newer draft replaced it.";
    const { valid_until_ms: _u, line, ...keep } = d;
    const row = { id: newChatId(), text: line || "", until, check: JSON.stringify(keep), state: "checked", finished: null, reason: null,
      player: d.player, subject: d.subject, why };
    // two of one player and subject in one push: the later one stands, as if they had come one after the other
    const k = JSON.stringify([d.player, d.subject]), prev = bySubject.get(k);
    if (prev) { Object.assign(prev, { state: "expired", finished: now, reason: why }); superseded++; row.why = prev.why; }
    bySubject.set(k, row);
    fresh.push(row);
  }
  // a newer card supersedes an open one of the same player and subject (ID2: a rest card never replaces an injury one)
  const over = [...bySubject.values()].map(({ player, subject, why }) => ({ player, subject, why }));
  const same = "json_extract(x.value, '$.player') = json_extract(check_json, '$.player') AND json_extract(x.value, '$.subject') = "
    + "COALESCE(json_extract(check_json, '$.subject'), 'injury')";
  superseded += await did(over, "UPDATE moves SET state = 'expired', finished = ?1, reason = (SELECT json_extract(x.value, '$.why') "
    + `FROM json_each(?2) x WHERE ${same} LIMIT 1) WHERE manager = ?3 AND kind = 'injury' AND state = 'checked' `
    + `AND EXISTS (SELECT 1 FROM json_each(?2) x WHERE ${same}) RETURNING id`, now, JSON.stringify(over), comm);
  const stored = await did(fresh, "INSERT INTO moves (id, manager, chat_id, kind, text, state, created, checked_at, valid_until, "
    + "check_json, finished, reason) SELECT json_extract(x.value, '$.id'), ?3, NULL, 'injury', json_extract(x.value, '$.text'), "
    + "json_extract(x.value, '$.state'), ?1, ?1, json_extract(x.value, '$.until'), json_extract(x.value, '$.check'), "
    + "json_extract(x.value, '$.finished'), json_extract(x.value, '$.reason') FROM json_each(?2) x RETURNING id",
  now, JSON.stringify(fresh), comm);
  // ID2: an open flag's card waits on (its valid_until moves on, at most DRAFT_MAX_DAYS from now)
  const on = renew.map((r) => ({ key: r.key, until: Math.min(Math.floor(r.until_ms / 1000), now + DRAFT_MAX_DAYS * 86400) }));
  const renewed = await did(on, "UPDATE moves SET valid_until = (SELECT json_extract(x.value, '$.until') FROM json_each(?1) x "
    + `WHERE json_extract(x.value, '$.key') = ${KEY} LIMIT 1) WHERE manager = ?2 AND kind = 'injury' AND state = 'checked' `
    + `AND json_extract(check_json, '$.card') = 'flag' AND ${KEY} IN (SELECT json_extract(x.value, '$.key') FROM json_each(?1) x) RETURNING id`,
  JSON.stringify(on), comm);
  return { stored, known, superseded, closed: closedN, renewed };
}

// GET /injury_drafts: every draft's state by the engine's key (the last DRAFT_STATE_DAYS), after the sweep (so an
// unanswered card reads "expired").
async function handleInjuryDraftStates(request, env) {
  await uploadAuth(request, env);
  await moveSweep(env);
  const rows = (await env.DB.prepare("SELECT state, code, reason, check_json FROM moves WHERE kind = 'injury' AND created > ? "
    + "ORDER BY created DESC LIMIT 2000").bind(nowSec() - DRAFT_STATE_DAYS * 86400).all()).results || [];
  return { drafts: rows.map((r) => { const c = checkOf(r);
    return { key: c.key || null, state: r.state, code: r.code || null, reason: r.reason || null,
      choice: Number.isInteger(c.chosen) ? c.chosen : null }; }) };
}

// His cards: open ones first (AF3: with no nightly limit, none may fall off the list), and settled ones for
// DRAFT_LIST_DAYS (how they ended).
async function draftRows(env, m) {
  return (await env.DB.prepare("SELECT * FROM moves WHERE manager = ? AND kind = 'injury' AND (state IN ('checked', 'confirmed') "
    + "OR COALESCE(finished, applied_at, created) > ?) ORDER BY CASE WHEN state IN ('checked', 'confirmed') THEN 0 ELSE 1 END, "
    + "created DESC, id LIMIT 150").bind(m, nowSec() - DRAFT_LIST_DAYS * 86400).all())
    .results || [];
}

// His GM's block (the commissioner only; "" for anyone else).
export async function draftsFor(env, m) {
  const comm = commissioner(env);
  if (!comm || m !== comm) return "";
  const rows = (await env.DB.prepare("SELECT text, state, check_json FROM moves WHERE manager = ? AND kind = 'injury' "
    + "AND (state = 'confirmed' OR (state = 'checked' AND valid_until >= ?)) ORDER BY created DESC LIMIT 150").bind(comm, nowSec()).all())
    .results || [];
  return draftsText(rows.map((r) => ({ ...r, check: checkOf(r) })));
}

function draftStateText(r) {
  return { refused: "it wasn't saved", expired: "this card has expired", cancelled: "you cancelled it",
    confirmed: `it's already saved (GM #${r.code})`, applied: `it's already saved (GM #${r.code})`,
    needs_nick: `it's already saved (GM #${r.code})` }[r.state] || `it is ${r.state}`;
}

// His Save: the receipt (a code and this Worker's time), then the apply, as a journal line's. The commissioner only.
async function handleDraftSave(env, body, ip) {
  const m = await authenticate(env, body, ip);
  const comm = commissioner(env);
  if (!comm || m !== comm) throw new HttpError(403, "drafted injury entries are the commissioner's only");
  if (!env.GITHUB_DISPATCH_TOKEN) throw new HttpError(503, "saving a draft isn't set up yet");
  const id = jobIdOf(body.move);
  await moveSweep(env);
  const row = await env.DB.prepare("SELECT * FROM moves WHERE id = ? AND manager = ? AND kind = 'injury'").bind(id, m).first();
  if (!row) throw new HttpError(404, "no such draft");
  if (row.state !== "checked") throw new HttpError(409, draftStateText(row));
  const chk = checkOf(row);
  let text = row.text, chosen = null;
  if (chk.card === "flag") {                              // ID2: the choice's STORED line (or Keep's), never the page's
    try { text = choiceText(chk, body.choice); } catch (e) {
      if (e instanceof DraftRefused) throw new HttpError(400, e.message);
      throw e;
    }
    chosen = body.choice;
  } else if (body.choice !== undefined && body.choice !== null) {
    throw new HttpError(400, "only a flag card has choices");
  }
  if (!chk.saveable || !text) throw new HttpError(409, "this draft has nothing to save");
  const ms = Date.now();
  let got = null;
  for (let i = 0; i < 8 && !got; i++) {
    try {
      got = await env.DB.prepare("UPDATE moves SET state = 'confirmed', code = ?, confirmed_ms = ?, confirmed_at = ?, "
        + "dispatch_tries = 0, dispatch_ok = 0, text = ?, check_json = CASE WHEN ? IS NULL THEN check_json "
        + "ELSE json_set(check_json, '$.chosen', ?) END WHERE id = ? AND manager = ? AND kind = 'injury' AND state = 'checked' "
        + "AND valid_until >= ? RETURNING *").bind(newCode(), ms, new Date(ms).toISOString(), text, chosen, chosen, id, m, nowSec()).first();
      if (!got) break;
    } catch (e) {
      if (!/UNIQUE|constraint/i.test(String(e?.message))) throw e;
    }
  }
  if (!got) {
    const now = await env.DB.prepare("SELECT * FROM moves WHERE id = ?").bind(id).first();
    if (now?.state === "checked") {
      await expireMove(env, id, "This card has expired.");
      throw new HttpError(409, "this card has expired");
    }
    throw new HttpError(409, draftStateText(now || row));
  }
  await dispatchMove(env, id);                            // the sweep retries a refusal, as for a move
  const r = await env.DB.prepare("SELECT * FROM moves WHERE id = ?").bind(id).first();
  return { draft: draftView(r, checkOf(r)) };
}

// ---------------------------------------------------------------- trade offers (T2)

function offerIdOf(v) {
  if (typeof v !== "string" || !OFFER_ID_RE.test(v)) throw new HttpError(400, "bad offer id");
  return v;
}

function needTrades(env, m) {
  if (!tradesLive(env, m)) throw new HttpError(403, "trade offers through the GM aren't live yet: talk to him in the group chat");
}

async function snapshotOf(env) {
  const s = await env.KV.getWithMetadata("snapshot");
  let snap = null;
  try { snap = JSON.parse(s?.value || "null"); } catch { snap = null; }
  return { snap, at: s?.metadata?.built_at || snap?.built_at || null };
}

function refusedOf(e, status = 409) {
  if (e instanceof OfferRefused) return new HttpError(status, e.message);
  return e;
}

// Open offers past their day expire; a closed offer's prices go a day after it closes, and an unaccepted one's text 30.
async function offerSweep(env) {
  const now = nowSec();
  await env.DB.batch([
    env.DB.prepare("UPDATE offers SET state = 'expired', finished = ?, reason = NULL WHERE state = 'open' AND expires <= ?")
      .bind(now, now),
    env.DB.prepare(`UPDATE offers SET priced = NULL, repriced = NULL WHERE state NOT IN ${OPEN} AND finished < ? `
      + "AND (priced IS NOT NULL OR repriced IS NOT NULL)").bind(now - PAYLOAD_TTL_S),
    env.DB.prepare(`UPDATE offers SET trade = NULL WHERE state NOT IN ${OPEN} AND state != 'accepted' AND finished < ? `
      + "AND trade IS NOT NULL").bind(now - TEXT_TTL_DAYS * 86400),
  ]);
}

// His offers (he is the sender or the receiver: no other row is ever read here), newest first.
async function offerRows(env, m, days) {
  return (await env.DB.prepare("SELECT o.*, (SELECT j.state FROM price_jobs j WHERE j.id = o.reprice_job) AS rstate FROM offers o "
    + `WHERE (o.sender = ?1 OR o.receiver = ?1) AND (o.state IN ${OPEN} OR o.finished > ?2) ORDER BY o.created DESC, o.rowid DESC LIMIT 30`)
    .bind(m, nowSec() - days * 86400).all()).results || [];
}

async function offerOf(env, m, id) {
  const r = await env.DB.prepare("SELECT o.*, (SELECT j.state FROM price_jobs j WHERE j.id = o.reprice_job) AS rstate FROM offers o "
    + "WHERE o.id = ?1 AND (o.sender = ?2 OR o.receiver = ?2)").bind(id, m).first();
  if (!r) throw new HttpError(404, "no such offer");
  return r;
}

// His GM's block: the rules and his own offers while trades are live for him; the league's agreed trades for everyone.
export async function offersFor(env, m) {
  await offerSweep(env);
  const parts = [];
  if (tradesLive(env, m)) parts.push(TRADES_RULES, offersText(await offerRows(env, m, GM_DAYS), m));
  if (AGREED_PUBLIC) {
    const agreed = (await env.DB.prepare("SELECT sender, receiver, trade, accepted_at FROM offers WHERE state = 'accepted' "
      + "AND trade IS NOT NULL AND finished > ? ORDER BY finished DESC LIMIT 10").bind(nowSec() - AGREED_DAYS * 86400).all()).results || [];
    const t = agreedText(agreed);
    if (t) parts.push(t);
  }
  return parts.join("\n\n");
}

async function handleOfferStatus(env, body, ip) {
  const m = await authenticate(env, body, ip);
  if (!tradesLive(env, m)) return { live: false, offers: [] };
  await offerSweep(env);
  await sweep(env);                                     // a re-price or a re-check that timed out settles first
  const { at } = await snapshotOf(env);
  return { live: true, offers: (await offerRows(env, m, OFFER_LIST_DAYS)).map((r) => offerView(r, m, at)) };
}

// His tap on "Send to <B>": the offer is made from HIS OWN priced trade job (its text and its result), never from the
// page or the model. B is the trade's other side. Sending to B while B's offer to him is open is his counter, and only
// when his page said so (counter: that offer's id): one that crossed it is refused, so he sees B's offer first (D13).
async function handleOfferSend(env, body, ip) {
  const m = await authenticate(env, body, ip);
  needTrades(env, m);
  const jid = jobIdOf(body.job);
  await offerSweep(env);
  await sweep(env);
  const j = await env.DB.prepare("SELECT * FROM price_jobs WHERE id = ? AND manager = ?").bind(jid, m).first();
  if (!j) throw new HttpError(404, "no such pricing");
  const linked = await env.DB.prepare("SELECT id FROM offers WHERE job = ?1 OR reprice_job = ?1 OR check_job = ?1").bind(jid).first();
  if (linked) throw new HttpError(409, "this pricing was already sent, or it belongs to an offer");
  if (j.state !== "done") throw new HttpError(409, "only a priced trade can be sent");
  if (!j.moves || !j.result) throw new HttpError(409, "this pricing is over a day old: price the trade again to send it");
  if (!isTrade(j.moves)) throw new HttpError(409, "only a trade can be sent");
  let res = null;
  try { res = JSON.parse(j.result); } catch { res = null; }
  if (res?.verdict !== "answered" || !res?.result?.card) throw new HttpError(409, "only a priced trade can be sent");
  let a, b;
  try { [a, b] = partiesOf(managers(env), normTrade(managers(env), m, j.moves)); } catch (e) {
    if (e instanceof TradeShapeRefused || e instanceof OfferRefused) throw new HttpError(409, e.message);
    throw e;
  }
  const to = a === m ? b : a;
  if (!tradesLive(env, to)) throw new HttpError(403, `${to}'s GM doesn't take trade offers yet`);
  const { snap } = await snapshotOf(env);
  let exp;
  try {
    if (pastDeadline(snap)) throw new OfferRefused(`the trade deadline (${deadlineOf(snap)}) has passed: no offers after it`);
    exp = expiryOf(snap);
  } catch (e) { throw refusedOf(e); }
  const pair = pairOf(m, to);
  const open = await env.DB.prepare(`SELECT * FROM offers WHERE pair = ? AND state IN ${OPEN}`).bind(pair).first();
  if (open && open.sender === m) throw new HttpError(409, `your offer to ${to} is still open: withdraw it first`);
  if (open && open.state === "accepting") throw new HttpError(409, `you're accepting ${to}'s offer: wait for its check`);
  if (open && body.counter !== open.id) {
    throw new HttpError(409, `${to} sent you an offer first: look at it, then send yours as your counter`);
  }
  const id = newChatId(), now = nowSec();
  const stmts = [];
  if (open) {                                           // his counter: the offer it answers closes, linked both ways
    stmts.push(env.DB.prepare("UPDATE offers SET state = 'countered', finished = ?, countered_by = ? WHERE id = ? AND state = 'open'")
      .bind(now, id, open.id));
  }
  stmts.push(env.DB.prepare("INSERT INTO offers (id, sender, receiver, pair, trade, job, parent, state, created, until, expires, "
    + "priced) VALUES (?, ?, ?, ?, ?, ?, ?, 'open', ?, ?, ?, ?)")
    .bind(id, m, to, pair, j.moves, jid, open ? open.id : null, now, exp.until, exp.expires, j.result));
  // the job's plain text is in the offer now: it goes from the job
  stmts.push(env.DB.prepare("UPDATE price_jobs SET moves = NULL, result = NULL, pid = NULL, chat_id = NULL, "
    + "delivered = COALESCE(delivered, ?) WHERE id = ?").bind(now, jid));
  try { await env.DB.batch(stmts); } catch (e) {
    if (/UNIQUE|constraint/i.test(String(e?.message))) throw new HttpError(409, "another offer between you two just opened: look again");
    throw e;
  }
  const { at } = await snapshotOf(env);
  return { offer: offerView(await offerOf(env, m, id), m, at) };
}

// Withdraw (the sender) or Decline (the receiver), an open offer only.
async function handleOfferClose(env, body, ip, state) {
  const m = await authenticate(env, body, ip);
  needTrades(env, m);
  const id = offerIdOf(body.offer);
  await offerSweep(env);
  const r = await offerOf(env, m, id);
  const who = state === "withdrawn" ? r.sender : r.receiver;
  if (who !== m) throw new HttpError(403, state === "withdrawn" ? "only the manager who sent it can withdraw it" : "only the manager it was sent to can decline it");
  const got = await env.DB.prepare("UPDATE offers SET state = ?, finished = ? WHERE id = ? AND state = 'open' RETURNING id")
    .bind(state, nowSec(), id).first();
  if (!got) throw new HttpError(409, offerStateText(await offerOf(env, m, id)));
  const { at } = await snapshotOf(env);
  return { offer: offerView(await offerOf(env, m, id), m, at) };
}

// A price job counted 0 for an offer (Accept's re-check, or the receiver's free re-price), dispatched with its id only.
async function offerJob(env, m, offer, chatId, column) {
  if (!env.GITHUB_DISPATCH_TOKEN) throw new HttpError(503, "trade offers aren't set up yet: ask Nick");
  await needRun(env, m);                                 // D2
  const jid = newChatId(), now = nowSec();
  try {
    await env.DB.prepare("INSERT INTO price_jobs (id, manager, chat_id, pid, moves, state, created, day, counted) "
      + "VALUES (?, ?, ?, NULL, ?, 'pending', ?, ?, 0)").bind(jid, m, chatId, offer.trade, now, leagueDay()).run();
  } catch (e) {
    if (/UNIQUE|constraint/i.test(String(e?.message))) throw new HttpError(409, "a pricing of yours is running: try again once it lands");
    throw e;
  }
  const set = column === "check_job" ? "state = 'accepting', check_job = ?, reason = NULL" : "reprice_job = ?";
  const got = await env.DB.prepare(`UPDATE offers SET ${set} WHERE id = ? AND receiver = ? AND state = 'open' RETURNING id`)
    .bind(jid, offer.id, m).first();
  if (!got) {
    await env.DB.prepare("DELETE FROM price_jobs WHERE id = ?").bind(jid).run();
    throw new HttpError(409, offerStateText(await offerOf(env, m, offer.id)));
  }
  await countRun(env, m);
  const d = dispatchRequest(env, jid);
  let r = null;
  try { r = await fetch(d.url, d.init); } catch { r = null; }
  if (!r || (r.status !== 204 && r.status !== 200)) {
    await settle(env, jid, "failed", null, true);       // the offer goes back to open (offerSettled)
    if (rateLimited(r)) throw new HttpError(503, "GitHub is busy right now: try again in a few minutes");
    throw new HttpError(502, `it couldn't start (${r ? `GitHub answered ${r.status}` : "GitHub didn't answer"})`);
  }
  return jid;
}

// Accept (the receiver): the trade's rules re-checked on today's files (about a minute), then Accepted: a record only.
async function handleOfferAccept(env, body, ip) {
  const m = await authenticate(env, body, ip);
  needTrades(env, m);
  const id = offerIdOf(body.offer);
  await offerSweep(env);
  await sweep(env);
  const r = await offerOf(env, m, id);
  if (r.receiver !== m) throw new HttpError(403, "only the manager it was sent to can accept it");
  if (r.state !== "open") throw new HttpError(409, offerStateText(r));
  const { snap, at } = await snapshotOf(env);
  try {
    if (pastDeadline(snap)) throw new OfferRefused(`the trade deadline (${deadlineOf(snap)}) has passed: it can't be accepted`);
  } catch (e) { throw refusedOf(e); }
  await offerJob(env, m, r, null, "check_job");
  return { offer: offerView(await offerOf(env, m, id), m, at) };
}

// Re-price (the receiver, free): only when a newer run came since the pricing his card shows.
async function handleOfferReprice(env, body, ip) {
  const m = await authenticate(env, body, ip);
  needTrades(env, m);
  const id = offerIdOf(body.offer);
  const chatId = chatIdOf(body.chat_id);
  await offerSweep(env);
  await sweep(env);
  const r = await offerOf(env, m, id);
  if (r.receiver !== m) throw new HttpError(403, "only the manager it was sent to can re-price it");
  if (r.state !== "open") throw new HttpError(409, offerStateText(r));
  const { at } = await snapshotOf(env);
  const v = offerView(r, m, at);
  if (v.repricing) throw new HttpError(409, "it's being re-priced: its numbers land here soon");
  if (!v.moved) throw new HttpError(409, "no newer run since it was priced: the numbers stand");
  const jid = await offerJob(env, m, r, chatId, "reprice_job");
  const row = await env.DB.prepare("SELECT *, ? AS offer FROM price_jobs WHERE id = ?").bind(id, jid).first();
  return { job: jobView(row), offer: offerView(await offerOf(env, m, id), m, at) };
}

// The receiver's page put the offer's card in one of his chats (so it isn't put there twice).
async function handleOfferSeen(env, body, ip) {
  const m = await authenticate(env, body, ip);
  needTrades(env, m);
  const id = offerIdOf(body.offer);
  const chatId = chatIdOf(body.chat_id, true);
  const r = await env.DB.prepare("UPDATE offers SET chat_seen = ? WHERE id = ? AND receiver = ? AND chat_seen IS NULL RETURNING id")
    .bind(chatId, id, m).first();
  return { seen: !!r };
}

// A price job of an offer's settled (settle()): Accept's re-check makes it Accepted, or open again with the engine's
// reason; a re-price's result becomes the receiver's view. The re-check is never shown as a pricing: its text goes now.
async function offerSettled(env, jid, state, resultText) {
  const o = await env.DB.prepare("SELECT id, state, check_job, reprice_job FROM offers WHERE check_job = ?1 OR reprice_job = ?1")
    .bind(jid).first();
  if (!o) return;
  const now = nowSec();
  if (o.check_job === jid) {
    let res = null;
    try { res = JSON.parse(resultText || "null"); } catch { res = null; }
    const stmts = [env.DB.prepare("UPDATE price_jobs SET delivered = COALESCE(delivered, ?), moves = NULL, result = NULL WHERE id = ?")
      .bind(now, jid)];
    if (state === "done" && res?.verdict === "answered") {
      stmts.push(env.DB.prepare("UPDATE offers SET state = 'accepted', accepted_at = ?, finished = ?, reason = NULL "
        + "WHERE id = ? AND state = 'accepting'").bind(new Date(now * 1000).toISOString(), now, o.id));
    } else {
      const why = state === "refused" ? `Not accepted: ${String(res?.summary || "the engine refused it").slice(0, 560)}`
        : "The check didn't come back: try Accept again.";
      stmts.push(env.DB.prepare("UPDATE offers SET state = 'open', reason = ? WHERE id = ? AND state = 'accepting'").bind(why, o.id));
    }
    await env.DB.batch(stmts);
  } else if (state === "done" && resultText) {
    await env.DB.prepare(`UPDATE offers SET repriced = ? WHERE id = ? AND state IN ${OPEN}`).bind(resultText, o.id).run();
  }
}

// ---------------------------------------------------------------- bets (BT1)

function betIdOf(v) {
  if (typeof v !== "string" || !BET_ID_RE.test(v)) throw new HttpError(400, "bad bet id");
  return v;
}
function needBets(env, m) {
  if (!betsLive(env, m)) throw new HttpError(403, BETS_OFF_TEXT);
}
function betRefused(e, status = 409) {
  if (e instanceof BetRefused) return new HttpError(status, e.message);
  return e;
}
// The snapshot's markets (the engine's modules/bets.markets_part), kept at /snapshot under their own key: never in a prompt.
async function betMarkets(env) {
  try { return JSON.parse((await env.KV.get("bets_markets")) || "null"); } catch { return null; }
}
async function betSweep(env) {
  const now = nowSec();
  await env.DB.batch([
    env.DB.prepare(`UPDATE bets SET state = 'expired', finished = ? WHERE state IN ${BETS_OPEN} AND expires <= ?`).bind(now, now),
    // D6: a proposal nobody took is no bet: it goes once no page lists it (a matched or settled bet stays: a record)
    env.DB.prepare("DELETE FROM bets WHERE state IN ('declined', 'withdrawn', 'expired', 'countered') AND finished < ?")
      .bind(now - BETS_LIST_DAYS * 86400),
  ]);
}
// The rows he may see (src/bets visibleTo, in SQL first): his own, to him, taken by him, every matched or settled bet,
// and every open proposal to anyone. Newest first.
const BET_SEEN = `(proposer = ?1 OR receiver = ?1 OR accepter = ?1 OR state IN ('matched', 'settled') `
  + `OR (receiver IS NULL AND state IN ${BETS_OPEN}))`;
async function betRows(env, m, days) {
  const rows = (await env.DB.prepare(`SELECT * FROM bets WHERE ${BET_SEEN} AND (state IN ${BETS_OPEN} OR state = 'matched' `
    + "OR created > ?2 OR finished > ?2) ORDER BY created DESC, rowid DESC LIMIT 80").bind(m, nowSec() - days * 86400).all()).results || [];
  return rows.filter((r) => visibleTo(r, m));
}
async function betOf(env, m, id) {
  const r = await env.DB.prepare(`SELECT * FROM bets WHERE id = ?2 AND ${BET_SEEN}`).bind(m, id).first();
  if (!r || !visibleTo(r, m)) throw new HttpError(404, "no such bet");
  return r;
}
const viewOf = (env, r, m, bm) => betView(r, m, bm, Date.now(), { commissioner: commissioner(env) });

// His GM's block (not cached): the rules, today's markets and hours, his bets. "" while bets aren't on for him.
export async function betsFor(env, m) {
  if (!betsLive(env, m)) return "";
  await betSweep(env);
  const bm = await betMarkets(env);
  const h = hoursOf(bm);
  const rows = (await betRows(env, m, BET_GM_DAYS)).filter((r) => r.proposer === m || r.receiver === m || r.accepter === m
    || (r.receiver === null && BETS_OPEN_STATES.includes(r.state)));
  const hours = h.open ? `Bets are open now${h.until ? ` until today's first tip (${clockText(h.until)} Pacific)` : ""}.` : h.why;
  return [BETS_RULES, hours, marketsText(bm), betsText(rows.slice(0, 20), m)].join("\n\n");
}

async function handleBetStatus(env, body, ip) {
  const m = await authenticate(env, body, ip);
  if (!betsLive(env, m)) return { live: false, text: BETS_OFF_TEXT, bets: [] };
  await betSweep(env);
  const bm = await betMarkets(env);
  return { live: true, hours: hoursOf(bm), markets: bm, managers: managers(env), commissioner: commissioner(env) === m,
    bets: (await betRows(env, m, BETS_LIST_DAYS)).map((r) => viewOf(env, r, m, bm)) };
}

function needOpenHours(bm) {
  const h = hoursOf(bm);
  if (!h.open) throw new HttpError(409, h.why);
}

// D14: the number his page showed him ({odds, line}), when it sent one. undefined: it didn't.
function sawOf(v) {
  if (v === undefined || v === null) return undefined;
  if (typeof v !== "object" || !Number.isInteger(v.odds) || (v.line !== null && v.line !== undefined && !Number.isFinite(v.line))) {
    throw new HttpError(400, "bad saw");
  }
  return { odds: v.odds, line: v.line ?? null };
}
const numberOf = (mk, side, n) => {
  const k = kindOf(mk);
  return k === "spread" || k === "total" ? describe(mk, side, n.line) : oddsText(n.odds);
};

// His tap on Send (the slip): every price from the snapshot's markets; the proposer is the session's. The line moved
// since his slip showed it (saw): nothing is sent, and he sees the new number first.
async function handleBetPropose(env, body, ip, parent = null) {
  const m = await authenticate(env, body, ip);
  needBets(env, m);
  await betSweep(env);
  const bm = await betMarkets(env);
  needOpenHours(bm);
  let p, exp;
  try {
    p = checkProposal(bm, managers(env), m, { market: body.market, side: body.side, stake: body.stake, to: body.to,
      custom_odds: body.custom_odds, text: body.text });
    exp = betExpiry(bm, p.kind, marketOf(bm, p.mkey));
  } catch (e) { throw betRefused(e); }
  const saw = sawOf(body.saw);
  if (saw && !p.custom && !sameNumber(saw, p)) {
    throw new HttpError(409, `the line moved to ${numberOf(p.market, p.side, p)} since you opened this: look again, then send it`);
  }
  if (p.receiver && !betsLive(env, p.receiver)) throw new HttpError(403, `${p.receiver}'s GM doesn't take bets yet`);
  const id = newChatId();
  const now = nowSec();
  await env.DB.prepare("INSERT INTO bets (id, mkey, market, side, line, odds, custom_odds, priced_run, stake_cents, proposer, "
    + "receiver, state, parent, created, expires) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'open', ?, ?, ?)")
    .bind(id, p.mkey, JSON.stringify(p.market), p.side, p.line, p.odds, p.custom, p.custom ? null : (bm.run || null),
      p.stake_cents, m, p.receiver, parent, now, exp).run();
  const r = await env.DB.prepare("SELECT * FROM bets WHERE id = ?").bind(id).first();
  return { bet: viewOf(env, r, m, bm) };
}

// Accept: the accepter takes the other side. The line moved since it was sent: the proposer confirms first. He takes only
// the number his page showed him (saw; D14): once the line has moved, an accept that doesn't say which number is refused.
async function handleBetAccept(env, body, ip) {
  const m = await authenticate(env, body, ip);
  needBets(env, m);
  await betSweep(env);
  const id = betIdOf(body.bet);
  const r = await betOf(env, m, id);
  if (r.state !== "open") throw new HttpError(409, r.state === "confirming" ? "someone else accepted it first" : "it isn't open any more");
  if (r.proposer === m) throw new HttpError(409, "you can't take your own bet");
  if (r.receiver !== null && r.receiver !== m) throw new HttpError(404, "no such bet");
  const mk = JSON.parse(r.market);
  const kind = kindOf(mk);
  if (kind !== "custom" && against(m, mk, otherSide(kind, r.side))) throw new HttpError(409, "You can't bet against your own team.");
  const bm = await betMarkets(env);
  needOpenHours(bm);
  const now = nowSec();
  const ln = lineNow(bm, r);
  if (!ln) throw new HttpError(409, "that market is closed now");
  const saw = sawOf(body.saw);
  if (saw ? !sameNumber(saw, ln) : moved(r, ln)) {
    throw new HttpError(409, `the line is ${numberOf(mk, r.side, ln)} for ${r.proposer} now: look at it, then accept`);
  }
  try { checkRisk(r.stake_cents, ln.odds, bm?.cap_dollars); } catch (e) { throw betRefused(e); }     // D5: at the number he takes
  if (moved(r, ln)) {
    const u = await env.DB.prepare("UPDATE bets SET state = 'confirming', accepter = ?, new_line = ?, new_odds = ?, new_run = ?, "
      + "reason = NULL WHERE id = ? AND state = 'open' RETURNING *").bind(m, ln.line, ln.odds, ln.run, id).first();
    if (!u) throw new HttpError(409, "someone else accepted it first");
    return { bet: viewOf(env, u, m, bm) };
  }
  const u = await env.DB.prepare("UPDATE bets SET state = 'matched', accepter = ?, matched_at = ?, finished = ?, reason = NULL "
    + "WHERE id = ? AND state = 'open' RETURNING *").bind(m, new Date(now * 1000).toISOString(), now, id).first();
  if (!u) throw new HttpError(409, "someone else accepted it first");
  return { bet: viewOf(env, u, m, bm) };
}

// The proposer confirms at the new number (the line moved before it was accepted). Moved again: he sees the newer one; and
// when it moved against the accepter, the bet is open again, for him to accept at that number or not (D14).
async function handleBetConfirm(env, body, ip) {
  const m = await authenticate(env, body, ip);
  needBets(env, m);
  await betSweep(env);
  const id = betIdOf(body.bet);
  const r = await betOf(env, m, id);
  if (r.proposer !== m) throw new HttpError(404, "no such bet");
  if (r.state !== "confirming") throw new HttpError(409, "there's nothing to confirm");
  const bm = await betMarkets(env);
  needOpenHours(bm);
  const ln = lineNow(bm, { ...r, line: r.new_line, odds: r.new_odds, custom_odds: 0 });
  if (!ln) throw new HttpError(409, "that market is closed now");
  const now = nowSec();
  try { checkRisk(r.stake_cents, ln.odds, bm?.cap_dollars); } catch (e) { throw betRefused(e); }     // D5
  if (moved({ line: r.new_line, odds: r.new_odds }, ln) && worseForAccepter(kindOf(JSON.parse(r.market)), r.side, r.stake_cents,
    { line: r.new_line, odds: r.new_odds }, ln)) {
    const u = await env.DB.prepare("UPDATE bets SET state = 'open', accepter = NULL, new_line = NULL, new_odds = NULL, new_run = NULL, "
      + "reason = ? WHERE id = ? AND state = 'confirming' RETURNING *")
      .bind(`The line moved again before ${r.proposer} confirmed: ${r.accepter} has to accept at the new number.`, id).first();
    return { bet: viewOf(env, u || await betOf(env, m, id), m, bm) };
  }
  if (moved({ line: r.new_line, odds: r.new_odds }, ln)) {
    const u = await env.DB.prepare("UPDATE bets SET new_line = ?, new_odds = ?, new_run = ?, reason = ? WHERE id = ? "
      + "AND state = 'confirming' RETURNING *").bind(ln.line, ln.odds, ln.run, "The line moved again: confirm at this number.", id).first();
    return { bet: viewOf(env, u || r, m, bm) };
  }
  const u = await env.DB.prepare("UPDATE bets SET state = 'matched', line = new_line, odds = new_odds, priced_run = new_run, "
    + "matched_at = ?, finished = ?, reason = NULL WHERE id = ? AND state = 'confirming' RETURNING *")
    .bind(new Date(now * 1000).toISOString(), now, id).first();
  if (!u) throw new HttpError(409, "it isn't waiting for you any more");
  return { bet: viewOf(env, u, m, bm) };
}

// Counter: a new proposal back to the proposer, on the other side, linked. A proposal to him closes "countered"; one to
// anyone stays open to the other two.
async function handleBetCounter(env, body, ip) {
  const m = await authenticate(env, body, ip);
  needBets(env, m);
  await betSweep(env);
  const id = betIdOf(body.bet);
  const r = await betOf(env, m, id);
  if (r.state !== "open" || r.proposer === m || (r.receiver !== null && r.receiver !== m)) throw new HttpError(409, "you can't counter that one");
  const mk = JSON.parse(r.market);
  const kind = kindOf(mk);
  if (kind === "custom") throw new HttpError(409, "a custom bet isn't countered: decline it and write your own");
  if (against(m, mk, otherSide(kind, r.side))) throw new HttpError(409, "You can't bet against your own team.");
  const res = await handleBetPropose(env, { ...body, market: r.mkey, side: otherSide(kind, r.side), to: r.proposer, text: undefined,
    custom_odds: body.custom_odds }, ip, r.id);
  if (r.receiver === m) {
    await env.DB.prepare("UPDATE bets SET state = 'countered', countered_by = ?, finished = ? WHERE id = ? AND state = 'open'")
      .bind(res.bet.id, nowSec(), id).run();
  }
  return res;
}

async function handleBetDecline(env, body, ip) {
  const m = await authenticate(env, body, ip);
  needBets(env, m);
  await betSweep(env);
  const id = betIdOf(body.bet);
  const r = await betOf(env, m, id);
  if (r.state !== "open" || r.proposer === m || (r.receiver !== null && r.receiver !== m)) throw new HttpError(409, "you can't decline that one");
  const now = nowSec();
  if (r.receiver === m) {
    await env.DB.prepare("UPDATE bets SET state = 'declined', finished = ? WHERE id = ? AND state = 'open'").bind(now, id).run();
  } else {
    let d = [];
    try { d = JSON.parse(r.declined_by || "[]"); } catch { d = []; }
    if (!d.includes(m)) d.push(m);
    const others = managers(env).filter((x) => x !== r.proposer);
    const all = others.every((x) => d.includes(x));
    await env.DB.prepare(`UPDATE bets SET declined_by = ?${all ? ", state = 'declined', finished = ?" : ""} WHERE id = ? AND state = 'open'`)
      .bind(...(all ? [JSON.stringify(d), now, id] : [JSON.stringify(d), id])).run();
  }
  const bm = await betMarkets(env);
  return { bet: viewOf(env, await env.DB.prepare("SELECT * FROM bets WHERE id = ?").bind(id).first(), m, bm) };
}

async function handleBetWithdraw(env, body, ip) {
  const m = await authenticate(env, body, ip);
  needBets(env, m);
  await betSweep(env);
  const id = betIdOf(body.bet);
  const r = await betOf(env, m, id);
  if (r.proposer !== m) throw new HttpError(404, "no such bet");
  const u = await env.DB.prepare(`UPDATE bets SET state = 'withdrawn', finished = ? WHERE id = ? AND state IN ${BETS_OPEN} RETURNING *`)
    .bind(nowSec(), id).first();
  if (!u) throw new HttpError(409, "a matched bet is final");
  return { bet: viewOf(env, u, m, await betMarkets(env)) };
}

// The commissioner marks a custom bet (one tap: Proposer won / Accepter won / Void). Nobody else; no other kind.
async function handleBetMark(env, body, ip) {
  const m = await authenticate(env, body, ip);
  needBets(env, m);
  if (commissioner(env) !== m) throw new HttpError(403, "only the commissioner marks a custom bet");
  const id = betIdOf(body.bet);
  const r = await betOf(env, m, id);
  if (kindOf(JSON.parse(r.market)) !== "custom") throw new HttpError(409, "the engine settles that one");
  if (r.state !== "matched" && r.state !== "settled") throw new HttpError(409, "only a matched bet is marked");
  const result = String(body.result || "");
  let net;
  try { net = netOf(r.stake_cents, r.odds, result); } catch (e) { throw betRefused(e, 400); }
  const at = new Date().toISOString();
  const resettle = r.state === "settled" && r.result !== result;
  const u = await env.DB.prepare("UPDATE bets SET state = 'settled', result = ?, net_cents = ?, why = ?, settled_at = COALESCE(settled_at, ?), "
    + `prev_result = ${resettle ? "result" : "prev_result"}, resettled_at = ${resettle ? "?" : "resettled_at"} WHERE id = ? RETURNING *`)
    .bind(result, net, "Marked by the commissioner.", at, ...(resettle ? [at] : []), id).first();
  return { bet: viewOf(env, u, m, await betMarkets(env)) };
}

// The engine (the upload token): every league-visible bet (matched, settled, and the open proposals to anyone). A
// proposal to one manager never leaves the Worker here.
async function handleBetsLedger(request, env) {
  await uploadAuth(request, env);
  await betSweep(env);
  const rows = (await env.DB.prepare(`SELECT * FROM bets WHERE state IN ('matched', 'settled') OR (receiver IS NULL AND state IN ${BETS_OPEN}) `
    + "ORDER BY created").all()).results || [];
  const bets = rows.map((r) => ({ id: r.id, mkey: r.mkey, market: JSON.parse(r.market), side: r.side, line: r.line, odds: r.odds,
    custom_odds: !!r.custom_odds, priced_run: r.priced_run, stake_cents: r.stake_cents, proposer: r.proposer,
    receiver: r.receiver, accepter: r.accepter, state: r.state, created: r.created, matched_at: r.matched_at,
    result: r.result, net_cents: r.net_cents, why: r.why, settled_at: r.settled_at, prev_result: r.prev_result,
    resettled_at: r.resettled_at }));
  return { bets, open_public: rows.filter((r) => r.state === "open").length };
}

// The engine's results (scripts/bets.py settle --push). Each is checked against this Worker's own arithmetic (netOf):
// a disagreement refuses the whole batch, naming the bet. A changed result is a re-settle (a stat correction): the
// result before and the time are kept. A custom bet is the commissioner's: the engine may only void it.
async function handleBetsSettle(request, env) {
  await uploadAuth(request, env);
  const b = await readJson(request, LIMITS.bodyBytes);
  const list = Array.isArray(b.results) ? b.results : null;
  if (!list || list.length > 1000) throw new HttpError(400, "results is a list of at most 1000");
  const at = new Date().toISOString();
  // D19: read together and written together, however many settle at once
  const rows = new Map((list.length ? (await env.DB.prepare("SELECT * FROM bets WHERE id IN (SELECT value FROM json_each(?))")
    .bind(JSON.stringify(list.map((x) => betIdOf(x?.id)))).all()).results || [] : []).map((r) => [r.id, r]));
  const settled = [], reworded = [];
  for (const x of list) {
    const id = x.id;
    const r = rows.get(id);
    if (!r) throw new HttpError(404, `no bet ${id}`);
    if (r.state !== "matched" && r.state !== "settled") throw new HttpError(409, `bet ${id} isn't matched`);
    let net;
    try { net = netOf(r.stake_cents, r.odds, String(x.result)); } catch (e) { throw betRefused(e, 400); }
    if (net !== x.net_proposer_cents) throw new HttpError(400, `bet ${id}: the engine says ${x.net_proposer_cents} cents, the Worker ${net}`);
    if (kindOf(JSON.parse(r.market)) === "custom" && x.result !== "void") throw new HttpError(409, `bet ${id} is a custom bet: the commissioner marks it`);
    const why = String(x.why || "").slice(0, 300);
    if (r.state === "settled" && r.result === x.result) {
      if (why && why !== r.why) reworded.push({ id, why });
      continue;
    }
    settled.push({ id, result: x.result, net, why });
  }
  const from = (cols) => `(SELECT ${cols.map((c) => `json_extract(value, '$.${c}') AS x_${c}`).join(", ")} FROM json_each(?1)) x`;
  const stmts = [];
  if (settled.length) {                                  // every CASE reads the row as it was: a second result is a re-settle
    stmts.push(env.DB.prepare("UPDATE bets SET prev_result = CASE WHEN bets.state = 'settled' THEN bets.result ELSE bets.prev_result END, "
      + "resettled_at = CASE WHEN bets.state = 'settled' THEN ?2 ELSE bets.resettled_at END, "
      + "settled_at = CASE WHEN bets.state = 'settled' THEN bets.settled_at ELSE ?2 END, "
      + `state = 'settled', result = x.x_result, net_cents = x.x_net, why = x.x_why FROM ${from(["id", "result", "net", "why"])} `
      + "WHERE bets.id = x.x_id AND bets.state IN ('matched', 'settled')").bind(JSON.stringify(settled), at));
  }
  if (reworded.length) {
    stmts.push(env.DB.prepare(`UPDATE bets SET why = x.x_why FROM ${from(["id", "why"])} WHERE bets.id = x.x_id`).bind(JSON.stringify(reworded)));
  }
  if (stmts.length) await env.DB.batch(stmts);
  return { changed: settled.length };
}

// ---------------------------------------------------------------- the router

export default {
  async fetch(request, env, ctx) {
    const url = new URL(request.url);
    const origin = request.headers.get("Origin");
    const ip = request.headers.get("CF-Connecting-IP") || "unknown";
    try {
      // Only this address's own pages: a browser request from any other site
      // (the hub included) is refused, and no CORS is ever granted (12-02).
      if (origin && origin !== url.origin) throw new HttpError(403, "origin not allowed");
      if (request.method === "GET" && url.pathname === "/health") {
        const s = await env.KV.getWithMetadata("snapshot");
        return json(200, { ok: true, snapshot_built_at: s?.metadata?.built_at || null });
      }
      if (request.method === "GET" && url.pathname === "/config") {
        return json(200, { managers: managers(env), hub: env.HUB_URL || null });
      }
      if (request.method === "GET" && url.pathname.startsWith("/price_job/")) {   // GP1: the runner
        if (origin) throw new HttpError(403, "not from a browser");
        return json(200, await handlePriceJob(request, env, url.pathname.slice("/price_job/".length)));
      }
      if (request.method === "GET" && url.pathname.startsWith("/move_job/")) {    // GM4: the runner
        if (origin) throw new HttpError(403, "not from a browser");
        return json(200, await handleMoveJob(request, env, url.pathname.slice("/move_job/".length)));
      }
      if (request.method === "GET" && url.pathname === "/injury_drafts") {        // ID1: the runner
        if (origin) throw new HttpError(403, "not from a browser");
        return json(200, await handleInjuryDraftStates(request, env));
      }
      if (request.method === "GET" && url.pathname === "/bets_ledger") {          // BT1: the engine
        if (origin) throw new HttpError(403, "not from a browser");
        return json(200, await handleBetsLedger(request, env));
      }
      if (request.method === "GET" && url.pathname === "/move_receipts") {        // GM4: the runner
        if (origin) throw new HttpError(403, "not from a browser");
        return json(200, await handleMoveReceipts(request, env));
      }
      if (request.method !== "POST") throw new HttpError(404, "not found");
      if (url.pathname === "/price_result") {                                      // GP1: the runner
        if (origin) throw new HttpError(403, "not from a browser");
        return json(200, await handlePriceResult(request, env));
      }
      if (url.pathname === "/move_checked" || url.pathname === "/move_applied") {   // GM4: the runner
        if (origin) throw new HttpError(403, "not from a browser");
        return json(200, url.pathname === "/move_checked" ? await handleMoveChecked(request, env) : await handleMoveApplied(request, env));
      }
      if (url.pathname === "/bets_settle") {                                       // BT1: the engine
        if (origin) throw new HttpError(403, "not from a browser");
        return json(200, await handleBetsSettle(request, env));
      }
      if (url.pathname === "/snapshot") {
        if (origin) throw new HttpError(403, "not from a browser");
        return json(200, await handleSnapshot(request, env));
      }
      if (url.pathname === "/pack") {
        if (origin) throw new HttpError(403, "not from a browser");
        return json(200, await handlePack(request, env));
      }
      if (url.pathname === "/injury_drafts") {                                     // ID1: the runner
        if (origin) throw new HttpError(403, "not from a browser");
        return json(200, await handleInjuryDrafts(request, env));
      }
      if (url.pathname === "/journal") {                                           // GM5: the runner
        if (origin) throw new HttpError(403, "not from a browser");
        return json(200, await handleJournal(request, env));
      }
      const body = await readJson(request, LIMITS.bodyBytes);
      switch (url.pathname) {
        case "/salt": return json(200, await handleSalt(env, body));
        case "/claim": return json(200, await handleClaim(env, body));
        case "/chats": return json(200, await handleChats(env, body, ip));
        case "/history": return json(200, await handleHistory(env, body, ip));
        case "/store": return json(200, await handleStore(env, body, ip));
        case "/delete_chat": return json(200, await handleDeleteChat(env, body, ip));
        case "/clear": return json(200, await handleClear(env, body, ip));
        case "/chat": return await handleChat(request, env, ctx, body, ip);
        case "/price": return json(200, await handlePrice(env, body, ip));
        case "/price_status": return json(200, await handlePriceStatus(env, body, ip));
        case "/price_ack": return json(200, await handlePriceAck(env, body, ip));
        case "/move_status": return json(200, await handleMoveStatus(env, body, ip));
        case "/move_confirm": return json(200, await handleMoveConfirm(env, body, ip));
        case "/move_cancel": return json(200, await handleMoveCancel(env, body, ip));
        case "/move_rule": return json(200, await handleMoveRule(env, body, ip));             // FX7
        case "/move_check": return json(200, await handleMoveCheck(env, body, ip));
        case "/journal_save": return json(200, await handleJournalSave(env, body, ip));
        case "/draft_save": return json(200, await handleDraftSave(env, body, ip));          // ID1
        case "/status_save": return json(200, await handleStatusSave(env, body, ip));        // V5
        case "/offer_status": return json(200, await handleOfferStatus(env, body, ip));      // T2
        case "/offer_send": return json(200, await handleOfferSend(env, body, ip));
        case "/offer_withdraw": return json(200, await handleOfferClose(env, body, ip, "withdrawn"));
        case "/offer_decline": return json(200, await handleOfferClose(env, body, ip, "declined"));
        case "/offer_accept": return json(200, await handleOfferAccept(env, body, ip));
        case "/offer_reprice": return json(200, await handleOfferReprice(env, body, ip));
        case "/offer_seen": return json(200, await handleOfferSeen(env, body, ip));
        case "/bet_status": return json(200, await handleBetStatus(env, body, ip));          // BT1
        case "/bet_propose": return json(200, await handleBetPropose(env, body, ip));
        case "/bet_accept": return json(200, await handleBetAccept(env, body, ip));
        case "/bet_confirm": return json(200, await handleBetConfirm(env, body, ip));
        case "/bet_counter": return json(200, await handleBetCounter(env, body, ip));
        case "/bet_decline": return json(200, await handleBetDecline(env, body, ip));
        case "/bet_withdraw": return json(200, await handleBetWithdraw(env, body, ip));
        case "/bet_mark": return json(200, await handleBetMark(env, body, ip));
        default: throw new HttpError(404, "not found");
      }
    } catch (e) {
      if (e instanceof HttpError) return json(e.status, { error: e.message });
      console.error("gm-worker:", e && e.name, e && e.message);       // no request body is ever logged
      return json(500, { error: "the GM hit an error" });
    }
  },
};
