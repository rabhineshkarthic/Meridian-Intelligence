"""Offline stand-in for api.anthropic.com for staging (tests/fake_anthropic.py as a standalone server). Nothing leaves the
machine and nothing is billed. Prints its URL and serves until stopped."""
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from tests.fake_anthropic import FakeAnthropic  # noqa: E402

f = FakeAnthropic()
print(f.url, flush=True)
try:
    while True:
        time.sleep(3600)
finally:
    f.close()
