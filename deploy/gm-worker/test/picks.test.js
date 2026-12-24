// The GM's draft-pick rules (12-06: it offered two picks for one; Nick 12-07: players may ride along).
import { test } from "node:test";
import assert from "node:assert/strict";
import { GENERAL } from "../src/prompt.js";

test("GENERAL: picks are one for one, equal counts, players may ride along", () => {
  assert.match(GENERAL, /a pick is traded only for a pick, in equal numbers each way within each draft \(two picks for one is never allowed, and neither is a 2027 pick for a 2028 pick\)/);
  assert.match(GENERAL, /players can ride along with an equal pick swap/);
  assert.match(GENERAL, /keeper rounds can't be traded/);
});

test("GENERAL: pick ownership comes from the snapshot's draft_picks (12-07)", () => {
  assert.match(GENERAL, /Who owns which draft pick is in the snapshot's draft_picks/);
  assert.match(GENERAL, /A pick not listed belongs to its original team/);
  assert.match(GENERAL, /never say you can't see pick ownership/);
});
