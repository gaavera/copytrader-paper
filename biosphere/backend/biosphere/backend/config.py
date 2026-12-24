from pathlib import Path

from biosphere.core.actuators import DeviceMode
from pydantic import Field, PostgresDsn, SecretStr, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="BIOSPHERE_", env_file=".env", extra="ignore")

    database_url: PostgresDsn
    device_mode: DeviceMode = DeviceMode.SIMULATED
    secret_key: SecretStr = Field(min_length=32)  # firma las sesiones
    secure_cookies: bool = False  # True al servir por HTTPS
    crops_dir: Path = Path("datasets/crops")
    history_days: int = Field(14, ge=1, le=60)  # histórico simulado en el primer arranque

    @field_validator("device_mode")
    @classmethod
    def _hardware_not_available(cls, value: DeviceMode) -> DeviceMode:
        # Sin adaptador ni confirmación de estado del equipo, el modo físico sería peligroso.
        if value is DeviceMode.HARDWARE:
            raise ValueError("El modo 'hardware' no está disponible en esta versión")
        return value
