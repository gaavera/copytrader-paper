"""Diseño de experimentos: a qué compartimento le toca cada tratamiento, y con qué n se cuenta.

Un experimento en un invernadero casi nunca falla por el análisis. Falla antes, en dos sitios:

1. **La unidad experimental está mal elegida.** Si un tratamiento se aplica a un compartimento
   entero, el compartimento es la unidad, no la planta. Medir cincuenta plantas en dos
   compartimentos no da n = 100, da **n = 2** con cincuenta submuestras cada una. Es el error más
   extendido en el trabajo de invernadero, tiene nombre —pseudorreplicación— y aquí lo impide el
   propio tipo: `Design.analyse` exige saber en qué unidad se midió cada dato y promedia dentro de
   cada unidad antes de contar nada.
2. **El experimento no tenía potencia para detectar lo que se buscaba.** Eso se sabe antes de
   empezar, no después: `minimum_difference` dice cuál es la diferencia más pequeña que ese diseño
   puede detectar. Si es mayor que el efecto que se espera, el experimento no se hace: se rediseña.

**Bloques.** Un invernadero no es homogéneo: hay una esquina más fría, una fila que recibe más sol.
Un diseño en bloques completos al azar agrupa las unidades parecidas (un bloque = una zona, o una
tanda temporal) y dentro de cada bloque sortea los tratamientos. Lo que se gana es que la
variabilidad entre zonas sale de la comparación en vez de ensuciarla.
"""

import math
import statistics
from collections import Counter
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from random import Random

from scipy.optimize import brentq
from scipy.stats import f as f_distribution
from scipy.stats import nct, t

#: Mínimo de unidades por tratamiento para que las cuentas signifiquen algo. Con una sola no hay
#: varianza dentro del tratamiento y el contraste no existe.
MINIMUM_REPLICATES = 2


class DesignError(ValueError):
    """El diseño no se sostiene: se dice antes de gastar un ciclo de cultivo en él."""


@dataclass(frozen=True, slots=True)
class Assignment:
    """Una unidad experimental con su tratamiento y su bloque."""

    unit: str
    treatment: str
    block: str


