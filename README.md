# SIDocAppointments
This is a simple medical appointment application for reserving appointments with a doctor.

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

## Tech Stack

| Technology | Role | Why |
|---|---|---|
| **FastAPI** | API framework | Async support, built-in request validation through Pydantic, and auto-generated OpenAPI docs |
| **SQLAlchemy** | ORM | Database access through Python models, with full SQL available when needed |
| **PostgreSQL** | Database | Partial unique indexes, used to block double bookings, and solid timezone handling |
| **Docker** | Containerization | Runs the app and database the same way on any machine |
| **Caddy** | Reverse proxy | Simple config and automatic HTTPS, which fits a project this size |

## Models

| Model | Fields | Notes |
|---|---|---|
| **Doctor** | `id`, `name`, `specialty` | One of the clinic's 5 doctors |
| **WorkingHours** | `doctor_id`, `weekday` (0–6), `start_time`, `end_time` | One row per doctor per working day, so each doctor can have different hours on different days |
| **Patient** | `id`, `name`, `email`, `phone` | The person booking |
| **Appointment** | `id`, `doctor_id`, `patient_id`, `start_time`, `end_time`, `status` (`booked` / `cancelled`), `cancel_reason`, `cancelled_at`, `created_at`, `updated_at` | One booked 30-minute slot. Cancelling sets the status to `cancelled` and keeps the row, which frees the slot |


## Seed
The seed data consists of 5 doctors and 3 patients. The doctors hours have been set between 8am to 5pm on weekdays, 8am to 12pm on Saturday and Sunday off.



