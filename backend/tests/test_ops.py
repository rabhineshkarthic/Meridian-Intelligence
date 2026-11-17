"""Operational safeguards: configuration validation, log redaction, backup integrity, tamper detection, restore tests and
retention (dry run by default). Offline, temporary folders only."""
from __future__ import annotations

import json
import logging
import subprocess
import sys
from pathlib import Path

from tests.conftest import BACKEND


def test_configuration_errors_and_warnings(monkeypatch):
    from app import config, ops

    monkeypatch.setenv("MERIDIAN_MAX_RETRIES", "2")
    monkeypatch.setenv("ANTHROPIC_BASE_URL", "https://proxy.example.com")
    monkeypatch.setenv("MERIDIAN_MAX_SOURCES", "50")
    config.reload_settings()
    r = ops.validate_config()
    assert any("RETRIES" in e for e in r["errors"]) and any("official API" in e for e in r["errors"])
    assert any("50 documents" in w for w in r["warnings"])
    monkeypatch.setenv("MERIDIAN_MAX_RETRIES", "0")
    monkeypatch.setenv("ANTHROPIC_BASE_URL", "http://127.0.0.1:9999")
    monkeypatch.setenv("MERIDIAN_MAX_SOURCES", "25")
    config.reload_settings()
    r = ops.validate_config()
    assert not r["errors"] and any("local test endpoint" in w for w in r["warnings"])


def test_log_lines_never_contain_keys_codes_or_emails(tmp_path):
    from app import ops

    rec = logging.LogRecord("marketradar", logging.ERROR, __file__, 1, "key %s code %s user %s", ("sk-ant-api03-abcdefghijk", "mrd_SECRETCODE1", "a.b@example.com"), None)
    ops.Redact().filter(rec)
    assert "sk-ant" not in rec.msg and "mrd_" not in rec.msg and "example.com" not in rec.msg and rec.msg.count("[redacted]") == 2


def test_backup_verify_detects_tampering_and_restore_reads_every_project(client, tmp_path):
    from app import config, ops
    from tests.conftest import SAMPLE_DOCS, upload

    pid = client.post("/api/projects", json={"name": "Backup", "question": "How is the market changing?"}).json()["id"]
    assert upload(client, pid, *SAMPLE_DOCS).status_code == 201
    dest = tmp_path / "backups"
    out = ops.backup({"local": config.settings.data_dir}, dest, keep=2)
    assert ops.verify(out)["ok"]
    r = ops.restore_test(out)
    assert r["ok"] and r["databases"]["local"]["projects"] == 1 and r["databases"]["local"]["uploadsRestored"]
    m = json.loads((out / "manifest.json").read_text())
    assert m["databases"]["local"]["rows"]["passages"] > 0 and all(v["sha256"] for v in m["files"].values())
    with open(out / "local-uploads.tar.gz", "ab") as f:  # tamper with a file
        f.write(b"x")
    v = ops.verify(out)
    assert not v["ok"] and v["checksumMismatches"] == ["local-uploads.tar.gz"]
    # Retention keeps the newest backups only.
    import time

    for _ in range(3):
        time.sleep(1.1)
        ops.backup({"local": config.settings.data_dir}, dest, keep=2)
    assert len(list(dest.glob("marketradar-*"))) == 2


def test_retention_is_a_dry_run_unless_applied(tmp_path):
    import sqlite3

    db = tmp_path / "team.sqlite3"
    c = sqlite3.connect(db)
    c.executescript("CREATE TABLE sessions (expires_at TEXT); CREATE TABLE login_challenges (consumed_at TEXT, expires_at TEXT, created_at TEXT);"
                    "CREATE TABLE auth_events (at TEXT); INSERT INTO sessions VALUES ('2020-01-01T00:00:00+00:00'), ('2999-01-01T00:00:00+00:00');")
    c.commit()
    c.close()
    run = lambda *a: json.loads(subprocess.run([sys.executable, str(BACKEND / "scripts/retention.py"), "--team-db", str(db), *a],  # noqa: E731
                                               capture_output=True, text=True, check=True).stdout)
    assert run()["expiredSessions"] == 1
    assert sqlite3.connect(db).execute("SELECT COUNT(*) FROM sessions").fetchone()[0] == 2  # dry run removed nothing
    run("--apply")
    assert sqlite3.connect(db).execute("SELECT COUNT(*) FROM sessions").fetchone()[0] == 1
    assert Path(BACKEND / "scripts/retention.py").exists()
