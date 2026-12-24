"""Los tests marcados `db` borran y recrean el esquema `public`: exigen una base de datos
cuyo nombre termine en `_test`, para no tocar nunca la de trabajo."""

import os
from collections.abc import Iterator
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from biosphere.core.crops import CropProfile
from biosphere.models.greenhouse import CropParameters
from sqlalchemy import Engine, create_engine, make_url, text
from yaml import safe_load

ROOT = Path(__file__).parents[1]


@pytest.fixture(scope="session")
def tomato() -> CropParameters:
    """Parámetros del tomate leídos del perfil publicado, no inventados en el test."""
    profile = CropProfile.model_validate(safe_load((ROOT / "datasets/crops/tomato.yaml").read_text("utf-8")))
    return CropParameters.from_profile(profile)


@pytest.fixture(scope="session")
def alembic_config() -> Config:
    return Config(ROOT / "alembic.ini")


@pytest.fixture(scope="session")
def engine(alembic_config: Config) -> Iterator[Engine]:
    url = os.environ.get("BIOSPHERE_TEST_DATABASE_URL")
    if url is None:
        pytest.skip("Define BIOSPHERE_TEST_DATABASE_URL para ejecutar los tests de base de datos")
    if not (make_url(url).database or "").endswith("_test"):
        pytest.fail("La base de datos de test debe llamarse *_test")
    os.environ["BIOSPHERE_DATABASE_URL"] = url
    engine = create_engine(url)
    with engine.begin() as connection:
        connection.execute(text("DROP EXTENSION IF EXISTS timescaledb CASCADE"))
        connection.execute(text("DROP SCHEMA public CASCADE"))
        connection.execute(text("CREATE SCHEMA public"))
    engine.dispose()
    command.upgrade(alembic_config, "head")
    yield engine
    engine.dispose()
