"""Protocolo e informe: lo que se decide antes, lo que sale después, y cómo repetirlo.

El **protocolo** se escribe antes de medir: pregunta, diseño, ruido esperado y el efecto más pequeño
que importaría. Si el diseño no puede detectar ese efecto, `run` se niega a empezar: un experimento
sin potencia gasta un ciclo de cultivo para acabar en «no se sabe».

El **informe** lleva una huella: un resumen criptográfico del protocolo, el reparto y las medidas.
Volver a ejecutar con la misma semilla y la misma versión del modelo da la misma huella, y si no la
da es que algo ha cambiado. La fecha queda fuera a propósito: no es parte del resultado.
"""

import hashlib
import json
from collections.abc import Callable, Mapping, Sequence
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

from biosphere.core.provenance import Provenance
from biosphere.experiments.design import Analysis, Assignment, Design, DesignError, analyse

#: Cifras significativas que entran en la huella. Más allá, dos procesadores distintos ya difieren.
FINGERPRINT_DIGITS = 9

type Measure = Callable[[Sequence[Assignment]], Mapping[str, Sequence[float]]]


@dataclass(frozen=True, slots=True)
class Protocol:
    """Lo que se fija antes de medir. Cambiarlo después de ver los datos es otro experimento."""

    question: str
    design: Design
    outcome: str
    unit: str
    sigma: float  # dispersión esperada entre unidades, de un piloto o de la bibliografía
    sigma_source: str
    relevant_effect: float  # la diferencia más pequeña que cambiaría una decisión
    model_version: str
    origin: Provenance = Provenance.SIMULATED
    assumptions: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        if self.relevant_effect <= 0:
            raise DesignError("El efecto relevante debe ser positivo")
        if not self.sigma_source:
            raise DesignError("Hay que decir de dónde sale la dispersión esperada")
        if self.design.seed is None:
            raise DesignError("Sin semilla el sorteo no se puede repetir")

    @property
    def detectable(self) -> float:
        return self.design.minimum_difference(self.sigma)

    @property
    def powered(self) -> bool:
        return self.detectable <= self.relevant_effect


@dataclass(frozen=True, slots=True)
class Report:
    protocol: Protocol
    plan: tuple[Assignment, ...]
    measurements: dict[str, tuple[float, ...]]
    analysis: Analysis

    def record(self) -> dict[str, Any]:
        """Todo lo necesario para rehacer el análisis sin volver a simular."""
        return {
            "protocolo": asdict(self.protocol),
            "reparto": [asdict(assignment) for assignment in self.plan],
            "medidas": {
                unit: [float(f"{value:.{FINGERPRINT_DIGITS}g}") for value in values]
                for unit, values in sorted(self.measurements.items())
            },
        }

    @property
    def fingerprint(self) -> str:
        text = json.dumps(self.record(), sort_keys=True, ensure_ascii=False)
        return hashlib.sha256(text.encode()).hexdigest()[:16]

    def conclusion(self) -> str:
        """Lo que se puede decir, y nada más. No encontrar un efecto no demuestra que no exista."""
        if not self.analysis.defined:
            return "Sin dispersión entre unidades no hay contraste: no se puede concluir nada."
        if self.analysis.significant:
            return "Las diferencias entre tratamientos son mayores de lo que explica el ruido (p < 0,05)."
        return (
            "No se detectan diferencias. Eso no demuestra que no existan: este diseño solo ve las "
            f"mayores de {_number(self.protocol.detectable)} {self.protocol.unit}."
        )

    def markdown(self) -> str:
        protocol, design, analysis = self.protocol, self.protocol.design, self.analysis
        lines = [
            f"# {protocol.question}",
            "",
            f"**Procedencia de los datos:** `{protocol.origin}` · **modelo** {protocol.model_version} · "
            f"**semilla** {design.seed} · **huella** `{self.fingerprint}`",
            "",
        ]
        if protocol.origin is not Provenance.MEASURED:
            lines += [
                "> Experimento en ordenador. Dice qué predice el modelo con estas suposiciones, no qué",
                "> haría un cultivo real.",
                "",
            ]
        lines += [
            "## Protocolo, fijado antes de medir",
            "",
            f"- Bloques completos al azar: {len(design.treatments)} tratamientos × {len(design.blocks)} "
            f"bloques, {design.replicates} unidades por tratamiento.",
            f"- Dispersión esperada: {_number(protocol.sigma)} {protocol.unit} ({protocol.sigma_source}).",
            f"- Efecto que importaría: {_number(protocol.relevant_effect)} {protocol.unit}. "
            f"Detectable con potencia del 80 %: {_number(protocol.detectable)} {protocol.unit}.",
            *(f"- Suposición: {assumption}" for assumption in protocol.assumptions),
            "",
            "## Resultado",
            "",
            f"| Tratamiento | {protocol.outcome} ({protocol.unit}) | Unidades | Submuestras |",
            "|---|---|---|---|",
            *(
                f"| {name} | {_number(analysis.treatment_means[name])} | {analysis.replicates[name]} | "
                f"{analysis.subsamples[name]} |"
                for name in design.treatments
            ),
            "",
        ]
        if analysis.defined:
            lines += [
                f"F = {_number(analysis.f_statistic)} con {len(design.treatments) - 1} y "
                f"{analysis.degrees_of_freedom} grados de libertad, p {_probability(analysis.p_value)}.",
                "",
            ]
            reference = design.treatments[0]
            for name in design.treatments[1:]:
                low, high = analysis.interval(name, reference)
                lines.append(
                    f"- {name} − {reference}: {_number(analysis.difference(name, reference))} "
                    f"{protocol.unit}, intervalo del 95 % de {_number(low)} a {_number(high)}."
                )
            lines.append("")
        lines += [self.conclusion(), ""]
        return "\n".join(lines)

    def save(self, directory: Path, name: str) -> tuple[Path, Path]:
        """Escribe el informe legible y los datos con los que se rehace."""
        directory.mkdir(parents=True, exist_ok=True)
        text, data = directory / f"{name}.md", directory / f"{name}.json"
        text.write_text(self.markdown(), encoding="utf-8")
        payload = {"huella": self.fingerprint, **self.record()}
        data.write_text(json.dumps(payload, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        return text, data


def run(protocol: Protocol, measure: Measure) -> Report:
    """Ejecuta el protocolo de principio a fin, o se niega si no podría contestar la pregunta."""
    if not protocol.powered:
        raise DesignError(
            f"El diseño solo detecta {_number(protocol.detectable)} {protocol.unit} y el efecto que "
            f"importa es {_number(protocol.relevant_effect)}: hacen falta más bloques"
        )
    plan = tuple(protocol.design.allocate())
    measurements = {unit: tuple(values) for unit, values in measure(plan).items()}
    return Report(protocol, plan, measurements, analyse(measurements, plan))


def _number(value: float) -> str:
    return f"{value:.3g}".replace(".", ",")


def _probability(value: float) -> str:
    """Trae su propio signo: con p por debajo del umbral, «< 0,001» y no «= < 0,001»."""
    return "< 0,001" if value < 0.001 else f"= {value:.3f}".replace(".", ",")
