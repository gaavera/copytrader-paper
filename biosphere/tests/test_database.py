from datetime import UTC, date, datetime, timedelta

import pytest
from alembic import command
from alembic.config import Config
from biosphere.backend.app import create_app
from biosphere.backend.config import Settings
from biosphere.database.schema import (
    TIME_SERIES,
    Actuator,
    ActuatorCommand,
    Base,
    Crop,
    CropCycle,
    Greenhouse,
    Sensor,
    SensorReading,
)
from biosphere.database.seed import ensure_admin, seed
from conftest import ROOT
from fastapi.testclient import TestClient
from sqlalchemy import Engine, func, select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

pytestmark = pytest.mark.db
NOW = datetime(2026, 1, 1, tzinfo=UTC)


@pytest.fixture(scope="module", autouse=True)
def seeded(engine: Engine) -> None:
    for _ in range(2):  # la segunda pasada comprueba la idempotencia
        with Session(engine) as session, session.begin():
            seed(session, ROOT / "datasets/crops")
            ensure_admin(session, "admin-de-esquema", "clave-de-pruebas")


def test_migration_matches_models(alembic_config: Config, engine: Engine) -> None:
    command.check(alembic_config)


def test_seed_is_idempotent(engine: Engine) -> None:
    with Session(engine) as session:
        counts = [
            session.scalar(select(func.count()).select_from(t)) for t in (Crop, Greenhouse, Sensor, Actuator)
        ]
    assert counts == [3, 2, 20, 16]


def test_published_crop_version_is_immutable(engine: Engine) -> None:
    with Session(engine) as session:
        crop = session.scalars(select(Crop)).first()
        assert crop is not None
        crop.profile = crop.profile | {"name": "otro"}
        session.flush()
        with pytest.raises(ValueError, match="versión"):
            seed(session, ROOT / "datasets/crops")


@pytest.mark.parametrize(
    ("changes", "constraint"),
    [
        ({"source": "predicted"}, "observational"),
        ({"source": "estimated"}, "observational"),
        ({"value": None}, "missing_is_bad"),
        ({"value": float("nan")}, "finite"),
        ({"sensor_id": "inexistente"}, "fk_sensor_reading"),
    ],
)
def test_database_rejects_invalid_readings(
    engine: Engine, changes: dict[str, object], constraint: str
) -> None:
    with Session(engine) as session:
        sensor_id = session.scalars(select(Sensor.id)).first()
        values = {"sensor_id": sensor_id, "ts": NOW, "value": 20.0, "quality": "good", "source": "simulated"}
        session.add(SensorReading(**(values | changes)))
        with pytest.raises(IntegrityError, match=constraint):
            session.flush()


def test_valid_reading_is_stored(engine: Engine) -> None:
    with Session(engine) as session:
        sensor_id = session.scalars(select(Sensor.id)).first()
        session.add(
            SensorReading(sensor_id=sensor_id, ts=NOW, value=20.0, quality="good", source="simulated")
        )
        session.flush()
        assert session.get(SensorReading, (sensor_id, NOW)) is not None


def test_applied_command_must_record_level(engine: Engine) -> None:
    with Session(engine) as session:
        session.add(
            ActuatorCommand(
                actuator_id=session.scalars(select(Actuator.id)).first(),
                origin="user",
                status="applied",
                requested_level=0.5,
                reason="test",
                issued_at=NOW,
                expires_at=NOW + timedelta(minutes=1),
            )
        )
        with pytest.raises(IntegrityError, match="applied_has_level"):
            session.flush()


def test_only_one_active_cycle_per_greenhouse(engine: Engine) -> None:
    with Session(engine) as session:
        greenhouse, crop = session.scalar(select(Greenhouse.id)), session.scalars(select(Crop.id)).first()
        for _ in range(2):
            session.add(
                CropCycle(
                    greenhouse_id=greenhouse, crop_id=crop, planted_on=date(2026, 1, 1), plants_per_m2=2.5
                )
            )
        with pytest.raises(IntegrityError, match="uq_crop_cycle_active"):
            session.flush()


def test_hypertables_when_timescale_is_available(engine: Engine) -> None:
    with engine.connect() as connection:
        if not connection.scalar(text("SELECT count(*) FROM pg_extension WHERE extname = 'timescaledb'")):
            pytest.skip("PostgreSQL sin TimescaleDB")
        found = connection.scalars(text("SELECT hypertable_name FROM timescaledb_information.hypertables"))
        assert set(found) == set(TIME_SERIES)


def test_api_serves_database_content(engine: Engine) -> None:
    settings = Settings(
        database_url=engine.url.render_as_string(hide_password=False),  # type: ignore[arg-type]
        secret_key="clave-de-prueba-de-al-menos-32-caracteres",  # type: ignore[arg-type]
    )
    with TestClient(create_app(settings)) as client:
        assert client.get("/health").json() == {"status": "ok", "device_mode": "simulated"}
        assert client.get("/ready").status_code == 200
        login = client.post(
            "/api/v1/auth/login", json={"username": "admin-de-esquema", "password": "clave-de-pruebas"}
        )
        assert login.json() == {"username": "admin-de-esquema", "role": "admin"}
        assert len(client.get("/api/v1/catalog/variables").json()) == 10
        assert len(client.get("/api/v1/catalog/actuators").json()) == 8
        assert {c["slug"] for c in client.get("/api/v1/crops").json()} == {"tomato", "lettuce", "pepper"}
        tomato = client.get("/api/v1/crops/tomato").json()
        assert tomato["root_zone"]["ec"]["source"] == "OKSTATE-6722"
        assert client.get("/api/v1/crops/mango").status_code == 404


def test_migration_is_reversible(alembic_config: Config, engine: Engine) -> None:
    # Va la última: vacía las tablas.
    engine.dispose()
    command.downgrade(alembic_config, "base")
    with engine.connect() as connection:
        left = connection.scalars(text("SELECT tablename FROM pg_tables WHERE schemaname = 'public'"))
        assert not set(left) & set(Base.metadata.tables)
    engine.dispose()
    command.upgrade(alembic_config, "head")
