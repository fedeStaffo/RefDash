#!/usr/bin/env bash
# Container entrypoint: run FastAPI on localhost (internal only) and Streamlit
# on the public $PORT. Used by the Dockerfile.
set -euo pipefail
cd "$(dirname "$0")/.."

# The frontend talks to the backend over the loopback interface inside the
# container — the API is never bound to a public address.
export BACKEND_URL="http://localhost:8000"

echo "==> Starting FastAPI (internal) on 127.0.0.1:8000…"
uv run uvicorn backend.app.main:app --host 127.0.0.1 --port 8000 &

# Best-effort wait for the backend to answer before launching the UI.
echo "==> Waiting for backend health…"
for _ in $(seq 1 30); do
  if uv run python -c "import httpx,sys; sys.exit(0 if httpx.get('http://localhost:8000/health').status_code==200 else 1)" 2>/dev/null; then
    echo "==> Backend ready."
    break
  fi
  sleep 0.5
done

echo "==> Starting Streamlit on 0.0.0.0:${PORT:-8501}…"
exec uv run streamlit run frontend/Home.py \
  --server.address 0.0.0.0 \
  --server.port "${PORT:-8501}" \
  --server.headless true
