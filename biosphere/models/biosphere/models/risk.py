"""Índices de riesgo ambiental (0 a 1). Ninguno es un diagnóstico."""

import math

WET_HUMIDITY = 90.0  # %, sustituto de la humectación foliar
HOURS_TO_FULL_RISK = 12.0


def fungal_temperature_response(t: float) -> float:
    """1 entre 18 y 23 °C (óptimo de Botrytis en tomate, NCSU-BOTRYTIS) y decae fuera."""
    distance = max(18 - t, t - 23, 0.0)
    return math.exp(-((distance / 6) ** 2))


def advance_fungal_index(index: float, t: float, humidity: float, dt: float) -> float:
    """Se acumula con aire casi saturado y se relaja al secarse. Hipótesis sin calibrar."""
    rate = 1 / (HOURS_TO_FULL_RISK * 3600)
    if humidity >= WET_HUMIDITY:
        return min(1.0, index + dt * rate * fungal_temperature_response(t))
    return index * math.exp(-dt * rate)
