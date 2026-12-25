"""El descriptor de gemelo: que valide lo que dice validar y que sirva para más de un sistema."""

from pathlib import Path

import numpy as np
import pytest
from biosphere.core.provenance import Provenance
from biosphere.models import bioreactor, wastewater
from biosphere.models.instruments import ActuatorSpec, Condition, SensorSpec
from biosphere.models.twin import (
    ActuatorBinding,
    SensorBinding,
    Twin,
    TwinSpec,
    load,
)

LABORATORY = Path(__file__).resolve().parents[1] / "datasets/twins/biorreactor-laboratorio.yaml"


def oxygen_sensor(**kwargs: float) -> SensorBinding:
    return SensorBinding("OD-01", "oxygen", SensorSpec("OD-01", "mg/L", 0.0, 20.0, **kwargs))  # type: ignore[arg-type]


def minimal(**kwargs: object) -> TwinSpec:
    base: dict[str, object] = {
        "name": "mínimo",
        "system": "biorreactor",
        "sensors": (oxygen_sensor(),),
        "actuators": (),
    }
    return TwinSpec(**(base | kwargs))  # type: ignore[arg-type]


def twin(spec: TwinSpec | None = None, seed: int = 3) -> Twin:
    return Twin(spec or minimal(), bioreactor.Driver(), np.random.default_rng(seed))


def test_the_example_file_loads_and_matches_the_real_system() -> None:
    spec = load(LABORATORY)
    assert spec.system == "biorreactor"
    assert {s.sensor_id for s in spec.sensors} == {"OD-01", "DO-01", "HPLC-01", "LT-01"}
    assert spec.constants == {"feed_substrate": 300}
    instrument = Twin(spec, bioreactor.Driver(), np.random.default_rng(0))
    assert instrument.inputs() == {"feed_substrate": 300, "feed_rate": 0.0, "harvest_rate": 0.0}


def test_an_unknown_field_in_the_file_is_an_error(tmp_path: Path) -> None:
    """Una errata en una clave no puede quedarse en silencio: cambiaría lo que se cree medido."""
    text = LABORATORY.read_text("utf-8").replace("noise:", "noize:", 1)
    bad = tmp_path / "mal.yaml"
    bad.write_text(text, "utf-8")
    with pytest.raises(ValueError, match="noize"):
        load(bad)


def test_a_sensor_cannot_measure_something_the_system_does_not_expose() -> None:
    spec = minimal(sensors=(SensorBinding("T-01", "temperature", SensorSpec("T-01", "°C", 0.0, 50.0)),))
    with pytest.raises(ValueError, match="que 'biorreactor' no expone"):
        twin(spec)


def test_units_are_not_converted_behind_your_back() -> None:
    spec = minimal(sensors=(SensorBinding("OD-01", "oxygen", SensorSpec("OD-01", "g/L", 0.0, 20.0)),))
    with pytest.raises(ValueError, match="no se convierten unidades"):
        twin(spec)


def test_an_actuator_cannot_exceed_the_physical_travel_of_its_input() -> None:
    spec = minimal(actuators=(ActuatorBinding("P-01", "feed_rate", ActuatorSpec("P-01", "L/h", 0.0, 50.0)),))
    with pytest.raises(ValueError, match="recorrido físico"):
        twin(spec)


def test_an_actuator_cannot_drive_an_input_that_does_not_exist() -> None:
    spec = minimal(actuators=(ActuatorBinding("X-01", "stirring", ActuatorSpec("X-01", "rpm", 0.0, 900.0)),))
    with pytest.raises(ValueError, match="no es una entrada"):
        twin(spec)


def test_the_descriptor_rejects_contradictions_by_itself() -> None:
    pump = ActuatorBinding("P-01", "feed_rate", ActuatorSpec("P-01", "L/h", 0.0, 1.0))
    with pytest.raises(ValueError, match="no declara sensores"):
        minimal(sensors=())
    with pytest.raises(ValueError, match="repetidos"):
        minimal(sensors=(oxygen_sensor(), oxygen_sensor()))
    with pytest.raises(ValueError, match="misma entrada"):
        minimal(actuators=(pump, ActuatorBinding("P-02", "feed_rate", ActuatorSpec("P-02", "L/h"))))
    with pytest.raises(ValueError, match="constante y estar accionada"):
        minimal(actuators=(pump,), constants={"feed_rate": 0.5})


def test_a_constant_outside_the_input_range_is_rejected() -> None:
    with pytest.raises(ValueError, match="sale del recorrido"):
        twin(minimal(constants={"feed_substrate": 5000.0}))


