"""El agente del equipo, probado de verdad: supervisor, intermediario y placa hablando entre sí.

La placa no está, pero el protocolo sí: estos tests levantan mosquitto, ponen el agente a un lado y
la pasarela del supervisor al otro, y comprueban que una orden llega, se recorta, caduca o se para
sola. Lo que no se prueba aquí es el firmware de C++, y así está declarado en `firmware/README.md`.
"""

import shutil
import socket
import subprocess
import time
from collections.abc import Callable, Iterator
from datetime import UTC, datetime, timedelta
from itertools import count
from pathlib import Path

import pytest
from biosphere.core.actuators import ActuatorType, DeviceMode
from biosphere.core.ports import Command, CommandOrigin
from biosphere.iot.device import Channel, DeviceAgent
from biosphere.iot.gateway import DeviceState, GatewayGuard
from biosphere.iot.mqtt import MqttGateway

pytestmark = pytest.mark.mqtt
#: Cada test en su propia instalación: así ningún tema retenido pasa de una prueba a la siguiente.
_COUNTER = count(1)
SETTLE = 0.6


class FakeBoard:
    """Una placa de mentira que apunta lo que le mandan escribir."""

    def __init__(self) -> None:
        self.writes: list[tuple[str, float]] = []

    def write(self, actuator_id: str, level: float) -> None:
        self.writes.append((actuator_id, level))

    @property
    def last(self) -> tuple[str, float] | None:
        return self.writes[-1] if self.writes else None


def wait_until(condition: Callable[[], bool], *, timeout: float = 8.0) -> bool:
    """Espera a que algo ocurra en lugar de dormir un rato fijo.

    Un `sleep` generoso falla igualmente el día que la máquina va cargada, y alarga todos los tests
    el resto de los días.
    """
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if condition():
            return True
        time.sleep(0.02)
    return False


def free_port() -> int:
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        return int(probe.getsockname()[1])


@pytest.fixture(scope="module")
def broker(tmp_path_factory: pytest.TempPathFactory) -> Iterator[int]:
    if shutil.which("mosquitto") is None:
        pytest.skip("Instala mosquitto para ejecutar los tests del equipo")
    port = free_port()
    config: Path = tmp_path_factory.mktemp("mqtt") / "mosquitto.conf"
    config.write_text(f"listener {port} 127.0.0.1\nallow_anonymous true\n", "utf-8")
    process = subprocess.Popen(
        ["mosquitto", "-c", str(config)], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL
    )
    deadline = time.monotonic() + 5
    while time.monotonic() < deadline:
        with socket.socket() as probe:
            if probe.connect_ex(("127.0.0.1", port)) == 0:
                break
        time.sleep(0.05)
    else:
        process.terminate()
        pytest.skip("mosquitto no llegó a escuchar")
    yield port
    process.terminate()
    process.wait(timeout=5)


def channels() -> dict[str, Channel]:
    """Un ventilador que puede estar siempre encendido y una válvula que no."""
    return {
        "VT-01": Channel("VT-01", ActuatorType.FAN, maximum=0.6),
        "EV-01": Channel("EV-01", ActuatorType.IRRIGATION, max_run_seconds=1.0),
    }


@pytest.fixture
def installation() -> str:
    return f"banco-{next(_COUNTER)}"


@pytest.fixture
def board() -> FakeBoard:
    return FakeBoard()


@pytest.fixture
def agent(broker: int, board: FakeBoard, installation: str) -> Iterator[DeviceAgent]:
    device = DeviceAgent(board, installation, channels(), watchdog_seconds=1.0)
    device.connect("127.0.0.1", broker)
    time.sleep(SETTLE / 2)
    yield device
    device.close()


@pytest.fixture
def supervisor(broker: int, agent: DeviceAgent, installation: str) -> Iterator[MqttGateway]:
    link = MqttGateway("127.0.0.1", broker, installation, mode=DeviceMode.SIMULATED, client_id="motor")
    link.connect()
    time.sleep(SETTLE)
    yield link
    link.close()


def order(level: float, actuator_id: str, kind: ActuatorType, *, ttl_seconds: float = 120) -> Command:
    issued = datetime.now(UTC) - timedelta(seconds=1)
    return Command(
        actuator_id=actuator_id,
        actuator=kind,
        level=level,
        origin=CommandOrigin.PID,
        reason="prueba de banco",
        issued_at=issued,
        expires_at=issued + timedelta(seconds=ttl_seconds),
    )


def guard(link: MqttGateway) -> GatewayGuard:
    return GatewayGuard(link, mode=DeviceMode.SIMULATED, dwell_seconds=0.0, confirmation_seconds=5.0)


