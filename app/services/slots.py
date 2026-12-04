from datetime import date, datetime, time, timedelta
from zoneinfo import ZoneInfo


def generate_slots(
    day: date, start: time, end: time, tz: ZoneInfo, slot_minutes: int = 30
) -> list[datetime]:
    """Split a working window into fixed-length slots. A slot must fit fully before `end`."""
    step = timedelta(minutes=slot_minutes)
    current = datetime.combine(day, start, tzinfo=tz)
    end_dt = datetime.combine(day, end, tzinfo=tz)

    slots: list[datetime] = []
    while current + step <= end_dt:
        slots.append(current)
        current += step
    return slots