"""Ejecutor de prueba: vacía la cola y escribe en la salida lo que va haciendo.

Vive en un proceso aparte a propósito. Con `--eterno` se queda colgado con el trabajo en la mano,
para que el test pueda matarlo a mitad.
"""

import os
import sys
import time
from datetime import UTC, datetime, timedelta

from biosphere.database.queue import claim, finish
from biosphere.database.schema import Job
from sqlalchemy import create_engine, text
from sqlalchemy.orm import Session

NOW = datetime(2026, 3, 1, 9, 0, tzinfo=UTC)
#: Rondas en vacío antes de darse por terminado: 100 × 50 ms = 5 s de margen.
IDLE_ROUNDS = 100


def main() -> int:
    worker, eternal, only_one = sys.argv[1], "--eterno" in sys.argv, "--uno" in sys.argv
    url = os.environ["BIOSPHERE_TEST_DATABASE_URL"]
    engine = create_engine(url)
    with Session(engine) as session:  # paga aquí el coste de abrir la conexión
        session.execute(text("SELECT 1"))
    # El test espera esta línea de los cuatro procesos antes de encolar nada. Sin esa espera, un
    # proceso que tarda en arrancar llega con la cola ya vacía y el test se vuelve intermitente.
    print("listo", flush=True)
    idle = 0
    while idle < IDLE_ROUNDS:
        # El reclamo se confirma ANTES de trabajar, en su propia transacción. Si el cálculo
        # ocurriera dentro de la misma, al morir el proceso PostgreSQL abortaría la transacción y el
        # reclamo se desharía solo; parece cómodo, pero significa tener una transacción abierta
        # durante todo el cálculo, y entonces el arrendamiento no pinta nada.
        with Session(engine) as session, session.begin():
            job = claim(session, worker, now=NOW)
            if job is None:
                idle += 1
                time.sleep(0.05)
                continue
            idle, job_id, number = 0, job.id, job.payload["n"]
        print(f"reclamado {number}", flush=True)
        if eternal:
            time.sleep(600)
        time.sleep(0.02)  # un trabajo de verdad tarda: así los procesos se pisan
        with Session(engine) as session, session.begin():
            done = session.get_one(Job, job_id)
            finish(session, done, {"n": number}, worker, now=NOW + timedelta(seconds=1))
        print(f"hecho {number}", flush=True)
        if only_one:
            break
    engine.dispose()
    return 0


if __name__ == "__main__":
    sys.exit(main())
