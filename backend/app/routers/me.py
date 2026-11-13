"""Identity endpoint: tells the frontend who the caller is and their role."""

from fastapi import APIRouter, Depends

from backend.app.auth import CurrentUser, admin_section_for, get_current_user
from backend.app.schemas import MeRead

router = APIRouter(prefix="/api", tags=["me"])


@router.get("/me", response_model=MeRead)
def me(user: CurrentUser = Depends(get_current_user)) -> MeRead:
    section = admin_section_for(user.email)
    role = "admin" if section is not None else "referee"
    return MeRead(email=user.email, role=role, section=section)
