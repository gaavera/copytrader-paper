"""El biorreactor contra sus resultados analíticos: balances, estado estacionario y lavado.

Las fermentaciones largas se integran con `simulate`, de paso variable: el sistema es rígido,
porque el oxígeno responde en segundos y la biomasa en horas.
"""

import numpy as np
import pytest
from biosphere.models import registry
from biosphere.models.bioreactor import (
    MAX_STEP_HOURS,
    OXYGEN_MG_PER_G_BIOMASS,
    STEP_FRACTION,
    Inputs,
    Organism,
    State,
    Vessel,
    concentrations,
    critical_dilution,
    growth_rate,
    initial_state,
    max_step_hours,
    simulate,
    steady_substrate,
    step,
)
from biosphere.models.kinetics import oxygen_saturation

ORGANISM = Organism()
VESSEL = Vessel()
#: Reactor sobreaireado: el oxígeno deja de mandar.
AERATED = Vessel(kla=3000.0)
#: Sin freno por oxígeno ni por producto: la teoría del quimiostato supone solo Monod.
UNLIMITED = Organism(critical_oxygen=1e-6, product_max=None)


def test_batch_closes_the_substrate_balance() -> None:
    """Lo consumido = lo que va a biomasa + lo que se quema en mantenimiento, integrado."""
    start = initial_state(VESSEL, volume=5.0, biomass=0.1, substrate=20.0)
    hours = np.linspace(0, 24, 2401)
    trajectory, end = simulate(start, Inputs.batch(), ORGANISM, VESSEL, hours)
    biomass, substrate = trajectory.states[:, 0], trajectory.states[:, 1]
    consumed = start.substrate - end.substrate
    to_biomass = (end.biomass - start.biomass) / ORGANISM.biomass_yield
    saturation = substrate / end.volume / (ORGANISM.ks + substrate / end.volume)
    maintenance = np.trapezoid(ORGANISM.maintenance * saturation * biomass, hours)
    assert consumed == pytest.approx(to_biomass + maintenance, rel=1e-3)
    assert end.volume == start.volume


def test_product_follows_luedeking_piret() -> None:
    start = initial_state(VESSEL, volume=5.0, biomass=0.1, substrate=20.0)
    hours = np.linspace(0, 24, 2401)
    trajectory, end = simulate(start, Inputs.batch(), ORGANISM, VESSEL, hours)
    growth_term = ORGANISM.alpha * (end.biomass - start.biomass)
    biomass_term = ORGANISM.beta * np.trapezoid(trajectory.states[:, 0], hours)
    assert end.product - start.product == pytest.approx(growth_term + biomass_term, rel=1e-3)


def test_batch_stops_when_the_substrate_runs_out() -> None:
    start = initial_state(VESSEL, volume=2.0, biomass=0.2, substrate=5.0)
    _, end = simulate(start, Inputs.batch(), ORGANISM, VESSEL, np.linspace(0, 40, 81))
    assert end.substrate == pytest.approx(0, abs=1e-3)
    assert growth_rate(end, ORGANISM, VESSEL)[0] == pytest.approx(0, abs=1e-5)
    assert end.biomass > start.biomass
    # Sin sustrato no se gasta más: el mantenimiento no puede consumir lo que no hay. El margen es
    # la tolerancia del integrador (1e-10 g), no una fuga del modelo.
    assert end.substrate > -1e-9 * start.substrate


def test_chemostat_steady_state_matches_the_analytic_solution() -> None:
    """Con μ = D en estado estacionario, S* = Ks·D/(μmax − D)."""
    dilution, feed, volume = 0.15, 10.0, 5.0
    start = initial_state(AERATED, volume=volume, biomass=1.0, substrate=feed)
    inputs = Inputs.chemostat(dilution, feed, volume)
    _, end = simulate(start, inputs, UNLIMITED, AERATED, np.linspace(0, 400, 401))
    biomass, substrate, _, _ = concentrations(end)
    assert substrate == pytest.approx(steady_substrate(UNLIMITED, dilution, AERATED), rel=1e-3)
    assert growth_rate(end, UNLIMITED, AERATED)[0] == pytest.approx(dilution, rel=1e-3)
    assert end.volume == pytest.approx(volume)
    # La biomasa estacionaria se deduce del balance de sustrato, con el mantenimiento incluido
    uptake = dilution / UNLIMITED.biomass_yield + UNLIMITED.maintenance * substrate / (
        UNLIMITED.ks + substrate
    )
    assert biomass == pytest.approx(dilution * (feed - substrate) / uptake, rel=1e-3)


