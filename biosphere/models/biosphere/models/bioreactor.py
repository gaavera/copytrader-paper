"""Biorreactor de cultivo sumergido: discontinuo, semicontinuo y continuo.

Segundo sistema del motor genérico, y la prueba de que el motor sirve para algo más que el
invernadero: aquí no se escribe ni integrador ni cinética, solo los balances.

**Un reactor, tres modos.** No hay tres modelos: hay un balance con un caudal de entrada F_in y uno
de salida F_out.

    Discontinuo (batch):      F_in = F_out = 0,   volumen constante
    Semicontinuo (fed-batch): F_in > 0, F_out = 0, el volumen crece
    Continuo (quimiostato):   F_in = F_out,        volumen constante

Como el volumen cambia, los balances se escriben por **cantidad total** y no por concentración: de
otro modo haría falta añadir a mano el término de dilución, que es la fuente clásica de error.

Estado: X biomasa (g), S sustrato (g), P producto (g), O oxígeno disuelto (mg), V volumen (L).
Todas las velocidades, en 1/h.
"""

from collections.abc import Mapping
from dataclasses import dataclass
from typing import NamedTuple, Self

import numpy as np
from biosphere.models.dynamics import StateSpec, check_domain, integrate
from biosphere.models.kinetics import (
    andrews,
    cardinal_temperature,
    luedeking_piret,
    monod,
    oxygen_saturation,
    oxygen_transfer,
    product_inhibition,
    substrate_uptake,
)
from biosphere.models.numerics import Times, Trajectory, solve
from biosphere.models.registry import SystemCard, register
from biosphere.models.twin import InputSpec, ObservableSpec

MODEL_VERSION = "biorreactor-1.0"
#: Tope absoluto del paso (h). El real lo manda el oxígeno: ver `max_step_hours`.
MAX_STEP_HOURS = 0.02
OXYGEN_MG_PER_G_BIOMASS = 1000.0  # mg de O2 por g de biomasa formada, con el rendimiento Yxo
#: mg de O2 por g de sustrato oxidado del todo a CO2 y agua. Para glucosa, C6H12O6 + 6 O2: 192 g de
#: O2 por 180 g de glucosa. El sustrato de mantenimiento se quema entero, no se convierte en nada.
OXYGEN_MG_PER_G_SUBSTRATE = 1067.0


@dataclass(frozen=True, slots=True)
class Organism:
    """Parámetros cinéticos. Dispersos entre publicaciones: hay que citar el origen de cada uno."""

    mu_max: float = 0.4  # 1/h
    ks: float = 0.5  # g/L
    ki: float | None = None  # g/L, inhibición por exceso de sustrato (None: sin inhibición)
    biomass_yield: float = 0.45  # g biomasa / g sustrato
    oxygen_yield: float = 0.8  # g biomasa / g O2
    maintenance: float = 0.02  # g sustrato / g biomasa·h
    alpha: float = 2.2  # g producto / g biomasa
    beta: float = 0.05  # g producto / g biomasa·h
    product_max: float | None = 90.0  # g/L a los que el crecimiento se detiene
    cardinal: tuple[float, float, float] = (8.0, 32.0, 42.0)  # °C: mínima, óptima, máxima
    critical_oxygen: float = 0.2  # mg/L: constante de semisaturación del oxígeno


@dataclass(frozen=True, slots=True)
class Vessel:
    volume_max: float = 10.0  # L
    kla: float = 180.0  # 1/h
    temperature: float = 30.0  # °C, supuesta controlada


class State(NamedTuple):
    biomass: float  # g
    substrate: float  # g
    product: float  # g
    oxygen: float  # mg
    volume: float  # L


class Inputs(NamedTuple):
    feed_rate: float = 0.0  # L/h de alimentación
    feed_substrate: float = 0.0  # g/L en la alimentación
    harvest_rate: float = 0.0  # L/h retirados

    @classmethod
    def batch(cls) -> Self:
        return cls()

    @classmethod
    def chemostat(cls, dilution: float, feed_substrate: float, volume: float) -> Self:
        """Entrada y salida iguales: el volumen no cambia y D = F/V es la tasa de dilución."""
        flow = dilution * volume
        return cls(feed_rate=flow, feed_substrate=feed_substrate, harvest_rate=flow)


