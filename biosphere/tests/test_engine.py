"""El motor de control sobre una base de datos real: histórico, modos y persistencia."""

from datetime import UTC, datetime, timedelta

import pytest
from biosphere.backend.engine import GreenhouseRunner, run_once
from biosphere.core.actuators import ActuatorType, ControlMode, DeviceMode
from biosphere.core.provenance import Provenance, Quality
from biosphere.database.schema import (
    Actuator,
    ActuatorCommand,
    ActuatorState,
    CommandStatus,
    EngineState,
    Estimate,
    Event,
    Greenhouse,
    ResourceUsage,
    Sensor,
    SensorCalibration,
    SensorReading,
    WeatherObservation,
)
from biosphere.database.seed import seed
from conftest import ROOT
from sqlalchemy import Engine, delete, func, select
from sqlalchemy.orm import Session

pytestmark = pytest.mark.db
START = datetime(2026, 5, 20, 9, 0, tzinfo=UTC)


@pytest.fixture
def prepared(engine: Engine) -> int:
    """Un invernadero recién sembrado, sin histórico ni estado del motor."""
    with Session(engine) as session, session.begin():
        seed(session, ROOT / "datasets/crops")
        session.execute(delete(SensorReading))
        session.execute(delete(ActuatorCommand))
        session.execute(delete(EngineState))
        session.execute(delete(Estimate))
        session.execute(delete(ResourceUsage))
        session.execute(delete(WeatherObservation))
        session.execute(delete(ActuatorState))
        greenhouse_id = session.scalar(select(func.min(Greenhouse.id)))
        session.get_one(Greenhouse, greenhouse_id).control_mode = ControlMode.AUTOMATIC.value
    assert greenhouse_id is not None
    return int(greenhouse_id)


def _advance(
    engine: Engine, greenhouse_id: int, runners: dict[int, GreenhouseRunner], until: datetime
) -> None:
    with Session(engine, expire_on_commit=False) as session, session.begin():
        runner = runners.get(greenhouse_id)
        if runner is None:
            runner = GreenhouseRunner(
                session, session.get_one(Greenhouse, greenhouse_id), until, history_days=1
            )
        else:
            runner.refresh(session)
        runner.advance(session, until)
    runners[greenhouse_id] = runner


def test_first_run_builds_history_and_state(engine: Engine, prepared: int) -> None:
    runners: dict[int, GreenhouseRunner] = {}
    _advance(engine, prepared, runners, START)
    with Session(engine) as session:
        readings = session.execute(
            select(Sensor.variable, func.count(), func.min(SensorReading.ts), func.max(SensorReading.ts))
            .join(SensorReading)
            .where(Sensor.greenhouse_id == prepared)
            .group_by(Sensor.variable)
        ).all()
        state = session.get(EngineState, prepared)
        quality = session.execute(
            select(SensorReading.quality, SensorReading.source)
            .join(Sensor)
            .where(Sensor.greenhouse_id == prepared)
        ).all()
    assert len(readings) == 10
    for _, count, first, last in readings:
        assert count > 100  # un día completo a intervalos de cinco minutos
        assert last - first > timedelta(hours=20)
        assert last <= START
    assert state is not None and state.ts == START
    assert set(state.data["levels"]) == {a.value for a in ActuatorType}
    assert all(source == Provenance.SIMULATED.value for _, source in quality)
    assert {q for q, _ in quality} <= {x.value for x in Quality}


def test_resuming_continues_from_the_saved_state(engine: Engine, prepared: int) -> None:
    runners: dict[int, GreenhouseRunner] = {}
    _advance(engine, prepared, runners, START)
    with Session(engine) as session:
        before = session.get_one(EngineState, prepared).data["state"]
    # Un proceso nuevo: solo puede continuar a partir de lo guardado
    _advance(engine, prepared, {}, START + timedelta(minutes=30))
    with Session(engine) as session:
        state = session.get_one(EngineState, prepared)
        gap = session.scalar(
            select(func.count())
            .select_from(SensorReading)
            .join(Sensor)
            .where(Sensor.greenhouse_id == prepared, SensorReading.ts > START)
        )
    assert state.ts == START + timedelta(minutes=30)
    assert state.data["state"]["biomass"] > before["biomass"]
    assert gap and gap > 0  # el hueco se rellena, no se pierde


