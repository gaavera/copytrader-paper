"""Elegir consignas: la rejilla que se enseña y el ajuste fino que la cola busca entre sus nodos."""

from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from biosphere.automation.settings import ControlSettings
from biosphere.backend import projection
from biosphere.core.crops import CropProfile
from biosphere.models.greenhouse import CropParameters, Structure, initial_state
from biosphere.simulation.scenarios import Tariffs
from yaml import safe_load

SITE = projection.Site(latitude=41.4, longitude=2.1, timezone="Europe/Madrid", height_m=3.5)
START = datetime(2026, 4, 1, tzinfo=UTC)


@pytest.fixture(scope="module")
def crop() -> CropProfile:
    root = Path(__file__).parents[1]
    return CropProfile.model_validate(safe_load((root / "datasets/crops/tomato.yaml").read_text("utf-8")))


@pytest.fixture(scope="module")
def state(crop: CropProfile):  # type: ignore[no-untyped-def]
    return initial_state(
        CropParameters.from_profile(crop),
        Structure(height=SITE.height_m),
        air=19.0,
        moisture=0.45,
        biomass=0.3,
    )


def test_the_grid_moves_the_setpoint_that_matters(crop: CropProfile, state) -> None:  # type: ignore[no-untyped-def]
    """La rejilla movía el riego y no la ventilación, que pesa quince veces más. Ya no.

    Medido sobre el invernadero virtual: el recorrido del objetivo es 0,138 para la ventilación y
    0,009 para el agotamiento de riego. Una rejilla que no mira la variable que manda no es una
    búsqueda, es una lista.
    """
    strategies = projection.optimise(
        state, crop, SITE, ControlSettings(), START, Tariffs(), projection.Weights()
    )
    moved = {strategy.settings.ventilation_offset for strategy in strategies}
    assert len(moved) > 1, "la rejilla no mueve la ventilación"
    assert len(strategies) == 12  # el mismo coste que antes: doce simulaciones


def test_the_fine_search_beats_the_grid_it_complements(crop: CropProfile, state) -> None:  # type: ignore[no-untyped-def]
    """Si el ajuste fino no mejorase a la rejilla, no habría razón para gastar la cola en él."""
    weights, tariffs = projection.Weights(), Tariffs()
    grid = projection.optimise(state, crop, SITE, ControlSettings(), START, tariffs, weights)
    fine, found = projection.search(
        state, crop, SITE, ControlSettings(), START, tariffs, weights, budget=20, seed=0
    )
    assert fine.objective <= grid[0].objective
    assert found.budget == 20
    assert fine.explanation and "simulaciones" in fine.explanation


def test_the_fine_search_reports_how_it_got_there(crop: CropProfile, state) -> None:  # type: ignore[no-untyped-def]
    """Sin el historial no se puede saber si encontró algo o se quedó donde empezó."""
    _, found = projection.search(
        state, crop, SITE, ControlSettings(), START, Tariffs(), projection.Weights(), budget=16, seed=1
    )
    assert len(found.history) == 16
    assert found.best_value <= found.blind_best
    assert set(found.best) == {
        "heating_offset",
        "ventilation_offset",
        "irrigation_depletion",
        "lighting_enabled",
    }


def test_a_distant_harvest_gets_no_figure(crop: CropProfile, state) -> None:  # type: ignore[no-untyped-def]
    """Más allá del techo de extrapolación no se publica cosecha, se publica el motivo.

    Medido contra simular el plazo entero con el mismo modelo: a 60 días la extrapolación lineal se
    equivoca del −64 % en una planta joven al +18 % en una hecha. El signo cambia porque el
    crecimiento es sigmoide, y por eso no basta con avisar de que «extrapola»: un número con ese
    error se lee como una predicción.
    """
    now, site, settings = START, SITE, ControlSettings()

    near = projection.project(
        state, 0.0, crop, site, settings, now, now + timedelta(days=projection.EXTRAPOLATION_DAYS - 1)
    )
    assert near.fresh_yield is not None
    assert near.fresh_yield.median > 0
    assert near.fresh_yield_note == ""

    far = projection.project(
        state, 0.0, crop, site, settings, now, now + timedelta(days=projection.EXTRAPOLATION_DAYS + 30)
    )
    assert far.fresh_yield is None, "a 44 días vista la extrapolación no significa nada"
    assert "error medido" in far.fresh_yield_note
    # Y el resto de la proyección sigue publicándose: lo que no vale es la extrapolación larga
    assert far.daily_growth.median != 0
    assert far.biomass


def test_the_limitations_are_not_vague(crop: CropProfile, state) -> None:  # type: ignore[no-untyped-def]
    """Decir «extrapola» no es declarar un límite: hay que decir cuánto se equivoca."""
    result = projection.project(state, 0.0, crop, SITE, ControlSettings(), START, START + timedelta(days=10))
    joined = " ".join(result.limitations)
    assert "%" in joined, f"ninguna limitación lleva una cifra: {result.limitations}"
    assert "no un pronóstico" in joined
