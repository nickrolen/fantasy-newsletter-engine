-- The GM chat's D1 database (deploy/gm-worker). Applied once, on a new database:
--   npx wrangler d1 execute gm-chat --remote --file=schema.sql
-- An existing database (set up before GT1) runs migrations/0002_pack.sql once instead.
-- One set up before GC1 (separate chats) runs migrations/0003_chats.sql once.
-- No message text is stored in the clear: messages.ct is AES-GCM ciphertext
-- made in the manager's browser (src/client_crypto.js).

CREATE TABLE IF NOT EXISTS accounts (
  manager        TEXT PRIMARY KEY,
  salt           TEXT NOT NULL,      -- the PBKDF2 salt (not secret)
  verifier_hash  TEXT NOT NULL,      -- SHA-256 of the browser's auth token
  created_at     TEXT NOT NULL,
  failures       INTEGER NOT NULL DEFAULT 0,
  locked_until   INTEGER NOT NULL DEFAULT 0   -- unix seconds
);

-- Wrong passphrases per manager AND address: 10 lock that address for an hour,
-- so nobody can lock a friend out from his own phone (accounts.failures is the
-- per-manager backstop at 200).
CREATE TABLE IF NOT EXISTS auth_failures (
  manager       TEXT NOT NULL,
  ip            TEXT NOT NULL,
  failures      INTEGER NOT NULL DEFAULT 0,
  locked_until  INTEGER NOT NULL DEFAULT 0,
  PRIMARY KEY (manager, ip)
);

CREATE TABLE IF NOT EXISTS invites (
  code_hash   TEXT PRIMARY KEY,      -- SHA-256 of the code (upper case, no dashes)
  manager     TEXT NOT NULL,
  created_at  TEXT NOT NULL,
  expires_at  INTEGER NOT NULL,      -- unix seconds
  used_at     TEXT
);

CREATE TABLE IF NOT EXISTS messages (
  id       INTEGER PRIMARY KEY AUTOINCREMENT,
  manager  TEXT NOT NULL,
  ts       TEXT NOT NULL,
  role     TEXT NOT NULL,            -- user | assistant
  iv       TEXT NOT NULL,
  ct       TEXT NOT NULL,
  chat_id  TEXT                      -- GC1: the chat it belongs to (chats.id, with manager)
);
CREATE INDEX IF NOT EXISTS messages_by_manager ON messages (manager, id);
CREATE INDEX IF NOT EXISTS messages_by_chat ON messages (manager, chat_id, id);

-- GC1 (12-02): each manager's separate chats. id: 16 random bytes, base64url, made by the page.
-- The title is the chat's first question, encrypted in the browser like the turns (AAD
-- "gm-title-v1|<manager>|<chat id>"); a chat with no title is shown as "Earlier chat".
-- (manager, id) is the key, and every query names the signed-in manager: a chat is his only.
CREATE TABLE IF NOT EXISTS chats (
  manager     TEXT NOT NULL,
  id          TEXT NOT NULL,
  created_at  TEXT NOT NULL,
  updated_at  TEXT NOT NULL,
  title_iv    TEXT,
  title_ct    TEXT,
  PRIMARY KEY (manager, id)
);
CREATE INDEX IF NOT EXISTS chats_by_updated ON chats (manager, updated_at);

CREATE TABLE IF NOT EXISTS usage (     -- per manager per league day (Pacific); no content
  manager        TEXT NOT NULL,
  day            TEXT NOT NULL,
  messages       INTEGER NOT NULL DEFAULT 0,
  input_tokens   INTEGER NOT NULL DEFAULT 0,
  output_tokens  INTEGER NOT NULL DEFAULT 0,
  cache_read     INTEGER NOT NULL DEFAULT 0,
  cache_write    INTEGER NOT NULL DEFAULT 0,
  cost_usd       REAL NOT NULL DEFAULT 0,
  lookups        INTEGER NOT NULL DEFAULT 0,   -- GT1: the GM's lookups (tool calls); migrations/0002_pack.sql
  PRIMARY KEY (manager, day)
);

-- GT1 (claude/GM_TOOLS_DESIGN_2026-12-02.md s.3): the data pack each cloud run
-- uploads (scripts/gm_pack.py --push, POST /pack): small JSON records the GM's
-- lookups read, only what the hub already shows the managers plus the
-- newsletters. run: the run whose upload last wrote the record; hash: the
-- client's (an unchanged record isn't sent again).
CREATE TABLE IF NOT EXISTS pack (
  key      TEXT PRIMARY KEY,
  section  TEXT NOT NULL,
  run      TEXT NOT NULL,
  hash     TEXT NOT NULL,
  json     TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS pack_by_section ON pack (section);

-- search: the records' search lines (players, trades, moves, newsletter lines),
-- indexed when they're uploaded (SQLite FTS5, which D1 supports)
CREATE VIRTUAL TABLE IF NOT EXISTS pack_search USING fts5(
  key UNINDEXED, next UNINDEXED, text, tokenize = 'unicode61 remove_diacritics 2'
);

-- the pack's run: id, label and time, set when an upload finishes ("done")
CREATE TABLE IF NOT EXISTS pack_meta (
  k  TEXT PRIMARY KEY,
  v  TEXT NOT NULL
);
