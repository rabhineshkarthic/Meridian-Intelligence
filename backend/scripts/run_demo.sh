#!/usr/bin/env bash
# Start the Meridian shared demo on http://127.0.0.1:8787 (fictional data, live AI disabled).
# Builds the frontend, creates the isolated demo database if missing, and runs the demo server with an EMPTY
# environment (env -i), so no API key from your shell or backend/.env can reach it.
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/../.." && pwd)"
BACKEND="$ROOT/backend"
PORT="${MERIDIAN_DEMO_PORT:-8787}"

if [ ! -f "$BACKEND/demo_data/meridian.sqlite3" ]; then
  (cd "$BACKEND" && env -i HOME="$HOME" PATH="/usr/bin:/bin" .venv/bin/python scripts/make_demo_data.py)
fi
if [ "${SKIP_BUILD:-0}" != "1" ]; then
  (cd "$ROOT" && npm run build)
fi
cd "$BACKEND"
exec env -i HOME="$HOME" PATH="/usr/bin:/bin" LANG="${LANG:-en_US.UTF-8}" \
  MERIDIAN_DEMO_MODE=true MERIDIAN_DATA_DIR="$BACKEND/demo_data" MERIDIAN_DIST_DIR="$ROOT/dist" \
  .venv/bin/python -m app.demo_gateway --mode demo --port "$PORT"
