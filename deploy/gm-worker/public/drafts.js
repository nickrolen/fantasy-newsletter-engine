// ID1 (claude/HANDOFF_ID1_DRAFTED_INJURY_ENTRIES_2026-12-09.md): the drafted injury entries' pure parts (the
// commissioner's only). app.js draws them at the top of his chat, from /move_status's "drafts" (the Worker's rows of
// kind "injury"); test/id1.test.js tests these. The card is UI, never model text: the player, the entry line the
// engine wrote, when he's back, the reason, the sources as links, and Save / Cancel. A draft with nothing to save
// shows why, with Dismiss. Save is a receipt (POST /draft_save); the next run writes the entry (about a minute).

export const savedNote = (code) => `Saved (GM #${code}).`;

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

// One card. v: the Worker's draftView. -> {head, player, line, when, why, quote, sources: [{label, url}], note,
// reason, spin, buttons: [] | ["cancel", "save"] | ["dismiss"], tone}
export function draftCardView(v, nowS = Date.now() / 1000) {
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

// The panel's one line, or null when there is nothing to show.
export function draftsSummary(list) {
  if (!Array.isArray(list) || !list.length) return null;
  const waiting = list.filter((v) => v.state === "checked").length;
  const saving = list.filter((v) => v.state === "confirmed").length;
  const bits = [];
  if (waiting) bits.push(`${waiting} waiting`);
  if (saving) bits.push(`${saving} saving`);
  if (!bits.length) bits.push(`${list.length} recent`);
  return `Drafted injury entries · ${bits.join(" · ")}`;
}

// Poll faster while one is being saved; slower while one waits.
export const draftsBusy = (list) => Array.isArray(list) && list.some((v) => v.state === "confirmed");
export const draftsWaiting = (list) => Array.isArray(list) && list.some((v) => v.state === "checked");
