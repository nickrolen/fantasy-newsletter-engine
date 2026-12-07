// GM5 (claude/HANDOFF_GM5_NICKS_GM_MOVES_IN_2026-12-07.md): the journal card's pure parts (the commissioner's only).
// app.js draws it with the move cards (the same Worker view, POST /move_status); test/gm5.test.js tests these.
//
// Two card kinds live in the chat as assistant turns (pricing.js's CARD + JSON, encrypted like every turn):
//   journal  the GM offered a line for his journal: {mid, text}. The card shows the exact line with Cancel / Save;
//            Save (POST /journal_save) is a receipt, and the line is written by the next run (about a minute).
//   jdone    how it ended, stored once: {mid, text, state: saved | refused | cancelled, code, at (ms), reason}. It
//            keeps the outcome after the Worker's 2-day window (and after the Worker blanks the line), and tells the
//            GM what happened.
// The card is UI, never model text. No group-chat post: the journal is private.

export const savedText = (code) => `Saved to your journal: GM #${code}.`;

const sentence = (s) => {
  s = String(s || "").trim();
  if (!s) return "";
  return s.charAt(0).toUpperCase() + s.slice(1) + (/[.!?]$/.test(s) ? "" : ".");
};

// What a journal card shows. card: the stored {mid, text}; v: the Worker's view of it (or null); done: its jdone turn.
// -> {head, text, line, note, reason, spin, buttons: [] | ["cancel", "save"], tone}
export function journalCardView(card, v, done = null, nowS = Date.now() / 1000) {
  const text = String(v?.text || card?.text || "");
  const base = { head: "Journal entry", text, line: "", note: "", reason: "", spin: false, buttons: [], tone: "" };
  if (done?.state === "saved" || (v?.state === "applied" && v.code)) {
    return { ...base, text: String(done?.text || text), note: savedText(done?.code || v.code), tone: "ok" };
  }
  if (done?.state === "refused" || (v && ["refused", "needs_nick"].includes(v.state))) {
    return { ...base, text: String(done?.text || text), reason: `Not saved: ${sentence(done?.reason || v?.reason || "the engine refused it")}`, tone: "no" };
  }
  if (done?.state === "cancelled" || v?.state === "cancelled") return { ...base, head: "Cancelled", tone: "off" };
  if (!v) return { ...base, note: "Not saved." };
  if (v.state === "confirmed") return { ...base, head: "Saving", spin: true, note: "About a minute." };
  if (v.state === "checked" && (!v.expires || nowS <= v.expires)) {
    return { ...base, head: "Save to your journal?", buttons: ["cancel", "save"] };
  }
  return { ...base, reason: "Not saved: this card expired. Ask your GM again.", tone: "off" };
}

// The outcome to store once (a jdone turn), or null while it's still open.
export function journalOutcome(card, v) {
  if (!v) return null;
  const text = String(card.text || v.text || "");
  if (v.state === "applied" && v.code) return { kind: "jdone", mid: card.mid, text, state: "saved", code: v.code, at: v.confirmed_ms };
  if (["refused", "needs_nick"].includes(v.state)) {
    return { kind: "jdone", mid: card.mid, text, state: "refused", reason: String(v.reason || "").slice(0, 600) };
  }
  if (v.state === "cancelled") return { kind: "jdone", mid: card.mid, text, state: "cancelled" };
  return null;
}

// What the GM sees of a journal card in the history.
export function journalCardText(c) {
  const t = String(c.text || "");
  if (c.kind === "journal") return `[Offered a journal line: ${t}]`;
  if (c.state === "saved") return `[He saved it to his journal (GM #${c.code}): ${t}]`;
  if (c.state === "refused") return `[Not saved to his journal (${t}): ${c.reason || ""}]`;
  return `[He cancelled the journal line: ${t}]`;
}
