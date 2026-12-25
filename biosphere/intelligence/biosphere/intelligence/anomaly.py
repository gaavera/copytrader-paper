"""Detección de averías de sensor que ninguna lectura delata por separado.

El control de calidad en línea (`biosphere.iot.quality`) mira cada sensor solo: rango, salto brusco
y valor congelado. Eso deja pasar las averías más caras, que son precisamente las que no parecen
averías. Medido en el invernadero virtual, **no detecta ninguna** de estas tres: un sesgo repentino
de 3 °C, una deriva de 4 °C a lo largo de un mes, y un sensor atascado en 21 °C con algo de ruido.
Las tres dan valores perfectamente plausibles, dentro del rango y sin saltos.

Lo que las delata es la **relación con las demás variables**. La temperatura del sustrato sigue a la
del aire, la humedad relativa depende de la temperatura, y las dos responden a la radiación y al
tiempo exterior. Si se reconstruye la temperatura del aire a partir de todo lo demás —sin usarla— y
la lectura se aparta de esa reconstrucción de forma sostenida, el sensor miente.

Tres decisiones que no son de adorno:

1. **El umbral se calibra con los datos, no se saca de una tabla.** Los residuos de un invernadero
   tienen una autocorrelación de 0,99: el CUSUM supone independencia y, con el umbral de libro,
   dispara cientos de veces al mes. El umbral que de verdad da una falsa alarma al mes es casi
   veinte veces mayor, y solo se averigua probándolo sobre un tramo sano.
2. **La tasa se comprueba en un tramo distinto del de calibración.** Calibrada para una falsa alarma
   al mes, la tasa medida en otro tramo sano sale cinco veces más alta. Publicar la cifra del tramo
   de calibración sería publicar el ajuste, no el comportamiento.
3. **Un detector estadístico no sustituye a calibrar un sensor.** Una deriva lenta tarda casi cuatro
   días en delatarse, porque mientras es pequeña se confunde con el ruido. Para eso está la
   calibración contra patrón (`biosphere.iot.calibration`), que la mide en una tarde. Este módulo
   cubre lo que la calibración no puede: lo que pasa entre dos calibraciones.
"""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass

import numpy as np
from biosphere.intelligence.evaluation import EvaluationError, Indices
from biosphere.models.numerics import Array

#: Holgura del CUSUM, en desviaciones del residuo. Medio sigma es el valor clásico: hace al detector
#: ciego a los desvíos menores que eso, que es lo que se quiere, porque son ruido.
SLACK = 0.5
#: Falsas alarmas al mes que se admiten por defecto. Más de una y nadie las mira.
TARGET_FALSE_ALARMS = 1.0
#: Umbral máximo que se prueba al calibrar. Si hace falta más, es que el residuo no sirve.
MAXIMUM_THRESHOLD = 5000.0


@dataclass(frozen=True, slots=True)
class Reconstruction:
    """Cómo se reconstruye una variable a partir de las demás, y cuánto se desvía normalmente.

    `centre` y `spread` salen **solo** del tramo de ajuste. Normalizar con la desviación del tramo
    que se está vigilando escondería justo lo que se busca.
    """

    target: str
    sources: tuple[str, ...]
    coefficients: Array
    centre: float
    spread: float

    def residual(self, inputs: Array, observed: Sequence[float] | Array) -> Array:
        """Residuo normalizado: cuántas desviaciones se aparta la lectura de su reconstrucción."""
        values = np.asarray(observed, dtype=float)
        if inputs.shape[0] != values.shape[0]:
            raise EvaluationError(f"{inputs.shape[0]} filas de entrada y {values.shape[0]} lecturas")
        residual: Array = (values - inputs @ self.coefficients - self.centre) / self.spread
        return residual


def design(frame: Mapping[str, Sequence[float] | Array], sources: Sequence[str]) -> Array:
    """Matriz de entrada con término independiente, en el orden que se pida."""
    missing = [name for name in sources if name not in frame]
    if missing:
        raise EvaluationError(f"Faltan columnas en los datos: {missing}")
    columns = [np.asarray(frame[name], dtype=float) for name in sources]
    return np.column_stack([*columns, np.ones(len(columns[0]))])


