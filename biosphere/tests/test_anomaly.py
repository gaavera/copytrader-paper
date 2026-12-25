"""Vigilancia de sensores por reconstrucción: lo que la hace fiable, comprobado."""

import numpy as np
import pytest
from biosphere.experiments.sensor_watch import (
    SOURCES,
    TARGET,
    faults,
    history,
    univariate,
    watch_residual,
)
from biosphere.intelligence.anomaly import (
    MAXIMUM_THRESHOLD,
    SLACK,
    Watch,
    alarms,
    calibrate,
    delay_hours,
    design,
    false_alarm_rate,
    reconstruct,
    rolling_residual,
)
from biosphere.intelligence.evaluation import EvaluationError

DAY = 144  # muestras de 10 minutos
STEP = 600.0


@pytest.fixture(scope="module")
def frame() -> dict[str, np.typing.NDArray[np.float64]]:
    """Noventa días del invernadero virtual: treinta de ventana, treinta de calibración y treinta
    para medir. Se comparten entre los tests del módulo: generarlos cuesta unos segundos."""
    return history(days=90)


def _noise(n: int, *, seed: int = 0, scale: float = 1.0) -> np.typing.NDArray[np.float64]:
    return np.random.default_rng(seed).normal(0, scale, n)


def test_a_sensor_cannot_be_reconstructed_from_itself(frame: dict) -> None:
    """El error que deja ciego al detector: el sesgo entra por los dos lados y se cancela."""
    with pytest.raises(EvaluationError, match="a partir de sí misma"):
        reconstruct(frame, TARGET, (TARGET, "sustrato"), np.arange(DAY, dtype=np.intp))


def test_the_spread_comes_from_the_fitting_stretch_only(frame: dict) -> None:
    """Normalizar con la dispersión del tramo vigilado escondería justo lo que se busca."""
    fit = np.arange(15 * DAY, dtype=np.intp)
    model = reconstruct(frame, TARGET, SOURCES, fit)
    inputs = design(frame, SOURCES)
    doubled = frame[TARGET] + _noise(len(frame[TARGET]), scale=model.spread)
    residual = model.residual(inputs, doubled)
    # Con ruido añadido de una desviación, el residuo normalizado se dispersa por encima de uno
    assert residual[fit].std() > 1.2


def test_a_single_spike_does_not_raise_the_alarm() -> None:
    """Una nube mueve una lectura un instante; una avería la mueve y la deja movida."""
    watch = Watch(slack=SLACK, threshold=10.0, calibration_rate=0.0, samples=1000, step_seconds=STEP)
    spike = _noise(500, seed=1)
    spike[250] = 8.0  # ocho desviaciones de golpe, y se acabó
    assert not alarms(watch, spike)


def test_a_small_sustained_shift_does_raise_it() -> None:
    """Medio grado sostenido acaba sumando, que es para lo que sirve el acumulado."""
    watch = Watch(slack=SLACK, threshold=10.0, calibration_rate=0.0, samples=1000, step_seconds=STEP)
    sustained = _noise(500, seed=1) + 1.0
    found = alarms(watch, sustained)
    assert found and found[0] < 100


def test_the_alarm_resets_so_a_long_fault_is_reported_more_than_once() -> None:
    watch = Watch(slack=SLACK, threshold=5.0, calibration_rate=0.0, samples=1000, step_seconds=STEP)
    assert len(alarms(watch, np.full(500, 2.0))) > 1


def test_not_a_number_is_skipped_instead_of_breaking_the_accumulator() -> None:
    watch = Watch(slack=SLACK, threshold=10.0, calibration_rate=0.0, samples=100, step_seconds=STEP)
    with_holes = np.full(300, 1.0)
    with_holes[::10] = np.nan
    assert alarms(watch, with_holes)  # los huecos no impiden detectar el desvío


def test_calibration_needs_as_many_days_as_the_rate_it_promises() -> None:
    """Pedir una falsa alarma al mes con diez días es pedir «ninguna en diez días», que es otra cosa.

    Medido: con diez días el umbral sale en 793 en vez de 107, y un sesgo de un grado deja de
    detectarse. La pregunta mal hecha devuelve un umbral inútil sin avisar, así que se avisa.
    """
    with pytest.raises(EvaluationError, match="30 días sanos"):
        calibrate(_noise(10 * DAY), step_seconds=STEP)
    # Con diez días se puede calibrar una tasa de tres al mes, que es lo que esos datos sostienen
    assert calibrate(_noise(10 * DAY), step_seconds=STEP, target_per_month=3.0).threshold > 0


def test_a_residual_that_cannot_be_watched_is_refused() -> None:
    """Si ni el umbral máximo baja de la tasa pedida, el residuo no sirve y se dice."""
    hopeless = np.full(30 * DAY, 50.0)  # desviado siempre: no hay umbral que valga
    with pytest.raises(EvaluationError, match="no sirve para vigilar"):
        calibrate(hopeless, step_seconds=STEP)


