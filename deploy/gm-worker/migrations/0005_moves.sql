-- GM4 (12-07): moves through the GM, for a database set up before GM4 (schema.sql already has these for a
-- new one). Run ONCE, right before deploying the GM4 Worker:
--   npx wrangler d1 execute gm-chat --remote --file=migrations/0005_moves.sql
-- It only creates tables and indexes (IF NOT EXISTS): a second run changes nothing.

-- GM4 (12-07): moves through the GM (claude/HANDOFF_GM4_MOVES_THROUGH_THE_GM_2026-12-07.md; LEAGUE_RULES
-- rule 17). One row a move a manager's GM proposed: its check (ask.yml, kind check) and, once he confirms,
-- its RECEIPT. Receipts are league records, not private (design s.3): the text is kept in plain text.
-- state: checking (the check job dispatched) | checked (the Confirm card) | refused (the ledger's words in
-- reason) | failed (no result in 5 minutes) | expired (the card's 15 minutes passed, or a receipt since the
-- check touched the same player or manager) | cancelled | confirmed (the receipt: binding, the player
-- reserved) | applied (in the ledger: applied_entry_id, Nick's issue) | needs_nick (the ledger refused it at
-- the apply: a race outside the GM; Nick rules). One checking row a manager (the unique index).
CREATE TABLE IF NOT EXISTS moves (
  id               TEXT PRIMARY KEY,      -- 16 random bytes, base64url: the only thing a dispatch carries
  manager          TEXT NOT NULL,         -- the session's, never the model's
  chat_id          TEXT,                  -- the chat its card belongs to
  kind             TEXT NOT NULL,         -- move | block
  text             TEXT NOT NULL,         -- the entry text (after the check: the engine's, names resolved)
  state            TEXT NOT NULL,
  created          INTEGER NOT NULL,      -- unix seconds: the proposal
  fetched          INTEGER,               -- the check job fetched it
  pending_codes    TEXT,                  -- JSON: the receipts the check saw (any other one since makes the card stale)
  checked_at       INTEGER,
  valid_until      INTEGER,               -- unix seconds: the Confirm card's end
  check_json       TEXT,                  -- the check's result (gm_moves.check): the card's line, the post, the players
  code             TEXT UNIQUE,           -- the receipt's code (#K7Q2), set at Confirm
  confirmed_ms     INTEGER,               -- the receipt's time (this Worker's clock, ms): the claim's time
  confirmed_at     TEXT,                  -- the same, ISO (UTC)
  dispatched       INTEGER,               -- the apply's last dispatch (unix seconds)
  dispatch_ok      INTEGER NOT NULL DEFAULT 0,
  dispatch_tries   INTEGER NOT NULL DEFAULT 0,
  applied_at       INTEGER,
  applied_entry_id INTEGER,               -- the ledger entry (a block: none)
  issue            INTEGER,               -- Nick's issue in newsletter-state
  reason           TEXT,                  -- refused / failed / expired / needs Nick: why
  finished         INTEGER
);
CREATE UNIQUE INDEX IF NOT EXISTS moves_one_check ON moves (manager) WHERE state = 'checking';
CREATE INDEX IF NOT EXISTS moves_by_manager ON moves (manager, created);
CREATE INDEX IF NOT EXISTS moves_by_state ON moves (state, confirmed_ms);

-- GM4: the players a checked move touches (the engine's names): two receipts never share one (the Confirm's check)
CREATE TABLE IF NOT EXISTS move_players (
  move_id  TEXT NOT NULL,
  player   TEXT NOT NULL,
  PRIMARY KEY (move_id, player)
);
CREATE INDEX IF NOT EXISTS move_players_by_player ON move_players (player);
