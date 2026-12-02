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

import { deriveKeys, newSalt, seal, open, aadFor, MIN_PASSPHRASE } from "./client_crypto.js";
import { render, chartBlocks } from "./render.js";
import { validate, svg as chartSvg, tableOf, MAX_CHARTS } from "./charts.js";
import { fitTurns } from "./turns.js";

const $ = (id) => document.getElementById(id);
const HISTORY = 100;          // turns shown when the chat opens
const QUIET_MS = 120000;      // no word from the stream for this long: stop and say so
const SEEN = "gm-chat-seen";  // set once he has set up or signed in on this phone: sign-in first next time

let cfg = { managers: [], hub: null };
let me = null;                // { manager, token, key }
let turns = [];               // [{ role: "user" | "assistant", text }]
let today = { messages: 0, cap: 40 };
let starters = [];
let slots = null;             // each manager's hub colour (the snapshot's league.slots): his chart series
let busy = false;

class ApiError extends Error {
  constructor(status, message) { super(message); this.status = status; }
}

const sentence = (s) => {
  s = String(s || "").trim();
  if (!s) return "";
  return s.charAt(0).toUpperCase() + s.slice(1) + (/[.!?]$/.test(s) ? "" : ".");
};

// ------------------------------------------------------------ the phone's record

const DB = "gm-chat", STORE = "session", KEY = "me";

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
const dropSession = async () => { try { await idbDo("readwrite", (st) => st.delete(KEY)); } catch { /* nothing kept */ } };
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
  if (v !== "chat") $("ttl").textContent = "Your GM";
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
}

function renderAll(lost = 0) {
  const m = $("msgs");
  m.textContent = "";
  if (lost) m.append(el("div", "cap", `${lost} older message${lost > 1 ? "s" : ""} couldn't be opened.`));
  if (!turns.length) m.append(helloEl());
  for (const t of turns) m.append(t.role === "user" ? meEl(t.text) : himEl(t.text));
  setUsed();
  scrollEnd(true);
}

// ------------------------------------------------------------ open the chat

async function openChat() {
  show("load");
  setHub();
  let h;
  try {
    h = await api("/history", { manager: me.manager, token: me.token, limit: HISTORY });
  } catch (e) {
    if (e.status === 401) return signOut("Your passphrase changed. Sign in again.");
    show("chat");                         // a lockout (429) or no connection: keep the sign-in, say why
    $("ttl").textContent = `${me.manager}'s GM`;
    turns = [];
    $("msgs").textContent = "";
    note(e.message);
    return;
  }
  today = { messages: Number(h.today?.messages) || 0, cap: Number(h.today?.cap) || 40 };
  starters = Array.isArray(h.starters) ? h.starters.map(String).slice(0, 3) : [];
  slots = h.slots && typeof h.slots === "object" && !Array.isArray(h.slots) ? h.slots : null;
  $("run").textContent = h.run ? `As of ${h.run}` : "";
  turns = [];
  let lost = 0;
  for (const t of h.turns || []) {
    if (t.role !== "user" && t.role !== "assistant") continue;
    try { turns.push({ role: t.role, text: await open(me.key, t.iv, t.ct, aadFor(me.manager, t.role)) }); } catch { lost++; }
  }
  show("chat");
  $("ttl").textContent = `${me.manager}'s GM`;
  renderAll(lost);
}

