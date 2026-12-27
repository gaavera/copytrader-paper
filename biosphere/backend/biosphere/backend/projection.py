"""Proyecciones y búsqueda de estrategias desde el estado actual, con el modelo del sistema."""

import statistics
from collections.abc import Callable, Mapping
from datetime import datetime, timedelta
from itertools import product
from typing import Any, Literal
from zoneinfo import ZoneInfo

from biosphere.automation.controller import Outside
from biosphere.automation.settings import ControlSettings
from biosphere.core.crops import CropProfile
from biosphere.intelligence.optimisation import Dimension, Search, Space, minimise
from biosphere.models.greenhouse import (
    MODEL_VERSION,
    CropParameters,
    Inputs,
    Outdoor,
    State,
    Structure,
    step,
)
from biosphere.simulation.scenarios import Accumulator, AutomaticPolicy, Tariffs, Totals
from biosphere.simulation.weather import SyntheticWeather
from pydantic import BaseModel

STEP = 120.0
HORIZON_DAYS = 7
MEMBERS = 6
#: Días que se admite extrapolar el crecimiento medio de la proyección hasta la cosecha. Medido
#: contra simular el plazo entero con el mismo modelo: a 14 días el error va del −20 % en una planta
#: joven al +3 % en una crecida; a 30 días, del −38 % al +11 %; a 60, del **−64 % al +18 %**. El
#: signo cambia porque el crecimiento es sigmoide: una semana de planta pequeña no representa la
#: aceleración que viene, y una de planta hecha no representa la saturación. Más allá del techo no
#: se publica cifra, igual que la cámara no publica área foliar con el dosel cerrado (D-41).
EXTRAPOLATION_DAYS = 14


class Site(BaseModel):
    latitude: float
    longitude: float
    timezone: str
    height_m: float


def site(greenhouse: Any) -> Site:
    """Sitio a partir de la fila del invernadero. Aquí, y no en la API, porque también lo necesita
    el ejecutor de la cola: dos copias de la misma conversión acabarían separándose."""
    return Site.model_validate(greenhouse, from_attributes=True)


def current_state(engine_state: Any) -> State:
    """Estado del modelo tal como lo dejó el motor en su última vuelta."""
    return State(**engine_state.data["state"])


class Run(BaseModel):
    totals: Totals
    biomass: list[float]  # g MS/m², cada 6 h
    stress: list[float]  # 1 - Ks, cada 6 h
    max_fungal_risk: float


def simulate(
    state: State, crop: CropProfile, site: Site, settings: ControlSettings, start: datetime, days: int, seed: int,
    fungal: float = 0.0,
) -> Run:  # fmt: skip
    structure, parameters = Structure(height=site.height_m), CropParameters.from_profile(crop)
    weather = SyntheticWeather(site.latitude, site.longitude, seed)
    policy = AutomaticPolicy(crop, settings, structure, STEP)
    zone, inputs, totals = ZoneInfo(site.timezone), Inputs(), Accumulator(crop)
    totals.fungal = totals.max_fungal = fungal
    biomass, stress = [1000 * state.biomass], [0.0]
    worst, every = 0.0, int(6 * 3600 / STEP)
    for i in range(int(days * 86400 / STEP)):
        now = start + timedelta(seconds=i * STEP)
        w = weather.current(now)
        outside = Outside(w.temperature_c, w.relative_humidity_pct, w.solar_radiation_w_m2, w.wind_speed_m_s)
        inputs = policy(now.astimezone(zone), state, inputs, outside)
        state, fluxes = step(state, inputs, Outdoor.from_humidity(*outside), parameters, structure, STEP)
        totals.add(state, inputs, fluxes, STEP)
        worst = max(worst, 1 - fluxes.water_stress)
        if (i + 1) % every == 0:
            biomass.append(1000 * state.biomass)
            stress.append(worst)
            worst = 0.0
    return Run(totals=totals.totals, biomass=biomass, stress=stress, max_fungal_risk=totals.max_fungal)


class Band(BaseModel):
    ts: datetime
    low: float
    median: float
    high: float


class Projection(BaseModel):
    model_version: str
    source: Literal["predicted"] = "predicted"
    issued_at: datetime
    members: int
    method: str
    biomass: list[Band]
    water_stress_risk: float  # fracción de escenarios con 1-Ks > 0,1
    fungal_risk: float  # mediana del índice máximo
    daily_growth: Band
    harvest_on: datetime
    #: kg/m² en la fecha de cosecha, por extrapolación. None cuando queda demasiado para que
    #: extrapolar signifique algo; `fresh_yield_note` dice por qué.
    fresh_yield: Band | None
    fresh_yield_note: str = ""
    limitations: list[str]


def _band(ts: datetime, values: list[float]) -> Band:
    return Band(ts=ts, low=min(values), median=statistics.median(values), high=max(values))


