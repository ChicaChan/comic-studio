#!/usr/bin/env bash
# Local preview only. A fresh session key is generated for each launch.
set -euo pipefail
cd "$(dirname "$0")/.."
root="$PWD"
mkdir -p data/preview
export DATABASE_URL="sqlite+aiosqlite:///$root/data/preview/studio.db"
export ASSET_DIRECTORY="$root/data/preview/assets"
export TEXT_PROVIDER=mock IMAGE_PROVIDER=mock IMAGE_REFERENCE_MODE=off
export CHROMIUM_EXECUTABLE_PATH="${CHROMIUM_EXECUTABLE_PATH:-$root/data/tools/chromium}"
export SECRET_KEY="$(backend/.venv/bin/python -c 'import secrets; print(secrets.token_hex(32))')"
cd backend
.venv/bin/python -m alembic upgrade head
.venv/bin/python -m uvicorn app.main:app --host 127.0.0.1 --port 8000 &
api=$!
.venv/bin/python -m app.worker.main &
worker=$!
cd ../frontend
node node_modules/vite/bin/vite.js preview --host 127.0.0.1 --port 4173 --strictPort &
ui=$!
trap 'kill "$api" "$worker" "$ui" 2>/dev/null || true' EXIT
wait -n
