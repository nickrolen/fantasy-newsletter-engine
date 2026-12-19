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
//               (GET /injury_drafts); AF1: a cancel only clears the card, and his news is still checked again on
//               the engine's schedule -- a new card comes only when the news differs from this one.
//   EXPIRY      the card's valid_until (the engine's injury_drafts.valid_days, at most DRAFT_MAX_DAYS): moveSweep
//               expires it; the engine redrafts only if something changed.
//   HIS GM      draftsText() lists the open drafts in HIS manager block (never cached, never another manager's), so his
//               GM can talk about them; it has no tool to save or change one.
//
// ID2 (claude/HANDOFF_ID2_EVERY_FLAG_A_GM_CARD_2026-12-11.md; Nick 12-11): EVERY OPEN FLAG ON THE HUB'S HOME LINE IS ALSO
// A CARD (the engine's modules/flag_cards). A flag card ("card": "flag") carries its flag's key and kind, the flag's own
// words, what the news said (a passed return date), and 1-4 CHOICES: each a phone-entry line the engine pre-checked, or
// "Keep it as is". Each choice is its own Save (/draft_save with "choice": its index): the Worker writes the row's text
// from the STORED choice (choiceText: never from the page), so the receipt is the chosen line, applied by the same
// path as a drafted entry. Keep's text is KEEP_PREFIX + the player (gm_moves.apply_injury records the acknowledgement
// that quiets the flag). The push also renews open flag cards (renew: their valid_until) and closes the cards whose
// flag closed (closed: "No longer needed: ..."). A newer card supersedes an open one of the same player and SUBJECT
// ("injury": a drafted entry or a passed return date; "rest": a rest flag), so an injury card never replaces a rest one.
//
// AF3 (claude/HANDOFF_AF3_AIRTIGHT_INJURY_FILE_2026-12-17.md; Nick 12-17: "when I'm done, I'm fully confident that the
// injury file is fully up to date and accurate"): EVERY CARD SETTLES IN ONE TAP, and one line over them says whether the
// file is complete.
//   A REMOVAL     a draft's line may be "Injury remove: X" (the news, the game logs or Yahoo say he's back): the same
//                 Save and the same path as an entry (gm_moves.apply_injury, the phone path's remove).
//   ENTRY-CHECK   a check that changes nothing about an entry is a flag card of kind "entry-check", with "Keep entry as
//                 is" (a Keep receipt: the engine records Nick's confirmation) and "Remove entry".
//   THE SUMMARY   {"card": "summary"}: the engine's words for the line (checkSummary), one row of kind "injury" and
//                 subject "summary", so it needs no route and each night's replaces the last. It is never a card: the
//                 page (public/drafts.js fileLineView) counts the open cards into it; nothing saves or cancels it.
//
// IS1 (claude/HANDOFF_IS1_INJURY_LEDGER_MINUTES_REST_2026-12-17.md; Nick 12-17): REST PATTERNS THAT END AND MINUTES LIMITS.
//   Four flag cards that are no flag on the hub's line (the engine's modules/flag_cards QUESTIONS): "rest-term" (does his
//   rest pattern last?), "rest-end" (he's cleared, or played both nights: "End his rest pattern"), "rest-keep" (a permanent
//   one he played through) and "limit-check" ("Is his limit lifted?", subject "minutes": it never supersedes an injury
//   card). A draft's line, and a choice, may be "Minutes: X 17 for 3 games" / "Minutes remove: X"; a limit may also end an
//   injury line ("Injury remove: X, minutes 17 for 3 games"): one tap, both entries.
//
// IW2 (claude/HANDOFF_IW2_IL_ALERTS_HUB_AND_GM_2026-12-19.md; Nick 12-19): A MID-WEEK IL CHANGE IS A FLAG CARD TOO,
// kind "il-midweek", subject "il" (it never supersedes an injury, rest or minutes card). It writes no entry: its
// "lines" ([{text, hot}], at most LINES_MAX) say the day, the moves, the rule, the starts and, before tip, his starting
// slot tonight; its choices are a Keep ("Benched, Dana told": the acknowledgement that quiets the flag until he starts
// again) and "Keep it open" ({open: true}: saves nothing; choiceText refuses it, the page only marks it).

