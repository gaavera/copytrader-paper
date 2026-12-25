"""Pasarela MQTT contra un intermediario de verdad.

No hay ningún intermediario simulado: estos tests levantan **mosquitto** en un puerto libre y hablan
por la red local con un equipo de mentira. Si mosquitto no está instalado, se saltan y lo dicen; no
se finge una conexión que no existe.
"""

import json
import shutil
import socket
import subprocess
import time
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from biosphere.core.actuators import ActuatorType, DeviceMode
from biosphere.core.ports import Command, CommandOrigin
from biosphere.iot.gateway import CommandRefused, DeviceState, GatewayGuard
from biosphere.iot.mqtt import OFFLINE, ONLINE, LinkError, MqttGateway, Topics
from paho.mqtt import client as mqtt
from paho.mqtt.enums import CallbackAPIVersion

pytestmark = pytest.mark.mqtt
INSTALLATION = "prueba"
TOPICS = Topics(INSTALLATION)
#: Margen para que un mensaje vaya y vuelva por la red local. Generoso a propósito: un test que
#: falla una vez de cada veinte por ir justo de tiempo no sirve para nada.
SETTLE = 0.6


def free_port() -> int:
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        return int(probe.getsockname()[1])


@pytest.fixture(scope="module")
def broker(tmp_path_factory: pytest.TempPathFactory) -> Iterator[int]:
    """Un mosquitto propio, en su puerto, que muere al acabar el módulo."""
    if shutil.which("mosquitto") is None:
        pytest.skip("Instala mosquitto para ejecutar los tests de MQTT")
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


class FakeDevice:
    """Equipo de mentira: obedece las órdenes que le llegan y publica lo que ha hecho."""

    def __init__(self, port: int, *, obedient: bool = True) -> None:
        self.obedient = obedient
        self.orders: list[dict[str, object]] = []
        self.client = mqtt.Client(CallbackAPIVersion.VERSION2, client_id="equipo")
        self.client.will_set(TOPICS.availability, OFFLINE, qos=1, retain=True)
        self.client.on_message = self._on_message
        self.client.connect("127.0.0.1", port, 20)
        self.client.subscribe(f"biosphere/{INSTALLATION}/actuador/+/orden", 1)
        self.client.loop_start()
        self.client.publish(TOPICS.availability, ONLINE, qos=1, retain=True)

    def _on_message(self, _client: mqtt.Client, _data: object, message: mqtt.MQTTMessage) -> None:
        order = json.loads(message.payload)
        self.orders.append(order)
        if self.obedient:
            self.publish_state(message.topic.split("/")[-2], float(order["level"]))

    def publish_state(self, actuator_id: str, level: float | str) -> None:
        payload = (
            level if isinstance(level, str) else json.dumps({"level": level, "at": str(datetime.now(UTC))})
        )
        self.client.publish(TOPICS.state(actuator_id), payload, qos=1, retain=True)

    def die(self) -> None:
        """Se va sin despedirse: el intermediario publicará su testamento."""
        self.client.loop_stop()
        self.client._sock_close()

    def leave(self) -> None:
        self.client.publish(TOPICS.availability, OFFLINE, qos=1, retain=True)
        self.client.loop_stop()
        self.client.disconnect()


#: Equipos que aparecen en estos tests. Sus temas retenidos hay que limpiarlos entre pruebas.
ACTUATOR_IDS = ("VT-01", "EV-01")


@pytest.fixture
def device(broker: int) -> Iterator[FakeDevice]:
    fake = FakeDevice(broker)
    yield fake
    # Un tema retenido sobrevive al cliente que lo publicó: eso es MQTT, no un fallo. Si no se
    # limpia, el test siguiente empieza creyéndose el estado del anterior.
    for actuator_id in ACTUATOR_IDS:
        fake.client.publish(TOPICS.state(actuator_id), b"", qos=1, retain=True)
    fake.client.publish(TOPICS.availability, b"", qos=1, retain=True)
    time.sleep(SETTLE / 2)
    fake.leave()


@pytest.fixture
def gateway(broker: int, device: FakeDevice) -> Iterator[MqttGateway]:
    """La pasarela se declara en modo simulado porque al otro lado hay un equipo de mentira."""
    link = MqttGateway("127.0.0.1", broker, INSTALLATION, mode=DeviceMode.SIMULATED, client_id="motor")
    link.connect()
    time.sleep(SETTLE)
    yield link
    link.close()


def order(level: float, actuator_id: str = "VT-01", kind: ActuatorType = ActuatorType.FAN) -> Command:
    issued = datetime.now(UTC) - timedelta(seconds=1)
    return Command(
        actuator_id=actuator_id,
        actuator=kind,
        level=level,
        origin=CommandOrigin.PID,
        reason="prueba",
        issued_at=issued,
        expires_at=issued + timedelta(minutes=2),
    )


def guard_for(link: MqttGateway) -> GatewayGuard:
    return GatewayGuard(link, mode=DeviceMode.SIMULATED, dwell_seconds=0.0, confirmation_seconds=1.0)


