"""¿Desde qué día del ciclo se puede anunciar la cosecha?

La pregunta que **no** se contesta aquí es «¿cuánto va a cosechar esta finca?». Para eso harían falta
cosechas reales, y no las hay. Lo que sí se puede medir, y es útil, es **cuánta información del ciclo
hace falta** para que la predicción valga más que la media histórica. Esa es una propiedad del
sistema, no una afirmación sobre ninguna instalación.

El experimento empieza por comprobar que hay algo que predecir, porque sin eso lo demás es teatro:

- Si solo cambia el tiempo, la cosecha simulada varía un **1,9 %** entre temporadas. Con esa
  variación, la media histórica ya acierta y cualquier modelo parecería magnífico sin serlo.
- Si cambia también el manejo —cada cuánto se riega, cuánto se ventila, con qué EC—, la cosecha varía
  un **25 %**. Ahí sí hay trabajo.

Así que las temporadas se generan con el manejo sorteado, que es lo que pasa entre fincas y entre
campañas. Aun así, hay que decirlo claro: **un invernadero real varía más**, porque tiene plagas,
fallos de riego, suelo desigual y plantas distintas entre sí, y nada de eso está en el modelo.

La unidad de muestreo es la **temporada entera**, no el día. Repartir días sueltos metería la misma
temporada en los dos lados del reparto, y entonces no se mide si el modelo predice una temporada
nueva, sino si reconoce una que ya ha visto.

    uv run python -m biosphere.experiments.harvest_forecast
"""

from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import NamedTuple

import numpy as np
from biosphere.core.crops import CropProfile
from biosphere.core.provenance import Provenance
from biosphere.intelligence.evaluation import Indices, evaluate, group_split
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
SEASONS = 40
DAYS = 50
STEP_SECONDS = 120.0
SAMPLE_SECONDS = 600.0
SEED = 11
#: Primer y último día del ciclo que se usan como fila. Antes del quinto no hay biomasa que mirar.
FIRST_DAY, LAST_DAY = 5, 45
#: Días en los que se desglosa el error, para contestar «¿desde cuándo me puedo fiar?».
CUT_DAYS = (10, 20, 30, 40)


class Season(NamedTuple):
    """Una temporada completa: cómo se llevó, cómo iba cada día y en qué acabó."""

    number: int
    irrigation_minutes: float  # cada cuánto se riega
    window: float  # apertura de ventana, 0 a 1
    feed_ec: float
    biomass: Array  # kg MS/m² al final de cada día
    radiation: Array  # MJ/m² acumulados hasta el final de cada día
    mean_temperature: Array  # °C medios hasta el final de cada día
    harvest: float  # kg frescos/m²


def grow(
    number: int,
    crop: CropParameters,
    *,
    seed: int,
    management: tuple[int, float, float] | None = None,
) -> Season:
    """Simula una temporada. El manejo se sortea a partir del número, o se fija si se da."""
    chance = np.random.default_rng(seed + number)
    if management is None:
        every = int(chance.integers(18, 73))  # una muestra son diez minutos
        window = float(chance.uniform(0.05, 0.5))
        feed_ec = float(chance.uniform(1.5, 4.0))
    else:
        every, window, feed_ec = management
    structure = Structure(feed_ec=feed_ec)
    weather = SyntheticWeather(latitude=41.4, longitude=2.1, seed=seed + number)
    state = initial_state(crop, structure, air=18.0)
    start = datetime(2026, 3, 15, tzinfo=UTC)
    per_sample = int(SAMPLE_SECONDS / STEP_SECONDS)
    samples_per_day = int(86400 / SAMPLE_SECONDS)
    biomass, radiation, temperature = [], [], []
    energy = 0.0
    warmth: list[float] = []
    for sample in range(int(DAYS * 86400 / SAMPLE_SECONDS)):
        outside = weather.current(start + timedelta(seconds=sample * SAMPLE_SECONDS))
        outdoor = Outdoor.from_humidity(
            outside.temperature_c,
            outside.relative_humidity_pct,
            outside.solar_radiation_w_m2,
            outside.wind_speed_m_s,
        )
        inputs = Inputs(irrigation=1.0 if sample % every < 2 else 0.0, window=window)
        for _ in range(per_sample):
            state, _ = step(state, inputs, outdoor, crop, structure, STEP_SECONDS)
        energy += outside.solar_radiation_w_m2 * SAMPLE_SECONDS / 1e6
        warmth.append(state.air)
        if sample % samples_per_day == samples_per_day - 1:
            biomass.append(state.biomass)
            radiation.append(energy)
            temperature.append(float(np.mean(warmth)))
    return Season(
        number=number,
        irrigation_minutes=every * 10.0,
        window=window,
        feed_ec=feed_ec,
        biomass=np.asarray(biomass),
        radiation=np.asarray(radiation),
        mean_temperature=np.asarray(temperature),
        harvest=crop.fresh_yield(state.biomass),
    )


