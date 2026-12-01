-- The GM chat's D1 database (deploy/gm-worker). Applied once:
--   npx wrangler d1 execute gm-chat --remote --file=schema.sql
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
  ct       TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS messages_by_manager ON messages (manager, id);

CREATE TABLE IF NOT EXISTS usage (     -- per manager per league day (Pacific); no content
  manager        TEXT NOT NULL,
  day            TEXT NOT NULL,
  messages       INTEGER NOT NULL DEFAULT 0,
  input_tokens   INTEGER NOT NULL DEFAULT 0,
  output_tokens  INTEGER NOT NULL DEFAULT 0,
  cache_read     INTEGER NOT NULL DEFAULT 0,
  cache_write    INTEGER NOT NULL DEFAULT 0,
  cost_usd       REAL NOT NULL DEFAULT 0,
  PRIMARY KEY (manager, day)
);
