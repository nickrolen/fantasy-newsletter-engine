// BN1 (claude/HANDOFF_BN1_MOVE_GRID_BENCH_2026-12-04.md s.2): the engine's
// pricing text now lists bench-only days ("Wed 12-16: 10 starts; bench 1 → 0");
// the GM says a bench change plainly.
import { test } from "node:test";
import assert from "node:assert/strict";
import { GENERAL } from "../src/prompt.js";

test("GENERAL: a pricing's bench change is said plainly", () => {
  assert.match(GENERAL, /When a pricing's days show a bench change \("bench 1 → 0": players with a game left on the bench\), say so plainly/);
  assert.match(GENERAL, /Wed 12-16 you'd have nobody spare/);
});
