// ID1 (claude/HANDOFF_ID1_DRAFTED_INJURY_ENTRIES_2026-12-09.md): the drafted injury entries' pure parts (the
// commissioner's only). app.js draws them at the top of his chat, from /move_status's "drafts" (the Worker's rows of
// kind "injury"); test/id1.test.js tests these. The card is UI, never model text: the player, the entry line the
// engine wrote, when he's back, the reason, the sources as links, and Save / Cancel. A draft with nothing to save
// shows why, with Dismiss. Save is a receipt (POST /draft_save); the next run writes the entry (about a minute).
//
// ID2 (claude/HANDOFF_ID2_EVERY_FLAG_A_GM_CARD_2026-12-11.md; Nick 12-11): every open flag on the hub's Home line is
// also a card here ("card": "flag"): the flag's words, what the news said (a passed return date), and ONE SAVE PER
// CHOICE -- each choice's button names it and shows the exact phone-entry line it writes. After the Save the card
// shows the chosen line ("Saved: Rest: Marcus b2b (GM #K7Q2).") or "Kept as is (GM #K7Q2).". The line at the top counts
// every waiting card ("Waiting for you · 4").

export const savedNote = (code) => `Saved (GM #${code}).`;
export const savedLineNote = (line, code) => `Saved: ${line} (GM #${code}).`;      // ID2
export const keptNote = (code) => `Kept as is (GM #${code}).`;                       // ID2
const KEEP_PREFIX = "Keep as is: ";

const sentence = (s) => {
  s = String(s || "").trim();
  if (!s) return "";
  return s.charAt(0).toUpperCase() + s.slice(1) + (/[.!?]$/.test(s) ? "" : ".");
};

// "ESPN · 12-08", else the page's host. A source's url is https (the Worker refuses any other).
export function sourceLabel(s) {
  const d = /^\d{4}-(\d{2})-(\d{2})/.exec(String(s?.date || ""));
  let host = "";
  try { host = new URL(String(s?.url || "")).hostname.replace(/^www\./, ""); } catch { host = ""; }
  const who = String(s?.outlet || "").trim() || host || "source";
  return d ? `${who} · ${d[1]}-${d[2]}` : who;
}

export const safeUrl = (u) => { try { const x = new URL(String(u)); return x.protocol === "https:" ? x.href : null; } catch { return null; } };

// ID2: one flag card. v: the Worker's draftView (card "flag"). -> {card: "flag", head, player, why, cardNote, when,
// newsWhy, quote, sources, line, note, reason, spin, choices: [{i, label, line, keep}], buttons: [] | ["dismiss"], tone}
export function flagCardView(v, nowS = Date.now() / 1000) {
  const who = `${v?.player || ""}${v?.owner ? ` · ${v.owner}` : v?.scope === "free agent" ? " · free agent" : ""}`;
  const n = v?.news && typeof v.news === "object" ? v.news : null;
  const base = { card: "flag", head: String(v?.title || "Flag"), player: who, why: String(v?.why || ""),
    cardNote: String(v?.note || ""), when: n ? String(n.return_text || "") : "", newsWhy: n ? String(n.reason || "") : "",
    quote: n ? String(n.quote || "") : "",
    sources: (n && Array.isArray(n.sources) ? n.sources : []).map((s) => ({ label: sourceLabel(s), url: safeUrl(s?.url) }))
      .filter((s) => s.url).slice(0, 5),
    line: "", note: "", reason: "", spin: false, choices: [], buttons: [], tone: "" };
  const cs = (Array.isArray(v?.choices) ? v.choices : []).map((c, i) => ({ i, label: String(c?.label || ""),
    line: c?.keep ? "" : String(c?.line || ""), keep: c?.keep === true }));
  const text = String(v?.line || "");
  const kept = text.startsWith(KEEP_PREFIX);
  const st = v?.state;
  if (st === "applied") return { ...base, head: kept ? "Kept" : "Saved", note: kept ? keptNote(v.code) : savedLineNote(text, v.code), tone: "ok" };
  if (st === "refused" || st === "needs_nick") {
    return { ...base, head: "Not saved", line: kept ? "" : text, reason: `Not saved: ${sentence(v.reason || "the engine refused it")}`, tone: "no" };
  }
  if (st === "cancelled") return { ...base, head: "Dismissed", tone: "off" };
  if (st === "confirmed") return { ...base, head: "Saving", spin: true, line: kept ? "Keep it as is" : text, note: "About a minute." };
  if (st === "expired") {
    const r = String(v.reason || "");
    const why = /^No longer needed/.test(r) ? sentence(r) : /newer/i.test(r) ? "A newer card replaced it." : "This card expired.";
    return { ...base, head: "Closed", reason: why, tone: "off" };
  }
  if (st === "checked" && (!v.expires || nowS <= v.expires)) {
    if (!cs.length) return { ...base, reason: sentence(v.why_not || "no choice can be saved tonight"), buttons: ["dismiss"] };
    return { ...base, choices: cs };
  }
  return { ...base, head: "Closed", reason: "This card expired.", tone: "off" };
}

