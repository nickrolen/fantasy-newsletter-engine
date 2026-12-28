// 12-28 (Hayden): the GM sold an add on "4 games", then dropped a right number when he pushed back.
import test from "node:test";
import assert from "node:assert/strict";
import { GENERAL } from "../src/prompt.js";

test("GENERAL: a game count is never given as the starts an add brings", () => {
  assert.match(GENERAL, /Games are not starts\./);
  assert.match(GENERAL, /Never give a game count as the reason for an add/);
  assert.match(GENERAL, /Give the starts the move adds and the night they come on, from a pricing's days/);
  assert.match(GENERAL, /With no pricing of that exact move, call them games, say they may not all be starts/);
  assert.match(GENERAL, /a night both players play is the same either way/);
});

test("GENERAL: a correction is checked against the numbers before he agrees", () => {
  assert.match(GENERAL, /When he corrects you, check it against the engine's numbers before you answer\./);
  assert.match(GENERAL, /The engine's win %, points and starts already allow for full nights/);
  assert.match(GENERAL, /Never change a recommendation only because he pushed back/);
});
