"""Demo seeding for local presentations (LOCAL_AUTH mode).

Fills the local SQLite DB with two sections of fake referees (local-auth
accounts + profiles + realistic matches) and one admin account per section,
so demos can show both the referee and the admin experience. Deterministic
output (fixed RNG seed). Refuses to run against anything but SQLite.

Usage: uv run python -m backend.app.demo_seed [--reset]
"""

import argparse
import sys
import uuid
from datetime import date, timedelta
from decimal import Decimal
from pathlib import Path
from random import Random

import bcrypt
from sqlmodel import Session, select

from backend.app import config, crud
from backend.app.database import create_db_and_tables, engine
from backend.app.models import (
    Leg,
    LocalUser,
    Match,
    MatchStatus,
    RefereeProfile,
    Role,
    normalize_section,
)
from backend.app.parsing import normalize

DEMO_PASSWORD = "refdash-demo1"
DEMO_DOMAIN = "demo.refdash.test"
SEASONS = ("2024/2025", "2025/2026")

# Referees per section. Elena Baldoni is the "transferred" case: her profile
# says ANCONA but her 2024/2025 matches are stamped MACERATA, showing that
# history stays attributed to the section where it happened.
SECTIONS: dict[str, list[str]] = {
    "MACERATA": [
        "Luca Marini",
        "Giulia Santoni",
        "Marco Pellegrini",
        "Sara Ricci",
        "Andrea Compagnucci",
    ],
    "ANCONA": [
        "Paolo Giacchetti",
        "Elena Baldoni",
        "Francesco Duranti",
        "Chiara Moretti",
    ],
}
TRANSFERRED = "Elena Baldoni"
TRANSFERRED_OLD_SECTION = "MACERATA"

# (category, code, min €, max €)
CATEGORIES = (
    ("ECCELLENZA", "EC", 60, 95),
    ("PROMOZIONE", "PR", 45, 75),
    ("PRIMA CATEGORIA", "1C", 35, 60),
    ("SECONDA CATEGORIA", "2C", 25, 50),
    ("JUNIORES REGIONALE", "JR", 20, 40),
    ("ALLIEVI", "AL", 15, 30),
)

TEAMS = (
    "ATLETICO VALLEVERDE",
    "SPORTING COLLEALTO",
    "REAL PIANOBELLO",
    "UNION FONTEROSSA",
    "VIRTUS MONTECHIARO",
    "POLISPORTIVA ROCCAFORTE",
    "AURORA CASTELNUOVO",
    "FORTITUDO SAN LORENZO",
    "OLIMPIA BORGOMARE",
    "JUVENTINA PRATOLUNGO",
    "DINAMO VILLAFRANCA",
    "LIBERTAS POGGIOALTO",
    "STELLA AZZURRA",
    "AMATORI RIVABELLA",
    "PRO CERRETELLO",
    "UNITED SANTA LUCIA",
)

# Weighted on-field roles: mostly centre referee.
ROLE_POOL = (Role.AR,) * 6 + (Role.AA1,) * 3 + (Role.AA2,) * 2


def _email(full_name: str) -> str:
    return f"{full_name.lower().replace(' ', '.')}@{DEMO_DOMAIN}"


def _admin_email(section: str) -> str:
    return f"ot.{section.lower()}@{DEMO_DOMAIN}"


def _season_match_date(rng: Random, season_label: str) -> date:
    """A plausible date inside the season (Sep..May)."""
    start_year = int(season_label.split("/")[0])
    month = rng.choice((9, 10, 11, 12, 1, 2, 3, 4, 5))
    year = start_year if month >= 9 else start_year + 1
    return date(year, month, rng.randint(1, 28))


def _make_matches(
    rng: Random, session: Session, owner_id: str, season_label: str, section: str
) -> int:
    season = crud.get_or_create_season(session, owner_id, season_label)
    used_keys: set[str] = set()
    count = rng.randint(15, 25)
    for i in range(count):
        category, code, low, high = rng.choice(CATEGORIES)
        match_date = _season_match_date(rng, season_label)
        role = rng.choice(ROLE_POOL)
        home, away = rng.sample(TEAMS, 2)
        leg = Leg.A if match_date.month >= 9 else Leg.R
        matchday = rng.randint(1, 15)

        occurrence = 0
        while True:
            natural_key = normalize.make_natural_key(
                season_label, match_date, role, code, matchday, leg, home, away, occurrence
            )
            if natural_key not in used_keys:
                used_keys.add(natural_key)
                break
            occurrence += 1

        # ~10% appointments without a declared amount (NOT_APPLICABLE).
        declared = None if rng.random() < 0.10 else Decimal(rng.randint(low, high))
        received = declared is not None and rng.random() < 0.55
        received_date = match_date + timedelta(days=rng.randint(20, 90)) if received else None
        received_amount = None
        if received and rng.random() < 0.15:
            received_amount = declared - Decimal(5)  # occasionally differs

        session.add(
            Match(
                owner_id=owner_id,
                season_id=season.id,
                natural_key=natural_key,
                role=role,
                match_date=match_date,
                category=category,
                category_code=code,
                matchday=matchday,
                leg=leg,
                home_team=home,
                away_team=away,
                result=f"{rng.randint(0, 4)} - {rng.randint(0, 4)}",
                status=MatchStatus.PLAYED,
                declared_amount=declared,
                reimbursement_received=received,
                received_date=received_date,
                received_amount=received_amount,
                # Private notes on some rows: the admin must never see these.
                notes="Nota privata demo" if i % 7 == 0 else None,
                section=normalize_section(section),
            )
        )
    return count


