"""Evaluación de modelos aprendidos: lo que impide engañarse, comprobado.

Cada test de aquí corresponde a una forma concreta de publicar un modelo que no sirve.
"""

import numpy as np
import pytest
from biosphere.core.provenance import Provenance
from biosphere.experiments.temperature_model import features, history
from biosphere.intelligence.evaluation import (
    MINIMUM_SKILL,
    EvaluationError,
    climatology,
    evaluate,
    persistence,
    score,
    skill,
    temporal_split,
)

HORIZON = 6


def _evaluation(prediction, truth, references):  # type: ignore[no-untyped-def]
    return evaluate(
        "modelo de prueba",
        target="temperatura",
        unit="°C",
        horizon_steps=HORIZON,
        step_seconds=600.0,
        truth=truth,
        prediction=prediction,
        references=references,
        provenance=Provenance.SIMULATED,
        trained_on="serie de prueba",
    )


def test_the_split_never_mixes_the_two_sides() -> None:
    """Lo primero: ni un solo índice compartido, y el hueco del tamaño del horizonte."""
    split = temporal_split(1000, HORIZON)
    assert not set(split.train.tolist()) & set(split.test.tolist())
    assert split.train.max() < split.test.min()
    # El hueco es lo que impide que la respuesta de la última muestra de entrenamiento, que está
    # `horizon` pasos más allá, caiga ya dentro del tramo de prueba.
    assert split.train.max() + HORIZON < split.test.min()
    assert split.gap == HORIZON


def test_a_series_too_short_is_refused_instead_of_split_badly() -> None:
    with pytest.raises(EvaluationError, match="demasiado corta"):
        temporal_split(20, 50)


@pytest.mark.parametrize("fraction", [0.05, 0.8])
def test_an_absurd_test_fraction_is_refused(fraction: float) -> None:
    with pytest.raises(EvaluationError, match="fracción de prueba"):
        temporal_split(1000, HORIZON, test_fraction=fraction)


def test_a_random_split_hides_part_of_the_error() -> None:
    """La razón de ser del módulo, medida sobre el invernadero virtual.

    Con la serie partida al azar, el vecino más cercano de un dato de prueba es su vecino en el
    tiempo, que estaba en el entrenamiento. El error aparente baja sin que el modelo haya mejorado.
    """
    series, hours = history(days=12)
    inputs, response = features(series, hours, HORIZON)
    n = len(response)
    cut = int(0.7 * n)
    random_order = np.random.default_rng(1).permutation(n)

    def nearest_neighbour(train: np.typing.NDArray[np.intp], test: np.typing.NDArray[np.intp]) -> float:
        centre, spread = inputs[train].mean(0), inputs[train].std(0) + 1e-9
        reference, query = (inputs[train] - centre) / spread, (inputs[test] - centre) / spread
        closest = np.argmin(((query[:, None, :] - reference[None, :, :]) ** 2).sum(-1), axis=1)
        return score(response[train][closest], response[test]).rmse

    leaky = nearest_neighbour(random_order[:cut], random_order[cut:])
    honest = nearest_neighbour(np.arange(cut), np.arange(cut, n))
    assert leaky < honest, "el reparto aleatorio tiene que salir artificialmente bien"
    assert honest / leaky > 1.2  # al menos un 20 % de error escondido


def test_the_climatology_only_looks_at_the_training_stretch() -> None:
    """Si mirase el tramo de prueba, sería el modelo el que ha visto el futuro, no la referencia."""
    hours = np.tile(np.arange(24, dtype=float), 20)
    values = np.where(np.arange(480) < 300, 10.0, 30.0)  # el tramo final es 20 °C más caliente
    train, test = np.arange(300, dtype=np.intp), np.arange(300, 480, dtype=np.intp)
    predicted = climatology(values, hours, train, test)
    assert np.allclose(predicted, 10.0)  # no se entera del salto, y eso es lo correcto


def test_persistence_does_not_look_before_the_series_starts() -> None:
    with pytest.raises(EvaluationError, match="mirar atrás"):
        persistence(np.arange(100, dtype=float), HORIZON, np.arange(3, dtype=np.intp))


