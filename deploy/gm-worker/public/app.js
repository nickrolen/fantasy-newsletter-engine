// The GM chat page (claude/HUB_GM_CHAT_DESIGN_2026-12-01.md, phase a; the mock
// Nick approved 12-02). Served by the Worker from its own address, so nothing
// on the hub's shared github.io address can reach what it keeps.
//
// What it keeps on the phone (IndexedDB, one record): his manager name, the
// auth token and the AES-GCM key as a NON-EXTRACTABLE CryptoKey. Never the
// passphrase. Sign out deletes the record. His turns are encrypted here before
// they are stored (client_crypto.js) and opened here when they come back.
// Model text is shown only through render.js (escaped, fixed tags).
// GT1: a chart block becomes render.js's empty <figure class="gmchart">; drawCharts fills it from the
// block's JSON, validated and drawn by charts.js (an SVG string of our own, parsed, never innerHTML), with
// its numbers in a small table under it. While the GM looks something up, the bubble says what
// ("Looking up Franz Wagner…").
// GC1 (12-02): separate chats. The ⋯ menu has New chat and Chats (a sheet: open or delete one). Only the
// open chat's turns go with a question. When the page opens and the open chat's last message is more than
// FRESH_AFTER_HOURS old, a new chat starts (the old one stays in the list). The open chat's id is kept
// beside the session in IndexedDB (not secret); its title (the first question) is sealed like the turns.
// GP1 (12-03): the GM prices moves. A propose_price event draws a confirm card under the answer; his tap on
// Price it starts the pricing (/price); a pending card shows while it runs (the page polls /price_status
// every 10 s, and on opening and on coming back); the result card and the GM's read land in the chat
// (stored encrypted, as assistant turns: pricing.js's cards), then /price_ack deletes the plain text on the
// Worker. "Pricings left today: N of 3" stays under the chat box.
// GM4 (12-07; LEAGUE_RULES rule 17): moves through the GM, once Nick switches them on. A propose_move event
// draws a move card under the answer ("Checking … About a minute."); the page polls /move_status while a check
// runs; then the card becomes the Confirm card (Cancel / Confirm, "can't be undone", good for 15 minutes), the
// ledger's refusal, or "Check again". His Confirm (/move_confirm) is the receipt: "Done: GM #K7Q2, 2:14 PM. Nick
// will post it in the group chat." How it ended is stored once as an "mdone" card (moves.js), encrypted.
// ID1 (12-09): Nick's drafted injury entries. /move_status carries "drafts" for the commissioner only: a line at the
// top of his chat ("Drafted injury entries · 2 waiting") opens into one card per draft (drafts.js): the entry line,
// when he's back, the reason and the sources as links, with Save (/draft_save: a receipt; the next run writes it) and
// Cancel (/move_cancel). They live on the Worker, not in a chat; polled with his moves.
// T2 (12-10): trade offers between managers (offers.js), while TRADES_LIVE is on for him (/offer_status says). His own
// trade result card gets "Send to <B>" (/offer_send: the Worker takes the trade and its price from his job), then the
// offer's state and Withdraw. A line at the top ("Trade offers · 1 from Marcus") opens into his offers' cards: a
// received one priced from HIS side, Accept / Decline / Counter (the composer asks his GM for help) and, after a newer
// run, "Re-price (free)" (a pricing that lands in his chat and uses none of his). A received offer is also put in his
// open chat once, as an "offer" card. Polled on opening, on coming back, and every minute while one is open.

import { deriveKeys, newSalt, seal, open, aadFor, MIN_PASSPHRASE } from "./client_crypto.js";
import { newChatId, isChatId, needsFresh, titleOf, chatName, chatDate, sealTitle, openTitle } from "./chats.js";
import { render, chartBlocks } from "./render.js";
import { validate, svg as chartSvg, tableOf, MAX_CHARTS } from "./charts.js";
import { fitTurns } from "./turns.js";
import { cardTurn, parseCard, cardText, partsLayout, resultCard, refusalReason, counterText, nthText, clean, POLL_MS,
  failedText, refundText, isTradeText, tradeSides, tradeResultCard, TRADE_MINUTES, offerTable } from "./pricing.js";
import { gridEl } from "./grid.js";
import { pctOf } from "./numfmt.js";
import { moveCardView, outcomeOf as moveOutcome, newOutcome, rulingCardView, moveBody, MPOLL_MS, MPOLL_IDLE_MS } from "./moves.js";
import { askFromHash } from "./ask.js";                                         // R2a: the hub's #ask= link
import { journalCardView, journalOutcome } from "./journal.js";
import { statusCardView, statusOutcome } from "./status.js";                   // V5
import { draftCardView, draftsSummary, draftsBusy, draftsWaiting, fileLineView, cardsOnly, ilLine } from "./drafts.js";
import { planCardView } from "./plans.js";                                       // GM6: a plan that stopped working
import { OPOLL_MS, OPOLL_IDLE_MS, offersSummary, offersChip, offerCardView, sendView, offerCard, offersBusy, offersOpen, openFrom, partnerOf }
  from "./offers.js";                                                          // T2
import { initBets } from "./bets_ui.js";                                       // BT1: bets on the lines

const $ = (id) => document.getElementById(id);
const HISTORY = 100;          // turns shown when the chat opens
const QUIET_MS = 120000;      // no word from the stream for this long: stop and say so
const SEEN = "gm-chat-seen";  // set once he has set up or signed in on this phone: sign-in first next time

let cfg = { managers: [], hub: null };
let me = null;                // { manager, token, key }
let turns = [];               // [{ role: "user" | "assistant", text }]
let today = { messages: 0, cap: 40 };
let month = null;             // FX7 (D3): {used, cap} dollars of his month, from /history and each answer's cost
let starters = [];
let slots = null;             // each manager's hub colour (the snapshot's league.slots): his chart series
let busy = false;
let chat = { id: null, title: "", stored: false };   // the open chat; stored: the Worker has it
let lastAt = null;            // the open chat's last stored message (ISO): the 6-hour rule on coming back
let pricing = { left: null, cap: 3 };   // GP1: his pricings today (the Worker's count)
let jobs = [];                // GP1: his pricings not yet delivered (running, or back and waiting)
let pollT = null;
const delivering = new Set();
const READ_WAITS_MS = [3000, 10000];   // D12: between tries at a pricing's read
const mviews = new Map();     // GM4: the Worker's view of each of his moves, by id
const moveEls = new Map();    // GM4: mid -> [card, box] on screen
const mstoring = new Set();   // GM4: outcomes being stored
let mpollT = null;
let drafts = [];              // ID1: his drafted injury entries (the Worker's views), newest first; ID2: his flag cards too
let draftsDrawn = false;      // ID2: the hub's "In your GM" link (#cards) opens the cards on the first draw
let rulings = [];             // FX7 (D1): the commissioner's: moves the ledger refused, waiting for his ruling
let plans = [];               // GM6: his ledger entries that no longer hold (the engine's re-check; his own only)
let offers = [];              // T2: his trade offers, sent and received (the Worker's views), newest first
let offersLive = false;       // T2: TRADES_LIVE is on for him (/offer_status)
// BT1: his bets (bets_ui.js), while BETS_LIVE is on for him (/bet_status): the slip, the cards, the hub's #bet= link
const bets = initBets({ $: (id) => $(id), el: (...a) => el(...a), api: (...a) => api(...a), who: () => me,
  signOut: (t) => signOut(t) });
let opollT = null;
const sendEls = new Map();    // T2: job -> [his trade result card, its footer]
const offerChatEls = new Map();   // T2: offer id -> [the "offer" card in this chat, its box]
const posting = new Set();    // T2: received offers being put in his chat
const now = () => Date.now();

class ApiError extends Error {
  constructor(status, message) { super(message); this.status = status; }
}

const sentence = (s) => {
  s = String(s || "").trim();
  if (!s) return "";
  return s.charAt(0).toUpperCase() + s.slice(1) + (/[.!?]$/.test(s) ? "" : ".");
};

// ------------------------------------------------------------ the phone's record

const DB = "gm-chat", STORE = "session", KEY = "me", CHAT = "chat";

function idb() {
  return new Promise((resolve, reject) => {
    const r = indexedDB.open(DB, 1);
    r.onupgradeneeded = () => r.result.createObjectStore(STORE);
    r.onsuccess = () => resolve(r.result);
    r.onerror = () => reject(r.error);
  });
}

async function idbDo(mode, fn) {
  const db = await idb();
  try {
    return await new Promise((resolve, reject) => {
      const tx = db.transaction(STORE, mode);
      const req = fn(tx.objectStore(STORE));
      tx.oncomplete = () => resolve(req ? req.result : undefined);
      tx.onerror = tx.onabort = () => reject(tx.error);
    });
  } finally { db.close(); }
}

const saveSession = async (s) => { try { await idbDo("readwrite", (st) => st.put(s, KEY)); return true; } catch { return false; } };
const loadSession = async () => { try { return (await idbDo("readonly", (st) => st.get(KEY))) || null; } catch { return null; } };
const dropSession = async () => {
  try { await idbDo("readwrite", (st) => { st.delete(CHAT); return st.delete(KEY); }); } catch { /* nothing kept */ }
};
const saveChatId = async (id) => { try { await idbDo("readwrite", (st) => st.put(id, CHAT)); } catch { /* opens the newest next time */ } };
const loadChatId = async () => { try { return (await idbDo("readonly", (st) => st.get(CHAT))) || null; } catch { return null; } };
const seen = () => { try { return localStorage.getItem(SEEN) === "1"; } catch { return false; } };
const markSeen = () => { try { localStorage.setItem(SEEN, "1"); } catch { /* fine */ } };

// ------------------------------------------------------------ the Worker

async function api(path, body) {
  let r;
  try {
    r = await fetch(path, { method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body), credentials: "omit", cache: "no-store" });
  } catch { throw new ApiError(0, "No connection. Try again."); }
  let j = null;
  try { j = await r.json(); } catch { /* not JSON */ }
  if (!r.ok) throw new ApiError(r.status, sentence(j?.error) || `Something went wrong (${r.status}).`);
  return j || {};
}

async function readEvents(stream, on) {
  const rd = stream.getReader(), dec = new TextDecoder();
  let buf = "";
  for (;;) {
    const { value, done } = await rd.read();
    if (done) break;
    buf += dec.decode(value, { stream: true });
    let i;
    while ((i = buf.indexOf("\n\n")) >= 0) {
      const block = buf.slice(0, i);
      buf = buf.slice(i + 2);
      let ev = "message", data = "";
      for (const line of block.split("\n")) {
        if (line.startsWith("event:")) ev = line.slice(6).trim();
        else if (line.startsWith("data:")) data += line.slice(5).trim();
      }
      let d;
      try { d = JSON.parse(data || "{}"); } catch { continue; }
      on(ev, d);
    }
  }
}

// ------------------------------------------------------------ views

function show(v) {
  for (const n of ["load", "setup", "signin", "chat"]) $("v-" + n).hidden = n !== v;
  $("dots").hidden = v !== "chat";
  closeMenu();
  if (v !== "chat") $("chats").hidden = true;
  if (v === "setup" || v === "signin") { $("ttl").textContent = "Your GM"; $("sub").hidden = true; }
}