def test_estimates_are_never_stored_as_measurements(engine: Engine, prepared: int) -> None:
    _advance(engine, prepared, {}, START)
    with Session(engine) as session:
        sources = set(
            session.scalars(select(Estimate.source).where(Estimate.greenhouse_id == prepared)).all()
        )
        quantities = set(
            session.scalars(select(Estimate.quantity).where(Estimate.greenhouse_id == prepared)).all()
        )
    assert sources == {Provenance.ESTIMATED.value}
    assert {"biomass", "leaf_area_index", "transpiration", "water_stress"} <= quantities


def test_resource_usage_is_accounted_hourly(engine: Engine, prepared: int) -> None:
    _advance(engine, prepared, {}, START)
    with Session(engine) as session:
        rows = session.scalars(
            select(ResourceUsage).where(ResourceUsage.greenhouse_id == prepared).order_by(ResourceUsage.hour)
        ).all()
    assert len(rows) > 20
    assert all(r.irrigation_l >= 0 and r.heat_kwh >= 0 for r in rows)
    assert sum(r.irrigation_l for r in rows) > 0
    assert {a.value for a in ActuatorType} == set(rows[0].electricity_kwh)


def test_manual_command_is_applied_and_automatic_control_is_not(engine: Engine, prepared: int) -> None:
    runners: dict[int, GreenhouseRunner] = {}
    _advance(engine, prepared, runners, START)
    with Session(engine) as session, session.begin():
        session.get_one(Greenhouse, prepared).control_mode = ControlMode.MANUAL.value
        actuator = session.scalar(
            select(Actuator.id).where(
                Actuator.greenhouse_id == prepared, Actuator.type == ActuatorType.FAN.value
            )
        )
        session.add(
            ActuatorCommand(
                actuator_id=actuator, origin="user", status=CommandStatus.PENDING.value, requested_level=1.0,
                reason="prueba", username="tester", issued_at=START, expires_at=START + timedelta(minutes=5),
            )
        )  # fmt: skip
    _advance(engine, prepared, runners, START + timedelta(minutes=2))
    with Session(engine) as session:
        command = session.scalar(select(ActuatorCommand).where(ActuatorCommand.username == "tester"))
        state = session.get_one(EngineState, prepared)
    assert command is not None
    assert command.status == CommandStatus.APPLIED.value
    assert command.applied_level == 1.0
    assert state.data["levels"][ActuatorType.FAN.value] == 1.0
    # En manual el ventilador se queda donde lo dejó el usuario
    _advance(engine, prepared, runners, START + timedelta(minutes=20))
    with Session(engine) as session:
        assert session.get_one(EngineState, prepared).data["levels"][ActuatorType.FAN.value] == 1.0


def test_nothing_reaches_the_greenhouse_without_the_gateway(engine: Engine, prepared: int) -> None:
    """Con el enlace caído, una orden del usuario no mueve nada y se registra como rechazada."""
    runners: dict[int, GreenhouseRunner] = {}
    _advance(engine, prepared, runners, START)
    runner = runners[prepared]
    before = dict(runner.levels)
    runner.gateway.disconnect(runner.ts)

    with Session(engine) as session, session.begin():
        session.get_one(Greenhouse, prepared).control_mode = ControlMode.MANUAL.value
        actuator = session.scalar(
            select(Actuator.id).where(
                Actuator.greenhouse_id == prepared, Actuator.type == ActuatorType.FAN.value
            )
        )
        session.add(
            ActuatorCommand(
                actuator_id=actuator, origin="user", status=CommandStatus.PENDING.value, requested_level=1.0,
                reason="prueba", username="sin-enlace", issued_at=START,
                expires_at=START + timedelta(minutes=5),
            )
        )  # fmt: skip
    _advance(engine, prepared, runners, START + timedelta(minutes=2))

    with Session(engine) as session:
        command = session.scalar(select(ActuatorCommand).where(ActuatorCommand.username == "sin-enlace"))
        refusals = session.scalars(select(Event).where(Event.kind == "command_refused")).all()
    assert runners[prepared].levels == before  # el invernadero no se ha enterado de nada
    assert command is not None
    assert command.status == CommandStatus.REJECTED.value  # y la orden no se apunta como aplicada
    assert command.applied_level is None
    assert refusals and "Sin enlace" in refusals[0].message

    # Al recuperar el enlace, la siguiente orden sí llega
    runners[prepared].gateway.reconnect(runners[prepared].ts)
    with Session(engine) as session, session.begin():
        session.add(
            ActuatorCommand(
                actuator_id=actuator, origin="user", status=CommandStatus.PENDING.value, requested_level=1.0,
                reason="prueba", username="con-enlace", issued_at=START + timedelta(minutes=2),
                expires_at=START + timedelta(minutes=10),
            )
        )  # fmt: skip
    _advance(engine, prepared, runners, START + timedelta(minutes=4))
    with Session(engine) as session:
        command = session.scalar(select(ActuatorCommand).where(ActuatorCommand.username == "con-enlace"))
    assert command is not None and command.status == CommandStatus.APPLIED.value
    assert runners[prepared].levels[ActuatorType.FAN] == 1.0


