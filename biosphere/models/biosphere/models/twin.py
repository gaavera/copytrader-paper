"""Descriptor de un gemelo: qué sistema, qué se observa de él y con qué se actúa.

Un simulador se convierte en gemelo cuando se le puede comparar con una instalación concreta, y eso
exige decir **qué sensores hay, dónde están y qué miden**. Escribir esa correspondencia a mano
dentro de cada sistema es lo que obligaría a reescribir la asimilación de datos cuatro veces, una por
sistema. Aquí se declara una sola vez, en datos, y se comprueba al cargarla.

Tres piezas:

1. **`SystemDriver`**: lo que un sistema debe ofrecer para poder ser un gemelo. Avanzar en el
   tiempo con unas entradas, y decir qué magnitudes son observables. Cada modelo implementa el suyo;
   el resto del programa no distingue un biorreactor de una depuradora.
2. **`TwinSpec`**: la instalación concreta, normalmente leída de un YAML. Qué sensor mide qué
   observable, con qué defectos, y qué actuador mueve qué entrada.
3. **`Twin`**: la ejecución. Mantiene el estado verdadero, entrega lecturas imperfectas y acepta
   órdenes. **Nunca mezcla las dos cosas**: `truth()` está separado de `observe()` y sus lecturas
   salen marcadas como simuladas.

Lo que este módulo todavía **no** hace: corregir el estado con las lecturas. Eso es la asimilación
de datos, y necesita este descriptor para no escribirse a medida.
"""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Protocol, Self

import numpy as np
import yaml
from biosphere.models.instruments import Actuator, ActuatorSpec, Reading, Sensor, SensorSpec
from biosphere.models.registry import SystemCard
from pydantic import BaseModel, ConfigDict, Field


@dataclass(frozen=True, slots=True)
class ObservableSpec:
    """Magnitud que un sistema puede exponer a un sensor.

    No es lo mismo que una variable de estado: el biorreactor guarda gramos de biomasa y el sensor
    mide g/L. La conversión la hace el sistema, que es quien sabe hacerla.
    """

    name: str
    unit: str
    description: str


@dataclass(frozen=True, slots=True)
class InputSpec:
    """Entrada manipulable del sistema, con el recorrido físico que admite."""

    name: str
    unit: str
    minimum: float
    maximum: float
    description: str

    def __post_init__(self) -> None:
        if self.maximum <= self.minimum:
            raise ValueError(f"Recorrido vacío en la entrada {self.name}")


class SystemDriver(Protocol):
    """Lo que un sistema debe saber hacer para ser un gemelo.

    El tiempo es en segundos, siempre, aunque el modelo trabaje en horas por dentro: el gemelo no
    tiene por qué conocer las unidades internas de cada sistema.
    """

    @property
    def card(self) -> SystemCard: ...

    @property
    def observables(self) -> tuple[ObservableSpec, ...]: ...

    @property
    def inputs(self) -> tuple[InputSpec, ...]: ...

    def initial(self) -> tuple[float, ...]: ...

    def advance(
        self, state: tuple[float, ...], inputs: Mapping[str, float], dt_seconds: float
    ) -> tuple[float, ...]: ...

    def observe(self, state: tuple[float, ...]) -> Mapping[str, float]: ...


@dataclass(frozen=True, slots=True)
class SensorBinding:
    """Un sensor concreto montado sobre un observable concreto."""

    sensor_id: str
    observable: str
    spec: SensorSpec
    period_seconds: float = 0.0  # 0: mide en cada paso

    def __post_init__(self) -> None:
        if self.period_seconds < 0:
            raise ValueError(f"Periodo de muestreo negativo en {self.sensor_id}")


@dataclass(frozen=True, slots=True)
class ActuatorBinding:
    """Un actuador concreto conectado a una entrada del sistema."""

    actuator_id: str
    input: str
    spec: ActuatorSpec


