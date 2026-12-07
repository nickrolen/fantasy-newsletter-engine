// GM4 (claude/HANDOFF_GM4_MOVES_THROUGH_THE_GM_2026-12-07.md; LEAGUE_RULES rule 17): the move cards' pure parts.
// app.js draws them; test/gm4.test.js tests these.
//
// Two card kinds live in the chat as assistant turns (pricing.js's CARD + JSON, encrypted like every turn):
//   move   the GM proposed a move: {mid, text}. What it shows comes from the Worker's view of that move
//          (POST /move_status): checking, the Confirm card, the ledger's refusal, "Check again", the receipt.
//   mdone  how it ended, stored once the page sees it: {mid, text, state: confirmed | refused | cancelled,
//          code, at (ms), reason}. It shows nothing itself (the move card shows it) and keeps the outcome
//          after the Worker's 2-day window, and tells the GM what happened.
// The Confirm card is UI, never model text: the model can't write a card (pricing.js clean).

export const MPOLL_MS = 10000;        // while a check runs
export const MPOLL_IDLE_MS = 30000;   // while a Confirm card waits (it can expire)
export const DONE_NOTE = "Nick will post it in the group chat.";

// "Hayden move: +Chet Holmgren to IL" -> "+Chet Holmgren to IL"; "Block: Hayden on the block X" -> "Trade block: on the block X"
export function moveBody(text) {
  const t = String(text || "").trim();
  let m;
  if ((m = /^\s*block\s*:\s*[A-Za-z][A-Za-z .'-]*?\s+(untouchable|on the block|remove|buying|selling|neutral|clear)\b\s*(.*)$/i.exec(t))) {
    return `Trade block: ${m[1].toLowerCase()}${m[2] ? ` ${m[2]}` : ""}`;
  }
  return t.replace(/^\s*[A-Za-z][A-Za-z .'-]*?\s+move\s*:\s*/i, "");
}

// "2:14 PM" on the league clock
export function hmOf(ms) {
  const d = new Date(Number(ms));
  if (Number.isNaN(d.getTime())) return "";
  return new Intl.DateTimeFormat("en-US", { timeZone: "America/Los_Angeles", hour: "numeric", minute: "2-digit" }).format(d);
}

export function doneText(code, ms) {
  return `Done: GM #${code}, ${hmOf(ms)}. ${DONE_NOTE}`;
}

const sentence = (s) => {
  s = String(s || "").trim();
  if (!s) return "";
  return s.charAt(0).toUpperCase() + s.slice(1) + (/[.!?]$/.test(s) ? "" : ".");
};

// What a move card shows. card: the stored {mid, text}; v: the Worker's view of it (or null); done: its mdone
// turn (or null); nowS: unix seconds; again: a later move card with the same text (a "Check again" below).
// -> {head, text, line, note, reason, spin, buttons: [] | ["cancel", "confirm"] | ["again"], tone}
export function moveCardView(card, v, done = null, nowS = Date.now() / 1000, again = false) {
  const text = moveBody(v?.text || card?.text || "");
  const base = { head: "", text, line: "", note: "", reason: "", spin: false, buttons: [], tone: "" };
  if (done?.state === "confirmed" || (v && ["confirmed", "applied", "needs_nick"].includes(v.state))) {
    const code = done?.code || v?.code, ms = done?.at || v?.confirmed_ms;
    return { ...base, head: "Move confirmed", note: doneText(code, ms), tone: "ok" };
  }
  if (done?.state === "refused" || v?.state === "refused") {
    return { ...base, head: "Not allowed", reason: sentence(done?.reason || v?.reason || "The engine refused it."), tone: "no" };
  }
  if (done?.state === "cancelled" || v?.state === "cancelled") return { ...base, head: "Cancelled", tone: "off" };
  if (!v) return { ...base, head: "Move", note: "Not confirmed." };
  if (v.state === "checking") {
    return { ...base, head: "Checking", spin: true, note: "About a minute. You can keep chatting; the card lands here." };
  }
  if (v.state === "checked" && (!v.expires || nowS <= v.expires)) {
    const until = v.expires ? hmOf(v.expires * 1000) : "";
    return { ...base, head: "Confirm this move?", line: `${v.when || ""}${v.when ? " · " : ""}can't be undone`,
      reason: (v.warnings || []).map(sentence).join(" "), note: until ? `Good until ${until}.` : "",
      buttons: ["cancel", "confirm"] };
  }
  const why = v.state === "failed" ? (v.reason || "The check didn't come back.") : (v.reason || "This check has expired.");
  if (again) return { ...base, head: "Not confirmed", reason: sentence(why), note: "Checked again below.", tone: "off" };
  return { ...base, head: "Not confirmed", reason: sentence(why), buttons: ["again"], tone: "off" };
}

// The outcome to store once (an mdone turn), or null while it's still open.
export function outcomeOf(card, v) {
  if (!v) return null;
  if (["confirmed", "applied", "needs_nick"].includes(v.state) && v.code) {
    return { kind: "mdone", mid: card.mid, text: v.text || card.text, state: "confirmed", code: v.code, at: v.confirmed_ms };
  }
  if (v.state === "refused") return { kind: "mdone", mid: card.mid, text: v.text || card.text, state: "refused", reason: String(v.reason || "").slice(0, 600) };
  if (v.state === "cancelled") return { kind: "mdone", mid: card.mid, text: v.text || card.text, state: "cancelled" };
  return null;
}

// What the GM sees of a move card in the history.
export function moveCardText(c) {
  const t = moveBody(c.text);
  if (c.kind === "move") return `[Proposed a move through the GM: ${t}]`;
  if (c.state === "confirmed") return `[He confirmed the move ${t}: GM #${c.code} at ${hmOf(c.at)} Pacific. It binds from then; Nick will post it in the group chat]`;
  if (c.state === "refused") return `[The engine refused the move ${t}: ${c.reason || ""}]`;
  return `[He cancelled the move ${t}]`;
}
