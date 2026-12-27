"""Supervisor de seguridad: última palabra sobre cualquier orden, venga de quien venga."""

from collections.abc import Mapping
from dataclasses import dataclass, field

from biosphere.automation.controller import Outside, Values
from biosphere.automation.settings import Setpoints
from biosphere.core.actuators import ACTUATORS
from biosphere.core.actuators import ActuatorType as A
from biosphere.core.variables import Variable as V

MAX_DAILY_IRRIGATION = 14.0  # L/m²
#: Segundos mínimos entre arranque y parada, para no dañar el equipo.
MIN_DWELL: dict[A, float] = {A.COOLING: 180, A.LIGHTING: 600}
#: Tope diario de dosificación, en segundos de bomba. **No es un número nuevo**: es el tiempo que
#: tarda el riego en gastar su propio tope diario al caudal nominal de goteo, 14 L/m² a 6 L/m²h, o
#: sea 2 h 20 min. Como el ácido y los nutrientes solo se dosifican mientras se riega, ese es el
#: tiempo máximo que el sistema puede estar dosificando en un día si todo funciona.
#:
#: Se cuenta en tiempo de bomba y no en litros a propósito: la ficha de los dosificadores declara su
#: potencia eléctrica, no su caudal, y poner un caudal aquí sería inventárselo.
MAX_DAILY_DOSING = 8400.0  # s
#: Temperatura a la que se fuerza una apertura mínima aunque nadie la haya pedido. Por encima de 40
#: °C un cultivo se pierde en horas, y el supervisor ya fuerza ventilación cuando no sabe la
#: temperatura: negarse a hacerlo cuando sí la sabe y es extrema era la incoherencia, no lo otro.
CRITICAL_TEMPERATURE = 40.0  # °C
#: Apertura que se fuerza en ese caso. Los límites de viento se aplican después y la recortan: una
#: racha fuerte con la ventana abierta rompe la estructura, y eso también es una pérdida.
CRITICAL_VENT = 0.3


@dataclass(frozen=True, slots=True)
class SafetyContext:
    values: Values
    outside: Outside
    setpoints: Setpoints
    current: Mapping[A, float]
    seconds_in_state: Mapping[A, float]
    irrigated_today: float  # L/m²
    #: Segundos que cada bomba de dosificación lleva funcionando hoy. Lo que no aparezca cuenta como
    #: cero: un contador que falta no debe bloquear el riego, pero tampoco autoriza a dosificar sin
    #: cuenta, porque el tope se comprueba igual sobre el valor que haya.
    dosed_today: Mapping[A, float] = field(default_factory=dict)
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
        if t >= CRITICAL_TEMPERATURE and levels[A.WINDOW] < CRITICAL_VENT:
            levels[A.WINDOW] = CRITICAL_VENT
            notes[A.WINDOW].append(f"Ventilación forzada: {CRITICAL_TEMPERATURE:.0f} °C o más")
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
    # Las dos bombas quedan atadas al riego. El ácido antes no lo estaba, y sin circulación se
    # dosifica a ciegas: lo que mide el sensor no es lo que hay donde cae el ácido.
    if levels[A.IRRIGATION] == 0:
        for kind in (A.NUTRIENT_DOSING, A.PH_DOSING):
            cap(kind, 0, "Solo se dosifica mientras se riega")
    if ec is None or ec > 1.25 * sp.ec[1]:
        cap(A.NUTRIENT_DOSING, 0, "EC demasiado alta o sin lectura fiable")
    if ph is None or ph < sp.ph[0]:
        cap(A.PH_DOSING, 0, "pH por debajo del rango o sin lectura fiable")
    if levels[A.NUTRIENT_DOSING] > 0:
        cap(A.PH_DOSING, 0, "Ácido y nutrientes no se dosifican a la vez")
    # Y las dos llevan tope diario, como el riego. Sin él, un sensor averiado en un valor alto pero
    # creíble —un pH de 8,5 en agua dura no llama la atención— deja la bomba de ácido trabajando sin
    # fin, y el supervisor no tiene forma de enterarse mirando solo la lectura.
    for kind in (A.NUTRIENT_DOSING, A.PH_DOSING):
        if ctx.dosed_today.get(kind, 0.0) >= MAX_DAILY_DOSING:
            cap(kind, 0, f"Máximo diario de dosificación: {MAX_DAILY_DOSING / 60:.0f} min de bomba")

    for kind in ctx.disabled:
        cap(kind, 0, "Equipo desactivado")
    return {kind: Verdict(levels[kind], tuple(notes[kind])) for kind in A}
