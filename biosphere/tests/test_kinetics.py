"""Propiedades matemáticas de la cinética, comprobadas contra resultados analíticos."""

import math

import pytest
from biosphere.models.kinetics import (
    andrews,
    arrhenius,
    cardinal_temperature,
    kla_stirred_tank,
    luedeking_piret,
    michaelis_menten,
    monod,
    oxygen_saturation,
    oxygen_transfer,
    product_inhibition,
    substrate_uptake,
)

GRID = [i / 100 for i in range(1, 2001)]


def test_monod_half_saturation_limits_and_monotony() -> None:
    assert monod(0, 0.5, 0.2) == 0
    assert monod(0.2, 0.5, 0.2) == pytest.approx(0.25)
    assert monod(1e9, 0.5, 0.2) == pytest.approx(0.5)
    rates = [monod(s, 0.5, 0.2) for s in GRID]
    assert rates == sorted(rates)
    # Con poco sustrato, cinética de primer orden de pendiente mu_max/Ks
    assert monod(1e-9, 0.5, 0.2) / 1e-9 == pytest.approx(0.5 / 0.2, rel=1e-6)


def test_depleted_substrate_is_zero_but_nan_is_not_hidden() -> None:
    assert monod(-1e-12, 0.5, 0.2) == 0
    assert math.isnan(monod(math.nan, 0.5, 0.2))
    assert math.isnan(product_inhibition(math.nan, 10))


def test_competitive_inhibitor_raises_apparent_km_only() -> None:
    assert michaelis_menten(3, 2, 1) == pytest.approx(monod(3, 2, 1))
    # Con I = Ki la Km aparente se duplica: la semivelocidad pasa a S = 2·Km
    assert michaelis_menten(2, 2, 1, inhibitor=5, ki=5) == pytest.approx(1)
    assert michaelis_menten(1e9, 2, 1, inhibitor=5, ki=5) == pytest.approx(2)


def test_andrews_peak_matches_analytic_optimum() -> None:
    mu_max, ks, ki = 0.5, 0.25, 9.0
    best = max(GRID, key=lambda s: andrews(s, mu_max, ks, ki))
    assert best == pytest.approx(math.sqrt(ks * ki), abs=0.01)
    assert andrews(best, mu_max, ks, ki) == pytest.approx(mu_max / (1 + 2 * math.sqrt(ks / ki)), rel=1e-6)
    assert andrews(1, mu_max, ks, 1e12) == pytest.approx(monod(1, mu_max, ks))


def test_product_inhibition_stops_growth_at_limit() -> None:
    assert product_inhibition(0, 80, 2) == 1
    assert product_inhibition(40, 80, 2) == pytest.approx(0.25)
    assert product_inhibition(80, 80) == product_inhibition(120, 80, 0.5) == 0


def test_arrhenius_follows_its_linear_form() -> None:
    energy = 50_000.0
    assert arrhenius(25, energy, 25) == 1
    assert arrhenius(35, energy, 25) * arrhenius(25, energy, 35) == pytest.approx(1)
    # ln(k) frente a 1/T es una recta de pendiente −Ea/R
    slope = math.log(arrhenius(35, energy, 25)) / (1 / 308.15 - 1 / 298.15)
    assert slope == pytest.approx(-energy / 8.314462618)


def test_cardinal_temperature_shape() -> None:
    low, best, high = 5.0, 37.0, 45.0
    assert cardinal_temperature(low, low, best, high) == cardinal_temperature(high, low, best, high) == 0
    assert cardinal_temperature(best, low, best, high) == pytest.approx(1)
    curve = [cardinal_temperature(t / 10, low, best, high) for t in range(0, 500)]
    assert all(0 <= value <= 1 for value in curve)
    assert max(range(500), key=curve.__getitem__) / 10 == pytest.approx(best, abs=0.1)


def test_yields_close_the_substrate_balance() -> None:
    assert substrate_uptake(0.3, 0.5) == pytest.approx(0.6)
    # El mantenimiento reduce el rendimiento observado, sobre todo si se crece despacio (Pirt)
    observed = [mu / substrate_uptake(mu, 0.5, 0.02) for mu in (0.05, 0.3)]
    assert observed[0] < observed[1] < 0.5
    assert substrate_uptake(0, 0.5, 0.02) == 0.02
    assert luedeking_piret(0, 2, 0.1) == 0.1
    assert luedeking_piret(0.3, 2, 0) == pytest.approx(0.6)


@pytest.mark.parametrize(("temperature", "expected"), [(0, 14.62), (20, 9.09), (25, 8.26), (30, 7.56)])
def test_oxygen_saturation_matches_reference_table(temperature: float, expected: float) -> None:
    assert oxygen_saturation(temperature) == pytest.approx(expected, abs=0.01)


def test_oxygen_transfer_sign() -> None:
    assert oxygen_transfer(100, 8, 8) == 0
    assert oxygen_transfer(100, 8, 6) == pytest.approx(200)
    assert oxygen_transfer(100, 8, 9) < 0


def test_kla_exponents_and_range() -> None:
    base = kla_stirred_tank(1000, 0.01)
    assert base == pytest.approx(0.0412, abs=1e-4)  # unas 148 1/h
    assert kla_stirred_tank(2000, 0.01) / base == pytest.approx(2**0.4)
    assert kla_stirred_tank(1000, 0.04) / base == pytest.approx(2)
    for power in (100, 20_000):
        with pytest.raises(ValueError, match="válida"):
            kla_stirred_tank(power, 0.01)


@pytest.mark.parametrize(
    "call",
    [
        lambda: monod(1, 0.5, 0),
        lambda: monod(1, -0.5, 0.2),
        lambda: monod(1, 0.5, math.nan),
        lambda: michaelis_menten(1, 1, 1, inhibitor=1, ki=0),
        lambda: andrews(1, 0.5, 0.2, 0),
        lambda: product_inhibition(1, 0),
        lambda: arrhenius(-300, 5e4, 25),
        lambda: cardinal_temperature(20, 5, 20, 45),
        lambda: substrate_uptake(0.1, 0),
        lambda: oxygen_saturation(60),
        lambda: kla_stirred_tank(1000, 0),
    ],
)
def test_impossible_parameters_are_rejected(call) -> None:
    with pytest.raises(ValueError):
        call()
