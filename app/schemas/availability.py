from datetime import date, datetime

from pydantic import BaseModel


class Slot(BaseModel):
    start_time: datetime
    end_time: datetime


class AvailabilityResponse(BaseModel):
    doctor_id: int
    date: date
    timezone: str
    slots: list[Slot]