"""Cola de trabajos sobre PostgreSQL: reclamo atómico, arrendamiento y recuperación.

No hay servicio de colas ni agente aparte: la cola es una tabla. La razón está en
TECHNICAL_DECISIONS.md (D-34); en resumen, ya hay una base de datos transaccional en el camino de
todos los datos, y añadir un segundo sistema con su propia disponibilidad y su propia copia de
seguridad cuesta más que lo que resuelve a esta escala.

Dos garantías, y las dos se apoyan en PostgreSQL, no en el cuidado del programador:

1. **Un trabajo no se ejecuta dos veces a la vez.** El reclamo es un `UPDATE` cuyo subconsulta
   selecciona con `FOR UPDATE SKIP LOCKED`. El primer ejecutor bloquea la fila; el segundo la salta
   en vez de esperarla, así que coge la siguiente y nadie se queda parado.
2. **Un trabajo sobrevive a la caída de su ejecutor.** El reclamo deja un arrendamiento con fecha de
   vencimiento. El ejecutor lo renueva mientras trabaja; si el proceso muere, nadie lo renueva, y
   `recover_expired` devuelve el trabajo a la cola.

Lo que esto **no** garantiza es que un trabajo se ejecute una sola vez en total. Un ejecutor puede
terminar el cálculo y morir antes de guardar el resultado, y entonces el trabajo se repite. Que
repetirlo sea inofensivo es responsabilidad de cada tipo de trabajo, y por eso los que hay son
cálculos deterministas que escriben su resultado de una vez.
"""

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any

from biosphere.database.schema import Job, JobStatus
from sqlalchemy import null, select, update
from sqlalchemy.orm import Session

#: Duración de un arrendamiento. Tiene que ser varias veces el periodo de renovación: si fuera
#: justo, un ejecutor ocupado un momento de más perdería un trabajo que está haciendo bien.
LEASE_SECONDS = 120.0
#: Cada cuánto renueva el ejecutor mientras trabaja.
HEARTBEAT_SECONDS = 30.0


class QueueError(RuntimeError):
    """El trabajo ya no es de quien dice tenerlo: lo perdió por arrendamiento vencido."""


@dataclass(frozen=True, slots=True)
class Counts:
    """Cuántos trabajos hay en cada estado, para la vista de la cola y las pruebas."""

    pending: int
    running: int
    done: int
    failed: int

    @property
    def total(self) -> int:
        return self.pending + self.running + self.done + self.failed


def enqueue(
    session: Session,
    kind: str,
    payload: dict[str, Any],
    *,
    now: datetime,
    greenhouse_id: int | None = None,
    username: str | None = None,
    max_attempts: int = 3,
) -> Job:
    """Encola un trabajo. No lo ejecuta ni lo reserva: solo lo deja en la cola."""
    if not kind:
        raise ValueError("Un trabajo necesita un tipo")
    job = Job(
        kind=kind,
        payload=payload,
        status=JobStatus.PENDING,
        attempts=0,
        max_attempts=max_attempts,
        progress=0.0,
        greenhouse_id=greenhouse_id,
        username=username,
        created_at=now,
    )
    session.add(job)
    session.flush()
    return job


def claim(
    session: Session,
    worker: str,
    *,
    now: datetime,
    kinds: Sequence[str] | None = None,
    lease_seconds: float = LEASE_SECONDS,
) -> Job | None:
    """Reclama el trabajo pendiente más antiguo, o devuelve None si no hay ninguno.

    Hace falta confirmar la transacción para que otros procesos vean el trabajo como reclamado.
    Mientras no se confirme, la fila queda bloqueada y los demás la saltan igualmente, así que no
    hay ventana en la que dos ejecutores crean tenerlo; lo que sí habría, sin confirmar, es un
    trabajo invisible para la vista de la cola.
    """
    candidate = select(Job.id).where(Job.status == JobStatus.PENDING)
    if kinds is not None:
        candidate = candidate.where(Job.kind.in_(kinds))
    candidate = candidate.order_by(Job.created_at, Job.id).limit(1).with_for_update(skip_locked=True)
    claimed = session.execute(
        update(Job)
        .where(Job.id == candidate.scalar_subquery())
        .values(
            status=JobStatus.RUNNING,
            worker=worker,
            claimed_at=now,
            lease_until=now + timedelta(seconds=lease_seconds),
            attempts=Job.attempts + 1,
        )
        .returning(Job.id)
    ).scalar_one_or_none()
    if claimed is None:
        return None
    session.expire_all()
    return session.get_one(Job, claimed)


