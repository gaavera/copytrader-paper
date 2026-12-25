"""Ensayo completo en ordenador: ¿merece la pena enriquecer con CO₂?

    uv run python -m biosphere.experiments.co2_trial

Recorre el camino entero de un experimento: piloto para estimar la dispersión, cálculo de cuántos
bloques hacen falta, protocolo, reparto al azar, medida y análisis. La respuesta es la del modelo;
lo que se ensaya aquí es el método.

El modelo es determinista, así que la variabilidad entre compartimentos hay que ponerla, y se declara:
los porcentajes de abajo son **valores de demostración**, no datos de ningún invernadero.
"""

import math
from collections.abc import Sequence
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np
from biosphere.core.crops import CropProfile
from biosphere.experiments.design import Assignment, Design, analyse
from biosphere.experiments.report import Protocol, Report, run
from biosphere.models.greenhouse import MODEL_VERSION
from biosphere.simulation.scenarios import Scenario, Tariffs, run_scenario
from yaml import safe_load

ROOT = Path(__file__).resolve().parents[3]
DAYS = 7
CO2 = {"420 ppm": 420.0, "800 ppm": 800.0}
PLANTS = 5  # plantas medidas por compartimento: submuestras, no repeticiones
BIOMASS_CV = 0.08  # entre compartimentos, en la biomasa de partida
PLANT_CV = 0.15  # entre plantas del mismo compartimento
RELEVANT_FRACTION = 0.05  # por debajo de un 5 % de crecimiento no se cambiaría nada
PILOT_BLOCKS, MAXIMUM_BLOCKS = 5, 40
SEED = 2026


def _grow(job: tuple[Assignment, int]) -> tuple[str, list[float]]:
    """Una semana de un compartimento. El azar sale de la semilla y del nombre, no del orden."""
    unit, seed = job
    block = np.random.default_rng([seed, *unit.block.encode()])  # el tiempo lo comparte el bloque
    own = np.random.default_rng([seed, *unit.unit.encode()])
    crop = CropProfile.model_validate(safe_load((ROOT / "datasets/crops/tomato.yaml").read_text("utf-8")))
    scenario = Scenario(
        strategy="automatic",
        outdoor_temperature=float(block.uniform(10, 20)),
        solar_peak=float(block.uniform(400, 800)),
        co2=CO2[unit.treatment],
        initial_biomass=float(0.25 * math.exp(own.normal(0, BIOMASS_CV))),
    )
    growth = run_scenario(scenario, crop, DAYS, Tariffs()).totals.growth_g
    return unit.unit, [float(growth * math.exp(own.normal(0, PLANT_CV))) for _ in range(PLANTS)]


def measure(plan: Sequence[Assignment], seed: int, *, workers: int = 4) -> dict[str, list[float]]:
    with ProcessPoolExecutor(max_workers=workers) as pool:
        return dict(pool.map(_grow, [(unit, seed) for unit in plan]))


def _blocks(count: int) -> tuple[str, ...]:
    return tuple(f"semana-{i:02d}" for i in range(1, count + 1))


def plan_from_pilot(seed: int = SEED) -> Protocol:
    """El piloto fija la dispersión y el tamaño. Sus datos no entran en el ensayo."""
    pilot = Design("co2-piloto", tuple(CO2), _blocks(PILOT_BLOCKS), seed=seed)
    allocation = pilot.allocate()
    result = analyse(measure(allocation, seed), allocation)
    sigma = math.sqrt(result.residual_variance)
    relevant = RELEVANT_FRACTION * result.treatment_means["420 ppm"]
    for count in range(PILOT_BLOCKS, MAXIMUM_BLOCKS + 1):
        design = Design("co2", tuple(CO2), _blocks(count), seed=seed + 1)
        if design.minimum_difference(sigma) <= relevant:
            break
    return Protocol(
        question="¿Aumenta el crecimiento del tomate al enriquecer con CO₂?",
        design=design,
        outcome="Crecimiento en siete días",
        unit="g MS/m²",
        sigma=sigma,
        sigma_source=f"piloto de {PILOT_BLOCKS} bloques con otra semilla",
        relevant_effect=relevant,
        model_version=MODEL_VERSION,
        assumptions=(
            f"biomasa de partida con un {BIOMASS_CV * 100:.0f} % de variación entre "
            "compartimentos (demostración)",
            f"plantas con un {PLANT_CV * 100:.0f} % de variación, {PLANTS} por compartimento (demostración)",
            "un bloque es una semana, con su temperatura y su radiación",
        ),
    )


def trial(seed: int = SEED) -> Report:
    protocol = plan_from_pilot(seed)
    return run(protocol, lambda plan: measure(plan, seed + 1))


def main() -> None:
    report = trial()
    print(report.markdown())
    text, data = report.save(ROOT / "experiments/resultados", "ensayo-co2")
    print(f"Guardado en {text} y {data}")


if __name__ == "__main__":
    main()
