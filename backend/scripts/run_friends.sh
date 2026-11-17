#!/usr/bin/env bash
# Start the Meridian Intelligence team workspace on http://127.0.0.1:8788 (real Claude Haiku 5.5 analyses, shared library,
# no limit on the number of analyses; the per-analysis cap, team budget and overall safeguard still apply).
# MERIDIAN_TEAM_WORKSPACE=false restores private per-member projects (rollback switch).
# MERIDIAN_FRIENDS_DIST=<folder> serves a separately built frontend (so a rebuild never changes the demo on :8787).
# MERIDIAN_EMAIL_OTP=true: email sign-in (link + 6-digit code); mail settings come from backend/.env (MERIDIAN_SMTP_*).
# MERIDIAN_TEAM_WORKFLOW=true: modular workflow for team analyses (default false = single-pass only; set false again to roll back).
# MERIDIAN_TRUST_LOCAL_PROXY=true: behind Tailscale Funnel, rate-limit by the visitor address the local proxy reports.
# MERIDIAN_TEAM_ADMINS: comma-separated admin emails. Passed through when set in the shell; otherwise read from backend/.env.
# Runs with an otherwise EMPTY environment (env -i); the API key is read from backend/.env by the backend only.
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/../.." && pwd)"
BACKEND="$ROOT/backend"
PORT="${MERIDIAN_FRIENDS_PORT:-8788}"

# A release folder can run against the team data of another checkout: MERIDIAN_FRIENDS_DATA (team data folder),
# MERIDIAN_PEER_LEDGER (the local app's database, for the overall safeguard) and MERIDIAN_SPEND_LOCK (the lock file both
# apps share). Defaults: this checkout's own folders.
DATA="${MERIDIAN_FRIENDS_DATA:-$BACKEND/friends_data}"
[ -f "$DATA/meridian.sqlite3" ] || { echo "Create the friends database first: cd backend && .venv/bin/python scripts/friends_admin.py init"; exit 1; }
if [ "${SKIP_BUILD:-0}" != "1" ]; then
  (cd "$ROOT" && npm run build)
fi
cd "$BACKEND"
exec env -i HOME="$HOME" PATH="/usr/bin:/bin" LANG="${LANG:-en_US.UTF-8}" \
  MERIDIAN_FRIENDS_MODE=true MERIDIAN_DATA_DIR="$DATA" MERIDIAN_DIST_DIR="${MERIDIAN_FRIENDS_DIST:-$ROOT/dist}" \
  ${MERIDIAN_PEER_LEDGER:+MERIDIAN_PEER_LEDGER="$MERIDIAN_PEER_LEDGER"} ${MERIDIAN_SPEND_LOCK:+MERIDIAN_SPEND_LOCK="$MERIDIAN_SPEND_LOCK"} \
  MERIDIAN_TEAM_WORKSPACE="${MERIDIAN_TEAM_WORKSPACE:-true}" ${MERIDIAN_TEAM_ADMINS:+MERIDIAN_TEAM_ADMINS="$MERIDIAN_TEAM_ADMINS"} \
  MERIDIAN_EMAIL_OTP="${MERIDIAN_EMAIL_OTP:-false}" MERIDIAN_TRUST_LOCAL_PROXY="${MERIDIAN_TRUST_LOCAL_PROXY:-false}" MERIDIAN_TEAM_WORKFLOW="${MERIDIAN_TEAM_WORKFLOW:-false}" \
  .venv/bin/python -m app.demo_gateway --mode friends --port "$PORT"
