# The hub's GM chat: the Worker

Design: `claude/HUB_GM_CHAT_DESIGN_2026-12-01.md`. This folder is phase (a), one Cloudflare Worker:
- `src/index.js`: the routes, auth, caps and streaming;
- `src/prompt.js`: the GM's instructions (when to look things up; the chart block's syntax);
- `src/pricing.js` (GP1): the pricing's shared parts (the moves' shape check, the dispatch, the GM's read);
- `src/tools.js` (GT1): the GM's read-only lookups (`player`, `team`, `box`, `history`, `newsletter`, `search`,
  `free_agents`), answered from the data pack in D1;
- `public/`: **the chat page itself** (Nick, 12-02), served by the Worker from its own address
  (`https://gm-chat.nickrolen30.workers.dev/`), never the hub's: every GitHub Pages site on the account shares
  `nickrolen.github.io`, so a page there could read a saved sign-in. The hub only links to it (Home's
  "Your GM" row and the Front office's last card; `config/league_config.json` `hub.gm_chat_url`).
  - `index.html`, `app.css`, `app.js`: setup with an invite code, sign-in, the chat (streaming), clear history,
    sign out, Add to Home Screen;
  - `client_crypto.js`: the passphrase crypto (the page and the tests share it);
  - `render.js`: the GM's answer as safe HTML (escaped, a fixed set of tags; a `chart` block becomes an empty
    `<figure class="gmchart">`);
  - `charts.js` (GT1): the chart kinds, `validate` and `svg` (the page draws every chart itself);
  - `chats.js` (GC1): separate chats' pure parts: the fresh-chat gap, titles, dates, chat ids;
  - `pricing.js` (GP1): the pricing cards' pure parts (the result card's rows from `gm_price.public`'s JSON);
  - `_headers`: the page's CSP and other headers (Workers static assets);
  - the icons, the manifest, and the hub's two fonts (OFL).
- The page may call the Worker only from its own address: any other origin, the hub included, is refused. No CORS.

