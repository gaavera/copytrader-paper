"""Cinética biológica y transferencia de oxígeno: funciones puras, sin estado ni simulación.

Convenios:

- Concentraciones en g/L (igual a kg/m³). La unidad de tiempo la fijan los parámetros: con
  `mu_max` en 1/h, el resultado sale en 1/h. Solo `kla_stirred_tank` impone la suya (1/s).
- Un **parámetro** imposible (Ks negativa, temperaturas cardinales desordenadas) es un error.
- Una **concentración** ligeramente negativa cuenta como cero: aparece por redondeo en las etapas
  intermedias del integrador y significa «agotado». Un NaN no se oculta: se propaga.

Ecuaciones, explicación y límites: documentation/SCIENTIFIC_MODELS.md, apartado 10.
"""

import math

GAS_CONSTANT = 8.314462618  # J/mol·K
KELVIN = 273.15

#: Intervalo de potencia (W/m³) en el que se cita la correlación de kLa, y su error relativo.
KLA_POWER_RANGE = (500.0, 10_000.0)
KLA_RELATIVE_ERROR = 0.4


def _positive(**parameters: float) -> None:
    for name, value in parameters.items():
        if not (value > 0 and math.isfinite(value)):
            raise ValueError(f"{name} debe ser positivo y finito: {value}")


def _non_negative(**parameters: float) -> None:
    for name, value in parameters.items():
        if not (value >= 0 and math.isfinite(value)):
            raise ValueError(f"{name} no puede ser negativo: {value}")


def _available(concentration: float) -> float:
    return 0.0 if concentration < 0 else concentration


# --- Crecimiento y enzimas ---------------------------------------------------------------


def monod(substrate: float, mu_max: float, ks: float) -> float:
    """Velocidad específica de crecimiento. En S = Ks vale la mitad de la máxima. Empírica."""
    _non_negative(mu_max=mu_max)
    _positive(ks=ks)
    s = _available(substrate)
    return mu_max * s / (ks + s)


def michaelis_menten(
    substrate: float, v_max: float, km: float, *, inhibitor: float = 0.0, ki: float = math.inf
) -> float:
    """Velocidad enzimática, con inhibidor competitivo opcional.

    Tiene la forma de Monod, pero se deduce de un mecanismo (el complejo enzima-sustrato). El
    inhibidor competitivo sube la Km aparente y no cambia la velocidad máxima.
    """
    _non_negative(v_max=v_max)
    _positive(km=km)
    if not ki > 0:
        raise ValueError(f"ki debe ser positivo: {ki}")
    s = _available(substrate)
    return v_max * s / (km * (1 + _available(inhibitor) / ki) + s)


def andrews(substrate: float, mu_max: float, ks: float, ki: float) -> float:
    """Crecimiento inhibido por exceso de sustrato. Máximo en S = √(Ks·Ki)."""
    _non_negative(mu_max=mu_max)
    _positive(ks=ks, ki=ki)
    s = _available(substrate)
    return mu_max * s / (ks + s + s * s / ki)


def product_inhibition(product: float, p_max: float, exponent: float = 1.0) -> float:
    """Factor de 1 a 0 que frena el crecimiento al acumularse producto; en `p_max` se detiene."""
    _positive(p_max=p_max, exponent=exponent)
    remaining = 1 - _available(product) / p_max
    return 0.0 if remaining <= 0 else math.pow(remaining, exponent)


# --- Temperatura -------------------------------------------------------------------------


def arrhenius(temperature: float, activation_energy: float, reference: float) -> float:
    """Factor respecto a la velocidad en `reference` (°C); energía de activación en J/mol.

    Solo crece: no describe la pérdida de actividad por calor. Úsese por debajo del óptimo.
    """
    _non_negative(activation_energy=activation_energy)
    if min(temperature, reference) <= -KELVIN:
        raise ValueError("Temperatura por debajo del cero absoluto")
    inverse = 1 / (reference + KELVIN) - 1 / (temperature + KELVIN)
    return math.exp(activation_energy / GAS_CONSTANT * inverse)


def cardinal_temperature(temperature: float, minimum: float, optimum: float, maximum: float) -> float:
    """Factor de 0 a 1 según las temperaturas mínima, óptima y máxima de crecimiento (°C).

    Exige que el óptimo esté más cerca del máximo que del mínimo, como en los microorganismos: si
    no, la ecuación deja de tener un único máximo.
    """
    if not (minimum < optimum < maximum and optimum > (minimum + maximum) / 2):
        raise ValueError("Se exige mínimo < óptimo < máximo, con el óptimo más cerca del máximo")
    if temperature <= minimum or temperature >= maximum:
        return 0.0
    t, span = temperature, optimum - minimum
    denominator = span * (span * (t - optimum) - (optimum - maximum) * (optimum + minimum - 2 * t))
    return (t - maximum) * (t - minimum) ** 2 / denominator


# --- Rendimientos y producto -------------------------------------------------------------


def substrate_uptake(mu: float, biomass_yield: float, maintenance: float = 0.0) -> float:
    """Consumo específico de sustrato: lo que se convierte en biomasa más el mantenimiento."""
    _positive(biomass_yield=biomass_yield)
    _non_negative(maintenance=maintenance)
    return mu / biomass_yield + maintenance


def luedeking_piret(mu: float, growth_associated: float, non_growth_associated: float) -> float:
    """Formación específica de producto: una parte va con el crecimiento y otra con la biomasa."""
    _non_negative(growth_associated=growth_associated, non_growth_associated=non_growth_associated)
    return growth_associated * mu + non_growth_associated


# --- Oxígeno -----------------------------------------------------------------------------


def oxygen_saturation(temperature: float) -> float:
    """Oxígeno disuelto (mg/L) en agua dulce en equilibrio con aire húmedo a 1 atm.

    Benson y Krause, válida de 0 a 40 °C. Un medio de cultivo, con sales y azúcares, disuelve
    menos: este valor es un límite superior.
    """
    if not 0 <= temperature <= 40:
        raise ValueError(f"Saturación de oxígeno definida de 0 a 40 °C: {temperature}")
    t = temperature + KELVIN
    return math.exp(-139.34411 + 1.575701e5 / t - 6.642308e7 / t**2 + 1.2438e10 / t**3 - 8.621949e11 / t**4)


def oxygen_transfer(kla: float, saturation: float, dissolved: float) -> float:
    """Transferencia de oxígeno. Negativa si el líquido está sobresaturado: el oxígeno sale."""
    _non_negative(kla=kla, saturation=saturation)
    return kla * (saturation - dissolved)


def kla_stirred_tank(power_per_volume: float, gas_velocity: float) -> float:
    """kLa (1/s) en tanque agitado con agua: P/V en W/m³ y velocidad superficial del gas en m/s.

    Correlación empírica con un error del orden del 40 %. Fuera de su intervalo de potencia se
    rechaza: extrapolarla daría un número sin respaldo.
    """
    low, high = KLA_POWER_RANGE
    if not low <= power_per_volume <= high:
        raise ValueError(f"Correlación de kLa válida de {low:g} a {high:g} W/m³: {power_per_volume}")
    _positive(gas_velocity=gas_velocity)
    return 0.026 * math.pow(power_per_volume, 0.4) * math.sqrt(gas_velocity)
