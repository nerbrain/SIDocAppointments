from fastapi import Depends, FastAPI, status
from fastapi.responses import JSONResponse
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.routes import doctors, appointments, patients
from app.db.session import get_db
from app.exceptions import register_exception_handlers

app = FastAPI(
    title="SIDocAppointments API",
    description="Clinic booking API: doctors, availability and appointments.",
    version="0.1.0",
)

# Attaching exception handlers to app
register_exception_handlers(app)
app.include_router(doctors.router)
app.include_router(appointments.router)
app.include_router(patients.router)

#Health
@app.get("/health", tags=["health"])
async def health(db: AsyncSession = Depends(get_db)):
    try:
        await db.execute(text("SELECT 1"))
    except Exception:
        return JSONResponse(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            content={"status": "error", "database": "unreachable"},
        )
    return {"status": "ok", "database": "ok"}