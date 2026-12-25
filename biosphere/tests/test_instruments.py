"""Sensores y actuadores virtuales: cada efecto por separado y comprobado.

Todas las pruebas con ruido usan una semilla fija: un test que falla una vez de cada veinte no sirve.
"""

import math

import numpy as np
import pytest
from biosphere.core.provenance import Provenance, Quality
from biosphere.models.instruments import (
    Actuator,
    ActuatorSpec,
    Condition,
    Sensor,
    SensorSpec,
)

CLEAN = SensorSpec(name="temperatura", unit="°C", minimum=-10.0, maximum=60.0)


def sensor(spec: SensorSpec, seed: int = 7) -> Sensor:
    return Sensor(spec, np.random.default_rng(seed))


def test_a_perfect_sensor_returns_the_true_value_marked_as_simulated() -> None:
    reading = sensor(CLEAN).read(21.4, 60.0)
    assert reading.value == 21.4
    assert reading.condition is Condition.NOMINAL and reading.quality is Quality.GOOD
    assert reading.origin is Provenance.SIMULATED  # nunca MEASURED: esto no es una medición
    assert reading.unit == "°C" and reading.usable
    assert reading.uncertainty == 0.0


def test_noise_is_centred_on_the_true_value_with_the_declared_deviation() -> None:
    spec = SensorSpec("temperatura", "°C", -10.0, 60.0, noise=0.3)
    instrument = sensor(spec)
    values = np.array([instrument.read(25.0, 60.0).value for _ in range(4000)])
    assert values.mean() == pytest.approx(25.0, abs=0.02)
    assert values.std() == pytest.approx(0.3, rel=0.05)
    assert instrument.read(25.0, 60.0).uncertainty == pytest.approx(0.3)


def test_the_same_seed_gives_the_same_series() -> None:
    spec = SensorSpec("temperatura", "°C", -10.0, 60.0, noise=0.5)
    first = [sensor(spec, 42).read(20.0, 60.0).value for _ in range(5)]
    second = [sensor(spec, 42).read(20.0, 60.0).value for _ in range(5)]
    assert first == second
    assert first != [sensor(spec, 43).read(20.0, 60.0).value for _ in range(5)]


def test_drift_accumulates_with_time_and_calibration_resets_it() -> None:
    spec = SensorSpec("ph", "pH", 0.0, 14.0, drift=0.1)  # 0,1 unidades por día
    instrument = sensor(spec)
    for _ in range(10):
        reading = instrument.read(7.0, 8640.0)  # 10 pasos de 2,4 h = 1 día
    assert reading.value == pytest.approx(7.1, abs=1e-9)
    instrument.calibrate()
    assert instrument.read(7.0, 60.0).value == pytest.approx(7.0, abs=1e-3)


def test_drift_larger_than_the_noise_makes_the_reading_uncertain() -> None:
    spec = SensorSpec("ph", "pH", 0.0, 14.0, noise=0.01, drift=0.2)
    instrument = sensor(spec)
    assert instrument.read(7.0, 3600.0).condition is Condition.NOMINAL  # una hora: deriva pequeña
    for _ in range(24):
        reading = instrument.read(7.0, 3600.0)
    assert reading.condition is Condition.DRIFTING  # un día después, la deriva domina
    assert reading.quality is Quality.SUSPECT and reading.usable


def test_resolution_quantises_the_reading() -> None:
    spec = SensorSpec("temperatura", "°C", -10.0, 60.0, resolution=0.5)
    readings = [sensor(spec).read(value, 60.0).value for value in (20.0, 20.2, 20.4, 20.9)]
    assert readings == [20.0, 20.0, 20.5, 21.0]
    # La incertidumbre de cuantización es el escalón dividido por raíz de 12
    assert sensor(spec).read(20.0, 60.0).uncertainty == pytest.approx(0.5 / math.sqrt(12))


def test_saturation_is_declared_instead_of_silently_clipped() -> None:
    instrument = sensor(CLEAN)
    high = instrument.read(80.0, 60.0)
    assert high.value == 60.0 and high.condition is Condition.SATURATED
    assert high.quality is Quality.BAD
    assert not high.usable  # el valor real se desconoce: el control no debe usarlo
    low = instrument.read(-40.0, 60.0)
    assert low.value == -10.0 and low.condition is Condition.SATURATED


def test_outside_the_calibrated_range_the_reading_is_only_uncertain() -> None:
    spec = SensorSpec("temperatura", "°C", -10.0, 60.0, calibrated_range=(0.0, 40.0))
    instrument = sensor(spec)
    assert instrument.read(20.0, 60.0).condition is Condition.NOMINAL
    far = instrument.read(50.0, 60.0)
    # Dentro del fondo de escala, fuera de la calibración: se puede usar, con reservas
    assert far.condition is Condition.OUT_OF_CALIBRATION and far.quality is Quality.SUSPECT
    assert far.usable and far.value == 50.0


