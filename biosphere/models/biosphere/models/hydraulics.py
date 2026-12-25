"""Componentes hidráulicos: depósitos, bombas, válvulas y tuberías.

Piezas sueltas y reutilizables, no un sistema: el invernadero, el biorreactor y el tratamiento de
aguas necesitan los mismos depósitos y las mismas bombas, y repetirlos dentro de cada modelo es
cómo se acaban teniendo tres versiones que no coinciden.

Unidades del SI salvo donde se diga: caudales en L/s, volúmenes en L, alturas y pérdidas en m,
presiones en Pa.
"""

import math
from dataclasses import dataclass

GRAVITY = 9.80665  # m/s²
WATER_DENSITY = 998.0  # kg/m³ a 20 °C
WATER_VISCOSITY = 1.002e-3  # Pa·s a 20 °C
LAMINAR_LIMIT = 2300.0  # número de Reynolds por debajo del cual el flujo es laminar


@dataclass(frozen=True, slots=True)
class Tank:
    """Depósito cilíndrico con rebosadero: lo que entra de más se pierde, no se acumula."""

    capacity: float  # L
    initial: float = 0.0

    def __post_init__(self) -> None:
        if self.capacity <= 0:
            raise ValueError(f"La capacidad debe ser positiva: {self.capacity}")
        if not 0 <= self.initial <= self.capacity:
            raise ValueError(f"Volumen inicial fuera del depósito: {self.initial}")

    def level(self, volume: float) -> float:
        """Fracción de llenado, de 0 a 1."""
        return min(1.0, max(0.0, volume / self.capacity))

    def balance(self, volume: float, inflow: float, outflow: float) -> tuple[float, float, float]:
        """Caudal neto (L/s), rebose y succión en vacío, recortados por el estado del depósito.

        Devuelve (dV/dt, rebosado, no servido): lo que no cabe y lo que no se pudo bombear se
        informan en lugar de desaparecer, porque son justo los casos que hay que detectar.
        """
        if inflow < 0 or outflow < 0:
            raise ValueError("Los caudales de un depósito no pueden ser negativos")
        served = outflow if volume > 0 else 0.0
        # Rebosa el **exceso**, no todo lo que entra: con el depósito lleno, lo que se sirve se
        # repone y el nivel se mantiene. Dar por perdido todo el caudal de entrada haría bajar un
        # depósito que en realidad está estable.
        overflow = max(0.0, inflow - served) if volume >= self.capacity else 0.0
        return inflow - overflow - served, overflow, outflow - served


@dataclass(frozen=True, slots=True)
class Pump:
    """Bomba centrífuga con curva cuadrática: a más altura que vencer, menos caudal.

    Q(H) = Q_max·√(1 − H/H_max). Es la forma habitual de la curva característica y basta para
    dimensionar; una bomba real se ajusta con los puntos de su hoja de datos.
    """

    max_flow: float  # L/s a altura nula
    max_head: float  # m a caudal nulo
    efficiency: float = 0.6

    def __post_init__(self) -> None:
        if self.max_flow <= 0 or self.max_head <= 0:
            raise ValueError("La bomba necesita caudal y altura máximos positivos")
        if not 0 < self.efficiency <= 1:
            raise ValueError(f"Rendimiento fuera de (0, 1]: {self.efficiency}")

    def flow(self, head: float, speed: float = 1.0) -> float:
        """Caudal a una altura dada y a una fracción de velocidad (0 a 1).

        Las leyes de semejanza: el caudal va con la velocidad y la altura con su cuadrado.
        """
        if not 0 <= speed <= 1:
            raise ValueError(f"La velocidad va de 0 a 1: {speed}")
        if speed == 0:
            return 0.0
        available = self.max_head * speed**2
        if head >= available:
            return 0.0
        return self.max_flow * speed * math.sqrt(1 - max(0.0, head) / available)

    def power(self, flow: float, head: float) -> float:
        """Potencia eléctrica (W) = potencia hidráulica / rendimiento."""
        if flow < 0:
            raise ValueError("El caudal no puede ser negativo")
        return WATER_DENSITY * GRAVITY * (flow / 1000) * max(0.0, head) / self.efficiency


