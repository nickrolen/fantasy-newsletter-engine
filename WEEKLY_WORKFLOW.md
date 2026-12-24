# Weekly Newsletter Workflow Guide

**Last updated:** November 9, 2026 (the first full Monday on the cloud; HANDOFF_MONDAY_FIXES F10)

**Times are league time (Pacific), with Phoenix in brackets.** The league's clock is Pacific (rule 0). Phoenix is one hour ahead of Pacific until 3-14-2027 and the same after it.

This is the complete step-by-step workflow for generating the CHS Alumni Fantasy Basketball League weekly newsletter. Run these steps every Monday after the previous week ends.

All commands assume you're in the project root directory:
```
cd <project_root>
```

> **Batch file note:** If you put any of these commands in a `.bat` file, replace `%d` with `%%d` and `%N` with `%%N` in `for` loops.

---

## Read this first: the cloud era (since 2026-11-04)

The league's state lives in the private repo `nickrolen/newsletter-state`, and **GitHub Actions runs the engine there on its own**:

| Run | When | What |
|---|---|---|
| **Nightly** | just after 12:00 AM Pacific: the first firing after midnight that finds the night not yet run (12:05 AM on 11-08) [about 1:05 AM Phoenix until 3-14-2027] | pulls the day's box scores, syncs Yahoo (rosters, IL, the transaction log), checks the league settings, refreshes projections and tags, re-prices the line and title odds, updates player stats, publishes the hub. **On Tuesdays it first prices the closing line** if Monday evening's closing run didn't (the fallback). |
| **Pre-tip** | Monday, in the 45 minutes before the first tip. cron-job.org fires every 15 minutes, 7:00 AM-7:45 PM Pacific; the guard admits only `[first tip - 45 min, first tip)`, so usually three runs (3:15, 3:30, 3:45 PM Pacific [4:15-4:45 PM Phoenix] for a 4:00 PM tip) | the last unlocked price of the week, player actuals for anyone added that day, the hub, and the tag record the closing line uses. A refused run is simply retried by the next firing in the window |
| **Afternoon** (step 3b, `nightly.py` mode `afternoon`) | every game day that is not a window day, about an hour before the day's first tip: the fixed firing that falls 30-90 minutes before it (`python scripts\run_guard.py afternoon` names today's) [e.g. 3:30 PM Pacific, 4:30 PM Phoenix, for a 4:30 PM tip] | the afternoon tag check: fresh Yahoo tags and the NBA report; when something changed it re-prices the live line and title odds and rewrites the hub, **writing the same state files a local Step 6 writes** (title-odds history and latest, stakes). On a window Monday the pre-tip run does this instead |
| **Closing** (H52, from Mon 11-23) | Monday, the first pre-tip firing at or after the window close (the last tip - 5 minutes: 5:55-7:25 PM Pacific this season [6:55-8:25 PM Phoenix]); the next firing, 15 minutes later, retries a refusal once. The same cron-job.org job, nothing to set up | syncs Yahoo after the close, **prices the closing line**, then rebuilds and publishes the hub (the win-% charts gain the closing line that evening). Once the line is on file, later firings do nothing |

The hub is **https://nickrolen.github.io/newsletter-hub/** (encrypted; the passphrase is the `HUB_PASSPHRASE` secret). A run that refuses opens **one** issue in `newsletter-state` ("Nightly run failed: ..."); the next good run closes it. GitHub notifies your phone.

**The rules for anything you run on this machine:**

