#!/usr/bin/env bash
# Start the Options Lab backend (:8010) and frontend (:5180). Ctrl-C stops both.
set -euo pipefail
cd "$(dirname "$0")/.."

.venv/bin/uvicorn backend.app.main:app --port 8010 --reload --reload-dir backend &
BACK=$!
npm --prefix frontend run dev &
FRONT=$!

trap 'kill $BACK $FRONT 2>/dev/null; wait 2>/dev/null' EXIT INT TERM
wait
