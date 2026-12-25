"""El contrato de pasarela: que nada llegue a un equipo sin pasar por el guardián."""

from datetime import UTC, datetime, timedelta

import pytest
from biosphere.core.actuators import ActuatorType, DeviceMode
from biosphere.core.ports import Command, CommandOrigin
from biosphere.iot.gateway import (
    AuthorisedCommand,
    CommandRefused,
    DeviceState,
    GatewayGuard,
    HardwareAuthorisation,
    HardwareBlocked,
)
from biosphere.iot.simulated import SimulatedGateway

NOW = datetime(2026, 3, 1, 10, 0, tzinfo=UTC)


def order(
    actuator: ActuatorType = ActuatorType.FAN,
    level: float = 0.6,
    *,
    at: datetime = NOW,
    minutes: float = 5,
    actuator_id: str = "VT-01",
) -> Command:
    return Command(
        actuator_id=actuator_id,
        actuator=actuator,
        level=level,
        origin=CommandOrigin.PID,
        reason="prueba",
        issued_at=at,
        expires_at=at + timedelta(minutes=minutes),
    )


def guard(**kwargs: object) -> tuple[SimulatedGateway, GatewayGuard]:
    gateway = SimulatedGateway(NOW, **kwargs)  # type: ignore[arg-type]
    return gateway, GatewayGuard(gateway, dwell_seconds=10.0, confirmation_seconds=30.0)


def test_a_device_cannot_be_driven_without_the_guard() -> None:
    """La garantía estructural: sin el tipo que solo emite el guardián, no hay forma de mandar."""
    gateway, keeper = guard()
    with pytest.raises(CommandRefused, match="solo la emite el guardián"):
        AuthorisedCommand(order(), NOW, 0.6, object())  # type: ignore[arg-type]
    ack = keeper.send(order(), NOW)
    assert ack.accepted and ack.confirmed
    assert gateway.levels() == {"VT-01": 0.6}


def test_an_expired_or_future_command_never_reaches_the_device() -> None:
    gateway, keeper = guard()
    stale = order(at=NOW - timedelta(minutes=10), minutes=5)
    with pytest.raises(CommandRefused, match="caducado"):
        keeper.send(stale, NOW)
    with pytest.raises(CommandRefused, match="futuro"):
        keeper.send(order(at=NOW + timedelta(minutes=1)), NOW)
    assert gateway.levels() == {}


def test_a_broken_link_stops_everything() -> None:
    gateway, keeper = guard()
    gateway.disconnect(NOW)
    with pytest.raises(CommandRefused, match="Sin enlace"):
        keeper.send(order(), NOW)
    gateway.reconnect(NOW)
    assert keeper.send(order(), NOW).accepted


def test_a_degraded_link_only_accepts_safe_orders() -> None:
    """Si el equipo no confirma lo que hace, solo se le puede pedir que se apague."""
    gateway, keeper = guard()
    gateway.disconnect(NOW, DeviceState.DEGRADED)
    with pytest.raises(CommandRefused, match="solo se admiten órdenes seguras"):
        keeper.send(order(level=0.6), NOW)
    assert keeper.send(order(level=0.0), NOW).accepted is False  # el equipo degradado no ejecuta


def test_on_off_devices_only_understand_on_or_off() -> None:
    _, keeper = guard()
    riego = order(ActuatorType.IRRIGATION, 0.4, actuator_id="EV-01")
    assert keeper.send(riego, NOW).level == 0.0
    later = NOW + timedelta(seconds=30)
    assert keeper.send(order(ActuatorType.IRRIGATION, 0.7, at=later, actuator_id="EV-01"), later).level == 1.0
    assert keeper.send(order(ActuatorType.FAN, 0.4), NOW).level == 0.4  # el ventilador sí modula