export const DRAFT_MAX_DAYS = 7;               // a card waits at most this long, whatever the push says
export const DRAFT_LIST_DAYS = 2;              // a settled card stays on his page this long
export const DRAFT_STATE_DAYS = 30;            // GET /injury_drafts reads back this far
export const DRAFTS_BYTES = 200_000;           // a POST /injury_drafts body
export const DRAFTS_MAX = 40;                  // drafts a push (ID2: the flag cards ride it too)
export const RENEW_MAX = 60;                   // ID2: open flag cards renewed, cards closed, a push
export const KEEP_PREFIX = "Keep as is: ";     // ID2: a Keep receipt's text (= modules/flag_cards.KEEP_PREFIX; a test pins it)
export const FLAG_KINDS = ["return-passed", "rest-flag", "rest-review", "rest-ofs", "entry-check",   // AF3: entry-check
  "rest-term", "rest-end", "rest-keep", "limit-check", "il-midweek"];                                  // IS1, IW2
export const SUBJECTS = ["injury", "rest", "minutes", "il"];                                           // IW2: "il"
export const LINES_MAX = 8;                    // IW2: an IL card's lines
export const SUMMARY_PLAYER = "Injury file";   // AF3: the summary row's "player" (it supersedes by player and subject)
export const RED_MAX = 12;                     // AF3: parts in red a summary
export const CHOICES_MAX = 4;
const CHOICE_RE = /^(Injury|Injury remove|Rest|Rest remove|Minutes|Minutes remove): \S/;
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

function checkNews(n) {
  if (n === null || n === undefined) return null;
  if (typeof n !== "object" || Array.isArray(n)) throw new DraftRefused("a card's news is malformed");
  if (!["date", "no-date", "not-checked"].includes(n.status)) throw new DraftRefused("a card's news is malformed");
  const sources = n.sources === undefined || n.sources === null ? [] : n.sources;
  if (!Array.isArray(sources) || sources.length > 5) throw new DraftRefused("a card's sources are malformed");
  if (n.confidence !== null && n.confidence !== undefined && !["high", "medium", "low"].includes(n.confidence)) {
    throw new DraftRefused("a card's confidence is malformed");
  }
  return { status: n.status, return_text: str(n.return_text, 400, "return"), quote: str(n.quote, 400, "quote"),
    reason: str(n.reason, 600, "reason"), sources: sources.map(source), confidence: n.confidence || null,
    date: str(n.date, 10, "date") };
}