def test_the_calibrated_threshold_is_far_above_the_textbook_one(frame: dict) -> None:
    """La razón de calibrar: el residuo está autocorrelacionado y el CUSUM supone lo contrario."""
    residual = watch_residual(frame)
    pairs = residual[np.isfinite(residual)]
    assert float(np.corrcoef(pairs[:-1], pairs[1:])[0, 1]) > 0.9  # ni de lejos independientes
    watch = calibrate(residual[30 * DAY : 60 * DAY], step_seconds=STEP)
    assert watch.threshold > 20  # el valor de libro, 5, dispararía sin parar
    assert watch.threshold < MAXIMUM_THRESHOLD


def test_refitting_keeps_the_calibration_valid(frame: dict) -> None:
    """Sin reajuste, el umbral calibrado caduca porque el cultivo cambia la relación entre variables.

    Medido sobre estos mismos 90 días: con una reconstrucción ajustada una sola vez, un umbral
    calibrado para una falsa alarma al mes da del orden de diecisiete en el tramo siguiente. Con
    reajuste diario, la tasa medida se queda donde se pidió.
    """
    rolling = watch_residual(frame)
    watch = calibrate(rolling[30 * DAY : 60 * DAY], step_seconds=STEP)
    assert false_alarm_rate(watch, rolling[60 * DAY :]) <= 5.0

    fixed_model = reconstruct(frame, TARGET, SOURCES, np.arange(30 * DAY, dtype=np.intp))
    fixed = fixed_model.residual(design(frame, SOURCES), frame[TARGET])
    stale = calibrate(fixed[30 * DAY : 60 * DAY], step_seconds=STEP)
    assert false_alarm_rate(stale, fixed[60 * DAY :]) > 5.0  # el residuo ya no es el que se calibró


def test_it_catches_what_the_per_sensor_check_cannot(frame: dict) -> None:
    """El resultado que justifica la subfase, con las averías que de verdad ocurren."""
    watch = calibrate(watch_residual(frame)[30 * DAY : 60 * DAY], step_seconds=STEP)
    fault_at = 62 * DAY
    for name, broken in faults(frame[TARGET], fault_at).items():
        assert univariate(broken[fault_at:]) == 0.0, f"{name}: el control por sensor la vería"
        delay = delay_hours(watch, watch_residual(frame | {TARGET: broken}), fault_at)
        assert delay is not None, f"{name}: la reconstrucción tendría que verla"
        assert delay <= 7 * 24, f"{name}: tarda {delay} h, demasiado"


def test_a_slow_drift_takes_days_and_that_is_declared(frame: dict) -> None:
    """Lo que este detector no resuelve: mientras la deriva es pequeña, es ruido.

    Para eso está la calibración contra patrón, que la mide en una tarde.
    """
    watch = calibrate(watch_residual(frame)[30 * DAY : 60 * DAY], step_seconds=STEP)
    fault_at = 62 * DAY
    injected = faults(frame[TARGET], fault_at)
    slow = delay_hours(
        watch, watch_residual(frame | {TARGET: injected["deriva de 4 °C en 30 días"]}), fault_at
    )
    quick = delay_hours(watch, watch_residual(frame | {TARGET: injected["sesgo de +3 °C"]}), fault_at)
    assert slow is not None and quick is not None
    assert slow > 24  # días, no horas
    assert slow > 3 * quick  # y mucho peor que con un sesgo de golpe


def test_a_fault_that_never_shows_reports_none() -> None:
    watch = Watch(slack=SLACK, threshold=1e9, calibration_rate=0.0, samples=100, step_seconds=STEP)
    assert delay_hours(watch, np.full(500, 3.0), 10) is None


def test_missing_columns_are_named(frame: dict) -> None:
    with pytest.raises(EvaluationError, match="Faltan columnas"):
        design(frame, ("aire", "inventada"))


def test_a_window_shorter_than_the_refit_makes_no_sense(frame: dict) -> None:
    with pytest.raises(EvaluationError, match="no tiene sentido"):
        rolling_residual(frame, TARGET, SOURCES, window=DAY, refit_every=2 * DAY)


def test_a_series_shorter_than_the_window_is_refused(frame: dict) -> None:
    short = {name: values[: 5 * DAY] for name, values in frame.items()}
    with pytest.raises(EvaluationError, match="no se llena una ventana"):
        rolling_residual(short, TARGET, SOURCES, window=10 * DAY, refit_every=DAY)


def test_the_first_window_has_no_residual_because_there_is_nothing_to_fit_with(frame: dict) -> None:
    residual = rolling_residual(frame, TARGET, SOURCES, window=10 * DAY, refit_every=DAY)
    assert np.isnan(residual[: 10 * DAY]).all()
    assert np.isfinite(residual[10 * DAY :]).all()
