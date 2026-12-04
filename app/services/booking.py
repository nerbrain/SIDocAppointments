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

    # 3. Must fit inside the doctor's working hours for that weekday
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

    # 4. Must not already be booked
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