function setTitle() {
  $("ttl").textContent = `${me.manager}'s GM`;
  $("sub").textContent = chat.title || "";
  $("sub").hidden = !chat.title;
}

function setHub() {
  if (typeof cfg.hub !== "string" || !/^https:\/\//.test(cfg.hub)) return;
  $("hub").href = me ? `${cfg.hub}#/teams/${encodeURIComponent(me.manager)}/front` : cfg.hub;
}

function buildWho() {
  const who = $("who");
  who.textContent = "";
  cfg.managers.forEach((m, i) => {
    const b = document.createElement("button");
    b.type = "button";
    b.textContent = m;
    b.setAttribute("aria-pressed", String(i === 0));
    b.addEventListener("click", () => {
      for (const x of who.children) x.setAttribute("aria-pressed", String(x === b));
    });
    who.append(b);
  });
}

const chosen = () => [...$("who").children].find((b) => b.getAttribute("aria-pressed") === "true")?.textContent || null;

function el(tag, cls, text) {
  const e = document.createElement(tag);
  if (cls) e.className = cls;
  if (text !== undefined) e.textContent = text;
  return e;
}

function meEl(text) { return el("div", "me", text); }

function himEl(text) {
  const e = el("div", "him");
  e.innerHTML = render(text);          // render() escapes everything first
  drawCharts(e, text, true);
  return e;
}

function chartError(fig, why) {
  fig.textContent = "";
  fig.append(el("p", "gmerr", `A chart couldn't be drawn: ${why}.`));
}

// Fill each chart placeholder from its block. final: the answer is whole (an unclosed block was cut off).
function drawCharts(box, text, final) {
  const figs = box.querySelectorAll("figure.gmchart");
  const blocks = chartBlocks(text);
  figs.forEach((fig, i) => {
    const b = blocks[i];
    if (!b) return;
    if (i >= MAX_CHARTS) return chartError(fig, `at most ${MAX_CHARTS} charts an answer`);
    if (!b.closed) {
      if (final) chartError(fig, "it was cut off");
      else fig.append(el("p", "gmwait", "Drawing the chart…"));
      return;
    }
    let spec;
    try { spec = JSON.parse(b.json); } catch { return chartError(fig, "its numbers weren't readable"); }
    const v = validate(spec);
    if (!v.ok) return chartError(fig, v.reason);
    const c = v.spec;
    const width = Math.max(260, Math.min(640, (box.clientWidth || 360) - 28));
    const doc = new DOMParser().parseFromString(chartSvg(c, width, slots), "image/svg+xml");
    if (doc.documentElement.nodeName !== "svg" || doc.getElementsByTagName("parsererror").length) {
      return chartError(fig, "this phone couldn't draw it");
    }
    if (c.title) fig.append(el("figcaption", "gmcap", c.title));
    fig.append(document.importNode(doc.documentElement, true));
    if (c.note) fig.append(el("p", "gmnote", c.note));
    const t = tableOf(c);                // every value as text: a phone can't hover the marks
    const d = el("details", "gmdata");
    d.append(el("summary", null, "Numbers"));
    const tbl = el("table");
    const hr = el("tr");
    for (const h of t.head) hr.append(el("th", null, h));
    tbl.append(hr);
    for (const r of t.rows) {
      const tr = el("tr");
      for (const x of r) tr.append(el("td", null, x));
      tbl.append(tr);
    }
    for (const [a, b] of t.foot || []) {   // the reference line (GC1: its label may not fit on the chart)
      const tr = el("tr", "gmref");
      const td = el("td", null, b);
      if (t.head.length > 2) td.colSpan = t.head.length - 1;
      tr.append(el("td", null, a), td);
      tbl.append(tr);
    }
    d.append(tbl);
    fig.append(d);
  });
}

function thinkingEl() {
  const e = el("div", "him think");
  e.setAttribute("aria-label", "Thinking");
  e.append(el("i"), el("i"), el("i"), el("span", "tlabel", "Thinking…"));
  return e;
}

function helloEl() {
  const box = el("div", "hello");
  const p = el("p");
  p.append(el("b", null, `Hi ${me.manager}.`),
    document.createTextNode(" I work for you only, and I use the latest run's numbers. Ask me anything about your team or the league."));
  const qs = el("div", "qs");
  for (const q of starters) {
    const b = el("button", "chipq", q);
    b.type = "button";
    b.addEventListener("click", () => ask(q));
    qs.append(b);
  }
  box.append(p, qs);
  return box;
}

function note(text, cls = "cap") {
  $("msgs").append(el("div", cls, text));
  scrollEnd(true);
}

function nearEnd() {
  const m = $("msgs");
  return m.scrollHeight - m.scrollTop - m.clientHeight < 80;
}

function scrollEnd(force = false) {
  const m = $("msgs");
  if (force || nearEnd()) m.scrollTop = m.scrollHeight;
}

function setUsed() {
  $("used").textContent = `${today.messages} of ${today.cap} today`;
  // D3: the month's budget runs out first for someone who asks a lot: said once it's under half
  const left = month && month.cap > 0 ? Math.max(0, 1 - month.used / month.cap) : null;
  const e = $("mleft");
  if (!e) return;
  e.hidden = left === null || left >= 0.5;
  e.textContent = e.hidden ? "" : left > 0 ? `${pctOf(left)} of this month's GM budget left` : "This month's GM budget is used up: back on the 1st";
}

// The day's count, the month and the run, as the Worker has them now.
function takeDay(h) {
  const n = (v, d) => (Number.isFinite(Number(v)) && v !== null && v !== undefined ? Number(v) : d);
  today = { messages: n(h.today?.messages, 0), cap: n(h.today?.cap, 40) };
  month = h.month && Number.isFinite(Number(h.month.cap)) ? { used: n(h.month.used, 0), cap: Number(h.month.cap) } : null;
  if (h.pricings && Number.isFinite(Number(h.pricings.cap))) pricing = { left: Number(h.pricings.left), cap: Number(h.pricings.cap) };
  $("run").textContent = h.run ? `As of ${h.run}` : "";
}

// E6: a page left open keeps yesterday's count and an old run: read again on coming back, and before saying "no more
// today". Nothing changes when the Worker can't be reached.
async function refreshDay() {
  if (!me) return;
  const who = me;
  try {
    const h = await api("/history", { manager: who.manager, token: who.token, limit: 1 });
    if (me !== who) return;
    takeDay(h);
    if (Array.isArray(h.starters)) starters = h.starters.map(String).slice(0, 3);
    setUsed();
    setLeft();
  } catch { /* the page keeps what it has */ }
}

function renderAll(lost = 0) {
  const m = $("msgs");
  m.textContent = "";
  if (lost) m.append(el("div", "cap", `${lost} older message${lost > 1 ? "s" : ""} couldn't be opened.`));
  proposeEls.clear();
  moveEls.clear();
  sendEls.clear();              // T2
  offerChatEls.clear();
  if (!turns.length) m.append(helloEl());
  for (const t of turns) {
    const c = t.role === "assistant" ? parseCard(t.text) : null;     // GP1: a pricing card
    m.append(t.role === "user" ? meEl(t.text) : c ? cardEl(c) : himEl(t.text));
  }
  for (const j of jobs) showPending(j);
  setUsed();
  setLeft();
  scrollEnd(true);
}

// ------------------------------------------------------------ open the chat

// The page opening (a saved sign-in, or just signed in): the chat open last on this phone, or his newest.
async function openChat() {
  show("load");
  setHub();
  const saved = await loadChatId();
  return loadChat(isChatId(saved) ? saved : null, true);
}

// One chat's turns. id null: his newest chat (or a new one when he has none). onOpen: the page is opening,
// so a chat whose last message is more than FRESH_AFTER_HOURS old gives way to a new one.
async function loadChat(id, onOpen = false, noPoll = false) {
  let h;
  try {
    h = await api("/history", { manager: me.manager, token: me.token, limit: HISTORY, ...(id ? { chat_id: id } : {}) });
  } catch (e) {
    if (e.status === 401) return signOut("Your passphrase changed. Sign in again.");
    show("chat");                         // a lockout (429) or no connection: keep the sign-in, say why
    chat = { id: id || newChatId(), title: "", stored: false };
    setTitle();
    turns = [];
    $("msgs").textContent = "";
    note(e.message);
    return;
  }
  takeDay(h);
  starters = Array.isArray(h.starters) ? h.starters.map(String).slice(0, 3) : [];
  slots = h.slots && typeof h.slots === "object" && !Array.isArray(h.slots) ? h.slots : null;
  const raw = (Array.isArray(h.turns) ? h.turns : []).filter((t) => t && (t.role === "user" || t.role === "assistant"));
  if (onOpen && raw.length && needsFresh(raw[raw.length - 1].ts, now())) return startNew(false);
  lastAt = raw.length ? raw[raw.length - 1].ts : null;
  const cid = isChatId(h.chat_id) ? h.chat_id : (id || newChatId());
  turns = [];
  let lost = 0;
  for (const t of raw) {
    try { turns.push({ role: t.role, text: await open(me.key, t.iv, t.ct, aadFor(me.manager, t.role)) }); } catch { lost++; }
  }
  const c = h.chat && typeof h.chat === "object" ? h.chat : null;
  chat = { id: cid, title: c ? await openTitle(me.key, me.manager, cid, c.title_iv, c.title_ct) : "", stored: !!c || raw.length > 0 };
  await saveChatId(cid);
  show("chat");
  setTitle();
  renderAll(lost);
  takeAsk();                    // R2a: the hub's trade, into the box (never sent)
  if (!noPoll) poll();          // GP1: running pricings, and any that came back while he was away
  mpoll();                      // GM4: his moves' checks and Confirm cards
  opoll();                      // T2: his trade offers
  bets.poll();                  // BT1: his bets
  bets.takeHash();              // BT1: the hub's Bet link opens the slip (never sends)
}

// A new, empty chat: the hello and the starter questions. The Worker keeps it from its first answer on.
async function startNew(focus = true) {
  chat = { id: newChatId(), title: "", stored: false };
  turns = [];
  lastAt = null;
  await saveChatId(chat.id);
  show("chat");
  setTitle();
  renderAll();
  if (focus) $("ta").focus({ preventScroll: true });
  takeAsk();                    // R2a
  poll();
  mpoll();
  opoll();
  bets.poll();                  // BT1
  bets.takeHash();
}

async function signOut(message = "") {
  await dropSession();
  me = null; turns = []; chat = { id: null, title: "", stored: false };
  clearTimeout(pollT); pollT = null; jobs = []; pricing = { left: null, cap: 3 };
  clearTimeout(mpollT); mpollT = null; mviews.clear(); plans = []; drawPlans();         // GM6
  rulings = []; drawRulings(); month = null;
  clearTimeout(opollT); opollT = null; offers = []; offersLive = false; drawOffers();   // T2
  bets.clear();                                                                       // BT1
  if (!cfg.managers.length) {               // /config didn't answer at load: the names are needed now
    const c = await loadConfig();
    if (c) { cfg = c; buildWho(); }
  }
  setHub();
  $("sp").value = "";
  $("signErr").textContent = message;
  show("signin");
}

// ------------------------------------------------------------ ask


// R2a: the hub's "Price it in your GM ›" (#ask=<text>): the text goes into the box ONCE, the first time his chat
// opens, and the address loses the fragment. Never sent: Send stays his tap (a pricing is one of his day's 3).
let askTaken = false;
function takeAsk() {
  if (askTaken) return;
  const t = askFromHash(globalThis.location?.hash);
  if (t === null) return;
  askTaken = true;
  $("ta").value = t;
  setSend();
  try { globalThis.history?.replaceState(null, "", `${globalThis.location.pathname || ""}${globalThis.location.search || ""}`); }
  catch { /* the fragment stays; the box is filled once all the same */ }
}

function setSend() {
  const ta = $("ta");
  ta.style.height = "auto";
  ta.style.height = Math.min(ta.scrollHeight, 120) + "px";
  $("send").disabled = busy || !ta.value.trim();
}

// One answer from /chat, streamed into bubble (GP1: shared by a question and the GM's read of a pricing).
// onPropose(p): the GM proposed a pricing (the confirm card goes under the bubble). count: the message
// counts against the day's (a read doesn't). Returns {answer, stop, done, failed, status, paint}.
async function stream(body, bubble, { onPropose = null, onMove = null, onJournal = null, onStatus = null, count = true } = {}) {
  let answer = "", stop = null, done = false, failed = null, frame = 0, status = "", errStatus = 0;
  const paint = (final = false) => {
    frame = 0;
    const end = nearEnd();
    bubble.className = "him";
    bubble.removeAttribute("aria-label");
    bubble.innerHTML = render(answer);
    drawCharts(bubble, answer, final);
    if (status && !final) bubble.append(el("span", "note live", status));   // a lookup mid-answer
    if (end) scrollEnd(true);
  };
  const say = (s) => {                  // "Thinking…" / "Looking up Franz Wagner…"
    status = s;
    if (!answer) { const l = bubble.querySelector(".tlabel"); if (l) l.textContent = s; bubble.setAttribute("aria-label", s); }
    else if (!frame) frame = requestAnimationFrame(() => paint());
  };
  try {
    let r;
    const ctl = new AbortController();
    let quiet = setTimeout(() => ctl.abort(), QUIET_MS);
    const heard = () => { clearTimeout(quiet); quiet = setTimeout(() => ctl.abort(), QUIET_MS); };
    try {
      r = await fetch("/chat", { method: "POST", headers: { "Content-Type": "application/json" }, credentials: "omit",
        cache: "no-store", signal: ctl.signal, body: JSON.stringify(body) });
    } catch { clearTimeout(quiet); throw new ApiError(0, ctl.signal.aborted ? "No answer came back. Try again." : "No connection. Try again."); }
    if (!r.ok || !r.body) {
      clearTimeout(quiet);
      let j = null;
      try { j = await r.json(); } catch { /* not JSON */ }
      throw new ApiError(r.status, sentence(j?.error) || `Something went wrong (${r.status}).`);
    }
    if (count) { today.messages++; setUsed(); }
    try {
      await readEvents(r.body, (ev, d) => {
        heard();
        if (ev === "text" && typeof d.t === "string") {
          answer += clean(d.t);           // GP1: model text can never carry a card's mark
          status = "";
          if (!frame) frame = requestAnimationFrame(() => paint());
        } else if (ev === "status") {
          if (typeof d.lookup === "string" && d.lookup) say(d.lookup.slice(0, 80) + "…");
          else if (d.thinking) say("Thinking…");
        } else if (ev === "propose") {
          if (onPropose && d && isChatId(d.pid) && typeof d.moves === "string") onPropose(d);
        } else if (ev === "move") {           // GM4: a move's check started: its card goes under the answer
          if (onMove && d && isChatId(d.mid) && typeof d.text === "string") onMove(d);
        } else if (ev === "journal") {        // GM5: a journal line for his Save: its card goes under the answer
          if (onJournal && d && isChatId(d.mid) && typeof d.text === "string") onJournal(d);
        } else if (ev === "teamstatus") {     // V5: his team status for his Save: its card goes under the answer
          if (onStatus && d && isChatId(d.mid) && typeof d.text === "string" && typeof d.status === "string") onStatus(d);
        } else if (ev === "betslip") {        // BT1: his GM filled in a bet slip: it opens at the top; only his Send proposes
          if (d && typeof d.market === "string") bets.openSlip(d);
        } else if (ev === "done") {
          stop = d.stop_reason || null; done = true;
          if (month && Number.isFinite(d.cost_usd)) { month.used += d.cost_usd; setUsed(); }     // D3
        }
        else if (ev === "error") failed = sentence(d.error) || "The answer stopped early. Try again.";
      });
    } catch {
      failed = failed || (ctl.signal.aborted ? "The answer took too long. Try again." : "The connection dropped. Try again.");
    } finally { clearTimeout(quiet); }
    if (!failed && !done) failed = "The connection dropped. Try again.";    // no "done": never saved as whole
    if (!failed && !answer.trim()) failed = "No answer came back. Try again.";
  } catch (e) {
    failed = e.message || "Something went wrong.";
    errStatus = e.status || 0;
  }
  if (frame) { cancelAnimationFrame(frame); frame = 0; }
  return { answer, stop, done, failed, errStatus, paint: (final) => { status = ""; paint(final); } };
}

// The GM sees a card as plain text, never its JSON (pricing.js cardText).
const forModel = (t) => {
  const c = t.role === "assistant" ? parseCard(t.text) : null;
  return c ? { role: "assistant", text: cardText(c) } : t;
};

async function sealTurns(who, list) {
  const sealed = [];
  for (const [role, t] of list) sealed.push({ role, ...(await seal(who.key, t, aadFor(who.manager, role))) });
  return sealed;
}

async function ask(raw) {
  const text = String(raw || "").trim();
  if (!text || busy || !me) return;
  if (today.messages >= today.cap) await refreshDay();      // E6: the count may be yesterday's
  if (busy || !me) return;
  if (today.messages >= today.cap) { note(`That's today's ${today.cap} messages. More after midnight Pacific.`); return; }
  busy = true;
  $("ta").value = "";
  setSend();
  $("msgs").querySelector(".hello")?.remove();
  const mine = meEl(text);
  const bubble = thinkingEl();
  $("msgs").append(mine, bubble);
  scrollEnd(true);

  const who = me, open0 = chat;           // the open chat: only its turns go with the question
  const prior = fitTurns(turns.map(forModel), text, who.manager, who.token);
  let proposed = null, propEl = null;
  const r = await stream({ manager: who.manager, token: who.token, chat_id: open0.id, turns: prior, message: text }, bubble, {
    onPropose: (d) => {                   // GP1: the confirm card, under the GM's answer
      if (proposed) return;
      proposed = { kind: "propose", pid: d.pid, moves: String(d.moves).slice(0, 400), when: String(d.when || "").slice(0, 120),
        ...(d.trade === true ? { trade: true } : {}) };          // G2: a trade's confirm card
      propEl = cardEl(proposed);
      bubble.after(propEl);
      scrollEnd();
    },
    onMove: (d) => {                      // GM4: the move card ("Checking…"), under the GM's answer
      if (proposed) return;
      proposed = { kind: "move", mid: d.mid, text: String(d.text).slice(0, 400) };
      mviews.set(d.mid, { id: d.mid, text: proposed.text, state: "checking" });
      propEl = cardEl(proposed);
      bubble.after(propEl);
      scrollEnd();
      clearTimeout(mpollT);
      mpollT = setTimeout(mpoll, MPOLL_MS);
    },
    onJournal: (d) => {                   // GM5: the journal card (Cancel / Save), under the GM's answer
      if (proposed) return;
      proposed = { kind: "journal", mid: d.mid, text: String(d.text).slice(0, 400) };
      mviews.set(d.mid, { id: d.mid, kind: "journal", text: proposed.text, state: "checked" });
      propEl = cardEl(proposed);
      bubble.after(propEl);
      scrollEnd();
    },
    onStatus: (d) => {                    // V5: the team status card (Cancel / Save), under the GM's answer
      if (proposed) return;
      proposed = { kind: "status", mid: d.mid, text: String(d.text).slice(0, 120), status: String(d.status).slice(0, 20),
        line: String(d.line || "").slice(0, 400) };
      mviews.set(d.mid, { id: d.mid, kind: "status", text: proposed.text, status: proposed.status, line: proposed.line,
        state: "checked" });
      propEl = cardEl(proposed);
      bubble.after(propEl);
      scrollEnd();
    } });
  let failed = r.failed;
  if (r.errStatus === 401 && me === who) { busy = false; setSend(); return signOut("Your passphrase changed. Sign in again."); }
  if (r.errStatus === 429 && /today/.test(failed || "")) today.messages = today.cap;
  const answer = r.answer;

  if (failed && !answer.trim()) {
    mine.remove(); bubble.remove(); propEl?.remove();
    note(failed);
    $("ta").value = text;                 // his question back in the box, to send again
  } else {
    r.paint(true);
    if (failed) bubble.append(el("span", "note", `Cut off: ${failed}`));
    else if (r.stop === "max_tokens") bubble.append(el("span", "note", "Cut off: too long. Ask for a shorter answer."));
    if (!failed && me === who && chat === open0) {   // still the same sign-in (review 12-02) and chat
      const add = [["user", text], ["assistant", answer]];
      if (proposed) add.push(["assistant", cardTurn(proposed)]);
      for (const [role, t] of add) turns.push({ role, text: t });
      try {
        const body = { manager: who.manager, token: who.token, chat_id: open0.id, turns: await sealTurns(who, add) };
        // a chat's first store makes it, titled with its first question (sealed here, like the turns)
        const title = open0.stored ? "" : titleOf(turns.find((t) => t.role === "user")?.text || text);
        if (title) body.title = await sealTitle(who.key, who.manager, open0.id, title);
        await api("/store", body);
        if (chat === open0) lastAt = new Date(now()).toISOString();
        if (!open0.stored) { open0.stored = true; open0.title = title; if (chat === open0 && me === who) setTitle(); }
      } catch { bubble.append(el("span", "note", "Not saved to your history.")); }
    }
  }
  busy = false;
  setSend();
  scrollEnd();
  if (jobs.some((j) => !live(j))) poll();   // GP1: a pricing came back while he was asking
}

// ------------------------------------------------------------ pricing (GP1)

const live = (j) => j.state === "pending" || j.state === "running";

const capOf = (v) => (Number.isFinite(Number(v)) && v !== null && v !== undefined ? Number(v) : 3);   // D21: 0 is 0
function setLeft() {
  const box = $("pleft");
  if (!box) return;
  const known = pricing.left !== null && pricing.left !== undefined && Number.isFinite(Number(pricing.left));
  const cap = capOf(pricing.cap), left = known ? Math.max(0, Math.min(cap, Number(pricing.left))) : cap;
  box.hidden = !known;                  // until the Worker has said (a Worker before GP1 says nothing)
  $("pleftT").textContent = counterText(left, cap);
  const dots = $("pdots");
  dots.textContent = "";
  for (let i = 0; i < cap; i++) dots.append(el("u", i < left ? null : "used"));
}

// G2: a trade's sides, a line each ("Nick gets …", "Benton gets …", "Benton drops …")
function tradeEl(moves) {
  const d = el("div", "tsides");
  for (const line of tradeSides(moves)) d.append(el("p", "mv", line));
  return d;
}
const movesEl = (moves) => (isTradeText(moves) ? tradeEl(moves) : partsEl(moves));

function partsEl(moves) {
  const p = el("p", "mv");
  for (const x of partsLayout(moves)) {          // LC1: "claim; weeks 8-10" (no space before the "; ")
    if (x.gap) p.append(document.createTextNode(x.gap));
    p.append(el("span", x.k === "add" ? "add" : x.k === "drop" ? "drop" : x.k === "il" ? "il" : "w", x.t));
  }
  p.append(document.createTextNode(" "));
  return p;
}

// What became of a proposal: a later card with its pid, or a running pricing.
function outcomeOf(pid) {
  for (let i = turns.length - 1; i >= 0; i--) {
    const c = turns[i].role === "assistant" ? parseCard(turns[i].text) : null;
    if (!c || c.pid !== pid || c.kind === "propose") continue;
    return { declined: "Not priced.", result: "Priced below.", refused: "Not priced: the engine refused it.",
      failed: "It didn't come back." }[c.kind];
  }
  if (jobs.some((j) => j.pid === pid && live(j))) return "Pricing…";
  return null;
}

function footFor(card, box) {
  box.textContent = "";
  const done = outcomeOf(card.pid);
  if (done) { box.append(el("p", "psm", done)); return; }
  const left = pricing.left === null || pricing.left === undefined ? NaN : Number(pricing.left);
  if (Number.isFinite(left) && left <= 0) { box.append(el("p", "psm", "No pricings left today. More after midnight Pacific.")); return; }
  const row = el("div", "pbtns");
  const no = el("button", "btn sec", "Not now"), go = el("button", "btn", "Price it");
  no.type = go.type = "button";
  no.addEventListener("click", () => notNow(card, box));
  go.addEventListener("click", () => priceIt(card, box));
  row.append(no, go);
  box.append(row, el("p", "psm", `Uses 1 of your ${capOf(pricing.cap)} today · ${card.trade ? `about ${TRADE_MINUTES}` : "about a minute"}`));
}

const proposeEls = new Map();   // pid -> [card, footer]
function refreshPropose() { for (const [, [c, f]] of proposeEls) footFor(c, f); }

function cardEl(c) {
  if (c.kind === "move" || c.kind === "journal" || c.kind === "status") return moveEl(c);                  // GM4, GM5, V5
  if (c.kind === "offer") return offerChatEl(c);                                                          // T2
  if (c.kind === "mdone" || c.kind === "jdone" || c.kind === "sdone") return document.createDocumentFragment();   // shown on its card
  const wrap = el("div", "gmcard");
  const box = el("div", "pcard");
  if (c.kind === "propose") {
    box.append(el("p", "ph", c.trade ? "Price this trade?" : "Price this move?"), c.trade ? tradeEl(c.moves) : partsEl(c.moves));
    if (c.when) box.append(el("p", "pwhen", c.when));
    const foot = el("div", "pfoot");
    box.append(foot);
    proposeEls.set(c.pid, [c, foot]);
    footFor(c, foot);
  } else if (c.kind === "result" && c.trade) {               // G2: the engine's trade card (its own strings)
    box.classList.add("pres", "tres");
    box.append(tradeResultEl(c));
  } else if (c.kind === "result") {
    box.classList.add("pres");
    const h = el("p", "ph", `${c.head || "Engine price"} · `);
    h.append(...partsEl(c.moves).childNodes);
    box.append(h, el("p", "pwhen", c.sub || ""));
    const tbl = el("table");
    const drawRows = (alt) => {                              // GG1: alt, the week rows as a choice changes them
      tbl.textContent = "";
      for (const [i, row] of (c.rows || []).entries()) {
        const [label, val, delta, k] = alt && alt[i] ? [row[0], ...alt[i]] : row;
        const tr = el("tr");
        const n = el("td", "n", val ? `${val} ` : "");
        if (delta) n.append(el("span", k === "up" ? "up" : k === "dn" ? "dn" : null, delta));
        tr.append(el("td", null, label), n);
        tbl.append(tr);
      }
    };
    drawRows(null);
    box.append(tbl);
    if (c.note) box.append(el("p", "psm", c.note));
    if (c.grid) box.append(gridEl(c.grid, "Your games grid \u00b7 with the move", (k) => drawRows(c.alts && c.alts[k])));   // GD1: the engine's grid
    if (c.status) box.append(el("p", "psm", c.status));     // V5 decision 13: his team status line (the engine's)
    for (const f of c.flags || []) box.append(el("span", "flag", f));
  } else if (c.kind === "refused") {
    box.append(el("p", "ph", "Not priced"), movesEl(c.moves), el("p", "preason", c.reason || ""),
      el("p", "psm", refundText(capOf(pricing.cap))));
  } else if (c.kind === "failed") {
    box.append(el("p", "ph", "Not priced"), movesEl(c.moves), el("p", "preason", failedText(capOf(pricing.cap))));
  } else return document.createDocumentFragment();          // declined: shown on its proposal
  wrap.append(box);
  return wrap;
}

// G2b (Nick 12-09): a drop or add line is the move in the big style and its "why" in the small one
// ("Benton drops X" / "the drop that costs him least (Balanced)"); a "≈ …" runner-up line and an open
// spot that waits are small. The strings are the engine's (gm_trade.move_lines); only split here.
function moveLineEls(s) {
  if (s.startsWith("\u2248") || / open spots? waits? /.test(s)) return [el("p", "small", s)];
  const m = /^(.*?): ((?:the drops? that costs? him least|his best free agents?) \(Balanced\))$/.exec(s);
  return m ? [el("p", "mv", m[1]), el("p", "small", m[2])] : [el("p", "mv", s)];
}

// G2: the trade's result card: the head and when, the two sides, the two-column table, the picks' bars with each
// slot's history, the footer. Every string is the engine's (gm_trade.card); drawn with textContent only.
function tradeResultEl(c) {
  const t = c.trade || {};
  const f = document.createDocumentFragment();
  f.append(el("p", "ph", t.head || "Trade priced"), el("p", "pwhen", c.sub || t.from || ""), tradeTableEl(t));
  const used = c.offer ? "Re-priced from your side · it didn't use one of your pricings" : nthText(c, capOf(pricing.cap));
  if (used) f.append(el("p", "psm", used));                  // a card from before 12-24 doesn't know which it was
  if (c.job && !c.offer) {                                   // T2: Send to <B>, then how the offer stands
    const foot = el("div", "ofoot");
    sendEls.set(c.job, [c, foot]);
    drawSend(c, foot);
    f.append(foot);
  }
  return f;
}

// The engine's trade card below its head: the sides, the moves, the two-column table, the picks, the footer (G2; T2:
// also an offer's card, from the receiver's side). Every string is the engine's; drawn with textContent only.
function tradeTableEl(t) {
  const f = document.createDocumentFragment();
  for (const s of t.sides || []) f.append(el("p", "mv", s));
  for (const s of t.drops || []) f.append(...moveLineEls(s));
  const tbl = el("table", "ttab");
  const hr = el("tr");
  hr.append(el("th"), ...(t.cols || []).map((x) => el("th", "n", x)));
  tbl.append(hr);
  for (const r of t.rows || []) {
    const tr = el("tr");
    tr.append(el("td", null, r.label));
    for (const x of r.cells || []) {
      const td = el("td", "n");
      if (x.v) td.append(el("span", "tv", x.v), " ");       // each number whole: "−$26" broke after its minus
      if (x.d) td.append(el("span", x.dir === "up" ? "up" : x.dir === "down" ? "dn" : null, x.d));
      if (x.noise) td.append(el("span", "tnz", " ~"));
      if (x.sub) td.append(el("span", "tsub", x.sub));
      tr.append(td);
    }
    tbl.append(tr);
  }
  f.append(tbl);
  for (const p of t.picks || []) {
    const box = el("div", "tpick");
    box.append(el("p", "tph", p.h), el("p", "psm", p.sub));
    for (const b of p.bars || []) {
      const row = el("div", "tbar");
      const lab = el("span", "tbk", b.k), track = el("span", "tbt"), fill = el("i");
      if (b.w && /^\d+(\.\d+)?%$/.test(b.w)) fill.style.width = b.w;
      track.append(fill);
      row.append(lab, track, el("span", "tbp", b.p || ""));
      box.append(row, el("p", "thist", b.h));
    }
    f.append(box);
  }
  for (const g of t.grids || []) f.append(gridEl(g.grid, g.head));     // GD1: both teams' grids, his first
  for (const x of t.foot || []) f.append(el("p", "psm", x));
  return f;
}

function pendingEl(j) {
  const wrap = el("div", "gmcard");
  wrap.dataset.job = j.id;
  const box = el("div", "pcard pend");
  const sp = el("span", "spin");
  sp.setAttribute("aria-hidden", "true");
  const t = el("div");
  const trade = j.kind === "trade" || isTradeText(j.moves);
  const h = el("p", "ph", trade ? "Pricing the trade" : "Pricing ");
  if (!trade) h.append(...partsEl(j.moves || "").childNodes);
  h.append(document.createTextNode("…"));
  t.append(h, el("p", "psm", trade ? "A few minutes. You can keep chatting; the numbers land here."
    : "About a minute. You can keep chatting; the numbers land here."));
  box.append(sp, t);
  wrap.append(box);
  return wrap;
}

function showPending(j) {
  if (!live(j) || (j.chat_id && j.chat_id !== chat.id)) return;
  if ([...$("msgs").querySelectorAll(".gmcard")].some((x) => x.dataset.job === j.id)) return;
  $("msgs").append(pendingEl(j));
  scrollEnd();
}

function removePending(id) {
  for (const x of $("msgs").querySelectorAll(".gmcard")) if (x.dataset.job === id) x.remove();
}

async function priceIt(card, foot) {
  if (!me) return;
  const who = me;
  for (const b of foot.querySelectorAll("button")) b.disabled = true;
  try {
    const r = await api("/price", { manager: who.manager, token: who.token, chat_id: chat.id, moves: card.moves, pid: card.pid,
      ...(card.trade ? { kind: "trade" } : {}) });
    if (me !== who) return;
    if (r.pricings) pricing = r.pricings;
    setLeft();
    if (r.job && isChatId(r.job.id)) { jobs.push(r.job); showPending(r.job); }
    refreshPropose();
    clearTimeout(pollT);
    pollT = setTimeout(poll, POLL_MS);
  } catch (e) {
    if (e.status === 401) return signOut("Your passphrase changed. Sign in again.");
    if (e.status === 429 && /pricings/.test(e.message)) { pricing.left = 0; setLeft(); }
    footFor(card, foot);
    foot.append(el("p", "perr", e.message));
  }
}

async function notNow(card, foot) {
  if (!me || busy) return;
  const who = me, open0 = chat;
  const d = { kind: "declined", pid: card.pid, moves: card.moves };
  turns.push({ role: "assistant", text: cardTurn(d) });
  footFor(card, foot);
  try {
    await api("/store", { manager: who.manager, token: who.token, chat_id: open0.id,
      turns: await sealTurns(who, [["assistant", cardTurn(d)]]) });
  } catch { /* shown here; the next load shows the proposal again */ }
}

// A pricing that came back: its card into its chat, the GM's read under it, both stored (encrypted),
// then acked so the Worker deletes the plain text.
async function deliver(j) {
  if (delivering.has(j.id) || busy || !me) return;
  delivering.add(j.id);
  const who = me;
  busy = true;
  setSend();
  try {
    if (j.chat_id && j.chat_id !== chat.id) {          // it was asked in another chat: open that one
      const l = await api("/chats", { manager: who.manager, token: who.token });
      if ((l.chats || []).some((c) => c.id === j.chat_id)) { busy = false; await loadChat(j.chat_id, false, true); busy = true; }
    }
    if (me !== who) return;
    removePending(j.id);
    const moves = String(j.moves || "");
    const trade = j.kind === "trade" || isTradeText(moves);        // G2
    const card = j.state === "done" ? (trade ? tradeResultCard(j.result, moves, j.pid, j.id, j.offer || null, j)
      : resultCard(j.result, moves, j.pid, j.id))
      : j.state === "refused" ? { kind: "refused", pid: j.pid, job: j.id, moves, reason: refusalReason(j.result?.summary) }
        : { kind: "failed", pid: j.pid, job: j.id, moves };
    const target = chat;
    $("msgs").querySelector(".hello")?.remove();
    $("msgs").append(cardEl(card));
    scrollEnd(true);
    turns.push({ role: "assistant", text: cardTurn(card) });
    const add = [["assistant", cardTurn(card)]];
    refreshPropose();
    if (card.kind !== "failed") {                       // the GM's read: not one of the day's messages
      const bubble = thinkingEl();
      $("msgs").append(bubble);
      scrollEnd(true);
      const prior = fitTurns(turns.map(forModel), "", who.manager, who.token);
      let r = null;
      for (let i = 0; ; i++) {                          // D12: Anthropic was busy: the Worker lets it be asked again
        r = await stream({ manager: who.manager, token: who.token, turns: prior, price_read: j.id }, bubble, { count: false });
        if (r.answer.trim() || r.errStatus === 401 || r.errStatus === 429 || i >= READ_WAITS_MS.length || me !== who) break;
        await new Promise((ok) => setTimeout(ok, READ_WAITS_MS[i]));
      }
      if (r.answer.trim()) {
        r.paint(true);
        if (r.failed) bubble.append(el("span", "note", `Cut off: ${r.failed}`));
        else { turns.push({ role: "assistant", text: r.answer }); add.push(["assistant", r.answer]); }
      } else {
        bubble.remove();
        note("Your GM couldn't read this one just now. Ask about it when you like.");
      }
    }
    if (me !== who) return;
    const body = { manager: who.manager, token: who.token, chat_id: target.id, turns: await sealTurns(who, add) };
    const title = target.stored ? "" : titleOf(trade ? `Trade: ${moves.replace(/:.*$/, "").replace(/\s+trades?\s+/i, " and ").trim()}`
      : `Price ${moves.replace(/^[^:]*:\s*/, "")}`);
    if (title) body.title = await sealTitle(who.key, who.manager, target.id, title);
    await api("/store", body);
    if (!target.stored) { target.stored = true; target.title = title; if (chat === target) setTitle(); }
    if (chat === target) lastAt = new Date(now()).toISOString();
    await api("/price_ack", { manager: who.manager, token: who.token, job: j.id });
    jobs = jobs.filter((x) => x.id !== j.id);
  } catch (e) {
    if (e.status === 401) { busy = false; return signOut("Your passphrase changed. Sign in again."); }
    note(`A pricing came back but couldn't be saved: ${e.message}`);
  } finally {
    busy = false;
    setSend();
  }
}

// His pricings: the counter, the running ones' cards, and any that came back. Every 10 s while one runs;
// on opening a chat and on coming back to the page.
async function poll() {
  clearTimeout(pollT);
  pollT = null;
  if (!me) return;
  const who = me;
  let r;
  try { r = await api("/price_status", { manager: who.manager, token: who.token }); } catch (e) {
    if (e.status === 401) return signOut("Your passphrase changed. Sign in again.");
    pollT = setTimeout(poll, POLL_MS * 3);
    return;
  }
  if (me !== who) return;
  if (r.pricings) { pricing = r.pricings; setLeft(); }
  jobs = (Array.isArray(r.jobs) ? r.jobs : []).filter((j) => j && isChatId(j.id) && typeof j.state === "string");
  for (const j of jobs) if (live(j)) showPending(j);
  refreshPropose();
  for (const j of jobs.filter((x) => !live(x))) {
    if (busy) break;
    await deliver(j);
  }
  if (jobs.some(live)) pollT = setTimeout(poll, POLL_MS);
}

// ------------------------------------------------------------ moves through the GM (GM4)

const moveDone = (mid) => {
  for (let i = turns.length - 1; i >= 0; i--) {
    const c = turns[i].role === "assistant" ? parseCard(turns[i].text) : null;
    if (c && (c.kind === "mdone" || c.kind === "jdone" || c.kind === "sdone") && c.mid === mid) return c;
  }
  return null;
};
// a later move card with the same text: he checked it again below
const checkedAgain = (card) => {
  let after = false;
  for (const t of turns) {
    const c = t.role === "assistant" ? parseCard(t.text) : null;
    if (!c || c.kind !== "move") continue;
    if (c.mid === card.mid) { after = true; continue; }
    if (after && moveBody(c.text) === moveBody(mviews.get(card.mid)?.text || card.text)) return true;
  }
  return false;
};

function moveEl(c) {
  const wrap = el("div", "gmcard");
  wrap.dataset.mid = c.mid;
  const box = el("div", "pcard mcard");
  wrap.append(box);
  moveEls.set(c.mid, [c, box]);
  drawMove(c, box);
  return wrap;
}

function drawMove(c, box, err = "") {
  const v = mviews.get(c.mid) || null;
  const view = c.kind === "journal" ? journalCardView(c, v, moveDone(c.mid), Date.now() / 1000)      // GM5
    : c.kind === "status" ? statusCardView(c, v, moveDone(c.mid), Date.now() / 1000)                // V5
    : moveCardView(c, v, moveDone(c.mid), Date.now() / 1000, checkedAgain(c));
  box.textContent = "";
  box.className = `pcard mcard${view.spin ? " pend" : ""}${view.tone ? ` m${view.tone}` : ""}`;
  if (view.spin) { const sp = el("span", "spin"); sp.setAttribute("aria-hidden", "true"); box.append(sp); }
  const t = el("div");
  t.append(el("p", "ph", view.head));
  if (c.kind === "status") { if (view.text) t.append(el("p", "mv", view.text)); }                 // V5
  else if (c.kind === "journal" || /^Trade block:/.test(view.text)) t.append(el("p", "mv", view.text));
  else t.append(partsEl(view.text));
  if (view.line) t.append(el("p", "pwhen", view.line));
  if (view.reason) t.append(el("p", "preason", view.reason));
  if (view.note) t.append(el("p", "psm", view.note));
  if (view.buttons.length) {
    const row = el("div", "pbtns");
    for (const b of view.buttons) {
      const [label, cls, fn] = { cancel: ["Cancel", "btn sec", cancelMove], confirm: ["Confirm", "btn", confirmMove],
        again: ["Check again", "btn sec", checkAgain], save: ["Save", "btn", c.kind === "status" ? saveStatus : saveJournal] }[b];
      const x = el("button", cls, label);
      x.type = "button";
      x.addEventListener("click", () => fn(c, box));
      row.append(x);
    }
    t.append(row);
  }
  if (err) t.append(el("p", "perr", err));
  box.append(t);
}

function redrawMoves() { for (const [, [c, box]] of moveEls) drawMove(c, box); }

// How a move ended, stored once in its chat (encrypted), so the card and the GM keep it.
async function storeOutcome(c, v) {
  const out = c.kind === "journal" ? journalOutcome(c, v) : c.kind === "status" ? statusOutcome(c, v) : moveOutcome(c, v);
  if (!me || !newOutcome(moveDone(c.mid), out) || mstoring.has(c.mid)) return;
  if (!turns.some((t) => t.role === "assistant" && parseCard(t.text)?.mid === c.mid)) return;   // not this chat's
  mstoring.add(c.mid);
  const who = me, open0 = chat;
  turns.push({ role: "assistant", text: cardTurn(out) });
  try {
    await api("/store", { manager: who.manager, token: who.token, chat_id: open0.id,
      turns: await sealTurns(who, [["assistant", cardTurn(out)]]) });
  } catch { /* the card shows it; the next load asks the Worker again */ }
  mstoring.delete(c.mid);
}

async function confirmMove(c, box) {
  if (!me) return;
  const who = me;
  for (const b of box.querySelectorAll("button")) b.disabled = true;
  try {
    const r = await api("/move_confirm", { manager: who.manager, token: who.token, move: c.mid });
    if (me !== who) return;
    if (r.move) mviews.set(c.mid, r.move);
    drawMove(c, box);
    await storeOutcome(c, r.move);
    clearTimeout(mpollT);                                    // G3c: until it's queued; D1: a move, until the ledger has it
    mpollT = setTimeout(mpoll, r.move?.kind === "queue" ? MPOLL_MS : MPOLL_IDLE_MS);
  } catch (e) {
    if (e.status === 401) return signOut("Your passphrase changed. Sign in again.");
    await mpoll(true);
    drawMove(c, box, e.message);
  }
}

// GM5: his Save on a journal card: the receipt; the next run writes the line (polled until it says Saved).
async function saveJournal(c, box) {
  if (!me) return;
  const who = me;
  for (const b of box.querySelectorAll("button")) b.disabled = true;
  try {
    const r = await api("/journal_save", { manager: who.manager, token: who.token, move: c.mid });
    if (me !== who) return;
    if (r.move) mviews.set(c.mid, r.move);
    drawMove(c, box);
    clearTimeout(mpollT);
    mpollT = setTimeout(mpoll, MPOLL_MS);
  } catch (e) {
    if (e.status === 401) return signOut("Your passphrase changed. Sign in again.");
    await mpoll(true);
    drawMove(c, box, e.message);
  }
}

// V5: his Save on a team status card: the receipt; the next run writes it (polled until it says Saved).
async function saveStatus(c, box) {
  if (!me) return;
  const who = me;
  for (const b of box.querySelectorAll("button")) b.disabled = true;
  try {
    const r = await api("/status_save", { manager: who.manager, token: who.token, move: c.mid });
    if (me !== who) return;
    if (r.move) mviews.set(c.mid, r.move);
    drawMove(c, box);
    clearTimeout(mpollT);
    mpollT = setTimeout(mpoll, MPOLL_MS);
  } catch (e) {
    if (e.status === 401) return signOut("Your passphrase changed. Sign in again.");
    await mpoll(true);
    drawMove(c, box, e.message);
  }
}

async function cancelMove(c, box) {
  if (!me) return;
  const who = me;
  for (const b of box.querySelectorAll("button")) b.disabled = true;
  try {
    const r = await api("/move_cancel", { manager: who.manager, token: who.token, move: c.mid });
    if (me !== who) return;
    if (r.move) mviews.set(c.mid, r.move);
    drawMove(c, box);
    await storeOutcome(c, r.move);
  } catch (e) {
    if (e.status === 401) return signOut("Your passphrase changed. Sign in again.");
    drawMove(c, box, e.message);
  }
}

// The same move, checked again (the Worker keeps its text): a new card at the end of the chat.
async function checkAgain(c, box) {
  if (!me || busy) return;
  const who = me, open0 = chat;
  for (const b of box.querySelectorAll("button")) b.disabled = true;
  try {
    const r = await api("/move_check", { manager: who.manager, token: who.token, move: c.mid, chat_id: open0.id });
    if (me !== who || !r.move || !isChatId(r.move.id)) return;
    const card = { kind: "move", mid: r.move.id, text: String(r.move.text || c.text).slice(0, 400) };
    mviews.set(card.mid, r.move);
    turns.push({ role: "assistant", text: cardTurn(card) });
    $("msgs").append(cardEl(card));
    drawMove(c, box);
    scrollEnd(true);
    clearTimeout(mpollT);
    mpollT = setTimeout(mpoll, MPOLL_MS);
    await api("/store", { manager: who.manager, token: who.token, chat_id: open0.id,
      turns: await sealTurns(who, [["assistant", cardTurn(card)]]) });
  } catch (e) {
    if (e.status === 401) return signOut("Your passphrase changed. Sign in again.");
    drawMove(c, box, e.message);
  }
}

// ID1: his drafted injury entries, a line at the top of his chat that opens into the cards (the commissioner's only).
function drawDrafts(err = {}) {
  const box = $("drafts");
  if (!box) return;
  const cards = cardsOnly(drafts), file = fileLineView(drafts), il = ilLine(cards);                     // AF3, IW2
  const head = draftsSummary(cards);
  if (!head && !file) { box.hidden = true; box.textContent = ""; return; }
  const first = !draftsDrawn;
  draftsDrawn = true;
  const wasOpen = box.querySelector("details")?.open ?? false;
  box.textContent = "";
  box.hidden = false;
  if (file || il) {                                          // AF3: the injury file's line, over the cards
    const f = el("div", "pcard mcard dfile"), t = el("div");
    if (il) t.append(el("p", "perr", il));                   // IW2: the mid-week IL changes first, in red
    if (file) {
      t.append(el("p", file.red ? "perr" : "ph", file.text));
      for (const x of file.parts) t.append(el("p", "perr", x));
      if (file.note) t.append(el("p", "psm", file.note));
    }
    f.append(t);
    box.append(f);
  }
  if (!head) return;
  const d = el("details", "dbox");
  d.open = wasOpen || (first && globalThis.location?.hash === "#cards");                               // ID2: the hub's link
  const sm = el("summary", "dsum", head);
  d.append(sm);
  const list = el("div", "dlist");
  for (const v of cards) list.append(draftEl(v, err[v.id] || ""));
  d.append(list);
  box.append(d);
}

// IW2: the IL cards he left open this visit (nothing is sent; the next poll's redraw keeps the mark)
const leftOpen = new Set();

function draftEl(v, err) {
  const view = draftCardView(v, Date.now() / 1000, leftOpen.has(v.id));
  const box = el("div", `pcard mcard dcard${view.spin ? " pend" : ""}${view.tone ? ` m${view.tone}` : ""}`);
  if (view.spin) { const sp = el("span", "spin"); sp.setAttribute("aria-hidden", "true"); box.append(sp); }
  const t = el("div");
  t.append(el("p", "ph", view.head));
  t.append(el("p", "dwho", view.player));
  if (view.card === "flag") {                                                              // ID2: the flag's own words
    if (view.why) t.append(el("p", "psm dflag", view.why));
    for (const x of view.lines || []) t.append(el("p", x.hot ? "perr" : "psm", x.text));     // IW2
    if (view.cardNote) t.append(el("p", "psm", view.cardNote));
  }
  if (view.line) t.append(el("p", "mv dline", view.line));
  if (view.when) t.append(el("p", "pwhen", view.when));
  if (view.card !== "flag" && view.why) t.append(el("p", "psm", view.why));
  if (view.newsWhy) t.append(el("p", "psm", view.newsWhy));
  if (view.quote) t.append(el("p", "psm dq", `"${view.quote}"`));
  if (view.sources.length) {
    const sp = el("p", "psm dsrc");
    view.sources.forEach((s, i) => {
      if (i) sp.append(document.createTextNode(" \u00b7 "));
      const a = el("a", "", s.label);
      a.href = s.url;
      a.target = "_blank";
      a.rel = "noopener noreferrer";
      sp.append(a);
    });
    t.append(sp);
  }
  if (view.reason) t.append(el("p", "preason", view.reason));
  if (view.note) t.append(el("p", "psm", view.note));
  if (view.choices?.length) {                                // ID2: one Save per choice, its exact phone-entry line under it
    const col = el("div", "dchs");
    view.choices.forEach((c, k) => {
      const x = el("button", k ? "btn sec dch" : "btn dch");
      x.type = "button";
      x.append(el("span", "dchl", c.label));
      if (c.line) x.append(el("code", "dchc", c.line));
      x.addEventListener("click", c.open ? () => { leftOpen.add(v.id); drawDrafts(); } : () => saveDraft(v, box, c.i));   // IW2
      col.append(x);
    });
    t.append(col);
  }
  if (view.buttons.length) {
    const row = el("div", "pbtns");
    for (const b of view.buttons) {
      const [label, cls, fn] = { cancel: ["Cancel", "btn sec", cancelDraft], dismiss: ["Dismiss", "btn sec", cancelDraft],
        save: ["Save", "btn", saveDraft], remove: ["Remove entry", "btn", saveDraft] }[b];              // AF3
      const x = el("button", cls, label);
      x.type = "button";
      x.addEventListener("click", () => fn(v, box));
      row.append(x);
    }
    t.append(row);
  }
  if (err) t.append(el("p", "perr", err));
  box.append(t);
  return box;
}

// His Save: the receipt; the next run writes the entry through the phone path's checks (polled until it says Saved).
// ID2: on a flag card, the choice he tapped (its index; the Worker writes its stored line).
async function saveDraft(v, box, choice) {
  if (!me) return;
  const who = me;
  for (const b of box.querySelectorAll("button")) b.disabled = true;
  try {
    const r = await api("/draft_save", { manager: who.manager, token: who.token, move: v.id,
      ...(Number.isInteger(choice) ? { choice } : {}) });
    if (me !== who) return;
    if (r.draft) drafts = drafts.map((x) => (x.id === v.id ? r.draft : x));
    drawDrafts();
    clearTimeout(mpollT);
    mpollT = setTimeout(mpoll, MPOLL_MS);
  } catch (e) {
    if (e.status === 401) return signOut("Your passphrase changed. Sign in again.");
    await mpoll(true);
    drawDrafts({ [v.id]: e.message });
  }
}

// His Cancel (or Dismiss) only clears the card: the engine sends another when the news differs from it (AF1).
async function cancelDraft(v, box) {
  if (!me) return;
  const who = me;
  for (const b of box.querySelectorAll("button")) b.disabled = true;
  try {
    await api("/move_cancel", { manager: who.manager, token: who.token, move: v.id });
    if (me !== who) return;
    await mpoll(true);
  } catch (e) {
    if (e.status === 401) return signOut("Your passphrase changed. Sign in again.");
    drawDrafts({ [v.id]: e.message });
  }
}

// His moves: checks running, Confirm cards waiting, receipts. Every 10 s while a check runs, 30 s while a card
// waits; on opening a chat and on coming back to the page.
async function mpoll(once = false) {
  if (!once) { clearTimeout(mpollT); mpollT = null; }
  if (!me) return;
  const who = me;
  let r;
  try { r = await api("/move_status", { manager: who.manager, token: who.token }); } catch (e) {
    if (e.status === 401) return signOut("Your passphrase changed. Sign in again.");
    if (!once && moveEls.size) mpollT = setTimeout(mpoll, MPOLL_IDLE_MS);
    return;
  }
  if (me !== who) return;
  const list = Array.isArray(r.moves) ? r.moves.filter((v) => v && isChatId(v.id) && typeof v.state === "string") : [];
  for (const v of list) mviews.set(v.id, v);
  redrawMoves();
  plans = Array.isArray(r.plans) ? r.plans.filter((p) => p && typeof p.head === "string" && typeof p.why === "string") : [];
  drawPlans();                                                                                     // GM6
  rulings = Array.isArray(r.rulings) ? r.rulings.filter((x) => x && isChatId(x.id) && typeof x.text === "string") : [];
  drawRulings();                                                                                   // D1
  drafts = Array.isArray(r.drafts) ? r.drafts.filter((v) => v && isChatId(v.id) && typeof v.state === "string") : [];
  drawDrafts();                                                                                    // ID1
  for (const [, [c]] of moveEls) await storeOutcome(c, mviews.get(c.mid));
  if (once) return;
  if (list.some((v) => v.state === "checking" || (v.kind === "journal" && v.state === "confirmed")
    || (v.kind === "queue" && v.state === "confirmed") || (v.kind === "status" && v.state === "confirmed"))
    || draftsBusy(cardsOnly(drafts))) mpollT = setTimeout(mpoll, MPOLL_MS);   // G3c, ID1, V5
  else if (list.some((v) => v.state === "checked" || v.state === "confirmed") || draftsWaiting(cardsOnly(drafts))) mpollT = setTimeout(mpoll, MPOLL_IDLE_MS);   // AF3: the line is no card
}

// ------------------------------------------------------------ trade offers (T2)

// The footer of his own trade result card: "Send to Dana" (or "... as your counter"), then the offer's state.
function drawSend(c, foot, err = "") {
  foot.textContent = "";
  const v = me ? sendView(c, offers, offersLive, me.manager) : null;
  if (!v) { foot.hidden = true; return; }
  foot.hidden = false;
  if (v.label) {
    const b = el("button", "btn", v.label);
    b.type = "button";
    b.addEventListener("click", () => sendOffer(c, foot));
    foot.append(b);
  }
  if (v.line) foot.append(el("p", "psm", v.line));
  if (v.reason) foot.append(el("p", "preason", v.reason));
  if (v.buttons.includes("withdraw")) {
    const b = el("button", "btn sec", "Withdraw");
    b.type = "button";
    b.addEventListener("click", () => offerAct("/offer_withdraw", v.offer, foot));
    const row = el("div", "pbtns");
    row.append(b);
    foot.append(row);
  }
  if (err) foot.append(el("p", "perr", err));
}
function redrawSends() { for (const [, [c, foot]] of sendEls) drawSend(c, foot); }

async function sendOffer(c, foot) {
  if (!me) return;
  const who = me;
  for (const b of foot.querySelectorAll("button")) b.disabled = true;
  try {
    const answers = openFrom(offers, partnerOf(c.moves, who.manager));      // D13: the offer his button said this counters
    const r = await api("/offer_send", { manager: who.manager, token: who.token, job: c.job, ...(answers ? { counter: answers.id } : {}) });
    if (me !== who) return;
    if (r.offer) offers = [r.offer, ...offers.filter((v) => v.id !== r.offer.id)];
    await opoll(true);
  } catch (e) {
    if (e.status === 401) return signOut("Your passphrase changed. Sign in again.");
    if (e.status === 409) await opoll(true);                 // an offer of his may have come first: the button says so now
    drawSend(c, foot, e.message);
  }
}

// D1: the commissioner's: each move the ledger refused at the apply, until he rules on it. Empty: nothing.
function drawRulings(err = {}) {
  const box = $("rulings");
  if (!box) return;
  box.textContent = "";
  box.hidden = !rulings.length;
  for (const x of rulings) {
    const v = rulingCardView(x);
    const card = el("div", "pcard mcard plcard"), t = el("div");
    t.append(el("p", "perr", v.head), /^Trade block:/.test(v.text) ? el("p", "mv", v.text) : partsEl(v.text), el("p", "preason", v.why), el("p", "psm", v.note));
    const row = el("div", "pbtns");
    for (const [ruling, label, cls] of [["out", "It doesn't count", "btn sec"], ["stands", "It counts", "btn"]]) {
      const b = el("button", cls, label);
      b.type = "button";
      b.addEventListener("click", () => rule(x, ruling, card));
      row.append(b);
    }
    t.append(row);
    if (err[x.id]) t.append(el("p", "perr", err[x.id]));
    card.append(t);
    box.append(card);
  }
}

async function rule(x, ruling, card) {
  if (!me) return;
  const who = me;
  for (const b of card.querySelectorAll("button")) b.disabled = true;
  try {
    await api("/move_rule", { manager: who.manager, token: who.token, move: x.id, ruling });
    if (me !== who) return;
    await mpoll(true);                                       // his own card may be the one he ruled on
  } catch (e) {
    if (e.status === 401) return signOut("Your passphrase changed. Sign in again.");
    await mpoll(true);
    drawRulings({ [x.id]: e.message });
  }
}

// GM6: his plans that stopped working, a card each at the very top. Empty: nothing.
function drawPlans(err = "") {
  const box = $("plans");
  if (!box) return;
  box.textContent = "";
  box.hidden = !plans.length;
  for (const p of plans) {
    const v = planCardView(p);
    const card = el("div", "pcard mcard plcard"), t = el("div");
    t.append(el("p", "perr", v.text), el("p", "mv", v.plan), el("p", "psm", v.note));
    if (v.stale) t.append(el("p", "psm", v.stale));
    const col = el("div", "dchs");
    for (const a of v.prices) {
      const b = el("button", "btn sec dch", a.label);
      b.type = "button";
      b.addEventListener("click", () => offerPrice(a));
      col.append(b);
    }
    const q = el("button", "btn dch", "Ask me about it");
    q.type = "button";
    q.addEventListener("click", () => { $("ta").value = v.ask; setSend(); $("ta").focus({ preventScroll: true }); });
    col.append(q);
    t.append(col);
    if (err) t.append(el("p", "perr", err));
    card.append(t);
    box.append(card);
  }
}

// GM6: a plan card's Price: the same confirm card his GM proposes, stored in his open chat; only Price it uses a pricing.
async function offerPrice(a) {
  if (!me || busy || !chat.id) return;
  const who = me, target = chat;
  const card = { kind: "propose", pid: newChatId(), moves: String(a.moves).slice(0, 400), when: String(a.when || "").slice(0, 120) };
  const same = [...proposeEls].find(([pid, [c]]) => c.moves === card.moves && !outcomeOf(pid));
  if (same) { scrollEnd(true); return; }                    // already waiting for his tap
  $("msgs").querySelector(".hello")?.remove();
  $("msgs").append(cardEl(card));
  scrollEnd(true);
  turns.push({ role: "assistant", text: cardTurn(card) });
  try {
    const body = { manager: who.manager, token: who.token, chat_id: target.id, turns: await sealTurns(who, [["assistant", cardTurn(card)]]) };
    const title = target.stored ? "" : titleOf("A new plan");
    if (title) body.title = await sealTitle(who.key, who.manager, target.id, title);
    await api("/store", body);
    if (!target.stored) { target.stored = true; target.title = title; if (chat === target) setTitle(); }
  } catch (e) {
    if (e.status === 401) return signOut("Your passphrase changed. Sign in again.");
    note("Not saved to your history.");
  }
}

// GM6: "1 offer waiting" beside the day's messages; a tap opens his offers.
function drawChip() {
  const b = $("ochip");
  if (!b) return;
  const t = offersChip(offers, offersLive);
  b.hidden = !t;
  b.textContent = t || "";
}

// The line at the top of his chat, opening into his offers' cards (received first).
function drawOffers(err = {}) {
  const box = $("offers");
  if (!box) return;
  drawChip();                                               // GM6
  const head = offersLive ? offersSummary(offers) : null;
  if (!head) { box.hidden = true; box.textContent = ""; return; }
  const wasOpen = box.querySelector("details")?.open ?? false;
  box.textContent = "";
  const d = el("details", "dbox");
  d.open = wasOpen;
  d.append(el("summary", "dsum", head));
  const list = el("div", "dlist");
  const order = [...offers].sort((a, b) => Number(a.mine) - Number(b.mine));
  for (const v of order) {
    const card = el("div", "pcard mcard ocard");
    drawOfferBox(card, v, err[v.id] || "");
    list.append(card);
  }
  d.append(list);
  box.append(d);
  box.hidden = false;
}

// One offer's card (the panel's, or the one in his chat). v: the Worker's view (null: not on the Worker any more).
function drawOfferBox(box, v, err = "", fallback = null) {
  box.textContent = "";
  if (!v) {
    box.className = "pcard mcard ocard moff";
    const t = el("div");
    t.append(el("p", "ph", `Trade offer from ${fallback?.from || ""}`));
    for (const line of tradeSides(fallback?.trade || "")) t.append(el("p", "mv", line));
    t.append(el("p", "psm", "It's under Trade offers at the top while it's open."));
    box.append(t);
    return;
  }
  const view = offerCardView(v);
  box.className = `pcard mcard ocard${view.spin ? " pend" : ""}${view.tone ? ` m${view.tone}` : ""}`;
  if (view.spin) { const sp = el("span", "spin"); sp.setAttribute("aria-hidden", "true"); box.append(sp); }
  const t = el("div");
  t.append(el("p", "ph", view.head));
  if (view.sub) t.append(el("p", "pwhen", view.sub));
  const tab = offerTable(view.table);
  if (tab) t.append(tradeTableEl(tab));
  else for (const line of tradeSides(v.trade || "")) t.append(el("p", "mv", line));
  if (view.reason) t.append(el("p", "preason", view.reason));
  if (view.note) t.append(el("p", "psm", view.note));
  if (view.buttons.length) {
    const row = el("div", "pbtns");
    for (const b of view.buttons) {
      const [label, cls, fn] = { decline: ["Decline", "btn sec", () => offerAct("/offer_decline", v, box)],
        counter: ["Counter", "btn sec", () => counterOffer(v)], accept: ["Accept", "btn", () => offerAct("/offer_accept", v, box)],
        reprice: ["Re-price (free)", "btn sec", () => repriceOffer(v, box)],
        withdraw: ["Withdraw", "btn sec", () => offerAct("/offer_withdraw", v, box)] }[b];
      const x = el("button", cls, label);
      x.type = "button";
      x.addEventListener("click", fn);
      row.append(x);
    }
    t.append(row);
  }
  if (err) t.append(el("p", "perr", err));
  box.append(t);
}

// A received offer's card in his chat (stored once): drawn from the Worker's view while there is one.
function offerChatEl(c) {
  const wrap = el("div", "gmcard");
  const box = el("div", "pcard mcard ocard");
  wrap.append(box);
  offerChatEls.set(c.oid, [c, box]);
  drawOfferBox(box, offers.find((v) => v.id === c.oid) || null, "", c);
  return wrap;
}
function redrawOfferChats() { for (const [id, [c, box]] of offerChatEls) drawOfferBox(box, offers.find((v) => v.id === id) || null, "", c); }

async function offerAct(path, v, box) {
  if (!me) return;
  const who = me;
  for (const b of box.querySelectorAll("button")) b.disabled = true;
  try {
    const r = await api(path, { manager: who.manager, token: who.token, offer: v.id });
    if (me !== who) return;
    if (r.offer) offers = offers.map((x) => (x.id === r.offer.id ? r.offer : x));
    await opoll(true);
  } catch (e) {
    if (e.status === 401) return signOut("Your passphrase changed. Sign in again.");
    await opoll(true);
    drawOffers({ [v.id]: e.message });
  }
}

// Counter: his GM helps him word it; the counter is a new trade he prices (1 of his) and sends back.
function counterOffer(v) {
  const d = $("offers")?.querySelector("details");
  if (d) d.open = false;
  $("ta").value = `Help me counter ${v.from}'s offer.`;
  setSend();
  $("ta").focus({ preventScroll: true });
}

// Re-price (free): a pricing from his side that lands in this chat like any other, using none of his.
async function repriceOffer(v, box) {
  if (!me) return;
  const who = me;
  for (const b of box.querySelectorAll("button")) b.disabled = true;
  try {
    const r = await api("/offer_reprice", { manager: who.manager, token: who.token, offer: v.id, chat_id: chat.id });
    if (me !== who) return;
    if (r.job && isChatId(r.job.id)) { jobs.push(r.job); showPending(r.job); }
    poll();                       // GP1's poll: it keeps polling while the re-price runs, then delivers it
    await opoll(true);
  } catch (e) {
    if (e.status === 401) return signOut("Your passphrase changed. Sign in again.");
    await opoll(true);
    drawOffers({ [v.id]: e.message });
  }
}

// A received offer goes into his open chat once (the card, encrypted like every turn), so his GM's history has it.
async function postOffers() {
  if (!me || busy || !chat.id) return;
  const who = me, target = chat;
  for (const v of offers) {
    if (v.mine || v.posted || v.state !== "open" || posting.has(v.id)) continue;
    if (turns.some((t) => t.role === "assistant" && parseCard(t.text)?.oid === v.id)) continue;
    posting.add(v.id);
    const card = offerCard(v);
    try {
      $("msgs").querySelector(".hello")?.remove();
      $("msgs").append(cardEl(card));
      scrollEnd(true);
      turns.push({ role: "assistant", text: cardTurn(card) });
      const body = { manager: who.manager, token: who.token, chat_id: target.id, turns: await sealTurns(who, [["assistant", cardTurn(card)]]) };
      const title = target.stored ? "" : titleOf(`Trade offer from ${v.from}`);
      if (title) body.title = await sealTitle(who.key, who.manager, target.id, title);
      await api("/store", body);
      if (!target.stored) { target.stored = true; target.title = title; if (chat === target) setTitle(); }
      await api("/offer_seen", { manager: who.manager, token: who.token, offer: v.id, chat_id: target.id });
      v.posted = true;
    } catch (e) {
      if (e.status === 401) return signOut("Your passphrase changed. Sign in again.");
    } finally {
      posting.delete(v.id);
    }
  }
}

// His offers: on opening, on coming back, after a tap; every 10 s while something runs, every minute while one is open.
async function opoll(once = false) {
  if (!once) { clearTimeout(opollT); opollT = null; }
  if (!me) return;
  const who = me;
  let r;
  try { r = await api("/offer_status", { manager: who.manager, token: who.token }); } catch (e) {
    if (e.status === 401) return signOut("Your passphrase changed. Sign in again.");
    if (!once && offersOpen(offers)) opollT = setTimeout(opoll, OPOLL_IDLE_MS);
    return;
  }
  if (me !== who) return;
  offersLive = r.live === true;
  offers = Array.isArray(r.offers) ? r.offers.filter((v) => v && isChatId(v.id) && typeof v.state === "string") : [];
  drawOffers();
  redrawSends();
  redrawOfferChats();
  await postOffers();
  if (once) { if (!opollT && (offersBusy(offers) || offersOpen(offers))) opollT = setTimeout(opoll, offersBusy(offers) ? OPOLL_MS : OPOLL_IDLE_MS); return; }
  if (offersBusy(offers)) opollT = setTimeout(opoll, OPOLL_MS);
  else if (offersOpen(offers)) opollT = setTimeout(opoll, OPOLL_IDLE_MS);
}

// ------------------------------------------------------------ the menu and the sheet

function closeMenu() {
  $("menu").hidden = true;
  $("dots").setAttribute("aria-expanded", "false");
}

let sheetDo = null;
function sheet(text, yes, onYes) {
  $("sheetT").textContent = "";
  $("sheetT").append(...text);
  $("sYes").hidden = !yes;
  if (yes) $("sYes").textContent = yes;
  $("sNo").textContent = yes ? "Cancel" : "Got it";
  $("sNo").parentElement.classList.toggle("one", !yes);
  sheetDo = onYes;
  $("sheet").hidden = false;
  $("sNo").focus();
}
const closeSheet = () => { $("sheet").hidden = true; sheetDo = null; };

function standalone() {
  try { return matchMedia("(display-mode: standalone)").matches || navigator.standalone === true; } catch { return false; }
}

// ------------------------------------------------------------ the chats list (GC1)

function closeList() { $("chats").hidden = true; }

function listNote(text) {
  const l = $("clist");
  l.textContent = "";
  l.append(el("p", "small", text));
}

function chatRow(name, date, isOpen, onOpen, onDelete) {
  const row = el("div", "crow");
  if (isOpen) row.setAttribute("aria-current", "true");
  const b = el("button", "copen");
  b.type = "button";
  const d = el("span", "cdate", date);
  if (isOpen) d.append(date ? " · " : "", el("b", null, "Open"));
  b.append(el("span", "cname", name), d);
  b.addEventListener("click", onOpen);
  row.append(b);
  if (onDelete) {
    const x = el("button", "cdel", "Delete");
    x.type = "button";
    x.setAttribute("aria-label", `Delete ${name}`);
    x.addEventListener("click", onDelete);
    row.append(x);
  }
  return row;
}

async function openList() {
  if (busy || !me) return;
  $("chats").hidden = false;
  listNote("Loading…");
  const who = me;
  let r;
  try { r = await api("/chats", { manager: who.manager, token: who.token }); } catch (e) {
    if (e.status === 401) { closeList(); return signOut("Your passphrase changed. Sign in again."); }
    return listNote(e.message);
  }
  if (me !== who) return;
  const rows = [];
  const list = Array.isArray(r.chats) ? r.chats.filter((c) => c && isChatId(c.id)) : [];
  if (!list.some((c) => c.id === chat.id)) {          // the open chat isn't kept yet: a new chat
    rows.push(chatRow("New chat", "", true, closeList, null));
  }
  for (const c of list) {
    const title = await openTitle(who.key, who.manager, c.id, c.title_iv, c.title_ct);
    const isOpen = c.id === chat.id;
    rows.push(chatRow(chatName(title), chatDate(c.updated_at, now()), isOpen,
      () => { closeList(); if (!isOpen) { show("load"); loadChat(c.id); } },
      () => askDelete(c.id)));
  }
  const l = $("clist");
  l.textContent = "";
  if (!rows.length) return listNote("No chats yet.");
  l.append(...rows);
}

function askDelete(id) {
  sheet([el("b", null, "Delete this chat?"), document.createTextNode(" This can't be undone.")], "Delete", async () => {
    try {
      await api("/delete_chat", { manager: me.manager, token: me.token, chat_id: id });
    } catch (e) {
      if (e.status === 401) { closeList(); return signOut("Your passphrase changed. Sign in again."); }
      return listNote(e.message);
    }
    if (id === chat.id) await startNew(false);        // the open chat is gone: a new one opens
    if (!$("chats").hidden) await openList();
  });
}

// ------------------------------------------------------------ wiring

// Coming back to a page left open (the home-screen app resumes without reloading): the same 6-hour rule
// as opening it (reviewer, 12-02: GC1 decision 1).
function onVisible() {
  if (document.visibilityState !== "visible" || !me || busy || !$("v-chat") || $("v-chat").hidden) return;
  refreshDay();                 // E6: a new day's count, the newest run
  poll();                       // GP1: a pricing may have come back while he was away
  mpoll();                      // GM4: a move's check may have come back
  opoll();                      // T2: an offer may have come, or been answered
  bets.poll();                  // BT1: a bet may have come, or been taken
  if (chat.stored && needsFresh(lastAt, now())) startNew(false);
}

function wire() {
  document.addEventListener("visibilitychange", onVisible);
  $("dots").addEventListener("click", (e) => {
    e.stopPropagation();
    if (busy) return;                     // nothing to clear or sign out of mid-answer (review 12-02)
    const open = $("menu").hidden;
    $("menu").hidden = !open;
    $("dots").setAttribute("aria-expanded", String(open));
    $("mAdd").hidden = standalone();
  });
  document.addEventListener("click", (e) => { if (!e.target.closest("#menu")) closeMenu(); });
  document.addEventListener("keydown", (e) => {
    if (e.key !== "Escape") return;
    closeMenu();
    if (!$("sheet").hidden) closeSheet(); else closeList();
  });

  $("ochip").addEventListener("click", () => {                // GM6
    const d = $("offers").querySelector("details");
    if (d) { d.open = true; d.scrollIntoView?.({ block: "nearest" }); }
  });
  $("mNew").addEventListener("click", () => {
    closeMenu();
    if (busy || !me) return;
    if (!chat.stored && !turns.length) { $("ta").focus({ preventScroll: true }); return; }   // already a new chat
    startNew();
  });
  $("mChats").addEventListener("click", () => { closeMenu(); openList(); });
  $("cClose").addEventListener("click", closeList);
  $("chats").addEventListener("click", (e) => { if (e.target === $("chats")) closeList(); });

  $("mAdd").addEventListener("click", () => {
    closeMenu();
    sheet([el("b", null, "Add your GM to your home screen."),
      document.createTextNode(" In Safari, tap ⋯ at the bottom, then Share, then Add to Home Screen. It opens like an app.")], null);
  });
  $("mClear").addEventListener("click", () => {
    closeMenu();
    sheet([el("b", null, "Clear all your chats?"), document.createTextNode(" This can't be undone.")], "Clear", async () => {
      try {
        await api("/clear", { manager: me.manager, token: me.token });
        await startNew(false);
      } catch (e) { note(e.message); }
    });
  });
  $("mOut").addEventListener("click", () => { closeMenu(); signOut(); });
  $("sNo").addEventListener("click", closeSheet);
  $("sYes").addEventListener("click", async () => { const f = sheetDo; closeSheet(); if (f) await f(); });

  $("ta").addEventListener("input", setSend);
  $("ta").addEventListener("keydown", (e) => {
    // Enter sends on a computer; on a phone the return key makes a new line
    if (e.key === "Enter" && !e.shiftKey && !e.isComposing && matchMedia("(pointer: fine)").matches) {
      e.preventDefault();
      ask($("ta").value);
    }
  });
  $("comp").addEventListener("submit", (e) => { e.preventDefault(); ask($("ta").value); });

  $("toSignin").addEventListener("click", () => { $("signErr").textContent = ""; show("signin"); });
  $("toSetup").addEventListener("click", () => { $("setupErr").textContent = ""; show("setup"); });

  $("code").addEventListener("input", (e) => {
    const raw = e.target.value.toUpperCase().replace(/[^A-Z0-9]/g, "").slice(0, 12);
    e.target.value = raw.match(/.{1,4}/g)?.join("-") || "";
  });

  $("setupForm").addEventListener("submit", async (e) => {
    e.preventDefault();
    const code = $("code").value.replace(/[^A-Z0-9]/gi, "").toUpperCase();
    const a = $("p1").value, b = $("p2").value;
    const err = code.length !== 12 ? "The code is 12 letters and numbers."
      : a.length < MIN_PASSPHRASE ? `Pick a passphrase of ${MIN_PASSPHRASE} characters or more.`
      : a !== b ? "The two passphrases don't match." : "";
    $("setupErr").textContent = err;
    if (err) return;
    const btn = $("setupBtn");
    btn.disabled = true; btn.textContent = "Setting up…";
    try {
      const salt = newSalt();
      const { token, key } = await deriveKeys(a, salt);
      const r = await api("/claim", { invite: code, salt, verifier: token });
      if (typeof r.manager !== "string" || !r.manager) throw new ApiError(500, "Something went wrong. Reload and sign in.");
      me = { manager: r.manager, token, key };   // the Worker checked him against its managers
      await saveSession(me);            // if this phone can't keep it, he signs in next visit
      markSeen();
      $("code").value = $("p1").value = $("p2").value = "";
      await openChat();
    } catch (x) {
      $("setupErr").textContent = x.message || "Something went wrong. Try again.";
    } finally { btn.disabled = false; btn.textContent = "Set up"; }
  });

  $("signForm").addEventListener("submit", async (e) => {
    e.preventDefault();
    const m = chosen(), pass = $("sp").value;
    if (!m) { $("signErr").textContent = "Pick your name."; return; }
    if (!pass) { $("signErr").textContent = "Enter your passphrase."; return; }
    if (pass.length < MIN_PASSPHRASE) { $("signErr").textContent = "Wrong passphrase."; return; }
    const btn = $("signBtn");
    btn.disabled = true; btn.textContent = "Signing in…";
    $("signErr").textContent = "";
    try {
      const { salt } = await api("/salt", { manager: m });
      const { token, key } = await deriveKeys(pass, salt);
      await api("/history", { manager: m, token, limit: 1 });     // the Worker checks the token
      me = { manager: m, token, key };
      await saveSession(me);
      markSeen();
      $("sp").value = "";
      await openChat();
    } catch (x) {
      $("signErr").textContent = x.status === 401 ? "Wrong passphrase." : (x.message || "Something went wrong. Try again.");
    } finally { btn.disabled = false; btn.textContent = "Sign in"; }
  });
}

async function loadConfig() {
  for (let i = 0; i < 3; i++) {
    try {
      const r = await fetch("/config", { cache: "no-store", credentials: "omit" });
      if (r.ok) {
        const c = await r.json();
        return { managers: Array.isArray(c.managers) ? c.managers.map(String) : [], hub: c.hub || null };
      }
    } catch { /* try again */ }
    await new Promise((ok) => setTimeout(ok, 800 * (i + 1)));
  }
  return null;
}

async function start() {
  const c = await loadConfig();
  if (c) cfg = c;
  buildWho();
  const s = await loadSession();
  // a saved sign-in opens even if /config didn't answer: the Worker checks the token (review 12-02)
  if (s && typeof s.manager === "string" && typeof s.token === "string" && s.key instanceof CryptoKey
      && (!c || cfg.managers.includes(s.manager))) {
    me = s;
    setHub();
    return openChat();
  }
  setHub();
  show(seen() ? "signin" : "setup");
  if (!c) $(seen() ? "signErr" : "setupErr").textContent = "No connection. Reload the page to try again.";
}

wire();
start();
