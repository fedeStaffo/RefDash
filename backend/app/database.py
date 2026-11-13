"""Database engine and session helpers."""

from collections.abc import Iterator
from pathlib import Path

from sqlmodel import Session, SQLModel, create_engine

from backend.app.config import settings

# check_same_thread=False is required for SQLite under FastAPI/uvicorn workers;
# it is not a valid argument for other drivers (e.g. Postgres in production).
_connect_args = {"check_same_thread": False} if settings.database_url.startswith("sqlite") else {}
engine = create_engine(
    settings.database_url,
    echo=False,
    connect_args=_connect_args,
)


def create_db_and_tables() -> None:
    """Create the SQLite file (if needed) and all tables."""
    if settings.database_url.startswith("sqlite:///"):
        db_path = settings.database_url.replace("sqlite:///", "", 1)
        Path(db_path).parent.mkdir(parents=True, exist_ok=True)
    # Import models so they register on SQLModel.metadata before create_all.
    from backend.app import models  # noqa: F401

    SQLModel.metadata.create_all(engine)


def get_session() -> Iterator[Session]:
    """FastAPI dependency yielding a database session."""
    with Session(engine) as session:
        yield session
