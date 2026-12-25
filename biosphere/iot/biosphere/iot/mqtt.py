"""Pasarela MQTT: el mismo contrato de dispositivo, hablando con equipos reales por la red.

No es un camino nuevo. Es otra implementación de `DeviceGateway`, así que todo lo que el guardián
comprueba se sigue comprobando igual. Lo que cambia es que al otro lado hay un equipo que puede
estar apagado, en otra red o contestando tarde.

**Temas.** Cuatro por instalación, y ninguno más:

    biosphere/<instalación>/actuador/<id>/orden     el programa manda aquí
    biosphere/<instalación>/actuador/<id>/estado    el equipo dice qué ha hecho (retenido)
    biosphere/<instalación>/estado                  el equipo dice si está vivo (retenido, con testamento)
    biosphere/<instalación>/supervisor              el programa dice que sigue vivo (latido)

**Tres decisiones que no son de estilo.**

1. **Las órdenes se publican con QoS 1 y sin retener.** Una orden retenida se volvería a entregar
   al reconectar el equipo, que ejecutaría una orden vieja creyéndola nueva: es la forma clásica de
   que un riego se dispare a las tres de la mañana. El estado sí se retiene, porque un programa que
   arranca necesita saber en qué posición está cada equipo antes de tocar nada.
2. **QoS 1 significa que una orden puede llegar dos veces.** El equipo debe ser idempotente, y por
   eso la orden lleva su identificador: repetir «ponte al 60 %» no hace daño, pero el equipo tiene
   que poder distinguir una repetición de una orden nueva.
3. **La muerte del enlace la anuncia el intermediario, no la adivina el programa.** El equipo deja
   un testamento (*last will*) en su tema de estado: si deja de responder, el intermediario publica
   «desconectado» por él. Sin eso, un equipo apagado parecería simplemente callado.

**Lo que esta pasarela no puede hacer.** `halt` publica la posición segura, pero si el enlace está
caído no hay forma de que el mensaje llegue: lo dice y lo registra en lugar de fingir que paró algo.
Una parada de emergencia de verdad es un cable, no un mensaje, y por eso el modo hardware exige una
parada física antes de dejarse construir.
"""

import json
import threading
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any

from biosphere.core.actuators import ActuatorType, DeviceMode
from biosphere.iot.gateway import (
    SAFE_LEVEL,
    Acknowledgement,
    AuthorisedCommand,
    DeviceState,
    GatewayStatus,
)
from paho.mqtt import client as mqtt
from paho.mqtt.enums import CallbackAPIVersion

ROOT = "biosphere"
ONLINE, OFFLINE = "conectado", "desconectado"
#: Calidad de servicio de las órdenes: al menos una vez. Nunca 0, que es «y si llega, llega».
COMMAND_QOS = 1


class LinkError(RuntimeError):
    """No hay enlace con el intermediario. No se disfraza de otra cosa."""


@dataclass(frozen=True, slots=True)
class Topics:
    """Los temas de una instalación. En un solo sitio, para que no se escriban a mano dos veces."""

    installation: str

    def __post_init__(self) -> None:
        if not self.installation or any(c in self.installation for c in "/+#"):
            raise ValueError(f"Nombre de instalación no válido para MQTT: {self.installation!r}")

    def command(self, actuator_id: str) -> str:
        return f"{ROOT}/{self.installation}/actuador/{actuator_id}/orden"

    def state(self, actuator_id: str) -> str:
        return f"{ROOT}/{self.installation}/actuador/{actuator_id}/estado"

    @property
    def availability(self) -> str:
        return f"{ROOT}/{self.installation}/estado"

    @property
    def heartbeat(self) -> str:
        return f"{ROOT}/{self.installation}/supervisor"

    @property
    def all_commands(self) -> str:
        return f"{ROOT}/{self.installation}/actuador/+/orden"

    @property
    def all_states(self) -> str:
        return f"{ROOT}/{self.installation}/actuador/+/estado"


def _actuator_of(topic: str) -> str:
    return topic.split("/")[-2]


