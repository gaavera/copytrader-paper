"""Buscar consignas guiándose por un modelo: lo que tiene que cumplir para no ser humo."""

from collections.abc import Mapping

import numpy as np
import pytest
from biosphere.intelligence.evaluation import EvaluationError
from biosphere.intelligence.optimisation import (
    Dimension,
    Space,
    expected_improvement,
    minimise,
)


#: Una función con un mínimo escondido y varios valles falsos: si la búsqueda solo bajara por la
#: pendiente, se quedaría en el primero.
def bumpy(point: Mapping[str, float]) -> float:
    x, y = point["x"], point["y"]
    return float((x - 0.3) ** 2 + (y + 0.7) ** 2 + 0.25 * np.sin(9 * x) * np.cos(9 * y))


SQUARE = Space([Dimension("x", -2.0, 2.0), Dimension("y", -2.0, 2.0)])


def test_it_beats_the_blind_start_it_came_from() -> None:
    """Si guiarse no mejora lo sorteado a ciegas, la pieza entera sobra."""
    found = minimise(bumpy, SQUARE, budget=30, seed=0)
    assert found.best_value < found.blind_best
    assert found.gain > 0.1


def test_it_beats_random_search_with_the_same_budget() -> None:
    """La comparación que importa, y con varias semillas: una búsqueda puede tener suerte."""
    budget = 25
    guided, blind = [], []
    for seed in range(5):
        guided.append(minimise(bumpy, SQUARE, budget=budget, seed=seed).best_value)
        chance = np.random.default_rng(seed)
        blind.append(min(bumpy(SQUARE.point(row)) for row in chance.random((budget, 2))))
    assert np.mean(guided) < np.mean(blind)


def test_it_spends_exactly_the_budget_and_not_one_more() -> None:
    """Cada evaluación es una simulación completa: pasarse del presupuesto no es un detalle."""
    calls = []

    def counted(point: Mapping[str, float]) -> float:
        calls.append(point)
        return bumpy(point)

    found = minimise(counted, SQUARE, budget=17, seed=1)
    assert len(calls) == 17
    assert found.budget == 17


def test_the_history_says_which_part_was_blind() -> None:
    found = minimise(bumpy, SQUARE, budget=20, seed=0)
    blind = [step for step in found.history if not step.guided]
    assert 4 <= len(blind) < 20
    assert all(step.guided for step in found.history[len(blind) :])  # a ciegas primero, luego guiado


def test_the_best_reported_is_the_best_evaluated() -> None:
    found = minimise(bumpy, SQUARE, budget=20, seed=3)
    assert found.best_value == min(step.value for step in found.history)
    assert found.best == next(s.point for s in found.history if s.value == found.best_value)


def test_an_integer_dimension_only_takes_whole_values() -> None:
    space = Space([Dimension("x", -2.0, 2.0), Dimension("switch", 0.0, 1.0, integer=True)])
    found = minimise(lambda p: abs(p["x"]) + p["switch"], space, budget=15, seed=0)
    assert {step.point["switch"] for step in found.history} <= {0.0, 1.0}


def test_a_budget_with_nothing_left_to_guide_is_refused() -> None:
    with pytest.raises(EvaluationError, match="nada que guiar"):
        minimise(bumpy, SQUARE, budget=4, seed=0)


def test_a_backwards_range_is_refused() -> None:
    with pytest.raises(EvaluationError, match="del revés"):
        Dimension("x", 2.0, -2.0)


def test_repeated_names_are_refused() -> None:
    with pytest.raises(EvaluationError, match="nombres repetidos"):
        Space([Dimension("x", 0.0, 1.0), Dimension("x", 0.0, 1.0)])


def test_an_empty_space_is_refused() -> None:
    with pytest.raises(EvaluationError, match="sin dimensiones"):
        Space([])


def test_too_many_dimensions_are_refused_instead_of_failing_quietly() -> None:
    """Por encima de diez esto deja de funcionar, y subir el presupuesto no lo arregla."""
    with pytest.raises(EvaluationError, match="deja de funcionar"):
        Space([Dimension(f"x{i}", 0.0, 1.0) for i in range(11)])


def test_improvement_is_zero_where_the_model_is_sure_and_wrong() -> None:
    """Sin incertidumbre y con peor media que lo conocido, no hay nada que esperar de ese punto."""
    mean = np.asarray([2.0])
    deviation = np.asarray([1e-12])
    assert expected_improvement(mean, deviation, best=1.0)[0] == pytest.approx(0.0, abs=1e-9)


def test_improvement_rewards_not_knowing() -> None:
    """Entre dos puntos con la misma media, se prueba el que el modelo tiene menos claro."""
    mean = np.asarray([1.0, 1.0])
    deviation = np.asarray([0.01, 0.5])
    improvement = expected_improvement(mean, deviation, best=1.0)
    assert improvement[1] > improvement[0]


def test_identical_values_do_not_break_the_model() -> None:
    """Una meseta perfecta deja la desviación en cero y rompería la normalización."""
    found = minimise(lambda _: 1.0, SQUARE, budget=12, seed=0)
    assert found.best_value == 1.0


def test_a_noisy_objective_is_declared_not_hidden() -> None:
    """Con ruido declarado el ajuste no intenta pasar por todos los puntos y sigue siendo estable."""
    chance = np.random.default_rng(0)

    def noisy(point: Mapping[str, float]) -> float:
        return bumpy(point) + float(chance.normal(0, 0.05))

    found = minimise(noisy, SQUARE, budget=25, seed=0, noise=0.05)
    assert np.isfinite(found.best_value)