@dataclass(frozen=True, slots=True)
class Design:
    """Diseño en bloques completos al azar.

    `units_per_block` es cuántas unidades experimentales hay en cada bloque. En un bloque completo
    cada tratamiento aparece al menos una vez, así que tiene que haber un múltiplo exacto: si sobran
    unidades, el diseño ya no está equilibrado y eso cambia el análisis, así que se rechaza.
    """

    name: str
    treatments: Sequence[str]
    blocks: Sequence[str]
    units_per_block: int = 1
    seed: int | None = None

    def __post_init__(self) -> None:
        if len(set(self.treatments)) != len(self.treatments):
            raise DesignError("Hay tratamientos repetidos")
        if len(self.treatments) < 2:
            raise DesignError("Un experimento compara al menos dos tratamientos")
        if len(set(self.blocks)) != len(self.blocks):
            raise DesignError("Hay bloques repetidos")
        if not self.blocks:
            raise DesignError("Hace falta al menos un bloque")
        if self.units_per_block < 1:
            raise DesignError("Cada bloque necesita al menos una unidad por tratamiento")
        if self.replicates < MINIMUM_REPLICATES:
            raise DesignError(
                f"Con {self.replicates} repetición por tratamiento no hay varianza que comparar: "
                f"hacen falta al menos {MINIMUM_REPLICATES} bloques o unidades por bloque"
            )

    @property
    def replicates(self) -> int:
        """Unidades por tratamiento. Es el n que cuenta, y no el número de plantas medidas."""
        return len(self.blocks) * self.units_per_block

    @property
    def units(self) -> int:
        return self.replicates * len(self.treatments)

    @property
    def error_degrees_of_freedom(self) -> int:
        """Grados de libertad del error: (t−1)(b−1) en bloques completos, más las unidades extra."""
        treatments, blocks = len(self.treatments), len(self.blocks)
        return self.units - treatments - blocks + 1

    def allocate(self, unit_names: Sequence[str] | None = None) -> list[Assignment]:
        """Sortea los tratamientos dentro de cada bloque. Con semilla, el sorteo es repetible."""
        random = Random(self.seed)
        plan: list[Assignment] = []
        for block in self.blocks:
            bag = list(self.treatments) * self.units_per_block
            random.shuffle(bag)
            for position, treatment in enumerate(bag, start=1):
                plan.append(Assignment(f"{block}-U{position}", treatment, block))
        if unit_names is not None:
            if len(unit_names) != len(plan):
                raise DesignError(f"El diseño necesita {len(plan)} unidades y se han dado {len(unit_names)}")
            plan = [
                Assignment(name, assignment.treatment, assignment.block)
                for name, assignment in zip(unit_names, plan, strict=True)
            ]
        return plan

    def minimum_difference(self, sigma: float, *, power: float = 0.8, alpha: float = 0.05) -> float:
        """Diferencia más pequeña entre dos tratamientos que este diseño puede detectar.

        Se resuelve con la t no central, que es la distribución que de verdad sigue el contraste; la
        aproximación normal que se ve en muchos manuales se queda corta justo donde más importa, con
        pocas unidades.
        """
        if sigma <= 0:
            raise DesignError("La desviación típica debe ser positiva")
        if not 0 < power < 1 or not 0 < alpha < 1:
            raise DesignError("La potencia y el nivel deben estar entre 0 y 1")
        df = self.error_degrees_of_freedom
        if df < 1:
            raise DesignError("El diseño no deja grados de libertad para el error")
        critical = t.ppf(1 - alpha / 2, df)
        standard_error = sigma * math.sqrt(2 / self.replicates)

        def achieved(difference: float) -> float:
            """Potencia de un contraste bilateral: la cola más allá del valor crítico."""
            ncp = difference / standard_error
            value = float(1 - nct.cdf(critical, df, ncp) + nct.cdf(-critical, df, ncp))
            # Con un parámetro de no centralidad enorme la implementación devuelve NaN; en ese
            # punto la potencia es prácticamente uno, y tratarlo así es correcto y no un apaño.
            return 1.0 if math.isnan(value) else value

        upper = standard_error
        while achieved(upper) < power:
            upper *= 2
            if upper > 1e6 * standard_error:  # defensa: no debería ocurrir nunca
                raise DesignError("No se encuentra la diferencia detectable para esa potencia")
        return float(brentq(lambda difference: achieved(difference) - power, 1e-12, upper))

    def analyse(self, measurements: Mapping[str, Sequence[float]], plan: Sequence[Assignment]) -> "Analysis":
        """Promedia dentro de cada unidad y luego compara. En ese orden, y no al revés."""
        return analyse(measurements, plan)


@dataclass(frozen=True, slots=True)
class Analysis:
    """Resultado de comparar tratamientos, con lo que hace falta para no engañarse."""

    treatment_means: dict[str, float]
    #: Unidades experimentales por tratamiento. Este es el n, y aparece siempre.
    replicates: dict[str, int]
    #: Submuestras promediadas. Si es mayor que `replicates`, es que había pseudorreplicación y se
    #: ha evitado; aquí se deja a la vista en vez de callarlo.
    subsamples: dict[str, int]
    residual_variance: float
    degrees_of_freedom: int
    f_statistic: float
    p_value: float

    @property
    def defined(self) -> bool:
        """Si había dispersión con la que comparar. Sin ella no hay contraste, ni a favor ni en contra."""
        return not math.isnan(self.p_value)

    @property
    def significant(self) -> bool:
        """Al 5 %. Un p por debajo no dice que el efecto sea grande, solo que el ruido lo explica mal."""
        return self.p_value < 0.05  # con NaN es falso, que es lo que debe ser

    def difference(self, first: str, second: str) -> float:
        return self.treatment_means[first] - self.treatment_means[second]

    def interval(self, first: str, second: str, *, level: float = 0.95) -> tuple[float, float]:
        """Intervalo de confianza de la diferencia, corregido por todas las parejas posibles.

        Con más de dos tratamientos se hacen varias comparaciones, y sin corregir (Bonferroni) alguna
        saldría «significativa» por azar con mucha más frecuencia de la que promete el nivel.
        """
        if not self.defined:
            raise DesignError("Sin dispersión residual no hay intervalo que dar")
        pairs = math.comb(len(self.treatment_means), 2)
        critical = float(t.ppf(1 - (1 - level) / (2 * pairs), self.degrees_of_freedom))
        error = math.sqrt(self.residual_variance * (1 / self.replicates[first] + 1 / self.replicates[second]))
        centre = self.difference(first, second)
        return centre - critical * error, centre + critical * error


