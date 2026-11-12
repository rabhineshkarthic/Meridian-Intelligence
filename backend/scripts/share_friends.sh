#!/usr/bin/env bash
# Open a protected Cloudflare Quick Tunnel to the running friends app, for named invitees only.
#   backend/scripts/share_friends.sh friend1@example.com friend2@example.com
# Two layers: the tunnel admits only these exact addresses (one-time PIN by email), then Meridian requires each
# person's own invite code (scripts/friends_admin.py invite). Ctrl+C stops the tunnel and the link stops working.
set -euo pipefail
PORT="${MERIDIAN_FRIENDS_PORT:-8788}"
[ "$#" -ge 1 ] || { echo "Usage: $0 email [email ...]"; exit 2; }

args=()
for e in "$@"; do
  if [[ ! "$e" =~ ^[A-Za-z0-9._%+-]+@[A-Za-z0-9-]+(\.[A-Za-z0-9-]+)*\.[A-Za-z]{2,}$ ]]; then
    echo "Refused: '$e' is not a single, exact email address (wildcards, domains and lists are not allowed)."; exit 2
  fi
  args+=(--allowed-mail "$e")
done

command -v cloudflared >/dev/null || { echo "cloudflared is not installed (brew install cloudflared)."; exit 1; }
# Capture first, then match: piping into grep -q makes cloudflared die of SIGPIPE, which pipefail reports as failure.
help="$(cloudflared tunnel --help 2>&1)" || true
[[ "$help" == *"--allowed-mail"* ]] || { echo "This cloudflared does not support --allowed-mail. Update it."; exit 1; }
[ ! -e "$HOME/.cloudflared/config.yml" ] && [ ! -e "$HOME/.cloudflared/config.yaml" ] || {
  echo "Refused: ~/.cloudflared/config.yml exists and could change what the tunnel exposes. Move it away first."; exit 1; }

# Only share a server that is the friends app and that refuses unauthenticated use.
me="$(curl -fsS "http://127.0.0.1:$PORT/api/auth/me")" || { echo "The friends app is not running on 127.0.0.1:$PORT. Start backend/scripts/run_friends.sh first."; exit 1; }
[[ "$me" == *'"mode":"friends"'* ]] || { echo "Refused: the server on port $PORT is not the friends app."; exit 1; }
for check in "GET /api/projects" "POST /api/projects/x/analysis" "GET /api/usage" "GET /api/config"; do
  m=${check%% *}; p=${check#* }
  code="$(curl -s -o /dev/null -w '%{http_code}' -X "$m" -H 'Content-Type: application/json' -H 'X-Email: someone@example.com' "http://127.0.0.1:$PORT$p")"
  [ "$code" = "401" ] || { echo "Refused: $m $p without signing in returned HTTP $code instead of 401."; exit 1; }
done

echo "Sharing the friends app with: $*"
exec cloudflared tunnel --url "http://127.0.0.1:$PORT" "${args[@]}" --no-autoupdate --management-diagnostics=false
