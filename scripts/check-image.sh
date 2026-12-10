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
