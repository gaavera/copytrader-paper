"""Calibración: qué se puede afirmar con los patrones que hay, y qué no."""

import math
from datetime import UTC, datetime, timedelta

import pytest
from biosphere.iot.calibration import Fit, Point, drift_per_day, fit, next_due, status

DAY = timedelta(days=1)
NOW = datetime(2026, 6, 1, 9, 0, tzinfo=UTC)


def point(reference: float, measured: float, *, at: datetime = NOW, standard: str = "tampón 7,00") -> Point:
    return Point(at, reference, measured, standard)


def test_one_point_corrects_the_zero_and_claims_nothing_else() -> None:
    """La regla que más se incumple: una recta no se deduce de un punto."""
    single = fit([point(7.0, 7.12)])
    assert single.offset == pytest.approx(0.12)
    assert single.gain == 1.0
    assert single.single_point
    assert single.correct(7.12) == pytest.approx(7.0)
    assert single.correct(4.0) == pytest.approx(3.88)  # misma corrección en todo el recorrido


def test_two_points_give_gain_and_offset() -> None:
    """Dos patrones distintos sí permiten una recta: 4,00 y 7,00, los tampones de siempre."""
    two = fit([point(4.0, 4.10, standard="tampón 4,00"), point(7.0, 7.25)])
    assert not two.single_point
    assert two.gain == pytest.approx((7.25 - 4.10) / (7.0 - 4.0))
    assert two.correct(4.10) == pytest.approx(4.0)
    assert two.correct(7.25) == pytest.approx(7.0)
    assert two.covers(5.5) and not two.covers(9.0)  # fuera de los patrones es extrapolar


def test_repeated_standards_only_average_the_zero() -> None:
    """Tres medidas del mismo tampón son repetibilidad, no un segundo punto de la recta."""
    repeated = fit([point(7.0, 7.10), point(7.0, 7.14), point(7.0, 7.12)])
    assert repeated.single_point
    assert repeated.offset == pytest.approx(0.12)
    assert repeated.residual > 0  # la dispersión entre repeticiones sí se mide


def test_the_residual_measures_what_the_line_does_not_explain() -> None:
    clean = fit([point(0.0, 0.0), point(5.0, 5.0), point(10.0, 10.0)])
    noisy = fit([point(0.0, 0.1), point(5.0, 4.8), point(10.0, 10.2)])
    assert clean.residual == pytest.approx(0, abs=1e-12)
    assert noisy.residual > 0.1
    assert noisy.gain == pytest.approx(1.01, abs=0.05)


def test_drift_needs_two_calibrations_in_time() -> None:
    """Con una sola calibración no hay deriva que medir, y decir cero sería afirmar que no deriva."""
    first = fit([point(7.0, 7.00, at=NOW - 60 * DAY)])
    second = fit([point(7.0, 7.06, at=NOW - 30 * DAY)])
    assert drift_per_day([first]) is None
    assert drift_per_day([first, second]) == pytest.approx(0.06 / 30)
    assert drift_per_day([second, first]) == pytest.approx(0.06 / 30)  # el orden no importa
    # Dos calibraciones el mismo día no dan ritmo: no hay tiempo entre ellas
    assert drift_per_day([first, fit([point(7.0, 7.02, at=NOW - 60 * DAY)])]) is None


def test_a_sensor_never_calibrated_is_overdue_by_definition() -> None:
    empty = status([], NOW)
    assert empty.overdue
    assert empty.last is None and empty.due_in_days is None
    assert empty.expected_error is None
    assert empty.calibrations == 0
    assert next_due([]) is None


def test_the_interval_decides_when_it_is_due() -> None:
    recent = fit([point(7.0, 7.02, at=NOW - 10 * DAY)])
    fresh = status([recent], NOW, interval_days=90)
    assert not fresh.overdue
    assert fresh.due_in_days == pytest.approx(80)
    assert next_due([recent], interval_days=90) == NOW + 80 * DAY
    assert status([recent], NOW, interval_days=5).overdue  # el mismo sensor, otro criterio


def test_the_expected_error_grows_with_the_days_since_the_last_calibration() -> None:
    """Es la cifra que permite decir si un dato de hace tres meses se puede defender."""
    history = [
        fit([point(7.0, 7.00, at=NOW - 120 * DAY)]),
        fit([point(7.0, 7.09, at=NOW - 30 * DAY)]),
    ]
    state = status(history, NOW)
    assert state.drift_per_day == pytest.approx(0.09 / 90)
    assert state.expected_error == pytest.approx(0.001 * 30, abs=1e-3)
    assert state.days_since == pytest.approx(30)
    assert state.calibrations == 2


@pytest.mark.parametrize(
    ("call", "message"),
    [
        (lambda: fit([]), "Sin puntos"),
        (lambda: Point(datetime(2026, 1, 1), 7.0, 7.0), "zona horaria"),  # noqa: DTZ001
        (lambda: Point(NOW, 7.0, math.nan), "no finitos"),
        (lambda: status([], NOW, interval_days=0), "positivo"),
        (lambda: status([], datetime(2026, 1, 1)), "zona horaria"),  # noqa: DTZ001
        (lambda: status([fit([point(7.0, 7.0, at=NOW + DAY)])], NOW), "futuro"),
    ],
)
def test_impossible_calibrations_are_rejected(call, message: str) -> None:
    with pytest.raises(ValueError, match=message):
        call()


def test_a_fit_is_data_not_an_opinion() -> None:
    """Sin patrón declarado no hay trazabilidad: el campo existe y se conserva."""
    traced = point(4.0, 4.05, standard="NIST SRM 186")
    assert traced.standard == "NIST SRM 186"
    assert isinstance(fit([traced]), Fit)
