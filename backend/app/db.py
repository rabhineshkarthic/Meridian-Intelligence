"""SQLite persistence. One file under MERIDIAN_DATA_DIR; JSON stored in TEXT columns."""
from __future__ import annotations

import json
import os
import sqlite3
import threading
from contextlib import contextmanager
from datetime import datetime, timezone
from typing import Any, Iterator

from app import config

SCHEMA = """
CREATE TABLE IF NOT EXISTS projects (
  id TEXT PRIMARY KEY,
  name TEXT NOT NULL,
  short_name TEXT NOT NULL,
  code TEXT NOT NULL,
  client TEXT NOT NULL DEFAULT '',
  objective TEXT NOT NULL DEFAULT '',
  owner TEXT NOT NULL DEFAULT '',
  scope TEXT NOT NULL DEFAULT '[]',
  due_date TEXT NOT NULL DEFAULT '',
  status TEXT NOT NULL DEFAULT 'Draft',
  source_seq INTEGER NOT NULL DEFAULT 0,
  created_at TEXT NOT NULL,
  updated_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS questions (
  id TEXT PRIMARY KEY,
  project_id TEXT NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
  seq INTEGER NOT NULL,
  question TEXT NOT NULL,
  owner TEXT NOT NULL DEFAULT '',
  created_at TEXT NOT NULL,
  updated_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS sources (
  pk TEXT PRIMARY KEY,
  id TEXT NOT NULL,
  project_id TEXT NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
  filename TEXT NOT NULL,
  stored_name TEXT NOT NULL,
  kind TEXT NOT NULL,
  title TEXT NOT NULL,
  publisher TEXT NOT NULL DEFAULT '',
  type TEXT NOT NULL DEFAULT 'Document',
  date TEXT NOT NULL DEFAULT '',
  reliability TEXT NOT NULL DEFAULT 'Unrated',
  region TEXT NOT NULL DEFAULT '',
  size_bytes INTEGER NOT NULL,
  sha256 TEXT NOT NULL,
  pages INTEGER NOT NULL DEFAULT 0,
  char_count INTEGER NOT NULL DEFAULT 0,
  status TEXT NOT NULL,
  warnings TEXT NOT NULL DEFAULT '[]',
  added_at TEXT NOT NULL,
  UNIQUE(project_id, id)
);
CREATE TABLE IF NOT EXISTS passages (
  id TEXT NOT NULL,
  project_id TEXT NOT NULL,
  source_id TEXT NOT NULL,
  seq INTEGER NOT NULL,
  page INTEGER,
  section TEXT,
  location TEXT NOT NULL,
  text TEXT NOT NULL,
  PRIMARY KEY (project_id, id)
);
CREATE INDEX IF NOT EXISTS passages_source ON passages(project_id, source_id);
CREATE TABLE IF NOT EXISTS runs (
  id TEXT PRIMARY KEY,
  project_id TEXT NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
  seq INTEGER NOT NULL,
  status TEXT NOT NULL,
  stage TEXT NOT NULL DEFAULT '',
  provider TEXT NOT NULL,
  model TEXT NOT NULL,
  effort TEXT NOT NULL DEFAULT '',
  prompt_version TEXT NOT NULL,
  question TEXT NOT NULL,
  question_id TEXT,
  source_ids TEXT NOT NULL,
  input_fingerprint TEXT NOT NULL,
  started_at TEXT NOT NULL,
  completed_at TEXT,
  duration_ms INTEGER,
  input_tokens INTEGER NOT NULL DEFAULT 0,
  output_tokens INTEGER NOT NULL DEFAULT 0,
  cache_read_tokens INTEGER NOT NULL DEFAULT 0,
  cache_write_tokens INTEGER NOT NULL DEFAULT 0,
  cost_usd REAL NOT NULL DEFAULT 0,
  served_by TEXT,
  error TEXT,
  error_kind TEXT,
  analysis TEXT,
  validation TEXT
);
CREATE TABLE IF NOT EXISTS evidence (
  id TEXT NOT NULL,
  run_id TEXT NOT NULL REFERENCES runs(id) ON DELETE CASCADE,
  project_id TEXT NOT NULL,
  source_id TEXT NOT NULL,
  passage_id TEXT NOT NULL,
  location TEXT NOT NULL,
  quote TEXT NOT NULL,
  claim TEXT NOT NULL,
  relation TEXT NOT NULL,
  owner_kind TEXT NOT NULL,
  owner_id TEXT NOT NULL,
  match TEXT NOT NULL,
  PRIMARY KEY (run_id, id)
);
CREATE TABLE IF NOT EXISTS reviews (
  run_id TEXT NOT NULL REFERENCES runs(id) ON DELETE CASCADE,
  project_id TEXT NOT NULL,
  finding_id TEXT NOT NULL,
  fingerprint TEXT NOT NULL,
  status TEXT NOT NULL,
  note TEXT NOT NULL DEFAULT '',
  by TEXT NOT NULL DEFAULT '',
  updated_at TEXT NOT NULL,
  carried_from TEXT,
  PRIMARY KEY (run_id, finding_id)
);
-- Analyst decisions on potential contradictions, per run (separate from the AI's own assessment).
CREATE TABLE IF NOT EXISTS contradiction_reviews (
  run_id TEXT NOT NULL REFERENCES runs(id) ON DELETE CASCADE,
  project_id TEXT NOT NULL,
  contradiction_id TEXT NOT NULL,
  fingerprint TEXT NOT NULL,
  status TEXT NOT NULL,
  note TEXT NOT NULL DEFAULT '',
  by TEXT NOT NULL DEFAULT '',
  updated_at TEXT NOT NULL,
  carried_from TEXT,
  PRIMARY KEY (run_id, contradiction_id)
);
CREATE TABLE IF NOT EXISTS timings (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  project_id TEXT NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
  run_id TEXT,
  phase TEXT NOT NULL,
  seconds REAL NOT NULL,
  recorded_at TEXT NOT NULL
);
-- Spending ledger for the local budget safeguard. Not linked to projects by a cascading key, so deleting
-- a project never erases recorded spending.
CREATE TABLE IF NOT EXISTS spend_ledger (
  id TEXT PRIMARY KEY,
  run_id TEXT,
  project_id TEXT,
  model TEXT NOT NULL,
  status TEXT NOT NULL,
  reserved_usd REAL NOT NULL,
  amount_usd REAL NOT NULL DEFAULT 0,
  input_tokens INTEGER NOT NULL DEFAULT 0,
  output_tokens INTEGER NOT NULL DEFAULT 0,
  cache_read_tokens INTEGER NOT NULL DEFAULT 0,
  cache_write_tokens INTEGER NOT NULL DEFAULT 0,
  long_context INTEGER NOT NULL DEFAULT 0,
  note TEXT NOT NULL DEFAULT '',
  created_at TEXT NOT NULL,
  updated_at TEXT NOT NULL
);
-- Modular workflow analysis: one row per bounded AI task (or free local step) of a run, saved independently so a failed
-- task never loses the others and a resume re-sends only what did not complete.
CREATE TABLE IF NOT EXISTS run_tasks (
  run_id TEXT NOT NULL REFERENCES runs(id) ON DELETE CASCADE,
  key TEXT NOT NULL,
  module TEXT NOT NULL,
  kind TEXT NOT NULL,
  label TEXT NOT NULL,
  seq INTEGER NOT NULL,
  params TEXT NOT NULL DEFAULT '{}',
  status TEXT NOT NULL,
  note TEXT NOT NULL DEFAULT '',
  auth_id TEXT,
  attempts INTEGER NOT NULL DEFAULT 0,
  estimated_max_usd REAL NOT NULL DEFAULT 0,
  prompt_tokens INTEGER,
  max_output_tokens INTEGER NOT NULL DEFAULT 0,
  max_cost_usd REAL,
  cost_usd REAL NOT NULL DEFAULT 0,
  counted_at_max INTEGER NOT NULL DEFAULT 0,
  input_tokens INTEGER NOT NULL DEFAULT 0,
  output_tokens INTEGER NOT NULL DEFAULT 0,
  input_hash TEXT,
  output TEXT,
  checks TEXT,
  error_kind TEXT,
  error TEXT,
  history TEXT NOT NULL DEFAULT '[]',
  completed_order INTEGER,
  updated_at TEXT NOT NULL,
  PRIMARY KEY (run_id, key)
);
-- Each spending approval for a workflow run (the first run and every resume), linked to its own ledger entry.
CREATE TABLE IF NOT EXISTS workflow_auth (
  id TEXT PRIMARY KEY,
  run_id TEXT NOT NULL,
  ledger_id TEXT NOT NULL,
  kind TEXT NOT NULL,
  approved_usd REAL NOT NULL,
  idempotency_key TEXT UNIQUE,
  status TEXT NOT NULL,
  settled_usd REAL,
  created_at TEXT NOT NULL
);
-- Corrections recorded against a saved analysis: the AI output is never edited; a correction is shown beside the
-- statement it corrects (in the dashboard, the brief and the PDF) until it is resolved.
CREATE TABLE IF NOT EXISTS corrections (
  id TEXT PRIMARY KEY,
  run_id TEXT NOT NULL REFERENCES runs(id) ON DELETE CASCADE,
  project_id TEXT NOT NULL,
  kind TEXT NOT NULL DEFAULT 'analyst',
  target TEXT NOT NULL,
  target_id TEXT,
  statement TEXT NOT NULL DEFAULT '',
  correction TEXT NOT NULL,
  author TEXT NOT NULL DEFAULT '',
  status TEXT NOT NULL DEFAULT 'active',
  resolution TEXT NOT NULL DEFAULT '',
  created_at TEXT NOT NULL,
  resolved_at TEXT
);
CREATE INDEX IF NOT EXISTS corrections_run ON corrections(run_id);
CREATE TABLE IF NOT EXISTS evaluations (
  id TEXT PRIMARY KEY,
  project_id TEXT NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
  run_id TEXT,
  label TEXT NOT NULL DEFAULT '',
  manual_baseline_min REAL,
  setup_min REAL,
  ai_processing_s REAL,
  verification_min REAL,
  correction_min REAL,
  citations_checked INTEGER,
  citations_incorrect INTEGER,
  notes TEXT NOT NULL DEFAULT '',
  created_at TEXT NOT NULL
);
"""

