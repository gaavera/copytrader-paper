"""El motor genérico de sistemas dinámicos y el registro de complementos.

El test más importante es el de regresión: extraer el integrador del invernadero a un módulo común
no debe cambiar ni un dígito del resultado. Si cambia, la refactorización no es una refactorización.
"""

import math
from dataclasses import replace
from itertools import pairwise
from typing import NamedTuple

import pytest
from biosphere.models import registry
from biosphere.models.dynamics import StateSpec, check_domain, integrate
from biosphere.models.greenhouse import (
    STATES,
    CropParameters,
    Inputs,
    Outdoor,
    Structure,
    initial_state,
    step,
    vapour_density,
)

#: Estado tras 60 pasos de 60 s, calculado con el código anterior a la extracción del integrador.
REFERENCIA = (
    22.078800556554032,
    0.008768482739036349,
    0.0007570563810544613,
    20.784477260346033,
    9.390529996803975,
    24.35269477559033,
    5.944166666666661,
    0.021713010416399732,
    17.342002628819372,
)
#: Lo mismo, pero en una noche húmeda y fría, donde **sí** condensa en la cubierta. El caso de
#: arriba no condensa (vapor 0,0121 frente a 0,01257 kg/m³ de saturación en la cubierta), así que
#: no cubría ese término: el calor latente de la condensación faltaba en el balance de energía y
#: este test lo daba por bueno. Esta referencia se calculó con el modelo ya corregido, y por eso
#: vale como regresión de aquí en adelante, no como validación de nada.
REFERENCIA_CONDENSACION = (
    13.13949521729886,
    0.007225660115004581,
    0.0007717506192879724,
    17.982183051209496,
    8.247262894756258,
    24.743430947415025,
    6.004166666666681,
    0.021417424381392804,
    19.0,
)
ENTRADAS = Inputs(
    irrigation=0.3, fan=0.2, heating=0.4, lighting=0.5, window=0.1, nutrient_dosing=0.1, ph_dosing=0.05
)
EXTERIOR = Outdoor.from_humidity(12.0, 70.0, 450.0, 3.0)


def test_el_invernadero_da_exactamente_los_mismos_numeros(tomato: CropParameters) -> None:
    structure = Structure()
    state = initial_state(tomato, structure)
    for _ in range(60):
        state, _ = step(state, ENTRADAS, EXTERIOR, tomato, structure, 60.0)
    assert tuple(state) == REFERENCIA


def test_el_invernadero_condensando_da_los_mismos_numeros(tomato: CropParameters) -> None:
    """El caso que faltaba: con condensación en la cubierta, que es donde el balance se rompía."""
    structure = Structure()
    state = initial_state(tomato, structure, air=20.0)._replace(vapour=vapour_density(20.0, 92.0), root=20.0)
    outside = Outdoor.from_humidity(2.0, 85.0, 0.0, 1.5)
    for _ in range(60):
        state, _ = step(state, Inputs(heating=0.3), outside, tomato, structure, 60.0)
    assert tuple(state) == REFERENCIA_CONDENSACION


def test_la_condensacion_entrega_su_calor_al_aire(tomato: CropParameters) -> None:
    """Sin este término el invernadero se enfriaba casi el doble de rápido en una noche húmeda."""
    structure = Structure()
    humid = initial_state(tomato, structure, air=20.0)._replace(vapour=vapour_density(20.0, 92.0), root=20.0)
    dry = humid._replace(vapour=vapour_density(20.0, 40.0))
    outside = Outdoor.from_humidity(2.0, 85.0, 0.0, 1.5)
    after_humid, _ = step(humid, Inputs(), outside, tomato, structure, 60.0)
    after_dry, _ = step(dry, Inputs(), outside, tomato, structure, 60.0)
    # Con el mismo salto térmico, el aire húmedo se enfría menos porque el vapor condensa y cede
    # su calor latente. Lo que se comprueba es el signo del efecto, no una cifra concreta.
    assert after_humid.air > after_dry.air
    assert after_humid.vapour < humid.vapour  # y además pierde vapor, que es lo que condensa


class Decaimiento(NamedTuple):
    """Sistema de prueba con solución analítica: dx/dt = −k·x."""

    x: float


class Flujo(NamedTuple):
    rate: float


def _decaimiento(k: float):
    def derivatives(state: Decaimiento) -> tuple[list[float], Flujo]:
        return [-k * state.x], Flujo(-k * state.x)

    return derivatives


def test_rk4_converge_a_la_solucion_analitica() -> None:
    """Error pequeño y de cuarto orden: al dividir el paso por dos, el error cae unas 16 veces."""
    k, horizonte = 0.5, 4.0
    exacto = math.exp(-k * horizonte)
    errores = []
    for dt in (0.2, 0.1, 0.05):
        state = Decaimiento(1.0)
        for _ in range(int(horizonte / dt)):
            state, _ = integrate(state, _decaimiento(k), dt, 1.0)
        errores.append(abs(state.x - exacto))
    assert errores[0] < 1e-5
    for grueso, fino in pairwise(errores):
        assert 12 < grueso / fino < 20


def test_el_paso_fuera_de_rango_se_rechaza() -> None:
    for dt in (0.0, -1.0, 2.0):
        with pytest.raises(ValueError, match="Paso de integración fuera de rango"):
            integrate(Decaimiento(1.0), _decaimiento(1.0), dt, 1.0)


def test_el_dominio_detecta_estados_imposibles() -> None:
    especificacion = (
        StateSpec("agua", "L/m²", "Agua en el sustrato", 0.0, 30.0),
        StateSpec("ph", "", "pH", 0.0, 14.0),
    )
    assert check_domain(especificacion, [10.0, 6.0]) == []
    assert len(check_domain(especificacion, [-1.0, 20.0])) == 2
    assert check_domain(especificacion, [float("nan"), 6.0])
    with pytest.raises(ValueError, match="declara 2 estados"):
        check_domain(especificacion, [1.0])


def test_el_invernadero_esta_registrado_con_su_ficha() -> None:
    card = registry.get("invernadero")
    assert card in registry.systems()
    assert card.states == STATES
    assert card.limitations, "todo sistema declara qué no modela"
    assert card.max_step_seconds > 0


@pytest.mark.parametrize(
    ("campo", "valor"),
    [
        ("slug", "Invernadero Nuevo"),
        ("states", ()),
        ("max_step_seconds", 0.0),
        ("limitations", ()),
        ("status", "casi"),
    ],
)
def test_una_ficha_incompleta_no_se_registra(campo: str, valor: object) -> None:
    base = dict(
        slug="prueba",
        title="Sistema de prueba",
        version="1.0",
        summary="Para el test",
        states=(StateSpec("x", "u", "Estado"),),
        max_step_seconds=1.0,
        parameters="inventados",
        limitations=("no modela nada",),
    )
    with pytest.raises(ValueError):
        registry.SystemCard(**{**base, campo: valor})  # type: ignore[arg-type]


def test_dos_sistemas_no_comparten_identificador() -> None:
    card = registry.get("invernadero")
    registry.register(card)  # repetir la misma ficha es inocuo
    with pytest.raises(ValueError, match="Ya hay un sistema registrado"):
        registry.register(replace(card, title="Otro invernadero", version="9.9"))
