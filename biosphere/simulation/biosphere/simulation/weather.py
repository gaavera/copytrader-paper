"""Tiempo sintético: función determinista del instante, coherente entre variables.

No reproduce ningún día real. Las constantes climáticas son de demostración, elegidas para
parecerse a la costa de Almería.
"""

import math
import random
from datetime import UTC, datetime, timedelta
from functools import lru_cache
from typing import NamedTuple

from biosphere.core.ports import WeatherSample
from biosphere.core.provenance import Provenance
from biosphere.models.psychrometrics import saturation_pressure

PROVIDER = "sintético"


class _Day(NamedTuple):
    clearness: float
    anomaly: float
    dew_gap: float
    wind: float


@lru_cache(maxsize=4096)
def _day(seed: int, ordinal: int) -> _Day:
    rng = random.Random(f"{seed}/{ordinal}")
    clearness = min(1.0, rng.betavariate(5, 1.4) + 0.1)
    return _Day(clearness, rng.gauss(0, 1.8), rng.uniform(5, 10), rng.lognormvariate(0.8, 0.45))


@lru_cache(maxsize=16384)
def _cloud(seed: int, half_hour: int) -> float:
    return random.Random(f"{seed}/nube/{half_hour}").uniform(-1, 1)


def _blend(a: float, b: float, fraction: float) -> float:
    return a + (b - a) * fraction


class SyntheticWeather:
    def __init__(self, latitude: float, longitude: float, seed: int = 0) -> None:
        self.latitude = math.radians(latitude)
        self.longitude = longitude
        self.seed = seed

    def current(self, now: datetime) -> WeatherSample:
        utc = now.astimezone(UTC)
        solar = utc + timedelta(hours=self.longitude / 15)
        hour = solar.hour + solar.minute / 60 + solar.second / 3600
        yearday = solar.timetuple().tm_yday
        ordinal = solar.toordinal()
        today, tomorrow = _day(self.seed, ordinal), _day(self.seed, ordinal + 1)
        f = hour / 24

        declination = math.radians(23.45) * math.sin(2 * math.pi * (284 + yearday) / 365)
        sine = math.sin(self.latitude) * math.sin(declination) + math.cos(self.latitude) * math.cos(
            declination
        ) * math.cos(math.radians(15 * (hour - 12)))
        slot = utc.timestamp() / 1800
        noise = _blend(_cloud(self.seed, int(slot)), _cloud(self.seed, int(slot) + 1), slot % 1)
        clearness = today.clearness * (1 + 0.5 * (1 - today.clearness) * noise)
        radiation = max(0.0, 0.75 * 1361 * sine * min(1.0, clearness))

        mean = 18.5 + 7 * math.cos(2 * math.pi * (yearday - 215) / 365)
        mean += _blend(today.anomaly, tomorrow.anomaly, f)
        temperature = mean + (2.5 + 3 * today.clearness) * math.cos(2 * math.pi * (hour - 15) / 24)
        vapour = saturation_pressure(mean - _blend(today.dew_gap, tomorrow.dew_gap, f))
        humidity = min(98.0, 100 * vapour / saturation_pressure(temperature))
        breeze = max(0.0, math.sin(math.pi * (hour - 9) / 12)) if 9 < hour < 21 else 0.0
        wind = _blend(today.wind, tomorrow.wind, f) * (0.7 + 0.8 * breeze) * (1 + 0.2 * noise)
        return WeatherSample(
            now, temperature, humidity, radiation, max(0.2, wind), Provenance.SIMULATED, PROVIDER
        )

    def forecast(self, now: datetime, hours: int) -> list[WeatherSample]:
        raise NotImplementedError("Los pronósticos llegan con el conector meteorológico (Fase 9)")
