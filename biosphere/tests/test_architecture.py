"""Hace cumplir las reglas de dependencia de documentation/ARCHITECTURE.md."""

import ast
import re

from conftest import ROOT

#: Módulos de BIOSPHERE que cada uno puede importar.
ALLOWED: dict[str, set[str]] = {
    "core": set(),
    "models": {"core"},
    "automation": {"core"},
    "iot": {"core"},
    "simulation": {"core", "models", "automation"},
    "intelligence": {"core", "models"},
    # `experiments` evalúa también modelos aprendidos, y para eso necesita `intelligence`. No hay
    # ciclo: `intelligence` solo importa `core` y `models`, y el experimento tiene que estar aquí
    # porque generar los datos exige `simulation`, que `intelligence` no puede importar. E importa
    # `iot` por el mismo motivo por el que `simulation` importa `automation`: para comparar un
    # detector nuevo contra el control de calidad **que se usa de verdad**, y no contra una imitación
    # escrita en el propio experimento, que siempre saldría peor de lo que es.
    "experiments": {"core", "models", "simulation", "automation", "intelligence", "iot"},
    "database": {"core"},
    "backend": {"core", "models", "automation", "iot", "simulation", "intelligence", "database"},
}


def _imports(source: str) -> set[str]:
    names: set[str] = set()
    for node in ast.walk(ast.parse(source)):
        if isinstance(node, ast.Import):
            names |= {alias.name for alias in node.names}
        elif isinstance(node, ast.ImportFrom) and node.module:
            names |= {node.module} | {f"{node.module}.{alias.name}" for alias in node.names}
    return {n.split(".")[1] for n in names if n.startswith("biosphere.")}


def test_dependency_rules() -> None:
    checked = 0
    for file in ROOT.glob("*/biosphere/*/**/*.py"):
        module = file.relative_to(ROOT).parts[2]
        forbidden = _imports(file.read_text("utf-8")) - ALLOWED[module] - {module}
        assert not forbidden, f"{file.relative_to(ROOT)} no puede importar {forbidden}"
        checked += 1
    assert checked > 5


def test_citations_exist_in_bibliography() -> None:
    documentation = ROOT / "documentation"
    known = set(
        re.findall(r"^- \*\*\[([A-Z0-9-]+)\]\*\*", (documentation / "REFERENCES.md").read_text("utf-8"), re.M)
    )
    assert known
    for file in documentation.glob("*.md"):
        cited = set(re.findall(r"\[([A-Z][A-Z0-9]*-[A-Z0-9-]+)\]", file.read_text("utf-8")))
        assert cited <= known, f"{file.name} cita claves inexistentes: {cited - known}"
    for file in (ROOT / "datasets/crops").glob("*.yaml"):
        cited = set(re.findall(r"source: ([A-Z0-9-]+)", file.read_text("utf-8")))
        assert cited <= known, f"{file.name} cita claves inexistentes: {cited - known}"
