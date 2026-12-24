"""Supervisor de seguridad: última palabra sobre cualquier orden, venga de quien venga."""

from collections.abc import Mapping
from dataclasses import dataclass

from biosphere.automation.controller import Outside, Values
from biosphere.automation.settings import Setpoints
from biosphere.core.actuators import ACTUATORS
from biosphere.core.actuators import ActuatorType as A
from biosphere.core.variables import Variable as V

MAX_DAILY_IRRIGATION = 14.0  # L/m²
#: Segundos mínimos entre arranque y parada, para no dañar el equipo.
MIN_DWELL: dict[A, float] = {A.COOLING: 180, A.LIGHTING: 600}


@dataclass(frozen=True, slots=True)
class SafetyContext:
    values: Values
    outside: Outside
    setpoints: Setpoints
    current: Mapping[A, float]
    seconds_in_state: Mapping[A, float]
    irrigated_today: float  # L/m²
    disabled: frozenset[A] = frozenset()


@dataclass(frozen=True, slots=True)
class Verdict:
    level: float
    notes: tuple[str, ...]  # límites que modificaron la orden


def supervise(desired: Mapping[A, float], ctx: SafetyContext) -> dict[A, Verdict]:
    levels = {kind: max(0.0, min(1.0, desired.get(kind, 0.0))) for kind in A}
    notes: dict[A, list[str]] = {kind: [] for kind in A}
    v, sp = ctx.values, ctx.setpoints

    def cap(kind: A, maximum: float, why: str) -> None:
        if levels[kind] > maximum:
            levels[kind] = maximum
            notes[kind].append(why)

    for kind in A:
        if not ACTUATORS[kind].modulating:
            levels[kind] = float(levels[kind] >= 0.5)
        dwell = MIN_DWELL.get(kind, 0.0)
        switching = (levels[kind] > 0) != (ctx.current[kind] > 0)
        if switching and ctx.seconds_in_state[kind] < dwell:
            levels[kind] = ctx.current[kind]
            notes[kind].append(f"Tiempo mínimo entre arranques: {dwell / 60:.0f} min")

    # Temperatura
    t = v[V.AIR_TEMPERATURE]
    if t is None:
        cap(A.HEATING, 0, "Sin lectura fiable de temperatura")
        cap(A.COOLING, 0, "Sin lectura fiable de temperatura")
        if levels[A.WINDOW] < 0.2:
            levels[A.WINDOW] = 0.2
            notes[A.WINDOW].append("Ventilación mínima: temperatura desconocida")
    else:
        if t >= 35:
            cap(A.HEATING, 0, "Temperatura interior de 35 °C o más")
        if t <= 8:
            cap(A.COOLING, 0, "Temperatura interior de 8 °C o menos")
    if levels[A.HEATING] > 0:
        cap(A.COOLING, 0, "Incompatible con la calefacción encendida")
        cap(A.WINDOW, 0.3, "Apertura limitada al 30 % con calefacción")

    # Viento
    if ctx.outside.wind > 15:
        cap(A.WINDOW, 0.1, "Viento superior a 15 m/s")
    elif ctx.outside.wind > 10:
        cap(A.WINDOW, 0.5, "Viento superior a 10 m/s")

    # Agua
    tank, moisture = v[V.TANK_LEVEL], v[V.SUBSTRATE_MOISTURE]
    for kind in (A.IRRIGATION, A.COOLING):
        if tank is None or tank < 10:
            cap(kind, 0, "Depósito por debajo del 10 % o sin lectura")
    if moisture is None:
        cap(A.IRRIGATION, 0, "Sin lectura fiable de humedad del sustrato")
    elif moisture > sp.moisture_stop + 8:
        cap(A.IRRIGATION, 0, "Sustrato saturado")
    if ctx.irrigated_today >= MAX_DAILY_IRRIGATION:
        cap(A.IRRIGATION, 0, f"Máximo diario de {MAX_DAILY_IRRIGATION:.0f} L/m² alcanzado")

    # Dosificación
    ec, ph = v[V.EC], v[V.PH]
    if levels[A.IRRIGATION] == 0:
        cap(A.NUTRIENT_DOSING, 0, "Solo se dosifica mientras se riega")
    if ec is None or ec > 1.25 * sp.ec[1]:
        cap(A.NUTRIENT_DOSING, 0, "EC demasiado alta o sin lectura fiable")
    if ph is None or ph < sp.ph[0]:
        cap(A.PH_DOSING, 0, "pH por debajo del rango o sin lectura fiable")
    if levels[A.NUTRIENT_DOSING] > 0:
        cap(A.PH_DOSING, 0, "Ácido y nutrientes no se dosifican a la vez")

    for kind in ctx.disabled:
        cap(kind, 0, "Equipo desactivado")
    return {kind: Verdict(levels[kind], tuple(notes[kind])) for kind in A}
