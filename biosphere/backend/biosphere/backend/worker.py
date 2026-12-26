"""Ejecutor de la cola: coge trabajos, los calcula y guarda el resultado.

Es un proceso aparte del motor y de la API. Se pueden arrancar varios a la vez sobre la misma base
de datos: la cola garantiza que ninguno pise el trabajo de otro (`biosphere.database.queue`).

Por qué hace falta. Un barrido de escenarios no cabe en el tiempo de una petición web: la API
limita el gemelo a dos escenarios precisamente por eso. Metido en la cola, el barrido puede tener
los escenarios que haga falta, el navegador recibe un identificador al momento y consulta el
resultado cuando esté.

Lo que **no** hace: no toca actuadores ni decide nada sobre la instalación. Solo calcula y escribe
en la tabla `job`. Un trabajo que necesitara mover un equipo tendría que pasar por el motor y por
el supervisor de seguridad, como cualquier otra orden.
"""

import logging
import signal
import threading
from collections.abc import Callable
from datetime import UTC, datetime
from typing import Any

from biosphere.automation.settings import ControlSettings
from biosphere.backend import projection
from biosphere.backend.config import Settings
from biosphere.backend.queries import current_cycle, engine_state, get_greenhouse, published_crop
from biosphere.core.crops import CropProfile
from biosphere.database.queue import (
    HEARTBEAT_SECONDS,
    LEASE_SECONDS,
    QueueError,
    claim,
    fail,
    finish,
    heartbeat,
    recover_expired,
)
from biosphere.database.schema import Job
from biosphere.simulation.scenarios import Scenario, Tariffs, run_scenario
from fastapi import HTTPException
from pydantic import BaseModel, Field, ValidationError
from sqlalchemy import Engine, create_engine
from sqlalchemy.orm import Session

log = logging.getLogger(__name__)

#: Cada cuánto se mira la cola cuando está vacía.
POLL_SECONDS = 2.0

#: Cuántos escenarios admite un barrido. No es un capricho: a 30 días cada escenario tarda del orden
#: de un segundo, y un barrido de 200 ya son varios minutos de ejecutor ocupado.
MAX_SCENARIOS = 200


class SweepIn(BaseModel):
    """Barrido de escenarios: el mismo cálculo del gemelo, pero sin el límite de dos."""

    crop: str
    days: int = Field(ge=1, le=30)
    scenarios: list[Scenario] = Field(min_length=1, max_length=MAX_SCENARIOS)
    tariffs: Tariffs = Tariffs()


class OptimiseJobIn(BaseModel):
    greenhouse_id: int
    tariffs: Tariffs = Tariffs()
    weights: projection.Weights = projection.Weights()
    #: Simulaciones de la búsqueda fina. El tope no es un capricho: cada una es una simulación de
    #: tres días, y un trabajo que no acaba bloquea un ejecutor de la cola.
    budget: int = Field(projection.SEARCH_BUDGET, ge=8, le=120)


#: Avisa de que el trabajo avanza y renueva el arrendamiento. Un trabajo largo que no llama a esto
#: acaba perdiendo su arrendamiento y lo recoge otro ejecutor, así que llamarlo no es cortesía.
type Beat = Callable[[float], None]


def _sweep(session: Session, payload: dict[str, Any], beat: Beat) -> dict[str, Any]:
    request = SweepIn.model_validate(payload)
    try:
        crop = published_crop(session, request.crop)
    except HTTPException as missing:  # la consulta la comparte con la API, que habla en HTTP
        raise LookupError(f"No hay ningún cultivo llamado «{request.crop}»") from missing
    profile = CropProfile.model_validate(crop.profile)
    results = []
    for number, scenario in enumerate(request.scenarios, start=1):
        outcome = run_scenario(scenario, profile, request.days, request.tariffs)
        # Cada resultado viaja con el escenario que lo produjo. En un barrido de doscientos, fiarlo
        # todo al orden de la lista es pedir que alguien acabe comparando dos cosas distintas.
        results.append(
            {"scenario": scenario.model_dump(mode="json"), "result": outcome.model_dump(mode="json")}
        )
        beat(number / len(request.scenarios))
    return {"crop": request.crop, "days": request.days, "results": results}


def _optimise(session: Session, payload: dict[str, Any], beat: Beat) -> dict[str, Any]:
    request = OptimiseJobIn.model_validate(payload)
    greenhouse = get_greenhouse(session, request.greenhouse_id)
    state = engine_state(session, request.greenhouse_id)
    _, cycle = current_cycle(session, request.greenhouse_id)
    beat(0.1)
    current = projection.current_state(state)
    place = projection.site(greenhouse)
    settings = ControlSettings.model_validate(greenhouse.control_settings)
    strategies = projection.optimise(
        current, cycle, place, settings, state.ts, request.tariffs, request.weights
    )
    beat(0.4)
    # La rejilla da opciones con nombre; la búsqueda fina mira entre sus nodos, que es donde cae el
    # óptimo. Va en la cola y no en la API porque son veinte simulaciones más, y aquí hay tiempo.
    fine, found = projection.search(
        current, cycle, place, settings, state.ts, request.tariffs, request.weights,
        budget=request.budget, report=lambda done: beat(0.4 + 0.6 * done),
    )  # fmt: skip
    return {
        "strategies": [strategy.model_dump(mode="json") for strategy in strategies],
        "fine": fine.model_dump(mode="json"),
        "search": {
            "budget": found.budget,
            "blind_best": found.blind_best,
            "best_value": found.best_value,
            "gain": found.gain,
            "history": [
                {"point": dict(step.point), "value": step.value, "guided": step.guided}
                for step in found.history
            ],
        },
    }


