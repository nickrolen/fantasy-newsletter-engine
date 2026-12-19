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
//
// AF3 (claude/HANDOFF_AF3_AIRTIGHT_INJURY_FILE_2026-12-17.md; Nick 12-17): every card settles in one tap. A draft whose
// line removes his entry ("he's back") has "Remove entry"; a check that changes nothing about an entry is a flag card
// with "Keep entry as is". Over the cards, one line from the engine ("card": "summary"; fileLineView): the injury file
// is up to date, or what isn't, in red, with names; the page counts the cards still open into it.

// IS1: a line may end in his minutes limit ("Injury remove: X, minutes 17 for 3 games"), or be one ("Minutes: X 17 for 3 games").
//
// IW2 (claude/HANDOFF_IW2_IL_ALERTS_HUB_AND_GM_2026-12-19.md; Nick 12-19): a mid-week IL change's card (flag_kind
// "il-midweek") has "lines" ([{text, hot}]: the day, the moves, the rule, the starts, his starting slot tonight in red)
// and two choices: its Keep ("Benched, Dana told": saved like any Keep, "Marked: Benched, Dana told (GM #K7Q2).") and
// "Keep it open" ({open: true}: nothing is sent; the page marks the card "Left open" until the next poll). The line over
// the cards counts the open IL cards first, in red (ilLine: "1 mid-week IL change").

export const savedNote = (code) => `Saved (GM #${code}).`;
export const savedLineNote = (line, code) => `Saved: ${line} (GM #${code}).`;      // ID2
export const keptNote = (code) => `Kept as is (GM #${code}).`;                       // ID2
export const markedNote = (label, code) => `Marked: ${label} (GM #${code}).`;      // IW2
export const LEFT_OPEN = "Left open: it stays here until you mark him benched or the window passes.";   // IW2
export const IL_KIND = "il-midweek";
const KEEP_PREFIX = "Keep as is: ";
const REMOVE_RE = /^Injury remove: (\S[^,]*)(, minutes \S.*)?$/;
export const removedNote = (player, code, limit) => `Removed ${player}'s injury entry${limit ? " and recorded his minutes limit" : ""} (GM #${code}).`;   // AF3, IS1
export const LINE_STALE_MS = 30 * 3600e3;          // AF3: the nightly writes a line a day; older than this, it didn't run

const sentence = (s) => {
  s = String(s || "").trim();
  if (!s) return "";
  return s.charAt(0).toUpperCase() + s.slice(1) + (/[.!?]$/.test(s) ? "" : ".");
};