def test_an_order_travels_and_the_device_answers(gateway: MqttGateway, device: FakeDevice) -> None:
    keeper = guard_for(gateway)
    now = datetime.now(UTC)
    acknowledgement = keeper.send(order(0.6), now)
    assert acknowledgement.accepted
    assert not acknowledgement.confirmed  # publicar no es haber actuado
    time.sleep(SETTLE)
    assert gateway.levels() == {"VT-01": 0.6}
    assert device.orders[-1]["level"] == 0.6
    assert device.orders[-1]["order"].startswith("VT-01@")  # type: ignore[union-attr]
    keeper.confirm("VT-01")
    assert keeper.overdue(datetime.now(UTC) + timedelta(seconds=10)) == ()


def test_a_command_is_never_retained(gateway: MqttGateway, device: FakeDevice, broker: int) -> None:
    """Una orden retenida se reentregaría al reconectar: un riego a las tres de la mañana."""
    guard_for(gateway).send(order(1.0, "EV-01", ActuatorType.IRRIGATION), datetime.now(UTC))
    time.sleep(SETTLE)
    late = FakeDevice(broker)  # se suscribe después de que la orden ya pasó
    time.sleep(SETTLE)
    assert late.orders == []  # no recibe órdenes viejas
    late.leave()


def test_the_state_is_retained_so_a_new_program_knows_where_things_are(
    gateway: MqttGateway, device: FakeDevice, broker: int
) -> None:
    guard_for(gateway).send(order(0.4), datetime.now(UTC))
    time.sleep(SETTLE)
    fresh = MqttGateway("127.0.0.1", broker, INSTALLATION, mode=DeviceMode.SIMULATED, client_id="otro")
    fresh.connect()
    time.sleep(SETTLE)
    assert fresh.levels() == {"VT-01": 0.4}  # lo sabe sin preguntar y sin tocar nada
    assert fresh.status(datetime.now(UTC)).state is DeviceState.READY
    fresh.close()


def test_nonsense_from_the_device_is_counted_not_believed(gateway: MqttGateway, device: FakeDevice) -> None:
    guard_for(gateway).send(order(0.5), datetime.now(UTC))
    time.sleep(SETTLE)
    device.publish_state("VT-01", "esto no es json")
    device.publish_state("VT-01", json.dumps({"level": 7.0}))  # nivel imposible
    device.publish_state("VT-01", json.dumps({"nivel": 0.1}))  # clave equivocada
    time.sleep(SETTLE)
    assert gateway.discarded == 3
    assert gateway.levels() == {"VT-01": 0.5}  # el último estado bueno sigue siendo el bueno


def test_a_dead_device_is_announced_by_the_broker(gateway: MqttGateway, device: FakeDevice) -> None:
    """El testamento: si el equipo deja de responder, el intermediario lo dice por él."""
    assert gateway.status(datetime.now(UTC)).state is DeviceState.READY
    device.die()
    time.sleep(2.0)  # el intermediario tarda en dar por muerto al cliente
    status = gateway.status(datetime.now(UTC))
    assert status.state is DeviceState.DEGRADED
    assert "no está conectado" in status.detail
    with pytest.raises(CommandRefused, match="solo se admiten órdenes seguras"):
        guard_for(gateway).send(order(0.9), datetime.now(UTC))


def test_halting_puts_everything_in_its_safe_position(gateway: MqttGateway, device: FakeDevice) -> None:
    keeper = guard_for(gateway)
    keeper.send(order(0.8), datetime.now(UTC))
    time.sleep(SETTLE)
    keeper.emergency_stop("prueba de parada", datetime.now(UTC))
    time.sleep(SETTLE)
    assert gateway.levels() == {"VT-01": 0.0}
    assert gateway.status(datetime.now(UTC)).state is DeviceState.STOPPED


def test_without_a_broker_nothing_pretends_to_work(broker: int) -> None:
    orphan = MqttGateway("127.0.0.1", free_port(), INSTALLATION, mode=DeviceMode.SIMULATED)
    with pytest.raises(LinkError, match="Sin intermediario"):
        orphan.connect(timeout=1.0)
    # Y una parada sin enlace se declara como no entregada, en vez de darse por hecha
    with pytest.raises(LinkError, match="parada de emergencia física"):
        orphan.halt("sin enlace", datetime.now(UTC))


def test_mqtt_assumes_real_equipment_until_someone_says_otherwise(broker: int, device: FakeDevice) -> None:
    """Una pasarela de red no sabe qué hay al otro lado, así que supone que hay un equipo de verdad."""
    link = MqttGateway("127.0.0.1", broker, INSTALLATION, client_id="por-omision")
    link.connect()
    time.sleep(SETTLE)
    assert link.status(datetime.now(UTC)).mode is DeviceMode.HARDWARE
    with pytest.raises(CommandRefused, match="modo"):
        GatewayGuard(link, dwell_seconds=0.0).send(order(0.3), datetime.now(UTC))
    link.close()


def test_the_topics_are_one_single_place() -> None:
    assert TOPICS.command("VT-01") == "biosphere/prueba/actuador/VT-01/orden"
    assert TOPICS.state("VT-01") == "biosphere/prueba/actuador/VT-01/estado"
    assert TOPICS.availability == "biosphere/prueba/estado"
    assert TOPICS.all_states == "biosphere/prueba/actuador/+/estado"
    for bad in ("", "casa/uno", "con+comodin", "con#almohadilla"):
        with pytest.raises(ValueError, match="no válido"):
            Topics(bad)
