from datetime import UTC, datetime, timedelta

import pytest
from biosphere.backend.config import Settings
from biosphere.core.actuators import ActuatorType
from biosphere.core.crops import Evidence, Range, load_crops
from biosphere.core.ports import Command, CommandOrigin, Estimate, Reading
from biosphere.core.provenance import Provenance, Quality
from biosphere.core.variables import Variable
from conftest import ROOT
from pydantic import ValidationError

NOW = datetime(2026, 1, 1, tzinfo=UTC)


def _reading(**changes: object) -> Reading:
    values = {
        "sensor_id": "s1",
        "variable": Variable.PH,
        "value": 6.0,
        "ts": NOW,
        "quality": Quality.GOOD,
        "source": Provenance.SIMULATED,
    }
    return Reading(**(values | changes))  # type: ignore[arg-type]


@pytest.mark.parametrize("source", [Provenance.PREDICTED, Provenance.ESTIMATED])
def test_model_output_cannot_become_a_reading(source: Provenance) -> None:
    with pytest.raises(ValueError, match="procedencia"):
        _reading(source=source)


def test_measurement_cannot_become_an_estimate() -> None:
    with pytest.raises(ValueError, match="medición"):
        Estimate("biomasa", "kg/m²", 1.0, None, None, NOW, Provenance.MEASURED, "v1")


def test_reading_rejects_naive_time_and_unflagged_gaps() -> None:
    with pytest.raises(ValueError, match="zona horaria"):
        _reading(ts=datetime(2026, 1, 1))  # noqa: DTZ001
    with pytest.raises(ValueError, match="bad"):
        _reading(value=None)
    with pytest.raises(ValueError, match="finito"):
        _reading(value=float("nan"))


@pytest.mark.parametrize(("level", "ttl"), [(1.01, 60), (-0.1, 60), (float("nan"), 60), (0.5, 0)])
def test_command_rejects_invalid_orders(level: float, ttl: int) -> None:
    with pytest.raises(ValueError):
        Command("a1", ActuatorType.FAN, level, CommandOrigin.USER, "test", NOW, NOW + timedelta(seconds=ttl))


def test_hardware_mode_is_refused() -> None:
    with pytest.raises(ValidationError, match="hardware"):
        Settings(database_url="postgresql+psycopg://u:p@localhost/x", device_mode="hardware")  # type: ignore[arg-type]


def test_crop_profiles_are_complete_and_declare_evidence() -> None:
    crops = load_crops(ROOT / "datasets/crops")
    assert {c.slug for c in crops} == {"tomato", "lettuce", "pepper"}
    for crop in crops:
        evidence = {p.evidence for p in crop.parameters().values()}
        assert evidence == {Evidence.REFERENCE, Evidence.DEMO}


def test_reference_without_source_is_invalid() -> None:
    with pytest.raises(ValidationError, match="source"):
        Range(min=1, max=2, unit="-", evidence=Evidence.REFERENCE)
