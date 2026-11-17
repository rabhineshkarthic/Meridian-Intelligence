"""Operational safeguards: configuration validation, error logging with redaction, backups with integrity checks and
restore tests, and a health summary. Local only: nothing here sends data off the machine.
"""
from __future__ import annotations

import hashlib
import json
import logging
import logging.handlers
import os
import re
import shutil
import sqlite3
import stat
import tarfile
import tempfile
from datetime import datetime, timezone
from pathlib import Path

from app import config

# ── Configuration validation ──────────────────────────────────────────────────


def validate_config(s: config.Settings | None = None) -> dict:
    """Errors (refuse to serve) and warnings (serve, but fix soon) for the current settings."""
    s = s or config.settings
    errors: list[str] = []
    warnings: list[str] = []
    if s.max_retries != 0:
        errors.append("MERIDIAN_MAX_RETRIES must be 0: an automatic retry can be billed twice.")
    if s.max_cost_per_analysis_usd > 0.5:
        warnings.append(f"Per-analysis cap is ${s.max_cost_per_analysis_usd:.2f} (agreed safeguard: $0.33).")
    if s.budget_usd > 5.0:
        warnings.append(f"Overall budget is ${s.budget_usd:.2f} (agreed safeguard: $5.00).")
    base = os.environ.get("ANTHROPIC_BASE_URL", "").strip()
    if base and "api.anthropic.com" not in base and os.environ.get("MERIDIAN_ALLOW_TEST_API_URL") != "1":
        if re.match(r"https?://(127\.0\.0\.1|localhost)(:\d+)?(/|$)", base):
            warnings.append(f"ANTHROPIC_BASE_URL is a local test endpoint ({base}): offline testing only.")
        else:
            errors.append(f"ANTHROPIC_BASE_URL points to {base}: only the official API is allowed outside offline tests.")
    env_file = config.BACKEND_DIR / ".env"
    if env_file.exists() and env_file.stat().st_mode & (stat.S_IRWXG | stat.S_IRWXO):
        warnings.append("backend/.env is readable by other users: run chmod 600 backend/.env.")
    if s.friends_mode:
        if not s.cookie_secure:
            warnings.append("MERIDIAN_COOKIE_SECURE is off: acceptable only on 127.0.0.1 staging, never behind the public tunnel.")
        if s.email_otp and not (s.smtp_host and s.mail_from):
            errors.append("Email sign-in is on but SMTP is not configured.")
        if s.team_workflow and s.analyses_per_user > 1000:
            warnings.append(f"{s.analyses_per_user} analyses per member with the modular workflow: check the shared budget.")
        if s.data_dir == config.DEFAULT_DATA_DIR.resolve():
            errors.append("The team app must not use backend/data.")
    if s.max_sources_per_project > 25:
        warnings.append(f"{s.max_sources_per_project} documents per project: retrieval was validated offline up to 200 documents, "
                        "but real AI quality above 25 documents has not been validated.")
    return {"errors": errors, "warnings": warnings}


# ── Error logging ─────────────────────────────────────────────────────────────

_SECRET = re.compile(r"(sk-ant-[A-Za-z0-9_\-]{8,}|sk-[A-Za-z0-9_\-]{16,}|mrd_[A-Za-z0-9_]{6,}|(?<=token=)[^&\s]+|(?<=code=)[^&\s]+)")
_EMAIL = re.compile(r"[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}")


class Redact(logging.Filter):
    """Removes API keys, invite codes, tokens and email addresses from every log line."""

    def filter(self, record: logging.LogRecord) -> bool:
        msg = record.getMessage()
        msg = _EMAIL.sub("[email]", _SECRET.sub("[redacted]", msg))
        record.msg, record.args = msg, ()
        return True


def setup_logging() -> Path | None:
    """Errors and warnings from Meridian Intelligence (and uncaught request errors) to data_dir/logs/marketradar.log, rotated at
    2 MB (5 files kept), owner-readable only. Idempotent."""
    log = logging.getLogger("marketradar")
    if any(getattr(h, "_marketradar", False) for h in log.handlers):
        return None
    folder = config.settings.data_dir / "logs"
    try:
        folder.mkdir(parents=True, exist_ok=True)
        os.chmod(folder, 0o700)
        path = folder / "marketradar.log"
        h = logging.handlers.RotatingFileHandler(path, maxBytes=2_000_000, backupCount=5, encoding="utf-8")
    except OSError:
        return None
    h._marketradar = True  # type: ignore[attr-defined]
    h.setLevel(logging.INFO)
    h.addFilter(Redact())
    h.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(name)s %(message)s"))
    log.addHandler(h)
    log.setLevel(logging.INFO)
    try:
        os.chmod(path, 0o600)
    except OSError:
        pass
    return path


