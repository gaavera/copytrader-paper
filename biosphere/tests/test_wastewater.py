"""Fangos activos: balances cerrados, edad del fango y lavado de las nitrificantes."""

import numpy as np
import pytest
from biosphere.models import registry
from biosphere.models.numerics import steady_state
from biosphere.models.wastewater import (
    COD_PER_BIOMASS,
    MAX_STEP_HOURS,
    NITROGEN_IN_BIOMASS,
    OXYGEN_PER_NITROGEN,
    Biology,
    Influent,
    Plant,
    State,
    _derivatives,
    concentrations,
    initial_state,
    minimum_sludge_age,
    simulate,
    sludge_age,
    step,
)

BIOLOGY, PLANT, INFLUENT = Biology(), Plant(), Influent()
TWO_MONTHS = np.linspace(0, 24 * 60, 1441)


def field(plant: Plant = PLANT, influent: Influent = INFLUENT, biology: Biology = BIOLOGY):
    return lambda _, y: _derivatives(State(*np.maximum(y, 0.0)), influent, biology, plant)[0]


def test_sludge_age_is_set_by_the_purge_not_by_the_water_flow() -> None:
    """SRT = V / (Q_purga · espesamiento): no depende del caudal de agua tratada."""
    _, end = simulate(initial_state(PLANT), INFLUENT, BIOLOGY, PLANT, TWO_MONTHS)
    assert sludge_age(end, PLANT) == pytest.approx(20.0, rel=1e-6)
    busy = Plant(waste_flow=PLANT.waste_flow)
    _, other = simulate(initial_state(busy), Influent(flow=2000.0), BIOLOGY, busy, TWO_MONTHS)
    assert sludge_age(other, busy) == pytest.approx(sludge_age(end, PLANT), rel=1e-6)
    assert sludge_age(end, Plant(waste_flow=0.0)) == float("inf")


def test_cod_balance_closes() -> None:
    """La DQO que entra, más la que devuelve el fango al morir, sale o se la comen las bacterias."""
    start = initial_state(PLANT)
    hours = np.linspace(0, 24 * 30, 2881)
    trajectory, end = simulate(start, INFLUENT, BIOLOGY, PLANT, hours)
    cod, heterotrophs, nitrifiers = (trajectory.states[:, i] for i in (0, 1, 2))
    flow, waste = INFLUENT.flow / 24, PLANT.waste_flow / 24
    purge = waste * PLANT.thickening / PLANT.volume
    entering = flow * INFLUENT.cod * hours[-1]
    leaving = np.trapezoid(cod / PLANT.volume * (flow - waste), hours)
    lysis = np.trapezoid(
        BIOLOGY.decay_heterotroph * heterotrophs + BIOLOGY.decay_nitrifier * nitrifiers, hours
    )
    # Solo las heterótrofas comen DQO, y lo hacen en proporción a lo que crecen
    net_growth = end.heterotrophs - start.heterotrophs
    recycled = np.trapezoid(BIOLOGY.decay_heterotroph * heterotrophs + purge * heterotrophs, hours)
    consumed = (net_growth + recycled) / BIOLOGY.yield_heterotroph
    assert entering + COD_PER_BIOMASS * lysis == pytest.approx(
        leaving + consumed + (end.cod - start.cod), rel=3e-3
    )


def test_nitrogen_balance_closes() -> None:
    """El nitrógeno sale con el agua, se queda en el fango o se va con la purga."""
    start = initial_state(PLANT)
    hours = np.linspace(0, 24 * 30, 2881)
    trajectory, end = simulate(start, INFLUENT, BIOLOGY, PLANT, hours)
    heterotrophs, nitrifiers = trajectory.states[:, 1], trajectory.states[:, 2]
    flow, waste = INFLUENT.flow / 24, PLANT.waste_flow / 24
    soluble_out = (flow - waste) / PLANT.volume
    purge = waste * PLANT.thickening / PLANT.volume
    entering = flow * INFLUENT.ammonium * hours[-1]
    leaving = np.trapezoid((trajectory.states[:, 3] + trajectory.states[:, 4]) * soluble_out, hours)
    stored = (end.ammonium + end.nitrate) - (start.ammonium + start.nitrate)
    accumulated = (end.heterotrophs + end.nitrifiers) - (start.heterotrophs + start.nitrifiers)
    purged = np.trapezoid((heterotrophs + nitrifiers) * purge, hours)
    in_sludge = NITROGEN_IN_BIOMASS * (accumulated + purged)
    assert entering == pytest.approx(leaving + stored + in_sludge, rel=5e-3)


