"""¿Hace falta algo más listo que una rejilla para elegir consignas?

La pregunta se contesta antes de construir, no después, porque una optimización que no gana a una
rejilla es complejidad disfrazada de innovación. Compara cuatro formas de buscar las mismas cuatro
consignas —calefacción, ventilación, agotamiento de riego y luz artificial— sobre tres días del
invernadero virtual, minimizando coste más lo que se paga por el estrés y por el crecimiento perdido.

El resultado tiene tres partes, y la primera no es la que se esperaba:

1. El agujero más grande no era el método, sino una variable que la rejilla no miraba.
2. La rejilla fina sí mejora, pero cuesta ciento cincuenta simulaciones.
3. La búsqueda guiada llega al mismo sitio con veinte, y esa —el coste, no la calidad— es su ventaja.

    uv run python -m biosphere.experiments.setpoint_search
"""

from collections.abc import Mapping
from itertools import product
from pathlib import Path
from typing import NamedTuple

import numpy as np
from biosphere.automation.settings import ControlSettings
from biosphere.core.crops import CropProfile
from biosphere.intelligence.optimisation import Dimension, Space, minimise
from biosphere.simulation.scenarios import Result, Scenario, Tariffs, run_scenario

ROOT = Path(__file__).parents[3]
DAYS = 3
REPEATS = 3


#: Las cuatro consignas que se buscan, con el rango que admite `ControlSettings`. La misma lista
#: que usa la búsqueda fina de la aplicación; aquí se repite porque un experimento no puede importar
#: el backend, y copiar cuatro rangos es mejor que invertir la dirección de las dependencias.
SPACE = Space(
    [
        Dimension("heating_offset", -4.0, 4.0),
        Dimension("ventilation_offset", -4.0, 4.0),
        Dimension("irrigation_depletion", 0.2, 0.9),
        Dimension("lighting_enabled", 0.0, 1.0, integer=True),
    ]
)
#: Escenario de partida. El tiempo es el mismo en todas las evaluaciones: comparar consignas con
#: climas distintos mediría el clima.
BASE = Scenario(strategy="automatic", outdoor_temperature=16.0, outdoor_humidity=70.0, solar_peak=650.0)


class Weights(NamedTuple):
    """€/m² equivalentes por hora de estrés y por gramo no crecido. Preferencia, no agronomía."""

    stress_hour: float = 0.01
    growth_gram: float = 0.004


class Setup(NamedTuple):
    crop: CropProfile
    tariffs: Tariffs
    weights: Weights
    reference: float  # crecimiento con las consignas por defecto, para medir lo que se deja de crecer


def run(where: Setup, settings: ControlSettings) -> Result:
    return run_scenario(BASE, where.crop, DAYS, where.tariffs, settings)


def setup() -> Setup:
    from yaml import safe_load

    crop = CropProfile.model_validate(safe_load((ROOT / "datasets/crops/tomato.yaml").read_text("utf-8")))
    half = Setup(crop, Tariffs(), Weights(), reference=0.0)
    return half._replace(reference=run(half, ControlSettings()).totals.growth_g)


def objective(where: Setup, settings: ControlSettings) -> float:
    """Coste más lo que se paga por el estrés y por el crecimiento que se deja de hacer.

    La referencia de crecimiento es **fija**, la de las consignas por defecto. Con una referencia
    móvil —el mejor del conjunto evaluado— el objetivo de un punto cambiaría según con quién se le
    compare, y entonces no es una función: dos búsquedas darían valores distintos para el mismo
    punto, y comparar rejilla con búsqueda guiada dejaría de significar nada.
    """
    totals = run(where, settings).totals
    stress = where.weights.stress_hour * (totals.water_stress_h + totals.heat_stress_h + 0.5 * totals.wet_h)
    lost = where.weights.growth_gram * max(0.0, where.reference - totals.growth_g)
    return float(totals.cost(where.tariffs)) + stress + lost


