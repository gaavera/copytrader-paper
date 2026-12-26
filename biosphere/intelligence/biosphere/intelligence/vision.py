"""Una cámara es un sensor, y un sensor sin incertidumbre declarada no es un sensor.

Lo que se puede sacar de una foto cenital del cultivo es la **fracción de suelo cubierta por hoja**,
contando píxeles. De ahí, con la ley de extinción de la luz en un dosel, sale un índice de área
foliar. El camino entero son dos pasos, y los dos tienen una forma característica de fallar que
conviene medir antes de enseñar un número:

1. **Contar píxeles verdes no es contar hoja.** El índice de exceso de verde se calcula sobre
   cromaticidad, así que aguanta bien los cambios de intensidad —una sombra o una nube no lo
   mueven—, pero no distingue el verde de una hoja del verde de un alga en el sustrato. Medido: una
   mancha de algas que cubre el 5 % de la imagen sube la cobertura estimada un 11 %.
2. **La inversión a índice de área foliar se dispara cuando el dosel se cierra.** La relación es
   exponencial, así que invertirla amplifica el error, y la amplificación tiende a infinito según la
   cobertura se acerca a uno. Con cobertura 0,98, un error de un punto en la cobertura mueve el
   índice 0,71. Justo cuando el cultivo está en su mejor momento, la cámara cenital deja de medir.

Por eso este módulo no devuelve números pelados. Devuelve la medida con su incertidumbre y con los
avisos de lo que vio en la imagen, y **se niega** a dar el índice de área foliar por encima del
límite donde la inversión deja de ser fiable.

**De dónde sale la incertidumbre.** El umbral que separa hoja de suelo es un número que alguien
elige, y mover el umbral mueve el resultado: medido, de 0,591 a 0,506 entre los extremos razonables.
Un parámetro arbitrario no produce un error, produce **incertidumbre**, así que la cobertura se
vuelve a medir con el umbral desplazado y la diferencia se publica como tal.

**Esto no se ha probado con una sola fotografía real.** Las cifras de arriba salen de imágenes
sintéticas, y medir si el algoritmo recupera la cobertura de una imagen que se generó con cobertura
conocida es una comprobación legítima **del algoritmo**, no de nada más: no dice qué haría con una
foto de un invernadero, donde hay reflejos, hojas de veinte verdes distintos y mallas de sombreo. La
calibración de verdad es destructiva: cortar, medir el área foliar con un planímetro y comparar.
"""

from collections.abc import Sequence
from dataclasses import dataclass, field

import numpy as np
from biosphere.intelligence.evaluation import EvaluationError
from biosphere.models.numerics import Array

#: Umbral de exceso de verde que separa hoja de suelo. No hay un valor correcto: es el parámetro que
#: alguien elige, y por eso su efecto se publica como incertidumbre y no se esconde.
THRESHOLD = 0.10
#: Cuánto se mueve el umbral para medir de qué depende el resultado.
THRESHOLD_SLACK = 0.05
#: Coeficiente de extinción del dosel. Para hoja ancha, [MONSI-1953] da entre 0,7 y 1.
EXTINCTION = 0.7
#: Cobertura por encima de la cual no se publica índice de área foliar. Sale de la amplificación del
#: error en la inversión, 1 / (k·(1 - cobertura)): en 0,94 un error de dos puntos en la cobertura ya
#: mueve el índice casi medio punto, y a partir de ahí la cifra dice más del umbral que del cultivo.
COVERAGE_CEILING = 0.94
#: Fracción de píxeles saturados a partir de la cual la foto no sirve: sin margen en algún canal, la
#: cromaticidad deja de existir y el índice se vuelve ruido.
SATURATION_LIMIT = 0.10
#: Nitidez mínima, como gradiente medio del índice. Medido sobre las imágenes de prueba: una foto
#: nítida da entre 0,079 y 0,097 sea cual sea la cobertura, y basta un desenfoque de un píxel para
#: bajar a 0,023, con la cobertura ya un 4 % alta; con seis, un 28 %. El umbral va en medio.
#:
#: **Este número depende de la cámara.** Cuenta bordes por píxel, así que una foto de más resolución
#: o un dosel de hojas más grandes dan menos gradiente sin estar desenfocados. Hay que recalibrarlo
#: con fotos nítidas de la instalación antes de fiarse del aviso.
SHARPNESS_FLOOR = 0.05


class VisionError(EvaluationError):
    """La imagen o la medida no cumplen lo que este módulo exige."""


def _as_image(image: Sequence[Sequence[Sequence[float]]] | Array) -> Array:
    picture = np.asarray(image, dtype=float)
    if picture.ndim != 3 or picture.shape[2] != 3:
        raise VisionError(f"Se esperaba una imagen en color, alto × ancho × 3; llegó {picture.shape}")
    if picture.size == 0:
        raise VisionError("La imagen está vacía")
    if picture.max() > 1.0 or picture.min() < 0.0:
        raise VisionError("Los canales van de 0 a 1; divide entre 255 si vienen en bytes")
    return picture


