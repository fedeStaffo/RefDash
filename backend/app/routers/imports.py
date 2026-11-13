"""PDF import endpoint."""

from fastapi import APIRouter, Depends, File, HTTPException, UploadFile
from sqlmodel import Session

from backend.app import config, crud
from backend.app.auth import CurrentUser, get_current_user
from backend.app.database import get_session
from backend.app.parsing.pdf_parser import parse_pdf_bytes
from backend.app.schemas import ImportSummary

router = APIRouter(prefix="/api/import", tags=["import"])


@router.post("/pdf", response_model=ImportSummary)
async def import_pdf(
    file: UploadFile = File(...),
    session: Session = Depends(get_session),
    user: CurrentUser = Depends(get_current_user),
) -> ImportSummary:
    if not (file.filename or "").lower().endswith(".pdf"):
        raise HTTPException(status_code=400, detail="A PDF file is required")

    data = await file.read()

    # Quota: per-file size cap.
    max_bytes = config.settings.max_pdf_size_mb * 1024 * 1024
    if len(data) > max_bytes:
        raise HTTPException(
            status_code=413,
            detail=f"PDF too large (max {config.settings.max_pdf_size_mb} MB)",
        )

    # Quota: per-user uploads per day.
    if crud.count_uploads_today(session, user.id) >= config.settings.max_uploads_per_day:
        raise HTTPException(
            status_code=429,
            detail=f"Daily upload limit reached "
            f"(max {config.settings.max_uploads_per_day} per day)",
        )

    try:
        sheet = parse_pdf_bytes(data)
    except Exception as exc:  # noqa: BLE001 - surface parsing failures to the client
        raise HTTPException(status_code=422, detail=f"Could not parse PDF: {exc}") from exc
    if not sheet.matches:
        raise HTTPException(status_code=422, detail="No matches found in the PDF")

    try:
        summary = crud.import_sheet(session, user.id, sheet)
    except crud.QuotaExceeded as exc:
        raise HTTPException(status_code=413, detail=str(exc)) from exc
    except crud.IdentityConflict as exc:
        # Structured detail so the frontend can show a targeted message.
        raise HTTPException(
            status_code=409, detail={"code": exc.code, "message": str(exc)}
        ) from exc

    crud.log_import_event(session, user.id, file.filename, len(data), summary.imported)
    return summary
