-- FX7 (12-23): the engine runs each manager starts in a day, for a database set up before FX7 (schema.sql already has the
-- table for a new one). Run ONCE, right before deploying the FX7 Worker:
--   npx wrangler d1 execute gm-chat --remote --file=migrations/0008_runs.sql --yes
-- It only creates a table (IF NOT EXISTS): a second run changes nothing. The older Worker never reads it.
CREATE TABLE IF NOT EXISTS runs (
  manager  TEXT NOT NULL,
  day      TEXT NOT NULL,             -- the league day (Pacific)
  n        INTEGER NOT NULL DEFAULT 0,
  PRIMARY KEY (manager, day)
);
