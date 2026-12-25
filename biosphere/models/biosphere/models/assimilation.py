"""Asimilación de datos: corregir el estado simulado con lo que dicen los sensores.

Un simulador se separa de la realidad desde el primer minuto, porque sus parámetros no son los de
la instalación y porque entran cosas que nadie midió. Un gemelo se mantiene cerca porque **corrige
su estado con las medidas**. Eso es la asimilación de datos, y es la diferencia práctica entre una
simulación bonita y un gemelo útil.

Se usa un **filtro de Kalman de conjunto** (EnKF): en lugar de propagar una covarianza, se propagan
muchas copias del estado y se mira cómo se dispersan. Conviene aquí porque:

- No hace falta derivar nada: el modelo se usa tal cual, como caja negra. Los cuatro sistemas valen.
- Aguanta modelos no lineales, que es lo que son todos los de este proyecto.
- El coste es `miembros` integraciones por paso, y se paraleliza bien.

Lo que **no** arregla:

- Un sesgo del modelo no se corrige, se tapa. El filtro acerca el estado a las medidas, pero el
  parámetro equivocado sigue estándolo y en cuanto se deja de medir, el error vuelve.
- Con pocos miembros la covarianza se subestima y el filtro acaba ignorando las medidas. Por eso se
  declara la inflación, y por eso se comprueba la dispersión.
- Nada de esto convierte el resultado en una medida: el estado analizado es una **estimación**, con
  la procedencia que le corresponde.

Una regla de seguridad, no negociable: **una lectura de mala calidad no se asimila nunca**. Un
sensor saturado o averiado arrastraría el estado hacia un valor inventado, y el filtro le daría la
apariencia de haber mejorado.
"""

import math
from collections.abc import Mapping, Sequence
from dataclasses import dataclass

import numpy as np
from biosphere.core.provenance import Provenance
from biosphere.models.dynamics import StateSpec
from biosphere.models.instruments import Reading
from biosphere.models.numerics import Array
from biosphere.models.twin import SystemDriver, TwinSpec

#: Mínimo de miembros con el que el conjunto conserva algo de información de covarianza.
MINIMUM_MEMBERS = 8


@dataclass(frozen=True, slots=True)
class Analysis:
    """Resultado de un paso de asimilación. Es una estimación, no una medida."""

    state: tuple[float, ...]
    spread: tuple[float, ...]  # desviación típica del conjunto, estado a estado
    innovation: Mapping[str, float]  # lectura menos lo que el modelo esperaba, por sensor
    assimilated: tuple[str, ...]
    rejected: Mapping[str, str]  # sensor -> motivo por el que no se usó
    origin: Provenance = Provenance.ESTIMATED

    @property
    def uncertain(self) -> bool:
        """Si el conjunto se ha colapsado: sin dispersión, el filtro ya no escucha a los sensores."""
        return not any(self.spread)


def relative_noise(reference: Sequence[float], fraction: float, floor: float = 1e-9) -> tuple[float, ...]:
    """Ruido de proceso **por hora**, como fracción de un estado de referencia.

    El ruido de proceso representa lo que el modelo no sabe. No hay forma de deducirlo del modelo:
    se declara, y declararlo mal es la causa habitual de que un filtro no funcione. Se declara como
    una tasa para que el resultado no dependa de cada cuánto se avance el gemelo.
    """
    if not 0 < fraction < 1:
        raise ValueError(f"La fracción de ruido debe estar entre 0 y 1: {fraction}")
    return tuple(max(abs(value) * fraction, floor) for value in reference)