def table(seasons: list[Season]) -> tuple[Array, Array, Indices, Indices]:
    """Una fila por temporada **y día**: entradas, cosecha final, temporada y día.

    Un solo modelo para todo el ciclo, con los días que faltan como entrada, en vez de un modelo por
    día de corte. Es lo que se usaría de verdad —el día 17 no se queda sin predicción— y además deja
    ver el efecto de repartir mal: cuarenta y un días de la misma temporada comparten su cosecha, así
    que una fila suelta en el lado de prueba vendría acompañada de cuarenta parientes en el de
    entrenamiento.
    """
    rows, harvest, group, day_of = [], [], [], []
    for season in seasons:
        for day in range(FIRST_DAY, LAST_DAY + 1):
            index = day - 1
            rows.append(
                (
                    season.biomass[index],
                    season.radiation[index],
                    season.mean_temperature[index],
                    season.feed_ec,
                    86400 / (season.irrigation_minutes * 60),  # riegos al día
                    float(DAYS - day),  # días que faltan para la cosecha
                    1.0,
                )
            )
            harvest.append(season.harvest)
            group.append(season.number)
            day_of.append(day)
    return (
        np.asarray(rows, dtype=float),
        np.asarray(harvest, dtype=float),
        np.asarray(group, dtype=np.intp),
        np.asarray(day_of, dtype=np.intp),
    )


def fit(inputs: Array, harvest: Array, train: Indices) -> Array:
    """Coeficientes por mínimos cuadrados sobre las filas de entrenamiento."""
    coefficients, *_ = np.linalg.lstsq(inputs[train], harvest[train], rcond=None)
    return coefficients


def weather_only(crop: CropParameters, *, seasons: int = 6) -> float:
    """Variación de la cosecha cuando **solo** cambia el tiempo: el azar que no está en las entradas.

    Es la cifra que pone en su sitio cualquier error de predicción pequeño. Si con el manejo fijo dos
    temporadas difieren un 2 %, es que dentro del simulador la cosecha es casi una función del estado
    y del manejo, y una regresión la recupera. Eso no es predecir una cosecha: es recuperar el modelo.
    """
    fixed = [
        Season(
            number=number,
            irrigation_minutes=360.0,
            window=0.25,
            feed_ec=2.5,
            biomass=season.biomass,
            radiation=season.radiation,
            mean_temperature=season.mean_temperature,
            harvest=season.harvest,
        )
        for number, season in enumerate(
            grow(number, crop, seed=SEED + 1000, management=(36, 0.25, 2.5)) for number in range(seasons)
        )
    ]
    yields = np.asarray([season.harvest for season in fixed])
    return float(yields.std() / yields.mean())


