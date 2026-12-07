"""S3 (11-30): one-time builds that many tests share -- the synthetic payload
and its page (test_hub_v2.synth_payload / render), built once per test process
and copied to each caller. The build is timed here, so the fast tier's 8 s
limit (tests/conftest.py) charges a test for its own work, not for building
what every later test in the process reuses: the first test to ask for the
payload used to fail the limit on the build alone."""
import time
from contextlib import contextmanager

SPENT = [0.0]        # seconds spent building shared fixtures in this process


@contextmanager
def timed():
    t = time.perf_counter()
    try:
        yield
    finally:
        SPENT[0] += time.perf_counter() - t


def spent() -> float:
    return SPENT[0]


# EP1 (12-07): the project's Python sources, read once per test process. Source
# pins scan modules/ and scripts/ (about 285 files); on the VM's shared folder a
# scan took 4.5-6 s warm and 10 s under -n 3, so a pin failed the fast tier's 8 s
# on the reading alone. rglob also walked every __pycache__; this prunes them.
_SOURCES = {}


def source_texts(root, dirs=("modules", "scripts")) -> dict:
    """{relative posix path: text} for every .py under root/<dir> (recursive,
    __pycache__ skipped), sorted by path. Cached per process; timed as shared."""
    import os
    from pathlib import Path
    root = Path(root)
    key = (str(root.resolve()), tuple(dirs))
    if key not in _SOURCES:
        with timed():
            out = {}
            for d in dirs:
                for dirpath, dirnames, files in os.walk(root / d):
                    dirnames[:] = sorted(x for x in dirnames if x != "__pycache__")
                    for f in files:
                        if f.endswith(".py"):
                            q = Path(dirpath) / f
                            out[q.relative_to(root).as_posix()] = q.read_text(encoding="utf-8")
            _SOURCES[key] = dict(sorted(out.items()))
    return _SOURCES[key]
