"""Authentication: verify Supabase JWTs and enforce the e-mail allow-list.

The frontend logs the user in against Supabase Auth and forwards the resulting
access token as `Authorization: Bearer <jwt>`. Every protected endpoint depends
on `get_current_user`, which:

1. verifies the token signature/expiry against the shared Supabase JWT secret;
2. extracts the user id (`sub`) and e-mail;
3. rejects any e-mail that is not in the owner-controlled allow-list.

Data is then scoped to `CurrentUser.id` throughout the CRUD layer.
"""

import logging
from dataclasses import dataclass

import jwt
from fastapi import Depends, Header, HTTPException, status
from jwt import PyJWKClient

from backend.app import config

log = logging.getLogger(__name__)

_jwks_client: PyJWKClient | None = None


def _get_jwks_client(supabase_url: str) -> PyJWKClient:
    global _jwks_client
    if _jwks_client is None:
        uri = f"{supabase_url.rstrip('/')}/auth/v1/.well-known/jwks.json"
        _jwks_client = PyJWKClient(uri, cache_jwk_set=True)
    return _jwks_client


@dataclass(frozen=True)
class CurrentUser:
    id: str
    email: str


@dataclass(frozen=True)
class CurrentAdmin:
    """An authenticated section admin (organo tecnico) and their section."""

    id: str
    email: str
    section: str  # normalized: stripped + upper-cased


def admin_section_for(email: str) -> str | None:
    """Section this e-mail administers, or None (runtime settings lookup)."""
    return config.settings.admin_users_map.get(email.strip().lower())


def _dev_user() -> CurrentUser:
    return CurrentUser(id="dev-user", email="dev@local")


def _bearer_token(authorization: str | None) -> str:
    if not authorization or not authorization.lower().startswith("bearer "):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Missing bearer token",
            headers={"WWW-Authenticate": "Bearer"},
        )
    return authorization.split(" ", 1)[1].strip()


def get_current_user(authorization: str | None = Header(default=None)) -> CurrentUser:
    """FastAPI dependency returning the authenticated, allow-listed user."""
    # Local-dev escape hatch — never enable in production.
    if config.settings.dev_auth_bypass:
        return _dev_user()

    token = _bearer_token(authorization)
    if not config.settings.supabase_jwt_secret:
        # Misconfiguration: refuse rather than silently trust the token.
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Auth is not configured (missing SUPABASE_JWT_SECRET)",
        )

    try:
        try:
            # Try HS256 first using the shared JWT secret.
            payload = jwt.decode(
                token,
                config.settings.supabase_jwt_secret,
                algorithms=["HS256"],
                options={"verify_aud": False},
            )
        except jwt.InvalidAlgorithmError as alg_exc:
            # Token uses an asymmetric algorithm (RS256/ES256) — verify via JWKS.
            if not config.settings.supabase_url:
                raise HTTPException(
                    status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                    detail="SUPABASE_URL not configured for asymmetric JWT verification",
                ) from alg_exc
            client = _get_jwks_client(config.settings.supabase_url)
            signing_key = client.get_signing_key_from_jwt(token)
            payload = jwt.decode(
                token,
                signing_key.key,
                algorithms=["RS256", "ES256"],
                options={"verify_aud": False},
            )
    except jwt.PyJWTError as exc:
        log.error("JWT decode failed: %s: %s", type(exc).__name__, exc)
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or expired token",
            headers={"WWW-Authenticate": "Bearer"},
        ) from exc

    user_id = payload.get("sub")
    email = (payload.get("email") or "").strip().lower()
    if not user_id or not email:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED, detail="Token missing subject/e-mail"
        )

    if email not in config.settings.allowed_emails_set:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="This account is not authorised to use RefDash",
        )

    return CurrentUser(id=user_id, email=email)


def get_current_admin(user: CurrentUser = Depends(get_current_user)) -> CurrentAdmin:
    """FastAPI dependency for admin-only endpoints (403 for non-admins).

    Layered on ``get_current_user`` so the admin role is derived from the
    ``ADMIN_USERS`` config, never from the token. In bypass mode the fixed dev
    user is a plain referee unless ``ADMIN_USERS`` maps ``dev@local``.
    """
    section = admin_section_for(user.email)
    if section is None:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Admin access required")
    return CurrentAdmin(id=user.id, email=user.email, section=section)
