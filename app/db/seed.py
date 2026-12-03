import asyncio
from datetime import time

from sqlalchemy import func, select

from app.db.session import SessionLocal, engine
from app.models import Doctor, Patient, WorkingHours

WEEKDAY_HOURS = (time(8), time(16))   # Mon–Fri, 8 hours
SATURDAY_HOURS = (time(8), time(12))  # Sat, half day
# Sunday (6): no row = day off

STANDARD_SCHEDULE: dict[int, tuple[time, time]] = {
    **{d: WEEKDAY_HOURS for d in range(0, 5)},
    5: SATURDAY_HOURS,
}

DOCTORS = [
    {"name": "Dr. Amina Wanjiru", "specialty": "General Practice"},
    {"name": "Dr. Brian Otieno", "specialty": "Paediatrics"},
    {"name": "Dr. Cynthia Mwangi", "specialty": "Dermatology"},
    {"name": "Dr. David Kiprop", "specialty": "Cardiology"},
    {"name": "Dr. Esther Achieng", "specialty": "Obstetrics & Gynaecology"},
]

PATIENTS = [
    {"name": "John Kamau", "email": "john.kamau@example.com", "phone": "+254700000001"},
    {"name": "Mary Njeri", "email": "mary.njeri@example.com", "phone": "+254700000002"},
    {"name": "Peter Ouma", "email": "peter.ouma@example.com", "phone": "+254700000003"},
]


async def seed() -> None:
    async with SessionLocal() as db:
        existing = await db.scalar(select(func.count()).select_from(Doctor))
        if existing:
            print(f"Skipping seed: {existing} doctors already exist.")
            return

        for d in DOCTORS:
            doctor = Doctor(name=d["name"], specialty=d["specialty"])
            db.add(doctor)
            await db.flush()  # assigns doctor.id
            db.add_all(
                WorkingHours(doctor_id=doctor.id, weekday=w, start_time=s, end_time=e)
                for w, (s, e) in STANDARD_SCHEDULE.items()
            )

        db.add_all(Patient(**p) for p in PATIENTS)
        await db.commit()
        print(f"Seeded {len(DOCTORS)} doctors and {len(PATIENTS)} patients.")

    await engine.dispose()


if __name__ == "__main__":
    asyncio.run(seed())