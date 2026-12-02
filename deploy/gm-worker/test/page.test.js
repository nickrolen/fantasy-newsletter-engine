// The chat page's own tests (public/): what it may show and load. node --test.
// The click-through (setup, chat, reload, clear, sign out, sign in) was run in
// headless Chrome against the Worker with a fake D1/KV/Anthropic (12-02 result doc).
import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync, existsSync } from "node:fs";
import { render, esc } from "../public/render.js";
import { fitTurns, SEND_BYTES, TURN_CHARS } from "../public/turns.js";

const pub = (f) => readFileSync(new URL(`../public/${f}`, import.meta.url), "utf8");
const TAGS = new Set(["p", "/p", "br", "b", "/b", "i", "/i", "code", "/code", "ul", "/ul", "ol", "/ol", "li", "/li",
  "table", "/table", "tr", "/tr", "th", "/th", "td", "/td", "/div"]);
const FIXED = new Set(['p class="h"', 'div class="tbl"']);

function tagsOf(html) {
  return [...html.matchAll(/<([^>]*)>/g)].map((m) => m[1]);
}

test("render: the GM's Markdown, as fixed tags only", () => {
  assert.equal(render("**Theo Banks** for Sam.\n\n- one\n- *two*\n\n1. a\n2. b"),
    "<p><b>Theo Banks</b> for Sam.</p><ul><li>one</li><li><i>two</i></li></ul><ol><li>a</li><li>b</li></ol>");
  assert.equal(render("### Week 9\nline one\nline two"), '<p class="h">Week 9</p><p>line one<br>line two</p>');
  assert.equal(render("use `IL+` now\n---\nend"), "<p>use <code>IL+</code> now</p><p>end</p>");
  assert.equal(render("3 * 4 * 5 and a*b"), "<p>3 * 4 * 5 and a*b</p>");
  assert.equal(render(""), "");
});

test("render: nothing the model writes becomes markup of its own", () => {
  const nasty = [
    '<script>alert(1)</script>', '<img src=x onerror=alert(1)>', '**<b onclick="x">hi</b>**',
    '[link](javascript:alert(1))', '`<svg onload=alert(1)>`', '- <a href="x">y</a>', '"quotes" & \'apostrophes\'',
    '**a *b* c**', '<<p>>', '&lt;already&gt;', '# <h1>t</h1>', "*<i>*", "1. <ol>",
  ];
  for (const s of nasty) {
    const out = render(s);
    for (const t of tagsOf(out)) assert.ok(TAGS.has(t) || FIXED.has(t), `${s} -> <${t}>`);
    assert.ok(!/[<>]/.test(out.replace(/<[^>]*>/g, "")), `${s} leaves a raw bracket: ${out}`);
  }
  assert.equal(esc(`<&>"'`), "&lt;&amp;&gt;&quot;&#39;");
});

test("render: random text never makes another tag", () => {
  const parts = ["<", ">", "*", "**", "`", "-", "1.", "#", " ", "\n", "\n\n", '"', "'", "&", "a", "b c", "on", "=", "/",
    "|", "| a |", "|---|", "\n|", "|\n"];
  let seed = 7;
  const rnd = () => (seed = (seed * 48271) % 2147483647) / 2147483647;
  for (let n = 0; n < 2000; n++) {
    let s = "";
    for (let k = 0; k < 30; k++) s += parts[Math.floor(rnd() * parts.length)];
    const out = render(s);
    for (const t of tagsOf(out)) assert.ok(TAGS.has(t) || FIXED.has(t), JSON.stringify(s) + " -> <" + t + ">");
  }
});

test("the page: no inline script or style, nothing loaded from elsewhere", () => {
  const html = pub("index.html");
  assert.ok(!/<script(?![^>]*\bsrc=)/i.test(html), "an inline <script>");
  assert.ok(!/\sstyle=/i.test(html) && !/<style/i.test(html), "inline style");
  assert.ok(!/\son[a-z]+=/i.test(html), "an inline handler");
  const urls = [...html.matchAll(/\b(?:src|href)="([^"]+)"/g)].map((m) => m[1]);
  for (const u of urls) {
    assert.ok(u.startsWith("/") || u === "https://nickrolen.github.io/newsletter-hub/", `loads ${u}`);
  }
  assert.match(html, /<script type="module" src="\/app\.js"><\/script>/);
  assert.match(html, /Your chat history is encrypted with your passphrase, so only you can read it\./);
});

test("_headers: a strict CSP and the usual guards on every asset", () => {
  const h = pub("_headers");
  const csp = h.match(/Content-Security-Policy: (.*)/)[1];
  for (const d of ["default-src 'none'", "script-src 'self'", "style-src 'self'", "connect-src 'self'",
    "frame-ancestors 'none'", "base-uri 'none'", "form-action 'none'"]) assert.ok(csp.includes(d), d);
  assert.ok(!/unsafe/.test(csp));
  assert.match(h, /^\/\*$/m);
  for (const x of ["X-Content-Type-Options: nosniff", "Referrer-Policy: no-referrer", "Cross-Origin-Opener-Policy: same-origin"]) {
    assert.ok(h.includes(x), x);
  }
});

