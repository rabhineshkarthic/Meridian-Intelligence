"""Test configuration. All tests run offline: no Anthropic API key is used, and model
responses are either the labelled mock provider or scripted fakes."""
from __future__ import annotations

import os
import sys
import time
from pathlib import Path

import pytest

BACKEND = Path(__file__).resolve().parent.parent
SAMPLES = BACKEND / "samples"
sys.path.insert(0, str(BACKEND))


@pytest.fixture(autouse=True)
def isolated_env(tmp_path, monkeypatch):
    monkeypatch.setenv("MERIDIAN_DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setenv("MERIDIAN_ALLOW_MOCK", "true")
    # Tests drive the live-AI code paths with fakes; the local app is otherwise an offline sandbox.
    monkeypatch.setenv("MERIDIAN_LOCAL_LIVE_AI", "true")
    monkeypatch.setenv("ANTHROPIC_API_KEY", "")
    # Never read the real peer ledger or take the real lock file; start outside demo and friends modes.
    monkeypatch.setenv("MERIDIAN_PEER_LEDGER", "")
    monkeypatch.setenv("MERIDIAN_SPEND_LOCK", str(tmp_path / "spend.lock"))
    monkeypatch.setenv("MERIDIAN_DEMO_MODE", "")
    monkeypatch.setenv("MERIDIAN_FRIENDS_MODE", "")
    # Pin cost settings to their defaults so a developer's backend/.env cannot change test outcomes.
    for k, v in {"MERIDIAN_DEFAULT_MODEL": "claude-haiku-5-5", "MERIDIAN_MODELS": "claude-haiku-5-5", "MERIDIAN_EFFORT": "medium",
                 "MERIDIAN_BUDGET_USD": "5.00", "MERIDIAN_MAX_COST_PER_ANALYSIS_USD": "0.50", "MERIDIAN_MAX_INPUT_TOKENS": "200000",
                 "MERIDIAN_MAX_OUTPUT_TOKENS": "24000", "MERIDIAN_MAX_RETRIES": "0", "MERIDIAN_PROMPT_CACHE": "false",
                 "MERIDIAN_MAX_ANALYSIS_CHARS": "600000"}.items():
        monkeypatch.setenv(k, v)
    from app import config

    config.reload_settings()
    yield
    config.reload_settings()


@pytest.fixture
def client():
    from fastapi.testclient import TestClient

    from app.main import app

    with TestClient(app) as c:
        yield c


@pytest.fixture(scope="session", autouse=True)
def samples():
    if not (SAMPLES / "nordic-heat-pump-review-2025.pdf").exists():
        sys.path.insert(0, str(SAMPLES))
        import make_samples

        make_samples.main()
    return SAMPLES


def wait_for_run(client, run_id: str, timeout: float = 20) -> dict:
    end = time.time() + timeout
    while time.time() < end:
        r = client.get(f"/api/runs/{run_id}").json()
        if r["status"] in ("completed", "failed"):
            return r
        time.sleep(0.05)
    raise AssertionError("run did not finish")


def upload(client, project_id: str, *names: str):
    files = [("files", (n, (SAMPLES / n).read_bytes(), "application/octet-stream")) for n in names]
    return client.post(f"/api/projects/{project_id}/sources", files=files)


SAMPLE_DOCS = ("nordic-heat-pump-review-2025.pdf", "thermira-q4-2024-call-notes.docx", "german-homeowner-survey-2025.md")
os.environ.setdefault("PYTHONDONTWRITEBYTECODE", "1")