# Columns added after the first release; applied to existing databases on first connect.
MIGRATIONS = [
    # Workflow runs: complete (every relevant module completed or reported insufficient evidence) or incomplete (resumable).
    "ALTER TABLE runs ADD COLUMN outcome TEXT",
    # Underlying organisation or dataset of a source, when it differs from the publisher (independence of evidence).
    "ALTER TABLE sources ADD COLUMN origin TEXT NOT NULL DEFAULT ''",
    "ALTER TABLE runs ADD COLUMN max_cost_usd REAL",
    "ALTER TABLE runs ADD COLUMN estimated_input_tokens INTEGER",
    "ALTER TABLE runs ADD COLUMN counted_input_tokens INTEGER",
    "ALTER TABLE runs ADD COLUMN long_context INTEGER NOT NULL DEFAULT 0",
    # Raw model response, kept locally so validation rules can be re-applied without a new (paid) request.
    "ALTER TABLE runs ADD COLUMN raw_output TEXT",
    "ALTER TABLE runs ADD COLUMN raw_format TEXT",
    "ALTER TABLE runs ADD COLUMN schema_hash TEXT",
    "ALTER TABLE runs ADD COLUMN output_mode TEXT",
    "ALTER TABLE runs ADD COLUMN revalidated_from TEXT",
    "ALTER TABLE runs ADD COLUMN revalidated_from_label TEXT",
    # Extracted words per source (filled at upload; older rows are counted on first use).
    "ALTER TABLE sources ADD COLUMN word_count INTEGER",
    # Focused Intelligence: which passages were sent to the model and what share of the collection they cover.
    "ALTER TABLE runs ADD COLUMN selection TEXT",
    # Projects copied in from another Meridian database (scripts/migrate_to_team.py), for audit and undo.
    """CREATE TABLE IF NOT EXISTS imports (
      id TEXT PRIMARY KEY, project_id TEXT NOT NULL, source_db TEXT NOT NULL, imported_by TEXT NOT NULL DEFAULT '',
      manifest TEXT NOT NULL, imported_at TEXT NOT NULL)""",
    # Grand Synthesis: the exact earlier analyses a synthesis run combined (read-only links; the source runs are never changed).
    """CREATE TABLE IF NOT EXISTS synthesis_sources (
      run_id TEXT NOT NULL, source_run_id TEXT NOT NULL, alias TEXT NOT NULL, analysis_sha256 TEXT NOT NULL, created_at TEXT NOT NULL,
      PRIMARY KEY (run_id, source_run_id))""",
    # Consolidated workspaces: completed analyses of other projects linked (never copied or changed) into a workspace project
    # that holds copies of their documents; doc_map gives each original document ID's ID in the workspace.
    """CREATE TABLE IF NOT EXISTS workspace_links (
      workspace_id TEXT NOT NULL, source_run_id TEXT NOT NULL, source_project_id TEXT NOT NULL, analysis_sha256 TEXT NOT NULL,
      doc_map TEXT NOT NULL, created_by TEXT NOT NULL DEFAULT '', created_at TEXT NOT NULL,
      PRIMARY KEY (workspace_id, source_run_id))""",
]