@dataclass(frozen=True, slots=True)
class Valve:
    """Válvula caracterizada por su Kv: caudal de agua (m³/h) con 1 bar de caída."""

    kv: float
    equal_percentage: bool = False  # False: apertura lineal; True: isoporcentual, típica en control

    def __post_init__(self) -> None:
        if self.kv <= 0:
            raise ValueError(f"El Kv debe ser positivo: {self.kv}")

    def opening_factor(self, opening: float) -> float:
        """Fracción de Kv efectiva según la apertura (0 a 1)."""
        if not 0 <= opening <= 1:
            raise ValueError(f"La apertura va de 0 a 1: {opening}")
        if opening == 0:
            return 0.0
        # Isoporcentual: cada punto de apertura multiplica el caudal por un factor constante, lo que
        # da resolución fina con poca apertura. Rangeabilidad 50, habitual en válvulas de control.
        return 50 ** (opening - 1) if self.equal_percentage else opening

    def flow(self, opening: float, pressure_drop: float) -> float:
        """Caudal (L/s) con una caída de presión en Pa."""
        if pressure_drop < 0:
            raise ValueError("La caída de presión no puede ser negativa")
        bar = pressure_drop / 1e5
        return self.kv * self.opening_factor(opening) * math.sqrt(bar) / 3.6  # m³/h a L/s


@dataclass(frozen=True, slots=True)
class Pipe:
    """Tubería recta: pérdida de carga por fricción, laminar o turbulenta."""

    length: float  # m
    diameter: float  # m
    roughness: float = 1.5e-6  # m, plástico liso

    def __post_init__(self) -> None:
        if self.length <= 0 or self.diameter <= 0:
            raise ValueError("Longitud y diámetro deben ser positivos")

    def velocity(self, flow: float) -> float:
        """Velocidad media (m/s) para un caudal en L/s."""
        return (flow / 1000) / (math.pi * self.diameter**2 / 4)

    def reynolds(self, flow: float) -> float:
        return WATER_DENSITY * abs(self.velocity(flow)) * self.diameter / WATER_VISCOSITY

    def friction_factor(self, flow: float) -> float:
        """Darcy: 64/Re si es laminar; si no, Swamee-Jain, explícita y equivalente a Colebrook."""
        re = self.reynolds(flow)
        if re == 0:
            return 0.0
        if re < LAMINAR_LIMIT:
            return 64 / re
        inner = self.roughness / (3.7 * self.diameter) + 5.74 / re**0.9
        return 0.25 / math.log10(inner) ** 2

    def head_loss(self, flow: float) -> float:
        """Pérdida de carga (m) por Darcy-Weisbach. Crece casi con el cuadrado del caudal."""
        if flow == 0:
            return 0.0
        velocity = self.velocity(flow)
        return self.friction_factor(flow) * self.length / self.diameter * velocity**2 / (2 * GRAVITY)


def operating_point(
    pump: Pump, pipe: Pipe, static_head: float, speed: float = 1.0, *, tolerance: float = 1e-9
) -> tuple[float, float]:
    """Caudal y altura donde se cruzan la curva de la bomba y la del circuito.

    La bomba da menos caudal cuanta más altura, y el circuito pide más altura cuanto más caudal:
    se cortan en un punto, que se localiza por bisección porque ambas curvas son monótonas.
    """
    if static_head < 0:
        raise ValueError("La altura geométrica no puede ser negativa")

    def excess(flow: float) -> float:
        """Altura que sobra: positiva si la bomba puede con el circuito a ese caudal."""
        required = static_head + pipe.head_loss(flow)
        return pump.flow(required, speed) - flow

    if excess(0.0) <= 0:
        return 0.0, static_head
    low, high = 0.0, pump.max_flow * speed
    while high - low > tolerance:
        middle = (low + high) / 2
        low, high = (middle, high) if excess(middle) > 0 else (low, middle)
    flow = (low + high) / 2
    return flow, static_head + pipe.head_loss(flow)
