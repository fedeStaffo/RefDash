#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."

echo "==> Ruff (lint)…"
uv run ruff check .

echo "==> Ruff (format check)…"
uv run ruff format --check .
