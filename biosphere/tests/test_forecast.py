"""Predicción con banda: que la banda valga lo que promete, y que se note cuando no."""

from pathlib import Path

import numpy as np
import pytest
from biosphere.core.provenance import Provenance
from biosphere.models import bioreactor, twin
from biosphere.models.assimilation import EnsembleFilter, relative_noise
from biosphere.models.forecast import Band, calibration, predict

LABORATORY = Path(__file__).resolve().parents[1] / "datasets/twins/biorreactor-laboratorio.yaml"
MODEL = bioreactor.Driver(start_substrate=20.0)


def setup(noise: float, members: int = 16, seed: int = 4) -> tuple[twin.Twin, EnsembleFilter]:
    spec = twin.load(LABORATORY)
    rng = np.random.default_rng(seed)
    real = twin.Twin(spec, MODEL, rng)
    filtered = EnsembleFilter(
        MODEL,
        spec,
        rng,
        members=members,
        process_noise=relative_noise(MODEL.initial(), noise),
        inflation=1.05,
    )
    return real, filtered


def rehearse(real: twin.Twin, filtered: EnsembleFilter, rounds: int = 14) -> list[Band]:
    """Predice una hora por delante, avanza esa hora asimilando, y guarda la banda y la verdad."""
    bands, truth = [], []
    for _ in range(rounds):
        bands.append(predict(filtered, real.inputs(), [3600.0], level=0.8).at(3600.0)["biomass"])
        for _ in range(2):
            readings = real.advance(1800.0)
            filtered.forecast(real.inputs(), 1800.0)
            filtered.assimilate(readings)
        truth.append(real.truth()["biomass"])
    return bands, truth  # type: ignore[return-value]


def test_a_well_declared_band_covers_what_it_promises() -> None:
    """Con el ruido de proceso bien declarado, la banda del 80 % contiene la verdad ~80 % de veces."""
    bands, truth = rehearse(*setup(0.10))
    result = calibration(bands, truth)
    assert result.honest
    assert 0.7 <= result.coverage <= 0.95
    assert result.count == len(bands)
    assert result.crps > 0


def test_declaring_too_little_uncertainty_is_detected() -> None:
    """Una banda estrecha parece mejor y es peor: la comprobación de cobertura lo destapa."""
    bands, truth = rehearse(*setup(0.03))
    narrow = calibration(bands, truth)
    assert not narrow.honest
    assert narrow.coverage < 0.5  # promete 0,8 y cumple mucho menos
    assert narrow.width < 0.5  # y encima parece más precisa


def test_a_prediction_is_a_question_not_an_advance() -> None:
    real, filtered = setup(0.10)
    before = filtered.members.copy()
    forecast = predict(filtered, real.inputs(), [1800.0, 3600.0])
    np.testing.assert_array_equal(filtered.members, before)  # el gemelo no se ha movido
    assert forecast.seconds == (1800.0, 3600.0)
    assert forecast.at(1800.0)["biomass"].origin is Provenance.PREDICTED


def test_the_band_widens_with_the_horizon() -> None:
    """Cuanto más lejos se mira, menos se sabe. Una banda que no crece es sospechosa."""
    real, filtered = setup(0.10)
    forecast = predict(filtered, real.inputs(), [1800.0, 3600.0, 7200.0])
    widths = [band.width for band in forecast.series("biomass")]
    assert widths == sorted(widths)
    # Crece, pero menos que proporcionalmente: al principio manda la dispersión que ya traía el
    # conjunto, y el cultivo todavía está en fase de latencia.
    assert 1.3 * widths[0] < widths[-1] < 4 * widths[0]
    for band in forecast.series("biomass"):
        assert band.lower <= band.median <= band.upper


def test_the_band_level_changes_its_width() -> None:
    real, filtered = setup(0.10)
    narrow = predict(filtered, real.inputs(), [3600.0], level=0.5).at(3600.0)["biomass"]
    wide = predict(filtered, real.inputs(), [3600.0], level=0.95).at(3600.0)["biomass"]
    assert wide.width > narrow.width


def test_the_process_noise_grows_with_the_root_of_time() -> None:
    """Avanzar una hora de golpe o en seis tandas debe dejar la misma incertidumbre."""
    _, filtered = setup(0.10)
    shape = (4000, len(filtered.noise))
    once = filtered.perturbation(3600.0, shape)
    split = sum(filtered.perturbation(600.0, shape) for _ in range(6))
    assert once.std(axis=0)[0] == pytest.approx(split.std(axis=0)[0], rel=0.05)


def test_crps_reduces_to_the_absolute_error_with_a_single_member() -> None:
    """Es lo que permite comparar una predicción con banda contra una sin ella."""
    alone = Band("biomass", 2.0, 2.0, 2.0, 0.8, (2.0,))
    assert alone.crps(3.5) == pytest.approx(1.5)
    assert alone.crps(2.0) == 0
    spread = Band("biomass", 2.0, 1.0, 3.0, 0.8, (1.0, 2.0, 3.0))
    assert spread.crps(2.0) < alone.crps(2.0) + 1  # con dispersión, el acierto exacto ya no es gratis
    assert spread.crps(10.0) < alone.crps(10.0)  # pero lejos del valor, dispersar ayuda


def test_calibration_refuses_mixed_or_empty_input() -> None:
    one = Band("biomass", 1.0, 0.5, 1.5, 0.8, (1.0,))
    other = Band("substrate", 1.0, 0.5, 1.5, 0.8, (1.0,))
    with pytest.raises(ValueError, match="al menos uno"):
        calibration([], [])
    with pytest.raises(ValueError, match="tantas bandas"):
        calibration([one], [1.0, 2.0])
    with pytest.raises(ValueError, match="misma magnitud"):
        calibration([one, other], [1.0, 1.0])


def test_an_impossible_forecast_request_is_rejected() -> None:
    real, filtered = setup(0.10)
    for level in (0.2, 1.0):
        with pytest.raises(ValueError, match="Nivel de banda"):
            predict(filtered, real.inputs(), [600.0], level=level)
    for horizon in ([], [600.0, 300.0], [0.0]):
        with pytest.raises(ValueError, match="creciente"):
            predict(filtered, real.inputs(), horizon)