def project(
    state: State, fungal: float, crop: CropProfile, site: Site, settings: ControlSettings, now: datetime,
    harvest_on: datetime,
) -> Projection:  # fmt: skip
    runs = [
        simulate(state, crop, site, settings, now, HORIZON_DAYS, seed=100 + member, fungal=fungal)
        for member in range(MEMBERS)
    ]
    parameters = CropParameters.from_profile(crop)
    growth = [r.totals.growth_g / HORIZON_DAYS for r in runs]
    remaining = max(0.0, (harvest_on - now).total_seconds() / 86400)
    extrapolable = remaining <= EXTRAPOLATION_DAYS
    final = [parameters.fresh_yield(state.biomass + g * remaining / 1000) for g in growth]
    note = (
        ""
        if extrapolable
        else f"Quedan {remaining:.0f} días y solo se extrapolan {EXTRAPOLATION_DAYS}: ya a 30 días "
        "el error medido va del −38 % al +11 %, y crece con el plazo"
    )
    return Projection(
        model_version=MODEL_VERSION,
        issued_at=now,
        members=MEMBERS,
        method="Modelo mecanicista con control automático, repetido con distintos tiempos sintéticos",
        biomass=[
            _band(now + timedelta(hours=6 * i), [r.biomass[i] for r in runs])
            for i in range(len(runs[0].biomass))
        ],
        water_stress_risk=sum(max(r.stress) > 0.1 for r in runs) / MEMBERS,
        fungal_risk=statistics.median(r.max_fungal_risk for r in runs),
        daily_growth=_band(now, growth),
        harvest_on=harvest_on,
        fresh_yield=_band(harvest_on, final) if extrapolable else None,
        fresh_yield_note=note,
        limitations=[
            "La banda solo recoge la variación del tiempo, no el error de los parámetros",
            "El tiempo es sintético, no un pronóstico",
            f"La cosecha extrapola el crecimiento medio, y solo hasta {EXTRAPOLATION_DAYS} días: "
            "a 14 el error medido va del −20 % en planta joven al +3 % en planta hecha",
        ],
    )


class Strategy(BaseModel):
    name: str
    settings: ControlSettings
    cost: float
    stress_penalty: float
    growth_penalty: float
    objective: float
    totals: Totals
    explanation: str


class Weights(BaseModel):
    """€/m² equivalentes. Son una preferencia del usuario, no una propiedad del cultivo."""

    stress_hour: float = 0.01
    growth_gram: float = 0.004


def optimise(
    state: State, crop: CropProfile, site: Site, base: ControlSettings, now: datetime, tariffs: Tariffs,
    weights: Weights,
) -> list[Strategy]:  # fmt: skip
    """Doce estrategias con nombre, de una rejilla de consignas sobre 3 días con el mismo tiempo.

    La rejilla mueve calefacción, ventilación y luz, y deja el agotamiento de riego en la consigna del
    usuario. No es un descuido: medido con el clima sintético de este sitio en abril, el recorrido del
    objetivo es de 0,131 al mover la calefacción y 0,138 al mover la ventilación, frente a 0,009 al
    mover el agotamiento, quince veces menos. Antes la rejilla movía el riego y **no miraba la
    ventilación**. Las dos que ahora entran interactúan, además: con la calefacción alta el mejor
    punto de ventilación se desplaza, así que buscarlas por separado daría una combinación equivocada.

    Esos pesos valen para este clima, no para todos: en un día templado y constante la ventilación
    apenas mueve el objetivo (`biosphere.experiments.setpoint_search` lo mide en tres climas). Por eso
    la rejilla es un punto de partida legible y no la respuesta.

    Doce estrategias con nombre es lo que se puede leer de un vistazo y comparar. El óptimo fino, que
    cae entre los nodos de cualquier rejilla, lo busca `search()` en la cola de trabajos.
    """
    runs: list[tuple[ControlSettings, Totals, dict[str, Any]]] = []
    for heat, vent, light in product((-2.0, 0.0, 2.0), (-2.0, 0.0), (True, False)):
        settings = base.model_copy(
            update={"heating_offset": heat, "ventilation_offset": vent, "lighting_enabled": light}
        )
        runs.append(
            (
                settings,
                simulate(state, crop, site, settings, now, 3, seed=100).totals,
                {"heat": heat, "vent": vent, "light": light},
            )
        )
    best_growth = max(t.growth_g for _, t, _ in runs)
    out = []
    for settings, totals, chosen in runs:
        cost = totals.cost(tariffs)
        stress = weights.stress_hour * (totals.water_stress_h + totals.heat_stress_h + 0.5 * totals.wet_h)
        growth = weights.growth_gram * (best_growth - totals.growth_g)
        heat_text = {
            -2.0: "calefacción 2 °C más baja",
            0.0: "calefacción según cultivo",
            2.0: "calefacción 2 °C más alta",
        }
        vent_text = {-2.0: "ventilando 2 °C antes", 0.0: "ventilación según cultivo"}
        name = f"{heat_text[chosen['heat']]}, {vent_text[chosen['vent']]}"
        name += f", {'con' if chosen['light'] else 'sin'} luz artificial"
        parts = {"coste operativo": cost, "estrés": stress, "crecimiento perdido": growth}
        main = max(parts, key=lambda k: parts[k])
        out.append(
            Strategy(
                name=name[0].upper() + name[1:], settings=settings, cost=cost, stress_penalty=stress,
                growth_penalty=growth, objective=cost + stress + growth, totals=totals,
                explanation=f"Lo que más pesa es el {main}",
            )
        )  # fmt: skip
    return sorted(out, key=lambda s: s.objective)


