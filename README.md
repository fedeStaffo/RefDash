<div align="center">

# ⚽ RefDash

**Every match, every reimbursement, always in order.**
A reimbursement tracker for Italian football referees: drop in your season's PDF and get
a clear picture of your season, match by match.

[![Python](https://img.shields.io/badge/python-3.11%20%7C%203.12-blue?logo=python&logoColor=white)](https://www.python.org/)
[![FastAPI](https://img.shields.io/badge/backend-FastAPI-009688?logo=fastapi&logoColor=white)](https://fastapi.tiangolo.com/)
[![Streamlit](https://img.shields.io/badge/frontend-Streamlit-FF4B4B?logo=streamlit&logoColor=white)](https://streamlit.io/)
[![Postgres](https://img.shields.io/badge/db-SQLite%20%7C%20Postgres-336791?logo=postgresql&logoColor=white)](https://www.postgresql.org/)
[![uv](https://img.shields.io/badge/managed%20with-uv-DE5FE9?logo=astral&logoColor=white)](https://docs.astral.sh/uv/)
[![License: GPL v3](https://img.shields.io/badge/license-GPLv3-2E7D32)](LICENSE)

![Dashboard](docs/screenshots/dashboard.png)

</div>

---

Every Italian referee receives a *Scheda Tecnica* each season: a PDF listing every
appointment along with its reimbursement. Keeping track of which ones have already been
settled is left to you, and over a full season of matches that adds up quickly.

RefDash reads the PDF for you. You tick reimbursements off as they arrive, and the app
works out what's been recorded as received, what's still open, and where your season went.

## 📸 Screenshots

<!-- Demo data (bash scripts/demo.sh --reset): every name, club and contact is made up. -->

<div align="center">

| Every match, editable in place | Pending reimbursements, ticked off in bulk |
|---|---|
| ![Matches](docs/screenshots/matches.png) | ![Reimbursements](docs/screenshots/reimbursements.png) |

| Section dashboard (officials) | Referee directory (officials) |
|---|---|
| ![Section dashboard](docs/screenshots/section-dashboard.png) | ![Directory](docs/screenshots/section-directory.png) |

</div>

## ✨ Features

- **📥 PDF import.** Every appointment is extracted (date, role, competition, teams,
  amount, status), and the sheet's header fills in the referee's profile. Re-importing an
  updated sheet adds and updates matches without touching anything you entered yourself.
- **💶 Reimbursement tracking.** Edit matches inline, mark payments as received with the
  real date and amount, select several pending ones at once, add matches by hand.
- **📊 Dashboard.** Expected vs collected, status, monthly trend, breakdowns by
  competition and role, filterable by season and role.
- **🏛️ Section view.** Section officials get read-only aggregates and a referee
  directory, never individual matches or personal notes.
- **🗄️ Your data.** Strict per-user isolation, CSV export, one-click account reset.

## 🧠 Under the hood

| Problem | Approach |
|---|---|
| **A PDF built for printing** | `pdfplumber` word extraction with x-coordinate column bands, plus Italian-specific normalisation of roles, categories and amounts. |
| **Re-imports must not clobber edits** | A natural key (SHA-1 of the match's identifying fields, plus an occurrence counter for identical rows) drives an upsert that never touches user fields. |
| **Only your own sheet** | An identity guard checks the PDF header against the account's profile, and refuses identities already claimed by another account without revealing whose. |
| **Cross-user reads, safely** | Everything is owner-scoped, except one read-only module reachable only through the admin dependency. Admin responses are built field by field. |
| **One login flow, three providers** | A local provider (bcrypt, HS256 JWTs, rotating refresh tokens) issues Supabase-shaped claims, so local and Supabase tokens share one verification path. |

```
Browser ──► Streamlit (UI, only public port) ──► FastAPI (internal) ──► SQLite / Postgres
                              Bearer JWT
```

## 🚀 Quick start

Requires [uv](https://docs.astral.sh/uv/). Everything runs locally.

```bash
bash scripts/setup.sh           # venv + dependencies, .env from .env.example
bash scripts/demo.sh --reset    # demo DB with two sections of fictional referees
                                # → paste the printed lines into .env
bash scripts/dev.sh             # API on :8000 (docs at /docs), UI on :8501
```

Log in as any demo referee, or as `ot.<section>@demo.refdash.test` for the section view.
Tests and lint: `bash scripts/test.sh` · `bash scripts/lint.sh`.

<details>
<summary><b>Auth modes, Docker, docs</b></summary>

<br>

| Mode | Enabled by |
|---|---|
| Local register/login | `LOCAL_AUTH=true` (+ any `SUPABASE_JWT_SECRET`) |
| Supabase auth + Postgres | `SUPABASE_URL` + `SUPABASE_ANON_KEY` |
| No login (dev only) | `DEV_AUTH_BYPASS=true` |

```bash
docker build -t refdash . && docker run --env-file .env -p 8501:8501 refdash
```

Full route reference: [docs/backend.md](docs/backend.md). The UI is in Italian, as it's
built for Italian referees. Code and docs are in English.

</details>

## 📜 License

[GPLv3](LICENSE) · Built by [Federico Staffolani](https://github.com/fedeStaffo), referee and developer.