def test_the_dwell_time_protects_the_equipment() -> None:
    """Un relé al que se le cambia de estado cada dos segundos se rompe."""
    _, keeper = guard()
    keeper.send(order(level=0.6), NOW)
    soon = NOW + timedelta(seconds=4)
    with pytest.raises(CommandRefused, match="Tiempo mínimo"):
        keeper.send(order(level=0.2, at=soon), soon)
    # Repetir la misma orden no es cambiar de estado, y no molesta al equipo
    assert keeper.send(order(level=0.6, at=soon), soon).accepted
    later = NOW + timedelta(seconds=15)
    assert keeper.send(order(level=0.2, at=later), later).accepted


def test_an_unconfirmed_order_is_reported_as_overdue() -> None:
    """El equipo dijo que sí, pero no confirma: eso no es haber actuado."""
    gateway, keeper = guard(confirmation_seconds=120.0)
    ack = keeper.send(order(), NOW)
    assert ack.accepted and not ack.confirmed
    assert keeper.overdue(NOW + timedelta(seconds=20)) == ()
    assert keeper.overdue(NOW + timedelta(seconds=45)) == ("VT-01",)
    assert gateway.levels() == {}  # nada confirmado: el estado real sigue sin conocerse
    gateway.settle(NOW + timedelta(seconds=120))
    keeper.confirm("VT-01")
    assert keeper.overdue(NOW + timedelta(seconds=200)) == ()
    assert gateway.levels() == {"VT-01": 0.6}


def test_the_emergency_stop_works_with_the_link_down_and_only_a_person_releases_it() -> None:
    gateway, keeper = guard()
    keeper.send(order(level=0.8), NOW)
    gateway.disconnect(NOW)
    keeper.emergency_stop("humo en la sala", NOW)
    assert keeper.stopped and gateway.halted == "humo en la sala"
    assert gateway.levels() == {"VT-01": 0.0}  # posición segura
    with pytest.raises(CommandRefused, match="Parada de emergencia activa"):
        keeper.send(order(), NOW + timedelta(minutes=1))
    with pytest.raises(ValueError, match="identificar"):
        keeper.release("")
    keeper.release("administradora")
    with pytest.raises(CommandRefused, match="Sin enlace"):  # rearmar no arregla el enlace
        keeper.send(order(at=NOW + timedelta(minutes=1)), NOW + timedelta(minutes=1))
    gateway.reconnect(NOW)
    assert keeper.send(order(at=NOW + timedelta(minutes=1)), NOW + timedelta(minutes=1)).accepted
    with pytest.raises(ValueError, match="motivo"):
        keeper.emergency_stop("", NOW)


def test_hardware_mode_stays_blocked_until_the_three_conditions_are_met() -> None:
    gateway, _ = guard()
    with pytest.raises(HardwareBlocked) as refused:
        GatewayGuard(gateway, mode=DeviceMode.HARDWARE)
    assert "confirmación de estado" in str(refused.value)
    assert "parada de emergencia física" in str(refused.value)
    assert "administrador" in str(refused.value)

    partial = HardwareAuthorisation(state_confirmation=True, physical_emergency_stop=True)
    assert partial.missing == ("activación explícita de un administrador",)
    with pytest.raises(HardwareBlocked):
        GatewayGuard(gateway, mode=DeviceMode.HARDWARE, authorisation=partial)

    complete = HardwareAuthorisation(True, True, "mikel")
    assert complete.complete
    keeper = GatewayGuard(gateway, mode=DeviceMode.HARDWARE, authorisation=complete)
    # Y aun autorizado, no manda a una pasarela simulada: los modos deben coincidir
    with pytest.raises(CommandRefused, match="modo"):
        keeper.send(order(), NOW)


def test_impossible_guard_settings_are_rejected() -> None:
    gateway, _ = guard()
    for options in ({"dwell_seconds": -1.0}, {"confirmation_seconds": 0.0}):
        with pytest.raises(ValueError, match="imposibles"):
            GatewayGuard(gateway, **options)  # type: ignore[arg-type]
