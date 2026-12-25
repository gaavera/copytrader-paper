"""Métodos numéricos comunes: trayectorias, estados estacionarios y sensibilidad.

Complementa a `dynamics.integrate`, que avanza en tiempo real con paso fijo. Aquí se estudian
sistemas completos fuera de línea, incluidos los **rígidos**: aquellos en los que algo cambia en
segundos (el oxígeno) y algo en horas (la biomasa). Con paso fijo, el proceso rápido obligaría a
dar millones de pasos; LSODA cambia solo a un método implícito cuando lo detecta.
"""

from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass

import numpy as np
from numpy.typing import NDArray
from scipy.integrate import solve_ivp
from scipy.optimize import root

#: Tope de evaluaciones de `solve`: ante una solución que se hace infinita, LSODA reduce el paso sin fin.
MAX_EVALUATIONS = 200_000

type Array = NDArray[np.float64]
#: d(estado)/dt a partir del tiempo y del estado.
type Field = Callable[[float, Array], Sequence[float]]
#: Instantes pedidos: lista, tupla o array de NumPy.
type Times = Sequence[float] | Array


class NumericalError(RuntimeError):
    """El método no ha encontrado una solución fiable. Nunca se devuelve una a medias."""


@dataclass(frozen=True, slots=True)
class Trajectory:
    times: Array
    states: Array  # una fila por instante, una columna por estado


def solve(
    field: Field, initial: Sequence[float] | Array, times: Times, *, rtol: float = 1e-8, atol: float = 1e-10
) -> Trajectory:
    """Integra con control de error y devuelve el estado en `times`.

    Si una entrada cambia de golpe (una bomba que arranca), hay que integrar por tramos: el método
    supone derivadas continuas.
    """
    t = np.asarray(times, dtype=np.float64)
    if t.size < 2 or not np.all(np.diff(t) > 0):
        raise ValueError("Se necesitan al menos dos instantes, en orden creciente")
    evaluations = 0

    def counted(time: float, state: Array) -> Sequence[float]:
        nonlocal evaluations
        evaluations += 1
        if evaluations > MAX_EVALUATIONS:
            raise NumericalError(f"La integración no avanza más allá de t = {time:g}")
        return field(time, state)

    result = solve_ivp(
        counted, (t[0], t[-1]), np.asarray(initial, float), method="LSODA", t_eval=t, rtol=rtol, atol=atol
    )
    states = np.asarray(result.y, dtype=np.float64).T
    if not result.success or states.shape[0] != t.size or not np.all(np.isfinite(states)):
        raise NumericalError(f"La integración no ha terminado: {result.message}")
    return Trajectory(t, states)


def jacobian(field: Field, state: Sequence[float] | Array) -> Array:
    """Cuánto cambia cada derivada al mover cada estado, por diferencias centrales."""
    x = np.asarray(state, dtype=np.float64)
    columns = []
    for i in range(x.size):
        h = 1e-6 * max(abs(x[i]), 1e-3)
        up, down = x.copy(), x.copy()
        up[i] += h
        down[i] -= h
        columns.append((np.asarray(field(0.0, up)) - np.asarray(field(0.0, down))) / (2 * h))
    return np.asarray(columns, dtype=np.float64).T


@dataclass(frozen=True, slots=True)
class SteadyState:
    state: Array
    eigenvalues: NDArray[np.complex128]

    @property
    def stable(self) -> bool:
        """Estable si toda perturbación pequeña se amortigua: autovalores con parte real negativa."""
        return bool(np.all(self.eigenvalues.real < 0))


def steady_state(field: Field, guess: Sequence[float], *, tolerance: float = 1e-8) -> SteadyState:
    """Estado en el que nada cambia, buscado desde `guess`, con su estabilidad local.

    Un sistema biológico suele tener varios (el cultivo funcionando y el reactor lavado): se obtiene
    el que alcance el método desde el punto dado, no todos. No comprueba que tenga sentido físico.
    """
    x0 = np.asarray(guess, dtype=np.float64)
    result = root(lambda x: np.asarray(field(0.0, x)), x0, tol=1e-12)
    state = np.asarray(result.x, dtype=np.float64)
    residual = np.abs(np.asarray(field(0.0, state)))
    # El criterio es el residuo, no el indicador del método, que a veces es pesimista por redondeo.
    # La comparación está escrita para que un NaN también se rechace.
    if not np.all(residual <= tolerance * np.maximum(1.0, np.abs(state))):
        raise NumericalError(f"No se ha encontrado un estado estacionario: {result.message}")
    return SteadyState(state, np.linalg.eigvals(jacobian(field, state)).astype(np.complex128))


def sensitivity(
    output: Callable[[Mapping[str, float]], float], parameters: Mapping[str, float], *, step: float = 1e-3
) -> dict[str, float]:
    """Variación porcentual de la salida por cada 1 % que cambia cada parámetro.

    Es **local**: vale alrededor de los valores dados y no ve interacciones entre parámetros.
    """
    base = output(parameters)
    if base == 0 or any(value == 0 for value in parameters.values()):
        raise ValueError("La sensibilidad relativa no está definida con una salida o un parámetro nulos")
    return {
        name: (
            output({**parameters, name: value * (1 + step)})
            - output({**parameters, name: value * (1 - step)})
        )
        / (2 * step * base)
        for name, value in parameters.items()
    }