1. **Start with `python scripts\state.py pull`. End with `python scripts\state.py push`.** Every time, Monday's newsletter included. `pull` merges when the cloud and you changed different files. When you both changed the same file it merges it only if the file has a merge rule (5g, `config\STATE_MANIFEST.json`): both sides' appends to `output\title_odds_history.jsonl` and `data\calibration\published_lines.json` are kept, and the cloud's version of a derived "latest" file (`title_odds_latest.json`, `stakes.json`, `mvp_odds.json`, `hub_state.json`, `night_paragraph.json`, `nightly_last.json`) is taken. Every merge is printed, and your versions are kept in `.state-merge\<time>\`. Any other file changed on both sides still refuses, naming it.
2. **Don't run `nightly.py` by hand.** The cloud does the nightly run, Monday's pre-tip run and the closing line.
3. **On any game day, a local run that writes state collides with the cloud's runs: the afternoon run (every game day), Monday's pre-tip runs and Monday's closing run.** They write the same files a local Step 6 writes (title-odds history and latest, stakes) and more. **Pull right before Step 6, and push as soon as the build is done.** Since 5g `pull` merges the title-odds history, the calibration log and the derived "latest" files (rule 1), so a collision on those no longer refuses; a collision on anything else still does. `python scripts\run_guard.py pretip` prints Monday's windows (the pre-tip window, the add window and its close); `python scripts\run_guard.py afternoon` names the day's afternoon firing.
3b. **Monday after the first tip, before the closing line (the closing run, within about 20 minutes of the window close; 12:05 AM Tuesday as the fallback): what's safe to push.** The closing line prices rosters and IL as at the close (its run re-syncs them and keeps the IL slots) and everything else as at the first tip, so the order of your Monday steps doesn't matter to it (H51, H52; it holds if the issue moves to Tuesday mornings too):
   - **`data\PLAYERLIST.xlsx` (Step 4.75): safe.** Every cloud run on the Monday before the tip keeps a copy, `config\snapshots\pretip\PLAYERLIST_weekNN.xlsx`, and the closing line reads it when your file was fetched after the tip. (11-16: the 6:28 PM refetch refused the close; it no longer would.) The one case it still refuses: no Monday run before the tip recorded tags, so there is no copy. Then don't refetch after the tip until the closing line has run.
   - **`config\INJURY_OVERRIDES.json` (Step 5): safe through `scripts\overrides.py`** (or a phone entry): every change goes into the history, and the closing line undoes it back to the tip. A **hand edit** of the file after the tip refuses the close.
   - **Rosters, IL slots, the transaction log (Steps 3-4): safe.** The closing run syncs them again after the close and keeps the IL slots as at the close (`config\snapshots\close\IL_SLOTS_weekNN.json`, H52), so a later IL move never reaches the closing line. A Yahoo move **after** the close refuses (rule 4: ask before it's priced).
   - **Tags and the NBA report: safe.** The close reads the last tag record taken before the tip; records after it are ignored.
   - **Step 6 (title odds, published lines, the report): safe.** The closing line adds its own rows. Step 6 rewrites `output\stakes.json` after the tip; the closing line reads the stakes as at the tip instead, from the copy every Monday run before the tip keeps (`config\snapshots\pretip\stakes_weekNN.json`, H52). Week 5's 12:05 AM close (11-17) still read Step 6's file.
   - **Never by hand: `output\live_lines_weekN.state.json`** (the week's seed).
4. **Never push state while a cloud run is going** (just after midnight Pacific for a few minutes [about 1:05 AM Phoenix], Monday's pre-tip window, and Monday's closing run in the half hour after the window closes). If you do, the cloud's push is rejected, its state goes to a `rescue/run-<id>` branch, and an issue opens: ask before merging it.
5. **After any engine update** (a commit the reviewing session made): `git push`, then `python scripts\state.py pull`, then **`python scripts\state.py set-engine`**, or the cloud keeps running the old engine. `set-engine` refuses until you've pulled whatever the cloud committed since your last sync, so pull first, every time.
6. **The Monday checklist is yours, not the hub's:** `python scripts\ledger.py checklist` prints it per team, in order, with each blocked team's reason and a Yahoo add link on every add line (since 11-09 it is no longer on the hub).
6b. **Chat claims** (league rule 7): apply them in Yahoo in the Monday window, then the reviewing session writes their `claim_week` rulings **before** Step 4's sync. Until the move ledger exists (Step 2 of the build), that order matters.
7. **The Monday window closes 5 minutes before the last tip** (about 6:55 PM Pacific [7:55 PM Phoenix]). Moves made after your morning sync are caught by the cloud's Monday polls and the closing run's sync; you don't need to sync again.
8. **After the issue goes out: `python scripts\archive_issue.py --week N`**, then `state.py push`. The hub's archive shows it from the next run.
9. **A failed pre-tip run** (the issue opens, `Nightly run failed: pretip/...`): read the run's log in Actions. Each firing in the window retries on its own. If the failing step says `ActualsStale` (a player added that day is not in `data\player_actuals.json`): `python scripts\state.py pull`, `python scripts\fetch_player_actuals.py`, `python scripts\state.py push`, before the next firing. Since 11-10 the pre-tip run fetches actuals itself, so this should not recur; the note stays. If every firing fails, the closing line falls back to the 12:01 AM run's tag record; only if that is missing too does the week get `no closing line`.
9b. **A refused closing line** (H52, Nick 11-17): it no longer stops the night. The issue opens as `Closing line refused (the night went on): closing/...` (or `Nightly run failed: closing/...` when the Monday-evening closing run refused), the hub shows a banner (`Week N's closing line refused: ...`), and the nightly's record carries a `closing` block. The 12:05 AM run retries it first thing every night until it prices. **If it can't price** (the reason says what): fix the input if you can; otherwise `python scripts\state.py pull`, `python scripts\nightly.py --no-closing-line --week N --reason "..."`, `python scripts\state.py push`. **Do it before the next Monday's window closes:** after that the week is never retried (the engine only offers the latest closed week), and the banner changes to `Week N's closing line was never priced`. Only `ClosingChanged` (a second run would write different bytes) still stops the night: that one needs the reviewing session.

**What still happens here, by hand, each Monday:** Steps 0-10 below, the newsletter. The cloud already pulled Sunday's box scores just after midnight Pacific; Step 1 pulling them again is harmless (rows are deduplicated).

**Two things that live in the public engine repo, not in state:** the NBA schedule file (Step 0) and the code. If Step 0's refetch changes the schedule, tell the reviewing session: it commits the file, then `git push` and `python scripts\state.py set-engine` so the cloud uses the new schedule.

**The Monday-night build (Nick, 11-25; from 11-30 on).** The newsletter is built and published on Monday night, after the add window closes. The issue's Betting Lines are **Monday's closing line**, already priced by the closing run; Step 6 prints it and prices no line of its own (5g). The cloud has already done the data steps by then.

1. **Wait for the closing run.** The window closes 5 minutes before the last tip (`python scripts\run_guard.py pretip` prints the close, e.g. `the Monday window closed 18:55 PST`). The closing run prices the line within about 20 minutes of the close: its run row in Actions (`newsletter-state` -> Actions -> the pre-tip workflow) says **Closing line priced**. Locally: after step 2's pull, `output\closing_line_weekN+1.json` is there (`dir output\closing_line_week*.json`). If it isn't, Step 6 refuses and says so.
2. `python scripts\state.py pull`
3. **Skip Steps 0, 1, 3, 4 and 4.75: the cloud has done them.** The nightly refetches the schedule and pulls the box scores; the closing run syncs Yahoo right after the close (rosters, IL slots, the transaction log) and the pre-tip runs refetch PLAYERLIST. **Step 3 in particular must not run:** `generate_rosters.py --week N` rebuilds `config\ROSTERS.json` from week N's lineups, which drops every move made in Monday's window (it now refuses after the close; `--force` overrides).
4. **Steps 2, 5, 5.75, 6, 6.5, 7, 7.5, 8, 9**, in that order. Step 6 prints `Lines: week N+1's lines are Monday's closing line (...)`; Step 9 prints `calibration log: the issue printed week N+1's closing line (already logged)`.
5. `python scripts\state.py push` **before the 12:05 AM nightly** (12:05 AM Pacific, about 1:05 AM Phoenix), and not while it runs (a few minutes after midnight Pacific).
6. Send the issue, `python scripts\archive_issue.py --week N`, Step 10 (the recap), then `python scripts\state.py push`.
7. **Headshots, last:** `python scripts\headshots.py missing`. It lists every player the hub builds a card for with no photo: rostered by team, then the free agents the hub lists, then every other carded player (an Advice add, a moves-feed or trade-block name), and totals every card as the publish check does. Add any missing photos: save them in Nick's headshot folder, `C:\Users\1429524\Desktop\headshotnew`, each named for its player exactly as the list spells him (`Ayo Dosunmu.png`), then `python scripts\headshots.py add-folder "C:\Users\1429524\Desktop\headshotnew"` (or one at a time: `python scripts\headshots.py add <file> "<Player Name>"`), then `python scripts\state.py push`. Not during the 12:05 AM nightly.

```cmd
:: after the closing run (its run row says "Closing line priced")
python scripts\state.py pull
:: Steps 2, 5, 5.75, 6, 6.5, 7, 7.5, 8, 9 (not 0, 1, 3, 4, 4.75)
python scripts\state.py push            :: before the 12:05 AM nightly, not during it
:: send the issue, then:
python scripts\archive_issue.py --week N
:: Step 10 (recap), then:
python scripts\state.py push
:: last: headshots
python scripts\headshots.py missing
:: save any missing photos in the headshot folder, named for the player, then:
python scripts\headshots.py add-folder "C:\Users\1429524\Desktop\headshotnew"
python scripts\state.py push
```

**Fallback: the old Monday-morning build** (a week Nick needs it). Before the window closes, Step 6 prices its own line from the end of week N, as it always did: `python scripts\state.py pull`, Steps 0-9, and push as soon as the build is done (rule 3: the pre-tip runs start at the first tip - 45 minutes). The issue's lines are then the morning's, not the closing line; Part 1 of the prompts says so.

**A build after the new week's games have started (the Tuesday case, as on 11-24).** The same steps as the Monday-night build: the closing line still applies (Step 6 prints it, whatever day you run it). If the closing line is missing (refused, or not priced yet), Step 6 refuses; wait for it (the 12:05 AM nightly retries it), or run Step 6 with `--own-line` to price its own line from the end of week N. That line does not count the games played since Monday; the prompts say so, and the calibration log marks it published after the first tip, so the curve leaves it out.

### A missed week (the automatic newsletter, AN3)

**When:** an issue was never made on its own Monday, and it's now at least noon Pacific (1 PM Phoenix in winter) on the Tuesday after. Later issues wait for it: the drafter refuses week N+1 while week N isn't in the season log.

**The dispatch:** `newsletter-state` -> Actions -> **Newsletter** -> Run workflow -> **week** `N`, **missed_week** ticked, everything else blank. Run it in the daytime, not on a window Monday afternoon and not within an hour of the 4:30 PM or 1:05 AM Phoenix runs: the draft holds the queue for about 30-40 minutes. A scheduled firing never drafts a missed week.

**What you get:** the issue "Week N draft ready (missed week)", with the same commands as any draft (`approve`, `revise: ...`, `stop`). Approving publishes it, writes the recap and writes week N's season-log entry. Its date is its own Monday's.

**Its numbers are that Monday's, not today's.** The steps run in a copy of the folder whose logs, rosters, injury entries, tags, projections and title odds are set back to week N+1's window close, the same inputs the closing line used (`modules\missed_week.py`). The hub's live title odds don't change. The issue says whether its title odds match the closing run's.

**It refuses, with the reason in an issue, when:**

| It says | Do this |
|---|---|
| it isn't missed yet | wait: the automatic draft makes it after that window closes |
| it's the issue the window that just closed drafts | run it without `missed_week` |
| the window's own issue is being drafted | ask again after noon Pacific on Tuesday |
| week N+1's closing line isn't on file | wait for the nightly, or fix what its closing step names (rule 9b) |
| week N+1 has no closing line | build the issue by hand (Step 6 `--own-line`) |
| published already, built by hand, or drafted already | nothing is missed; use that issue's commands |
| its last automatic run stopped | fix what it named, then run it again with `retry` ticked too |
| an earlier issue isn't published | do the earliest missing week first |
| no season-log entry for an earlier week | run `season_log_weeks` for it, then ask again |

By hand instead: there is no desk command for this. A hand build days later reads today's files, so its season numbers, record book, injuries and title odds would include week N+1.

---

## Before You Start: Fill In This Week's Info

Before running anything, identify these values for the current week:

| Variable | Description | Example (Week 15) |
|----------|-------------|--------------------|
| `WEEK` | The fantasy week that just ended | `15` |
| `START_DATE` | Monday of that week (YYYY-MM-DD) | `2026-01-26` |
| `END_DATE` | Sunday of that week (YYYY-MM-DD) | `2026-02-01` |
| `NEXT_WEEK_START` | Monday of the upcoming week | `2026-02-02` |
| `NEXT_WEEK_END` | Sunday of the upcoming week | `2026-02-08` |

Look these up in `config\SCHEDULE.json` if unsure.

---

## Step 0a: Project Integrity Check (sanity check)

**Run this first, every week.** It catches silent file truncation, broken imports, config drift, and encoding corruption that any earlier Cowork/automated edit session might have introduced.

```cmd
python scripts\verify_project_integrity.py
```

**Also run it:**
- After every Cowork/automated edit session (most important — automated edits are the main way silent truncation happens)
- After running `scripts\start_new_season.py` (see `SEASON_RESET.md`)

**What it checks:**

1. Python syntax of every `.py` file in `modules\` and `scripts\`
2. File-size baseline — flags any `.py` / `.json` / `.md` file that shrank by more than 20% (possible truncation) or disappeared
3. Import chain — imports every module in `modules\` to catch missing references
4. `config\league_config.json` schema (required keys, manager counts, alias coverage)
5. ASCII compliance for all `.py` files
6. Golden master check on `output\stats_report_week22.json` (only with `--compare-golden`)

**Exit code 0** means all checks passed (warnings about pre-existing ASCII chars are OK). **Exit code 1** means at least one failure — investigate before continuing the weekly workflow.

If you make a deliberate structural change (add/remove modules, intentionally rewrite a large file), refresh the baseline:

```cmd
python scripts\verify_project_integrity.py --baseline
```

## Step 0b: The test suite

**Once per machine** (and after any `requirements.txt` change):

```cmd
python -m pip install -r requirements.txt
```

`-n` needs `pytest-xdist`, which that line installs along with everything
else; `python -m pip install pytest-xdist` on its own does just this. Without it
the commands below fail with `error: unrecognized arguments: -n` -- that is a
missing package, not a broken suite.

**Two tiers** (task 50, 11-16; `pytest.ini`, `tests/conftest.py`). About 3,100
tests; the time is in a few hundred real-state, simulation and git tests,
which are marked `slow`.

- **Nick, before a push (and here at Step 0b): the full suite.**

  ```cmd
  python -m pytest -q -p no:cacheprovider -n 4 -rfE
  ```

- **Builders: the related tests while working, and the fast tier at the end**
  (everything not marked slow, one command, in one tool call):

  ```cmd
  python -m pytest -m "not slow" -n 3 -q -p no:cacheprovider
  ```

  In the desktop VM (2 cores, a slow shared folder) prefix it with
  `PYTHONPYCACHEPREFIX=$HOME/.pycache` so pandas and numpy are not recompiled
  by every worker. A builder who needs the slow tests too runs them in pieces:
  `python scripts/run_test_chunks.py --chunk K --of N --out-dir _to_delete\<job>`,
  one chunk per call (`--fast` runs only the fast tier the same way).

- **The fast tier stays fast.** In a `-m "not slow"` run, a test that is not
  marked slow and takes over 8 s (setup + call) fails with its time; mark it
  `@pytest.mark.slow` or make it faster. `tests/test_tiers.py` pins the guard
  and keeps the heaviest tests on record in the slow tier.
- **xfail is a decision, not a pass.** STATUS item 17's open questions are
  marked `xfail(strict=True)` with the question as the reason: they show as
  `x`, and turn red if they start passing.

Exit code 0 with no failures is the bar. A failure is a stop, not a warning.

**You may skip it when the engine has not changed since its last full run.** Every engine update is preceded by a full-suite run in the builder's result doc, so: if `git log -1 --oneline` shows the same commit as the last time you ran it (or the commit whose result doc reported the full suite) and `git status` shows no modified `.py` file, skip. After any engine update you have not run it on, run it once.

---

## Step 0: Update NBA Schedule

The NBA schedule file can go stale due to postponements and rescheduling, which affects betting lines and title odds accuracy.

**Skip it when the cloud's nightly already refetched the schedule today.** The nightly run refetches it once a league day and every reader uses that copy (`modules\nba_schedule.schedule_path`). Look at last night's run: `newsletter-state` -> Actions -> Nightly -> the run step's `[schedule]` line. `refetch updated ...` or `refetch unchanged ...` means skip Step 0. `failed`, `refused`, or no nightly run since Sunday means run it.

```cmd
python scripts\fetch_nba_schedule.py
```

**What this does:** Downloads the full NBA schedule, trims it to ~120KB (date/home/away only), and writes it to whatever `league_config.season.nba_schedule_file` names -- currently `data\nba_schedule_2026-27.json`. Do not pass `--season` or `--output`: both now default from config, and a hand-typed filename is how this went wrong before. The command used to name `nba_schedule_2025-26.json`, which nothing reads, so running it refreshed the wrong file and left the live one frozen.

**What it checks (A3):**
- It stamps the file with `fetched_at` and the source. **In season, Step 6 refuses to run on a schedule more than 8 days old** (`--allow-stale-schedule` overrides, and the override is recorded in that week's point-in-time capture). Integrity warns too.
- It diffs against the file it replaces and prints games added / removed / moved, singling out any in the next 14 days -- those change this week's and next week's numbers. Every change set is appended to `data\nba_schedule_2026-27.changes.jsonl`.
- It refuses to write a schedule with more than 10% fewer games than the one it replaces -- the signature of a month page that failed to load. Re-run; `--force` only if the drop is real.

**Source note:** `cdn.nba.com` returns HTTP 403 to automated fetches, so the default `auto` source falls through to basketball-reference, which does honour `--season`.

**If the NBA API is down:** Manually download from `https://cdn.nba.com/static/json/staticData/scheduleLeagueV2.json`, then run:
```cmd
python scripts\fetch_nba_schedule.py --input raw_schedule.json
```

---

## Step 1: Pull Yahoo Data

Pull lineup and scoring data from the Yahoo Fantasy API for each day of the week.

```cmd
:: Replace dates with the actual dates for your week (Monday through Sunday)
for %d in (YYYY-MM-DD YYYY-MM-DD YYYY-MM-DD YYYY-MM-DD YYYY-MM-DD YYYY-MM-DD YYYY-MM-DD) do python scripts\update_fantasy_logs.py --date %d
```

**Example for Week 15:**
```cmd
for %d in (2026-01-26 2026-01-27 2026-01-28 2026-01-29 2026-01-30 2026-01-31 2026-02-01) do python scripts\update_fantasy_logs.py --date %d
```

**What each run does:**
- Connects to Yahoo Fantasy API via OAuth
- Pulls each team's roster for that date (who was on each lineup slot)
- Pulls each player's fantasy points for that date
- Appends rows to `data\LINEUPS.xlsx` and `data\PLAYERLOG.xlsx`
- Deduplicates by (season_year, date, manager, player_name)

**Verify:**
```cmd
python -c "import pandas as pd; pl=pd.read_excel('data\\PLAYERLOG.xlsx'); wk=pl[(pl['week']==WEEK) & (pl['started']==True)]; print(f'Week WEEK rows: {len(wk)}'); [print(f'  {m}: {len(wk[wk[\"manager\"]==m])} games, {wk[wk[\"manager\"]==m][\"fantasy_points\"].sum():.1f} FP') for m in ['Nick','Hayden','Benton','Garrett']]"
```
*(Replace `WEEK` with the actual week number. The `started==True` filter excludes bench/IL players whose NBA teams played but whose points don't count toward the Yahoo matchup score.)*

---

## Step 2: Update League History

Adds the week's stats to the cumulative `data\LEAGUEHISTORY.xlsx`.

```cmd
python scripts\update_leaguehistory.py --week WEEK
```

**What it computes per manager:** Total FP, scheduled games, healthy starter games, games lost to injury, games left on bench.

---

## Step 3: Generate Rosters File

Creates a baseline `config\ROSTERS.json` from the week's LINEUPS data.

```cmd
python scripts\generate_rosters.py --week WEEK --show-diff
```

**What it does:**
- Reads LINEUPS.xlsx, finds all unique players per manager for the given week
- Writes to `config\ROSTERS.json`
- `--show-diff` shows changes from the previous week's rosters

**Why this matters:** ROSTERS.json is the source of truth for all roster-dependent analysis (Slump Watch, Hot Streaks, Betting Lines, Title Odds, etc.).

**Note:** If a player was traded mid-week, both the pre-trade and post-trade rosters may appear, inflating player counts. Step 4 fixes this.

**After week N+1's Monday window has closed it refuses (5g):** rebuilding from week N's lineups would drop every move made in the window. The cloud keeps `ROSTERS.json` current then (the closing run syncs it right after the close, and the nightly every night), so skip this step on the Monday-night build. `--force` rebuilds anyway, with a warning.

---

## Step 4: Sync Waiver Transactions

Updates ROSTERS.json with waiver/trade moves and creates the waivers file for the newsletter.

**Before it, on a Monday with chat claims:** apply the claims in Yahoo first, then have the reviewing session write their `claim_week` rulings (`config\TRANSACTION_RULINGS.json`), then sync. A claim synced without its ruling counts in the wrong week's budget. **Moves made in Yahoo after this sync** (until the window closes, about 6:55 PM Pacific [7:55 PM Phoenix]) are picked up by the cloud's next nightly run; if they change the newsletter, see "A late Yahoo move after Step 6" below.

```cmd
:: Dry run first -> see what it finds without changing anything
python scripts\sync_transactions.py --week WEEK

:: Apply if everything looks right
python scripts\sync_transactions.py --week WEEK --apply
```

**What it does (two parts):**
1. **Waivers file:** Finds all Yahoo transactions during the week, writes adds to `data\waivers_weekN.txt`
2. **ROSTERS.json:** Applies ALL transactions since the week's start (including post-week moves like Monday morning pickups)

**After running, verify ROSTERS.json:**

```cmd
python scripts\check_rosters.py
```

This is a gate. Exit 1 means do not continue. It checks the three things
that used to be a manual eyeball and were therefore never actually checked:

- **No player on two rosters.** A mid-week trade or claim puts a player in
  both managers' lineups, so `generate_rosters` lists him twice and
  `sync_transactions` is supposed to resolve it. When it does not, every
  simulator projects his points for both teams. Matching ignores accents,
  so a duplicate is caught whichever spelling each side uses.
- **No empty-slot placeholders.** `(Empty)` is what LINEUPS records for an
  open roster spot, not a player.
- **Roster sizes.** One off is a warning (a drop before an add); more is a
  failure.

It also warns about rostered players missing from PLAYERLIST, since those
project 0.0 FPPG -- usually a fresh waiver pickup, occasionally a real
problem. At this point PLAYERLIST is still last week's; Step 4.75 refreshes
it and its check is the authoritative coverage test.

**Known edge case (fixed Feb 2026):** Same-day add-then-drop was processed in reverse order. The fix sorts transactions by Unix timestamp instead of date. If you see this bug, make sure you're using the updated `sync_transactions.py`.

---

## Step 4.75: Update PLAYERLIST

**Runs after the roster gate (Step 4.5), not before it.** The check's roster
coverage is only as current as `config\ROSTERS.json`, which Steps 3-4 rebuild.
Until 10-27 this was Step 2.5, so it was judged against *last week's* rosters on
any week with waiver activity: on 10-26 it failed on Jalen Williams, whom Garrett
had dropped that morning, and missed Cameron Boozer, whom Benton had picked up at
0.0 FPPG. The check now fails if ROSTERS.json was synced in an earlier fantasy
week than the fetch, so the order cannot slip back quietly. Dependency order:
0 -> 1 -> 2 -> 3 -> 4 -> 4.5 -> **4.75** -> 5.

PLAYERLIST holds rest-of-season projections for the top ~175 fantasy players.
Every simulator runs on the `projectedFPPG` column, so this file being right
matters more than almost anything else in the workflow.

```
python scripts/fetch_playerlist.py --execute
python scripts/check_playerlist.py --snapshot
```

That is the whole step. About twenty seconds.

**After the first tip on a Monday this is still safe** (H51, 11-17): the closing
line reads the cloud's pre-tip copy (`config\snapshots\pretip\`), not this file,
when this fetch is after the tip. See rule 3b at the top.

### What the fetch does

Yahoo's Fantasy API does not expose projections -- `stats;type=projected_season`
and friends all return HTTP 400. But the **website** renders them server-side in
a URL-parameterised table, and our league is publicly visible, so the page needs
no login at all:

```
/nba/16778/players?status=...&stat1=S_PSR&sort=PTS&count=<n>
```

`stat1=S_PSR` is the "Remaining Games (proj)" view -- the same one the manual
procedure used. Two passes:

- `status=T` ("All Taken Players") -> every rostered player, regardless of rank.
  This is what guarantees a season-long injury who has dropped out of the top
  175 still makes the file. It used to be a rule someone had to remember.
- `status=ALL` -> the free-agent pool for waiver and rumour-mill content.

**Columns are located by their header labels, not by position.** The fetch
reads the table's `<th>` row, finds `GP*` and `Fan Pts`, and uses those indices
for every player row. Yahoo can move those columns, or add and remove columns
to their left, and the numbers still land in the right fields. If neither label
is found, the fetch **refuses and leaves PLAYERLIST untouched** rather than
guessing -- a wrong PLAYERLIST is worse than no PLAYERLIST, because the
simulators will happily run on it. That refusal is your signal to use the
manual procedure below for the week and update `GP_LABELS` / `FP_LABELS` in the
script.

Everything else in a row comes from structure or content rather than column
order: the player id and name from the `/nba/players/<id>/` link, team and
positions from the `DEN - C` text pattern, and the owning team by matching a
known team name.

`projectedFPPG` is **derived** (`total FP / GP`), never parsed. Ages come from
`config/PLAYER_AGES.json`, keyed by Yahoo player id so a spelling change cannot
orphan an entry, and seeded automatically from archived spreadsheets and
basketball-reference. Expect a handful of genuine rookies each season to need a
one-time lookup; the script names them.

### What the check does

It is the gate. Do not generate a newsletter if it fails.

| Check | Why |
|---|---|
| every rostered player present | a missing one projects 0.0 FPPG everywhere |
| `total / GP` equals `projectedFPPG` | arithmetic error |
| no implausible FPPG | a shifted column produces them |
| **no more than 25% of players gained games remaining** | a refresh moves a few up as injury outlooks improve (6 of 168 on 10-13); stats shifted against names move about half up. Individual gainers are listed, not failed. GP must also be 0-82 |
| FPPG moves > 40% week over week | warned, not blocked -- projections do move |
| fetched within 8 days (the stamp `fetch_playerlist` writes) | catches "I forgot to regenerate it". Without a valid stamp, a file identical to an earlier day's snapshot fails |
| ages present | PLAYERLIST ages are display-only now; keepability v3 takes ages from basketball-reference (`data/historical/BBREF_AGES.json`) and RAISES naming any player it has no age for |

`--snapshot` saves the file as next week's baseline, which is what the
week-over-week comparisons read. Save it only on a clean run.

**Do not skip it.** The snapshots are also the only record of what Yahoo
projected that week. No PLAYERLIST was saved before 2026-27, which is why no
published betting line from an earlier season can be backtested against what
the engine actually knew. In season, `verify_project_integrity` warns when the
newest snapshot is more than 8 days old.

### Names

Yahoo writes `Jokić`, `Dončić`, `Şengün`, `Dëmin`, `Nurkić`. The engine
normalises names on load (NFKD -> ASCII -> lowercase -> strip punctuation) and
joins on that, so the accented form and the plain form are the same player
everywhere. Do not "fix" the accents on the way in.

### Columns

| Column | Source |
|--------|--------|
| `player_name` | Yahoo, as written (accents kept) |
| `player_nba_team` | Yahoo |
| `player_position(s)` | Yahoo, e.g. "PG,SG" -- excludes Util/IL |
| `player_total_proj_FP` | Yahoo |
| `player_proj_GP` | Yahoo |
| `projectedFPPG` | derived: total FP / GP |
| `age` | `config/PLAYER_AGES.json` |

---

### Fallback: the manual procedure

**This is not dead code -- keep it.** The fetch parses HTML from a site we do
not control. If Yahoo reshuffles that table, or the league is ever made private,
the symptom is a run that finds no player rows. `check_playerlist.py` will also
fail, which is how you find out.

1. Yahoo Fantasy -> Players -> sort by "Proj FP (ROS)"
2. Copy the top ~125 players (it will include a lot of junk)
3. Paste the raw text into Claude: *"Here's this week's raw Yahoo projections
   data. Please parse it and generate an updated PLAYERLIST."*

Claude extracts name, NBA team, positions, projected GP and projected total FP;
carries ages forward from the previous file; adds any rostered player missing
from the top ~125 using placeholder projections; and writes the seven columns
above. Then run `check_playerlist.py` -- the gate is the same either way.

### What the refetch does and does not change

PLAYERLIST does two jobs, and only one of them survives the season starting:

| column | job | where the engine reads it |
|---|---|---|
| `projectedFPPG`, `player_total_proj_FP` | scoring | **live, this file** -- they refresh correctly |
| `player_proj_GP` | the injury hazard's durability prior | **a pre-season snapshot**, named in `league_config.json` `durability_prior.snapshot` |

The GP column changes meaning once the season starts: before week 1 it is
projected games out of 82 with a durability haircut on everyone (sd ~4.9, 31%
of players within one game of the median); after it, it is games out of those
**remaining**, marked down only for a player Yahoo already knows is hurt (sd
2.74, 96% within one game). Measured 2026-10-22.

So the hazard freezes its durability to a pre-season file. **Refetching is
safe** -- it updates scoring and leaves durability alone -- and
`check_playerlist.py` reports which shape the file has, confirms the configured
prior is a different, pre-season file, and fails if it is not. The report
metadata and the point-in-time capture record which snapshot was used.

### Projection overrides (`config/PROJECTION_OVERRIDES.json`)

When Yahoo's rest-of-season row is wrong **upstream** -- on 10-26 it gave two
healthy rostered rookies, Cameron Boozer and Darius Acuff Jr., 0 GP and 0.00 FP,
and every simulation valued them at zero -- do **not** edit `PLAYERLIST.xlsx`:
the next `--execute` rewrites it and the patch vanishes silently. Add an entry
to `config/PROJECTION_OVERRIDES.json` instead (Yahoo id, the fields set, the
Yahoo values it replaces, a reason, a source, and a `review_by` date).

- `fetch_playerlist` applies it after parsing and before writing, and records
  what Yahoo actually said in the file's fetch stamp.
- `check_playerlist` lists every live override and **fails** when one is past
  its `review_by`, or when Yahoo's row no longer matches what the entry was
  written against (upstream may be fixed -- review it, don't let it mask a real
  number).
- A good source for the replacement FPPG is Yahoo's next-7-days view
  (`stat1=S_PS7`), which stayed populated when the rest-of-season row broke.

---

## Step 5: Update INJURY_OVERRIDES.json (MANUAL)

After the roster sync (Step 4, which also writes `data\IL_SLOTS.json`) and the
PLAYERLIST update (Step 4.75), before the build (Step 6). **The file describes
injuries, not rosters** (10-28): every player with a timeline longer than the
three games a Yahoo tag models goes in, rostered or not.

**First, the review lists** (read-only; fetches this week's tags, free agents
included):

```cmd
python scripts\overrides.py check
```

1. Tagged `O` or `OFS` with no override, rostered first, by projected FPPG.
2. In an IL slot with no override.
3. Entries whose return date has passed -- remove them.
4. Entries whose name matches no NBA player -- fix the spelling.

**Exit 1 only on lists 3 and 4.** Lists 1 and 2 are for you to judge: a short
`O` is what the tag chain is for, and a healthy or short-term player in an IL
slot is normal. Anyone on list 1 or 2 who will miss more than three games
needs an entry.

**Then add or change entries with the helper**, which works out `out_weeks`,
`return_week`, `return_games` and `total_week_games` from his NBA team's
schedule and the fantasy weeks (week 7 and week 17 are 14 days), stores
`nba_team`, shows you the entry and asks before writing:

```cmd
python scripts\overrides.py add "Tyrese Haliburton" --out 2026-10-27 --back 2026-11-17 --notes "hamstring"
python scripts\overrides.py add "Some Player" --out 2026-11-04 --season --notes "ACL"
```

`--season` is out for the rest of the season: out through the last fantasy
week, no return. `--replace` overwrites an existing entry; `--team` is needed
only when it cannot find his NBA team. It reads a cached list of NBA names
(`data\NBA_PLAYER_REFERENCE.json`); refresh it with
`python scripts\overrides.py refresh-reference` when a rookie is missing.
Editing the file by hand still works; `verify_project_integrity` checks every
entry's shape against the schedules either way.

**The other way: a "plays" entry (IA1, 11-28).** When Yahoo's tag is stale and
you're sure he plays (Kyrie, O after one missed game), turn the tag off from a
date. From the phone: `Injury: Kyrie Irving plays from 11/30` (remove it with
`Injury remove: Kyrie Irving plays`); from the desk:

```cmd
python scripts\overrides.py plays "Kyrie Irving" --from 2026-11-30
python scripts\overrides.py remove-plays "Kyrie Irving"
```

From that date his Q/D/O tag does not apply (the baseline rate only), and the
hub shows "Commissioner's call: plays from Mon 11-30" to the league. It never
overrules the NBA report's Out or OFS, and it expires on its own: when Yahoo's
tag changes, when the NBA report lists him Out on or after its date, or 7 days after its date
(`absence_plays_entry.expires_after_days`); the nightly drops it and says so.
It refuses a player with no Q/D/O tag, an OFS player, a past date, and a date
his injury entry keeps him out. The NBA report itself decides every game it
covers both ways (available, Q, D, Out) without any entry.

**Rest patterns: a "rest" entry (IA2, 11-29).** When a player sits a pattern of
games on purpose (Kyrie, about one game of each back-to-back), say so; the
engine never decides it from the data. From the phone: `Rest: Kyrie Irving b2b`
(he sits every back-to-back's second night) or `Rest: Kyrie Irving 1 in 4` (a
maintenance day: each game he sits with probability 1 in 4), optionally with
` review 12/31`; remove it with `Rest remove: Kyrie Irving`. From the desk:

```cmd
python scripts\overrides.py rest "Kyrie Irving" --b2b --review 2026-12-31
python scripts\overrides.py rest "Kyrie Irving" --one-in 4
python scripts\overrides.py remove-rest "Kyrie Irving"
```

It decides only a game nothing else does (an injury entry, the NBA report and
Yahoo's Q/D/O come first), and the hub shows "Commissioner's call: rests on
back-to-backs (review 12-31)" and marks those nights REST in Team > Schedule.
With no review date it is due 21 days after it is set
(`absence_rest_entry.review_after_days`); on that date it keeps applying and
an issue asks you to keep (enter it again with a new date), change or remove
it. The nightly also opens an issue when a rostered player with no entry sits
2 of his last 4 back-to-back second nights (`absence_rest_entry.flag`), with
the exact entry to accept it; nothing changes until you enter one.

**Not a pattern: `Rest: <player> no entry` (HF1, 12-03).** Answers a rest flag
with no rest entry: the flag (and its issue) goes away and stays away until he
sits another back-to-back second night, after playing the first, on or after
that day. It changes no price (the refresh is facts only). From the desk:
`python scripts\overrides.py no-entry "Rudy Gobert"`. A rest entry for him
later replaces it.

**The flags on the hub (HF1).** Pick "I'm Nick": an amber line at the top of
Home counts the open flags (a passed return date, a rest pattern, a rest entry
to review). Tap it for each flag's entries, each with a Copy button, and "New
issue in newsletter-state" (paste the entry as the title). An answered flag
leaves the line at the next hub build (the entry's own refresh), not the next
night.

**Then set `"last_updated": "YYYY-MM-DD"` to today**, even if nothing changed.
It is the review stamp: an empty `players` list can be correct, an empty
`last_updated` means nobody looked. This file is the engine's only
block-absence input. `verify_project_integrity` enforces it:

| When | Empty `last_updated` | Stale `last_updated` |
|---|---|---|
| 14 days before Week 1 | warning, with the due date | - |
| **Due: 2 days before Week 1** (Sun Oct 18, 2026) | | |
| From Week 1 on | **FAILURE** | warning if > 8 days old; FAILURE if it predates the season |

### Priority: a long absence showing as `Q`

Yahoo's 2026-27 injury designations are **P, Q, D, O, OFS** (`GTD`, `DTD`,
`INJ`, `IL` and `IL+` are retired and now raise). Only `OFS` says anything
about a timeline: `Q`, `D` and `O` cost a block of at most **three** of the
player's team games, so a player a week into a six-week injury still shows
`O`, or even `D`, and the engine expects him back almost immediately.

Measured against the live API on 2026-10-22, free agents that appear in
`PLAYERLIST`, by Yahoo's projected remaining GP:

| tag | players | mean GP | range |
|---|---|---|---|
| HEALTHY | 100 | 69.6 | 59-82 |
| `Q` | 9 | **69.1** | 65-75 |
| `O` | 5 | 64.2 | 55-78 |

Yahoo's GP partly absorbs an `O` absence -- about five games, which the
baseline hazard then charges -- but **a `Q` tag moves it by nothing**. So for a
questionable player the chain's three games are the entire absence signal in
the system, and **a long absence showing as `Q` is invisible to the engine
without an entry in this file.**

So, in order:

1. **Players tagged `Q`, `D` or `O` whose absence will run beyond three games**
   -- they need an `out_weeks` entry; nothing else in the engine knows.
2. **Anyone the build named as `TAG NOTED: <player> (SUSP|NA)`.** Those are not
   injury designations and get no absence rule. Their games are carried by
   Yahoo's projected GP, which may not have caught up -- judge whether an
   entry is warranted.
3. **A player tagged `OFS`** needs no entry: it zeroes his remaining projected
   games and he misses the rest of the season.
   - A `return_week` on an `OFS` player is a contradiction between the two
     inputs, and the build refuses rather than guess which is right.
   - **If Yahoo is the stale one** -- he is cleared to play and the tag has not
     caught up -- pass `--allow-season-out-conflict`. The override wins, the
     tag is dropped for that run, and the conflict is recorded in the report
     metadata and the point-in-time capture. Do not delete the return from
     this file to get the build to run: this file is the better-informed
     input, which is the whole premise of the precedence chain.
   - If the season really is over for him, clear the return instead.

### What to check:

1. **Players whose `out_weeks` end this week** -> Are they returning next week or still out?
   - If returning fully: remove the player from the file entirely
   - If returning partially: add return fields (see below)
   - If still out: extend `out_weeks`

2. **New injuries** -> Any players hurt during the week? Add new entries.

3. **Return fields** -> For confirmed partial returns next week:
```json
{
  "player_name": "Devin Booker",
  "out_weeks": [14, 15],
  "notes": "Ankle injury - out ~2 weeks starting week 14",
  "return_week": 16,
  "return_games": 1,
  "total_week_games": 3,
  "return_notes": "Possibly returning from ankle injury on 2/7"
}
```

### Optional: Create weeklycontextinput_weekN.json

If there are trades or notable storylines the stats report won't capture, create `data\weeklycontextinput_weekN.json`:

```json
{
  "week": 15,
  "trades": [
    {
      "manager_a": "Hayden",
      "sends_a": ["Michael Porter Jr.", "2027 2nd round pick"],
      "manager_b": "Benton",
      "sends_b": ["Lauri Markkanen", "2026 5th round pick", "2027 5th round pick"]
    }
  ],
  "notes": "Hayden stuck at 99 career wins for 3rd straight week"
}
```

**Why trades go here:** `sync_transactions.py` can detect player-for-player swaps but cannot detect draft pick compensation. Putting trades in this structured format ensures the formatter can enrich each traded player with projections from PLAYERLIST.xlsx and generate trade grade instructions for the LLM.

**Notes:** Can be a string or array of strings. For non-trade storylines only -> trade details belong in the `trades` array.

### Record the trade in TRADES.json (if trades occurred)

**Never edit `config\TRADES.json` by hand** (TR2, 12-21: a hand-written row in the old shape makes the hub's History > Trades and every Team page raise). A trade is recorded once, by one writer (`modules\trade_record.py`), which writes the row in both shapes and moves the picks:

- **The bot approved it at the window** (`approve_trades` "on"): it recorded it already. Nothing to do.
- **You approved it in Yahoo by hand:** record it straight away, before any newsletter step:

```cmd
python scripts\state.py pull
python scripts\ledger.py list
python scripts\ledger.py record-trade <the trade's entry number>
python scripts\state.py push
```

`record-trade --dry-run` shows the pick moves first. The weekly context file's `trades` above still feeds the newsletter's trade write-up; `format_stats_report.py` no longer copies them into `TRADES.json` (it prints a warning naming any trade that has no record yet).

This file is loaded by `format_stats_report.py` and automatically injected into the stats report markdown as **SEASON TRADE LOG** and **DRAFT PICK OWNERSHIP** blocks. These prevent the LLM from:
- Inventing trade history ("the first trade since the early-season blockbusters" when there was one last week)
- Suggesting managers trade picks they no longer own
- Claiming managers are "competing for the #1 pick" when one manager owns both 1st rounders

**Only non-default ownership is tracked** -- if a pick hasn't been traded, it's assumed to belong to its original manager. The file uses `{round}_{originalOwner}` keys (e.g., `"1_Garrett": "Hayden"` means Hayden now owns Garrett's 1st rounder).

---

## Step 5.75: Refresh All-Time Records (Record Book)

Recomputes all-time top-10 leaderboards for the Record Book from historical + current-season data.

```cmd
python scripts\backfill_player_records.py
```

**What it does:**
- Combines `data\historical\HISTORICAL_PLAYERLOG.json` with the current `data\PLAYERLOG.xlsx` into one unified game list
- Combines `data\historical\all_matchups.json` with current-season matchup results from `config\RECORDS.json`
- Recomputes ALL top-10 leaderboards across 5 categories (~50 tables): Team Records, Player Records, Rookie Records, Draft & Trades, Manager Records
- Updates career totals, franchise player badges, head-to-head records, manager milestones
- Writes results to `config\RECORDS.json["all_time"]`

**Why it's in the weekly workflow:** While `generate_stats_report.py` does runtime patching for ~12 matchup-derived tables (weekly scores, blowouts, streaks, manager seasons by Total FP and FP/week), the remaining ~35 tables (player single-game records, duo records, daily team records, outperformance, consistency, rookie records, draft/trade records, manager season FP/game, injury games, etc.) only update when this script runs. Running it weekly ensures the entire Record Book is accurate.

**Runtime:** A few seconds. Safe to re-run — deduplication and sanity caps prevent data corruption.

---

## Step 6: Generate the Stats Report

The main analysis engine -> runs all modules and produces the JSON that feeds the newsletter.

```cmd
python scripts\generate_stats_report.py --week WEEK
```

**For faster generation (skips Monte Carlo sims -> NOT recommended for final newsletter):**
```cmd
python scripts\generate_stats_report.py --week WEEK --fast
```

**For maximum accuracy:**
```cmd
python scripts\generate_stats_report.py --week WEEK
```

**What it does:**
1. Loads all data (PLAYERLOG, LINEUPS, PLAYERLIST, ROSTERS, SCHEDULE, RECORDS, INJURY_OVERRIDES, NBA schedule)
2. Loads `data\waivers_weekN.txt` for waiver context
3. Fetches live injury statuses from Yahoo API (auto-enabled if `oauth2.json` exists)
3b. Fetches the season performers (the season tables; since 4d the report keeps them and the issue no longer prints them) **as of the end of the report week**, whatever day you run it: points are the sum of Yahoo's daily lines through week_end; games, minutes and NBA team per game come from every rostered player's basketball-reference game log (~3.5 minutes at its rate limit, fetched fresh every run). **It refuses** when the section is incomplete -- a rostered player without a Yahoo or basketball-reference match, a failed fetch, or a day the two sources disagree a player played -- unless `--allow-incomplete-season-performers` (recorded in the report metadata and the capture; the page then says the tables are incomplete)
4. Builds complete stats report: matchup summaries, report cards, standings, streaks, scoring trends, title odds (Monte Carlo), betting lines, Player of the Week, What-If analysis, power rankings, rumor mill, fun facts, season performers
5. Saves to `output\stats_report_weekN.json`
6. Updates `config\RECORDS.json` with new standings, streaks, and records
7. **Freezes its inputs** to `config\snapshots\point_in_time\report_weekNN\`:
   PLAYERLIST, INJURY_OVERRIDES, the live injury statuses it fetched, ROSTERS,
   SCHEDULE and the NBA schedule, plus a manifest. Report N's betting lines
   cover week N+1, so `report_week03` is what the engine knew when it priced
   week 4. A re-run replaces it; `--fast`, `--repro` and `--dry-run` never
   write one. **The last run before you publish must be a full run**, or that
   week's record is lost -- integrity fails on a latest report with no capture.
8. **Produces the calibration records -- does not log them.** Each betting line
   it prices goes into the report as `metadata.published_lines`, with its
   `line_key`, and the report is marked `publishable` (a `--dry-run`, `--repro`
   or `--fast` run is not). **Step 9 is what publishes them** to
   `data\calibration\published_lines.json`. So rerun this step as often as
   drafting needs: a line nobody saw never enters the record. It still settles
   last week's published lines against RECORDS.json and prints the curve.

9. **Where week N+1's lines come from (5g, Nick 11-25).** After week N+1's Monday window has closed, the report's lines (spread, moneyline, over/under, win chances, projected scores) are **Monday's closing line**, `output\closing_line_weekN+1.json`; the rest of each matchup preview (positions, starts, health, key players) is the report's own, from today's rosters and tags, and the title odds are its own season pass, "after week N". The report's `metadata.lines` says which part came from where. Nothing new goes to the calibration log (the closing line is already there). **With no closing line on file it refuses**, naming the file: wait for the closing run and pull, or run with `--own-line` to price its own line (the fallback; the calibration log marks it published after the first tip). Before the close it prices its own line, as before.
10. **Counts the move ledger** (5g): a group-chat claim uses its add the moment it is posted and reserves the player, so the ADD BUDGET table counts it ("Dyson Daniels (chat claim, joins 11-30)") and no free-agent list names him; a chat drop puts the player back in the pool. Same count as the hub's.

**Runtime:** ~30-60 seconds with sims, ~5-10 seconds with `--fast`

**Rerunning it for the same week is safe by itself** (since 11-10). The week's first run saves `config\snapshots\RECENT_CONTENT_pre_weekN.json`; a rerun reads freshness from that snapshot and says so (`Rerun of week N: reading freshness from the pre-week snapshot ...`), so the week's own fun facts are not treated as repeats. Do not copy the snapshot over `config\RECENT_CONTENT.json` any more.

**Useful flags:**
| Flag | What it does |
|------|-------------|
| `--fast` | Skip all Monte Carlo simulations |
| `--fetch-injuries` | Force Yahoo injury fetch (auto-enabled if oauth exists) |
| `--no-fetch-injuries` | Skip Yahoo injury fetch |
| `--title-sims N` | Simulations for title, playoff and Cup odds (default: `simulations.season_sims` in league_config, 50000) |
| `--betting-sims N` | Set number of betting line simulations (default: 5000) |
| `--dry-run` | Don't save any files (its report is never logged at Step 9) |
| `--no-save-records` | Don't update RECORDS.json |
| `--no-freshness` | Disable content repetition tracking |
| `--allow-stale-schedule` | Run on an NBA schedule older than 8 days in season (recorded in the capture) |
| `--allow-no-injury-statuses` | Run with no Yahoo injury tags: a failed or skipped fetch would otherwise refuse, because every line and odds figure would be priced with nobody hurt (recorded in the capture) |
| `--allow-incomplete-season-performers` | Run with an incomplete or failed season-performers section (recorded in the report metadata and the capture; Stats Corner says the tables are incomplete) |
| `--own-line` | After week N+1's window has closed: price this report's own line instead of printing the closing line (the fallback when the closing line is missing; marked in the calibration log). No effect before the close |
| `--allow-season-out-conflict` | Run with a player tagged `OFS` whom this file returns: the **override wins** and the tag is dropped for the run (recorded in the capture) |

---

### Step 6 -- C2/C3 (trade finder and waiver plans)

**OFF since 2026-11-02** (`season.legacy_advice: "off"`, Nick 11-01): the build does not run C2/C3 at all, and Section 10 prints one line, "The advice returns with the new engine.", until advice v2 ships (`claude/ADVICE_V2_DESIGN.md`). The rest of this step describes the switch set to `"on"`.

Runs inside Step 6 on every full run (skipped by `--fast`, which Section 10 then says). Adds about 2.5 minutes.

- **Publishes** into Section 10 only from `season.advice_publish_from_week` (week 3 in 2026-27) **and** only if the premise check recorded CLEAR for this season. Run it once after the draft:
  ```cmd
  python scripts\validate_marginal_value.py
  ```
  It writes `config\snapshots\MV_PREMISE_CHECK.json`. **MARGINAL means talk, not ship** -- there is deliberately no flag to override it.
- **Otherwise** it runs as a preview: `output\advice_preview_weekN.html`, not part of the newsletter. **Weeks 1 and 2: open it and read it.** Ship in week 3 only if both previews read clean.
- If it fails, Step 6 carries on and Section 10 says it did not run and why. It never falls back to the old trade ideas after launch.

## Step 6.5: Format Stats Report for Newsletter

(Also ranks this week's angles -- what the newsletter should lead with --
into an ANGLES block near the top of the .md, and saves
`output\angles_weekN.json` for next week's recency tiebreak. If it fails,
the block says so and the report still builds.)


Converts the JSON stats report into newsletter-ready markdown, eliminating the need for Claude to do data extraction.

```cmd
python scripts\format_stats_report.py --week WEEK
```

**What it does:**
- Reads `output\stats_report_weekN.json` (primary data source)
- Loads 5 additional data sources for enrichment:
  - Previous week's JSON -> upset detection (betting predictions), report card grade deltas, title odds movement
  - `data\PLAYERLIST.xlsx` -> player projections for key matchup selection and trade enrichment
  - `config\POTW_HISTORY.json` -> multi-season POTW award history (auto-saved each run)
  - `config\INJURY_OVERRIDES.json` -> injury timelines (weeks missed, first week out)
  - `data\weeklycontextinput_weekN.json` -> structured trade details (optional)
- Cross-references all data and outputs `output\stats_report_weekN.md` with all data pre-assembled by newsletter section

**Why this matters:** Previously, Claude had to extract and cross-reference data from 15+ JSON sections before writing. This step does that mechanically, so Claude can focus purely on writing engaging prose.

**Output:** ~650 lines of organized data, ready for drafting.

**Key section features:**
- Section 0: Upset flags when betting underdogs win
- Sections 2/7: Previous week comparisons (grades, title odds deltas)
- Section 3: 2-key-player rotation with injury filtering + Current Team Health
- Section 4: POTW career history and season leaderboard
- Section 9: Injury timelines + structured trade blocks with grade instructions
- **FIGURES (NL1):** near the top, the figures the page will draw this week (Step 6 scores the library and picks the unusual ones: `config\league_config.json` `newsletter.figures`), each with its section, matchup, one-line finding and caption, and the line `PULL QUOTE: allowed this week` or `not allowed: issue N-1 had one`. A `FIGURE DATA PROBLEM` line (Step 6 prints it too) means a figure's data didn't add up to the report (it is not drawn): tell the reviewer.

---

## A late Yahoo move after Step 6

A move made in Yahoo after your Step 6 (until the window closes, about 6:55 PM Pacific [7:55 PM Phoenix]) that changes the newsletter (a roster, a trade, an IL slot):

```cmd
python scripts\sync_transactions.py --week N --apply
python scripts\check_rosters.py
python scripts\generate_stats_report.py --week N
python scripts\format_stats_report.py --week N
python scripts\prepare_prompts.py --week N
```

That is Steps 4, 4.5, 6, 6.5 and Step 7's `prepare_prompts`. No snapshot copy (Step 6 handles a rerun itself).

- **Re-open `output\prompts_weekN.md` after the rerun** and paste from the new file. On 11-09 Part 3 was pasted from the stale prompts file and listed the old rosters.
- In the drafting chat, upload the new `stats_report_weekN.md` and **rewrite only the sections the report change touches** (usually Sections 3, 4 and 9's rosters); keep the rest.

---

## Step 7: Draft the Newsletter (with Claude)

```cmd
python scripts\prepare_prompts.py --week N
```

**Each prompt's first line is: "Use only the files uploaded to this chat. Do not open any other file in my folder, and never `config/LEAGUE_LORE.json`."** A chat with folder access opened the lore file on 11-09; the line is in the template and `prepare_prompts` refuses without it. Never give a drafting chat your folder, and never upload `config\LEAGUE_LORE.json`.

Then open `output\prompts_weekN.md` and follow it top to bottom: it lists the files to upload with Part 1, by path (each checked to exist), then Parts 1, 2 and 3, filled and ready to paste into a **separate Claude chat**. Run it after Step 6.5, between `state.py pull` and `push` like any manual run. It fills the week, dates and season (`config\SCHEDULE.json`, the config), the league line ("now in its twelfth season", from `league_season_number`), the manager table (the config's managers and team names; star players = each manager's top three in the report's keeper watch by keep chance), the KEY STORYLINES (the report's ANGLES block, verbatim), the trade block (week N's trades from the move ledger and Yahoo's transaction log, picks from `data\weeklycontextinput_weekN.json`; deleted when there are none), Section 9's search dates, and the rosters with IL-slot players marked. **It refuses rather than guess:** a missing or other week's report, a report not formatted from its JSON (rerun Step 6.5), an ANGLES block that did not run, last week's IL file (`state.py pull`), a ledger trade and a Yahoo trade that disagree, a midweek Yahoo trade, a missing upload. Fix what it names and rerun. `output\prompts_weekN.md` holds names: it is league state (`config\STATE_MANIFEST.json`), never committed.

### By hand (the fallback, if the script refuses and the fix can't wait)

The prompts live in `templates\NEWSLETTER_PROMPTS.md` -- open that file and follow its instructions; its `BY HAND ONLY` part has the checklist below.

#### Pre-Flight (before opening the drafting chat)

Open `output\stats_report_weekN.md` and `config\LAST_WEEK_RECAP.md` to pull:
1. Week number, dates, and season
2. The key storylines: the report's ANGLES block, verbatim (matchup results, upsets, streaks, title odds, POTW, milestones are what it ranks)
3. Whether fantasy trades happened (`python scripts\ledger.py list`; does `data\weeklycontextinput_weekN.json` exist?)
4. Current rosters from `config\ROSTERS.json`, IL-slot players (`data\IL_SLOTS.json`) marked (IL) (needed for Part 3)
5. The manager table: the config's managers and team names, each manager's top three in the report's keeper watch

Fill in the `[FILL IN: ...]` placeholders in the prompts and resolve the `[IF ...]` blocks.

### Upload these files with Part 1:
1. `output\stats_report_weekN.md` (single source of truth for all numbers)
2. `templates\newsletter_template.md` (structure, formatting, extraction schemas)
3. `config\LAST_WEEK_RECAP.md` (narrative continuity)
4. `config\RECENT_CONTENT.json` (avoid repeated headlines/phrases)
5. `config\INJURY_OVERRIDES.json` (injury timelines)
6. `templates\VOICE.md` (who is speaking -- the drafting chat reads it first)
7. `output\lore_for_drafting.json` -- approved, current lore only (the only source for history and reputations the numbers can't prove; template rule 21). Make it first: `python scripts\review_lore.py --export`. Never upload `config\LEAGUE_LORE.json` itself: it holds proposals and rejections the writer must not see.
8. `data\weeklycontextinput_weekN.json` (only if fantasy trades happened)

### The 3 Parts:
| Part | Sections | Notes |
|------|----------|-------|
| Part 1 | 1-4 (Matchup Summaries, Report Cards, POTW, Betting Lines) | Includes storylines and manager table |
| Part 2 | 5-8 (Fun Facts, Power Rankings, Stats Corner, What If) | Specifies table counts (2 for PR, 9 for SC) |
| Part 3 | 9-10 (Around the NBA, Rumor Mill) + closing | Includes trade block (if applicable), rosters, web search |

### How it works:
- The **prompts** provide week-specific context (storylines, trade details, rosters)
- The **template** provides permanent rules (formatting, extraction workflow, injury glossary, trade grading)
- The prompts say "Read `newsletter_template.md` thoroughly" and defer all rule details to it
- Parts 2 and 3 run in the same chat -- no need to re-upload files

**The dek and the pull quote (NL1, from issue 7).** Part 3 ends by writing the **dek**: one plain sentence, at most 30 words, no lore, the issue's summary; it goes as the line `**Dek:** <sentence>` directly under the two title lines when you combine the parts (Step 9 refuses a week-7-or-later draft without one; the claim check checks its numbers). A **pull quote** is optional and rare: `**Pull quote:** <sentence>` in Section 1, after the paragraph it quotes, the sentence word for word from that matchup's paragraphs; at most one an issue, and never when the FIGURES block says `not allowed`.

**Output:** Save each part's downloaded file, then combine into `assets\WEEK{N}_DRAFT.md`
---

## Step 7.5: Claim Check (before Step 8)

```cmd
python scripts\check_draft.py --week N
```

Every number in `assets\WEEKN_DRAFT.md` must trace to this week's or last
week's stats report, the looking-ahead file, INJURY_OVERRIDES, last week's
draft, or an approved lore entry; every ranking ("league's highest") to a
ranking in the sources; every history claim ("again", "always", "first time
since") to a `<!--lore:id-->` tag. Around the NBA is left to Step 8. Report:
`output\claim_check_weekN.md`. Exit 0 no findings, 1 findings, 2 no stats report.

It also reads what a sentence says and compares it with the report: who won and
by how much, a team's score, a player's points and their day, whose player he
is, a record, a place, a running streak, "the best of the four", above or below
projection, a trade. A sentence the report contradicts is a finding.

**No findings doesn't mean every sentence is true.** The report ends with "Not
checked, for you to read": sentences about another week or season, an injury's
timetable, a title, or words the check couldn't pin on anyone. Read those.

Fix each finding or give it a source. The HTML generator prints whether the
check ran after the draft's last edit. It never refuses to build.

**Measured on the 2025-26 drafts** (weeks 17, 19-21, where the archived
report is the one the writer had): 0-4 false positives a newsletter, and it
catches about 9 in 10 slipped multi-digit numbers but only about half of
slipped small counts ("4 games" -> "5") -- Step 8 still matters for those.
It found two arithmetic errors that shipped in week 19.

### Lore sittings (when you have time; not weekly)

Character lore comes from you. The data supplies facts, draft loyalty and
nicknames (60 tendency tests over nine seasons came out exactly at chance);
the published newsletters supply the mythology already in print.

```cmd
python scripts\propose_lore.py              :: data facts, loyalty, nicknames
python scripts\review_lore.py --sitting Benton
python scripts\review_lore.py --revisit     :: second thoughts on rejections
```

A sitting shows one manager's career line and what the data says about him,
walks every proposal about him, then asks what else the four of you know.
Every decision is logged on its entry, `u` undoes the previous one, nothing
is deleted, and it saves as you go.

`config\LEAGUE_LORE.json` is NOT in git: the repository is public. Daily
backups go to `data\lore_backups\` (also not in git). Derived entries
recompute on every claim check, so an approved number never goes stale.

---

## Step 8: Verify the Draft (Recommended)

Run this in a **fresh chat** -- not the drafting chat. A chat that just argued
itself into a claim is the worst possible auditor of it.

Upload `assets\WEEK{N}_DRAFT.md`, `output\stats_report_week{N}.md`,
`output\lore_for_drafting.json` and `templates\VERIFICATION_TEMPLATE.md`, then paste the prompt from that file.
**Upload only those; never give this chat your folder.** The prompt's first line is the same rule as Step 7's: use only the uploaded files, never `config\LEAGUE_LORE.json` (on 11-09 the verification chat opened it).
It sorts findings into P0 (factual errors), P1 (template rule violations) and
P2 (format), and ends with a publish/fix verdict.

**What verification catches:**
- Wrong superlatives ("highest score of the season" when it wasn't)
- Misattributed stats (giving one player another's numbers)
- Incorrect injury timelines
- Wrong record references
- Fabricated details not present in the stats report

---

## Step 9: Generate HTML Newsletter

**After the pre-tip window has opened, run `python scripts\state.py pull` first.** Step 9 writes `data\calibration\published_lines.json`, which the pre-tip run writes too; pull first so your push merges.

```cmd
python scripts\newsletter_html_generator.py --input assets\WEEKN_DRAFT.md --output output\WEEKN_NEWSLETTER.html --helmet assets\helmet.png --stats-report output\stats_report_weekN.json
```

**Player of the Week photo:** the page uses the headshot library's `assets\headshots\<winner-slug>.webp`, the slug taken from the stats report's winner (Tyrese Maxey -> `tyrese-maxey`). The library is the one the hub's player cards and Keeper Watch use (task 40a, 11-12); `assets\potw\` is retired. To add this week's winner: `python scripts\headshots.py add <file> "<Winner Name>"`, then `python scripts\state.py push`. No photo for this week's winner: his initials in the circle, and the build prints one line saying so. `--potw <path>` still works, but only for a file named for the winner; anything else refuses.

**Keeper Watch cards' numbers (11-12; not built since 4d, while the panel is out of the issue):** each card's season FPPG, GP and total are the player's NBA numbers (every game he played, from `data\player_actuals.json`) through the report week's last day, the same numbers the hub's roster table shows; the league-roster figure appears under them as one line ("On a league roster: 15.5 FPPG in 2 games") only where it differs. The build reads `data\player_actuals.json` from the state you pulled; if it lacks a day for a Keeper Watch player the build stops with `ActualsStale` naming him: `python scripts\fetch_player_actuals.py`, `python scripts\state.py push`, then build again.

**The page (NL1, from issue 7; `modules/newsletter_page.py`).** The issue is in the hub's design: a dark masthead ("CHS Alumni Weekly Newsletter" between the two helmets, the kicker "Issue N · <the publishing Monday>", the dek, a chip per section), three week-at-a-glance tiles, then the ten sections in one reading column, and a one-line footer. Fonts and colours are the hub's own, embedded: the page makes no request and needs no script. Its figures are the ones Step 6 picked (the FIGURES block of `stats_report_weekN.md`): each a static chart drawn from the report, placed after its matchup's or section's first paragraph (Power Rankings: after the paragraphs; Stats Corner: after the tables). **The library is 16 figures (NL1B, from issue 9)**, at most 7 an issue; a figure from the last issue runs again only in an extreme week: the top 5% of every past week where past seasons can say (`data\historical\FIGURE_HISTORY.json`, `python scripts\build_figure_history.py` after a season rolls into history), else double its trigger. The games grid is one of the 16 now: it shows only in a week the picker chooses it. **There is no podium** (Nick, 12-07: the old podium option now refuses) and no Stats Corner panel: Stats Corner is its three week tables. Without `--stats-report` there are no figures, tiles or score cards.

**The dek and the pull quote refuse (from issue 7).** The build refuses a draft with **no dek** (`**Dek:** <one sentence>` under the title lines), a dek over 30 words, more than one sentence, or with a lore tag. It refuses a **pull quote** that sits outside Section 1, isn't word for word in a paragraph of its matchup, appears twice, or runs when the report says it may not (the previous issue had one). Fix the draft, or delete the `**Pull quote:**` line: it is optional.

**Output:** A single self-contained HTML file (about 250 KB): embedded fonts, helmet and headshot, no script.

**This step publishes the betting lines.** Once the page is written it appends
the lines in the stats report's `metadata.published_lines` (built by Step 6) to
`data\calibration\published_lines.json`, the calibration record of what went out.
Building the page twice logs them once -- a record's identity is its `line_key`,
not the clock. It logs nothing, and says why, when:
- the page fails the table check below (it must not be sent; fix it and rebuild),
- the stats report is from a `--dry-run`, `--repro` or `--fast` Step 6 run,
- `--no-log` is passed -- a **preview build**, for looking at a page before it is final,
- there is no `--stats-report`.

So the last build of the page must use the stats report from the last full
Step 6 run. The live line (`refresh_lines.py`, the midnight refresh) logs at
refresh time instead: a refreshed line goes straight onto the page.

**It also publishes the keeper watch's weekly snapshot** (keepability v3):
each rostered player's keep chance at 5 and 6 keepers and his rank on his
team, to `data\keepability\<season>_weekNN.json` -- a small tracked file.
Same guards as the calibration log, and **written once**: a published week's
file is never rewritten. A second build with different numbers **stops Step 9
with exit 1** before anything is logged (Nick, 10-30): the readers saw the
first numbers, so find out what changed. Next week's Step 6 reads the latest earlier file for who crossed the
line, risers and fallers; next offseason the real keeper decisions are scored
against what was published. Commit the file with the week's other outputs.

**The 4d shape (11-25).** The issue is the story of the week; the hub carries the live numbers (`claude/NEWSLETTER_REVIEW_2026-11-25.md`). **Money and Exposure** and the projected finish distribution are no longer in the issue (the report still computes `money_section` and `finish_distribution`; the hub's Money view takes them over). Nor are the four season tables, Top Available Free Agents, Rumor Mill's free-agent targets, or the **Keeper Watch** panel; with the panel gone the page builds no player cards (they opened from it), so `data\player_actuals.json` is not read here. A dollar figure appears only in a week that decided money, naming its pot and window, in any section (`check_draft.py`: `money_without_event`, `money_unqualified`). Betting Lines are each matchup's closing line, two or three sentences, and an "On the hub:" line the page renders as a pointer. The build **refuses** a draft that still carries a cut block (`check_cut_blocks`), as it refuses one missing a section. **The keepability snapshot is unchanged:** Step 9 still writes it (above). Step 6 still runs one extra regular-season pass for each manager the roster plan gives a replacement-level stand-in (his odds without it), about 80 seconds each at 50,000 sims: `money_section` carries it for the hub.

**After you send it: archive it** (`python scripts\archive_issue.py --week N`, then `python scripts\state.py push`). The hub shows the archived issue from its next run. An issue is archived once by its content: archiving a different file for the same week refuses, so archive only the version you actually sent.

**Table check (exit code 1 = do not send).** The generator then reconciles every table on the page (`modules/published_tables.py`; standalone: `python scripts\check_published_tables.py output\WEEKN_NEWSLETTER.html`). Summary columns must count the cells beside them, history grids must match the stored finishes, FPPG must be Total / GP, probabilities must sum to 100%, H2H must be antisymmetric, games-grid days must add up to 10 seats, and a row shifted under the wrong header is caught. The page is still written so you can look at it. A table with no relations defined is listed as UNCHECKED -- a new table needs a check. On the six 2025-26 newsletters it finds the two mis-ranked seasons, three scope mixes, and WEEK18's Siakam row (his total printed as FPPG); none of those can ship again.

---

## Step 10: Update the Reporter's Notebook

After the newsletter is finalized and distributed, update two files so the next week's drafting session has narrative continuity and freshness:

### 10a: Update LAST_WEEK_RECAP.md

**What to include:**

1. **Week N Results** -> Final scores, margins, updated standings
2. **Key Storylines Covered** -> The 3-5 major narrative beats from this week's newsletter
3. **Running Threads to Continue** -> Ongoing storylines that should carry forward (streaks, milestone chases, injury watches, trade fallout)
4. **Callbacks Planted** -> Things you said in the "Looking Ahead" or "Betting Lines" section that should be followed up on next week (predictions, projected returns, etc.)
5. **Report Card Grades** -> This week's grades for easy reference
6. **Tone & Recurring Bits** -> Any running jokes, nicknames, recurring framing devices, and the POTW history

**How to do it:** The easiest approach is to ask Claude at the end of the drafting session: *"Now update LAST_WEEK_RECAP.md based on the newsletter we just finalized."* Claude will generate the updated file from the draft content.

**Key rule:** Only the most recent week's recap is kept. The file replaces itself each week -> it's a rolling notebook, not an archive.

### 10b: RECENT_CONTENT.json -- nothing to do by hand (for now)

The engine reads and writes only three keys of `config\RECENT_CONTENT.json` -- `fun_facts`, `trade_ideas` and `free_agent_recs` (`modules\content_freshness.py`) -- and Step 6 keeps them up to date itself. Any other key (a drafting chat's `headlines` or `section_openers`, as on 11-09) is **silently dropped** on the next save. So until STATUS task 24 settles the file's two meanings: **don't hand-edit it and don't ask a chat to update it.** Step 10 is 10a only.

---

## Live line and the hub: the cloud (since 2026-11-04)

The old Windows Task Scheduler refresh (B3, `schtasks`) is **retired**: the cloud's nightly run does everything it did (logs, tags, the line's cache key, the price lock) and more (title odds, player stats, the hub). **If you ever created the Windows task, delete it** (`schtasks /Delete /TN "Newsletter\Live line midnight refresh" /F`), or it would race the cloud.

**Where to look:**
| What | Where |
|---|---|
| Did last night run? | `newsletter-state` -> Actions -> Nightly (and any open "Nightly run failed" issue) |
| Each run's steps and times | `output\nightly_runs.jsonl` (after `state.py pull`) |
| The line's own runs | `output\live_lines_weekN.runs.json` |
| The hub | https://nickrolen.github.io/newsletter-hub/ |

**Prices lock while games are on:** from a league day's first tip until the next 12:01 AM run, nothing re-prices lines or title odds (`modules/price_lock.py`). A manual `python scripts\refresh_lines.py --week N` during that time keeps the locked prices.

**A midweek manual re-price** (rarely needed now): `state.py pull`, then `python scripts\update_fantasy_logs.py --date <each missing day>` first (a re-price refuses with a missing log day), then `python scripts\refresh_lines.py --week N`, then `state.py push`.

**Run the cloud by hand** (e.g. after fixing a failure): `newsletter-state` -> Actions -> Nightly -> Run workflow, tick **force**.

**If Yahoo's login stops working** (every run fails at `logs`, `sync` or `settings` with a 401 / "not authorized"): `python scripts\reauth_yahoo.py` here, then paste the new `oauth2.json` contents into the `YAHOO_OAUTH_JSON` secret (Settings -> Secrets and variables -> Actions). Never paste it into a chat.

**If the hub stops updating but state still commits:** the `HUB_DEPLOY_TOKEN` (a fine-grained token, about a year) expired. Regenerate it on github.com and update the secret.

---

## Quick Reference: Complete Command Sequence

The full sequence, for the Monday-morning fallback. **On the normal Monday-night build** (after the closing run) skip Steps 0, 1, 3, 4 and 4.75 ("The Monday-night build" at the top), and push before the 12:05 AM nightly.

```cmd
cd <project_root>

:: First, always
python scripts\state.py pull

:: Step 0: Fresh NBA schedule -- skip it when last night's run says `refetch updated` or `refetch unchanged` (Actions -> Nightly -> [schedule])
:: (if it changed, the reviewing session commits it; then git push and state.py set-engine) (season and output both come from config)
python scripts\fetch_nba_schedule.py

:: Step 1: Pull Yahoo data (replace dates for your week)
for %d in (YYYY-MM-DD YYYY-MM-DD YYYY-MM-DD YYYY-MM-DD YYYY-MM-DD YYYY-MM-DD YYYY-MM-DD) do python scripts\update_fantasy_logs.py --date %d

:: Step 2: Update league history
python scripts\update_leaguehistory.py --week N

:: Step 3: Generate rosters
python scripts\generate_rosters.py --week N --show-diff

:: Step 4: Sync transactions
python scripts\sync_transactions.py --week N --apply

:: Step 4.5: Gate -- rosters must be sane before anything reads them
python scripts\check_rosters.py

:: Step 4.75: Update PLAYERLIST (after the rosters: its coverage check reads them)
python scripts\fetch_playerlist.py --execute
python scripts\check_playerlist.py --snapshot

:: Step 5: Review the overrides (exit 1 only on a passed return or an unknown name), then add/fix entries
python scripts\overrides.py check
:: python scripts\overrides.py add "Player Name" --out YYYY-MM-DD --back YYYY-MM-DD --notes "..."
:: Step 5.5: Optionally create data\weeklycontextinput_weekN.json

:: Step 5.75: Refresh all-time records (Record Book)
python scripts\backfill_player_records.py

:: Step 6: Generate stats report (JSON)
python scripts\generate_stats_report.py --week N

:: Step 6.5: Format stats report (JSON -> Markdown)
python scripts\format_stats_report.py --week N

:: Step 7: Fill the drafting prompts, then run its 3 parts in a new Claude chat (open output\prompts_weekN.md)
python scripts\prepare_prompts.py --week N
:: Step 8: Verify draft with VERIFICATION_TEMPLATE.md

:: Step 9 (after the pre-tip window opened: python scripts\state.py pull first): Generate HTML -- this publishes the week's betting lines to data\calibration\published_lines.json and the keepability snapshot to data\keepability\ (--no-log for a preview)
python scripts\newsletter_html_generator.py --input assets\WEEKN_DRAFT.md --output output\WEEKN_NEWSLETTER.html --helmet assets\helmet.png --stats-report output\stats_report_weekN.json

:: Push before first tip - 45 min, league time, on a Monday (the pre-tip run): python scripts\run_guard.py pretip shows the window
python scripts\state.py push

:: After sending: archive the issue for the hub
python scripts\archive_issue.py --week N

:: Step 10: Update config\LAST_WEEK_RECAP.md (10a only: RECENT_CONTENT.json is the engine's)

:: Last, always
python scripts\state.py push
```

---

## Troubleshooting

**Yahoo OAuth expired:**
Scripts auto-refresh tokens. If that fails, run `python scripts\reauth_yahoo.py`, then update the `YAHOO_OAUTH_JSON` secret in `newsletter-state` with the new file's contents (the cloud has its own copy).

**"No lineups found for week N":**
Step 1 hasn't been run yet, or the dates pulled don't match the week in `config\SCHEDULE.json`.

**Stale betting lines / wrong game counts:**
NBA schedule file is outdated. Re-run Step 0.

**Missing players in stats report:**
Check `config\ROSTERS.json` -> make sure Step 4 ran with `--apply` and all waiver moves are reflected.

**"KeyError: 'weekly_scores'" in records:**
`config\RECORDS.json` needs weekly_scores populated. Make sure Step 6 ran and saved to RECORDS.json (don't use `--no-save-records`).

**Player showing on wrong roster after mid-week trade:**
Step 3 unions all players across the week, so a traded player appears on both rosters. Step 4 fixes this by applying the trade transaction.

**Same-day add/drop processed in wrong order:**
Make sure you're using the updated `sync_transactions.py` (Feb 2, 2026 fix) that sorts by Unix timestamp instead of date.

---

## File Reference

| File | Location | Purpose |
|------|----------|---------|
| PLAYERLOG.xlsx | `data\` | Daily fantasy points per player (from Yahoo) |
| LINEUPS.xlsx | `data\` | Daily lineup slots per manager (from Yahoo) |
| LEAGUEHISTORY.xlsx | `data\` | Cumulative weekly totals |
| PLAYERLIST.xlsx | `data\` | ROS projections for top ~125 players |
| nba_schedule_2026-27.json | `data\` | NBA game schedule. The name comes from `league_config.season.nba_schedule_file`; never hardcode it. |
| waivers_weekN.txt | `data\` | Waiver adds during week N |
| weeklycontextinput_weekN.json | `data\` | Optional storyline context |
| ROSTERS.json | `config\` | Current rosters (source of truth) |
| SCHEDULE.json | `config\` | 21-week fantasy matchup schedule |
| INJURY_OVERRIDES.json | `config\` | Manual multi-week injury tracking |
| RECORDS.json | `config\` | All-time records, standings, streaks |
| RECENT_CONTENT.json | `config\` | Freshness tracker (prevents repeat content) |
| POTW_HISTORY.json | `config\` | Player of the Week history (multi-season, auto-updated by formatter) |
| LAST_WEEK_RECAP.md | `config\` | Reporter's notebook (narrative continuity between newsletters) |
| stats_report_weekN.json | `output\` | Complete analysis (JSON) |
| stats_report_weekN.md | `output\` | Newsletter-ready data (Markdown) |
| WEEKN_NEWSLETTER.html | `output\` | Final HTML newsletter |
| WEEKN_DRAFT.md | `assets\` | Newsletter markdown draft |
| helmet.png | `assets\` | Newsletter header image |
| headshots\<player-slug>.webp | `assets\headshots\` | The headshot library (task 40a): one photo per player, used by the Player of the Week, Keeper Watch's cards and the hub's cards. You supply every photo, through `python scripts\headshots.py add` / `add-folder` (it crops, resizes to 320 px and saves WebP); `missing` lists who has none. No photo: no image and no frame; never another player's photo. Private state (`state.py push` after adding) |
| podium.png | `assets\` | Not used since NL1 (12-07): the issue has no podium |
| newsletter_template.md | `templates\` | Newsletter content structure & formatting rules |
| NEWSLETTER_PROMPTS.md | `templates\` | Reusable 3-part drafting prompts (fill in weekly) |
| VERIFICATION_TEMPLATE.md | `templates\` | Draft fact-checking template |
