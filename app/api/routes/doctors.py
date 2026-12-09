from datetime import date, timedelta

from fastapi import APIRouter, Query, Path

from app.api.deps import DbSession
from app.core.config import settings
from app.schemas.availability import AvailabilityResponse, Slot
from app.services.availability import get_available_slots

router = APIRouter(prefix="/doctors", tags=["doctors"])


@router.get("/{doctor_id}/availability", response_model=AvailabilityResponse)
async def doctor_availability(
    db: DbSession,
    doctor_id: int = Path(title="Doctors ID", description="The ID of the doctor (valid IDs:1-5)"),
    day: date = Query(alias="date", description="Date in YYYY-MM-DD format"),
):
    step = timedelta(minutes=settings.slot_minutes)
    slots = await get_available_slots(db, doctor_id, day)
    return AvailabilityResponse(
        doctor_id=doctor_id,
        date=day,
        timezone=settings.clinic_timezone,
        slots=[Slot(start_time=s, end_time=s + step) for s in slots],
    )