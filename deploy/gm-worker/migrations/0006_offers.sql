-- T2 (12-10): trade offers between managers, for a database set up before T2 (schema.sql already has these for a new
-- one). Run ONCE, right before deploying the T2 Worker:
--   npx wrangler d1 execute gm-chat --remote --file=migrations/0006_offers.sql
-- It only creates a table and indexes (IF NOT EXISTS): a second run changes nothing.

-- T2 (12-10): trade offers between two managers, through their GMs (claude/HANDOFF_T2_TRADE_OFFERS_THROUGH_THE_GMS_
-- 2026-12-10.md; src/offers.js). One row an offer. Its own table, not a kind of moves: an offer has TWO managers (every
-- query names the signed-in one as sender or receiver, so a third manager's route never reaches a row), its own states,
-- and must never be in a GM's pending receipts, a move's conflicts or a moves route. trade and priced are plain text,
-- as a price job's result is before its delivery (the Worker shows them to two managers, so they can't be sealed with
-- one manager's key): priced and repriced go a day after the offer closes, the trade text 30 days after (an accepted
-- trade's text stays: a record). state: open | accepting (Accept's re-check running: check_job) | accepted | declined |
-- withdrawn | countered (the receiver sent a counter: countered_by) | expired. One open offer between two managers.
CREATE TABLE IF NOT EXISTS offers (
  id            TEXT PRIMARY KEY,        -- 16 random bytes, base64url
  sender        TEXT NOT NULL,           -- the session's (A), never the model's or the page's
  receiver      TEXT NOT NULL,           -- the trade's other side (B), from its parsed head
  pair          TEXT NOT NULL,           -- the two, sorted ("Dana|Marcus"): one open offer a pair (the unique index)
  trade         TEXT,                    -- the exact trade text A priced (his price job's)
  job           TEXT NOT NULL UNIQUE,    -- A's priced job: one offer per priced trade
  parent        TEXT,                    -- the offer this one counters
  countered_by  TEXT,                    -- the counter that closed this one
  state         TEXT NOT NULL,
  created       INTEGER NOT NULL,        -- sent (unix seconds)
  until         TEXT NOT NULL,           -- the last day it's open (Pacific): the second window day after it was sent
  expires       INTEGER NOT NULL,        -- the end of that day (unix seconds)
  priced        TEXT,                    -- A's priced result {verdict, summary, result, run, priced_at}
  repriced      TEXT,                    -- B's free re-price (his side), the same shape
  reprice_job   TEXT,                    -- B's re-price (price_jobs.id, counted 0)
  check_job     TEXT,                    -- Accept's re-check (price_jobs.id, counted 0; never shown as a pricing)
  reason        TEXT,                    -- why Accept was refused (the engine's words), while it stays open
  chat_seen     TEXT,                    -- B's chat where his page put the offer's card (once)
  accepted_at   TEXT,                    -- ISO (UTC)
  finished      INTEGER                  -- closed (unix seconds)
);
CREATE UNIQUE INDEX IF NOT EXISTS offers_one_open ON offers (pair) WHERE state IN ('open', 'accepting');
CREATE INDEX IF NOT EXISTS offers_by_sender ON offers (sender, created);
CREATE INDEX IF NOT EXISTS offers_by_receiver ON offers (receiver, created);
CREATE INDEX IF NOT EXISTS offers_by_check ON offers (check_job);
CREATE INDEX IF NOT EXISTS offers_by_reprice ON offers (reprice_job);