async function signOut(message = "") {
  await dropSession();
  me = null; turns = [];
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


function setSend() {
  const ta = $("ta");
  ta.style.height = "auto";
  ta.style.height = Math.min(ta.scrollHeight, 120) + "px";
  $("send").disabled = busy || !ta.value.trim();
}

async function ask(raw) {
  const text = String(raw || "").trim();
  if (!text || busy || !me) return;
  if (today.messages >= today.cap) { note(`That's today's ${today.cap} messages. More after midnight Pacific.`); return; }
  busy = true;
  $("ta").value = "";
  setSend();
  $("msgs").querySelector(".hello")?.remove();
  const mine = meEl(text);
  const bubble = thinkingEl();
  $("msgs").append(mine, bubble);
  scrollEnd(true);

  const who = me;
  const prior = fitTurns(turns, text, who.manager, who.token);
  let answer = "", stop = null, done = false, failed = null, frame = 0, status = "";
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
        cache: "no-store", signal: ctl.signal,
        body: JSON.stringify({ manager: who.manager, token: who.token, turns: prior, message: text }) });
    } catch { clearTimeout(quiet); throw new ApiError(0, ctl.signal.aborted ? "No answer came back. Try again." : "No connection. Try again."); }
    if (!r.ok || !r.body) {
      clearTimeout(quiet);
      let j = null;
      try { j = await r.json(); } catch { /* not JSON */ }
      throw new ApiError(r.status, sentence(j?.error) || `Something went wrong (${r.status}).`);
    }
    today.messages++;
    setUsed();
    try {
      await readEvents(r.body, (ev, d) => {
        heard();
        if (ev === "text" && typeof d.t === "string") {
          answer += d.t;
          status = "";
          if (!frame) frame = requestAnimationFrame(() => paint());
        } else if (ev === "status") {
          if (typeof d.lookup === "string" && d.lookup) say(d.lookup.slice(0, 80) + "…");
          else if (d.thinking) say("Thinking…");
        } else if (ev === "done") { stop = d.stop_reason || null; done = true; }
        else if (ev === "error") failed = sentence(d.error) || "The answer stopped early. Try again.";
      });
    } catch {
      failed = failed || (ctl.signal.aborted ? "The answer took too long. Try again." : "The connection dropped. Try again.");
    } finally { clearTimeout(quiet); }
    if (!failed && !done) failed = "The connection dropped. Try again.";    // no "done": never saved as whole
    if (!failed && !answer.trim()) failed = "No answer came back. Try again.";
  } catch (e) {
    failed = e.message || "Something went wrong.";
    if (e.status === 401 && me === who) { busy = false; setSend(); return signOut("Your passphrase changed. Sign in again."); }
    if (e.status === 429 && /today/.test(failed)) today.messages = today.cap;
  }
  if (frame) { cancelAnimationFrame(frame); frame = 0; }

  if (failed && !answer.trim()) {
    mine.remove(); bubble.remove();
    note(failed);
    $("ta").value = text;                 // his question back in the box, to send again
  } else {
    status = "";
    paint(true);
    if (failed) bubble.append(el("span", "note", `Cut off: ${failed}`));
    else if (stop === "max_tokens") bubble.append(el("span", "note", "Cut off: too long. Ask for a shorter answer."));
    if (!failed && me === who) {          // still the same sign-in (review 12-02)
      turns.push({ role: "user", text }, { role: "assistant", text: answer });
      try {
        const sealed = [];
        for (const [role, t] of [["user", text], ["assistant", answer]]) {
          sealed.push({ role, ...(await seal(who.key, t, aadFor(who.manager, role))) });
        }
        await api("/store", { manager: who.manager, token: who.token, turns: sealed });
      } catch { bubble.append(el("span", "note", "Not saved to your history.")); }
    }
  }
  busy = false;
  setSend();
  scrollEnd();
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

// ------------------------------------------------------------ wiring

function wire() {
  $("dots").addEventListener("click", (e) => {
    e.stopPropagation();
    if (busy) return;                     // nothing to clear or sign out of mid-answer (review 12-02)
    const open = $("menu").hidden;
    $("menu").hidden = !open;
    $("dots").setAttribute("aria-expanded", String(open));
    $("mAdd").hidden = standalone();
  });
  document.addEventListener("click", (e) => { if (!e.target.closest("#menu")) closeMenu(); });
  document.addEventListener("keydown", (e) => { if (e.key === "Escape") { closeMenu(); closeSheet(); } });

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
        turns = [];
        renderAll();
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
