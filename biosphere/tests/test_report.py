"""Informe de un experimento: repetible, honesto con lo que no sabe, y con potencia o no empieza."""

import json
from collections.abc import Mapping, Sequence
from dataclasses import replace
from pathlib import Path

import numpy as np
import pytest
from biosphere.core.provenance import Provenance
from biosphere.experiments.co2_trial import _grow
from biosphere.experiments.design import Assignment, Design, DesignError
from biosphere.experiments.report import Measure, Protocol, run

PROTOCOL = Protocol(
    question="¿Crece más el tratado?",
    design=Design("x", ("control", "tratado"), tuple(f"b{i}" for i in range(8)), seed=3),
    outcome="Crecimiento",
    unit="g",
    sigma=1.0,
    sigma_source="demostración",
    relevant_effect=2.0,
    model_version="prueba-1",
)


def field(effect: float, *, noise: float = 1.0, seed: int = 0) -> Measure:
    def measure(plan: Sequence[Assignment]) -> Mapping[str, Sequence[float]]:
        rng = np.random.default_rng(seed)
        return {a.unit: [10 + effect * (a.treatment == "tratado") + noise * rng.normal()] for a in plan}

    return measure


def test_the_same_seed_gives_the_same_report_byte_by_byte(tmp_path: Path) -> None:
    first, second = run(PROTOCOL, field(3)), run(PROTOCOL, field(3))
    assert first.fingerprint == second.fingerprint
    assert first.markdown() == second.markdown()
    text, data = first.save(tmp_path, "ensayo")
    assert json.loads(data.read_text("utf-8"))["huella"] == first.fingerprint
    assert first.fingerprint in text.read_text("utf-8")


def test_the_fingerprint_notices_any_change() -> None:
    base = run(PROTOCOL, field(3)).fingerprint
    assert run(PROTOCOL, field(3, seed=1)).fingerprint != base  # otras medidas
    assert run(replace(PROTOCOL, model_version="prueba-2"), field(3)).fingerprint != base
    assert run(replace(PROTOCOL, relevant_effect=1.9), field(3)).fingerprint != base  # otro protocolo


def test_an_experiment_that_could_not_answer_does_not_start() -> None:
    def never(plan: Sequence[Assignment]) -> Mapping[str, Sequence[float]]:
        raise AssertionError("no debía medirse nada")

    with pytest.raises(DesignError, match="más bloques"):
        run(replace(PROTOCOL, relevant_effect=0.5), never)


def test_finding_nothing_is_not_proving_there_is_nothing() -> None:
    text = run(PROTOCOL, field(0)).markdown()
    assert "No se detectan diferencias. Eso no demuestra que no existan" in text
    assert "mayores de lo que explica el ruido" not in text
    assert "mayores de lo que explica el ruido" in run(PROTOCOL, field(5)).markdown()
    assert "no se puede concluir nada" in run(PROTOCOL, field(1, noise=0)).markdown()


def test_a_simulation_always_says_it_is_one() -> None:
    assert "Experimento en ordenador" in run(PROTOCOL, field(3)).markdown()
    measured = replace(PROTOCOL, origin=Provenance.MEASURED)
    assert "Experimento en ordenador" not in run(measured, field(3)).markdown()


@pytest.mark.parametrize(
    ("change", "message"),
    [
        ({"relevant_effect": 0.0}, "positivo"),
        ({"sigma_source": ""}, "de dónde sale"),
        ({"design": replace(PROTOCOL.design, seed=None)}, "semilla"),
    ],
)
def test_an_incomplete_protocol_is_refused(change: dict[str, object], message: str) -> None:
    with pytest.raises(DesignError, match=message):
        replace(PROTOCOL, **change)  # type: ignore[arg-type]


def test_a_compartment_does_not_depend_on_the_order() -> None:
    """Cada compartimento saca su azar de su nombre: en paralelo sale lo mismo que en serie."""
    unit = Assignment("semana-01-U1", "420 ppm", "semana-01")
    assert _grow((unit, 1)) == _grow((unit, 1))
    assert _grow((unit, 1)) != _grow((unit, 2))
