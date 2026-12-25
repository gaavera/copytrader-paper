"""Sensores y actuadores virtuales: lo que pasa frente a lo que se mide.

Un modelo da el valor verdadero; un sensor real nunca. Entre los dos hay ruido, deriva, retardo,
resolución, saturación y averías, y confundirlos es la causa de que un control que funciona en
simulación falle en campo. Esta capa hace explícita esa diferencia, y es la misma para cualquier
sistema: invernadero, biorreactor o depuradora.

**Nada de esto convierte una simulación en una medición.** Toda lectura sale con
`Provenance.SIMULATED`, el mismo tipo que usa el resto de la aplicación; el hardware real de la
fase 5 producirá `MEASURED`. No se define aquí una procedencia paralela: duplicar ese vocabulario
sería justo la forma de acabar mezclándolos.

La calidad se expresa con el `Quality` del núcleo (buena, dudosa, mala), que es lo que entienden la
base de datos y los lazos de control, y se acompaña de un `Condition` con el **motivo**: fuera de
calibración, derivando, saturado o averiado. Lo primero sirve para decidir; lo segundo, para
diagnosticar.

El generador de números aleatorios se pasa siempre desde fuera: sin semilla no hay experimento
reproducible.
"""

import math
from collections import deque
from dataclasses import dataclass, field
from enum import StrEnum

import numpy as np
from biosphere.core.provenance import Provenance, Quality


class Condition(StrEnum):
    """Por qué una lectura tiene la calidad que tiene. Es el diagnóstico, no la decisión."""

    NOMINAL = "nominal"
    OUT_OF_CALIBRATION = "fuera_de_calibracion"  # dentro de escala, fuera del intervalo calibrado
    DRIFTING = "derivando"  # la deriva acumulada ya pesa más que el ruido
    SATURATED = "saturado"  # el valor real se sale del fondo de escala: se desconoce cuánto
    FAULTY = "averiado"  # el sensor no mide: el valor no tiene significado físico


#: Qué calidad corresponde a cada condición. Solo lo saturado y lo averiado son inservibles.
QUALITY_OF = {
    Condition.NOMINAL: Quality.GOOD,
    Condition.OUT_OF_CALIBRATION: Quality.SUSPECT,
    Condition.DRIFTING: Quality.SUSPECT,
    Condition.SATURATED: Quality.BAD,
    Condition.FAULTY: Quality.BAD,
}


@dataclass(frozen=True, slots=True)
class Reading:
    """Una lectura, con todo lo necesario para saber cuánto fiarse de ella."""

    sensor: str
    value: float
    unit: str
    condition: Condition
    seconds: float  # momento al que corresponde el valor, no en el que se entrega
    uncertainty: float  # desviación típica declarada, en las unidades de la medida
    origin: Provenance = Provenance.SIMULATED

    def __post_init__(self) -> None:
        if self.origin is not Provenance.SIMULATED:
            raise ValueError("Un sensor virtual no puede declarar otra procedencia")

    @property
    def quality(self) -> Quality:
        """La calidad en el vocabulario del núcleo, que es con el que se decide."""
        return QUALITY_OF[self.condition]

    @property
    def usable(self) -> bool:
        """Si un lazo de control debería hacer caso a esta lectura."""
        return self.quality is not Quality.BAD


@dataclass(frozen=True, slots=True)
class SensorSpec:
    """Lo que el fabricante declara, más lo que se observa al usarlo.

    `noise` es la desviación típica del ruido y `drift` la deriva por día, los dos en unidades de la
    medida. `resolution` es el escalón mínimo que el instrumento distingue: un sensor de 0,1 °C
    nunca devolverá 20,03 °C. `delay_seconds` es el tiempo que tarda el valor en llegar.
    """

    name: str
    unit: str
    minimum: float  # fondo de escala inferior
    maximum: float
    noise: float = 0.0
    drift: float = 0.0  # por día
    resolution: float = 0.0
    delay_seconds: float = 0.0
    calibrated_range: tuple[float, float] | None = None  # dentro de él la lectura es buena

    def __post_init__(self) -> None:
        if self.maximum <= self.minimum:
            raise ValueError(f"Fondo de escala vacío en {self.name}: {self.minimum}-{self.maximum}")
        if self.noise < 0 or self.resolution < 0 or self.delay_seconds < 0:
            raise ValueError(f"Parámetros negativos sin sentido en {self.name}")
        if self.calibrated_range is not None:
            low, high = self.calibrated_range
            if not self.minimum <= low < high <= self.maximum:
                raise ValueError(f"Intervalo calibrado fuera del fondo de escala en {self.name}")


