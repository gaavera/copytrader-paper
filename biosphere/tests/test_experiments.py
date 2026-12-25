"""El barrido de parámetros: combinaciones, paralelismo y procedencia guardada."""

import csv
import json
from collections.abc import Mapping
from pathlib import Path
from typing import Any

import pytest
from biosphere.experiments import Sweep, save


def cuadrado(parameters: Mapping[str, Any]) -> dict[str, float]:
    return {"y": float(parameters["a"]) ** 2 + float(parameters["b"])}


def test_sweep_covers_the_whole_grid_and_keeps_fixed_values() -> None:
    sweep = Sweep("prueba", cuadrado, {"a": [1, 2, 3], "b": [0, 10]}, fixed={"nota": "fija"})
    result = sweep.run()
    assert len(result.points) == 6
    assert {tuple(sorted(p.parameters.items())) for p in result.points} == {
        (("a", a), ("b", b), ("nota", "fija")) for a in (1, 2, 3) for b in (0, 10)
    }
    assert result.best("y").outputs["y"] == 19
    assert result.best("y", maximise=False).outputs["y"] == 1


def test_parallel_and_serial_agree() -> None:
    sweep = Sweep("paralelo", cuadrado, {"a": [1, 2, 3, 4], "b": [1]})
    assert sweep.run(workers=2).rows() == sweep.run().rows()


def test_an_empty_grid_is_an_error() -> None:
    for grid in ({}, {"a": []}):
        with pytest.raises(ValueError, match="al menos"):
            Sweep("vacio", cuadrado, grid).combinations()


def test_saved_results_are_reproducible(tmp_path: Path) -> None:
    result = Sweep("guardado", cuadrado, {"a": [2], "b": [5]}, seed=7).run()
    data, meta = save(result, tmp_path / "salida")
    rows = list(csv.DictReader(data.open(encoding="utf-8")))
    assert rows == [{"a": "2", "b": "5", "y": "9.0"}]
    registro = json.loads(meta.read_text("utf-8"))
    assert registro["semilla"] == 7
    assert registro["casos"] == 1
    assert registro["datos"] == data.name
    assert registro["fecha"].startswith(str(result.started.year))
