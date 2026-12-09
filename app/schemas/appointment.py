from datetime import datetime
from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field, field_validator, StringConstraints

from app.core.timezone import to_clinic_time
from app.models import AppointmentStatus


CancelReason = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=500)]


class AppointmentCreate(BaseModel):
    doctor_id: int = Field(gt=0, description="ID of the doctor (valid IDs: 1-5)")
    patient_id: int = Field(gt=0, description="ID of the patient (valid IDs: 1-3)")
    start_time: datetime

    model_config = ConfigDict(
        json_schema_extra={
            "example": {"doctor_id": 1, "patient_id": 1, "start_time": "2026-12-07T09:00:00+03:00"}
        }
    )


class AppointmentRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    doctor_id: int
    patient_id: int
    start_time: datetime
    end_time: datetime
    status: AppointmentStatus
    cancel_reason: str | None
    cancelled_at: datetime | None
    created_at: datetime
    updated_at: datetime

    @field_validator("start_time", "end_time", "cancelled_at", "created_at", "updated_at")
    @classmethod
    def in_clinic_time(cls, v: datetime | None) -> datetime | None:
        return to_clinic_time(v) if v else v


class AppointmentCancel(BaseModel):
    reason: CancelReason
    model_config = ConfigDict(json_schema_extra={"example": {"reason": "Feeling better, no longer needed"}})

class AppointmentReschedule(BaseModel):
    start_time: datetime
    model_config = ConfigDict(json_schema_extra={"example": {"start_time": "2026-12-07T11:00:00+03:00"}})