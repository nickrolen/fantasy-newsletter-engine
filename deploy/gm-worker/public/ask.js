// R2a (claude/HANDOFF_R2A_MY_TEAM_TRADE_CENTER_2026-12-14.md s.2.6): the hub's Trade Center links "Price it in your
// GM ›" to this page with the trade written into the chat box: <this page>#ask=<the text, URI-encoded>. app.js puts
// the text in the box once he is in his chat and NEVER sends it: a pricing uses one of his day's 3 only when he taps
// Send himself. The pure part (test/r2a.test.js tests it).

export const ASK_MAX = 4000;            // the box's maxlength (index.html)

// "#ask=Price%20this%20trade%3A%20..." -> "Price this trade: ..."; anything else -> null. One line, trimmed.
export function askFromHash(hash) {
  const m = /^#ask=([^&#]*)$/.exec(String(hash || ""));
  if (!m) return null;
  let t;
  try { t = decodeURIComponent(m[1]); } catch { return null; }
  t = t.replace(/[\u0000-\u001f\u007f]+/g, " ").replace(/\s+/g, " ").trim();
  return t ? t.slice(0, ASK_MAX) : null;
}
