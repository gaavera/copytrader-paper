"""Propiedades matemáticas del modelo: conservación, convergencia y signo de las respuestas."""

import math

import pytest
from biosphere.core.crops import CropProfile
from biosphere.models.greenhouse import (
    CropParameters,
    Inputs,
    Outdoor,
    State,
    Structure,
    initial_state,
    step,
    water_stress,
)
from biosphere.models.psychrometrics import saturation_pressure, vapour_pressure_deficit
from biosphere.models.risk import advance_fungal_index
from conftest import ROOT
from yaml import safe_load

STRUCTURE = Structure()
MILD = Outdoor.from_humidity(15.0, 60.0, 300.0, 2.0)


@pytest.fixture(scope="module")
def tomato() -> CropParameters:
    profile = CropProfile.model_validate(safe_load((ROOT / "datasets/crops/tomato.yaml").read_text("utf-8")))
    return CropParameters.from_profile(profile)


def _run(
    state: State, inputs: Inputs, crop: CropParameters, outdoor: Outdoor, seconds: float, dt: float = 60.0
):
    fluxes = []
    for _ in range(int(seconds / dt)):
        state, flux = step(state, inputs, outdoor, crop, STRUCTURE, dt)
        fluxes.append(flux)
    return state, fluxes


def test_saturation_curve_matches_reference_values() -> None:
    # Tetens frente a tablas psicrométricas: 1,228 kPa a 10 °C y 4,245 kPa a 30 °C
    assert saturation_pressure(10) == pytest.approx(1.228, abs=0.01)
    assert saturation_pressure(30) == pytest.approx(4.245, abs=0.02)
    assert vapour_pressure_deficit(20, 100) == pytest.approx(0, abs=1e-9)
    assert vapour_pressure_deficit(20, 0) == pytest.approx(saturation_pressure(20))


def test_step_rejects_long_intervals(tomato: CropParameters) -> None:
    with pytest.raises(ValueError, match="Paso"):
        step(initial_state(tomato, STRUCTURE), Inputs(), MILD, tomato, STRUCTURE, 600.0)


def test_water_balance_closes(tomato: CropParameters) -> None:
    start = initial_state(tomato, STRUCTURE)
    inputs = Inputs(irrigation=1.0, nutrient_dosing=1.0)
    end, fluxes = _run(start, inputs, tomato, MILD, 3600)
    dt = 60.0
    entering = sum(f.irrigation for f in fluxes) * dt
    leaving = sum(f.transpiration + f.drainage for f in fluxes) * dt
    assert end.water - start.water == pytest.approx(entering - leaving, rel=1e-4)
    # El agua regada sale del depósito, que se repone más despacio de lo que se riega
    idle, _ = _run(start, Inputs(), tomato, MILD, 3600)
    assert end.tank < idle.tank


def test_dosing_raises_ec_and_flushing_lowers_it(tomato: CropParameters) -> None:
    """La EC del sustrato sigue a la del agua aportada: el lavado solo funciona con drenaje."""
    start = initial_state(tomato, STRUCTURE)
    start_ec = start.salt / start.water
    fed, fluxes = _run(start, Inputs(irrigation=1.0, nutrient_dosing=1.0), tomato, MILD, 7200)
    assert sum(f.nutrients for f in fluxes) > 0
    salty = start._replace(salt=3 * start.salt)
    flushed, flush_fluxes = _run(salty, Inputs(irrigation=1.0), tomato, MILD, 7200)
    assert sum(f.drainage for f in flush_fluxes) > 0
    assert flushed.salt / flushed.water < salty.salt / salty.water
    assert fed.salt / fed.water > start_ec


def test_energy_balance_closes_without_inputs(tomato: CropParameters) -> None:
    """Sin sol ni equipos, el aire solo puede perder calor por la envolvente y la planta."""
    dark = Outdoor.from_humidity(5.0, 80.0, 0.0, 1.0)
    start = initial_state(tomato, STRUCTURE)._replace(air=20.0)
    end, _ = _run(start, Inputs(), tomato, dark, 7200)
    assert 5.0 < end.air < start.air


