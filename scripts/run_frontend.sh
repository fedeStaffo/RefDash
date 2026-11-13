#!/usr/bin/env bash
# Run the Streamlit frontend on port 8501.
set -euo pipefail
cd "$(dirname "$0")/.."

# Export .env so the frontend sees the auth configuration (LOCAL_AUTH,
# SUPABASE_*): Streamlit reads os.environ, it does not parse .env itself.
if [ -f .env ]; then set -a; . ./.env; set +a; fi

export BACKEND_URL="${BACKEND_URL:-http://localhost:8000}"
PORT="${FRONTEND_PORT:-8501}"
echo "==> Streamlit frontend on http://localhost:${PORT} (backend: ${BACKEND_URL})"
uv run streamlit run frontend/Home.py --server.port "${PORT}"
