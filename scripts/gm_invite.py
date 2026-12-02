#!/usr/bin/env python3
"""
gm_invite.py -- a one-time invite code for a manager's GM chat
(claude/HUB_GM_CHAT_DESIGN_2026-12-01.md s.3). Nick runs it on his machine,
after the Worker is deployed and `npx wrangler login` has been done in
deploy\\gm-worker.

    python scripts\\gm_invite.py Hayden            make Hayden's invite (7 days)
    python scripts\\gm_invite.py Hayden --dry-run  print what it would run, change nothing

It makes a random code (XXXX-XXXX-XXXX), stores only its SHA-256 in the
Worker's database (through wrangler, so no admin password exists anywhere),
cancels that manager's earlier unused invites, and prints the code. Nick texts
the code to him; on first use he chooses his own GM passphrase. A new invite
for someone who is already set up lets him reset his passphrase: his old
chat history is deleted when he uses it (it can't be read without the old
passphrase).
"""

from __future__ import annotations

import argparse
import hashlib
import secrets
import shutil
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
WORKER = ROOT / "deploy" / "gm-worker"
ALPHABET = "ABCDEFGHJKMNPQRSTUVWXYZ23456789"      # no 0/O, 1/I/L
DAYS = 7


def new_code() -> str:
    raw = "".join(secrets.choice(ALPHABET) for _ in range(12))
    return f"{raw[:4]}-{raw[4:8]}-{raw[8:]}"


def code_hash(code: str) -> str:
    """The Worker's normInvite: upper case, letters and digits only."""
    norm = "".join(c for c in code.upper() if c.isalnum())
    return hashlib.sha256(norm.encode("ascii")).hexdigest()


def sql_for(manager: str, h: str, now: int) -> str:
    return (f"DELETE FROM invites WHERE manager = '{manager}' AND used_at IS NULL; "
            f"INSERT INTO invites (code_hash, manager, created_at, expires_at) "
            f"VALUES ('{h}', '{manager}', '{time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime(now))}', "
            f"{now + DAYS * 86400});")


def main(argv=None) -> int:
    from modules.data_loader import MANAGERS
    ap = argparse.ArgumentParser(description="A one-time GM chat invite for a manager.")
    ap.add_argument("manager")
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--local", action="store_true", help="the local test database (wrangler dev), not Cloudflare's")
    a = ap.parse_args(argv)
    hit = [m for m in MANAGERS if m.casefold() == a.manager.strip().casefold()]
    if not hit:
        print(f"REFUSED: {a.manager!r} is not a manager ({', '.join(MANAGERS)})")
        return 1
    m = hit[0]
    code = new_code()
    sql = sql_for(m, code_hash(code), int(time.time()))
    npx = shutil.which("npx")
    cmd = [npx or "npx", "wrangler", "d1", "execute", "gm-chat", "--local" if a.local else "--remote",
           "--command", sql]
    if a.dry_run:
        print("Would run (in deploy\\gm-worker):", " ".join(cmd[:6]), "--command", repr(sql))
        return 0
    if not npx:
        print("REFUSED: npx isn't on this machine's PATH: install Node.js first (deploy\\gm-worker\\README.md)")
        return 1
    # wrangler prints emoji: read its output as UTF-8 (Windows' default code page can't)
    r = subprocess.run(cmd, cwd=WORKER, capture_output=True, text=True, encoding="utf-8", errors="replace")
    if r.returncode != 0:
        print("REFUSED: wrangler couldn't store the invite:\n" + (r.stderr or r.stdout)[-1500:])
        return 1
    print(f"Invite for {m}: {code}  (valid {DAYS} days; one use)")
    from modules.hub_v2.data import gm_chat_url
    url = gm_chat_url() or "the hub's Your GM link"
    print(f"Text him the code and this link: {url}")
    print("He opens it, enters the code, and chooses his own GM passphrase (12 characters or more).")
    return 0


if __name__ == "__main__":
    sys.exit(main())
