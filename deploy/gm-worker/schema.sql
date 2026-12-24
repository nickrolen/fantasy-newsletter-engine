-- The GM chat's D1 database (deploy/gm-worker). Applied once, on a new database:
--   npx wrangler d1 execute gm-chat --remote --file=schema.sql
-- An existing database (set up before GT1) runs migrations/0002_pack.sql once instead.
-- One set up before GC1 (separate chats) runs migrations/0003_chats.sql once.
-- One set up before GP1 (pricing) runs migrations/0004_pricing.sql once.
-- One set up before GM4 (moves through the GM) runs migrations/0005_moves.sql once.
-- One set up before T2 (trade offers) runs migrations/0006_offers.sql once (idempotent: a second run changes nothing).
-- One set up before BT1 (bets) runs migrations/0007_bets.sql once (idempotent: a second run changes nothing).
-- One set up before FX7 (the day's runs) runs migrations/0008_runs.sql once (idempotent: a second run changes nothing).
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
  pricings       INTEGER NOT NULL DEFAULT 0,   -- GP1: engine pricings counted (a refusal or failure is given back)
  PRIMARY KEY (manager, day)
);

-- FX7 (12-23): the engine runs each manager starts in a day (a pricing, a move's check and apply, a status or journal
-- save, an offer's re-check or re-price), whatever came of them: usage.pricings is given back on a refusal, this never is.
CREATE TABLE IF NOT EXISTS runs (
  manager  TEXT NOT NULL,
  day      TEXT NOT NULL,             -- the league day (Pacific)
  n        INTEGER NOT NULL DEFAULT 0,
  PRIMARY KEY (manager, day)
);

-- GP1 (12-03): the GM's engine pricings (claude/HANDOFF_GP1_GM_PRICING_2026-12-03.md). One row a pricing.
-- moves, result, pid and chat_id are plain text ONLY until the page has stored the result (encrypted) and
-- acked it, or for 24 hours undelivered; then they're set to NULL and the row keeps only the id, the
-- manager, the state and the times (the counter and the audit). state: pending (dispatched) | running (the
-- runner fetched it) | done | refused | failed. counted: 1 while it counts against the day's pricings.
-- At most one pending or running pricing a manager (the unique index).
CREATE TABLE IF NOT EXISTS price_jobs (
  id         TEXT PRIMARY KEY,      -- 16 random bytes, base64url: the only thing ask.yml's dispatch carries
  manager    TEXT NOT NULL,         -- the session's, never the model's
  chat_id    TEXT,                  -- the chat the result goes to
  pid        TEXT,                  -- the proposal (the confirm card) it came from
  moves      TEXT,                  -- "Nick: +A -B" (gm_price's grammar)
  state      TEXT NOT NULL,
  created    INTEGER NOT NULL,      -- unix seconds: the tap (the 5-minute timeout runs from here)
  fetched    INTEGER,               -- the runner fetched it
  finished   INTEGER,               -- the result came back, or it failed
  read_at    INTEGER,               -- the GM's read was asked for (once a job)
  delivered  INTEGER,               -- the page stored it and acked (or it expired)
  day        TEXT NOT NULL,         -- the league day it counts on
  counted    INTEGER NOT NULL DEFAULT 0,   -- which of his day's pricings it is (1, 2, 3); 0: not counted
  result     TEXT                   -- {verdict, summary, result, run, priced_at}
);
CREATE UNIQUE INDEX IF NOT EXISTS price_jobs_one_running ON price_jobs (manager) WHERE state IN ('pending', 'running');
CREATE INDEX IF NOT EXISTS price_jobs_by_manager ON price_jobs (manager, delivered, created);

-- GM4 (12-07): moves through the GM (claude/HANDOFF_GM4_MOVES_THROUGH_THE_GM_2026-12-07.md; LEAGUE_RULES
-- rule 17). One row a move a manager's GM proposed: its check (ask.yml, kind check) and, once he confirms,
-- its RECEIPT. Receipts are league records, not private (design s.3): the text is kept in plain text.
-- state: checking (the check job dispatched) | checked (the Confirm card) | refused (the ledger's words in
-- reason) | failed (no result in 5 minutes) | expired (the card's 15 minutes passed, or a receipt since the
-- check touched the same player or manager) | cancelled | confirmed (the receipt: binding, the player
-- reserved) | applied (in the ledger: applied_entry_id, Nick's issue) | needs_nick (the ledger refused it at
-- the apply: a race outside the GM; Nick rules on his page: applied, or ruled_out: no receipt any more).
-- A card that never became a receipt (no code) keeps its words two days, or until he clears his history. One checking row a manager (the unique index).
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

-- T2 (12-10): trade offers between two managers, through their GMs (claude/HANDOFF_T2_TRADE_OFFERS_THROUGH_THE_GMS_
-- 2026-12-10.md; src/offers.js). One row an offer. Its own table, not a kind of moves: an offer has TWO managers (every
-- query names the signed-in one as sender or receiver, so a third manager's route never reaches a row), its own states,
-- and must never be in a GM's pending receipts, a move's conflicts or a moves route. trade and priced are plain text,
-- as a price job's result is before its delivery (the Worker shows them to two managers, so they can't be sealed with
-- one manager's key): priced and repriced go a day after the offer closes, the trade text 30 days after (an accepted
-- trade's text stays: a record). state: open | accepting (Accept's re-check running: check_job) | accepted | declined |
-- withdrawn | countered (the receiver sent a counter: countered_by) | expired | undone (an accepted trade Nick took back:
-- scripts/gm_takeback.py). One open offer between two managers.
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
