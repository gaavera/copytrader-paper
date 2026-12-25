"""El lado del equipo: lo que corre en la placa, no en el servidor.

Hasta ahora todo el código era del supervisor. Esto es lo otro: el programa que escucha las órdenes,
mueve el relé y dice lo que ha hecho. Está en Python para poder **probarlo de verdad** contra un
intermediario real; el firmware de ESP32 (en `firmware/`) es el mismo programa en C++, y ese sí está
sin probar contra hardware, y así se declara.

**Por qué el equipo tiene sus propios límites.** Un agente que obedece lo que le mandan es un agente
que riega catorce horas el día que el supervisor se cuelga con la orden puesta. Los interbloqueos del
servidor protegen del error de cálculo; los de aquí protegen de que el servidor no esté:

| Interbloqueo local | Qué evita |
|---|---|
| Nivel recortado al máximo declarado del equipo | Que una orden de 1,0 queme una bomba que solo admite 0,6 |
| Orden caducada rechazada | Que una orden atascada en la red llegue media hora tarde y se ejecute |
| Tiempo máximo de marcha continua | Que un fallo del supervisor deje una válvula abierta indefinidamente |
| Perro guardián del enlace | Que el equipo siga como estaba cuando ya no hay nadie al otro lado |

Los dos últimos son los que de verdad importan: son los únicos que siguen funcionando cuando el
servidor ha dejado de existir. Por eso el agente **no** necesita que nadie le mande pararse.
"""

import json
from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any, Protocol

from biosphere.core.actuators import ACTUATORS, ActuatorType
from biosphere.iot.gateway import SAFE_LEVEL
from biosphere.iot.mqtt import COMMAND_QOS, OFFLINE, ONLINE, Topics
from paho.mqtt import client as mqtt
from paho.mqtt.enums import CallbackAPIVersion

#: Si no llega nada del supervisor en este tiempo, el equipo se pone solo en posición segura.
DEFAULT_WATCHDOG_SECONDS = 120.0


class Hardware(Protocol):
    """Lo mínimo que tiene que saber hacer una placa: poner un equipo a un nivel."""

    def write(self, actuator_id: str, level: float) -> None: ...


@dataclass(slots=True)
class Channel:
    """Un equipo conectado a la placa, con los límites que esa placa impone."""

    actuator_id: str
    actuator: ActuatorType
    maximum: float = 1.0
    #: Marcha continua máxima en segundos. `None` si el equipo puede estar encendido indefinidamente
    #: (un ventilador), un número si no (una electroválvula).
    max_run_seconds: float | None = None
    level: float = 0.0
    running_since: datetime | None = None
    refusals: int = 0

    def __post_init__(self) -> None:
        if not 0 < self.maximum <= 1:
            raise ValueError(f"El máximo de {self.actuator_id} debe estar en (0, 1]: {self.maximum}")
        if self.max_run_seconds is not None and self.max_run_seconds <= 0:
            raise ValueError(f"La marcha máxima de {self.actuator_id} debe ser positiva")

    @property
    def safe_level(self) -> float:
        return SAFE_LEVEL[self.actuator]

    def running_seconds(self, now: datetime) -> float:
        return 0.0 if self.running_since is None else (now - self.running_since).total_seconds()