def reconstruct(
    frame: Mapping[str, Sequence[float] | Array], target: str, sources: Sequence[str], train: Indices
) -> Reconstruction:
    """Ajusta la reconstrucción de `target` a partir de `sources`, con el tramo de ajuste dado.

    `target` no puede estar entre las fuentes: si el sensor sospechoso se reconstruye usándose a sí
    mismo, un sesgo entra por los dos lados y se cancela. Es el error que deja ciego al detector.
    """
    if target in sources:
        raise EvaluationError(f"«{target}» no puede reconstruirse a partir de sí misma")
    if target not in frame:
        raise EvaluationError(f"No hay datos de «{target}»")
    inputs = design(frame, sources)
    observed = np.asarray(frame[target], dtype=float)
    coefficients, *_ = np.linalg.lstsq(inputs[train], observed[train], rcond=None)
    fitted = observed[train] - inputs[train] @ coefficients
    spread = float(fitted.std())
    if not spread > 0:
        raise EvaluationError(f"La reconstrucción de «{target}» es exacta: no hay residuo que vigilar")
    return Reconstruction(
        target=target,
        sources=tuple(sources),
        coefficients=np.asarray(coefficients, dtype=float),
        centre=float(fitted.mean()),
        spread=spread,
    )


def rolling_residual(
    frame: Mapping[str, Sequence[float] | Array],
    target: str,
    sources: Sequence[str],
    *,
    window: int,
    refit_every: int,
) -> Array:
    """Residuo con la reconstrucción reajustada cada `refit_every` muestras, con las `window`
    anteriores. Las primeras `window` salen como NaN: todavía no hay con qué ajustar.

    Hace falta porque la relación entre variables **cambia con el cultivo**. Medido sobre 90 días:
    con una reconstrucción ajustada una sola vez y un umbral calibrado para una falsa alarma al mes,
    el tramo siguiente da diecisiete. No es que el umbral esté mal calibrado; es que el residuo que
    se vigila ya no es el que se calibró, porque el dosel que había entonces tenía la mitad de hoja.

    El precio está declarado y no es pequeño: al reajustarse, el detector **aprende** cualquier
    desvío que crezca más despacio que la ventana, y una deriva lenta de sensor es exactamente eso.
    Para esa avería la herramienta es la calibración contra patrón, no la estadística.
    """
    if window < refit_every or refit_every < 1:
        raise EvaluationError(f"Ventana de {window} y reajuste cada {refit_every}: no tiene sentido")
    inputs = design(frame, sources)
    observed = np.asarray(frame[target], dtype=float)
    total = len(observed)
    if total <= window:
        raise EvaluationError(f"Con {total} muestras no se llena una ventana de {window}")
    residual = np.full(total, np.nan)
    for start in range(window, total, refit_every):
        train = np.arange(start - window, start, dtype=np.intp)
        model = reconstruct(frame, target, sources, train)
        ahead = slice(start, min(start + refit_every, total))
        residual[ahead] = model.residual(inputs[ahead], observed[ahead])
    return residual


@dataclass(frozen=True, slots=True)
class Watch:
    """Vigilancia calibrada de un residuo: holgura, umbral y lo que costó conseguirlo."""

    slack: float
    threshold: float
    #: Falsas alarmas al mes medidas en el tramo con el que se calibró. No es la tasa esperada: es
    #: la del ajuste. La de verdad se mide aparte, con `false_alarm_rate`.
    calibration_rate: float
    samples: int
    step_seconds: float

    @property
    def days(self) -> float:
        return self.samples * self.step_seconds / 86400


def alarms(watch: Watch, residual: Array) -> list[int]:
    """Posiciones en las que salta la alarma. Tras cada una, el acumulador se reinicia.

    CUSUM de dos colas: acumula lo que el residuo se aparta por arriba y por abajo, descontando la
    holgura. Un desvío pequeño y sostenido acaba sumando; un pico suelto, no. Esa es exactamente la
    diferencia entre una avería y una nube.
    """
    up = down = 0.0
    found: list[int] = []
    for position, value in enumerate(residual):
        if not np.isfinite(value):
            continue
        up = max(0.0, up + value - watch.slack)
        down = max(0.0, down - value - watch.slack)
        if max(up, down) > watch.threshold:
            found.append(position)
            up = down = 0.0
    return found


