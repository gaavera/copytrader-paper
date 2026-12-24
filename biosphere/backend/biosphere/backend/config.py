from biosphere.core.actuators import DeviceMode
from pydantic import PostgresDsn, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="BIOSPHERE_", env_file=".env", extra="ignore")

    database_url: PostgresDsn
    device_mode: DeviceMode = DeviceMode.SIMULATED

    @field_validator("device_mode")
    @classmethod
    def _hardware_not_available(cls, value: DeviceMode) -> DeviceMode:
        # Sin supervisor de seguridad implementado, arrancar en modo físico sería peligroso.
        if value is DeviceMode.HARDWARE:
            raise ValueError("El modo 'hardware' no está disponible en esta versión")
        return value