# Friends mode only (never applied to the local app's database): invited users, their sessions, project ownership
# and the per-user analysis allowance.
FRIENDS_SCHEMA = """
CREATE TABLE IF NOT EXISTS users (
  id TEXT PRIMARY KEY,
  email TEXT NOT NULL UNIQUE,
  name TEXT NOT NULL DEFAULT '',
  created_at TEXT NOT NULL,
  disabled_at TEXT
);
CREATE TABLE IF NOT EXISTS invites (
  id TEXT PRIMARY KEY,
  user_id TEXT NOT NULL REFERENCES users(id),
  code_hash TEXT NOT NULL UNIQUE,
  created_at TEXT NOT NULL,
  expires_at TEXT NOT NULL,
  revoked_at TEXT,
  last_used_at TEXT,
  uses INTEGER NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS sessions (
  id TEXT PRIMARY KEY,
  user_id TEXT NOT NULL REFERENCES users(id),
  token_hash TEXT NOT NULL UNIQUE,
  created_at TEXT NOT NULL,
  expires_at TEXT NOT NULL,
  revoked_at TEXT
);
-- One row per paid analysis attempt: reserved before the request, then consumed, or refunded only when the
-- request was certainly not billed. Deleting a project never deletes these rows.
CREATE TABLE IF NOT EXISTS analysis_allowance (
  id TEXT PRIMARY KEY,
  user_id TEXT NOT NULL,
  run_id TEXT NOT NULL UNIQUE,
  status TEXT NOT NULL,
  note TEXT NOT NULL DEFAULT '',
  created_at TEXT NOT NULL,
  updated_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS allowance_user ON analysis_allowance(user_id, status);
-- Email sign-in: one row per personal-link visit. The browser holds a random token (only its hash is stored);
-- code_hash binds the 6-digit code to that token, so a copy of the database alone cannot be used to test codes.
CREATE TABLE IF NOT EXISTS login_challenges (
  id TEXT PRIMARY KEY,
  user_id TEXT NOT NULL REFERENCES users(id),
  invite_id TEXT NOT NULL REFERENCES invites(id),
  pending_hash TEXT NOT NULL UNIQUE,
  code_hash TEXT,
  created_at TEXT NOT NULL,
  expires_at TEXT NOT NULL,
  code_expires_at TEXT,
  sent_at TEXT,
  attempts INTEGER NOT NULL DEFAULT 0,
  consumed_at TEXT
);
-- Sign-in events for rate limits (code requests, wrong codes, invalid links), by account and by hashed address.
CREATE TABLE IF NOT EXISTS auth_events (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  kind TEXT NOT NULL,
  user_id TEXT,
  ip_hash TEXT,
  at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS auth_events_kind ON auth_events(kind, at);
"""
FRIENDS_MIGRATIONS = [
    "ALTER TABLE projects ADD COLUMN owner_id TEXT",
    "ALTER TABLE spend_ledger ADD COLUMN user_id TEXT",
    "CREATE INDEX IF NOT EXISTS projects_owner ON projects(owner_id)",
    # Email sign-in: how a session was created, and when it was last used (for the inactivity limit).
    "ALTER TABLE sessions ADD COLUMN method TEXT NOT NULL DEFAULT 'invite'",
    "ALTER TABLE sessions ADD COLUMN last_seen_at TEXT",
]

