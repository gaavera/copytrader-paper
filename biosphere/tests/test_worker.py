"""Ejecutor de la cola y la API que la expone, de punta a punta.

Aquí no hay procesos separados: eso ya está probado en `tests/test_queue.py`, que es donde vive la
garantía. Lo que se comprueba aquí es que el ejecutor hace el cálculo que dice, que una petición mal
formada no se reintenta, y que la API encola sin calcular nada.
"""

from datetime import UTC, datetime, timedelta

import pytest
from biosphere.backend.app import create_app
from biosphere.backend.config import Settings
from biosphere.backend.engine import GreenhouseRunner
from biosphere.backend.worker import MAX_SCENARIOS, Worker
from biosphere.database.passwords import hash_password
from biosphere.database.queue import claim, counts, enqueue, recover_expired
from biosphere.database.schema import Greenhouse, Job, JobStatus, User
from biosphere.database.seed import seed
from conftest import ROOT
from fastapi.testclient import TestClient
from sqlalchemy import Engine, delete, func, select
from sqlalchemy.orm import Session

pytestmark = pytest.mark.db

NOW = datetime.now(UTC)
PASSWORD = "contrasena-de-prueba"
SCENARIO = {
    "strategy": "automatic",
    "outdoor_temperature": 18.0,
    "initial_moisture": 45.0,
    "initial_biomass": 0.02,
    "nutrient_ec": 2.4,
}


@pytest.fixture(scope="module")
def prepared(engine: Engine) -> int:
    with Session(engine) as session, session.begin():
        seed(session, ROOT / "datasets/crops")
        session.execute(delete(User))
        for role in ("viewer", "operator"):
            session.add(User(username=role, password_hash=hash_password(PASSWORD), role=role))
        greenhouse_id = session.scalar(select(func.min(Greenhouse.id)))
    assert greenhouse_id is not None
    with Session(engine, expire_on_commit=False) as session, session.begin():
        runner = GreenhouseRunner(session, session.get_one(Greenhouse, greenhouse_id), NOW, history_days=1)
        runner.advance(session, NOW)
    return int(greenhouse_id)


@pytest.fixture(autouse=True)
def empty_queue(engine: Engine, prepared: int) -> None:
    with Session(engine) as session, session.begin():
        session.execute(delete(Job))


@pytest.fixture(scope="module")
def client(engine: Engine, prepared: int):  # type: ignore[no-untyped-def]
    settings = Settings(
        database_url=engine.url.render_as_string(hide_password=False),  # type: ignore[arg-type]
        secret_key="clave-de-prueba-de-al-menos-32-caracteres",
    )
    with TestClient(create_app(settings)) as client:
        yield client


def _login(client: TestClient, role: str) -> None:
    response = client.post("/api/v1/auth/login", json={"username": role, "password": PASSWORD})
    assert response.status_code == 200, response.text


def test_the_worker_runs_a_sweep_and_stores_its_results(engine: Engine) -> None:
    payload = {
        "crop": "lettuce",
        "days": 1,
        "scenarios": [SCENARIO | {"outdoor_temperature": 15.0 + i} for i in range(3)],
    }
    with Session(engine) as session, session.begin():
        job = enqueue(session, "barrido", payload, now=NOW, username="operator")
        job_id = job.id
    assert Worker(engine, "ejecutor-de-prueba").run_one(NOW) is True
    with Session(engine) as session:
        done = session.get_one(Job, job_id)
        assert done.status == JobStatus.DONE
        assert done.progress == 1.0
        assert done.error is None
        assert done.result is not None
        results = done.result["results"]
        assert len(results) == 3
        # Cada resultado dice de qué escenario sale: en un barrido no basta con el orden
        assert [r["scenario"]["outdoor_temperature"] for r in results] == [15.0, 16.0, 17.0]
        # Y es el mismo resultado que da el gemelo, con sus campos, no un resumen inventado
        assert {"totals", "cost", "points", "max_fungal_risk"} <= set(results[0]["result"])
        # Más calor, más gasto de refrigeración: el barrido sirve para ver justo esto
        assert results[0]["result"]["cost"] != results[2]["result"]["cost"]


def test_an_empty_queue_is_not_an_error(engine: Engine) -> None:
    assert Worker(engine, "ejecutor-de-prueba").run_one(NOW) is False


def test_a_bad_payload_fails_once_and_is_not_retried(engine: Engine) -> None:
    """Repetir una petición inválida daría el mismo error: gastar los tres intentos no aporta nada."""
    with Session(engine) as session, session.begin():
        job_id = enqueue(session, "barrido", {"crop": "lettuce"}, now=NOW, max_attempts=3).id
    assert Worker(engine, "ejecutor-de-prueba").run_one(NOW) is True
    with Session(engine) as session:
        failed = session.get_one(Job, job_id)
        assert failed.status == JobStatus.FAILED
        assert failed.attempts == 1 < failed.max_attempts
        assert failed.error is not None and "ValidationError" in failed.error


def test_an_unknown_crop_is_a_bad_request_not_a_crash(engine: Engine) -> None:
    with Session(engine) as session, session.begin():
        job_id = enqueue(
            session, "barrido", {"crop": "platanera", "days": 1, "scenarios": [SCENARIO]}, now=NOW
        ).id
    assert Worker(engine, "ejecutor-de-prueba").run_one(NOW) is True
    with Session(engine) as session:
        failed = session.get_one(Job, job_id)
        assert failed.status == JobStatus.FAILED
        assert failed.error is not None and "platanera" in failed.error