test("app.js: model text only through render(), and nothing secret in localStorage", () => {
  const js = pub("app.js");
  const inner = [...js.matchAll(/\.innerHTML\s*=\s*([^;]+);/g)].map((m) => m[1].trim());
  assert.deepEqual([...new Set(inner)], ["render(text)", "render(answer)"]);
  assert.ok(!/insertAdjacentHTML|outerHTML|document\.write|eval\(|new Function/.test(js));
  const ls = [...js.matchAll(/localStorage\.setItem\(([^,]+),/g)].map((m) => m[1].trim());
  assert.deepEqual(ls, ["SEEN"]);
  assert.match(js, /st\.put\(s, KEY\)/);                       // the one record: { manager, token, key }
  assert.ok(!/passphrase\s*[:=]/i.test(js.replace(/MIN_PASSPHRASE/g, "")), "the passphrase is never kept");
});

test("the manifest and its icons", () => {
  const m = JSON.parse(pub("manifest.webmanifest"));
  assert.equal(m.start_url, "/");
  assert.equal(m.display, "standalone");
  for (const i of m.icons) assert.ok(existsSync(new URL(`../public${i.src}`, import.meta.url)), i.src);
  assert.ok(existsSync(new URL("../public/apple-touch-icon.png", import.meta.url)));
  for (const f of ["fonts/Manrope-latin.woff2", "fonts/ArchivoNarrow-latin.woff2", "fonts/OFL-Manrope.txt"]) {
    assert.ok(existsSync(new URL(`../public/${f}`, import.meta.url)), f);
  }
});

test("render: lists stay open across blank lines and keep their numbers (review 12-02)", () => {
  assert.equal(render("1. one\n\n2. two\n\n3. three"), "<ol><li>one</li><li>two</li><li>three</li></ol>");
  assert.equal(render("1. a\n1. b"), "<ol><li>a</li><li>b</li></ol>");
  assert.equal(render("5. five\n6. six"), "<p>5. five</p><p>6. six</p>");
  assert.equal(render("- a\n\n- b\n\nend"), "<ul><li>a</li><li>b</li></ul><p>end</p>");
  assert.equal(render("- a\n\n1. b"), "<ul><li>a</li></ul><ol><li>b</li></ol>");
  assert.equal(render("**a `b** c`"), "<p>**a <code>b** c</code></p>");    // code first: no interleaving
  assert.equal(render("use `*x*` here"), "<p>use <code>*x*</code> here</p>");
});

test("fitTurns: long answers never make the question too large (review 12-02)", () => {
  const big = "é".repeat(30000);                                     // 2 bytes each
  const all = [];
  for (let i = 0; i < 30; i++) all.push({ role: i % 2 ? "assistant" : "user", text: i % 2 ? big : "q" + i });
  const msg = "x".repeat(4000);
  const out = fitTurns(all, msg, "Marcus", "t".repeat(43));
  const bytes = new TextEncoder().encode(JSON.stringify({ manager: "Marcus", token: "t".repeat(43), turns: out, message: msg })).length;
  assert.ok(bytes <= SEND_BYTES && out.length > 0 && out.length <= 20, String(bytes));
  assert.ok(out.every((t) => t.text.length <= TURN_CHARS));
  assert.deepEqual(out.at(-1), { role: "assistant", text: big.slice(0, TURN_CHARS) });   // the newest kept
  assert.deepEqual(fitTurns([{ role: "user", text: "hi" }], "q"), [{ role: "user", text: "hi" }]);
});

test("render: tables, in a scrolling box, cells escaped (12-02)", () => {
  assert.equal(render("| Player | FPPG |\n|---|---|\n| **Luka** | 51.9 |\n| <b>x</b> | 1 |"),
    '<div class="tbl"><table><tr><th>Player</th><th>FPPG</th></tr><tr><td><b>Luka</b></td><td>51.9</td></tr>'
    + "<tr><td>&lt;b&gt;x&lt;/b&gt;</td><td>1</td></tr></table></div>");
  assert.equal(render("Top 2:\n| a | b |\n| c |\nend"),
    '<p>Top 2:</p><div class="tbl"><table><tr><td>a</td><td>b</td></tr><tr><td>c</td><td></td></tr></table></div><p>end</p>');
  assert.equal(render("a | b"), "<p>a | b</p>");                   // a pipe in a sentence is not a table
});

test("coming back to a page left open applies the 6-hour rule too (reviewer, 12-02)", () => {
  const js = pub("app.js");
  assert.match(js, /addEventListener\("visibilitychange", onVisible\)/);
  assert.match(js, /if \(chat\.stored && needsFresh\(lastAt, now\(\)\)\) startNew\(false\)/);
  assert.match(js, /if \(chat === open0\) lastAt = new Date\(now\(\)\)\.toISOString\(\)/);
});
