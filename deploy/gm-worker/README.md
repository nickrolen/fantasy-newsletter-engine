# The hub's GM chat: the Worker

Design: `claude/HUB_GM_CHAT_DESIGN_2026-12-01.md`. This folder is phase (a)'s backend, one Cloudflare Worker:
- `src/index.js`: the routes, auth, caps and streaming;
- `src/prompt.js`: the GM's instructions;
- `src/client_crypto.js`: the passphrase crypto. The hub's panel uses the same file.

**Storage:**
- **KV** holds the league snapshot.
- **D1** (`schema.sql`) holds:
  - the accounts: a salt and a token hash;
  - the invites: hashes only;
  - the chat history: ciphertext only;
  - the daily usage: counts and dollars, no text.

**No secret lives in this folder:**
- `ANTHROPIC_API_KEY` and `UPLOAD_TOKEN` are Worker secrets (`wrangler secret put`).
- `GM_WORKER_URL` and `GM_UPLOAD_TOKEN` are GitHub secrets in `newsletter-state`, for the cloud run's push (`scripts/gm_snapshot.py --push`).

**Tests:** `node --test test/*.test.js` (Node 22+; no install needed).

## Nick's setup (once)

Run everything in Command Prompt. Where a step prints something to send the reviewer, it's an ID, never a key or token.

1. **Node.js:** if `node --version` doesn't print v20 or later, install the LTS from nodejs.org, then open a new Command Prompt.
2. **The tools:**
   ```cmd
   cd C:\Users\1429524\Desktop\newsletter\deploy\gm-worker
   npm install
   npx wrangler login
   ```
   `login` opens the browser: sign in to Cloudflare and allow it.
3. **The storage:**
   ```cmd
   npx wrangler d1 create gm-chat
   npx wrangler kv namespace create gm-chat
   ```
   Each prints an `id`. Send both ids to the reviewer. They aren't secrets; the reviewer puts them into `wrangler.toml` and commits. Then:
   ```cmd
   npx wrangler d1 execute gm-chat --remote --file=schema.sql
   ```
4. **Deploy:**
   ```cmd
   npx wrangler deploy
   ```
   - If it asks for a workers.dev subdomain, choose one (e.g. `nickrolen`).
   - It prints the Worker's address, `https://gm-chat.<subdomain>.workers.dev`. Send it to the reviewer.
5. **The two secrets.**
   - **The Anthropic key:**
     1. In the Claude Console, go to **API keys** → **Create key**, and name it `gm-chat`.
     2. Copy the key, then run:
        ```cmd
        npx wrangler secret put ANTHROPIC_API_KEY
        ```
     3. Paste the key when it asks. It isn't shown, and it's stored only in Cloudflare.
   - **The upload token:** make a random one and store it the same way:
     ```cmd
     python -c "import secrets; print(secrets.token_urlsafe(32))"
     npx wrangler secret put UPLOAD_TOKEN
     ```
     Paste the printed token when it asks. **Keep it on screen** for step 6.
6. **GitHub:** go to `newsletter-state` → Settings → Secrets and variables → Actions → New repository secret, and add two:
   - `GM_WORKER_URL`: the address from step 4;
   - `GM_UPLOAD_TOKEN`: the same token as step 5.

   Then close the Command Prompt window: the token isn't needed anywhere else.
7. **The workflow** (it now pushes the snapshot after each run). With the engine's deploy:
   ```cmd
   python scripts\state.py install-workflows
   ```
   The next cloud run pushes the snapshot. Check that it arrived by opening `https://gm-chat.<subdomain>.workers.dev/health`: `snapshot_built_at` shows its time.
8. **Try it before the panel exists:**
   ```cmd
   python scripts\gm_invite.py Nick
   python scripts\gm_chat_try.py https://gm-chat.<subdomain>.workers.dev Nick --invite <the code>
   python scripts\gm_chat_try.py https://gm-chat.<subdomain>.workers.dev Nick "How does my week 9 look?"
   ```
   The second line asks you to choose your GM passphrase. The panel will ask for the same one later.

## Everyday
- **An invite:** `python scripts\gm_invite.py Hayden`. Text him the code. It works once, for 7 days. A new invite resets his passphrase and deletes his old history.
- **Usage:**
  ```cmd
  npx wrangler d1 execute gm-chat --remote --command "SELECT * FROM usage ORDER BY day DESC LIMIT 20"
  ```
  This shows counts and dollars only.
- **Unlock** a manager after wrong passphrases (they lock for an hour on their own):
  ```cmd
  npx wrangler d1 execute gm-chat --remote --command "UPDATE accounts SET failures=0, locked_until=0 WHERE manager='Hayden'; DELETE FROM auth_failures WHERE manager='Hayden'"
  ```
- **Caps:**
  - The model, the hub's address, the daily message cap (40) and each manager's monthly budget ($7) are in `wrangler.toml` `[vars]`. Change them, then run `npx wrangler deploy`.
  - A message counts toward the daily cap even if Anthropic then fails to answer.
  - The monthly dollar cap is the Console's spend limit ($30).
