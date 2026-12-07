#!/usr/bin/env python3
"""
run_test_chunks.py -- the test suite in pieces that each finish inside a time
cap (Nick, 11-10: builders' tool calls stop after 3 minutes).

The tiers (task 50, 11-16; pytest.ini, WEEKLY_WORKFLOW.md Step 0b):
  - builders run the related tests while working, and the FAST TIER at the
    end, in one call: python -m pytest -m "not slow" -n 3 -q -p no:cacheprovider
  - Nick runs the full suite before a push:
    python -m pytest -q -p no:cacheprovider -n 4 -rfE
  - this script is for a builder who needs the slow tests too, or whose fast
    tier will not fit one call: one chunk per call, never in parallel.

    python scripts/run_test_chunks.py --chunk K --of N --out-dir DIR [--fast]
        runs test files K, K+N, K+2N, ... (sorted) with pytest -n WORKERS,
        writes DIR/suite_K_of_N.log, prints the failures and the count line.
        --fast: only the fast tier (-m "not slow"). -m EXPR: any marker
        expression instead (e.g. "slow and not cloud_covered").
        --durations N: pytest's slowest-N list in the log (EP1: timing).
        --basetemp DIR: pytest's --basetemp (the VM's home disk is full:
        /tmp/<job>; each chunk gets DIR/chunk_K so runs don't collide).
        --ignore FILE (repeatable): leave a test file out, e.g. another
        lane's file while it is mid-build. Named in the log's first line.
        --junit: also write DIR/suite_K_of_N.xml (every test's time; EP1
        sized the tiers from these).
        --list FILE: chunk the test files named in FILE (one per line)
        instead of every tests/test_*.py. With builders adding files, the
        glob's numbering shifts between calls; a frozen list keeps chunk K
        the same files from the first call to the summary (EP1).
    python scripts/run_test_chunks.py --summary --of N --out-dir DIR
        adds up every chunk's log: passed, failed, skipped, and each FAILED
        line, and names any chunk with no log or a timed-out log.

A chunk that times out (exit 124) is reported as such; split it with a larger
--of, or run its files by name. DIR should be scratch (_to_delete\\<job>\\):
logs can name players. Needs pytest-xdist for --workers > 1.
"""

from __future__ import annotations

import argparse
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
COUNT = re.compile(r"(\d+) (passed|failed|skipped|error|errors)")


LIST = {"path": None}             # --list: a frozen file list (main sets it)


def all_files() -> list:
    if LIST["path"]:
        names = [l.strip() for l in Path(LIST["path"]).read_text(encoding="utf-8").splitlines()]
        return sorted(n for n in names if n and not n.startswith("#"))
    return sorted(p.relative_to(ROOT).as_posix() for p in (ROOT / "tests").glob("test_*.py"))


def files_for(k: int, n: int) -> list:
    allf = all_files()
    return [f for i, f in enumerate(allf, start=1) if i % n == k % n]


