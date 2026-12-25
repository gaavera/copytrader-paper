"""Tratamiento biológico de agua residual: fangos activos con decantador y recirculación.

Tercer sistema del motor. La idea del proceso: unas bacterias heterótrofas comen la materia
orgánica (medida como DQO) usando oxígeno; luego se dejan sedimentar y se devuelven al reactor, de
modo que dentro hay mucha más biomasa que la que entraría con el agua. Por eso un reactor pequeño
puede tratar un caudal grande.

**Lo que de verdad gobierna el proceso es la edad del fango** (SRT): los días que una bacteria
permanece en el sistema. Se fija con la purga, no con el caudal de agua:

    SRT = biomasa en el reactor / biomasa purgada al día

Si la edad del fango baja por debajo de 1/μmax, las bacterias se lavan igual que en un quimiostato.
Las nitrificantes crecen despacio, así que necesitan una edad bastante mayor; por eso una planta
que nitrifica se opera con SRT alto.

Estado (todo en kg, por reactor completo): DQO soluble, biomasa heterótrofa, biomasa nitrificante,
amonio, nitrato y oxígeno disuelto.
"""

from collections.abc import Mapping
from dataclasses import dataclass
from typing import NamedTuple

import numpy as np
from biosphere.models.dynamics import StateSpec, integrate
from biosphere.models.kinetics import monod, oxygen_saturation, oxygen_transfer, substrate_uptake
from biosphere.models.numerics import Times, Trajectory, solve
from biosphere.models.registry import SystemCard, register
from biosphere.models.twin import InputSpec, ObservableSpec

MODEL_VERSION = "aguas-1.0"
MAX_STEP_HOURS = 0.02
#: kg de O2 por kg de DQO retirada que no se convierte en biomasa (la DQO «respirada»).
OXYGEN_PER_COD = 1.0
#: kg de O2 por kg de nitrógeno nitrificado. Estequiometría de la nitrificación completa.
OXYGEN_PER_NITROGEN = 4.57
#: Fracción de nitrógeno en la biomasa (kg N / kg SSV): lo que se lleva el fango al crecer.
NITROGEN_IN_BIOMASS = 0.086
#: DQO equivalente de la biomasa (kg DQO / kg SSV), de su fórmula empírica C5H7NO2.
COD_PER_BIOMASS = 1.42


@dataclass(frozen=True, slots=True)
class Biology:
    """Parámetros de las dos poblaciones. Órdenes de magnitud habituales a 20 °C, sin calibrar."""

    mu_heterotroph: float = 0.2  # 1/h
    ks_cod: float = 0.02  # kg/m³ (20 g DQO/m³)
    yield_heterotroph: float = 0.4  # kg SSV / kg DQO
    decay_heterotroph: float = 0.0025  # 1/h
    mu_nitrifier: float = 0.03  # 1/h: mucho más lenta, y por eso manda la edad del fango
    ks_ammonium: float = 0.001  # kg/m³ (1 g N/m³)
    yield_nitrifier: float = 0.15  # kg SSV / kg N
    decay_nitrifier: float = 0.0017  # 1/h
    ks_oxygen: float = 0.0002  # kg/m³ (0,2 g O2/m³)
    ks_oxygen_nitrifier: float = 0.0005  # kg/m³: las nitrificantes necesitan más oxígeno


@dataclass(frozen=True, slots=True)
class Plant:
    """Reactor aireado con decantador. El decantador se trata como un separador ideal."""

    volume: float = 1000.0  # m³
    kla: float = 12.0  # 1/h
    temperature: float = 20.0  # °C
    recycle_ratio: float = 1.0  # caudal de recirculación / caudal de entrada
    thickening: float = 2.5  # cuántas veces concentra el fango el decantador
    waste_flow: float = 20.0  # m³/d purgados del fango espesado: fija la edad del fango

    def __post_init__(self) -> None:
        if self.volume <= 0 or self.kla <= 0:
            raise ValueError("Volumen y kLa deben ser positivos")
        if self.thickening < 1:
            raise ValueError("El decantador no puede diluir el fango")
        if self.waste_flow < 0 or self.recycle_ratio < 0:
            raise ValueError("Caudales negativos")


