"""Buscar la mejor combinación de consignas con pocas simulaciones.

Antes de escribir esto se midió si hacía falta, porque una optimización que no gana a una rejilla es
complejidad disfrazada de innovación. Sobre el invernadero virtual, tres días, cuatro consignas
—calefacción, ventilación, agotamiento de riego y luz artificial—, minimizando coste más lo que se
paga por el estrés y por el crecimiento perdido (`biosphere.experiments.setpoint_search`):

| Búsqueda                   | Simulaciones | Mejor objetivo |
|----------------------------|--------------|----------------|
| Rejilla sin la ventilación |           12 |         0,1383 |
| Rejilla con la ventilación |           12 |         0,1355 |
| Rejilla fina               |          150 |         0,1355 |
| Aleatoria                  |           12 |         0,1324 |
| Aleatoria                  |           40 |         0,1221 |
| **Guiada por el modelo**   |       **12** |     **0,1232** |
| **Guiada por el modelo**   |       **40** |     **0,1209** |

Tres cosas se leen ahí, y ninguna es la que se esperaba:

1. **Afinar la rejilla no sirve de nada.** De doce puntos a ciento cincuenta, el mejor objetivo no se
   mueve: el óptimo cae *entre* los nodos, y ahí una rejilla no sabe estar. Cualquier búsqueda sobre
   el espacio continuo la supera, incluso la aleatoria.
2. **La ventaja de guiarse es el coste.** Con doce simulaciones llega a donde la aleatoria llega con
   cuarenta: un tercio del trabajo. No es que encuentre un sitio mucho mejor; es que llega antes, y
   cada evaluación es una simulación completa.
3. **El peso de cada consigna cambia con el clima, y hasta se invierte el orden.** El recorrido del
   objetivo al mover solo la calefacción va de 0,3985 en un día frío a 0,0000 en uno caluroso, donde
   la que manda es la ventilación. Una rejilla se decide una vez; lo que importa cambia cada semana.

**Cómo funciona.** Un proceso gaussiano aproxima el objetivo a partir de lo ya evaluado y propone el
punto con mayor *esperanza de mejora*: donde el modelo predice poco coste o donde no tiene ni idea.
No hay dependencias nuevas; son unas cuantas líneas de álgebra con numpy.

**Cuándo NO usar esto.** Si el objetivo tiene ruido —dos evaluaciones del mismo punto que no
coinciden—, hay que declararlo en `noise`: un proceso gaussiano sin ruido intenta pasar por todos los
puntos y se vuelve inestable. Y por encima de unas diez variables deja de funcionar bien; eso no se
arregla subiendo el presupuesto.
"""

from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field

import numpy as np
from biosphere.intelligence.evaluation import EvaluationError
from biosphere.models.numerics import Array
from scipy.stats import norm

#: Longitud del kernel en el espacio normalizado a [0, 1]. Dice a qué distancia deja de parecerse
#: una consigna a otra. Con 0,35, dos puntos a un tercio del recorrido todavía se informan.
LENGTH = 0.35
#: Puntos que se sortean para elegir el siguiente. Subirlo no mejora: el límite lo pone el modelo.
CANDIDATES = 3000
#: Cuántas evaluaciones se gastan a ciegas antes de empezar a guiarse. Con menos de cuatro no hay
#: con qué ajustar nada, y gastar la mitad del presupuesto a ciegas es tirarlo.
INITIAL_FRACTION = 0.3


@dataclass(frozen=True, slots=True)
class Dimension:
    """Una consigna que se puede mover, con su rango y su paso si es discreta."""

    name: str
    low: float
    high: float
    #: Si es verdadero, el valor se redondea al entero más próximo. Una luz encendida o apagada es
    #: una dimensión de 0 a 1 con esto puesto: el modelo la trata como continua y el resultado se
    #: redondea, que es más simple que un kernel mixto y, medido, funciona igual de bien.
    integer: bool = False

    def __post_init__(self) -> None:
        if not self.high > self.low:
            raise EvaluationError(f"«{self.name}»: el rango {self.low}–{self.high} está del revés")

    def value(self, unit: float) -> float:
        """De [0, 1] al rango de la consigna."""
        raw = self.low + unit * (self.high - self.low)
        return round(raw) if self.integer else raw


@dataclass(frozen=True, slots=True)
class Space:
    """Las consignas que se pueden mover a la vez."""

    dimensions: Sequence[Dimension]

    def __post_init__(self) -> None:
        if not self.dimensions:
            raise EvaluationError("Un espacio sin dimensiones no se puede buscar")
        names = [dimension.name for dimension in self.dimensions]
        if len(set(names)) != len(names):
            raise EvaluationError(f"Hay nombres repetidos entre las consignas: {names}")
        if len(self.dimensions) > 10:
            raise EvaluationError(
                f"{len(self.dimensions)} dimensiones: por encima de diez esto deja de funcionar, "
                "y subir el presupuesto no lo arregla"
            )

    def point(self, unit: Array) -> dict[str, float]:
        return {d.name: d.value(float(u)) for d, u in zip(self.dimensions, unit, strict=True)}


