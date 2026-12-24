"""Aire húmedo. Temperaturas en °C, presiones en kPa, densidades en kg/m³."""

import math

LATENT_HEAT = 2.45e6  # J/kg
VAPOUR_GAS_CONSTANT = 461.5  # J/kg·K
CO2_KG_PER_PPM = 1.83e-6  # kg/m³ por ppm a ~20 °C


def saturation_pressure(t: float) -> float:
    """FAO-56, ecuación 11."""
    return 0.6108 * math.exp(17.27 * t / (t + 237.3))


def saturation_density(t: float) -> float:
    return saturation_pressure(t) * 1000 / (VAPOUR_GAS_CONSTANT * (t + 273.15))


def vapour_density(t: float, relative_humidity_pct: float) -> float:
    return relative_humidity_pct / 100 * saturation_density(t)


def relative_humidity(t: float, density: float) -> float:
    return 100 * density / saturation_density(t)


def vapour_pressure_deficit(t: float, relative_humidity_pct: float) -> float:
    return saturation_pressure(t) * max(0.0, 1 - relative_humidity_pct / 100)