def excess_green(image: Sequence[Sequence[Sequence[float]]] | Array) -> Array:
    """Índice de exceso de verde sobre cromaticidad: 2g − r − b, con r+g+b = 1 en cada píxel.

    Normalizar por la suma es lo que lo hace insensible a la intensidad. Una sombra o una nube
    multiplican los tres canales por lo mismo y se cancelan; medido, una banda de sombra al 45 % deja
    la cobertura igual. Lo que no sobrevive es la saturación: cuando un canal llega al tope, deja de
    ser proporcional a la luz que entra y la cancelación ya no ocurre.
    """
    picture = _as_image(image)
    total = picture.sum(axis=2, keepdims=True)
    chromatic = picture / np.maximum(total, 1e-9)
    index: Array = 2 * chromatic[..., 1] - chromatic[..., 0] - chromatic[..., 2]
    return index


@dataclass(frozen=True, slots=True)
class Coverage:
    """Fracción de suelo cubierta por vegetación, con lo que hace falta para no creérsela."""

    fraction: float
    #: Mitad del recorrido que da mover el umbral: incertidumbre, no error.
    uncertainty: float
    warnings: Sequence[str] = field(default_factory=tuple)

    @property
    def usable(self) -> bool:
        """Sin avisos y con la incertidumbre por debajo de cinco puntos."""
        return not self.warnings and self.uncertainty < 0.05

    def __str__(self) -> str:
        text = f"{self.fraction:.1%} ± {self.uncertainty:.1%}".replace(".", ",").replace("%", " %")
        return text if not self.warnings else f"{text} ({'; '.join(self.warnings)})"


def coverage(
    image: Sequence[Sequence[Sequence[float]]] | Array,
    *,
    threshold: float = THRESHOLD,
    slack: float = THRESHOLD_SLACK,
) -> Coverage:
    """Cobertura vegetal de una foto cenital, con su incertidumbre y lo que la invalida.

    Los avisos no son decoración: cada uno corresponde a una forma de fallar que se midió y que no se
    nota mirando el número. Una foto saturada, una desenfocada y una con algas dan los tres una
    cobertura perfectamente creíble y perfectamente equivocada.
    """
    picture = _as_image(image)
    index = excess_green(picture)
    middle = float((index > threshold).mean())
    low = float((index > threshold - slack).mean())
    high = float((index > threshold + slack).mean())
    warnings = []
    saturated = float((picture.max(axis=2) >= 0.999).mean())
    if saturated > SATURATION_LIMIT:
        warnings.append(f"{saturated:.0%} de píxeles saturados: la cromaticidad deja de ser fiable")
    sharpness = float(np.abs(np.diff(index, axis=0)).mean() + np.abs(np.diff(index, axis=1)).mean()) / 2
    if sharpness < SHARPNESS_FLOOR:
        warnings.append("imagen poco nítida: los bordes difusos se cuentan como hoja")
    return Coverage(
        fraction=middle,
        uncertainty=abs(low - high) / 2,
        warnings=tuple(warnings),
    )


@dataclass(frozen=True, slots=True)
class LeafArea:
    """Índice de área foliar con su incertidumbre propagada, o la razón de no darlo."""

    value: float | None
    uncertainty: float | None
    reason: str = ""

    def __str__(self) -> str:
        if self.value is None:
            return f"sin índice de área foliar: {self.reason}"
        text = f"{self.value:.2f} ± {self.uncertainty:.2f}" if self.uncertainty else f"{self.value:.2f}"
        return text.replace(".", ",")


def leaf_area_index(measured: Coverage, *, extinction: float = EXTINCTION) -> LeafArea:
    """Invierte la ley de extinción para pasar de cobertura a índice de área foliar.

    La luz que atraviesa un dosel decae exponencialmente con el área foliar que encuentra, I = I₀·e^
    (−k·L) [MONSI-1953]; mirando desde arriba, la fracción de suelo que se ve es esa misma
    transmisión, así que cobertura = 1 − e^(−k·L) y L = −ln(1 − cobertura) / k.

    Invertir una exponencial amplifica el error por 1 / (k·(1 − cobertura)), que crece sin límite
    según el dosel se cierra. Por eso hay un techo y no una advertencia en la documentación: por
    encima de él el número que saldría hablaría del umbral de segmentación, no del cultivo.
    """
    if not 0.0 < extinction <= 2.0:
        raise VisionError(f"Coeficiente de extinción fuera de lo físico: {extinction}")
    if measured.fraction <= 0.0:
        return LeafArea(None, None, "no se ve vegetación en la imagen")
    if measured.fraction >= COVERAGE_CEILING:
        return LeafArea(
            None,
            None,
            f"el dosel cubre el {measured.fraction:.0%} y por encima del {COVERAGE_CEILING:.0%} la "
            "inversión amplifica tanto el error que la cifra diría más del umbral que del cultivo",
        )
    if measured.warnings:
        return LeafArea(None, None, "; ".join(measured.warnings))
    value = -np.log(1 - measured.fraction) / extinction
    amplification = 1 / (extinction * (1 - measured.fraction))
    return LeafArea(float(value), float(amplification * measured.uncertainty))