def heartbeat(
    session: Session,
    job: Job,
    worker: str,
    *,
    now: datetime,
    lease_seconds: float = LEASE_SECONDS,
    progress: float | None = None,
) -> None:
    """Renueva el arrendamiento. Si ya se perdió, lanza QueueError en vez de seguir como si nada.

    Esa excepción es lo que impide el caso peor: el ejecutor se quedó parado, otro recogió el
    trabajo, y el primero vuelve en sí y escribe su resultado encima del ajeno.
    """
    values: dict[str, Any] = {"lease_until": now + timedelta(seconds=lease_seconds)}
    if progress is not None:
        values["progress"] = max(0.0, min(1.0, progress))
    updated = session.execute(
        update(Job)
        .where(Job.id == job.id, Job.worker == worker, Job.status == JobStatus.RUNNING)
        .values(**values)
        .returning(Job.id)
    ).scalar_one_or_none()
    if updated is None:
        raise QueueError(f"El trabajo {job.id} ya no pertenece a {worker}")
    session.expire(job)


def finish(session: Session, job: Job, result: dict[str, Any], worker: str, *, now: datetime) -> None:
    """Guarda el resultado. Exige seguir siendo el dueño, por el mismo motivo que el latido."""
    _resolve(
        session,
        job,
        worker,
        now=now,
        status=JobStatus.DONE,
        result=result,
        error=None,
        progress=1.0,
    )


def fail(session: Session, job: Job, error: str, worker: str, *, now: datetime, retry: bool = True) -> None:
    """Da el intento por fallido.

    Con `retry` y intentos de sobra, el trabajo vuelve a la cola; si no, queda en `failed` con su
    motivo. Un error de datos de entrada no se reintenta: repetirlo daría el mismo error.
    """
    again = retry and job.attempts < job.max_attempts
    _resolve(
        session,
        job,
        worker,
        now=now,
        status=JobStatus.PENDING if again else JobStatus.FAILED,
        result=None,
        error=None if again else error,
        progress=0.0 if again else job.progress,
    )


def _resolve(
    session: Session,
    job: Job,
    worker: str,
    *,
    now: datetime,
    status: JobStatus,
    result: dict[str, Any] | None,
    error: str | None,
    progress: float,
) -> None:
    pending = status == JobStatus.PENDING
    updated = session.execute(
        update(Job)
        .where(Job.id == job.id, Job.worker == worker, Job.status == JobStatus.RUNNING)
        .values(
            status=status,
            # En una columna JSONB, un `None` de Python se guarda como el `null` de JSON, que no es
            # el NULL de SQL: la restricción «un trabajo hecho tiene resultado» lo daba por puesto y
            # saltaba al fallar un trabajo. Hay que pedir el NULL de SQL explícitamente.
            result=null() if result is None else result,
            error=error,
            progress=progress,
            worker=None,
            lease_until=None,
            finished_at=None if pending else now,
        )
        .returning(Job.id)
    ).scalar_one_or_none()
    if updated is None:
        raise QueueError(f"El trabajo {job.id} ya no pertenece a {worker}")
    session.expire(job)


def recover_expired(session: Session, *, now: datetime) -> list[int]:
    """Devuelve a la cola los trabajos cuyo arrendamiento ha vencido. Devuelve sus identificadores.

    Es la otra mitad de la garantía de supervivencia: el reclamo deja el arrendamiento y esto lo
    cobra. Un trabajo que ya agotó sus intentos no vuelve a la cola, queda en `failed`: si cada
    reclamo mata al ejecutor, repetirlo indefinidamente solo multiplica el daño.
    """
    expired = session.execute(
        select(Job.id, Job.attempts, Job.max_attempts, Job.worker).where(
            Job.status == JobStatus.RUNNING, Job.lease_until < now
        )
    ).all()
    recovered: list[int] = []
    for job_id, attempts, max_attempts, worker in expired:
        again = attempts < max_attempts
        session.execute(
            update(Job)
            .where(Job.id == job_id, Job.status == JobStatus.RUNNING)
            .values(
                status=JobStatus.PENDING if again else JobStatus.FAILED,
                worker=None,
                lease_until=None,
                progress=0.0,
                finished_at=None if again else now,
                error=None
                if again
                else f"El ejecutor {worker} dejó de dar señales y se agotaron los {max_attempts} intentos",
            )
        )
        if again:
            recovered.append(job_id)
    return recovered


def counts(session: Session, *, kind: str | None = None) -> Counts:
    query = select(Job.status, Job.id)
    if kind is not None:
        query = query.where(Job.kind == kind)
    tally = dict.fromkeys(JobStatus, 0)
    for status, _ in session.execute(query).all():
        tally[JobStatus(status)] += 1
    return Counts(
        pending=tally[JobStatus.PENDING],
        running=tally[JobStatus.RUNNING],
        done=tally[JobStatus.DONE],
        failed=tally[JobStatus.FAILED],
    )
