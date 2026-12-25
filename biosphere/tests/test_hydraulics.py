"""Hidráulica contra resultados conocidos: Hagen-Poiseuille, leyes de semejanza y punto de trabajo."""

import math

import pytest
from biosphere.models.hydraulics import (
    GRAVITY,
    WATER_DENSITY,
    Pipe,
    Pump,
    Tank,
    Valve,
    operating_point,
)

PIPE = Pipe(length=50.0, diameter=0.025)
PUMP = Pump(max_flow=1.2, max_head=20.0)


def test_tank_overflows_and_runs_dry_without_losing_track() -> None:
    tank = Tank(capacity=100.0)
    net, overflow, unserved = tank.balance(50.0, inflow=0.5, outflow=0.2)
    assert (net, overflow, unserved) == pytest.approx((0.3, 0.0, 0.0))
    # Lleno: lo que entra de más rebosa en lugar de acumularse
    net, overflow, unserved = tank.balance(100.0, inflow=0.5, outflow=0.2)
    # Lleno: lo que se sirve se repone, así que el nivel se mantiene y rebosa solo el exceso.
    assert (net, overflow, unserved) == pytest.approx((0.0, 0.3, 0.0))
    # Vacío: no se puede bombear lo que no hay, y se informa
    net, overflow, unserved = tank.balance(0.0, inflow=0.1, outflow=0.4)
    assert (net, overflow, unserved) == pytest.approx((0.1, 0.0, 0.4))
    assert tank.level(25.0) == 0.25
    assert tank.level(150.0) == 1.0 and tank.level(-5.0) == 0.0
    with pytest.raises(ValueError, match="negativos"):
        tank.balance(10.0, inflow=-1.0, outflow=0.0)


def test_laminar_flow_matches_hagen_poiseuille() -> None:
    """Con Re < 2300, Darcy con f = 64/Re equivale a la solución exacta del flujo laminar."""
    thin = Pipe(length=10.0, diameter=0.004)
    flow = 0.005  # L/s
    assert thin.reynolds(flow) < 2300
    radius = thin.diameter / 2
    exact_drop = 8 * 1.002e-3 * thin.length * (flow / 1000) / (math.pi * radius**4)  # Pa
    assert thin.head_loss(flow) == pytest.approx(exact_drop / (WATER_DENSITY * GRAVITY), rel=1e-9)


def test_turbulent_friction_is_bounded_and_loss_grows_quadratically() -> None:
    assert PIPE.reynolds(0.5) > 2300
    assert 0.015 < PIPE.friction_factor(0.5) < 0.05  # intervalo normal en tubería lisa
    # En tubería lisa, Blasius predice que la pérdida crece con Q^1,75, no con Q^2: el factor de
    # fricción baja al subir Re. El exponente medido debe quedar entre 1,75 y 1,9.
    exponent = math.log(PIPE.head_loss(1.0) / PIPE.head_loss(0.5)) / math.log(2)
    assert 1.75 < exponent < 1.9
    assert PIPE.head_loss(0.0) == 0
    rough = Pipe(length=50.0, diameter=0.025, roughness=1e-3)
    assert rough.head_loss(1.0) > PIPE.head_loss(1.0)


def test_pump_curve_and_affinity_laws() -> None:
    assert PUMP.flow(0.0) == pytest.approx(PUMP.max_flow)
    assert PUMP.flow(PUMP.max_head) == 0
    assert PUMP.flow(25.0) == 0  # no puede con más altura de la que da
    assert PUMP.flow(0.0, speed=0.5) == pytest.approx(PUMP.max_flow * 0.5)
    # A media velocidad la altura máxima baja al cuarto
    assert PUMP.flow(PUMP.max_head * 0.25, speed=0.5) == 0
    assert PUMP.flow(PUMP.max_head * 0.26, speed=0.5) == 0
    with pytest.raises(ValueError, match="velocidad"):
        PUMP.flow(1.0, speed=1.5)


def test_pump_power_is_hydraulic_power_over_efficiency() -> None:
    pump = Pump(max_flow=1.0, max_head=20.0, efficiency=0.5)
    # 1 L/s a 10 m: ρgQH = 998·9,80665·0,001·10 ≈ 97,9 W; al 50 % de rendimiento, el doble
    assert pump.power(1.0, 10.0) == pytest.approx(195.8, rel=1e-3)
    assert pump.power(0.0, 10.0) == 0


def test_valve_characteristics() -> None:
    linear, equal = Valve(kv=4.0), Valve(kv=4.0, equal_percentage=True)
    # Kv es el caudal en m³/h con 1 bar: 4 m³/h = 1,11 L/s
    assert linear.flow(1.0, 1e5) == pytest.approx(4 / 3.6)
    assert linear.flow(0.5, 1e5) == pytest.approx(2 / 3.6)
    assert linear.flow(1.0, 4e5) == pytest.approx(2 * linear.flow(1.0, 1e5))  # va con la raíz
    assert linear.flow(0.0, 1e5) == 0
    # La isoporcentual da mucho menos caudal a media apertura: mejor resolución abajo
    assert equal.flow(0.5, 1e5) < 0.3 * linear.flow(0.5, 1e5)
    assert equal.flow(1.0, 1e5) == pytest.approx(linear.flow(1.0, 1e5))
    for bad in (-0.1, 1.1):
        with pytest.raises(ValueError, match="apertura"):
            linear.flow(bad, 1e5)


def test_operating_point_is_on_both_curves() -> None:
    flow, head = operating_point(PUMP, PIPE, static_head=5.0)
    assert flow > 0
    assert head == pytest.approx(5.0 + PIPE.head_loss(flow))
    assert PUMP.flow(head) == pytest.approx(flow, abs=1e-6)


def test_operating_point_falls_with_height_and_rises_with_diameter() -> None:
    low, _ = operating_point(PUMP, PIPE, static_head=2.0)
    high, _ = operating_point(PUMP, PIPE, static_head=15.0)
    wide, _ = operating_point(PUMP, Pipe(length=50.0, diameter=0.04), static_head=2.0)
    assert high < low < wide
    # Por encima de la altura máxima no hay caudal, y la bomba no "empuja hacia atrás"
    assert operating_point(PUMP, PIPE, static_head=25.0) == (0.0, 25.0)


def test_half_speed_moves_the_operating_point_down() -> None:
    full, _ = operating_point(PUMP, PIPE, static_head=3.0)
    half, _ = operating_point(PUMP, PIPE, static_head=3.0, speed=0.5)
    assert 0 < half < full / 2 + 1e-9


@pytest.mark.parametrize(
    "call",
    [
        lambda: Tank(capacity=0),
        lambda: Tank(capacity=10, initial=20),
        lambda: Pump(max_flow=0, max_head=10),
        lambda: Pump(max_flow=1, max_head=10, efficiency=0),
        lambda: Valve(kv=0),
        lambda: Pipe(length=0, diameter=0.02),
        lambda: operating_point(PUMP, PIPE, static_head=-1.0),
    ],
)
def test_impossible_components_are_rejected(call) -> None:
    with pytest.raises(ValueError):
        call()
