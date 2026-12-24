"""Procedencia de cada valor: la barrera entre lo medido y lo calculado."""

from enum import StrEnum


class Provenance(StrEnum):
    MEASURED = "measured"  # lectura de un sensor físico
    SIMULATED = "simulated"  # lectura de un sensor virtual
    ESTIMATED = "estimated"  # estado actual inferido por un modelo
    PREDICTED = "predicted"  # valor futuro calculado por un modelo


#: Únicas procedencias admisibles para una lectura de sensor.
OBSERVATIONAL = frozenset({Provenance.MEASURED, Provenance.SIMULATED})


class Quality(StrEnum):
    GOOD = "good"
    SUSPECT = "suspect"  # posible anomalía o deriva; no usar para control sin contraste
    BAD = "bad"  # fuera de rango físico o sensor averiado
