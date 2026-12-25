"""Diseño de experimentos: la unidad experimental, el sorteo y la potencia."""

import math

import numpy as np
import pytest
from biosphere.experiments.design import Assignment, Design, DesignError, analyse


def design(**kwargs: object) -> Design:
    base: dict[str, object] = {
        "name": "riego",
        "treatments": ("control", "riego-alto"),
        "blocks": ("norte", "centro", "sur"),
    }
    return Design(**(base | kwargs))  # type: ignore[arg-type]


def test_a_block_holds_every_treatment_and_the_draw_is_repeatable() -> None:
    plan = design(seed=7).allocate()
    assert len(plan) == 6
    for block in ("norte", "centro", "sur"):
        inside = [a.treatment for a in plan if a.block == block]
        assert sorted(inside) == ["control", "riego-alto"]  # bloque completo
    assert plan == design(seed=7).allocate()  # misma semilla, mismo sorteo
    assert any(design(seed=other).allocate() != plan for other in range(1, 20)), (
        "sin semilla fija el sorteo debe cambiar"
    )


def test_the_n_that_counts_is_the_number_of_compartments() -> None:
    """Dos compartimentos y cincuenta plantas no son n = 100."""
    plan = design(blocks=("a", "b"), seed=1).allocate()
    small = design(blocks=("a", "b"))
    assert small.replicates == 2  # dos unidades por tratamiento, no cincuenta
    measurements = {a.unit: [10.0 + i * 0.01 for i in range(50)] for a in plan}
    result = analyse(measurements, plan)
    assert result.replicates == {"control": 2, "riego-alto": 2}
    assert result.subsamples == {"control": 100, "riego-alto": 100}  # y se dice cuántas se promediaron


def test_subsamples_do_not_inflate_the_evidence() -> None:
    """Medir cuarenta plantas donde había una no convierte tres compartimentos en más."""
    plan = design(seed=3).allocate()
    rng = np.random.default_rng(0)
    value = {a.unit: (a.treatment == "riego-alto") + rng.normal(0, 0.5) for a in plan}
    few = analyse({unit: [v] for unit, v in value.items()}, plan)
    many = analyse({unit: [v] * 40 for unit, v in value.items()}, plan)
    assert few.defined and 0 < few.p_value < 1
    assert many.p_value == pytest.approx(few.p_value)
    assert many.degrees_of_freedom == few.degrees_of_freedom == 2


def test_the_design_refuses_what_cannot_be_analysed() -> None:
    with pytest.raises(DesignError, match="al menos dos tratamientos"):
        design(treatments=("control",))
    with pytest.raises(DesignError, match="repetidos"):
        design(treatments=("control", "control"))
    with pytest.raises(DesignError, match="no hay varianza que comparar"):
        design(blocks=("norte",))  # un solo bloque y una unidad: nada que comparar
    with pytest.raises(DesignError, match="al menos un bloque"):
        design(blocks=())


def test_blocks_take_the_zone_effect_out_of_the_comparison() -> None:
    """Para eso existen los bloques: la esquina fría deja de ensuciar la comparación."""
    plan = design(blocks=("norte", "centro", "sur"), seed=5).allocate()
    effect = {"control": 0.0, "riego-alto": 0.8}
    zone = {"norte": -3.0, "centro": 0.0, "sur": 3.0}  # el invernadero no es homogéneo
    measurements = {a.unit: [effect[a.treatment] + zone[a.block]] for a in plan}
    result = analyse(measurements, plan)
    assert result.difference("riego-alto", "control") == pytest.approx(0.8)
    assert result.residual_variance == pytest.approx(0, abs=1e-18)
    assert not result.defined and not result.significant  # sin dispersión no hay contraste
    with pytest.raises(DesignError, match="no hay intervalo"):
        result.interval("riego-alto", "control")


def test_identical_data_never_prove_an_effect() -> None:
    plan = design(seed=1).allocate()
    result = analyse({a.unit: [7.3] for a in plan}, plan)
    assert not result.defined and not result.significant


def test_an_unbalanced_plan_is_refused() -> None:
    plan = [Assignment("1", "a", "x"), Assignment("2", "a", "x"), Assignment("3", "b", "y")]
    with pytest.raises(DesignError, match="equilibrado"):
        analyse({a.unit: [1.0] for a in plan}, plan)


