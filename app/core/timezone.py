from datetime import datetime
from zoneinfo import ZoneInfo

from app.core.config import settings


def clinic_tz() -> ZoneInfo:
    return ZoneInfo(settings.clinic_timezone)


def now_in_clinic() -> datetime:
    return datetime.now(clinic_tz())


def to_clinic_time(dt: datetime) -> datetime:
    """Naive datetimes are assumed to be clinic time; aware ones are converted."""
    tz = clinic_tz()
    return dt.replace(tzinfo=tz) if dt.tzinfo is None else dt.astimezone(tz)