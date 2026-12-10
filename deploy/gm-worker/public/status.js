// V5 (claude/HANDOFF_V5_TEAM_STATUS_2026-12-10.md): the team status card's pure parts (every manager's; his own team
// only). app.js draws it with the move cards (the same Worker view, POST /move_status); test/v5.test.js tests these.
//
// Two card kinds live in the chat as assistant turns (pricing.js's CARD + JSON, encrypted like every turn):
//   status  the GM offered to set his team's status: {mid, text, status, line}. The card shows "Set your team status
//           to Rebuild?", what it changes (the engine's words, from the snapshot), and Cancel / Save; Save (POST
//           /status_save) is a receipt, and the next run writes it (about a minute).
//   sdone   how it ended, stored once: {mid, text, status, state: saved | refused | cancelled, code, reason}.
// The card is UI, never model text. No group-chat post: the hub shows every team's status.

export const LABEL = { win_now: "Win-now", balanced: "Balanced", rebuild: "Rebuild" };
const labelOf = (k) => LABEL[k] || "";

export const savedText = (key, code) => `Saved: your status is ${labelOf(key)} (GM #${code}).`;

const sentence = (s) => {
  s = String(s || "").trim();
  if (!s) return "";
  return s.charAt(0).toUpperCase() + s.slice(1) + (/[.!?]$/.test(s) ? "" : ".");
};

// What a status card shows. card: the stored {mid, text, status, line}; v: the Worker's view (or null); done: its sdone.
// -> {head, text, line, note, reason, spin, buttons: [] | ["cancel", "save"], tone}
export function statusCardView(card, v, done = null, nowS = Date.now() / 1000) {
  const key = String(done?.status || v?.status || card?.status || "");
  const text = `Team status: ${labelOf(key)}`;
  const line = String(v?.line || card?.line || "");
  const base = { head: "Team status", text, line, note: "", reason: "", spin: false, buttons: [], tone: "" };
  if (done?.state === "saved" || (v?.state === "applied" && v.code)) {
    return { ...base, line: "", note: savedText(key, done?.code || v.code), tone: "ok" };
  }
  if (done?.state === "refused" || (v && ["refused", "needs_nick"].includes(v.state))) {
    return { ...base, line: "", reason: `Not saved: ${sentence(done?.reason || v?.reason || "the engine refused it")}`, tone: "no" };
  }
  if (done?.state === "cancelled" || v?.state === "cancelled") return { ...base, head: "Cancelled", line: "", tone: "off" };
  if (!v) return { ...base, line: "", note: "Not saved." };
  if (v.state === "confirmed") return { ...base, head: "Saving", spin: true, note: "About a minute." };
  if (v.state === "checked" && (!v.expires || nowS <= v.expires)) {
    return { ...base, head: `Set your team status to ${labelOf(key)}?`, text: "", buttons: ["cancel", "save"] };
  }
  return { ...base, line: "", reason: "Not saved: this card expired. Ask your GM again.", tone: "off" };
}

// The outcome to store once (an sdone turn), or null while it's still open.
export function statusOutcome(card, v) {
  if (!v) return null;
  const status = String(card.status || v.status || "");
  const text = String(card.text || v.text || "");
  if (v.state === "applied" && v.code) return { kind: "sdone", mid: card.mid, text, status, state: "saved", code: v.code };
  if (["refused", "needs_nick"].includes(v.state)) {
    return { kind: "sdone", mid: card.mid, text, status, state: "refused", reason: String(v.reason || "").slice(0, 600) };
  }
  if (v.state === "cancelled") return { kind: "sdone", mid: card.mid, text, status, state: "cancelled" };
  return null;
}

// What the GM sees of a status card in the history.
export function statusCardText(c) {
  const l = labelOf(c.status) || String(c.text || "");
  if (c.kind === "status") return `[Offered to set his team status to ${l}]`;
  if (c.state === "saved") return `[He set his team status to ${l} (GM #${c.code}); the hub shows it after that run and Advice is priced under it from the next nightly]`;
  if (c.state === "refused") return `[His team status wasn't set to ${l}: ${c.reason || ""}]`;
  return `[He cancelled setting his team status to ${l}]`;
}