def test_delay_shifts_the_signal_in_time() -> None:
    spec = SensorSpec("temperatura", "°C", -10.0, 60.0, delay_seconds=180.0)
    instrument = sensor(spec)
    assert instrument.read(20.0, 60.0).value == 20.0  # aún no hay historia: el primer valor
    assert instrument.read(30.0, 60.0).value == 20.0
    assert instrument.read(30.0, 60.0).value == 20.0
    assert instrument.read(30.0, 60.0).value == 20.0  # a los 180 s llega el escalón
    assert instrument.read(30.0, 60.0).value == 30.0
    assert instrument.elapsed_seconds == 300.0


def test_a_faulty_sensor_says_so_and_its_value_means_nothing() -> None:
    instrument = sensor(CLEAN)
    instrument.fail()
    reading = instrument.read(25.0, 60.0)
    assert reading.condition is Condition.FAULTY and reading.quality is Quality.BAD
    assert not reading.usable
    assert reading.uncertainty == math.inf  # no hay incertidumbre que declarar: no mide
    instrument.fail(faulty=False)
    assert instrument.read(25.0, 60.0).condition is Condition.NOMINAL


def test_an_actuator_clips_the_command_to_its_travel() -> None:
    valve = Actuator(ActuatorSpec("valvula", "fracción"))
    assert valve.command(1.5) == 1.0
    assert valve.command(-0.2) == 0.0
    assert valve.position == 0.0  # ordenar no es mover
    valve.command(0.6)
    assert valve.advance(1.0) == 0.6
    with pytest.raises(ValueError, match="no numérica"):
        valve.command(float("nan"))


def test_the_rate_limit_stops_instant_jumps() -> None:
    window = Actuator(ActuatorSpec("ventana", "fracción", max_rate=0.1))  # 10 % por segundo
    window.command(1.0)
    assert window.advance(1.0) == pytest.approx(0.1)
    assert window.advance(5.0) == pytest.approx(0.6)
    assert window.advance(10.0) == pytest.approx(1.0)  # recortado al final del recorrido
    assert window.saturated


def test_first_order_response_reaches_63_percent_in_one_time_constant() -> None:
    heater = Actuator(ActuatorSpec("calefaccion", "fracción", time_constant=10.0))
    heater.command(1.0)
    assert heater.advance(10.0) == pytest.approx(1 - math.exp(-1), rel=1e-9)
    assert heater.advance(10.0) == pytest.approx(1 - math.exp(-2), rel=1e-9)
    # Nunca llega del todo, pero se acerca tanto como haga falta
    heater.advance(1000.0)
    assert heater.position == pytest.approx(1.0, abs=1e-6)


def test_the_dead_band_ignores_small_corrections() -> None:
    valve = Actuator(ActuatorSpec("valvula", "fracción", dead_band=0.05), position=0.5)
    valve.command(0.53)
    assert valve.advance(1.0) == 0.5  # 3 % no mueve el vástago
    valve.command(0.6)
    assert valve.advance(1.0) == pytest.approx(0.6)


def test_rate_limit_and_time_constant_combine_to_the_slower_of_the_two() -> None:
    slow = Actuator(ActuatorSpec("mezcla", "fracción", max_rate=0.02, time_constant=5.0))
    slow.command(1.0)
    assert slow.advance(1.0) == pytest.approx(0.02)  # manda el límite de velocidad
    quick = Actuator(ActuatorSpec("mezcla", "fracción", max_rate=10.0, time_constant=5.0))
    quick.command(1.0)
    assert quick.advance(1.0) == pytest.approx(1 - math.exp(-0.2))  # manda la constante de tiempo


@pytest.mark.parametrize(
    "call",
    [
        lambda: SensorSpec("x", "u", 10.0, 10.0),
        lambda: SensorSpec("x", "u", 0.0, 10.0, noise=-1),
        lambda: SensorSpec("x", "u", 0.0, 10.0, calibrated_range=(5.0, 20.0)),
        lambda: SensorSpec("x", "u", 0.0, 10.0, calibrated_range=(8.0, 2.0)),
        lambda: ActuatorSpec("x", "u", 1.0, 0.0),
        lambda: ActuatorSpec("x", "u", max_rate=0.0),
        lambda: ActuatorSpec("x", "u", time_constant=-1.0),
        lambda: sensor(CLEAN).read(20.0, 0.0),
        lambda: Actuator(ActuatorSpec("x", "u")).advance(-1.0),
    ],
)
def test_impossible_specifications_are_rejected(call) -> None:
    with pytest.raises(ValueError):
        call()