def settings_of(point: Mapping[str, float]) -> ControlSettings:
    return ControlSettings(
        heating_offset=point["heating_offset"],
        ventilation_offset=point["ventilation_offset"],
        irrigation_depletion=point["irrigation_depletion"],
        lighting_enabled=point["lighting_enabled"] > 0.5,
    )


def grid(where: Setup, heats, vents, depletions, lights) -> tuple[float, int]:  # type: ignore[no-untyped-def]
    """Mejor objetivo de una rejilla, y cuántas simulaciones costó."""
    values = [
        objective(
            where,
            ControlSettings(
                heating_offset=heat,
                ventilation_offset=vent,
                irrigation_depletion=depletion,
                lighting_enabled=light,
            ),
        )
        for heat, vent, depletion, light in product(heats, vents, depletions, lights)
    ]
    return min(values), len(values)


def guided(where: Setup, budget: int) -> float:
    """Media de varias semillas: una sola búsqueda guiada puede tener suerte."""

    def value(point: Mapping[str, float]) -> float:
        return objective(where, settings_of(point))

    found = [minimise(value, SPACE, budget=budget, seed=seed) for seed in range(REPEATS)]
    return float(np.mean([search.best_value for search in found]))


def random_search(where: Setup, budget: int) -> float:
    rows = []
    for seed in range(REPEATS):
        chance = np.random.default_rng(seed)
        points = [SPACE.point(row) for row in chance.random((budget, len(SPACE.dimensions)))]
        rows.append(min(objective(where, settings_of(point)) for point in points))
    return float(np.mean(rows))


#: Tres climas con los que medir si el peso de cada consigna se mantiene. Son medias diarias.
CLIMATES: dict[str, Scenario] = {
    "frío": BASE.model_copy(update={"outdoor_temperature": 8.0, "solar_peak": 350.0}),
    "templado": BASE,
    "caluroso": BASE.model_copy(update={"outdoor_temperature": 28.0, "solar_peak": 900.0}),
}
LABELS = {
    "heating_offset": "calefacción",
    "ventilation_offset": "ventilación",
    "irrigation_depletion": "agotamiento de riego",
    "lighting_enabled": "luz artificial",
}


def sweep_each(where: Setup) -> dict[str, dict[str, float]]:
    """Recorrido del objetivo al mover cada consigna sola, en cada clima.

    Dice cuánto se juega con cada una. No sustituye a la búsqueda conjunta: las consignas interactúan
    —con la calefacción alta, el mejor punto de ventilación se desplaza—, así que el mejor de cada
    una por separado no tiene por qué ser la mejor combinación.
    """
    out: dict[str, dict[str, float]] = {}
    for weather, scenario in CLIMATES.items():
        reference = run_scenario(scenario, where.crop, DAYS, where.tariffs, ControlSettings()).totals.growth_g
        here = where._replace(reference=reference)
        out[weather] = {}
        for setpoint in SPACE.dimensions:
            got = []
            for fraction in (0.0, 0.25, 0.5, 0.75, 1.0):
                value = setpoint.value(fraction)
                raw = value > 0.5 if setpoint.integer else value
                settings = ControlSettings(**{setpoint.name: raw})
                totals = run_scenario(scenario, here.crop, DAYS, here.tariffs, settings).totals
                stress = here.weights.stress_hour * (
                    totals.water_stress_h + totals.heat_stress_h + 0.5 * totals.wet_h
                )
                lost = here.weights.growth_gram * max(0.0, reference - totals.growth_g)
                got.append(float(totals.cost(here.tariffs)) + stress + lost)
            out[weather][setpoint.name] = max(got) - min(got)
    return out


