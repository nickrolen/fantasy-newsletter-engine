// GD1 (claude/HANDOFF_GD1_PRICING_CARDS_AND_GRIDS_2026-12-21.md; Nick 12-21: "I sure would like to see my games grid
// here"): the pricing cards' games grid. The engine draws it (hub_v2.grid.plan_view: the hub's own cells, borders and
// week totals, Advice's "Your next 3 weeks · with the move" look) and sends its strings; this keeps them to strings and
// draws them the way the hub's page_grid.grid_html does: seven columns a week, each day a button, a tap opens who
// plays under the grid. Nothing is computed here. textContent only (no HTML from the result).
//
// GG1 (claude/HANDOFF_GG1_GAMES_GRID_DO_NOTHING_2026-12-30.md; Nick 12-30: "what my lineup looks like over the next 3
// weeks if I did nothing and made no moves, and then what it would look like if I made ONLY this one move"): each week
// has a second line (who comes and goes, the win chance), and under the grid is a card per player who can come back from
// IL: "Leave him in IL", or activate him and cut someone. The engine sends the default's weeks, the days each other
// choice redraws and every card's words; a tap puts that choice's in place.

const S = (x, n = 120) => (typeof x === "string" ? x.slice(0, n) : "");
const B = (x) => x === true;
const KINDS = ["off", "over", "light", "normal"];
const MV = ["up", "dn", "bn"];
export const DOW1 = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"];
export const MAX_WEEKS = 4;          // the next 3 (a 14-day week counts once)
export const MAX_CELLS = 15;         // a 14-day week's days

export const MAX_STATES = 16;        // two players back from IL, four choices each (do_nothing.MAX_STATES)

const cellOf = (c) => ({
  iso: /^\d{4}-\d\d-\d\d$/.test(String(c?.iso || "")) ? c.iso : "", d: S(c?.d, 3), n: S(c?.n, 8), em: S(c?.em, 40),
  kind: KINDS.includes(c?.kind) ? c.kind : "normal", off: B(c?.off), hole: B(c?.hole), today: B(c?.today),
  mv: MV.includes(c?.mv) ? c.mv : "", aria: S(c?.aria, 160),
  dd: c?.dd && typeof c.dd === "object"
    ? { head: S(c.dd.head, 80), lines: (Array.isArray(c.dd.lines) ? c.dd.lines : []).slice(0, 8).map(lineOf) } : null,
});
const lineOf = (l) => (Array.isArray(l) ? [S(l[0], 40), S(l[1], 20), S(l[2], 400)] : ["", "", ""]);
const headOf = (w) => ({ total: S(w?.total, 30), change: S(w?.change, 80), dir: ["up", "down"].includes(w?.dir) ? w.dir : "",
  ...(typeof w?.win === "string" ? { who: S(w.who, 160), win: S(w.win, 40) } : {}) });
const whole = (x, max) => Number.isInteger(x) && x >= 0 && x < max;
const arr = (x, n) => (Array.isArray(x) ? x.slice(0, n) : []);

// The engine's grid view kept to its strings (a malformed result stays small). null: no grid.
export function gridOf(v) {
  if (!v || typeof v !== "object" || !Array.isArray(v.weeks) || !v.weeks.length) return null;
  const weeks = v.weeks.slice(0, MAX_WEEKS).map((w) => ({
    label: S(w?.label, 60), ...headOf(w),
    lead: whole(w?.lead, 7) ? w.lead : 0,
    cells: arr(w?.cells, MAX_CELLS).map(cellOf),
  }));
  const alt = altOf(v, weeks);
  return { weeks, notes: arr(v.notes, 6).map((x) => S(x, 300)), ...(alt ? { alt } : {}) };
}