def test_a_low_sludge_age_washes_out_the_nitrifiers_but_not_the_heterotrophs() -> None:
    """Las nitrificantes crecen despacio: son las primeras en perderse si se purga demasiado."""
    limit = minimum_sludge_age(BIOLOGY)
    assert 1.0 < limit < 2.0
    fast = Plant(waste_flow=320.0)  # SRT = 1000 / (320·2,5) = 1,25 d, por debajo del límite
    assert sludge_age(initial_state(fast), fast) < limit
    _, end = simulate(initial_state(fast), INFLUENT, BIOLOGY, fast, TWO_MONTHS)
    c = concentrations(end, fast)
    assert c["nitrifiers"] < 1e-4 * c["heterotrophs"]
    assert c["ammonium"] > 0.5 * INFLUENT.ammonium  # el amonio sale sin tratar
    assert c["cod"] < 0.1 * INFLUENT.cod  # la materia orgánica sí se elimina
    assert minimum_sludge_age(BIOLOGY, nitrification=False) < limit


def test_higher_sludge_age_holds_more_biomass() -> None:
    mlss = []
    for waste in (10.0, 20.0, 60.0):
        plant = Plant(waste_flow=waste)
        _, end = simulate(initial_state(plant), INFLUENT, BIOLOGY, plant, TWO_MONTHS)
        c = concentrations(end, plant)
        mlss.append(c["heterotrophs"] + c["nitrifiers"])
    assert mlss == sorted(mlss, reverse=True)
    assert 0.5 < mlss[1] < 5.0  # kg SSV/m³: intervalo normal de explotación


def test_the_steady_state_is_stable_and_matches_the_long_simulation() -> None:
    _, end = simulate(initial_state(PLANT), INFLUENT, BIOLOGY, PLANT, TWO_MONTHS)
    found = steady_state(field(), end)
    assert found.stable
    np.testing.assert_allclose(found.state, np.asarray(end), rtol=0.02, atol=1e-6)


def test_poor_aeration_stops_nitrification_before_carbon_removal() -> None:
    """Con poco aire, el amonio sale sin tratar mientras la materia orgánica aún se elimina."""
    starved = Plant(kla=1.5)
    _, end = simulate(initial_state(starved), INFLUENT, BIOLOGY, starved, TWO_MONTHS)
    c = concentrations(end, starved)
    assert c["oxygen"] < 0.0005  # menos de 0,5 g O2/m³: el oxígeno se consume en cuanto entra
    assert c["cod"] < 0.1 * INFLUENT.cod  # el carbono sigue eliminándose
    assert c["ammonium"] > 0.5 * INFLUENT.ammonium  # la nitrificación se ha perdido


def test_without_influent_the_sludge_decays_and_releases_its_carbon() -> None:
    start = initial_state(PLANT, sludge=3.0)
    _, end = simulate(start, Influent(flow=0.0, cod=0.0, ammonium=0.0), BIOLOGY, PLANT, TWO_MONTHS)
    assert end.heterotrophs < 0.5 * start.heterotrophs
    # Sin caudal, la DQO liberada por lisis no puede salir y se recicla dentro del reactor
    assert 0 < end.cod < COD_PER_BIOMASS * (start.heterotrophs - end.heterotrophs)
    assert end.ammonium > 0  # el nitrógeno del fango vuelve al agua


def test_oxygen_demand_is_in_the_engineering_range() -> None:
    """Una planta que nitrifica consume del orden de 1 a 1,5 kg de O2 por kg de DQO tratada."""
    _, end = simulate(initial_state(PLANT), INFLUENT, BIOLOGY, PLANT, TWO_MONTHS)
    _, fluxes = step(end, INFLUENT, BIOLOGY, PLANT, 1e-4)
    applied = INFLUENT.flow * INFLUENT.cod  # kg DQO/d
    assert 1.0 < fluxes.oxygen_demand * 24 / applied < 1.5
    # La parte de nitrificación no es despreciable: 4,57 kg de O2 por kg de N
    assert OXYGEN_PER_NITROGEN * fluxes.nitrified > 0.25 * fluxes.oxygen_demand
    # En equilibrio, lo transferido cubre la demanda más el oxígeno que se marcha con el agua
    leaving = end.oxygen * (INFLUENT.flow - PLANT.waste_flow) / 24 / PLANT.volume
    assert fluxes.oxygen_transfer == pytest.approx(fluxes.oxygen_demand + leaving, rel=1e-3)


def test_the_system_is_registered_and_the_step_is_bounded() -> None:
    card = registry.get("aguas")
    assert {spec.name for spec in card.states} == set(State._fields)
    assert len(card.limitations) >= 4
    with pytest.raises(ValueError, match="Paso de integración"):
        step(initial_state(PLANT), INFLUENT, BIOLOGY, PLANT, MAX_STEP_HOURS * 2)


@pytest.mark.parametrize(
    "call",
    [
        lambda: Plant(volume=0),
        lambda: Plant(thickening=0.5),
        lambda: Plant(waste_flow=-1),
        lambda: initial_state(PLANT, sludge=-1),
        lambda: minimum_sludge_age(Biology(mu_nitrifier=0.001)),
    ],
)
def test_impossible_configurations_are_rejected(call) -> None:
    with pytest.raises(ValueError):
        call()
