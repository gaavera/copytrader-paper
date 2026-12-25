"""Evaluación honesta de modelos aprendidos de datos: división temporal, referencia y veredicto.

Este módulo no entrena nada. Su único cometido es impedir las tres formas de engañarse que tiene
cualquiera que ajuste un modelo a una serie temporal:

1. **Partir los datos al azar.** En una serie con autocorrelación de 0,999 entre muestras
   consecutivas, un reparto aleatorio pone en el conjunto de prueba el vecino de al lado de un dato
   de entrenamiento. Medido en este mismo invernadero: el vecino más cercano da 3,43 °C de error con
   reparto aleatorio y 5,51 °C con reparto temporal, un 38 % escondido. Y con un modelo lineal a 24 h
   vista no es que el número salga mejor: es que **cambia el veredicto**, porque con fuga parece
   batir a la persistencia y sin fuga no la bate.

2. **No comparar con nada.** «RMSE de 1,5 °C» no significa nada por sí solo. La pregunta siempre es
   contra qué. Repetir la última lectura (persistencia) ya da 2,35 °C a una hora vista, así que un
   modelo con 2,0 °C es trabajo perdido. `evaluate` **exige** al menos una referencia: sin ella no
   emite veredicto, no lo emite optimista.

3. **Confundir el acuerdo con el modelo con el acuerdo con la realidad.** Un modelo entrenado con
   datos del invernadero virtual predice el invernadero virtual. Eso puede valer para depurar, no
   para decidir en una instalación. La ficha lo dice siempre, en la primera línea, y no se puede
   omitir: la procedencia es un campo obligatorio.

Las métricas son deliberadamente pocas y conocidas: error cuadrático medio, error absoluto medio,
sesgo y destreza respecto a la referencia. No hay R², que en series temporales con tendencia se
puede hacer arbitrariamente alto sin que el modelo sirva para nada.
"""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime

import numpy as np
from biosphere.core.provenance import Provenance
from biosphere.models.numerics import Array

#: Posiciones dentro de una serie. `Array` es de reales, y un índice real no sirve para indexar.
type Indices = np.typing.NDArray[np.intp]

#: Mejora mínima sobre la referencia para considerar que un modelo aporta algo. Por debajo de este
#: margen la diferencia se la puede comer el azar del tramo de prueba que haya tocado.
MINIMUM_SKILL = 0.05


class EvaluationError(ValueError):
    """La evaluación no se puede hacer sin engañar: faltan datos, referencia o hueco."""


@dataclass(frozen=True, slots=True)
class Score:
    """Error de una predicción frente a la verdad, en las unidades de la magnitud."""

    rmse: float
    mae: float
    bias: float  # positivo: el modelo predice de más
    n: int


def score(prediction: Sequence[float] | Array, truth: Sequence[float] | Array) -> Score:
    """Compara punto a punto. Un NaN en cualquiera de los dos lados descarta ese punto."""
    predicted, actual = np.asarray(prediction, dtype=float), np.asarray(truth, dtype=float)
    if predicted.shape != actual.shape:
        raise EvaluationError(f"Predicción y verdad no miden lo mismo: {predicted.shape} y {actual.shape}")
    usable = np.isfinite(predicted) & np.isfinite(actual)
    if not usable.any():
        raise EvaluationError("No queda ni un punto comparable")
    error = predicted[usable] - actual[usable]
    return Score(
        rmse=float(np.sqrt(np.mean(error**2))),
        mae=float(np.mean(np.abs(error))),
        bias=float(np.mean(error)),
        n=int(usable.sum()),
    )


def skill(model: Score, reference: Score) -> float:
    """Destreza: cuánto error quita el modelo respecto a la referencia, de 0 a 1.

    Vale 0 si empatan y 1 si el modelo acierta exactamente. Negativa significa que el modelo es peor
    que la referencia, y se publica tal cual: un número negativo aquí es un resultado, no un fallo.
    """
    if reference.rmse <= 0:
        raise EvaluationError("La referencia no comete ningún error: no hay nada que mejorar")
    return 1 - model.rmse / reference.rmse


@dataclass(frozen=True, slots=True)
class Split:
    """Corte de los datos: entrenamiento, hueco y prueba, en ese orden y sin mezclar.

    `gap` es cero cuando el corte es por grupos: ahí la separación la da el grupo, no el tiempo.
    """

    train: Indices
    test: Indices
    gap: int

    @property
    def sizes(self) -> tuple[int, int]:
        return len(self.train), len(self.test)


