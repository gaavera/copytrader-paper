"""Control de calidad en línea: rango, salto brusco y valor congelado."""

from collections import defaultdict
from dataclasses import dataclass

from biosphere.core.provenance import Quality
from biosphere.core.variables import VARIABLES, Variable

#: Cambio máximo creíble por minuto. La luz queda fuera: una nube la cambia al instante.
MAX_RATE: dict[Variable, float] = {
    Variable.AIR_TEMPERATURE: 2.0,
    Variable.RELATIVE_HUMIDITY: 8.0,
    Variable.CO2: 120.0,
    Variable.PH: 0.15,
    Variable.EC: 0.4,
    Variable.SUBSTRATE_MOISTURE: 3.0,
    Variable.ROOT_TEMPERATURE: 1.0,
    Variable.TANK_LEVEL: 5.0,
}
#: Lecturas idénticas consecutivas a partir de las cuales un sensor con ruido se da por congelado.
STUCK_AFTER = 6


@dataclass(slots=True)
class _Track:
    good: float | None = None
    good_at: float = 0.0
    previous: float | None = None
    repeats: int = 0


class QualityMonitor:
    def __init__(self) -> None:
        self._tracks: defaultdict[str, _Track] = defaultdict(_Track)

    def assess(
        self, sensor_id: str, variable: Variable, value: float | None, at: float
    ) -> tuple[Quality, str]:
        """Devuelve la calidad y su motivo. `at` son segundos (marca de tiempo Unix)."""
        spec, track = VARIABLES[variable], self._tracks[sensor_id]
        if value is None:
            return Quality.BAD, "sin respuesta"
        if not spec.minimum <= value <= spec.maximum:
            return Quality.BAD, "fuera del rango del instrumento"
        track.repeats = track.repeats + 1 if value == track.previous else 0
        track.previous = value
        limit = MAX_RATE.get(variable)
        if limit is None:
            return Quality.GOOD, ""
        if track.repeats >= STUCK_AFTER and variable is not Variable.TANK_LEVEL:
            return Quality.SUSPECT, "valor congelado"
        if track.good is not None:
            minutes = max(1.0, (at - track.good_at) / 60)
            if abs(value - track.good) > limit * minutes:
                return Quality.SUSPECT, "cambio más rápido de lo físicamente creíble"
        track.good, track.good_at = value, at
        return Quality.GOOD, ""