def seed(session: Session) -> dict[str, int]:
    """Populate the DB with demo users/profiles/matches. Deterministic."""
    rng = Random(20260717)
    # One bcrypt hash shared by every demo account (same password anyway;
    # hashing once keeps seeding fast).
    password_hash = bcrypt.hashpw(DEMO_PASSWORD.encode(), bcrypt.gensalt()).decode()

    users = matches = 0
    for section, names in SECTIONS.items():
        for index, full_name in enumerate(names):
            owner_id = str(uuid.uuid4())
            session.add(
                LocalUser(id=owner_id, email=_email(full_name), password_hash=password_hash)
            )
            # A couple of dirty section strings to exercise normalization.
            profile_section = f" {section.title()} " if index == 1 else section
            # Deterministic anagraphics so the admin directory (age filter,
            # medical-cert expiry, contacts) has data to show in demos.
            birth_date = date(1978 + rng.randint(0, 27), rng.randint(1, 12), rng.randint(1, 28))
            session.add(
                RefereeProfile(
                    owner_id=owner_id,
                    full_name=full_name,
                    section=profile_section,
                    qualification="ARBITRO EFFETTIVO",
                    seniority=rng.randint(1, 20),
                    birth_date=birth_date,
                    medical_cert_expiry=date.today() + timedelta(days=rng.randint(-20, 340)),
                    email=_email(full_name),
                    # Unassignable "000" prefix: demo numbers must never hit real people.
                    phone=f"+39 000 {rng.randint(0, 9)}{rng.randint(100000, 999999)}",
                )
            )
            users += 1
            for season_label in SEASONS:
                match_section = section
                if full_name == TRANSFERRED and season_label == SEASONS[0]:
                    match_section = TRANSFERRED_OLD_SECTION
                matches += _make_matches(rng, session, owner_id, season_label, match_section)

        # Section admin: local account only — no profile, no matches.
        session.add(
            LocalUser(
                id=str(uuid.uuid4()), email=_admin_email(section), password_hash=password_hash
            )
        )
        users += 1

    session.commit()
    return {"users": users, "matches": matches, "sections": len(SECTIONS)}


def _print_instructions() -> None:
    referee_emails = [_email(name) for names in SECTIONS.values() for name in names]
    admin_emails = [_admin_email(section) for section in SECTIONS]
    admin_users = ",".join(f"{_admin_email(s)}:{s}" for s in SECTIONS)

    print("\nDemo accounts (shared password: " + DEMO_PASSWORD + ")")
    for section, names in SECTIONS.items():
        print(f"\n  Section {section}")
        print(f"    admin:   {_admin_email(section)}")
        for name in names:
            extra = "  (transferred: 2024/2025 history in MACERATA)" if name == TRANSFERRED else ""
            print(f"    referee: {_email(name)}{extra}")

    print("\nLines to add to .env for the demo:\n")
    print("LOCAL_AUTH=true")
    print("SUPABASE_JWT_SECRET=dev-demo-secret")
    print("DEV_AUTH_BYPASS=false")
    print(f"ALLOWED_EMAILS={','.join(referee_emails + admin_emails)}")
    print(f"ADMIN_USERS={admin_users}")
    print("\nThen: bash scripts/dev.sh")


def main() -> int:
    parser = argparse.ArgumentParser(description="Seed the local DB with demo data.")
    parser.add_argument("--reset", action="store_true", help="delete the SQLite file first")
    args = parser.parse_args()

    db_url = config.settings.database_url
    if not db_url.startswith("sqlite"):
        print(f"Refused: DATABASE_URL is not SQLite ({db_url}). Never seed a real DB.")
        return 1

    if args.reset:
        db_path = Path(db_url.removeprefix("sqlite:///"))
        if db_path.exists():
            db_path.unlink()
            print(f"==> Removed database: {db_path}")

    create_db_and_tables()
    with Session(engine) as session:
        existing = session.exec(
            select(LocalUser).where(LocalUser.email == _admin_email(next(iter(SECTIONS))))
        ).first()
        if existing is not None:
            print("DB already holds demo data: rerun with --reset to start from scratch.")
            return 1
        counts = seed(session)

    print(
        f"==> Demo seed complete: {counts['users']} accounts, "
        f"{counts['matches']} matches across {counts['sections']} sections."
    )
    _print_instructions()
    return 0


if __name__ == "__main__":
    sys.exit(main())
