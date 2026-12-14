// R2a (claude/HANDOFF_R2A_MY_TEAM_TRADE_CENTER_2026-12-14.md s.2.5-2.6): the trade block's "looking for" line through
// the GM (src/moves.js: the shape only; the engine checks the rest, its 80-character cap included), the move card's
// words (public/moves.js), and the hub's "Price it in your GM ›" link (#ask=: public/ask.js) that fills the box and
// never sends.
import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { normMove, MoveRefused, MOVE_DEF } from "../src/moves.js";
import { moveBody } from "../public/moves.js";
import { askFromHash, ASK_MAX } from "../public/ask.js";

const M = ["Marcus", "Tyler", "Dana", "Jordan"];

test("the looking-for line goes through as typed (spaces folded), his own block only", () => {
  assert.deepEqual(normMove(M, "Dana", "Block: Dana looking for  a guard who plays Mondays & Tuesdays!"),
    { kind: "block", text: "Block: Dana looking for a guard who plays Mondays & Tuesdays!" });
  assert.deepEqual(normMove(M, "Dana", "block: dana LOOKING FOR clear"), { kind: "block", text: "Block: Dana LOOKING FOR clear" });
  assert.throws(() => normMove(M, "Dana", "Block: Tyler looking for a big"), /only Dana's own trade block/);
  assert.throws(() => normMove(M, "Dana", "Block: Dana looking for <b>x</b>"), MoveRefused);      // no tags
  // the shape only: "looking for" with nothing after it reaches the engine, which refuses it (its words)
  assert.equal(normMove(M, "Dana", "Block: Dana looking for").kind, "block");
  // the other block forms keep the strict body
  assert.throws(() => normMove(M, "Dana", "Block: Dana on the block A & B"), MoveRefused);
  assert.match(MOVE_DEF.input_schema.properties.move.description, /"looking for <what he wants, in his words, at most 80 characters>" \/ "looking for clear"/);
});

test("the move card says the line", () => {
  assert.equal(moveBody("Block: Dana looking for a big"), "Trade block: looking for a big");
  assert.equal(moveBody("Block: Dana looking for clear"), "Trade block: looking for clear");
  assert.equal(moveBody("Block: Dana on the block Abe Kerr"), "Trade block: on the block Abe Kerr");
});

test("the hub's #ask= link: the text, decoded, one line; anything else nothing", () => {
  const t = "Price this trade: Marcus trade Dana: gives Leo Vance + Abe Kerr; gets Cy Moss";
  assert.equal(askFromHash("#ask=" + encodeURIComponent(t)), t);
  assert.equal(askFromHash("#ask=a%0Ab%0D%0Ac"), "a b c");
  assert.equal(askFromHash("#ask="), null);
  assert.equal(askFromHash("#cards"), null);
  assert.equal(askFromHash("#ask=%E0%A4%A"), null);                 // malformed: nothing
  assert.equal(askFromHash("#ask=x&send=1"), null);                  // one value, never a command
  assert.equal(askFromHash("#ask=" + "y".repeat(ASK_MAX + 10)).length, ASK_MAX);
  assert.equal(askFromHash(undefined), null);
});

test("the page fills the box once and never sends it", () => {
  const app = readFileSync(new URL("../public/app.js", import.meta.url), "utf8");
  const body = app.split("function takeAsk() {")[1].split("\n}\n")[0];
  assert.match(body, /\$\("ta"\)\.value = t;/);
  for (const bad of ["ask(", "submit", "click(", "/chat", "/price"]) assert.ok(!body.includes(bad), bad);
  assert.equal(app.split("takeAsk();").length - 1, 2);
  assert.match(app, /import \{ askFromHash \} from "\.\/ask\.js";/);
});
