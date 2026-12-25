"""Los tres modos de operación del biorreactor, con los mismos parámetros.

    uv run python -m biosphere.experiments.bioreactor_modes

Responde a la pregunta clásica: ¿compensa operar en continuo? Y barre la tasa de dilución para
encontrar la que más producto da por litro y hora.
"""

from collections.abc import Mapping
from pathlib import Path
from typing import Any

import numpy as np
from biosphere.experiments.sweep import Sweep, save
from biosphere.models.bioreactor import (
    MODEL_VERSION,
    Inputs,
    Organism,
    Vessel,
    concentrations,
    critical_dilution,
    initial_state,
    simulate,
)

ROOT = Path(__file__).resolve().parents[3]
ORGANISM, VESSEL = Organism(), Vessel()
FEED = 20.0  # g/L de sustrato en la alimentación


def chemostat(parameters: Mapping[str, Any]) -> dict[str, float]:
    """Quimiostato hasta el estacionario; devuelve concentraciones y productividades."""
    dilution, volume = float(parameters["dilucion"]), 5.0
    start = initial_state(VESSEL, volume=volume, biomass=1.0, substrate=FEED)
    _, end = simulate(
        start, Inputs.chemostat(dilution, FEED, volume), ORGANISM, VESSEL, np.linspace(0, 400, 401)
    )
    biomass, substrate, product, oxygen = concentrations(end)
    return {
        "biomasa_g_l": biomass,
        "sustrato_g_l": substrate,
        "producto_g_l": product,
        "oxigeno_mg_l": oxygen,
        "productividad_g_l_h": product * dilution,
        "conversion": 1 - substrate / FEED,
    }


def main() -> None:
    critical = critical_dilution(ORGANISM, FEED, VESSEL)
    grid = [round(d, 3) for d in np.linspace(0.02, critical * 1.1, 24)]
    result = Sweep("biorreactor-dilucion", chemostat, {"dilucion": grid}).run(workers=4)
    data, meta = save(result, ROOT / "experiments/resultados")
    best = result.best("productividad_g_l_h")
    print(f"Modelo {MODEL_VERSION}; dilución crítica teórica {critical:.3f} 1/h")
    print(
        f"Máxima productividad {best.outputs['productividad_g_l_h']:.3f} g/L·h "
        f"con D = {best.parameters['dilucion']} 1/h "
        f"(conversión {best.outputs['conversion'] * 100:.0f} %)"
    )
    print(f"Guardado en {data.name} y {meta.name}")


if __name__ == "__main__":
    main()
