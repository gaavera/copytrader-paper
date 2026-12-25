"""Proyecciones y búsqueda de estrategias desde el estado actual, con el modelo del sistema."""

import statistics
from datetime import datetime, timedelta
from itertools import product
from typing import Any, Literal
from zoneinfo import ZoneInfo

from biosphere.automation.controller import Outside
from biosphere.automation.settings import ControlSettings
from biosphere.core.crops import CropProfile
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
    fresh_yield: Band  # kg/m² en la fecha de cosecha, por extrapolación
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
    final = [parameters.fresh_yield(state.biomass + g * remaining / 1000) for g in growth]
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
        fresh_yield=_band(harvest_on, final),
        limitations=[
            "La banda solo recoge la variación del tiempo, no el error de los parámetros",
            "El tiempo es sintético, no un pronóstico",
            "La cosecha extrapola el crecimiento medio de la proyección",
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
    """Búsqueda exhaustiva en una rejilla de consignas durante 3 días con el mismo tiempo."""
    runs: list[tuple[ControlSettings, Totals, dict[str, Any]]] = []
    for heat, depletion, light in product((-2.0, 0.0, 2.0), (0.4, 0.7), (True, False)):
        settings = base.model_copy(
            update={"heating_offset": heat, "irrigation_depletion": depletion, "lighting_enabled": light}
        )
        runs.append(
            (
                settings,
                simulate(state, crop, site, settings, now, 3, seed=100).totals,
                {"heat": heat, "light": light},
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
        name = f"{heat_text[chosen['heat']]}, {'con' if chosen['light'] else 'sin'} luz artificial"
        name += f", riego al {settings.irrigation_depletion:.0%} del agua fácil".replace("%", " %")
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
