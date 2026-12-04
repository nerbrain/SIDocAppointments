import asyncio

from tests.conftest import MONDAY, SUNDAY, at


def body(start, doctor_id=1, patient_id=1):
    return {"doctor_id": doctor_id, "patient_id": patient_id, "start_time": start.isoformat()}


async def test_health(client):
    r = await client.get("/health")
    assert r.status_code == 200
    assert r.json()["database"] == "ok"


async def test_book_returns_201_in_clinic_time(client):
    r = await client.post("/appointments", json=body(at(MONDAY, 9)))
    assert r.status_code == 201
    data = r.json()
    assert data["status"] == "booked"
    assert data["start_time"].endswith("+03:00")


async def test_errors_use_consistent_shape(client):
    await client.post("/appointments", json=body(at(MONDAY, 9)))
    r = await client.post("/appointments", json=body(at(MONDAY, 9), patient_id=2))
    assert r.status_code == 409
    assert r.json() == {"detail": "This slot is already booked.", "code": "slot_taken"}


async def test_rule_violation_returns_422(client):
    r = await client.post("/appointments", json=body(at(SUNDAY, 9)))
    assert r.status_code == 422
    assert r.json()["code"] == "outside_working_hours"


async def test_missing_field_returns_422(client):
    r = await client.post("/appointments", json={"doctor_id": 1})
    assert r.status_code == 422


async def test_availability_endpoint(client):
    r = await client.get(f"/doctors/1/availability?date={MONDAY.isoformat()}")
    assert r.status_code == 200
    assert len(r.json()["slots"]) == 16


async def test_cancel_and_reschedule_endpoints(client):
    appt_id = (await client.post("/appointments", json=body(at(MONDAY, 9)))).json()["id"]

    r = await client.patch(
        f"/appointments/{appt_id}/reschedule", json={"start_time": at(MONDAY, 11).isoformat()}
    )
    assert r.status_code == 200

    r = await client.patch(f"/appointments/{appt_id}/cancel", json={"reason": "Travelling"})
    assert r.status_code == 200
    assert r.json()["status"] == "cancelled"

    r = await client.patch(f"/appointments/{appt_id}/cancel", json={"reason": "Again"})
    assert r.status_code == 409

    r = await client.patch(
        f"/appointments/{appt_id}/reschedule", json={"start_time": at(MONDAY, 13).isoformat()}
    )
    assert r.status_code == 409


async def test_blank_cancel_reason_rejected(client):
    appt_id = (await client.post("/appointments", json=body(at(MONDAY, 9)))).json()["id"]
    r = await client.patch(f"/appointments/{appt_id}/cancel", json={"reason": "   "})
    assert r.status_code == 422


async def test_concurrent_bookings_only_one_wins(client):
    """Two patients race for the same slot: exactly one 201, one 409, never two bookings."""
    results = await asyncio.gather(
        client.post("/appointments", json=body(at(MONDAY, 10), patient_id=2)),
        client.post("/appointments", json=body(at(MONDAY, 10), patient_id=3)),
    )
    assert sorted(r.status_code for r in results) == [201, 409]