// AF3: why a Save was refused, in words for the card: what is wrong, never where else to enter it.
export function refusedWhy(reason, line = "") {
  const s = String(reason || "");
  if (REMOVE_RE.test(line) && /has no injury entry/.test(s)) return "there was no entry to remove";
  return s.split(/(?<=[.!?])\s+(?=[A-Z])/).filter((x) => !/`|\bInjury( remove)?:|\bRest( remove)?:|\bMinutes( remove)?:|phone entry|GitHub/i.test(x))
    .join(" ").trim() || "the engine refused it";
}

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
export function flagCardView(v, nowS = Date.now() / 1000, leftOpen = false) {
  const who = `${v?.player || ""}${v?.owner ? ` · ${v.owner}` : v?.scope === "free agent" ? " · free agent" : ""}`;
  const n = v?.news && typeof v.news === "object" ? v.news : null;
  const base = { card: "flag", head: String(v?.title || "Flag"), player: who, why: String(v?.why || ""),
    cardNote: String(v?.note || ""), when: n ? String(n.return_text || "") : "", newsWhy: n ? String(n.reason || "") : "",
    quote: n ? String(n.quote || "") : "",
    sources: (n && Array.isArray(n.sources) ? n.sources : []).map((s) => ({ label: sourceLabel(s), url: safeUrl(s?.url) }))
      .filter((s) => s.url).slice(0, 5),
    line: "", note: "", reason: "", spin: false, choices: [], buttons: [], tone: "",
    lines: (Array.isArray(v?.lines) ? v.lines : []).map((x) => ({ text: String(x?.text || ""), hot: x?.hot === true }))
      .filter((x) => x.text) };                                                            // IW2
  const cs = (Array.isArray(v?.choices) ? v.choices : []).map((c, i) => ({ i, label: String(c?.label || ""),
    line: c?.keep || c?.open ? "" : String(c?.line || ""), keep: c?.keep === true, open: c?.open === true }));
  const text = String(v?.line || "");
  const kept = text.startsWith(KEEP_PREFIX);
  const st = v?.state;
  const il = v?.flag_kind === IL_KIND;                                                     // IW2
  if (st === "applied" && il && kept) {
    return { ...base, head: "Marked", note: markedNote(cs.find((c) => c.keep)?.label || "Benched", v.code), tone: "ok" };
  }
  if (st === "applied") return { ...base, head: kept ? "Kept" : "Saved", note: kept ? keptNote(v.code)
    : REMOVE_RE.test(text) ? removedNote(REMOVE_RE.exec(text)[1], v.code, REMOVE_RE.exec(text)[2]) : savedLineNote(text, v.code), tone: "ok" };
  if (st === "refused" || st === "needs_nick") {
    return { ...base, head: "Not saved", line: kept ? "" : text, reason: `Not saved: ${sentence(refusedWhy(v.reason, text))}`, tone: "no" };
  }
  if (st === "cancelled") return { ...base, head: "Dismissed", tone: "off" };
  if (st === "confirmed") return { ...base, head: "Saving", spin: true, line: kept ? (il ? "" : "Keep as is") : text, note: "About a minute." };
  if (st === "expired") {
    const r = String(v.reason || "");
    const why = /^No longer needed/.test(r) ? sentence(r) : /newer/i.test(r) ? "A newer card replaced it." : "This card expired.";
    return { ...base, head: "Closed", reason: why, tone: "off" };
  }
  if (st === "checked" && (!v.expires || nowS <= v.expires)) {
    if (!cs.length) return { ...base, reason: sentence(v.why_not || "no choice can be saved tonight"), buttons: ["dismiss"] };
    return { ...base, choices: cs, ...(leftOpen ? { note: LEFT_OPEN } : {}) };
  }
  return { ...base, head: "Closed", reason: "This card expired.", tone: "off" };
}

// One card. v: the Worker's draftView. -> {head, player, line, when, why, quote, sources: [{label, url}], note,
// reason, spin, buttons: [] | ["cancel", "save"] | ["dismiss"], tone}
export function draftCardView(v, nowS = Date.now() / 1000, leftOpen = false) {
  if (v?.card === "flag") return flagCardView(v, nowS, leftOpen);                        // ID2
  const who = `${v?.player || ""}${v?.owner ? ` · ${v.owner}` : v?.scope === "free agent" ? " · free agent" : ""}`;
  const base = { head: "", player: who, line: String(v?.line || ""), when: String(v?.return_text || ""),
    why: String(v?.why || ""), quote: String(v?.quote || ""),
    sources: (Array.isArray(v?.sources) ? v.sources : []).map((s) => ({ label: sourceLabel(s), url: safeUrl(s?.url) }))
      .filter((s) => s.url).slice(0, 5),
    note: "", reason: "", spin: false, buttons: [], tone: "" };
  const st = v?.state;
  const remove = REMOVE_RE.exec(base.line);                                                // AF3
  if (st === "applied") return { ...base, head: remove ? "Removed" : "Saved", note: remove ? removedNote(remove[1], v.code, remove[2]) : savedNote(v.code), tone: "ok" };
  if (st === "refused" || st === "needs_nick") {
    return { ...base, head: "Not saved", reason: `Not saved: ${sentence(refusedWhy(v.reason, base.line))}`, tone: "no" };
  }
  if (st === "cancelled") return { ...base, head: v.saveable ? "Cancelled" : "Dismissed", tone: "off" };
  if (st === "confirmed") return { ...base, head: remove ? "Removing" : "Saving", spin: true, note: "About a minute." };
  if (st === "expired") {
    if (/^No longer needed/.test(String(v.reason || ""))) return { ...base, head: "Closed", reason: sentence(v.reason), tone: "off" };
    const why = /newer draft/i.test(String(v.reason || "")) ? "A newer draft replaced it." : "This card expired.";
    return { ...base, head: "Expired", reason: why, tone: "off" };
  }
  if (st === "checked" && (!v.expires || nowS <= v.expires)) {
    if (!v.saveable) return { ...base, head: "Nothing to save", reason: sentence(v.why_not || "no entry line"), buttons: ["dismiss"] };
    if (remove) return { ...base, head: "Remove his injury entry?", buttons: ["cancel", "remove"] };                     // AF3
    if (/^Minutes: /.test(base.line)) return { ...base, head: "Save his minutes limit?", buttons: ["cancel", "save"] };   // IS1
    return { ...base, head: "Save this injury entry?", buttons: ["cancel", "save"] };
  }
  return { ...base, head: "Expired", reason: "This card expired.", tone: "off" };
}

// AF3: the line over his cards. rows: every draft row of /move_status, the summary's included. null with no summary.
// -> {text, red, parts: [the red parts, named], note}. The words are the engine's; the page counts the open cards into
// them, so the line moves as he settles them: "Injury file: 21 entries · 25 checked on schedule · 3 waiting for you ·
// 0 missed", then "Injury file up to date as of Thu 12-17, 12:14 AM Pacific". In red: anything the engine named, a Save
// that was refused since, or no new line for LINE_STALE_MS (the nightly check didn't run).
export function fileLineView(rows, nowMs = Date.now()) {
  const list = Array.isArray(rows) ? rows : [];
  const s = list.filter((v) => v?.card === "summary" && v.state === "checked").sort((a, b) => (b.built_ms || 0) - (a.built_ms || 0))[0];
  if (!s) return null;
  const cards = cardsOnly(list), n = (st) => cards.filter((v) => v.state === st).length;
  const waiting = n("checked"), saving = n("confirmed");
  const lost = cards.filter((v) => (v.state === "refused" || v.state === "needs_nick") && (v.confirmed_ms || 0) >= (s.built_ms || 0));
  const parts = [...(Array.isArray(s.red) ? s.red : [])];
  if (nowMs - (s.built_ms || 0) > LINE_STALE_MS) parts.unshift(s.stale);
  if (lost.length) parts.push(`${lost.length} not saved: ${lost.map((v) => v.player).join(", ")}. A new card comes tonight.`);
  const red = parts.length > 0;
  const text = !red && !waiting && !saving ? s.clear
    : [s.head, `${waiting} waiting for you`, ...(saving ? [`${saving} saving`] : []), s.tail].join(" · ");
  return { text, red, parts, note: s.note || "" };
}

// IW2: the open mid-week IL cards, counted on their own for the line over the cards ("2 mid-week IL changes"), or "".
export function ilLine(rows) {
  const n = (Array.isArray(rows) ? rows : []).filter((v) => v?.card === "flag" && v.flag_kind === IL_KIND
    && v.state === "checked").length;
  return n ? `${n} mid-week IL change${n === 1 ? "" : "s"}` : "";
}

// AF3: his cards: every draft row but the summary.
export const cardsOnly = (list) => (Array.isArray(list) ? list.filter((v) => v?.card !== "summary") : []);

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
