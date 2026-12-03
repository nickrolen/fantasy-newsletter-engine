-- GP1 (12-03): the GM prices moves, for a database set up before GP1 (schema.sql already has these for a
-- new one). Run ONCE, right before deploying the GP1 Worker:
--   npx wrangler d1 execute gm-chat --remote --file=migrations/0004_pricing.sql
-- A second run fails at the ALTER (the column is there); nothing is lost.

ALTER TABLE usage ADD COLUMN pricings INTEGER NOT NULL DEFAULT 0;

CREATE TABLE IF NOT EXISTS price_jobs (
  id         TEXT PRIMARY KEY,
  manager    TEXT NOT NULL,
  chat_id    TEXT,
  pid        TEXT,
  moves      TEXT,
  state      TEXT NOT NULL,
  created    INTEGER NOT NULL,
  fetched    INTEGER,
  finished   INTEGER,
  read_at    INTEGER,
  delivered  INTEGER,
  day        TEXT NOT NULL,
  counted    INTEGER NOT NULL DEFAULT 0,
  result     TEXT
);
CREATE UNIQUE INDEX IF NOT EXISTS price_jobs_one_running ON price_jobs (manager) WHERE state IN ('pending', 'running');
CREATE INDEX IF NOT EXISTS price_jobs_by_manager ON price_jobs (manager, delivered, created);
