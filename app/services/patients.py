from collections.abc import Sequence
from datetime import datetime

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.timezone import now_in_clinic
from app.exceptions import NotFoundError
from app.models import Appointment, AppointmentStatus, Patient


async def get_upcoming_appointments(
    db: AsyncSession, patient_id: int, now: datetime | None = None
) -> Sequence[Appointment]:
    if await db.get(Patient, patient_id) is None:
        raise NotFoundError(f"Patient {patient_id} not found.", code="patient_not_found")

    now = now or now_in_clinic()
    result = await db.scalars(
        select(Appointment)
        .where(
            Appointment.patient_id == patient_id,
            Appointment.status == AppointmentStatus.BOOKED,
            Appointment.start_time > now,
        )
        .order_by(Appointment.start_time)
    )
    return result.all()