def analyse(measurements: Mapping[str, Sequence[float]], plan: Sequence[Assignment]) -> Analysis:
    """Análisis de la varianza con bloques, sobre las medias por unidad experimental.

    `measurements` lleva, por cada unidad experimental, todas las medidas tomadas en ella. Varias
    medidas en la misma unidad son submuestras: informan de la precisión de la medida, no del efecto
    del tratamiento, y por eso se promedian antes de comparar.
    """
    by_unit = {assignment.unit: assignment for assignment in plan}
    unknown = set(measurements) - set(by_unit)
    if unknown:
        raise DesignError(f"Hay medidas de unidades que no están en el diseño: {sorted(unknown)}")
    missing = set(by_unit) - set(measurements)
    if missing:
        raise DesignError(f"Faltan medidas de unidades del diseño: {sorted(missing)}")

    cells = Counter((a.block, a.treatment) for a in plan)
    expected = len({a.block for a in plan}) * len({a.treatment for a in plan})
    if len(cells) != expected or len(set(cells.values())) != 1:
        raise DesignError("El reparto no está equilibrado: este análisis solo vale para bloques completos")

    means: dict[str, float] = {}
    subsamples: dict[str, int] = {}
    for unit, values in measurements.items():
        if not values:
            raise DesignError(f"La unidad {unit} no tiene ninguna medida")
        means[unit] = statistics.fmean(values)
        subsamples[by_unit[unit].treatment] = subsamples.get(by_unit[unit].treatment, 0) + len(values)

    treatments = sorted({a.treatment for a in plan})
    blocks = sorted({a.block for a in plan})
    grand = statistics.fmean(means.values())
    treatment_means = {
        name: statistics.fmean([means[u] for u, a in by_unit.items() if a.treatment == name])
        for name in treatments
    }
    block_means = {
        name: statistics.fmean([means[u] for u, a in by_unit.items() if a.block == name]) for name in blocks
    }
    counts = {name: sum(1 for a in plan if a.treatment == name) for name in treatments}

    ss_treatment = sum(counts[name] * (mean - grand) ** 2 for name, mean in treatment_means.items())
    ss_block = sum(
        sum(1 for a in plan if a.block == name) * (mean - grand) ** 2 for name, mean in block_means.items()
    )
    ss_total = sum((value - grand) ** 2 for value in means.values())
    ss_error = ss_total - ss_treatment - ss_block
    df_treatment = len(treatments) - 1
    df_error = len(means) - len(treatments) - len(blocks) + 1
    if df_error < 1:
        raise DesignError("El diseño no deja grados de libertad para el error")

    # Lo que queda por debajo del redondeo no es dispersión: es aritmética de coma flotante.
    scale = max(ss_total, len(means) * grand**2)
    if ss_error <= 1e-12 * scale:
        # Sin dispersión residual el contraste no está definido. Un p de cero se leería como certeza
        # absoluta, y saldría igual con dos tratamientos idénticos.
        return Analysis(treatment_means, counts, subsamples, 0.0, df_error, math.nan, math.nan)
    mean_square_error = ss_error / df_error
    f_statistic = (ss_treatment / df_treatment) / mean_square_error
    p_value = float(f_distribution.sf(f_statistic, df_treatment, df_error))
    return Analysis(
        treatment_means=treatment_means,
        replicates=counts,
        subsamples=subsamples,
        residual_variance=mean_square_error,
        degrees_of_freedom=df_error,
        f_statistic=f_statistic,
        p_value=p_value,
    )
