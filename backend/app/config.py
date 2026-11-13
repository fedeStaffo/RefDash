"""Application settings loaded from environment / .env file."""

import tomllib
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

from backend.app.models import normalize_section


def read_version() -> str:
    """Read the app version from pyproject.toml (single source of truth)."""
    pyproject = Path(__file__).resolve().parents[2] / "pyproject.toml"
    try:
        with open(pyproject, "rb") as fh:
            return tomllib.load(fh)["project"]["version"]
    except (OSError, KeyError):
        return "0.0.0"


class Settings(BaseSettings):
    """Backend configuration. Values can be overridden via environment variables."""

    database_url: str = "sqlite:///./data/refdash.db"
    cors_origins: list[str] = ["http://localhost:8501", "http://127.0.0.1:8501"]

    # --- Authentication (Supabase) ----------------------------------------
    supabase_url: str = ""
    # Shared HS256 secret used to verify Supabase-issued JWTs. Empty by
    # default so local/test runs work without Supabase configured.
    supabase_jwt_secret: str = ""
    # Comma-separated allow-list of e-mails permitted to use the app. Empty
    # means "deny everyone" in production; see `dev_auth_bypass` for local dev.
    allowed_emails: str = ""
    # Local-dev escape hatch: when true, the backend skips JWT verification and
    # treats every request as a fixed dev user. MUST stay false in production.
    dev_auth_bypass: bool = False
    # Local auth provider: when true, the backend exposes /auth/register,
    # /auth/login and /auth/refresh and issues Supabase-shaped JWTs signed with
    # `supabase_jwt_secret`, so the app works without Supabase (local dev).
    local_auth: bool = False
    # Comma-separated "email:SECTION" pairs mapping admin accounts (organi
    # tecnici) to the section whose data they may read. Admins have no own
    # matches; they must ALSO be listed in ALLOWED_EMAILS to log in.
    admin_users: str = ""

    # --- Per-user quotas (keep aggregate usage inside the free tier) -------
    max_pdf_size_mb: int = 5
    max_uploads_per_day: int = 20
    max_matches_per_user: int = 5000

    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    @property
    def allowed_emails_set(self) -> set[str]:
        """Normalised set of allow-listed e-mails (lower-cased, stripped)."""
        return {e.strip().lower() for e in self.allowed_emails.split(",") if e.strip()}

    @property
    def admin_users_map(self) -> dict[str, str]:
        """Admin e-mail (lower) -> section (upper) parsed from ``admin_users``.

        Entries without an ``email:SECTION`` shape are silently skipped.
        """
        mapping: dict[str, str] = {}
        for entry in self.admin_users.split(","):
            email, _, section = entry.partition(":")
            if email.strip() and section.strip():
                mapping[email.strip().lower()] = normalize_section(section)
        return mapping


settings = Settings()
