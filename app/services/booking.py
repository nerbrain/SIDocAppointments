from datetime import datetime, timedelta

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.timezone import now_in_clinic, to_clinic_time
from app.exceptions import ConflictError, NotFoundError, UnprocessableError
from app.models import Appointment, AppointmentStatus, Doctor, Patient, WorkingHours
from app.schemas.appointment import AppointmentCreate

ACTIVE_SLOT_INDEX = "uq_appointments_active_slot"


def slot_length() -> timedelta:
    return timedelta(minutes=settings.slot_minutes)


async def validate_slot(
    db: AsyncSession, doctor_id: int, start_time: datetime, now: datetime | None = None
) -> datetime:
    """Run every booking rule for a slot. Returns the start time normalised to clinic time."""
    start = to_clinic_time(start_time)
    now = now or now_in_clinic()

    # 1. Must sit on the slot grid (:00 / :30)
    if start.minute % settings.slot_minutes or start.second or start.microsecond:
        raise UnprocessableError(
            f"Appointments must start on a {settings.slot_minutes}-minute boundary (e.g. 09:00 or 09:30).",
            code="invalid_slot_boundary",
        )

    # 2. Must be in the future
    if start <= now:
        raise UnprocessableError("Cannot book a slot in the past.", code="slot_in_past")

    # 3. Must be at least the minimum notice ahead
    notice = timedelta(minutes=settings.min_booking_notice_minutes)
    if start < now + notice:
        raise UnprocessableError(
            f"Appointments must be booked at least {settings.min_booking_notice_minutes} minutes in advance.",
            code="too_soon",
        )

    # 4. Must fit inside the doctor's working hours for that weekday
    hours = await db.scalar(
        select(WorkingHours).where(
            WorkingHours.doctor_id == doctor_id,
            WorkingHours.weekday == start.weekday(),
        )
    )
    if (
        hours is None
        or start.time() < hours.start_time
        or (start + slot_length()).time() > hours.end_time
    ):
        raise UnprocessableError(
            "The requested slot is outside the doctor's working hours.",
            code="outside_working_hours",
        )

    # 5. Must not already be booked
    taken = await db.scalar(
        select(Appointment.id).where(
            Appointment.doctor_id == doctor_id,
            Appointment.start_time == start,
            Appointment.status == AppointmentStatus.BOOKED,
        )
    )
    if taken:
        raise ConflictError("This slot is already booked.", code="slot_taken")

    return start


async def save_or_conflict(db: AsyncSession) -> None:
    try:
        await db.commit()
    except IntegrityError as exc:
        await db.rollback()
        if ACTIVE_SLOT_INDEX in str(exc.orig):
            raise ConflictError("This slot was just booked by someone else.", code="slot_taken") from exc
        raise


async def create_appointment(
    db: AsyncSession, data: AppointmentCreate, now: datetime | None = None
) -> Appointment:
    if await db.get(Doctor, data.doctor_id) is None:
        raise NotFoundError(f"Doctor {data.doctor_id} not found.", code="doctor_not_found")
    if await db.get(Patient, data.patient_id) is None:
        raise NotFoundError(f"Patient {data.patient_id} not found.", code="patient_not_found")

    start = await validate_slot(db, data.doctor_id, data.start_time, now)

    appointment = Appointment(
        doctor_id=data.doctor_id,
        patient_id=data.patient_id,
        start_time=start,
        end_time=start + slot_length(),
    )
    db.add(appointment)
    await save_or_conflict(db)
    await db.refresh(appointment)  # load server defaults (created_at, updated_at, status)
    return appointment

async def get_appointment_for_update(db: AsyncSession, appointment_id: int) -> Appointment:
    """Load an appointment and lock its row until the transaction ends."""
    appointment = await db.get(Appointment, appointment_id, with_for_update=True)
    if appointment is None:
        raise NotFoundError(f"Appointment {appointment_id} not found.", code="appointment_not_found")
    return appointment

async def cancel_appointment(
    db: AsyncSession, appointment_id: int, reason: str, now: datetime | None = None
) -> Appointment:
    now = now or now_in_clinic()
    appointment = await get_appointment_for_update(db, appointment_id)

    if appointment.status == AppointmentStatus.CANCELLED:
        raise ConflictError("This appointment is already cancelled.", code="already_cancelled")

    if appointment.start_time <= now:
        raise UnprocessableError(
            "Cannot cancel an appointment that has already started or passed.",
            code="appointment_in_past",
        )

    appointment.status = AppointmentStatus.CANCELLED
    appointment.cancel_reason = reason
    appointment.cancelled_at = now
    await db.commit()
    await db.refresh(appointment)
    return appointment

async def reschedule_appointment(
    db: AsyncSession, appointment_id: int, new_start: datetime, now: datetime | None = None
) -> Appointment:
    now = now or now_in_clinic()
    appointment = await get_appointment_for_update(db, appointment_id)

    if appointment.status == AppointmentStatus.CANCELLED:
        raise ConflictError(
            "Cannot reschedule a cancelled appointment.", code="appointment_cancelled"
        )

    if appointment.start_time <= now:
        raise UnprocessableError(
            "Cannot reschedule an appointment that has already started or passed.",
            code="appointment_in_past",
        )

    # Must come before validate_slot, otherwise the appointment's own slot reads as "taken"
    if to_clinic_time(new_start) == appointment.start_time:
        raise UnprocessableError(
            "The new slot is the same as the current one.", code="same_slot"
        )

    start = await validate_slot(db, appointment.doctor_id, new_start, now)

    appointment.start_time = start
    appointment.end_time = start + slot_length()
    await save_or_conflict(db)
    await db.refresh(appointment)
    return appointment