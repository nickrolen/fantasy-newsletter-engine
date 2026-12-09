// ID1 (claude/HANDOFF_ID1_DRAFTED_INJURY_ENTRIES_2026-12-09.md; Nick's four answers, DESIGN_DECISIONS_2026-12-08
// "Item 29"): DRAFTED INJURY ENTRIES, the commissioner's only. The pure parts (src/index.js holds the routes):
//
//   THE PUSH    each nightly, the engine (modules/injury_drafts) drafts injury entries -- it picks the players, Claude
//               reads the news with its sources, the engine writes the entry line and pre-checks it through
//               overrides.py's own checks -- and POSTs them to /injury_drafts with the upload token. checkDraftPush()
//               checks the shape; each draft becomes a moves row of kind "injury" (state "checked": the card), keyed by
//               the engine's draft key (a second push of the same key stores nothing). A newer draft for a player
//               supersedes his older open card (expired, "superseded").
//   THE CARD    one card per draft at the top of HIS page (public/drafts.js): the player, the entry line, the reason,
//               the sources as links, Save / Cancel. A draft with nothing to save (no date in the news, no source, a
//               refused pre-check) shows why, with Dismiss.
//   SAVE        POST /draft_save is GM4's receipt (a code and this Worker's time) and GM4's apply (entry.yml ->
//               run.yml -> apply_entry.py apply --gm -> gm_moves.apply_injury: the same path and checks as a phone
//               issue). The callback (/move_applied) is "applied" or "refused" ("Not saved: <the reason>").
//   CANCEL      /move_cancel (his own row, while the card waits). The engine reads it back the next night
//               (GET /injury_drafts) and doesn't draft him again until his Yahoo tag changes.
//   EXPIRY      the card's valid_until (the engine's injury_drafts.valid_days, at most DRAFT_MAX_DAYS): moveSweep
//               expires it; the engine redrafts only if something changed.
//   HIS GM      draftsText() lists the open drafts in HIS manager block (never cached, never another manager's), so his
//               GM can talk about them; it has no tool to save or change one.

export const DRAFT_MAX_DAYS = 7;               // a card waits at most this long, whatever the push says
export const DRAFT_LIST_DAYS = 2;              // a settled card stays on his page this long
export const DRAFT_STATE_DAYS = 30;            // GET /injury_drafts reads back this far
export const DRAFTS_BYTES = 200_000;           // a POST /injury_drafts body
export const DRAFTS_MAX = 20;                  // drafts a push
export const DRAFTS_PROMPT = 8;                // open drafts named in his prompt

export class DraftRefused extends Error {}

const KEY_RE = /^[0-9a-f]{12}$/;
const CTRL = new RegExp(`[\\x00-\\x1f\\x7f${String.fromCharCode(0x2028, 0x2029)}]`);   // control characters, line breaks

function str(v, max, what, { nullable = true } = {}) {
  if (v === null || v === undefined || v === "") {
    if (nullable) return null;
    throw new DraftRefused(`a draft needs its ${what}`);
  }
  if (typeof v !== "string" || v.length > max || CTRL.test(v)) throw new DraftRefused(`a draft's ${what} is malformed`);
  return v;
}

function source(s) {
  if (!s || typeof s !== "object" || Array.isArray(s)) throw new DraftRefused("a draft's source is malformed");
  const url = str(s.url, 600, "source url", { nullable: false });
  let u;
  try { u = new URL(url); } catch { throw new DraftRefused("a draft's source url is malformed"); }
  if (u.protocol !== "https:") throw new DraftRefused("a draft's source must be https");
  return { url: u.href, title: str(s.title, 200, "source title"), outlet: str(s.outlet, 80, "source outlet"),
    date: str(s.date, 40, "source date") };
}