// One card. v: the Worker's draftView. -> {head, player, line, when, why, quote, sources: [{label, url}], note,
// reason, spin, buttons: [] | ["cancel", "save"] | ["dismiss"], tone}
export function draftCardView(v, nowS = Date.now() / 1000) {
  if (v?.card === "flag") return flagCardView(v, nowS);                                  // ID2
  const who = `${v?.player || ""}${v?.owner ? ` · ${v.owner}` : v?.scope === "free agent" ? " · free agent" : ""}`;
  const base = { head: "", player: who, line: String(v?.line || ""), when: String(v?.return_text || ""),
    why: String(v?.why || ""), quote: String(v?.quote || ""),
    sources: (Array.isArray(v?.sources) ? v.sources : []).map((s) => ({ label: sourceLabel(s), url: safeUrl(s?.url) }))
      .filter((s) => s.url).slice(0, 5),
    note: "", reason: "", spin: false, buttons: [], tone: "" };
  const st = v?.state;
  if (st === "applied") return { ...base, head: "Saved", note: savedNote(v.code), tone: "ok" };
  if (st === "refused" || st === "needs_nick") {
    return { ...base, head: "Not saved", reason: `Not saved: ${sentence(v.reason || "the engine refused it")}`, tone: "no" };
  }
  if (st === "cancelled") return { ...base, head: v.saveable ? "Cancelled" : "Dismissed", tone: "off" };
  if (st === "confirmed") return { ...base, head: "Saving", spin: true, note: "About a minute." };
  if (st === "expired") {
    const why = /newer draft/i.test(String(v.reason || "")) ? "A newer draft replaced it." : "This card expired.";
    return { ...base, head: "Expired", reason: why, tone: "off" };
  }
  if (st === "checked" && (!v.expires || nowS <= v.expires)) {
    if (!v.saveable) return { ...base, head: "Nothing to save", reason: sentence(v.why_not || "no entry line"), buttons: ["dismiss"] };
    return { ...base, head: "Save this injury entry?", buttons: ["cancel", "save"] };
  }
  return { ...base, head: "Expired", reason: "This card expired.", tone: "off" };
}

// The panel's one line, or null when there is nothing to show. ID2: it counts every waiting card, drafts and flag cards
// alike ("Waiting for you · 4").
export function draftsSummary(list) {
  if (!Array.isArray(list) || !list.length) return null;
  const waiting = list.filter((v) => v.state === "checked").length;
  const saving = list.filter((v) => v.state === "confirmed").length;
  if (waiting) return `Waiting for you · ${waiting}${saving ? ` · ${saving} saving` : ""}`;
  if (saving) return `Saving · ${saving}`;
  return `Recent cards · ${list.length}`;
}

// Poll faster while one is being saved; slower while one waits.
export const draftsBusy = (list) => Array.isArray(list) && list.some((v) => v.state === "confirmed");
export const draftsWaiting = (list) => Array.isArray(list) && list.some((v) => v.state === "checked");
