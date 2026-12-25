"""Calibración de instrumentos: lo que convierte una lectura en un dato defendible.

Un sensor se ensucia, se desplaza y se sustituye. Sin un historial de calibraciones no se puede
responder a la única pregunta que importa cuando alguien discute un resultado: **¿era bueno el dato
de hace tres meses?** Este módulo no habla con ningún equipo ni con la base de datos: hace las
cuentas y dice lo que se puede y lo que no se puede afirmar con los patrones que haya.

Una calibración es comparar lo que el sensor lee con un **patrón** de valor conocido. De ahí sale una
corrección, y de la serie de correcciones, la deriva.

**La regla que más se incumple en la práctica:** con un solo punto de patrón se puede corregir el
cero y nada más. Afirmar una ganancia con un único punto es inventar una recta a partir de un punto,
y aquí el tipo lo impide: `gain` vale 1 y se dice que es un ajuste de un solo punto.
"""

import math
import statistics
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime, timedelta
from itertools import pairwise

#: Diferencia mínima entre patrones para poder hablar de ganancia, en fracción del recorrido usado.
MINIMUM_SPAN = 1e-9


@dataclass(frozen=True, slots=True)
class Point:
    """Una comparación: el patrón valía `reference` y el sensor leyó `measured`."""

    ts: datetime
    reference: float
    measured: float
    standard: str = ""  # qué patrón se usó; sin esto la calibración no es trazable

    def __post_init__(self) -> None:
        if self.ts.tzinfo is None:
            raise ValueError("La fecha de una calibración debe llevar zona horaria")
        if not math.isfinite(self.reference) or not math.isfinite(self.measured):
            raise ValueError("Una calibración con valores no finitos no es una calibración")


@dataclass(frozen=True, slots=True)
class Fit:
    """Corrección deducida de los puntos: `reference ≈ (measured − offset) / gain`."""

    offset: float
    gain: float
    residual: float  # desviación típica de lo que la recta no explica, en unidades de la variable
    points: int
    lowest: float  # patrón más bajo usado
    highest: float
    at: datetime

    @property
    def single_point(self) -> bool:
        """Un ajuste de un solo punto corrige el cero y no afirma nada sobre la ganancia."""
        return self.gain == 1.0 and self.lowest == self.highest

    def correct(self, measured: float) -> float:
        """Aplica la corrección a una lectura cruda."""
        return (measured - self.offset) / self.gain

    def covers(self, value: float) -> bool:
        """Si el valor cae dentro del intervalo de patrones usados.

        Fuera de él la corrección es una extrapolación: se puede hacer, pero hay que saberlo.
        """
        return self.lowest <= value <= self.highest


def fit(points: Sequence[Point]) -> Fit:
    """Ajusta la corrección por mínimos cuadrados. Con un punto, solo el cero."""
    if not points:
        raise ValueError("Sin puntos no hay calibración")
    latest = max(point.ts for point in points)
    references = [point.reference for point in points]
    measurements = [point.measured for point in points]
    low, high = min(references), max(references)

    if high - low <= MINIMUM_SPAN * max(1.0, abs(high)):
        # Todos los patrones valen lo mismo: solo se puede promediar el error de cero.
        offset = statistics.fmean(m - r for m, r in zip(measurements, references, strict=True))
        residual = statistics.stdev(measurements) if len(points) > 2 else 0.0
        return Fit(offset, 1.0, residual, len(points), low, low, latest)

    gain, intercept = _least_squares(references, measurements)
    predicted = [gain * r + intercept for r in references]
    errors = [m - p for m, p in zip(measurements, predicted, strict=True)]
    residual = math.sqrt(sum(e * e for e in errors) / (len(points) - 2)) if len(points) > 2 else 0.0
    return Fit(intercept, gain, residual, len(points), low, high, latest)


def _least_squares(x: Sequence[float], y: Sequence[float]) -> tuple[float, float]:
    mean_x, mean_y = statistics.fmean(x), statistics.fmean(y)
    sxx = sum((value - mean_x) ** 2 for value in x)
    sxy = sum((a - mean_x) * (b - mean_y) for a, b in zip(x, y, strict=True))
    slope = sxy / sxx
    return slope, mean_y - slope * mean_x


@dataclass(frozen=True, slots=True)
class Status:
    """Qué se sabe hoy de un instrumento: cuándo se calibró, cuánto deriva y si toca."""

    last: datetime | None
    days_since: float | None
    interval_days: float
    drift_per_day: float | None  # del cero, en unidades de la variable
    calibrations: int

    @property
    def overdue(self) -> bool:
        """Un instrumento sin calibrar nunca está vencido por definición, no por omisión."""
        return self.days_since is None or self.days_since > self.interval_days

    @property
    def due_in_days(self) -> float | None:
        return None if self.days_since is None else self.interval_days - self.days_since

    @property
    def expected_error(self) -> float | None:
        """Error de cero que cabe esperar hoy si la deriva sigue el ritmo observado."""
        if self.drift_per_day is None or self.days_since is None:
            return None
        return abs(self.drift_per_day) * self.days_since


def drift_per_day(history: Sequence[Fit]) -> float | None:
    """Ritmo al que se mueve el cero entre calibraciones consecutivas.

    Hacen falta al menos dos calibraciones separadas en el tiempo: con una sola no hay deriva que
    medir, y devolver cero sería afirmar que no deriva.
    """
    ordered = sorted(history, key=lambda f: f.at)
    pairs = [
        (later.offset - earlier.offset) / days
        for earlier, later in pairwise(ordered)
        if (days := (later.at - earlier.at).total_seconds() / 86400) > 0
    ]
    return statistics.fmean(pairs) if pairs else None


def status(history: Sequence[Fit], now: datetime, *, interval_days: float = 90.0) -> Status:
    """Estado de calibración de un instrumento en un instante dado."""
    if interval_days <= 0:
        raise ValueError(f"El intervalo de calibración debe ser positivo: {interval_days}")
    if now.tzinfo is None:
        raise ValueError("La fecha debe llevar zona horaria")
    if not history:
        return Status(None, None, interval_days, None, 0)
    last = max(f.at for f in history)
    if last > now:
        raise ValueError("Hay una calibración fechada en el futuro")
    return Status(
        last=last,
        days_since=(now - last).total_seconds() / 86400,
        interval_days=interval_days,
        drift_per_day=drift_per_day(history),
        calibrations=len(history),
    )


def next_due(history: Sequence[Fit], *, interval_days: float = 90.0) -> datetime | None:
    """Cuándo toca la siguiente. Sin historial no hay fecha: toca ya."""
    if not history:
        return None
    return max(f.at for f in history) + timedelta(days=interval_days)
