"""Shared pytest fixtures."""

from pathlib import Path

import pytest

# Real Schede Tecniche live in a gitignored folder (personal data). Tests that
# need them are skipped automatically when the files are absent (e.g. on CI or
# a fresh clone).
PRIVATE_PDFS = Path(__file__).parent / "private_pdfs"
SAMPLE_PDF = PRIVATE_PDFS / "scheda_tecnica.pdf"
SAMPLE_PDF_TUTOR = PRIVATE_PDFS / "scheda_tecnica_tutor.pdf"  # season with TU rows


@pytest.fixture
def sample_pdf_path() -> str:
    if not SAMPLE_PDF.exists():
        pytest.skip(f"PDF privato assente: {SAMPLE_PDF}")
    return str(SAMPLE_PDF)


@pytest.fixture
def sample_pdf_tutor_path() -> str:
    if not SAMPLE_PDF_TUTOR.exists():
        pytest.skip(f"PDF privato assente: {SAMPLE_PDF_TUTOR}")
    return str(SAMPLE_PDF_TUTOR)


def _fresh_db(tmp_path, monkeypatch, **settings_overrides):
    """Point config + engine at a fresh temporary SQLite database."""
    db_file = tmp_path / "test.db"
    monkeypatch.setenv("DATABASE_URL", f"sqlite:///{db_file}")

    import backend.app.config as config

    # Tests must not inherit auth toggles from the developer's real environment
    # (Settings reads os.environ, which may carry ambient SUPABASE_* / bypass
    # vars from the dev shell): force deterministic defaults unless a fixture
    # explicitly overrides them.
    settings_overrides.setdefault("dev_auth_bypass", False)
    settings_overrides.setdefault("local_auth", False)
    settings_overrides.setdefault("supabase_url", "")
    config.settings = config.Settings(**settings_overrides)
    from sqlmodel import create_engine

    import backend.app.database as database

    database.engine = create_engine(
        config.settings.database_url, connect_args={"check_same_thread": False}
    )
    return config


@pytest.fixture
def client(tmp_path, monkeypatch):
    """TestClient on a fresh DB with authentication overridden by a fake user.

    The authenticated user defaults to USER_A; tests can switch identity with
    ``client.app.state.current_user = USER_B`` to exercise per-user isolation.
    """
    from backend.app.auth import CurrentUser, get_current_user

    _fresh_db(tmp_path, monkeypatch)

    from fastapi.testclient import TestClient

    import backend.app.main as main

    main.app.state.current_user = CurrentUser(id="user-a", email="a@test.com")
    main.app.dependency_overrides[get_current_user] = lambda: main.app.state.current_user

    with TestClient(main.app) as test_client:
        yield test_client

    main.app.dependency_overrides.clear()


# Convenient fake identities for isolation tests.
def make_user(suffix: str):
    from backend.app.auth import CurrentUser

    return CurrentUser(id=f"user-{suffix}", email=f"{suffix}@test.com")


# Admin e-mail -> section mapping used by the admin fixtures/tests.
ADMIN_USERS_TEST = "ot.mc@test.com:MACERATA,ot.an@test.com:ANCONA"


@pytest.fixture
def admin_client(tmp_path, monkeypatch):
    """Like ``client`` but with ``ADMIN_USERS`` configured.

    ``get_current_user`` is overridden (swap identity via
    ``client.app.state.current_user``); ``get_current_admin`` is NOT — it is
    layered on top, so admin tests exercise the real admin_users_map lookup.
    """
    from backend.app.auth import CurrentUser, get_current_user

    _fresh_db(tmp_path, monkeypatch, admin_users=ADMIN_USERS_TEST)

    from fastapi.testclient import TestClient

    import backend.app.main as main

    main.app.state.current_user = CurrentUser(id="user-a", email="a@test.com")
    main.app.dependency_overrides[get_current_user] = lambda: main.app.state.current_user

    with TestClient(main.app) as test_client:
        yield test_client

    main.app.dependency_overrides.clear()


@pytest.fixture
def raw_client(tmp_path, monkeypatch):
    """TestClient with REAL auth enabled (no override).

    Configures a known JWT secret + allow-list so tests can mint tokens and
    verify signature/allow-list enforcement end-to-end.
    """
    _fresh_db(
        tmp_path,
        monkeypatch,
        supabase_jwt_secret="test-secret",
        allowed_emails="allowed@test.com",
    )

    from fastapi.testclient import TestClient

    import backend.app.main as main

    main.app.dependency_overrides.clear()
    with TestClient(main.app) as test_client:
        yield test_client


@pytest.fixture
def local_auth_client(tmp_path, monkeypatch):
    """TestClient with the local auth provider enabled and REAL auth (no override).

    The /auth/* endpoints are live and the data endpoints are gated by
    `get_current_user`, so tests exercise the full register → login → API flow.
    """
    _fresh_db(
        tmp_path,
        monkeypatch,
        local_auth=True,
        supabase_jwt_secret="test-secret",
        allowed_emails="user@test.it",
    )

    from fastapi.testclient import TestClient

    import backend.app.main as main
    from backend.app.routers import local_auth

    local_auth.reset_rate_limiter()
    main.app.dependency_overrides.clear()
    with TestClient(main.app) as test_client:
        yield test_client
    local_auth.reset_rate_limiter()
