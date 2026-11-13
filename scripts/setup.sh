#!/usr/bin/env bash
# Create the UV-managed virtual environment and install all dependencies.
set -euo pipefail
cd "$(dirname "$0")/.."

if ! command -v uv >/dev/null 2>&1; then
  echo "Error: 'uv' is not installed. See https://docs.astral.sh/uv/" >&2
  exit 1
fi

echo "==> Creating venv and installing dependencies (incl. dev)…"
uv sync

if [ ! -f .env ]; then
  cp .env.example .env
  echo "==> Created .env from .env.example"
fi

echo "==> Setup complete. Start everything with: bash scripts/dev.sh"
