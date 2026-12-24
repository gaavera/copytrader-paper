"""Catálogo de variables medibles: unidad y rango del instrumento."""

from dataclasses import dataclass
from enum import StrEnum


class Variable(StrEnum):
    AIR_TEMPERATURE = "air_temperature"
    RELATIVE_HUMIDITY = "relative_humidity"
    ILLUMINANCE = "illuminance"
    PAR = "par"
    CO2 = "co2"
    PH = "ph"
    EC = "ec"
    SUBSTRATE_MOISTURE = "substrate_moisture"
    ROOT_TEMPERATURE = "root_temperature"
    TANK_LEVEL = "tank_level"


@dataclass(frozen=True, slots=True)
class VariableSpec:
    label: str
    unit: str
    #: Rango de medida del instrumento virtual. Fuera de él la lectura es inválida;
    #: no es el rango óptimo del cultivo, que vive en el perfil de cada cultivo.
    minimum: float
    maximum: float
    sampling_seconds: int


VARIABLES: dict[Variable, VariableSpec] = {
    Variable.AIR_TEMPERATURE: VariableSpec("Temperatura ambiental", "°C", -20, 60, 60),
    Variable.RELATIVE_HUMIDITY: VariableSpec("Humedad relativa", "%", 0, 100, 60),
    Variable.ILLUMINANCE: VariableSpec("Intensidad luminosa", "lux", 0, 150_000, 60),
    Variable.PAR: VariableSpec("Radiación fotosintéticamente activa", "µmol/m²/s", 0, 2_500, 60),
    Variable.CO2: VariableSpec("Concentración de CO2", "ppm", 0, 5_000, 60),
    Variable.PH: VariableSpec("Acidez de la solución", "pH", 0, 14, 300),
    Variable.EC: VariableSpec("Conductividad eléctrica", "mS/cm", 0, 20, 300),
    Variable.SUBSTRATE_MOISTURE: VariableSpec("Contenido volumétrico de agua", "%", 0, 100, 300),
    Variable.ROOT_TEMPERATURE: VariableSpec("Temperatura del sustrato", "°C", -10, 60, 300),
    Variable.TANK_LEVEL: VariableSpec("Nivel del depósito", "%", 0, 100, 300),
}
