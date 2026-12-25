"""Pasarela simulada: implementa el contrato de dispositivo sin ningún equipo detrás.

Vive junto al contrato, en `iot/`, y no depende de ningún modelo: es un equipo de mentira, no una
simulación física. Lo que simula es el **enlace**, que es justo lo que hay que poder romper para
comprobar que el programa se entera.

Sirve para probar el guardián, y todo lo que cuelgue de él, contra algo que se comporta como un
equipo de verdad: confirma tarde, a veces no confirma y se puede desconectar a voluntad.

**Lo que todavía no es.** El motor de la aplicación acciona hoy el invernadero virtual
directamente, sin pasar por aquí. Encaminarlo por esta pasarela es la subfase 5.1, y hasta que eso
ocurra el contrato está probado pero no está en el camino real del programa. Se dice aquí para que
nadie lo deduzca al revés leyendo este archivo.
"""

from collections.abc import Mapping
from datetime import datetime

from biosphere.core.actuators import ActuatorType, DeviceMode
from biosphere.iot.gateway import (
    SAFE_LEVEL,
    Acknowledgement,
    AuthorisedCommand,
    DeviceState,
    GatewayStatus,
)


class SimulatedGateway:
    """Equipo de mentira que cumple el contrato de uno de verdad.

    `confirmation_seconds` es el retardo con el que el equipo responde que ha hecho lo que se le
    pidió: con 0 confirma al instante, que es lo cómodo pero no lo realista.
    """

    def __init__(
        self,
        started: datetime,
        *,
        confirmation_seconds: float = 0.0,
        state: DeviceState = DeviceState.READY,
        confirms_state: bool = True,
    ) -> None:
        self._state = state
        self._since = started
        self._confirms = confirms_state
        self.confirmation_seconds = confirmation_seconds
        self._levels: dict[str, float] = {}
        self._kinds: dict[str, ActuatorType] = {}
        self._sent: dict[str, tuple[float, datetime]] = {}
        self.halted: str = ""

    def status(self, now: datetime) -> GatewayStatus:
        state = DeviceState.STOPPED if self.halted else self._state
        return GatewayStatus(state, DeviceMode.SIMULATED, self._since, "", self._confirms)

    def disconnect(self, now: datetime, state: DeviceState = DeviceState.DISCONNECTED) -> None:
        """Corta el enlace, que es lo que hay que poder provocar para probar que se detecta."""
        self._state, self._since = state, now

    def reconnect(self, now: datetime) -> None:
        self._state, self._since = DeviceState.READY, now

    def apply(self, order: AuthorisedCommand) -> Acknowledgement:
        actuator_id = order.command.actuator_id
        if self._state is not DeviceState.READY:
            return Acknowledgement(
                actuator_id, False, 0.0, order.authorised_at, False, "equipo no disponible"
            )
        self._kinds[actuator_id] = order.command.actuator
        self._sent[actuator_id] = (order.level, order.authorised_at)
        immediate = self._confirms and self.confirmation_seconds <= 0
        if immediate:
            self._levels[actuator_id] = order.level
        return Acknowledgement(actuator_id, True, order.level, order.authorised_at, immediate)

    def settle(self, now: datetime) -> tuple[str, ...]:
        """Confirma lo que ya ha dado tiempo a ejecutar. Devuelve los equipos que confirman ahora."""
        if not self._confirms:
            return ()
        confirmed = []
        for actuator_id, (level, sent) in list(self._sent.items()):
            if (now - sent).total_seconds() >= self.confirmation_seconds:
                self._levels[actuator_id] = level
                del self._sent[actuator_id]
                confirmed.append(actuator_id)
        return tuple(confirmed)

    def levels(self) -> Mapping[str, float]:
        return dict(self._levels)

    def halt(self, reason: str, now: datetime) -> None:
        """Posición segura. Funciona con el enlace caído, igual que debe hacerlo un equipo real."""
        self.halted = reason
        self._sent.clear()
        self._levels = {actuator_id: SAFE_LEVEL[self._kinds[actuator_id]] for actuator_id in self._levels}
        self._since = now

    def resume(self) -> None:
        """Levanta la parada; si el enlace estaba caído, sigue caído."""
        self.halted = ""