// ID2: one flag card, checked. RAISES DraftRefused (never quoting the card).
export function checkFlagCard(d) {
  const key = str(d.key, 12, "key", { nullable: false });
  const flagKey = str(d.flag_key, 12, "flag key", { nullable: false });
  if (!KEY_RE.test(key) || !KEY_RE.test(flagKey)) throw new DraftRefused("a card's key is malformed");
  if (!FLAG_KINDS.includes(d.flag_kind)) throw new DraftRefused("a card's flag kind is malformed");
  if (!SUBJECTS.includes(d.subject)) throw new DraftRefused("a card's subject is malformed");
  if (!["rostered", "free agent", "not rostered"].includes(d.scope)) throw new DraftRefused("a card's scope is malformed");
  const cs = Array.isArray(d.choices) ? d.choices : null;
  if (!cs || cs.length > CHOICES_MAX) throw new DraftRefused("a card's choices are malformed");
  const player = str(d.player, 80, "player", { nullable: false });
  let keeps = 0, opens = 0;
  const choices = cs.map((c) => {
    if (!c || typeof c !== "object" || Array.isArray(c)) throw new DraftRefused("a card's choice is malformed");
    const label = str(c.label, 80, "choice label", { nullable: false });
    if (c.keep === true) { keeps++; return { label, keep: true }; }
    if (c.open === true) { opens++; return { label, open: true }; }                       // IW2: saves nothing
    const line = str(c.line, 256, "choice line", { nullable: false });
    if (!CHOICE_RE.test(line)) throw new DraftRefused("a card's choice isn't an injury, rest or minutes entry");
    return { label, line };
  });
  if (keeps > 1) throw new DraftRefused("a card has more than one Keep");
  if (opens > 1 || (opens && d.flag_kind !== "il-midweek")) throw new DraftRefused("only an IL card keeps itself open");
  const ls = d.lines === undefined || d.lines === null ? [] : d.lines;                    // IW2
  if (!Array.isArray(ls) || ls.length > LINES_MAX) throw new DraftRefused("a card's lines are malformed");
  const lines = ls.map((x) => {
    if (!x || typeof x !== "object" || Array.isArray(x)) throw new DraftRefused("a card's line is malformed");
    return { text: str(x.text, 240, "card line", { nullable: false }), hot: x.hot === true };
  });
  const until = Date.parse(String(d.valid_until || ""));
  if (!Number.isFinite(until)) throw new DraftRefused("a card's valid_until is malformed");
  return {
    key, card: "flag", flag_kind: d.flag_kind, flag_key: flagKey, subject: d.subject, player, scope: d.scope,
    owner: str(d.owner, 40, "owner"), title: str(d.title, 60, "title"), why: str(d.why, 300, "why"),
    note: str(d.note, 300, "note"), news: checkNews(d.news), choices, line: null, saveable: choices.length > 0,
    why_not: choices.length ? null : "No choice can be saved tonight.", drafted_at: str(d.drafted_at, 40, "time"),
    valid_until_ms: until, ...(lines.length ? { lines } : {}),
  };
}

// AF3: the line over his cards, checked. RAISES DraftRefused.
export function checkSummary(d) {
  const key = str(d.key, 12, "key", { nullable: false });
  if (!KEY_RE.test(key)) throw new DraftRefused("the summary's key is malformed");
  if (!Array.isArray(d.red) || d.red.length > RED_MAX) throw new DraftRefused("the summary's red parts are malformed");
  const until = Date.parse(String(d.valid_until || "")), built = Date.parse(String(d.built_at || ""));
  if (!Number.isFinite(until) || !Number.isFinite(built)) throw new DraftRefused("the summary's times are malformed");
  return {
    key, card: "summary", subject: "summary", player: SUMMARY_PLAYER, line: null, saveable: false,
    why_not: "The summary line has nothing to save.", head: str(d.head, 200, "summary", { nullable: false }),
    tail: str(d.tail, 80, "summary", { nullable: false }), clear: str(d.clear, 200, "summary", { nullable: false }),
    stale: str(d.stale, 200, "summary", { nullable: false }), note: str(d.note, 400, "note"),
    red: d.red.map((x) => str(x, 400, "red part", { nullable: false })), built_ms: built, valid_until_ms: until,
  };
}

