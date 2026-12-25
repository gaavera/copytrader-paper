"""El filtro de conjunto: que acerque el estado a la verdad y que rechace lo que no debe creerse."""

from pathlib import Path

import numpy as np
import pytest
from biosphere.core.provenance import Provenance
from biosphere.models import bioreactor, twin, wastewater
from biosphere.models.assimilation import MINIMUM_MEMBERS, EnsembleFilter, relative_noise
from biosphere.models.instruments import Condition, Reading, SensorSpec
from biosphere.models.twin import SensorBinding, TwinSpec

LABORATORY = Path(__file__).resolve().parents[1] / "datasets/twins/biorreactor-laboratorio.yaml"
MODEL = bioreactor.Driver(start_substrate=20.0)
#: Verdad con un organismo más rápido del que cree el modelo: el sesgo que el filtro debe compensar.
TRUTH = bioreactor.Driver(organism=bioreactor.Organism(mu_max=0.52), start_substrate=20.0)


def filter_for(driver=MODEL, spec=None, seed=4, **kwargs) -> EnsembleFilter:
    options = {
        "members": 16,
        "process_noise": relative_noise(driver.initial(), 0.03),
        "inflation": 1.05,
    } | kwargs
    return EnsembleFilter(driver, spec or twin.load(LABORATORY), np.random.default_rng(seed), **options)


def test_assimilation_beats_running_blind_when_the_model_is_biased() -> None:
    """El criterio de la subfase: con un parámetro equivocado, asimilar debe acercar a la verdad."""
    spec = twin.load(LABORATORY)
    rng = np.random.default_rng(4)
    real = twin.Twin(spec, TRUTH, rng)
    blind = twin.Twin(spec, MODEL, rng)
    instrument = filter_for()

    blind_error, filtered_error = [], []
    for _ in range(24):  # doce horas en pasos de media hora
        readings = real.advance(1800.0)
        blind.advance(1800.0)
        instrument.forecast(real.inputs(), 1800.0)
        analysis = instrument.assimilate(readings)
        truth = real.truth()["biomass"]
        blind_error.append(blind.truth()["biomass"] - truth)
        filtered_error.append(instrument.estimate()["biomass"] - truth)

    blind_rmse = float(np.sqrt(np.mean(np.square(blind_error))))
    filtered_rmse = float(np.sqrt(np.mean(np.square(filtered_error))))
    assert filtered_rmse < 0.5 * blind_rmse  # medido: 0,58 frente a 1,41 g/L
    # Pero el sesgo sigue ahí: el filtro va por detrás de la verdad y no la alcanza
    assert filtered_rmse > 0.1
    assert analysis.origin is Provenance.ESTIMATED
    assert not analysis.uncertain


def test_a_faulty_sensor_is_never_assimilated() -> None:
    """Regla de seguridad: una lectura inservible arrastraría el estado a un valor inventado."""
    instrument = filter_for()
    real = twin.Twin(twin.load(LABORATORY), TRUTH, np.random.default_rng(9))
    real.sensors["DO-01"].fail()
    instrument.forecast(real.inputs(), 600.0)
    before = instrument.mean
    analysis = instrument.assimilate(real.advance(600.0))
    assert "DO-01" in analysis.rejected
    assert analysis.rejected["DO-01"] == "calidad bad"
    assert "DO-01" not in analysis.assimilated
    assert instrument.mean != before  # los demás sensores sí se usan


def test_readings_that_do_not_belong_or_have_no_uncertainty_are_rejected() -> None:
    instrument = filter_for()
    intruder = Reading("XX-99", 1.0, "g/L", Condition.NOMINAL, 60.0, 0.1)
    exact = Reading("DO-01", 1.0, "g/L", Condition.NOMINAL, 60.0, 0.0)
    before = instrument.mean
    analysis = instrument.assimilate([intruder, exact])
    assert analysis.rejected == {
        "XX-99": "no pertenece a este gemelo",
        "DO-01": "sin incertidumbre declarada",
    }
    assert analysis.assimilated == ()
    assert instrument.mean == before  # sin lecturas utilizables, el estado no se toca
    assert analysis.innovation == {}


