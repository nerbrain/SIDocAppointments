from fastapi import APIRouter, status

from app.api.deps import DbSession
from app.schemas.appointment import AppointmentCreate, AppointmentRead
from app.services.booking import create_appointment

router = APIRouter(prefix="/appointments", tags=["appointments"])


@router.post("", response_model=AppointmentRead, status_code=status.HTTP_201_CREATED)
async def book_appointment(payload: AppointmentCreate, db: DbSession):
    return await create_appointment(db, payload)