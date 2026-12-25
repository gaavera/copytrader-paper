"""Cola de trabajos. Los dos criterios de la subfase se comprueban con procesos de verdad.

Un test con hilos y una sola conexión no probaría nada de lo que importa aquí: la garantía la da
PostgreSQL con `FOR UPDATE SKIP LOCKED` y con el arrendamiento, así que hacen falta procesos
separados, cada uno con su conexión, y una muerte de verdad con SIGKILL.
"""

import os
import signal
import subprocess
import sys
from collections import Counter
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from biosphere.database.queue import (
    QueueError,
    claim,
    counts,
    enqueue,
    fail,
    finish,
    heartbeat,
    recover_expired,
)
from biosphere.database.schema import Job, JobStatus
from conftest import ROOT
from sqlalchemy import Engine, delete, select
from sqlalchemy.orm import Session

pytestmark = pytest.mark.db

NOW = datetime(2026, 3, 1, 9, 0, tzinfo=UTC)


@pytest.fixture(autouse=True)
def empty_queue(engine: Engine) -> None:
    with Session(engine) as session, session.begin():
        session.execute(delete(Job))


def test_a_queued_job_waits_until_someone_claims_it(engine: Engine) -> None:
    with Session(engine) as session, session.begin():
        job = enqueue(session, "escenario", {"dias": 30}, now=NOW, username="ana")
        assert job.status == JobStatus.PENDING
        assert job.attempts == 0
        assert counts(session).pending == 1
        assert counts(session).total == 1
    with Session(engine) as session, session.begin():
        taken = claim(session, "ejecutor-1", now=NOW)
        assert taken is not None
        assert taken.status == JobStatus.RUNNING
        assert taken.worker == "ejecutor-1"
        assert taken.attempts == 1  # el reclamo cuenta como intento, no el fallo
        assert taken.lease_until == NOW + timedelta(seconds=120)


def test_an_empty_queue_gives_nothing(engine: Engine) -> None:
    with Session(engine) as session, session.begin():
        assert claim(session, "ejecutor-1", now=NOW) is None


def test_each_worker_only_takes_the_kinds_it_knows(engine: Engine) -> None:
    with Session(engine) as session, session.begin():
        enqueue(session, "barrido", {}, now=NOW)
        enqueue(session, "escenario", {}, now=NOW + timedelta(seconds=1))
    with Session(engine) as session, session.begin():
        taken = claim(session, "ejecutor-1", now=NOW, kinds=["escenario"])
        assert taken is not None and taken.kind == "escenario"  # el barrido es más antiguo


def test_the_oldest_job_goes_first(engine: Engine) -> None:
    with Session(engine) as session, session.begin():
        for i in range(3):
            enqueue(session, "escenario", {"n": i}, now=NOW + timedelta(seconds=i))
    with Session(engine) as session, session.begin():
        order = []
        while (taken := claim(session, "ejecutor-1", now=NOW)) is not None:
            order.append(taken.payload["n"])
            finish(session, taken, {"ok": True}, "ejecutor-1", now=NOW)
        assert order == [0, 1, 2]


def test_a_finished_job_keeps_its_result(engine: Engine) -> None:
    with Session(engine) as session, session.begin():
        enqueue(session, "escenario", {}, now=NOW)
    with Session(engine) as session, session.begin():
        job = claim(session, "ejecutor-1", now=NOW)
        assert job is not None
        heartbeat(session, job, "ejecutor-1", now=NOW, progress=0.5)
        assert job.progress == 0.5
        finish(session, job, {"cosecha": 7.4}, "ejecutor-1", now=NOW + timedelta(minutes=2))
        assert job.status == JobStatus.DONE
        assert job.result == {"cosecha": 7.4}
        assert job.progress == 1.0
        assert job.worker is None and job.lease_until is None