def temporal_split(n: int, horizon: int, *, test_fraction: float = 0.3) -> Split:
    """Parte la serie por el tiempo, dejando un hueco del tamaño del horizonte.

    El hueco es la parte que se olvida casi siempre. Al predecir a `horizon` pasos vista, el dato
    que se quiere acertar en la posición `i` es el valor en `i + horizon`: si se corta sin hueco,
    las últimas muestras de entrenamiento tienen su respuesta dentro del tramo de prueba, y el
    modelo la ha visto. No es una sutileza teórica, es el mismo dato en los dos lados.
    """
    if horizon < 1:
        raise EvaluationError(f"El horizonte se mide en pasos y es al menos 1: {horizon}")
    if not 0.1 <= test_fraction <= 0.5:
        raise EvaluationError(f"La fracción de prueba va de 0,1 a 0,5: {test_fraction}")
    cut = int(n * (1 - test_fraction))
    train_end = cut - horizon
    if train_end < horizon or n - cut < horizon:
        raise EvaluationError(
            f"La serie es demasiado corta: {n} muestras no dan para entrenar y probar a {horizon} pasos"
        )
    return Split(
        train=np.arange(train_end, dtype=np.intp), test=np.arange(cut, n, dtype=np.intp), gap=horizon
    )


def group_split(groups: Sequence[int] | Indices | Array, *, test_fraction: float = 0.3) -> Split:
    """Reparte **grupos enteros**, nunca muestras sueltas de un grupo.

    Hace falta cuando varias filas comparten la misma unidad de muestreo: todos los días de una misma
    temporada, todas las plantas de un mismo compartimento. Partir por filas metería la misma
    temporada en los dos lados, y entonces lo que se mide no es si el modelo predice una temporada
    nueva, sino si reconoce una que ya ha visto. Es la misma lección de la unidad experimental del
    diseño de experimentos (SCIENTIFIC_MODELS.md, apartado 20), aplicada a la validación.

    Los grupos se reparten por orden de aparición, no al azar: si llevan un orden temporal —y las
    temporadas lo llevan— el conjunto de prueba queda después del de entrenamiento, como debe ser.
    """
    labels = np.asarray(groups)
    if labels.ndim != 1 or labels.size == 0:
        raise EvaluationError("Los grupos son una lista de etiquetas, una por fila")
    if not 0.1 <= test_fraction <= 0.5:
        raise EvaluationError(f"La fracción de prueba va de 0,1 a 0,5: {test_fraction}")
    _, first = np.unique(labels, return_index=True)
    ordered = labels[np.sort(first)]
    if len(ordered) < 3:
        raise EvaluationError(f"Con {len(ordered)} grupos no se puede repartir nada: hacen falta tres")
    cut = max(1, round(len(ordered) * (1 - test_fraction)))
    cut = min(cut, len(ordered) - 1)  # siempre queda al menos un grupo para probar
    held = set(ordered[cut:].tolist())
    in_test = np.isin(labels, list(held))
    return Split(
        train=np.flatnonzero(~in_test).astype(np.intp),
        test=np.flatnonzero(in_test).astype(np.intp),
        gap=0,
    )


def persistence(series: Sequence[float] | Array, horizon: int, indices: Indices) -> Array:
    """La referencia más dura a corto plazo: «dentro de un rato habrá lo mismo que ahora».

    Para la posición `i` del tramo de prueba, predice el valor de `i - horizon`. No es trampa mirar
    hacia atrás: un operador tiene esa lectura delante.
    """
    values = np.asarray(series, dtype=float)
    source = np.asarray(indices, dtype=np.intp) - horizon
    if source.min() < 0:
        raise EvaluationError("El tramo de prueba empieza antes de poder mirar atrás un horizonte")
    taken: Array = values[source]
    return taken


def climatology(
    series: Sequence[float] | Array, hour: Sequence[float] | Array, train: Indices, test: Indices
) -> Array:
    """La media histórica a esa hora del día, calculada **solo** con el tramo de entrenamiento.

    Es la referencia que importa a horizontes largos, donde la persistencia ya no vale nada: a 24 h
    vista, «lo que suele haber a las tres de la tarde» es difícil de batir.
    """
    values, hours = np.asarray(series, dtype=float), np.asarray(hour, dtype=float)
    buckets = np.floor(np.clip(hours, 0, 23.999)).astype(int)
    overall = float(np.nanmean(values[train]))
    averages = np.full(24, overall)
    for bucket in range(24):
        matching = values[train][buckets[train] == bucket]
        if matching.size:
            averages[bucket] = float(np.nanmean(matching))
    taken: Array = averages[buckets[test]]
    return taken


