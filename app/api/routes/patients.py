from fastapi import APIRouter

from app.api.deps import DbSession
from app.schemas.appointment import AppointmentRead
from app.services.patients import get_upcoming_appointments

router = APIRouter(prefix="/patients", tags=["patients"])


@router.get("/{patient_id}/appointments", response_model=list[AppointmentRead])
async def upcoming_appointments(patient_id: int, db: DbSession):
    return await get_upcoming_appointments(db, patient_id)