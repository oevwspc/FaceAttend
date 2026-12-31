# File ownership

FaceAttend is built by two developers working in parallel:

| Role | Developer | Owns |
|---|---|---|
| Backend | Developer 1 | FastAPI app, PostgreSQL schema, Alembic migrations, auth, face recognition, WebSocket server, backend tests, backend Docker image |
| Frontend | Developer 2 | React + TypeScript + Vite app, Tailwind, routing, all screens, API and WebSocket clients, frontend tests |

**Rule:** a developer edits only the files they own. Shared files change only after both developers agree
(see [Shared files](#3-shared-files--coordinate-before-changing)). Anything not listed here belongs to the
backend until both developers agree otherwise.

This document reflects the repository as of `main` at `6b5202b` (Phase 4 and the public-release hardening merged).
The `frontend/` directory **does not exist yet**; its layout below is the agreed target for Phase 5.

Related: [collaboration-workflow.md](collaboration-workflow.md) · [api-contract.md](api-contract.md) ·
[../websocket-protocol.md](../websocket-protocol.md)

---

## 1. Repository structure

```
FaceAttend/
├── app/                                  # BACKEND (Developer 1)
│   ├── main.py                           #   FastAPI app, router registration, /api/v1/health
│   ├── api/
│   │   ├── deps.py                       #   auth dependencies, roles, pagination (X-Total-Count)
│   │   └── routes/                       #   one module per API area
│   │       ├── authentication.py         #     /api/v1/auth/*
│   │       ├── users.py                  #     /api/v1/users/*
│   │       ├── students.py               #     /api/v1/students/*
│   │       ├── teachers.py               #     /api/v1/teachers/*
│   │       ├── courses.py                #     /api/v1/courses/* (+ enrollments, schedules)
│   │       ├── classrooms.py             #     /api/v1/classrooms/*
│   │       ├── attendance.py             #     /api/v1/attendance/* (sessions, records, corrections)
│   │       ├── candidates.py             #     /api/v1/attendance/sessions/{id}/candidates/*
│   │       ├── reports.py                #     /api/v1/reports/*
│   │       ├── dashboard.py              #     /api/v1/dashboard
│   │       ├── face_enrollments.py       #     /api/v1/face-enrollments/*
│   │       └── recognition_ws.py         #     WS /api/v1/attendance/sessions/{id}/recognize
│   ├── core/                             #   settings (config.py), JWT + password hashing (security.py)
│   ├── database/                         #   engine, session dependency, migrate entry point
│   │   └── migrations/                   #   Alembic env + versions/0001..0004
│   ├── face/                             #   YuNet/SFace engine, Fernet crypto, image checks, matcher, quality
│   ├── models/                           #   SQLAlchemy models + enums
│   ├── schemas/                          #   Pydantic request/response models (API contract source)
│   └── services/                         #   business logic (access rules, attendance, enrollment, recognition, reports)
│
├── tests/                                # BACKEND — pytest on a real PostgreSQL test DB
├── scripts/                              # BACKEND — download_models.py, evaluate_thresholds.py, ws_test_client.py
├── models/                               # BACKEND — .gitkeep only; *.onnx downloaded locally, never committed
│
├── frontend/                             # FRONTEND (Developer 2) — PLANNED, not created yet
│   ├── src/
│   │   ├── api/                          #   HTTP client, endpoint wrappers
│   │   ├── assets/
│   │   ├── components/
│   │   ├── features/                     #   feature modules (auth, students, attendance, live-camera, review…)
│   │   ├── hooks/
│   │   ├── layouts/
│   │   ├── pages/
│   │   ├── routes/
│   │   ├── styles/
│   │   ├── types/                        #   TypeScript mirrors of backend schemas (see §4)
│   │   └── utils/
│   ├── public/
│   ├── .env.example                      #   VITE_API_BASE_URL, VITE_WS_BASE_URL — no secrets
│   ├── index.html
│   ├── package.json / package-lock.json
│   ├── tsconfig*.json
│   ├── vite.config.ts
│   └── tailwind / postcss / eslint configs
│
├── docs/
│   ├── development/                      # SHARED
│   │   ├── file-ownership.md             #   this file
│   │   ├── collaboration-workflow.md
│   │   └── api-contract.md               #   REST contract (shared contract)
│   ├── websocket-protocol.md             # SHARED CONTRACT — live recognition protocol
│   ├── backup-restore.md                 # BACKEND — database backup/restore
│   └── superpowers/                      # BACKEND — Phase 4 design spec and plan (historical)
│
├── Dockerfile                            # BACKEND — API image
├── compose.yaml                          # SHARED
├── alembic.ini                           # BACKEND
├── pytest.ini                            # BACKEND
├── requirements.txt                      # BACKEND
├── requirements-dev.txt                  # BACKEND
├── .env.example                          # BACKEND (backend variables only)
├── .gitignore                            # SHARED
├── .dockerignore                         # SHARED
├── .gitattributes                        # SHARED
├── README.md                             # SHARED
├── CONTRIBUTING.md                       # SHARED
├── SECURITY.md                           # SHARED
└── THIRD_PARTY_NOTICES.md                # SHARED
```

---

## 2. Owned paths

### Backend — Developer 1

| Path | Notes |
|---|---|
| `app/**` | All backend code. Includes `app/schemas/**`, which defines the API contract — changes there follow §4. |
| `app/database/migrations/**` | Alembic migrations. Never edited by the frontend developer. Existing data must be preserved. |
| `tests/**` | Backend tests only. |
| `scripts/**` | Backend utilities (model download, threshold evaluation, WebSocket test client). |
| `models/.gitkeep` | Model files themselves are git-ignored. |
| `Dockerfile` | Backend image. |
| `alembic.ini`, `pytest.ini` | |
| `requirements.txt`, `requirements-dev.txt` | |
| `.env.example` (root) | Backend environment variables. Frontend variables go in `frontend/.env.example`. |
| `docs/backup-restore.md`, `docs/superpowers/**` | Backend operations and design history. |

### Frontend — Developer 2

| Path | Notes |
|---|---|
| `frontend/**` | Everything inside, including `package.json`, lockfile, Vite/TS/Tailwind/ESLint configs, `frontend/.env.example`, and frontend tests. |

Nothing outside `frontend/` is frontend-owned. If the frontend needs a change elsewhere, it goes through §3 or §4.

---

## 3. Shared files — coordinate before changing

These files affect both developers. Before editing one, follow the checklist in
[collaboration-workflow.md § Changing a shared file](collaboration-workflow.md#6-changing-a-shared-file).

| File | Why it is shared | Typical change that needs agreement |
|---|---|---|
| `README.md` | Single entry point for the whole project | Adding frontend setup; changing the status section |
| `compose.yaml` | Defines how the whole stack runs | Adding a `frontend` service; ports; environment |
| `.gitignore` | Applies to the whole tree | Frontend build output; **image exceptions for frontend assets** (see note below) |
| `.dockerignore` | Controls the backend image build context | Excluding `frontend/` from the backend image |
| `.gitattributes` | Line endings for all files | |
| `CONTRIBUTING.md`, `SECURITY.md`, `THIRD_PARTY_NOTICES.md` | Project-wide rules and licences | Adding frontend rules or npm dependency notices |
| `docs/development/*.md` | Collaboration rules | Any change |
| `docs/development/api-contract.md` | REST contract | Any endpoint change (see §4) |
| `docs/websocket-protocol.md` | Live recognition contract | Any message, field, code or limit change |

> **Known conflicts to resolve before frontend work starts (not changed in this task):**
> 1. `.gitignore` ignores every `*.png`, `*.jpg`, `*.jpeg`, `*.webp` and `*.bmp` in the repository. This blocks
>    biometric data, but it also blocks frontend icons and images in `frontend/public/` and
>    `frontend/src/assets/`. Add narrow exceptions (for example `!frontend/public/**/*.png`) or use SVG.
>    Never add exceptions that could match `uploads/`, `face_data/` or `test_faces/`.
> 2. `.dockerignore` does not exclude `frontend/`. Once it exists, the backend image build context would include it.
>    Add `frontend` to `.dockerignore`.
> 3. `.gitignore` already ignores `node_modules/` and `dist/`. Keep these.

---

## 4. Never edit without agreement

These belong to one developer, but the other depends on them. **The owner edits them.** The other developer
requests the change through an issue or a PR comment, not by editing the file.

| Path | Owner | Depends on it | Rule |
|---|---|---|---|
| `app/schemas/**` | Backend | Frontend types | Changing or removing a field, renaming, or changing a type or enum value is a **breaking change**. Announce it first, update `api-contract.md` in the same PR, and give the frontend developer time to adapt. Adding an optional response field is non-breaking but still goes in `api-contract.md`. |
| `app/api/routes/**` (paths, methods, status codes, roles) | Backend | Frontend API client | Same as above. |
| `app/api/routes/recognition_ws.py` + `docs/websocket-protocol.md` | Backend | Live camera screen | Protocol changes need agreement before merge. |
| `app/database/migrations/**` | Backend | Everyone's local database | The frontend developer never edits these. The backend developer announces migrations so the frontend developer can run `python -m app.database.migrate`. |
| `app/core/config.py` (`Settings`) | Backend | Values shown in the UI | Changing defaults or names that the UI displays needs agreement. |
| `frontend/src/types/**` | Frontend | — | Must mirror backend schemas. Backend never edits these; it updates `api-contract.md` instead. |
| `frontend/.env.example`, `frontend/vite.config.ts` (proxy) | Frontend | Backend URL/port assumptions | Backend tells the frontend developer if the API port or path prefix changes. |

**Sources of truth:**
- REST: the running backend's `/openapi.json` (Swagger at `/docs`), summarised in `api-contract.md`.
- WebSocket: `docs/websocket-protocol.md`.

If the docs and the code disagree, the code wins. Fix the doc in the next PR.

---

## 5. Boundaries that are not about files

- **No backend logic in React.** The frontend never decides attendance status (present/late), similarity
  thresholds, who may see what, or duplicate checks. It shows what the API returns. Role checks in the UI only
  hide buttons; the API still enforces them.
- **No frontend code in the backend.** The backend does not serve HTML, build React, or add UI-specific endpoints
  without agreement. If a screen needs data in a different shape, request an endpoint (see `api-contract.md` §
  Missing capabilities).
- **Configuration through environment variables.** Frontend uses `VITE_API_BASE_URL` and `VITE_WS_BASE_URL`.
  No hard-coded hosts, credentials, API keys or secrets in either codebase. Remember that every `VITE_*` value
  ends up in the browser bundle, so they must never hold secrets.
- **Biometric data stays out of the browser.** Never put camera frames, face images, or embeddings in
  `localStorage`, `sessionStorage`, IndexedDB, cookies, or logs. Frames are captured, sent over the WebSocket, and
  discarded. The API never returns embeddings.
