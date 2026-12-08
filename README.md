# SIDocAppointments
This is Malik Ibrahim's simple medical appointment application for reserving appointments with a doctor.

- **Live API:** https://140.238.98.8.sslip.io
- **Interactive docs (Swagger):** https://140.238.98.8.sslip.io/docs
- **Health check:** https://140.238.98.8.sslip.io/health

Try `curl https://140.238.98.8.sslip.io/` from a terminal for the landing page.

## Table of Contents
1. [System Design](#system-design)
2. [Tech Stack](#tech-stack)
3. [Models](#models)
4. [Key Decisions](#key-decisions)
5. [Seed](#seed)
6. [API Reference](#api-reference)
7. [Running Locally](#running-locally)
8. [Testing](#testing)
9. [Deployment & CI/CD](#deployment--cicd)
10. [Assumptions](#assumptions)
11. [AI Reflection](#ai-reflection)

## System Design

### Requirements Summary

| Requirement | How it's handled |
|---|---|
| 5 doctors, each with set working hours | `doctors` + `working_hours` tables |
| 30-minute slots | Slots are computed from working hours, not stored |
| Patients view free slots for a doctor on a date | `GET /doctors/{id}/availability?date=YYYY-MM-DD` |
| Booked slot must not be available to others | App-level check **and** a partial unique index in Postgres |
| Patients can cancel | Soft cancel: status changes to `cancelled`, reason recorded |
| Patients can reschedule | Appointment updated in place after re-validating the new slot |
| Patients see their upcoming appointments (bonus) | `GET /patients/{id}/appointments`, sorted by date |
| No bookings within 1 hour of now (bonus) | Configurable minimum notice, applied to bookings, reschedules and availability |
| "Starting small but want to grow" | Layered code structure, DB-enforced rules, room to add caching and auth |

### Components

```
app/
├── main.py                 # App setup: routers, exception handlers, landing page, /health
├── exceptions.py           # Domain errors (NotFound, Conflict, Unprocessable) → JSON responses
├── core/
│   ├── config.py           # Settings from env vars (DB URL, timezone, slot length, booking notice)
│   └── timezone.py         # Clinic timezone helpers
├── db/
│   ├── base.py             # Declarative Base with constraint naming convention
│   ├── session.py          # Async engine + session dependency
│   └── seed.py             # Idempotent seed: 5 doctors, schedules, sample patients
├── models/                 # SQLAlchemy models (database tables)
├── schemas/                # Pydantic models (API requests and responses)
├── services/
│   ├── slots.py            # Pure slot generation (no DB)
│   ├── availability.py     # Working hours − booked slots − slots inside the notice window
│   ├── booking.py          # Book, cancel, reschedule + shared slot validation
│   └── patients.py         # A patient's upcoming appointments
└── api/
    ├── deps.py             # Shared dependencies (DB session)
    └── routes/             # Thin HTTP layer: doctors, appointments, patients
migrations/                 # Alembic migrations
tests/                      # Slot, service and API tests
deploy/                     # Production compose file and Caddyfile (copied to the server by CI)
Dockerfile                  # Production image
.github/workflows/ci.yaml   # Tests, image build, deploy
```

**Routes are thin**: they parse the request, call a service and shape the response. **Services hold the business rules** and raise domain errors without knowing about HTTP. One exception handler turns those errors into consistent JSON responses.

### Booking Validation Flow

```
POST /appointments
  │
  ├─ Doctor exists?                      ── no ──► 404
  ├─ Patient exists?                     ── no ──► 404
  ├─ start_time on :00 / :30?            ── no ──► 422
  ├─ start_time in the future?           ── no ──► 422
  ├─ At least 1 hour from now?           ── no ──► 422
  ├─ Inside doctor's hours that weekday? ── no ──► 422
  ├─ Slot free?                          ── no ──► 409
  └─ INSERT ── IntegrityError (race) ──────────► 409
       │
       └─► 201 Created
```

Rescheduling first checks that the appointment exists, isn't cancelled and isn't in the past, then runs the same slot validation for the new time.

## Tech Stack

| Technology | Role | Why |
|---|---|---|
| **FastAPI** | API framework | Async support, built-in request validation through Pydantic, and auto-generated OpenAPI docs |
| **SQLAlchemy 2.0 (async)** | ORM | Database access through Python models, with full SQL available when needed |
| **asyncpg** | Postgres driver | Fast async driver used by SQLAlchemy's async engine |
| **Alembic** | Migrations | Version-controlled schema changes, generated from the models |
| **PostgreSQL 17** | Database | Partial unique indexes, used to block double bookings, and solid timezone handling |
| **pydantic-settings** | Configuration | Typed settings read from environment variables |
| **Docker / Docker Compose** | Containers | Same environment locally and in production |
| **Caddy** | Reverse proxy | Automatic HTTPS (Let's Encrypt) with a three-line config |
| **GitHub Actions + GHCR** | CI/CD | Tests on every PR; builds, publishes and deploys the image on merge |
| **Oracle Cloud (Ampere A1)** | Hosting | Always Free Arm VM: 1 OCPU, 6 GB RAM |
| **pytest + httpx** | Testing | Async tests against a real Postgres test database |

## Models

| Model | Fields | Notes |
|---|---|---|
| **Doctor** | `id`, `name`, `specialty` | One of the clinic's 5 doctors |
| **WorkingHours** | `doctor_id`, `weekday` (0–6), `start_time`, `end_time` | One row per doctor per working day, so each doctor can have different hours on different days |
| **Patient** | `id`, `name`, `email`, `phone` | The person booking |
| **Appointment** | `id`, `doctor_id`, `patient_id`, `start_time`, `end_time`, `status` (`booked` / `cancelled`), `cancel_reason`, `cancelled_at`, `created_at`, `updated_at` | One booked 30-minute slot. Cancelling sets the status to `cancelled` and keeps the row, which frees the slot |

### Database Constraints

| Constraint | Table | Purpose |
|---|---|---|
| `uq_appointments_active_slot`: partial unique index on `(doctor_id, start_time) WHERE status = 'booked'` | appointments | Blocks double booking at the DB level, even when two requests race. Cancelled rows are excluded, so their slots become bookable again automatically |
| `ck_appointments_end_after_start` | appointments | `end_time > start_time` |
| `ix_appointments_patient_start` | appointments | Fast, pre-sorted lookup for `GET /patients/{id}/appointments` |
| Unique `(doctor_id, weekday)` | working_hours | At most one schedule per doctor per day |
| `ck_working_hours_weekday_range` | working_hours | `weekday` between 0 (Mon) and 6 (Sun) |
| `uq_patients_email` | patients | One patient record per email |
| Foreign keys with `ON DELETE RESTRICT` | appointments | Doctors and patients with appointments can't be deleted, so booking history is protected |

## Key Decisions

**1. Slots are computed, not stored.**
Availability = the doctor's working hours for that weekday, split into 30-minute slots, minus booked appointments, minus slots that start within the next hour.
- ✅ Nothing to pre-generate or keep in sync. Changing a doctor's hours takes effect immediately.
- ⚠️ Trade-off: availability is calculated on every request. At 5 doctors this costs almost nothing. At larger scale it can be cached per doctor per day.

**2. Double booking is prevented at the database level.**
The service checks whether a slot is free before booking, but two requests can both pass that check at the same moment. A partial unique index on `(doctor_id, start_time) WHERE status = 'booked'` makes Postgres reject the second insert, and the API turns that into a `409 Conflict`. A test fires two bookings for the same slot at the same time and checks that exactly one succeeds.

**3. Rescheduling updates the appointment in place.**
The same row gets a new `start_time`/`end_time` after the new slot passes the same validation as a fresh booking. The old slot is freed straight away.
- ✅ The appointment keeps one ID.
- ⚠️ Trade-off: the original time isn't kept. An `appointment_events` table could add an audit trail later.

**4. Cancel and reschedule lock the row.**
Both load the appointment with `SELECT ... FOR UPDATE`, so two simultaneous cancels can't both succeed. The second one sees `cancelled` and gets a `409`.

**5. Times are stored in UTC, and the clinic runs on Africa/Nairobi time.**
All timestamps are `timestamptz`. Working hours are clinic local times. The timezone is set by `CLINIC_TIMEZONE`, and responses return times with a `+03:00` offset.

**6. Async throughout.**
FastAPI is async-native and the work is mostly waiting on the database. Async SQLAlchemy with `asyncpg` lets one process handle many requests at once.
- ⚠️ Trade-off: lazy loading isn't allowed, and tests need an async client.

**7. No ORM relationships.**
Models use foreign keys but no `relationship()` attributes. In async SQLAlchemy, an accidental lazy load raises an error. Services query exactly the data they need instead, which keeps every query visible.

**8. Status stored as `VARCHAR` + CHECK, not a native Postgres enum.**
The partial index condition stays simple, and adding a status later (e.g. `completed`) doesn't need `ALTER TYPE`.

**9. Consistent errors.**

| Situation | Status |
|---|---|
| Doctor / patient / appointment not found | `404 Not Found` |
| Slot already taken, appointment already cancelled | `409 Conflict` |
| Slot in the past, less than 1 hour away, outside working hours, not on a 30-min boundary, same slot on reschedule | `422 Unprocessable Entity` |
| Malformed request body | `422` (FastAPI validation) |

Every error looks like this: `{"detail": "<human-readable message>", "code": "<machine_code>"}`.

**10. Dependencies are pinned.**
Unpinned (`>=`) versions pulled in `opentelemetry-api` 1.46.0, which changed a function FastAPI 0.165 calls on every request. Every API call failed. Pinning exact versions fixed it and keeps local, CI and production installs identical.

**11. Minimum booking notice is a setting.**
`MIN_BOOKING_NOTICE_MINUTES` (default 60) is checked in the shared slot validation, so it covers bookings and reschedules alike. Availability uses the same value, so it never lists a slot that would then be rejected. The clinic can change the window without a code change.

**12. A Dockerfile for production, Compose for development.**
Local development runs the official Python image with the source mounted, so code changes apply instantly with no rebuild. Production uses a Dockerfile instead, so dependencies are installed once at build time and the image CI tested is exactly the image that runs. Without it, every container restart would reinstall packages from the internet. The image runs as a non-root user.

## Seed
The seed data consists of 5 doctors and 3 patients. The doctors' hours are 8am to 4pm on weekdays (16 slots), 8am to 12pm on Saturday (8 slots), and Sunday is off.

All doctors currently share this schedule, but it's stored **per doctor, per weekday**, so giving one doctor different hours is a data change, not a code change. The script is **idempotent**: it skips if doctors already exist, so it runs safely on every deploy.

## API Reference

| Method | Endpoint | Description |
|---|---|---|
| `GET` | `/` | Landing page (HTML in a browser, plain text with ASCII art for `curl`) |
| `GET` | `/health` | API and database health check |
| `GET` | `/doctors/{id}/availability?date=YYYY-MM-DD` | Free 30-minute slots for a doctor on a date |
| `POST` | `/appointments` | Book a slot |
| `PATCH` | `/appointments/{id}/cancel` | Cancel with a reason |
| `PATCH` | `/appointments/{id}/reschedule` | Move to a new slot |
| `GET` | `/patients/{id}/appointments` | Upcoming booked appointments, sorted by date |

### `GET /doctors/{id}/availability?date=YYYY-MM-DD`
Returns the free 30-minute slots for a doctor on a date.
```json
{
  "doctor_id": 1,
  "date": "2026-12-14",
  "timezone": "Africa/Nairobi",
  "slots": [
    { "start_time": "2026-12-14T08:00:00+03:00", "end_time": "2026-12-14T08:30:00+03:00" }
  ]
}
```
Sundays and past dates return `"slots": []`. For today, slots starting within the next hour aren't listed.

### `POST /appointments`
```json
{ "doctor_id": 1, "patient_id": 1, "start_time": "2026-12-14T09:00:00+03:00" }
```
`201` returns the appointment. Errors: `404` (`doctor_not_found`, `patient_not_found`), `422` (`invalid_slot_boundary`, `slot_in_past`, `too_soon`, `outside_working_hours`), `409` (`slot_taken`).

### `PATCH /appointments/{id}/cancel`
```json
{ "reason": "Feeling better" }
```
`200` returns the cancelled appointment, and the slot becomes bookable again. Errors: `404` (`appointment_not_found`), `409` (`already_cancelled`), `422` (`appointment_in_past`, blank reason).

### `PATCH /appointments/{id}/reschedule`
```json
{ "start_time": "2026-12-14T11:00:00+03:00" }
```
`200` returns the moved appointment, and the old slot becomes bookable again. The new slot gets the same validation as a fresh booking. Errors: `404`, `409` (`appointment_cancelled`, `slot_taken`), `422` (`same_slot`, `appointment_in_past`, and the booking errors).

### `GET /patients/{id}/appointments`
Returns the patient's upcoming appointments (status `booked`, starting after now), earliest first.
```json
[
  { "id": 3, "doctor_id": 3, "start_time": "2026-12-14T11:00:00+03:00", "status": "booked", "...": "..." },
  { "id": 2, "doctor_id": 2, "start_time": "2026-12-15T09:00:00+03:00", "status": "booked", "...": "..." }
]
```
A patient with nothing upcoming gets `[]`. An unknown patient gets `404` `patient_not_found`.

## Running Locally

**Prerequisites:** Docker and Docker Compose. `make` is optional, and every target has a plain `docker compose` equivalent below.

```bash
cp .env.example .env
make up          # start Postgres and the API
make migrate     # create tables
make seed        # seed doctors and patients
```

- API: http://localhost:8000
- Docs: http://localhost:8000/docs
- Health: `curl http://localhost:8000/health` → `{"status":"ok","database":"ok"}`

| Make target | What it runs |
|---|---|
| `make up` | `docker compose up -d` |
| `make down` | `docker compose down` |
| `make logs` | `docker compose logs -f api` |
| `make migrate` | `docker compose exec api alembic upgrade head` |
| `make seed` | `docker compose exec api python -m app.db.seed` |
| `make test` | `docker compose exec api pytest -v` |
| `make cov` | `docker compose exec api pytest --cov=app --cov-report=term-missing` |
| `make shell` | `docker compose exec api bash` |
| `make psql` | `docker compose exec db psql -U clinic -d clinic` |
| `make build` | `docker build -t sidoc-api .` |

**Compose files**
- `compose.yaml`: the base, with Postgres and the API running production dependencies.
- `compose.override.yaml`: loaded automatically in development. It installs `requirements-dev.txt` and turns on `--reload`.

Local development runs the official `python:3.12-slim` image with the source mounted. The `Dockerfile` is only used for the production image.

**Notes**
- After changing `.env`, run `docker compose up -d --force-recreate api`. `restart` doesn't reload env files.
- To reset the database: `docker compose down -v`, then repeat the setup steps.

## Testing

```bash
cp .env.test.example .env.test
docker compose exec db createdb -U clinic clinic_test   # one time
make test        # run the suite
make cov         # with coverage
```

Tests run against a **separate `clinic_test` database**, recreated and seeded before each test so they never affect each other. Coverage at the last CI run: **92%**.

| File | Covers |
|---|---|
| `tests/test_slots.py` | Slot generation: full day, half day, partial slots, timezone |
| `tests/test_booking_service.py` | Booking rules, 1-hour notice, cancel, reschedule, availability, with `now` fixed where time matters |
| `tests/test_patients.py` | Upcoming appointments: sorting, excluding cancelled and past, unknown patient |
| `tests/test_api.py` | Status codes, error format, endpoints, and a **concurrent booking race** (exactly one `201`, one `409`) |

## Deployment & CI/CD

**Live URL:** https://140.238.98.8.sslip.io

### Infrastructure
```
Internet ──► Caddy (:80/:443, automatic HTTPS) ──► API (:8000, internal only) ──► Postgres (internal only)
```
- **Server:** Oracle Cloud Always Free, Ampere A1 (Arm), Ubuntu 24.04.
- **Containers:** `deploy/compose.prod.yaml` runs Postgres, the API image from GHCR, and Caddy. Only Caddy publishes ports. The API and database are reachable only inside Docker's network.
- **Domain and HTTPS:** [sslip.io](https://sslip.io) maps `140.238.98.8.sslip.io` to the server's IP with no domain purchase, and Caddy gets a Let's Encrypt certificate for it automatically.
- **Secrets:** the server's `.env` (database password, domain) lives only on the server. The SSH deploy key is stored as a GitHub **environment secret** in the `production` environment, which only the `production` branch can deploy to.

### Branching and deployment
- **`production` is the deploy branch.** Work happens on feature branches, which go into `production` through pull requests.
- **On every PR into `production`:** tests run, and the Docker image is built (not pushed) to catch Dockerfile problems before merge.
- **On merge into `production`:** tests run, the image is built for `linux/arm64` on GitHub's Arm runner and pushed to GHCR, then deployed.

### What the pipeline does (`.github/workflows/ci.yaml`)

| Job | Runs on | Does |
|---|---|---|
| **Tests** | Every PR and push | Starts Postgres 17, applies migrations to a fresh database, runs pytest with coverage |
| **Docker build** | After tests pass | Builds the Arm image. On push, publishes `ghcr.io/nerbrain/sidocappointments` tagged `latest` and with the commit SHA |
| **Deploy** | After the build, on push to `production` only | Copies `deploy/` to the server over SSH, pulls the new image, runs `alembic upgrade head`, runs the idempotent seed, restarts the stack, prunes old images |

Each job only runs if the one before it passed, so failing tests never reach production. Deploys run one at a time (`concurrency: production`). Images are tagged with the commit SHA, so rolling back means setting `IMAGE_TAG` in the server's `.env` to an earlier SHA and running `docker compose -f compose.prod.yaml up -d`.

## Assumptions

- **No authentication.** `patient_id` is passed in the request body.
- **Doctors and working hours are seeded**, not managed through the API. The brief only covers patient-facing endpoints.
- **Slots must fit fully inside working hours.** With 08:00–16:00, the last slot is 15:30–16:00.
- **Times without a timezone are treated as clinic time** (Africa/Nairobi).
- **Availability for a past date returns an empty list**, not an error.
- **Bookings need at least 1 hour's notice** (`MIN_BOOKING_NOTICE_MINUTES`, default 60). Exactly 1 hour ahead is allowed.
- **"Upcoming" appointments** are `booked` ones starting after now. Cancelled and past appointments are excluded.
- **Cancellation reason is required** and can't be blank.
- **Past appointments can't be cancelled or rescheduled.** A missed appointment would be a no-show, not a cancellation.
- **Rescheduling stays with the same doctor.** Switching doctors would be a new booking.
- **Rescheduling to the same slot** returns `422`, since it isn't a real change.
- **A patient may hold appointments with different doctors at the same time.** The brief doesn't forbid it. Blocking it would be one extra query.

## AI Reflection

### 1. What did I use AI for across the four sections?
I used Claude as a pair programmer throughout, working step by step: it proposed the next step and I implemented it myself and committed it, so the history shows real progress.

- **Section 1 (System design):** talking through the data model, how to stop double bookings, and the trade-offs (computed vs stored slots, rescheduling in place, async vs sync). It also improved my drafts of this README.
- **Section 2 (API):** writing the code for each step (models, services, routes, schemas), explaining concepts I asked about (schemas vs models, mixins, ORM relationships in async SQLAlchemy, SQLAlchemy drivers), and writing the test suite.
- **Section 3 (Deployment & CI/CD):** writing the Dockerfile, the production compose file, the Caddyfile and the GitHub Actions workflow, and reading CI logs and Docker build records with me when things failed.
- **Debugging:** used it to go through the failed deployment logs to find the cause of the break

### 2. One example where an AI suggestion improved my work
**Prompt:** I shared the assessment PDF and asked it to guide me through building the project step by step with FastAPI, Postgres and Docker.

During the design step it pointed out that checking "is this slot free?" in application code isn't enough, because two requests can both pass the check at the same time and both insert. It suggested a **partial unique index** on `(doctor_id, start_time) WHERE status = 'booked'`. That way Postgres itself rejects the second booking, and because the index ignores cancelled rows, a cancelled slot becomes bookable again with no extra code. It also suggested a test that fires two bookings for the same slot at once and checks that exactly one succeeds. I tested the index by hand in `psql` before relying on it: a second insert for the same slot failed, and after cancelling the first, the same insert succeeded.

### 3. One example where AI output was wrong or incomplete, and how I caught it
**A wrong diagnosis.** When my first CI Docker build failed with `no build stage in current context`, the AI read the build record and concluded the Dockerfile was empty. It wasn't. When I checked the actual file, the real cause was a `LABEL` line above `FROM` (only `ARG` may come before `FROM`). The lesson: check the AI's explanation against the actual file, not just the error message.

### 4. Two decisions I made without AI, and why I trusted my own judgment
1. **Using slowapi for rate limiting instead of writing my own limiter.** The AI recommended a small in-house limiter (an in-memory sliding window used as a FastAPI dependency). Its reasoning was that this stack had already broken once because of a dependency incompatibility, and a library hooking into FastAPI internals could break the same way. I chose slowapi instead. Rate limiting is a solved problem, and a widely used library is code I don't have to write, test edge cases for, or maintain myself. The dependency risk the AI raised is real, but it's the same risk I'd already handled with pinned versions and a test suite that runs on every PR: if a slowapi update ever breaks something, CI catches it before it reaches production. Writing my own would have meant owning the subtle parts too, like window boundaries and concurrent requests, for no real benefit.
2. **Deploying to my own VPS with Docker and Caddy, instead of a managed platform.** The AI's first plan was Render's native Python runtime with no Dockerfile. I'd planned Docker and Caddy from the start, and I wanted to own the whole path from commit to running server: the image, the reverse proxy, HTTPS, secrets and the deploy itself, rather than hand that to a platform. Oracle's Always Free Arm VM made that possible at no cost. This changed the design: a production Dockerfile, an image registry (GHCR) and an SSH deploy step.