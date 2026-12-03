from fastapi import FastAPI

app = FastAPI(
    title="SIDocAppointments API",
    description="Clinic booking API: doctors, availability and appointments.",
    version="0.1.0",
)


@app.get("/health", tags=["health"])
def health() -> dict[str, str]:
    return {"status": "ok"}