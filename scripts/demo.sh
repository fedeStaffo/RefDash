#!/usr/bin/env bash
# Seed the local database with demo data (2 sections, fake referees + admins)
# for presentations. Usage: bash scripts/demo.sh [--reset]
set -euo pipefail
cd "$(dirname "$0")/.."

uv run python -m backend.app.demo_seed "$@"