def test_assisted_mode_proposes_without_acting(engine: Engine, prepared: int) -> None:
    runners: dict[int, GreenhouseRunner] = {}
    _advance(engine, prepared, runners, START)
    with Session(engine) as session, session.begin():
        # Primero se deja un equipo encendido a mano, para que el controlador quiera cambiarlo
        greenhouse = session.get_one(Greenhouse, prepared)
        greenhouse.control_mode = ControlMode.MANUAL.value
        actuator = session.scalar(
            select(Actuator.id).where(
                Actuator.greenhouse_id == prepared, Actuator.type == ActuatorType.FAN.value
            )
        )
        session.add(
            ActuatorCommand(
                actuator_id=actuator, origin="user", status=CommandStatus.PENDING.value, requested_level=1.0,
                reason="prueba", username="tester", issued_at=START, expires_at=START + timedelta(minutes=5),
            )
        )  # fmt: skip
    _advance(engine, prepared, runners, START + timedelta(minutes=1))
    with Session(engine) as session, session.begin():
        session.get_one(Greenhouse, prepared).control_mode = ControlMode.ASSISTED.value
        session.execute(delete(ActuatorCommand))
    _advance(engine, prepared, runners, START + timedelta(minutes=10))
    with Session(engine) as session:
        commands = session.scalars(
            select(ActuatorCommand).join(Actuator).where(Actuator.greenhouse_id == prepared)
        ).all()
    assert commands
    assert all(c.status == CommandStatus.PROPOSED.value for c in commands)
    assert all(c.applied_level is None for c in commands)


def test_run_once_handles_every_greenhouse(engine: Engine, prepared: int) -> None:
    runners: dict[int, GreenhouseRunner] = {}
    run_once(engine, runners, START, history_days=1)
    with Session(engine) as session:
        expected = set(session.scalars(select(Greenhouse.id)))
        stored = set(session.scalars(select(EngineState.greenhouse_id)))
    assert runners.keys() == expected == stored


def test_an_uncalibrated_instrument_is_a_warning_only_when_there_is_hardware(
    engine: Engine, prepared: int
) -> None:
    """En simulado no hay nada que calibrar; con equipo real, un sensor sin calibrar es un aviso."""
    with Session(engine, expire_on_commit=False) as session, session.begin():
        greenhouse = session.get_one(Greenhouse, prepared)
        runner = GreenhouseRunner(session, greenhouse, START, history_days=0)
        assert runner._calibration_debt(session, START) == {}  # modo simulado: ni un aviso

        greenhouse.device_mode = DeviceMode.HARDWARE.value
        physical = GreenhouseRunner(session, greenhouse, START, history_days=0)
        debt = physical._calibration_debt(session, START)
        assert debt, "con equipo real, lo que no se ha calibrado se dice"
        assert all("nunca se ha calibrado" in reason for reason in debt.values())

        sensor_id = next(iter(debt))
        session.add(
            SensorCalibration(
                sensor_id=sensor_id, ts=START - timedelta(days=5), reference=20.0, measured=20.1,
                standard="patrón de prueba", operator="tester", interval_days=90,
            )
        )  # fmt: skip
        session.flush()
        fresh = GreenhouseRunner(session, greenhouse, START, history_days=0)
        assert sensor_id not in fresh._calibration_debt(session, START)
        # Manda el intervalo de la última calibración, no el más corto que haya habido
        session.add(
            SensorCalibration(
                sensor_id=sensor_id, ts=START - timedelta(days=200), reference=20.0, measured=20.0,
                standard="patrón de prueba", operator="tester", interval_days=2,
            )
        )  # fmt: skip
        session.flush()
        again = GreenhouseRunner(session, greenhouse, START, history_days=0)
        assert sensor_id not in again._calibration_debt(session, START)
        # Y una calibración vieja vuelve a vencer
        old = GreenhouseRunner(session, greenhouse, START + timedelta(days=100), history_days=0)
        assert "días sin calibrar" in old._calibration_debt(session, START + timedelta(days=100))[sensor_id]
        greenhouse.device_mode = DeviceMode.SIMULATED.value


