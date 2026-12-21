// GD1 (claude/HANDOFF_GD1_PRICING_CARDS_AND_GRIDS_2026-12-21.md; Nick 12-21: "I sure would like to see my games grid
// here"): the pricing cards' games grid. The engine draws it (hub_v2.grid.plan_view: the hub's own cells, borders and
// week totals, Advice's "Your next 3 weeks · with the move" look) and sends its strings; this keeps them to strings and
// draws them the way the hub's page_grid.grid_html does: seven columns a week, each day a button, a tap opens who
// plays under the grid. Nothing is computed here. textContent only (no HTML from the result).

const S = (x, n = 120) => (typeof x === "string" ? x.slice(0, n) : "");
const B = (x) => x === true;
const KINDS = ["off", "over", "light", "normal"];
const MV = ["up", "dn", "bn"];
export const DOW1 = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"];
export const MAX_WEEKS = 4;          // the next 3 (a 14-day week counts once)
export const MAX_CELLS = 15;         // a 14-day week's days

// The engine's grid view kept to its strings (a malformed result stays small). null: no grid.
export function gridOf(v) {
  if (!v || typeof v !== "object" || !Array.isArray(v.weeks) || !v.weeks.length) return null;
  const line = (l) => (Array.isArray(l) ? [S(l[0], 40), S(l[1], 20), S(l[2], 400)] : ["", "", ""]);
  const weeks = v.weeks.slice(0, MAX_WEEKS).map((w) => ({
    label: S(w?.label, 60), total: S(w?.total, 30), change: S(w?.change, 80),
    dir: ["up", "down"].includes(w?.dir) ? w.dir : "",
    lead: Number.isInteger(w?.lead) && w.lead >= 0 && w.lead < 7 ? w.lead : 0,
    cells: (Array.isArray(w?.cells) ? w.cells : []).slice(0, MAX_CELLS).map((c) => ({
      iso: /^\d{4}-\d\d-\d\d$/.test(String(c?.iso || "")) ? c.iso : "", d: S(c?.d, 3), n: S(c?.n, 8), em: S(c?.em, 40),
      kind: KINDS.includes(c?.kind) ? c.kind : "normal", off: B(c?.off), hole: B(c?.hole), today: B(c?.today),
      mv: MV.includes(c?.mv) ? c.mv : "", aria: S(c?.aria, 160),
      dd: c?.dd && typeof c.dd === "object"
        ? { head: S(c.dd.head, 80), lines: (Array.isArray(c.dd.lines) ? c.dd.lines : []).slice(0, 8).map(line) } : null,
    })),
  }));
  return { weeks, notes: (Array.isArray(v.notes) ? v.notes : []).slice(0, 6).map((x) => S(x, 300)) };
}

// The cell's classes: hub_v2/page_grid.py's _cls (light / overflow / no games; a seat empty by position; the move's
// border: a start gained, a start lost, the bench changed; today).
export function cellClass(c) {
  const k = ["gd-c"];
  if (c.off) k.push("gd-off");
  else if (c.kind === "light") k.push("gd-light");
  else if (c.kind === "over") k.push("gd-over");
  if (c.hole && !c.mv) k.push("gd-hole");
  if (c.mv === "up") k.push("gd-mup");
  else if (c.mv === "dn") k.push("gd-mdn");
  else if (c.mv === "bn") k.push("gd-mbn");
  if (c.today) k.push("gd-today");
  return k.join(" ");
}

function mk(tag, cls, text) {
  const e = document.createElement(tag);
  if (cls) e.className = cls;
  if (text !== undefined) e.textContent = text;
  return e;
}

// The grid, drawn: a head line, each week's label and total (its change coloured), the seven day headers, the blank
// lead cells, the day buttons; one detail box under the grid (a tap shows that day's, a second tap closes it); the
// explanation lines. g: gridOf's.
export function gridEl(g, head = "") {
  const box = mk("div", "gd");
  if (!g) return box;
  if (head) box.append(mk("p", "gd-h", head));
  const dd = mk("div", "gd-dd");
  dd.hidden = true;
  const buttons = [];
  for (const w of g.weeks) {
    const wk = mk("div", "gd-wk");
    const tot = mk("span", null, w.total);
    if (w.change) {
      tot.append(document.createTextNode(" · "));
      tot.append(mk("b", w.dir === "up" ? "gd-up" : w.dir === "down" ? "gd-down" : null, w.change));
    }
    wk.append(mk("b", null, w.label), tot);
    const grid = mk("div", "gd-g");
    for (const d of DOW1) grid.append(mk("span", "gd-dh", d));
    for (let i = 0; i < w.lead; i++) grid.append(mk("span"));
    for (const c of w.cells) {
      const b = mk("button", cellClass(c));
      b.type = "button";
      b.setAttribute("aria-pressed", "false");
      if (c.aria) b.setAttribute("aria-label", c.aria);
      b.append(mk("i", null, c.d), mk("b", null, c.n || "\u00a0"), mk("em", null, c.em));
      b.addEventListener("click", () => {
        const on = b.getAttribute("aria-pressed") !== "true";
        for (const x of buttons) x.setAttribute("aria-pressed", "false");
        dd.textContent = "";
        dd.hidden = true;
        if (!on || !c.dd) return;
        b.setAttribute("aria-pressed", "true");
        dd.append(mk("h4", null, c.dd.head));
        for (const [a, n, t] of c.dd.lines) {
          const p = mk("p");
          p.append(mk("b", null, `${a}${n ? ` (${n})` : ""}:`), document.createTextNode(` ${t}`));
          dd.append(p);
        }
        dd.hidden = false;
      });
      buttons.push(b);
      grid.append(b);
    }
    box.append(wk, grid);
  }
  box.append(dd);
  for (const n of g.notes) box.append(mk("p", "gd-note", n));
  return box;
}

// What the GM reads of a card's grid (the card's text in the history): each week's total and change.
export function gridText(g) {
  if (!g) return "";
  return g.weeks.map((w) => `${w.label}: ${w.total}${w.change ? ` (${w.change})` : ""}`).join("; ");
}