class Influent(NamedTuple):
    """Agua de entrada."""

    flow: float = 1000.0  # m³/d
    cod: float = 0.4  # kg/m³ (400 g DQO/m³, agua urbana media)
    ammonium: float = 0.04  # kg/m³ (40 g N/m³)


class State(NamedTuple):
    cod: float  # kg
    heterotrophs: float  # kg
    nitrifiers: float  # kg
    ammonium: float  # kg
    nitrate: float  # kg
    oxygen: float  # kg


class Fluxes(NamedTuple):
    mu_heterotroph: float  # 1/h
    mu_nitrifier: float  # 1/h
    cod_removed: float  # kg/h
    nitrified: float  # kg N/h
    oxygen_demand: float  # kg/h
    oxygen_transfer: float  # kg/h
    sludge_wasted: float  # kg SSV/h


STATES = (
    StateSpec("cod", "kg", "DQO soluble en el reactor", 0.0, None),
    StateSpec("heterotrophs", "kg", "Biomasa heterótrofa", 0.0, None),
    StateSpec("nitrifiers", "kg", "Biomasa nitrificante", 0.0, None),
    StateSpec("ammonium", "kg", "Nitrógeno amoniacal", 0.0, None),
    StateSpec("nitrate", "kg", "Nitrógeno en forma de nitrato", 0.0, None),
    StateSpec("oxygen", "kg", "Oxígeno disuelto", 0.0, None),
)


def concentrations(x: State, plant: Plant) -> dict[str, float]:
    """Concentraciones en kg/m³, que es lo que se mide en una planta."""
    return {name: value / plant.volume for name, value in zip(State._fields, x, strict=True)}


def sludge_age(x: State, plant: Plant) -> float:
    """Edad del fango en días: biomasa en el reactor dividida por la que se purga cada día.

    Es la variable de operación: subirla permite nitrificar, bajarla lava las bacterias lentas.
    """
    biomass = x.heterotrophs + x.nitrifiers
    wasted = plant.waste_flow * plant.thickening * biomass / plant.volume
    if wasted <= 0:
        return float("inf")
    return biomass / wasted


