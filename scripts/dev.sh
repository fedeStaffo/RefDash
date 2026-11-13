#!/usr/bin/env bash
# Launch backend (background) and frontend (foreground) together.
# Ctrl-C stops both cleanly.
set -euo pipefail
cd "$(dirname "$0")/.."

# Export .env so the frontend sees the auth configuration (LOCAL_AUTH,
# SUPABASE_*): Streamlit reads os.environ, it does not parse .env itself.
if [ -f .env ]; then set -a; . ./.env; set +a; fi

BACKEND_PORT="${BACKEND_PORT:-8000}"
export BACKEND_URL="http://localhost:${BACKEND_PORT}"

echo "==> Starting backend on :${BACKEND_PORT}…"
uv run uvicorn backend.app.main:app --host 0.0.0.0 --port "${BACKEND_PORT}" &
BACKEND_PID=$!

cleanup() {
  echo
  echo "==> Stopping backend (PID ${BACKEND_PID})…"
  kill "${BACKEND_PID}" 2>/dev/null || true
}
trap cleanup EXIT INT TERM

# Wait for the backend health endpoint to come up.
echo "==> Waiting for backend…"
for _ in $(seq 1 30); do
  if curl -sf "http://localhost:${BACKEND_PORT}/health" >/dev/null 2>&1; then
    echo "==> Backend ready."
    break
  fi
  sleep 0.5
done

echo "==> Starting Streamlit frontend…"
uv run streamlit run frontend/Home.py --server.port "${FRONTEND_PORT:-8501}"