class MqttGateway:
    """Pasarela sobre un intermediario MQTT. Cumple el contrato de `DeviceGateway`."""

    def __init__(
        self,
        host: str,
        port: int,
        installation: str,
        *,
        client_id: str = "biosphere-motor",
        keepalive: int = 20,
        mode: DeviceMode = DeviceMode.HARDWARE,
    ) -> None:
        self.topics = Topics(installation)
        # Por omisión, hardware: una pasarela que habla por la red no puede saber si al otro lado
        # hay un equipo de verdad, así que supone que sí. Declarar `simulated` es un acto
        # consciente de quien monta un banco de pruebas, no un descuido.
        self.mode = mode
        self.host, self.port, self.keepalive = host, port, keepalive
        self._client = mqtt.Client(CallbackAPIVersion.VERSION2, client_id=client_id)
        self._client.on_message = self._on_message
        self._client.on_connect = self._on_connect
        self._lock = threading.Lock()
        self._levels: dict[str, float] = {}
        self._kinds: dict[str, ActuatorType] = {}
        self._device_online = False
        self._since = datetime.now(UTC)
        self._discarded = 0  # mensajes que no se entendieron: se cuentan, no se ignoran en silencio
        self.halted = ""

    # --- enlace ------------------------------------------------------------------------

    def connect(self, *, timeout: float = 5.0) -> None:
        """Conecta y se suscribe. Si no hay intermediario, falla aquí y no más tarde."""
        try:
            self._client.connect(self.host, self.port, self.keepalive)
        except OSError as error:
            raise LinkError(f"Sin intermediario MQTT en {self.host}:{self.port}: {error}") from error
        self._client.loop_start()
        self._since = datetime.now(UTC)
        deadline = datetime.now(UTC).timestamp() + timeout
        while not self._client.is_connected() and datetime.now(UTC).timestamp() < deadline:
            threading.Event().wait(0.01)
        if not self._client.is_connected():
            self._client.loop_stop()
            raise LinkError(f"El intermediario {self.host}:{self.port} no completó la conexión")

    def _on_connect(self, client: mqtt.Client, *_: Any) -> None:
        """Se suscribe en cada conexión, no solo en la primera: el intermediario olvida las sesiones."""
        client.subscribe([(self.topics.all_states, COMMAND_QOS), (self.topics.availability, 1)])

    def heartbeat(self) -> None:
        """Dice al equipo que el control sigue vivo.

        Lo llama el **lazo de control** en cada vuelta, nunca un hilo aparte: un hilo seguiría
        latiendo con el control colgado, que es justo el caso que el perro guardián debe detectar.
        """
        self._client.publish(self.topics.heartbeat, b"", qos=0, retain=False)

    def close(self) -> None:
        self._client.loop_stop()
        self._client.disconnect()

    def _on_message(self, _client: mqtt.Client, _data: Any, message: mqtt.MQTTMessage) -> None:
        """Todo lo que llega del equipo pasa por aquí, y nada de lo que llega se cree sin mirar."""
        payload = message.payload.decode("utf-8", "replace")
        with self._lock:
            if message.topic == self.topics.availability:
                self._device_online = payload.strip() == ONLINE
                self._since = datetime.now(UTC)
                return
            try:
                level = float(json.loads(payload)["level"])
            except (ValueError, TypeError, KeyError):
                self._discarded += 1
                return
            if not 0 <= level <= 1:
                self._discarded += 1  # un nivel imposible no es un estado, es un error del equipo
                return
            self._levels[_actuator_of(message.topic)] = level

    @property
    def discarded(self) -> int:
        """Mensajes descartados por no entenderse. Un número que sube es un equipo que falla."""
        with self._lock:
            return self._discarded

    # --- contrato ----------------------------------------------------------------------

    def status(self, now: datetime) -> GatewayStatus:
        with self._lock:
            online, since = self._device_online, self._since
        if self.halted:
            return GatewayStatus(DeviceState.STOPPED, self.mode, since, self.halted, True)
        if not self._client.is_connected():
            return GatewayStatus(
                DeviceState.DISCONNECTED, self.mode, since, "sin enlace con el intermediario", True
            )
        if not online:
            # Hay intermediario pero el equipo no está: se sabe por su testamento, no por silencio.
            return GatewayStatus(DeviceState.DEGRADED, self.mode, since, "el equipo no está conectado", True)
        return GatewayStatus(DeviceState.READY, self.mode, since, "", True)

    def apply(self, order: AuthorisedCommand) -> Acknowledgement:
        """Publica la orden. Aceptada no es ejecutada: eso lo dirá el equipo en su tema de estado."""
        actuator_id = order.command.actuator_id
        if not self._client.is_connected():
            # Publicar sin enlace dejaría la orden en cola y saldría al reconectar, ya vieja.
            return Acknowledgement(
                actuator_id, False, order.level, order.authorised_at, False, "sin enlace con el intermediario"
            )
        with self._lock:
            self._kinds[actuator_id] = order.command.actuator
        payload = json.dumps(
            {
                "level": order.level,
                "order": f"{actuator_id}@{order.command.issued_at.isoformat()}",
                "reason": order.command.reason,
                "expires_at": order.command.expires_at.isoformat(),
            }
        )
        info = self._client.publish(self.topics.command(actuator_id), payload, qos=COMMAND_QOS, retain=False)
        accepted = info.rc == mqtt.MQTT_ERR_SUCCESS
        detail = "" if accepted else f"el intermediario rechazó la publicación (código {info.rc})"
        # `confirmed` es siempre falso: la confirmación llega después, por el tema de estado.
        return Acknowledgement(actuator_id, accepted, order.level, order.authorised_at, False, detail)

    def levels(self) -> Mapping[str, float]:
        with self._lock:
            return dict(self._levels)

    def halt(self, reason: str, now: datetime) -> None:
        """Publica la posición segura de todo lo conocido. Si no hay enlace, lo dice.

        «Conocido» incluye los equipos cuyo estado retenido se ha leído, aunque este proceso no les
        haya mandado nunca nada: un supervisor recién reiniciado también tiene que poder parar.
        """
        self.halted = reason
        with self._lock:
            safe = dict.fromkeys(self._levels, 0.0)
            safe |= {actuator_id: SAFE_LEVEL[kind] for actuator_id, kind in self._kinds.items()}
        if not self._client.is_connected():
            raise LinkError(
                f"Parada solicitada sin enlace ({reason}): los equipos no la han recibido. "
                "La parada de emergencia física es la que garantiza el corte."
            )
        for actuator_id, level in safe.items():
            self._client.publish(
                self.topics.command(actuator_id),
                json.dumps({"level": level, "order": f"halt@{now.isoformat()}", "reason": reason}),
                qos=COMMAND_QOS,
                retain=False,
            )

    def resume(self) -> None:
        self.halted = ""