class Fluxes(NamedTuple):
    mu: float  # 1/h efectiva
    mu_substrate: float  # 1/h que permitiría el sustrato, sin otros frenos
    substrate_uptake: float  # g/h
    product_rate: float  # g/h
    oxygen_uptake: float  # mg/h
    oxygen_transfer: float  # mg/h
    oxygen_limited: bool


STATES = (
    StateSpec("biomass", "g", "Biomasa seca en el reactor", 0.0, None),
    StateSpec("substrate", "g", "Sustrato sin consumir", 0.0, None),
    StateSpec("product", "g", "Producto acumulado", 0.0, None),
    StateSpec("oxygen", "mg", "Oxígeno disuelto", 0.0, None),
    StateSpec("volume", "L", "Volumen de cultivo", 0.0, None),
)


def concentrations(x: State) -> tuple[float, float, float, float]:
    """Biomasa, sustrato, producto (g/L) y oxígeno (mg/L). Con el reactor vacío, todo es cero."""
    if x.volume <= 0:
        return 0.0, 0.0, 0.0, 0.0
    return x.biomass / x.volume, x.substrate / x.volume, x.product / x.volume, x.oxygen / x.volume


def growth_rate(x: State, organism: Organism, vessel: Vessel) -> tuple[float, float, bool]:
    """Velocidad específica efectiva, la que permitiría el sustrato, y si el oxígeno limita.

    Los frenos se multiplican: el crecimiento lo marca el factor más restrictivo (ley del mínimo
    en versión continua).
    """
    _, s, p, o = concentrations(x)
    base = (
        andrews(s, organism.mu_max, organism.ks, organism.ki)
        if organism.ki is not None
        else monod(s, organism.mu_max, organism.ks)
    )
    by_substrate = base * cardinal_temperature(vessel.temperature, *organism.cardinal)
    if organism.product_max is not None:
        by_substrate *= product_inhibition(p, organism.product_max)
    oxygen_factor = monod(o, 1.0, organism.critical_oxygen)
    # Se considera limitado por oxígeno cuando este recorta el crecimiento más de un 10 %, que con
    # Ks = 0,2 mg/L ocurre por debajo de 1,8 mg/L: el umbral habitual para no frenar un cultivo.
    return by_substrate * oxygen_factor, by_substrate, oxygen_factor < 0.9


def _derivatives(x: State, u: Inputs, organism: Organism, vessel: Vessel) -> tuple[list[float], Fluxes]:
    biomass, substrate, _, oxygen, volume = (max(0.0, value) for value in x)
    mu, mu_substrate, limited = growth_rate(x, organism, vessel)
    growth = mu * biomass
    # El mantenimiento también se detiene al agotarse el sustrato: sin este factor, el balance
    # seguiría consumiendo un sustrato que ya no existe y S se volvería negativo.
    _, s_now, _, _ = concentrations(x)
    maintenance = organism.maintenance * monod(s_now, 1.0, organism.ks)
    uptake = substrate_uptake(mu, organism.biomass_yield, maintenance) * biomass
    product = luedeking_piret(mu, organism.alpha, organism.beta) * biomass
    # El mantenimiento oxida sustrato sin formar biomasa, y ese oxígeno también se consume: con un
    # cultivo denso es una parte apreciable de la demanda, y omitirlo hacía creer que un reactor
    # aireaba de sobra cuando no era así.
    respiration = (
        growth / organism.oxygen_yield * OXYGEN_MG_PER_G_BIOMASS
        + maintenance * biomass * OXYGEN_MG_PER_G_SUBSTRATE
    )

    # El reactor no se desborda ni se vacía por debajo de cero: el caudal se recorta, no se ignora.
    feed = u.feed_rate if volume < vessel.volume_max else 0.0
    harvest = u.harvest_rate if volume > 0 else 0.0
    _, _, _, dissolved = concentrations(x)
    transfer = oxygen_transfer(vessel.kla, oxygen_saturation(vessel.temperature), dissolved) * volume
    density = (value / volume if volume > 0 else 0.0 for value in (biomass, substrate, x.product, oxygen))
    cx, cs, cp, co = density
    return [
        growth - harvest * cx,
        feed * u.feed_substrate - uptake - harvest * cs,
        product - harvest * cp,
        transfer - respiration - harvest * co,
        feed - harvest,
    ], Fluxes(mu, mu_substrate, uptake, product, respiration, transfer, limited)