@dataclass
class DeviceAgent:
    """El programa de la placa. Escucha órdenes, mueve equipos y publica lo que ha hecho."""

    hardware: Hardware
    installation: str
    channels: Mapping[str, Channel]
    watchdog_seconds: float = DEFAULT_WATCHDOG_SECONDS
    topics: Topics = field(init=False)
    last_contact: datetime | None = field(default=None, init=False)
    tripped: str = field(default="", init=False)  # por qué se puso solo en posición segura
    _client: mqtt.Client = field(init=False)

    def __post_init__(self) -> None:
        if not self.channels:
            raise ValueError("Un equipo sin canales no tiene nada que hacer")
        self.topics = Topics(self.installation)
        self._client = mqtt.Client(CallbackAPIVersion.VERSION2, client_id=f"equipo-{self.installation}")
        self._client.on_message = self._on_message
        # El testamento: si la placa se va sin despedirse, el intermediario avisa por ella.
        self._client.will_set(self.topics.availability, OFFLINE, qos=1, retain=True)

    # --- enlace ------------------------------------------------------------------------

    def connect(self, host: str, port: int, *, keepalive: int = 20) -> None:
        self._client.connect(host, port, keepalive)
        self._client.subscribe(f"biosphere/{self.installation}/actuador/+/orden", COMMAND_QOS)
        self._client.loop_start()
        now = datetime.now(UTC)
        self.last_contact = now
        for channel in self.channels.values():
            self._publish_state(channel, now)
        self._client.publish(self.topics.availability, ONLINE, qos=1, retain=True)

    def close(self) -> None:
        """Se despide en condiciones: deja los equipos seguros y dice que se va."""
        self.safe_state("el equipo se ha desconectado", datetime.now(UTC))
        self._client.publish(self.topics.availability, OFFLINE, qos=1, retain=True)
        self._client.loop_stop()
        self._client.disconnect()

    # --- órdenes -----------------------------------------------------------------------

    def _on_message(self, _client: mqtt.Client, _data: Any, message: mqtt.MQTTMessage) -> None:
        now = datetime.now(UTC)
        self.last_contact = now  # cualquier mensaje del supervisor cuenta como señal de vida
        actuator_id = message.topic.split("/")[-2]
        channel = self.channels.get(actuator_id)
        if channel is None:
            return  # no es mío: no es mi problema, y desde luego no muevo nada
        try:
            order = json.loads(message.payload)
            level = float(order["level"])
            expires = datetime.fromisoformat(str(order["expires_at"]))
        except (ValueError, TypeError, KeyError):
            channel.refusals += 1
            return
        if expires <= now:
            # La orden se quedó por el camino. Obedecerla ahora sería actuar con información vieja.
            channel.refusals += 1
            self._publish_state(channel, now, note="orden caducada")
            return
        self.apply(channel, level, now)

    def apply(self, channel: Channel, level: float, now: datetime) -> float:
        """Mueve el equipo hasta donde la placa permite y publica lo que ha quedado."""
        self.tripped = ""
        wanted = min(max(level, 0.0), channel.maximum)  # el máximo lo pone la placa, no la orden
        if wanted != level:
            channel.refusals += 1
        self._drive(channel, wanted, now)
        self._publish_state(channel, now, note="" if wanted == level else f"recortado a {wanted:.2f}")
        return wanted

    def _drive(self, channel: Channel, level: float, now: datetime) -> None:
        if level != channel.level:
            self.hardware.write(channel.actuator_id, level)
            channel.level = level
        if level > 0:
            channel.running_since = channel.running_since or now
        else:
            channel.running_since = None

    # --- seguridad propia de la placa ----------------------------------------------------

    def tick(self, now: datetime) -> str:
        """Lo que la placa hace sola, sin que nadie se lo pida. Se llama a menudo.

        Devuelve el motivo si ha tenido que intervenir, y una cadena vacía si todo está en orden.
        """
        for channel in self.channels.values():
            if channel.max_run_seconds is None or channel.running_since is None:
                continue
            if channel.running_seconds(now) > channel.max_run_seconds:
                reason = (
                    f"{ACTUATORS[channel.actuator].label} lleva "
                    f"{channel.running_seconds(now):.0f} s seguidos y el máximo es "
                    f"{channel.max_run_seconds:.0f} s"
                )
                self.safe_state(reason, now, only=channel.actuator_id)
                return reason
        if self.last_contact is None:
            if not self.tripped:
                self.safe_state("nunca ha habido señal del supervisor", now)
                return self.tripped
            return ""
        silent = (now - self.last_contact).total_seconds()
        if silent > self.watchdog_seconds and not self.tripped:
            reason = f"sin señal del supervisor desde hace {silent:.0f} s"
            self.safe_state(reason, now)
            return reason
        return ""

    def safe_state(self, reason: str, now: datetime, *, only: str | None = None) -> None:
        """Deja los equipos en su posición segura. Nadie tiene que mandarlo."""
        self.tripped = reason
        for channel in self.channels.values():
            if only is not None and channel.actuator_id != only:
                continue
            self._drive(channel, channel.safe_level, now)
            self._publish_state(channel, now, note=reason)

    # --- lo que el equipo cuenta ---------------------------------------------------------

    def _publish_state(self, channel: Channel, now: datetime, *, note: str = "") -> None:
        self._client.publish(
            self.topics.state(channel.actuator_id),
            json.dumps({"level": channel.level, "at": now.isoformat(), "note": note}),
            qos=COMMAND_QOS,
            retain=True,  # el estado sí se retiene: quien arranque sabrá dónde está esto
        )