// One pushed draft, checked: what the card and the apply need. RAISES DraftRefused (never quoting the draft).
export function checkDraft(d) {
  if (!d || typeof d !== "object" || Array.isArray(d)) throw new DraftRefused("a draft is malformed");
  if (d.card === "flag") return checkFlagCard(d);                                         // ID2
  if (d.card === "summary") return checkSummary(d);                                       // AF3
  const key = str(d.key, 12, "key", { nullable: false });
  if (!KEY_RE.test(key)) throw new DraftRefused("a draft's key is malformed");
  const line = str(d.line, 256, "line");
  if (line !== null && !/^(Injury( remove)?|Minutes): \S/.test(line)) throw new DraftRefused("a draft's line isn't an injury entry");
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
    key, line, saveable, why_not: whyNot, subject: "injury",
    player: str(d.player, 80, "player", { nullable: false }), scope: d.scope, owner: str(d.owner, 40, "owner"),
    draft_kind: d.draft_kind, trigger: str(d.trigger, 300, "trigger"), injury: str(d.injury, 80, "injury"),
    return_text: str(d.return_text, 400, "return"), quote: str(d.quote, 400, "quote"), reason: str(d.reason, 400, "reason"),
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

// ID2: the push's renew list ([{key, valid_until}]) and closed list ([{key, why}]). RAISE DraftRefused.
export function checkRenew(body) {
  const rs = body?.renew ?? [];
  if (!Array.isArray(rs) || rs.length > RENEW_MAX) throw new DraftRefused("bad renew");
  return rs.map((r) => {
    if (!r || typeof r !== "object" || !KEY_RE.test(String(r.key || ""))) throw new DraftRefused("a renewed card is malformed");
    const until = Date.parse(String(r.valid_until || ""));
    if (!Number.isFinite(until)) throw new DraftRefused("a renewed card's valid_until is malformed");
    return { key: r.key, until_ms: until };
  });
}

export function checkClosed(body) {
  const cs = body?.closed ?? [];
  if (!Array.isArray(cs) || cs.length > RENEW_MAX) throw new DraftRefused("bad closed");
  return cs.map((c) => {
    if (!c || typeof c !== "object" || !KEY_RE.test(String(c.key || ""))) throw new DraftRefused("a closed card is malformed");
    const why = str(c.why, 200, "why", { nullable: false });
    if (!why.startsWith("No longer needed: ")) throw new DraftRefused("a closed card says why: \"No longer needed: ...\"");
    return { key: c.key, why };
  });
}

// ID2: the receipt's text for choice i of a stored flag card -- the stored line, or Keep's. RAISES DraftRefused.
export function choiceText(c, i) {
  if (!c || c.card !== "flag") throw new DraftRefused("only a flag card has choices");
  const cs = Array.isArray(c.choices) ? c.choices : [];
  if (!Number.isInteger(i) || i < 0 || i >= cs.length) throw new DraftRefused("no such choice");
  if (cs[i].open) throw new DraftRefused("Keep it open saves nothing");                     // IW2
  return cs[i].keep ? `${KEEP_PREFIX}${c.player}` : cs[i].line;
}

// What the page gets for one draft row (his own; never another manager's).
export function draftView(r, check) {
  const c = check || {};
  if (c.card === "summary") {                                                             // AF3
    return { id: r.id, card: "summary", state: r.state, head: c.head || "", tail: c.tail || "", clear: c.clear || "",
      stale: c.stale || "", note: c.note || null, red: Array.isArray(c.red) ? c.red : [], built_ms: c.built_ms || null };
  }
  if (c.card === "flag") {                                                                // ID2
    return { id: r.id, card: "flag", state: r.state, code: r.code || null, reason: r.reason || null,
      expires: r.valid_until || null, confirmed_ms: r.confirmed_ms || null, line: r.text || null,
      saveable: c.saveable === true, why_not: c.why_not || null, player: c.player || "", scope: c.scope || null,
      owner: c.owner || null, flag_kind: c.flag_kind || null, title: c.title || null, why: c.why || null,
      note: c.note || null, news: c.news || null, drafted_at: c.drafted_at || null,
      choices: (Array.isArray(c.choices) ? c.choices : []).map((x) => (x.keep ? { label: x.label, keep: true }
        : x.open ? { label: x.label, open: true } : { label: x.label, line: x.line })),
      lines: Array.isArray(c.lines) ? c.lines.map((x) => ({ text: String(x?.text || ""), hot: x?.hot === true })) : [],
      chosen: Number.isInteger(c.chosen) ? c.chosen : null };
  }
  return { id: r.id, state: r.state, code: r.code || null, reason: r.reason || null, expires: r.valid_until || null,
    confirmed_ms: r.confirmed_ms || null, line: r.text || null, saveable: c.saveable === true, why_not: c.why_not || null,
    player: c.player || "", scope: c.scope || null, owner: c.owner || null, draft_kind: c.draft_kind || null,
    trigger: c.trigger || null, injury: c.injury || null, return_text: c.return_text || null, quote: c.quote || null,
    why: c.reason || null, sources: Array.isArray(c.sources) ? c.sources : [], confidence: c.confidence || null,
    drafted_at: c.drafted_at || null };
}

// His GM's block: the drafts waiting for his Save (the commissioner's only; "" when there are none).
export function draftsText(rows) {
  const live = rows.filter((r) => r.state === "checked" || r.state === "confirmed");
  const open = live.filter((r) => r.check?.card !== "summary");
  const sum = live.find((r) => r.check?.card === "summary")?.check;                        // AF3
  const file = sum ? `\nThe injury file, at the last nightly check: ${sum.red?.length ? [`${sum.head}, ${sum.tail}.`, ...sum.red].join(" ") : `${sum.clear}${open.length ? ", once the cards above are settled" : ""}.`}` : "";
  const head = "Cards waiting for him (the league's nightly run makes them: drafted injury entries from the news, and a "
    + "card for every open flag on the hub's Home line -- a passed return date, a rest pattern, a rest entry to review "
    + "-- and for a rest pattern that may be over or a minutes limit to check, and for a mid-week IL change (a player "
    + "brought up from IL outside the Monday window: he must stay benched until the next window; Nick benches him in "
    + "Yahoo and tells the manager), each with its choices; they sit at the top of his page; only his tap on a Save writes one, through the same "
    + "checks as a phone entry; you can't save or change them -- talk about them, quote their sources, and say which "
    + "choice you'd take and why):";
  if (!open.length) return `${head} none waiting.${file}`;
  const lines = open.slice(0, DRAFTS_PROMPT).map((r) => {
    const c = r.check || {};
    if (c.card === "flag") {                                                              // ID2
      const who = `${c.player}${c.owner ? ` (${c.owner}'s)` : c.scope === "free agent" ? " (free agent)" : ""}`;
      const news = c.news ? ` News: ${c.news.return_text || c.news.status}${c.news.reason ? ` (${c.news.reason})` : ""}.` : "";
      const il = c.flag_kind === "il-midweek";                                             // IW2: its lines, its labels
      const lines = il && Array.isArray(c.lines) ? ` ${c.lines.map((x) => x.text).join(" ")}` : "";
      const opts = (c.choices || []).map((x) => (il ? `"${x.label}"` : x.keep ? "keep it as is" : `"${x.line}"`)).join(" | ");
      const what = r.state === "confirmed" ? ` (saving now: "${r.text}")` : "";
      return `- ${who}: ${c.title || "flag"}. ${c.why || ""}${lines}${c.note ? ` ${c.note}` : ""}${news} Choices: ${opts || "none"}${what}.`;
    }
    const what = r.state === "confirmed" ? " (saving now)" : c.saveable ? "" : ` (nothing to save: ${c.why_not || "no line"})`;
    const src = (c.sources || []).slice(0, 3).map((s) => [s.outlet, s.date].filter(Boolean).join(" ")).filter(Boolean);
    return `- ${c.player}${c.owner ? ` (${c.owner}'s)` : c.scope === "free agent" ? " (free agent)" : ""}: `
      + `${r.text ? `"${r.text}"` : c.return_text || "no date"}${what}. ${c.reason || ""}`
      + `${src.length ? ` Sources: ${src.join("; ")}.` : ""}`;
  });
  const more = open.length > DRAFTS_PROMPT ? `\n(${open.length - DRAFTS_PROMPT} more on his page.)` : "";
  return `${head}\n${lines.join("\n")}${more}${file}`;
}