@dataclass(frozen=True, slots=True)
class TwinSpec:
    """La instalación: sistema, instrumentos y entradas fijas. Se valida al construirla."""

    name: str
    system: str
    sensors: tuple[SensorBinding, ...]
    #: Un gemelo puede no tener actuadores: una planta que solo se observa sigue siendo un gemelo.
    actuators: tuple[ActuatorBinding, ...] = ()
    constants: Mapping[str, float] = field(default_factory=dict)

    def __post_init__(self) -> None:
        if not self.sensors:
            raise ValueError(f"El gemelo {self.name!r} no declara sensores: sin observar no es un gemelo")
        for label, identifiers in (
            ("sensores", [s.sensor_id for s in self.sensors]),
            ("actuadores", [a.actuator_id for a in self.actuators]),
        ):
            if len(set(identifiers)) != len(identifiers):
                raise ValueError(f"Identificadores de {label} repetidos en {self.name!r}")
        driven = [a.input for a in self.actuators]
        if len(set(driven)) != len(driven):
            raise ValueError(f"Dos actuadores mueven la misma entrada en {self.name!r}")
        if set(driven) & set(self.constants):
            raise ValueError(f"Una entrada no puede ser constante y estar accionada en {self.name!r}")

    def check(self, driver: SystemDriver) -> None:
        """Comprueba la correspondencia con el sistema real. Falla pronto y con el motivo exacto."""
        if driver.card.slug != self.system:
            raise ValueError(f"El gemelo {self.name!r} describe {self.system!r}, no {driver.card.slug!r}")
        observables = {o.name: o for o in driver.observables}
        inputs = {i.name: i for i in driver.inputs}
        for sensor in self.sensors:
            observable = observables.get(sensor.observable)
            if observable is None:
                raise ValueError(
                    f"{sensor.sensor_id} mide {sensor.observable!r}, que {self.system!r} no expone. "
                    f"Observables: {', '.join(sorted(observables))}"
                )
            if observable.unit != sensor.spec.unit:
                raise ValueError(
                    f"{sensor.sensor_id} declara {sensor.spec.unit!r} y {observable.name} está en "
                    f"{observable.unit!r}: no se convierten unidades a escondidas"
                )
        for actuator in self.actuators:
            entry = inputs.get(actuator.input)
            if entry is None:
                raise ValueError(
                    f"{actuator.actuator_id} mueve {actuator.input!r}, que no es una entrada de "
                    f"{self.system!r}. Entradas: {', '.join(sorted(inputs))}"
                )
            if entry.unit != actuator.spec.unit:
                raise ValueError(f"{actuator.actuator_id} declara {actuator.spec.unit!r}, no {entry.unit!r}")
            if actuator.spec.minimum < entry.minimum or actuator.spec.maximum > entry.maximum:
                raise ValueError(
                    f"{actuator.actuator_id} saldría del recorrido físico de {entry.name} "
                    f"({entry.minimum} a {entry.maximum} {entry.unit})"
                )
        for name, value in self.constants.items():
            entry = inputs.get(name)
            if entry is None:
                raise ValueError(f"{name!r} no es una entrada de {self.system!r}")
            if not entry.minimum <= value <= entry.maximum:
                raise ValueError(f"La constante {name}={value} sale del recorrido de la entrada")