def _derivatives(x: State, influent: Influent, biology: Biology, plant: Plant) -> tuple[list[float], Fluxes]:
    cod, heterotrophs, nitrifiers, ammonium, nitrate, oxygen = (max(0.0, value) for value in x)
    c = {name: value / plant.volume for name, value in zip(State._fields, x, strict=True)}
    flow = influent.flow / 24  # m³/h
    waste = plant.waste_flow / 24  # m³/h

    oxygen_factor = monod(c["oxygen"], 1.0, biology.ks_oxygen)
    mu_h = monod(c["cod"], biology.mu_heterotroph, biology.ks_cod) * oxygen_factor
    mu_n = monod(c["ammonium"], biology.mu_nitrifier, biology.ks_ammonium) * monod(
        c["oxygen"], 1.0, biology.ks_oxygen_nitrifier
    )
    growth_h, growth_n = mu_h * heterotrophs, mu_n * nitrifiers
    decay_h = biology.decay_heterotroph * heterotrophs
    decay_n = biology.decay_nitrifier * nitrifiers

    cod_uptake = substrate_uptake(mu_h, biology.yield_heterotroph) * heterotrophs
    # Lisis: la biomasa que muere vuelve al agua como DQO soluble y amonio, y se vuelve a tratar.
    # Sin esto, el nitrógeno y el carbono del fango muerto desaparecerían del balance.
    lysis = decay_h + decay_n
    nitrified = growth_n / biology.yield_nitrifier
    # El nitrógeno que no se nitrifica se lo lleva la biomasa nueva al crecer; el de la biomasa que
    # muere vuelve al agua (ver `lysis`).
    assimilated = NITROGEN_IN_BIOMASS * (growth_h + growth_n)
    # Oxígeno: la DQO consumida que no acaba en biomasa se respira. La biomasa formada se
    # descuenta **en DQO** (1,42 kg DQO/kg SSV), no en masa de sólidos: confundir las dos unidades
    # sobreestimaba la demanda un 39 %, y la aireación es el mayor gasto de una depuradora.
    respired = max(0.0, cod_uptake - COD_PER_BIOMASS * growth_h)
    demand = OXYGEN_PER_COD * respired + OXYGEN_PER_NITROGEN * nitrified
    transfer = (
        oxygen_transfer(plant.kla, oxygen_saturation(plant.temperature) / 1000, c["oxygen"]) * plant.volume
    )

    # El decantador retiene la biomasa: solo sale la purgada (espesada) y lo que escapa con el agua
    # tratada. Aquí se supone separación ideal: el efluente no arrastra sólidos.
    sludge_out = waste * plant.thickening / plant.volume
    # Los solubles salen con todo el caudal de agua tratada, a la concentración del reactor.
    soluble_out = (flow - waste) / plant.volume
    return [
        flow * influent.cod + COD_PER_BIOMASS * lysis - cod_uptake - cod * soluble_out,
        growth_h - decay_h - heterotrophs * sludge_out,
        growth_n - decay_n - nitrifiers * sludge_out,
        flow * influent.ammonium
        + NITROGEN_IN_BIOMASS * lysis
        - nitrified
        - assimilated
        - ammonium * soluble_out,
        nitrified - nitrate * soluble_out,
        transfer - demand - oxygen * soluble_out,
    ], Fluxes(
        mu_h,
        mu_n,
        flow * influent.cod - cod * soluble_out,
        nitrified,
        demand,
        transfer,
        (heterotrophs + nitrifiers) * sludge_out,
    )


def step(
    x: State, influent: Influent, biology: Biology, plant: Plant, dt_hours: float
) -> tuple[State, Fluxes]:
    """Un paso de integración con entrada constante."""
    return integrate(x, lambda y: _derivatives(y, influent, biology, plant), dt_hours, MAX_STEP_HOURS)


def simulate(
    x: State, influent: Influent, biology: Biology, plant: Plant, hours: Times
) -> tuple[Trajectory, State]:
    """Arranque o régimen permanente con paso variable: la planta tarda semanas en estabilizarse."""
    trajectory = solve(
        lambda _, y: _derivatives(State(*np.maximum(y, 0.0)), influent, biology, plant)[0], x, hours
    )
    return trajectory, State(*trajectory.states[-1])


def initial_state(plant: Plant, *, sludge: float = 3.0, cod: float = 0.0, ammonium: float = 0.0) -> State:
    """Siembra con fango (kg SSV/m³). Un 3 % de nitrificantes, proporción habitual en una planta."""
    if sludge < 0:
        raise ValueError("La concentración de fango no puede ser negativa")
    biomass = sludge * plant.volume
    return State(
        cod=cod * plant.volume,
        heterotrophs=0.97 * biomass,
        nitrifiers=0.03 * biomass,
        ammonium=ammonium * plant.volume,
        nitrate=0.0,
        oxygen=oxygen_saturation(plant.temperature) / 1000 * plant.volume * 0.3,
    )


def minimum_sludge_age(biology: Biology, *, nitrification: bool = True) -> float:
    """Edad del fango (días) por debajo de la cual la población se lava, sin limitaciones.

    Para nitrificar hace falta bastante más: esta es la frontera teórica, no la de diseño, que
    incorpora un factor de seguridad.
    """
    mu = biology.mu_nitrifier if nitrification else biology.mu_heterotroph
    decay = biology.decay_nitrifier if nitrification else biology.decay_heterotroph
    if mu <= decay:
        raise ValueError("Con esta cinética la población no puede sostenerse")
    return 1 / ((mu - decay) * 24)


