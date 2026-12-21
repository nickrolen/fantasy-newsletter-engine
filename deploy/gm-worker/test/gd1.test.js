// GD1 (claude/HANDOFF_GD1_PRICING_CARDS_AND_GRIDS_2026-12-21.md): the pricing cards show the games grid. Nick 12-21:
// "I sure would like to see my games grid here." The move card carries the engine's grid with the move (gm_price's
// grid.view: the hub's own cells, borders and week totals), the trade card both teams' (his first); the page draws
// them as the hub's grid does (public/grid.js) and a day's tap opens who plays. The GM never writes "; weeks" into a
// request he didn't ask for (12-21: "Why does it say 'weeks 9-10' only!"). Made-up league (Marcus, Tyler, Dana,
// Jordan): test/gd1_cards.json is the engine's own output on the synthetic league (tests/test_gd1_plan_grid.py).
import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";

import { gridOf, cellClass, gridEl, gridText, MAX_CELLS } from "../public/grid.js";
import { resultCard, tradeResultCard, fitGrids, GRID_CHARS } from "../public/pricing.js";
import { PROPOSE_DEF, PROPOSE_TRADE_DEF } from "../src/pricing.js";
import { makeDocument } from "./fake_dom.js";

const CARDS = JSON.parse(readFileSync(new URL("./gd1_cards.json", import.meta.url), "utf8"));
const PROMPT = readFileSync(new URL("../src/prompt.js", import.meta.url), "utf8");

test("the move card carries the engine's grid: three weeks of seven days, strings only", () => {
  const c = resultCard(CARDS.move, "Marcus: +Arjay Barrow -Fran Wagoner IL+Jay Jonsen", "p1", "j1");
  assert.ok(c.grid, "a grid on the card");
  assert.equal(c.grid.weeks.length, 3);
  for (const w of c.grid.weeks) {
    assert.match(w.label, /^Wk \d+ · /);
    assert.match(w.total, /starts$/);
    assert.match(w.change, /starts/);
    assert.equal(w.cells.length, 7);
    for (const x of w.cells) for (const v of [x.iso, x.d, x.n, x.em, x.aria]) assert.equal(typeof v, "string");
  }
  // the 12-21 shape: weeks 2 and 3 lose starts (Fran's three games a week for Arjay's two), week 1 gains
  const dir = c.grid.weeks.map((w) => w.dir);
  assert.deepEqual(dir, ["up", "down", "down"]);
  assert.ok(c.grid.weeks.some((w) => w.cells.some((x) => x.mv === "dn")) && c.grid.weeks[0].cells.some((x) => x.mv === "up"));
  assert.ok(JSON.stringify(c).length < 20000);
});

test("a result from before GD1 (no grid) draws as before", () => {
  const old = { ...CARDS.move, result: { ...CARDS.move.result, grid: undefined } };
  const c = resultCard(old, "Marcus: +A -B");
  assert.equal(c.grid, undefined);
  assert.equal(gridOf(null), null);
  assert.equal(gridOf({ weeks: [] }), null);
});

test("gridOf keeps the engine's strings and nothing else; a cell's classes are the hub's", () => {
  const g = gridOf({ weeks: [{ label: "Wk 9", total: "40 starts", change: "+2 starts", dir: "up", lead: 9, extra: "x",
    cells: [...Array(30)].map((_, i) => ({ iso: "2026-12-21", d: "21", n: 10, em: "<b>", kind: "weird", mv: "zz",
      hole: "yes", off: false, today: true, dd: { head: "h", lines: [["Play", "3", "A, B, C"]] } })) }], notes: [5, "a note"] });
  const w = g.weeks[0];
  assert.equal(w.lead, 0);                                   // out of range: none
  assert.equal(w.cells.length, MAX_CELLS);
  const c = w.cells[0];
  assert.equal(c.n, "");                                     // a number is not a string: dropped
  assert.equal(c.em, "<b>");                                 // kept as text (drawn with textContent only)
  assert.equal(c.kind, "normal");
  assert.equal(c.mv, "");
  assert.equal(c.hole, false);
  assert.deepEqual(g.notes, ["", "a note"]);
  assert.equal(cellClass({ off: true, kind: "light", mv: "up", today: true }), "gd-c gd-off gd-mup gd-today");
  assert.equal(cellClass({ kind: "light", hole: true }), "gd-c gd-light gd-hole");
  assert.equal(cellClass({ kind: "over", hole: true, mv: "bn" }), "gd-c gd-over gd-mbn");
});

