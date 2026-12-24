"""Registro de sistemas biológicos simulables.

El núcleo no conoce el invernadero: conoce fichas. Un sistema nuevo (biorreactor, tratamiento de
aguas, poblaciones) se añade registrando su ficha, sin tocar este archivo ni el motor de
integración.

Reglas que el registro impone, y que no son burocracia: sin ellas no se puede saber si un resultado
sirve para algo.

1. Todo sistema declara versión, estados con unidades y paso máximo de integración.
2. Todo sistema declara sus **limitaciones**: qué no modela y dónde deja de ser válido.
3. Todo sistema dice de dónde salen sus parámetros.

Un registro fallido es un error de arranque, no un aviso: más vale no arrancar que simular con un
sistema mal declarado.
"""

from dataclasses import dataclass, field
from importlib.metadata import entry_points

from biosphere.models.dynamics import StateSpec

ENTRY_POINT_GROUP = "biosphere.systems"


@dataclass(frozen=True, slots=True)
class SystemCard:
    """Ficha de un sistema dinámico: lo que hay que saber antes de creerse un resultado."""

    slug: str
    title: str
    version: str
    summary: str
    states: tuple[StateSpec, ...]
    max_step_seconds: float
    parameters: str
    limitations: tuple[str, ...]
    status: str = "available"  # available | pending
    discipline: str = field(default="")

    def __post_init__(self) -> None:
        if not self.slug.replace("-", "").isalnum() or self.slug != self.slug.lower():
            raise ValueError(f"Identificador de sistema no válido: {self.slug!r}")
        if not self.states:
            raise ValueError(f"El sistema {self.slug!r} no declara estados")
        if any(not spec.unit and spec.name != "ph" for spec in self.states):
            raise ValueError(f"El sistema {self.slug!r} tiene estados sin unidad")
        if self.max_step_seconds <= 0:
            raise ValueError(f"El sistema {self.slug!r} declara un paso máximo no positivo")
        if not self.limitations:
            raise ValueError(f"El sistema {self.slug!r} no declara limitaciones")
        if self.status not in {"available", "pending"}:
            raise ValueError(f"Estado desconocido en {self.slug!r}: {self.status}")


_REGISTRY: dict[str, SystemCard] = {}


def register(card: SystemCard) -> SystemCard:
    """Registra un sistema. Dos sistemas no pueden compartir identificador."""
    existing = _REGISTRY.get(card.slug)
    if existing is not None and existing != card:
        raise ValueError(f"Ya hay un sistema registrado con el identificador {card.slug!r}")
    _REGISTRY[card.slug] = card
    return card


def get(slug: str) -> SystemCard:
    if slug not in _REGISTRY:
        raise KeyError(f"Sistema desconocido: {slug!r}")
    return _REGISTRY[slug]


def systems() -> tuple[SystemCard, ...]:
    """Sistemas registrados, por identificador."""
    return tuple(_REGISTRY[slug] for slug in sorted(_REGISTRY))


def load_plugins() -> tuple[str, ...]:
    """Carga los complementos externos declarados como puntos de entrada.

    Devuelve los nombres cargados. Un complemento que falle hace fallar el arranque: un sistema a
    medio cargar es peor que ninguno.
    """
    loaded = []
    for point in entry_points(group=ENTRY_POINT_GROUP):
        plugin = point.load()
        plugin()  # cada complemento registra sus fichas al ser llamado
        loaded.append(point.name)
    return tuple(loaded)
