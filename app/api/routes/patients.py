from fastapi import APIRouter
from fastapi.params import Path

from app.api.deps import DbSession
from app.schemas.appointment import AppointmentRead
from app.services.patients import get_upcoming_appointments

router = APIRouter(prefix="/patients", tags=["patients"])


@router.get("/{patient_id}/appointments", response_model=list[AppointmentRead])
async def upcoming_appointments(
        db: DbSession,
        patient_id: int = Path(description="Patient ID (valid IDs 1-3)"),
):
    return await get_upcoming_appointments(db, patient_id)