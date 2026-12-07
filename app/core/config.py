from pydantic import field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    database_url: str = "postgresql+asyncpg://clinic:clinic@localhost:5432/clinic"
    clinic_timezone: str = "Africa/Nairobi"
    slot_minutes: int = 30
    min_booking_notice_minutes: int = 60

settings = Settings()