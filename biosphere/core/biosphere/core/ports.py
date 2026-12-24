"""Contratos entre módulos. Cada módulo implementa puertos; ninguno importa a otro directamente.

Los tipos llevan parte de la seguridad: una lectura no puede contener una predicción y una
orden caducada no es ejecutable.
"""

import math
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum
from typing import Protocol

from biosphere.core.actuators import ActuatorType
from biosphere.core.provenance import OBSERVATIONAL, Provenance, Quality
from biosphere.core.variables import Variable


def _require_aware(ts: datetime) -> None:
    if ts.tzinfo is None:
        raise ValueError("Las marcas de tiempo deben llevar zona horaria")


@dataclass(frozen=True, slots=True)
class Reading:
    sensor_id: str
    variable: Variable
    value: float | None  # None: el sensor no respondió
    ts: datetime
    quality: Quality
    source: Provenance

    def __post_init__(self) -> None:
        _require_aware(self.ts)
        if self.source not in OBSERVATIONAL:
            raise ValueError(f"Una lectura no puede tener procedencia '{self.source}'")
        if self.value is None and self.quality is not Quality.BAD:
            raise ValueError("Una lectura sin valor debe tener calidad 'bad'")
        if self.value is not None and not math.isfinite(self.value):
            raise ValueError("El valor de una lectura debe ser finito")


@dataclass(frozen=True, slots=True)
class Estimate:
    """Salida de un modelo. Es otro tipo, no una Reading con una etiqueta distinta."""

    quantity: str
    unit: str
    value: float
    lower: float | None
    upper: float | None
    ts: datetime
    source: Provenance
    model_version: str

    def __post_init__(self) -> None:
        _require_aware(self.ts)
        if self.source in OBSERVATIONAL:
            raise ValueError("Una estimación no puede declararse como medición")


class CommandOrigin(StrEnum):
    USER = "user"
    RULE = "rule"
    PID = "pid"
    OPTIMIZER = "optimizer"
    SAFETY = "safety"


@dataclass(frozen=True, slots=True)
class Command:
    """Intención de actuar. Todavía no es ejecutable."""

    actuator_id: str
    actuator: ActuatorType
    level: float  # 0 a 1
    origin: CommandOrigin
    reason: str
    issued_at: datetime
    expires_at: datetime  # una orden caducada nunca se ejecuta

    def __post_init__(self) -> None:
        _require_aware(self.issued_at)
        _require_aware(self.expires_at)
        if not 0 <= self.level <= 1:
            raise ValueError("El nivel debe estar entre 0 y 1")
        if self.expires_at <= self.issued_at:
            raise ValueError("La orden caduca antes de emitirse")


@dataclass(frozen=True, slots=True)
class WeatherSample:
    ts: datetime
    temperature_c: float
    relative_humidity_pct: float
    solar_radiation_w_m2: float
    wind_speed_m_s: float
    source: Provenance  # un pronóstico es PREDICTED
    provider: str


class WeatherProvider(Protocol):
    def current(self, now: datetime) -> WeatherSample: ...

    def forecast(self, now: datetime, hours: int) -> Sequence[WeatherSample]: ...