def log() -> logging.Logger:
    return logging.getLogger("marketradar")


# ── Backups ───────────────────────────────────────────────────────────────────


def _sha(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def _counts(db: Path) -> dict[str, int]:
    c = sqlite3.connect(f"file:{db}?mode=ro", uri=True)
    try:
        return {t: c.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0]
                for (t,) in c.execute("SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'")}
    finally:
        c.close()


def backup(sources: dict[str, Path], dest_root: Path, keep: int = 14) -> Path:
    """One timestamped backup: each database via SQLite's online backup (consistent while the app runs, source opened
    read-only), each data folder's uploads and archive as a tar file, and a manifest with SHA-256 checksums and row counts.
    Older backups beyond `keep` in dest_root are removed (only folders this function created)."""
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    out = dest_root / f"marketradar-{stamp}"
    out.mkdir(parents=True, exist_ok=False)
    os.chmod(dest_root, 0o700)
    os.chmod(out, 0o700)
    manifest: dict = {"created": stamp, "files": {}, "databases": {}}
    for name, data_dir in sources.items():
        db = data_dir / "meridian.sqlite3"
        if db.exists():
            target = out / f"{name}.sqlite3"
            src = sqlite3.connect(f"file:{db}?mode=ro", uri=True)
            dst = sqlite3.connect(target)
            src.backup(dst)
            dst.close()
            src.close()
            ok = sqlite3.connect(target).execute("PRAGMA integrity_check").fetchone()[0]
            manifest["databases"][name] = {"integrity": ok, "rows": _counts(target)}
        for folder in ("uploads", "archive"):
            if (data_dir / folder).is_dir():
                tar = out / f"{name}-{folder}.tar.gz"
                with tarfile.open(tar, "w:gz") as t:
                    t.add(data_dir / folder, arcname=folder)
    for f in sorted(out.iterdir()):
        os.chmod(f, 0o600)
        manifest["files"][f.name] = {"sha256": _sha(f), "bytes": f.stat().st_size}
    (out / "manifest.json").write_text(json.dumps(manifest, indent=1))
    os.chmod(out / "manifest.json", 0o600)
    previous = sorted(p for p in dest_root.glob("marketradar-*") if p.is_dir() and (p / "manifest.json").exists())
    for old in previous[:-keep] if keep > 0 else []:
        shutil.rmtree(old)
    return out


def verify(folder: Path) -> dict:
    """Checksums match the manifest and every database passes SQLite's integrity check."""
    m = json.loads((folder / "manifest.json").read_text())
    bad = [n for n, v in m["files"].items() if not (folder / n).exists() or _sha(folder / n) != v["sha256"]]
    integrity = {n: sqlite3.connect(f"file:{folder / (n + '.sqlite3')}?mode=ro", uri=True).execute("PRAGMA integrity_check").fetchone()[0]
                 for n in m["databases"]}
    return {"ok": not bad and all(v == "ok" for v in integrity.values()), "checksumMismatches": bad, "integrity": integrity}


def restore_test(folder: Path) -> dict:
    """Restores the backup into a temporary folder, opens each database with Meridian Intelligence's own read model and compares
    row counts with the manifest. The live data is never touched."""
    from app import view

    m = json.loads((folder / "manifest.json").read_text())
    results = {}
    for name, info in m["databases"].items():
        with tempfile.TemporaryDirectory(prefix="mr-restore-") as tmp:
            target = Path(tmp) / "meridian.sqlite3"
            shutil.copyfile(folder / f"{name}.sqlite3", target)
            for f in (f"{name}-uploads.tar.gz", f"{name}-archive.tar.gz"):
                if (folder / f).exists():
                    with tarfile.open(folder / f) as t:
                        t.extractall(tmp, filter="data")
            rows = _counts(target)
            conn = sqlite3.connect(target)
            conn.row_factory = sqlite3.Row
            projects = [r["id"] for r in conn.execute("SELECT id FROM projects")]
            try:
                built = sum(1 for p in projects if view.build_project(conn, p) is not None)
            finally:
                conn.close()
            results[name] = {"rowsMatch": all(rows.get(t) == n for t, n in info["rows"].items()), "projects": len(projects), "projectsRead": built,
                             "uploadsRestored": (Path(tmp) / "uploads").is_dir()}
    return {"ok": all(r["rowsMatch"] and r["projects"] == r["projectsRead"] for r in results.values()), "databases": results}
