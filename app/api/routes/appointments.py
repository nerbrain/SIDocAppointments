from fastapi import APIRouter, status

from app.api.deps import DbSession
from app.schemas.appointment import AppointmentCreate, AppointmentRead, AppointmentCancel, AppointmentReschedule
from app.services.booking import create_appointment, cancel_appointment, reschedule_appointment

router = APIRouter(prefix="/appointments", tags=["appointments"])


@router.post("", response_model=AppointmentRead,
             status_code=status.HTTP_201_CREATED,
             description="Creates an appointment for a patient (valid IDs: 1-3) "
                         "with a doctor (valid IDs: 1-5). Working hours are 08:00 - 16:00")
async def book_appointment(payload: AppointmentCreate, db: DbSession):
    return await create_appointment(db, payload)

@router.patch("/{appointment_id}/cancel", response_model=AppointmentRead)
async def cancel(appointment_id: int, payload: AppointmentCancel, db: DbSession):
    return await cancel_appointment(db, appointment_id, payload.reason)

@router.patch("/{appointment_id}/reschedule", response_model=AppointmentRead)
async def reschedule(appointment_id: int, payload: AppointmentReschedule, db: DbSession):
    return await reschedule_appointment(db, appointment_id, payload.start_time)