def test_washout_above_the_critical_dilution() -> None:
    feed, volume = 10.0, 5.0
    critical = critical_dilution(UNLIMITED, feed, AERATED)
    start = initial_state(AERATED, volume=volume, biomass=1.0, substrate=feed)
    hours = np.linspace(0, 300, 301)
    _, below = simulate(start, Inputs.chemostat(critical * 0.6, feed, volume), UNLIMITED, AERATED, hours)
    _, above = simulate(start, Inputs.chemostat(critical * 1.2, feed, volume), UNLIMITED, AERATED, hours)
    assert below.biomass > start.biomass
    assert above.biomass < 0.01 * start.biomass
    assert concentrations(above)[1] == pytest.approx(feed, rel=0.01)  # el reactor queda con medio fresco
    with pytest.raises(ValueError, match="estable"):
        steady_substrate(UNLIMITED, critical * 1.2, AERATED)


def test_poor_transfer_raises_the_steady_substrate_above_the_theory() -> None:
    """Si el oxígeno limita, hace falta más sustrato para sostener la misma μ que impone D."""
    dilution, feed, volume = 0.15, 30.0, 5.0
    inputs = Inputs.chemostat(dilution, feed, volume)
    hours = np.linspace(0, 400, 401)
    start = initial_state(VESSEL, volume=volume, biomass=1.0, substrate=feed)
    _, poor = simulate(start, inputs, ORGANISM, VESSEL, hours)
    _, rich = simulate(start, inputs, ORGANISM, AERATED, hours)
    theory = steady_substrate(ORGANISM, dilution, VESSEL)
    assert concentrations(poor)[1] > 10 * theory
    assert concentrations(rich)[1] < 3 * theory
    assert poor.biomass < rich.biomass
    assert growth_rate(poor, ORGANISM, VESSEL)[2]  # declarado limitado por oxígeno


def test_fed_batch_fills_the_vessel_and_stops_there() -> None:
    start = initial_state(VESSEL, volume=2.0, biomass=0.5, substrate=5.0)
    feeding = Inputs(feed_rate=0.5, feed_substrate=200.0)
    _, end = simulate(start, feeding, ORGANISM, VESSEL, np.linspace(0, 40, 161))
    assert end.volume == pytest.approx(VESSEL.volume_max, abs=0.01)
    assert end.biomass > start.biomass


def test_oxygen_rests_at_saturation_without_cells() -> None:
    sterile = State(biomass=0.0, substrate=50.0, product=0.0, oxygen=0.0, volume=5.0)
    _, end = simulate(sterile, Inputs.batch(), ORGANISM, VESSEL, np.linspace(0, 2, 21))
    assert end.oxygen / end.volume == pytest.approx(oxygen_saturation(VESSEL.temperature), rel=1e-4)
    assert end.substrate == pytest.approx(50.0)


def test_temperature_outside_the_cardinal_range_stops_growth() -> None:
    cold = Vessel(temperature=5.0)
    start = initial_state(cold, volume=5.0, biomass=1.0, substrate=30.0)
    _, end = simulate(start, Inputs.batch(), ORGANISM, cold, np.linspace(0, 10, 21))
    assert growth_rate(end, ORGANISM, cold)[0] == 0
    assert end.biomass == pytest.approx(start.biomass)


def test_substrate_inhibition_only_hurts_a_concentrated_medium() -> None:
    inhibited = Organism(ki=5.0)
    rich = initial_state(VESSEL, volume=5.0, biomass=0.5, substrate=60.0)
    lean = initial_state(VESSEL, volume=5.0, biomass=0.5, substrate=6.0)
    assert growth_rate(rich, inhibited, VESSEL)[0] < growth_rate(lean, inhibited, VESSEL)[0]
    assert growth_rate(rich, ORGANISM, VESSEL)[0] > growth_rate(lean, ORGANISM, VESSEL)[0]


def test_the_step_limit_follows_the_aeration() -> None:
    """Más kLa, oxígeno más rápido y paso máximo más corto."""
    assert max_step_hours(Vessel(kla=400.0)) < max_step_hours(Vessel(kla=180.0))
    start = initial_state(VESSEL, volume=5.0, biomass=1.0, substrate=30.0)
    with pytest.raises(ValueError, match="Paso de integración"):
        step(start, Inputs.batch(), ORGANISM, VESSEL, max_step_hours(VESSEL) * 1.1)


def run_fixed(start: State, vessel: Vessel, hours: float, *, divisor: float = 1) -> State:
    """Integra con el paso fijo máximo que el reactor admite, como hace un motor de tiempo real."""
    dt, state, remaining = max_step_hours(vessel) / divisor, start, hours
    while remaining > 1e-12:
        state, _ = step(state, Inputs.batch(), ORGANISM, vessel, min(dt, remaining))
        remaining -= min(dt, remaining)
    return state