@pytest.mark.parametrize(("effect", "expected"), [(0.0, 0.05), (1.0, 0.80)])
def test_error_rates_are_the_promised_ones(effect: float, expected: float) -> None:
    """Comprobación por simulación: sin efecto falla un 5 %; con el efecto detectable acierta un 80 %."""
    trial = Design("x", ("a", "b"), tuple(f"b{i}" for i in range(6)), seed=1)
    plan = trial.allocate()
    size = effect * trial.minimum_difference(1.0)
    rng = np.random.default_rng(42)
    runs, hits, covered = 1500, 0, 0
    for _ in range(runs):
        zones = {block: rng.normal(0, 3) for block in trial.blocks}
        data = {a.unit: [zones[a.block] + size * (a.treatment == "b") + rng.normal()] for a in plan}
        result = analyse(data, plan)
        hits += result.significant
        low, high = result.interval("b", "a")
        covered += low <= size <= high
    assert hits / runs == pytest.approx(expected, abs=0.035)
    assert covered / runs == pytest.approx(0.95, abs=0.02)


def test_the_minimum_detectable_difference_matches_the_textbook() -> None:
    """Resultado conocido: con 16 unidades por grupo se detecta una sigma, y con 64, media."""
    sixteen = Design("x", ("a", "b"), tuple(f"b{i}" for i in range(16)))
    sixtyfour = Design("x", ("a", "b"), tuple(f"b{i}" for i in range(64)))
    assert sixteen.replicates == 16
    assert sixteen.minimum_difference(1.0) == pytest.approx(1.03, abs=0.06)
    assert sixtyfour.minimum_difference(1.0) == pytest.approx(0.50, abs=0.03)
    # Y crece con el ruido, en proporción
    assert sixteen.minimum_difference(2.0) == pytest.approx(2 * sixteen.minimum_difference(1.0), rel=1e-6)


def test_more_units_detect_smaller_differences() -> None:
    previous = math.inf
    for blocks in (3, 6, 12, 24):
        plan = Design("x", ("a", "b"), tuple(f"b{i}" for i in range(blocks)))
        current = plan.minimum_difference(1.0)
        assert current < previous
        previous = current
    assert previous < 1.0  # con 24 bloques ya se detecta menos de una desviación típica


def test_an_experiment_without_power_is_declared_before_running_it() -> None:
    """La cifra que decide si el experimento se hace: si no detecta lo que se busca, se rediseña."""
    modest = Design("x", ("control", "tratado"), ("a", "b", "c"))
    assert modest.minimum_difference(sigma=1.0) > 2.0  # tres bloques solo ven efectos enormes
    with pytest.raises(DesignError, match="positiva"):
        modest.minimum_difference(sigma=0)
    with pytest.raises(DesignError, match="entre 0 y 1"):
        modest.minimum_difference(sigma=1.0, power=1.5)


def test_measurements_and_design_have_to_match() -> None:
    plan = design(seed=2).allocate()
    complete = {a.unit: [1.0] for a in plan}
    with pytest.raises(DesignError, match="no están en el diseño"):
        analyse({**complete, "fantasma": [1.0]}, plan)
    with pytest.raises(DesignError, match="Faltan medidas"):
        analyse({a.unit: [1.0] for a in plan[:-1]}, plan)
    with pytest.raises(DesignError, match="ninguna medida"):
        analyse({**complete, plan[0].unit: []}, plan)


def test_the_plan_can_take_the_real_compartment_names() -> None:
    names = ("C1", "C2", "C3", "C4", "C5", "C6")
    plan = design(seed=11).allocate(names)
    assert [a.unit for a in plan] == list(names)
    assert {a.treatment for a in plan} == {"control", "riego-alto"}
    with pytest.raises(DesignError, match="necesita 6 unidades"):
        design(seed=11).allocate(("C1", "C2"))


def test_several_units_per_block_give_more_degrees_of_freedom() -> None:
    narrow = Design("x", ("a", "b"), ("uno", "dos"))
    wide = Design("x", ("a", "b"), ("uno", "dos"), units_per_block=3)
    assert narrow.error_degrees_of_freedom == 1
    assert wide.replicates == 6 and wide.units == 12
    assert wide.error_degrees_of_freedom == 9
    plan = wide.allocate()
    assert len(plan) == 12
    assert sum(1 for a in plan if a.block == "uno" and a.treatment == "a") == 3
    assert isinstance(plan[0], Assignment)