_lock = threading.Lock()
_initialised: set[str] = set()


def _restrict(path) -> None:
    """The database holds extracted document text and raw model responses: readable by the owner only."""
    try:
        os.chmod(path.parent, 0o700)
        for p in (path, path.with_name(path.name + "-wal"), path.with_name(path.name + "-shm")):
            if p.exists():
                os.chmod(p, 0o600)
    except OSError:
        pass


def now_iso() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def _connect() -> sqlite3.Connection:
    path = config.settings.db_path
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(path, timeout=30, check_same_thread=False)
    _restrict(path)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    conn.execute("PRAGMA journal_mode = WAL")
    key = str(path)
    if key not in _initialised:
        with _lock:
            conn.executescript(SCHEMA)
            if config.settings.friends_mode:
                conn.executescript(FRIENDS_SCHEMA)
            for stmt in MIGRATIONS + (FRIENDS_MIGRATIONS if config.settings.friends_mode else []):
                try:
                    conn.execute(stmt)
                except sqlite3.OperationalError:  # column already exists
                    pass
            conn.commit()
            _initialised.add(key)
    return conn


@contextmanager
def connect() -> Iterator[sqlite3.Connection]:
    conn = _connect()
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def dumps(v: Any) -> str:
    return json.dumps(v, ensure_ascii=False)


def loads(v: str | None, default: Any = None) -> Any:
    if v is None:
        return default
    return json.loads(v)


def row(r: sqlite3.Row | None) -> dict[str, Any] | None:
    return dict(r) if r is not None else None