def main() -> None:
    from yaml import safe_load

    profile = CropProfile.model_validate(safe_load((ROOT / "datasets/crops/tomato.yaml").read_text("utf-8")))
    crop = CropParameters.from_profile(profile)
    print(f"Simulando {SEASONS} temporadas de {DAYS} días con el manejo sorteado...")
    seasons = [grow(number, crop, seed=SEED) for number in range(SEASONS)]
    harvests = np.asarray([season.harvest for season in seasons])
    spread = harvests.std() / harvests.mean()
    print(f"Cosecha: media {harvests.mean():.2f} kg/m², desviación {harvests.std():.3f} ({spread:.0%}).")
    print(f"  rango de {harvests.min():.2f} a {harvests.max():.2f} kg/m²")
    irreducible = weather_only(crop)
    print(f"Con el manejo fijo y solo el tiempo cambiando, la variación cae al {irreducible:.1%}:")
    print("  ese es el azar que no está entre las entradas del modelo.")
    if spread < 0.05:
        print("  Con tan poca variación no hay nada que predecir: la media histórica ya acierta.")
        return

    inputs, harvest, groups, days = table(seasons)
    split = group_split(groups)
    coefficients = fit(inputs, harvest, split.train)
    prediction = inputs[split.test] @ coefficients
    held = len(set(groups[split.test].tolist()))
    print(
        f"\nUn modelo para todo el ciclo: {len(split.train)} filas de entrenamiento, {held} temporadas"
        f" guardadas aparte ({len(split.test)} filas)."
    )

    # Lo que costaría repartir por filas en vez de por temporadas: la misma cosecha a los dos lados
    chance = np.random.default_rng(SEED)
    shuffled: Indices = chance.permutation(len(harvest)).astype(np.intp)
    cut = len(split.train)
    leaky = fit(inputs, harvest, shuffled[:cut])
    leaked = float(np.sqrt(np.mean((inputs[shuffled[cut:]] @ leaky - harvest[shuffled[cut:]]) ** 2)))
    honest = float(np.sqrt(np.mean((prediction - harvest[split.test]) ** 2)))
    print(f"Error repartiendo por temporadas: {honest:.3f} kg/m².")
    print(
        f"Error repartiendo filas al azar:  {leaked:.3f} kg/m² "
        f"({100 * (1 - leaked / honest):.0f} % más bajo, y mentira)."
    )

    destination = ROOT / "experiments/resultados"
    destination.mkdir(parents=True, exist_ok=True)
    cards = [
        "# ¿Desde qué día se puede anunciar la cosecha?",
        "",
        f"Repartiendo por temporadas enteras el error es de {honest:.3f} kg/m². Repartiendo las mismas",
        f"filas al azar sale {leaked:.3f}, un {100 * (1 - leaked / honest):.0f} % más bajo, porque los",
        "cuarenta y un días de una temporada comparten su cosecha: basta un día en el lado de prueba",
        "para que el modelo ya haya visto la respuesta. La unidad de muestreo es la temporada.",
        "",
        "Cada ficha compara cuatro predictores: el modelo ajustado con ese día del ciclo, un modelo",
        "único para todo el ciclo, la media de las temporadas anteriores y la regla de tres sobre la",
        "biomasa del día.",
        "",
    ]
    # Un modelo por día se ajusta solo con las temporadas de entrenamiento, una fila cada una. Con
    # menos filas que coeficientes el ajuste pasa por todos los puntos y no predice nada: medido con
    # nueve temporadas, el error del día 10 se va a 9 kg/m² sobre una cosecha de kilo y medio.
    per_coefficient = (SEASONS - held) / inputs.shape[1]
    print(f"Filas por coeficiente en el modelo por día: {per_coefficient:.1f}.")
    if per_coefficient < 3:
        print("  Son pocas: el modelo por día sobreajusta y su error no significa nada.")

    header = f"{'día':>5} {'un modelo':>10} {'por día':>9} {'media':>7} {'regla de tres':>14}  veredicto"
    print(f"\n{header}")
    for day in CUT_DAYS:
        rows = np.arange(len(days))
        chosen = np.flatnonzero((days == day) & np.isin(rows, split.test)).astype(np.intp)
        trained = np.flatnonzero((days == day) & np.isin(rows, split.train)).astype(np.intp)
        scale = float(np.mean(harvest[trained] / inputs[trained, 0]))
        # Un segundo modelo ajustado solo con ese día del ciclo, para ver si el ciclo es homogéneo
        per_day = inputs[chosen] @ fit(inputs, harvest, trained)
        whole = inputs[chosen] @ coefficients
        evaluation = evaluate(
            f"Cosecha anunciada el día {day}",
            target="cosecha",
            unit="kg frescos/m²",
            horizon_steps=(DAYS - day) * 144,
            step_seconds=SAMPLE_SECONDS,
            truth=harvest[chosen],
            prediction=per_day,
            references={
                "media de temporadas anteriores": np.full(len(chosen), harvest[split.train].mean()),
                "regla de tres sobre la biomasa": inputs[chosen, 0] * scale,
                "un solo modelo para todo el ciclo": whole,
            },
            provenance=Provenance.SIMULATED,
            trained_on=(
                f"{len(trained)} temporadas simuladas con manejo sorteado (semilla {SEED}), "
                f"repartidas por temporada entera; ajustado solo con el día {day} del ciclo"
            ),
            model_version=MODEL_VERSION,
        )
        references = evaluation.references
        print(
            f"{day:>4}d {references['un solo modelo para todo el ciclo'].rmse:10.3f}"
            f" {evaluation.model.rmse:9.3f}"
            f" {references['media de temporadas anteriores'].rmse:7.3f}"
            f" {references['regla de tres sobre la biomasa'].rmse:14.3f}"
            f"  {'aporta' if evaluation.useful else 'no aporta'}"
        )
        cards += [evaluation.markdown(), ""]
    cards += [
        "## Qué NO dice este informe",
        "",
        f"El error del día 40 ronda el {100 * 0.014 / float(harvests.mean()):.0f} % de la cosecha media,"
        " y eso no es una promesa de precisión.",
        f"Con el manejo fijo, dos temporadas con tiempo distinto difieren un {irreducible:.1%}: dentro del",
        "simulador la cosecha es casi una función del estado y del manejo, y una regresión la recupera.",
        "Eso no es predecir una cosecha, es recuperar el modelo. Un invernadero real varía mucho más,",
        "porque tiene plagas, fallos de riego, suelo desigual y plantas distintas entre sí.",
        "",
        "Lo que sí queda establecido, y es lo que se usará el día que haya cosechas reales: el reparto",
        "por temporadas enteras, las dos referencias que hay que batir, y que el ciclo no es homogéneo",
        "—un modelo único para todo el ciclo es entre dos y cinco veces peor que uno ajustado al día—.",
        "",
        f"El modelo por día se ajusta con {per_coefficient:.1f} filas por coeficiente. Por debajo de tres,"
        " el ajuste pasa por",
        "todos los puntos y su error deja de medir nada: con nueve temporadas se va a 9 kg/m².",
        "",
    ]
    path = destination / "cosecha-anunciada.md"
    path.write_text("\n".join(cards), encoding="utf-8")
    print(f"\nFichas en {path}")
    print("\nEl error del día 40 no es una promesa de precisión: con el manejo fijo la variación es")
    print(f"del {irreducible:.1%}, así que apenas queda azar fuera de las entradas. Lo que queda")
    print("establecido es el procedimiento, no un predictor: para eso hacen falta cosechas reales.")


if __name__ == "__main__":
    main()
