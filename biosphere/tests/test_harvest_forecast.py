"""Anunciar la cosecha antes de recogerla: qué se puede afirmar y qué no."""

import numpy as np
import pytest
from biosphere.core.crops import CropProfile
from biosphere.experiments.harvest_forecast import (
    CUT_DAYS,
    FIRST_DAY,
    LAST_DAY,
    Season,
    fit,
    grow,
    table,
    weather_only,
)
from biosphere.intelligence.evaluation import EvaluationError, group_split
from biosphere.models.greenhouse import CropParameters
from yaml import safe_load

SEASONS = 9  # suficientes para repartir por grupos; cada una cuesta algo más de un segundo


@pytest.fixture(scope="module")
def crop() -> CropParameters:
    from pathlib import Path

    root = Path(__file__).parents[1]
    profile = CropProfile.model_validate(safe_load((root / "datasets/crops/tomato.yaml").read_text("utf-8")))
    return CropParameters.from_profile(profile)


@pytest.fixture(scope="module")
def seasons(crop: CropParameters) -> list[Season]:
    """Temporadas con el manejo sorteado. Se comparten: simularlas cuesta."""
    return [grow(number, crop, seed=3) for number in range(SEASONS)]


def test_a_whole_season_never_lands_on_both_sides(seasons: list[Season]) -> None:
    """La razón de repartir por grupos: los 41 días de una temporada comparten su cosecha."""
    _, _, groups, _ = table(seasons)
    split = group_split(groups)
    trained = set(groups[split.train].tolist())
    held = set(groups[split.test].tolist())
    assert trained and held
    assert not trained & held


def test_groups_are_held_out_in_order_of_appearance(seasons: list[Season]) -> None:
    """Si los grupos llevan orden temporal, el conjunto de prueba queda después, no entremedias."""
    _, _, groups, _ = table(seasons)
    split = group_split(groups)
    assert groups[split.train].max() < groups[split.test].min()


def test_splitting_rows_at_random_hides_error(seasons: list[Season]) -> None:
    """El número que justifica todo esto, medido aquí mismo y no citado de un libro."""
    inputs, harvest, groups, _ = table(seasons)
    split = group_split(groups)
    honest = float(
        np.sqrt(np.mean((inputs[split.test] @ fit(inputs, harvest, split.train) - harvest[split.test]) ** 2))
    )
    shuffled = np.random.default_rng(0).permutation(len(harvest)).astype(np.intp)
    cut = len(split.train)
    train, test = shuffled[:cut], shuffled[cut:]
    leaked = float(np.sqrt(np.mean((inputs[test] @ fit(inputs, harvest, train) - harvest[test]) ** 2)))
    assert leaked < honest  # el reparto al azar siempre sale mejor, y no porque el modelo lo sea


def test_three_groups_are_the_minimum() -> None:
    with pytest.raises(EvaluationError, match="hacen falta tres"):
        group_split(np.asarray([1, 1, 2, 2]))


def test_the_fraction_has_to_be_a_fraction() -> None:
    with pytest.raises(EvaluationError, match="de 0,1 a 0,5"):
        group_split(np.asarray([1, 2, 3, 4]), test_fraction=0.8)


def test_at_least_one_group_is_always_held_out() -> None:
    """Con tres grupos y una fracción pequeña, el redondeo podría dejar el lado de prueba vacío."""
    split = group_split(np.asarray([1, 2, 3]), test_fraction=0.1)
    assert len(split.test) >= 1
    assert len(split.train) >= 1


def test_an_empty_label_list_is_refused() -> None:
    with pytest.raises(EvaluationError, match="una por fila"):
        group_split(np.asarray([], dtype=np.intp))


def test_each_season_gives_one_row_per_day(seasons: list[Season]) -> None:
    inputs, harvest, groups, days = table(seasons)
    per_season = LAST_DAY - FIRST_DAY + 1
    assert len(inputs) == SEASONS * per_season
    assert len(harvest) == len(groups) == len(days) == len(inputs)
    # Todos los días de una temporada llevan la misma cosecha: es lo que obliga a repartir por grupos
    assert len(set(harvest[groups == groups[0]].tolist())) == 1


def test_a_model_per_day_needs_more_seasons_than_coefficients(seasons: list[Season]) -> None:
    """El límite del modelo por día, medido: con menos temporadas que coeficientes, no vale nada.

    Un modelo ajustado con el día 10 de nueve temporadas tiene siete coeficientes y seis filas de
    entrenamiento: el ajuste pasa por todos los puntos y la predicción de una temporada nueva se va
    por los cerros. Medido aquí, más de 9 kg/m² de error sobre una cosecha de kilo y medio. Con
    cuarenta temporadas (veintiocho de entrenamiento, cuatro filas por coeficiente) el modelo por día
    sí gana al modelo único en todos los días del ciclo, que es lo que publica el experimento.

    Queda como test para que quien lo ejecute con pocas temporadas sepa por qué sale mal: no es un
    error del método, es que faltan datos.
    """
    inputs, harvest, groups, days = table(seasons)
    split = group_split(groups)
    rows = np.arange(len(days))
    day = CUT_DAYS[0]
    chosen = np.flatnonzero((days == day) & np.isin(rows, split.test)).astype(np.intp)
    trained = np.flatnonzero((days == day) & np.isin(rows, split.train)).astype(np.intp)
    assert len(trained) < inputs.shape[1]  # menos filas que coeficientes
    tuned = float(np.sqrt(np.mean((inputs[chosen] @ fit(inputs, harvest, trained) - harvest[chosen]) ** 2)))
    assert tuned > 1.0  # peor que decir «kilo y medio» sin mirar nada

    # El modelo único, con todas las filas de las mismas temporadas, se sostiene aunque prediga peor
    single = float(
        np.sqrt(np.mean((inputs[chosen] @ fit(inputs, harvest, split.train) - harvest[chosen]) ** 2))
    )
    assert single < 0.5


def test_the_simulated_harvest_is_almost_deterministic(crop: CropParameters) -> None:
    """Lo que pone en su sitio cualquier error de predicción pequeño.

    Con el manejo fijo, la cosecha simulada apenas varía: dentro del simulador es casi una función
    del estado y del manejo. Un error del 1 % mide eso, no la capacidad de predecir una cosecha real,
    donde la variación entre campañas es de otro orden.
    """
    assert weather_only(crop, seasons=4) < 0.05


def test_management_is_what_makes_the_harvest_vary(crop: CropParameters, seasons: list[Season]) -> None:
    """Y sin variación no habría nada que predecir: la media histórica ya acertaría."""
    harvests = np.asarray([season.harvest for season in seasons])
    varied = float(harvests.std() / harvests.mean())
    assert varied > 3 * weather_only(crop, seasons=4)
