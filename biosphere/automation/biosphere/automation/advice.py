"""Recomendaciones deterministas: cada una sale de una regla y cita las lecturas que la activan."""

from collections.abc import Mapping
from typing import Literal

from biosphere.automation.controller import Outside, Values
from biosphere.automation.settings import Setpoints
from biosphere.core.actuators import ACTUATORS, ActuatorType
from biosphere.core.crops import CropProfile
from biosphere.core.variables import Variable as V
from pydantic import BaseModel

Priority = Literal["high", "medium", "low"]


class Recommendation(BaseModel):
    key: str
    problem: str
    variable: V | None
    evidence: str
    action: str
    priority: Priority
    impact: str
    confidence: Literal["high", "medium", "low"]
    confidence_reason: str
    saving: str | None = None  # None: no cuantificado
    actuator: ActuatorType | None = None
    level: float | None = None


def _n(x: float, digits: int = 1) -> str:
    return f"{x:.{digits}f}".replace(".", ",")


def recommend(
    values: Values,
    outside: Outside,
    levels: Mapping[ActuatorType, float],
    crop: CropProfile,
    sp: Setpoints,
    *,
    fungal_index: float,
    water_stress: float,
    area_m2: float,
    is_day: bool,
) -> list[Recommendation]:
    out: list[Recommendation] = []
    measured = "Lectura directa del sensor y regla agronómica"

    moisture = values[V.SUBSTRATE_MOISTURE]
    if moisture is not None and moisture < sp.moisture_start and levels[ActuatorType.IRRIGATION] == 0:
        out.append(Recommendation(
            key="irrigate", problem="El sustrato se está secando", variable=V.SUBSTRATE_MOISTURE,
            evidence=f"Humedad del {_n(moisture)} %; el riego se recomienda por debajo del {_n(sp.moisture_start)} %",
            action="Iniciar un ciclo de riego", priority="high" if water_stress < 1 else "medium",
            impact="Evita que la transpiración y el crecimiento se frenen", confidence="high",
            confidence_reason=measured, actuator=ActuatorType.IRRIGATION, level=1,
        ))  # fmt: skip

    t = values[V.AIR_TEMPERATURE]
    target = crop.climate.temperature_day if is_day else crop.climate.temperature_night
    if t is not None and t > target.max + 1:
        useful = outside.temperature < t - 1
        out.append(Recommendation(
            key="hot", problem="Temperatura por encima del rango del cultivo", variable=V.AIR_TEMPERATURE,
            evidence=f"{_n(t)} °C dentro y {_n(outside.temperature)} °C fuera; máximo recomendado, {_n(target.max, 0)} °C",
            action="Aumentar la ventilación" if useful else "Usar refrigeración evaporativa: ventilar no enfriaría",
            priority="high" if t > target.max + 4 else "medium",
            impact="Reduce el estrés térmico y la caída de fotosíntesis", confidence="high",
            confidence_reason=measured,
            actuator=ActuatorType.WINDOW if useful else ActuatorType.COOLING, level=0.8 if useful else 0.6,
        ))  # fmt: skip
    if t is not None and t < target.min - 1:
        out.append(Recommendation(
            key="cold", problem="Temperatura por debajo del rango del cultivo", variable=V.AIR_TEMPERATURE,
            evidence=f"{_n(t)} °C; mínimo recomendado, {_n(target.min, 0)} °C",
            action="Aumentar la calefacción y cerrar ventanas", priority="high",
            impact="Evita frenar el desarrollo y el cuajado", confidence="high", confidence_reason=measured,
            actuator=ActuatorType.HEATING, level=0.6,
        ))  # fmt: skip

    humidity = values[V.RELATIVE_HUMIDITY]
    if fungal_index >= 0.35 and humidity is not None:
        out.append(Recommendation(
            key="fungal", problem="Condiciones favorables para hongos", variable=V.RELATIVE_HUMIDITY,
            evidence=f"Índice de riesgo ambiental de {_n(fungal_index, 2)} sobre 1; humedad actual del {_n(humidity, 0)} %",
            action="Ventilar, con un aporte de calor si fuera está húmedo, para secar el follaje",
            priority="high" if fungal_index > 0.7 else "medium",
            impact="Acorta las horas de hoja mojada. No implica que exista enfermedad", confidence="medium",
            confidence_reason="Índice ambiental sin calibrar; no hay sensor de hoja mojada",
            actuator=ActuatorType.WINDOW, level=0.3,
        ))  # fmt: skip

    par, lamp = values[V.PAR], levels[ActuatorType.LIGHTING]
    if lamp > 0 and outside.radiation > 350:
        kw = lamp * ACTUATORS[ActuatorType.LIGHTING].electric_w_m2 * area_m2 / 1000
        out.append(Recommendation(
            key="lamps", problem="Iluminación encendida con radiación solar suficiente", variable=V.PAR,
            evidence=f"Radiación exterior de {_n(outside.radiation, 0)} W/m²"
            + (f" y {_n(par, 0)} µmol/m²/s en el cultivo" if par is not None else ""),
            action="Apagar la iluminación artificial", priority="medium",
            impact="Reduce consumo con poca pérdida de fotosíntesis", confidence="high",
            confidence_reason=measured, saving=f"{_n(kw)} kWh por cada hora apagada",
            actuator=ActuatorType.LIGHTING, level=0,
        ))  # fmt: skip

    ec, ph = values[V.EC], values[V.PH]
    if ec is not None and ec > sp.ec[1]:
        out.append(Recommendation(
            key="salty", problem="Acumulación de sales en el sustrato", variable=V.EC,
            evidence=f"EC de {_n(ec, 2)} mS/cm; máximo del cultivo, {_n(sp.ec[1])}",
            action="Regar sin fertilizante hasta provocar drenaje", priority="medium",
            impact="Recupera la absorción de agua y ahorra fertilizante", confidence="medium",
            confidence_reason="La EC mide sales totales, no qué nutriente sobra",
            actuator=ActuatorType.IRRIGATION, level=1,
        ))  # fmt: skip
    if ec is not None and ec < sp.ec[0]:
        out.append(Recommendation(
            key="dilute", problem="Solución nutritiva demasiado diluida", variable=V.EC,
            evidence=f"EC de {_n(ec, 2)} mS/cm; mínimo del cultivo, {_n(sp.ec[0])}",
            action="Activar la dosificación en el próximo riego", priority="medium",
            impact="Evita limitar el crecimiento por nutrición", confidence="medium",
            confidence_reason="La EC mide sales totales, no qué nutriente falta",
        ))  # fmt: skip
    if ph is not None and not sp.ph[0] <= ph <= sp.ph[1]:
        high = ph > sp.ph[1]
        out.append(Recommendation(
            key="ph", problem=f"pH {'alto' if high else 'bajo'} en la solución", variable=V.PH,
            evidence=f"pH {_n(ph, 2)}; rango del cultivo de {_n(sp.ph[0])} a {_n(sp.ph[1])}",
            action="Dosificar ácido en pulsos cortos" if high else "Suspender la dosificación de ácido",
            priority="medium", impact="Mantiene disponibles los micronutrientes", confidence="high",
            confidence_reason=measured, actuator=ActuatorType.PH_DOSING if high else None,
            level=1 if high else None,
        ))  # fmt: skip

    missing = [v for v in V if values[v] is None]
    if missing:
        out.append(Recommendation(
            key="sensors", problem="Hay sensores sin lectura fiable", variable=missing[0],
            evidence=f"{len(missing)} variable(s) sin dato válido; sus lazos están en posición segura",
            action="Revisar los sensores en Dispositivos", priority="high",
            impact="Recupera el control automático de esos lazos", confidence="high",
            confidence_reason="Control de calidad de las lecturas",
        ))  # fmt: skip
    order = {"high": 0, "medium": 1, "low": 2}
    return sorted(out, key=lambda r: order[r.priority])