#: Lo que la búsqueda fina puede mover, con el rango que admite `ControlSettings`. El agotamiento de
#: riego entra aquí aunque pese poco en el objetivo: en la cola hay presupuesto para mirarlo, y lo
#: que no se mueve nunca se puede mejorar.
SEARCH_SPACE = Space(
    [
        Dimension("heating_offset", -4.0, 4.0),
        Dimension("ventilation_offset", -4.0, 4.0),
        Dimension("irrigation_depletion", 0.2, 0.9),
        Dimension("lighting_enabled", 0.0, 1.0, integer=True),
    ]
)
#: Simulaciones de la búsqueda fina. Medido: con doce ya se llega a donde la búsqueda aleatoria llega
#: con cuarenta, y la rejilla de ciento cincuenta se queda por detrás de las dos. Veinte deja margen
#: sin que el trabajo pase de unos segundos, a unos 0,2 s por simulación.
SEARCH_BUDGET = 20


def search(
    state: State, crop: CropProfile, site: Site, base: ControlSettings, now: datetime, tariffs: Tariffs,
    weights: Weights, *, budget: int = SEARCH_BUDGET, seed: int = 0,
    report: Callable[[float], None] | None = None,
) -> tuple[Strategy, Search]:  # fmt: skip
    """El mejor punto fino de consignas, con el historial de cómo se llegó a él.

    Devuelve también la búsqueda entera, no solo el resultado: sin el historial no hay forma de saber
    si el óptimo se encontró o si la búsqueda se quedó dando vueltas donde empezó.

    La rejilla de `optimise()` y esto no compiten. La rejilla da opciones con nombre, comparables de
    un vistazo; esto da un punto cualquiera del espacio continuo, que casi nunca cae en un nodo.
    """
    reference = simulate(state, crop, site, base, now, 3, seed=100).totals.growth_g

    def settings_for(point: Mapping[str, float]) -> ControlSettings:
        return base.model_copy(
            update={
                "heating_offset": point["heating_offset"],
                "ventilation_offset": point["ventilation_offset"],
                "irrigation_depletion": point["irrigation_depletion"],
                "lighting_enabled": point["lighting_enabled"] > 0.5,
            }
        )

    def objective(point: Mapping[str, float]) -> float:
        totals = simulate(state, crop, site, settings_for(point), now, 3, seed=100).totals
        return _objective(totals, tariffs, weights, reference)

    found = minimise(objective, SEARCH_SPACE, budget=budget, seed=seed, report=report)
    settings = settings_for(found.best)
    totals = simulate(state, crop, site, settings, now, 3, seed=100).totals
    cost = totals.cost(tariffs)
    stress = weights.stress_hour * (totals.water_stress_h + totals.heat_stress_h + 0.5 * totals.wet_h)
    growth = weights.growth_gram * max(0.0, reference - totals.growth_g)
    strategy = Strategy(
        name=(
            f"Ajuste fino: calefacción {found.best['heating_offset']:+.1f} °C, "
            f"ventilación {found.best['ventilation_offset']:+.1f} °C, "
            f"riego al {found.best['irrigation_depletion']:.0%} del agua fácil, "
            f"{'con' if found.best['lighting_enabled'] > 0.5 else 'sin'} luz artificial"
        ).replace("%", " %"),
        settings=settings, cost=cost, stress_penalty=stress, growth_penalty=growth,
        objective=found.best_value, totals=totals,
        explanation=(
            f"Encontrado con {found.budget} simulaciones; las primeras a ciegas daban "
            f"{found.blind_best:.4f} y guiarse lo bajó un {found.gain:.0%}"
        ),
    )  # fmt: skip
    return strategy, found


def _objective(totals: Totals, tariffs: Tariffs, weights: Weights, reference: float) -> float:
    """Coste más lo que se paga por el estrés y por el crecimiento que se deja de hacer.

    El crecimiento se mide contra una referencia **fija** —la de las consignas actuales—, no contra
    el mejor del conjunto evaluado. Con una referencia móvil, el objetivo de un punto cambiaría según
    con quién se le compare, y entonces no es una función: dos búsquedas del mismo espacio darían
    valores distintos para el mismo punto.
    """
    cost = totals.cost(tariffs)
    stress = weights.stress_hour * (totals.water_stress_h + totals.heat_stress_h + 0.5 * totals.wet_h)
    return cost + stress + weights.growth_gram * max(0.0, reference - totals.growth_g)