**Storage:**
- **KV** holds the league snapshot.
- **D1** (`schema.sql`; an older database adds GT1's tables with `migrations/0002_pack.sql`, once) holds:
  - the data pack (GT1): small records each cloud run uploads (`scripts/gm_pack.py --push`, `POST /pack`), and
    their search index;
  - the accounts: a salt and a token hash;
  - the invites: hashes only;
  - the chat history: ciphertext only, in separate chats (GC1; each chat's title is ciphertext too);
  - the daily usage: counts and dollars, no text.

**No secret lives in this folder:**
- `ANTHROPIC_API_KEY`, `UPLOAD_TOKEN` and (GP1) `GITHUB_DISPATCH_TOKEN` are Worker secrets (`wrangler secret put`).
- `GM_WORKER_URL` and `GM_UPLOAD_TOKEN` are GitHub secrets in `newsletter-state`, for the cloud run's push (`scripts/gm_snapshot.py --push`).

**Tests:** `node --test test/*.test.js` (Node 22+; no install needed). `test/page.test.js` covers the page's files.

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
8. **Try it from the command line** (optional; the page does the same):
   ```cmd
   python scripts\gm_invite.py Nick
   python scripts\gm_chat_try.py https://gm-chat.<subdomain>.workers.dev Nick --invite <the code>
   python scripts\gm_chat_try.py https://gm-chat.<subdomain>.workers.dev Nick "How does my week 9 look?"
   ```
   The second line asks you to choose your GM passphrase. The page signs in with the same one.

## Everyday
- **An invite:** `python scripts\gm_invite.py Hayden`. Text him the code and the link it prints. He opens the link (or the hub's "Your GM"), enters the code and picks a passphrase. It works once, for 7 days. A new invite resets his passphrase and deletes his old history.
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
  - The model, the hub's address (the page's "‹ Hub" link), the daily message cap (40) and each manager's monthly budget ($10) are in `wrangler.toml` `[vars]`. Change them, then run `npx wrangler deploy`.
  - A message counts toward the daily cap even if Anthropic then fails to answer.
  - `DAILY_RUNS` (25): the engine runs one manager can start in a day, counted whatever comes back.
  - A cap of `"0"` switches that thing off.
  - The account's own monthly limit is set in the Anthropic Console, not here. The newsletter's count is $180 a month; the
    four managers' $10 each are not in it.

## GT1: the data pack and the lookups (12-02)

- **Once, on the existing database** (before deploying the new Worker):
  ```cmd
  cd C:\Users\1429524\Desktop\newsletter\deploy\gm-worker
  npx wrangler d1 execute gm-chat --remote --file=migrations/0002_pack.sql
  ```
  A second run fails at its first line (the column is already there); nothing is lost.
- **Then** `npx wrangler deploy`, the engine deploy, and `python scripts\state.py install-workflows` (the run's new
  step "Push the GM chat's data pack"). The next run uploads the pack; until then a lookup says the pack isn't
  there yet.
- **What's there:** `npx wrangler d1 execute gm-chat --remote --command "SELECT section, COUNT(*), SUM(LENGTH(json)) FROM pack GROUP BY section"`
  and `... --command "SELECT * FROM pack_meta"` (its run and time).
- **Usage** gains `lookups` (the GM's tool calls, summed per manager per day).
- `wrangler d1 export` can't export a database with a virtual table (the search index, FTS5); nothing here needs an export.

## GC1: separate chats (12-02)

- **What Nick chose (12-02):** a New chat button, a Chats list, a fresh chat after 6 hours since his last
  message, and the last 30 chats kept.
- **The fresh-chat gap:** `FRESH_AFTER_HOURS = 6` in `public/chats.js`, the one place it lives. When the page
  opens and the open chat's last message is older than that, a new chat starts; the old one stays in the list.
- **Chats kept:** `LIMITS.keepChats = 30` in `src/index.js`. After each store, chats beyond his newest 30 go,
  with their turns. The 500-turn cap per manager (`LIMITS.keepTurns`) stays.
- **Storage:** D1 `chats` (manager, id, times, the encrypted title) and `messages.chat_id`. Only the open chat's
  turns go with a question.
- **Routes:** `/chats`, `/history` with `chat_id`, `/store` with `chat_id` and `title`, `/delete_chat`; `/clear`
  deletes every chat. A page from before GC1 (no `chat_id`) continues his newest chat.
- **Once, on the existing database, right before deploying this Worker:**
  ```cmd
  cd C:\Users\1429524\Desktop\newsletter\deploy\gm-worker
  npx wrangler d1 execute gm-chat --remote --file=migrations/0003_chats.sql
  npx wrangler deploy
  ```
  Each manager's existing messages become one untitled chat ("Earlier chat"). A second run fails at its first
  line (the column is already there); nothing is lost.
- **Check:** `npx wrangler d1 execute gm-chat --remote --command "SELECT manager, COUNT(*) FROM chats GROUP BY manager"`
  (counts only; titles are ciphertext).

## GP1: the GM prices moves (12-03)

`claude/HANDOFF_GP1_GM_PRICING_2026-12-03.md`; the mock Nick approved 12-03.
- **The flow:** the GM calls `propose_price` (never a pricing itself) -> the page draws a confirm card -> his
  **Price it** POSTs `/price` -> a row in D1 `price_jobs` and a `workflow_dispatch` of `ask.yml` in
  `newsletter-state` with **only the job id** -> the runner GETs `/price_job/<id>` (upload token), prices it
  (`scripts/ask.py gm-price`, the same `gm_price.price_live` as a `Price:` issue), POSTs `/price_result` -> the
  page (polling `/price_status` every 10 s while one runs, and on opening and coming back) draws the result card,
  asks the GM for its read (`/chat` with `price_read`: not one of the day's 40), stores both encrypted and
  acks (`/price_ack`): the moves and the result's plain text are deleted then (or after 24 hours undelivered).
- **Caps:** `DAILY_PRICINGS` (3) a manager a league day, counted in `usage.pricings`; a refusal, an engine
  error, no result in 5 minutes, or a dispatch GitHub doesn't accept gives it back. One running a manager.
- **Setup:** `migrations/0004_pricing.sql` once (`npx wrangler d1 execute gm-chat --remote --file=...`; not
  `d1 migrations apply`: this folder's migrations are run by hand, and that command would re-run 0002/0003);
  the secret `GITHUB_DISPATCH_TOKEN` (fine-grained: `newsletter-state` only, Actions read and write);
  `GITHUB_REPO`, `GITHUB_WORKFLOW`, `GITHUB_REF` in `wrangler.toml`.
- **Tests:** `test/gp1.test.js` (the routes, the tool, refunds, the migration, the cards' pure parts) and
  `test/gp1_page.test.js` (the real page on a tiny fake DOM, `test/fake_dom.js`, against the real Worker).

## G2: the GM prices trades (12-08)

`propose_trade({trade, why})` is in every manager's tool list (whatever `MOVES_LIVE` says: a pricing records
nothing). The flow is GP1's: the confirm card ("Price this trade?", the two sides, "about a few minutes"), his tap
POSTs `/price` with `kind: "trade"`, ask.yml gets the job id only, `scripts/ask.py gm-price` sees the job's kind
(`/price_job` returns it, from the text's head) and prices it with `modules/gm_trade.py`, and the result card draws
the engine's own strings (`gm_trade.public`'s `card`). Same counter (1 of 3 a day), same give-back on a refusal or a
timeout; a trade's timeout is 7 minutes (`TRADE_TIMEOUT_S`), a move's still 5. The Worker checks the shape only
(his name on one side, the grammar's characters); the engine checks the rules. No D1 change: the kind is read off
the job's text.

## G2b: the engine picks the forced drop and the fill (12-09)

A trade no longer has to name a drop (Nick, 12-08: the GM "should pick whatever the player to drop... that would be
best for the manager's 'Balanced' percentage values"). `modules/gm_trade_choice.py` chooses, on each team's roster
after the trade, the drop that costs it least and the best free agent for an open spot the trade leaves (Balanced,
advice's own pricing), before the two season passes. The grammar gains `; <Manager> adds <player>` (a named add is
honoured, as a named drop is). The Worker's changes: the prompt (the GM never asks for a drop or an add; an unmarked
change cleared the noise, on both sides), the tool's description, the read, the shape check's message, and the
result card keeps up to 8 move lines (`card.drops`: drops, adds, "≈" runner-ups, an open spot that waits).
`test/g2b.test.js` pins them.

## GM4: moves through the GM (LEAGUE_RULES rule 17)

`claude/HANDOFF_GM4_MOVES_THROUGH_THE_GM_2026-12-07.md`. On for everyone since 2027-01-01: `MOVES_LIVE = "true"`
in `wrangler.toml`. `"false"` turns it off (the GM isn't offered `propose_move`, the move routes refuse, and the GM says "Moves through the GM
start soon; for now, post it in the group chat as usual.").

- **The check:** the GM calls `propose_move`; the Worker stores a row in `moves` (state `checking`) and dispatches
  `ask.yml` with `{job, kind: "check"}`. The runner (`scripts/ask.py gm-check`) fetches the move and the pending
  receipts (`GET /move_job/<id>`), runs the ledger's own checks in a dry run (`modules/gm_moves.check`) and posts the
  result (`POST /move_checked`). No league rule lives in the Worker.
- **The Confirm card** (`public/moves.js`): 15 minutes at most (or until the claim week ends), and stale as soon as a
  receipt since the check touches the same player or the same manager. Confirm (`POST /move_confirm`) stores the receipt:
  a 4-character code and this Worker's time (the claim's time), and the player is reserved in every GM's context
  ("Pending moves (binding)") until a snapshot's ledger carries it (`snapshot.ledger.last_entry`).
- **The apply:** `entry.yml` is dispatched with `{move: <id>}`; its `gm-move` job runs `run.yml` (refresh, entry) and
  `scripts/apply_entry.py apply --gm` applies the receipt (and every confirmed one still waiting) with the receipt's
  time; `apply_entry.py gm-finish` opens Nick's issue (label `gm-move`, the title is the group-chat post; `NEEDS NICK:`
  with `needs-ruling` when the ledger refused it) and calls `POST /move_applied`. A confirmed receipt with no dispatch
  is dispatched again a minute on, and one with no callback 45 minutes on (`MAX_DISPATCHES` 4).
- **D1:** `migrations/0005_moves.sql` once, before deploying (`npx wrangler d1 execute gm-chat --remote
  --file=migrations/0005_moves.sql`).

## GM5: Nick's GM moves in (the design's phase (c))

`claude/HANDOFF_GM5_NICKS_GM_MOVES_IN_2026-12-07.md`. `COMMISSIONER = "Nick"` in `wrangler.toml` names him (unset:
nobody gets the journal or the commissioner's lines; never a default name). Live at deploy, whatever `MOVES_LIVE` says.

- **The read:** every run's `scripts/gm_snapshot.py --push` also POSTs the journal (`config/GM_JOURNAL.md`'s entries,
  newest first) to `POST /journal` (the upload token): its own KV key, `journal:<commissioner>`, never the snapshot's.
  It goes into his manager block only (the uncached third block): the newest ~3,000 characters, and how many older
  entries aren't shown (`src/journal.js journalText`). The other three managers' prompts are unchanged and share one
  cached prefix; his tool list has `propose_journal`, so his cached prefix is his own.
- **The write:** `propose_journal({line})` (his tool list only). The Worker checks the shape (one line, `Journal:`, the
  characters a line can hold) and stores a `moves` row of kind `journal` (state `checked`; no check job). The card
  (`public/journal.js`) shows the exact line with **Cancel / Save**. Save (`POST /journal_save`) is a GM4 receipt (a
  code, this Worker's time) and GM4's apply (`entry.yml` with `{move: <id>}`): `gm_moves.apply_journal` writes it with
  `(GM #K7Q2)` as its id, only for the commissioner; `gm_journal.parse` refusing it reads "Not saved: <the reason>"
  (`POST /move_applied` verdict `refused`). No group-chat post and no issue (only a NEEDS NICK one, without the line).
  Once applied or refused, the row's text is blanked (the file has it; his encrypted chat keeps the card).
- **Never** in another GM's pending list, never a move's conflict, never in a log line. No D1 migration (the `moves`
  table takes the new kind as it is).

## G3c: Nick's queued window moves

`claude/HANDOFF_G3C_NICKS_QUEUED_WINDOW_MOVES_2026-12-07.md`. The commissioner's GM can queue his own Monday WINDOW
moves for the Yahoo bot (`src/queue.js`). Live at deploy, whatever `MOVES_LIVE` says (a window move isn't a chat move).
No D1 migration: a queue row is a `moves` row of kind `queue` (`kind` is free text).

- **The tool:** `propose_queue({move, why})`, in the commissioner's tool list only (beside `propose_journal`).
  `normQueue` checks the shape only ("+A -B; if gone: +C", "+A to IL", "cancel Q3"); everything else is the engine's
  (`gm_moves.check` -> `move_ledger.make_queue`).
- **The flow is GM4's:** a check job (ask.yml, the id only); the card "Queue this window move?"; his Confirm
  (`/move_confirm` and `/move_check` accept his queue rows while moves are off); the receipt; entry.yml's apply
  (`gm_moves.apply_queue`). The card waits for the apply ("Queueing") and then reads "Queued: GM #K7Q2. The bot makes
  it at the window; it's checked again there." or "Not queued: <the reason>" (the callback's `refused`).
- **Private:** a queue row is never in any GM's pending list (it reserves nobody) and never another manager's
  conflict; no group-chat post and no issue (only a NEEDS NICK one). His queue reaches his block only: the runs push it
  with his journal (`POST /journal`'s `queue`, KV key `queue:<commissioner>`), plus his queue receipts since.
- **Tests:** `test/g3c.test.js` (8).

## ID1: drafted injury entries (Nick's only)

`claude/HANDOFF_ID1_DRAFTED_INJURY_ENTRIES_2026-12-09.md`. Each nightly, the engine (`modules/injury_drafts.py`) picks
the players (rostered, and free agents at the O-past-3-games nudge's threshold) with a new O/OFS tag or an injury Out on
the NBA report and no entry, or an entry the report or the tag contradicts, or one due; Claude searches the news (the
newsletter's key and caps); the engine writes the entry line and pre-checks it through overrides.py's own checks; and
the night's drafts go to `POST /injury_drafts` (the upload token; the commissioner only). No D1 migration: a draft is a
`moves` row of kind `injury` (state `checked`: the card; its fields in `check_json`, keyed by the engine's draft key).

- **The card** (`public/drafts.js`): one line at the top of his chat ("Drafted injury entries · 2 waiting") opens into
  one card per draft: the player, the entry line, when he's back, the reason, the sources as links, **Cancel / Save**
  (or **Dismiss** when there's nothing to save: no date in the news, no source, a refused pre-check). The cards ride
  `/move_status` (`drafts`, his only); they're never in a chat.
- **Save** (`POST /draft_save`) is a GM4 receipt and GM4's apply (`entry.yml` with `{move: <id>}`):
  `gm_moves.apply_injury` writes it through `apply_entry.injury_change` (the phone path) and `overrides.apply`, only for
  the commissioner. A refusal at the apply reads "Not saved: <the reason>" (`/move_applied` verdict `refused`). No
  group-chat post and no issue (only a NEEDS NICK one). **Cancel** is `/move_cancel`; an unanswered card expires at
  its `valid_until` (the engine's `injury_drafts.valid_days`, at most 7 days). The next night reads every draft's state
  back (`GET /injury_drafts`).
- **His GM** reads his open drafts in his block (never cached, never another manager's) and can talk about them; it has
  no tool to save or change one. A draft is never in a GM's pending list, never a move's conflict, `/move_confirm` or
  `/move_check`.
- **Tests:** `test/id1.test.js` (8), `test/id1_page.test.js` (the click-through).

## ID2: every hub flag is also a card (Nick's only)

`claude/HANDOFF_ID2_EVERY_FLAG_A_GM_CARD_2026-12-11.md` (Nick, 12-11: "then I don't have to do anything but review
cards in the morning"). Each nightly the same step (`modules/injury_drafts.run`, with `modules/flag_cards.py`) gives
every open flag on the hub's Home line (`open_flags.open_now`: a passed return date, a rest pattern, a rest entry to
review or out for the season) a card, or keeps its open one. No D1 migration: a flag card is the same `moves` row of
kind `injury`, with `"card": "flag"` in `check_json`.

- **The card:** the flag's own words, what the news said (a passed return date: ID1's news check, folded into the
  card), and **1-4 choices, one Save each**, each the exact phone-entry line it writes (the flag's Copy-button entries,
  MM/DD filled), or **Keep it as is**. The line at the top counts every waiting card ("Waiting for you · 4"); the hub's
  "In your GM" link (`#cards`) opens it.
- **Save** (`POST /draft_save` with `choice`: its index): the Worker writes the row's text from the **stored** choice
  (`choiceText`), never from the page, and the receipt (`/move_job`, `/move_receipts`) says `card: "flag"` and the
  engine's `key`. The apply is ID1's (`gm_moves.apply_injury`) with the card's forms (a return date, a removal, a rest
  entry, its removal, a "no entry"), `by` "GM card #K7Q2". **Keep** writes no entry: its text is `Keep as is: <player>`,
  and the apply records an acknowledgement in `output/injury_drafts.json` that quiets the flag until it changes.
  After the Save the card reads "Saved: Rest: Marcus b2b (GM #K7Q2)." or "Kept as is (GM #K7Q2).".
- **The push** also carries `renew` ([{key, valid_until}]: an open flag's card waits on) and `closed` ([{key, why}]: the
  flag closed, "No longer needed: ..."). A newer card supersedes an open one of the same player **and subject**
  (`injury` or `rest`), so a rest card never replaces an injury one. `GET /injury_drafts` returns each card's `choice`.
- **His GM** lists the waiting cards with their choices in his block (never another manager's).
- **IS1 (12-17):** four more kinds that are no flag on the hub's line (`rest-term`, `rest-end`, `rest-keep`, `limit-check`),
  the subject `minutes`, and the lines `Minutes: <player> 17 for 3 games` / `Minutes remove: <player>`; a minutes limit may
  also end an injury line. No new route, no D1 migration. `test/is1.test.js` (4).
- **Tests:** `test/id2.test.js` (7), `test/id2_page.test.js` (the click-through).

## V5: each manager's team status (`claude/HANDOFF_V5_TEAM_STATUS_2026-12-10.md`)

Nick, 12-08: "Each manager sets his own in his GM chat (a Save card); shown on the hub to everyone." Win-now, Balanced
or Rebuild; it changes how the engine's Advice weighs his moves (`modules/team_status`, league_config
`advice.team_status`). No D1 migration: a status card is a `moves` row of kind `status` (state `checked`; its status
and the line saying what it changes in `check_json`).

- **The tool** `propose_status({status})` is in **every** manager's tool list (`src/status.js STATUS_DEF`), live
  whatever `MOVES_LIVE` says (a status is not a chat move). The model gives the word only: the Worker writes the entry
  `Status: <manager> Rebuild` from **his signed-in session**, never from the model's text or the request body, so a GM
  can only ever set its own manager's team. `GENERAL` carries `STATUS_RULES` (the same for everyone: cached).
- **Every team's status is public:** the runs put it in the snapshot (`team_status`: each team's status and what each
  status does to Advice, in the engine's words); every GM reads it from the cached block.
- **The card** (`public/status.js`): "Set your team status to Rebuild?", the line from the snapshot, **Cancel / Save**;
  "Saving · About a minute."; "Saved: your status is Rebuild (GM #K7Q2)."; "Not saved: …" (NEEDS NICK); stored once in
  his chat as an `sdone` card. The page gets a `teamstatus` event (not `status`: that one is the thinking line).
- **Save** (`POST /status_save`, his own card only: another manager's is 404) is a GM4 receipt and GM4's apply
  (`entry.yml` with `{move: <id>}`): `gm_moves.apply_status` writes `config/TEAM_STATUS.json` through
  `team_status.apply_receipt` (his own team only; idempotent on the code), facts-only. No group-chat post and no issue
  (only a NEEDS NICK one). **Cancel** is `/move_cancel`; an unanswered card expires after a day. His cards ride
  `/move_status` for every manager, moves live or not. A status row is never in a GM's pending list, never a move's
  conflict, `/move_confirm` or `/move_check`.
- **Tests:** `test/v5.test.js` (7).

## T2: trade offers between managers through their GMs (`claude/HANDOFF_T2_TRADE_OFFERS_THROUGH_THE_GMS_2026-12-10.md`)

Nick, 12-10: "A proposes in his GM; B gets it in his GM, priced from his side, and taps Accept, Decline or Counter."
Accept is a record only; private until accepted; free for B (only a counter costs its sender a pricing); no approval;
unlimited counters. Switched by **`TRADES_LIVE`** (`wrangler.toml`: `"true"` since 2027-01-01; `"false"`; or a comma list, both sides of
an offer on it). **D1: `migrations/0006_offers.sql`, once, before the first deploy** (a new table `offers`; idempotent).

- **Send** (`POST /offer_send {job}`): his tap on "Send to <B>" under his own trade result card. The Worker takes the
  trade text and its priced result from **his own price job** (never the page or the model), him from the session and
  B from the trade's head. While trades are live a trade job keeps its plain text past the ack (24 hours at most, or
  until sent). One offer per priced trade; one open offer between two managers: sending to B while B's offer to him is
  open is his **counter** (B's offer closes `countered`, linked both ways); while his own is open, he withdraws first.
- **The receiver** (`POST /offer_status`: his own offers only) sees it at the top of his chat ("Trade offers · 1 from
  Marcus") and once as an `offer` card in his chat (`/offer_seen`), priced **from his side**: the engine's
  `card_partner` (gm_trade.public: the same numbers, his column first). **Decline** (`/offer_decline`), **Counter** (the
  composer asks his GM; the counter is a new `propose_trade` on his count, then Send), **Accept** (`/offer_accept`),
  and, when a run newer than the pricing came, **Re-price (free)** (`/offer_reprice`: a price job counted 0 that lands
  in his chat with the GM's read and becomes the offer's view). The sender can **Withdraw** (`/offer_withdraw`).
- **Accept** dispatches a re-check (a price job counted 0 whose kind is `trade_check`: `gm_issue.check_trade_job`, the
  trade's rules on today's files, nothing priced; never shown as a pricing). Passed: **Accepted** ("do it on Yahoo; it
  takes effect the Monday after (rule 13)"). Refused: the offer stays open with the engine's words. No issue, no post.
- **Expiry:** the end (Pacific) of the second window day (a fantasy week's first day, the snapshot's `league.weeks`)
  after the day it was sent, never past the trade deadline (`league.trade_deadline`, a T2 snapshot field). No offer
  is sent or accepted after the deadline. A missing deadline or calendar refuses; never a default.
- **Privacy:** every offer query names the signed-in manager as sender or receiver. The GM block (not cached) carries
  the rules and his own offers while trades are live for him; an **agreed** trade's text and day (never its prices) go
  to every GM for two weeks (`AGREED_PUBLIC`). A closed offer's prices go a day after it closes; an unaccepted one's
  text 30 days after.
- **V5 decision 13:** a moves pricing card draws the engine's team status line (`gm_price.status_line`, only when set);
  the trade card already had it in its footer.
- **Tests:** `test/t2.test.js`, `test/t2_page.test.js`.

## BT1: bets on the lines (`claude/HANDOFF_BT1_BETS_2026-12-17.md`)

Record keeping only: nothing is paid through the app, no cut, no money held. Bets net with the season's pots in April
(the engine's `modules/bets.py`, `settle_up`).

- **The switch:** `BETS_LIVE` in `wrangler.toml`: `"false"` (every bet route answers "Bets aren't on yet"), `"true"`, or a
  comma list (a test). The hub's Bet links follow `config/league_config.json` `bets.live`: keep the two in step.
- **Markets:** only the snapshot's `bets` (`modules/bets.markets_part`). `/snapshot` moves it to its own KV key
  (`bets_markets`), so it is never in the GM's prompt. Moneyline from the engine's win chance (no vig); spread and total
  at the engine's numbers, even money; League Champion, Playoff Champion and Cup winner yes / no; custom (free text,
  custom odds, the commissioner marks the result). No markets for today: closed.
- **Hours:** from the night's snapshot (its `today` is today, Pacific) until today's first tip.
- **Routes** (the manager's session): `/bet_status`, `/bet_propose`, `/bet_accept`, `/bet_confirm` (the line moved: the
  proposer confirms at the new number), `/bet_counter`, `/bet_decline`, `/bet_withdraw`, `/bet_mark` (the commissioner,
  custom bets). The engine's (the upload token): `GET /bets_ledger`, `POST /bets_settle` (each result checked against
  the Worker's own arithmetic).
- **The page:** `public/bets.js` (the pure core, also imported by `src/bets.js`: one definition of the cents, the keys,
  the own-team rule), `public/bets_ui.js` (the slip and the cards; `#bet=<market>` from the hub opens the slip).
- **D1:** `migrations/0007_bets.sql`, once: `npx wrangler d1 execute gm-chat --remote --file=migrations/0007_bets.sql --yes`.

## GM6: a plan that stopped working, player news, the offers chip (2026-12-22)

- **A plan that stopped working** (`src/recheck.js`, `public/plans.js`). The snapshot's `ledger_recheck` (the engine's nightly
  re-check of each manager's pending ledger entries) is PRIVATE: `/snapshot` moves it to its own KV key, so it is never in the
  prompt every GM shares, and `/move_status` ("plans") and the manager's own block give him his rows only. **Deploy this Worker
  before the engine that sends it:** an older Worker would leave it in the shared snapshot. No D1 migration.
- **Player news** (`src/news.js`). `player_news` makes a separate Claude call with web search (`max_uses` 1, at most 2 a
  message) that holds a real player's name, his NBA team, the date and fixed words. The trusted outlets and "how recent" come
  from the snapshot (`player_news`: config `injury_drafts`); no list, no search. Its tokens and searches ($10 per 1,000) are
  added to the message's cost, so they count against `MONTHLY_USD_PER_MANAGER`.
- **The offers chip**: "1 offer waiting" beside the day's messages, while `TRADES_LIVE` is on for him.

## FX7: the bug hunt's fixes (`claude/HANDOFF_BUG_FIXES_2026-12-23.md`)

**D1: `migrations/0008_runs.sql`, once, right before deploying** (a new table; idempotent):
`npx wrangler d1 execute gm-chat --remote --file=migrations/0008_runs.sql --yes`.

- **A move the ledger refused at the apply** (`needs_nick`): the manager's card says "It didn't go in" and why. The
  commissioner's page shows it at the top with **It counts** and **It doesn't count** (`POST /move_rule`, his only). Ruled
  out, it leaves every GM's list and the player is free at once. "It counts" is for after he has entered it himself.
- **The day's runs** (`DAILY_RUNS`, table `runs`): a pricing, a move's check, its apply, a status or journal save, an offer's
  re-check and re-price each count one, refused or not. A Confirm is counted but never refused. An injury card's Save isn't
  counted.
- **The month:** each message holds $0.15 until its real cost is known, so messages sent at once can't pass the cap. A model
  that isn't in `PRICES` (`src/index.js`) is refused: add its prices when `MODEL` changes. The page says what is left of the
  month once it's under half.
- **Private words:** a card that never became a receipt loses its words after two days, or at once with "Clear my history"
  or a new passphrase. A bet proposal nobody took is deleted after two weeks.
- **Bets:** neither side can lose more than the cap. An accept takes the number on the card, never another one; if the line
  then moves against the accepter before the proposer confirms, the bet is open again for him to accept or not.
- **Trades:** a send that crosses the other manager's offer is refused until he has seen it.
  `python scripts\gm_takeback.py Nick Garrett` takes back their last accepted trade (a test, or one that fell through):
  every GM stops being told about it.
- **Tests:** `test/fx7.test.js`, `test/fx7_page.test.js`.
