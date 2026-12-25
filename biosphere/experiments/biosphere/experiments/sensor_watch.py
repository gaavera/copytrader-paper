"""¿Se puede pillar un sensor que miente sin que ninguna lectura parezca rara?

Compara dos detectores sobre el mismo invernadero virtual y las mismas averías:

- el control de calidad en línea, que mira cada sensor por separado (rango, salto, congelado);
- la vigilancia por reconstrucción, que mira la relación de la lectura con las demás variables.

Las averías son las tres que de verdad ocurren y no parecen averías: un sesgo repentino, una deriva
lenta y un sensor atascado en un valor plausible. Ninguna saca el valor del rango del instrumento.

**Datos del invernadero virtual.** Mide lo que el detector haría sobre el modelo, no sobre una
instalación real. La tasa de falsas alarmas de un invernadero de verdad será mayor: el modelo no
tiene puertas que se abren ni sondas mal colocadas.

    uv run python -m biosphere.experiments.sensor_watch
"""

from datetime import UTC, datetime, timedelta
from pathlib import Path

import numpy as np
from biosphere.core.crops import CropProfile
from biosphere.core.provenance import Quality
from biosphere.core.variables import Variable
from biosphere.intelligence.anomaly import (
    Audit,
    calibrate,
    delay_hours,
    false_alarm_rate,
    reconstruct,
    rolling_residual,
)
from biosphere.iot.quality import QualityMonitor
from biosphere.models.greenhouse import (
    CropParameters,
    Inputs,
    Outdoor,
    Structure,
    initial_state,
    step,
)
from biosphere.models.numerics import Array
from biosphere.models.psychrometrics import saturation_density
from biosphere.simulation.weather import SyntheticWeather

ROOT = Path(__file__).parents[3]
DAYS = 90
#: Ventana de reajuste y cada cuánto se reajusta. Treinta días porque la relación entre variables
#: cambia conforme crece el cultivo: con la reconstrucción ajustada una sola vez, el umbral
#: calibrado para una falsa alarma al mes da diecisiete en el tramo siguiente.
WINDOW_DAYS = 30
REFIT_DAYS = 1
SAMPLE_SECONDS = 600.0
STEP_SECONDS = 120.0
SEED = 7
#: La variable vigilada y las que la reconstruyen. La del sustrato es el testigo más valioso: sigue
#: a la del aire con retardo, y un sensor de aire averiado rompe esa relación.
TARGET = "aire"
SOURCES = ("sustrato", "humedad", "exterior", "radiacion", "seno", "coseno")


def history(days: int = DAYS, *, seed: int = SEED) -> dict[str, Array]:
    """Serie sana del invernadero virtual, con riego, para que el cultivo crezca de verdad."""
    from yaml import safe_load

    profile = CropProfile.model_validate(safe_load((ROOT / "datasets/crops/tomato.yaml").read_text("utf-8")))
    crop, structure = CropParameters.from_profile(profile), Structure()
    weather = SyntheticWeather(latitude=41.4, longitude=2.1, seed=seed)
    state = initial_state(crop, structure, air=18.0)
    start = datetime(2026, 4, 1, tzinfo=UTC)
    per_sample = int(SAMPLE_SECONDS / STEP_SECONDS)
    air, root, humidity, outside, radiation, hours = [], [], [], [], [], []
    for sample in range(int(days * 86400 / SAMPLE_SECONDS)):
        now = start + timedelta(seconds=sample * SAMPLE_SECONDS)
        weather_now = weather.current(now)
        outdoor = Outdoor.from_humidity(
            weather_now.temperature_c,
            weather_now.relative_humidity_pct,
            weather_now.solar_radiation_w_m2,
            weather_now.wind_speed_m_s,
        )
        # Un riego corto cada seis horas: sin él la planta se seca y la biomasa decae
        irrigating = 1.0 if sample % 36 < 2 else 0.0
        for _ in range(per_sample):
            state, _ = step(
                state, Inputs(irrigation=irrigating, window=0.2), outdoor, crop, structure, STEP_SECONDS
            )
        air.append(state.air)
        root.append(state.root)
        humidity.append(100 * state.vapour / saturation_density(state.air))
        outside.append(weather_now.temperature_c)
        radiation.append(weather_now.solar_radiation_w_m2)
        hours.append(now.hour + now.minute / 60)
    angle = 2 * np.pi * np.asarray(hours) / 24
    return {
        "aire": np.asarray(air),
        "sustrato": np.asarray(root),
        "humedad": np.asarray(humidity),
        "exterior": np.asarray(outside),
        "radiacion": np.asarray(radiation),
        "seno": np.sin(angle),
        "coseno": np.cos(angle),
    }


