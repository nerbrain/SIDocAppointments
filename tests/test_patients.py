import pytest

from app.exceptions import NotFoundError
from app.schemas.appointment import AppointmentCreate
from app.services.booking import cancel_appointment, create_appointment
from app.services.patients import get_upcoming_appointments
from tests.conftest import MONDAY, SATURDAY, at


async def book(db, start, doctor_id=1, patient_id=1):
    return await create_appointment(
        db, AppointmentCreate(doctor_id=doctor_id, patient_id=patient_id, start_time=start)
    )


async def test_upcoming_sorted_by_date(db):
    later = await book(db, at(MONDAY, 14))
    earlier = await book(db, at(MONDAY, 9), doctor_id=2)
    first = await book(db, at(SATURDAY, 10)) if SATURDAY < MONDAY else None

    result = await get_upcoming_appointments(db, 1)
    starts = [a.start_time for a in result]
    assert starts == sorted(starts)
    assert earlier.id in [a.id for a in result]
    assert later.id in [a.id for a in result]
    if first:
        assert result[0].id == first.id


async def test_excludes_cancelled_and_other_patients(db):
    kept = await book(db, at(MONDAY, 9), patient_id=1)
    cancelled = await book(db, at(MONDAY, 10), patient_id=1)
    await book(db, at(MONDAY, 11), patient_id=2)
    await cancel_appointment(db, cancelled.id, "Changed plans")

    result = await get_upcoming_appointments(db, 1)
    assert [a.id for a in result] == [kept.id]


async def test_excludes_past_appointments(db):
    morning = await book(db, at(MONDAY, 9))
    afternoon = await book(db, at(MONDAY, 14))

    result = await get_upcoming_appointments(db, 1, now=at(MONDAY, 10))
    assert [a.id for a in result] == [afternoon.id]
    assert morning.id not in [a.id for a in result]


async def test_patient_with_nothing_upcoming_gets_empty_list(db):
    assert await get_upcoming_appointments(db, 3) == []


async def test_unknown_patient_404(db):
    with pytest.raises(NotFoundError) as exc:
        await get_upcoming_appointments(db, 999)
    assert exc.value.code == "patient_not_found"


async def test_endpoint_returns_sorted_list(client):
    for hour in (14, 9, 11):
        await client.post(
            "/appointments",
            json={"doctor_id": 1, "patient_id": 1, "start_time": at(MONDAY, hour).isoformat()},
        )

    r = await client.get("/patients/1/appointments")
    assert r.status_code == 200
    starts = [a["start_time"] for a in r.json()]
    assert starts == sorted(starts)
    assert len(starts) == 3


async def test_endpoint_unknown_patient(client):
    r = await client.get("/patients/999/appointments")
    assert r.status_code == 404
    assert r.json()["code"] == "patient_not_found"