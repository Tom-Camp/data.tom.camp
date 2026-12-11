#!/bin/sh
# Check that a built image can import the app. The settings are placeholders:
# importing the app needs them but connects to nothing.
# Usage: scripts/check-image.sh IMAGE
set -eu

docker run --rm \
  -e ADMIN_SECRET_KEY=ci -e HASH_SALT=ci \
  -e POSTGRES_DB=ci -e POSTGRES_HOST=localhost -e POSTGRES_PASS=ci \
  -e POSTGRES_PORT=5432 -e POSTGRES_USER=ci \
  --entrypoint uv "$1" \
  run --frozen --no-dev python -c "import sys, app.main; print('Imported app.main on Python', sys.version)"

# Fail if a local env file (secrets) was copied into the image; see .dockerignore.
env_files=$(docker run --rm --entrypoint find "$1" /app -path /app/.venv -prune -o \
  \( -name '.env' -o -name '*.env' -o -name '.env.*' \) ! -name '.env.example' -print)
if [ -n "$env_files" ]; then
  echo "Image contains env files that may hold secrets:" >&2
  echo "$env_files" >&2
  exit 1
fi
echo "No env files in /app"
