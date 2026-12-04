from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.core.timezone import to_clinic_time
from app.models import AppointmentStatus


class AppointmentCreate(BaseModel):
    doctor_id: int = Field(gt=0)
    patient_id: int = Field(gt=0)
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