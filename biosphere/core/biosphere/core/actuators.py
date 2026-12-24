"""Catálogo de actuadores y modos de funcionamiento."""

from dataclasses import dataclass
from enum import StrEnum


class DeviceMode(StrEnum):
    SIMULATED = "simulated"
    HARDWARE = "hardware"


class ControlMode(StrEnum):
    MANUAL = "manual"
    AUTOMATIC = "automatic"
    ASSISTED = "assisted"


class ActuatorType(StrEnum):
    IRRIGATION = "irrigation"
    FAN = "fan"
    HEATING = "heating"
    COOLING = "cooling"
    LIGHTING = "lighting"
    NUTRIENT_DOSING = "nutrient_dosing"
    PH_DOSING = "ph_dosing"
    WINDOW = "window"


@dataclass(frozen=True, slots=True)
class ActuatorSpec:
    label: str
    #: Potencia ELÉCTRICA nominal por m² de suelo. Valores de demostración. La energía
    #: térmica de la calefacción se contabiliza aparte, en el balance térmico.
    electric_w_m2: float
    #: False: válvulas y relés que solo admiten 0 % o 100 %.
    modulating: bool


ACTUATORS: dict[ActuatorType, ActuatorSpec] = {
    ActuatorType.IRRIGATION: ActuatorSpec("Sistema de riego", 2.0, False),
    ActuatorType.FAN: ActuatorSpec("Ventilación forzada", 6.0, True),
    ActuatorType.HEATING: ActuatorSpec("Calefacción", 1.0, True),
    ActuatorType.COOLING: ActuatorSpec("Refrigeración evaporativa", 3.0, True),
    ActuatorType.LIGHTING: ActuatorSpec("Iluminación artificial", 60.0, True),
    ActuatorType.NUTRIENT_DOSING: ActuatorSpec("Dosificación de nutrientes", 0.2, False),
    ActuatorType.PH_DOSING: ActuatorSpec("Regulación de pH", 0.2, False),
    ActuatorType.WINDOW: ActuatorSpec("Ventanas automatizadas", 0.1, True),
}
