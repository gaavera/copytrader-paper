"""Contrato de pasarela de dispositivo: la última puerta antes del equipo físico.

Se escribe **antes** de que exista hardware, y a propósito. Un contrato inventado el día que llega
la placa se escribe con prisa y con el equipo delante; este se puede probar ahora contra una
pasarela simulada, y cuando llegue el hardware solo habrá que implementarlo.

**La regla que da forma a todo el módulo:** `apply` no acepta una orden, acepta una
`AuthorisedCommand`, y ese tipo solo lo puede construir el guardián de esta pasarela. Quien tenga
una orden en la mano no puede mandarla a un equipo aunque quiera: le falta el tipo. Así «ninguna
orden llega a un dispositivo sin validar» deja de ser una norma que recordar y pasa a ser algo que
el programa no sabe hacer.

**Qué comprueba el guardián, y qué no.** El supervisor de seguridad (`automation/safety.py`) sabe de
proceso: que no se caliente y se enfríe a la vez, que no se riegue de más. El guardián sabe de
dispositivo: que la orden no haya caducado, que el enlace esté vivo, que no se arranque un relé cada
dos segundos, que el equipo confirme lo que ha hecho. Son capas distintas y la segunda no se fía de
la primera: una pasarela que confía en quien la llama es una pasarela que falla el día que alguien
escribe otro programa que la llama.

**El modo hardware sigue bloqueado.** Construir un guardián en modo `hardware` exige las tres cosas
que la especificación del proyecto nombra: confirmación de estado por el dispositivo, parada de
emergencia física y activación explícita de un administrador. Falta una, y no se construye.
"""

from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import datetime
from enum import StrEnum
from typing import Protocol

from biosphere.core.actuators import ACTUATORS, ActuatorType, DeviceMode
from biosphere.core.ports import Command

#: Nivel al que debe quedar cada equipo si se pierde el enlace o se dispara la parada. Apagado,
#: salvo que una instalación concreta declare otra cosa: en un invernadero, dejar las ventanas
#: abiertas sería más seguro, pero eso depende de la instalación y no del contrato.
SAFE_LEVEL: Mapping[ActuatorType, float] = dict.fromkeys(ActuatorType, 0.0)
#: Segundos mínimos entre dos órdenes distintas al mismo equipo, para no castigar relés ni bombas.
DEFAULT_DWELL_SECONDS = 10.0
#: Si el equipo no confirma en este tiempo, el enlace se da por degradado.
DEFAULT_CONFIRMATION_SECONDS = 30.0


class DeviceState(StrEnum):
    DISCONNECTED = "disconnected"  # no hay enlace: no se manda nada
    READY = "ready"
    DEGRADED = "degraded"  # hay enlace pero no confirma: solo se admiten órdenes seguras
    STOPPED = "stopped"  # parada de emergencia: solo la libera una persona


@dataclass(frozen=True, slots=True)
class GatewayStatus:
    state: DeviceState
    mode: DeviceMode
    since: datetime
    detail: str = ""
    #: Si el dispositivo informa de lo que ha hecho. Sin esto no puede haber modo hardware.
    confirms_state: bool = False


class CommandRefused(Exception):
    """La orden no llega al equipo. Lleva el motivo, que es lo que verá el operador."""


class HardwareBlocked(Exception):
    """Falta alguna de las tres condiciones para operar equipo físico."""


@dataclass(frozen=True, slots=True)
class HardwareAuthorisation:
    """Las tres condiciones de la especificación. Ninguna se presupone."""

    state_confirmation: bool = False
    physical_emergency_stop: bool = False
    administrator: str = ""

    @property
    def missing(self) -> tuple[str, ...]:
        return tuple(
            reason
            for present, reason in (
                (self.state_confirmation, "confirmación de estado por el dispositivo"),
                (self.physical_emergency_stop, "parada de emergencia física"),
                (bool(self.administrator), "activación explícita de un administrador"),
            )
            if not present
        )

    @property
    def complete(self) -> bool:
        return not self.missing


class _Token:
    """Llave privada del módulo: sin ella no se puede construir una orden autorizada."""


_KEY = _Token()


@dataclass(frozen=True, slots=True)
class AuthorisedCommand:
    """Una orden que ya pasó por el guardián. Solo el guardián puede crearla."""

    command: Command
    authorised_at: datetime
    level: float  # nivel efectivo, ya ajustado al tipo de equipo
    key: _Token = field(repr=False, compare=False)

    def __post_init__(self) -> None:
        if self.key is not _KEY:
            raise CommandRefused("Una orden autorizada solo la emite el guardián de la pasarela")


@dataclass(frozen=True, slots=True)
class Acknowledgement:
    """Lo que el equipo responde. `confirmed` significa que **el equipo** dice que lo hizo."""

    actuator_id: str
    accepted: bool
    level: float
    at: datetime
    confirmed: bool = False
    detail: str = ""