#: Fracción de la constante de tiempo del oxígeno (1/kLa) que puede durar un paso de RK4.
#: Estable no es exacto. Con 2,0 el método era estable y daba 12,7 mg/L de oxígeno disuelto, por
#: encima de la saturación física, en vez de los 0,31 reales. Con 0,25 seguía desviándose un 15,8 %
#: en un reactor poco aireado (kLa = 20 1/h), donde el consumo se come casi todo lo que entra y el
#: oxígeno vive en un cuasi-estacionario muy rígido. Con 0,125 el error cae por debajo del 0,1 % en
#: los tres reactores de prueba, y ese es el valor comprobado contra el integrador de paso variable.
STEP_FRACTION = 0.125


def max_step_hours(vessel: Vessel) -> float:
    """Paso máximo admisible: el oxígeno responde con constante de tiempo 1/kLa, y manda él.

    Con kLa = 180 1/h esa constante son 20 s, y el paso queda en 2,5 s. Por eso un reactor bien
    aireado obliga a pasos más cortos que uno pobre, que es contraintuitivo: lo que manda no es la
    biología, que va en horas, sino la física del gas, que va en segundos.

    Cuidado con la lectura fácil de esa frase: el reactor **pobre** no es el caso cómodo. Su paso es
    más largo, pero su oxígeno está en un cuasi-estacionario más rígido, y es ahí donde el paso fijo
    pierde exactitud primero. El límite lo fija la exactitud, no la estabilidad.

    Para fermentaciones largas sale mucho más barato `simulate`, de paso variable; este límite es
    para el paso fijo, que es el que necesita un gemelo que avanza al ritmo del reloj.
    """
    return min(MAX_STEP_HOURS, STEP_FRACTION / vessel.kla)


#: Margen de redondeo del integrador: por debajo, un valor negativo es ruido numérico y se admite.
DOMAIN_TOLERANCE = 1e-6


def step(x: State, u: Inputs, organism: Organism, vessel: Vessel, dt_hours: float) -> tuple[State, Fluxes]:
    """Un paso de integración con entradas constantes. `dt_hours` en horas, como la cinética.

    Comprueba que el resultado sigue siendo físicamente posible. Un paso estable puede ser
    inexacto, y la forma en que eso se manifiesta aquí es un oxígeno disuelto negativo: con el
    reactor pidiendo más oxígeno del que entra, el paso fijo se queda corto mucho antes de volverse
    inestable. Más vale un error que un número imposible con apariencia de resultado.
    """
    state, fluxes = integrate(
        x, lambda y: _derivatives(y, u, organism, vessel), dt_hours, max_step_hours(vessel)
    )
    reasons = check_domain(STATES, [v if abs(v) > DOMAIN_TOLERANCE else 0.0 for v in state])
    if reasons:
        raise ValueError(
            f"Paso de {dt_hours * 3600:.3g} s demasiado largo para este reactor: {'; '.join(reasons)}. "
            "Para horizontes largos, usa simulate(), que adapta el paso."
        )
    return state, fluxes


def simulate(
    x: State, u: Inputs, organism: Organism, vessel: Vessel, hours: Times
) -> tuple[Trajectory, State]:
    """Fermentación completa con paso variable, para estudios fuera de línea.

    El sistema es rígido (oxígeno en segundos, biomasa en horas): con paso fijo habría que dar
    pasos de segundos durante días. Devuelve la trayectoria y el estado final.
    """
    trajectory = solve(
        lambda _, y: _derivatives(State(*np.maximum(y, 0.0)), u, organism, vessel)[0], x, hours
    )
    return trajectory, State(*trajectory.states[-1])


def initial_state(
    vessel: Vessel, *, volume: float, biomass: float, substrate: float, product: float = 0.0
) -> State:
    """Inóculo y medio, dados en concentración (g/L). El oxígeno arranca saturado."""
    if not 0 < volume <= vessel.volume_max:
        raise ValueError(f"Volumen inicial fuera del reactor: {volume} L")
    return State(
        biomass=biomass * volume,
        substrate=substrate * volume,
        product=product * volume,
        oxygen=oxygen_saturation(vessel.temperature) * volume,
        volume=volume,
    )


def critical_dilution(organism: Organism, feed_substrate: float, vessel: Vessel) -> float:
    """Dilución por encima de la cual el cultivo se lava: se va más deprisa de lo que crece.

    Vale para la cinética de Monod sin inhibición ni limitación por oxígeno; con inhibición por
    sustrato el valor real es menor.
    """
    temperature = cardinal_temperature(vessel.temperature, *organism.cardinal)
    return monod(feed_substrate, organism.mu_max, organism.ks) * temperature


