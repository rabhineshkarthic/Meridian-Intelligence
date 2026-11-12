#!/usr/bin/env bash
# Open a protected Cloudflare Quick Tunnel to the running shared demo, for named invitees only.
#   backend/scripts/share_demo.sh friend1@example.com friend2@example.com
# Only exact email addresses are accepted (no wildcard domains). The tunnel runs in the foreground:
# press Ctrl+C to stop it, and the link stops working.
set -euo pipefail
PORT="${MERIDIAN_DEMO_PORT:-8787}"
[ "$#" -ge 1 ] || { echo "Usage: $0 email [email ...]"; exit 2; }

args=()
for e in "$@"; do
  if [[ ! "$e" =~ ^[A-Za-z0-9._%+-]+@[A-Za-z0-9-]+(\.[A-Za-z0-9-]+)*\.[A-Za-z]{2,}$ ]]; then
    echo "Refused: '$e' is not a single, exact email address (wildcards, domains and lists are not allowed)."; exit 2
  fi
  args+=(--allowed-mail "$e")
done

command -v cloudflared >/dev/null || { echo "cloudflared is not installed (brew install cloudflared)."; exit 1; }
cloudflared tunnel --help 2>&1 | grep -q -- "--allowed-mail" || { echo "This cloudflared does not support --allowed-mail. Update it."; exit 1; }
[ ! -e "$HOME/.cloudflared/config.yml" ] && [ ! -e "$HOME/.cloudflared/config.yaml" ] || {
  echo "Refused: ~/.cloudflared/config.yml exists and could change what the tunnel exposes. Move it away first."; exit 1; }

# Only share a server that is the demo: demo mode on, no AI configured, paid route denied.
cfg="$(curl -fsS "http://127.0.0.1:$PORT/api/config")" || { echo "The demo is not running on 127.0.0.1:$PORT. Start backend/scripts/run_demo.sh first."; exit 1; }
echo "$cfg" | grep -q '"demoMode":true' && echo "$cfg" | grep -q '"aiConfigured":false' || { echo "Refused: the server on port $PORT is not the shared demo."; exit 1; }
code="$(curl -s -o /dev/null -w '%{http_code}' -X POST -H 'Content-Type: application/json' -d '{}' "http://127.0.0.1:$PORT/api/projects/x/analysis")"
[ "$code" = "403" ] || { echo "Refused: the analysis endpoint is not denied (HTTP $code)."; exit 1; }

echo "Sharing the demo with: $*"
exec cloudflared tunnel --url "http://127.0.0.1:$PORT" "${args[@]}" --no-autoupdate --management-diagnostics=false