def test_the_order_crosses_the_whole_chain(
    supervisor: MqttGateway, agent: DeviceAgent, board: FakeBoard
) -> None:
    """Supervisor, guardián, intermediario, agente, placa y vuelta: la cadena entera."""
    assert supervisor.status(datetime.now(UTC)).state is DeviceState.READY
    guard(supervisor).send(order(0.5, "VT-01", ActuatorType.FAN), datetime.now(UTC))
    assert wait_until(lambda: board.last == ("VT-01", 0.5))  # la placa lo escribió
    assert wait_until(
        lambda: supervisor.levels().get("VT-01") == 0.5
    )  # y el supervisor se enteró por el propio equipo


def test_the_board_cuts_an_order_above_its_own_maximum(
    supervisor: MqttGateway, agent: DeviceAgent, board: FakeBoard
) -> None:
    """El máximo lo pone la placa, no quien manda. Un 1,0 sobre un equipo de 0,6 se recorta."""
    guard(supervisor).send(order(1.0, "VT-01", ActuatorType.FAN), datetime.now(UTC))
    assert wait_until(lambda: board.last == ("VT-01", 0.6))
    assert wait_until(
        lambda: supervisor.levels().get("VT-01") == 0.6
    )  # y lo que se publica es lo que de verdad hay
    assert agent.channels["VT-01"].refusals == 1


def test_an_order_that_arrived_late_is_not_obeyed(
    supervisor: MqttGateway, agent: DeviceAgent, board: FakeBoard
) -> None:
    """Obedecer una orden caducada es actuar con información vieja."""
    stale = order(0.4, "VT-01", ActuatorType.FAN, ttl_seconds=0.5)
    time.sleep(0.8)  # la orden caduca mientras viaja
    agent._on_message(agent._client, None, _as_message(stale, agent))
    time.sleep(SETTLE / 2)
    assert board.writes == []  # la placa no movió nada
    assert agent.channels["VT-01"].refusals == 1


def _as_message(command: Command, agent: DeviceAgent):  # type: ignore[no-untyped-def]
    """Una orden ya serializada, como la que publica la pasarela."""
    import json

    from paho.mqtt.client import MQTTMessage

    message = MQTTMessage(topic=agent.topics.command(command.actuator_id).encode())
    message.payload = json.dumps(
        {"level": command.level, "order": "prueba", "expires_at": command.expires_at.isoformat()}
    ).encode()
    return message


def test_the_valve_closes_itself_after_too_long_running(
    supervisor: MqttGateway, agent: DeviceAgent, board: FakeBoard
) -> None:
    """El interbloqueo que importa: nadie se lo manda, y es el que sigue estando si el servidor no."""
    guard(supervisor).send(order(1.0, "EV-01", ActuatorType.IRRIGATION), datetime.now(UTC))
    assert wait_until(lambda: board.last == ("EV-01", 1.0))
    assert agent.tick(datetime.now(UTC)) == ""  # todavía no le toca
    time.sleep(1.1)  # supera el máximo de marcha continua
    reason = agent.tick(datetime.now(UTC))
    assert "segundos" in reason or "s seguidos" in reason
    assert board.last == ("EV-01", 0.0)
    assert wait_until(
        lambda: supervisor.levels().get("EV-01") == 0.0
    )  # y el supervisor se entera de que se cerró sola


def test_the_board_goes_safe_when_the_supervisor_goes_quiet(
    supervisor: MqttGateway, agent: DeviceAgent, board: FakeBoard
) -> None:
    """El perro guardián: sin señal, el equipo no se queda como estaba."""
    guard(supervisor).send(order(0.5, "VT-01", ActuatorType.FAN), datetime.now(UTC))
    assert wait_until(lambda: agent.channels["VT-01"].level == 0.5)
    time.sleep(1.2)  # el supervisor calla más de lo que el perro guardián tolera
    reason = agent.tick(datetime.now(UTC))
    assert "sin señal del supervisor" in reason
    assert board.last == ("VT-01", 0.0)
    assert agent.tick(datetime.now(UTC)) == ""  # no se repite el aviso una vez ya está seguro


def test_the_board_ignores_what_is_not_its_business(
    supervisor: MqttGateway, agent: DeviceAgent, board: FakeBoard
) -> None:
    guard(supervisor).send(order(1.0, "OTRO-99", ActuatorType.HEATING), datetime.now(UTC))
    time.sleep(SETTLE)
    assert board.writes == []  # un equipo que no es suyo no le hace mover nada


def test_a_board_declares_impossible_limits_as_errors(board: FakeBoard, installation: str) -> None:
    with pytest.raises(ValueError, match="debe estar en"):
        Channel("VT-01", ActuatorType.FAN, maximum=1.5)
    with pytest.raises(ValueError, match="positiva"):
        Channel("EV-01", ActuatorType.IRRIGATION, max_run_seconds=0)
    with pytest.raises(ValueError, match="sin canales"):
        DeviceAgent(board, installation, {})
