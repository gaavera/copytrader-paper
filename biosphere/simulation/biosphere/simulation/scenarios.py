"""Escenarios del invernadero: simulaciones completas con las mismas ecuaciones, control y supervisor."""

import math
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from typing import Literal

from biosphere.automation.controller import Controller, Outside
from biosphere.automation.safety import SafetyContext, supervise
from biosphere.automation.settings import ControlSettings, Setpoints
from biosphere.core.actuators import ACTUATORS, ActuatorType
from biosphere.core.crops import CropProfile
from biosphere.models.greenhouse import (
    CropParameters,
    Fluxes,
    Inputs,
    Outdoor,
    State,
    Structure,
    initial_state,
    step,
)
from biosphere.models.psychrometrics import CO2_KG_PER_PPM, relative_humidity, saturation_pressure
from biosphere.models.risk import WET_HUMIDITY, advance_fungal_index
from biosphere.simulation.plant import true_values
from pydantic import BaseModel, ConfigDict, Field

START = datetime(2025, 3, 21, tzinfo=UTC)  # origen arbitrario: el tiempo es paramétrico
SALT_G_PER_EC_LITRE = 0.64  # g de sales por litro y mS/cm, aproximación habitual


class Tariffs(BaseModel):
    """Precios de demostración."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    electricity_kwh: float = Field(0.15, ge=0, le=2)
    heat_kwh: float = Field(0.08, ge=0, le=2)
    water_m3: float = Field(0.60, ge=0, le=20)
    fertiliser_kg: float = Field(1.50, ge=0, le=50)
    co2_kg: float = Field(0.20, ge=0, le=10)


class Totals(BaseModel):
    """Acumulados por m² de suelo."""

    water_l: float = 0
    drainage_l: float = 0
    transpiration_l: float = 0
    electricity_kwh: float = 0
    heat_kwh: float = 0
    fertiliser_g: float = 0
    co2_kg: float = 0
    growth_g: float = 0
    water_stress_h: float = 0
    heat_stress_h: float = 0
    wet_h: float = 0

    def cost(self, tariffs: Tariffs) -> float:
        return (
            self.electricity_kwh * tariffs.electricity_kwh
            + self.heat_kwh * tariffs.heat_kwh
            + self.water_l / 1000 * tariffs.water_m3
            + self.fertiliser_g / 1000 * tariffs.fertiliser_kg
            + self.co2_kg * tariffs.co2_kg
        )


class Scenario(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    strategy: Literal["conventional", "automatic"] = "conventional"
    outdoor_temperature: float = Field(18, ge=-5, le=42, description="Media diaria, °C")
    outdoor_humidity: float = Field(65, ge=15, le=95, description="Media diaria, %")
    solar_peak: float = Field(700, ge=50, le=1050, description="Radiación a mediodía, W/m²")
    wind: float = Field(2.5, ge=0.2, le=12)
    co2: float = Field(420, ge=420, le=1200, description="Concentración mínima mantenida de día, ppm")
    initial_moisture: float = Field(55, ge=20, le=65)
    irrigations_per_day: int = Field(6, ge=0, le=24, description="Riegos de 10 min; solo convencional")
    ventilation: float = Field(30, ge=0, le=100, description="Apertura diurna, %; solo convencional")
    lighting_hours: float = Field(0, ge=0, le=16, description="Solo convencional")
    nutrient_ec: float = Field(3.0, ge=0.6, le=6, description="EC de la solución de riego")
    initial_biomass: float = Field(0.25, ge=0.005, le=3, description="kg MS/m²")


class Point(BaseModel):
    hour: float
    temperature: float
    outdoor_temperature: float
    humidity: float
    moisture: float
    ec: float
    growth: float  # g MS/m² acumulados
    water: float  # L/m² acumulados
    energy: float  # kWh/m² acumulados
    fungal_risk: float


class Result(BaseModel):
    totals: Totals
    cost: float
    final_ec: float
    max_fungal_risk: float
    min_temperature: float
    max_temperature: float
    points: list[Point]


class Accumulator:
    """Integra flujos y tiempos de estrés de una simulación."""

    def __init__(self, crop: CropProfile) -> None:
        self.totals = Totals()
        self.fungal = self.max_fungal = 0.0
        self._hot = crop.climate.temperature_day.max + 3

    def add(self, state: State, inputs: Inputs, fluxes: Fluxes, dt: float) -> None:
        t, hours = self.totals, dt / 3600
        electric = sum(getattr(inputs, a.value) * ACTUATORS[a].electric_w_m2 for a in ActuatorType)
        t.water_l += (fluxes.irrigation + fluxes.fog) * dt
        t.drainage_l += fluxes.drainage * dt
        t.transpiration_l += fluxes.transpiration * dt
        t.electricity_kwh += electric * hours / 1000
        t.heat_kwh += fluxes.heating * hours / 1000
        t.fertiliser_g += fluxes.nutrients * dt * SALT_G_PER_EC_LITRE
        t.co2_kg += inputs.co2_injection * dt
        t.growth_g += fluxes.growth * dt * 1000
        t.water_stress_h += (1 - fluxes.water_stress) * hours
        t.heat_stress_h += hours if state.air > self._hot else 0
        humidity = relative_humidity(state.air, state.vapour)
        t.wet_h += hours if humidity >= WET_HUMIDITY else 0
        self.fungal = advance_fungal_index(self.fungal, state.air, humidity, dt)
        self.max_fungal = max(self.max_fungal, self.fungal)


class AutomaticPolicy:
    """Controlador y supervisor reales, alimentados con lecturas perfectas."""

    def __init__(self, crop: CropProfile, settings: ControlSettings, structure: Structure, dt: float) -> None:
        self.dt = dt
        self.setpoints = Setpoints.derive(
            crop, settings, structure.container_capacity, structure.wilting_point
        )
        self.controller = Controller(self.setpoints, settings)
        self.structure = structure
        self.levels = dict.fromkeys(ActuatorType, 0.0)
        self._since = dict.fromkeys(ActuatorType, 1e9)
        self._irrigated, self._day = 0.0, -1

    def __call__(self, now: datetime, state: State, inputs: Inputs, outside: Outside) -> Inputs:
        values = true_values(state, inputs, outside.radiation, self.structure)
        if self._day != now.toordinal():
            self._day, self._irrigated = now.toordinal(), 0.0
        self._irrigated += inputs.irrigation * self.structure.drip_rate * self.dt
        decisions = self.controller.decide(now, values, outside, self.levels, self.dt)
        verdicts = supervise(
            {k: d.level for k, d in decisions.items()},
            SafetyContext(values, outside, self.setpoints, self.levels, self._since, self._irrigated),
        )
        for kind, verdict in verdicts.items():
            changed = (verdict.level > 0) != (self.levels[kind] > 0)
            self._since[kind] = 0.0 if changed else self._since[kind] + self.dt
            self.levels[kind] = verdict.level
        return Inputs(**{k.value: v for k, v in self.levels.items()})


Policy = Callable[[datetime, State, Inputs, Outside], Inputs]


def _conventional(s: Scenario, crop: CropProfile) -> Policy:
    """Manejo por horario fijo y termostato todo o nada, sin sensores de sustrato."""
    heat_at = crop.climate.temperature_night.min + 0.4 * (
        crop.climate.temperature_night.max - crop.climate.temperature_night.min
    )
    starts = [8 * 60 + 600 * (i + 0.5) / max(1, s.irrigations_per_day) for i in range(s.irrigations_per_day)]
    heating = False

    def policy(now: datetime, state: State, inputs: Inputs, outside: Outside) -> Inputs:
        nonlocal heating
        minute = now.hour * 60 + now.minute
        heating = state.air < heat_at - 0.5 or (heating and state.air < heat_at + 0.5)
        irrigate = float(any(0 <= minute - start < 10 for start in starts))
        return Inputs(
            irrigation=irrigate,
            nutrient_dosing=irrigate,
            heating=float(heating),
            window=min(s.ventilation / 100, 0.3 if heating else 1.0) if 480 <= minute < 1200 else 0.0,
            lighting=float(6 * 60 <= minute < 6 * 60 + 60 * s.lighting_hours),
        )

    return policy


def _outdoor(s: Scenario, hour: float) -> Outside:
    temperature = s.outdoor_temperature + 5 * math.cos(2 * math.pi * (hour - 15) / 24)
    vapour = s.outdoor_humidity / 100 * saturation_pressure(s.outdoor_temperature)
    humidity = min(98.0, 100 * vapour / saturation_pressure(temperature))
    sun = max(0.0, math.cos(math.pi * (hour - 12.5) / 13)) if 6 < hour < 19 else 0.0
    return Outside(temperature, humidity, s.solar_peak * sun, s.wind)


def run_scenario(
    s: Scenario, crop: CropProfile, days: int, tariffs: Tariffs, settings: ControlSettings | None = None
) -> Result:
    dt = 60.0 if days <= 7 else 120.0  # a 30 días se dobla el paso para responder en segundos
    structure = Structure(feed_ec=s.nutrient_ec)
    parameters = CropParameters.from_profile(crop)
    state = initial_state(
        parameters, structure, air=max(15.0, s.outdoor_temperature), moisture=s.initial_moisture / 100,
        biomass=s.initial_biomass,
    )  # fmt: skip
    policy: Policy = (
        AutomaticPolicy(crop, settings or ControlSettings(), structure, dt)
        if s.strategy == "automatic"
        else _conventional(s, crop)
    )
    totals, inputs, points = Accumulator(crop), Inputs(), []
    low, high = state.air, state.air
    steps = int(days * 86400 / dt)
    every = max(1, steps // 240)
    for i in range(steps + 1):
        now = START + timedelta(seconds=i * dt)
        hour = now.hour + now.minute / 60
        outside = _outdoor(s, hour)
        if i % every == 0:
            t = totals.totals
            points.append(
                Point(
                    hour=i * dt / 3600,
                    temperature=round(state.air, 2),
                    outdoor_temperature=round(outside.temperature, 2),
                    humidity=round(min(100.0, relative_humidity(state.air, state.vapour)), 1),
                    moisture=round(100 * state.water / structure.substrate_volume, 2),
                    ec=round(state.salt / max(state.water, 0.1), 3),
                    growth=round(t.growth_g, 2),
                    water=round(t.water_l, 3),
                    energy=round(t.electricity_kwh + t.heat_kwh, 4),
                    fungal_risk=round(totals.fungal, 3),
                )
            )
        if i == steps:
            break
        inputs = policy(now, state, inputs, outside)
        if s.co2 > 420 and outside.radiation > 20:
            missing = max(0.0, s.co2 * CO2_KG_PER_PPM - state.co2) * structure.height
            inputs = inputs._replace(co2_injection=min(5e-6, missing / 300))
        outdoor = Outdoor.from_humidity(*outside)
        state, fluxes = step(state, inputs, outdoor, parameters, structure, dt)
        totals.add(state, inputs, fluxes, dt)
        low, high = min(low, state.air), max(high, state.air)
    return Result(
        totals=totals.totals,
        cost=totals.totals.cost(tariffs),
        final_ec=state.salt / max(state.water, 0.1),
        max_fungal_risk=totals.max_fungal,
        min_temperature=low,
        max_temperature=high,
        points=points,
    )