// GG1: the choices, small enough to ride in the stored card: every string once ("s"), every day's detail once ("dd").
//   more:   [place of the default's week, its head line, [[place of the day, the cell without its detail, detail or -1]]]
//   states: [[each week's place in weeks + more], [[title, why, note, [[line, small line, state, picked]]]], [note]]
// null when there is nothing to choose, or the view doesn't hold together (then the default is all he sees).
function altOf(v, weeks) {
  const st = arr(v.states, MAX_STATES), more = arr(v.more, 48);
  if (!st.length || !arr(st[0]?.cards, 4).length) return null;
  const s = [], at = new Map(), dd = [], ddAt = new Map();
  const put = (x, n) => { const t = S(x, n); if (!at.has(t)) { at.set(t, s.length); s.push(t); } return at.get(t); };
  const n = weeks.length + more.length;
  const outMore = [], outStates = [];
  for (const w of more) {
    if (!whole(w?.of, weeks.length)) return null;
    const cells = [];
    for (const [i, c] of Object.entries(w.cells || {})) {
      if (!whole(Number(i), weeks[w.of].cells.length)) return null;
      const x = cellOf(c), k = x.dd ? JSON.stringify(x.dd) : "";
      if (k && !ddAt.has(k)) { ddAt.set(k, dd.length); dd.push(x.dd); }
      const small = { n: x.n, em: x.em, kind: x.kind, off: x.off, hole: x.hole, mv: x.mv };
      for (const f of Object.keys(small)) if (small[f] === weeks[w.of].cells[Number(i)][f]) delete small[f];
      cells.push([Number(i), small, put(x.aria, 160), k ? ddAt.get(k) : -1]);
    }
    outMore.push([w.of, headOf(w), cells]);
  }
  for (const x of st) {
    const ws = arr(x?.w, MAX_WEEKS);
    if (ws.length !== weeks.length || !ws.every((i) => whole(i, n))) return null;
    const cards = arr(x.cards, 4).map((c) => [put(c?.title, 120), put(c?.why, 200), put(c?.note, 240),
      arr(c?.choices, 4).map((h) => [put(h?.t, 100), put(h?.s, 100), whole(h?.to, st.length) ? h.to : -1, h?.on === true ? 1 : 0])]);
    if (cards.some((c) => c[3].some((h) => h[2] < 0))) return null;
    outStates.push([ws, cards, arr(x.notes, 6).map((t) => put(t, 300))]);
  }
  return { s, dd, more: outMore, states: outStates };
}

// The weeks, cards and notes of choice k (0: the default): the kept strings put back in place.
export function stateOf(g, k = 0) {
  const a = g.alt;
  if (!a || !a.states[k]) return { weeks: g.weeks, cards: [], notes: g.notes };
  const [ws, cards, notes] = a.states[k];
  const weeks = ws.map((p, i) => {
    if (p < g.weeks.length) return g.weeks[p];
    const [, head, cells] = a.more[p - g.weeks.length];
    const w = { ...g.weeks[i], ...head, cells: g.weeks[i].cells.slice() };
    for (const [j, small, aria, d] of cells) w.cells[j] = { ...w.cells[j], ...small, aria: a.s[aria], dd: d < 0 ? null : a.dd[d] };
    return w;
  });
  return { weeks, notes: notes.map((i) => a.s[i]),
    cards: cards.map(([t, y, n, cs]) => ({ title: a.s[t], why: a.s[y], note: a.s[n],
      choices: cs.map(([x, z, to, on]) => ({ t: a.s[x], s: a.s[z], to, on: on === 1 })) })) };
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

// The grid, drawn: a head line, each week's label and total (its change coloured), GG1's second line, the seven day
// headers, the blank lead cells, the day buttons; one detail box under the grid (a tap shows that day's, a second tap
// closes it); the explanation lines; GG1's cards of choices. g: gridOf's. onState(k): told when a choice is made.
export function gridEl(g, head = "", onState = null) {
  const box = mk("div", "gd");
  if (!g) return box;
  const draw = (k, from = -1) => {
    box.textContent = "";
    if (head) box.append(mk("p", "gd-h", head));
    const st = stateOf(g, k);
    drawWeeks(box, st);
    st.cards.forEach((c, i) => {
      const card = mk("div", "gd-card");
      card.setAttribute("role", "group");
      card.setAttribute("aria-label", c.title);
      card.append(mk("p", "gd-ct", c.title));
      if (c.why) card.append(mk("p", null, c.why));
      for (const h of c.choices) {
        const b = mk("button", "gd-ch");
        b.type = "button";
        b.setAttribute("aria-pressed", h.on ? "true" : "false");
        b.append(mk("b", null, h.t));
        if (h.s) b.append(mk("em", null, h.s));
        b.addEventListener("click", () => { draw(h.to, i); if (onState) onState(h.to); });
        card.append(b);
        if (h.on && i === from) setTimeout(() => { if (b.focus) b.focus({ preventScroll: true }); }, 0);
      }
      if (c.note) card.append(mk("p", null, c.note));
      box.append(card);
    });
  };
  draw(0);
  return box;
}

function drawWeeks(box, g) {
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
    const two = mk("div", "gd-w2");
    if (w.win) two.append(mk("span", null, w.who), mk("span", null, w.win));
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
    box.append(wk, ...(w.win ? [two] : []), grid);
  }
  box.append(dd);
  for (const n of g.notes) box.append(mk("p", "gd-note", n));
}

// What the GM reads of a card's grid (the card's text in the history): each week's total and change.
export function gridText(g) {
  if (!g) return "";
  return g.weeks.map((w) => `${w.label}: ${w.total}${w.change ? ` (${w.change})` : ""}${w.win ? `, ${w.win}` : ""}`).join("; ");
}
