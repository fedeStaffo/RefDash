#!/usr/bin/env bash
# Run the FastAPI backend (with autoreload) on port 8000.
set -euo pipefail
cd "$(dirname "$0")/.."

# Export .env so its values win over anything exported in the terminal
# (pydantic-settings gives real env vars precedence over the .env file).
if [ -f .env ]; then set -a; . ./.env; set +a; fi

PORT="${BACKEND_PORT:-8000}"
echo "==> FastAPI backend on http://localhost:${PORT} (docs: /docs)"
uv run uvicorn backend.app.main:app --reload --host 0.0.0.0 --port "${PORT}"
