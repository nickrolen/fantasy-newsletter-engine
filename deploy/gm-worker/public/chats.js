// GC1 (12-02, claude/HANDOFF_GC1_GM_CHATS_2026-12-02.md): the chat page's separate chats, as pure
// functions (test/page.test.js). Nick took the defaults: a New chat button, a chats list, a fresh chat
// after 6 hours since his last message, and the last 30 chats kept (the Worker's LIMITS.keepChats).

import { b64u, seal, open, aadForTitle } from "./client_crypto.js";

// When the page opens and the open chat's last message is older than this, it starts a new chat
// (the old one stays in the list). The one place this number lives (README: "the fresh-chat gap").
export const FRESH_AFTER_HOURS = 6;
export const TITLE_CHARS = 60;                // a chat's title: its first question, cut to about this
export const CHAT_ID_RE = /^[A-Za-z0-9_-]{22}$/;

export function newChatId() {
  return b64u(crypto.getRandomValues(new Uint8Array(16)));
}

export const isChatId = (v) => typeof v === "string" && CHAT_ID_RE.test(v);

// lastTs: the open chat's last stored message (ISO); now: the clock (injected in tests).
export function needsFresh(lastTs, now = Date.now()) {
  if (!lastTs) return false;                  // an empty chat stays open
  const t = Date.parse(lastTs);
  if (!Number.isFinite(t)) return false;
  return now - t > FRESH_AFTER_HOURS * 3600 * 1000;
}

export function titleOf(question) {
  const q = String(question || "").replace(/\s+/g, " ").trim();
  if (q.length <= TITLE_CHARS) return q;
  let cut = q.slice(0, TITLE_CHARS - 1);
  const sp = cut.lastIndexOf(" ");
  if (sp >= TITLE_CHARS / 2) cut = cut.slice(0, sp);
  if (/[\uD800-\uDBFF]$/.test(cut)) cut = cut.slice(0, -1);      // never half an emoji
  return cut.replace(/[\s,;:.-]+$/, "") + "…";
}

export const chatName = (title) => title || "Earlier chat";

const DAYS = ["Sun", "Mon", "Tue", "Wed", "Thu", "Fri", "Sat"];
const pad = (n) => String(n).padStart(2, "0");

// A chat's date in the list, on the phone's clock: "3:41 PM" today, "Tue 12-01" this year, else "12-01-25".
export function chatDate(iso, now = Date.now()) {
  const d = new Date(Date.parse(iso));
  if (!Number.isFinite(d.getTime())) return "";
  const n = new Date(now);
  if (d.toDateString() === n.toDateString()) {
    const h = d.getHours() % 12 || 12;
    return `${h}:${pad(d.getMinutes())} ${d.getHours() < 12 ? "AM" : "PM"}`;
  }
  const md = `${pad(d.getMonth() + 1)}-${pad(d.getDate())}`;
  return d.getFullYear() === n.getFullYear() ? `${DAYS[d.getDay()]} ${md}` : `${md}-${String(d.getFullYear()).slice(2)}`;
}

export async function sealTitle(key, manager, chatId, title) {
  return seal(key, title, aadForTitle(manager, chatId));
}

// The title, or "" when it has none or won't open (the row then reads "Earlier chat").
export async function openTitle(key, manager, chatId, iv, ct) {
  if (!iv || !ct) return "";
  try { return await open(key, iv, ct, aadForTitle(manager, chatId)); } catch { return ""; }
}
