"""Elegir consignas: la rejilla que se enseña y el ajuste fino que la cola busca entre sus nodos."""

from datetime import UTC, datetime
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
