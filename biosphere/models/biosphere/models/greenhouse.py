"""Modelo dinámico del invernadero: clima, sustrato, sales y cultivo, por m² de suelo.

Lo ejecutan sin cambios el invernadero virtual, las proyecciones y el gemelo digital.
Parámetros de demostración salvo los que proceden del perfil del cultivo.
"""

import math
from dataclasses import dataclass
from typing import NamedTuple, Self

from biosphere.core.crops import CropProfile
from biosphere.models.psychrometrics import (
    CO2_KG_PER_PPM,
    LATENT_HEAT,
    VAPOUR_GAS_CONSTANT,
    saturation_density,
    saturation_pressure,
    vapour_density,
)

MODEL_VERSION = "invernadero-1.0"
RHO_CP = 1.2 * 1005.0  # J/m³K
PSYCHROMETRIC = 0.0665  # kPa/K
MAX_STEP_SECONDS = 120.0  # límite de estabilidad de RK4 con ventilación máxima ≈ 140 s
PAR_UMOL_PER_J = 4.57  # luz solar


@dataclass(frozen=True, slots=True)
class CropParameters:
    depletion_fraction: float
    max_lai: float
    leaf_area: float  # m²/kg MS
    dry_matter_yield: float
    respiration: float
    harvest_index: float
    product_dry_matter: float
    ec: tuple[float, float]
    ph: tuple[float, float]

    @classmethod
    def from_profile(cls, crop: CropProfile) -> Self:
        root, growth = crop.root_zone, crop.growth
        return cls(
            depletion_fraction=root.depletion_fraction.value,
            max_lai=growth.max_leaf_area_index.value,
            leaf_area=growth.leaf_area_per_dry_matter.value,
            dry_matter_yield=growth.dry_matter_yield.value,
            respiration=growth.maintenance_respiration.value,
            harvest_index=growth.harvest_index.value,
            product_dry_matter=growth.product_dry_matter.value,
            ec=(root.ec.min, root.ec.max),
            ph=(root.ph.min, root.ph.max),
        )

    @property
    def transplant_biomass(self) -> float:
        """Biomasa (kg MS/m²) que da un índice foliar de 0,3 tras el trasplante."""
        return 0.3 / self.leaf_area

    def lai(self, biomass: float) -> float:
        return max(0.05, min(self.max_lai, self.leaf_area * biomass))

    def fresh_yield(self, biomass: float) -> float:
        """Cosecha potencial, kg frescos/m²."""
        return biomass * self.harvest_index / self.product_dry_matter


@dataclass(frozen=True, slots=True)
class Structure:
    height: float = 4.0
    heat_capacity: float = 3.0e4  # J/m²K: aire, estructura y dosel
    substrate_heat_capacity: float = 4.5e4
    cover_u: float = 6.0  # W/m²K
    cover_ratio: float = 1.6
    transmissivity: float = 0.60
    absorptivity: float = 0.80
    substrate_exchange: float = 8.0
    leakage_ach: float = 0.5
    window_ach_per_wind: float = 10.0
    fan_ach: float = 40.0
    heating_power: float = 150.0  # W/m² térmicos
    cooling_power: float = 250.0
    lamp_power: float = 60.0
    lamp_umol_per_j: float = 2.5
    substrate_volume: float = 15.0  # L/m²
    container_capacity: float = 0.60
    wilting_point: float = 0.15
    drain_seconds: float = 900.0
    drip_rate: float = 6.0 / 3600  # L/m²s
    feed_ec: float | None = None  # None: centro del rango del cultivo
    raw_water_ec: float = 0.5
    uptake_ratio: float = 0.8  # concentración absorbida / EC de la solución nutritiva
    ph_drift: float = 0.10 / 86400  # deriva alcalina, pH/s
    acid_rate: float = 1.2 / 3600  # pH/s con dosificación activa
    tank_volume: float = 20.0  # L/m²
    tank_refill_seconds: float = 6 * 3600.0


class State(NamedTuple):
    air: float  # °C
    vapour: float  # kg/m³
    co2: float  # kg/m³
    root: float  # °C
    water: float  # L/m²
    salt: float  # mS/cm·L/m²
    ph: float
    biomass: float  # kg MS/m²
    tank: float  # L/m²


