"""Barrido de parámetros: ejecuta una función sobre todas las combinaciones y guarda el resultado."""

import csv
import json
import platform
from collections.abc import Callable, Mapping, Sequence
from concurrent.futures import ProcessPoolExecutor
from dataclasses import dataclass, field
from datetime import UTC, datetime
from itertools import product
from pathlib import Path
from typing import Any

#: Un caso: parámetros de entrada y salidas numéricas.
type Case = Callable[[Mapping[str, Any]], Mapping[str, float]]


@dataclass(frozen=True, slots=True)
class Point:
    parameters: dict[str, Any]
    outputs: dict[str, float]


@dataclass(frozen=True, slots=True)
class SweepResult:
    name: str
    started: datetime
    seconds: float
    seed: int | None
    points: list[Point]
    metadata: dict[str, str] = field(default_factory=dict)

    @property
    def columns(self) -> list[str]:
        first = self.points[0]
        return [*first.parameters, *first.outputs]

    def rows(self) -> list[dict[str, Any]]:
        return [{**point.parameters, **point.outputs} for point in self.points]

    def best(self, output: str, *, maximise: bool = True) -> Point:
        return max(self.points, key=lambda p: p.outputs[output] * (1 if maximise else -1))


def _run_case(job: tuple[Case, dict[str, Any]]) -> Point:
    case, parameters = job
    return Point(parameters, dict(case(parameters)))


@dataclass(frozen=True, slots=True)
class Sweep:
    """Todas las combinaciones de los valores dados, en paralelo si se pide.

    `case` debe ser una función de módulo, no una lambda, si se usan varios procesos: hay que poder
    enviarla a otro intérprete.
    """

    name: str
    case: Case
    grid: Mapping[str, Sequence[Any]]
    seed: int | None = None
    fixed: Mapping[str, Any] = field(default_factory=dict)

    def combinations(self) -> list[dict[str, Any]]:
        names = list(self.grid)
        if not names or any(len(values) == 0 for values in self.grid.values()):
            raise ValueError("El barrido necesita al menos un parámetro con al menos un valor")
        return [
            dict(zip(names, values, strict=True)) | dict(self.fixed)
            for values in product(*self.grid.values())
        ]

    def run(self, *, workers: int = 1) -> SweepResult:
        cases = self.combinations()
        started = datetime.now(UTC)
        clock = datetime.now(UTC)
        jobs = [(self.case, parameters) for parameters in cases]
        if workers > 1:
            with ProcessPoolExecutor(max_workers=workers) as pool:
                points = list(pool.map(_run_case, jobs))
        else:
            points = [_run_case(job) for job in jobs]
        return SweepResult(
            name=self.name,
            started=started,
            seconds=(datetime.now(UTC) - clock).total_seconds(),
            seed=self.seed,
            points=points,
            metadata={"python": platform.python_version()},
        )


def save(result: SweepResult, directory: Path) -> tuple[Path, Path]:
    """Escribe los datos en CSV y la procedencia en JSON, con el mismo nombre."""
    directory.mkdir(parents=True, exist_ok=True)
    stamp = result.started.strftime("%Y%m%d-%H%M%S")
    data, meta = directory / f"{result.name}-{stamp}.csv", directory / f"{result.name}-{stamp}.json"
    with data.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=result.columns)
        writer.writeheader()
        writer.writerows(result.rows())
    meta.write_text(
        json.dumps(
            {
                **result.metadata,
                "experimento": result.name,
                "fecha": result.started.isoformat(),
                "segundos": round(result.seconds, 3),
                "semilla": result.seed,
                "casos": len(result.points),
                "datos": data.name,
            },
            indent=2,
            ensure_ascii=False,
        )
        + "\n",
        encoding="utf-8",
    )
    return data, meta
