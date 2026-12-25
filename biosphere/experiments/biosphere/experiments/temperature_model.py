"""¿Sirve de algo un modelo aprendido para predecir la temperatura del invernadero?

Es el primer modelo aprendido del proyecto, y el resultado se publica sea el que sea. La pregunta no
es «¿cuánto error tiene?», que no significa nada suelto, sino «¿bate a repetir la última lectura y a
la media histórica de esa hora?». A tres horizontes, porque la respuesta cambia con cada uno: a corto
plazo la persistencia es durísima y a largo plazo la climatología lo es.

El modelo es una regresión lineal sobre cuatro cosas que un invernadero de verdad tiene medidas: la
temperatura interior de ahora, la exterior, la radiación y la hora del día en seno y coseno. No se
elige por sencillez estética: es la referencia mínima con la que comparar cualquier cosa más
complicada que se pruebe después. Si una red neuronal no bate a esto, no hay por qué ponerla.

**Los datos salen del invernadero virtual.** Lo que mide este informe es el acuerdo con el modelo
mecanicista, no con una instalación real, y la ficha lo dice en su primera línea.

    uv run python -m biosphere.experiments.temperature_model
"""

from datetime import UTC, datetime, timedelta
from pathlib import Path

import numpy as np
from biosphere.core.crops import CropProfile
from biosphere.core.provenance import Provenance
from biosphere.intelligence.evaluation import (
    climatology,
    evaluate,
    persistence,
    temporal_split,
)
from biosphere.models.greenhouse import (
    MODEL_VERSION,
    CropParameters,
    Inputs,
    Outdoor,
    Structure,
    initial_state,
    step,
)
from biosphere.models.numerics import Array
from biosphere.simulation.weather import SyntheticWeather

ROOT = Path(__file__).parents[3]
DAYS = 40
SAMPLE_SECONDS = 600.0
STEP_SECONDS = 120.0
SEED = 7
#: Horizontes en pasos de muestreo: una hora, seis y un día.
HORIZONS = (6, 36, 144)


def history(days: int = DAYS, *, seed: int = SEED) -> tuple[Array, Array]:
    """Serie del invernadero virtual. Devuelve las columnas y la hora local de cada muestra."""
    from yaml import safe_load

    profile = CropProfile.model_validate(safe_load((ROOT / "datasets/crops/tomato.yaml").read_text("utf-8")))
    crop, structure = CropParameters.from_profile(profile), Structure()
    weather = SyntheticWeather(latitude=41.4, longitude=2.1, seed=seed)
    state = initial_state(crop, structure, air=18.0)
    start = datetime(2026, 4, 1, tzinfo=UTC)
    per_sample = int(SAMPLE_SECONDS / STEP_SECONDS)
    columns, hours = [], []
    for sample in range(int(days * 86400 / SAMPLE_SECONDS)):
        now = start + timedelta(seconds=sample * SAMPLE_SECONDS)
        outside = weather.current(now)
        outdoor = Outdoor.from_humidity(
            outside.temperature_c,
            outside.relative_humidity_pct,
            outside.solar_radiation_w_m2,
            outside.wind_speed_m_s,
        )
        for _ in range(per_sample):
            state, _ = step(state, Inputs(window=0.2), outdoor, crop, structure, STEP_SECONDS)
        columns.append((state.air, outside.temperature_c, outside.solar_radiation_w_m2))
        hours.append(now.hour + now.minute / 60)
    return np.asarray(columns, dtype=float), np.asarray(hours, dtype=float)


def features(series: Array, hours: Array, horizon: int) -> tuple[Array, Array]:
    """Entradas y respuesta. La hora entra en seno y coseno: a las 23:50 y a las 00:10 el sol está
    igual de bajo, y un número de 0 a 24 le diría al modelo que son los dos extremos opuestos."""
    inside, outside, radiation = series[:-horizon, 0], series[:-horizon, 1], series[:-horizon, 2]
    angle = 2 * np.pi * hours[:-horizon] / 24
    inputs = np.column_stack([inside, outside, radiation, np.sin(angle), np.cos(angle), np.ones(len(inside))])
    return inputs, series[horizon:, 0]


def fit(inputs: Array, response: Array) -> Array:
    coefficients, *_ = np.linalg.lstsq(inputs, response, rcond=None)
    return np.asarray(coefficients, dtype=float)


def main() -> None:
    series, hours = history()
    print(f"Invernadero virtual: {len(series)} muestras de {SAMPLE_SECONDS / 60:.0f} min, {DAYS} días.")
    print(f"Temperatura interior: media {series[:, 0].mean():.1f} °C, desviación {series[:, 0].std():.2f}.")
    destination = ROOT / "experiments/resultados"
    destination.mkdir(parents=True, exist_ok=True)
    for horizon in HORIZONS:
        inputs, response = features(series, hours, horizon)
        split = temporal_split(len(response), horizon)
        coefficients = fit(inputs[split.train], response[split.train])
        prediction = inputs[split.test] @ coefficients
        evaluation = evaluate(
            f"Regresión lineal a {horizon * SAMPLE_SECONDS / 3600:.0f} h",
            target="temperatura del aire",
            unit="°C",
            horizon_steps=horizon,
            step_seconds=SAMPLE_SECONDS,
            truth=response[split.test],
            prediction=prediction,
            references={
                "persistencia": persistence(response, horizon, split.test),
                "climatología": climatology(response, hours[: len(response)], split.train, split.test),
            },
            provenance=Provenance.SIMULATED,
            trained_on=f"{len(split.train)} muestras del invernadero virtual (semilla {SEED})",
            model_version=MODEL_VERSION,
        )
        hours_ahead = evaluation.horizon_hours
        print(f"\n--- {hours_ahead:.0f} h vista " + "-" * 40)
        print(f"  modelo        RMSE {evaluation.model.rmse:5.2f} °C")
        for name, reference in evaluation.references.items():
            print(f"  {name:<13} RMSE {reference.rmse:5.2f} °C   destreza {evaluation.skills[name]:+.0%}")
        print(f"  {evaluation.verdict}")
        path = destination / f"modelo-temperatura-{hours_ahead:.0f}h.md"
        path.write_text(evaluation.markdown(), encoding="utf-8")
        print(f"  ficha en {path}")


if __name__ == "__main__":
    main()
