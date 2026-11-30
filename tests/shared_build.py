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