@dataclass(slots=True)
class Sensor:
    """Sensor virtual con estado: acumula deriva y guarda la cola del retardo.

    Tiene estado a propósito. Un sensor real tampoco es una función pura: lo que leyó antes y cuánto
    tiempo lleva sin calibrarse afectan a lo que lee ahora.
    """

    spec: SensorSpec
    rng: np.random.Generator
    elapsed_seconds: float = 0.0
    faulty: bool = False
    _queue: deque[tuple[float, float]] = field(default_factory=deque, repr=False)

    def calibrate(self) -> None:
        """Pone la deriva a cero, que es lo único que una calibración arregla aquí."""
        self.elapsed_seconds = 0.0

    def fail(self, *, faulty: bool = True) -> None:
        """Simula una avería. Útil para probar que el control la detecta."""
        self.faulty = faulty

    def read(self, true_value: float, dt_seconds: float) -> Reading:
        """Lectura correspondiente al valor verdadero, con todos los efectos aplicados."""
        if dt_seconds <= 0:
            raise ValueError(f"El intervalo debe ser positivo: {dt_seconds}")
        self.elapsed_seconds += dt_seconds
        spec = self.spec

        if self.faulty:
            return Reading(
                spec.name, spec.minimum, spec.unit, Condition.FAULTY, self.elapsed_seconds, math.inf
            )

        # El retardo se aplica sobre el valor verdadero, antes del ruido: lo que llega tarde es la
        # magnitud física, no el error del instrumento.
        delayed = self._delay(true_value, dt_seconds)
        drift = spec.drift * self.elapsed_seconds / 86400
        noisy = delayed + drift + (self.rng.normal(0.0, spec.noise) if spec.noise > 0 else 0.0)

        saturated = not spec.minimum <= noisy <= spec.maximum
        value = min(spec.maximum, max(spec.minimum, noisy))
        if spec.resolution > 0:
            value = round(value / spec.resolution) * spec.resolution

        condition = Condition.SATURATED if saturated else self._condition(value, drift)
        uncertainty = math.hypot(spec.noise, spec.resolution / math.sqrt(12) if spec.resolution else 0.0)
        return Reading(spec.name, value, spec.unit, condition, self.elapsed_seconds, uncertainty)

    def _delay(self, true_value: float, dt_seconds: float) -> float:
        if self.spec.delay_seconds <= 0:
            return true_value
        self._queue.append((self.elapsed_seconds, true_value))
        target = self.elapsed_seconds - self.spec.delay_seconds
        if self._queue[0][0] > target:
            return self._queue[0][1]  # aún no ha pasado el retardo: se devuelve el primero conocido
        while len(self._queue) > 1 and self._queue[1][0] <= target:
            self._queue.popleft()
        return self._queue[0][1]

    def _condition(self, value: float, drift: float) -> Condition:
        if self.spec.calibrated_range is not None:
            low, high = self.spec.calibrated_range
            if not low <= value <= high:
                return Condition.OUT_OF_CALIBRATION
        # Si la deriva ya pesa más que el ruido, la lectura es dudosa aunque parezca limpia
        if self.spec.noise > 0 and abs(drift) > 2 * self.spec.noise:
            return Condition.DRIFTING
        return Condition.NOMINAL


@dataclass(frozen=True, slots=True)
class ActuatorSpec:
    """Un actuador no obedece al instante ni sin límites."""

    name: str
    unit: str
    minimum: float = 0.0
    maximum: float = 1.0
    max_rate: float | None = None  # cambio máximo por segundo
    dead_band: float = 0.0  # órdenes menores que esto no mueven nada
    time_constant: float = 0.0  # s: respuesta de primer orden hacia la orden

    def __post_init__(self) -> None:
        if self.maximum <= self.minimum:
            raise ValueError(f"Recorrido vacío en {self.name}")
        if self.max_rate is not None and self.max_rate <= 0:
            raise ValueError(f"Velocidad máxima no positiva en {self.name}")
        if self.dead_band < 0 or self.time_constant < 0:
            raise ValueError(f"Parámetros negativos sin sentido en {self.name}")


@dataclass(slots=True)
class Actuator:
    """Actuador virtual: recorta la orden, la limita en velocidad y la sigue con retardo."""

    spec: ActuatorSpec
    position: float = 0.0
    commanded: float = 0.0

    def __post_init__(self) -> None:
        self.position = min(self.spec.maximum, max(self.spec.minimum, self.position))
        self.commanded = self.position

    def command(self, target: float) -> float:
        """Registra la orden recortada al recorrido. No mueve nada: eso lo hace `advance`."""
        if math.isnan(target):
            raise ValueError(f"Orden no numérica para {self.spec.name}")
        self.commanded = min(self.spec.maximum, max(self.spec.minimum, target))
        return self.commanded

    def advance(self, dt_seconds: float) -> float:
        """Avanza la posición real hacia la orden durante dt y devuelve dónde ha quedado."""
        if dt_seconds <= 0:
            raise ValueError(f"El intervalo debe ser positivo: {dt_seconds}")
        error = self.commanded - self.position
        if abs(error) <= self.spec.dead_band:
            return self.position

        if self.spec.time_constant > 0:
            # Respuesta exponencial: la forma más simple que no permite un salto instantáneo
            target = self.position + error * (1 - math.exp(-dt_seconds / self.spec.time_constant))
        else:
            target = self.commanded

        if self.spec.max_rate is not None:
            limit = self.spec.max_rate * dt_seconds
            target = self.position + min(limit, max(-limit, target - self.position))
        self.position = min(self.spec.maximum, max(self.spec.minimum, target))
        return self.position

    @property
    def saturated(self) -> bool:
        """Si está pegado a un extremo del recorrido: el control no puede pedir más."""
        return self.position in (self.spec.minimum, self.spec.maximum)
