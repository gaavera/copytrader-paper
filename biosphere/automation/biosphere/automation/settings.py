"""Consignas del controlador: las del cultivo más los ajustes del usuario."""

from typing import Self

from biosphere.core.crops import CropProfile
from pydantic import BaseModel, ConfigDict, Field


class ControlSettings(BaseModel):
    """Ajustes editables. Los límites impiden consignas peligrosas."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    heating_enabled: bool = True
    ventilation_enabled: bool = True
    cooling_enabled: bool = True
    irrigation_enabled: bool = True
    dosing_enabled: bool = True
    lighting_enabled: bool = True
    heating_offset: float = Field(0, ge=-4, le=4, description="°C sobre la consigna del cultivo")
    ventilation_offset: float = Field(0, ge=-4, le=4, description="°C sobre la consigna del cultivo")
    irrigation_depletion: float = Field(0.5, ge=0.2, le=0.9, description="Fracción del agua fácil a agotar")


class Setpoints(BaseModel):
    model_config = ConfigDict(frozen=True)

    heating_day: float
    heating_night: float
    ventilation_day: float
    ventilation_night: float
    humidity_max: float
    moisture_start: float  # %
    moisture_stop: float
    ec: tuple[float, float]
    ph: tuple[float, float]
    dli: float

    @classmethod
    def derive(cls, crop: CropProfile, user: ControlSettings, capacity: float, wilting: float) -> Self:
        day, night = crop.climate.temperature_day, crop.climate.temperature_night
        easily_available = crop.root_zone.depletion_fraction.value * (capacity - wilting)
        return cls(
            heating_day=day.min + user.heating_offset,
            heating_night=night.min + 0.4 * (night.max - night.min) + user.heating_offset,
            ventilation_day=day.max - 1 + user.ventilation_offset,
            ventilation_night=night.max + user.ventilation_offset,
            humidity_max=crop.climate.relative_humidity.max,
            moisture_start=100 * (capacity - user.irrigation_depletion * easily_available),
            moisture_stop=100 * capacity,
            ec=(crop.root_zone.ec.min, crop.root_zone.ec.max),
            ph=(crop.root_zone.ph.min, crop.root_zone.ph.max),
            dli=crop.climate.daily_light_integral.min,
        )
