"""Cross-industry offline validation (eval/validation.py): three synthetic scenarios scored with the published rubric.
These scores test Meridian Intelligence's software with a scripted model; they say nothing about real AI output quality."""
from __future__ import annotations

import pytest


@pytest.mark.parametrize("scenario", ["automotive", "cosmetics", "b2b_energy_software"])
def test_scenario_passes_every_rubric_check(scenario, tmp_path, monkeypatch):
    from app import config
    from eval.scenarios import SCENARIOS
    from eval.validation import env_values, run_scenario

    for k, v in env_values(str(tmp_path / "data")).items():
        monkeypatch.setenv(k, v)
    config.reload_settings()
    r = run_scenario(scenario, SCENARIOS[scenario])
    failed = [f"{c}: {n}" for c, v in r["checks"].items() for n, ok in v.items() if not ok]
    assert not failed and r["total"] == 1.0, failed
    assert r["maxCostUsd"] < 0.33 and r["synthetic"]
