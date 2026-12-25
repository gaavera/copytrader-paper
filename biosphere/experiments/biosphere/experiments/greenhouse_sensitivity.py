"""Experimento de ejemplo, ejecutable: qué parámetros del invernadero importan de verdad.

    uv run python -m biosphere.experiments.greenhouse_sensitivity

Barre temperatura exterior, EC de riego y riegos al día sobre siete días simulados, y además
calcula la sensibilidad local del crecimiento a los parámetros del cultivo. No toca la base de
datos ni la API: es cómputo científico puro.
"""

from collections.abc import Mapping
from pathlib import Path
from typing import Any

from biosphere.core.crops import CropProfile
from biosphere.experiments.sweep import Sweep, save
from biosphere.models.greenhouse import MODEL_VERSION
from biosphere.models.numerics import sensitivity
from biosphere.simulation.scenarios import Scenario, Tariffs, run_scenario
from yaml import safe_load

ROOT = Path(__file__).resolve().parents[3]
TARIFFS = Tariffs()


def _crop(slug: str = "tomato") -> CropProfile:
    text = (ROOT / "datasets/crops" / f"{slug}.yaml").read_text("utf-8")
    return CropProfile.model_validate(safe_load(text))


def week(parameters: Mapping[str, Any]) -> dict[str, float]:
    """Siete días de invernadero con control automático; devuelve los acumulados."""
    crop = _crop(parameters.get("cultivo", "tomato"))
    scenario = Scenario(
        strategy="automatic",
        outdoor_temperature=parameters["temperatura"],
        nutrient_ec=parameters["ec"],
        irrigations_per_day=parameters["riegos"],
    )
    result = run_scenario(scenario, crop, 7, TARIFFS)
    return {
        "crecimiento_g": result.totals.growth_g,
        "agua_l": result.totals.water_l,
        "energia_kwh": result.totals.electricity_kwh + result.totals.heat_kwh,
        "coste_eur": result.cost,
        "estres_h": result.totals.water_stress_h + result.totals.heat_stress_h,
        "ec_final": result.final_ec,
    }


def growth_sensitivity(temperature: float = 22.0) -> dict[str, float]:
    """Variación del crecimiento semanal por cada 1 % de cambio en cada parámetro del escenario."""

    def output(values: Mapping[str, float]) -> float:
        return week({"temperatura": values["temperatura"], "ec": values["ec"], "riegos": 6})["crecimiento_g"]

    return sensitivity(output, {"temperatura": temperature, "ec": 3.0})


def main() -> None:
    sweep = Sweep(
        name="invernadero-semana",
        case=week,
        grid={"temperatura": [14.0, 18.0, 22.0, 26.0], "ec": [2.0, 3.0, 4.0], "riegos": [4, 6, 8]},
    )
    result = sweep.run(workers=4)
    data, meta = save(result, ROOT / "experiments/resultados")
    best = result.best("crecimiento_g")
    print(f"Modelo {MODEL_VERSION}: {len(result.points)} casos en {result.seconds:.1f} s")
    print(f"Mayor crecimiento: {best.outputs['crecimiento_g']:.1f} g MS/m² con {best.parameters}")
    print("Sensibilidad del crecimiento (% por cada 1 %):")
    for name, value in sorted(growth_sensitivity().items(), key=lambda kv: -abs(kv[1])):
        print(f"  {name:<14} {value:+.2f}")
    print(f"Guardado en {data.name} y {meta.name}")


if __name__ == "__main__":
    main()