class Twin:
    """Gemelo en ejecución: estado verdadero, instrumentos imperfectos y órdenes.

    El estado verdadero existe porque el sistema es simulado. En una instalación real no se conoce,
    y por eso el programa nunca debe usar `truth()` para decidir nada: está para evaluar el error de
    los sensores y de la futura asimilación, no para gobernar.
    """

    def __init__(self, spec: TwinSpec, driver: SystemDriver, rng: np.random.Generator) -> None:
        spec.check(driver)
        self.spec = spec
        self.driver = driver
        self.state = driver.initial()
        self.seconds = 0.0
        self.sensors = {b.sensor_id: Sensor(b.spec, rng) for b in spec.sensors}
        self.actuators = {b.actuator_id: Actuator(b.spec) for b in spec.actuators}
        self._since: dict[str, float] = {b.sensor_id: 0.0 for b in spec.sensors}

    @property
    def max_step_seconds(self) -> float:
        return self.driver.card.max_step_seconds

    def command(self, actuator_id: str, value: float) -> float:
        """Ordena una posición. No mueve nada hasta el siguiente paso, como en una planta real."""
        if actuator_id not in self.actuators:
            raise KeyError(f"El gemelo {self.spec.name!r} no tiene el actuador {actuator_id!r}")
        return self.actuators[actuator_id].command(value)

    def inputs(self) -> dict[str, float]:
        """Entradas que ve el sistema: constantes declaradas más posición real de cada actuador."""
        values = dict(self.spec.constants)
        for binding in self.spec.actuators:
            values[binding.input] = self.actuators[binding.actuator_id].position
        return values

    def truth(self) -> dict[str, float]:
        """Valores verdaderos de los observables. No es una medida y no debe guardarse como tal."""
        return dict(self.driver.observe(self.state))

    def advance(self, dt_seconds: float) -> tuple[Reading, ...]:
        """Avanza actuadores y sistema, y devuelve las lecturas que tocan en este instante."""
        if dt_seconds <= 0:
            raise ValueError(f"El intervalo debe ser positivo: {dt_seconds}")
        for binding in self.spec.actuators:
            self.actuators[binding.actuator_id].advance(dt_seconds)
        self.state = self.driver.advance(self.state, self.inputs(), dt_seconds)
        self.seconds += dt_seconds
        return self.observe(dt_seconds)

    def observe(self, dt_seconds: float) -> tuple[Reading, ...]:
        """Lecturas de los sensores a los que les toca medir, según su periodo de muestreo."""
        truth = self.truth()
        readings = []
        for binding in self.spec.sensors:
            self._since[binding.sensor_id] += dt_seconds
            waited = self._since[binding.sensor_id]
            if waited < binding.period_seconds:
                continue
            self._since[binding.sensor_id] = 0.0
            readings.append(self.sensors[binding.sensor_id].read(truth[binding.observable], waited))
        return tuple(readings)

    def error(self, readings: Sequence[Reading]) -> dict[str, float]:
        """Lectura menos valor verdadero, por sensor. Solo tiene sentido en simulación."""
        truth = self.truth()
        observed = {b.sensor_id: b.observable for b in self.spec.sensors}
        return {r.sensor: r.value - truth[observed[r.sensor]] for r in readings}


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class _SensorEntry(_Strict):
    id: str
    observable: str
    unit: str
    minimum: float
    maximum: float
    noise: float = 0.0
    drift: float = 0.0
    resolution: float = 0.0
    delay_seconds: float = Field(0.0, ge=0)
    period_seconds: float = Field(0.0, ge=0)
    calibrated_range: tuple[float, float] | None = None


class _ActuatorEntry(_Strict):
    id: str
    input: str
    unit: str
    minimum: float = 0.0
    maximum: float = 1.0
    max_rate: float | None = None
    dead_band: float = 0.0
    time_constant: float = 0.0


class _TwinFile(_Strict):
    name: str
    system: str
    sensors: tuple[_SensorEntry, ...]
    actuators: tuple[_ActuatorEntry, ...] = ()
    constants: dict[str, float] = Field(default_factory=dict)

    def build(self) -> TwinSpec:
        return TwinSpec(
            name=self.name,
            system=self.system,
            sensors=tuple(
                SensorBinding(
                    e.id,
                    e.observable,
                    SensorSpec(
                        e.id,
                        e.unit,
                        e.minimum,
                        e.maximum,
                        e.noise,
                        e.drift,
                        e.resolution,
                        e.delay_seconds,
                        e.calibrated_range,
                    ),
                    e.period_seconds,
                )
                for e in self.sensors
            ),
            actuators=tuple(
                ActuatorBinding(
                    e.id,
                    e.input,
                    ActuatorSpec(
                        e.id, e.unit, e.minimum, e.maximum, e.max_rate, e.dead_band, e.time_constant
                    ),
                )
                for e in self.actuators
            ),
            constants=self.constants,
        )

    @classmethod
    def read(cls, path: Path) -> Self:
        return cls.model_validate(yaml.safe_load(path.read_text("utf-8")))


def load(path: Path) -> TwinSpec:
    """Lee un gemelo de un YAML. Un campo desconocido es un error, no se ignora en silencio."""
    return _TwinFile.read(path).build()