def run_chunk(k: int, n: int, out: Path, workers: int, timeout: int, fast: bool = False,
              markexpr: str = None, durations: int = 0, basetemp: str = None,
              ignore=(), junit: bool = False) -> int:
    k = k % n                    # chunk N is chunk 0 (same files): one log name for both
    skip = {Path(f).as_posix().lstrip("./") for f in ignore}
    files = [f for f in files_for(k, n) if f not in skip]
    left_out = [f for f in files_for(k, n) if f in skip]
    if not files:
        print(f"chunk {k} of {n}: no files")
        return 0
    out.mkdir(parents=True, exist_ok=True)
    log = out / f"suite_{k}_of_{n}.log"
    # --collect-in-virtualenv skips pytest's per-path virtualenv probe, which it
    # repeats for every file named on the command line: on the VM's shared
    # folder that was seconds per chunk (task 50). tests/ holds no virtualenv.
    cmd = [sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider", "-rfs",
           "--collect-in-virtualenv"]
    if fast and markexpr:
        raise SystemExit("--fast and -m together: give one marker expression")
    if fast:
        cmd += ["-m", "not slow"]
    elif markexpr:
        cmd += ["-m", markexpr]
    if durations:
        cmd += [f"--durations={durations}", "--durations-min=0.5"]
    if junit:
        cmd += [f"--junitxml={out / f'suite_{k}_of_{n}.xml'}"]
    if basetemp:
        Path(basetemp).mkdir(parents=True, exist_ok=True)   # pytest makes only the last level
        cmd += [f"--basetemp={Path(basetemp) / f'chunk_{k}'}"]
    if workers > 1:
        cmd += ["-n", str(workers)]
    try:
        r = subprocess.run(cmd + files, cwd=ROOT, capture_output=True, text=True, timeout=timeout)
        text, code = r.stdout + r.stderr, r.returncode
    except subprocess.TimeoutExpired as e:
        text = (e.stdout or b"").decode() if isinstance(e.stdout, bytes) else (e.stdout or "")
        text += f"\nTIMED OUT after {timeout}s\n"
        code = 124
    if left_out:
        text = f"IGNORED (--ignore): {' '.join(left_out)}\n" + text
    log.write_text(text, encoding="utf-8")
    for line in text.splitlines():
        if line.startswith(("FAILED", "ERROR")) or "TIMED OUT" in line:
            print(line)
    tail = [l for l in text.splitlines() if COUNT.search(l)]
    print(f"chunk {k} of {n} ({len(files)} files): exit {code}; {tail[-1].strip() if tail else 'no count line'}")
    return code


def summary(n: int, out: Path) -> int:
    tot = {"passed": 0, "failed": 0, "skipped": 0, "error": 0}
    bad, missing = [], []
    for k in range(n):
        log = out / f"suite_{k}_of_{n}.log"
        if not log.is_file():
            if files_for(k, n):
                missing.append(k)
            continue
        text = log.read_text(encoding="utf-8")
        if "TIMED OUT" in text:
            missing.append(f"{k} (timed out)")
        lines = [l for l in text.splitlines() if COUNT.search(l)]
        if lines:
            for num, kind in COUNT.findall(lines[-1]):
                tot["error" if kind.startswith("error") else kind] += int(num)
        bad += [l for l in text.splitlines() if l.startswith(("FAILED", "ERROR"))]
    for l in sorted(set(bad)):
        print(l)
    print(f"{tot['passed']} passed, {tot['failed']} failed, {tot['skipped']} skipped, {tot['error']} errors")
    if missing:
        print(f"NOT COMPLETE: chunk(s) {', '.join(map(str, missing))} have no finished log")
        return 1
    return 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--chunk", type=int)
    ap.add_argument("--of", type=int, required=True)
    ap.add_argument("--out-dir", required=True)
    ap.add_argument("--workers", type=int, default=3)
    ap.add_argument("--timeout", type=int, default=170, help="seconds per chunk (default 170)")
    ap.add_argument("--summary", action="store_true")
    ap.add_argument("--fast", action="store_true", help='only the fast tier (-m "not slow")')
    ap.add_argument("-m", dest="markexpr", help="a marker expression (instead of --fast)")
    ap.add_argument("--durations", type=int, default=0, help="pytest --durations=N in the log")
    ap.add_argument("--basetemp", help="pytest --basetemp root (one subfolder per chunk)")
    ap.add_argument("--junit", action="store_true", help="also write a junit xml per chunk")
    ap.add_argument("--list", help="chunk the files named in this list (one per line), not the glob")
    ap.add_argument("--ignore", action="append", default=[],
                    help="a test file to leave out (repeatable), e.g. tests/test_x.py")
    a = ap.parse_args(argv)
    out = Path(a.out_dir)
    LIST["path"] = a.list
    if not out.is_absolute():
        out = ROOT / out
    if a.summary:
        return summary(a.of, out)
    if a.chunk is None:
        ap.error("--chunk K is required (or --summary)")
    return run_chunk(a.chunk, a.of, out, a.workers, a.timeout, a.fast, a.markexpr,
                     a.durations, a.basetemp, a.ignore, a.junit)


if __name__ == "__main__":
    sys.exit(main())
