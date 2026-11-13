"""Local auth provider: register/login/refresh without Supabase.

Active only when `LOCAL_AUTH=true`. Issues HS256 JWTs with the same claims as
Supabase user tokens (`sub`, `email`, `aud`/`role` = "authenticated"), signed
with `SUPABASE_JWT_SECRET`, so `get_current_user` verifies both providers
through a single code path. Responses mirror the GoTrue session shape so the
frontend stores them with the same `_store_session()` used for Supabase.

Security notes (see SECURITY_AUDIT.md):
- password policy is enforced server-side (schema: 8..72 chars);
- the allow-list applies at registration time (same 403 as the data gate);
- login failures return one generic 401 (no user enumeration) and are
  rate-limited per e-mail (finding #12);
- refresh tokens are opaque, stored hashed, and rotated on every use.
"""

import hashlib
import secrets
import time
import uuid
from datetime import timedelta

import bcrypt
import jwt
from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import update
from sqlalchemy.exc import IntegrityError
from sqlmodel import Session, select

from backend.app import config
from backend.app.database import get_session
from backend.app.models import LocalRefreshToken, LocalUser, utcnow_naive
from backend.app.schemas import AuthLoginRequest, AuthRefreshRequest, AuthRegisterRequest

router = APIRouter(prefix="/auth", tags=["auth"])

ACCESS_TOKEN_TTL = timedelta(hours=1)
REFRESH_TOKEN_TTL = timedelta(days=14)

_GENERIC_LOGIN_ERROR = "Invalid credentials"
_NOT_AUTHORISED = "This account is not authorised to use RefDash"

# --- Minimal in-memory rate limiter (per normalised e-mail) -----------------
# Single-process by design (uvicorn runs one worker); enough to blunt
# brute-force on these public endpoints without new dependencies.

_MAX_ATTEMPTS = 10
_WINDOW_SECONDS = 300.0
# Above this many tracked e-mails, expired buckets are swept eagerly so a
# stream of unique e-mails cannot grow the dict beyond one rate window.
_SWEEP_THRESHOLD = 1024
_attempts: dict[str, list[float]] = {}


def reset_rate_limiter() -> None:
    """Clear all recorded attempts (test isolation helper)."""
    _attempts.clear()


def _check_rate_limit(email: str) -> None:
    now = time.monotonic()
    recent = [t for t in _attempts.get(email, []) if now - t < _WINDOW_SECONDS]
    if recent:
        _attempts[email] = recent
    else:
        _attempts.pop(email, None)
    if len(_attempts) > _SWEEP_THRESHOLD:
        expired = [
            key
            for key, stamps in _attempts.items()
            if all(now - t >= _WINDOW_SECONDS for t in stamps)
        ]
        for key in expired:
            del _attempts[key]
    if len(recent) >= _MAX_ATTEMPTS:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="Too many attempts, retry later",
        )


def _record_attempt(email: str) -> None:
    _attempts.setdefault(email, []).append(time.monotonic())


def _clear_attempts(email: str) -> None:
    _attempts.pop(email, None)


# --- Gate: the whole router only exists when the provider is enabled --------


def require_local_auth() -> None:
    """404 unless LOCAL_AUTH is on; 500 if on but missing its signing secret.

    Runtime lookup (config.settings.X) so tests can toggle the provider by
    reassigning `config.settings` — same convention as `get_current_user`.
    """
    if not config.settings.local_auth:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Not found")
    if not config.settings.supabase_jwt_secret:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="LOCAL_AUTH requires SUPABASE_JWT_SECRET as the dev signing secret",
        )


# --- Helpers -----------------------------------------------------------------


def _normalise(email: str) -> str:
    return email.strip().lower()


def _hash_refresh(raw_token: str) -> str:
    return hashlib.sha256(raw_token.encode("utf-8")).hexdigest()


def _issue_session(session: Session, user: LocalUser) -> dict:
    """Create a GoTrue-shaped session: Supabase-compatible JWT + rotated refresh."""
    now = utcnow_naive()
    access_token = jwt.encode(
        {
            "sub": user.id,
            "email": user.email,
            "aud": "authenticated",
            "role": "authenticated",
            "iat": now,
            "exp": now + ACCESS_TOKEN_TTL,
        },
        config.settings.supabase_jwt_secret,
        algorithm="HS256",
    )
    raw_refresh = secrets.token_urlsafe(48)
    session.add(
        LocalRefreshToken(
            token_hash=_hash_refresh(raw_refresh),
            user_id=user.id,
            expires_at=now + REFRESH_TOKEN_TTL,
        )
    )
    session.commit()
    return {
        "access_token": access_token,
        "refresh_token": raw_refresh,
        "expires_in": int(ACCESS_TOKEN_TTL.total_seconds()),
        "user": {"email": user.email},
    }


# --- Endpoints ---------------------------------------------------------------


@router.post("/register", dependencies=[Depends(require_local_auth)])
def register(data: AuthRegisterRequest, session: Session = Depends(get_session)) -> dict:
    email = _normalise(data.email)
    _check_rate_limit(email)
    _record_attempt(email)

    if email not in config.settings.allowed_emails_set:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=_NOT_AUTHORISED)

    password_hash = bcrypt.hashpw(data.password.encode("utf-8"), bcrypt.gensalt())
    user = LocalUser(id=str(uuid.uuid4()), email=email, password_hash=password_hash.decode())
    session.add(user)
    try:
        session.commit()
    except IntegrityError:
        session.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT, detail="E-mail already registered"
        ) from None
    session.refresh(user)

    _clear_attempts(email)
    return _issue_session(session, user)


@router.post("/login", dependencies=[Depends(require_local_auth)])
def login(data: AuthLoginRequest, session: Session = Depends(get_session)) -> dict:
    email = _normalise(data.email)
    _check_rate_limit(email)

    user = session.exec(select(LocalUser).where(LocalUser.email == email)).first()
    # Verify against a throwaway hash when the user is unknown so both failure
    # modes take comparable time (no timing-based enumeration).
    reference_hash = (
        user.password_hash.encode()
        if user
        else bcrypt.hashpw(b"timing-equalisation-placeholder", bcrypt.gensalt())
    )
    try:
        password_ok = bcrypt.checkpw(data.password.encode("utf-8"), reference_hash)
    except ValueError:
        password_ok = False

    if user is None or not password_ok:
        _record_attempt(email)
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail=_GENERIC_LOGIN_ERROR)

    _clear_attempts(email)
    return _issue_session(session, user)


@router.post("/refresh", dependencies=[Depends(require_local_auth)])
def refresh(data: AuthRefreshRequest, session: Session = Depends(get_session)) -> dict:
    presented_hash = _hash_refresh(data.refresh_token)
    token_row = session.exec(
        select(LocalRefreshToken).where(LocalRefreshToken.token_hash == presented_hash)
    ).first()
    if token_row is None or token_row.revoked or token_row.expires_at <= utcnow_naive():
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid or expired refresh token"
        )

    user = session.get(LocalUser, token_row.user_id)
    if user is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid or expired refresh token"
        )

    # Rotation: the presented token is single-use. Conditional update so two
    # concurrent presentations of the same token cannot both pass the revoked
    # check above (double-spend).
    result = session.execute(
        update(LocalRefreshToken)
        .where(LocalRefreshToken.id == token_row.id, LocalRefreshToken.revoked.is_(False))
        .values(revoked=True)
    )
    session.commit()
    if result.rowcount != 1:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid or expired refresh token"
        )
    return _issue_session(session, user)