def _rate(residual: Array, slack: float, threshold: float, step_seconds: float) -> float:
    days = len(residual) * step_seconds / 86400
    return len(alarms(Watch(slack, threshold, 0.0, len(residual), step_seconds), residual)) / days * 30


def calibrate(
    residual: Array,
    *,
    step_seconds: float,
    target_per_month: float = TARGET_FALSE_ALARMS,
    slack: float = SLACK,
) -> Watch:
    """Busca el umbral más bajo que no pasa de `target_per_month` sobre un tramo **sano**.

    Por bisección, porque la tasa baja con el umbral de forma monótona. El tramo tiene que estar
    libre de averías: lo que se está midiendo es cuánto se agita el residuo cuando todo va bien.
    """
    if target_per_month <= 0:
        raise EvaluationError("La tasa objetivo de falsas alarmas tiene que ser positiva")
    # El tramo tiene que cubrir al menos el intervalo medio entre falsas alarmas que se pide. Si se
    # piden una al mes y solo hay diez días, la bisección busca «ninguna en diez días», que es mucho
    # más exigente, y devuelve un umbral disparatado: medido, 793 en vez de 107, con lo que un sesgo
    # de un grado deja de detectarse. El umbral no sale mal por el método, sale mal por la pregunta.
    days = len(residual) * step_seconds / 86400
    needed = 30 / target_per_month
    if days < needed:
        raise EvaluationError(
            f"Para {target_per_month:g} falsas alarmas al mes hacen falta {needed:.0f} días sanos "
            f"de calibración y solo hay {days:.1f}"
        )
    low, high = 0.0, MAXIMUM_THRESHOLD
    if _rate(residual, slack, high, step_seconds) > target_per_month:
        raise EvaluationError(
            "Ni con el umbral máximo se baja de la tasa pedida: ese residuo no sirve para vigilar"
        )
    for _ in range(50):
        middle = (low + high) / 2
        if _rate(residual, slack, middle, step_seconds) > target_per_month:
            low = middle
        else:
            high = middle
    return Watch(
        slack=slack,
        threshold=high,
        calibration_rate=_rate(residual, slack, high, step_seconds),
        samples=len(residual),
        step_seconds=step_seconds,
    )


def false_alarm_rate(watch: Watch, residual: Array) -> float:
    """Falsas alarmas al mes sobre un tramo sano **distinto** del de calibración."""
    return _rate(residual, watch.slack, watch.threshold, watch.step_seconds)


def delay_hours(watch: Watch, residual: Array, fault_at: int) -> float | None:
    """Horas hasta que salta la alarma después de la avería, o None si no llega a saltar."""
    after = [position for position in alarms(watch, residual) if position >= fault_at]
    if not after:
        return None
    return (after[0] - fault_at) * watch.step_seconds / 3600


@dataclass(frozen=True, slots=True)
class Audit:
    """Lo que hay que saber antes de fiarse de un detector: cuánto molesta y cuánto tarda."""

    target: str
    watch: Watch
    measured_rate: float  # falsas alarmas al mes, en un tramo sano que no se usó para calibrar
    delays: Mapping[str, float | None]  # avería → horas hasta detectarla

    @property
    def usable(self) -> bool:
        """Sirve si molesta poco y detecta algo. Detectarlo todo tarde no es detectar."""
        return self.measured_rate <= 10 * TARGET_FALSE_ALARMS and any(
            delay is not None and delay <= 24 for delay in self.delays.values()
        )

    def markdown(self) -> str:
        lines = [
            f"## Vigilancia de «{self.target}»",
            "",
            f"Umbral {self.threshold_text}, calibrado sobre {self.watch.days:.0f} días sanos para "
            f"{TARGET_FALSE_ALARMS:.0f} falsa alarma al mes.",
            "",
            f"**Tasa medida en un tramo distinto: {self.measured_rate:.1f} falsas alarmas al mes.**",
            "",
            "| Avería inyectada | Se detecta en |",
            "|---|---|",
        ]
        for fault, delay in self.delays.items():
            lines.append(f"| {fault} | {'no se detecta' if delay is None else f'{delay:.1f} h'} |")
        return "\n".join(lines) + "\n"

    @property
    def threshold_text(self) -> str:
        return f"{self.watch.threshold:.0f}".replace(".", ",")