def test_the_update_narrows_the_ensemble_and_records_the_innovation() -> None:
    instrument = filter_for()
    real = twin.Twin(twin.load(LABORATORY), TRUTH, np.random.default_rng(2))
    instrument.forecast(real.inputs(), 1800.0)
    before = instrument.spread
    analysis = instrument.assimilate(real.advance(1800.0))
    assert sum(instrument.spread) < sum(before)  # medir reduce la incertidumbre
    assert set(analysis.innovation) == set(analysis.assimilated)
    assert any(value != 0 for value in analysis.innovation.values())


def test_the_ensemble_never_leaves_the_physical_domain() -> None:
    """Ni el ruido de proceso ni la corrección pueden dejar una concentración negativa."""
    instrument = filter_for(process_noise=relative_noise(MODEL.initial(), 0.5))
    real = twin.Twin(twin.load(LABORATORY), TRUTH, np.random.default_rng(1))
    for _ in range(6):
        instrument.forecast(real.inputs(), 600.0)
        instrument.assimilate(real.advance(600.0))
    assert np.all(instrument.members >= 0)
    assert all(value >= 0 for value in instrument.estimate().values())


def test_the_same_filter_works_on_the_water_plant() -> None:
    """Universalidad: el filtro no sabe qué sistema tiene delante."""
    spec = TwinSpec(
        name="depuradora",
        system="aguas",
        sensors=(
            SensorBinding("AN-01", "ammonium", SensorSpec("AN-01", "kg/m³", 0.0, 0.1, noise=0.002)),
            SensorBinding("SS-01", "mlss", SensorSpec("SS-01", "kg/m³", 0.0, 10.0, noise=0.05)),
        ),
        constants={"flow": 1000.0, "cod": 0.4, "ammonium": 0.04},
    )
    model = wastewater.Driver(start_sludge=2.0)
    real = twin.Twin(spec, wastewater.Driver(start_sludge=3.0), np.random.default_rng(7))
    instrument = filter_for(driver=model, spec=spec, process_noise=relative_noise(model.initial(), 0.02))
    start = abs(instrument.estimate()["mlss"] - real.truth()["mlss"])
    for _ in range(8):  # dos horas en pasos de un cuarto de hora
        instrument.forecast(real.inputs(), 900.0)
        analysis = instrument.assimilate(real.advance(900.0))
    assert set(analysis.assimilated) == {"AN-01", "SS-01"}
    assert abs(instrument.estimate()["mlss"] - real.truth()["mlss"]) < 0.5 * start


def test_the_same_seed_gives_the_same_analysis() -> None:
    real = twin.Twin(twin.load(LABORATORY), TRUTH, np.random.default_rng(3))
    readings = real.advance(600.0)
    first, second = filter_for(seed=5), filter_for(seed=5)
    for instrument in (first, second):
        instrument.forecast(real.inputs(), 600.0)
    assert first.assimilate(readings).state == second.assimilate(readings).state


@pytest.mark.parametrize(
    ("options", "message"),
    [
        ({"members": MINIMUM_MEMBERS - 1}, "al menos"),
        ({"inflation": 0.9}, "encoger"),
        ({"process_noise": (1.0, 2.0)}, "debe declarar"),
        ({"process_noise": (-1.0,) * 5}, "no puede ser negativo"),
    ],
)
def test_an_unusable_configuration_is_rejected(options: dict, message: str) -> None:
    with pytest.raises(ValueError, match=message):
        filter_for(**options)


def test_relative_noise_needs_a_sensible_fraction() -> None:
    assert relative_noise((100.0, 0.0), 0.01) == (1.0, 1e-9)
    for bad in (0.0, 1.0, 1.5):
        with pytest.raises(ValueError, match="fracción"):
            relative_noise((1.0,), bad)