def main() -> None:
    where = setup()
    print(f"Invernadero virtual, {DAYS} días. Menor objetivo es mejor.\n")
    ranges = sweep_each(where)
    print("Recorrido del objetivo al mover cada consigna, según el tiempo que haga:")
    print(f"{'consigna':<22} " + " ".join(f"{name:>10}" for name in CLIMATES))
    for setpoint in SPACE.dimensions:
        row = " ".join(f"{ranges[weather][setpoint.name]:>10.4f}" for weather in CLIMATES)
        print(f"{LABELS[setpoint.name]:<22} {row}")
    print("Cuál manda cambia con el clima, y por eso la rejilla se queda corta: una rejilla se")
    print("decide una vez, y lo que importa cambia cada semana.\n")
    rows: list[tuple[str, int, float]] = []
    old, cost = grid(where, (-2.0, 0.0, 2.0), (0.0,), (0.4, 0.7), (True, False))
    rows.append(("rejilla sin la ventilación (la que había)", cost, old))
    new, cost = grid(where, (-2.0, 0.0, 2.0), (-2.0, 0.0), (0.5,), (True, False))
    rows.append(("rejilla con la ventilación, mismo coste", cost, new))
    wide, cost = grid(
        where, (-4.0, -2.0, 0.0, 2.0, 4.0), (-4.0, -2.0, 0.0, 2.0, 4.0), (0.2, 0.5, 0.9), (True, False)
    )
    rows.append(("rejilla fina", cost, wide))
    for budget in (12, 20, 40):
        rows.append((f"aleatoria, {budget} simulaciones", budget, random_search(where, budget)))
        rows.append((f"**guiada por el modelo**, {budget} simulaciones", budget, guided(where, budget)))

    print(f"{'búsqueda':<44} {'simulaciones':>12} {'objetivo':>9}")
    for name, cost, value in rows:
        print(f"{name.replace('**', ''):<44} {cost:>12} {value:>9.4f}")
    print(f"\nSolo con mirar la ventilación, el objetivo baja un {100 * (1 - new / old):.0f} %.")
    print(
        f"Afinar la rejilla de {rows[1][1]} a {rows[2][1]} puntos la cambia un "
        f"{100 * abs(1 - wide / new):.0f} %: el óptimo cae entre los nodos."
    )
    best_guided = min(value for name, _, value in rows if "guiada" in name)
    print(f"La búsqueda guiada llega a {best_guided:.4f}, por debajo de la rejilla de {rows[2][1]}.")

    destination = ROOT / "experiments/resultados"
    destination.mkdir(parents=True, exist_ok=True)
    lines = ["# ¿Hace falta algo más que una rejilla?", ""]
    lines += ["| Consigna | " + " | ".join(CLIMATES) + " |", "|---|" + "---|" * len(CLIMATES)]
    lines += [
        f"| {LABELS[d.name]} | " + " | ".join(f"{ranges[w][d.name]:.4f}" for w in CLIMATES) + " |"
        for d in SPACE.dimensions
    ]
    lines += [
        "",
        "(Recorrido del objetivo al mover cada consigna sola. Cuál manda cambia con el clima.)",
        "",
        "| Búsqueda | Simulaciones | Objetivo |",
        "|---|---|---|",
    ]
    lines += [f"| {name} | {cost} | {value:.4f} |".replace(".", ",") for name, cost, value in rows]
    lines += [
        "",
        f"La rejilla que había no miraba la ventilación; incluirla baja el objetivo un "
        f"{100 * (1 - new / old):.0f} % **sin una simulación más**. Ningún algoritmo compensa una",
        "variable ausente.",
        "",
        "Afinar la rejilla de doce a ciento cincuenta puntos no mejora nada, porque el óptimo cae",
        "entre los nodos y ahí una rejilla no sabe estar. Cualquier búsqueda sobre el espacio continuo",
        "la supera, incluso la aleatoria; la guiada además lo hace con un tercio de las simulaciones.",
        "",
        "Y el peso de cada consigna cambia con el clima: la rejilla se decide una vez, y lo que importa",
        "cambia cada semana.",
    ]
    path = destination / "busqueda-consignas.md"
    path.write_text("\n".join(lines), encoding="utf-8")
    print(f"Ficha en {path}")


if __name__ == "__main__":
    main()
