// G3d (claude/HANDOFF_G3D_QUEUE_AT_1201_2026-12-08.md): his GM's queue texts say the new time (the bot makes his queued
// moves a few minutes after the window opens, about 12:05 AM, before the nightly) and the add-before-drop check; no
// league rule number (Nick, 12-08: the queue is his own tool as commissioner, not a rule).
import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { QUEUE_RULES } from "../src/queue.js";
import { QUEUED_NOTE, queuedText } from "../public/moves.js";

test("his block and his card say about 12:05 AM, never 12:15", () => {
  assert.match(QUEUE_RULES, /about 12:05, before the nightly run/);
  assert.match(QUEUE_RULES, /if both are gone, it doesn't make the drop/);
  assert.doesNotMatch(QUEUE_RULES, /12:15/);
  assert.equal(QUEUED_NOTE, "The bot makes it at the window, about 12:05 AM; it's checked again there.");
  assert.equal(queuedText("K7Q2", "Nick queue: +A -B"), `Queued: GM #K7Q2. ${QUEUED_NOTE}`);
});

test("no rule number for the queue in the Worker", () => {
  for (const f of ["../src/queue.js", "../src/index.js", "../public/moves.js", "../public/app.js"]) {
    const src = readFileSync(new URL(f, import.meta.url), "utf8");
    assert.doesNotMatch(src, /rule\s*18/i, f);
  }
});