#: Esquema de la petición de cada tipo. La API valida con estos mismos modelos antes de encolar: un
#: trabajo mal formado se rechaza al momento, en vez de esperar su turno para fallar.
PAYLOADS: dict[str, type[BaseModel]] = {"barrido": SweepIn, "optimizacion": OptimiseJobIn}

#: Qué sabe calcular este ejecutor. Un trabajo de un tipo que no esté aquí se queda en la cola: otro
#: ejecutor, con otra versión, puede saber hacerlo.
HANDLERS: dict[str, Callable[[Session, dict[str, Any], Beat], dict[str, Any]]] = {
    "barrido": _sweep,
    "optimizacion": _optimise,
}


class Worker:
    """Un ejecutor. `name` identifica al proceso en la tabla, para saber quién tiene cada trabajo."""

    def __init__(self, engine: Engine, name: str, *, kinds: tuple[str, ...] | None = None) -> None:
        self.engine, self.name = engine, name
        self.kinds = tuple(HANDLERS) if kinds is None else kinds
        for kind in self.kinds:
            if kind not in HANDLERS:
                raise ValueError(f"Este ejecutor no sabe hacer «{kind}»")

    def _claim(self, now: datetime) -> tuple[int, str, dict[str, Any]] | None:
        """Reclama y **confirma** antes de calcular.

        La confirmación es parte del diseño, no una formalidad: si el cálculo ocurriera dentro de la
        misma transacción, la muerte del proceso la abortaría y el reclamo se desharía solo, pero a
        cambio habría una transacción abierta durante todo el cálculo y el arrendamiento no pintaría
        nada. Se confirma el reclamo y se deja que el arrendamiento haga su trabajo.
        """
        with Session(self.engine) as session, session.begin():
            job = claim(session, self.name, now=now, kinds=self.kinds)
            if job is None:
                return None
            return job.id, job.kind, dict(job.payload)

    def _beat(self, job_id: int) -> Beat:
        last = datetime.now(UTC)

        def beat(progress: float) -> None:
            nonlocal last
            now = datetime.now(UTC)
            if (now - last).total_seconds() < HEARTBEAT_SECONDS:
                return
            last = now
            with Session(self.engine) as session, session.begin():
                heartbeat(session, session.get_one(Job, job_id), self.name, now=now, progress=progress)

        return beat

    def run_one(self, now: datetime) -> bool:
        """Coge un trabajo y lo termina. Devuelve False si la cola estaba vacía."""
        taken = self._claim(now)
        if taken is None:
            return False
        job_id, kind, payload = taken
        log.info("Trabajo %d (%s) reclamado", job_id, kind)
        try:
            with Session(self.engine) as session:
                result = HANDLERS[kind](session, payload, self._beat(job_id))
        except QueueError:
            # Perdió el arrendamiento a mitad: otro lo tiene ya, y escribir aquí sería pisarlo.
            log.warning("Trabajo %d perdido mientras se calculaba: lo tiene otro ejecutor", job_id)
            return True
        except (ValidationError, LookupError, ValueError) as bad:
            # La petición es inválida. Repetirla daría el mismo error, así que no se reintenta.
            self._fail(job_id, f"{type(bad).__name__}: {bad}", retry=False)
            return True
        except Exception as problem:
            log.exception("Trabajo %d fallido", job_id)
            self._fail(job_id, f"{type(problem).__name__}: {problem}", retry=True)
            return True
        with Session(self.engine) as session, session.begin():
            try:
                finish(session, session.get_one(Job, job_id), result, self.name, now=datetime.now(UTC))
            except QueueError:
                log.warning("Trabajo %d terminado tarde: el resultado se descarta", job_id)
                return True
        log.info("Trabajo %d terminado", job_id)
        return True

    def _fail(self, job_id: int, error: str, *, retry: bool) -> None:
        with Session(self.engine) as session, session.begin():
            try:
                fail(
                    session,
                    session.get_one(Job, job_id),
                    error,
                    self.name,
                    now=datetime.now(UTC),
                    retry=retry,
                )
            except QueueError:
                log.warning("Trabajo %d ya no era nuestro al ir a marcar el fallo", job_id)

    def run(self, stop: threading.Event) -> None:
        """Bucle del proceso: recupera arrendamientos vencidos y vacía la cola."""
        while not stop.is_set():
            now = datetime.now(UTC)
            with Session(self.engine) as session, session.begin():
                for job_id in recover_expired(session, now=now):
                    log.warning("Trabajo %d devuelto a la cola: su ejecutor dejó de dar señales", job_id)
            if not self.run_one(now):
                stop.wait(POLL_SECONDS)


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    settings = Settings()
    engine = create_engine(str(settings.database_url), pool_pre_ping=True)
    stop = threading.Event()
    for name in (signal.SIGTERM, signal.SIGINT):
        signal.signal(name, lambda *_: stop.set())
    worker = Worker(engine, f"ejecutor-{_identifier()}")
    log.info("Ejecutor %s iniciado; arrendamiento de %.0f s", worker.name, LEASE_SECONDS)
    worker.run(stop)
    log.info("Ejecutor detenido")


def _identifier() -> str:
    import os
    import socket

    return f"{socket.gethostname()}-{os.getpid()}"


if __name__ == "__main__":
    main()