def test_a_dangerous_manual_order_is_cut_and_the_reason_is_recorded(engine: Engine, prepared: int) -> None:
    """El camino completo de la promesa central: nadie manda al equipo por encima del supervisor.

    Un operador pide calefacción a tope en un invernadero que ya está a 36 °C. La orden existe, se
    registra y se resuelve, pero **el equipo no se mueve**, y en la propia orden queda escrito por
    qué. Que el supervisor sepa recortarla ya está probado aparte; lo que se comprueba aquí es que
    el motor lo respeta y que el motivo llega hasta la base de datos, que es lo que después lee una
    persona.
    """
    runners: dict[int, GreenhouseRunner] = {}
    _advance(engine, prepared, runners, START)
    with Session(engine) as session, session.begin():
        session.get_one(Greenhouse, prepared).control_mode = ControlMode.MANUAL.value

    # Un invernadero sobrecalentado, en el estado del propio simulador, y tiempo para que las sondas
    # lo midan: sin lectura fresca el supervisor también bloquea la calefacción, pero por no saber la
    # temperatura, y entonces el test no probaría lo que dice probar.
    # Se mantiene caliente a propósito paso a paso: dejado a su aire, el simulador lo enfría de 36 a
    # 29 °C en veinte minutos, que es justo lo que debe hacer, pero entonces no habría calor que
    # vigilar cuando llegue la orden.
    hot = START
    for _ in range(6):
        runners[prepared].plant.state = runners[prepared].plant.state._replace(air=36.0)
        hot += timedelta(minutes=2)
        _advance(engine, prepared, runners, hot)
    runners[prepared].plant.state = runners[prepared].plant.state._replace(air=36.0)

    with Session(engine) as session, session.begin():
        heater = session.scalar(
            select(Actuator.id).where(
                Actuator.greenhouse_id == prepared, Actuator.type == ActuatorType.HEATING.value
            )
        )
        session.add(
            ActuatorCommand(
                actuator_id=heater, origin="user", status=CommandStatus.PENDING.value,
                requested_level=1.0, reason="quiero calor", username="imprudente", issued_at=hot,
                expires_at=hot + timedelta(minutes=5),
            )
        )  # fmt: skip

    _advance(engine, prepared, runners, hot + timedelta(minutes=2))

    with Session(engine) as session:
        command = session.scalar(select(ActuatorCommand).where(ActuatorCommand.username == "imprudente"))
        state = session.get_one(EngineState, prepared)
    assert command is not None
    assert command.requested_level == 1.0, "la orden debe quedar registrada tal como se pidió"
    assert command.status == CommandStatus.REJECTED.value
    # En un rechazo no hay nivel aplicado: no se movió nada, que no es lo mismo que mover a cero.
    assert command.applied_level is None
    assert state.data["levels"][ActuatorType.HEATING.value] == 0.0
    notes = command.evidence.get("notes", [])
    assert any("35 °C" in note for note in notes), f"sin el motivo escrito; se anotó {notes}"


def test_the_daily_dosing_ceiling_survives_a_restart(engine: Engine, prepared: int) -> None:
    """El contador de dosificación se guarda con el resto del estado, o el tope no vale nada.

    Un tope diario que se olvida al reiniciar el motor no es un tope: basta con que el proceso se
    caiga y vuelva para que la bomba empiece de cero. Se comprueba que el contador va y vuelve del
    estado guardado, y que un estado antiguo sin ese campo no rompe la reanudación.
    """
    runners: dict[int, GreenhouseRunner] = {}
    _advance(engine, prepared, runners, START)
    runners[prepared].dosed_today = {ActuatorType.PH_DOSING: 1234.0}
    _advance(engine, prepared, runners, START + timedelta(minutes=1))

    with Session(engine) as session:
        saved = session.get_one(EngineState, prepared).data
    assert saved["dosed_today"][ActuatorType.PH_DOSING.value] >= 1234.0

    # Un estado guardado por una versión anterior no lleva el campo: debe reanudarse, no romperse.
    with Session(engine) as session, session.begin():
        row = session.get_one(EngineState, prepared)
        row.data = {k: v for k, v in row.data.items() if k != "dosed_today"}
    _advance(engine, prepared, {}, START + timedelta(minutes=2))