@pytest.mark.parametrize("vessel", [VESSEL, AERATED, Vessel(kla=20.0)])
def test_fixed_and_variable_step_agree_while_oxygen_lasts(vessel: Vessel) -> None:
    """Las dos vías de integración coinciden mientras el reactor no se quede sin oxígeno."""
    start = initial_state(vessel, volume=5.0, biomass=0.3, substrate=25.0)
    fixed = run_fixed(start, vessel, 2.0)
    _, variable = simulate(start, Inputs.batch(), ORGANISM, vessel, np.linspace(0, 2, 9))
    assert fixed.biomass == pytest.approx(variable.biomass, rel=1e-4)
    assert fixed.substrate == pytest.approx(variable.substrate, rel=1e-4)
    assert fixed.oxygen == pytest.approx(variable.oxygen, rel=1e-3)


def test_a_fixed_step_that_turns_inexact_fails_instead_of_lying() -> None:
    """Un paso estable puede no ser exacto, y aquí eso sale como un oxígeno negativo.

    Con kLa bajo y el cultivo ya crecido, el consumo supera a la transferencia y la ecuación del
    oxígeno se vuelve rígida mucho antes de que RK4 se desestabilice. El paso fijo no lo detecta
    por sí solo: lo detecta la comprobación de dominio.
    """
    poor = Vessel(kla=20.0)
    with pytest.raises(ValueError, match="oxygen"):
        run_fixed(initial_state(poor, volume=5.0, biomass=0.3, substrate=25.0), poor, 12.0)
    # El de paso variable sí llega al final, y respeta la física
    _, end = simulate(
        initial_state(poor, volume=5.0, biomass=0.3, substrate=25.0),
        Inputs.batch(),
        ORGANISM,
        poor,
        np.linspace(0, 12, 25),
    )
    assert 0 <= end.oxygen / end.volume <= oxygen_saturation(poor.temperature)


def test_the_step_limit_is_a_quarter_of_the_oxygen_time_constant() -> None:
    assert max_step_hours(Vessel(kla=180.0)) == pytest.approx(STEP_FRACTION / 180)
    assert max_step_hours(Vessel(kla=1.0)) == MAX_STEP_HOURS  # con poca aireación manda el tope general


def test_the_system_is_registered_with_its_card() -> None:
    card = registry.get("biorreactor")
    assert {spec.name for spec in card.states} == set(State._fields)
    assert card.limitations and card.status == "available"


@pytest.mark.parametrize("vessel", [VESSEL, AERATED, Vessel(kla=20.0)])
def test_the_fixed_step_limit_is_set_by_accuracy_not_stability(vessel: Vessel) -> None:
    """El paso admitido tiene que ser exacto, no solo no estallar.

    Con media constante de tiempo del oxígeno (0,5/kLa) el paso es estable y se desvía un 15,8 % en
    el reactor poco aireado. Lo que se comprueba aquí es que el límite que usa el modelo ya está en
    la zona donde reducir el paso no cambia el resultado.
    """
    start = initial_state(vessel, volume=5.0, biomass=0.3, substrate=25.0)
    _, reference = simulate(start, Inputs.batch(), ORGANISM, vessel, np.linspace(0, 2, 9))
    coarse = run_fixed(start, vessel, 2.0, divisor=1)
    fine = run_fixed(start, vessel, 2.0, divisor=4)
    assert coarse.oxygen == pytest.approx(reference.oxygen, rel=1e-3)
    assert fine.oxygen == pytest.approx(coarse.oxygen, rel=1e-3)  # ya ha convergido


def test_maintenance_also_consumes_oxygen() -> None:
    """El sustrato de mantenimiento se quema entero: pedía cero oxígeno y eso no es posible."""
    vessel, dense = VESSEL, initial_state(VESSEL, volume=5.0, biomass=8.0, substrate=25.0)
    _, fluxes = step(dense, Inputs.batch(), ORGANISM, vessel, max_step_hours(vessel))
    growth_only = fluxes.mu * dense.biomass / ORGANISM.oxygen_yield * OXYGEN_MG_PER_G_BIOMASS
    assert fluxes.oxygen_uptake > growth_only
    # Con un cultivo denso el mantenimiento no es un detalle: aquí pasa del 2 % de la demanda
    assert (fluxes.oxygen_uptake - growth_only) / fluxes.oxygen_uptake > 0.02
