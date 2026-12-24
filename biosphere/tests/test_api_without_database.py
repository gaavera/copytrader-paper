from biosphere.backend.app import create_app
from biosphere.backend.config import Settings
from fastapi.testclient import TestClient


def test_api_is_alive_but_not_ready_without_database() -> None:
    settings = Settings(database_url="postgresql+psycopg://u:p@127.0.0.1:1/x")  # type: ignore[arg-type]
    with TestClient(create_app(settings)) as client:
        assert client.get("/health").status_code == 200
        assert client.get("/ready").status_code == 503