// One pushed draft, checked: what the card and the apply need. RAISES DraftRefused (never quoting the draft).
export function checkDraft(d) {
  if (!d || typeof d !== "object" || Array.isArray(d)) throw new DraftRefused("a draft is malformed");
  const key = str(d.key, 12, "key", { nullable: false });
  if (!KEY_RE.test(key)) throw new DraftRefused("a draft's key is malformed");
  const line = str(d.line, 256, "line");
  if (line !== null && !/^Injury: \S/.test(line)) throw new DraftRefused("a draft's line isn't an injury entry");
  const saveable = d.saveable === true;
  if (saveable !== (line !== null)) throw new DraftRefused("a draft is saveable exactly when it has a line");
  const whyNot = str(d.why_not, 400, "reason it can't be saved");
  if (!saveable && !whyNot) throw new DraftRefused("a draft with nothing to save must say why");
  if (!["new", "update"].includes(d.draft_kind)) throw new DraftRefused("a draft's kind is malformed");
  if (!["rostered", "free agent"].includes(d.scope)) throw new DraftRefused("a draft's scope is malformed");
  const sources = Array.isArray(d.sources) ? d.sources : null;
  if (!sources || sources.length > 5) throw new DraftRefused("a draft's sources are malformed");
  const until = Date.parse(String(d.valid_until || ""));
  if (!Number.isFinite(until)) throw new DraftRefused("a draft's valid_until is malformed");
  if (d.confidence !== null && d.confidence !== undefined && !["high", "medium", "low"].includes(d.confidence)) {
    throw new DraftRefused("a draft's confidence is malformed");
  }
  return {
    key, line, saveable, why_not: whyNot,
    player: str(d.player, 80, "player", { nullable: false }), scope: d.scope, owner: str(d.owner, 40, "owner"),
    draft_kind: d.draft_kind, trigger: str(d.trigger, 300, "trigger"), injury: str(d.injury, 80, "injury"),
    return_text: str(d.return_text, 120, "return"), quote: str(d.quote, 400, "quote"), reason: str(d.reason, 400, "reason"),
    sources: sources.map(source), confidence: d.confidence || null, drafted_at: str(d.drafted_at, 40, "time"),
    valid_until_ms: until,
  };
}

// The whole push: {manager, drafts, built_at}. RAISES DraftRefused.
export function checkDraftPush(body) {
  const ds = body?.drafts;
  if (!Array.isArray(ds) || ds.length > DRAFTS_MAX) throw new DraftRefused("bad drafts");
  const out = ds.map(checkDraft);
  if (new Set(out.map((d) => d.key)).size !== out.length) throw new DraftRefused("a draft key is repeated");
  return out;
}

// What the page gets for one draft row (his own; never another manager's).
export function draftView(r, check) {
  const c = check || {};
  return { id: r.id, state: r.state, code: r.code || null, reason: r.reason || null, expires: r.valid_until || null,
    confirmed_ms: r.confirmed_ms || null, line: r.text || null, saveable: c.saveable === true, why_not: c.why_not || null,
    player: c.player || "", scope: c.scope || null, owner: c.owner || null, draft_kind: c.draft_kind || null,
    trigger: c.trigger || null, injury: c.injury || null, return_text: c.return_text || null, quote: c.quote || null,
    why: c.reason || null, sources: Array.isArray(c.sources) ? c.sources : [], confidence: c.confidence || null,
    drafted_at: c.drafted_at || null };
}

// His GM's block: the drafts waiting for his Save (the commissioner's only; "" when there are none).
export function draftsText(rows) {
  const open = rows.filter((r) => r.state === "checked" || r.state === "confirmed");
  const head = "Drafted injury entries (the league's nightly run drafts them from the news; each is a card at the top of "
    + "his page; only his tap on Save writes one, through the same checks as a phone entry, and Cancel drops it; you "
    + "can't save or change them -- talk about them, quote their sources, and say what you'd do):";
  if (!open.length) return `${head} none waiting.`;
  const lines = open.slice(0, DRAFTS_PROMPT).map((r) => {
    const c = r.check || {};
    const what = r.state === "confirmed" ? " (saving now)" : c.saveable ? "" : ` (nothing to save: ${c.why_not || "no line"})`;
    const src = (c.sources || []).slice(0, 3).map((s) => [s.outlet, s.date].filter(Boolean).join(" ")).filter(Boolean);
    return `- ${c.player}${c.owner ? ` (${c.owner}'s)` : c.scope === "free agent" ? " (free agent)" : ""}: `
      + `${r.text ? `"${r.text}"` : c.return_text || "no date"}${what}. ${c.reason || ""}`
      + `${src.length ? ` Sources: ${src.join("; ")}.` : ""}`;
  });
  const more = open.length > DRAFTS_PROMPT ? `\n(${open.length - DRAFTS_PROMPT} more on his page.)` : "";
  return `${head}\n${lines.join("\n")}${more}`;
}
