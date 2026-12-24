"""Invernadero virtual: física, instrumentación imperfecta y averías."""

import random
from dataclasses import dataclass
from datetime import UTC, datetime
from enum import StrEnum

from biosphere.core.actuators import ActuatorType
from biosphere.core.ports import WeatherSample
from biosphere.core.variables import VARIABLES, Variable
from biosphere.models.greenhouse import (
    PAR_UMOL_PER_J,
    CropParameters,
    Fluxes,
    Inputs,
    Outdoor,
    State,
    Structure,
    step,
)
from biosphere.models.psychrometrics import CO2_KG_PER_PPM, relative_humidity


class Fault(StrEnum):
    DROPOUT = "sin respuesta"
    STUCK = "valor congelado"
    SPIKES = "picos espurios"


@dataclass(frozen=True, slots=True)
class Instrument:
    noise: float  # desviación típica, en la unidad de la variable
    daily_drift: float  # deriva desde la última calibración (cada 30 días)
    decimals: int


INSTRUMENTS: dict[Variable, Instrument] = {
    Variable.AIR_TEMPERATURE: Instrument(0.08, 0.004, 2),
    Variable.RELATIVE_HUMIDITY: Instrument(0.5, 0.03, 1),
    Variable.ILLUMINANCE: Instrument(60, 0, 0),
    Variable.PAR: Instrument(1.5, 0, 1),
    Variable.CO2: Instrument(4, 0.4, 0),
    Variable.PH: Instrument(0.012, 0.004, 3),
    Variable.EC: Instrument(0.012, 0.002, 3),
    Variable.SUBSTRATE_MOISTURE: Instrument(0.15, 0, 2),
    Variable.ROOT_TEMPERATURE: Instrument(0.05, 0.002, 2),
    Variable.TANK_LEVEL: Instrument(0.1, 0, 1),
}


def true_values(x: State, u: Inputs, radiation: float, s: Structure) -> dict[Variable, float]:
    """Lo que leería un instrumento perfecto."""
    sun = 0.5 * s.transmissivity * radiation * PAR_UMOL_PER_J
    lamp = u.lighting * s.lamp_power * s.lamp_umol_per_j
    return {
        Variable.AIR_TEMPERATURE: x.air,
        Variable.RELATIVE_HUMIDITY: min(100.0, relative_humidity(x.air, x.vapour)),
        Variable.ILLUMINANCE: 54 * sun + 83 * lamp,
        Variable.PAR: sun + lamp,
        Variable.CO2: x.co2 / CO2_KG_PER_PPM,
        Variable.PH: x.ph,
        Variable.EC: x.salt / max(x.water, 0.1),
        Variable.SUBSTRATE_MOISTURE: 100 * x.water / s.substrate_volume,
        Variable.ROOT_TEMPERATURE: x.root,
        Variable.TANK_LEVEL: 100 * x.tank / s.tank_volume,
    }


def scheduled_fault(sensor_id: str, now: datetime) -> tuple[Fault, datetime] | None:
    """Averías deterministas: cada sensor falla de media una vez cada 40 días, de 20 a 90 min."""
    day = now.astimezone(UTC).replace(hour=0, minute=0, second=0, microsecond=0)
    rng = random.Random(f"{sensor_id}/{day.toordinal()}")
    if rng.random() > 1 / 40:
        return None
    start = rng.uniform(0, 22) * 3600
    if not start <= (now - day).total_seconds() < start + rng.uniform(20, 90) * 60:
        return None
    return rng.choice(list(Fault)), day


class VirtualGreenhouse:
    def __init__(self, state: State, crop: CropParameters, structure: Structure, rng: random.Random) -> None:
        self.state = state
        self.crop = crop
        self.structure = structure
        self.inputs = Inputs()
        self._rng = rng
        self._last: dict[str, float] = {}

    def apply(self, levels: dict[ActuatorType, float]) -> None:
        self.inputs = Inputs(**{kind.value: level for kind, level in levels.items()})

    def advance(self, weather: WeatherSample, dt: float) -> Fluxes:
        outdoor = Outdoor.from_humidity(
            weather.temperature_c,
            weather.relative_humidity_pct,
            weather.solar_radiation_w_m2,
            weather.wind_speed_m_s,
        )
        self.state, fluxes = step(self.state, self.inputs, outdoor, self.crop, self.structure, dt)
        return fluxes

    def measure(self, sensor_id: str, variable: Variable, truth: float, now: datetime) -> float | None:
        """Valor que entrega el sensor virtual: verdad + deriva + ruido, o lo que dicte la avería."""
        instrument, spec = INSTRUMENTS[variable], VARIABLES[variable]
        fault = scheduled_fault(sensor_id, now)
        if fault is not None and fault[0] is Fault.DROPOUT:
            return None
        if fault is not None and fault[0] is Fault.STUCK and sensor_id in self._last:
            return self._last[sensor_id]
        value = truth + instrument.daily_drift * (now.toordinal() % 30) + self._rng.gauss(0, instrument.noise)
        if variable in (Variable.PAR, Variable.ILLUMINANCE) and truth <= 0:
            value = 0.0
        if fault is not None and fault[0] is Fault.SPIKES and self._rng.random() < 0.3:
            value += self._rng.choice((-1, 1)) * 0.35 * (spec.maximum - spec.minimum)
        else:
            value = min(spec.maximum, max(spec.minimum, value))
        value = round(value, instrument.decimals)
        self._last[sensor_id] = value
        return value
