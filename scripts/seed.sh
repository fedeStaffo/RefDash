#!/usr/bin/env bash
# Reset the local database and import the sample PDF so the dashboards have data.
# Usage: bash scripts/seed.sh [path/to/file.pdf]
set -euo pipefail
cd "$(dirname "$0")/.."

PDF_PATH="${1:-backend/tests/private_pdfs/scheda_tecnica.pdf}"
if [ ! -f "${PDF_PATH}" ]; then
  echo "Error: PDF not found: ${PDF_PATH}" >&2
  exit 1
fi

echo "==> Resetting local database…"
rm -f data/refdash.db

echo "==> Importing ${PDF_PATH} through the parser…"
uv run python - "${PDF_PATH}" <<'PY'
import sys

from backend.app.database import create_db_and_tables, engine
from backend.app.parsing.pdf_parser import parse_pdf_file
from backend.app import crud
from sqlmodel import Session

create_db_and_tables()
sheet = parse_pdf_file(sys.argv[1])
with Session(engine) as session:
    # "dev-user" matches the fixed identity used by DEV_AUTH_BYPASS.
    summary = crud.import_sheet(session, "dev-user", sheet)
print(
    f"Season {summary.season_label}: "
    f"{summary.imported} imported, {summary.updated} updated, "
    f"{summary.skipped} unchanged (of {summary.total_parsed} parsed)."
)
PY

echo "==> Seed complete. Start the app with: bash scripts/dev.sh"
