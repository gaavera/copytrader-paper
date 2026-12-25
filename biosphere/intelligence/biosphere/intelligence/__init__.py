"""Modelos aprendidos de datos, y lo que hace falta para no engañarse con ellos.

Lo primero que hay aquí no es un modelo: es la forma de juzgarlo. Ver `evaluation.py`.
"""

from biosphere.intelligence.evaluation import (
    Evaluation,
    EvaluationError,
    Score,
    Split,
    climatology,
    evaluate,
    group_split,
    persistence,
    score,
    skill,
    temporal_split,
)

__all__ = [
    "Evaluation",
    "EvaluationError",
    "Score",
    "Split",
    "climatology",
    "evaluate",
    "group_split",
    "persistence",
    "score",
    "skill",
    "temporal_split",
]