def test_an_evaluation_without_a_reference_is_refused() -> None:
    """Un error suelto no se puede juzgar, así que no se emite veredicto."""
    with pytest.raises(EvaluationError, match="al menos una referencia"):
        _evaluation(np.zeros(10), np.zeros(10), {})


def test_a_model_has_to_beat_every_reference() -> None:
    """Batir a la referencia floja y callar la dura es la forma más común de colar un modelo malo."""
    truth = np.asarray([10.0, 12.0, 14.0, 16.0])
    evaluation = _evaluation(
        prediction=truth + 0.5,
        truth=truth,
        references={"floja": truth + 5.0, "dura": truth + 0.2},
    )
    assert evaluation.toughest == "dura"
    assert evaluation.skills["floja"] > MINIMUM_SKILL
    assert evaluation.skills["dura"] < 0
    assert evaluation.useful is False
    assert "No aporta" in evaluation.verdict


def test_a_useful_model_says_how_much_it_takes_off_the_toughest_reference() -> None:
    truth = np.asarray([10.0, 12.0, 14.0, 16.0])
    evaluation = _evaluation(truth + 0.1, truth, {"persistencia": truth + 1.0})
    assert evaluation.useful is True
    assert "Aporta" in evaluation.verdict
    assert evaluation.skills["persistencia"] == pytest.approx(0.9)


def test_a_negative_skill_is_published_as_such() -> None:
    """Un modelo peor que la referencia es un resultado, y se publica."""
    truth = np.asarray([1.0, 2.0, 3.0])
    evaluation = _evaluation(truth + 3.0, truth, {"persistencia": truth + 1.0})
    assert evaluation.skills["persistencia"] == pytest.approx(-2.0)
    assert "peor que la referencia" in evaluation.verdict
    assert "200" in evaluation.verdict  # el doble de error que la referencia


def test_the_bias_distinguishes_a_shifted_model_from_a_noisy_one() -> None:
    truth = np.asarray([10.0, 10.0, 10.0, 10.0])
    shifted = score(truth + 2.0, truth)
    noisy = score(truth + np.asarray([2.0, -2.0, 2.0, -2.0]), truth)
    assert shifted.rmse == pytest.approx(noisy.rmse)  # el mismo error cuadrático
    assert shifted.bias == pytest.approx(2.0)  # pero uno se corrige restando dos grados
    assert noisy.bias == pytest.approx(0.0)


def test_missing_points_are_dropped_not_counted_as_zero() -> None:
    truth = np.asarray([1.0, 2.0, np.nan, 4.0])
    measured = score(np.asarray([1.0, 2.0, 3.0, 4.0]), truth)
    assert measured.n == 3
    assert measured.rmse == pytest.approx(0.0)


def test_comparing_different_lengths_is_an_error() -> None:
    with pytest.raises(EvaluationError, match="no miden lo mismo"):
        score(np.zeros(5), np.zeros(4))


def test_a_reference_that_never_fails_leaves_nothing_to_improve() -> None:
    perfect = score(np.zeros(4), np.zeros(4))
    with pytest.raises(EvaluationError, match="no comete ningún error"):
        skill(perfect, perfect)


def test_the_card_declares_the_provenance_before_anything_else() -> None:
    """Un modelo entrenado con simulación predice la simulación, y eso va en la primera línea."""
    truth = np.asarray([10.0, 12.0, 14.0])
    card = _evaluation(truth + 0.1, truth, {"persistencia": truth + 1.0}).markdown()
    assert "`simulated`" in card.split("\n")[2]
    assert "no** con una instalación real" in card
    assert "| persistencia |" in card
    assert "Veredicto" in card


def test_the_card_of_measured_data_carries_no_simulation_warning() -> None:
    truth = np.asarray([10.0, 12.0, 14.0])
    evaluation = evaluate(
        "modelo con datos reales",
        target="temperatura",
        unit="°C",
        horizon_steps=HORIZON,
        step_seconds=600.0,
        truth=truth,
        prediction=truth + 0.1,
        references={"persistencia": truth + 1.0},
        provenance=Provenance.MEASURED,
        trained_on="instalación de prueba",
    )
    assert "instalación real" not in evaluation.markdown()
