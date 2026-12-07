from datetime import date, datetime, timedelta

import pytest

from app.exceptions import ConflictError, NotFoundError, UnprocessableError
from app.models import AppointmentStatus
from app.schemas.appointment import AppointmentCreate
from app.services.availability import get_available_slots
from app.services.booking import cancel_appointment, create_appointment, reschedule_appointment
from tests.conftest import MONDAY, SATURDAY, SUNDAY, at


async def book(db, start, doctor_id=1, patient_id=1, now=None):
    return await create_appointment(
        db, AppointmentCreate(doctor_id=doctor_id, patient_id=patient_id, start_time=start), now=now
    )


# ---------- booking ----------
async def test_books_valid_slot(db):
    appt = await book(db, at(MONDAY, 9))
    assert appt.status == AppointmentStatus.BOOKED
    assert appt.end_time - appt.start_time == timedelta(minutes=30)


async def test_books_saturday_morning(db):
    appt = await book(db, at(SATURDAY, 11, 30))
    assert appt.id is not None


@pytest.mark.parametrize(
    "start, code",
    [
        (at(MONDAY, 9, 15), "invalid_slot_boundary"),
        (at(date.today() - timedelta(days=1), 9), "slot_in_past"),
        (at(SUNDAY, 9), "outside_working_hours"),
        (at(MONDAY, 7, 30), "outside_working_hours"),
        (at(MONDAY, 16), "outside_working_hours"),
        (at(SATURDAY, 12), "outside_working_hours"),
    ],
)
async def test_rejects_invalid_slot(db, start, code):
    with pytest.raises(UnprocessableError) as exc:
        await book(db, start)
    assert exc.value.code == code


async def test_rejects_taken_slot(db):
    await book(db, at(MONDAY, 9), patient_id=1)
    with pytest.raises(ConflictError) as exc:
        await book(db, at(MONDAY, 9), patient_id=2)
    assert exc.value.code == "slot_taken"


async def test_same_time_different_doctor_is_allowed(db):
    await book(db, at(MONDAY, 9), doctor_id=1)
    assert await book(db, at(MONDAY, 9), doctor_id=2, patient_id=2)


@pytest.mark.parametrize(
    "doctor_id, patient_id, code",
    [(99, 1, "doctor_not_found"), (1, 99, "patient_not_found")],
)
async def test_unknown_doctor_or_patient(db, doctor_id, patient_id, code):
    with pytest.raises(NotFoundError) as exc:
        await book(db, at(MONDAY, 9), doctor_id=doctor_id, patient_id=patient_id)
    assert exc.value.code == code


async def test_naive_datetime_is_treated_as_clinic_time(db):
    naive = datetime(MONDAY.year, MONDAY.month, MONDAY.day, 9, 0)
    appt = await book(db, naive)
    assert appt.start_time == at(MONDAY, 9)


# ---------- cancel ----------
async def test_cancel_frees_the_slot(db):
    appt = await book(db, at(MONDAY, 9), patient_id=1)
    cancelled = await cancel_appointment(db, appt.id, "Feeling better")

    assert cancelled.status == AppointmentStatus.CANCELLED
    assert cancelled.cancel_reason == "Feeling better"
    assert cancelled.cancelled_at is not None
    assert await book(db, at(MONDAY, 9), patient_id=2)  # slot is bookable again


async def test_cancel_twice_conflicts(db):
    appt = await book(db, at(MONDAY, 9))
    await cancel_appointment(db, appt.id, "First")
    with pytest.raises(ConflictError) as exc:
        await cancel_appointment(db, appt.id, "Second")
    assert exc.value.code == "already_cancelled"


async def test_cannot_cancel_past_appointment(db):
    appt = await book(db, at(MONDAY, 9), now=at(MONDAY, 7))
    with pytest.raises(UnprocessableError) as exc:
        await cancel_appointment(db, appt.id, "Too late", now=at(MONDAY, 10))
    assert exc.value.code == "appointment_in_past"


async def test_cancel_unknown_appointment(db):
    with pytest.raises(NotFoundError):
        await cancel_appointment(db, 999, "Nope")


# ---------- reschedule ----------
async def test_reschedule_moves_and_frees_old_slot(db):
    appt = await book(db, at(MONDAY, 9))
    moved = await reschedule_appointment(db, appt.id, at(MONDAY, 11))

    assert moved.start_time == at(MONDAY, 11)
    assert moved.end_time == at(MONDAY, 11, 30)
    free = await get_available_slots(db, 1, MONDAY)
    assert at(MONDAY, 9) in free
    assert at(MONDAY, 11) not in free


async def test_reschedule_to_same_slot_rejected(db):
    appt = await book(db, at(MONDAY, 9))
    with pytest.raises(UnprocessableError) as exc:
        await reschedule_appointment(db, appt.id, at(MONDAY, 9))
    assert exc.value.code == "same_slot"


async def test_reschedule_to_taken_slot_conflicts(db):
    appt = await book(db, at(MONDAY, 9), patient_id=1)
    await book(db, at(MONDAY, 10), patient_id=2)
    with pytest.raises(ConflictError) as exc:
        await reschedule_appointment(db, appt.id, at(MONDAY, 10))
    assert exc.value.code == "slot_taken"


async def test_reschedule_validates_like_new_booking(db):
    appt = await book(db, at(MONDAY, 9))
    with pytest.raises(UnprocessableError) as exc:
        await reschedule_appointment(db, appt.id, at(SUNDAY, 9))
    assert exc.value.code == "outside_working_hours"


async def test_cannot_reschedule_cancelled_appointment(db):
    appt = await book(db, at(MONDAY, 9))
    await cancel_appointment(db, appt.id, "Changed plans")
    with pytest.raises(ConflictError) as exc:
        await reschedule_appointment(db, appt.id, at(MONDAY, 11))
    assert exc.value.code == "appointment_cancelled"


# ---------- availability ----------
async def test_availability_full_weekday(db):
    assert len(await get_available_slots(db, 1, MONDAY)) == 16


async def test_availability_excludes_booked(db):
    await book(db, at(MONDAY, 9))
    free = await get_available_slots(db, 1, MONDAY)
    assert len(free) == 15
    assert at(MONDAY, 9) not in free


async def test_availability_empty_on_sunday(db):
    assert await get_available_slots(db, 1, SUNDAY) == []


async def test_availability_unknown_doctor(db):
    with pytest.raises(NotFoundError):
        await get_available_slots(db, 99, MONDAY)

async def test_availability_today_hides_slots_within_notice(db):
    free = await get_available_slots(db, 1, MONDAY, now=at(MONDAY, 12, 10))
    assert free[0] == at(MONDAY, 13, 30)
    assert len(free) == 5  # 13:30 … 15:30

async def test_rejects_booking_within_one_hour(db):
    with pytest.raises(UnprocessableError) as exc:
        await book(db, at(MONDAY, 9), now=at(MONDAY, 8, 30))
    assert exc.value.code == "too_soon"


async def test_allows_booking_exactly_one_hour_ahead(db):
    appt = await book(db, at(MONDAY, 9), now=at(MONDAY, 8))
    assert appt.start_time == at(MONDAY, 9)


async def test_reschedule_within_one_hour_rejected(db):
    appt = await book(db, at(MONDAY, 11), now=at(MONDAY, 7))
    with pytest.raises(UnprocessableError) as exc:
        await reschedule_appointment(db, appt.id, at(MONDAY, 9), now=at(MONDAY, 8, 30))
    assert exc.value.code == "too_soon"