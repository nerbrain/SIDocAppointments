from datetime import date, datetime, time, timedelta

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.timezone import clinic_tz, now_in_clinic
from app.exceptions import NotFoundError
from app.models import Appointment, AppointmentStatus, Doctor, WorkingHours
from app.services.slots import generate_slots


async def get_available_slots(
    db: AsyncSession, doctor_id: int, day: date, now: datetime | None = None
) -> list[datetime]:
    if await db.get(Doctor, doctor_id) is None:
        raise NotFoundError(f"Doctor {doctor_id} not found.", code="doctor_not_found")

    tz = clinic_tz()
    hours = await db.scalar(
        select(WorkingHours).where(
            WorkingHours.doctor_id == doctor_id,
            WorkingHours.weekday == day.weekday(),
        )
    )
    if hours is None:
        return []  # doctor doesn't work this day (e.g. Sunday)

    candidates = generate_slots(day, hours.start_time, hours.end_time, tz, settings.slot_minutes)

    day_start = datetime.combine(day, time.min, tzinfo=tz)
    booked = set(
        await db.scalars(
            select(Appointment.start_time).where(
                Appointment.doctor_id == doctor_id,
                Appointment.status == AppointmentStatus.BOOKED,
                Appointment.start_time >= day_start,
                Appointment.start_time < day_start + timedelta(days=1),
            )
        )
    )

    now = now or now_in_clinic()
    earliest = now + timedelta(minutes=settings.min_booking_notice_minutes)
    return [s for s in candidates if s not in booked and s >= earliest]