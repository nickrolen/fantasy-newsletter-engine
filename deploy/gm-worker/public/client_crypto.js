// The GM chat's passphrase crypto, shared by the chat page (public/app.js,
// served by the Worker) and the Worker's tests (claude/HUB_GM_CHAT_DESIGN_2026-12-01.md s.3).
//
// It runs IN THE BROWSER. The passphrase and the encryption key never leave
// the manager's phone:
//   master  = PBKDF2-SHA256(passphrase, salt, ITERATIONS)  (256 bits)
//   token   = HMAC-SHA256(master, "gm-auth-v1")    sent to the Worker, which
//             keeps only SHA-256(token) and compares that
//   encKey  = HMAC-SHA256(master, "gm-enc-v1")     an AES-GCM-256 key; each
//             turn is encrypted with a fresh 12-byte IV, its manager and role
//             as associated data, before it is stored
// The page keeps the token and a NON-EXTRACTABLE CryptoKey (IndexedDB), never
// the passphrase itself (review 12-01).
// The Worker stores the salt (so another phone can derive the same keys) and
// the ciphertexts; it can't read the history, and neither can Nick.
// Only standard WebCrypto: no dependencies.

export const ITERATIONS = 600000;
export const MIN_PASSPHRASE = 12;
const enc = new TextEncoder();
const dec = new TextDecoder();

export function b64u(bytes) {
  let s = "";
  const a = new Uint8Array(bytes);
  for (let i = 0; i < a.length; i++) s += String.fromCharCode(a[i]);
  return btoa(s).replace(/\+/g, "-").replace(/\//g, "_").replace(/=+$/, "");
}

export function unb64u(text) {
  const s = String(text).replace(/-/g, "+").replace(/_/g, "/");
  const bin = atob(s + "===".slice((s.length + 3) % 4));
  const out = new Uint8Array(bin.length);
  for (let i = 0; i < bin.length; i++) out[i] = bin.charCodeAt(i);
  return out;
}

export function newSalt() {
  return b64u(crypto.getRandomValues(new Uint8Array(16)));
}

async function hmac(keyBytes, label) {
  const k = await crypto.subtle.importKey("raw", keyBytes, { name: "HMAC", hash: "SHA-256" }, false, ["sign"]);
  return new Uint8Array(await crypto.subtle.sign("HMAC", k, enc.encode(label)));
}

// {token, key}: the auth token (base64url) and the AES-GCM CryptoKey.
// iterations is for tests only; the page always uses ITERATIONS.
export async function deriveKeys(passphrase, salt, iterations = ITERATIONS) {
  if (typeof passphrase !== "string" || passphrase.length < MIN_PASSPHRASE) {
    throw new Error(`the passphrase needs ${MIN_PASSPHRASE} characters or more (a few words is easiest)`);
  }
  const base = await crypto.subtle.importKey("raw", enc.encode(passphrase), "PBKDF2", false, ["deriveBits"]);
  const master = new Uint8Array(await crypto.subtle.deriveBits(
    { name: "PBKDF2", hash: "SHA-256", salt: unb64u(salt), iterations }, base, 256));
  const token = b64u(await hmac(master, "gm-auth-v1"));
  const key = await crypto.subtle.importKey("raw", await hmac(master, "gm-enc-v1"), { name: "AES-GCM" }, false,
    ["encrypt", "decrypt"]);
  return { token, key };
}

// aad binds a turn to its place ("<manager>|<role>"): a stored turn can't be
// relabelled or moved to another manager without failing to open (review 12-01).
export function aadFor(manager, role) {
  return enc.encode(`gm-turn-v1|${manager}|${role}`);
}

// GC1 (12-02): a chat's title (its first question) is sealed the same way, bound to its manager and chat:
// a title can't be moved to another chat or manager without failing to open. The turns' AAD is unchanged,
// so turns stored before GC1 still open.
export function aadForTitle(manager, chatId) {
  return enc.encode(`gm-title-v1|${manager}|${chatId}`);
}

export async function seal(key, text, aad) {
  const iv = crypto.getRandomValues(new Uint8Array(12));
  const ct = await crypto.subtle.encrypt({ name: "AES-GCM", iv, additionalData: aad }, key, enc.encode(text));
  return { iv: b64u(iv), ct: b64u(ct) };
}

export async function open(key, iv, ct, aad) {
  const pt = await crypto.subtle.decrypt({ name: "AES-GCM", iv: unb64u(iv), additionalData: aad }, key, unb64u(ct));
  return dec.decode(pt);
}
