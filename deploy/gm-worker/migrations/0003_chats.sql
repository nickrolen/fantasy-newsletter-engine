-- GC1 (12-02): separate chats, for a database set up before GC1 (schema.sql already has them for a
-- new one). Run ONCE, right before deploying the GC1 Worker:
--   npx wrangler d1 execute gm-chat --remote --file=migrations/0003_chats.sql
-- A second run fails at the ALTER (the column is there); nothing is lost.
-- Each manager's existing messages go into one chat with no title (the page shows "Earlier chat").
-- Its id is 22 random hex characters, which the Worker's chat-id rule (base64url, 22) accepts.

ALTER TABLE messages ADD COLUMN chat_id TEXT;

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

INSERT INTO chats (manager, id, created_at, updated_at)
  SELECT manager, substr(hex(randomblob(11)), 1, 22), MIN(ts), MAX(ts)
  FROM messages WHERE chat_id IS NULL GROUP BY manager;

UPDATE messages SET chat_id = (SELECT c.id FROM chats c WHERE c.manager = messages.manager)
  WHERE chat_id IS NULL;

CREATE INDEX IF NOT EXISTS messages_by_chat ON messages (manager, chat_id, id);
