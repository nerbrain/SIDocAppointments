# SIDocAppointments
This is a simple medical appointment application for reserving appointments with a doctor.

## Table of Contents
1. [System Design](#system-design)
2. [Tech Stack](#tech-stack)
3. [Models](#models)
4. [Key Decisions](#key-decisions)
5. [Seed](#seed)
6. [API Reference](#api-reference)
7. [Running Locally](#running-locally)
8. [Testing](#testing)
9. [Assumptions](#assumptions)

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
| "Starting small but want to grow" | Layered code structure, DB-enforced rules, room to add caching and auth |

### Components

```
app/
├── main.py                 # App setup: routers, exception handlers, /health
├── exceptions.py           # Domain errors (NotFound, Conflict, Unprocessable) → JSON responses
├── core/
│   ├── config.py           # Settings from env vars (DB URL, clinic timezone, slot length)
│   └── timezone.py         # Clinic timezone helpers
├── db/
│   ├── base.py             # Declarative Base with constraint naming convention
│   ├── session.py          # Async engine + session dependency
│   └── seed.py             # Idempotent seed: 5 doctors, schedules, sample patients
├── models/                 # SQLAlchemy models (database tables)
├── schemas/                # Pydantic models (API requests and responses)
├── services/
│   ├── slots.py            # Pure slot generation (no DB)
│   ├── availability.py     # Working hours − booked slots − past slots
│   └── booking.py          # Book, cancel, reschedule + shared slot validation
└── api/
    ├── deps.py             # Shared dependencies (DB session)
    └── routes/             # Thin HTTP layer: doctors, appointments
migrations/                 # Alembic migrations
tests/                      # Slot, service and API tests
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
| **Docker Compose** | Local environment | Runs the app and database the same way on any machine |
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
| Unique `(doctor_id, weekday)` | working_hours | At most one schedule per doctor per day |
| `ck_working_hours_weekday_range` | working_hours | `weekday` between 0 (Mon) and 6 (Sun) |
| `uq_patients_email` | patients | One patient record per email |
| Foreign keys with `ON DELETE RESTRICT` | appointments | Doctors and patients with appointments can't be deleted, so booking history is protected |

## Key Decisions

**1. Slots are computed, not stored.**
Availability = the doctor's working hours for that weekday, split into 30-minute slots, minus booked appointments, minus slots in the past.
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
| Slot in the past, outside working hours, not on a 30-min boundary, same slot on reschedule | `422 Unprocessable Entity` |
| Malformed request body | `422` (FastAPI validation) |

Every error looks like this: `{"detail": "<human-readable message>", "code": "<machine_code>"}`.

**10. Dependencies are pinned.**
Unpinned (`>=`) versions pulled in `opentelemetry-api` 1.46.0, which changed a function FastAPI 0.165 calls on every request. Every API call failed. Pinning exact versions fixed it and keeps local, CI and production installs identical.

## Seed
The seed data consists of 5 doctors and 3 patients. The doctors' hours are 8am to 4pm on weekdays (16 slots), 8am to 12pm on Saturday (8 slots), and Sunday is off.

All doctors currently share this schedule, but it's stored **per doctor, per weekday**, so giving one doctor different hours is a data change, not a code change. The script is **idempotent**: it skips if doctors already exist, so it's safe to run on every deploy.

## API Reference

| Method | Endpoint | Description |
|---|---|---|
| `GET` | `/health` | API and database health check |
| `GET` | `/doctors/{id}/availability?date=YYYY-MM-DD` | Free 30-minute slots for a doctor on a date |
| `POST` | `/appointments` | Book a slot |
| `PATCH` | `/appointments/{id}/cancel` | Cancel with a reason |
| `PATCH` | `/appointments/{id}/reschedule` | Move to a new slot |

### `GET /doctors/{id}/availability?date=YYYY-MM-DD`
Returns the free 30-minute slots for a doctor on a date.
```json
{
  "doctor_id": 1,
  "date": "2026-12-07",
  "timezone": "Africa/Nairobi",
  "slots": [
    { "start_time": "2026-12-07T08:00:00+03:00", "end_time": "2026-12-07T08:30:00+03:00" }
  ]
}
```
Sundays and past dates return `"slots": []`. For today, only slots that haven't started yet are returned.

### `POST /appointments`
```json
{ "doctor_id": 1, "patient_id": 1, "start_time": "2026-12-07T09:00:00+03:00" }
```
`201` returns the appointment. Errors: `404` (`doctor_not_found`, `patient_not_found`), `422` (`invalid_slot_boundary`, `slot_in_past`, `outside_working_hours`), `409` (`slot_taken`).

### `PATCH /appointments/{id}/cancel`
```json
{ "reason": "Feeling better" }
```
`200` returns the cancelled appointment, and the slot becomes bookable again. Errors: `404` (`appointment_not_found`), `409` (`already_cancelled`), `422` (`appointment_in_past`, blank reason).

### `PATCH /appointments/{id}/reschedule`
```json
{ "start_time": "2026-12-07T11:00:00+03:00" }
```
`200` returns the moved appointment, and the old slot becomes bookable again. The new slot gets the same validation as a fresh booking. Errors: `404`, `409` (`appointment_cancelled`, `slot_taken`), `422` (`same_slot`, `appointment_in_past`, and the booking errors).

## Running Locally

**Prerequisites:** Docker and Docker Compose.

```bash
cp .env.example .env
docker compose up -d
docker compose exec api alembic upgrade head      # create tables
docker compose exec api python -m app.db.seed     # seed doctors and patients
```

- API: http://localhost:8000
- Docs: http://localhost:8000/docs
- Health: `curl http://localhost:8000/health` → `{"status":"ok","database":"ok"}`

**Compose files**
- `compose.yaml`: the base, with Postgres and the API running production dependencies.
- `compose.override.yaml`: loaded automatically in development. It installs `requirements-dev.txt` and turns on `--reload`.

There's no Dockerfile. Compose runs the official `python:3.12-slim` image with the source mounted.

**Notes**
- After changing `.env`, run `docker compose up -d --force-recreate api`. `restart` doesn't reload env files.
- To reset the database: `docker compose down -v`, then repeat the setup steps.

## Testing

```bash
cp .env.test.example .env.test
docker compose exec db createdb -U clinic clinic_test   # one time
docker compose exec api pytest -v
docker compose exec api pytest --cov=app --cov-report=term-missing
```

Tests run against a **separate `clinic_test` database**, recreated and seeded before each test so they never affect each other.

| File | Covers |
|---|---|
| `tests/test_slots.py` | Slot generation: full day, half day, partial slots, timezone |
| `tests/test_booking_service.py` | Booking rules, cancel, reschedule, availability, with `now` fixed where time matters |
| `tests/test_api.py` | Status codes, error format, endpoints, and a **concurrent booking race** (exactly one `201`, one `409`) |

## Assumptions

- **No authentication.** `patient_id` is passed in the request body.
- **Doctors and working hours are seeded**, not managed through the API. The brief only covers patient-facing endpoints.
- **Slots must fit fully inside working hours.** With 08:00–16:00, the last slot is 15:30–16:00.
- **Times without a timezone are treated as clinic time** (Africa/Nairobi).
- **Availability for a past date returns an empty list**, not an error.
- **Cancellation reason is required** and can't be blank.
- **Past appointments can't be cancelled or rescheduled.** A missed appointment would be a no-show, not a cancellation.
- **Rescheduling stays with the same doctor.** Switching doctors would be a new booking.
- **Rescheduling to the same slot** returns `422`, since it isn't a real change.
- **A patient may hold appointments with different doctors at the same time.** The brief doesn't forbid it. Blocking it would be one extra query.