#!/bin/sh
# Start the Arena in the mode chosen in Arena/server/.env (ARENA_MODE).
# Secrets arrive as files under /run/secrets, never as environment
# variables of the container.
set -eu

: "${ARENA_PUBLIC_ORIGIN:?ARENA_PUBLIC_ORIGIN is not set}"
set -- python -u /app/backend/server.py --host 0.0.0.0 --port 8876 \
  --database /data/board.sqlite3 --frontend-dir /app/public \
  --public-origin "$ARENA_PUBLIC_ORIGIN"

# Optional token for reading public GitHub data with a higher rate limit.
if [ -s /run/secrets/arena_github_token ]; then
  ARENA_GITHUB_TOKEN="$(cat /run/secrets/arena_github_token)"
  export ARENA_GITHUB_TOKEN
fi

case "${ARENA_MODE:-read-only}" in
  read-only)
    set -- "$@" --public-read-only ;;
  sign-in)
    [ -s /run/secrets/arena_github_client_id ] || { echo "ARENA_GITHUB_CLIENT_ID is not set" >&2; exit 1; }
    [ -s /run/secrets/arena_github_client_secret ] || { echo "ARENA_GITHUB_CLIENT_SECRET is not set" >&2; exit 1; }
    set -- "$@" --github-client-id-file /run/secrets/arena_github_client_id \
                --github-client-secret-file /run/secrets/arena_github_client_secret ;;
  *)
    echo "ARENA_MODE must be read-only or sign-in" >&2; exit 1 ;;
esac
exec "$@"
