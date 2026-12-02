-- GT1 (12-02): the data pack and the lookups count, for a database set up
-- before GT1 (schema.sql already has them for a new one). Run ONCE:
--   npx wrangler d1 execute gm-chat --remote --file=migrations/0002_pack.sql
-- A second run fails at the ALTER (the column is there); nothing is lost.

ALTER TABLE usage ADD COLUMN lookups INTEGER NOT NULL DEFAULT 0;

CREATE TABLE IF NOT EXISTS pack (
  key      TEXT PRIMARY KEY,
  section  TEXT NOT NULL,
  run      TEXT NOT NULL,
  hash     TEXT NOT NULL,
  json     TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS pack_by_section ON pack (section);

CREATE VIRTUAL TABLE IF NOT EXISTS pack_search USING fts5(
  key UNINDEXED, next UNINDEXED, text, tokenize = 'unicode61 remove_diacritics 2'
);

CREATE TABLE IF NOT EXISTS pack_meta (
  k  TEXT PRIMARY KEY,
  v  TEXT NOT NULL
);
