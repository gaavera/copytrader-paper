"""¿Qué puede medir una cámara cenital, y dónde deja de poder?

Genera imágenes de dosel con la cobertura **conocida por construcción** —discos de hoja sobre
sustrato, contando los píxeles al dibujarlos— y comprueba si el algoritmo la recupera. Medir eso es
una comprobación legítima del algoritmo: la pregunta es si cuenta bien lo que hay en la imagen, no
si la imagen se parece a un invernadero. **No se parece**, y por eso lo que sigue no dice qué haría
con una foto real.

Lo interesante no es que acierte en lo fácil, sino dónde falla, porque las tres formas de fallar que
aparecen aquí dan todas un número perfectamente creíble:

- un alga en el sustrato, que es verde y no es cultivo;
- una foto desenfocada, cuyos bordes difusos se cuentan como hoja;
- el sol directo, que satura los canales y destruye la cromaticidad en la que se apoya el índice.

Y al final, el límite que no depende del algoritmo sino de la física: invertir una exponencial
amplifica el error, y con el dosel cerrado la amplificación se dispara.

    uv run python -m biosphere.experiments.canopy_camera
"""

from pathlib import Path

import numpy as np
from biosphere.intelligence.vision import (
    COVERAGE_CEILING,
    EXTINCTION,
    Coverage,
    coverage,
    leaf_area_index,
)
from biosphere.models.numerics import Array

ROOT = Path(__file__).parents[3]
SIZE = 400
#: Colores en reflectancia, de 0 a 1. Son plausibles, no medidos con un espectrómetro.
SOIL = (0.35, 0.26, 0.20)
LEAF = (0.18, 0.42, 0.12)
ALGAE = (0.22, 0.30, 0.16)
NOISE = 0.02


def canopy(target: float, *, seed: int = 1) -> tuple[Array, float]:
    """Dosel sintético con la cobertura que de verdad tiene, contada sobre la máscara."""
    chance = np.random.default_rng(seed)
    rows, columns = np.mgrid[0:SIZE, 0:SIZE]
    leaves = np.zeros((SIZE, SIZE), dtype=bool)
    while leaves.mean() < target:
        centre_row, centre_column = chance.integers(0, SIZE), chance.integers(0, SIZE)
        radius = chance.integers(12, 30)
        leaves |= (rows - centre_row) ** 2 + (columns - centre_column) ** 2 < radius**2
    picture = np.empty((SIZE, SIZE, 3))
    picture[:] = SOIL
    picture[leaves] = LEAF
    picture += chance.normal(0, NOISE, picture.shape)
    return np.clip(picture, 0, 1), float(leaves.mean())


def with_algae(picture: Array, *, radius: int = 70) -> Array:
    """Una mancha de algas en el sustrato: verde, y no es cultivo."""
    rows, columns = np.mgrid[0:SIZE, 0:SIZE]
    soil = np.abs(picture - np.asarray(LEAF)).sum(axis=2) > 0.1
    patch = ((rows - 300) ** 2 + (columns - 100) ** 2 < radius**2) & soil
    dirty = picture.copy()
    dirty[patch] = ALGAE
    return dirty


def blurred(picture: Array, sigma: float) -> Array:
    from scipy.ndimage import gaussian_filter

    blur: Array = gaussian_filter(picture, (sigma, sigma, 0))
    return blur


def main() -> None:
    print("Imágenes sintéticas de dosel; la cobertura real se cuenta al dibujarlas.\n")
    print(f"{'cobertura real':>14} {'medida':>18} {'error':>8}")
    rows = []
    for target in (0.2, 0.5, 0.8, 0.95):
        picture, real = canopy(target)
        measured = coverage(picture)
        rows.append((real, measured))
        print(f"{real:>14.3f} {measured!s:>18} {measured.fraction - real:>+8.3f}")

    picture, real = canopy(0.5)
    print(f"\nLas tres formas de fallar, sobre la misma imagen de cobertura {real:.3f}:")
    cases: dict[str, Array] = {
        "algas en el sustrato (5 % de la imagen)": with_algae(picture),
        "desenfoque (sigma 6)": blurred(picture, 6.0),
        "sol directo, saturando (x4)": np.clip(picture * 4.0, 0, 1),
    }
    broken = {}
    for name, damaged in cases.items():
        measured = coverage(damaged)
        broken[name] = measured
        flag = "avisa" if measured.warnings else "NO AVISA"
        print(f"  {name:<42} {measured.fraction:.3f} ({measured.fraction / real - 1:+.0%})  {flag}")
    print("  La que no avisa es la peor: un alga da una cobertura creíble y equivocada, y solo se")
    print("  distingue sabiendo qué hay en el sustrato. Lo demás se detecta en la propia imagen.")

    print(f"\nDe cobertura a índice de área foliar (k = {EXTINCTION}), y cómo se amplifica el error:")
    print(f"{'cobertura':>10} {'índice':>18} {'un error de 0,01 mueve':>24}")
    for fraction in (0.3, 0.6, 0.8, 0.9, 0.95, 0.98):
        area = leaf_area_index(Coverage(fraction=fraction, uncertainty=0.01))
        amplification = 0.01 / (EXTINCTION * (1 - fraction))
        print(f"{fraction:>10.2f} {str(area)[:18]:>18} {amplification:>24.3f}")
    print(f"  Por encima del {COVERAGE_CEILING:.0%} no se publica número, y esa es la mala noticia:")
    print("  la cámara cenital se queda ciega justo cuando el cultivo está en su mejor momento.")

    destination = ROOT / "experiments/resultados"
    destination.mkdir(parents=True, exist_ok=True)
    lines = [
        "# ¿Qué puede medir una cámara cenital?",
        "",
        "| Cobertura real | Medida | Error |",
        "|---|---|---|",
    ]
    lines += [f"| {real:.3f} | {m} | {m.fraction - real:+.3f} |".replace(".", ",") for real, m in rows]
    lines += ["", "| Fallo | Cobertura | Desvío | ¿Lo detecta? |", "|---|---|---|---|"]
    lines += [
        f"| {name} | {m.fraction:.3f} | {m.fraction / real - 1:+.0%} | "
        f"{'sí' if m.warnings else '**no**'} |".replace(".", ",")
        for name, m in broken.items()
    ]
    lines += [
        "",
        "El alga no se detecta en la imagen: es verde y no es cultivo, y solo se distingue sabiendo",
        "qué hay en el sustrato. El desenfoque y la saturación sí dejan huella y se avisan.",
        "",
        f"Por encima del {COVERAGE_CEILING:.0%} de cobertura no se publica índice de área foliar: la",
        "inversión de la exponencial amplifica el error por 1/(k·(1−cobertura)), que crece sin límite.",
        "La cámara cenital se queda ciega justo cuando el cultivo está en su mejor momento.",
        "",
        "**Estas cifras salen de imágenes sintéticas.** Miden el algoritmo, no una instalación: no",
        "se ha probado con una sola fotografía real, y la calibración de verdad es destructiva.",
    ]
    path = destination / "camara-dosel.md"
    path.write_text("\n".join(lines), encoding="utf-8")
    print(f"\nFicha en {path}")


if __name__ == "__main__":
    main()
