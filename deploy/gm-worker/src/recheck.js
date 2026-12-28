// GM6 (claude/HANDOFF_GM6_GM_AND_TRADE_WATCH_2026-12-22.md s.1): a card when a plan stops working. The engine's nightly
// re-check (move_ledger.recheck_cards) rides in the snapshot as "ledger_recheck"; /snapshot takes it OUT (its own KV key,
// never the prompt every GM shares) and each manager reads only his own: his page through /move_status ("plans") and his
// GM's own block. The pure parts:
//   takeRecheck(snap)        removes it from the snapshot (and its error text from "missing"); {value, failed}
//   rowsFor(stored, m)       HIS cards as the page gets them, strings only
//   recheckText(stored, m)   his GM's lines ("" with none)

export const RECHECK_KEY = "ledger_recheck";
const str = (x, n) => (typeof x === "string" ? x.replace(/[\u0000-\u001f\u007f]/g, " ").slice(0, n) : "");

export function takeRecheck(snap) {
  const v = snap.ledger_recheck;
  const failed = !!snap.missing && typeof snap.missing === "object" && "ledger_recheck" in snap.missing;
  delete snap.ledger_recheck;
  if (failed) delete snap.missing.ledger_recheck;         // its error can name a player: not for every GM
  const ok = v && typeof v === "object" && v.by_manager && typeof v.by_manager === "object";
  return { value: ok ? { as_of: v.as_of || null, by_manager: v.by_manager } : null, failed };
}

// What /snapshot stores: this run's; when the run couldn't re-check, the cards before it, marked (never a silent gap).
export function nextStored(taken, prev) {
  if (taken.value) return taken.value;
  if (taken.failed && prev?.by_manager) return { ...prev, stale: true };
  return null;
}

export function rowsFor(stored, m) {
  const list = stored?.by_manager && Object.hasOwn(stored.by_manager, m) ? stored.by_manager[m] : null;
  return (Array.isArray(list) ? list : []).slice(0, 10).map((c) => ({
    entry: Number.isInteger(c?.entry) ? c.entry : null, text: str(c?.text, 400), day: str(c?.day, 20),
    head: str(c?.head, 120), why: str(c?.why, 400), stale: stored.stale === true, as_of: str(stored.as_of, 40),
    alternatives: (Array.isArray(c?.alternatives) ? c.alternatives : []).slice(0, 4)
      .map((a) => ({ label: str(a?.label, 160), entry: str(a?.entry, 300), price: str(a?.price, 400), when: str(a?.when, 120) }))
      .filter((a) => a.label && a.price),
  })).filter((c) => c.entry !== null && c.head && c.why);
}

export function recheckText(stored, m) {
  const rows = rowsFor(stored, m);
  if (!rows.length) return "";
  const out = ["His plans that don't hold as things stand (the engine's re-check on the last run; only he sees these, on a card "
    + "at the top of his chat with a Price button for each alternative):"];
  for (const c of rows) {
    out.push(`- Entry ${c.entry} (${c.text}). ${c.head}: ${c.why}`);
    for (const a of c.alternatives) out.push(`  The ledger would take instead: ${a.entry}. Priced as "${a.price}".`);
    if (c.stale) out.push(`  The last run couldn't re-check it: this is as of ${c.as_of.slice(0, 16).replace("T", " ")} Pacific.`);
  }
  out.push("Until it's replaced or holds again, ALL of his group-chat moves for that window stop there. A new plan replaces it on "
    + "its own when it keeps the same claims and says what happens to the player he was bringing up from IL (up, or dropped): he "
    + "makes it the way he makes any group-chat move. A claim can't be changed or taken back this way. Help him pick one. Keep \"; without entry N\" when you propose a pricing of a plan that replaces entry N.");
  return out.join("\n");
}