SYSTEM = register(
    SystemCard(
        slug="aguas",
        title="Tratamiento biológico de agua residual",
        version=MODEL_VERSION,
        summary=(
            "Fangos activos con decantador y recirculación: eliminación de materia orgánica y "
            "nitrificación, gobernadas por la edad del fango."
        ),
        states=STATES,
        max_step_seconds=MAX_STEP_HOURS * 3600,
        parameters=(
            "Cinética de demostración del orden de la de un agua urbana a 20 °C. Sin calibrar: los "
            "modelos de referencia del sector (ASM1) usan 13 componentes y 8 procesos."
        ),
        limitations=(
            "Dos poblaciones: heterótrofa y nitrificante. Sin desnitrificación ni fósforo.",
            "Decantador ideal: el efluente no arrastra sólidos y no se modela el manto de fango.",
            "Materia orgánica solo soluble: sin hidrólisis ni fracción inerte.",
            "La biomasa muerta se recicla entera como DQO soluble: no deja residuo inerte, al "
            "contrario que en una planta real, donde parte del fango no se degrada.",
            "Temperatura y pH constantes; sin alcalinidad, que en la práctica limita la nitrificación.",
            "Es una simplificación docente de ASM1, no un sustituto suyo.",
        ),
        discipline="Biotecnología ambiental",
    )
)


OBSERVABLES = (
    ObservableSpec("cod", "kg/m³", "DQO soluble en el reactor"),
    ObservableSpec("mlss", "kg/m³", "Sólidos en suspensión del licor mezcla (la biomasa total)"),
    ObservableSpec("ammonium", "kg/m³", "Nitrógeno amoniacal"),
    ObservableSpec("nitrate", "kg/m³", "Nitrógeno en forma de nitrato"),
    ObservableSpec("oxygen", "kg/m³", "Oxígeno disuelto"),
    ObservableSpec("sludge_age", "d", "Edad del fango"),
)
INPUTS = (
    InputSpec("flow", "m³/d", 0.0, 20_000.0, "Caudal de agua a tratar"),
    InputSpec("cod", "kg/m³", 0.0, 5.0, "DQO del agua de entrada"),
    InputSpec("ammonium", "kg/m³", 0.0, 0.5, "Nitrógeno amoniacal de entrada"),
)


@dataclass(frozen=True, slots=True)
class Driver:
    """La depuradora vista como gemelo.

    El caudal y la carga de entrada son **entradas**, no parámetros: en una planta real varían a lo
    largo del día y no se eligen. El kLa y la purga pertenecen a la planta, no al agua que llega.
    """

    biology: Biology = Biology()
    plant: Plant = Plant()
    start_sludge: float = 3.0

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
        return tuple(initial_state(self.plant, sludge=self.start_sludge))

    def advance(
        self, state: tuple[float, ...], inputs: Mapping[str, float], dt_seconds: float
    ) -> tuple[float, ...]:
        influent = Influent(
            flow=inputs.get("flow", 0.0),
            cod=inputs.get("cod", 0.0),
            ammonium=inputs.get("ammonium", 0.0),
        )
        _, x = simulate(State(*state), influent, self.biology, self.plant, (0.0, dt_seconds / 3600))
        return tuple(x)

    def observe(self, state: tuple[float, ...]) -> Mapping[str, float]:
        x = State(*state)
        c = concentrations(x, self.plant)
        return {
            "cod": c["cod"],
            "mlss": c["heterotrophs"] + c["nitrifiers"],
            "ammonium": c["ammonium"],
            "nitrate": c["nitrate"],
            "oxygen": c["oxygen"],
            "sludge_age": sludge_age(x, self.plant),
        }