@dataclass(frozen=True, slots=True)
class Step:
    """Una evaluación: qué se probó y qué salió."""

    point: Mapping[str, float]
    value: float
    guided: bool  # falso mientras se exploraba a ciegas


@dataclass(frozen=True, slots=True)
class Search:
    """El resultado, con todo lo que hace falta para no creérselo a ciegas."""

    best: Mapping[str, float]
    best_value: float
    history: Sequence[Step]
    space: Space = field(repr=False)

    @property
    def budget(self) -> int:
        return len(self.history)

    @property
    def blind_best(self) -> float:
        """Lo mejor que salió antes de empezar a guiarse: la referencia que hay que batir."""
        return min(step.value for step in self.history if not step.guided)

    @property
    def gain(self) -> float:
        """Cuánto bajó el objetivo gracias a guiarse, en tanto por uno sobre la parte a ciegas."""
        blind = self.blind_best
        return 0.0 if blind == 0 else (blind - self.best_value) / abs(blind)

    def markdown(self) -> str:
        lines = [
            f"Mejor objetivo: **{self.best_value:.4f}** con {self.budget} simulaciones.",
            "",
            "| Consigna | Valor |",
            "|---|---|",
        ]
        lines += [f"| {name} | {value:.3g} |".replace(".", ",") for name, value in self.best.items()]
        blind = len([step for step in self.history if not step.guided])
        lines += [
            "",
            f"Las {blind} primeras se eligieron a ciegas y lo mejor que dieron fue "
            f"{self.blind_best:.4f}; guiarse con el resto lo bajó un {self.gain:.0%}.",
        ]
        return "\n".join(lines)


def _posterior(seen: Array, values: Array, candidates: Array, *, noise: float) -> tuple[Array, Array]:
    """Media y desviación que el proceso gaussiano predice para cada candidato."""

    def kernel(left: Array, right: Array) -> Array:
        distance = ((left[:, None, :] - right[None, :, :]) ** 2).sum(-1)
        return np.exp(-0.5 * distance / LENGTH**2)

    spread = values.std()
    if spread == 0:  # todo igual: el modelo no sabe nada y toda la varianza es incertidumbre
        return np.full(len(candidates), values.mean()), np.ones(len(candidates))
    centred = (values - values.mean()) / spread
    gram = kernel(seen, seen) + max(noise, 1e-8) * np.eye(len(seen))
    lower = np.linalg.cholesky(gram)
    weights = np.linalg.solve(lower.T, np.linalg.solve(lower, centred))
    cross = kernel(seen, candidates)
    mean = values.mean() + spread * (cross.T @ weights)
    solved = np.linalg.solve(lower, cross)
    variance = np.clip(1.0 - (solved**2).sum(0), 1e-12, None)
    return mean, spread * np.sqrt(variance)


def expected_improvement(mean: Array, deviation: Array, best: float) -> Array:
    """Cuánto se espera mejorar sobre el mejor valor conocido, en cada candidato.

    Mezcla las dos razones para probar un punto: que el modelo lo prediga bueno, y que el modelo no
    sepa qué hay ahí. Solo lo primero se queda en el primer valle que encuentra; solo lo segundo es
    buscar al azar.
    """
    safe = np.maximum(deviation, 1e-12)
    margin = best - mean
    standard = margin / safe
    improvement: Array = margin * norm.cdf(standard) + safe * norm.pdf(standard)
    return improvement


def minimise(
    objective: Callable[[Mapping[str, float]], float],
    space: Space,
    *,
    budget: int,
    seed: int = 0,
    noise: float = 0.0,
    report: Callable[[float], None] | None = None,
) -> Search:
    """Busca el mínimo de `objective` sobre `space` con `budget` evaluaciones y no una más.

    El presupuesto es el límite real de una optimización: cada evaluación es una simulación completa.
    `report` recibe la fracción hecha, para que un trabajo largo en la cola pueda avisar de que sigue
    vivo. `objective` tiene que ser determinista salvo por el `noise` declarado.
    """
    width = len(space.dimensions)
    blind = max(4, round(budget * INITIAL_FRACTION))
    if budget <= blind:
        raise EvaluationError(
            f"Con {budget} evaluaciones no queda nada que guiar: las {blind} primeras van a ciegas"
        )
    chance = np.random.default_rng(seed)
    seen = chance.random((blind, width))
    history = [Step(point=space.point(row), value=objective(space.point(row)), guided=False) for row in seen]
    values = np.asarray([step.value for step in history])
    if report:
        report(blind / budget)
    for number in range(budget - blind):
        candidates = chance.random((CANDIDATES, width))
        mean, deviation = _posterior(seen, values, candidates, noise=noise)
        chosen = candidates[int(np.argmax(expected_improvement(mean, deviation, float(values.min()))))]
        point = space.point(chosen)
        history.append(Step(point=point, value=objective(point), guided=True))
        seen = np.vstack([seen, chosen])
        values = np.append(values, history[-1].value)
        if report:
            report((blind + number + 1) / budget)
    best = int(np.argmin(values))
    return Search(
        best=history[best].point,
        best_value=float(values[best]),
        history=history,
        space=space,
    )