class DeviceGateway(Protocol):
    """Lo que debe ofrecer cualquier pasarela, simulada o física."""

    def status(self, now: datetime) -> GatewayStatus: ...

    def apply(self, order: AuthorisedCommand) -> Acknowledgement: ...

    def levels(self) -> Mapping[str, float]:
        """Último estado confirmado por el equipo, no el que se le pidió."""
        ...

    def halt(self, reason: str, now: datetime) -> None:
        """Lleva todo a su posición segura. Debe poder ejecutarse siempre."""
        ...

    def resume(self) -> None:
        """Levanta la parada. No mueve nada: los equipos siguen en su posición segura."""
        ...


class GatewayGuard:
    """Guardián de una pasarela: decide qué órdenes pueden salir hacia el equipo."""

    def __init__(
        self,
        gateway: DeviceGateway,
        *,
        mode: DeviceMode = DeviceMode.SIMULATED,
        authorisation: HardwareAuthorisation | None = None,
        dwell_seconds: float = DEFAULT_DWELL_SECONDS,
        confirmation_seconds: float = DEFAULT_CONFIRMATION_SECONDS,
    ) -> None:
        if mode is DeviceMode.HARDWARE:
            granted = authorisation or HardwareAuthorisation()
            if not granted.complete:
                raise HardwareBlocked("Falta " + ", ".join(granted.missing))
        if dwell_seconds < 0 or confirmation_seconds <= 0:
            raise ValueError("Tiempos de guarda imposibles")
        self.gateway = gateway
        self.mode = mode
        self.dwell_seconds = dwell_seconds
        self.confirmation_seconds = confirmation_seconds
        self._applied: dict[str, tuple[float, datetime]] = {}
        self._pending: dict[str, datetime] = {}
        self._stopped: str = ""

    @property
    def stopped(self) -> bool:
        return bool(self._stopped)

    def authorise(self, command: Command, now: datetime) -> AuthorisedCommand:
        """Comprueba la orden contra el estado del enlace. Lanza `CommandRefused` con el motivo."""
        if self._stopped:
            raise CommandRefused(f"Parada de emergencia activa: {self._stopped}")
        if command.expires_at <= now:
            raise CommandRefused("La orden ha caducado y no se ejecuta")
        if command.issued_at > now:
            raise CommandRefused("La orden está fechada en el futuro")

        status = self.gateway.status(now)
        if status.mode is not self.mode:
            raise CommandRefused(f"La pasarela está en modo {status.mode} y el guardián en {self.mode}")
        if status.state is DeviceState.DISCONNECTED:
            raise CommandRefused("Sin enlace con el equipo")
        if status.state is DeviceState.STOPPED:
            raise CommandRefused("El equipo está en parada de emergencia")

        # Los equipos que no modulan solo entienden encendido o apagado: redondear aquí evita que
        # cada pasarela lo interprete a su manera.
        level = command.level if ACTUATORS[command.actuator].modulating else float(command.level >= 0.5)
        if status.state is DeviceState.DEGRADED and level > SAFE_LEVEL[command.actuator]:
            raise CommandRefused("El enlace no confirma estado: solo se admiten órdenes seguras")

        previous = self._applied.get(command.actuator_id)
        if previous is not None and previous[0] != level:
            waited = (now - previous[1]).total_seconds()
            if waited < self.dwell_seconds:
                raise CommandRefused(
                    f"Tiempo mínimo entre órdenes a {command.actuator_id}: "
                    f"{self.dwell_seconds:.0f} s, y han pasado {waited:.0f} s"
                )
        return AuthorisedCommand(command, now, level, _KEY)

    def send(self, command: Command, now: datetime) -> Acknowledgement:
        """Autoriza y entrega. Es la única vía normal de llegar al equipo."""
        order = self.authorise(command, now)
        ack = self.gateway.apply(order)
        if ack.accepted:
            self._applied[ack.actuator_id] = (order.level, now)
            self._pending[ack.actuator_id] = now
            if ack.confirmed:
                del self._pending[ack.actuator_id]
        return ack

    def confirm(self, actuator_id: str) -> None:
        """El equipo ha confirmado su estado: deja de estar pendiente."""
        self._pending.pop(actuator_id, None)

    def overdue(self, now: datetime) -> tuple[str, ...]:
        """Equipos que no han confirmado a tiempo. Quien llama debe llevarlos a posición segura."""
        return tuple(
            actuator_id
            for actuator_id, sent in self._pending.items()
            if (now - sent).total_seconds() > self.confirmation_seconds
        )

    def emergency_stop(self, reason: str, now: datetime) -> None:
        """Para todo. No necesita que el enlace esté sano, y no se puede deshacer sola."""
        if not reason:
            raise ValueError("Una parada de emergencia necesita un motivo")
        self._stopped = reason
        self._pending.clear()
        self.gateway.halt(reason, now)

    def release(self, administrator: str) -> None:
        """Rearme manual. Lo hace una persona, nunca un lazo de control."""
        if not administrator:
            raise ValueError("El rearme exige identificar a quien lo hace")
        self.gateway.resume()
        self._stopped = ""
        self._applied.clear()