def test_a_failure_returns_the_job_to_the_queue_until_the_attempts_run_out(engine: Engine) -> None:
    with Session(engine) as session, session.begin():
        enqueue(session, "escenario", {}, now=NOW, max_attempts=2)
    seen = []
    for attempt in range(2):
        with Session(engine) as session, session.begin():
            job = claim(session, f"ejecutor-{attempt}", now=NOW)
            assert job is not None
            seen.append(job.attempts)
            fail(session, job, "la red se cayó", f"ejecutor-{attempt}", now=NOW)
    assert seen == [1, 2]
    with Session(engine) as session, session.begin():
        job = session.scalars(select(Job)).one()
        assert job.status == JobStatus.FAILED
        assert job.error == "la red se cayó"
        assert claim(session, "ejecutor-3", now=NOW) is None  # ya no vuelve a la cola


def test_a_bad_request_is_not_retried(engine: Engine) -> None:
    """Repetir un error de datos de entrada daría el mismo error: se da por perdido a la primera."""
    with Session(engine) as session, session.begin():
        enqueue(session, "escenario", {"dias": -5}, now=NOW, max_attempts=5)
    with Session(engine) as session, session.begin():
        job = claim(session, "ejecutor-1", now=NOW)
        assert job is not None
        fail(session, job, "dias debe ser positivo", "ejecutor-1", now=NOW, retry=False)
        assert job.status == JobStatus.FAILED
        assert job.attempts == 1 < job.max_attempts


def test_a_worker_that_lost_the_job_cannot_write_over_the_new_owner(engine: Engine) -> None:
    """El caso peor: el primero se queda parado, otro recoge el trabajo, y el primero vuelve en sí."""
    with Session(engine) as session, session.begin():
        enqueue(session, "escenario", {}, now=NOW)
    with Session(engine) as session, session.begin():
        first = claim(session, "lento", now=NOW)
        assert first is not None
        first_id = first.id
    later = NOW + timedelta(minutes=5)
    with Session(engine) as session, session.begin():
        assert recover_expired(session, now=later) == [first_id]
        second = claim(session, "rapido", now=later)
        assert second is not None and second.worker == "rapido"
    with Session(engine) as session, session.begin():
        stale = session.get_one(Job, first_id)
        with pytest.raises(QueueError):
            heartbeat(session, stale, "lento", now=later)
        with pytest.raises(QueueError):
            finish(session, stale, {"resultado": "viejo"}, "lento", now=later)
        assert session.get_one(Job, first_id).worker == "rapido"


def test_a_live_worker_keeps_its_job(engine: Engine) -> None:
    """Renovar el arrendamiento protege de que otro se lo lleve mientras sigue trabajando."""
    with Session(engine) as session, session.begin():
        enqueue(session, "escenario", {}, now=NOW)
    with Session(engine) as session, session.begin():
        job = claim(session, "ejecutor-1", now=NOW)
        assert job is not None
        job_id = job.id
    for minute in range(1, 10):  # nueve minutos de trabajo, renovando cada minuto
        with Session(engine) as session, session.begin():
            moment = NOW + timedelta(minutes=minute)
            live = session.get_one(Job, job_id)
            heartbeat(session, live, "ejecutor-1", now=moment)
            assert recover_expired(session, now=moment) == []
            assert claim(session, "otro", now=moment) is None


def test_exhausted_attempts_do_not_go_back_to_the_queue_on_recovery(engine: Engine) -> None:
    """Si cada reclamo mata a su ejecutor, repetirlo sin fin solo multiplica el daño."""
    with Session(engine) as session, session.begin():
        enqueue(session, "escenario", {}, now=NOW, max_attempts=1)
    with Session(engine) as session, session.begin():
        assert claim(session, "ejecutor-1", now=NOW) is not None
    with Session(engine) as session, session.begin():
        assert recover_expired(session, now=NOW + timedelta(minutes=5)) == []
        job = session.scalars(select(Job)).one()
        assert job.status == JobStatus.FAILED
        assert job.error is not None and "dejó de dar señales" in job.error


# --- Los dos criterios de salida, con procesos de verdad ----------------------------------