class EnsembleFilter:
    """Filtro de Kalman de conjunto sobre un descriptor de gemelo.

    No conoce ningún sistema en concreto: habla con el `SystemDriver` y con el `TwinSpec`, así que
    el mismo filtro sirve para el biorreactor, la depuradora o lo que venga después.
    """

    def __init__(
        self,
        driver: SystemDriver,
        spec: TwinSpec,
        rng: np.random.Generator,
        *,
        members: int = 32,
        process_noise: Sequence[float],  # desviación típica por hora, estado a estado
        inflation: float = 1.02,
        initial_spread: float = 0.1,
    ) -> None:
        spec.check(driver)
        if members < MINIMUM_MEMBERS:
            raise ValueError(f"Hacen falta al menos {MINIMUM_MEMBERS} miembros, no {members}")
        if inflation < 1:
            raise ValueError(f"La inflación no puede encoger el conjunto: {inflation}")
        start = np.asarray(driver.initial(), dtype=np.float64)
        if len(process_noise) != start.size:
            raise ValueError(f"El ruido de proceso debe declarar {start.size} valores")
        if any(value < 0 for value in process_noise):
            raise ValueError("El ruido de proceso no puede ser negativo")

        self.driver = driver
        self.spec = spec
        self.rng = rng
        self.inflation = inflation
        self.noise = np.asarray(process_noise, dtype=np.float64)
        self.states: tuple[StateSpec, ...] = driver.card.states
        self._observed = {binding.sensor_id: binding.observable for binding in spec.sensors}
        spread = np.abs(start) * initial_spread + self.noise
        self.members = self._clip(start + rng.normal(0.0, 1.0, (members, start.size)) * spread)

    @property
    def mean(self) -> tuple[float, ...]:
        """Estado medio del conjunto: la mejor estimación que tiene el filtro."""
        return tuple(self.members.mean(axis=0))

    @property
    def spread(self) -> tuple[float, ...]:
        return tuple(self.members.std(axis=0, ddof=1))

    def estimate(self) -> dict[str, float]:
        """Observables del estado medio. Son estimaciones, aunque se llamen igual que las medidas."""
        return dict(self.driver.observe(self.mean))

    def _clip(self, members: Array) -> Array:
        """Mantiene cada miembro dentro del dominio físico declarado por el sistema."""
        for index, spec in enumerate(self.states):
            if spec.minimum is not None:
                members[:, index] = np.maximum(members[:, index], spec.minimum)
            if spec.maximum is not None:
                members[:, index] = np.minimum(members[:, index], spec.maximum)
        return members

    def perturbation(self, dt_seconds: float, shape: tuple[int, ...]) -> Array:
        """Ruido de proceso de un intervalo. Crece con la raíz del tiempo, no con el tiempo.

        Es la escala de un paseo aleatorio: así, avanzar una hora de una vez o en seis tandas de
        diez minutos deja la misma incertidumbre, que es lo mínimo exigible.
        """
        scale: Array = self.rng.normal(0.0, 1.0, shape) * self.noise * math.sqrt(dt_seconds / 3600)
        return scale

    def forecast(self, inputs: Mapping[str, float], dt_seconds: float) -> None:
        """Avanza todo el conjunto y le añade el ruido de proceso declarado."""
        advanced = np.array(
            [self.driver.advance(tuple(member), inputs, dt_seconds) for member in self.members],
            dtype=np.float64,
        )
        self.members = self._clip(advanced + self.perturbation(dt_seconds, advanced.shape))

    def assimilate(self, readings: Sequence[Reading]) -> Analysis:
        """Corrige el conjunto con las lecturas utilizables. Las demás se descartan y se dice cuáles."""
        usable, rejected = [], {}
        for reading in readings:
            if reading.sensor not in self._observed:
                rejected[reading.sensor] = "no pertenece a este gemelo"
            elif not reading.usable:
                rejected[reading.sensor] = f"calidad {reading.quality.value}"
            elif reading.uncertainty <= 0:
                # Una medida sin incertidumbre tendría peso infinito y anularía el modelo.
                rejected[reading.sensor] = "sin incertidumbre declarada"
            else:
                usable.append(reading)
        if not usable:
            return Analysis(self.mean, self.spread, {}, (), rejected)

        predicted = np.array(
            [[self.driver.observe(tuple(m))[self._observed[r.sensor]] for r in usable] for m in self.members],
            dtype=np.float64,
        )
        observations = np.array([r.value for r in usable], dtype=np.float64)
        innovation = observations - predicted.mean(axis=0)

        anomalies = (self.members - self.members.mean(axis=0)) * self.inflation
        predicted_anomalies = (predicted - predicted.mean(axis=0)) * self.inflation
        count = self.members.shape[0] - 1
        covariance = anomalies.T @ predicted_anomalies / count
        innovation_covariance = predicted_anomalies.T @ predicted_anomalies / count + np.diag(
            [r.uncertainty**2 for r in usable]
        )
        # Observaciones perturbadas: sin ellas el conjunto se estrecha más de lo que debe.
        perturbed = observations + self.rng.normal(0.0, [r.uncertainty for r in usable], predicted.shape)
        gain = np.linalg.solve(innovation_covariance.T, covariance.T).T
        self.members = self._clip(self.members + (perturbed - predicted) @ gain.T)
        return Analysis(
            self.mean,
            self.spread,
            {r.sensor: float(value) for r, value in zip(usable, innovation, strict=True)},
            tuple(r.sensor for r in usable),
            rejected,
        )
