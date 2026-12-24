"""Integrador genérico de sistemas dinámicos.

Este módulo no sabe nada de invernaderos: integra cualquier sistema cuyo estado sea una tupla
nombrada de números reales. El invernadero es el primer sistema que lo usa; el biorreactor y el
tratamiento de aguas usarán el mismo código sin tocarlo.

Dos decisiones deliberadas:

1. **El paso se comprueba, no se adapta.** Un paso mayor que el límite de estabilidad del sistema
   devolvería números sin sentido con apariencia de resultado, así que se rechaza.
2. **Los flujos se promedian con los mismos pesos que el estado.** Un flujo es un diagnóstico del
   paso (cuánta agua, cuánta energía), y si se tomara solo el de la primera evaluación los balances
   no cerrarían.
"""

from collections.abc import Callable, Sequence
from dataclasses import dataclass
from typing import Protocol

#: Derivadas del sistema en un estado: devuelve d(estado)/dt y los flujos de ese instante.
#: El estado y los flujos son tuplas nombradas, para que cada posición tenga nombre y unidad.
type Derivatives[StateT: tuple[float, ...], FluxT: tuple[float, ...]] = Callable[
    [StateT], tuple[Sequence[float], FluxT]
]


@dataclass(frozen=True, slots=True)
class StateSpec:
    """Descripción de una variable de estado: sin unidad declarada no se puede comprobar nada."""

    name: str
    unit: str
    description: str
    minimum: float | None = None
    maximum: float | None = None

    def check(self, value: float) -> str | None:
        """Devuelve el motivo si el valor sale del dominio físico, o None si es admisible."""
        if value != value:  # NaN
            return f"{self.name}: valor no numérico"
        if self.minimum is not None and value < self.minimum:
            return f"{self.name}: {value:.4g} {self.unit} por debajo del mínimo físico {self.minimum:g}"
        if self.maximum is not None and value > self.maximum:
            return f"{self.name}: {value:.4g} {self.unit} por encima del máximo físico {self.maximum:g}"
        return None


class DynamicSystem(Protocol):
    """Contrato que cumple todo sistema integrable por este motor.

    Un complemento que no declare su versión, sus estados con unidades y su paso máximo no se
    registra: sin eso no hay forma de saber si un resultado es válido.
    """

    @property
    def slug(self) -> str: ...

    @property
    def title(self) -> str: ...

    @property
    def version(self) -> str: ...

    @property
    def states(self) -> tuple[StateSpec, ...]: ...

    @property
    def max_step_seconds(self) -> float: ...


def check_domain(states: Sequence[StateSpec], values: Sequence[float]) -> list[str]:
    """Motivos por los que el estado sale del dominio declarado. Lista vacía: estado admisible."""
    if len(states) != len(values):
        raise ValueError(f"El sistema declara {len(states)} estados y se han dado {len(values)}")
    return [reason for spec, value in zip(states, values, strict=True) if (reason := spec.check(value))]


def integrate[StateT: tuple[float, ...], FluxT: tuple[float, ...]](
    x: StateT, derivatives: Derivatives[StateT, FluxT], dt: float, max_step: float
) -> tuple[StateT, FluxT]:
    """Un paso de Runge-Kutta de cuarto orden con entradas constantes dentro del paso.

    Devuelve el estado nuevo y los flujos medios del paso. Aritmética idéntica a la que tenía el
    invernadero antes de extraer este módulo: un test de regresión lo comprueba cifra a cifra.
    """
    if not 0 < dt <= max_step:
        raise ValueError(f"Paso de integración fuera de rango: {dt} s")
    build = type(x)._make  # type: ignore[attr-defined]
    k1, f1 = derivatives(x)
    k2, f2 = derivatives(build(a + dt / 2 * k for a, k in zip(x, k1, strict=True)))
    k3, f3 = derivatives(build(a + dt / 2 * k for a, k in zip(x, k2, strict=True)))
    k4, f4 = derivatives(build(a + dt * k for a, k in zip(x, k3, strict=True)))
    state: StateT = build(
        a + dt / 6 * (p + 2 * q + 2 * r + v) for a, p, q, r, v in zip(x, k1, k2, k3, k4, strict=True)
    )
    fluxes: FluxT = type(f1)._make(  # type: ignore[attr-defined]
        (a + 2 * b + 2 * c + d) / 6 for a, b, c, d in zip(f1, f2, f3, f4, strict=True)
    )
    return state, fluxes
