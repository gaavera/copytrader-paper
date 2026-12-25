"""¿Cuánta incertidumbre hay que declarar para que la banda de predicción sea honesta?

    uv run python -m biosphere.experiments.forecast_calibration

Barre el ruido de proceso del filtro y mide, para cada valor, qué fracción de las veces la banda
del 80 % contiene al valor verdadero y cuánto vale la predicción completa (CRPS). Es la forma de
elegir ese parámetro con un criterio y no a ojo.
"""

from collections.abc import Mapping
from pathlib import Path
from typing import Any

import numpy as np
from biosphere.experiments.sweep import Sweep, save
from biosphere.models import bioreactor, twin
from biosphere.models.assimilation import EnsembleFilter, relative_noise
from biosphere.models.forecast import calibration, predict

ROOT = Path(__file__).resolve().parents[3]
LABORATORY = ROOT / "datasets/twins/biorreactor-laboratorio.yaml"
MODEL = bioreactor.Driver(start_substrate=20.0)
#: Organismo real más rápido que el del modelo: el sesgo que ninguna banda arregla.
BIASED = bioreactor.Driver(organism=bioreactor.Organism(mu_max=0.52), start_substrate=20.0)
LEVEL = 0.8


def case(parameters: Mapping[str, Any]) -> dict[str, float]:
    noise, biased = float(parameters["ruido_por_hora"]), bool(parameters["modelo_sesgado"])
    spec = twin.load(LABORATORY)
    rng = np.random.default_rng(int(parameters["semilla"]))
    real = twin.Twin(spec, BIASED if biased else MODEL, rng)
    filtered = EnsembleFilter(
        MODEL, spec, rng, members=16, process_noise=relative_noise(MODEL.initial(), noise), inflation=1.05
    )
    bands, truth = [], []
    for _ in range(14):
        bands.append(predict(filtered, real.inputs(), [3600.0], level=LEVEL).at(3600.0)["biomass"])
        for _ in range(2):
            readings = real.advance(1800.0)
            filtered.forecast(real.inputs(), 1800.0)
            filtered.assimilate(readings)
        truth.append(real.truth()["biomass"])
    result = calibration(bands, truth)
    return {
        "cobertura": result.coverage,
        "crps_g_l": result.crps,
        "anchura_g_l": result.width,
        "honesta": float(result.honest),
    }


def main() -> None:
    noises = [0.01, 0.03, 0.06, 0.10, 0.15, 0.25]
    grid: dict[str, list[Any]] = {
        "ruido_por_hora": noises,
        "modelo_sesgado": [False, True],
        "semilla": [4, 11, 23],
    }
    result = Sweep("calibracion-prediccion", case, grid).run(workers=4)
    data, meta = save(result, ROOT / "experiments/resultados")
    print(f"Banda del {LEVEL * 100:.0f} %; 36 casos. Media de tres semillas:")
    print(f"{'ruido/h':>8} {'sesgado':>8} {'cobertura':>10} {'CRPS g/L':>9} {'anchura':>8}")
    for biased in (False, True):
        for noise in noises:
            runs = [
                r
                for r in result.points
                if r.parameters["ruido_por_hora"] == noise and r.parameters["modelo_sesgado"] == biased
            ]
            mean = {k: float(np.mean([r.outputs[k] for r in runs])) for k in runs[0].outputs}
            print(
                f"{noise:>8.2f} {'sí' if biased else 'no':>8} {mean['cobertura']:>10.2f} "
                f"{mean['crps_g_l']:>9.3f} {mean['anchura_g_l']:>8.3f}"
            )
    print(f"Guardado en {data.name} y {meta.name}")


if __name__ == "__main__":
    main()
