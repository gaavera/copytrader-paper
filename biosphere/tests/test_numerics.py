"""Métodos numéricos contra problemas con solución exacta conocida."""

import math

import numpy as np
import pytest
from biosphere.models.numerics import NumericalError, jacobian, sensitivity, solve, steady_state


def test_solves_a_stiff_system_accurately() -> None:
    """Un proceso rápido (1000 1/h) sigue a uno lento (1 1/h): escalas de tiempo como las del oxígeno."""
    calls = 0

    def field(_: float, y):
        nonlocal calls
        calls += 1
        return [-y[0], 1000 * (y[0] - y[1])]

    result = solve(field, [1.0, 0.0], [0.0, 1.0, 5.0])
    slow = np.exp(-result.times)
    fast = 1000 / 999 * (np.exp(-result.times) - np.exp(-1000 * result.times))
    np.testing.assert_allclose(result.states, np.column_stack([slow, fast]), atol=1e-7)
    # Un método explícito estable necesitaría unos 1800 pasos, con cuatro evaluaciones cada uno
    assert calls < 2000


def test_oscillator_conserves_energy() -> None:
    result = solve(lambda _, y: [y[1], -y[0]], [1.0, 0.0], np.linspace(0, 20, 50))
    np.testing.assert_allclose((result.states**2).sum(axis=1), 1, atol=1e-6)


def test_failures_are_not_returned_as_results() -> None:
    with np.errstate(over="ignore"), pytest.raises(NumericalError):  # y' = y² se hace infinita en t = 1
        solve(lambda _, y: [y[0] ** 2], [1.0], [0.0, 2.0])
    with pytest.raises(NumericalError):  # y' = 1 + y² no tiene equilibrio
        steady_state(lambda _, y: [1 + y[0] ** 2], [0.5])
    with pytest.raises(ValueError, match="creciente"):
        solve(lambda _, y: [0.0], [1.0], [1.0, 0.0])


def test_steady_states_and_stability_of_logistic_growth() -> None:
    """y' = y(1 − y/3): el vacío es inestable y la capacidad de carga, estable."""

    def logistic(_: float, y):
        return [y[0] * (1 - y[0] / 3)]

    empty, full = steady_state(logistic, [0.01]), steady_state(logistic, [2.5])
    assert empty.state[0] == pytest.approx(0, abs=1e-8)
    assert not empty.stable
    assert full.state[0] == pytest.approx(3)
    assert full.stable
    assert full.eigenvalues[0] == pytest.approx(-1, rel=1e-5)


def test_jacobian_orientation() -> None:
    matrix = jacobian(lambda _, y: [2 * y[0] + 3 * y[1], y[0] * y[1]], [4.0, 5.0])
    np.testing.assert_allclose(matrix, [[2, 3], [5, 4]], rtol=1e-6)


def test_sensitivity_of_a_power_law_is_its_exponents() -> None:
    result = sensitivity(lambda p: p["a"] ** 2 * math.sqrt(p["b"]) / p["c"], {"a": 3.0, "b": 2.0, "c": 7.0})
    assert result == pytest.approx({"a": 2, "b": 0.5, "c": -1}, rel=1e-5)
    with pytest.raises(ValueError, match="nulos"):
        sensitivity(lambda p: p["a"], {"a": 0.0})