class Inputs(NamedTuple):
    irrigation: float = 0.0
    fan: float = 0.0
    heating: float = 0.0
    cooling: float = 0.0
    lighting: float = 0.0
    nutrient_dosing: float = 0.0
    ph_dosing: float = 0.0
    window: float = 0.0
    co2_injection: float = 0.0  # kg/m²s; solo escenarios del gemelo


class Outdoor(NamedTuple):
    temperature: float
    vapour: float
    radiation: float
    wind: float

    @classmethod
    def from_humidity(cls, temperature: float, humidity_pct: float, radiation: float, wind: float) -> Self:
        return cls(temperature, vapour_density(temperature, humidity_pct), radiation, wind)


class Fluxes(NamedTuple):
    transpiration: float  # kg/m²s
    irrigation: float
    drainage: float
    fog: float
    latent: float  # W/m²
    solar: float
    heating: float
    ventilation: float
    losses: float
    to_substrate: float
    lamps: float
    photosynthesis: float  # kg CO2/m²s
    growth: float  # kg MS/m²s
    nutrients: float  # mS/cm·L/m²s aportados
    water_stress: float  # Ks: 1 sin estrés, 0 estrés total


def water_stress(water: float, crop: CropParameters, s: Structure) -> float:
    available = s.container_capacity - s.wilting_point
    theta = water / s.substrate_volume
    return max(0.0, min(1.0, (theta - s.wilting_point) / ((1 - crop.depletion_fraction) * available)))


def _range_factor(value: float, limits: tuple[float, float], tolerance: float) -> float:
    """1 dentro del rango; baja linealmente hasta 0,5 a `tolerance` de distancia. Hipótesis."""
    outside = max(limits[0] - value, value - limits[1], 0.0)
    return max(0.5, 1 - 0.5 * outside / tolerance)


def _derivatives(
    x: State, u: Inputs, w: Outdoor, crop: CropParameters, s: Structure
) -> tuple[tuple[float, ...], Fluxes]:
    t, vapour, co2, root, water, salt, ph, biomass, tank = x
    lai = crop.lai(biomass)
    intercepted = 1 - math.exp(-0.7 * lai)
    lamps = u.lighting * s.lamp_power
    radiation = s.transmissivity * w.radiation
    light = radiation + 0.5 * lamps  # la mitad de la potencia de lámpara llega como radiación
    saturation = saturation_pressure(t)
    deficit = max(0.0, saturation - vapour * VAPOUR_GAS_CONSTANT * (t + 273.15) / 1000)
    ks = water_stress(water, crop, s)

    # Transpiración: Penman-Monteith de hoja grande
    slope = 4098 * saturation / (t + 237.3) ** 2
    aerodynamic = 200 / (2 * lai)
    canopy = (100 + 1400 * math.exp(-light / 60)) / lai / max(ks, 0.02)
    latent = (slope * 0.8 * intercepted * light + RHO_CP * deficit / aerodynamic) / (
        slope + PSYCHROMETRIC * (1 + canopy / aerodynamic)
    )
    transpiration = latent / LATENT_HEAT

    ach = s.leakage_ach + u.window * s.window_ach_per_wind * w.wind + u.fan * s.fan_ach
    exchange = ach * s.height / 3600
    supply = min(1.0, max(0.0, tank / 0.5))  # el depósito vacío corta el caudal
    humidity = vapour / saturation_density(t)
    fog = u.cooling * supply * s.cooling_power / LATENT_HEAT * max(0.0, min(1.0, (0.95 - humidity) / 0.15))
    solar = s.absorptivity * radiation
    heating = u.heating * s.heating_power
    ventilation = exchange * RHO_CP * (t - w.temperature)
    losses = s.cover_u * s.cover_ratio * (t - w.temperature)
    to_substrate = s.substrate_exchange * (t - root)
    cover = (t + 2 * w.temperature) / 3
    condensation = 0.003 * s.cover_ratio * max(0.0, vapour - saturation_density(cover))

    # Fotosíntesis: hipérbola luz × CO2, limitada por agua o nutrientes
    ec = salt / max(water, 0.1)
    par = 0.5 * radiation + u.lighting * s.lamp_power * s.lamp_umol_per_j / PAR_UMOL_PER_J
    by_light = 12.8e-9 * par
    by_co2 = max(0.0, -5.11e-6 * t * t + 2.30e-4 * t - 6.29e-4) * max(0.0, co2 - 5.2e-5)
    limiting = min(ks, _range_factor(ec, crop.ec, 3.0) * _range_factor(ph, crop.ph, 1.5))
    total = by_light + by_co2
    photosynthesis = limiting * intercepted * by_light * by_co2 / total if total > 0 else 0.0
    respiration = crop.respiration * biomass * 2 ** ((t - 25) / 10)
    growth = crop.dry_matter_yield * photosynthesis - respiration

    feed = s.feed_ec if s.feed_ec is not None else sum(crop.ec) / 2
    irrigation = u.irrigation * supply * s.drip_rate
    irrigation_ec = s.raw_water_ec + u.nutrient_dosing * max(0.0, feed - s.raw_water_ec)
    drainage = max(0.0, water - s.container_capacity * s.substrate_volume) / s.drain_seconds
    uptake_ec = min(ec, s.uptake_ratio * feed)

    fluxes = Fluxes(
        transpiration, irrigation, drainage, fog, latent, solar, heating, ventilation, losses,
        to_substrate, lamps, photosynthesis, growth, irrigation * irrigation_ec, ks,
    )  # fmt: skip
    return (
        (solar + heating + lamps - fog * LATENT_HEAT - ventilation - losses - to_substrate - latent)
        / s.heat_capacity,
        (transpiration + fog - condensation - exchange * (vapour - w.vapour)) / s.height,
        (respiration * 44 / 30 + u.co2_injection - photosynthesis - exchange * (co2 - 420 * CO2_KG_PER_PPM))
        / s.height,
        to_substrate / s.substrate_heat_capacity,
        irrigation - transpiration - drainage,
        irrigation * irrigation_ec - transpiration * uptake_ec - drainage * ec,
        s.ph_drift - u.ph_dosing * s.acid_rate,
        growth,
        (0.95 * s.tank_volume - tank) / s.tank_refill_seconds - irrigation - fog,
    ), fluxes


