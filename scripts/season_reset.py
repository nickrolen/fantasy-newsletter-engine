#!/usr/bin/env python3
"""
season_reset.py -- the season reset (task 19c): one ordered, resumable
procedure (modules/season_reset.py says what each step does).

    python scripts/season_reset.py --plan
          every step: what it reads and writes, network, cloud, check, when
    python scripts/season_reset.py --make-copy _to_delete/19c/copy
          a dry run's copy of today's state (no secret, no lore)
    python scripts/season_reset.py --dry-run --root _to_delete/19c/copy --synthesize-end
          play the copy's season out (synthetic weeks; a copy only)
    python scripts/season_reset.py --dry-run --root _to_delete/19c/copy --as-of 2027-04-20 \
          --confirm cup_winner=<who> --confirm leaguehistory=add
          the reset on the copy; never this folder
    python scripts/season_reset.py --real
          after the season (April), between `state.py pull` and `state.py push`,
          with the cloud paused; run again after each answer or command it asks for
    python scripts/season_reset.py --real --confirm KEY=VALUE
          record an answer (cloud_paused, cup_winner, leaguehistory, ...) and go on
    python scripts/season_reset.py --real --status
          the step log

Exit 0: no step failed (some may be waiting or stopped for an answer);
1: a step failed or the command refused.
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from modules.season_reset import main  # noqa: E402

if __name__ == "__main__":
    sys.exit(main())
