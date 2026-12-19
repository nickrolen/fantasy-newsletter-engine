// IW2 (claude/HANDOFF_IW2_IL_ALERTS_HUB_AND_GM_2026-12-19.md; Nick 12-19): a mid-week IL change's card. The push checks
// its shape (kind "il-midweek", subject "il", its lines, at most one "Keep it open", only on an IL card); choiceText
// refuses "Keep it open" (it saves nothing) and writes Keep's text for "Benched"; the view carries the lines and the open
// choice; the card view: lines, "Marked: Benched, Dana told (GM #K7Q2)." once applied, "Left open" after the local tap;
// the line over the cards counts the open IL cards first (ilLine); his GM's block names the change and its two labels.
// Made-up league. No network.
import { test } from "node:test";
import assert from "node:assert/strict";

import { checkDraft, checkFlagCard, choiceText, DraftRefused, draftsText, draftView, KEEP_PREFIX, LINES_MAX } from "../src/drafts.js";
import { draftCardView, ilLine, LEFT_OPEN } from "../public/drafts.js";

const until = () => new Date(Date.now() + 3 * 86400e3).toISOString();
const il = (over = {}) => ({ key: "0000000000a1", card: "flag", flag_kind: "il-midweek", flag_key: "f000000000a1", subject: "il",
  player: "Ned Hale", scope: "rostered", owner: "Dana", title: "Mid-week IL change", why: "Dana took Ned Hale off IL.",
  note: "Bench him in Yahoo: Commissioner Tools \u203a Manage Other Teams \u203a Edit Rosters \u203a Edit Roster for Dana's team, BN each day through Sun 02-03.",
  news: null, lines: [{ text: "Thu 01-31 \u00b7 week 3 \u00b7 not a window day", hot: false },
    { text: "Ned Hale up from IL \u00b7 Ike Moss to IL", hot: false },
    { text: "Started anyway: Thu 01-31 (UTIL).", hot: true },
    { text: "He's in a starting slot tonight (UTIL, vs BOS 7:00 PM). Bench him before tip.", hot: true }],
  choices: [{ label: "Benched, Dana told", keep: true }, { label: "Keep it open", open: true }],
  drafted_at: "2030-02-02T15:35:00-08:00", valid_until: until(), ...over });

test("an IL card's push: its kind, subject and lines are checked; Keep it open only once, only on an IL card", () => {
  const c = checkDraft(il());
  assert.deepEqual([c.flag_kind, c.subject, c.lines.length, c.saveable], ["il-midweek", "il", 4, true]);
  assert.deepEqual(c.choices, [{ label: "Benched, Dana told", keep: true }, { label: "Keep it open", open: true }]);
  assert.equal(checkFlagCard(il({ lines: undefined })).lines, undefined);                 // lines are optional
  for (const [bad, why] of [
    [il({ subject: "trade" }), /subject/],
    [il({ lines: Array.from({ length: LINES_MAX + 1 }, () => ({ text: "x" })) }), /lines/],
    [il({ lines: [{ text: "a\nb" }] }), /card line/],
    [il({ lines: [{ hot: true }] }), /card line/],
    [il({ choices: [{ label: "a", open: true }, { label: "b", open: true }] }), /open/],
    [il({ flag_kind: "rest-flag", subject: "rest", choices: [{ label: "Keep it open", open: true }] }), /open/],
  ]) assert.throws(() => checkDraft(bad), (e) => e instanceof DraftRefused && why.test(e.message) && !e.message.includes("Ned Hale"));
});

test("Benched is Keep's receipt; Keep it open writes nothing", () => {
  const c = checkDraft(il());
  assert.equal(choiceText(c, 0), `${KEEP_PREFIX}Ned Hale`);
  assert.throws(() => choiceText(c, 1), (e) => e instanceof DraftRefused && /saves nothing/.test(e.message));
});

test("the page's card: the lines, Marked once applied, Left open after the tap; the line counts it first", () => {
  const stored = checkDraft(il());
  const row = (state, extra = {}) => draftView({ id: "AAAAAAAAAAAAAAAAAAAAAA", state, valid_until: Date.now() / 1000 + 9e4, ...extra },
    stored);
  const v = draftCardView(row("checked"));
  assert.deepEqual([v.head, v.player, v.why], ["Mid-week IL change", "Ned Hale \u00b7 Dana", "Dana took Ned Hale off IL."]);
  assert.deepEqual(v.lines.map((x) => x.hot), [false, false, true, true]);
  assert.deepEqual(v.choices.map((x) => [x.label, x.keep, x.open, x.line]),
    [["Benched, Dana told", true, false, ""], ["Keep it open", false, true, ""]]);
  assert.equal(draftCardView(row("checked"), Date.now() / 1000, true).note, LEFT_OPEN);
  const done = draftCardView(row("applied", { code: "K7Q2", text: `${KEEP_PREFIX}Ned Hale` }));
  assert.deepEqual([done.head, done.note, done.tone], ["Marked", "Marked: Benched, Dana told (GM #K7Q2).", "ok"]);
  assert.equal(draftCardView(row("confirmed", { code: "K7Q2", text: `${KEEP_PREFIX}Ned Hale` })).line, "");
  const rest = { card: "flag", flag_kind: "rest-flag", state: "checked" };
  assert.equal(ilLine([row("checked"), rest]), "1 mid-week IL change");
  assert.equal(ilLine([row("checked"), row("checked"), row("applied")]), "2 mid-week IL changes");
  assert.equal(ilLine([rest]), "");
});

test("his GM's block names the change, its lines and its two labels", () => {
  const t = draftsText([{ state: "checked", text: "", check: checkDraft(il()) }]);
  assert.match(t, /a mid-week IL change/);
  assert.match(t, /- Ned Hale \(Dana's\): Mid-week IL change\. Dana took Ned Hale off IL\. Thu 01-31/);
  assert.match(t, /Bench him before tip\./);
  assert.match(t, /Choices: "Benched, Dana told" \| "Keep it open"\./);
});