def steady_substrate(organism: Organism, dilution: float, vessel: Vessel) -> float:
    """Sustrato en el quimiostato en estado estacionario: S* = Ks·D/(μmax − D), con μ = D."""
    mu_max = organism.mu_max * cardinal_temperature(vessel.temperature, *organism.cardinal)
    if not 0 < dilution < mu_max:
        raise ValueError(f"Fuera del intervalo de operación estable: D = {dilution}, μmax = {mu_max}")
    return organism.ks * dilution / (mu_max - dilution)


SYSTEM = register(
    SystemCard(
        slug="biorreactor",
        title="Biorreactor de cultivo sumergido",
        version=MODEL_VERSION,
        summary=(
            "Un cultivo microbiano en medio líquido: biomasa, sustrato, producto y oxígeno disuelto, "
            "en modo discontinuo, semicontinuo o continuo."
        ),
        states=STATES,
        max_step_seconds=MAX_STEP_HOURS * 3600,
        parameters=(
            "Cinética de demostración, del orden de un cultivo aerobio sobre glucosa. Sin calibrar "
            "contra ninguna cepa concreta: los valores publicados de μmax y Ks son muy dispersos."
        ),
        limitations=(
            "Líquido perfectamente mezclado: sin gradientes de oxígeno ni de sustrato.",
            "Temperatura y pH se suponen controlados; no se modela su lazo de control.",
            "Un solo sustrato limitante y una sola población.",
            "Sin muerte celular ni lisis: la biomasa no decae al agotarse el sustrato.",
            "El oxígeno de mantenimiento supone la oxidación completa de glucosa; con otro sustrato "
            "el factor cambia.",
            "Parámetros de demostración, sin calibrar con datos de fermentación reales.",
        ),
        discipline="Ingeniería de bioprocesos",
    )
)


OBSERVABLES = (
    ObservableSpec("biomass", "g/L", "Concentración de biomasa seca"),
    ObservableSpec("substrate", "g/L", "Sustrato limitante disuelto"),
    ObservableSpec("product", "g/L", "Producto acumulado"),
    ObservableSpec("oxygen", "mg/L", "Oxígeno disuelto"),
    ObservableSpec("volume", "L", "Volumen de cultivo"),
)
INPUTS = (
    InputSpec("feed_rate", "L/h", 0.0, 5.0, "Caudal de alimentación"),
    InputSpec("feed_substrate", "g/L", 0.0, 600.0, "Sustrato en la alimentación"),
    InputSpec("harvest_rate", "L/h", 0.0, 5.0, "Caudal de salida"),
)


@dataclass(frozen=True, slots=True)
class Driver:
    """El biorreactor visto como gemelo: entradas en caudales, salidas en concentraciones."""

    organism: Organism = Organism()
    vessel: Vessel = Vessel()
    start_volume: float = 5.0
    start_biomass: float = 0.1
    start_substrate: float = 20.0

    @property
    def card(self) -> SystemCard:
        return SYSTEM

    @property
    def observables(self) -> tuple[ObservableSpec, ...]:
        return OBSERVABLES

    @property
    def inputs(self) -> tuple[InputSpec, ...]:
        return INPUTS

    def initial(self) -> tuple[float, ...]:
        return tuple(
            initial_state(
                self.vessel,
                volume=self.start_volume,
                biomass=self.start_biomass,
                substrate=self.start_substrate,
            )
        )

    def advance(
        self, state: tuple[float, ...], inputs: Mapping[str, float], dt_seconds: float
    ) -> tuple[float, ...]:
        """Integra el intervalo con paso variable: el oxígeno es rígido y el paso fijo sale caro."""
        u = Inputs(
            feed_rate=inputs.get("feed_rate", 0.0),
            feed_substrate=inputs.get("feed_substrate", 0.0),
            harvest_rate=inputs.get("harvest_rate", 0.0),
        )
        _, x = simulate(State(*state), u, self.organism, self.vessel, (0.0, dt_seconds / 3600))
        return tuple(x)

    def observe(self, state: tuple[float, ...]) -> Mapping[str, float]:
        x = State(*state)
        biomass, substrate, product, oxygen = concentrations(x)
        return {
            "biomass": biomass,
            "substrate": substrate,
            "product": product,
            "oxygen": oxygen,
            "volume": x.volume,
        }
