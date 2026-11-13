"""FastAPI application entrypoint for RefDash."""

import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from backend.app import config
from backend.app.config import read_version, settings
from backend.app.database import create_db_and_tables
from backend.app.routers import (
    admin,
    data,
    imports,
    local_auth,
    matches,
    me,
    profile,
    seasons,
    stats,
)

log = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI):
    create_db_and_tables()
    if config.settings.local_auth and not config.settings.supabase_jwt_secret:
        raise RuntimeError("LOCAL_AUTH requires SUPABASE_JWT_SECRET as the dev signing secret")
    if config.settings.local_auth and config.settings.supabase_url:
        # SUPABASE_URL configured means the real secret is in play: leaving
        # /auth/register|login live would let anyone on the allow-list mint a
        # token trusted by this backend, bypassing Supabase entirely.
        raise RuntimeError(
            "LOCAL_AUTH cannot be enabled together with SUPABASE_URL — "
            "set LOCAL_AUTH=false when pointing at a real Supabase project"
        )
    if config.settings.local_auth and config.settings.dev_auth_bypass:
        log.warning("LOCAL_AUTH and DEV_AUTH_BYPASS are both enabled: the bypass wins")
    missing_admins = set(config.settings.admin_users_map) - config.settings.allowed_emails_set
    if missing_admins:
        log.warning(
            "ADMIN_USERS entries not in ALLOWED_EMAILS (they cannot log in): %s",
            ", ".join(sorted(missing_admins)),
        )
    yield


app = FastAPI(title="RefDash API", version=read_version(), lifespan=lifespan)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Local auth provider endpoints. Always mounted, but every route is gated at
# request time by `require_local_auth` (404 when LOCAL_AUTH is off) — a runtime
# `config.settings` lookup, so tests can toggle the provider per-fixture.
app.include_router(local_auth.router)

app.include_router(imports.router)
app.include_router(matches.router)
app.include_router(seasons.router)
app.include_router(profile.router)
app.include_router(stats.router)
app.include_router(data.router)
app.include_router(me.router)
app.include_router(admin.router)


@app.get("/health", tags=["health"])
def health() -> dict:
    return {"status": "ok"}
