#!/usr/bin/env python3
"""
gm_chat_try.py -- talk to the GM Worker from the command line: Nick's smoke
test after deploying it, before the hub's chat panel exists
(claude/HUB_GM_CHAT_DESIGN_2026-12-01.md, phase a). Standard library only.

    python scripts\\gm_chat_try.py https://gm-chat.<you>.workers.dev Nick --invite K7Q2-M9XA-3PD8
        first use: claims the invite and sets the passphrase (asked for, not echoed)
    python scripts\\gm_chat_try.py https://gm-chat.<you>.workers.dev Nick "Who should I add this week?"
        asks one question (the passphrase is asked for) and prints the streamed answer

It derives the same token the hub's panel does (deploy/gm-worker/src/
client_crypto.js: PBKDF2-SHA256, 600,000 rounds, then HMAC "gm-auth-v1"), so
the passphrase set here is the one the panel will ask for. It stores no
history (the panel encrypts and stores it).
"""

from __future__ import annotations

import argparse
import base64
import getpass
import hashlib
import hmac
import json
import secrets
import sys
import urllib.error
import urllib.request

ITERATIONS = 600_000
MIN_PASSPHRASE = 12                                  # client_crypto.MIN_PASSPHRASE
# Cloudflare refuses urllib's default "Python-urllib" agent (error 1010, 12-01)
USER_AGENT = "newsletter-gm/1.0"


def b64u(b: bytes) -> str:
    return base64.urlsafe_b64encode(b).decode("ascii").rstrip("=")


def unb64u(s: str) -> bytes:
    return base64.urlsafe_b64decode(s + "=" * (-len(s) % 4))


def token_for(passphrase: str, salt: str, iterations: int = ITERATIONS) -> str:
    master = hashlib.pbkdf2_hmac("sha256", passphrase.encode("utf-8"), unb64u(salt), iterations, 32)
    return b64u(hmac.new(master, b"gm-auth-v1", hashlib.sha256).digest())


def post(url: str, path: str, body: dict):
    req = urllib.request.Request(url.rstrip("/") + path, data=json.dumps(body).encode("utf-8"), method="POST",
                                 headers={"Content-Type": "application/json", "User-Agent": USER_AGENT})
    return urllib.request.urlopen(req, timeout=120)


def said(e: urllib.error.HTTPError) -> str:
    try:
        return json.loads(e.read().decode("utf-8")).get("error") or str(e.code)
    except Exception:                                # noqa: BLE001
        return str(e.code)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Try the GM Worker from the command line.")
    ap.add_argument("url")
    ap.add_argument("manager")
    ap.add_argument("question", nargs="?", default=None)
    ap.add_argument("--invite", default=None, help="first use: the invite code from gm_invite.py")
    a = ap.parse_args(argv)
    if not a.url.startswith("https://"):
        print("REFUSED: the Worker's address starts with https://")
        return 1
    try:
        if a.invite:
            p1 = getpass.getpass(f"Choose your GM passphrase ({MIN_PASSPHRASE}+ characters; a few words is easiest): ")
            if len(p1) < MIN_PASSPHRASE or p1 != getpass.getpass("Again: "):
                print(f"REFUSED: the passphrases differ or are under {MIN_PASSPHRASE} characters")
                return 1
            salt = b64u(secrets.token_bytes(16))
            post(a.url, "/claim", {"manager": a.manager, "invite": a.invite, "salt": salt,
                                   "verifier": token_for(p1, salt)}).read()
            print(f"{a.manager} is set up. Ask a question with: python scripts\\gm_chat_try.py {a.url} "
                  f"{a.manager} \"...\"")
            return 0
        if not a.question:
            print("REFUSED: give a question (or --invite CODE for the first use)")
            return 1
        salt = json.loads(post(a.url, "/salt", {"manager": a.manager}).read())["salt"]
        token = token_for(getpass.getpass("Your GM passphrase: "), salt)
        with post(a.url, "/chat", {"manager": a.manager, "token": token, "message": a.question}) as r:
            event = None
            for raw in r:
                line = raw.decode("utf-8").rstrip("\n")
                if line.startswith("event: "):
                    event = line[7:]
                elif line.startswith("data: "):
                    d = json.loads(line[6:])
                    if event == "status" and d.get("thinking"):
                        print("(thinking...)\n", flush=True)
                    elif event == "text":
                        print(d["t"], end="", flush=True)
                    elif event == "done":
                        u = d["usage"]
                        cut = " (cut off: it hit the length limit)" if d.get("stop_reason") == "max_tokens" else ""
                        print(f"\n\n[{u['input_tokens']} in, {u['cache_read']} cached, {u['cache_write']} cache-written, "
                              f"{u['output_tokens']} out; ${d['cost_usd']}]{cut}")
                    elif event == "error":
                        print(f"\n\nERROR: {d['error']}")
                        return 1
        return 0
    except urllib.error.HTTPError as e:
        print(f"REFUSED ({e.code}): {said(e)}")
        return 1
    except urllib.error.URLError as e:
        print(f"Could not reach the Worker: {e.reason}")
        return 1


if __name__ == "__main__":
    sys.exit(main())
