-- BT1 (12-18): bets on the lines, for a database set up before BT1 (schema.sql already has the table for a new one).
-- Run ONCE, right before deploying the BT1 Worker:
--   npx wrangler d1 execute gm-chat --remote --file=migrations/0007_bets.sql --yes
-- It only creates a table and indexes (IF NOT EXISTS): a second run changes nothing.

-- BT1 (12-18): bets on the lines, record keeping only (claude/HANDOFF_BT1_BETS_2026-12-17.md; src/bets.js; the engine's
-- side is modules/bets.py). One row a bet, from its proposal to its result. Its own table: a bet has two managers (the
-- proposer, and the accepter once matched), and every route names the signed-in manager in its WHERE, so an open
-- proposal to Dana never reaches Tyler's routes. market is the market as priced (JSON; the snapshot's "bets", never the
-- page's or the model's numbers): {"k":"m","week","id","a","b","kind"} | {"k":"s","id","m"} | {"k":"c","text"}.
-- line / odds: the proposer's side as priced (priced_run: the snapshot's run), or his custom odds (custom_odds 1).
-- state: open | confirming (accepted after the line moved: the proposer confirms at new_line / new_odds) | matched |
-- settled (result: proposer | accepter | push | void; net_cents: the proposer's net) | declined | withdrawn | expired |
-- countered (a to-one proposal its receiver answered with a counter: countered_by). Nothing is paid through the app.
CREATE TABLE IF NOT EXISTS bets (
  id            TEXT PRIMARY KEY,        -- 16 random bytes, base64url
  mkey          TEXT NOT NULL,           -- the market's key ("m:8:Dana|Marcus:moneyline", "s:title:Marcus", "c")
  market        TEXT NOT NULL,           -- the market (JSON, above)
  side          TEXT NOT NULL,           -- the proposer's side (a, b, over, under, yes, no, proposer)
  line          REAL,                    -- a spread or total's number for his side (null: moneyline, season, custom)
  odds          INTEGER NOT NULL,        -- his American odds (the accepter takes the exact other side)
  custom_odds   INTEGER NOT NULL DEFAULT 0,
  priced_run    TEXT,                    -- the snapshot run the line came from (null: custom odds)
  stake_cents   INTEGER NOT NULL,        -- whole dollars, at most the snapshot's cap
  proposer      TEXT NOT NULL,           -- the session's, never the model's or the page's
  receiver      TEXT,                    -- one named manager, or null: anyone (the first to accept takes it)
  accepter      TEXT,
  state         TEXT NOT NULL,
  new_line      REAL,                    -- confirming: the line now
  new_odds      INTEGER,
  new_run       TEXT,
  parent        TEXT,                    -- the proposal this one counters
  countered_by  TEXT,
  declined_by   TEXT,                    -- an anyone proposal: who declined it (JSON list; it stays open to the rest)
  created       INTEGER NOT NULL,        -- unix seconds
  expires       INTEGER NOT NULL,        -- its market closes (the first tip, the season market's end) or custom_days
  matched_at    TEXT,                    -- ISO (UTC): binding from here
  finished      INTEGER,                 -- closed or matched (unix seconds)
  result        TEXT,
  net_cents     INTEGER,                 -- the proposer's net (the accepter's is its negative)
  why           TEXT,                    -- the result in words, or why it was void
  settled_at    TEXT,
  prev_result   TEXT,                    -- a re-settle (a stat correction): the result before
  resettled_at  TEXT,
  reason        TEXT                     -- why the last accept or confirm was refused (shown to the two)
);
CREATE INDEX IF NOT EXISTS bets_by_proposer ON bets (proposer, created);
CREATE INDEX IF NOT EXISTS bets_by_receiver ON bets (receiver, created);
CREATE INDEX IF NOT EXISTS bets_by_accepter ON bets (accepter, created);
CREATE INDEX IF NOT EXISTS bets_by_state ON bets (state, expires);
