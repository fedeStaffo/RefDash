# RefDash Backend — API Routes & Internals

Technical reference for the FastAPI backend (`backend/app/`). The UI is Italian, but all code
identifiers and this document are in English, per repo convention.

- [Overview](#overview)
- [Authentication](#authentication)
- [Data model](#data-model)
- [Routes](#routes)
  - [Public](#public-routes)
  - [Local auth provider](#local-auth-provider-authpublic-gated-by-local_authtrue)
  - [Identity](#identity)
  - [Import](#import)
  - [Matches](#matches)
  - [Seasons](#seasons)
  - [Profile](#profile)
  - [Stats (per-user)](#stats-per-user)
  - [Data management](#data-management)
  - [Admin (section-wide)](#admin-section-wide)
- [PDF import pipeline](#pdf-import-pipeline)
- [Reimbursement state derivation](#reimbursement-state-derivation)
- [Admin layer & privacy model](#admin-layer--privacy-model)
- [Quotas](#quotas)
- [Configuration](#configuration)
- [Startup behaviour](#startup-behaviour)
- [Error conventions](#error-conventions)

## Overview

The backend is a FastAPI app (`backend/app/main.py`) that parses Italian referee season sheets
("Schede Tecniche") into a per-user match database and serves aggregate statistics. It is
consumed exclusively by the Streamlit frontend over HTTP; in production the API listens on
`127.0.0.1` inside the container and is never publicly exposed — only Streamlit is.

```
routers/    HTTP endpoints (thin: validate, delegate, map errors)
auth.py     JWT verification + e-mail allow-list + admin gate
parsing/    PDF extraction (pdfplumber) + Italian-text normalisation
crud.py     owner-scoped DB operations + quota checks
crud_admin.py  cross-owner READ-ONLY section queries (admin endpoints only)
stats_common.py  reimbursement-state helpers + shared aggregate_by_* functions
models.py   SQLModel tables + enums
schemas.py  Pydantic request/response models
database.py engine factory (SQLite dev / Postgres prod), get_session dependency
config.py   pydantic-settings Settings (env / .env)
```

Storage is SQLite locally and Supabase Postgres in production. There are no migrations:
`SQLModel.metadata.create_all()` runs at startup (lifespan), so schema changes are additive/manual.

## Authentication

Every endpoint except `/health` and (when enabled) `/auth/*` depends on
`auth.get_current_user`, which:

1. Extracts the `Authorization: Bearer <jwt>` token (401 if missing).
2. Verifies the signature: HS256 against the shared `SUPABASE_JWT_SECRET` first; if the token
   uses an asymmetric algorithm (RS256/ES256) it falls back to the Supabase JWKS endpoint
   (requires `SUPABASE_URL`). Invalid/expired → 401.
3. Reads `sub` (user id) and `email` claims (401 if missing).
4. Enforces the **e-mail allow-list** (`ALLOWED_EMAILS`, comma-separated): a valid token whose
   e-mail is not listed gets **403**. The allow-list is the real access gate.
5. Returns `CurrentUser(id, email)`. All data is scoped by `owner_id == CurrentUser.id`.

Tokens are issued by one of two providers, verified through the same code path:

| Provider | When | Issuer |
|---|---|---|
| Supabase Auth (GoTrue) | production (`SUPABASE_URL` + anon key set) | Supabase |
| Local auth provider | local dev (`LOCAL_AUTH=true`) | `routers/local_auth.py`, HS256 JWTs with Supabase-shaped claims (`sub`, `email`, `aud`/`role` = `authenticated`) signed with `SUPABASE_JWT_SECRET` |

`DEV_AUTH_BYPASS=true` short-circuits everything and returns a fixed dev user
(`id="dev-user"`, `email="dev@local"`). Never enable in production.

**Admin gate** — `auth.get_current_admin` layers on `get_current_user`: the e-mail is looked up
in the `ADMIN_USERS` map (comma-separated `email:SECTION` pairs, sections normalised to
stripped-uppercase). Not mapped → **403**. Returns `CurrentAdmin(id, email, section)`. The admin
role comes from server config, never from token claims. Admins must also be in
`ALLOWED_EMAILS` or they cannot authenticate at all (a startup warning flags mismatches).

## Data model

All user data carries an `owner_id` (the JWT `sub`); uniqueness constraints are composite with
it, so the same PDF imported by two users produces two independent datasets.

| Table | Purpose | Key fields |
|---|---|---|
| `referee_profile` | one per user, from the PDF header | `owner_id` (unique), `full_name`, `section`, `birth_date`, `birth_place`, `qualification`, `seniority`, `medical_cert_expiry`, `email`, `phone` |
| `season` | season labels per user | unique `(owner_id, label)` |
| `match` | one appointment | unique `(owner_id, natural_key)`; PDF fields (`role`, `match_date`, `category`, `matchday`, `leg`, teams, `result`, `status`, `declared_amount`) + user enrichment (`reimbursement_received`, `received_date`, `received_amount`, `notes`) + `section` (stamped at import) |
| `import_event` | audit/quota log per successful import | `owner_id`, `created_at`, `filename`, `byte_size`, `imported_count` |
| `local_user` / `local_refresh_token` | local auth provider accounts and rotated refresh tokens | bcrypt password hashes; refresh tokens stored as SHA-256 hashes |

Enums: `Role` (`AR`, `AA1`, `AA2`, `TU`), `Leg` (`A`, `R`), `MatchStatus`
(`PLAYED`, `SUBSTITUTION`, `REFUSED`), `ReimbursementState`
(`NOT_APPLICABLE`, `PENDING`, `RECEIVED` — **derived, never stored**).

Amounts are `Decimal(8,2)` in the DB and stay `Decimal` through the aggregation layer;
they are converted to floats only at the response boundary (`stats_common.to_float`).

## Routes

### Public routes

| Method | Path | Description |
|---|---|---|
| `GET` | `/health` | liveness probe → `{"status": "ok"}` |

### Local auth provider (`/auth/*`, gated by `LOCAL_AUTH=true`)

The router is always mounted but every request passes a runtime settings check: with
`LOCAL_AUTH` unset the endpoints return **404** (they do not exist as far as clients can tell).
Responses mirror the GoTrue session shape (`access_token`, `refresh_token`, `expires_in`,
`user`) so the frontend shares one session-handling path with Supabase.

| Method | Path | Description |
|---|---|---|
| `POST` | `/auth/register` | Create an account. Enforces the allow-list and the server-side password policy (8–72 chars, bcrypt byte limit). |
| `POST` | `/auth/login` | Password login. Failures are generic 401s (no user enumeration) and rate-limited per e-mail (in-memory, 10 attempts / 5 min). |
| `POST` | `/auth/refresh` | Exchange an opaque refresh token for a new session. Tokens are stored hashed and **rotated on every use**; a reused/revoked token is rejected. |

### Identity

| Method | Path | Description |
|---|---|---|
| `GET` | `/api/me` | `{email, role, section}` for the caller. `role` is `"admin"` iff the e-mail is in the `ADMIN_USERS` map (then `section` is set, else `null`). Drives the frontend's role-based navigation. |

### Import

| Method | Path | Description |
|---|---|---|
| `POST` | `/api/import/pdf` | Multipart upload (`file`). Errors: 400 not a `.pdf`; 413 file over `MAX_PDF_SIZE_MB` or match quota exceeded; 429 daily upload quota; 422 unparseable PDF or zero matches found; **409 identity conflict** (see below). Returns an `ImportSummary`: `{season_label, imported, updated, skipped, excluded, total_parsed}` (`excluded` = substitutions/refused rows, which are parsed but never stored). Each success is logged to `import_event`. |

**Import identity guard** (409, `detail = {code, message}`): a sheet can only be imported by
the referee it belongs to.

- `identity_mismatch` — the account already has a profile and the sheet header identifies a
  *different* person. The only way to change the account's identity is a full data reset
  (`DELETE /api/data`).
- `identity_taken` — first import for the account (no profile yet), but another account
  already holds an equivalent identity, so two users can never claim the same referee. The
  message is deliberately generic (it never reveals which account).

"Same person" = same normalized full name (whitespace-collapsed, upper-cased) and birth dates
that do not *provably* differ; genuine homonyms are allowed only when both birth dates are
known and different. Sheets without a parsable header cannot be identity-checked and import as
before (they only affect the caller's own data).

### Matches

All owner-scoped: you can only ever see/modify your own rows; another user's match id → 404
(no existence leak).

| Method | Path | Description |
|---|---|---|
| `GET` | `/api/matches` | List (newest first). Query filters: `season` (label), `role`, `category`, `status`, `received` (bool). Only `PLAYED` matches are listed. |
| `GET` | `/api/matches/{id}` | Single match → `MatchRead` (includes `season_label`). 404 if absent/not yours. |
| `POST` | `/api/matches` | Manual creation (`MatchCreate`; `season_label` creates the season on the fly). 201; 413 if it would exceed `MAX_MATCHES_PER_USER`. The match `section` is stamped from the owner's current profile section. |
| `PATCH` | `/api/matches/{id}` | Partial update (`MatchUpdate`, all fields optional). This is how reimbursements are marked received (`reimbursement_received`, `received_date`, `received_amount`). |
| `DELETE` | `/api/matches/{id}` | 204. |

### Seasons

| Method | Path | Description |
|---|---|---|
| `GET` | `/api/seasons` | The caller's seasons, `[{id, label}]`, newest label first. |

### Profile

| Method | Path | Description |
|---|---|---|
| `GET` | `/api/profile` | The caller's profile or `null`. |
| `PATCH` | `/api/profile` | **Contact fields only**: body accepts `email` and `phone` (`extra="forbid"` → any other field is rejected with **422**). All anagraphic fields (`full_name`, `section`, `qualification`, `seniority`, `birth_date`, `birth_place`, `medical_cert_expiry`) are updated exclusively by PDF import, so referees cannot manually alter the section attribution the admin statistics rely on. **404** if no profile exists yet (profiles are created by import, not by PATCH). |

### Stats (per-user)

Primary data source for the referee dashboard. All accept `season` and `role` query filters
(`/by-role` accepts `season` only) and return plain dicts/lists. The `by-*` aggregation bodies
live in `stats_common.aggregate_by_*` and are shared with the admin router, so both dashboards
return identical row shapes.

| Method | Path | Row shape |
|---|---|---|
| `GET` | `/api/stats/summary` | `{total_matches, played_matches, received_count, pending_count, not_applicable_count, expected_total, received_total, pending_total, collected_pct, avg_amount}` |
| `GET` | `/api/stats/by-status` | `[{state, count}]` (`state` ∈ `ReimbursementState`) |
| `GET` | `/api/stats/by-category` | `[{category, count, expected_total}]`, sorted by count desc |
| `GET` | `/api/stats/by-role` | `[{role, count, expected_total, avg_amount}]` |
| `GET` | `/api/stats/by-month` | `[{month: "YYYY-MM", count, expected_total, received_total}]`, sorted by month |

### Data management

| Method | Path | Description |
|---|---|---|
| `DELETE` | `/api/data` | Deletes **all of the caller's rows** (matches, seasons, profile, import events). Irreversible. Returns deletion counts per table. |

### Admin (section-wide)

All under `/api/admin/section`, gated by `get_current_admin` (referee → 403), **read-only**,
and scoped to the admin's own section. All except `/seasons` accept a `season` query filter.
See [Admin layer & privacy model](#admin-layer--privacy-model) for what is deliberately not
exposed.

| Method | Path | Description |
|---|---|---|
| `GET` | `/api/admin/section/summary` | `SectionSummary`: `{section, referee_count, total_matches, received_count, pending_count, expected_total, received_total, pending_total, collected_pct}` |
| `GET` | `/api/admin/section/referees` | `[SectionRefereeRow]` — the per-referee table and directory: profile anagraphics + contacts (`full_name`, `qualification`, `seniority`, `birth_date`, `age` — computed server-side, `medical_cert_expiry`, `email`, `phone`; all `null` when the owner has no profile) plus reimbursement aggregates (`matches_count`, `expected_total`, `received_total`, `pending_total`, `pending_count`, `oldest_pending_date`). Includes current members with zero matches and transferred referees whose history is attributed to this section. Sorted by pending total desc. |
| `GET` | `/api/admin/section/by-month` | same row shape as `/api/stats/by-month`, over the section |
| `GET` | `/api/admin/section/by-status` | same row shape as `/api/stats/by-status` |
| `GET` | `/api/admin/section/by-category` | same row shape as `/api/stats/by-category` |
| `GET` | `/api/admin/section/by-role` | same row shape as `/api/stats/by-role` |
| `GET` | `/api/admin/section/seasons` | season labels with matches attributed to the section, desc (admins have no own seasons) |

## PDF import pipeline

`POST /api/import/pdf` → `parsing/pdf_parser.py` → `parsing/normalize.py` → `crud.import_sheet`.

1. **Extraction** (`pdf_parser.py`): pdfplumber word extraction with hardcoded x-pixel column
   bands (the Scheda Tecnica is a fixed-layout report). The page-1 header yields the referee
   profile (name, section, birth date/place, qualification, seniority, medical certificate
   expiry, e-mail, phone) and the season label (`STAGIONE YYYY/YYYY`).
2. **Normalisation** (`normalize.py`): Italian roles/categories/amounts/dates to enums and
   `Decimal`s; `SUBSTITUTION`/`REFUSED` rows are recognised from the STATO column.
3. **Upsert** (`crud.import_sheet`), per match, keyed by the **natural key** — SHA-1 of
   `season|date|role|code|matchday|leg|home|away|occurrence`, where `occurrence` disambiguates
   duplicate rows within a page (tournament placeholders with identical coordinates):
   - new key → insert (`imported`);
   - existing key → refresh the PDF-derived fields only (`updated`/`skipped`), **never**
     touching the user-enrichment fields `reimbursement_received`, `received_date`,
     `received_amount`, `notes`. Re-importing the same PDF is therefore idempotent and safe.
   - non-played rows (`SUBSTITUTION`, `REFUSED`) are counted as `excluded` and not stored.
4. **Profile upsert**: header fields overwrite the profile, but only non-`None` parsed values
   (an import never blanks an existing field).
5. **Section stamping**: each match gets `section = normalize_section(header section)`;
   re-imports re-stamp (last-write-wins). Manual matches get the owner's current profile
   section.

## Reimbursement state derivation

`ReimbursementState` is never stored; `stats_common.reimbursement_state(match)` derives it:

```
status != PLAYED or declared_amount is None  →  NOT_APPLICABLE
reimbursement_received                        →  RECEIVED
otherwise                                     →  PENDING
```

`received_value(match)` is the amount actually cashed: `received_amount` if the user recorded
one, else `declared_amount` (0 when not received). "Expected" totals sum `declared_amount`
over applicable matches.

## Admin layer & privacy model

Admins (organi tecnici) have no own matches/profile; they read cross-owner **aggregates** for
their section only. The privacy rules are structural, not conventional:

- `crud_admin.py` is the **only** module allowed to query across owners; it is read-only and
  reachable only from `get_current_admin`-gated endpoints. `crud.py`'s invariant (every
  function filters by `owner_id`) stays intact.
- Admin responses are built **field-by-field** (`SectionSummary`, `SectionRefereeRow`, and the
  `aggregate_by_*` primitives) — never from `Match.model_dump()` — so per-match rows and
  especially the referee's private `notes` can never leak into an admin response.
- **Match→section attribution**: `coalesce(Match.section, RefereeProfile.section)`, normalised.
  A transferred referee's history stays with the old section (stamped on the rows) while new
  matches follow the new profile section. Referees with no profile section and no stamped
  matches are invisible to admins (accepted limitation). Only `PLAYED` matches are considered.
- Data is self-reported by referees (imports + manual edits); the frontend shows a disclaimer
  that the numbers are not an official accounting document.

## Quotas

Per-user, enforced in `routers/imports.py` + `crud.py`, configurable via env; they keep
aggregate usage inside Supabase's free tier:

| Setting | Default | On breach |
|---|---|---|
| `MAX_PDF_SIZE_MB` | 5 | 413 |
| `MAX_UPLOADS_PER_DAY` | 20 (counted via `import_event`) | 429 |
| `MAX_MATCHES_PER_USER` | 5000 (import and manual create) | 413 |

## Configuration

`config.Settings` (pydantic-settings) reads the environment and `.env`. Request-time code reads
settings via `config.settings.X` (live lookup, so tests can reassign `config.settings`) — never
`from config import settings`.

| Variable | Purpose |
|---|---|
| `DATABASE_URL` | `sqlite:///./data/refdash.db` (dev) or `postgresql+psycopg://…` (prod pooler) |
| `SUPABASE_URL`, `SUPABASE_ANON_KEY` | Supabase project (production auth mode) |
| `SUPABASE_JWT_SECRET` | HS256 secret for JWT verification (both providers) |
| `ALLOWED_EMAILS` | comma-separated allow-list; empty = deny everyone |
| `ADMIN_USERS` | comma-separated `email:SECTION` admin map |
| `LOCAL_AUTH` | enable the local auth provider (dev) |
| `DEV_AUTH_BYPASS` | skip auth entirely, fixed dev user (dev only) |
| `MAX_PDF_SIZE_MB`, `MAX_UPLOADS_PER_DAY`, `MAX_MATCHES_PER_USER` | quotas |

The app version is read at runtime from `pyproject.toml` (single source of truth).

## Startup behaviour

The lifespan context in `main.py`:

1. Creates all tables (`SQLModel.metadata.create_all`).
2. **Refuses to start** (`RuntimeError`) if `LOCAL_AUTH=true` without `SUPABASE_JWT_SECRET`,
   or if `LOCAL_AUTH=true` together with `SUPABASE_URL` (the local provider must never run
   against a real Supabase project).
3. Logs warnings for risky combinations: both `DEV_AUTH_BYPASS` and `LOCAL_AUTH` enabled (the
   bypass wins), and admin e-mails missing from `ALLOWED_EMAILS` (they could never log in).

## Error conventions

| Status | Meaning |
|---|---|
| 401 | missing/invalid/expired token, or token without `sub`/`email` |
| 403 | authenticated but not allow-listed; or non-admin on an admin endpoint |
| 404 | resource absent **or owned by someone else** (no existence leak); `/auth/*` when `LOCAL_AUTH` is off; PATCH profile before any import |
| 409 | import identity conflict (`identity_mismatch` / `identity_taken`, structured detail) |
| 413 | PDF too large / match quota exceeded |
| 422 | validation errors (Pydantic), unparseable PDF, locked profile field in a PATCH |
| 429 | daily upload quota, local-auth login rate limit |
