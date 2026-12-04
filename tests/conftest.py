import os
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

from dotenv import load_dotenv

load_dotenv(".env.test")  # local only; CI sets TEST_DATABASE_URL directly

import pytest  # noqa: E402
from httpx import ASGITransport, AsyncClient  # noqa: E402
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine  # noqa: E402
from sqlalchemy.pool import NullPool  # noqa: E402

import app.models  # noqa: E402,F401  (registers tables on Base.metadata)
from app.db.base import Base  # noqa: E402
from app.db.seed import STANDARD_SCHEDULE  # noqa: E402
from app.db.session import get_db  # noqa: E402
from app.main import app  # noqa: E402
from app.models import Doctor, Patient, WorkingHours  # noqa: E402

TEST_DATABASE_URL = os.environ["TEST_DATABASE_URL"]
TZ = ZoneInfo("Africa/Nairobi")


# ---------- date helpers ----------
def next_weekday(weekday: int) -> date:
    """The given weekday (0=Mon) at least 7 days from today, so it's always in the future."""
    d = date.today() + timedelta(days=7)
    return d + timedelta(days=(weekday - d.weekday()) % 7)


MONDAY = next_weekday(0)
SATURDAY = next_weekday(5)
SUNDAY = next_weekday(6)


def at(day: date, hour: int, minute: int = 0) -> datetime:
    return datetime(day.year, day.month, day.day, hour, minute, tzinfo=TZ)


# ---------- database ----------
async def seed_test_data(session) -> None:
    for name in ("Dr. Test One", "Dr. Test Two"):
        doctor = Doctor(name=name, specialty="General Practice")
        session.add(doctor)
        await session.flush()
        session.add_all(
            WorkingHours(doctor_id=doctor.id, weekday=w, start_time=s, end_time=e)
            for w, (s, e) in STANDARD_SCHEDULE.items()
        )
    session.add_all(
        Patient(name=f"Patient {i}", email=f"patient{i}@example.com") for i in (1, 2, 3)
    )
    await session.commit()


@pytest.fixture
async def session_factory():
    engine = create_async_engine(TEST_DATABASE_URL, poolclass=NullPool)
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.drop_all)
        await conn.run_sync(Base.metadata.create_all)

    factory = async_sessionmaker(engine, autoflush=False, expire_on_commit=False)
    async with factory() as session:
        await seed_test_data(session)

    yield factory
    await engine.dispose()


@pytest.fixture
async def db(session_factory):
    async with session_factory() as session:
        yield session


@pytest.fixture
async def client(session_factory):
    async def override_get_db():
        async with session_factory() as session:
            yield session

    app.dependency_overrides[get_db] = override_get_db
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as c:
        yield c
    app.dependency_overrides.clear()