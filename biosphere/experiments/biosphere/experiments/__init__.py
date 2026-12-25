"""Experimentos computacionales: barridos de parámetros reproducibles, sin API ni base de datos.

Para usarlo desde un guion o un cuaderno:

    from biosphere.experiments import Sweep, save

    def correr(parametros):
        return {"crecimiento": ...}

    resultado = Sweep("efecto-del-riego", correr, {"riego": [4, 6, 8]}).run()
    save(resultado, Path("resultados"))

Lo que se guarda incluye la versión del modelo, la marca de tiempo, la semilla y todos los
parámetros: un resultado que no se puede repetir no es un resultado.
"""

from biosphere.experiments.design import Analysis, Assignment, Design, DesignError, analyse
from biosphere.experiments.report import Protocol, Report, run
from biosphere.experiments.sweep import Point, Sweep, SweepResult, save

__all__ = [
    "Analysis",
    "Assignment",
    "Design",
    "DesignError",
    "Point",
    "Protocol",
    "Report",
    "Sweep",
    "SweepResult",
    "analyse",
    "run",
    "save",
]
