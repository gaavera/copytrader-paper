"""Arma el brief de una instalación: los hechos que un texto puede afirmar, y ninguno más.

El módulo `biosphere.intelligence.narrative` define la puerta —qué se puede decir y cómo se
comprueba—; esta es la parte que la llena con lo que de verdad hay en la base de datos. Está aquí y
no en `intelligence` porque necesita leer sensores, estimaciones y recomendaciones, y la capa de
inteligencia no conoce ni la base de datos ni la automatización.

Cada hecho sale de una lectura con su sensor o de una estimación con su modelo, y arrastra su
procedencia. Una lectura que el control de calidad ha marcado como dudosa **no entra**: explicar algo
a partir de una lectura que el propio sistema desconfía sería dar por bueno lo que no lo es.
"""

from collections.abc import Mapping, Sequence

from biosphere.automation.advice import Recommendation
from biosphere.core.provenance import Provenance
from biosphere.core.variables import VARIABLES, Variable
from biosphere.intelligence.narrative import Brief, Fact

#: Qué estimaciones del motor se cuentan, con su unidad y cómo se dicen.
ESTIMATES: dict[str, tuple[str, str]] = {
    "water_stress": ("", "Holgura hídrica del cultivo, de 0 (seco) a 1 (sin estrés)"),
    "transpiration": ("L/m²/día", "El dosel transpira"),
    "biomass": ("g MS/m²", "Materia seca acumulada por el cultivo"),
    "fungal": ("", "Índice de riesgo fúngico, de 0 a 1"),
}


def brief_for(
    name: str,
    values: Mapping[Variable, float | None],
    provenances: Mapping[Variable, Provenance],
    sources: Mapping[Variable, str],
    estimates: Mapping[str, float],
    recommendations: Sequence[Recommendation],
) -> Brief | None:
    """El brief del invernadero, o `None` si no hay nada con respaldo que contar.

    Devolver `None` es una respuesta legítima y frecuente: con el motor parado o sin sensores al día
    no hay hechos, y un texto sin hechos no se publica. Rellenar el hueco con generalidades sería
    justo lo que este módulo existe para impedir.
    """
    facts: list[Fact] = []
    for variable, value in values.items():
        if value is None:
            continue
        spec = VARIABLES[variable]
        facts.append(
            Fact(
                text=f"{spec.label} medida ahora",
                value=value,
                unit=spec.unit,
                provenance=provenances.get(variable, Provenance.SIMULATED),
                source=sources.get(variable, "sensor sin identificar"),
                variable=variable,
            )
        )
    for quantity, value in estimates.items():
        if quantity not in ESTIMATES:
            continue
        unit, text = ESTIMATES[quantity]
        facts.append(
            Fact(
                text=text,
                value=value,
                unit=unit,
                provenance=Provenance.ESTIMATED,
                source="modelo de invernadero",
            )
        )
    for recommendation in recommendations:
        # La recomendación entra como hecho **con su evidencia**, no como orden: el texto puede
        # contar que el sistema la propone, y quien la ejecute pasa por el control con autorización.
        if recommendation.level is None:
            continue
        facts.append(
            Fact(
                text=f"El asistente propone: {recommendation.problem.lower()}. {recommendation.evidence}",
                value=recommendation.level,
                unit="",
                provenance=Provenance.ESTIMATED,
                source=f"regla «{recommendation.key}», confianza {recommendation.confidence}",
                variable=recommendation.variable,
            )
        )
    if not facts:
        return None
    return Brief(title=f"Estado de {name}", facts=facts)