def faults(healthy: Array, at: int, *, seed: int = 5) -> dict[str, Array]:
    """Las averías, todas dentro del rango del instrumento y sin saltos bruscos."""
    noise = np.random.default_rng(seed).normal(0, 0.1, len(healthy) - at)
    ramp = np.arange(len(healthy) - at) / (len(healthy) - at)
    return {
        "sesgo de +1 °C": _after(healthy, at, healthy[at:] + 1.0),
        "sesgo de +3 °C": _after(healthy, at, healthy[at:] + 3.0),
        "deriva de 4 °C en 30 días": _after(healthy, at, healthy[at:] + 4.0 * ramp),
        "atascado en 21 °C con ruido": _after(healthy, at, 21.0 + noise),
    }


def _after(healthy: Array, at: int, replacement: Array) -> Array:
    broken = healthy.copy()
    broken[at:] = replacement
    return broken


def univariate(values: Array) -> float:
    """Fracción de lecturas que el control por sensor marca como no buenas."""
    monitor = QualityMonitor()
    flagged = 0
    for position, value in enumerate(values):
        quality, _ = monitor.assess(
            "TA-01", Variable.AIR_TEMPERATURE, float(value), position * SAMPLE_SECONDS
        )
        flagged += quality is not Quality.GOOD
    return flagged / len(values)


def watch_residual(frame: dict[str, Array]) -> Array:
    """Residuo con la reconstrucción reajustada a diario sobre los treinta días anteriores."""
    return rolling_residual(
        frame,
        TARGET,
        SOURCES,
        window=int(WINDOW_DAYS * 86400 / SAMPLE_SECONDS),
        refit_every=int(REFIT_DAYS * 86400 / SAMPLE_SECONDS),
    )


def main() -> None:
    frame = history()
    total = len(frame[TARGET])
    per_day = int(86400 / SAMPLE_SECONDS)
    healthy = frame[TARGET]
    print(f"Invernadero virtual: {DAYS} días, muestras de {SAMPLE_SECONDS / 60:.0f} min.")
    once = reconstruct(frame, TARGET, SOURCES, np.arange(WINDOW_DAYS * per_day, dtype=np.intp))
    print(f"Reconstrucción de «{TARGET}» desde {', '.join(SOURCES)}: residuo de {once.spread:.2f} °C.")

    residual = watch_residual(frame)
    pairs = residual[np.isfinite(residual)]
    print(f"Autocorrelación del residuo: {np.corrcoef(pairs[:-1], pairs[1:])[0, 1]:.3f}.")

    # Calibrar con los treinta días siguientes a la primera ventana y medir con lo que quede
    calibration = slice(WINDOW_DAYS * per_day, (WINDOW_DAYS + 30) * per_day)
    rest = slice((WINDOW_DAYS + 30) * per_day, total)
    watch = calibrate(residual[calibration], step_seconds=SAMPLE_SECONDS)
    measured = false_alarm_rate(watch, residual[rest])
    print(f"\nUmbral calibrado: {watch.threshold:.0f} (el valor de libro, 5, daría cientos al mes).")
    print(f"  tasa en el tramo de calibración: {watch.calibration_rate:.1f} al mes")
    print(f"  tasa en un tramo sano distinto:  {measured:.1f} al mes")

    fault_at = (WINDOW_DAYS + 30) * per_day + 2 * per_day
    delays: dict[str, float | None] = {}
    print(f"\n{'avería':<30} {'univariable':>12} {'reconstrucción':>16}")
    for name, broken in faults(healthy, fault_at).items():
        delay = delay_hours(watch, watch_residual(frame | {TARGET: broken}), fault_at)
        delays[name] = delay
        marked = univariate(broken[fault_at:])
        shown = "no la ve" if delay is None else f"{delay:.1f} h"
        print(f"{name:<30} {('no la ve' if marked == 0 else f'{marked:.0%}'):>12} {shown:>16}")

    audit = Audit(target=TARGET, watch=watch, measured_rate=measured, delays=delays)
    print(f"\n¿Sirve? {'sí' if audit.usable else 'no'}")
    destination = ROOT / "experiments/resultados"
    destination.mkdir(parents=True, exist_ok=True)
    path = destination / "vigilancia-sensores.md"
    path.write_text(audit.markdown(), encoding="utf-8")
    print(f"Ficha en {path}")


if __name__ == "__main__":
    main()