def step(
    x: State, u: Inputs, w: Outdoor, crop: CropParameters, s: Structure, dt: float
) -> tuple[State, Fluxes]:
    """Un paso RK4 con entradas constantes. Devuelve el estado y los flujos medios del paso."""
    if not 0 < dt <= MAX_STEP_SECONDS:
        raise ValueError(f"Paso de integración fuera de rango: {dt} s")
    k1, f1 = _derivatives(x, u, w, crop, s)
    k2, f2 = _derivatives(State._make(a + dt / 2 * k for a, k in zip(x, k1, strict=True)), u, w, crop, s)
    k3, f3 = _derivatives(State._make(a + dt / 2 * k for a, k in zip(x, k2, strict=True)), u, w, crop, s)
    k4, f4 = _derivatives(State._make(a + dt * k for a, k in zip(x, k3, strict=True)), u, w, crop, s)
    state = State._make(
        a + dt / 6 * (p + 2 * q + 2 * r + v) for a, p, q, r, v in zip(x, k1, k2, k3, k4, strict=True)
    )
    fluxes = Fluxes._make((a + 2 * b + 2 * c + d) / 6 for a, b, c, d in zip(f1, f2, f3, f4, strict=True))
    return state, fluxes


def initial_state(
    crop: CropParameters,
    s: Structure,
    *,
    air: float = 20.0,
    moisture: float = 0.55,
    biomass: float | None = None,
) -> State:
    water = moisture * s.substrate_volume
    feed = s.feed_ec if s.feed_ec is not None else sum(crop.ec) / 2
    return State(
        air=air,
        vapour=vapour_density(air, 70),
        co2=420 * CO2_KG_PER_PPM,
        root=air,
        water=water,
        salt=water * feed,
        ph=sum(crop.ph) / 2,
        biomass=crop.transplant_biomass if biomass is None else biomass,
        tank=0.95 * s.tank_volume,
    )
