from datetime import date, time

from app.services.slots import generate_slots
from tests.conftest import TZ

DAY = date(2030, 1, 7)


def test_full_weekday_gives_16_slots():
    slots = generate_slots(DAY, time(8), time(16), TZ)
    assert len(slots) == 16
    assert slots[0].time() == time(8, 0)
    assert slots[-1].time() == time(15, 30)


def test_saturday_half_day_gives_8_slots():
    assert len(generate_slots(DAY, time(8), time(12), TZ)) == 8


def test_partial_slot_at_end_is_dropped():
    slots = generate_slots(DAY, time(8), time(9, 15), TZ)
    assert [s.time() for s in slots] == [time(8, 0), time(8, 30)]


def test_empty_window_gives_no_slots():
    assert generate_slots(DAY, time(8), time(8), TZ) == []


def test_slots_are_timezone_aware():
    assert all(s.tzinfo == TZ for s in generate_slots(DAY, time(8), time(10), TZ))