def test_readings_are_simulated_and_kept_apart_from_the_truth() -> None:
    instrument = twin(minimal(sensors=(oxygen_sensor(noise=0.1),)))
    readings = instrument.advance(60.0)
    assert len(readings) == 1
    assert readings[0].origin is Provenance.SIMULATED
    assert readings[0].sensor == "OD-01"
    truth = instrument.truth()
    assert readings[0].value != truth["oxygen"]  # con ruido, medir no es saber
    assert instrument.error(readings)["OD-01"] == pytest.approx(readings[0].value - truth["oxygen"])


def test_each_sensor_measures_at_its_own_pace() -> None:
    """Un sensor de laboratorio no entrega un dato por cada paso del simulador."""
    instrument = Twin(load(LABORATORY), bioreactor.Driver(), np.random.default_rng(0))
    counts: dict[str, int] = {}
    for _ in range(60):  # una hora, en pasos de un minuto
        for reading in instrument.advance(60.0):
            counts[reading.sensor] = counts.get(reading.sensor, 0) + 1
    assert counts == {"OD-01": 60, "LT-01": 60, "DO-01": 6}  # el análisis de sustrato aún no toca
    assert instrument.seconds == 3600.0


def test_the_delayed_sampling_interval_is_the_one_the_sensor_sees() -> None:
    """Un sensor que mide cada 10 minutos acumula 10 minutos de deriva entre lecturas, no uno."""
    slow = SensorBinding("DO-01", "biomass", SensorSpec("DO-01", "g/L", 0.0, 30.0, drift=1.0), 600.0)
    instrument = twin(minimal(sensors=(oxygen_sensor(), slow)))
    for _ in range(10):
        readings = instrument.advance(60.0)
    biomass = next(r for r in readings if r.sensor == "DO-01")
    assert biomass.seconds == pytest.approx(600.0)


def test_commanding_is_not_moving() -> None:
    pump = ActuatorBinding("P-01", "feed_rate", ActuatorSpec("P-01", "L/h", 0.0, 1.0, max_rate=0.01))
    instrument = twin(minimal(actuators=(pump,)))
    assert instrument.command("P-01", 0.8) == 0.8
    assert instrument.inputs()["feed_rate"] == 0.0  # la orden aún no ha llegado al vástago
    instrument.advance(10.0)
    assert instrument.inputs()["feed_rate"] == pytest.approx(0.1)  # 0,01 L/h por segundo
    assert instrument.command("P-01", 5.0) == 1.0  # recortado al recorrido declarado
    with pytest.raises(KeyError, match="PX-99"):
        instrument.command("PX-99", 0.5)


def test_the_pump_really_fills_the_reactor() -> None:
    """Extremo a extremo: orden, actuador, sistema y sensor de nivel."""
    spec = load(LABORATORY)
    instrument = Twin(spec, bioreactor.Driver(start_volume=5.0), np.random.default_rng(5))
    instrument.command("P-01", 1.0)
    for _ in range(60):  # una hora en pasos de un minuto
        readings = instrument.advance(60.0)
    level = next(r for r in readings if r.sensor == "LT-01")
    assert instrument.truth()["volume"] == pytest.approx(6.0, abs=0.05)  # 1 L/h durante una hora
    assert level.value == pytest.approx(6.0, abs=0.1)
    assert level.condition is Condition.NOMINAL


def test_the_same_descriptor_works_for_another_system() -> None:
    """La prueba de que esto no es el gemelo del biorreactor con otro nombre."""
    spec = TwinSpec(
        name="depuradora",
        system="aguas",
        sensors=(
            SensorBinding("AN-01", "ammonium", SensorSpec("AN-01", "kg/m³", 0.0, 0.1, noise=0.001), 900.0),
            SensorBinding("OD-02", "oxygen", SensorSpec("OD-02", "kg/m³", 0.0, 0.015, noise=0.0002)),
        ),
        constants={"flow": 1000.0, "cod": 0.4, "ammonium": 0.04},
    )
    instrument = Twin(spec, wastewater.Driver(), np.random.default_rng(11))
    for _ in range(96):  # un día en pasos de un cuarto de hora
        readings = instrument.advance(900.0)
    assert {r.sensor for r in readings} == {"AN-01", "OD-02"}
    assert instrument.truth()["sludge_age"] == pytest.approx(20.0, rel=1e-6)
    assert instrument.truth()["cod"] < 0.4  # la planta está depurando


def test_a_descriptor_does_not_fit_the_wrong_system() -> None:
    spec = TwinSpec("mezcla", "aguas", (oxygen_sensor(),), ())
    with pytest.raises(ValueError, match="describe 'aguas', no 'biorreactor'"):
        Twin(spec, bioreactor.Driver(), np.random.default_rng(0))
