"""Predicción con incertidumbre, y la comprobación de que esa incertidumbre es honesta.

Una predicción sin banda es una opinión. El conjunto del filtro ya es una muestra de estados
posibles, así que propagarlo hacia delante da directamente una distribución: no hace falta inventar
un intervalo de confianza con una fórmula que no se cumple.

Lo importante no es dibujar la banda, es **comprobar que vale lo que dice**. Una banda del 80 % que
contiene al valor verdadero el 40 % de las veces es peor que no dar banda, porque invita a confiar.
Aquí se mide con dos cosas:

- **Cobertura:** qué fracción de las veces el valor verdadero cae dentro de la banda. Si la banda
  es del 80 %, debería salir cerca de 0,8. Menos, la predicción se cree más de lo que sabe; mucho
  más, es tan ancha que no dice nada.
- **CRPS** (*continuous ranked probability score*): el error medio de la distribución completa, en
  las unidades de la variable. Generaliza el error absoluto, al que se reduce si la predicción es
  una sola cifra, así que permite comparar un gemelo con banda contra uno sin ella.

Una predicción no es una medida, y tampoco es el estado estimado: es un valor futuro calculado
(`Provenance.PREDICTED`).
"""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass

import numpy as np
from biosphere.core.provenance import Provenance
from biosphere.models.assimilation import EnsembleFilter
from biosphere.models.numerics import Array
from biosphere.models.twin import SystemDriver

#: Niveles de banda admitidos. Fuera de aquí la cobertura no se puede comprobar con pocos miembros.
MINIMUM_LEVEL, MAXIMUM_LEVEL = 0.5, 0.99


@dataclass(frozen=True, slots=True)
class Band:
    """Una magnitud predicha en un instante: valor central y banda, en sus unidades."""

    quantity: str
    median: float
    lower: float
    upper: float
    level: float
    members: tuple[float, ...]
    origin: Provenance = Provenance.PREDICTED

    def contains(self, value: float) -> bool:
        return self.lower <= value <= self.upper

    @property
    def width(self) -> float:
        return self.upper - self.lower

    def crps(self, observed: float) -> float:
        """Error de la distribución completa frente a un valor observado, en sus unidades.

        Se calcula con la forma de muestra: media de |x_i − y| menos la mitad de la dispersión
        interna media. Con un solo miembro se reduce al error absoluto, que es lo que permite
        comparar una predicción con banda contra una sin banda.
        """
        sample = np.asarray(self.members, dtype=np.float64)
        spread = float(np.abs(sample[:, None] - sample[None, :]).mean())
        return float(np.abs(sample - observed).mean()) - spread / 2


@dataclass(frozen=True, slots=True)
class Forecast:
    """Predicción completa: un horizonte de instantes, cada uno con sus bandas."""

    seconds: tuple[float, ...]
    bands: tuple[Mapping[str, Band], ...]
    level: float

    def at(self, seconds: float) -> Mapping[str, Band]:
        """Bandas del instante pedido, que debe ser uno de los calculados."""
        index = self.seconds.index(seconds)
        return self.bands[index]

    def series(self, quantity: str) -> tuple[Band, ...]:
        return tuple(step[quantity] for step in self.bands)


def _band(quantity: str, sample: Array, level: float) -> Band:
    tail = (1 - level) / 2
    lower, median, upper = np.quantile(sample, [tail, 0.5, 1 - tail])
    return Band(quantity, float(median), float(lower), float(upper), level, tuple(sample.tolist()))


def predict(
    ensemble: EnsembleFilter,
    inputs: Mapping[str, float],
    horizon_seconds: Sequence[float],
    *,
    level: float = 0.8,
) -> Forecast:
    """Propaga el conjunto hacia delante **sin asimilar nada** y devuelve las bandas.

    No modifica el filtro: la predicción es una pregunta sobre el futuro, no un avance del gemelo.
    Supone que las entradas se mantienen durante todo el horizonte; una política de control que
    cambie con el tiempo se simula por tramos.
    """
    if not MINIMUM_LEVEL <= level <= MAXIMUM_LEVEL:
        raise ValueError(f"Nivel de banda fuera de {MINIMUM_LEVEL}-{MAXIMUM_LEVEL}: {level}")
    times = tuple(float(t) for t in horizon_seconds)
    if not times or any(later <= earlier for earlier, later in zip((0.0, *times), times, strict=False)):
        raise ValueError("El horizonte debe ser una secuencia creciente de instantes positivos")

    driver: SystemDriver = ensemble.driver
    members = ensemble.members.copy()
    bands, previous = [], 0.0
    for moment in times:
        members = np.array(
            [driver.advance(tuple(member), inputs, moment - previous) for member in members],
            dtype=np.float64,
        )
        # El mismo ruido de proceso que usa el filtro: si no, la banda saldría más estrecha de lo
        # que el propio filtro cree, que es la forma más fácil de prometer precisión inexistente.
        members = members + ensemble.perturbation(moment - previous, members.shape)
        observed = np.array([list(driver.observe(tuple(member)).values()) for member in members])
        names = list(driver.observe(tuple(members[0])))
        bands.append({name: _band(name, observed[:, i], level) for i, name in enumerate(names)})
        previous = moment
    return Forecast(times, tuple(bands), level)


@dataclass(frozen=True, slots=True)
class Calibration:
    """Cuánto se puede creer una banda, medido contra lo que pasó de verdad."""

    quantity: str
    level: float
    coverage: float  # fracción de veces que el valor verdadero cayó dentro
    crps: float
    width: float  # anchura media de la banda, en las unidades de la variable
    count: int

    @property
    def honest(self) -> bool:
        """Si la cobertura observada está razonablemente cerca de la prometida.

        El margen es de un 10 % absoluto: con pocas comprobaciones no se puede pedir más, y
        exigirlo daría una sensación de precisión que la muestra no sostiene.
        """
        return abs(self.coverage - self.level) <= 0.1


def calibration(bands: Sequence[Band], truth: Sequence[float]) -> Calibration:
    """Compara una serie de bandas con los valores verdaderos correspondientes."""
    if len(bands) != len(truth) or not bands:
        raise ValueError("Hacen falta tantas bandas como valores verdaderos, y al menos uno")
    quantities = {band.quantity for band in bands}
    levels = {band.level for band in bands}
    if len(quantities) != 1 or len(levels) != 1:
        raise ValueError("Todas las bandas deben ser de la misma magnitud y el mismo nivel")
    inside = [band.contains(value) for band, value in zip(bands, truth, strict=True)]
    return Calibration(
        quantity=quantities.pop(),
        level=levels.pop(),
        coverage=sum(inside) / len(inside),
        crps=float(np.mean([band.crps(value) for band, value in zip(bands, truth, strict=True)])),
        width=float(np.mean([band.width for band in bands])),
        count=len(bands),
    )