def _run(script: str, *args: str) -> subprocess.CompletedProcess[str]:
    environment = os.environ | {"PYTHONPATH": str(ROOT / "tests")}
    return subprocess.run(
        [sys.executable, str(Path(__file__).parent / "scripts" / script), *args],
        capture_output=True,
        text=True,
        timeout=120,
        env=environment,
        check=False,
    )


def test_two_workers_never_take_the_same_job(engine: Engine) -> None:
    """Criterio de salida: nunca se ejecuta dos veces a la vez.

    Cuatro procesos a la vez contra veinte trabajos, cada uno con su propia conexión. Se comprueban
    dos cosas: que cada trabajo se haga una sola vez, y que ningún proceso se quede sin trabajar,
    que es lo que pasaría si el reclamo esperase a la fila bloqueada en vez de saltarla.
    """
    workers = [
        subprocess.Popen(
            [sys.executable, str(Path(__file__).parent / "scripts" / "worker.py"), f"ejecutor-{i}"],
            env=os.environ | {"PYTHONPATH": str(ROOT / "tests")},
            stdout=subprocess.PIPE,
            text=True,
        )
        for i in range(4)
    ]
    for process in workers:  # hasta que los cuatro estén conectados y esperando
        assert process.stdout is not None
        assert process.stdout.readline().strip() == "listo"
    with Session(engine) as session, session.begin():
        for i in range(20):
            enqueue(session, "concurrencia", {"n": i}, now=NOW + timedelta(seconds=i))
    done: Counter[int] = Counter()
    by_worker: Counter[int] = Counter()
    for number, process in enumerate(workers):
        output, _ = process.communicate(timeout=120)
        for line in output.splitlines():
            if line.startswith("hecho "):
                done[int(line.split()[1])] += 1
                by_worker[number] += 1
        assert process.returncode == 0
    assert sorted(done) == list(range(20))  # los veinte, cada uno una sola vez
    assert all(count == 1 for count in done.values())
    assert len(by_worker) == len(workers), f"algún proceso se quedó sin trabajar: {dict(by_worker)}"
    assert sum(by_worker.values()) == 20
    with Session(engine) as session:
        assert counts(session).done == 20


def test_a_job_survives_the_death_of_its_worker(engine: Engine) -> None:
    """Criterio de salida: sobrevive a la caída del proceso que lo ejecutaba.

    Al ejecutor se le manda SIGKILL, que no se puede atrapar: no hay cierre ordenado ni oportunidad
    de devolver el trabajo. Es la caída más brusca posible, y es la que tiene que aguantar.
    """
    with Session(engine) as session, session.begin():
        enqueue(session, "eterno", {"n": 1}, now=NOW)
    worker = subprocess.Popen(
        [sys.executable, str(Path(__file__).parent / "scripts" / "worker.py"), "suicida", "--eterno"],
        env=os.environ | {"PYTHONPATH": str(ROOT / "tests")},
        stdout=subprocess.PIPE,
        text=True,
    )
    assert worker.stdout is not None
    assert worker.stdout.readline().strip() == "listo"
    assert worker.stdout.readline().strip() == "reclamado 1"  # ya lo tiene en la mano
    worker.send_signal(signal.SIGKILL)
    worker.wait(timeout=30)

    with Session(engine) as session, session.begin():
        job = session.scalars(select(Job)).one()
        assert job.status == JobStatus.RUNNING  # nadie lo soltó: el proceso murió de golpe
        assert job.worker == "suicida"
        # Mientras el arrendamiento siga vivo, nadie lo toca: el ejecutor podría estar solo lento
        assert claim(session, "otro", now=NOW) is None
        # Vencido el arrendamiento, vuelve a la cola y otro lo termina
        assert recover_expired(session, now=NOW + timedelta(minutes=5)) == [job.id]
    recovered = _run("worker.py", "rescatador", "--uno")
    assert recovered.returncode == 0
    assert "hecho 1" in recovered.stdout
    with Session(engine) as session:
        assert counts(session).done == 1