@dataclass(frozen=True, slots=True)
class Evaluation:
    """Resultado de evaluar un modelo, con todo lo que hace falta para juzgarlo o descartarlo."""

    name: str
    target: str
    unit: str
    horizon_steps: int
    step_seconds: float
    model: Score
    references: Mapping[str, Score]
    provenance: Provenance
    trained_on: str
    model_version: str | None
    at: datetime

    @property
    def horizon_hours(self) -> float:
        return self.horizon_steps * self.step_seconds / 3600

    @property
    def skills(self) -> dict[str, float]:
        return {name: skill(self.model, reference) for name, reference in self.references.items()}

    @property
    def toughest(self) -> str:
        """La referencia que menos error comete: la que de verdad hay que batir."""
        return min(self.references, key=lambda name: self.references[name].rmse)

    @property
    def useful(self) -> bool:
        """Solo si bate a **todas** las referencias por el margen mínimo.

        Batir a la peor referencia y callar la otra es la forma más común de publicar un modelo que
        no sirve, así que el veredicto exige ganarlas todas.
        """
        return all(value >= MINIMUM_SKILL for value in self.skills.values())

    @property
    def verdict(self) -> str:
        if self.useful:
            best = self.skills[self.toughest]
            return f"Aporta: quita un {best:.0%} del error de la referencia más dura ({self.toughest})."
        losing = sorted(self.skills.items(), key=lambda item: item[1])
        name, value = losing[0]
        if value < 0:
            return f"No aporta: es un {-value:.0%} peor que la referencia «{name}»."
        return (
            f"No aporta: solo mejora un {value:.0%} a «{name}», por debajo del {MINIMUM_SKILL:.0%} exigido."
        )

    def markdown(self) -> str:
        """Ficha del modelo. Empieza por la procedencia, que es lo que decide si vale para algo."""
        simulated = self.provenance != Provenance.MEASURED
        lines = [
            f"# {self.name}",
            "",
            f"**Procedencia de los datos:** `{self.provenance.value}` · **entrenado con** {self.trained_on}"
            + (f" · **modelo** {self.model_version}" if self.model_version else ""),
            "",
        ]
        if simulated:
            lines += [
                "> Entrenado y evaluado con datos simulados. Lo que mide este informe es el acuerdo",
                "> con el modelo del que salieron los datos, **no** con una instalación real.",
                "",
            ]
        lines += [
            f"Predice **{self.target}** ({self.unit}) a {self.horizon_hours:.1f} h vista "
            f"({self.horizon_steps} pasos de {self.step_seconds:.0f} s).",
            "",
            "| Predictor | RMSE | MAE | Sesgo | Destreza |",
            "|---|---|---|---|---|",
            f"| **{self.name}** | {_num(self.model.rmse)} | {_num(self.model.mae)} "
            f"| {_num(self.model.bias)} | — |",
        ]
        for name, reference in sorted(self.references.items(), key=lambda item: item[1].rmse):
            lines.append(
                f"| {name} | {_num(reference.rmse)} | {_num(reference.mae)} "
                f"| {_num(reference.bias)} | {self.skills[name]:+.0%} |"
            )
        lines += [
            "",
            f"Comparado sobre {self.model.n} puntos de prueba, posteriores a todo el entrenamiento.",
            "",
            f"**Veredicto:** {self.verdict}",
        ]
        return "\n".join(lines) + "\n"


def evaluate(
    name: str,
    *,
    target: str,
    unit: str,
    horizon_steps: int,
    step_seconds: float,
    truth: Sequence[float] | Array,
    prediction: Sequence[float] | Array,
    references: Mapping[str, Sequence[float] | Array],
    provenance: Provenance,
    trained_on: str,
    model_version: str | None = None,
    at: datetime | None = None,
) -> Evaluation:
    """Evalúa una predicción ya calculada sobre el tramo de prueba, contra sus referencias.

    No recibe el modelo, solo lo que predijo: así este módulo no puede influir en el entrenamiento
    ni mirar los datos de prueba antes de tiempo. Sin referencias no hay evaluación, y eso es
    deliberado: un error suelto no se puede juzgar.
    """
    if not references:
        raise EvaluationError("Hace falta al menos una referencia trivial: sin ella el error no dice nada")
    return Evaluation(
        name=name,
        target=target,
        unit=unit,
        horizon_steps=horizon_steps,
        step_seconds=step_seconds,
        model=score(prediction, truth),
        references={label: score(values, truth) for label, values in references.items()},
        provenance=provenance,
        trained_on=trained_on,
        model_version=model_version,
        at=at or datetime.now(UTC),
    )


def _num(value: float) -> str:
    return f"{value:.3g}".replace(".", ",")