test("the page draws the grid and a day's tap opens who plays; a second tap closes it", () => {
  globalThis.document = makeDocument();
  const c = resultCard(CARDS.move, "Marcus: +Arjay Barrow -Fran Wagoner IL+Jay Jonsen");
  const box = gridEl(c.grid, "Your games grid · with the move");
  assert.equal(box.querySelector("p.gd-h").textContent, "Your games grid · with the move");
  const cells = box.querySelectorAll("button.gd-c");
  assert.equal(cells.length, 21);
  assert.equal(box.querySelectorAll("span.gd-dh").length, 21);
  const dd = box.querySelector("div.gd-dd");
  assert.equal(dd.hidden, true);
  const b = cells.find((x) => x.querySelector("em") && x.classList.contains("gd-mdn"));
  assert.ok(b, "a lost-start day is bordered");
  b.click();
  assert.equal(dd.hidden, false);
  assert.equal(b.getAttribute("aria-pressed"), "true");
  assert.match(dd.textContent, /Play/);
  b.click();
  assert.equal(dd.hidden, true);
  assert.match(gridText(c.grid), /^Wk 1 · .* starts \(\+\d starts\); Wk 2 /);
});

test("the trade card carries both teams' grids, his first, and the page draws them", () => {
  const c = tradeResultCard(CARDS.trade, "Marcus trade Tyler: gives Bench 0; gets Tyler 0", "p2", "j2");
  assert.deepEqual(c.trade.grids.map((g) => g.m), ["Marcus", "Tyler"]);
  assert.equal(c.trade.grids[0].head, "Marcus’s games grid · with the trade");
  for (const g of c.trade.grids) assert.equal(g.grid.weeks.length, 3);
  assert.ok(JSON.stringify(c).length < 45000);
  assert.deepEqual(c.trade.rows.filter((r) => /^Win % wk/.test(r.label)).map((r) => r.label),
    ["Win % wk 1", "Win % wk 2", "Win % wk 3"]);           // three weeks
});

test("past the card's room the other team's day details go first", () => {
  const big = { weeks: [{ label: "Wk 1", total: "1 starts", change: "", cells: [...Array(15)].map(() => ({
    iso: "2026-12-21", d: "21", n: "9", em: "", dd: { head: "x".repeat(80), lines: [...Array(8)].map(() => ["Play", "9", "y".repeat(400)]) } })) }] };
  const gs = fitGrids([{ m: "Marcus", head: "", grid: gridOf(big) }, { m: "Tyler", head: "", grid: gridOf(big) },
    ].map((g) => ({ ...g, grid: { ...g.grid, weeks: [g.grid.weeks[0], g.grid.weeks[0], g.grid.weeks[0]].map((w) => JSON.parse(JSON.stringify(w))) } })));
  assert.ok(JSON.stringify(gs).length <= GRID_CHARS);
  assert.ok(gs[1].grid.weeks.every((w) => w.cells.every((x) => x.dd === null)));
});

test("the GM leaves '; weeks' out unless he names the weeks (12-21), and trades say three weeks", () => {
  const mv = PROPOSE_DEF.input_schema.properties.moves.description;
  assert.match(mv, /"; weeks 8-10" ONLY when he names the weeks/);
  assert.match(mv, /the next 3 weeks/);
  assert.match(mv, /never copy league\.move\.weeks/);
  assert.match(PROMPT, /never add "; weeks" to a request he didn't ask for/);
  assert.match(PROPOSE_TRADE_DEF.description, /three weeks/);
  assert.doesNotMatch(PROPOSE_TRADE_DEF.description, /two weeks/);
  assert.doesNotMatch(PROMPT, /win % for the next two weeks/);
});
