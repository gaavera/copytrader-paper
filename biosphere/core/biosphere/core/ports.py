"""Contratos entre módulos. Cada módulo implementa puertos; ninguno importa a otro directamente.

Los tipos llevan parte de la seguridad: una lectura no puede contener una predicción, y una
pasarela de dispositivos solo acepta órdenes ya validadas por el supervisor de seguridad.
"""

import math
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum
from typing import Protocol

from biosphere.core.actuators import ActuatorType, ControlMode, DeviceMode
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
class ValidatedCommand:
    """Orden aceptada. Solo el supervisor de seguridad debe construirla."""

    command: Command
    applied_level: float
    adjustments: tuple[str, ...]  # límites e interbloqueos que modificaron el nivel


@dataclass(frozen=True, slots=True)
class RejectedCommand:
    command: Command
    reasons: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class ControlContext:
    now: datetime
    mode: ControlMode
    readings: Mapping[Variable, Reading]
    levels: Mapping[ActuatorType, float]


class DeviceGateway(Protocol):
    """Frontera con el mundo físico o simulado."""

    @property
    def mode(self) -> DeviceMode: ...

    def read(self) -> Sequence[Reading]: ...

    def apply(self, command: ValidatedCommand) -> None: ...


class Controller(Protocol):
    def decide(self, context: ControlContext) -> Sequence[Command]: ...


class SafetySupervisor(Protocol):
    def review(
        self, commands: Sequence[Command], context: ControlContext
    ) -> Sequence[ValidatedCommand | RejectedCommand]: ...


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


class Predictor(Protocol):
    @property
    def version(self) -> str: ...

    def predict(self, features: Mapping[str, float], at: datetime) -> Estimate: ...


class ProcessModel(Protocol):
    """Sistema dinámico dx/dt = f(x, u, d). Función pura: la usan por igual el invernadero
    virtual y el gemelo digital, de modo que no pueden divergir."""

    @property
    def state_names(self) -> tuple[str, ...]: ...

    def derivatives(
        self, state: Sequence[float], inputs: Mapping[ActuatorType, float], weather: WeatherSample
    ) -> Sequence[float]: ...