def test_heating_warms_and_ventilation_cools(tomato: CropParameters) -> None:
    hot = initial_state(tomato, STRUCTURE)._replace(air=28.0)
    cool_outside = Outdoor.from_humidity(12.0, 60.0, 0.0, 2.0)
    closed, _ = _run(hot, Inputs(), tomato, cool_outside, 1800)
    open_window, _ = _run(hot, Inputs(window=1.0), tomato, cool_outside, 1800)
    heated, _ = _run(hot, Inputs(heating=1.0), tomato, cool_outside, 1800)
    assert open_window.air < closed.air < heated.air


def test_open_window_does_not_cool_when_outside_is_hotter(tomato: CropParameters) -> None:
    warm_outside = Outdoor.from_humidity(34.0, 40.0, 0.0, 2.0)
    start = initial_state(tomato, STRUCTURE)._replace(air=28.0)
    closed, _ = _run(start, Inputs(), tomato, warm_outside, 1800)
    opened, _ = _run(start, Inputs(window=1.0), tomato, warm_outside, 1800)
    assert opened.air > closed.air


def test_integration_converges_with_smaller_steps(tomato: CropParameters) -> None:
    start = initial_state(tomato, STRUCTURE)._replace(air=25.0)
    inputs = Inputs(heating=0.4, window=0.2, irrigation=1.0)
    coarse, _ = _run(start, inputs, tomato, MILD, 3600, dt=120.0)
    fine, _ = _run(start, inputs, tomato, MILD, 3600, dt=15.0)
    assert coarse.air == pytest.approx(fine.air, abs=0.05)
    assert coarse.biomass == pytest.approx(fine.biomass, rel=1e-3)


def test_growth_needs_light(tomato: CropParameters) -> None:
    night = Outdoor.from_humidity(18.0, 70.0, 0.0, 1.0)
    start = initial_state(tomato, STRUCTURE)
    dark, dark_fluxes = _run(start, Inputs(), tomato, night, 3600)
    lit, lit_fluxes = _run(start, Inputs(), tomato, MILD, 3600)
    assert dark.biomass < start.biomass  # respiración de mantenimiento
    assert lit.biomass > start.biomass
    assert min(f.growth for f in lit_fluxes) > min(f.growth for f in dark_fluxes)


def test_water_stress_follows_available_water(tomato: CropParameters) -> None:
    volume = STRUCTURE.substrate_volume
    assert water_stress(STRUCTURE.container_capacity * volume, tomato, STRUCTURE) == pytest.approx(1.0)
    assert water_stress(STRUCTURE.wilting_point * volume, tomato, STRUCTURE) == pytest.approx(0.0)
    assert math.isclose(water_stress(0.0, tomato, STRUCTURE), 0.0)
    middle = (STRUCTURE.wilting_point + STRUCTURE.container_capacity) / 2 * volume
    assert 0 < water_stress(middle, tomato, STRUCTURE) <= 1
    # El umbral de estrés se alcanza cuando se agota la fracción fácilmente disponible
    threshold = water_stress(
        (
            STRUCTURE.container_capacity
            - tomato.depletion_fraction * (STRUCTURE.container_capacity - STRUCTURE.wilting_point)
        )
        * volume,
        tomato,
        STRUCTURE,
    )
    assert threshold == pytest.approx(1.0, abs=0.02)


def test_dry_substrate_reduces_transpiration_and_growth(tomato: CropParameters) -> None:
    wet = initial_state(tomato, STRUCTURE)
    dry = wet._replace(water=(STRUCTURE.wilting_point + 0.01) * STRUCTURE.substrate_volume)
    _, wet_fluxes = _run(wet, Inputs(), tomato, MILD, 600)
    _, dry_fluxes = _run(dry, Inputs(), tomato, MILD, 600)
    assert dry_fluxes[-1].transpiration < wet_fluxes[-1].transpiration
    assert dry_fluxes[-1].growth < wet_fluxes[-1].growth


def test_fungal_index_rises_in_humid_cold_and_falls_when_dry() -> None:
    risky = advance_fungal_index(0.0, 18.0, 95.0, 3600)
    assert risky > 0
    assert advance_fungal_index(risky, 28.0, 45.0, 3600) < risky
    assert advance_fungal_index(0.0, 18.0, 70.0, 3600) == 0.0
    saturated = 0.0
    for _ in range(100):
        saturated = advance_fungal_index(saturated, 18.0, 98.0, 3600)
    assert saturated <= 1.0