def test_the_worker_only_takes_what_it_knows(engine: Engine) -> None:
    """Un trabajo de un tipo desconocido se queda en la cola: otro ejecutor podrá hacerlo."""
    with Session(engine) as session, session.begin():
        enqueue(session, "optimizacion", {"greenhouse_id": 1}, now=NOW)
    assert Worker(engine, "ejecutor-parcial", kinds=("barrido",)).run_one(NOW) is False
    with Session(engine) as session:
        assert counts(session).pending == 1


def test_a_worker_cannot_be_asked_for_a_kind_it_does_not_have(engine: Engine) -> None:
    with pytest.raises(ValueError, match="no sabe hacer"):
        Worker(engine, "ejecutor", kinds=("inventado",))


def test_the_worker_optimises_a_real_greenhouse(engine: Engine, prepared: int) -> None:
    with Session(engine) as session, session.begin():
        job_id = enqueue(session, "optimizacion", {"greenhouse_id": prepared}, now=NOW).id
    assert Worker(engine, "ejecutor-de-prueba").run_one(NOW) is True
    with Session(engine) as session:
        done = session.get_one(Job, job_id)
        assert done.status == JobStatus.DONE, done.error
        assert done.result is not None
        strategies = done.result["strategies"]
        assert strategies and {"settings", "totals"} <= set(strategies[0])


def test_the_api_queues_without_calculating(client: TestClient, engine: Engine) -> None:
    """La petición tiene que volver al momento: el cálculo es cosa del ejecutor."""
    _login(client, "operator")
    body = {"kind": "barrido", "payload": {"crop": "lettuce", "days": 30, "scenarios": [SCENARIO] * 40}}
    response = client.post("/api/v1/jobs", json=body)
    assert response.status_code == 202
    queued = response.json()
    assert queued["status"] == "pending"
    assert queued["username"] == "operator"
    assert queued["result"] is None
    assert queued["progress"] == 0.0

    seen = client.get(f"/api/v1/jobs/{queued['id']}")
    assert seen.status_code == 200
    assert seen.json()["kind"] == "barrido"
    assert client.get("/api/v1/queue").json()["pending"] == 1
    assert [j["id"] for j in client.get("/api/v1/jobs", params={"status": "pending"}).json()] == [
        queued["id"]
    ]


def test_a_viewer_cannot_queue_work(client: TestClient) -> None:
    _login(client, "viewer")
    body = {"kind": "barrido", "payload": {"crop": "lettuce", "days": 1, "scenarios": [SCENARIO]}}
    assert client.post("/api/v1/jobs", json=body).status_code == 403
    assert client.get("/api/v1/queue").status_code == 200  # consultar sí puede


def test_an_unknown_greenhouse_is_refused_when_queueing(client: TestClient) -> None:
    """Mejor un 404 ahora que un trabajo que falla dentro de media hora."""
    _login(client, "operator")
    body = {"kind": "optimizacion", "payload": {"greenhouse_id": 9999}}
    assert client.post("/api/v1/jobs", json=body).status_code == 404


def test_an_unknown_kind_is_refused_by_the_api(client: TestClient) -> None:
    _login(client, "operator")
    assert client.post("/api/v1/jobs", json={"kind": "inventado", "payload": {}}).status_code == 422


def test_a_malformed_payload_never_reaches_the_queue(client: TestClient, engine: Engine) -> None:
    """La API valida con el mismo modelo que usa el ejecutor: no se encola lo que va a fallar."""
    _login(client, "operator")
    too_many = {"crop": "lettuce", "days": 1, "scenarios": [SCENARIO] * (MAX_SCENARIOS + 1)}
    assert client.post("/api/v1/jobs", json={"kind": "barrido", "payload": too_many}).status_code == 422
    no_crop = {"days": 1, "scenarios": [SCENARIO]}
    assert client.post("/api/v1/jobs", json={"kind": "barrido", "payload": no_crop}).status_code == 422
    with Session(engine) as session:
        assert counts(session).total == 0


def test_a_job_abandoned_mid_calculation_is_picked_up_by_another_worker(engine: Engine) -> None:
    """La pieza que cierra el criterio de salida, vista desde el ejecutor.

    Un primer ejecutor reclama y desaparece sin decir nada. Pasado el arrendamiento, otro recoge el
    trabajo y lo termina, con el intento ya gastado por el primero.
    """
    payload = {"crop": "lettuce", "days": 1, "scenarios": [SCENARIO]}
    with Session(engine) as session, session.begin():
        job_id = enqueue(session, "barrido", payload, now=NOW).id
    with Session(engine) as session, session.begin():
        assert claim(session, "el-que-desaparece", now=NOW) is not None
    later = NOW + timedelta(minutes=5)
    with Session(engine) as session, session.begin():
        assert recover_expired(session, now=later) == [job_id]
    assert Worker(engine, "el-que-remata").run_one(later) is True
    with Session(engine) as session:
        done = session.get_one(Job, job_id)
        assert done.status == JobStatus.DONE, done.error
        assert done.attempts == 2  # el intento del primero cuenta
